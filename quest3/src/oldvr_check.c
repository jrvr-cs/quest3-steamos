#include <stdarg.h>
#include <stdio.h>
#define dlopen fake_open
#define dlsym fake_symbol
#define dlerror fake_error
#include "oldvr.c"

#define CHECK(what) do { if (!(what)) { printf("wrong in line %d: %s\n", __LINE__, #what); exit(1); } } while (0)
#define NEAR(a, b) CHECK(fabs((double)(a) - (double)(b)) < 1e-4)

static struct {
	int session, waited, begun, ended, chains, chains_gone, held, copies, layers, buzzes;
	GLuint from[16];
	int layer[16];
	XrTime time, length;
	float strength;
	XrCompositionLayerProjection last;
	XrCompositionLayerProjectionView views[2];
	XrSessionState next[8];
	int put, taken;
} fake;
static uintptr_t handle = 100;
static GLuint picture = 10;
static const XrFovf fields[2] = { { -.9f, .7f, .8f, -.95f }, { -.7f, .9f, .8f, -.95f } };
static const XrPosef head = { { 0, .70710678f, 0, .70710678f }, { 1, 2, 3 } };

int __android_log_print(int level, const char *tag, const char *format, ...)
{
	va_list list;
	va_start(list, format);
	printf("%s: ", tag);
	vprintf(format, list);
	puts("");
	va_end(list);
	return 0;
}

static const char *property = "0 0 0 0 0 0";
int __system_property_get(const char *name, char *out) { strcpy(out, property); return strlen(property); }

