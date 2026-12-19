# Windows RC 20、Android RC 9 与 Apple 69

对照 [Apple 69](https://github.com/CroissanTTs/handy/commit/9f0b68772acc2510a6cea6883d384ebed74fb9f1) 的 A-032 第二版至 A-036。[用户操作](../release-0.15.0-rc.20.md)与[桌面交接协议](../protocol/desktop-release-v1.md)单独维护。本轮没有运行真实会话。

## 已对齐

| 请求 | Windows 与 Android 的行为 | 可复查的测试 |
| --- | --- | --- |
| A-032 第 2 版 | 接入前的 `host_locked` 显示「暂时无法接入这台 Mac」。保留错误归类，不自动重配对或提示断开其他会话。 | `test_pc_apple_connection.py`、`test_pc_apple_conflicts.py`、`OfficeChannelsTest.java` |
| A-033 | 鼠标与触控分别保存悬停和触控光标。关闭悬停时按本地坐标操作。平板的键盘、浏览缩放、侧栏分开。 | `TrackpadInputTest.java`、`LocalPointerTest.java`、`TabletUiTest.java` |
| A-034 | 主动连接、已保存身份、原证书、主桌面和实时权限全部重新核对。Windows 的原会话在双通道收到断开时退出。断开确认只能用于一次后续连接。 | `test_desktop_release_host.py`、`test_desktop_release_client.py`、`test_android_release.py` |
| A-035 | 用独立 `clipboard-v1` 传一次纯文本。固定原桌面并等待严格的写入确认，通过已有输入通道发送一次粘贴。焦点丢失、切换或确认超时不补发。 | `test_pc_clipboard_shortcuts.py`、`test_android_paste_confirmed.py` |
| A-036 | Windows 按 `reconfigure`、`display-mode`、`viewport` 协商。只显式切换，显示实际尺寸和原因。断开后恢复，保留主机本地手动更改。平板设备详情、文件入口与选择同步。 | `test_apple69_display.py`、`test_android_resolution.py`、`TabletUiTest.java` |

Windows 主机无法确认当前会话可用或输入桌面已解锁时，会拒绝签发交接凭据。在 Mac 上运行 Windows 主机的合成测试时，只在独立测试接收器中模拟该条件，保留正式程序的保护判断。测试使用短期密钥、生成的画面、内存剪贴板和模拟输入，不记录真实桌面、地址、文本或证书。

## 交给 Apple 端复核

[候选补丁](../../patches/apple-69-control-parity.patch)针对上面的 Apple 提交，在 Windows 端只核对应用和回退，未在 Xcode 编译。合入前请先核对新基线是否已有同类改动。

1. 旧 Android 的桌面签名名称是 `Handy Android`，严格解析三个字段的占用错误。新 Android 在已保存的 `adaptive-v3` 或 `adaptive-v4` 桌面使用 `Handy Android v2`，交接和辅助线路上的名称仍可为 `Handy Android`。名称只用于收窄兼容格式。绝不能从名称推导权限。补丁对旧安卓不附加 `release`，也不主动结束旧安卓的桌面。
2. 已有桌面须同时有生效的显示与输入权限。原生 v4 可明确协商 `input:false`。旧 v3 无法区分主动选仅查看与未发送控制意图，仍按主机保存权限执行，控制端在仅查看模式不发起交接。Mac 在收到配置前即可返回冲突，控制端也必须自行核对本次用途。
3. Mac 的仅键盘控制入口只在单独按下 Esc 时结束转发。Option + Esc 继续路由，保留本机 Command 组合、输入法候选和焦点释放。Windows RC 20 已在当前远程画面处理左右 Alt + Esc。

在 Apple 分支上检查补丁后，运行 Swift 包测试、Mac 入口检查和 Xcode 构建。重点复核新增的 `testAndroidDesktopCompatibilityAndViewOnlyOwnerDoNotLoseTheirSeat` 和 `testOnlyBareEscapeEndsKeyboardForwarding`。实机验收另列，需两台控制端交替连接一台已授权主机。分别核对系统保留键、后台、临时、撤权、切换设备和两侧粘贴，保留原配对。
