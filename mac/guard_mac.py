# -*- coding: utf-8 -*-
"""
guard_mac.py — Mac 版：全局热键上锁，挡住实体键盘鼠标，放行程序注入的输入；可选定时自动上锁。

由 launchd 在登录后启动（见 install.py），只有一个常驻进程，需要「辅助功能」权限。
    /usr/bin/python3 guard_mac.py --hotkey ctrl+alt+l --auto-lock-at 21:30 --idle-minutes 15
    /usr/bin/python3 guard_mac.py --check ctrl+alt+l      只检查热键写法
    /usr/bin/python3 guard_mac.py --dry-run               测试：命中只写日志，不真正上锁

跟 Windows 版不同的地方：
1. Mac 自己锁屏时放行，不然连开机密码都打不了；回到桌面后继续挡。
2. 有程序正在用「安全输入」（密码框）时，系统不让任何程序看到按键，既挡不住也认不出解锁密码：
   这时不上锁；锁着时一直这样超过 2 分钟就解开，不把主人困在外面。
3. 权限中途被关掉就马上解开。
"""
import argparse
import collections
import json
import os
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]

import core
from core import CONFIG_PATH, STATE_PATH, Recorder, Schedule, build_tips, log, parse_time, split_hotkey
from lang import t

if sys.platform != "darwin":
    sys.exit("这个脚本只能在 macOS 上运行。")

import macos as mac

MOD_NAMES = {"ctrl": "ctrl", "control": "ctrl", "alt": "alt", "option": "alt", "opt": "alt",
             "shift": "shift", "cmd": "cmd", "command": "cmd", "win": "cmd"}
SYMBOLS = (("ctrl", "⌃"), ("alt", "⌥"), ("shift", "⇧"), ("cmd", "⌘"))
KEY_LABELS = {"space": "Space", "delete": "⌫", "home": "↖", "end": "↘", "pageup": "⇞", "pagedown": "⇟"}
TICK, SAVE_EVERY, SECURE_LIMIT = 15, 30, 120
STATUS_PATH = os.path.join(core.HOME, ".input_guard_status")   # 安装程序看这个：waiting / ready


def parse_hotkey(text):
    """'ctrl+alt+l' -> ({'ctrl','alt'}, 'l')。写法不对抛 ValueError。"""
    mods, main = split_hotkey(text, MOD_NAMES, mac.NAMED_KEYS, 20)
    if not mods and not (main[0] == "f" and main[1:]):
        raise ValueError(t("普通键必须配修饰键（ctrl/alt/shift/cmd），否则打字时会误触：%s",
                           "a normal key needs ctrl/alt/shift/cmd: %s") % text)
    return mods, main


def key_code(main):
    if main in mac.NAMED_KEYS:
        return mac.NAMED_KEYS[main]
    return mac.key_code_of(main) if len(main) == 1 else mac.F_KEYS[int(main[1:])]


def symbols(hotkey):
    """'ctrl+alt+l' -> '⌃⌥L'，Mac 上习惯的写法。"""
    mods, main = parse_hotkey(hotkey)
    return "".join(s for m, s in SYMBOLS if m in mods) + KEY_LABELS.get(main, main.upper())


