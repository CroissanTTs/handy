# Mac 正常重启后的无人值守接入

**尚未实现，存在可验证的技术路径。** 目标是 Apple 芯片 Mac 正常重启，FileVault 保持开启，现场无人，机主从已配对的 Windows、手机或平板打开 Handy，远程完成系统验证，接着控制原桌面。当前应用只在用户登录后运行。下列方案尚未通过实机重启，不能作为可用性承诺。

最先要证明的是外面的控制设备能在数据卷解锁前到达 Mac。第二步用系统方式确认解锁与登录窗口的衔接。最后才值得投入独立接收进程。若只测开机后监听端口，无法判断用户能否进入桌面。

## 先判断网络条件

| 使用场景 | 数据卷解锁前能依赖什么 | 仍待证明 |
| --- | --- | --- |
| 同一局域网 | 系统启动时可用的有线或无线网络，控制端使用 Mac 的局域网地址 | 重启后地址是否稳定、是否有网络隔离、系统远程登录是否可达 |
| 异地，有独立的局域网入口 | 已配置的路由器 VPN，或同网段常开设备提供的 [Tailscale 子网路由](https://tailscale.com/docs/features/subnet-routers)。现有路由器若有此能力，无需再添电脑 | 授权控制端能否访问目标地址，是否有地址冲突、访问规则限制或启动时地址变化 |
| 异地，只有被控 Mac 自己的 Tailscale 图形版 | 这条路径在首次登录前不可用 | 先找到独立于 Mac 用户会话和加密数据卷的入口。不要把登录后可用的虚拟地址当成启动前地址 |

先盘点同一局域网已有的设备。Tailscale 官方说明 [Apple TV](https://tailscale.com/docs/install/appletv)、[群晖 NAS](https://tailscale.com/docs/integrations/synology) 和 [Android TV 等常接电的 Android 设备](https://tailscale.com/docs/features/subnet-routers?tab=android) 都可提供子网路由。只授权需要的控制设备访问目标 Mac。路由获批和访问策略允许是两件事。不要将远程登录或屏幕共享端口直接暴露到公网。部分子网路由不响应 ping，应按实际服务验证。

## 只用一台 Mac 能把 Tailscale 提前到哪一步

| Mac 所在阶段 | Tailscale 图形版 | 独立的 `tailscaled` 系统服务 |
| --- | --- | --- |
| 已登录，后来熄屏或锁屏 | 用户会话保留，已连接的客户端可以继续运行 | 系统服务可运行。两者都要求整机仍在运行且网络可达 |
| 数据卷已解锁，停在 macOS 登录窗口 | 登录项要等用户登录 | 可在用户登录前运行。还要验证节点认证、网络和控制端连通性 |
| 重启后 FileVault 正等待首次解锁 | 无法从锁定的数据卷加载 | 标准安装也依赖数据卷，不能提供这一步的网络入口 |

[官方版本对照](https://tailscale.com/docs/concepts/macos-variants)把 App Store 版和独立图形版列为不支持登录前运行。图形版自带的 `tailscale` 命令只提供管理入口。[无人值守选项](https://tailscale.com/docs/how-to/run-unattended)只适用 Windows。Mac 要在用户登录前连接，须使用独立服务并由系统加载。[官方安装源码](https://github.com/tailscale/tailscale/blob/v1.102.4/cmd/tailscaled/install_darwin.go#L23-L51)表明程序和启动配置位于 `/usr/local/bin` 和 `/Library/LaunchDaemons`。两者若在加密数据卷，启动时必须先解锁该卷。[Homebrew 服务说明](https://docs.brew.sh/Manpage#services-subcommand)也区分用户登录项与系统服务。只安装命令行工具无法证明系统服务已加载。

**异地只依赖 Mac 自己的 Tailscale 时，可以先验证计划内重启。** 在机主确认并且设备支持时，macOS 的一次性认证重启可为这次重启预先授权解锁磁盘。这样才有机会在图形登录前启动 `tailscaled`，让控制端连到 Mac。显示登录窗口仍需独立的、已获准的图形接收能力。普通重启、系统崩溃和断电恢复不能依赖这次授权。

[系统手册](https://manpagez.com/man/8/fdesetup/)和 macOS 26 本机的 `man fdesetup` 明确警告，此操作会在重启期间暂时降低 FileVault 的保护。只在机主了解影响、能够本地恢复的单次试验中考虑，不默认启用，不保管系统密码，不预留长期授权。只读支持查询不会执行或预约重启。

**验证顺序。** 先在数据卷已解锁、无人登录时，分别验证另一端能否经服务版连到系统服务、显示实际登录窗口、完成图形登录并把控制交还 Handy。要单独确认换用服务版后的设备身份和地址，保留现场恢复手段。此项通过后才值得验证一次性认证重启。保留 FileVault 的普通重启另测，跨网时先用独立入口到达 Mac 的局域网地址。路由器的 DHCP 地址保留可降低地址变化风险。

## 重启后的两个阶段

1. **解锁数据卷。** [Apple 部署指南](https://support.apple.com/zh-cn/guide/deployment/dep82064ec40/web)要求 macOS 26 或更高版本、预先打开“远程登录”，且启动时网络可用。列出的网络包括此前接入过的开放或 WPA2-PSK 无线网络，以及无需认证的以太网。[Apple 的 SSH 手册](https://github.com/apple-oss-distributions/OpenSSH/blob/f386b2e948280f6ecac875329c0b56020821d558/apple_ssh_and_filevault.7#L10-L41)说明，此时可用密码认证解锁，常规 SSH 配置和 shell 尚不可用。解锁后 SSH 会短暂断开，系统挂载数据卷并启动其余服务。
2. **连接图形界面。** [Apple 远程桌面](https://support.apple.com/zh-cn/guide/remote-desktop/apd4f46319e/mac)明确说明，已获授权的管理员在无人登录时可以看到与本机相同的画面。[屏幕共享指南](https://support.apple.com/zh-cn/guide/mac-help/mh14066/26/mac/26)说明如何认证连接，未保证能显示 FileVault 解锁界面。上述资料都没有保证 SSH 解锁会直接登录图形桌面。应实测解锁后先出现登录窗口、已登录会话还是仍无画面。SSH 断开、SSH 恢复、屏幕共享可用和 Handy 可交互应分别计时。

[Apple 平台安全指南](https://support.apple.com/zh-cn/guide/security/sec8447f5049/web)把系统能力限定为解锁文件保险箱。[TexArxs 的操作记录](https://www.texarxs.com/insights/unlock-filevault-over-ssh-macos-tahoe/)报告解锁后出现登录窗口。还有[一份 Mac mini 部署记录](https://mutschler.dev/apple/mac-mini-gitea-modcraft/)提到启动阶段和普通系统的 SSH 主机身份可能不同。后两项是独立经验，需在目标设备上验证。首次配置应在机主可确认机器身份时分别核实两个阶段，身份无法核对就停止。不能因地址相同而自动接受身份变更，也不能把 Handy 配对证书当作系统登录凭据。

## 其他开机和会话状态

- **冷开机或断电恢复。** [Apple 部署指南](https://support.apple.com/zh-cn/guide/deployment/dep82064ec40/web)明确写的是重启。完全关机后重新上电能否在目标机上同样解锁，仍待验证。
- **注销与锁屏。** [注销](https://support.apple.com/zh-cn/guide/remote-desktop/apd5535ee19/mac)结束当前用户会话，返回登录窗口。[锁屏](https://support.apple.com/zh-cn/guide/mac-help/mchlp1130/26/mac/26)保留会话。两者都不能替代重启后的首次解锁测试。

## 主流产品的处理方式

- [ToDesk 帮助中心](https://www.todesk.com/helpcenter/solo-366.html)记录了重启后要到本地登录才上线的情况。其文档方案不符合这里保留 FileVault 的目标。锁屏时唤醒成功不能证明重启后还能接入。
- [Screens 5](https://help.edovia.com/en/screens-5/troubleshooting/cant-connect-to-mac-after-restart)明确建议在符合条件的 Mac 上先用系统 SSH 解锁，再等系统启动完成后重连。即使连接已认证，[仍可能看到登录窗口](https://help.edovia.com/en/screens-5/troubleshooting/log-in-twice-mac/)。厂商也提到断开时可能恢复原来的登录窗口，因此交接后还要验证新桌面仍可操作。
- [Jump Desktop](https://support.jumpdesktop.com/hc/en-us/articles/360057254392-Mac-Computer-shown-as-offline-after-restarting-the-Mac-Filevault)的 2024 年文档建议事先授权重启。[Splashtop](https://support-splashtopbusiness.splashtop.com/hc/en-us/articles/115000983226-Remote-Reboot-Restart-Streamer)仅承诺从 Streamer 指定的 FileVault 重启选项恢复连接。两者都不能证明普通重启后可直接连接。
- [RustDesk](https://rustdesk.com/blog/rustdesk-unattended-access-setup/)说明捕获 Mac 登录窗口需要安装辅助服务并授予录屏及辅助功能权限。[TeamViewer](https://www.teamviewer.com/en-us/global/support/knowledge-base/teamviewer-remote/remote-control/remote-control-a-mac/)说明了查看与控制权限。两份指南均未承诺操作 FileVault 解锁界面。
- [OpenRDP 的设计](https://github.com/org-event/OpenRDP/blob/2e91a6e03418feae02ea166bbde31dee7c5a139f/README.md#L88-L105)最接近目标。作者描述了通过 [SSH 解锁后再连接登录窗口](https://github.com/org-event/OpenRDP/blob/2e91a6e03418feae02ea166bbde31dee7c5a139f/README.md#L135)，登录后切换到用户进程并重连。[源码说明](https://github.com/org-event/OpenRDP/blob/2e91a6e03418feae02ea166bbde31dee7c5a139f/src/broker.rs#L1-L19)区分了系统服务、登录窗口代理和用户桌面代理。其[变更记录](https://github.com/org-event/OpenRDP/blob/2e91a6e03418feae02ea166bbde31dee7c5a139f/CHANGELOG.md#L228-L232)专门修过登录窗口黑屏和输入问题。项目[注明测试系统为 macOS 27](https://github.com/org-event/OpenRDP/blob/2e91a6e03418feae02ea166bbde31dee7c5a139f/README.md#L30)，这里仅借鉴进程分工。未运行该程序，未复制实现，未验证其权限结论适用于 macOS 26.5。

## Handy 如何分工

1. **数据卷仍锁定时。** 由控制端使用独立网络路径和系统提供的认证。先由机主核实目标身份，绝不根据某个端口有响应就显示「已解锁」。没有可信身份、解锁失败或服务变化时停止，不自动尝试口令，不把系统密码写入 Handy 配对、日志或剪贴板。
2. **卷已解锁、无人登录时。** 先用系统自带的远程管理或屏幕共享做对照试验，确认真实控制台可见、能响应输入。随后才验证独立的登录窗口代理。Apple [开发者技术支持的说明](https://developer.apple.com/forums/thread/775067)和 [TN2083](https://developer.apple.com/library/archive/technotes/tn2083/_index.html)支持区分会话的设计，但不能证明特定系统允许第三方采集和输入。系统服务只协调生命周期，图形工作交给所在会话的代理。若权限不允许，应明确停在不支持状态，不以空画面或旧截图代替。
3. **完成图形登录时。** 关闭登录阶段通道、清除旧画面和按键，确认本次登录身份后，让现有 Handy 用原配对重新认证。只有普通会话返回新画面并能接受新输入，才算交接成功。旧帧、旧输入与临时授权不得跨阶段继承。

现有实现依赖三个登录后条件。

- [MacMenuBar.swift](../../AppleApp/Handy/MacMenuBar.swift#L15)注册当前用户的主应用登录项。这个入口只在用户登录后启动。
- [MacConsoleState.Snapshot.current](../../AppleApp/Handy/MacConsoleState.swift#L21)要求已完成登录、占用本地控制台，且会话属主与当前进程用户相同。[MacSystemLoginStream](../../AppleApp/Handy/MacLoginScreen.swift#L200)启动和运行时都检查这一条件。因此已有的锁屏画面逻辑无法覆盖重启后的首次登录。应保留这个检查，避免切换用户后把别人的桌面交给原会话。
- [Devices.swift](../../AppleApp/Handy/Devices.swift#L91)和 [MacHostAccess.swift](../../AppleApp/Handy/MacHostAccess.swift#L10)从用户钥匙串读取接收身份和配对。不能假设首次登录前可调用这些凭据。研究方案需要机主在正常登录时单独批准登录前设备范围，关联可核验的设备身份，支持撤销。未完成此环节前不向普通客户端提供登录画面。

如果选择 [SMAppService 的系统服务](https://developer.apple.com/documentation/servicemanagement/smappservice/register%28%29)，管理员须批准。macOS 26.5 SDK 的 `ServiceManagement.framework/Headers/SMAppService.h` 还要求包含这类 LaunchDaemon 的应用完成公证，启动时能访问应用包，建议安装在系统应用程序目录。常规个人登录项、[现有开发签名脚本](../../scripts/build-mac-local.sh)与[面向用户分发的 Developer ID 和公证](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)应分别验证。系统批准后台服务不等于批准了录屏和输入。

## A-084 登录协议对照

**建议先阻止旧客户端误入普通桌面。** Mac 现有接收器不发送 `login-v1`。即使未来有登录窗口代理，也要先确认控制端支持受限登录，再允许取图或输入。旧版、访客、仅查看和已撤销的设备不能进入。会话限制还须由接收端独立执行。

取 Windows 分支 [3779dd8](https://github.com/CroissanTTs/handy/tree/3779dd891d6442996c51a65683ba5275e475f167) 与当前 Apple 分支。假设已配对且获准控制桌面。每端各测 12 组，三种声明分别配两种主机平台和两种协议。表内是能力解析结果，未操作真实登录窗口。

| 主机与声明 | Apple 控制端 | Windows RC 43 控制端 | Android 补丁中的控制端 |
| --- | --- | --- | --- |
| 任一主机，普通桌面 | 普通桌面 | 普通桌面 | 普通桌面 |
| Windows，仅登录或混合声明 | 拒绝 | 受限登录，关闭文件与剪贴板 | 受限登录，关闭文件与剪贴板 |
| Mac，仅登录 | 拒绝 | 按普通桌面解析，无登录限制 | 拒绝 |
| Mac，混合声明 | 拒绝 | 按普通桌面解析，保留文件与剪贴板能力 | 拒绝 |

复测时用 `platform` 取 `macos`、`windows`，`codec` 取 `adaptive-v3`、`adaptive-v4`。基础能力为 `input` 和 `display-pause-v1`，v4 加 `input-v1`。普通桌面在基础上加 `clipboard-v1`、`files-v1`、`files-v2`。仅登录在基础上加 `login-v1`。混合声明同时加入这四项。混合声明用于验证对矛盾信息的处理，不能由正式登录接收器发送。

- **Apple。** [PCFeatures](../../ipad/Sources/OfficeDisplayCore/PCSession.swift#L94) 对所有含登录标记的声明返回 `UnsupportedLogin`。[新增的 12 组对照](../../ipad/Tests/OfficeDisplayCoreTests/PCSessionTests.swift#L150)和既有登录保护测试均通过。控制 Windows 的 [W-078 试验](apple-unattended-100.md)未合入产品。
- **Windows。** [ReceiverFeatures](https://github.com/CroissanTTs/handy/blob/3779dd891d6442996c51a65683ba5275e475f167/windows/pc_desktop.py#L235-L295)只为 Windows 主机启用登录限制。[原测试](https://github.com/CroissanTTs/handy/blob/3779dd891d6442996c51a65683ba5275e475f167/tests/test_pc_login_view.py#L457-L465)还明确要求忽略 Mac 的登录标记。隔离解析复现了该差异。能力标记仅影响客户端功能判断，不能据此推断发生了数据访问。
- **Android。** [Android 补丁](https://github.com/CroissanTTs/handy/blob/3779dd891d6442996c51a65683ba5275e475f167/patches/android.patch#L27151-L27190)的 `OfficeConnection` 先调用 `validatePcReady`，再调用 `acceptWindowsFeatures`。后者通过 `savedWindowsDesktop` 排除 Mac 登录。用上述方法和 `canUseInput` 在本地 JVM 中单独验证，结构字段检查和已保存配对使用替身。未运行 APK。原有[登录测试](https://github.com/CroissanTTs/handy/blob/3779dd891d6442996c51a65683ba5275e475f167/tests/test_android_unattended.py#L36-L45)包含 `macLoginRejected`。

[Windows 评审补丁](windows-mac-prelogin-43.patch)只针对控制端，把不支持的登录阶段明确拒绝。已在 3779dd8 的两份文件副本上检查、应用并逐字节核对。首个新增用例在原逻辑未得到预期拒绝。应用后，隔离的 36 项新增用例通过。在两个平台、两种协议、两种控制请求下枚举上述七个能力和 `restart-v1` 的全部子集，共 2,048 组。1,024 组普通声明和 512 组 Windows 登录结果保持原状，512 组 Mac 登录声明均被拒绝。另测 8 组缺少能力列表的旧声明，结果不变。只运行了已核对的解析代码与合成测试，未导入 Windows 应用，未运行完整 Windows 套件，未改动 Windows 分支。

请 Windows 端复核补丁与 Android 的实际构建。首次连接、自动恢复、切机时都应在绑定输入和首帧前停止不支持的登录，不显示旧桌面、不同步剪贴板、不开放文件。核对正常桌面、受支持的 Windows 登录和旧版连接不回退。回传构建号、提交和合成、实机各自结果。这里未新增或约定 Mac 登录协议字段。

## 本地复查与实机顺序

先在已登录的 Mac 上运行[只读检查](../../scripts/check-mac-prelogin.py)。第二条为可选检查，要求已安装 Tailscale 命令行工具。只在本机直接通过管道传入状态，不保留原始输出。

```sh
nice -n 19 python3 -IB scripts/check-mac-prelogin.py
tailscale status --json | nice -n 19 python3 -IB scripts/check-mac-prelogin.py --tailscale-stdin
```

`scope=current_session_only` 表示只反映本次用户会话。脚本查看当前系统版本、芯片、FileVault、固定安装位置所在卷、默认网络类型、远程登录与屏幕共享的系统作业及本机 22、5900 端口监听。未查询系统授权内容，不联系其他设备，不发送登录请求，不更改开关。脚本本身不输出名称、地址或账号。系统命令失败或格式无法辨识时保留未知。

脚本将以下三项独立记录，避免把安装状态误判成启动前可用。

- `tailscaled_system_jobs` 只查官方和 Homebrew 两个常见系统服务名。`loaded` 表示当前已经加载，无法证明已经联网。`not_found` 无法排除自定义服务。
- `tailscaled_standard_directories` 显示官方标准安装目录所在的卷。目录存在不代表已安装程序。
- `authenticated_restart_reported` 仅反映系统只读查询 `fdesetup supportsauthrestart` 的返回值。`true` 不代表已安排重启，也不保证下一次重启可远程连接。`null` 表示结果无法核实。

可选项仅匹配当前默认物理接口的局域网 IPv4 地址与其他节点的 [PrimaryRoutes](https://github.com/tailscale/tailscale/blob/b3c6c81757947c70eb17104a2c5403dfbf3580a5/ipn/ipnstate/ipnstate.go)，排除默认路由。`online_match` 只表示看见在线候选，不能证明控制端访问规则、重启后地址或服务可达。`none_seen` 只表示当前看不到匹配，不能排除其他 VPN、未获准的路由或可配置的设备。`unknown` 不能计为离线。只读工具与原接收检查共 33 项 Python 测试通过。

实机实验须有机主明确安排、备用恢复手段和可用的本地操作条件。保留 FileVault、系统登录和原访问限制，避免在唯一远控链路上直接重启。系统授权和登录凭据由机主操作，不上传机器信息、画面、按键或认证日志。

1. **验证可达。** 机主在「系统设置 → 通用 → 共享」核对[远程登录](https://support.apple.com/zh-cn/guide/mac-help/mchlp1066/26/mac/26)与一种图形入口的访问范围。[屏幕共享和远程管理不能同时启用](https://support.apple.com/zh-cn/guide/mac-help/mh11848/26/mac/26)。先从同一局域网用已核实的身份检查正常系统。记录能否登录和能否控制。保持当前网络安全设置，启动期无线条件不明确时另测有线。
2. **隔离图形问题。** 在卷已解锁时单独验证注销后的系统登录窗口。检查远端看到的是实际控制台，机主能完成系统验证，Handy 能接手并在原图形入口断开后继续响应。注销通过只记作第二阶段通过。
3. **验证普通重启。** 从同一局域网测首次认证、卷解锁、系统短暂断连、图形登录与 Handy 首个可交互画面。分别记录耗时和失败阶段。网络断开和端口恢复都不能单独判定解锁成功。
4. **验证异地和整合。** 通过独立网络入口复测完整链路，再按[交付条件](../apple-first-release.md#mac-重启后无人值守)验证用户从 Handy 发起的全过程。借助外部工具通过只能证明系统路径。现场补操作、必须另开客户端、画面不更新或无法输入均不能标为 Handy 已实现。冷开机和断电恢复另记。
