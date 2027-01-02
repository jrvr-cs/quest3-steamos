#!/usr/bin/env python3
"""PC check of q2hmd's Quest 3 camera component (IVRCameraComponent_003 -> SteamVR's own room view / passthrough):
  python tools/test_q3_camera.py [driver_q2hmd.cpp]

Compiles driver_q2hmd.cpp for this computer with mocked shared memory, files, properties, block queues and the
camera host, feeds it a frame in q3camlive3's /dev/shm/q3cam/live/frame.bin layout and checks:
- the HMD gets the camera properties (HasCamera, HasCameraComponent, 2 cameras, vertical stereo NV12, camera-to-head
  transforms, FTheta distortion, white balance) and the two room-view mesh block queues are created;
- GetCameraFrameBufferingRequirements asks for 4 buffers of 960x1440 NV12; SetCameraFrameBuffering refuses too few;
- a feed frame becomes one stacked NV12 frame (cam 4 left on top, cam 5 right below, Y and UV), with the frame
  header (format, size, sequence, buffer index, timestamps, pose, image pointer) and the host's sink callback;
- GetCameraDistortion matches the headset's Fisheye62 calibration (camera_calibration.json, scaled to 960x720);
- GetCameraIntrinsics / GetCameraProjection / GetCameraFrameBounds / GetCameraFrameDimensions agree;
- without a feed no frame is offered; Q2VR_CAM=0 disables the component.
"""
import os, re, shutil, subprocess, sys, tempfile
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DRV = sys.argv[1] if len(sys.argv) > 1 else 'image/src/hmd/driver_q2hmd.cpp'
clang = shutil.which('clang++') or shutil.which('g++') or sys.exit('needs clang++ or g++')

