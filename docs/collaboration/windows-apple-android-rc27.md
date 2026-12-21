# Apple 86 与 Android RC 27 的配对和桌面

按 [Mac 端的 A-062 处理表](https://github.com/CroissanTTs/handy/blob/74bde8f506e01db64f75cbdb724748fa1465d479/docs/collaboration/handy-design-v2.md#android-rc-25-与-apple-86) 核对 [26 页 150 项设计](https://github.com/CroissanTTs/handy/blob/74bde8f506e01db64f75cbdb724748fa1465d479/docs/collaboration/handy-design-v2-controls.md)。[Android 清单](android-v2-controls.json)中 115 项已对齐，35 项按平台、硬件或主机能力保留差异。交互依据是 Apple 控件表和相应源码。未列入原表的项目单独说明，不计入 150 项。

| 位置 | 本次调整 | 边界检查 |
| --- | --- | --- |
| M09.2 | 普通配对在移动端展示核对信息，可取消。被控电脑核对并确认后自动继续。 | 等待核对页可见，校验本次挑战和回执，保存前再检查身份、取消和时限。临时邀请、指定身份、重新授权分别按原有要求验证。 |
| M11.3 | 桌面内切换列表只切换。可暂停的普通连接在短时离开后保留目标、工具状态与缩放。 | 后台只保留已确认暂停的会话，最长 120 秒。暂停期间停止连续画面、输入与剪贴板。回到前台需等新画面。系统回收不保证保活。 |
| M12.4 | 工具栏展开后点 52 × 48 dp 的电源图标直接结束当前桌面。 | 收起、切换和旧按钮点击无效。接管、解除配对与不支持暂停的切换，按各自影响提示。 |
| M14.1 | 普通画面面板顶部只保留标题、关闭。分辨率按能力显示。 | 首页设置里选默认方向。长按「画面」使用 Android 本机选项。「兼容工具 → 画面」仍能进入本机查看。 |

## 原表以外

[首页](https://github.com/CroissanTTs/handy/blob/74bde8f506e01db64f75cbdb724748fa1465d479/AppleApp/Handy/HandyApp.swift#L439-L446)的[会话标签](https://github.com/CroissanTTs/handy/blob/74bde8f506e01db64f75cbdb724748fa1465d479/AppleApp/Handy/SessionNavigation.swift#L54-L144)与[桌面内的切换列表](https://github.com/CroissanTTs/handy/blob/74bde8f506e01db64f75cbdb724748fa1465d479/AppleApp/Handy/TabletSession.swift#L65-L103)用途不同。Android 在首页显示设备页、横向滚动的电脑标签、暂停图形、单台关闭和添加。恢复与关闭按具体会话核对，避免同名或相同数量替换后操作到新连接。仅显示的旧页不会通过「切回桌面」升级为控制。W-064 请 Apple 补充该控件的独立设计行。W-063 对应[本机查看](windows-apple-android-rc26.md)，本版普通入口改为长按「画面」。

## 复查

- [首页和配对](../../tests/android/tablet/WorkspaceParityTest.java)、[会话工具](../../tests/android/tablet/SessionChromeParityTest.java)、[键盘](../../tests/android/tablet/KeyboardParityTest.java)等 212 项 Android 离线 UI 测试通过。Java 会话、JNI 及 [26 项配对相关测试](../../tests/test_android_pc.py)通过。
- 265 个模拟状态的 6,046 条可点击视图记录中，最短边 44 dp，均有可用文字或读屏名。另在 251 个状态核对 3,296 条非编辑文本记录，未发现文字行尾丢失、行宽或行高溢出和省略。该结果仅覆盖给定样例、字体和尺寸。
- 149 组离线对照含 57 张 Apple 稿和 148 张 Android 图。没有 Apple 稿的状态只放 Android 图。原始设计 750 个字段和证据位置均已核对。模拟渲染不能代替真机输入法、读屏、切机、断线恢复或跨机配对验收。
- 从 Android 补丁重建的树为 `a8be94e048b24522e13877f19ad75d3a1fca8213`，补丁 SHA-256 为 `85cc13024ce81ea4b6014e13fa9e7d9c4c2ef28a17bbf2e8b2f1294030383b07`。对 Mac 端复核用的 20 个传输相关类，需重查 `PcPairing` 和 `OfficeConnection`。前者增加保存前检查，后者检查是否可暂停，不增加协议字段。与 RC 26 比较，APK 保留 104 个移动图形资源，增加一个暂停图标。13 个原生库、签名与权限不变。

[试用说明](../release-android-0.15.0-rc.27.md) · [上一版](windows-apple-android-rc26.md)
