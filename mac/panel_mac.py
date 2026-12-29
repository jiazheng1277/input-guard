# -*- coding: utf-8 -*-
"""
panel_mac.py — Mac 版左下角隐藏小面板，内容和操作跟 Windows 版一样。

两套皮肤：液态玻璃用系统自带的（macOS 26 起是 NSGlassEffectView，更早的用系统毛玻璃），不拍屏幕；简约是不透明的小卡片。
布局原则同 touch_panel.py：底下一排按钮位置固定，内容在上方展开。
最左边是锁：红色 = 锁着；开着的锁 = 没锁，点一下就锁。锁着时只有远程连进来的人叫得出面板，鼠标停几秒它就自己消失。
"""
import ctypes as C
import os
import time

import core
from core import KINDS, TOUCH_PATH, headline, load_touches, log, time_rows
from lang import get_lang, set_lang
from macos import P, Point, Rect, Size, Timer, cls, make_class, nsdict, nsstr, pystr, send

SKIN_PATH = os.path.join(core.HOME, ".input_guard_skin")
CORNER, EDGE, IDLE, FRAME, LEAVE = 10, 12, .12, 1 / 60, .25
LOCKED_SECONDS = 4        # 锁着时鼠标停多久就消失
JUST_MOVED = .3           # 收到移动时光标位置可能还没更新，多看一会儿
BAR_H, PAD, CELL, ICON_W, LINE_H, GAP, INSET = 44, 8, 10, 20, 26, 36, 18
ICONS = {"keyboard": "keyboard", "mouse": "computermouse", "tips": "lightbulb", "skin": "paintpalette"}
LOCK_ICONS, RED = {True: "lock.fill", False: "lock.open"}, ((1.0, .27, .23), 1.0)   # 锁着 / 没锁
RADIUS = {"glass": 22.0, "minimal": 12.0}
# strong 重点，soft 平时，faint 分隔线；(灰度, 不透明度)
COLORS = {("minimal", True): {"card": (.11, 1), "strong": (.96, 1), "soft": (.61, 1), "faint": (1, .10)},
          ("minimal", False): {"card": (1, 1), "strong": (.12, 1), "soft": (.44, 1), "faint": (0, .08)},
          ("glass", True): {"strong": (1, 1), "soft": (1, .72), "faint": (1, .16)},
          ("glass", False): {"strong": (0, .92), "soft": (0, .66), "faint": (0, .12)}}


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


def rgba(color, alpha):
    """color 是一个灰度，或者 (红, 绿, 蓝)。"""
    rgb = color if isinstance(color, tuple) else (color,) * 3
    return send("NSColor", "colorWithSRGBRed:green:blue:alpha:", *[float(v) for v in (*rgb, alpha)])


def font(size, weight=0.0, digits=False):
    name = "monospacedDigitSystemFontOfSize:weight:" if digits else "systemFontOfSize:weight:"
    return send(send("NSFont", name, float(size), float(weight)), "retain")


def styled(text, f, color=None):
    s = send("NSAttributedString", "alloc")
    pairs = [("NSFont", f)] + ([("NSColor", color)] if color else [])
    return send(send(s, "initWithString:attributes:", nsstr(text), nsdict(pairs)), "autorelease")


def measure(text, f):
    return send(styled(text, f), "size", ret=Size)


def fill(x, y, w, h, color, radius=0.0):
    send(color, "setFill", ret=None)
    r = Rect(x, y, w, h)
    send(send("NSBezierPath", "bezierPathWithRoundedRect:xRadius:yRadius:", r, float(radius), float(radius)), "fill", ret=None)


class Fonts:
    def __init__(self):
        self.count, self.num = font(14, .3, True), font(13, 0, True)
        self.body, self.title, self.lang = font(13), font(13.5, .3), font(12.5, .3)


class Layout:
    """一个静止画面。y 从卡片底边往上算，这样卡片长高时按钮不动。"""

    def __init__(self, fonts, data, opened, tips, locked=False):
        zh = get_lang() == "zh"
        self.items, self.split, self.locked = [], None, locked
        self.buttons = {"lock": (PAD, 38, LOCK_ICONS[locked], "")}   # 永远在最左边，上锁前后不挪位置
        x = PAD + 38
        for kind in KINDS:
            if data[kind]:
                label = str(len(data[kind]))
                w = CELL + ICON_W + 6 + measure(label, fonts.count).w + CELL
                self.buttons[kind] = (x, w, ICONS[kind], label)
                x += w
        if len(self.buttons) > 1:
            self.split = x + 5
            x += 11
        for key, w in (("tips", 38), ("skin", 38), ("lang", 40)):
            self.buttons[key] = (x, w, ICONS.get(key), "")
            x += w
        self.lang_label = "EN" if zh else "中"
        rows = []
        if opened == "tips":
            rows = [(z if zh else e, fonts.body, "strong", keys, fonts.num, "soft") for keys, z, e in tips]
        elif opened:
            rows = [(headline(opened, len(data[opened])), fonts.title, "strong", "", fonts.num, "soft")]
            rows += [(a, fonts.num, "soft", b, fonts.num, "soft") for a, b in time_rows(data[opened])]
        width = lambda s, f: measure(s, f).w if s else 0
        inner = max([width(r[0], r[1]) + (GAP + width(r[3], r[4]) if r[3] else 0) for r in rows] or [0])
        self.w = int(max(x + PAD, inner + 2 * INSET) + .999)
        self.h = BAR_H + (len(rows) * LINE_H + 22 if rows else 0)
        for i, (a, fa, ca, b, fb, cb) in enumerate(rows):
            y = self.h - 12 - LINE_H * (i + .5)
            self.items.append((a, fa, INSET, y, ca))
            if b:
                self.items.append((b, fb, self.w - INSET - width(b, fb), y, cb))


