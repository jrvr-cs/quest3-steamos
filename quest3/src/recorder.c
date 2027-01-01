#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/dma-buf.h>
#include <linux/dma-heap.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

#define NAME "/dev/video-enc0"
#define NODE "/dev/quest3-encoder"
#define HEAP "/dev/dma_heap/system"
#define LOG "/tmp/quest3-recorder.log"
#define PICTURES V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE
#define PACKETS V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE
#define ROOM 8
#define ROWS 32
#define EXPORT __attribute__((visibility("default")))

#ifdef FAKE
int raw_open(const char *path, int flags, mode_t mode);
int raw_ioctl(int fd, unsigned long request, void *arg);
void *raw_mmap(void *at, size_t size, int prot, int flags, int fd, off_t offset);
int raw_close(int fd);
int raw_poll(struct pollfd *p, int wait);
#else
static int raw_open(const char *path, int flags, mode_t mode) { return syscall(SYS_openat, AT_FDCWD, path, flags, mode); }
static int raw_ioctl(int fd, unsigned long request, void *arg) { return syscall(SYS_ioctl, fd, request, arg); }
static void *raw_mmap(void *at, size_t size, int prot, int flags, int fd, off_t offset) { return (void *)syscall(SYS_mmap, at, size, prot, flags, fd, offset); }
static int raw_close(int fd) { return syscall(SYS_close, fd); }
static int raw_poll(struct pollfd *p, int wait) { return poll(p, 1, wait); }
#endif

struct memory { int fd; char *at; size_t size; };
struct side { struct memory memory[ROOM]; uint32_t count, size; };
struct encoder {
	int fd, heap, hevc;
	int plain;
	struct side side[2];
	char header[4096];
	size_t header_size;
	unsigned pictures, packets;
};

static struct encoder *encoders[4];
static int open_encoders;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;

static void say(const char *format, ...)
{
	char line[300];
	struct timespec now;
	clock_gettime(CLOCK_BOOTTIME, &now);
	int n = snprintf(line, sizeof(line), "%ld.%03ld ", (long)now.tv_sec, now.tv_nsec / 1000000);
	va_list list;
	va_start(list, format);
	int more = vsnprintf(line + n, sizeof(line) - n - 1, format, list);
	va_end(list);
	n += more < (int)sizeof(line) - n - 2 ? more : (int)sizeof(line) - n - 2;
	line[n++] = '\n';
	int fd = raw_open(LOG, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);
	if (fd < 0) return;
	if (write(fd, line, n) < 0) n = 0;
	raw_close(fd);
}

static struct encoder *find(int fd)
{
	if (fd < 0 || !__atomic_load_n(&open_encoders, __ATOMIC_ACQUIRE)) return NULL;
	struct encoder *hit = NULL;
	pthread_mutex_lock(&lock);
	for (int i = 0; i < 4; i++) if (encoders[i] && encoders[i]->fd == fd) hit = encoders[i];
	pthread_mutex_unlock(&lock);
	return hit;
}

static void sync_memory(struct memory *m, uint64_t flags)
{
	struct dma_buf_sync s = { .flags = flags };
	raw_ioctl(m->fd, DMA_BUF_IOCTL_SYNC, &s);
}

static void give_back(struct side *s)
{
	for (uint32_t i = 0; i < s->count; i++) {
		if (s->memory[i].at) munmap(s->memory[i].at, s->memory[i].size);
		raw_close(s->memory[i].fd);
	}
	memset(s->memory, 0, sizeof(s->memory));
	s->count = 0;
}

static void release(struct encoder *e, uint32_t type)
{
	struct side *s = &e->side[type == PACKETS];
	struct v4l2_requestbuffers none = { .type = type, .memory = V4L2_MEMORY_DMABUF };
	if (!s->count) return;
	raw_ioctl(e->fd, VIDIOC_REQBUFS, &none);
	give_back(s);
}

static int start(const char *path, int flags)
{
	int fd = raw_open(NODE, O_RDWR | O_CLOEXEC | (flags & O_NONBLOCK), 0), slot = -1;
	if (fd < 0) return -1;
	struct encoder *e = calloc(1, sizeof(*e));
	int heap = raw_open(HEAP, O_RDWR | O_CLOEXEC, 0);
	if (e && heap >= 0) {
		e->fd = fd;
		e->heap = heap;
		pthread_mutex_lock(&lock);
		for (int i = 0; i < 4 && slot < 0; i++) if (!encoders[i]) encoders[slot = i] = e;
		if (slot >= 0) __atomic_add_fetch(&open_encoders, 1, __ATOMIC_RELEASE);
		pthread_mutex_unlock(&lock);
	}
	if (slot < 0) {
		say("no memory for the video chip: %s", strerror(errno));
		if (heap >= 0) raw_close(heap);
		free(e);
		raw_close(fd);
		errno = ENOMEM;
		return -1;
	}
	say("%s is the video chip", path);
	return fd;
}

