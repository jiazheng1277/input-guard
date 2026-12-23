# -*- coding: utf-8 -*-
"""
install.py — Mac 版安装 / 改设置 / 卸载。用 install.sh 启动，不需要 sudo。

程序复制到 ~/Library/Application Support/InputGuard，这样仓库放在哪里、之后删不删都没关系
（而且「文稿」文件夹受系统保护，后台程序读不了）。
退出码：0 成功；1 失败或取消；2 已装好，还差用户打开「辅助功能」开关。
"""
import argparse
import os
import plistlib
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path[:0] = [HERE, REPO]
sys.dont_write_bytecode = True

import core
from lang import t

LABEL = "com.inputguard.agent"
HOME = core.HOME
APP_DIR = os.path.join(HOME, "Library", "Application Support", "InputGuard")
PLIST = os.path.join(HOME, "Library", "LaunchAgents", LABEL + ".plist")
LOCK_APP = os.path.join(HOME, "Applications", "Input Guard.app")
ERR = os.path.join(HOME, "input_guard_err.txt")
STATUS = os.path.join(HOME, ".input_guard_status")
FILES = ["core.py", "lang.py", "mac/macos.py", "mac/guard_mac.py", "mac/panel_mac.py"]
PYTHON = "/usr/bin/python3"   # 苹果签名的，权限不会因为更新而失效
DOMAIN = "gui/%d" % os.getuid()
SETTINGS = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"


def run(*cmd):
    return subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def stop():
    run("/bin/launchctl", "bootout", "%s/%s" % (DOMAIN, LABEL))
    for _ in range(50):   # 等它真的停下来，否则马上再启动会失败
        if run("/bin/launchctl", "print", "%s/%s" % (DOMAIN, LABEL)).returncode:
            return
        time.sleep(.1)


