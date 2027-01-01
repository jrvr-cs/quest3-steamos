#define _GNU_SOURCE
#include <dlfcn.h>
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
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

#define NODE "/dev/quest3-decoder"
#define HEAP "/dev/dma_heap/system"
#define LOG "/tmp/quest3-decoder.log"
#define PACKETS V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE
#define PICTURES V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE
#define ROOM 32
#define PACKED v4l2_fourcc('Q', '0', '8', 'C')
#define CHIP_PACKED v4l2_fourcc('Q', '1', '2', 'C')
#define PACKED_10 v4l2_fourcc('Q', '1', '0', 'C')
#define PLAIN_10 v4l2_fourcc('P', '0', '1', '0')
#define AT_ONCE 0x992003
#define RATE 0x992005
#define SPEED 0x992006
#define RANK 0x99202a
#define PER_SECOND 90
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

struct memory { int fd, queued; char *at; size_t size; };
struct pair { int from, to; char *in, *out; size_t in_size, out_size; ino_t who; };
struct decoder {
	int fd, heap;
	struct pair pair[ROOM];
	size_t ten_size, eight_size;
	double spent, longest;
	unsigned turned;
	struct memory memory[ROOM];
	uint32_t count, size;
	struct v4l2_control kept[16];
	int kept_count, ready, showing, changing, last;
	int ten;
	unsigned packets, pictures, damaged, changes;
};

static struct decoder *decoders[4];
static int open_decoders;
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

static int hand_set(void **entry, void *value)
{
	uintptr_t size = sysconf(_SC_PAGESIZE), page = (uintptr_t)entry & ~(size - 1);
	if (mprotect((void *)page, size, PROT_READ | PROT_WRITE)) return 0;
	*entry = value;
	return 1;
}

#include "decoder_hand.h"
#include "decoder_ten.h"

static struct decoder *find(int fd)
{
	if (fd < 0 || !__atomic_load_n(&open_decoders, __ATOMIC_ACQUIRE)) return NULL;
	struct decoder *hit = NULL;
	pthread_mutex_lock(&lock);
	for (int i = 0; i < 4; i++) if (decoders[i] && decoders[i]->fd == fd) hit = decoders[i];
	pthread_mutex_unlock(&lock);
	return hit;
}

static void sync_memory(struct memory *m, uint64_t flags)
{
	struct dma_buf_sync s = { .flags = flags | DMA_BUF_SYNC_WRITE };
	raw_ioctl(m->fd, DMA_BUF_IOCTL_SYNC, &s);
	m->queued = flags == DMA_BUF_SYNC_END;
}

static void give_back(struct decoder *d)
{
	for (uint32_t i = 0; i < d->count; i++) {
		if (d->memory[i].at) munmap(d->memory[i].at, d->memory[i].size);
		if (d->memory[i].fd >= 0) raw_close(d->memory[i].fd);
	}
	memset(d->memory, 0, sizeof(d->memory));
	d->count = 0;
}

static void part(struct decoder *d)
{
	for (int i = 0; i < ROOM; i++) {
		struct pair *p = &d->pair[i];
		if (p->in) {
			munmap(p->in, p->in_size);
			raw_close(p->from);
		}
		if (p->out) munmap(p->out, p->out_size);
	}
	memset(d->pair, 0, sizeof(d->pair));
}

static int join(struct decoder *d, struct pair *p, int to)
{
	struct stat now;
	if (fstat(to, &now)) return -1;
	if (p->out && (p->who != now.st_ino || p->out_size != d->eight_size)) {
		munmap(p->out, p->out_size);
		p->out = NULL;
	}
	if (!p->in) {
		struct dma_heap_allocation_data a = { .len = d->ten_size, .fd_flags = O_RDWR | O_CLOEXEC };
		if (raw_ioctl(d->heap, DMA_HEAP_IOCTL_ALLOC, &a)) return -1;
		void *at = raw_mmap(NULL, a.len, PROT_READ, MAP_SHARED, a.fd, 0);
		if (at == MAP_FAILED) {
			raw_close(a.fd);
			return -1;
		}
		p->in = at, p->in_size = a.len, p->from = a.fd;
	}
	if (!p->out) {
		void *at = raw_mmap(NULL, d->eight_size, PROT_READ | PROT_WRITE, MAP_SHARED, to, 0);
		if (at == MAP_FAILED) return -1;
		p->out = at, p->out_size = d->eight_size, p->who = now.st_ino;
	}
	p->to = to;
	return 0;
}

