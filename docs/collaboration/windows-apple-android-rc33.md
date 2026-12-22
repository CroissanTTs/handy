# Android RC 33 对照 Apple 88

以 [Apple 端的共用 V2](https://github.com/CroissanTTs/handy/blob/2e5073f9446e2788639027db27d7e8a7a90e64de/docs/collaboration/handy-design-v2.md) 和[移动端逐控件表](https://github.com/CroissanTTs/handy/blob/2e5073f9446e2788639027db27d7e8a7a90e64de/docs/collaboration/handy-design-v2-controls.md) 为准。已打包 Apple 88 包含指针刷新改动，`ecc9b84` 的键盘旧操作处理在其后提交。Android RC 31 已处理切换电脑、重新授权和修饰状态开关。RC 33 补齐已选组合内部的变化。

[Android 核对表](android-v2-controls.json) 继续记录 27 组 175 项。137 项交互对齐，38 项保留与系统、接收端或协议有关的差异，未决 0 项。与 [RC 32](https://github.com/CroissanTTs/handy/blob/4bcc2f92815c23789bbe141d51756a4462b2470e/docs/collaboration/windows-apple-android-rc32.md) 相比，修饰键的组合发生变化时应当取消排队中的旧操作。本次更新 M17.5 的实现依据。V2 的原始控件、875 个字段、原稿索引和证据链接均未变化。36 个重点项列于下表，其余 139 项沿用上轮判定。

## 连续选择修饰键

[Apple 键盘实现](https://github.com/CroissanTTs/handy/blob/ecc9b84c576d00edf5b55d757ee4c383f9ecdeb7/AppleApp/Handy/DesktopKeyboard.swift#L128-L226) 记录每一次选择变化。Android 通过更换按钮并清理旧监听实现同样的限制。

1. 在电脑键盘上选择左 Ctrl，保留当时「取消」和「单独发送」的模拟回调。
2. 加选右 Shift，触发之前的操作。当前组合应保持，远端没有输出。
3. 取消右 Shift，再次触发旧操作。即使当前又是左 Ctrl，旧操作仍应失效。
4. 模拟撤销并恢复剪贴板授权，再试旧按钮。最后选择左 Shift，当前「单独发送」只输出一次左 Ctrl 与左 Shift。重复触发原按钮不应再发送。

场景在 API 21 和 34 分别以 Windows 和 Mac 键位执行。仅用模拟回调，未读取系统剪贴板，也未向真实设备发送按键。

## 指针定位与独立刷新

- 箭头以 [Apple 的两条轮廓](https://github.com/CroissanTTs/handy/blob/2e5073f9446e2788639027db27d7e8a7a90e64de/ipad/Sources/OfficeDisplayCore/OfficeDisplaySurface.swift#L13-L42) 为准，缩放为 0.8、1、1.33 倍。[落点](https://github.com/CroissanTTs/handy/blob/2e5073f9446e2788639027db27d7e8a7a90e64de/ipad/Sources/OfficeDisplayCore/DesktopViewport.swift#L68-L78) 使用源像素中心。只移动箭头，缩放桌面不会跟着放大它。Android 仅显示模式在右边缘或下边缘不足 2 dp 时保留角落校准圆环。
- [光标更新与桌面确认](../../patches/android.patch#L24171-L24187) 只针对完整的独立位置更新。复用已经显示且尺寸匹配的底图，同时确认收到位置，保持桌面呈现计数。未显示的图片、分片尾包、控制通道未就绪、恢复或视频切换仍走原路径。输入、视频、文件协议均未修改。
- [会话回归](../../tests/java/OfficeActivityLifecycleTest.java#L1282-L1364) 覆盖连续 120 条独立位置更新、隐藏指针、控制与只读、真实增量前后顺序和空尾包。[绘制回归](../../tests/java/OfficeDesktopLifecycleTest.java#L442-L471) 覆盖连续 240 次移动、旧坐标失效、角落标记和像素反向映射。[底图保护条件](../../tests/java/OfficeDesktopLifecycleTest.java#L899-L914) 验证隐藏、尺寸不符或存在待完成绘制时不能提前确认。
- [Android 图形测试](../../tests/android/tablet/TabletUiTest.java#L930-L991) 覆盖手机与平板的 5 种窗口、160／320／420 dpi、适应窗口／手动放大／铺满／输入让位、3 档尺寸和两种显示方式，共 360 个组合。另在 JVM 验证轮廓、尺寸及落点。全部使用模拟数据。Windows 上未运行 Apple 原生应用，未测量真实设备的性能变化。

## 重点项及依据

| 控件 | 当前交互 | 源码与回归 |
| --- | --- | --- |
| M11.5 受限空间、仅显示 | 280 × 220 时中段可滚动，打开定位当前会话，标明仅显示。 | [OfficeSessionMenu.java 81–160](../../patches/android.patch#L28422-L28501) · [SessionChromeParityTest 1933](../../tests/android/tablet/SessionChromeParityTest.java#L1933) |
| M15.4 光标大小 | 三档大小共用同一双层指针形状，移动仅变换落点和比例。 | [OfficeDesktopView.java 453–488](../../patches/android.patch#L27330-L27365) · [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M16.1 点输入 | 点输入后使用系统输入法。本地组字完成再发送。 | [InputDock.java 572–594](../../patches/android.patch#L16634-L16656) · [KeyboardParityTest 231](../../tests/android/tablet/KeyboardParityTest.java#L231) |
| M16.2 已保存快捷键 | 只显示当前电脑保存的快捷键，切机后清除旧动作。 | [InputDock.java 503–542](../../patches/android.patch#L16565-L16604) · [KeyboardParityTest 333](../../tests/android/tablet/KeyboardParityTest.java#L333) |
| M16.3 快捷键设置 | 滑杆进入快捷键设置，原会话有效才恢复停靠栏。 | [InputDock.java 147–155](../../patches/android.patch#L16209-L16217) · [KeyboardParityTest 675](../../tests/android/tablet/KeyboardParityTest.java#L675) |
| M16.4 打开电脑键盘、收起电脑键盘 | 键盘加 V 切换电脑键盘，选中显示强调底色。 | [InputDock.java 718–733](../../patches/android.patch#L16780-L16795) · [KeyboardParityTest 496](../../tests/android/tablet/KeyboardParityTest.java#L496) |
| M16.5 语音输入 | 麦克风在 V 与收起键之间，进入语音时保留功能栏。 | [InputDock.java 156–166](../../patches/android.patch#L16218-L16228) · [KeyboardParityTest 333](../../tests/android/tablet/KeyboardParityTest.java#L333) |
| M16.6 收起键盘、弹出键盘 | 键盘加下折角收起，键盘加上折角弹出。兼容入口共用图形。 | [InputDock.java 721–733](../../patches/android.patch#L16783-L16795) · [KeyboardParityTest 166](../../tests/android/tablet/KeyboardParityTest.java#L166) |
| M16.7 收起功能栏、展开功能栏 | 停靠后可以收起整条功能栏，只留恢复柄。 | [InputDock.java 168–186](../../patches/android.patch#L16230-L16248) · [KeyboardParityTest 333](../../tests/android/tablet/KeyboardParityTest.java#L333) |
| M16.8 系统粘贴、回车、退格 | 系统粘贴检查目标、组字、权限和焦点，保留空白。 | [ControlPanel.java 685–712](../../patches/android.patch#L5925-L5952) · [KeyboardParityTest 704](../../tests/android/tablet/KeyboardParityTest.java#L704) |
| M17.1 电脑键盘 | 双向滚动，保留 44 dp 功能栏。默认暂停画面触控。 | [DesktopKeyboard.java 77–96](../../patches/android.patch#L7644-L7663) · [TabletUiTest 542](../../tests/android/tablet/TabletUiTest.java#L542) |
| M17.2 主键盘、导航与数字 | Mac 目标用导航与数字，切页原位返回主键盘。 | [DesktopKeyboard.java 337–353](../../patches/android.patch#L7904-L7920) · [KeyboardParityTest 496](../../tests/android/tablet/KeyboardParityTest.java#L496) |
| M17.3 功能与数字、数字与菜单、104 键 | 按电脑和配列区分 72、86 和 104 键。 | [DesktopKeyboard.java 257–278](../../patches/android.patch#L7824-L7845) · [DesktopKeyboardTest 179](../../tests/android/tablet/DesktopKeyboardTest.java#L179) |
| M17.4 配列与配色 | 标准标题两侧 12 dp，项目间距 4 dp。370 dp 以下缩为配色。 | [DesktopKeyboard.java 169–225](../../patches/android.patch#L7736-L7792) · [KeyboardParityTest 496](../../tests/android/tablet/KeyboardParityTest.java#L496) |
| M17.5 取消、单独发送 | 更改修饰键组合后，之前的取消或单发操作失效。重新选回同一键也不可复用旧操作。 | [DesktopKeyboard.java 317–328](../../patches/android.patch#L7884-L7895) · [KeyboardParityTest 961](../../tests/android/tablet/KeyboardParityTest.java#L961) |
| M17.6 粘贴本机文字、剪贴板 | 直接粘贴与管理面板分开，撤权、停靠、切机时作废旧点击。 | [DesktopKeyboard.java 112–165](../../patches/android.patch#L7679-L7732) · [KeyboardParityTest 554](../../tests/android/tablet/KeyboardParityTest.java#L554) |
| M17.7 键帽 | 键帽的操作按当前配列与当前桌面校验。 | [DesktopKeyboard.java 365–387](../../patches/android.patch#L7932-L7954) · [DesktopKeyboardTest 440](../../tests/android/tablet/DesktopKeyboardTest.java#L440) |
| M26.1 显示与控制、仅显示 | 只读与控制共用箭头。独立光标更新可沿用已显示的底图。 | [OfficeActivity.java 2588–2618](../../patches/android.patch#L24119-L24149) · [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.8 定位光标 | 尺寸变化先清除旧落点，重新取得坐标后再显示。画面缩放不改变远端坐标。 | [OfficeCursorOverlay.java 27–45](../../patches/android.patch#L26773-L26791) · [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.13 进入兼容工具 | 按可用尺寸、字号与临时授权选择兼容工具。 | [OfficeToolbar.java 235–267](../../patches/android.patch#L29269-L29301) · [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.14 窄屏兼容栏 | 右上角保留更多、统计、断开、折叠，限制动作按空间收起。 | [OfficeCompactTools.java 140–228](../../patches/android.patch#L24893-L24981) · [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.15 画面与输入 | 保留直输及手动发送的草稿。铺满和触控使用相同变换。 | [OfficeCompactTools.java 288–348](../../patches/android.patch#L25041-L25101) · [SessionChromeParityTest 852](../../tests/android/tablet/SessionChromeParityTest.java#L852) |
| M26.16 鼠标、触控和光标 | 箭头以源像素中心定位，普通桌面、仅显示和本机缩放均使用相同尺寸。 | [OfficeCursorOverlay.java 98–118](../../patches/android.patch#L26844-L26864) · [TabletUiTest 930](../../tests/android/tablet/TabletUiTest.java#L930) |
| M26.17 旧触控板与体感 | 仅普通手机支持旧触控板。体感继续使用 Android 独立校准。 | [OfficeCompactTools.java 127–138](../../patches/android.patch#L24880-L24891) · [SessionChromeParityTest 891](../../tests/android/tablet/SessionChromeParityTest.java#L891) |
| M26.18 连接统计 | 三柱统计区分展开和收起，空间允许时才显示样本值。 | [OfficeCompactTools.java 180–228](../../patches/android.patch#L24933-L24981) · [SessionChromeParityTest 708](../../tests/android/tablet/SessionChromeParityTest.java#L708) |
| M26.19 统计明细 | 滚动展示本次统计，解码和时序采用本平台数据。 | [OfficeCompactTools.java 372–409](../../patches/android.patch#L25125-L25162) · [SessionChromeParityTest 708](../../tests/android/tablet/SessionChromeParityTest.java#L708) |
| M26.20 旧平板竖屏操作区 | 平板竖屏保留整块画面，不恢复旧键区。 | [OfficeToolbar.java 338–380](../../patches/android.patch#L29372-L29414) · [SessionChromeParityTest 713](../../tests/android/tablet/SessionChromeParityTest.java#L713) |
| M27.1 会话标签栏 | 有会话时显示顶栏，横竖屏与两种外观共用。 | [HandyWorkspace.java 718–788](../../patches/android.patch#L14637-L14707) · [WorkspaceParityTest 1005](../../tests/android/tablet/WorkspaceParityTest.java#L1005) |
| M27.2 设备 | 左侧设备入口固定，返回目录。 | [HandyWorkspace.java 724–741](../../patches/android.patch#L14643-L14660) · [WorkspaceParityTest 1005](../../tests/android/tablet/WorkspaceParityTest.java#L1005) |
| M27.3 标签顺序与滚动 | 加入顺序与预览淘汰顺序分开，中央区域可横滑。 | [HandyWorkspace.java 742–762](../../patches/android.patch#L14661-L14681) · [WorkspaceParityTest 775](../../tests/android/tablet/WorkspaceParityTest.java#L775) |
| M27.4 会话名称 | 同名设备加序号，中部省略。旧主机需先确认断开。 | [OfficeSessionMenu.java 62–80](../../patches/android.patch#L28403-L28421) · [WorkspaceParityTest 1005](../../tests/android/tablet/WorkspaceParityTest.java#L1005) |
| M27.5 关闭单台 | 叉号仅关闭本标签，旧动作不能作用到替换后的连接。 | [HandyWorkspace.java 766–779](../../patches/android.patch#L14685-L14698) · [WorkspaceParityTest 1120](../../tests/android/tablet/WorkspaceParityTest.java#L1120) |
| M27.6 添加电脑 | 右侧加号单开表单，弹窗覆盖时禁止重复进入。 | [HandyWorkspace.java 781–788](../../patches/android.patch#L14700-L14707) · [WorkspaceParityTest 812](../../tests/android/tablet/WorkspaceParityTest.java#L812) |
| M27.7 切回桌面、仅显示 | 按实际身份与地址切回，授权降级后只可查看。 | [HandyWorkspace.java 1929–1946](../../patches/android.patch#L15848-L15865) · [WorkspaceParityTest 1188](../../tests/android/tablet/WorkspaceParityTest.java#L1188) |
| M27.8 后台、恢复 | 后台保留需要暂停确认，恢复时重新核验状态。 | [OfficeSessions.java 128–154](../../patches/android.patch#L28737-L28763) · [WorkspaceParityTest 883](../../tests/android/tablet/WorkspaceParityTest.java#L883) |
| M27.9 恢复失败、返回 | 恢复失败回到安全设备页提示，身份或地址改变时取消重试。 | [HandyWorkspace.java 72–143](../../patches/android.patch#L13991-L14062) · [WorkspaceParityTest 943](../../tests/android/tablet/WorkspaceParityTest.java#L943) |

## 复核

从包含 Apple 分支的 Windows 源码目录运行 `python -X utf8 -IB scripts/check_mobile_design.py --apple 2e5073f9446e2788639027db27d7e8a7a90e64de`。测试方法见 [Android 验证说明](../../tests/android/README.md)。
### Apple 端复核

[核对脚本补丁](../../patches/apple-88-android-rc33-checks.patch) 适用于 Apple `2e5073f`，一次添加 RC 32 和 RC 33。先在 Mac 端取回 Windows 分支，确认本地包含 `4bcc2f9`、`6fe5b49` 两个提交。若已有相同检查项，无需重复应用。补丁 SHA-256 为 `0d1f892f7f5134b3c225f2403bae1478e0ceda31e71b274b0896f0729fc491b9`。

```sh
python3 -B scripts/check-handy-mobile-controls.py --android-rc33
python3 -B scripts/check-android-mac-lock.py --rc33 --covers --provider "$PROVIDER_JAR"
```

第二条的环境准备见[回环说明](windows-apple-check-87-android30.md)。本轮传输协议不变。Windows 已复核脚本的参数分派和传输类差异，Mac 原生回环与实机输入仍需在对应设备上验证。
