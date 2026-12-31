# Apple 100 与 Windows RC 40、Android RC 39 双向核对

后续见 [Apple 101、Windows RC 41 与 Android RC 40 的实测和待验项](handy-101-parity.md)。下面保留 100 的对照记录。

机主离开已登录的 Mac 后，已批准设备可以在原授权内重连。**Mac 100 未提供重启后首次登录服务**。Windows 已提供可选的首次登录接收端，Apple 100 还没有为它准备的控制界面。普通远程桌面、锁屏和首次登录必须分开验收。

核对基线为 [Apple 100](https://github.com/CroissanTTs/handy/tree/7e3dbd21afc6eff0174765ef81eea1b6bacfd640)、[Windows RC 40](https://github.com/CroissanTTs/handy/tree/7e2e6fa25ec5d787ecaed3f36a1add7b2236fa29) 和 [Android RC 39](https://github.com/CroissanTTs/handy/blob/8b882c861baacb807a3a0d91f9fdf4a2b4fae6fb/patches/android.patch)。[Windows R111](https://github.com/CroissanTTs/handy/blob/9ac7851594a4775c5d8dbe66d6570f31d07be329/docs/collaboration/windows-status.json) 为本次读取到的对端记录。以下结论区分实现、合成验证和实机验收。界面规则统一写在 [V2](handy-design-v2.md)，此页只记录版本、差异与交接。

## 被控电脑的状态

| 情况 | Mac 100 | Windows RC 40 |
| --- | --- | --- |
| 已登录、应用在运行 | macOS 14 起有共享本机。自动接收默认开，保留上次范围，重新检查系统权限。长期配对与当前允许范围都有效才能直接连。关窗口不等于停止接收。 | 常规接收支持长期配对、临时访问和按范围授权。启用无人值守会登记登录启动与接收。 |
| 只有显示器熄灭 | 允许已批准的控制端请求唤醒。防整机闲置睡眠、控制期间防熄屏是独立偏好。 | 先按普通已登录桌面核对。关闭显示器、显示输出消失与睡眠需要分别实测。 |
| 已登录后系统锁定 | 默认仅唤醒。机主可在本机选「查看系统锁屏」或「查看并操作系统锁屏」。只有系统提供可分享画面、本机策略和长期控制授权均允许时才能进入该路径。没有可用窗口时返回保护画面，解锁仍由系统验证。 | 首次登录服务不覆盖 Win+L 或自动登录后再锁屏。不能据此承诺可解锁。 |
| 合盖睡眠、整机睡眠或用户切换 | 暂停接收，唤醒时重新校验。不能保证休眠期间有 TCP 服务。 | 登录接收也需要系统和网络在线。未测硬件唤醒。 |
| 注销、重启后尚未首次登录 | 登录项不提供这段服务。手动退出应用也会停止接收。 | 机主启用后，可在**本次开机首次登录前**连接受限控制台。登录成功后断开，再连普通桌面。已登录再注销不重开本轮许可。 |
| 磁盘解锁、恢复环境 | Handy 没有接入 FileVault 预启动解锁。 | 该流程不覆盖开机前的磁盘验证。 |

依据为 [Mac 启动与会话](../../AppleApp/Handy/MacMenuBar.swift)、[本机策略](../../AppleApp/Handy/MacSharing.swift)、[电源请求](../../AppleApp/Handy/MacHostPower.swift)、[系统锁屏](../../AppleApp/Handy/MacLoginScreen.swift)、[受保护的接收端](../../ipad/Sources/OfficeDisplayCore/MacReceiver.swift)、[Windows 启用条件](https://github.com/CroissanTTs/handy/blob/7e2e6fa25ec5d787ecaed3f36a1add7b2236fa29/docs/release-0.15.0-rc.39.md) 和 [Windows 登录协议](https://github.com/CroissanTTs/handy/blob/7e2e6fa25ec5d787ecaed3f36a1add7b2236fa29/docs/protocol/unattended-v1.md)。使用虚拟局域网时还需要确认网络能否在相应登录阶段建立。桌面中可达不能证明登录前可达。

### Mac 端可做的范围

1. **先把已登录时的接入做可靠。** 在「共享本机」汇总登录后启动、接收是否生效、当前授权、锁屏策略、供电与不可用原因。沿用已有开关和本机决定。显示“仅可唤醒”与“系统未提供画面”时提供对应动作，避免引导重新配对。机主主动停止、撤权或明确拒绝系统采集后不自动重试授权。
2. **单独评估启动前后交接。** [Apple 登录项](https://developer.apple.com/documentation/servicemanagement/smappservice/mainapp) 在用户登录后启动。[Service Management](https://developer.apple.com/documentation/servicemanagement) 的系统服务可以更早运行，但仍需验证图形会话、[系统允许采集的窗口](https://developer.apple.com/documentation/screencapturekit/scshareablecontent)、输入、网络、身份存储和交接。仅有监听端口不足以证明能显示或操作。先用模拟会话验证无许可拒绝、单一接收者、切用户撤销和回到用户进程后重新认证。在支持范围有证据前不对外声明该能力。
3. **分开处理预启动。** [Apple 的 FileVault 说明](https://support.apple.com/guide/security/managing-filevault-sec8447f5049/web) 提到部分系统有独立的管理途径。它不提供 Handy 图形会话。本轮不改系统策略、不收集系统凭据、不安装系统服务。

## 双向差异和分工

| 场景 | 已核对的事实 | 下一步和验收 |
| --- | --- | --- |
| 重启及登录 | Windows RC 39 起由机主启用，RC 40 沿用。Windows、Android 已有控制入口。Apple 100 未处理专用的 `login-v1` 和 `restart-v1`。旧客户端即使能建立传输，也不能当作有登录隔离。 | W-078 由 Apple 独立验证控制端。A-076 请 Windows 复核旧客户端的准入条件。确认只对当前有权、已配对且已收到画面的完整桌面有效，失焦和重连不补发。 |
| Mac 保护画面与系统缩略图 | Mac 会话中途更换来源时沿用 `platform=macos`，通过 `state` 重新建立画面。RC 40 的 [登录判定](https://github.com/CroissanTTs/handy/blob/7e2e6fa25ec5d787ecaed3f36a1add7b2236fa29/windows/pc_desktop.py#L205) 只指 Windows 首次登录。[系统预览](https://github.com/CroissanTTs/handy/blob/7e2e6fa25ec5d787ecaed3f36a1add7b2236fa29/windows/pc_viewer.py#L519-L529) 另有前后台和重绘判断。 | A-077 请双方检查缩略图、切机和重连留帧。现有协议没有明确标记这次来源是否为 Mac 系统锁屏。此处是风险，不代表已经看到真实缩略图泄露。先核对合成画面，保留现有协议。 |
| 唤醒、状态、接管 | 双端有状态查询、占用与接管。Mac 可在原会话内返回保护图，也可拒绝接入并报告 `host_locked`。Apple 列表区分访问受限，建连失败在 [PCRecovery](../../ipad/Sources/OfficeDisplayCore/PCRecovery.swift) 中仍借用繁忙恢复路径。 | Apple 核对提示与重试策略。Windows、Android 区分访问受限、被其他设备占用、暂时离线。无有效接管许可时不显示强制断开。 |
| 多台电脑、失焦与恢复 | 有前台刷新、暂停与恢复。Apple 99–100 的键盘保留、输入失效、批量设备名和单张暂停图优化不能从表格推断已移植。Android 的失焦、离开前台和语音权限有不同路径。 | A-075 比较短暂失焦、真正后台、切到另一台及进程被挂起。恢复后首画面与可输入时间分别记录，旧点击和快捷键不得补发。[A-074](apple-resume-fence.md) 仍是提案。 |
| 视频、滚动及内存 | Apple 96–100 优化回收、图块、按键和返回。Windows RC 39 已做[内存与局部绘制](https://github.com/CroissanTTs/handy/blob/9ac7851594a4775c5d8dbe66d6570f31d07be329/docs/collaboration/windows-rc39-performance.md)，RC 40 的[七段翻页](https://github.com/CroissanTTs/handy/blob/9ac7851594a4775c5d8dbe66d6570f31d07be329/docs/collaboration/windows-rc40-scroll.md)合成画面字节中位数减少 63.7%。 | A-071 至 A-073 待 Windows 原生实显、Android 硬解及进程与图形内存对照。Apple 以相同页面重放验证相同文字、反方向和仅一像素变化，再决定是否采用类似优化。翻页字节不能代表全屏视频。 |
| 剪贴板、按键和文件 | 普通桌面有授权内的复制、双向剪贴板与文件。移动端按最近可识别的复制选择来源，桌面同步和移动系统后台读取的条件不同。Windows 有 Mac 组合键修订，Apple 有区域键帽、左右键映射和系统粘贴。 | A-075 复核菜单复制、同文重复制、失焦后重复粘贴、撤权和临时禁用文件。W-077 仅通知复制版本的扩展未上线。真实系统快捷键、输入法和文件选择器分端验收。 |
| 移动界面 | Android RC 39 的[对照表](https://github.com/CroissanTTs/handy/blob/db97c1abe3bd7f334d6f04dde6db010564a5b347/docs/collaboration/android-v2-controls.json)引用 Apple 98。27 页 175 项，138 项按表对齐、37 项有平台差异。到 100 控件表与移动原稿无变化。 | 37 项是已登记差异，不是 37 个缺失功能。M11、M16、M17、M22、M27 仍要看实际返回、按键挂载、快捷栏和预览。新登录与重启未计入表内。 |

[Apple 100 测量](handy-100.md)中 Windows 源码发送到手机和平板的正常链路为每秒 60 次画面回调，TLS 下行峰值 512–517 KB/s。弱网约每秒 39–40 次。键盘开合时 193 次超过 30 ms 的解码间隔中，192 次在收齐时已经出现。弱网由恢复画面到允许输入另需 185–192 ms。Mac 合成主机到平板和手机的点击回调 P95 分别为 40.65 和 39.38 ms。**没有证据表明真机已同时满足 60 Hz、总下载低于 700 KB/s、操作回显低于 30 ms。**

## 本轮复核

- [W-078 的 Apple 100 独立移植与复测](apple-unattended-100.md)已通过 Mac、通用移动设备和模拟器构建，保留为评审补丁。
- Android RC 39 控制 Mac 的 JVM 样例覆盖四次粘贴、主机菜单复制和同文重复制。Apple 手机与平板隐藏窗口分别控制 RC 40 的普通合成桌面，覆盖电脑内 Ctrl+C 再 Ctrl+V、暂停后恢复、两次确认和一次拒绝。没有使用机主剪贴板。
- Android RC 39 的 `OfficeActivity.mayRetain` 要求普通桌面已显示首帧。[Apple 的连接](../../ipad/Sources/OfficeDisplayCore/PCConnection.swift)也处理了尚在等待主机批准和首帧的阶段。A-078 单列这两个时点，分别验证保留或明确提示重新连接。两端都不能延长已过期的批准或自动批准首次配对。
- Windows RC 40 普通控制端代码在 Mac 上通过回环连接 Swift 合成接收端。两项通过。临时和长期身份分开，锁屏接入保持 16 秒，两轮恢复只批准一次，无旧输入。保护画面仍为 Mac 桌面，未协商 Windows 登录或重启。
- Android RC 39 的 Java 传输代码在 JVM 上通过五次画面来源、暂停、恢复、输入和确认检查。另以只看和控制两种授权各确认 9 帧、8 次换源、7 张保护图、2 次桌面恢复，无旧操作。
- Mac 接收端用模拟系统状态核对 10 个场景，含拒绝、超时、缺少窗口、仅唤醒、只看、允许操作和锁屏期间保留会话。另核对延迟拒绝和系统请求串行处理。没有访问机主的屏幕、输入、剪贴板或真实配对。
- 这些结果不包含真实系统登录、重启、断电、睡眠唤醒、用其他设备观看登录窗口或全平台真机性能。已发布到 GitHub 和收到对端复核分别记录，维护者只更新自己分支的状态文件。

### 可复现范围

从 Apple 分支根目录手动逐项运行。先取得上述版本的 Git 对象。Android 检查使用已校验的本地 Java 依赖。Windows 检查只加载固定版本的普通桌面，未启用电源操作和系统登录。每项结束后再进行下一项。

```sh
nice -n 19 .venv/apple/bin/python -IB scripts/check-handy-mobile-controls.py --android-rc39
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-40 --sessions-only lock
nice -n 19 python3 -IB scripts/check-android-mac-lock.py --provider "$HANDY_BCPROV" --rc39
nice -n 19 python3 -IB scripts/check-android-mac-lock.py --provider "$HANDY_BCPROV" --rc39 --covers
nice -n 19 python3 -IB scripts/check-android-mac-lock.py --provider "$HANDY_BCPROV" --rc39 --clipboard
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15-link --rc15-40 --paste-only --paste-input
nice -n 19 bash scripts/check-mac-entry.sh --login
```
