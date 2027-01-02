#!/usr/bin/python3
"""Does the headset's GPU draw what it should? The same scenes, drawn there and by another OpenGL ES (ANGLE) on the PC, compared.

On the headset, as root:  python3 q3s_gpucompare.py draw /run/gpu      then copy /run/gpu-*.rgba to the PC
On the PC:                python q3s_gpucompare.py <folder with them> [folder of an ANGLE with OpenGL ES 3.1; else Steam's]
Scenes: meshes with depth, lighting and mipmaps; the same with 4x MSAA; transparency; long shader maths; a compute shader.
Two renderers round differently at edges, so a few pixels may differ; a wrong picture differs in many."""
import ctypes as C, math, os, struct, sys

SIZE = 512
VS = """#version 310 es
layout(location=0) in vec3 p; layout(location=1) in vec3 n; layout(location=2) in vec2 t;
uniform mat4 mvp, model; out vec3 N, W; out vec2 T;
void main(){ gl_Position = mvp * vec4(p,1.); N = mat3(model) * n; W = (model * vec4(p,1.)).xyz; T = t; }"""
FS = """#version 310 es
precision highp float; in vec3 N, W; in vec2 T; uniform sampler2D s; out vec4 c;
void main(){ vec3 n = normalize(N), l = normalize(vec3(.5,.8,1.)), h = normalize(l + normalize(vec3(0.,0.,5.) - W));
 c = vec4(texture(s, T * 6.).rgb * (.2 + .8 * max(dot(n,l),0.)) + .5 * pow(max(dot(n,h),0.), 32.), 1.); }"""
HASH = "uint H(uint x){ x ^= x >> 16; x *= 0x7feb352du; x ^= x >> 15; x *= 0x846ca68bu; return x ^ (x >> 16); }\n"
BLEND_VS = "#version 310 es\n" + HASH + """flat out vec4 k; float r(uint a){ return float(H(a) >> 8) / 16777216.; }
void main(){ uint i = uint(gl_InstanceID) * 8u; float a = r(i) * 6.28 + float(gl_VertexID) * 2.0944, s = .05 + .3 * r(i+1u);
 gl_Position = vec4(r(i+2u)*2.-1. + s*cos(a), r(i+3u)*2.-1. + s*sin(a), 0., 1.); k = vec4(r(i+4u), r(i+5u), r(i+6u), .3); }"""
BLEND_FS = "#version 310 es\nprecision highp float; flat in vec4 k; out vec4 c; void main(){ c = k; }"
MATH_VS = "#version 310 es\nvoid main(){ gl_Position = vec4(float(gl_VertexID & 1) * 4. - 1., float(gl_VertexID >> 1) * 4. - 1., 0., 1.); }"
MATH_FS = "#version 310 es\nprecision highp float; precision highp int; out vec4 c;\n" + HASH + """
float v(ivec2 p){ return float(H(uint(p.x) + 4099u * uint(p.y)) >> 8) / 16777216.; }
float noise(vec2 p){ ivec2 i = ivec2(floor(p)); vec2 f = fract(p); f = f*f*(3.-2.*f);
 return mix(mix(v(i), v(i+ivec2(1,0)), f.x), mix(v(i+ivec2(0,1)), v(i+ivec2(1,1)), f.x), f.y); }
void main(){ vec2 p = gl_FragCoord.xy / 64.; float s = 0., a = .5; for (int i = 0; i < 8; i++){ s += a * noise(p); p *= 2.; a *= .5; }
 vec3 q = vec3(s, sin(s * 9.) * .5 + .5, sqrt(s)); if (s > .5) q = q.zxy; else if ((int(gl_FragCoord.x) / 32 & 1) == 0) q = exp(-q); c = vec4(q, 1.); }"""
COMP = "#version 310 es\nlayout(local_size_x=64) in; layout(std430, binding=0) buffer B { uint d[]; };\n" + HASH + \
    "void main(){ uint x = gl_GlobalInvocationID.x; for (int i = 0; i < 500; i++) x = H(x + uint(i)); d[gl_GlobalInvocationID.x] = x; }"


def mul(a, b): return [sum(a[k * 4 + r] * b[c * 4 + k] for k in range(4)) for c in range(4) for r in range(4)]


def model(x, y, a, b):
    ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
    return [ca, sa * sb, -sa * cb, 0, 0, cb, sb, 0, sa, -ca * sb, ca * cb, 0, x, y, 0, 1]


