#define _GNU_SOURCE
#define XR_USE_PLATFORM_ANDROID
#define XR_USE_GRAPHICS_API_OPENGL_ES
#define XR_NO_PROTOTYPES
#include <dlfcn.h>
#include <math.h>
#include <stdio.h>
#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <jni.h>
#include <android/log.h>
#include <EGL/egl.h>
#include <GLES3/gl32.h>
#include <openxr/openxr.h>
#include <openxr/openxr_platform.h>
#include "oldvr.h"

#define API __attribute__((visibility("default")))
#define say(...) __android_log_print(ANDROID_LOG_INFO, "q3oldvr", __VA_ARGS__)
#define LOADER "/data/steamvr/runtime/bin/androidarm64/libopenxr_loader.so"
#define IMAGES 8
#define BUZZ_SAMPLES 25
#define BUZZ_MS 2
int __system_property_get(const char *name, char *out);
#define LAYERS 8

#define CALLS(X) X(xrDestroyInstance) X(xrGetInstanceProperties) X(xrGetSystem) X(xrEnumerateViewConfigurationViews) \
	X(xrGetOpenGLESGraphicsRequirementsKHR) X(xrCreateSession) X(xrDestroySession) X(xrBeginSession) X(xrEndSession) X(xrPollEvent) \
	X(xrCreateReferenceSpace) X(xrDestroySpace) X(xrLocateSpace) X(xrLocateViews) X(xrGetReferenceSpaceBoundsRect) \
	X(xrCreateSwapchain) X(xrDestroySwapchain) X(xrEnumerateSwapchainImages) X(xrAcquireSwapchainImage) X(xrWaitSwapchainImage) \
	X(xrReleaseSwapchainImage) X(xrWaitFrame) X(xrBeginFrame) X(xrEndFrame) X(xrStringToPath) X(xrCreateActionSet) X(xrCreateAction) \
	X(xrSuggestInteractionProfileBindings) X(xrAttachSessionActionSets) X(xrSyncActions) X(xrCreateActionSpace) X(xrGetActionStateBoolean) \
	X(xrGetActionStateFloat) X(xrGetActionStateVector2f) X(xrGetActionStatePose) X(xrApplyHapticFeedback) X(xrStopHapticFeedback)
#define FIELD(name) PFN_##name name;
static struct { CALLS(FIELD) } xr;

struct Chain {
	GLenum format, target;
	int width, height, layers, count;
	GLuint picture[IMAGES];
	struct { XrSwapchain chain; GLuint picture[IMAGES]; } out[2];
	struct Chain *next;
};

enum { STICK, TRIGGER, SQUEEZE, CLICK, LOWER, UPPER, MENU, ON_TRIGGER, ON_STICK, ON_LOWER, ON_UPPER, ON_REST, AIM, GRIP, BUZZ, ACTIONS };
static const struct { const char *name; XrActionType type; const char *left, *right; } actions[ACTIONS] = {
	{ "stick", XR_ACTION_TYPE_VECTOR2F_INPUT, "input/thumbstick", "input/thumbstick" },
	{ "trigger", XR_ACTION_TYPE_FLOAT_INPUT, "input/trigger/value", "input/trigger/value" },
	{ "squeeze", XR_ACTION_TYPE_FLOAT_INPUT, "input/squeeze/value", "input/squeeze/value" },
	{ "stick_click", XR_ACTION_TYPE_BOOLEAN_INPUT, "input/thumbstick/click", "input/thumbstick/click" },
	{ "lower", XR_ACTION_TYPE_BOOLEAN_INPUT, "input/x/click", "input/a/click" },
	{ "upper", XR_ACTION_TYPE_BOOLEAN_INPUT, "input/y/click", "input/b/click" },
	{ "menu", XR_ACTION_TYPE_BOOLEAN_INPUT, "input/menu/click", 0 },
	{ "trigger_touch", XR_ACTION_TYPE_BOOLEAN_INPUT, "input/trigger/touch", "input/trigger/touch" },
	{ "stick_touch", XR_ACTION_TYPE_BOOLEAN_INPUT, "input/thumbstick/touch", "input/thumbstick/touch" },
	{ "lower_touch", XR_ACTION_TYPE_BOOLEAN_INPUT, "input/x/touch", "input/a/touch" },
	{ "upper_touch", XR_ACTION_TYPE_BOOLEAN_INPUT, "input/y/touch", "input/b/touch" },
	{ "rest_touch", XR_ACTION_TYPE_BOOLEAN_INPUT, "input/thumbrest/touch", "input/thumbrest/touch" },
	{ "aim", XR_ACTION_TYPE_POSE_INPUT, "input/aim/pose", "input/aim/pose" },
	{ "grip", XR_ACTION_TYPE_POSE_INPUT, "input/grip/pose", "input/grip/pose" },
	{ "buzz", XR_ACTION_TYPE_VIBRATION_OUTPUT, "output/haptic", "output/haptic" },
};

static struct {
	void *library;
	XrInstance instance;
	XrSystemId system;
	XrSession session;
	XrSessionState state;
	bool running, floor, waits;
	int width, height, tracked;
	XrSpace space[4], view, hand[2][2];
	XrActionSet set;
	XrAction action[ACTIONS];
	XrPath side[2];
	XrTime synced, shown, period;
	XrView views[2];
	struct { XrTime time; bool real; } waited[16];
	unsigned put, taken;
	XrTime current;
	bool begun, real;
	int events[32];
	unsigned event_put, event_taken;
	Chain *chains;
	unsigned frames, failed, recentered;
	XrTime counted;
} vr;
static pthread_mutex_t lock;
static pthread_once_t once = PTHREAD_ONCE_INIT;
static const XrPosef nowhere = { { 0, 0, 0, 1 }, { 0, 0, 0 } };

static void prepare(void)
{
	pthread_mutexattr_t how;
	pthread_mutexattr_init(&how);
	pthread_mutexattr_settype(&how, PTHREAD_MUTEX_RECURSIVE);
	pthread_mutex_init(&lock, &how);
}
static void enter(void) { pthread_once(&once, prepare); pthread_mutex_lock(&lock); }
static void leave(void) { pthread_mutex_unlock(&lock); }

static bool good(XrResult result, const char *what)
{
	static int told;
	if (XR_FAILED(result) && told < 60) { told++; say("%s failed: %d", what, result); }
	return XR_SUCCEEDED(result);
}
#define TRY(name, ...) good(xr.name(__VA_ARGS__), #name)

static XrTime now(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec * 1000000000LL + t.tv_nsec;
}
static void rest(long milliseconds)
{
	struct timespec t = { milliseconds / 1000, milliseconds % 1000 * 1000000 };
	nanosleep(&t, 0);
}