#define MAKE(type) *out = (type)handle++; return XR_SUCCESS
static XrResult f_init(const XrLoaderInitInfoBaseHeaderKHR *info) { return XR_SUCCESS; }
static XrResult f_list(const char *layer, uint32_t room, uint32_t *count, XrExtensionProperties *out)
{
	*count = 1;
	if (room) strcpy(out->extensionName, XR_EXT_LOCAL_FLOOR_EXTENSION_NAME);
	return XR_SUCCESS;
}
static XrResult f_create(const XrInstanceCreateInfo *info, XrInstance *out) { CHECK(info->enabledExtensionCount == 3); MAKE(XrInstance); }
static XrResult f_about(XrInstance i, XrInstanceProperties *out) { strcpy(out->runtimeName, "fake"); return XR_SUCCESS; }
static XrResult f_system(XrInstance i, const XrSystemGetInfo *info, XrSystemId *out) { *out = 7; return XR_SUCCESS; }
static XrResult f_sizes(XrInstance i, XrSystemId s, XrViewConfigurationType t, uint32_t room, uint32_t *count, XrViewConfigurationView *out)
{
	out[0].recommendedImageRectWidth = out[1].recommendedImageRectWidth = 1500;
	out[0].recommendedImageRectHeight = out[1].recommendedImageRectHeight = 1600;
	*count = 2;
	return XR_SUCCESS;
}
static XrResult f_needs(XrInstance i, XrSystemId s, XrGraphicsRequirementsOpenGLESKHR *out) { return XR_SUCCESS; }
static void state(XrSessionState s) { fake.next[fake.put++ % 8] = s; }
static XrResult f_session(XrInstance i, const XrSessionCreateInfo *info, XrSession *out)
{
	const XrGraphicsBindingOpenGLESAndroidKHR *graphics = info->next;
	CHECK(graphics->context == (EGLContext)0x33 && graphics->display == (EGLDisplay)0x22);
	fake.session++;
	state(XR_SESSION_STATE_IDLE);
	state(XR_SESSION_STATE_READY);
	MAKE(XrSession);
}
static XrResult f_end_session(XrSession s) { fake.session--; return XR_SUCCESS; }
static XrResult f_begin_session(XrSession s, const XrSessionBeginInfo *info)
{
	state(XR_SESSION_STATE_SYNCHRONIZED);
	state(XR_SESSION_STATE_VISIBLE);
	state(XR_SESSION_STATE_FOCUSED);
	return XR_SUCCESS;
}
static XrResult f_poll(XrInstance i, XrEventDataBuffer *out)
{
	if (fake.put == fake.taken) return XR_EVENT_UNAVAILABLE;
	XrEventDataSessionStateChanged *e = (XrEventDataSessionStateChanged *)out;
	e->type = XR_TYPE_EVENT_DATA_SESSION_STATE_CHANGED;
	e->state = fake.next[fake.taken++ % 8];
	return XR_SUCCESS;
}
static XrResult f_space(XrSession s, const XrReferenceSpaceCreateInfo *info, XrSpace *out) { MAKE(XrSpace); }
static XrResult f_hand(XrSession s, const XrActionSpaceCreateInfo *info, XrSpace *out) { MAKE(XrSpace); }
static XrResult f_locate(XrSpace space, XrSpace base, XrTime time, XrSpaceLocation *out)
{
	CHECK(time > 0);
	out->locationFlags = 15;
	out->pose = head;
	return XR_SUCCESS;
}
static XrResult f_views(XrSession s, const XrViewLocateInfo *info, XrViewState *state, uint32_t room, uint32_t *count, XrView *out)
{
	for (int eye = 0; eye < 2; eye++) {
		out[eye].pose = nowhere;
		out[eye].pose.position.x = eye ? .03f : -.03f;
		out[eye].fov = fields[eye];
	}
	*count = 2;
	return XR_SUCCESS;
}
static XrResult f_bounds(XrSession s, XrReferenceSpaceType type, XrExtent2Df *out) { *out = (XrExtent2Df){ 2, 4 }; return XR_SUCCESS; }
static XrResult f_chain(XrSession s, const XrSwapchainCreateInfo *info, XrSwapchain *out)
{
	CHECK(info->format == GL_SRGB8_ALPHA8 && info->width == 64 && info->height == 32 && info->arraySize == 1);
	fake.chains++;
	MAKE(XrSwapchain);
}
static XrResult f_chain_gone(XrSwapchain c) { fake.chains_gone++; return XR_SUCCESS; }
static XrResult f_images(XrSwapchain c, uint32_t room, uint32_t *count, XrSwapchainImageBaseHeader *out)
{
	XrSwapchainImageOpenGLESKHR *images = (XrSwapchainImageOpenGLESKHR *)out;
	CHECK(room >= 3);
	for (int k = 0; k < 3; k++) images[k].image = 1000 + k;
	*count = 3;
	return XR_SUCCESS;
}
static XrResult f_acquire(XrSwapchain c, const XrSwapchainImageAcquireInfo *info, uint32_t *out) { CHECK(fake.held == 0); fake.held = 1; *out = fake.ended % 3; return XR_SUCCESS; }
static XrResult f_ready(XrSwapchain c, const XrSwapchainImageWaitInfo *info) { CHECK(fake.held == 1); fake.held = 2; return XR_SUCCESS; }
static XrResult f_release(XrSwapchain c, const XrSwapchainImageReleaseInfo *info) { CHECK(fake.held == 2); fake.held = 0; return XR_SUCCESS; }
static XrResult f_wait(XrSession s, const XrFrameWaitInfo *info, XrFrameState *out)
{
	CHECK(fake.waited == fake.begun);
	fake.waited++;
	fake.time = fake.time + 13888889 > now() + 20000000 ? fake.time + 13888889 : now() + 20000000;
	out->predictedDisplayTime = fake.time;
	out->predictedDisplayPeriod = 13888889;
	out->shouldRender = XR_TRUE;
	return XR_SUCCESS;
}
static XrResult f_begin(XrSession s, const XrFrameBeginInfo *info) { CHECK(++fake.begun == fake.waited && fake.begun == fake.ended + 1); return XR_SUCCESS; }
static XrResult f_end(XrSession s, const XrFrameEndInfo *info)
{
	CHECK(++fake.ended == fake.begun && info->displayTime == fake.time && !fake.held);
	fake.layers = info->layerCount;
	if (info->layerCount) {
		fake.last = *(const XrCompositionLayerProjection *)info->layers[0];
		memcpy(fake.views, fake.last.views, sizeof fake.views);
	}
	return XR_SUCCESS;
}
static XrResult f_path(XrInstance i, const char *text, XrPath *out) { *out = strstr(text, "/left") ? 1 : strstr(text, "/right") ? 2 : 3; return XR_SUCCESS; }
static XrResult f_set(XrInstance i, const XrActionSetCreateInfo *info, XrActionSet *out) { MAKE(XrActionSet); }
static XrResult f_action(XrActionSet s, const XrActionCreateInfo *info, XrAction *out) { MAKE(XrAction); }
static XrResult f_suggest(XrInstance i, const XrInteractionProfileSuggestedBinding *info) { CHECK(info->countSuggestedBindings == 2 * ACTIONS - 1); return XR_SUCCESS; }
static XrResult f_button(XrSession s, const XrActionStateGetInfo *info, XrActionStateBoolean *out)
{
	out->isActive = XR_TRUE;
	out->currentState = info->action == vr.action[LOWER] || (info->action == vr.action[MENU] && info->subactionPath == 1);
	return XR_SUCCESS;
}
static XrResult f_pull(XrSession s, const XrActionStateGetInfo *info, XrActionStateFloat *out)
{
	out->isActive = XR_TRUE;
	out->currentState = info->action == vr.action[TRIGGER] ? .75f : .25f;
	return XR_SUCCESS;
}
static XrResult f_stick(XrSession s, const XrActionStateGetInfo *info, XrActionStateVector2f *out) { out->isActive = XR_TRUE; out->currentState = (XrVector2f){ -.9f, .05f }; return XR_SUCCESS; }
static XrResult f_pose(XrSession s, const XrActionStateGetInfo *info, XrActionStatePose *out) { out->isActive = XR_TRUE; return XR_SUCCESS; }
static XrResult f_buzz(XrSession s, const XrHapticActionInfo *info, const XrHapticBaseHeader *buzz) { const XrHapticVibration *b = (const XrHapticVibration *)buzz; fake.buzzes++; fake.strength = b->amplitude; fake.length = b->duration; return XR_SUCCESS; }
static XrResult f_calm(XrSession s, const XrHapticActionInfo *info) { fake.buzzes--; return XR_SUCCESS; }
static XrResult f_gone(XrInstance i) { return XR_SUCCESS; }
static XrResult f_stop(XrSession s) { return XR_SUCCESS; }
static XrResult f_space_gone(XrSpace s) { return XR_SUCCESS; }
static XrResult f_attach(XrSession s, const XrSessionActionSetsAttachInfo *info) { return XR_SUCCESS; }
static XrResult f_sync(XrSession s, const XrActionsSyncInfo *info) { return XR_SUCCESS; }

