# Windows RC 9 与 Apple 57 的实体键

Apple 在[构建 57](https://github.com/CroissanTTs/handy/tree/511477e1a4644196f7fb1e581206dd8312a535d5)加入了按目标系统保存的实体键布局。Windows 已逐项比对 [PCKeys.swift](https://github.com/CroissanTTs/handy/blob/511477e1a4644196f7fb1e581206dd8312a535d5/ipad/Sources/OfficeDisplayCore/PCKeys.swift) 与[双方共用的 82 个物理位置](../protocol/pc-physical-keys-v1.json)，没有差异。构建 57 还可接收扩展系统键和左右修饰键的虚拟键别名。新 Windows 发送下表中的标准编码。不要重复套用针对构建 56 或 Windows RC 8 的键盘补丁。

| Windows | Mac | 左 / 右线上键码 |
| --- | --- | --- |
| Win | ⌘ | `91` / `92` |
| Ctrl | Control | `0x11d` / `0x19d` |
| Alt | ⌥ | `0x138` / `0x1b8` |
| Shift | Shift | `0x12a` / `0x136` |

## 设置

- Windows 控制端进入已授权的桌面，打开「键盘 → 自定义物理键位」。选来源、目标，按保存。可以只改右 Ctrl，不影响左 Ctrl。保留「本次将左 Ctrl 映射为 ⌘」兼容选项。Mac 的左、右 ⌘ 默认对应左、右 Win。
- Apple 57 手机和平板控制端在「输入 → 自定义实体键位」中设置。系统只报告通用修饰键时以左侧处理，需真机验证具体的外接键盘。
- 设置保存在控制端，按目标系统分开。普通键按物理位置转发，中文等文字仍由本地输入法选词后提交。菜单里的复制、粘贴等直接按目标系统生成。自定义实体键不对它们重复转换。
- 当系统先截获 Win 或 ⌘ 组合时，Windows 可在画布键盘菜单用「下一组按键附加 Win / ⌘」。Ctrl + Alt + Home 释放本地捕获。失焦、断开、改变映射都先释放旧的按键。

## 对接验证

1. 用[键盘测试](../../tests/test_pc_physical_keys.py)检查左 Ctrl、右 Ctrl 分离，右 Shift 单独映射，普通键、所有位置的按下与松开，以及多键指向同一目标时只在最后一次松开才发出抬起。
2. [Windows 窗口验证](../../tests/pc_keymap_smoke.py)使用隔离桌面中的真实 Tk 窗口和合成窗口消息。已检查 100%、125%、150% 三档缩放下的编辑、保存、恢复默认、取消和失焦。没有向任何使用中的程序注入按键。
3. Apple 57 的[回环记录](https://github.com/CroissanTTs/handy/blob/a42d5ae731490cd21aa42e6612f223573b26ff03/docs/collaboration/apple-windows-controls.md)基于 Windows RC 8 及另一份参考改法。Windows RC 9 用 [Tk 审核和模拟受控端](../../tests/pc_approval_roundtrip.py)独立覆盖了左右键、对应快捷键和通道权限。上述结果分属两个环境。
4. 双机验证时，在空白测试窗口确认仅显示不能操作，重新授权控制后再试字母、修饰键、中文选词和失焦。不要在权限提示或密码输入框里做测试。只记录构建、通过与否、错误类型和匿名计数。
