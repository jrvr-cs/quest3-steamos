#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/dma-buf.h>
#include <linux/dma-heap.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <unistd.h>

#define PICTURES V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE
#define NEED(what) do { if (!(what)) { fprintf(stderr, "line %d: %s\n", __LINE__, #what); _exit(1); } } while (0)

static int chip = -1, heap = -1, streaming[2], minimum = 10, lead;
static uint32_t width, height, line, rows, size[2], count[2];
static struct { int queued, fd; uint32_t length; } slot[2][32];
static int waiting[32], first, last, finished = -1, turn;
static unsigned seen;
static int dmabufs[64], dmabuf_count;

static int is_dmabuf(int fd)
{
	for (int i = 0; i < dmabuf_count; i++) if (dmabufs[i] == fd) return 1;
	return 0;
}

int raw_open(const char *path, int flags, mode_t mode)
{
	if (!strcmp(path, "/dev/quest3-encoder")) return chip = memfd_create("chip", 0);
	if (!strcmp(path, "/dev/dma_heap/system")) return heap = memfd_create("heap", 0);
	return syscall(SYS_openat, AT_FDCWD, path, flags, mode);
}

void *raw_mmap(void *at, size_t n, int prot, int flags, int fd, off_t offset)
{
	NEED(fd < 0 || fd != chip);
	return (void *)syscall(SYS_mmap, at, n, prot, flags, fd, offset);
}

int raw_close(int fd)
{
	for (int i = 0; i < dmabuf_count; i++) if (dmabufs[i] == fd) dmabufs[i] = dmabufs[--dmabuf_count];
	if (fd == chip) chip = -1;
	return syscall(SYS_close, fd);
}

static int arrives(void)
{
	if (finished >= 0) return 1;
	if (first == last) return 0;
	for (uint32_t i = 0; i < count[1]; i++) if (slot[1][i].queued) return 1;
	return 0;
}

int raw_poll(struct pollfd *p, int wait)
{
	if (p->fd != chip) return syscall(SYS_ppoll, p, 1, NULL, NULL, 0);
	p->revents = (arrives() ? POLLIN | POLLRDNORM : 0) | (finished >= 0 ? POLLOUT | POLLWRNORM : 0);
	p->revents &= p->events;
	return p->revents != 0;
}

int poll(struct pollfd *p, nfds_t n, int wait) { return raw_poll(p, wait); }

static void check_picture(int i)
{
	size_t n = slot[0][i].length;
	unsigned char *d = mmap(NULL, n, PROT_READ, MAP_SHARED, slot[0][i].fd, 0);
	NEED(d != MAP_FAILED);
	NEED(d[0] == 16 + seen * 2 % 200);
	NEED(d[(size_t)(height - 1) * line + width - 1] == 16 + ((height - 1) / 8 + seen * 2) % 200);
	NEED(d[(size_t)rows * line] == 64 + seen % 128);
	NEED(d[((size_t)rows + height / 2 - 1) * line + width - 1] == 64 + (seen + (height / 2 - 1) / 16) % 128);
	munmap(d, n);
}

static int dequeue(struct v4l2_buffer *b)
{
	static const unsigned char header[] = { 0, 0, 0, 1, 0x67, 1, 2, 3, 0, 0, 0, 1, 0x68, 4 };
	if (b->type == PICTURES) {
		if (finished < 0) { errno = EAGAIN; return -1; }
		b->index = finished;
		slot[0][finished].queued = 0;
		finished = -1;
		return 0;
	}
	uint32_t i = count[1];
	if (first == last) { errno = EAGAIN; return -1; }
	for (uint32_t k = 0; k < count[1]; k++) if (slot[1][k].queued && (i == count[1] || slot[1][k].queued < slot[1][i].queued)) i = k;
	NEED(i < count[1]);
	unsigned char *d = mmap(NULL, slot[1][i].length, PROT_READ | PROT_WRITE, MAP_SHARED, slot[1][i].fd, 0);
	NEED(d != MAP_FAILED);
	memset(d, 0xee, 4096);
	b->index = i;
	slot[1][i].queued = 0;
	if (!lead) {
		lead = 1;
		memcpy(d, header, sizeof(header));
		b->m.planes[0].bytesused = sizeof(header);
	} else {
		int k = waiting[first++ % 32];
		check_picture(k);
		unsigned char picture[] = { 0, 0, 0, 1, seen ? 0x41 : 0x65, seen, 0x80 };
		memcpy(d + 64, picture, sizeof(picture));
		b->m.planes[0].data_offset = 64;
		b->m.planes[0].bytesused = 64 + sizeof(picture);
		b->flags = seen ? V4L2_BUF_FLAG_PFRAME : V4L2_BUF_FLAG_KEYFRAME;
		seen++;
		finished = k;
	}
	munmap(d, slot[1][i].length);
	return 0;
}