static XrVector3f turned(XrQuaternionf q, XrVector3f v)
{
	float x = 2 * (q.y * v.z - q.z * v.y), y = 2 * (q.z * v.x - q.x * v.z), z = 2 * (q.x * v.y - q.y * v.x);
	return (XrVector3f){ v.x + q.w * x + q.y * z - q.z * y, v.y + q.w * y + q.z * x - q.x * z, v.z + q.w * z + q.x * y - q.y * x };
}
static XrPosef after(XrPosef a, XrPosef b)
{
	XrQuaternionf p = a.orientation, q = b.orientation;
	XrVector3f v = turned(p, b.position);
	return (XrPosef){ { p.w * q.x + p.x * q.w + p.y * q.z - p.z * q.y, p.w * q.y - p.x * q.z + p.y * q.w + p.z * q.x,
		p.w * q.z + p.x * q.y - p.y * q.x + p.z * q.w, p.w * q.w - p.x * q.x - p.y * q.y - p.z * q.z },
		{ a.position.x + v.x, a.position.y + v.y, a.position.z + v.z } };
}
static XrPosef back(XrPosef a)
{
	XrQuaternionf q = { -a.orientation.x, -a.orientation.y, -a.orientation.z, a.orientation.w };
	XrVector3f v = turned(q, a.position);
	return (XrPosef){ q, { -v.x, -v.y, -v.z } };
}
static Pose old_pose(XrPosef p) { return (Pose){ { p.orientation.x, p.orientation.y, p.orientation.z, p.orientation.w }, { p.position.x, p.position.y, p.position.z } }; }
static XrPosef new_pose(Pose p) { return (XrPosef){ { p.turn.x, p.turn.y, p.turn.z, p.turn.w }, { p.at.x, p.at.y, p.at.z } }; }
static Mat matrix(XrPosef p)
{
	Mat out = { { { 0 } } };
	for (int k = 0; k < 3; k++) {
		XrVector3f v = turned(p.orientation, (XrVector3f){ k == 0, k == 1, k == 2 });
		out.m[0][k] = v.x; out.m[1][k] = v.y; out.m[2][k] = v.z;
	}
	out.m[0][3] = p.position.x; out.m[1][3] = p.position.y; out.m[2][3] = p.position.z; out.m[3][3] = 1;
	return out;
}
static Mat projection(XrFovf f)
{
	float l = tanf(f.angleLeft), r = tanf(f.angleRight), u = tanf(f.angleUp), d = tanf(f.angleDown);
	Mat out = { { { 0 } } };
	out.m[0][0] = 2 / (r - l); out.m[0][2] = (r + l) / (r - l);
	out.m[1][1] = 2 / (u - d); out.m[1][2] = (u + d) / (u - d);
	out.m[2][2] = -1; out.m[2][3] = -.2f; out.m[3][2] = -1;
	return out;
}
static bool field(const EyePicture *eye, XrFovf *out)
{
	float a = eye->tangents.m[0][0], b = eye->tangents.m[0][2], c = eye->tangents.m[1][1], d = eye->tangents.m[1][2];
	float x = eye->rect[0], y = eye->rect[1], w = eye->rect[2], h = eye->rect[3];
	if (fabsf(a) < 1e-4f || fabsf(c) < 1e-4f) return false;
	if (!(w > 0 && h > 0)) { x = y = 0; w = h = 1; }
	*out = (XrFovf){ atanf((x + b) / a), atanf((x + w + b) / a), atanf((y + h + d) / c), atanf((y + d) / c) };
	return true;
}

static void event(int kind)
{
	if (vr.event_put - vr.event_taken < 32) vr.events[vr.event_put++ % 32] = kind;
}
static void follow(void)
{
	XrEventDataBuffer data = { XR_TYPE_EVENT_DATA_BUFFER };
	while (vr.instance && xr.xrPollEvent(vr.instance, &data) == XR_SUCCESS) {
		if (data.type == XR_TYPE_EVENT_DATA_REFERENCE_SPACE_CHANGE_PENDING) vr.recentered++;
		if (data.type == XR_TYPE_EVENT_DATA_SESSION_STATE_CHANGED) {
			XrSessionState before = vr.state;
			vr.state = ((XrEventDataSessionStateChanged *)&data)->state;
			say("session state %d", vr.state);
			if (vr.state == XR_SESSION_STATE_READY && !vr.running) {
				XrSessionBeginInfo info = { XR_TYPE_SESSION_BEGIN_INFO, 0, XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO };
				vr.running = good(xr.xrBeginSession(vr.session, &info), "starting the session");
				if (vr.running) say("session runs");
			}
			if (vr.state == XR_SESSION_STATE_STOPPING && vr.running) {
				vr.running = false;
				TRY(xrEndSession, vr.session);
			}
			bool saw = before == XR_SESSION_STATE_VISIBLE || before == XR_SESSION_STATE_FOCUSED;
			bool sees = vr.state == XR_SESSION_STATE_VISIBLE || vr.state == XR_SESSION_STATE_FOCUSED;
			if (before == XR_SESSION_STATE_FOCUSED && vr.state != before) event(UNFOCUSED);
			if (saw && !sees) event(HIDDEN);
			if (sees && !saw) event(VISIBLE);
			if (vr.state == XR_SESSION_STATE_FOCUSED && before != vr.state) event(FOCUSED);
		}
		data = (XrEventDataBuffer){ XR_TYPE_EVENT_DATA_BUFFER };
	}
}

static bool start(const Java *java)
{
	PFN_xrGetInstanceProcAddr find = 0;
	PFN_xrInitializeLoaderKHR first = 0;
	PFN_xrCreateInstance create = 0;
	PFN_xrEnumerateInstanceExtensionProperties list = 0;
	if (!vr.library) vr.library = dlopen(LOADER, RTLD_NOW | RTLD_LOCAL);
	if (!vr.library) vr.library = dlopen("libopenxr_loader.so", RTLD_NOW | RTLD_LOCAL);
	if (!vr.library) { say("no OpenXR loader: %s", dlerror()); return false; }
	*(void **)&find = dlsym(vr.library, "xrGetInstanceProcAddr");
	if (!find) return false;
	find(0, "xrInitializeLoaderKHR", (PFN_xrVoidFunction *)&first);
	find(0, "xrCreateInstance", (PFN_xrVoidFunction *)&create);
	find(0, "xrEnumerateInstanceExtensionProperties", (PFN_xrVoidFunction *)&list);
	if (first) {
		XrLoaderInitInfoAndroidKHR info = { XR_TYPE_LOADER_INIT_INFO_ANDROID_KHR, 0, java->vm, java->activity };
		good(first((XrLoaderInitInfoBaseHeaderKHR *)&info), "xrInitializeLoaderKHR");
	}
	if (!create || !list) return false;
	uint32_t count = 0;
	if (good(list(0, 0, &count, 0), "extensions") && count) {
		XrExtensionProperties *have = calloc(count, sizeof *have);
		for (uint32_t k = 0; have && k < count; k++) have[k].type = XR_TYPE_EXTENSION_PROPERTIES;
		if (have && good(list(0, count, &count, have), "extensions"))
			for (uint32_t k = 0; k < count; k++) vr.floor |= !strcmp(have[k].extensionName, XR_EXT_LOCAL_FLOOR_EXTENSION_NAME);
		free(have);
	}
	const char *names[] = { XR_KHR_ANDROID_CREATE_INSTANCE_EXTENSION_NAME, XR_KHR_OPENGL_ES_ENABLE_EXTENSION_NAME, XR_EXT_LOCAL_FLOOR_EXTENSION_NAME };
	XrInstanceCreateInfoAndroidKHR android = { XR_TYPE_INSTANCE_CREATE_INFO_ANDROID_KHR, 0, java->vm, java->activity };
	XrInstanceCreateInfo info = { XR_TYPE_INSTANCE_CREATE_INFO, &android };
	strcpy(info.applicationInfo.applicationName, "Older Quest game");
	strcpy(info.applicationInfo.engineName, "oldvr");
	info.applicationInfo.apiVersion = XR_MAKE_VERSION(1, 0, 0);
	info.enabledExtensionCount = vr.floor ? 3 : 2;
	info.enabledExtensionNames = names;
	if (!good(create(&info, &vr.instance), "xrCreateInstance")) { vr.instance = 0; return false; }
#define FIND(name) if (XR_FAILED(find(vr.instance, #name, (PFN_xrVoidFunction *)&xr.name)) || !xr.name) { say("missing: " #name); return false; }
	CALLS(FIND)
	XrInstanceProperties about = { XR_TYPE_INSTANCE_PROPERTIES };
	if (TRY(xrGetInstanceProperties, vr.instance, &about)) say("runtime %s", about.runtimeName);
	XrSystemGetInfo system = { XR_TYPE_SYSTEM_GET_INFO, 0, XR_FORM_FACTOR_HEAD_MOUNTED_DISPLAY };
	if (!TRY(xrGetSystem, vr.instance, &system, &vr.system)) return false;
	XrViewConfigurationView views[2] = { { XR_TYPE_VIEW_CONFIGURATION_VIEW }, { XR_TYPE_VIEW_CONFIGURATION_VIEW } };
	count = 2;
	if (TRY(xrEnumerateViewConfigurationViews, vr.instance, vr.system, XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO, 2, &count, views)) {
		vr.width = views[0].recommendedImageRectWidth;
		vr.height = views[0].recommendedImageRectHeight;
	}
	say("eye pictures of %dx%d", vr.width, vr.height);
	return true;
}

