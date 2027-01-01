#define HAND_SLOTS 256
#define HAND_BINS 17
#define HAND_KINDS 4
#define HAND_LEAST 200
#define HAND_LINES 3

struct hand_over {
	volatile uint64_t *from;
	uint64_t last, by;
	unsigned kinds[HAND_KINDS], ages[2][HAND_BINS], took[HAND_BINS], behind, count;
};
static struct hand_over hand_overs[HAND_SLOTS];

static void hand_sent(volatile uint64_t *counter, uint64_t now)
{
	__atomic_store_n(counter + 5, now, __ATOMIC_RELAXED);
}

static void hand_told(volatile uint64_t *counter, uint64_t by, uint64_t now)
{
	uint64_t sent = __atomic_load_n(counter + 5, __ATOMIC_RELAXED);
	__atomic_store_n(counter + 3, by, __ATOMIC_RELAXED);
	__atomic_store_n(counter + 6, sent && now > sent ? now - sent : 0, __ATOMIC_RELAXED);
	__atomic_store_n(counter + 4, now, __ATOMIC_RELEASE);
}

static int hand_bin(uint64_t time)
{
	time /= 1000000;
	return time < HAND_BINS ? (int)time : HAND_BINS - 1;
}

static void hand_seen(int slot, volatile uint64_t *counter, uint64_t asked, uint64_t self, uint64_t now)
{
	if (slot >= HAND_SLOTS) return;
	struct hand_over *h = &hand_overs[slot];
	uint64_t value = __atomic_load_n(counter, __ATOMIC_ACQUIRE);
	uint64_t at = __atomic_load_n(counter + 4, __ATOMIC_ACQUIRE), by = __atomic_load_n(counter + 3, __ATOMIC_RELAXED);
	uint64_t took = __atomic_load_n(counter + 6, __ATOMIC_RELAXED);
	if (by == self) return;
	if (h->from != counter || h->by != by || value < h->last) {
		memset(h, 0, sizeof(*h));
		h->from = counter;
		h->by = by;
		h->last = value;
		return;
	}
	uint64_t more = value - h->last;
	h->last = value;
	h->kinds[more < HAND_KINDS ? more : HAND_KINDS - 1]++;
	if (at) h->ages[more > 0][hand_bin(now > at ? now - at : 0)]++;
	if (more && took) h->took[hand_bin(took)]++;
	h->behind += asked < value;
	h->count++;
}

static unsigned hand_new(struct hand_over *h)
{
	return h->count - h->kinds[0];
}

static int hand_most(void)
{
	int most = -1;
	for (int i = 0; i < HAND_SLOTS; i++) {
		struct hand_over *h = &hand_overs[i];
		if (h->count < HAND_LEAST || hand_new(h) < h->count / 4) continue;
		if (most < 0 || hand_new(h) > hand_new(&hand_overs[most])) most = i;
	}
	return most;
}

static int hand_bins(char *text, int size, const char *title, unsigned *bins)
{
	int used = snprintf(text, size, "; %s", title);
	for (int i = 0; i < HAND_BINS && used < size - 24; i++)
		if (bins[i]) used += snprintf(text + used, size - used, " %d:%u", i, bins[i]);
	return used < size ? used : size - 1;
}

static void hand_line(int slot, char *text, int size)
{
	struct hand_over *h = &hand_overs[slot];
	int used = snprintf(text, size, "program %llu, counter %d: new at each refresh 0:%u 1:%u 2:%u 3+:%u, not used yet %u",
	                    (unsigned long long)h->by, slot, h->kinds[0], h->kinds[1], h->kinds[2], h->kinds[3], h->behind);
	used += hand_bins(text + used, size - used, "new ones ready since (ms:pictures)", h->ages[1]);
	used += hand_bins(text + used, size - used, "none new, last ready since", h->ages[0]);
	hand_bins(text + used, size - used, "drawn in", h->took);
}

static void hand_again(void)
{
	for (int i = 0; i < HAND_SLOTS; i++) {
		struct hand_over *h = &hand_overs[i];
		memset(h->kinds, 0, sizeof(h->kinds));
		memset(h->ages, 0, sizeof(h->ages));
		memset(h->took, 0, sizeof(h->took));
		h->behind = h->count = 0;
	}
}

static int hand_lines(char text[HAND_LINES][560])
{
	int lines = 0, slot;
	while (lines < HAND_LINES && (slot = hand_most()) >= 0) {
		hand_line(slot, text[lines++], 560);
		hand_overs[slot].count = 0;
	}
	hand_again();
	return lines;
}
