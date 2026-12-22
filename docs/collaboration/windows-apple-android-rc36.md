# Android RC 36 对照 Apple 移动 92

本次核对以 [Apple 92 共用设计](https://github.com/CroissanTTs/handy/blob/44f96218b5150247130a8b0795f37c6110844ad9/docs/collaboration/handy-design-v2.md)、[逐控件表](https://github.com/CroissanTTs/handy/blob/44f96218b5150247130a8b0795f37c6110844ad9/docs/collaboration/handy-design-v2-controls.md)、[输入约定](https://github.com/CroissanTTs/handy/blob/44f96218b5150247130a8b0795f37c6110844ad9/docs/collaboration/apple-windows-controls.md)和 [Apple 移动源码](https://github.com/CroissanTTs/handy/tree/cc8a47d1af2146f940db39f443e87f7f8d93e3ff) 为依据。设计说明与旧截图不一致时采用新说明。

[Android 核对表](android-v2-controls.json)覆盖 27 组 175 项。138 项采用共用设计，37 项有系统、授权或既有功能差异。下面逐项列出差异，末尾索引提供源码和测试位置。这里核对了设计与实现，并未在同一台设备上逐像素对比两个系统。

## A-065 第二次核对

Apple 的 [d1d0b78](https://github.com/CroissanTTs/handy/commit/d1d0b782515ffeb4e77b5d31a23cc54521c0ced9) 更新了 M20.6 与 M22.2 的操作要求。已重新检查以下项目。

| 范围 | Android 行为 | 验证重点 |
| --- | --- | --- |
| **M02.2–4** | 全部设备、已配对、已固定。原位刷新只查已配对目标，新增设备另从添加页查找。 | 进度环、合并重复刷新、身份核对和旧端「不支持查询」。已连接项沿用会话状态。 |
| **M18.1–2** | 设置中默认显示 Windows，会话随被控平台。试按共用单色回车图形。 | Windows 86 键、Mac 中国大陆，配列和颜色保存在本机。弹出、收起和切换电脑键盘均使用矢量图形。 |
| **M20.6** | 点「外接键」进入「转发中」，再点或按 Command + 句号退出。失焦时释放。 | 检查右侧与左侧 Control、V 的显式映射，忽略长按重复，额外修饰键保留原含义。 |
| **M22.2** | 系统粘贴、Command + V 和控制 Mac 时的普通 Control + V 可用本机文字。 | 屏幕键帽和实体键均能触发。显式多步操作不重写。自动同步只写入，不按键。 |
| **M23.1** | 识别或录音期间不切换输出。 | 缺少本机模型时提示系统听写或键盘输入。 |
| **M26.5** | 双指先后触屏时，平行移动保留首段滚动，捏合只缩放本机画面。 | MotionEvent 与独立轨迹测试检查指针顺序、移动方向和抬起。 |

## 短文字写入

- Windows RC 32 常规接收端仅在已配对、当前可控并已允许剪贴板的分离会话上提供 `clipboard-input-v1`。临时共享不声明。写入前重新核对会话和本机权限。与旧剪贴板写入互斥，接收端不自动按键。
- Android RC 36 先确认目标身份、授权、前台与能力。短文字上限为 UTF-8 原文 4,096 字节、实际 JSON 8,192 字节。保留原有空格、换行、组合字符和表情。无效字符、空值、重复或额外字段均不接受。旧端、长文、格式与读取维持独立通道。
- 同一电脑上相同版本且原文一致的自动同步还未结束时，主动粘贴复用这次写入。只在原输入流收到对应 UUID 的成功回执且会话仍有效时发送一次组合键。短文字等待上限 4 秒。拒绝、切后台、切换电脑、移除配对、超时、错误回执与断开均不自动改走另一通道重发。不记录剪贴板正文。
- Windows 控制端保留原独立通道。已安装的 Apple 移动版 92 使用原通道。下表计时覆盖 Android 发往 Windows 和模拟 Mac 的情况，Apple 后续开发代码见 [W-069 回执](#w-069-联调结果)。

## 本机合成计时

运行 [计时用例](../../tests/android_clipboard_timing.py) 中的 `python -m pytest -q -s tests/android_clipboard_timing.py`。JVM 运行 Android 粘贴逻辑。接收端为 Windows 的测试服务，模拟 Mac 的行只改变目标平台和按键预期。TLS 字节流双向各延迟半个往返，配对、主画面、输入连接已就绪。计时自通知 JVM 开始，至模拟目标收到最后一个松键事件结束。每组预热一次再取五次中位数，单位均为毫秒。未给本机 TCP 建连另加延迟，未计真实系统剪贴板和应用处理时间。

| 目标 | 场景 | 设定往返 | 独立剪贴板连接 | 复用输入连接 |
| --- | --- | ---: | ---: | ---: |
| Windows | 主动粘贴 | 4 | 40.99 | 12.35 |
| Windows | 主动粘贴 | 180 | 833.50 | 278.03 |
| 模拟 Mac | 主动粘贴 | 4 | 38.48 | 14.22 |
| 模拟 Mac | 与自动同步合并 | 4 | 41.21 | 13.99 |
| 模拟 Mac | 主动粘贴 | 180 | 834.14 | 276.76 |
| 模拟 Mac | 与自动同步合并 | 180 | 833.99 | 277.88 |

各样本均核对一次写入和完整的一次按键序列。短文字路径没有增加连接。参考 [Android 发送与互操作](../../tests/test_android_paste_confirmed.py) 和 [Windows 接收与权限](../../tests/test_pc_input_clipboard.py)。

## 手机与平板回归

Robolectric 离线测试每轮通过 270 项。334 个提供控件树的状态中检查了 7,762 个操作元素与 4,184 个文本布局，操作区域至少 44 × 44 dp。键盘展开、收起与电脑键盘切换的 76 个实例均有正确的图形。检查范围为测试中渲染的状态，不包含系统输入法内部界面。

三轮各 344 张基础图，其中 342 张三轮逐字节一致。两张图标选择页出现六个应用预览图形内部的边缘色值差异，范围未超出预览图，选中标记、文字与背景保持一致。补充的 78 张横竖屏、键盘和会话图两轮一致。这些都是合成画面。真机验收仍需在 Android、iPhone、iPad 比较相同目标和授权下的实际行为。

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

## W-069 联调结果

Apple 已在 [1d2d585](https://github.com/CroissanTTs/handy/commit/1d2d585b76751dbf5d6c8ff45e8d6cc8553fba87) 合入 Windows 短文字支持和下文两份联调补丁。Windows 端比对 5 份测试脚本，内容与交付版本一致。见 [Apple 回执和命令](https://github.com/CroissanTTs/handy/blob/9d56efbe6bea45fe8b70b1f055c4fa032a353a43/docs/collaboration/apple-windows-controls.md#w-069-移动端与-windows-短文字粘贴)。

| iPhone 或 iPad 控制端 | Windows 接收端 | 一轮连接总数 | 通过输入连接写入 |
| --- | --- | ---: | ---: |
| 已安装的移动 92 | RC 32 未声明新能力 | 6 | 0 |
| 移动 92 之后的开发代码 | RC 31 或 RC 32 未提供此能力 | 6 | 0 |
| 移动 92 之后的开发代码 | RC 32 已协商 | 4 | 2 |

数据来自 Apple 端的手机和平板合成回环。长文和短文各成功一次，第三次写入失败。每轮只有两次 Ctrl + V。连接总数包含配对、画面和输入，不代表设备的实测延迟。Apple 还验证了 Android RC 36 的 8 帧 H.264 可见区域与编码边界、仅查看和控制两种模式下保护画面的切换。原有 175 项控件和设计原图没有变化。

### 选择正确的验收版本

在 Apple 检出目录里打开 `docs/collaboration/handy-device-check.html`。本轮选 Windows RC 32 和 Android RC 36。iPad 到 Windows 可用 `#apple92-padpc-rc32a36`，Android 到 Windows、Mac 分别用 `#apple92-androidpc-rc32a36` 和 `#apple92-androidmac-rc32a36`。保留链接中的版本后缀，避免把本轮记录填到历史组合。验收时按实际安装的构建选择，分别记录系统授权和文字出现时间。

[窄屏版本选择补丁](../../patches/apple-92-device-check-compact.patch)适用于 Apple 9d56efb 的验收页和离线检查脚本。390 像素宽的常规字号下，选项末尾的 Android 版本号可能被截断。补丁只在 520 像素及以下缩短显示标签，保留两端版本号、历史选择值、记录和导出内容。在本机离线 Edge 中验证了 320、390、520、844 和 1,310 像素的切换，并复测 24 个新旧组合和 240 个 Apple 92 入口。该变更只用于验收工具。

## 交给 Mac 的离线核对

对应 Windows 和 Android 源码 [9022666](https://github.com/CroissanTTs/handy/commit/902266685c4d2f60a4e44bcf4ec3dc3dcb72a10b)。以下两个测试补丁均以 Apple 44f9621 为基线，已在 1d2d585 合入，无需重复应用。若复现旧版请先在干净的 Apple 工作树执行 `git apply --check`。Android 的补丁已包含 RC 35 入口，无需叠加旧补丁。Mac 已经更新相关脚本时只移植差异即可。两份补丁均不修改 Apple 应用，不启用共享。

- [Android 控件与接收锁核对](../../patches/apple-92-android-rc36-checks.patch)。SHA-256 为 `3032c89cf3aa0d0acf0e0a8e5192b42ea3a11f0bc3db79c6f914252e7a86c528`。执行 `python3 scripts/check-handy-mobile-controls.py --android-rc36`，再按现有锁屏合成流程选择 `--rc36 --policy video --video-rows`。20 个受核验的类中，变化限定为 ConfirmedPaste、OfficeAuth、OfficeConnection 和 PcIdentity。
- [Windows RC 32 合成入口](../../patches/apple-92-windows-rc32-checks.patch)。SHA-256 为 `ac295e385a49d088e682a8b8fd7b788ea41eefd9953dcb0d8af008ed0e3c7403`。原有 `--rc15-link --rc15-32 --paste-only` 保留独立剪贴板测试。只有在 Apple 控制端开始协商 Windows 的短文字路径后，再加 `--paste-input`。合成接收端此时明确模拟桌面可用，剪贴板和按键都在内存内测试。它要求一次长文独立传输、两个不同 UUID 的短文写入，含一次拒绝。共四个连接，两次 Ctrl + V。旧路径为六个连接，同样两次按键。原有 `--synthetic-surface` 仍锁定 RC 31。
- Apple 92 的 `PCSession.swift` 在 `PCFeatures` 中还判断 `macOS`，因此现有 iOS、iPadOS 连接 Windows 仍走旧通道。1d2d585 开始允许 Windows 目标，仍须满足常规已配对桌面、前台、原权限、分离输入及输入剪贴板能力。仅查看、首次配对、临时共享、缺少能力和旧端都应保持原行为。
- 本机复核了两个补丁在指定 Git 树的应用、Android 受核验类和 Apple LockViewer 的 Java 编译、54 项 Windows 版本选择与参数边界。另用两个本地 TLS 例子运行该补丁中的观察和粘贴断言，复用 Apple 的暂停与恢复检查，用 Python 测试客户端代替 Catalyst。没有编译 Swift 或运行真实 Apple 桌面。

## 逐控件实现和测试

### M01 我的电脑

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M01.1 我的电脑、设置 | [HandyWorkspace.java 906–978](../../patches/android.patch#L15146-L15218) | [WorkspaceParityTest 262](../../tests/android/tablet/WorkspaceParityTest.java#L262) |
| M01.2 电脑行 | [HandyWorkspace.java 1402–1491](../../patches/android.patch#L15642-L15731) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M01.3 共享发现 · 未配对 | [HandyWorkspace.java 1151–1191](../../patches/android.patch#L15391-L15431) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |
| M01.4 还没有电脑、没有符合条件的电脑 | [HandyWorkspace.java 1102–1150](../../patches/android.patch#L15342-L15390) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M01.5 添加电脑 | [HandyWorkspace.java 996–1027](../../patches/android.patch#L15236-L15267) | [WorkspaceParityTest 461](../../tests/android/tablet/WorkspaceParityTest.java#L461) |

### M02 设备状态、搜索与筛选

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M02.1 搜索电脑、清除搜索 | [HandyWorkspace.java 929–969](../../patches/android.patch#L15169-L15209) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M02.2 筛选设备 | [HandyWorkspace.java 1999–2007](../../patches/android.patch#L16239-L16247) | [WorkspaceParityTest 383](../../tests/android/tablet/WorkspaceParityTest.java#L383) |
| M02.3 刷新已知设备状态 | [HandyWorkspace.java 382–450](../../patches/android.patch#L14622-L14690) | [WorkspaceParityTest 383](../../tests/android/tablet/WorkspaceParityTest.java#L383) |
| M02.4 设备状态 | [DesktopPresence.java 147–184](../../patches/android.patch#L8709-L8746) | [WorkspaceParityTest 334](../../tests/android/tablet/WorkspaceParityTest.java#L334) |
| M02.5 受限与身份异常 | [DesktopPresence.java 50–93](../../patches/android.patch#L8612-L8655) | [DesktopPresenceUiTest 143](../../tests/android/tablet/DesktopPresenceUiTest.java#L143) |

### M03 详情与设备选项

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M03.1 我的电脑、返回、设备详情 | [HandyWorkspace.java 1036–1064](../../patches/android.patch#L15276-L15304) | [WorkspaceParityTest 244](../../tests/android/tablet/WorkspaceParityTest.java#L244) |
| M03.2 固定这台电脑、取消固定 | [HandyWorkspace.java 1065–1074](../../patches/android.patch#L15305-L15314) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M03.3 设备选项 | [HandyWorkspace.java 1065–1100](../../patches/android.patch#L15305-L15340) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M03.4 设备预览、名称和状态 | [HandyWorkspace.java 1286–1339](../../patches/android.patch#L15526-L15579) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M03.5 连接桌面、切回桌面 | [HandyWorkspace.java 1340–1360](../../patches/android.patch#L15580-L15600) | [WorkspaceParityTest 1320](../../tests/android/tablet/WorkspaceParityTest.java#L1320) |
| M03.6 鼠标与键盘、文件传输 | [HandyWorkspace.java 1361–1374](../../patches/android.patch#L15601-L15614) | [TabletUiTest 1068](../../tests/android/tablet/TabletUiTest.java#L1068) |
| M03.7 画面、修改名称、本机备注、共享发现 | [HandyWorkspace.java 1564–1584](../../patches/android.patch#L15804-L15824) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M03.8 连接方式、邀请与诊断、重新授权、移除配对 | [HandyWorkspace.java 1584–1619](../../patches/android.patch#L15824-L15859) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |

### M04 添加电脑与扫描

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M04.1 取消、添加电脑 | [HandyWorkspace.java 1770–1817](../../patches/android.patch#L16010-L16057) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.2 输入电脑地址、继续 | [HandyWorkspace.java 1773–1804](../../patches/android.patch#L16013-L16044) | [WorkspaceParityTest 461](../../tests/android/tablet/WorkspaceParityTest.java#L461) |
| M04.3 扫描电脑上的二维码、停止扫描 | [QrScannerActivity.java 36–86](../../patches/android.patch#L33569-L33619) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.4 查找附近电脑、停止查找 | [HandyWorkspace.java 1963–1987](../../patches/android.patch#L16203-L16227) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.5 使用邀请链接、核对链接 | [HandyWorkspace.java 1880–1952](../../patches/android.patch#L16120-L16192) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M04.6 核对被控电脑、使用此地址、重新选择 | [HandyWorkspace.java 1893–1935](../../patches/android.patch#L16133-L16175) | [WorkspaceParityTest 1586](../../tests/android/tablet/WorkspaceParityTest.java#L1586) |

### M05 改名、备注、共享发现

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M05.1 取消、本机名称或修改设备名称、保存 | [DeviceNameEditor.java 32–139](../../patches/android.patch#L9635-L9742) | [WorkspaceParityTest 599](../../tests/android/tablet/WorkspaceParityTest.java#L599) |
| M05.2 本机备注、修改本机代号 | [DeviceNameEditor.java 28–76](../../patches/android.patch#L9631-L9679) | [WorkspaceParityTest 599](../../tests/android/tablet/WorkspaceParityTest.java#L599) |
| M05.3 共享发现 | [DeviceNameEditor.java 141–167](../../patches/android.patch#L9744-L9770) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |
| M05.4 共享发现 · 未配对、已核对地址 | [HandyWorkspace.java 1192–1258](../../patches/android.patch#L15432-L15498) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |

### M06 连接方式、邀请与诊断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M06.1 连接方式、优先直连 | [HandyWorkspace.java 1740–1754](../../patches/android.patch#L15980-L15994) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M06.2 临时邀请、本次用途 | [PcPairActivity.java 176–228](../../patches/android.patch#L32024-L32076) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M06.3 本次核对安全码、机主已指定这台设备 | [PcPairActivity.java 185–254](../../patches/android.patch#L32033-L32102) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M06.4 联调与诊断 | [HandyWorkspace.java 1627–1680](../../patches/android.patch#L15867-L15920) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |
| M06.5 本次连接诊断 | [ConnectionCheck.java 21–91](../../patches/android.patch#L4981-L5051) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |

### M07 记忆画面与恢复授权

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M07.1 取消、画面、保存 | [PictureSettings.java 186–214](../../patches/android.patch#L33447-L33475) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.2 画面策略、桌面分辨率 | [PictureSettings.java 123–142](../../patches/android.patch#L33384-L33403) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.3 更多设置、远程画面刷新率 | [PictureSettings.java 143–192](../../patches/android.patch#L33404-L33453) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.4 重新授权 | [HandyWorkspace.java 1681–1738](../../patches/android.patch#L15921-L15978) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.5 移除这台电脑的配对、确认移除、取消 | [PcPairActivity.java 688–741](../../patches/android.patch#L32536-L32589) | [WorkspaceParityTest 687](../../tests/android/tablet/WorkspaceParityTest.java#L687) |

### M08 设置首页与画质

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M08.1 设置、完成 | [WorkspaceTools.java 40–84](../../patches/android.patch#L42101-L42145) | [WorkspaceParityTest 485](../../tests/android/tablet/WorkspaceParityTest.java#L485) |
| M08.2 本机名称、短暂断线后自动重连、界面外观 | [WorkspaceTools.java 185–193](../../patches/android.patch#L42246-L42254) | [AppleControlsTest 392](../../tests/android/tablet/AppleControlsTest.java#L392) |
| M08.3 画质与流量 | [StreamProfiles.java 54–148](../../patches/android.patch#L38955-L39049) | [WorkspaceParityTest 527](../../tests/android/tablet/WorkspaceParityTest.java#L527) |
| M08.4 工作模式 | [WorkspaceTools.java 267–289](../../patches/android.patch#L42328-L42350) | [AppleControlsTest 87](../../tests/android/tablet/AppleControlsTest.java#L87) |
| M08.5 共享剪贴板 | [WorkspaceTools.java 199–202](../../patches/android.patch#L42260-L42263) | [WorkspaceParityTest 558](../../tests/android/tablet/WorkspaceParityTest.java#L558) |
| M08.6 双指滚动、键盘打开时允许操作桌面 | [WorkspaceTools.java 203–207](../../patches/android.patch#L42264-L42268) | [TabletUiTest 515](../../tests/android/tablet/TabletUiTest.java#L515) |
| M08.7 快捷键设置、快捷操作、虚拟键盘、外接键盘 | [WorkspaceTools.java 208–213](../../patches/android.patch#L42269-L42274) | [DesktopKeyboardTest 1083](../../tests/android/tablet/DesktopKeyboardTest.java#L1083) |
| M08.8 关于、Handy | [WorkspaceTools.java 214–224](../../patches/android.patch#L42275-L42285) | [WorkspaceParityTest 485](../../tests/android/tablet/WorkspaceParityTest.java#L485) |

### M09 配对与首帧

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M09.1 正在连接桌面、正在连接电脑、正在连接文件 | [ConnectionScreen.java 43–161](../../patches/android.patch#L5145-L5263) | [SessionChromeParityTest 1537](../../tests/android/tablet/SessionChromeParityTest.java#L1537) |
| M09.2 核对安全码 | [PcPairActivity.java 535–592](../../patches/android.patch#L32383-L32440) | [WorkspaceParityTest 1379](../../tests/android/tablet/WorkspaceParityTest.java#L1379) |
| M09.3 取消 | [ConnectionScreen.java 92–155](../../patches/android.patch#L5194-L5257) | [SessionChromeParityTest 1537](../../tests/android/tablet/SessionChromeParityTest.java#L1537) |
| M09.4 首帧、正在等待新画面 | [OfficeActivity.java 1689–1720](../../patches/android.patch#L23663-L23694) | [SessionChromeParityTest 1537](../../tests/android/tablet/SessionChromeParityTest.java#L1537) |

### M10 使用中与中断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M10.1 设备使用中 | [DesktopAlerts.java 31–104](../../patches/android.patch#L7130-L7203) | [AppleControlsTest 315](../../tests/android/tablet/AppleControlsTest.java#L315) |
| M10.2 正在核对、占用原因 | [DesktopReleaseDialog.java 37–87](../../patches/android.patch#L8932-L8982) | [SessionChromeParityTest 1445](../../tests/android/tablet/SessionChromeParityTest.java#L1445) |
| M10.3 返回、断开并连接 | [DesktopAlerts.java 92–128](../../patches/android.patch#L7191-L7227) | [SessionChromeParityTest 1485](../../tests/android/tablet/SessionChromeParityTest.java#L1485) |
| M10.4 连接中断、返回、重新连接 | [HandyWorkspace.java 93–152](../../patches/android.patch#L14333-L14392) | [WorkspaceParityTest 1015](../../tests/android/tablet/WorkspaceParityTest.java#L1015) |

### M11 恢复与切机

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M11.1 正在恢复桌面、取消 | [ConnectionScreen.java 187–227](../../patches/android.patch#L5289-L5329) | [SessionChromeParityTest 1537](../../tests/android/tablet/SessionChromeParityTest.java#L1537) |
| M11.2 切换电脑、完成 | [OfficeSessionMenu.java 81–122](../../patches/android.patch#L28910-L28951) | [SessionChromeParityTest 2022](../../tests/android/tablet/SessionChromeParityTest.java#L2022) |
| M11.3 电脑行 | [OfficeSessionMenu.java 123–170](../../patches/android.patch#L28952-L28999) | [SessionChromeParityTest 2060](../../tests/android/tablet/SessionChromeParityTest.java#L2060) |
| M11.4 连接另一台电脑 | [OfficeSessionMenu.java 171–198](../../patches/android.patch#L29000-L29027) | [SessionChromeParityTest 2060](../../tests/android/tablet/SessionChromeParityTest.java#L2060) |
| M11.5 受限空间、仅显示 | [OfficeSessionMenu.java 81–160](../../patches/android.patch#L28910-L28989) | [SessionChromeParityTest 2022](../../tests/android/tablet/SessionChromeParityTest.java#L2022) |

### M12 沉浸桌面与浮动侧栏

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M12.1 全屏桌面 | [OfficeToolbar.java 256–337](../../patches/android.patch#L29778-L29859) | [TabletUiTest 132](../../tests/android/tablet/TabletUiTest.java#L132) |
| M12.2 信号、切换电脑 | [TabletSessionTools.java 63–151](../../patches/android.patch#L39180-L39268) | [SessionChromeParityTest 1092](../../tests/android/tablet/SessionChromeParityTest.java#L1092) |
| M12.3 展开工具栏 | [TabletSessionTools.java 267–292](../../patches/android.patch#L39384-L39409) | [SessionChromeParityTest 1092](../../tests/android/tablet/SessionChromeParityTest.java#L1092) |
| M12.4 断开连接 | [TabletSessionTools.java 249–266](../../patches/android.patch#L39366-L39383) | [SessionChromeParityTest 1144](../../tests/android/tablet/SessionChromeParityTest.java#L1144) |
| M12.5 画面 | [TabletSessionTools.java 402–470](../../patches/android.patch#L39519-L39587) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |
| M12.6 鼠标 | [TabletSessionTools.java 686–728](../../patches/android.patch#L39803-L39845) | [SessionChromeParityTest 1237](../../tests/android/tablet/SessionChromeParityTest.java#L1237) |
| M12.7 输入 | [TabletSessionTools.java 98–139](../../patches/android.patch#L39215-L39256) | [TabletUiTest 607](../../tests/android/tablet/TabletUiTest.java#L607) |
| M12.8 外接键盘入口 | [TabletSessionTools.java 110–151](../../patches/android.patch#L39227-L39268) | [SessionChromeParityTest 1842](../../tests/android/tablet/SessionChromeParityTest.java#L1842) |
| M12.9 收起 | [TabletSessionTools.java 322–347](../../patches/android.patch#L39439-L39464) | [SessionChromeParityTest 1092](../../tests/android/tablet/SessionChromeParityTest.java#L1092) |

### M13 信号与详细诊断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M13.1 连接状态 | [DesktopTiming.java 13–52](../../patches/android.patch#L9039-L9078) | [TabletUiTest 315](../../tests/android/tablet/TabletUiTest.java#L315) |
| M13.2 连接状态、详细诊断、关闭 | [TabletSessionTools.java 779–856](../../patches/android.patch#L39896-L39973) | [SessionChromeParityTest 1358](../../tests/android/tablet/SessionChromeParityTest.java#L1358) |
| M13.3 TCP 往返、下载、接收帧率 | [TabletSessionTools.java 763–793](../../patches/android.patch#L39880-L39910) | [SessionChromeParityTest 1358](../../tests/android/tablet/SessionChromeParityTest.java#L1358) |
| M13.4 详细诊断内容 | [TabletSessionTools.java 916–953](../../patches/android.patch#L40033-L40070) | [SessionChromeParityTest 1422](../../tests/android/tablet/SessionChromeParityTest.java#L1422) |

### M14 画面、分辨率

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M14.1 画面、关闭面板 | [TabletSessionTools.java 402–482](../../patches/android.patch#L39519-L39599) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |
| M14.2 办公优先、自动均衡、视频优先 | [TabletSessionTools.java 609–662](../../patches/android.patch#L39726-L39779) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |
| M14.3 接收画面、调整分辨率 | [TabletSessionTools.java 609–663](../../patches/android.patch#L39726-L39780) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |
| M14.4 还原画面 | [OfficeActivity.java 1005–1034](../../patches/android.patch#L22979-L23008) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |
| M14.5 分辨率、返回画面 | [OfficeActivity.java 1088–1136](../../patches/android.patch#L23062-L23110) | [SessionChromeParityTest 1175](../../tests/android/tablet/SessionChromeParityTest.java#L1175) |

### M15 鼠标、触控与拖拽

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M15.1 鼠标与触控 | [TabletSessionTools.java 452–504](../../patches/android.patch#L39569-L39621) | [SessionChromeParityTest 1237](../../tests/android/tablet/SessionChromeParityTest.java#L1237) |
| M15.2 使用鼠标、使用触控 | [TabletSessionTools.java 664–711](../../patches/android.patch#L39781-L39828) | [SessionChromeParityTest 1237](../../tests/android/tablet/SessionChromeParityTest.java#L1237) |
| M15.3 悬停、显示鼠标 | [OfficeActivity.java 1266–1303](../../patches/android.patch#L23240-L23277) | [SessionChromeParityTest 1237](../../tests/android/tablet/SessionChromeParityTest.java#L1237) |
| M15.4 光标大小 | [OfficeDesktopView.java 453–488](../../patches/android.patch#L27818-L27853) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M15.5 移动、缩放与拖拽中 | [DragBadge.java 32–119](../../patches/android.patch#L10643-L10730) | [SessionChromeParityTest 1614](../../tests/android/tablet/SessionChromeParityTest.java#L1614) |

### M16 系统输入与功能栏

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M16.1 点输入 | [InputDock.java 574–596](../../patches/android.patch#L17050-L17072) | [KeyboardParityTest 231](../../tests/android/tablet/KeyboardParityTest.java#L231) |
| M16.2 已保存快捷键 | [InputDock.java 505–544](../../patches/android.patch#L16981-L17020) | [KeyboardParityTest 333](../../tests/android/tablet/KeyboardParityTest.java#L333) |
| M16.3 快捷键设置 | [InputDock.java 149–157](../../patches/android.patch#L16625-L16633) | [KeyboardParityTest 675](../../tests/android/tablet/KeyboardParityTest.java#L675) |
| M16.4 打开电脑键盘、收起电脑键盘 | [InputDock.java 720–735](../../patches/android.patch#L17196-L17211) | [KeyboardParityTest 496](../../tests/android/tablet/KeyboardParityTest.java#L496) |
| M16.5 语音输入 | [InputDock.java 158–168](../../patches/android.patch#L16634-L16644) | [KeyboardParityTest 333](../../tests/android/tablet/KeyboardParityTest.java#L333) |
| M16.6 收起键盘、弹出键盘 | [InputDock.java 723–735](../../patches/android.patch#L17199-L17211) | [KeyboardParityTest 166](../../tests/android/tablet/KeyboardParityTest.java#L166) |
| M16.7 收起功能栏、展开功能栏 | [InputDock.java 170–188](../../patches/android.patch#L16646-L16664) | [KeyboardParityTest 333](../../tests/android/tablet/KeyboardParityTest.java#L333) |
| M16.8 系统粘贴、回车、退格 | [ControlPanel.java 701–728](../../patches/android.patch#L6217-L6244) | [KeyboardParityTest 704](../../tests/android/tablet/KeyboardParityTest.java#L704) |

### M17 电脑键盘

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M17.1 电脑键盘 | [DesktopKeyboard.java 77–96](../../patches/android.patch#L7945-L7964) | [TabletUiTest 542](../../tests/android/tablet/TabletUiTest.java#L542) |
| M17.2 主键盘、导航与数字 | [DesktopKeyboard.java 337–353](../../patches/android.patch#L8205-L8221) | [KeyboardParityTest 496](../../tests/android/tablet/KeyboardParityTest.java#L496) |
| M17.3 功能与数字、数字与菜单、104 键 | [DesktopKeyboard.java 257–278](../../patches/android.patch#L8125-L8146) | [DesktopKeyboardTest 267](../../tests/android/tablet/DesktopKeyboardTest.java#L267) |
| M17.4 配列与配色 | [DesktopKeyboard.java 169–225](../../patches/android.patch#L8037-L8093) | [KeyboardParityTest 496](../../tests/android/tablet/KeyboardParityTest.java#L496) |
| M17.5 取消、单独发送 | [DesktopKeyboard.java 317–328](../../patches/android.patch#L8185-L8196) | [KeyboardParityTest 961](../../tests/android/tablet/KeyboardParityTest.java#L961) |
| M17.6 粘贴本机文字、剪贴板 | [DesktopKeyboard.java 112–165](../../patches/android.patch#L7980-L8033) | [KeyboardParityTest 554](../../tests/android/tablet/KeyboardParityTest.java#L554) |
| M17.7 键帽 | [DesktopKeyboard.java 365–387](../../patches/android.patch#L8233-L8255) | [DesktopKeyboardTest 528](../../tests/android/tablet/DesktopKeyboardTest.java#L528) |

### M18 键盘外观与键帽

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M18.1 虚拟键盘、配列与配色 | [KeyboardSettings.java 57–134](../../patches/android.patch#L17633-L17710) | [DesktopKeyboardTest 1083](../../tests/android/tablet/DesktopKeyboardTest.java#L1083) |
| M18.2 平台、试按 | [DesktopKeyCap.java 164–182](../../patches/android.patch#L7752-L7770) | [DesktopKeyboardTest 1144](../../tests/android/tablet/DesktopKeyboardTest.java#L1144) |
| M18.3 键盘地区 | [KeyboardSettings.java 418–447](../../patches/android.patch#L17994-L18023) | [DesktopKeyboardTest 693](../../tests/android/tablet/DesktopKeyboardTest.java#L693) |
| M18.4 键盘配列 | [KeyboardSettings.java 406–417](../../patches/android.patch#L17982-L17993) | [DesktopKeyboardTest 624](../../tests/android/tablet/DesktopKeyboardTest.java#L624) |
| M18.5 按键下沉特效 | [KeyboardSettings.java 136–159](../../patches/android.patch#L17712-L17735) | [DesktopKeyboardTest 1024](../../tests/android/tablet/DesktopKeyboardTest.java#L1024) |
| M18.6 MacBook Neo、MacBook Air、MacBook Pro | [KeyboardSettings.java 448–492](../../patches/android.patch#L18024-L18068) | [DesktopKeyboardTest 960](../../tests/android/tablet/DesktopKeyboardTest.java#L960) |
| M18.7 键盘配色 | [KeyboardSettings.java 456–517](../../patches/android.patch#L18032-L18093) | [DesktopKeyboardTest 960](../../tests/android/tablet/DesktopKeyboardTest.java#L960) |
| M18.8 键帽文字、Shift 键、自定义键帽文字 | [KeyboardSettings.java 564–644](../../patches/android.patch#L18140-L18220) | [DesktopKeyboardTest 693](../../tests/android/tablet/DesktopKeyboardTest.java#L693) |

### M19 快捷键编辑

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M19.1 快捷键设置、取消、保存 | [ShortcutList.java 196–239](../../patches/android.patch#L35564-L35607) | [TabletUiTest 855](../../tests/android/tablet/TabletUiTest.java#L855) |
| M19.2 系统切换、暂无快捷键 | [ShortcutList.java 202–302](../../patches/android.patch#L35570-L35670) | [TabletUiTest 834](../../tests/android/tablet/TabletUiTest.java#L834) |
| M19.3 快捷键列表、删除 | [ShortcutList.java 303–350](../../patches/android.patch#L35671-L35718) | [TabletUiTest 855](../../tests/android/tablet/TabletUiTest.java#L855) |
| M19.4 添加快捷键 | [ShortcutList.java 273–303](../../patches/android.patch#L35641-L35671) | [TabletUiTest 855](../../tests/android/tablet/TabletUiTest.java#L855) |
| M19.5 添加快捷键、编辑快捷键、返回、完成 | [ShortcutList.java 362–414](../../patches/android.patch#L35730-L35782) | [KeyboardParityTest 765](../../tests/android/tablet/KeyboardParityTest.java#L765) |
| M19.6 名称（选填）、收起键盘 | [ComboEditor.java 51–152](../../patches/android.patch#L4027-L4128) | [KeyboardParityTest 765](../../tests/android/tablet/KeyboardParityTest.java#L765) |
| M19.7 选择按键、清空、修饰键 | [ShortcutKeyboard.java 51–111](../../patches/android.patch#L34925-L34985) | [KeyboardParityTest 302](../../tests/android/tablet/KeyboardParityTest.java#L302) |
| M19.8 按键分组 | [ShortcutKeyboard.java 193–271](../../patches/android.patch#L35067-L35145) | [KeyboardParityTest 745](../../tests/android/tablet/KeyboardParityTest.java#L745) |
| M19.9 删除快捷键 | [ShortcutList.java 257–285](../../patches/android.patch#L35625-L35653) | [KeyboardParityTest 933](../../tests/android/tablet/KeyboardParityTest.java#L933) |

### M20 外接键盘

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M20.1 按被控电脑设置键位 | [PhysicalKeyEditor.java 278–315](../../patches/android.patch#L33092-L33129) | [SessionChromeParityTest 1759](../../tests/android/tablet/SessionChromeParityTest.java#L1759) |
| M20.2 取消、自定义键位、保存 | [PhysicalKeyEditor.java 222–245](../../patches/android.patch#L33036-L33059) | [SessionChromeParityTest 1759](../../tests/android/tablet/SessionChromeParityTest.java#L1759) |
| M20.3 选择预设、修饰键 | [PhysicalKeyEditor.java 335–385](../../patches/android.patch#L33149-L33199) | [SessionChromeParityTest 1655](../../tests/android/tablet/SessionChromeParityTest.java#L1655) |
| M20.4 普通键、添加普通键、恢复默认 | [PhysicalKeyEditor.java 335–400](../../patches/android.patch#L33149-L33214) | [SessionChromeParityTest 1759](../../tests/android/tablet/SessionChromeParityTest.java#L1759) |
| M20.5 在桌面显示外接键盘开关 | [PhysicalKeyEditor.java 286–323](../../patches/android.patch#L33100-L33137) | [SessionChromeParityTest 1842](../../tests/android/tablet/SessionChromeParityTest.java#L1842) |
| M20.6 外接键、转发中 | [ExternalKeys.java 162–211](../../patches/android.patch#L10905-L10954) | [SessionChromeParityTest 1695](../../tests/android/tablet/SessionChromeParityTest.java#L1695) |

### M21 组合与快捷操作

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M21.1 快捷操作、我的组合、新建组合 | [ComboEditor.java 323–420](../../patches/android.patch#L4299-L4396) | [KeyboardParityTest 871](../../tests/android/tablet/KeyboardParityTest.java#L871) |
| M21.2 名称与步骤 | [ComboEditor.java 350–449](../../patches/android.patch#L4326-L4425) | [KeyboardParityTest 830](../../tests/android/tablet/KeyboardParityTest.java#L830) |
| M21.3 保存、删除 | [ComboEditor.java 617–673](../../patches/android.patch#L4593-L4649) | [KeyboardParityTest 933](../../tests/android/tablet/KeyboardParityTest.java#L933) |
| M21.4 操作类型、执行、停止 | [SessionActions.java 25–74](../../patches/android.patch#L33945-L33994) | [KeyboardParityTest 908](../../tests/android/tablet/KeyboardParityTest.java#L908) |

### M22 剪贴板

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M22.1 将新复制的文字同步到 Mac | [DesktopCopySync.java 34–97](../../patches/android.patch#L7511-L7574) | [AppleControlsTest 241](../../tests/android/tablet/AppleControlsTest.java#L241) |
| M22.2 系统粘贴、实体 Command 加 V、Mac 的 Control 加 V | [OfficeConnection.java 1340–1423](../../patches/android.patch#L27031-L27114) | [SessionChromeParityTest 1695](../../tests/android/tablet/SessionChromeParityTest.java#L1695) |
| M22.3 剪贴板、粘贴本机文字、读远端文字 | [DesktopClipboardEditor.java 43–112](../../patches/android.patch#L7295-L7364) | [DesktopClipboardEditorTest 91](../../tests/android/tablet/DesktopClipboardEditorTest.java#L91) |
| M22.4 剪贴板文字草稿、整段格式 | [DesktopClipboardEditor.java 66–120](../../patches/android.patch#L7318-L7372) | [DesktopClipboardEditorTest 115](../../tests/android/tablet/DesktopClipboardEditorTest.java#L115) |
| M22.5 写入远端剪贴板、复制纯文字到本机、取消 | [DesktopClipboardEditor.java 109–205](../../patches/android.patch#L7361-L7457) | [DesktopClipboardEditorTest 140](../../tests/android/tablet/DesktopClipboardEditorTest.java#L140) |

### M23 语音

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M23.1 语音输入、中文输出 | [SpeechUi.java 79–145](../../patches/android.patch#L38375-L38441) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.2 开始录音 | [SpeechPanel.java 239–329](../../patches/android.patch#L36707-L36797) | [AppleControlsTest 280](../../tests/android/tablet/AppleControlsTest.java#L280) |
| M23.3 结束并识别、取消 | [SpeechPanel.java 180–217](../../patches/android.patch#L36648-L36685) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.4 待确认文字、清空、确认发送 | [SpeechPanel.java 99–164](../../patches/android.patch#L36567-L36632) | [AppleControlsTest 280](../../tests/android/tablet/AppleControlsTest.java#L280) |

### M24 文件位置与目录

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M24.1 文件传输、关闭 | [FileTransferActivity.java 235–274](../../patches/android.patch#L12283-L12322) | [WorkspaceParityTest 1742](../../tests/android/tablet/WorkspaceParityTest.java#L1742) |
| M24.2 文件位置、所有位置、传输目录 | [FileTransferActivity.java 1442–1492](../../patches/android.patch#L13490-L13540) | [WorkspaceParityTest 1938](../../tests/android/tablet/WorkspaceParityTest.java#L1938) |
| M24.3 设备名称、上次传输结果 | [FileTransferActivity.java 265–289](../../patches/android.patch#L12313-L12337) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M24.4 多选、取消多选、本页全选、取消本页、下载 | [FileTransferActivity.java 1493–1558](../../patches/android.patch#L13541-L13606) | [WorkspaceParityTest 2037](../../tests/android/tablet/WorkspaceParityTest.java#L2037) |
| M24.5 打开旧版传输目录、上传文件、刷新目录、刷新核对、刷新位置 | [FileTransferActivity.java 1528–1576](../../patches/android.patch#L13576-L13624) | [WorkspaceParityTest 1697](../../tests/android/tablet/WorkspaceParityTest.java#L1697) |
| M24.6 上一级、所有位置、路径、只读 | [FileTransferActivity.java 484–525](../../patches/android.patch#L12532-L12573) | [WorkspaceParityTest 1938](../../tests/android/tablet/WorkspaceParityTest.java#L1938) |
| M24.7 位置、文件夹、文件、上一页、下一页 | [FileTransferActivity.java 1608–1675](../../patches/android.patch#L13656-L13723) | [WorkspaceParityTest 2004](../../tests/android/tablet/WorkspaceParityTest.java#L2004) |
| M24.8 兼容文件设备页 | [HandyWorkspace.java 906–1027](../../patches/android.patch#L15146-L15267) | [TabletUiTest 1028](../../tests/android/tablet/TabletUiTest.java#L1028) |

### M25 上传、下载与结果

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M25.1 上传文件、核对上传 | [FileTransferActivity.java 798–858](../../patches/android.patch#L12846-L12906) | [WorkspaceParityTest 1697](../../tests/android/tablet/WorkspaceParityTest.java#L1697) |
| M25.2 下载、核对下载、选保存位置 | [FileTransferActivity.java 682–759](../../patches/android.patch#L12730-L12807) | [WorkspaceParityTest 2037](../../tests/android/tablet/WorkspaceParityTest.java#L2037) |
| M25.3 正在上传、正在下载、取消 | [FileTransferActivity.java 1160–1235](../../patches/android.patch#L13208-L13283) | [WorkspaceParityTest 1786](../../tests/android/tablet/WorkspaceParityTest.java#L1786) |
| M25.4 待核对、收起提示、刷新核对 | [FileTransferActivity.java 1493–1585](../../patches/android.patch#L13541-L13633) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M25.5 传输结果、关闭 | [FileTransferActivity.java 970–1002](../../patches/android.patch#L13018-L13050) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |

### M26 非桌面模式与兼容入口

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M26.1 显示与控制、仅显示 | [OfficeActivity.java 2592–2622](../../patches/android.patch#L24566-L24596) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.2 仅控制、纯文字输入 | [ControlPanel.java 1124–1167](../../patches/android.patch#L6640-L6683) | [AppleControlsTest 202](../../tests/android/tablet/AppleControlsTest.java#L202) |
| M26.3 兼容工具、全屏、工具栏 | [OfficeToolbar.java 256–338](../../patches/android.patch#L29778-L29860) | [SessionChromeParityTest 569](../../tests/android/tablet/SessionChromeParityTest.java#L569) |
| M26.4 兼容快捷键 | [ControlPanel.java 775–832](../../patches/android.patch#L6291-L6348) | [AppleControlsTest 177](../../tests/android/tablet/AppleControlsTest.java#L177) |
| M26.5 触控手势说明 | [TrackpadInput.java 234–318](../../patches/android.patch#L40617-L40701) | [DragBadgeUiTest 264](../../tests/android/tablet/DragBadgeUiTest.java#L264) |
| M26.6 放大画面、调整缩放 | [OfficeActivity.java 1035–1058](../../patches/android.patch#L23009-L23032) | [SessionChromeParityTest 992](../../tests/android/tablet/SessionChromeParityTest.java#L992) |
| M26.7 本机查看 · 单指平移，双指缩放 | [LocalZoomDialog.java 41–79](../../patches/android.patch#L19809-L19847) | [SessionChromeParityTest 197](../../tests/android/tablet/SessionChromeParityTest.java#L197) |
| M26.8 定位光标 | [OfficeCursorOverlay.java 27–45](../../patches/android.patch#L27261-L27279) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.9 缩小、百分比、放大 | [LocalZoomDialog.java 81–100](../../patches/android.patch#L19849-L19868) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.10 还原 | [LocalZoomDialog.java 92–109](../../patches/android.patch#L19860-L19877) | [SessionChromeParityTest 166](../../tests/android/tablet/SessionChromeParityTest.java#L166) |
| M26.11 完成 | [LocalZoomDialog.java 97–166](../../patches/android.patch#L19865-L19934) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.12 本机平移与捏合 | [LocalZoomDialog.java 202–255](../../patches/android.patch#L19970-L20023) | [SessionChromeParityTest 300](../../tests/android/tablet/SessionChromeParityTest.java#L300) |
| M26.13 进入兼容工具 | [OfficeToolbar.java 235–267](../../patches/android.patch#L29757-L29789) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.14 窄屏兼容栏 | [OfficeCompactTools.java 140–228](../../patches/android.patch#L25348-L25436) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.15 画面与输入 | [OfficeCompactTools.java 288–348](../../patches/android.patch#L25496-L25556) | [SessionChromeParityTest 861](../../tests/android/tablet/SessionChromeParityTest.java#L861) |
| M26.16 鼠标、触控和光标 | [OfficeCursorOverlay.java 98–118](../../patches/android.patch#L27332-L27352) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.17 旧触控板与体感 | [OfficeCompactTools.java 127–138](../../patches/android.patch#L25335-L25346) | [SessionChromeParityTest 900](../../tests/android/tablet/SessionChromeParityTest.java#L900) |
| M26.18 连接统计 | [OfficeCompactTools.java 180–228](../../patches/android.patch#L25388-L25436) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.19 统计明细 | [OfficeCompactTools.java 372–409](../../patches/android.patch#L25580-L25617) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.20 旧平板竖屏操作区 | [OfficeToolbar.java 338–380](../../patches/android.patch#L29860-L29902) | [SessionChromeParityTest 722](../../tests/android/tablet/SessionChromeParityTest.java#L722) |

### M27 设备页会话标签

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M27.1 会话标签栏 | [HandyWorkspace.java 797–867](../../patches/android.patch#L15037-L15107) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.2 设备 | [HandyWorkspace.java 803–820](../../patches/android.patch#L15043-L15060) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.3 标签顺序与滚动 | [HandyWorkspace.java 821–841](../../patches/android.patch#L15061-L15081) | [WorkspaceParityTest 907](../../tests/android/tablet/WorkspaceParityTest.java#L907) |
| M27.4 会话名称 | [OfficeSessionMenu.java 62–80](../../patches/android.patch#L28891-L28909) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.5 关闭单台 | [HandyWorkspace.java 845–858](../../patches/android.patch#L15085-L15098) | [WorkspaceParityTest 1252](../../tests/android/tablet/WorkspaceParityTest.java#L1252) |
| M27.6 添加电脑 | [HandyWorkspace.java 860–867](../../patches/android.patch#L15100-L15107) | [WorkspaceParityTest 944](../../tests/android/tablet/WorkspaceParityTest.java#L944) |
| M27.7 切回桌面、仅显示 | [HandyWorkspace.java 2021–2038](../../patches/android.patch#L16261-L16278) | [WorkspaceParityTest 1320](../../tests/android/tablet/WorkspaceParityTest.java#L1320) |
| M27.8 后台、恢复 | [OfficeSessions.java 128–154](../../patches/android.patch#L29225-L29251) | [WorkspaceParityTest 1015](../../tests/android/tablet/WorkspaceParityTest.java#L1015) |
| M27.9 恢复失败、返回 | [HandyWorkspace.java 80–151](../../patches/android.patch#L14320-L14391) | [WorkspaceParityTest 1075](../../tests/android/tablet/WorkspaceParityTest.java#L1075) |
