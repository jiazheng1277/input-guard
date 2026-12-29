# -*- coding: utf-8 -*-
"""
hotkey_guard.py — 常驻后台：全局热键立即上锁（无窗口、无倒计时），可选定时自动上锁。

用法：
    pythonw hotkey_guard.py                                  # 默认 Ctrl+Alt+L 上锁，Ctrl+Alt+Q 退出
    pythonw hotkey_guard.py --hotkey ctrl+shift+f12 --quit-hotkey none
    pythonw hotkey_guard.py --auto-lock-at 21:30 --idle-minutes 15
    python  hotkey_guard.py --dry-run                        # 测试：命中只写日志，不真正上锁
    python  hotkey_guard.py --check ctrl+alt+l               # 只检查热键写法是否有效

定时自动上锁（--auto-lock-at HH:MM）：
    每天到这个时间进入「自动上锁模式」，没锁就立刻锁上。这个模式是单向的：
    不会自己结束，解锁后只要实体键鼠闲置 --idle-minutes 分钟就再锁。
    解锁状态下按 --disarm-hotkey（默认 Ctrl+Alt+U）关掉，当天不再自动锁，第二天到点重新开始。
    闲置只算实体键鼠：自动化脚本 / 远程控制的注入输入不算「有人在用」。

热键写法：修饰键（ctrl / alt / shift / win）+ 一个主键（a-z、0-9、f1-f24、
pause、space、home、end、insert、delete、pageup、pagedown），用 + 连接，大小写不限。
"""
import argparse
import ctypes
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes

import core
from core import STATE_PATH, build_tips, log, parse_time, split_hotkey
from lang import t

if os.name != "nt":
    sys.exit("这个脚本只能在 Windows 上运行。")

for _s in (sys.stdout, sys.stderr):
    # 管道 / 无控制台时默认编码是 cp1252，打印中文会直接崩
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

MODS = {"ctrl": 0x0002, "control": 0x0002, "alt": 0x0001, "shift": 0x0004, "win": 0x0008}
MOD_NOREPEAT = 0x4000
NAMED_KEYS = {"pause": 0x13, "space": 0x20, "pageup": 0x21, "pagedown": 0x22, "end": 0x23,
              "home": 0x24, "insert": 0x2D, "delete": 0x2E}
WM_HOTKEY = 0x0312
WM_TIMER = 0x0113
WM_PANEL_LOCK = 0x8001                     # 面板上的锁按钮 -> 主线程
CREATE_NO_WINDOW = 0x08000000
KEYEVENTF_KEYUP = 0x0002
MODIFIER_VKS = (0xA2, 0xA3, 0xA4, 0xA5, 0xA0, 0xA1, 0x5B, 0x5C)  # 左右 Ctrl / Alt / Shift / Win
WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
LLKHF_INJECTED = 0x10
LLMHF_INJECTED = 0x01
SYNCHRONIZE = 0x00100000
LOCKED_MUTEX = "Local\\InputGuardLocked"   # input_guard.py 上锁期间持有
TICK_MS = 15000                            # 定时检查间隔
REHOOK_MS = 60000                          # 定期重挂闲置检测钩子

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", wintypes.POINT), ("mouseData", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = ctypes.c_int
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
user32.SetTimer.restype = ctypes.c_size_t
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.OpenMutexW.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

LOCK_ID = 1
QUIT_ID = 2
DISARM_ID = 3
ERR_PATH = os.path.join(core.HOME, "input_guard_err.txt")

_guard_proc = None
_watch_vks = MODIFIER_VKS


def beep():
    try:
        import winsound
        winsound.MessageBeep()
    except Exception:
        pass


def parse_hotkey(text):
    """'ctrl+alt+l' -> (mods, vk)。写法不对抛 ValueError。"""
    used, main = split_hotkey(text, {k: k for k in MODS}, NAMED_KEYS, 24)
    mods = 0
    for m in used:
        mods |= MODS[m]
    if main in NAMED_KEYS:
        vk = NAMED_KEYS[main]
    elif len(main) == 1:
        vk = ord(main.upper())
    else:
        vk = 0x6F + int(main[1:])
    if mods == 0 and not (0x70 <= vk <= 0x87 or vk == 0x13):
        raise ValueError(t("普通键必须配修饰键（ctrl/alt/shift/win），否则打字时会误触：%s",
                           "a normal key needs ctrl/alt/shift/win: %s") % text)
    return mods, vk


# ---------------- 按键状态 ----------------

def keys_down():
    return [vk for vk in _watch_vks if user32.GetAsyncKeyState(vk) & 0x8000]


