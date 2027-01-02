#include <stdbool.h>
#include <stdint.h>

#define SIZE(type, bytes) _Static_assert(sizeof(type) == bytes, #type)

typedef struct { float x, y, z; } Vec3;
typedef struct { float x, y, z, w; } Quat;
typedef struct { Quat turn; Vec3 at; } Pose;
typedef struct { float m[4][4]; } Mat;
typedef struct { Pose pose; Vec3 turning, moving, turning_more, moving_more; uint8_t gap[4]; double time, ahead; } Body;
typedef struct { uint32_t status; uint8_t gap[4]; Body head; } Tracking;
typedef struct { uint32_t status; uint8_t gap[4]; Body head; struct { Mat projection, view; } eye[2]; } Tracking2;
typedef struct { void *vm, *env, *activity; } Java;
typedef struct { int type, product, major, minor, patch, graphics; Java java; } InitParms;
typedef struct { int type; uint32_t flags; Java java; uint64_t display, window, context; } ModeParms;
typedef struct { int64_t format; int width, height, levels, faces, layers, buffers; uint64_t create, usage; } ChainInfo;
typedef struct Chain Chain;
typedef struct { int type; uint32_t flags; float scale[4]; int source, target; void *reserved; } Layer;
typedef struct { Chain *chain; int index; Mat tangents; float rect[4]; } EyePicture;
typedef struct { Layer head; Body pose; EyePicture eye[2]; } Projection;
typedef struct { uint32_t flags, interval; uint64_t frame; double time; uint8_t gap[8]; uint32_t count; const Layer *const *layers; } Submit;
typedef struct { int type; uint32_t id; } Device;
typedef struct { Device head; uint32_t can, buttons; uint16_t pad_x, pad_y; float pad_w, pad_h; uint32_t samples, sample_ms, touches, gap[2]; } Abilities;
typedef struct { int type; double time; } StateHead;
typedef struct { double time; uint32_t count; bool last; const uint8_t *strengths; } Buzz;
typedef struct { StateHead head; uint32_t buttons, pad; float pad_at[2]; uint8_t battery, recentered; uint16_t gap; float trigger, grip; uint32_t touches, gap2; float stick[2], stick_raw[2]; } State;
typedef struct { int space; uint8_t gap[4]; } Colour;

SIZE(Pose, 28); SIZE(Body, 96); SIZE(Tracking, 104); SIZE(Tracking2, 360); SIZE(InitParms, 48); SIZE(ModeParms, 56);
SIZE(ChainInfo, 48); SIZE(Layer, 40); SIZE(Projection, 328); SIZE(Submit, 48); SIZE(Buzz, 24); SIZE(Abilities, 48);

enum { OK = 0, NOT_READY = -1053, BAD_PARAMETER = -1005, NO_DEVICE = -1051, NOT_DONE = -1052, NO_BOUNDARY = 1001, NO_EVENT = 1002 };
enum { TURN_TRACKED = 1, PLACE_TRACKED = 2, TURN_VALID = 4, PLACE_VALID = 8, CONNECTED = 128 };
enum { NONE, VISIBLE = 2, HIDDEN, FOCUSED, UNFOCUSED };
enum { REMOTE = 4 };
