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
#include <sys/epoll.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <unistd.h>

#define PACKETS V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE
#define PACKED v4l2_fourcc('Q', '1', '2', 'C')
#define NEED(what) do { if (!(what)) { fprintf(stderr, "line %d: %s\n", __LINE__, #what); _exit(1); } } while (0)

static int chip = -1, heaps[2] = { -1, -1 }, on[2], subscribed, event_waits, paused, last_due, last_out, settings, sizes, turn, ten;
static uint32_t codec = V4L2_PIX_FMT_H264, form = PACKED, wide = 1920, high = 1088, count[2], size[2];
static struct { int queued, fd, ready, flags; uint32_t length, used; struct timeval when; } slot[2][32];
static int dmabufs[96], dmabuf_count;

static int is_dmabuf(int fd)
{
	for (int i = 0; i < dmabuf_count; i++) if (dmabufs[i] == fd) return 1;
	return 0;
}

static void sizes_of_pictures(void)
{
	uint32_t line = ((wide + 127) & ~127u) << (form == V4L2_PIX_FMT_P010), rows = (high + 31) & ~31u;
	size[1] = (line * rows * 3 / 2 + (form == PACKED ? 16384 : 0) + 4095) & ~4095u;
}

static int oldest(int side, int ready)
{
	int hit = -1;
	for (uint32_t i = 0; i < count[side]; i++) if (slot[side][i].queued && slot[side][i].ready == ready && (hit < 0 || slot[side][i].queued < slot[side][hit].queued)) hit = i;
	return hit;
}

static void work(void)
{
	for (;;) {
		int i = oldest(0, 0), o = oldest(1, 0);
		if (last_due && o >= 0 && on[1]) {
			slot[1][o].ready = 1;
			slot[1][o].flags = V4L2_BUF_FLAG_LAST;
			slot[1][o].length = 0;
			last_due = 0;
			continue;
		}
		if (i < 0 || !on[0] || paused) return;
		unsigned char *d = mmap(NULL, slot[0][i].length, PROT_READ, MAP_SHARED, slot[0][i].fd, 0);
		NEED(d != MAP_FAILED);
		NEED(!d[0] && !d[1] && !d[2] && d[3] == 1);
		size_t used = slot[0][i].used;
		unsigned char *all = d;
		if (d[4] == 0x42) ten = (d[7] & 31) == 2, d += 12, used -= 12;
		NEED(d[6] == 0x80 && used > 57 && !memcmp(d + used - 57, "\0\0\0\1\2\1\x40", 7) && d[used - 1] == 0x66);
		uint32_t w = (d[7] * 16 + 31) & ~31u, h = (d[8] * 16 + 31) & ~31u, n = d[9];
		munmap(all, slot[0][i].length);
		if (w != wide || h != high || !sizes) {
			wide = w, high = h, paused = 1, event_waits = 1, last_due = on[1];
			sizes++;
			sizes_of_pictures();
			return;
		}
		if (!on[1] || o < 0) return;
		uint32_t double_ = form == V4L2_PIX_FMT_P010, line = ((wide + 127) & ~127u) << double_, rows = (high + 31) & ~31u;
		unsigned char *p = mmap(NULL, size[1], PROT_READ | PROT_WRITE, MAP_SHARED, slot[1][o].fd, 0);
		NEED(p != MAP_FAILED);
		NEED(!ten || form == V4L2_PIX_FMT_P010);
		for (uint32_t y = 0; y < high; y++) memset(p + (size_t)y * line, 16 + (y / 8 + n * 2) % 200, wide << double_);
		for (uint32_t y = 0; ten && y < high / 2; y++) for (uint32_t x = 0; x < wide; x++) for (uint32_t k = 0; k <= double_; k++) p[(size_t)(rows + y) * line + (x << double_) + k] = x & 1 ? 190 - n * 2 % 120 : 60 + n * 2 % 120;
		munmap(p, size[1]);
		slot[1][o].ready = 1, slot[1][o].flags = 0, slot[1][o].length = size[1], slot[1][o].when = slot[0][i].when;
		slot[0][i].ready = 1;
	}
}

