# -*- coding: utf-8 -*-
"""
macos.py — 用系统自带的 ctypes 直接调用 macOS，不需要任何第三方包。

只放「怎么叫到系统功能」：Objective-C、定时器、事件拦截、全局热键、权限检查。
"""
import collections
import ctypes as C
import platform

from core import log

P = C.c_void_p
_FW = "/System/Library/Frameworks/%s.framework/%s"
objc = C.CDLL("/usr/lib/libobjc.A.dylib")
AX = C.CDLL(_FW % ("ApplicationServices", "ApplicationServices"))
CF = C.CDLL(_FW % ("CoreFoundation", "CoreFoundation"))
CARBON = C.CDLL(_FW % ("Carbon", "Carbon"))
APPKIT = C.CDLL(_FW % ("AppKit", "AppKit"))


class Point(C.Structure):
    _fields_ = [("x", C.c_double), ("y", C.c_double)]


class Size(C.Structure):
    _fields_ = [("w", C.c_double), ("h", C.c_double)]


class Rect(C.Structure):
    _fields_ = [("x", C.c_double), ("y", C.c_double), ("w", C.c_double), ("h", C.c_double)]


def sig(lib, name, ret, *args):
    f = getattr(lib, name)
    f.restype, f.argtypes = ret, args
    return f


# ---------------- Objective-C ----------------

_get_class = sig(objc, "objc_getClass", P, C.c_char_p)
_get_sel = sig(objc, "sel_registerName", P, C.c_char_p)
_pool_push = sig(objc, "objc_autoreleasePoolPush", P)
_pool_pop = sig(objc, "objc_autoreleasePoolPop", None, P)
_INTEL = platform.machine() == "x86_64"
_send_fns = {}


def _ctype(a):
    if isinstance(a, bool):
        return C.c_bool
    if isinstance(a, float):
        return C.c_double
    if isinstance(a, C.Structure):
        return type(a)
    if isinstance(a, bytes):
        return C.c_char_p
    return C.c_long if isinstance(a, int) else P


def cls(name):
    return _get_class(name.encode())


def send(obj, selector, *args, ret=P):
    """[obj selector:args]。小数一定要传 float，整数和对象传 int。"""
    if isinstance(obj, str):
        obj = cls(obj)
    types = tuple(_ctype(a) for a in args)
    fn = _send_fns.get((ret, types))
    if fn is None:
        big = _INTEL and isinstance(ret, type) and issubclass(ret, C.Structure) and C.sizeof(ret) > 16
        name = "objc_msgSend_stret" if big else "objc_msgSend"
        fn = _send_fns[(ret, types)] = C.CFUNCTYPE(ret, P, P, *types)((name, objc))
    return fn(obj, _get_sel(selector.encode()), *args)


def responds(obj, selector):
    return send(obj, "respondsToSelector:", _get_sel(selector.encode()), ret=C.c_bool)


def nsstr(text):
    return send("NSString", "stringWithUTF8String:", text.encode("utf-8"))


def pystr(obj):
    return (send(obj, "UTF8String", ret=C.c_char_p) or b"").decode("utf-8") if obj else ""


def nsdict(pairs):
    d = send("NSMutableDictionary", "dictionary")
    for key, value in pairs:
        send(d, "setObject:forKey:", value, nsstr(key))
    return d


_kept = []   # 系统会一直回调的函数，不能被垃圾回收


def make_class(name, parent, methods):
    """methods: [(selector, 返回类型, 参数类型列表, objc 类型编码, 函数)]"""
    pair = sig(objc, "objc_allocateClassPair", P, P, C.c_char_p, C.c_size_t)(cls(parent), name.encode(), 0)
    add = sig(objc, "class_addMethod", C.c_bool, P, P, P, C.c_char_p)
    for selector, ret, args, enc, fn in methods:
        imp = C.CFUNCTYPE(ret, P, P, *args)(fn)
        _kept.append(imp)
        add(pair, _get_sel(selector.encode()), C.cast(imp, P), enc)
    sig(objc, "objc_registerClassPair", None, P)(pair)
    return pair


# ---------------- 定时器（都在主线程） ----------------

