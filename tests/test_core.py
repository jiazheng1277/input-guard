"""共用逻辑的测试，Windows / Mac 都能跑：python tests/test_core.py"""
import datetime
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core
import lang

D = tempfile.mkdtemp()
lang.LANG_PATH = os.path.join(D, "lang")
core.LOG_PATH = os.path.join(D, "log")
core.log.__globals__["print"] = lambda *a, **k: None
T = os.path.join(D, "touch.json")
CFG = os.path.join(D, "cfg.json")


def test_password_and_counts():
    assert core.password_ok("abc123") and not core.password_ok("abc12") and not core.password_ok("abc 123")
    core.save_password("abc123", CFG)
    cfg = json.load(open(CFG))
    assert "abc123" not in json.dumps(cfg)

    def type_(r, text, start=0):
        done = False
        for i, c in enumerate(text):
            done = r.key_down(c, c if c.isalnum() else None)
            r.key_up(c)
        return done

    r = core.Recorder(cfg, T)
    assert type_(r, "abc123") and r.unlocked and not r.keys            # 只输密码：不算有人碰
    r.save()
    r = core.Recorder(cfg, T)
    assert not r.keys
    r.click()
    for _ in range(5):
        r.key_down("shift", None)                                      # 按住不放只算一次
    r.key_up("shift")
    assert not type_(r, "zzz") and type_(r, "abc123")
    assert (len(r.keys), len(r.clicks)) == (4, 1)
    r.save()
    got = core.load_touches(T)
    assert (len(got["keyboard"]), len(got["mouse"])) == (4, 1)
    assert core.unfinished_touches(T) == ([], [])                      # 正常解锁后重新计
    r = core.Recorder(cfg, T)
    r.click()
    r.save()
    assert len(core.Recorder(cfg, T).clicks) == 1                      # 锁着时被重启：接着算
    for bad in ("", "[]", '{"keyboard": 5}'):
        open(T, "w").write(bad)
        assert core.load_touches(T) == {"keyboard": [], "mouse": []}


def test_text():
    now = time.time()
    lang.set_lang("en")
    assert core.headline("keyboard", 17) == "Keyboard Pressed 17 Times" and core.headline("mouse", 1) == "Mouse Clicked 1 Time"
    rows = core.time_rows([now - i * 61 for i in range(500)])
    assert len(rows) == core.MAX_ROWS and rows[-1][0] == "Earlier"
    assert sum(int(n[1:]) for _, n in rows) == 500
    lang.set_lang("zh")
    assert core.headline("mouse", 2) == "鼠标被点了 2 次"


def test_settings():
    assert core.parse_time("21:30") == (21, 30) and core.parse_time("none") is None
    mods, named = {"ctrl": "ctrl", "alt": "alt"}, {"space": 1}
    assert core.split_hotkey("Ctrl+Alt+L", mods, named, 24) == ({"ctrl", "alt"}, "l")
    for bad in ("", "ctrl", "ctrl+a+b", "ctrl+foo", "f99"):
        try:
            core.split_hotkey(bad, mods, named, 24)
        except ValueError:
            continue
        raise AssertionError(bad)
    for bad in ("24:00", "9", "a:b"):
        try:
            core.parse_time(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


class Activity:
    idle = 0

    def touch(self):
        self.idle = 0

    def idle_seconds(self):
        return self.idle


def test_schedule():
    state = os.path.join(D, "state.json")
    now = datetime.datetime.now()
    today = now.date().isoformat()
    locked, got, act = [False], [], Activity()

    def new(saved, at):
        del got[:]
        json.dump(saved, open(state, "w"))
        return core.Schedule(at, 15, state, lambda: locked[0], act, log=lambda m: None)

    past, future = (0, 0), (23, 59)
    s = new({}, past)
    s.tick(got.append)
    s.tick(got.append)
    assert len(got) == 1 and s.armed                                   # 到点锁一次
    act.idle = 901
    s.tick(got.append)
    assert len(got) == 2                                               # 闲置再锁
    s.disarm()
    s.tick(got.append)
    assert len(got) == 2 and not s.armed                               # 关掉后当天不再锁
    act.idle = 0
    s = new({"armed": True, "last_arm_date": today}, future)
    s.tick(got.append)
    s.tick(got.append)
    assert len(got) == 1                                               # 启动时仍在模式中：马上锁，只锁一次
    locked[0] = True
    s = new({"armed": True, "last_arm_date": today}, future)
    act.idle = 9999
    s.tick(got.append)
    assert not got
    locked[0] = False
    s.tick(got.append)
    assert not got and act.idle == 0                                   # 刚解锁：闲置重新算


if __name__ == "__main__":
    for name, f in sorted(globals().items()):
        if name.startswith("test_"):
            f()
            sys.stdout.write("ok %s\n" % name)