static double moment(void)
{
	struct timespec now;
	clock_gettime(CLOCK_MONOTONIC, &now);
	return now.tv_sec * 1e3 + now.tv_nsec / 1e6;
}

static void rest_until(double then)
{
	struct timespec at = { then / 1e3 };
	at.tv_nsec = (then - at.tv_sec * 1e3) * 1e6;
	while (clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &at, NULL) == EINTR) continue;
}

#include "decoder_steady.h"

static void turn(struct decoder *d, struct pair *p)
{
	double before = moment();
	struct dma_buf_sync read = { .flags = DMA_BUF_SYNC_START | DMA_BUF_SYNC_READ }, write = { .flags = DMA_BUF_SYNC_START | DMA_BUF_SYNC_WRITE };
	raw_ioctl(p->from, DMA_BUF_IOCTL_SYNC, &read);
	raw_ioctl(p->to, DMA_BUF_IOCTL_SYNC, &write);
	ten_to_eight(p->in, p->out, d->eight_size);
	read.flags = DMA_BUF_SYNC_END | DMA_BUF_SYNC_READ;
	write.flags = DMA_BUF_SYNC_END | DMA_BUF_SYNC_WRITE;
	raw_ioctl(p->to, DMA_BUF_IOCTL_SYNC, &write);
	raw_ioctl(p->from, DMA_BUF_IOCTL_SYNC, &read);
	double took = moment() - before;
	d->spent += took;
	if (took > d->longest) d->longest = took;
	if (++d->turned != 30 && d->turned % 720) return;
	unsigned count = d->turned == 30 || d->turned == 720 ? d->turned == 30 ? 30 : 690 : 720;
	say("10 bits turned into 8: %.1f ms each, %.1f ms at most, %zu bytes", d->spent / count, d->longest, d->eight_size);
	d->spent = d->longest = 0;
}

static int start(int flags)
{
	int fd = raw_open(NODE, O_RDWR | O_CLOEXEC | (flags & O_NONBLOCK), 0), slot = -1;
	if (fd < 0) return -1;
	struct decoder *d = calloc(1, sizeof(*d));
	int heap = raw_open(HEAP, O_RDWR | O_CLOEXEC, 0);
	if (d && heap >= 0) {
		d->fd = fd;
		d->heap = heap;
		pthread_mutex_lock(&lock);
		for (int i = 0; i < 4 && slot < 0; i++) if (!decoders[i]) decoders[slot = i] = d;
		if (slot >= 0) __atomic_add_fetch(&open_decoders, 1, __ATOMIC_RELEASE);
		pthread_mutex_unlock(&lock);
	}
	if (slot < 0) {
		say("no memory for the video chip: %s", strerror(errno));
		if (heap >= 0) raw_close(heap);
		free(d);
		raw_close(fd);
		errno = ENOMEM;
		return -1;
	}
	say("the video chip is open");
	return fd;
}

static int set(struct decoder *d, uint32_t id, int32_t value)
{
	struct v4l2_control c = { .id = id, .value = value };
	int answer = raw_ioctl(d->fd, VIDIOC_S_CTRL, &c);
	if (!answer) return 0;
	int why = errno;
	say("setting %#x = %d: %s", id, value, strerror(why));
	errno = why;
	return answer;
}

static int keep(struct decoder *d, struct v4l2_control *c)
{
	int i = 0;
	if (d->ready && set(d, c->id, c->value)) return -1;
	while (i < d->kept_count && d->kept[i].id != c->id) i++;
	if (i == 16) return 0;
	d->kept[i] = *c;
	if (i == d->kept_count) d->kept_count++;
	return 0;
}

static void stream_size(struct decoder *d, struct v4l2_format *f)
{
	struct v4l2_format in = { .type = PACKETS };
	if (raw_ioctl(d->fd, VIDIOC_G_FMT, &in) || !in.fmt.pix_mp.width || !in.fmt.pix_mp.height) return;
	f->fmt.pix_mp.width = in.fmt.pix_mp.width;
	f->fmt.pix_mp.height = in.fmt.pix_mp.height;
}

