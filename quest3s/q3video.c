/* Tests the Quest 3S video chip. It takes only dma-buf memory, so ffmpeg's v4l2m2m codecs cannot use it.
 * q3video IN.h264 WIDTH HEIGHT > OUT.nv12      decoder (/dev/video32). IN: Annex B, an access unit delimiter before each
 *   picture, no B frames: ffmpeg -i X -c:v libx264 -bf 0 -bsf:v h264_metadata=aud=insert -f h264 IN.h264
 *   IN.hevc: the same with -c:v libx265 -x265-params bframes=0 -bsf:v hevc_metadata=aud=insert. IN.ivf: VP9 or AV1.
 * q3video IN WIDTH HEIGHT p010 > OUT.p010     the same for a 10-bit video
 * q3video IN.nv12 WIDTH HEIGHT enc|hevc > OUT  encoder (/dev/video33), H.264 or HEVC
 * clang --target=aarch64-linux-android30 -static q3video.c */
#include <errno.h>
#include <fcntl.h>
#include <linux/dma-buf.h>
#include <linux/dma-heap.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

#define IN V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE
#define OUT V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE
#define DO(req, arg) do { if (ioctl(v, req, arg)) { fprintf(stderr, "%s: %s\n", #req, strerror(errno)); return 1; } } while (0)

static struct buf { int fd; char *p; size_t n; } bufs[2][32];

static int make(int heap, struct buf *b, size_t n)
{
	struct dma_heap_allocation_data a = { .len = (n + 4095) & ~4095ul, .fd_flags = O_RDWR | O_CLOEXEC };
	if (ioctl(heap, DMA_HEAP_IOCTL_ALLOC, &a)) return -1;
	*b = (struct buf){ a.fd, mmap(NULL, a.len, PROT_READ | PROT_WRITE, MAP_SHARED, a.fd, 0), a.len };
	return b->p == MAP_FAILED ? -1 : 0;
}

static int queue(int v, uint32_t type, int i, size_t used, uint32_t flags, long t)
{
	struct buf *b = &bufs[type == OUT][i];
	struct v4l2_plane pl = { .bytesused = used, .length = b->n, .m.fd = b->fd };
	struct v4l2_buffer q = { .index = i, .type = type, .memory = V4L2_MEMORY_DMABUF, .m.planes = &pl, .length = 1, .flags = flags, .timestamp.tv_usec = t };
	return ioctl(v, VIDIOC_QBUF, &q);
}