static void make_actions(void)
{
	XrActionSetCreateInfo set = { XR_TYPE_ACTION_SET_CREATE_INFO };
	strcpy(set.actionSetName, "game");
	strcpy(set.localizedActionSetName, "Game");
	TRY(xrStringToPath, vr.instance, "/user/hand/left", &vr.side[0]);
	TRY(xrStringToPath, vr.instance, "/user/hand/right", &vr.side[1]);
	if (!TRY(xrCreateActionSet, vr.instance, &set, &vr.set)) return;
	XrActionSuggestedBinding bindings[2 * ACTIONS];
	uint32_t count = 0;
	for (int k = 0; k < ACTIONS; k++) {
		XrActionCreateInfo info = { XR_TYPE_ACTION_CREATE_INFO };
		strcpy(info.actionName, actions[k].name);
		strcpy(info.localizedActionName, actions[k].name);
		info.actionType = actions[k].type;
		info.countSubactionPaths = 2;
		info.subactionPaths = vr.side;
		if (!TRY(xrCreateAction, vr.set, &info, &vr.action[k])) continue;
		for (int side = 0; side < 2; side++) {
			const char *tail = side ? actions[k].right : actions[k].left;
			char path[80] = "/user/hand/";
			if (!tail) continue;
			strcat(strcat(path, side ? "right/" : "left/"), tail);
			bindings[count].action = vr.action[k];
			if (TRY(xrStringToPath, vr.instance, path, &bindings[count].binding)) count++;
		}
	}
	XrInteractionProfileSuggestedBinding all = { XR_TYPE_INTERACTION_PROFILE_SUGGESTED_BINDING, 0, 0, count, bindings };
	TRY(xrStringToPath, vr.instance, "/interaction_profiles/oculus/touch_controller", &all.interactionProfile);
	TRY(xrSuggestInteractionProfileBindings, vr.instance, &all);
}

static void sync_input(void)
{
	XrTime t = now();
	if (!vr.running || t - vr.synced < 4000000) return;
	vr.synced = t;
	XrActiveActionSet set = { vr.set, XR_NULL_PATH };
	XrActionsSyncInfo info = { XR_TYPE_ACTIONS_SYNC_INFO, 0, 1, &set };
	TRY(xrSyncActions, vr.session, &info);
}
static XrActionStateGetInfo ask(int action, int side) { return (XrActionStateGetInfo){ XR_TYPE_ACTION_STATE_GET_INFO, 0, vr.action[action], vr.side[side] }; }
static bool pressed(int action, int side)
{
	XrActionStateGetInfo info = ask(action, side);
	XrActionStateBoolean out = { XR_TYPE_ACTION_STATE_BOOLEAN };
	return XR_SUCCEEDED(xr.xrGetActionStateBoolean(vr.session, &info, &out)) && out.isActive && out.currentState;
}
static float pulled(int action, int side)
{
	XrActionStateGetInfo info = ask(action, side);
	XrActionStateFloat out = { XR_TYPE_ACTION_STATE_FLOAT };
	return XR_SUCCEEDED(xr.xrGetActionStateFloat(vr.session, &info, &out)) && out.isActive ? out.currentState : 0;
}
static bool there(int side)
{
	XrActionStateGetInfo info = ask(GRIP, side);
	XrActionStatePose out = { XR_TYPE_ACTION_STATE_POSE };
	return vr.running && XR_SUCCEEDED(xr.xrGetActionStatePose(vr.session, &info, &out)) && out.isActive;
}

static XrSpace base(int space)
{
	int k = space == 1 ? 1 : space == 3 ? 2 : 0;
	return vr.space[k] ? vr.space[k] : vr.space[0];
}
static XrTime moment(double seconds)
{
	XrTime t = (XrTime)(seconds * 1e9);
	return t > 0 ? t : now();
}
static uint32_t locate(XrSpace space, XrTime time, Body *out)
{
	XrSpaceVelocity speed = { XR_TYPE_SPACE_VELOCITY };
	XrSpaceLocation place = { XR_TYPE_SPACE_LOCATION, &speed };
	memset(out, 0, sizeof *out);
	out->pose.turn.w = 1;
	out->time = time / 1e9;
	out->ahead = (time - now()) / 1e9;
	if (!vr.running || !space || XR_FAILED(xr.xrLocateSpace(space, base(vr.tracked), time, &place))) return 0;
	uint32_t status = 0;
	if (place.locationFlags & XR_SPACE_LOCATION_ORIENTATION_VALID_BIT) status |= TURN_VALID; else place.pose.orientation = nowhere.orientation;
	if (place.locationFlags & XR_SPACE_LOCATION_POSITION_VALID_BIT) status |= PLACE_VALID; else place.pose.position = nowhere.position;
	if (place.locationFlags & XR_SPACE_LOCATION_ORIENTATION_TRACKED_BIT) status |= TURN_TRACKED;
	if (place.locationFlags & XR_SPACE_LOCATION_POSITION_TRACKED_BIT) status |= PLACE_TRACKED;
	out->pose = old_pose(place.pose);
	if (speed.velocityFlags & XR_SPACE_VELOCITY_ANGULAR_VALID_BIT) out->turning = (Vec3){ speed.angularVelocity.x, speed.angularVelocity.y, speed.angularVelocity.z };
	if (speed.velocityFlags & XR_SPACE_VELOCITY_LINEAR_VALID_BIT) out->moving = (Vec3){ speed.linearVelocity.x, speed.linearVelocity.y, speed.linearVelocity.z };
	return status;
}
static void look(XrTime time)
{
	XrViewLocateInfo info = { XR_TYPE_VIEW_LOCATE_INFO, 0, XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO, time, vr.view };
	XrViewState state = { XR_TYPE_VIEW_STATE };
	XrView views[2] = { { XR_TYPE_VIEW }, { XR_TYPE_VIEW } };
	uint32_t count = 0;
	if (vr.running && XR_SUCCEEDED(xr.xrLocateViews(vr.session, &info, &state, 2, &count, views)) && count == 2 && views[0].fov.angleRight > views[0].fov.angleLeft)
		memcpy(vr.views, views, sizeof views);
}

