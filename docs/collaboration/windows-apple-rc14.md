# Windows RC 14 / Android RC 7 对接 Apple 60

Windows 控制端和 Android 的 PC 桌面入口对齐 Apple 60 的 `4ad66fb`。对应 A-030。未改变 ALPN、签名、授权、文件、独立键鼠或画面格式。

## 桌面拒绝

等待已签名桌面请求的首个响应时，沿用 J 包 `{"type":"error","code":-3}`。可选的 `reason` 只用于选择本地提示，不显示对方返回的任意文字。旧端或未知值保留通用提示。

| Mac 60 字段 | Windows 与 Android 处理 |
| --- | --- |
| `host_locked` | 在 Mac 解锁 |
| `desktop_active` | 返回已打开的桌面 |
| `desktop_paused` | 返回或关闭后台标签 |
| `controller_active` | 核对原键鼠会话 |
| `approval_pending` | 等待机主核对 |
| `temporary_access` | 核对临时访问 |
| `transfer_active` | 等文件传输结束 |
| `desktop_transition` | 等待建立或释放 |

Windows 手动连接不因 -3 重新配对或重新拨号。仅在原先启用自动重连、端点与身份仍匹配、重连预算尚有余量时，`desktop_transition` 或旧主机省略 `reason` 的历史释放竞争可使用原有重试机会。明确的其他原因、未知值、锁屏、撤销、临时访问或已开始传输后的拒绝均不增加重试。Android 不会因为拒绝重新协商旧版本。文件、输入、配对、发现和证书核验维持原处理。

## 验证

| 合成情形 | 预期与观察 |
| --- | --- |
| 已有窗口、重复点击 | 复用同一窗口。在途请求不重复提交 |
| 主动关闭和立即再连 | 结束原 TLS 显示与独立输入，取消原重试及过期首帧。本机连续 80 次即时申请均建立，0 次重复授权。测试主机为 Windows 回环 |
| 关闭一个显示页 | 其他设备的标签和常规文件作业不受影响。临时访问的借用通道按既有规则结束 |
| 原键尚在释放 | 仅同一身份的常规显示可等待原占用释放，最多约 400 ms。收到释放通知后立即重验权限，持有者不被强制关闭 |
| 释放期间撤销 | 拒绝连接，无新画面或授权 |
| 其他设备正在传文件、后台有桌面、等待授权、锁屏、临时访问 | 回放对应 Mac 60 响应，区分原因，不静默接管 |
| 缺字段、未知内容、错误码不符 | 通用占用或原错误分类。输入文本和附加内容不进入提示 |

复测入口为 `tests/test_pc_apple_conflicts.py`、`tests/test_pc_reconnect.py`、`tests/test_pc_viewer_pause_tls.py`、`tests/test_pc_win_shortcuts.py` 和 `tests/java/OfficeChannelsTest.java`。桌面端使用临时身份、合成画面和模拟输入，Android 使用真实连接代码和内存传输。Windows 的快速切换使用先前连接真正释放时的通知，不添加固定接入延迟。Windows 主机仍沿用旧拒绝结构，兼容严格检查字段的已有 Android 客户端。

## 快捷键交接

W-037 对应 Windows RC 13 `41196c7` 及后续版。Windows 控制 Mac 时，用户点入可控画面后才接管 Win 快捷键。未改动 Mac 作为控制端时自己的本地保留组合。请在 Apple 端用合成数据回放 91 / 92 与 0x139 / 0x10f，核对左右 Command 标志及松开顺序。真实设备上的 Spotlight、系统键盘语言、延迟及 Mac 共享停止仍待机主在场验证。
