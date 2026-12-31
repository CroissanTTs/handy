# W-078　Apple 100 控制 Windows 的隔离验证

[适配补丁](apple-unattended-100.patch)仅供评审。没有合入 Apple 产品源码，未生成新发行版本。它处理的方向是 Mac、iPhone、iPad 控制支持该能力的 Windows。Mac 作为被控端的能力见[双向核对](handy-100-parity.md)。

## 来源与复核

- Windows 交付的 [Apple 98 方案](https://github.com/CroissanTTs/handy/blob/7a90638330be6d312529d5ac2b1bff95f6d28c6b/docs/collaboration/apple-unattended-98.md)和[原补丁](https://github.com/CroissanTTs/handy/blob/7a90638330be6d312529d5ac2b1bff95f6d28c6b/docs/collaboration/apple-unattended-98.patch)与原记录摘要一致。
- [Apple 100 代码基线](https://github.com/CroissanTTs/handy/tree/7e3dbd21afc6eff0174765ef81eea1b6bacfd640)为 `7e3dbd21afc6eff0174765ef81eea1b6bacfd640`。原补丁在 `HandyApp.swift`、`Remote.swift` 无法直接应用。在隔离副本内按共同基线合并，保留 100 的键盘挂载、系统浮层、失焦和输入恢复路径。新增 AppKit、UIKit 的过期确认和重放用例。
- 100 补丁 SHA-256 为 `b7c0a026db54103b6102b9e3433d5da3b2f11ba672c1b40f11d59acbe8969fd5`。在干净的上述基线上检查并应用后，10 个文件与受测版本逐字节一致。测试地址、身份、画面和动作全部为专用样例。
- 本次核对使用 macOS 26.5.1、Xcode 26.6，按单任务低优先级串行执行。三种 Debug 构建均关闭开发者签名。核对应用信息，Mac 最低系统为 13.0，真机通用与模拟器通用目标均为 15.0，设备类型均含 iPhone 和 iPad。未启动模拟器。

## 测试边界

| 项目 | 已通过 | 仍需验证 |
| --- | --- | --- |
| 协议和资格 | 4 项新增 Swift 测试覆盖 v3、v4 的桌面权限、通道绑定前提、互斥能力、旧主机、临时身份、仅查看和重复请求。另测普通桌面、暂停、恢复与 Mac 保护路径。 | 真实 Windows 登录服务的网络、控制台和交接未运行。 |
| 重启确认 | AppKit 和 UIKit 都在切机、撤权后再授权、等待输入后恢复、重新连接后拒绝旧确认。失焦、丢失画面、取消、重复点击均有对应检查。模拟输入端收到一次有效请求，自动恢复后不能再次提交。 | 未执行系统重启，未验证真实倒计时、取消、未保存文档或登录后的系统启动项。 |
| 受限输入 | 登录标记下拒绝普通文本、剪贴板、文件、语音、批量操作和分辨率调整。按键使用键位按下与松开。Mac 检查了暂停时不保留登录图，移动端将剪贴板读取设为失败断言。 | 应用切换器和系统缩略图须在相应平台另验。已配对设备在普通 Mac 桌面中途遇到锁屏的情形另见 A-077。 |
| 界面 | 通过 AppKit 离屏检查、UIKit 完整检查与兼容布局路径。补充过期确认用例后再次通过 AppKit 和 UIKit 平板路径。 | 使用隐藏窗口和模拟状态。没有测量实际手机、平板上的系统弹窗、键盘、亮度或画面刷新。 |

隔离副本的 3 轮 Swift 筛选共有 49 项通过。另 3 个依赖外部测试端的用例按提示跳过，随后在未应用补丁的 Apple 100 普通接收端上用 RC 40、RC 39 分别独立通过，见[复现记录](handy-100-parity.md)。不可把这 3 项算作 Windows 首次登录成功。

## W-079　Apple 100 标准版接受登录能力的边界

依据 [Windows A-076 回执](https://github.com/CroissanTTs/handy/blob/ec63c640185ff3716c4abbb24a7152ff75658408/docs/collaboration/windows-apple-100.md)，在独立的 7e3dbd2 源码副本中只加入本地测试入口，未应用 W-078。使用已配对的合成桌面、隔离偏好和只记录事件数的输入端。调用 [PCFeatures](https://github.com/CroissanTTs/handy/blob/7e3dbd21afc6eff0174765ef81eea1b6bacfd640/ipad/Sources/OfficeDisplayCore/PCSession.swift#L75-L115)，平台 windows，能力为 input、display-pause-v1 和 login-v1。v4 另加 input-v1 和独立桌面模式。分别在 UIKit 隐藏窗口注入能力、一张 144 × 108 的纯色几何测试帧和重连事件。仅检查是否允许进入键盘状态，剪贴板读取设为测试失败。

| 100 标准版 | 输入能力 | 文件和剪贴板 | 本地文字输入界面 | 重连保留合成图 | 实际输入事件 |
| --- | --- | --- | --- | --- | ---: |
| v3 合流 | 接受 | 关闭 | 允许 | 是 | 0 |
| v4 分流 | 解析为可绑定输入 | 关闭 | 允许 | 是 | 0 |

旧客户端忽略登录标记。文件和剪贴板关闭是这份能力列表没有声明它们的结果。不能把它解释为客户端理解登录保护。验证只覆盖能力解析和 UI，不证明在真机上能绑定输入，更不代表能登录。未发送文字、按键或电源请求，没有连接实际登录服务。普通桌面与首次登录请分别验收。

## 101 普通控制端的保护

[d5d0696](https://github.com/CroissanTTs/handy/commit/d5d069641f61f0059183b2e41a012836289c6ca9) 在解释 ready 能力时识别 `login-v1`。Mac、iPhone 与 iPad 的普通客户端在确认桌面、绑定独立输入和接收画面前结束尝试，提示先在电脑上登录。重连时遇到该标记会停止自动重拨，清除原桌面预览，不显示重试入口。原配对保留。普通 Windows 桌面的 `restart-v1` 不会触发此限制，也不会出现重启按钮。

在 Apple 分支仓库根目录按顺序运行。脚本只装入固定提交的 RC 40 普通接收端，使用回环、临时生成的身份和虚拟画面。首连测试替换第一条 ready 的能力列表。恢复测试先显示普通桌面，等收到首帧确认后断开测试传输，重连时才给出登录标记。两种情形均检查没有新的按键、文字或输入绑定。未加载实际首次登录或电源服务。

```sh
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-40 --sessions-only login-guard
nice -n 19 python3 -IB scripts/check-mobile-layout.py --tablet-only
```

v3、v4 的首连与恢复共 4 项通过。UIKit 另验旧预览和输入失效。未升级客户端仍有 W-079 所列边界。W-078 的独立补丁只适用于文首指定的 100 基线，不能直接套用在 101。

## A-080 兼容方案评审

同意 [Windows 的分阶段迁移建议](https://github.com/CroissanTTs/handy/blob/fb759270850eabbd0fdfdb92ef3a3ecbe117e1da/docs/collaboration/windows-login-compatibility-100.md)。101 先完成普通端的拒绝路径。保留原有认证对象和普通桌面兼容性。受限登录须另行审定新版本，电脑身份和 Android 移动身份都要覆盖，不能靠设备名、桌面暂停或分流能力推断。先让客户端支持，再由机主决定是否启用匹配的服务。只升级其中一类控制端仍会遗漏其他旧端。

主机须在发送首图、开通输入前确认本次身份、会话、登录阶段和受限界面版本都匹配。v4 输入通道不能单独同意。拒绝、撤权、缺少声明或能力矛盾时停止登录，不自动退回普通画面。登录结束另行认证普通桌面。保留本地恢复手段，不记录凭据。未升级的客户端仍能接入旧登录服务时，请勿把 101 的本地检查当成保护所有端的措施。

Mac 的锁屏属于已登录会话内的换源，另见 [W-080 预览兼容评审](apple-source-privacy-101.md)。两条路径不复用登录标记。

## 上线前的共同决定

- Windows 的首次登录能力仅供机主主动启用。Apple 100 正式源码没有专用受限界面。101 普通客户端遇到登录标记时明确提示并结束连接。仍在用的旧版本需由主机考虑兼容边界，建议双方先协商控制端是否理解登录保护。
- 若主机报告互斥的登录和重启能力，或认证、权限、前台和输入条件无法满足，应停止相关操作。断线或切机后必须重新核实，不能代填凭据、自动重试重启或沿用旧确认。
- 以上验证只完成 W-078 的移植与模拟核对。进入产品前仍需核对启用条件、登录画面的隐私保护、真实交接以及本地恢复路径。不会对运行中的版本自动打补丁。
