"""Mac 实测：真的拦截、解锁、面板。会锁键盘鼠标几秒，只在 GitHub 的 Mac 上跑，不要在自己电脑上跑。
没有人按键盘，所以用带标记的注入事件冒充「实体」；真正的实体键盘要有人在 Mac 前试。
"""
import json
import os
import random
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "mac")]
sys.dont_write_bytecode = True
if not os.environ.get("CI"):
    sys.exit("只在 CI 上跑：会锁住键盘鼠标")
D = tempfile.mkdtemp()
os.environ["HOME"] = D
import ctypes as C

import core
import guard_mac as g
import lang
import macos as mac
import panel_mac as pm

SHOTS = os.path.join(ROOT, "shots")
os.makedirs(SHOTS, exist_ok=True)
TAG = 777
mouse_event = mac.sig(mac.AX, "CGEventCreateMouseEvent", mac.P, mac.P, C.c_uint32, mac.Point, C.c_uint32)
set_field = mac.sig(mac.AX, "CGEventSetIntegerValueField", None, mac.P, C.c_uint32, C.c_int64)
height = mac.sig(mac.AX, "CGDisplayPixelsHigh", C.c_size_t, C.c_uint32)(mac.sig(mac.AX, "CGMainDisplayID", C.c_uint32)())


def key(c, human=False, flags=0, both=True):
    code = c if isinstance(c, int) else mac.US_KEYS[c]
    for down in (True, False)[:2 if both else 1]:
        ev = mac.key_event(None, code, down)
        mac._set_flags(ev, flags)
        if human:
            set_field(ev, mac.F_TAG, TAG)
        mac.post_event(0, ev)


def mouse(kind, x, y, human=False):
    ev = mouse_event(None, kind, mac.Point(x, y), 0)
    if human:
        set_field(ev, mac.F_TAG, TAG)
    mac.post_event(0, ev)


def drive(steps):
    """在真正的主循环里一步步跑；steps 是生成器，yield 等几秒。"""
    app = mac.app()

    def go():
        try:
            wait = next(steps)
        except StopIteration:
            print("PASS", flush=True)
            os._exit(0)
        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(1)
        mac.Timer(wait, go, repeat=False)
    mac.Timer(.1, go, repeat=False)
    mac.send(app, "run")


def tap_lock(panel):
    x, w = panel.layout.buttons["lock"][:2]
    x, y = panel.spot[0] + x + w / 2, height - (panel.spot[1] + pm.BAR_H / 2)
    for kind in (5, 1, 2):
        mouse(kind, x, y)


def shot(name, w=640, h=360):
    subprocess.run(["/usr/sbin/screencapture", "-x", "-R", "0,%d,%d,%d" % (height - h, w, h), os.path.join(SHOTS, name + ".png")])


def red_box(name, panel, w=640):
    """截图里面板卡片内部，红色从左到右占哪一段（点）。卡片外面是桌面，不看。"""
    png, bmp = os.path.join(SHOTS, name + ".png"), os.path.join(D, name + ".bmp")
    subprocess.run(["/usr/bin/sips", "-s", "format", "bmp", png, "--out", bmp], stdout=subprocess.DEVNULL, check=True)
    b = open(bmp, "rb").read()
    num = lambda i, n: int.from_bytes(b[i:i + n], "little", signed=True)
    start, width, rows, size = num(10, 4), num(18, 4), num(22, 4), num(28, 2) // 8
    stride, k = (width * size + 3) // 4 * 4, width / w
    left, low = panel.spot
    xs = []
    for up in range(int((low + 2) * k), int((low + panel.size[1] - 2) * k)):      # 从屏幕底边往上数
        y = up if rows > 0 else -rows - 1 - up                                    # BMP 通常从下往上存
        for x in range(int((left + 2) * k), int((left + panel.size[0] - 2) * k)):
            i = start + y * stride + x * size
            if b[i + 2] > 200 and b[i] < 110 and b[i + 1] < 110:
                xs.append(x / k)
    return (min(xs), max(xs)) if xs else None