def wait_keys_released(timeout=3.0):
    """等热键和鼠标左键都松开再上锁，否则松开动作被锁吞掉，系统以为一直按着。"""
    end = time.time() + timeout
    while (keys_down() or user32.GetAsyncKeyState(0x01) & 0x8000) and time.time() < end:
        time.sleep(0.02)


def release_stuck_keys():
    """解锁后若系统仍认为某个键按着，补发一个（注入的）松开事件。"""
    stuck = keys_down()
    for vk in stuck:
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    if stuck:
        log("解锁后补发松开：%s" % ", ".join("0x%02X" % vk for vk in stuck))


# ---------------- 闲置检测（只算实体键鼠） ----------------

class PhysicalActivity:
    """独立线程挂低级钩子，只记录最后一次「实体」键鼠输入的时间，从不拦截。"""

    def __init__(self):
        self.last = time.monotonic()
        self._kb = self._ms = None
        self._kb_proc = HOOKPROC(self._on_key)
        self._ms_proc = HOOKPROC(self._on_mouse)

    def touch(self):
        self.last = time.monotonic()

    def idle_seconds(self):
        return time.monotonic() - self.last

    def _on_key(self, n_code, w_param, l_param):
        try:
            if n_code == 0:
                info = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not (info.flags & LLKHF_INJECTED):
                    self.last = time.monotonic()
        except Exception:
            pass
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _on_mouse(self, n_code, w_param, l_param):
        try:
            if n_code == 0:
                info = ctypes.cast(l_param, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                if not (info.flags & LLMHF_INJECTED):
                    self.last = time.monotonic()
        except Exception:
            pass
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _install(self):
        hmod = kernel32.GetModuleHandleW(None)
        self._kb = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_proc, hmod, 0)
        self._ms = user32.SetWindowsHookExW(WH_MOUSE_LL, self._ms_proc, hmod, 0)

    def _remove(self):
        for h in (self._kb, self._ms):
            if h:
                user32.UnhookWindowsHookEx(h)
        self._kb = self._ms = None

    def _run(self):
        self._install()
        if not (self._kb and self._ms):
            log("警告：闲置检测钩子挂不上，闲置自动上锁不可用")
        rehook = user32.SetTimer(None, 0, REHOOK_MS, None)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_TIMER and msg.wParam == rehook:
                # Windows 会悄悄摘掉超时的钩子，定期重挂
                self._remove()
                self._install()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()


activity = PhysicalActivity()


# ---------------- 上锁 ----------------

def is_locked():
    if _guard_proc is not None and _guard_proc.poll() is None:
        return True
    h = kernel32.OpenMutexW(SYNCHRONIZE, False, LOCKED_MUTEX)  # 桌面图标等其它途径上的锁
    if h:
        kernel32.CloseHandle(h)
        return True
    return False


def find_python():
    """把 pythonw.exe 换成 python.exe：input_guard.py 需要有效的 stdout。"""
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        exe = exe[: -len("pythonw.exe")] + "python.exe"
    return exe


def _watch_unlock(proc):
    proc.wait()
    activity.touch()  # 闲置从解锁那一刻开始算
    time.sleep(0.1)
    release_stuck_keys()


