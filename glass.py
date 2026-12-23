# -*- coding: utf-8 -*-
"""
glass.py — 「液态玻璃」皮肤：用显卡实时折射面板背后的画面。只用 Windows 自带的 Direct3D 11，不需要第三方包。

面板出现前先拍下角落那一块屏幕，着色器把它当作玻璃背后的东西：
边缘像透镜一样弯折（带一点色散），中间模糊；高光来自左上方，并跟着鼠标走；
玻璃的明暗跟着背后的画面变，同时限制亮度范围，保证字在任何背景上都看得清。
没有显卡时自动改用软件渲染；再不行就由 touch_panel.py 退回简约皮肤。
"""
import ctypes
import math
from ctypes import wintypes as wt

import gfx

P, U, I, F = ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_float

SHADER = r"""
cbuffer C : register(b0) {
    float4 card;      // 玻璃 x y w h（窗口内像素）
    float4 thumb;     // 选中的胶囊 x y w h
    float4 mouse;     // x y 强度 选中胶囊的不透明度
    float4 origin;    // 窗口在背景图里的偏移 xy，背景图大小 zw
    float4 k;         // 圆角 缩放 深色程度(0~1) 折射强度(0~1)
};
Texture2D Back : register(t0);
Texture2D Ink  : register(t1);
SamplerState S : register(s0);

float4 vs(uint i : SV_VertexID) : SV_Position { return float4(i == 2 ? 3 : -1, i == 1 ? 3 : -1, 0, 1); }

float box(float2 p, float4 b, float r) {
    float2 q = abs(p - b.xy - b.zw * .5) - b.zw * .5 + r;
    return min(max(q.x, q.y), 0) + length(max(q, 0)) - r;
}
float2 grad(float2 p, float4 b, float r) {
    float2 e = float2(.75, 0);
    float2 g = float2(box(p + e.xy, b, r) - box(p - e.xy, b, r), box(p + e.yx, b, r) - box(p - e.yx, b, r));
    return g / max(length(g), 1e-4);
}
float lum(float3 c) { return dot(c, float3(.2126, .7152, .0722)); }

float4 ps(float4 pos : SV_Position) : SV_Target {
    float2 p = pos.xy;
    float r = k.x, s = k.y, dark = k.z;
    float d = box(p, card, r);
    float cover = saturate(.5 - d);

    // 影子：贴边一层细的，加一层大而淡的
    float ds = box(p - float2(0, 7 * s), card, r);
    float shade = .17 * exp(-pow(max(ds + 4 * s, 0) / (13 * s), 2)) + .10 * exp(-max(d, 0) / (1.6 * s));
    shade *= lerp(1, 1.35, dark) * saturate((26 * s - ds) / (8 * s));
    if (cover <= 0) return float4(0, 0, 0, shade);

    // 透镜：越靠边弯得越厉害
    float2 n = grad(p, card, r);
    float bezel = min(21 * s, card.w * .5);
    float t = saturate(-d / bezel);
    float bend = 1 - sqrt(saturate(1 - (1 - t) * (1 - t)));
    float2 shift = -n * bend * 40 * s * k.w;
    float radius = lerp(2.2, 11, smoothstep(0, .75, t)) * s;
    float lod = max(log2(radius / 2.6), 0);
    float3 c = 0; float sum = 0;
    float split = .09 * bend;
    [loop] for (int i = 0; i < 40; i++) {
        float a = i * 2.39996323, q = (i + .5) / 40, w = exp(-2.2 * q);
        float2 o = float2(cos(a), sin(a)) * sqrt(q) * radius * 1.5 + p + origin.xy;
        c.r += w * Back.SampleLevel(S, (o + shift * (1 - split)) / origin.zw, lod).r;
        c.g += w * Back.SampleLevel(S, (o + shift) / origin.zw, lod).g;
        c.b += w * Back.SampleLevel(S, (o + shift * (1 + split)) / origin.zw, lod).b;
        sum += w;
    }
    c /= sum;

    // 玻璃本身的颜色：让背后的颜色更鲜，再罩一层很薄的白 / 黑，最后限制亮度保证可读
    float body = smoothstep(0, .54, t), l0 = lum(c);
    c = saturate(lerp(lum(c).xxx, c, 1.55));
    float3 lite = lerp(c, 1, lerp(.30, .65, body));
    float l = lum(lite), need = lerp(.60, .885, body);
    lite = lerp(lite, 1, saturate((need - l) / max(1 - l, 1e-3)));
    float3 deep = lerp(c, float3(.13, .13, .15), lerp(.28, .52, body));
    l = lum(pow(deep, 2.2));   // 按人眼感受的亮度算，艳红艳蓝也压得住
    deep *= pow(min(1, lerp(.16, .040, body) / max(l, 1e-4)), 1 / 2.2);
    c = lerp(lite, deep, dark);

    // 选中的胶囊：玻璃里的一滴，自己也有细边
    float tr = thumb.w * .5, td = box(p, thumb, tr), tc = saturate(.5 - td) * mouse.w;
    c = lerp(c, lerp(c * .89, c + .12, dark), tc);
    float2 tn = grad(p, thumb, tr);
    float edge = saturate(1 - abs(td + 1.0 * s) / (1.0 * s)) * mouse.w;
    c += edge * (.10 + .32 * pow(abs(dot(tn, normalize(float2(-.45, -.9)))), 2)) * lerp(.55, .5, dark);

    // 高光：左上最亮，右下回光；鼠标附近的边缘和内部会被点亮
    float near = exp(-dot(p - mouse.xy, p - mouse.xy) / (2 * pow(46 * s, 2))) * mouse.z;
    float face = dot(n, normalize(float2(-.45, -.9)));
    float dir = pow(saturate(face), 1.6) + .55 * pow(saturate(-face), 2.2);
    float rim = smoothstep(-2.0 * s, -.5 * s, d);
    float soft = pow(1 - t, 3);
    c += rim * (.16 + .72 * dir + .55 * near) * lerp(1, .62, dark);
    c += soft * (.05 + .13 * dir) * lerp(1, .7, dark);
    c += near * lerp(.045, .05, dark);
    // 白底上高光看不见，靠边缘的一圈淡影显出厚度
    float pale = (1 - dark) * smoothstep(.75, 1, l0);
    c -= pale * (.10 * pow(1 - t, 2.2) * (1 - .6 * dir) + .10 * rim * (1 - dir));
    c -= saturate(1 - abs(d + .2 * s) / (.8 * s)) * lerp(.20, .0, dark) * (1 - .6 * dir);
    c = saturate(c + (frac(sin(dot(p, float2(12.9898, 78.233))) * 43758.5453) - .5) / 255);

    float4 ink = Ink.Load(int3(p, 0));
    c = ink.rgb + c * (1 - ink.a);
    return float4(c * cover, cover + shade * (1 - cover));
}
"""