def lock_steps():
    real = mac.physical
    mac.physical = lambda ev: mac.event_field(ev, mac.F_TAG) == TAG
    core.save_password("abc123", core.CONFIG_PATH)
    args = type("A", (), dict(hotkey="ctrl+alt+l", quit_hotkey="none", auto_lock_at="none", idle_minutes=15,
                              disarm_hotkey="ctrl+alt+u", state_file=core.STATE_PATH, dry_run=False))
    d = g.Daemon(args, g.parse_hotkey("ctrl+alt+l"), None, None, None)
    assert d.ok, "热键注册失败"
    assert mac.key_code_of("l") == 37 and mac.key_code_of("q") == 12
    assert g.symbols("ctrl+alt+l") == "⌃⌥L"
    reached = []
    out = mac.Tap(lambda k, ev: reached.append((k, mac.event_field(ev, mac.F_TAG))), block=False)
    # 排在最后面听：拦截之后还剩什么
    out.port = mac._tap_new(1, 1, 1, sum(1 << i for i in mac.INPUT_TYPES), out._cb, None)
    mac._source_add(mac._loop(), mac._port_source(None, out.port, 0), mac._common)
    d._ready()
    yield .5
    assert os.path.exists(g.STATUS_PATH)

    for code, flags in ((59, 0x40000), (58, 0xC0000)):   # 像人一样：先按住 ⌃ ⌥，再按 L，再松开
        ev = mac.key_event(None, code, True)
        mac._set_flags(ev, flags)
        mac.post_event(0, ev)
    yield .1
    key("l", flags=0xC0000)
    yield .3
    assert d.waiting and not d.guard, "热键没反应，或没等松开就锁了 %s" % d.waiting
    for code, flags in ((58, 0x40000), (59, 0)):
        ev = mac.key_event(None, code, False)
        mac._set_flags(ev, flags)
        mac.post_event(0, ev)
    yield .6
    print("热键上锁:", bool(d.guard), "按着:", mac.modifiers_down())
    assert d.guard, "热键没触发上锁"
    assert subprocess.run(["pgrep", "-f", "caffeinate -di"], stdout=subprocess.PIPE).stdout
    del reached[:]
    mouse(5, 300, 300)
    yield .5
    del reached[:]
    for c in "xyz":
        key(c, human=True)
    key(56, human=True)                       # Shift
    mouse(5, 600, 500, human=True)
    mouse(1, 600, 500, human=True)
    mouse(2, 600, 500, human=True)
    yield .5
    p = mac.cursor_at()
    print("人按的有没有漏:", reached, "光标", p.x, p.y)
    assert not reached, "漏了"
    assert abs(p.x - 300) < 2 and abs(p.y - 300) < 2, "光标被移动了"
    for i in range(12):                        # 停一下、推一下，反复试
        yield random.choice((.05, .3, 1.3))
        mouse(5, 600 + i, 500, human=True)
        yield random.choice((.2, .5))
        p = mac.cursor_at()
        assert abs(p.x - 300) < 2 and abs(p.y - 300) < 2, ("光标被移动了", i, p.x, p.y)
    yield 1.3
    mac.warp_cursor(mac.Point(200, 200))       # 没人推鼠标时，自动化直接搬光标：半秒后以新位置为准
    yield 1.9
    mouse(5, 600, 500, human=True)
    yield .4
    p = mac.cursor_at()
    assert abs(p.x - 200) < 2, ("没跟上自动化搬的位置", p.x)
    del reached[:]
    key(105)
    mouse(5, 320, 330)
    yield .4
    p = mac.cursor_at()
    print("程序发的放行:", [k for k, _ in reached], "光标", p.x, p.y)
    assert [k for k, _ in reached if k in (10, 11)] == [10, 11] and abs(p.x - 320) < 2
    for c in "abc123":                         # 程序打密码不能解锁
        key(c)
    yield .4
    assert d.guard, "注入的密码不该解锁"
    mouse(5, 320, 330)
    yield .7
    mouse(5, 2, height - 2, human=True)
    yield 1
    assert not d.panel.on_screen, "锁着时人推鼠标不该叫出面板"
    mouse(5, 2, height - 2)
    yield 1.5
    assert d.panel.on_screen and d.panel.locked and list(d.panel.layout.buttons) == ["lock", "tips", "skin", "lang"]
    shot("locked")
    tap_lock(d.panel)
    yield .5
    assert d.guard, "红色的锁点了不该解锁"
    yield 5
    assert not d.panel.on_screen, "鼠标停住后应该消失"
    mouse(5, 6, height - 6, human=True)
    yield 1
    assert not d.panel.on_screen, "光标停在角落时，人推鼠标不该叫出面板"
    print("锁着时的面板: ok")
    n = len(d.guard.rec.keys)
    for c in "abc123":
        key(c, human=True)
    yield .6
    assert not d.guard, "密码没解锁"
    got = core.load_touches()
    print("解锁后次数:", {k: len(v) for k, v in got.items()}, "锁着时", n)
    assert (len(got["keyboard"]), len(got["mouse"])) == (n, 1) and n == 4, n
    del reached[:]
    key("x", human=True)
    yield .4
    assert [k for k, _ in reached] == [10, 11], "解锁后没恢复"

    mac.sig(mac.CARBON, "EnableSecureEventInput", C.c_int32)()
    d.lock("测试")
    yield .3
    assert not d.is_locked(), "安全输入开着不该上锁"
    print("密码框开着时拒绝上锁: ok")
    mac.sig(mac.CARBON, "DisableSecureEventInput", C.c_int32)()
    yield .2
    d.lock("测试")
    yield .4
    assert d.guard
    allowed, mac.allowed = mac.allowed, lambda ask=False: False
    yield 1.4
    assert not d.guard, "权限被关掉应该马上解开"
    mac.allowed = allowed
    print("权限被关掉时解开: ok")
    mouse(5, 2, height - 2)
    yield 1.5
    assert d.panel.on_screen and not d.panel.locked
    tap_lock(d.panel)                          # 点面板上的锁
    yield 1
    assert d.guard and d.panel.locked, "点锁图标没上锁"
    print("点图标上锁: ok")
    d.guard.paused = True
    d.guard.checked = time.monotonic() + 9
    del reached[:]
    key("x", human=True)
    yield .3
    assert [k for k, _ in reached] == [10, 11], "系统锁屏时应该放行"
    d.guard.finish("测试")
    times = []
    t0 = time.perf_counter()
    ev = mac.key_event(None, 0, True)
    r = core.Recorder(json.load(open(core.CONFIG_PATH)), os.path.join(D, "x"))
    for _ in range(2000):
        real(ev), mac.event_char(ev)
    print("每个事件 %.3f ms" % ((time.perf_counter() - t0) / 2))
    print(open(core.LOG_PATH, encoding="utf-8").read())


