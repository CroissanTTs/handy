# Handy Apple 首版验收

Mac 作为控制端和接收端，iPhone 与 iPad 作为控制端。103 和 102 默认对照 Windows 0.15 RC 42 和 Android 0.15 RC 42。101 默认对照 Windows 0.15 RC 41 和 Android 0.15 RC 42。100 默认对照 Windows 0.15 RC 40 和 Android 0.15 RC 39。按每台设备实际运行的构建号选记录页，旧版结果分别保存。见 [Apple 使用说明](apple-prototype.md#mac-登录后接收)和[跨端进度](collaboration/apple-status.json)。

## Apple 105 远程麦克风

状态为开发验证。首期只传控制端的麦克风，系统声音回传、音画同步另期验收。参见[跨端约定 A-085](protocol/mic-opus-v1.md)、[统一界面 M23](collaboration/handy-design-v2-controls.md#m23)和[检查记录](collaboration/handy-105.md)。现有配对和原来的听写功能不授予麦克风权限。

1. 被控 Mac 需支持「共享此 Mac」。本机解锁且没有远控会话时启用「Handy 麦克风」。未注册时，由机主选择「注册内置设备…」，确认系统安装器，完成后点「重新检测」。如果系统尚未加载新设备，在方便时重新启动 Mac 再检查。不要终止系统音频服务。
2. 检查会议、录音或语音输入应用的麦克风列表。选择「Handy 麦克风」。确认默认输入与扬声器没有被 Handy 更改。没有控制端发声时录音应为静音。接收端无需读取本机麦克风。
3. 用已配对的 iPad、iPhone 或 Mac 打开完整桌面。确认默认静音。移动端点左上角信号，或从键盘功能栏进入「语音输入」。Mac 使用桌面工具栏。点「开启麦克风」后，由本人批准本机录音权限。拒绝后仍应能正常控制桌面。
4. 说一段非隐私的测试语音，核对本机的目标电脑名称、远端输入表和短录音。关闭工具栏、键盘后仍能静音。再测拔掉耳机、切机、后台、断线、锁屏、撤销、重新连接。确认不补播、不自动复开，不向另一台电脑送声音。接收权限撤销后需要新的桌面会话重新协商。
5. 在相同网络和全屏动态画面下分别测静音和开麦。记录总下载、上行、实显帧率、输入至显示延时、口到录音的延时及断音次数。仅保留汇总值。小图回环和解码时间不能替代这一项。

## Mac 重启后无人值守

**未实现。** 目标是被控 Mac 正常重启，无人在机旁操作，已配对的控制设备能直接从 Handy 接入，由机主远程完成系统要求的身份验证，随后继续操作桌面。现有接收器随用户应用启动。熄屏、锁屏重连、钥匙串重试和登录项都无法证明首次登录前可连接。

| 必须单独验证的阶段 | 验收证据 |
| --- | --- |
| 首次登录前网络可达 | 在 Mac 没有用户会话时，从原控制端实测。普通局域网和跨网络分开记录，登录后看见设备在线不能代替。 |
| 开启 FileVault 时的启动验证 | 数据卷仍锁定时，从控制端完成系统支持的机主验证。不得依赖现场输入、保存机主密码或关闭磁盘保护。 |
| 登录界面 | 由已配对且明确允许登录接入的控制端，验证画面、输入和系统登录。拒绝访客、已撤销设备和仅查看设备，登录阶段关闭剪贴板、文件与自动填充。 |
| 桌面交接 | 系统登录后结束登录阶段的授权，恢复普通桌面。核对新画面、新输入、无旧按键重放、无需重新配对。 |

以上环节须在实际重启中连续通过。分别标明控制端平台和网络条件，单项试验不计为完整通过。在机主安排好本地恢复手段后方可实测，机旁人员若介入则本次验收不通过。

### 当前技术边界

分阶段实验、控制端差异和本地复查见[重启后接入调研与 A-084](collaboration/apple-mac-prelogin.md)。这项研究未改变发布版本的功能。

- [Apple 的 FileVault 文档](https://support.apple.com/zh-cn/guide/deployment/dep82064ec40/web)给出了 Apple 芯片、macOS 26 及以上、已启用远程登录和符合要求的网络下，机主通过 SSH 远程解锁数据卷的方式。仍需单独证明图形登录与桌面接入。Handy 尚未集成该路径。
- [Tailscale 图形版](https://tailscale.com/docs/concepts/macos-variants)依赖用户登录。跨网可评估同网段常开设备上的[子网路由](https://tailscale.com/docs/features/subnet-routers)。能到达局域网地址只能证明网络条件。不能假定 Mac 自身安装的后台服务能在数据卷解锁前运行。
- [Apple 对登录前会话的说明](https://developer.apple.com/forums/thread/775067)提供了调查登录前进程的方向。该进程能启动也不能证明 macOS 允许采集或输入。当前 Handy 没有此类接收端。Windows 被控的登录协议与 Mac 被控的交付状态分开，Apple 控制 Windows 的试验见 [W-078](collaboration/apple-unattended-100.md)。

## Mac 登录后接收检查

[状态说明](apple-prototype.md#mac-登录后接收)适用于已登录的 Mac。104 的既有安装包使用了「无人值守」旧标题。分别记录控制端平台、构建号、是否恢复画面、是否恢复输入和等待时间。无需记录地址、设备名称、屏幕内容、验证码或口令。

1. 确保本机有人能恢复操作。打开「共享本机 → 登录后接收」，确认下次登录后的行为、当前接收状态和防闲置睡眠请求。先从已配对设备接入，关闭 Mac 主窗口、断开再连，验证不需再次批准。
2. 保持系统唤醒，等显示器单独熄灭。先测试已有连接恢复，再测试熄屏后首次接入。核对没有误报锁屏，第一帧刷新后鼠标和键盘可用。
3. 在本机确认所选锁屏策略。分别测试连接中锁屏、已锁屏再接入。仅唤醒时不应传出锁屏画面。允许查看或操作时分别记录真实画面是否可见、输入是否符合授权、机主完成系统验证后原会话能否恢复。回到本机检查采集结果和时间。空白、超时、拒绝均不计为通过。
4. 验证只读设备和临时访客不能越权。停止接收后应释放防闲置睡眠请求，不得因切回应用自行重新监听。
5. 登录项验收另择有人在场且不依赖远程连接时进行。机主正常登录后，不点击 Handy 窗口，检查监听和原配对能否恢复。注销、重启后首次登录前的图形接入不在本版支持范围内。

### 104 已验证范围

- `nice -n 19 bash scripts/check-mac-entry.sh --receiver` 检查登录初次读取钥匙串失败后在后台恢复、重试上限、停止、权限撤销、设备范围、登录项和防闲置睡眠请求。登录项、钥匙串和电源均用测试替身。
- `nice -n 19 bash scripts/check-mac-entry.sh --console` 通过 19 个本机 TLS 场景和 1 项采集请求检查。覆盖显示器熄灭、锁屏进入和保留连接、迟到或丢失的解锁通知、采集失败、只读控制和恢复输入。使用模拟桌面、模拟锁屏和隔离输入。未验收真实系统锁屏或启动登录项。

## Apple 103 实机检查

[iPad 控制 Mac 100](collaboration/handy-device-check.html#apple103mac100-pad-rc42a42) · [iPad 控制 Mac 103](collaboration/handy-device-check.html#apple103-pad-rc42a42) · [iPad 控制 Windows](collaboration/handy-device-check.html#apple103-padpc-rc42a42)

1. 用与原安装标识匹配的包覆盖升级。主屏幕、应用资源库显示「Handy」，在「设置」底部的「关于」核对构建号 103。检查原配对和快捷键仍在。
2. 保持 iPad 原有自动锁定设置。在设备列表和静止的远程桌面分别不触碰，超过原定时限后仍应亮屏。测试等待连接、分屏和下拉通知中心再返回。多窗口时将其中一个移至后台，剩余的前台窗口应保持亮屏。核对远端没有额外点击或按键。
3. 所有 Handy 窗口退到后台后，应能按系统设定自动锁定。重新打开 Handy 后亮屏请求恢复。另测手动锁屏和解锁。若系统原本设为「永不」，记录此项无法判定。iPhone 仍跟随系统。

### 103 已验证范围

- iPadOS 26.5 和 iOS 26.5 模拟器各通过 4 项。读取应用的实际闲置计时器状态，覆盖首页、桌面、主屏幕往返以及下拉通知中心 3 秒、15 秒。iPad 在所有窗口退到后台后释放亮屏请求，iPhone 始终跟随系统。
- 另在 iPad 模拟器让本地测试桌面静置 125 秒，无输入、无额外前后台切换。下拉并收起通知中心时仍保持亮屏请求。给测试命令设置 `TEST_RUNNER_HANDY_TEST_LONG_IDLE=1` 并单独运行 `testNotificationCenterReturnsWithoutParkingPairedDesktop` 可复查。
- 屏幕实际亮度、自动锁定、手动锁屏、多窗口并用及升级后原有数据是否保留，须用实机单独确认。

## Apple 102 实机检查

[iPad 控制 Mac](collaboration/handy-device-check.html#apple102-pad-rc42a42) · [iPad 控制 Windows](collaboration/handy-device-check.html#apple102-padpc-rc42a42) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple102-phone-rc42a42) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple102-phonepc-rc42a42)

[Mac 控制 Windows](collaboration/handy-device-check.html#apple102-macpc-rc42a42) · [Windows 控制 Mac](collaboration/handy-device-check.html#apple102-pcmac-rc42a42) · [Android 控制 Mac](collaboration/handy-device-check.html#apple102-androidmac-rc42a42) · [Android 控制 Windows](collaboration/handy-device-check.html#apple102-androidpc-rc42a42)

[移动 102 搭配 Mac 100](collaboration/handy-device-check.html#apple102mac100-pad-rc42a42)

[操作入口](apple-prototype.md#apple-102-的快捷键和切机) · [同一份 V2](collaboration/handy-design-v2.md#快捷键命名与拖动排序m19m16)。记录实际的系统、机型和对端版本。模拟器与本机回环的记录与实机分开。

1. iPad 或 iPhone 分别连接 Mac、Windows。桌面滚动、静止和键盘展开时下拉通知中心，停留 3 秒和 15 秒再收起。仍属前台时画面不闪回设备页，无重拨或按键补发。另测等待首帧时下拉、从通知直接去其他应用、按主屏幕键和真实断网。后几项需要核对暂停、恢复和断线原因。
2. 建立两个及三个桌面，切到末台再打开切换栏。列表不得上跳，勾号、仅显示状态和设备名完整。窄分屏留出完成和连接另一台的空间。若有更多会话，测试首尾来回切换。
3. 用已有配置升级，验证未改名、未插队、未恢复已删除的按钮。从「预设」补齐缺项。长按行内文字或图标上下移动，检查轻点编辑、左滑删除、取消与保存。切换平台时不串组。选 Ctrl 和方向键，再分别选择 Tab、Enter 的轮廓图形，核对显示和实际按键。
4. 横竖屏切换并测试浅色、深色、旁白、减弱动态效果。右侧工具栏及下方功能栏的图形、命中区和展开收起方向以 [M12](collaboration/handy-design-v2-controls.md#m12)、[M16](collaboration/handy-design-v2-controls.md#m16)、[M19](collaboration/handy-design-v2-controls.md#m19) 为准。语音只检查入口，不需要录制。

### 102 已验证范围

| 检查 | 结果 | 还需验证 |
| --- | --- | --- |
| 前后台和通知中心 | iPadOS 和 iOS 26.5 模拟器用系统手势覆盖 3 秒和 15 秒，未进入后台或重建会话。键盘收至功能栏后可以重新弹出。退回主屏幕后再打开只走一次后台恢复。 | iPadOS 15.2.1 实机系统行为、真实网络中断和长时间后台挂起 |
| 切换电脑 | iPad 模拟器用 2、3、6 个本地测试会话选择最后一台后重开。可见行高度与位置误差不超过 1 点，末行与添加按钮相距 8 点。 | 实机分屏、放大文字和多台电脑同时在线 |
| 快捷键和图标 | 手机和平板模拟器验证整行拖动、编辑、左滑删除、保存和取消。iPad 另测首次预设、空列表、补齐和图形与键码分离。底栏四项和侧栏三项的点击区域均至少 44×44 点。 | 实际键盘与输入法、旁白朗读和设备上的色彩 |
| 连接 | Mac 和 Windows RC 40、RC 42 的测试主机，分别使用手机和平板布局。每组覆盖 4 ms、10 Mbps 与 180 ms、1.6 Mbps 两档模拟网络，共 12 组。前台遮挡没有增加重拨和暂停，切机和后台暂停正常。 | 真实传输速度、实显帧率和输入到画面回显时延 |

模拟器界面测试按设备分别计数，iPad 19 项、iPhone 7 项。测试会话和网络回环均在本地运行。兼容检查使用 iOS 15 布局代码。实机记录页保留待测状态。

## Apple 101 实机检查

[iPad 控制 Mac](collaboration/handy-device-check.html#apple101-pad-rc41a42) · [iPad 控制 Windows](collaboration/handy-device-check.html#apple101-padpc-rc41a42) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple101-phone-rc41a42) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple101-phonepc-rc41a42) · [Mac 控制 Windows](collaboration/handy-device-check.html#apple101-macpc-rc41a42)

[Windows 控制 Mac](collaboration/handy-device-check.html#apple101-pcmac-rc41a42) · [Android 控制 Mac](collaboration/handy-device-check.html#apple101-androidmac-rc41a42) · [Android 控制 Windows](collaboration/handy-device-check.html#apple101-androidpc-rc41a42)

分步更新时，按实际情况选[移动 101 与 Mac 100](collaboration/handy-device-check.html#apple101mac100-pad-rc41a42)或[移动 100 与 Mac 101](collaboration/handy-device-check.html#apple100mac101-pad-rc41a42)。快捷键检查只看控制端的版本。旧组合可选 [Windows RC 41 与 Android RC 40](collaboration/handy-device-check.html#apple101-androidmac-rc41a40) 或 [Windows RC 40 与 Android RC 39](collaboration/handy-device-check.html#apple101-padpc-rc40a39)。Android 更新不会重置 Windows 与 Apple 之间的记录。

[Windows 与 Android 回执](https://github.com/CroissanTTs/handy/blob/fb759270850eabbd0fdfdb92ef3a3ecbe117e1da/docs/collaboration/windows-apple-100-followup.md)已确认两端自动命名及排序。[Android RC 42](https://github.com/CroissanTTs/handy/blob/4d70a618a59757324bae252e434ebbd23f1877cb/docs/collaboration/windows-apple-android-rc42.md) 已按 Apple 101 的四种编辑区域补齐短横屏布局。Windows 保存自动名称或为两个平台保存不同顺序后，旧版 Windows 无法读取这种收藏格式。需回退时先保留原配置。Apple 仍使用原来的收藏格式。下列页面用于实机复测，未填结果不表示已验收。

1. 在两个目标系统里分别准备未命名、手写名称和右侧修饰键的例子。确认预览、列表、键盘功能栏或菜单名称一致。改键、清空名称、收起系统键盘后继续编辑。
2. 同一组中上下拖动，轻点把手试逐项移动。切换平台、放弃整批、保存、退出并重开分别核对顺序。手机短横屏要同时看到两个可移动的条目。编辑时远端不得收到输入。
3. 控制 Mac 时切机、暂停或重新连接，同尺寸返回应恢复位置和缩放，等新画面显示后才能操作。Handy 不应显示上一次的 Mac 截图。普通 Windows 桌面另验最后一帧。系统任务切换器独立检查。
4. 登录边界通过[隔离测试](collaboration/apple-unattended-100.md#101-普通控制端的保护)检查。无需重启实际电脑、输入登录信息或修改服务配置。已通过的项目和剩余差异见 [101 双向核对](collaboration/handy-101-parity.md)。

## Apple 100 实机检查

[iPad 控制 Mac](collaboration/handy-device-check.html#apple100-pad-rc40a39) · [iPad 控制 Windows](collaboration/handy-device-check.html#apple100-padpc-rc40a39) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple100-phone-rc40a39) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple100-phonepc-rc40a39)

[Windows 控制 Mac](collaboration/handy-device-check.html#apple100-pcmac-rc40a39) · [Mac 控制 Windows](collaboration/handy-device-check.html#apple100-macpc-rc40a39) · [Android 控制 Mac](collaboration/handy-device-check.html#apple100-androidmac-rc40a39) · [Android 控制 Windows](collaboration/handy-device-check.html#apple100-androidpc-rc40a39)

可单独记录[移动 100 控制 Mac 94](collaboration/handy-device-check.html#apple100mac94-pad-rc40a39)、[移动 95 控制 Mac 100](collaboration/handy-device-check.html#apple95mac100-pad-rc40a39)。沿用 99 的连接与恢复检查。移动端重点对照下列操作。

1. 播放全屏视频。反复切换系统输入、电脑键盘、功能栏和折叠状态，记录最慢一次和连续八轮后的内存。核对实际帧率、总下行及点击至屏幕显示的延迟。
2. 选中 Shift，滑到右侧，短暂拉下控制中心再返回。键盘应在原位置，Shift 应取消。用空白文档确认新一次按键只输入一个字符。旋转手机和平板，分别检查最右列和最后一排，滑动时不应按键。
3. 重复以上动作，分别改为在控制中心停留超过两秒、切后台、进入设备列表和切换电脑。确认已暂停的画面恢复后才允许操作，旧按键、点击和粘贴不能在新桌面执行。另验收旁白朗读、外接键盘和「减弱动态效果」。

只记录合成测试数据，见[构建 100 测量说明](collaboration/handy-100.md)。

## Apple 99 实机检查

[iPad 控制 Mac](collaboration/handy-device-check.html#apple99-pad-rc40a39) · [iPad 控制 Windows](collaboration/handy-device-check.html#apple99-padpc-rc40a39) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple99-phone-rc40a39) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple99-phonepc-rc40a39)

[Windows 控制 Mac](collaboration/handy-device-check.html#apple99-pcmac-rc40a39) · [Mac 控制 Windows](collaboration/handy-device-check.html#apple99-macpc-rc40a39) · [Android 控制 Mac](collaboration/handy-device-check.html#apple99-androidmac-rc40a39) · [Android 控制 Windows 对照](collaboration/handy-device-check.html#apple99-androidpc-rc40a39)

分开验证[移动 99 控制 Mac 94](collaboration/handy-device-check.html#apple99mac94-pad-rc40a39)、[移动 95 控制 Mac 99](collaboration/handy-device-check.html#apple95mac99-pad-rc40a39)和两端 99。用同一份无隐私的测试文档和带帧号的视频，每次只测一个方向。延续 98 的内存检查。

1. 首次配对在等待批准时切回主屏幕。回到 Handy 后完成授权。已配对的电脑再试一次，建连中切出再返回，确认没有多余会话或重复确认。
2. 手机或平板上打开系统控制中心，先在 1 秒内收起，再停留 3 秒收起。把 Handy 真正切到后台 15 秒，再回来。从设备列表切回原桌面，检查缩放位置、鼠标状态和权限。分别记录恢复到新画面、首次可输入及屏幕真正显示的时间。
3. 开启系统键盘和自带键盘，展开、折叠功能栏，连续开合侧栏。编辑快捷键时短暂打开控制中心，确认仍可继续编辑。拖拽时切换电脑，检查是否松开按键，旧手势不能再生效。
4. 用同一个已配对的测试设备检查断网恢复、等待时撤销和手动断开。重复三次记录重拨等待和内存回落。Mac 受控时另测弱网文档的小字、光标和首次局部编辑。
5. 在同一轮全屏视频中验证每秒实显 60 帧、总下行低于 700 KB/s、操作到可见反馈低于 30 毫秒。分别记录往返时间、接收帧率和实显帧率。不要用静态桌面恢复用时替代视频测量。

见[99 的恢复对照与范围](collaboration/handy-99.md)。只记录方向、版本、条件、计时、数量和结果。不要记录真实地址、凭据、屏幕或剪贴板内容。

## Apple 98 实机检查

[iPad 控制 Mac](collaboration/handy-device-check.html#apple98-pad-rc37a38) · [iPad 控制 Windows](collaboration/handy-device-check.html#apple98-padpc-rc37a38) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple98-phone-rc37a38) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple98-phonepc-rc37a38)

[Windows 控制 Mac](collaboration/handy-device-check.html#apple98-pcmac-rc37a38) · [Mac 控制 Windows](collaboration/handy-device-check.html#apple98-macpc-rc37a38) · [Android 控制 Mac](collaboration/handy-device-check.html#apple98-androidmac-rc37a38) · [Android 控制 Windows 对照](collaboration/handy-device-check.html#apple98-androidpc-rc37a38)

可单独验证[移动 95 控制 Mac 98](collaboration/handy-device-check.html#apple95mac98-pad-rc37a38)或[移动 98 控制 Mac 94](collaboration/handy-device-check.html#apple98mac94-pad-rc37a38)。延续下方 97 的视频、滚动、切换和粘贴检查，增加以下三项。

1. 在相同分辨率和画质下分别记录受控端与控制端的内存起点、滚动和编辑时的持续值、播放视频后的峰值。停止播放后只移动光标，再局部编辑。确认画面、光标及文字正确。
2. 静置 5 秒，切换到另一台电脑再返回，断开后再等 5 秒。连续三轮记录同一进程的物理占用，检查是否逐轮累积。移动端另测退到后台并返回，确认恢复时画面连续，首次输入只生效一次。
3. Windows RC 37 控制 Mac 时分别从菜单和实体键盘执行当前应用设置，在测试文本中核对左右 Win 键组合、切换空间、长按与松开后的状态。检查断开重连后没有残留修饰键。

详见[98 的隔离对照和测量范围](collaboration/handy-98.md)。发布前仍需同一轮实机达到每秒 60 帧、总下行低于 700 KB/s、操作到可见反馈低于 30 毫秒。只保存脱敏结果。

## Apple 97 实机检查

[iPad 控制 Mac](collaboration/handy-device-check.html#apple97-pad-rc35a38) · [iPad 控制 Windows](collaboration/handy-device-check.html#apple97-padpc-rc35a38) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple97-phone-rc35a38) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple97-phonepc-rc35a38)

[Windows 控制 Mac](collaboration/handy-device-check.html#apple97-pcmac-rc35a38) · [Mac 控制 Windows](collaboration/handy-device-check.html#apple97-macpc-rc35a38) · [Android 控制 Mac](collaboration/handy-device-check.html#apple97-androidmac-rc35a38) · [Android 控制 Windows 对照](collaboration/handy-device-check.html#apple97-androidpc-rc35a38)

可分开测试[只升级 Mac，移动 95](collaboration/handy-device-check.html#apple95mac97-pad-rc35a38)或[只升级移动端，Mac 94](collaboration/handy-device-check.html#apple97mac94-pad-rc35a38)。请按实际运行的版本记录。下方 96 的滚动、快速切换、复制顺序和性能标准继续适用。

1. 使用同一段 60 Hz 视频。先在正常网络下记录 16 秒，再在受控测试链路下降低带宽后恢复，最后独立检查长往返链路。各段分开记录帧间隔、操作到可见反馈、总流量和恢复时间。切换网络时留意旧画面是否集中涌入，停止播放后核对最后的画面标记。
2. 在 Mac 上连续切换桌面，滚动带固定页眉和页脚的网页，随后静置 20 秒。再次操作应立即反馈。切到另一台电脑再切回，确认暂停期间没有新画面，恢复后文字清楚、没有卡键。
3. 移动端和 Mac 分别连接 Windows。核对真实显示帧数、输入响应与粘贴顺序。模拟断网时只调整隔离测试链路，确认对端能释放占用，恢复后能重新操作。只保留脱敏汇总。

参见 [97 的隔离回放与局限](collaboration/handy-97.md)。实际显示、总下行和端到端时延均需在真机同一轮达标。

## Apple 96 实机检查

[iPad 控制 Mac](collaboration/handy-device-check.html#apple96-pad-rc35a38) · [iPad 控制 Windows](collaboration/handy-device-check.html#apple96-padpc-rc35a38) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple96-phone-rc35a38) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple96-phonepc-rc35a38)

[Windows 控制 Mac](collaboration/handy-device-check.html#apple96-pcmac-rc35a38) · [Mac 控制 Windows](collaboration/handy-device-check.html#apple96-macpc-rc35a38) · [Android 控制 Mac](collaboration/handy-device-check.html#apple96-androidmac-rc35a38) · [Android 控制 Windows 对照](collaboration/handy-device-check.html#apple96-androidpc-rc35a38)

1. 在同一网络、相同画质档和尺寸下先记录旧版本，再换 96。只升级移动端时可选[移动 96 与 Mac 94](collaboration/handy-device-check.html#apple96mac94-pad-rc35a38)。核对已有配对和首次出画，接收端撤权后不能继续显示新内容。
2. 进入两台测试电脑，刚恢复第一台的画面就再次切走。等 16 秒再回去。核对后台暂停画面、前台取回最新完整桌面，按键没有漏发、重发或卡住。再按下方移动 95 的步骤复测复制顺序。
3. 滚动有固定页眉、页脚和小字的页面，慢速、加速、减速、反向再停下。观察漏行、残影和最后一处变动。切换全屏空间后短暂中断测试网络，恢复后确认无需移动光标也能看到最终状态。
4. 播放带可辨帧号的 60 Hz 运动视频，在同一持续区间记录总下行的平均值和一秒峰值、实际显示的不同帧数、操作到屏幕可见反馈 P95。两项下行均低于 700 KB/s、实显每秒 60 帧、反馈低于 30 ms 才满足目标。无法测到的项留空。解码计数、应用回调、网络 RTT 和测试代理字节单列。只保留测试结果，不记录地址、正文或私人画面。

本机[合成回环记录](collaboration/handy-96.md)与上述设备记录独立。弱网另测恢复与末帧，不与常规链路合并。

## 移动 95 实机检查

仅使用无隐私测试文字、已授权的桌面和空白编辑器。记录版本、入口、顺序是否正确和有无多余提示，不记录原文。

1. iPad 先复制甲，连接 Windows。选中电脑上的乙，按已保存的 Ctrl+C，换位置连按两次 Ctrl+V。应得到两次乙，期间不要求读取 iPad 文字。再用本机无文字的情况复核。
2. 在 iPad 的其他应用复制丙，回到 Handy 按 Ctrl+V。应得到丙。接着在 Windows 剪切丁并粘贴，应得到丁。iPad 再次复制丙后应恢复使用丙。测试键盘栏、自带键盘与外接键盘，覆盖左右 Ctrl 和按住不松。
3. 重复用 iPhone 连接。被控端换成 Mac 后使用 ⌘C、⌘X 和 ⌘V。另测「粘贴本机」、显式系统文字、换机和撤权。原桌面的迟到回执不能在新桌面触发粘贴。

## Apple 94 实机检查

[Windows 控制 Mac](collaboration/handy-device-check.html#apple94-pcmac-rc33a37) · [Mac 控制 Windows](collaboration/handy-device-check.html#apple94-macpc-rc33a37) · [iPad 控制 Mac](collaboration/handy-device-check.html#apple94-pad-rc33a37) · [iPad 控制 Windows](collaboration/handy-device-check.html#apple94-padpc-rc33a37) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple94-phone-rc33a37) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple94-phonepc-rc33a37) · [Android 控制 Mac](collaboration/handy-device-check.html#apple94-androidmac-rc33a37) · [Android 控制 Windows](collaboration/handy-device-check.html#apple94-androidpc-rc33a37)

- 用无隐私测试短句在已授权的前台桌面核对双向菜单复制。目标端在首次粘贴后复制新文字，连续两次粘贴都应保留新内容。随后重新复制原短句，应能再次同步。断网后恢复时不自动补发历史复制或快捷键。
- 以 Mac 为被控端，连续滚动正文、整页和切换桌面，在网络恢复时检查首个有效画面和停止操作后的最终画面。对照普通局域网与虚拟局域网，记录最长画面停顿和是否出现错误断开。已有远控会话时避免人为切断唯一的管理连接。
- 同一轮全屏视频记录总下载、不同画面实际显示帧数、输入到屏幕变化的 P95。目标分别为低于 700 KB/s、60 Hz、低于 30 毫秒。区分应用内数据和系统总量。上轮[合成回环](collaboration/handy-94.md#跨端回环)包含测试链路、取帧和解码，尚未覆盖真实设备与系统上屏。

## Apple 92 实机检查

Windows RC 32 与 Android RC 36 可单独记录。移动 92 连接 Windows RC 32 仍走原剪贴板通道，比较短文字速度时请保留实际构建号。见 [W-069 验证范围](collaboration/apple-windows-controls.md#w-069-移动端与-windows-短文字粘贴)。

[iPad 控制 Windows RC 32](collaboration/handy-device-check.html#apple92-padpc-rc32a36) · [iPhone 控制 Windows RC 32](collaboration/handy-device-check.html#apple92-phonepc-rc32a36) · [Android RC 36 控制 Mac](collaboration/handy-device-check.html#apple92-androidmac-rc32a36) · [Android RC 36 控制 Windows RC 32](collaboration/handy-device-check.html#apple92-androidpc-rc32a36) · [Android RC 35 控制 Windows RC 31](collaboration/handy-device-check.html#apple92-androidpc-rc31a35)

[iPad 控制 Mac](collaboration/handy-device-check.html#apple92-pad-rc31a34) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple92-phone-rc31a34) · [iPad 控制 Windows RC 23](collaboration/handy-device-check.html#apple92-padpc-rc23a14) · [iPad 控制 Windows RC 31](collaboration/handy-device-check.html#apple92-padpc-rc31a34) · [移动 90 控制 Mac 92](collaboration/handy-device-check.html#apple90mac92-pad-rc31a34) · [移动 92 控制 Mac 91](collaboration/handy-device-check.html#apple92mac91-pad-rc31a34)

同一设备沿用原应用标识，旧语音包覆盖为标准内容。移动端最低 15.0，Mac 控制端最低 13，接收端最低 14。只有两端都支持新通道时才比较短文字加速。各版本的记录分开保存。

1. **设备状态**　在「全部设备」点刷新，确认更新已配对电脑，当前会话保持。RC 23 及更早的普通接收端核实身份后提示「不支持查询」。RC 24 起核对空闲、控制中、离线及恢复。身份未确认时不能推断对方版本。
2. **滚动和回车**　鼠标、触控各试十次双指起步，记录误缩放次数和首次滚动是否丢失。再分别捏合和张开。检查 Mac 地区键帽，符号回车随主题显示单色箭头。
3. **粘贴**　用另一应用复制短测试句，带首尾空格、连续三个换行和组合字符。回到原 Mac 桌面，分别在可操作后立即按键、自动同步完成后按键，每次只插入一份。普通 ⌘V 与未改映射的 Ctrl+V、系统粘贴、Handy 键盘分别检查。长文和旧版对照使用原通道。只记时间与结果，不记录剪贴板内容。
4. **分段计时**　分别记录桌面恢复、系统读取或授权、按键到文字出现。另测权限拒绝、断线、切换电脑，确认没有使用旧剪贴板、重复粘贴或自动按键。回环只覆盖[传输和按键确认](collaboration/apple-windows-controls.md#apple-92-的短文字回环)，端到端速度需要实机验收。

### 已核对的设备记录

- iPad 90 控制 Windows 时，机主确认 Windows 升到 0.15 RC 31 后可以刷新状态。保留旧端结果作为兼容性参考。
- 第 8 代 iPad、iPadOS 15.2.1 通过已配对的网络连接从 90 原位升级到 92 标准内容。安装返回成功，重新连接设备服务后回读到一个 Handy 92。原应用标识未变。此记录确认安装，交互、配对复用与端到端粘贴耗时仍待实测。
- 移动端安装后，Mac 91 正常退出。Mac 92 使用相同签名和原固定路径启动，复核仅有一个应用进程和一个接收监听。此处没有发起真实桌面输入或读取系统剪贴板。

## Mac 91 与移动 90 实机检查

[Windows 控制 Mac](collaboration/handy-device-check.html#apple90mac91-pcmac-rc31a34) · [Android 控制 Mac](collaboration/handy-device-check.html#apple90mac91-androidmac-rc31a34) · [iPad 控制 Mac](collaboration/handy-device-check.html#apple90mac91-pad-rc31a34) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple90mac91-phone-rc31a34) · [Mac 控制 Windows](collaboration/handy-device-check.html#apple90mac91-macpc-rc31a34) · [iPad 控制 Windows](collaboration/handy-device-check.html#apple90-padpc-rc31a34) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple90-phonepc-rc31a34) · [Android 控制 Windows](collaboration/handy-device-check.html#apple90-androidpc-rc31a34)

本次只升级 Mac。仍使用旧移动端时按实际版本选择，例如[移动 75 与 Mac 91](collaboration/handy-device-check.html#apple75mac91-pad-rc31a34)。沿用原配对。真实会话、屏幕采集和输入由机主在场确认。只使用无隐私内容的测试图。

1. **看使用了哪种缓冲。** 在 Mac「共享本机」展开「本次画面发送统计」。以 60 帧档播放全屏视频，在同一次连接中记录开始与结束时的 H.264 总帧数、「直接使用采集帧」和「直接写入编码缓冲」，各自取差。分子互斥，两项之和不得超过 H.264 帧数。零次也请如实记录。若没有 H.264，写明实际画面类型，这两项留待复测。
2. **检查边缘和恢复。** 记录接收的实际宽高，尽量覆盖奇数宽或有行尾填充的画面。拖窗、反向滚动、静止后单改右下角，再恢复视频。留意最右一列、最下一行、偏色、残影和停止后的细字。无需更改系统显示分辨率。切换桌面和锁屏保护仍按下节检查。
3. **比较同一段画面。** Mac 90 和 91 交替测量，供电、温度、显示亮度、网络、画质和分辨率保持一致。分别测两端整机能量和实际显示的新帧数。同一时段总下载滑动一秒峰值须低于 700 KB/s，每秒实显 60 帧，输入到可见变化 P95 低于 30 ms。[同机视频回环](collaboration/handy-frame-efficiency.md#奇数宽度的独立时钟回环)只测到接收端取帧，P95 均值为 42.58 ms，未达到反馈目标。没有仪器数据时保留待测。

## Apple 90 实机检查

[Windows 控制 Mac](collaboration/handy-device-check.html#apple90-pcmac-rc31a34) · [Android 控制 Mac](collaboration/handy-device-check.html#apple90-androidmac-rc31a34) · [Mac 控制 Windows](collaboration/handy-device-check.html#apple90-macpc-rc31a34) · [iPad 控制 Mac](collaboration/handy-device-check.html#apple90-pad-rc31a34) · [iPad 控制 Windows](collaboration/handy-device-check.html#apple90-padpc-rc31a34) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple90-phone-rc31a34) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple90-phonepc-rc31a34) · [Android 控制 Windows](collaboration/handy-device-check.html#apple90-androidpc-rc31a34)

1. **新旧设备组合。** 核对两台设备显示的实际构建。只升级 Mac 时可用[移动 89 与 Mac 90](collaboration/handy-device-check.html#apple89mac90-pad-rc31a34)。选错组合会把成绩保存在另一份记录里。保留正式版和预览版各自的配对身份。
2. **重复画面。** 在右下角有小标记的非敏感测试页，停住几秒，只移动指针，然后单独改变标记。确认原本的文字会变清晰、指针无尾迹、标记及时更新。再反向滚动、拖窗和切换桌面，检查最右列及最后一行。Windows 被控时用办公和自动两档各试一次。按 [RC 31 回放](collaboration/apple-windows-controls.md#apple-90-与-windows-rc-31android-rc-34)的场景，保持侧栏固定，往返滚动正文，再改变侧栏中的小标记。观察正文是否回到原位，侧栏是否及时更新。
3. **能耗和低延迟。** 沿用下节的同场景交替测试，分开记录静止、间歇变化、持续滚动与全屏视频。实机同一时间窗的目标仍为总下载滑动一秒峰值低于 700 KB/s、每秒实际显示 60 帧、输入到可见反馈 P95 低于 30 ms。[RC 31 三轮同机结果](collaboration/apple-windows-controls.md#mac-发送到-windows-的取帧)的取帧延迟 P95 均超过目标，[进程能耗](collaboration/handy-frame-efficiency.md#在写入画布前核对原生画面)只用于比较特定算法。
4. **保护与恢复。** 机主在场时分别测试息屏、系统锁屏、解锁后恢复。仅记录现象和待恢复时长。进入保护状态必须停发旧桌面，不能残留输入或显示此前内容。沿用下节的剪贴板和实机授权限制。

## Apple 89 实机检查

[Windows 控制 Mac](collaboration/handy-device-check.html#apple89-pcmac-rc29a34) · [Android 控制 Mac](collaboration/handy-device-check.html#apple89-androidmac-rc29a34) · [Mac 控制 Windows](collaboration/handy-device-check.html#apple89-macpc-rc29a34) · [iPad 控制 Mac](collaboration/handy-device-check.html#apple89-pad-rc29a34) · [iPad 控制 Windows](collaboration/handy-device-check.html#apple89-padpc-rc29a34) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple89-phone-rc29a34) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple89-phonepc-rc29a34) · [Android 控制 Windows](collaboration/handy-device-check.html#apple89-androidpc-rc29a34)

1. **保持现场条件一致。** 由机主选择设备并批准真实会话。沿用已配对身份，不为测试清除权限。使用[同一组合成素材](../scripts/mobile-lab/README.md#在-mac-与-windows-上播放相同画面)，核对版本、分辨率、缩放、策略和网络。先测静止，再测整页滚动、固定栏内滚动和切换桌面。记录起滚、反向、停止后清晰度、光标落点和最长停顿。
2. **检查键盘与剪贴板。** 仅使用无敏感信息的测试文本和空白文档。选择修饰键后再改变组合，旧的取消、单独发送和粘贴都应失效。测试收起键盘、切机、撤权后的迟到操作。确认正常粘贴只出现一次，保留首尾空格、连续空行和表情。核对[共用 M18](collaboration/handy-design-v2-controls.md#m18)的五键试按和短横屏滚动。试按不能发往远端。
3. **独立验收全屏视频。** 同一时段记录总下载滑动一秒峰值、每秒实际显示的不同画面、物理输入至屏幕可见反馈 P95。分别要求低于 700 KB/s、60 帧/秒和低于 30 ms。取帧、图层更新及网络往返各自单列。无法测到实显或回显时保留待测。[同机回环结果](collaboration/apple-windows-controls.md#apple-89-与-windows-rc-29android-rc-32-和-33)不计作实机验收。
4. **比较能耗。** 固定机型、供电、亮度、热状态及清晰度。两版本交替按 A、B、B、A 测同一段内容。主机与控制端分别记录，明确仪器、测量范围和持续时间。可用整机能量时算平均功率和每张实际显示新画面的能量。静止时只比同一时长的平均功率。只有进程计数或相对等级时按原单位列出，不换算成续航。[算法、语言和功耗证据](collaboration/handy-frame-efficiency.md)。

锁屏、睡眠、权限提示、实际输入和系统剪贴板仅在机主在场并同意时验证。记录匿名数值与现象，勿在公共仓库提交地址、凭据、登录界面或剪贴板内容。

## Windows RC 22 和 Android RC 13

[移动 75 连接 Windows](collaboration/handy-device-check.html#apple75mac74-padpc-rc22a13)、[Windows 连接 Mac 74](collaboration/handy-device-check.html#apple75mac74-pcmac-rc22a13) 与 [Android 连接 Mac 74](collaboration/handy-device-check.html#apple75mac74-androidmac-rc22a13) 可直接打开对应核对项。旧链接无后缀的 Apple 74、75 仍指向之前的组合。切换无关平台时复用记录，仅在参与测试的版本变化时新建记录。

W-048 至 W-050 的代码检查使用合成画面、内存文字和临时配对。离线验收页仅检查路由、布局和记录读写。以下命令分别运行。Android 的依赖说明见下文。

```sh
nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15 --rc15-22 --sessions-only lock
nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15-link --rc15-22 --low-load-interop --paste-only
nice -n 19 python3 -I -B scripts/check-android-mac-lock.py --provider "$HANDY_BCPROV" --rc13 --policy auto --idle
```

恢复和锁屏测试只能使用机主主动授权的设备。记录同尺寸切换时画面和输入恢复的先后顺序，另核对连续换行、缩进以及正文与整条消息超限。真实屏幕、账户、剪贴板原文和安全码不进入仓库。

## 移动 75 候选验收

基线继续使用移动 74 和 Mac 74。只升级控制端时，按实际设备打开 [iPad 75 连接 Mac 74](collaboration/handy-device-check.html#apple75mac74-pad-rc21)、[iPhone 75 连接 Mac 74](collaboration/handy-device-check.html#apple75mac74-phone-rc21)、[iPad 75 连接 Windows RC 21](collaboration/handy-device-check.html#apple75-padpc-rc21) 或 [iPhone 75 连接 Windows RC 21](collaboration/handy-device-check.html#apple75-phonepc-rc21)。两端都是 75 时另选 [iPad 75 连接 Mac 75](collaboration/handy-device-check.html#apple75-pad-rc21)。实机结果只记在对应版本与方向下。

1. 在「设置 → 输入与操作」切换「键盘打开时允许操作桌面」。保持一台控制设备，换两台目标电脑。分别使用系统键盘和 Handy 键盘，核对键盘未收起时能否点按、拖动、滚动和缩放，收起后能否立即操作。关闭开关时仍要能选择候选词和使用快捷键。
2. 在系统键盘点粘贴，使用含多个空行和缩进的合成文字。以多行纯文本为对照，另测网页和聊天草稿。需要确认原样插入一次且没有触发发送。不要记录实际文字、账号或剪贴板。
3. 试两套[自带电脑键盘](apple-prototype.md#ipad-桌面输入与粘贴)和收起按钮的上下拖动，检查展开后工具栏回到右侧中央。另按 [A-044](collaboration/apple-windows-controls.md#apple-75-候选功能与跨端验收) 记录滚动和画面回显，不能用布局测试代替性能验收。

## Mac 74 锁屏实机验收

按 [Mac 锁屏接入说明](apple-prototype.md#mac-74-的锁屏接入) 在本机选择范围。先让 Mac 自然闲置并锁屏，再从已配对的 Android 手机进入。区分纯熄屏、真正锁屏与合盖睡眠。对照 [Android RC 10](collaboration/handy-device-check.html#apple74-androidmac-rc21)、[Android RC 11](collaboration/handy-device-check.html#apple74-androidmac-rc21a11)、[Windows RC 21](collaboration/handy-device-check.html#apple74-pcmac-rc21)、[iPhone](collaboration/handy-device-check.html#apple74-phone-rc21) 和 [iPad](collaboration/handy-device-check.html#apple74-pad-rc21)。RC 11 的图标和旋转入口单独验收，其他端点相同的结果保持原记录。

1. 在「查看并操作系统锁屏」下核对真实登录窗口、点按和 Tab 的可见反馈。保持机主在场，认证由机主完成。点按提示卡可唤醒或重试，不能把提示卡、连接保持或主机显示「已取得系统锁屏画面」算作实机验收通过。
2. 连接中锁屏，切换前后台，确认旧画面被替换。系统正常解锁后，原连接恢复，新输入可用。先前的按键不能落到已解锁桌面。出现问题时只记是否有窗口、是否能操作、Mac 本机诊断类别和版本，不记录账户、口令、通知或截图。
3. 比较「仅唤醒」「查看系统锁屏」与只读设备，检查权限隔离。覆盖系统不提供窗口、返回空白、断开和撤销配对。结束后恢复原选项。

本机验证可用 `nice -n 19 bash scripts/check-mac-entry.sh --login`，完整控制台回归使用 `--console`。这两条命令只使用临时身份和测试画面。Swift 双通道用例可直接发送过期输入。另有固定 Android 源码的 Java 回环，见下方。Windows RC 21 在本机用固定版本源码和合成桌面回环。真实 macOS 系统锁屏与手机操作仍需单独确认。

### Android 源码与 Mac 接收端回环

在 Mac 上使用 JDK 21、Xcode 和 Windows 分支 `dependencies.lock.json` 指定的 `bcprov-jdk18on-1.85.2.jar`，把本地路径传给 `--provider`。自动和视频模式另需 FFmpeg。先取得 Windows 的两个历史提交，再串行运行以下命令。脚本不下载依赖。

```sh
nice -n 19 python3 -I -B scripts/check-android-mac-lock.py --provider "$HANDY_BCPROV" --policy office
nice -n 19 python3 -I -B scripts/check-android-mac-lock.py --provider "$HANDY_BCPROV" --policy auto --idle
nice -n 19 python3 -I -B scripts/check-android-mac-lock.py --provider "$HANDY_BCPROV" --policy video
```

脚本先校验 Windows 分支 `99c65b4`、`72e564c` 的 Android 补丁与依赖，比较 18 个 Java 源文件。两版一致时只编译一次。临时身份仅连接本机回环测试端口。测试覆盖配对、提示卡点击、同尺寸登录画面和更新、后台暂停、前台新画面、不同尺寸的普通桌面，以及点击、Tab、文本和旧输入隔离。`--idle` 在静止画面停留 21 秒，超过 Android 20 秒收包时限。视频模式要求实际收到并解码独立 H.264 帧。

Java 使用 Android 版本的传输、校验、帧顺序和输入队列，配合 JDK 及 FFmpeg 解码合成色块。没有调用 Android 系统界面、MediaCodec、Mac 系统登录界面或真实键鼠。不能据此认定真机验收通过。

## 移动 74 的界面外观

在 [iPhone](collaboration/handy-device-check.html#apple74-phonepc-rc21) 和 [iPad](collaboration/handy-device-check.html#apple74-padpc-rc21) 试「设置 → 本机与连接 → 界面外观」。不同步到主机。仍使用 Mac 71 或 73 时，选[移动 74 连 Mac 71](collaboration/handy-device-check.html#apple74mac71-pad-rc21)或[移动 74 连 Mac 73](collaboration/handy-device-check.html#apple74mac73-phone-rc21)。

1. 在竖屏选择深色，检查设置和首页同时切换。冷启动仍为深色。横屏选择浅色，再回到跟随系统，切换系统外观并检查弹层和导航栏。
2. 连接桌面时切换外观，确认保持原会话、清晰度和画面颜色。应用内选择不能改变主屏幕图标。
3. 在 iOS 和 iPadOS 15 测普通图标和三种界面选择。在 18 及以上分别检查主屏幕浅色、深色和自动图标。签名和模拟器结果与实机结果分开记录。

## Apple 72 和 73 的连接与操作

新版改动见[使用说明](apple-prototype.md)。还未升级两端时，可先选[移动 73 连 Mac 71](collaboration/handy-device-check.html#apple73mac71-pad-rc21)或[移动 71 连 Mac 73](collaboration/handy-device-check.html#apple71mac73-pad-rc21)。不同的控制方向、构建或主机请分开记录。Android RC 10 已合入拖拽提示和系统触感，Windows RC 21 已合入登录启动。请按实际安装版本记录。

打开[验收页](collaboration/handy-device-check.html)默认选择 Windows RC 21 和 Android RC 10。该组合的链接带有 `-rc21`。72、73 的旧链接没有版本后缀，仍打开 Windows RC 20 和 Android RC 9。更改未参与连接的平台版本不影响记录，例如 Android 连接 Windows 时切换 Apple 构建。更换实际控制端或主机的版本后，结果分开保存。

73 增加对远程画面刷新率和恢复的检查。也可选择[移动 73 连 Mac 72](collaboration/handy-device-check.html#apple73mac72-pad-rc21)与[移动 72 连 Mac 73](collaboration/handy-device-check.html#apple72mac73-pad-rc21)。[合成测量](benchmarks/apple-mac-controller-73.json)区分发送、控制端接收和模拟器图层变化。真机需另测全屏视频的总下载、实显帧率与触摸至可见反馈。

1. 用 [iPhone 连 Mac](collaboration/handy-device-check.html#apple73-phone-rc21)、[iPad 连 Mac](collaboration/handy-device-check.html#apple73-pad-rc21)、[iPhone 连 Windows](collaboration/handy-device-check.html#apple73-phonepc-rc21) 和 [iPad 连 Windows](collaboration/handy-device-check.html#apple73-padpc-rc21) 依次检查。尝试拖动空白测试窗口。鼠标模式先按稳再移动，触控模式直接拖。每次开始只提示一次，停住时气泡还在，松手后消失。长按准备、单击、滚动、缩放和拖动悬浮工具不能误报。再测增加一根手指、失焦、切到另一台电脑和改变桌面尺寸。核对键鼠都已释放。支持触感的手机分别测开、关系统触感。无马达的设备只验气泡。
2. 切回远程桌面，等待新画面期间试点测试区，不能向远端发送操作。核对上次的缩放位置和快捷栏。主动断开后重新连接，不能看到前一台电脑的桌面。先在 iPad 复制新的无敏感文字，再切回对应的 Mac 桌面。在 Mac 本机按 ⌘V 应恰好一次。关闭 iPad 自动同步或收回电脑端剪贴板授权，结果应与新的授权范围一致。系统通用剪贴板另测，不记录文字。
3. 在 [Mac 连 Windows](collaboration/handy-device-check.html#apple73-macpc-rc21) 和移动端对同一台电脑选不同分辨率与远程刷新率，检查重开应用、切换目标、仅查看、临时访问、主机本地改动和断开恢复。取消记忆后不再自动请求。控制 Mac 时隐藏分辨率入口。将本地设置、实际主机分辨率、收到的像素数、持续实显帧率分开报告。静帧或 60 帧/秒选项都不能证明视频达到 60 帧/秒。
4. iPad 横屏核对图标网格、直连入口、诊断和左上工具组。工具组仅吸附上、左、下三边。竖屏和分屏复查。快捷键连续添加两项，编辑一项并左滑删除另一项。先取消，第二轮保存，然后重开验证。Windows 和 Mac 的列表必须独立。
5. [Windows 连 Mac](collaboration/handy-device-check.html#apple73-pcmac-rc21)、[Android 连 Mac](collaboration/handy-device-check.html#apple73-androidmac-rc21) 和 [Android 连 Windows](collaboration/handy-device-check.html#apple73-androidpc-rc21) 按步骤 1、2、3 复查适用场景。Windows 和 Mac 登录项由机主自行开启，另择合适时机验证登录后唯一实例、手动停止接收、关闭开关及系统要求批准的情况。不要为了验证中断其他工作。

### Apple 73 的本机回归结果

本轮使用 [Windows 0.15 RC 21、Android 0.15 RC 10 源码](https://github.com/CroissanTTs/handy/blob/99c65b4a2a214eabb31aeab21d8fceafb2528fb5/docs/release-0.15.0-rc.21.md)，对应 APK 版本号 49。Apple 73 与 Windows 端固定提交 `99c65b4` 的 68 项 TLS 回环全部通过。Android 的气泡和手势组件在 Robolectric 的 API 21、28、34、35 共 20 项通过，验证应用只请求一次系统触感、拒绝触感时仍保留气泡。马达强度和屏幕实显待真机确认。

另用 Catalyst 离屏运行手机和平板布局，连接同版 Windows 合成端。4 ms 往返与 10000 kbps 下行、180 ms 往返与 1600 kbps 下行两档均只配对一次，分别完成三次桌面与输入连接。鼠标、文本、左右修饰键、Ctrl+C 和 Alt+Tab 均无额外输入。只读模式未创建输入通道。两种布局各核对两次获准粘贴和一次拒绝，只发送两次 Ctrl+V。检查全程使用内存中的测试文字。

Windows 0.15 RC 20 的固定提交 `f8b390f` 与 Apple 在本机进行合成 TLS 回环，68 项分轮通过。首轮通过 64 项，更新配对记录读取次数、文件活动状态检查和键盘能力断言后，其余 4 项通过。另行测试了 6 项本机收发路径和旧版会话回放。旧版控制端的测试发现已配对的 Mac 桌面拒绝剪贴板时会错误地提示重新授权。现对已认证会话返回剪贴板专用错误 `-8`，仍然拒绝读写。复测覆盖拒绝后的桌面操作、已保存配对及双方授权。

以下命令逐条执行。脚本在独立的临时目录中解出已核对的 Windows 源码，把软件视频和像素转换的工作线程数限制为 1。第二条命令复用同一次编译依次运行连接和粘贴检查。复查旧版时将版本参数改为 `--rc15-20`。这些命令仅用于功能兼容检查，不能据此推算 Windows 设备的性能。模拟器、真实桌面和局域网测试另行记录。

```sh
nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15 --rc15-21 --low-load-interop
nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15-link --rc15-21 --low-load-interop
```

以下是 Mac 以 1920 × 1080 合成画面发送到 26.5 模拟器的单次样本。画面策略为自动，主机编码设置 4096 kbps，链路附加 4 ms 往返和 10 Mbps 下行。稳定窗口为首个媒体包写出后第 2 至 18 秒。下行按全部连接的 TLS 数据统计，每 KB 为 1000 字节。峰值为包含启动阶段的最高连续一秒下载量。

| 控制端 | 场景与本机帧率选项 | 接收帧/秒 | 呈现图层不同帧/秒 | 平均下行 KB/s | 峰值 KB/s | 合成到呈现图层 P95 毫秒 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| iPad | 全屏视频，自动 | 59.88 | 58.38 | 436.94 | 454.90 | 39.46 |
| iPad | 全屏视频，30 | 30.00 | 30.00 | 432.59 | 458.92 | 53.09 |
| iPad | 全屏视频，60 | 59.88 | 58.88 | 436.64 | 455.34 | 32.04 |
| iPhone | 全屏视频，自动 | 59.69 | 56.81 | 435.64 | 455.69 | 43.01 |
| iPhone | 全屏视频，30 | 30.00 | 30.00 | 430.60 | 451.62 | 55.02 |
| iPhone | 全屏视频，60 | 59.69 | 57.19 | 435.42 | 456.13 | 40.20 |

两端的合成视频下行都低于 700 KB/s，呈现图层仍未稳定达到 60 帧/秒。降低控制端刷新率可以减少界面更新，下载量变化有限。Mac 无界面控制端在相同视频中每秒向主线程交付 59.94 帧，合成到回调 P95 为 28.35 毫秒。不同测量终点不能混用。

另在持续变化的测试桌面上分别发送 81 次合成点击。两端均无丢失。iPad、iPhone 从提交到应用收到对应画面的 P95 分别为 28.66、31.78 毫秒。每隔 6 毫秒取样确认应用画面改变，P95 分别为 44.76、46.57 毫秒，包含取样开销。另一次断线测试中，双方各批准一次，iPad 在 1200 毫秒、iPhone 在 1227 毫秒自动恢复。保留静帧和缩放，恢复后旧输入失效。

以上结果仅供复测定位。真机屏幕、系统触感、全屏视频播放时的输入回显和跨设备链路仍待实测。查看[原始汇总和计量定义](benchmarks/apple-mac-controller-73.json)及[复现说明](../scripts/mobile-lab/README.md#控制端回调与显示上限)。

## Apple 71 的跨端交接与键盘

- 用 [Mac 控制 Windows](collaboration/handy-device-check.html#apple71-macpc) 和 [Windows 控制 Mac](collaboration/handy-device-check.html#apple71-pcmac) 分别测试。两台控制端经机主批准且可输入时，先取消交接并检查旧端仍可操作。再在旧端切到后台，由新端主动连接并确认。旧端应释放按键、不自动重连，新端保留配对。只读、临时、保护中、有文件传输或协同控制时均不得交接。
- [Android RC 9 控制 Mac](collaboration/handy-device-check.html#apple71-androidmac) 使用新版交接。[Android RC 8](collaboration/handy-device-check.html#apple71-androidmac-rc19) 只接收占用原因。旧版正在使用时，新端无法通过交接主动结束旧端桌面。
- Mac 进入「仅键鼠」并主动转发键盘。左右 Option + Esc 分别传递，单按 Esc 结束转发。核对本机保留键、输入法组词和焦点释放。
- 未经机主确认，不切换正式应用、不连接真实桌面。隔离测试只使用合成画面和按键。

## Apple 70 与 71 的移动控制和占用弹窗

分别打开 [iPad 与 Mac](collaboration/handy-device-check.html#apple71-pad)、[iPad 与 Windows](collaboration/handy-device-check.html#apple71-padpc)、[iPhone 与 Mac](collaboration/handy-device-check.html#apple71-phone)和 [iPhone 与 Windows](collaboration/handy-device-check.html#apple71-phonepc)。混合测试另选[移动 71 与 Mac 69](collaboration/handy-device-check.html#apple71mac69-pad)、[移动 69 与 Mac 71](collaboration/handy-device-check.html#apple69mac71-pad) 或[移动 71 与 Mac 65](collaboration/handy-device-check.html#apple71mac65-pad)。新旧版本的记录不互相替代。

- 先在离线列表核对重开后的名称、选中设备与横竖屏，再进入一台已授权的测试电脑。桌面、文件、仅键鼠三条路径分别进入和退出。
- 在空白测试文档用本机新复制的中文、换行和表情核对外接键盘 ⌘V 与虚拟键盘按钮。故意不允许剪贴板时，文档应保持不变。只记通过与否，勿记录剪贴板或文档内容。
- 分别试系统输入法和 Handy 的收起键。确认快捷栏保留，左右箭头折叠、还原。快捷键编辑器按当前系统打开，Windows 和 Mac 互不覆盖。电脑键盘的左右修饰键、导航键和小键盘参照[键位页](collaboration/keyboard-104-check.html)逐一核对。
- iPad 上从左上两个按钮分别起拖。检查信号格数与桌面 TCP 往返。展开侧栏才出现右上角的断开键。点开画面或鼠标，在面板外轻点应只关闭面板。遇到桌面占用提示，关闭后选中设备应保持不变。
- 测试慢速折返、键盘打开时的定位和缩放、拖动悬浮栏后原位置的点击。Windows 分辨率调整须在机主允许的专用桌面验证。已获使用许可的两台测试控制器才能进行桌面断开与切换测试。
- 模拟回环只核对文字、回执、按键、鼠标和协议。不据此判定实机系统输入、显示模式、锁屏、无线网络或视频性能通过。

## Apple 68 的键盘与右击

分别记录 [Windows 控制 Mac](collaboration/handy-device-check.html#apple68-pcmac)、[Mac 控制 Windows](collaboration/handy-device-check.html#apple68-macpc)、[iPad 控制 Mac](collaboration/handy-device-check.html#apple68-pad) 和 [iPad 控制 Windows](collaboration/handy-device-check.html#apple68-padpc)。先进入空白文档，再操作测试键。使用按键显示工具才能区分主键区与小键盘的同名按键。离线回放和本机网络回环不会在系统中按键或点按。

- 被控电脑打开本地小键盘检查页，选择[被控 Mac](collaboration/keyboard-104-check.html#mac)或[被控 Windows](collaboration/keyboard-104-check.html#windows)。点「开始检查」后，分别按主区和数字区的 1、斜杠和回车。收到独立数字区的按下与松开才能计数，兼容文字不计入。失焦或按 Esc 结束，结果只在本页显示。
- Windows 打开 Num Lock。Mac 端选择持续按键直通。比较两组数字、斜杠、回车和小数点。测试 `12.3+4-5*6/7`，再按小键盘回车。独立设置右 Ctrl 后核对左 Ctrl，按住键切到另一台桌面，切回检查释放。关闭 Num Lock 时单列 Windows 导航效果。
- 切回本地中文输入，候选期间 Caps Lock 不发到远端。确认只提交一次。组合操作试 `key RCTRL+NUMPLUS`。若使用旧版 Mac，含新专用键的多步操作应整组停下，不能先执行前半段。
- 收起被控 Mac 的 Handy 主窗口。等远端出现新画面后，在 Finder 空白处和桌面分别点一次右键。菜单应在光标位置出现一次。随后检查拖动、松开、失焦和断开。若使用控制端的 Control 点按兼容选项，应单独记录。
- 旧版另用 [Windows RC 19 控制 Mac 65](collaboration/handy-device-check.html#apple64mac65-pcmac-rc19)、[iPad 68 控制 Mac 65](collaboration/handy-device-check.html#apple68mac65-pad) 和 [iPad 64 控制 Mac 68](collaboration/handy-device-check.html#apple64mac68-pad) 记录。继续核对后台停发画面、闲置和原桌面恢复。正常的系统解锁由机主操作。

## Apple 67 的接入提示

从[移动 67 连接 Mac 65](collaboration/handy-device-check.html#apple67mac65-pad)、[移动 64 连接 Mac 67](collaboration/handy-device-check.html#apple64mac67-pad)或[两端均使用 67](collaboration/handy-device-check.html#apple67-pad)分别记录，避免把不同版本的实测结果合并。在仅键鼠或旧主机拒绝接入时，Apple 67 的连接入口只显示「暂时无法接入这台 Mac」，不弹出解锁指令或重新配对。主桌面已建立时继续按 Mac 65 的方式保护和恢复。检查[Windows 控制 Mac 67](collaboration/handy-device-check.html#apple67-pcmac)时，须分别记录 Windows 本地提示和 Mac 传送的画面。

## Mac 66 的输入法与启动

用 [Windows RC 18 控制 Mac 66](collaboration/handy-device-check.html#apple64mac66-pcmac)。在普通文本编辑器的空白文档中点入两行，确认候选框可以随文字插入点换行。按 Esc 取消后没有多余字符，确认后只出现一次。在不可定位的应用中，Windows 仍可使用上次点击的位置。切换标签后再点入，不能沿用旧设备的位置。不要用真实密码、私人内容或登录窗口测试。

无活动会话时再核对版本切换。旧版收在菜单栏，打开新版本后按 Esc，旧版应保留。再次打开时应再次询问。确认后等旧版正常退出，检查只有新版本自动接收。用同版重开核对窗口恢复和已有配对。

## Mac 65 的后台连接与唤醒

从 [Windows RC 17](collaboration/handy-device-check.html#apple64mac65-pcmac)、[iPad 64](collaboration/handy-device-check.html#apple64mac65-pad)、[iPhone 64](collaboration/handy-device-check.html#apple64mac65-phone) 或 [Android RC 8](collaboration/handy-device-check.html#apple64mac65-androidmac) 打开已配对的 Mac 桌面。保留机主原有亮度、锁屏和电源设置。

1. 在 Mac「共享本机 → 自动接收与配对」核对「远程控制期间防止闲置熄屏」。让控制窗口失焦，另测切到另一台设备，不移动鼠标。分别等过原有闲置熄屏时间，再切回原桌面。核对同一连接可继续操作，后台标签不接收画面。
2. 关闭应用内该选项，让显示器按系统设置熄灭。分别检查已配对的控制设备新接入、切回桌面和点按能否唤醒显示器。若系统同时锁屏，应只见纯黑画面，不能操作登录界面。在本机正常解锁，验证恢复的新画面和新输入。还原应用内选项。
3. 断开主桌面，保留监听、文件或仅鼠标连接。确认显示器恢复系统原有的闲置行为。真实整机睡眠和合盖另记。

## 构建 64 的现场复测

先在 [Windows](collaboration/handy-device-check.html#apple64-pcmac)、[Android](collaboration/handy-device-check.html#apple64-androidmac) 或 [iPad 63](collaboration/handy-device-check.html#apple63mac64-pad) 打开已配对的 Mac 64 桌面。让 Handy 留在菜单栏，Mac 本地停在另一应用。正常解锁后，确认远端从等待画面回到当前桌面。检查连接有无重新建立、能否立即移动鼠标、等待期间的动作有无重放。另测控制端切走后解锁，回到前台时再接收新画面。系统登录、实际解锁和真实桌面操作由机主在场确认。

在 [iPad 64](collaboration/handy-device-check.html#apple64-pad) 横竖屏分别从列表与标题菜单切换长短设备名。切换不能触发连接，已经完整显示的卡片应保持原位。再检查 [iPhone 64](collaboration/handy-device-check.html#apple64-phone) 和 iPad 上的「设置 → 快捷操作 → 快捷按钮」。试存右 Ctrl 加左方向键，重开后应仍为右 Ctrl。Mac 的「连接设置」和侧栏都能进入编辑。系统桌面切换、反向复制及撤权步骤见[双向控制](collaboration/apple-windows-controls.md)。

## 构建 63 的睡眠恢复

沿用构建 62 的熄屏和锁屏流程，另测整机唤醒后是否自动接收。分开记录新建连接和原有连接，机主无需调整密码或电源设置。入口包括 [Windows](collaboration/handy-device-check.html#apple63-pcmac)、[Android](collaboration/handy-device-check.html#apple63-androidmac)、[iPad](collaboration/handy-device-check.html#apple63-pad) 和 [iPhone](collaboration/handy-device-check.html#apple63-phone)。参见[唤醒恢复](apple-prototype.md#构建-63-的唤醒恢复)。

## 构建 62 的持续接收

分别记录显示器熄屏、系统锁屏、整机睡眠。检查 [Windows](collaboration/handy-device-check.html#apple62-pcmac)、[Android](collaboration/handy-device-check.html#apple62-androidmac)、[iPad](collaboration/handy-device-check.html#apple62-pad) 和 [iPhone](collaboration/handy-device-check.html#apple62-phone) 作为控制端的实际表现。锁屏后已有常用桌面和锁屏期间的新签名连接都要测。只显示等待画面，机主解锁后恢复原桌面。接电、电池各试一次。手动停止后不得自启。操作边界见[持续接收说明](apple-prototype.md#构建-62-的持续接收)。

## 构建 60 的连接切换与占用

本版包含构建 59 的多设备、文件和窗口改动。入口见 [Windows 控制 Mac 60](collaboration/handy-device-check.html#apple60-pcmac)、[移动 55 连接 Mac 60](collaboration/handy-device-check.html#apple55mac60-pad) 和 [双方构建 60](collaboration/handy-device-check.html#apple60-pad)。先确认测试设备和授权，再断开并立即重连。另一台设备保持连接时，应在「共享本机」看到拒绝的时间与具体原因，不中断原桌面。更换控制设备前先结束原桌面。保留在后台的桌面仍持有会话。

## 构建 59 复测入口

按[操作说明](apple-prototype.md)先检查本机快捷键、两个远控标签和独立文件设备选择，再执行[跨端切换检查](collaboration/apple-multisession.md)。请分别记录后台媒体、心跳、恢复是否重连、输入是否串到另一台设备。旧版被控端没有协商暂停时单列兼容结果。

用[真机验收页](collaboration/handy-device-check.html)选择实际构建与连接方向。测试键盘时，在被控端打开[左右键检查](collaboration/handy-keyboard-check.html)。核对 8 个修饰键各自的目标，先测默认键位，再测重叠映射和失焦释放。普通设备首次由机主批准，历史仅查看设备须由机主改权限。两类临时邀请分别走核对安全码和已配对身份。

Mac 上的 [Windows RC 9 双向回环](collaboration/apple-windows-controls.md)覆盖了真实协议、按键处理和合成接收目标。Apple 端没有操作 Windows 真机，也没有开启局域网发现。表中早期真机证据保留原版本，不计入构建 59 的现场通过数。

## 双向连接

| 场景 | 当前证据 | 还需核对 |
| --- | --- | --- |
| Mac 控制 Windows | Windows 交接确认实机显示、同一目标重连和鼠标点击。构建 28 通过本地输入与快速右键检查 | 新版中文选词、右键菜单、失焦释放、真实往返耗时 |
| Windows 控制 Mac | 双向实机测试图。A-004 已完成重新授权入口的模拟验证 | A-005 等待用户发起正式会话，记录首帧、点击、文字和同次共享重连 |
| iPhone 和 iPad 连接 Mac | 机主已用 iPad 47 连上 Mac 48，滚动或拖动时出现明显卡顿。构建 41 在两台独立模拟器各完成一次合成配对、旋转、断线与恢复。构建 40 的连续点击每台 81 次全部正确，详见[验收对照](apple-mobile-acceptance.md) | 可按[现场清单](#现场验收)开始真机试用。播放中窗外像素、持续更新率和 60 Hz 仍有差距。真机、iPad 多任务、温升和真实流量待测 |
| iPhone 和 iPad 连接 Windows | 两台模拟器各 6 项通过。使用 0.14 RC 1 的接收代码，包含画面或输入单独掉线、仅显示和双向文件 | 在真实 Windows 接收端逐一核对授权、主机分辨率、系统输入和同次共享重连 |
| 文件与第二台控制设备 | 只读、禁止越权、目录浏览、下载、重名上传和撤销通过本机合成检查 | 正式桌面下的独立传输、取消及主设备断开 |
| 组合与语音 | 多窗口归属、组合、可选语音版和中英文合成语音通过本地检查 | 真实麦克风和人工校对 |
| 手动剪贴板 | Mac 和 Windows 0.13 的内存回环验证纯文字及三种样式。0.12 只发送纯文字 | 双端系统剪贴板和目标编辑器的实际粘贴效果 |

## 构建 55

先检查[已配对设备和会话恢复](apple-mobile-acceptance.md)，再开始性能验收。移动端最低 iOS 或 iPadOS 15.0。Mac 的接收功能需要 macOS 14 或更新系统。请一次只运行一份 Handy 接收端。

- **Mac 接收**　应用启动时按系统已授权的范围等待。首次或旧版升级后，双方核对一次安全码，机主选择「安全码一致，配对并记住」。之后由已保存的设备签名认证，停止接收、切页、收起窗口与退出后重开不清除配对。选择「仅允许本次」不会新增长期记录。机主可取消配对或关闭自动接收。
- **iPad 桌面**　普通字号和足够大的窗口默认全屏。左上角信号提供网络往返、下载、接收帧率和画面调整。右侧把手展开竖条。支持显示或隐藏光标、三档体感、键盘跟随目标系统切换快捷键。原布局仍可从「更多」切回。
- **切换应用**　iPhone、iPad 暂停画面、释放按键、保留桌面会话和配对步骤。短暂离开优先沿用原连接。若连接已断且允许自动重连，仅对原配对设备执行受限恢复。新连接显示首帧后需要点「继续控制」。不会重发未完成输入、自动确认配对，或自动重试文件操作。
- **性能**　[新一轮逐帧分析](collaboration/apple-windows-video.md)在模拟器观察到接收和解码每秒 60 帧、显示副本每秒约 57 至 58 帧。整体下载、真实回显和实体屏幕同时达标仍需实机复测。

## 构建 54

Mac 标准版和离线语音版使用同一款黑底金色 Handy 图标。菜单栏使用单色标记。标准版最低 macOS 13.0，语音版最低 13.4。移动包仍支持 iOS 和 iPadOS 15.0，沿用 53 的平板布局。

1. 在 [iPad 53 连 Mac 54](collaboration/handy-device-check.html#apple53mac54-pad) 或 [iPhone 53 连 Mac 54](collaboration/handy-device-check.html#apple53mac54-phone) 下先只更换 Mac。核对应用图标和菜单栏图标。等待连接时收起主窗口，检查新请求是否回到主窗口供机主核对。
2. 没有活动会话时，按[接收端钥匙串复测](apple-prototype.md#mac-菜单栏与接收端钥匙串)单独记录首次和再次启动接收的弹框次数。同次授权复用仅适用于 Mac 接收身份，停止接收仍撤销本次共享。
3. 继续按 53 的顺序检查连接、性能及布局。支持 [47 与 Mac 54](collaboration/handy-device-check.html#apple47mac54-pad)、[52 与 Mac 54](collaboration/handy-device-check.html#apple52mac54-pad) 和[两端 54](collaboration/handy-device-check.html#apple54-pad)。系统授权提示、收起后真实会话连续性和实显指标均待现场确认。

## 构建 53

**先比较传输，再核对布局。** iOS 和 iPadOS 仍从 15.0 起支持。升级前核对已安装的版本、保留观察记录，分开测发送端和查看端。

1. 保持 [iPad 47](collaboration/handy-device-check.html#apple47mac53-pad) 或[移动 52](collaboration/handy-device-check.html#apple52mac53-pad)不变，先只更换 Mac。最高 1080p、60 帧，自动 4096 kbps。依次移动鼠标、滚动、拖窗、停留在小字上、播放全屏视频。复用相同的测试内容检测 [iPad 53](collaboration/handy-device-check.html#apple53-pad) 和 [iPhone 53](collaboration/handy-device-check.html#apple53-phone)。
2. 同一网络下先测 [Android 看 Windows](collaboration/handy-device-check.html#apple53-androidpc)，再测 [Android 看 Mac](collaboration/handy-device-check.html#apple53-androidmac)、[iPad 看 Windows](collaboration/handy-device-check.html#apple53-padpc) 和 [iPhone 看 Windows](collaboration/handy-device-check.html#apple53-phonepc)。确认同一段视频的任意连续一秒总下载低于 700 KB/s、物理输入回显低于 30 ms、屏幕持续实显 60 Hz。缺任何一项都保留为待测。[构建 52 的分段数据](collaboration/apple-windows-video.md)仅用于定位瓶颈。
3. 核对 [iPad 界面](collaboration/handy-ui-alignment.md)的首页筛选、底部输入、全屏把手和分屏恢复。分别检查 [Mac 看 Windows](collaboration/handy-device-check.html#apple53-macpc)、[Windows 看 Mac](collaboration/handy-device-check.html#apple53-pcmac) 的批准、撤权、首帧、落点、中文输入和重连。

## 构建 52

**安装包核验后按下列顺序复测。真实全屏视频的三项指标仍待同轮验证。** Apple 移动端最低系统为 iOS 15.0 或 iPadOS 15.0。请保留旧端的实测记录，并在更新前确认当前安装版本。

1. 先用 [iPad 47](collaboration/handy-device-check.html#apple47mac52-pad) 或[移动 51](collaboration/handy-device-check.html#apple51mac52-pad)看 Mac 52。固定连续运动素材、自动 4096 kbps 和最高 1080p 60 帧。核对边界、运动与停止后的清晰度，再换[移动 52](collaboration/handy-device-check.html#apple52-pad)对比。
2. 依次测 [Android 看 Windows](collaboration/handy-device-check.html#apple52-androidpc)、[Android 看 Mac](collaboration/handy-device-check.html#apple52-androidmac)、[iPad 看 Windows](collaboration/handy-device-check.html#apple52-padpc)和 [iPhone 看 Windows](collaboration/handy-device-check.html#apple52-phonepc)。同一视频、同一网络和相同观测时段下比较。见[发送与播放分段](collaboration/apple-windows-video.md)。
3. [Mac 看 Windows](collaboration/handy-device-check.html#apple52-macpc)先测常规连接下的离线改名、仅自己可见的代号与双向同意。再用 Windows 限时邀请逐项验证不同授权范围。临时访客不自动重连、不新增配对、不参与命名同步。另测 [Windows 看 Mac](collaboration/handy-device-check.html#apple52-pcmac)的常规授权、首帧、点击、文字和同次共享重连。Mac 暂无临时接收入口。

[第 11 稿](collaboration/handy-ui-alignment.md)标出名称、共享发现与临时邀请的入口。下方按构建保留已有证据。

## 构建 51

**可以开始复测，暂未通过性能验收。** Windows 0.15 RC 5 与 RC 4 共用 PC 连接方式。RC 5 的移动视频刷新变动用于 Android 常规桌面。 先保留 [iPad 47](collaboration/handy-device-check.html#apple47mac51-pad)对比 Mac 51。使用同一显示比例和 4096 kbps 自动模式，无需修改系统分辨率。若已是 [49](collaboration/handy-device-check.html#apple49mac51-pad) 或 [50](collaboration/handy-device-check.html#apple50mac51-pad)，可留在现有移动版。安卓看 Mac 请记录[四角与停止后清晰度](collaboration/handy-device-check.html#apple51-androidmac)。

- Mac 共享端遇到一次明确的无错误跳帧，保留已建立的视频链，下一帧继续，不对缺帧发送或确认。首帧失败、连续跳帧和错误仍走保护流程。合成对照已排除该路径造成的长期 JPEG 停留。真实旧会话原因待查。
- [iPad](collaboration/handy-device-check.html#apple51-padpc)、[iPhone](collaboration/handy-device-check.html#apple51-phonepc)和 [Mac](collaboration/handy-device-check.html#apple51-macpc)连接 Windows 时可查看主机上报的编码、帧率和回退原因。仍须与本机接收及实显分别核对。Windows 对接和回报方式见 [A-021](collaboration/apple-windows-video.md)。
- 使用[第 10 稿交互预览](collaboration/handy-ui-preview.html#tablet-small-S6)对齐横竖屏与模式切换。全部[测量与限制](apple-mobile-acceptance.md#构建-51-的单次跳帧对照)单列。验收要求是在同一轮全屏视频中持续实显 60 Hz、输入到回显低于 30 ms、总下载低于 700 KB/s。

## 构建 50

先更新 Mac。保留原客户端可以单独比较发送端。移动 47 需手选「自动」和 4096 kbps，移动 49 和 50 默认用「自动均衡」。Mac 选「最高 1080p」和 60 帧上限。核对实际发出的宽高，系统显示比例无需调整。Mac 标准版最低 13.0，离线语音版最低 13.4。两种移动包均支持 iOS 和 iPadOS 15.0 起的设备。

构建 50 沿用 49 的界面、移动接收代码与协议。Mac 对连续指针和小范围滚动收紧了下一次发送的等候时间。只在协商分路、60 帧、至少 4096 kbps、上一次确认延迟短且队列轻时生效。首次整图、静止桌面、积压和慢连接仍按原策略等待。

- [移动 47 与 Mac 50](collaboration/handy-device-check.html#apple47mac50-pad)和[移动 49 与 Mac 50](collaboration/handy-device-check.html#apple49mac50-pad)分开存。升级两端后用 [iPad](collaboration/handy-device-check.html#apple50-pad)、[iPhone](collaboration/handy-device-check.html#apple50-phone)和 [Android](collaboration/handy-device-check.html#apple50-androidmac)核对四角、清晰度、连续滚动、拖动和全屏视频。
- [iPad 连接 Windows](collaboration/handy-device-check.html#apple50-padpc)时无需经由 Mac。按 [A-021](collaboration/apple-windows-video.md)先核对画面策略及主机实际回报，再比自动、视频与办公。
- [构建 50 对照结果](apple-mobile-acceptance.md#构建-50-的发送与换图)和[逐轮数据](benchmarks/apple-mac-clock-50.json)仅覆盖合成回环。实机 60 Hz、每秒总下载低于 700 KB、操作回显低于 30 ms 仍需在同一时段测量。

## 构建 49

**本轮范围。** Mac 按 Windows 端的功能与协议适配。Windows 团队主导桌面界面设计。Mac 主屏共享默认最高 1080p、60 帧/秒，连续采集只保留最新待处理画面。用户可以改回 30 帧/秒或原始像素。控制端默认使用自动档与 4096 kbps。Mac 上叫「自动平衡」，iPhone 和 iPad 上叫「自动均衡」，已经协商视频和在线调整时可切换画面策略。

**连接入口。** 「我的电脑」可固定常用地址。只选设备不会发起连接。Mac 在「共享本机」里开启接收，另有「扫码配对」入口。iPad 可以直接连 Windows，在 Windows 上打开正式接收端即可，Mac 无需转发。首次配对仍需双方核对。

**移动控制。** iPhone 和 iPad 最低系统版本为 15.0。显示与控制时默认鼠标模式，关闭鼠标后只在本机移动和放大视野。竖屏有足够空间时分开展示画面、手势区和平台快捷键。直接触摸、浮动触控板和光标大小见「更多 → 光标与体感」。操作顺序和窄屏入口对照 [Android 与 Apple 功能表](collaboration/handy-ui-alignment.md)。

**验收范围。** [iPad 复测单](collaboration/handy-device-check.html#apple49-pad)按构建区分记录。优先复测同一台 Mac 和 iPad 上的滚动、拖窗、鼠标，再单独记录全屏视频的流量、显示和输入延迟。机主确认的互通记录属于构建 47 与 48。49 在两台真机上仍待复核。

[Apple 49 的分段结果](apple-mobile-acceptance.md#构建-49-的视频与交互复测)同时给出画面接收、图层、输入、流量与较小发送尺寸。iPhone、iPad 连接 Windows 的功能回环、视频策略、第一张视频与弱网结果见 [A-021](collaboration/apple-windows-video.md)。[真机验收表](collaboration/handy-device-check.html#apple49-padpc)已按对端版本和画面策略分组。移动选择「自动均衡」，桌面选择「自动平衡」，协议值一致。

## 构建 48

**真机试用。** 机主在处理旧版签名对应的两项授权后，确认 iPad 47 可以连接 Mac 48。滚动网页、拖动窗口或移动指针时，用户观察到约 6 帧/秒，未达到交互要求。该数值来自现场反馈，未同步记录采集、编码、传输和绘制阶段。全屏视频须在同一时段核对下载低于 700 KB/s、时延低于 30 ms 和 60 Hz 三项要求。

**Mac 共享页。** 录屏与辅助功能各自显示当前进程的检测结果。机主能先选主屏幕和键鼠，点「开始接收」或「接收并显示二维码」时再检查所选权限。任一必要权限未生效时不能开始接收，也不能擅自缩减范围。遇到系统已允许、应用仍未生效，请[核对当前版本的授权](apple-prototype.md#系统已允许handy-仍提示权限未生效)。切换到真实桌面须双方确认。

- [原生窗口检查](../scripts/MacEntryCheck.swift)在 600 × 490 和 960 × 640 点检查选项、按钮和权限变化。用替代的授权结果和接收器核对刷新、失效时拒绝启动、收到请求时收起二维码、停止后撤销。实际系统授权仍需机主核对。
- [移动入口](collaboration/handy-ui-alignment.md#首次连接与再次连接)扩展扫码、图钉和设备菜单的点按范围。在隐藏的 UIKit 窗口检查六种尺寸、首次使用和四档字号，分别运行常规路径与 iOS 15 布局。标准版和语音版的设备包均以 iOS、iPadOS 15.0 为最低版本。
- Swift 共 300 项，281 通过、19 跳过、零失败。与 Windows 0.14 RC 1 的 22 项本机加密互通检查通过。以上不涵盖真实 Mac 屏幕、实机点击、中文输入或双机帧率。选用[移动 47 与 Mac 48](collaboration/handy-device-check.html#apple47mac48-pad)或[两端 48](collaboration/handy-device-check.html#apple48-pad)分别记录。

## 构建 47

**固定地址和重连**　同一套移动界面连接 [Mac 47 和 Windows 0.14 RC 1 的主机代码](apple-mobile-acceptance.md#同一套移动界面连接-windows-主机代码)。两种尺寸、两档网络、两种主机共 8 组本机合成测试通过。每组只配对一次，断线恢复后旧菜单不能误发。新建客户端能取回固定地址。使用内存身份，系统钥匙串提示仍待正式签名应用核对。

[Apple 9473e36](https://github.com/CroissanTTs/handy/tree/9473e36daf95a5fc95a7c2e34131fa0c845e195a) 修复了横屏工具栏遮挡桌面左上角的问题。可开始真机功能试用，性能和跨端体验仍待复测。参考[横屏对照](collaboration/handy-ui-alignment.md#横屏时核对桌面左上角)与[单独记录](collaboration/handy-device-check.html#apple47)。保留原有协议、连接流程和按键分布。

- **复现与回归**　750 × 382 点窗口、1080p 等比画面下，构建 46 能命中桌面，但工具栏边角降低了测试色块的蓝色读数。47 缩短工具栏后读数从 147 恢复到 255。沿用原有坐标与阈值。[原生离屏检查](https://github.com/CroissanTTs/handy/blob/9473e36daf95a5fc95a7c2e34131fa0c845e195a/scripts/UIKitLayoutCheck.swift#L502-L525)同时核对颜色、触摸目标和空白区域。常规与兼容布局各通过 12 种尺寸，其中 9 种检查短横窗工具位置。
- **检查范围**　Swift 300 项，281 通过、19 跳过，iOS 15 目标类型检查通过。Mac 原生窗口、与 Windows 0.14 RC 1 的 22 项本机加密互通、33 项打包及兼容性测试通过。22 项模拟器触摸测试只完成编译。没有据此更新手机、平板或真机的速度。
- **本机产物**　标准版位于 `build/Apple-047`，语音版位于 `build/Apple-047-Voice`。四个应用的签名要求与各自的 46 一致。Mac 标准版最低系统 13.0，语音版 13.4，接收功能需要 14。iPhone 和 iPad 共用移动包，最低系统 15.0，可使用窗口模式。4 项离线语音测试通过，未使用真实麦克风。

## 构建 46

[Apple e2e10e3](https://github.com/CroissanTTs/handy/tree/e2e10e35b6e4a624d5b4dac215ccf489c16dcb20) 在展开工具栏里复用统计按钮。**可开始真机功能试用。跨设备性能和四端界面仍待验收。** 打开[第 5 稿的 S6 对照](collaboration/handy-ui-alignment.md#同一处看状态点开看详情)或[单独记录构建 46](collaboration/handy-device-check.html#apple46)。未改变 45 的正常连接协议。

- iPhone 竖屏优先保留两行网速。宽屏与 iPad 有余量时多显示界面接收帧率。极窄窗口和辅助大字保留图标。三种状态都能打开完整统计。Mac 在目标地址旁保留接收帧率，宽窗增加分辨率和编码。仅控制、纯文字不展示帧率。
- Swift 299 项，280 通过、19 项依赖外部条件而跳过、零失败。已构建 macOS 预览，使用模拟器 SDK 按最低部署版本 iOS 15.0 检查核心、预览和应用类型，并验证 Mac 隐藏窗口。与 Windows 0.14 RC 1 固定代码的 22 项本机加密回环通过。打包、快捷键和窗口等配套检查 33 项通过。可移植测试现在包含实际的页面类型、图块常量与会话标识校验。
- 17 种尺寸分别检查展开和收起。UIKit 当前及 iOS 15 兼容布局各测 12 组会话、4 种输入用途、5 个短横屏，以及 6 个宽度下的两种放大字号。Mac 在 900、899、800、799、600、960 点间切换，确认状态、全屏和断开不重叠。22 项触摸用例仅完成编译，不计入模拟器通过数。
- 本机标准版位于 `build/Apple-046`，离线语音版位于 `build/Apple-046-Voice`。验签和设备族通过。两种 Mac 包最低系统分别为 13.0、13.4，Mac 接收功能需 14。移动包支持 iPhone 和 iPad，最低 15.0，支持窗口模式。两端各自的签名要求与 45 相同。语音版 4 项检查通过，未采集真实麦克风。
- 局部视频只供[单独编译的回环实验](apple-mobile-acceptance.md#局部视频的加密回环)。两个版本的四个可执行文件均未包含实验协议名。模拟器和真机表现仍按[实际测量版本](apple-mobile-acceptance.md)记录。

## 构建 45

[Apple 960f62c](https://github.com/CroissanTTs/handy/tree/960f62c1e754c005f214f2986d2002864521e0e6) 给 iPhone 和 iPad 的软键盘增加与 Android 顺序一致的 15 个编辑键。打开「虚拟键盘」，横向滑到回车。退格先改本机组词。复制和粘贴只向所选电脑发按键，按目标使用 ⌘ 或 Ctrl。纯文字模式没有功能条。详情见[两端入口](collaboration/handy-ui-alignment.md#键盘展开时的操作)。

- UIKit 离屏检查复现并修复两处问题。退格清空整段组词后，测试直接调用已禁用的删除按钮，曾额外收到一次删除。现在禁用回调和未确认组词均不会向远端发编辑键。剩余 568 × 52 点时，原输入框和「完成」超出下缘 25.5 点。短窗口改用单行。同一输入框连续切换 7 种尺寸，功能条切换 8 次宽度并滑到回车。默认和 iOS 15 兼容路径均通过。真实键盘高度、候选栏和触摸仍待确认。
- 验证了中文和表情、候选取消、超长文字拒绝、纯文字限制、按键释放、失焦、换帧、撤权与重连。默认 Swift 测试共 284 项，265 项通过，19 项依赖专项环境，零失败。另通过 Mac 预览、iOS 15 类型检查、AppKit 离屏检查和 22 项 Mac 与 Windows 0.14 RC 1 本机合成加密回环。各套件有重叠。22 项移动触控测试完成编译，待逐台运行。
- [交互稿](collaboration/handy-ui-preview.html)通过 344 组布局与状态检查、16 组电脑端菜单对照及 28 组入口布局检查。[真机记录](collaboration/handy-device-check.html#apple45)按 7 个方向和 6 个宽度核对版本隔离、填写和对照。**可开始真机功能试用，暂缓签收性能和跨端一致性。** [测量版本和结果](apple-mobile-acceptance.md)单列。
- 本地开发签名包位于 `build/Apple-045` 和 `build/Apple-045-Voice`。两种 Mac 包的签名要求分别与 44 一致，最低系统分别是 macOS 13.0、13.4。移动包均支持 iOS / iPadOS 15.0 起的 iPhone 和 iPad，没有强制全屏。语音版通过 4 项离线检查。尚未在实际设备确认系统输入法、钥匙串提示、语音识别和权限。

## 构建 44

[Apple fba4f9f](https://github.com/CroissanTTs/handy/tree/fba4f9f8579cec7f69a3289c70e893ecf8bea534) 将 Mac「画面」和「键盘」移到会话主栏。顺序按 [Windows 0.14 RC 1 的会话栏](https://github.com/CroissanTTs/handy/blob/ef2c237/windows/pc_viewer.py#L185-L236)核对，详见[第 4 稿](collaboration/handy-ui-alignment.md)。移动端保留右下输入和「快捷键」。Mac 捕获和传输与构建 43 相同。**适合开始真机功能试用。模拟器新版回归与实际设备性能仍未签收。**

- 在隐藏的 Mac 会话中来回切换 960、900、899、800、799、600 点宽。模拟系统进入和退出全屏，分别检查按键顺序、宽度和可见范围。最初在 600 点时「断开」只剩省略号，800 点时「剪贴板」被压到 47 点。辅助工具移到目标地址旁，按窗口宽度依次使用图文、完整名称、图标。全屏状态保留完整的「退出全屏」和「断开」。检查了四种用途、等待新画面与键鼠撤权。
- 默认 Swift 测试 284 项，265 项通过，19 项需要指定联调端或语音环境，零失败。Mac 预览、iOS 15 类型检查、AppKit 离屏检查与 UIKit 两套布局通过。Mac 与 Windows 0.14 RC 1 的本机加密回环通过 22 项。两套测试有重叠，不合并计数。
- [交互稿](collaboration/handy-ui-preview.html)通过 344 组浏览器布局及状态检查，另核对 16 组电脑端用途、字号和宽度组合。[真机记录页](collaboration/handy-device-check.html#apple44)通过 7 个方向 × 6 档宽度。构建 42、43、44 的记录独立，Android 只使用自己的版本记录。
- 标准包 `build/Apple-044` 与可选离线语音包 `build/Apple-044-Voice` 已在本地签名。两种 Mac 包的签名要求均与各自构建 43 一致，移动包支持 iPhone 和 iPad。语音版单独通过 4 项离线检查。尚未通过新版真机试用确认系统钥匙串提示次数。

## 构建 43

[Apple 458a14a](https://github.com/CroissanTTs/handy/tree/458a14a6ed3a5703f9adc7adde16db9b01fa14dd) 调整 Mac 发送连续小幅画面变化的时间间隔。沿用构建 42 的移动业务代码、界面与通信协议。**可试用真机功能。暂缓签收性能与跨端一致性。**

- [Mac 发送复测](apple-mobile-acceptance.md#构建-43-的-mac-发送复测)共 18 次。无界面合成代码页的正式上限仍为每秒 30 次，构建 43 在两类素材上共六轮均达到上限。实验组每秒 59.44 次是 Mac 发送中位数。正式包不含实验上限。未将该结果计为移动端、真实采集、视频播放或屏幕显示性能。
- 标准包位于 `build/Apple-043`，离线语音包位于 `build/Apple-043-Voice`。每套内有 Mac 应用和通用移动包。开发签名要求与各自的 42 版一致。Mac 最低系统分别为 13.0 和 13.4，两个移动包均支持 iOS / iPadOS 15.0 起的 iPhone 和 iPad，未限制全屏运行。请由机主确认真机、授权与安装。
- 默认 Swift 检查共 284 项，通过 265 项，19 项需要专项环境，零失败。Mac 预览、iOS 15 类型检查和 Mac 离屏操作通过。另行通过 Mac 与 Windows 0.14 RC 1 的 22 项本机合成加密回环、4 项离线语音检查与 20 项测量工具测试。按各自套件报告，含重叠覆盖。
- [跨端记录](collaboration/handy-device-check.html#apple43)保留 42 的独立入口，支持 Android 0.14 RC 2 控制 Windows 的常规桌面，能比较同一操作。离线验证了 42 组记录页、344 组交互稿。仍需逐台核对用户设备、横竖屏和桌面窄窗。模拟器数据只按实际测量版本归档。

## 构建 42

[Apple a5c6f72](https://github.com/CroissanTTs/handy/tree/a5c6f724572e146e16238e339598b7edd224d679) 按 [Android 0.14 RC 2 与 Windows 0.14 RC 1 对照表](collaboration/handy-ui-alignment.md)调整本机交互，沿用构建 41 的接收端、画面协议和 30 次/秒上限。**可开始真机功能试用。性能、真实输入法、触感和跨系统体验仍需验收。**

- [手机与平板操作](apple-prototype.md#iphone-与-ipad-操作)包括短横屏工具栏、常驻输入入口、按受控系统切换的快捷键、三档光标和全屏触控板的长按反馈。Mac 沿用宽窄窗口布局。「快捷键」和移动端共用按键定义。试用时请按方向打开[真机记录页](collaboration/handy-device-check.html)，分别在 Mac、Windows 上核对实际效果。
- 标准版位于 `build/Apple-042`，离线语音版位于 `build/Apple-042-Voice`。每套都含 HandyMac 和 HandyMobile。Mac 最低系统分别为 13.0 和 13.4，开发签名身份及签名要求与构建 41 对应版本一致。两套移动包通过签名、权限、最低系统与设备族检查，支持 iOS / iPadOS 15.0 起的 iPhone 和 iPad，不要求全屏。实际设备可用性按[安装前核对](apple-prototype.md#现场安装前核对)单独判断。
- Swift 默认检查共 282 项，263 项通过，19 项需要专项环境，零失败。Mac 预览与 iOS 15 类型检查通过。另行通过 22 项 Windows 0.14 RC 1 与 Mac 本机加密回环、4 项离线语音测试，7 份资源和 50,257 行词表核对一致。不同套件含重叠测试，分开计数。
- Mac 离屏核对 600、960 点宽度与 799/800 点切换。两条 UIKit 布局路径均检查快捷键、输入法组词、手动草稿、手势区和局部窗口。移动端 21 项界面测试已完成编译，尚待本构建逐台运行。四端离线交互稿通过 344 组浏览器检查，验收单另通过 36 组。网站演示和离屏排版不能替代原生触控与设备授权。

[验收对照](apple-mobile-acceptance.md)逐项注明实测版本。构建 41 的连接结果与构建 40 的视频结果不作为 42 的复测结果。

## 构建 41

[Apple ad89781](https://github.com/CroissanTTs/handy/tree/ad897810f28056d409b5d4649ed2cd2ebcebff25) 保留构建 40 的显示通道和输入协议。iPhone 和 iPad 都可以作为控制端直接连接 Windows 或 Mac。首次确认设备的操作留给机主。

- 本机标准版在 `build/Apple-041`，可选离线语音版在 `build/Apple-041-Voice`。每版都有 HandyMac 和 HandyMobile。Mac 最低系统分别为 13.0 和 13.4，严格验签通过，两版的开发签名身份与签名要求分别和构建 39 一致。两个移动包通过签名、权限及最低系统版本检查，支持 iOS / iPadOS 15.0 起的两个设备族，不要求全屏。安装前可[按设备族核对登记与就绪状态](apple-prototype.md#现场安装前核对)。两端语音资源通过 7 项摘要核对，重新生成的 50,257 行词表一致，4 项离线语音测试通过。未在真机安装。
- 依据 [W-026](https://github.com/CroissanTTs/handy/blob/1de03b6/docs/ipad-handoff.md)，在 [构建 39 基线](https://github.com/CroissanTTs/handy/tree/afccd2c)的独立副本应用 21 个文件的改动，检查补丁与改后文件摘要。Swift 默认检查 257 项中 238 项通过，19 项需要专项环境。另通过 16 项移动打包检查、15.0 的设备目标和两套布局检查。随后逐项合入新版本，保留构建 40 的性能和界面改动。
- 构建 41 的 Swift 默认检查共 273 项，254 项通过，19 项留给回环或语音专项运行。无签名 arm64 设备目标的应用清单与可执行文件均标为 15.0，设备族同时包括 iPhone 和 iPad。首轮通过 32 项打包及相关脚本检查和 12 项测量工具检查。后续使用 [abafce2](https://github.com/CroissanTTs/handy/tree/abafce2782a32315a6cba542851eca2ed0cf8e63) 单独复查移动打包与设备核对 22 项、清理 11 项、测量工具 14 项，均通过。
- 按[双方界面评审](collaboration/handy-ui-alignment.md)调整 Apple 的指针、工具栏与输入。Mac 的全屏和断开互相独立，会话在 800 点宽时保留「组合与语音」，再缩窄显示「操作」。首轮缩到 799 点时工具栏消失，改用同一个标签样式按宽度选择图文后，800 → 799 → 600 → 960 点的离屏检查通过。
- Mac 与 Windows 0.14 RC 1 的 `--rc14` 共 22 项通过。另用 Windows 0.13 RC 4 的 `--rc13-4` 复查，20 项通过。Windows 0.12.0 RC 1 的 `--rc`、`--rc-media` 和 `--rc-rate` 分别通过 6、14、3 项。原有 v3 受控端的桌面、触摸和控制器重连另通过 3 项。各组存在重叠。UIKit 用两套布局分别检查了 6 种文件页尺寸、10 种桌面尺寸及 4 种用途。额外模拟输入权变更、断线和恢复确认，旧菜单无法开启直输、批量编辑或语音，也不能发送。主动恢复后新菜单只发一次新文字。
- 首次在 iPad 模拟器跑 Windows 0.14 的断线用例时，旧工具覆盖了主机的能力清单。缺少 `input-v1` 时客户端保持只读，预设的键鼠事件未发出，测试没有触发断线。现在保留接收端声明，分别切断画面和输入两条 TLS 连接。断线前按住键鼠并更新流量限制，重连要有新的绑定和相同的流量限制，确认继续前不得发输入。
- iPhone 和 iPad 各通过 16 项不同的原生界面检查，涵盖输入、旋转、只读、拖动、缩放、文件、统计、合成邀请和固定地址。直连偏好和邀请在重启后清除，固定地址保留。
- iPad 首轮检查兼容输入菜单时，自动化用例在弹窗退出前就锁定了单行输入框。等待「发送」出现，再按标识查找多行编辑器后，两套布局均通过横竖屏切换与草稿核对。全屏限制仅用于模拟器旋转用例，产品允许使用窗口。
- iOS 15.0 与 iPadOS 15.0 的原生系统、相机、局域网授权和实际连接均待真机验证。新系统中强制选择兼容布局只能验证这条代码路径。构建 40 的性能数据独立保留。
- [60 Hz 素材专项与局部视频](apple-mobile-acceptance.md#构建-41-在-60-hz-素材上的表现)中，iPhone 和 iPad 都按两档上限各测三轮。保留正式发送上限时每秒发送中位数为 27.38 和 27.44 次，仅在实验副本放宽上限后为 51.13 和 51.38 次。对方常规入口为 59.88 次。未达到同等更新率，也没有验证屏幕实显或真机温升。局部视频只完成离线合成。

## 构建 40

本版仅用于模拟器测量和源码对照，没有单独导出签名包。

- [7e405a4](https://github.com/CroissanTTs/handy/tree/7e405a4) 是这次测量使用的源码。只在显示连接选中 `handy-pc-tiles-v1` 后启用无损字典图块，输入继续用 `handy-pc-v4`。有损画面和尺寸变化重置缓存。分路 H.264 最多同时等待 8 个确认，按字节预算继续限制。解码失败时清退旧预测帧，重新发送完整画面。未开启 Android 的专用协议。
- 以 [Windows 0.14 RC 1](https://github.com/CroissanTTs/handy/tree/ef2c237) 运行 `scripts/check-apple-windows.py --rc14`，20 项本机合成检查通过。含 Apple 控制 Windows、Windows 控制 Mac、只读、分路输入、重连、文件与撤权、内存剪贴板及解码失败。让发送端先发出 5 张尚未确认的视频，连续两次反馈失败再迟到一次确认，整屏 JPEG 和后续字典图块恢复正常。
- Swift 默认回归共 272 项，253 项通过，19 项留给单独的回环或语音环境，0 失败。Mac 预览与 iOS 类型检查通过。另通过 AppKit 离屏检查、UIKit 的 10 种桌面尺寸与 4 种输入模式、6 种文件页尺寸、9 项移动端测量工具检查和 26 项构建、签名、清理及语音脚本检查。
- iPhone 原生界面 8 项通过。iPad 分别验证收起工具栏后的三项输入、只读隐藏、窗口变窄、直输与草稿分离、旋转、拖动中改变画面尺寸。一次全屏复测在第二次调整尺寸时未读到窄布局，固定测试开关的位置并等待尺寸状态后通过。生产 App 没有强制全屏。
- [12 组最终模拟器结果](benchmarks/apple-mobile-40.json)附有素材摘要和 iPad 首轮全屏补充记录。性能结论以[同一时间窗的对照](apple-mobile-acceptance.md)为准。上述证据均未使用个人桌面或真实设备授权。

## 构建 39

- 对应提交 `7ac2e02`。本机标准版在 `build/Apple-039`，可选语音版在 `build/Apple-039-Voice`。每版含 HandyMac 和 HandyMobile。两版 Mac 的开发签名身份和签名要求都与 38 一致。两个 iOS 16+ arm64 包均通过开发签名、权限和 iPhone、iPad 设备族检查。语音版另核对 7 个资源的摘要、50,257 行词表和 4 项离线语音测试。未安装到真实移动设备。
- 按 [W-025](collaboration/apple-status.json) 改为[查看被控电脑已开放的位置](apple-prototype.md#查看被控电脑已开放的位置)。控制端打开文件页自动核对权限，保留多选、逐个传输和实际保存回执。被控 Mac 沿用本次共享的本地选择，只向核对通过的主设备开放。停止接收后撤销。未引入跨次共享的磁盘授权记录。
- 先在隔离的 `8d11e67` 副本核对补丁与原始字节，Windows `2f49fcc` 合成回环 7 项通过。随后使用本次 Apple 提交对照该 Windows 版本，11 项通过。完整会话核对 12 条独立的文件认证连接，含恢复已保存的只读授权、改为可写、只读卷、保存回执、撤权与显式刷新。仅文件的会话还检查首次配对、重新打开、身份变化、跨目录多选、重名保存和传输中途撤权。控制端没有发送申请或自动重传。另测 `3999bd4`、`caefa12` 和 `952fc75`，分别通过 9、9 和 6 项。
- 撤销设备级权限后，即使两种权限的根目录都叫 `transfer`，旧选择也不能直接落到仅传输目录的授权下。Swift 回归用例修复前有 5 处断言失败，修复后通过。Windows 合成回环中，第一份保存后收回权限，第二份中止于认证后的范围核对，第三份未开始。刷新后只有第一份新增文件。
- Swift 默认测试 257 项，238 项通过，19 项需另配对端或语音资源，0 失败。Mac 离屏验证两种窗口大小、文件授权和停止共享。UIKit 隐藏窗口的 6 种文件页尺寸均通过只读、撤权和恢复流程，另覆盖 10 种桌面尺寸和 4 种模式。签名、清理和增量编译清单测试 25 项通过。
- 额外回环分四组串行跑完，分别通过 5、9、5 和 18 项，含文件中断、模拟输入、视频、流量和重连。0.12 媒体回环另通过 14 项。分组与其他测试有重叠，不累加为 Swift 用例数。
- 测试提交 `9b3c374`。iPhone 17 Pro 模拟器在 iOS 26.5 上通过文件页的多选、只读、撤权、恢复操作。iPad Pro 11 英寸使用 iOS 26.5 模拟运行时单独验证文件模型的 5 次读取，包含失效后清空选中项。为控制负载没有启动完整 iPad 系统，iPad 的触屏及横竖屏仍待实测。
- 测试提交 `ff1f164`。Windows 0.13 RC 4 `0b9e163` 本地合成 TLS 19 项通过。两次桌面连接均选中 `handy-pc-v4`。首次直接混用 v4 握手与历史 v3 样本，有 6 个回放被拒绝。现在仅样本回放的临时监听器使用 v3，并对照实际认证通道。独立文件上传、下载不计入桌面流量。Apple 端未启用 Android 的区域视频。

## 构建 38

- 应用提交 `c804c53`，设备打包脚本 `2a1eb44`。标准与可选语音版的 Mac、iPhone 与 iPad 均已生成本机开发签名包。核对了签名、描述文件、最低系统版本和两个移动设备族。未注册新设备或安装。Mac 的签名要求与构建 37 一致。
- 文件支持跨页、跨目录多选后逐个传输，保存时处理重名，长度改变或回执不明时停下。首次从文件页配对后复用刚核对的身份和指纹，省去两次重复读取。关闭重开仍检查身份。系统钥匙串提示次数待现场确认。
- Swift 共 260 项，241 项通过，19 项依赖额外环境而跳过。Mac 文件页两种尺寸、UIKit 文件页 6 种尺寸、桌面 10 种尺寸与 4 种模式离屏通过。修复小屏首次打开文件页时滚动到不存在的列表分区导致的异常。打包与清理脚本 21 项通过。
- 以独立合成身份和临时目录对照 Windows `3999bd4`、`caefa12` 和 `952fc75`，本机回环分别通过 9、9 和 6 项。RC 2 的远端申请仅适用于该历史版本。后续按 W-025 由被控电脑预先授权。

## 构建 37

- 应用提交 `29464f8`，后续测试提交 `a000e66`。Mac 共享画面默认优先保留原始像素。高于上限时等比缩小，支持另选 1080p 或 720p 上限。测试覆盖 675 组尺寸与档位、旋转、非零原点、负坐标和双向坐标换算。5120 × 2880 合成用例输出 3840 × 2160。未更改系统显示设置。
- 原屏幕模式变化时，即使发出的画面大小不变，Mac 也会松开旧按键并暂停输入，直到新整帧及独立输入通道确认。旧输入、首帧确认前的输入以及旧通道应答均不能恢复控制。两个版本的 Windows 均通过本机合成检查。
- Mac 对同一授权会话、屏幕模式及本机应用实例短暂复用窗口过滤器。模拟 30 次/秒的 60 次请求共创建 4 次。更换会话、显示设置或进程集合时重新核对。未访问真实桌面，采集耗时、发热和实际排除效果仍需现场检查。
- iPhone 与 iPad 新增可选[全屏触控板](apple-prototype.md#iphone-与-ipad-操作)。在「显示与控制」和「仅控制」模式中按相对位移移动，支持轻点、双指右键、长按后拖拽和双指滚动。失焦、越界或第三指加入时取消拖动。UIKit 隐藏窗口检查 10 种尺寸与 4 种模式，覆盖快捷键、直输、设备权限和前后台切换后的事件隔离。
- Windows `caefa12` 和 `952fc75` 的本机互通分别通过 7 项和 6 项。其中正式配对流程使用内存身份和合成内容，核对第二次登录、样式兼容、输入授权、右键、拖动取消和滚轮顺序。另行核对 Apple 旧协议样本与当前 Mac 接收端，两项通过。首次回放发现测试中的当前能力表缺少 `reconfigure`，已修复，历史样本保持原样。
- 默认的 Mac 合成回环在同一个 XCTest 进程中运行各个 Apple 角色，仍经独立 TLS 连接和临时密钥认证。5 个场景涵盖大图预览、视频解码与修复、点击后像素、单独控制和旋转后第二台设备重新加入。另用 Windows Python 控制器复核单独控制和配合显示端，两项通过。没有启动模拟器。
- Swift 单任务回归共 252 项，233 通过、19 项需另行提供对端或语音资源，0 失败。另测 11 项连接、文件、视频和画质回环，18 种重连场景，14 项 Windows 媒体回放。抽取共享测试代码后复跑 5 项外部接收端回环。各组有重叠，均通过，不合并计数。两种 Mac 入口通过离屏检查。移动 UI 自动化包仅编译。
- 导出标准版 `build/Apple-037` 和语音版 `build/Apple-037-Voice`。Mac 严格验签通过，开发身份、应用标识及签名要求与 36 一致。两份 arm64 移动包均支持 iOS 16+ 的 iPhone 和 iPad，未签名。两份语音包核对 7 项资源摘要与 50,257 条词表，通过 4 项离线语音检查，使用系统合成的中文和英文。本地清理检查共 11 项通过，覆盖 5 项旧构建及缓存保护和 6 项临时程序的退出处理。另用两个最小 Swift 工程确认检查结束后不保留临时程序。

## 构建 36

- 对应 Apple `96ecaed`。标准版和语音版分别位于 `build/Apple-036` 和 `build/Apple-036-Voice`。Mac 严格验签通过，开发身份、应用标识和签名要求均与 35 一致。两个移动包均为 iOS 16+ 通用 arm64，覆盖 iPhone 和 iPad，未签名。语音包的 7 项原始文件摘要和 50,257 条词表均通过校验。另行执行语音测试 4 项通过，采用合成的中英文语音。
- 移动端增加「直输」。默认文字框继续保留草稿。选择直输会先释放按键，停止旧触控事件，结束或失焦后拒绝延迟回调。纯文字模式只发送文字和换行。详见[移动端操作](apple-prototype.md#iphone-与-ipad-操作)。
- 用 Mac Catalyst 隐藏窗口调用 UIKit 组词、删字、确认与取消。检查重复字母、Emoji、回车顺序、未提交文字丢弃、过长输入被拒后的退格和回车、失焦、旧手势、只读及纯文字约束。10 种尺寸和 4 种会话模式通过。移动 UI 自动化包仅编译，未启动模拟器。系统拼音候选栏、真实软键盘和目标应用实际输入仍需真机确认。
- Mac 发送端先排除不可能发生滚动的画面，按位图和列范围复用行指纹。侧栏变化时额外尝试一次根据正文估计滚动量。所有复制操作仍按完整区域逐字节补差。Windows `caefa12` 回环 7 项通过，包括用 Windows 解码器逐像素检查 6 次侧栏变化与来回滚动。未发送的候选帧未进入后续参考图。另在 `952fc75` 运行媒体回环 14 项通过。两版 Windows 的 `pc_desktop.py` 内容一致。
- Swift 测试 244 项，225 项通过，19 项需其他环境，0 失败。AppKit 离屏入口通过，Release 专项 6 项通过。另行运行的跨端和语音检查与跳过项可能重叠，不合并计数。

### 合成画面成本

同一台 Mac，单任务低优先级。基线为 `1fe0ca4`，只测本地计算，不含真实采集、网络、接收端渲染或输入响应。数据为本次观测，不能据此推算实际帧率。

| 画面 | 原实现 | 构建 36 |
| --- | ---: | ---: |
| 1080p 纹理变化，滚动判断中位数 | 258 微秒 | 18 微秒 |
| 1080p 滚动，判断中位数 | 354 微秒 | 302 微秒 |
| 4K 滚动，判断中位数 | 1,681 微秒 | 1,005 微秒 |
| 1080p 动画，整帧编码中位数 | 13.13 毫秒 | 11.96 毫秒 |
| 同组整帧编码 P95 | 16.40 毫秒 | 17.66 毫秒 |

滚动判断使用优化编译的两份实现，交替执行，每类预热 6 次再取 64 对样本。整帧对照在同一进程串行交替编码同一幅动画，预热后测 72 对，输出逐字节一致（各 670,037 字节）。单独运行 Release 版的 24 帧回归时，中位数另测为 9.53 和 10.00 毫秒，P95 为 16.56 和 16.84 毫秒。整帧耗时仍有波动。两个版本的 24 次静止检查均未输出画面，局部编辑均为 420 字节，1080p 正反两次滚动均为 1,437 与 1,424 字节。

## Windows 0.13 互通

- 构建 35 的应用代码保持不变。测试提交 `0a454ae` 依次运行 Windows `caefa12`、`952fc75`、`7005afe`，各通过 6、6、5 项。首轮旧断言仍假定所有 Windows 都只支持纯文字，已按固定版本分别检查。
- Apple 控制端经正式分路协议发送中文、Emoji、换行、需要转义的符号和组合样式。核对 0.13 输出的 UTF-16 文字、HTML 片段边界、转义与样式。模拟发布被拒后没有降级重发。反向用 Windows 的 PC 通道构造请求，Mac 只接收有效内容，拒收截断 Emoji 的样式。
- 全程使用临时身份、合成图和内存剪贴板。未验证 Windows 界面主动发送样式、真实操作系统剪贴板或自动同步。Windows 仍未发布 Bonjour 服务，iPhone 和 iPad 可用扫码或已保存地址。

## 构建 35

- 对应 Apple ac6e828。iPhone 和 iPad 的显示模式增加本地缩放，点放大镜后在 1 至 4 倍之间调整。用单指平移或双指捏合，光标可见时可定位。「完成」保留局部视野，「还原」恢复完整画面。操作说明见 [移动端操作](apple-prototype.md#iphone-与-ipad-操作)。
- 10 种窗口、两种显示比例、4 个倍率和 4 个角组成 320 个映射组合，均通过像素回读。另测平移、双指中点、接触变化、裁剪、手指拖动、右键及滚轮。UIKit 在 Mac Catalyst 隐藏窗口中验证 10 种尺寸和 4 种模式，包括现场调整时移除控制区域、释放按键、禁止旧操作和仅查看权限。AppKit 入口通过。
- Swift 共 242 项，223 项通过，19 项依赖其他测试环境而跳过，0 失败。另行串行运行旧版 Windows 本机回环 14 项和 RC 1 双向回环 6 项，全部通过。合成中英文语音 4 项通过。各组与跳过项有交集，单独计数。
- 标准版和语音版位于 `build/Apple-035`、`build/Apple-035-Voice`，两套 Mac 应用均已严格验签且签名身份与 34 一致。两套移动包已核对通用 arm64、设备族和权限声明，暂未签名。两份语音包的资源摘要及 50,257 行词表校验通过。移动 UI 测试仅编译，未启动模拟器。实机需验证捏合手感、拖拽时旋转、硬件指针和键盘。
- 单轮本机合成 1920 × 1080 动画，24 次更新的 Mac 编码路径中位数 17.53 ms、P95 18.47 ms，H.264 共 221,506 B，JPEG 共 984,414 B。含图像比较和封包，排除真实采集、传输和显示。使用串行 Debug 测试，未测实际桌面帧率。

## 构建 34

- 对应 Apple e57cbb4。Mac 标准版和语音版在 `build/Apple-034`、`build/Apple-034-Voice`，两者均已严格验签，标识、开发身份和签名要求与 33 相同。两个 HandyMobile 包均为未签名的 iOS 16+ 通用 arm64 包。已核对设备族、间接输入、权限说明、7 个语音资源原文件和 50,257 个词表条目。
- Mac、iPhone 和 iPad 新增「统计 → 调整画面上限」。连接 Windows 0.12 RC 1 或 Mac 构建 34 的正式桌面可用。另列本机请求、主机报告与实际画面速率。查看端用系统传输报告估计 TCP 往返时间。操作至新画面的估算截止于界面接收，不能确定变化原因或物理屏幕刷新时间。
- 单次串行 Swift 专项 61 项通过。AppKit 入口、10 种 UIKit 布局和 4 种模式通过离屏检查。移动界面测试包编译通过。没有在模拟器或真机上点击本轮新增的菜单。需在实机核对两端数值、输入法、键盘及切换前后台后的手感。
- 本机合成 TLS 检查覆盖旧版 Windows 5 项、RC 1 双向 6 项、重连 3 项。RC 1 画面检查首轮 12 项通过，新增视频调速用例漏处理第 4 帧后的心跳。补上应答后通过 3 项快速回归，含之前失败的用例。检查范围有重叠。复测可在 Mac 的项目测试环境中运行 `nice -n 15 python3 scripts/check-apple-windows.py --rc-rate`。
- 已验证同次会话调整不会额外读取身份存储，重新认证后保留最后的带宽请求，重连用的新密钥挑战与用户确认规则不变。Mac 发送端等原帧确认并结清原带宽后应用最新选择，保留图块、序号和显示尺寸。Windows 查看端已验证视频调速后关键帧、低档办公回退、恢复及拒绝视频后保持办公画面。尚未在真实跨机链路上测量。

## 构建 33

- 应用代码为 `28fca28`，包含 `54c276b` 的 Mac 反馈统计和 `239bf09` 的 UIKit 离屏测试。联合验证脚本为 `18cb768`。标准版与语音版分别在 `build/Apple-033`、`build/Apple-033-Voice`。两套 Mac 严格验签、签名要求及开发身份均与 32 一致。两个 HandyMobile 包均为未签名的 iOS 16+ 通用 arm64 包，已核对两个设备族、间接输入开关和权限文案。
- Mac Catalyst 隐藏窗口通过 10 种 UIKit 尺寸和 4 种生产界面模式。检查了工具栏、键盘按钮、文字框和浮动触控板位置。验证指针只作用于已授权桌面，失焦后换用新输入区域，画面失效和撤回权限时移除。AppKit 离屏检查、移动端界面测试包编译及 27 项键鼠和手势测试通过。没有启动新模拟器。系统键盘和真实鼠标的事件分发、旋转、分屏及两台实机手感待验。
- 首轮 Swift 测试共 230 项，211 项通过，19 项需额外环境而跳过，0 失败。分轮复测的数量单列，覆盖有重合。Mac 接收端在旧版 Windows 模拟端上 11 项通过，跳过的局部重绘测试已在 RC 1 通过。对照 `7005afe` 的 5 项连接检查、`952fc75` 的 6 项双向连接检查和 12 项画面检查全部通过。包括 262 个图块与缓存数据包、历史快照、弱网预览和视频回退。
- 单次本机合成点击样本中，Mac 收到左键松开到对端确认首张新采集的变化画面，256 kbps 下从 108 ms 到 87 ms，1024 kbps 下从 116 ms 到 94 ms。排除光标和静止修复。同次还发出文字，结果可能受到调度和其他像素变化影响。未测真实屏幕呈现和跨机延迟。两档仍按原有大图带宽计费，Mac 采集上限维持 30 帧/秒。
- 两份语音包均已核对 7 个原始文件的摘要和 50,257 条词表的字节还原。另行串行执行离线语音 4 项测试，全部通过。音频使用合成普通话和英语，未读取用户输入或访问真实麦克风。

## 构建 32

- Apple 924073a 已生成两套本地构建。标准版在 `build/Apple-032`，语音版在 `build/Apple-032-Voice`。两套 HandyMac 均通过严格验签，应用标识、开发团队与签名要求和旧版一致。HandyMobile 为未签名通用设备包，均核对了 iPhone、iPad 设备族。设备签名、安装与实操仍待验。
- 首轮标准版 Swift 回归 199 项通过、18 项需要独立环境而跳过、0 失败。另行分轮执行了 42 项 Python 与 Swift 合成回环，覆盖断线恢复、传输中断、只读、图块、视频恢复、低带宽编辑和静止保活。不同测试组有覆盖重叠，按组记录。
- 与 Windows 952fc75 的 6 项双向合成检查、7005afe 的 5 项旧版检查通过。首轮后新增的反向用例验证了 Windows 通过独立通道向 Mac 发送点击与中文、临时子目录上传下载、内存剪贴板读写、按键按下后断线、免重复配对重连和仅查看拒绝剪贴板。
- 独立词表、历史协议和多窗口操作 8 项检查通过。可选语音 4 项测试通过，其中三句中文与一句英文由系统合成。模型和许可文件哈希一致，两个 Apple 包的 50,257 条词表均能复原原字节。「带上电脑」仍可能识别成「戴上电脑」，需用户校对。没有使用真实麦克风。
- 两套 Mac 离屏检查通过。覆盖 8 种手机、分屏和横竖屏窗口尺寸、独立富文本对象及按键释放。移动端界面测试包编译通过。离屏检查使用 AppKit 承载共享 SwiftUI 界面。因本机负载限制，未完成本轮 UIKit 模拟器测试，尤其需核对实体键盘按钮、中文输入法与软键盘避让。
- 复测时在已装测试依赖的 Mac 源码目录执行 `nice -n 15 python3 scripts/check-apple-windows.py --rc`。去掉 `--rc` 可测旧版本。两次分开运行，脚本仅使用固定审阅过的 Git 对象和临时本机接收端。

## 构建 31

- Apple e0d8524 的 Mac 包已签名。HandyMobile 设备包通过通用编译，未签名。已核对 Bonjour 声明和相机使用说明。
- 6 项添加链接及发现测试、3 项地址和正式配对回环通过。Mac 离屏生成的合成二维码已读回正确地址与指纹。未访问摄像头、局域网或真实共享。
- 现场请分别核对 Windows 完整版二维码、Mac 当前证书二维码、局域网授权和同次分享内的重新连接。Mac 查看端应看不到接收端的 Handy 窗口。已收到的授权请求与第二台设备审查只能由机主确认。

## 构建 30

- 对应 Apple af32c07。W-019 手动直连重试和 W-020 本机证书核对已完成。对照和证书 11 项测试通过。使用已审阅 Windows 7005afe 的 5 项联合回环通过。真实代理没有复现。
- iPhone 和 iPad 加入按住体感移动。4 项合成传感器测试覆盖静止、转向、跳变和松手。通用设备包未签名，已核对两个设备族及体感说明。真实握持、灵敏度和耗电待测。
- Mac 小窗口修复了拒绝按钮受遮挡的问题。两种尺寸的离屏检查和 Release 签名验证通过。保留构建 29。

## 构建 29

- 关联 Windows b6d4fcc 的 W-024 和 Apple 3c0e73f。基于构建 27 的独立副本与构建 28 对照，保留 28 的输入路径和串行编译修复。
- Mac 已通过 67 项相关 Swift 测试、6 项窗口与动作检查和离屏验收，包括两个窗口、草稿保留、分路授权和文件回环。Release 签名通过严格验证。标准包没有语音运行库。
- HandyMobile 用 iOS 设备 SDK 编译通过，未签名。iPhone 模拟器首轮通过触控与触控板用例，随后因负载升高中止。iPad 待测。已通过的用例只在相关代码变化时复测。

## 现场验收

在浏览器本地打开[真机验收记录](collaboration/handy-device-check.html)，选择本轮构建和连接方向。浏览器允许本地存储时，分别保存七个方向的进度。展开「对照另一端的操作结果」，对照首帧、恢复时间、发送尺寸及共同步骤。点「互换两组」可补录另一方向，点「只看待核对」可隐藏双方均已通过的操作。可单独复核横屏与竖屏、桌面宽窄窗和掉线时打开的菜单。页面不发起连接，不读取系统权限。没有实测的项目保留「未测」，记录不要包含地址、核对码或设备标识。

### iPhone、iPad 控制 Mac 的最短复测

先测一台，停止本次共享，再测下一台。首选同一构建的 HandyMac 和 HandyMobile。单独升级 Mac 时，请选对应的混合版本记录，保留旧版移动端的设置和操作区别。首轮只开主屏幕与所需键鼠权限，文件、剪贴板与语音单独验收。只在可信网络和空白测试文档操作。真机状态独立于[模拟器对照](apple-mobile-acceptance.md)。

| 步骤 | 操作与期望 | iPhone 真机 | iPad 真机 |
| --- | --- | --- | --- |
| 首次连接 | Mac 打开正式共享，点「开始接收」后「显示添加设备二维码」。手机或平板扫描后核对目标，选「显示与控制」和「自动平衡」再连接。两端核对安全码后由机主允许。批准前不得操作 | 未测 | 未测 |
| 输入与方向 | 收起工具栏，点「输入」。先在虚拟键盘用中文选词，只有确认文字上屏一次。批量输出写入草稿，转横屏、转竖屏、收起再展开，点「发送」以前 Mac 无变化。语音页不自动录音 | 未测 | 未测 |
| 点击与拖动 | 单指滑动指向目标，轻点左键，双指轻点右键，双指平移滚动。按稳约 180 毫秒后移动以拖窗。关闭鼠标，确认捏合与平移不向主机输入。拖动中旋转、切到后台或缩窄窗口，松手后不续拖。iPad 另试分屏和实体键盘，检查工具、输入及退出均可用 | 未测 | 未测 |
| 同次共享 | 在移动端点「断开」，Mac 保持接收。回到已保存的设备再次连接，不重复填写地址或发起配对。另测短时掉线重连，恢复控制前不可误发按键或草稿 | 未测 | 未测 |
| 画面与流量 | 在同一段 60 Hz 全屏视频上同时记录总下载均值与滚动一秒峰值（目标低于 700 KB/s）、实际显示的不同画面数和输入至可见反馈时延（目标低于 30 ms）。记录实际发送尺寸、首帧和恢复耗时。依次试静止文字、编辑器动效、旁边小窗播放与停播、全屏视频。分别记录窗外清晰度、卡顿、温升和流量。界面接收率不能代替屏幕实显 | 未测 | 未测 |
| 撤权 | 在 Mac 点该设备的「取消配对」。连接应中断。查看端仍可选中原设备，未经重新授权不得恢复控制。新一轮改用「仅显示」，确认无输入按钮、触控板或键鼠动作 | 未测 | 未测 |

按设备分别记录构建号、系统版本、方向、网络类型、上述结果和失败步骤。只交换脱敏数值和操作结果。点击回显、软件绘制和真实屏幕延迟分别记录。没有测量工具时保留「未测」。出现未获授权的输入、目标错误、重复提交或撤权后仍可操作时，先停止共享和该轮验收。

### Windows 控制 Mac 的最短复测

1. 在 Mac 打开空白测试文档，移走私密窗口。按[共享步骤](apple-prototype.md#windows-控制-mac)按需授权主屏幕和键鼠并「开始接收」。首次可选「最高 1080p」。不需要打开文件或剪贴板权限。
2. 在 Windows 正式查看端选中这台 Mac。若上一次共享已经结束，按提示重新授权。两端核对本次安全码，Mac 机主批准后，切回空白文档。
3. 记录首帧和 Mac 页显示的发送尺寸。点击文档不同位置，输入一段测试文字，确认落点正确、中文只上屏一次。确认 Handy 的批准窗口没有出现在远端画面。
4. 只断开 Windows 查看端，保持 Mac 接收服务运行。用原 Windows 身份重新连接，记录能否复用本次授权及恢复用时。完成后在 Mac 停止接收。再次发起连接时不应沿用已结束的共享授权。

交接 A-005 只需提供两端构建号、首帧耗时、发送尺寸、点击与文字结果、同次共享重连结果及恢复耗时。没有测到的项目写「未测」。

### 其余场景

使用空白测试文档和临时目录。首次由两端用户核对安全码，按需批准画面、控制或文件。先验证查看时不能输入，再测试已授权的鼠标、中文单次提交、组合键和焦点切换。断线后确认已按下的键均释放，在同次共享内重连，停止共享后验证旧授权已失效。独立记录两个方向的版本、首帧、实际显示帧率、输入反馈和恢复时间。不要保留地址、输入内容、凭据、指纹、截图或原始会话日志。