def notify(text):
    """右上角通知。文字当参数传，不拼进脚本。"""
    try:
        subprocess.Popen(["/usr/bin/osascript", "-e", "on run a", "-e", 'display notification (item 1 of a) with title "Input Guard"',
                          "-e", "end run", text], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def set_status(text):
    try:
        with open(STATUS_PATH, "w") as f:
            f.write("%s %d" % (text, os.getpid()))
    except OSError:
        pass


class PhysicalActivity:
    """只记最后一次「实体」键鼠输入的时间，从不拦截。"""

    def __init__(self):
        self.last = time.monotonic()
        self.seen = False
        self.tap = mac.Tap(self._on, block=False)

    def _on(self, kind, ev):
        if mac.physical(ev):
            self.last = time.monotonic()
            if kind == mac.KEY_DOWN and not self.seen:   # 装好后第一次按键：证明这台 Mac 上认得出实体键盘
                self.seen = True
                log("已确认能认出实体键盘")

    def touch(self):
        self.last = time.monotonic()

    def idle_seconds(self):
        return time.monotonic() - self.last


class Guard:
    """一次上锁。on_done(原因) 在解锁后调用。"""

    def __init__(self, cfg, on_done):
        self.rec, self.on_done = Recorder(cfg), on_done
        self.tap = mac.Tap(self._on, block=True)
        self.paused = False          # Mac 自己的锁屏画面
        self.anchor = None           # 光标该停在哪
        self.trail = collections.deque(maxlen=5)   # 最近半秒光标在哪
        self.moved_at = -9.0
        self.remote_moves = 0        # 程序（例如远程软件）动了几次光标
        self.secure_since = None
        self.awake = self.timer = None

    def _on(self, kind, ev):
        if self.rec.unlocked or self.paused:
            return False
        if not mac.physical(ev):
            if kind in mac.POINTER:
                self.anchor = mac.event_position(ev)   # 自动化移动了光标，跟着它
                self.trail.clear()
                self.remote_moves += 1
            return False
        rec = self.rec
        if kind == mac.KEY_DOWN:
            rec.key_down(mac.event_field(ev, mac.F_KEYCODE), mac.event_char(ev))
        elif kind == mac.KEY_UP:
            rec.key_up(mac.event_field(ev, mac.F_KEYCODE))
        elif kind == mac.FLAGS:      # 修饰键按下和松开是同一种事件
            code = mac.event_field(ev, mac.F_KEYCODE)
            if code in rec.held:
                rec.key_up(code)
            else:
                rec.key_down(code, None)
                if code == mac.CAPS_LOCK:
                    rec.key_up(code)
        elif kind in mac.MOUSE_DOWN:
            rec.click()
        elif kind in mac.MOVES:      # 事件吞掉了，光标自己可能还会滑：拉回原位
            self.moved_at = time.monotonic()
            self._hold_cursor()
        return True

    def _hold_cursor(self):
        if self.anchor:
            p = mac.cursor_at()
            if abs(p.x - self.anchor.x) > .5 or abs(p.y - self.anchor.y) > .5:
                mac.warp_cursor(self.anchor)

    def start(self):
        self.anchor = mac.cursor_at()
        if not self.tap.start():
            return False
        # 屏幕一睡 Mac 就会自己锁屏，自动化会停，所以上锁期间让屏幕亮着
        self.awake = subprocess.Popen(["/usr/bin/caffeinate", "-di", "-w", str(os.getpid())], stdin=subprocess.DEVNULL)
        self.checked = self.saved = time.monotonic()
        self.rec.save()
        self.timer = mac.Timer(.1, self._watch)
        return True

    def _watch(self):
        now = time.monotonic()
        if self.rec.unlocked:
            return self.finish("密码解锁")
        if now - self.moved_at < 1:
            self._hold_cursor()             # 系统移动光标可能比通知我们晚一点
        else:
            # 没人在动鼠标：光标在哪就是自动化放的。用半秒前的位置，因为有人推鼠标时光标可能先动、通知后到
            self.trail.append(mac.cursor_at())
            if len(self.trail) == self.trail.maxlen:
                self.anchor = self.trail[0]
        if now - self.checked < 1:
            return
        self.checked = now
        if not mac.allowed():
            return self.finish("辅助功能权限被关掉")
        self.paused = mac.screen_locked()
        if not self.tap.alive():
            return self.finish("系统停掉了拦截")
        if mac.secure_input() and not self.paused:
            self.secure_since = self.secure_since or now
            if now - self.secure_since > SECURE_LIMIT:
                return self.finish("安全输入一直开着，打不了解锁密码")
        else:
            self.secure_since = None
        if now - self.saved >= SAVE_EVERY:
            self.saved = now
            self.rec.save()   # 锁着时被强制重启也不丢

    def finish(self, reason):
        self.timer.stop()
        self.rec.unlocked = True
        self.tap.stop()
        self.awake.terminate()
        self.awake.wait()
        self.rec.save()
        log(self.rec.summary(reason))
        mac.beep()
        self.on_done()


class Daemon:
    def __init__(self, args, lock_key, quit_key, disarm_key, at):
        self.args = args
        self.guard = None
        self.waiting = False    # 等热键松开，马上就锁
        self.activity = PhysicalActivity()
        self.schedule = None
        if at:
            self.schedule = Schedule(at, args.idle_minutes, args.state_file, self.is_locked, self.activity, mac.beep)
        self.keys = mac.HotKeys()
        self.quit_name = self.disarm_name = None
        self.ok = self._bind(args.hotkey, lock_key, lambda: self.lock("热键触发"))
        if quit_key and self._bind(args.quit_hotkey, quit_key, self.quit):
            self.quit_name = args.quit_hotkey
        if disarm_key and self._bind(args.disarm_hotkey, disarm_key, self.schedule.disarm):
            self.disarm_name = args.disarm_hotkey

    def _bind(self, name, key, action):
        err = self.keys.add(key[0], key_code(key[1]), action)
        if err:
            log("热键 %s 注册失败（可能被其它程序占用），错误码 %d" % (name, err))
        return not err

    def is_locked(self):
        return self.waiting or self.guard is not None

    def lock(self, why):
        if self.args.dry_run:
            return log("[dry-run] %s，本应上锁（未真正执行）" % why)
        if self.is_locked():
            return log("已处于上锁中，忽略（%s）" % why)
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                cfg = json.load(f)
            cfg["salt"], cfg["hash"], cfg["length"]
        except (OSError, ValueError, KeyError, TypeError) as e:
            log("没有上锁：读不到密码（%r）" % e)
            return notify(t("没有上锁：还没设密码", "Not locked: no password set"))
        if mac.secure_input():
            log("没有上锁：有程序正在用安全输入（例如密码框），锁了会打不了解锁密码")
            return notify(t("没有上锁：有密码框正开着，关掉它再试", "Not locked: a password field is active. Close it and try again"))
        self.waiting = True
        deadline = time.monotonic() + 3

        def go():
            # 等热键和鼠标键都松开再锁，否则松开动作被吞掉，系统以为还按着
            if (mac.modifiers_down() or mac.buttons_down()) and time.monotonic() < deadline:
                return
            timer.stop()
            self.waiting = False
            guard = Guard(cfg, self._unlocked)
            if not guard.start():
                log("失败：系统不让拦截输入，没有上锁（检查辅助功能权限）")
                return notify(t("没有上锁：请检查「辅助功能」权限", "Not locked: check the Accessibility permission"))
            self.guard = guard
            log("%s，已上锁。实体键盘鼠标无效，盲打密码解锁。" % why)
        timer = mac.Timer(.02, go)

    def _unlocked(self):
        self.guard = None
        self.activity.touch()   # 闲置从解锁那一刻开始算

        def release():
            stuck = mac.modifiers_down()
            for code in stuck:
                mac.release_key(code)
            if stuck:
                log("解锁后补发松开：%s" % stuck)
        mac.Timer(.1, release, repeat=False)

    def quit(self):
        log("收到退出热键，守护结束")
        self._exit(0)

    def _exit(self, code):
        if self.guard:
            self.guard.rec.save()   # 还没解锁：下次接着算
        try:
            os.remove(STATUS_PATH)
        except OSError:
            pass
        os._exit(code)

    # ---- 启动 ----

    def begin(self):
        """有权限才真正开始；没有就让系统提示，等用户打开开关。"""
        try:
            with open(STATUS_PATH) as f:
                asked = f.read().startswith("waiting")   # 上一轮已经提示过，不要一直弹
        except OSError:
            asked = False
        if mac.allowed(ask=not asked):
            return self._ready()
        set_status("waiting")
        if not asked:
            log("等待「辅助功能」权限…")
        since = time.monotonic()

        def check():
            if mac.allowed():
                timer.stop()
                self._ready()
            elif time.monotonic() - since > 30:
                os._exit(1)   # 换一个新进程再等，免得系统一直给旧答案
        timer = mac.Timer(1, check)

    def _ready(self):
        if not self.activity.tap.start():
            log("失败：有权限但系统不让看键鼠事件，稍后重试")
            self._exit(1)   # launchd 会重新启动
        a, s = self.args, self.schedule
        log("热键守护已启动：%s 上锁%s%s%s" % (
            a.hotkey, "，%s 退出" % self.quit_name if self.quit_name else "",
            "；%s，%s 关闭当天模式%s" % (s.describe(), a.disarm_hotkey, "（当前在模式中）" if s.armed else "") if s else "",
            "（dry-run 模式）" if a.dry_run else ""))
        try:
            import panel_mac
            tips = build_tips(a.hotkey, self.disarm_name, self.quit_name, s and s.at,
                              ("⏻", "长按电源键可强制关机", "Hold the power button to force shut down"), symbols)
            self.panel = panel_mac.Panel(self.is_locked, tips, lock=lambda: self.lock("点了面板上的锁按钮"),
                                         remote_moves=lambda: self.guard.remote_moves if self.guard else 0)
        except Exception as e:   # 面板坏了不能影响上锁
            log("警告：左下角面板启动失败（不影响上锁）：%r" % e)
        self.health = mac.Timer(TICK, self._tick)
        set_status("ready")
        if s:
            s.tick(self.lock)

    def _tick(self):
        if not self.guard and not (mac.allowed() and self.activity.tap.alive()):
            log("「辅助功能」权限被关掉，重新启动等待")
            self._exit(1)
        if self.schedule and not mac.screen_locked():   # 系统自己锁着屏就不用再锁
            self.schedule.tick(self.lock)


def main():
    ap = argparse.ArgumentParser(description="Input Guard for macOS")
    ap.add_argument("--hotkey", default="ctrl+alt+l")
    ap.add_argument("--quit-hotkey", default="ctrl+alt+q", help="none = off")
    ap.add_argument("--auto-lock-at", default="none", metavar="HH:MM")
    ap.add_argument("--idle-minutes", type=float, default=15)
    ap.add_argument("--disarm-hotkey", default="ctrl+alt+u")
    ap.add_argument("--state-file", default=STATE_PATH, help=argparse.SUPPRESS)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check", metavar="HOTKEY")
    ap.add_argument("--check-time", metavar="HH:MM")
    args = ap.parse_args()
    try:
        if args.check or args.check_time:
            parse_hotkey(args.check) if args.check else parse_time(args.check_time)
            print("ok")
            return 0
        lock_key = parse_hotkey(args.hotkey)
        quit_key = None if args.quit_hotkey.lower() == "none" else parse_hotkey(args.quit_hotkey)
        at = parse_time(args.auto_lock_at)
        disarm_key = parse_hotkey(args.disarm_hotkey) if at else None
        if args.idle_minutes <= 0:
            raise ValueError(t("闲置分钟必须大于 0", "idle minutes must be above 0"))
    except ValueError as e:
        print(e)
        return 1

    app = mac.app()
    daemon = Daemon(args, lock_key, quit_key, disarm_key, at)
    if not daemon.ok:
        return 0   # 热键被占用：重启也没用，不让 launchd 一直重试
    signal.signal(signal.SIGUSR1, lambda *_: daemon.lock("图标触发"))
    signal.signal(signal.SIGTERM, lambda *_: daemon._exit(0))
    mac.Timer(.2, lambda: None)      # 让 Python 有机会处理上面的信号
    mac.Timer(.01, daemon.begin, repeat=False)
    mac.send(app, "run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
