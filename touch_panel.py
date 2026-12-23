# -*- coding: utf-8 -*-
"""
touch_panel.py — 左下角隐藏小面板：最近一次上锁期间有没有人碰过键盘 / 鼠标。

平时完全不显示，鼠标移到屏幕最左下角才淡入，移开就淡出。
    键盘 / 鼠标图标 + 次数（没人碰过就不出现），点开是时间；灯泡是快捷键说明；调色板换皮肤；EN / 中 切换语言。
皮肤有两套：简约（本文件的 MinimalSkin）和液态玻璃（glass.py）。
由 hotkey_guard.py 在后台线程里启动，不用单独运行。
记录由 input_guard.py 写入，只有次数和时间，不记录按了什么键。

布局原则：
1. 画面只由「数据、语言、皮肤、展开了哪一项」决定，跟之前点过什么无关。
2. 底下一排按钮位置固定，内容在它们上方展开，所以点完鼠标一定还在面板里。
"""
import ctypes
import json
import os
import threading
import time
import winreg
from ctypes import wintypes

import gfx
from lang import get_lang, set_lang, t

TOUCH_PATH = os.path.join(os.path.expanduser("~"), ".input_guard_touches.json")
SKIN_PATH = os.path.join(os.path.expanduser("~"), ".input_guard_skin")
CORNER_PX = 4             # 离左下角多近算「到角落」
IDLE_MS, FRAME_MS = 120, 15
LEAVE_SECONDS = 0.25      # 鼠标不小心滑出去一下，不马上消失
MAX_ROWS = 6              # 时间最多列几行，保持小巧
KINDS = ("keyboard", "mouse")

# 尺寸都是 96 DPI 下的像素，显示时按屏幕缩放
EDGE, RADIUS, SHADOW = 12, 12, 20
BAR_H, PAD, CELL, LINE_H, GAP = 44, 8, 10, 26, 36
ICONS = {"keyboard": "\uE765", "mouse": "\uE962", "tips": "\uEA80", "skin": "\uE790"}
F_ICON, F_ZH = ("Segoe Fluent Icons", "Segoe MDL2 Assets"), ("Microsoft YaHei UI", "Microsoft YaHei")
# 只用黑白灰：strong 重点，soft 平时，faint 分隔线
DARK = {"card": 0xFF1C1C1E, "rim": 0x24FFFFFF, "strong": 0xFFF5F5F7, "soft": 0xFF98989F, "faint": 0x1AFFFFFF, "shadow": 4}
LIGHT = {"card": 0xFFFFFFFF, "rim": 0x12000000, "strong": 0xFF1D1D1F, "soft": 0xFF74747A, "faint": 0x14000000, "shadow": 2}


# ---------------- 数据 ----------------

def load(path=TOUCH_PATH):
    """最近一次上锁期间的记录：{'keyboard': [时间戳...], 'mouse': [...]}。"""
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        return {k: sorted(raw.get(k, [])) for k in KINDS}
    except (OSError, ValueError, TypeError, AttributeError):
        return {k: [] for k in KINDS}


def time_rows(stamps, now=None):
    """[(时间, 次数)]：同一分钟合并，最新的在上面；不是今天的带日期；太多时只列最近几行。"""
    today = time.strftime("%m/%d", time.localtime(now))
    rows = []
    for ts in sorted(stamps, reverse=True):
        day, clock = time.strftime("%m/%d %H:%M", time.localtime(ts)).split()
        label = clock if day == today else day + "  " + clock
        if rows and rows[-1][0] == label:
            rows[-1][1] += 1
        else:
            rows.append([label, 1])
    if len(rows) > MAX_ROWS:
        rows[MAX_ROWS - 1:] = [[t("更早", "Earlier"), sum(n for _, n in rows[MAX_ROWS - 1:])]]
    return [(label, "×%d" % n) for label, n in rows]


def headline(kind, n):
    if kind == "keyboard":
        return t("键盘被按了 %d 次" % n, "Keyboard Pressed %d Time%s" % (n, "" if n == 1 else "s"))
    return t("鼠标被点了 %d 次" % n, "Mouse Clicked %d Time%s" % (n, "" if n == 1 else "s"))


def saved_skin():
    try:
        with open(SKIN_PATH, encoding="utf-8") as f:
            return "glass" if f.read().strip() == "glass" else "minimal"
    except OSError:
        return "minimal"


