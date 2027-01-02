// q3camlive3: 60 fps colour camera bridge (runs in the island, next to Meta's sensors service). One getMetadata() gives
// the 9 ring buffers per camera; the FrameSet callback tells us which ring buffer just completed (entry +12) and its
// timestamp (+80). For each completed frame we lock that buffer, downscale Y/UV to 960x720 NV12 and publish both cameras
// into a double-buffered shared file /proc/1/root/dev/shm/q3cam/live/frame.bin (seqlock per slot), which SteamVR's driver
// (q2hmd's IVRCameraComponent) reads as SteamVR's own camera: room view / passthrough.
//   q3camlive3 [seconds (0 = until killed)] [purpose cam2bridge] [system color] [out dir]
// clang --target=aarch64-linux-android34 -O2 -Wall -o q3camlive3 q3camlive3.c -ldl
#include <dlfcn.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

struct ptr { void *p; long more[3]; };
struct text { char size, s[23]; };
struct maybe { struct text t; long is_there; };
struct call { char room[32]; void *f; };
struct limit { long ns; int kind; };
static struct text text(const char *s) { struct text t = { strlen(s) * 2 }; strncpy(t.s, s, 22); return t; }

#define OW 960
#define OH 720
#define YSZ (OW * OH)
#define UVSZ (OW * (OH / 2))
#define SLOT_DATA (2 * (YSZ + UVSZ))
#define HDR 64
#define SLOT_SIZE (HDR + SLOT_DATA)
#define FILE_SIZE (HDR + 2 * SLOT_SIZE)

struct file_hdr { uint32_t magic, version, w, h, slot_size, nslots; uint32_t pad[10]; };
struct slot_hdr { volatile uint32_t seq; uint32_t w, h; uint32_t pad0; uint64_t frame_no; uint64_t ts_ns; uint64_t write_ns; uint32_t ysize, uvsize; uint32_t pad[4]; };

static volatile int g_idx = -1;
static volatile uint64_t g_frame = 0, g_ts = 0;
static volatile int g_pics = 0;
static void nothing(void *f) { }
static void picture(void *f, void *set);
static void *table[] = { nothing, nothing, nothing, nothing, nothing, nothing, picture }, *function[] = { table };

static void picture(void *f, void *set)
{
	g_pics++;
	uintptr_t p = ((uintptr_t *)set)[1];
	uintptr_t q = p ? ((uintptr_t *)p)[1] : 0;
	if (!q) q = ((uintptr_t *)set)[2];
	if (!q) return;
	const uint8_t *b = (const uint8_t *)q;
	uint32_t cam = *(const uint32_t *)(b + 8), idx = *(const uint32_t *)(b + 12);
	if (cam != 4 || idx >= 9) return;
	g_frame = *(const uint64_t *)b;
	g_idx = (int)idx;
	g_ts = *(const uint64_t *)(b + 80);
}

static double now_s(void) { struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return ts.tv_sec + ts.tv_nsec * 1e-9; }

static int xmap[OW], uxmap[OW / 2];
static void init_maps(void)
{
	for (int x = 0; x < OW; x++) xmap[x] = (int)((long)x * 2328 / OW);
	for (int x = 0; x < OW / 2; x++) uxmap[x] = (int)((long)x * 1164 / (OW / 2));
}

static void downscale_y(const uint8_t *src, int sstride, uint8_t *dst)
{
	for (int y = 0; y < OH; y++) {
		int sy = (int)((long)y * 1748 / OH);
		const uint8_t *s = src + (size_t)sy * sstride;
		uint8_t *d = dst + (size_t)y * OW;
		for (int x = 0; x < OW; x++) d[x] = s[xmap[x]];
	}
}

static void downscale_uv(const uint8_t *src, int sstride, uint8_t *dst)
{
	for (int y = 0; y < OH / 2; y++) {
		int sy = (int)((long)y * 874 / (OH / 2));
		const uint8_t *s = src + (size_t)sy * sstride;
		uint8_t *d = dst + (size_t)y * OW;
		for (int x = 0; x < OW / 2; x++) {
			int sx = uxmap[x] * 2;
			d[2 * x] = s[sx];
			d[2 * x + 1] = s[sx + 1];
		}
	}
}

