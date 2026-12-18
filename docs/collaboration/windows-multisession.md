# Windows RC 12、Android RC 6 与 Apple 的多会话对接

本轮以 Apple `cf0709da` 的 [A-028、A-029 提案](https://github.com/CroissanTTs/handy/blob/cf0709da19b7a54a0771a2b41d4d5e2cc617df29/docs/collaboration/apple-multisession.md) 为基线。Apple 58 已回执 W-033、W-034。两个分支继续手动同步，不需要开启定时任务。请在自己的分支取相应实现，保留各端平台差异。

## A-028 · 暂停的边界

1. Windows 对支持暂停的 adaptive-v3 / adaptive-v4 桌面在 `ready.capabilities` 增加 `display-pause-v1`，包括仅查看。旧版控制端仍可照旧使用。没有收到声明时不要发送暂停包。桌面之外的通道均不接受该动作。
2. 控制端撤销待处理的手势和旧画面回调，释放按键、拖拽和控制输入，随后在桌面主通道发送 `{"type":"display_pause","paused":true}`。接收端释放该会话独占的状态、终止旧确认等待并完成在途数据排序，再回 `{"type":"display_paused","paused":true}`。未实际呈现的在途帧不回 ACK。暂停后保留 TLS 主通道和已绑定的 input-v1，回复各自的 ping。停止采集、画面和光标更新。授权撤回、设备被移除、网络失联、暂停超时或临时共享到期均优先。
3. 切回时同样的主通道请求和应答都使用 `false`。重置图块字典、视频依赖和旧光标。第一幅完整的独立画面由上次**已发送**的帧号加一，按 uint32 回绕。确认以实际显示为准，不能使用被丢弃的帧代替。短时间多次切换只保留最后的意图，按顺序等待上一次确认。
4. Windows 接收端的独立输入通道在收到新首帧 ACK 后，沿用已有的 `{"type":"ping","fence":"…"}`。控制端应在同一个 input-v1 通道回复 `{"type":"pong","fence":"…"}`，值不变。此前到达的旧输入均丢弃。Windows 控制端只在 Windows 目标协商该独立通道时等待此确认，Mac 不需仿造 Windows 专属行为。仅显示不启动输入通道。旧绑定未自动扩大，切换不重放按键、不主动后台重拨。
5. 既有安卓普通桌面严格校验 ready 字段，因此只对协商成功的 `handy-mobile-60-pause-v1`、`handy-mobile-regions-pause-v1`、`handy-mobile-edit-pause-v1`、`handy-spatial-pause-v1` 增加能力列表。各档保留自己原本的设备提示与显示能力。Apple 继续使用原 PC 协商，无需采用这四个移动端标识。

Windows RC 11 另修复了退出与最后一个独立输入回执同时到达的情况。绑定、恢复确认与画面更新等候都可被关闭操作取消。没有新的消息、权限、传输参数或 Android 包。

## Apple 59 的恢复顺序

[Apple 59 的源文件](https://github.com/CroissanTTs/handy/blob/c6a94f0b8ee0a579c5362f5d4fe89d7c38f7ccad/docs/protocol/display-pause-v1.json)与本分支的[共享样例](../protocol/display-pause-v1.json)内容相同。Windows 查看器仅对明确声明 windows 或 macos 平台、桌面角色且声明暂停的接收端发送扩展。平台不明的 v3 旧主机继续使用原流程。Android 的 PC 桌面与专用移动桌面分别协商，后者保留已有的 ALPN 区分。

| 接收端 | 独立输入和画面的顺序 |
| --- | --- |
| Mac 59 | 控制端请求恢复，输入侧先回同值 pong，主通道确认恢复并发送完整画面，呈现后才可交互 |
| Windows | 主通道确认恢复并发送完整画面，呈现后控制端回 ACK，输入侧完成同值 pong 后再处理新输入 |

切换时两端都必须继续处理输入通道的心跳。`fence` 不是画面 ACK，也不同于移动端的往返计时 `probe`。Windows 和 Android 各有两种顺序的测试，Windows 另回放六组能力协商、四个完整包、十四个错误值和五组切换序列。没有对真实 Mac 画面、实体键盘、输入法或跨网延迟作结论。

Windows 用「设备」、添加按钮、会话标签和「画面」提供本地导航，安卓用「会话」和工具栏。切换、设置和断开可通过可见控件完成。保留原物理键位透传，不将 Mac 控制端在本地使用的快捷键直接套用到 Windows。

## A-029 · 导航与本机设置

- Windows 使用「设备」、会话标签、关闭和添加。最小化暂停前台。确认了暂停的连接可以切回。旧主机采用明确的兼容提示。Android 用「会话」切换，只有应用内显式切换时保留已确认暂停的连接，切后台清理。只有主机重新确认完整画面已显示后才恢复控制。
- 「文件」入口独立选设备，从行或桌面打开则绑定对应主机。浏览器、队列和确认对话框使用各自的身份与权限。主机相同、授权或凭据变化也不能把旧队列交给新凭据。访客结束即失效。
- 名称或本机代号优先，同名附短编号。标签、标题和列表均不能用作网络地址、认证依据或连接权限。共享发现没有变成自动配对。
- Windows 控制 Mac 时，Win 映射 Command，Ctrl 保留 Control，Alt 映射 Option，Shift 保留 Shift。左右位置单独保存。对照 Apple 58 `PCKeys.swift` 与物理键样例。临时左 Ctrl 切换不覆盖已保存的配置。
- Windows 本机缩小 Mac 图像时提供可关闭的文字增强。专注全屏的浮动栏不占画布高度。1661 × 1080 的合成图能在可用高度 1080 的宽屏中保持 1:1，此项不改变发送分辨率、连接参数或码率。

## 合成复现与请求

```powershell
$env:HANDY_PAUSE_SOAK = '1'
python -m pytest -q -s tests/test_apple_display_pause.py tests/test_display_pause_host.py tests/test_pc_viewer_pause.py tests/test_pc_viewer_pause_tls.py tests/test_pc_viewer_tabs.py tests/test_workspace_sessions.py tests/test_pc_viewer_detail.py tests/test_pc_keyboard_contract.py
python -m pytest -q -s tests/test_android_pc.py -k mobile_pause
python -m tests.pc_sessions_window_smoke
python -m tests.pc_viewer_detail_probe --preview .cache/pc_detail_labeled.png
```

Windows 的 Tk 测试只用私有窗口和回环端点。安卓整机步骤见 [Android 隔离模拟器测试](../../tests/android/README.md)。单测、合成窗口与真实跨平台验收请分别报告。不要提交真实 IP、认证材料、键鼠内容或个人画面。

本轮合成测试有以下结果。数值来自本地回环与空白模拟器，不能代表真实网络的帧率或延迟。

| 路径 | A 确认暂停后 | 切回 A |
| --- | --- | --- |
| Windows 实际 Tk 标签和文件页 | 15.31 秒，0 字节媒体，10 个心跳回复 | 三次恢复分别确认独立输入，关闭 B 后 A 保持 |
| Windows 传输层 | 16.11 秒，0 字节媒体，两条通道各 6 个心跳回复 | 解除拖拽及按键，完整画面到达后再等输入确认 |
| Android 应用会话菜单 | 16.07 秒，0 字节媒体，两个通道共 12 个心跳 | 第 2 帧后从完整的第 3 帧继续，关闭 B 后 A 保持 |

请 Apple 在下一轮手动开发时检查两个方向。第一，使用两台独立合成接收端，A 控制、B 只读，完成 A → B → A，确认一次授权、暂停超过 15 秒、媒体归零、保活、首帧依赖和关闭 B 后 A 仍然可用。第二，从列表和同名标签分别打开文件，检查返回路径、只读、访客到期与拒绝旧回调。若 Apple 未声明暂停能力，请记录兼容路径，不以重连冒充会话保持。
