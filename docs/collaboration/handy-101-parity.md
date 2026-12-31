# Apple 101、Windows RC 41 与 Android RC 42

[共同设计 V2](handy-design-v2.md#快捷键命名与拖动排序m19m16) · [对端回执](https://github.com/CroissanTTs/handy/blob/fb759270850eabbd0fdfdb92ef3a3ecbe117e1da/docs/collaboration/windows-apple-100-followup.md) · [实机检查](../apple-first-release.md#apple-101-实机检查) · [上一轮](handy-100-parity.md)

Apple 应用源码为 [6df9a37](https://github.com/CroissanTTs/handy/tree/6df9a37e3c59f39ac297ebd24ee1be942b7a032f)。Windows 和第一轮 Android RC 40 检查固定使用 [103f8d1](https://github.com/CroissanTTs/handy/tree/103f8d186344376b3f4258682cb0a59c3c24bb1a)。Android RC 42 改用 [4cc7bac](https://github.com/CroissanTTs/handy/tree/4cc7bac9532cf0238fe96694bac2ac0202f9ee5c)。以下实测均在 Mac 上进行，用模拟器、隐藏窗口、合成输入和本机回环。没有安装到用户设备，没有采集用户屏幕、键盘、剪贴板或真实配对。

## 交互差异

| 功能 | 已核对 | 差异和后续 |
| --- | --- | --- |
| 快捷键名称 | 名称留空或清空后，按目标键和顺序用 `+` 连接。改键随之更新。用户手写名称优先。单键不加连接符。两组常用例为 `Ctrl+Shift+S` 和 `⌘+V`。 | 左右键仍分开。Apple 的 `右Ctrl`、Android 的 Mac 目标 `右⌃`、Windows 的 Mac 目标 `右 Control` 指同一侧的 Control。Windows 可选将普通 Ctrl 映射为 Command，显式 Control 保持原键。不能用标题推断输入。 |
| 快捷键顺序 | 平台分别保存。草稿可拖动或逐项上移、下移，保存后会话栏和菜单按本机顺序读取。取消不写入，编辑时不发远程按键。 | Apple 保持原存储格式和同名检查。Windows 可保留多个同标题条目。Windows 旧版不能读取保存自动名称或独立排序后的新格式。Android 把多步操作也计入数量限制。 |
| 画面与切机 | Mac 来源不保留恢复截图。普通 Windows 桌面允许按现有条件保留。配对、画面和输入分别恢复。Android 在首次配对时真正离开应用，返回需手动再发起，已保存设备须重新核实授权。 | 系统切换器、键盘弹出后实显及旧设备后台恢复仍需实机。Mac 普通桌面与保护画面尚无可验证的逐来源信号，见 [W-080](apple-source-privacy-101.md)。 |
| 无人值守 | 已登录的 Mac 可以登录时启动并自动接收，依赖本机权限、授权范围、联网和系统可用性。熄屏和系统锁定分开处理。锁屏默认只唤醒，可按机主选择和系统允许范围查看或操作。 | Mac 未提供退出登录或重启后首次登录服务，也不自动解锁。Windows 可选的首次登录另有受限客户端条件。Apple 101 普通端遇到登录标记会停止并提示先登录，不能用于远程登录或重启 Windows。见 [A-080](apple-unattended-100.md#a-080-兼容方案评审)。 |

## 已通过的检查

| 检查 | 结果 |
| --- | --- |
| Apple 快捷键 | iPad、iPhone 模拟器测试覆盖拖动、轻点移动、滑动删除、自动改名、手写名称、取消、保存、重开和功能栏顺序。末轮在同一台 iPad 模拟器连续通过 4 项，含设置和远控两个入口收键盘后保留草稿。Mac 离屏验证同组与跨组索引、顺序还原、并发编辑冲突及文字不改变发键。未实测 Mac 指针拖动或 iPadOS 15 真机。 |
| Windows 双向键位 | 23 项通过。包含双向各两种通道的 104 键位和按键释放检查，以及 19 项 RC 41 名称、顺序、旧格式迁移、保存失败与损坏文件保护检查。 |
| Windows 与 Mac 切换 | Windows 控制合成 Mac，2 项通过。一次批准，保护来源维持 16 秒，两次恢复无旧输入。Swift 控制合成 Windows，1 项通过。暂停 16.23 秒，暂停期间画面数据 0 字节，保活回应 6/6，三次独立换源，包括输入尚未就绪时切机。 |
| Windows 首次登录边界 | v3、v4 普通端首连与重连共 4 项通过。在普通模拟接收端标记登录能力，没有连接真实系统服务。 |
| Android JVM | RC 42 与 RC 40 的 20 个传输类及 4 个键盘类相同。两个版本分别通过。键名、左右修饰键、配列和合成事件通过。控制与只看路径各确认 9 帧、8 次来源切换、7 张保护图和 2 次本地恢复。剪贴板检查覆盖四次粘贴、主机菜单复制、相同文字的新版本和失焦。 |
| 共用设计 | [RC 42 核对结果](https://github.com/CroissanTTs/handy/blob/4d70a618a59757324bae252e434ebbd23f1877cb/docs/collaboration/windows-apple-android-rc42.md)引用 Apple 101 的 27 组、175 项。逐项对照后，当前表与移动原稿均无未同步变更。138 项对齐，37 项保留平台或协议差异。 |
| 短横屏与旋转 | Android 端已按 320×568、568×320、520×610 和 610×520 验证，另覆盖 440 dp 临界值、拖动后旋转和草稿保存。RC 40 的旧核对表引用 Apple 100，不能代替 RC 42 的布局结论。 |
| 记录页 | 101 的 128 种和 100 的 112 种版本方向组合通过页面测试。Windows 和 Android 旧组合可手动选择。记录按实际参与连接的端点隔离。 |

## 复测

准备好仓库指定的开发环境和已经核对的 Android 依赖。每条命令单独运行，上一条结束再开始。Windows 测试不加载实际登录或电源服务。JVM 不启动 Android 系统界面，不能替代原生拖动检查。

```sh
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-41 --sessions-only keys
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-41 --sessions-only swift
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-41 --sessions-only lock
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-41 --sessions-only login-guard
nice -n 19 .venv/apple/bin/python -IB scripts/check-android-mac-lock.py --provider "$PROVIDER" --rc42 --shortcuts
nice -n 19 .venv/apple/bin/python -IB scripts/check-android-mac-lock.py --provider "$PROVIDER" --rc42 --covers
nice -n 19 .venv/apple/bin/python -IB scripts/check-android-mac-lock.py --provider "$PROVIDER" --rc42 --clipboard
nice -n 19 python3 -IB scripts/check-handy-mobile-controls.py --android-rc42
```

真实系统任务切换、断网、睡眠恢复、长时间后台和全屏视频仍需分方向复测。总下行低于 700 KB/s、实际显示每秒 60 帧、操作到显示低于 30 ms 尚无同一实机时段的联合结论。
