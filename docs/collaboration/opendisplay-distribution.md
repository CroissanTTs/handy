# OpenDisplay 如何分发，Handy 能借鉴什么

**建议 Handy 采用一个 Mac 安装包、一个 iPhone 与 iPad 通用包，分别更新。** Mac 延续同一应用内的控制与接收，站外版用 Developer ID 签名、公证后提供 DMG。移动端先用 TestFlight 验收，再经 App Store 正式发布。开源仓库提供版本记录和桌面端安装包，下载页按设备和角色指路。现有开发包留给已登记的测试设备。

本次核对 [peetzweg/opendisplay 的 v1.37.1 源码](https://github.com/peetzweg/opendisplay/tree/b9a70fa0157f3e9c06d36234acf67363409dc682)、[实际发行资产](https://github.com/peetzweg/opendisplay/releases/tag/v1.37.1)、发布任务、线上更新文件和商店页面。另对两个 DMG 做了本地静态校验，未安装或运行外部程序。以下把已发布的做法、实测和 Handy 建议分开。

## 用户从哪里安装

核对日期为 2026-12-21。以 Mac 扩展到 iPad 为例，主机装 [OpenDisplay 发送端](https://opendisplay.app/docs/mac/install/)，iPad 装 [App Store 接收端](https://apps.apple.com/cn/app/opendisplay/id6780264891)。两端无需注册 OpenDisplay 账号，也无需共用 Apple 账号。[官网](https://opendisplay.app/)按角色提供下载，[平台对照表](https://opendisplay.app/docs/)列出可搭配的设备。

| 平台和角色 | 安装入口 | 更新方式和限制 |
| --- | --- | --- |
| macOS 14+ 发送端 | 从 [GitHub Releases](https://github.com/peetzweg/opendisplay/releases/latest) 获取 `OpenDisplay.dmg`，拖入「应用程序」，或用 [`brew install --cask opendisplay`](https://formulae.brew.sh/cask/opendisplay) | [发送端](https://opendisplay.app/docs/mac/install/)自动检查更新，面板底部也可手动检查。 |
| macOS 12+ 接收端 | 备用 Mac 装同一发行页的 `OpenDisplayReceiver.dmg`，或用 [`brew install --cask opendisplay-receiver`](https://formulae.brew.sh/cask/opendisplay-receiver) | [接收端](https://opendisplay.app/docs/mac/receiver/)有独立的更新入口。两款 Mac 应用都支持 Intel 和 Apple 芯片。 |
| iOS / iPadOS 15+ 接收端 | [中国大陆区](https://apps.apple.com/cn/app/opendisplay/id6780264891)和[美国区](https://apps.apple.com/us/app/opendisplay/id6780264891)均可见同一免费应用，ID 为 `6780264891` | [App Store 默认自动更新，也可手动更新](https://support.apple.com/en-us/102629)。[TestFlight 邀请页](https://testflight.apple.com/join/3NYaY11c)核对时暂停接收新测试者。开发者还可按 [README](https://github.com/peetzweg/opendisplay/blob/main/README.md#install) 用 Xcode 自行签名安装。 |
| Android 接收端 | [Google Play](https://play.google.com/store/apps/details?id=com.peetzweg.opendisplay) 7.0+，或从 GitHub Releases 获取 `OpenDisplay-Android.apk` 5.0+ | [项目安装指南](https://opendisplay.app/docs/android/)说明，Play 版从商店更新。APK 版需手动覆盖，8.0+ 可用 Obtainium 跟踪同一 APK。Play 和 GitHub 签名不同，互换须先卸载，会清空设置。 |
| Linux 发送端与接收端 | [发送端](https://opendisplay.app/docs/linux/install/)用 `.tar.gz` 和包内安装脚本，[接收端](https://opendisplay.app/docs/linux/receiver/)用 GitHub Release 里的 `.flatpak`。两端均有 x86_64 和 aarch64 版本 | 发送端按原步骤安装新版。接收端从发行页获取新包，Flathub 提供 GNOME 运行时。Arch / Omarchy 两端均可拉取仓库更新后重新打包。 |
| Windows 10 / 11 发送端与接收端，测试版 | [分角色下载 x64 或 Arm64 ZIP](https://opendisplay.app/docs/windows/)，解压运行，无安装器。应用程序未签名，启用 Smart App Control 可能阻止运行 | [发送端](https://opendisplay.app/docs/windows/sender/)和[接收端](https://opendisplay.app/docs/windows/receiver/)都需退出后手动替换文件。x64 扩展桌面需管理员安装随包签名驱动，更新后需刷新驱动配置。[Arm64 发送端仅支持镜像](https://github.com/peetzweg/opendisplay/releases/tag/v1.37.1)。 |

**Mac 的两个安装入口共用发行包。** [发送端 Cask](https://github.com/Homebrew/homebrew-cask/blob/c4b53d4030731dc999e9cbc6377c187a00f1fe22/Casks/o/opendisplay.rb)和[接收端 Cask](https://github.com/Homebrew/homebrew-cask/blob/c4b53d4030731dc999e9cbc6377c187a00f1fe22/Casks/o/opendisplay-receiver.rb)均指定 GitHub 对应版本的 DMG、SHA-256 和 `auto_updates true`。按 [v1.37.1 README](https://github.com/peetzweg/opendisplay/blob/v1.37.1/README.md#install)，两款应用均用 Developer ID 签名并经 Apple 公证，经 Homebrew 安装后仍用 Sparkle 更新。

**App Store 搜到的 OpenDisplay 是移动接收端。** [商店兼容性](https://apps.apple.com/cn/app/opendisplay/id6780264891)虽列出 M1 及以上 Mac，也标明该应用专为 iPad 设计、未针对 macOS 验证。项目将 Mac 发送端选择站外分发的原因归于创建虚拟屏幕所用的私有接口 `CGVirtualDisplay`，与 Apple 要求使用公开 API 的规则一致。见 [项目说明](https://github.com/peetzweg/opendisplay/blob/v1.37.1/README.md#how-it-works)和 [App Review Guidelines 2.5.1](https://developer.apple.com/app-store/review/guidelines/#software-requirements)。

## 为什么各渠道版本不同

- **12 月 16 日**，[Release #282](https://github.com/peetzweg/opendisplay/actions/runs/49807335809) 重跑成功，[GitHub 最新版](https://github.com/peetzweg/opendisplay/releases/tag/v1.37.1)、官网和两个 Homebrew Cask 均显示 1.37.1。[Pages #122](https://github.com/peetzweg/opendisplay/actions/runs/49813895571) 当天部署了网站。
- **12 月 18 日**，[Pages #123](https://github.com/peetzweg/opendisplay/actions/runs/50308190809) 部署了 Android 直装和 Obtainium 说明。相比 [1.37.1 的 README](https://github.com/peetzweg/opendisplay/blob/v1.37.1/README.md#android-app)，[新版指南](https://opendisplay.app/docs/android/)列出的安装渠道更完整。
- **12 月 21 日核对时**，[中区](https://apps.apple.com/cn/app/opendisplay/id6780264891)和[美区](https://apps.apple.com/us/app/opendisplay/id6780264891)的最新正式版均为 12 月 9 日的 1.32.0。[美国 Google Play 页面](https://play.google.com/store/apps/details?id=com.peetzweg.opendisplay)也显示 12 月 9 日更新，公开页面未列版本号。其介绍写 Android 5.0+，但[发行说明](https://github.com/peetzweg/opendisplay/blob/v1.37.1/RELEASING.md#android-receiver)区分了直装 APK 的 `minSdk 21` 和 Play 包的 `minSdk 24`。Android 5、6 用户应选直装包。

项目为各端共用一个版本标签。按[发布流程](https://github.com/peetzweg/opendisplay/blob/v1.37.1/RELEASING.md)，iOS 构建先上传 TestFlight，Android 的 App Bundle 先送到 Play 测试渠道。维护者另行决定何时发布到正式商店。判断两端能否配合，要看[协议版本和最低兼容要求](https://github.com/peetzweg/opendisplay/blob/main/COMPATIBILITY.md#3-compatibility-matrix)，不能仅凭应用版本号不同断定不兼容。

## 从代码合并到用户更新

| 阶段 | v1.37.1 实际做法 | 对 Handy 的启发 |
| --- | --- | --- |
| 切版本 | [Release Please 工作流](https://github.com/peetzweg/opendisplay/blob/v1.37.1/.github/workflows/release.yml#L29-L122)生成发行标签。维护者也可指定一个已有标签重新构建。面向用户的版本与递增构建号分开记录。 | 下载页同时显示版本、构建号和平台。一次失败只重试失败环节，禁止同一构建号替换不同二进制。 |
| 签名与封装 | [Fastlane](https://github.com/peetzweg/opendisplay/blob/v1.37.1/fastlane/Fastfile#L23-L108)分别归档两个 Mac 程序，使用 Developer ID，先公证应用，再制作 DMG，对磁盘映像签名并公证。项目开启强化运行时。[构建配置](https://github.com/peetzweg/opendisplay/blob/v1.37.1/project.yml#L46-L146) | Mac 端保留一个稳定标识和安装位置，不让用户每次打开新目录。开发包和公开安装包分开。 |
| 移动端 | [iOS 构建](https://github.com/peetzweg/opendisplay/blob/v1.37.1/fastlane/Fastfile#L112-L152)上传 TestFlight。Android 在同一轮[签名直装 APK 并上传 Play 测试 AAB](https://github.com/peetzweg/opendisplay/blob/v1.37.1/.github/workflows/release.yml#L359-L520)。 | 商店有审核与处理延迟。官网分别列出各商店实际可装版本和对应兼容范围。 |
| 发布下载 | 工作流记录上一版，给新版本补齐资产后再[检查文件并提升 latest](https://github.com/peetzweg/opendisplay/blob/v1.37.1/.github/workflows/release.yml#L522-L584)。对照 [GitHub 元数据](https://api.github.com/repos/peetzweg/opendisplay/releases/tags/v1.37.1)，本次有 20 个非空附件，含 11 个二进制包和 9 份校验文件。 | 固定下载链接指向可用版本。正式发布前再核对摘要、签名、最低系统和安装结果。 |
| Mac 自动更新 | 两个程序分别订阅 [发送端](https://opendisplay.app/appcast.xml)和[接收端](https://opendisplay.app/appcast-receiver.xml)的 Sparkle 更新清单。[自动检查](https://github.com/peetzweg/opendisplay/blob/v1.37.1/Mac/OpenSidecarMacApp.swift#L41-L75)与手动检查共用更新器。更新文件由 GitHub Releases 托管，清单由[网站发布任务](https://github.com/peetzweg/opendisplay/blob/v1.37.1/.github/workflows/release.yml#L282-L355)维护。 | 更新器可后台查询与下载。默认在空闲时安装。远程控制或传输期间不自动退出，保留用户主动切换入口。 |

**发布记录能验证到哪一步。** [第 282 次发布](https://github.com/peetzweg/opendisplay/actions/runs/49807335809)的[任务详情](https://api.github.com/repos/peetzweg/opendisplay/actions/runs/49807335809/jobs?filter=latest)显示，12 月 16 日 UTC 13:28 完成 APK 和 Play 测试上传，13:39 完成 TestFlight 上传任务，13:59 完成 Mac 打包、更新清单和下载完整性检查。商店正式版不随测试上传自动变化。工作流的 latest 检查针对 GitHub 附件名、上传状态与长度，移动商店上线和网站清单生效有各自的时序，不能假定所有渠道同时切换。

## 两个 DMG 的独立校验

以下结果来自 [v1.37.1 发行页](https://github.com/peetzweg/opendisplay/releases/tag/v1.37.1)的实际字节、[本次更新清单提交](https://github.com/peetzweg/opendisplay/commit/063609adeac885fb03c11d2a6a82421ed37fcef7)和核对当日的线上清单。版本均为 1.37.1，构建 282。

| 角色 | 文件和字节数 | 最低系统 | SHA-256 前 12 位 | 静态检查 |
| --- | --- | --- | --- | --- |
| Mac 发送端 | `OpenDisplay.dmg` · 2,320,562 | macOS 14 | `4c057bc0669d` | 长度、完整摘要、Developer ID 签名、公证票据和 Sparkle 更新签名均通过 |
| Mac 接收端 | `OpenDisplayReceiver.dmg` · 1,805,126 | macOS 12 | `226991b324fe` | 同上 |

复核时先对比发行 API 的完整 SHA-256 和文件长度。两个 DMG 的完整摘要也分别与前述 Homebrew Cask 相符，表中只显示前缀。对 DMG 执行 `codesign --verify --strict` 和 `xcrun stapler validate`，再将清单中的版本专用下载链接和长度与对应文件匹配，用[该版本应用配置的公开验证密钥](https://github.com/peetzweg/opendisplay/blob/v1.37.1/project.yml#L63-L74)验证清单中 `edSignature` 对 DMG 原始字节的签名。没有挂载安装包，也未执行程序内升级。详见 [Apple 公证流程](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow)及 [Sparkle 更新签名](https://sparkle-project.org/documentation/)。

**公证与录屏权限分开。** 公证有助于系统检查下载的软件，更新签名验证下载的版本。OpenDisplay 的[安装说明](https://opendisplay.app/docs/mac/install/)仍要求屏幕录制授权。该标签中 Mac 发送端的[权限文件](https://github.com/peetzweg/opendisplay/blob/v1.37.1/Mac/OpenSidecarMac.entitlements)为空，[源码](https://github.com/peetzweg/opendisplay/blob/v1.37.1/Mac/MacSender.swift#L421-L449)会查询权限，再调用 ScreenCaptureKit。没有证据证明该分发方式能消除“直接访问屏幕和音频”的提醒。Apple 的[持续屏幕采集权限](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.developer.persistent-content-capture)面向符合条件的 VNC 应用，需要单独申请。Handy 使用自有协议，资格待 Apple 确认。

## 画面传输与 Handy 的差别

- **发现和连接**。OpenDisplay 的[接收端监听，发送端发起连接](https://github.com/peetzweg/opendisplay/blob/v1.37.1/PROTOCOL.md#L49-L132)。局域网用 Bonjour，iOS 线缆经 usbmuxd，Android 线缆经 AOA。视频、控制与遥测共用 TCP，可另发 UDP 光标。该版协议明确假设可信局域网，未提供 TLS 和认证。Handy 继续使用配对、TLS 和能力授权，尤其是文件、剪贴板及输入通道。[Handy 主机实现](../../ipad/Sources/OfficeDisplayCore/MacReceiver.swift)
- **跨版本协作**。OpenDisplay 的[协议版本与应用版本独立](https://github.com/peetzweg/opendisplay/blob/v1.37.1/PROTOCOL.md#L957-L976)，协议 3 保留最低兼容版本 1。新能力按对端支持情况开启，破坏性变化先双向兼容再抬高下限。Handy 可沿用现有能力协商，在下载页列出各方向最近实际通过的组合，分别标记本机回环和真机验收。
- **减少积压**。其 Mac 发送端[默认只让一个视频帧进入编码器，最多保留三个未完成的发送](https://github.com/peetzweg/opendisplay/blob/v1.37.1/Mac/MacSender.swift#L102-L146)。繁忙时跳过编码，按所选帧间隔[重试最新画面](https://github.com/peetzweg/opendisplay/blob/v1.37.1/Mac/MacSender.swift#L2873-L2891)。这能覆盖恰好在停手时丢掉最后变化的情况。[空闲后提高码率重编码](https://github.com/peetzweg/opendisplay/blob/v1.37.1/Mac/MacSender.swift#L378-L390)是调试实验，不能算正式版默认能力。
- **静止恢复**。接收端恢复后可以[请求关键帧](https://github.com/peetzweg/opendisplay/blob/v1.37.1/PROTOCOL.md#L270-L278)。对 Handy 而言，只有当前授权、采集范围和屏幕几何都仍有效时才可复用帧。断开、撤销、锁屏、切换用户或控制端时必须丢弃不再适用的帧。已有[主机保护逻辑](../../AppleApp/Handy/MacSharing.swift)和[78 的停手补清](handy-78.md)可用于对照。
- **窗口恢复**。OpenDisplay 的[重新打开回调](https://github.com/peetzweg/opendisplay/blob/v1.37.1/Mac/OpenSidecarMacApp.swift#L55-L97)直接显示同一个主窗口。Handy 需要同时照顾已有控制窗口和隐藏的本机管理界面。应分开验证本机能打开、远端能看见和远端能操作。配对码、授权确认及其他设备信息必须保留在本机。

### 性能数字如何解读

[OpenDisplay Mac 档位](https://github.com/peetzweg/opendisplay/blob/v1.37.1/Mac/StreamConfiguration.swift#L3-L23)分别调整编码尺寸与视频目标码率，不需要改动原桌面布局。右侧两列为[项目公开的特定有线对照](https://github.com/peetzweg/opendisplay/blob/v1.37.1/README.md#L248-L261)，发送端为 M5 Pro MacBook Pro，接收端为 2017 年 5K iMac，使用 HEVC 和同一默认桌面大小。

| 档位 | 宽高比例 | 视频目标 | 十进制 KB/s | 该样例编码尺寸 | 动态帧率及采集至显示 |
| --- | ---: | ---: | ---: | --- | --- |
| Best | 100% | 18 Mbps | 2,250 | 5120 × 2880 | 约 30 帧/秒，30 ms |
| Balanced | 75% | 10 Mbps | 1,250 | 3840 × 2160 | 约 32 帧/秒，20 ms |
| Fast | 50% | 6 Mbps | 750 | 2560 × 1440 | 约 58 帧/秒，12 ms |

**不能据此判定达到 Handy 的门槛。** 视频目标码率不等于实际下载总量，采集到显示也没有包含输入和上行时间。Fast 的视频预算已超过 Handy 的总下载目标 700 KB/s（5.6 Mbps）。建议同一路段分别测试 Windows 发送到 Android 和 Mac 发送到 iPad 的画面传输，控制端打开同一全屏视频，分开记录 60 秒总下载、实际呈现帧数与输入到回显。另用静止文本和手势急停对照首包、最长停帧、末帧正确性和文字恢复。保留平均值与第 95 百分位，三项门槛在同一轮判断。[Handy 实测入口](handy-78.md)

## 给 Handy 的落地顺序

1. **先稳定现有开发版。** 继续用[固定路径安装](../apple-prototype.md#本机开发版的固定安装位置)。打包前检查构建号、应用标识、签名要求、最低系统。更新前识别进行中的控制、传输和接收，未能确定时保留现场。用户明确同意切换时再正常退出、替换、启动，并核对监听与重连。失败要保留上一个可用包。当前[安装器](../../scripts/install-mac-local.py)已覆盖暂存、原子替换和安装校验失败时回退，尚未实现无人值守更新。
2. **减少 iPad 安装成本。** 用一个稳定的移动标识维护 iOS 与 iPadOS 15+，明确现有预览标识与标准标识的配对和设置迁移策略。测试版可通过 [TestFlight](https://developer.apple.com/help/app-store-connect/test-a-beta-version/testflight-overview/)安装，每个构建最多测试 90 天。正式版独立提交 App Store。核对通用远程桌面的审核范围、隐私披露及测试方法，特别看 [App Review Guidelines 4.2.7](https://developer.apple.com/app-store/review/guidelines/#minimum-functionality)的适用条件。公开发行页不提供带登记设备的开发 IPA。
3. **准备 Mac 直装。** 对照 [Developer ID 证书要求](https://developer.apple.com/help/account/certificates/create-developer-id-certificates/)及[公证要求](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)，独立准备发行签名。验证新装、从开发签名迁移、更新后首次连接、登录启动、录屏和辅助功能。保持包标识并不能保证不同签名要求之间的授权迁移。Handy 已在一个程序中提供两种角色，首版只需要一个 Mac 下载入口。
4. **再开在线更新。** 单独维护测试与稳定渠道，给每个包配置固定版本链接、摘要、最低系统、支持的能力和已验收组合。更新器验证签名后先暂存。下载中断、签名异常、缺包、活跃文件传输、远程批准更新及回滚都应有回归检查。开源分发同时提供与二进制相符的源码及依赖许可。Windows 与 Android 各自维护本端签名与安装路径，跨端共享一份兼容表。

以上是分发方案研究与验收建议。没有创建外部发布、修改开发者账号、上传商店包、申请权限或变更自动更新设置。