static int get_format(struct decoder *d, struct v4l2_format *f)
{
	if (raw_ioctl(d->fd, VIDIOC_G_FMT, f)) return -1;
	struct v4l2_pix_format_mplane *p = &f->fmt.pix_mp;
	if (f->type != PICTURES) return 0;
	stream_size(d, f);
	if (p->pixelformat == CHIP_PACKED) p->pixelformat = V4L2_PIX_FMT_NV12;
	if (p->pixelformat == PACKED_10 || p->pixelformat == PLAIN_10) p->pixelformat = d->ten ? V4L2_PIX_FMT_NV12 : PLAIN_10;
	return 0;
}

static int is_ten(const unsigned char *at, size_t size)
{
	if (size > 512) size = 512;
	for (size_t i = 0; i + 6 < size; i++) if (!at[i] && !at[i + 1] && at[i + 2] == 1 && (at[i + 3] >> 1 & 63) == 33) return (at[i + 6] & 31) == 2;
	return -1;
}

static int set_format(struct decoder *d, unsigned long number, struct v4l2_format *f)
{
	struct v4l2_pix_format_mplane *p = &f->fmt.pix_mp;
	uint32_t wanted = p->pixelformat, width = p->width, height = p->height;
	int plain = f->type == PICTURES && wanted == PACKED && d->ten;
	uint32_t chip = plain ? PLAIN_10 : f->type == PICTURES && wanted == PACKED ? CHIP_PACKED : wanted;
	p->pixelformat = chip;
	p->num_planes = 1;
	if (raw_ioctl(d->fd, number, f)) {
		int why = errno;
		p->pixelformat = wanted;
		say("format %.4s %ux%u refused: %s", (char *)&wanted, width, height, strerror(why));
		errno = why;
		return -1;
	}
	if (number == VIDIOC_S_FMT) say("format %.4s %ux%u: the chip says %.4s %ux%u, line %u, %u bytes", (char *)&wanted, width, height, (char *)&p->pixelformat, p->width, p->height, p->plane_fmt[0].bytesperline, p->plane_fmt[0].sizeimage);
	if (p->pixelformat != chip) {
		say("the chip does not know this format");
		errno = EINVAL;
		return -1;
	}
	p->pixelformat = wanted;
	if (f->type == PICTURES) {
		uint32_t line = p->plane_fmt[0].bytesperline / 2, rows = (p->height + 31) & ~31u;
		size_t whole = (size_t)p->plane_fmt[0].sizeimage;
		if (plain) {
			p->plane_fmt[0].bytesperline = line;
			p->plane_fmt[0].sizeimage = line * rows * 3 / 2;
			if (whole < (size_t)line * rows * 3) {
				say("pictures with 10 bits are smaller than expected: %zu bytes", whole);
				errno = EINVAL;
				return -1;
			}
		}
		if (number == VIDIOC_S_FMT) {
			part(d);
			d->ten_size = plain ? (whole + 4095) & ~(size_t)4095 : 0;
			d->eight_size = plain ? p->plane_fmt[0].sizeimage : 0;
			hand_plain(plain ? line : 0, line * rows);
			if (plain) say("the video has 10 bits, each picture is turned into 8 bits here");
		}
		stream_size(d, f);
		return 0;
	}
	if (number != VIDIOC_S_FMT) return 0;
	d->size = p->plane_fmt[0].sizeimage;
	d->ready = 1;
	for (int i = 0; i < d->kept_count; i++) set(d, d->kept[i].id, d->kept[i].value);
	set(d, AT_ONCE, 1);
	set(d, RANK, 0);
	set(d, RATE, PER_SECOND << 16);
	set(d, SPEED, PER_SECOND << 16);
	return 0;
}

static int get_memory(struct decoder *d)
{
	size_t size = (d->size + 4095ul) & ~4095ul;
	for (uint32_t i = 0; i < d->count; i++) d->memory[i].fd = -1;
	for (uint32_t i = 0; i < d->count; i++) {
		struct dma_heap_allocation_data a = { .len = size, .fd_flags = O_RDWR | O_CLOEXEC };
		if (!size || raw_ioctl(d->heap, DMA_HEAP_IOCTL_ALLOC, &a)) return -1;
		d->memory[i].fd = a.fd;
		void *at = raw_mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, a.fd, 0);
		if (at == MAP_FAILED) return -1;
		d->memory[i].at = at;
		d->memory[i].size = size;
		sync_memory(&d->memory[i], DMA_BUF_SYNC_START);
	}
	return 0;
}

