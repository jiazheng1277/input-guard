# -*- coding: utf-8 -*-
"""
touch_panel.py — 左下角隐藏小面板：上锁期间有没有人碰过键盘 / 鼠标。

平时完全不显示。鼠标移到屏幕最左下角才出现：最近一次上锁期间有人碰过时显示键盘 / 鼠标各多少次，
点其中一行才显示时间；底下的 💡 点开是快捷键说明。旁边切换中文 / 英文。鼠标移开就消失。由 hotkey_guard.py 在后台线程里启动，不用单独运行。
记录由 input_guard.py 写入，只有次数和时间，不记录按了什么键。
"""
import ctypes
import json
import os
import threading
import time
from ctypes import wintypes

from lang import get_lang, set_lang, t

TOUCH_PATH = os.path.join(os.path.expanduser("~"), ".input_guard_touches.json")
CORNER_PX = 4        # 离左下角多近算「到角落」
POLL_MS = 150
MAX_ROWS = 8         # 时间最多列几行，保持小巧
NAMES = (("keyboard", "键盘", "Keyboard"), ("mouse", "鼠标", "Mouse"))
BG, FG, DIM, HOVER = "#202124", "#f1f3f4", "#9aa0a6", "#35363a"
FONT = ("Microsoft YaHei UI", 10)
TIPS_ICON, ICON_FONT = "💡", ("Segoe UI Emoji", 11)


def load(path=TOUCH_PATH):
    """最近一次上锁期间的记录：{'keyboard': [时间戳...], 'mouse': [...]}。"""
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        return {k: sorted(raw.get(k, [])) for k, _, _ in NAMES}
    except (OSError, ValueError, TypeError, AttributeError):
        return {k: [] for k, _, _ in NAMES}


def time_rows(stamps, now=None):
    """同一分钟合并成一行，最新的在上面；不是今天的带日期；太多时只列最近几行。"""
    today = time.strftime("%m/%d", time.localtime(now))
    rows = []
    for ts in sorted(stamps, reverse=True):
        day, clock = time.strftime("%m/%d %H:%M", time.localtime(ts)).split()
        label = clock if day == today else day + " " + clock
        if rows and rows[-1][0] == label:
            rows[-1][1] += 1
        else:
            rows.append([label, 1])
    out = ["%s  ×%d" % (label, n) for label, n in rows[:MAX_ROWS]]
    if len(rows) > MAX_ROWS:
        out.append("%s  ×%d" % (t("更早", "Earlier"), sum(n for _, n in rows[MAX_ROWS:])))
    return out


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


user32 = ctypes.WinDLL("user32")
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HANDLE
user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]


def cursor():
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p


def monitor_at(p):
    mi = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW(user32.MonitorFromPoint(p, 2), ctypes.byref(mi))
    return mi.rcMonitor, mi.rcWork


def in_corner(p, mon):
    return p.x <= mon.left + CORNER_PX and p.y >= mon.bottom - 1 - CORNER_PX


