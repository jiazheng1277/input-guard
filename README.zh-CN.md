# Input Guard：Windows / Mac 不锁屏，只锁键盘和鼠标

[English](README.md) | 中文

**Input Guard 是一个免费开源的小工具，支持 Windows 10 / 11 和 macOS：锁住实体键盘和鼠标，屏幕照常亮着，程序照常运行。**
按热键上锁，盲打密码解锁。软件发出的输入（自动化脚本、RPA、操作电脑的 AI 助手）照常工作。

![Input Guard 左下角面板：显示上锁期间键盘和鼠标各被碰了多少次](docs/panel.png)

## 什么时候用

- **脚本、RPA 或 AI 正在操作电脑**，不想有人碰到键盘鼠标打断它
- **远程控制电脑时**，不想坐在电脑前的人干扰
- **通宵跑任务**，屏幕要看得见，但键盘鼠标不能动
- **想知道离开时有没有人碰过电脑**，什么时候碰的

## 功能

- 全局热键立即上锁，默认 `Ctrl+Alt+L`，可自定义
- 不弹窗口、没有倒计时，装好后不再弹授权提示
- 登录后自动生效
- 不需要第三方包，不联网，不收集数据
- 可选定时自动上锁：每天到点没锁就锁，解锁后闲置一段时间再锁，直到有人手动关闭
- 点图标也能上锁：Windows 桌面的 `InputGuard.vbs`，Mac 是 `~/Applications` 里的 `Input Guard`
- 左下角隐藏小面板：上锁期间有没有人碰过键盘 / 鼠标，各多少次、什么时候
- 日志记录每次上锁 / 解锁时间

## 在 Windows 上安装