_release = sig(CF, "CFRelease", None, P)
_loop = sig(CF, "CFRunLoopGetMain", P)
_common = P.in_dll(CF, "kCFRunLoopCommonModes")
_now = sig(CF, "CFAbsoluteTimeGetCurrent", C.c_double)
_TIMER_FN = C.CFUNCTYPE(None, P, P)
_timer_new = sig(CF, "CFRunLoopTimerCreate", P, P, C.c_double, C.c_double, C.c_ulong, C.c_long, _TIMER_FN, P)
_timer_add = sig(CF, "CFRunLoopAddTimer", None, P, P, P)
_timer_stop = sig(CF, "CFRunLoopTimerInvalidate", None, P)


_stopped = collections.deque(maxlen=50)


class Timer:
    _live = set()

    def __init__(self, seconds, fn, repeat=True):
        self.fn, self.repeat, self.failed = fn, repeat, None
        self._cb = _TIMER_FN(self._fire)
        self._ref = _timer_new(None, _now() + seconds, seconds if repeat else 0, 0, 0, self._cb, None)
        _timer_add(_loop(), self._ref, _common)
        Timer._live.add(self)

    def _fire(self, *_):
        pool = _pool_push()
        try:
            if not self.repeat:
                self.stop()
            self.fn()
        except Exception as e:
            if repr(e) != self.failed:   # 同样的错只记一次，别刷屏
                self.failed = repr(e)
                log("警告：%s 出错：%r" % (getattr(self.fn, "__qualname__", self.fn), e))
        finally:
            _pool_pop(pool)

    def stop(self):
        if self._ref:
            _timer_stop(self._ref)
            _release(self._ref)
            self._ref = None
            _stopped.append(self)   # 可能正在自己的回调里，晚一点再放手
        Timer._live.discard(self)


# ---------------- 键盘鼠标事件 ----------------

KEY_DOWN, KEY_UP, FLAGS = 10, 11, 12
MOUSE_DOWN = (1, 3, 25)
MOVES = (5, 6, 7, 27)
POINTER = (1, 2, 3, 4, 5, 6, 7, 25, 26, 27)   # 会改变光标位置的事件
# 鼠标、键盘、多媒体键、滚轮、数位板、触控板手势
INPUT_TYPES = (1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 14, 18, 19, 20, 22, 23, 24, 25, 26, 27, 29, 30, 31, 32, 34)
TAP_OFF = (0xFFFFFFFE, 0xFFFFFFFF)   # 系统嫌慢或出于保护，把拦截停掉了
F_KEYCODE, F_PID, F_TAG = 9, 41, 42

_TAP_FN = C.CFUNCTYPE(P, P, C.c_uint32, P, P)
_tap_new = sig(AX, "CGEventTapCreate", P, C.c_uint32, C.c_uint32, C.c_uint32, C.c_uint64, _TAP_FN, P)
_tap_enable = sig(AX, "CGEventTapEnable", None, P, C.c_bool)
_tap_on = sig(AX, "CGEventTapIsEnabled", C.c_bool, P)
_port_source = sig(CF, "CFMachPortCreateRunLoopSource", P, P, P, C.c_long)
_port_stop = sig(CF, "CFMachPortInvalidate", None, P)
_source_add = sig(CF, "CFRunLoopAddSource", None, P, P, P)
_source_del = sig(CF, "CFRunLoopRemoveSource", None, P, P, P)
event_field = sig(AX, "CGEventGetIntegerValueField", C.c_int64, P, C.c_uint32)
event_flags = sig(AX, "CGEventGetFlags", C.c_uint64, P)
_event_text = sig(AX, "CGEventKeyboardGetUnicodeString", None, P, C.c_ulong, C.POINTER(C.c_ulong), C.POINTER(C.c_uint16))
_event_new = sig(AX, "CGEventCreate", P, P)
_event_pos = sig(AX, "CGEventGetLocation", Point, P)
key_event = sig(AX, "CGEventCreateKeyboardEvent", P, P, C.c_uint16, C.c_bool)
_set_flags = sig(AX, "CGEventSetFlags", None, P, C.c_uint64)
post_event = sig(AX, "CGEventPost", None, C.c_uint32, P)
_key_state = sig(AX, "CGEventSourceKeyState", C.c_bool, C.c_int32, C.c_uint16)
_button_state = sig(AX, "CGEventSourceButtonState", C.c_bool, C.c_int32, C.c_uint32)
warp_cursor = sig(AX, "CGWarpMouseCursorPosition", C.c_int32, Point)