int main(int argc, char **argv)
{
	if (argc < 4) return 2;
	int ten = argc > 4 && !strcmp(argv[4], "p010"), enc = argc > 4 && !ten, w = atoi(argv[2]), h = atoi(argv[3]), v = open(enc ? "/dev/video33" : "/dev/video32", O_RDWR | O_NONBLOCK), heap = open("/dev/dma_heap/system", O_RDWR);
	FILE *f = fopen(argv[1], "rb");
	if (v < 0 || heap < 0 || !f) { perror("open"); return 1; }
	static uint8_t s[128 << 20]; size_t n = fread(s, 1, sizeof(s), f), at = 0;
	const char *end = strrchr(argv[1], '.'), *mark = "\0\0\0\1\x09";   /* the start of an access unit delimiter */
	uint32_t code = V4L2_PIX_FMT_H264; int ivf = !enc && end && !strcmp(end, ".ivf");
	if (enc ? !strcmp(argv[4], "hevc") : end && !strcmp(end, ".hevc")) code = V4L2_PIX_FMT_HEVC, mark = "\0\0\0\1\x46";
	if (ivf) code = !memcmp(s + 8, "VP90", 4) ? V4L2_PIX_FMT_VP9 : v4l2_fourcc('A', 'V', '1', '0'), at = 32;   /* the driver's name for AV1 */

	struct v4l2_event_subscription e = { .type = V4L2_EVENT_SOURCE_CHANGE };
	if (!enc) DO(VIDIOC_SUBSCRIBE_EVENT, &e);
	e.type = V4L2_EVENT_EOS; DO(VIDIOC_SUBSCRIBE_EVENT, &e);
	struct v4l2_format fi = { .type = IN }, fo = { .type = OUT };
	fi.fmt.pix_mp = (struct v4l2_pix_format_mplane){ .width = w, .height = h, .pixelformat = code, .num_planes = 1 };
	fi.fmt.pix_mp.plane_fmt[0].sizeimage = 2 << 20;
	if (enc) fi.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_NV12;
	DO(VIDIOC_S_FMT, &fi);
	fo.fmt.pix_mp = (struct v4l2_pix_format_mplane){ .width = w, .height = h, .pixelformat = V4L2_PIX_FMT_NV12, .num_planes = 1 };
	if (enc) fo.fmt.pix_mp.pixelformat = code;
	DO(VIDIOC_S_FMT, &fo);
	if (enc) DO(VIDIOC_G_FMT, &fi);
	/* the encoder reads the colours after a multiple of 32 rows */
	size_t line = fi.fmt.pix_mp.plane_fmt[0].bytesperline, rows = (h + 31) & ~31, one = w * h * 3 / 2;
	struct v4l2_requestbuffers r = { .count = 4, .type = IN, .memory = V4L2_MEMORY_DMABUF };
	DO(VIDIOC_REQBUFS, &r);
	int nin = r.count > 32 ? 32 : r.count, type = IN, frames = 0, pics = 0, ready = 0, source = 0;
	unsigned free_in = (1u << nin) - 1;
	for (int i = 0; i < nin; i++) if (make(heap, &bufs[0][i], fi.fmt.pix_mp.plane_fmt[0].sizeimage)) { perror("memory"); return 1; }
	DO(VIDIOC_STREAMON, &type);

	for (int idle = 0; idle < 20; ) {
		while (at < n && free_in && (ready || !enc)) {   /* one picture for each free buffer; the encoder's output has to run first */
			size_t to = at + (enc ? one : 5), used;
			if (ivf) { uint32_t size; memcpy(&size, s + at, 4); at += 12; to = size > n - at ? n : at + size; }   /* size, time, picture */
			else while (!enc && to + 5 < n && memcmp(s + to, mark, 5)) to++;
			if (!ivf && to + 5 >= n) to = n;
			int i = __builtin_ctz(free_in);
			if (enc) for (int j = 0; j < h * 3 / 2; j++) memcpy(bufs[0][i].p + (j < h ? j : rows + j - h) * line, s + at + j * w, w);
			else memcpy(bufs[0][i].p, s + at, to - at);
			used = enc ? line * rows * 3 / 2 : to - at;
			if (queue(v, IN, i, used, 0, 33333L * frames++)) { perror("QBUF in"); return 1; }
			free_in &= ~(1u << i); at = to;
		}
		struct pollfd p = { v, POLLIN | POLLOUT | POLLPRI, 0 };
		poll(&p, 1, 100);
		struct v4l2_event ev = { 0 };
		if ((p.revents & POLLPRI) && !ioctl(v, VIDIOC_DQEVENT, &ev) && ev.type == V4L2_EVENT_SOURCE_CHANGE) source = 1;
		if ((source || enc) && !ready) {   /* the encoder knows its size from the start */
			DO(VIDIOC_G_FMT, &fo);
			if (ten) { fo.fmt.pix_mp.pixelformat = v4l2_fourcc('P', '0', '1', '0'); DO(VIDIOC_S_FMT, &fo); }   /* it offers its own packed format first */
			struct v4l2_control c = { .id = V4L2_CID_MIN_BUFFERS_FOR_CAPTURE };
			DO(VIDIOC_G_CTRL, &c);
			r = (struct v4l2_requestbuffers){ .count = c.value + 4, .type = OUT, .memory = V4L2_MEMORY_DMABUF };
			DO(VIDIOC_REQBUFS, &r);
			type = OUT; DO(VIDIOC_STREAMON, &type);
			fprintf(stderr, "%.4s %ux%u, line %u, %u buffers of %u\n", (char *)&fo.fmt.pix_mp.pixelformat, fo.fmt.pix_mp.width, fo.fmt.pix_mp.height, fo.fmt.pix_mp.plane_fmt[0].bytesperline, r.count, fo.fmt.pix_mp.plane_fmt[0].sizeimage);
			for (int i = 0; i < (int)r.count && i < 32; i++)
				if (make(heap, &bufs[1][i], fo.fmt.pix_mp.plane_fmt[0].sizeimage) || queue(v, OUT, i, 0, 0, 0)) { perror("QBUF out"); return 1; }
			ready = 1;
		}
		int did = 0;
		for (uint32_t t = 0; t < 2; t++) {
			struct v4l2_plane pl = { 0 };
			struct v4l2_buffer q = { .type = t ? OUT : IN, .memory = V4L2_MEMORY_DMABUF, .m.planes = &pl, .length = 1 };
			if ((t && !ready) || ioctl(v, VIDIOC_DQBUF, &q)) continue;
			did = 1;
			if (!t) { free_in |= 1u << q.index; continue; }
			if (pl.bytesused) {
				struct dma_buf_sync y = { DMA_BUF_SYNC_START | DMA_BUF_SYNC_READ };
				ioctl(bufs[1][q.index].fd, DMA_BUF_IOCTL_SYNC, &y);
				size_t line = fo.fmt.pix_mp.plane_fmt[0].bytesperline; char *b = bufs[1][q.index].p + pl.data_offset;
				if (enc) fwrite(b, 1, pl.bytesused - pl.data_offset, stdout);
				else for (int j = 0; j < h * 3 / 2; j++) fwrite(b + (j < h ? j : fo.fmt.pix_mp.height + j - h) * line, 1, w << ten, stdout);
				y.flags = DMA_BUF_SYNC_END | DMA_BUF_SYNC_READ; ioctl(bufs[1][q.index].fd, DMA_BUF_IOCTL_SYNC, &y);
				pics++;
			}
			queue(v, OUT, q.index, 0, 0, 0);
		}
		if (at >= n && !did) {
			struct v4l2_decoder_cmd stop = { .cmd = V4L2_DEC_CMD_STOP };
			struct v4l2_encoder_cmd end = { .cmd = V4L2_ENC_CMD_STOP };
			if (!idle++) enc ? ioctl(v, VIDIOC_ENCODER_CMD, &end) : ioctl(v, VIDIOC_DECODER_CMD, &stop);
		} else if (!did) usleep(1000);
	}
	fprintf(stderr, "%d pictures in, %d out\n", frames, pics);
	return enc ? pics < frames : pics != frames;   /* the encoder may give the headers a buffer of their own */
}