static void wait_frame(void)
{
	enter();
	follow();
	bool real = vr.running;
	XrSession session = vr.session;
	leave();
	XrFrameState state = { XR_TYPE_FRAME_STATE };
	if (real) real = TRY(xrWaitFrame, session, 0, &state);
	if (!real) { rest(13); state.predictedDisplayTime = now() + 30000000; state.predictedDisplayPeriod = 13888889; }
	enter();
	vr.shown = state.predictedDisplayTime;
	if (state.predictedDisplayPeriod > 0) vr.period = state.predictedDisplayPeriod;
	if (vr.put - vr.taken == 16) vr.taken++;
	vr.waited[vr.put % 16].time = state.predictedDisplayTime;
	vr.waited[vr.put++ % 16].real = real;
	look(state.predictedDisplayTime);
	sync_input();
	leave();
}
static void begin_frame(void)
{
	enter();
	bool empty = vr.put == vr.taken;
	leave();
	if (empty) wait_frame();
	enter();
	if (vr.put != vr.taken) {
		vr.current = vr.waited[vr.taken % 16].time;
		vr.real = vr.waited[vr.taken++ % 16].real && vr.running;
	}
	XrSession session = vr.session;
	bool real = vr.real;
	vr.begun = true;
	leave();
	if (real && !TRY(xrBeginFrame, session, 0)) { enter(); vr.real = false; leave(); }
}

static bool ready(Chain *c, int eye)
{
	if (c->out[eye].chain) return true;
	XrSwapchainCreateInfo info = { XR_TYPE_SWAPCHAIN_CREATE_INFO };
	info.usageFlags = XR_SWAPCHAIN_USAGE_COLOR_ATTACHMENT_BIT | XR_SWAPCHAIN_USAGE_SAMPLED_BIT | XR_SWAPCHAIN_USAGE_TRANSFER_DST_BIT;
	info.format = c->format == GL_RGBA16F ? GL_RGBA16F : GL_SRGB8_ALPHA8;
	info.sampleCount = info.faceCount = info.arraySize = info.mipCount = 1;
	info.width = c->width;
	info.height = c->height;
	if (!TRY(xrCreateSwapchain, vr.session, &info, &c->out[eye].chain)) { c->out[eye].chain = 0; return false; }
	XrSwapchainImageOpenGLESKHR images[IMAGES];
	uint32_t count = 0;
	for (int k = 0; k < IMAGES; k++) images[k] = (XrSwapchainImageOpenGLESKHR){ XR_TYPE_SWAPCHAIN_IMAGE_OPENGL_ES_KHR };
	if (!TRY(xrEnumerateSwapchainImages, c->out[eye].chain, IMAGES, &count, (XrSwapchainImageBaseHeader *)images)) {
		xr.xrDestroySwapchain(c->out[eye].chain);
		c->out[eye].chain = 0;
		return false;
	}
	for (uint32_t k = 0; k < count; k++) c->out[eye].picture[k] = images[k].image;
	return true;
}
static bool hand_over(Chain *c, int index, int eye)
{
	uint32_t to = 0;
	if (index < 0 || index >= c->count || !ready(c, eye)) return false;
	XrSwapchain chain = c->out[eye].chain;
	if (!TRY(xrAcquireSwapchainImage, chain, 0, &to)) return false;
	XrSwapchainImageWaitInfo wait = { XR_TYPE_SWAPCHAIN_IMAGE_WAIT_INFO, 0, XR_INFINITE_DURATION };
	bool done = TRY(xrWaitSwapchainImage, chain, &wait);
	if (done) {
		while (glGetError() != GL_NO_ERROR);
		glCopyImageSubData(c->picture[index], c->target, 0, 0, 0, c->layers > 1 ? eye : 0, c->out[eye].picture[to], GL_TEXTURE_2D, 0, 0, 0, 0, c->width, c->height, 1);
		GLenum error = glGetError();
		if (error) good(XR_ERROR_RUNTIME_FAILURE, "copying the picture");
		static int told;
		if (told++ < 2) say("picture %dx%d format 0x%x, layer %d of %d: 0x%x", c->width, c->height, c->format, eye, c->layers, error);
		done = !error;
	}
	return TRY(xrReleaseSwapchainImage, chain, 0) && done;
}

static void end_frame(const Layer *const *layers, uint32_t count)
{
	enter();
	bool begun = vr.begun;
	leave();
	if (!begun) begin_frame();
	enter();
	vr.begun = false;
	if (!vr.real || !vr.running) { leave(); return; }
	XrCompositionLayerProjectionView views[LAYERS][2];
	XrCompositionLayerProjection out[LAYERS];
	const XrCompositionLayerBaseHeader *list[LAYERS];
	uint32_t used = 0;
	static unsigned told, skipped;
	for (uint32_t k = 0; layers && k < count && used < LAYERS; k++) {
		const Projection *in = (const Projection *)layers[k];
		if (!in) continue;
		if (in->head.type != 1) {
			if (!(skipped & 1u << (in->head.type & 31))) say("layers of type %d are left out", in->head.type);
			skipped |= 1u << (in->head.type & 31);
			continue;
		}
		bool whole = true;
		bool fixed = in->head.flags & 4;
		for (int eye = 0; eye < 2 && whole; eye++) {
			const EyePicture *from = &in->eye[eye];
			XrCompositionLayerProjectionView *to = &views[used][eye];
			*to = (XrCompositionLayerProjectionView){ XR_TYPE_COMPOSITION_LAYER_PROJECTION_VIEW };
			whole = (uintptr_t)from->chain > 4096 && field(from, &to->fov) && hand_over(from->chain, from->index, eye);
			if (!whole) break;
			to->pose = fixed ? vr.views[eye].pose : after(new_pose(in->pose.pose), vr.views[eye].pose);
			float x = from->rect[0], y = from->rect[1], w = from->rect[2], h = from->rect[3];
			if (!(w > 0 && h > 0)) { x = y = 0; w = h = 1; }
			to->subImage.swapchain = from->chain->out[eye].chain;
			to->subImage.imageRect = (XrRect2Di){ { (int)(x * from->chain->width + .5f), (int)(y * from->chain->height + .5f) }, { (int)(w * from->chain->width + .5f), (int)(h * from->chain->height + .5f) } };
			if (told < 2) {
				told++;
				say("eye %d: picture of %d, part %.2f %.2f %.2f %.2f, seen %.1f %.1f %.1f %.1f degrees", eye, from->index, x, y, w, h,
					to->fov.angleLeft * 57.3f, to->fov.angleRight * 57.3f, to->fov.angleUp * 57.3f, to->fov.angleDown * 57.3f);
			}
		}
		if (!whole) continue;
		out[used] = (XrCompositionLayerProjection){ XR_TYPE_COMPOSITION_LAYER_PROJECTION, 0, 0, fixed ? vr.view : base(vr.tracked), 2, views[used] };
		if (in->head.target == 5) out[used].layerFlags = XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT | (in->head.source == 2 ? XR_COMPOSITION_LAYER_UNPREMULTIPLIED_ALPHA_BIT : 0);
		list[used] = (const XrCompositionLayerBaseHeader *)&out[used];
		used++;
	}
	glFlush();
	XrFrameEndInfo info = { XR_TYPE_FRAME_END_INFO, 0, vr.current, XR_ENVIRONMENT_BLEND_MODE_OPAQUE, used, list };
	XrSession session = vr.session;
	vr.frames++;
	if (!used) vr.failed++;
	XrTime t = now();
	if (!vr.counted) vr.counted = t;
	if (t - vr.counted > 10000000000LL) {
		say("%.1f pictures a second, %u of %u empty", vr.frames * 1e9 / (t - vr.counted), vr.failed, vr.frames);
		vr.frames = vr.failed = 0;
		vr.counted = t;
	}
	TRY(xrEndFrame, session, &info);
	leave();
}