def physical(ev):
    """实体键鼠的事件没有「是哪个程序发的」；程序注入的会带上那个程序的编号。"""
    return event_field(ev, F_PID) == 0


class Tap:
    """fn(type, event) 返回 True 就吞掉（只有 block=True 时有效）。"""

    def __init__(self, fn, block):
        self.fn, self.block = fn, block
        self._cb = _TAP_FN(self._on)
        self.port = self.source = None

    def _on(self, proxy, kind, ev, _):
        try:
            if kind in TAP_OFF:
                if self.port:
                    _tap_enable(self.port, True)
            elif self.fn(kind, ev) and self.block:
                return None
        except Exception:   # 出错一律放行，不能把人困住
            pass
        return ev

    def start(self):
        mask = 0
        for i in INPUT_TYPES:
            mask |= 1 << i
        self.port = _tap_new(0, 0, 0 if self.block else 1, mask, self._cb, None)
        if not self.port:
            return False
        self.source = _port_source(None, self.port, 0)
        _source_add(_loop(), self.source, _common)
        return True

    def alive(self):
        """被系统停掉就重新打开；打不开返回 False。"""
        if self.port and not _tap_on(self.port):
            _tap_enable(self.port, True)
        return bool(self.port) and _tap_on(self.port)

    def stop(self):
        if self.port:
            _tap_enable(self.port, False)
            _source_del(_loop(), self.source, _common)
            _port_stop(self.port)
            _release(self.source)
            _release(self.port)
            self.port = self.source = None


# 美式键盘上的键码，其它布局认不出字母时用位置代替
US_KEYS = {c: k for k, c in {
    0: "a", 1: "s", 2: "d", 3: "f", 4: "h", 5: "g", 6: "z", 7: "x", 8: "c", 9: "v", 11: "b", 12: "q", 13: "w",
    14: "e", 15: "r", 16: "y", 17: "t", 18: "1", 19: "2", 20: "3", 21: "4", 22: "6", 23: "5", 25: "9", 26: "7",
    28: "8", 29: "0", 31: "o", 32: "u", 34: "i", 35: "p", 37: "l", 38: "j", 40: "k", 45: "n", 46: "m"}.items()}
_BY_CODE = {k: c for c, k in US_KEYS.items()}
_BY_CODE.update({82: "0", 83: "1", 84: "2", 85: "3", 86: "4", 87: "5", 88: "6", 89: "7", 91: "8", 92: "9"})   # 小键盘
NAMED_KEYS = {"space": 49, "home": 115, "end": 119, "pageup": 116, "pagedown": 121, "delete": 51}
F_KEYS = dict(zip(range(1, 21), (122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111, 105, 107, 113, 106, 64, 79, 80, 90)))
MODIFIERS = {59: 0x40000, 62: 0x40000, 58: 0x80000, 61: 0x80000, 56: 0x20000, 60: 0x20000, 55: 0x100000, 54: 0x100000}
CAPS_LOCK = 57


def event_char(ev):
    """这个键对应的小写字母 / 数字，其它返回 None。"""
    n, buf = C.c_ulong(0), (C.c_uint16 * 4)()
    _event_text(ev, 4, C.byref(n), buf)
    c = chr(buf[0]).lower() if n.value == 1 else ""
    if c and c.isascii() and c.isalnum():
        return c
    return _BY_CODE.get(event_field(ev, F_KEYCODE))


def key_code_of(char):
    """字母在当前键盘布局上是哪个键（法语、德语键盘位置不同）。"""
    for code in sorted(_BY_CODE):
        if code > 50:
            break
        ev = key_event(None, code, True)
        _set_flags(ev, 0)
        n, buf = C.c_ulong(0), (C.c_uint16 * 4)()
        _event_text(ev, 4, C.byref(n), buf)
        _release(ev)
        if n.value == 1 and chr(buf[0]).lower() == char:
            return code
    return US_KEYS[char]


