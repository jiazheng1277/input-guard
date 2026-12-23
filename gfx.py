# -*- coding: utf-8 -*-
"""
gfx.py — 左下角面板的画布：半透明、抗锯齿的无边框小窗口，只用 Windows 自带的 GDI+，不需要任何第三方包。

每一帧先画在内存里，再用 UpdateLayeredWindow 一次性更新「内容 + 位置 + 大小」，
所以不会闪，也不会出现大小变了、位置没跟上的情况。
"""
import ctypes
from ctypes import wintypes as wt

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32")
kernel32 = ctypes.WinDLL("kernel32")
gp = ctypes.WinDLL("gdiplus")
P, F, I, U = ctypes.c_void_p, ctypes.c_float, ctypes.c_int, ctypes.c_uint
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

WM_MOUSEACTIVATE, WM_LBUTTONDOWN, WM_LBUTTONDBLCLK, WM_TIMER = 0x21, 0x201, 0x203, 0x113
EX_STYLE = 0x80000 | 0x8 | 0x80 | 0x8000000   # LAYERED | TOPMOST | TOOLWINDOW | NOACTIVATE


class RectF(ctypes.Structure):
    _fields_ = [("x", F), ("y", F), ("w", F), ("h", F)]


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", U), ("proc", WNDPROC), ("a", I), ("b", I), ("inst", P), ("icon", P),
                ("cursor", P), ("brush", P), ("menu", wt.LPCWSTR), ("name", wt.LPCWSTR)]


class BLEND(ctypes.Structure):
    _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("alpha", ctypes.c_ubyte), ("fmt", ctypes.c_ubyte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("w", wt.LONG), ("h", wt.LONG), ("planes", wt.WORD), ("bpp", wt.WORD),
                ("comp", wt.DWORD), ("img", wt.DWORD), ("xp", wt.LONG), ("yp", wt.LONG),
                ("used", wt.DWORD), ("imp", wt.DWORD)]


class STARTUP(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("cb", P), ("a", wt.BOOL), ("b", wt.BOOL)]


def _sig(dll, name, args, res=I):
    f = getattr(dll, name)
    f.argtypes, f.restype = args, res


for _n, _a, _r in (
        ("RegisterClassW", [P], wt.ATOM), ("LoadCursorW", [P, P], P),
        ("CreateWindowExW", [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, I, I, I, I, P, P, P, P], wt.HWND),
        ("DefWindowProcW", [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM], LRESULT),
        ("ShowWindow", [wt.HWND, I], I), ("SetWindowPos", [wt.HWND, P, I, I, I, I, U], I),
        ("GetDC", [P], P), ("ReleaseDC", [P, P], I), ("DestroyWindow", [wt.HWND], I),
        ("UpdateLayeredWindow", [wt.HWND, P, P, P, P, P, wt.DWORD, P, wt.DWORD], I)):
    _sig(user32, _n, _a, _r)
for _n, _a, _r in (("CreateCompatibleDC", [P], P), ("CreateDIBSection", [P, P, U, P, P, wt.DWORD], P),
                   ("BitBlt", [P, I, I, I, I, P, I, I, wt.DWORD], I), ("SelectObject", [P, P], P), ("DeleteObject", [P], I), ("DeleteDC", [P], I)):
    _sig(gdi32, _n, _a, _r)
