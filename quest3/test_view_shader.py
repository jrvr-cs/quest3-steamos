import ctypes as C
import pathlib
import re
import unittest

import numpy as np

import test_steady_shader

HERE = pathlib.Path(__file__).resolve().parent
SHADER = HERE.parent / "image/src/layer/q3view.frag"
DRIVER = (HERE.parent / "image/src/hmd/driver_q2hmd.cpp").read_text(encoding="utf-8")
W, H, OUT = 3264, 1744, (960, 540)
TABLE = [float(x) for x in re.search(r"LA3\[11\] = \{([^}]*)\}", DRIVER)[1].replace("f", "").split(",")]
FRUSTUM = {name: float(value) * 1.1 for name, value in re.findall(r"T_(IN|OUT|UP|DN) = ([\d.]+)f \* k", DRIVER.split('envi("Q2VR_QUEST3", 0)) {')[1].split("}")[0])}
SIN, COS, FOCAL, SHIFT = 0.35836795, 0.93358043, 0.0301937 / (0.0430344 / 2064), 147


def curve(square):
    f = 10 * square
    k = np.clip(f.astype(int), 0, 10)
    t = f - k
    K = np.array(TABLE + [2 * TABLE[10] - TABLE[9]] * 3)
    middle = lambda i: 0.5 * (K[np.minimum(i + 1, 10)] - K[np.maximum(i - 1, 0)])
    slope = np.select([k == 0, k < 10], [K[1] - K[0], middle(k)], K[10] - K[9])
    after = np.select([k < 9, k == 9], [middle(k + 1), K[10] - K[9]], K[10] - K[9])
    first = np.where(k == 0, 1, K[k])
    last = np.where(k == 10, K[10] + slope, K[np.minimum(k + 1, 10)])
    o = 1 - t
    return (first * (1 + 2 * t) + slope * t) * o * o + (last * (1 + 2 * o) - after * o) * t * t


def seen_at(eye, u, v):
    dx, dy, down = (u - 0.5) * 2064, (v - 0.5) * 2208, -SIN if eye else SIN
    x, y = (-dx * COS + dy * down + (SHIFT if eye else -SHIFT)) / FOCAL, (-dy * COS - dx * down) / FOCAL
    s = curve(x * x + y * y)
    left = FRUSTUM["IN"] if eye else FRUSTUM["OUT"]
    return (x * s + left) / (FRUSTUM["IN"] + FRUSTUM["OUT"]), (y * s + FRUSTUM["UP"]) / (FRUSTUM["UP"] + FRUSTUM["DN"])


def scene(eye, u, v):
    return np.stack([0.5 + 0.4 * np.sin(9 * u + eye), 0.5 + 0.4 * np.sin(8 * v), np.full_like(u, 0.8 - 0.5 * eye)], -1)


def linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


