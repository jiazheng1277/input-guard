# Instructions for AI agents

This repo installs Input Guard on Windows or macOS: a global hotkey that blocks the physical keyboard and mouse
while letting injected input through, until the user blind-types their password.

There is nothing to compile or download besides this repo. On a Mac, skip to [macOS](#macos); the rules below apply to both.

## Install for the user (Windows)

1. Ask the user which lock hotkey they want (default `ctrl+alt+l`). Valid format: any of
   `ctrl` / `alt` / `shift` / `win` + one key (`a-z`, `0-9`, `f1`-`f24`, `pause`, `space`, `home`,
   `end`, `insert`, `delete`, `pageup`, `pagedown`), joined with `+`. You can validate with
   `python hotkey_guard.py --check "<hotkey>"` (prints `ok`, exit 0).
   Also ask whether they want scheduled auto-lock, and at what time (`HH:MM`, e.g. `21:30`) and
   idle minutes (default 15). From that time each day it locks if not locked, then relocks after
   that many minutes of no *physical* input, until the user presses the disarm hotkey
   (default `ctrl+alt+u`). It never auto-unlocks. Validate with `python hotkey_guard.py --check-time "21:30"`.
2. Run from the repo root (absolute path, the repo must stay where it is; tasks point at it):
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 -Hotkey "<hotkey>" [-AutoLockAt 21:30 -IdleMinutes 15]
   ```
   Warn the user: if the install runs after today's `-AutoLockAt` time, or auto-lock mode is still on
   (`"armed": true` in `~/.input_guard_state.json`), it locks right away.
3. Tell the user, before running it, that they must:
   - click **Yes** on the UAC prompt, and
   - type the unlock password in the window that pops up (lowercase letters + digits, 6+ chars),
     only on first install or with `-SetPassword`.
4. The command waits for the elevated installer and prints the result. Exit code `0` = success.
   The result is also in `%USERPROFILE%\input_guard_install.txt`.

## macOS

1. Ask the same questions. Hotkeys: any of `ctrl` / `alt` (Option) / `shift` / `cmd` + one key (`a-z`, `0-9`, `f1`-`f20`, `space`,
   `home`, `end`, `delete`, `pageup`, `pagedown`). Validate with `/usr/bin/python3 mac/guard_mac.py --check "<hotkey>"`
   or `--check-time "21:30"`.
2. Tell the user, before running it, that they must:
   - type the unlock password in the window that opens (letters + digits, 6+), twice; only on first install or with `--set-password`
   - turn on the switch next to **python3** on the Accessibility page that opens, and that other background scripts run by
     Apple's Python may share that permission. **Only the user may do this. Do not click it, script it or edit the permission database.**
3. Run from the repo root, without `sudo`, with a timeout of at least 10 minutes:
   ```bash
   ./install.sh --hotkey "<hotkey>" [--auto-lock-at 21:30 --idle-minutes 15]
   ```
   Same warning as on Windows: it locks right away if auto-lock mode is on or the time has passed today.
   Exit `0` = running. `2` = installed, waiting for the switch; it starts by itself within a minute of being turned on.
   `1` = failed or cancelled. If it says command line tools are missing, the user clicks Install in the window, then run it again.
4. Check: `cat ~/.input_guard_status` says `ready`, and the log says `热键守护已启动`. Then ask the user to press any key and look for
   `已确认能认出实体键盘` in `~/input_guard_log.txt`. **If that line does not appear, tell the user not to rely on the lock**: physical
   keys are not recognised on that Mac. Please ask them to report it.
5. The Mac version has not been tried by a person on a real Mac yet. Say so. Before the first lock, have the user save
   their work, and tell them the way out: hold the power button.

Files are copied to `~/Library/Application Support/InputGuard`, so run `./install.sh` again after updating the repo.
Options left out go back to their defaults. Others: `--quit-hotkey`, `--disarm-hotkey`, `--no-app-icon`, `--uninstall`.

## Rules

`tests/test_mac.py` and `tests/test_mac_install.sh` lock the machine and change permissions. They are for GitHub's throwaway Macs only.


- **Never ask for, type, generate, or store the password.** The installer opens its own window
  for the user to type it; only a salted hash is saved to `~/.input_guard.json`.
- **Do not trigger the lock to "test" it** (no simulated hotkey, no running `input_guard.py`
  without `--test`). It blocks the user's keyboard and mouse. Ask the user to press the hotkey.
- To check it is running on Windows: `Get-ScheduledTask 'InputGuard*'` (Hotkey task should be `Running`),
  and the last line of `~/input_guard_log.txt` should say `热键守护已启动`.
- After install, tell the user: move the mouse to the bottom-left corner of the screen to see how many
  times the keyboard / mouse was touched during the most recent lock; click an icon for the times. The light
  bulb there lists what each hotkey does, the palette switches skins, and 中 / EN switches language. No setup needed.
- Lock failures land in `~/input_guard_err.txt`.

## Other commands (Windows)

| Goal | Flags |
| --- | --- |
| Change hotkey | `-Hotkey "..."` (re-run install; password kept, but omitted options reset to default, so repeat `-AutoLockAt` etc.) |
| Quit-daemon hotkey | `-QuitHotkey "..."` or `-QuitHotkey none` |
| Scheduled auto-lock | `-AutoLockAt 21:30 -IdleMinutes 15 [-DisarmHotkey "ctrl+alt+u"]`; omit to turn off |
| Reset password | `-SetPassword` |
| No desktop icon | `-NoDesktopIcon` |
| Uninstall | `-Uninstall` |
