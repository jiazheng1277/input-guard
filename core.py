# -*- coding: utf-8 -*-
"""
core.py — Windows 和 Mac 共用的逻辑：密码、碰过几次、定时自动上锁、快捷键说明。这里不碰任何系统功能。
（要兼容苹果自带的 Python 3.9。）
"""
import datetime
import hashlib
import json
import os
import time

from lang import t

HOME = os.path.expanduser("~")
CONFIG_PATH = os.path.join(HOME, ".input_guard.json")
TOUCH_PATH = os.path.join(HOME, ".input_guard_touches.json")   # 左下角面板读这个
STATE_PATH = os.path.join(HOME, ".input_guard_state.json")
LOG_PATH = os.path.join(HOME, "input_guard_log.txt")
KINDS = ("keyboard", "mouse")
MAX_ROWS = 6              # 时间最多列几行，保持小巧


def log(msg):
    line = "%s  %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    try:
        print(line, flush=True)
    except Exception:  # 后台没有 stdout
        pass
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


# ---------------- 密码 ----------------

def hash_pw(pw, salt):
    return hashlib.sha256((salt + pw).encode("utf-8")).hexdigest()


def password_ok(pw):
    return len(pw) >= 6 and all(c.isascii() and c.isalnum() for c in pw)


def save_password(pw, path=None):
    salt = os.urandom(8).hex()
    with open(path or CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump({"salt": salt, "hash": hash_pw(pw, salt), "length": len(pw)}, f)


# ---------------- 上锁期间的记录 ----------------

def unfinished_touches(path=None):
    """上次锁着时被强制重启、没有解锁：那次的记录接着算，不能让重启把痕迹清掉。"""
    try:
        with open(path or TOUCH_PATH, encoding="utf-8") as f:
            raw = json.load(f)
        if raw.get("open"):
            return list(raw["keyboard"]), list(raw["mouse"])
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return [], []


class Recorder:
    """记下实体按键 / 点击的时间（不记是哪个键），同时认出盲打的密码。"""

    def __init__(self, cfg, path=None):
        self.cfg, self.path = cfg, path or TOUCH_PATH
        self.keys, self.clicks = unfinished_touches(self.path)
        self.held = set()      # 正按着的键：按住不放只算一次
        self.buf = ""
        self.buf_starts = []   # buf 里每个字符对应 keys 的下标，解锁时用来扣掉密码
        self.unlocked = False

    def key_up(self, code):
        self.held.discard(code)

    def key_down(self, code, ch):
        """ch 是这个键对应的小写字母 / 数字，其它键传 None。密码打对时返回 True。"""
        if code not in self.held:
            self.held.add(code)
            self.keys.append(time.time())
        if ch:
            n = self.cfg["length"]
            self.buf = (self.buf + ch)[-n:]
            self.buf_starts = (self.buf_starts + [max(len(self.keys) - 1, 0)])[-n:]
            if len(self.buf) == n and hash_pw(self.buf, self.cfg["salt"]) == self.cfg["hash"]:
                self.unlocked = True
                del self.keys[self.buf_starts[0]:]  # 解锁密码不算「有人碰」
        return self.unlocked

    def click(self):
        self.clicks.append(time.time())

    def save(self):
        """每次上锁覆盖上一次的记录；open 表示还没解锁。"""
        data = {"keyboard": self.keys, "mouse": self.clicks, "open": not self.unlocked}
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(tmp, self.path)
        except OSError as e:
            log("警告：触碰记录写不进去：%s" % e)

    def summary(self, reason):
        touched = self.keys + self.clicks
        if not touched:
            return "已解锁（%s）。期间没有人碰过键盘鼠标。" % reason
        first, last = (time.strftime("%H:%M:%S", time.localtime(x)) for x in (min(touched), max(touched)))
        return ("已解锁（%s）。期间有人碰过：键盘 %d 次，鼠标 %d 次，第一次 %s，最后一次 %s。"
                % (reason, len(self.keys), len(self.clicks), first, last))


def load_touches(path=None):
    """最近一次上锁期间的记录：{'keyboard': [时间戳...], 'mouse': [...]}。"""
    try:
        with open(path or TOUCH_PATH, encoding="utf-8") as f:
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


# ---------------- 设置和说明 ----------------

def parse_time(text):
    """'21:30' -> (21, 30)；'none' -> None。"""
    if text.lower() == "none":
        return None
    try:
        h, m = text.split(":")
        h, m = int(h), int(m)
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h, m
    except ValueError:
        pass
    raise ValueError(t("时间要写成 HH:MM（例如 21:30），或 none 关闭：%s", "use HH:MM (e.g. 21:30) or none: %s") % text)


def split_hotkey(text, mods, named, max_f):
    """'ctrl+alt+l' -> ({'ctrl','alt'}, 'l')。只检查写法，键码由各系统自己换。"""
    parts = [p.strip().lower() for p in text.split("+") if p.strip()]
    if not parts:
        raise ValueError(t("热键为空", "empty hotkey"))
    used, main = set(), None
    for p in parts:
        if p in mods:
            used.add(mods[p])
            continue
        if main is not None:
            raise ValueError(t("只能有一个主键：%s", "only one main key allowed: %s") % text)
        if not ((len(p) == 1 and p.isascii() and p.isalnum()) or p in named
                or (p[0] == "f" and p[1:].isdigit() and 1 <= int(p[1:]) <= max_f)):
            raise ValueError(t("不认识的键：%s", "unknown key: %s") % p)
        main = p
    if main is None:
        raise ValueError(t("缺少主键：%s", "missing main key: %s") % text)
    return used, main


def pretty(hotkey):
    """'ctrl+alt+l' -> 'Ctrl+Alt+L'，给面板显示用。"""
    return "+".join(p.strip().capitalize() for p in hotkey.split("+") if p.strip())


def build_tips(lock_key, disarm_key, quit_key, at, way_out=None, name=pretty):
    """左下角面板的快捷键说明 [(按键, 中文, 英文)]；没启用的传 None，不会列出来。"""
    tips = [(name(lock_key), "马上锁上，盲打密码解锁", "Lock now; type your password blind to unlock")]
    if disarm_key:
        tips.append((name(disarm_key), "关掉自动上锁，到下次 %02d:%02d" % at, "Auto-lock off until next %02d:%02d" % at))
    if quit_key:
        tips.append((name(quit_key), "退出程序，下次登录恢复", "Quit until next sign-in"))
    tips.append(way_out or ("Ctrl+Alt+Del", "锁着也能按，可登出或重启", "Works while locked: sign out or restart"))
    return tips


# ---------------- 定时自动上锁 ----------------

class Schedule:
    """到点进入自动上锁模式（单向，直到有人按关闭热键）；模式中闲置 N 分钟就锁。"""

    def __init__(self, at, idle_minutes, state_path, is_locked, activity, beep=lambda: None, log=log):
        self.at = at
        self.idle_secs = idle_minutes * 60
        self.state_path = state_path
        self.is_locked, self.activity, self.beep, self.log = is_locked, activity, beep, log
        self.state = self._load()
        self.was_locked = False
        self.resume = self.armed  # 启动时已在模式中（重启 / 重新登录）：没锁就马上锁，不看闲置

    def _load(self):
        try:
            with open(self.state_path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save(self):
        try:
            with open(self.state_path, "w", encoding="utf-8") as f:
                json.dump(self.state, f)
        except OSError as e:
            self.log("警告：状态文件写不进去：%s" % e)

    @property
    def armed(self):
        return bool(self.state.get("armed"))

    def describe(self):
        return "每天 %02d:%02d 自动上锁，模式中闲置 %g 分钟再锁" % (self.at[0], self.at[1], self.idle_secs / 60)

    def disarm(self):
        if not self.armed:
            self.log("现在不在自动上锁模式，无需关闭")
            return
        self.state["armed"] = False
        self._save()
        self.log("已手动关闭自动上锁模式（下次 %02d:%02d 重新开始）" % self.at)
        self.beep()

    def tick(self, lock):
        now = datetime.datetime.now()
        today = now.date().isoformat()
        start = now.replace(hour=self.at[0], minute=self.at[1], second=0, microsecond=0)
        locked = self.is_locked()
        if self.was_locked and not locked:
            self.activity.touch()  # 其它途径解锁的，也从解锁时开始算闲置
        self.was_locked = locked
        resume, self.resume = self.resume, False

        if now >= start and self.state.get("last_arm_date") != today:
            self.state.update(armed=True, last_arm_date=today)
            self._save()
            self.log("到 %02d:%02d，进入自动上锁模式" % self.at)
            if not locked:
                lock("定时到点自动上锁")
            return
        if self.armed and not locked and self.activity.idle_seconds() >= self.idle_secs:
            lock("自动上锁模式中闲置 %g 分钟，自动上锁" % (self.idle_secs / 60))
        elif self.armed and not locked and resume:
            lock("启动时仍在自动上锁模式，马上上锁")