static XrResult f_find(XrInstance i, const char *name, PFN_xrVoidFunction *out)
{
#define IS(what, function) if (!strcmp(name, #what)) { PFN_##what typed = function; *out = (PFN_xrVoidFunction)typed; return XR_SUCCESS; }
	IS(xrInitializeLoaderKHR, f_init) IS(xrCreateInstance, f_create) IS(xrEnumerateInstanceExtensionProperties, f_list)
	IS(xrDestroyInstance, f_gone) IS(xrGetInstanceProperties, f_about) IS(xrGetSystem, f_system) IS(xrEnumerateViewConfigurationViews, f_sizes)
	IS(xrGetOpenGLESGraphicsRequirementsKHR, f_needs) IS(xrCreateSession, f_session) IS(xrDestroySession, f_end_session)
	IS(xrBeginSession, f_begin_session) IS(xrEndSession, f_stop) IS(xrPollEvent, f_poll) IS(xrCreateReferenceSpace, f_space)
	IS(xrDestroySpace, f_space_gone) IS(xrLocateSpace, f_locate) IS(xrLocateViews, f_views) IS(xrGetReferenceSpaceBoundsRect, f_bounds)
	IS(xrCreateSwapchain, f_chain) IS(xrDestroySwapchain, f_chain_gone) IS(xrEnumerateSwapchainImages, f_images)
	IS(xrAcquireSwapchainImage, f_acquire) IS(xrWaitSwapchainImage, f_ready) IS(xrReleaseSwapchainImage, f_release)
	IS(xrWaitFrame, f_wait) IS(xrBeginFrame, f_begin) IS(xrEndFrame, f_end) IS(xrStringToPath, f_path) IS(xrCreateActionSet, f_set)
	IS(xrCreateAction, f_action) IS(xrSuggestInteractionProfileBindings, f_suggest) IS(xrAttachSessionActionSets, f_attach)
	IS(xrSyncActions, f_sync) IS(xrCreateActionSpace, f_hand) IS(xrGetActionStateBoolean, f_button) IS(xrGetActionStateFloat, f_pull)
	IS(xrGetActionStateVector2f, f_stick) IS(xrGetActionStatePose, f_pose) IS(xrApplyHapticFeedback, f_buzz) IS(xrStopHapticFeedback, f_calm)
	return XR_ERROR_FUNCTION_UNSUPPORTED;
}
void *fake_open(const char *name, int flags) { return &fake; }
void *fake_symbol(void *library, const char *name) { return (void *)f_find; }
char *fake_error(void) { return "none"; }

