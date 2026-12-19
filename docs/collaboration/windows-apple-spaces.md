# W-038 · Windows 控制 Mac 时用 Control 和方向键切换空间

## 复现和判断

Windows RC 15 控制 Mac 构建 63 或更早版本。Mac 本机能用 Control + ← / → 切换相邻桌面。远程先点 Finder 或桌面空白处，再从同一个「键盘 → Mac 快捷键」菜单操作，聚焦搜索能打开，左侧桌面和右侧桌面都没反应。实体左 Ctrl 加方向键也无效。

菜单直接调用 `Viewer.chord`，跳过实体扫描码和自定义映射。聚焦搜索成功说明这次至少有一组快捷键正常生效。Windows 的合成接收端在合并通道与独立输入通道都收到了以下完整序列，尚未在真实 Mac 上观察系统是否识别方向键。

| 菜单动作 | Windows 按下 / 松开顺序 | Apple 63 对应虚拟键 |
| --- | --- | --- |
| 聚焦搜索 | 91↓ 32↓ 32↑ 91↑ | 55↓ 49↓ 49↑ 55↑ |
| 左侧桌面 | 17↓ 37↓ 37↑ 17↑ | 59↓ 123↓ 123↑ 59↑ |
| 右侧桌面 | 17↓ 39↓ 39↑ 17↑ | 59↓ 124↓ 124↑ 59↑ |

请优先核对 Mac 接收端生成的方向键事件。沿用现有协议和授权流程。

## 两个独立的检查点

1. Windows 的方向键通常带 E0 扩展位。若按下或松开丢失该位，左、右可能变为数字键盘 4、6 的位置 0x14b、0x14d。Apple 63 的 PCKeys 没有这两个位置。Windows RC 15 已在目标为 Mac 且 VK 明确为方向键时补齐缺失位，保留显式数字键盘映射。
2. 即便正常的按键已到达，Apple 63 的 MacSharing.keyboard 会给 CGEvent 重写 flags，MacKeyboardButton.remoteFlags 只还原修饰键族与左右侧。方向键本身还需要标记。请评估随附的[接收端补丁](../../patches/apple-63-control-arrows.patch)，让 123–126 在按下、松开时都额外带上 maskNumericPad 和 maskSecondaryFn。不要在修饰键、指针或其他按键上保留这两个标记。

[Apple 的多空间快捷键](https://support.apple.com/zh-cn/guide/mac-help/mh14112/mac)和[方向键的 numericPad 属性](https://developer.apple.com/documentation/appkit/nsevent/modifierflags-swift.struct/numericpad)可供核对。[OpenLogi 的对照实测](https://github.com/AprilNEA/OpenLogi/issues/1653#issuecomment-6202376355)显示，保留显式 Control 按下和松开，给方向键补齐这两个标记后才切换了空间。Handy 也显式发送 Control 的按下和松开，修复效果需单独实测。

## Apple 端复测

补丁以 `codex/apple` 的 `ec0acc247d0f469844d9d822bcccd5a9a942ff7f` 为基线。Windows 已在导出的三个文件上验证正反向应用和 Swift 语法解析。原生编译和切换桌面仍待 Mac 验证。

1. 从 `origin/codex/windows` 提取最新版 `patches/apple-63-control-arrows.patch`，先执行 `git apply --check`。已用早期补丁或本地有新改动时，按当前源码对齐，保留本地修改。
2. 用 `bash scripts/check-mac-entry.sh` 的默认模式检查。`MacSharing.keyboard` 和检查程序共用 `MacKeyboardButton.remoteKeyEvent`。检查程序只构造和读取事件，覆盖方向键的按下、抬起、失焦释放，以及聚焦搜索和切换应用的对照。只有正式接收端调用 `post`。
3. 按 Apple 端现有流程生成新构建，回报构建号及 W-038 测试结果。实机验收时，先让 Finder 获得焦点，用菜单切到有相邻空间的一侧，再用实体左 Ctrl 加相反方向返回。分别看 Mac 屏幕与 Windows 画面。若 Mac 已切换而远端画面停留，继续检查屏幕采集。若两端均未切换，先核实运行中的构建和事件标记。

| 入口 | Control | 左、右、上、下 | Mac 虚拟键 |
| --- | --- | --- | --- |
| Windows 实体键 | 0x11d 或 0x19d | 0x1cb、0x1cd、0x1c8、0x1d0 | 59 或 62，以及 123、124、126、125 |
| 菜单或控制面板 | 17 | 37、39、38、40 | 59，以及 123、124、126、125 |

每组顺序为 Control 按下、方向键按下、方向键松开、Control 松开。Control 保留原有的左右侧标记。检查按住 Control 连续切换时没有残留标记，同时复测 Command + 空格、Command + Tab 和 Control 单键。键位转换通过只能证明事件形状正确。是否实际切换相邻空间，以及切换后采集画面是否跟随，须由机主在场确认。