struct meta { void *begin, *end, *cap; uint32_t x; };
struct plane { void *data; uint32_t pixelStride, rowStride; };
struct planes { uint32_t count; struct plane p[4]; };

int main(int argc, char **argv)
{
	int seconds = argc > 1 ? atoi(argv[1]) : 60;
	const char *purpose = argc > 2 ? argv[2] : "cam2bridge", *system = argc > 3 ? argv[3] : "color";
	const char *outdir = argc > 4 ? argv[4] : "/proc/1/root/dev/shm/q3cam/live";
	setvbuf(stdout, NULL, _IOLBF, 0);
	mkdir(outdir, 0777);
	{ char dir[512]; snprintf(dir, sizeof dir, "%s", outdir); char *slash = strrchr(dir, '/'); if (slash) { *slash = 0; mkdir(dir, 0777); } }
	init_maps();
	char path[512]; snprintf(path, sizeof path, "%s/frame.bin", outdir);
	int fd = open(path, O_RDWR | O_CREAT | O_TRUNC, 0666);
	if (fd < 0) { printf("q3camlive3: cannot create %s\n", path); return 1; }
	if (ftruncate(fd, FILE_SIZE) != 0) { printf("q3camlive3: ftruncate failed\n"); return 1; }
	uint8_t *shm = (uint8_t *)mmap(NULL, FILE_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
	if (shm == MAP_FAILED) { printf("q3camlive3: mmap failed\n"); return 1; }
	struct file_hdr *fh = (struct file_hdr *)shm;
	fh->magic = 0x51434d33; fh->version = 1; fh->w = OW; fh->h = OH; fh->slot_size = SLOT_SIZE; fh->nslots = 2;
	for (int s = 0; s < 2; s++) { struct slot_hdr *sh = (struct slot_hdr *)(shm + HDR + s * SLOT_SIZE); sh->seq = 0; sh->w = OW; sh->h = OH; }

	void *hidl = dlopen("libhidlbase.so", RTLD_NOW), *lib = dlopen("libvrsensors-hidlwrapper.so", RTLD_NOW);
	void *nw = dlopen("libnativewindow.so", RTLD_NOW);
	if (!hidl || !lib) { printf("q3camlive3: dlopen failed: %s\n", dlerror()); return 1; }
	int (*lockplanes)(void *, uint64_t, int32_t, const void *, struct planes *) = nw ? dlsym(nw, "AHardwareBuffer_lockPlanes") : 0;
	int (*unlock)(void *, int32_t *) = nw ? dlsym(nw, "AHardwareBuffer_unlock") : 0;
	struct ptr (*self)(void) = dlsym(hidl, "_ZN7android8hardware12ProcessState4selfEv");
	void (*threads)(void *) = dlsym(hidl, "_ZN7android8hardware12ProcessState15startThreadPoolEv");
	struct ptr (*provider)(void) = dlsym(lib, "_ZN3OVR7Sensors11HidlWrapper2v120createCameraProviderEv");
	struct ptr (*compositor)(void) = dlsym(lib, "_ZN3OVR7Sensors11HidlWrapper2v122createStreamCompositorEv");
	if (!self || !threads || !provider || !compositor) { printf("q3camlive3: dlsym failed: %s\n", dlerror()); return 1; }
	threads(self().p);
	void **cameras = provider().p;
	if (!cameras) { printf("q3camlive3: the sensors service does not run\n"); return 1; }
	struct text cams = text(system), who = text("q3camlive3"); struct maybe what = { text(purpose), 1 };
	struct ptr (*get)(void *, struct text *, struct text *, struct maybe *) = ((void **)cameras[0])[14];
	void **stream = get(cameras, &cams, &who, &what).p;
	if (!stream) { printf("q3camlive3: %s has no stream called %s\n", system, purpose); return 1; }
	void (*start)(void *) = ((void **)stream[0])[5], (*stop)(void *) = ((void **)stream[0])[6];
	void **maker = compositor().p, **composite = ((struct ptr (*)(void *, struct text *))((void **)maker[0])[2])(maker, &who).p;
	void **handle = ((void **(*)(void *))((void **)stream[0])[3])(stream);
	struct call each = { "", function };
	((void (*)(void *, struct call *))((void **)handle[0])[5])(handle, &each);
	((void (*)(void *, void *))((void **)handle[0])[2])(handle, composite);
	int (*wait)(void *, struct limit *) = ((void **)composite[0])[2];
	start(stream);
	for (time_t end = time(0) + 1; time(0) < end; ) wait(composite, &(struct limit){ 100000000 });
	struct meta (*getmeta)(void *) = (struct meta (*)(void *))((void **)stream[0])[2];
	struct meta m = getmeta(stream);
	void *ahb[4][16]; int nf[4]; uint32_t width[4], height[4];
	memset(ahb, 0, sizeof ahb); memset(nf, 0, sizeof nf);
	uint8_t *e = (uint8_t *)m.begin;
	int ei = 0;
	while (e && e < (uint8_t *)m.end && ei < 4) {
		uint8_t *fb = *(uint8_t **)(e + 8), *fe = *(uint8_t **)(e + 16);
		int fi = 0;
		for (uint8_t *f = fb; f && f < fe && fi < 16; f += 104, fi++) {
			ahb[ei][fi] = *(void **)(f + 88);
			width[ei] = *(uint32_t *)(f + 8); height[ei] = *(uint32_t *)(f + 12);
		}
		nf[ei] = fi;
		printf("q3camlive3: elem %d frames %d %ux%u\n", ei, fi, width[ei], height[ei]);
		e += 56; ei++;
	}
	if (ei < 2 || !nf[0] || !nf[1]) { printf("q3camlive3: need two cameras with ring buffers\n"); return 1; }
	time_t end = seconds > 0 ? time(0) + seconds : 0, last = time(0);
	int frames = 0, steps = 0, k = 0, misses = 0, lockfail = 0, pics0 = g_pics;
	double work_ms = 0;
	while (!end || time(0) < end) {
		wait(composite, &(struct limit){ 2000000 });
		steps++;
		int idx = g_idx;
		if (idx < 0) continue;
		g_idx = -1;
		uint64_t frame_no = g_frame, ts = g_ts;
		int slot = k & 1;
		struct slot_hdr *sh = (struct slot_hdr *)(shm + HDR + slot * SLOT_SIZE);
		uint8_t *data = (uint8_t *)sh + HDR;
		double t0 = now_s();
		uint32_t seq = sh->seq;
		__atomic_store_n(&sh->seq, seq + 1, __ATOMIC_RELEASE);
		int ok = 1;
		for (int c = 0; c < 2 && ok; c++) {
			void *a = ahb[c][idx % nf[c]];
			struct planes pl; memset(&pl, 0, sizeof pl);
			if (!a || lockplanes(a, 3, -1, 0, &pl) != 0 || pl.count < 2 || !pl.p[0].data || !pl.p[1].data) { lockfail++; ok = 0; break; }
			downscale_y((const uint8_t *)pl.p[0].data, (int)pl.p[0].rowStride, data + c * (YSZ + UVSZ));
			downscale_uv((const uint8_t *)pl.p[1].data, (int)pl.p[1].rowStride, data + c * (YSZ + UVSZ) + YSZ);
			if (unlock) unlock(a, 0);
		}
		if (!ok) { __atomic_store_n(&sh->seq, seq + 2, __ATOMIC_RELEASE); continue; }
		sh->frame_no = frame_no; sh->ts_ns = ts; sh->write_ns = (uint64_t)(now_s() * 1e9);
		__atomic_store_n(&sh->seq, seq + 2, __ATOMIC_RELEASE);
		work_ms = work_ms * 0.9 + (now_s() - t0) * 1000.0 * 0.1;
		k++; frames++;
		if (time(0) != last) {
			printf("q3camlive3: %d frames/s, %d steps/s, pics %d/s, lockfail %d, work %.1f ms\n", frames, steps, g_pics - pics0, lockfail, work_ms);
			frames = 0; steps = 0; pics0 = g_pics; last = time(0);
		}
	}
	stop(stream);
	printf("q3camlive3: done\n");
	fflush(stdout); _exit(0);
}