API const char *vrapi_GetVersionString(void) { return "1.1.40.0 on OpenXR"; }
API double vrapi_GetTimeInSeconds(void) { return now() / 1e9; }

API int vrapi_Initialize(const InitParms *in)
{
	if (!in) return -1;
	say("game made for %d.%d.%d, graphics 0x%x", in->product, in->major, in->minor, in->graphics);
	if ((in->graphics & 0xff0000) != 0x10000) { say("only OpenGL ES works"); return -1; }
	enter();
	bool fine = vr.instance && vr.set;
	if (!fine) {
		vr.period = 13888889;
		vr.width = 1440;
		vr.height = 1584;
		for (int eye = 0; eye < 2; eye++) {
			vr.views[eye].pose = nowhere;
			vr.views[eye].pose.position.x = eye ? .032f : -.032f;
			vr.views[eye].fov = (XrFovf){ atanf(eye ? -.8391f : -1.3764f), atanf(eye ? 1.3764f : .8391f), atanf(.9657f), atanf(-1.4281f) };
		}
		fine = start(&in->java);
		if (fine) make_actions();
	}
	leave();
	return fine ? 0 : -1;
}

static void close_session(void)
{
	for (Chain *c = vr.chains; c; c = c->next)
		for (int eye = 0; eye < 2; eye++) {
			if (c->out[eye].chain) xr.xrDestroySwapchain(c->out[eye].chain);
			c->out[eye].chain = 0;
		}
	if (vr.session) TRY(xrDestroySession, vr.session);
	if (vr.running) { event(UNFOCUSED); event(HIDDEN); }
	vr.session = 0;
	vr.running = vr.begun = vr.real = false;
	vr.state = XR_SESSION_STATE_UNKNOWN;
	memset(vr.space, 0, sizeof vr.space);
	memset(vr.hand, 0, sizeof vr.hand);
	vr.view = 0;
	vr.put = vr.taken = 0;
}

API void vrapi_Shutdown(void)
{
	enter();
	if (vr.instance) {
		close_session();
		xr.xrDestroyInstance(vr.instance);
		vr.instance = 0;
		vr.set = 0;
	}
	leave();
}

static void make_space(XrReferenceSpaceType type, XrSpace *out)
{
	XrReferenceSpaceCreateInfo info = { XR_TYPE_REFERENCE_SPACE_CREATE_INFO, 0, type, nowhere };
	if (!TRY(xrCreateReferenceSpace, vr.session, &info, out)) *out = 0;
}

API void *vrapi_EnterVrMode(const ModeParms *in)
{
	if (!in) return 0;
	enter();
	if (!vr.instance) { leave(); return 0; }
	if (vr.session) close_session();
	EGLDisplay display = in->display ? (EGLDisplay)(uintptr_t)in->display : eglGetCurrentDisplay();
	EGLContext context = in->context ? (EGLContext)(uintptr_t)in->context : eglGetCurrentContext();
	if (!display) display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
	EGLint number = 0, count = 0;
	EGLConfig config = 0;
	eglQueryContext(display, context, EGL_CONFIG_ID, &number);
	EGLint wanted[] = { EGL_CONFIG_ID, number, EGL_NONE };
	if (number) eglChooseConfig(display, wanted, &config, 1, &count);
	EGLContext helper = EGL_NO_CONTEXT;
	EGLSurface surface = EGL_NO_SURFACE;
	say("enter VR: flags 0x%x, context %s, config %d, current %d", in->flags, in->context ? "given" : "current", number, eglGetCurrentContext() != EGL_NO_CONTEXT);
	if (eglGetCurrentContext() == EGL_NO_CONTEXT && context) {
		EGLint version[] = { EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE }, size[] = { EGL_WIDTH, 16, EGL_HEIGHT, 16, EGL_NONE };
		helper = eglCreateContext(display, config, context, version);
		surface = eglCreatePbufferSurface(display, config, size);
		if (!eglMakeCurrent(display, surface, surface, helper)) say("no context to start with: 0x%x", eglGetError());
	}
	XrGraphicsRequirementsOpenGLESKHR needs = { XR_TYPE_GRAPHICS_REQUIREMENTS_OPENGL_ES_KHR };
	TRY(xrGetOpenGLESGraphicsRequirementsKHR, vr.instance, vr.system, &needs);
	XrGraphicsBindingOpenGLESAndroidKHR graphics = { XR_TYPE_GRAPHICS_BINDING_OPENGL_ES_ANDROID_KHR, 0, display, config, context };
	XrSessionCreateInfo info = { XR_TYPE_SESSION_CREATE_INFO, &graphics, 0, vr.system };
	bool fine = TRY(xrCreateSession, vr.instance, &info, &vr.session);
	if (!fine) vr.session = 0;
	if (fine) {
		make_space(XR_REFERENCE_SPACE_TYPE_LOCAL, &vr.space[0]);
		make_space(vr.floor ? XR_REFERENCE_SPACE_TYPE_LOCAL_FLOOR_EXT : XR_REFERENCE_SPACE_TYPE_STAGE, &vr.space[1]);
		make_space(XR_REFERENCE_SPACE_TYPE_STAGE, &vr.space[2]);
		make_space(XR_REFERENCE_SPACE_TYPE_VIEW, &vr.view);
		XrSessionActionSetsAttachInfo attach = { XR_TYPE_SESSION_ACTION_SETS_ATTACH_INFO, 0, 1, &vr.set };
		TRY(xrAttachSessionActionSets, vr.session, &attach);
		for (int side = 0; side < 2; side++)
			for (int k = 0; k < 2; k++) {
				XrActionSpaceCreateInfo hand = { XR_TYPE_ACTION_SPACE_CREATE_INFO, 0, vr.action[k ? GRIP : AIM], vr.side[side], nowhere };
				if (!TRY(xrCreateActionSpace, vr.session, &hand, &vr.hand[side][k])) vr.hand[side][k] = 0;
			}
		for (int k = 0; k < 200 && !vr.running; k++) { follow(); if (!vr.running) rest(10); }
		if (!vr.running) say("session waits");
	}
	if (helper != EGL_NO_CONTEXT) {
		eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
		eglDestroySurface(display, surface);
		eglDestroyContext(display, helper);
	}
	leave();
	return fine ? &vr : 0;
}
API void vrapi_LeaveVrMode(void *ovr)
{
	say("leave VR");
	enter();
	if (vr.instance) close_session();
	leave();
}

