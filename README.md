# Input Guard: lock the keyboard and mouse on Windows and Mac without locking the screen

English | [中文](README.zh-CN.md)

**Input Guard is a free, open-source tool for Windows 10, Windows 11 and macOS that blocks the physical keyboard and mouse
while the screen stays on and your programs keep running.** Press a hotkey to lock and type your password to
unlock. Input sent by software, such as automation scripts, RPA bots and AI agents that control the computer,
still gets through.

![Input Guard corner panel showing how many times the keyboard and mouse were touched while the PC was locked](docs/panel.png)

## When to use it

- **A script, RPA bot or AI agent is controlling your computer** and nobody should bump the mouse or keyboard
- **You control the computer remotely** and want to stop people sitting at it from interfering
- **You leave a long job running overnight** and want the screen visible but the inputs dead
- **You want to know if someone touched your computer** while you were away, and when

## Features

- Global hotkey locks instantly, default `Ctrl+Alt+L`, configurable
- No window, no countdown, no permission prompt after the first install
- No third-party packages, no network access, no telemetry
- Starts at every sign-in
- Optional daily auto-lock: locks at a set time, relocks after a while idle, until someone turns it off
- An icon also locks: `InputGuard.vbs` on the Windows desktop, `Input Guard` in `~/Applications` on a Mac
- Hidden corner panel: was the keyboard / mouse touched while locked, how many times, and when
- Log of every lock and unlock

## Install on Windows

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

Using an AI agent? Give it this repo; [AGENTS.md](AGENTS.md) tells it what to do. There is nothing to compile and no
app to download: the source is the product.

## Install on a Mac

> **The Mac version is new and has not been tried by a person on a real Mac yet.** It passes automated tests on
> GitHub's Macs (macOS 15 on Intel, macOS 26 on Apple silicon), but nobody can press a physical key there. If you try it,
> please [open an issue](https://github.com/jiazheng1277/input-guard/issues) to say how it went.

Needs macOS 12 or later and Apple's command line tools, which include Python (`xcode-select --install`). No other packages, no `sudo`.

```bash
git clone https://github.com/jiazheng1277/input-guard.git
cd input-guard
./install.sh
```

1. Set an unlock password in the window that opens
2. The Accessibility page of System Settings opens. Turn on the switch next to **python3**. macOS only lets a person do this
3. Done. Press `Control+Option+L` to try it, then type your password blind to unlock

The switch belongs to Apple's Python, so other scripts run by `/usr/bin/python3` in the background may get the same
permission. Turn it off if you uninstall.

## Options

On a Mac the options have the same meaning: `./install.sh --hotkey "ctrl+alt+l" --auto-lock-at 21:30 --idle-minutes 15`,
`--quit-hotkey`, `--disarm-hotkey`, `--set-password`, `--no-app-icon`, `--uninstall`. The table is for Windows.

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
`home`, `end`, `insert`, `delete`, `pageup`, `pagedown`), joined with `+`. On a Mac use `cmd` instead of `win`; `alt` is
Option, function keys go up to `f20`, and there is no `pause` or `insert`.

## Use

- **Lock**: press the hotkey, or open the icon
- **Unlock**: type your password (there is no input box; case does not matter)
- **Quit the daemon**: `Ctrl+Alt+Q` (it starts again at the next sign-in)
- **Way out**: on Windows no program can block `Ctrl+Alt+Del`; sign out or restart from there. On a Mac, hold the power
  button to force it off (unsaved work is lost)

### See if anyone touched it

After unlocking, move the mouse to the **very bottom-left corner** of the screen. A small card fades
in with a keyboard and a mouse icon, each with a count. Click one to see the times; move away and it fades
out. It follows the system light / dark theme. Counts are for the
**most recent lock only** and refresh every time you unlock. No counts show if nobody touched it or while it is
still locked. No setup needed.

The first icon is the lock: **red = locked; an open lock = not locked, click it to lock**. After connecting with AnyDesk, UU Remote,
RustDesk or similar, move the mouse to the bottom-left corner to check. While locked, the person at the computer cannot move the mouse, so they cannot
open the panel; when a remote user opens it, it does show on the computer's own screen too, and goes away once the mouse rests for
4 seconds. Clicking the red lock does not unlock: that takes the password on the physical keyboard.

Click the light bulb for what each hotkey does, using the hotkeys you configured. The palette icon next to it
switches between two skins, Minimal and Liquid Glass, and is remembered. The 中 / EN button
switches language and is remembered; until then it follows the system language.

On Windows, Liquid Glass refracts what is behind the panel, so it takes a picture of that corner of the screen each time the
panel appears. The picture stays in memory and is never saved or sent. If Direct3D 11 is unavailable, only
Minimal is offered. On a Mac it is the system's own Liquid Glass (macOS 26) or blur (earlier), and no picture is taken.

Only counts and times are recorded, **never which keys**. The mouse counts clicks, not movement. The
password that unlocks is not counted.

### Daily auto-lock (`-AutoLockAt`)

