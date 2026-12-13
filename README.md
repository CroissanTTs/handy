# Handy · 顺手

**用手机操控电脑，让平板显示桌面，或从另一台电脑接着工作。**

Handy 把远程桌面、触控板、体感鼠标、快捷键和文件传输放在一起。你可以只用一部手机完成操作，也可以让几台设备分工。设备在同一局域网内就能连接，无需注册 Handy 账号或搭建中转服务器。

*Everything at hand. Remote desktop, motion controls, and file sharing for Windows and Android.*

[快速连接](#快速连接) · [一屏多控](#一屏多控) · [Mac 开发](#在-mac-上继续开发) · [从源码构建](#从源码构建) · [开发计划](#开发计划) · [许可证](#许可证)

> **公开基线**　Windows v0.10.0 · Android v0.9.3
>
> 测试版沿用原名 **LAN Remote**，启动程序为 `LANRemote.exe`。本仓库提供项目源码、测试和构建脚本。安装包暂未公开发布。
>
> **Windows 与 Mac 联调**　Windows 端使用 [HandyCheck r3](docs/handy-check.md)，Mac 端使用 [Apple 分支的 HandyMac](https://github.com/CroissanTTs/handy/blob/codex/apple/docs/apple-prototype.md)。先对照 TCP 和 TLS，再验证测试图和模拟输入。无需共享真实桌面。Windows 的画面上限、首屏预览和办公模式保活改进见 [v0.10.14 说明](docs/release-0.10.14.md)。

## 选择你的用法

| 想做什么 | 使用设备 | 入口与操作 |
| --- | --- | --- |
| 在手机上看电脑、改文档 | Android → Windows | 打开「Desktop」，在画面上展开触控板或输入文字 |
| 坐在沙发上控制电脑 | Android → Windows | 直接选「鼠标」，支持触控、倾斜摇杆、桌面平移和指向遥控，不传桌面画面 |
| 用平板看，用手机指 | 两台 Android → Windows | 平板选「仅显示」，手机对着平板校准后充当遥控器 |
| 从另一台电脑接手工作 | Windows ↔ Windows | 选「连接电脑」，支持窗口、全屏、实体键盘和可选的跨机剪贴板 |
| 只收发几个文件 | Android ↔ Windows、Windows ↔ Windows | 直接打开「文件传输」，无需先进入远程桌面 |

## 快速连接

### 1. 启动被控电脑

将 Windows x64 测试包完整解压，保留 `_internal` 和 `Sunshine` 文件夹。运行 `LANRemote.exe`，等到接收端就绪。升级前请先右键托盘图标退出旧版，避免端口冲突。

让设备接入同一个可信局域网。跨网络时也可使用已有的虚拟局域网，例如 Tailscale。手动添加时填写**被控电脑的虚拟 IP**。

### 2. 从另一台设备发起连接

**Android**　安装测试 APK，扫描电脑窗口的二维码，或通过「搜索局域网」找到电脑，也可以手动输入 IP。首次连接时，在电脑上核对设备名称和来源地址，点「允许连接」。无需输入 PIN。手机上选择「Desktop」「鼠标」或「文件传输」。

**Windows**　在第二台电脑运行同一款程序，点「连接电脑」，选择搜索结果或输入地址。选择「远程桌面」或「文件传输」，核对两边显示的安全码，在被控端点「允许连接」。交换控制方向时需单独授权。

### 3. 操作与退出

- **手机触控板**　单指滑动移动光标，轻点或双击，长按后拖拽，双指上下滚动。右上角小方块是右键。
- **手机键盘**　在「控制面板」输入中文、发送组合键，或将常用操作保存为自定义按钮。
- **电脑键盘**　点击远程画面后转发按键。按 <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>Home</kbd> 将键盘交还本机。可从「键盘」菜单发送 `Alt + Tab` 等快捷键。
- **结束连接**　关闭远程桌面窗口即可断开。被控端的主窗口关闭后仍在托盘运行，要停止接收请点「停止接收」或右键托盘图标退出。

<details>
<summary>试一试，在手机上添加一个常用输入按钮</summary>

在电脑上打开记事本，将光标放进编辑区。在手机的「控制面板」点「+ 按钮」，将按钮命名为「会议记录」，填入以下三行并保存。

```text
text 会议记录
key ENTER
text 待办事项
```

按一次按钮，记事本就会分两行输入这两个标题。宏可以组合 `text`、`key` 和 `wait`，其中 `wait 200` 表示等待 200 毫秒。执行前请确认远端输入焦点。

</details>

## 一屏多控

试试用一台 Android 平板和一部 Android 手机控制同一台 Windows 电脑。两台设备分别完成授权后，按以下顺序操作。

1. **平板**长按「Desktop」，选择「仅显示」。将平板摆到合适的位置，固定屏幕方向。
2. **手机**打开「鼠标 → 遥控器」，选择另一台设备作为校准参照，启用传感器。
3. 用手机顶端依次对准平板上桌面画面的**中心、左上角、右下角**，每次对准后确认。以画面边缘为准，跳过黑边。
4. 移动手机指向目标，轻点下方控制区单击，长按后移动即可拖拽。换站位或旋转平板后重新校准。

独立鼠标模式保留电脑当前的分辨率。体感功能依赖手机传感器，桌面平移仍属实验功能。

## 画质与流量

| 场景 | 建议选择 | 画面如何传输 |
| --- | --- | --- |
| 改文档、看代码、读 AI 回复 | 办公优先 | 传输有变化的 PNG 图块，复用缓存和可复制的滚动区域 |
| 在文字与动画之间切换 | 自动均衡 | 根据画面变化在图块和视频编码间切换，画面稳定后补清晰 |
| 持续播放视频 | 视频优先 | 优先使用 H.264 帧间压缩，实际流畅度取决于设备和链路 |

Android 的流量面板可查看实时上下行速度与本次连接累计用量。只需要鼠标时，直接从设备页进入「鼠标」最省流量。桌面会话支持请求横屏 1920 × 1080，断开时尝试恢复原显示模式。60 fps 是采样上限，实际帧率随画面和网络变化。

## 文件与权限

- **文件传输**　Windows 的「打开传输文件夹」对应 `%LOCALAPPDATA%\LANRemote\Transfers`。已授权设备可以下载其中的普通文件。上传同名文件会自动加序号，传输完成后校验 SHA-256。
- **跨机剪贴板**　仅限 Windows 之间，默认关闭。被控端授权时勾选剪贴板权限，主控端再打开「剪贴板 → 跨机 Ctrl+C / Ctrl+V」。支持纯文字和普通文件。通过剪贴板接收的文件也会保存在传输文件夹中。
- **设备授权**　扫码和搜索只负责添加设备。仅允许自己发起的请求，安全码不一致时请拒绝。可在「已授权的 Windows 电脑」中单独撤销一台电脑，或用「撤销全部设备」同时移除手机和电脑授权。

## 常见问题

<details>
<summary>能上网，但搜不到电脑或一直连接失败</summary>

校园网、访客 Wi-Fi 和虚拟局域网可能不转发广播。先手动输入被控电脑的 IP，再检查接收端是否就绪、两端是否可互通。网络发现使用 UDP 47994，Handy 桌面和文件传输使用 TCP 47993。Android 添加与配对还依赖 Sunshine 的连接端口。

Windows 测试包附带 `firewall.ps1`。需要时可在可信专用网络中，用管理员 PowerShell 在解压目录执行 `.\firewall.ps1`。规则绑定程序路径，移动安装目录后请重新核对。无需关闭系统防火墙或将端口公开到互联网。

</details>

<details>
<summary>两个 Windows 端都能发起连接，为什么不能同时打开两路画面？</summary>

同一被控端的自适应桌面支持一路画面和最多三个独立输入控制器。已有显示设备时，另一部手机可以从「鼠标」进入。要交换两台电脑的控制方向，请先结束当前桌面会话。

</details>

<details>
<summary>如何报告连接问题？</summary>

在 Windows 主窗口打开「连接日志」，记录出错时间、两端版本、网络类型、操作入口和完整错误码。提交 [Issue](https://github.com/CroissanTTs/handy/issues) 前，请遮盖 IP、设备名称和二维码。不要上传私钥、配对记录或整个应用数据目录。

</details>

## 在 Mac 上继续开发

要连接 Windows，请查看 [Apple 开发版](https://github.com/CroissanTTs/handy/tree/codex/apple) 的 HandyMac 和 HandyMobile 工程。下方的 `HandyPreview` 仅用于本分支离线预览。

在装有 Xcode 的 Mac 上克隆仓库。Swift 包需要 Swift 5.9 或更高版本，预览运行在 macOS 13 及以上。无需配置 Windows、Android SDK 或签名证书。

```bash
git clone https://github.com/CroissanTTs/handy.git
cd handy
swift test --package-path ipad
swift run --package-path ipad HandyPreview
```

点「预览校准」可在合成桌面上切换中心、左上角和右下角。当前预览不联网，真实桌面、键鼠和文件传输尚待接入。用 `open ipad/Package.swift` 在 Xcode 打开项目。模拟器检查、协议入口和联调步骤见 [Mac 开发交接](docs/ipad-handoff.md)。

## 从源码构建

以下步骤在完整源码根目录的 Windows PowerShell 中运行。需要 Git、带 Tkinter 的 Python 3.10+ 和 Windows x64。首次准备依赖需要联网。

<details>
<summary>Windows 桌面程序</summary>

```powershell
python -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements-build.txt
& $python .\scripts\prepare.py
.\scripts\package.ps1 -Python $python -WindowsOnly -Version 0.10.0
```

Windows 单独打包也会收集 Moonlight 的许可证，请完整运行 `prepare.py`。输出在 `dist\LANRemote-Windows-v0.10.0.zip`。打包脚本会保留已有产物，遇到相同版本的输出目录或 ZIP 会停止。

</details>

<details>
<summary>Android 客户端与完整回归测试</summary>

沿用上面的 Python 虚拟环境。另需 JDK 21、Android SDK Platform 37.0 revision 2、Build Tools 36.1.0，以及支持 Android 和 Windows 目标的 LLVM Clang 与 LLD。按实际安装位置调整路径。

```powershell
$jdk = "C:\Program Files\Java\jdk-21"
$sdk = "$env:LOCALAPPDATA\Android\Sdk"
$clang = "C:\Program Files\LLVM\bin\clang.exe"

.\scripts\build-android.ps1 -Python $python -JavaHome $jdk -Sdk $sdk -Clang $clang
.\scripts\test.ps1 -Python $python -JavaHome $jdk -Clang $clang
```

构建脚本会按 `dependencies.lock.json` 获取固定版本的 Moonlight Android，应用 `patches/android.patch`，并构建 UTF-8 JNI 桥。调试 APK 输出到 `android\app\build\outputs\apk\nonRoot\debug\app-nonRoot-debug.apk`。

</details>

[windows/](windows/) 包含桌面端和传输协议，[native/](native/) 包含 JNI 桥，[tests/](tests/) 包含回归测试。Android 的全部定制改动保存在 [补丁](patches/android.patch) 中。在 Mac 或 Windows 上只想阅读或修改 Android 源码时，用 Python 3.10+ 执行 `python3 scripts/prepare.py --android-source-only`（Windows 可用 `python`）。此命令还原上游源码和子模块并应用补丁，跳过安装包等构建依赖。旧版说明和宏配置示例见[历史文档](docs/lan-remote-archive.md)。

## 开发计划

### 跨平台连接与文件传输

目标是让 **5 种控制端**都能操作 **Windows 和 Mac 两种被控端**。每种组合都要能查看桌面、发送键鼠输入、上传和下载文件。文件传输可以单独使用，无需开启画面。

| 发起控制的设备 | 控制 Windows | 控制 Mac |
| --- | --- | --- |
| Windows 电脑 | 开发预览 | 计划中 |
| Mac | 计划中 | 计划中 |
| Android 手机或平板 | 开发预览 | 计划中 |
| iPad | 显示原型 | 计划中 |
| iPhone | 计划中 | 计划中 |

「开发预览」表示已有桌面、输入和双向传输功能，仍需跨设备验证。iPad 的显示原型使用本地模拟画面，尚未接入真实桌面。各组合的进度和验收标准见[跨平台开发与验收清单](docs/roadmap.md)。

- [ ] **先接通 Apple 控制端。** 让 iPad、iPhone 和 Mac 分别连接 Windows，验证首次授权、持续刷新、输入、断线重连和撤销授权。
- [ ] **让 Mac 接受控制。** 用五种控制端分别连接 Mac，覆盖 Mac 与 Windows 双向互控，以及两台 Mac 之间的控制。
- [ ] **逐项验证双向传输。** 在全部 10 种组合中分别验证上传和下载，检查进度、取消、同名文件处理和文件完整性。
- [ ] **验证多设备协同。** 在 iPad 上看桌面，用 iPhone 或 Android 手机对准画面操作。手机断开后，平板应能继续显示。

### 快捷操作与输入法

- [ ] **自定义快捷操作。** 把现有的按键、文字和等待步骤组合成可命名、编辑、排序的按钮。常用动作按被控系统映射，例如同一个「复制」按钮在 Windows 发送 `Ctrl+C`，在 Mac 发送 `⌘C`。
- [ ] **跨设备文字输入。** 在控制端用熟悉的输入法完成选词、修改和预览，再将确认后的文字送到远端光标处。「输入文字」和「按回车发送」分开操作。
- [ ] **语音输入。** 按住说话，松开后转写。可选择自动断句、去除口头语或润色，对照原文修改并确认后再输入。优先探索本地识别。

### Agent 操作（设想）

例如，说「把会议记录整理成待办，贴到电脑上的文档里」。语音输入负责转写，Agent 可以列出整理步骤、目标窗口和待写入内容。用户可以修改、取消或确认执行。当前版本尚未接入 Agent。

欢迎在 [Issues](https://github.com/CroissanTTs/handy/issues) 留下你的设备组合和最想完成的操作。

## 许可证

Handy 的自研代码及对 GPL 组件的修改采用 [GNU GPL 第 3 版](LICENSE)。Android 客户端基于 [Moonlight Android](https://github.com/moonlight-stream/moonlight-android)，Windows 端使用 [Sunshine](https://github.com/SunshineStream/Sunshine)，自适应画面处理使用 Pillow、PyAV 和 FFmpeg。

第三方组件保留各自的版权声明和许可证。依赖来源和二进制分发注意事项见[第三方声明](third_party/NOTICES.md)和 [PyAV / FFmpeg 说明](third_party/PyAV-FFmpeg-NOTICES.md)。
