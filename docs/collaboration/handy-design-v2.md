# Handy 交互设计 V2

[**移动端逐控件表与原稿索引**](handy-design-v2-controls.md) · Apple 80–105 修订、入口、图形语义、热区、横竖屏与深浅主题。Android 共用本表，旧图中的状态和操作以新版控件表为准。

[**80 交互稿**](handy-design-v2.html#v80) · [接管](handy-design-v2.html#v80-busy) · [中断](handy-design-v2.html#v80-end) · [桌面动效](handy-design-v2.html#v80-live) · [配色演示](handy-design-v2.html#v80-keys) · [协议与实施顺序](apple-windows-controls.md)

## 105 远程麦克风（M13、M16、M23）

[移动端控件 M23.5–7](handy-design-v2-controls.md#m23) · [各端进度与验证](handy-105.md) · [传输约定 A-085](../protocol/mic-opus-v1.md)

第一期让用户在控制端说话，在被控电脑的会议、录音或听写应用里使用。iPhone、iPad 和 Android 从连接状态或键盘功能栏的语音页进入。Mac 和 Windows 控制端在桌面工具栏提供同一操作。没有协商到远程输入能力时隐藏入口。本机听写仍有独立入口。

每次连接默认静音，明确点「开启麦克风」后才申请权限。启动时显示当前电脑名、橙色麦克风和「取消」，开始发送后改为「静音」。切机、离开前台或连接受保护时停止，返回后不自动恢复。状态显示使用设备名，不展示地址。

被控电脑在共享设置中单列「Handy 麦克风」。随 Handy 提供输入组件，首次注册前解释系统批准流程，机主在本机开启。接收中可随时关闭，停用后保留已注册的设备。会议软件内选择「Handy 麦克风」，不改变默认输入设备，不通过扬声器播放。各端按各自的实装与验收结果展示可用性。

## 快捷键命名与拖动排序（M19、M16）

四端共用以下交互。未指定名称或清除名称后，用目标键盘的键名按实际顺序以 `+` 连接，如 `Ctrl+Shift+S`、`⌘+V`。单键显示键名，右侧修饰键保留右侧标识。用户自己填写的名称优先。自动名称随按键变化，不能回填成固定的「组合键」。列表、功能栏和菜单按同一规则显示。全名和按键说明相同只显示一次。

移动端轻点一行编辑，左滑删除。按住行内图标、名称、映射或留白约 0.35 秒后整行浮起，上下拖动排序。常规滑动仍滚动列表。无障碍操作提供上移和下移，只在有可移动位置时展示。至少两项才允许移动。桌面端保留自己的排序入口。已有批量保存的界面只改草稿，点右上角「保存」后列表、会话和下次启动沿用新顺序，取消不写入。另一平台的条目和顺序不变，排序不触发远程按键。

**102 列表原稿**　[平板竖向](handy-design-v2.html#edits) · [平板横向](handy-design-v2.html#editswide) · [手机竖屏](handy-design-v2.html#editsphone) · [手机横屏](handy-design-v2.html#editsside)。长按整行，省去独立把手。短横屏把平台切换移入顶栏，提示与「预设」「添加快捷键」并排。编辑区尺寸、热区与禁用规则见 [M19](handy-design-v2-controls.md#m19)。同一份原稿用于 Windows 与 Android 的交互核对，实作状态按各端回执记录。

Windows RC 41 与 Android RC 40 已实现自动命名与排序。Android RC 42 进一步对照上述四个窗口尺寸，包括短横屏布局和旋转后保留草稿。Windows 控制 Mac 时，按已生效的键位映射生成名称。显式指定的 Control 仍是 Control。右侧标识不可省略。符号和文字按键盘显示，不能从显示文本反向生成控制事件。见[首次跨端复核](handy-101-parity.md)。

### 102 移动端初始列表与预设

[Mac 初始列表](handy-design-v2.html#starter) · [Mac 预设](handy-design-v2.html#presetsmac) · [Windows 预设](handy-design-v2.html#presetspc) · [图标与编排](handy-design-v2.html#chord)。Android 共用这套页面和顺序。

| 顺序 | Mac | Windows |
| --- | --- | --- |
| 1 | Spotlight，⌘+空格 | 系统搜索，Win+S |
| 2 | Ctrl+U | Ctrl+U |
| 3 | 复制，⌘+C | 复制，Ctrl+C |
| 4 | 粘贴，⌘+V | 粘贴，Ctrl+V |
| 5 | Tab | Tab |
| 6 | Enter | Enter |

首次没有存储记录时显示每组的六项。已有自定义列表、另一平台为空或保存过空列表时沿用原设置。「预设」可单选或一次补齐，同名或相同键位顺序已有的条目不再追加。一组上限 48 项，空间不够时禁用「全部添加」。现有条目原位置不动。最后从列表统一保存。

名称上方的图标选择支持「自动」「文字」和指定图形。Tab、Enter、四向箭头用空心轮廓。自动模式保留组合中的修饰键和加号，例如 Ctrl 加左箭头。旁白读完整名称。编辑图形不更改键位、左右修饰键、复制归属或粘贴路由。

## 102 移动端工具图标（M12、M16、M19）

[共用 SVG 符号与配色预览](handy-design-v2-icons.svg) · [侧栏](handy-design-v2.html#rail) · [输入栏](handy-design-v2.html#padbar) · [紧凑横屏](handy-design-v2.html#sidebar)。iPhone、iPad、Android 使用同一套轮廓。原稿由 Apple 端矢量路径导出，每个 `symbol` 都有独立的 24 × 24 坐标系。图形只表达本地入口。V 是键帽内的镂空，不用字符或表情代替。

| 位置 | SVG 标识与用途 |
| --- | --- |
| 展开栏 | `picture` 画面、`mouse` 鼠标、`input` 输入、`pointRight` 收起。收起后点 `pointLeft` 重新展开 |
| 下方固定四项 | `shortcuts` 编辑快捷键、`virtualKeyboard` 电脑键盘 V、`voice` 语音、`hideKeyboard` 收起键盘或 `showKeyboard` 弹出系统键盘 |
| 功能栏左侧 | `pointLeft` 收起、`pointRight` 展开。维持原有 44 点高度 |
| 快捷键 | `search`、`control`、`copy`、`paste`、`tab`、`enter`、`left`、`right`、`up`、`down` |

线条圆头圆角。浅色功能栏主线 #222321、强调 #A94320，深色主线 #F1F0ED、强调 #FFB45F。已选电脑键盘用强调底和反色前景。悬浮工具栏常态白色，选中琥珀色。移植时把 currentColor 映射到前景，--accent 映射到强调色或同一前景。保留 V 的奇偶填充规则。底栏图形 24，侧栏 23。热区、焦点顺序和无障碍名称见[移动端逐控件表](handy-design-v2-controls.md)。Swift 路径改动后按 [ExportControlIcons.swift](../../scripts/ExportControlIcons.swift) 顶部命令导出并核对。

## 102 通知中心与切机（M11、M27）

拉下通知中心或控制中心后，系统仍将应用留在前台时，立即释放远程按键、指针和旧输入回调，保留当前画面、缩放及可复用的键盘位置。不会因为覆盖超过两秒就主动暂停或重连。Apple 端合并画面更新，覆盖期间本地交付上限为每秒 8 次，恢复时立即交付最新完整帧并回到用户选择的节奏。这个上限只管本地交付。进入后台、切到另一台电脑、撤权和真实断网仍分别走原有暂停、保护与恢复路径。

[两台电脑](handy-design-v2.html#pickerpair) · [六台电脑](handy-design-v2.html#picker) · [紧凑高度](handy-design-v2.html#pickersmall)。列表按完整行分配高度，能放下时不滚动。空间不足且当前项不在可见范围时，把选中项移动到最后一个完整可见位置。切换到末台再打开，不能自动把该行居中或露出半行。

## 101 与 102 的恢复预览（M11、M27）

Apple 101、Windows RC 41、Android RC 40 控制 Mac 时，切机、暂停、断线恢复只保留会话需要的状态，等待新画面，不用上一次桌面截图作恢复预览。同尺寸恢复保留本地视口。普通 Windows 桌面仍可按原条件保留最后一帧。系统登录和来源不明时禁止保留。应用内预览与系统切换器分项验收，具体范围见 [W-080](apple-source-privacy-101.md)。Apple 100 的历史行为见下表。

Apple 102 保持这一恢复规则。[Windows RC 42](https://github.com/CroissanTTs/handy/commit/8d14bcf36b6fe93d834b272762c8f3bfc70a51b1) 另行调整 Alt+Tab 中当前已连接窗口的预览。普通会话有当前画面后默认显示，可按设备关闭。暂停、等待换源、临时共享和登录等状态仅显示图标。Mac 端还没有单独的画面保护标记，预览开启时锁屏画面也可能出现在 Windows 系统切换器中。实机需分别检查两种预览。

## 100 的恢复与无人值守对照

Apple 100、Windows RC 40 和 Android RC 39 共用本稿。移动端沿用[逐控件表](handy-design-v2-controls.md)，下列补充说明跨页面行为。登录与重启是有条件的操作，不计入已核对的 175 项普通控件。

| 位置 | 共同目标 | 版本边界 |
| --- | --- | --- |
| 共享本机 | 分别说明登录后启动、自动接收、已配对设备范围、锁屏访问和重新启动后首次登录。显示实际生效状态，系统权限待处理时告诉机主要处理哪一项。 | Mac 100 的锁屏默认仅唤醒。Windows 首次登录由机主另行启用。两项不能互相代替。 |
| 设备状态、使用中和中断（M02、M09、M10） | 已配对表示身份有效。可达性、桌面占用、访问受限分开显示。仅在主机明确允许接管时显示「断开并连接」。受保护时不展示其他人的设备名，不提示再次配对。 | 旧端无状态查询时保留未知。锁屏、登录接收和网络超时不能相互推断。 |
| 切机和切前台（M11、M27） | 离开时清除按下状态、待提交操作和失效回调。普通已配对桌面可保留一张恢复图。切回先看到本次有效画面，输入就绪后才允许操作。 | Apple 100、101 曾按失焦时长暂停。102 按应用是否真的进入后台区分，见上文。Android 同样区分暂时失焦、后台与切机。 |
| 电脑键盘和剪贴板（M16、M17、M22） | 开合电脑键盘按回车键实际可见和可点验收。切机或撤权后旧操作无效。普通桌面沿用 95 的最近复制规则。 | 系统登录只允许受限键鼠，不带入草稿、文本包、语音、批量操作、剪贴板或文件。只看不出现操作入口。 |
| 登录和重启（M13、M26、桌面「电脑」菜单） | 重启入口仅在当前主机明确提供、长期配对、前台显示与控制且输入已就绪时出现。确认中列出目标、未保存风险和取消方式。切机、失焦和撤权使确认失效，断线不重发。 | Windows 与 Android 已有入口。Apple 100 正式代码无此入口。Mac 锁屏不显示「重启 Windows」。 |

已识别的系统登录画面不用于任务切换缩略图或断线恢复。Mac 运行中切到锁屏与 Windows 首次登录的信号不同，现有端能否识别要逐方向验证。缺少可信信号时不能根据画面颜色、尺寸或文字猜测。上述目标与当前实现的差异见[双向核对](handy-100-parity.md)。

## 95 的移动端复制顺序

沿用 [M22.2](handy-design-v2-controls.md#m22) 的入口和图稿。普通粘贴跟随当前桌面内最近一次可识别的复制，不增加开关或选择框。

- 连接 Windows 时先记下移动端剪贴板的变更编号。此时按 Ctrl+V 就用 Windows 已有的内容。若要发送连接前复制的本机文字，点「粘贴本机」或系统粘贴按钮。
- 在 Windows 按 Ctrl+C、Ctrl+X，或在 Mac 按 ⌘C、⌘X 后，直接在该电脑粘贴。连续粘贴也不回读手机或平板。自定义映射按实际发给目标的按键判断，保留其他修饰键的原有语义。
- 此后在移动端重新复制时，下一次粘贴使用新文字。即使文字相同也算新复制。保留空格、制表符和换行。写入被拒绝或未确认时停止，避免粘贴其他内容。切机、撤权或更新的复制会取消旧回调。
- 目标电脑的右键菜单不会在移动端生成按键。若两端都在上次同步后改过剪贴板，旧协议无法辨别未上报的菜单复制和移动端新复制的先后。此时可用「远端粘贴」明确选用电脑内容。

## 93 的复制与粘贴

- 已配对且获准读写剪贴板的前台电脑桌面，双方支持时默认同步新复制的纯文字。Mac 控制端在设置中可关闭「控制电脑时同步新复制的文字」。普通粘贴沿用目标系统组合键，不新增常驻图标或等待条。自动同步不产生按键。后台、切换设备、撤权和锁定时停止交换。
- 手机和平板沿用[剪贴板控件 M22](handy-design-v2-controls.md#m22)。同一次复制在同一桌面已确认后，再次按粘贴时只发键，保留被控电脑随后用菜单复制的内容。用户重新复制相同文字算新的一次。输入法直接提供的文字按原文处理。
- 正在写入时，等待这一次的确认。确认前若用户又复制、切换电脑或离开桌面，取消旧快捷键。未确认或被拒绝时不补发。能力差异与旧版本兼容范围见[双向剪贴板约定](apple-windows-controls.md#a-067-双向剪贴板与旧内容覆盖)。

### 桌面剪贴板控件

Mac 93 和 Windows RC 33 共用以下交互约定。沿用现有设置页或剪贴板菜单，不增加弹窗或悬浮按钮。桌面端控制设置、主机授权和[移动端 M22](handy-design-v2-controls.md#m22)各自生效。控制端关闭同步不撤销配对，也不修改主机授权。

| 控件或状态 | 位置与范围 | 行为和反馈 |
| --- | --- | --- |
| 控制电脑时同步新复制的文字 | Mac「设置 → 设备与连接」。这台控制端的全局偏好，默认开，重开保留。 | 只作用于当前激活的获准桌面。关闭后不再自动交换文字，复制和粘贴键只在被控电脑上操作。再次开启以当下版本为起点，不发送刚才的内容。 |
| 自动双向同步纯文字 | Windows RC 33「剪贴板」菜单。勾选只针对当前桌面，同一桌面重连保留。 | 关闭时用现有状态栏说明「自动同步已关闭 · 快捷键仅操作远端剪贴板」。不弹确认。全局偏好和本次会话开关须标清范围，不能把关闭某次会话解释成给其他电脑撤权。 |
| 同步暂不可用 | 沿用输入提示或状态栏，不盖住桌面。 | 可能已写入但未确认时取消粘贴，提示「未确认剪贴板内容，已停止粘贴」。单独通道中断不退出桌面，不弹出配对页，不自动按键。成功时不显示持续进度。 |
| 从其他应用返回 | 同一已授权桌面。 | 回到画布不上传离开期间的复制。用户主动粘贴后才允许带入新复制的文字。不能把回到桌面的第一次按键丢掉或重复执行。手动交换保留现有入口。 |

原稿索引沿用 [Mac 设置](https://github.com/CroissanTTs/handy/blob/aed89c9/AppleApp/Handy/ComputerHome.swift#L248-L256)、[Mac 输入反馈](https://github.com/CroissanTTs/handy/blob/aed89c9/AppleApp/Handy/MacKeyboard.swift#L489-L508) 和 [Windows 会话菜单](https://github.com/CroissanTTs/handy/blob/900816f/windows/pc_viewer.py#L346-L353)。移动端保留 M22 的独立边界。Android 无需复制桌面菜单。

## 92 的已知设备和输入

- 「全部设备」右侧的刷新只核对已配对电脑，不随搜索文字或分组缩小范围。已连接的电脑直接显示会话状态。刷新时按钮原位显示进度、合并重复点按，保留上次结果直到本次检查返回。移除无来源的「附近发现」筛选。发现新设备统一从「添加电脑 → 查找附近电脑」进入。
- 成功核对已绑定电脑的身份和问候消息后，若该接收端没有提供状态通道，显示「不支持查询」，详情保留连接入口并提示更新接收端。旧版 Windows 可升级到 0.15 RC 24 或更高版本，使用常规接收。无法确认原因时仍显示「状态未知」。[本机对照记录与短文字协议](apple-windows-controls.md#a-065-已知设备刷新与短文字粘贴)
- 两指起步允许一指先动和小幅指距变化。先判定两指的共同方向，确认滚动后保留第一段位移和原始定位。明确捏合时仅本地缩放。滚动和缩放选定后保持至手指抬起或取消。鼠标和直接触控一致。
- 符号型主回车使用单色折返箭头，颜色随键帽变化。英文配列和自定义文字保持原样。Android 使用等价矢量图形。
- 控制 Mac 时，普通 ⌘V 与未重映射的 Ctrl+V 从控制端粘贴。Mac 目标使用 ⌘V 完成最终插入。保留显式编排的 Control 组合与带其他修饰键的操作。长文、拒绝、过期会话与在途自动同步的处理见[协议](apple-windows-controls.md#小段文字写入提案)。Windows 和 Android 旧版本无需开启新能力。

## 91 的 Mac 画面统计

在「共享本机」现有的「本次画面发送统计」展开区内，有 H.264 帧时才显示以下两行。保持标题左对齐、数字右对齐，沿用上方统计的字号和对比度。收起时不增加占用。两行分母均为本次连接的 H.264 总帧数。任一帧最多计入一行。

| 标题 | 含义 |
| --- | --- |
| 直接使用采集帧 | 采集帧满足格式和颜色要求，可以直接交给硬件。 |
| 直接写入编码缓冲 | 将画面一次写到硬件提供的独立缓冲区。保留原宽高，包括奇数宽的桌面。 |

分子为零是有效状态，用普通文字。没有 H.264 时整组隐藏。移动端信号浮层和连接状态保持不变。Windows 如无对应实现，省略这两行。无需新增网络字段。[两条路径的实机核对](../apple-first-release.md#mac-91-与移动-90-实机检查)。

## 89 键盘设置入口

[Windows 正式原图](handy-design-v2.html#pcprefs) · [Mac 正式原图](handy-design-v2.html#bookprefs) · [M18 的层级、点击规则与尺寸](handy-design-v2-controls.md#m18)

从设置的「输入与操作 → 虚拟键盘」或电脑键盘的「配列与配色」直达同一页。页面顶部先选平台，再用左 Shift、A、C、V、主回车五键试按。下方直接选择配列或地区，再依次设置按键特效和配色。可用高度达到 480 点时，平台与试按区固定，手机短横屏或平板小窗低于 480 点时整页滚动。Android 按相同的可用高度判断，单位为 dp。

[80 配色演示](handy-design-v2.html#v80-keys)只演示配色和按键反馈。产品中没有「查看完整配列」中间步骤。两张正式原图未替换。保留 M18 的八个编号，更新第 1、2 行的说明与源码定位。

## 87 键盘标题与粘贴入口

从 [M16 功能栏](handy-design-v2-controls.md#m16) 点带 V 的键盘，保持当前设备的方向，进入 [M17 电脑键盘](handy-design-v2-controls.md#m17)。标题行以 [Apple 87 实现](https://github.com/CroissanTTs/handy/blob/59c7674e2cc8a8043bd2e06a8b170c500715dc58/AppleApp/Handy/DesktopKeyboard.swift#L247-L302) 为准。点调色盘进配列与配色，点「粘贴本机」直接粘贴文字，点「剪贴板」进操作面板。三者分开。Android 使用对应平台的粘贴机制。

| 场景 | 系统 15 | 系统 16 起 |
| --- | --- | --- |
| 横屏平板，已授权 | [文字入口](handy-design-v2.html#keyboard) · [默认暂停触控](handy-design-v2.html#locked) | [系统按钮位置](handy-design-v2.html#padpaste) |
| 320 点宽，已授权 | [粘贴本机](handy-design-v2.html#mini15) | [系统按钮位置](handy-design-v2.html#mini16) |
| 其他窗口 | [竖屏平板](handy-design-v2.html#tallkeys) · [手机横屏](handy-design-v2.html#sidekeys) · [Mac 目标](handy-design-v2.html#macdock) | [浅色竖屏](handy-design-v2.html#phonekeys) · [未授权剪贴板](handy-design-v2.html#nopaste) |

标题行与功能栏各高 44 点。宽度小于 370 点时标题缩为「配色」。未授权时同时移除粘贴和剪贴板操作。选择修饰键时该区域显示「取消」「单独发送」。Windows 默认 86 键的扩展为「数字与菜单」，Mac 为「导航与数字」。

图稿来自隐藏的 Catalyst 测试窗口和合成桌面。用 `nice -n 19 python3 -IB scripts/check-mobile-layout.py --keyboard-headers-only` 依次验证两条系统路径共 18 个布局，加 `--home-samples .tmp/keyboard-samples` 导出到未使用的目录。控件按 44 点最小热区检查。系统 16 以上的原生粘贴按钮无法在此离屏绘制，导出时用虚线框和图标标注实测的 44×44 布局槽。标注只进样张。系统按钮外观、启用状态和粘贴效果待实机复核。导出和原型都不触发粘贴。

[Apple 88 后的键盘更新](https://github.com/CroissanTTs/handy/blob/ecc9b84c576d00edf5b55d757ee4c383f9ecdeb7/AppleApp/Handy/DesktopKeyboard.swift#L180-L226)同步 M17.5、M17.6 的旧操作处理。原有输入代次已覆盖切机和收起。现在选中再取消修饰键、撤销再恢复剪贴板授权后，旧的粘贴和面板操作也会失效。新的选择不能被上一次的取消或单发操作清空。按钮位置与原稿不变。

[合成回归](https://github.com/CroissanTTs/handy/blob/ecc9b84c576d00edf5b55d757ee4c383f9ecdeb7/scripts/UIKitLayoutCheck.swift#L3018-L3088)覆盖 Windows 与 Mac，使用 iOS 15 本机读取和 16 起的系统回调两种路径。新入口在收到写入确认后发送一次粘贴组合键，保留连续三个换行、制表符、行首行尾空格和表情。离屏测试使用代理读取函数与合成数据。系统按钮授权和实机手感仍需验收。

[Android RC 31 的 33 组核对依据](https://github.com/CroissanTTs/handy/blob/0c58822ff230f7abf88cf43321f309b584fca410/docs/collaboration/windows-apple-android-rc31.md)已采用本节补图与 [fc868cb 的同一份控件表](https://github.com/CroissanTTs/handy/blob/fc868cbeb76e58c1590709485a71428c83f2935c/docs/collaboration/handy-design-v2-controls.md)。在 Apple 分支运行 `nice -n 19 python3 -IB scripts/check-handy-mobile-controls.py --android-rc31`，175 项仍为 137 项对齐、38 项平台差异，控件和原稿均无新增差异。[实现](https://github.com/CroissanTTs/handy/blob/0c58822ff230f7abf88cf43321f309b584fca410/patches/android.patch#L7679-L7732)与[键盘回归](https://github.com/CroissanTTs/handy/blob/0c58822ff230f7abf88cf43321f309b584fca410/tests/android/tablet/KeyboardParityTest.java#L505-L628)还核对了旧操作失效。按下粘贴后若切换目标、收起键盘、撤权或选择修饰键，即使旧回调到达也不得发送。两种平台分别验证系统粘贴，保留各自授权流程。此处只记录 Apple 侧的稿件和源码复核，真机按[现场检查页](handy-device-check.html#apple88-androidmac-rc29a31)单独验收。

[Android RC 30](https://github.com/CroissanTTs/handy/blob/5ea5277e1c7d3981dcb88f75b6c04cdbbd6d62d0/docs/collaboration/windows-apple-android-rc30.md) 已按 Apple 87 的 27 组 175 项复核，记录 137 项对齐，38 项平台差异。相对 RC 29 新覆盖 M11.5、M26.13–20、M27.1–9，其中 15 项对齐。新增的三项差异为 M26.17 的体感校准、M26.19 的实际解码与呈现统计、M27.4 对不能确认暂停的旧主机保留断开确认。这三项沿用各自平台行为。

RC 30 的控件校对快照早于本节补图。键盘标题仍以本节为准。[Android 的键盘测试](https://github.com/CroissanTTs/handy/blob/85d99df50c1822fa0a0b7c2944e18b4887053e7a/tests/android/tablet/KeyboardParityTest.java#L429-L477)区分本机粘贴与剪贴板面板，并核对修饰状态、撤权和窄屏配色入口。Android 额外启用操作键后可用带读屏名的调色盘图标，热区至少 44 dp。请按实际授权与系统分别核对窄屏、短屏、横屏和切换设备，避免旧回调发送到新设备。

在 Apple 分支运行 `nice -n 19 python3 -IB scripts/check-handy-mobile-controls.py --android-rc30`。控件行和稿件差异分开列出。相对该快照，M16、M17 新增七张图，另有三张同名图片替换，五个页面的说明或跳转更新。两组数字有重叠。此核对不包含 Android 实机。

## 88 光标定位

Mac、iPhone 和 iPad 继续使用当前外形和显示设置。连续移动和换图不做过渡动画，光标尖端应对准输入位置。切分辨率或切换电脑时先清除旧坐标。选择显示光标的移动端在旋转、键盘避让和本机缩放后复查三档大小。[移动端测量方法](handy-frame-efficiency.md#移动端指针与桌面刷新) · [Mac 端测量方法](handy-frame-efficiency.md#mac-控制端的画面和光标)

## 87 会话标签、切机和兼容工具

[设备页会话标签](handy-design-v2.html#tabpaddark)和[桌面内切机](handy-design-v2.html#picker)共用同一批会话。早期的 [switcher 原稿](handy-design-v2.html#switcher)画的是首页。桌面左上角切换按钮进入列表，点「连接另一台电脑」才回到设备页。

| 所在位置 | 点击设备 | 单独断开 | 窄屏与方向 |
| --- | --- | --- | --- |
| 设备页 [M27](handy-design-v2-controls.md#m27) | 名称切回已有会话。「仅显示」沿用原权限。 | 点对应标签右端的叉号。 | 左侧设备、右侧加号固定，中间按加入顺序横向滚动。[手机](handy-design-v2.html#tabphone)和[平板](handy-design-v2.html#tabtall)各有横竖屏、深浅色原稿。 |
| 桌面内 [M11](handy-design-v2-controls.md#m11) | 勾号表示当前，点击当前行只收起，点击其他行切换。 | 列表中无断开按钮。使用右侧工具展开时的电源键结束当前桌面。 | [紧凑高度](handy-design-v2.html#pickersmall)下只有设备列表滚动，标题与底部操作始终可达。 |
| [恢复失败](handy-design-v2.html#parkfailure) | 原标签撤下，其余保留。 | 主动断开不显示该提示。 | 在设备页显示具体原因。身份无法核实时不提供原会话重试。 |

[Apple 87 实现](https://github.com/CroissanTTs/handy/tree/8cb90cb888af26895f74e463bc609d45ab043dc2/AppleApp/Handy)补齐只读返回、窄屏操作与弹窗遮挡。按[合成界面检查](https://github.com/CroissanTTs/handy/blob/8cb90cb888af26895f74e463bc609d45ab043dc2/scripts/UIKitLayoutCheck.swift#L1634-L1790)复跑 `scripts/check-mobile-layout.py --sessions-only` 和 `--zoom-only`。前者覆盖 12 组首页、6 组弹层、关闭过期目标、授权降级和恢复失败。后者核对兼容工具、本机查看和统计。原稿只使用虚构名称、画面与读数。

[兼容栏](handy-design-v2.html#compactphone)、[连接统计](handy-design-v2.html#compactstats)与光标、体感的条件见 [M26 第 13 至 20 行](handy-design-v2-controls.md#m26)。常规桌面沿用 M12–15。旧的 TabletPortraitDeck 在当前正式流程不可达。大字号走兼容工具，不能据旧竖屏代码恢复旧键区。

[Android RC 28](https://github.com/CroissanTTs/handy/blob/7fd2efb1d72123797d1de16c8d09129d0eadb9ab/docs/collaboration/windows-apple-android-rc28.md) 已区分兼容的三柱统计和普通四格信号。平台传感器校准保留原行为。按其引用的 150 行旧表核对为 115 项对齐、35 项平台差异。RC 27 和 RC 28 的 20 个传输类一致。上述旧表未计入本次 Apple 新增的 25 行。不得将这些新行直接计作 Android 验收完成。

## 87 兼容桌面的本机查看

[M26 第 6 至 12 行](handy-design-v2-controls.md#m26)补齐了原有兼容工具栏的放大入口。常规桌面沿用 [M14](handy-design-v2-controls.md#m14) 的捏合与还原画面。两者都只改变控制端显示。兼容面板上的点击、拖动不应穿透到桌面。收起后按原会话的控制权限继续。

从[手机竖屏](handy-design-v2.html#zoomphone)、[手机横屏](handy-design-v2.html#zoomside)、[平板竖屏](handy-design-v2.html#zoomtall)、[平板横屏](handy-design-v2.html#zoompad)对照有无光标时的两行工具。原稿使用隐藏的 Catalyst 窗口、应用实际控件和 1920 × 1080 合成图。字号取系统的特大号再上一级，用来触发兼容布局。图中的横竖屏分别选深浅色便于比较，主题与方向相互独立。

在 Mac 上运行 `nice -n 19 python3 -IB scripts/check-mobile-layout.py --zoom-only` 复查这四种尺寸与 320 × 568 窄屏。加 `--home-samples .tmp/zoom-samples` 可在尚不存在的目录中重建图稿。另查光标消失、恢复时点按区域随高度变化，以及完成、还原后是否回到正确的输入方式。

### Android RC 27 与 A-062

核对 [Android RC 27](https://github.com/CroissanTTs/handy/blob/da68f392eb52966526745f9a6032f4494b4f4573/docs/collaboration/windows-apple-android-rc27.md) 时按其指定的 [Apple 86 控件表](https://github.com/CroissanTTs/handy/blob/74bde8f506e01db64f75cbdb724748fa1465d479/docs/collaboration/handy-design-v2-controls.md)比较。原 150 行中 115 项已对齐，35 项保留平台或能力差异。下列四项从旧差异表转为已对齐。此处仅记录源码与合成测试。新增控件另核对，尚无真机结果。

| 行号 | Android RC 27 源码复核 |
| --- | --- |
| M09.2 | 普通连接[展示核对信息](https://github.com/CroissanTTs/handy/blob/da68f392eb52966526745f9a6032f4494b4f4573/patches/android.patch#L30860-L30914)后由被控端核对通过。[等待、取消、保存](https://github.com/CroissanTTs/handy/blob/da68f392eb52966526745f9a6032f4494b4f4573/patches/android.patch#L31235-L31275)保留时限和原身份检查，临时及重新授权仍按其各自范围确认。 |
| M11.3 | [桌面内的行](https://github.com/CroissanTTs/handy/blob/da68f392eb52966526745f9a6032f4494b4f4573/patches/android.patch#L27530-L27589)只切换。[仅获确认暂停的普通会话](https://github.com/CroissanTTs/handy/blob/da68f392eb52966526745f9a6032f4494b4f4573/patches/android.patch#L25003-L25010)可[放到后台](https://github.com/CroissanTTs/handy/blob/da68f392eb52966526745f9a6032f4494b4f4573/patches/android.patch#L27783-L27804)。[首页会话标签](https://github.com/CroissanTTs/handy/blob/da68f392eb52966526745f9a6032f4494b4f4573/patches/android.patch#L14410-L14492)保留独立断开。 |
| M12.4 | [右上角电源键](https://github.com/CroissanTTs/handy/blob/da68f392eb52966526745f9a6032f4494b4f4573/patches/android.patch#L37789-L37807)可直接结束当前连接，收起、点击过期或弹层覆盖时不响应。 |
| M14.1 | [画面标题](https://github.com/CroissanTTs/handy/blob/da68f392eb52966526745f9a6032f4494b4f4573/patches/android.patch#L37994-L38031)只留关闭。[长按画面](https://github.com/CroissanTTs/handy/blob/da68f392eb52966526745f9a6032f4494b4f4573/patches/android.patch#L37644-L37657)可进入 Android 本机选项。 |

`scripts/check-handy-mobile-controls.py --android-rc27` 校验旧表及四项变更。Mac 侧对 RC 26 与 RC 27 比较了 20 个传输类，只有 OfficeConnection、PcPairing 有变化。使用 `scripts/check-android-mac-lock.py --rc27 --covers` 加本地测试依赖，JVM 查看与控制各确认 9 帧，含 7 次保护画面和 2 次返回。保护画面测试不能证明实际登录画面可采集。

### Android RC 26 的本机查看

[RC 26 的对照表](https://github.com/CroissanTTs/handy/blob/5aa03714e04ace635cbad59a791c07be6c03791e/docs/collaboration/android-v2-controls.json)仍引用 Apple 86 的 150 行。原有 111 行对齐、39 行差异的分类见下文。下表按当前 [M26](handy-design-v2-controls.md#m26) 补核 Android 实现，不把新增行计入旧统计。以下为代码核对，未实测 Android 触摸和上屏。

| 行号 | Android RC 26 | 对齐要求 |
| --- | --- | --- |
| M26.6 | [进入条件](https://github.com/CroissanTTs/handy/blob/5aa03714e04ace635cbad59a791c07be6c03791e/patches/android.patch#L22086-L22112)要求当前会话有首帧且处于前台。[从 1 倍开始](https://github.com/CroissanTTs/handy/blob/5aa03714e04ace635cbad59a791c07be6c03791e/patches/android.patch#L26008-L26025)进入 2 倍，保留已放大画面。 | 兼容入口可用「浏览与缩放」「平移与缩放」。[设置和画面选单](https://github.com/CroissanTTs/handy/blob/5aa03714e04ace635cbad59a791c07be6c03791e/patches/android.patch#L22028-L22086)随布局切换。统一 M14 标题时不得把设置重新放回右上角，兼容入口需可达。 |
| M26.7 | [说明与排版](https://github.com/CroissanTTs/handy/blob/5aa03714e04ace635cbad59a791c07be6c03791e/patches/android.patch#L19008-L19084)采用右上外距 6、圆角 16、内边距 8／8／8／4，宽度上限 260 dp。 | Apple 262 pt 为测量值。Android 允许窄屏换行，按钮不可被裁切。主题沿用各端面板和强调色。 |
| M26.8 | [定位按钮](https://github.com/CroissanTTs/handy/blob/5aa03714e04ace635cbad59a791c07be6c03791e/patches/android.patch#L19112-L19121)随有效坐标显隐，[准星定位](https://github.com/CroissanTTs/handy/blob/5aa03714e04ace635cbad59a791c07be6c03791e/patches/android.patch#L8790-L8797)使用像素中心并保留较高倍率。 | 只读状态也只移动本地焦点。 |
| M26.9 | [缩小、放大与百分比](https://github.com/CroissanTTs/handy/blob/5aa03714e04ace635cbad59a791c07be6c03791e/patches/android.patch#L19034-L19046)使用图标、等宽读数和半倍步进。[调节](https://github.com/CroissanTTs/handy/blob/5aa03714e04ace635cbad59a791c07be6c03791e/patches/android.patch#L8783-L8790)以可见中心为基准。 | 1 倍、4 倍分别禁用减号、加号。切换阅读方式时另核对已有的更高倍率。 |
| M26.10、M26.11 | [还原和完成](https://github.com/CroissanTTs/handy/blob/5aa03714e04ace635cbad59a791c07be6c03791e/patches/android.patch#L19046-L19055)分别回到适配大小或保留倍率退出，[关闭时](https://github.com/CroissanTTs/handy/blob/5aa03714e04ace635cbad59a791c07be6c03791e/patches/android.patch#L19096-L19112)恢复先前控件。 | 两个动作均不重设电脑的分辨率。 |
| M26.12 | [面板外手势](https://github.com/CroissanTTs/handy/blob/5aa03714e04ace635cbad59a791c07be6c03791e/patches/android.patch#L19130-L19143)转换成本地坐标。模式切换时清理上一手势。[视口边界](https://github.com/CroissanTTs/handy/blob/5aa03714e04ace635cbad59a791c07be6c03791e/patches/android.patch#L8836-L8852)限制平移。 | 面板按键之间的空隙也不可穿透。切换前后的手指应重新按下才生效。 |

## 86 临时访问与滚动

- [M06 临时邀请](handy-design-v2-controls.md#m06)默认核对本次安全码。仅在本机保存过这台电脑的已验证身份时提供「机主已指定这台设备」。Apple 86 与 Windows RC 28 配套使用，开关每次进入默认关闭。指定身份只使用机主本次授予的范围。
- [M24 文件页](handy-design-v2-controls.md#m24)在临时授权结束时清除旧目录和操作。普通配对仍可在网络恢复后刷新。[Android RC 24](https://github.com/CroissanTTs/handy/blob/3888dd812e5c22db40c4272609cf54ec04d50f5a/docs/collaboration/windows-apple-android-rc24.md)沿用同一份 Apple 86 控件表。用 `python3 -IB scripts/check-handy-mobile-controls.py --android-rc24` 复核。
- [M16 功能栏](handy-design-v2-controls.md#m16)与 [M26 兼容入口](handy-design-v2-controls.md#m26)在短横屏上应先收起输入法，保持快捷栏可见。随后可手动折叠，点击键盘图标能再次输入。[手机和平板验收](handy-device-check.html#apple86-androidmac-rc28a24)。
- 滚动沿用原手势和工具栏。画面复制及补清不能对远端桌面施加额外动画。按[实机检查页](handy-device-check.html#apple86-padpc-rc28a25)分别观察开始、连续、反向和停止后的显示，另记主机和控制端实际版本。

## Android RC 25 与 Apple 86

[逐控件表与原稿](handy-design-v2-controls.md)是两端共用的设计依据。对照 [Android RC 25 清单](https://github.com/CroissanTTs/handy/blob/af35258e30e2f9422601799b5c04bbd3b1113429/docs/collaboration/android-v2-controls.json)，150 项中 111 项已对齐。余下 39 项中有 4 项需要统一用户操作，35 项保留系统实现或按能力显示。以下引用原表行号，不另建 Android 稿。

### 优先统一的 4 项

| 原表 | 当前差异 | 目标和验收 |
| --- | --- | --- |
| M09.2 | Android 显示核对码后，还会等本机点「一致，确认」 | 普通 Handy PC 配对在两端显示核对信息。被控电脑核对并同意后，控制端自动继续，不多一次确认。控制端随时可取消。拒绝、身份变化、超时、迟到回执不得保存授权。指定身份、临时邀请和旧协议仍遵守各自的验证要求。 |
| M11.3 | Android 切机列表多了独立断开键。应用全部不可见后会清空已挂起的会话 | 点击一行只切换电脑。正常切机列表保留勾、后台或兼容状态，断开集中到当前桌面。A → B → A 只有当前页接收连续画面和输入。回主屏 2 秒再打开，普通会话保留当前电脑、缩放和功能栏。断线时先恢复原目标，失败说明原因。后台不继续输入、读取剪贴板或收取连续画面。到期、撤权、临时连接不得沿用旧权限。系统回收时不承诺保活。 |
| M12.4 | Android 右上角断开当前桌面再弹一次确认 | 仅工具栏展开时可点。点一次只结束当前桌面，不弹中断告警。收起期间和切换后的旧点击无效。接管占用中的另一台设备、移除配对、无法暂停而会丢失会话的切换仍须单独说明影响。 |
| M14.1 | Android 画面面板标题栏多出本机设置入口 | 普通桌面的标题栏只保留「画面」与关闭。旋转等本机偏好放回首页设置。分辨率按被控端能力显示。兼容工具不挤入正常面板。 |

### 保留实现差异的 35 项

| 原表 | 共同结果与允许的差异 |
| --- | --- |
| M02.2、M02.4、M03.4、M03.5、M03.8、M05.2、M05.3 | 首屏以名称为主。筛选不发起连接，发现记录不当授权。未经核实显示未知，有占用证据才显示控制中。额外筛选、唤醒或共享发现按系统提供。没有拒绝回执时不能假报拒绝，备注只留本机。 |
| M04.3、M04.5、M06.1、M06.4、M06.5 | 扫码或粘贴邀请后先核对，拒绝相机仍能手输。保留原生扫码页及受支持的邀请格式。Android 已直接连套接字，不添加无效代理开关。Apple 的优先直连不关闭 Tailscale。诊断只列确实执行过的阶段。 |
| M07.2、M07.5、M08.1、M08.3 | 画质和码率在共用设置，按目标记住可用分辨率。仅 Handy PC 的移除操作只清本机记录，旧协议若同时解除主机绑定应写明。Android 专用设置排在共用组之后。 |
| M08.5、M22.1、M22.3 | 自动同步限当前获准的 Mac 桌面。平板默认开。手机沿用系统可用性和默认值。旧内容不覆盖远端，切机丢弃迟到结果。读取前保护草稿，缺少读取能力仍可按授权粘贴。 |
| M12.2、M13.4、M15.5 | 保留三边吸附、信号状态及拖拽提示。系统可提高对比度，触感按硬件提供。只展示真实取得的计时，解码、呈现、转色分开命名。 |
| M16.1、M16.6、M16.8 | 输入直接聚焦，收起键盘仍保留功能栏。系统输入法、窗口遮挡和停靠检测按平台处理。组字不抢发，系统粘贴保留空格、制表和多行。 |
| M17.4、M17.6、M18.2、M19.4、M19.8 | 保留配列、配色、试按、分组、粘贴与剪贴板。小屏允许带读屏名的图标或滚动预览。名称区边缘可点，收键盘保留草稿，添加回列表，保存才生效。平台容量以实际可保存项为准。 |
| M23.1、M23.3 | 语音服务、模型与语言按本机能力显示。录音可取消，识别结果先回草稿。 |
| M24.5、M24.8、M26.3 | 从选定电脑进文件页，旧协议仅给可用目录。取消、撤权或结束临时会话不继续传输。兼容栏只在受限尺寸、字号或协议确有需要时出现。 |

[Android 控制 Mac](handy-device-check.html#apple86-androidmac-rc28a25) · [Android 控制 Windows](handy-device-check.html#apple86-androidpc-rc28a25) · [iPad 控制 Windows](handy-device-check.html#apple86-padpc-rc28a25)。分别核对横竖屏、短横屏收键盘、输入框上下边缘和 Shift 键帽读屏。系统输入法、辅助功能和真实锁屏仍需实机验收。

## 80 共用修订

这里是 iOS、iPadOS、Android、macOS 和 Windows 的唯一交互来源。打开 HTML 即可进入 80。顶部「查看 76 实现基线」可回看旧版和完整配列。旧版截图、77 补充和首版原包是取证材料，遇到差异以本节和 80 交互为准。原型中的设备均为示例。收发双方的实现、联调和实机成绩另行标注。

| 场景 | 画面与行为 | 验收 |
| --- | --- | --- |
| 我的电脑 | 设备图和名称下固定一行圆点与文字，详情同色同义。已配对只作筛选。首次检测显示「检测中」，有新鲜记录时刷新不闪回。宽屏左右分栏，窄屏进入详情。 | 点选和刷新不改变行高、不重排或抢焦点。颜色不足时仍能读到文字。接入旧主机、虚拟局域网、前后台切换分别核对。 |
| 设备使用中 | 只在点连接并收到有效接管许可后显示「〔控制设备〕正在控制〔目标电脑〕。继续将断开它的桌面连接。」按钮固定为「返回」「断开并连接」。未取得可展示名称用「另一台设备」。 | 默认焦点在返回。关闭或按返回不改变原桌面。点接管防连点，等明确确认后再请求桌面。换人、过期或无确认都停止。无权接管、仅输入、文件占用、受保护状态只解释原因并提供安全返回。 |
| 连接中断 | 掉线先保留原桌面上下文，恢复中提示靠边，不接受失效输入。耗尽重试或遇到确定的终止原因后，在所属设备展示持久弹窗，标题「连接中断」，保留名称、原因、返回，允许时提供「重新连接」。 | 能区分网络不可达、对端已结束、其他设备接管、权限变化、身份变化和原因未知。证据不足不猜测。明确退出、取消、正常切后台及成功自动恢复不弹窗。后台标签的提醒不得盖住另一台活跃设备。 |
| 虚拟键盘 | 设置中露出「配列与配色」，在会话内 Handy 键盘上也可直接进入。跟随被控系统打开相应页。色卡提供名称、金属光泽和选中边框，点选立即预览，设置保存在当前控制端。 | Mac 有 5 种地区键帽与 9 个配色，Windows 有 72、86、104 键和 6 个配色。按键特效默认关，修饰键锁存高亮保持独立。系统键盘不增加额外按钮，操作设置不发远端输入。 |
| 视频诊断 | 左上信号和「连接状态」简表保持原样。已有「详细诊断」内，在处理耗时下显示本轮 H.264 样本数、每帧平均解码与转色耗时。图层一栏只在发生等待时补充等刷新和替换数。 | 不支持的阶段省略。明确区分解码、界面接收、图层赋值和实屏显示。切换电脑、撤权、暂停或画面失效时清空。数值跟随现有采样周期，刷新不驱动动画。 |
| 连接方式 | 说明「优先直连」仅请求当前地址尽量不经系统代理，虚拟局域网仍需保持连接。 | 检测、接入与重试使用相同路径偏好。不改变系统设置、证书验证或其他地址。 |

| 文案 | 浅色 / 深色 | 判据 |
| --- | --- | --- |
| 空闲 | `#16734F` / `#76CDA5` | 已认证的主机确认可接入 |
| 控制中 | `#935200` / `#FFBD67` | 目标已有前台或后台保留的桌面。其他阻塞按实际原因显示「忙碌」 |
| 离线 | `#60636A` / `#A4A6AF` | 当前网络请求超时或目标不可达，仅表示本次无法连接 |
| 检测中、状态未知、不支持查询 | `#3F617D` / `#9ABADA` | 依次表示尚在检查、原因不明、已确认对端未提供状态通道。无配对、权限受限、身份异常分别提示。附近发现不代表空闲 |

### 动效

桌面端和移动端共用时间，移动端优先。使用系统缓出曲线。支持操作中断和反向切换。动效期间不修改输入坐标、焦点或桌面比例。

| 触发 | 常规 | 减弱动态效果 |
| --- | --- | --- |
| 设备主操作、弹窗操作 | 按下 100 毫秒内缩至 97.5%，松手恢复。触控区域不动 | 只变明暗 |
| 选择设备、状态更新 | 140 毫秒交叉淡化，只影响改变的部位 | 立即更新 |
| 弹窗、底部键盘外观 | 180 毫秒淡入，弹窗从 97% 到 100%，遮罩 140 毫秒 | 立即呈现或跟随系统弹窗 |
| 右侧工具条、内层面板 | 200 毫秒，距终点 8 个逻辑单位起步。收起方向相反。悬浮柄拖动不跟随缓动 | 无位移 |
| 键帽 | 默认平面。启用特效后按下 45 毫秒、抬起 95 毫秒，Mac 下沉 1.5、Windows 下沉 3.5 个逻辑单位。立即发送按键事件 | 保留高亮，取消下沉 |
| 断线与首帧 | 保留最后可展示画面，恢复提示 140 毫秒淡入淡出。受保护、撤权和切换目标要立即清除旧画面 | 不做画面过渡 |

只动控件，视频帧、光标、滚轮、拖拽和性能读数不参与补间。缩放与虚拟键盘避让沿用系统时序。禁止按帧重建整页或用常驻轮询驱动动画。验收覆盖横竖屏、320 宽、低性能设备、快速反向点按、读屏、系统禁用动画和进入后台。

## 76 实现基线与 77 记录

[打开交互稿](handy-design-v2.html) · [功能栏对照](handy-design-v2.html#padbar) · [虚拟键盘](handy-design-v2.html#pc86) · [Mac 授权](handy-design-v2.html#approve) · [竞品与滚动实验](handy-reference-study.md)

**77 增补**　[移动端功能栏、信号与切机](handy-77.html) · [Android 实施规格](handy-mobile-parity.md) · [Mac 保护画面](handy-77.html#lock)。下文保留 76 的实际基线。

本稿用于第一版产品跨端对齐。Windows 的[原设计包](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/docs/handy-design/README.md#L1-L17)已经使用“2.0”编号。本节的历史截图固定在 Apple 76 的实现，属于同一产品的交互修订。发生差异时，先看本稿标注的最终行为和实际实现，再参考原包中的视觉资产。系统权限、输入契约和明确拒绝的范围始终有效。

## 怎样阅读

- 下载仓库后，在浏览器打开 `handy-design-v2.html`。保留旁边的 `handy-design-v2/` 图片目录和仓库内的 `AppleApp/DeviceArt/`。也可以在仓库根目录执行 `python3 -B scripts/package-handy-design-v2.py`，只复制生成的 `build/Handy-Design-V2.html`。
- 共有 98 个界面，按「我的电脑」「远程桌面」「输入与操作」「虚拟键盘」「Mac 共享」分组。用「点按提示」查看 256 个热区。可直接点按、选择同名文字按钮、按左右方向键、放大看原图或搜索。链接中的井号后面是界面编号。
- 中间的图由 76 的 SwiftUI、UIKit 和 AppKit 视图在隐藏测试窗口中生成。输入均为合成样例。外围导航、提示框和跨端说明属于评审工具。图中的信号、带宽、设备、授权、快捷键和目录仅为示例。查看原型不会连接、授予权限、发送文本或写入设置。
- 画面按状态独立取样。对照门类可跨设备、尺寸、平台和主题，尤其是带有“对照”“示例”“模拟”的入口。按键按下、系统输入法、运行时数据流、视频与惯性等动态行为由实现和验收表约束。标注的尺寸为 PNG 像素数，Mac 窗口使用双倍采样，不能直接用作点数。
- 取证版本为 [Apple 76 源码](https://github.com/CroissanTTs/handy/tree/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d)，对照 [Windows RC22 与 Android RC13](https://github.com/CroissanTTs/handy/tree/7d6cdae2ef3c12c44957196794f677bf345ecdb0)。本文的 Android、Windows 列是复用位置和待验收项。对端没有因此自动升级。

## 从首版设计到实际交互

| 场景 | 保留的设计意图 | Apple 76 的具体取舍 | 对照入口 |
|---|---|---|---|
| 发现与选择 | 设备名、状态、固定插画，有无配对与是否可达分开 | 宽屏左栏列电脑，底部添加。右侧以连接桌面为主，鼠标与键盘、文件传输为并列次操作。窄屏点设备后进入详情 | [横屏](handy-design-v2.html#home) · [竖屏](handy-design-v2.html#list) · [手机](handy-design-v2.html#phone) |
| 配置 | 常用设置与维护行为分层 | 省略号进入两行图标。画面、修改名称、本机备注、共享发现、连接方式、邀请与诊断、重新授权、移除配对分开。优先直连不占主操作 | [设备选项](handy-design-v2.html#menu) · [重新授权](handy-design-v2.html#renew) |
| 进入桌面 | 可取消，分清等待授权和等待画面 | 移动端有专门的过渡页。桌面等待可用画面，不能闪出地址表、老工具栏或错误会话。设备占用单独弹窗，强制断开有独立确认 | [等待](handy-design-v2.html#loading) · [占用](handy-design-v2.html#busy) |
| 多设备 | 多会话切换，目标可辨认 | 前台更新，后台保留会话状态并暂停画面。受系统挂起、超时影响可能需要恢复。切换与关闭分开 | [移动端](handy-design-v2.html#switcher) · [Mac](handy-design-v2.html#tabs) · [恢复](handy-design-v2.html#recovery) |
| 常用工具 | 露出主任务，避免遮挡 | 默认沉浸式桌面。信号与切机组合，去掉专用拖动点。右边展开画面、鼠标、输入、收起。无旋转教学项。外接键盘入口只按本机设置额外出现 | [侧栏](handy-design-v2.html#rail) · [短屏](handy-design-v2.html#short) |
| 输入 | 系统输入法、快捷键、语音可达 | 点击输入直达系统键盘。右侧集中编辑、带 V 的自带键盘、语音和收起或弹出。已保存快捷键按目标系统显示。多步操作留在设置 | [本机设置](handy-design-v2.html#settings) · [快捷键列表](handy-design-v2.html#edits) · [多步操作](handy-design-v2.html#actions) |
| 文件与共享 | 一台设备一份授权 | 移动端从该电脑进入目录。Mac 保留文件入口，先选择目标。核对身份页明确展示本次范围和临时限制 | [移动端文件](handy-design-v2.html#files) · [Mac 选择器](handy-design-v2.html#transfer) · [临时访问](handy-design-v2.html#guest) |

首版依据为 [设备与插画 · DESIGN.md:7–21](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/docs/handy-design/DESIGN.md#L7-L21)、[授权与移动交互 · DESIGN.md:24–73](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/docs/handy-design/DESIGN.md#L24-L73)。最终路径见 [设备列表 · TabletHome.swift:197–409](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/TabletHome.swift#L197-L409)、[目标操作 · TabletHome.swift:445–608](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/TabletHome.swift#L445-L608)、[等待首帧 · HandyApp.swift:386–405](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/HandyApp.swift#L386-L405)、[占用弹窗 · ComputerHome.swift:310–380](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/ComputerHome.swift#L310-L380)、[设置与编辑器 · ComputerHome.swift:53–165](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/ComputerHome.swift#L53-L165)。

## 主题与渲染规格

数值来自 [外观 · HandyApp.swift:61–81](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/HandyApp.swift#L61-L81)。颜色用 sRGB。移动端尺寸单位为逻辑点。Android 按可用 dp 和字号适配并满足原生触控下限。桌面端按当前窗口缩放，禁止把 PNG 放大后直接固定成布局。

| 用途 | 浅色 | 深色 |
|---|---|---|
| 画布、导航栏、卡片 | `#FCFBF8` · `#F2F0EB` · `#FFFFFF` | `#1B1C1E` · `#151618` · `#222326` |
| 主文字、辅助文字 | `#222321` · `#686A67` | `#F1F0ED` · `#A2A3A6` |
| 强调、强调色上的文字、选中底 | `#A94320` · `#FFFFFF` · `#F5E5DA` | `#FFB45F` · `#2B1907` · `#362C22` |
| 描边、在线、警告 | `#E0DDD6` · `#1A7050` · `#A12C22` | `#363739` · `#78C7A1` · `#FF9287` |

| 区域 | 约束与判定 | 代码位置 |
|---|---|---|
| 首页 | 高度要加回键盘占用。宽不大于高、辅助大字或宽度不足时使用单列。常规双栏最低宽 736，高 260 至不足 440 的短横屏改看 600。设备栏宽为窗口宽 × 0.29，取整后限制在 270 到 356。输入法升降不得重建详情页 | [布局 · TabletHome.swift:100–125](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/TabletHome.swift#L100-L125) |
| 浮动与安全区 | 可用区域至少 280 × 220 才使用浮动布局。状态与切机共 104 × 48，左 48、右 56。左边至少 12，上下至少 10，右边预留 94。功能栏箭头占用左下角时避让 | [避让 · PCMobileLayout.swift:15–48](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCMobileLayout.swift#L15-L48) · [尺寸 · PCMobileLayout.swift:120–146](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCMobileLayout.swift#L120-L146) |
| 信号与切机 | 底色白度 0.06，常态不透明度 0.36，开启减少透明度时 0.96。信号有独立形状和读屏说明。概览只展示 TCP 往返、下载和接收帧率。诊断紧随标题，展开时增宽 | [悬浮组 · MobileControls.swift:558–601](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/MobileControls.swift#L558-L601) · [概览 · TabletSession.swift:329–415](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/TabletSession.swift#L329-L415) |
| 侧栏 | 收起把手 44 × 60。展开栏宽 70，距右边 12，独立断开键 52 × 48，位于右上。展开栏距断开键下边至少 16，单项高 44 至 56。工具栏优先居中，极短窗口滚动工具项，保留收起。左侧菜单宽至多 316，间隙 8 | [边界 · PCMobileLayout.swift:50–88](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCMobileLayout.swift#L50-L88) · [工具 · MobileControls.swift:620–710](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/MobileControls.swift#L620-L710) |
| 功能栏 | 系统键盘收起后，两态都预留同一 44 点。箭头外层 44 × 44，内层 32 × 32、圆角 10。图像已有足够下黑边时可以借用。桌面映射和图像矩形在展开与折叠之间保持相同 | [控件 · DesktopKeyboard.swift:9–100](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/DesktopKeyboard.swift#L9-L100) · [视口 · HandyApp.swift:1524–1564](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/HandyApp.swift#L1524-L1564) |

### 手势仲裁

1. 手指落在按钮、菜单、功能栏、键盘和切机区域内时先交给该控件。悬浮组拖动采用全局起点，达到 5 点判定移动，先识别拖动再尝试点按。松手吸附到上、左、下最近的一边，距离相同时优先左侧。结束动效 0.18 秒，减弱动态效果时取消。右把手只记录纵向比例。[移动与点按 · MobileControls.swift:508–555](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/MobileControls.swift#L508-L555)
2. 保留「使用鼠标」「使用触控」两种主模式。鼠标使用相对移动和可选悬停，触控使用直接定位和可选显示鼠标。光标大小跟这组设置放在一起。[鼠标面板 · TabletSession.swift:194–248](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/TabletSession.swift#L194-L248)
3. 桌面相对鼠标长按判定为 180 毫秒，仅控制为 500 毫秒。连续微小同向位移要先排除误长按。实际开始拖拽后显示「拖拽中」，支持时触感一次。第二指加入正在拖拽的手势时取消并释放，不能转成滚动。双指点按、双指滚动和捏合分别仲裁。[阶段 · PCFullScreenPad.swift:25–109](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCFullScreenPad.swift#L25-L109) · [慢移 · PCFullScreenPad.swift:136–163](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCFullScreenPad.swift#L136-L163)
4. 键盘打开且禁止桌面操作时移除桌面触控层，保留功能栏和键盘。允许同时操作时按实际可见画面映射坐标。手势取消、应用切后台、变更会话和撤权必须释放按键或鼠标。只收起输入法不能丢失快捷键草稿。
5. 信号由有效主通道的实时 TCP 样本决定。小于 30、60、120 毫秒分别为四、三、二格，其余有效值一格。满 3 秒未更新归零。独立输入通道不能刷新主信号。[读数与时效 · PCTransportTiming.swift:14–38](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCTransportTiming.swift#L14-L38) · [无样本与读屏 · TabletSession.swift:29–55](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/TabletSession.swift#L29-L55)

### 输入与键盘

- 点击输入后直接使用系统输入法。收起系统键盘停在功能栏，左箭头只折叠功能栏，右箭头恢复。带 V 的按钮切换自带键盘。录音、切换设备、编辑快捷键各走自己的状态，防止过期回调重开已关闭的输入框。[切换规则 · Remote.swift:2160–2216](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/Remote.swift#L2160-L2216) · [收起后布局](handy-design-v2.html#padfold)
- 从「设置 → 快捷键设置」或功能栏编辑按钮打开同一列表。列表支持编辑、左滑删除和底部添加。二级页的「完成」只返回草稿列表。右上角「保存」才提交全部修改。二级编辑器挂在稳定容器上，收起名称输入法后继续选键。[编辑器 · ShortcutButtons.swift:155–259](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/ShortcutButtons.swift#L155-L259) · [删除与保存 · ShortcutButtons.swift:308–400](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/ShortcutButtons.swift#L308-L400)
- Windows 默认 86 键，扩展为数字区与菜单键。72 键保留方向和导航，扩展补功能键等缺失位置。104 键不显示扩展。每种配列的主键与补充键互斥且合计 104 个位置。屏幕过窄允许滚动。[配列 · ComputerKeyboardLayout.swift:5–38](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/ComputerKeyboardLayout.swift#L5-L38) · [对照](handy-design-v2.html#pc86)
- Mac 预设为中国大陆拼音、中国香港英文、美国 ANSI、日本 JIS、英国 ISO。香港可改拼音或倉頡。Shift 可按地区、符号或文字。额外地区键按 [A-051](apple-windows-controls.md) 的能力声明发送，键帽文字不会切换输入法。[图例规则 · KeyboardPreferences.swift:123–156](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/KeyboardPreferences.swift#L123-L156) · [日版](handy-design-v2.html#jp) · [英版](handy-design-v2.html#uk)
- Mac 有 4 种 Neo、4 种 Air 和 1 种 Pro 参考色。Windows 有黑白、复古米白、雾蓝、松绿、灰紫、炭灰橙。默认平面，按下与已选修饰键保留高亮。下沉开启时 Mac 为 1.5 点、Windows 为 3.5 点。开启减弱动态效果时位移归零。[行程 · KeyboardPreferences.swift:37–50](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/KeyboardPreferences.swift#L37-L50) · [配色 · KeyboardPreferences.swift:185–236](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/KeyboardPreferences.swift#L185-L236)
- 色值和键帽是 Handy 的可选实现。照片、屏幕色域和产品地区存在差异，不能视为官方精确校色。参考 [MacBook Neo](https://www.apple.com.cn/macbook-neo/)、[MacBook Air](https://www.apple.com.cn/macbook-air/)、[Apple 键盘识别](https://support.apple.com/zh-cn/102743)以及[中国大陆](https://www.apple.com.cn/shop/product/mxcl3ch/a)、[香港](https://www.apple.com/hk/shop/product/mxcl3cv/a/magic-keyboard-usb-c-chinese-pinyin)、[日本](https://www.apple.com/jp/shop/product/mxcl3j/a)、[英国](https://www.apple.com/uk/shop/product/mxcl3b/a)的键盘示例。

## 数据契约与恢复

下表为实现语义。各平台保留自己的存储格式，界面调整不增加协议必填字段。

| 归属 | Apple 76 取值与约束 | 依据 |
|---|---|---|
| 控制设备 | `handy.mobile.keyboardTouch` 默认为关，`handy.mobile.showHardware` 默认为关，`mobile.macClipboard` 默认为开。仅最后一项针对相应的 Mac 会话。全局偏好不能替代主机权限 | [输入项 · ComputerHome.swift:94–154](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/ComputerHome.swift#L94-L154) · [键盘状态 · Remote.swift:41–47](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/Remote.swift#L41-L47) |
| 键盘设置 | `handy.keyboard.windows.size` 默认 86，`handy.keyboard.mac.region` 默认大陆。两个平台各存配色，默认 Mac 深空黑、Windows 黑白。`handy.keyboard.press` 默认关。按地区和物理位置保存键帽文字，最多 8 个字符与 64 字节，禁止控制符和换行 | [偏好与标签 · KeyboardPreferences.swift:7–85](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/KeyboardPreferences.swift#L7-L85) |
| 快捷键 | `handy.shortcutButtons.v1` 初始无项。每个目标系统最多 48 条。名称可空，最多 40 个 UTF-16 单元。每组 1 至 5 个不同位置，普通键最多一个且在末尾。名称冲突或草稿版本过期要提示 | [键序 · ShortcutButtons.swift:8–42](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/ShortcutButtons.swift#L8-L42) · [限制 · ShortcutButtons.swift:83–114](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/ShortcutButtons.swift#L83-L114) |
| 设备偏好 | `Handy.picture.v1.` 按验证后的设备身份索引。没有偏好时沿用原策略、原分辨率、自动刷新。刷新上限为自动、30、60 帧/秒。Windows 临时尺寸为原始、1280×720、1600×900、1440×1080 或 1920×1080。确认前不宣称已切换 | [按身份记忆 · PCPicturePreferences.swift:4–41](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCPicturePreferences.swift#L4-L41) · [尺寸 · PCSession.swift:16–28](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCSession.swift#L16-L28) · [入口 · DevicePictureSettings.swift:11–80](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/DevicePictureSettings.swift#L11-L80) |
| 主桌面粘贴 | 目标是 Mac 时用 ⌘V，Windows 用 Ctrl+V。iPad 系统粘贴、实体组合键、自带键盘与已保存的目标粘贴要逐项检查。文本正文上限 16 KiB，编码消息上限 32 KiB。保留原文空格与连续换行。等待确认再发送一次，拒绝或过期不得粘贴上一份文字 | [主会话 · Remote.swift:1904–2006](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/Remote.swift#L1904-L2006) · [容量 · PCClipboardValue.swift:76–86](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/PCClipboardValue.swift#L76-L86) |
| 常用与临时授权 | 默认不勾选「本次连接不授权文件系统」。勾选后当前桌面最长 15 分钟，不持久化，不发放文件和剪贴板权限。常用配对随主机实际范围收窄。仅完整桌面控制且旧记录缺少附加范围时跟随机主当前范围，明确写入的拒绝保持 | [核对单 · MacSharing.swift:1953–1995](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/MacSharing.swift#L1953-L1995) · [配对 · MacPairings.swift:11–45](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/ipad/Sources/OfficeDisplayCore/MacPairings.swift#L11-L45) |
| 前后台和锁定 | 同一会话尚有效时可保留最后一帧，恢复时要有可用新画面再接收输入。遇到锁屏、撤权和身份变化时优先保护画面。仅熄屏不等于用户锁屏。Mac 的自动启动选项是当前用户登录项 | [保留画面 · Remote.swift:456–492](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/Remote.swift#L456-L492) · [恢复 · Remote.swift:2351–2372](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/Remote.swift#L2351-L2372) · [登录项 · MacMenuBar.swift:6–64](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/MacMenuBar.swift#L6-L64) |

iPad 切去其他应用后，Handy 不保证能在后台读取其他应用复制的内容。回前台时的自动同步不应自行发出粘贴键。在 Mac 本机直接按 ⌘V 的跨应用场景可以单独按 [Apple 通用剪贴板](https://support.apple.com/zh-cn/102430) 核验。不能把此结果当成 Handy 远程粘贴测试。

## 跨平台复刻约束与平台实现映射

Android 以补丁内的 Java 类为定位点，行号均相对于固定版本的 `patches/android.patch`。先复用现有状态机、资源与输入队列。Windows 用自己的窗口、焦点、缩放、鼠标和系统菜单实现同一目标。下表按待核对任务划分。

| 平台与现状证据 | 下一步 | 可核验结果 |
|---|---|---|
| Android [HandyUi · android.patch:32982–33046](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L32982-L33046) · [HomeLayout · android.patch:33381–33441](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L33381-L33441) | 沿用资源颜色和原生布局。按实际可用尺寸做设备双栏与列表详情。缩放时稳定选中身份 | 横竖屏切换、开键盘、长设备名、大字、添加与返回均不丢选择。文件指向当前电脑 |
| Android [TabletSessionTools · android.patch:29333–29380](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29333-L29380) · [吸附 · android.patch:29637–29691](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29637-L29691) · [OfficeToolbar · android.patch:21981–22013](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L21981-L22013) | 已有分组、吸附与独立断开。对照手机和大屏两种实现，统一侧栏层次、移除旋转教学项、让信号组透出底层文字 | 上、左、下三边可达。右把手移动后仍居中展开。小屏最后一项可点，拖动不触发点按 |
| Android [InputDock · android.patch:11936–11962](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L11936-L11962) · [收起与重排 · android.patch:12382–12408](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L12382-L12408) · [DesktopKeyboard · android.patch:5851–5877](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L5851-L5877) | 复用输入法挂载和保留栏逻辑。功能栏折叠复用同一画面矩形。按被控系统区分配列、键帽、扩展和快捷键草稿 | 四种尺寸连续折叠后图像位置稳定。名称框失焦仍能选键。两次添加后保存，重开仍在。104 无多余扩展 |
| Android [拖拽反馈 · android.patch:7840–7874](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L7840-L7874) · [TrackpadInput · android.patch:29988–30030](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29988-L30030) · [输入队列 · android.patch:21074–21127](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L21074-L21127) | 复用拖拽提示与带余量滚动。按 A-052 量化慢滚、反转、停手和取消。保持已有顺序和松键语义 | 可区分事件尚未产生、主机控件等待整格及画面未刷新。拖拽取消后不误点击 |
| Android [剪贴板管理 · android.patch:3520–3567](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L3520-L3567) | 逐项区分显式粘贴、前台自动同步、返回后同步和远端粘贴。遵从 Android 的系统授权及机主允许范围 | 跨应用回到目标时不写入另一台电脑。自动同步只更新剪贴板，不伪造粘贴键。断开与拒绝后停止 |
| Windows [设备页 · devices_ui.py:191–235](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/windows/devices_ui.py#L191-L235) · [启动与文件 · devices_ui.py:497–546](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/windows/devices_ui.py#L497-L546) · [标签切换 · session_tabs.py:108–164](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/windows/session_tabs.py#L108-L164) | 切换电脑与连接分开。入口显示具体目标，保留键盘导航、原生快捷键和登录启动的系统边界 | 已配对可直接重连。切换标签后焦点归新桌面，后台暂停刷新，离线设备名称保持 |
| Windows [独占检查 · office_server.py:1271–1307](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/windows/office_server.py#L1271-L1307) · [会话范围 · office_server.py:1358–1386](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/windows/office_server.py#L1358-L1386) · [显示暂停 · office_server.py:365–403](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/windows/office_server.py#L365-L403) | 分开处理忙碌、临时访问和确实失效的配对。按 A-048、A-049 对齐文件、剪贴板和首帧前后回执 | 新配对、旧完整桌面、明确拒绝、临时连接、过期回执、主机撤权均可区分。不能把断开另一台桌面作为普通重试的隐含操作 |

### 验收与复现

1. 先走 [选择设备](handy-design-v2.html#list) → [详情](handy-design-v2.html#detail) → [过渡](handy-design-v2.html#loading) → [全屏](handy-design-v2.html#screen)。分别测试先画面、先授权、首次尺寸切换和取消。再走占用弹窗与前后台恢复。
2. 从 [功能栏](handy-design-v2.html#padbar) 开始。依次选择平板横、平板竖、手机竖、手机横，折叠并恢复。比对合成白底标尺、画面四角和箭头。输入名称后收起输入法，保留界面继续编辑。以 Windows 和 Mac 各测一次真实系统剪贴板与目标快捷键。
3. 分别用 [常用授权](handy-design-v2.html#approve) 和 [临时访问](handy-design-v2.html#guest) 对照主机展示范围。测试目录只使用合成文件。核对先文件、先桌面、只读、拒绝与撤权。隐私替代画面不能作为已经支持系统登录界面的证据。
4. Apple 端基线保留 iOS 与 iPadOS 15。回传平台、版本、界面编号、尺寸、是否通过和差异原因。测试材料不得带真实桌面、凭据、设备资料或剪贴板内容。功能和性能另按[联合验收口径](handy-reference-study.md)记录。
5. 本次离线验证覆盖 98 张图与可达入口、256 个热区的重叠与边界、四组功能栏的五种窗口宽高、目录、搜索、放大和自包含文件。Apple 实现测试还会核对实际图像矩形和触控层。[移动端回归 · UIKitLayoutCheck.swift:2830–2893](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/scripts/UIKitLayoutCheck.swift#L2830-L2893) · [桌面端回归 · MacEntryCheck.swift:3012–3164](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/scripts/MacEntryCheck.swift#L3012-L3164)。仍须单独检验 iPadOS 15 实机输入法和系统权限，不能由离屏结果代替。
6. 在[桌面动效](handy-design-v2.html#v80-live)快速展开、收起、再展开工具栏，点「画面」再换「鼠标」，关闭后点信号。展开和收起期间，不能把点击发到按钮背后的远端。面板关完应立即能操作原位置。放大后重复，检查新视频帧能直接替换，缩放和光标不跟随控件动画移动。最后在两台合成设备间切换，旧页面的输入回调应失效。普通和减弱动态效果分别验证。

Mac 可单独运行 `nice -n 19 python3 -IB scripts/check-mobile-layout.py --motion-only`。这个[移动端检查](../../scripts/touch-ui/MotionFixture.swift)通过隐藏的 Catalyst 窗口调用实际工具栏动作，以合成画面检查四种横竖屏尺寸的布局、命中区域、图层和动画开关。测试内注入两种动效偏好，不修改系统设置。它不测量真机屏幕上的动画帧率。

在仓库根目录依次执行下列命令。界面检查使用本机可解析的 `playwright-core` 与 Chromium，可用 `HANDY_CHROMIUM` 指定已安装的浏览器可执行文件。检查时离线启动独立无头浏览器，无需连接任何真实设备。

```sh
nice -n 19 python3 -B scripts/package-handy-design-v2.py
nice -n 19 node scripts/check-handy-design-v2.cjs build/Handy-Design-V2.html
nice -n 19 node scripts/check-handy-scroll-lab.cjs
```
