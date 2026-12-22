# Windows RC 33 · A-067 双向剪贴板

本轮以 [Apple A-067 与 W-071 回执](https://github.com/CroissanTTs/handy/blob/369f642/docs/collaboration/apple-windows-controls.md)为准。Windows 可以作为控制端或接收端。Android RC 36 的短文字写入与移动端专用同步不变。此处的 Mac 兼容测试使用合成接收端声明 Mac 能力，未运行 macOS 客户端。

## 旧版本

[7136483](https://github.com/CroissanTTs/handy/commit/71364838631e0af13cfa1a422ba46152e693df16) 修复已确认的文字在连续粘贴时被重复发送。按桌面保存最后一次成功发送、取回或接到原生复制指令时的本机序号。主动再复制相同文字仍视为新动作。收到纯文字时在系统剪贴板锁内取写入后的序号。旧 Mac 不能确认新选区时，继续转发 Mac 的原生复制和粘贴，不轮询远端。菜单里的手动交换仍然有效。

## 可选通道

- 常规 `adaptive-v4` 桌面确认首帧、绑定输入且双方允许同步后，控制端可打开独立 `clipboard-sync-v1` 连接。Windows 主机沿用现有权限组合，剪贴板依赖画面、控制和文件授权。Mac 主机依自己的许可决定是否声明这项能力。授权、信任、主桌面及当前输入代次都必须有效。只显示、仅控制器、临时授权、受限来访和模拟接收器默认不开放。
- TLS 使用 `handy-pc-v4`。沿用 `pc_auth`，把 `codec` 设为 `clipboard-sync-v1`，`session` 填主桌面 hello 的 nonce。独立通道有自己的 hello。每个主桌面只有一个活动同步通道，重复请求不替换仍活跃的前一个。已断开的旧通道即使仍在等系统返回，也不能再发布内容。
- 长度与 J 标记之外的 JSON 原始正文上限 32768 字节。UUID 使用带连字符的标准格式，比较时忽略大小写。仅传非空、无 NUL、UTF-8 不超过 16384 字节的纯文字。超长、混合、文件、图片、保密、临时及自动生成内容不自动上传。观察系统变更计数，稳定后再核对写入、读取和回执。传输旧序号前不查正文。
- 主机发送 `sync_ready(rev)`，双方各自记下当前计数。之后主机发 `sync_change(rev[, text])`。控制端只有新复制时才发 `sync_put(id, base, text)`，在途至多一笔，只保留更新的序号。主机用 `sync_result(id, rev, result)` 确认。收到已过时的 base 或系统剪贴板刚刚变化时，先发布尚未发出的版本变化，再回 `conflict`。写入失败回 `failed`，成功才回 `ok` 和新版本。
- 系统菜单复制与键盘复制都只在新变更后写一次，不用内容摘要，也不比较两台机器的时间。接收方记录自己写出的系统计数，不转发回去。两边同时复制各保留自己的新内容。旧请求失败不补发，之后独立的新复制仍可提交。
- 按下粘贴时，有新文字在途才等待它的确认。一个待确认写入只保留一次明确的粘贴意图。重新点击、切换窗口、切机、锁定、暂停、撤权或关闭会取消未发出的按键。没有用户动作不会自动输入。新通道故障不换通道重发。手动文本和文件仍用原协议。
- 离开已激活画布时只记录当前序号，不读取内容。回到同一桌面、同一代输入时重新建立基线，其他应用里新复制的纯文字只在主动按粘贴后发送一次。即使按键早于同步通道就绪，也必须等同一请求写入成功。切机、暂停、权限变化或再次复制不会继承原按键。旧接收端仍走原来的快捷粘贴路径。
- 输入通道写入释放时机按实际写入及复核完成计算。客户端已收到确认、服务端仍在等待网络写完时，下一次写入不会被误判为忙。原生写入期间的并发请求仍被拒绝。

## 可复现的验证

在仓库根目录使用带项目测试依赖的 Python 运行下列两组测试。第一组为内存状态、私有 Win32 适配及两端临时 TLS。第二组覆盖旧版、短文字、权限和焦点。测试不接入真实桌面、网络对端或系统剪贴板。

```powershell
python -m pytest -q tests/test_pc_sync.py tests/test_pc_sync_native.py tests/test_pc_sync_host.py tests/test_pc_sync_link.py
python -m pytest -q tests/test_pc_clipboard_shortcuts.py tests/test_pc_clipboard_styled.py tests/test_pc_input_clipboard.py tests/test_pc_multi_windows.py tests/test_pc_permissions.py tests/test_temporary_share.py
```

关键序列为 A 复制甲，B 连贴两次，B 在应用菜单复制乙，A 和 B 各贴乙，A 再主动复制甲。另覆盖等待回执时更换输入框、权限变化、交叉复制、旧连接堵塞时切回、同一修饰键连续粘贴、拒绝重复连接及错误信道。全程仅验证模拟系统输入队列和合成数据。系统级应用兼容性、跨机体验与实际网络仍需另测。
