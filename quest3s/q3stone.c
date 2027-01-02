/* q3stone [seconds|-] [level]: a quiet 440 Hz tone, or with "-" the sound from stdin (48 kHz, stereo, 16 bit), on the Quest 3S
 * speakers, through Qualcomm's libagm from the stock vendor
 * partition (this chip plays nothing until the DSP has its audio graph, and only libagm knows how to load it).
 * Android program: clang --target=aarch64-linux-android30 q3stone.c -llog -lm -ldl
 * The structures are those of agm_api.h (github.com/AudioReach/audioreach-graphmgr). */
#include <android/log.h>
#include <dlfcn.h>
#include <math.h>
#include <poll.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#ifdef QUEST3
#include "../quest3/src/loud.h"
#endif

#define SPEAKER "TDM-LPAIF_WSA-RX-PRIMARY"   /* resourcemanager_anorak_max98388.xml */
#define SESSION 100

struct media { uint32_t rate, channels, format, data_format; };
struct aif { char name[32]; uint32_t dir; };
struct bufcfg { uint32_t count; size_t size, max_metadata; };

#define F(name) ({ void *f = dlsym(agm, name); if (!f) { printf("no %s\n", name); return 1; } (int (*)())f; })
#define DO(name, ...) do { int r = F(name)(__VA_ARGS__); printf("%s: %d\n", name, r); if (r) return 1; } while (0)

int main(int argc, char **argv)
{
	double seconds = argc > 1 ? atof(argv[1]) : 1, level = argc > 2 ? atof(argv[2]) : 0.01;   /* 0.01 = -40 dB */
	static struct aif list[256]; static int16_t pcm[960 * 2]; static uint8_t config[1024];
	struct media stream = { 48000, 2, 2, 1 }, speaker = { 48000, 2, 5, 1 };   /* 16 bit in, 32 bit to the amplifiers */
	/* from usecaseKvManager.xml: count, key/value pairs, then no calibration keys and no properties */
	uint32_t what[] = { 2, 0xA1000000, 0xA100000E, 0xAB000000, 1, 0, 0, 0 };   /* low-latency playback, instance 1 */
	uint32_t dev[] = { 1, 0xA2000000, 0xA2000001, 0, 0, 0 };                   /* speaker */
	uint32_t pp[] = { 2, 0xA2000000, 0xA2000001, 0xAC000000, 0xAC000002, 0, 0, 0 };
	struct bufcfg buf = { 4, sizeof(pcm), 0 };
	size_t n = 0; uint64_t h = 0; int id = -1; struct timespec a, b;

	bool in = argc > 1 && !strcmp(argv[1], "-");
	/* shortcut: 10 % at most. Quest OS also runs a second stream that measures the speakers' heat; go louder when we have it */
	if (!(level >= 0 && level <= 0.1)) level = 0.1;
#ifdef QUEST3
	static struct loud loud; loud_start(&loud);
	bool more_loud = in && access("/data/vendor/audio/quiet", F_OK);
#endif
	setvbuf(stdout, NULL, _IONBF, 0);
	__android_log_set_logger(__android_log_stderr_logger);
	struct pollfd more = { STDIN_FILENO, POLLIN, 0 };
	if (in) poll(&more, 1, -1);   /* the DSP and the amplifiers sleep until there is something to play */
	void *agm = dlopen("libagm.so", RTLD_NOW);
	if (!agm) { printf("%s\n", dlerror()); return 1; }

	DO("agm_init");
	F("agm_get_aif_info_list")(NULL, &n);
	if (n > 256) n = 256;
	DO("agm_get_aif_info_list", list, &n);
	for (size_t i = 0; i < n; i++) if (!strcmp(list[i].name, SPEAKER)) id = i;
	printf("%zu connections, speaker is %d\n", n, id);
	if (id < 0) return 1;

	DO("agm_aif_set_media_config", id, &speaker);
	DO("agm_aif_set_metadata", id, (uint32_t)sizeof(dev), dev);
	DO("agm_session_set_metadata", SESSION, (uint32_t)sizeof(what), what);
	DO("agm_session_aif_set_metadata", SESSION, id, (uint32_t)sizeof(pp), pp);
	DO("agm_session_aif_connect", SESSION, id, true);
	DO("agm_session_open", SESSION, 0, &h);
	((uint32_t *)config)[0] = 1;   /* direction RX, everything else 0; larger than any version of the struct */
	DO("agm_session_set_config", h, config, &stream, &buf);
	DO("agm_session_prepare", h);
	DO("agm_session_start", h);
	int total = in ? INT32_MAX : seconds * 50, bad = 0, sent = 0, quiet = 0;
	clock_gettime(CLOCK_MONOTONIC, &a);
	for (int n = 0; n < total; n++) {
		if (in) {
			memset(pcm, 0, sizeof(pcm));
			/* A stream that ran dry never plays again (each write waits 1 s), so gaps are filled with silence, for 3 s */
			size_t got = 0; ssize_t c = 1;
			while (got < sizeof(pcm) && poll(&more, 1, 10) > 0 && (c = read(STDIN_FILENO, (char *)pcm + got, sizeof(pcm) - got)) > 0) got += c;
			quiet = got ? 0 : quiet + 1;
			if (c <= 0 || quiet > 150) break;
#ifdef QUEST3
			if (more_loud) for (int i = 0; i < 960 * 2; i += LOUD_STEP * 2) loud_step(&loud, pcm + i);
			else
#endif
			for (int i = 0; i < 960 * 2; i++) pcm[i] *= level;
		} else for (int i = 0; i < 960; i++) {
			double at = n * 960 + i, end = total * 960.0, fade = fmin(1, fmin(at, end - at) / 2400);
			pcm[2 * i] = pcm[2 * i + 1] = 32767 * level * fade * sin(2 * M_PI * 440 * at / 48000);
		}
		size_t c = sizeof(pcm);
		if (F("agm_session_write")(h, pcm, &c)) bad++;
		sent++;
	}
	clock_gettime(CLOCK_MONOTONIC, &b);
	/* the DSP takes a buffer when one has been played, so this is close to the tone's length (4 buffers of 20 ms less) */
	printf("%d of %d buffers refused, %.2f s of sound went out in %.2f s\n", bad, sent, sent / 50.0,
	       b.tv_sec - a.tv_sec + (b.tv_nsec - a.tv_nsec) / 1e9);
#ifdef QUEST3
	if (more_loud) printf("loudness: peak %.2f, heat at most %.4f of %.4f, held back %.1f %% of the time\n", loud.peak, loud.heat_max, LOUD_HEAT, loud.steps ? 100.0 * loud.eased / loud.steps : 0);
#endif
	F("agm_session_stop")(h); F("agm_session_close")(h); F("agm_session_aif_connect")(SESSION, id, false); F("agm_deinit")();
	return bad != 0;
}
