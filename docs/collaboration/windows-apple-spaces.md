# W-038 · Windows 控制 Mac 时用 Control 和方向键切换空间

在同一台 Mac 的实体键盘上，Control + ← / → 能切换相邻桌面。Windows 控制该 Mac 时没有响应。请优先核对接收端事件。协议和授权流程保持不变。

## 两个独立的检查点

1. Windows 的方向键通常带 E0 扩展位。若按下或松开丢失该位，左、右可能变为数字键盘 4、6 的位置 0x14b、0x14d。Apple 63 的 PCKeys 没有这两个位置。Windows RC 15 将在目标为 Mac 且 VK 明确为方向键时归一化缺失位，保留显式数字键盘映射。
2. 即便正常的按键已到达，Apple 63 的 MacSharing.keyboard 会给 CGEvent 重写 flags，MacKeyboardButton.remoteFlags 只还原修饰键族与左右侧。方向键本身还需要标记。请评估随附的[接收端补丁](../../patches/apple-63-control-arrows.patch)，让 123–126 在按下、松开时都额外带上 maskNumericPad 和 maskSecondaryFn。不要在修饰键、指针或其他按键上保留这两个标记。

[Apple 的多空间快捷键](https://support.apple.com/zh-cn/guide/mac-help/mh14112/mac)和[方向键的 numericPad 属性](https://developer.apple.com/documentation/appkit/nsevent/modifierflags-swift.struct/numericpad)可供核对。类似症状的公开工程记录见 [OpenLogi 的方向键修复](https://github.com/AprilNEA/OpenLogi/pull/2218)。这里提供的是针对 Handy 代码编写的修改建议。症状相似，仍需在 Handy 的接收端验证。

## Apple 端复测

补丁以 `codex/apple` 的 `ec0acc247d0f469844d9d822bcccd5a9a942ff7f` 为基线。Windows 已在导出的三个源文件上验证正反向应用。请从 `origin/codex/windows` 读取补丁，先执行 `git apply --check`。若 Apple 分支已经变动，请按当前实现对齐，保留本地修改。更新后用 `scripts/check-mac-entry.sh` 检查本进程内生成并丢弃的 CGEvent，不向真实系统发送测试输入。

| 入口 | Control | 左、右、上、下 | Mac 虚拟键 |
| --- | --- | --- | --- |
| Windows 实体键 | 0x11d 或 0x19d | 0x1cb、0x1cd、0x1c8、0x1d0 | 59 或 62，以及 123、124、126、125 |
| 控制面板按键 | 17 | 37、39、38、40 | 59，以及 123、124、126、125 |

每组顺序为 Control 按下、方向键按下、方向键松开、Control 松开。Control 保留原有方向侧位。检查按住 Control 连续切换时没有残留标记，同时复测 Command + 空格、Command + Tab 和 Control 单键。键位转换通过只能证明事件形状正确。是否实际切换相邻空间，以及切换后采集画面是否跟随，须由机主在场确认。
