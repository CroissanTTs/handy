# 移动端桌面控件 · Android 对照与 Handy 77 实施规格

**当前实现入口**　[Handy V2 移动端逐控件表](handy-design-v2-controls.md)列出 80–82 的页面、交互与原稿。此处保留 77 的矢量资源和历史测试基线，旧补丁只适用于标明的版本。

[双端交互稿](handy-77.html) · [图标和状态](handy-77.html#kit) · [JSON 参数与测试向量](handy-77/session-ui.json) · [矢量母版](handy-77/controls.svg) · [Android 源码参考包](handy-77/android/README.md) · [联合开发计划](handy-77-plan.md) · [Apple 76 实现图](handy-design-v2.html#padbar)

**Android 实施入口**　[八个文件的参考补丁](handy-77/android/rc13-session.patch) 与 [原生图标组件](handy-77/android/SessionArt77.java) 针对已经展开的 RC13 源码树。用 `python -B scripts/export-handy-77-android.py --bundle` 从这份规格导出图形和交接包。手机演示中的「键盘 V → 操作 → 返回」是 Android 保留原有功能的候选方案。iPad 一侧保留 76 的对照入口。

**A-055 优先改三件事。** 用同一样本显示同一组格数和颜色。用绘制的操作图标代替装饰字符，只让用户选中的快捷键进入功能栏。收起输入法后，折叠与展开保持同一桌面矩形。首选在 Android 手机、平板共用的控件里做一次。保留已有的批量输入、粘贴和无障碍路径。

## 事实基线与范围

| 项 | 固定版本 | 证据范围 |
|---|---|---|
| Android | `codex/windows` · RC13 (52) · 7d6cdae2ef3c12c44957196794f677bf345ecdb0 · 2026-12-20 21:31:12 +08:00 | 仓库根目录 [patches/android.patch](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch)，SHA-256 `b7cdc9400bdd5c961cfc257dac624d9fe5c1dad29ba7e15c7dc312c664d78f8d`。下文的行号是这份补丁的绝对行号。新增 Java 文件在 `app/src/main/java/com/limelight/control/` |
| Apple | `codex/apple` · 76 · 2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d · 2026-12-21 00:16:22 +08:00 | `AppleApp/Handy/` 与 `ipad/Sources/OfficeDisplayCore/`。对照 [交互 V2](handy-design-v2.md) 的实际布局和行为 |
| 本次 77 | 在 V2 上修订移动桌面的信号、切机、输入与折叠 | 预览按相同的示例数据重绘。切换 RC13 只改变手机的信号组和功能栏。背景为放大裁切的插画，输入法只示意开合。不能用预览认定 APK 已实现、锁屏可操作或性能达标 |

范围为控制端进入桌面后的叠层，覆盖 Android 手机与平板、iPhone、iPad，以及 Windows 和 Mac 两类被控端。游戏手柄、旧式单独面板、主机授权、文件、配对和音视频协议沿用原有规则。锁屏问题单列在 [A-054](handy-77-plan.md)。

## Android RC13 源码证据图

| 链路 | 当前行为与来源 |
|---|---|
| 路由与进入 | `OfficeActivity.tabletPointer` 为桌面返回浏览、触控或鼠标。`OfficeToolbar.arrange` 进入桌面、非手柄、模式非空时使用 `TabletSessionTools`。手机也走这一路。`smallestScreenWidthDp ≥ 600` 另用于旧入口等判断。[android.patch:16217–16234](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L16217-L16234)、[android.patch:22187–22194](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L22187-L22194)、[android.patch:22270–22297](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L22270-L22297)、[android.patch:15833–15836](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L15833-L15836)、[android.patch:11925–11948](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L11925-L11948) |
| 首屏结构与层级 | 桌面图像与指针坐标共用视口，底部或侧面键盘预留只改本地预览。可拖动状态组、侧栏和单独的断开入口叠在桌面上。输入坞贴底靠末端，elevation 5 dp。点开状态等操作后，遮罩消费空白点击，浮层 elevation 12 dp。[android.patch:16120–16138](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L16120-L16138)、[android.patch:29333–29378](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29333-L29378)、[android.patch:11925–11948](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L11925-L11948)、[android.patch:29476–29524](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29476-L29524) |
| 采样与绘制 | `DesktopTiming` 读主桌面 socket 的平滑往返。Android API 29 以下、缺库或读取失败显示未知。沿用速率更新回调，采样间隔下限 950 ms，3 秒到期重绘。四柱中点亮部分全部取 `ui.accent`，暗柱取 `ui.muted`、alpha 110。`render(false)` 与 `close` 清定时回调。[android.patch:6377–6420](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L6377-L6420)、[android.patch:29551–29610](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29551-L29610) |
| 快捷键与执行 | `ControlPanel.setMacPeer` 切换后重建目标列表。`rebuildCustom` 将收藏送到 `InputDock`。点击后按窗口焦点、就绪、暂停等现有条件执行。`InputDock` 同时塞入复制、两种粘贴、完整按键、Esc、方向键、F 键等默认项。[android.patch:4625–4640](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L4625-L4640)、[android.patch:5389–5408](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L5389-L5408)、[android.patch:12185–12247](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L12185-L12247) |
| 按钮与状态 | 设置、键盘图形、语音已经使用图形资源，V 为角标。系统键盘开合仍用上下字符，方向快捷键也使用字符。右侧另有折叠按钮。`park`、`toggleComputer`、`fold` 控制输入法和本地键盘，`render` 决定可见性与尺寸。[android.patch:11983–12043](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L11983-L12043)、[android.patch:12251–12312](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L12251-L12312)、[android.patch:12368–12456](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L12368-L12456) |
| 连接切换 | `OfficeSessions.entries()` 只返回存活的后台项，并清除失效项。`take` 会把该项移出集合。计数须合并当前已进入的前台桌面，不能直接把 `count()` 当全部连接数。[android.patch:21624–21645](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L21624-L21645)、[android.patch:21667–21687](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L21667-L21687) |
| 主题与共享资源 | `HandyUi` 的旧图形来自位图资源，用于显示图形的按钮也需要换矢量资源。[android.patch:33199–33261](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L33199-L33261)。`HandyUi` 读取 theme，默认深色，还有浅色、跟随系统。色值见 [tokens.json:10–22](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/docs/handy-design/tokens.json#L10-L22) 和 [android.patch:32998–33054](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L32998-L33054)。品牌色可以表达按下状态，不能同时表示网络等级 |

### RC13 布局与手势

- **状态区。** 左侧速率和信号占剩余宽度，图标 18 × 18，间隔 7。右侧 48 × 46 是分栏图标，中间一道 1 × 18 分隔。去掉宿主内边距后，宽为 `max(98, min(172, w − reserve))`，reserve 通常 136，外接键盘显示且工具展开为 144。宽不足 142 隐藏速率。玻璃背景、描边、圆角 14。柱宽按总宽四分之一的 72% 绘制，柱顶为高度的 `0.60 − 0.18 × i`，底为 0.94。[android.patch:29342–29357](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29342-L29357)、[android.patch:29428–29446](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29428-L29446)、[android.patch:29551–29563](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29551-L29563)、[android.patch:29620–29631](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29620-L29631)
- **拖动。** 取原始屏幕坐标，超过系统触摸阈值才取消子按钮。第二指、取消事件中止，放手立即就位。左侧留 8，上下各留 8，扣除键盘占位和右侧保留区。左侧距离严格最小时选左，否则上、下距离相同时选上。展开侧栏独立居中，超短横屏可改双列。[android.patch:29632–29697](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29632-L29697)、[android.patch:29449–29467](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29449-L29467)
- **功能栏。** 输入区以横向可滚动快捷键和固定工具并排。可见时按实际高度或侧栏宽度预留，收起快捷栏直接清零，展开按钮 48 × 44，距末端 74。因视口边距变化，存在画面位移风险。[android.patch:12023–12042](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L12023-L12042)、[android.patch:12058–12063](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L12058-L12063)、[android.patch:12434–12455](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L12434-L12455)、[android.patch:16124–16138](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L16124-L16138)
- **特殊横屏。** 保留 Android 在极短可见高度下把输入区域迁到侧面、压缩提示和限制 V 键盘高度的策略。检查的是扣掉系统内边距、输入法后剩余的可用尺寸，避免照抄平板的整屏宽度。[android.patch:12391–12438](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L12391-L12438)

## 77 共同目标

### 内容状态与数据契约

状态区只表达**当前桌面主传输的 TCP 往返时间**。它不能替代输入到画面反馈时延、帧率或带宽。点击后可显示这三类独立指标，注明单位与来源。没有数据时不显示虚构数值。依据 [PCTransportTiming.swift:14–38](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCTransportTiming.swift#L14-L38)、[PCTransportTiming.swift:76–85](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCTransportTiming.swift#L76-L85)、[TabletSession.swift:29–56](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/TabletSession.swift#L29-L56)。

| 原始主链路样本 t | 格数 | 有效柱 | 其余柱 |
|---|---|---|---|
| 0 < t < 30 ms | 4 | 薄荷绿 `#78E8BD` | 无 |
| 30 ≤ t < 60 ms | 3 | 薄荷绿 `#78E8BD` | 白 24% |
| 60 ≤ t < 120 ms | 2 | 琥珀 `#FFB45F` | 白 24% |
| t ≥ 120 ms，且有效 | 1 | 珊瑚红 `#FF8C82` | 白 24% |
| 无样本、过期、未来、已暂停、未就绪、来源失效 | 0 | 无 | 全白 49% |

- 单调时钟计算样本年龄，`0 ≤ ageMs < 3000` 才有效。按原始值分格，再按平台习惯格式化。不能先四舍五入。输入副通道报告、旧会话回调、后台桌面报告都不能给当前指示灯续期。恢复时等新样本，不增加保活或探测。
- [共享测试数据](handy-77/session-ui.json) 中 `rttMicros` 使用微秒，`ageMs` 使用毫秒。上限 120,000,000 微秒沿用 Android 原始输入校验。Apple 76 的纯计算器只检查有限正数。77 已将主通道极值上限对齐，120 秒有效，超过后清空主样本。120 毫秒仍是一格。
- 样本失效只表示当前无法评价。仍可打开连接状态或切机。主机发来的保护画面不会修改网络等级。示例数据固定显示，交互稿的「无样本」相当于失效后状态。

### 布局与组件

以下为正常可用视口的逻辑尺寸，Apple 使用 pt，Android 使用 dp。字体使用平台动态字号。依据 [PCMobileLayout.swift:15–48](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCMobileLayout.swift#L15-L48)、[PCMobileLayout.swift:118–146](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCMobileLayout.swift#L118-L146)、[MobileControls.swift:507–555](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/MobileControls.swift#L507-L555)、[MobileControls.swift:562–601](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/MobileControls.swift#L562-L601)、[DesktopKeyboard.swift:5–29](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/DesktopKeyboard.swift#L5-L29)、[DesktopKeyboard.swift:52–125](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/DesktopKeyboard.swift#L52-L125)、[HandyApp.swift:1524–1565](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/HandyApp.swift#L1524-L1565)。

| 层，从后向前 | 正常展示 | 碰撞与缩放 |
|---|---|---|
| 0　画面、指针 | 同一个桌面矩形决定显示和坐标映射。系统键盘、电脑键盘只调整本机可见区域 | 禁止因收起栏改变主机分辨率、请求新画面尺寸或沿用旧坐标 |
| 1　悬浮组 | 104 × 48，左 48 信号，右 56 叠窗和会话数，图标与数字间距 4。流量移入状态页。悬浮背景 `#0F0F0F` 36%，减少透明度时 96%，白边 26% 宽 0.75 | 左 12，上下 10，右侧至少 94。x 的可动距离为 `max(0, W − 12 − 94 − 104)`，y 为 `max(0, H − 20 − 48)`。额外侧栏超出 94 时按真实障碍加宽保留区。折叠把手相交时避开左下 58 × 58，不改保存边 |
| 1　信号柱 | 四柱底对齐，高 5、9、13、17，宽 3.5，间距 2.5，圆角 1.5。白色图形与文字加黑色 90% 阴影，半径 1.5，y 偏移 1 | 按像素密度计算小数宽度，圆角随矢量缩放。不能用字体信号、Wi‑Fi 格或圆点替换。保留格数和读屏文案 |
| 1　右侧栏 | 右侧只移动收起时的把手，展开内容在安全区垂直居中。右上断开单列且只在展开时出现 | 锁屏提示时应能查看状态或断开。超短横屏先保持可点击，再考虑双列。不可用的动作不占位 |
| 2　功能栏 | 基准高度 44。左侧折叠热区 44，内块 32 × 32、圆角 10。可滚动区域水平内边距 6、间距 4，标签 14，单行内边距 12，最小 40 × 32，圆角 9 | 右侧工具各占 44，图形约 18，底块 36 × 34、圆角 9，角标直径 15。Android 应优先提供 48 dp 触控热区，可用父级委托扩展且不可重叠。极窄时只滚动自选项，四个工具常驻 |
| 3　弹出层 | 状态、切机、设置互斥。详细诊断放在标题右侧。外层关闭点击只负责关层 | 先释放正在拖动的鼠标或修饰键、不穿透。一级状态不暴露地址、身份和配对数据 |

### 手势仲裁与动画汇总

| 操作 | 决策与结果 | 动效 |
|---|---|---|
| 点信号 / 叠窗 | 点击只打开对应页面。两半均可拖动。使用起点的全局坐标，移动判定优先于点击 | 点按走原生按下反馈 |
| 拖动与松手 | Apple 门槛 5 pt。Android 可沿用系统触摸阈值。取消子点击，按实际距离比较左、上、下三边。同距优先左，剩余上下同距选下。松手后不能停在中央或右边 | 基准 180 ms ease-out，减弱动态效果时立即就位。第二指、系统取消、窗口变更时取消本次手势 |
| 打开输入法 / V | 仅在就绪且允许输入时接管焦点。输入时避免遮挡。隐藏悬浮组时撤销旧信号倒计时，重现后等有效采样 | 跟随系统输入法的实际 insets，无独立延迟 |
| 收起输入法 / 折叠功能栏 | 第一次收起停在可操作的功能栏。折叠与展开按钮共用同一中心点。可复用下方已有黑边。保留同一底部高度和可见矩形 | 折叠时画面和触点移动量均应为 0。工具本身不必做位移补间 |
| 失效 / 切机 | 更新柱数和颜色，清空过期状态，旧设备的输入、语音和编辑回调均失效 | 不用常亮动画掩盖失效 |

### 状态机、ViewModel 状态与一次性操作

RC13 使用 Java View 与回调，表中为行为映射，未要求迁移框架。常驻状态包括当前主机会话、输入授权、主机平台、前台代次、键盘模式、可用尺寸、收藏、草稿和主通道测量。单次操作包括弹出输入法、发出一条快捷键、关闭窗口、开始语音与切机。对照 [android.patch:12251–12312](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L12251-L12312)、[android.patch:12368–12390](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L12368-L12390)、[Remote.swift:2160–2216](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/Remote.swift#L2160-L2216)。

| 模式 | 左侧 | 右侧固定四项与退出路径 |
|---|---|---|
| closed | 无功能栏 | 点击侧栏「输入」进入 system。只读或不可输入时不可进入 |
| system | 当前系统自选项 | 设置、带 V 的电脑键盘、语音、收起键盘。系统返回键或输入法自带收起进入 bar |
| computer | 当前系统自选项 | V 高亮，复点 V 或点最右进入 bar。键盘布局跟随目标系统。切换前释放本地组合状态 |
| bar | 最左向左折叠，后跟自选项 | 同一四项，最右改为带向上角标的系统键盘。点击进入 system |
| folded | 同一位置向右展开 | 其余功能栏控件不绘制、不接收事件。展开只回到 bar |
| editing | 显示对应系统的草稿列表、二级编辑、加号和总保存 | 收起名称输入键盘只改变焦点。完成单条返回草稿列表。最终保存刷新对应系统按钮。放弃不得写入 |
| voice | 当前会话独占语音流程 | 拒绝权限、取消和中断回到可操作状态。不能让延迟回调向另一台电脑输入 |

### 数据写入与状态转换、持久化

- Android 的 Windows、Mac 分类分别存入 `remote_panel` 和 `remote_panel_mac`，键为 `layout_v1`。沿用 `ComboLibrary` 的 JSON 数组和 `label`、`macro`，最多 48 项，非空名称最长 40，原始 JSON 最多 262144 个 Java 字符，操作沿用 `Macro.parse`。草稿总保存前重新核对旧值，其他编辑冲突时不覆盖。[android.patch:3967–3990](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L3967-L3990)、[android.patch:25925–25961](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L25925-L25961)
- **需特别处理同名快捷键。** RC13 首次读取会合成「保存」，并用名称和操作组合过滤该默认项。用户手动添加同名同操作也会被过滤。77 参考补丁对缺失的 `layout_v1` 使用空数组，移除按名称和操作过滤的逻辑。首次空状态不生成可执行的自选项。已落盘的数据原样保留，避免按名称删用户操作。[android.patch:3970–3978](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L3970-L3978)、[android.patch:5403–5407](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L5403-L5407)
- 保留完整电脑键盘与用户自定义的组合键。原「按键」「批量输入」「粘贴本机」「远端粘贴」放在 V 键盘内可达的工具区或已有的二级操作。设置只编辑。不能把远端当前剪贴板、本机粘贴和批量文本合成一个无提示动作。沿用原权限和全文换行。[android.patch:11950–11982](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L11950-L11982)、[android.patch:12185–12247](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L12185-L12247)
- 悬浮边及归一化位置使用会话内存。当前实现见 [android.patch:17315–17322](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L17315-L17322)、[android.patch:29642–29659](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29642-L29659)。不得把输入内容、样本、语音、设备屏幕或真实身份写入设计数据。

### 主题与渲染规格、本地化与无障碍

| 主题 | 底色 | 文字 | 激活 | 激活上文字 | 自选项背景 | 顶边 |
|---|---|---|---|---|---|---|
| 深色 | `#222326` | `#F1F0ED` | `#FFB45F` | `#2B1907` | `#362C22` | `#363739` |
| 浅色 | `#FFFFFF` | `#222321` | `#A94320` | `#FFFFFF` | `#F5E5DA` | `#E0DDD6` |

依据 [HandyApp.swift:63–81](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/HandyApp.swift#L63-L81)。主题切换不改变当前格数和颜色。色值是 sRGB。Android 抗锯齿矢量与 Apple 系统图标可用各自渲染器。图标的外形、动词、顺序和交互状态需可辨认。无网络图标字体依赖。

- SVG 使用 `icon-` 前缀与 24 × 24 坐标。`keyboardV` 组合 `keyboard` 与 `badgeV`，`keyboardShow` 组合 `keyboard` 与 `badgeShow`。叠放角标，不画第二套字符。同样的方向箭头可用于电脑键盘导航区。组合名称、Esc、Tab、F1、会话数是有意义的文字，保留可本地化的键名和用户命名。
- 以右侧四项为四个整体读屏对象。角标、分隔和矢量节点都隐藏于辅助树。选中 V 后改读「收起电脑键盘」。信号读「连接状态，信号三格，共四格」或「暂无往返数据」。无样本不能读成断网。不到 1 ms 显示 `<1 ms`，状态页舍入不影响格数。[android.patch:6416–6420](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L6416-L6420)
- 键盘和读屏用户无需拖动即可切机或展开。支持动态字体、高对比度、减少透明度和减弱动画。在超窄窗口优先滚动自选项。空列表保留设置入口，不填默认快捷键。方向图标表示实际远端方向，独立于文字阅读方向。

## 跨界面联动、全局状态与平台实现映射

| 关注点 | Android 负责点 | Apple 参照 |
|---|---|---|
| 信号、切机、侧栏 | `DesktopTiming` 保持测量，`TabletSessionTools` 分开实现语义颜色、组合热区和无障碍标签。只统计当前与存活的后台桌面 | [顶部与侧栏](handy-design-v2.html#rail) |
| 键盘与输入 | `InputDock` 保存输入法焦点、切换系统与 V、处理恢复，`ControlPanel` 只给主栏传已保存项。保留现有执行权限和输入方式 | [系统键盘收起后](handy-design-v2.html#padbar) · [折叠](handy-design-v2.html#padfold) |
| 全局设置 | 目标系统由认证后能力决定。`ComboLibrary` 供设置与桌面复用。切换主机时取消原会话的旧动作，恢复对应系统选择 | [编辑草稿](handy-design-v2.html#edits) · [Windows 电脑键盘](handy-design-v2.html#pc86) |
| 受保护的桌面 | 由传输状态决定连接是否有效，Mac 画出保护提示。桌面换源时清理旧输入和画面，不能从图片文字推断断线 | [七种保护画面](handy-77.html#lock) |

### 需要设计确认的不明确点

1. Android 的旋转操作已有实现。Apple 移除了无效提示。建议把 Android 可用的旋转功能移到画面二级页，保留系统旋转能力，主栏不新增无操作按钮。先验证机型与横竖屏支持。依据 [android.patch:29363–29371](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29363-L29371)、[android.patch:16224–16234](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L16224-L16234)。
2. 窗口极窄时，短横屏应优先保留有效的侧排方式。当前阈值为横屏、正在系统输入、可用高度大于 0 且低于 116、宽度至少 460。V 键盘高度为可见高的 62%，范围 106 至 314。需要在 Android 设备上核对输入法、字体、导航条的组合。[android.patch:12392–12415](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L12392-L12415)
3. 原粘贴与批量操作的具体二级布局、按钮对 TalkBack 的最小目标要由 Windows 端提供真实布局确认。未验证保留路径前，不得删除现有唯一入口。

## 验收用例与分工

| 编号 | 实施步骤 | 预期与证据 |
|---|---|---|
| S1 | 同一原始样本分别输入两端，覆盖 29.999、30、59.999、60、119.999、120 ms。再改变主题 | 格数依次 4、3、3、2、2、1。深浅模式的有效柱颜色相同。用格数、语义色值及读屏标签核对 |
| S2 | 无样本、年龄 2999 / 3000 ms、未来时间、输入副通道持续更新、切到另一台主机 | 满三秒或失效立即清空，无伪造读数，不沿用旧主机状态 |
| S3 | 各从两半起拖，靠近上下左右四边，第二指中断、横竖切换、展开侧栏 | 只吸附三边，拖动不触发点击，不与断开、侧栏、折叠把手相交。点状态看数据，点切机显示正确连接数 |
| K1 | 目标先为 Windows，后为 Mac。分别测试未保存、同名「保存」、长标签、多项、清空 | 只有对应系统的自选项。可横滑，四个固定按钮不移动。V 有图形与选中态，无上下字符代图标 |
| K2 | 点击输入，收起系统键盘，左侧折叠和展开各 10 次。用同一桌面像素十字中心测量 | 功能栏高度与左按钮中心不变，桌面矩形和指针命中位置差 0。输入法系统返回不会关掉编辑草稿 |
| K3 | 试电脑键盘、外接键盘、快捷键修改、语音拒绝、批量输入、本机多行粘贴、远端粘贴、按键中途切机 | 每项有可达路径，触发一次，换行保留，不跨设备发键。只读模式不发送 |
| K4 | 手机、平板逐台验收，竖屏、横屏、分屏、极短横屏、深浅、放大字体、读屏、减弱动画 | 图标可辨认，有动作名称、正确焦点顺序、无误触。报告设备档位与差异，禁止上传会话内容 |
| L1 | Android 和 Windows 各做冷接入、已连接后锁屏、熄屏、重试、本机解锁并恢复 | 依照 [A-054](handy-77-plan.md) 分列主机画面、实际接收、输入是否生效，不能以保护图解码代替系统窗口验证 |

### 可复现检查

在仓库根目录一次执行一项。第一条只生成单文件 `build/Handy-77-Design.html`。第二、三条需要本机可用的 `playwright-core` 和 Chromium，可由 `HANDY_CHROMIUM` 指定浏览器。最后一条需要 macOS、Swift、JDK 21、本地的 Android SDK 和包含固定提交的仓库。省去 `--android-jar` 可只测 Swift。

```sh
nice -n 19 python3 -IB scripts/package-handy-77.py
nice -n 19 node scripts/check-handy-77.cjs
nice -n 19 node scripts/check-handy-77.cjs build/Handy-77-Design.html
nice -n 19 swift test --package-path ipad -j 1 --no-parallel -Xswiftc -j1 --filter PCClientTimingTests
nice -n 19 python3 -IB scripts/check-handy-signal.py --android-jar "$ANDROID_HOME/platforms/android-36/android.jar"
```

本轮实测通过 Apple 和 RC13 各 15 个真实计算器向量、Swift 6 项计时回归、源版与单文件版交互稿的离线浏览器检查。预览检查包含五档信号、两种主题、切换与空列表、两侧起拖、键盘开合、折叠、七张 960 × 540 保护画面及窄屏。未运行 Android APK、未使用真实锁屏，不代替 S3、K1 至 K4 和 L1 的设备回执。请 Windows 端在自己的分支按 A-055、A-054 回报构建、方向、实机或替身、步骤、预期、观察与阻塞。