API int vrapi_WaitFrame(void *ovr, uint64_t frame) { vr.waits = true; wait_frame(); return OK; }
API int vrapi_BeginFrame(void *ovr, uint64_t frame) { begin_frame(); return OK; }
API int vrapi_SubmitFrame2(void *ovr, const Submit *in)
{
	if (!in) return BAD_PARAMETER;
	end_frame(in->layers, in->count);
	return OK;
}
API void vrapi_SubmitFrame(void *ovr, const void *in)
{
	static int told;
	if (!told++) say("the oldest way to hand over pictures is not supported");
	end_frame(0, 0);
}
API double vrapi_GetPredictedDisplayTime(void *ovr, long long frame)
{
	enter();
	XrTime t = now(), out = vr.shown;
	if (!vr.waits && out) out += vr.period;
	if (out < t - 100000000) out = t + 2 * vr.period;
	leave();
	return out / 1e9;
}

API Tracking2 vrapi_GetPredictedTracking2(void *ovr, double seconds)
{
	Tracking2 out;
	memset(&out, 0, sizeof out);
	enter();
	XrTime time = moment(seconds);
	out.status = locate(vr.view, time, &out.head) | CONNECTED;
	for (int eye = 0; eye < 2; eye++) {
		out.eye[eye].projection = projection(vr.views[eye].fov);
		out.eye[eye].view = matrix(back(after(new_pose(out.head.pose), vr.views[eye].pose)));
	}
	leave();
	return out;
}
API Tracking vrapi_GetPredictedTracking(void *ovr, double seconds)
{
	Tracking out;
	memset(&out, 0, sizeof out);
	enter();
	out.status = locate(vr.view, moment(seconds), &out.head) | CONNECTED;
	leave();
	return out;
}
API void vrapi_RecenterPose(void *ovr) { }
API Pose vrapi_GetTrackingTransform(void *ovr, int which) { return old_pose(nowhere); }
API void vrapi_SetTrackingTransform(void *ovr, Pose pose) { }
API int vrapi_GetTrackingSpace(void *ovr) { return vr.tracked; }
API int vrapi_SetTrackingSpace(void *ovr, int space)
{
	enter();
	if (space != vr.tracked) say("tracking space %d", space);
	vr.tracked = space;
	leave();
	return OK;
}
API Pose vrapi_LocateTrackingSpace(void *ovr, int space)
{
	XrSpaceLocation place = { XR_TYPE_SPACE_LOCATION };
	enter();
	if (!vr.running || XR_FAILED(xr.xrLocateSpace(base(space), base(vr.tracked), vr.shown ? vr.shown : now(), &place)) ||
		!(place.locationFlags & XR_SPACE_LOCATION_ORIENTATION_VALID_BIT)) place.pose = nowhere;
	leave();
	return old_pose(place.pose);
}