static int unnamed(const struct v4l2_pix_format_mplane *p)
{
	return !p->colorspace && !p->ycbcr_enc && !p->quantization && !p->xfer_func;
}

static int set_format(struct encoder *e, struct v4l2_format *f)
{
	struct v4l2_pix_format_mplane *p = &f->fmt.pix_mp;
	uint32_t width = p->width, height = p->height, rows = (height + ROWS - 1) / ROWS * ROWS;
	if (f->type == PICTURES) {
		release(e, PICTURES);
		release(e, PACKETS);
		e->header_size = 0;
		e->plain = p->pixelformat == V4L2_PIX_FMT_NV12 && unnamed(p);
	} else e->hevc = p->pixelformat == V4L2_PIX_FMT_HEVC;
	uint32_t wanted = p->pixelformat;
	p->num_planes = 1;
	int named = e->plain && unnamed(p);
	if (named) {
		p->colorspace = V4L2_COLORSPACE_REC709;
		p->ycbcr_enc = V4L2_YCBCR_ENC_709;
		p->xfer_func = V4L2_XFER_FUNC_709;
		p->quantization = V4L2_QUANTIZATION_FULL_RANGE;
	}
	if (raw_ioctl(e->fd, VIDIOC_S_FMT, f)) {
		int why = errno;
		say("format %.4s %ux%u refused: %s", (char *)&wanted, width, height, strerror(why));
		errno = why;
		return -1;
	}
	uint32_t line = p->plane_fmt[0].bytesperline, size = p->plane_fmt[0].sizeimage;
	say("format %.4s %ux%u: the chip says %.4s %ux%u, line %u, %u bytes, colours %u %u %u %u%s", (char *)&wanted, width, height, (char *)&p->pixelformat, p->width, p->height, line, size, p->colorspace, p->ycbcr_enc, p->xfer_func, p->quantization, named ? " named here" : "");
	e->side[f->type == PACKETS].size = size;
	if (f->type != PICTURES) return 0;
	if (p->pixelformat != wanted || line < width || (wanted == V4L2_PIX_FMT_NV12 && (uint64_t)line * rows * 3 / 2 > size)) {
		say("this layout is not known here");
		errno = EINVAL;
		return -1;
	}
	if (wanted == V4L2_PIX_FMT_NV12) p->height = rows;
	return 0;
}

static int get_memory(struct encoder *e, struct side *s)
{
	size_t size = (s->size + 4095ul) & ~4095ul;
	for (uint32_t i = 0; i < s->count; i++) s->memory[i].fd = -1;
	for (uint32_t i = 0; i < s->count; i++) {
		struct dma_heap_allocation_data a = { .len = size, .fd_flags = O_RDWR | O_CLOEXEC };
		if (!size || raw_ioctl(e->heap, DMA_HEAP_IOCTL_ALLOC, &a)) return -1;
		s->memory[i].fd = a.fd;
		void *at = raw_mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, a.fd, 0);
		if (at == MAP_FAILED) return -1;
		s->memory[i].at = at;
		s->memory[i].size = size;
	}
	return 0;
}

static int request(struct encoder *e, struct v4l2_requestbuffers *r)
{
	struct side *s = &e->side[r->type == PACKETS];
	struct v4l2_requestbuffers q = { .count = r->count, .type = r->type, .memory = V4L2_MEMORY_DMABUF };
	release(e, r->type);
	if (r->type == PACKETS && q.count) q.count = ROOM;
	else if (q.count > 3) q.count = 3;
	if (raw_ioctl(e->fd, VIDIOC_REQBUFS, &q)) return -1;
	s->count = q.count < ROOM ? q.count : ROOM;
	if (r->count && r->type == PACKETS && s->count < ROOM) {
		say("the chip has room for %u packets, Steam needs %u", s->count, ROOM);
		release(e, r->type);
		errno = ENOMEM;
		return -1;
	}
	if (r->count && get_memory(e, s)) {
		say("no memory for %u buffers of %u bytes", s->count, s->size);
		release(e, r->type);
		errno = ENOMEM;
		return -1;
	}
	for (uint32_t i = 0; r->type == PICTURES && i < s->count; i++) sync_memory(&s->memory[i], DMA_BUF_SYNC_START | DMA_BUF_SYNC_WRITE);
	say("%u buffers of %u bytes for %s, the chip has room for %u", s->count, s->size, r->type == PICTURES ? "pictures" : "packets", q.count);
	r->count = s->count;
	return 0;
}

