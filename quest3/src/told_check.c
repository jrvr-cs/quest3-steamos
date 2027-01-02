#include <stdint.h>
#include <stdio.h>
#if defined(_MSC_VER) && !defined(__atomic_load_n)
#define __atomic_store_n(a, b, c) (*(a) = (b))
#define __atomic_load_n(a, b) (*(a))
#endif
#include "../../image/src/layer/q3told.h"

static int failed;
static void expect(int fine, const char *what)
{
	if (!fine) printf("failed: %s\n", what), failed = 1;
}

int main(void)
{
	const uint64_t ms = 1000000, each = 13888889, refresh = 5000 * ms, never = UINT64_MAX;
	struct told t = { 0 };
	expect(told_kind(0) == TOLD_AS_BEFORE, "no file");
	t.kind = 9;
	expect(told_kind(&t) == TOLD_AS_BEFORE, "an unknown way");
	t.kind = TOLD_LATER;
	expect(told_kind(&t) == TOLD_LATER, "the way asked for");
	for (uint64_t done = 11 * ms; done < 30 * ms; done += ms / 10) {
		uint64_t now = refresh + done, hold = told_hold(TOLD_LATER, now, refresh, each, never);
		expect(now + hold >= refresh + each + TOLD_AFTER, "always clear of the refresh");
		expect(hold <= 5 * ms, "never long");
		expect(!told_hold(TOLD_AS_BEFORE, now, refresh, each, never), "as before");
		expect(!told_hold(TOLD_AT_ONCE, now, refresh, each, never), "at once");
	}
	expect(!told_hold(TOLD_LATER, refresh + 13 * ms, refresh, each, refresh + 14 * ms), "not past SteamVR's own limit");
	expect(!told_hold(TOLD_LATER, refresh, 0, each, never), "no refresh known");
	expect(!told_hold(TOLD_LATER, refresh, refresh + ms, each, never), "a refresh to come");
	told_note(0, refresh + ms, refresh, each);
	told_note(&t, refresh + 13 * ms, refresh, each);
	told_note(&t, refresh + 14 * ms, refresh, each);
	told_note(&t, refresh + 18 * ms, refresh, each);
	told_note(&t, refresh + 900 * ms, refresh, each);
	expect(t.count == 3 && t.before == 1 && t.near == 2 && t.sum == 45000, "the counts");
	if (!failed) printf("the message that a picture is finished: fine\n");
	return failed;
}
