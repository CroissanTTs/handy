# 移动端控件对照与验收 · Android RC 18

基准为 Apple 构建 82 的 [e46ee55](https://github.com/CroissanTTs/handy/tree/e46ee5500b9017946bb3370310d86faab3e86dcb)，包含 [V2 图稿](https://github.com/CroissanTTs/handy/blob/e46ee5500b9017946bb3370310d86faab3e86dcb/docs/collaboration/handy-design-v2.md)、[移动端对照说明](https://github.com/CroissanTTs/handy/blob/e46ee5500b9017946bb3370310d86faab3e86dcb/docs/collaboration/handy-mobile-parity.md)、[会话尺寸与符号表](https://github.com/CroissanTTs/handy/blob/e46ee5500b9017946bb3370310d86faab3e86dcb/docs/collaboration/handy-77/session-ui.json) 和同版本的 [Swift 视图](https://github.com/CroissanTTs/handy/tree/e46ee5500b9017946bb3370310d86faab3e86dcb/AppleApp/Handy)。出现差异时优先采用 Apple 当前移动端页面。W-058 仍请 Apple 提供缺失状态的逐页表、截屏和可用条件。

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
| 电脑键盘 | ComputerKeyboardLayout、KeyboardPreferences、KeyboardSettings | Windows 72、86、104 键及 Mac 地区配列切页，本机试按、主题预设、键帽与自定义色。粘贴和剪贴板分开。待发修饰键显示取消和单独发送。保留原始键名和输出码。 |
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

- 使用 `MobileIconsUiTest` 检查所有已登记图标是否非空、是否裁切，以及收起键的读屏标签、居中与禁用状态。
- `WorkspaceParityTest`、`WorkspaceProbeSmokeTest` 经过设备路径、短横屏、大字、文件选择和旧按钮。后者复用真机测试夹具的离线导航断言。
- `SessionChromeParityTest`、`TabletUiTest` 覆盖安全区、状态切换、边界、诊断、动画与撤权。对照鼠标和触控两个面板。
- `KeyboardParityTest`、`DesktopKeyboardTest`、`DesktopClipboardEditorTest` 覆盖空收藏、两种主题、停靠、翻页和操作隔离。导出为合成 PNG，键盘以外的空白不代表实际远端桌面。
- 回到仓库根目录运行 `python -m pytest tests/test_android_paste_confirmed.py tests/test_pc_clipboard_styled.py -q`。使用一次性测试身份、回环 TLS 与模拟剪贴板。Android 真机系统输入法、TalkBack、文件提供方、原生授权弹框和与真实 iPad 的同场对照仍需分别验收。
- 保留 Android 特有的旋转入口、体感鼠标、语音配置、已有兼容工具栏和系统组件。Apple 尚未给出完整设计状态的部分不作为逐像素一致验收。
