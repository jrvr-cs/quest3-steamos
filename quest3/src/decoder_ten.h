#ifdef __aarch64__
#include <arm_neon.h>
#endif
#define TEN_HELPERS 2
#define TEN_PART 65536

static struct { const uint16_t *from; uint8_t *to; size_t size, next; unsigned number, working; } ten_job;
static pthread_mutex_t ten_lock = PTHREAD_MUTEX_INITIALIZER, ten_turn = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t ten_start = PTHREAD_COND_INITIALIZER, ten_end = PTHREAD_COND_INITIALIZER;
static int ten_helpers = -1;

static void ten_part(const uint16_t *from, uint8_t *to, size_t size)
{
	size_t i = 0;
#ifdef __aarch64__
	for (; i + 32 <= size; i += 32) {
		uint16x8x4_t in = vld1q_u16_x4(from + i);
		uint8x16x2_t out;
		out.val[0] = vqrshrn_high_n_u16(vqrshrn_n_u16(in.val[0], 8), in.val[1], 8);
		out.val[1] = vqrshrn_high_n_u16(vqrshrn_n_u16(in.val[2], 8), in.val[3], 8);
		vst1q_u8_x2(to + i, out);
	}
#endif
	for (; i < size; i++) to[i] = from[i] >= 0xff80 ? 255 : (from[i] + 128) >> 8;
}

static void ten_work(void)
{
	for (;;) {
		size_t at = __atomic_fetch_add(&ten_job.next, TEN_PART, __ATOMIC_RELAXED);
		if (at >= ten_job.size) return;
		ten_part(ten_job.from + at, ten_job.to + at, ten_job.size - at < TEN_PART ? ten_job.size - at : TEN_PART);
	}
}

static void *ten_helper(void *nothing)
{
	unsigned seen = 0;
	pthread_mutex_lock(&ten_lock);
	for (;;) {
		while (ten_job.number == seen) pthread_cond_wait(&ten_start, &ten_lock);
		seen = ten_job.number;
		pthread_mutex_unlock(&ten_lock);
		ten_work();
		pthread_mutex_lock(&ten_lock);
		if (!--ten_job.working) pthread_cond_signal(&ten_end);
	}
	return nothing;
}

static void ten_to_eight(const void *from, void *to, size_t size)
{
	pthread_mutex_lock(&ten_turn);
	pthread_mutex_lock(&ten_lock);
	for (int i = ten_helpers < 0 ? ten_helpers = 0 : TEN_HELPERS; i < TEN_HELPERS; i++) {
		pthread_t helper;
		if (pthread_create(&helper, NULL, ten_helper, NULL)) break;
		pthread_setname_np(helper, "quest3-pixels");
		pthread_detach(helper);
		ten_helpers++;
	}
	ten_job.from = from;
	ten_job.to = to;
	ten_job.size = size;
	ten_job.next = 0;
	ten_job.working = ten_helpers;
	ten_job.number++;
	pthread_cond_broadcast(&ten_start);
	pthread_mutex_unlock(&ten_lock);
	ten_work();
	pthread_mutex_lock(&ten_lock);
	while (ten_job.working) pthread_cond_wait(&ten_end, &ten_lock);
	pthread_mutex_unlock(&ten_lock);
	pthread_mutex_unlock(&ten_turn);
}
