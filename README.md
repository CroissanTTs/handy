# Handy · 顺手

用手机操作电脑，在平板上看桌面，或在另一台电脑上并排打开不同主机。Handy 直接连接双方设备，局域网内无需注册账号或搭建中转服务器。已有虚拟局域网也可使用，链路是否经过中继由该网络决定。

**开发候选版 0.12.0-rc.1**　Windows x64、Android 与 Apple 构建 29 源码。这个分支提供源码和构建脚本。Apple 工程由固定基线和补丁生成，需要在 Mac 上完成 Xcode 构建、签名和设备验证。

[本版说明](docs/release-0.12.0-rc.1.md) · [快速连接](#快速连接) · [实测与复现](docs/performance-012.md) · [逐秒交互图](docs/benchmarks/handy-012.html) · [一分钟实机对照](docs/benchmarks/handy-comparison.html) · [文件权限](docs/files-v2.md) · [组合与语音](docs/combo-012.md) · [Mac 开发](#在-mac-上继续开发) · [源码构建](#从源码构建) · [许可证](#许可证)

在 1080p 合成代码页中，固定光标，图标每秒真实变化 30 次，Windows 到 Android 模拟器的加密下行由 **55.98 降至 24.51 kB/s**。另一次混合测试中，小窗和全屏视频每秒确认 29.89 和 29.67 次，媒体流量约为 407 和 427 kB/s。这些是[特定负载下的实测值](docs/performance-012.md)，实际用量取决于内容、链路和设备。

## 选择你的用法

| 场景 | 入口 | 适用范围 |
| --- | --- | --- |
| 手机看桌面、改文档、看视频 | 打开 Windows 完整版的 `LANRemote.exe`，Android 选择「桌面」 | 支持动态编码、触控、实时状态和实验性视频超分 |
| 只用手机当鼠标 | 从电脑菜单选择「鼠标」 | 触控、倾斜摇杆、桌面平移和指向遥控，全程不下载桌面 |
| 平板看、手机指 | 平板选「仅显示」，另一台设备以控制器身份加入 | Windows 可接收一路画面和最多三路独立控制器 |
| 在一台电脑上并排看不同主机 | Windows 选择「连接电脑」，Mac 打开新连接窗口 | 每个窗口独立认证、控制、传输和断开 |
| 连接 Mac 或按设备核对安全码 | Android 选「添加 Mac / Handy PC」，电脑或 Apple 移动端使用电脑连接入口 | Ed25519 配对，安卓的该入口目前仅使用 JPEG/PNG |
| 只上传或下载 | 直接打开「文件传输」 | 每次传输独立建立加密连接，接收端决定可见范围和能否上传 |

完整 Windows 包与独立的 [Handy PC](docs/handy-pc.md) 共用接收端口。同机只启动一个接收端。Handy PC 适合限时、指定对端的电脑联调。日常使用安卓扫码、自动画质、超分或多设备协同，请选完整版。

## 快速连接

### 1. 启动被控电脑

将 Windows x64 测试包完整解压，保留 `_internal` 和 `Sunshine` 文件夹。运行 `LANRemote.exe`，等到接收端就绪。升级前请先右键托盘图标退出旧版，避免端口冲突。

让设备接入同一个可信局域网。跨网络时也可使用已有的虚拟局域网，例如 Tailscale。手动添加时填写**被控电脑的虚拟 IP**。

### 2. 从另一台设备发起连接

**Android**　使用 Windows 完整版时可扫码、搜索或手动输 IP。电脑端核对并批准，手机上选「桌面」「鼠标」或「文件传输」。连接 Mac 或 Handy PC 时用「添加主机 → 添加 Mac / Handy PC」，按两端提示核对安全码。

**Mac、iPhone 或 iPad**　在「连接电脑」中填写目标地址，从「仅显示」开始。要使用键鼠或传文件，请在被控端分别允许相应权限。Mac 用「共享此 Mac」作为接收端。

**Windows**　在第二台电脑运行同一款程序，点「连接电脑」，选择搜索结果或输入地址。选择「远程桌面」或「文件传输」，核对两边显示的安全码，在被控端点「允许连接」。交换控制方向时需单独授权。

### 3. 操作与退出

- **手机触控板**　单指滑动移动光标，轻点或双击，长按后拖拽，双指上下滚动。右上角小方块是右键。
- **手机键盘**　在「控制面板」输入中文、发送组合键，或将常用操作保存为自定义按钮。
- **电脑键盘**　点击远程画面后转发按键。按 <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>Home</kbd> 将键盘交还本机。可从「键盘」菜单发送 `Alt + Tab` 等快捷键。
- **结束连接**　关闭远程桌面窗口即可断开。被控端的主窗口关闭后仍在托盘运行，要停止接收请点「停止接收」或右键托盘图标退出。

<details>
<summary>试一试，在手机上添加一个常用输入按钮</summary>

在电脑上打开记事本，将光标放进编辑区。在手机的控制面板点「组合操作」，将按钮命名为「会议记录」，填入以下三行并保存。

```text
text 会议记录
key ENTER
text 待办事项
```

按一次按钮，记事本就会分两行输入这两个标题。宏可以组合 `text`、`key` 和 `wait`，其中 `wait 200` 表示等待 200 毫秒。执行前请确认远端输入焦点。

</details>

## 一屏多控

试试用一台 Android 平板和一部 Android 手机控制同一台 Windows 电脑。两台设备分别完成授权后，按以下顺序操作。

1. **平板**长按「桌面」，选择「仅显示（搭配另一台设备）」。将平板摆到合适的位置，固定屏幕方向。
2. **手机**打开「鼠标 → 遥控器」，选择另一台设备作为校准参照，启用传感器。
3. 用手机顶端依次对准平板上桌面画面的**中心、左上角、右下角**，每次对准后确认。以画面边缘为准，跳过黑边。
4. 移动手机指向目标，轻点下方控制区单击，长按后移动即可拖拽。换站位或旋转平板后重新校准。

独立鼠标模式保留电脑当前的分辨率。体感功能依赖手机传感器，桌面平移仍属实验功能。

## 画质与流量

首次使用建议保留当前桌面分辨率，选择「自动均衡」和自动媒体限速。升级会保留原来的选择，请在「画面」中核对。Android 完整桌面入口在非计费网络采用 4096 kbps，计费或无法判断的网络采用 1024 kbps。它限制媒体负载，静止时不会为了达到上限而重复发送整屏。

| 模式 | 如何工作 |
| --- | --- |
| 自动均衡 | 文本传变化像素、滚动复制已核实的区域。持续高成本运动切到 H.264，回到办公后逐步修复清晰度 |
| 办公优先 | 适合打字、阅读代码，保持无损局部更新。频繁播放视频时优先选择自动 |
| 视频优先 | 更早切入视频编码。选择「视频超分」下的省流档可只缩小视频，文字图块和鼠标坐标保持原尺寸 |

Android 状态卡显示实际更新频率、操作或画面心跳往返、本次上下行和累计用量。更新数包含单独的光标更新。心跳没有包含采集、编码和显示耗时。60 Hz 是采样上限。具体机型兼容性与流量统计见 [Android 使用说明](docs/android-channels.md)。

在 [1080p 合成对照](docs/performance-012.md) 中可以比较代码、小窗、全屏及静止场景。下载 [逐秒交互图](docs/benchmarks/handy-012.html) 后用浏览器本地打开，可切换档位、拖动时间轴查看流量和确认耗时。加密连接的限速结果另列，便于分清编码流量和连接流量。

要在自己的设备上比较，先在被控电脑下载并打开[一分钟实机对照](docs/benchmarks/handy-comparison.html)，然后连接手机。选择「全屏播放」，保持手机上的流量卡可见。换应用、网络或画质档位时每次只改一项，按 R 重播。页面在本机合成内容，不会访问个人屏幕、输入记录或外部服务。

## 文件与权限

- 默认仅使用 Handy 传输目录。Windows 位置为 `%LOCALAPPDATA%\LANRemote\Transfers`。Windows 完整版在「文件访问」中给指定设备限时开放全部符合条件的本地盘（含可移动盘），默认只读 15 分钟，也可允许上传新文件。Mac 可选择本地卷。系统和本轮授权共同决定权限，授权结束后恢复原有传输目录权限。
- 目录、上传和下载分别使用独立的 TLS 连接，数据与画面、操作分开。使用 Handy 的 files-v2 协议，无需架设 FTP 或 SFTP 服务。上传同名文件自动编号，完成后核对 SHA-256。详见[路径限制和旧版回退](docs/files-v2.md)。
- Windows 之间可选跨机剪贴板，默认关闭。Mac 的本地输入模式支持手动将本地纯文本发到远端。Android 完整版可手动向 Windows 粘贴文字及支持的格式。文件使用文件入口。
- 扫码和发现仅添加设备。只批准由自己发起、地址与设备均已核对的请求。两端提供安全码时应逐组比对，证书变化时先停止并核实原因。避免把授权码、屏幕、私钥或配对记录发到公开仓库。

## 常见问题

<details>
<summary>能上网，但搜不到电脑或一直连接失败</summary>

校园网、访客 Wi-Fi 和虚拟局域网可能不转发广播。先手动输入被控电脑的 IP，再检查接收端是否就绪、两端是否可互通。网络发现使用 UDP 47994，Handy 桌面和文件传输使用 TCP 47993。Android 使用 Windows 扫码与搜索配对时还依赖 Sunshine 的连接端口。

Windows 测试包附带 `firewall.ps1`。需要时可在可信专用网络中，用管理员 PowerShell 在解压目录执行 `.\firewall.ps1`。规则绑定程序路径，移动安装目录后请重新核对。无需关闭系统防火墙或将端口公开到互联网。

</details>

<details>
<summary>一台电脑能不能同时打开两个远程桌面？</summary>

可以同时连接不同的主机，例如一台 Windows 和一台 Mac。每台 Windows 被控端同一时间只发送一路自适应桌面画面。如果要另一台设备负责鼠标，选择控制器入口。Mac 接收端的额外控制器需要单独邀请。每台设备都要经过授权。

</details>

<details>
<summary>如何报告连接问题？</summary>

在 Windows 主窗口打开「连接日志」，记录出错时间、两端版本、网络类型、操作入口和完整错误码。提交 [Issue](https://github.com/CroissanTTs/handy/issues) 前，请遮盖 IP、设备名称和二维码。不要上传私钥、配对记录或整个应用数据目录。

</details>

## 在 Mac 上继续开发

在已有 Handy 克隆中执行下列命令。脚本从公开 Apple 构建 27 和本分支的补丁创建独立的构建 29 目录，保留本机正在开发的工程。

```bash
git fetch --no-tags origin codex/windows &&
rev="$(git rev-parse FETCH_HEAD)" &&
git show "${rev}:scripts/build-mac-input.sh" | /bin/bash -s -- "$rev" --prepare-only
```

用 Xcode 打开新目录内的 `AppleApp/Handy.xcodeproj`，选择 HandyMac 或 HandyMobile。要直接测试和签名 Mac 版，将末尾参数改为 `--build` 或 `--build-voice`。开发签名、离线语音与验收见 [构建 29 交接](docs/collaboration/mac-native-input.md)。本分支根目录的 `ipad` 是早期离线预览，联机功能位于脚本生成的工程中。

## 从源码构建

以下步骤在完整源码根目录的 Windows PowerShell 中运行。需要 Git、带 Tkinter 的 Python 3.10+ 和 Windows x64。首次准备依赖需要联网。

<details>
<summary>Windows 桌面程序</summary>

```powershell
python -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements-build.txt
& $python .\scripts\prepare.py
.\scripts\package.ps1 -Python $python -WindowsOnly
& $python .\scripts\package-handy-pc.py
```

完整版输出到 `dist\Handy-Windows-0.12.0-rc.1.zip`，独立版输出到 `dist\HandyPC-0.12.0-rc.1.zip`。如需语音，先运行 `& $python .\scripts\prepare-voice.py --platform windows`，再分别为 PowerShell 和 Python 打包命令增加 `-Voice` 与 `--voice`。请按需选择一种构建，避免覆盖已有同版本产物。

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

语音版为 `build-android.ps1` 追加 `-Voice`。首次准备语音需要联网获取锁定的模型与运行库，安装后的识别在本机完成。

构建脚本会按 `dependencies.lock.json` 获取固定版本的 Moonlight Android，应用 `patches/android.patch`，并构建 UTF-8 JNI 桥。调试 APK 输出到 `android\app\build\outputs\apk\nonRoot\debug\app-nonRoot-debug.apk`。

</details>

[windows/](windows/) 包含桌面端和传输协议，[native/](native/) 包含 JNI 桥，[tests/](tests/) 包含回归测试。Android 的全部定制改动保存在 [补丁](patches/android.patch) 中。在 Mac 或 Windows 上只想阅读或修改 Android 源码时，用 Python 3.10+ 执行 `python3 scripts/prepare.py --android-source-only`（Windows 可用 `python`）。此命令还原上游源码和子模块并应用补丁，跳过安装包等构建依赖。旧版说明和宏配置示例见[历史文档](docs/lan-remote-archive.md)。

## 开发计划

Windows、macOS、Android、iPadOS 和 iOS 控制端已有连接 Windows 与 Mac 的实现。各组合仍需实机验收。Apple 端的变更以构建 29 工程为准。

- [ ] 对十种控制端和被控端组合分别验证首次授权、连续更新、输入法选词、失焦释放、重连和撤销。
- [ ] 在桌面、文件和另一台控制器同时繁忙时测量操作往返与实际显示延迟，核对两端文件摘要。
- [ ] 对照同一段滚动、代码输入和视频，在不同芯片的 Android 真机检查硬解、超分降档与流量。
- [ ] 验证 iPad 全屏显示和手机指向校准，比较不同机型离线中英文转写的错误率与耗时。

组合操作支持按键、文本、等待和收藏。语音版使用本地模型生成可编辑草稿，需本人确认发送。详见[组合操作与输入](docs/combo-012.md)。

### Agent 操作（设想）

例如，说「把会议记录整理成待办，贴到电脑上的文档里」。语音输入负责转写，Agent 可以列出整理步骤、目标窗口和待写入内容。用户可以修改、取消或确认执行。当前版本尚未接入 Agent。

欢迎在 [Issues](https://github.com/CroissanTTs/handy/issues) 留下你的设备组合和最想完成的操作。

## 许可证

Handy 的自研代码及对 GPL 组件的修改采用 [GNU GPL 第 3 版](LICENSE)。Android 客户端基于 [Moonlight Android](https://github.com/moonlight-stream/moonlight-android)，Windows 端使用 [Sunshine](https://github.com/SunshineStream/Sunshine)，自适应画面处理使用 Pillow、PyAV 和 FFmpeg。

第三方组件保留各自的版权声明和许可证。依赖来源和二进制分发注意事项见[第三方声明](third_party/NOTICES.md)和 [PyAV / FFmpeg 说明](third_party/PyAV-FFmpeg-NOTICES.md)。