class Panel:
    """
    布局原则：
    1. 大小只由当前内容决定，跟之前点过什么无关。
    2. 按钮（次数、灯泡、语言）固定在左下，只有文字那么宽，内容在它们上方展开。
       面板再怎么变小也包得住按钮，点完鼠标一定还在面板里，不会误以为移开了而消失。
    """

    def __init__(self, is_locked, tips=(), path=TOUCH_PATH, log=None):
        import tkinter
        self.tk = tkinter
        self.is_locked = is_locked
        self.tips = tips        # [(按键, 中文, 英文), ...]
        self.path = path
        self.opened = None      # 展开了哪一项：keyboard / mouse / tips
        self.shown = False
        self.rect = (0, 0, 0, 0)  # 面板位置，自己记着，不问 Tk（刚移动完时 Tk 的值可能是旧的）
        self.mon = self.work = None
        self.root = root = tkinter.Tk()
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg=BG, padx=4, pady=4)
        if log:
            root.report_callback_exception = lambda typ, e, tb: log("警告：左下角面板出错（不影响上锁）：%r" % e)

        self.detail = tkinter.Frame(root, bg=BG, padx=10, pady=4)
        self.buttons = {}
        for key, _, _ in NAMES:
            self.buttons[key] = self.button(root, lambda k=key: self.toggle(k))
        self.bar = tkinter.Frame(root, bg=BG)
        self.buttons["tips"] = self.button(self.bar, lambda: self.toggle("tips"), ICON_FONT)
        self.buttons["tips"].configure(text=TIPS_ICON)
        self.buttons["tips"].pack(side="left")
        self.buttons["lang"] = self.button(self.bar, self.switch_lang, fg=DIM)
        self.buttons["lang"].configure(width=5)  # 固定宽度：EN / 中文 换来换去位置不变
        self.buttons["lang"].pack(side="left")
        self.bar.pack(side="bottom", fill="x")

    def button(self, parent, action, font=FONT, fg=FG):
        b = self.tk.Label(parent, bg=BG, fg=fg, activebackground=HOVER, activeforeground=fg, font=font,
                          anchor="w", padx=10, pady=4, cursor="hand2")
        b.bind("<Button-1>", lambda e: action())
        b.bind("<Enter>", lambda e: b.configure(state="active"))
        b.bind("<Leave>", lambda e: b.configure(state="normal"))
        return b

    def hide(self):
        self.root.withdraw()
        for b in self.buttons.values():
            b.configure(state="normal")  # 消失时收不到「鼠标离开」，手动清掉高亮
        self.shown = False
        self.opened = None

    def toggle(self, key):
        self.opened = None if self.opened == key else key
        self.draw()

    def switch_lang(self):
        set_lang("en" if get_lang() == "zh" else "zh")
        self.draw()

    def fill_detail(self, data):
        for w in self.detail.winfo_children():
            w.destroy()
        if self.opened == "tips":
            for i, (keys, zh, en) in enumerate(self.tips):
                self.tk.Label(self.detail, text=keys, bg=BG, fg=FG, font=FONT).grid(row=i, column=0, sticky="w")
                self.tk.Label(self.detail, text=t(zh, en), bg=BG, fg=DIM, font=FONT,
                              padx=12).grid(row=i, column=1, sticky="w")
        elif self.opened:
            self.tk.Label(self.detail, text="\n".join(time_rows(data[self.opened])), bg=BG, fg=DIM,
                          font=FONT, justify="left").grid(sticky="w")

    def draw(self):
        data = load(self.path)
        if self.opened in data and not data[self.opened]:
            self.opened = None
        self.fill_detail(data)
        # 从下往上排：灯泡那行、鼠标、键盘、展开的内容
        for w in (self.detail, self.buttons["keyboard"], self.buttons["mouse"]):
            w.pack_forget()
        for key, zh, en in reversed(NAMES):
            if data[key]:
                self.buttons[key].configure(text="%s  ×%d" % (t(zh, en), len(data[key])))
                self.buttons[key].pack(side="bottom", anchor="w")
        if self.opened:
            self.detail.pack(side="bottom", fill="x")
        for key in ("keyboard", "mouse", "tips"):  # 正展开的那一项加底色
            self.buttons[key].configure(bg=HOVER if key == self.opened else BG)
        self.buttons["lang"].configure(text=t("EN", "中文"))

        self.root.update_idletasks()
        w, h = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        x, y = self.work.left, self.work.bottom - h
        self.rect = (x, y, w, h)
        self.place()
        if not self.shown:
            self.shown = True
            self.root.deiconify()
        self.root.lift()

    def place(self):
        x, y, w, h = self.rect
        self.root.geometry("%dx%d+%d+%d" % (w, h, x, y))
        self.root.update_idletasks()  # 先真正生效再置顶，否则置顶会带着旧位置盖掉新位置

    def misplaced(self):
        r = self.root
        return (r.winfo_x(), r.winfo_y(), r.winfo_width(), r.winfo_height()) != self.rect

    def inside(self, p):
        """面板本身，加上它到屏幕底边（任务栏）之间的那一段。"""
        x, y, w, _ = self.rect
        return x <= p.x < x + w and y <= p.y <= self.mon.bottom

    def poll(self):
        p = cursor()
        if self.shown:
            if self.is_locked() or not self.inside(p):
                self.hide()
            elif self.misplaced():  # 万一系统没把窗口摆对，马上摆正
                self.place()
        else:
            mon, work = monitor_at(p)
            if in_corner(p, mon) and not self.is_locked():
                self.mon, self.work = mon, work
                self.draw()

    def _loop(self):
        try:
            self.poll()
        finally:
            self.root.after(POLL_MS, self._loop)

    def run(self):
        self._loop()
        self.root.mainloop()


def start(is_locked, tips, log):
    def _run():
        try:
            user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-2))  # 高分屏上文字不糊
        except Exception:
            pass
        try:
            Panel(is_locked, tips, log=log).run()
        except Exception as e:  # 面板坏了不能影响上锁
            log("警告：左下角面板启动失败（不影响上锁）：%s" % e)
    threading.Thread(target=_run, daemon=True).start()
