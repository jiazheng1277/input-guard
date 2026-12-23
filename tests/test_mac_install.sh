#!/bin/bash
# 在 GitHub 的一次性 Mac 上走一遍安装、授权、改设置、卸载。不要在自己电脑上跑。
[ -n "$CI" ] || { echo "CI only"; exit 1; }
fail() { echo "FAIL: $1"; tail -20 ~/input_guard_log.txt ~/input_guard_err.txt 2>/dev/null; exit 1; }
L=gui/$(id -u)/com.inputguard.agent
defaults write -g AppleLanguages -array en
./install.sh --hotkey ctrl+foo; [ $? = 1 ] || fail "bad hotkey accepted"
# 密码窗口：用测试密码，冒充用户打字
mkdir -p shots
/usr/bin/python3 - <<'PY' &
import subprocess, sys, time; sys.path[:0] = [".", "mac"]; import macos as mac
for n, word in enumerate(("abc", "abc123", "abc123")):
    while not mac.secure_input(): time.sleep(.1)     # 密码框准备好了才打
    time.sleep(.5)
    subprocess.call(["screencapture", "-x", "shots/password-%d.png" % n])
    for c in word:
        for d in (True, False): mac.post_event(0, mac.key_event(None, mac.US_KEYS[c], d)); time.sleep(.02)
    for d in (True, False): mac.post_event(0, mac.key_event(None, 36, d))
    while mac.secure_input(): time.sleep(.05)
PY
./install.sh --hotkey ctrl+alt+l --wait 3 & pid=$!
(sleep 60; kill $pid 2>/dev/null) &
wait $pid; code=$?; echo "install exit $code (2 = waiting for permission)"
[ -f ~/.input_guard.json ] || fail "password window"
grep -q abc123 ~/.input_guard.json && fail "plain password saved"
[ $code = 2 ] || fail "expected 2"
sleep 2; screencapture -x shots/permission.png
# 只在这台一次性测试机上代替用户打开「辅助功能」开关
PY=$(/usr/bin/python3 -c 'import sys,os;print(os.path.realpath(sys.executable))'); echo "python: $PY"; ps -axo command | grep "[g]uard_mac.py"
for c in "com.apple.python3|0" "$PY|1" "$(ps -axo command | grep '[g]uard_mac.py' | sed 's/ -B .*//')|1"; do
  sudo sqlite3 "/Library/Application Support/com.apple.TCC/TCC.db" "INSERT OR REPLACE INTO access (service,client,client_type,auth_value,auth_reason,auth_version,indirect_object_identifier,flags,last_modified) VALUES ('kTCCServiceAccessibility','${c%|*}',${c#*|},2,4,1,'UNUSED',0,strftime('%s','now'));" || echo "grant failed"
done
sudo pkill tccd; pkill tccd; sleep 1; echo "live: $(cat ~/.input_guard_status)"; launchctl kickstart -k $L
for i in $(seq 1 30); do grep -q ready ~/.input_guard_status && break; sleep .5; done
cat ~/.input_guard_status; echo; grep -q ready ~/.input_guard_status || fail "did not start after the permission was granted"
echo "== lock from the icon, then uninstall while locked"
open "$HOME/Applications/Input Guard.app"; sleep 3; tail -2 ~/input_guard_log.txt; tail -1 ~/input_guard_log.txt | grep -q 已上锁 || fail "icon did not lock"
echo "== change settings"; ./install.sh --hotkey cmd+shift+f12 --auto-lock-at 23:59 --no-app-icon || fail "reinstall"
tail -1 ~/input_guard_log.txt; [ -d "$HOME/Applications/Input Guard.app" ] && fail "icon still there"
echo "== crash restarts"; old=$(cut -d' ' -f2 ~/.input_guard_status); kill -9 "$old"; for i in $(seq 1 30); do sleep .5; [ "$(cut -d' ' -f2 ~/.input_guard_status)" != "$old" ] && break; done
[ "$(cut -d' ' -f2 ~/.input_guard_status)" != "$old" ] || fail "not restarted"
./install.sh --uninstall || fail uninstall
launchctl print $L >/dev/null 2>&1 && fail "still running"; pgrep -f guard_mac.py && fail "process left"
ls "$HOME/Library/Application Support/InputGuard" 2>/dev/null && fail "files left"
echo "== err log"; cat ~/input_guard_err.txt; echo PASS
