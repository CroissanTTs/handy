# Android RC 37 对照 Apple 移动 93

已按 Apple R214 的[共用设计](https://github.com/CroissanTTs/handy/blob/aed89c9d866894ed1c417f7b2a39f641133a416b/docs/collaboration/handy-design-v2.md)、[逐控件表](https://github.com/CroissanTTs/handy/blob/aed89c9d866894ed1c417f7b2a39f641133a416b/docs/collaboration/handy-design-v2-controls.md)和[输入约定](https://github.com/CroissanTTs/handy/blob/aed89c9d866894ed1c417f7b2a39f641133a416b/docs/collaboration/apple-windows-controls.md)复核。与 RC 36 核对的原稿比较，91 个设计文件内容一致，27 组 175 项中仅 M22.2 的粘贴行为和依据更新。已按 [Apple 93 原生处理](https://github.com/CroissanTTs/handy/blob/aa2f45054992b023acab49c818efbbdda952a637/AppleApp/Handy/Remote.swift#L2128-L2237)调整。[Android 控件表](android-v2-controls.json)保留 138 项一致和 37 项平台差异，下面逐项列出差异。此前的移动端核对记录见 [RC 36](windows-apple-android-rc36.md)。

## A-066 暂停或切换设备后恢复视频

旧会话的读取线程先获得名额，再把视频提交到 Surface。若两步之间发生暂停，线程返回时可能读到新一轮 Surface 的代数，从而让上一轮画面进入解码器。旧画面的纹理回调若不再到达，还会妨碍恢复后的第一帧。

`OfficeVideoSurface.submit` 先取得 Surface 代数，再在锁外通过 `OfficeActivity` 的回调检查原名额、会话和显示状态。已经过期的请求立即取消，随后发生的暂停继续由原有代数检查处理。新画面未确认前保持输入关闭。没有改动传输协议、授权、分辨率、视频预算或帧率选择。

### 隔离复现

在 JVM 合成场景中，取得视频名额后停住媒体读取线程，进入后台或切换并恢复，再允许旧帧提交。使用真实 Activity 会话、播放调度和 Surface 逻辑，替换 Android 视图、解码器、纹理回调和网络对端。分别模拟 Mac 和 Windows、自动和 60 与 30 三档、暂停和切机、旧关键帧和旧差分帧。

| 观察点 | 原版 | 修正后 |
| --- | ---: | ---: |
| 旧关键帧被送到模拟输出 | 12/12 | 0/12 |
| 旧差分帧被送到模拟输出 | 0/12 | 0/12 |
| 收到过时画面确认或输入 | 0/24 | 0/24 |
| 回调正常时确认新关键帧 | 24/24 | 24/24 |
| 停发旧纹理回调后丢失新关键帧，另测三档 | 3/3 | 0/3 |

仓库回归可用 JDK 21 运行 `scripts/test.ps1` 中的 `OfficeVideoSurfaceTest` 和 `OfficeActivityLifecycleTest`。前者检查暂停后送入过期关键帧不能启动新的解码段，后者调用 `OfficeRecoveryUiTest.videoBoundary`，覆盖 12 组恢复顺序、控制解锁、旧回调和输入。上表来自单独的强制调度实验。

### 16 秒合成回放

模拟 1920 × 1080、60 Hz、4096 kbps、往返 4 ms、下行 10 Mbps。预热 132 包后，每档注入 960 个带标记的视频包和 71 次滚动。按同一时钟匹配输入对应的第一次纹理回调。下表只比较固定窗口内的模拟回调，最后序号另在排空后核对。

| 选择 | 窗口回调数，原版 → 修正后 | 最长回调间隔，毫秒 | 逐次匹配，两版各 | 排空后末序号 |
| --- | ---: | ---: | ---: | ---: |
| 自动 | 960 → 960 | 23.14 → 29.68 | 71/71 | 1092 |
| 60 | 953 → 953 | 34.32 → 34.07 | 71/71 | 1092 |
| 30 | 479 → 480 | 49.96 → 35.72 | 71/71 | 1092 |

窗口内每档两版均收到 960 包。两版在排空后自动档有 960 个回调，60 档有 953 个，30 档有 481 个。自动档这次最长间隔增加 6.54 毫秒，单轮调度会波动。本次收益在于恢复时拒绝过期帧。数据来自模拟编解码与纹理时间，不能推断设备实际显示帧率、肉眼延迟、隧道流量或功耗。

## A-068 重复粘贴

已配对并开放控制和剪贴板权限的前台桌面会核对焦点、电脑和本次授权。只记录最近一次成功写入对应的本机复制时间及桌面会话标识。丢失本次授权或暂停输入时清除，下一次粘贴重新确认。复用前只检查可用的复制标记，不读取正文或远端剪贴板。Android 8 以前或缺失有效时间时仍逐次提交。相同毫秒内没有新时间标记的连续复制，系统可能无法区分。

| 操作 | 电脑端得到的内容 | 手机动作 |
| --- | --- | --- |
| 手机复制甲并粘贴 | 甲 | 写入一次，收到确认后发送粘贴键 |
| 在被控端用菜单复制乙，再从手机粘贴 | 乙 | 只发送目标电脑的粘贴键 |
| 再粘贴一次 | 乙 | 继续使用电脑当前剪贴板 |
| 手机重新复制甲再粘贴 | 甲 | 按新的复制标记提交，重新确认 |

自动同步仍沿用原有的平台范围和设置。相同复制在途或回执尚未处理时，手动粘贴等待本次结果。输入法直接交付文字时按原文处理，只有与正在提交的自动同步正文逐字相同才共用这次写入。已结束的确认不能替代输入法交付的正文。拒绝、未确认、切机、暂停、撤权、更新复制和过时的回调不会补发旧按键。

纯内存剪贴板与隔离 TLS 回环用例共 89 项通过。覆盖 Windows 和模拟 Mac、输入连接和独立旧通道。Windows 收到 Ctrl + V，Mac 收到 Command + V。测试见 [回环](../../tests/test_android_paste_confirmed.py)、[模拟控制端](../../tests/java/PcConfirmedPasteTest.java) 和 [系统剪贴板替身](../../tests/java/MobileClipboardTest.java)。未读写系统剪贴板或真实桌面。

## 图标和横竖屏检查

键盘入口按状态区分收起键盘、弹出键盘和切换电脑键盘。键盘和会话工具栏均用实际渲染后的矢量轮廓做比较。工具栏另外核对展开、收起方向、图标大小和颜色。故意对调「收起键盘」和「展开工具栏」各自的预期图形时，两项测试均能检出错误。按键操作和读屏名称独立检查。

文件传输页面补充 10 个离线画面，覆盖 393 × 785、667 × 320、844 × 390、820 × 1180 和 1180 × 820。通过合成目录验证位置入口、翻页保留多选、提交前核对目录、查看结果，以及权限收回后清除原目标和选择。这里验证界面与交互，不发送真实文件。

### 检查实际安装包中的图标

先核对移动设计表，再检查本次构建的 APK。第一条命令读取本地已有的 Apple 分支，第二条命令只读指定的安装包。使用项目的 Android SDK Platform 37.0、build-tools 和 Pillow。已设置 `ANDROID_HOME` 或 `ANDROID_SDK_ROOT` 时可以省略 `--sdk`。

```powershell
python scripts/check_mobile_design.py --apple origin/codex/apple
python scripts/check_mobile_apk.py .\Handy-Android-0.15.0-rc.37.apk --sdk "$env:LOCALAPPDATA\Android\Sdk"
```

检查程序用同一 SDK 临时编译当前分支 `patches/android.patch` 中的操作图标，核对包内资源表、配置、路径次序、几何和颜色。源码行号和编译器附加的原始字符串不参与比较。遇到缺图、图标被调换、额外的夜间覆盖或旧图残留时，命令返回失败并给出资源名。它不安装应用，也不连接设备。

RC 37 的 109 个操作图标通过核对。将独立参考副本中收起键盘的下折角反向后，实际安装包与该参考的比较按预期定位到 `handy77_keyboard_hide`。Android API 21–23 的桌面电脑图标有 6 个密度的 PNG，另查解码、尺寸和非空像素。启动图标和按钮状态切换另行验证，触觉反馈仍需真机复测。

### 复核范围

Android 离线界面回归 271 项通过，使用 API 21、28、34、35 的运行库。三轮各输出 354 个常规状态，另两轮各输出 78 个补充状态。补充状态和常规页面有交集。记录了 7,860 处操作区域和 4,317 处文字，重复显示的同一个控件按出现次数统计。操作区域均至少 44 × 44 dp。46 处「收起键盘」、23 处「收起电脑键盘」和 7 处「弹出键盘」均为图标。没有文字越界，超长设备名按预期省略一次。键盘外观设置里的 Shift 符号是可选的键帽显示示例，保留原稿约定。

前两轮常规渲染中 353 张逐字节相同。浅色应用图标选择页的差异限于六个预览图标的边缘像素。第三轮常规渲染与第一轮 354 张完全一致。补充状态 78 张均逐字节一致。与 RC 36 比较时，设置页底部版本号由 36（75）变成 37（76）。各轮均未连接真实设备。系统键盘、授权弹窗、读屏、触觉、真实画质与跨网延迟仍需设备复核。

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
| M01.1 我的电脑、设置 | [HandyWorkspace.java 906–978](../../patches/android.patch#L15141-L15213) | [WorkspaceParityTest 262](../../tests/android/tablet/WorkspaceParityTest.java#L262) |
| M01.2 电脑行 | [HandyWorkspace.java 1402–1491](../../patches/android.patch#L15637-L15726) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M01.3 共享发现 · 未配对 | [HandyWorkspace.java 1151–1191](../../patches/android.patch#L15386-L15426) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |
| M01.4 还没有电脑、没有符合条件的电脑 | [HandyWorkspace.java 1102–1150](../../patches/android.patch#L15337-L15385) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M01.5 添加电脑 | [HandyWorkspace.java 996–1027](../../patches/android.patch#L15231-L15262) | [WorkspaceParityTest 461](../../tests/android/tablet/WorkspaceParityTest.java#L461) |

### M02 设备状态、搜索与筛选

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M02.1 搜索电脑、清除搜索 | [HandyWorkspace.java 929–969](../../patches/android.patch#L15164-L15204) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M02.2 筛选设备 | [HandyWorkspace.java 1999–2007](../../patches/android.patch#L16234-L16242) | [WorkspaceParityTest 383](../../tests/android/tablet/WorkspaceParityTest.java#L383) |
| M02.3 刷新已知设备状态 | [HandyWorkspace.java 382–450](../../patches/android.patch#L14617-L14685) | [WorkspaceParityTest 383](../../tests/android/tablet/WorkspaceParityTest.java#L383) |
| M02.4 设备状态 | [DesktopPresence.java 147–184](../../patches/android.patch#L8704-L8741) | [WorkspaceParityTest 334](../../tests/android/tablet/WorkspaceParityTest.java#L334) |
| M02.5 受限与身份异常 | [DesktopPresence.java 50–93](../../patches/android.patch#L8607-L8650) | [DesktopPresenceUiTest 143](../../tests/android/tablet/DesktopPresenceUiTest.java#L143) |

### M03 详情与设备选项

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M03.1 我的电脑、返回、设备详情 | [HandyWorkspace.java 1036–1064](../../patches/android.patch#L15271-L15299) | [WorkspaceParityTest 244](../../tests/android/tablet/WorkspaceParityTest.java#L244) |
| M03.2 固定这台电脑、取消固定 | [HandyWorkspace.java 1065–1074](../../patches/android.patch#L15300-L15309) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M03.3 设备选项 | [HandyWorkspace.java 1065–1100](../../patches/android.patch#L15300-L15335) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M03.4 设备预览、名称和状态 | [HandyWorkspace.java 1286–1339](../../patches/android.patch#L15521-L15574) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M03.5 连接桌面、切回桌面 | [HandyWorkspace.java 1340–1360](../../patches/android.patch#L15575-L15595) | [WorkspaceParityTest 1320](../../tests/android/tablet/WorkspaceParityTest.java#L1320) |
| M03.6 鼠标与键盘、文件传输 | [HandyWorkspace.java 1361–1374](../../patches/android.patch#L15596-L15609) | [TabletUiTest 1068](../../tests/android/tablet/TabletUiTest.java#L1068) |
| M03.7 画面、修改名称、本机备注、共享发现 | [HandyWorkspace.java 1564–1584](../../patches/android.patch#L15799-L15819) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M03.8 连接方式、邀请与诊断、重新授权、移除配对 | [HandyWorkspace.java 1584–1619](../../patches/android.patch#L15819-L15854) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |

### M04 添加电脑与扫描

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M04.1 取消、添加电脑 | [HandyWorkspace.java 1770–1817](../../patches/android.patch#L16005-L16052) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.2 输入电脑地址、继续 | [HandyWorkspace.java 1773–1804](../../patches/android.patch#L16008-L16039) | [WorkspaceParityTest 461](../../tests/android/tablet/WorkspaceParityTest.java#L461) |
| M04.3 扫描电脑上的二维码、停止扫描 | [QrScannerActivity.java 36–86](../../patches/android.patch#L33632-L33682) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.4 查找附近电脑、停止查找 | [HandyWorkspace.java 1963–1987](../../patches/android.patch#L16198-L16222) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.5 使用邀请链接、核对链接 | [HandyWorkspace.java 1880–1952](../../patches/android.patch#L16115-L16187) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M04.6 核对被控电脑、使用此地址、重新选择 | [HandyWorkspace.java 1893–1935](../../patches/android.patch#L16128-L16170) | [WorkspaceParityTest 1586](../../tests/android/tablet/WorkspaceParityTest.java#L1586) |

### M05 改名、备注、共享发现

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M05.1 取消、本机名称或修改设备名称、保存 | [DeviceNameEditor.java 32–139](../../patches/android.patch#L9630-L9737) | [WorkspaceParityTest 599](../../tests/android/tablet/WorkspaceParityTest.java#L599) |
| M05.2 本机备注、修改本机代号 | [DeviceNameEditor.java 28–76](../../patches/android.patch#L9626-L9674) | [WorkspaceParityTest 599](../../tests/android/tablet/WorkspaceParityTest.java#L599) |
| M05.3 共享发现 | [DeviceNameEditor.java 141–167](../../patches/android.patch#L9739-L9765) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |
| M05.4 共享发现 · 未配对、已核对地址 | [HandyWorkspace.java 1192–1258](../../patches/android.patch#L15427-L15493) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |

### M06 连接方式、邀请与诊断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M06.1 连接方式、优先直连 | [HandyWorkspace.java 1740–1754](../../patches/android.patch#L15975-L15989) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M06.2 临时邀请、本次用途 | [PcPairActivity.java 176–228](../../patches/android.patch#L32087-L32139) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M06.3 本次核对安全码、机主已指定这台设备 | [PcPairActivity.java 185–254](../../patches/android.patch#L32096-L32165) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M06.4 联调与诊断 | [HandyWorkspace.java 1627–1680](../../patches/android.patch#L15862-L15915) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |
| M06.5 本次连接诊断 | [ConnectionCheck.java 21–91](../../patches/android.patch#L4976-L5046) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |

### M07 记忆画面与恢复授权

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M07.1 取消、画面、保存 | [PictureSettings.java 186–214](../../patches/android.patch#L33510-L33538) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.2 画面策略、桌面分辨率 | [PictureSettings.java 123–142](../../patches/android.patch#L33447-L33466) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.3 更多设置、远程画面刷新率 | [PictureSettings.java 143–192](../../patches/android.patch#L33467-L33516) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.4 重新授权 | [HandyWorkspace.java 1681–1738](../../patches/android.patch#L15916-L15973) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.5 移除这台电脑的配对、确认移除、取消 | [PcPairActivity.java 688–741](../../patches/android.patch#L32599-L32652) | [WorkspaceParityTest 687](../../tests/android/tablet/WorkspaceParityTest.java#L687) |

### M08 设置首页与画质

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M08.1 设置、完成 | [WorkspaceTools.java 40–84](../../patches/android.patch#L42164-L42208) | [WorkspaceParityTest 485](../../tests/android/tablet/WorkspaceParityTest.java#L485) |
| M08.2 本机名称、短暂断线后自动重连、界面外观 | [WorkspaceTools.java 185–193](../../patches/android.patch#L42309-L42317) | [AppleControlsTest 392](../../tests/android/tablet/AppleControlsTest.java#L392) |
| M08.3 画质与流量 | [StreamProfiles.java 54–148](../../patches/android.patch#L39018-L39112) | [WorkspaceParityTest 527](../../tests/android/tablet/WorkspaceParityTest.java#L527) |
| M08.4 工作模式 | [WorkspaceTools.java 267–289](../../patches/android.patch#L42391-L42413) | [AppleControlsTest 87](../../tests/android/tablet/AppleControlsTest.java#L87) |
| M08.5 共享剪贴板 | [WorkspaceTools.java 199–202](../../patches/android.patch#L42323-L42326) | [WorkspaceParityTest 558](../../tests/android/tablet/WorkspaceParityTest.java#L558) |
| M08.6 双指滚动、键盘打开时允许操作桌面 | [WorkspaceTools.java 203–207](../../patches/android.patch#L42327-L42331) | [TabletUiTest 515](../../tests/android/tablet/TabletUiTest.java#L515) |
| M08.7 快捷键设置、快捷操作、虚拟键盘、外接键盘 | [WorkspaceTools.java 208–213](../../patches/android.patch#L42332-L42337) | [DesktopKeyboardTest 1083](../../tests/android/tablet/DesktopKeyboardTest.java#L1083) |
| M08.8 关于、Handy | [WorkspaceTools.java 214–224](../../patches/android.patch#L42338-L42348) | [WorkspaceParityTest 485](../../tests/android/tablet/WorkspaceParityTest.java#L485) |

### M09 配对与首帧

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M09.1 正在连接桌面、正在连接电脑、正在连接文件 | [ConnectionScreen.java 43–161](../../patches/android.patch#L5140-L5258) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |
| M09.2 核对安全码 | [PcPairActivity.java 535–592](../../patches/android.patch#L32446-L32503) | [WorkspaceParityTest 1379](../../tests/android/tablet/WorkspaceParityTest.java#L1379) |
| M09.3 取消 | [ConnectionScreen.java 92–155](../../patches/android.patch#L5189-L5252) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |
| M09.4 首帧、正在等待新画面 | [OfficeActivity.java 1689–1720](../../patches/android.patch#L23679-L23710) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |

### M10 使用中与中断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M10.1 设备使用中 | [DesktopAlerts.java 31–104](../../patches/android.patch#L7125-L7198) | [AppleControlsTest 315](../../tests/android/tablet/AppleControlsTest.java#L315) |
| M10.2 正在核对、占用原因 | [DesktopReleaseDialog.java 37–87](../../patches/android.patch#L8927-L8977) | [SessionChromeParityTest 1463](../../tests/android/tablet/SessionChromeParityTest.java#L1463) |
| M10.3 返回、断开并连接 | [DesktopAlerts.java 92–128](../../patches/android.patch#L7186-L7222) | [SessionChromeParityTest 1503](../../tests/android/tablet/SessionChromeParityTest.java#L1503) |
| M10.4 连接中断、返回、重新连接 | [HandyWorkspace.java 93–152](../../patches/android.patch#L14328-L14387) | [WorkspaceParityTest 1015](../../tests/android/tablet/WorkspaceParityTest.java#L1015) |

### M11 恢复与切机

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M11.1 正在恢复桌面、取消 | [ConnectionScreen.java 187–227](../../patches/android.patch#L5284-L5324) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |
| M11.2 切换电脑、完成 | [OfficeSessionMenu.java 81–122](../../patches/android.patch#L28967-L29008) | [SessionChromeParityTest 2040](../../tests/android/tablet/SessionChromeParityTest.java#L2040) |
| M11.3 电脑行 | [OfficeSessionMenu.java 123–170](../../patches/android.patch#L29009-L29056) | [SessionChromeParityTest 2078](../../tests/android/tablet/SessionChromeParityTest.java#L2078) |
| M11.4 连接另一台电脑 | [OfficeSessionMenu.java 171–198](../../patches/android.patch#L29057-L29084) | [SessionChromeParityTest 2078](../../tests/android/tablet/SessionChromeParityTest.java#L2078) |
| M11.5 受限空间、仅显示 | [OfficeSessionMenu.java 81–160](../../patches/android.patch#L28967-L29046) | [SessionChromeParityTest 2040](../../tests/android/tablet/SessionChromeParityTest.java#L2040) |

### M12 沉浸桌面与浮动侧栏

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M12.1 全屏桌面 | [OfficeToolbar.java 256–337](../../patches/android.patch#L29835-L29916) | [TabletUiTest 132](../../tests/android/tablet/TabletUiTest.java#L132) |
| M12.2 信号、切换电脑 | [TabletSessionTools.java 63–151](../../patches/android.patch#L39243-L39331) | [SessionChromeParityTest 1109](../../tests/android/tablet/SessionChromeParityTest.java#L1109) |
| M12.3 展开工具栏 | [TabletSessionTools.java 267–292](../../patches/android.patch#L39447-L39472) | [SessionChromeParityTest 1109](../../tests/android/tablet/SessionChromeParityTest.java#L1109) |
| M12.4 断开连接 | [TabletSessionTools.java 249–266](../../patches/android.patch#L39429-L39446) | [SessionChromeParityTest 1162](../../tests/android/tablet/SessionChromeParityTest.java#L1162) |
| M12.5 画面 | [TabletSessionTools.java 402–470](../../patches/android.patch#L39582-L39650) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M12.6 鼠标 | [TabletSessionTools.java 686–728](../../patches/android.patch#L39866-L39908) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M12.7 输入 | [TabletSessionTools.java 98–139](../../patches/android.patch#L39278-L39319) | [TabletUiTest 607](../../tests/android/tablet/TabletUiTest.java#L607) |
| M12.8 外接键盘入口 | [TabletSessionTools.java 110–151](../../patches/android.patch#L39290-L39331) | [SessionChromeParityTest 1860](../../tests/android/tablet/SessionChromeParityTest.java#L1860) |
| M12.9 收起 | [TabletSessionTools.java 322–347](../../patches/android.patch#L39502-L39527) | [SessionChromeParityTest 1109](../../tests/android/tablet/SessionChromeParityTest.java#L1109) |

### M13 信号与详细诊断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M13.1 连接状态 | [DesktopTiming.java 13–52](../../patches/android.patch#L9034-L9073) | [TabletUiTest 315](../../tests/android/tablet/TabletUiTest.java#L315) |
| M13.2 连接状态、详细诊断、关闭 | [TabletSessionTools.java 779–856](../../patches/android.patch#L39959-L40036) | [SessionChromeParityTest 1376](../../tests/android/tablet/SessionChromeParityTest.java#L1376) |
| M13.3 TCP 往返、下载、接收帧率 | [TabletSessionTools.java 763–793](../../patches/android.patch#L39943-L39973) | [SessionChromeParityTest 1376](../../tests/android/tablet/SessionChromeParityTest.java#L1376) |
| M13.4 详细诊断内容 | [TabletSessionTools.java 916–953](../../patches/android.patch#L40096-L40133) | [SessionChromeParityTest 1440](../../tests/android/tablet/SessionChromeParityTest.java#L1440) |

### M14 画面、分辨率

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M14.1 画面、关闭面板 | [TabletSessionTools.java 402–482](../../patches/android.patch#L39582-L39662) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.2 办公优先、自动均衡、视频优先 | [TabletSessionTools.java 609–662](../../patches/android.patch#L39789-L39842) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.3 接收画面、调整分辨率 | [TabletSessionTools.java 609–663](../../patches/android.patch#L39789-L39843) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.4 还原画面 | [OfficeActivity.java 1005–1034](../../patches/android.patch#L22995-L23024) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.5 分辨率、返回画面 | [OfficeActivity.java 1088–1136](../../patches/android.patch#L23078-L23126) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |

### M15 鼠标、触控与拖拽

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M15.1 鼠标与触控 | [TabletSessionTools.java 452–504](../../patches/android.patch#L39632-L39684) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M15.2 使用鼠标、使用触控 | [TabletSessionTools.java 664–711](../../patches/android.patch#L39844-L39891) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M15.3 悬停、显示鼠标 | [OfficeActivity.java 1266–1303](../../patches/android.patch#L23256-L23293) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M15.4 光标大小 | [OfficeDesktopView.java 453–488](../../patches/android.patch#L27875-L27910) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M15.5 移动、缩放与拖拽中 | [DragBadge.java 32–119](../../patches/android.patch#L10638-L10725) | [SessionChromeParityTest 1632](../../tests/android/tablet/SessionChromeParityTest.java#L1632) |

### M16 系统输入与功能栏

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M16.1 点输入 | [InputDock.java 574–596](../../patches/android.patch#L17045-L17067) | [KeyboardParityTest 198](../../tests/android/tablet/KeyboardParityTest.java#L198) |
| M16.2 已保存快捷键 | [InputDock.java 505–544](../../patches/android.patch#L16976-L17015) | [KeyboardParityTest 300](../../tests/android/tablet/KeyboardParityTest.java#L300) |
| M16.3 快捷键设置 | [InputDock.java 149–157](../../patches/android.patch#L16620-L16628) | [KeyboardParityTest 642](../../tests/android/tablet/KeyboardParityTest.java#L642) |
| M16.4 打开电脑键盘、收起电脑键盘 | [InputDock.java 720–735](../../patches/android.patch#L17191-L17206) | [KeyboardParityTest 463](../../tests/android/tablet/KeyboardParityTest.java#L463) |
| M16.5 语音输入 | [InputDock.java 158–168](../../patches/android.patch#L16629-L16639) | [KeyboardParityTest 300](../../tests/android/tablet/KeyboardParityTest.java#L300) |
| M16.6 收起键盘、弹出键盘 | [InputDock.java 723–735](../../patches/android.patch#L17194-L17206) | [KeyboardParityTest 133](../../tests/android/tablet/KeyboardParityTest.java#L133) |
| M16.7 收起功能栏、展开功能栏 | [InputDock.java 170–188](../../patches/android.patch#L16641-L16659) | [KeyboardParityTest 300](../../tests/android/tablet/KeyboardParityTest.java#L300) |
| M16.8 系统粘贴、回车、退格 | [ControlPanel.java 701–728](../../patches/android.patch#L6212-L6239) | [KeyboardParityTest 671](../../tests/android/tablet/KeyboardParityTest.java#L671) |

### M17 电脑键盘

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M17.1 电脑键盘 | [DesktopKeyboard.java 77–96](../../patches/android.patch#L7940-L7959) | [TabletUiTest 542](../../tests/android/tablet/TabletUiTest.java#L542) |
| M17.2 主键盘、导航与数字 | [DesktopKeyboard.java 337–353](../../patches/android.patch#L8200-L8216) | [KeyboardParityTest 463](../../tests/android/tablet/KeyboardParityTest.java#L463) |
| M17.3 功能与数字、数字与菜单、104 键 | [DesktopKeyboard.java 257–278](../../patches/android.patch#L8120-L8141) | [DesktopKeyboardTest 267](../../tests/android/tablet/DesktopKeyboardTest.java#L267) |
| M17.4 配列与配色 | [DesktopKeyboard.java 169–225](../../patches/android.patch#L8032-L8088) | [KeyboardParityTest 463](../../tests/android/tablet/KeyboardParityTest.java#L463) |
| M17.5 取消、单独发送 | [DesktopKeyboard.java 317–328](../../patches/android.patch#L8180-L8191) | [KeyboardParityTest 928](../../tests/android/tablet/KeyboardParityTest.java#L928) |
| M17.6 粘贴本机文字、剪贴板 | [DesktopKeyboard.java 112–165](../../patches/android.patch#L7975-L8028) | [KeyboardParityTest 521](../../tests/android/tablet/KeyboardParityTest.java#L521) |
| M17.7 键帽 | [DesktopKeyboard.java 365–387](../../patches/android.patch#L8228-L8250) | [DesktopKeyboardTest 528](../../tests/android/tablet/DesktopKeyboardTest.java#L528) |

### M18 键盘外观与键帽

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M18.1 虚拟键盘、配列与配色 | [KeyboardSettings.java 57–134](../../patches/android.patch#L17628-L17705) | [DesktopKeyboardTest 1083](../../tests/android/tablet/DesktopKeyboardTest.java#L1083) |
| M18.2 平台、试按 | [DesktopKeyCap.java 164–182](../../patches/android.patch#L7747-L7765) | [DesktopKeyboardTest 1144](../../tests/android/tablet/DesktopKeyboardTest.java#L1144) |
| M18.3 键盘地区 | [KeyboardSettings.java 418–447](../../patches/android.patch#L17989-L18018) | [DesktopKeyboardTest 693](../../tests/android/tablet/DesktopKeyboardTest.java#L693) |
| M18.4 键盘配列 | [KeyboardSettings.java 406–417](../../patches/android.patch#L17977-L17988) | [DesktopKeyboardTest 624](../../tests/android/tablet/DesktopKeyboardTest.java#L624) |
| M18.5 按键下沉特效 | [KeyboardSettings.java 136–159](../../patches/android.patch#L17707-L17730) | [DesktopKeyboardTest 1024](../../tests/android/tablet/DesktopKeyboardTest.java#L1024) |
| M18.6 MacBook Neo、MacBook Air、MacBook Pro | [KeyboardSettings.java 448–492](../../patches/android.patch#L18019-L18063) | [DesktopKeyboardTest 960](../../tests/android/tablet/DesktopKeyboardTest.java#L960) |
| M18.7 键盘配色 | [KeyboardSettings.java 456–517](../../patches/android.patch#L18027-L18088) | [DesktopKeyboardTest 960](../../tests/android/tablet/DesktopKeyboardTest.java#L960) |
| M18.8 键帽文字、Shift 键、自定义键帽文字 | [KeyboardSettings.java 564–644](../../patches/android.patch#L18135-L18215) | [DesktopKeyboardTest 693](../../tests/android/tablet/DesktopKeyboardTest.java#L693) |

### M19 快捷键编辑

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M19.1 快捷键设置、取消、保存 | [ShortcutList.java 196–239](../../patches/android.patch#L35627-L35670) | [TabletUiTest 855](../../tests/android/tablet/TabletUiTest.java#L855) |
| M19.2 系统切换、暂无快捷键 | [ShortcutList.java 202–302](../../patches/android.patch#L35633-L35733) | [TabletUiTest 834](../../tests/android/tablet/TabletUiTest.java#L834) |
| M19.3 快捷键列表、删除 | [ShortcutList.java 303–350](../../patches/android.patch#L35734-L35781) | [TabletUiTest 855](../../tests/android/tablet/TabletUiTest.java#L855) |
| M19.4 添加快捷键 | [ShortcutList.java 273–303](../../patches/android.patch#L35704-L35734) | [TabletUiTest 855](../../tests/android/tablet/TabletUiTest.java#L855) |
| M19.5 添加快捷键、编辑快捷键、返回、完成 | [ShortcutList.java 362–414](../../patches/android.patch#L35793-L35845) | [KeyboardParityTest 732](../../tests/android/tablet/KeyboardParityTest.java#L732) |
| M19.6 名称（选填）、收起键盘 | [ComboEditor.java 51–152](../../patches/android.patch#L4027-L4128) | [KeyboardParityTest 732](../../tests/android/tablet/KeyboardParityTest.java#L732) |
| M19.7 选择按键、清空、修饰键 | [ShortcutKeyboard.java 51–111](../../patches/android.patch#L34988-L35048) | [KeyboardParityTest 269](../../tests/android/tablet/KeyboardParityTest.java#L269) |
| M19.8 按键分组 | [ShortcutKeyboard.java 193–271](../../patches/android.patch#L35130-L35208) | [KeyboardParityTest 712](../../tests/android/tablet/KeyboardParityTest.java#L712) |
| M19.9 删除快捷键 | [ShortcutList.java 257–285](../../patches/android.patch#L35688-L35716) | [KeyboardParityTest 900](../../tests/android/tablet/KeyboardParityTest.java#L900) |

### M20 外接键盘

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M20.1 按被控电脑设置键位 | [PhysicalKeyEditor.java 278–315](../../patches/android.patch#L33155-L33192) | [SessionChromeParityTest 1777](../../tests/android/tablet/SessionChromeParityTest.java#L1777) |
| M20.2 取消、自定义键位、保存 | [PhysicalKeyEditor.java 222–245](../../patches/android.patch#L33099-L33122) | [SessionChromeParityTest 1777](../../tests/android/tablet/SessionChromeParityTest.java#L1777) |
| M20.3 选择预设、修饰键 | [PhysicalKeyEditor.java 335–385](../../patches/android.patch#L33212-L33262) | [SessionChromeParityTest 1673](../../tests/android/tablet/SessionChromeParityTest.java#L1673) |
| M20.4 普通键、添加普通键、恢复默认 | [PhysicalKeyEditor.java 335–400](../../patches/android.patch#L33212-L33277) | [SessionChromeParityTest 1777](../../tests/android/tablet/SessionChromeParityTest.java#L1777) |
| M20.5 在桌面显示外接键盘开关 | [PhysicalKeyEditor.java 286–323](../../patches/android.patch#L33163-L33200) | [SessionChromeParityTest 1860](../../tests/android/tablet/SessionChromeParityTest.java#L1860) |
| M20.6 外接键、转发中 | [ExternalKeys.java 162–211](../../patches/android.patch#L10900-L10949) | [SessionChromeParityTest 1713](../../tests/android/tablet/SessionChromeParityTest.java#L1713) |

### M21 组合与快捷操作

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M21.1 快捷操作、我的组合、新建组合 | [ComboEditor.java 323–420](../../patches/android.patch#L4299-L4396) | [KeyboardParityTest 838](../../tests/android/tablet/KeyboardParityTest.java#L838) |
| M21.2 名称与步骤 | [ComboEditor.java 350–449](../../patches/android.patch#L4326-L4425) | [KeyboardParityTest 797](../../tests/android/tablet/KeyboardParityTest.java#L797) |
| M21.3 保存、删除 | [ComboEditor.java 617–673](../../patches/android.patch#L4593-L4649) | [KeyboardParityTest 900](../../tests/android/tablet/KeyboardParityTest.java#L900) |
| M21.4 操作类型、执行、停止 | [SessionActions.java 25–74](../../patches/android.patch#L34008-L34057) | [KeyboardParityTest 875](../../tests/android/tablet/KeyboardParityTest.java#L875) |

### M22 剪贴板

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M22.1 将新复制的文字同步到 Mac | [DesktopCopySync.java 34–97](../../patches/android.patch#L7506-L7569) | [AppleControlsTest 241](../../tests/android/tablet/AppleControlsTest.java#L241) |
| M22.2 系统粘贴、实体 Command 加 V、Mac 的 Control 加 V | [OfficeConnection.java 1340–1462](../../patches/android.patch#L27050-L27172) | [SessionChromeParityTest 1713](../../tests/android/tablet/SessionChromeParityTest.java#L1713) |
| M22.3 剪贴板、粘贴本机文字、读远端文字 | [DesktopClipboardEditor.java 43–112](../../patches/android.patch#L7290-L7359) | [DesktopClipboardEditorTest 91](../../tests/android/tablet/DesktopClipboardEditorTest.java#L91) |
| M22.4 剪贴板文字草稿、整段格式 | [DesktopClipboardEditor.java 66–120](../../patches/android.patch#L7313-L7367) | [DesktopClipboardEditorTest 115](../../tests/android/tablet/DesktopClipboardEditorTest.java#L115) |
| M22.5 写入远端剪贴板、复制纯文字到本机、取消 | [DesktopClipboardEditor.java 109–205](../../patches/android.patch#L7356-L7452) | [DesktopClipboardEditorTest 140](../../tests/android/tablet/DesktopClipboardEditorTest.java#L140) |

### M23 语音

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M23.1 语音输入、中文输出 | [SpeechUi.java 79–145](../../patches/android.patch#L38438-L38504) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.2 开始录音 | [SpeechPanel.java 239–329](../../patches/android.patch#L36770-L36860) | [AppleControlsTest 280](../../tests/android/tablet/AppleControlsTest.java#L280) |
| M23.3 结束并识别、取消 | [SpeechPanel.java 180–217](../../patches/android.patch#L36711-L36748) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.4 待确认文字、清空、确认发送 | [SpeechPanel.java 99–164](../../patches/android.patch#L36630-L36695) | [AppleControlsTest 280](../../tests/android/tablet/AppleControlsTest.java#L280) |

### M24 文件位置与目录

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M24.1 文件传输、关闭 | [FileTransferActivity.java 235–274](../../patches/android.patch#L12278-L12317) | [WorkspaceParityTest 1742](../../tests/android/tablet/WorkspaceParityTest.java#L1742) |
| M24.2 文件位置、所有位置、传输目录 | [FileTransferActivity.java 1442–1492](../../patches/android.patch#L13485-L13535) | [WorkspaceParityTest 1938](../../tests/android/tablet/WorkspaceParityTest.java#L1938) |
| M24.3 设备名称、上次传输结果 | [FileTransferActivity.java 265–289](../../patches/android.patch#L12308-L12332) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M24.4 多选、取消多选、本页全选、取消本页、下载 | [FileTransferActivity.java 1493–1558](../../patches/android.patch#L13536-L13601) | [WorkspaceParityTest 2037](../../tests/android/tablet/WorkspaceParityTest.java#L2037) |
| M24.5 打开旧版传输目录、上传文件、刷新目录、刷新核对、刷新位置 | [FileTransferActivity.java 1528–1576](../../patches/android.patch#L13571-L13619) | [WorkspaceParityTest 1697](../../tests/android/tablet/WorkspaceParityTest.java#L1697) |
| M24.6 上一级、所有位置、路径、只读 | [FileTransferActivity.java 484–525](../../patches/android.patch#L12527-L12568) | [WorkspaceParityTest 1938](../../tests/android/tablet/WorkspaceParityTest.java#L1938) |
| M24.7 位置、文件夹、文件、上一页、下一页 | [FileTransferActivity.java 1608–1675](../../patches/android.patch#L13651-L13718) | [WorkspaceParityTest 2004](../../tests/android/tablet/WorkspaceParityTest.java#L2004) |
| M24.8 兼容文件设备页 | [HandyWorkspace.java 906–1027](../../patches/android.patch#L15141-L15262) | [TabletUiTest 1028](../../tests/android/tablet/TabletUiTest.java#L1028) |

### M25 上传、下载与结果

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M25.1 上传文件、核对上传 | [FileTransferActivity.java 798–858](../../patches/android.patch#L12841-L12901) | [WorkspaceParityTest 1697](../../tests/android/tablet/WorkspaceParityTest.java#L1697) |
| M25.2 下载、核对下载、选保存位置 | [FileTransferActivity.java 682–759](../../patches/android.patch#L12725-L12802) | [WorkspaceParityTest 2037](../../tests/android/tablet/WorkspaceParityTest.java#L2037) |
| M25.3 正在上传、正在下载、取消 | [FileTransferActivity.java 1160–1235](../../patches/android.patch#L13203-L13278) | [WorkspaceParityTest 1786](../../tests/android/tablet/WorkspaceParityTest.java#L1786) |
| M25.4 待核对、收起提示、刷新核对 | [FileTransferActivity.java 1493–1585](../../patches/android.patch#L13536-L13628) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M25.5 传输结果、关闭 | [FileTransferActivity.java 970–1002](../../patches/android.patch#L13013-L13045) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |

### M26 非桌面模式与兼容入口

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M26.1 显示与控制、仅显示 | [OfficeActivity.java 2595–2625](../../patches/android.patch#L24585-L24615) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.2 仅控制、纯文字输入 | [ControlPanel.java 1124–1167](../../patches/android.patch#L6635-L6678) | [AppleControlsTest 202](../../tests/android/tablet/AppleControlsTest.java#L202) |
| M26.3 兼容工具、全屏、工具栏 | [OfficeToolbar.java 256–338](../../patches/android.patch#L29835-L29917) | [SessionChromeParityTest 569](../../tests/android/tablet/SessionChromeParityTest.java#L569) |
| M26.4 兼容快捷键 | [ControlPanel.java 775–832](../../patches/android.patch#L6286-L6343) | [AppleControlsTest 177](../../tests/android/tablet/AppleControlsTest.java#L177) |
| M26.5 触控手势说明 | [TrackpadInput.java 234–318](../../patches/android.patch#L40680-L40764) | [DragBadgeUiTest 264](../../tests/android/tablet/DragBadgeUiTest.java#L264) |
| M26.6 放大画面、调整缩放 | [OfficeActivity.java 1035–1058](../../patches/android.patch#L23025-L23048) | [SessionChromeParityTest 992](../../tests/android/tablet/SessionChromeParityTest.java#L992) |
| M26.7 本机查看 · 单指平移，双指缩放 | [LocalZoomDialog.java 41–79](../../patches/android.patch#L19825-L19863) | [SessionChromeParityTest 197](../../tests/android/tablet/SessionChromeParityTest.java#L197) |
| M26.8 定位光标 | [OfficeCursorOverlay.java 27–45](../../patches/android.patch#L27318-L27336) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.9 缩小、百分比、放大 | [LocalZoomDialog.java 81–100](../../patches/android.patch#L19865-L19884) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.10 还原 | [LocalZoomDialog.java 92–109](../../patches/android.patch#L19876-L19893) | [SessionChromeParityTest 166](../../tests/android/tablet/SessionChromeParityTest.java#L166) |
| M26.11 完成 | [LocalZoomDialog.java 97–166](../../patches/android.patch#L19881-L19950) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.12 本机平移与捏合 | [LocalZoomDialog.java 202–255](../../patches/android.patch#L19986-L20039) | [SessionChromeParityTest 300](../../tests/android/tablet/SessionChromeParityTest.java#L300) |
| M26.13 进入兼容工具 | [OfficeToolbar.java 235–267](../../patches/android.patch#L29814-L29846) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.14 窄屏兼容栏 | [OfficeCompactTools.java 140–228](../../patches/android.patch#L25367-L25455) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.15 画面与输入 | [OfficeCompactTools.java 288–348](../../patches/android.patch#L25515-L25575) | [SessionChromeParityTest 861](../../tests/android/tablet/SessionChromeParityTest.java#L861) |
| M26.16 鼠标、触控和光标 | [OfficeCursorOverlay.java 98–118](../../patches/android.patch#L27389-L27409) | [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.17 旧触控板与体感 | [OfficeCompactTools.java 127–138](../../patches/android.patch#L25354-L25365) | [SessionChromeParityTest 900](../../tests/android/tablet/SessionChromeParityTest.java#L900) |
| M26.18 连接统计 | [OfficeCompactTools.java 180–228](../../patches/android.patch#L25407-L25455) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.19 统计明细 | [OfficeCompactTools.java 372–409](../../patches/android.patch#L25599-L25636) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.20 旧平板竖屏操作区 | [OfficeToolbar.java 338–380](../../patches/android.patch#L29917-L29959) | [SessionChromeParityTest 722](../../tests/android/tablet/SessionChromeParityTest.java#L722) |

### M27 设备页会话标签

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M27.1 会话标签栏 | [HandyWorkspace.java 797–867](../../patches/android.patch#L15032-L15102) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.2 设备 | [HandyWorkspace.java 803–820](../../patches/android.patch#L15038-L15055) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.3 标签顺序与滚动 | [HandyWorkspace.java 821–841](../../patches/android.patch#L15056-L15076) | [WorkspaceParityTest 907](../../tests/android/tablet/WorkspaceParityTest.java#L907) |
| M27.4 会话名称 | [OfficeSessionMenu.java 62–80](../../patches/android.patch#L28948-L28966) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.5 关闭单台 | [HandyWorkspace.java 845–858](../../patches/android.patch#L15080-L15093) | [WorkspaceParityTest 1252](../../tests/android/tablet/WorkspaceParityTest.java#L1252) |
| M27.6 添加电脑 | [HandyWorkspace.java 860–867](../../patches/android.patch#L15095-L15102) | [WorkspaceParityTest 944](../../tests/android/tablet/WorkspaceParityTest.java#L944) |
| M27.7 切回桌面、仅显示 | [HandyWorkspace.java 2021–2038](../../patches/android.patch#L16256-L16273) | [WorkspaceParityTest 1320](../../tests/android/tablet/WorkspaceParityTest.java#L1320) |
| M27.8 后台、恢复 | [OfficeSessions.java 128–154](../../patches/android.patch#L29282-L29308) | [WorkspaceParityTest 1015](../../tests/android/tablet/WorkspaceParityTest.java#L1015) |
| M27.9 恢复失败、返回 | [HandyWorkspace.java 80–151](../../patches/android.patch#L14315-L14386) | [WorkspaceParityTest 1075](../../tests/android/tablet/WorkspaceParityTest.java#L1075) |