_sig(kernel32, "GetModuleHandleW", [wt.LPCWSTR], P)
for _n, _a in (
        ("GdiplusStartup", [P, P, P]), ("GdipCreateBitmapFromScan0", [I, I, I, I, P, P]),
        ("GdipGetImageGraphicsContext", [P, P]), ("GdipDeleteGraphics", [P]), ("GdipDisposeImage", [P]),
        ("GdipSetSmoothingMode", [P, I]), ("GdipSetTextRenderingHint", [P, I]), ("GdipSetPixelOffsetMode", [P, I]),
        ("GdipCreateSolidFill", [ctypes.c_uint32, P]), ("GdipDeleteBrush", [P]),
        ("GdipCreatePath", [I, P]), ("GdipDeletePath", [P]), ("GdipAddPathArc", [P, F, F, F, F, F, F]),
        ("GdipClosePathFigure", [P]), ("GdipFillPath", [P, P, P]), ("GdipFillRectangle", [P, P, F, F, F, F]),
        ("GdipSetClipPath", [P, P, I]), ("GdipResetClip", [P]), ("GdipFlush", [P, I]),
        ("GdipCreateFontFamilyFromName", [wt.LPCWSTR, P, P]), ("GdipGetGenericFontFamilySansSerif", [P]),
        ("GdipCreateFont", [P, F, I, I, P]), ("GdipStringFormatGetGenericTypographic", [P]),
        ("GdipCloneStringFormat", [P, P]), ("GdipSetStringFormatFlags", [P, I]),
        ("GdipMeasureString", [P, wt.LPCWSTR, I, P, P, P, P, P, P]),
        ("GdipDrawString", [P, wt.LPCWSTR, I, P, P, P, P])):
    _sig(gp, _n, _a)


def _new(func, *args):
    out = P()
    status = func(*args, ctypes.byref(out))
    if status:
        raise OSError("%s: GDI+ %d" % (func.__name__, status))
    return out


_token = ctypes.c_size_t()
gp.GdiplusStartup(ctypes.byref(_token), ctypes.byref(STARTUP(1, None, False, False)), None)
_format = _new(gp.GdipCloneStringFormat, _new(gp.GdipStringFormatGetGenericTypographic))
gp.GdipSetStringFormatFlags(_format, 0x800 | 0x1000 | 0x4000)   # 量尾部空格 | 不换行 | 不裁切
_fonts = {}


def font(families, px, bold=False):
    """families 依次尝试，都没有就用系统默认无衬线字体。"""
    key = (families, round(px, 2), bold)
    if key not in _fonts:
        fam = P()
        for name in families:
            if gp.GdipCreateFontFamilyFromName(name, None, ctypes.byref(fam)) == 0:
                break
        else:
            gp.GdipGetGenericFontFamilySansSerif(ctypes.byref(fam))
        _fonts[key] = _new(gp.GdipCreateFont, fam, px, 1 if bold else 0, 2)
    return _fonts[key]


def fade(color, alpha):
    """color 是 0xAARRGGBB，透明度再乘 alpha（0~1）。"""
    return int((color >> 24) * max(0.0, min(1.0, alpha)) + .5) << 24 | color & 0xFFFFFF


def mix(a, b, k):
    out = 0
    for s in (24, 16, 8, 0):
        x, y = a >> s & 255, b >> s & 255
        out |= int(x + (y - x) * k + .5) << s
    return out