MOCK = r'''
#include <stddef.h>
#include <stdint.h>
extern "C" int strcmp(const char *, const char *);
extern "C" int printf(const char *, ...);
extern "C" int snprintf(char *, size_t, const char *, ...);
extern "C" int vsnprintf(char *, size_t, const char *, __builtin_va_list);
extern "C" char *getenv(const char *);
extern "C" void *malloc(size_t);
extern "C" void free(void *);
static unsigned char pose_shm[4096];
static unsigned char feed_buf[64 + 2 * (64 + 2 * (960 * 720 + 960 * 360))];
static int feed_present = 1, feed_opens, feed_mmaps, nanosleeps;
static int cam_stop_after_sink = 0;
static long long vt = 1000000000000LL;
static const long long RT = 1798545600LL;
extern "C" {
int t_open(const char *p, int flags, ...) {
	if (!strcmp(p, "/dev/shm/q2pose")) return 5;
	if (!strcmp(p, "/dev/shm/q3cam/live/frame.bin")) { feed_opens++; return feed_present ? 6 : -1; }
	return -1;
}
int t_close(int) { return 0; }
long t_read(int, void *, unsigned long) { return -1; }
void *t_mmap(void *, size_t, int, int, int fd, long) {
	if (fd == 5) return pose_shm;
	if (fd == 6) { feed_mmaps++; return feed_buf; }
	return (void *)-1;
}
int t_ftruncate(int, long) { return 0; }
int t_nanosleep(const q2ts *t, q2ts *) { nanosleeps++; vt += t->tv_sec * 1000000000LL + t->tv_nsec; return 0; }
int t_clock(int which, q2ts *t) {
	if (which == 0) { t->tv_sec = RT; t->tv_nsec = 0; }
	else { t->tv_sec = vt / 1000000000LL; t->tv_nsec = vt % 1000000000LL; }
	return 0;
}
int t_pthread(q2thread *, const void *, void *(*)(void *), void *) { return 0; }
int t_sched(int, int, const q2sched *) { return 0; }
}
static const char *env_cam = 0;
extern "C" char *t_getenv(const char *n) { if (!strcmp(n, "Q2VR_CAM")) return (char *)env_cam; return 0; }
struct Props : IVRProperties {
	int writes; struct { ETrackedDeviceProperty prop; uint32_t size; PropertyTypeTag_t tag; unsigned char data[256]; } last[64]; int n;
	ETrackedPropertyError ReadPropertyBatch(PropertyContainerHandle_t, PropertyRead_t *, uint32_t) override { return TrackedProp_Success; }
	ETrackedPropertyError WritePropertyBatch(PropertyContainerHandle_t, PropertyWrite_t *b, uint32_t c) override {
		for (uint32_t i = 0; i < c; i++) {
			writes++;
			if (b[i].writeType == PropertyWrite_Set && n < 64) {
				last[n].prop = b[i].prop; last[n].size = b[i].unBufferSize; last[n].tag = b[i].unTag;
				memset(last[n].data, 0, sizeof last[n].data);
				if (b[i].pvBuffer && b[i].unBufferSize <= sizeof last[n].data) memcpy(last[n].data, b[i].pvBuffer, b[i].unBufferSize);
				n++;
			}
		}
		return TrackedProp_Success;
	}
	const char *GetPropErrorNameFromEnum(ETrackedPropertyError) override { return ""; }
	PropertyContainerHandle_t TrackedDeviceToPropertyContainer(TrackedDeviceIndex_t) override { return 1; }
};
static Props props;
struct LogSink : IVRDriverLog { void Log(const char *s) override { printf("LOG|%s", s); } };
static LogSink logsink;
struct Queue : IVRBlockQueue005 {
	int creates; char paths[4][64]; uint32_t sizes[4], hdrs[4], counts[4], flags[4];
	int Create(PropertyContainerHandle_t *q, const char *p, uint32_t d, uint32_t h, uint32_t c, uint32_t f) override {
		if (creates < 4) { snprintf(paths[creates], 64, "%s", p); sizes[creates] = d; hdrs[creates] = h; counts[creates] = c; flags[creates] = f; }
		creates++; *q = 0x100 + creates; return 0;
	}
	int Connect(PropertyContainerHandle_t *, const char *) override { return 0; }
	int Destroy(PropertyContainerHandle_t) override { return 0; }
};
static Queue queues;
struct Ctx : IVRDriverContext {
	void *GetGenericInterface(const char *name, EVRInitError *e) override {
		if (!strcmp(name, "IVRBlockQueue_005")) { if (e) *e = VRInitError_None; return &queues; }
		if (e) *e = VRInitError_None; return 0;
	}
	DriverHandle_t GetDriverHandle() override { return 0; }
};
static Ctx ctx;
struct Sink : ICameraVideoSinkCallback {
	int calls; Q3Camera *cam;
	void OnCameraVideoSinkCallback() override { calls++; if (cam_stop_after_sink && cam) cam->streaming = 0; }
};
static Sink sink;
static void put_pose() {
	volatile uint32_t *s = (volatile uint32_t *)pose_shm;
	*s = 2;
	double *d = (double *)(pose_shm + 8);
	d[0] = 1; d[1] = d[2] = d[3] = 0; d[4] = vt * 1e-9; d[5] = d[6] = d[7] = 0;
	double *mp = (double *)(pose_shm + 72); mp[0] = 0.1; mp[1] = 1.6; mp[2] = -0.2;
	double *mv = (double *)(pose_shm + 112); mv[0] = mv[1] = mv[2] = 0;
	*(uint32_t *)(pose_shm + 96) = 0x4154454d; *(uint32_t *)(pose_shm + 100) = 1;
	*(double *)(pose_shm + 104) = vt * 1e-9;
	*(uint32_t *)(pose_shm + 256) = 0; *(uint32_t *)(pose_shm + 384) = 0;
}
static void put_feed(uint64_t frame_no, uint64_t ts_ns) {
	Q3FeedHdr *fh = (Q3FeedHdr *)feed_buf;
	fh->magic = 0x51434d33u; fh->version = 1; fh->w = 960; fh->h = 720; fh->slot_size = Q3CAM_SLOT_SIZE; fh->nslots = 2;
	for (int s = 0; s < 2; s++) {
		Q3SlotHdr *sh = (Q3SlotHdr *)(feed_buf + 64 + s * Q3CAM_SLOT_SIZE);
		sh->seq = 2; sh->w = 960; sh->h = 720; sh->frame_no = 0; sh->ts_ns = 0; sh->ysize = 960 * 720; sh->uvsize = 960 * 360;
	}
	Q3SlotHdr *sh = (Q3SlotHdr *)(feed_buf + 64 + 1 * Q3CAM_SLOT_SIZE);
	uint8_t *d = (uint8_t *)sh + 64;
	for (int i = 0; i < 960 * 720; i++) d[i] = (uint8_t)(0x10 + (i & 0x0f));                       // cam 4 Y
	for (int i = 0; i < 960 * 360; i++) d[960 * 720 + i] = (uint8_t)(0x40 + (i & 0x0f));          // cam 4 UV
	uint8_t *c5 = d + (960 * 720 + 960 * 360);
	for (int i = 0; i < 960 * 720; i++) c5[i] = (uint8_t)(0x80 + (i & 0x0f));                     // cam 5 Y
	for (int i = 0; i < 960 * 360; i++) c5[960 * 720 + i] = (uint8_t)(0xc0 + (i & 0x0f));         // cam 5 UV
	sh->frame_no = frame_no; sh->ts_ns = ts_ns; sh->seq = 4;
}
'''
MAIN = r'''
int main() {
	g_log = &logsink; g_props = &props; g_ctx = &ctx;
	put_pose();
	Q2Hmd hm; hm.id = 0; hm.cont = 1;
	Q3 = true;
	Q3Camera *cam = (Q3Camera *)q3cam_get(&hm);
	printf("CAM %d\n", cam != 0);
	if (!cam) return 1;
	cam->SetProperties(1);
	cam->CreateMeshQueues();
	printf("QUEUES %d %s %u %u %u %u %s\n", queues.creates, queues.paths[0], queues.sizes[0], queues.hdrs[0], queues.counts[0], queues.flags[0], queues.creates > 1 ? queues.paths[1] : "");
	int q = 0; uint32_t sz = 0;
	bool ok = cam->GetCameraFrameBufferingRequirements(&q, &sz);
	printf("REQ %d %d %u\n", (int)ok, q, sz);
	uint32_t w = 0, h = 0;
	bool dimok = cam->GetCameraFrameDimensions(CVS_FORMAT_NV12, &w, &h);
	printf("DIM nv12 %d %u %u rgb %d\n", (int)dimok, w, h, (int)cam->GetCameraFrameDimensions(CVS_FORMAT_RGB24, &w, &h));
	printf("FMT %d %d\n", (int)cam->GetCameraVideoStreamFormat(), (int)cam->SetCameraVideoStreamFormat(CVS_FORMAT_NV12));
	static uint8_t bufs[4][Q3CAM_FSIZE]; void *bp[4] = { bufs[0], bufs[1], bufs[2], bufs[3] };
	printf("BUF short %d ok %d\n", (int)cam->SetCameraFrameBuffering(1, bp, Q3CAM_FSIZE), (int)cam->SetCameraFrameBuffering(4, bp, Q3CAM_FSIZE));
	cam->SetCameraVideoSinkCallback(&sink); sink.cam = cam;
	// no frame yet
	printf("NOFRAME %d\n", cam->GetVideoStreamFrame() == 0);
	{ DriverPose_t pp = hm.GetPose(); printf("POSE %.2f %.2f %.2f meta %d\n", pp.vecPosition[0], pp.vecPosition[1], pp.vecPosition[2], (int)g_meta_ok); }
	put_feed(7, (uint64_t)(vt - 5000000LL));
	printf("START %d\n", (int)cam->StartVideoStream());
	cam_stop_after_sink = 1;
	cam->streaming = 1;
	cam->Run();
	const CameraVideoStreamFrame_t *f = cam->GetVideoStreamFrame();
	printf("FRAME %d fmt %d %ux%u size %u seq %u buf %u/%u img %d sink %d\n", f != 0, f ? (int)f->m_nStreamFormat : -1, f ? f->m_nWidth : 0, f ? f->m_nHeight : 0,
	       f ? f->m_nImageDataSize : 0, f ? f->m_nFrameSequence : 0, f ? f->m_nBufferIndex : 0, f ? f->m_nBufferCount : 0,
	       f && f->m_pImageData == (uint64_t)(uintptr_t)bufs[0], sink.calls);
	if (f) {
		const uint8_t *d = bufs[0];
		int ytop = 1, ybot = 1, uvtop = 1, uvbot = 1;
		for (int i = 0; i < 960 * 720; i++) { if (d[i] != (uint8_t)(0x10 + (i & 0x0f))) ytop = 0; if (d[960 * 720 + i] != (uint8_t)(0x80 + (i & 0x0f))) ybot = 0; }
		for (int i = 0; i < 960 * 360; i++) { if (d[960 * 1440 + i] != (uint8_t)(0x40 + (i & 0x0f))) uvtop = 0; if (d[960 * 1440 + 960 * 360 + i] != (uint8_t)(0xc0 + (i & 0x0f))) uvbot = 0; }
		printf("PIXELS %d %d %d %d\n", ytop, ybot, uvtop, uvbot);
		printf("TIME age %.4f ticks %llu pose %.2f %.2f\n", f->m_flFrameCaptureTime_ServerRelative, (unsigned long long)f->m_nFrameCaptureTicks_ServerAbsolute,
		       f->m_RawTrackedDevicePose.mDeviceToAbsoluteTracking.m[0][3], f->m_RawTrackedDevicePose.mDeviceToAbsoluteTracking.m[1][3]);
	}
	bool p = false; float el = 0;
	cam->streaming = 1;
	printf("ACTIVE %d %d %.3f\n", (int)cam->IsVideoStreamActive(&p, &el), (int)p, el);
	cam->PauseVideoStream(); cam->IsVideoStreamActive(&p, &el); printf("PAUSED %d\n", (int)p);
	cam->ResumeVideoStream(); cam->IsVideoStreamActive(&p, &el); printf("RESUMED %d\n", (int)p);
	cam->StopVideoStream();
	// distortion vs the headset's Fisheye62 calibration (camera_calibration.json, scaled to 960x720)
	static const float pts[7][2] = { {0.5f,0.5f}, {0.1f,0.1f}, {0.9f,0.9f}, {0.5f,0.1f}, {0.5f,0.9f}, {0.25f,0.75f}, {0.02f,0.98f} };
	for (int c = 0; c < 2; c++) for (int i = 0; i < 7; i++) {
		float ou = -1, ov = -1; bool r = cam->GetCameraDistortion(c, pts[i][0], pts[i][1], &ou, &ov);
		printf("DIST %d %d %d %.6f %.6f\n", c, i, (int)r, ou, ov);
	}
	for (int c = 0; c < 2; c++) {
		HmdVector2_t fo = {}, ce = {}; EVRDistortionFunctionType dt = VRDistortionFunctionType_None; double co[8] = {};
		bool r = cam->GetCameraIntrinsics(c, VRTrackedCameraFrameType_Distorted, &fo, &ce, &dt, co);
		printf("INTR %d %d %.4f %.4f %.4f %.4f %d %.6f %.6f %.6f %.6f\n", c, (int)r, fo.v[0], fo.v[1], ce.v[0], ce.v[1], (int)dt, co[0], co[1], co[2], co[3]);
		HmdMatrix44_t pr = {}; r = cam->GetCameraProjection(c, VRTrackedCameraFrameType_Distorted, 0.1f, 100.0f, &pr);
		printf("PROJ %d %d %.5f %.5f %.5f %.5f %.5f\n", c, (int)r, pr.m[0][0], pr.m[0][2], pr.m[1][1], pr.m[1][2], pr.m[2][2]);
	}
	uint32_t l = 9, t = 9, bw = 0, bh = 0;
	bool bok = cam->GetCameraFrameBounds(VRTrackedCameraFrameType_Distorted, &l, &t, &bw, &bh);
	printf("BOUNDS %d %u %u %u %u\n", (int)bok, l, t, bw, bh);
	// properties
	int hascam = 0, hascomp = 0, numcam = 0, layout = 0, sfmt = 0, supcompat = -1, tohead = 0, toheads = 0, dfunc = 0, dcoef = 0, wb = 0;
	for (int i = 0; i < props.n; i++) {
		PropertyWrite_t w = {}; (void)w;
		if (props.last[i].prop == Prop_HasCamera_Bool) hascam = props.last[i].data[0];
		if (props.last[i].prop == Prop_HasCameraComponent_Bool) hascomp = props.last[i].data[0];
		if (props.last[i].prop == Prop_NumCameras_Int32) memcpy(&numcam, props.last[i].data, 4);
		if (props.last[i].prop == Prop_CameraFrameLayout_Int32) memcpy(&layout, props.last[i].data, 4);
		if (props.last[i].prop == Prop_CameraStreamFormat_Int32) memcpy(&sfmt, props.last[i].data, 4);
		if (props.last[i].prop == Prop_CameraSupportsCompatibilityModes_Bool) supcompat = props.last[i].data[0];
		if (props.last[i].prop == Prop_CameraToHeadTransform_Matrix34 && props.last[i].size == 48) tohead = 1;
		if (props.last[i].prop == Prop_CameraToHeadTransforms_Matrix34_Array && props.last[i].size == 96) toheads = 1;
		if (props.last[i].prop == Prop_CameraDistortionFunction_Int32_Array && props.last[i].size == 8) dfunc = 1;
		if (props.last[i].prop == Prop_CameraDistortionCoefficients_Float_Array && props.last[i].size == 128) dcoef = 1;
		if (props.last[i].prop == Prop_CameraWhiteBalance_Vector4_Array && props.last[i].size == 32) wb = 1;
	}
	printf("PROPS %d %d %d %d %d %d %d %d %d %d %d\n", hascam, hascomp, numcam, layout, sfmt, supcompat, tohead, toheads, dfunc, dcoef, wb);
	// Q2VR_CAM=0 disables it on a fresh driver state
	g_cam = 0; env_cam = "0"; feed_present = 0;
	printf("OFF %d\n", q3cam_get(&hm) == 0);
	env_cam = 0; feed_present = 0; g_cam = 0; Q3 = false;
	printf("NOFEED %d\n", q3cam_get(&hm) == 0);
	return 0;
}
'''
drv = open(DRV, encoding='utf-8').read()
if 'class Q3Camera' not in drv:
    sys.exit('driver has no Q3Camera component: ' + DRV)
