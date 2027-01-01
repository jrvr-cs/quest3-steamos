#define HAND_SLOTS 128
#define HAND_BINS 17
#define HAND_KINDS 4
#define HAND_LEAST 200

struct hand_over {
	volatile uint64_t *from;
	uint64_t last, by;
	unsigned kinds[HAND_KINDS], ages[2][HAND_BINS], behind, count;
};
static struct hand_over hand_overs[HAND_SLOTS];

static void hand_told(volatile uint64_t *counter, uint64_t by, uint64_t now)
{
	__atomic_store_n(counter + 3, by, __ATOMIC_RELAXED);
	__atomic_store_n(counter + 4, now, __ATOMIC_RELEASE);
}

static void hand_seen(int slot, volatile uint64_t *counter, uint64_t asked, uint64_t self, uint64_t now)
{
	if (slot >= HAND_SLOTS) return;
	struct hand_over *h = &hand_overs[slot];
	uint64_t value = __atomic_load_n(counter, __ATOMIC_ACQUIRE);
	uint64_t at = __atomic_load_n(counter + 4, __ATOMIC_ACQUIRE), by = __atomic_load_n(counter + 3, __ATOMIC_RELAXED);
	if (!at || by == self) return;
	if (h->from != counter || h->by != by || value < h->last) {
		memset(h, 0, sizeof(*h));
		h->from = counter;
		h->by = by;
		h->last = value;
		return;
	}
	uint64_t more = value - h->last, age = now > at ? (now - at) / 1000000 : 0;
	h->last = value;
	h->kinds[more < HAND_KINDS ? more : HAND_KINDS - 1]++;
	h->ages[more > 0][age < HAND_BINS ? age : HAND_BINS - 1]++;
	h->behind += asked < value;
	h->count++;
}

static int hand_line(struct hand_over *h, char *text, int size)
{
	if (h->count < HAND_LEAST || h->kinds[0] == h->count) return 0;
	int used = snprintf(text, size, "program %llu: new pictures at each refresh 0:%u 1:%u 2:%u 3+:%u; not used yet: %u",
	                    (unsigned long long)h->by, h->kinds[0], h->kinds[1], h->kinds[2], h->kinds[3], h->behind);
	for (int kind = 1; kind >= 0; kind--) {
		used += snprintf(text + used, size - used, kind ? "; new ones were ready before (ms: pictures)" : "; where none was new, the last was ready before");
		for (int i = 0; i < HAND_BINS && used < size - 24; i++)
			if (h->ages[kind][i]) used += snprintf(text + used, size - used, " %d:%u", i, h->ages[kind][i]);
	}
	memset(h->kinds, 0, sizeof(h->kinds));
	memset(h->ages, 0, sizeof(h->ages));
	h->behind = h->count = 0;
	return used;
}
