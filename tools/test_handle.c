// native_handle_clone() of image/src/island/shim.c, in a program that has libcutils only through dlopen(), like quest3s/q3camera.c.
// On an Android headset, as the plain adb user:  LD_PRELOAD=./libq2island.so ./test_handle
//   clang --target=aarch64-linux-android30 -O2 -Wall -o test_handle tools/test_handle.c -ldl     (the library: docs/BUILDING.md)
#include <assert.h>
#include <dlfcn.h>
#include <stdio.h>
#include <sys/stat.h>
#include <unistd.h>

struct handle { int version, fds, ints, data[4]; };

static int lowest(void) { int fd = dup(0); close(fd); return fd; }   // rises when a file stays open

int main(void)
{
	struct handle *(*clone)(const struct handle *) = dlsym(RTLD_DEFAULT, "native_handle_clone");
	void *cutils = dlopen("libcutils.so", RTLD_NOW);
	assert(clone && cutils && dlsym(cutils, "native_handle_clone") != (void *)clone);
	int (*done)(struct handle *) = dlsym(cutils, "native_handle_close"), (*delete)(struct handle *) = dlsym(cutils, "native_handle_delete");
	int p[2], before; struct stat a, b;
	assert(!pipe(p) && !fstat(p[0], &a)); before = lowest();

	struct handle h = { 12, 1, 2, { p[0], 7, 8 } }, *c = clone(&h);
	if (!c) { puts("handle: NO COPY"); return 1; }
	assert(c->version == 12 && c->fds == 1 && c->ints == 2 && c->data[1] == 7 && c->data[2] == 8);
	assert(c->data[0] != p[0] && !fstat(c->data[0], &b) && a.st_ino == b.st_ino);
	assert(!done(c) && !delete(c) && lowest() == before);   // Android's own functions take it back

	assert(!clone(&(struct handle){ 12, 2, 0, { p[0], 9999 } }) && lowest() == before);   // the first copy is closed again
	assert(!clone(&(struct handle){ 12, -1, 0 }) && !clone(&(struct handle){ 12, 0, 1025 }));
	puts("handle: ok");
	return 0;
}
