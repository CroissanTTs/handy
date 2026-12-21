# Apple 82 控制端视频诊断

[统一交互稿](handy-design-v2.html#v80-live) · [V2 行为表](handy-design-v2.md) · [如何读数](../apple-prototype.md#查看延迟与流量) · [Mac 81 发送端对照](handy-81.md)

## 从当前连接开始

这次改的是接收端测量。无需更换配对、开启额外权限或升级被控端。Apple 82 控制 Mac 或 Windows 时，移动端点左上角的信号，再点「详细诊断」。Mac 打开本次连接的统计。信号简表保持不变。

1. 在测试电脑播放全屏视频，确认收到 H.264。先观察界面接收率，移动设备还可对照图层更新。两者都不能替代实屏测量。
2. 读同一轮 H.264 的帧数、解码和转色均值。转色包含像素缓冲区访问和图像输出。最近一帧处理包括这两段，也包括样本准备等开销。两种统计不能相加。
3. 若两个画面在一次刷新前相继到达，移动端可能把其中一张留给下一次刷新。等到刷新后交给图层的数量与最长等待单列。中途被更新画面替换的数量单列。最多保留一个候选画面，不增加播放缓冲。
4. 切换设备、退到后台或改变画面尺寸。前一段的图层计数和解码样本应清空。后台恢复时仍可按原条件显示此前允许保留的末帧。恢复后只显示新的有效读数。没有视频样本、没有等待或发生回退时，相应的行会消失。

## 选取两端版本

| 方向 | 当前验收入口 | 对照 |
| --- | --- | --- |
| iPad 控制 Mac | [82 与 82](handy-device-check.html#apple82-pad-rc24a16) | [只升控制端，保持 Mac 79](handy-device-check.html#apple82mac79-pad-rc24a16) · [保持 Mac 81](handy-device-check.html#apple82mac81-pad-rc24a16) |
| iPhone 控制 Mac | [82 与 82](handy-device-check.html#apple82-phone-rc24a16) | [移动 80 控制 Mac 82](handy-device-check.html#apple80mac82-phone-rc24a16) |
| Apple 控制 Windows RC 24 | [iPhone](handy-device-check.html#apple82-phonepc-rc24a16) · [iPad](handy-device-check.html#apple82-padpc-rc24a16) · [Mac](handy-device-check.html#apple82-macpc-rc24a16) | [iPad 80](handy-device-check.html#apple80-padpc-rc24a16) |
| Windows、Android 控制 Mac | [Windows RC 24](handy-device-check.html#apple82-pcmac-rc24a16) · [Android RC 16](handy-device-check.html#apple82-androidmac-rc24a16) | [Android 控制 Windows](handy-device-check.html#apple82-androidpc-rc24a16) |

进入「全屏视频实测」，先选择画面策略，再按需展开「详细诊断采样」。各版本、连接方向和策略独立保存。控制端无此能力时隐藏。只记同一时段的数字，不提交地址、名称、画面、按键或日志。

## 如何判断

- 记录同一段视频的总下载、连续一秒峰值、操作到画面反馈的 P95 和实显。按十进制计算，目标为下载低于 700 KB/s、回显低于 30 毫秒、屏幕每秒显示 60 张不同画面。任何一项缺失都不能确认达标。
- 解码、转色、图层等待分别是本机阶段数据。解码和图层各有本地采样窗口。静态图块、仅光标、损坏画面和已暂停的时段不能用来计算视频处理均值。
- 若图层更新明显少于界面收到的新画面，同时有多次等刷新替换，先确认是否发生了成批到帧。若画面在到达界面前就已稀疏，先比对发送和解码。仅凭某一项均值不能归因。

## 本机验证

- 版本 82 的程序代码为 `625bde4`。标准版和离线语音版各含 Mac、移动正式标识和移动预览标识三个签名开发包。六个包均已核对签名、标识和最低系统。Mac 标准版要求 macOS 13.0，语音版要求 13.4，移动端两版均支持 iOS 与 iPadOS 15.0 起。已在隔离目录验证 Mac 79 升级至 82，运行中的应用保持原样。离线语音通过 4 项合成音频检查。
- Swift 接收端相关组执行 70 项，55 项通过，15 个对端入口跳过，零失败。Windows RC 24 实际传输代码在隔离 TLS 回环中另过 75 项，含正常及损坏视频、尺寸变化和回退后的读数。各组有重叠。
- AppKit 的控制和统计测试通过。UIKit 在 Mac Catalyst 上按移动端布局测试，覆盖 18 组连接尺寸、5 档字号、5 次键盘与画面调节。额外核对 320 × 568、568 × 320、820 × 650 的诊断收起和展开。使用合成输入与测试画面。
- 离线验收页对照 RC 24 与 Android RC 16 共 144 组组合，RC 23 与 RC 14 另 144 组。已核对历史链接、策略、跨版本记录、窄屏和缺少实显数据时的提示。此处的组合数仅指记录页覆盖范围。