1. At the set time each day auto-lock mode turns on, and it locks right away if not already locked
2. The mode **does not end by itself**: after you unlock you can work normally, and it locks again after
   `-IdleMinutes` (default 15) without physical input
3. While unlocked, press `Ctrl+Alt+U` to turn it off until the set time the next day
4. It never unlocks by itself. If the mode is still on after a restart or sign-in, it locks right away
5. Only physical input counts as activity, so it still locks while scripts run overnight

### What is different on a Mac

- **When macOS itself is locked**, input is let through so you can type your login password. Back on the desktop, Input
  Guard blocks again
- **It will not lock while a password field is active.** macOS hides keys from every program then, so your unlock password could
  not be read. If a password field stays active for 2 minutes while locked, it unlocks and says so in the log
- **If the Accessibility switch is turned off while locked**, it unlocks
- The display stays on while locked, because macOS would otherwise lock itself and stop your automation

## Input Guard or Windows lock (Win+L)?

| | Input Guard | Win+L |
| --- | --- | --- |
| Screen stays visible | Yes | No |
| Scripts that click and type keep working | Yes | Usually not: they cannot reach the desktop |
| Physical keyboard and mouse blocked | Yes | Only the sign-in screen responds |
| Shows if someone touched the PC | Yes, counts and times | No |
| Protects your account and data | No | Yes |

Use Win+L when you need security. Use Input Guard when the work on screen must keep going.

## FAQ

### How do I lock my keyboard and mouse without locking the screen in Windows?

Install Input Guard and press `Ctrl+Alt+L`. The screen stays on, programs keep running, and the physical
keyboard and mouse do nothing until you type your password.

### Will my automation script keep working while the keyboard and mouse are locked?

Yes, if it sends input through Windows (`SendInput`, `keybd_event`, `mouse_event`), as most automation tools
do. Windows marks that input as injected, and Input Guard only blocks input that is not marked.

### Does it work on a Mac?

Yes, with the note [above](#install-on-a-mac): it passes automated tests on real Macs but still needs a person to try it
with a physical keyboard. Input sent by a program, for example with `CGEventPost`, gets through.

### Does it work with remote control software?

Remote input gets through when the remote tool injects it on the PC being controlled. Tools differ and not every
one has been tested, so try yours before relying on it. The unlock password only works on the physical
keyboard; typing it remotely does not unlock.

### How do I unlock it, and what if I forget the password?

Type the password; there is no box to click. If you forgot it, press `Ctrl+Alt+Del`, sign out or
restart, then reset it with `install.ps1 -SetPassword`. If daily auto-lock mode is on, it locks again right after
you sign in. In that case start Windows in Safe Mode, where the scheduled task does not run, delete
`.input_guard_state.json` from your user folder, restart normally and reset the password.

On a Mac, hold the power button to switch it off, start again, and run `./install.sh --set-password`. If auto-lock mode is
on, try the same steps in macOS safe mode; this has not been tested.

### Can it tell me if someone used my computer while I was away?

It shows how many times the keyboard was pressed and the mouse was clicked during the most recent lock, and at
what time. It does not record which keys were pressed.

### Is it a keylogger?

No. It stores counts and times, never which keys, and the code makes no network connections.

### Can an AI agent install it for me?

Yes. Point the agent at this repo. [AGENTS.md](AGENTS.md) has the steps; you only choose a hotkey and type the
password yourself.

## Files

| File | Purpose |
| --- | --- |
| `core.py` | Shared by Windows and Mac: password, counts, schedule |
| `input_guard.py` | The Windows lock: blocks physical input, lets injected input through, recognises the password |
| `hotkey_guard.py` | Windows background daemon: hotkeys and daily auto-lock |
| `lang.py` | Interface language (English / Chinese) |
| `touch_panel.py` | Hidden corner panel, started by `hotkey_guard.py` |
| `glass.py` | The Liquid Glass skin, using the Direct3D 11 built into Windows |
| `gfx.py` | Draws the panel with the GDI+ built into Windows |
| `run_lock_hidden.pyw` | Locks once without a window (used by the desktop icon) |
| `install.ps1` | Windows: install, reconfigure, uninstall |
| `install.sh`, `mac/` | The Mac version: installer, lock and daemon, panel |
| `tests/` | Automated tests; the Mac ones only run on GitHub |

Your data stays in your user folder, not in the repo: `.input_guard.json` (password salt and hash),
`.input_guard_state.json` (auto-lock mode), `.input_guard_touches.json` (touch times, most recent lock),
`.input_guard_lang` (chosen language), `input_guard_log.txt`, `input_guard_err.txt`, `input_guard_install.txt`. The logs are in Chinese.

## Limits

- This stops people casually touching your computer. It is not a security boundary: anyone can sign out
  with `Ctrl+Alt+Del` or switch a Mac off, and anyone who can read your user folder could crack a short password offline.
- The computer does not sleep while locked.
- On Windows it runs as administrator so that it also works when an administrator window is in front.

## License

[MIT](LICENSE)
