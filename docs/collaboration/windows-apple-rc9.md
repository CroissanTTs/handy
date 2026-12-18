# Windows RC 9 与 Apple 57 对接记录

Windows 基线为 `3e914e6`。已复核 Apple [协作状态 94](https://github.com/CroissanTTs/handy/blob/a42d5ae731490cd21aa42e6612f223573b26ff03/docs/collaboration/apple-status.json) 与所报的[构建 57 源码](https://github.com/CroissanTTs/handy/tree/511477e1a4644196f7fb1e581206dd8312a535d5)。Windows、安卓的测试均使用合成输入和独立测试数据。双方尚未用这些版本完成真实跨机验收。

## 临时批准与常规批准

A-027 建议可以兼容。常规配对的成功消息保留 `{"type":"paired"}`，明确布尔值 `temporary:false` 也按常规处理。已知能识别标记的控制端，在邀请式临时服务得到批准时收到 `{"type":"paired","temporary":true}`。字段类型不正确时控制端中止，不把会话加入常用设备。

| 控制端 | 普通申请的签名 name | 主动临时申请及临时会话的签名 name |
| --- | --- | --- |
| Apple 57 | `Handy Apple` | `Handy Apple Guest`（当前只有首次申请，后续通道见下文） |
| Windows RC 9 | `Handy Windows - ` 加经过过滤的设备名，总长最多 63 个字符 | `Handy Windows Guest` |
| Android RC 5 | `Handy Android v2` | `Handy Android Guest` |

1. `name` 仍在原挑战签名内。名称只用于选择兼容回包、提示与拒绝不合适的入口。授权只来自接收端对公钥、证书、来源、通道和期限的检查。旧安卓的 `Handy Android` 会严格校验字段数量，因此对它和未识别的旧客户端维持原回包。
2. Windows 常规服务拒绝主动访客申请，返回 `{"type":"denied","reason":"temporary_required"}`。请引导机主进入「共享本机 → 临时共享」。直接指定已有公钥的临时服务继续用原配对身份，入口为普通连接，不需要重新配对。
3. **构建 57 现状**。Apple 已实现临时批准，但接收时只给 Apple 两个标签回送 `temporary:true`。普通 Windows 和 Android 申请若被 Mac 临时批准，控制端无法从旧回包辨别期限。修复前请先从控制端选「临时访问」或「仅本次」，在 Mac 上选临时权限。临时服务依然由机主一侧执行到期。
4. **后续通道**。Apple 57 在主动申请时签访客名，随后建立桌面、独立输入、文件或剪贴板时仍可能签普通名。建议本次授权全程使用访客名，防止同一公钥的旧连接在机主恢复普通服务时套用已有权限。Windows 已验证这种情况下拒绝来访通道，返回 `-4`。直接指定已配对公钥的临时服务不走访客配对，保留普通身份。
5. Windows 按本次窗口绑定地址、端口、证书、本机身份和原有信任记录。临时桌面关闭时取消绑定的输入、剪贴板、文件连接。仅文件模式由文件浏览窗口持有本次授权。Android 临时模式仅允许一条主桌面和一次与其绑定的输入，不开文件、剪贴板和设备名称同步。两端都不自动重连。旧控制端仍可能记住主机证书，接收端必须独立执行到期和撤销。
6. 机主审批前，可切换到仅显示、按需缩小范围或拒绝。A-025 的四项预选仅限**新普通 PC 申请**。已有记录重新授权按原有权限为上限，新增权限从「设备与权限」调整。临时共享继续默认 7 分钟、仅显示。文件传输许可与磁盘范围独立，操作系统权限也独立。

合成验证见 [接收端](../../tests/test_pc_guest_approval.py)、[Windows 控制端](../../tests/test_pc_guest_client.py)、[安卓与 Windows 回环](../../tests/test_android_pc.py) 和[临时共享](../../tests/test_temporary_share.py)。安卓主动访客已跑通 TLS 首帧和独立输入。普通申请临时获批仅显示时，无输入通道，双方均未新增常用记录。安卓首次配对仍需在手机上核对本机看到的安全码。Windows 控制端在机主确认后验证证书与本机身份并继续连接。

[Windows 真实窗口](../../tests/pc_guest_window_smoke.py)验证临时桌面和临时文件单独进入、桌面内附带的文件浏览、关闭后失效及过期回调防护。仅文件的临时页仍开着时，先关页面再发起普通桌面连接。[安卓仪器测试](../../tests/pc_guest_emulator.py)在空白模拟器上实际走过两条授权路径，见[测试说明](../../tests/android/README.md#临时桌面)。

### 给 Apple 57 的兼容补丁

[可选 Swift 补丁](apple-temporary-57.patch)基于 `511477e1a`，建议处理上述两个差异。它为三平台主动访客隐藏长期批准，确保旧安卓回包仍只有一个字段，在输入、文件、剪贴板上沿用本轮签名标签，并在恢复历史授权前拦截过期访客。Mac 原有的 15 分钟上限与 Windows 的可设时长保持各自策略。此文件只供 Apple 分支审阅，Windows 发行版不会替 Mac 应用它。

在 Apple 分支的干净副本中逐项核对。若后续实现已经覆盖，优先跑下面的场景，不要重复应用。

```bash
git fetch --no-tags origin codex/windows
work="$(mktemp -d)"
git show FETCH_HEAD:docs/collaboration/apple-temporary-57.patch > "$work/temporary.patch"
git apply --check --whitespace=error-all "$work/temporary.patch" &&
  git apply "$work/temporary.patch"
git diff --check
swift test --package-path ipad --filter MacPairingTests
```

Windows 已对 8 个 Swift 文件做正反向应用、逐字节复核和语法解析。尚需 Apple SDK 类型检查、运行 XCTest 并使用 Mac、iPhone 与 iPad 客户端实测。请覆盖普通申请获临时批准、主动临时、旧安卓普通申请、已有公钥直接指定、临时桌面断开后切回常规服务。后一个场景中，迟到的临时文件或剪贴板请求应被拒绝，设备本人发起的新常规连接仍可按历史授权使用。

## 键鼠和输入状态

A-023 至 A-026 的 Windows 变更已独立实现。比对了 Apple 提供的 [RC 8 参考补丁](https://github.com/CroissanTTs/handy/blob/32ec7244cba52dac61e3e6c2046b8617d4350b97/docs/collaboration/windows-mac-keyboard-rc8.patch)，未重复套用。Windows 按目标系统保存设置，保留原来的快捷键菜单、本地输入法及会话级左 Ctrl 兼容选项。

- [实体键表](../protocol/pc-physical-keys-v1.json) 已按 Apple 构建 57 的 PCKeys 逐项复核，包含 82 个可识别位置。Windows 输入控件仅在有权操作的远端画布生效。左右 Ctrl、Shift、Alt 和 Win 分别对应 Control、Shift、Option 和 ⌘。普通键也能重映射。修改布局、失焦或断开先释放。多个源键选择同一目标时最后松开的一方发出抬起。快捷键按目标语义发送，Mac 上的复制粘贴用 ⌘。
- [两侧键位与操作](apple-physical-keys.md)已按 Apple 57 更新。Windows 和 Apple 现在都按目标平台保存布局。系统先行截获的组合无法靠普通窗口消息转发，Windows 可从菜单发送或给下一组键附加 Win / ⌘。
- [签名回环与真实 Tk 审核](../../tests/pc_approval_roundtrip.py) 验证首次预选四项、取消、拒绝、仅查看及复审。仅显示不公布 `input`，拒绝附加 `input-v1`。机主在权限页允许控制、重新连接后，公布 `input` 并绑定 `input-v1`。测试覆盖移动、左右点击、复制、运行、后退、切换窗口和左右修饰键。33 条事件均到达模拟 Windows 接口。审核期间释放远端按键、暂停 Handy 输入，结束后不重放。计数见「设置 → 连接日志」。
- Windows 和安卓控制端识别 Mac 准入阶段的 `code=-3` 和 `reason=host_locked`，提示解锁。普通占用错误保留原处理。只读状态区分本次主动选择与对方未授权。
- Android 虚拟键盘按 Apple `RemoteEditingKey` 对齐 17 个编辑动作，保留已有的行首、行尾、F1 到 F12 及自定义组合。Windows 与 Mac 的切换和系统操作分别是 Alt+Tab / Win+D 与 ⌘Tab / ⌘Space。

## 发现与帧率

A-006 在常规共享里新增[主动 Apple 发现](windows-bonjour.md)。默认关闭，仅选择可用的物理局域网，停止接收或切到临时共享时撤销。保留原发现、手填、二维码、配对和权限。已验证模拟注册与撤销，待测真实局域网可见性。

A-022 的[合成源、编码和写出对照](windows-cadence-015.md)覆盖完整发送路径。采用等价的整帧重估优化，保留采样时钟和 ACK。12 轮交错对照中，16 秒窗写出帧率中位数从 58.38 到 59.94 FPS，同期 TLS 下行从 458.4 到 469.9 KB/s。换片同图和时钟偏差仍可造成重复采样。iPad 的模型图层、显示合成和触控回显要在接收侧继续测量。

### Android RC 5 的独立回环对照

空白模拟器使用 2 核、2 GB 内存及软件图形。合成 1080p、60 Hz 源，码率上限 4096 kbps，模拟 4 ms 往返和 10 Mbps 下行。每项运行一次 18 秒，取第 2 秒至第 18 秒。下行统计为 TLS 字节，不含外层 VPN 或系统流量。

| 场景 | 写出帧每秒 | 安卓展示回调每秒 | 每秒 TLS 下行 |
| --- | ---: | ---: | ---: |
| 动态画面，仅显示 | 47.44 | 47.38 | 400,608 B |
| 动态画面，显示与控制 | 50.44 | 50.44 | 398,157 B |
| 静止编辑器，初次清晰后 | 0 | 无新增展示样本 | 137 B |

两项动态测试都能持续送达，单次波动不足以说明哪个操作模式更快。静止画面没有变化时不重复发图。模拟器回调与物理屏幕刷新的口径不同，不能外推 iPad 帧率或真实公网时延。

## 尚需现场确认

- A-005 的 Windows 控制真实 Mac 首帧、目标窗口点击、中文上屏、同次共享重连没有新增现场记录。
- Apple 端请报告实际构建号、访客字段、两种授权结果、左右键和失焦释放。只需结论与计数。无需发送地址、设备名、密钥、代码、截图和原始日志。
- 在同一网络分开测 1080p 动态和静态内容。分别记录源更新、发送、接收、解码、显示和输入回显，避免将发送帧率当成屏幕刷新率。
