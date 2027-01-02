// q3camera: asks Meta's sensors service for a camera stream, so that the colour cameras run in SteamOS. The service does the rest.
// Runs in the Android root of island-inner.sh: q3camera [seconds] [purpose] [camera system]; without the last two: cameras 4 and 5 the way
// apps get them on Quest OS.
// clang --target=aarch64-linux-android34 -O2 -Wall -o q3camera q3camera.c -ldl
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

struct ptr { void *p; long more[3]; };          // C++ returns a smart pointer through memory, as C does with a struct of this size
struct text { char size, s[23]; };              // libc++'s std::string with up to 22 characters
struct maybe { struct text t; long is_there; }; // std::optional<std::string>
struct limit { long ns; int kind; };            // std::variant<duration, time_point>, 0 = duration
struct call { char room[32]; void *f; };        // std::function; f points at an object that starts with its function table
static struct text text(const char *s) { struct text t = { strlen(s) * 2 }; strncpy(t.s, s, 22); return t; }

static int pictures;
static void nothing(void *f) { }
static void picture(void *f, void *set) { pictures++; }   // the service gets the buffers back as soon as this returns
static void *table[] = { nothing, nothing, nothing, nothing, nothing, nothing, picture }, *function[] = { table };

static void *sym(void *lib, const char *name)
{
	void *f = lib ? dlsym(lib, name) : 0;
	if (!f) { printf("q3camera: %s\n", dlerror()); exit(1); }
	return f;
}

int main(int argc, char **argv)
{
	int seconds = argc > 1 ? atoi(argv[1]) : 10; const char *purpose = argc > 2 ? argv[2] : "cam2bridge", *system = argc > 3 ? argv[3] : "color";
	if (seconds < 1 || strlen(purpose) > 22 || strlen(system) > 22) { printf("usage: q3camera [seconds] [purpose] [camera system]\n"); return 2; }
	setvbuf(stdout, 0, _IOLBF, 0);
	void *hidl = dlopen("libhidlbase.so", RTLD_NOW), *lib = dlopen("libvrsensors-hidlwrapper.so", RTLD_NOW);
	struct ptr (*self)(void) = sym(hidl, "_ZN7android8hardware12ProcessState4selfEv");
	void (*threads)(void *) = sym(hidl, "_ZN7android8hardware12ProcessState15startThreadPoolEv");
	struct ptr (*provider)(void) = sym(lib, "_ZN3OVR7Sensors11HidlWrapper2v120createCameraProviderEv");
	struct ptr (*compositor)(void) = sym(lib, "_ZN3OVR7Sensors11HidlWrapper2v122createStreamCompositorEv");
	threads(self().p);                           // the service may call back
	void **cameras = provider().p;
	if (!cameras) { printf("q3camera: the sensors service does not run\n"); return 1; }
	struct text cams = text(system), who = text("q3camera"); struct maybe what = { text(purpose), 1 };
	struct ptr (*get)(void *, struct text *, struct text *, struct maybe *) = ((void **)cameras[0])[14];   // CameraProvider::getStreamInternal
	void **stream = get(cameras, &cams, &who, &what).p;
	if (!stream) { printf("q3camera: %s has no stream called %s\n", system, purpose); return 1; }
	void (*start)(void *) = ((void **)stream[0])[5], (*stop)(void *) = ((void **)stream[0])[6];            // CameraStream::start, stop
	// The service only starts a stream for a client that also takes its pictures: stream -> handle -> composite.
	void **maker = compositor().p, **composite = ((struct ptr (*)(void *, struct text *))((void **)maker[0])[2])(maker, &who).p;   // createCompositeStream
	void **handle = ((void **(*)(void *))((void **)stream[0])[3])(stream);                                 // CameraStream::stream
	struct call each = { "", function };
	((void (*)(void *, struct call *))((void **)handle[0])[5])(handle, &each);                             // what to do with a picture
	((void (*)(void *, void *))((void **)handle[0])[2])(handle, composite);                                // addTo
	int (*wait)(void *, struct limit *) = ((void **)composite[0])[2];                                      // CompositeStream::wait
	start(stream);
	printf("q3camera: %s runs\n", purpose);
	for (time_t end = time(0) + seconds, last = time(0); time(0) < end; ) {
		wait(composite, &(struct limit){ 100000000 });
		if (time(0) - last >= 5) { printf("q3camera: %d pictures\n", pictures); last = time(0); }
	}
	stop(stream);
	printf("q3camera: %s stopped\n", purpose);
	fflush(stdout); _exit(0);                    // the service cleans up after a client that is gone
}
