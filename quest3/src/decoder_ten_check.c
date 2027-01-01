#define _GNU_SOURCE
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include "decoder_ten.h"

#define SIZE (1280 * 736 * 3 / 2 + 7)

int main(void)
{
	uint16_t *in = malloc(SIZE * 2);
	uint8_t *out = malloc(SIZE + 1);
	if (!in || !out) return 1;
	for (int round = 0; round < 40; round++) {
		size_t size = round ? SIZE - round : 1024;
		for (size_t i = 0; i < size; i++) in[i] = ((i + round) % 1024) << 6;
		out[size] = 77;
		ten_to_eight(in, out, size);
		for (size_t i = 0; i < size; i++) {
			unsigned value = (i + round) % 1024, want = value > 1021 ? 255 : (value + 2) / 4;
			if (out[i] == want) continue;
			printf("round %d, place %zu: %u became %u instead of %u\n", round, i, value, out[i], want);
			return 1;
		}
		if (out[size] != 77) return puts("written too far"), 1;
	}
	free(in);
	free(out);
	puts("10 bits become the right 8 bits");
	return 0;
}