def event_position(ev):
    return _event_pos(ev)


def cursor_at():
    ev = _event_new(None)
    p = _event_pos(ev)
    _release(ev)
    return p


def modifiers_down():
    return [k for k in MODIFIERS if _key_state(0, k)]


def buttons_down():
    return any(_button_state(0, b) for b in range(3))


def release_key(code):
    ev = key_event(None, code, False)
    _set_flags(ev, 0)
    post_event(0, ev)
    _release(ev)


# ---------------- 全局热键 ----------------

class _HotKeyID(C.Structure):
    _fields_ = [("sig", C.c_uint32), ("id", C.c_uint32)]


class _EventType(C.Structure):
    _fields_ = [("cls", C.c_uint32), ("kind", C.c_uint32)]


_HK_FN = C.CFUNCTYPE(C.c_int32, P, P, P)
_target = sig(CARBON, "GetApplicationEventTarget", P)
_hk_handler = sig(CARBON, "InstallEventHandler", C.c_int32, P, _HK_FN, C.c_ulong, C.POINTER(_EventType), P, P)
_hk_add = sig(CARBON, "RegisterEventHotKey", C.c_int32, C.c_uint32, C.c_uint32, _HotKeyID, P, C.c_uint32, C.POINTER(P))
_hk_param = sig(CARBON, "GetEventParameter", C.c_int32, P, C.c_uint32, C.c_uint32, P, C.c_ulong, P, P)
MOD_BITS = {"cmd": 0x100, "shift": 0x200, "alt": 0x800, "ctrl": 0x1000}


class HotKeys:
    def __init__(self):
        self.actions = {}
        self._cb = _HK_FN(self._on)
        _hk_handler(_target(), self._cb, 1, C.byref(_EventType(0x6B657962, 5)), None, None)   # 'keyb'，按下

    def _on(self, _next, ev, _user):
        try:
            hk = _HotKeyID()
            _hk_param(ev, 0x2D2D2D2D, 0x686B6964, None, C.sizeof(hk), None, C.byref(hk))      # '----' 'hkid'
            self.actions[hk.id]()
        except Exception as e:
            log("警告：热键处理出错：%r" % e)
        return 0

    def add(self, mods, code, action):
        """返回错误码，0 表示成功。"""
        bits = 0
        for m in mods:
            bits |= MOD_BITS[m]
        n = len(self.actions) + 1
        err = _hk_add(code, bits, _HotKeyID(0x49475244, n), _target(), 0, C.byref(P()))
        if not err:
            self.actions[n] = action
        return err


# ---------------- 系统状态 ----------------

_trusted = sig(AX, "AXIsProcessTrusted", C.c_bool)
_trusted_ask = sig(AX, "AXIsProcessTrustedWithOptions", C.c_bool, P)
secure_input = sig(CARBON, "IsSecureEventInputEnabled", C.c_bool)
_session = sig(AX, "CGSessionCopyCurrentDictionary", P)
beep = sig(APPKIT, "NSBeep", None)


def allowed(ask=False):
    """有没有「辅助功能」权限；ask=True 会让系统弹出提示并把 Python 加进列表。"""
    if ask:
        return _trusted_ask(nsdict([("AXTrustedCheckOptionPrompt", send("NSNumber", "numberWithBool:", True))]))
    return _trusted()


def screen_locked():
    """Mac 自己的锁屏画面，或者切到了别的用户。"""
    d = _session()
    if not d:
        return True
    try:
        def flag(key, default):
            v = send(d, "objectForKey:", nsstr(key))
            return send(v, "boolValue", ret=C.c_bool) if v else default
        return flag("CGSSessionScreenIsLocked", False) or not flag("kCGSSessionOnConsoleKey", True)
    finally:
        _release(d)


def app():
    # 不出现在程序坞：要在 NSApplication 建立之前说，否则 Python 图标会闪一下
    send(send(send("NSBundle", "mainBundle"), "infoDictionary"), "setObject:forKey:", nsstr("1"), nsstr("LSUIElement"), ret=None)
    a = send("NSApplication", "sharedApplication")
    send(a, "setActivationPolicy:", 1)
    return a