int raw_open(const char *path, int flags, mode_t mode)
{
	if (!strcmp(path, "/dev/quest3-decoder")) return chip = memfd_create("chip", 0);
	if (!strcmp(path, "/dev/dma_heap/system")) return heaps[heaps[0] >= 0] = memfd_create("heap", 0);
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

static int events(void)
{
	work();
	return (event_waits ? POLLPRI : 0) | (oldest(0, 1) >= 0 ? POLLOUT : 0) | (oldest(1, 1) >= 0 ? POLLIN : 0);
}

int raw_poll(struct pollfd *p, int wait)
{
	NEED(p->fd == chip);
	p->revents = events() & p->events;
	return p->revents != 0;
}

int epoll_ctl(int e, int what, int fd, struct epoll_event *event) { NEED(fd == chip); return 0; }

int epoll_wait(int e, struct epoll_event *all, int n, int wait)
{
	all->events = events();
	return all->events != 0;
}

static int dequeue(struct v4l2_buffer *b)
{
	int side = b->type != PACKETS;
	NEED(b->memory == V4L2_MEMORY_DMABUF && b->length == 1 && b->m.planes);
	if (side && last_out) { errno = EPIPE; return -1; }
	work();
	int i = oldest(side, 1);
	if (i < 0) { errno = EAGAIN; return -1; }
	b->index = i;
	b->flags = slot[side][i].flags;
	b->timestamp = slot[side][i].when;
	b->m.planes[0].bytesused = slot[side][i].length;
	if (b->flags & V4L2_BUF_FLAG_LAST) last_out = 1;
	slot[side][i].queued = slot[side][i].ready = 0;
	return 0;
}

static int set_format(struct v4l2_format *f)
{
	struct v4l2_pix_format_mplane *p = &f->fmt.pix_mp;
	int side = f->type != PACKETS;
	NEED(!on[side] && !count[side]);
	if (!side) {
		if (p->pixelformat != codec) settings = 0;
		codec = p->pixelformat;
		if (p->width) wide = (p->width + 31) & ~31u, high = (p->height + 31) & ~31u;
		size[0] = 1 << 20;
		p->width = wide, p->height = high;
	} else {
		if (p->pixelformat == PACKED || p->pixelformat == V4L2_PIX_FMT_NV12 || p->pixelformat == V4L2_PIX_FMT_P010) form = p->pixelformat;
		p->pixelformat = form;
		p->width = (wide + 127) & ~127u, p->height = (high + 31) & ~31u;
		p->plane_fmt[0].bytesperline = p->width << (form == V4L2_PIX_FMT_P010);
		sizes_of_pictures();
	}
	p->num_planes = 1;
	p->plane_fmt[0].sizeimage = size[side];
	return 0;
}

int raw_ioctl(int fd, unsigned long number, void *arg)
{
	if ((fd == heaps[0] || fd == heaps[1]) && number == DMA_HEAP_IOCTL_ALLOC) {
		struct dma_heap_allocation_data *a = arg;
		a->fd = memfd_create("memory", 0);
		NEED(!(a->len & 4095) && !ftruncate(a->fd, a->len) && dmabuf_count < 96);
		dmabufs[dmabuf_count++] = a->fd;
		return 0;
	}
	if (is_dmabuf(fd)) { NEED(number == DMA_BUF_IOCTL_SYNC); return 0; }
	if (fd != chip) return syscall(SYS_ioctl, fd, number, arg);
	switch (number) {
	case VIDIOC_S_FMT: return set_format(arg);
	case VIDIOC_G_FMT: {
		struct v4l2_format *f = arg;
		int side = f->type != PACKETS;
		sizes_of_pictures();
		f->fmt.pix_mp.width = side ? (wide + 127) & ~127u : wide;
		f->fmt.pix_mp.height = side ? (high + 31) & ~31u : high;
		f->fmt.pix_mp.pixelformat = side ? form : codec;
		f->fmt.pix_mp.num_planes = 1;
		f->fmt.pix_mp.plane_fmt[0].sizeimage = size[side];
		return 0;
	}
	case VIDIOC_S_CTRL: {
		struct v4l2_control *c = arg;
		NEED(!on[0]);
		settings |= c->id == 0x990b8e && c->value == 1 ? 1 : c->id == 0x992003 && c->value == 1 ? 2 : c->id == 0x99202a && !c->value ? 4 : 0;
		return 0;
	}
	case VIDIOC_SUBSCRIBE_EVENT: subscribed = 1; return 0;
	case VIDIOC_DQEVENT: {
		if (!event_waits) { errno = ENOENT; return -1; }
		memset(arg, 0, sizeof(struct v4l2_event));
		((struct v4l2_event *)arg)->type = V4L2_EVENT_SOURCE_CHANGE;
		event_waits = 0;
		return 0;
	}
	case VIDIOC_REQBUFS: {
		struct v4l2_requestbuffers *r = arg;
		int side = r->type != PACKETS;
		NEED(r->memory == V4L2_MEMORY_DMABUF && !on[side]);
		count[side] = r->count = r->count && r->count < 6 ? 6 : r->count;
		memset(slot[side], 0, sizeof(slot[side]));
		return 0;
	}
	case VIDIOC_QBUF: {
		struct v4l2_buffer *b = arg;
		int side = b->type != PACKETS;
		NEED(b->memory == V4L2_MEMORY_DMABUF && b->length == 1 && b->index < count[side] && is_dmabuf(b->m.planes[0].m.fd));
		NEED(!slot[side][b->index].queued && b->m.planes[0].length >= size[side]);
		NEED(side || b->m.planes[0].bytesused);
		slot[side][b->index].queued = ++turn;
		slot[side][b->index].ready = slot[side][b->index].flags = 0;
		slot[side][b->index].fd = b->m.planes[0].m.fd;
		slot[side][b->index].length = b->m.planes[0].length;
		slot[side][b->index].used = b->m.planes[0].bytesused;
		slot[side][b->index].when = b->timestamp;
		return 0;
	}
	case VIDIOC_DQBUF: return dequeue(arg);
	case VIDIOC_STREAMON: {
		int side = *(int *)arg != PACKETS;
		NEED(count[side]);
		if (!side) NEED(settings == 7 && subscribed);
		on[side] = 1;
		if (side) paused = last_out = 0;
		return 0;
	}
	case VIDIOC_STREAMOFF: {
		int side = *(int *)arg != PACKETS;
		if (side && on[1] && paused) NEED(last_out);
		on[side] = 0;
		memset(slot[side], 0, sizeof(slot[side]));
		return 0;
	}
	}
	fprintf(stderr, "call %#lx is not known\n", number);
	_exit(1);
}

__attribute__((destructor)) static void end(void) { NEED(!dmabuf_count && chip < 0); }