def save_skin(name):
    try:
        with open(SKIN_PATH, "w", encoding="utf-8") as f:
            f.write(name)
    except OSError:
        pass


# ---------------- 屏幕 ----------------

class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


user32 = ctypes.WinDLL("user32")
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HANDLE
user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
user32.SetTimer.restype = ctypes.c_size_t
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]


def cursor():
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p


def monitor_at(p):
    """(整个屏幕, 去掉任务栏的区域, 缩放倍数)"""
    h = user32.MonitorFromPoint(p, 2)
    mi = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW(h, ctypes.byref(mi))
    dx, dy = wintypes.UINT(96), wintypes.UINT(96)
    try:
        ctypes.windll.shcore.GetDpiForMonitor(wintypes.HANDLE(h), 0, ctypes.byref(dx), ctypes.byref(dy))
    except (OSError, AttributeError):
        pass
    return mi.rcMonitor, mi.rcWork, dx.value / 96


def grab(x, y, w, h):
    """拍下屏幕上的一块。"""
    cv = gfx.Canvas(w, h)
    dc = gfx.user32.GetDC(None)
    gfx.gdi32.BitBlt(cv.dc, 0, 0, w, h, dc, x, y, 0xCC0020)
    gfx.user32.ReleaseDC(None, dc)
    return cv


def in_corner(p, mon):
    return mon.left <= p.x <= mon.left + CORNER_PX and p.y >= mon.bottom - 1 - CORNER_PX


def system_theme():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return LIGHT if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else DARK
    except OSError:
        return DARK


def animations_on():
    on = wintypes.BOOL(True)
    user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)   # 系统里关了动画就不做动画
    return bool(on.value)


# ---------------- 布局 ----------------

class Layout:
    """一个静止画面。y 都从卡片底边往上算，这样卡片长高时按钮不动。"""

    def __init__(self, cv, s, data, opened, tips, skin, can_switch):
        self.opened, self.buttons, self.items, self.right = opened, {}, [], set()   # right：靠右对齐的是哪几项
        zh = get_lang() == "zh"
        self.f_icon = gfx.font(F_ICON, 16 * s)
        f = skin.fonts
        self.f_num = gfx.font(f["num"], 14 * s)
        body = gfx.font(F_ZH if zh else f["en"], (12.5 if zh else 13) * s)
        title = gfx.font(F_ZH if zh else f["title"], (skin.title_px - (.5 if zh else 0)) * s, bold=zh)
        num = gfx.font(f["en"], 13 * s)
        px = lambda v: v * s
        width = lambda txt, f: cv.measure(txt, f)[0]

        # 底下一排按钮
        x = px(PAD)
        for kind in KINDS:
            if data[kind]:
                label = str(len(data[kind]))
                w = px(CELL) + px(16) + px(7) + width(label, self.f_num) + px(CELL)
                self.buttons[kind] = (x, w, ICONS[kind], label)
                x += w
        if self.buttons:
            x += px(5)
            self.split = x
            x += px(6)
        else:
            self.split = None
        for key, w in (("tips", 36), ("skin", 36), ("lang", 40)):
            if key == "skin" and not can_switch:
                continue
            self.buttons[key] = (x, px(w), ICONS.get(key, ""), "")
            x += px(w)
        self.lang_label = ("EN", gfx.font(f["num"], 12.5 * s)) if zh else ("中", gfx.font(F_ZH, 13 * s))
        bar_w = x + px(PAD)

        # 上方展开的内容：左边一列，右边一列靠右
        rows = []
        if opened == "tips":
            rows = [(zh_ if zh else en, body, "strong", keys.replace("+", " + "), num, "soft")
                    for keys, zh_, en in tips]
        elif opened:
            rows = [(headline(opened, len(data[opened])), title, "strong", "", num, "soft")]
            rows += [(a, body if a == t("更早", "Earlier") else num, "soft", b, num, "soft")
                     for a, b in time_rows(data[opened])]
        inner = max([width(r[0], r[1]) + (px(GAP) + width(r[3], r[4]) if r[3] else 0) for r in rows] or [0])
        self.w = int(max(bar_w, inner + 2 * px(skin.inset)) + .999)
        self.h = int(px(BAR_H) + (len(rows) * px(LINE_H) + px(12 + 10) if rows else 0) + .999)
        for i, (a, fa, ca, b, fb, cb) in enumerate(rows):
            y = self.h - px(12) - px(LINE_H) * (i + .5)
            self.items.append((a, fa, px(skin.inset), y, ca))
            if b:
                self.right.add(len(self.items))
                self.items.append((b, fb, self.w - px(skin.inset) - width(b, fb), y, cb))