class DESC(ctypes.Structure):
    _fields_ = [(n, U) for n in ("w", "h", "mips", "array", "fmt", "samples", "quality", "usage", "bind", "cpu", "misc")]


class Renderer:
    """一个 Direct3D 设备。draw() 把一帧画进 gfx.Canvas。"""

    def __init__(self):
        d3d, comp = ctypes.WinDLL("d3d11"), ctypes.WinDLL("d3dcompiler_47")
        self.owned = []
        self.dev, self.ctx = P(), P()
        for driver in (1, 5):   # 显卡；没有就用 Windows 的软件渲染
            hr = d3d.D3D11CreateDevice(None, driver, None, 0x20, None, 0, 7,
                                       ctypes.byref(self.dev), None, ctypes.byref(self.ctx))
            if hr >= 0:
                break
        else:
            raise OSError("D3D11CreateDevice 0x%08X" % (hr & 0xFFFFFFFF))
        self.owned += [self.ctx, self.dev]
        src = SHADER.encode("ascii", "ignore")
        shaders = []
        for entry, target, slot in ((b"vs", b"vs_5_0", 12), (b"ps", b"ps_5_0", 15)):
            blob, err = P(), P()
            hr = comp.D3DCompile(src, ctypes.c_size_t(len(src)), None, None, None, entry, target, 1 << 15, 0,
                                 ctypes.byref(blob), ctypes.byref(err))
            if hr < 0:
                raise OSError("shader: " + ctypes.string_at(self._blob(err)[0]).decode("ascii", "replace"))
            ptr, size = self._blob(blob)
            shaders.append(self._make(slot, P(ptr), ctypes.c_size_t(size), None))
            self._release(blob)
        self.vs, self.ps = shaders
        self.cb = self._make(3, ctypes.byref((U * 6)(80, 0, 4, 0, 0, 0)), None)
        samp = (ctypes.c_uint32 * 13)(0x15, 3, 3, 3, 0, 1, 1)   # 三线性，边缘延伸
        ctypes.memmove(ctypes.byref(samp, 48), ctypes.byref(F(99)), 4)
        self.sampler = self._make(23, ctypes.byref(samp))
        self.size = (0, 0)
        self.sized = []
        self.back, self.back_size = [], (1, 1)

    # ---- COM ----

    @staticmethod
    def _call(obj, index, *args, res=ctypes.c_long):
        table = ctypes.cast(ctypes.cast(obj, ctypes.POINTER(P))[0], ctypes.POINTER(P))
        kinds = [P if a is None or not isinstance(a, ctypes._SimpleCData) else type(a) for a in args]
        return ctypes.WINFUNCTYPE(res, P, *kinds)(table[index])(obj, *args)

    def _blob(self, b):
        return self._call(b, 3, res=P), self._call(b, 4, res=ctypes.c_size_t)

    def _release(self, obj):
        if obj:
            self._call(obj, 2, res=U)

    def _make(self, index, *args, own=None):
        out = P()
        hr = self._call(self.dev, index, *args, ctypes.byref(out))
        if hr < 0:
            raise OSError("D3D11 #%d 0x%08X" % (index, hr & 0xFFFFFFFF))
        (self.owned if own is None else own).append(out)
        return out

    def _texture(self, w, h, usage, bind, cpu=0, mips=1, misc=0, own=None):
        d = DESC(w, h, mips, 1, 87, 1, 0, usage, bind, cpu, misc)   # B8G8R8A8
        return self._make(5, ctypes.byref(d), None, own=own)

    def _free(self, objs):
        if objs:
            while objs:
                self._release(objs.pop())
            self._call(self.ctx, 111, res=None)   # Flush：马上真正释放，不攒着

    def close(self):
        for group in (self.sized, self.back):
            self._free(group)
        while self.owned:
            self._release(self.owned.pop(0) if len(self.owned) <= 2 else self.owned.pop())

    # ---- 画 ----

    def set_backdrop(self, bits, w, h):
        self._free(self.back)
        tex = self._texture(w, h, 0, 0x28, mips=0, misc=1, own=self.back)
        self._call(self.ctx, 48, tex, U(0), None, bits, U(w * 4), U(0), res=None)
        self.back_view = self._make(7, tex, None, own=self.back)
        self._call(self.ctx, 54, self.back_view, res=None)   # 各级缩小图，模糊时用
        self.back_size = (w, h)

    def _reserve(self, w, h):
        if w <= self.size[0] and h <= self.size[1]:
            return
        w, h = max(w, self.size[0]) + 64, max(h, self.size[1]) + 64
        self._free(self.sized)
        self.ink = self._texture(w, h, 0, 8, own=self.sized)
        self.ink_view = self._make(7, self.ink, None, own=self.sized)
        self.target = self._texture(w, h, 0, 0x20, own=self.sized)
        self.target_view = self._make(9, self.target, None, own=self.sized)
        self.staging = self._texture(w, h, 3, 0, cpu=0x20000, own=self.sized)
        self.size = (w, h)

    def draw(self, ink, origin, card, radius, scale, dark, lens, thumb, thumb_alpha, mouse, glow):
        w, h, c, call = ink.w, ink.h, self.ctx, self._call
        self._reserve(w, h)
        consts = (F * 20)(*card, *thumb, mouse[0], mouse[1], glow, thumb_alpha, *origin, *self.back_size,
                          radius, scale, dark, lens)
        area = ctypes.byref((U * 6)(0, 0, 0, w, h, 1))
        gfx.gp.GdipFlush(ink.g, 1)
        call(c, 48, self.cb, U(0), None, ctypes.byref(consts), U(0), U(0), res=None)
        call(c, 48, self.ink, U(0), area, ink.bits, U(w * 4), U(0), res=None)
        call(c, 33, U(1), ctypes.byref(P(self.target_view.value)), None, res=None)
        call(c, 44, U(1), ctypes.byref((F * 6)(0, 0, w, h, 0, 1)), res=None)
        call(c, 24, U(4), res=None)
        call(c, 11, self.vs, None, U(0), res=None)
        call(c, 9, self.ps, None, U(0), res=None)
        call(c, 16, U(0), U(1), ctypes.byref(P(self.cb.value)), res=None)
        call(c, 8, U(0), U(2), ctypes.byref((P * 2)(self.back_view.value, self.ink_view.value)), res=None)
        call(c, 10, U(0), U(1), ctypes.byref(P(self.sampler.value)), res=None)
        call(c, 13, U(3), U(0), res=None)
        call(c, 46, self.staging, U(0), U(0), U(0), U(0), self.target, U(0), area, res=None)

        class MAPPED(ctypes.Structure):
            _fields_ = [("data", P), ("pitch", U), ("depth", U)]
        m = MAPPED()
        hr = call(c, 14, self.staging, U(0), U(1), U(0), ctypes.byref(m))
        if hr < 0:
            raise OSError("D3D11 Map 0x%08X" % (hr & 0xFFFFFFFF))
        out = gfx.Canvas(w, h)
        for y in range(h):
            ctypes.memmove(out.bits.value + y * w * 4, m.data + y * m.pitch, w * 4)
        call(c, 15, self.staging, U(0), res=None)
        return out