static int request(struct decoder *d, struct v4l2_requestbuffers *r)
{
	struct v4l2_requestbuffers q = { .count = r->count > ROOM ? ROOM : r->count, .type = r->type, .memory = V4L2_MEMORY_DMABUF };
	int packets = r->type == PACKETS;
	if (raw_ioctl(d->fd, VIDIOC_REQBUFS, &q)) {
		int why = errno;
		say("%u buffers for %s refused: %s", r->count, packets ? "packets" : "pictures", strerror(why));
		errno = why;
		return -1;
	}
	if (packets) {
		give_back(d);
		d->count = q.count < ROOM ? q.count : ROOM;
		if (d->count && get_memory(d)) {
			say("no memory for %u buffers of %u bytes", d->count, d->size);
			q.count = 0;
			raw_ioctl(d->fd, VIDIOC_REQBUFS, &q);
			give_back(d);
			errno = ENOMEM;
			return -1;
		}
		q.count = d->count;
	}
	if (r->count) say("%u buffers for %s, wanted %u", q.count, packets ? "packets" : "pictures", r->count);
	if (!packets) part(d);
	r->count = q.count;
	return 0;
}

static int describe(struct decoder *d, struct v4l2_buffer *b)
{
	if (b->index >= d->count || !b->m.planes || !b->length) {
		errno = EINVAL;
		return -1;
	}
	b->flags = d->memory[b->index].queued ? V4L2_BUF_FLAG_QUEUED : 0;
	b->length = 1;
	b->m.planes[0] = (struct v4l2_plane){ .length = d->memory[b->index].size, .m.mem_offset = (b->index + 1) << 12 };
	return 0;
}

static int queue(struct decoder *d, struct v4l2_buffer *b)
{
	struct memory *m = &d->memory[b->index < ROOM ? b->index : 0];
	if (b->index >= d->count || !b->m.planes || !b->length || b->m.planes[0].bytesused > m->size) {
		errno = EINVAL;
		return -1;
	}
	int ten = is_ten((unsigned char *)m->at, b->m.planes[0].bytesused);
	if (ten >= 0) d->ten = ten;
	struct v4l2_plane p = { .length = m->size, .bytesused = b->m.planes[0].bytesused, .m.fd = m->fd };
	struct v4l2_buffer q = { .index = b->index, .type = PACKETS, .memory = V4L2_MEMORY_DMABUF, .timestamp = b->timestamp, .m.planes = &p, .length = 1 };
	sync_memory(m, DMA_BUF_SYNC_END);
	if (raw_ioctl(d->fd, VIDIOC_QBUF, &q)) {
		int why = errno;
		sync_memory(m, DMA_BUF_SYNC_START);
		say("packet %u of %u bytes refused: %s", d->packets, p.bytesused, strerror(why));
		errno = why;
		return -1;
	}
	d->packets++;
	return 0;
}

static int take(struct decoder *d, struct v4l2_buffer *b)
{
	struct v4l2_plane p = { 0 };
	struct v4l2_buffer q = { .type = PACKETS, .memory = V4L2_MEMORY_DMABUF, .m.planes = &p, .length = 1 };
	if (raw_ioctl(d->fd, VIDIOC_DQBUF, &q)) return -1;
	if (q.index >= d->count) {
		errno = EIO;
		return -1;
	}
	sync_memory(&d->memory[q.index], DMA_BUF_SYNC_START);
	b->index = q.index;
	b->bytesused = q.bytesused;
	b->flags = q.flags;
	b->field = q.field;
	b->timestamp = q.timestamp;
	b->sequence = q.sequence;
	b->memory = V4L2_MEMORY_MMAP;
	if (b->m.planes && b->length) b->m.planes[0] = (struct v4l2_plane){ .bytesused = p.bytesused, .length = d->memory[q.index].size, .m.mem_offset = (q.index + 1) << 12 };
	return 0;
}