static int describe(struct encoder *e, struct v4l2_buffer *b)
{
	struct side *s = &e->side[b->type == PACKETS];
	if (b->index >= s->count || !b->m.planes || !b->length) {
		errno = EINVAL;
		return -1;
	}
	b->flags = 0;
	b->length = 1;
	b->m.planes[0] = (struct v4l2_plane){ .length = s->memory[b->index].size, .m.mem_offset = (b->index + (b->type == PACKETS ? ROOM : 0) + 1) << 12 };
	return 0;
}

static int queue(struct encoder *e, struct v4l2_buffer *b)
{
	struct side *s = &e->side[b->type == PACKETS];
	if (b->index >= s->count || !b->m.planes) {
		errno = EINVAL;
		return -1;
	}
	struct memory *m = &s->memory[b->index];
	struct v4l2_plane p = { .length = m->size, .m.fd = m->fd };
	struct v4l2_buffer q = { .index = b->index, .type = b->type, .memory = V4L2_MEMORY_DMABUF, .timestamp = b->timestamp, .m.planes = &p, .length = 1 };
	if (b->type == PICTURES) p.bytesused = b->m.planes[0].bytesused ? b->m.planes[0].bytesused : s->size;
	sync_memory(m, DMA_BUF_SYNC_END | (b->type == PICTURES ? DMA_BUF_SYNC_WRITE : DMA_BUF_SYNC_READ));
	if (raw_ioctl(e->fd, VIDIOC_QBUF, &q)) {
		int why = errno;
		say("buffer %u of %s refused: %s", b->index, b->type == PICTURES ? "pictures" : "packets", strerror(why));
		errno = why;
		return -1;
	}
	if (b->type == PICTURES) e->pictures++;
	return 0;
}

static int has_picture(struct encoder *e, const unsigned char *d, size_t n)
{
	for (size_t i = 0; i + 3 < n; i++) {
		if (d[i] || d[i + 1] || d[i + 2] != 1) continue;
		int kind = e->hevc ? d[i + 3] >> 1 & 63 : d[i + 3] & 31;
		if (e->hevc ? kind < 32 : kind >= 1 && kind <= 5) return 1;
		i += 2;
	}
	return 0;
}

static int take(struct encoder *e, struct v4l2_buffer *b)
{
	struct side *s = &e->side[b->type == PACKETS];
	for (int tries = 0; tries < 8; tries++) {
		struct v4l2_plane p = { 0 };
		struct v4l2_buffer q = { .type = b->type, .memory = V4L2_MEMORY_DMABUF, .m.planes = &p, .length = 1 };
		if (raw_ioctl(e->fd, VIDIOC_DQBUF, &q)) return -1;
		if (q.index >= s->count) {
			errno = EIO;
			return -1;
		}
		struct memory *m = &s->memory[q.index];
		sync_memory(m, DMA_BUF_SYNC_START | (b->type == PICTURES ? DMA_BUF_SYNC_WRITE : DMA_BUF_SYNC_RW));
		if (b->type == PACKETS) {
			size_t n = p.bytesused > p.data_offset && p.bytesused <= m->size ? p.bytesused - p.data_offset : 0;
			char *at = m->at + (n ? p.data_offset : 0);
			if (!n || (!(q.flags & V4L2_BUF_FLAG_ERROR) && !has_picture(e, (unsigned char *)at, n))) {
				if (n && e->header_size + n <= sizeof(e->header)) {
					memcpy(e->header + e->header_size, at, n);
					e->header_size += n;
				}
				if (queue(e, &(struct v4l2_buffer){ .index = q.index, .type = PACKETS, .m.planes = &p })) return -1;
				struct pollfd wait = { .fd = e->fd, .events = POLLIN };
				if (raw_poll(&wait, 100) > 0) continue;
				errno = EAGAIN;
				return -1;
			}
			size_t extra = e->header_size + n <= m->size ? e->header_size : 0;
			if (m->at + extra != at) memmove(m->at + extra, at, n);
			memcpy(m->at, e->header, extra);
			e->header_size = 0;
			p.bytesused = n + extra;
			p.data_offset = 0;
			if (!e->packets++) say("the first picture is encoded, %u bytes", p.bytesused);
			struct pollfd wait = { .fd = e->fd, .events = POLLOUT };
			raw_poll(&wait, 20);
		}
		b->index = q.index;
		b->bytesused = q.bytesused;
		b->flags = q.flags;
		b->field = q.field;
		b->timestamp = q.timestamp;
		b->sequence = q.sequence;
		b->memory = V4L2_MEMORY_MMAP;
		if (b->m.planes && b->length) {
			b->m.planes[0].bytesused = p.bytesused;
			b->m.planes[0].length = m->size;
			b->m.planes[0].data_offset = 0;
		}
		return 0;
	}
	errno = EAGAIN;
	return -1;
}

