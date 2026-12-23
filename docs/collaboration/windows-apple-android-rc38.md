# Android RC 38 对照 Apple 移动 95

依据 Apple R218 的[共用设计](https://github.com/CroissanTTs/handy/blob/e62cfd7d0aa7577bfbf747c936ce17949695a672/docs/collaboration/handy-design-v2.md)、[逐控件表](https://github.com/CroissanTTs/handy/blob/e62cfd7d0aa7577bfbf747c936ce17949695a672/docs/collaboration/handy-design-v2-controls.md)、[A-070](https://github.com/CroissanTTs/handy/blob/e62cfd7d0aa7577bfbf747c936ce17949695a672/docs/collaboration/apple-windows-controls.md) 和 [Apple 移动端实现](https://github.com/CroissanTTs/handy/blob/26ac28c5d074f43d04d601a79bc4e1eba42df053/AppleApp/Handy/Remote.swift#L2139-L2185)。与 [RC 37](windows-apple-android-rc37.md) 使用的原稿相比，91 个设计文件内容一致。27 组 175 项中更新的是 M22.2 的复制、剪切和粘贴顺序。[控件表](android-v2-controls.json)列出 138 项对齐和 37 项平台差异。

## A-070 在哪个设备粘贴

用户从 Android 进入已保存的 Windows 桌面时，普通粘贴优先使用电脑内容。手机已复制的旧文字或空剪贴板都不会覆盖它。在前台获得控制和剪贴板授权后，控制端记录本机复制版本，不读取旧正文。Mac 端保留未改键的 Control 加 V 别名。

| 场景 | 已验证的处理 |
| --- | --- |
| Windows 的 Ctrl+C、Ctrl+X，Mac 的 ⌘C、⌘X | 在映射后、按键成功进入发送队列后记录电脑优先。按键未获准、被改成其他键或有其他修饰键时不改变来源 |
| 实体键盘、收藏的单个快捷键、电脑键盘、系统粘贴 | 连按粘贴保留电脑内容。左右 Ctrl 分开判断，单独扫描码和已按住的修饰键按实际位置处理 |
| 手机上重新复制相同内容 | 第一次写入等待本次确认，第二次只发目标按键。旧回执不触发新操作。点「粘贴本机」仍可明确指定来源 |
| Android 版本号不可用或系统临时拒绝访问 | 无可靠复制时间时不凭文字猜顺序。恢复读取时用第一个可用编号建立基准。旧系统可用「粘贴本机」 |
| 切机、失焦、撤权、过期回执 | 中止在途粘贴。返回同一授权桌面时可以保留来源标记，重新授权或连接另一台电脑时不沿用 |

### 可复查的测试

- [实际 Android 页面和输入队列](../../tests/android/tablet/SessionChromeParityTest.java)覆盖新连接、旧文字、空剪贴板、左右键、收藏和屏幕键帽，含拒绝输入后保留手机端新复制。对 Mac 的延迟通知见 [AppleControlsTest](../../tests/android/tablet/AppleControlsTest.java)。
- [JVM 模拟控制端](../../tests/java/PcConfirmedPasteTest.java)与[回环接收端](../../tests/test_android_paste_confirmed.py)按步骤比较输入队列、写入次数和接收顺序。Windows、Mac 两种目标语义分别覆盖短输入通道和独立剪贴板通道。接收端为临时证书和内存剪贴板，Mac 由测试接收端模拟。未连接真实桌面、读写系统剪贴板或使用实体键盘。
- 安卓界面回归 274 项，剪贴板与输入法回归 99 项。对照 RC 37 的 354 张模拟画面，351 张像素一致，2 张仅设置页版本号变化，1 张仅浅色应用图标选择器的六个预览边缘变化。第二轮记录 7,860 个操作区域、4,317 个标签。76 处收起或弹出键盘操作都有图标，其中收起键盘 46 处、收起电脑键盘 23 处、弹出键盘 7 处。被记录的操作区宽高均不小于 44 dp。
- [安装包校验](../../scripts/check_mobile_apk.py)核对 109 个矢量图及 6 份旧系统备用图。与 RC 37 比较，121 份 Handy 图形资源、13 份原生库、包名、签名、权限和最低 SDK 保持一致。可按[安卓测试说明](../../tests/android/README.md)复查。

## Windows 版本通知评估

这次没有增加线上字段、订阅、剪贴板轮询或权限。仍有一个无法仅靠快捷键解决的场景。手机刚复制未发送的文字，电脑随后用右键菜单复制。前台控制端没有收到这次菜单操作，可能把手机内容覆盖到电脑。此时用「远端粘贴」可以直接取电脑内容。

### 现有能力和兼容范围

- [Windows 协商与授权](../../windows/office_server.py) 中，独立剪贴板和短文字写入只确认自己的请求，不能报告后来发生的菜单复制。目前的 `clipboard-sync-v1` 限于支持分离输入的 v4 已授权常规桌面。现有发布条件包括画面、控制、文件、剪贴板、启用输入剪贴板及可用的系统适配器，订阅另校验配对、会话、首帧确认和有效连接。临时访客和指定访问不走此路。
- [PC 同步实现](../../windows/pc_sync.py)能发送不含正文的变更通知，但稳定后通常会先读取可分享的文字，再把正文附在消息中。移动端直接订阅再丢弃正文仍然会读出、传输文字。可以复用[本机序号和写入前复核](../../windows/pc_sync_native.py)以及已有的会话生命周期。
- [版本通知可行性测试](../../tests/test_pc_sync.py)只在测试替身里关闭正文读取。以普通 PC 同步确实读取了合成文字为对照，在另一块内存剪贴板上把读取设为立即失败。五组场景覆盖正常写入与同文重复制、通知前竞争、写入时竞争、撤权、会话更换。没有读取正文，过期基准均不能覆盖更新的内容。Windows 相关回归 319 项。这里只验证了内存状态转换，没有在真实设备之间启用版本通知。

### 待 Apple 端确认的方案

1. 另行协商只通知版本的能力。只有双方明确支持、已有保存配对、处在前台且已授权控制与剪贴板的活动桌面才订阅。首版沿用现有严格资格，不为开启通知索要更多权限。旧版和未启用的桌面沿用快捷键方案。
2. 初始化只下发本会话的不透明版本标记。主机只比较本机剪贴板序号，不打开剪贴板读正文，不发送平台原始编号、内容摘要或设备时间。控制端记下新复制所对应的已知目标版本。通知不得触发自动粘贴。
3. 双方还需约定受版本保护的写入。请求关联本会话、请求号和预期版本，主机在持有系统剪贴板时复核版本及权限。自己写入的回执更新本次版本，同文的新复制仍产生新版本。若基准过期，保留电脑内容，不在其他通道重试，不补按粘贴键。单靠异步通知无法覆盖尚未到达的变更。
4. 若两边的操作并发，或手机从后台返回时无法确定顺序，保留两边内容并提供明确的来源选择。失焦、暂停、换机、断线、撤权即停止订阅并作废未完成请求。新订阅重新建立基准，不重放旧回执或旧按键。

## 保留差异的 37 项

- **M02.4 设备状态**　HandyWorkspace.addState 复用 8 dp 圆点与文字，优先已连接。DesktopPresence 核验绑定、证书和 hello 后才可判不支持查询，详情仍可连接。普通串流心跳不能判空闲，未核实时显示状态未知。
- **M03.4 设备预览、名称和状态**　HandyWorkspace.showHero 与 HandyDevices 按宽高装载头像，未保存才补地址，显示改名待确认。扫码核对在添加页，名称协议无拒绝状态。
- **M03.5 连接桌面、切回桌面**　HandyWorkspace 连接桌面或切回原会话，宽至 440、高至少 56。离线与未配对目标沿用唤醒、配对或刷新。
- **M03.8 连接方式、邀请与诊断、重新授权、移除配对**　HandyWorkspace 按顺序放连接方式、邀请与诊断、重新授权、移除配对。已保存的 Handy PC 在第七格有重新授权。普通桌面无等价接口，沿用源端配对管理。其他 Android 操作收在第二组。
- **M04.3 扫描电脑上的二维码、停止扫描**　QrScannerActivity 用单独相机页，275 dp 取景框与停止扫描，阻止权限弹窗与回调重入。候选地址经确认才填入。拒绝后仍可返回使用链接或地址。
- **M04.5 使用邀请链接、核对链接**　HandyWorkspace.invitation 内联展开私密输入，收起清空链接和错误。只接受 Android 现有带完整证书指纹的邀请格式。
- **M05.2 本机备注、修改本机代号**　DeviceNameEditor 从备注入口优先显示代号，可清空且仅本机使用。待确认归属正式名称，Android 未提供远端拒绝标志。
- **M05.3 共享发现**　DeviceNameEditor 从共享入口优先显示开关，保存才写 DeviceNameBook，关闭清除对应发现。跨设备共享需 Android 10 及以上。
- **M06.1 连接方式、优先直连**　HandyWorkspace.modes 显示当前地址及虚拟局域网提示。Android 已采用直接连接，未添加无实际作用的代理开关。
- **M06.4 联调与诊断**　HandyWorkspace 与 ConnectionCheck 仅对已配对 Handy PC 的受支持状态通道做一次用户确认的 TCP、TLS 和 hello 核对，随后断开。不发送身份，不提供未支持的临时 Windows 测试。
- **M06.5 本次连接诊断**　ConnectionCheck 在本机内存记录本次 TCP、TLS、hello 及结束时间，PcPairActivity 计入人工核对。普通桌面连接仍仅提供原错误阶段。
- **M07.2 画面策略、桌面分辨率**　PictureSettings 原始分辨率及 Windows 尺寸按已验证能力显示，Mac 隐藏。普通桌面另保留原始与 1080p 及跟随项。
- **M07.5 移除这台电脑的配对、确认移除、取消**　PcPairActivity.confirmRemoval 使用 66 图底、取消和确认移除，复核会话。Handy PC 只删本机记录，普通桌面依原协议向主机解除配对。
- **M08.1 设置、完成**　WorkspaceTools 分组卡片依次为本机与连接、远程桌面、共享剪贴板、输入与操作、关于。Android 选项、设备与连接、应用串流另放在共同分组后。完成回目录。
- **M08.3 画质与流量**　StreamProfiles 将默认画质与流量控制分组，分别选择策略、码率上限。普通桌面保留独立配置和自动限速，位于 Android 选项。两条路径都注明下次连接生效，文件流量独算。
- **M08.5 共享剪贴板**　WorkspaceTools 与 DesktopCopySync 使用 mac_clipboard_sync，缺省平板开、手机关。仅同步获准的前台 Mac 桌面。
- **M12.2 信号、切换电脑**　TabletSessionTools 使用 48 + 56 分区，左 12、顶 10、右留 94，三边吸附，无管理器隐藏切机。Android 14 以上用高对比度提高不透明度。
- **M13.4 详细诊断内容**　OfficeVideoSurface 将解码后被替换的计数与画面等待样本分开，任一有数据即可显示。MediaCodec 直接输出 Surface，没有 Apple 的独立 RGB 转色采样和合并计数。切机及过期清空。
- **M15.5 移动、缩放与拖拽中**　DragBadge 使用 108 × 42、圆角 21 和 16 字号，按安全区及短画面避让落点，不拦截触摸。TrackpadTouch 在真拖拽时只触发一次 Android 长按触感。
- **M16.1 点输入**　InputDock.keyboard 聚焦 1×1 不可点的 LiveImeView，44 dp 单行保留已授权的安卓光标放大。LiveIme 先处理本地组字和退格。
- **M16.6 收起键盘、弹出键盘**　InputDock 会话栏、兼容栏与应用串流共用完整键盘加下折角图标和 44 dp 热区。停靠后显示键盘加上折角徽标。OfficeToolbar 在 Android 6 及以上区分输入法临时占位和真实小窗口，Android 11 起另做 150 毫秒收起核验，早期系统依赖返回和失焦。
- **M16.8 系统粘贴、回车、退格**　LiveImeView 拦截独立粘贴和输入法文档插入，组字期间不触发。InputDock.Host.document 经 ControlPanel 校验焦点与授权，原样转交空格、制表符和换行。
- **M17.4 配列与配色**　DesktopKeyboard.sizeHeader 在 320 dp 起的标准栏保留 12 dp 外边距和 4 dp 间距。370 dp 以下缩为「配色」。Android 可选操作栏或更小窗口空间不足时保留 44 dp 图标与读屏名，进入配色页前清空待发修饰键。
- **M17.6 粘贴本机文字、剪贴板**　DesktopKeyboard 使用 Android 本机粘贴图标 44×44 和「剪贴板」58×44，未授权时同时隐藏。退回功能栏、切机或重新授权后旧按钮失效。InputDock 额外操作页也撤下本机粘贴，保留远端快捷键。iOS 15 用文字，16 起的虚线仅在设计样图标注系统槽位。
- **M18.2 平台、试按**　Windows 在左，Mac 在右。默认仅一排左 Shift、A、C、V、主回车，键高 52 dp、宽至少 44 dp。左 Shift 切换高亮，其他按键或切换平台清除。Windows 显示 Enter，Mac 符号回车用随键帽变色的单色折返矢量，保留英文与自定义键帽。可用高度达 480 dp 固定平台和试按区，更矮时整页滚动。另有默认折叠的 13 键 Android 扩展，试按仅本机生效。
- **M19.4 添加快捷键**　ShortcutList 固定 50 dp 添加快捷键，使用加号矢量。安卓 ComboLibrary 同平台的快捷键和多步操作合计上限 48，保留现有数据规则。
- **M19.8 按键分组**　ShortcutKeyboard 五组键帽按 6 dp 格距和 92/44 dp 最小宽度排布，方向键使用矢量图。手输和常用组合收在说明下的更多输入方式，不挤占首行。多步分步编辑保留直接输入。
- **M22.1 将新复制的文字同步到 Mac**　DesktopCopySync 只在前台、已配对且允许剪贴板的 Mac 桌面监听新文字，延迟 180 ms 合并通知。平板默认开，手机默认关，Android 8 以下只支持手动粘贴。
- **M22.3 剪贴板、粘贴本机文字、读远端文字**　DesktopClipboardEditor 已有草稿先确认读取并替换，未提供纯文字读取时置灰读远端并说明仍可写入。Windows 主机要求 clipboard-text-read-v1，Mac 也核对授权。系统粘贴使用 Android 接口，切换会话后丢弃迟到结果。
- **M23.1 语音输入、中文输出**　SpeechPanel 与 SpeechUi.Sheet 在选用本机 Whisper、有离线模型且 Android 10 以上时显示中文输出，录音、识别中不可切换。缺少模型时提示系统听写或键盘输入，保留用户配置的服务。
- **M23.3 结束并识别、取消**　SpeechUi 显示剩余秒数，本机模型显示结束并识别和本机识别中，可随时取消。系统识别及用户选用的服务采用各自停止和授权流程。
- **M24.5 打开旧版传输目录、上传文件、刷新目录、刷新核对、刷新位置**　FileTransferActivity 进入可写目录后才提供上传，先确认目标，也可更换目录。刷新位置重读权限，刷新核对不重传。旧协议仍直接进入唯一传输目录。
- **M24.8 兼容文件设备页**　HandyWorkspace 保留设置内兼容文件设备页，支持搜索清除、地址、文件权限及返回电脑。普通桌面无独立文件授权申请。
- **M26.3 兼容工具、全屏、工具栏**　OfficeToolbar 仅在小窗口、特大字号、临时或非桌面等条件使用兼容栏。平板头高 48、把手 44 × 60，窄屏固定操作使用带读屏名的独立图形，宽屏恢复图文。纯鼠标、纯文字和双向剪贴板保留实时状态，连接状态柱形区分显示与隐藏。旧串流入口的键盘折叠也改用同一键盘图形和 44 dp 热区。 LocalZoomDialog 参照 Apple 87 兼容查看面板，定位光标、缩小、放大与调整入口均有矢量图标。普通悬浮栏长按画面进入本机选项，兼容工具从画面进入。
- **M26.17 旧触控板与体感**　OfficeCompactTools 仅在有控制权的普通手机兼容桌面提供浮动和全屏触控板。Android 体感保留独立鼠标中的传感器校准与防抖，未增加 Apple 旧版按住采样入口或复制其采样系数。
- **M26.19 统计明细**　SessionOverlay 的本次流量、画面接收、可用的视频诊断、通道往返与反馈记录送入同一滚动面板。Android 使用实际解码和呈现数据，不模拟 Apple 图层时间。无样本时等待，不跨会话沿用。
- **M27.4 会话名称**　OfficeSessionMenu.labels 给同名设备加序号，标签标题单行中间省略。Android 只保留确认暂停的连接，旧协议需先确认断开再切换，因此不显示仍推流的循环箭头标签。

## 逐控件实现和测试

### M01 我的电脑

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M01.1 我的电脑、设置 | [HandyWorkspace.java 906–978](../../patches/android.patch#L15189-L15261) | [WorkspaceParityTest 262](../../tests/android/tablet/WorkspaceParityTest.java#L262) |
| M01.2 电脑行 | [HandyWorkspace.java 1402–1491](../../patches/android.patch#L15685-L15774) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M01.3 共享发现 · 未配对 | [HandyWorkspace.java 1151–1191](../../patches/android.patch#L15434-L15474) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |
| M01.4 还没有电脑、没有符合条件的电脑 | [HandyWorkspace.java 1102–1150](../../patches/android.patch#L15385-L15433) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M01.5 添加电脑 | [HandyWorkspace.java 996–1027](../../patches/android.patch#L15279-L15310) | [WorkspaceParityTest 461](../../tests/android/tablet/WorkspaceParityTest.java#L461) |

### M02 设备状态、搜索与筛选

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M02.1 搜索电脑、清除搜索 | [HandyWorkspace.java 929–969](../../patches/android.patch#L15212-L15252) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M02.2 筛选设备 | [HandyWorkspace.java 1999–2007](../../patches/android.patch#L16282-L16290) | [WorkspaceParityTest 383](../../tests/android/tablet/WorkspaceParityTest.java#L383) |
| M02.3 刷新已知设备状态 | [HandyWorkspace.java 382–450](../../patches/android.patch#L14665-L14733) | [WorkspaceParityTest 383](../../tests/android/tablet/WorkspaceParityTest.java#L383) |
| M02.4 设备状态 | [DesktopPresence.java 147–184](../../patches/android.patch#L8745-L8782) | [WorkspaceParityTest 334](../../tests/android/tablet/WorkspaceParityTest.java#L334) |
| M02.5 受限与身份异常 | [DesktopPresence.java 50–93](../../patches/android.patch#L8648-L8691) | [DesktopPresenceUiTest 143](../../tests/android/tablet/DesktopPresenceUiTest.java#L143) |

### M03 详情与设备选项

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M03.1 我的电脑、返回、设备详情 | [HandyWorkspace.java 1036–1064](../../patches/android.patch#L15319-L15347) | [WorkspaceParityTest 244](../../tests/android/tablet/WorkspaceParityTest.java#L244) |
| M03.2 固定这台电脑、取消固定 | [HandyWorkspace.java 1065–1074](../../patches/android.patch#L15348-L15357) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M03.3 设备选项 | [HandyWorkspace.java 1065–1100](../../patches/android.patch#L15348-L15383) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M03.4 设备预览、名称和状态 | [HandyWorkspace.java 1286–1339](../../patches/android.patch#L15569-L15622) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M03.5 连接桌面、切回桌面 | [HandyWorkspace.java 1340–1360](../../patches/android.patch#L15623-L15643) | [WorkspaceParityTest 1320](../../tests/android/tablet/WorkspaceParityTest.java#L1320) |
| M03.6 鼠标与键盘、文件传输 | [HandyWorkspace.java 1361–1374](../../patches/android.patch#L15644-L15657) | [TabletUiTest 1068](../../tests/android/tablet/TabletUiTest.java#L1068) |
| M03.7 画面、修改名称、本机备注、共享发现 | [HandyWorkspace.java 1564–1584](../../patches/android.patch#L15847-L15867) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M03.8 连接方式、邀请与诊断、重新授权、移除配对 | [HandyWorkspace.java 1584–1619](../../patches/android.patch#L15867-L15902) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |

### M04 添加电脑与扫描

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M04.1 取消、添加电脑 | [HandyWorkspace.java 1770–1817](../../patches/android.patch#L16053-L16100) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.2 输入电脑地址、继续 | [HandyWorkspace.java 1773–1804](../../patches/android.patch#L16056-L16087) | [WorkspaceParityTest 461](../../tests/android/tablet/WorkspaceParityTest.java#L461) |
| M04.3 扫描电脑上的二维码、停止扫描 | [QrScannerActivity.java 36–86](../../patches/android.patch#L33779-L33829) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.4 查找附近电脑、停止查找 | [HandyWorkspace.java 1963–1987](../../patches/android.patch#L16246-L16270) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.5 使用邀请链接、核对链接 | [HandyWorkspace.java 1880–1952](../../patches/android.patch#L16163-L16235) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M04.6 核对被控电脑、使用此地址、重新选择 | [HandyWorkspace.java 1893–1935](../../patches/android.patch#L16176-L16218) | [WorkspaceParityTest 1586](../../tests/android/tablet/WorkspaceParityTest.java#L1586) |

### M05 改名、备注、共享发现

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M05.1 取消、本机名称或修改设备名称、保存 | [DeviceNameEditor.java 32–139](../../patches/android.patch#L9671-L9778) | [WorkspaceParityTest 599](../../tests/android/tablet/WorkspaceParityTest.java#L599) |
| M05.2 本机备注、修改本机代号 | [DeviceNameEditor.java 28–76](../../patches/android.patch#L9667-L9715) | [WorkspaceParityTest 599](../../tests/android/tablet/WorkspaceParityTest.java#L599) |
| M05.3 共享发现 | [DeviceNameEditor.java 141–167](../../patches/android.patch#L9780-L9806) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |
| M05.4 共享发现 · 未配对、已核对地址 | [HandyWorkspace.java 1192–1258](../../patches/android.patch#L15475-L15541) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |

### M06 连接方式、邀请与诊断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M06.1 连接方式、优先直连 | [HandyWorkspace.java 1740–1754](../../patches/android.patch#L16023-L16037) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M06.2 临时邀请、本次用途 | [PcPairActivity.java 176–228](../../patches/android.patch#L32230-L32282) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M06.3 本次核对安全码、机主已指定这台设备 | [PcPairActivity.java 185–254](../../patches/android.patch#L32239-L32308) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M06.4 联调与诊断 | [HandyWorkspace.java 1627–1680](../../patches/android.patch#L15910-L15963) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |
| M06.5 本次连接诊断 | [ConnectionCheck.java 21–91](../../patches/android.patch#L4976-L5046) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |

### M07 记忆画面与恢复授权

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M07.1 取消、画面、保存 | [PictureSettings.java 186–214](../../patches/android.patch#L33657-L33685) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.2 画面策略、桌面分辨率 | [PictureSettings.java 123–142](../../patches/android.patch#L33594-L33613) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.3 更多设置、远程画面刷新率 | [PictureSettings.java 143–192](../../patches/android.patch#L33614-L33663) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.4 重新授权 | [HandyWorkspace.java 1681–1738](../../patches/android.patch#L15964-L16021) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.5 移除这台电脑的配对、确认移除、取消 | [PcPairActivity.java 688–741](../../patches/android.patch#L32742-L32795) | [WorkspaceParityTest 687](../../tests/android/tablet/WorkspaceParityTest.java#L687) |

### M08 设置首页与画质

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M08.1 设置、完成 | [WorkspaceTools.java 40–84](../../patches/android.patch#L42311-L42355) | [WorkspaceParityTest 485](../../tests/android/tablet/WorkspaceParityTest.java#L485) |
| M08.2 本机名称、短暂断线后自动重连、界面外观 | [WorkspaceTools.java 185–193](../../patches/android.patch#L42456-L42464) | [AppleControlsTest 399](../../tests/android/tablet/AppleControlsTest.java#L399) |
| M08.3 画质与流量 | [StreamProfiles.java 54–148](../../patches/android.patch#L39165-L39259) | [WorkspaceParityTest 527](../../tests/android/tablet/WorkspaceParityTest.java#L527) |
| M08.4 工作模式 | [WorkspaceTools.java 267–289](../../patches/android.patch#L42538-L42560) | [AppleControlsTest 87](../../tests/android/tablet/AppleControlsTest.java#L87) |
| M08.5 共享剪贴板 | [WorkspaceTools.java 199–202](../../patches/android.patch#L42470-L42473) | [WorkspaceParityTest 558](../../tests/android/tablet/WorkspaceParityTest.java#L558) |
| M08.6 双指滚动、键盘打开时允许操作桌面 | [WorkspaceTools.java 203–207](../../patches/android.patch#L42474-L42478) | [TabletUiTest 515](../../tests/android/tablet/TabletUiTest.java#L515) |
| M08.7 快捷键设置、快捷操作、虚拟键盘、外接键盘 | [WorkspaceTools.java 208–213](../../patches/android.patch#L42479-L42484) | [DesktopKeyboardTest 1083](../../tests/android/tablet/DesktopKeyboardTest.java#L1083) |
| M08.8 关于、Handy | [WorkspaceTools.java 214–224](../../patches/android.patch#L42485-L42495) | [WorkspaceParityTest 485](../../tests/android/tablet/WorkspaceParityTest.java#L485) |

### M09 配对与首帧

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M09.1 正在连接桌面、正在连接电脑、正在连接文件 | [ConnectionScreen.java 43–161](../../patches/android.patch#L5140-L5258) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |
| M09.2 核对安全码 | [PcPairActivity.java 535–592](../../patches/android.patch#L32589-L32646) | [WorkspaceParityTest 1379](../../tests/android/tablet/WorkspaceParityTest.java#L1379) |
| M09.3 取消 | [ConnectionScreen.java 92–155](../../patches/android.patch#L5189-L5252) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |
| M09.4 首帧、正在等待新画面 | [OfficeActivity.java 1690–1721](../../patches/android.patch#L23761-L23792) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |

### M10 使用中与中断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M10.1 设备使用中 | [DesktopAlerts.java 31–104](../../patches/android.patch#L7161-L7234) | [AppleControlsTest 322](../../tests/android/tablet/AppleControlsTest.java#L322) |
| M10.2 正在核对、占用原因 | [DesktopReleaseDialog.java 37–87](../../patches/android.patch#L8968-L9018) | [SessionChromeParityTest 1463](../../tests/android/tablet/SessionChromeParityTest.java#L1463) |
| M10.3 返回、断开并连接 | [DesktopAlerts.java 92–128](../../patches/android.patch#L7222-L7258) | [SessionChromeParityTest 1503](../../tests/android/tablet/SessionChromeParityTest.java#L1503) |
| M10.4 连接中断、返回、重新连接 | [HandyWorkspace.java 93–152](../../patches/android.patch#L14376-L14435) | [WorkspaceParityTest 1015](../../tests/android/tablet/WorkspaceParityTest.java#L1015) |

### M11 恢复与切机

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M11.1 正在恢复桌面、取消 | [ConnectionScreen.java 187–227](../../patches/android.patch#L5284-L5324) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |
| M11.2 切换电脑、完成 | [OfficeSessionMenu.java 81–122](../../patches/android.patch#L29097-L29138) | [SessionChromeParityTest 2192](../../tests/android/tablet/SessionChromeParityTest.java#L2192) |
| M11.3 电脑行 | [OfficeSessionMenu.java 123–170](../../patches/android.patch#L29139-L29186) | [SessionChromeParityTest 2230](../../tests/android/tablet/SessionChromeParityTest.java#L2230) |
| M11.4 连接另一台电脑 | [OfficeSessionMenu.java 171–198](../../patches/android.patch#L29187-L29214) | [SessionChromeParityTest 2230](../../tests/android/tablet/SessionChromeParityTest.java#L2230) |
| M11.5 受限空间、仅显示 | [OfficeSessionMenu.java 81–160](../../patches/android.patch#L29097-L29176) | [SessionChromeParityTest 2192](../../tests/android/tablet/SessionChromeParityTest.java#L2192) |

### M12 沉浸桌面与浮动侧栏

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M12.1 全屏桌面 | [OfficeToolbar.java 256–337](../../patches/android.patch#L29965-L30046) | [TabletUiTest 132](../../tests/android/tablet/TabletUiTest.java#L132) |
| M12.2 信号、切换电脑 | [TabletSessionTools.java 63–151](../../patches/android.patch#L39390-L39478) | [SessionChromeParityTest 1109](../../tests/android/tablet/SessionChromeParityTest.java#L1109) |
| M12.3 展开工具栏 | [TabletSessionTools.java 267–292](../../patches/android.patch#L39594-L39619) | [SessionChromeParityTest 1109](../../tests/android/tablet/SessionChromeParityTest.java#L1109) |
| M12.4 断开连接 | [TabletSessionTools.java 249–266](../../patches/android.patch#L39576-L39593) | [SessionChromeParityTest 1162](../../tests/android/tablet/SessionChromeParityTest.java#L1162) |
| M12.5 画面 | [TabletSessionTools.java 402–470](../../patches/android.patch#L39729-L39797) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M12.6 鼠标 | [TabletSessionTools.java 686–728](../../patches/android.patch#L40013-L40055) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M12.7 输入 | [TabletSessionTools.java 98–139](../../patches/android.patch#L39425-L39466) | [TabletUiTest 607](../../tests/android/tablet/TabletUiTest.java#L607) |
| M12.8 外接键盘入口 | [TabletSessionTools.java 110–151](../../patches/android.patch#L39437-L39478) | [SessionChromeParityTest 2012](../../tests/android/tablet/SessionChromeParityTest.java#L2012) |
| M12.9 收起 | [TabletSessionTools.java 322–347](../../patches/android.patch#L39649-L39674) | [SessionChromeParityTest 1109](../../tests/android/tablet/SessionChromeParityTest.java#L1109) |

### M13 信号与详细诊断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M13.1 连接状态 | [DesktopTiming.java 13–52](../../patches/android.patch#L9075-L9114) | [TabletUiTest 315](../../tests/android/tablet/TabletUiTest.java#L315) |
| M13.2 连接状态、详细诊断、关闭 | [TabletSessionTools.java 779–856](../../patches/android.patch#L40106-L40183) | [SessionChromeParityTest 1376](../../tests/android/tablet/SessionChromeParityTest.java#L1376) |
| M13.3 TCP 往返、下载、接收帧率 | [TabletSessionTools.java 763–793](../../patches/android.patch#L40090-L40120) | [SessionChromeParityTest 1376](../../tests/android/tablet/SessionChromeParityTest.java#L1376) |
| M13.4 详细诊断内容 | [TabletSessionTools.java 916–953](../../patches/android.patch#L40243-L40280) | [SessionChromeParityTest 1440](../../tests/android/tablet/SessionChromeParityTest.java#L1440) |

### M14 画面、分辨率

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M14.1 画面、关闭面板 | [TabletSessionTools.java 402–482](../../patches/android.patch#L39729-L39809) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.2 办公优先、自动均衡、视频优先 | [TabletSessionTools.java 609–662](../../patches/android.patch#L39936-L39989) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.3 接收画面、调整分辨率 | [TabletSessionTools.java 609–663](../../patches/android.patch#L39936-L39990) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.4 还原画面 | [OfficeActivity.java 1006–1035](../../patches/android.patch#L23077-L23106) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.5 分辨率、返回画面 | [OfficeActivity.java 1089–1137](../../patches/android.patch#L23160-L23208) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |

### M15 鼠标、触控与拖拽

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M15.1 鼠标与触控 | [TabletSessionTools.java 452–504](../../patches/android.patch#L39779-L39831) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M15.2 使用鼠标、使用触控 | [TabletSessionTools.java 664–711](../../patches/android.patch#L39991-L40038) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M15.3 悬停、显示鼠标 | [OfficeActivity.java 1267–1304](../../patches/android.patch#L23338-L23375) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M15.4 光标大小 | [OfficeDesktopView.java 453–488](../../patches/android.patch#L28005-L28040) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M15.5 移动、缩放与拖拽中 | [DragBadge.java 32–119](../../patches/android.patch#L10679-L10766) | [SessionChromeParityTest 1632](../../tests/android/tablet/SessionChromeParityTest.java#L1632) |

### M16 系统输入与功能栏

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M16.1 点输入 | [InputDock.java 574–596](../../patches/android.patch#L17093-L17115) | [KeyboardParityTest 198](../../tests/android/tablet/KeyboardParityTest.java#L198) |
| M16.2 已保存快捷键 | [InputDock.java 505–544](../../patches/android.patch#L17024-L17063) | [KeyboardParityTest 300](../../tests/android/tablet/KeyboardParityTest.java#L300) |
| M16.3 快捷键设置 | [InputDock.java 149–157](../../patches/android.patch#L16668-L16676) | [KeyboardParityTest 642](../../tests/android/tablet/KeyboardParityTest.java#L642) |
| M16.4 打开电脑键盘、收起电脑键盘 | [InputDock.java 720–735](../../patches/android.patch#L17239-L17254) | [KeyboardParityTest 463](../../tests/android/tablet/KeyboardParityTest.java#L463) |
| M16.5 语音输入 | [InputDock.java 158–168](../../patches/android.patch#L16677-L16687) | [KeyboardParityTest 300](../../tests/android/tablet/KeyboardParityTest.java#L300) |
| M16.6 收起键盘、弹出键盘 | [InputDock.java 723–735](../../patches/android.patch#L17242-L17254) | [KeyboardParityTest 133](../../tests/android/tablet/KeyboardParityTest.java#L133) |
| M16.7 收起功能栏、展开功能栏 | [InputDock.java 170–188](../../patches/android.patch#L16689-L16707) | [KeyboardParityTest 300](../../tests/android/tablet/KeyboardParityTest.java#L300) |
| M16.8 系统粘贴、回车、退格 | [ControlPanel.java 732–763](../../patches/android.patch#L6243-L6274) | [KeyboardParityTest 671](../../tests/android/tablet/KeyboardParityTest.java#L671) |

### M17 电脑键盘

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M17.1 电脑键盘 | [DesktopKeyboard.java 77–96](../../patches/android.patch#L7981-L8000) | [TabletUiTest 542](../../tests/android/tablet/TabletUiTest.java#L542) |
| M17.2 主键盘、导航与数字 | [DesktopKeyboard.java 337–353](../../patches/android.patch#L8241-L8257) | [KeyboardParityTest 463](../../tests/android/tablet/KeyboardParityTest.java#L463) |
| M17.3 功能与数字、数字与菜单、104 键 | [DesktopKeyboard.java 257–278](../../patches/android.patch#L8161-L8182) | [DesktopKeyboardTest 267](../../tests/android/tablet/DesktopKeyboardTest.java#L267) |
| M17.4 配列与配色 | [DesktopKeyboard.java 169–225](../../patches/android.patch#L8073-L8129) | [KeyboardParityTest 463](../../tests/android/tablet/KeyboardParityTest.java#L463) |
| M17.5 取消、单独发送 | [DesktopKeyboard.java 317–328](../../patches/android.patch#L8221-L8232) | [KeyboardParityTest 928](../../tests/android/tablet/KeyboardParityTest.java#L928) |
| M17.6 粘贴本机文字、剪贴板 | [DesktopKeyboard.java 112–165](../../patches/android.patch#L8016-L8069) | [KeyboardParityTest 521](../../tests/android/tablet/KeyboardParityTest.java#L521) |
| M17.7 键帽 | [DesktopKeyboard.java 365–387](../../patches/android.patch#L8269-L8291) | [DesktopKeyboardTest 528](../../tests/android/tablet/DesktopKeyboardTest.java#L528) |

### M18 键盘外观与键帽

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M18.1 虚拟键盘、配列与配色 | [KeyboardSettings.java 57–134](../../patches/android.patch#L17676-L17753) | [DesktopKeyboardTest 1083](../../tests/android/tablet/DesktopKeyboardTest.java#L1083) |
| M18.2 平台、试按 | [DesktopKeyCap.java 164–182](../../patches/android.patch#L7788-L7806) | [DesktopKeyboardTest 1144](../../tests/android/tablet/DesktopKeyboardTest.java#L1144) |
| M18.3 键盘地区 | [KeyboardSettings.java 418–447](../../patches/android.patch#L18037-L18066) | [DesktopKeyboardTest 693](../../tests/android/tablet/DesktopKeyboardTest.java#L693) |
| M18.4 键盘配列 | [KeyboardSettings.java 406–417](../../patches/android.patch#L18025-L18036) | [DesktopKeyboardTest 624](../../tests/android/tablet/DesktopKeyboardTest.java#L624) |
| M18.5 按键下沉特效 | [KeyboardSettings.java 136–159](../../patches/android.patch#L17755-L17778) | [DesktopKeyboardTest 1024](../../tests/android/tablet/DesktopKeyboardTest.java#L1024) |
| M18.6 MacBook Neo、MacBook Air、MacBook Pro | [KeyboardSettings.java 448–492](../../patches/android.patch#L18067-L18111) | [DesktopKeyboardTest 960](../../tests/android/tablet/DesktopKeyboardTest.java#L960) |
| M18.7 键盘配色 | [KeyboardSettings.java 456–517](../../patches/android.patch#L18075-L18136) | [DesktopKeyboardTest 960](../../tests/android/tablet/DesktopKeyboardTest.java#L960) |
| M18.8 键帽文字、Shift 键、自定义键帽文字 | [KeyboardSettings.java 564–644](../../patches/android.patch#L18183-L18263) | [DesktopKeyboardTest 693](../../tests/android/tablet/DesktopKeyboardTest.java#L693) |

### M19 快捷键编辑

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M19.1 快捷键设置、取消、保存 | [ShortcutList.java 196–239](../../patches/android.patch#L35774-L35817) | [TabletUiTest 855](../../tests/android/tablet/TabletUiTest.java#L855) |
| M19.2 系统切换、暂无快捷键 | [ShortcutList.java 202–302](../../patches/android.patch#L35780-L35880) | [TabletUiTest 834](../../tests/android/tablet/TabletUiTest.java#L834) |
| M19.3 快捷键列表、删除 | [ShortcutList.java 303–350](../../patches/android.patch#L35881-L35928) | [TabletUiTest 855](../../tests/android/tablet/TabletUiTest.java#L855) |
| M19.4 添加快捷键 | [ShortcutList.java 273–303](../../patches/android.patch#L35851-L35881) | [TabletUiTest 855](../../tests/android/tablet/TabletUiTest.java#L855) |
| M19.5 添加快捷键、编辑快捷键、返回、完成 | [ShortcutList.java 362–414](../../patches/android.patch#L35940-L35992) | [KeyboardParityTest 732](../../tests/android/tablet/KeyboardParityTest.java#L732) |
| M19.6 名称（选填）、收起键盘 | [ComboEditor.java 51–152](../../patches/android.patch#L4027-L4128) | [KeyboardParityTest 732](../../tests/android/tablet/KeyboardParityTest.java#L732) |
| M19.7 选择按键、清空、修饰键 | [ShortcutKeyboard.java 51–111](../../patches/android.patch#L35135-L35195) | [KeyboardParityTest 269](../../tests/android/tablet/KeyboardParityTest.java#L269) |
| M19.8 按键分组 | [ShortcutKeyboard.java 193–271](../../patches/android.patch#L35277-L35355) | [KeyboardParityTest 712](../../tests/android/tablet/KeyboardParityTest.java#L712) |
| M19.9 删除快捷键 | [ShortcutList.java 257–285](../../patches/android.patch#L35835-L35863) | [KeyboardParityTest 900](../../tests/android/tablet/KeyboardParityTest.java#L900) |

### M20 外接键盘

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M20.1 按被控电脑设置键位 | [PhysicalKeyEditor.java 282–319](../../patches/android.patch#L33302-L33339) | [SessionChromeParityTest 1929](../../tests/android/tablet/SessionChromeParityTest.java#L1929) |
| M20.2 取消、自定义键位、保存 | [PhysicalKeyEditor.java 226–249](../../patches/android.patch#L33246-L33269) | [SessionChromeParityTest 1929](../../tests/android/tablet/SessionChromeParityTest.java#L1929) |
| M20.3 选择预设、修饰键 | [PhysicalKeyEditor.java 339–389](../../patches/android.patch#L33359-L33409) | [SessionChromeParityTest 1673](../../tests/android/tablet/SessionChromeParityTest.java#L1673) |
| M20.4 普通键、添加普通键、恢复默认 | [PhysicalKeyEditor.java 339–404](../../patches/android.patch#L33359-L33424) | [SessionChromeParityTest 1929](../../tests/android/tablet/SessionChromeParityTest.java#L1929) |
| M20.5 在桌面显示外接键盘开关 | [PhysicalKeyEditor.java 290–327](../../patches/android.patch#L33310-L33347) | [SessionChromeParityTest 2012](../../tests/android/tablet/SessionChromeParityTest.java#L2012) |
| M20.6 外接键、转发中 | [ExternalKeys.java 162–218](../../patches/android.patch#L10941-L10997) | [SessionChromeParityTest 1713](../../tests/android/tablet/SessionChromeParityTest.java#L1713) |

### M21 组合与快捷操作

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M21.1 快捷操作、我的组合、新建组合 | [ComboEditor.java 323–420](../../patches/android.patch#L4299-L4396) | [KeyboardParityTest 838](../../tests/android/tablet/KeyboardParityTest.java#L838) |
| M21.2 名称与步骤 | [ComboEditor.java 350–449](../../patches/android.patch#L4326-L4425) | [KeyboardParityTest 797](../../tests/android/tablet/KeyboardParityTest.java#L797) |
| M21.3 保存、删除 | [ComboEditor.java 617–673](../../patches/android.patch#L4593-L4649) | [KeyboardParityTest 900](../../tests/android/tablet/KeyboardParityTest.java#L900) |
| M21.4 操作类型、执行、停止 | [SessionActions.java 25–74](../../patches/android.patch#L34155-L34204) | [KeyboardParityTest 875](../../tests/android/tablet/KeyboardParityTest.java#L875) |

### M22 剪贴板

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M22.1 将新复制的文字同步到 Mac | [DesktopCopySync.java 34–102](../../patches/android.patch#L7542-L7610) | [AppleControlsTest 241](../../tests/android/tablet/AppleControlsTest.java#L241) |
| M22.2 复制、剪切、粘贴快捷键和系统粘贴 | [OfficeConnection.java 1364–1433](../../patches/android.patch#L27152-L27221) | [SessionChromeParityTest 1776](../../tests/android/tablet/SessionChromeParityTest.java#L1776) |
| M22.3 剪贴板、粘贴本机文字、读远端文字 | [DesktopClipboardEditor.java 43–112](../../patches/android.patch#L7326-L7395) | [DesktopClipboardEditorTest 91](../../tests/android/tablet/DesktopClipboardEditorTest.java#L91) |
| M22.4 剪贴板文字草稿、整段格式 | [DesktopClipboardEditor.java 66–120](../../patches/android.patch#L7349-L7403) | [DesktopClipboardEditorTest 115](../../tests/android/tablet/DesktopClipboardEditorTest.java#L115) |
| M22.5 写入远端剪贴板、复制纯文字到本机、取消 | [DesktopClipboardEditor.java 109–205](../../patches/android.patch#L7392-L7488) | [DesktopClipboardEditorTest 140](../../tests/android/tablet/DesktopClipboardEditorTest.java#L140) |

### M23 语音

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M23.1 语音输入、中文输出 | [SpeechUi.java 79–145](../../patches/android.patch#L38585-L38651) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.2 开始录音 | [SpeechPanel.java 239–329](../../patches/android.patch#L36917-L37007) | [AppleControlsTest 287](../../tests/android/tablet/AppleControlsTest.java#L287) |
| M23.3 结束并识别、取消 | [SpeechPanel.java 180–217](../../patches/android.patch#L36858-L36895) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.4 待确认文字、清空、确认发送 | [SpeechPanel.java 99–164](../../patches/android.patch#L36777-L36842) | [AppleControlsTest 287](../../tests/android/tablet/AppleControlsTest.java#L287) |

### M24 文件位置与目录

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M24.1 文件传输、关闭 | [FileTransferActivity.java 235–274](../../patches/android.patch#L12326-L12365) | [WorkspaceParityTest 1742](../../tests/android/tablet/WorkspaceParityTest.java#L1742) |
| M24.2 文件位置、所有位置、传输目录 | [FileTransferActivity.java 1442–1492](../../patches/android.patch#L13533-L13583) | [WorkspaceParityTest 1938](../../tests/android/tablet/WorkspaceParityTest.java#L1938) |
| M24.3 设备名称、上次传输结果 | [FileTransferActivity.java 265–289](../../patches/android.patch#L12356-L12380) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M24.4 多选、取消多选、本页全选、取消本页、下载 | [FileTransferActivity.java 1493–1558](../../patches/android.patch#L13584-L13649) | [WorkspaceParityTest 2037](../../tests/android/tablet/WorkspaceParityTest.java#L2037) |
| M24.5 打开旧版传输目录、上传文件、刷新目录、刷新核对、刷新位置 | [FileTransferActivity.java 1528–1576](../../patches/android.patch#L13619-L13667) | [WorkspaceParityTest 1697](../../tests/android/tablet/WorkspaceParityTest.java#L1697) |
| M24.6 上一级、所有位置、路径、只读 | [FileTransferActivity.java 484–525](../../patches/android.patch#L12575-L12616) | [WorkspaceParityTest 1938](../../tests/android/tablet/WorkspaceParityTest.java#L1938) |
| M24.7 位置、文件夹、文件、上一页、下一页 | [FileTransferActivity.java 1608–1675](../../patches/android.patch#L13699-L13766) | [WorkspaceParityTest 2004](../../tests/android/tablet/WorkspaceParityTest.java#L2004) |
| M24.8 兼容文件设备页 | [HandyWorkspace.java 906–1027](../../patches/android.patch#L15189-L15310) | [TabletUiTest 1028](../../tests/android/tablet/TabletUiTest.java#L1028) |

### M25 上传、下载与结果

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M25.1 上传文件、核对上传 | [FileTransferActivity.java 798–858](../../patches/android.patch#L12889-L12949) | [WorkspaceParityTest 1697](../../tests/android/tablet/WorkspaceParityTest.java#L1697) |
| M25.2 下载、核对下载、选保存位置 | [FileTransferActivity.java 682–759](../../patches/android.patch#L12773-L12850) | [WorkspaceParityTest 2037](../../tests/android/tablet/WorkspaceParityTest.java#L2037) |
| M25.3 正在上传、正在下载、取消 | [FileTransferActivity.java 1160–1235](../../patches/android.patch#L13251-L13326) | [WorkspaceParityTest 1786](../../tests/android/tablet/WorkspaceParityTest.java#L1786) |
| M25.4 待核对、收起提示、刷新核对 | [FileTransferActivity.java 1493–1585](../../patches/android.patch#L13584-L13676) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M25.5 传输结果、关闭 | [FileTransferActivity.java 970–1002](../../patches/android.patch#L13061-L13093) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |

### M26 非桌面模式与兼容入口

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M26.1 显示与控制、仅显示 | [OfficeActivity.java 2592–2622](../../patches/android.patch#L24663-L24693) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.2 仅控制、纯文字输入 | [ControlPanel.java 1160–1203](../../patches/android.patch#L6671-L6714) | [AppleControlsTest 202](../../tests/android/tablet/AppleControlsTest.java#L202) |
| M26.3 兼容工具、全屏、工具栏 | [OfficeToolbar.java 256–338](../../patches/android.patch#L29965-L30047) | [SessionChromeParityTest 569](../../tests/android/tablet/SessionChromeParityTest.java#L569) |
| M26.4 兼容快捷键 | [ControlPanel.java 811–868](../../patches/android.patch#L6322-L6379) | [AppleControlsTest 177](../../tests/android/tablet/AppleControlsTest.java#L177) |
| M26.5 触控手势说明 | [TrackpadInput.java 234–318](../../patches/android.patch#L40827-L40911) | [DragBadgeUiTest 264](../../tests/android/tablet/DragBadgeUiTest.java#L264) |
| M26.6 放大画面、调整缩放 | [OfficeActivity.java 1036–1059](../../patches/android.patch#L23107-L23130) | [SessionChromeParityTest 992](../../tests/android/tablet/SessionChromeParityTest.java#L992) |
| M26.7 本机查看 · 单指平移，双指缩放 | [LocalZoomDialog.java 41–79](../../patches/android.patch#L19906-L19944) | [SessionChromeParityTest 197](../../tests/android/tablet/SessionChromeParityTest.java#L197) |
| M26.8 定位光标 | [OfficeCursorOverlay.java 27–45](../../patches/android.patch#L27448-L27466) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.9 缩小、百分比、放大 | [LocalZoomDialog.java 81–100](../../patches/android.patch#L19946-L19965) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.10 还原 | [LocalZoomDialog.java 92–109](../../patches/android.patch#L19957-L19974) | [SessionChromeParityTest 166](../../tests/android/tablet/SessionChromeParityTest.java#L166) |
| M26.11 完成 | [LocalZoomDialog.java 97–166](../../patches/android.patch#L19962-L20031) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.12 本机平移与捏合 | [LocalZoomDialog.java 202–255](../../patches/android.patch#L20067-L20120) | [SessionChromeParityTest 300](../../tests/android/tablet/SessionChromeParityTest.java#L300) |
| M26.13 进入兼容工具 | [OfficeToolbar.java 235–267](../../patches/android.patch#L29944-L29976) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.14 窄屏兼容栏 | [OfficeCompactTools.java 140–228](../../patches/android.patch#L25445-L25533) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.15 画面与输入 | [OfficeCompactTools.java 288–348](../../patches/android.patch#L25593-L25653) | [SessionChromeParityTest 861](../../tests/android/tablet/SessionChromeParityTest.java#L861) |
| M26.16 鼠标、触控和光标 | [OfficeCursorOverlay.java 98–118](../../patches/android.patch#L27519-L27539) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.17 旧触控板与体感 | [OfficeCompactTools.java 127–138](../../patches/android.patch#L25432-L25443) | [SessionChromeParityTest 900](../../tests/android/tablet/SessionChromeParityTest.java#L900) |
| M26.18 连接统计 | [OfficeCompactTools.java 180–228](../../patches/android.patch#L25485-L25533) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.19 统计明细 | [OfficeCompactTools.java 372–409](../../patches/android.patch#L25677-L25714) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.20 旧平板竖屏操作区 | [OfficeToolbar.java 338–380](../../patches/android.patch#L30047-L30089) | [SessionChromeParityTest 722](../../tests/android/tablet/SessionChromeParityTest.java#L722) |

### M27 设备页会话标签

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M27.1 会话标签栏 | [HandyWorkspace.java 797–867](../../patches/android.patch#L15080-L15150) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.2 设备 | [HandyWorkspace.java 803–820](../../patches/android.patch#L15086-L15103) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.3 标签顺序与滚动 | [HandyWorkspace.java 821–841](../../patches/android.patch#L15104-L15124) | [WorkspaceParityTest 907](../../tests/android/tablet/WorkspaceParityTest.java#L907) |
| M27.4 会话名称 | [OfficeSessionMenu.java 62–80](../../patches/android.patch#L29078-L29096) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.5 关闭单台 | [HandyWorkspace.java 845–858](../../patches/android.patch#L15128-L15141) | [WorkspaceParityTest 1252](../../tests/android/tablet/WorkspaceParityTest.java#L1252) |
| M27.6 添加电脑 | [HandyWorkspace.java 860–867](../../patches/android.patch#L15143-L15150) | [WorkspaceParityTest 944](../../tests/android/tablet/WorkspaceParityTest.java#L944) |
| M27.7 切回桌面、仅显示 | [HandyWorkspace.java 2021–2038](../../patches/android.patch#L16304-L16321) | [WorkspaceParityTest 1320](../../tests/android/tablet/WorkspaceParityTest.java#L1320) |
| M27.8 后台、恢复 | [OfficeSessions.java 128–154](../../patches/android.patch#L29412-L29438) | [WorkspaceParityTest 1015](../../tests/android/tablet/WorkspaceParityTest.java#L1015) |
| M27.9 恢复失败、返回 | [HandyWorkspace.java 80–151](../../patches/android.patch#L14363-L14434) | [WorkspaceParityTest 1075](../../tests/android/tablet/WorkspaceParityTest.java#L1075) |