static int queue_picture(struct decoder *d, struct v4l2_buffer *b)
{
	struct v4l2_plane p = { 0 };
	struct v4l2_buffer q = *b;
	if (d->ten_size) {
		if (b->index >= ROOM || !b->m.planes || !b->length || b->m.planes[0].length < d->eight_size) {
			errno = EINVAL;
			return -1;
		}
		if (join(d, &d->pair[b->index], b->m.planes[0].m.fd)) {
			int why = errno;
			say("no memory to turn picture buffer %u into 8 bits: %s", b->index, strerror(why));
			errno = why;
			return -1;
		}
		p = (struct v4l2_plane){ .length = d->pair[b->index].in_size, .m.fd = d->pair[b->index].from };
		q.m.planes = &p;
		q.length = 1;
	}
	int answer = raw_ioctl(d->fd, VIDIOC_QBUF, d->ten_size ? &q : b);
	if (!answer) return 0;
	int why = errno;
	struct v4l2_format f = { .type = PICTURES };
	long have = b->m.planes && b->length ? (long)lseek(b->m.planes[0].m.fd, 0, SEEK_END) : -1;
	raw_ioctl(d->fd, VIDIOC_G_FMT, &f);
	say("picture buffer %u of %ld bytes refused, the chip needs %u: %s", b->index, have, f.fmt.pix_mp.plane_fmt[0].sizeimage, strerror(why));
	errno = why;
	return answer;
}

static int take_picture(struct decoder *d, struct v4l2_buffer *b)
{
	if (raw_ioctl(d->fd, VIDIOC_DQBUF, b)) return -1;
	struct pair *pair = d->ten_size && b->index < ROOM ? &d->pair[b->index] : NULL;
	if (pair && pair->in && pair->out && b->m.planes && b->length) {
		struct v4l2_plane *p = b->m.planes;
		if (p->bytesused) {
			turn(d, pair);
			p->bytesused = d->eight_size;
		}
		p->length = d->eight_size;
		p->m.fd = pair->to;
	}
	if (b->flags & V4L2_BUF_FLAG_LAST) d->last = 1;
	if (b->flags & V4L2_BUF_FLAG_ERROR) {
		if (!(d->damaged++ & 63)) say("picture %u is damaged, %u so far", d->pictures, d->damaged);
	} else if (b->m.planes && b->length && b->m.planes[0].bytesused && !d->pictures++) say("the first picture is decoded, after %u packets", d->packets);
	return 0;
}

static void finish_size(struct decoder *d)
{
	unsigned dropped = 0;
	while (d->changing && !d->last && dropped < 64) {
		struct pollfd wait = { .fd = d->fd, .events = POLLIN };
		struct v4l2_plane p = { 0 };
		struct v4l2_buffer b = { .type = PICTURES, .memory = V4L2_MEMORY_DMABUF, .m.planes = &p, .length = 1 };
		if (raw_poll(&wait, 100) <= 0 || !(wait.revents & POLLIN) || raw_ioctl(d->fd, VIDIOC_DQBUF, &b)) break;
		if (b.flags & V4L2_BUF_FLAG_LAST) d->last = 1;
		dropped++;
	}
	if (d->changing) say("the old size ended %s, %u buffers left out", d->last ? "properly" : "without its last picture", dropped);
	d->changing = d->last = 0;
}

static int stream(struct decoder *d, unsigned long number, int *type)
{
	if (*type == PICTURES && number == VIDIOC_STREAMOFF && d->showing) finish_size(d);
	int answer = raw_ioctl(d->fd, number, type), why = errno, packets = *type == PACKETS;
	say("%s %s%s%s", packets ? "packets" : "pictures", number == VIDIOC_STREAMON ? "on" : "off", answer ? ": " : "", answer ? strerror(why) : "");
	if (!answer && packets && number == VIDIOC_STREAMOFF) {
		for (uint32_t i = 0; i < d->count; i++) if (d->memory[i].queued) sync_memory(&d->memory[i], DMA_BUF_SYNC_START);
	}
	if (!answer && !packets) d->showing = number == VIDIOC_STREAMON;
	errno = why;
	return answer;
}

static int event(struct decoder *d, struct v4l2_event *e)
{
	if (raw_ioctl(d->fd, VIDIOC_DQEVENT, e)) return -1;
	if (e->type != V4L2_EVENT_SOURCE_CHANGE) return 0;
	struct v4l2_format f = { .type = PACKETS };
	raw_ioctl(d->fd, VIDIOC_G_FMT, &f);
	d->changes++;
	d->changing = d->showing;
	say("the stream is %ux%u now, after %u packets and %u pictures", f.fmt.pix_mp.width, f.fmt.pix_mp.height, d->packets, d->pictures);
	return 0;
}

static int pass(struct decoder *d, unsigned long number, void *arg)
{
	int answer = raw_ioctl(d->fd, number, arg);
	if (answer >= 0) return answer;
	int why = errno;
	say("call %#lx: %s", number, strerror(why));
	errno = why;
	return answer;
}

