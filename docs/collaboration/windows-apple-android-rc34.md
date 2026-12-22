# Android RC 34 对照 Apple 移动 90

以[共用 V2 说明](https://github.com/CroissanTTs/handy/blob/5f169539fcfa8e8e93fc162c7d8edb6ee3e5476b/docs/collaboration/handy-design-v2.md)、[移动端逐控件表](https://github.com/CroissanTTs/handy/blob/5f169539fcfa8e8e93fc162c7d8edb6ee3e5476b/docs/collaboration/handy-design-v2-controls.md)和当前 iOS 实现为准。Apple 89 的设计表更新了 M18.1 和 M18.2。与 Android RC 34 发布时参照的 Apple 88 相比，iOS 应用实现和 84 张移动端原图未变。此次补充测试与文档，安装包沿用 `f52dcc6`。

[Android 核对表](android-v2-controls.json)共 27 组 175 项，其中 137 项按共用要求对齐，38 项保留系统、协议或扩展差异，未核对 0 项。这里的对齐涵盖图标含义、操作顺序、状态和布局约束。不同系统的字体、系统弹窗和输入法仍可能有视觉差异。

## Mac 91 与移动 90 的复查

[移动 90 源码](https://github.com/CroissanTTs/handy/tree/a5a48a03083eaddc4ca563b89340d7c15ad1e17d)与[最新复核的设计说明](https://github.com/CroissanTTs/handy/blob/ebf775519dccd12ffb386fa58ea83a6960dad626/docs/collaboration/handy-design-v2.md#91-的-mac-画面统计)分别记录在核对表的 `reference.mobileSource` 和 `reference.revision`。构建号按实际签发的移动版填写。与 Apple 89 相比，逐控件表、移动原图、交互稿和手机、平板的键盘实现均未改变。Android 的 175 条核对结果继续有效。

仅 [Mac 的共享统计区](https://github.com/CroissanTTs/handy/blob/ebf775519dccd12ffb386fa58ea83a6960dad626/AppleApp/Handy/MacSharing.swift#L2394-L2400)增加了「直接使用采集帧」和「直接写入编码缓冲」。这两项是 Mac 硬件编码器的发送统计。移动端信号和连接状态沿用原设计，Windows 的软件编码路径也无需显示。

[Mac 端回环记录](https://github.com/CroissanTTs/handy/blob/ebf775519dccd12ffb386fa58ea83a6960dad626/docs/collaboration/apple-windows-controls.md#android-rc-34-连续视频复核)使用 RC 34 的传输代码，自动档和视频档各验证 8 张 AVC 画面。1661 像素宽的桌面使用 1662 像素的编码缓冲，显示和指针定位保留原尺寸。该测试使用合成画面和本机解码，安卓硬件解码与实显仍待真机验证。

Windows 另用[跨端边缘测试](../../tests/test_h264_interop.py)在本机生成同样尺寸的 8 张 AVC 画面。首帧独立，随后 7 帧依赖前帧。Windows 对每帧右下角 16 × 8 区域核对亮度，包括补边列，容差为 22 个灰阶。普通缩放和文字清晰化均只使用可见的 1661 列。Android RC 34 的 Java 解析器核对帧序、首帧标志、原尺寸及右下角 (1660, 1079) 光标。复核脚本把补表提示和实际改动项分列，表格没变时仍检查源码、原稿和图标。

## 本次改动

- **M18 配列与配色**　按 [KeyboardSettings.swift](https://github.com/CroissanTTs/handy/blob/5f169539fcfa8e8e93fc162c7d8edb6ee3e5476b/AppleApp/Handy/KeyboardSettings.swift#L47-L163) 和两张设置原图，直接显示五键试按、配列或地区、特效、配色和适用的键帽设置。试按顺序为 Shift、A、C、V、回车，按键高 52 dp、宽至少 44 dp。从「设置 → 输入与操作 → 虚拟键盘」进入默认显示 Windows，从会话「配列与配色」进入跟随被控系统。按键下沉特效为两种配列共用。
- **M18.2 额外入口**　原交互稿 `v80-keys` 的两排试按键与额外「操作」开关保留在默认折叠的「Android 扩展」里。这是 M18.2 仍标注平台差异的原因。Mac 端在 W-066 确认 `v80-keys` 只作演示，正式入口使用单页五键。
- **M13 连接状态**　概览读数和行标题改为 16 sp，图标 18 dp。保留原有采样与传输逻辑。窄屏用 712.6 KB/s、60 帧/秒等合成数值检查排版，数字不代表实测性能。
- **M10 设备使用中**　旧图中还有「重新连接」和「断开原桌面」。当前 iOS 和 Android 均以「返回」为安全出口，核实可接管时才允许「断开并连接」。保持现行授权逻辑。
- **M16 与 M17**　收起键盘仍使用键盘加下折角的矢量图。电脑版虚拟键盘增加手机 390 宽度的 72 键、86 键扩展区回归。粘贴入口遵循授权和当前目标，沿用 [RC 33](windows-apple-android-rc33.md) 的过期按键保护。

## 验证范围

见 [Android 验证说明](../../tests/android/README.md)。已执行 257 项 Android 模拟界面用例，另用同一套用例扫描 331 个界面状态、7,734 个可操作控件样本和 4,152 个文字样本。76 处系统键盘与电脑键盘开合均有图标，触控样本最小宽高各 44 dp。本次 341 张渲染图在两轮检查中逐张一致。与上次扫描相比已有控件记录未减少，深色应用图标选择器的 6 个小图内部有像素差异，卡片边界、选中标识和其余 335 张旧图均未变。84 张 Apple 移动端原稿均有相同画布尺寸的 Android 合成对照，弹窗以实际卡片尺寸居中，背景和连接数据为合成示例。

新增两项 M18 检查。用同一窗口[在 479 和 480 dp 间切换](../../tests/android/tablet/DesktopKeyboardTest.java#L1114)，按可用高度验证整页滚动和固定预览。另检查[试按高亮与自定义键帽](../../tests/android/tablet/DesktopKeyboardTest.java#L1144)，左 Shift 可切换高亮，其他试按键或切换平台会清除高亮。Mac 自定义回车文字不影响 Windows 的 Enter。

直接断言覆盖试按尺寸与顺序、初始选色、切换系统、扩展收放、短屏滚动、键盘开合图形、连接读数布局和多窗口前后台计时等。Android 包签名与权限沿用 RC 33，四种 ABI、13 个原生库和 120 份 Handy 图形资源均已复核。未操作实际电脑、系统剪贴板或相机。扫码、文件选择器、真实软键盘和实体设备刷新率仍需真机验收。

## Mac 端复核

Apple 89 的 `9abca24` 与 `bcb5738` 已接入 Android RC 32 至 RC 34 的验证。取回 Windows 分支后确认有 `4bcc2f9`、`6fe5b49`、`f52dcc6` 三个提交。仅在复核历史版本 `eadf0cb` 时才需要 [Apple 88 校验脚本补丁](../../patches/apple-88-android-rc34-checks.patch)。

在 Mac 上按[回环环境说明](windows-apple-check-87-android30.md)准备依赖，再按本版参数运行。

```sh
python3 -B scripts/check-handy-mobile-controls.py --android-rc34
python3 -B scripts/check-android-mac-lock.py --rc34 --covers --provider "$PROVIDER_JAR"
```

上述脚本复核 RC 34 发版提交 `f52dcc6`，其中记录当时的 Apple 88 参照。Apple 端已报告 RC 34 的合成 JVM 查看和控制各收到 9 次确认，各覆盖 7 次保护画面和 2 次正常桌面恢复。当前分支与 Apple 89 的逐项复核用下方命令。两项结果都未覆盖真机。

## 逐项定位

下表链接指向本版本的源码补丁和相应页面的回归入口。多个控件共用场景，链接定位不等同于每个动作均有独立断言。可运行 `python -m pytest tests/test_android_v2_controls.py` 检查编号、按钮名、代码行号和测试入口。若本地已取回 Apple 分支，可用 `python -X utf8 -IB scripts/check_mobile_design.py --apple 5f169539fcfa8e8e93fc162c7d8edb6ee3e5476b` 核对设计变化。

### M01 我的电脑

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M01.1 我的电脑、设置 | [HandyWorkspace.java 827–899](../../patches/android.patch#L14746-L14818) | [WorkspaceParityTest 262](../../tests/android/tablet/WorkspaceParityTest.java#L262) |
| M01.2 电脑行 | [HandyWorkspace.java 1312–1401](../../patches/android.patch#L15231-L15320) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M01.3 共享发现 · 未配对 | [HandyWorkspace.java 1076–1116](../../patches/android.patch#L14995-L15035) | [WorkspaceParityTest 517](../../tests/android/tablet/WorkspaceParityTest.java#L517) |
| M01.4 还没有电脑、没有符合条件的电脑 | [HandyWorkspace.java 1017–1075](../../patches/android.patch#L14936-L14994) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M01.5 添加电脑 | [HandyWorkspace.java 911–942](../../patches/android.patch#L14830-L14861) | [WorkspaceParityTest 333](../../tests/android/tablet/WorkspaceParityTest.java#L333) |

### M02 设备状态、搜索与筛选

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M02.1 搜索电脑、清除搜索 | [HandyWorkspace.java 850–890](../../patches/android.patch#L14769-L14809) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M02.2 筛选设备 | [HandyWorkspace.java 1907–1916](../../patches/android.patch#L15826-L15835) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M02.3 刷新设备状态并搜索局域网 | [HandyWorkspace.java 894–914](../../patches/android.patch#L14813-L14833) | [DesktopPresenceUiTest 76](../../tests/android/tablet/DesktopPresenceUiTest.java#L76) |
| M02.4 设备状态 | [HandyWorkspace.java 1292–1311](../../patches/android.patch#L15211-L15230) | [DesktopPresenceUiTest 96](../../tests/android/tablet/DesktopPresenceUiTest.java#L96) |
| M02.5 受限与身份异常 | [DesktopPresence.java 48–91](../../patches/android.patch#L8309-L8352) | [DesktopPresenceUiTest 96](../../tests/android/tablet/DesktopPresenceUiTest.java#L96) |

### M03 详情与设备选项

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M03.1 我的电脑、返回、设备详情 | [HandyWorkspace.java 951–979](../../patches/android.patch#L14870-L14898) | [WorkspaceParityTest 244](../../tests/android/tablet/WorkspaceParityTest.java#L244) |
| M03.2 固定这台电脑、取消固定 | [HandyWorkspace.java 980–989](../../patches/android.patch#L14899-L14908) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M03.3 设备选项 | [HandyWorkspace.java 980–1015](../../patches/android.patch#L14899-L14934) | [WorkspaceParityTest 1331](../../tests/android/tablet/WorkspaceParityTest.java#L1331) |
| M03.4 设备预览、名称和状态 | [HandyWorkspace.java 1211–1253](../../patches/android.patch#L15130-L15172) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M03.5 连接桌面、切回桌面 | [HandyWorkspace.java 1254–1270](../../patches/android.patch#L15173-L15189) | [WorkspaceParityTest 1192](../../tests/android/tablet/WorkspaceParityTest.java#L1192) |
| M03.6 鼠标与键盘、文件传输 | [HandyWorkspace.java 1271–1284](../../patches/android.patch#L15190-L15203) | [TabletUiTest 1068](../../tests/android/tablet/TabletUiTest.java#L1068) |
| M03.7 画面、修改名称、本机备注、共享发现 | [HandyWorkspace.java 1474–1494](../../patches/android.patch#L15393-L15413) | [WorkspaceParityTest 1331](../../tests/android/tablet/WorkspaceParityTest.java#L1331) |
| M03.8 连接方式、邀请与诊断、重新授权、移除配对 | [HandyWorkspace.java 1494–1529](../../patches/android.patch#L15413-L15448) | [WorkspaceParityTest 1331](../../tests/android/tablet/WorkspaceParityTest.java#L1331) |

### M04 添加电脑与扫描

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M04.1 取消、添加电脑 | [HandyWorkspace.java 1677–1724](../../patches/android.patch#L15596-L15643) | [WorkspaceParityTest 600](../../tests/android/tablet/WorkspaceParityTest.java#L600) |
| M04.2 输入电脑地址、继续 | [HandyWorkspace.java 1680–1711](../../patches/android.patch#L15599-L15630) | [WorkspaceParityTest 333](../../tests/android/tablet/WorkspaceParityTest.java#L333) |
| M04.3 扫描电脑上的二维码、停止扫描 | [QrScannerActivity.java 36–86](../../patches/android.patch#L33058-L33108) | [WorkspaceParityTest 600](../../tests/android/tablet/WorkspaceParityTest.java#L600) |
| M04.4 查找附近电脑、停止查找 | [HandyWorkspace.java 1870–1895](../../patches/android.patch#L15789-L15814) | [WorkspaceParityTest 600](../../tests/android/tablet/WorkspaceParityTest.java#L600) |
| M04.5 使用邀请链接、核对链接 | [HandyWorkspace.java 1787–1859](../../patches/android.patch#L15706-L15778) | [WorkspaceParityTest 649](../../tests/android/tablet/WorkspaceParityTest.java#L649) |
| M04.6 核对被控电脑、使用此地址、重新选择 | [HandyWorkspace.java 1800–1842](../../patches/android.patch#L15719-L15761) | [WorkspaceParityTest 1458](../../tests/android/tablet/WorkspaceParityTest.java#L1458) |

### M05 改名、备注、共享发现

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M05.1 取消、本机名称或修改设备名称、保存 | [DeviceNameEditor.java 32–139](../../patches/android.patch#L9327-L9434) | [WorkspaceParityTest 471](../../tests/android/tablet/WorkspaceParityTest.java#L471) |
| M05.2 本机备注、修改本机代号 | [DeviceNameEditor.java 28–76](../../patches/android.patch#L9323-L9371) | [WorkspaceParityTest 471](../../tests/android/tablet/WorkspaceParityTest.java#L471) |
| M05.3 共享发现 | [DeviceNameEditor.java 141–167](../../patches/android.patch#L9436-L9462) | [WorkspaceParityTest 517](../../tests/android/tablet/WorkspaceParityTest.java#L517) |
| M05.4 共享发现 · 未配对、已核对地址 | [HandyWorkspace.java 1117–1183](../../patches/android.patch#L15036-L15102) | [WorkspaceParityTest 517](../../tests/android/tablet/WorkspaceParityTest.java#L517) |

### M06 连接方式、邀请与诊断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M06.1 连接方式、优先直连 | [HandyWorkspace.java 1650–1664](../../patches/android.patch#L15569-L15583) | [WorkspaceParityTest 1331](../../tests/android/tablet/WorkspaceParityTest.java#L1331) |
| M06.2 临时邀请、本次用途 | [PcPairActivity.java 176–228](../../patches/android.patch#L31530-L31582) | [WorkspaceParityTest 649](../../tests/android/tablet/WorkspaceParityTest.java#L649) |
| M06.3 本次核对安全码、机主已指定这台设备 | [PcPairActivity.java 185–254](../../patches/android.patch#L31539-L31608) | [WorkspaceParityTest 649](../../tests/android/tablet/WorkspaceParityTest.java#L649) |
| M06.4 联调与诊断 | [HandyWorkspace.java 1537–1590](../../patches/android.patch#L15456-L15509) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |
| M06.5 本次连接诊断 | [ConnectionCheck.java 21–91](../../patches/android.patch#L4705-L4775) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |

### M07 记忆画面与恢复授权

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M07.1 取消、画面、保存 | [PictureSettings.java 186–214](../../patches/android.patch#L32936-L32964) | [WorkspaceParityTest 1331](../../tests/android/tablet/WorkspaceParityTest.java#L1331) |
| M07.2 画面策略、桌面分辨率 | [PictureSettings.java 123–142](../../patches/android.patch#L32873-L32892) | [WorkspaceParityTest 1331](../../tests/android/tablet/WorkspaceParityTest.java#L1331) |
| M07.3 更多设置、远程画面刷新率 | [PictureSettings.java 143–192](../../patches/android.patch#L32893-L32942) | [WorkspaceParityTest 1331](../../tests/android/tablet/WorkspaceParityTest.java#L1331) |
| M07.4 重新授权 | [HandyWorkspace.java 1591–1648](../../patches/android.patch#L15510-L15567) | [WorkspaceParityTest 1331](../../tests/android/tablet/WorkspaceParityTest.java#L1331) |
| M07.5 移除这台电脑的配对、确认移除、取消 | [PcPairActivity.java 688–741](../../patches/android.patch#L32042-L32095) | [WorkspaceParityTest 559](../../tests/android/tablet/WorkspaceParityTest.java#L559) |

### M08 设置首页与画质

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M08.1 设置、完成 | [WorkspaceTools.java 40–84](../../patches/android.patch#L41554-L41598) | [WorkspaceParityTest 357](../../tests/android/tablet/WorkspaceParityTest.java#L357) |
| M08.2 本机名称、短暂断线后自动重连、界面外观 | [WorkspaceTools.java 185–193](../../patches/android.patch#L41699-L41707) | [AppleControlsTest 376](../../tests/android/tablet/AppleControlsTest.java#L376) |
| M08.3 画质与流量 | [StreamProfiles.java 54–148](../../patches/android.patch#L38436-L38530) | [WorkspaceParityTest 399](../../tests/android/tablet/WorkspaceParityTest.java#L399) |
| M08.4 工作模式 | [WorkspaceTools.java 267–289](../../patches/android.patch#L41781-L41803) | [AppleControlsTest 87](../../tests/android/tablet/AppleControlsTest.java#L87) |
| M08.5 共享剪贴板 | [WorkspaceTools.java 199–202](../../patches/android.patch#L41713-L41716) | [WorkspaceParityTest 430](../../tests/android/tablet/WorkspaceParityTest.java#L430) |
| M08.6 双指滚动、键盘打开时允许操作桌面 | [WorkspaceTools.java 203–207](../../patches/android.patch#L41717-L41721) | [TabletUiTest 515](../../tests/android/tablet/TabletUiTest.java#L515) |
| M08.7 快捷键设置、快捷操作、虚拟键盘、外接键盘 | [WorkspaceTools.java 208–213](../../patches/android.patch#L41722-L41727) | [DesktopKeyboardTest 1083](../../tests/android/tablet/DesktopKeyboardTest.java#L1083) |
| M08.8 关于、Handy | [WorkspaceTools.java 214–224](../../patches/android.patch#L41728-L41738) | [WorkspaceParityTest 357](../../tests/android/tablet/WorkspaceParityTest.java#L357) |

### M09 配对与首帧

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M09.1 正在连接桌面、正在连接电脑、正在连接文件 | [ConnectionScreen.java 43–161](../../patches/android.patch#L4869-L4987) | [SessionChromeParityTest 1537](../../tests/android/tablet/SessionChromeParityTest.java#L1537) |
| M09.2 核对安全码 | [PcPairActivity.java 535–592](../../patches/android.patch#L31889-L31946) | [WorkspaceParityTest 1251](../../tests/android/tablet/WorkspaceParityTest.java#L1251) |
| M09.3 取消 | [ConnectionScreen.java 92–155](../../patches/android.patch#L4918-L4981) | [SessionChromeParityTest 1537](../../tests/android/tablet/SessionChromeParityTest.java#L1537) |
| M09.4 首帧、正在等待新画面 | [OfficeActivity.java 1689–1720](../../patches/android.patch#L23231-L23262) | [SessionChromeParityTest 1537](../../tests/android/tablet/SessionChromeParityTest.java#L1537) |

### M10 使用中与中断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M10.1 设备使用中 | [DesktopAlerts.java 31–104](../../patches/android.patch#L6838-L6911) | [AppleControlsTest 299](../../tests/android/tablet/AppleControlsTest.java#L299) |
| M10.2 正在核对、占用原因 | [DesktopReleaseDialog.java 37–87](../../patches/android.patch#L8624-L8674) | [SessionChromeParityTest 1445](../../tests/android/tablet/SessionChromeParityTest.java#L1445) |
| M10.3 返回、断开并连接 | [DesktopAlerts.java 92–128](../../patches/android.patch#L6899-L6935) | [SessionChromeParityTest 1485](../../tests/android/tablet/SessionChromeParityTest.java#L1485) |
| M10.4 连接中断、返回、重新连接 | [HandyWorkspace.java 85–144](../../patches/android.patch#L14004-L14063) | [WorkspaceParityTest 887](../../tests/android/tablet/WorkspaceParityTest.java#L887) |

### M11 恢复与切机

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M11.1 正在恢复桌面、取消 | [ConnectionScreen.java 187–227](../../patches/android.patch#L5013-L5053) | [SessionChromeParityTest 1537](../../tests/android/tablet/SessionChromeParityTest.java#L1537) |
| M11.2 切换电脑、完成 | [OfficeSessionMenu.java 81–122](../../patches/android.patch#L28433-L28474) | [SessionChromeParityTest 1975](../../tests/android/tablet/SessionChromeParityTest.java#L1975) |
| M11.3 电脑行 | [OfficeSessionMenu.java 123–170](../../patches/android.patch#L28475-L28522) | [SessionChromeParityTest 2013](../../tests/android/tablet/SessionChromeParityTest.java#L2013) |
| M11.4 连接另一台电脑 | [OfficeSessionMenu.java 171–198](../../patches/android.patch#L28523-L28550) | [SessionChromeParityTest 2013](../../tests/android/tablet/SessionChromeParityTest.java#L2013) |
| M11.5 受限空间、仅显示 | [OfficeSessionMenu.java 81–160](../../patches/android.patch#L28433-L28512) | [SessionChromeParityTest 1975](../../tests/android/tablet/SessionChromeParityTest.java#L1975) |

### M12 沉浸桌面与浮动侧栏

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M12.1 全屏桌面 | [OfficeToolbar.java 256–337](../../patches/android.patch#L29301-L29382) | [TabletUiTest 132](../../tests/android/tablet/TabletUiTest.java#L132) |
| M12.2 信号、切换电脑 | [TabletSessionTools.java 63–151](../../patches/android.patch#L38661-L38749) | [SessionChromeParityTest 1092](../../tests/android/tablet/SessionChromeParityTest.java#L1092) |
| M12.3 展开工具栏 | [TabletSessionTools.java 267–292](../../patches/android.patch#L38865-L38890) | [SessionChromeParityTest 1092](../../tests/android/tablet/SessionChromeParityTest.java#L1092) |
| M12.4 断开连接 | [TabletSessionTools.java 249–266](../../patches/android.patch#L38847-L38864) | [SessionChromeParityTest 1144](../../tests/android/tablet/SessionChromeParityTest.java#L1144) |
| M12.5 画面 | [TabletSessionTools.java 402–470](../../patches/android.patch#L39000-L39068) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |
| M12.6 鼠标 | [TabletSessionTools.java 686–728](../../patches/android.patch#L39284-L39326) | [SessionChromeParityTest 1237](../../tests/android/tablet/SessionChromeParityTest.java#L1237) |
| M12.7 输入 | [TabletSessionTools.java 98–139](../../patches/android.patch#L38696-L38737) | [TabletUiTest 607](../../tests/android/tablet/TabletUiTest.java#L607) |
| M12.8 外接键盘入口 | [TabletSessionTools.java 110–151](../../patches/android.patch#L38708-L38749) | [SessionChromeParityTest 1795](../../tests/android/tablet/SessionChromeParityTest.java#L1795) |
| M12.9 收起 | [TabletSessionTools.java 322–347](../../patches/android.patch#L38920-L38945) | [SessionChromeParityTest 1092](../../tests/android/tablet/SessionChromeParityTest.java#L1092) |

### M13 信号与详细诊断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M13.1 连接状态 | [DesktopTiming.java 13–52](../../patches/android.patch#L8731-L8770) | [TabletUiTest 315](../../tests/android/tablet/TabletUiTest.java#L315) |
| M13.2 连接状态、详细诊断、关闭 | [TabletSessionTools.java 779–856](../../patches/android.patch#L39377-L39454) | [SessionChromeParityTest 1358](../../tests/android/tablet/SessionChromeParityTest.java#L1358) |
| M13.3 TCP 往返、下载、接收帧率 | [TabletSessionTools.java 763–793](../../patches/android.patch#L39361-L39391) | [SessionChromeParityTest 1358](../../tests/android/tablet/SessionChromeParityTest.java#L1358) |
| M13.4 详细诊断内容 | [TabletSessionTools.java 916–953](../../patches/android.patch#L39514-L39551) | [SessionChromeParityTest 1422](../../tests/android/tablet/SessionChromeParityTest.java#L1422) |

### M14 画面、分辨率

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M14.1 画面、关闭面板 | [TabletSessionTools.java 402–482](../../patches/android.patch#L39000-L39080) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |
| M14.2 办公优先、自动均衡、视频优先 | [TabletSessionTools.java 609–662](../../patches/android.patch#L39207-L39260) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |
| M14.3 接收画面、调整分辨率 | [TabletSessionTools.java 609–663](../../patches/android.patch#L39207-L39261) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |
| M14.4 还原画面 | [OfficeActivity.java 1005–1034](../../patches/android.patch#L22547-L22576) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |
| M14.5 分辨率、返回画面 | [OfficeActivity.java 1088–1136](../../patches/android.patch#L22630-L22678) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |

### M15 鼠标、触控与拖拽

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M15.1 鼠标与触控 | [TabletSessionTools.java 452–504](../../patches/android.patch#L39050-L39102) | [SessionChromeParityTest 1237](../../tests/android/tablet/SessionChromeParityTest.java#L1237) |
| M15.2 使用鼠标、使用触控 | [TabletSessionTools.java 664–711](../../patches/android.patch#L39262-L39309) | [SessionChromeParityTest 1237](../../tests/android/tablet/SessionChromeParityTest.java#L1237) |
| M15.3 悬停、显示鼠标 | [OfficeActivity.java 1266–1303](../../patches/android.patch#L22808-L22845) | [SessionChromeParityTest 1237](../../tests/android/tablet/SessionChromeParityTest.java#L1237) |
| M15.4 光标大小 | [OfficeDesktopView.java 453–488](../../patches/android.patch#L27341-L27376) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M15.5 移动、缩放与拖拽中 | [DragBadge.java 32–119](../../patches/android.patch#L10335-L10422) | [SessionChromeParityTest 1614](../../tests/android/tablet/SessionChromeParityTest.java#L1614) |

### M16 系统输入与功能栏

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M16.1 点输入 | [InputDock.java 572–594](../../patches/android.patch#L16634-L16656) | [KeyboardParityTest 231](../../tests/android/tablet/KeyboardParityTest.java#L231) |
| M16.2 已保存快捷键 | [InputDock.java 503–542](../../patches/android.patch#L16565-L16604) | [KeyboardParityTest 333](../../tests/android/tablet/KeyboardParityTest.java#L333) |
| M16.3 快捷键设置 | [InputDock.java 147–155](../../patches/android.patch#L16209-L16217) | [KeyboardParityTest 675](../../tests/android/tablet/KeyboardParityTest.java#L675) |
| M16.4 打开电脑键盘、收起电脑键盘 | [InputDock.java 718–733](../../patches/android.patch#L16780-L16795) | [KeyboardParityTest 496](../../tests/android/tablet/KeyboardParityTest.java#L496) |
| M16.5 语音输入 | [InputDock.java 156–166](../../patches/android.patch#L16218-L16228) | [KeyboardParityTest 333](../../tests/android/tablet/KeyboardParityTest.java#L333) |
| M16.6 收起键盘、弹出键盘 | [InputDock.java 721–733](../../patches/android.patch#L16783-L16795) | [KeyboardParityTest 166](../../tests/android/tablet/KeyboardParityTest.java#L166) |
| M16.7 收起功能栏、展开功能栏 | [InputDock.java 168–186](../../patches/android.patch#L16230-L16248) | [KeyboardParityTest 333](../../tests/android/tablet/KeyboardParityTest.java#L333) |
| M16.8 系统粘贴、回车、退格 | [ControlPanel.java 685–712](../../patches/android.patch#L5925-L5952) | [KeyboardParityTest 704](../../tests/android/tablet/KeyboardParityTest.java#L704) |

### M17 电脑键盘

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M17.1 电脑键盘 | [DesktopKeyboard.java 77–96](../../patches/android.patch#L7644-L7663) | [TabletUiTest 542](../../tests/android/tablet/TabletUiTest.java#L542) |
| M17.2 主键盘、导航与数字 | [DesktopKeyboard.java 337–353](../../patches/android.patch#L7904-L7920) | [KeyboardParityTest 496](../../tests/android/tablet/KeyboardParityTest.java#L496) |
| M17.3 功能与数字、数字与菜单、104 键 | [DesktopKeyboard.java 257–278](../../patches/android.patch#L7824-L7845) | [DesktopKeyboardTest 267](../../tests/android/tablet/DesktopKeyboardTest.java#L267) |
| M17.4 配列与配色 | [DesktopKeyboard.java 169–225](../../patches/android.patch#L7736-L7792) | [KeyboardParityTest 496](../../tests/android/tablet/KeyboardParityTest.java#L496) |
| M17.5 取消、单独发送 | [DesktopKeyboard.java 317–328](../../patches/android.patch#L7884-L7895) | [KeyboardParityTest 961](../../tests/android/tablet/KeyboardParityTest.java#L961) |
| M17.6 粘贴本机文字、剪贴板 | [DesktopKeyboard.java 112–165](../../patches/android.patch#L7679-L7732) | [KeyboardParityTest 554](../../tests/android/tablet/KeyboardParityTest.java#L554) |
| M17.7 键帽 | [DesktopKeyboard.java 365–387](../../patches/android.patch#L7932-L7954) | [DesktopKeyboardTest 528](../../tests/android/tablet/DesktopKeyboardTest.java#L528) |

### M18 键盘外观与键帽

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M18.1 虚拟键盘、配列与配色 | [KeyboardSettings.java 57–134](../../patches/android.patch#L17214-L17291) | [DesktopKeyboardTest 1083](../../tests/android/tablet/DesktopKeyboardTest.java#L1083) |
| M18.2 平台、试按 | [KeyboardSettings.java 361–405](../../patches/android.patch#L17518-L17562) | [DesktopKeyboardTest 71](../../tests/android/tablet/DesktopKeyboardTest.java#L71) |
| M18.3 键盘地区 | [KeyboardSettings.java 418–447](../../patches/android.patch#L17575-L17604) | [DesktopKeyboardTest 693](../../tests/android/tablet/DesktopKeyboardTest.java#L693) |
| M18.4 键盘配列 | [KeyboardSettings.java 406–417](../../patches/android.patch#L17563-L17574) | [DesktopKeyboardTest 624](../../tests/android/tablet/DesktopKeyboardTest.java#L624) |
| M18.5 按键下沉特效 | [KeyboardSettings.java 136–159](../../patches/android.patch#L17293-L17316) | [DesktopKeyboardTest 1024](../../tests/android/tablet/DesktopKeyboardTest.java#L1024) |
| M18.6 MacBook Neo、MacBook Air、MacBook Pro | [KeyboardSettings.java 448–492](../../patches/android.patch#L17605-L17649) | [DesktopKeyboardTest 960](../../tests/android/tablet/DesktopKeyboardTest.java#L960) |
| M18.7 键盘配色 | [KeyboardSettings.java 456–517](../../patches/android.patch#L17613-L17674) | [DesktopKeyboardTest 960](../../tests/android/tablet/DesktopKeyboardTest.java#L960) |
| M18.8 键帽文字、Shift 键、自定义键帽文字 | [KeyboardSettings.java 564–644](../../patches/android.patch#L17721-L17801) | [DesktopKeyboardTest 693](../../tests/android/tablet/DesktopKeyboardTest.java#L693) |

### M19 快捷键编辑

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M19.1 快捷键设置、取消、保存 | [ShortcutList.java 196–239](../../patches/android.patch#L35053-L35096) | [TabletUiTest 855](../../tests/android/tablet/TabletUiTest.java#L855) |
| M19.2 系统切换、暂无快捷键 | [ShortcutList.java 202–302](../../patches/android.patch#L35059-L35159) | [TabletUiTest 834](../../tests/android/tablet/TabletUiTest.java#L834) |
| M19.3 快捷键列表、删除 | [ShortcutList.java 303–350](../../patches/android.patch#L35160-L35207) | [TabletUiTest 855](../../tests/android/tablet/TabletUiTest.java#L855) |
| M19.4 添加快捷键 | [ShortcutList.java 273–303](../../patches/android.patch#L35130-L35160) | [TabletUiTest 855](../../tests/android/tablet/TabletUiTest.java#L855) |
| M19.5 添加快捷键、编辑快捷键、返回、完成 | [ShortcutList.java 362–414](../../patches/android.patch#L35219-L35271) | [KeyboardParityTest 765](../../tests/android/tablet/KeyboardParityTest.java#L765) |
| M19.6 名称（选填）、收起键盘 | [ComboEditor.java 51–152](../../patches/android.patch#L3841-L3942) | [KeyboardParityTest 765](../../tests/android/tablet/KeyboardParityTest.java#L765) |
| M19.7 选择按键、清空、修饰键 | [ShortcutKeyboard.java 51–111](../../patches/android.patch#L34414-L34474) | [KeyboardParityTest 302](../../tests/android/tablet/KeyboardParityTest.java#L302) |
| M19.8 按键分组 | [ShortcutKeyboard.java 193–271](../../patches/android.patch#L34556-L34634) | [KeyboardParityTest 745](../../tests/android/tablet/KeyboardParityTest.java#L745) |
| M19.9 删除快捷键 | [ShortcutList.java 257–285](../../patches/android.patch#L35114-L35142) | [KeyboardParityTest 933](../../tests/android/tablet/KeyboardParityTest.java#L933) |

### M20 外接键盘

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M20.1 按被控电脑设置键位 | [PhysicalKeyEditor.java 261–298](../../patches/android.patch#L32581-L32618) | [SessionChromeParityTest 1712](../../tests/android/tablet/SessionChromeParityTest.java#L1712) |
| M20.2 取消、自定义键位、保存 | [PhysicalKeyEditor.java 205–228](../../patches/android.patch#L32525-L32548) | [SessionChromeParityTest 1712](../../tests/android/tablet/SessionChromeParityTest.java#L1712) |
| M20.3 选择预设、修饰键 | [PhysicalKeyEditor.java 318–368](../../patches/android.patch#L32638-L32688) | [SessionChromeParityTest 1655](../../tests/android/tablet/SessionChromeParityTest.java#L1655) |
| M20.4 普通键、添加普通键、恢复默认 | [PhysicalKeyEditor.java 318–383](../../patches/android.patch#L32638-L32703) | [SessionChromeParityTest 1712](../../tests/android/tablet/SessionChromeParityTest.java#L1712) |
| M20.5 在桌面显示外接键盘开关 | [PhysicalKeyEditor.java 269–306](../../patches/android.patch#L32589-L32626) | [SessionChromeParityTest 1795](../../tests/android/tablet/SessionChromeParityTest.java#L1795) |
| M20.6 外接键、转发中 | [ExternalKeys.java 37–118](../../patches/android.patch#L10472-L10553) | [SessionChromeParityTest 1795](../../tests/android/tablet/SessionChromeParityTest.java#L1795) |

### M21 组合与快捷操作

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M21.1 快捷操作、我的组合、新建组合 | [ComboEditor.java 323–420](../../patches/android.patch#L4113-L4210) | [KeyboardParityTest 871](../../tests/android/tablet/KeyboardParityTest.java#L871) |
| M21.2 名称与步骤 | [ComboEditor.java 350–449](../../patches/android.patch#L4140-L4239) | [KeyboardParityTest 830](../../tests/android/tablet/KeyboardParityTest.java#L830) |
| M21.3 保存、删除 | [ComboEditor.java 617–673](../../patches/android.patch#L4407-L4463) | [KeyboardParityTest 933](../../tests/android/tablet/KeyboardParityTest.java#L933) |
| M21.4 操作类型、执行、停止 | [SessionActions.java 25–74](../../patches/android.patch#L33434-L33483) | [KeyboardParityTest 908](../../tests/android/tablet/KeyboardParityTest.java#L908) |

### M22 剪贴板

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M22.1 将新复制的文字同步到 Mac | [DesktopCopySync.java 34–90](../../patches/android.patch#L7219-L7275) | [AppleControlsTest 226](../../tests/android/tablet/AppleControlsTest.java#L226) |
| M22.2 系统粘贴、实体 Command 加 V | [ControlPanel.java 643–714](../../patches/android.patch#L5883-L5954) | [KeyboardParityTest 704](../../tests/android/tablet/KeyboardParityTest.java#L704) |
| M22.3 剪贴板、粘贴本机文字、读远端文字 | [DesktopClipboardEditor.java 43–112](../../patches/android.patch#L7003-L7072) | [DesktopClipboardEditorTest 91](../../tests/android/tablet/DesktopClipboardEditorTest.java#L91) |
| M22.4 剪贴板文字草稿、整段格式 | [DesktopClipboardEditor.java 66–120](../../patches/android.patch#L7026-L7080) | [DesktopClipboardEditorTest 115](../../tests/android/tablet/DesktopClipboardEditorTest.java#L115) |
| M22.5 写入远端剪贴板、复制纯文字到本机、取消 | [DesktopClipboardEditor.java 109–205](../../patches/android.patch#L7069-L7165) | [DesktopClipboardEditorTest 140](../../tests/android/tablet/DesktopClipboardEditorTest.java#L140) |

### M23 语音

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M23.1 语音输入、中文输出 | [SpeechUi.java 31–101](../../patches/android.patch#L37816-L37886) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.2 开始录音 | [SpeechPanel.java 239–329](../../patches/android.patch#L36196-L36286) | [AppleControlsTest 264](../../tests/android/tablet/AppleControlsTest.java#L264) |
| M23.3 结束并识别、取消 | [SpeechPanel.java 180–217](../../patches/android.patch#L36137-L36174) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.4 待确认文字、清空、确认发送 | [SpeechPanel.java 99–164](../../patches/android.patch#L36056-L36121) | [AppleControlsTest 264](../../tests/android/tablet/AppleControlsTest.java#L264) |

### M24 文件位置与目录

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M24.1 文件传输、关闭 | [FileTransferActivity.java 235–274](../../patches/android.patch#L11962-L12001) | [WorkspaceParityTest 1614](../../tests/android/tablet/WorkspaceParityTest.java#L1614) |
| M24.2 文件位置、所有位置、传输目录 | [FileTransferActivity.java 1442–1492](../../patches/android.patch#L13169-L13219) | [WorkspaceParityTest 1810](../../tests/android/tablet/WorkspaceParityTest.java#L1810) |
| M24.3 设备名称、上次传输结果 | [FileTransferActivity.java 265–289](../../patches/android.patch#L11992-L12016) | [WorkspaceParityTest 1530](../../tests/android/tablet/WorkspaceParityTest.java#L1530) |
| M24.4 多选、取消多选、本页全选、取消本页、下载 | [FileTransferActivity.java 1493–1558](../../patches/android.patch#L13220-L13285) | [WorkspaceParityTest 1909](../../tests/android/tablet/WorkspaceParityTest.java#L1909) |
| M24.5 打开旧版传输目录、上传文件、刷新目录、刷新核对、刷新位置 | [FileTransferActivity.java 1528–1576](../../patches/android.patch#L13255-L13303) | [WorkspaceParityTest 1569](../../tests/android/tablet/WorkspaceParityTest.java#L1569) |
| M24.6 上一级、所有位置、路径、只读 | [FileTransferActivity.java 484–525](../../patches/android.patch#L12211-L12252) | [WorkspaceParityTest 1810](../../tests/android/tablet/WorkspaceParityTest.java#L1810) |
| M24.7 位置、文件夹、文件、上一页、下一页 | [FileTransferActivity.java 1608–1675](../../patches/android.patch#L13335-L13402) | [WorkspaceParityTest 1876](../../tests/android/tablet/WorkspaceParityTest.java#L1876) |
| M24.8 兼容文件设备页 | [HandyWorkspace.java 827–942](../../patches/android.patch#L14746-L14861) | [TabletUiTest 1028](../../tests/android/tablet/TabletUiTest.java#L1028) |

### M25 上传、下载与结果

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M25.1 上传文件、核对上传 | [FileTransferActivity.java 798–858](../../patches/android.patch#L12525-L12585) | [WorkspaceParityTest 1569](../../tests/android/tablet/WorkspaceParityTest.java#L1569) |
| M25.2 下载、核对下载、选保存位置 | [FileTransferActivity.java 682–759](../../patches/android.patch#L12409-L12486) | [WorkspaceParityTest 1909](../../tests/android/tablet/WorkspaceParityTest.java#L1909) |
| M25.3 正在上传、正在下载、取消 | [FileTransferActivity.java 1160–1235](../../patches/android.patch#L12887-L12962) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M25.4 待核对、收起提示、刷新核对 | [FileTransferActivity.java 1493–1585](../../patches/android.patch#L13220-L13312) | [WorkspaceParityTest 1530](../../tests/android/tablet/WorkspaceParityTest.java#L1530) |
| M25.5 传输结果、关闭 | [FileTransferActivity.java 970–1002](../../patches/android.patch#L12697-L12729) | [WorkspaceParityTest 1530](../../tests/android/tablet/WorkspaceParityTest.java#L1530) |

### M26 非桌面模式与兼容入口

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M26.1 显示与控制、仅显示 | [OfficeActivity.java 2588–2618](../../patches/android.patch#L24130-L24160) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.2 仅控制、纯文字输入 | [ControlPanel.java 1108–1151](../../patches/android.patch#L6348-L6391) | [AppleControlsTest 187](../../tests/android/tablet/AppleControlsTest.java#L187) |
| M26.3 兼容工具、全屏、工具栏 | [OfficeToolbar.java 256–338](../../patches/android.patch#L29301-L29383) | [SessionChromeParityTest 569](../../tests/android/tablet/SessionChromeParityTest.java#L569) |
| M26.4 兼容快捷键 | [ControlPanel.java 759–816](../../patches/android.patch#L5999-L6056) | [AppleControlsTest 162](../../tests/android/tablet/AppleControlsTest.java#L162) |
| M26.5 触控手势说明 | [SessionOverlay.java 298–315](../../patches/android.patch#L33935-L33952) | [TabletUiTest 890](../../tests/android/tablet/TabletUiTest.java#L890) |
| M26.6 放大画面、调整缩放 | [OfficeActivity.java 1035–1058](../../patches/android.patch#L22577-L22600) | [SessionChromeParityTest 992](../../tests/android/tablet/SessionChromeParityTest.java#L992) |
| M26.7 本机查看 · 单指平移，双指缩放 | [LocalZoomDialog.java 41–79](../../patches/android.patch#L19378-L19416) | [SessionChromeParityTest 197](../../tests/android/tablet/SessionChromeParityTest.java#L197) |
| M26.8 定位光标 | [OfficeCursorOverlay.java 27–45](../../patches/android.patch#L26784-L26802) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.9 缩小、百分比、放大 | [LocalZoomDialog.java 81–100](../../patches/android.patch#L19418-L19437) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.10 还原 | [LocalZoomDialog.java 92–109](../../patches/android.patch#L19429-L19446) | [SessionChromeParityTest 166](../../tests/android/tablet/SessionChromeParityTest.java#L166) |
| M26.11 完成 | [LocalZoomDialog.java 97–166](../../patches/android.patch#L19434-L19503) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.12 本机平移与捏合 | [LocalZoomDialog.java 202–255](../../patches/android.patch#L19539-L19592) | [SessionChromeParityTest 300](../../tests/android/tablet/SessionChromeParityTest.java#L300) |
| M26.13 进入兼容工具 | [OfficeToolbar.java 235–267](../../patches/android.patch#L29280-L29312) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.14 窄屏兼容栏 | [OfficeCompactTools.java 140–228](../../patches/android.patch#L24904-L24992) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.15 画面与输入 | [OfficeCompactTools.java 288–348](../../patches/android.patch#L25052-L25112) | [SessionChromeParityTest 861](../../tests/android/tablet/SessionChromeParityTest.java#L861) |
| M26.16 鼠标、触控和光标 | [OfficeCursorOverlay.java 98–118](../../patches/android.patch#L26855-L26875) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.17 旧触控板与体感 | [OfficeCompactTools.java 127–138](../../patches/android.patch#L24891-L24902) | [SessionChromeParityTest 900](../../tests/android/tablet/SessionChromeParityTest.java#L900) |
| M26.18 连接统计 | [OfficeCompactTools.java 180–228](../../patches/android.patch#L24944-L24992) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.19 统计明细 | [OfficeCompactTools.java 372–409](../../patches/android.patch#L25136-L25173) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.20 旧平板竖屏操作区 | [OfficeToolbar.java 338–380](../../patches/android.patch#L29383-L29425) | [SessionChromeParityTest 722](../../tests/android/tablet/SessionChromeParityTest.java#L722) |

### M27 设备页会话标签

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M27.1 会话标签栏 | [HandyWorkspace.java 718–788](../../patches/android.patch#L14637-L14707) | [WorkspaceParityTest 1009](../../tests/android/tablet/WorkspaceParityTest.java#L1009) |
| M27.2 设备 | [HandyWorkspace.java 724–741](../../patches/android.patch#L14643-L14660) | [WorkspaceParityTest 1009](../../tests/android/tablet/WorkspaceParityTest.java#L1009) |
| M27.3 标签顺序与滚动 | [HandyWorkspace.java 742–762](../../patches/android.patch#L14661-L14681) | [WorkspaceParityTest 779](../../tests/android/tablet/WorkspaceParityTest.java#L779) |
| M27.4 会话名称 | [OfficeSessionMenu.java 62–80](../../patches/android.patch#L28414-L28432) | [WorkspaceParityTest 1009](../../tests/android/tablet/WorkspaceParityTest.java#L1009) |
| M27.5 关闭单台 | [HandyWorkspace.java 766–779](../../patches/android.patch#L14685-L14698) | [WorkspaceParityTest 1124](../../tests/android/tablet/WorkspaceParityTest.java#L1124) |
| M27.6 添加电脑 | [HandyWorkspace.java 781–788](../../patches/android.patch#L14700-L14707) | [WorkspaceParityTest 816](../../tests/android/tablet/WorkspaceParityTest.java#L816) |
| M27.7 切回桌面、仅显示 | [HandyWorkspace.java 1929–1946](../../patches/android.patch#L15848-L15865) | [WorkspaceParityTest 1192](../../tests/android/tablet/WorkspaceParityTest.java#L1192) |
| M27.8 后台、恢复 | [OfficeSessions.java 128–154](../../patches/android.patch#L28748-L28774) | [WorkspaceParityTest 887](../../tests/android/tablet/WorkspaceParityTest.java#L887) |
| M27.9 恢复失败、返回 | [HandyWorkspace.java 72–143](../../patches/android.patch#L13991-L14062) | [WorkspaceParityTest 947](../../tests/android/tablet/WorkspaceParityTest.java#L947) |
