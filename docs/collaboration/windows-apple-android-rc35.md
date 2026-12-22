# Android RC 35 对照 Apple 移动 92

本轮采用 [Apple 92 开发稿](https://github.com/CroissanTTs/handy/blob/aa71602a908ce88a3be6e69f88c39ba4ef5dde9c/docs/collaboration/handy-design-v2.md#92-的已知设备和输入)、[移动端逐控件表](https://github.com/CroissanTTs/handy/blob/aa71602a908ce88a3be6e69f88c39ba4ef5dde9c/docs/collaboration/handy-design-v2-controls.md)和[移动源码](https://github.com/CroissanTTs/handy/tree/d90995152475a441953cc09c04cabd6f8573b415)。这里的 92 指 Apple 侧开发中的设计版本。旧截图与新说明不一致时按最新交互说明核对。

[Android 核对表](android-v2-controls.json)覆盖 27 组 175 项，138 项按共用设计实现，37 项保留系统、协议或功能扩展差异。每项记录都有依据。Android 使用本地矢量图形，系统输入法、授权面板、字体和第三方识别服务仍由平台提供。

## A-065 的六处改动

| 编号 | 行为 | 边界与验证 |
| --- | --- | --- |
| **M02.2** | 全部设备、已配对、已固定 | 分组和搜索不影响刷新范围。新设备从「添加电脑 → 查找附近电脑」发现。 |
| **M02.3** | 原位刷新与进度环 | 合并重复点按。已连接项沿用会话状态。普通串流复用匹配证书的轮询，Handy PC 经独立状态通道查询。关闭添加页停止本次查找。 |
| **M02.4** | 不支持查询 | 已绑定目标通过证书、主机身份和问候随机数核对，确实未选择已提供的状态通道时才显示。保持连接入口，120 秒后自动再查，手动刷新可提前。系统无法协商时仍为状态未知。 |
| **M18.2** | 单色主回车 | 主键盘和试按共用折返矢量，颜色跟随键帽。英文布局与自定义文字不被替换。 |
| **M23.1** | 本机语音模型可用性 | 录音或识别中固定输出设置。缺少离线包时提示系统听写或键盘输入，不启动缺包的本机 Whisper。 |
| **M26.5** | 双指手势起步 | 共同方向与指距共同判定，保留首段滚动与原始定位。明确捏合后只改变本机画面。见[轨迹测试](../../tests/java/TrackpadInputTest.java#L121)。 |

## 接收端与剪贴板

[旧版及常规接收端验证](../../tests/test_android_release.py)覆盖无状态通道但问候合法、非法问候、证书变化、正常空闲和控制中。旧版模拟连接在问候后直接关闭，不发送配对证明、桌面请求或接管命令。Windows RC 23 可继续尝试连接，RC 24 起的常规接收按主机回包显示。未在实体 RC 23 或 iPad 上重复该测试。

[短文字提案](https://github.com/CroissanTTs/handy/blob/aa71602a908ce88a3be6e69f88c39ba4ef5dde9c/docs/collaboration/apple-windows-controls.md#小段文字写入提案)适合先由 Apple 两端联调。Windows RC 31 和 Android RC 35 保持原独立 `clipboard-v1`。当模拟 Mac 另外声明 `clipboard-input-v1` 时，[Android](../../tests/test_android_paste_confirmed.py) 和 [Windows](../../tests/test_pc_clipboard_shortcuts.py) 仍只开一次剪贴板通道，收到确认前不会粘贴，且不会发送 `clipboard_write`。本轮没有启用新协议或扩大权限。

建议在两端共同支持时采用以下约束。

- 仅正式配对的活跃主桌面，现有 `input` 授权和 `input-v1`、`clipboard-v1`、`clipboard-input-v1` 三项能力同时存在，独立输入已绑定且就绪。逐次核对同一设备、会话、权限、前台与锁屏状态，排除临时、仅显示、仅控制、暂停和后台保留。现有剪贴板操作互斥。
- 对原文 UTF-8 计 4,096 字节上限，另对转义后的实际 JSON 计 8,192 字节上限。拒绝空串、NUL、无效编码、额外字段和重复键，保留空格、连续换行与 Unicode。格式、附件、读取和超限消息继续走专用通道，在发送前决定路径。Windows 和 Android 现有纯文本通道仍各自检查原文和序列化后长度。
- 同时只等一个 UUID。以相同输入通道及会话代次核实 `clipboard_result`，仅同版本显式粘贴在确认 `ok` 后发一次快捷键。自动同步不触发按键。已发送的请求超时、取消、拒绝、失焦、断开或收到不匹配回包时不重试，不换通道重发，丢弃迟到结果。状态统计不记录正文。

## 验证范围

[测试说明](../../tests/android/README.md)包含本轮入口。API 21、28、34、35 共 269 项 Android 模拟界面测试通过。两轮 344 张渲染图逐张一致。334 个界面状态中检查了 7,762 个可操作控件样本和 4,184 个文字样本。76 个键盘开合按钮均有图标，操作区最小宽高均为 44 dp。另有 49 项触控轨迹和 77 项两端剪贴板回归。模拟数据不包含用户设备、输入或剪贴板。真实键盘、旋转、相机、文件选择器和网络刷新体验仍需实机验收。

安装包从已验证的补丁树构建。与 RC 34 比对，调试证书、应用标识、权限、四种 ABI、13 个原生库以及 120 个已有 Handy 图形资源均一致。增加 1 个回车矢量。Android 版本号 74，最低 API 21。

## Mac 端复核

[Apple 92 检查补丁](../../patches/apple-92-android-rc35-checks.patch)仅修改两份检查脚本，基于 Apple `aa71602`。先在临时检出中核对是否已支持本版。需要时单独应用，保留 RC 34 的历史快照。核查时 Git 本地需有 Android `b2a567828ae8d4a9b1401ffe72991a63e16eda7a` 及引用的 Apple 历史。

- `python3 scripts/check-handy-mobile-controls.py --android-rc35` 应报告 27 组 175 项，共用 138、平台差异 37、待核 0。与此版设计对照时控件行和原图均无变化。可以另跑 `--android-rc34` 检查前一版基线。
- `python3 scripts/check-android-mac-lock.py --rc35 --provider "$PROVIDER"` 需要 Mac、Xcode、JDK 21 和锁定的 bcprov 1.85.2。另以 `--policy auto --video-rows` 和 `--policy video --video-rows` 复核奇数宽画面。
- Windows 端已验证两版对照、20 个传输类的内容和 Java 编译。相对 RC 34 有变化的传输类为 `DesktopPresence` 和 `OfficeChannel`。Swift 端收发和 Apple 实机体验需在 Mac 侧确认。

## 逐项定位

下表对应此版本的源码补丁和同页测试。部分控件共用测试场景。用 `python -B -m pytest -q tests/test_android_v2_controls.py` 检查名称及行号。本地有 Apple 分支时可用 `python -X utf8 -IB scripts/check_mobile_design.py --apple aa71602a908ce88a3be6e69f88c39ba4ef5dde9c` 比对设计表与关联源码。

### M01 我的电脑

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M01.1 我的电脑、设置 | [HandyWorkspace.java 906–978](../../patches/android.patch#L15020-L15092) | [WorkspaceParityTest 262](../../tests/android/tablet/WorkspaceParityTest.java#L262) |
| M01.2 电脑行 | [HandyWorkspace.java 1402–1491](../../patches/android.patch#L15516-L15605) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M01.3 共享发现 · 未配对 | [HandyWorkspace.java 1151–1191](../../patches/android.patch#L15265-L15305) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |
| M01.4 还没有电脑、没有符合条件的电脑 | [HandyWorkspace.java 1102–1150](../../patches/android.patch#L15216-L15264) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M01.5 添加电脑 | [HandyWorkspace.java 996–1027](../../patches/android.patch#L15110-L15141) | [WorkspaceParityTest 461](../../tests/android/tablet/WorkspaceParityTest.java#L461) |

### M02 设备状态、搜索与筛选

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M02.1 搜索电脑、清除搜索 | [HandyWorkspace.java 929–969](../../patches/android.patch#L15043-L15083) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M02.2 筛选设备 | [HandyWorkspace.java 1999–2007](../../patches/android.patch#L16113-L16121) | [WorkspaceParityTest 383](../../tests/android/tablet/WorkspaceParityTest.java#L383) |
| M02.3 刷新已知设备状态 | [HandyWorkspace.java 382–450](../../patches/android.patch#L14496-L14564) | [WorkspaceParityTest 383](../../tests/android/tablet/WorkspaceParityTest.java#L383) |
| M02.4 设备状态 | [DesktopPresence.java 147–184](../../patches/android.patch#L8596-L8633) | [WorkspaceParityTest 334](../../tests/android/tablet/WorkspaceParityTest.java#L334) |
| M02.5 受限与身份异常 | [DesktopPresence.java 50–93](../../patches/android.patch#L8499-L8542) | [DesktopPresenceUiTest 143](../../tests/android/tablet/DesktopPresenceUiTest.java#L143) |

### M03 详情与设备选项

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M03.1 我的电脑、返回、设备详情 | [HandyWorkspace.java 1036–1064](../../patches/android.patch#L15150-L15178) | [WorkspaceParityTest 244](../../tests/android/tablet/WorkspaceParityTest.java#L244) |
| M03.2 固定这台电脑、取消固定 | [HandyWorkspace.java 1065–1074](../../patches/android.patch#L15179-L15188) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M03.3 设备选项 | [HandyWorkspace.java 1065–1100](../../patches/android.patch#L15179-L15214) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M03.4 设备预览、名称和状态 | [HandyWorkspace.java 1286–1339](../../patches/android.patch#L15400-L15453) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M03.5 连接桌面、切回桌面 | [HandyWorkspace.java 1340–1360](../../patches/android.patch#L15454-L15474) | [WorkspaceParityTest 1320](../../tests/android/tablet/WorkspaceParityTest.java#L1320) |
| M03.6 鼠标与键盘、文件传输 | [HandyWorkspace.java 1361–1374](../../patches/android.patch#L15475-L15488) | [TabletUiTest 1068](../../tests/android/tablet/TabletUiTest.java#L1068) |
| M03.7 画面、修改名称、本机备注、共享发现 | [HandyWorkspace.java 1564–1584](../../patches/android.patch#L15678-L15698) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M03.8 连接方式、邀请与诊断、重新授权、移除配对 | [HandyWorkspace.java 1584–1619](../../patches/android.patch#L15698-L15733) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |

### M04 添加电脑与扫描

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M04.1 取消、添加电脑 | [HandyWorkspace.java 1770–1817](../../patches/android.patch#L15884-L15931) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.2 输入电脑地址、继续 | [HandyWorkspace.java 1773–1804](../../patches/android.patch#L15887-L15918) | [WorkspaceParityTest 461](../../tests/android/tablet/WorkspaceParityTest.java#L461) |
| M04.3 扫描电脑上的二维码、停止扫描 | [QrScannerActivity.java 36–86](../../patches/android.patch#L33351-L33401) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.4 查找附近电脑、停止查找 | [HandyWorkspace.java 1963–1987](../../patches/android.patch#L16077-L16101) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.5 使用邀请链接、核对链接 | [HandyWorkspace.java 1880–1952](../../patches/android.patch#L15994-L16066) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M04.6 核对被控电脑、使用此地址、重新选择 | [HandyWorkspace.java 1893–1935](../../patches/android.patch#L16007-L16049) | [WorkspaceParityTest 1586](../../tests/android/tablet/WorkspaceParityTest.java#L1586) |

### M05 改名、备注、共享发现

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M05.1 取消、本机名称或修改设备名称、保存 | [DeviceNameEditor.java 32–139](../../patches/android.patch#L9522-L9629) | [WorkspaceParityTest 599](../../tests/android/tablet/WorkspaceParityTest.java#L599) |
| M05.2 本机备注、修改本机代号 | [DeviceNameEditor.java 28–76](../../patches/android.patch#L9518-L9566) | [WorkspaceParityTest 599](../../tests/android/tablet/WorkspaceParityTest.java#L599) |
| M05.3 共享发现 | [DeviceNameEditor.java 141–167](../../patches/android.patch#L9631-L9657) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |
| M05.4 共享发现 · 未配对、已核对地址 | [HandyWorkspace.java 1192–1258](../../patches/android.patch#L15306-L15372) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |

### M06 连接方式、邀请与诊断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M06.1 连接方式、优先直连 | [HandyWorkspace.java 1740–1754](../../patches/android.patch#L15854-L15868) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M06.2 临时邀请、本次用途 | [PcPairActivity.java 176–228](../../patches/android.patch#L31823-L31875) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M06.3 本次核对安全码、机主已指定这台设备 | [PcPairActivity.java 185–254](../../patches/android.patch#L31832-L31901) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M06.4 联调与诊断 | [HandyWorkspace.java 1627–1680](../../patches/android.patch#L15741-L15794) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |
| M06.5 本次连接诊断 | [ConnectionCheck.java 21–91](../../patches/android.patch#L4891-L4961) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |

### M07 记忆画面与恢复授权

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M07.1 取消、画面、保存 | [PictureSettings.java 186–214](../../patches/android.patch#L33229-L33257) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.2 画面策略、桌面分辨率 | [PictureSettings.java 123–142](../../patches/android.patch#L33166-L33185) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.3 更多设置、远程画面刷新率 | [PictureSettings.java 143–192](../../patches/android.patch#L33186-L33235) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.4 重新授权 | [HandyWorkspace.java 1681–1738](../../patches/android.patch#L15795-L15852) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.5 移除这台电脑的配对、确认移除、取消 | [PcPairActivity.java 688–741](../../patches/android.patch#L32335-L32388) | [WorkspaceParityTest 687](../../tests/android/tablet/WorkspaceParityTest.java#L687) |

### M08 设置首页与画质

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M08.1 设置、完成 | [WorkspaceTools.java 40–84](../../patches/android.patch#L41883-L41927) | [WorkspaceParityTest 485](../../tests/android/tablet/WorkspaceParityTest.java#L485) |
| M08.2 本机名称、短暂断线后自动重连、界面外观 | [WorkspaceTools.java 185–193](../../patches/android.patch#L42028-L42036) | [AppleControlsTest 391](../../tests/android/tablet/AppleControlsTest.java#L391) |
| M08.3 画质与流量 | [StreamProfiles.java 54–148](../../patches/android.patch#L38737-L38831) | [WorkspaceParityTest 527](../../tests/android/tablet/WorkspaceParityTest.java#L527) |
| M08.4 工作模式 | [WorkspaceTools.java 267–289](../../patches/android.patch#L42110-L42132) | [AppleControlsTest 87](../../tests/android/tablet/AppleControlsTest.java#L87) |
| M08.5 共享剪贴板 | [WorkspaceTools.java 199–202](../../patches/android.patch#L42042-L42045) | [WorkspaceParityTest 558](../../tests/android/tablet/WorkspaceParityTest.java#L558) |
| M08.6 双指滚动、键盘打开时允许操作桌面 | [WorkspaceTools.java 203–207](../../patches/android.patch#L42046-L42050) | [TabletUiTest 515](../../tests/android/tablet/TabletUiTest.java#L515) |
| M08.7 快捷键设置、快捷操作、虚拟键盘、外接键盘 | [WorkspaceTools.java 208–213](../../patches/android.patch#L42051-L42056) | [DesktopKeyboardTest 1083](../../tests/android/tablet/DesktopKeyboardTest.java#L1083) |
| M08.8 关于、Handy | [WorkspaceTools.java 214–224](../../patches/android.patch#L42057-L42067) | [WorkspaceParityTest 485](../../tests/android/tablet/WorkspaceParityTest.java#L485) |

### M09 配对与首帧

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M09.1 正在连接桌面、正在连接电脑、正在连接文件 | [ConnectionScreen.java 43–161](../../patches/android.patch#L5055-L5173) | [SessionChromeParityTest 1537](../../tests/android/tablet/SessionChromeParityTest.java#L1537) |
| M09.2 核对安全码 | [PcPairActivity.java 535–592](../../patches/android.patch#L32182-L32239) | [WorkspaceParityTest 1379](../../tests/android/tablet/WorkspaceParityTest.java#L1379) |
| M09.3 取消 | [ConnectionScreen.java 92–155](../../patches/android.patch#L5104-L5167) | [SessionChromeParityTest 1537](../../tests/android/tablet/SessionChromeParityTest.java#L1537) |
| M09.4 首帧、正在等待新画面 | [OfficeActivity.java 1689–1720](../../patches/android.patch#L23523-L23554) | [SessionChromeParityTest 1537](../../tests/android/tablet/SessionChromeParityTest.java#L1537) |

### M10 使用中与中断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M10.1 设备使用中 | [DesktopAlerts.java 31–104](../../patches/android.patch#L7024-L7097) | [AppleControlsTest 314](../../tests/android/tablet/AppleControlsTest.java#L314) |
| M10.2 正在核对、占用原因 | [DesktopReleaseDialog.java 37–87](../../patches/android.patch#L8819-L8869) | [SessionChromeParityTest 1445](../../tests/android/tablet/SessionChromeParityTest.java#L1445) |
| M10.3 返回、断开并连接 | [DesktopAlerts.java 92–128](../../patches/android.patch#L7085-L7121) | [SessionChromeParityTest 1485](../../tests/android/tablet/SessionChromeParityTest.java#L1485) |
| M10.4 连接中断、返回、重新连接 | [HandyWorkspace.java 93–152](../../patches/android.patch#L14207-L14266) | [WorkspaceParityTest 1015](../../tests/android/tablet/WorkspaceParityTest.java#L1015) |

### M11 恢复与切机

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M11.1 正在恢复桌面、取消 | [ConnectionScreen.java 187–227](../../patches/android.patch#L5199-L5239) | [SessionChromeParityTest 1537](../../tests/android/tablet/SessionChromeParityTest.java#L1537) |
| M11.2 切换电脑、完成 | [OfficeSessionMenu.java 81–122](../../patches/android.patch#L28726-L28767) | [SessionChromeParityTest 1975](../../tests/android/tablet/SessionChromeParityTest.java#L1975) |
| M11.3 电脑行 | [OfficeSessionMenu.java 123–170](../../patches/android.patch#L28768-L28815) | [SessionChromeParityTest 2013](../../tests/android/tablet/SessionChromeParityTest.java#L2013) |
| M11.4 连接另一台电脑 | [OfficeSessionMenu.java 171–198](../../patches/android.patch#L28816-L28843) | [SessionChromeParityTest 2013](../../tests/android/tablet/SessionChromeParityTest.java#L2013) |
| M11.5 受限空间、仅显示 | [OfficeSessionMenu.java 81–160](../../patches/android.patch#L28726-L28805) | [SessionChromeParityTest 1975](../../tests/android/tablet/SessionChromeParityTest.java#L1975) |

### M12 沉浸桌面与浮动侧栏

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M12.1 全屏桌面 | [OfficeToolbar.java 256–337](../../patches/android.patch#L29594-L29675) | [TabletUiTest 132](../../tests/android/tablet/TabletUiTest.java#L132) |
| M12.2 信号、切换电脑 | [TabletSessionTools.java 63–151](../../patches/android.patch#L38962-L39050) | [SessionChromeParityTest 1092](../../tests/android/tablet/SessionChromeParityTest.java#L1092) |
| M12.3 展开工具栏 | [TabletSessionTools.java 267–292](../../patches/android.patch#L39166-L39191) | [SessionChromeParityTest 1092](../../tests/android/tablet/SessionChromeParityTest.java#L1092) |
| M12.4 断开连接 | [TabletSessionTools.java 249–266](../../patches/android.patch#L39148-L39165) | [SessionChromeParityTest 1144](../../tests/android/tablet/SessionChromeParityTest.java#L1144) |
| M12.5 画面 | [TabletSessionTools.java 402–470](../../patches/android.patch#L39301-L39369) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |
| M12.6 鼠标 | [TabletSessionTools.java 686–728](../../patches/android.patch#L39585-L39627) | [SessionChromeParityTest 1237](../../tests/android/tablet/SessionChromeParityTest.java#L1237) |
| M12.7 输入 | [TabletSessionTools.java 98–139](../../patches/android.patch#L38997-L39038) | [TabletUiTest 607](../../tests/android/tablet/TabletUiTest.java#L607) |
| M12.8 外接键盘入口 | [TabletSessionTools.java 110–151](../../patches/android.patch#L39009-L39050) | [SessionChromeParityTest 1795](../../tests/android/tablet/SessionChromeParityTest.java#L1795) |
| M12.9 收起 | [TabletSessionTools.java 322–347](../../patches/android.patch#L39221-L39246) | [SessionChromeParityTest 1092](../../tests/android/tablet/SessionChromeParityTest.java#L1092) |

### M13 信号与详细诊断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M13.1 连接状态 | [DesktopTiming.java 13–52](../../patches/android.patch#L8926-L8965) | [TabletUiTest 315](../../tests/android/tablet/TabletUiTest.java#L315) |
| M13.2 连接状态、详细诊断、关闭 | [TabletSessionTools.java 779–856](../../patches/android.patch#L39678-L39755) | [SessionChromeParityTest 1358](../../tests/android/tablet/SessionChromeParityTest.java#L1358) |
| M13.3 TCP 往返、下载、接收帧率 | [TabletSessionTools.java 763–793](../../patches/android.patch#L39662-L39692) | [SessionChromeParityTest 1358](../../tests/android/tablet/SessionChromeParityTest.java#L1358) |
| M13.4 详细诊断内容 | [TabletSessionTools.java 916–953](../../patches/android.patch#L39815-L39852) | [SessionChromeParityTest 1422](../../tests/android/tablet/SessionChromeParityTest.java#L1422) |

### M14 画面、分辨率

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M14.1 画面、关闭面板 | [TabletSessionTools.java 402–482](../../patches/android.patch#L39301-L39381) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |
| M14.2 办公优先、自动均衡、视频优先 | [TabletSessionTools.java 609–662](../../patches/android.patch#L39508-L39561) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |
| M14.3 接收画面、调整分辨率 | [TabletSessionTools.java 609–663](../../patches/android.patch#L39508-L39562) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |
| M14.4 还原画面 | [OfficeActivity.java 1005–1034](../../patches/android.patch#L22839-L22868) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |
| M14.5 分辨率、返回画面 | [OfficeActivity.java 1088–1136](../../patches/android.patch#L22922-L22970) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |

### M15 鼠标、触控与拖拽

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M15.1 鼠标与触控 | [TabletSessionTools.java 452–504](../../patches/android.patch#L39351-L39403) | [SessionChromeParityTest 1237](../../tests/android/tablet/SessionChromeParityTest.java#L1237) |
| M15.2 使用鼠标、使用触控 | [TabletSessionTools.java 664–711](../../patches/android.patch#L39563-L39610) | [SessionChromeParityTest 1237](../../tests/android/tablet/SessionChromeParityTest.java#L1237) |
| M15.3 悬停、显示鼠标 | [OfficeActivity.java 1266–1303](../../patches/android.patch#L23100-L23137) | [SessionChromeParityTest 1237](../../tests/android/tablet/SessionChromeParityTest.java#L1237) |
| M15.4 光标大小 | [OfficeDesktopView.java 453–488](../../patches/android.patch#L27634-L27669) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M15.5 移动、缩放与拖拽中 | [DragBadge.java 32–119](../../patches/android.patch#L10530-L10617) | [SessionChromeParityTest 1614](../../tests/android/tablet/SessionChromeParityTest.java#L1614) |

### M16 系统输入与功能栏

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M16.1 点输入 | [InputDock.java 572–594](../../patches/android.patch#L16922-L16944) | [KeyboardParityTest 231](../../tests/android/tablet/KeyboardParityTest.java#L231) |
| M16.2 已保存快捷键 | [InputDock.java 503–542](../../patches/android.patch#L16853-L16892) | [KeyboardParityTest 333](../../tests/android/tablet/KeyboardParityTest.java#L333) |
| M16.3 快捷键设置 | [InputDock.java 147–155](../../patches/android.patch#L16497-L16505) | [KeyboardParityTest 675](../../tests/android/tablet/KeyboardParityTest.java#L675) |
| M16.4 打开电脑键盘、收起电脑键盘 | [InputDock.java 718–733](../../patches/android.patch#L17068-L17083) | [KeyboardParityTest 496](../../tests/android/tablet/KeyboardParityTest.java#L496) |
| M16.5 语音输入 | [InputDock.java 156–166](../../patches/android.patch#L16506-L16516) | [KeyboardParityTest 333](../../tests/android/tablet/KeyboardParityTest.java#L333) |
| M16.6 收起键盘、弹出键盘 | [InputDock.java 721–733](../../patches/android.patch#L17071-L17083) | [KeyboardParityTest 166](../../tests/android/tablet/KeyboardParityTest.java#L166) |
| M16.7 收起功能栏、展开功能栏 | [InputDock.java 168–186](../../patches/android.patch#L16518-L16536) | [KeyboardParityTest 333](../../tests/android/tablet/KeyboardParityTest.java#L333) |
| M16.8 系统粘贴、回车、退格 | [ControlPanel.java 685–712](../../patches/android.patch#L6111-L6138) | [KeyboardParityTest 704](../../tests/android/tablet/KeyboardParityTest.java#L704) |

### M17 电脑键盘

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M17.1 电脑键盘 | [DesktopKeyboard.java 77–96](../../patches/android.patch#L7832-L7851) | [TabletUiTest 542](../../tests/android/tablet/TabletUiTest.java#L542) |
| M17.2 主键盘、导航与数字 | [DesktopKeyboard.java 337–353](../../patches/android.patch#L8092-L8108) | [KeyboardParityTest 496](../../tests/android/tablet/KeyboardParityTest.java#L496) |
| M17.3 功能与数字、数字与菜单、104 键 | [DesktopKeyboard.java 257–278](../../patches/android.patch#L8012-L8033) | [DesktopKeyboardTest 267](../../tests/android/tablet/DesktopKeyboardTest.java#L267) |
| M17.4 配列与配色 | [DesktopKeyboard.java 169–225](../../patches/android.patch#L7924-L7980) | [KeyboardParityTest 496](../../tests/android/tablet/KeyboardParityTest.java#L496) |
| M17.5 取消、单独发送 | [DesktopKeyboard.java 317–328](../../patches/android.patch#L8072-L8083) | [KeyboardParityTest 961](../../tests/android/tablet/KeyboardParityTest.java#L961) |
| M17.6 粘贴本机文字、剪贴板 | [DesktopKeyboard.java 112–165](../../patches/android.patch#L7867-L7920) | [KeyboardParityTest 554](../../tests/android/tablet/KeyboardParityTest.java#L554) |
| M17.7 键帽 | [DesktopKeyboard.java 365–387](../../patches/android.patch#L8120-L8142) | [DesktopKeyboardTest 528](../../tests/android/tablet/DesktopKeyboardTest.java#L528) |

### M18 键盘外观与键帽

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M18.1 虚拟键盘、配列与配色 | [KeyboardSettings.java 57–134](../../patches/android.patch#L17505-L17582) | [DesktopKeyboardTest 1083](../../tests/android/tablet/DesktopKeyboardTest.java#L1083) |
| M18.2 平台、试按 | [DesktopKeyCap.java 164–182](../../patches/android.patch#L7639-L7657) | [DesktopKeyboardTest 1144](../../tests/android/tablet/DesktopKeyboardTest.java#L1144) |
| M18.3 键盘地区 | [KeyboardSettings.java 418–447](../../patches/android.patch#L17866-L17895) | [DesktopKeyboardTest 693](../../tests/android/tablet/DesktopKeyboardTest.java#L693) |
| M18.4 键盘配列 | [KeyboardSettings.java 406–417](../../patches/android.patch#L17854-L17865) | [DesktopKeyboardTest 624](../../tests/android/tablet/DesktopKeyboardTest.java#L624) |
| M18.5 按键下沉特效 | [KeyboardSettings.java 136–159](../../patches/android.patch#L17584-L17607) | [DesktopKeyboardTest 1024](../../tests/android/tablet/DesktopKeyboardTest.java#L1024) |
| M18.6 MacBook Neo、MacBook Air、MacBook Pro | [KeyboardSettings.java 448–492](../../patches/android.patch#L17896-L17940) | [DesktopKeyboardTest 960](../../tests/android/tablet/DesktopKeyboardTest.java#L960) |
| M18.7 键盘配色 | [KeyboardSettings.java 456–517](../../patches/android.patch#L17904-L17965) | [DesktopKeyboardTest 960](../../tests/android/tablet/DesktopKeyboardTest.java#L960) |
| M18.8 键帽文字、Shift 键、自定义键帽文字 | [KeyboardSettings.java 564–644](../../patches/android.patch#L18012-L18092) | [DesktopKeyboardTest 693](../../tests/android/tablet/DesktopKeyboardTest.java#L693) |

### M19 快捷键编辑

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M19.1 快捷键设置、取消、保存 | [ShortcutList.java 196–239](../../patches/android.patch#L35346-L35389) | [TabletUiTest 855](../../tests/android/tablet/TabletUiTest.java#L855) |
| M19.2 系统切换、暂无快捷键 | [ShortcutList.java 202–302](../../patches/android.patch#L35352-L35452) | [TabletUiTest 834](../../tests/android/tablet/TabletUiTest.java#L834) |
| M19.3 快捷键列表、删除 | [ShortcutList.java 303–350](../../patches/android.patch#L35453-L35500) | [TabletUiTest 855](../../tests/android/tablet/TabletUiTest.java#L855) |
| M19.4 添加快捷键 | [ShortcutList.java 273–303](../../patches/android.patch#L35423-L35453) | [TabletUiTest 855](../../tests/android/tablet/TabletUiTest.java#L855) |
| M19.5 添加快捷键、编辑快捷键、返回、完成 | [ShortcutList.java 362–414](../../patches/android.patch#L35512-L35564) | [KeyboardParityTest 765](../../tests/android/tablet/KeyboardParityTest.java#L765) |
| M19.6 名称（选填）、收起键盘 | [ComboEditor.java 51–152](../../patches/android.patch#L4027-L4128) | [KeyboardParityTest 765](../../tests/android/tablet/KeyboardParityTest.java#L765) |
| M19.7 选择按键、清空、修饰键 | [ShortcutKeyboard.java 51–111](../../patches/android.patch#L34707-L34767) | [KeyboardParityTest 302](../../tests/android/tablet/KeyboardParityTest.java#L302) |
| M19.8 按键分组 | [ShortcutKeyboard.java 193–271](../../patches/android.patch#L34849-L34927) | [KeyboardParityTest 745](../../tests/android/tablet/KeyboardParityTest.java#L745) |
| M19.9 删除快捷键 | [ShortcutList.java 257–285](../../patches/android.patch#L35407-L35435) | [KeyboardParityTest 933](../../tests/android/tablet/KeyboardParityTest.java#L933) |

### M20 外接键盘

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M20.1 按被控电脑设置键位 | [PhysicalKeyEditor.java 261–298](../../patches/android.patch#L32874-L32911) | [SessionChromeParityTest 1712](../../tests/android/tablet/SessionChromeParityTest.java#L1712) |
| M20.2 取消、自定义键位、保存 | [PhysicalKeyEditor.java 205–228](../../patches/android.patch#L32818-L32841) | [SessionChromeParityTest 1712](../../tests/android/tablet/SessionChromeParityTest.java#L1712) |
| M20.3 选择预设、修饰键 | [PhysicalKeyEditor.java 318–368](../../patches/android.patch#L32931-L32981) | [SessionChromeParityTest 1655](../../tests/android/tablet/SessionChromeParityTest.java#L1655) |
| M20.4 普通键、添加普通键、恢复默认 | [PhysicalKeyEditor.java 318–383](../../patches/android.patch#L32931-L32996) | [SessionChromeParityTest 1712](../../tests/android/tablet/SessionChromeParityTest.java#L1712) |
| M20.5 在桌面显示外接键盘开关 | [PhysicalKeyEditor.java 269–306](../../patches/android.patch#L32882-L32919) | [SessionChromeParityTest 1795](../../tests/android/tablet/SessionChromeParityTest.java#L1795) |
| M20.6 外接键、转发中 | [ExternalKeys.java 37–118](../../patches/android.patch#L10667-L10748) | [SessionChromeParityTest 1795](../../tests/android/tablet/SessionChromeParityTest.java#L1795) |

### M21 组合与快捷操作

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M21.1 快捷操作、我的组合、新建组合 | [ComboEditor.java 323–420](../../patches/android.patch#L4299-L4396) | [KeyboardParityTest 871](../../tests/android/tablet/KeyboardParityTest.java#L871) |
| M21.2 名称与步骤 | [ComboEditor.java 350–449](../../patches/android.patch#L4326-L4425) | [KeyboardParityTest 830](../../tests/android/tablet/KeyboardParityTest.java#L830) |
| M21.3 保存、删除 | [ComboEditor.java 617–673](../../patches/android.patch#L4593-L4649) | [KeyboardParityTest 933](../../tests/android/tablet/KeyboardParityTest.java#L933) |
| M21.4 操作类型、执行、停止 | [SessionActions.java 25–74](../../patches/android.patch#L33727-L33776) | [KeyboardParityTest 908](../../tests/android/tablet/KeyboardParityTest.java#L908) |

### M22 剪贴板

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M22.1 将新复制的文字同步到 Mac | [DesktopCopySync.java 34–90](../../patches/android.patch#L7405-L7461) | [AppleControlsTest 241](../../tests/android/tablet/AppleControlsTest.java#L241) |
| M22.2 系统粘贴、实体 Command 加 V | [ControlPanel.java 643–714](../../patches/android.patch#L6069-L6140) | [KeyboardParityTest 704](../../tests/android/tablet/KeyboardParityTest.java#L704) |
| M22.3 剪贴板、粘贴本机文字、读远端文字 | [DesktopClipboardEditor.java 43–112](../../patches/android.patch#L7189-L7258) | [DesktopClipboardEditorTest 91](../../tests/android/tablet/DesktopClipboardEditorTest.java#L91) |
| M22.4 剪贴板文字草稿、整段格式 | [DesktopClipboardEditor.java 66–120](../../patches/android.patch#L7212-L7266) | [DesktopClipboardEditorTest 115](../../tests/android/tablet/DesktopClipboardEditorTest.java#L115) |
| M22.5 写入远端剪贴板、复制纯文字到本机、取消 | [DesktopClipboardEditor.java 109–205](../../patches/android.patch#L7255-L7351) | [DesktopClipboardEditorTest 140](../../tests/android/tablet/DesktopClipboardEditorTest.java#L140) |

### M23 语音

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M23.1 语音输入、中文输出 | [SpeechUi.java 79–145](../../patches/android.patch#L38157-L38223) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.2 开始录音 | [SpeechPanel.java 239–329](../../patches/android.patch#L36489-L36579) | [AppleControlsTest 279](../../tests/android/tablet/AppleControlsTest.java#L279) |
| M23.3 结束并识别、取消 | [SpeechPanel.java 180–217](../../patches/android.patch#L36430-L36467) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.4 待确认文字、清空、确认发送 | [SpeechPanel.java 99–164](../../patches/android.patch#L36349-L36414) | [AppleControlsTest 279](../../tests/android/tablet/AppleControlsTest.java#L279) |

### M24 文件位置与目录

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M24.1 文件传输、关闭 | [FileTransferActivity.java 235–274](../../patches/android.patch#L12157-L12196) | [WorkspaceParityTest 1742](../../tests/android/tablet/WorkspaceParityTest.java#L1742) |
| M24.2 文件位置、所有位置、传输目录 | [FileTransferActivity.java 1442–1492](../../patches/android.patch#L13364-L13414) | [WorkspaceParityTest 1938](../../tests/android/tablet/WorkspaceParityTest.java#L1938) |
| M24.3 设备名称、上次传输结果 | [FileTransferActivity.java 265–289](../../patches/android.patch#L12187-L12211) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M24.4 多选、取消多选、本页全选、取消本页、下载 | [FileTransferActivity.java 1493–1558](../../patches/android.patch#L13415-L13480) | [WorkspaceParityTest 2037](../../tests/android/tablet/WorkspaceParityTest.java#L2037) |
| M24.5 打开旧版传输目录、上传文件、刷新目录、刷新核对、刷新位置 | [FileTransferActivity.java 1528–1576](../../patches/android.patch#L13450-L13498) | [WorkspaceParityTest 1697](../../tests/android/tablet/WorkspaceParityTest.java#L1697) |
| M24.6 上一级、所有位置、路径、只读 | [FileTransferActivity.java 484–525](../../patches/android.patch#L12406-L12447) | [WorkspaceParityTest 1938](../../tests/android/tablet/WorkspaceParityTest.java#L1938) |
| M24.7 位置、文件夹、文件、上一页、下一页 | [FileTransferActivity.java 1608–1675](../../patches/android.patch#L13530-L13597) | [WorkspaceParityTest 2004](../../tests/android/tablet/WorkspaceParityTest.java#L2004) |
| M24.8 兼容文件设备页 | [HandyWorkspace.java 906–1027](../../patches/android.patch#L15020-L15141) | [TabletUiTest 1028](../../tests/android/tablet/TabletUiTest.java#L1028) |

### M25 上传、下载与结果

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M25.1 上传文件、核对上传 | [FileTransferActivity.java 798–858](../../patches/android.patch#L12720-L12780) | [WorkspaceParityTest 1697](../../tests/android/tablet/WorkspaceParityTest.java#L1697) |
| M25.2 下载、核对下载、选保存位置 | [FileTransferActivity.java 682–759](../../patches/android.patch#L12604-L12681) | [WorkspaceParityTest 2037](../../tests/android/tablet/WorkspaceParityTest.java#L2037) |
| M25.3 正在上传、正在下载、取消 | [FileTransferActivity.java 1160–1235](../../patches/android.patch#L13082-L13157) | [WorkspaceParityTest 1786](../../tests/android/tablet/WorkspaceParityTest.java#L1786) |
| M25.4 待核对、收起提示、刷新核对 | [FileTransferActivity.java 1493–1585](../../patches/android.patch#L13415-L13507) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M25.5 传输结果、关闭 | [FileTransferActivity.java 970–1002](../../patches/android.patch#L12892-L12924) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |

### M26 非桌面模式与兼容入口

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M26.1 显示与控制、仅显示 | [OfficeActivity.java 2588–2618](../../patches/android.patch#L24422-L24452) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.2 仅控制、纯文字输入 | [ControlPanel.java 1108–1151](../../patches/android.patch#L6534-L6577) | [AppleControlsTest 202](../../tests/android/tablet/AppleControlsTest.java#L202) |
| M26.3 兼容工具、全屏、工具栏 | [OfficeToolbar.java 256–338](../../patches/android.patch#L29594-L29676) | [SessionChromeParityTest 569](../../tests/android/tablet/SessionChromeParityTest.java#L569) |
| M26.4 兼容快捷键 | [ControlPanel.java 759–816](../../patches/android.patch#L6185-L6242) | [AppleControlsTest 177](../../tests/android/tablet/AppleControlsTest.java#L177) |
| M26.5 触控手势说明 | [TrackpadInput.java 234–318](../../patches/android.patch#L40399-L40483) | [DragBadgeUiTest 264](../../tests/android/tablet/DragBadgeUiTest.java#L264) |
| M26.6 放大画面、调整缩放 | [OfficeActivity.java 1035–1058](../../patches/android.patch#L22869-L22892) | [SessionChromeParityTest 992](../../tests/android/tablet/SessionChromeParityTest.java#L992) |
| M26.7 本机查看 · 单指平移，双指缩放 | [LocalZoomDialog.java 41–79](../../patches/android.patch#L19669-L19707) | [SessionChromeParityTest 197](../../tests/android/tablet/SessionChromeParityTest.java#L197) |
| M26.8 定位光标 | [OfficeCursorOverlay.java 27–45](../../patches/android.patch#L27077-L27095) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.9 缩小、百分比、放大 | [LocalZoomDialog.java 81–100](../../patches/android.patch#L19709-L19728) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.10 还原 | [LocalZoomDialog.java 92–109](../../patches/android.patch#L19720-L19737) | [SessionChromeParityTest 166](../../tests/android/tablet/SessionChromeParityTest.java#L166) |
| M26.11 完成 | [LocalZoomDialog.java 97–166](../../patches/android.patch#L19725-L19794) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.12 本机平移与捏合 | [LocalZoomDialog.java 202–255](../../patches/android.patch#L19830-L19883) | [SessionChromeParityTest 300](../../tests/android/tablet/SessionChromeParityTest.java#L300) |
| M26.13 进入兼容工具 | [OfficeToolbar.java 235–267](../../patches/android.patch#L29573-L29605) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.14 窄屏兼容栏 | [OfficeCompactTools.java 140–228](../../patches/android.patch#L25197-L25285) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.15 画面与输入 | [OfficeCompactTools.java 288–348](../../patches/android.patch#L25345-L25405) | [SessionChromeParityTest 861](../../tests/android/tablet/SessionChromeParityTest.java#L861) |
| M26.16 鼠标、触控和光标 | [OfficeCursorOverlay.java 98–118](../../patches/android.patch#L27148-L27168) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.17 旧触控板与体感 | [OfficeCompactTools.java 127–138](../../patches/android.patch#L25184-L25195) | [SessionChromeParityTest 900](../../tests/android/tablet/SessionChromeParityTest.java#L900) |
| M26.18 连接统计 | [OfficeCompactTools.java 180–228](../../patches/android.patch#L25237-L25285) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.19 统计明细 | [OfficeCompactTools.java 372–409](../../patches/android.patch#L25429-L25466) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.20 旧平板竖屏操作区 | [OfficeToolbar.java 338–380](../../patches/android.patch#L29676-L29718) | [SessionChromeParityTest 722](../../tests/android/tablet/SessionChromeParityTest.java#L722) |

### M27 设备页会话标签

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M27.1 会话标签栏 | [HandyWorkspace.java 797–867](../../patches/android.patch#L14911-L14981) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.2 设备 | [HandyWorkspace.java 803–820](../../patches/android.patch#L14917-L14934) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.3 标签顺序与滚动 | [HandyWorkspace.java 821–841](../../patches/android.patch#L14935-L14955) | [WorkspaceParityTest 907](../../tests/android/tablet/WorkspaceParityTest.java#L907) |
| M27.4 会话名称 | [OfficeSessionMenu.java 62–80](../../patches/android.patch#L28707-L28725) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.5 关闭单台 | [HandyWorkspace.java 845–858](../../patches/android.patch#L14959-L14972) | [WorkspaceParityTest 1252](../../tests/android/tablet/WorkspaceParityTest.java#L1252) |
| M27.6 添加电脑 | [HandyWorkspace.java 860–867](../../patches/android.patch#L14974-L14981) | [WorkspaceParityTest 944](../../tests/android/tablet/WorkspaceParityTest.java#L944) |
| M27.7 切回桌面、仅显示 | [HandyWorkspace.java 2021–2038](../../patches/android.patch#L16135-L16152) | [WorkspaceParityTest 1320](../../tests/android/tablet/WorkspaceParityTest.java#L1320) |
| M27.8 后台、恢复 | [OfficeSessions.java 128–154](../../patches/android.patch#L29041-L29067) | [WorkspaceParityTest 1015](../../tests/android/tablet/WorkspaceParityTest.java#L1015) |
| M27.9 恢复失败、返回 | [HandyWorkspace.java 80–151](../../patches/android.patch#L14194-L14265) | [WorkspaceParityTest 1075](../../tests/android/tablet/WorkspaceParityTest.java#L1075) |