drv = re.sub(r'void \*operator new.*?\n(void operator delete.*?\n)+', '', drv).replace('extern "C" void __cxa_pure_virtual() {}', '')
for a, b in {'open': 't_open', 'close': 't_close', 'read': 't_read', 'mmap': 't_mmap', 'ftruncate': 't_ftruncate',
             'nanosleep': 't_nanosleep', 'clock_gettime': 't_clock', 'pthread_create': 't_pthread',
             'sched_setscheduler': 't_sched', 'getenv': 't_getenv'}.items():
    drv = re.sub(r'\b%s\(' % a, b + '(', drv)
with tempfile.TemporaryDirectory() as d:
    src = os.path.join(d, 'cam_test.cpp')
    exe = os.path.join(d, 'cam_test')
    open(src, 'w', encoding='utf-8').write(drv + '\n' + MOCK + '\n' + MAIN)
    subprocess.run([clang, '-O2', '-w', '-std=c++17', '-Iimage/src/hmd', src, '-o', exe, '-lm'], check=True)
    r = subprocess.run([exe], capture_output=True, text=True, timeout=60)
out = r.stdout
if r.returncode != 0:
    sys.exit((out + r.stderr).strip() or 'camera test failed')
vals = {}
for line in out.splitlines():
    if line.startswith('LOG|'):
        continue
    p = line.split()
    if p:
        vals[p[0]] = p[1:]
