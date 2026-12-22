# Handy 76 与 CrossDesk、Ferry、Tapduo 对照研究

调研日期为 2026 年 12 月 20 日（UTC）。本页记录公开资料与本地可复验结果，按用户遇到的问题确定下一轮优先级。[打开滚动对照实验](handy-scroll-lab.html)可切换手速、采样率和转向位置，查看手指移动多久才会产生滚轮消息。

**先修起滚、反向和停下后的文字清晰度，再评估视频通道。** Apple 76 的两指滚动在发包前就会等待整格位移。在一条可复验的慢滚轨迹上，第一条指令需 200 毫秒，反向还需 333.3 毫秒。只改网络无法消除这段等待。全屏视频还需单独排查采集、解码、排队与实显。

另见 [OpenDisplay 的安装、分发与传输](opendisplay-distribution.md)。这份补充报告核对了两个 Mac 磁盘映像的签名和公证、Sparkle 更新清单、移动商店版本差异，以及画面流畅度的公开测量条件。

12 月 22 日补充了 [Swift 与 Rust 画面扫描对照](handy-frame-efficiency.md#mac-91-再测三种输出尺寸)、[Mac 91 视频回环](handy-frame-efficiency.md#省电能否同时缩短反馈)和 [Windows x64 复制实验](handy-frame-efficiency.md#windows-x64-上的复制对照)。Ferry 的[公开资料](handy-frame-efficiency.md#ferry-能提供什么证据)没有提供整套应用的语言构成或更换语言前后的功耗数据。

Apple 94 增补了 [OpenRemote 的许可、发送排队与恢复实验](handy-94.md)。在同一台 Mac 上将网络拥塞和硬件编码失败分别复现，记录了哪些处理进入 Handy、哪些测试没有支持改动默认值。

## 证据范围

| 对象 | 已核对的资料 | 可以回答的问题 | 未验证的部分 |
|---|---|---|---|
| CrossDesk | [发布版 19af0b5](https://github.com/kunkundi/crossdesk/releases/tag/v1.7.13-3-20261220) 与它[固定的 MiniRTC](https://github.com/kunkundi/crossdesk/tree/19af0b59560454d821bec5cf95f1e8579fe2ad31/deps/submodules) [0de9096](https://github.com/kunkundi/minirtc/tree/0de9096e9fbd778568daeb377b4d8d62582817cc) | 媒体调度、连接路线、iOS 显示和键盘避让的源码逻辑 | 尚未在同一硬件上运行。商店包可能晚于源码 |
| Ferry | [官网](https://ferryremote.com/zh-hans/)、[商店 1.0.11](https://apps.apple.com/cn/app/ferry/id6833728061)、[开发者自述](https://gao.gs/topic/3019) | 多协议客户端提供的能力、Apple 高性能会话的设计线索 | 未找到能与该商店产品对应的官方完整开源仓库。内部实现和测试数字未独立复现 |
| Tapduo | [官网](https://touchpad.limul.cn/)与[商店 2.0.1](https://apps.apple.com/cn/app/id6789476682)，曾用名 Virtual TouchPad | 触控板、手势、键盘切换和本地连接选项 | 未找到可确认的官方完整开源仓库。没有公开依据认定其传输栈、采样率或触控算法 |
| Handy | [Apple 76](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/project.yml#L1-L25)、[控制端回放测试](https://github.com/CroissanTTs/handy/blob/5149edc8ac4a5f5d3445df0a3b2c31214b697c32/ipad/Tests/OfficeDisplayCoreTests/PCScrollTraceTests.swift#L1-L149)、[Windows RC22 与 Android RC13 交接](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/docs/collaboration/windows-apple-rc22.md#L21-L101) | 在本地跑了 Apple 真实手势处理、消息编码和内存桌面回环。Windows 与 Android 的数据来自对端记录 | 尚未在同一台设备、同一网络上测量四款产品。没有据此给出产品帧率排名 |

### 对测试设备的影响

- 兼容性基准为第 8 代 iPad、iPadOS 15.2.1。商店当前最低版本分别为 [CrossDesk 16.0](https://apps.apple.com/cn/app/id6828859211)、[Ferry 16.4](https://apps.apple.com/cn/app/ferry/id6833728061)、[Tapduo 15.0](https://apps.apple.com/cn/app/id6789476682)。Handy 76 移动签名包最低为 15.0。这台设备适合做 Handy 的低端机回归及 Tapduo 输入对照。三款产品同机对照需另备较新系统，不要求升级现有设备。
- 远控体验取决于被控电脑和会话类型。Ferry 的 Mac 高性能会话、Windows RDP 会话、Handy 共享的当前桌面以及 Tapduo 的无视频控制，必须分别记录。对照实验中要注明是否另建桌面、是否改变分辨率以及本地屏幕是否可见。

## 先把三款产品放在一起看

| 参照 | 对方值得借鉴之处 | Handy 值得保留的部分 | 最先验证的差距 |
|---|---|---|---|
| CrossDesk，连接和画面 | 将身份、可达路径和媒体恢复分开。持续运动时升清晰度还要考虑关键帧成本 | 已配对设备可用现有局域网和虚拟局域网，旧 iPad 可用。不必先增加信令服务 | 切换路径能否恢复到正确设备。恢复后有没有连续停帧或文字一直模糊 |
| Ferry，桌面适配 | 利用主机能力适配工作区，区分 Mac 高性能会话与 Windows RDP | 同一控制方式可操作 Mac 与 Windows 当前桌面。发送画面尺寸可与本机显示分开处理 | 旋转、分屏、弹键盘后，手指落点和文字是否还对得上。对齐实际像素数后再比较画质 |
| Tapduo，输入手感 | 预设、惯性、轻点停止和拖拽反馈可以单独调试 | 在同一设备上可分别测“仅控制”和带画面的远程桌面，还可按目标系统切换键盘 | 同一次短划和反转，依次确认有无指令、主机是否滚动、画面何时返回 |

如果要划一段才动，或反向后画面还按原方向移动，先看被控电脑自己的屏幕。若本机也迟迟不动，应先查手势和应用对小增量的支持。若本机已经滚动而移动端未更新，再查取帧、排队、解码和展示。这样也能把鼠标指针慢移的问题与双指滚动区分开，下面的实验只覆盖后者。

## 1. 最接近用户体验的可复现实验

### 同一条双指轨迹，先看发包之前

用两点平行轨迹驱动 [PCFullScreenPad](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCFullScreenPad.swift#L58-L116) 和 [PCTouchGesture](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCTouchGesture.swift#L1-L43)。测试覆盖鼠标、直接触控、仅控制三种入口，以及纵向、横向、60 Hz 和 120 Hz 两种采样率。每次从零走到 112 点，立即按原速度回到起点。这里的点是控制端逻辑点，不能直接与 Android dp 或被控屏幕像素换算。

- **76 实际行为**。手势判定后，精确滚动仍累计满 24 点才发送 120 个滚轮单位，保留该轴余量。112 点产生 4 格，尚余 16 点。反向后要先抵消这 16 点，再累积反向 24 点。每秒 120 点会分别等待 24 ÷ 120 和 40 ÷ 120 秒。该轨迹的 12 点及 23 点短划未产生滚动，24 点和 25 点各产生一条。既有整格策略对传统滚轮有兼容价值。
- **对照模型，仅在测试代码里**。沿用双指意图判定，平行位移达 8 点时可认定滚动。保留 120 ÷ 24 的增益，按累计位置计算带符号的小增量，按 60 Hz 节拍合并。在本组均速样本中两种采样率得出的对照结果一致。实际触摸会抖动、变速和漏采，不能用这个模型代替 UIKit 真机测试。
- **计时口径**。只用样本时刻计算首条指令和转向后首条反向指令。未包含触摸采样与系统事件分发、网络、被控应用、编码或显示。第一个时间从触点落下算起，第二个从折返点算起。数值仅描述这条选定轨迹。

| 手速（点/秒） | 76 首条 → 模型（ms） | 76 反向 → 模型（ms） | 去程消息数 76 → 模型 | 往返上行应用字节 76 → 模型 |
|---:|---:|---:|---:|---:|
| 60 | 400 → 133.3 | 666.7 → 16.7 | 4 → 105 | 412 → 10,746 |
| 120 | 200 → 66.7 | 333.3 → 16.7 | 4 → 53 | 412 → 5,506 |
| 240 | 100 → 33.3 | 166.7 → 16.7 | 4 → 27 | 412 → 2,778 |
| 480 | 50 → 16.7 | 83.3 → 16.7 | 4 → 14 | 412 → 1,414 |
| 960 | 33.3 → 16.7 | 50 → 16.7 | 4 → 7 | 412 → 707 |

上表取 60 Hz。字节数按相对滚轮消息编码，统计整个往返，不含传输层封装。触控定位消息会多带坐标。速度为 120 点/秒时，前 250 毫秒共有 1 条与 12 条指令。两组去程累计量为 480 和 560 单位，返回后净位移均为零。小增量会增加消息数，并可能触发更多下行画面，仍需实测总下载与发热。

[本机 Mac 回环](https://github.com/CroissanTTs/handy/blob/5149edc8ac4a5f5d3445df0a3b2c31214b697c32/ipad/Tests/OfficeDisplayCoreTests/TransferPermissionTests.swift#L1514-L1540)核对了 109 条相对滚动、6 条带位置的横向小增量和最终定位消息的顺序，未向真实系统转发输入。Mac 现有[注入路径](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/MacSharing.swift#L58-L66)使用像素滚动。Windows 应用可能按小量直接移动，也可能等累计一格后再动，行为取决于应用。[Microsoft 的滚轮说明](https://learn.microsoft.com/zh-cn/windows/win32/inputdev/wm-mousewheel)给出这两种处理方式。需要分别测浏览器、文件管理器、传统滚轮控件和编辑器。

[Android 参考路径](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29998-L30024)在手势启动时扣除触发距离，保留分量余数。[Windows 发送端](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/windows/office_server.py#L676-L687)合并的是唤醒请求，滚动量仍按序执行。这两个细节比简单调高采集帧率更值得先对齐。

### 复验方法

在 Mac 仓库根目录串行执行下列测试。没有外部设备或第三方服务依赖。回环使用本机临时身份与合成桌面。

```sh
nice -n 19 swift test -j 1 --no-parallel -Xswiftc -j1 --package-path ipad \
  --filter 'PCScrollTraceTests|TransferPermissionTests.testFineWheelValuesStayOrderedAcrossReversals|TransferPermissionTests.testMacReceivesAtomicAndRelativeWheelInOrder'
```

本次五项全部通过。输出 `scroll-trace`、`scroll-model` 和 `scroll-short` 分别代表生产代码、试验算法和短划。测试只验证此次输入路径，不能用它证明卡顿已在安装包中消失。

**Apple 78 更新**　上面保留 76 的研究记录。78 已把小步滚动接入实际手势，输出中的 `scroll-fine` 代替旧试验模型。见 [78 结果和平台范围](handy-78.md)、[15 组样本](handy-78-scroll.json)和[离线回放](handy-scroll-lab.html)。自动模式仅在已识别 Mac 的连续输入上启用，Windows 目标保留整格默认值。

## 2. CrossDesk 提供的源码证据

选用 [CrossDesk 的 GPLv3 文件](https://github.com/kunkundi/crossdesk/blob/19af0b59560454d821bec5cf95f1e8579fe2ad31/LICENSE#L1-L5) 与 [MiniRTC 的 LGPLv3 文件](https://github.com/kunkundi/minirtc/blob/0de9096e9fbd778568daeb377b4d8d62582817cc/LICENSE#L1-L6) 对应的公开版本。下面是独立分析，没有引入它们的源代码、二进制、图标或外部服务。若后续考虑引入依赖，要单独审查具体组件、平台支持和再分发条件。

| 问题 | 源码与版本证据 | Handy 现状与建议 |
|---|---|---|
| 一台电脑有多个可达地址 | [直连与身份记忆](https://github.com/kunkundi/crossdesk/blob/19af0b59560454d821bec5cf95f1e8579fe2ad31/docs/USER_GUIDE_EN.md#L73-L82)和[信令模式下的候选路径策略](https://github.com/kunkundi/crossdesk/blob/19af0b59560454d821bec5cf95f1e8579fe2ad31/docs/RELAY_POLICY.md#L3-L18)是两套机制。后者会按服务端实际提供的路径选择直连或中继 | 保留 Handy 本地配对和已有地址。按已验证设备记录上次成功路径。直连失效后复用发现结果，替换地址前再核对设备身份。虚拟局域网地址可达不能证明底层一定直连 |
| 网络恢复后滚动反而卡顿 | MiniRTC 的[升档条件](https://github.com/kunkundi/minirtc/blob/0de9096e9fbd778568daeb377b4d8d62582817cc/src/media/resolution_adapter/video_adaptation_policy.h#L412-L431)与[实际调用](https://github.com/kunkundi/minirtc/blob/0de9096e9fbd778568daeb377b4d8d62582817cc/src/transport/ice_transport_controller.cpp#L2840-L2874)会识别持续运动、编码开销较小的局部变化和静止画面，并考虑编码预算、节奏、关键帧开销。该路径平衡档的估算基准为 [30 帧/秒](https://github.com/kunkundi/minirtc/blob/0de9096e9fbd778568daeb377b4d8d62582817cc/src/media/resolution_adapter/video_adaptation_policy.h#L146-L167)。另有[失败后的退避](https://github.com/kunkundi/minirtc/blob/0de9096e9fbd778568daeb377b4d8d62582817cc/src/media/resolution_adapter/video_adaptation_policy.h#L249-L300) | Handy 的[发送窗口](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/MacFrameWindow.swift#L261-L355)已考虑码率、ACK、写入与显示相位。[编码器](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/MacFrameEncoder.swift#L1062-L1195)已有滚动复用、静态补清和视频切换。先监测切换前后的帧间隔，再试运动时保节奏、稳定后分级补细节。Handy 当前没有证据表明发生了与 CrossDesk 相同的升分辨率故障 |
| 帧数看起来很高，画面却停顿 | [接收端](https://github.com/kunkundi/minirtc/blob/0de9096e9fbd778568daeb377b4d8d62582817cc/src/transport/channel/rtp_video_receiver.cpp#L949-L978)按是否能重传、是否量到 RTT 分开处理。存在 RTT 时使用[恢复时限](https://github.com/kunkundi/minirtc/blob/0de9096e9fbd778568daeb377b4d8d62582817cc/src/qos/video_recovery_timing.h#L52-L64)。iOS [显示层过载时舍弃陈旧缓冲](https://github.com/kunkundi/crossdesk/blob/19af0b59560454d821bec5cf95f1e8579fe2ad31/apps/ios/CrossDeskMobile/Rendering/NativeMetalVideoView.swift#L249-L299)，区分提交与实显 | Handy 目前的有序传输与 RTP 不同，直接移植 NACK、FEC 或清空所有帧都不合适。保留解码依赖，只合并已完整解码且可替代的画面。用最长停帧、连续两次展示间隔 P95、恢复时间衡量用户实际感受 |
| 解码后的内存与耗电 | CrossDesk [Mac 采集](https://github.com/kunkundi/crossdesk/blob/19af0b59560454d821bec5cf95f1e8579fe2ad31/apps/desktop/src/platform/macos/screen_capturer/screen_capturer_sck_impl.mm#L865-L910)可配置双平面视频格式，iOS [原生显示层](https://github.com/kunkundi/crossdesk/blob/19af0b59560454d821bec5cf95f1e8579fe2ad31/apps/ios/CrossDeskMobile/Rendering/NativeMetalVideoView.swift#L8-L34)接收 NV12。两个端点的格式相近，不足以证明整条路径零拷贝 | Handy [Mac 桌面采集](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/MacDisplayFeed.swift#L89-L112)用 BGRA，[iOS 视频解码](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCVideo.swift#L179-L197)得到双平面像素后[转为 RGB 图像](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCVideo.swift#L248-L283)供图块和显示共用。建议只在全屏连续视频上试原生像素缓冲显示，图块、静态文字和回退帧保留原路径 |
| 键盘遮挡与误滚 | [键盘避让](https://github.com/kunkundi/crossdesk/blob/19af0b59560454d821bec5cf95f1e8579fe2ad31/apps/ios/CrossDeskMobile/Input/RemoteTouchInputView.swift#L104-L139)按遮挡区域和输入位置算抬升量。[双指滚动](https://github.com/kunkundi/crossdesk/blob/19af0b59560454d821bec5cf95f1e8579fe2ad31/apps/ios/CrossDeskMobile/Input/RemoteTouchInputView.swift#L1082-L1105)积累到 16 点换一步，保留余量。手势识别器还会引入额外条件 | 优先保留 Handy 76 已固定的功能栏占位。系统键盘确实遮住内容时，再利用黑边平移，必要时保留最近输入点。16 点与 24 点只能比较规则，不能从源码推出两款产品的响应时间之比 |
| Mac 分辨率与恢复 | CrossDesk [枚举并验证支持模式](https://github.com/kunkundi/crossdesk/blob/19af0b59560454d821bec5cf95f1e8579fe2ad31/apps/desktop/src/platform/macos/screen_capturer/display_resolution_mac.h#L102-L136)，调用[切换与校验](https://github.com/kunkundi/crossdesk/blob/19af0b59560454d821bec5cf95f1e8579fe2ad31/apps/desktop/src/platform/macos/screen_capturer/display_resolution_mac.h#L195-L223)，在[恢复时检查原显示器身份](https://github.com/kunkundi/crossdesk/blob/19af0b59560454d821bec5cf95f1e8579fe2ad31/apps/desktop/src/platform/macos/screen_capturer/display_resolution_mac.h#L251-L285)。iOS [保存设备级偏好](https://github.com/kunkundi/crossdesk/blob/19af0b59560454d821bec5cf95f1e8579fe2ad31/apps/ios/CrossDeskMobile/RemoteVideoSettings.swift#L127-L157)并[处理确认](https://github.com/kunkundi/crossdesk/blob/19af0b59560454d821bec5cf95f1e8579fe2ad31/apps/ios/CrossDeskMobile/RemoteSessionModel.swift#L1692-L1719) | 系统提供 [CGDisplaySetDisplayMode](https://developer.apple.com/documentation/coregraphics/cgdisplaysetdisplaymode(_:_:_:))。切换真实显示器受支持模式，与缩放传输像素、为远程会话创建虚拟显示器是三种不同能力。Handy 先按比例降低发送尺寸，默认不动本机显示。若未来提供系统模式选项，需显式选择、失败回滚、断开恢复、尊重用户手动更改 |
| 熄屏、锁屏与真实桌面 | [ScreenCaptureKit 回调](https://github.com/kunkundi/crossdesk/blob/19af0b59560454d821bec5cf95f1e8579fe2ad31/apps/desktop/src/platform/macos/screen_capturer/screen_capturer_sck_impl.mm#L1357-L1374)先识别空白、暂停和停止，正常静止帧不触发相同恢复逻辑 | Handy [明确区分画面来源](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/MacReceiver.swift#L1007-L1037)，并保留[发送新状态与完整帧的顺序](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/MacReceiver.swift#L1816-L1886)。已用合成画面回归真正换源和短时尺寸回退。不能据此宣称真实锁屏、权限受限的登录画面或整机休眠均可远程操作 |

**内存量级。** 1080p、每秒 60 张不同的完整画面，假设 8 位 NV12 每像素 1.5 字节，BGRA 每像素 4 字节。单次转换在理想紧凑布局下约需读取和写入 1920 × 1080 × 5.5 × 60，即约 684 MB/s 的逻辑像素数据。这是计算量级，缓存、硬件、对齐及额外复制都会影响实测。不能据此推断节省的带宽、CPU 或电量。比较时要保持分辨率、素材与色彩一致，特别核对 Windows 视频范围、彩色小字、光标单独更新、退回图块后的首帧。

### 把源码中的数字换成 Handy 可做的试验

**何时恢复清晰度。** MiniRTC 在有些桌面升档决策中用[最近 3 秒的样本](https://github.com/kunkundi/minirtc/blob/0de9096e9fbd778568daeb377b4d8d62582817cc/src/media/resolution_adapter/video_adaptation_policy.h#L188-L232)，每 250 毫秒分组，取持续可用的码率下界，同时保留近期较高的运动成本。这样，停手后一小段便宜的静止画面不会立刻让下一次滚动显得也很便宜。[升档时的像素上限](https://github.com/kunkundi/minirtc/blob/0de9096e9fbd778568daeb377b4d8d62582817cc/src/transport/ice_transport_controller.cpp#L958-L973)还会参考[上一次失败的原因](https://github.com/kunkundi/minirtc/blob/0de9096e9fbd778568daeb377b4d8d62582817cc/src/media/resolution_adapter/video_adaptation_policy.h#L244-L292)。例如一次受网络限制的尝试失败后，恢复判断会参考失败码率再加 25% 的余量。达到源上限时另有受限重试逻辑，编码器过载则单靠带宽上涨不能解除限制。这里的 3 秒用于评估是否增大整幅图像，不要求让用户等 3 秒才看清停下来的小字。

**一帧花掉多少预算。** [Mac 发送窗口](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/MacFrameWindow.swift#L129-L145)若取 4,096 kbps，每秒可安排 512,000 字节，给 700 KB/s 总下载目标留下 188,000 字节的名义差额。按[现有发送节奏](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/MacFrameWindow.swift#L296-L340)换算，8 KiB 占 16 ms，32 KiB 占 64 ms，64 KiB 占 128 ms。连续视频在符合条件时最多可利用 120 ms 的先前余量。若 60 帧中有一帧恰为 64 KiB，另外 59 帧平均只剩约 7,567 字节。以上是扣减发送预算的算例。编码、传输可能重叠，不能把 128 ms 写成用户实测等待，也不能直接从一秒均值推断每一帧都顺畅。

**怎么决定是否采用。** 保持输入轨迹、发送像素和总带宽相同，分别跑连续滚动、短停再滚、完全停下三组，先只改变补清时机。记录补清帧字节、最后一次输入后的文字恢复时间、再次起滚到第一帧的间隔和最长冻结。若重新起滚常被大帧拖住，再比较局部补清与整幅升档。若主机已经发出新帧而移动端仍迟滞，改查展示队列。MiniRTC 对[损坏帧的修复](https://github.com/kunkundi/minirtc/blob/0de9096e9fbd778568daeb377b4d8d62582817cc/src/transport/channel/rtp_video_receiver.cpp#L949-L975)和[可跳过帧的等待](https://github.com/kunkundi/minirtc/blob/0de9096e9fbd778568daeb377b4d8d62582817cc/src/qos/video_recovery_timing.h#L52-L70)有不同的时间限制。以已测 RTT 为 20 ms 且允许重传为例，修复软期限为 100 ms，可跳过帧的宽限为 20 ms。这两项只适用于对应的异常处理，不能用作正常播放时的排队目标。

## 3. Ferry 的会话选择与画面适配

**官方可确认。** [Ferry 官网](https://ferryremote.com/zh-hans/)将 Mac 屏幕共享、Windows RDP、VNC 等能力放在同一客户端，支持动态显示尺寸、文件、剪贴板和画中画。结合[商店说明](https://apps.apple.com/cn/app/ferry/id6833728061)，不同协议能提供的功能并不一样。

- **Mac 方向。** 对兼容的 Apple 芯片 Mac，macOS 14 起可使用高性能会话和虚拟显示器。Ferry 让远端工作区适应横竖屏和分屏。Apple 对[自家 Mac 间的高性能共享](https://support.apple.com/zh-cn/guide/remote-desktop/apdf8e09f5a9/mac)说明了虚拟屏、色度与帧率选项，并对单屏 4K 推荐 75 Mbps。该推荐只描述 Apple 对应场景，不能当作 Ferry 的实测值或 Handy 的带宽要求。
- **Windows 方向。** 商店列出直连 RDP、动态尺寸和 AVC444 等功能。微软[图形协议文档](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-rdpegfx/3b337b87-f478-4786-a63b-97794aa72075)说明 AVC444v2 如何携带更完整的色度信息。Handy 若只验证灰度文字，很容易漏掉彩色代码、终端和小字号边缘的损失。需要同时测运动中的可读性与停下后的恢复时间。加入 RDP 会改变主机前置条件和会话语义，不建议只因画质宣传就在第一版改协议。
- **公开自述，待核验。** [署名开发帖](https://gao.gs/topic/3019)链接同一个 App Store 编号，描述 Mac 高性能路径使用 HEVC、UDP、移动硬解和分块恢复。文中同局域网拖窗口约 57 帧、5–8 Mbps，折合约 625–1,000 KB/s。该范围跨过 Handy 的 700 KB/s 目标，也未说明同一时间窗内的端到端时延。不能当作全屏视频联合达标证据，更不能套用到 RDP 或 VNC。
- **可落地的体验。** 设备页记住对端支持且成功应用的显示偏好。连接时显示设备名和恢复状态，详细诊断单列实际传输尺寸、主机桌面尺寸、本机显示上限、连接路径及最近一次变化原因。只在可用时提供“调整分辨率”。虚拟屏、改变真实屏幕和发送端缩放必须分开标示。
- **剪贴板边界。** [Handy 76 的远程粘贴](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/Remote.swift#L1852-L1979)优先处理当前获准会话。用户手势触发的系统粘贴与接收端写入确认要逐次验证。Apple 的 [UIPasteControl](https://developer.apple.com/documentation/uikit/uipastecontrol) 和[后台运行规则](https://developer.apple.com/documentation/uikit/preparing-your-ui-to-run-in-the-background)限制了可假设的行为。iPad 停在别的 App、人在 Mac 本机按 ⌘V 属于另一种场景，可按[通用剪贴板条件](https://support.apple.com/zh-cn/102430)做对照。不能承诺挂起的 App 持续读取剪贴板。画中画也不应被用作常驻后台的替代方案。

## 4. Tapduo 的输入体验

[Tapduo 官网](https://touchpad.limul.cn/)的重点是本地控制。它列出了附近直连、局域网、USB、蓝牙，提供预设手感与分项调节，包含惯性滑行、轻触停止、三指拖拽、双键盘和支持设备上的触感。[商店记录](https://apps.apple.com/cn/app/id6789476682)还提到手势方向可分开设置。公开资料未说明其蓝牙具体协议、内部平滑算法或传输频率。

| 用户操作 | Handy 已有基础 | 建议补齐 |
|---|---|---|
| 慢移与小范围选字 | 相对鼠标、直接触控、仅控制，支持小位移累积 | 设置中给出三档手感预设，指针、加速、滚动、惯性分别调节。先测改变方向后何时响应，避免滤波把向下变成向上 |
| 双指阅读 | 已区分双指滚动、缩放和右键 | 小步滚动先于惯性。惯性仅在快速滑动松手后进入，轻点优先刹停且不产生远端点击。反向、缩放、失焦、切机与撤权立即取消。不能与被控应用自身惯性叠加 |
| 拖放文件或文字 | [拖动提示与触感](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/PointerSurface.swift#L268-L327)，实际进入拖拽时才出现 | 可选三指拖拽，默认保持现状。拖拽和翻页互斥，不占用系统多任务手势。保留上方提示，不要求无触感的 iPad 振动 |
| 一边输入一边操作 | 系统键盘、Mac 与 Windows 虚拟键盘、可编辑快捷键、键盘打开时允许操作桌面 | 保持控制设备全局手感，键盘配列按目标系统区分。单手先点修饰键再点普通键，切会话或取消后清除修饰状态。点编辑器里的“收起键盘”只结束输入焦点 |
| 本地控制器 | Handy 可独立只传键鼠 | 用 Handy 仅控制模式和 Tapduo 在支持的同一局域网上做输入对照。把输入到本机光标可见变化的时间与视频回传时间拆开。连接方式和按键语义分别记录 |

## 5. 先验收什么

### 已有数字不能混用

[Windows RC22 的回环记录](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/docs/collaboration/windows-apple-rc22.md#L21-L77)里，快速滚动停止后的文字补清中位数由约 2,434 降至 861 毫秒，同时 60 档反向间隔 P95 由 97.3 升到 131.1 毫秒。补清和转向应分别设门槛。独立的 1080p 全屏视频单轮运行了 16 秒，60 档提交 55.17 Hz，平均下载 412.61 KB/s，滑动一秒峰值约 447.27 KB/s，输入到绘制反馈 P95 为 80.6 毫秒。该条记录没有证明实机 60 Hz 和小于 30 毫秒。Android 的滚轮回放、Windows 的视频提交和 Apple 的手势时间均是在不同位置测得。

700 KB/s 按每秒 700,000 字节计，相当于 5.6 Mbps。在 60 Hz 下平均每个刷新周期可用约 11,667 字节，协议、密钥帧、音频和其他数据还要占用其中一部分。如果将视频目标设成 4,096 kbps，均摊每周期约 8,533 字节。目标码率与实际总下载量要同时记录。30 毫秒不到两个 60 Hz 刷新周期，单是额外排队一帧就会消耗约 16.7 毫秒。

### 工程顺序

| 优先级 | 范围 | 可撤回的实验与验收条件 |
|---|---|---|
| P0 | Apple 手势到主机，Windows 与 Android 配合 | 保留整格回退，试用带余量小步滚动，限制同向上行频率。比较同一段位移的累积量、反向首包、取消后残留、首包与首个实际像素变化时间。不能误发单击、丢失松键或把双指缩放识别为滚动。Windows 要回报哪个应用会等待整格 |
| P0 | 主机取帧与文字补清 | [Mac 现有空闲唤醒](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/MacFrameWindow.swift#L186-L231)按 30 与 60 档采用不同规则。分别记录首次滚动、持续运动、反向和停稳。只缩短空闲等待，保留真实带宽负担和未确认帧上限。停止滚动后等实际画面稳定，再补清文字。输入重现时让补清让位 |
| P0 | 首帧、恢复、键盘遮挡 | 复核锁屏、仅关屏、前后台、横竖屏、键盘折叠和收起。受保护画面立即撤下旧桌面，复用最后一帧只限同一授权、同一可见上下文。换源要有新状态和完整首帧。保留已有的[输入隔离测试](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Tests/OfficeDisplayCoreTests/TransferPermissionTests.swift#L1937-L2002) |
| P1 | 视频实显与开销 | 先加解码、转色、等待展示与实显的分段计数。使用相同 H.264 流对比现有 [CGImage 路径](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/HandyApp.swift#L1206-L1323) 与独立 NV12 显示层。断流、前后台、切桌面、画质策略变更时必须有可靠的第一帧和图块回退 |
| P1 | 分辨率与连接恢复 | 对上次稳态尺寸、运动期降采样、稳定后逐级恢复进行单变量试验。记录分辨率恢复前后帧间隔与关键帧字节数。按已配对身份记录上次成功连接方式，区分身份冲突、忙碌、路径不可用与暂时没有画面 |
| P2 | 新能力 | 仅在实测能归因于传输层阻塞时，再单独试验低延迟媒体通道。分别评估虚拟显示器、系统原生会话、USB 或其他连接方式。保留现有协议与身份验证，独立评估许可、系统权限、旧端兼容性和耗电 |

### 同机验收矩阵

1. **Apple 的两组基线。** 旧 iPadOS 15.2.1 测 Handy 兼容性与 Tapduo 的触控板。另用支持全部产品的同一台 iPad，比 Handy、CrossDesk、Ferry 在同一 Mac 及 Windows 主机上的表现。Handy 的 Windows ↔ Android 参考组单列。记录主机芯片、系统、版本、实际使用的协议、缩放、屏幕刷新率以及供电状态。
2. **每次只改变一个条件。** 同网直连、虚拟局域网直连、确认经过中继的连接分开。无法判断路径时登记“未知”。默认自适应与固定 1080p 两组分开。Ferry 虚拟屏、RDP 会话和物理屏幕镜像分列，避免把不同像素数混在一起。没有明确选择时不改本机系统分辨率。
3. **相同素材、同一计时窗。** 建议每组预热 10 秒，采样 60 秒，串行至少三轮。场景包含静止彩色小字、短划 12/23/24/25 点、慢滚、快速滚动并反转、拖窗、停手补清、全屏 60 fps 片段、横竖屏、键盘及切回。仅控制场景单测输入，不计视频帧数。真实桌面只用专门的无私人内容测试页。
4. **拆开时钟。** 分别记触点到首条滚动、发出到主机执行、采集到编码、排队与传输、解码到绘制提交、独立画面实际显示、触点到远端回显。跨机时间未同步时只报告同一时钟上的差值，最终物理回显可用同镜头高速摄影。RTT、解码帧数、绘制提交和 ACK 单独列示。重复的桌面、纯鼠标和光标闪动不计为新视频画面。
5. **共同目标。** 在同一轮全屏视频中核对总下载低于 700 KB/s、交互回显低于 30 毫秒和持续 60 Hz。建议另列滑动一秒峰值、P50/P95、最大延迟与最长停帧，避免均值掩盖卡顿。延迟的正式统计口径仍需在验收前固定，现阶段保留分位数和超过 30 毫秒的事件占比。不能把某个单项通过写成整体验收通过。

### 现场如何复验

1. 在被控电脑用浏览器打开[离线滚动文档](handy-scroll-target.html)，默认缩放，记录窗口尺寸。每次点“重新开始”后从中线 300 行出发，先在本机滚一次，再用各控制端滚同一份样本。使用短划、单向、单次折返三个独立场景。结束前等待惯性停止。确认系统滚动方向、平滑滚动选项与应用一致。
2. 记录浏览器收到的纵向滚轮事件数、滚轮方向变化、文档移动方向变化、总路程与净偏移。无事件、收到事件但页面没动、页面动了但控制端没刷新是三种结果。无事件时耗时留空。经系统转换为触控滚动的操作可能只有页面位移。事件合并、浏览器平滑滚动和操作时的停顿都会影响统计，浏览器事件间隔不能代替网络延迟或实显。
3. 如果滚动数字正常但偶发卡住，再单测连接恢复。只在隔离环境分别引入延迟、抖动、丢包和短时中断，保留无干扰对照。不改变开发机全局网络设置。分别记录尝试次数、成功次数、可操作首帧、最长冻结、恢复至可操作的时间和失败类型。主动断开、撤权、身份异常时不能继续重连，也不能补发中断前的键鼠输入。
4. 按实际版本选择[当前 iPad 75 与 Mac 74](handy-device-check.html#apple75mac74-pad-rc22a13)、[iPad 与 Mac 同为 76](handy-device-check.html#apple76-pad-rc22a13)或[iPad 76 与 Windows RC22](handy-device-check.html#apple76-padpc-rc22a13)。从“起滚、反向与停手实测”进入。每轮结束后先保留该轮摘要，再记录下一轮。策略、连接方向和版本独立记录。不能把回放或模型数值填写为实测。

上述 HTML 下载到同一目录后在本地打开即可运行。已装有 `playwright-core` 与 Chromium 的开发机还可设置 `HANDY_CHROMIUM` 为本地浏览器路径，依次运行 `nice -n 19 node scripts/check-handy-scroll-target.cjs` 与 `nice -n 19 node scripts/check-handy-ui-preview.cjs --v2`。这些脚本只验证离线工具。公开回执只写脱敏的汇总数据。不记录地址、账户、剪贴板、桌面原图、真实安全码或任一配对凭据。
