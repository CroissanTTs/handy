# 移动端控件对照与验收 · Android RC 20

基准为 Apple 构建 82 的 [1d463ff](https://github.com/CroissanTTs/handy/tree/1d463ff59f9bf583ebef8a9a925ea8ecfe05e326)，包含 [V2 图稿](https://github.com/CroissanTTs/handy/blob/1d463ff59f9bf583ebef8a9a925ea8ecfe05e326/docs/collaboration/handy-design-v2.md)、[移动端对照说明](https://github.com/CroissanTTs/handy/blob/1d463ff59f9bf583ebef8a9a925ea8ecfe05e326/docs/collaboration/handy-mobile-parity.md)、[会话尺寸与符号表](https://github.com/CroissanTTs/handy/blob/1d463ff59f9bf583ebef8a9a925ea8ecfe05e326/docs/collaboration/handy-77/session-ui.json) 和同版本的 [Swift 视图](https://github.com/CroissanTTs/handy/tree/1d463ff59f9bf583ebef8a9a925ea8ecfe05e326/AppleApp/Handy)。出现差异时优先采用 Apple 当前移动端页面。Apple 已在 W-058 给出[移动端控件表](https://github.com/CroissanTTs/handy/blob/1d463ff59f9bf583ebef8a9a925ea8ecfe05e326/docs/collaboration/handy-design-v2-controls.md)。Apple 第 164 版未改动该表。

[Android 对照清单](android-v2-controls.json)保留 M01 到 M26 的原顺序和行号。150 条中，105 条在规定的可用条件下与控件设计和操作一致。另 45 条逐项记载平台处理、额外入口或能力缺口。清单中的条目来自源码、设计稿和自动化场景，不能推断为 150 项均经实机测试。

### 会影响使用的差别

- M06、M07、M09 涉及授权流程。Android 临时访问目前仅支持现有的桌面流程，不能在同一邀请中另选仅文件或仅查看，也不能跳过本次核对。诊断需要已保存的配对。没有 Mac 的代理偏好开关，Android 沿用直连。普通桌面设备仍使用原有配对与文件能力。
- M13 的流量计入桌面与输入通道，不含独立文件和剪贴板通道、TLS 和 IP 开销。Android 无单独的色彩转换时长。M14 保留画面设置中的本机旋转。
- M16、M17、M18 的方向键图形和空格键标识按目标系统区分。系统键盘由 Android 输入法提供。Android 11 起等待 150 毫秒核实键盘消失，键盘重新出现或旋转会取消核验。TalkBack 和实机输入法候选栏仍需现场验证。
- M22 的 Mac 文字同步在 Android 8 起提供，平板默认开、手机默认关。按授权限制到已配对的当前前台 Mac 桌面。180 毫秒内合并新的文字变更，切换设备、进入编辑面板和失去焦点取消等待。系统标记的敏感内容及进入会话前的内容不补发。下方的独立编辑器只在点击时读取。
- M23 保留 Android 系统听写及可配置的语音服务。本机 Whisper 的简繁选项需要 Android 10 和可用模型。M24、M25 使用系统文件选择器，单文件下载仍有核对页。

## 对照范围

| 操作 | Apple 参考 | Android 入口与可观察结果 |
| --- | --- | --- |
| 列表与详情 | TabletHome、ComputerHome、DeviceArtwork | 我的电脑顶部显示搜索、筛选、刷新或停止。窄窗前进详情，宽窗左右分栏。点设备不会直接发起连接。使用已识别机型和本机固定状态。 |
| 添加、信任与改名 | DeviceSetup、NearbyComputers、DeviceNameEditor | 输入地址、扫码、邀请链接、发现和核对身份分开。原有完整指纹链接仍需确认，发现记录没有授权。全局名称和私有代号分开。旧行不能在换证或移除后操作。 |
| 设置 | DevicePictureSettings、ComputerHome、KeyboardSettings | 画质、重连、触控与滚动、外接键盘、配列与配色、快捷键与多步操作分开。自动重连仅对原有可恢复会话生效。 |
| 会话状态与切机 | MobileControls、SessionNavigation、TabletSession | 左上 104 × 48 dp 胶囊。信号和切机分别可点，拖动时取消点按。概览显示下行、画面帧率和连接摘要。展开后查看用量与诊断。完整图像计数与光标更新分离，帧率不能替代物理屏幕刷新测量。 |
| 浮动工具 | MobileControls、TabletSession | 右上断开与右侧 70 dp 栏独立。画面、鼠标、输入、外接键和折叠按能力出现。短横屏滚动工具，保留折叠键和可见安全区。只读时本机仍可旋转与查看信息。 |
| 鼠标与触控 | TabletSession.mouseOptions、PointerSurface | 鼠标只有悬停开关，触控只有指下显示开关。光标大小三个按钮采用不同尺寸的实心箭头。Android 的鼠标模式指针显隐和滚动粒度在设置内。失去控制时销毁旧操作面板。 |
| 实时输入与停靠 | DirectTyping、DesktopKeyboard、HandyApp | 左侧仅放当前目标的自选项。右侧四个固定工具依次为快捷键设置、电脑键盘、语音、收起键盘。44 dp 触点，系统键盘和电脑键盘均用键盘下折矢量图，停靠时改用上角标。功能栏可独立折叠。 |
| 电脑键盘 | ComputerKeyboardLayout、KeyboardPreferences、KeyboardSettings | Windows 72、86、104 键及 Mac 地区配列切页，本机试按、主题预设、键帽与配色。粘贴和剪贴板分开。待发修饰键显示取消和单独发送。保留原始键名和输出码。 |
| 自定义操作 | ShortcutButtons、PhysicalKeyEditor、RemoteShortcuts | 常用、字母、数字、小键盘、功能分组。左右修饰键可选。单组与多步分开。完成回草稿，保存才生效。保留空收藏、撤销和旧数据冲突提示。 |
| 语音与文字 | HandyApp、RemoteActions、ClipboardPanel | 保留语音入口、实时输入、批量编辑与剪贴板草稿。单次取回文字先确认替换已有草稿。发送、复制、粘贴是不同操作。Android 录音界面和已有供应商配置仍由本平台实现。 |
| 文件列表与确认 | DeviceFileDirectory、FileBrowser、FileReview | 从详情打开当前设备，或设置中选择设备。已配对和可用性分开。轻点文件先核对，多选支持跨页和跨目录。移除清单一项只影响对应路径。上传显示目标目录及所选文件信息，撤权后不再显示旧目录。 |
| 图形与读屏 | Handy 77、V2 与当前 Swift 图标语义 | MobileIcons 共登记 91 项，其中 82 项是本次新增的本地矢量资源，其余复用已有资源。装饰不重复读出，动作保留中文标签与选中状态。键盘上的实际标点、方向键含义、用户命名和数值单位仍属于内容。 |

## 文字剪贴板互通

Windows RC 26 在已获剪贴板权限并符合原有桌面条件时随 `clipboard-v1` 声明 `clipboard-text-read-v1`。Android 的剪贴板编辑器在原独立认证通道仅发送一次 `{"type":"get_text"}`，成功返回 `{"type":"text","text":"…"}`。授权绑定到原活动桌面，在取得剪贴板锁后再次核对。若存在文件列表格式，拒绝整次读取，不列名、不读文件流，也不降级为 `get`。旧 Windows 保留支持的写入操作，文字读取置灰。Apple 82 使用自身仅返回文字的 `get`。

可选 `clipboard-runs-v1` 才显示粗体、斜体、下划线。限制为 16 KiB UTF-8 文字及 32 KiB 编码帧。未收到确认不能记作成功。这个编辑器不会自动改写本机剪贴板或补发按键，不改变快捷粘贴、文件传输与原有授权范围。

## 复测

从还原补丁的 Android 工程运行，可用离线 SDK 和项目已有测试依赖。

```powershell
gradle --offline --init-script ../tests/android/tablet/ui-tests.gradle -PhandyTabletRender :app:testNonRootDebugUnitTest
```

- 根目录运行 `python -m pytest tests/test_android_v2_controls.py` 检查 26 组行号、91 项图标与 16 套键盘配色。使用 `AppleControlsTest` 检查纯文字、兼容按键、会话操作和剪贴板保护。
- 使用 `MobileIconsUiTest` 检查所有已登记图标是否非空、是否裁切，以及收起键的读屏标签、居中与禁用状态。
- `WorkspaceParityTest`、`WorkspaceProbeSmokeTest` 经过设备路径、短横屏、大字、文件选择和旧按钮。后者复用真机测试夹具的离线导航断言。
- `SessionChromeParityTest`、`TabletUiTest` 覆盖安全区、状态切换、边界、诊断、动画与撤权。对照鼠标和触控两个面板。
- `KeyboardParityTest`、`DesktopKeyboardTest`、`DesktopClipboardEditorTest` 覆盖空收藏、两种主题、停靠、翻页和操作隔离。导出为合成 PNG，键盘以外的空白不代表实际远端桌面。
- 回到仓库根目录运行 `python -m pytest tests/test_android_paste_confirmed.py tests/test_pc_clipboard_styled.py -q`。使用一次性测试身份、回环 TLS 与模拟剪贴板。Android 真机系统输入法、TalkBack、文件提供方、原生授权弹框和与真实 iPad 的同场对照仍需分别验收。
- 保留 Android 特有的旋转入口、体感鼠标、语音配置、已有兼容工具栏和系统组件。对照图示例设备、字体与可用权限各异，按状态分别复测。

## 给 Mac 端的复验入口

[联调补丁](../../patches/apple-82-interop.patch)适用于 Apple [b06b5ac](https://github.com/CroissanTTs/handy/tree/b06b5ac349f19b3765bc4cb55d545eb85b09586c) 的临时副本。补丁仅为原有合成联调增加受检版本选项。Windows RC 26 与 Android RC 20 固定在 `474fceb5552dab220a55b21da5732c1fe049df09`，Android 对照 RC 19 固定在 `aeda512dfa435b15f7faf6407eec43f4a67beeab`。两版参与检查的 20 个 Android 通信类内容一致。使用包含以上版本的 Git 克隆与原来核验过的 bcprov-jdk18on-1.85.2.jar。

```sh
.venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-26 --sessions-only handoff
.venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-26 --sessions-only motion --release-motion
.venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-26 --sessions-only video --release-motion
python3 -IB scripts/check-android-mac-lock.py --provider "$PROVIDER" --rc20 --covers
```

Windows 侧已核验补丁应用和回滚、版本选择、Android 通信类与联调器编译。上述四项需要在 Mac 侧执行。请按 Apple 第 164 版的口径使用同一标记和同一交付帧，记录可用的分段计时、反馈 P95、标记总数与通过数量。使用合成图，勿把取帧率当成实屏刷新率。

Apple 82 的 `PCClipboard.fetchText()` 会发送 `get`，遇到文件列表后才拒绝。请在访问 Windows 的文本编辑器中按能力选择 `get_text`。旧 Windows 缺少该能力时禁用文字读取，保留可用的写入功能。Mac 仅返回文字的 `get` 沿用原语义。只读、临时共享、授权失效、切换会话和剪贴板中含文件都应单独回归。
