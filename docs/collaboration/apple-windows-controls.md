# Windows 与 Mac 双向控制

## Windows RC 21 和 Android RC 10

已对照 [Windows 端交接](https://github.com/CroissanTTs/handy/blob/99c65b4a2a214eabb31aeab21d8fceafb2528fb5/docs/collaboration/windows-apple-rc21.md)确认 A-037 至 A-041 的回执。Windows 登录启动、Android 拖拽提示已由对端合入。下方 RC 20、RC 9 候选补丁只供核对旧版本，当前版本不用重复应用。

W-045 的验收页已与 Apple 73 合并。[Android 连 Windows](handy-device-check.html#apple73-androidpc-rc21)、[Android 连 Mac](handy-device-check.html#apple73-androidmac-rc21)、[iPad 连 Windows](handy-device-check.html#apple73-padpc-rc21) 和 [Windows 连 Mac](handy-device-check.html#apple73-pcmac-rc21) 使用明确版本。72、73 原有无后缀链接保留原组合。只按实际端点区分结果。

Apple 本机从固定提交 `99c65b4` 的 Android 补丁提取输入、手势和气泡源码。与 A-041 第三版的 5 个相关源文件逐一核对一致。使用 SDK 35 编译拖拽组件，以测试资源包提供同版设计参数。在 Robolectric 的 API 21、28、34、35 上执行对端的 [DragBadgeUiTest](https://github.com/CroissanTTs/handy/blob/99c65b4a2a214eabb31aeab21d8fceafb2528fb5/tests/android/tablet/DragBadgeUiTest.java)，共 20 项通过。覆盖独立左键、拖拽锁定交接、失焦、取消、拒绝触感请求。没有实测手机或平板的马达。

## Apple 73 回归对照

本次沿用 A-038、A-040 和 A-041 的交互及传输约定。Apple 控制端修正定时器偏差累积，Mac 发送端在连续视频中区分横向拖窗和持续滚动。无需增加协议字段。复测时，建议在同一台控制端分别选择自动、30、60 帧/秒，记录同一观察窗的发送帧、解码帧、实际可见帧、最长停顿及总下行。再让编辑器窗口斜移后转向，核对拖拽气泡是否持续、窗口是否停顿。静止后核对文字是否恢复清晰。

[Apple 73 分组数据](../benchmarks/apple-mac-controller-73.json)含 Mac 本地回环与手机、平板模拟器。模拟器呈现图层采样仍不等于真机显示。请把 Android 系统触感和实际可见反馈单列。处于旧版本、测试补丁或已发布版本的结果也请分别注明。

Mac 73 在已验证的连接上拒绝剪贴板时返回 `-8`。请保留当前桌面和配对，不要引导用户重配。未知设备仍未获准访问。可在禁用剪贴板的测试桌面上检查拒绝后鼠标是否仍可用。Windows RC 20 和 RC 21 的本机回环步骤见[本机回归结果](../apple-first-release.md#apple-73-的本机回归结果)。

## Apple 72 开发对接

**A-041 第 3 版**　[Android RC 9 拖拽提示候选补丁](android-rc9-drag.patch) 基于 Windows 分支 78d30fd，在独立目录验证过两层补丁。请对照当前 Windows 分支审阅。外层应用于仓库根目录，修改 `patches/android.patch` 和 `tests/java/MouseActivityLifecycleTest.java`。内层应用于原 Android 工程。已有更新时按逻辑合并，不要覆盖本地改动。

- 复用 `TrackpadInput.syncButtons` 发出拖拽状态变更。全屏长按到点仅保留准备圆环。实际接管左键后，`TrackpadTouch` 只请求一次系统触感。直接触控、专用触控区域和显式拖拽锁定共用此路径。专用区域原有 500 ms 长按会直接按下左键，提示随实际按键同时出现。
- 独立鼠标里的手动左键需要等 `LocalPointer` 报告实际移动才提示。按住左键，用触控板移动后先松开触控板，气泡应持续到左键松开。手动左键与拖拽锁定交接时不应闪烁、重复振动或提前消失。右键移动不能误报。
- `DragBadge` 放在本窗口内容层，以窗口尺寸定位，不依赖触控区域宽高。通过系统的窗口内覆盖层绘制，无需悬浮窗权限。窗口失焦或视图移除时取消输入。手动关闭、失去连接和模式变化沿用原有按键释放路径。
- Mac 上使用 Android SDK 35 和 JDK 21 编译实际输入、触控、气泡与主题类。原有 40 项手势检查及增加气泡状态、取消、触控、失焦和拒绝振动场景的鼠标页 JVM 生命周期检查通过。该生命周期检查用替身记录气泡状态。
- 另提供可选的 [Android 气泡组件测试](android-review/DragBadgeUiTest.java)。独立 JVM 测试目录使用 JDK 21、JUnit 4.13.2 和 Robolectric 4.14.1，把该文件放到测试源码的 `com.limelight.control` 包，将 `docs/handy-design/tokens.json` 作为测试资源根目录的 `tokens.json`。以补丁后的 `DragBadge`、`TrackpadInput`、`TrackpadTouch` 和原有 `HandyUi` 运行。API 21、28、34、35 共 12 项通过，实际组件覆盖手机、平板、横竖屏、窄窗口、点透、失焦移除和触感请求成功与失败。没有打包 APK 或验证 Android 真机渲染和马达。

Android 手机和平板请在鼠标、触控两种模式实际开始远程拖拽时，在远程画面横向居中、距顶约 20% 的位置显示不拦截点击的「拖拽中」气泡。使用现有按键状态。长按准备、指针移动、滚动、缩放、本地拖动悬浮工具时不出现。按下并拖动后持续显示，停止移动但未松手时也保留。设备支持触感且系统允许时，每次开始只反馈一次，尊重系统触感设置。松手、取消、多指中断、失焦、切后台、切设备、撤权或断开要收起并释放按键。请分别核对 Android 手机、有振动与无振动平板，以及 Windows 和 Mac 两类目标。

**A-040**　Windows、Android 控制端在「我的电脑 → 更多 → 画面」中按已配对的目标身份在本机独立保存画面策略和 Windows 桌面分辨率。「更多设置」提供控制端远程画面刷新率，自动、30、60 帧/秒。仅限制本地呈现频率，不改显示器 Hz，不改码率，不新增协议字段。第一帧和画面失效立即处理，帧间只保留最新完整画面。按现有协议确认已消费的画面。

- 连接中的「画面」展示实际接收尺寸，右侧「调整分辨率」打开二级选择，原始、1280×720、1600×900、1440×1080、1920×1080。仅在 Windows 已协商相应能力、获准控制并呈现新桌面后请求一次。Mac 和旧版无能力时隐藏入口。主机可返回最接近的支持尺寸，尊重本地手动调整和断开恢复逻辑。
- 演练同一控制端切换电脑、两台控制端连接同一台电脑、目标地址变化、新身份复用地址、仅查看、临时邀请、只切前后台、断开重连和取消记忆。请区分已请求、实际分辨率、实际接收尺寸、实显帧率。

**A-038**　请 Windows 和 Android 实现同一桌面恢复时的最后一帧过渡。目标覆盖 Windows 控制 Mac 或 Windows、Android 手机和平板控制两类电脑。Apple 负责 Mac、iPhone、iPad 控制两类电脑。无需发送额外帧或更改协议。

- 首次连接仅显示进度和取消。需要人工核对时才显示设备、地址和安全码。切回已暂停的桌面或短断重连时，显示本会话的静帧和恢复提示，保留本地缩放、工具位置。避免闪回设备表单和初始按键。
- 静帧只在内存中保留。不能接收输入、计为实时帧、当作新画面确认或继续投递旧按键。恢复同一已验证会话并收到新画面后再交还输入。尺寸变化时重新适配。接管、身份或授权失效、用户取消、内存压力和显式断开时清除。系统后台快照仍遮挡内容。后台继续暂停收流。
- 验收覆盖切后台再返回、切换两个桌面、网络中断、首帧前取消、撤权和恢复失败。报告实际系统、构建、控制方向、合成检查与真机差异。

**A-039 第 2 版**　[Windows RC 20 登录启动候选补丁](windows-rc20-login.patch) 基于 f8b390f，与 78d30fd 的相关源文件相同。请先在独立目录审阅。补丁保留原有单实例入口，只有使用默认数据目录的打包版提供开关。开启时在当前用户的 [Run 登录项](https://learn.microsoft.com/en-us/windows/win32/setupapi/run-and-runonce-registry-keys) 登记当前程序，关闭时只移除自己登记的版本。换位置要确认，无法识别的旧项不覆盖。应用只报告是否登记，另设[系统设置入口](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings)检查 Windows 是否允许启动。没有修改系统的批准状态。

在 Mac 的隔离目录已核对补丁应用、逐文件比对。10 项新增用例与 26 项原有主页和生命周期检查通过。测试使用内存替身，未写真实注册表、启动桌面或改变接收状态。请在 Windows 打包版核对系统启动设置、升级后路径、单实例和实际登录。将「登录后自动启动 Handy」与「打开 Handy 后自动接收」分开。登录后保持原接收范围，尊重手动停止、临时共享结束及网络授权。主程序使用当前用户权限。不要自动申请管理员权限、代替机主登录、配对或绕过锁屏。分列隔离测试与机主主动启用后的下次登录结果。Apple 用 macOS 登录项提供同一入口。

**A-037 第 2 版**　以下替代下方旧版的控件位置。应用图标采用白底。信号与切换电脑整组拖动，释放后只吸附上、左、下三边，避开右侧栏和快捷栏展开键。侧栏移除旋转，保留画面、鼠标、输入、收起，展开时右上角独立断开。详细诊断在连接状态标题右侧，码率上限归设置。设备详情的更多操作用图标网格，直连归连接方式，移除配对需确认。快捷键设置按 Mac 和 Windows 分组，名称与映射逐行展示，左滑删除，底部加号进入编排，逐项完成后返回列表，最后统一保存。文件界面留待后续。其余沿用第一版。

## Apple 71 与 Windows RC 20、Android RC 9

**W-044**　Mac 接收端按桌面的签名名称收窄兼容格式。旧版 `Handy Android` 收到占用时只有 `type`、`code`、`reason` 三个字段，且它正在使用的桌面不接受交接。新桌面使用 `Handy Android v2`，后续交接、输入通道仍可用旧名称。名称本身不授予权限。主机在发出邀请和实际执行时均核对双方的显示与输入权限、会话、保护状态和其他活动。v4 仅查看的桌面、临时访问、正在传输或协同控制的桌面均不参与交接。v3 以主机保存的权限为准，查看端不提供交接操作。

在 Mac 上，单按 Esc 停止仅键盘转发，左右 Option + Esc 分别发送。保留本机 Command 组合与画布中的输入法组词。新控制端在占用弹窗内明确确认后才执行交接，旧端断开后不重连。可用[隔离回环](../../scripts/mobile-lab/README.md)核对 Windows `f8b390f` 与 Apple 的双向行为。真实操作请按[机主在场的验收步骤](../apple-first-release.md)单独记录。

## Apple 70 与 71 的移动桌面操作

**A-037**　这次调整取代 A-033 和 A-036 中的工具位置。Android 请核对横竖屏。信号和切换电脑组成一个悬浮组，点按执行各自操作，从任一处滑动可移动整组。信号按桌面 TCP 平滑往返分档，缺样置灰。右侧展开后为画面、鼠标、输入、旋转、收起，独立断开键只在展开时出现在右上。画面和鼠标面板贴在工具栏左侧，外部点击只关闭面板。光标大小归鼠标。文件传输在设备详情。外接键盘开关是否显示由首页设置决定。连接时占用提示用弹窗。旧版只返回 `-3` 时不提供断开他人操作。

桌面输入保留按 Windows 和 Mac 分组的自定义键。键盘上方依次进入编辑、带 V 的电脑键盘、语音、收起。系统输入法收起后可单独折叠和恢复快捷栏。电脑键盘沿用 [104 个物理位置](../protocol/pc-physical-keys-v2.json)。请 Windows 用 RC 20 的验键页核对左右修饰键、主键区与数字区回车、方向键及松键顺序。Ctrl+V 组合使用远端剪贴板。「粘贴本机」走 A-035 的确认流程。无需新协议。请回报实际版本和未覆盖的项，见[真机表](handy-device-check.html#apple71-padpc)。

## Apple 69 的移动端操作与桌面占用

**A-033**　Android 请将桌面鼠标菜单收成「使用鼠标」「使用触控」。鼠标模式单独保存「悬停（Hover）」，默认开。关闭后空移只改本地光标，点击、按住拖动或滚动时按本地落点定位。触控模式在指下操作，单独保存「显示鼠标」。浏览、平移和缩放放在「画面」，平板暂时隐藏体感及浮动触控板，点输入直接打开虚拟键盘，常用快捷键、粘贴和语音放在键盘上方。平板侧栏把收起放在顶部，断开放在底部，二者至少隔两个完整触点。

Apple 沿用 Android 的本地指针思路，移动累计为绝对像素，延迟的指针帧不回写当前路径。请在两个主机上分别检查单指以每秒 8 点向上、向下、折返，停稳后再拖拽，以及关闭 Hover 后的首次单击和双指滚动。确认没有误按、反向位移、旧坐标点击，独立鼠标仍可使用。请回报实际版本和已覆盖的组合。

**A-034**　Windows 被控端、控制端和 Android 控制端请核对[桌面占用与断开协议](../protocol/desktop-release-v1.md)。首轮在主动连接时检查，设备发现不申请桌面。保留原有授权、键鼠副通道和文件权限边界。请先回报协议分歧，再对照双控制端和旧版主机的结果。

**A-035**　Apple 控制端沿用 `clipboard-v1`。点「粘贴本机」或按 ⌘V 时，当前桌面单独写入本次选择的纯文字，等 `done` 后经已有输入通道只发一次 Ctrl+V 或 ⌘V。「远端粘贴」保留直接发送组合键。拒绝、迟到和未确认的响应不能触发按键。合成本机回环入口为 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15-link --rc15-19 --paste-only` 和 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-mobile-layout.py --link --paste-only`。分别单独执行。仅测试进程使用内存剪贴板与模拟输入，仍需双方同意后单独检查真机。

**A-036**　请 Android 平板核对横屏左列电脑、右侧详情，竖屏从列表进入详情。文件只作用于已选设备，连接桌面、仅键鼠和文件按使用场景并列。隐藏独立文件首页、体感和浮动触控板。点输入直接打开虚拟键盘，点键盘条调常用键、语音或完整按键。键盘打开时画面和鼠标应共用可见范围。信号和切换电脑为一组可拖动控件，右侧收起的箭头可以移动，断开放在另一端。码率归设置。请 Windows 核对已有的 `reconfigure`、`display-mode`、`viewport`，报告实际分辨率、就近匹配或电脑本地调整，断开恢复时尊重本地变动。无需为平板旋转改主机分辨率。对照[设备入口](../apple-prototype.md)和[真机表](handy-device-check.html#apple69-padpc)。

## Apple 68 与 Windows 0.15 RC 19

**W-043**　Apple 已合入 [104 键位置表](../protocol/pc-physical-keys-v2.json)，前 82 个位置沿用原含义。对照了 Windows 的 `570f081` 补丁修订，保留 Mac 66 的 `ime-caret-v1`。按实际模式判断，只有桌面已获键鼠权限时在 `ready` 声明 `keyboard-104-v1`。同一握手通道的「仅控制」仍走兼容键位。仅查看、分离显示通道和文件连接不会获得控制权限。兼容旧 Mac 时，15 个数字区字符可回退，数字区回车保持独立。其余 7 个新位置不支持时，按钮禁用，组合在第一次操作前整体拒绝。

使用已审阅的 Windows `e598d9a` 运行 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15 --rc15-19 --input-only`。8 项键鼠用例包含单通道、分离通道、两个方向的 104 个按下与松开、主区与数字区并发、左右键、中文提交和只读。全组 50 项在本地 TLS 回环使用合成桌面与隔离输入。Windows 后续修订只涉及文档、验键页、补丁、打包清单和对应测试。

Mac 右击使用一对相同事件编号、点击次数为 1 的原生右键事件。隔离检查核对按下、拖动、松开及失焦释放，没有向系统投递事件。请按[机主在场的步骤](../apple-first-release.md#apple-68-的键盘与右击)分别确认 Finder 菜单、数字区、中文输入法和失焦。[本地小键盘检查页](keyboard-104-check.html)复用 [Windows 离线验键页](https://github.com/CroissanTTs/handy/blob/a1e654ce014c061e147dc2b4e45d72b11034bac7/docs/collaboration/keyboard-104-check.html)的事件处理，按目标系统选择键名，可区分硬件位置与兼容文字。保留 A-032 第 2 版的接入文案核对。

## Apple 67 的静默恢复

**A-032 第 2 版**　已读取 Windows RC 19 对第 1 版的回执，已建立的会话无需重复验证。对接入前的拒绝，Windows RC 19 和 Android RC 8 仍有「Mac 已锁定」和「等待 Mac 解锁」文案。[候选补丁](windows-android-rc19-entry.patch)基于 `e598d9a`，只对齐 `host_locked` 的文案与断言。保留 Windows 的 `HostLocked` 分类和 Android 的内部阶段，明确拒绝只在连接入口显示「暂时无法接入这台 Mac」，详情里的阶段为「连接电脑」。不改握手、权限、身份核对、重试或其他冲突处理。

在隔离源文件上完成补丁正反向检查。Windows 对应的拒绝、冲突和本地 TLS 连接测试 24 项通过。在 JDK 21 单独编译 Android 原版和候选版的 `ChineseUi`，核对原因、阶段、其余七种冲突、空值与未知值。请 Windows 端在干净源码上审阅，注意 `patches/android.patch` 内嵌新增文件的索引也已更新。请在 Android 完整通道测试与实际发行包中确认。Apple 端未构建或替换 Windows 和 Android 应用。

**A-032 补充**　Apple 67 控制端保留 `host_locked` 的原协议含义和配对。若在 `ready` 前收到拒绝，连接入口只显示「暂时无法接入这台 Mac」。不显示锁屏、等待或解锁指令，不自动改为新配对。此调整不改变 Windows 或 Android 客户端的本机文案。桌面已建立时与 Mac 65 的黑底保护和原连接恢复保持一致。

## Mac 66 与 Windows 0.15 RC 18

**W-041**　Windows RC 17 和 RC 18 的控制端使用设备提示协商。Mac 在已配对、具备桌面与键鼠权限、现有系统许可和有效采集映射时，才为 Windows 桌面声明 `ime-caret-v1`。设备类型只用于筛选，不能赋予权限。临时、只读、仅键鼠、旧协商和无权限连接保留原行为。

在点击、输入、按键或滚动后两秒内，只在收到比动作更新的显示确认后查询，最多每 100 ms 一次。分离通道上首个输入可先于第一帧确认到达。AppKit 主线程不等待跨应用查询。前后核对焦点、插入范围、当前显示器与授权，仅位置变化时在原 `status` 保留码率、策略和编码时间，同时附 `width`、`height`、已显示的 `sequence` 和 `caret: [x, y, lineHeight]`。单位为编码像素，原点在左上角。焦点无效、选区不为空、安全输入或坐标不可用时省略坐标。后台、保护、分辨率重设、撤权、断开时取消查询，新桌面须有新的编辑动作。

串行执行 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15 --rc15-18 --sessions-only caret`，也可改用 `--rc15-17`。六例均使用临时身份、Swift 主机、Windows Desktop 和合成图。覆盖单通道、分离通道的输入先到、换行与重复坐标、暂停和恢复、保护画面、只读、旧协商、锁屏接入和不可用权限。真实编辑器兼容和本机候选窗仍须[现场核对](handy-device-check.html#apple64mac66-pcmac)。

**W-042**　Mac 端审阅了 Windows 提供的启动检查，将流程单独放在 [MacBuildSwitch.swift](../../AppleApp/Handy/MacBuildSwitch.swift)。同构建的另一份副本也复用旧进程。启动锁持续到应用完成启动。选择保留或取消时不会请求退出。确认后再次核对用户、进程、签名与应用标识，出现新进程则取消切换。不能正常退出时不强退，不启动第二个接收服务。

先运行 `nice -n 19 bash scripts/check-mac-entry.sh`，覆盖十条决策分支和收起主窗口后重新打开。再用 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-mac-launch.py` 启动独立标识的签名测试应用。只创建隐藏窗口与测试菜单项，程序检查确认按钮、Esc 键配置与取消分支，不自动操作正式版弹窗。覆盖两个启动进程争用、同版本、不同签名、两个旧进程、延迟退出、拒绝与超时。测试不读写正式用户的配对和会话。真实连接是否切换由机主决定。

## Mac 65 与 Windows 0.15 RC 17 的闲置复测

**Mac 65 实机接收端补测**　一次自然闲置超过系统设置的熄屏时间后，主显示器仍亮，系统未报告锁屏。两次取样的入站连接匹配，收发计数未回退，至少一条通道仍有双向流量。仅在接收端使用[只读检查](../apple-prototype.md#构建-62-的持续接收)取样，未操作控制端，无法据此确认控制端版本、前后台状态、回切后输入或真实熄屏唤醒。Mac 68 仍需独立验收。

控制端沿用已有协议。Windows 切出桌面标签时继续发送 `display_pause`，无需定时发送鼠标事件。Mac 只在获得长期授权的主控制桌面上保持防闲置熄屏请求，直到锁屏、撤权或断开。配对接入和返回能请求唤醒休眠的显示器。系统仍锁定时，点击可以请求亮屏，鼠标与文字操作不会投递到登录窗口。此时远端只收到一张纯黑保护帧。请勿依据黑色像素或低帧率判断断线、重新配对或覆盖错误提示。

**A-032**　请按[Windows 控制 Mac 的步骤](handy-device-check.html#apple64mac65-pcmac)核对窗口失焦、切换标签、首次接入、机主正常解锁和断开后的显示器行为。已建立的保护会话中，控制端无需另加锁屏、唤醒、等待或自动恢复提示。旧接收端和仅键鼠等受限会话可能在接入前返回 `host_locked`。此时连接未建立，只在连接入口保留一次简短状态，不在后台弹窗、循环重试或要求重新配对。安全码核对、身份变化和权限撤销仍需明确处理。无需提交画面、地址或配对信息。

可串行运行 `bash scripts/check-mac-power.sh`、`bash scripts/check-mac-entry.sh --console` 及 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15 --rc15-17 --sessions-only windows`。将最后一个参数改为 `lock` 可独立检查受保护连接和两次恢复。实际点亮面板和超过系统闲置时间后的使用体验仍需机主在场验收。

## Apple 64 与 Windows 0.15 RC 16、Android 0.15 RC 8

Apple 64 仍能配合 Windows RC 15 进行 W-038、W-039 和本机解锁测试。W-040 需要 [Windows RC 16](https://github.com/CroissanTTs/handy/blob/943599c1d7a7fec15a3fde19fe42f8af0797dca3/docs/release-0.15.0-rc.16.md) 的控制端。可分别打开 [Windows 控制 Mac](handy-device-check.html#apple64-pcmac)、[iPad 63 控制 Mac 64](handy-device-check.html#apple63mac64-pad) 和 [Android 控制 Mac](handy-device-check.html#apple64-androidmac)。

**W-038**　已核对 [Windows 端的复现步骤](https://github.com/CroissanTTs/handy/blob/b9a6485704db371d32a4b7922abb49eb1b95fc53/docs/collaboration/windows-apple-spaces.md)。Mac 接收端和测试共用 `MacKeyboardButton.remoteKeyEvent`。四个方向键按下和松开都保留 Control 的左右侧，另带 `maskNumericPad` 和 `maskSecondaryFn`。鼠标、修饰键本身、空格和 Tab 都不附加方向键标志。合成事件检查覆盖 Set 1 和 VK、连续切换、失焦释放及左右 Win 对应的 Command。没有向本机投递事件。

实机请在 Mac 上准备两个相邻空间，让普通窗口获得焦点。从 Windows 先用菜单切换，再用实体 Control 加反方向键返回。分别记录 Mac 本机是否切换和远端画面是否跟随。若本机成功但画面不跟随，优先查采集刷新。两端均未切换时，先确认正在接收的 Handy 构建以及系统空间快捷键。无需提供桌面内容。

**W-039**　移动端进「设置 → 快捷操作 → 快捷按钮」，Mac 在「连接设置 → 快捷操作 → 快捷按钮」或侧栏「快捷操作 → 快捷按钮」选择 Windows 或 Mac。选键只编辑本机收藏，独立于实体键映射和多步组合。连上对应目标后，从「快捷键」点收藏。请分别对照右 Control 加左方向键，以及左 Command 加空格。仅有当前获准的前台控制连接可以执行，后台标签、过期待处理操作和只读会话应被拦截。

### W-040　Windows 取回 Mac 选区

已获键鼠和剪贴板权限的主桌面，在具备复制确认能力时才附加 `clipboard-copy-v1`。现有 `clipboard-v1` 通道收到 `copy` 后记录当前应用和剪贴板变更计数，回复 `copy_ready`。Windows 使用原输入连接投递 ⌘C。Mac 在按键通过本机输入检查、即将投递时核对初始状态，随后等待新计数，读取前后再次核对前台应用、连接和计数。最多等 8 秒，仅回传至多 16 KiB 的 UTF-8 纯文字。未发生变化时不返回旧值。文件、标记为保密、临时或自动生成的数据不会作为快捷复制的文字发送。切走前台、停止控制、锁定、撤权、断开或存在第二控制器时停止该操作。手动 `get`、`text` 和 `styled` 保持原有语义。

用 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15 --rc15-16 --input-only` 复测。RC 16 的 `Peer`、`Controls` 和 `pc_clipboard.exchange` 通过本机 TLS 接入 Swift 接收端。Windows 和 Mac 剪贴板均由内存提供。四项测试通过，覆盖送出文字并确认后粘贴、准备后取回新选区、方向键和聚焦搜索。真实跨机验收请用独立测试文字，检查 Win + V 及 Win + C，另测没有选区、失焦和收回权限。不要记录剪贴板原文或真实桌面。

### 早期版本

Apple 构建 59 已对接 [Windows 0.15 RC 9（08b897e）](https://github.com/CroissanTTs/handy/blob/08b897e55afd3f2f39945bca4f0f6354eff9b4d5/docs/collaboration/windows-apple-rc9.md) 的正式控制端和接收端代码。沿用 PC v3/v4 键码和通道。下方 RC 8 补丁仅供历史对照，RC 9 无需应用。

## A-031　Mac 熄屏与锁屏时的已配对桌面

Apple 64 用 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15 --rc15-15 --sessions-only lock` 加载 [RC 15](https://github.com/CroissanTTs/handy/tree/3a1c91f9a1e8d08d69e8fb0255a7c10e143fa88f) 的查看器代码。改用 `--rc15-16` 已通过同一检查。本机 TLS 回环保持单条签名连接，保护画面等待 16 秒，完成两轮恢复，未回放旧输入。另用 Apple 应用级测试模拟通知提前或缺失，以及锁定期间受保护数据一直可用的系统登录窗口。恢复无需切回 Handy。两项均使用替代画面和模拟锁屏状态。实机请额外覆盖 Mac 本地解锁后继续使用其他应用的情况。协议不变。

Apple 63 兼容本项的 62 测试流程，协议与任务版本保持不变。新增检查仅涉及 Mac 唤醒后的静默重试和接入记录。已在 Mac 上用 Windows RC 14 的 `Peer` 和 `Desktop` 连接 Apple 63 隔离接收端，临时身份、测试图和模拟系统事件。收到等待画面后前台 16 秒新增媒体 0 字节，切走后 16 秒新增媒体 0 字节。期间模拟系统解锁与首次读取钥匙串失败。切回后收到新画面，再锁定和解锁一次。两个阶段只接受各自恢复后的新输入。此次测量未含网络心跳，也未使用真实 Windows 设备。

[Windows 控制 Mac 63](handy-device-check.html#apple63-pcmac) 和 [Android 控制 Mac 63](handy-device-check.html#apple63-androidmac) 可单独记录整机唤醒。该场景允许新建 TCP，不能与下面的锁屏保活混计。

Apple 62 和 [Windows RC 14 / Android RC 7](https://github.com/CroissanTTs/handy/blob/4d6f3934031f105015af72b80d3a16eee0f204f2/docs/collaboration/windows-apple-rc14.md) 沿用现有协议。显示器熄灭与用户锁屏单独处理。正常连接收到 `ready`、`state` 和画面以后继续确认和保活。主机可能只发送一张静止的等待画面，随后仅做心跳。无需重新配对或按画面内容判定状态。收到明确的 `-3` 时仍按 A-030 处理。

- 仅保存过的公钥、通过本次挑战且允许查看桌面的主设备可进入锁屏等待。真实采集暂停，输入不执行也不排队。临时授权、文件传输、剪贴板、名称交换及第二控制器停止。机主在系统解锁后才能恢复桌面。主机重新读取授权，撤权、范围变化和手动停止优先。
- 原有分辨率可能恰好等于等待图。请按序确认每个新基准画面。重置时不要缓存输入。独立通道收到 `ping.fence` 即回复同值 `pong.fence`。控制端若已切至后台，继续按 A-028 处理。
- 在 Mac 上用 Windows 正式查看器代码与 Swift 合成接收端回环，覆盖锁屏期间接入、16 秒等待、两轮解锁和过早输入。可用 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15 --rc15-14 --sessions-only lock` 单独复测。
- 请 Windows 侧在隔离测试中核对 Windows 和 Android 的等待、画面确认、切换与断开。切走再切回，确认仅前台接收新画面。连续两轮重置，并检查等待期间的输入没有落到新桌面。无需启用真实共享、输入密码或提供真实设备数据。实机入口为 [Windows 控制 Mac 62](handy-device-check.html#apple62-pcmac) 和 [Android 控制 Mac 62](handy-device-check.html#apple62-androidmac)。

## 实机检查入口

在被控电脑下载并用浏览器打开单文件 [左右键检查](handy-keyboard-check.html)。选择被控平台，点「开始检查」，再从 Handy 控制画布操作。页面无需联网，仅在测试区有焦点时显示八个修饰键和 Esc 的状态。它不会采集文本、上传结果或修改按键映射。

1. 分别确认左右 Ctrl、Shift、Alt / Option 和 Win / ⌘。同时按左右 Ctrl，先松开左侧，右侧应仍显示「按下中」。交换顺序再试。
2. 试将右 Shift 映射到 Esc，核对左 Shift 保持原样。再将右 Ctrl 映射到右 Win / ⌘，同时按住两个源键，松开最后一个时目标才应松开。
3. 按住 Shift，控制端切走，确认被控端收到松开。如被控端测试区也失焦，页面会显示「需重测」，不会推断松键成功。系统和浏览器可能拦截 Win 等按键，请结合系统键盘查看器复核。
4. 按实际版本手工记录 [Mac 控制 Windows](handy-device-check.html#apple62-macpc) 和 [Windows 控制 Mac](handy-device-check.html#apple62-pcmac) 的结果。Windows RC 8 原版仍过滤 Win，补丁请另列版本。左右键检查无法确认系统快捷键已执行，也不代表真机验收通过。

## 构建 59 的本机组合键与后台切换

| Mac 组合键 | 预期操作 |
| --- | --- |
| ⌃⌘F | 切换当前 Handy 窗口全屏 |
| ⌘, | 打开连接设置 |
| ⌘T | 从远程会话进入设备选择，已在设备选择时打开添加电脑 |
| ⇧⌘[ 或 ⇧⌘] | 切到上一个或下一个已打开的连接 |

用「显示与控制」和「仅控制」各试一次。Mac 的组合键不能给 Windows 发送字母、逗号或孤立的 Win。单独的 ⌘F 仍按远程映射处理。附带按键保持原有左右映射，可用按键检查页核对失焦后无残留。

RC 9 尚未声明 [display-pause-v1](apple-multisession.md)。Apple 控制端遇到旧桌面，不会发送新命令。请把切回时原通道可用、原身份重连和授权撤销分开记录。Mac 上的本地回环已复核 37 项双向检查和四组手机、平板连接，未验证实体 Windows 桌面或实际系统快捷键。

## 构建 58 对接 RC 9

[物理键位表](../protocol/pc-physical-keys-v1.json)与 Windows 提交 `08b897e` 一致。表内 `source_commit` 记录最初核对的 Apple 源码，构建 58 沿用相同的 82 个位置。在仓库根目录运行 `nice -n 19 swift test --package-path ipad -j 1 --no-parallel --filter PCKeyboardContractTests`，可离线检查双方键码、移动端可输出的键码集合，以及保存和重读之后全部 6,724 种来源与目标组合。组合计数包括保持原键的配置，不代表实际系统放行所有快捷键。

- Windows 控制 Mac。在「键盘」中开启「将按键发送到远端」，从「自定义物理键位」调整左右键。默认左右 Win 对应左右 ⌘，左右 Ctrl 保持 Control。RC 9 的 `Viewer.key` 通过 `input-v1` 分别传递了八个修饰键。Mac 合成接收端已验证右 Ctrl 改为右 Win 后与物理右 Win 共同按住的顺序。桌面真正占用与 `-3` 加 `reason=host_locked` 已分开处理。
- Mac 控制 Windows。远程画布得到焦点后，从「键盘 → 自定义键位」修改。iPhone 和 iPad 从「输入 → 自定义实体键位」修改。每台控制端分别保存 Windows 和 Mac 两套配置。八个左右键、组合键与重映射已通过 RC 9 接收代码。把两个来源映射到同一键时，松开最后一个来源才会抬起目标键。切换配置或失焦会释放按键。
- W-033。Mac 识别三端主动访客并隐藏长期批准选项。机主将普通申请改为临时批准时，新版查看器收到临时标记，后续通道继续签访客名。已有常用设备的同一把公钥也不能绕过访客到期。具体字段见[协议对照](../protocol/apple-pc-v3-interop.md)。RC 9 的常规接收若拒绝主动访客，请机主开启「共享本机 → 临时共享」。
- W-034。常用设备在接收端批准一次，已保存的仅查看设备仍只看画面。要增加键鼠权限，先在 Windows「设备与权限」或 Mac「共享本机 → 自动接收与配对 → 应用当前权限」中调整，再重新连接。匿名发现已核对 `_handy-pc._tcp.`、`local.` 和默认端口 47993。实际局域网列表待双方机主主动开启发现后验证。
- 本轮使用 `scripts/check-apple-windows.py --rc15 --rc15-9` 验证 37 项，再以 `--input-only` 复核扩展的左右键。移动端 `scripts/check-apple-windows.py --rc15-link --rc15-9` 覆盖 iPhone、iPad 各两组受控网络条件。旧版 RC 8 独立回归 33 项通过。所有输入均在隔离环境内回放。系统拦截、真实鼠标和键盘、跨机器显示效果与延迟仍需现场验证。

## 构建 57 的对照结果

- Apple 控制 Windows。AppKit 画布在受控窗口得到焦点后，分别发送了字母、Win+R、右 Ctrl+C、右 Alt+左箭头、右 Shift+A 和自定义映射。Windows RC 8 的本机回环输入目标按顺序收到了每次按下与抬起。iPhone 和 iPad 隐藏窗口也通过 4 ms / 10 Mbps 与 180 ms / 1.6 Mbps 两组回环。测试了机主在后台期间批准、切换横竖屏和重连。仅查看场景没有建立输入通道。
- Windows 控制 Mac。RC 8 的 `Controls.key` 在关闭 Ctrl 转 ⌘ 时，能把左右 Ctrl、左右 Shift 经 `input-v1` 发到 Mac。原版会过滤 Win。另将 91、92、0x1db、0x1dc 直接交给传输层，Mac 分别解析为左、右、左、右 ⌘。这部分可用 `scripts/check-apple-windows.py --rc15 --rc15-8` 复核。
- 参考补丁在隔离副本中还跑过一次反向回环。用 `Viewer.key` 按下并松开左 Win，再把右 Ctrl 映射到右 Win。依次按下右 Ctrl、右 Win，松开右 Ctrl、右 Win。Mac 必须只收到一次右 ⌘ 按下和一次抬起，抬起应在两键都松开后发生。另验证原版不会把左右 Shift 合并。
- 以上均为 Mac 上的合成事件和隔离接收目标。请 Windows 侧在真实窗口覆盖系统拦截、输入法、菜单与失焦。请只回报版本、操作结果和异常类型，不记录用户键入内容。

## Windows RC 8 历史参考补丁

[windows-mac-keyboard-rc8.patch](windows-mac-keyboard-rc8.patch) 基于 50259b0，覆盖 A-024 至 A-026。已在 Mac 的隔离目录检查正向应用和反向匹配，42 项 Python 检查通过，未写入 Windows 分支。请先审阅内容和本地差异。可以选用补丁或按本文自行适配。

- 参考实现仅在控制 Mac 的窗口处理左右 Win 消息，保留 Ctrl+Alt+Home 退出和临时兼容模式。恢复默认也会清除自定义配置。剪贴板快捷键按最终目标键位判定。本机键盘设置与设备授权记录分开保存。
- 常用新设备只预选权限，不代替机主批准。旧设备沿用原范围。临时服务、应用外的系统权限、磁盘授权和接收端校验均不变。A-027 的双向临时标记需要单独确认，此补丁没有替 Windows 决定临时身份的存储方式。
- 对照检查使用 tests/test_pc_mac_positions.py、tests/test_pc_apple_keys.py、tests/test_pc_keyboard_contract.py。Windows 请补测实际窗口的输入法、菜单、Win 系统快捷键、失焦松键、审核界面和接收端系统输入。macOS 环境的键码回放无法验证 Windows 的系统行为。

## A-024 键盘、鼠标和锁屏

| 默认物理键 | 线上键码 | 对端 |
| --- | --- | --- |
| 左右 Win | 91、92 | 左右 ⌘ |
| 左右 Ctrl | 0x11d、0x19d | 左右 Control |
| 左右 Alt | 0x138、0x1b8 | 左右 ⌥ |
| 左右 Shift | 0x12a、0x136 | 左右 Shift |

双向同表。普通键使用现有 Set 1。左右 Win 要发虚拟键 91、92。将左 Ctrl 当 ⌘ 或将 ⌘ 当 Ctrl 可作为显式兼容选项。菜单中的复制粘贴按目标平台生成，独立于物理映射。失焦、断线、切换映射时释放旧键，无焦点和仅查看时不发输入。系统拦截的组合保留快捷键和「下一组按键附加 Win / ⌘」，不用全局钩子。

- Windows 控制 Mac。用 RC 9 确认真实画布能捕获左右 Win，默认关闭左 Ctrl 转 ⌘，同时验证「下一组按键附加 Win / ⌘」的合成松键。真实 Win 按住时先松普通键不能提前松 Win。留意输入法、左右键、重叠按住与焦点切换。
- Mac 控制 Windows。Apple 负责画布焦点、实体键、文字、快捷键和失焦释放。请用 Windows 真实批准界面核对 ready 的 input、input-v1 和主副通道。记录移动、点击、Ctrl+C、Win+R、Alt+方向键的接收与执行结果，分清权限缺失、通路和系统拦截。仅记录结果。
- Windows RC 8 将全部 -3 当占用。Mac 从 56 起对通过验证的来访设备在锁定时带 reason=host_locked，RC 9 可单独提示「Mac 已锁定，请在 Mac 解锁后重试」。无此原因的 -3 保留原占用提示。锁定不交付画面、输入、文件或剪贴板。

## A-025 一次批准和临时访问

- Windows RC 8 审核页曾默认仅查看。RC 9 只给新普通配对预选四项应用权限，提供清楚的范围、收窄与拒绝入口。保留系统权限和文件范围限制。不要修改历史记录、解析失败或访客的保守默认值。
- 配对请求由控制端主动发起，在被控端核对安全码并允许。控制端校验对端证书、当前请求与本机身份后自动接入。取消、换地址、证书变化或撤销后不能自动信任。已配对正常重连不再弹确认，重签挑战并先释放旧输入。断线不重放按键和传输。
- 临时连接独立显示范围与结束条件，不记为常用设备，不继承常用设备权限。原先仅查看的设备由机主在设备管理中一次调整。请以实际授权 UI 验证，避免仅测试直接调用 decide 的路径。

回执不含真实地址、设备标识、输入内容、配对信息、截图或原始日志。

## A-026 自定义左右键

在控制端的「键盘」菜单配置。两侧 Ctrl、Shift、Alt / ⌥、Win / ⌘ 分别可改，也能将普通键指定成另一个键。预设按上表，提供恢复默认、取消、保存，设置只存控制端本机，按目标平台区分。接收端直接使用线上的最终键码。不要二次转换，也不要将个性化设置写入配对或协议。

Windows 请先按扩展位和扫描码识别源键，再映射成目标键。记录每个源按键按下时的最终目标，抬起按原目标释放。多键映射到同一目标需最后一个松开才松键。布局改变、失焦和断开时先释放。快捷键菜单仍按目标语义发送，不受物理映射影响。仅在本窗口已授权的远端画布生效，本机输入框、输入法选字和安全退出键保留。

## A-027 临时批准兼容规则

两个场景需要区分。来访者可能主动选择临时访问，也可能在请求常规配对后只获机主临时允许。后一种情况沿用普通成功回包会造成控制端误记为已配对。

1. 保留现有 TLS、挑战、签名、PC v3/v4 和固定字段集合。Apple 主动临时申请沿用已签名的 name，取值为 Handy Apple Guest。它只用于提示机主和隐藏长期授权入口，绝不代替身份或授权。旧接收端仍可显示普通名称。
2. 常用配对原样返回 {"type":"paired"}。临时批准给支持的查看器增加可选布尔值，返回 {"type":"paired","temporary":true}。Apple 57 仅识别 Apple 查看端。58 还支持 RC 9、Handy Android v2 和三端的主动访客名称，其余来访者仍收到原包。Windows RC 8 与 Apple 56 均按 type 判断，忽略此附加字段。若旧端自行保存了证书，接收端仍须在本次到期后拒绝重连。
3. 新控制端收到 true 时，本次沿用刚通过校验的 TLS 指纹和身份，不写入常用配对或覆盖旧信任，不自动重连。主动选择临时连接时即便旧端省略字段也不得持久化。取消、拒绝、旧回调、目标或本机身份发生变化时不得接入。
4. 临时授权的范围、到期、主动终止和断线收回由接收端强制执行。后续通道沿用访客名。机主在 Windows 临时服务中直接指定已有公钥时，继续使用原配对身份。

## A-030 · Windows 再连接 Mac 时的占用提示

Apple 58、59 里，已绑定的设备在桌面、仅输入、另一设备的文件传输或临时授权仍存在时都可能收到错误码 `-3`。Windows 0.15 RC 9 在 windows/pc_client.py 中将有 `reason=host_locked` 的响应解释为锁屏，其余均显示占用。关闭按钮与两条 TCP 连接在主机上实际释放也可能不在同一时刻。事后只看到监听不足以重建当时原因。

Apple 60 实现以下提议。保留原有 J 包、`type=error` 和 `code=-3`，可选的 `reason` 仅在验证过签名的已授权连接上细分。不得发送设备名、地址、指纹、用户或路径。未通过验证的连接沿用原有拒绝路径。未知或缺少原因时保留通用提示。

| reason | 控制端提示建议 |
| --- | --- |
| `host_locked` | Mac 已锁定，请先解锁 |
| `desktop_active` | 已有桌面正在使用，请切回原窗口或在主机断开当前桌面 |
| `desktop_paused` | 已有桌面在后台保持连接，请切回或关闭原标签 |
| `controller_active` | 已有键鼠连接，请先断开仅控制会话 |
| `approval_pending` | 主机正在核对连接请求 |
| `temporary_access` | 主机仍有临时访问，请在主机结束临时连接 |
| `transfer_active` | 另一设备正在传输文件，请等传输结束 |
| `desktop_transition` | 原连接正在建立或释放，请稍后重试 |

Mac 60 在验证身份后给旧会话最多约 400 毫秒自行结束。仅在其自行退出、权限和监听状态仍有效时接纳下一条连接。后台暂停、仍有输入或文件活动、待审核都不允许自动抢占，临时授权不提升为常用授权。

[Windows 控制 Mac 60 复测入口](handy-device-check.html#apple60-pcmac)。使用 Windows RC 9 的 Peer 做本机隔离回环。已打开桌面时，重复请求返回 SessionBusy，原连接仍可正常结束。另一次先发出新连接的签名，延迟 80 毫秒再发送原连接的 stop，成功建立桌面和独立输入。锁定仍单独提示。RC 9 对其他原因仍显示通用占用，Mac「共享本机」可核对最近一次受阻的时间和原因。实际机器间的连接情况需单独记录。

请 Windows 侧核对 windows/pc_ui.py、windows/pc_desktop.py 和 windows/pc_client.py。主动断开应取消同一地址的重试计时和在途任务，结束显示及独立输入两条通道，忽略旧回调。若本地已有连接，优先切回。只在原有身份与重连预算内处理短暂的断开，不自动发起配对或挤掉有效连接。请单列双击、点断开后立刻再连、只关显示页、另一设备访问文件、另一设备保留后台页、锁屏、临时授权、权限撤销和旧版无原因等结果。合成验证与真机分开记录。
