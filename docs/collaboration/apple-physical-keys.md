# Windows 与 Mac 之间的实体键

## Windows RC 19–20 和 Apple 构建 68–69

Windows 和原 Apple 键表共有 82 个位置。Windows RC 19 为标准 104 键新增 22 个对应位置。[完整表](../protocol/pc-physical-keys-v2.json)保持[旧表](../protocol/pc-physical-keys-v1.json)的含义，另外覆盖 15 个数字区字符、Num Lock、Caps Lock、Insert、菜单、Print Screen、Scroll Lock 和 Pause。数字区 Enter 是原有位置。

| 方向 | 当前支持 | 验证条件 |
| --- | --- | --- |
| Windows → Mac | 构建 68 起的已授权桌面可声明 `keyboard-104-v1`。64–67 仍可收兼容数字、小数点、四则运算和独立数字区回车。 | 在被控 Mac 打开验键页。切换 Num Lock 后松开按键应保持按下时的位置。 |
| Mac → Windows | Windows 接收器已用模拟输入核对 104 个位置的按下与松开。Mac 本地组词允许直接提交文本。 | 在 Mac 启用「持续按键直通」，在 Windows 打开 Num Lock 和[被控 Windows 验键页](keyboard-104-check.html#windows)。 |

Windows RC 20 将单独的 Esc 与带修饰键的 Esc 分开处理。全屏且画面获得输入焦点时，前者退出全屏，后者依照远端键位设置处理。默认左右 Alt 对应左右 Option。远端系统仍可能留用组合键。

### 不涉及真实文件的检查方法

1. 将[数字小键盘检查页](keyboard-104-check.html)下载到**被控电脑**，用浏览器直接打开，选择控制方向，点击「开始检查」。不需要网络。仅当前输入框接收事件，切出页面或按 Esc 会停止。不要输入密码或私人文字。
2. 先按主键区 1、斜杠和回车，再按小键盘的同名键。主键区显示 `Digit1`、`Slash`、`Enter`。小键盘显示 `Numpad1`、`NumpadDivide`、`NumpadEnter`。数字区只有成对按下和松开才打勾。按住后移出焦点，不能增加计数。
3. 仅有文字输入时，页面不能证明收到了独立硬件位置。旧版兼容输入和本机输入法均可能如此。浏览器和系统会保留部分组合键，页面只显示到达它的事件。检查左右 Control、Shift、Alt / Option 和 Win / Command 时请分别按下松开。请只回报位置或现象，不用发截图。
4. 再试本机打开 Num Lock 与关闭后的导航、自定义映射、切换标签和断开后的释放。Windows 的 Ctrl + Alt + Home 会释放控制。Mac 控制端会保留 ⌘Tab、⌘空格、⌘Q 等本机操作。媒体键、Fn 层和 ISO / JIS 额外位置不属于 ANSI 104 键。Print Screen、Scroll Lock、Pause 用 F13、F14、F15 对应，系统动作由接收端决定。

### Apple 端对接

[Apple 构建 68](https://github.com/CroissanTTs/handy/commit/f3ce689) 已合入 W-043。构建 69 与 Windows 的完整键位表一致，不需要重复应用[历史补丁](../../patches/apple-64-keyboard-104.patch)。双方已分别做过合成测试，真实键盘和本机保留组合键需要在两端再次确认。

Apple 端可执行 `swift test --package-path ipad` 和 `scripts/check-mac-entry.sh`，再做 Xcode 构建与机主在场的双向确认。两端保留仅查看、临时授权、后台、撤权、旧桌面与分离通道的限制。Windows 侧可以用 `python tests/pc_keypad_page_smoke.py --channel msedge` 或 `--channel chrome` 做独立的 Playwright 页面检查，测试不接入真实会话。

## 历史基线 · Windows RC 9 与 Apple 57 的实体键

Apple 在[构建 57](https://github.com/CroissanTTs/handy/tree/511477e1a4644196f7fb1e581206dd8312a535d5)加入了按目标系统保存的实体键布局。Windows 已逐项比对 [PCKeys.swift](https://github.com/CroissanTTs/handy/blob/511477e1a4644196f7fb1e581206dd8312a535d5/ipad/Sources/OfficeDisplayCore/PCKeys.swift) 与[双方共用的 82 个物理位置](../protocol/pc-physical-keys-v1.json)，没有差异。构建 57 还可接收扩展系统键和左右修饰键的虚拟键别名。新 Windows 发送下表中的标准编码。不要重复套用针对构建 56 或 Windows RC 8 的键盘补丁。

| Windows | Mac | 左 / 右线上键码 |
| --- | --- | --- |
| Win | ⌘ | `91` / `92` |
| Ctrl | Control | `0x11d` / `0x19d` |
| Alt | ⌥ | `0x138` / `0x1b8` |
| Shift | Shift | `0x12a` / `0x136` |

### 当时的设置

- Windows 控制端进入已授权的桌面，打开「键盘 → 自定义物理键位」。选来源、目标，按保存。可以只改右 Ctrl，不影响左 Ctrl。保留「本次将左 Ctrl 映射为 ⌘」兼容选项。Mac 的左、右 ⌘ 默认对应左、右 Win。
- Apple 57 手机和平板控制端在「输入 → 自定义实体键位」中设置。系统只报告通用修饰键时以左侧处理，需真机验证具体的外接键盘。
- 设置保存在控制端，按目标系统分开。普通键按物理位置转发，中文等文字仍由本地输入法选词后提交。菜单里的复制、粘贴等直接按目标系统生成。自定义实体键不对它们重复转换。
- 当系统先截获 Win 或 ⌘ 组合时，Windows 可在画布键盘菜单用「下一组按键附加 Win / ⌘」。Ctrl + Alt + Home 释放本地捕获。失焦、断开、改变映射都先释放旧的按键。

### 当时的对接验证

1. 用[键盘测试](../../tests/test_pc_physical_keys.py)检查左 Ctrl、右 Ctrl 分离，右 Shift 单独映射，普通键、所有位置的按下与松开，以及多键指向同一目标时只在最后一次松开才发出抬起。
2. [Windows 窗口验证](../../tests/pc_keymap_smoke.py)使用隔离桌面中的真实 Tk 窗口和合成窗口消息。已检查 100%、125%、150% 三档缩放下的编辑、保存、恢复默认、取消和失焦。没有向任何使用中的程序注入按键。
3. Apple 57 的[回环记录](https://github.com/CroissanTTs/handy/blob/a42d5ae731490cd21aa42e6612f223573b26ff03/docs/collaboration/apple-windows-controls.md)基于 Windows RC 8 及另一份参考改法。Windows RC 9 用 [Tk 审核和模拟受控端](../../tests/pc_approval_roundtrip.py)独立覆盖了左右键、对应快捷键和通道权限。上述结果分属两个环境。
4. 双机验证时，在空白测试窗口确认仅显示不能操作，重新授权控制后再试字母、修饰键、中文选词和失焦。不要在权限提示或密码输入框里做测试。只记录构建、通过与否、错误类型和匿名计数。
