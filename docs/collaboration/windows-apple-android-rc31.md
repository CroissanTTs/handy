# A-063 · Android RC 31 与 Apple 构建 87

以 [Apple fc868cb 对应的控件表](https://github.com/CroissanTTs/handy/blob/fc868cbeb76e58c1590709485a71428c83f2935c/docs/collaboration/handy-design-v2-controls.md) 和 [f2b5fd9 键盘原稿](https://github.com/CroissanTTs/handy/commit/f2b5fd9) 为基准。收到 W-064 的切机、兼容工具和首页标签，以及 W-065 的键盘原稿与图标说明。

| 版本 | 已核对 | 对齐 | 平台或协议差异 | 尚未覆盖的当前行 |
| --- | --- | --- | --- | --- |
| RC 29 | 26 组 157 项 | 122 | 35 | 18 |
| [RC 30](windows-apple-android-rc30.md) | 27 组 175 项 | 137 | 38 | 0 |
| RC 31 | 27 组 175 项 | 137 | 38 | 0 |

[Android 逐项表](android-v2-controls.json) 记录每个状态。新原稿改了 M16 和 M17 的索引。两个 Apple 快照中 175 个控件的名称、图标、布局、条件、动作共 875 个字段和证据链接未变。下表列出 18 个扩充项和 15 个输入及键盘项。其余 142 项沿用 RC 30 的逐项状态。对齐表示控件和交互符合相应条目，设备的输入法、实机渲染和系统粘贴仍须独立验收。

## 键盘核对结果

- 输入栏和标题行分别高 44 dp。带 V 的键盘选中时保留徽标。最右侧的收起键使用独立的键盘加下折角图形。图形按实际渲染尺寸逐像素对照本地矢量资源。
- 触控授权独立于剪贴板授权。桌面输入默认暂停触控。Android 的本机粘贴图标占 44 × 44 dp，旁边「剪贴板」至少 58 × 44 dp。iOS 15 文字入口与 16 起的系统按钮分别对照。原图中的虚线仅标注系统按钮位置。
- 在隔离回归中，复用旧按钮可让切机前排队的点击触发新键盘操作。RC 31 退役这些按钮并移除监听。旧目标、权限、停靠和修饰键状态失效后用保存的旧视图重试，模拟宿主无新增操作。有效视图仍能分别触发本机粘贴与面板。
- 设备横竖屏、窄屏和短屏覆盖 320 × 568、390 × 844、667 × 320、820 × 1180、1180 × 820 等尺寸，另核对 369、370、371 dp 的标题边界、Mac 目标、未授权、持有修饰键和默认暂停触控。只用虚构画面和回调。

## 源码和回归

链接指向当前版本补丁中的对应行，显示的行号为还原后的 Java 文件位置。历史版本请在其提交中打开本页。

| 控件 | 本轮核对内容 | 代码和测试 |
| --- | --- | --- |
| M11.5 受限空间、仅显示 | 280 × 220 时中段可滚动，打开定位当前会话，标明仅显示。 | [OfficeSessionMenu.java 81–160](../../patches/android.patch#L28375-L28454) · [SessionChromeParityTest 1933](../../tests/android/tablet/SessionChromeParityTest.java#L1933) |
| M16.1 点输入 | 点输入后使用系统输入法。本地组字完成再发送。 | [InputDock.java 572–594](../../patches/android.patch#L16631-L16653) · [KeyboardParityTest 231](../../tests/android/tablet/KeyboardParityTest.java#L231) |
| M16.2 已保存快捷键 | 只显示当前电脑保存的快捷键，切机后清除旧动作。 | [InputDock.java 503–542](../../patches/android.patch#L16562-L16601) · [KeyboardParityTest 333](../../tests/android/tablet/KeyboardParityTest.java#L333) |
| M16.3 快捷键设置 | 滑杆进入快捷键设置，原会话有效才恢复停靠栏。 | [InputDock.java 147–155](../../patches/android.patch#L16206-L16214) · [KeyboardParityTest 675](../../tests/android/tablet/KeyboardParityTest.java#L675) |
| M16.4 打开电脑键盘、收起电脑键盘 | 键盘加 V 切换电脑键盘，选中显示强调底色。 | [InputDock.java 718–733](../../patches/android.patch#L16777-L16792) · [KeyboardParityTest 496](../../tests/android/tablet/KeyboardParityTest.java#L496) |
| M16.5 语音输入 | 麦克风在 V 与收起键之间，进入语音时保留功能栏。 | [InputDock.java 156–166](../../patches/android.patch#L16215-L16225) · [KeyboardParityTest 333](../../tests/android/tablet/KeyboardParityTest.java#L333) |
| M16.6 收起键盘、弹出键盘 | 键盘加下折角收起，键盘加上折角弹出。兼容入口共用图形。 | [InputDock.java 721–733](../../patches/android.patch#L16780-L16792) · [KeyboardParityTest 166](../../tests/android/tablet/KeyboardParityTest.java#L166) |
| M16.7 收起功能栏、展开功能栏 | 停靠后可以收起整条功能栏，只留恢复柄。 | [InputDock.java 168–186](../../patches/android.patch#L16227-L16245) · [KeyboardParityTest 333](../../tests/android/tablet/KeyboardParityTest.java#L333) |
| M16.8 系统粘贴、回车、退格 | 系统粘贴检查目标、组字、权限和焦点，保留空白。 | [ControlPanel.java 685–712](../../patches/android.patch#L5925-L5952) · [KeyboardParityTest 704](../../tests/android/tablet/KeyboardParityTest.java#L704) |
| M17.1 电脑键盘 | 双向滚动，保留 44 dp 功能栏。默认暂停画面触控。 | [DesktopKeyboard.java 77–96](../../patches/android.patch#L7644-L7663) · [TabletUiTest 542](../../tests/android/tablet/TabletUiTest.java#L542) |
| M17.2 主键盘、导航与数字 | Mac 目标用导航与数字，切页原位返回主键盘。 | [DesktopKeyboard.java 337–353](../../patches/android.patch#L7904-L7920) · [KeyboardParityTest 496](../../tests/android/tablet/KeyboardParityTest.java#L496) |
| M17.3 功能与数字、数字与菜单、104 键 | 按电脑和配列区分 72、86 和 104 键。 | [DesktopKeyboard.java 257–278](../../patches/android.patch#L7824-L7845) · [DesktopKeyboardTest 179](../../tests/android/tablet/DesktopKeyboardTest.java#L179) |
| M17.4 配列与配色 | 标准标题两侧 12 dp，项目间距 4 dp。370 dp 以下缩为配色。 | [DesktopKeyboard.java 169–225](../../patches/android.patch#L7736-L7792) · [KeyboardParityTest 496](../../tests/android/tablet/KeyboardParityTest.java#L496) |
| M17.5 取消、单独发送 | 待发修饰键替代剪贴板操作。取消与单独发送分开。 | [DesktopKeyboard.java 132–161](../../patches/android.patch#L7699-L7728) · [KeyboardParityTest 509](../../tests/android/tablet/KeyboardParityTest.java#L509) |
| M17.6 粘贴本机文字、剪贴板 | 直接粘贴与管理面板分开，撤权、停靠、切机时作废旧点击。 | [DesktopKeyboard.java 112–165](../../patches/android.patch#L7679-L7732) · [KeyboardParityTest 554](../../tests/android/tablet/KeyboardParityTest.java#L554) |
| M17.7 键帽 | 键帽的操作按当前配列与当前桌面校验。 | [DesktopKeyboard.java 365–387](../../patches/android.patch#L7932-L7954) · [DesktopKeyboardTest 440](../../tests/android/tablet/DesktopKeyboardTest.java#L440) |
| M26.13 进入兼容工具 | 按可用尺寸、字号与临时授权选择兼容工具。 | [OfficeToolbar.java 235–267](../../patches/android.patch#L29222-L29254) · [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.14 窄屏兼容栏 | 右上角保留更多、统计、断开、折叠，限制动作按空间收起。 | [OfficeCompactTools.java 140–228](../../patches/android.patch#L24863-L24951) · [SessionChromeParityTest 717](../../tests/android/tablet/SessionChromeParityTest.java#L717) |
| M26.15 画面与输入 | 保留直输及手动发送的草稿。铺满和触控使用相同变换。 | [OfficeCompactTools.java 288–348](../../patches/android.patch#L25011-L25071) · [SessionChromeParityTest 852](../../tests/android/tablet/SessionChromeParityTest.java#L852) |
| M26.16 鼠标、触控和光标 | 鼠标和直接触控区分悬停与显示光标，按授权处理。 | [OfficeActivity.java 1200–1239](../../patches/android.patch#L22728-L22767) · [SessionChromeParityTest 1226](../../tests/android/tablet/SessionChromeParityTest.java#L1226) |
| M26.17 旧触控板与体感 | 仅普通手机支持旧触控板。体感继续使用 Android 独立校准。 | [OfficeCompactTools.java 127–138](../../patches/android.patch#L24850-L24861) · [SessionChromeParityTest 891](../../tests/android/tablet/SessionChromeParityTest.java#L891) |
| M26.18 连接统计 | 三柱统计区分展开和收起，空间允许时才显示样本值。 | [OfficeCompactTools.java 180–228](../../patches/android.patch#L24903-L24951) · [SessionChromeParityTest 708](../../tests/android/tablet/SessionChromeParityTest.java#L708) |
| M26.19 统计明细 | 滚动展示本次统计，解码和时序采用本平台数据。 | [OfficeCompactTools.java 372–409](../../patches/android.patch#L25095-L25132) · [SessionChromeParityTest 708](../../tests/android/tablet/SessionChromeParityTest.java#L708) |
| M26.20 旧平板竖屏操作区 | 平板竖屏保留整块画面，不恢复旧键区。 | [OfficeToolbar.java 338–380](../../patches/android.patch#L29325-L29367) · [SessionChromeParityTest 713](../../tests/android/tablet/SessionChromeParityTest.java#L713) |
| M27.1 会话标签栏 | 有会话时显示顶栏，横竖屏与两种外观共用。 | [HandyWorkspace.java 718–788](../../patches/android.patch#L14634-L14704) · [WorkspaceParityTest 1005](../../tests/android/tablet/WorkspaceParityTest.java#L1005) |
| M27.2 设备 | 左侧设备入口固定，返回目录。 | [HandyWorkspace.java 724–741](../../patches/android.patch#L14640-L14657) · [WorkspaceParityTest 1005](../../tests/android/tablet/WorkspaceParityTest.java#L1005) |
| M27.3 标签顺序与滚动 | 加入顺序与预览淘汰顺序分开，中央区域可横滑。 | [HandyWorkspace.java 742–762](../../patches/android.patch#L14658-L14678) · [WorkspaceParityTest 775](../../tests/android/tablet/WorkspaceParityTest.java#L775) |
| M27.4 会话名称 | 同名设备加序号，中部省略。旧主机需先确认断开。 | [OfficeSessionMenu.java 62–80](../../patches/android.patch#L28356-L28374) · [WorkspaceParityTest 1005](../../tests/android/tablet/WorkspaceParityTest.java#L1005) |
| M27.5 关闭单台 | 叉号仅关闭本标签，旧动作不能作用到替换后的连接。 | [HandyWorkspace.java 766–779](../../patches/android.patch#L14682-L14695) · [WorkspaceParityTest 1120](../../tests/android/tablet/WorkspaceParityTest.java#L1120) |
| M27.6 添加电脑 | 右侧加号单开表单，弹窗覆盖时禁止重复进入。 | [HandyWorkspace.java 781–788](../../patches/android.patch#L14697-L14704) · [WorkspaceParityTest 812](../../tests/android/tablet/WorkspaceParityTest.java#L812) |
| M27.7 切回桌面、仅显示 | 按实际身份与地址切回，授权降级后只可查看。 | [HandyWorkspace.java 1929–1946](../../patches/android.patch#L15845-L15862) · [WorkspaceParityTest 1188](../../tests/android/tablet/WorkspaceParityTest.java#L1188) |
| M27.8 后台、恢复 | 后台保留需要暂停确认，恢复时重新核验状态。 | [OfficeSessions.java 128–154](../../patches/android.patch#L28690-L28716) · [WorkspaceParityTest 883](../../tests/android/tablet/WorkspaceParityTest.java#L883) |
| M27.9 恢复失败、返回 | 恢复失败回到安全设备页提示，身份或地址改变时取消重试。 | [HandyWorkspace.java 72–143](../../patches/android.patch#L13988-L14059) · [WorkspaceParityTest 943](../../tests/android/tablet/WorkspaceParityTest.java#L943) |

## 复核方法

在已抓取 Apple 分支的 Windows 源码目录执行 `python -X utf8 -IB scripts/check_mobile_design.py --apple fc868cbeb76e58c1590709485a71428c83f2935c`。Android 测试路径见 [tests/android](../../tests/android/README.md)。在 Apple 87 的 `fc868cb` 上可直接使用 [RC 30 及 RC 31 核对补丁](../../patches/apple-87-android-rc31-checks.patch)。该补丁的 Git 内容 SHA-256 为 `1839328ecb73c101d203812d18a6fec244a87b5e0c85a8be9c02b038ff0cd58e`。请任选本补丁或[只核对 RC 30 的版本](windows-apple-check-87-android30.md)，勿叠加。Apple 分支已具备这两个开关时可直接运行。

Mac 上的检查目录需能读取 RC 31 代码 `0c58822ff230f7abf88cf43321f309b584fca410` 和前一版提交。按上述文档准备好合成回环用的 `PROVIDER_JAR` 后可运行以下命令。

```sh
python3 -B scripts/check-handy-mobile-controls.py --android-rc31
python3 -B scripts/check-android-mac-lock.py --rc31 --covers --provider "$PROVIDER_JAR"
```

Windows 已核对 RC 22 至 RC 31 的控件表、脚本参数选择和传输类变化。RC 31 与 RC 30 的 20 个传输类内容相同。Mac 原生合成回环留给 Apple 端验证。

本轮 Windows 未更换运行中的程序，未连接真实设备。Mac 控制端的图层和帧时钟改动仍按 Apple 端独立记录。
