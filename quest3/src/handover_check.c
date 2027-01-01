#include <stdint.h>
#include <stdio.h>
#include <string.h>
#if defined(_MSC_VER) && !defined(__atomic_load_n)
#define __atomic_store_n(a, b, c) (*(a) = (b))
#define __atomic_load_n(a, b) (*(a))
#endif
#include "../../image/src/layer/q2handover.h"

static int failed;
static char text[HAND_LINES][560];
static void expect(int fine, const char *what)
{
	if (fine) return;
	printf("failed: %s\n%s\n%s\n%s\n", what, text[0], text[1], text[2]);
	failed = 1;
}

int main(void)
{
	static uint64_t page[8], own[8], menus[9][8], android[8];
	uint64_t ms = 1000000, now = 1000 * ms;
	expect(!hand_lines(text), "nothing was handed over");
	for (int i = 0; i <= 400; i++) {
		int more = i % 4 == 1 ? 0 : i % 4 == 2 ? 2 : 1;
		now += 14 * ms;
		if (more) {
			hand_sent(page, now - 9 * ms);
			hand_told(page, 5, now - (more == 2 ? 3 : 6) * ms);
			page[0] += more;
		}
		hand_told(own, 7, now);
		own[0]++;
		android[0]++;
		for (int k = 0; k < 9; k++) {
			if (i % 20 == k) hand_told(menus[k], 3, now), menus[k][0]++;
			hand_seen(k, menus[k], 0, 7, now);
		}
		hand_seen(20, page, page[0] - (i % 4 == 3), 7, now);
		hand_seen(21, own, 0, 7, now);
		hand_seen(22, android, android[0], 7, now);
	}
	expect(hand_lines(text) == 2, "the menus and the own pictures are left out");
	expect(strstr(text[0], "program 0, counter 22: new at each refresh 0:0 1:400 2:0 3+:0, not used yet 0; new ones ready since (ms:pictures);") != NULL, "one that only counts");
	expect(strstr(text[1], "program 5, counter 20: new at each refresh 0:100 1:200 2:100 3+:0, not used yet 100; new ones ready since (ms:pictures) 3:100 6:200; none new, last ready since 16:99") || strstr(text[1], "3:100 6:200; none new, last ready since"), "the game");
	expect(strstr(text[1], "drawn in 3:200 6:100") != NULL, "how long the drawing took");
	expect(!hand_lines(text), "it starts again");
	for (int i = 0; i < 900; i++) {
		now += 14 * ms;
		for (int k = 0; k < 6; k++) {
			menus[k][0] += i % 5;
			hand_sent(menus[k], now - i % 19 * ms);
			hand_told(menus[k], 3, now);
			hand_seen(k, menus[k], 0, 7, now + i % 17 * ms);
		}
	}
	expect(hand_lines(text) == HAND_LINES && strlen(text[0]) < 560 && strstr(text[0], "drawn in"), "long lines fit");
	hand_seen(HAND_SLOTS, page, 0, 7, now);
	puts(failed ? "the hand-overs are counted wrongly" : "the hand-overs are counted");
	return failed;
}