def launch_guard(script_path, why, dry_run=False):
    global _guard_proc
    if dry_run:
        log("[dry-run] %s，本应上锁（未真正执行）" % why)
        return
    if is_locked():
        log("已处于上锁中，忽略（%s）" % why)
        return
    wait_keys_released()
    with open(ERR_PATH, "a", encoding="utf-8") as err:
        err.write("\n=== %s launch (%s) ===\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), why))
        err.flush()
        _guard_proc = subprocess.Popen(
            [find_python(), script_path, "--delay", "0"],
            creationflags=CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
            stdout=err,
            stderr=subprocess.STDOUT,
            cwd=os.path.dirname(script_path),
            env=dict(os.environ, PYTHONIOENCODING="utf-8"),
        )
    threading.Thread(target=_watch_unlock, args=(_guard_proc,), daemon=True).start()
    log("%s，已启动上锁（pid=%d）" % (why, _guard_proc.pid))


# ---------------- 定时自动上锁 ----------------

class Schedule(core.Schedule):
    def __init__(self, at, idle_minutes, state_path):
        super().__init__(at, idle_minutes, state_path, lambda: is_locked(), activity, beep, log)


# ---------------- 主程序 ----------------

def main():
    global _watch_vks
    ap = argparse.ArgumentParser(description="全局热键上锁守护")
    ap.add_argument("--hotkey", default="ctrl+alt+l", help="上锁热键（默认 ctrl+alt+l）")
    ap.add_argument("--quit-hotkey", default="ctrl+alt+q", help="退出守护的热键，none 表示不设")
    ap.add_argument("--auto-lock-at", default="none", metavar="HH:MM",
                    help="每天几点进入自动上锁模式（默认 none = 不启用）")
    ap.add_argument("--idle-minutes", type=float, default=15, help="自动上锁模式中闲置几分钟再锁（默认 15）")
    ap.add_argument("--disarm-hotkey", default="ctrl+alt+u", help="关闭当天自动上锁模式的热键")
    ap.add_argument("--state-file", default=STATE_PATH, help=argparse.SUPPRESS)
    ap.add_argument("--dry-run", action="store_true", help="只测试，不真正上锁")
    ap.add_argument("--check", metavar="HOTKEY", help="只检查热键写法，有效返回 0")
    ap.add_argument("--check-time", metavar="HH:MM", help="只检查时间写法，有效返回 0")
    args = ap.parse_args()

    if args.check or args.check_time:
        try:
            parse_hotkey(args.check) if args.check else parse_time(args.check_time)
        except ValueError as e:
            print(e)
            return 1
        print("ok")
        return 0

    here = os.path.dirname(os.path.abspath(__file__))
    guard = os.path.join(here, "input_guard.py")
    if not os.path.exists(guard):
        log("找不到 input_guard.py：%s" % guard)
        return 1

    try:
        lock_mods, lock_vk = parse_hotkey(args.hotkey)
        quit_key = None if args.quit_hotkey.lower() == "none" else parse_hotkey(args.quit_hotkey)
        at = parse_time(args.auto_lock_at)
        disarm_key = parse_hotkey(args.disarm_hotkey) if at else None
        if args.idle_minutes <= 0:
            raise ValueError("--idle-minutes 必须大于 0")
    except ValueError as e:
        log("配置错误：%s" % e)
        return 1
    _watch_vks = MODIFIER_VKS + (lock_vk,)

    if not user32.RegisterHotKey(None, LOCK_ID, lock_mods | MOD_NOREPEAT, lock_vk):
        log("热键 %s 注册失败（可能被其它程序占用），错误码 %d" % (args.hotkey, ctypes.get_last_error()))
        return 1
    if quit_key and not user32.RegisterHotKey(None, QUIT_ID, quit_key[0] | MOD_NOREPEAT, quit_key[1]):
        log("热键 %s 注册失败，错误码 %d" % (args.quit_hotkey, ctypes.get_last_error()))
        quit_key = None
    if disarm_key and not user32.RegisterHotKey(None, DISARM_ID, disarm_key[0] | MOD_NOREPEAT, disarm_key[1]):
        log("热键 %s 注册失败，错误码 %d" % (args.disarm_hotkey, ctypes.get_last_error()))
        disarm_key = None

    def lock(why):
        launch_guard(guard, why, args.dry_run)

    schedule = None
    if at:
        schedule = Schedule(at, args.idle_minutes, args.state_file)
        activity.start()
        user32.SetTimer(None, 0, TICK_MS, None)

    log("热键守护已启动：%s 上锁%s%s%s" % (
        args.hotkey,
        "，%s 退出" % args.quit_hotkey if quit_key else "",
        "；%s，%s 关闭当天模式%s" % (schedule.describe(), args.disarm_hotkey,
                                  "（当前在模式中）" if schedule.armed else "") if schedule else "",
        "（dry-run 模式）" if args.dry_run else ""))
    main_thread = kernel32.GetCurrentThreadId()
    try:
        import touch_panel
        tips = build_tips(args.hotkey, disarm_key and args.disarm_hotkey, quit_key and args.quit_hotkey, at)
        touch_panel.start(is_locked, tips, log,
                          lock=lambda: user32.PostThreadMessageW(main_thread, WM_PANEL_LOCK, 0, 0))
    except Exception as e:  # 面板坏了不能影响上锁
        log("警告：左下角面板启动失败（不影响上锁）：%s" % e)
    if schedule:
        schedule.tick(lock)

    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == WM_HOTKEY:
            if msg.wParam == LOCK_ID:
                lock("热键触发")
            elif msg.wParam == QUIT_ID:
                log("收到退出热键，守护结束")
                break
            elif msg.wParam == DISARM_ID and schedule:
                schedule.disarm()
        elif msg.message == WM_PANEL_LOCK:
            lock("点了面板上的锁按钮")
        elif msg.message == WM_TIMER and schedule:
            schedule.tick(lock)

    for i in (LOCK_ID, QUIT_ID, DISARM_ID):
        user32.UnregisterHotKey(None, i)
    return 0


if __name__ == "__main__":
    sys.exit(main())
