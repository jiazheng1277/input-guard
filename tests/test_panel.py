"""左下角面板的测试，只能在 Windows 上跑，不会真的上锁：python tests/test_panel.py"""
import json
import os
import sys
import tempfile
import time
from ctypes import wintypes

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lang
import touch_panel as tp

D = tempfile.mkdtemp()
lang.LANG_PATH = os.path.join(D, "lang")
lang.set_lang("zh")
T = os.path.join(D, "touch.json")
json.dump({"keyboard": [time.time()], "mouse": []}, open(T, "w"))
CORNER, NEAR, AWAY = (0, 1079), (1, 1078), (900, 300)


class World:
    """假的鼠标、时钟和锁；窗口和绘制是真的。"""

    def __init__(self, skin="minimal", locked=False):
        self.at, self.now, self.locked, self.locks = AWAY, 100.0, locked, 0
        tp.cursor = lambda: wintypes.POINT(*self.at)
        tp.monitor_at = lambda p: (wintypes.RECT(0, 0, 1920, 1080), wintypes.RECT(0, 0, 1920, 1040), 1.0)
        tp.animations_on = lambda: True
        tp.saved_skin = lambda: skin
        self.panel = tp.Panel(lambda: self.locked, [("Ctrl+Alt+L", "上锁", "Lock")], T, lock=self.lock)
        self.panel.clock = lambda: self.now
        self.run()

    def lock(self):
        self.locks += 1
        self.locked = True

    def run(self, seconds=.5):
        for _ in range(int(seconds / .05)):
            self.now += .05
            self.panel.tick()

    def move(self, to, seconds=.5):
        self.at = to
        self.run(seconds)
        return self.buttons()

    def buttons(self):
        return set(self.panel.layout.buttons) if self.panel.shown else None

    def icon(self):
        return self.panel.layout.buttons["lock"][2]

    def click(self, key):
        x, y, w, h = self.panel.button_box(key)
        self.move((x + w // 2, y + h // 2))
        self.panel.click(self.at[0] - self.panel.placed[0], self.at[1] - self.panel.placed[1])
        self.run()


def check_skin(skin):
    w = World(skin)
    if skin == "glass" and not w.panel.glass_ok:
        return sys.stdout.write("skip glass: no Direct3D 11\n")
    assert {"lock", "keyboard"} <= w.move(CORNER) and w.icon() == tp.LOCK_ICONS[False]
    place = w.panel.button_box("lock")
    w.click("lock")
    assert w.locks == 1 and w.icon() == tp.LOCK_ICONS[True]            # 当场变红，位置不动
    assert w.panel.button_box("lock") == place and "keyboard" not in w.buttons()
    w.click("lock")
    assert w.locks == 1 and w.locked                                   # 红色的点了没反应
    assert not w.panel.failed


def test_minimal():
    check_skin("minimal")


def test_glass():
    check_skin("glass")


def test_while_locked():
    w = World(locked=True)
    assert w.move(CORNER) and w.icon() == tp.LOCK_ICONS[True]          # 锁着时鼠标能动，就是远程：叫得出来
    assert w.move(CORNER, 5) is None                                   # 停着不动就自己消失
    assert w.move(NEAR) is not None                                    # 再动一下又出来
    w.locked = False
    w.run()
    assert w.icon() == tp.LOCK_ICONS[False]
    w = World()
    w.move(CORNER, 5)
    assert w.buttons()                                                 # 没锁时停着不会消失
    w.move(AWAY)
    assert w.buttons() is None


if __name__ == "__main__":
    for name, f in sorted(globals().items()):
        if name.startswith("test_"):
            f()
            sys.stdout.write("ok %s\n" % name)