class Panel:
    _view_class = None

    def __init__(self, is_locked, tips=(), path=None, lock=lambda: None, remote_moves=lambda: 0):
        self.lock, self.remote_moves = lock, remote_moves   # remote_moves：锁着时程序动过几次光标
        self.locked, self.moves, self.moved_at = False, 0, 0.0
        self.is_locked, self.tips, self.path = is_locked, tips, path or TOUCH_PATH
        self.fonts = Fonts()
        self.opened, self.shown, self.on_screen, self.left_at = None, False, False, None
        self.alpha, self.glow, self.layout = 0.0, {}, None
        self.size, self.grow, self.reveal = (1, 1), None, 1.0
        self.icon_cache = {}
        self.shadow_in = 0
        self.clicks = []
        if Panel._view_class is None:
            Panel._view_class = make_class("InputGuardPanelView", "NSView", [
                ("drawRect:", None, [], b"v@:{CGRect={CGPoint=dd}{CGSize=dd}}", lambda s, c: Panel.current.draw()),
                ("mouseDown:", None, [P], b"v@:@", lambda s, c, e: Panel.current.press(e)),
                ("acceptsFirstMouse:", C.c_bool, [P], b"c@:@", lambda s, c, e: True)])
        Panel.current = self
        win = send(send("NSPanel", "alloc"), "initWithContentRect:styleMask:backing:defer:",
                   Rect(0, 0, 10, 10), 1 << 7, 2, False)   # 无边框，点它不会抢走焦点
        send(win, "setLevel:", 25, ret=None)
        send(win, "setCollectionBehavior:", 1 | 16 | 64 | 256, ret=None)
        send(win, "setOpaque:", False, ret=None)
        send(win, "setBackgroundColor:", send("NSColor", "clearColor"), ret=None)
        send(win, "setHasShadow:", True, ret=None)
        send(win, "setReleasedWhenClosed:", False, ret=None)
        send(win, "setHidesOnDeactivate:", False, ret=None)
        send(win, "setIgnoresMouseEvents:", False, ret=None)   # 明确说要接收点击，否则点在透明处会穿到后面的窗口
        send(win, "setAnimationBehavior:", 2, ret=None)
        self.win = win
        self.wear(saved_skin())
        self.timer = Timer(IDLE, self.tick)

    # ---- 皮肤 ----

    def wear(self, name):
        self.skin = name
        r = Rect(0, 0, float(self.size[0]), float(self.size[1]))
        view = send(send(Panel._view_class, "alloc"), "initWithFrame:", r)
        send(view, "setAutoresizingMask:", 18, ret=None)
        root = view
        if name == "glass":
            if cls("NSGlassEffectView"):
                root = send(send("NSGlassEffectView", "alloc"), "initWithFrame:", r)
                send(root, "setCornerRadius:", RADIUS[name], ret=None)
                send(root, "setContentView:", view, ret=None)
            else:
                root = send(send("NSVisualEffectView", "alloc"), "initWithFrame:", r)
                send(root, "setMaterial:", 6, ret=None)        # 弹出面板用的毛玻璃
                send(root, "setBlendingMode:", 0, ret=None)
                send(root, "setState:", 1, ret=None)
                send(root, "setWantsLayer:", True, ret=None)
                layer = send(root, "layer")
                send(layer, "setCornerRadius:", 14.0, ret=None)
                send(layer, "setMasksToBounds:", True, ret=None)
                send(root, "addSubview:", view, ret=None)
        self.view = view
        send(self.win, "setContentView:", root, ret=None)
        if root != view:
            send(root, "release", ret=None)
        send(view, "release", ret=None)

    def dark(self):
        names = send("NSArray", "arrayWithObjects:count:", (P * 2)(nsstr("NSAppearanceNameAqua"), nsstr("NSAppearanceNameDarkAqua")), 2)
        look = send(self.view, "effectiveAppearance")
        return "Dark" in pystr(send(look, "bestMatchFromAppearancesWithNames:", names))

    # ---- 状态 ----

    def screen_under(self, p):
        screens = send("NSScreen", "screens")
        for i in range(send(screens, "count", ret=C.c_long)):
            s = send(screens, "objectAtIndex:", i)
            f = send(s, "frame", ret=Rect)
            if f.x <= p.x <= f.x + f.w and f.y <= p.y <= f.y + f.h:
                return f, send(s, "visibleFrame", ret=Rect)
        return None, None

    def appear(self, full, work):
        self.full, self.spot = full, (work.x + EDGE, work.y + EDGE)
        self.motion = not send(send("NSWorkspace", "sharedWorkspace"), "accessibilityDisplayShouldReduceMotion", ret=C.c_bool)
        if self.skin != saved_skin():
            self.wear(saved_skin())
        self.opened, self.left_at, self.shown, self.glow, self.alpha = None, None, True, {}, 0.0
        self.t_last = time.monotonic()
        self.relayout(first=True)

    def vanish(self, now=False):
        self.shown = False
        if now or not self.motion:
            self.alpha, self.on_screen = 0.0, False
            send(self.win, "orderOut:", None, ret=None)

    def relayout(self, first=False):
        data = {k: [] for k in KINDS} if self.locked else load_touches(self.path)   # 次数解锁后才看
        if self.opened in KINDS and not data[self.opened]:
            self.opened = None
        self.layout = Layout(self.fonts, data, self.opened, self.tips, self.locked)
        if first or not self.motion:
            self.size, self.grow, self.reveal = (self.layout.w, self.layout.h), None, 1.0
        else:
            self.grow, self.reveal = (self.size, 0.0), 0.0
        self.dirty = True

    def click(self, key):
        if key == "lang":
            set_lang("en" if get_lang() == "zh" else "zh")
        elif key == "skin":
            save_skin("minimal" if self.skin == "glass" else "glass")
            self.wear(saved_skin())
        elif key == "lock":
            if not self.locked:   # 红色的点了没反应：解锁只认实体键盘的密码
                self.lock()
            return
        elif key:
            self.opened = None if self.opened == key else key
        if key:
            self.relayout()

    def press(self, ev):
        try:
            p = send(ev, "locationInWindow", ret=Point)
            if self.shown:
                self.clicks.append(self.hit(p.x, p.y))   # 等下一帧再处理：换皮肤会拆掉正在响应的这个视图
        except Exception as e:
            log("警告：左下角面板点击出错：%r" % e)

    def hit(self, x, y):
        if 0 <= y < BAR_H:
            for key, (bx, bw, _, _) in self.layout.buttons.items():
                if bx <= x < bx + bw:
                    return key
        return None

    # ---- 每一帧 ----

    def tick(self):
        try:
            self._tick()
        except Exception:
            self.vanish(now=True)
            raise
        want = FRAME if self.shown or self.on_screen else IDLE
        if want != getattr(self, "pace", IDLE):
            self.pace = want
            self.timer.stop()
            self.timer = Timer(want, self.tick)

    def _tick(self):
        p, locked, moves = send("NSEvent", "mouseLocation", ret=Point), self.is_locked(), self.remote_moves()
        # 锁着时有人推鼠标，光标会先滑一下才被拉回，所以不看光标动没动，只认程序发来的移动
        if moves != self.moves or locked != self.locked:
            self.moves, self.moved_at = moves, time.monotonic()
        if locked != self.locked:
            self.locked = locked
            if self.shown:
                self.relayout()   # 当场变红 / 变回来
        if self.shown:
            slack = 6
            x, y = self.spot
            inside = self.full.x <= p.x <= x + self.size[0] + slack and self.full.y <= p.y <= y + self.size[1] + slack
            if locked and time.monotonic() - self.moved_at >= LOCKED_SECONDS:
                self.vanish()
            elif inside:
                self.left_at = None
            else:
                self.left_at = self.left_at or time.monotonic()
                if time.monotonic() - self.left_at >= LEAVE:
                    self.vanish()
        elif not locked or time.monotonic() - self.moved_at < JUST_MOVED:
            full, work = self.screen_under(p)
            if full and p.x <= full.x + CORNER and p.y <= full.y + CORNER:
                self.appear(full, work)
        while self.clicks:
            self.click(self.clicks.pop(0))
        if self.shown or self.on_screen:
            self.animate(p)

    def animate(self, p):
        now = time.monotonic()
        dt, self.t_last = max(now - self.t_last, .001), now
        step = lambda sec: min(1.0, dt / sec) if self.motion else 1.0

        def toward(cur, goal, sec):
            return min(goal, cur + step(sec)) if goal > cur else max(goal, cur - step(sec))
        self.alpha = toward(self.alpha, 1.0 if self.shown else 0.0, .14)
        if self.grow:
            (w0, h0), k = self.grow
            k = min(1.0, k + dt / .2)
            e = 1 - (1 - k) ** 3
            self.size = (w0 + (self.layout.w - w0) * e, h0 + (self.layout.h - h0) * e)
            self.reveal = k * k
            self.grow = ((w0, h0), k) if k < 1 else None
            self.dirty = True
        hover = self.hit(p.x - self.spot[0], p.y - self.spot[1]) if self.shown else None
        for key in self.layout.buttons:
            goal, cur = (1.0 if key in (hover, self.opened) else 0.0), self.glow.get(key, 0.0)
            if cur != goal:
                self.glow[key] = toward(cur, goal, .13)
                self.dirty = True
        send(self.win, "setAlphaValue:", float(1 - (1 - self.alpha) ** 2), ret=None)
        if self.dirty:
            self.dirty = False
            w, h = round(self.size[0]), round(self.size[1])
            send(self.win, "setFrame:display:", Rect(self.spot[0], self.spot[1], w, h), False, ret=None)
            send(self.view, "setNeedsDisplay:", True, ret=None)
            self.shadow_in = 3
        elif self.shadow_in:   # 影子按画好的形状算，所以等画面稳定后再更新
            self.shadow_in -= 1
            send(self.win, "invalidateShadow", ret=None)
        if self.shown and not self.on_screen:
            self.on_screen = True
            send(self.win, "orderFrontRegardless", ret=None)
        elif not self.shown and self.alpha == 0 and self.on_screen:
            self.on_screen = False
            send(self.win, "orderOut:", None, ret=None)

    # ---- 画 ----

    def draw(self):
        try:
            if self.layout:
                self._draw()
        except Exception as e:
            if repr(e) != getattr(self, "draw_error", None):
                self.draw_error = repr(e)
                log("警告：左下角面板画不出来：%r" % e)

    def text(self, s, f, x, y, tone, k=1.0):
        g, a = tone
        line = styled(s, f, rgba(g, a * k))
        send(line, "drawAtPoint:", Point(x, y - send(line, "size", ret=Size).h / 2), ret=None)

    def icon(self, name, x, y, tone):
        g, a = tone if tone == RED else (round(tone[0], 2), round(tone[1], 2))
        img = self.icon_cache.get((name, g, a))
        if img is None:
            conf = send("NSImageSymbolConfiguration", "configurationWithPointSize:weight:", 15.0, 0.0)
            tint = send("NSImageSymbolConfiguration", "configurationWithHierarchicalColor:", rgba(g, a))
            conf = send(conf, "configurationByApplyingConfiguration:", tint)
            img = send("NSImage", "imageWithSystemSymbolName:accessibilityDescription:", nsstr(name), None)
            img = send(send(img, "imageWithSymbolConfiguration:", conf), "retain")
            if len(self.icon_cache) > 200:
                for old in self.icon_cache.values():
                    send(old, "release", ret=None)
                self.icon_cache.clear()
            self.icon_cache[(name, g, a)] = img
        s = send(img, "size", ret=Size)
        send(img, "drawInRect:", Rect(x + (ICON_W - s.w) / 2, y - s.h / 2, s.w, s.h), ret=None)

    def _draw(self):
        th, ly = COLORS[self.skin, self.dark()], self.layout
        w, h = self.size
        if self.skin == "minimal":
            fill(0, 0, w, h, rgba(*th["card"]), RADIUS["minimal"])
        mid = BAR_H / 2
        send("NSGraphicsContext", "saveGraphicsState", ret=None)
        send("NSBezierPath", "clipRect:", Rect(0, 0, w, h), ret=None)
        if h > BAR_H + 2:
            fill(INSET, BAR_H, w - 2 * INSET, 1, rgba(*th["faint"]))
        for s, f, x, y, tone in ly.items:
            self.text(s, f, x, y, th[tone], self.reveal)
        if ly.split:
            fill(int(ly.split), mid - 7, 1, 14, rgba(*th["faint"]))
        for key, (x, bw, icon, label) in ly.buttons.items():
            k = self.glow.get(key, 0.0)
            tone = tuple(a + (b - a) * k for a, b in zip(th["soft"], th["strong"]))
            if key == "lock" and ly.locked:
                tone = RED
            if key == "lang":
                self.text(ly.lang_label, self.fonts.lang, x + (bw - measure(ly.lang_label, self.fonts.lang).w) / 2, mid, tone)
            else:
                self.icon(icon, x + (CELL if label else (bw - ICON_W) / 2), mid, tone)
                if label:
                    self.text(label, self.fonts.count, x + CELL + ICON_W + 6, mid, tone)
        send("NSGraphicsContext", "restoreGraphicsState", ret=None)