int raw_ioctl(int fd, unsigned long number, void *arg)
{
	if (fd == heap && number == DMA_HEAP_IOCTL_ALLOC) {
		struct dma_heap_allocation_data *a = arg;
		a->fd = memfd_create("memory", 0);
		NEED(!(a->len & 4095) && !ftruncate(a->fd, a->len));
		dmabufs[dmabuf_count++] = a->fd;
		return 0;
	}
	if (is_dmabuf(fd)) { NEED(number == DMA_BUF_IOCTL_SYNC); return 0; }
	if (fd != chip) return syscall(SYS_ioctl, fd, number, arg);
	switch (number) {
	case VIDIOC_S_FMT: {
		struct v4l2_format *f = arg;
		struct v4l2_pix_format_mplane *p = &f->fmt.pix_mp;
		int side = f->type != PICTURES;
		NEED(!count[side] && p->num_planes == 1);
		NEED(p->colorspace == V4L2_COLORSPACE_REC709 && p->ycbcr_enc == V4L2_YCBCR_ENC_709);
		NEED(p->xfer_func == V4L2_XFER_FUNC_709 && p->quantization == V4L2_QUANTIZATION_FULL_RANGE);
		if (!side) {
			width = p->width, height = p->height, line = (width + 127) & ~127u, rows = (height + 31) & ~31u;
			p->height = (height + 15) & ~15u;
			p->plane_fmt[0].bytesperline = line;
		}
		p->plane_fmt[0].sizeimage = size[side] = side ? 1 << 20 : ((size_t)line * rows * 3 / 2 + 4095) & ~4095u;
		return 0;
	}
	case VIDIOC_REQBUFS: {
		struct v4l2_requestbuffers *r = arg;
		int side = r->type != PICTURES;
		NEED(r->memory == V4L2_MEMORY_DMABUF);
		count[side] = r->count = !side && r->count && (int)r->count < minimum ? (uint32_t)minimum : r->count;
		memset(slot[side], 0, sizeof(slot[side]));
		return 0;
	}
	case VIDIOC_QBUF: {
		struct v4l2_buffer *b = arg;
		int side = b->type != PICTURES;
		NEED(b->memory == V4L2_MEMORY_DMABUF && b->length == 1 && b->index < count[side] && is_dmabuf(b->m.planes[0].m.fd));
		NEED(!slot[side][b->index].queued && b->m.planes[0].length >= size[side] && !b->flags);
		NEED(side || (streaming[0] && streaming[1] && b->m.planes[0].bytesused == size[0]));
		slot[side][b->index].queued = ++turn;
		slot[side][b->index].fd = b->m.planes[0].m.fd;
		slot[side][b->index].length = b->m.planes[0].length;
		if (!side) waiting[last++ % 32] = b->index;
		return 0;
	}
	case VIDIOC_DQBUF: NEED(((struct v4l2_buffer *)arg)->memory == V4L2_MEMORY_DMABUF); return dequeue(arg);
	case VIDIOC_STREAMON: streaming[*(int *)arg != PICTURES] = 1; return 0;
	case VIDIOC_STREAMOFF: streaming[*(int *)arg != PICTURES] = 0; return 0;
	case VIDIOC_S_CTRL: case VIDIOC_S_PARM: case VIDIOC_S_SELECTION: return 0;
	}
	fprintf(stderr, "call %#lx is not known\n", number);
	_exit(1);
}

__attribute__((destructor)) static void end(void)
{
	NEED(!dmabuf_count && chip < 0);
	fprintf(stderr, "the chip got %u pictures\n", seen);
}