EGLDisplay eglGetCurrentDisplay(void) { return (EGLDisplay)0x22; }
EGLContext eglGetCurrentContext(void) { return (EGLContext)0x33; }
EGLDisplay eglGetDisplay(EGLNativeDisplayType d) { return (EGLDisplay)0x22; }
EGLBoolean eglQueryContext(EGLDisplay d, EGLContext c, EGLint what, EGLint *out) { *out = 5; return EGL_TRUE; }
EGLBoolean eglChooseConfig(EGLDisplay d, const EGLint *wanted, EGLConfig *out, EGLint room, EGLint *count) { *count = 1; *out = (EGLConfig)0x44; return EGL_TRUE; }
EGLContext eglCreateContext(EGLDisplay d, EGLConfig c, EGLContext share, const EGLint *list) { return 0; }
EGLSurface eglCreatePbufferSurface(EGLDisplay d, EGLConfig c, const EGLint *list) { return 0; }
EGLBoolean eglMakeCurrent(EGLDisplay d, EGLSurface a, EGLSurface b, EGLContext c) { return EGL_TRUE; }
EGLBoolean eglDestroySurface(EGLDisplay d, EGLSurface s) { return EGL_TRUE; }
EGLBoolean eglDestroyContext(EGLDisplay d, EGLContext c) { return EGL_TRUE; }
EGLint eglGetError(void) { return EGL_SUCCESS; }
GLenum glGetError(void) { return GL_NO_ERROR; }
void glGetIntegerv(GLenum what, GLint *out) { *out = 0; }
void glGenTextures(GLsizei count, GLuint *out) { while (count--) *out++ = picture++; }
void glDeleteTextures(GLsizei count, const GLuint *list) { }
void glBindTexture(GLenum target, GLuint texture) { }
void glTexStorage2D(GLenum target, GLsizei levels, GLenum format, GLsizei width, GLsizei height) { }
void glTexStorage3D(GLenum target, GLsizei levels, GLenum format, GLsizei width, GLsizei height, GLsizei depth) { CHECK(depth == 2); }
void glTexParameteri(GLenum target, GLenum what, GLint value) { }
void glFlush(void) { }
void glCopyImageSubData(GLuint from, GLenum from_target, GLint a, GLint b, GLint c, GLint layer, GLuint to, GLenum to_target, GLint d, GLint e, GLint f, GLint g, GLsizei w, GLsizei h, GLsizei depth)
{
	CHECK(fake.held == 2 && to >= 1000 && w == 64 && h == 32 && depth == 1);
	fake.from[fake.copies % 16] = from;
	fake.layer[fake.copies++ % 16] = layer;
}

static Mat tangents(XrFovf f)
{
	Mat p = projection(f), out = { { { 0 } } };
	out.m[0][0] = .5f * p.m[0][0]; out.m[0][2] = .5f * p.m[0][2] - .5f;
	out.m[1][1] = .5f * p.m[1][1]; out.m[1][2] = .5f * p.m[1][2] - .5f;
	out.m[2][2] = -1;
	return out;
}

