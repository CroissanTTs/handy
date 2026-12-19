# 组合操作与语音输入

## 在当前设备上运行

Windows 和 Android 的「快捷操作」提供[点选键盘](release-0.15.0-rc.15.md)。例如在 Mac 布局点 Cmd、空格，可以把这组按键存成一个按钮。选中后再次点按可以取消，选另一个普通键会替换主键。快捷按钮保存在当前控制端，不会修改实体键盘设置。

Windows 在桌面的「快捷操作」里打开「组合操作」。Android 从 0.13 起在右上角展开「快捷键」，键盘上方也能横向滑到收藏。Mac 和 iPad 在当前连接的操作面板选择「组合」。收藏保存在本机。运行前先核对窗口里的目标电脑、接收权限和输入焦点，避免把密码等敏感信息保存在收藏中。

每行写一个步骤，也可以在界面里逐步添加。下面的示例会在当前输入框中选中全部内容，稍等片刻，再输入两行文字。示例会替换选中的文字，请在空白测试文档中试用。

~~~text
按键 CTRL+A
等待 200
文字 第一行
按键 ENTER
文字 第二行
~~~

若用 Android 控制 Mac，请将第一行改成「按键 CMD+A」。其他端的映射见下表。中文指令也可以写成 key、wait、text，英文不区分大小写。指令和参数之间用一个普通空格隔开，文字参数保留其余空格。按键用 + 连接，修饰键在前，不要在 + 两侧加空格。反斜杠和引号可以直接作为文字输入，换行请另加 ENTER 步骤。

## 选择正确的修饰键

| 控制端和目标 | CTRL | CONTROL | CMD、COMMAND、WIN、META | ALT、OPTION |
| --- | --- | --- | --- | --- |
| 任意端控制 Windows | Ctrl | Ctrl | Windows 徽标键 | Alt |
| Windows 控制 Mac，勾选 Ctrl 映射 | Command | Control | Command | Option |
| Windows 控制 Mac，取消 Ctrl 映射 | Control | Control | Command | Option |
| Mac 或 iPad 控制 Mac | Command | Control | Command | Option |
| Android 控制 Mac | Control | Control | Command | Option |

手写组合和原有收藏中的 CTRL 仍遵循上表。Windows 连接 Mac 时默认开启 Ctrl 映射，组合面板可单独取消。Windows 点选键盘新建的左 Control 写作 CONTROL，左 Cmd 写作 CMD。两端可以用 RCTRL、RSHIFT、RALT、RWIN 指定右侧，对应的 Mac 名称还有 ROPTION 和 RCMD。Android 的 Mac 常用按钮和独立收藏默认用 Cmd 复制、粘贴和保存。需要明确发送 Mac 的 Command 时写 CMD+C，需要真正的 Control 时写 CONTROL+C，同时使用两者可写 CONTROL+CMD+S。映射之后不能有重复的键。

支持字母 A–Z、数字 0–9、F1–F12、SHIFT、表中修饰键、LEFT、UP、RIGHT、DOWN、ENTER、ESC、TAB、SPACE、BACKSPACE、DELETE、HOME、END、PAGEUP 和 PAGEDOWN。在 Windows RC 19 中，连接支持完整键表的 Mac 时，INSERT 对应 Help。旧版 Mac 不支持这个位置，含此键的组合会在第一步之前停止。Apple 的「纯文字输入」模式仅接受文字和等待。仅显示模式不能运行组合。

Windows RC 19 的点选键盘已区分主键区和小键盘。例如「按键 NUM1」和「按键 1」代表不同位置。「按键 NUMPLUS」代表小键盘加号。另有 NUM0 至 NUM9、NUMDIV、NUMMUL、NUMMINUS、NUMDOT、NUMENTER 和 NUMLOCK。用「按键 CONTROL+NUM1」可明确指定 Control。用 Mac 布局新建的 HELP、CLEAR、F13、F14、F15 只在 Mac 目标上运行，避免在 Windows 意外触发截屏或锁定键。小键盘位置的传输取决于[接收端键表](release-0.15.0-rc.19.md)，其他平台的已发布版本未必能导入这些名称。

## 限制与停止

- 每组最多 100 步，每步组合键最多 5 个，按下后逆序释放。每组手动等待最多合计 60,000 毫秒。相邻输入步骤留出约 32 毫秒发送间隔。Android 在等待步骤后也保留间隔。网络、系统调度和目标应用响应时间还会影响实际耗时。
- 每组文字合计最多 16 KiB，按 UTF-8 编码计算。单次输入的 JSON 正文连同字段名和转义字符最多 32,768 字节。5 字节传输头另计。Windows 与 Apple 使用各自的发送编码器校验，Android 按本端发送规则预先计数。引号、反斜杠和制表符可能增加长度。单条消息过大时可拆成多个文字步骤，整组总量仍须符合限制。
- 文字不能为空，也不能含不支持的控制字符。允许制表符，语音确认的文本还可包含换行。Android 的 JSON 编码器对制表符和换行各使用 6 字节，Windows 使用 2 字节，Apple 按当前系统的 JSON 编码器处理，部分系统还会转义普通斜杠。
- 运行前会检查整组操作。点击「停止」、失去输入权限或切换连接后不会继续发送剩余步骤。已经送达目标电脑的文字与操作不能撤回。收藏最多 48 组，名称最多 40 个字符，含表情时可用长度因平台而异。

## 语音确认

安卓 0.13 已并入同一个 APK。语音与改写可分别配置，详见[安卓语音输入](speech-013.md)。

在支持离线语音的版本中，主动开始录音并在识别后检查或编辑草稿。点击「确认发送」才会把文字发往当前连接。若文字过长，请在原窗口内分段发送。切换设备或窗口前先结束操作，失焦时录音、识别或草稿可能被清除。
