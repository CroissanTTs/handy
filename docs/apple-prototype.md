# Apple 双向桌面开发版

在 Xcode 打开 [Handy.xcodeproj](../AppleApp/Handy.xcodeproj)，选择 HandyMac 或 HandyMobile。工程直接引用本地 [Swift 包](../ipad)，无需安装 XcodeGen。修改工程结构时同步维护 [project.yml](../AppleApp/project.yml)，在 AppleApp 下执行 `xcodegen generate`。iOS 真机可在 Xcode 本地选择自己的签名团队，也可使用下方的本机打包脚本。

## Mac 登录后接收

**Mac 重启后首次登录前，Handy 不能连接。** 机主已经登录 Mac 并开启接收后，获准长期控制的设备可在机主离开后重新接入。可以关闭窗口，需保留应用运行。

在 macOS 14 或更新系统上打开「共享本机 → 登录后接收」。已导出的 104 包把这段状态误标为「无人值守」。该包与修正文案后的代码均只支持登录后的接收。

| 查看哪一项 | 如何判断 |
| --- | --- |
| 当前接收 | 本机已监听、已允许录屏和辅助功能、已共享主屏幕和键鼠，且至少一台已配对设备具有完整桌面权限时，空闲接收器才显示可免确认接入。仍需控制端能访问这台 Mac。 |
| 注销或重启后 | 首次登录前无法连接。即使下次登录后会自动启动 Handy，也不能从远端通过 Handy 完成首次登录。 |
| 下次登录后 | 由 macOS 登录项状态和 Handy 自动接收设置共同决定。要自动接收，在下面的「自动接收与配对」打开「登录后自动启动 Handy」与「打开 Handy 时自动接收」。若登录项待批准，请在本机处理。 |
| 防止闲置睡眠 | 「已请求」表示 Handy 正在持有防闲置睡眠请求。显示器可以熄灭。合盖睡眠、主动睡眠及关机期间无法接入。 |
| 锁屏访问 | 默认仅唤醒。如需操作锁屏，由机主在本机选择「查看并操作系统锁屏」。只读、临时和未配对设备不能借此获得控制权限。 |
| 最近锁屏画面 | 返回本机后查看本轮接收的采集结果和时间。「尚未验证」表示没有采集证据。取得画面不代表输入或解锁成功。结果仅在内存中保留，下一次锁屏或停止接收时清除。 |

登录或唤醒时，如果登录钥匙串暂不可用，Handy 会在首次尝试后依次等待 250 毫秒、750 毫秒和 2 秒，最多再静默尝试三次。若仍失败，请在本机点「开始接收」并检查钥匙串。停止接收、关闭自动接收或切换用户会取消待执行的重试。权限缺失和身份不符不会触发这组重试。

