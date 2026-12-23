# Input Guard

English | [中文](README.zh-CN.md)

A physical input lock for Windows. Press a hotkey and **the keyboard and mouse stop working for anyone
sitting at the computer**, while input sent by programs (automation scripts, remote control) keeps
working. Type your password blind to unlock.

- Global hotkey locks instantly, default `Ctrl+Alt+L`, configurable
- No window, no countdown, no UAC prompt (after the first install)
- Starts at every sign-in
- Optional daily auto-lock: locks at a set time, relocks after a while idle, until someone turns it off
- Double-clicking `InputGuard.vbs` on the desktop also locks
- Hidden corner panel: was the keyboard / mouse touched while locked, how many times, and when
- Log of every lock and unlock

## Install

Needs Windows 10/11 and Python 3 ([python.org](https://www.python.org/downloads/)). No other packages.

```powershell
git clone https://github.com/jiazheng1277/input-guard.git
cd input-guard
powershell -ExecutionPolicy Bypass -File install.ps1
```

1. Click **Yes** on the UAC prompt
2. Set an unlock password in the window that opens (lowercase letters and digits, 6+ characters).
   Only a salted hash is stored
3. Done. Press `Ctrl+Alt+L` to try it, then type your password blind to unlock

Using an AI agent? Give it this repo; [AGENTS.md](AGENTS.md) tells it what to do.

## Options

| Goal | Command |
| --- | --- |
| Change the lock hotkey | `install.ps1 -Hotkey "ctrl+shift+f12"` |
| Change / remove the hotkey that quits the daemon | `install.ps1 -QuitHotkey "ctrl+alt+q"` / `-QuitHotkey none` |
| Daily auto-lock | `install.ps1 -AutoLockAt 21:30 -IdleMinutes 15` |
| Change the hotkey that turns auto-lock off for the day | `install.ps1 -AutoLockAt 21:30 -DisarmHotkey "ctrl+alt+u"` |
| Turn daily auto-lock off | `install.ps1` (without `-AutoLockAt`) |
| Reset the password | `install.ps1 -SetPassword` |
| No desktop icon | `install.ps1 -NoDesktopIcon` |
| Uninstall | `install.ps1 -Uninstall` |

Put `powershell -ExecutionPolicy Bypass -File` in front of each. Re-running keeps your password, but
**any option you leave out goes back to its default**: if you use auto-lock, include `-AutoLockAt` every time.

Hotkeys: any of `ctrl` / `alt` / `shift` / `win` plus one key (`a-z`, `0-9`, `f1-f24`, `pause`, `space`,
`home`, `end`, `insert`, `delete`, `pageup`, `pagedown`), joined with `+`.

## Use

- **Lock**: press the hotkey, or double-click `InputGuard.vbs` on the desktop
- **Unlock**: type your password (there is no input box; case does not matter)
- **Quit the daemon**: `Ctrl+Alt+Q` (it starts again at the next sign-in)
- **Way out**: no program can block `Ctrl+Alt+Del`; sign out or restart from there

### See if anyone touched it

After unlocking, move the mouse to the **very bottom-left corner** of the screen. A small card fades
in with a keyboard and a mouse icon, each with a count. Click one to see the times; move away and it fades
out. It follows the Windows light / dark theme. Counts are for the
**most recent lock only** and refresh every time you unlock. No counts show if nobody touched it, and the
panel never shows while locked. No setup needed.

Click the light bulb for what each hotkey does, using the hotkeys you configured. The palette icon next to it
switches between two skins, Minimal and Liquid Glass, and is remembered. The 中 / EN button
switches language and is remembered; until then it follows the Windows display language.

Liquid Glass refracts what is behind the panel, so it takes a picture of that corner of the screen each time the
panel appears. The picture stays in memory and is never saved or sent. If Direct3D 11 is unavailable, only
Minimal is offered.

Only counts and times are recorded, **never which keys**. The mouse counts clicks, not movement. The
password that unlocks is not counted.

### Daily auto-lock (`-AutoLockAt`)

1. At the set time each day auto-lock mode turns on, and it locks right away if not already locked
2. The mode **does not end by itself**: after you unlock you can work normally, and it locks again after
   `-IdleMinutes` (default 15) without physical input
3. While unlocked, press `Ctrl+Alt+U` to turn it off until the set time the next day
4. It never unlocks by itself. If the mode is still on after a restart or sign-in, it locks right away
5. Only physical input counts as activity, so it still locks while scripts run overnight

## Files

| File | Purpose |
| --- | --- |
| `input_guard.py` | The lock: blocks physical input, lets injected input through, recognises the password |
| `hotkey_guard.py` | Background daemon: hotkeys and daily auto-lock |
| `lang.py` | Interface language (English / Chinese) |
| `touch_panel.py` | Hidden corner panel, started by `hotkey_guard.py` |
| `glass.py` | The Liquid Glass skin, using the Direct3D 11 built into Windows |
| `gfx.py` | Draws the panel with the GDI+ built into Windows |
| `run_lock_hidden.pyw` | Locks once without a window (used by the desktop icon) |
| `install.ps1` | Install, reconfigure, uninstall |

Your data stays in your user folder, not in the repo: `.input_guard.json` (password salt and hash),
`.input_guard_state.json` (auto-lock mode), `.input_guard_touches.json` (touch times, most recent lock),
`.input_guard_lang` (chosen language), `input_guard_log.txt`, `input_guard_err.txt`, `input_guard_install.txt`. The logs are in Chinese.

## Limits

- This stops people casually touching your computer. It is not a security boundary: anyone can sign out
  with `Ctrl+Alt+Del`, and anyone who can read your user folder could crack a short password offline.
- The computer does not sleep while locked.
- It runs as administrator so that it also works when an administrator window is in front.

## License

[MIT](LICENSE)
