# Handy Windows 0.15.0 RC 19

将 `Handy-Windows-0.15.0-rc.19.zip` 完整解压到新目录，保留 `_internal`、`Sunshine` 和 `voice`。打开 `Handy.exe`。Android 仍为 `Handy-Android-0.15.0-rc.8.apk`，无需更新手机。

## 先试小键盘

用 Windows 连接 Mac，选择「显示与控制」并点击空白文档。打开 Num Lock，在小键盘依次输入 `12.3+4-5*6/7`，最后按小键盘回车。再关闭 Num Lock，试试 4、6、7、1 的方向和行首行尾功能。使用数字区上下左右时，带 Control 的快捷键仍取决于 Mac 上的系统设置。

- 「键盘 → 自定义物理键位（左 / 右）…」可以单独设置小键盘位置。已有自定义设置优先于 Num Lock 关闭时的导航。默认仍是 Win 对应 ⌘、Ctrl 对应 Control、Alt 对应 Option，分左右。
- 在「快捷操作」新建快捷键，可以分别点选主键区和小键盘的数字、斜杠和回车。按键名称见[组合操作](combo-012.md)。新建按钮不会修改实体键盘映射。Mac 的 Help、Clear 和 F13–F15 按钮保留 Mac 键名，连接 Windows 时会禁用，避免意外触发截屏或锁定。
- 沿用[版本切换确认](release-0.15.0-rc.18.md)。打开不同版本时默认选中「关闭旧版并打开新版」。按 Esc 可保留原来的连接。确认切换会中断已有连接和传输。再次启动同一版本会唤回窗口。

## 现在能用到哪一步

| 控制方向 | 键盘行为 |
| --- | --- |
| Windows RC 19 → Mac 构建 64、65 等旧版 | 已支持的 82 个位置仍按原协议发送。小键盘 Enter 保持独立。普通数字、小数点和运算符按文字输入，不读写剪贴板。按住修饰键时尝试主键区的等效组合。对区分小键盘、需要持续按住或使用不同符号布局的应用，结果可能不同。 |
| Windows RC 19 → 带 `keyboard-104-v1` 的 Mac | 按照 104 键表发送，主键区和数字区可分别按住、松开和重映射。此功能需要 Mac 合入并验证配套补丁。 |
| Mac → Windows RC 19 | Windows 已支持接收完整键表。Mac 构建 64 和 65 的发送端仍缺 22 个位置。安装实现新键表的 Mac 版后，使用「持续按键直通」验证实体位置。普通打字时仍可用本机输入法。小键盘数字和导航取决于 Windows 端的 Num Lock 状态。 |
| Windows → Windows | 保留实体扫描码。主键区和小键盘可独立指定。 |

旧版 Mac 缺少的 22 个位置中，15 个有上述兼容输入。其余 7 个是 Num Lock、Caps Lock、Insert、菜单、Print Screen、Scroll Lock 和 Pause。可先改映到已支持的按键。含不支持目标的快捷操作会整组停止，避免只执行前半段。

## 两套键盘的差异

以下是 Handy 的位置约定。实际动作由操作系统和目标应用决定。

| PC 位置 | 新 Mac 对应位置 |
| --- | --- |
| 小键盘 0–9、.、/、*、-、+、Enter | 数字区各自对应的位置 |
| Num Lock | 数字区 Clear。在 Mac 上按 Clear 直通 Windows 时对应 Num Lock。 |
| Insert、菜单 | Help、菜单。有些 Mac 键盘没有相应的实体键。 |
| Print Screen、Scroll Lock、Pause | F13、F14、F15。不会自动替换成 macOS 截图或其他系统操作。 |
| Caps Lock | 接收端在当前远程键盘内对字母应用大写状态，不切换 Mac 本机的全局输入状态。Mac 本地组词模式下默认由本机处理。 |

Windows 的 Ctrl + Alt + Home 用来释放控制。Ctrl + Alt + Delete、被本机截获的系统快捷键、厂商 Fn 层、媒体键以及 ISO、JIS 额外按键不在这次完整键表保证范围内。可优先使用点选快捷键来避开本机占用的按键。

## Mac 端对接与检查

[104 键表](protocol/pc-physical-keys-v2.json)包含[原 82 键表](protocol/pc-physical-keys-v1.json)的所有位置。新能力只在已有键鼠授权时使用，不改变授权和剪贴板设置。配套[Apple 构建 64 补丁](../patches/apple-64-keyboard-104.patch)以 `e2fa5c1b` 为基线，也已在构建 65 的 `7792021` 上检查过补丁应用，可与[启动确认补丁](../patches/apple-64-launch-handoff.patch)分别合入。Windows 包没有替换 Mac 应用。

1. 在 Apple 分支检查补丁，运行 `swift test --package-path ipad` 和 `scripts/check-mac-entry.sh`，构建 Mac 应用。核对仅显示会话没有新增键鼠权限。
2. 分别从两端测试主键区和小键盘同时按下数字 1、斜杠和 Enter，再测试小数点、四则运算、Clear、左右修饰键和方向键。用按键事件确认位置，文档中的相同字符无法区分两种按键。
3. 检查本地中文组词、持续按键直通、改键、快捷操作、窗口失焦和断开释放。用 Mac 原有构建复测兼容输入，保留新旧版本之间的互通性。

对照资料可查阅 [Windows 键盘输入与扫描码](https://learn.microsoft.com/en-us/windows/win32/inputdev/about-keyboard-input)和 [MDN 各平台键位表](https://developer.mozilla.org/en-US/docs/Web/API/UI_Events/Keyboard_event_code_values)。