class MinimalSkin:
    """简约：不透明的小卡片，只有黑白灰。"""
    name, margin, inset, title_px = "minimal", SHADOW, 18, 13.5
    fonts = {"num": ("Segoe UI Semibold", "Segoe UI"), "en": ("Segoe UI",), "title": ("Segoe UI Semibold", "Segoe UI")}

    def begin(self, p):
        self.theme = system_theme()
        p.size, self.grow, self.reveal = (p.layout.w, p.layout.h), None, 1.0

    def retarget(self, p, before):
        if p.motion:
            self.grow = (p.size, 0.0)   # 从现在的大小平滑过渡
        else:
            p.size, self.grow = (p.layout.w, p.layout.h), None

    def animate(self, p, dt, spot):
        if not self.grow:
            return False
        (w0, h0), t = self.grow
        k = min(1.0, t + dt / .2)
        e = 1 - (1 - k) ** 3
        p.size = (w0 + (p.layout.w - w0) * e, h0 + (p.layout.h - h0) * e)
        self.grow, self.reveal = ((w0, h0), k), k * k
        if k >= 1:
            p.size, self.grow, self.reveal = (p.layout.w, p.layout.h), None, 1.0
        return True

    def paint(self, p):
        s, m, th, ly = p.s, p.margin(), self.theme, p.layout
        _, _, w, h = p.card()
        cv = gfx.Canvas(w + 2 * m, h + 2 * m)
        r = RADIUS * s
        for i in range(18):   # 由大到小叠很淡的圆角矩形：越靠外越稀，得到柔和阴影
            d = (m - 4 * s) * (1 - i / 18) ** 2
            cv.round_rect(m - d, m - d + 3 * s, w + 2 * d, h + 2 * d, r + d, th["shadow"] << 24)
        cv.round_rect(m - 1, m - 1, w + 2, h + 2, r + 1, th["rim"])   # 极细的边，在同色背景上也分得清
        cv.round_rect(m, m, w, h, r, th["card"])
        line = max(1, int(s + .25))
        cv.clip(m, m, w, h, r)
        bottom = m + h
        mid = bottom - p.bar_h() / 2
        if h > p.bar_h() + 2:   # 展开内容和按钮之间的细线
            cv.rect(m + 18 * s, int(bottom - p.bar_h()), w - 36 * s, line, th["faint"])
        for txt, f, x, y, tone in ly.items:
            cv.text(txt, f, m + x, bottom - y, gfx.fade(th[tone], self.reveal))
        if ly.split:
            cv.rect(int(m + ly.split), mid - 7 * s, line, 14 * s, th["faint"])
        p.draw_buttons(cv, m, mid, th)
        return cv


