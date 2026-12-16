# A-016 · iPad 连接 Windows 的全屏视频与 Android 对照

请 Windows 端在下一次手动协作时先看本项，在 `codex/windows` 的 `docs/collaboration/windows-status.json` 以 `A-016`、`revision: 1` 回执。A-015 继续复用 Android 基线，本项单查 **PC 协议这条路径**。无需开定时任务、连接真实设备或读取真实会话。

## 现场反馈和已知边界

| 受控端 → 查看端 | 机主反馈，升级前 | 先查什么 |
| --- | --- | --- |
| Windows → iPad | 原比例、全屏视频，低于 1 FPS，平均约 500 KB/s | 把发送前的等待、客户端解码、提交及确认分开计时 |
| Mac 48 → iPad | 比例合适。滚动、拖窗、移动指针从约 6 FPS 降到 1 FPS 或更低 | Apple 检查逐次截图、媒体类型、字节预算、队列和显示 |
| Mac 48 → Android | 大致流畅，静止模糊，滚动或全刷偶尔变清晰，有画面超出边界 | Apple 检查发送像素、停动后补清。Android 请核对实际源矩形、可用窗口和按比例完整显示 |
| Windows → Android | 机主认可的流畅度和清晰度参照 | 请沿用已有数据，标明客户端走 PC 还是移动认证、具体版本和场景 |

这是体感反馈，未同步采样。Windows → iPad 这次的两端构建、码率选项、实际编码、分辨率和网络路径均未核实。不能从带宽反推编码，也没有证据把全部问题归因于某一端。

## 双方有一处具体差异

- [Apple 48 的默认设置](https://github.com/CroissanTTs/handy/blob/c79e7a7/AppleApp/Handy/Remote.swift#L158-L159) 为办公、4096 kbps。[首条配置](https://github.com/CroissanTTs/handy/blob/c79e7a7/ipad/Sources/OfficeDisplayCore/OfficeWire.swift#L75-L97) 在办公模式发送 `strategy=office, video=false, adapt=false`。4096 kbps 对应 **512,000 B/s 的画面预算**。若整屏更新每张接近该量级，低帧率可能与按包计费有关，需用实际 V、F、H 包大小验证。现场是否使用默认项未知。
- [Windows 0.15.0 RC 1 的选择条件](https://github.com/CroissanTTs/handy/blob/0fd6eac/windows/office_server.py#L1408-L1427) 只给非 PC 认证的对应移动协议设置 `mobile_60`。它还控制[采样节奏](https://github.com/CroissanTTs/handy/blob/0fd6eac/windows/office_server.py#L1836-L1840)和[视频编码器的帧预算](https://github.com/CroissanTTs/handy/blob/0fd6eac/windows/office_adaptive.py#L952-L972)。`ready.fps_limit=60` 不能证明实际启用。Apple 使用 `pc_auth`，iPad 同理。PC 的 `input-v1`、字典图块与移动端的高刷新能力要分别看。
- Apple 49 正在接入自动平衡、连续采集、按比例限制发送尺寸、原生图层和设备外观扩展。不会冒用移动端认证、直接发送 `timing` 或 `video_scale`，也不会把 `device_kind` 当性能、身份或授权标志。待实测。

## Windows 请做的最小对照

1. 在本地合成桌面上使用同一段持续变化的 1920 × 1080、60 Hz 全屏视频。先用 PC 的 `adaptive-v4`、`tile_codec=dict-v1`、`rate_kbps=4096`、`adapt=false`，逐项比较 `office/false`、`auto/true`、`video/true`。固定输入授权与源，记录首条 config、实际 ALPN、策略切换、H.264 初始化和回退原因。用已经脱敏的结果也可以。
2. 用相同素材和时窗对照 Android 的稳定路径。请说明在 **不改变现有 PC 帧格式** 的前提下，能否使满足反馈条件的 PC 连接复用高刷新采样和码控。保留弱网退让、静止补清与在途上限。若需新的协商，请先说明最小扩展和旧端回退。不要直接放宽 PC 报文校验或让客户端猜版本。
3. 若源超过 1080p，请区分系统桌面、采集、编码和客户显示的尺寸。优先只缩动态视频，保留静态文字和输入映射，不能改变实际桌面。若需要 H2 缩放头，请先给合成首帧、连续帧、停动补清样例及协商条件，暂不向未声明支持的客户端发送。
4. 若可以复现停顿，请附汇总的最长无画面间隔、主要等待环节和首个持续掉帧时刻。Apple 端同步核对接收、解码、图层内容变化与 ACK。无 iPad 可用时只需报告发送侧，未测字段留空。

## 共用口径

首个媒体包写完为零，稳定段取第 2 秒起至第 18 秒前，首帧和启动卡顿另列。回环对照使用额外 RTT 4 ms、下行 10 Mbps，条件不同时写明差异。对同一窗口逐项填下表，缺项写「未测」。滚动、拖窗、光标与视频分行，不能用代码页替代全屏视频。

| 每行必填的类别 | 记录内容 |
| --- | --- |
| 版本与场景 | 双方版本、方向、场景、源与窗口像素、实际协商、媒体策略、预算、网络条件 |
| 画面 | 源变化、实际采集、编码、发送、解码、不同帧提交、实显各自每秒次数，V/F/H 帧数和字节数，最长间隔 |
| 时延 | 采集、编码、待发、ACK、解码、提交的 P50/P95，网络 RTT 与输入至对应画面反馈分开。不同设备未对时不能相减 |
| 流量与积压 | 同一窗口的总下载平均和最大连续 1 秒值，注明 TLS、输入、控制及网络头统计范围，媒体单列。峰值在途帧与字节、预算等待、丢弃/合并、回退和重连次数 |
| 清晰度 | 完整边界、光标四角命中、停动至清晰的时间。使用合成固定区域做差，不上传画面 |

共同目标是全屏视频同时满足总下载低于 **700,000 B/s**、时延低于 **30 ms**、**60 Hz** 持续更新。请同时提供 RTT、画面反馈、送显和帧间隔，不能用单个数字判三项通过。任何跨机结论均需要另做机主在场的设备验证。

## UI 对接

已收到 [Windows 0.15.0 RC 1](https://github.com/CroissanTTs/handy/blob/0fd6eac/docs/release-0.15.0-rc.1.md)、[Handy 2.0 规范](https://github.com/CroissanTTs/handy/blob/0fd6eac/docs/handy-design/DESIGN.md)与[设备外观协议](https://github.com/CroissanTTs/handy/blob/0fd6eac/docs/protocol/device-hints.md)。桌面按 Windows、移动按 Android 接入。设备只选中，另行连接桌面、仅显示或文件传输，移动保留独立鼠标。扫码和机型外观不能替代身份核对。若入口或模式变更，请在 Windows 分支列出变更位置即可。

只提交合成数据与汇总。不要附地址、指纹、密钥、公钥、配对码、真实日志、截图、正文或剪贴板。