static Chain *make_chain(ChainInfo in)
{
	static const GLenum oldest[] = { 0, GL_RGB565, GL_RGB5_A1, GL_RGBA4, GL_RGBA8, GL_SRGB8_ALPHA8, GL_RGBA16F, GL_DEPTH_COMPONENT16, GL_DEPTH_COMPONENT24, GL_DEPTH24_STENCIL8, GL_RG16F };
	Chain *c = calloc(1, sizeof *c);
	if (!c) return 0;
	c->format = in.format > 0 && in.format < 11 ? oldest[in.format] : (GLenum)in.format;
	c->width = in.width;
	c->height = in.height;
	c->layers = in.layers > 1 ? in.layers : 1;
	c->count = in.buffers < 1 ? 1 : in.buffers > IMAGES ? IMAGES : in.buffers;
	c->target = in.faces == 6 ? GL_TEXTURE_CUBE_MAP : c->layers > 1 ? GL_TEXTURE_2D_ARRAY : GL_TEXTURE_2D;
	int levels = in.levels > 0 ? in.levels : 1;
	GLint before = 0;
	glGetIntegerv(c->target == GL_TEXTURE_2D_ARRAY ? GL_TEXTURE_BINDING_2D_ARRAY : c->target == GL_TEXTURE_2D ? GL_TEXTURE_BINDING_2D : GL_TEXTURE_BINDING_CUBE_MAP, &before);
	while (glGetError() != GL_NO_ERROR);
	glGenTextures(c->count, c->picture);
	for (int k = 0; k < c->count; k++) {
		glBindTexture(c->target, c->picture[k]);
		if (c->target == GL_TEXTURE_2D_ARRAY) glTexStorage3D(c->target, levels, c->format, c->width, c->height, c->layers);
		else glTexStorage2D(c->target, levels, c->format, c->width, c->height);
		glTexParameteri(c->target, GL_TEXTURE_MIN_FILTER, levels > 1 ? GL_LINEAR_MIPMAP_LINEAR : GL_LINEAR);
		glTexParameteri(c->target, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
		glTexParameteri(c->target, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
		glTexParameteri(c->target, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
	}
	GLenum error = glGetError();
	glBindTexture(c->target, before);
	say("pictures %dx%d format 0x%x layers %d levels %d times %d, usage 0x%llx: 0x%x", c->width, c->height, c->format, c->layers, levels, c->count, (unsigned long long)in.usage, error);
	enter();
	c->next = vr.chains;
	vr.chains = c;
	leave();
	return c;
}
API Chain *vrapi_CreateTextureSwapChain4(const ChainInfo *in) { return in ? make_chain(*in) : 0; }
API Chain *vrapi_CreateTextureSwapChain3(int type, int64_t format, int width, int height, int levels, int buffers)
{
	return make_chain((ChainInfo){ format, width, height, levels, type == 3 ? 6 : 1, type == 2 ? 2 : 1, buffers, 0, 1 });
}
API Chain *vrapi_CreateTextureSwapChain2(int type, int format, int width, int height, int levels, int buffers) { return vrapi_CreateTextureSwapChain3(type, format, width, height, levels, buffers); }
API Chain *vrapi_CreateTextureSwapChain(int type, int format, int width, int height, int levels, bool buffered) { return vrapi_CreateTextureSwapChain3(type, format, width, height, levels, buffered ? 3 : 1); }
API void vrapi_DestroyTextureSwapChain(Chain *c)
{
	if ((uintptr_t)c <= 4096) return;
	enter();
	for (Chain **at = &vr.chains; *at; at = &(*at)->next)
		if (*at == c) { *at = c->next; break; }
	for (int eye = 0; eye < 2; eye++) if (c->out[eye].chain) xr.xrDestroySwapchain(c->out[eye].chain);
	leave();
	glDeleteTextures(c->count, c->picture);
	free(c);
}
API int vrapi_GetTextureSwapChainLength(Chain *c) { return (uintptr_t)c > 4096 ? c->count : 0; }
API unsigned vrapi_GetTextureSwapChainHandle(Chain *c, int index) { return (uintptr_t)c > 4096 && index >= 0 && index < c->count ? c->picture[index] : 0; }
static void *no_surface(void)
{
	static int told;
	if (!told++) say("pictures from Android itself are not supported");
	return 0;
}
API void *vrapi_CreateAndroidSurfaceSwapChain(int width, int height) { return no_surface(); }
API void *vrapi_CreateAndroidSurfaceSwapChain2(int width, int height, bool secret) { return no_surface(); }
API void *vrapi_CreateAndroidSurfaceSwapChain3(void) { return no_surface(); }
API void *vrapi_GetTextureSwapChainAndroidSurface(Chain *c) { return 0; }

API void vrapi_SetPropertyInt(const Java *java, int what, int value) { }
API void vrapi_SetPropertyFloat(const Java *java, int what, float value) { }
API bool vrapi_GetPropertyInt(const Java *java, int what, int *value) { if (value) *value = 0; return true; }
API int vrapi_GetSystemPropertyInt(const Java *java, int what)
{
	switch (what) {
	case 0: return 320;
	case 1: return 4;
	case 2: return 4128;
	case 3: return 2208;
	case 4: return 72;
	case 5: return vr.width ? vr.width : 1440;
	case 6: return vr.height ? vr.height : 1584;
	case 7: return 108;
	case 8: return 110;
	case 15: return 2;
	case 16: case 17: case 64: return 1;
	}
	return 0;
}
API float vrapi_GetSystemPropertyFloat(const Java *java, int what)
{
	if (what == 7) return 2 * atanf(1.3764f) * 57.29578f;
	if (what == 8) return 2 * atanf(1.4281f) * 57.29578f;
	return vrapi_GetSystemPropertyInt(java, what);
}
API int vrapi_GetSystemPropertyFloatArray(const Java *java, int what, float *out, int room)
{
	if (what != 65 || room < 1 || !out) return 0;
	out[0] = 72;
	return 1;
}
API int vrapi_GetSystemPropertyInt64Array(const Java *java, int what, int64_t *out, int room) { return 0; }
API const char *vrapi_GetSystemPropertyString(const Java *java, int what) { return ""; }
API int vrapi_GetSystemStatusInt(const Java *java, int what)
{
	if (what == 1) return 1;
	if (what == 8) return 72;
	if (what == 13 || what == 15) return vr.recentered;
	return 0;
}
API float vrapi_GetSystemStatusFloat(const Java *java, int what) { return vrapi_GetSystemStatusInt(java, what); }

API int vrapi_SetClockLevels(void *ovr, int cpu, int gpu) { return OK; }
API int vrapi_SetPerfThread(void *ovr, int type, uint32_t thread) { return OK; }
API int vrapi_SetExtraLatencyMode(void *ovr, int mode) { return OK; }
API int vrapi_SetDisplayRefreshRate(void *ovr, float rate) { return rate > 71 && rate < 73 ? OK : BAD_PARAMETER; }
API Colour vrapi_GetHmdColorDesc(void *ovr) { return (Colour){ 5 }; }
API int vrapi_SetClientColorDesc(void *ovr, const Colour *colour) { return OK; }
API int vrapi_UpdateFoveation(void) { return OK; }
API bool vrapi_ShowSystemUI(const Java *java, int what) { return false; }
API void vrapi_ShowFatalError(const Java *java, const char *title, const char *message, const char *file, unsigned line) { say("the game gives up: %s, %s", title ? title : "", message ? message : ""); }
API int vrapi_PollEvent(int *out)
{
	if (!out) return BAD_PARAMETER;
	enter();
	follow();
	bool any = vr.event_put != vr.event_taken;
	*out = any ? vr.events[vr.event_taken++ % 32] : NONE;
	leave();
	return any ? OK : NO_EVENT;
}

API int vrapi_GetBoundaryGeometry(void *ovr, uint32_t room, uint32_t *count, Vec3 *out)
{
	XrExtent2Df size = { 0, 0 };
	if (!count) return BAD_PARAMETER;
	*count = 0;
	enter();
	bool known = vr.running && xr.xrGetReferenceSpaceBoundsRect(vr.session, XR_REFERENCE_SPACE_TYPE_STAGE, &size) == XR_SUCCESS && size.width > 0 && size.height > 0;
	leave();
	if (!known) return NO_BOUNDARY;
	*count = 4;
	for (uint32_t k = 0; out && k < 4 && k < room; k++) out[k] = (Vec3){ (k == 1 || k == 2 ? .5f : -.5f) * size.width, 0, (k > 1 ? .5f : -.5f) * size.height };
	return OK;
}
API int vrapi_GetBoundaryOrientedBoundingBox(void *ovr, Pose *pose, Vec3 *scale)
{
	if (pose) *pose = old_pose(nowhere);
	if (scale) *scale = (Vec3){ 0, 0, 0 };
	return NO_BOUNDARY;
}
API int vrapi_TestPointIsInBoundary(void *ovr, Vec3 point, bool *inside, void *result)
{
	if (inside) *inside = true;
	if (result) memset(result, 0, 32);
	return NO_BOUNDARY;
}
API int vrapi_GetBoundaryTriggerState(void *ovr, int device, void *result) { if (result) memset(result, 0, 32); return NO_BOUNDARY; }
API int vrapi_RequestBoundaryVisible(void *ovr, bool visible) { return OK; }
API int vrapi_GetBoundaryVisible(void *ovr, bool *visible) { if (visible) *visible = false; return OK; }

API int vrapi_EnumerateInputDevices(void *ovr, uint32_t index, Device *out)
{
	if (!out) return BAD_PARAMETER;
	int result = NO_DEVICE;
	enter();
	sync_input();
	for (int side = 0; side < 2; side++)
		if (there(side) && !index--) { *out = (Device){ REMOTE, side + 1 }; result = OK; break; }
	leave();
	return result;
}
API int vrapi_GetInputDeviceCapabilities(void *ovr, Device *out)
{
	if (!out || out->type != REMOTE || out->id < 1 || out->id > 2) return BAD_PARAMETER;
	Abilities *a = (Abilities *)out;
	bool left = out->id == 1;
	a->can = 1 | 2 | (left ? 4 : 8) | 0x40 | 0x80 | 0x200 | 0x400 | 0x2000 | 0x4000;
	a->buttons = (left ? 0x100 | 0x200 | 0x400 | 0x100000 : 1 | 2 | 4) | 0xf0000 | 0x04000000 | 0x20000000 | 0x80000000;
	a->pad_x = a->pad_y = 0;
	a->pad_w = a->pad_h = 0;
	a->samples = BUZZ_SAMPLES;
	a->sample_ms = BUZZ_MS;
	a->touches = (left ? 4 | 8 | 0x400 | 0x2000 : 1 | 2 | 0x800 | 0x4000) | 0x20 | 0x40 | 0x100 | 0x200 | 0x1000;
	return OK;
}
API int vrapi_GetCurrentInputState(void *ovr, uint32_t id, StateHead *out)
{
	if (!out || id < 1 || id > 2) return BAD_PARAMETER;
	if (out->type != REMOTE) return BAD_PARAMETER;
	State *s = (State *)out;
	int side = id - 1;
	enter();
	sync_input();
	if (!there(side)) { leave(); return NO_DEVICE; }
	memset((char *)s + sizeof s->head, 0, sizeof *s - sizeof s->head);
	s->head.time = vr.synced / 1e9;
	s->battery = 100;
	s->trigger = pulled(TRIGGER, side);
	s->grip = pulled(SQUEEZE, side);
	XrActionStateGetInfo info = ask(STICK, side);
	XrActionStateVector2f stick = { XR_TYPE_ACTION_STATE_VECTOR2F };
	if (XR_SUCCEEDED(xr.xrGetActionStateVector2f(vr.session, &info, &stick)) && stick.isActive) {
		s->stick_raw[0] = stick.currentState.x;
		s->stick_raw[1] = stick.currentState.y;
		if (hypotf(stick.currentState.x, stick.currentState.y) > .1f) memcpy(s->stick, s->stick_raw, sizeof s->stick);
	}
	bool lower = pressed(LOWER, side), upper = pressed(UPPER, side), click = pressed(CLICK, side);
	s->buttons = (lower ? side ? 1 : 0x100 : 0) | (upper ? side ? 2 : 0x200 : 0) | (click ? (side ? 4 : 0x400) | 0x80000000 : 0) |
		(s->trigger > .5f ? 0x20000000 : 0) | (s->grip > .5f ? 0x04000000 : 0) | (pressed(MENU, side) ? 0x100000 : 0) |
		(s->stick[1] > .5f ? 0x10000 : 0) | (s->stick[1] < -.5f ? 0x20000 : 0) | (s->stick[0] < -.5f ? 0x40000 : 0) | (s->stick[0] > .5f ? 0x80000 : 0);
	bool on_lower = lower || pressed(ON_LOWER, side), on_upper = upper || pressed(ON_UPPER, side), on_stick = click || pressed(ON_STICK, side) || s->stick[0] || s->stick[1];
	bool on_rest = pressed(ON_REST, side), on_trigger = s->trigger > 0 || pressed(ON_TRIGGER, side);
	s->touches = (on_lower ? side ? 1 : 4 : 0) | (on_upper ? side ? 2 : 8 : 0) | (on_stick ? 0x20 | (side ? 0x800 : 0x400) : 0) | (on_trigger ? 0x40 : 0x200) |
		(on_rest ? 0x1000 | (side ? 0x4000 : 0x2000) : 0) | (on_lower || on_upper || on_stick || on_rest ? 0 : 0x100);
	leave();
	return OK;
}
static XrQuaternionf about(int axis, float degrees)
{
	float half = degrees / 114.59156f, s = sinf(half);
	return (XrQuaternionf){ axis == 0 ? s : 0, axis == 1 ? s : 0, axis == 2 ? s : 0, cosf(half) };
}
static XrPosef wish(int side)
{
	static XrTime asked;
	static int set[6];
	XrTime t = now();
	if (!asked || t - asked > 300000000) {
		char text[92] = "";
		static const int usual[6] = { -12, 17, 8, 52, 29, 2 };
		int got[6] = { 0 };
		asked = t;
		if (__system_property_get("debug.q3oldvr.hands", text) < 1 || sscanf(text, "%d %d %d %d %d %d", got, got + 1, got + 2, got + 3, got + 4, got + 5) != 6) memcpy(got, usual, sizeof got);
		for (int k = 0; k < 6; k++) { int most = k < 3 ? 180 : 200; got[k] = got[k] > most ? most : got[k] < -most ? -most : got[k]; }
		if (memcmp(set, got, sizeof set)) say("hands: up %d, roll %d, turn %d degrees, forward %d, raise %d, inward %d mm", got[0], got[1], got[2], got[3], got[4], got[5]);
		memcpy(set, got, sizeof set);
	}
	int way = side ? 1 : -1;
	XrPosef turn = { about(1, way * set[2]), { 0, 0, 0 } }, lift = { about(0, set[0]), { 0, 0, 0 } }, roll = { about(2, way * set[1]), { 0, 0, 0 } };
	XrPosef out = after(after(turn, lift), roll);
	out.position = (XrVector3f){ -way * set[5] / 1000.f, set[4] / 1000.f, -set[3] / 1000.f };
	return out;
}
static void compare(int side, const Body *aim, const Body *grip)
{
	static int told[2];
	if (told[side]++) return;
	XrPosef p = after(back(new_pose(grip->pose)), new_pose(aim->pose));
	XrVector3f ray = turned(p.orientation, (XrVector3f){ 0, 0, -1 }), top = turned(p.orientation, (XrVector3f){ 0, 1, 0 });
	say("%s hand, aim seen from the grip: forward %.3f %.3f %.3f, up %.3f %.3f %.3f, at %.3f %.3f %.3f m", side ? "right" : "left", ray.x, ray.y, ray.z, top.x, top.y, top.z, p.position.x, p.position.y, p.position.z);
}
API int vrapi_GetInputTrackingState(void *ovr, uint32_t id, double seconds, Tracking *out)
{
	if (!out || id < 1 || id > 2) return BAD_PARAMETER;
	Body aim;
	enter();
	XrTime time = moment(seconds);
	memset(out, 0, sizeof *out);
	out->status = locate(vr.hand[id - 1][1], time, &out->head);
	uint32_t seen = locate(vr.hand[id - 1][0], time, &aim);
	if ((seen & out->status & 15) == 15) compare(id - 1, &aim, &out->head);
	if (seen & TURN_VALID) out->head.pose.turn = aim.pose.turn;
	if (out->status & TURN_VALID) out->head.pose = old_pose(after(new_pose(out->head.pose), wish(id - 1)));
	bool connected = there(id - 1);
	if (connected) out->status |= CONNECTED;
	leave();
	return connected ? OK : NO_DEVICE;
}
API void vrapi_RecenterInputPose(void *ovr, uint32_t id) { }
static int shake(uint32_t id, float strength, int milliseconds, const char *kind)
{
	static int told[2];
	if (id < 1 || id > 2) return BAD_PARAMETER;
	enter();
	if (strength > 0 && told[id - 1]++ < 3) say("vibration, %s, %s hand: %.2f for %d ms%s", kind, id == 2 ? "right" : "left", strength, milliseconds, vr.running ? "" : ", no session");
	if (vr.running) {
		XrHapticActionInfo info = { XR_TYPE_HAPTIC_ACTION_INFO, 0, vr.action[BUZZ], vr.side[id - 1] };
		XrHapticVibration buzz = { XR_TYPE_HAPTIC_VIBRATION, 0, milliseconds * 1000000LL, XR_FREQUENCY_UNSPECIFIED, strength > 1 ? 1 : strength };
		if (strength > 0) TRY(xrApplyHapticFeedback, vr.session, &info, (XrHapticBaseHeader *)&buzz);
		else TRY(xrStopHapticFeedback, vr.session, &info);
	}
	leave();
	return OK;
}
API int vrapi_SetHapticVibrationSimple(void *ovr, uint32_t id, float strength) { return shake(id, strength, 2000, "simple"); }
API int vrapi_SetHapticVibrationBuffer(void *ovr, uint32_t id, const Buzz *in)
{
	int most = 0;
	if (!in || (in->count && !in->strengths)) return BAD_PARAMETER;
	uint32_t count = in->count < BUZZ_SAMPLES ? in->count : BUZZ_SAMPLES;
	if (!count) return OK;
	for (uint32_t k = 0; k < count; k++) if (in->strengths[k] > most) most = in->strengths[k];
	int length = count * BUZZ_MS;
	return shake(id, most / 255.f, length < 30 ? 30 : length, "pattern");
}
API int vrapi_GetHandPose(void *ovr, uint32_t id, double seconds, void *out) { return NOT_DONE; }
API int vrapi_GetHandSkeleton(void *ovr, int hand, void *out) { return NOT_DONE; }
API int vrapi_GetHandMesh(void *ovr, int hand, void *out) { return NOT_DONE; }

API int vrapi_GetInstanceExtensionsVulkan(char *names, uint32_t *size) { if (size) *size = 0; return NOT_DONE; }
API int vrapi_GetDeviceExtensionsVulkan(char *names, uint32_t *size) { if (size) *size = 0; return NOT_DONE; }
API int vrapi_CreateSystemVulkan(void *info) { return NOT_DONE; }
API void vrapi_DestroySystemVulkan(void) { }
API void *vrapi_GetTextureSwapChainBufferVulkan(Chain *c, int index) { return 0; }
API int vrapi_GetTextureSwapChainBufferFoveationVulkan(Chain *c, int index, void *image, uint32_t *width, uint32_t *height) { return NOT_DONE; }