assert vals.get('CAM') == ['1'], out
assert vals.get('QUEUES', [])[:1] == ['2'] and vals['QUEUES'][1] == '/xrservice/roomview3d/meshData' and vals['QUEUES'][6] == '/xrservice/roomview3d/meshLayout', vals.get('QUEUES')
assert vals['QUEUES'][2:6] == ['16', '16', '1', '0'], vals['QUEUES']
assert vals.get('REQ') == ['1', '4', '2073600'], vals.get('REQ')
assert vals.get('DIM') == ['nv12', '1', '960', '1440', 'rgb', '0'], vals.get('DIM')
assert vals.get('FMT') == ['2', '1'], vals.get('FMT')
assert vals.get('BUF') == ['short', '0', 'ok', '1'], vals.get('BUF')
assert vals.get('NOFRAME') == ['1'], vals.get('NOFRAME')
assert vals.get('START') == ['1'], vals.get('START')
assert vals.get('FRAME') == ['1', 'fmt', '2', '960x1440', 'size', '2073600', 'seq', '0', 'buf', '0/4', 'img', '1', 'sink', '1'], vals.get('FRAME')
assert vals.get('PIXELS') == ['1', '1', '1', '1'], vals.get('PIXELS')
t = vals.get('TIME', [])
assert t and t[0] == 'age' and abs(float(t[1]) - (-0.005)) < 1e-3 and t[2] == 'ticks' and t[3] == str(1000000000000 - 5000000), t
assert t[4] == 'pose' and abs(float(t[5]) - 0.1) < 1e-3 and abs(float(t[6]) - 1.6) < 1e-3, t
assert vals.get('ACTIVE', [])[:2] == ['1', '0'], vals.get('ACTIVE')
assert vals.get('PAUSED') == ['1'] and vals.get('RESUMED') == ['0'], (vals.get('PAUSED'), vals.get('RESUMED'))
REF = {
    0: [(0.500000, 0.500000), (0.232467, 0.230981), (0.768311, 0.766818), (0.500236, 0.166811), (0.500239, 0.830191), (0.295862, 0.703450), (0.212523, 0.786111)],
    1: [(0.500000, 0.500000), (0.230667, 0.231780), (0.766526, 0.767648), (0.499522, 0.168478), (0.499526, 0.831893), (0.294134, 0.705278), (0.209437, 0.789303)],
}
dists = [l.split() for l in out.splitlines() if l.startswith('DIST ')]
assert len(dists) == 14, out
for dline in dists:
    c, i, ok, ou, ov = int(dline[1]), int(dline[2]), int(dline[3]), float(dline[4]), float(dline[5])
    assert ok == 1, dline
    ru, rv = REF[c][i]
    assert abs(ou - ru) < 2e-4 and abs(ov - rv) < 2e-4, ('distortion', c, i, ou, ov, ru, rv)
