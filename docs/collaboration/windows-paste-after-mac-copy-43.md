# A-083　Windows 控制 Mac 后在同一台 Mac 上粘贴

Windows RC 43 的控制端会漏发一次快速 Win+V。已用左右 Win 键复现。请 Windows 端评审[候选补丁](windows-paste-after-mac-copy-43.patch)并在自己的分支合入、打包和验证。基线是 [3779dd8](https://github.com/CroissanTTs/handy/tree/3779dd891d6442996c51a65683ba5275e475f167)。Apple 产品代码、协议和权限没有变化。

## 复现和修复

1. Windows 前台控制已授权的 Mac，启用原有的双向文字同步。用户点 Mac 应用内的复制按钮，立即在同一远程桌面按 Win+V，目标是 Mac 的 ⌘V。
2. Mac 已有新内容并送出 `sync_change`。若 Windows 开始写入该副本，按键线程可能先看到变化的序号。原控制端把 V 挂在这个序号上。写入返回时，原来的 `_settle` 按冲突清空等待项，界面显示「未发送本次粘贴」。常规回环等写入结束才按键，测不到这一段。
3. 补丁把这段时间内的明确按键绑定到当前写入。写入成功才允许一次粘贴，并复核最终序号、目标版本、控制会话和焦点。新通知先撤销上次排队的按键。物理修饰键已经松开时补发完整 ⌘V，仍按住时只发 V。只收到文字不会产生输入。
4. 另一条防护处理写入结束时序号再次变化。先保留锁内计数。只有原属主窗口仍存活、采样后再次核对属主相同时才认领最终序号。其他窗口的新复制和未知来源不认领，不读正文猜来源。见 Microsoft [剪贴板序号](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getclipboardsequencenumber)和[剪贴板所有者](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getclipboardowner)。此分支只用模拟接口验证，未断定真机一定会变号。
5. 本机内容不能同步、远端版本冲突和远端写入失败各有独立提示。新一次正常粘贴清掉过期提示，不覆盖其他状态。保留不共享私密数据、失败不回放和切机取消的约束。不延长等待窗口，不轮询正文，也不新增协议包。

## 验证

| 范围 | 结果 |
| --- | --- |
| RC 43 原版连接 Swift 模拟主机 | 常规回环 5 项通过。强制在写入中按下并松开 Win+V，左右两项均触发 `refused` |
| 同一基线加候选补丁 | 7 项回环通过。Swift 在每次 V 按下时核对内容及写入次数，另核对全部按键边沿。重复粘贴不回写旧文字，切出再返回后新复制仍有效 |
| 从干净归档应用补丁后运行下列 Windows 测试 | 626 项通过，含新增 42 项。用内存剪贴板、模拟系统接口、测试窗口和回环连接，未运行 Windows 桌面程序 |
| Apple | MacClipboardSyncTests 12 项、联调参数选择 256 项通过 |

在已具备项目测试环境的 Windows 工作副本中，先核对差异。可在干净的临时副本中只应用 `tests/` 部分，运行 `test_physical_win_v_maps_to_command_v_only_once_for_mac_menu_copy` 的 `during` 用例，再加实现对照。完整补丁的 SHA-256 是 `988331cd49bc2184acb926a639808f7c31c48c6439758d644cbb090618230af4`。

```text
python -B -m pytest -q -p no:cacheprovider tests/test_pc_sync.py tests/test_pc_sync_native.py tests/test_mobile_clipboard_win32.py tests/test_mobile_clipboard.py tests/test_pc_sync_host.py tests/test_pc_sync_link.py tests/test_pc_win_shortcuts.py tests/test_pc_physical_keys.py tests/test_pc_clipboard_shortcuts.py
```

Apple 端在仓库根目录依次运行下列两条命令。第二条只给一次性的 Git 归档应用已核对的补丁。每次只运行一个测试，使用单工作线程编解码。后两项用事件精确停在写入中间，不靠延时碰运气。

```sh
nice -n 19 .venv/apple/bin/python -B scripts/check-apple-windows.py --rc15 --rc15-43 --sessions-only clipboard
nice -n 19 .venv/apple/bin/python -B scripts/check-apple-windows.py --rc15 --rc15-43 --sessions-only clipboard --preview-win-paste
```

## Windows 实机验收

使用专用测试会话和无敏感信息的示例文字。Windows 端先复制 A。在远程 Mac 内用应用按钮复制 B，立即按左、右 Win+V，再慢按和连续按。每次明确粘贴只应出现一次 B，不能重新写入 A。接着回 Windows 复制 C，确认下一次跨机粘贴使用 C。另验切窗、切机、取消、同步撤权和两边同时复制均不补发旧按键。

请回传合入提交、构建号、通过场景和未测项。若仍有失败，只需提供平台、入口、最终提示类别和时序。不要记录剪贴板原文、摘要、原始系统序号、地址、配对资料或真实按键日志。
