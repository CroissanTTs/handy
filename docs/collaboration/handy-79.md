# Mac 79 远程窗口与空间切换

本次改动在 Mac 接收端。沿用现有 PC 协议，Windows 0.15 RC 23 和 Android 0.15 RC 14 为联调基准，Windows RC 22、RC 21 和 Android RC 13 为兼容对照。iPhone 和 iPad 沿用 78。移动端连接 Mac 也使用相同的窗口规则。

打开下载到同一目录的离线记录页，按实际版本选择入口。检查结果只保存在本机。历史链接仍按原来的设备组合读取。

| 控制方向 | 实测记录 |
| --- | --- |
| Windows → Mac | [RC 23 与 Mac 79](handy-device-check.html#apple78mac79-pcmac-rc23a14) · [RC 22 与 Mac 79](handy-device-check.html#apple78mac79-pcmac-rc22a13) · [RC 23 与 Mac 78](handy-device-check.html#apple78-pcmac-rc23a14) |
| Android → Mac | [RC 14 与 Mac 79](handy-device-check.html#apple78mac79-androidmac-rc23a14) · [RC 14 与 Mac 78](handy-device-check.html#apple78-androidmac-rc23a14) |
| iPad 或 iPhone → Mac | [iPad 78](handy-device-check.html#apple78mac79-pad-rc23a14) · [iPhone 78](handy-device-check.html#apple78mac79-phone-rc23a14) · [iPad 75](handy-device-check.html#apple75mac79-pad-rc23a14) |
| 控制 Windows RC 23 | [Mac 79](handy-device-check.html#apple78mac79-macpc-rc23a14) · [iPad 78](handy-device-check.html#apple78mac79-padpc-rc23a14) · [iPhone 78](handy-device-check.html#apple78mac79-phonepc-rc23a14) · [Android RC 14](handy-device-check.html#apple78mac79-androidpc-rc23a14) |

## A-056　Windows 控制 Mac

78 的屏幕过滤器排除了整个 Handy 进程。此时 Mac 可以打开 Handy，控制端仍只看到窗口后面的桌面。当这个窗口获得键盘焦点时，接收端还会丢弃按键，鼠标点击也可能落到控制端看不见的窗口上。下列核对应分开记录画面、焦点和动作。

| 场景 | 操作与预期 |
| --- | --- |
| 打开和收起 | 用已配对且具有屏幕和键鼠权限的主设备连接。在 Mac 程序坞点 Handy，确认窗口与本机一致。收起后从菜单栏选择「显示 Handy」，再从程序坞恢复一次。接收和连接应保持。 |
| 操作普通界面 | 在远端切换页面、滚动设置、点击文本框并用测试字符编辑后取消。点击应命中画面里的控件。 |
| 切换空间 | 先确认 Mac 上已存在相邻桌面或全屏空间。在 Finder 和 Handy 分别获得焦点时，各试一次 Windows 菜单「键盘 → Mac 快捷键 → 左侧桌面 / 右侧桌面」。应往返一次，松开后无残留修饰键。 |
| 实体键对照 | 确认「将按键发送到远端」。分别试左右 Ctrl + ← / →。启用左 Ctrl 映射为 ⌘ 时，左侧走 ⌘ 语义，右侧未改映射时仍可切空间。自定义映射按用户选择生效。 |
| 隐私边界 | 由机主在场核对，查看、临时、仅键鼠、第二台设备已获准或多份 Handy 同时运行的会话不开放主窗口。安全码、扫码邀请、设备信任变化和接收审批只在 Mac 本机处理。取消后普通桌面应恢复，过期的画面不能获得新的输入权限。 |
| 后台和恢复 | 控制端退到后台然后回到前台，重新打开 Handy。锁屏与显示器休眠仍用 [77 的验收边界](handy-77-plan.md)。更改锁屏访问级别需先结束控制。 |

请回报双方构建号、单通道或分通道、菜单与左右 Ctrl 各自结果、焦点所在应用、能否打开及点击、是否需要重连。若菜单可用而实体键失败，优先检查 Windows 键盘转发和映射。若两条路径都失败，记录本地同一快捷键能否切换、相邻空间是否存在、窗口是否可见。无需提供真实设备名、地址、安全码、画面、按键内容或原始会话日志。

## W-052 与 W-053　新版端点和验收记录

已审阅 Windows 分支 2200fd1 的两份补丁。脚本固定使用 ef5f752 的协议实现。Windows RC 23、22、21 各 10 项输入检查通过，包含单通道和分离输入、控制权、双击、快捷键和单键映射。移动端画面检查对照如下。

| 组合 | 本机合成检查 |
| --- | --- |
| Android RC 13 和 RC 14 | 同一个测试配对依次经历仅唤醒、桌面、准备、重试、只读登录样本和第二次桌面。合计 6 次变化。受限期间的操作未传入恢复后的桌面。 |
| Android RC 14 新增 | 同一次测试配对再按仅查看和完整控制各建一条桌面连接。用应用本身生成的七种保护图和两次合成桌面返回。每组确认 9 帧、8 次换源，角色不互换，控制输入计数无新增。 |
| 离线验收页 | 32 组新路由和 88 + 160 组历史组合通过。保留 Apple 78 早期无后缀链接的原始对端。Android RC 14 以画面模式和双指模式分开记录，不复用 RC 13 成绩。Mac 77 不显示 78 的连击项目。 |

在本机开发环境依次运行 `scripts/check-android-mac-lock.py --provider "$HANDY_BCPROV" --rc14 --covers` 和 `scripts/check-handy-ui-preview.cjs --login`。Android 端使用 JDK 21 与校验后的本地依赖，分两段检查。第一段走原有主机状态变化，第二段直接驱动隔离接收端的换源逻辑以验证全部固定图。JVM 结果不能证明设备解锁、真实屏幕采集或手机显示性能。A-052 第 2 版的跨端滚动和 A-054 的真实登录画面仍需同场验收。

## Apple 侧验证范围

- `scripts/check-mac-entry.sh --tray` 检查隐藏窗口、菜单恢复、可见范围、授权变化期间作废的采集请求及 Quartz 方向键标志。只构造事件，不向系统发送。
- `scripts/check-apple-windows.py --rc15 --rc15-23 --input-only` 使用实际 Windows 发送逻辑和 Swift 接收端，经本机临时身份的 TLS 会话核对桌面授权、104 个按键位置、菜单操作、实体修饰键及方向键顺序。RC 22 和 RC 21 用相应版本参数。
- `scripts/check-mac-entry.sh --receiver` 和 `--console` 覆盖接收状态、权限与桌面恢复。应用自己的签名、固定安装和重新打开另行核对。
- 上述检查不操作真实空间，不取用户桌面画面。真实远程显示与空间切换以两端实测为准。Finder 双击和滚动继续按 [78 验收表](handy-78.md) 记录。