intr = [l.split() for l in out.splitlines() if l.startswith('INTR ')]
assert len(intr) == 2 and intr[0][3:7] == ['434.3086', '433.8116', '482.0259', '358.2622'] and intr[1][3:7] == ['434.1102', '433.6135', '477.3967', '360.4080'], intr
assert intr[0][7] == '1' and intr[1][7] == '1', intr   # VRDistortionFunctionType_FTheta
proj = [l.split() for l in out.splitlines() if l.startswith('PROJ ')]
assert len(proj) == 2 and abs(float(proj[0][3]) - 2 * 434.308569 / 960) < 1e-3 and abs(float(proj[0][4]) - (1 - 2 * 482.025935 / 960)) < 1e-3, proj
assert vals.get('BOUNDS') == ['1', '0', '0', '960', '1440'], vals.get('BOUNDS')
assert vals.get('PROPS') == ['1', '1', '2', '18', '2', '0', '1', '1', '1', '1', '1'], vals.get('PROPS')
assert vals.get('OFF') == ['1'] and vals.get('NOFEED') == ['1'], (vals.get('OFF'), vals.get('NOFEED'))
print('q2hmd camera component: properties, mesh queues, 960x1440 NV12 stacking, frame header, Fisheye62 distortion, intrinsics, projection ok')