class View(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            find = test_steady_shader.context()
        except (OSError, TypeError) as error:
            raise unittest.SkipTest(str(error))
        i, u, p = C.c_int, C.c_uint, C.c_void_p
        gl = cls.gl = {name: find("gl" + name, result, *arguments) for name, result, arguments in (
            ("CreateShader", u, (u,)), ("ShaderSource", None, (u, i, p, p)), ("CompileShader", None, (u,)), ("GetShaderInfoLog", None, (u, i, p, p)), ("CreateProgram", u, ()),
            ("AttachShader", None, (u, u)), ("LinkProgram", None, (u,)), ("GetProgramiv", None, (u, u, p)), ("UseProgram", None, (u,)), ("GenTextures", None, (i, p)),
            ("BindTexture", None, (u, u)), ("TexImage2D", None, (u, i, i, i, i, i, u, u, p)), ("TexParameteri", None, (u, u, i)), ("GenVertexArrays", None, (i, p)),
            ("BindVertexArray", None, (u,)), ("GenFramebuffers", None, (i, p)), ("BindFramebuffer", None, (u, u)), ("FramebufferTexture2D", None, (u, u, u, u, i)),
            ("Viewport", None, (i, i, i, i)), ("DrawArrays", None, (u, i, i)), ("ReadPixels", None, (i, i, i, i, u, u, p)), ("ActiveTexture", None, (u,)), ("GetError", u, ()),
            ("GetUniformLocation", i, (u, p)), ("Uniform1f", None, (i, C.c_float)))}
        front = "#version 450\nlayout(location = 0) out vec2 place;\nvoid main() { vec2 q = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2.0; place = q; gl_Position = vec4(q * 2.0 - 1.0, 0.0, 1.0); }\n"
        back = re.sub(r"layout\(constant_id = \d\) ", "", SHADER.read_text()).replace("const float CURVED = 1.0;", "uniform float CURVED;")
        back = back.replace("layout(set = 0, binding = 9) uniform texture2D screens;", "layout(binding = 9) uniform sampler2D screens;")
        back = back.replace("layout(set = 0, binding = 25) uniform sampler smooth_sampler;\n", "").replace("sampler2D(screens, smooth_sampler)", "screens")
        program, good = gl["CreateProgram"](), C.c_int()
        for kind, source in ((0x8B31, front), (0x8B30, back)):
            text, told = C.create_string_buffer(source.encode()), C.create_string_buffer(2000)
            shader = gl["CreateShader"](kind)
            gl["ShaderSource"](shader, 1, C.byref(C.c_char_p(C.addressof(text))), None)
            gl["CompileShader"](shader)
            gl["GetShaderInfoLog"](shader, 2000, None, told)
            assert not told.value, told.value.decode()
            gl["AttachShader"](program, shader)
        gl["LinkProgram"](program)
        gl["GetProgramiv"](program, 0x8B82, C.byref(good))
        assert good.value
        gl["UseProgram"](program)
        cls.curved = gl["GetUniformLocation"](program, C.c_char_p(b"CURVED"))

    def draw(self, screens, bright=False):
        gl, names = self.gl, (C.c_uint * 4)()
        gl["Uniform1f"](self.curved, 0.0 if bright else 1.0)
        gl["ActiveTexture"](0x84C0 + 9)
        gl["GenTextures"](2, names)
        for name, wide, high, inner, kind, data in ((names[0], W, H, 0x8C43 if bright else 0x8058, 0x1401, screens.tobytes()), (names[1], *OUT, 0x8814, 0x1406, None)):
            gl["BindTexture"](0x0DE1, name)
            gl["TexImage2D"](0x0DE1, 0, inner, wide, high, 0, 0x1908, kind, data)
            for key in (0x2800, 0x2801):
                gl["TexParameteri"](0x0DE1, key, 0x2601)
        gl["BindTexture"](0x0DE1, names[0])
        gl["GenVertexArrays"](1, C.byref(names, 8))
        gl["BindVertexArray"](names[2])
        gl["GenFramebuffers"](1, C.byref(names, 12))
        gl["BindFramebuffer"](0x8D40, names[3])
        gl["FramebufferTexture2D"](0x8D40, 0x8CE0, 0x0DE1, names[1], 0)
        gl["Viewport"](0, 0, *OUT)
        gl["DrawArrays"](4, 0, 3)
        result = np.zeros((OUT[1], OUT[0], 4), np.float32)
        gl["ReadPixels"](0, 0, *OUT, 0x1908, 0x1406, result.ctypes.data)
        self.assertEqual(gl["GetError"](), 0)
        return result

    def test_each_eye_is_straight_upright_and_in_its_own_half(self):
        screens = np.zeros((H, W, 4), np.uint8)
        u, v = np.meshgrid((np.arange(W // 2) + 0.5) / (W // 2), (np.arange(H) + 0.5) / H)
        for eye in (0, 1):
            x, y = seen_at(eye, u, v)
            inside = (x >= 0) & (x <= 1) & (y >= 0) & (y <= 1)
            half = slice(0, W // 2) if eye else slice(W // 2, W)
            screens[:, half, :3] = (scene(eye, x, y) * inside[..., None] * 255 + 0.5).astype(np.uint8)
        result = self.draw(screens)
        px, py = np.meshgrid((np.arange(OUT[0]) + 0.5) / OUT[0], (np.arange(OUT[1]) + 0.5) / OUT[1])
        shown = 0
        for eye in (0, 1):
            part = (px >= 0.5) == bool(eye)
            want = linear(scene(eye, (px - eye * 0.5) * 2, py))
            middle = part & (abs((px - eye * 0.5) * 2 - 0.5) < 0.3) & (abs(py - 0.45) < 0.3)
            off = abs(result[..., :3] - want).max(-1)
            self.assertLess(off[middle].max(), 0.02)
            lit = part & (result[..., :3].max(-1) > 0.01)
            self.assertLess(np.quantile(off[lit], 0.99), 0.03)
            shown += lit.sum()
        self.assertGreater(shown / px.size, 0.8)
        self.assertEqual(result[..., 3].min(), 1)

    def test_both_kinds_of_picture_give_the_same_colours(self):
        screens = np.zeros((H, W, 4), np.uint8)
        screens[..., :3] = (14, 120, 200)
        for bright in (False, True):
            with self.subTest(bright=bright):
                middle = self.draw(screens, bright)[OUT[1] // 2, OUT[0] // 4, :3]
                self.assertLess(abs(middle - linear(np.array((14, 120, 200)) / 255)).max(), 0.005)

    def test_the_numbers_are_the_drivers(self):
        text = SHADER.read_text()
        for name, key in (("INNER", "IN"), ("OUTER", "OUT"), ("UP", "UP"), ("DOWN", "DN")):
            self.assertAlmostEqual(float(re.search(rf"float {name} = ([\d.]+)", text)[1]), FRUSTUM[key], places=5)
        for number in ("0.0301937", "0.0430344", "147.0", "0.35836795", "0.93358043"):
            self.assertIn(number, text)
            self.assertIn(number, DRIVER)
        back = np.array([float(x) for x in re.search(r"float\[129\]\(([^)]*)\)", text)[1].split(",")])
        self.assertLess(abs(back * curve(back * back) - np.linspace(0, 3.2, 129)).max(), 1e-4)


if __name__ == "__main__":
    unittest.main()