要求：Windows 10/11，Python 3（[python.org](https://www.python.org/downloads/)）。不需要任何第三方包。

```powershell
git clone https://github.com/jiazheng1277/input-guard.git
cd input-guard
powershell -ExecutionPolicy Bypass -File install.ps1
```

1. UAC 提示点「是」
2. 弹出的窗口里设解锁密码（小写字母 + 数字，至少 6 位）。只存加盐哈希，不存明文
3. 完成。按 `Ctrl+Alt+L` 试一下，盲打密码解锁

用 AI 助手的话，把这个仓库交给它就行，步骤在 [AGENTS.md](AGENTS.md)。不用编译，也没有安装包：源代码就是产品。

## 在 Mac 上安装

> **Mac 版是新的，还没有人在真的 Mac 上动手试过。** 它在 GitHub 的 Mac 上通过了自动测试（Intel 的 macOS 15、苹果芯片的 macOS 26），
> 但那里没有人能按实体键盘。试过的话，欢迎[留言](https://github.com/jiazheng1277/input-guard/issues)说说结果。

要求：macOS 12 或更新，加上苹果的命令行工具（自带 Python，用 `xcode-select --install` 安装）。不需要第三方包，也不用 `sudo`。

```bash
git clone https://github.com/jiazheng1277/input-guard.git
cd input-guard
./install.sh
```

1. 在弹出的窗口里设解锁密码
2. 系统设置会打开「辅助功能」页面，把 **python3** 的开关打开。这一步系统只让人来做
3. 完成。按 `Control+Option+L` 试一下，盲打密码解锁

这个开关是给苹果自带的 Python 的，所以其它在后台用 `/usr/bin/python3` 运行的脚本可能也会有这个权限。卸载后可以把它关掉。

## 配置

Mac 上选项的意思一样：`./install.sh --hotkey "ctrl+alt+l" --auto-lock-at 21:30 --idle-minutes 15`，还有
`--quit-hotkey`、`--disarm-hotkey`、`--set-password`、`--no-app-icon`、`--uninstall`。下表是 Windows 的写法。

| 想做的事 | 命令 |
| --- | --- |
| 换上锁热键 | `install.ps1 -Hotkey "ctrl+shift+f12"` |
| 换 / 关掉退出守护的热键 | `install.ps1 -QuitHotkey "ctrl+alt+q"` / `-QuitHotkey none` |
| 定时自动上锁 | `install.ps1 -AutoLockAt 21:30 -IdleMinutes 15` |
| 换关闭当天模式的热键 | `install.ps1 -AutoLockAt 21:30 -DisarmHotkey "ctrl+alt+u"` |
| 关掉定时自动上锁 | `install.ps1`（不带 `-AutoLockAt`，默认 `none`） |
| 重设密码 | `install.ps1 -SetPassword` |
| 不要桌面图标 | `install.ps1 -NoDesktopIcon` |
| 卸载 | `install.ps1 -Uninstall` |

（都要加 `powershell -ExecutionPolicy Bypass -File` 前缀。）重跑安装会覆盖旧配置，已设的密码保留。
**没写的选项会回到默认值**：用了定时上锁的话，改别的设置时也要带上 `-AutoLockAt`。

热键写法：`ctrl` / `alt` / `shift` / `win` 任意组合 + 一个主键（`a-z`、`0-9`、`f1-f24`、
`pause`、`space`、`home`、`end`、`insert`、`delete`、`pageup`、`pagedown`），用 `+` 连接。
普通键必须配修饰键，免得打字时误触。
Mac 上用 `cmd` 代替 `win`，`alt` 就是 Option；功能键到 `f20`，没有 `pause` 和 `insert`。

## 使用

- **上锁**：按热键，或点图标
- **解锁**：直接盲打密码（没有输入框，大小写不限）
- **退出热键守护**：`Ctrl+Alt+Q`（下次登录自动重启）
- **逃生口**：Windows 上 `Ctrl+Alt+Del` 任何程序都拦不了，从那里可以登出或重启；Mac 上长按电源键强制关机（没保存的会丢）

### 看有没有人碰过

解锁后把鼠标移到屏幕**最左下角**，会淡入一张小卡片：键盘和鼠标图标，旁边是次数。点图标才显示时间，移开就淡出。深色 / 浅色跟随系统。
次数只算**最近一次上锁期间**的，每次解锁后刷新；没人碰过或还锁着时不显示次数。装好就有，不用设置。

最左边是锁图标（Windows）：**红色 = 锁着；开着的锁 = 没锁，点一下就锁**。用 AnyDesk、UU 远程、RustDesk 等连进来后，把鼠标移到左下角看一眼就知道。
锁着时坐在电脑前的人动不了鼠标，叫不出面板；远程看的时候，面板会同时出现在本机屏幕上，鼠标停 4 秒就消失。红色的锁点了不会解锁，解锁只能在实体键盘上打密码。

灯泡图标点开是快捷键说明，显示的是你实际设置的键。旁边的调色板图标换皮肤（简约 / 液态玻璃），会记住。「EN / 中」切换语言，会记住；没选过就跟系统语言。

Windows 上，液态玻璃要折射面板背后的画面，所以面板每次出现时会拍一下屏幕左下角那一块，只放在内存里，不保存、不外传。
电脑用不了 Direct3D 11 时只提供简约皮肤。
Mac 直接用系统自带的液态玻璃（macOS 26）或毛玻璃（更早的版本），不拍屏幕。

只记次数和时间，**不记按了什么键**；鼠标只算点击，不算移动；解开锁的那次密码不算在内。

### 定时自动上锁（`-AutoLockAt`）

1. 每天到设定时间（如 21:30）进入「自动上锁模式」，当时没锁就立刻锁上
2. 模式是单向的，**不会自己结束**：输密码解锁后可以正常用，实体键鼠闲置 `-IdleMinutes` 分钟（默认 15）就再锁
3. 解锁状态下按 `Ctrl+Alt+U` 关闭模式，当天不再自动锁，第二天到点重新开始
4. 从不自动解锁；重启 / 重新登录时如果还在模式中，没锁就马上锁
5. 闲置只算实体键鼠：自动化脚本、远程控制的注入输入不算「有人在用」，所以通宵跑脚本也会照样锁

模式状态存在 `~/.input_guard_state.json`。

### Mac 上不一样的地方

- **Mac 自己锁屏时会放行**，不然打不了开机密码；回到桌面后继续挡
- **有密码框正开着时不会上锁**：这时系统对所有程序隐藏按键，会认不出解锁密码。锁着时密码框一直开着超过 2 分钟，会自动解开并写进日志
- **锁着时「辅助功能」开关被关掉**，会马上解开
- 上锁期间屏幕一直亮着，否则 Mac 会自己锁屏，自动化就停了

## 跟 Windows 锁屏（Win+L）有什么不同

| | Input Guard | Win+L |
| --- | --- | --- |
| 屏幕看得见 | 是 | 否 |
| 会点击、打字的脚本继续工作 | 是 | 通常不行，碰不到桌面 |
| 挡住实体键盘鼠标 | 是 | 只有登录画面有反应 |
| 看得到有没有人碰过 | 是，有次数和时间 | 否 |
| 保护账号和资料 | 否 | 是 |

要安全就用 Win+L；屏幕上的工作不能停，就用 Input Guard。

## 常见问题

### Windows 怎么不锁屏，只锁键盘和鼠标？

装好 Input Guard，按 `Ctrl+Alt+L`。屏幕照常亮着，程序照常跑，实体键盘鼠标没有反应，直到输入密码。

### 锁住后，自动化脚本还能继续点击和打字吗？

可以，只要它是通过 Windows 发送输入（`SendInput`、`keybd_event`、`mouse_event`），大多数自动化工具都是。
Windows 会把这类输入标记为「注入」，Input Guard 只挡没有这个标记的输入。

### Mac 能用吗？

能，但请看[上面的说明](#在-mac-上安装)：在真的 Mac 上通过了自动测试，还差有人用实体键盘试一次。
程序发出的输入（例如 `CGEventPost`）照常放行。

### 远程控制软件能用吗？

远程软件如果是在被控电脑上注入输入，就能照常操作。各家做法不同，没有逐个测试过，正式用之前请先试一次。
解锁密码只认实体键盘，远程输入密码不会解锁。

### 怎么解锁？忘记密码怎么办？

直接打密码，没有输入框。忘记了就按 `Ctrl+Alt+Del` 登出或重启，再用 `install.ps1 -SetPassword` 重设密码。
如果当时在自动上锁模式中，登录后会马上再锁：这时进 Windows 安全模式（计划任务在那里不会运行），
删掉用户目录里的 `.input_guard_state.json`，正常重启后再重设密码。

Mac 上长按电源键关机，再开机，运行 `./install.sh --set-password`。如果在自动上锁模式中，可以试试在 Mac 的安全模式里做同样的步骤，这一点没有测试过。

### 能知道离开时有没有人动过我的电脑吗？

能看到最近一次上锁期间，键盘被按了几次、鼠标被点了几次、分别在什么时间。不记录按了什么键。

### 它会记录我打的字吗？

不会。只存次数和时间，不存按键内容，代码里也没有任何联网功能。

### 可以让 AI 帮我安装吗？

可以，把这个仓库交给它就行，步骤写在 [AGENTS.md](AGENTS.md)。你只需要选热键，并自己输入密码。

## 文件

| 文件 | 作用 |
| --- | --- |
| `core.py` | Windows 和 Mac 共用：密码、次数、定时 |
| `input_guard.py` | Windows 上锁本体：低级键鼠钩子，吞掉实体输入、放行注入输入、识别盲打密码 |
| `hotkey_guard.py` | Windows 后台热键守护，按热键无窗口启动 `input_guard.py` |
| `lang.py` | 界面语言（中文 / 英文） |
| `touch_panel.py` | 左下角隐藏小面板，由 `hotkey_guard.py` 启动 |
| `glass.py` | 液态玻璃皮肤，只用 Windows 自带的 Direct3D 11 |
| `gfx.py` | 面板的绘制，只用 Windows 自带的 GDI+ |
| `run_lock_hidden.pyw` | 无窗口上锁一次（计划任务 `InputGuard Lock` 用） |
| `install.ps1` | Windows：安装 / 重新配置 / 卸载 |
| `install.sh`、`mac/` | Mac 版：安装、上锁和热键、面板 |
| `tests/` | 自动测试；Mac 的只在 GitHub 上跑 |

运行数据都在用户目录，不在仓库里：

- `~/.input_guard.json`：密码的盐和哈希
- `~/.input_guard_touches.json`：最近一次上锁期间的触碰时间（不含按键内容）
- `~/.input_guard_lang`：选过的界面语言
- `~/input_guard_log.txt`：上锁 / 解锁日志
- `~/input_guard_err.txt`：上锁进程的错误输出（排查用）
- `~/input_guard_install.txt`：最近一次安装的结果

## 注意

- 这是防「有人顺手碰电脑」的工具，不是安全边界：能 `Ctrl+Alt+Del` 登出或把 Mac 关机的人就能绕过；
  能读你用户目录的人可以离线暴力破解短密码。
- 上锁期间电脑不会睡眠。
- Windows 上以管理员权限运行（计划任务「最高权限」），这样前台是管理员窗口（如任务管理器）时也拦得住。

## 许可证

[MIT](LICENSE)