class Canvas:
    """一帧画面。画完 present() 到窗口，再 close()。"""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.dc = gdi32.CreateCompatibleDC(None)
        bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32)
        self.bits = P()
        self.dib = gdi32.CreateDIBSection(self.dc, ctypes.byref(bi), 0, ctypes.byref(self.bits), None, 0)
        self.old = gdi32.SelectObject(self.dc, self.dib)
        self.img = _new(gp.GdipCreateBitmapFromScan0, w, h, w * 4, 0xE200B, self.bits)  # 预乘 ARGB
        self.g = _new(gp.GdipGetImageGraphicsContext, self.img)
        gp.GdipSetSmoothingMode(self.g, 4)
        gp.GdipSetPixelOffsetMode(self.g, 4)
        gp.GdipSetTextRenderingHint(self.g, 4)

    def _path(self, x, y, w, h, r):
        p, d = _new(gp.GdipCreatePath, 0), 2 * r
        for ax, ay, start in ((x, y, 180), (x + w - d, y, 270), (x + w - d, y + h - d, 0), (x, y + h - d, 90)):
            gp.GdipAddPathArc(p, ax, ay, d, d, start, 90)
        gp.GdipClosePathFigure(p)
        return p

    def round_rect(self, x, y, w, h, r, color):
        b, p = _new(gp.GdipCreateSolidFill, color), self._path(x, y, w, h, r)
        gp.GdipFillPath(self.g, b, p)
        gp.GdipDeletePath(p)
        gp.GdipDeleteBrush(b)

    def rect(self, x, y, w, h, color):
        b = _new(gp.GdipCreateSolidFill, color)
        gp.GdipFillRectangle(self.g, b, x, y, w, h)
        gp.GdipDeleteBrush(b)

    def clip(self, x, y, w, h, r):
        p = self._path(x, y, w, h, r)
        gp.GdipSetClipPath(self.g, p, 0)
        gp.GdipDeletePath(p)

    def measure(self, s, fnt):
        box = RectF()
        gp.GdipMeasureString(self.g, s, len(s), fnt, ctypes.byref(RectF(0, 0, 9999, 9999)), _format,
                             ctypes.byref(box), None, None)
        return box.w, box.h

    def text(self, s, fnt, x, cy, color):
        """x 是左边，cy 是垂直中线。"""
        _, h = self.measure(s, fnt)
        b = _new(gp.GdipCreateSolidFill, color)
        gp.GdipDrawString(self.g, s, len(s), fnt, ctypes.byref(RectF(x, cy - h / 2, 9999, 9999)), _format, b)
        gp.GdipDeleteBrush(b)

    def pixels(self):
        gp.GdipFlush(self.g, 1)
        return ctypes.string_at(self.bits, self.w * self.h * 4)

    def present(self, hwnd, x, y, alpha):
        gp.GdipFlush(self.g, 1)
        blend = BLEND(0, 0, int(max(0, min(1, alpha)) * 255 + .5), 1)
        return user32.UpdateLayeredWindow(
            hwnd, None, ctypes.byref(wt.POINT(x, y)), ctypes.byref(wt.SIZE(self.w, self.h)), self.dc,
            ctypes.byref(wt.POINT(0, 0)), 0, ctypes.byref(blend), 2)

    def close(self):
        gp.GdipDeleteGraphics(self.g)
        gp.GdipDisposeImage(self.img)
        gdi32.SelectObject(self.dc, self.old)
        gdi32.DeleteObject(self.dib)
        gdi32.DeleteDC(self.dc)


class Window:
    """不抢焦点、不进任务栏的置顶小窗口。on_click(x, y) 收到的是窗口内坐标。"""

    def __init__(self, on_click):
        self.on_click = on_click
        self._proc = WNDPROC(self._wndproc)   # 必须留着引用
        inst = kernel32.GetModuleHandleW(None)
        name = "InputGuardPanel%d" % id(self)
        self._cls = WNDCLASS(0, self._proc, 0, 0, inst, None, user32.LoadCursorW(None, P(32512)), None, None, name)
        user32.RegisterClassW(ctypes.byref(self._cls))
        self.hwnd = user32.CreateWindowExW(EX_STYLE, name, "", 0x80000000, 0, 0, 1, 1, None, None, inst, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())

    def _wndproc(self, hwnd, msg, wp, lp):
        if msg == WM_MOUSEACTIVATE:
            return 3   # 点了也不抢当前窗口的焦点
        if msg in (WM_LBUTTONDOWN, WM_LBUTTONDBLCLK):
            self.on_click(ctypes.c_short(lp & 0xFFFF).value, ctypes.c_short(lp >> 16 & 0xFFFF).value)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def show(self):
        user32.ShowWindow(self.hwnd, 8)
        user32.SetWindowPos(self.hwnd, P(-1), 0, 0, 0, 0, 0x13)   # 置顶，不动位置、大小、焦点

    def hide(self):
        user32.ShowWindow(self.hwnd, 0)
