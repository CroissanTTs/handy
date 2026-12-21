# Apple 80 联调记录

iOS 和 iPadOS 最低为 15.0。Mac 标准控制端最低为 macOS 13.0，离线语音版为 13.4，接收端为 14。所有交互以[同一份 V2](handy-design-v2.html#v80)和[行为表](handy-design-v2.md)为准。[安装包使用说明](../apple-prototype.md#apple-80-的状态接管和交互)和下面的验收表分别供开发与实测使用。

若 Mac 已升级到 81，请转到[Mac 81 滚动与桌面切换](handy-81.md)选择对应的验收入口。iPhone 和 iPad 仍使用移动端 80，下表保留 Mac 80 的对照记录。

## 分开核对每一对设备

以下是可用的本地记录入口，未预填任何实机结果。本轮使用 Windows 0.15 RC 24 和 Android 0.15 RC 16。可从版本选择器回看 RC 23 与 RC 14，已有链接与记录保留。仅切换无关平台时沿用同一对端记录。

| 连接方向 | 本次验证目的 |
| --- | --- |
| [iPad 80 → Mac 80](handy-device-check.html#apple80-pad-rc24a16) · [iPhone 80 → Mac 80](handy-device-check.html#apple80-phone-rc24a16) | 前台只读查询、显示名称、二次接入、原端收到原因后停止重试 |
| [iPad 80 → Mac 79](handy-device-check.html#apple80mac79-pad-rc24a16) | 旧主机不支持查询，保留「状态未知」与连接能力。遇到可核实的占用再显示提示 |
| [iPad 75 → Mac 80](handy-device-check.html#apple75mac80-pad-rc24a16) · [移动 78 → Mac 80](handy-device-check.html#apple78mac80-pad-rc24a16) | 旧客户端继续接收单字段结束消息。不要推断旧端已经有新动效和原因弹窗 |
| [iPad 80](handy-device-check.html#apple80-padpc-rc24a16) · [iPhone 80](handy-device-check.html#apple80-phonepc-rc24a16) · [Mac 80](handy-device-check.html#apple80-macpc-rc24a16) → Windows | 前后台切换、恢复失败、停止接收和接管。另选 RC 23 核对旧主机降级。移动端再检查配色和按键特效 |
| [Windows → Mac 80](handy-device-check.html#apple80-pcmac-rc24a16) · [Android → Mac 80](handy-device-check.html#apple80-androidmac-rc24a16) | 缓慢滚动、反向、窗口拖动、补清。Windows 加测左右空间。保留 [Mac 79 对照](handy-79.md) |
| [Android → Windows](handy-device-check.html#apple80-androidpc-rc24a16) | 参照同样测试片与网络条件，把两个方向的输入反馈和实际画面分别记录 |

只对机主允许的测试会话进行接管。列表查询不得发起配对、获取桌面、续期或改变前台状态。接管按钮只在校验有效权限后出现。桌面结束原因必须按 [W-054](apple-windows-controls.md#w-054接管断开原因的兼容协商) 逐会话协商。交接记录只用汇总信息。

## 切换空间时的首张大图

[同一编码测试](../../ipad/Tests/OfficeDisplayCoreTests/MacVideoEncoderTests.swift)中的 `testHorizontalDesktopSwitchStartsWithOneDecodableGroup` 使用两份合成文档。先完成静止画面的清晰修复，再模拟 6 次 1080p 横移。两组都在 4096 kbps、60 帧档和相同的确认时序下运行。只改变第一次编码是否收到有效的运动提示。

| 本机对照 | 第一包字节 | 六包总字节 | 按发送预算和帧周期计算的总时间 |
| --- | ---: | ---: | ---: |
| 无运动提示，JPEG 后转 H.264 | 390,736 | 427,525 | 856 ms |
| 有运动提示，直接进入 H.264 | 12,866 | 45,962 | 109 ms |

两条路径的每包均可解码。该样本的总字节减少约 89%。109 ms 覆盖多次变化的调度预算，不能用作单次端到端反馈，也不能据此换算实际帧率。触发条件和降级策略见 [A-059](apple-windows-controls.md#a-059滚动与桌面切换)。

实机对照需保持同等内容、像素、码率、显示档和网络。记录首个变化、连续滚动最长停帧、松手后的文字恢复、空间切换和全屏视频。全屏视频在同一时间窗核对**总下载低于 700 KB/s、输入到画面低于 30 ms、实际显示达到 60 Hz**。往返时间、编码速度、网络峰值和绘制回调分别记录。

## 构建与本机检查

- 源码 `566aa2a`。标准版和离线语音版各导出 Mac、移动标准标识、移动预览标识三个开发包。每个包通过签名和版本核对。移动包检查设备族、最低版本和现有描述文件，语音另过 4 项本地测试。所有包都保持原安装标识。
- 79 → 80 在隔离目录用两个已签名的标准包核对升级前检查、交换和安装后复核。安装、移动包与缓存脚本共 62 项通过。升级不能保证已有连接持续在线，固定位置的实际替换只在机主确认后进行。
- UIKit 隐藏窗口覆盖 21 种工具栏尺寸和 11 种键盘宽度，检查横竖屏、较大字体、触控命中、会话切换、配色和动效减弱。Mac 隔离窗口通过入口、接收和授权界面回归。验收页检查 64 组 RC 23 / Android RC 14 的构建、方向与记录隔离。页面通过只说明记录流程可用。
- 运动、编码及调度 118 项通过。补充的 Swift 组运行 403 项，其中 370 项通过、33 个需要对端的入口跳过，零失败。另用不同测试端执行下面的回环，计数存在交集，不能直接累加。
- Windows RC 23 的本机合成回环 72 项通过。最终收尾流程再测 4 项，含双通道两种结束顺序。其中 RC 23 的能力协商由模拟端发出。Apple 原生控制与显示回环 5 项、当前接收端和旧记录重放 2 项通过。
- Android RC 14 使用锁定版本的传输代码在本机 JVM 运行。查看和控制各确认 9 帧，包括 7 次保护画面和 2 次恢复。另有一次 21 秒静止后恢复检查通过。内容均为测试图，全程没有解锁真实桌面，未操作真实会话。

### W-055 合成复验

对照 Apple 80 和 Windows RC 24、Android RC 16 的 `f1f61ee`。Mac 复验通过 4 项双路接管与 3 项滚动和切换，RC 16 的三种保护遮罩、两次返回和两种权限回放均通过。RC 15 与 RC 16 的 20 个传输类一致。参见[跨端结果](apple-windows-controls.md)和 [Windows 侧分段计时](https://github.com/CroissanTTs/handy/blob/9bfe9ff/docs/collaboration/windows-apple-rc24.md)。实机结果留空。

### W-056 记录与兼容性

选择 Apple 80 及更新构建时，默认对照 Windows RC 24 和 Android RC 16。打开已有的旧链接仍按原来的版本读取，跨版本记录按实际参与的两端分开保存。Mac 81 候选与移动 80 组合新增固定侧栏滚动检查。用 `node scripts/check-handy-ui-preview.cjs --rc24` 核对 88 组新版对照，再不带参数检查完整历史。两次本机离线检查均通过。RC 23 与 Android RC 14 另有 88 组，日常手机和桌面布局的旧记录仍能读回。检查表不自动填写实机结果。

## 尚待验证的部分

1. Windows RC 24 与 Android RC 15 开始支持只读状态、可信名称与断开原因协商。用 RC 16 复验移动动效。使用旧客户端测试原连接保持可用，另用新客户端验证「断开并连接」。两种会话交替建立，确保能力不沿用。
2. 用同一份文档对照实体滚轮和触控板。若输入事件已到而画面停住，需要核对捕获、发送、解码、绘制和显示确认时间。若单格距离跳变，先核对输入单位，避免双方重复加速。
3. 动态传输尺寸、过载后的画质恢复、接收端颜色转换和渲染开销仍需单独测量。登录窗口、熄屏与唤醒也须实测。相关参考见[产品与实现对照](handy-reference-study.md)与 [OpenDisplay 调研](opendisplay-distribution.md)。
