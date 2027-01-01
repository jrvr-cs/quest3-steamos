#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

static char line[400];
static int lines, failed, broken, menu;
static double clock_now, waited;
static void say(const char *format, ...)
{
	va_list list;
	va_start(list, format);
	vsnprintf(line, sizeof(line), format, list);
	va_end(list);
	lines++;
}
static double moment(void) { return clock_now; }
static void rest_until(double then) { waited = then - clock_now; }
static int hand_set(void **entry, void *value)
{
	*entry = value;
	return 1;
}
#include "decoder_steady.h"

_Static_assert(sizeof(struct steady_time) == 192, "the layout of OpenVR's timing");

static int missed_at(double wait) { return menu ? (wait == 2 ? 1 : 25) : wait == 8 ? 0 : wait == 10 ? 3 : 20; }
static int wait_for_poses(void *self, void *now, uint32_t now_count, void *later, uint32_t later_count)
{
	(void)now, (void)later;
	return self && now_count == 2 && later_count == 4 ? broken : 9;
}
static uint32_t times(void *self, struct steady_time *list, uint32_t count)
{
	if (!self || list[0].size != sizeof(*list)) return 0;
	for (uint32_t i = 0; i < count; i++) list[i].index = i + 1, list[i].shown = (int)i >= missed_at(waited);
	return count;
}
static void expect(int fine, const char *what)
{
	if (fine) return;
	printf("failed: %s (%s)\n", what, line);
	failed = 1;
}
static void *face[12];
static void *table_of = face;
static void run(int pictures)
{
	for (int i = 0; i < pictures; i++) {
		clock_now += 13.9;
		((steady_wait)face[2])(&table_of, NULL, 2, NULL, 4);
	}
}

int main(void)
{
	face[2] = (void *)wait_for_poses;
	face[11] = (void *)times;
	steady(NULL, "IVRCompositor_029");
	steady(&table_of, "IVRSystem_026");
	expect(face[2] == (void *)wait_for_poses, "only the known call is changed");
	steady(&table_of, "IVRCompositor_029");
	steady(&table_of, "IVRCompositor_029");
	expect(face[2] == (void *)steady_waited && steady_real == wait_for_poses, "changed once");
	run(STEADY_FIRST - 1);
	expect(!waited && !lines, "nothing is done at first");
	run(1 + STEADY_TRY * STEADY_CHOICES);
	expect(steady_best == 4 && lines == 1 && strstr(line, "0 ms: 20, 2 ms: 20, 4 ms: 20, 6 ms: 20, 8 ms: 0, 10 ms: 3, 12 ms: 20; 8 ms stays"), "the best wait stays");
	run(STEADY_HOLD);
	expect(waited == 8 && strstr(line, "waiting 8 ms: 0 of 128"), "it is held and told");
	menu = 1;
	run(STEADY_HOLD * 5);
	expect(steady_choice == 0, "much worse for long: tried again");
	run(STEADY_TRY * STEADY_CHOICES);
	expect(steady_best == 1 && strstr(line, "2 ms stays"), "the new best wait stays");
	broken = 1;
	waited = 0;
	expect(((steady_wait)face[2])(&table_of, NULL, 2, NULL, 4) == 1 && !waited, "no wait after an error");
	memset(steady_missed, 0, sizeof(steady_missed));
	for (int i = 0; i < STEADY_CHOICES; i++) steady_missed[i] = 20 - (i == 3) * 4;
	steady_decide();
	expect(steady_best == 0, "a small difference changes nothing");
	puts(failed ? "the wait for steady pictures is wrong" : "the wait with the fewest pictures left out is found");
	return failed;
}