[系统登录项](https://support.apple.com/zh-cn/guide/mac-help/mh15189/mac)在用户登录时启动。[Tailscale 的两个 macOS 图形版本](https://tailscale.com/docs/concepts/macos-variants)也需要用户先登录。见[登录后接收检查](apple-first-release.md#mac-登录后接收检查)和[重启后无人值守的验收条件](apple-first-release.md#mac-重启后无人值守)。

## Apple 103 的 iPad 亮屏

打开 Handy 后，iPad 在设备列表、等待连接、远程桌面和设置等前台页面保持亮屏，无需操作。下拉通知中心但仍留在前台时也保留亮屏请求。所有 Handy 窗口退入后台后恢复系统自动锁定，再次打开时重新生效。可以随时按顶部按钮手动锁屏。长期亮屏会增加耗电，离开时请锁屏或返回主屏幕。

Handy 仅在 iPad 上调整[应用的闲置计时器](https://developer.apple.com/documentation/uikit/uiapplication/isidletimerdisabled)。iPhone、Mac 和远端电脑的睡眠策略不变。主屏幕图标名称统一为「Handy」，构建号可在「设置 → 关于」里查看。见 [103 实机检查](apple-first-release.md#apple-103-实机检查)。

## Apple 102 的快捷键和切机

iPhone 和 iPad 在「设置 → 快捷键设置」中编辑，也可点远控功能栏右侧第一个带铅笔的按键。轻点一行修改，左滑删除。排序时按住行内任意位置，浮起后拖到目标位置。旁白用户可选「上移」和「下移」。点「完成」继续编辑，最后点右上角「保存」。Mac 桌面端的拖动入口沿用 101。

- 首次使用提供六项。Mac 有 Spotlight、Ctrl+U、复制、粘贴、Tab 和 Enter。Windows 用系统搜索取代 Spotlight，复制和粘贴用 Ctrl 键。升级会保留已有顺序和主动清空的列表。点底部「预设」可补齐缺少的项目，再返回列表保存。
- 名称上方横滑选择图标。「自动」用空心图形显示方向键、Tab 和 Enter，保留前面的修饰键。「文字」显示完整名称。图标不改变发送的按键。
- 右侧工具栏按画面、鼠标、输入、收起排列。下方功能栏右侧依次为快捷键设置、电脑键盘 V、语音和系统键盘收放。查看[共用图标](collaboration/handy-design-v2-icons.svg)和[新版列表](collaboration/handy-design-v2.html#starter)。
- 在左上角切换电脑，选中最后一台后重新打开，列表能放下时各行应保持原位。小窗口只滚动到足以显示当前行。
- 拉下通知中心后，如果系统仍将 Handy 留在前台，原连接和当前画面保留。覆盖期间会松开按下的键并暂停操作。实际进入后台、切机或网络故障仍按原来的暂停或恢复路径处理。

见 [102 实机检查](apple-first-release.md#apple-102-实机检查)。

## Apple 101 的快捷键

iPhone、iPad 在「设置 → 快捷键设置」里编辑，远控时也可点键盘功能栏的滑杆图标。Mac 从「设置 → 快捷操作 → 快捷键设置」进入。

- 名称可留空。例如选左 Ctrl、左 Shift 和 S，名称会显示为 `Ctrl+Shift+S`。选右 Command 和 C 则显示 `右⌘+C`。不填名称时，改键会自动更新名称。手写名称保持原样，清空后恢复自动命名。
- 同一平台至少有两项时，按住行尾的三横线，上下拖动到目标位置。也可点一下把手，选择「上移」或「下移」。点文字编辑，移动端左滑删除。排序时不会向远程电脑发送按键。
- 「完成」回到列表，可继续编辑下一条。右上角「保存」统一生效。「取消」可放弃本批修改。Windows 和 Mac 分开排序，顺序只保存在当前控制设备。连接后，功能栏或快捷键菜单沿用保存顺序。

见[四种编辑区域的界面](collaboration/handy-design-v2.md#快捷键命名与拖动排序m19m16)和[101 核对清单](apple-first-release.md#apple-101-实机检查)。

当前普通控制端遇到 Windows 首次登录画面会提示先在电脑上登录，然后结束这次尝试，配对仍保留。Windows 登录完成后可重新连接。这个限制不改变 Mac 已登录会话的自动接收和锁屏设置。

## Apple 101 切回桌面

连接 Mac 时，普通桌面和锁屏可能使用相同分辨率。切机、暂停或重新连接后，Handy 等当前画面到达再显示，不再使用 Mac 的旧截图。同尺寸切回保留位置和缩放，仍需本次输入授权有效才可以操作。普通 Windows 桌面保留原来的最后一帧。详见[预览规则和验证范围](collaboration/apple-source-privacy-101.md)。

## Apple 100 的移动端键盘

在远程桌面点「输入」，再点带 V 的键盘图标。屏幕较窄时可直接从按键上滑动到其他列，横屏较矮时可上下滑到最后一排。「设置 → 虚拟键盘」的试按区与桌面共用相同的键帽。原有的系统键盘、配列、地区、配色、按键特效和触控偏好保持不变。

在已配对的桌面上短暂拉下控制中心，电脑键盘保留位置，已选的 Shift 等修饰键会释放。返回后需要重新选择这些修饰键。真正切后台或切换设备会收回输入，恢复时先等当前设备的画面和授权就绪。见[构建 100 对照](collaboration/handy-100.md)和[实机检查](apple-first-release.md#apple-100-实机检查)。

## Apple 99 的连接恢复

标准版支持 iOS 和 iPadOS 15 及以上、macOS 13 及以上。iPad 覆盖包沿用已安装应用的标识，内容与标准包一致。没有新增开关。已配对、支持画面暂停的桌面在打开控制中心时立即放开按键并结束旧手势。短暂返回可继续编辑快捷键。失焦持续 2 秒或真正进入后台，暂停画面，仍保留可用连接。长时间后台、网络中断或系统回收进程都可能需要重新连接，授权变更仍须重新核对。

在设备列表、原桌面和多台电脑之间切换时，最后画面只作等待提示。需要新画面或输入确认时，准备就绪后才能继续操作。弱网下从 Mac 恢复部分文档时优先减少第一张画面传输量，保留原有像素尺寸。见[连接与资源测量](collaboration/handy-99.md)和[99 实机检查](apple-first-release.md#apple-99-实机检查)。

## Apple 98 的内存与性能

98 延续标准版，保留配对、权限和画质设置。Mac 共享桌面时复用符合条件的采集帧和图块，减少滚动和编辑中的整屏复制。Mac、iPhone 和 iPad 接收画面时推迟分配备用画布，空闲、切入后台或收到内存压力通知时释放可重建的缓冲区。仍在显示的画面和下一帧需要的解码数据会保留。

移动端最低支持 iOS 和 iPadOS 15。沿用原安装标识的 iPad 覆盖包与标准包功能相同。见[内存与性能对照](collaboration/handy-98.md)和[98 实机检查](apple-first-release.md#apple-98-实机检查)。独立进程的内存数字仅覆盖对应的处理环节，完整应用需在设备上另测。

## Apple 97 的性能与稳定性

97 沿用标准版的配对、授权、画质和操作界面，无需重新设置。Mac 共享桌面时会根据已显示画面的确认速度调整发送节奏。带宽突然下降时减少排队，在长往返网络上为下一张压缩画面留出空间。桌面切换刚开始时仍按原节奏发送。连续视频减少额外心跳，静止时继续保活。

Mac、iPhone 和 iPad 控制端减少每次接收和确认画面的临时分配。移动端最低支持 iOS 和 iPadOS 15。沿用原安装标识的覆盖包功能相同。参见[性能记录](collaboration/handy-97.md)和[按实际版本进行的真机检查](apple-first-release.md#apple-97-实机检查)。

## Apple 96 的性能与恢复

Mac 接收端在首张画面可用时立即唤醒采样，固定工具栏内的页面变速滚动会复用逐行验证过的像素。Mac、iPhone 和 iPad 控制端减少了 H.264 解码前的内存复制。快速切换电脑时，等待新画面和输入通道恢复后再接受操作。沿用现有配对、画质与快捷键设置。

移动端仍支持 iOS 和 iPadOS 15。覆盖安装时沿用原应用标识。旧标识对应的安装包也只包含标准功能。参见[性能和稳定性记录](collaboration/handy-96.md)及[真机验收步骤](apple-first-release.md#apple-96-实机检查)。

## Apple 移动 95 的复制和粘贴

在已配对且允许控制和共享剪贴板的桌面，直接按原来的快捷键即可。

| 最近的操作 | 下一次粘贴 |
| --- | --- |
| 连接 Windows 后还没有新的本机复制，或刚在 Windows 按 Ctrl+C、Ctrl+X | 在 Windows 按 Ctrl+V。直接使用电脑当前内容，重复粘贴也不会读入旧的 iPad 文字。 |
| 在 Mac 远程桌面按 ⌘C、⌘X | 按 ⌘V，使用 Mac 当前内容。 |
| 后来在 iPad 或 iPhone 复制了一段新文字 | 回到前台桌面，按目标电脑的粘贴快捷键。首次写入等电脑确认，保留换行和空格。再次复制相同文字也有效。 |
| 想明确发送本机文字，例如连接 Windows 前已复制 | 在自带键盘点「粘贴本机」或系统粘贴按钮。要明确使用电脑内容，可点「远端粘贴」。 |

只记录本次授权内的变更编号。移动端不通过轮询读取电脑剪贴板。在两端都发生新复制、电脑只通过右键菜单复制时，移动端无法确定两次操作的先后。见[共用控件表](collaboration/handy-design-v2-controls.md#m22)与[实机步骤](apple-first-release.md#移动-95-实机检查)。

## Apple 94 的复制和画面恢复

- **电脑之间**。Mac 93 及以上配合 Windows 0.15 RC 33 及以上。使用已配对、允许桌面控制和剪贴板的连接，保持这台远程电脑在前台。确认连接可操作后，在任一端复制一段新纯文字，就可以在另一端粘贴。无需手动打开剪贴板面板。连接前或后台旧内容不会自动写入。
- **避免覆盖**。同一次复制已成功写入后，再次按粘贴会用被控电脑当前的文字。如果要再次发送原文，重新复制即可。支持的自动同步范围为 16 KiB 内的纯文字。遇到文件、敏感标记或不支持的混合格式会跳过。Mac 可在「设置 → 设备与连接 → 控制电脑时同步新复制的文字」关闭，Windows 控制端使用当前会话的「剪贴板 → 自动双向同步纯文字」。
- **手机与平板**。Apple 移动 93 或以上和 Android RC 37 或以上采用相同的重复粘贴规则。回到获准的远程桌面后再粘贴。系统输入法直接插入的文字按新输入处理。iPad 在其他应用停留期间，Handy 不会在后台读取剪贴板。
- **Mac 被控时**。94 在网络拥塞时减少无效取帧和压缩，在恢复时优先显示最新桌面。沿用原分辨率、画质策略和速率设置，控制端无新增开关。详见[回环结果](collaboration/handy-94.md)与[实机检查](apple-first-release.md#apple-94-实机检查)。

## Apple 92 的设备状态和输入

Mac 控制端要求 macOS 13 或更高版本，接收端要求 macOS 14 或更高版本。iPhone 和 iPad 最低系统为 15.0。两个平台统一提供标准版。同一台设备沿用原安装标识，升级无需主动解除配对。

- 「全部设备」右上角刷新已保存的电脑，附近设备发现移到「添加电脑」。Windows 的普通接收端从 0.15 RC 24 起支持在线和占用查询。已核对对端身份、但未协商查询协议时显示「不支持查询」，仍可以连接。其他无法确认的情况保留「状态未知」。
- 鼠标和触控模式下，双指同向移动时可容许起手指距的小幅变化，明显分开或收拢时再缩放。Mac 键盘的回车符号用单色系统图标，带本地化文字的键帽仍使用原文。
- 在其他应用复制一句话，回到 Handy，远程桌面恢复输入后直接按 ⌘V。控制 Mac 时，未重映射的 Ctrl+V 也可使用。自定义的 Ctrl+V 组合仍按编排发送。无需打开剪贴板面板。两端均为 92、已配对且允许控制与剪贴板时，短纯文本复用输入连接。自动同步正在写同一份文字时，快捷键等待该次确认，只发送一次粘贴。未确认则不发按键。旧主机、长文和带格式文字沿用原通道。
- iPad 在后台时不读取其他应用的剪贴板。Mac 接收的 Handy 剪贴板内容仅留在该 Mac，避免经系统通用剪贴板再次传回。Mac 本机复制行为不变。系统粘贴授权仍由设备所有者决定。
- 参见[实机检查](apple-first-release.md#apple-92-实机检查)、[共用界面](collaboration/handy-design-v2.md#92-的已知设备和输入)和[短文字协议](collaboration/apple-windows-controls.md#小段文字写入提案)。

## 从 79 升到 91

79 已支持从获准的普通桌面看见并操作 Handy 主窗口。下面按实际构建整理新变化。91 当时只更新 Mac，移动端配套 90。

| 构建 | 用户能看到的变化 | 画面和输入 |
| --- | --- | --- |
| 80 | 设备状态颜色、占用弹窗与接管、中断原因、菜单动画。移动端可从「设置 → 输入与操作 → 虚拟键盘」选配列、地区键帽、配色和按键反馈。 | 按键特效默认关闭。查看[状态与交互](#apple-80-的状态接管和交互)。 |
| 81–82 | Windows 控制 Mac 时，重点检查滚轮和左右桌面切换。增加视频诊断。 | 改进滚动和桌面切换时的画面更新，细分 H.264 发送与接收统计。 |
| 83–84 | 「读远端文字」先写入草稿，已有内容时先确认。 | 减少局部更新的重复比较和 30 帧显示时不必要的画面转换。 |
| 85–86 | 临时邀请区分安全码与指定身份。临时文件访问结束后，旧目录和待选项失效。 | 减少连续全屏视频复制，优化窄栏正文的滚动与画质恢复。 |
| 87–89 | 桌面内切换已连接电脑，新增连接回设备页。移动键盘切换目标后，旧粘贴不会发给新电脑。 | 改进连续滚动、光标同步与窗口缩放后的定位。 |
| 90–91 | Mac「共享本机 → 本次画面发送统计」增加采集帧和编码缓冲的计数。 | 相同画面减少重复写入。符合条件的硬件视频帧可直接交给编码器。实机帧率、流量与时延仍需分开测量。 |

## Mac 91 的硬件视频

[两端版本与实机记录](apple-first-release.md#mac-91-与移动-90-实机检查) · [发送统计](collaboration/handy-design-v2.md#91-的-mac-画面统计) · [Windows RC 31 复核](collaboration/apple-windows-controls.md#mac-91移动-90-与-windows-rc-31android-rc-34)

91 当时仅更新 Mac，移动端继续使用 90。控制端无需为该次画面优化重装或重新配对。检查留存的移动包时在原有 `--check-devices` 命令后加 `--build 90`。

- Mac 作为被控端，在连续的全帧 H.264 硬件编码中，符合要求的不透明采集帧可直接提交。其他合适的帧可以直接写入编码缓冲，包括 1661 × 1080 这类奇数宽度。接收端仍看到原尺寸，颜色与内存布局不匹配时自动走原有路径。
- 在「共享本机」展开「本次画面发送统计」查看两项累计帧数。两项都为零也可能是正常结果。切换到小范围更新、低刷新档或软件编码时，不能套用[全帧视频的能量结果](collaboration/handy-frame-efficiency.md#保留原尺寸的编码缓冲)。
- 应用继续使用 Swift 和系统视频框架。[Rust 列扫描](collaboration/handy-frame-efficiency.md#mac-91-再测三种输出尺寸)仅用于离线对照。协议、系统授权与锁屏保护不变。

## Apple 90 的静止画面与光标

[iPad 控制 Mac](collaboration/handy-device-check.html#apple90-pad-rc31a34) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple90-phonepc-rc31a34) · [Windows 控制 Mac](collaboration/handy-device-check.html#apple90-pcmac-rc31a34) · [Android 控制 Mac](collaboration/handy-device-check.html#apple90-androidmac-rc31a34)

- 本轮对应 Windows 0.15 RC 31 和 Android 0.15 RC 34。主要变化在 Mac 被控端。iPhone 和 iPad 仍支持 15.0，延续 89 的界面和交互。移动端运行 89 时可直接使用 Mac 90 的这项优化，无需重做配对。升级移动端时选原来安装的产品类型。
- Mac 连续收到内容相同的新采集图时，先核对有效像素再决定是否写入画布。移动指针仍要更新，修复细字仍要继续。单点变化不会被当成静止画面，连续运动会停用这项额外检查。协议、权限与视频参数保持不变。
- Windows RC 31 连续滚动的[跨端检查](collaboration/apple-windows-controls.md#apple-90-与-windows-rc-31android-rc-34)覆盖静止、转向、返回原位和正文以外的修改。仍在使用 RC 30 时可选[原版记录](collaboration/handy-device-check.html#apple90-padpc-rc30a34)。
- [能耗对照](collaboration/handy-frame-efficiency.md#在写入画布前核对原生画面)列明了有效场景和代价。[实机记录](apple-first-release.md#apple-90-实机检查)按两端版本选择。测试结果不含真实锁屏和实机电池续航。

## Apple 89 的连续滚动和键盘粘贴

[iPad 控制 Windows](collaboration/handy-device-check.html#apple89-padpc-rc29a34) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple89-phone-rc29a34) · [Windows 控制 Mac](collaboration/handy-device-check.html#apple89-pcmac-rc29a34) · [Android 控制 Mac](collaboration/handy-device-check.html#apple89-androidmac-rc29a34) · [Mac 控制 Windows](collaboration/handy-device-check.html#apple89-macpc-rc29a34) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple89-phonepc-rc29a34) · [iPad 控制 Mac](collaboration/handy-device-check.html#apple89-pad-rc29a34) · [Android 控制 Windows](collaboration/handy-device-check.html#apple89-androidpc-rc29a34)

- 对照 Windows 0.15 RC 29、Android 0.15 RC 34。最低支持 iOS 和 iPadOS 15.0。覆盖时选取与原应用相同的标准版或预览版。可先核对[移动 75 与 Mac 89](collaboration/handy-device-check.html#apple75mac89-pad-rc29a34)或[移动 89 与 Mac 79](collaboration/handy-device-check.html#apple89mac79-pad-rc29a34)。各方向按实际参加连接的设备版本独立保存现场记录。
- 在手机或平板的电脑键盘标题栏中粘贴自造的测试文本。切换目标、关闭键盘、选中修饰键或撤销权限后，之前的粘贴回调不再生效。恢复权限或取消选择后需重新操作，避免把旧内容送到不期望的位置。沿用系统的剪贴板访问提示和[共用键盘设计](collaboration/handy-design-v2.md#87-键盘标题与粘贴入口)。
- Mac 作为被控端，重复获取[已经逐字节核对过的同一张图](collaboration/handy-frame-efficiency.md#相同画面再次取样)可以复用原位图。连续滚动在验证位移后[缩小残余图块的扫描范围](collaboration/handy-frame-efficiency.md#连续滚动时只复查新露出的行)。保留原来的速率限制、确认机制和文字修复。不要求对端升级协议。
- 进程 CPU 和能量计数来自固定输入的合成对照。实机仍需分别测量总下载速率、实际显示帧率和输入到可见变化的延迟。回环取帧时间不能替代屏幕呈现时间。

## Apple 88 的光标和画面响应

[iPad 控制 Windows](collaboration/handy-device-check.html#apple88-padpc-rc29a31) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple88-phone-rc29a31) · [Windows 控制 Mac](collaboration/handy-device-check.html#apple88-pcmac-rc29a31) · [Android 控制 Mac](collaboration/handy-device-check.html#apple88-androidmac-rc29a31) · [Mac 控制 Windows](collaboration/handy-device-check.html#apple88-macpc-rc29a31)

[iPad 控制 Mac](collaboration/handy-device-check.html#apple88-pad-rc29a31) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple88-phonepc-rc29a31) · [Android 控制 Windows](collaboration/handy-device-check.html#apple88-androidpc-rc29a31)

- 对照 Windows 0.15 RC 29 和 Android 0.15 RC 31。[共用交互稿](collaboration/handy-design-v2.md#87-键盘标题与粘贴入口)已记录 175 项核对结果和原稿差异。移动端从 iOS 和 iPadOS 15.0 起支持。已有预览版时仍用预览版覆盖，保留应用身份。新旧端可分开核对，例如[移动 75 与 Mac 88](collaboration/handy-device-check.html#apple75mac88-pad-rc29a31)和[移动 88 与 Mac 79](collaboration/handy-device-check.html#apple88mac79-pad-rc29a31)。
- 在 Mac 控制 Windows 时，位图与光标在同一次图层更新中提交。改变窗口尺寸和桌面分辨率后，从测试页四角核对指针和点击落点。换到同分辨率的其他电脑时也要核对旧画面及时清除。[Mac 视图对照](collaboration/handy-frame-efficiency.md#mac-控制端的画面和光标)
- 手机和平板独立更新光标，保留原有鼠标和触控方式。核对三档大小、关闭悬停后的本地移动、慢速反向和键盘展开。转屏和捏合缩放后，点按坐标应继续和画面对齐。[UIKit 检查](collaboration/handy-frame-efficiency.md#移动端指针与桌面刷新)
- Mac 共享连续视频时，稳定接收到 60 Hz 新画面且传输和确认预算充足时可以提前取下一帧。保留带宽限制和低刷新率策略。独立合成供帧时输入到取帧 P95 的各轮均值为 41.39 毫秒，仍高于 30 毫秒。与 87 采用同步供帧的回环有不同的采样方式。实机需另外测总下行、面板刷新和输入到可见变化。[取帧对照](collaboration/handy-frame-efficiency.md#从画面发布到取走)

## Apple 87 的滚动与切换电脑

[iPad 控制 Windows](collaboration/handy-device-check.html#apple87-padpc-rc29a29) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple87-phone-rc29a29) · [Windows 控制 Mac](collaboration/handy-device-check.html#apple87-pcmac-rc29a29) · [Android 控制 Mac](collaboration/handy-device-check.html#apple87-androidmac-rc29a29) · [Mac 控制 Windows](collaboration/handy-device-check.html#apple87-macpc-rc29a29)

[iPad 控制 Mac](collaboration/handy-device-check.html#apple87-pad-rc29a29) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple87-phonepc-rc29a29) · [Android 控制 Windows](collaboration/handy-device-check.html#apple87-androidpc-rc29a29)

- 本轮核对 Windows 0.15 RC 29、Android 0.15 RC 29，移动端继续支持 iOS 和 iPadOS 15.0。原先使用预览版的设备请使用相同身份的升级包，避免创建第二个应用。
- 下载后用浏览器打开[验收页](collaboration/handy-device-check.html)，也可从本地仓库直接打开。可选 87 与旧端混装、Windows RC 29 搭配 Android RC 25 至 29。Android RC 29 新增兼容栏的双指切换、旋转与手势中断复核。换了实际参与的控制端或被控端才新建记录。87 与 86 可单独复核，不会把以前的通过项带到新版本。
- 在桌面内点信号旁的切换按钮，列表只切换连接。点「连接另一台电脑」回到设备页，点顶部标签名称切回原连接，叉号只关闭该标签。紧凑高度下列表自己滚动，当前项保持可见。「仅显示」会话从设备详情切回时仍保留原权限。[共用原稿与控件表](collaboration/handy-design-v2-controls.md#m27)
- Mac 发送连续滚动时优先检查上一段运动区域，仍逐像素核对。Apple 接收端在大幅竖直移动时复用备用画布，固定栏保持原位置。暂停和空闲时释放备用画布。请核对图文混排、转向、视口切换和恢复后的第一帧。[合成能耗对照](collaboration/handy-frame-efficiency.md#apple-87-的接收端滚动)
- [双向合成回环](collaboration/apple-windows-controls.md#apple-87-与-windows-rc-29android-rc-26)未包含显示扫描。Mac 发送的两轮 1080p 视频中，输入到取帧 P95 为 37.39 和 37.96 ms。仍需在真机验证每秒下载峰值、实际显示频率和输入到可见反馈。

## Apple 86 的滚动与临时邀请

[iPad 控制 Windows](collaboration/handy-device-check.html#apple86-padpc-rc28a25) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple86-phone-rc28a25) · [Windows 控制 Mac](collaboration/handy-device-check.html#apple86-pcmac-rc28a25) · [Android 控制 Mac](collaboration/handy-device-check.html#apple86-androidmac-rc28a25) · [Mac 控制 Windows](collaboration/handy-device-check.html#apple86-macpc-rc28a25)

- 推荐配套 Windows 0.15 RC 28 和 Android 0.15 RC 25。iOS 和 iPadOS 最低 15.0。日常使用从「我的电脑」连接，保留原配对。
- Mac 发送端会复用已补清的窄栏正文。iPhone、iPad、Mac 控制端在滚动时直接移动像素，减少裁剪和重绘。验收时在图文混排页面小幅滚动、快速折返、停住补清，留意旧帧残影、缺行和图片模糊。[画面与能耗对照](collaboration/handy-frame-efficiency.md#apple-86-的接收端滚动)仅覆盖合成素材和本机回环，仍需实机确认。
- 「临时邀请」默认核对本次安全码。若 Windows RC 28 机主在临时共享中明确选中本机，可在已配对电脑的「临时邀请」选择用途，开启「机主已指定这台设备」，点击「使用指定身份连接」。移动端从电脑详情的「更多」打开「邀请与诊断」。指定身份不会自动重连、接管、调整远端分辨率或共享剪贴板。
- 临时文件访问结束或中断，目录和待选文件随旧页失效。请关闭旧页再接受新邀请，或从「我的电脑」使用原配对。具体范围见[跨端约定](collaboration/apple-windows-controls.md#w-061-与-apple-86-指定访问)。

## Apple 85 的临时邀请与 Mac 视频

[iPad 控制 Windows](collaboration/handy-device-check.html#apple85-padpc-rc27a22) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple85-phone-rc27a22) · [Windows 控制 Mac](collaboration/handy-device-check.html#apple85-pcmac-rc27a22) · [Android 控制 Mac](collaboration/handy-device-check.html#apple85-androidmac-rc27a22)

- 推荐配套 Windows 0.15 RC 27、Android 0.15 RC 22。iOS 和 iPadOS 最低 15.0。普通配对仍从「我的电脑」进入。限时共享使用「临时邀请」和本次安全码，结束后不能从旧文件页进入普通共享。常用配对保持不变。
- 旧 Apple 包访问临时共享时请核对本次安全码，暂勿选择「使用已保存身份」。Windows RC 27 已修复 RC 26 完整授权的临时桌面拒绝读取纯文字的问题。仅显示、仅文件、撤权和文字混合文件时仍应拒读。
- Mac 发送连续全屏视频时，符合条件的硬件编码可少一次整帧复制。首帧、局部变化和无损补清保持兼容。详见[实测与限制](collaboration/handy-frame-efficiency.md#apple-85-的-mac-全帧发送)。回环的 59.94 帧/秒是解码速率，输入到解码 P95 仍超出 30 ms。请在验收页独立记录目标设备的实际屏幕表现。

## Apple 84 的剪贴板兼容

[移动控件 M22](collaboration/handy-design-v2-controls.md#m22) · [iPad 控制 Windows](collaboration/handy-device-check.html#apple84-padpc-rc26a20) · [iPhone 控制 Mac](collaboration/handy-device-check.html#apple84-phone-rc26a20) · [Mac 控制旧 Windows](collaboration/handy-device-check.html#apple84-macpc-rc25a17) · [Android 控制 Mac](collaboration/handy-device-check.html#apple84-androidmac-rc26a20)

- 手机、平板和 Mac 的「读远端文字」只更新草稿。已有草稿时先确认。进入桌面不会自动取回 Windows 剪贴板。系统粘贴、快捷键、本机复制和 iPad 到 Mac 的前台同步仍是各自原有入口。
- 普通配对需要已允许的控制和剪贴板。Windows RC 26 可读纯文字，文件与文字混在一起时不取任何一项。旧 Windows 可继续发送及粘贴，缺少纯文字读取能力时按钮置灰。Mac 的纯文字读取保持兼容。撤权或切出桌面时，已经在途的回复不应进入别的草稿。
- [RC 26 临时邀请](collaboration/apple-windows-controls.md)的已知限制是完整授权后也可能拒绝读取。失败时保留草稿，不自动重试。若原来允许，仍可控制和写入。验收页把临时邀请和普通配对分开。
- 84 包含 83 的画面处理。Mac 83 有独立构建，移动端从 82 直接升级至 84。混装可选[移动 84 与 Mac 79](collaboration/handy-device-check.html#apple84mac79-pad-rc26a20)或[移动 75 与 Mac 84](collaboration/handy-device-check.html#apple75mac84-pad-rc26a20)。手机和平板最低系统仍为 15.0。

## Apple 83 的画面处理

[控制端实测与复验](collaboration/handy-frame-efficiency.md#控制端按需转色) · [iPad 控制 Mac](collaboration/handy-device-check.html#apple83-pad-rc25a17) · [iPhone 控制 Windows](collaboration/handy-device-check.html#apple83-phonepc-rc25a17) · [Windows 控制 Mac](collaboration/handy-device-check.html#apple83-pcmac-rc25a17)

- Mac 被控端减少小范围更新时的重复比较，控制端在每台电脑「画面 → 更多设置」中选每秒 30 帧后，可以合并尚未转色的视频画面。自动与每秒 60 帧不等待合并。均沿用已有连接和权限。使用新版接收功能只需更新控制端。
- 移动端开「信号 → 详细诊断」，Mac 打开会话统计。有合并时会在 H.264 均值下方显示省去的转色次数。两项均值使用同一组已转色画面。切换电脑或暂停后清除旧样本。与图层替换及仅光标统计分开。
- 先在 30 帧档确认暂停视频后最后画面和光标不回退，再恢复原刷新上限。请分开记录两档，30 帧的样本不能代替 60 Hz 实屏验收。混用版本可选[移动 83 和 Mac 79](collaboration/handy-device-check.html#apple83mac79-pad-rc25a17)或[移动 75 和 Mac 83](collaboration/handy-device-check.html#apple75mac83-pad-rc25a17)。
- 同一台设备沿用原安装标识。安装前可以按[移动端签名检查](#为已登记的-iphone-和-ipad-打包)核对现有导出包。

## Apple 82 的视频诊断

[使用步骤、版本组合和验证记录](collaboration/handy-82.md)

本轮沿用[同一份 V2](collaboration/handy-design-v2.html#v80-live)。iPhone 和 iPad 支持 15.0 及以上版本。Apple 82 作控制端时，在移动端点左上信号，再点「详细诊断」。Mac 在会话统计中查看。[Windows RC 25 控制 Mac](collaboration/handy-device-check.html#apple82-pcmac-rc25a17)记录两秒窗口内的 PyAV 解码和转色。[Android RC 17 控制 Mac](collaboration/handy-device-check.html#apple82-androidmac-rc25a17)和[控制 Windows](collaboration/handy-device-check.html#apple82-androidpc-rc25a17)均分开记录最近一秒的输出与纹理接收。RC 24 与 RC 16 的记录保留在原对照组。

- 在 [iPad 控制 Mac](collaboration/handy-device-check.html#apple82-pad-rc25a17)、[iPhone 控制 Windows](collaboration/handy-device-check.html#apple82-phonepc-rc25a17)或 [Mac 控制 Windows](collaboration/handy-device-check.html#apple82-macpc-rc25a17)中，展开「全屏视频实测」下的「详细诊断采样」。只记录读数，避免填写真实地址、设备名或画面内容。
- 仅升级控制端可对照[移动 82 与 Mac 79](collaboration/handy-device-check.html#apple82mac79-pad-rc25a17)、[移动 82 与 Mac 81](collaboration/handy-device-check.html#apple82mac81-pad-rc25a17)。只升级主机可用[移动 75 与 Mac 82](collaboration/handy-device-check.html#apple75mac82-pad-rc25a17)。旧控制端不能补测新读数。
- 移动预览包用 `nice -n 19 python3 -IB scripts/build-mobile-local.py --check-devices preview --build 82` 预检。不会登记、配对、安装或启动实机。

## Mac 81 的滚动和桌面切换

这轮更新 Mac 发送端。移动端仍使用已签名的 80，iPhone 和 iPad 的系统下限是 15.0。沿用[统一交互稿](collaboration/handy-design-v2.html#v80-live)。Windows RC 24、Android RC 16 对照同一组状态、动效和键盘规则。

[Windows 控制 Mac](collaboration/handy-device-check.html#apple80mac81-pcmac-rc24a16) · [Android 控制 Mac](collaboration/handy-device-check.html#apple80mac81-androidmac-rc24a16) · [iPad 控制 Mac](collaboration/handy-device-check.html#apple80mac81-pad-rc24a16) · [测试条件与结果](collaboration/handy-81.md)

安装前核对现有移动包时，用 `nice -n 19 python3 -IB scripts/build-mobile-local.py --check-devices preview --build 80`。标准标识用 `standard`。此处指定构建号只供检查，不影响后续编译。

## Apple 80 的状态、接管和交互

[试用统一交互稿](collaboration/handy-design-v2.html#v80-live) · [结果与待测项](collaboration/handy-80.md) · [iPad 连接 Mac](collaboration/handy-device-check.html#apple80-pad-rc24a16) · [iPhone 连接 Windows](collaboration/handy-device-check.html#apple80-phonepc-rc24a16) · [Windows 控制 Mac](collaboration/handy-device-check.html#apple80-pcmac-rc24a16)

- 打开「我的电脑」，查看设备名旁的颜色和文字。已配对的设备在列表可见时依次检查。绿色「空闲」、橙色「控制中」、灰色「离线」。旧主机未提供状态时显示「状态未知」，仍可尝试连接。检测不占用桌面，也不会发出配对请求。
- 点击正在使用的设备进行连接。主机核实了控制端名称时，弹窗会说明是谁在用。点「返回」不影响现有桌面。只有取得有效接管许可才会出现「断开并连接」。暂时掉线会先尝试恢复。失败或被接管时有原因提示，已被接管的设备不会自动抢回。旧版不提供具体结束原因时，界面只显示能确定的情况。
- iPhone、iPad 点「设置 → 输入与操作 → 虚拟键盘」。连接后也可以点「输入」，打开带 V 的 Handy 键盘，点「配列与配色」，窄屏显示「配色」。按键特效默认关闭。Mac 和 Windows 的选择独立保存在本台控制设备。设备切换、弹窗和悬浮工具条的过渡跟随系统「减弱动态效果」。视频和光标不做补间。
- Mac 收到连续滚动、窗口拖动或切换空间的操作时更早检查画面变化，继续遵守带宽和显示确认限制。[跨端实现与测量条件](collaboration/apple-windows-controls.md#apple-80-的联调结果)记录了本机合成对照。真实网络上的帧率、回显与总下行需要一起实测。
- 通过 Tailscale 地址连接时保持 Tailscale 在线。如果系统代理影响该地址，可为当前目标开启「优先直连」。选项随换地址或退出清除。它不更改 Tailscale 的底层传输路径，也不取消身份核对。

需要对比升级前后时，可分别记录[移动 80 与 Mac 79](collaboration/handy-device-check.html#apple80mac79-pad-rc24a16)和[移动 75 与 Mac 80](collaboration/handy-device-check.html#apple75mac80-pad-rc24a16)。Windows RC 24、Android RC 16 是本轮对照。下拉菜单仍可选旧版。接管和中断原因的协议已经过隔离回环，实机状态、动效与输入手感须按被测组合单独记录。

## Mac 79 的远程主窗口

已配对并取得屏幕和键鼠权限的主控制端，在普通桌面上可以看到并操作 Handy。点击程序坞图标或菜单栏里的「显示 Handy」能找回收起的窗口。窗口在前台时，原有键盘映射继续生效。Windows 上的 Ctrl + ← / → 可用于 macOS 的左右空间，左 Ctrl 映射为 ⌘ 时请使用未改映射的右 Ctrl。详见 [79 跨端验收](collaboration/handy-79.md)。

配对安全码、扫码邀请和批准请求保留在 Mac 本机。查看、临时、纯键鼠、第二台控制设备已获准以及多版本同时运行期间，Handy 仍保护自身窗口。更改系统锁屏画面的访问范围前，请先断开远程控制。

## Apple 78 的滚动、连击与屏幕共享

- iPhone、iPad 在「设置 → 输入与操作 → 双指滚动」选择模式。Mac 在「连接设置 → 双指滚动」选择。默认「自动」，已识别的 Mac 使用精细滚动，Windows 与未识别的主机保留整格。可以针对比较切换「精细」或「整格」。设置保存在控制设备上，下一次手势生效。带刻度的实体滚轮保持整格。
- 使用控制端双击 Mac 的 Finder 文件夹或文本，Mac 依据本机双击速度、屏幕位置、窗口和控制端区分连击。锁屏登录仍按独立规则处理。见 [78 跨端核对表](collaboration/handy-78.md)。
- macOS 提示 HandyMac 要直接访问屏幕和音频时，由机主决定是否允许。桌面共享和系统登录画面均关闭系统音频采集。远程桌面需要录屏权限，关闭会影响可见画面。参见 [Apple 的权限设置](https://support.apple.com/zh-cn/guide/mac-help/mchld6aa7d23/mac)。
- 系统停止或拒绝直接采集后，Handy 暂停共享并记住暂停状态。普通熄屏和系统暂时中断不会写入这个标记。需要恢复时，在本机解锁，确认「系统设置 → 隐私与安全性 → 录屏与系统录音」允许当前 Handy，然后在「共享本机 → 自动接收与配对」选择「恢复屏幕共享」。恢复操作只解除 Handy 本地暂停。是否再次提醒取决于 macOS。暂停期间远端不会获得画面或桌面输入，键鼠专用连接保持其原有授权范围。

### 本机开发版的固定安装位置

保留分版本签名导出，日常使用可以安装到当前用户的 `~/Applications/HandyMac.app`。从此位置启动，更新时复用相同路径。先运行只读检查，确认旧版不在使用中并正常退出后才安装。

```sh
nice -n 19 python3 -IB scripts/install-mac-local.py --build 82
nice -n 19 python3 -IB scripts/install-mac-local.py --build 82 --apply
```

脚本仅处理本机签名的标准 Mac 包。它核对版本、应用标识、开发签名和签名要求，复核暂存副本后才替换，失败时尝试还原。它不会退出、启动应用或修改授权。遇到其他签名、降级、同号异包、正在使用的安装位置或符号链接时停止。旧的分版本目录和固定位置是两个独立副本，打开同一构建时单实例机制仍会激活已运行的版本。

固定路径便于排除升级时应用位置变化的影响。78 在已批准的设备连接后首次取画面时仍有系统提醒报告。应用启动时仅[检查现有录屏权限](https://developer.apple.com/forums/thread/839069?answerId=898801022)，实际采集会额外调用 ScreenCaptureKit。Apple 为符合条件的应用提供[持续屏幕捕获权限](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.developer.persistent-content-capture)，需要另外申请并获得授权，此开发包未使用。请勿改写系统隐私数据库或关闭安全机制。

## Mac 77 的保护画面

[联调计划和七张样图](collaboration/handy-77-plan.md#保护画面样例)以 Mac 端生成的画面为准。Android 手机、平板和 Windows 收到相同内容，旧客户端不需要升级协议。仅熄屏时可按提示唤醒。默认设置下确认已经进入系统锁屏，会说明「此 Mac 仅允许唤醒」。需要查看或操作真实登录窗口时，机主可在解锁后通过下方 74 的设置选择范围。它会影响所有已配对且获准控制的设备。

系统没有提供画面或返回空白时，新版会更新为「轻点重试画面」。遇到录屏权限失效时需要在 Mac 本地检查。解锁期间短暂核对原桌面时保持保护。无对应权限的连接只看到中性提示。保护画面不接收密码。具体能否显示、操作与正常解锁需在真机上分别验收。

## Mac 74 的锁屏接入

在 Mac 打开「共享本机 → 自动接收与配对 → Mac 锁屏时」。这项选择只保存在接收端，所有控制端共用，升级后默认「仅唤醒」。要从手机查看并操作真实锁屏，机主需要先在 Mac 本地选择「查看并操作系统锁屏」。锁屏期间不能修改这个选择。

| Mac 上的选择 | 已配对且本次获准控制主屏幕的设备 |
| --- | --- |
| 仅唤醒 | 可以点按唤醒休眠显示器。锁屏内容保持隐藏。 |
| 查看系统锁屏 | 在 macOS 提供登录窗口时显示它。点击和键盘操作不会传给登录窗口。 |
| 查看并操作系统锁屏 | 在已显示的系统窗口上尝试点击和键盘操作。系统决定是否接受事件并验证身份。 |

锁屏可能包含账户及通知。开启前请检查本机已有的配对。临时设备、只读设备、仅键鼠会话和未配对设备不能获取登录窗口。系统登录窗口与普通桌面分开采集，画面上限为 720p、每秒 6 次，有变化才更新，普通桌面仍使用原有设置。锁屏时不会转发普通桌面操作、文件和剪贴板。切走或断开即停止登录窗口采集。正常解锁后重新核对配对与权限，切回原连接。整机睡眠、合盖或用户切换仍会中断服务。

显示器休眠时可以点按「轻点唤醒屏幕」。系统暂时没有提供可用窗口时，Handy 会有限重试，之后可点按「轻点重试画面」。只在能看见并核对系统登录窗口时使用键盘。Handy 的提示画面没有密码框，不接收认证输入。若一直没有画面，请机主正常解锁，在 Mac「共享本机」查看最近一条结果。该结果只保存在内存中，不包含画面或输入。「已取得系统锁屏画面」只说明主机采集成功，手机显示和键鼠操作另行验收。

接收端使用 [ScreenCaptureKit 的应用包含过滤器](https://developer.apple.com/documentation/screencapturekit/sccontentfilter/init%28display%3Aincludingapplications%3Aexceptingwindows%3A%29) 限定系统登录窗口，输入只发给对应的 [系统进程](https://developer.apple.com/documentation/coregraphics/cgevent/posttopid%28_%3A%29)。未得到真实画面时不尝试整屏采集。普通录屏和辅助功能授权不能证明特定系统版本允许显示、操作登录窗口。没有开启系统屏幕共享服务，也没有更改锁屏或密码要求。

## iPhone 和 iPad 74 的外观

在「设置 → 本机与连接 → 界面外观」选择「跟随系统」「浅色」或「深色」。初次使用跟随系统。选择保存在当前设备，关闭设置和冷启动后仍然生效。切换时只更新本机界面，远端桌面的像素、会话和分辨率保持不变。

应用内的选项与主屏幕图标分开。普通图标沿用白底。在支持深色图标的主屏幕上，系统可根据主屏幕外观选择深色图标。iOS 和 iPadOS 的最低部署目标仍为 15.0。

可用 `nice -n 19 python3 -B scripts/check-mobile-layout.py --appearance-only` 在隐藏的 UIKit 窗口中检查两次进程启动、四种横竖屏尺寸、设置与主窗口的深浅色，以及同一测试连接和桌面合成像素。模拟器触控用例为 `TouchUITests/testMobileAppearanceFollowsSystemAndPersists`。图标仍需在主屏幕上检查。

## Apple 73 的画面刷新

73 沿用 72 的界面。点已配对电脑右上角的「…」，进入「画面」中的「更多设置」。默认用自动。选 30 或 60 帧/秒时，本机按固定节奏交付最新画面，避免多次小延迟累积成降帧。暂停、切换和恢复后从新画面继续。30 帧/秒可减少本机界面更新，主机仍可能按 60 帧/秒发送，流量需用码率选项另行控制。

Mac 共享桌面时，发送端检查两次纵向移动之间的左右边界，减少拖窗转向时误切滚动编码的情况。画面停止变化时不会重复发送相同帧。查看[回环及模拟器记录](benchmarks/apple-mac-controller-73.json)和[真机验收步骤](apple-first-release.md)。正式移动包最低支持 iOS 15 和 iPadOS 15。

## Apple 72 的使用变化

Mac、iPhone 和 iPad 使用白底应用图标。移动端点「连接桌面」显示简洁的连接过渡。需要重新配对时仍保留身份核对。Mac 和移动端切回已配对桌面或遇到短断重连时，尽量保留上次的画面与缩放。较长的等待显示恢复提示和取消按钮。静帧仅存内存。画面更新和授权就绪前不能发送操作，静帧也不计入接收帧率。窗口失焦时释放按键，返回时可以保留快捷栏，不自动恢复正在进行的按键或输入法组词。明确断开、身份失效和内存压力等情况会丢弃静帧。

Mac「设置」或「共享本机」内可选择「登录后自动启动 Handy」。默认不主动注册，由系统登录项控制。如需批准，按提示进入系统设置。请先把要长期使用的签名版本放在固定位置。此设置不改变「打开应用后自动接收」、系统登录、共享范围或配对授权。详见 [Apple 登录项说明](https://developer.apple.com/documentation/servicemanagement/smappservice/mainapp)。

在已配对电脑的更多选项里点「画面」。当前控制端可单独记住画面策略和 Windows 分辨率。展开「更多设置」选择远程画面刷新率，支持自动、30 和 60 帧/秒。该值限制当前控制端呈现完整画面的频率，不改显示器刷新率或码率。实际可见帧率受画面变化、网络、主机与设备性能影响。偏好按已配对主机身份保存在当前控制端，更换地址不会让另一台电脑继承。

## Apple 71 至 73 的连接兼容

推荐搭配 Windows 0.15 RC 21 和 Android 0.15 RC 10。Android RC 10 已加入「拖拽中」气泡和单次系统触感。Windows RC 21 已加入可选的登录启动。两端均可在控制端按电脑记忆画面设置，恢复连接时保留最后画面。参见[分版本验收](apple-first-release.md)。

两台控制端已各自配对并获准控制时，手动连接占用中的桌面会显示弹窗。关闭弹窗不会打断原桌面。只有主机确认支持交接时才可断开原桌面。旧安卓、仅查看、临时、受保护或正在传输的桌面不提供交接。旧版 v3 无法区分主动仅查看与不声明输入意图，按已保存的权限判断。详细边界见[跨端约定](collaboration/apple-windows-controls.md)。

Mac 键盘转发已开启时，左右 Option + Esc 都会发往远端。单独按 Esc 停止转发。Command 系统保留键和画布内的中文组词保持本机处理。

## Apple 70 至 73 的电脑列表和设置

iPad 横屏左侧列出电脑，右侧显示所选电脑。竖屏先显示列表，点一台后才进入详情。搜索时若键盘挤压窗口，添加入口随列表一起滚动。选中不会连接。可从下方「添加电脑」输入局域网电脑名、地址，或核对二维码。内网地址、单段电脑名和 `.local` 名称支持「优先直连」。切换到另一地址会恢复系统网络偏好。

详情里的「连接桌面」打开画面并请求已获准的输入能力。「鼠标与键盘」仅控制，不传画面。「文件传输」只访问本次选择的电脑。桌面已占用时可重新检查。符合[断开条件](protocol/desktop-release-v1.md)的已配对控制端还能在确认后断开原桌面，或断开并连接。文件访问仍按电脑端授权执行。72 的 iPad 点右上角三个点进入图标网格。在「连接方式」中查看地址和优先直连。其他入口包括设备名称、本机备注、邀请与诊断和移除配对。移除需要再次确认。旧版已经丢失的机型名称需要重新连上一次。

从电脑列表顶部的齿轮进入设置。画面策略和码率上限在「画质与流量」，保存为下一次连接的默认值。会话中临时改策略不会改动默认值。「快捷操作」和「外接键盘」同属「输入与操作」。外接键盘分别为 Mac、Windows 配置。旧称「实体键」的按钮用于将实体键盘按键发到远端，原「直通中」表示正在转发。现在默认隐藏。在「设置 → 外接键盘」开启「在桌面显示外接键盘开关」后，桌面显示「外接键」，点一下进入「转发中」，再点或按 ⌘. 退出。只粘贴本机文字无需启用转发。

在已配对电脑上连接桌面时，若对方回复桌面占用，设备页上方会出现「设备使用中」弹窗。可关闭后留在当前设备或重新连接。仅当该电脑为当前控制端提供有效断开凭据时才会显示「断开原桌面」。确认页可选「仅断开」或「断开并连接」。如果占用者已经变更，请重新检查。

## iPad 桌面工具与 Windows 分辨率

点左上角信号查看 TCP 往返、下载和接收帧率，点叠屏图标切换电脑。按住任一图标滑动即可一起移动。72 松手后仅吸附上、左、下三边，避开右侧工具栏。点「连接状态」标题右侧的「详细诊断」展开或收起。信号显示桌面通道的 TCP 平滑往返时间，低于 30 ms 显示四格，30 至不足 60 ms 三格，60 至不足 120 ms 两格，120 ms 起一格。开始采样前、空闲或三秒无有效读数时为灰色。格数不代表 Wi-Fi 场强、画面帧率或触摸到显示的总耗时。

75 中，收起状态的右侧箭头可沿边缘上下拖动。点开后工具栏在右侧垂直居中，从上到下是画面、鼠标、输入、收起。收起时箭头回到上次拖动的位置。断开按钮单独出现在屏幕右上角，收起后隐藏。在首页选择显示外接键盘时，输入下方增加一个转发开关。点画面或鼠标，在工具栏左侧选择选项。点空白处只关闭面板。鼠标模式可切换悬停，触控模式可切换光标显示。光标大小有小、标准、大三档。文件传输从所选电脑详情进入。

「画面」中的分辨率仅对已配对、允许控制、同时声明 `reconfigure`、`display-mode` 和 `viewport` 的 Windows 桌面开放。可选 1280 × 720、1600 × 900、1440 × 1080、1920 × 1080 或电脑原始分辨率。按 Windows 返回的实际尺寸显示就近匹配或拒绝。更换画面策略或码率不会取消本次选择。72 在接收尺寸右侧点「调整分辨率」进入二级选择。默认只调整本次会话。若已在电脑的「画面」中保存非原始尺寸，连接时会在收到新画面且获准控制后申请一次，之后手动选择也会更新本机记忆。选「原始分辨率」可取消记忆。仅旋转或切回仍连接的桌面不会重新请求。电脑有人在本地调整时以本地为准。断开时 Windows 负责恢复，遇到本地变更不会强制覆盖。

## 移动端拖拽与快捷键

在鼠标模式按稳再移动，或在触控模式拖动目标。刚按稳的双圈表示准备就绪。进入拖拽时，画面中上方出现「拖拽中」，支持触感且系统允许的设备在开始时反馈一次。暂时停住仍保留气泡。松手、取消、多指中断、失焦或桌面尺寸突变时结束。气泡不拦截触摸。不要用真实文件做首次检查。

在键盘栏点编辑进入「快捷键设置」。Windows 和 Mac 分开列出名称与按键映射。点一行编辑，左滑删除。底部「添加快捷键」进入编排，点「完成」返回列表。可反复修改，最终点列表右上角的「保存」一次提交。取消后可以选择放弃修改。

## iPad 桌面输入与粘贴

在允许控制的 iPad 桌面上点「输入」打开系统键盘。上方快捷栏默认空白，只显示为当前目标系统保存的快捷键。右侧依次打开快捷键设置、带 V 的电脑键盘、语音输入或收起键盘。设置也可从首页「设置 → 输入与操作 → 快捷键设置」进入。Windows 和 Mac 各有独立清单。

75 在 iPhone 和 iPad 的「设置 → 输入与操作」中增加「键盘打开时允许操作桌面」，默认关闭。开启后，系统键盘和 Handy 自带键盘上方的画面均可操作，支持鼠标和触控两种模式下的点按、移动、拖动、双指滚动和捏合缩放。仅限当前控制设备，对它连接的所有电脑生效。关闭时键盘和快捷键仍可使用，收起键盘即可继续操作画面。打开输入法时先显示完整画面，收起后恢复原缩放。若输入期间手动缩放，以新的缩放为准。

点输入法自己的收起键，或点快捷栏右端的收起键，都会留下快捷栏。点键盘上箭头重新输入，点最左侧的左箭头折叠整条栏。只剩右箭头时点它即可恢复快捷栏。

「键盘＋V」打开 Handy 内的电脑键盘。75 根据当前目标自动选择 Mac 笔记本或 Windows PC 布局。Mac 的空格两侧为 ⌘，Windows 的空格两侧为 Alt，宽屏下 Windows 可同时显示导航键和数字区。主键区有 Esc、F1 至 F12、字母和方向键。点「导航与数字」切换到导航键、小键盘和其他功能键。窄窗口可滚动。左右修饰键分别选择，再点普通键发送一次组合并松开。要只发修饰键，点「单独发送」。切换设备不会带走未发送的选择。旧 Mac 未支持的键位会置灰。

75 支持从 iPad 系统键盘粘贴整段文字。含换行、制表符或连续空格的整段输入会保留原有空白，避免逐行模拟回车。目标程序可能自行调整排版，单行文本框不适合检查空行。也可在 iPad 复制纯文字，回到当前桌面后按外接键盘 ⌘V，或打开「键盘＋V」点粘贴本机文字。电脑需允许共享剪贴板。Handy 在这次操作中将文字写到当前电脑的剪贴板，确认成功后向 Mac 发送 ⌘V，向 Windows 发送 Ctrl+V。系统要求允许粘贴时按需选择。每次最多 16 KiB UTF-8 文字，不传图片、附件和格式。在电脑键盘上手动组合 Ctrl+V 或 ⌘V、仅控制通道和明确标为「远端粘贴」的指令仍使用电脑原有的剪贴板。

72 在 iPad「设置 → 共享剪贴板」增加「将新复制的文字同步到 Mac」，默认开启。只在前台已配对、已获准控制和共享剪贴板的当前 Mac 桌面同步新复制的单条纯文字，会替换这台 Mac 的剪贴板，不自动发送 ⌘V。刚开始连接不会推送原有文字。切换目标会重新建立基准。图片、文件和带已知保密标记的内容不自动传输。需要完全手动操作时请关闭。iPhone 和 Windows 方向仍用手动粘贴。

切到其他应用后，[iPadOS 可以暂停 Handy](https://developer.apple.com/documentation/uikit/preparing-your-ui-to-run-in-the-background)。如仍在同一桌面，回前台后会检查新的文字，系统可能要求[允许粘贴](https://developer.apple.com/documentation/uikit/uipastecontrol)。需要停在另一应用并直接在附近 Mac 按 ⌘V 时，可在两台设备满足同一 Apple 账户、接力、蓝牙和无线局域网等条件时使用 [Apple 通用剪贴板](https://support.apple.com/zh-cn/102430)。这一路径由系统提供。

主动粘贴时，收到确认前切换连接、退出键盘或撤回权限会取消后续按键。遇到写入回执丢失，电脑的剪贴板可能已经更新，请先核对再重试。断开、修改权限、旧主机未支持剪贴板时，不自动粘贴电脑的旧内容。

## Apple 68 的键盘与右击

Mac、iPhone、iPad 的物理键位与快捷按钮使用同一份 [104 键位置表](protocol/pc-physical-keys-v2.json)。Windows 两侧 Win 对应两侧 ⌘，Ctrl 对应 Control，Alt 对应 Option。主键区与小键盘可以单独改键。Mac 端使用普通输入时可本地组词，持续按键直通时发送物理位置。被控 Mac 将远端 Caps Lock 作为本次输入的字母状态，释放输入时清除，不更改本机键盘指示灯。

连接中，Mac 在快捷键菜单打开「完整键盘」。iPhone 和 iPad 在快捷键面板选「按键」，点「导航」可切换到字母、数字、小键盘或功能键。切换左右两侧可分别选择修饰键。点普通键发送一次组合，或点「发送」单独发送已选的修饰键。切回「常用」或关闭面板会清空选择。虚拟按钮直接使用目标键盘上的位置，不会重复套用实体键映射。

组合操作可使用 `按键 RCTRL+NUM7`、`按键 RCMD+NUMPLUS`、`按键 NUMENTER` 等。指定 Mac 目标时还可用 Help、Clear 和 F13 至 F15。在 Windows 上保留其各自的 Insert、Num Lock、Print Screen、Scroll Lock 和 Pause 键名。实际功能由目标系统和应用决定。

连接未声明 `keyboard-104-v1` 的 Mac 时，小键盘回车仍独立，数字、小数点和四则运算可按字符输入。使用修饰键时尝试主键区等效组合，可能受键盘布局影响。接收端无法表示的七个键位会在执行组合前拒绝。Apple 68 接收桌面时，只在已授权键鼠的主画面上声明新键表。选择「仅控制」时仍使用兼容键位。仅查看不会获得输入权限。

Mac 68 修正了鼠标松开时可能出现的零次点击。同一个按键的按下、拖动和松开共享事件编号，右击只发一组原生右键事件。参见 [Apple 点击次数说明](https://developer.apple.com/documentation/coregraphics/cgeventfield/mouseeventclickstate) 和[实机验收步骤](apple-first-release.md#apple-68-的键盘与右击)。

## Apple 67 的连接提示

已配对、已建立的主桌面遇到系统锁屏时保持静默保护。仅键鼠或部分旧主机在桌面建立前可能拒绝接入，Apple 端在连接入口显示「暂时无法接入这台 Mac」。不需要删除配对。Windows 客户端使用自己的连接提示。

## Mac 66 的中文输入位置

Windows RC 17 起可以使用 Mac 提供的插入点。已配对的 Windows 获准控制主桌面后，Mac 仅在编辑动作后的短时间内尝试定位。坐标来自已有辅助功能授权下的[文字范围边界](https://developer.apple.com/documentation/applicationservices/kaxboundsforrangeparameterizedattribute)，按实际编码画面缩放。不请求新权限，不读取文字、标题、选区正文或剪贴板。输入焦点不明确、安全输入、选中一段文字、切到后台、撤权、屏幕休眠或锁屏时不提供坐标。部分网页和自绘编辑器无法返回插入点，Windows 可继续按点击位置定位。

## Mac 66 的版本切换

打开不同构建时，先在「切换 Handy 版本」决定是否切换。默认按钮是「关闭旧版并打开新版」。这会中断旧版的连接和文件传输。选「保留旧版」或按 Esc，旧版即使收在菜单栏也继续工作。下次启动仍会询问。同版重开复用原进程。多开控制窗口和切换标签无须切换版本。65 及以前的启动器不含此检查。

仅处理同一用户、同一应用标识且签名符合当前要求的 Handy。正常退出遭拒或等待 15 秒仍未退出时，本次启动停止。拒绝强退，不删除历史目录或配对。此逻辑在创建 SwiftUI 窗口、菜单栏及自动接收服务之前执行。移动端入口不变。

## Mac 65 的远程桌面与显示器

「共享本机 → 自动接收与配对 → 远程控制期间防止闲置熄屏」默认开启。仅在已配对、当前授权且协商了键鼠的主桌面上临时防止显示器闲置熄灭。Windows 窗口失焦或切到另一台设备时继续保持。切换到后台标签仍会停发画面。锁屏、撤权、切换用户、断开或停止接收时释放。仅监听、只读、临时、鼠标和文件连接都不会保持亮屏。

不调整亮度，不模拟鼠标，不改系统电源设置。选择「仅接电源时」会随供电状态更新，选择「跟随系统」或关闭防闲置熄屏则允许正常熄屏。防闲置熄屏会增加电量消耗，系统仍然可以锁屏。相关接口见 [Apple 显示器电源请求说明](https://github.com/apple-oss-distributions/IOKitUser/blob/main/pwr_mgt.subproj/IOPMLib.h) 和 [锁定屏幕设置](https://support.apple.com/guide/mac-help/change-lock-screen-settings-on-mac-mh11784/mac)。

显示器已休眠时，符合条件的控制设备接入、切回或点按可发起限频的显示器唤醒请求。锁屏期间不采集桌面、不向登录窗口发送输入。原有三种整屏提示合并为无文字、无光标的黑底，覆盖最后一帧。正常解锁后核对原用户和授权，再恢复新桌面。唤醒显示器无法解开系统锁屏，整机睡眠期间也不能保证 TCP 在线。

## 构建 64 的本机解锁和移动端设置

Mac 本地解锁后，可以停在原来使用的应用里。Handy 在菜单栏也会核对当前账户和控制台状态。若解锁通知比系统状态早到，仍在等待的已配对前台桌面会继续每两秒复查一次。如果漏掉解锁通知，Handy 会先确认本次锁定期间曾经显示系统登录窗口，或受保护数据曾经不可用。随后还要确认原账户的普通应用恢复前台，显示器已亮，两次检查均未报告锁定，受保护数据也已可用。单独亮屏、等待或网络活动都不能解除锁定。重新核对屏幕权限和设备授权后才恢复画面，等待期间的输入会被丢弃。

可在测试设备上先连通桌面，让 Handy 留在菜单栏。锁屏时应仅见等待图，随后在 Mac 本机解锁，保持其他应用在前台。检查原来的连接能否直接恢复新画面和新的鼠标操作。再试一次把控制端切到其他设备后解锁，切回原标签页之前不应发送桌面。整机睡眠仍按下节处理。

iPad 首页选择电脑时，已完整显示的连接卡片保持原位。卡片被遮挡时，页面只滚动到能看到卡片的位置。iPad 和 iPhone 在「设置 → 快捷操作」编辑本机组合，返回设置再点「完成」。桌面内的「快捷键」和「输入」仍在原处。Mac 在「连接设置」中也能进入「快捷操作」，或者直接用侧栏入口。

在「快捷操作」点「快捷按钮」，选择目标键盘，再点选修饰键和一个普通键。可切换到另一侧，重复点同一键取消，选另一个普通键保留修饰键。名称留空时使用按键名。每种键盘可存 48 个按钮。点已保存的按钮可编辑或删除。桌面内的「快捷键」只列出目标平台的收藏。点选创建的 Control 始终是 Control，已有组合中的 CTRL 仍沿用原来的平台转换。

### 两种接收端检查

- `nice -n 19 bash scripts/check-mac-entry.sh --console` 在隔离接收端串行模拟八种事件顺序。原有五种场景之外，再测解锁通知早到、通知未到，以及系统登录窗口在前台但受保护数据始终可用。
- `nice -n 19 bash scripts/check-mac-entry.sh --observe-console` 只适用于本机系统已锁定时的现场诊断。未锁定时返回 77。测试读取实际控制台状态和通知，在本机临时端口用测试身份连接，画面、输入、配对记录和电源请求均为替身。它不会锁屏、解锁、唤醒或读取真实桌面。最多等十分钟，看到 `HOLD ONLY` 只说明锁屏期间连接保持，不能据此认定解锁恢复通过。

### Windows 控制 Mac 时的复制

使用 Windows 0.15 RC 16 与 Mac 64，在已允许键鼠和剪贴板的桌面上启用「跨机文字」。Windows 复制测试文字后回到原连接，用 Win + V 粘贴。反方向先在 Mac 的普通应用内选中文字，从 Windows 按 Win + C。无新选区、切换应用或权限失效时不会沿用旧剪贴板。此功能只传纯文字，文件和富文本仍使用原来的明确操作。见 [W-040](collaboration/apple-windows-controls.md)。

## 构建 63 的唤醒恢复

整机睡眠会中断原来的 TCP。启用自动接收时，Handy 会在系统唤醒后尝试重新监听。如果此时钥匙串暂时不可读取，Handy 会依次等待 0.25 秒、0.75 秒和 2 秒，最多再静默尝试三次。每次重试都要核对当前会话和系统权限。机主停止接收、关闭自动接收、再次锁屏或身份不匹配都会终止本轮重试。仍无法读取时，在「共享本机」检查本机授权。

「共享本机」也会识别监听刚就绪时已经发生的熄屏或锁屏。之后首次建立的桌面连接会显示为「有新桌面接入」。可用 `nice -n 19 bash scripts/check-mac-entry.sh --receiver` 隔离复测通知顺序、钥匙串延迟和取消条件。检查使用临时偏好和模拟的权限与钥匙串结果，不会锁定电脑。

另用 `nice -n 19 bash scripts/check-mac-entry.sh --console` 检查接收端和控制端之间的 TLS 连接。脚本只在本机回环地址开启临时端口，使用临时身份和固定测试画面。分别模拟启动时熄屏、启动时锁屏、连接期间锁屏、接入时才检测到锁屏，以及控制端切到后台后解锁。最后一项还会模拟钥匙串暂不可用，验证切回前没有新画面。每次都要收到等待画面，恢复后确认新画面与输入，期间不能重复配对或重新拨号。此检查不操作真实锁屏和桌面。

## 构建 62 的持续接收

在 Mac 上打开「共享本机 → 自动接收与配对 → 防止 Mac 闲置睡眠」。默认在接电和电池供电时都保持接收，电池续航会缩短。可选仅接电源时、仅有连接时或跟随系统。关闭窗口或收起到菜单栏不停止接收。点「停止接收」或退出 Handy 即释放[防止闲置睡眠的活动](https://developer.apple.com/documentation/foundation/processinfo/activityoptions/idlesystemsleepdisabled)。不会修改系统电源、密码或锁屏时间设置。

| Mac 当前状态 | 已配对且可看桌面的设备 |
| --- | --- |
| 只有[显示器熄灭](https://developer.apple.com/documentation/appkit/nsworkspace/screensdidsleepnotification) | 已有连接保留。前台新接入或切回时向系统[请求唤醒显示器](https://developer.apple.com/documentation/iokit/1557127-iopmassertiondeclareuseractivity)。有控制权的设备也可点一次等待画面，该次点击不会操作桌面。本机屏幕可能亮起。 |
| Mac 已锁屏，系统仍运行 | 可以连接等待。只显示 Handy 绘制的等待画面。暂停真实桌面、光标和输入，关闭其他访问通道。机主通过系统解锁后，重新核对权限和配对，再恢复当前桌面。 |
| 电脑已睡眠、合盖进入睡眠或切换到其他用户 | 原会话结束。若已启用自动接收，正常唤醒并回到原账户后尝试恢复监听。 |
| 主动停止、退出 Handy、重启后还未登录 | 无法接入。停止后请主动重新开启接收。 |

亮屏或解锁后，「共享本机」会显示最近一次熄屏或锁屏期间的接收情况。原连接保持、期间新接入、连接已断开和仅接收待机分别记录。它只反映桌面连接状态，不能证明画面已显示。记录只在内存中保留一条，停止接收后清空。

锁屏等待仅限预先批准的桌面设备。临时授权结束，未配对设备不能在锁屏时新增绑定。此版本不提供远程登录或代输 Mac 密码。被撤销的设备不能恢复桌面。仅键鼠连接与未能安全保留桌面的情况仍可返回旧版锁定提示。

开发者可选用 `nice -n 19 bash scripts/check-mac-power.sh` 验证系统登记的防睡眠请求。测试进程短暂持有自己的闲置睡眠请求，仅检查自身进程的计数。默认接收和客户端离开后都只有一条整机请求。构建 65 另核对控制桌面期间单独的一条显示器请求。锁屏后释放显示器请求，停止接收或释放对象后两项归零。测试不监听网络、不请求亮屏、不修改系统设置。它不覆盖真实熄屏后的画面恢复。

在 Mac 上从本仓库的 `build` 或已核验签名的 `~/Applications/HandyMac.app` 启动唯一的 Handy 接收端后，可以运行 `nice -n 19 python3 -I -B scripts/check-mac-reception.py` 读取一次本机状态。`incoming` 和 `outgoing` 分别统计本进程在默认端口上已建立的入站和出站 TCP 通道。一台设备可以有多条通道。无法核实进程或监听端口时会报错，不能据此断定空闲。输出不含端点、设备名或进程号，不连接对端，不改变睡眠设置。

`past_timeout` 为真表示取样时仍有入站通道，系统输入闲置时长与 Handy 显示器防睡眠请求时长都达到当前供电模式下的熄屏时间，主屏仍亮。计时未知或关闭自动熄屏时不会标记为真。单次取样不能证明同一会话连续存活、用户已解锁或控制端能恢复操作。

需要确认闲置后是否仍有流量时，在本机运行 `nice -n 19 python3 -I -B scripts/check-mac-reception.py --confirm`。工具间隔 6 秒取两次样，只在内存中比对同一进程的连接端点与字节计数。不读取传输内容，不向对端发送数据。

- `same_incoming` 表示两次入站连接集合相同，计数均未回退。仅有数量相同不足以判定。
- `two_way_traffic` 表示至少一条匹配通道在取样间收发字节均增加。无法匹配时输出 `null`。短时没有双向数据不能直接判为断线。
- `idle_both` 表示两次都达到同一闲置阈值，入站连接匹配，系统闲置计时和显示防睡眠计时均未回退。保活也会产生流量。此检查不能代替控制端画面与输入验收。

## 构建 60 的断开与接入

断开后立即重连，如果已验证设备的新连接先于原连接的结束消息到达，Mac 会给原连接最多约 400 毫秒自行结束。空闲时直接处理。接收端在「共享本机」显示最近一次受阻的时间和原因。成功接入、关闭接收或点击「知道了」会清除。不会自动挤掉已有连接，也不需要为占用重新配对。其他平台版本差异见 [A-030](collaboration/apple-windows-controls.md#a-030--windows-再连接-mac-时的占用提示)。

系统共享菜单由 [macOS 的 ScreenCaptureKit](https://developer.apple.com/videos/play/wwdc2023/10136/) 管理。收起 Handy 窗口仍保留已获准的共享，无法通过 Handy 把系统菜单切换成圆点。等待连接或单独使用键鼠时不采集屏幕。桌面断开，或者支持暂停的控制端切走后，Handy 停止该桌面的屏幕采集。屏幕采集配置不包含系统音频。

## 构建 59 的多设备操作

- **Mac**　在远控窗口顶端点「设备」或按 ⌘T，原连接留在标签栏。选择另一台电脑开始控制。点标签切换，点标签上的 × 只断开这一台。⇧⌘[ 和 ⇧⌘] 依次切换上一台、下一台。在设备页按 ⌘T 可添加电脑。
- **窗口**　顶栏齿轮和 ⌘, 打开连接设置。正在控制时，这里修改的是下次连接使用的表单。⌃⌘F 切换当前窗口全屏。主窗口的「收起到菜单栏」会隐藏窗口并保留接收服务，点菜单栏 Handy 的「显示 Handy」恢复。审批或模态窗口需先处理。
- **iPhone 和 iPad**　用「更多」中的「连接另一台电脑」保留当前页面。iPad 沉浸布局还可直接点左上角信号旁的设备数。进入设备页后可以按名称切换或关闭单个连接。仅当前控制页可操作。
- **文件**　全局「文件传输」先列出设备，在该页搜索名称或地址，选定后才请求文件访问。Mac 宽窗口从侧栏进入，窄窗口可用首页「文件传输」。设备行「浏览这台电脑的文件」和桌面内的文件操作指向明确的设备。文件页不更改首页的选择。手动地址、详情和安全核对仍可查看地址，身份验证仍依赖保存的密钥和证书。
- **后台**　两端均支持 [画面暂停](collaboration/apple-multisession.md) 时，切走释放输入，暂停确认后主机停采、停发，继续应答心跳。切回先接收完整画面，再允许输入。Windows 0.15 RC 9、旧 Mac 暂无这一扩展，可能超时，回前台后依据原配对和重连偏好恢复。系统挂起、睡眠、锁定、授权到期或撤销可能终止连接。

## 构建 58 的键盘与配对

本轮对接 Windows 0.15 RC 9 和 Android 0.15 RC 5。以往构建的权限和按钮说明仅供对照。测试时请在被控电脑打开[左右键检查](collaboration/handy-keyboard-check.html)。

**Windows 控制 Mac**　用 RC 9 打开远程画布，从「键盘 → 自定义物理键位」修改。默认左右 Win 分别对应左右 ⌘，左右 Ctrl 仍对应各自的 Control。「本次将左 Ctrl 映射为 ⌘」为可选项。系统拦截 Win 时可使用「下一组按键附加 Win / ⌘」。Ctrl+Alt+Home 用于退出控制。RC 8 过滤了物理 Win，需升级查看器。

**Mac 控制 Windows**。画面就绪且 Windows 授权控制后，当前窗口自动接收键盘。点画面也可恢复焦点。按 ⌘. 退出转发，在「键盘」中选择「将键盘焦点移到远端」重新启用。切换窗口、换键位或改变画面尺寸会释放按住的键。仅查看时不发送键鼠。

- 默认按物理位置对应，左右 ⌘ 对应左右 Win，左右 Ctrl 保持原样，左右 Option 对应左右 Alt，Shift 也分左右。复制用 Ctrl+C。要让 ⌘ 代替 Ctrl，可在「键盘 → 自定义键位 → 选择预设」中更改。菜单里的远端复制、粘贴和系统快捷键始终按目标平台发送。
- 在「自定义键位」里分别选定左右修饰键的目标。点「添加普通键」可改字母、数字、方向键、标点等。支持多对一，所有源键松开后才释放目标。点「恢复默认」后保存可整套还原。「取消」不写入设置。设置仅保存在当前控制设备，分 Windows 和 Mac 两套。
- 「按键直通」使用上述设置。「使用本机输入法」在 Mac 完成选字后发送文字，⌘V 发送本机剪贴板文字。两种模式可随时切换。macOS 自己处理的组合键可用「键盘」菜单中的 Win+Tab、Win+空格等入口。
- 右 Ctrl 改为右 Win 后，同时按住右 Ctrl、右 ⌘，先松右 Ctrl。远端右 Win 会在右 ⌘ 松开时才释放。请交换顺序再试。单独按 ⌘ 时会等到松开再发，避免误触本机快捷键时在远端打开开始菜单。
- 若显示「Windows 未开放键鼠」，请由机主在 Windows 的「设备与权限」中修改对应设备，允许键鼠、文字输入与显示适配后重新连接。RC 9 新常用设备默认预选控制，旧设备保留原授权。详见[双向对接](collaboration/apple-windows-controls.md)。

**iPhone 和 iPad 外接键盘**。在「输入 → 自定义实体键位」编辑，保存后点「实体键」转发。快捷键面板和虚拟键盘仍按目标系统发送。收到独立的左右键事件时按对应位置映射。系统只给出组合键标志时无法判断左右，使用左键。可用右 Shift 映射 Esc、右 Ctrl 映射右 Win 复查。

**首次配对**。控制端主动连接，在被控电脑核对两端安全码并允许。Apple 控制端核实证书和本机身份后自动进入，不需要再点确认。正常重连在新会话验证和首帧就绪后恢复控制，旧按键和手势不重放。合成联调保留测试图确认。

**共享此 Mac**。新安装在系统权限已具备时默认选中屏幕、键鼠及文字、手动交换文字剪贴板、本地卷浏览下载和新增文件。批准前请核对范围。可停止接收后收窄或点「全部允许」。记住的权限只在当前接收范围内生效。原来仅查看的设备维持原范围，断开后在「共享本机 → 自动接收与配对」选该设备的「应用当前权限」即可更新。手选的传输文件夹不保存。

**临时连接**　Windows 机主先开启「共享本机 → 临时共享」。选择「本次核对安全码」时，每条后续通道沿用本次访客身份。直接指定一台已配对设备时，仍用原有身份，权限以本次邀请为准。访问结束后不自动重连。

**Mac 临时授权**　在机主审核区单独选择临时权限，最多 15 分钟，可提前结束。临时桌面断开即失效。仅文件临时访问允许在期限内分次传输。不开剪贴板，不保存新配对，不自动重连。构建 58 能识别机主把普通请求改为临时的回包，后续通道沿用访客身份。旧查看器可能保留地址或证书，临时权限仍会在 Mac 到期。

## 构建 56 的锁屏和键鼠提示

Mac 锁屏时终止共享，开启自动接收且系统仍清醒时保留 TCP 监听。已配对主设备通过签名验证后可收到锁定提示。解锁后重新检查系统权限和配对。睡眠、切换用户和主动停止接收会关闭监听。旧客户端可能显示远端占用。

连接桌面时若主机未开放输入，点画面下方的「仅查看」了解如何修改。iPhone 和 iPad 的「输入」菜单可以直接打开快捷键。[实机复测步骤](apple-mobile-acceptance.md)列出了 Windows RC 9 新授权和历史仅查看设备的对照。

## 构建 55 的接收与移动控制

完整步骤见[真机核对清单](apple-mobile-acceptance.md)。以下内容优先于早期构建说明。

- 自动接收由 Mac 应用持有。无需保持共享页可见。手动停止会保持到本次退出。要停用下次启动时接收，关闭「打开 Handy 时自动接收」。
- 仅显式记住的主设备可在被控 Mac 上复用授权。每次仍校验原主机证书及新的签名挑战，并将已授予权限限制在当前共享范围内。系统权限、文件夹、剪贴板和第二台设备邀请独立处理。仅凭名称、IP 或附近发现不能授权。已有会话需要扩大范围时须另行申请。
- iPad 普通桌面默认全屏。左上角信号入口包含简要信息和画面选项。右侧「输入」提供键盘、批量输出和语音。键盘跟随远端系统显示快捷键。可在「更多」恢复顶部工具栏。切换到其他应用会释放输入，返回时保留或重新验证原连接。后台不断线受系统挂起、网络和主机超时影响。

## iOS 15.0 和 iPadOS 15.0

从构建 41 起，iPhone 和 iPad 的最低部署目标为 15.0。构建 39 安装包和构建 40 测量源码仍要求 16.0。首次验证请在 Mac 用新目录检出源码，选用标准版运行以下检查，已有的签名包保持原样。

```bash
nice -n 19 bash scripts/check-apple.sh
nice -n 19 python3 scripts/build-mobile-local.py --check-target
nice -n 19 python3 scripts/check-mobile-layout.py
```

- 第一条包含完整移动 App 的模拟器 SDK 类型检查。第二条直接构建未签名的 arm64 设备目标，核对应用清单和 Mach-O 记录，再清理临时产物。它无需配对、开发证书或 HandyMac 应用。若本地准备了离线语音库，还会检查 iOS 真机库的最低系统要求。
- 第三条在 Mac Catalyst 上分别检查默认布局和 15.0 回退布局。新系统模拟器可分别运行 `testIOS15DraftSurvivesDirectTyping`、`testIOS15MenuKeepsOrderAndDraftDuringRotation` 和 `testIOS15WindowsInvitationRequiresReviewAndOnlyPinsTheAddress`，覆盖旧版输入菜单、分开直输与草稿、邀请核对与固定地址。这些检查完成后仍需在 15.0 设备上验证。
- 真机调试可直接在 Xcode 中给 HandyMobile 选择开发团队与设备。iPad 能独立连接 Windows，无需先配对 Mac。使用 Windows 正式接收端的 IP，默认 TCP 47993。首次连接选择「仅显示」，在两端核对安全码再授权。仅使用 Handy PC 临时共享时，Windows 的对方地址应填写这台 iPad 的 Tailscale IPv4。
- 在 15.0 上验证横竖屏、窄屏、局域网授权、扫码或手动添加、文件选择、文字草稿与直输。扫码只解析 Handy 邀请，收起页面或进入后台时停止。相机不可用时仍可手动填写地址。初次连通后再按需测试控制、剪贴板和文件权限。

## 清理本机构建

阶段版本通过回归后，先逐包复核构建号、签名、最低系统和权限。核对 Mac 与通用移动包，确认新导出可用、相关验证记录已保存、旧版本及临时目录均未用于运行或调试，再清理上个阶段的产物。移动端同一安装包应同时支持手机和平板。若某一版还在测试、缺少对应替换包或仍在使用，先用 `--keep-build` 保留，等验证结束再清。

仅保留最新阶段时，先预览 `nice -n 19 python3 scripts/clean-apple-local.py --latest-only --sizes`。确认列表只含可重建目录后再用相同选项加 `--apply`。清完复查保留的包和可用空间。需要保留部分缓存时单独核对目录，避免一并清除仍在使用的构建目录。

命令都从仓库根目录运行。分配大小可能包含写时复制的共享块，实际空间变化以磁盘为准。

- 默认按安装标识保留最近两代 Mac 和移动包，仅识别同时支持 iPhone 和 iPad 的设备包。旧语音包仍能单独识别，清理脚本不会将它们当作标准包的替代品。只需最新进度时，在预览和执行命令中都加 `--latest-only`。每种配置都按 Mac 和移动端分别保留最新可用的包，只有 Mac 包的新版本不会挤掉上一版移动包。打包副本须与导出包逐文件核对内容后才能清理。可重复添加 `--keep-build 版本号` 保留指定构建，预览和执行时都要加。已清理的历史版本路径仅作验收记录。
- Mac 入口检查和读取对照结果的脚本各自创建临时目录，在正常退出、编译失败或运行报错时删除本次可执行文件。Windows 回环脚本把测试程序、配对用的合成身份和测试文件放在本次临时目录，退出时一并清理。
- 默认保留现用的增量构建缓存。一次工作完成后可在预览和执行时加 `--include-current-caches` 释放这部分空间。下一次编译需要重新构建。
- 不清理系统级 Xcode 目录、模拟器、依赖原件、源码、密钥或配对记录。带额外文件的应用目录、非本项目的工作区和有依赖检出的缓存会被跳过。

## 为已登记的 iPhone 和 iPad 打包

用未嵌入实验性语音模型的工程按顺序打包。先完成 Mac 包，再检查 iOS 签名条件。已有同版本 Mac 包时，跳过第一条。

```bash
nice -n 19 bash scripts/build-mac-local.sh
nice -n 19 python3 -IB scripts/build-mobile-local.py --check
nice -n 19 python3 -IB scripts/build-mobile-local.py
```

- 移动端脚本只使用本机已安装且未过期的 iOS 开发描述文件。要求对应 Mac 包的开发证书、团队和 HandyMobile 标识均匹配。优先使用精确匹配，通配符按匹配范围由窄到宽选择。同等匹配有歧义时停止。
- Xcode 管理的描述文件由 Xcode 本机选择。脚本不启用账户更新和设备注册。导出前检查内嵌描述文件、应用标识、签名团队、证书、构建号和设备族，已有同名包时停止。两种构建都不自动安装。
- 同目录的 `HandyMobile.app` 是 iPhone 和 iPad 通用开发包，只能用于其描述文件覆盖的设备。可在 Xcode 的设备窗口安装，或直接用 HandyMobile 目标在本机选择团队和设备运行。请勿公开含设备描述文件的包。

### 更新已有移动预览版

标准包与预览包的应用标识不同。如果设备上已经是预览版，在标准工程中使用 `nice -n 19 python3 -I -B scripts/build-mobile-local.py --preview`。它核对同版本 Mac 开发签名、预览版专用标识或可匹配的通配描述文件、iOS 15.0 最低版本、设备族、显示名称和内部构建号，再导出到独立的 `build/Apple-版本号-Preview/HandyMobile.app`。从 103 起，两种安装标识的显示名称都为「Handy」。运行 `--check-devices preview` 可只读核对设备覆盖。更新同一设备时选与原应用标识匹配的包，不必同时安装两个版本。现有签名验证不替代升级后的配对复测。

`--preview` 仅用于匹配早期安装标识，内容同标准包。已安装旧离线语音包时，按原标识覆盖更新，可保留应用数据。离线模型不再随包分发。

### 现场安装前核对

这里仅检查已经导出的同版本应用，不构建、不登记也不安装。连接并解锁准备测试的设备。如果设备或系统要求信任或授权，交由机主判断。标准版运行 `nice -n 15 python3 -B scripts/build-mobile-local.py --check-devices standard`。检查预览标识的安装包时把最后一个参数改为 `preview`。

脚本先核对两端签名和移动应用内嵌的开发描述文件，再按 iPhone 和 iPad 汇总 Xcode 可见的实机。仅在本机内存比对设备标识，不显示设备名称、标识或证书。模拟器不参与。结果全为零时无法判断设备是否已登记。若同类设备有多台，请逐台核对。登记匹配仍需机主安装、启动并验收实际连接。

## 日常连接

在 Windows 开启正式接收，打开本机已签名的 `HandyMac.app`。构建 49 的「我的电脑」页优先显示固定地址，其次是最近配对的电脑。核对地址后按回车或点「连接桌面」。桌面已在另一窗口打开时会切到那个窗口。二维码带有独立的指纹约束，仍须另行核对。

用图钉固定或取消固定目标。「设备列表」合并显示固定地址、配对记录和本次局域网搜索结果。点一行只选择地址。Mac 上已保存的电脑可以直接点行内按钮连接。放大镜用来筛选地址或本窗口上一次连接的机型。只有点「搜索局域网」才开始查找，发现结果不代表授权。启动、固定和选择目标都不会发起桌面连接或读取钥匙串。

在构建 49 点「连接桌面」右侧的箭头可以改成仅显示、仅控制或文字模式。文件按钮单独打开授权范围内的位置。手机和平板有独立「鼠标」按钮。Mac 在侧栏或齿轮菜单中打开「连接设置」，手机在底栏点「设置」，iPad 宽屏可用侧栏。横屏较矮或使用放大字号时打开顶部齿轮。这里可以设画面策略、码率和自动重连。未连接时打开「快捷操作」只能在本机编辑组合，录音和执行留在获批会话中。

旧版保存的地址会自动沿用。固定地址不授予控制权。首次正式配对需双方核对安全码。已授权时仍校验证书和签名，缺少已保存的身份或指纹时会停止。核实设备后可在「管理配对」里重新请求授权。测试工具的临时配对不能用作正式授权。

Mac 开发版可运行 `bash scripts/build-mac-local.sh`，使用本地唯一可用的 Apple Development 身份签名，保留旧构建。每次构建使用独立的 Xcode 目录，签名通过后将应用移到 `build/Apple-版本号/HandyMac.app`。从构建脚本输出的完整路径启动。旧版若仍从缓存目录运行，先保留对应的导出包和缓存，等待机主退出。始终沿用同一开发身份和应用标识，便于 macOS 跨版本识别应用。临时签名的旧构建切换到新版时，系统可能分别询问本机身份和主机指纹的访问权限。核实是自己安装的 HandyMac 请求访问 Handy 的钥匙串项后，用户可选择「始终允许」。不需要把 Mac 登录密码发给对端。参见 [Apple 的签名说明](https://developer.apple.com/documentation/technotes/tn3127-inside-code-signing-requirements)和[钥匙串权限说明](https://support.apple.com/en-gb/guide/mac-help/kychn002/26/mac/26)。

「联调与诊断」收起了临时测试、单次诊断和 TCP/TLS 对照，平常连接可跳过。优先直连仍由用户手动选择，退出应用或换目标后清除。

从构建 30 起，桌面或文件连接遇到证书变更时会先停止。请手动展开「核对证书指纹 · SHA-256」，逐行比较已保存和本次收到的全部 64 个十六进制字符。机主可在 Mac 正式接收窗口展开当前证书，或在 Windows 的接收窗口选择「核对指纹」。未核实前请保持断开。取消或切换目标会清除本次对照，已保存的身份仍然有效。

iPhone 和 iPad 在已授权控制的正式会话打开触控板，按住「按住体感移动」转动手腕。松手、滑出按钮、关闭触控板或离开当前场景都会停止采样。横竖屏切换时重新定位。体感不可用时仍可单指移动、双指滚动。只有相对鼠标位移发往受控端。

### Mac 菜单栏与接收端钥匙串

从构建 54 起，点主窗口标题栏右侧的「收起到菜单栏」。黄色最小化键仍由系统管理。屏幕右上角的 Handy 图标可查看接收状态、显示主窗口、停止接收或退出。收起窗口保留接收状态。若有待核对的请求，回到主窗口由机主决定。菜单栏没有批准入口。

构建 55 启动接收时先尝试静默读取钥匙串中的本机证书、私钥和配对。如果系统要求本人处理，请在「共享本机」点「开始接收」并核对系统提示。首次成功后，Handy 在本次运行的内存中复用已校验的身份。这个缓存仅用于再次启动接收，不保存登录密码。收到锁屏、熄屏、睡眠、用户切换或退出通知后清空缓存。构建 55 在锁屏、睡眠或切换用户时暂停接收。要主动结束共享，请点「停止接收，保留配对」。如需撤销某台主设备的长期权限，请在「自动接收与配对」中点该设备的「取消配对」。

1. 用同一份签名包测试。没有其他设备在用时启动接收，若 macOS 询问是否访问钥匙串，先核对操作、应用和项目，再由本人选择。[Apple 的钥匙串访问说明](https://support.apple.com/zh-cn/guide/mac-help/kychn002/mac)解释了单次允许与始终允许的区别。
2. 保持应用运行和屏幕解锁。停止接收后再次启动，核对是否重复询问。拒绝访问、身份损坏或证钥不匹配时应停止启动，不能自动覆盖原身份。退出重开或锁屏后的结果另记。
3. 只记录提示发生的步骤与次数。不要记录密码、私钥、地址或安全码。Mac 主动连接另一台电脑、对端安全码核对与 macOS 录屏或辅助功能授权分别测试。

### 从 iPhone 或 iPad 连接 Mac 主屏幕

1. 两台设备接入同一个可信网络。Mac 打开「共享本机」（48 及更早为「共享此 Mac」），勾选「共享主屏幕」。只看画面需要录屏权限。要控制桌面，再选「允许已批准的设备使用键鼠和文字输入」，并允许辅助功能。剪贴板和文件可保持关闭。
2. 构建 48 在共享页分别显示当前应用检测到的两项权限。若按钮提示权限未生效，按需点「请求屏幕录制权限」或「请求辅助功能权限」。由机主在「隐私与安全」核对当前 Handy 的[录屏](https://support.apple.com/zh-cn/guide/mac-help/mchld6aa7d23/mac)和[辅助功能](https://support.apple.com/zh-cn/guide/mac-help/mh43185/mac)。返回后可点「重新检查权限」。系统要求重开时退出并重新打开同一份 Handy。
3. 已在等待接收时可直接连接。尚未接收时，首次添加可点「接收并显示二维码」。已有固定地址可点「开始接收」。接收前会按所选范围检查权限，缺少任一项都会说明原因并保持关闭。只想查看画面时可手动取消键鼠选项。等待接收后再选两台设备都能访问的地址。
4. iPhone 或 iPad 选择已保存的电脑，或在「添加电脑」里扫码并核对目标，点「使用此地址」。选择「仅显示」或「显示与控制」，点「连接」。首次配对或升级后提示缺少配对时，在移动端发起配对或点「重新请求授权」。双方核对设备和安全码后，Mac 机主点「安全码一致，允许并记住」，Apple 57 自动完成连接。临时共享可在「临时连接」中选定本次权限。
5. 看见 Mac 主屏幕后再核对比例、点击与文字。配对后可在下次接收时直接重连。若只给过临时权限，需要控制端在「管理配对」中点「重新请求授权」。固定地址和扫码都不会替代授权。

构建 47 的移动端可沿用扫码流程。Mac 47 需先在共享页底部点「开始接收」，再点「显示添加设备二维码」。若两个开关或按钮在系统授权后仍不可用，请先核对运行版本。测试图只能验证操作测试图的流程，不能验收真实桌面。

### 系统已允许，Handy 仍提示权限未生效

先确认运行的构建并点「重新检查权限」。如果这台 Mac 曾用过临时签名的开发包，系统里已开启的权限可能仍对应旧程序。用相同的应用名和标识重新编译，并不保证能匹配已有的[代码签名要求](https://developer.apple.com/library/archive/documentation/Security/Conceptual/CodeSigningGuide/AboutCS/AboutCS.html)。应用不能读取其他程序的授权，也不会自行修改系统记录。

由机主确认需要更新旧记录后，停止接收并退出 Handy。可在「隐私与安全」移除对应列表中的旧 Handy，再添加并允许当前版本。也可按 [Apple 的单项重置说明](https://developer.apple.com/documentation/xcode/resetting-access-to-protected-resources-in-macos)，只运行下列与失效权限对应的命令。命令只撤销当前用户对这款应用的相应决定，之后仍需本人重新授权。

```sh
tccutil reset ScreenCapture org.lanremote.handy.mac
tccutil reset Accessibility org.lanremote.handy.mac
```

重新打开当前 Handy，进入「共享本机」（旧版为「共享此 Mac」），按需请求录屏或辅助功能权限。回到共享页检查两项状态。只查看主屏幕无需开启键鼠输入。不要重置其他应用、清空钥匙串或删除配对。

### 添加电脑与查找附近设备

构建 49 在「我的电脑」点「添加电脑」，先显示附近设备，也可以使用扫码或手填地址。构建 31 到 48 点地址旁的二维码图标。连接前请先核对被控电脑。扫码、查找和选择都只会填入地址，只有手动连接才会开始设备核验。已固定的 Windows 地址仍可直接使用。

- **iPhone 和 iPad** 可扫描 Windows 完整版接收窗口或 Mac「扫码配对」（旧版为「显示添加设备二维码」）里的二维码。点「使用此地址」后再连接。相机不可用时可以直接填地址或粘贴添加链接。Apple 控制端始终使用 PC 桌面端口，Windows 二维码中的旧服务端口不改变它。二维码中的指纹会额外限制首次配对，不能替换已保存的指纹。
- **Mac 接收端** 在正式接收后可选择显示二维码，或者开启「允许局域网内的 Handy 查找此 Mac」。二维码只在当前窗口生成，不写入文件。可发现默认关闭。停止共享会撤销发布。构建 48 的合成联调也可手动显示二维码，仍不发布附近服务。Handy 自己的窗口从共享画面中过滤，建议授权后收起接收窗口，在控制端点击目标应用再输入。
- **查找附近电脑** 每次持续最多 6 秒，仅处理指定的 Bonjour 服务。Mac 还会发送一次兼容 Windows 的 LANREMOTE/1 局域网请求。仅将来自合法本地地址、端口和匹配请求的答复列为候选。手机和平板查找 Windows 需要对端发布兼容的 Bonjour 服务。不能广播的网络可使用二维码或固定地址。

实现参考 [Apple 相机扫描](https://developer.apple.com/documentation/visionkit/scanning-data-with-the-camera)、[局域网权限](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy) 和 [ScreenCaptureKit 应用过滤](https://developer.apple.com/documentation/screencapturekit/sccontentfilter/init%28display%3Aexcludingapplications%3Aexceptingwindows%3A%29)。

### 另开窗口和组合操作

在 Mac 点「新建连接窗口」可连接另一台电脑。每个窗口独立选择目标，只有主窗口可开启接收。切换窗口后，原窗口释放按键并中止未完成的组合。使用新协议的两端会分别验证画面与操作连接。首帧、授权和操作通道均就绪后才开放控制。旧端仍可用单通道。

Mac 顶部高亮当前使用的页面。连接后，窗口宽度达到 800 点时显示工具名称，窄窗保留图标。显示会话的「全屏」与「断开」分开。进入或退出全屏会释放当前连接的输入，不切换远端分辨率。收起顶栏后点「工具」恢复。

在已获控制权限的窗口打开波形按钮。Mac 宽窗用「组合与语音」，窄窗简写「操作」。iPhone 和 iPad 提供组合与语音输入。每行可填写一个按键、等待或文字步骤。先在空白测试文档中试用。手动保存的组合留在本机，请勿放入敏感信息。可用系统听写或键盘填写草稿，核对后点「确认发送」。

### iPhone 与 iPad 操作

构建 69 在平板上默认使用[新版设备页](#apple-69-的电脑列表和设置)和[键盘功能条](#ipad-桌面输入与粘贴)。下方涉及体感、浮动触控板和旧版模式选择的说明仅适用于保留相关入口的布局。

- **快捷输入** 构建 42 起，工具栏展开或收起时均可点右下「输入」或键盘图标。选「虚拟键盘」直接输入已确认文字，选「批量输出」打开原草稿，点「发送」才提交。选「语音输入」后需主动点「开始录音」，标准版会提示缺少模型。触控板占用底部时，入口会移到上方或缩成图标。极矮窗口可在文字框旁打开。仅查看、临时联调和等待恢复控制时不提供此入口。
- **快捷键** 在显示与控制或仅控制时打开「快捷键」。「常用」中第一排依次为远端复制、远端粘贴、撤销。第二排为保存、切换窗口或应用，以及目标系统的桌面或搜索。Mac 用 ⌘，Windows 用 Ctrl，另有 Win+E 打开文件资源管理器。复制与粘贴在远端电脑上执行。需要两端传递内容时请用[手动交换剪贴板](#手动交换剪贴板)。
- **按键和组合** 「按键」可选择多个修饰键，再点回车、方向键或功能键。只对这一次按键生效，单选修饰键不会发给电脑。切回「常用」或收起会清空选择。「组合」进入可编辑的多步操作。大字号或窄窗下向上滑动查看剩余按键。
- **独立鼠标** 构建 49 首页可直接点「鼠标」，只请求控制，不接收桌面。先在主机上允许输入，核对设备后再操作。断开后保留原来选择的工作模式。
- **鼠标与触控** 在桌面的鼠标菜单选「使用鼠标」或「使用触控」。鼠标模式单指移动，轻点左击，按稳约 180 毫秒再滑动拖拽。双指轻点右击，同向滑动滚动，捏合调整本地倍率。「悬停（Hover）」默认开启，关闭后单指移动只改变本地光标，点击、拖拽或滚动时同步落点。触控模式直接点击手指所在位置，可单独选择「显示鼠标」。两项偏好独立保存。平移和缩放归入「画面」，旧版保留的「浏览」会先进入本机查看。
- **工具栏** iPad 浮动栏顶部收起，底部断开。普通工具栏点「全屏」收起，点右侧「工具」恢复。窄窗中未显示的「剪贴板」「画面」和「快捷键」收入「更多」。右下键盘图标仍可打开输入菜单。浮动触控板、体感和光标大小在「更多 → 光标与体感」。指针尖端标明落点，缩放时保持原有大小。文件传输需对方授权。「画面 → 铺满画面」只拉伸本机视图。「更多 → 旋转画面」只请求当前窗口转向。[系统支持请求窗口转向](https://developer.apple.com/documentation/uikit/uiwindowscene/requestgeometryupdate%28_%3Aerrorhandler%3A%29)时由系统决定是否执行。iOS 15 和 iPadOS 15 使用设备旋转，需关闭方向锁定。
- **本地放大** 在「画面」中点「浏览与缩放」，展开面板也可用放大镜。初始为 2 倍，单指平移、双指捏合，或用减号和加号调整到 1 至 4 倍。光标可见时可点瞄准图标将视野移到光标附近。点「完成」保留倍率和位置，点「还原」回到完整画面。横竖屏变化会按窗口大小重新计算可见范围，远端尺寸改变或连接中断时清除局部视野。
- **调整时的输入** 进入本机查看时会先松开按键，移除远端输入区域和触控板。调整期间手势只改变本机视野。点「完成」后，轻点、单指拖拽、双指滚动和外接指针沿用相同的局部画面坐标。「仅显示」时可直接双指捏合，放大后单指平移。手势只在本机生效。放大不更改主机分辨率，不会向对端发送新的画面配置。
- **全屏触控板** 在「显示与控制」里选「更多 → 光标与体感 → 全屏触控板」。「仅控制」里点手指图标。单指滑动移动光标，轻点左键，双指轻点右键，双指滑动滚动。要拖动，先按住，看到双圈后再移动手指，抬手即松开。「显示与控制」约 180 毫秒后给出提示，「仅控制」约 500 毫秒。支持触感的设备会同时轻振一次。静止长按不会启动拖动。点手指图标收起提示，点「退出全屏触控板」恢复原操作。切到后台会退出全屏触控板。
- **竖屏控制** 开启鼠标并展开工具栏后，上方按原比例显示整张桌面。空间足够时，下方留出手势区、常用快捷键、左右键和输入。快捷键会根据已核对的电脑平台选择 Command 或 Ctrl。触摸方式、字号或窗口尺寸不适用时，保留整屏画面和通用工具。点「全屏」可收起下方区域。
- **外接鼠标与触控板** 在支持间接指针输入的设备上，将指针移进「显示与控制」的画面。悬停会移动远端光标。按下左键即可拖拽，右键或中键按系统送达的按键转发。滚动锁定开始时指向的位置。拖出画面、换窗口、变更缩放或切换画面尺寸会松开按键。工具栏和半透明触控板保留原本的操作。
- **实体键盘** 桌面工具栏中先选「更多 → 显示实体键盘按钮」，再点「实体键」开始转发当前窗口收到的按键。「仅控制」和展开面板中可直接点「实体键」。启用后按钮显示「直通中」。再次点按、按 ⌘. 或切换窗口退出。构建 57 控制 Windows 时，⌘ 默认对应 Win。需要用 ⌘C 复制时，可选左右 ⌘ 分别对应左右 Ctrl 的预设。控制 Mac 时保留 Command。聚焦文字框用本机输入法组词，检查后点「发送」。系统保留的按键可能不会交给 Handy。
- **直接打字** 构建 36 起，先在电脑上选好编辑位置，再点文字框左侧的「直输」。[输入法组词](https://developer.apple.com/documentation/uikit/uitextinput/markedtextrange)和候选修改留在本机。选中文字或直接输入英文后立即发给当前电脑。点「完成」返回原草稿。需要检查整段内容时，直接用默认文字框和「发送」。
- **键盘功能条** 在桌面点「输入」直接打开键盘。上方从复制、粘贴、Esc、Tab、撤销开始，向左滑可看到方向键、全选、剪切、保存、退格、删除和回车。「复制」操作电脑上选中的文字。构建 69 起，桌面的「粘贴」发送本机文字。要粘贴电脑上已有的内容，请在完整快捷键中选「远端粘贴」。「仅控制」的功能条仍使用电脑的剪贴板。
- **退格与回车** 正在组词时退格只修改本地文字，其余功能键等选词结束后再用。「显示与控制」和「仅控制」可用输入框右侧的退格按钮删除电脑上的文字，回车会发送按键。纯文字模式没有功能条，回车发送换行，无法退格删除已发送的文字。单次文字不超过 16 KiB，封包不超过 32 KiB。提交内容被拒后，在再次输入有效文字或重新进入直输前，暂停全部远端编辑键。
- **切换目标** 在桌面鼠标模式打开键盘后仍可定位、点击和缩放。切到其他会话、断线或撤回权限时会结束当前输入。未确认的输入不会带到下一次连接。另一台设备仍可能改变电脑上的焦点，请注意核对。不要在直输里输入敏感信息。
- **纯文字输入** 只开放文字相关操作。显示模式先等待可用画面，普通设备在身份与会话恢复后可以继续输入。关闭面板或切换应用时，旧操作失效。

### 手动交换剪贴板

1. 剪贴板权限可单独关闭。Mac 在「共享本机」中同时选择主屏幕、键鼠和「允许主设备手动交换剪贴板文字」，再开始接收。构建 57 对新安装且满足条件的常用设备默认选中。仅向可信任的主设备授权，先检查本机剪贴板里是否有敏感信息。
2. 进入允许控制与剪贴板的正式桌面。iPad 点「更多 → 剪贴板」，iPhone 在快捷栏或「更多」里选择「剪贴板」，Mac 在顶栏打开。可以粘贴本机文字、手写草稿或点「读远端文字」。读取只更新草稿。要改变本机内容再点「复制纯文字到本机」。
3. 核对后点「写入远端剪贴板」。确认写入后，Mac 选「键盘 → 远端粘贴」，iPhone 或 iPad 选「快捷键 → 远端粘贴」。接收端明确支持样式时，可给整段文字添加粗体、斜体和下划线。Mac 和 Windows 0.13 RC 1 至 RC 4 的接收端支持这三种样式。连接 Windows 0.12 RC 1 时只显示纯文字操作。被拒绝时不会降级重发。Apple 端不支持图片、附件和后台同步。
4. 每次最多 16 KiB UTF-8，消息编码后也需满足 32 KiB 限制。点击取消或发生断线后，若已经发送写入请求，先核实远端结果。Mac 机主可点「立即撤销剪贴板权限」，不必结束桌面。重新开启需停止接收，再手动选择权限。

### 离线语音开发验证

当前只发布标准版。独立离线语音包已停止分发，保留本地识别原型，供后续评估在同一产品中内置。

以下命令仅供在隔离的源码副本中验证模型。已准备好完整缓存时可在第一条命令添加 `--offline`。签名打包脚本会拒绝含实验运行库或语音资源的工程。

```sh
nice -n 15 python3 scripts/prepare-voice.py --platform apple
nice -n 15 env HANDY_VERIFY_VOICE=1 swift test -j 1 --no-parallel --package-path ipad --filter OfflineSpeechTests
```

准备脚本校验模型和运行库，保留原词表，另外生成一份保留不完整 UTF-8 字节的词表。识别后先拼回完整字符，再转换简繁。原因见 [sherpa-onnx 的字符丢失修复](https://github.com/k2-fsa/sherpa-onnx/pull/3965)。测试将固定短句写入临时音频，不打开麦克风。系统需已具备 Samantha 和 Tingting 两种声音。

## 在 Mac 上找到合成联调

1. 打开 HandyMac，核对左上角的构建号。构建 12 至 29 的 TCP、TLS 和 hello 对照流程相同。旧版可继续使用。若要换版本，请等本次会话结束，由本机用户停止接收并退出，再打开新版。
2. 构建 49 在左侧栏下方点「合成联调」，窄窗或旧版在顶部。确认出现四色图和「接收已关闭」。这一步只预览测试图。手动点「开始接收」后检查等待连接的状态。
3. Windows 端输入 Mac 地址并选择远程桌面。核实设备、两端安全码和「合成联调 · 仅测试图」后，再由 Mac 用户允许。无需授权真实桌面或键鼠。完成后点击「停止测试」。

| 看到的界面 | 如何处理 |
| --- | --- |
| 只有「预览校准」 | 这是 HandyPreview 离线示例。请打开 HandyMac。 |
| 提示需要 macOS 14 | macOS 13 支持控制端。接收和合成联调需要 macOS 14 或更高版本。 |
| 旧版首页没有顶部按钮 | W-002 至 W-004 在下方「共享此 Mac」内提供开关，接收期间隐藏。更早的构建可能没有此功能。 |
| 已经在接收 | 左上角显示本次模式。切换页面不会切换授权或停止接收。需要更改模式时由本机用户先停止原接收。 |
| 无法监听 TCP 47993 | 检查旧版或其他接收端是否仍在运行。避免同时启动两个接收端。 |

## Apple 控制 Windows

1. 在可信局域网或已有的虚拟局域网启动 Windows 接收端。Apple 端核对已显示的地址或输入 Windows IP 或主机名，选择工作模式，Apple 49 点「连接桌面」或对应的模式。旧版 Mac 点「远程桌面」，旧版移动端点「连接」。若系统询问，请在本机核对应用和用途后决定是否允许访问本地网络。
2. 在两端核对本次安全码。仅在设备和安全码均符合预期时，在 Windows 点击允许，Apple 57 核对本机身份后自动进入。私钥和叶证书指纹保存在钥匙串，已配对地址列表保存在本地偏好设置。指纹变化会中止连接。先独立核实主机身份，再决定是否移除旧记录。
3. 显示模式在收到完整画面后进入桌面。点击或拖动画面，打开触控板使用右键和滚动按钮。Mac 在「显示与控制」中点击远程编辑区即可输入。移动端可用文字框、实体键盘和快捷键。仅显示模式在本地禁用输入。仅控制和纯文字输入使用独立 controller 角色，在 state 就绪后开放操作。
4. 点击「断开」结束会话。移除本地配对不会撤销对方记录。要撤销授权，请在 Windows 端移除该设备。

显示模式在连接前可以选择画面策略。构建 49 默认「自动平衡」，静止时用无损图块补清晰，连续大幅运动可切换到 H.264。「办公清晰」用 JPEG 和无损图块，「视频优先」更早启用 H.264。统计区显示最近解码的类型，只有 VideoToolbox 返回实际解码状态时才标注硬件或软件。视频解码失败后本次连接请求恢复到 JPEG 或无损图块。

从构建 15 起，Mac、iPhone 和 iPad 在「显示与控制」或「仅显示」模式下都能在连接前选择「画面流量上限」。可选 256、512、1024、2048、4096 kbps，默认 4096 kbps。这个选项与画面策略相互独立。它只影响画面请求，文件传输、控制消息和加密开销另计，首屏等单次传输可能短时超过所选速率。

### 连接中调整画面策略与上限

构建 49 打开「画面」，可在对端明确支持重新配置和 H.264、且上限至少为 1024 kbps 时切换三种策略。仅支持调速的会话仍可改画面上限。Mac 从「办公清晰」或低于 1024 kbps 开始接收的会话没有协商视频能力，需要以「自动平衡」或「视频优先」重新连接。视频错误回退后，本次连接不再打开视频。

构建 34 起，在 Mac、iPhone 或 iPad 上打开「统计 → 调整画面上限」。适用于已明确提供在线调整的正式桌面，包括 Windows 0.12、0.13 RC 1 至 RC 4 和 Mac 构建 34。「仅显示」也可调整。切换无需重新配对或读取钥匙串，文件传输和独立输入连接保持原状。临时测试、仅控制、纯文字及较早的接收端不提供这个菜单。断线恢复后如需继续控制，请先核对新画面。

- 「请求画面上限」是本机发出的选择。收到对端状态后，另列「主机报告上限」。两者可能暂时不同。以「其中画面」查看实际流量。自动重连会沿用最后选择，退出应用后恢复默认值。
- Mac 在上次画面发送完毕、获得确认并用完对应等待时间后切换。连续调整时采用最新选择。「本次画面发送统计」中的「当前画面上限」显示已生效的值。现有画布、图块缓存和主屏幕分辨率保持不变。
- Mac 在低于 1024 kbps 时使用办公画面。起初已协商视频的连接可以调回高档恢复视频，解码或编码失败后本次保持办公画面。起初没有协商视频的连接需在连接前选择合适的画面策略与上限。

### 查看延迟与流量

构建 82 把图像处理细分为两个本地阶段。最近一帧处理包含协议解析、解码、转色与必要的画布处理。在下行速率的同一采样周期内，另按成功的 H.264 画面计算 VideoToolbox 解码调用和转色输出的每帧平均耗时。后者包含像素缓冲区访问、颜色转换与生成图像。两项都已包含在本机处理时间内，样本数不含图块或光标。没有成功的视频样本时省略该行。切换设备、重置画面或暂停时清除上段统计。

移动端另记录图层等待。两帧靠得很近时，后一帧有时会等到下一次刷新再交给图层。只保留一个候选画面。统计完成等待的帧数与最长等待，被较新帧替换的次数单列。没有等待或替换时省略该行。显示回调有单独的计时窗口，不能把这些数相加作为操作回显，也不能据此推断屏幕实显帧率。

构建 47 会按实际画面和黑边位置调整横屏工具栏。工具栏能放下一行时也可能只显示两行网速。点网速仍可查看帧率。短横窗的空间更小时，快捷键和实体键移到第二行。要操作被挡住的区域，可点右上角箭头收起，再点「工具」恢复。

构建 49 在 iPhone 和 iPad 的桌面工具栏点柱状图查看统计。常规竖屏可以直接看两行上下行速度。横屏或较宽的 iPad 窗口会在空间足够时增加「界面接收」帧率。窗口很窄、浮板占用空间或字号较大时，点柱状图打开同一份统计。收起工具栏后先点「工具」。

Mac 请点目标地址旁的连接状态。显示桌面时宽窗可见分辨率、编码和界面接收帧率。缩窄后先保留接收帧率。断线恢复期间先核对画面和目标，恢复完成后再读摘要。统计按钮不触发键盘发送或切换远端分辨率。

构建 34 使用系统已有的 [TCP 往返时间估计](https://developer.apple.com/documentation/network/nwconnection/datatransferreport/pathreport/transportsmoothedrtt)。分路会话分别显示画面与输入连接。尚无有效样本或系统返回零时显示「—」。不额外发送探测包。

「本机操作至界面收到新画面」从本机提交操作计时，截止到界面接收随后开始到达、包含像素更新的画面。分别记录左键松开、右键松开、键盘与滚动。排除纯光标更新。动画、静止修复等无关的画面变化也可能计入。这个估算无法证明远端应用已经响应，物理屏幕显示时间需要另测。编码耗时只取自对端报告。

构建 19 起，Mac、iPhone 和 iPad 的「统计」约每秒更新一次。最初显示「速率采样中…」，静止一个完整采样周期后归零，重连后重新采样。

- 「下行」「上行」和累计收发量只计算当前桌面或控制连接的应用层字节，包含消息头、输入、确认和心跳，排除文件连接及网络和 TLS 开销。1 KB 为 1,000 字节，1 MB 为 1,000,000 字节。画面上限使用每秒千比特，比较时应先换算单位。
- 构建 49 的「上次传输层采样」使用 [Network.framework 的传输字节报告](https://developer.apple.com/documentation/network/nwconnection/datatransferreport/pathreport)。在同一次采样中按各通道报告的实际秒数计算速率，合计主连接与独立输入连接。两条连接的时段长度相差超过 50 ms 时舍弃，等待下一次完整报告。异步结果可能比应用层数字晚一轮。没有可用报告时不显示。文件连接、IP/TCP 包头和无线链路重传不纳入这一项。
- 「其中画面」是下行中属于画面的部分。大包尚未收完时也能看到进度。桌面静止时，心跳和状态消息仍可能带来少量流量。
- 「解码」按成功解码的完整帧计数。构建 49 的「界面接收」只统计界面收到含新像素的更新，含无损修复。若新光标与还没交给界面的画面合并，只计一次画面。「仅光标」另列。物理屏幕刷新率需要另外测量。仅控制和纯文字模式不显示画面指标。
- 在 Mac 的「本次画面发送统计」中，「桌面更新」排除仅光标包与单独的静态补清包。「媒体发送」包含两者，KB/s 按十进制显示，不含控制、文件和网络开销。请在控制端另测总下行。

构建 17 起，Mac、iPhone 和 iPad 在主线程忙碌时仍按顺序解码图块，主线程恢复后直接取最新完整画面。主线程完成回调后确认对应序号。「解码后等待」是最近一帧从解码完成到回调结束的时间，不含屏幕刷新。「待确认」和「峰值」只统计尚待回调的序号。一次确认覆盖的较早帧计入「合并」，画布失效时撤销的未确认帧计入「切换丢弃」。这些数值在重新连接后重新累计。

对方更改桌面尺寸或视频解码失败时，应用松开按住的键和鼠标按钮，清除旧画面并显示「正在等待新画面…」。这时触控板、快捷键和文字输入暂停，仍可断开或使用已获授权的文件通道。收到完整新画面后再操作。仅显示和临时测试图确认的限制保持不变。

当接收端在 ready 中声明能力时，客户端按声明收起不可用的键鼠或文件按钮。用户选择「仅显示」时始终不发输入。快捷键菜单根据对端平台选择 Windows 的 Ctrl 或 Mac 的 Command。菜单中的「远端复制」与「远端粘贴」操作对端剪贴板。两台电脑不会自动同步剪贴板。

### Mac 在画面上直接打字

构建 44 把「画面」「键盘」「剪贴板」放到工具栏前排。接着是「组合与语音」「文件传输」和「电脑」。查连接状态或开关本机触控板时，请看目标地址旁。宽度不足 800 点时，点键盘图标打开映射与快捷键，波形旁的「操作」打开组合与语音。全屏只影响当前本机窗口。

对方支持在线调整时，也可直接点「画面」选择流量上限。仅显示时仍可查看统计和调节流量，键盘、剪贴板和组合会隐藏。收到首帧且有输入权限后，控制按钮才可用。

构建 57 在正式「显示与控制」中收到画面和输入授权后，当前窗口可直接打字。按 ⌘. 退出画面输入。切换窗口会结束输入并释放按键。重连后核对新画面，点画面或「启用键盘」可重新聚焦。

| 操作 | 默认行为 |
| --- | --- |
| Ctrl+C 和 Ctrl+V | 使用默认键位在 Windows 上复制和粘贴。也可直接选择快捷键菜单中的对应操作。 |
| ⌘V | 本地输入模式下，主动读取一次 Mac 剪贴板的纯文字，向当前远程焦点发送，最多 64 KiB。请先核对输入位置。传输中断后先检查已输入的部分。 |
| ⌘⌥K | 在本机输入法模式下，下一键按实体键发送，再按一次取消。需要全程使用远端输入法时，在「键盘」里选「按键直通」。 |
| 右键 | 默认支持按住和拖动。在「键盘」打开「快速右键」后，按下即发出完整点击，此时不能右拖。本地输入模式也可用 Control 单击触发快速右键。 |

「统计」中的右键数据反映 Mac 分发事件和本地按住的时间。远端应用何时显示菜单，还需要在实际会话中确认。

「仅控制」进入当前空闲窗口时自动聚焦。也可点「转发键盘」，按 Esc 退出。该模式和「纯文字输入」仍可用文字框发送已确认的文字，每次最多 16 KiB。「仅显示」、等待新画面和无输入权限时不接管键盘。临时测试图只提供固定测试内容。

### 鼠标与双指滚动

| 操作区域 | 控制方法 |
| --- | --- |
| iPhone 或 iPad 的桌面画面 | 轻点单击，单指拖动。双指上下或左右滑动，内容跟随手指方向滚动。滚动位置锁定在两指开始时的中点。 |
| iPhone 或 iPad 的半透明触控板 | 单指移动光标，双指在当前光标位置滚动。点击「左键」「右键」触发按钮。可用工具栏收起触控板。「仅控制」模式不需要传输桌面。 |
| iPhone 或 iPad 的全屏触控板 | 在整个窗口滑动，光标从当前位置移动。轻点、双指轻点、长按后拖动和双指滚动均作用于当前光标。显示桌面时，外接鼠标仍以实际画面位置为准。 |
| Mac 桌面画面 | 支持鼠标悬停、左中右键、拖拽、滚轮与触控板滚动。Mac 需要是当前活动窗口。 |

移动端把系统发来的鼠标事件与直接触摸分开处理。参见 [Apple 间接输入开关](https://developer.apple.com/documentation/bundleresources/information-property-list/uiapplicationsupportsindirectinputevents) 和 [滚轮与连续滚动](https://developer.apple.com/documentation/uikit/uipangesturerecognizer/allowedscrolltypesmask)。系统保留或转成触控的鼠标操作可能无法逐键转发。

手指轻点在抬手时才发送。单指已开始拖动时，再放下第二指会先松开鼠标。任意一指抬起后，先让所有手指离开再开始下一次操作。黑边不接受点击。只查看、未确认的测试图和等待恢复控制时均不发送手势。

### Apple 临时连接 Windows 测试图

1. 先由 Windows 本机用户在 HandyCheck 开启专用短时测试图接收端，确认地址和允许的对端。Mac 在首页选「我的电脑」。侧栏或窄窗顶部的「合成联调」用于相反方向。iPhone 和 iPad 直接使用连接页。
2. 输入 Windows 地址，选择「显示与控制」或「仅显示」。点「临时测试 Windows…」，在确认页核对本机构建和目标地址、端口，确认 Windows 正在显示测试窗口后再发起临时配对。正式接收端使用普通「连接」。
3. 双方核对安全码，Windows 用户批准后 Apple 自动进入本次测试。等待完整首帧。若画面或身份不符合预期，直接断开。需要控制时点击「确认是测试图，启用操作」，再试移动、点击、测试按键或测试文字。
4. 临时模式每次生成独立的 Ed25519 密钥。配对和同一次桌面连接使用同一把密钥，桌面通道必须匹配本次证书。即使地址已经配对，临时模式也不会读取或写入正式密钥与指纹。断开后丢弃本次身份和绑定。文件、剪贴板和自动重连均不启用。

要同时检查视频切换，连接前选「自动」。顺利时 HandyCheck 可见两次 TCP 连接、两次 TLS 握手、一次批准和持续增加的画面确认。观察色块上的 Wheel 计数即可确认滚动送达。仅本机用户明确开启并核对临时窗口后再连接。

在连接页展开「本次连接诊断」可看阶段和相对耗时。记录只存在内存，至多保留 32 条。时间从点击连接起算，包含人工核对，不等同于网络延迟。诊断不含地址、证书、核对码或系统原始错误。收到 ready 后最多等待 35 秒获得完整首帧或可用的控制状态。连续收到保活包也不会延长这个期限。

### 仅诊断连接

构建 9 起，可在配对前做一次独立检查。Windows 用户手动启动 HandyCheck，查看当前计数。Mac 选「连接电脑」，输入 Windows 测试窗口显示的地址，点「仅诊断连接…」。先核对本机构建、目标和 TCP 47993，再点「开始单次诊断」。打开确认页不会连接，取消不发请求。

正常时 Windows 新增 1 次 TCP、1 次 TLS、0 次配对和 0 次画面确认。Mac 核对首个 hello 与本次 TLS 证书一致即断开。Windows 可能显示在等待认证时断开，这是预期结果。检查不验证设备归属，不保存指纹，不请求授权或桌面。要看测试图，另行发起临时配对并人工核对安全码。

TCP 和 TLS 合计等待最多 10 秒，TLS 建立后再等最多 10 秒接收完整 hello。若超时，请对照 Mac 最后阶段和 Windows 计数增量。未确认 TCP 建立、TCP 已建立但未收到证书、TLS 已建立但缺少 hello 含义不同。仅反馈阶段和计数，请勿公开地址、核对码、截图或原始日志。

### 在同一个 Mac 应用里对照 TCP 和 TLS

当终端能连接、HandyMac 仍超时时，使用构建 10 或更高版本的「对照 TCP 和 TLS…」。无需另外从终端连接。

1. 在 Windows 手动开启 HandyCheck r3，保持这一个测试窗口。Mac 选择「连接电脑」，输入该窗口显示的 Windows 地址。r2 也支持基本对照，缺少接收异常与来源不符的分项。
2. 点「对照 TCP 和 TLS…」，核对本机构建、目标和端口。需要本机协作者读取结果时，可勾选「允许本机协作者读取匿名阶段摘要」。默认关闭。
3. 点「开始两次对照」。第一次只建立普通 TCP，第二次使用临时配对的 TLS 配置，核对 hello 后立即断开。两次均不发送应用数据、不请求配对。手动取消会中止剩余步骤。
4. 对照窗口标题的**新增**计数，避免把上一次连接混入结果。诊断期间不应出现授权请求。若要继续验证画面，另行发起「临时测试 Windows…」。

| 操作 | TCP | TLS | 身份请求 | 配对批准 | 画面确认 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 仅诊断连接，成功 | 1 | 1 | 0 | 0 | 0 |
| 对照 TCP 和 TLS，均成功 | 2 | 1 | 0 | 0 | 0 |
| 临时配对后看到测试图 | 2 | 2 | 2 | 1 | 持续增加 |

Mac 分两行显示阶段、耗时、路径目标、接口类型、等待原因和系统报告的代理使用情况。构建 12 会在两行下方解释失败阶段或已知的路径差异。系统没有给出报告时保留「未知」。第一次的代理使用情况不能代替第二次的报告。

「本机普通 TCP 已建立」只表示 Mac 收到了就绪通知。HandyCheck 在来源检查通过后才增加 TCP 计数。r3 新增「接收异常」和「来源不符」两项，前者记录接收期间的异常，后者记录因来源不匹配而关闭的连接。请分开看这两项与正常 TCP 次数。r2 未提供的读数保留为未知。单凭普通 TCP 就绪和接收计数无法判断主机证书是否有问题。

如已勾选摘要，请在读取前保持 HandyMac 打开。本机协作者可在仓库根目录运行 `bash scripts/read-mac-comparison.sh`，只读取两个阶段标签。摘要有效期最长 30 分钟，点「清除摘要」、开始下一次连接、切换用户、电脑睡眠或正常退出时会清除。详细结果仍只在界面中显示。应用不会自行上传。

### 地址与连接排查

主机名和 IPv4 可直接填写，也可以加 `:47993`。IPv6 可直接填写完整地址，附带端口时要写成 `[IPv6]:47993`。同一主机省略或附带默认端口会查找同一条配对记录。其他端口会在连接前提示修改。

Mac 构建 12 默认沿用系统路径。填入局域网或虚拟局域网的内网数字地址后，可手动勾选「为此地址优先直连」。仅在网络规则允许直连时使用。选择对该地址的诊断、配对、桌面、重连和文件传输生效。更换目标或退出应用后清除。直连失败时系统仍可能使用代理。此选项不更改系统配置、设备绑定和证书验证要求。

从构建 30 起，如果第一次普通 TCP 已建立，第二次 TLS 明确报告经过代理且未取得证书，内网数字地址的对照结果会提供「优先直连并重新对照…」。确认后仅对当前目标启用。不自动重试。系统没有提供本次 TLS 路径报告时保留未知，也不根据第一次路径推断。已选择直连、拒绝连接、证书错误或取消对照时没有此入口。

| 本次停留阶段或提示 | 本机可检查的内容 |
| --- | --- |
| 本地网络、Wi-Fi、蜂窝数据或 VPN | 检查系统指出的网络设置。仅当系统明确指出本地网络受限时，才提示到「隐私与安全性」检查本地网络权限。 |
| 等待 TCP 连接和主机证书 | 核对地址和 Windows 接收窗口是否仍有效。此时可能尚未连通，也可能对端已接入但未返回证书。 |
| TCP 被拒绝 | 检查接收端是否正在监听。 |
| TLS 握手失败，尚未收到可核验的主机证书 | 应用没有拿到可供核验的证书。先核对接收端状态和路径，无法据此判断证书有误。 |
| 主机证书核验未通过 | 连接已停止。若显示指纹变更，先从对端核实设备身份，勿删除已有配对来绕过检查。 |
| 已收到主机证书，等待 TLS 握手完成 | 应用已取得本次证书，尚未收到 TLS 就绪通知。 |
| TLS 已建立，等待主机 hello | 等待 Handy 的首条消息。连接提前结束、首包不全或主机身份不符时均停止，未进入配对。 |
| 等待对方批准配对 | 在 Windows 核对本次请求和安全码。已过期时重新开启测试窗口再试。 |
| 等待完整首帧 | 主机已确认桌面通道。检查测试图是否仍在发送，记录是否出现首帧超时。 |

联调反馈只需说明方向、构建号、最后阶段和相对耗时。不要发送地址、安全码、日志或截图。

### 短暂断线后恢复

- 「短暂断线后自动重连」默认开启，可在连接前关闭。只有已配对、已经收到完整桌面或控制就绪状态的会话才会重试。首次连接失败、配对和文件操作都需要手动处理。
- 检测到网络中断后，旧画面和输入立即停用。重试前分别等待 1、2、4 秒。每次中断从检测起最多尝试恢复 20 秒，未包含发现断网所需时间。连续短暂掉线共用 3 次机会，连接稳定 30 秒后重置。可随时点击「取消」。
- 每次使用原地址，重新核对钥匙串中的绑定、设备身份、主机证书并签名。证书变化、撤销授权、拒绝、协议错误或对方主动结束都会停止恢复。Mac 睡眠或切换用户会结束当前共享。iOS 和 iPadOS 切后台只暂停桌面与输入。回到前台先尝试继续原连接，断线后按此处的恢复条件处理。同一桌面尺寸下恢复已完成的缩放和位置。
- 恢复后先检查新画面。常用设备核对成功后可直接操作。恢复前的按键、拖动和文字不会重发。失去焦点时会尝试松开按键和鼠标按钮，正常断开时先发送松开事件，再发送 stop。连接骤断时由接收端清理该连接的输入。
- 「统计」显示中断次数、上次尝试次数与恢复耗时。耗时截止到主线程接收新连接首幅完整画面或控制就绪状态，包含退避和重新认证。实际屏幕呈现及用户点击继续控制的时间另计。

## Mac、iPhone 和 iPad 只控制 Mac，不传画面

从构建 20 起，Mac 可以独立接收键鼠和文字，无需开启屏幕录制。首次试用可先在被控 Mac 选「合成联调」，手动开始接收。此模式只更新模拟标记，不会在真实应用中打字。

1. 需要真实操作时，在被控 Mac 上打开「共享此 Mac」，关闭「共享主屏幕」。切换屏幕选项会清除键鼠勾选。请由本机用户在「系统设置 / 隐私与安全性 / 辅助功能」中允许当前版本。
2. 返回 Handy，勾选「允许已批准的设备使用键鼠和文字输入」。如不需要传文件，关闭本地卷共享且不选择文件夹。点击「开始接收」。
3. 在控制设备选择「仅控制」或「纯文字输入」，填入被控 Mac 地址并点击「连接」。两端配对仍有效且已允许输入时可直接连接。若只有控制端保留这台 Mac 的记录，选择「重新请求授权」。核对两端安全码、设备名称及共享范围，由被控 Mac 用户点「安全码一致，允许并记住」。Apple 57 控制端不再二次确认。等待就绪后再操作。
4. 「仅控制」支持相对移动、滚动、鼠标按钮、快捷键和文字。Mac 控制端也可单独开启实体键盘转发。「纯文字输入」只提供文字发送入口，文字会进入被控 Mac 当前聚焦的输入框。可先用一个空白文档验证。
5. 在被控 Mac 点「停止接收，保留配对」停止服务。单独断开控制设备只结束连接。停用指定设备时在 Mac 的「自动接收与配对」中取消配对。

**权限范围**　两种模式都申请同一项键鼠和文字权限。「纯文字输入」仅限制控制端的界面和发送行为。获准的设备仍可改用「仅控制」重新连接。只批准可信设备。若只需传文件，请同时关闭主屏幕和键鼠。

单独接收输入时只允许一台控制设备。已授权的文件操作可并行。没有画面时不会产生预览、图块和画面 ACK。切换主显示器、输入坐标范围改变或失去辅助功能权限时，当前控制连接会结束。检查本机权限和显示设置后再连接。

## iPad 显示 Mac，iPhone 控制

从构建 21 起，支持一台主设备接收画面，另一台设备发送键鼠和文字。先用「合成联调」验证。该模式只显示色块和模拟光标，不会操作 Mac 上的真实应用。

1. 在 Mac 手动开始接收。iPad 选择「仅显示」并连接。两端核对安全码后，等待 iPad 出现画面。
2. 在 Mac 当前接收页点「邀请一台控制设备」。iPhone 选择「仅控制」，填入同一台 Mac 的地址。初次配对点「连接」，此前配对过则点「重新请求授权」。
3. 在邀请发出后的 90 秒内，单独核对 iPhone 和 Mac 的安全码、设备名称和权限。在 Mac 点「安全码一致，允许第二台设备输入」，iPhone 上等待就绪。超时后在 Mac 重新邀请。
4. 在 iPhone 触控板上移动手指，检查 iPad 上的模拟光标是否跟随。可断开 iPhone，改用「纯文字输入」重连，发送一段测试文字。色块活动条会变化，测试图不显示文字内容。
5. 点击 Mac 上的「撤销第二台设备」可保留 iPad 的画面。关闭 iPad 桌面会话会自动撤销第二台设备的授权。主设备的临时权限随停止接收而结束，已记住的权限请在 Mac 上另行取消配对。

需要操作真实应用时，请在 Mac 的「共享此 Mac」同时开启主屏幕和键鼠权限，按系统提示手动授权。只共享画面时没有邀请入口。iPad 的「仅显示」限制本机输入，主设备在 Mac 上仍有本次勾选的权限。请只批准可信设备。第二台设备不能获取画面、文件或剪贴板，但即使选择「纯文字输入」，也拥有键鼠权限。

两台设备共用一个键盘和指针。任一设备按住修饰键都会影响另一台的操作。两台都按住同一个键时，最后一方松开才会生效。拖拽期间，另一台设备的移动、点击和滚动会被忽略，直到拖拽方松开全部按钮或断开。

### 在 Mac 上测试动态画面

构建 23 可在不采集屏幕的情况下验证 H.264 发送。用「合成联调」开始接收，按前文步骤核对两端安全码。首帧确认后，Mac 上会出现「播放动态测试图」。

1. 连接前，Apple 查看端选择「自动平衡」或「视频优先」，Windows 查看端可使用默认自动策略。画面上限建议先选 4096 kbps。构建 34 可在线改上限。首次选择办公策略或低于 1024 kbps 时，Mac 不为本次会话启用视频。
2. 点击「播放动态测试图」。色带按采样进度横移一圈，共 64 步，随后停住。此时停止操作，观察色带边缘恢复清晰。播放期间不会积压待播放的图片，慢速连接用时更长。
3. 展开 Mac 的「本次画面发送统计」查看「其中 H.264」。它显示已计入整帧的帧数、流量和最近一次编码的加速状态。只有实际发过视频包才有这一行。若显示本次连接已停用视频，仍可继续使用桌面。

| 连接时的选择 | Mac 发送方式 |
| --- | --- |
| 办公、关闭视频，或 256 / 512 kbps | JPEG 首屏和大幅变化，无损图块补充局部变化 |
| 自动，至少 1024 kbps | 扣除上一帧的发送预算后，半秒内连续大幅刷新可转入 H.264。构建 49 的 60 帧字典会话在 4096 kbps 及以上时，若首屏已占至少 200 毫秒预算，紧接着的大幅刷新就可以转入视频 |
| 视频优先，至少 1024 kbps | 首屏之后首次大幅刷新就尝试 H.264 |

三种策略都支持复用滚动区域、图块和光标。在 60 帧的高速字典会话中，拖窗时短暂出现的滚动或多图块变化会暂留视频路径。持续滚动且能以每帧预算发送的变化恢复无损复用。尺寸变化后先发 JPEG。编码器不可用、单帧超预算或查看端报告解码失败时，本次连接回到 JPEG 和无损图块。测试图只能验证这条传输路径，真实共享的清晰度和反馈延迟仍需单独验收。

### 构建 40 的跨端画面兼容

- 已经核对过指纹的分路画面连接优先协商 Windows 已发布的 `handy-pc-tiles-v1`。仅在成功协商的首次画面配置中发送 `tile_codec=dict-v1`。输入连接仍是 `handy-pc-v4`。只支持普通分路或 v3 的设备保留 PNG 和缓存引用。配对、文件和剪贴板连接不使用该扩展。
- 只有同一连接此前收到的压缩 RGB 图块能当字典。单块至多 64 × 64，最多 256 个槽位。JPEG、视频和重置会清空图块缓存。压缩只影响传输大小。差分、缓存命中和最终显示仍需使用实际像素。画面统计中的「已协商」说明可以使用该方式，具体画面可能是 JPEG、视频、PNG 或缓存引用。
- 选择「自动」或「视频优先」时，分路会话可在等回执时继续发送 H.264。只保留待确认的编号、包大小与时间，最多 8 张，合计不超过半秒媒体额度或 64 KiB 中的较小值。较大的整帧仍可单独发出。视频组与图块不混发，调整码率、改变桌面尺寸或返回图块前会等待旧组确认。解码失败时放弃待确认的视频组，用新 JPEG 恢复。
- 字典图块模式下，速率至少 1024 kbps 且指针不动时，少量局部动效不再一直推迟静态文字补清。按键和指针活动优先。补清与当前变化共用一个包，受首帧的总修复预算、单包上限和剩余空间约束。整张画面正在播放 H.264 时仍有压缩痕迹。
- [模拟器对照](apple-mobile-acceptance.md) 使用「自动」，实际效果也与主机、可用带宽和系统捕获延迟有关。该测试不涉及真实设备权限或真实键鼠输入。

### 在慢速连接上看预览统计

构建 49 在 60 帧、字典模式、4096 kbps 及以上的自动或视频策略中，会为超过半秒预算的大幅照片尝试更小的原尺寸 JPEG。检测到密集细笔画时保留原有策略。画面复杂、包过大时会先尝试减少传输量，必要时只降低预览细节。远端仍按原尺寸显示，光标坐标与后续无损图块继续使用原始像素。

在 Mac 接收页展开「本次画面发送统计」。

- 「最近 JPEG 发送预算」显示最近整张 JPEG 连同包头的大小，以及按本次画面码率换算的时长。例如 1024 kbps 下，64,000 字节约占 500 毫秒预算。对端解码和确认可能与这段等待重叠。
- 「已降低预览细节」累计本次会话中经过缩小再放大的 JPEG 数量，只在发生过这种处理时出现。改变编码质量但保持原图像素采样的预览不计入这里。
- 在 256、512 或 1024 kbps 下，遇到浅底深字或深底浅字等带有大量细笔画的画面，Mac 会给首张预览留出更多字节，尽量保留文字对比度。256 kbps 下，密集文字页面可能占用约 4 秒预算。这个判断只比较局部亮度，不识别文字。
- 如果首屏较模糊，请先停止操作片刻，观察「其中静止修复」是否增加。低码率下的 4K 预览仍可能占用数秒预算。复杂照片和密集文字页面可能只修复部分区域。若希望后续画面更清晰，可在网络条件允许时提高画面上限。调整上限不会重发当前静止画面。

### 慢速连接上的光标反馈

构建 25 起，Mac 可以在对端确认大图后、下次采集桌面前，提前发送变化后的光标位置。每次只取主屏幕上的最新位置，不重复采集桌面。Mac 的「本次画面发送统计」会在首次提前发送后显示「其中提前更新光标」。这部分已经计入光标帧和画面流量。

用「合成联调」验证时，可选择 256 kbps，等首帧出现后移动指针。远端光标可能先移动，图中圆圈、按钮状态或文档编辑要等下一次画面更新。光标位置本身无法证明点击或按键已生效。画面刷新足够快、上一帧尚未确认、尺寸正在变化或视频需要恢复时，可能看不到提前更新计数。

### 慢速连接上的点击与文字反馈

构建 26 起，Mac 收到已获准的点击、按键或文字输入后，可以在等待下一张大图的间隙再采集一次画面。若只有少数图块改变，Mac 会提前发出这些图块。主设备和已批准的第二台控制设备都可以触发更新。只有显示画面的设备会收到图块。

在「本次画面发送统计」中查看「其中提前更新局部画面」。它显示提前发出的帧数和传输量，已经计入图块帧和画面总流量。光标可能先移动，按钮或文字要等对应的像素变化后才会更新。计数增加只表示发出了局部变化，无法证明某个应用已执行指定操作。

每张大图最多额外采集三次。滚动、大范围变化、视频播放、画面尚未确认或所剩等待时间不足时，局部变化通常随常规画面发送。若中途切换分辨率，等新画面显示后再继续输入。

构建 33 起，画面静止时收到键鼠点击或文字输入，Mac 会适当缩短本次静止等待，保留带宽和帧率限制。大图后仍优先更新光标。连续两个光标包之后，符合条件的局部编辑可以优先更新。

「本次画面发送统计」还会分别显示左键松开、右键松开、键盘输入和滚动到画面确认的时间。从 Mac 收到操作算起，取操作之后开始采集的下一张有新像素的画面，直到控制端确认。跳过纯光标、静止修复和 5 秒内没有采到变化的操作。同类输入合并，保留采集前最后一次。其他应用的变化也可能触发统计，结果不含控制端发出操作到 Mac 收到它的时间，也无法代表屏幕实际亮起时间。

### 切换画面方向与恢复控制

构建 22 的「合成联调」在首帧确认后提供「切换测试图横竖方向」。它只切换测试图的宽高，不改 Mac 的分辨率。可在 iPad 上显示测试图，用 iPhone 操作，再在 Mac 上点击这个按钮。

- 主设备继续显示同一会话。画面尺寸变化时，Mac 会松开已按下的键和鼠标按钮，丢弃过渡期间的输入。在主设备确认新画面后，请用新的触控或按键继续。
- 已批准的第二台设备会断开，可能显示「对方输入不可用」。主设备显示新画面后，在第二台设备点「连接」即可，无需重复配对。尚未批准的邀请会取消。若主桌面本身断开，仍须重新邀请。
- 只旋转手中的 iPhone、iPad 或改变查看窗口大小时，远端桌面尺寸通常不变。触控区域按可见画面重新计算，黑边的点击无效。窗口模式下，iPad 界面可能保持原方向。

## Windows 控制 Mac

需要 macOS 14 或更高版本。Mac 控制端和合成预览支持 macOS 13 起。

1. 如需共享真实桌面，点击 HandyMac 顶部「共享此 Mac」并授权「屏幕录制」。如需远端键鼠控制，在「系统设置 / 隐私与安全性 / 辅助功能」允许本开发版，按系统提示重新打开应用，再勾选键鼠选项。
2. 在可信网络点击「开始接收」。服务在 TCP 47993 等待连接，按接收页的选项限定权限。若已自动接收，直接从控制端连接。Windows 端输入 Mac 地址并请求配对。核对安全码后由 Mac 本机用户批准。反向授权独立于正向配对。
3. 常用主设备的配对在重启接收服务后仍有效。若设备绑定已被移除，请由机主重新核对。只有 Mac 用户另行邀请并批准，第二台设备才能加入控制。停止接收会断开所有会话，并清除临时权限。不要将端口映射到公网。
4. 开始接收前，在「共享主屏幕」下选择「发送画面」。构建 49 默认「最高 1080p」和 60 帧/秒上限，可改为 30 帧/秒。「原始像素优先」保留单边不超过 4096 且总像素不超过 8,847,360 的画面。超出时等比缩进 4096 × 2160 范围。弱网可选「最高 720p」，竖屏对应旋转，较小的画面不放大。只调整[采集输出尺寸](https://developer.apple.com/documentation/screencapturekit/scstreamconfiguration/width)，不改 Mac 显示器设置。接收页显示实际发送尺寸。Windows 查看器的 Mac 模式可将左 Ctrl 作为 Command，右 Ctrl 仍为物理 Control。
   - 主屏幕分辨率或逻辑坐标改变后，先松开按键，等待完整新画面确认。即使发送尺寸未变，也要重新确认。第二台控制设备可能需要重连。换主显示器或撤销录屏权限会中止本次画面传输。
   - 79 起，已配对并获完整控制的主设备可操作 Handy 的普通窗口。核对安全码等敏感阶段会[排除 Handy 自身的窗口](https://developer.apple.com/documentation/screencapturekit/sccontentfilter/init%28display%3Aexcludingapplications%3Aexceptingwindows%3A%29)。其他应用和系统通知可能出现在画面中。请先移走私密内容。
5. Mac 按本次授权报告键鼠与文件能力。旧查看器在连接中切换画质或请求改变分辨率时，Mac 会继续使用初始配置。键鼠未开启时，来自旧客户端的输入会被忽略。
6. 从构建 16 起，首屏确认后可连续发送小图块和光标，最多 8 帧待确认，总量按所选码率限制在半秒流量内，最高 64 KiB。达到任一上限就暂停采集，有空位再采最新画面。首屏、尺寸变化、整幅 JPEG、旧单路视频和较大的更新仍单独等待确认。构建 40 起，分路传输允许多张 H.264 画面等待确认，期间不混入其他媒体。构建 49 的真实主屏共享用持续采集，保留最新一张待处理画面。多实例时逐次核对排除的应用。实际发送帧率还受刷新率、码率、包长和确认速度限制。合成联调入口保留每秒 30 帧上限。只有光标移动时发送 24 字节的增量包。纵向滚动能复用时，只补发新露出和同时修改的区域。超大预览会降低细节，桌面尺寸和输入坐标不变。真实桌面帧率待测。
7. 从构建 13 起，发送端会在滚动停止、画面稳定后分批用无损图块恢复文字边缘。新画面和光标优先，键鼠输入会推迟修复。为限制流量，压缩后过大的图块或超出本次预算的区域可能保留 JPEG 或 H.264 的压缩痕迹。修复结束后，画面和光标持续不变时仅保活，采集上限为每秒 8 次。
8. 发出首帧后，在当前接收页展开「本次画面发送统计」。「待确认 / 峰值」显示采样时待确认的帧数、本次曾同时等待确认的最大帧数和当前待确认的媒体字节。首屏等单独发送的大包可以超过 64 KiB。「最近确认」按对方报告的那一帧计时，包含对端处理。首帧从收到配置起算。两者均无法单独反映网络往返或屏幕实际刷新。「其中滚动复用」和「其中静止修复」均已计入增量和累计媒体。统计只保留在本次会话内存中。测静止时请将统计面板移出采集区域或收起，避免数字变化触发新图块。

## 合成联调与文件传输

不希望共享真实主屏幕时，Mac 用户可先打开「合成联调」，然后手动开始接收。合成模式只显示测试图，键鼠事件只更新测试图，文件共享关闭。[Windows 回放样例、字段和两端操作步骤](protocol/apple-pc-v3-interop.md)列出了具体限制。

- Apple 控制端可在首页直接选择「文件传输」，或从已连接的工具栏进入。未配对的设备先核对安全码。已配对但对方要求重新批准时，选择「重新授权文件传输」。文件入口不会为此启动桌面或申请剪贴板权限。首次从这里完成配对时，文件页直接使用刚核对过的身份和指纹。再次进入仍会读取已保存的两项信息。
- 单个文件可直接点名称下载，或点「上传文件」从系统选择器选择。桌面重连不会自动重传。需要同时选多个文件时，按下方步骤操作。
- 构建 57 新安装默认允许常用主设备浏览、下载和新增本机可访问的本地卷文件。范围较大，请先核对申请者和授权范围。可在开始接收前关闭上传或本地卷访问。也可仅选择传输文件夹，建议新建空目录。手选目录只在本次接收中生效。新版本可浏览所选目录及子目录并下载普通文件，旧版只支持顶层。隐藏项、软链接、多硬链接文件和网络卷受限。第二台控制设备没有文件权限。关闭「共享主屏幕」可只接收文件，不需要屏幕录制和辅助功能权限。
- 单次传输一个文件，使用独立 TLS 连接。接收时先写临时文件，核对 SHA-256 和长度，再按原名或带编号的新名称发布。不会覆盖同名文件。只选择可信文件，收到的文件不会自动打开。存储提供方如不支持目录访问和独占重命名，请改选本机目录。

### 查看被控电脑已开放的位置

1. Windows 0.14 RC 1 以及 0.13 RC 3、RC 4 完整版在「文件访问」中选择已配对设备，核对名称和身份摘要。文件通道关闭时，先点「开启文件传输」。开启会断开该设备现有连接。只用传输目录无需开放其他磁盘。
2. 需要其他位置时，由 Windows 用户选「只读」或「读写」，选择 15、30、60 分钟或「长期记住」，点「保存授权」。可在同一页「收回所选」。独立 Handy PC 在「本次权限」中设置。Mac、iPhone 和 iPad 进入「文件传输」即读取被控端已开放的位置，控制端不再发出磁盘申请。
3. 被控电脑更改权限后，点「刷新位置」。要保留当前目录并重新列出文件，点「刷新目录」。有未确认的上传时，点「刷新核对」，按原目录和文件名核实结果。已选择的磁盘权限失效时，旧位置和多选会清空，传输停止。需要时再刷新位置，明确选择新目录。收回磁盘权限后仍可能有传输目录的权限。
4. 被控 Mac 的权限只限本次「共享此 Mac」。同一主设备在本次共享中可重连。需要撤销请在 Mac 点「停止共享」。再次启动时重新选择目录、可访问的卷和写入权限，核对连接设备。保存在控制端的设备身份与证书指纹不会恢复上次的文件权限。

### 多文件传输

- **上传**　先进入要保存的目录，再点「上传文件」多选本机普通文件。核对清单和对方目录，点「上传到这里」。同名文件自动加编号，无需先重命名。
- **下载**　点「多选」后逐个勾选，也可「本页全选」。可翻页或进入其他文件夹继续选择。点「下载」核对文件名、原位置和大小，再点「选保存位置」。文件统一保存到所选目录，不会递归下载文件夹。下载开始时若文件长度与列表不符，将停止本次传输。
- **查看结果**　一次传一个。出错、取消或缺少保存回执时，剩下的文件不会自动开始。点文件页上方的清单图标查看每项结果及实际保存名称。开始下一次传输或关闭文件页前，请核对未完成的项目。

### 文件传输中断后怎么处理

构建 18 起，Mac、iPhone 和 iPad 分别显示传输、等待保存回执和刷新列表的状态。打开文件窗口时会松开已按住的键和鼠标按钮。关闭文件窗口会取消当前文件操作，桌面可以继续使用。

| 界面提示或按钮 | 含义与操作 |
| --- | --- |
| 取消 | 结束当前操作。取消下载会丢弃未完成的临时文件，已存在的同名文件保持原样。 |
| 停止等待 | 文件内容已发送，仍在等待对方确认。停止等待无法撤销对方已经完成的保存。 |
| 文件可能已保存 | 点「刷新核对」。检查原文件名、大小和带编号的副本。列表只提供名称和大小，不能凭此确认内容完全一致。需要时请在接收端核实，再决定是否重传。 |
| 停止刷新 | 已收到对方保存的实际文件名。即使列表刷新失败或中途停止，保存结果仍然有效。 |

「待核对」保留上传目标和文件名，刷新、翻页或换目录不会清除提示。核对后点「收起提示」再上传。若发出最后一块后直接关闭了窗口，也应先核对再上传。

## 验证和限制

在 Mac 的开发目录运行 `nice -n 19 python3 scripts/check-mobile-layout.py`。脚本使用 Mac Catalyst 隐藏窗口，分别执行常规布局和 iOS 15 回退路径，覆盖首页 18 种尺寸、文件和组合面板、桌面画面与输入区域。检查授权撤回、失焦和无画面时的输入阻断。只使用合成数据，不启动模拟器。

构建 53 可用 `--home-only` 或 `--tablet-only` 定向核对首页或平板会话。需要图像时用 `--home-samples .tmp/tablet-samples`，目标必须是仓库 `.tmp` 下的新目录。另用 `--link` 独立验证批准、点击与文本传递。软键盘和旋转另在模拟器逐台测试。真机的触感、系统授权、分屏、物理回显和实显仍需现场验证。

已获取 Windows 提交 `7005afe` 后，在 Mac 上的 Python 3.12 测试环境运行 `python scripts/check-apple-windows.py`。脚本从本地 Git 对象提取该版本的 Python 代码，串行验证地址恢复、一次正式配对后两次登录、指纹不匹配、临时身份隔离和 HandyCheck 对照。使用临时身份、模拟钥匙串和本机回环。更新对端版本前需审阅差异。Git 仅交换代码、任务和脱敏结果。真实路由、系统钥匙串提示和实际桌面仍需独立验收。

首选 `nice -n 15 python3 scripts/check-apple-windows.py --rc14`，检查 Windows 0.14 RC 1 提交 `ef2c237` 与 Apple 控制端、接收端的互通。桌面和输入使用各自的 TLS 连接，测试分别切断其中一路，检查按键释放、恢复前的输入隔离、重新鉴权和新一轮流量限制。iPhone 和 iPad 另按[专用模拟器步骤](../scripts/mobile-lab/README.md#用同一台模拟器检查-windows-接收端)运行 `--rc14-mobile`。Windows 的接收逻辑在 Mac 本机执行。正式联网、真实电脑授权和 Windows 系统输入均需单列。

运行 `nice -n 15 python3 scripts/check-apple-windows.py --rc13-4`，核对 Windows 0.13 RC 4 提交 `0b9e163` 的桌面与文件流程。合成主机使用默认协商，检查两次桌面连接都选择 `handy-pc-tiles-v1`，输入仍用 `handy-pc-v4`。反向核对 Windows 查看端可选用字典图块，也能明确退回普通分路。另测推迟五张视频画面回执后报告解码失败，只有收到新的完整画面才恢复应用图块。旧版 v3 样本用独立的临时监听器回放，另外核对每次实际的签名通道。Apple 客户端没有启用 Android 的局部视频协议。

运行 `nice -n 15 python3 scripts/check-apple-windows.py --rc13-3`，核对 Windows 0.13 RC 3 提交 `2f49fcc`。使用本机独立测试身份和临时目录，检查首次自动读权限、刷新位置、只读卷、收回权限和保存回执。另以仅允许文件的身份核对首次配对、重新打开、跨目录重名下载、文件长度变化和同名上传。使用 `--rc13-2`、`--rc13` 和 `--rc` 可分别检查旧版的传输目录。每次只运行一组。

运行 `nice -n 15 python3 scripts/check-apple-windows.py --rc13`，核对 Windows 0.13 RC 1 提交 `caefa12` 的双向回环，包括授权、样式、拒绝写入、非法 UTF-16 边界，以及侧栏变化时 6 次滚动的逐像素回放。所有剪贴板替身仅存于内存，不需要真实配对。确认结束后再运行其他检查。

针对固定的 Windows 0.12 RC 1 提交 `952fc75`，用 `nice -n 15 python3 scripts/check-apple-windows.py --rc` 核对双向连接、独立输入通道、文件和内存剪贴板。完成后再运行 `nice -n 15 python3 scripts/check-apple-windows.py --rc-media`，用该版 Windows 解码器检查画面、光标、低带宽编辑和 H.264 回退。两个命令使用本机合成数据，不访问真实桌面。每项只启动一个 Swift 测试进程。

日常改动可先在装好依赖的 Python 环境中运行一小组回环。下例依次测试双向桌面、点击反馈、文件传输中断和桌面重连。使用本机合成数据，无需启动模拟器。

```bash
nice -n 15 python -m pytest -q \
  scripts/test_apple_loopback.py::test_swift_desktop \
  'scripts/test_apple_loopback.py::test_windows_mac_edit[256]' \
  scripts/test_apple_loopback.py::test_swift_mac_edit \
  scripts/test_apple_loopback.py::test_swift_file_recovery \
  'scripts/test_apple_loopback.py::test_swift_reconnect[desktop]'
```

同一次 pytest 运行中，Mac 回环只构建一次 XCTest 测试包。默认的 Swift 合成主机、显示端和控制端在一个 XCTest 进程内建立独立的 TLS 连接，分别使用临时身份。Python 仍可单独扮演 Windows。Swift 编译和模拟器构建均限制为一个作业。需要更多覆盖时，可从下面的命令中按需选择，逐条执行。涉及模拟器时一次指定一台。

```bash
nice -n 15 bash scripts/check-apple.sh
# 仅 macOS 14 或更高版本，用离屏窗口和模拟接收端检查入口
nice -n 15 bash scripts/check-mac-entry.sh
swift run -j 1 --package-path ipad HandyPreview
# 以下在仓库根目录的 Python 3.12 虚拟环境中执行
python -m pip install pytest cryptography Pillow av==17.0.1
python -m pytest -q scripts/test_apple_loopback.py tests/test_apple_interop_fixture.py
# 单独复测主线程繁忙、桌面改尺寸和视频回退
python -m pytest -q scripts/test_apple_loopback.py::test_swift_busy_display
# 复测速率、静止归零、媒体分段和独立文件通道
swift test -j 1 --package-path ipad --filter PCSessionRateTests
python -m pytest -q scripts/test_apple_loopback.py::test_swift_live_rates
# Mac 只接收输入。用合成事件验证权限、断线时释放、心跳以及跨进程连接
swift test -j 1 --package-path ipad --filter TransferPermissionTests.testController
nice -n 15 python -m pytest -q scripts/test_apple_loopback.py::test_swift_mac_controller scripts/test_apple_loopback.py::test_windows_mac_controller
HANDY_TEST_SIMULATOR='iPhone 17 Pro' python -m pytest -q scripts/test_apple_loopback.py::test_swift_mac_controller
# 单台 Mac 上验证双设备的输入归属和断线释放
swift test -j 1 --package-path ipad --filter 'MacInputOwnershipTests|TransferPermissionTests.testCompanion'
# 一台 Mac 验证显示端、第二台控制设备和旋转后重新连接，不启动模拟器
nice -n 15 python -m pytest -q 'scripts/test_apple_loopback.py::test_swift_mac_controller[companion]'
# 复测切换尺寸、旧输入、主桌面断线及合成测试图
swift test -j 1 --package-path ipad --filter 'TransferPermissionTests.testResize|TransferPermissionTests.testCompanionResize|MacFrameWindowTests.testSyntheticOrientation'
# 复测并行桌面、文件中断、重试与回执丢失
python -m pytest -q scripts/test_apple_loopback.py::test_swift_file_recovery
swift test -j 1 --package-path ipad --filter TransferPermissionTests.testInterruptedUpload
python -m pytest -q scripts/test_apple_diagnostics.py
# 模拟器空闲时只运行一台。每项结束后再选下一项。
nice -n 19 xcodegen generate --spec scripts/touch-ui/project.yml
# iPhone 定向回归。文件页用内存数据，另测旧菜单、旋转和触点。
nice -n 19 xcodebuild test -jobs 1 -parallel-testing-enabled NO -maximum-concurrent-test-simulator-destinations 1 \
  OTHER_SWIFT_FLAGS='$(inherited) -j1 -num-threads 1' COMPILER_INDEX_STORE_ENABLE=NO \
  -project scripts/touch-ui/TouchChecks.xcodeproj -scheme TouchChecks \
  -derivedDataPath .tmp/AppleTouchShared -collect-test-diagnostics never \
  -destination 'platform=iOS Simulator,name=iPhone 17 Pro' \
  -only-testing:TouchUITests/TouchUITests/testComputerHomeSelectsWithoutCallingAndCanEditOffline \
  -only-testing:TouchUITests/TouchUITests/testShortcutButtonsAreLocalAndEditable \
  -only-testing:TouchUITests/TouchUITests/testFileLocationsRefreshWithoutRequestsOrStaleUploads \
  -only-testing:TouchUITests/TouchUITests/testIOS15MenuKeepsOrderAndDraftDuringRotation \
  -only-testing:TouchUITests/TouchUITests/testPortraitKeysMapThePeerAndStayOutOfMouseInput
# iPad 窗口模式，检查触点和拖拽中切换远端画布
nice -n 19 xcodebuild test -jobs 1 -parallel-testing-enabled NO -maximum-concurrent-test-simulator-destinations 1 \
  OTHER_SWIFT_FLAGS='$(inherited) -j1 -num-threads 1' COMPILER_INDEX_STORE_ENABLE=NO \
  -project scripts/touch-ui/TouchChecks.xcodeproj -scheme TouchChecks \
  -derivedDataPath .tmp/AppleTouchShared -collect-test-diagnostics never \
  -destination 'platform=iOS Simulator,name=iPad Pro 11-inch (M5)' \
  -only-testing:TouchUITests/TouchUITests/testRotatedViewportAndRemoteResizeDuringDrag
# 仅测试工程强制全屏，才能验证物理旋转。正式版保留多窗口。
# 需要界面样本时，在命令前加 TEST_RUNNER_HANDY_TEST_DIRECTORY_SAMPLES=1。
# 仅模拟器内的测试设备列表会生成附件。横屏使用完整模拟器画面，检查控件可见范围和点按位置。
TEST_RUNNER_HANDY_TEST_FULLSCREEN=1 nice -n 19 xcodebuild test -jobs 1 -parallel-testing-enabled NO -maximum-concurrent-test-simulator-destinations 1 \
  OTHER_SWIFT_FLAGS='$(inherited) -j1 -num-threads 1' COMPILER_INDEX_STORE_ENABLE=NO \
  -project scripts/touch-ui/TouchChecks.xcodeproj -scheme TouchChecks \
  -derivedDataPath .tmp/AppleTouchShared -collect-test-diagnostics never \
  -destination 'platform=iOS Simulator,name=iPad Pro 11-inch (M5)' \
  -only-testing:TouchUITests/TouchUITests/testComputerHomeSelectsWithoutCallingAndCanEditOffline \
  -only-testing:TouchUITests/TouchUITests/testShortcutButtonsAreLocalAndEditable \
  -only-testing:TouchUITests/TouchUITests/testTabletSelectionKeepsHomeAligned \
  -only-testing:TouchUITests/TouchUITests/testTabletFilterAndSelectionSurviveRotation \
  -only-testing:TouchUITests/TouchUITests/testTabletDesktopDockAndFullScreenStayLocal \
  -only-testing:TouchUITests/TouchUITests/testTabletVoiceAndBatchOnlySendConfirmedText \
  INFOPLIST_KEY_UIRequiresFullScreen=YES
# 在相应设备下移除 -only-testing 选项可做完整回归。仅全屏 iPad 执行上述平板专用用例。
HANDY_TEST_SIMULATOR='iPhone 17 Pro' python -m pytest -q scripts/test_apple_loopback.py::test_swift_desktop
HANDY_TEST_SIMULATOR='iPhone 17 Pro' python -m pytest -q scripts/test_apple_loopback.py::test_swift_hello_only
# 在已安装的模拟器上运行 Swift 包测试，按本机设备名选择目的地
cd ipad
xcodebuild test -jobs 1 -parallel-testing-enabled NO -scheme OfficeDisplayCore-Package -destination 'platform=iOS Simulator,name=iPhone 17 Pro' -only-testing:OfficeDisplayCoreTests
```

Swift 测试使用 [合成画面](protocol/pc-v3-fixture.json)、[五段合成会话](protocol/pc-v3-sessions.json)、[键盘样例](protocol/pc-v3-keys.json)、[视频样例](protocol/pc-v3-video.json) 和 [文件样例](protocol/pc-v3-files.json)。构建 26 的 macOS 测试中有 17 项 XCTest 需要测试对端。Python 脚本会单独启动这些用例，视频用例覆盖正常播放和故障恢复。[断线测试](protocol/apple-pc-v3-interop.md#apple-控制端断线测试)也可以在 iOS 模拟器运行。测试只使用回环地址、临时身份、合成画面与模拟输入。脚本不读取真实屏幕、剪贴板或钥匙串。HandyPreview 仍是离线校准工具。

客户端逐包解码，界面只保留最新待显示完整帧。ACK 表示主线程已接收完整画面。诊断值区分首帧解码完成、最近一包解码、服务端编码和应用层累计字节，不代表屏幕实际呈现时刻或端到端延迟。真机权限、网络中断、物理键位、拖拽、滚动、清晰度、实际帧率和延迟仍需独立验收。跨设备发现、实体键盘和剪贴板还需实机复核。更多键盘布局和 Mac 高延迟网络下的视频优化仍在开发计划中。