static int pass(struct encoder *e, unsigned long request, void *arg)
{
	int answer = raw_ioctl(e->fd, request, arg);
	if (answer >= 0) return answer;
	int why = errno;
	if (request == VIDIOC_S_CTRL) say("setting %#x = %d: %s", ((struct v4l2_control *)arg)->id, ((struct v4l2_control *)arg)->value, strerror(why));
	else say("call %#lx: %s", request, strerror(why));
	errno = why;
	return answer;
}

EXPORT int ioctl(int fd, unsigned long request_, ...)
{
	va_list list;
	va_start(list, request_);
	void *arg = va_arg(list, void *);
	va_end(list);
	struct encoder *e = find(fd);
	if (!e) return raw_ioctl(fd, request_, arg);
	unsigned long number = (uint32_t)request_;
	uint32_t type = number == VIDIOC_S_FMT ? ((struct v4l2_format *)arg)->type : number == VIDIOC_REQBUFS ? ((struct v4l2_requestbuffers *)arg)->type :
		number == VIDIOC_QUERYBUF || number == VIDIOC_QBUF || number == VIDIOC_DQBUF ? ((struct v4l2_buffer *)arg)->type : 0;
	if (type != PICTURES && type != PACKETS) return pass(e, number, arg);
	switch (number) {
	case VIDIOC_S_FMT: return set_format(e, arg);
	case VIDIOC_REQBUFS: return request(e, arg);
	case VIDIOC_QUERYBUF: return describe(e, arg);
	case VIDIOC_QBUF: return queue(e, arg);
	default: return take(e, arg);
	}
}

static int opened(const char *path, int flags, mode_t mode)
{
	if (path && !strcmp(path, NAME)) {
		int fd = start(path, flags);
		if (fd >= 0) return fd;
	}
	return raw_open(path, flags, mode);
}

#define OPEN(name) EXPORT int name(const char *path, int flags, ...) \
{ \
	mode_t mode = 0; \
	if ((flags & O_CREAT) || (flags & O_TMPFILE) == O_TMPFILE) { \
		va_list list; \
		va_start(list, flags); \
		mode = va_arg(list, int); \
		va_end(list); \
	} \
	return opened(path, flags, mode); \
}
OPEN(open)
OPEN(open64)

static void *mapped(void *at, size_t size, int prot, int flags, int fd, off_t offset)
{
	struct encoder *e = flags & MAP_ANONYMOUS ? NULL : find(fd);
	if (!e) return raw_mmap(at, size, prot, flags, fd, offset);
	uint32_t place = (offset >> 12) - 1;
	struct side *s = &e->side[place >= ROOM];
	if (place >= 2 * ROOM || place % ROOM >= s->count || size > s->memory[place % ROOM].size) {
		errno = EINVAL;
		return MAP_FAILED;
	}
	return raw_mmap(at, size, prot, flags, s->memory[place % ROOM].fd, 0);
}

EXPORT void *mmap(void *at, size_t size, int prot, int flags, int fd, off_t offset) { return mapped(at, size, prot, flags, fd, offset); }
EXPORT void *mmap64(void *at, size_t size, int prot, int flags, int fd, off_t offset) { return mapped(at, size, prot, flags, fd, offset); }

EXPORT int close(int fd)
{
	struct encoder *e = find(fd);
	if (e) {
		pthread_mutex_lock(&lock);
		for (int i = 0; i < 4; i++) if (encoders[i] == e) encoders[i] = NULL;
		__atomic_sub_fetch(&open_encoders, 1, __ATOMIC_RELEASE);
		pthread_mutex_unlock(&lock);
		say("closed after %u pictures and %u packets", e->pictures, e->packets);
		int answer = raw_close(fd);
		give_back(&e->side[0]);
		give_back(&e->side[1]);
		raw_close(e->heap);
		free(e);
		return answer;
	}
	return raw_close(fd);
}

#ifndef FAKE
__attribute__((constructor)) static void only_here(void)
{
	const char *all = getenv("LD_PRELOAD");
	if (!all) return;
	char *rest = calloc(1, strlen(all) + 1), *copy = strdup(all), *more = NULL;
	if (!rest || !copy) return;
	for (char *one = strtok_r(copy, ": ", &more); one; one = strtok_r(NULL, ": ", &more)) {
		const char *name = strrchr(one, '/');
		if (!strcmp(name ? name + 1 : one, "recorder.so")) continue;
		if (*rest) strcat(rest, ":");
		strcat(rest, one);
	}
	if (*rest) setenv("LD_PRELOAD", rest, 1);
	else unsetenv("LD_PRELOAD");
	free(copy);
	free(rest);
}
#endif
