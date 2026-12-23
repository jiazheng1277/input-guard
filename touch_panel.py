# -*- coding: utf-8 -*-
"""
touch_panel.py — 左下角隐藏小面板：上锁期间有没有人碰过键盘 / 鼠标。

平时完全不显示。鼠标移到屏幕最左下角才出现：最近 24 小时有记录时显示键盘 / 鼠标各多少次，
点其中一行才显示时间；底下的 💡 点开是快捷键说明。鼠标移开就消失。中英文一起显示。由 hotkey_guard.py 在后台线程里启动，不用单独运行。
记录由 input_guard.py 写入，只有次数和时间，不记录按了什么键。
"""
import ctypes
import json
import os
import threading
import time
from ctypes import wintypes

TOUCH_PATH = os.path.join(os.path.expanduser("~"), ".input_guard_touches.json")
KEEP_SECONDS = 24 * 3600
CORNER_PX = 4        # 离左下角多近算「到角落」
POLL_MS = 150
MAX_ROWS = 8         # 时间最多列几行，保持小巧
NAMES = (("keyboard", "键盘 Keyboard"), ("mouse", "鼠标 Mouse"))
BG, FG, DIM, HOVER = "#202124", "#f1f3f4", "#9aa0a6", "#35363a"
FONT = ("Microsoft YaHei UI", 10)
TIPS_ICON, ICON_FONT = "💡", ("Segoe UI Emoji", 11)


def load(path=TOUCH_PATH, now=None):
    """读最近 24 小时的记录：{'keyboard': [时间戳...], 'mouse': [...]}。"""
    now = time.time() if now is None else now
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        return {k: sorted(t for t in raw.get(k, []) if now - t < KEEP_SECONDS) for k, _ in NAMES}
    except (OSError, ValueError, TypeError, AttributeError):
        return {k: [] for k, _ in NAMES}


def time_rows(stamps, now=None):
    """同一分钟合并成一行，最新的在上面；太多时只列最近几行。"""
    today = time.strftime("%Y%m%d", time.localtime(now))
    rows = []
    for t in sorted(stamps, reverse=True):
        lt = time.localtime(t)
        label = ("" if time.strftime("%Y%m%d", lt) == today else "昨天 Yesterday ") + time.strftime("%H:%M", lt)
        if rows and rows[-1][0] == label:
            rows[-1][1] += 1
        else:
            rows.append([label, 1])
    out = ["%s  ×%d" % (label, n) for label, n in rows[:MAX_ROWS]]
    if len(rows) > MAX_ROWS:
        out.append("更早 Earlier  ×%d" % sum(n for _, n in rows[MAX_ROWS:]))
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
    def __init__(self, is_locked, tips=(), path=TOUCH_PATH):
        import tkinter
        self.tk = tkinter
        self.is_locked = is_locked
        self.tips = tips        # [(按键, 说明), ...]
        self.path = path
        self.opened = None      # 展开了哪一行
        self.mon = self.work = None
        self.root = tkinter.Tk()
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg=BG, padx=4, pady=4)

    def visible(self):
        return self.root.state() != "withdrawn"

    def hide(self):
        self.root.withdraw()
        self.opened = None

    def toggle(self, key):
        self.opened = None if self.opened == key else key
        self.draw()

    def add_row(self, text, key, font=FONT):
        row = self.tk.Label(self.root, text=text, bg=BG, fg=FG, font=font, anchor="w",
                            padx=10, pady=4, cursor="hand2")
        row.pack(fill="x")
        row.bind("<Button-1>", lambda e: self.toggle(key))
        row.bind("<Enter>", lambda e: row.configure(bg=HOVER))
        row.bind("<Leave>", lambda e: row.configure(bg=BG))

    def add_tips(self):
        box = self.tk.Frame(self.root, bg=BG, padx=10, pady=4)
        box.pack(fill="x")
        for i, (keys, what) in enumerate(self.tips):
            self.tk.Label(box, text=keys, bg=BG, fg=FG, font=FONT, anchor="nw").grid(row=i, column=0, sticky="nw")
            self.tk.Label(box, text=what, bg=BG, fg=DIM, font=FONT, justify="left",
                          padx=12).grid(row=i, column=1, sticky="w")

    def draw(self):
        data = load(self.path)
        for w in self.root.winfo_children():
            w.destroy()
        for key, name in NAMES:
            if not data[key]:
                continue
            self.add_row("%s  ×%d" % (name, len(data[key])), key)
            if self.opened == key:
                self.tk.Label(self.root, text="\n".join(time_rows(data[key])), bg=BG, fg=DIM,
                              font=FONT, justify="left", anchor="w", padx=20).pack(fill="x")
        if self.tips:  # 图标放最底下，展开时位置不动
            if self.opened == "tips":
                self.add_tips()
            self.add_row(TIPS_ICON, "tips", ICON_FONT)
        if not self.root.winfo_children():
            self.hide()
            return
        self.root.update_idletasks()
        w, h = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        self.root.geometry("%dx%d+%d+%d" % (w, h, self.work.left, self.work.bottom - h))
        self.root.deiconify()
        self.root.lift()

    def inside(self, p):
        """面板本身，加上它到屏幕底边（任务栏）之间的那一段。"""
        x, y = self.root.winfo_x(), self.root.winfo_y()
        return x <= p.x <= x + self.root.winfo_width() and y <= p.y <= self.mon.bottom

    def poll(self):
        p = cursor()
        if self.visible():
            if self.is_locked() or not self.inside(p):
                self.hide()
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
            Panel(is_locked, tips).run()
        except Exception as e:  # 面板坏了不能影响上锁
            log("警告：左下角面板启动失败（不影响上锁）：%s" % e)
    threading.Thread(target=_run, daemon=True).start()