class Spring:
    """带一点弹性的过渡；停下来时精确落在目标值上。"""

    def __init__(self, value, response=.34, damping=.80, eps=.25):
        self.x = self.to = float(value)
        self.v = 0.0
        self.w = 2 * math.pi / response
        self.z, self.eps = damping, eps

    def step(self, dt):
        """走一步，返回画面有没有变。"""
        if self.x == self.to and self.v == 0:
            return False
        left = min(dt, .1)
        while left > 0:
            h = min(left, .002)
            self.v += (self.w ** 2 * (self.to - self.x) - 2 * self.z * self.w * self.v) * h
            self.x += self.v * h
            left -= h
        if abs(self.to - self.x) < self.eps and abs(self.v) < self.eps * 25:
            self.x, self.v = self.to, 0.0
        return True

    def snap(self, value=None):
        self.x = self.to = float(self.to if value is None else value)
        self.v = 0.0


DEEP = {"strong": 0xFFFFFFFF, "soft": 0xFFCBCBD2}
LITE = {"strong": 0xFF101012, "soft": 0xFF4C4C52}


class GlassSkin:
    name, margin, inset, title_px = "glass", 34, 20, 15
    fonts = {"num": ("Segoe UI Variable Text Semibold", "Segoe UI Semibold", "Segoe UI"),
             "en": ("Segoe UI Variable Text", "Segoe UI"),
             "title": ("Segoe UI Variable Display Semibold", "Segoe UI Semibold", "Segoe UI")}

    def __init__(self):
        self.gpu = Renderer()
        self.old = None

    def backdrop(self, canvas, origin, scale, system_dark):
        """canvas 是角落那块屏幕，origin 是它左上角的屏幕坐标。"""
        self.origin = origin
        self.gpu.set_backdrop(canvas.bits, canvas.w, canvas.h)
        px = canvas.pixels()
        w, h = int(min(canvas.w, 330 * scale)), int(min(canvas.h, 210 * scale))
        total = 0
        for j in range(12):
            for i in range(20):
                o = ((canvas.h - h + int((j + .5) * h / 12)) * canvas.w + int((i + .5) * w / 20)) * 4
                total += px[o] * .0722 + px[o + 1] * .7152 + px[o + 2] * .2126
        light = total / 240 / 255
        self.dark = 1.0 if light < .38 else 0.0 if light > .58 else float(system_dark)

    def begin(self, p):
        """刚出现 / 刚换到这个皮肤：从角落里流出来。"""
        ly = p.layout
        self.w = Spring(ly.w if not p.motion else ly.w * .72)
        self.h = Spring(ly.h if not p.motion else p.bar_h())
        self.w.to, self.h.to = float(ly.w), float(ly.h)
        self.lens = Spring(1 if not p.motion else 0, .45, 1, .004)
        self.lens.to = 1.0
        self.tx, self.tw = Spring(0, .36, .74), Spring(0, .36, .82)
        self.ta = Spring(0, .22, 1, .004)
        self.glow = Spring(0, .3, 1, .004)
        self.spot = None
        self.old, self.swap = None, 1.0
        self.aim(p, fresh=True)
        if not p.motion:
            self.ta.snap()
        p.size = (self.w.x, self.h.x)

    def retarget(self, p, before):
        self.w.to, self.h.to = float(p.layout.w), float(p.layout.h)
        if before.items or p.layout.items:
            self.old, self.swap = before, 0.0
        self.aim(p)
        if not p.motion:
            for s in (self.w, self.h, self.tx, self.tw, self.ta):
                s.snap()
            self.swap = 1.0
        p.size = (self.w.x, self.h.x)

    def aim(self, p, fresh=False):
        """选中的胶囊滑到正展开的那一项。"""
        if p.opened:
            x, w = p.layout.buttons[p.opened][:2]
            pad = 4 * p.s
            self.tx.to, self.tw.to = x - pad, w + 2 * pad
            if fresh or self.ta.x < .05:   # 原来没有选中：直接在原地浮现，不从别处飞过来
                self.tx.snap()
                self.tw.snap()
        self.ta.to = 1.0 if p.opened else 0.0

    def animate(self, p, dt, spot):
        moved = [s.step(dt) for s in (self.w, self.h, self.lens, self.tx, self.tw, self.ta)]
        self.glow.to = 1.0 if spot else 0.0
        moved.append(self.glow.step(dt) if p.motion else self.glow.x != self.glow.to)
        if not p.motion:
            self.glow.snap()
        if spot and spot != self.spot:
            self.spot = spot
            moved.append(True)
        if self.swap < 1:
            self.swap = min(1.0, self.swap + dt / .26)
            if self.swap >= 1:
                self.old = None
            moved.append(True)
        p.size = (max(self.w.x, self.w.to * .96), max(self.h.x, p.bar_h() * .97))
        return any(moved)

    def paint(self, p):
        s, m, ly = p.s, p.margin(), p.layout
        _, _, w, h = p.card()
        th = DEEP if self.dark else LITE
        ink = gfx.Canvas(w + 2 * m, h + 2 * m)
        bottom = m + h
        for part, a in ((self.old, 1 - self.swap * 2.6), (ly, (self.swap - .3) / .7)):
            if part and a > 0:
                a = min(1.0, a)
                a = a * a * (3 - 2 * a)
                for i, (txt, f, x, y, tone) in enumerate(part.items):
                    room = min(1.0, (bottom - y - m - 8 * s) / (10 * s))   # 玻璃长到哪，字才浮现到哪
                    if i in part.right:
                        x += w - part.w   # 靠右的字跟着右边缘走，不会被切掉
                    if room > 0:
                        ink.text(txt, f, m + x, bottom - y, gfx.fade(th[tone], a * room))
        p.draw_buttons(ink, m, bottom - p.bar_h() / 2, th)
        stretch = min(abs(self.tx.v) * .018, 16 * s)   # 滑动时像水滴一样拉长、变扁
        th_h = p.bar_h() - 8 * s - stretch * .28
        thumb = (m + self.tx.x - stretch / 2, bottom - p.bar_h() / 2 - th_h / 2, self.tw.x + stretch, th_h)
        spot = self.spot or (0, 0)
        x0, y0 = p.card()[0] - m, p.card()[1] - m
        try:
            return self.gpu.draw(
                ink, (x0 - self.origin[0], y0 - self.origin[1]), (m, m, w, h), min(h / 2, 26 * s), s, self.dark,
                self.lens.x, thumb, max(0.0, min(1.0, self.ta.x)), (spot[0] - x0, spot[1] - y0), self.glow.x)
        finally:
            ink.close()

    def close(self):
        self.gpu.close()
