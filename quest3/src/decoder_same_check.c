#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "decoder_same.h"

static int failed;
static void expect(int fine, const char *what)
{
	if (fine) return;
	printf("failed: %s\n", what);
	failed = 1;
}

int main(void)
{
	size_t count = 1216 * 4864 * 3 / 2;
	uint16_t *picture = calloc(count, 2), *kept = calloc(SAME_POINTS, 2);
	for (size_t i = 0; i < count; i++) picture[i] = (i * 37 % 900 + 50) << 6;
	expect(!same_as_before(kept, picture, count * 2), "the first picture is new");
	expect(same_as_before(kept, picture, count * 2), "the same again");
	for (size_t i = 0; i < count; i++) picture[i] += i % 3 << 6;
	expect(same_as_before(kept, picture, count * 2), "a little noise is no change");
	memmove(picture, picture + 5, (count - 5) * 2);
	expect(!same_as_before(kept, picture, count * 2), "a picture moved by five points is new");
	free(picture);
	free(kept);
	puts(failed ? "repeated pictures are not recognised" : "repeated pictures are recognised");
	return failed;
}
