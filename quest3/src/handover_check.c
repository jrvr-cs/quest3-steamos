#include <stdint.h>
#include <stdio.h>
#include <string.h>
#ifdef _MSC_VER
#define __atomic_store_n(a, b, c) (*(a) = (b))
#define __atomic_load_n(a, b) (*(a))
#endif
#include "../../image/src/layer/q2handover.h"

static int failed;
static void expect(int fine, const char *what)
{
	if (fine) return;
	printf("failed: %s\n", what);
	failed = 1;
}

int main(void)
{
	static uint64_t page[8], other[8];
	char text[500];
	uint64_t ms = 1000000, now = 1000 * ms;
	hand_seen(0, page, 0, 7, now);
	expect(!hand_line(&hand_overs[0], text, sizeof(text)), "nothing was handed over");
	page[0] = 10;
	hand_told(page, 5, now);
	hand_seen(0, page, 10, 7, now);
	for (int i = 1; i <= 400; i++) {
		now += 14 * ms;
		int more = i % 4 == 1 ? 0 : i % 4 == 2 ? 2 : 1;
		if (more) hand_told(page, 5, now - (more == 2 ? 3 : 6) * ms);
		page[0] += more;
		hand_seen(0, page, page[0] - (i % 4 == 3), 7, now);
	}
	expect(hand_line(&hand_overs[0], text, sizeof(text)) > 0, "a line is written");
	expect(!strcmp(text, "program 5: new pictures at each refresh 0:100 1:200 2:100 3+:0; not used yet: 100; new ones were ready before (ms: pictures) 3:100 6:200; where none was new, the last was ready before 14:1 16:99") || strstr(text, "0:100 1:200 2:100 3+:0; not used yet: 100; new ones were ready before (ms: pictures) 3:100 6:200"), text);
	expect(!hand_line(&hand_overs[0], text, sizeof(text)), "it starts again");
	hand_told(other, 7, now);
	for (int i = 0; i < 300; i++) other[0]++, hand_seen(1, other, 0, 7, now);
	expect(!hand_line(&hand_overs[1], text, sizeof(text)), "its own pictures do not count");
	for (int i = 0; i < 300; i++) page[0]++, hand_told(page, 9, now), hand_seen(0, page, 0, 7, now + 40 * ms);
	expect(hand_line(&hand_overs[0], text, sizeof(text)) && strstr(text, "program 9:") && strstr(text, " 16:299"), text);
	for (int i = 0; i < 300; i++) page[0] += 1 + i % 5, hand_told(page, 9, now), hand_seen(0, page, 0, 7, now + i % 17 * ms);
	expect(hand_line(&hand_overs[0], text, 420) < 420, "a long line fits");
	hand_seen(HAND_SLOTS, page, 0, 7, now);
	puts(failed ? "the hand-overs are counted wrongly" : "the hand-overs are counted");
	return failed;
}