def panel_steps():
    now = time.time()
    data = {"keyboard": [now - i * 47 for i in range(17)], "mouse": [now - 86400, now - 5, now - 3]}
    json.dump(dict(data, open=False), open(core.TOUCH_PATH, "w"))
    tips = core.build_tips("ctrl+alt+l", "ctrl+alt+u", "ctrl+alt+q", (21, 0),
                           ("⏻", "长按电源键可强制关机", "Hold the power button to force shut down"), g.symbols)
    lang.set_lang("en")
    locked, moves, locks = [False], [0], []
    p = pm.Panel(lambda: locked[0], tips, lock=lambda: locks.append(1), remote_moves=lambda: moves[0])
    errs = []
    pm.log = core.log = lambda m: (errs.append(m), print(m))
    mac.log = pm.log

    def at(name):
        x, w = p.layout.buttons[name][:2]
        return p.spot[0] + x + w / 2, height - (p.spot[1] + pm.BAR_H / 2)

    def click(name):
        x, y = at(name)
        mouse(5, x, y)
        mouse(1, x, y)
        mouse(2, x, y)
    gaps, tick, last = [], p._tick, [time.monotonic()]

    def timed():
        now = time.monotonic()
        gaps.append(now - last[0])
        a = time.monotonic()
        tick()
        last[0] = now
        if time.monotonic() - a > .2:
            print("慢的一帧 %.2f 秒" % (time.monotonic() - a))
    p._tick = timed

    def settle(cond):
        """测试机很慢，最多等 4 秒"""
        for _ in range(80):
            if cond() and not p.grow:
                break
            yield .05
        yield .15
    print("液态玻璃:", bool(mac.cls("NSGlassEffectView")))
    mouse(5, 500, 300)
    yield .5
    assert not p.on_screen
    mouse(5, 1, height - 1)
    yield from settle(lambda: p.on_screen and p.alpha == 1)
    assert p.on_screen, "到角落没出现"
    for dark in (False, True):
        mac.send(mac.send("NSApplication", "sharedApplication"), "setAppearance:",
                 mac.send("NSAppearance", "appearanceNamed:", mac.nsstr("NSAppearanceNameDarkAqua" if dark else "NSAppearanceNameAqua")), ret=None)
        for skin in ("minimal", "glass"):
            if p.skin != skin:
                click("skin")
                yield from settle(lambda: p.skin == skin)
            assert p.skin == skin == pm.saved_skin(), (p.skin, skin)
            for part in ("keyboard", "mouse", "tips"):
                click(part)
                yield from settle(lambda: p.opened == part)
                if p.opened != part:
                    shot("FAIL")
                    print("shown", p.shown, p.on_screen, p.size, p.alpha, p.clicks, at(part), mac.cursor_at().x, mac.cursor_at().y)
                assert p.opened == part, (p.opened, part)
                shot("%s-%s-%s-%s" % (skin, "dark" if dark else "light", part, lang.get_lang()))
            click("lang")
            yield .5
            shot("%s-%s-tips-%s" % (skin, "dark" if dark else "light", lang.get_lang()))
            click("lang")
            yield .3
            click("tips")
            yield from settle(lambda: p.opened is None)
            assert p.opened is None and p.size == (p.layout.w, p.layout.h)
    print("两帧之间最长 %.2f 秒，一般 %.3f 秒" % (max(gaps), sorted(gaps)[len(gaps) // 2]))
    for _ in range(150):
        click(random.choice(list(p.layout.buttons)))
        yield .02
    yield 1.5
    assert p.on_screen and p.size == (p.layout.w, p.layout.h), "乱点之后不正常"
    for bad in ("", "[]"):
        open(core.TOUCH_PATH, "w").write(bad)
        p.relayout()
        yield .3
        assert list(p.layout.buttons) == ["lock", "tips", "skin", "lang"]
    if p.skin != "minimal":       # 玻璃会透出桌面的颜色，不透明的卡片才看得准
        click("skin")
        yield from settle(lambda: p.skin == "minimal")
    assert p.skin == "minimal"
    shot("open-panel")
    assert red_box("open-panel", p) is None, "没锁时不该有红色"
    del locks[:]
    click("lock")
    yield .5
    assert locks == [1], locks
    locked[0] = True
    yield .5
    assert p.on_screen and p.layout.locked, "上锁后应该当场变红"
    shot("locked-panel")
    box = red_box("locked-panel", p)
    print("红色的范围:", box)
    x, w = p.layout.buttons["lock"][:2]
    assert box and p.spot[0] + x <= box[0] and box[1] <= p.spot[0] + x + w, "锁图标没画成红色"
    click("lock")
    yield .5
    assert locks == [1], "红色的点了不该有反应"
    yield 4.5
    assert not p.on_screen, "锁着时停住应该消失"
    mouse(5, 1, height - 1)
    yield .5
    assert not p.on_screen, "锁着时没有程序动光标，不该出现"
    moves[0] += 1
    yield .8
    assert p.on_screen, "锁着时远程移到角落应该出现"
    locked[0] = False
    yield .4
    mouse(5, 700, 300)
    yield .8
    assert not p.on_screen, "移开应该消失"
    import resource
    a = resource.getrusage(resource.RUSAGE_SELF)
    yield 3
    b = resource.getrusage(resource.RUSAGE_SELF)
    print("平时占 CPU %.2f%%  内存 %d MB" % ((b.ru_utime + b.ru_stime - a.ru_utime - a.ru_stime) / 3 * 100, b.ru_maxrss >> 20))
    assert not errs, errs


drive({"lock": lock_steps, "panel": panel_steps}[sys.argv[1]]())
