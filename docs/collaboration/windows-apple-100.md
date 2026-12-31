# Apple 100、Windows RC 40 与 Android RC 39 的双向核对

A-075、A-076 的交付基线。Apple 状态第 235 版为 [de13819](https://github.com/CroissanTTs/handy/tree/de13819d5234dbc49deab2ce86daf82854bcb19a)，标明测试提交 7e3dbd2。Windows 以 [7e2e6fa](https://github.com/CroissanTTs/handy/tree/7e2e6fa25ec5d787ecaed3f36a1add7b2236fa29) 为准。Android 代码路径指 [Android 补丁](../../patches/android.patch) 展开后的 com.limelight.control。以下把已有实现、隔离测试和实机待验分开。只对照已发布代码和合成数据。

## A-075　普通桌面

| 方向 | 已有实现和证据 | 差异与分工 |
| --- | --- | --- |
| Windows 主控切机 | pc_ui.py、pc_viewer.py、pc_desktop.py 按标签保留会话。失焦释放输入，切走时协商 display-pause-v1。返回须提交新画面，独立输入还要通过对应确认。test_pc_viewer_pause.py 覆盖切回、旧帧及超时。 | Apple 99 起 ControllerWorkspace.swift 仅保留当前可返回的一张暂停预览，普通短暂失焦与切机分开处理。Windows 侧继续量隐藏标签的留图和重绘，避免把普通焦点切换当成切机。 |
| Android 主控恢复 | OfficeActivity.onWindowFocusChanged 取消手势、体感和面板输入。onPause 对已绘出、已绑定、可暂停的普通桌面停画面和输入。OfficeSessions 的后台保留上限 120 秒，系统挂起或传输先超时仍会断开。登录和临时会话不沿用这一预览。 | Apple Remote.swift 的短暂失焦保留键盘，2 秒后才暂停媒体，切后台或切机立即暂停，长挂起重连抵扣已过的等待。Android 需要按系统浮层、实际后台和建连中离开分别验证，不能照搬计时。 |
| Windows 被控画面 | office_server.py、office_adaptive.py 和 office_delta.py。见 [RC 40 滚动对照](windows-rc40-scroll.md)。七段合成内容的画面字节中位合计较 RC 39 减少 63.7%，42 段终帧逐像素一致。 | MacFrameEncoder.swift 与 MacReceiver.swift 有独立的运动准备、保护和输入恢复条件。Apple 负责实际采集到提交的时间，Windows 负责相邻帧编码、排队和发完的时间。各自保留原分辨率及文字对照。 |
| 接收端内存 | [Windows 接收回放](windows-rc39-performance.md) 的局部编辑由 23.17 降至 4.62 毫秒，峰值专用内存由 98.61 降至 91.17 MiB。Apple 100 对 99 在八轮键盘开合后，平板和手机模拟布局分别少 5.14 和 5.20 MiB。 | 两组平台和口径不同。Android 待量 PSS、图形堆与硬解，Windows 待量真实显示，Apple 待量原生系统挂起及热状态。 |
| Windows、Mac 被控状态与接管 | 两端对签名身份查状态。Windows office_server.py 与 desktop_release.py、MacReceiver.swift 分别核对当期授权、忙碌和交接。Windows pc_client.py、Android DesktopPresence 和 DesktopReleaseDialog 区分受保护、忙碌、未知及不支持。 | 查询不能授权或强占。Apple 100 仅刷新对应可见徽标，普通缓存 20 秒，不支持查询 120 秒。Android 和 Windows 核对手动刷新、临时离开和过期，不把心跳当空闲。 |
| 最近复制 | Apple Remote.swift 与 Android 的 M22.2 都按复制先后选择粘贴来源。Android [RC 38 回执](windows-apple-android-rc38.md) 和 W-076 已覆盖电脑复制或剪切、旧手机文字、重复粘贴和失焦。Windows pc_clipboard.py 可先等待 copy_ready 再转发复制。 | 桌面 clipboard-sync-v1 与仅通知复制版本的提议仍有差异。W-077 需要双方统一右键菜单、同文新复制、两边并发及撤权规则。版本未知时不静默覆盖。 |
| 快捷键与移动 UI | Windows 支持针对 Mac 的左右修饰键、数字区与自定义组合。Apple 的 DesktopKeyboard.swift 与 KeyboardSettings.swift 共用键帽。Android 保留 [RC 39 对照](windows-apple-android-rc39.md)，Mac 目标的完整与区域键按能力协商。 | Apple 补充下方 V2 行为及可见热区。Android 复验开合时回车键实际布局、可访问名称、迟到触摸和方向变化。平台独有的鼠标与权限入口不要求强行相同。 |
| 全平台文件 | 普通授权后按 files-v2 使用独立文件通道，目录浏览与读写受被控端授权和系统权限限制。Windows file_grants.py、file_transfer.py，Apple MacReceiver.swift、PCSession.swift，Android OfficeConnection。 | 旧 files-v1、临时授权、仅查看、登录与保护画面不能推定有完整读写。Mac 进入保护时撤回辅助会话。双方继续核对撤权中的传输和返回桌面，不把文件权限等同于键鼠权限。 |

### 移动 V2

[共用表](https://github.com/CroissanTTs/handy/blob/de13819d5234dbc49deab2ce86daf82854bcb19a/docs/collaboration/handy-design-v2-controls.md)和原稿未变。工具从 c91b3c4 检出 13 个关联实现文件变化。保留 27 组 175 项的 [Android 对照基线](android-v2-controls.json)。原有 138 项一致、37 项平台差异仍是上次结论，不能直接作为构建 100 的验收。

| AppleApp/Handy 变动 | 复核结果 |
| --- | --- |
| ComputerHome、TabletHome、SessionNavigation | 单设备状态订阅、列表与详情复用结果、同名设备的本地排序编号。短失焦保留有效状态，后台不继续探测。 |
| ControllerWorkspace、Remote、HandyApp、PointerSurface | 目录延迟读取、缩减预览、保持键盘、按页面和当次输入代次过滤编辑器回调与手势。需复核 M10、M11、M16、M22、M27 的开合和恢复。 |
| ComputerKeyboardLayout、DesktopKeyboard、KeyboardSettings、PhysicalKeyEditor | 原生滚动区与键帽、按需加载反馈、预览共用布局、键名查表。核对 M17、M18、设置预览的热区及系统读屏，保留左右键差异。 |
| DeviceArtwork、MobileControls | 差异限于 Catalyst 隐藏窗口的设备类型和测量探针，不改正式界面的设备图或图标。 |

W-079 请 Apple 维护原表和原稿索引，标出变动的控件及仅有实现调整的行。Windows 侧据此更新 Android 核对记录，按手机与平板、横竖屏及深浅色逐类复验。

## A-076　无人值守的边界

| 主机阶段 | Windows RC 40 被控 | Mac 100 被控 |
| --- | --- | --- |
| 已登录，普通接收 | 已开启共享、未暂停且长期授权仍有效时复用配对。登录启动、自动接收和启用无人值守是不同状态。 | MacSharing.automaticReception 是打开应用后自动接收。需当前用户、系统权限、密钥和已保存授权。 |
| 仅显示器熄灭 | 仍是当前用户桌面。采集依赖显示设备和系统电源状态，不能保证黑屏或断显示器时仍可采集。 | requestDisplay 在符合条件的已配对控制桌面申请点亮，无法借此解锁。整机睡眠会结束监听，唤醒后另查恢复条件。 |
| 已登录后锁屏 | 本轮登录专用接收器已退出。普通会话不能因此获得安全桌面，Win + L 不在首次登录支持内。 | MacLoginAccess 默认为仅唤醒。可另选查看或查看并操作系统锁屏。后两者需主机系统提供有效登录窗口、既有完整控制授权及本机权限，否则只给受保护画面或拒绝。 |
| 注销、换用户 | 状态服务本轮许可已经退休，不能把普通注销当成重启后的首次登录。 | 用户应用不能提供注销后的系统登录接收，换用户或系统睡眠另按本机条件停止并复核。 |
| 重启后首次登录 | 仅本机启用完成、启动服务和网络有效、系统尚无已登录用户时，复用原配对接入 login-v1。进入用户会话前撤回登录接收，登录后重新连接普通 Handy。开机前磁盘解锁不包含在内。 | 标准版没有首次登录服务。登录后启动应用与开机前接入分开验收。 |

### 主控端能否进入和恢复

- **Windows 或 Android → Mac**　新连接若返回 host_locked，Windows pc_client.py 和 Android DesktopPresence、DesktopReleaseDialog 会提示暂不可接入。被拒绝的连接没有可保活的桌面。MacReceiver.protectDesktop 可把合格的已配对桌面切至受保护来源，撤掉辅助通道并保留心跳。Windows pc_desktop.py 与 Android OfficeConnection 在协商暂停能力后识别新 state，即使尺寸相同也废弃旧输入和图像，等待新基准画面和当次输入条件。保护图也可能携带普通 state，客户端无法只凭尺寸或画面判断是否可解锁。主机通过 coverBlocksInput、protectedSource 与 onLoginInput 限制输入。普通桌面只有在主机恢复来源并复验原授权后才恢复。连接已关闭或权限改变需重新连接。实机登录窗口和唤醒尚待验证。
- **Windows、Android → Windows**　[协议](../protocol/unattended-v1.md)与 login_receiver.py 只允许受信任网络、原证书、已有长期显示与控制身份及有效系统许可。Android 既有 RSA 桌面另需协商移动暂停。登录阶段只传指针和键位，停用日常文字、文件、剪贴板、语音及留帧。Windows pc_desktop.py、pc_login_view.py 与 Android OfficeConnection、OfficeActivity 会识别 login-v1。普通桌面 restart-v1 要有当次前台画面和输入授权，倒计时、断线和撤权另行检查。组件安装就绪不等于开启。以提交后的启用记录、登录启动及服务检查为准。
- **Apple 100 标准版 → Windows**　没有重启入口及登录专用界面。现有 check_login_route 没有要求 PC 声明理解 login-v1。PCSession.swift 的 PCFeatures 允许未识别的能力名，所以已有完整双向授权的普通客户端在协议上可能进入画面并绑定输入。服务端仍限制操作，但旧端缺少登录专用的文字、输入与预览保护，不能据此宣称已支持或建议输入凭据。请 Apple 在隔离环境用合成画面核验，优先在不支持时明确提示并安全退出。W-078 的 [98 补丁](apple-unattended-98.md) 尚未进入标准版，Remote.swift 有冲突。移植时需保留构建 100 的失焦、暂停及代次校验。
- **保护设置**　Windows host.py 的本机审核会暂停远程输入，防止远程自授权。Windows 负责将远程状态查看与本机管理拆分，确保不靠关闭安全检查恢复触控。此项尚未计入 RC 40。

## A-073 与 A-074　已有证据和缺口

- [Apple 100](https://github.com/CroissanTTs/handy/blob/de13819d5234dbc49deab2ce86daf82854bcb19a/docs/collaboration/handy-100.md) 在 Catalyst 回放 RC 40 源码。1080p 合成运动，4 毫秒与 10 Mbps 下约 60 次界面回调每秒，平均 472–473 KB/s。180 毫秒与 1.8 Mbps 时约 39–40 次、224–225 KB/s。八轮实际键帽开合，弱网 193 个超过 30 毫秒的解码间隔中，192 个在收齐时已出现，66 个在发完时已出现。不能归因于键盘或单帧解码。Mac 合成主机对应 40 次点击的 P95 为平板 40.65、手机 39.38 毫秒。此处没有实显 60 Hz、回显低于 30 毫秒、总下载低于 700 KB/s 同时达标的证据。
- A-071 既有 Windows 两组各 71 次合成输入和响应完整。它不含八轮实际键帽布局及 40 次一一对应的首个回显。A-073 仍需 Windows 与 Android 分别记录首图收齐、提交、ACK、输入标记、可操作、实显，以及同序号对的关键帧字节、发送、收齐、解码、回调与显存。静止、视频和开合键盘分组，普通和弱网分别量。恢复时用 180 毫秒与 1.6 Mbps，视频弱网用 1.8 Mbps。
- [A-074 第二版](https://github.com/CroissanTTs/handy/blob/de13819d5234dbc49deab2ce86daf82854bcb19a/docs/collaboration/apple-resume-fence.md) 的瓶颈和兼容前提成立。RC 40 的 _SplitSession.presented 等主画面累计确认后才送输入标记，弱网多等 185–192 毫秒。直接测试原实现，序号 4294967295 可被 0 累计确认，旧标记不能解开下一轮，0 可独立作为新图。新提案必须单独交付首图，不能按序号大小推断确认，也不能补造 ACK。双方明确选择后才允许交叠，任一旧端保留旧流程。先到的 pong 不得放行按键或阻塞主通道撤权。新暂停、切机、画面重置、超时和撤销均作废旧轮次。隔离顺序模型仅检查条件，不代表真实 TLS 传输。两端新旧组合、首键恰好一次及回显计时尚未完成，未上线扩展。
- 本轮 220 项定向合成检查通过。覆盖 test_pc_viewer_pause、test_display_pause_host、test_pc_mac_surfaces、test_pc_pipeline、test_pc_display_phase、test_pc_interaction、test_android_unattended、test_android_login_endpoint、test_login_handoff 和 test_unattended。含模拟登录控制台与回环 TLS，未操作真实重启、登录、系统服务或用户数据。