class Panel:
    def __init__(self, is_locked, tips=(), path=TOUCH_PATH, log=None):
        self.is_locked, self.tips, self.path = is_locked, tips, path
        self.log = log or (lambda msg: None)
        self.win = gfx.Window(self.click)
        self.scratch = gfx.Canvas(1, 1)   # 只用来量文字
        self.clock = time.monotonic
        self.motion = True
        self.opened = None
        self.shown = False      # 应该显示（淡出过程中已经是 False）
        self.on_screen = False
        self.layout = self.size = None
        self.placed = (0, 0)    # 窗口左上角在屏幕上的位置
        self.alpha = 0.0
        self.glow = {}          # 每个按钮的亮度 0~1
        self.left_at = None
        self.dirty = False
        self.failed = False
        self.minimal, self.glass = MinimalSkin(), None
        self.glass_ok = True    # 这台电脑能不能用玻璃皮肤
        self.back = None        # 面板背后的画面
        self.skin = self.minimal
        if saved_skin() == "glass":
            self.load_glass()

    # ---- 皮肤 ----

    def load_glass(self):
        """第一次用到才启动 Direct3D；用不了就记下来，以后不再显示换肤按钮。"""
        if self.glass is None and self.glass_ok:
            try:
                import glass
                self.glass = glass.GlassSkin()
            except Exception as e:
                self.glass_ok = False
                self.log("这台电脑用不了液态玻璃皮肤，改用简约皮肤：%r" % e)
        return self.glass

    def lose_glass(self):
        """显卡驱动重启之类：丢掉旧的，下次重新来。"""
        old, self.glass, self.skin = self.glass, None, self.minimal
        try:
            old.close()
        except Exception:
            pass

    def wear(self, name):
        self.skin = self.minimal
        if name == "glass" and self.back and self.load_glass():
            cv, origin = self.back
            self.glass.backdrop(cv, origin, self.s, system_theme() is DARK)
            self.skin = self.glass

    def look_behind(self):
        """面板出现之前先拍下它背后的画面。"""
        if self.on_screen and self.back:
            return   # 正在淡出又回来了：屏幕上还有自己，用上次拍的
        if self.back:
            self.back[0].close()
            self.back = None
        if self.glass_ok:
            m = self.mon
            w, h = int(min(m.right - m.left, 900 * self.s)), int(min(m.bottom - m.top, 620 * self.s))
            self.back = grab(m.left, m.bottom - h, w, h), (m.left, m.bottom - h)

    # ---- 状态 ----

    def appear(self, mon, work, scale):
        self.mon, self.work, self.s = mon, work, scale
        self.motion = animations_on()
        self.look_behind()
        self.wear(saved_skin())
        self.opened, self.left_at, self.shown = None, None, True
        self.glow, self.alpha = {}, 0.0
        self.t_last = self.clock()
        self.relayout(first=True)

    def vanish(self, now=False):
        self.shown = False
        if now or not self.motion:
            self.alpha = 0.0
            self.win.hide()
            self.on_screen = False

    def relayout(self, first=False):
        data = load(self.path)
        if self.opened in KINDS and not data[self.opened]:
            self.opened = None
        before = self.layout
        self.layout = Layout(self.scratch, self.s, data, self.opened, self.tips, self.skin, self.glass_ok)
        self.dirty = True
        if first:
            self.skin.begin(self)
        else:
            self.skin.retarget(self, before)

    def toggle(self, key):
        self.opened = None if self.opened == key else key
        self.relayout()

    def switch_skin(self):
        self.wear("minimal" if self.skin is self.glass else "glass")
        save_skin(self.skin.name)
        self.relayout(first=True)

    def click(self, x, y):
        """窗口内坐标。"""
        if not self.shown:
            return
        cx, cy, _, _ = self.card()
        key = self.hit(self.placed[0] + x - cx, self.placed[1] + y - cy)   # 先换成屏幕坐标：窗口可能还是上一帧的大小
        if key == "lang":
            set_lang("en" if get_lang() == "zh" else "zh")
            self.relayout()
        elif key == "skin":
            self.switch_skin()
        elif key:
            self.toggle(key)

    # ---- 位置 ----

    def margin(self):
        return int(self.skin.margin * self.s)

    def bar_h(self):
        return BAR_H * self.s

    def card(self, size=None):
        """卡片在屏幕上的 (x, y, w, h)。"""
        w, h = size or self.size
        e = int(EDGE * self.s)
        return self.work.left + e, self.work.bottom - e - int(h + .5), int(w + .5), int(h + .5)

    def button_box(self, key):
        """按钮在屏幕上的位置，跟卡片多大无关。"""
        x, _, _, _ = self.card()
        bx, bw = self.layout.buttons[key][:2]
        bh = int(BAR_H * self.s)
        return int(x + bx), self.work.bottom - int(EDGE * self.s) - bh, int(bw), bh

    def hit(self, x, y):
        """卡片内坐标 -> 按钮。"""
        h = self.card()[3]
        if h - BAR_H * self.s <= y < h:
            for key, (bx, bw, _, _) in self.layout.buttons.items():
                if bx <= x < bx + bw:
                    return key
        return None

    def inside(self, p):
        """从屏幕左下角到卡片右上角的整块区域，四周多留一点余量。"""
        x, y, w, h = self.card()
        slack = 6 * self.s
        return self.mon.left <= p.x <= x + w + slack and y - slack <= p.y <= self.mon.bottom

    def over(self, p):
        x, y, w, h = self.card()
        return x <= p.x < x + w and y <= p.y < y + h

    # ---- 每一帧 ----

    def tick(self):
        p = cursor()
        if self.shown:
            if self.is_locked():
                self.vanish(now=True)
            elif self.inside(p):
                self.left_at = None
            else:
                self.left_at = self.left_at or self.clock()
                if self.clock() - self.left_at >= LEAVE_SECONDS:
                    self.vanish()
        elif not self.is_locked():
            mon, work, scale = monitor_at(p)
            if in_corner(p, mon):
                self.appear(mon, work, scale)
        elif self.on_screen:
            self.vanish(now=True)
        if self.shown or self.on_screen:
            self.animate(p)

    def animate(self, p):
        now = self.clock()
        dt, self.t_last = max(now - self.t_last, .001), now
        step = (lambda sec: min(1.0, dt / sec)) if self.motion else (lambda sec: 1.0)
        # 淡入淡出
        goal = 1.0 if self.shown else 0.0
        if self.alpha != goal:
            d = step(.14)
            self.alpha = min(goal, self.alpha + d) if goal else max(goal, self.alpha - d)
            self.dirty = True
        over = self.shown and self.over(p)
        if self.skin.animate(self, dt, (p.x, p.y) if over else None):
            self.dirty = True
        # 鼠标所在的按钮慢慢变亮，离开慢慢变暗
        x, y, _, _ = self.card()
        hover = self.hit(p.x - x, p.y - y) if self.shown else None
        for key in self.layout.buttons:
            goal, cur = (1.0 if key in (hover, self.opened) else 0.0), self.glow.get(key, 0.0)
            if cur != goal:
                d = step(.13)
                self.glow[key] = min(goal, cur + d) if goal else max(goal, cur - d)
                self.dirty = True
        if self.dirty:
            self.dirty = False
            cv = self.skin.paint(self)
            x, y, _, _ = self.card()
            self.placed = x - self.margin(), y - self.margin()
            ok = cv.present(self.win.hwnd, *self.placed, 1 - (1 - self.alpha) ** 2)
            cv.close()
            if not ok:
                raise ctypes.WinError()
        if self.shown and not self.on_screen:
            self.on_screen = True
            self.win.show()
        elif not self.shown and self.alpha == 0 and self.on_screen:
            self.on_screen = False
            self.win.hide()

    def draw_buttons(self, cv, m, mid, th):
        s, ly = self.s, self.layout
        for key, (x, bw, icon, label) in ly.buttons.items():
            color = gfx.mix(th["soft"], th["strong"], self.glow.get(key, 0.0))
            if key == "lang":
                txt, f = ly.lang_label
                cv.text(txt, f, m + x + (bw - cv.measure(txt, f)[0]) / 2, mid, color)
            else:
                left = CELL * s
                cv.text(icon, ly.f_icon, m + x + left, mid, color)
                if label:
                    cv.text(label, ly.f_num, m + x + left + 23 * s, mid - .5 * s, color)

    def run(self):
        ms = IDLE_MS
        timer = user32.SetTimer(None, 0, ms, None)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == gfx.WM_TIMER and msg.wParam == timer:
                try:
                    self.tick()
                except Exception as e:
                    glassy = self.skin is self.glass
                    if glassy:
                        self.lose_glass()
                        self.glass_ok = not self.failed   # 第二次还出错就不再用玻璃
                    if not self.failed:   # 同样的错只记一次，别刷屏
                        self.failed = True
                        self.log("警告：左下角面板出错（不影响上锁）：%r" % e)
                    self.vanish(now=True)
                want = FRAME_MS if self.shown or self.on_screen else IDLE_MS
                if want != ms:
                    ms = want
                    user32.KillTimer(None, ctypes.c_size_t(timer))
                    timer = user32.SetTimer(None, 0, ms, None)
            else:
                user32.DispatchMessageW(ctypes.byref(msg))


def sharp_on_hidpi():
    try:
        user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        for ctx in (-4, -3, -2):   # 高分屏和多显示器上都清晰
            if user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(ctx)):
                break
    except AttributeError:
        pass


def start(is_locked, tips, log):
    def _run():
        try:
            sharp_on_hidpi()
            Panel(is_locked, tips, log=log).run()
        except Exception as e:  # 面板坏了不能影响上锁
            log("警告：左下角面板启动失败（不影响上锁）：%r" % e)
    threading.Thread(target=_run, daemon=True).start()
