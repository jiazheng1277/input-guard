# -*- coding: utf-8 -*-
"""lang.py — 界面语言：一次只显示一种。默认跟 Windows 显示语言，左下角面板可以切换并记住。"""
import ctypes
import os

LANG_PATH = os.path.join(os.path.expanduser("~"), ".input_guard_lang")


def get_lang():
    try:
        with open(LANG_PATH, encoding="ascii") as f:
            saved = f.read().strip()
        if saved in ("zh", "en"):
            return saved
    except (OSError, ValueError):
        pass
    return "zh" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x04 else "en"


def set_lang(lang):
    try:
        with open(LANG_PATH, "w", encoding="ascii") as f:
            f.write(lang)
    except OSError:
        pass


def t(zh, en):
    return zh if get_lang() == "zh" else en