int main(void)
{
	InitParms init = { 1, 1, 1, 40, 0, 0x40100 };
	CHECK(vrapi_Initialize(&init) == -1);
	init.graphics = 0x10300;
	CHECK(vrapi_Initialize(&init) == 0 && vrapi_Initialize(&init) == 0);
	CHECK(vrapi_GetSystemPropertyInt(0, 5) == 1500 && vrapi_GetSystemPropertyInt(0, 6) == 1600);
	ModeParms mode = { 2 };
	void *ovr = vrapi_EnterVrMode(&mode);
	CHECK(ovr && vr.running && fake.session == 1);
	int event[1001] = { 9 };
	CHECK(vrapi_PollEvent(event) == 0 && event[0] == VISIBLE);
	CHECK(vrapi_PollEvent(event) == 0 && event[0] == FOCUSED);
	CHECK(vrapi_PollEvent(event) == NO_EVENT && event[0] == NONE);

	ChainInfo info = { GL_RGBA8, 64, 32, 1, 1, 2, 3, 0, 1 };
	Chain *chain = vrapi_CreateTextureSwapChain4(&info);
	CHECK(vrapi_GetTextureSwapChainLength(chain) == 3 && vrapi_GetTextureSwapChainHandle(chain, 3) == 0);
	double before = 0;
	static const int order[] = { 0, 2, 1, 1, 0 };
	for (int k = 0; k < 5; k++) {
		if (k >= 3) CHECK(vrapi_WaitFrame(ovr, k) == 0 && vrapi_BeginFrame(ovr, k) == 0);
		double time = vrapi_GetPredictedDisplayTime(ovr, k);
		CHECK(time > before);
		before = time;
		Tracking2 tracking = vrapi_GetPredictedTracking2(ovr, time);
		CHECK((tracking.status & 15) == 15);
		NEAR(tracking.head.pose.at.y, 2);
		NEAR(tracking.eye[0].projection.m[0][0], k ? 2 / (tanf(.7f) + tanf(.9f)) : tracking.eye[0].projection.m[0][0]);
		Mat view = tracking.eye[1].view;
		float x = 1, y = 2, z = 3 - (k ? .03f : .032f);
		for (int row = 0; row < 3; row++) NEAR(view.m[row][0] * x + view.m[row][1] * y + view.m[row][2] * z + view.m[row][3], 0);
		Projection layer = { { 1, 0, { 1, 1, 1, 1 }, 1, 0 }, tracking.head };
		for (int eye = 0; eye < 2; eye++) layer.eye[eye] = (EyePicture){ chain, order[k], tangents(fields[eye]), { 0, 0, 1, 1 } };
		Layer other = { 6 };
		const Layer *layers[] = { &layer.head, &other };
		Submit submit = { 0, 1, k, time, { 0 }, 2, layers };
		CHECK(vrapi_SubmitFrame2(ovr, &submit) == 0);
		CHECK(fake.ended == k + 1 && fake.layers == 1 && fake.copies == 2 * k + 2);
		for (int eye = 0; eye < 2; eye++) {
			CHECK(fake.from[(2 * k + eye) % 16] == vrapi_GetTextureSwapChainHandle(chain, order[k]) && fake.layer[(2 * k + eye) % 16] == eye);
			NEAR(fake.views[eye].fov.angleLeft, fields[eye].angleLeft);
			NEAR(fake.views[eye].fov.angleRight, fields[eye].angleRight);
			NEAR(fake.views[eye].fov.angleUp, fields[eye].angleUp);
			NEAR(fake.views[eye].fov.angleDown, fields[eye].angleDown);
			NEAR(fake.views[eye].pose.position.x, 1);
			NEAR(fake.views[eye].pose.position.z, eye ? 2.97 : 3.03);
			CHECK(fake.views[eye].subImage.imageRect.extent.width == 64 && fake.views[eye].subImage.imageRect.extent.height == 32);
		}
	}
	CHECK(fake.chains == 2);
	Submit none = { 0 };
	CHECK(vrapi_SubmitFrame2(ovr, &none) == 0 && fake.layers == 0);

	Device device;
	CHECK(vrapi_EnumerateInputDevices(ovr, 0, &device) == 0 && device.type == REMOTE && device.id == 1);
	CHECK(vrapi_EnumerateInputDevices(ovr, 1, &device) == 0 && device.id == 2);
	Abilities abilities = { device };
	CHECK(vrapi_GetInputDeviceCapabilities(ovr, &abilities.head) == 0 && (abilities.can & 12) == 8);
	CHECK(vrapi_EnumerateInputDevices(ovr, 2, &device) == NO_DEVICE);
	State left = { { REMOTE } }, right = { { REMOTE } };
	CHECK(vrapi_GetCurrentInputState(ovr, 1, &left.head) == 0 && vrapi_GetCurrentInputState(ovr, 2, &right.head) == 0);
	CHECK(left.buttons == (0x100 | 0x100000 | 0x20000000 | 0x40000) && right.buttons == (1 | 0x20000000 | 0x40000));
	NEAR(left.trigger, .75);
	NEAR(right.grip, .25);
	NEAR(left.stick[0], -.9);
	Tracking hand;
	CHECK(vrapi_GetInputTrackingState(ovr, 2, 0, &hand) == 0 && (hand.status & 15) == 15);
	NEAR(hand.head.pose.at.z, 3);
	struct { const char *text; float x, y, z, side; } wishes[] = { { "90 0 0 0 0 0", 0, 1, 0, 0 }, { "0 0 90 0 0 0", 0, 0, 1, 1 }, { "0 90 0 0 0 0", -1, 0, 0, 0 }, { "0 0 0 100 0 0", -1, 0, 0, 0 } };
	for (int k = 0; k < 4; k++)
		for (int id = 1; id < 3; id++) {
			property = wishes[k].text;
			rest(310);
			CHECK(vrapi_GetInputTrackingState(ovr, id, 0, &hand) == 0);
			XrPosef p = new_pose(hand.head.pose);
			XrVector3f ray = turned(p.orientation, (XrVector3f){ 0, 0, -1 }), top = turned(p.orientation, (XrVector3f){ 0, 1, 0 });
			NEAR(ray.x, wishes[k].x);
			NEAR(ray.y, wishes[k].y);
			NEAR(ray.z, wishes[k].side ? (id == 2 ? 1 : -1) : wishes[k].z);
			if (k == 1) NEAR(top.y, 1);
			if (k == 2) NEAR(top.z, id == 2 ? 1 : -1);
			NEAR(p.position.x, k == 3 ? .9 : 1);
		}
	property = "nonsense";
	rest(310);
	XrPosef usual = wish(1), other = wish(0);
	NEAR(usual.position.z, -.052);
	NEAR(usual.position.x, -other.position.x);
	NEAR(turned(usual.orientation, (XrVector3f){ 0, 0, -1 }).y, sin(-12 / 57.29578));
	property = "0 0 0 0 0 0";
	rest(310);
	CHECK(vrapi_SetHapticVibrationSimple(ovr, 1, .5f) == 0 && fake.buzzes == 1 && vrapi_SetHapticVibrationSimple(ovr, 1, 0) == 0 && fake.buzzes == 0);
	static const uint8_t strengths[40] = { 0, 51, 102, 0, [30] = 255 };
	Buzz buzz = { 0, 40, true, strengths };
	CHECK((abilities.can & 0x600) == 0x600 && abilities.samples == 25 && abilities.sample_ms == 2);
	CHECK(vrapi_SetHapticVibrationBuffer(ovr, 2, &buzz) == 0 && fake.buzzes == 1 && fake.length == 50000000);
	NEAR(fake.strength, .4);
	buzz.count = 3;
	CHECK(vrapi_SetHapticVibrationBuffer(ovr, 2, &buzz) == 0 && fake.buzzes == 2 && fake.length == 30000000);
	buzz.count = 1;
	CHECK(vrapi_SetHapticVibrationBuffer(ovr, 2, &buzz) == 0 && fake.buzzes == 1);
	buzz.count = 0;
	CHECK(vrapi_SetHapticVibrationBuffer(ovr, 2, &buzz) == 0 && fake.buzzes == 1 && vrapi_SetHapticVibrationBuffer(ovr, 3, 0) == BAD_PARAMETER);
	uint32_t count = 0;
	Vec3 corner[4];
	CHECK(vrapi_GetBoundaryGeometry(ovr, 4, &count, corner) == 0 && count == 4);
	NEAR(corner[2].x, 1);
	NEAR(corner[2].z, 2);

	vrapi_LeaveVrMode(ovr);
	CHECK(fake.session == 0 && fake.chains_gone == 2 && !vr.running);
	CHECK(vrapi_SubmitFrame2(ovr, &none) == 0);
	ovr = vrapi_EnterVrMode(&mode);
	CHECK(ovr && vr.running);
	vrapi_DestroyTextureSwapChain(chain);
	vrapi_LeaveVrMode(ovr);
	vrapi_Shutdown();
	puts("the translator works");
	return 0;
}
