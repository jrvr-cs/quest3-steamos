#define TOLD_AFTER 2000000ull
#define TOLD_NEAR 1000000ull
#define TOLD_PATH "/dev/shm/q3told"

enum { TOLD_AS_BEFORE, TOLD_LATER, TOLD_AT_ONCE, TOLD_KINDS };
struct told {
	volatile uint64_t kind, count, before, near, sum;
};

static uint64_t told_kind(const struct told *t)
{
	uint64_t kind = t ? __atomic_load_n(&t->kind, __ATOMIC_ACQUIRE) : 0;
	return kind < TOLD_KINDS ? kind : TOLD_AS_BEFORE;
}

static uint64_t told_hold(uint64_t kind, uint64_t now, uint64_t refresh, uint64_t each, uint64_t deadline)
{
	uint64_t until = refresh + each + TOLD_AFTER;
	if (kind != TOLD_LATER || !refresh || !each || refresh > now || until <= now || until > deadline) return 0;
	return until - now;
}

static void told_note(struct told *t, uint64_t now, uint64_t refresh, uint64_t each)
{
	if (!t || !refresh || !each || now < refresh || now - refresh > 4 * each) return;
	uint64_t next = refresh + each;
	t->before += now < next;
	t->near += (now < next ? next - now : now - next) < TOLD_NEAR;
	t->sum += (now - refresh) / 1000;
	__atomic_store_n(&t->count, t->count + 1, __ATOMIC_RELEASE);
}
