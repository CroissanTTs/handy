# Handy Apple 94 的画面传输与恢复

**优先显示最新桌面，减少明知发不出去的编码。** 这轮改动在 Mac 被控端生效，Windows、Android、iPad 或 iPhone 接收时沿用现有协议。控制端无需启用新功能。另有 [Mac 与 Windows 双向复制和移动端粘贴](apple-windows-controls.md#a-067-双向剪贴板与旧内容覆盖) 的兼容性复验。

## OpenRemote 的许可与可借鉴范围

核对 [pepedd864/open-remote 的固定版本](https://github.com/pepedd864/open-remote/tree/9ab0113fe273f9a9ac7a3fc888d6d3003e66743b)。项目原创部分适用 [CPAL-1.0](https://github.com/pepedd864/open-remote/blob/9ab0113fe273f9a9ac7a3fc888d6d3003e66743b/LICENSE)，附录 B 对含有相关代码的较大作品列出署名要求。第 3、14、15 节还涉及修改、分发、署名及外部部署。[第三方说明](https://github.com/pepedd864/open-remote/blob/9ab0113fe273f9a9ac7a3fc888d6d3003e66743b/THIRD_PARTY.md)中部分组件另有 MIT 等许可，不能据此推定整个项目采用 MIT。本轮在 Handy 既有的编码器、发送窗口和测试工具内独立实现，未复制该项目源码、素材或依赖。

| 观察到的设计 | 在 Handy 中的取舍 |
| --- | --- |
| [采集与编码分开调度](https://github.com/pepedd864/open-remote/blob/9ab0113fe273f9a9ac7a3fc888d6d3003e66743b/internal/agent/capture_flow.go#L24-L98)，发送受阻时保留最新桌面 | 复用现有的 [MacLatestSurface](../../ipad/Sources/OfficeDisplayCore/MacDisplayFeed.swift)，在请求下一帧前算剩余额度。暂停期没有画面队列。确认到达后直接取最新画面，静止时也不需要用户再移动一下鼠标。 |
| [按完整帧处理排队与预测关系](https://github.com/pepedd864/open-remote/blob/9ab0113fe273f9a9ac7a3fc888d6d3003e66743b/internal/agent/sender_pacer.go#L405-L450)，[区分发送能力与编码开销](https://github.com/pepedd864/open-remote/blob/9ab0113fe273f9a9ac7a3fc888d6d3003e66743b/internal/agent/sender_adaptation.go#L110-L162) | 压缩前做保守估计，压缩后用实际字节数复核。已压好但超额的帧不能再作为远端的参考。网络暂时不足时保留健康的硬件，真正的驱动错误走安全回退。 |
| [macOS 多档 H.264 配置](https://github.com/pepedd864/open-remote/blob/9ab0113fe273f9a9ac7a3fc888d6d3003e66743b/packages/openremote_native/macos/openremote_native/Sources/openremote_native/RemoteVideo.swift#L91-L174) | 单独比较低延迟、High 和当前配置。默认档保持原样，避免牺牲帧完整性与旧解码器兼容性。 |
| [接收端排查停顿](https://github.com/pepedd864/open-remote/blob/9ab0113fe273f9a9ac7a3fc888d6d3003e66743b/apps/openremote/lib/pages/session/stream_stall_monitor.dart#L490-L578) | 分开测输入、采集、编码、链路、解码和画面取用。保留 Handy 对暂停、静止和保护画面的处理。只根据低帧数判定断线会误伤静态桌面。 |
| [WebRTC 与 TURN](https://github.com/pepedd864/open-remote/blob/9ab0113fe273f9a9ac7a3fc888d6d3003e66743b/README.zh-CN.md#L205-L238)、[RTP 丢包保护](https://github.com/pepedd864/open-remote/blob/9ab0113fe273f9a9ac7a3fc888d6d3003e66743b/internal/agent/fec.go#L35-L60) | Handy 桌面使用有序的 TLS/TCP。没有叠加重复重传或纠错包，没有更改直连、虚拟局域网、认证或通道协商。若以后试验其他传输方式，需要双方另行测量相同丢包条件下的延迟和额外流量。 |

以上依据来自公开源文件。没有在相同硬件和网络上运行 OpenRemote，不能据此推断两款产品的快慢。

## Mac 发送端

1. [取帧前](../../ipad/Sources/OfficeDisplayCore/MacFrameWindow.swift)只在 60 帧档、视频分离通道已有至少两张未确认视频帧时估计下一帧。取最近两帧的较小字节数，最多按一个刷新周期的字节预算计。余量不足时暂缓采样。一个大关键帧不会单独触发此判断，小帧、办公图块和光标仍按原约束发送。确认部分到达即可重算，仍须按原时间扣除已发字节。
2. [编码完成](../../ipad/Sources/OfficeDisplayCore/MacFrameEncoder.swift)后若超出原余量，先接纳编码期间已到的有效确认。仍放不下时丢弃数据，不提交帧号，不保留待发字节。满足原有高速全屏硬件条件时，复用一个已有的短时备用位，最长三秒。下一次实际选用视频时，必须从最新画面生成带参数集的独立关键帧。取消、改档、改变尺寸和超时会使旧预测失效。硬件拒绝强制关键帧时重新建会话。
3. [窗口测试](../../ipad/Tests/OfficeDisplayCoreTests/MacFrameWindowTests.swift)在 65,536 字节窗口内放入四张各 15,360 字节的未确认帧。只余 4096 字节时暂停。第一张获确认后余量 19,456 字节，无需等清空。过期确认不能解锁，正在写入也不能被抢占。[原生缓冲测试](../../ipad/Tests/OfficeDisplayCoreTests/MacCaptureVideoTests.swift)核对恢复后继续直接提交采集缓冲。

### 独立恢复帧的代价

[硬件复验](../../ipad/Tests/OfficeDisplayCoreTests/MacVideoEncoderTests.swift)使用 1280 × 720 合成移动条纹、4096 kbps 和真实 VideoToolbox。人为制造压好后仍超额，再送一张位置不同的画面。新解码器仅收到恢复帧，须解出正确条纹，随后验证连续解码。通过传入的单调时间控制备用位是否过期，无需真的等待三秒。每轮按复用、新建、新建、复用顺序，交替六组。只计已有画面进入编码器到返回独立包，不含网络、取屏和显示。

| 优化构建，12 次/路径 | 中位耗时 ms | 最短至最长 ms | 每张恢复包字节 |
| --- | ---: | ---: | ---: |
| 已过期，重新创建 | 17.98 | 16.03–18.76 | 2947 |
| 短时复用，强制独立帧 | 6.38 | 5.52–6.54 | 2936 |

相同测试在调试配置下分别为 17.86 和 8.20 毫秒。两条路径均核对独立帧参数、实际像素和下一帧。另测自动档、驱动拒绝、任务取消和改档。这个差值只发生在上述恢复路径。

### 低延迟编码对照

使用同一 Mac、同一组 1920 × 1080 合成动态画面、60 帧档、4096 kbps，单个编码器，每种配置提交 240 张。通过本地独立实验修改 [VideoToolbox 低延迟选项](https://developer.apple.com/documentation/videotoolbox/kvtvideoencoderspecification_enablelowlatencyratecontrol)，未向产品添加试验开关。只计算编码阶段，每档一轮。

| H.264 配置 | 收到 / 提交 | 编码 P95 ms | 成功输出字节 |
| --- | ---: | ---: | ---: |
| 当前默认 | 240 / 240 | 12.890 | 1,761,078 |
| Constrained High 低延迟 | 237 / 240 | 7.251 | 1,701,275 |
| 同一低延迟档加每秒字节限制 | 237 / 240 | 7.248 | 1,701,275 |
| 默认档加最高实时帧率提示 | 240 / 240 | 12.868 | 1,761,078 |
| Constrained High 常规速率控制 | 240 / 240 | 12.614 | 1,757,226 |

低延迟两轮均缺三张，驱动还没有回报硬件状态，不能把成功帧的速度外推为连续显示收益。High 档仍需协议协商和旧接收端实测。参见[此前的编码研究](handy-82.md)。

## 跨端回环

Mac 上隔离运行 Handy Mac 接收端和 [Windows RC 33 的控制端代码](https://github.com/CroissanTTs/handy/tree/900816fdde0c12744f075f17589cda57f5fb0265)。Windows 接收使用单编解码工作线程。合成画面、临时身份与两条本地 TLS 流，不采集真实设备。时间截止点为接收端取帧，尚未测 Windows 实体屏幕或 iPad 上屏。24 阶段动作每阶段约 16.67 毫秒。弱网模拟往返 180 毫秒、下行 1800 kbps，协商档仍为 4096 kbps。

| 场景 | 可见变化阶段 | 首反馈 ms | 最长间隔 ms | 最后阶段到达 ms |
| --- | ---: | ---: | ---: | ---: |
| 常规，切换桌面 | 24 / 24 | 34.54 | 17.91 | 406.44 |
| 常规，整页滚动 | 24 / 24 | 21.58 | 16.90 | 393.87 |
| 常规，正文滚动 | 24 / 24 | 17.13 | 17.02 | 390.70 |
| 弱网，切换桌面 | 11 / 24 | 296.00 | 80.53 | 680.64 |
| 弱网，整页滚动 | 11 / 24 | 216.83 | 50.42 | 593.47 |
| 弱网，正文滚动 | 11 / 24 | 215.55 | 48.05 | 591.10 |

三种弱网动作均取到最后阶段。此表记录一轮，不作为 RC 32 与 RC 33 的性能排名。另做 18 项首次动作检查，包含冷启动、计时器唤醒和新画面唤醒。第一次加载接收端编解码库仍会影响反馈。

**连续视频仍未通过全部验收。** 16 秒、1080p、60 Hz 独立图源、初相位 8 毫秒、模拟往返 4 毫秒和下行 10 Mbps。收到 960 张不同画面，71 次输入标记全部可见。平均 60.00 次/秒，帧间隔 P95 为 23.30 毫秒。TLS 下行均值 438.89 KB/s，一秒滑动峰值 450.50 KB/s。输入到取帧中位数 32.69 毫秒，P95 为 42.64 毫秒。图源等待 P95 16.08 毫秒、编码 11.39 毫秒、链路 11.13 毫秒，分别取分位数，不能直接相加。未计网络头、隧道、硬件显示和真机耗电。低于 700 KB/s、低于 30 毫秒、实际 60 Hz 要在同一实机测试中验收。

**Android RC 37。** [W-073](apple-windows-controls.md#移动端-a-068) 的 20 个传输类与 RC 36 相比只有两处变动。自动档和视频优先各连续解码 8 张，含 7 张预测帧，核对 1661 列可见区域与 1662 列编码边界。静止超过 20 秒后暂停、恢复、输入和确认通过。仅查看和控制路径各确认 9 帧、7 个保护画面和 2 次桌面返回。没有在真实锁屏上执行输入。共用移动 V2 表和图样索引保持原样。

[串行复验命令](../../scripts/mobile-lab/README.md#apple-94-与-windows-rc-33) · [实机记录](../apple-first-release.md#apple-94-实机检查) · [画面能耗与上轮对照](handy-frame-efficiency.md#apple-94-在压缩前后分别处理拥塞)
