#define STEADY_WAIT 2
#define STEADY_TIMES 11
#define STEADY_SEEN 128
#define STEADY_CHOICES 7
#define STEADY_STEP 2.0
#define STEADY_FIRST 360
#define STEADY_TRY 216
#define STEADY_HOLD 720
#define STEADY_GAIN 5
#define STEADY_AGAIN 6

struct steady_time {
	uint32_t size, index, shown, wrong, dropped, kind;
	double at;
	float times[16];
	uint8_t pose[80];
	uint32_t ready, view;
	float late;
};
typedef int (*steady_wait)(void *self, void *now, uint32_t now_count, void *later, uint32_t later_count);
typedef uint32_t (*steady_times)(void *self, struct steady_time *list, uint32_t count);

static steady_wait steady_real;
static steady_times steady_list;
static struct steady_time steady_seen[STEADY_SEEN];
static int steady_missed[STEADY_CHOICES], steady_choice = -1, steady_best, steady_bad, steady_held;
static unsigned steady_count;

static int steady_skipped(void *self)
{
	int missed = 0;
	for (int i = 0; i < STEADY_SEEN; i++) steady_seen[i].size = sizeof(steady_seen[i]);
	uint32_t count = steady_list(self, steady_seen, STEADY_SEEN);
	if (count < STEADY_SEEN / 2 || count > STEADY_SEEN) return -1;
	for (uint32_t i = 0; i < count; i++) missed += steady_seen[i].index && !steady_seen[i].shown;
	return missed;
}

static void steady_decide(void)
{
	char text[120];
	int used = 0;
	steady_best = 0;
	for (int i = 0; i < STEADY_CHOICES; i++) {
		if (steady_missed[i] + STEADY_GAIN <= steady_missed[0] && steady_missed[i] < steady_missed[steady_best]) steady_best = i;
		used += snprintf(text + used, sizeof(text) - used, "%s%.0f ms: %d", i ? ", " : "", i * STEADY_STEP, steady_missed[i]);
	}
	say("pictures left out of %d for each wait: %s; %.0f ms stays", STEADY_SEEN, text, steady_best * STEADY_STEP);
}

static double steady_step(void *self)
{
	unsigned length = steady_choice < 0 ? STEADY_FIRST : steady_choice < STEADY_CHOICES ? STEADY_TRY : STEADY_HOLD;
	if (++steady_count >= length) {
		int missed = steady_skipped(self);
		steady_count = 0;
		if (missed < 0) return steady_choice >= STEADY_CHOICES ? steady_best * STEADY_STEP : 0;
		if (steady_choice < 0) {
			steady_choice = 0;
		} else if (steady_choice < STEADY_CHOICES) {
			steady_missed[steady_choice++] = missed;
			if (steady_choice == STEADY_CHOICES) {
				steady_decide();
				steady_bad = steady_held = 0;
			}
		} else {
			say("waiting %.0f ms: %d of %d pictures left out", steady_best * STEADY_STEP, missed, STEADY_SEEN);
			steady_bad = missed > steady_missed[steady_best] + STEADY_GAIN ? steady_bad + 1 : 0;
			if (++steady_held >= STEADY_AGAIN && steady_bad >= 2) steady_choice = 0;
		}
	}
	return steady_choice < 0 ? 0 : (steady_choice < STEADY_CHOICES ? steady_choice : steady_best) * STEADY_STEP;
}

static int steady_waited(void *self, void *now, uint32_t now_count, void *later, uint32_t later_count)
{
	int answer = steady_real(self, now, now_count, later, later_count);
	double from = moment(), rest = answer ? 0 : steady_step(self);
	if (rest > 0) rest_until(from + rest);
	return answer;
}

static void steady(void *face, const char *name)
{
	if (!face || steady_real || strcmp(name, "IVRCompositor_029")) return;
	void **table = *(void ***)face;
	steady_list = (steady_times)table[STEADY_TIMES];
	steady_real = (steady_wait)table[STEADY_WAIT];
	if (!hand_set(table + STEADY_WAIT, (void *)steady_waited)) say("the stream's pictures cannot be moved in time");
}
