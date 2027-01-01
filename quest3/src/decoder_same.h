#define SAME_POINTS 4096
#define SAME_STEP 512
#define SAME_FEW 40

static int same_as_before(uint16_t *kept, const void *ten, size_t size)
{
	const uint16_t *now = ten;
	size_t apart = size / 3 / SAME_POINTS;
	int moved = 0;
	for (size_t i = 0; i < SAME_POINTS; i++) {
		int value = now[i * apart], by = value - kept[i];
		moved += by > SAME_STEP || by < -SAME_STEP;
		kept[i] = value;
	}
	return moved < SAME_FEW;
}