def torus(n=96, m=48):
    v, idx = [], []
    for i in range(n + 1):
        for j in range(m + 1):
            a, b = 2 * math.pi * i / n, 2 * math.pi * j / m; x, y, z = math.cos(a) * math.cos(b), math.sin(a) * math.cos(b), math.sin(b)
            v += [math.cos(a) * .7 + .3 * x, math.sin(a) * .7 + .3 * y, .3 * z, x, y, z, i / n * 2, j / m]
            if i < n and j < m: q = i * (m + 1) + j; idx += [q, q + m + 1, q + 1, q + 1, q + m + 1, q + m + 2]
    return struct.pack('%df' % len(v), *v), struct.pack('%dH' % len(idx), *idx), len(idx)


def draw(out, angle=None):
    P, f = C.c_void_p, C.c_float
    if angle: os.add_dll_directory(angle)
    E, G = (C.CDLL(os.path.join(angle, n)) for n in ('libEGL.dll', 'libGLESv2.dll')) if angle else (C.CDLL('libEGL.so.1'), C.CDLL('libGLESv2.so.2'))
    E.eglGetProcAddress.restype = E.eglCreateContext.restype = P; G.glGetString.restype = C.c_char_p
    kind = (0x3202, None, (C.c_int * 3)(0x3203, 0x3208, 0x3038)) if angle else (0x31DD, None, None)   # ANGLE on Direct3D 11, or Mesa without a screen
    dpy = P(C.CFUNCTYPE(P, C.c_uint, P, P)(E.eglGetProcAddress(b'eglGetPlatformDisplayEXT'))(*kind))
    assert E.eglInitialize(dpy, None, None) and E.eglBindAPI(0x30A0), 'EGL'
    cfg, n = P(), C.c_int(); assert E.eglChooseConfig(dpy, (C.c_int * 5)(0x3033, 0, 0x3040, 0x40, 0x3038), C.byref(cfg), 1, C.byref(n)) and n.value, 'no config'
    ctx = P(E.eglCreateContext(dpy, cfg, None, (C.c_int * 5)(0x3098, 3, 0x30FB, 1, 0x3038))); assert ctx.value and E.eglMakeCurrent(dpy, None, None, ctx), 'no OpenGL ES 3.1 context'
    print(G.glGetString(0x1F01).decode())

    def program(**src):
        p = G.glCreateProgram()
        for kind, text in src.items():
            s = G.glCreateShader({'v': 0x8B31, 'f': 0x8B30, 'c': 0x91B9}[kind]); G.glShaderSource(s, 1, C.byref(C.c_char_p(text.encode())), None); G.glCompileShader(s); G.glAttachShader(p, s)
        G.glLinkProgram(p); ok = C.c_int(); G.glGetProgramiv(p, 0x8B82, C.byref(ok)); log = C.create_string_buffer(2000); G.glGetProgramInfoLog(p, 2000, None, log)
        assert ok.value, log.value.decode(); G.glUseProgram(p); return p

    def gen(what): i = C.c_uint(); getattr(G, 'glGen' + what)(1, C.byref(i)); return i.value

    def target(samples):
        fb = gen('Framebuffers'); G.glBindFramebuffer(0x8D40, fb)
        for fmt, at in ((0x8058, 0x8CE0), (0x81A6, 0x8D00)):   # RGBA8 colour, 24 bit depth
            rb = gen('Renderbuffers'); G.glBindRenderbuffer(0x8D41, rb); G.glRenderbufferStorageMultisample(0x8D41, samples, fmt, SIZE, SIZE); G.glFramebufferRenderbuffer(0x8D40, at, 0x8D41, rb)
        assert G.glCheckFramebufferStatus(0x8D40) == 0x8CD5, 'framebuffer'; G.glViewport(0, 0, SIZE, SIZE); return fb

    def save(name):
        b = C.create_string_buffer(SIZE * SIZE * 4); G.glReadPixels(0, 0, SIZE, SIZE, 0x1908, 0x1401, b); assert not G.glGetError(), name
        open('%s-%s.rgba' % (out, name), 'wb').write(b.raw)

    vbuf, ibuf, count = torus()
    for kind, data in ((0x8892, vbuf), (0x8893, ibuf)): G.glBindBuffer(kind, gen('Buffers')); G.glBufferData(kind, C.c_ssize_t(len(data)), data, 0x88E4)
    for i, (n_, off) in enumerate(((3, 0), (3, 12), (2, 24))): G.glEnableVertexAttribArray(i); G.glVertexAttribPointer(i, n_, 0x1406, 0, 32, P(off))
    G.glBindTexture(0x0DE1, gen('Textures')); tex = bytes(v for y in range(256) for x in range(256) for v in ((x ^ y), 255 if (x // 32 + y // 32) & 1 else 60, (x * y) >> 8, 255))
    G.glTexImage2D(0x0DE1, 0, 0x8058, 256, 256, 0, 0x1908, 0x1401, tex); G.glGenerateMipmap(0x0DE1); G.glTexParameteri(0x0DE1, 0x2801, 0x2703)
    z0, z1 = 1, 20; persp = [2.4, 0, 0, 0, 0, 2.4, 0, 0, 0, 0, -(z1 + z0) / (z1 - z0), -1, 0, 0, -2 * z1 * z0 / (z1 - z0), 0]
    view = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, -5, 1]; one = target(0)
    for name, samples in (('mesh', 0), ('msaa', 4)):
        fb = target(samples) if samples else one
        p = program(v=VS, f=FS); G.glEnable(0x0B71); G.glClearColor(f(.1), f(.1), f(.2), f(1)); G.glClear(0x4100)
        for m in (model(-.6, .4, .6, .5), model(.6, -.3, 1.2, 2.), model(0, 0, 0, 1.1)):
            for u, v in ((b'mvp', mul(persp, mul(view, m))), (b'model', m)): G.glUniformMatrix4fv(G.glGetUniformLocation(p, u), 1, 0, (f * 16)(*v))
            G.glDrawElements(4, count, 0x1403, None)
        if samples: G.glBindFramebuffer(0x8CA8, fb); G.glBindFramebuffer(0x8CA9, one); G.glBlitFramebuffer(0, 0, SIZE, SIZE, 0, 0, SIZE, SIZE, 0x4000, 0x2600); G.glBindFramebuffer(0x8D40, one)
        save(name)
    G.glDisable(0x0B71); program(v=BLEND_VS, f=BLEND_FS); G.glEnable(0x0BE2); G.glBlendFunc(0x0302, 0x0303); G.glClear(0x4000); G.glDrawArraysInstanced(4, 0, 3, 500); save('blend')
    G.glDisable(0x0BE2); program(v=MATH_VS, f=MATH_FS); G.glDrawArrays(4, 0, 3); save('maths')
    program(c=COMP); G.glBindBufferBase(0x90D2, 0, gen('Buffers')); G.glBufferData(0x90D2, C.c_ssize_t(262144), None, 0x88E8); G.glDispatchCompute(1024, 1, 1); G.glMemoryBarrier(0x2000 | 0x200)
    G.glMapBufferRange.restype = P; at = G.glMapBufferRange(0x90D2, C.c_ssize_t(0), C.c_ssize_t(262144), 1); assert at and not G.glGetError(), 'compute'
    open(out + '-compute.rgba', 'wb').write(C.string_at(at, 262144))


def compare(a, b, size=4):
    """-> (share of pixels that differ by more than 8 of 255, average difference)"""
    assert len(a) == len(b) and a
    d = [abs(x - y) for x, y in zip(a, b)]
    return sum(max(d[i:i + size]) > 8 for i in range(0, len(d), size)) * size / len(d), sum(d) / len(d)


if __name__ == '__main__':
    if len(sys.argv) < 2: sys.exit(__doc__)
    if sys.argv[1] == 'draw':
        g = '/opt/q2gpu'   # the port's Mesa; the loader reads the library path only at the start
        env = {'VK_ICD_FILENAMES': g + '/share/vulkan/icd.d/freedreno_icd.aarch64.json', 'LIBGL_DRIVERS_PATH': g + '/lib/dri', 'LD_LIBRARY_PATH': g + '/lib',
               '__EGL_VENDOR_LIBRARY_FILENAMES': g + '/share/glvnd/egl_vendor.d/50_mesa.json'}
        if any(os.environ.get(k) != v for k, v in env.items()): os.execve(sys.executable, [sys.executable] + sys.argv, {**os.environ, **env})
        sys.exit(draw(sys.argv[2]))
    folder, bad = sys.argv[1], 0
    angle = sys.argv[2] if len(sys.argv) > 2 else r'C:\Program Files (x86)\Steam\bin\cef\cef.win64'   # many others stop at OpenGL ES 3.0
    draw(os.path.join(folder, 'pc'), angle)
    for name in ('mesh', 'msaa', 'blend', 'maths', 'compute'):
        a, b = (open(os.path.join(folder, '%s-%s.rgba' % (w, name)), 'rb').read() for w in ('gpu', 'pc'))
        far, mean = compare(a, b); ok = a == b if name == 'compute' else far < .01 and mean < 1; bad += not ok
        print('%-8s %s  %.3f %% of the pixels differ visibly, %.3f of 255 on average' % (name, 'same ' if ok else 'WRONG', far * 100, mean))
    sys.exit(1 if bad else 0)
