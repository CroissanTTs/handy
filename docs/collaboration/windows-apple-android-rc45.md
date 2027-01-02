# Android RC 45 与 Apple 105 的移动端核对

按 [Apple 105 控件表](https://github.com/CroissanTTs/handy/blob/b304b83e1116f1545973fdf77c243552da8a40ea/docs/collaboration/handy-design-v2-controls.md) 核对 27 组、180 项。137 项行为对齐，43 项保留平台差异。[逐项记录](android-v2-controls.json)标注差异原因，[图形原稿](handy-design-v2-icons.svg)保留 20 个控件的路径。结论来自源码、合成用例和离线布局测试，未进行跨机录音或真机触摸测试。

## 相对 RC 43 的 33 项差异

- 21 项已有控件更新了文案、布局、操作或可用条件。M11.1、3、5 按实际行高计算切机列表，检查 2、3、6 台设备、末项重开和前台遮挡。M12.3、5、6、7、9 与 M16.1 至 7 使用同一份图形，保留热区和辅助说明。M19.2、3、4、8 改为整行长按、侧滑删除，更新快捷键入口与键帽。M26.4 缩短收藏栏，M27.8 按前后台状态区分短时遮挡。
- M11.2、4 与 M19.1、5、6、7、9 只更新了原稿中的实现依据。M14、M15、M17 核对原有稿件，继续保留 [窄屏分页键盘](windows-android-portrait-43.md)。
- M19.10、11 新增预设和图标。安卓对一个系统的快捷键与多步操作合计限制为 48 条，添加前先核对余量，排序和清空均须统一保存。
- M23.5 至 7 新增麦克风入口、静音和重试。安卓需要 Android 10 以上和支持独立通道的被控端。连接、采集及未覆盖场景见 [Windows 与 Apple 105 对接](windows-apple-105.md)。

## 逐控件实现和测试

| 控件 | 安卓源码 | 回归用例 |
| --- | --- | --- |
| M01.1 我的电脑、设置 | [HandyWorkspace.java 914–986](../../patches/android.patch#L15601-L15673) | [WorkspaceParityTest 262](../../tests/android/tablet/WorkspaceParityTest.java#L262) |
| M01.2 电脑行 | [HandyWorkspace.java 1418–1507](../../patches/android.patch#L16105-L16194) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M01.3 共享发现 · 未配对 | [HandyWorkspace.java 1159–1199](../../patches/android.patch#L15846-L15886) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |
| M01.4 还没有电脑、没有符合条件的电脑 | [HandyWorkspace.java 1110–1158](../../patches/android.patch#L15797-L15845) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M01.5 添加电脑 | [HandyWorkspace.java 1004–1035](../../patches/android.patch#L15691-L15722) | [WorkspaceParityTest 461](../../tests/android/tablet/WorkspaceParityTest.java#L461) |
| M02.1 搜索电脑、清除搜索 | [HandyWorkspace.java 937–977](../../patches/android.patch#L15624-L15664) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M02.2 筛选设备 | [HandyWorkspace.java 2016–2024](../../patches/android.patch#L16703-L16711) | [WorkspaceParityTest 383](../../tests/android/tablet/WorkspaceParityTest.java#L383) |
| M02.3 刷新已知设备状态 | [HandyWorkspace.java 386–454](../../patches/android.patch#L15073-L15141) | [WorkspaceParityTest 383](../../tests/android/tablet/WorkspaceParityTest.java#L383) |
| M02.4 设备状态 | [DesktopPresence.java 147–184](../../patches/android.patch#L9140-L9177) | [WorkspaceParityTest 334](../../tests/android/tablet/WorkspaceParityTest.java#L334) |
| M02.5 受限与身份异常 | [DesktopPresence.java 50–93](../../patches/android.patch#L9043-L9086) | [DesktopPresenceUiTest 170](../../tests/android/tablet/DesktopPresenceUiTest.java#L170) |
| M03.1 我的电脑、返回、设备详情 | [HandyWorkspace.java 1044–1072](../../patches/android.patch#L15731-L15759) | [WorkspaceParityTest 244](../../tests/android/tablet/WorkspaceParityTest.java#L244) |
| M03.2 固定这台电脑、取消固定 | [HandyWorkspace.java 1073–1082](../../patches/android.patch#L15760-L15769) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M03.3 设备选项 | [HandyWorkspace.java 1073–1108](../../patches/android.patch#L15760-L15795) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M03.4 设备预览、名称和状态 | [HandyWorkspace.java 1294–1347](../../patches/android.patch#L15981-L16034) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M03.5 连接桌面、切回桌面 | [HandyWorkspace.java 1348–1376](../../patches/android.patch#L16035-L16063) | [WorkspaceParityTest 1320](../../tests/android/tablet/WorkspaceParityTest.java#L1320) |
| M03.6 鼠标与键盘、文件传输 | [HandyWorkspace.java 1377–1390](../../patches/android.patch#L16064-L16077) | [TabletUiTest 1410](../../tests/android/tablet/TabletUiTest.java#L1410) |
| M03.7 画面、修改名称、本机备注、共享发现 | [HandyWorkspace.java 1580–1600](../../patches/android.patch#L16267-L16287) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M03.8 连接方式、邀请与诊断、重新授权、移除配对 | [HandyWorkspace.java 1600–1635](../../patches/android.patch#L16287-L16322) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M04.1 取消、添加电脑 | [HandyWorkspace.java 1787–1834](../../patches/android.patch#L16474-L16521) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.2 输入电脑地址、继续 | [HandyWorkspace.java 1790–1821](../../patches/android.patch#L16477-L16508) | [WorkspaceParityTest 461](../../tests/android/tablet/WorkspaceParityTest.java#L461) |
| M04.3 扫描电脑上的二维码、停止扫描 | [QrScannerActivity.java 36–86](../../patches/android.patch#L35307-L35357) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.4 查找附近电脑、停止查找 | [HandyWorkspace.java 1980–2004](../../patches/android.patch#L16667-L16691) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.5 使用邀请链接、核对链接 | [HandyWorkspace.java 1897–1969](../../patches/android.patch#L16584-L16656) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M04.6 核对被控电脑、使用此地址、重新选择 | [HandyWorkspace.java 1910–1952](../../patches/android.patch#L16597-L16639) | [WorkspaceParityTest 1586](../../tests/android/tablet/WorkspaceParityTest.java#L1586) |
| M05.1 取消、本机名称或修改设备名称、保存 | [DeviceNameEditor.java 32–139](../../patches/android.patch#L10066-L10173) | [WorkspaceParityTest 599](../../tests/android/tablet/WorkspaceParityTest.java#L599) |
| M05.2 本机备注、修改本机代号 | [DeviceNameEditor.java 28–76](../../patches/android.patch#L10062-L10110) | [WorkspaceParityTest 599](../../tests/android/tablet/WorkspaceParityTest.java#L599) |
| M05.3 共享发现 | [DeviceNameEditor.java 141–167](../../patches/android.patch#L10175-L10201) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |
| M05.4 共享发现 · 未配对、已核对地址 | [HandyWorkspace.java 1200–1266](../../patches/android.patch#L15887-L15953) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |
| M06.1 连接方式、优先直连 | [HandyWorkspace.java 1756–1771](../../patches/android.patch#L16443-L16458) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M06.2 临时邀请、本次用途 | [PcPairActivity.java 176–228](../../patches/android.patch#L33758-L33810) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M06.3 本次核对安全码、机主已指定这台设备 | [PcPairActivity.java 185–254](../../patches/android.patch#L33767-L33836) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M06.4 联调与诊断 | [HandyWorkspace.java 1643–1696](../../patches/android.patch#L16330-L16383) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |
| M06.5 本次连接诊断 | [ConnectionCheck.java 21–91](../../patches/android.patch#L5073-L5143) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |
| M07.1 取消、画面、保存 | [PictureSettings.java 186–214](../../patches/android.patch#L35185-L35213) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.2 画面策略、桌面分辨率 | [PictureSettings.java 123–142](../../patches/android.patch#L35122-L35141) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.3 更多设置、远程画面刷新率 | [PictureSettings.java 143–192](../../patches/android.patch#L35142-L35191) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.4 重新授权 | [HandyWorkspace.java 1697–1754](../../patches/android.patch#L16384-L16441) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.5 移除这台电脑的配对、确认移除、取消 | [PcPairActivity.java 688–741](../../patches/android.patch#L34270-L34323) | [WorkspaceParityTest 687](../../tests/android/tablet/WorkspaceParityTest.java#L687) |
| M08.1 设置、完成 | [WorkspaceTools.java 40–84](../../patches/android.patch#L44488-L44532) | [WorkspaceParityTest 485](../../tests/android/tablet/WorkspaceParityTest.java#L485) |
| M08.2 本机名称、短暂断线后自动重连、界面外观 | [WorkspaceTools.java 185–193](../../patches/android.patch#L44633-L44641) | [AppleControlsTest 399](../../tests/android/tablet/AppleControlsTest.java#L399) |
| M08.3 画质与流量 | [StreamProfiles.java 54–148](../../patches/android.patch#L41198-L41292) | [WorkspaceParityTest 527](../../tests/android/tablet/WorkspaceParityTest.java#L527) |
| M08.4 工作模式 | [WorkspaceTools.java 267–289](../../patches/android.patch#L44715-L44737) | [AppleControlsTest 87](../../tests/android/tablet/AppleControlsTest.java#L87) |
| M08.5 共享剪贴板 | [WorkspaceTools.java 199–202](../../patches/android.patch#L44647-L44650) | [WorkspaceParityTest 558](../../tests/android/tablet/WorkspaceParityTest.java#L558) |
| M08.6 双指滚动、键盘打开时允许操作桌面 | [WorkspaceTools.java 203–207](../../patches/android.patch#L44651-L44655) | [TabletUiTest 521](../../tests/android/tablet/TabletUiTest.java#L521) |
| M08.7 快捷键设置、快捷操作、虚拟键盘、外接键盘 | [WorkspaceTools.java 208–213](../../patches/android.patch#L44656-L44661) | [DesktopKeyboardTest 1147](../../tests/android/tablet/DesktopKeyboardTest.java#L1147) |
| M08.8 关于、Handy | [WorkspaceTools.java 214–224](../../patches/android.patch#L44662-L44672) | [WorkspaceParityTest 485](../../tests/android/tablet/WorkspaceParityTest.java#L485) |
| M09.1 正在连接桌面、正在连接电脑、正在连接文件 | [ConnectionScreen.java 43–161](../../patches/android.patch#L5237-L5355) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |
| M09.2 核对安全码 | [PcPairActivity.java 535–592](../../patches/android.patch#L34117-L34174) | [WorkspaceParityTest 1379](../../tests/android/tablet/WorkspaceParityTest.java#L1379) |
| M09.3 取消 | [ConnectionScreen.java 92–155](../../patches/android.patch#L5286-L5349) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |
| M09.4 首帧、正在等待新画面 | [OfficeActivity.java 1781–1821](../../patches/android.patch#L24307-L24347) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |
| M10.1 设备使用中 | [DesktopAlerts.java 31–104](../../patches/android.patch#L7297-L7370) | [AppleControlsTest 322](../../tests/android/tablet/AppleControlsTest.java#L322) |
| M10.2 正在核对、占用原因 | [DesktopReleaseDialog.java 37–87](../../patches/android.patch#L9363-L9413) | [SessionChromeParityTest 1463](../../tests/android/tablet/SessionChromeParityTest.java#L1463) |
| M10.3 返回、断开并连接 | [DesktopAlerts.java 92–128](../../patches/android.patch#L7358-L7394) | [SessionChromeParityTest 1503](../../tests/android/tablet/SessionChromeParityTest.java#L1503) |
| M10.4 连接中断、返回、重新连接 | [HandyWorkspace.java 94–153](../../patches/android.patch#L14781-L14840) | [WorkspaceParityTest 1015](../../tests/android/tablet/WorkspaceParityTest.java#L1015) |
| M11.1 正在恢复桌面、取消 | [OfficeActivity.java 1942–1978](../../patches/android.patch#L24468-L24504) | [SessionChromeParityTest 2225](../../tests/android/tablet/SessionChromeParityTest.java#L2225) |
| M11.2 切换电脑、完成 | [OfficeSessionMenu.java 81–148](../../patches/android.patch#L30525-L30592) | [SessionChromeParityTest 2252](../../tests/android/tablet/SessionChromeParityTest.java#L2252) |
| M11.3 电脑行 | [OfficeSessionMenu.java 85–163](../../patches/android.patch#L30529-L30607) | [SessionChromeParityTest 2192](../../tests/android/tablet/SessionChromeParityTest.java#L2192) |
| M11.4 连接另一台电脑 | [OfficeSessionMenu.java 193–238](../../patches/android.patch#L30637-L30682) | [SessionChromeParityTest 2290](../../tests/android/tablet/SessionChromeParityTest.java#L2290) |
| M11.5 受限空间、仅显示 | [OfficeSessionMenu.java 85–180](../../patches/android.patch#L30529-L30624) | [SessionChromeParityTest 2192](../../tests/android/tablet/SessionChromeParityTest.java#L2192) |
| M12.1 全屏桌面 | [OfficeToolbar.java 256–337](../../patches/android.patch#L31467-L31548) | [TabletUiTest 138](../../tests/android/tablet/TabletUiTest.java#L138) |
| M12.2 信号、切换电脑 | [TabletSessionTools.java 63–151](../../patches/android.patch#L41423-L41511) | [SessionChromeParityTest 1109](../../tests/android/tablet/SessionChromeParityTest.java#L1109) |
| M12.3 展开工具栏 | [TabletSessionTools.java 268–293](../../patches/android.patch#L41628-L41653) | [SessionChromeParityTest 1109](../../tests/android/tablet/SessionChromeParityTest.java#L1109) |
| M12.4 断开连接 | [TabletSessionTools.java 250–267](../../patches/android.patch#L41610-L41627) | [SessionChromeParityTest 1162](../../tests/android/tablet/SessionChromeParityTest.java#L1162) |
| M12.5 画面 | [TabletSessionTools.java 403–471](../../patches/android.patch#L41763-L41831) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M12.6 鼠标 | [TabletSessionTools.java 687–729](../../patches/android.patch#L42047-L42089) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M12.7 输入 | [TabletSessionTools.java 98–139](../../patches/android.patch#L41458-L41499) | [TabletUiTest 613](../../tests/android/tablet/TabletUiTest.java#L613) |
| M12.8 外接键盘入口 | [TabletSessionTools.java 110–151](../../patches/android.patch#L41470-L41511) | [SessionChromeParityTest 2012](../../tests/android/tablet/SessionChromeParityTest.java#L2012) |
| M12.9 收起 | [TabletSessionTools.java 323–348](../../patches/android.patch#L41683-L41708) | [SessionChromeParityTest 1109](../../tests/android/tablet/SessionChromeParityTest.java#L1109) |
| M13.1 连接状态 | [DesktopTiming.java 13–52](../../patches/android.patch#L9470-L9509) | [TabletUiTest 321](../../tests/android/tablet/TabletUiTest.java#L321) |
| M13.2 连接状态、详细诊断、关闭 | [TabletSessionTools.java 780–861](../../patches/android.patch#L42140-L42221) | [SessionChromeParityTest 1376](../../tests/android/tablet/SessionChromeParityTest.java#L1376) |
| M13.3 TCP 往返、下载、接收帧率 | [TabletSessionTools.java 764–798](../../patches/android.patch#L42124-L42158) | [SessionChromeParityTest 1376](../../tests/android/tablet/SessionChromeParityTest.java#L1376) |
| M13.4 详细诊断内容 | [TabletSessionTools.java 921–958](../../patches/android.patch#L42281-L42318) | [SessionChromeParityTest 1440](../../tests/android/tablet/SessionChromeParityTest.java#L1440) |
| M14.1 画面、关闭面板 | [TabletSessionTools.java 403–483](../../patches/android.patch#L41763-L41843) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.2 办公优先、自动均衡、视频优先 | [TabletSessionTools.java 610–663](../../patches/android.patch#L41970-L42023) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.3 接收画面、调整分辨率 | [TabletSessionTools.java 610–664](../../patches/android.patch#L41970-L42024) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.4 还原画面 | [OfficeActivity.java 1082–1113](../../patches/android.patch#L23608-L23639) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.5 分辨率、返回画面 | [OfficeActivity.java 1168–1216](../../patches/android.patch#L23694-L23742) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M15.1 鼠标与触控 | [TabletSessionTools.java 453–505](../../patches/android.patch#L41813-L41865) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M15.2 使用鼠标、使用触控 | [TabletSessionTools.java 665–712](../../patches/android.patch#L42025-L42072) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M15.3 悬停、显示鼠标 | [OfficeActivity.java 1346–1383](../../patches/android.patch#L23872-L23909) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M15.4 光标大小 | [OfficeDesktopView.java 454–489](../../patches/android.patch#L28991-L29026) | [TabletUiTest 1272](../../tests/android/tablet/TabletUiTest.java#L1272) |
| M15.5 移动、缩放与拖拽中 | [DragBadge.java 32–119](../../patches/android.patch#L11074-L11161) | [SessionChromeParityTest 1632](../../tests/android/tablet/SessionChromeParityTest.java#L1632) |
| M16.1 点输入 | [InputDock.java 579–601](../../patches/android.patch#L17521-L17543) | [KeyboardParityTest 198](../../tests/android/tablet/KeyboardParityTest.java#L198) |
| M16.2 当前系统快捷键 | [InputDock.java 505–543](../../patches/android.patch#L17447-L17485) | [Apple105Test 137](../../tests/android/tablet/Apple105Test.java#L137) |
| M16.3 快捷键设置 | [InputDock.java 149–157](../../patches/android.patch#L17091-L17099) | [KeyboardParityTest 727](../../tests/android/tablet/KeyboardParityTest.java#L727) |
| M16.4 打开电脑键盘、收起电脑键盘 | [InputDock.java 752–767](../../patches/android.patch#L17694-L17709) | [KeyboardParityTest 536](../../tests/android/tablet/KeyboardParityTest.java#L536) |
| M16.5 语音输入 | [InputDock.java 158–168](../../patches/android.patch#L17100-L17110) | [KeyboardParityTest 300](../../tests/android/tablet/KeyboardParityTest.java#L300) |
| M16.6 收起键盘、弹出键盘 | [InputDock.java 755–767](../../patches/android.patch#L17697-L17709) | [KeyboardParityTest 133](../../tests/android/tablet/KeyboardParityTest.java#L133) |
| M16.7 收起功能栏、展开功能栏 | [InputDock.java 170–188](../../patches/android.patch#L17112-L17130) | [KeyboardParityTest 300](../../tests/android/tablet/KeyboardParityTest.java#L300) |
| M16.8 系统粘贴、回车、退格 | [ControlPanel.java 760–791](../../patches/android.patch#L6368-L6399) | [KeyboardParityTest 756](../../tests/android/tablet/KeyboardParityTest.java#L756) |
| M17.1 电脑键盘 | [DesktopKeyboard.java 108–117](../../patches/android.patch#L8183-L8192) | [DesktopKeyboardTest 445](../../tests/android/tablet/DesktopKeyboardTest.java#L445) |
| M17.2 主键盘、导航与数字 | [DesktopKeys.java 37–88](../../patches/android.patch#L8648-L8699) | [DesktopKeyboardTest 487](../../tests/android/tablet/DesktopKeyboardTest.java#L487) |
| M17.3 功能与数字、数字与菜单、104 键 | [DesktopKeyboard.java 474–523](../../patches/android.patch#L8549-L8598) | [DesktopKeyboardTest 537](../../tests/android/tablet/DesktopKeyboardTest.java#L537) |
| M17.4 配列与配色 | [DesktopKeyboard.java 240–285](../../patches/android.patch#L8315-L8360) | [DesktopKeyboardTest 1061](../../tests/android/tablet/DesktopKeyboardTest.java#L1061) |
| M17.5 取消、单独发送 | [DesktopKeyboard.java 155–191](../../patches/android.patch#L8230-L8266) | [KeyboardParityTest 1013](../../tests/android/tablet/KeyboardParityTest.java#L1013) |
| M17.6 粘贴本机文字、剪贴板 | [DesktopKeyboard.java 145–191](../../patches/android.patch#L8220-L8266) | [TabletUiTest 768](../../tests/android/tablet/TabletUiTest.java#L768) |
| M17.7 键帽 | [DesktopKeyCap.java 170–202](../../patches/android.patch#L7930-L7962) | [DesktopKeyboardTest 487](../../tests/android/tablet/DesktopKeyboardTest.java#L487) |
| M18.1 虚拟键盘、配列与配色 | [KeyboardSettings.java 57–134](../../patches/android.patch#L18131-L18208) | [DesktopKeyboardTest 1147](../../tests/android/tablet/DesktopKeyboardTest.java#L1147) |
| M18.2 平台、试按 | [DesktopKeyCap.java 170–217](../../patches/android.patch#L7930-L7977) | [DesktopKeyboardTest 1208](../../tests/android/tablet/DesktopKeyboardTest.java#L1208) |
| M18.3 键盘地区 | [KeyboardSettings.java 418–447](../../patches/android.patch#L18492-L18521) | [DesktopKeyboardTest 749](../../tests/android/tablet/DesktopKeyboardTest.java#L749) |
| M18.4 键盘配列 | [KeyboardSettings.java 406–417](../../patches/android.patch#L18480-L18491) | [DesktopKeyboardTest 680](../../tests/android/tablet/DesktopKeyboardTest.java#L680) |
| M18.5 按键下沉特效 | [KeyboardSettings.java 136–159](../../patches/android.patch#L18210-L18233) | [DesktopKeyboardTest 1088](../../tests/android/tablet/DesktopKeyboardTest.java#L1088) |
| M18.6 MacBook Neo、MacBook Air、MacBook Pro | [KeyboardSettings.java 448–492](../../patches/android.patch#L18522-L18566) | [DesktopKeyboardTest 1020](../../tests/android/tablet/DesktopKeyboardTest.java#L1020) |
| M18.7 键盘配色 | [KeyboardSettings.java 456–517](../../patches/android.patch#L18530-L18591) | [DesktopKeyboardTest 1020](../../tests/android/tablet/DesktopKeyboardTest.java#L1020) |
| M18.8 键帽文字、Shift 键、自定义键帽文字 | [KeyboardSettings.java 564–644](../../patches/android.patch#L18638-L18718) | [DesktopKeyboardTest 749](../../tests/android/tablet/DesktopKeyboardTest.java#L749) |
| M19.1 快捷键设置、取消、保存 | [ShortcutList.java 250–295](../../patches/android.patch#L37499-L37544) | [TabletUiTest 872](../../tests/android/tablet/TabletUiTest.java#L872) |
| M19.2 系统切换、暂无快捷键 | [ComboLibrary.java 12–89](../../patches/android.patch#L4751-L4828) | [Apple105Test 53](../../tests/android/tablet/Apple105Test.java#L53) |
| M19.3 快捷键列表、删除 | [ShortcutList.java 444–622](../../patches/android.patch#L37693-L37871) | [TabletUiTest 1025](../../tests/android/tablet/TabletUiTest.java#L1025) |
| M19.4 添加快捷键 | [ShortcutList.java 316–350](../../patches/android.patch#L37565-L37599) | [TabletUiTest 980](../../tests/android/tablet/TabletUiTest.java#L980) |
| M19.5 添加快捷键、编辑快捷键、返回、完成 | [ShortcutList.java 638–689](../../patches/android.patch#L37887-L37938) | [KeyboardParityTest 817](../../tests/android/tablet/KeyboardParityTest.java#L817) |
| M19.6 名称（选填）、收起键盘 | [ComboEditor.java 54–186](../../patches/android.patch#L4035-L4167) | [KeyboardParityTest 817](../../tests/android/tablet/KeyboardParityTest.java#L817) |
| M19.7 选择按键、清空、修饰键 | [ShortcutKeyboard.java 51–111](../../patches/android.patch#L36801-L36861) | [KeyboardParityTest 269](../../tests/android/tablet/KeyboardParityTest.java#L269) |
| M19.8 按键分组 | [ShortcutKeyboard.java 193–271](../../patches/android.patch#L36943-L37021) | [KeyboardParityTest 797](../../tests/android/tablet/KeyboardParityTest.java#L797) |
| M19.9 删除快捷键 | [ShortcutList.java 307–344](../../patches/android.patch#L37556-L37593) | [KeyboardParityTest 985](../../tests/android/tablet/KeyboardParityTest.java#L985) |
| M19.10 预设、常用快捷键、全部添加 | [ShortcutPresets.java 16–105](../../patches/android.patch#L37961-L38050) | [Apple105Test 70](../../tests/android/tablet/Apple105Test.java#L70) |
| M19.11 快捷键图标、自动、文字 | [ShortcutArt.java 18–128](../../patches/android.patch#L36633-L36743) | [Apple105Test 97](../../tests/android/tablet/Apple105Test.java#L97) |
| M20.1 按被控电脑设置键位 | [PhysicalKeyEditor.java 282–319](../../patches/android.patch#L34830-L34867) | [SessionChromeParityTest 1929](../../tests/android/tablet/SessionChromeParityTest.java#L1929) |
| M20.2 取消、自定义键位、保存 | [PhysicalKeyEditor.java 226–249](../../patches/android.patch#L34774-L34797) | [SessionChromeParityTest 1929](../../tests/android/tablet/SessionChromeParityTest.java#L1929) |
| M20.3 选择预设、修饰键 | [PhysicalKeyEditor.java 339–389](../../patches/android.patch#L34887-L34937) | [SessionChromeParityTest 1673](../../tests/android/tablet/SessionChromeParityTest.java#L1673) |
| M20.4 普通键、添加普通键、恢复默认 | [PhysicalKeyEditor.java 339–404](../../patches/android.patch#L34887-L34952) | [SessionChromeParityTest 1929](../../tests/android/tablet/SessionChromeParityTest.java#L1929) |
| M20.5 在桌面显示外接键盘开关 | [PhysicalKeyEditor.java 290–327](../../patches/android.patch#L34838-L34875) | [SessionChromeParityTest 2012](../../tests/android/tablet/SessionChromeParityTest.java#L2012) |
| M20.6 外接键、转发中 | [ExternalKeys.java 171–227](../../patches/android.patch#L11345-L11401) | [SessionChromeParityTest 1713](../../tests/android/tablet/SessionChromeParityTest.java#L1713) |
| M21.1 快捷操作、我的组合、新建组合 | [ComboEditor.java 353–450](../../patches/android.patch#L4334-L4431) | [KeyboardParityTest 923](../../tests/android/tablet/KeyboardParityTest.java#L923) |
| M21.2 名称与步骤 | [ComboEditor.java 380–479](../../patches/android.patch#L4361-L4460) | [KeyboardParityTest 882](../../tests/android/tablet/KeyboardParityTest.java#L882) |
| M21.3 保存、删除 | [ComboEditor.java 646–708](../../patches/android.patch#L4627-L4689) | [KeyboardParityTest 985](../../tests/android/tablet/KeyboardParityTest.java#L985) |
| M21.4 操作类型、执行、停止 | [SessionActions.java 25–74](../../patches/android.patch#L35683-L35732) | [KeyboardParityTest 960](../../tests/android/tablet/KeyboardParityTest.java#L960) |
| M22.1 将新复制的文字同步到 Mac | [DesktopCopySync.java 34–102](../../patches/android.patch#L7678-L7746) | [AppleControlsTest 241](../../tests/android/tablet/AppleControlsTest.java#L241) |
| M22.2 复制、剪切、粘贴快捷键和系统粘贴 | [OfficeConnection.java 1465–1534](../../patches/android.patch#L28002-L28071) | [SessionChromeParityTest 1776](../../tests/android/tablet/SessionChromeParityTest.java#L1776) |
| M22.3 剪贴板、粘贴本机文字、读远端文字 | [DesktopClipboardEditor.java 43–112](../../patches/android.patch#L7462-L7531) | [DesktopClipboardEditorTest 91](../../tests/android/tablet/DesktopClipboardEditorTest.java#L91) |
| M22.4 剪贴板文字草稿、整段格式 | [DesktopClipboardEditor.java 66–120](../../patches/android.patch#L7485-L7539) | [DesktopClipboardEditorTest 115](../../tests/android/tablet/DesktopClipboardEditorTest.java#L115) |
| M22.5 写入远端剪贴板、复制纯文字到本机、取消 | [DesktopClipboardEditor.java 109–205](../../patches/android.patch#L7528-L7624) | [DesktopClipboardEditorTest 140](../../tests/android/tablet/DesktopClipboardEditorTest.java#L140) |
| M23.1 语音输入、中文输出 | [SpeechUi.java 79–145](../../patches/android.patch#L40618-L40684) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.2 开始录音 | [SpeechPanel.java 246–336](../../patches/android.patch#L38950-L39040) | [AppleControlsTest 287](../../tests/android/tablet/AppleControlsTest.java#L287) |
| M23.3 结束并识别、取消 | [SpeechPanel.java 186–224](../../patches/android.patch#L38890-L38928) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.4 待确认文字、清空、确认发送 | [SpeechPanel.java 103–170](../../patches/android.patch#L38807-L38874) | [AppleControlsTest 287](../../tests/android/tablet/AppleControlsTest.java#L287) |
| M23.5 开启麦克风 | [OfficeMicrophone.java 55–108](../../patches/android.patch#L29895-L29948) | [Apple105Test 160](../../tests/android/tablet/Apple105Test.java#L160) |
| M23.6 取消、静音 | [OfficeMicrophone.java 143–188](../../patches/android.patch#L29983-L30028) | [Apple105Test 207](../../tests/android/tablet/Apple105Test.java#L207) |
| M23.7 重试麦克风 | [OfficeMicrophone.java 82–141](../../patches/android.patch#L29922-L29981) | [Apple105Test 160](../../tests/android/tablet/Apple105Test.java#L160) |
| M24.1 文件传输、关闭 | [FileTransferActivity.java 235–274](../../patches/android.patch#L12730-L12769) | [WorkspaceParityTest 1742](../../tests/android/tablet/WorkspaceParityTest.java#L1742) |
| M24.2 文件位置、所有位置、传输目录 | [FileTransferActivity.java 1442–1492](../../patches/android.patch#L13937-L13987) | [WorkspaceParityTest 1938](../../tests/android/tablet/WorkspaceParityTest.java#L1938) |
| M24.3 设备名称、上次传输结果 | [FileTransferActivity.java 265–289](../../patches/android.patch#L12760-L12784) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M24.4 多选、取消多选、本页全选、取消本页、下载 | [FileTransferActivity.java 1493–1558](../../patches/android.patch#L13988-L14053) | [WorkspaceParityTest 2037](../../tests/android/tablet/WorkspaceParityTest.java#L2037) |
| M24.5 打开旧版传输目录、上传文件、刷新目录、刷新核对、刷新位置 | [FileTransferActivity.java 1528–1576](../../patches/android.patch#L14023-L14071) | [WorkspaceParityTest 1697](../../tests/android/tablet/WorkspaceParityTest.java#L1697) |
| M24.6 上一级、所有位置、路径、只读 | [FileTransferActivity.java 484–525](../../patches/android.patch#L12979-L13020) | [WorkspaceParityTest 1938](../../tests/android/tablet/WorkspaceParityTest.java#L1938) |
| M24.7 位置、文件夹、文件、上一页、下一页 | [FileTransferActivity.java 1608–1675](../../patches/android.patch#L14103-L14170) | [WorkspaceParityTest 2004](../../tests/android/tablet/WorkspaceParityTest.java#L2004) |
| M24.8 兼容文件设备页 | [HandyWorkspace.java 914–1035](../../patches/android.patch#L15601-L15722) | [TabletUiTest 1370](../../tests/android/tablet/TabletUiTest.java#L1370) |
| M25.1 上传文件、核对上传 | [FileTransferActivity.java 798–858](../../patches/android.patch#L13293-L13353) | [WorkspaceParityTest 1697](../../tests/android/tablet/WorkspaceParityTest.java#L1697) |
| M25.2 下载、核对下载、选保存位置 | [FileTransferActivity.java 682–759](../../patches/android.patch#L13177-L13254) | [WorkspaceParityTest 2037](../../tests/android/tablet/WorkspaceParityTest.java#L2037) |
| M25.3 正在上传、正在下载、取消 | [FileTransferActivity.java 1160–1235](../../patches/android.patch#L13655-L13730) | [WorkspaceParityTest 1786](../../tests/android/tablet/WorkspaceParityTest.java#L1786) |
| M25.4 待核对、收起提示、刷新核对 | [FileTransferActivity.java 1493–1585](../../patches/android.patch#L13988-L14080) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M25.5 传输结果、关闭 | [FileTransferActivity.java 970–1002](../../patches/android.patch#L13465-L13497) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M26.1 显示与控制、仅显示 | [OfficeActivity.java 2753–2783](../../patches/android.patch#L25279-L25309) | [TabletUiTest 1272](../../tests/android/tablet/TabletUiTest.java#L1272) |
| M26.2 仅控制、纯文字输入 | [ControlPanel.java 1196–1239](../../patches/android.patch#L6804-L6847) | [AppleControlsTest 202](../../tests/android/tablet/AppleControlsTest.java#L202) |
| M26.3 兼容工具、全屏、工具栏 | [OfficeToolbar.java 256–338](../../patches/android.patch#L31467-L31549) | [SessionChromeParityTest 569](../../tests/android/tablet/SessionChromeParityTest.java#L569) |
| M26.4 兼容快捷键 | [ControlPanel.java 421–463](../../patches/android.patch#L6029-L6071) | [TabletUiTest 1124](../../tests/android/tablet/TabletUiTest.java#L1124) |
| M26.5 触控手势说明 | [TrackpadInput.java 234–318](../../patches/android.patch#L42865-L42949) | [DragBadgeUiTest 264](../../tests/android/tablet/DragBadgeUiTest.java#L264) |
| M26.6 放大画面、调整缩放 | [OfficeActivity.java 1114–1137](../../patches/android.patch#L23640-L23663) | [SessionChromeParityTest 992](../../tests/android/tablet/SessionChromeParityTest.java#L992) |
| M26.7 本机查看 · 单指平移，双指缩放 | [LocalZoomDialog.java 41–79](../../patches/android.patch#L20361-L20399) | [SessionChromeParityTest 197](../../tests/android/tablet/SessionChromeParityTest.java#L197) |
| M26.8 定位光标 | [OfficeCursorOverlay.java 27–45](../../patches/android.patch#L28433-L28451) | [TabletUiTest 1272](../../tests/android/tablet/TabletUiTest.java#L1272) |
| M26.9 缩小、百分比、放大 | [LocalZoomDialog.java 81–100](../../patches/android.patch#L20401-L20420) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.10 还原 | [LocalZoomDialog.java 92–109](../../patches/android.patch#L20412-L20429) | [SessionChromeParityTest 166](../../tests/android/tablet/SessionChromeParityTest.java#L166) |
| M26.11 完成 | [LocalZoomDialog.java 97–166](../../patches/android.patch#L20417-L20486) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.12 本机平移与捏合 | [LocalZoomDialog.java 202–255](../../patches/android.patch#L20522-L20575) | [SessionChromeParityTest 300](../../tests/android/tablet/SessionChromeParityTest.java#L300) |
| M26.13 进入兼容工具 | [OfficeToolbar.java 235–267](../../patches/android.patch#L31446-L31478) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.14 窄屏兼容栏 | [OfficeCompactTools.java 140–228](../../patches/android.patch#L26192-L26280) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.15 画面与输入 | [OfficeCompactTools.java 290–350](../../patches/android.patch#L26342-L26402) | [SessionChromeParityTest 861](../../tests/android/tablet/SessionChromeParityTest.java#L861) |
| M26.16 鼠标、触控和光标 | [OfficeCursorOverlay.java 98–118](../../patches/android.patch#L28504-L28524) | [TabletUiTest 1272](../../tests/android/tablet/TabletUiTest.java#L1272) |
| M26.17 旧触控板与体感 | [OfficeCompactTools.java 127–138](../../patches/android.patch#L26179-L26190) | [SessionChromeParityTest 900](../../tests/android/tablet/SessionChromeParityTest.java#L900) |
| M26.18 连接统计 | [OfficeCompactTools.java 180–228](../../patches/android.patch#L26232-L26280) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.19 统计明细 | [OfficeCompactTools.java 374–411](../../patches/android.patch#L26426-L26463) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.20 旧平板竖屏操作区 | [OfficeToolbar.java 338–380](../../patches/android.patch#L31549-L31591) | [SessionChromeParityTest 722](../../tests/android/tablet/SessionChromeParityTest.java#L722) |
| M27.1 会话标签栏 | [HandyWorkspace.java 805–875](../../patches/android.patch#L15492-L15562) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.2 设备 | [HandyWorkspace.java 811–828](../../patches/android.patch#L15498-L15515) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.3 标签顺序与滚动 | [HandyWorkspace.java 829–849](../../patches/android.patch#L15516-L15536) | [WorkspaceParityTest 907](../../tests/android/tablet/WorkspaceParityTest.java#L907) |
| M27.4 会话名称 | [OfficeSessionMenu.java 62–80](../../patches/android.patch#L30506-L30524) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.5 关闭单台 | [HandyWorkspace.java 853–866](../../patches/android.patch#L15540-L15553) | [WorkspaceParityTest 1252](../../tests/android/tablet/WorkspaceParityTest.java#L1252) |
| M27.6 添加电脑 | [HandyWorkspace.java 868–875](../../patches/android.patch#L15555-L15562) | [WorkspaceParityTest 944](../../tests/android/tablet/WorkspaceParityTest.java#L944) |
| M27.7 切回桌面、仅显示 | [HandyWorkspace.java 2038–2057](../../patches/android.patch#L16725-L16744) | [WorkspaceParityTest 1320](../../tests/android/tablet/WorkspaceParityTest.java#L1320) |
| M27.8 后台、恢复 | [OfficeActivity.java 1942–2049](../../patches/android.patch#L24468-L24575) | [SessionChromeParityTest 2225](../../tests/android/tablet/SessionChromeParityTest.java#L2225) |
| M27.9 恢复失败、返回 | [HandyWorkspace.java 81–152](../../patches/android.patch#L14768-L14839) | [WorkspaceParityTest 1075](../../tests/android/tablet/WorkspaceParityTest.java#L1075) |
