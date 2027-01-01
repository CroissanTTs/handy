# Android RC 43 与 Apple 101 的移动端核对

按 [Apple 101 的控件表](https://github.com/CroissanTTs/handy/blob/9035715d1d8cef23dfe3f0ae12896649e6faf0d0/docs/collaboration/handy-design-v2-controls.md)核对 27 组、175 项。134 项行为对齐，41 项存在平台、协议或本次待合入的差异。分项记录见 [JSON](android-v2-controls.json)。

## 电脑键盘

RC 43 根据用户选择的 [B 版](keyboard-portrait-43.html) 实现窄屏分页。相对 [RC 42](windows-apple-android-rc42.md) 新增四项待 Apple 集成的差异，分别为 M17.1、M17.2、M17.3 和 M17.7。已备好 [Apple 101 补丁](apple-keyboard-portrait-43.patch)与[接入和对照步骤](windows-android-portrait-43.md)。Apple 101 原有大键盘仍可左右滚动。以下清单保留该版原始控件名称以便定位。

- 横屏与竖屏都按键盘所在容器的实际宽度决定版式。手机竖屏和分屏窗口默认打开字母页，宽屏保留原配列。
- 点「功能」里的右侧修饰键，切回「字母」再点 V，验证跨页只发一组快捷键。切机或失焦后重试应只发 V。未授权时本机粘贴与剪贴板都不显示。
- 复查 320、390、640、768、844 和 1024 dp 下的主键盘与数字页。进入窄屏后不能横向拖动键区。屏幕较矮时可以上下滚动，页签保持可点。

## 平台差异与待集成内容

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
- **M17.1 电脑键盘**　DesktopKeyboard.heightIn 在窄屏保留 44 dp 固定栏和五排键位，含底部留白最高 272 dp。按可用宽度决定分页，过矮时可纵向滚动。换目标、配列和地区回到主区，失焦或关闭作废旧点击。Apple 101 的旧版在窄屏可横向滚动。
- **M17.2 主键盘、导航与数字**　Mac 宽屏延续主键盘、导航与数字。窄于 688 dp 时显示字母、功能、数字三页。三排字母位置固定，功能页保留右修饰键和地区键。RC 43 新增，Apple 补丁待集成。
- **M17.3 功能与数字、数字与菜单、104 键**　DesktopKeys 在 72、86、104 键主区放得下时保留原布局。较窄时与 Mac 同用三页，数字页中的主区数字和小键盘使用独立键码。Apple 101 仍沿用大键盘滚动。
- **M17.4 配列与配色**　DesktopKeyboard.sizeTabs 在分页时显示 44 dp 的配色图标，保留读屏名。宽屏保留「配列与配色」。进入配色页前清空待发送的组合。低于三页签所需宽度时用一个按钮轮换三页。
- **M17.6 粘贴本机文字、剪贴板**　DesktopKeyboard 在分页时将本机粘贴和剪贴板分别显示为 44 dp 图标。未获授权的操作不出现，切机使旧按钮失效。iOS 15 与 16 以上沿用各自的系统授权和粘贴方式。
- **M17.7 键帽**　DesktopKeyCap 在分页时保留 44 dp 行高，按实际宽度等分。左下角明示 Tab，空格居底，Enter 在 → 上方。保留自定义文字、左右键及方向箭头。失焦时拦截触控并从读屏隐藏，恢复后旧点击无效。Apple 101 没有分页。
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
| M01.1 我的电脑、设置 | [HandyWorkspace.java 914–986](../../patches/android.patch#L15537-L15609) | [WorkspaceParityTest 262](../../tests/android/tablet/WorkspaceParityTest.java#L262) |
| M01.2 电脑行 | [HandyWorkspace.java 1418–1507](../../patches/android.patch#L16041-L16130) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M01.3 共享发现 · 未配对 | [HandyWorkspace.java 1159–1199](../../patches/android.patch#L15782-L15822) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |
| M01.4 还没有电脑、没有符合条件的电脑 | [HandyWorkspace.java 1110–1158](../../patches/android.patch#L15733-L15781) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M01.5 添加电脑 | [HandyWorkspace.java 1004–1035](../../patches/android.patch#L15627-L15658) | [WorkspaceParityTest 461](../../tests/android/tablet/WorkspaceParityTest.java#L461) |

### M02 设备状态、搜索与筛选

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M02.1 搜索电脑、清除搜索 | [HandyWorkspace.java 937–977](../../patches/android.patch#L15560-L15600) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M02.2 筛选设备 | [HandyWorkspace.java 2016–2024](../../patches/android.patch#L16639-L16647) | [WorkspaceParityTest 383](../../tests/android/tablet/WorkspaceParityTest.java#L383) |
| M02.3 刷新已知设备状态 | [HandyWorkspace.java 386–454](../../patches/android.patch#L15009-L15077) | [WorkspaceParityTest 383](../../tests/android/tablet/WorkspaceParityTest.java#L383) |
| M02.4 设备状态 | [DesktopPresence.java 147–184](../../patches/android.patch#L9076-L9113) | [WorkspaceParityTest 334](../../tests/android/tablet/WorkspaceParityTest.java#L334) |
| M02.5 受限与身份异常 | [DesktopPresence.java 50–93](../../patches/android.patch#L8979-L9022) | [DesktopPresenceUiTest 170](../../tests/android/tablet/DesktopPresenceUiTest.java#L170) |

### M03 详情与设备选项

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M03.1 我的电脑、返回、设备详情 | [HandyWorkspace.java 1044–1072](../../patches/android.patch#L15667-L15695) | [WorkspaceParityTest 244](../../tests/android/tablet/WorkspaceParityTest.java#L244) |
| M03.2 固定这台电脑、取消固定 | [HandyWorkspace.java 1073–1082](../../patches/android.patch#L15696-L15705) | [WorkspaceParityTest 301](../../tests/android/tablet/WorkspaceParityTest.java#L301) |
| M03.3 设备选项 | [HandyWorkspace.java 1073–1108](../../patches/android.patch#L15696-L15731) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M03.4 设备预览、名称和状态 | [HandyWorkspace.java 1294–1347](../../patches/android.patch#L15917-L15970) | [WorkspaceParityTest 145](../../tests/android/tablet/WorkspaceParityTest.java#L145) |
| M03.5 连接桌面、切回桌面 | [HandyWorkspace.java 1348–1376](../../patches/android.patch#L15971-L15999) | [WorkspaceParityTest 1320](../../tests/android/tablet/WorkspaceParityTest.java#L1320) |
| M03.6 鼠标与键盘、文件传输 | [HandyWorkspace.java 1377–1390](../../patches/android.patch#L16000-L16013) | [TabletUiTest 1372](../../tests/android/tablet/TabletUiTest.java#L1372) |
| M03.7 画面、修改名称、本机备注、共享发现 | [HandyWorkspace.java 1580–1600](../../patches/android.patch#L16203-L16223) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M03.8 连接方式、邀请与诊断、重新授权、移除配对 | [HandyWorkspace.java 1600–1635](../../patches/android.patch#L16223-L16258) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |

### M04 添加电脑与扫描

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M04.1 取消、添加电脑 | [HandyWorkspace.java 1787–1834](../../patches/android.patch#L16410-L16457) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.2 输入电脑地址、继续 | [HandyWorkspace.java 1790–1821](../../patches/android.patch#L16413-L16444) | [WorkspaceParityTest 461](../../tests/android/tablet/WorkspaceParityTest.java#L461) |
| M04.3 扫描电脑上的二维码、停止扫描 | [QrScannerActivity.java 36–86](../../patches/android.patch#L34560-L34610) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.4 查找附近电脑、停止查找 | [HandyWorkspace.java 1980–2004](../../patches/android.patch#L16603-L16627) | [WorkspaceParityTest 728](../../tests/android/tablet/WorkspaceParityTest.java#L728) |
| M04.5 使用邀请链接、核对链接 | [HandyWorkspace.java 1897–1969](../../patches/android.patch#L16520-L16592) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M04.6 核对被控电脑、使用此地址、重新选择 | [HandyWorkspace.java 1910–1952](../../patches/android.patch#L16533-L16575) | [WorkspaceParityTest 1586](../../tests/android/tablet/WorkspaceParityTest.java#L1586) |

### M05 改名、备注、共享发现

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M05.1 取消、本机名称或修改设备名称、保存 | [DeviceNameEditor.java 32–139](../../patches/android.patch#L10002-L10109) | [WorkspaceParityTest 599](../../tests/android/tablet/WorkspaceParityTest.java#L599) |
| M05.2 本机备注、修改本机代号 | [DeviceNameEditor.java 28–76](../../patches/android.patch#L9998-L10046) | [WorkspaceParityTest 599](../../tests/android/tablet/WorkspaceParityTest.java#L599) |
| M05.3 共享发现 | [DeviceNameEditor.java 141–167](../../patches/android.patch#L10111-L10137) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |
| M05.4 共享发现 · 未配对、已核对地址 | [HandyWorkspace.java 1200–1266](../../patches/android.patch#L15823-L15889) | [WorkspaceParityTest 645](../../tests/android/tablet/WorkspaceParityTest.java#L645) |

### M06 连接方式、邀请与诊断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M06.1 连接方式、优先直连 | [HandyWorkspace.java 1756–1771](../../patches/android.patch#L16379-L16394) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M06.2 临时邀请、本次用途 | [PcPairActivity.java 176–228](../../patches/android.patch#L33011-L33063) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M06.3 本次核对安全码、机主已指定这台设备 | [PcPairActivity.java 185–254](../../patches/android.patch#L33020-L33089) | [WorkspaceParityTest 777](../../tests/android/tablet/WorkspaceParityTest.java#L777) |
| M06.4 联调与诊断 | [HandyWorkspace.java 1643–1696](../../patches/android.patch#L16266-L16319) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |
| M06.5 本次连接诊断 | [ConnectionCheck.java 21–91](../../patches/android.patch#L5036-L5106) | [WorkspaceParityTest 203](../../tests/android/tablet/WorkspaceParityTest.java#L203) |

### M07 记忆画面与恢复授权

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M07.1 取消、画面、保存 | [PictureSettings.java 186–214](../../patches/android.patch#L34438-L34466) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.2 画面策略、桌面分辨率 | [PictureSettings.java 123–142](../../patches/android.patch#L34375-L34394) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.3 更多设置、远程画面刷新率 | [PictureSettings.java 143–192](../../patches/android.patch#L34395-L34444) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.4 重新授权 | [HandyWorkspace.java 1697–1754](../../patches/android.patch#L16320-L16377) | [WorkspaceParityTest 1459](../../tests/android/tablet/WorkspaceParityTest.java#L1459) |
| M07.5 移除这台电脑的配对、确认移除、取消 | [PcPairActivity.java 688–741](../../patches/android.patch#L33523-L33576) | [WorkspaceParityTest 687](../../tests/android/tablet/WorkspaceParityTest.java#L687) |

### M08 设置首页与画质

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M08.1 设置、完成 | [WorkspaceTools.java 40–84](../../patches/android.patch#L43478-L43522) | [WorkspaceParityTest 485](../../tests/android/tablet/WorkspaceParityTest.java#L485) |
| M08.2 本机名称、短暂断线后自动重连、界面外观 | [WorkspaceTools.java 185–193](../../patches/android.patch#L43623-L43631) | [AppleControlsTest 399](../../tests/android/tablet/AppleControlsTest.java#L399) |
| M08.3 画质与流量 | [StreamProfiles.java 54–148](../../patches/android.patch#L40193-L40287) | [WorkspaceParityTest 527](../../tests/android/tablet/WorkspaceParityTest.java#L527) |
| M08.4 工作模式 | [WorkspaceTools.java 267–289](../../patches/android.patch#L43705-L43727) | [AppleControlsTest 87](../../tests/android/tablet/AppleControlsTest.java#L87) |
| M08.5 共享剪贴板 | [WorkspaceTools.java 199–202](../../patches/android.patch#L43637-L43640) | [WorkspaceParityTest 558](../../tests/android/tablet/WorkspaceParityTest.java#L558) |
| M08.6 双指滚动、键盘打开时允许操作桌面 | [WorkspaceTools.java 203–207](../../patches/android.patch#L43641-L43645) | [TabletUiTest 521](../../tests/android/tablet/TabletUiTest.java#L521) |
| M08.7 快捷键设置、快捷操作、虚拟键盘、外接键盘 | [WorkspaceTools.java 208–213](../../patches/android.patch#L43646-L43651) | [DesktopKeyboardTest 1147](../../tests/android/tablet/DesktopKeyboardTest.java#L1147) |
| M08.8 关于、Handy | [WorkspaceTools.java 214–224](../../patches/android.patch#L43652-L43662) | [WorkspaceParityTest 485](../../tests/android/tablet/WorkspaceParityTest.java#L485) |

### M09 配对与首帧

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M09.1 正在连接桌面、正在连接电脑、正在连接文件 | [ConnectionScreen.java 43–161](../../patches/android.patch#L5200-L5318) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |
| M09.2 核对安全码 | [PcPairActivity.java 535–592](../../patches/android.patch#L33370-L33427) | [WorkspaceParityTest 1379](../../tests/android/tablet/WorkspaceParityTest.java#L1379) |
| M09.3 取消 | [ConnectionScreen.java 92–155](../../patches/android.patch#L5249-L5312) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |
| M09.4 首帧、正在等待新画面 | [OfficeActivity.java 1769–1809](../../patches/android.patch#L24227-L24267) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |

### M10 使用中与中断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M10.1 设备使用中 | [DesktopAlerts.java 31–104](../../patches/android.patch#L7233-L7306) | [AppleControlsTest 322](../../tests/android/tablet/AppleControlsTest.java#L322) |
| M10.2 正在核对、占用原因 | [DesktopReleaseDialog.java 37–87](../../patches/android.patch#L9299-L9349) | [SessionChromeParityTest 1463](../../tests/android/tablet/SessionChromeParityTest.java#L1463) |
| M10.3 返回、断开并连接 | [DesktopAlerts.java 92–128](../../patches/android.patch#L7294-L7330) | [SessionChromeParityTest 1503](../../tests/android/tablet/SessionChromeParityTest.java#L1503) |
| M10.4 连接中断、返回、重新连接 | [HandyWorkspace.java 94–153](../../patches/android.patch#L14717-L14776) | [WorkspaceParityTest 1015](../../tests/android/tablet/WorkspaceParityTest.java#L1015) |

### M11 恢复与切机

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M11.1 正在恢复桌面、取消 | [ConnectionScreen.java 187–227](../../patches/android.patch#L5344-L5384) | [SessionChromeParityTest 1555](../../tests/android/tablet/SessionChromeParityTest.java#L1555) |
| M11.2 切换电脑、完成 | [OfficeSessionMenu.java 81–122](../../patches/android.patch#L29807-L29848) | [SessionChromeParityTest 2192](../../tests/android/tablet/SessionChromeParityTest.java#L2192) |
| M11.3 电脑行 | [OfficeSessionMenu.java 123–170](../../patches/android.patch#L29849-L29896) | [SessionChromeParityTest 2230](../../tests/android/tablet/SessionChromeParityTest.java#L2230) |
| M11.4 连接另一台电脑 | [OfficeSessionMenu.java 171–210](../../patches/android.patch#L29897-L29936) | [SessionChromeParityTest 2230](../../tests/android/tablet/SessionChromeParityTest.java#L2230) |
| M11.5 受限空间、仅显示 | [OfficeSessionMenu.java 81–160](../../patches/android.patch#L29807-L29886) | [SessionChromeParityTest 2192](../../tests/android/tablet/SessionChromeParityTest.java#L2192) |

### M12 沉浸桌面与浮动侧栏

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M12.1 全屏桌面 | [OfficeToolbar.java 256–337](../../patches/android.patch#L30721-L30802) | [TabletUiTest 138](../../tests/android/tablet/TabletUiTest.java#L138) |
| M12.2 信号、切换电脑 | [TabletSessionTools.java 63–151](../../patches/android.patch#L40418-L40506) | [SessionChromeParityTest 1109](../../tests/android/tablet/SessionChromeParityTest.java#L1109) |
| M12.3 展开工具栏 | [TabletSessionTools.java 267–292](../../patches/android.patch#L40622-L40647) | [SessionChromeParityTest 1109](../../tests/android/tablet/SessionChromeParityTest.java#L1109) |
| M12.4 断开连接 | [TabletSessionTools.java 249–266](../../patches/android.patch#L40604-L40621) | [SessionChromeParityTest 1162](../../tests/android/tablet/SessionChromeParityTest.java#L1162) |
| M12.5 画面 | [TabletSessionTools.java 402–470](../../patches/android.patch#L40757-L40825) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M12.6 鼠标 | [TabletSessionTools.java 686–728](../../patches/android.patch#L41041-L41083) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M12.7 输入 | [TabletSessionTools.java 98–139](../../patches/android.patch#L40453-L40494) | [TabletUiTest 613](../../tests/android/tablet/TabletUiTest.java#L613) |
| M12.8 外接键盘入口 | [TabletSessionTools.java 110–151](../../patches/android.patch#L40465-L40506) | [SessionChromeParityTest 2012](../../tests/android/tablet/SessionChromeParityTest.java#L2012) |
| M12.9 收起 | [TabletSessionTools.java 322–347](../../patches/android.patch#L40677-L40702) | [SessionChromeParityTest 1109](../../tests/android/tablet/SessionChromeParityTest.java#L1109) |

### M13 信号与详细诊断

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M13.1 连接状态 | [DesktopTiming.java 13–52](../../patches/android.patch#L9406-L9445) | [TabletUiTest 321](../../tests/android/tablet/TabletUiTest.java#L321) |
| M13.2 连接状态、详细诊断、关闭 | [TabletSessionTools.java 779–856](../../patches/android.patch#L41134-L41211) | [SessionChromeParityTest 1376](../../tests/android/tablet/SessionChromeParityTest.java#L1376) |
| M13.3 TCP 往返、下载、接收帧率 | [TabletSessionTools.java 763–793](../../patches/android.patch#L41118-L41148) | [SessionChromeParityTest 1376](../../tests/android/tablet/SessionChromeParityTest.java#L1376) |
| M13.4 详细诊断内容 | [TabletSessionTools.java 916–953](../../patches/android.patch#L41271-L41308) | [SessionChromeParityTest 1440](../../tests/android/tablet/SessionChromeParityTest.java#L1440) |

### M14 画面、分辨率

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M14.1 画面、关闭面板 | [TabletSessionTools.java 402–482](../../patches/android.patch#L40757-L40837) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.2 办公优先、自动均衡、视频优先 | [TabletSessionTools.java 609–662](../../patches/android.patch#L40964-L41017) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.3 接收画面、调整分辨率 | [TabletSessionTools.java 609–663](../../patches/android.patch#L40964-L41018) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.4 还原画面 | [OfficeActivity.java 1073–1104](../../patches/android.patch#L23531-L23562) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |
| M14.5 分辨率、返回画面 | [OfficeActivity.java 1159–1207](../../patches/android.patch#L23617-L23665) | [SessionChromeParityTest 1193](../../tests/android/tablet/SessionChromeParityTest.java#L1193) |

### M15 鼠标、触控与拖拽

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M15.1 鼠标与触控 | [TabletSessionTools.java 452–504](../../patches/android.patch#L40807-L40859) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M15.2 使用鼠标、使用触控 | [TabletSessionTools.java 664–711](../../patches/android.patch#L41019-L41066) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M15.3 悬停、显示鼠标 | [OfficeActivity.java 1337–1374](../../patches/android.patch#L23795-L23832) | [SessionChromeParityTest 1255](../../tests/android/tablet/SessionChromeParityTest.java#L1255) |
| M15.4 光标大小 | [OfficeDesktopView.java 454–489](../../patches/android.patch#L28654-L28689) | [TabletUiTest 1234](../../tests/android/tablet/TabletUiTest.java#L1234) |
| M15.5 移动、缩放与拖拽中 | [DragBadge.java 32–119](../../patches/android.patch#L11010-L11097) | [SessionChromeParityTest 1632](../../tests/android/tablet/SessionChromeParityTest.java#L1632) |

### M16 系统输入与功能栏

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M16.1 点输入 | [InputDock.java 575–597](../../patches/android.patch#L17453-L17475) | [KeyboardParityTest 198](../../tests/android/tablet/KeyboardParityTest.java#L198) |
| M16.2 已保存快捷键 | [InputDock.java 505–544](../../patches/android.patch#L17383-L17422) | [KeyboardParityTest 300](../../tests/android/tablet/KeyboardParityTest.java#L300) |
| M16.3 快捷键设置 | [InputDock.java 149–157](../../patches/android.patch#L17027-L17035) | [KeyboardParityTest 727](../../tests/android/tablet/KeyboardParityTest.java#L727) |
| M16.4 打开电脑键盘、收起电脑键盘 | [InputDock.java 748–763](../../patches/android.patch#L17626-L17641) | [KeyboardParityTest 536](../../tests/android/tablet/KeyboardParityTest.java#L536) |
| M16.5 语音输入 | [InputDock.java 158–168](../../patches/android.patch#L17036-L17046) | [KeyboardParityTest 300](../../tests/android/tablet/KeyboardParityTest.java#L300) |
| M16.6 收起键盘、弹出键盘 | [InputDock.java 751–763](../../patches/android.patch#L17629-L17641) | [KeyboardParityTest 133](../../tests/android/tablet/KeyboardParityTest.java#L133) |
| M16.7 收起功能栏、展开功能栏 | [InputDock.java 170–188](../../patches/android.patch#L17048-L17066) | [KeyboardParityTest 300](../../tests/android/tablet/KeyboardParityTest.java#L300) |
| M16.8 系统粘贴、回车、退格 | [ControlPanel.java 739–770](../../patches/android.patch#L6310-L6341) | [KeyboardParityTest 756](../../tests/android/tablet/KeyboardParityTest.java#L756) |

### M17 电脑键盘

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M17.1 电脑键盘 | [DesktopKeyboard.java 108–117](../../patches/android.patch#L8119-L8128) | [DesktopKeyboardTest 445](../../tests/android/tablet/DesktopKeyboardTest.java#L445) |
| M17.2 主键盘、导航与数字 | [DesktopKeys.java 37–88](../../patches/android.patch#L8584-L8635) | [DesktopKeyboardTest 487](../../tests/android/tablet/DesktopKeyboardTest.java#L487) |
| M17.3 功能与数字、数字与菜单、104 键 | [DesktopKeyboard.java 474–523](../../patches/android.patch#L8485-L8534) | [DesktopKeyboardTest 537](../../tests/android/tablet/DesktopKeyboardTest.java#L537) |
| M17.4 配列与配色 | [DesktopKeyboard.java 240–285](../../patches/android.patch#L8251-L8296) | [DesktopKeyboardTest 1061](../../tests/android/tablet/DesktopKeyboardTest.java#L1061) |
| M17.5 取消、单独发送 | [DesktopKeyboard.java 155–191](../../patches/android.patch#L8166-L8202) | [KeyboardParityTest 1013](../../tests/android/tablet/KeyboardParityTest.java#L1013) |
| M17.6 粘贴本机文字、剪贴板 | [DesktopKeyboard.java 145–191](../../patches/android.patch#L8156-L8202) | [TabletUiTest 768](../../tests/android/tablet/TabletUiTest.java#L768) |
| M17.7 键帽 | [DesktopKeyCap.java 170–202](../../patches/android.patch#L7866-L7898) | [DesktopKeyboardTest 487](../../tests/android/tablet/DesktopKeyboardTest.java#L487) |

### M18 键盘外观与键帽

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M18.1 虚拟键盘、配列与配色 | [KeyboardSettings.java 57–134](../../patches/android.patch#L18063-L18140) | [DesktopKeyboardTest 1147](../../tests/android/tablet/DesktopKeyboardTest.java#L1147) |
| M18.2 平台、试按 | [DesktopKeyCap.java 170–217](../../patches/android.patch#L7866-L7913) | [DesktopKeyboardTest 1208](../../tests/android/tablet/DesktopKeyboardTest.java#L1208) |
| M18.3 键盘地区 | [KeyboardSettings.java 418–447](../../patches/android.patch#L18424-L18453) | [DesktopKeyboardTest 749](../../tests/android/tablet/DesktopKeyboardTest.java#L749) |
| M18.4 键盘配列 | [KeyboardSettings.java 406–417](../../patches/android.patch#L18412-L18423) | [DesktopKeyboardTest 680](../../tests/android/tablet/DesktopKeyboardTest.java#L680) |
| M18.5 按键下沉特效 | [KeyboardSettings.java 136–159](../../patches/android.patch#L18142-L18165) | [DesktopKeyboardTest 1088](../../tests/android/tablet/DesktopKeyboardTest.java#L1088) |
| M18.6 MacBook Neo、MacBook Air、MacBook Pro | [KeyboardSettings.java 448–492](../../patches/android.patch#L18454-L18498) | [DesktopKeyboardTest 1020](../../tests/android/tablet/DesktopKeyboardTest.java#L1020) |
| M18.7 键盘配色 | [KeyboardSettings.java 456–517](../../patches/android.patch#L18462-L18523) | [DesktopKeyboardTest 1020](../../tests/android/tablet/DesktopKeyboardTest.java#L1020) |
| M18.8 键帽文字、Shift 键、自定义键帽文字 | [KeyboardSettings.java 564–644](../../patches/android.patch#L18570-L18650) | [DesktopKeyboardTest 749](../../tests/android/tablet/DesktopKeyboardTest.java#L749) |

### M19 快捷键编辑

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M19.1 快捷键设置、取消、保存 | [ShortcutList.java 247–291](../../patches/android.patch#L36611-L36655) | [TabletUiTest 870](../../tests/android/tablet/TabletUiTest.java#L870) |
| M19.2 系统切换、暂无快捷键 | [ShortcutList.java 254–352](../../patches/android.patch#L36618-L36716) | [TabletUiTest 849](../../tests/android/tablet/TabletUiTest.java#L849) |
| M19.3 快捷键列表、删除 | [ShortcutList.java 353–589](../../patches/android.patch#L36717-L36953) | [TabletUiTest 870](../../tests/android/tablet/TabletUiTest.java#L870) |
| M19.4 添加快捷键 | [ShortcutList.java 315–355](../../patches/android.patch#L36679-L36719) | [TabletUiTest 870](../../tests/android/tablet/TabletUiTest.java#L870) |
| M19.5 添加快捷键、编辑快捷键、返回、完成 | [ShortcutList.java 601–655](../../patches/android.patch#L36965-L37019) | [KeyboardParityTest 817](../../tests/android/tablet/KeyboardParityTest.java#L817) |
| M19.6 名称（选填）、收起键盘 | [ComboEditor.java 51–178](../../patches/android.patch#L4032-L4159) | [KeyboardParityTest 817](../../tests/android/tablet/KeyboardParityTest.java#L817) |
| M19.7 选择按键、清空、修饰键 | [ShortcutKeyboard.java 51–111](../../patches/android.patch#L35916-L35976) | [KeyboardParityTest 269](../../tests/android/tablet/KeyboardParityTest.java#L269) |
| M19.8 按键分组 | [ShortcutKeyboard.java 193–271](../../patches/android.patch#L36058-L36136) | [KeyboardParityTest 797](../../tests/android/tablet/KeyboardParityTest.java#L797) |
| M19.9 删除快捷键 | [ShortcutList.java 303–333](../../patches/android.patch#L36667-L36697) | [KeyboardParityTest 985](../../tests/android/tablet/KeyboardParityTest.java#L985) |

### M20 外接键盘

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M20.1 按被控电脑设置键位 | [PhysicalKeyEditor.java 282–319](../../patches/android.patch#L34083-L34120) | [SessionChromeParityTest 1929](../../tests/android/tablet/SessionChromeParityTest.java#L1929) |
| M20.2 取消、自定义键位、保存 | [PhysicalKeyEditor.java 226–249](../../patches/android.patch#L34027-L34050) | [SessionChromeParityTest 1929](../../tests/android/tablet/SessionChromeParityTest.java#L1929) |
| M20.3 选择预设、修饰键 | [PhysicalKeyEditor.java 339–389](../../patches/android.patch#L34140-L34190) | [SessionChromeParityTest 1673](../../tests/android/tablet/SessionChromeParityTest.java#L1673) |
| M20.4 普通键、添加普通键、恢复默认 | [PhysicalKeyEditor.java 339–404](../../patches/android.patch#L34140-L34205) | [SessionChromeParityTest 1929](../../tests/android/tablet/SessionChromeParityTest.java#L1929) |
| M20.5 在桌面显示外接键盘开关 | [PhysicalKeyEditor.java 290–327](../../patches/android.patch#L34091-L34128) | [SessionChromeParityTest 2012](../../tests/android/tablet/SessionChromeParityTest.java#L2012) |
| M20.6 外接键、转发中 | [ExternalKeys.java 171–227](../../patches/android.patch#L11281-L11337) | [SessionChromeParityTest 1713](../../tests/android/tablet/SessionChromeParityTest.java#L1713) |

### M21 组合与快捷操作

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M21.1 快捷操作、我的组合、新建组合 | [ComboEditor.java 345–442](../../patches/android.patch#L4326-L4423) | [KeyboardParityTest 923](../../tests/android/tablet/KeyboardParityTest.java#L923) |
| M21.2 名称与步骤 | [ComboEditor.java 372–471](../../patches/android.patch#L4353-L4452) | [KeyboardParityTest 882](../../tests/android/tablet/KeyboardParityTest.java#L882) |
| M21.3 保存、删除 | [ComboEditor.java 638–700](../../patches/android.patch#L4619-L4681) | [KeyboardParityTest 985](../../tests/android/tablet/KeyboardParityTest.java#L985) |
| M21.4 操作类型、执行、停止 | [SessionActions.java 25–74](../../patches/android.patch#L34936-L34985) | [KeyboardParityTest 960](../../tests/android/tablet/KeyboardParityTest.java#L960) |

### M22 剪贴板

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M22.1 将新复制的文字同步到 Mac | [DesktopCopySync.java 34–102](../../patches/android.patch#L7614-L7682) | [AppleControlsTest 241](../../tests/android/tablet/AppleControlsTest.java#L241) |
| M22.2 复制、剪切、粘贴快捷键和系统粘贴 | [OfficeConnection.java 1447–1516](../../patches/android.patch#L27796-L27865) | [SessionChromeParityTest 1776](../../tests/android/tablet/SessionChromeParityTest.java#L1776) |
| M22.3 剪贴板、粘贴本机文字、读远端文字 | [DesktopClipboardEditor.java 43–112](../../patches/android.patch#L7398-L7467) | [DesktopClipboardEditorTest 91](../../tests/android/tablet/DesktopClipboardEditorTest.java#L91) |
| M22.4 剪贴板文字草稿、整段格式 | [DesktopClipboardEditor.java 66–120](../../patches/android.patch#L7421-L7475) | [DesktopClipboardEditorTest 115](../../tests/android/tablet/DesktopClipboardEditorTest.java#L115) |
| M22.5 写入远端剪贴板、复制纯文字到本机、取消 | [DesktopClipboardEditor.java 109–205](../../patches/android.patch#L7464-L7560) | [DesktopClipboardEditorTest 140](../../tests/android/tablet/DesktopClipboardEditorTest.java#L140) |

### M23 语音

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M23.1 语音输入、中文输出 | [SpeechUi.java 79–145](../../patches/android.patch#L39613-L39679) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.2 开始录音 | [SpeechPanel.java 239–329](../../patches/android.patch#L37945-L38035) | [AppleControlsTest 287](../../tests/android/tablet/AppleControlsTest.java#L287) |
| M23.3 结束并识别、取消 | [SpeechPanel.java 180–217](../../patches/android.patch#L37886-L37923) | [AppleControlsTest 128](../../tests/android/tablet/AppleControlsTest.java#L128) |
| M23.4 待确认文字、清空、确认发送 | [SpeechPanel.java 99–164](../../patches/android.patch#L37805-L37870) | [AppleControlsTest 287](../../tests/android/tablet/AppleControlsTest.java#L287) |

### M24 文件位置与目录

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M24.1 文件传输、关闭 | [FileTransferActivity.java 235–274](../../patches/android.patch#L12666-L12705) | [WorkspaceParityTest 1742](../../tests/android/tablet/WorkspaceParityTest.java#L1742) |
| M24.2 文件位置、所有位置、传输目录 | [FileTransferActivity.java 1442–1492](../../patches/android.patch#L13873-L13923) | [WorkspaceParityTest 1938](../../tests/android/tablet/WorkspaceParityTest.java#L1938) |
| M24.3 设备名称、上次传输结果 | [FileTransferActivity.java 265–289](../../patches/android.patch#L12696-L12720) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M24.4 多选、取消多选、本页全选、取消本页、下载 | [FileTransferActivity.java 1493–1558](../../patches/android.patch#L13924-L13989) | [WorkspaceParityTest 2037](../../tests/android/tablet/WorkspaceParityTest.java#L2037) |
| M24.5 打开旧版传输目录、上传文件、刷新目录、刷新核对、刷新位置 | [FileTransferActivity.java 1528–1576](../../patches/android.patch#L13959-L14007) | [WorkspaceParityTest 1697](../../tests/android/tablet/WorkspaceParityTest.java#L1697) |
| M24.6 上一级、所有位置、路径、只读 | [FileTransferActivity.java 484–525](../../patches/android.patch#L12915-L12956) | [WorkspaceParityTest 1938](../../tests/android/tablet/WorkspaceParityTest.java#L1938) |
| M24.7 位置、文件夹、文件、上一页、下一页 | [FileTransferActivity.java 1608–1675](../../patches/android.patch#L14039-L14106) | [WorkspaceParityTest 2004](../../tests/android/tablet/WorkspaceParityTest.java#L2004) |
| M24.8 兼容文件设备页 | [HandyWorkspace.java 914–1035](../../patches/android.patch#L15537-L15658) | [TabletUiTest 1332](../../tests/android/tablet/TabletUiTest.java#L1332) |

### M25 上传、下载与结果

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M25.1 上传文件、核对上传 | [FileTransferActivity.java 798–858](../../patches/android.patch#L13229-L13289) | [WorkspaceParityTest 1697](../../tests/android/tablet/WorkspaceParityTest.java#L1697) |
| M25.2 下载、核对下载、选保存位置 | [FileTransferActivity.java 682–759](../../patches/android.patch#L13113-L13190) | [WorkspaceParityTest 2037](../../tests/android/tablet/WorkspaceParityTest.java#L2037) |
| M25.3 正在上传、正在下载、取消 | [FileTransferActivity.java 1160–1235](../../patches/android.patch#L13591-L13666) | [WorkspaceParityTest 1786](../../tests/android/tablet/WorkspaceParityTest.java#L1786) |
| M25.4 待核对、收起提示、刷新核对 | [FileTransferActivity.java 1493–1585](../../patches/android.patch#L13924-L14016) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |
| M25.5 传输结果、关闭 | [FileTransferActivity.java 970–1002](../../patches/android.patch#L13401-L13433) | [WorkspaceParityTest 1658](../../tests/android/tablet/WorkspaceParityTest.java#L1658) |

### M26 非桌面模式与兼容入口

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M26.1 显示与控制、仅显示 | [OfficeActivity.java 2766–2796](../../patches/android.patch#L25224-L25254) | [TabletUiTest 1234](../../tests/android/tablet/TabletUiTest.java#L1234) |
| M26.2 仅控制、纯文字输入 | [ControlPanel.java 1171–1214](../../patches/android.patch#L6742-L6785) | [AppleControlsTest 202](../../tests/android/tablet/AppleControlsTest.java#L202) |
| M26.3 兼容工具、全屏、工具栏 | [OfficeToolbar.java 256–338](../../patches/android.patch#L30721-L30803) | [SessionChromeParityTest 569](../../tests/android/tablet/SessionChromeParityTest.java#L569) |
| M26.4 兼容快捷键 | [ControlPanel.java 818–878](../../patches/android.patch#L6389-L6449) | [AppleControlsTest 177](../../tests/android/tablet/AppleControlsTest.java#L177) |
| M26.5 触控手势说明 | [TrackpadInput.java 234–318](../../patches/android.patch#L41855-L41939) | [DragBadgeUiTest 264](../../tests/android/tablet/DragBadgeUiTest.java#L264) |
| M26.6 放大画面、调整缩放 | [OfficeActivity.java 1105–1128](../../patches/android.patch#L23563-L23586) | [SessionChromeParityTest 992](../../tests/android/tablet/SessionChromeParityTest.java#L992) |
| M26.7 本机查看 · 单指平移，双指缩放 | [LocalZoomDialog.java 41–79](../../patches/android.patch#L20293-L20331) | [SessionChromeParityTest 197](../../tests/android/tablet/SessionChromeParityTest.java#L197) |
| M26.8 定位光标 | [OfficeCursorOverlay.java 27–45](../../patches/android.patch#L28096-L28114) | [TabletUiTest 1234](../../tests/android/tablet/TabletUiTest.java#L1234) |
| M26.9 缩小、百分比、放大 | [LocalZoomDialog.java 81–100](../../patches/android.patch#L20333-L20352) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.10 还原 | [LocalZoomDialog.java 92–109](../../patches/android.patch#L20344-L20361) | [SessionChromeParityTest 166](../../tests/android/tablet/SessionChromeParityTest.java#L166) |
| M26.11 完成 | [LocalZoomDialog.java 97–166](../../patches/android.patch#L20349-L20418) | [SessionChromeParityTest 115](../../tests/android/tablet/SessionChromeParityTest.java#L115) |
| M26.12 本机平移与捏合 | [LocalZoomDialog.java 202–255](../../patches/android.patch#L20454-L20507) | [SessionChromeParityTest 300](../../tests/android/tablet/SessionChromeParityTest.java#L300) |
| M26.13 进入兼容工具 | [OfficeToolbar.java 235–267](../../patches/android.patch#L30700-L30732) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.14 窄屏兼容栏 | [OfficeCompactTools.java 140–228](../../patches/android.patch#L26006-L26094) | [SessionChromeParityTest 726](../../tests/android/tablet/SessionChromeParityTest.java#L726) |
| M26.15 画面与输入 | [OfficeCompactTools.java 288–348](../../patches/android.patch#L26154-L26214) | [SessionChromeParityTest 861](../../tests/android/tablet/SessionChromeParityTest.java#L861) |
| M26.16 鼠标、触控和光标 | [OfficeCursorOverlay.java 98–118](../../patches/android.patch#L28167-L28187) | [TabletUiTest 1234](../../tests/android/tablet/TabletUiTest.java#L1234) |
| M26.17 旧触控板与体感 | [OfficeCompactTools.java 127–138](../../patches/android.patch#L25993-L26004) | [SessionChromeParityTest 900](../../tests/android/tablet/SessionChromeParityTest.java#L900) |
| M26.18 连接统计 | [OfficeCompactTools.java 180–228](../../patches/android.patch#L26046-L26094) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.19 统计明细 | [OfficeCompactTools.java 372–409](../../patches/android.patch#L26238-L26275) | [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.20 旧平板竖屏操作区 | [OfficeToolbar.java 338–380](../../patches/android.patch#L30803-L30845) | [SessionChromeParityTest 722](../../tests/android/tablet/SessionChromeParityTest.java#L722) |

### M27 设备页会话标签

| 控件 | 代码位置 | 同页回归入口 |
| --- | --- | --- |
| M27.1 会话标签栏 | [HandyWorkspace.java 805–875](../../patches/android.patch#L15428-L15498) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.2 设备 | [HandyWorkspace.java 811–828](../../patches/android.patch#L15434-L15451) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.3 标签顺序与滚动 | [HandyWorkspace.java 829–849](../../patches/android.patch#L15452-L15472) | [WorkspaceParityTest 907](../../tests/android/tablet/WorkspaceParityTest.java#L907) |
| M27.4 会话名称 | [OfficeSessionMenu.java 62–80](../../patches/android.patch#L29788-L29806) | [WorkspaceParityTest 1137](../../tests/android/tablet/WorkspaceParityTest.java#L1137) |
| M27.5 关闭单台 | [HandyWorkspace.java 853–866](../../patches/android.patch#L15476-L15489) | [WorkspaceParityTest 1252](../../tests/android/tablet/WorkspaceParityTest.java#L1252) |
| M27.6 添加电脑 | [HandyWorkspace.java 868–875](../../patches/android.patch#L15491-L15498) | [WorkspaceParityTest 944](../../tests/android/tablet/WorkspaceParityTest.java#L944) |
| M27.7 切回桌面、仅显示 | [HandyWorkspace.java 2038–2057](../../patches/android.patch#L16661-L16680) | [WorkspaceParityTest 1320](../../tests/android/tablet/WorkspaceParityTest.java#L1320) |
| M27.8 后台、恢复 | [OfficeSessions.java 128–159](../../patches/android.patch#L30134-L30165) | [WorkspaceParityTest 1015](../../tests/android/tablet/WorkspaceParityTest.java#L1015) |
| M27.9 恢复失败、返回 | [HandyWorkspace.java 81–152](../../patches/android.patch#L14704-L14775) | [WorkspaceParityTest 1075](../../tests/android/tablet/WorkspaceParityTest.java#L1075) |
