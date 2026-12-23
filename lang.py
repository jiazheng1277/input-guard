# -*- coding: utf-8 -*-
"""lang.py — 界面语言：一次只显示一种。默认跟系统显示语言，左下角面板可以切换并记住。"""
import os
import sys

LANG_PATH = os.path.join(os.path.expanduser("~"), ".input_guard_lang")


def system_is_zh():
    if sys.platform == "darwin":
        import subprocess
        try:
            out = subprocess.run(["/usr/bin/defaults", "read", "-g", "AppleLanguages"],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5).stdout.decode()
            return out.replace("(", " ").replace('"', " ").split()[0].startswith("zh")
        except Exception:
            return False
    import ctypes
    return ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x04


_system_zh = None   # 只查一次


def get_lang():
    global _system_zh
    try:
        with open(LANG_PATH, encoding="ascii") as f:
            saved = f.read().strip()
        if saved in ("zh", "en"):
            return saved
    except (OSError, ValueError):
        pass
    if _system_zh is None:
        _system_zh = system_is_zh()
    return "zh" if _system_zh else "en"


def set_lang(lang):
    try:
        with open(LANG_PATH, "w", encoding="ascii") as f:
            f.write(lang)
    except OSError:
        pass


def t(zh, en):
    return zh if get_lang() == "zh" else en
