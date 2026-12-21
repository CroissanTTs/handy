# 临时邀请与移动端对照 · Android RC 21

以 Apple 82 的 [移动端逐控件表](https://github.com/CroissanTTs/handy/blob/1d463ff59f9bf583ebef8a9a925ea8ecfe05e326/docs/collaboration/handy-design-v2-controls.md)和当前 Swift 视图为准。接续 [RC 20 检查说明](windows-apple-rc26.md)。[当前清单](android-v2-controls.json)保留 M01 到 M26 共 150 条，107 条按可用权限和状态对齐，另有 43 条注明平台行为、额外入口或能力限制。清单中的对齐评价来自代码和所覆盖的合成场景，实机验收单独进行。

## 本次调整

| 编号 | 入口 | 可观察结果 |
| --- | --- | --- |
| M06.2 | 连接电脑或设备详情中的临时邀请 | 展开后选择仅显示、显示与控制、仅文件。换目标时默认仅显示。按地址键盘的回车只收起输入法。 |
| M06.3 | 使用已保存身份 | 只在目标已登记且空闲时出现，默认关闭。机主需在 Windows RC 27 的临时共享中指定同一设备。其他接收端仍可采用临时安全码。 |
| M09 | 等待与核对 | 配对和文件借用同一套等待页。在等待时隐藏地址、操作和文件列表。隐私弹窗只在收到请求时显示。取消不再转到中断弹窗。 |
| M16.6 | 键盘右端 | 滑杆、电脑键盘、语音和键盘下折保留 Apple 提供的矢量形状。分别按可见轮廓设置矢量画布，不改变 44 × 44 触点、36 × 34 选中底板及角标。 |
| M24、M25 | 临时文件 | 单独认证文件连接，不同步设备列表，不打开桌面。撤权清空已选项和旧路径。临时文件会话不随进程重建恢复。 |

## 邀请与兼容性

使用独立安全码的访客仍发送原有 `Handy Android Guest` 标记。机主选择已登记设备时，Android 使用该设备已有的密钥和已核对的证书，签名中的名称限定为 `Handy Android/Selected-v1`。这一名称不符合普通连接可接受的字符集。旧 Windows、普通共享和普通访客接收端会拒绝它，客户端不会改用普通身份重试。

只有 Windows 临时接收器已经选定某个已配对设备时才识别这个精确名称。仍使用已有签名验证、配对公钥、时效和本次授权，范围为桌面、附属输入与文件 v2。拒绝普通访客凭据冒用已保存授权，拒绝配对、剪贴板、设备名与其他信道。普通接收器临时批准一次桌面的原行为不变。

请 Apple 端评估已有身份的临时邀请是否也需要这一限制。若旧接收端无法区分普通与临时访问，建议沿用本次安全码，不扩大持久授权。请用合成身份复验主机停止临时共享、重新打开普通共享后，先前临时文件页的请求不能落到长期权限。

## 验证入口

- `tests/test_android_pc.py` 生成测试身份并连接本地回环 Windows 接收器。仅显示不申请输入，仅文件依次列出根目录、上传、列出文件和下载逐字节对照，显示与控制不接入文件。临时访问前后核对配对记录。
- `tests/test_pc_guest_approval.py` 复验访客与被指定设备的身份互斥、未选中设备及不支持通道的拒绝。保留旧访客不能使用持久权限的断言。
- `WorkspaceParityTest`、`KeyboardParityTest`、`SessionChromeParityTest` 使用离线界面，覆盖弹出与收起、换目标、短横屏、取消、过期按钮和文件撤权。
- 手动验收请使用空测试目录和无敏感内容的桌面。分别检查 Android 系统输入法、文件选择器、旋转时的焦点、读屏顺序以及 Mac 本次安全码。联调样张和报告中不保留安全码、用户文件或实际地址。

## A-060 · Windows 临时共享仅读取文字

已按 [Apple 84 的问题记录](https://github.com/CroissanTTs/handy/blob/9808d8f221327036cebe8c8af464961469b74bb5/docs/collaboration/apple-windows-controls.md)复现。完整授权的临时共享曾在桌面声明 `clipboard-text-read-v1`，在独立通道却把 `get_text` 当作越权指令拒绝。普通配对不受此项影响。

桌面已经取得输入、文件和剪贴板权限时，临时接收器只在独立签名的 `clipboard-v1` 通道上接纳无附加字段的 `{"type":"get_text"}`。沿用原先的身份签名、在场桌面、首帧、附属输入、撤销及剪贴板锁内复核。混入文件时拒绝，不枚举文件，无旧版 `get` 回退。此项未给 Android 指定身份标记增加任何权限。

- `tests/test_temporary_share.py -k temporary_text` 用模拟剪贴板测两种临时授权，覆盖读回原文、混入文件、越界参数、撤权、仅查看、未授权及通道隔离。
- `tests/test_pc_clipboard_styled.py` 复查锁内撤权、无输入、换屏、旧读通道及聊天文字中包含的空白。接收器重启仍分别核对两种普通登录。

## Apple 84 复测 · W-060

在 `9808d8f` 测试副本单独应用 [Apple 84 测试补丁](../../patches/apple-84-interop.patch)，先用 `git apply --check` 检查。只涉及两个 Python 入口和两份测试，不改 Apple 产品。补丁固定 Windows RC 27 的 `7c6b4068b441bd0a94939c9a1edeee53ce788141` 和同一提交中的 Android RC 21。

1. 使用 `python3 -IB scripts/check-apple-windows.py --rc15 --rc15-27 --sessions-only clipboard`。普通与完整临时授权应分别读回合成文字，临时桌面保持可控并通过独立通道写入。用 `--rc15-25` 与 `--rc15-26` 各对照一次。前者不打开读取通道，后者仍须复现临时授权拒读，三者均禁止回退到 `get`。
2. 同一 Windows 版本分别使用 `--sessions-only handoff`、`--sessions-only motion --release-motion`、`--sessions-only video --release-motion`。请分开记录解码取帧与真正的屏幕呈现。
3. Android 用 `scripts/check-android-mac-lock.py` 和已核对的本地 provider，指定 `--rc21 --covers`。请另核对本次核对安全码与指定身份的适用范围。

本机用 Python 模拟控制端驱动 Apple 的主机侧 `exercise_guest` 断言，RC 25、26、27 三版分别通过，保留旧版拒绝行为。补丁正反应用、固定源码、Java 编译、23 组参数选择和 14 组无效组合拒绝已核对。Swift 客户端仍待 Mac 执行。

## 历史对照 · Apple 82

Apple 82 的 `b06b5ac` 测试副本先应用 W-059 的 `patches/apple-82-interop.patch`，再应用增量 `patches/apple-82-visit-interop.patch`。两份补丁都只修改 Apple 的测试脚本。固定历史版本 `95f8cc69ce78d9e7f33863a605e3527365f3cb59` 用于 Android RC 21 及 Windows RC 27 预检，尚未修复 A-060。RC 21 的 20 个 Android 传输类中有 3 个文件变化，独立校验本次补丁与构建，保留 RC 19 和 RC 20 的一致性断言。Apple 84 无需应用这两份旧补丁。

- Windows 脚本 `scripts/check-apple-windows.py` 分别使用 `--rc15 --rc15-27 --sessions-only handoff`、`--rc15 --rc15-27 --sessions-only motion --release-motion`、`--rc15 --rc15-27 --sessions-only video --release-motion`。
- Android 脚本 `scripts/check-android-mac-lock.py` 沿用已核对的本地 provider，追加 `--rc21 --covers`。

Windows 已验证补丁应用、回退、重新应用、固定源码、Java 编译和参数选择，包含 20 组允许与 13 组拒绝。Apple 主机上的合成会话和临时访问需要另外验证。