EXPORT int ioctl(int fd, unsigned long request_, ...)
{
	va_list list;
	va_start(list, request_);
	void *arg = va_arg(list, void *);
	va_end(list);
	struct decoder *d = find(fd);
	if (!d) return raw_ioctl(fd, request_, arg);
	unsigned long number = (uint32_t)request_;
	switch (number) {
	case VIDIOC_S_CTRL: return keep(d, arg);
	case VIDIOC_G_FMT: return get_format(d, arg);
	case VIDIOC_S_FMT: case VIDIOC_TRY_FMT: return set_format(d, number, arg);
	case VIDIOC_REQBUFS: return request(d, arg);
	case VIDIOC_STREAMON: case VIDIOC_STREAMOFF: return stream(d, number, arg);
	case VIDIOC_DQEVENT: return event(d, arg);
	case VIDIOC_QUERYBUF: return ((struct v4l2_buffer *)arg)->type == PACKETS ? describe(d, arg) : pass(d, number, arg);
	case VIDIOC_QBUF: return ((struct v4l2_buffer *)arg)->type == PACKETS ? queue(d, arg) : queue_picture(d, arg);
	case VIDIOC_DQBUF: return ((struct v4l2_buffer *)arg)->type == PACKETS ? take(d, arg) : take_picture(d, arg);
	default: return pass(d, number, arg);
	}
}

static int opened(const char *path, int flags, mode_t mode)
{
	if (path && !strcmp(path, NODE)) return start(flags);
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
	struct decoder *d = flags & MAP_ANONYMOUS ? NULL : find(fd);
	if (!d) return raw_mmap(at, size, prot, flags, fd, offset);
	uint32_t place = (offset >> 12) - 1;
	if (place >= d->count || size > d->memory[place].size) {
		errno = EINVAL;
		return MAP_FAILED;
	}
	return raw_mmap(at, size, prot, flags, d->memory[place].fd, 0);
}

EXPORT void *mmap(void *at, size_t size, int prot, int flags, int fd, off_t offset) { return mapped(at, size, prot, flags, fd, offset); }
EXPORT void *mmap64(void *at, size_t size, int prot, int flags, int fd, off_t offset) { return mapped(at, size, prot, flags, fd, offset); }

EXPORT int close(int fd)
{
	struct decoder *d = find(fd);
	if (!d) return raw_close(fd);
	pthread_mutex_lock(&lock);
	for (int i = 0; i < 4; i++) if (decoders[i] == d) decoders[i] = NULL;
	__atomic_sub_fetch(&open_decoders, 1, __ATOMIC_RELEASE);
	pthread_mutex_unlock(&lock);
	say("closed after %u packets, %u pictures, %u damaged, %u sizes", d->packets, d->pictures, d->damaged, d->changes);
	int answer = raw_close(fd);
	give_back(d);
	part(d);
	raw_close(d->heap);
	free(d);
	return answer;
}

#ifndef FAKE
EXPORT void *VR_GetGenericInterface(const char *name, int *error)
{
	static void *(*real)(const char *, int *);
	pthread_mutex_lock(&lock);
	if (!real) real = (void *(*)(const char *, int *))dlsym(RTLD_NEXT, "VR_GetGenericInterface");
	pthread_mutex_unlock(&lock);
	void *face = real ? real(name, error) : NULL;
	pthread_mutex_lock(&lock);
	if (name) hand(face, name);
	if (name) steady(face, name);
	pthread_mutex_unlock(&lock);
	return face;
}

__attribute__((constructor)) static void only_here(void)
{
	const char *all = getenv("LD_PRELOAD");
	if (!all) return;
	char *rest = calloc(1, strlen(all) + 1), *copy = strdup(all), *more = NULL;
	if (!rest || !copy) return;
	for (char *one = strtok_r(copy, ": ", &more); one; one = strtok_r(NULL, ": ", &more)) {
		const char *name = strrchr(one, '/');
		if (!strcmp(name ? name + 1 : one, "decoder.so")) continue;
		if (*rest) strcat(rest, ":");
		strcat(rest, one);
	}
	if (*rest) setenv("LD_PRELOAD", rest, 1);
	else unsetenv("LD_PRELOAD");
	free(copy);
	free(rest);
}
#endif