def ask_hidden(text):
    """系统对话框，输入显示成圆点。取消返回 None。"""
    script = ('on run a\nactivate\nset r to display dialog (item 1 of a) default answer "" with hidden answer '
              'with title "Input Guard" buttons {item 2 of a, "OK"} default button "OK" cancel button (item 2 of a)\n'
              'return text returned of r\nend run')
    r = subprocess.run(["/usr/bin/osascript", "-e", script, text, t("取消", "Cancel")],
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return None if r.returncode else r.stdout.decode("utf-8").rstrip("\n")


def set_password():
    rule = t("设一个解锁密码：字母和数字，至少 6 位，不分大小写。\n解锁时是盲打，没有输入框。",
             "Choose an unlock password: letters and digits, at least 6, case does not matter.\n"
             "You will type it blind to unlock; there is no input box.")
    note = ""
    while True:
        pw = ask_hidden(note + rule)
        if pw is None:
            return False
        pw = pw.strip().lower()
        if not core.password_ok(pw):
            note = t("密码不符合要求。\n\n", "That password does not fit the rules.\n\n")
            continue
        again = ask_hidden(t("再输一次：", "Type it again:"))
        if again is None:
            return False
        if again.strip().lower() == pw:
            core.save_password(pw)
            os.chmod(core.CONFIG_PATH, 0o600)
            return True
        note = t("两次不一样，重新设。\n\n", "They did not match. Try again.\n\n")


def status():
    try:
        with open(STATUS) as f:
            return f.read().split()[0]
    except (OSError, IndexError):
        return ""


def install(args):
    check = [PYTHON, os.path.join(HERE, "guard_mac.py")]
    for flag, value in (("--check", args.hotkey), ("--check", args.quit_hotkey), ("--check", args.disarm_hotkey),
                        ("--check-time", args.auto_lock_at)):
        if value.lower() != "none":
            r = run(*check, flag, value)
            if r.returncode:
                print(r.stdout.decode("utf-8", "replace").strip())
                return 1
    if args.idle_minutes <= 0:
        print(t("闲置分钟必须大于 0", "idle minutes must be above 0"))
        return 1
    if args.set_password or not os.path.exists(core.CONFIG_PATH):
        print(t("请在弹出的窗口里设解锁密码…", "Set the unlock password in the window that opened..."), flush=True)
        if not set_password():
            print(t("没有设密码，安装取消。", "No password set; installation cancelled."))
            return 1

    stop()
    os.makedirs(APP_DIR, exist_ok=True)
    for f in FILES:
        shutil.copyfile(os.path.join(REPO, f), os.path.join(APP_DIR, os.path.basename(f)))
    os.makedirs(os.path.dirname(PLIST), exist_ok=True)
    with open(PLIST, "wb") as f:
        plistlib.dump({
            "Label": LABEL,
            "ProgramArguments": [PYTHON, "-B", os.path.join(APP_DIR, "guard_mac.py"),
                                 "--hotkey", args.hotkey, "--quit-hotkey", args.quit_hotkey,
                                 "--auto-lock-at", args.auto_lock_at, "--idle-minutes", "%g" % args.idle_minutes,
                                 "--disarm-hotkey", args.disarm_hotkey],
            "RunAtLoad": True,
            "KeepAlive": {"SuccessfulExit": False},   # 出错会自动重启；用热键退出就不重启
            "ProcessType": "Interactive",
            "LimitLoadToSessionType": "Aqua",
            "EnvironmentVariables": {"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
            "StandardOutPath": "/dev/null", "StandardErrorPath": ERR}, f)
    if args.no_app_icon:
        shutil.rmtree(LOCK_APP, ignore_errors=True)
    else:
        os.makedirs(os.path.dirname(LOCK_APP), exist_ok=True)
        shutil.rmtree(LOCK_APP, ignore_errors=True)
        run("/usr/bin/osacompile", "-o", LOCK_APP, "-e",
            'do shell script "/bin/launchctl kill SIGUSR1 gui/$(/usr/bin/id -u)/%s"' % LABEL)
    if os.path.exists(STATUS):
        os.remove(STATUS)
    r = run("/bin/launchctl", "bootstrap", DOMAIN, PLIST)
    if r.returncode:
        print(t("启动失败：", "Could not start: ") + r.stdout.decode("utf-8", "replace").strip())
        return 1

    end = time.time() + 20
    while not status() and time.time() < end:
        time.sleep(.2)
    if not status():
        print(t("启动失败，看 %s 和 %s", "Did not start; see %s and %s") % (ERR, core.LOG_PATH))
        return 1
    if status() == "waiting":
        run("/usr/bin/open", SETTINGS)
        print(t("最后一步：在打开的「辅助功能」页面里，把 Python 的开关打开（要输入 Mac 的开机密码）。等待中…",
                "Last step: on the Accessibility page that opened, turn on the switch next to Python "
                "(macOS asks for your login password). Waiting..."), flush=True)
        end = time.time() + args.wait
        while status() != "ready" and time.time() < end:
            time.sleep(.5)
        if status() != "ready":
            print(t("已装好，但开关还没打开。打开后会自动开始，不用重装。",
                    "Installed, but the switch is still off. It starts by itself once you turn it on."))
            return 2
    print(t("安装成功。按 %s 上锁，盲打密码解锁。", "Installed. Press %s to lock; type your password blind to unlock.") % args.hotkey)
    return 0


def uninstall():
    stop()
    for path in (PLIST, STATUS):
        if os.path.exists(path):
            os.remove(path)
    shutil.rmtree(APP_DIR, ignore_errors=True)
    shutil.rmtree(LOCK_APP, ignore_errors=True)
    print(t("已卸载。密码和记录还留在个人文件夹（.input_guard*）。「辅助功能」里 Python 的开关可以自己关掉。",
            "Uninstalled. Your password hash and records stay in your home folder (.input_guard*). "
            "You can turn off the Python switch under Accessibility."))
    return 0


def main():
    ap = argparse.ArgumentParser(prog="install.sh", description="Install Input Guard on macOS")
    ap.add_argument("--hotkey", default="ctrl+alt+l", help="lock hotkey (default ctrl+alt+l; alt = Option)")
    ap.add_argument("--quit-hotkey", default="ctrl+alt+q", help="hotkey that quits the daemon, or none")
    ap.add_argument("--auto-lock-at", default="none", metavar="HH:MM", help="daily auto-lock time, or none")
    ap.add_argument("--idle-minutes", type=float, default=15)
    ap.add_argument("--disarm-hotkey", default="ctrl+alt+u", help="turns auto-lock off for the day")
    ap.add_argument("--set-password", action="store_true", help="choose a new password")
    ap.add_argument("--no-app-icon", action="store_true", help="no lock icon in ~/Applications")
    ap.add_argument("--wait", type=int, default=300, help="seconds to wait for the Accessibility switch")
    ap.add_argument("--uninstall", action="store_true")
    args = ap.parse_args()
    return uninstall() if args.uninstall else install(args)


if __name__ == "__main__":
    sys.exit(main())
