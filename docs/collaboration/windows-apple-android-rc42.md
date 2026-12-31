# Android RC 42 与 Apple 101 的移动端核对

对照 [Apple 第 239 版的控件表](https://github.com/CroissanTTs/handy/blob/9035715d1d8cef23dfe3f0ae12896649e6faf0d0/docs/collaboration/handy-design-v2-controls.md)，按相同编号检查 27 组 175 项。138 项行为对齐，37 项存在平台或协议差异。这些数字只表示表内覆盖情况，模拟界面和合成数据不能证明实机体验。

## 快捷键设置

[手机竖屏](https://github.com/CroissanTTs/handy/blob/9035715d1d8cef23dfe3f0ae12896649e6faf0d0/docs/collaboration/handy-design-v2/editsphone.png) · [手机横屏](https://github.com/CroissanTTs/handy/blob/9035715d1d8cef23dfe3f0ae12896649e6faf0d0/docs/collaboration/handy-design-v2/editsside.png) · [平板竖屏](https://github.com/CroissanTTs/handy/blob/9035715d1d8cef23dfe3f0ae12896649e6faf0d0/docs/collaboration/handy-design-v2/edits.png) · [平板横屏](https://github.com/CroissanTTs/handy/blob/9035715d1d8cef23dfe3f0ae12896649e6faf0d0/docs/collaboration/handy-design-v2/editswide.png)

本次对照 Apple 100 第 238 版到 Apple 101 第 239 版的 11 行变更。M19.5 与 M19.7–9 只有原稿证据位置变动。通过 [Android 界面测试](../../tests/android/tablet/TabletUiTest.java) 分别测量 320×568、568×320、520×610 和 610×520 的列表，还覆盖了 440 dp 边界、拖动后旋转和保持未保存草稿。排序和改名只操作本机列表。

- **M16.2**　InputDock.favorite 只列当前目标已保存的快捷键，按保存顺序在重开后显示自动名或自定义名。旧的未命名条目也使用统一键名。14 sp、内距 12、间距 4、热区至少 44×44。组字和批次未结束时不执行，切机清除旧回调。
- **M16.3**　InputDock.openPanel 与 ControlPanel.showShortcutEditor 进入当前目标，Windows 和 Mac 分组排序。系统浮层不会主动取消编辑。关闭回调核对 panelGeneration，切换连接后的旧页不能重开输入。
- **M19.1**　ShortcutList 顶栏水平 18、垂直 6，居中标题与左右 44 dp 操作。宽至少 440 dp 且高不足 440 dp 时标题改为平台切换，垂直留 2 dp。取消询问未保存内容。保存前重新校验原配置，保护其他窗口的修改。
- **M19.2**　ShortcutList 平台分段内边距和间距 4，按钮高 44，选中为表面色。短横屏与取消和保存并排，其他尺寸位于标题下，两端各保留草稿。调整大小不重建列表。空态有键盘图形。
- **M19.3**　ShortcutList 只有当前组至少两项时显示手柄和提示。支持拖动排序，也能轻点 48 dp 手柄上移或下移，首尾只提供可用方向。点行编辑，滑动删除可撤销。标题下方列出完整键位，相同不重复。只改当前平台的草稿，保存后功能栏沿用新顺序。保留原名称和隐藏操作，不更改实体键映射。
- **M19.4**　平台差异。ShortcutList 固定 50 dp 添加快捷键，使用加号矢量。短横屏右侧按钮宽 160 dp，提示在左。安卓 ComboLibrary 同平台的快捷键和多步操作合计上限 48，保留现有数据规则。
- **M19.5**　ShortcutList.edit 和 ComboEditor.bindCompletion 保留原值，未选键时完成禁用，返回放弃本项，完成先回列表不写入。
- **M19.6**　ComboEditor 名称留空时按目标系统和选键顺序自动命名，以 + 连接按键，区分左右，单键显示键名。自定义名优先，上限 40 个 UTF-16 单元，清空后恢复预览。圆角 12，输入区与行高至少 50 dp，下折键盘图 23 dp、点击区 44×44。收起保留草稿。
- **M19.7**　ShortcutKeyboard 按 PCKeyLayout 的 Ctrl、Shift、Alt 或 Option、Win 或 Cmd 排列左右修饰键。重复点取消，至多五键且普通键可替换，空时禁用清空。
- **M19.8**　平台差异。ShortcutKeyboard 五组键帽按 6 dp 格距和 92/44 dp 最小宽度排布，方向键使用矢量图。手输和常用组合收在说明下的更多输入方式，不挤占首行。多步分步编辑保留直接输入。
- **M19.9**　ShortcutList 只为已有按键提供带垃圾桶的 48 dp 删除行。确认后回草稿列表，统一保存后生效。

## 同名设备、失焦与预览

- **M01.2**　HandyWorkspace.row 单栏 84、双栏 72，选中侧条 3×26。整行只选设备。OfficeTitles.distinct 按本地语言忽略大小写分组，按地址排序，重复地址再用原身份区分。使用「名称 · 序号」，跳过与真实名称冲突的编号。两页不靠显示名选目标。文件列表与会话切换时保留序号。
- **M02.3**　HandyWorkspace.refreshKnown 的 44×44 热区原位显示进度。仅查已配对且未连接的设备，保留旧标签。WorkspacePresence 遮挡时不发新查询，回前台复用 20 秒内的普通结果和 120 秒内的不支持结果。手动刷新绕过等待。
- **M02.4**　平台差异。HandyWorkspace.addState 复用 8 dp 圆点与文字，优先已连接。DesktopPresence 核验绑定、证书和 hello 后才可判不支持查询，详情仍可连接。普通串流心跳不能判空闲，未核实时显示状态未知。目录和详情引用同一目标的状态，离开目录停止刷新，解绑时清除监听。控制中或忙碌仍需连接时核实。
- **M03.4**　平台差异。HandyWorkspace.showHero 与 HandyDevices 按宽高装载头像，未保存才补地址，显示改名待确认。扫码核对在添加页，名称协议无拒绝状态。详情与行使用同一 Target，重绘时重新绑定徽标，上一台的回调不改变当前详情。
- **M09.4**　OfficeActivity.revealSession 首图与 controlsReady 分开，过渡页拦截触摸。短失焦保持单次等待，真正离开首次配对取消等待。未到首帧重新进入已保存的桌面须重新核对身份、权限，不沿用临时授权。
- **M10.4**　DesktopNotice 区分网络、被接管、身份和权限等八类结果。OfficeSessions 按电脑和原能力暂存恢复失败提示，回到设备页才呈现。正常暂停和切机不冒充接管，确认撤权后不自动重试。
- **M11.1**　ConnectionScreen 恢复时等 140 ms 再淡入 140 ms，减弱动态时直接显示。短失焦不触发重连动画。普通 Windows 仅同一身份与模式可用预览。Mac 受保护来源、Windows 登录或身份变化时无旧图。
- **M11.3**　OfficeSessionMenu 行高至少 48，左右 12，列表最高 260。切机先释放输入，确认暂停才保留会话。OfficeSessions 仅对有像素的预览计数，最多两张。取回有预览的桌面后清其余像素，其他设备仍保留各自视口。
- **M12.1**　OfficeToolbar 以 280×220 的安全区及能力决定布局，控件收放不更改桌面坐标。OfficeActivity 首次失焦释放按下状态，遮挡期间旧手势不能发送输入，切机后还要匹配当前界面与会话。
- **M16.1**　平台差异。InputDock.keyboard 聚焦 1×1 不可点的 LiveImeView，44 dp 单行保留已授权的安卓光标放大。LiveIme 先处理本地组字和退格。失焦结束组字。使用工具栏时回来只保留功能栏，系统键盘不抢焦点。
- **M16.4**　SessionArt77.Tool 保持键盘与 15×15 的 V 徽标及强调填充。短失焦不关闭电脑键盘，原页和双向滚动位置保留，清空修饰键。恢复后需要当前输入代次有效。
- **M17.1**　DesktopKeyboard.heightIn 保留 44 dp 栏，可用高度取 68%，下限 88，72 键上限 272，其余 316。双向滚动可以从键帽开始，滚动取消按键。换目标、配列和地区回主区，失焦或关闭作废旧点击。
- **M17.7**　DesktopKeys 以 44 dp 行高、44–72 dp 单位宽排布。DesktopKeyCap 为两类主机绘制四向箭头，Windows 空格键有字，Mac 留白。最多四个修饰键。设备不支持的键降至 36% 并禁用，按压动画不阻塞输入。完整矩形为热区，保留左右键名。遮挡时键盘拦截触控、从读屏隐藏，恢复后换一代点击监听。
- **M18.2**　平台差异。Windows 在左，Mac 在右。默认仅一排左 Shift、A、C、V、主回车，键高 52 dp、宽至少 44 dp。左 Shift 切换高亮，其他按键或切换平台清除。Windows 显示 Enter，Mac 符号回车用随键帽变色的单色折返矢量，保留英文与自定义键帽。可用高度达 480 dp 固定平台和试按区，更矮时整页滚动。另有默认折叠的 13 键 Android 扩展，试按仅本机生效。外观页的试按不依赖会话的控制权限。
- **M22.2**　刚连 Windows 或在电脑复制、剪切后，普通粘贴只发目标按键，不读取本机旧文字。识别已送出的左右 Control 或 Command 组合，尊重改键。Mac 保留未改键的 Control 加 V 别名。手机再次复制同文也等本次写入，确认后只发送目标粘贴键。明确选择本机和输入法原文单独处理。失焦、换机、撤权与过期回执都不补发。无可靠版本时保留明确的本机入口。窗口失焦作废本次粘贴上下文，回到前台不能续发旧按键。
- **M27.8**　OfficeActivity 在可暂停的已配对桌面失焦时释放输入，首次失焦满 2 秒暂停画面。本地操作弹窗不视作系统遮挡，切机与进入后台立即暂停。Mac 只保留视口，Windows 登录无预览。普通桌面等有效新帧、输入和焦点后恢复工具，不重放手势、文字或粘贴。

## 专项验证

- [同名设备、查询与退避](../../tests/android/tablet/DesktopPresenceUiTest.java) 覆盖已占用编号、系统遮挡、查询完成后复用和手动刷新。[电脑键盘](../../tests/android/tablet/DesktopKeyboardTest.java)及[键盘功能栏](../../tests/android/tablet/KeyboardParityTest.java)检查工具恢复、按键代次、读屏和本机试按。
- [连接生命周期](../../tests/java/OfficeActivityLifecycleTest.java)和[恢复模拟](../../tests/java/OfficeRecoveryUiTest.java)区分批准前、首图前、普通桌面、失焦 800 毫秒与 2 秒、直接后台、计时中途按 Home、撤权、切机和不支持暂停的连接。四个会话交替切换，Mac 视口不占图片名额，取回可用 Windows 预览时清除其他设备旧图。
- [实际 Android 图像对象](../../tests/android/tablet/PictureSettingsUiTest.java)在模拟运行库中核对清图保留视口。Mac 的受保护换源和 Windows 首次登录仍是两条路径。见 [RC 42 发布说明](../release-android-0.15.0-rc.42.md) 与 [登录兼容矩阵](windows-login-compatibility-100.md)。

## 保留差异的 37 项

- **M02.4 设备状态**　HandyWorkspace.addState 复用 8 dp 圆点与文字，优先已连接。DesktopPresence 核验绑定、证书和 hello 后才可判不支持查询，详情仍可连接。普通串流心跳不能判空闲，未核实时显示状态未知。目录和详情引用同一目标的状态，离开目录停止刷新，解绑时清除监听。控制中或忙碌仍需连接时核实。
- **M03.4 设备预览、名称和状态**　HandyWorkspace.showHero 与 HandyDevices 按宽高装载头像，未保存才补地址，显示改名待确认。扫码核对在添加页，名称协议无拒绝状态。详情与行使用同一 Target，重绘时重新绑定徽标，上一台的回调不改变当前详情。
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
- **M16.1 点输入**　InputDock.keyboard 聚焦 1×1 不可点的 LiveImeView，44 dp 单行保留已授权的安卓光标放大。LiveIme 先处理本地组字和退格。失焦结束组字。使用工具栏时回来只保留功能栏，系统键盘不抢焦点。
- **M16.6 收起键盘、弹出键盘**　InputDock 会话栏、兼容栏与应用串流共用完整键盘加下折角图标和 44 dp 热区。停靠后显示键盘加上折角徽标。OfficeToolbar 在 Android 6 及以上区分输入法临时占位和真实小窗口，Android 11 起另做 150 毫秒收起核验，早期系统依赖返回和失焦。
- **M16.8 系统粘贴、回车、退格**　LiveImeView 拦截独立粘贴和输入法文档插入，组字期间不触发。InputDock.Host.document 经 ControlPanel 校验焦点与授权，原样转交空格、制表符和换行。
- **M17.4 配列与配色**　DesktopKeyboard.sizeHeader 在 320 dp 起的标准栏保留 12 dp 外边距和 4 dp 间距。370 dp 以下缩为「配色」。Android 可选操作栏或更小窗口空间不足时保留 44 dp 图标与读屏名，进入配色页前清空待发修饰键。
- **M17.6 粘贴本机文字、剪贴板**　DesktopKeyboard 使用 Android 本机粘贴图标 44×44 和「剪贴板」58×44，未授权时同时隐藏。退回功能栏、切机或重新授权后旧按钮失效。InputDock 额外操作页也撤下本机粘贴，保留远端快捷键。iOS 15 用文字，16 起的虚线仅在设计样图标注系统槽位。
- **M18.2 平台、试按**　Windows 在左，Mac 在右。默认仅一排左 Shift、A、C、V、主回车，键高 52 dp、宽至少 44 dp。左 Shift 切换高亮，其他按键或切换平台清除。Windows 显示 Enter，Mac 符号回车用随键帽变色的单色折返矢量，保留英文与自定义键帽。可用高度达 480 dp 固定平台和试按区，更矮时整页滚动。另有默认折叠的 13 键 Android 扩展，试按仅本机生效。外观页的试按不依赖会话的控制权限。
- **M19.4 添加快捷键**　ShortcutList 固定 50 dp 添加快捷键，使用加号矢量。短横屏右侧按钮宽 160 dp，提示在左。安卓 ComboLibrary 同平台的快捷键和多步操作合计上限 48，保留现有数据规则。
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
| M01.1 我的电脑、设置 | [HandyWorkspace.java 914–986](../../patches/android.patch#L15301-L15373) | [WorkspaceParityTest 262](../../tests/android/tablet/WorkspaceParityTest.java#L262) |
| M01.2 电脑行 | [HandyWorkspace.java 1418–1507](../../patches/android.patch#L15805-L15894) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M01.3 共享发现 · 未配对 | [HandyWorkspace.java 1159–1199](../../patches/android.patch#L15546-L15586) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |
| M01.4 还没有电脑、没有符合条件的电脑 | [HandyWorkspace.java 1110–1158](../../patches/android.patch#L15497-L15545) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M01.5 添加电脑 | [HandyWorkspace.java 1004–1035](../../patches/android.patch#L15391-L15422) | [WorkspaceParityTest 461](../../tests/android/tablet/WorkspaceParityTest.java#L461) |

### M02 设备状态、搜索与筛选

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M02.1 搜索电脑、清除搜索 | [HandyWorkspace.java 937–977](../../patches/android.patch#L15324-L15364) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M02.2 筛选设备 | [HandyWorkspace.java 2016–2024](../../patches/android.patch#L16403-L16411) | [WorkspaceParityTest 383](../../tests/android/tablet/WorkspaceParityTest.java#L383) |
| M02.3 刷新已知设备状态 | [HandyWorkspace.java 386–454](../../patches/android.patch#L14773-L14841) | [WorkspaceParityTest 383](../../tests/android/tablet/WorkspaceParityTest.java#L383) |
| M02.4 设备状态 | [DesktopPresence.java 147–184](../../patches/android.patch#L8840-L8877) | [WorkspaceParityTest 334](../../tests/android/tablet/WorkspaceParityTest.java#L334) |
| M02.5 受限与身份异常 | [DesktopPresence.java 50–93](../../patches/android.patch#L8743-L8786) | [DesktopPresenceUiTest 170](../../tests/android/tablet/DesktopPresenceUiTest.java#L170) |

### M03 详情与设备选项

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M03.1 我的电脑、返回、设备详情 | [HandyWorkspace.java 1044–1072](../../patches/android.patch#L15431-L15459) | [WorkspaceParityTest 244](../../tests/android/tablet/WorkspaceParityTest.java#L244) |
| M03.2 固定这台电脑、取消固定 | [HandyWorkspace.java 1073–1082](../../patches/android.patch#L15460-L15469) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M03.3 设备选项 | [HandyWorkspace.java 1073–1108](../../patches/android.patch#L15460-L15495) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M03.4 设备预览、名称和状态 | [HandyWorkspace.java 1294–1347](../../patches/android.patch#L15681-L15734) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M03.5 连接桌面、切回桌面 | [HandyWorkspace.java 1348–1376](../../patches/android.patch#L15735-L15763) | [WorkspaceParityTest 1320](../../tests/android/tablet/WorkspaceParityTest.java#L1320) |
| M03.6 鼠标与键盘、文件传输 | [HandyWorkspace.java 1377–1390](../../patches/android.patch#L15764-L15777) | [TabletUiTest 1363](../../tests/android/tablet/TabletUiTest.java#L1363) |
| M03.7 画面、修改名称、本机备注、共享发现 | [HandyWorkspace.java 1580–1600](../../patches/android.patch#L15967-L15987) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M03.8 连接方式、邀请与诊断、重新授权、移除配对 | [HandyWorkspace.java 1600–1635](../../patches/android.patch#L15987-L16022) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |

### M04 添加电脑与扫描

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M04.1 取消、添加电脑 | [HandyWorkspace.java 1787–1834](../../patches/android.patch#L16174-L16221) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.2 输入电脑地址、继续 | [HandyWorkspace.java 1790–1821](../../patches/android.patch#L16177-L16208) | [WorkspaceParityTest 461](../../tests/android/tablet/WorkspaceParityTest.java#L461) |
| M04.3 扫描电脑上的二维码、停止扫描 | [QrScannerActivity.java 36–86](../../patches/android.patch#L34239-L34289) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.4 查找附近电脑、停止查找 | [HandyWorkspace.java 1980–2004](../../patches/android.patch#L16367-L16391) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.5 使用邀请链接、核对链接 | [HandyWorkspace.java 1897–1969](../../patches/android.patch#L16284-L16356) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M04.6 核对被控电脑、使用此地址、重新选择 | [HandyWorkspace.java 1910–1952](../../patches/android.patch#L16297-L16339) | [WorkspaceParityTest 1586](../../tests/android/tablet/WorkspaceParityTest.java#L1586) |

### M05 改名、备注、共享发现

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M05.1 取消、本机名称或修改设备名称、保存 | [DeviceNameEditor.java 32–139](../../patches/android.patch#L9766-L9873) | [WorkspaceParityTest 599](../../tests/android/tablet/WorkspaceParityTest.java#L599) |
| M05.2 本机备注、修改本机代号 | [DeviceNameEditor.java 28–76](../../patches/android.patch#L9762-L9810) | [WorkspaceParityTest 599](../../tests/android/tablet/WorkspaceParityTest.java#L599) |
| M05.3 共享发现 | [DeviceNameEditor.java 141–167](../../patches/android.patch#L9875-L9901) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |
| M05.4 共享发现 · 未配对、已核对地址 | [HandyWorkspace.java 1200–1266](../../patches/android.patch#L15587-L15653) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |

### M06 连接方式、邀请与诊断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M06.1 连接方式、优先直连 | [HandyWorkspace.java 1756–1771](../../patches/android.patch#L16143-L16158) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M06.2 临时邀请、本次用途 | [PcPairActivity.java 176–228](../../patches/android.patch#L32690-L32742) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M06.3 本次核对安全码、机主已指定这台设备 | [PcPairActivity.java 185–254](../../patches/android.patch#L32699-L32768) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M06.4 联调与诊断 | [HandyWorkspace.java 1643–1696](../../patches/android.patch#L16030-L16083) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |
| M06.5 本次连接诊断 | [ConnectionCheck.java 21–91](../../patches/android.patch#L5036-L5106) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |

### M07 记忆画面与恢复授权

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M07.1 取消、画面、保存 | [PictureSettings.java 186–214](../../patches/android.patch#L34117-L34145) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.2 画面策略、桌面分辨率 | [PictureSettings.java 123–142](../../patches/android.patch#L34054-L34073) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.3 更多设置、远程画面刷新率 | [PictureSettings.java 143–192](../../patches/android.patch#L34074-L34123) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.4 重新授权 | [HandyWorkspace.java 1697–1754](../../patches/android.patch#L16084-L16141) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.5 移除这台电脑的配对、确认移除、取消 | [PcPairActivity.java 688–741](../../patches/android.patch#L33202-L33255) | [WorkspaceParityTest 687](../../tests/android/tablet/WorkspaceParityTest.java#L687) |

### M08 设置首页与画质

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M08.1 设置、完成 | [WorkspaceTools.java 40–84](../../patches/android.patch#L43156-L43200) | [WorkspaceParityTest 485](../../tests/android/tablet/WorkspaceParityTest.java#L485) |
| M08.2 本机名称、短暂断线后自动重连、界面外观 | [WorkspaceTools.java 185–193](../../patches/android.patch#L43301-L43309) | [AppleControlsTest 399](../../tests/android/tablet/AppleControlsTest.java#L399) |
| M08.3 画质与流量 | [StreamProfiles.java 54–148](../../patches/android.patch#L39872-L39966) | [WorkspaceParityTest 527](../../tests/android/tablet/WorkspaceParityTest.java#L527) |
| M08.4 工作模式 | [WorkspaceTools.java 267–289](../../patches/android.patch#L43383-L43405) | [AppleControlsTest 87](../../tests/android/tablet/AppleControlsTest.java#L87) |
| M08.5 共享剪贴板 | [WorkspaceTools.java 199–202](../../patches/android.patch#L43315-L43318) | [WorkspaceParityTest 558](../../tests/android/tablet/WorkspaceParityTest.java#L558) |
| M08.6 双指滚动、键盘打开时允许操作桌面 | [WorkspaceTools.java 203–207](../../patches/android.patch#L43319-L43323) | [TabletUiTest 521](../../tests/android/tablet/TabletUiTest.java#L521) |
| M08.7 快捷键设置、快捷操作、虚拟键盘、外接键盘 | [WorkspaceTools.java 208–213](../../patches/android.patch#L43324-L43329) | [DesktopKeyboardTest 1083](../../tests/android/tablet/DesktopKeyboardTest.java#L1083) |
| M08.8 关于、Handy | [WorkspaceTools.java 214–224](../../patches/android.patch#L43330-L43340) | [WorkspaceParityTest 485](../../tests/android/tablet/WorkspaceParityTest.java#L485) |

### M09 配对与首帧

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M09.1 正在连接桌面、正在连接电脑、正在连接文件 | [ConnectionScreen.java 43–161](../../patches/android.patch#L5200-L5318) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |
| M09.2 核对安全码 | [PcPairActivity.java 535–592](../../patches/android.patch#L33049-L33106) | [WorkspaceParityTest 1379](../../tests/android/tablet/WorkspaceParityTest.java#L1379) |
| M09.3 取消 | [ConnectionScreen.java 92–155](../../patches/android.patch#L5249-L5312) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |
| M09.4 首帧、正在等待新画面 | [OfficeActivity.java 1769–1809](../../patches/android.patch#L23991-L24031) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |

### M10 使用中与中断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M10.1 设备使用中 | [DesktopAlerts.java 31–104](../../patches/android.patch#L7233-L7306) | [AppleControlsTest 322](../../tests/android/tablet/AppleControlsTest.java#L322) |
| M10.2 正在核对、占用原因 | [DesktopReleaseDialog.java 37–87](../../patches/android.patch#L9063-L9113) | [SessionChromeParityTest 1463](../../tests/android/tablet/SessionChromeParityTest.java#L1463) |
| M10.3 返回、断开并连接 | [DesktopAlerts.java 92–128](../../patches/android.patch#L7294-L7330) | [SessionChromeParityTest 1503](../../tests/android/tablet/SessionChromeParityTest.java#L1503) |
| M10.4 连接中断、返回、重新连接 | [HandyWorkspace.java 94–153](../../patches/android.patch#L14481-L14540) | [WorkspaceParityTest 1015](../../tests/android/tablet/WorkspaceParityTest.java#L1015) |

### M11 恢复与切机

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M11.1 正在恢复桌面、取消 | [ConnectionScreen.java 187–227](../../patches/android.patch#L5344-L5384) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |
| M11.2 切换电脑、完成 | [OfficeSessionMenu.java 81–122](../../patches/android.patch#L29510-L29551) | [SessionChromeParityTest 2192](../../tests/android/tablet/SessionChromeParityTest.java#L2192) |
| M11.3 电脑行 | [OfficeSessionMenu.java 123–170](../../patches/android.patch#L29552-L29599) | [SessionChromeParityTest 2230](../../tests/android/tablet/SessionChromeParityTest.java#L2230) |
| M11.4 连接另一台电脑 | [OfficeSessionMenu.java 171–210](../../patches/android.patch#L29600-L29639) | [SessionChromeParityTest 2230](../../tests/android/tablet/SessionChromeParityTest.java#L2230) |
| M11.5 受限空间、仅显示 | [OfficeSessionMenu.java 81–160](../../patches/android.patch#L29510-L29589) | [SessionChromeParityTest 2192](../../tests/android/tablet/SessionChromeParityTest.java#L2192) |

### M12 沉浸桌面与浮动侧栏

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M12.1 全屏桌面 | [OfficeToolbar.java 256–337](../../patches/android.patch#L30424-L30505) | [TabletUiTest 138](../../tests/android/tablet/TabletUiTest.java#L138) |
| M12.2 信号、切换电脑 | [TabletSessionTools.java 63–151](../../patches/android.patch#L40097-L40185) | [SessionChromeParityTest 1109](../../tests/android/tablet/SessionChromeParityTest.java#L1109) |
| M12.3 展开工具栏 | [TabletSessionTools.java 267–292](../../patches/android.patch#L40301-L40326) | [SessionChromeParityTest 1109](../../tests/android/tablet/SessionChromeParityTest.java#L1109) |
| M12.4 断开连接 | [TabletSessionTools.java 249–266](../../patches/android.patch#L40283-L40300) | [SessionChromeParityTest 1162](../../tests/android/tablet/SessionChromeParityTest.java#L1162) |
| M12.5 画面 | [TabletSessionTools.java 402–470](../../patches/android.patch#L40436-L40504) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M12.6 鼠标 | [TabletSessionTools.java 686–728](../../patches/android.patch#L40720-L40762) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M12.7 输入 | [TabletSessionTools.java 98–139](../../patches/android.patch#L40132-L40173) | [TabletUiTest 613](../../tests/android/tablet/TabletUiTest.java#L613) |
| M12.8 外接键盘入口 | [TabletSessionTools.java 110–151](../../patches/android.patch#L40144-L40185) | [SessionChromeParityTest 2012](../../tests/android/tablet/SessionChromeParityTest.java#L2012) |
| M12.9 收起 | [TabletSessionTools.java 322–347](../../patches/android.patch#L40356-L40381) | [SessionChromeParityTest 1109](../../tests/android/tablet/SessionChromeParityTest.java#L1109) |

### M13 信号与详细诊断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M13.1 连接状态 | [DesktopTiming.java 13–52](../../patches/android.patch#L9170-L9209) | [TabletUiTest 321](../../tests/android/tablet/TabletUiTest.java#L321) |
| M13.2 连接状态、详细诊断、关闭 | [TabletSessionTools.java 779–856](../../patches/android.patch#L40813-L40890) | [SessionChromeParityTest 1376](../../tests/android/tablet/SessionChromeParityTest.java#L1376) |
| M13.3 TCP 往返、下载、接收帧率 | [TabletSessionTools.java 763–793](../../patches/android.patch#L40797-L40827) | [SessionChromeParityTest 1376](../../tests/android/tablet/SessionChromeParityTest.java#L1376) |
| M13.4 详细诊断内容 | [TabletSessionTools.java 916–953](../../patches/android.patch#L40950-L40987) | [SessionChromeParityTest 1440](../../tests/android/tablet/SessionChromeParityTest.java#L1440) |

### M14 画面、分辨率

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M14.1 画面、关闭面板 | [TabletSessionTools.java 402–482](../../patches/android.patch#L40436-L40516) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.2 办公优先、自动均衡、视频优先 | [TabletSessionTools.java 609–662](../../patches/android.patch#L40643-L40696) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.3 接收画面、调整分辨率 | [TabletSessionTools.java 609–663](../../patches/android.patch#L40643-L40697) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.4 还原画面 | [OfficeActivity.java 1073–1104](../../patches/android.patch#L23295-L23326) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.5 分辨率、返回画面 | [OfficeActivity.java 1159–1207](../../patches/android.patch#L23381-L23429) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |

### M15 鼠标、触控与拖拽

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M15.1 鼠标与触控 | [TabletSessionTools.java 452–504](../../patches/android.patch#L40486-L40538) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M15.2 使用鼠标、使用触控 | [TabletSessionTools.java 664–711](../../patches/android.patch#L40698-L40745) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M15.3 悬停、显示鼠标 | [OfficeActivity.java 1337–1374](../../patches/android.patch#L23559-L23596) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M15.4 光标大小 | [OfficeDesktopView.java 453–488](../../patches/android.patch#L28418-L28453) | [TabletUiTest 1225](../../tests/android/tablet/TabletUiTest.java#L1225) |
| M15.5 移动、缩放与拖拽中 | [DragBadge.java 32–119](../../patches/android.patch#L10774-L10861) | [SessionChromeParityTest 1632](../../tests/android/tablet/SessionChromeParityTest.java#L1632) |

### M16 系统输入与功能栏

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M16.1 点输入 | [InputDock.java 575–597](../../patches/android.patch#L17217-L17239) | [KeyboardParityTest 198](../../tests/android/tablet/KeyboardParityTest.java#L198) |
| M16.2 已保存快捷键 | [InputDock.java 505–544](../../patches/android.patch#L17147-L17186) | [KeyboardParityTest 300](../../tests/android/tablet/KeyboardParityTest.java#L300) |
| M16.3 快捷键设置 | [InputDock.java 149–157](../../patches/android.patch#L16791-L16799) | [KeyboardParityTest 712](../../tests/android/tablet/KeyboardParityTest.java#L712) |
| M16.4 打开电脑键盘、收起电脑键盘 | [InputDock.java 748–763](../../patches/android.patch#L17390-L17405) | [KeyboardParityTest 533](../../tests/android/tablet/KeyboardParityTest.java#L533) |
| M16.5 语音输入 | [InputDock.java 158–168](../../patches/android.patch#L16800-L16810) | [KeyboardParityTest 300](../../tests/android/tablet/KeyboardParityTest.java#L300) |
| M16.6 收起键盘、弹出键盘 | [InputDock.java 751–763](../../patches/android.patch#L17393-L17405) | [KeyboardParityTest 133](../../tests/android/tablet/KeyboardParityTest.java#L133) |
| M16.7 收起功能栏、展开功能栏 | [InputDock.java 170–188](../../patches/android.patch#L16812-L16830) | [KeyboardParityTest 300](../../tests/android/tablet/KeyboardParityTest.java#L300) |
| M16.8 系统粘贴、回车、退格 | [ControlPanel.java 739–770](../../patches/android.patch#L6310-L6341) | [KeyboardParityTest 741](../../tests/android/tablet/KeyboardParityTest.java#L741) |

### M17 电脑键盘

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M17.1 电脑键盘 | [DesktopKeyboard.java 78–97](../../patches/android.patch#L8054-L8073) | [TabletUiTest 548](../../tests/android/tablet/TabletUiTest.java#L548) |
| M17.2 主键盘、导航与数字 | [DesktopKeyboard.java 360–376](../../patches/android.patch#L8336-L8352) | [KeyboardParityTest 533](../../tests/android/tablet/KeyboardParityTest.java#L533) |
| M17.3 功能与数字、数字与菜单、104 键 | [DesktopKeyboard.java 264–285](../../patches/android.patch#L8240-L8261) | [DesktopKeyboardTest 267](../../tests/android/tablet/DesktopKeyboardTest.java#L267) |
| M17.4 配列与配色 | [DesktopKeyboard.java 170–231](../../patches/android.patch#L8146-L8207) | [KeyboardParityTest 533](../../tests/android/tablet/KeyboardParityTest.java#L533) |
| M17.5 取消、单独发送 | [DesktopKeyboard.java 340–351](../../patches/android.patch#L8316-L8327) | [KeyboardParityTest 998](../../tests/android/tablet/KeyboardParityTest.java#L998) |
| M17.6 粘贴本机文字、剪贴板 | [DesktopKeyboard.java 113–166](../../patches/android.patch#L8089-L8142) | [KeyboardParityTest 591](../../tests/android/tablet/KeyboardParityTest.java#L591) |
| M17.7 键帽 | [DesktopKeyboard.java 388–410](../../patches/android.patch#L8364-L8386) | [DesktopKeyboardTest 528](../../tests/android/tablet/DesktopKeyboardTest.java#L528) |

### M18 键盘外观与键帽

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M18.1 虚拟键盘、配列与配色 | [KeyboardSettings.java 57–134](../../patches/android.patch#L17827-L17904) | [DesktopKeyboardTest 1083](../../tests/android/tablet/DesktopKeyboardTest.java#L1083) |
| M18.2 平台、试按 | [DesktopKeyCap.java 164–182](../../patches/android.patch#L7860-L7878) | [DesktopKeyboardTest 1144](../../tests/android/tablet/DesktopKeyboardTest.java#L1144) |
| M18.3 键盘地区 | [KeyboardSettings.java 418–447](../../patches/android.patch#L18188-L18217) | [DesktopKeyboardTest 693](../../tests/android/tablet/DesktopKeyboardTest.java#L693) |
| M18.4 键盘配列 | [KeyboardSettings.java 406–417](../../patches/android.patch#L18176-L18187) | [DesktopKeyboardTest 624](../../tests/android/tablet/DesktopKeyboardTest.java#L624) |
| M18.5 按键下沉特效 | [KeyboardSettings.java 136–159](../../patches/android.patch#L17906-L17929) | [DesktopKeyboardTest 1024](../../tests/android/tablet/DesktopKeyboardTest.java#L1024) |
| M18.6 MacBook Neo、MacBook Air、MacBook Pro | [KeyboardSettings.java 448–492](../../patches/android.patch#L18218-L18262) | [DesktopKeyboardTest 960](../../tests/android/tablet/DesktopKeyboardTest.java#L960) |
| M18.7 键盘配色 | [KeyboardSettings.java 456–517](../../patches/android.patch#L18226-L18287) | [DesktopKeyboardTest 960](../../tests/android/tablet/DesktopKeyboardTest.java#L960) |
| M18.8 键帽文字、Shift 键、自定义键帽文字 | [KeyboardSettings.java 564–644](../../patches/android.patch#L18334-L18414) | [DesktopKeyboardTest 693](../../tests/android/tablet/DesktopKeyboardTest.java#L693) |

### M19 快捷键编辑

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M19.1 快捷键设置、取消、保存 | [ShortcutList.java 247–291](../../patches/android.patch#L36290-L36334) | [TabletUiTest 861](../../tests/android/tablet/TabletUiTest.java#L861) |
| M19.2 系统切换、暂无快捷键 | [ShortcutList.java 254–352](../../patches/android.patch#L36297-L36395) | [TabletUiTest 840](../../tests/android/tablet/TabletUiTest.java#L840) |
| M19.3 快捷键列表、删除 | [ShortcutList.java 353–589](../../patches/android.patch#L36396-L36632) | [TabletUiTest 861](../../tests/android/tablet/TabletUiTest.java#L861) |
| M19.4 添加快捷键 | [ShortcutList.java 315–355](../../patches/android.patch#L36358-L36398) | [TabletUiTest 861](../../tests/android/tablet/TabletUiTest.java#L861) |
| M19.5 添加快捷键、编辑快捷键、返回、完成 | [ShortcutList.java 601–655](../../patches/android.patch#L36644-L36698) | [KeyboardParityTest 802](../../tests/android/tablet/KeyboardParityTest.java#L802) |
| M19.6 名称（选填）、收起键盘 | [ComboEditor.java 51–178](../../patches/android.patch#L4032-L4159) | [KeyboardParityTest 802](../../tests/android/tablet/KeyboardParityTest.java#L802) |
| M19.7 选择按键、清空、修饰键 | [ShortcutKeyboard.java 51–111](../../patches/android.patch#L35595-L35655) | [KeyboardParityTest 269](../../tests/android/tablet/KeyboardParityTest.java#L269) |
| M19.8 按键分组 | [ShortcutKeyboard.java 193–271](../../patches/android.patch#L35737-L35815) | [KeyboardParityTest 782](../../tests/android/tablet/KeyboardParityTest.java#L782) |
| M19.9 删除快捷键 | [ShortcutList.java 303–333](../../patches/android.patch#L36346-L36376) | [KeyboardParityTest 970](../../tests/android/tablet/KeyboardParityTest.java#L970) |

### M20 外接键盘

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M20.1 按被控电脑设置键位 | [PhysicalKeyEditor.java 282–319](../../patches/android.patch#L33762-L33799) | [SessionChromeParityTest 1929](../../tests/android/tablet/SessionChromeParityTest.java#L1929) |
| M20.2 取消、自定义键位、保存 | [PhysicalKeyEditor.java 226–249](../../patches/android.patch#L33706-L33729) | [SessionChromeParityTest 1929](../../tests/android/tablet/SessionChromeParityTest.java#L1929) |
| M20.3 选择预设、修饰键 | [PhysicalKeyEditor.java 339–389](../../patches/android.patch#L33819-L33869) | [SessionChromeParityTest 1673](../../tests/android/tablet/SessionChromeParityTest.java#L1673) |
| M20.4 普通键、添加普通键、恢复默认 | [PhysicalKeyEditor.java 339–404](../../patches/android.patch#L33819-L33884) | [SessionChromeParityTest 1929](../../tests/android/tablet/SessionChromeParityTest.java#L1929) |
| M20.5 在桌面显示外接键盘开关 | [PhysicalKeyEditor.java 290–327](../../patches/android.patch#L33770-L33807) | [SessionChromeParityTest 2012](../../tests/android/tablet/SessionChromeParityTest.java#L2012) |
| M20.6 外接键、转发中 | [ExternalKeys.java 171–227](../../patches/android.patch#L11045-L11101) | [SessionChromeParityTest 1713](../../tests/android/tablet/SessionChromeParityTest.java#L1713) |

### M21 组合与快捷操作

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M21.1 快捷操作、我的组合、新建组合 | [ComboEditor.java 345–442](../../patches/android.patch#L4326-L4423) | [KeyboardParityTest 908](../../tests/android/tablet/KeyboardParityTest.java#L908) |
| M21.2 名称与步骤 | [ComboEditor.java 372–471](../../patches/android.patch#L4353-L4452) | [KeyboardParityTest 867](../../tests/android/tablet/KeyboardParityTest.java#L867) |
| M21.3 保存、删除 | [ComboEditor.java 638–700](../../patches/android.patch#L4619-L4681) | [KeyboardParityTest 970](../../tests/android/tablet/KeyboardParityTest.java#L970) |
| M21.4 操作类型、执行、停止 | [SessionActions.java 25–74](../../patches/android.patch#L34615-L34664) | [KeyboardParityTest 945](../../tests/android/tablet/KeyboardParityTest.java#L945) |

### M22 剪贴板

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M22.1 将新复制的文字同步到 Mac | [DesktopCopySync.java 34–102](../../patches/android.patch#L7614-L7682) | [AppleControlsTest 241](../../tests/android/tablet/AppleControlsTest.java#L241) |
| M22.2 复制、剪切、粘贴快捷键和系统粘贴 | [OfficeConnection.java 1448–1517](../../patches/android.patch#L27561-L27630) | [SessionChromeParityTest 1776](../../tests/android/tablet/SessionChromeParityTest.java#L1776) |
| M22.3 剪贴板、粘贴本机文字、读远端文字 | [DesktopClipboardEditor.java 43–112](../../patches/android.patch#L7398-L7467) | [DesktopClipboardEditorTest 91](../../tests/android/tablet/DesktopClipboardEditorTest.java#L91) |
| M22.4 剪贴板文字草稿、整段格式 | [DesktopClipboardEditor.java 66–120](../../patches/android.patch#L7421-L7475) | [DesktopClipboardEditorTest 115](../../tests/android/tablet/DesktopClipboardEditorTest.java#L115) |
| M22.5 写入远端剪贴板、复制纯文字到本机、取消 | [DesktopClipboardEditor.java 109–205](../../patches/android.patch#L7464-L7560) | [DesktopClipboardEditorTest 140](../../tests/android/tablet/DesktopClipboardEditorTest.java#L140) |

### M23 语音

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M23.1 语音输入、中文输出 | [SpeechUi.java 79–145](../../patches/android.patch#L39292-L39358) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.2 开始录音 | [SpeechPanel.java 239–329](../../patches/android.patch#L37624-L37714) | [AppleControlsTest 287](../../tests/android/tablet/AppleControlsTest.java#L287) |
| M23.3 结束并识别、取消 | [SpeechPanel.java 180–217](../../patches/android.patch#L37565-L37602) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.4 待确认文字、清空、确认发送 | [SpeechPanel.java 99–164](../../patches/android.patch#L37484-L37549) | [AppleControlsTest 287](../../tests/android/tablet/AppleControlsTest.java#L287) |

### M24 文件位置与目录

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M24.1 文件传输、关闭 | [FileTransferActivity.java 235–274](../../patches/android.patch#L12430-L12469) | [WorkspaceParityTest 1742](../../tests/android/tablet/WorkspaceParityTest.java#L1742) |
| M24.2 文件位置、所有位置、传输目录 | [FileTransferActivity.java 1442–1492](../../patches/android.patch#L13637-L13687) | [WorkspaceParityTest 1938](../../tests/android/tablet/WorkspaceParityTest.java#L1938) |
| M24.3 设备名称、上次传输结果 | [FileTransferActivity.java 265–289](../../patches/android.patch#L12460-L12484) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M24.4 多选、取消多选、本页全选、取消本页、下载 | [FileTransferActivity.java 1493–1558](../../patches/android.patch#L13688-L13753) | [WorkspaceParityTest 2037](../../tests/android/tablet/WorkspaceParityTest.java#L2037) |
| M24.5 打开旧版传输目录、上传文件、刷新目录、刷新核对、刷新位置 | [FileTransferActivity.java 1528–1576](../../patches/android.patch#L13723-L13771) | [WorkspaceParityTest 1697](../../tests/android/tablet/WorkspaceParityTest.java#L1697) |
| M24.6 上一级、所有位置、路径、只读 | [FileTransferActivity.java 484–525](../../patches/android.patch#L12679-L12720) | [WorkspaceParityTest 1938](../../tests/android/tablet/WorkspaceParityTest.java#L1938) |
| M24.7 位置、文件夹、文件、上一页、下一页 | [FileTransferActivity.java 1608–1675](../../patches/android.patch#L13803-L13870) | [WorkspaceParityTest 2004](../../tests/android/tablet/WorkspaceParityTest.java#L2004) |
| M24.8 兼容文件设备页 | [HandyWorkspace.java 914–1035](../../patches/android.patch#L15301-L15422) | [TabletUiTest 1323](../../tests/android/tablet/TabletUiTest.java#L1323) |

### M25 上传、下载与结果

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M25.1 上传文件、核对上传 | [FileTransferActivity.java 798–858](../../patches/android.patch#L12993-L13053) | [WorkspaceParityTest 1697](../../tests/android/tablet/WorkspaceParityTest.java#L1697) |
| M25.2 下载、核对下载、选保存位置 | [FileTransferActivity.java 682–759](../../patches/android.patch#L12877-L12954) | [WorkspaceParityTest 2037](../../tests/android/tablet/WorkspaceParityTest.java#L2037) |
| M25.3 正在上传、正在下载、取消 | [FileTransferActivity.java 1160–1235](../../patches/android.patch#L13355-L13430) | [WorkspaceParityTest 1786](../../tests/android/tablet/WorkspaceParityTest.java#L1786) |
| M25.4 待核对、收起提示、刷新核对 | [FileTransferActivity.java 1493–1585](../../patches/android.patch#L13688-L13780) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M25.5 传输结果、关闭 | [FileTransferActivity.java 970–1002](../../patches/android.patch#L13165-L13197) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |

### M26 非桌面模式与兼容入口

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M26.1 显示与控制、仅显示 | [OfficeActivity.java 2766–2796](../../patches/android.patch#L24988-L25018) | [TabletUiTest 1225](../../tests/android/tablet/TabletUiTest.java#L1225) |
| M26.2 仅控制、纯文字输入 | [ControlPanel.java 1171–1214](../../patches/android.patch#L6742-L6785) | [AppleControlsTest 202](../../tests/android/tablet/AppleControlsTest.java#L202) |
| M26.3 兼容工具、全屏、工具栏 | [OfficeToolbar.java 256–338](../../patches/android.patch#L30424-L30506) | [SessionChromeParityTest 569](../../tests/android/tablet/SessionChromeParityTest.java#L569) |
| M26.4 兼容快捷键 | [ControlPanel.java 818–878](../../patches/android.patch#L6389-L6449) | [AppleControlsTest 177](../../tests/android/tablet/AppleControlsTest.java#L177) |
| M26.5 触控手势说明 | [TrackpadInput.java 234–318](../../patches/android.patch#L41534-L41618) | [DragBadgeUiTest 264](../../tests/android/tablet/DragBadgeUiTest.java#L264) |
| M26.6 放大画面、调整缩放 | [OfficeActivity.java 1105–1128](../../patches/android.patch#L23327-L23350) | [SessionChromeParityTest 992](../../tests/android/tablet/SessionChromeParityTest.java#L992) |
| M26.7 本机查看 · 单指平移，双指缩放 | [LocalZoomDialog.java 41–79](../../patches/android.patch#L20057-L20095) | [SessionChromeParityTest 197](../../tests/android/tablet/SessionChromeParityTest.java#L197) |
| M26.8 定位光标 | [OfficeCursorOverlay.java 27–45](../../patches/android.patch#L27861-L27879) | [TabletUiTest 1225](../../tests/android/tablet/TabletUiTest.java#L1225) |
| M26.9 缩小、百分比、放大 | [LocalZoomDialog.java 81–100](../../patches/android.patch#L20097-L20116) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.10 还原 | [LocalZoomDialog.java 92–109](../../patches/android.patch#L20108-L20125) | [SessionChromeParityTest 166](../../tests/android/tablet/SessionChromeParityTest.java#L166) |
| M26.11 完成 | [LocalZoomDialog.java 97–166](../../patches/android.patch#L20113-L20182) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.12 本机平移与捏合 | [LocalZoomDialog.java 202–255](../../patches/android.patch#L20218-L20271) | [SessionChromeParityTest 300](../../tests/android/tablet/SessionChromeParityTest.java#L300) |
| M26.13 进入兼容工具 | [OfficeToolbar.java 235–267](../../patches/android.patch#L30403-L30435) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.14 窄屏兼容栏 | [OfficeCompactTools.java 140–228](../../patches/android.patch#L25770-L25858) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.15 画面与输入 | [OfficeCompactTools.java 288–348](../../patches/android.patch#L25918-L25978) | [SessionChromeParityTest 861](../../tests/android/tablet/SessionChromeParityTest.java#L861) |
| M26.16 鼠标、触控和光标 | [OfficeCursorOverlay.java 98–118](../../patches/android.patch#L27932-L27952) | [TabletUiTest 1225](../../tests/android/tablet/TabletUiTest.java#L1225) |
| M26.17 旧触控板与体感 | [OfficeCompactTools.java 127–138](../../patches/android.patch#L25757-L25768) | [SessionChromeParityTest 900](../../tests/android/tablet/SessionChromeParityTest.java#L900) |
| M26.18 连接统计 | [OfficeCompactTools.java 180–228](../../patches/android.patch#L25810-L25858) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.19 统计明细 | [OfficeCompactTools.java 372–409](../../patches/android.patch#L26002-L26039) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.20 旧平板竖屏操作区 | [OfficeToolbar.java 338–380](../../patches/android.patch#L30506-L30548) | [SessionChromeParityTest 722](../../tests/android/tablet/SessionChromeParityTest.java#L722) |

### M27 设备页会话标签

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M27.1 会话标签栏 | [HandyWorkspace.java 805–875](../../patches/android.patch#L15192-L15262) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.2 设备 | [HandyWorkspace.java 811–828](../../patches/android.patch#L15198-L15215) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.3 标签顺序与滚动 | [HandyWorkspace.java 829–849](../../patches/android.patch#L15216-L15236) | [WorkspaceParityTest 907](../../tests/android/tablet/WorkspaceParityTest.java#L907) |
| M27.4 会话名称 | [OfficeSessionMenu.java 62–80](../../patches/android.patch#L29491-L29509) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.5 关闭单台 | [HandyWorkspace.java 853–866](../../patches/android.patch#L15240-L15253) | [WorkspaceParityTest 1252](../../tests/android/tablet/WorkspaceParityTest.java#L1252) |
| M27.6 添加电脑 | [HandyWorkspace.java 868–875](../../patches/android.patch#L15255-L15262) | [WorkspaceParityTest 944](../../tests/android/tablet/WorkspaceParityTest.java#L944) |
| M27.7 切回桌面、仅显示 | [HandyWorkspace.java 2038–2057](../../patches/android.patch#L16425-L16444) | [WorkspaceParityTest 1320](../../tests/android/tablet/WorkspaceParityTest.java#L1320) |
| M27.8 后台、恢复 | [OfficeSessions.java 128–159](../../patches/android.patch#L29837-L29868) | [WorkspaceParityTest 1015](../../tests/android/tablet/WorkspaceParityTest.java#L1015) |
| M27.9 恢复失败、返回 | [HandyWorkspace.java 81–152](../../patches/android.patch#L14468-L14539) | [WorkspaceParityTest 1075](../../tests/android/tablet/WorkspaceParityTest.java#L1075) |
