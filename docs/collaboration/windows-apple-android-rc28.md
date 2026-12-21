# Android RC 28 的兼容工具栏

沿用 [Apple 86 的移动端设计](https://github.com/CroissanTTs/handy/blob/74bde8f506e01db64f75cbdb724748fa1465d479/docs/collaboration/handy-design-v2-controls.md#m26) 和 [A-062 处理表](https://github.com/CroissanTTs/handy/blob/74bde8f506e01db64f75cbdb724748fa1465d479/docs/collaboration/handy-design-v2.md#android-rc-25-与-apple-86)。26 页中 115 项对齐，35 项保留系统或协议差异。M26.3 仍属于后者。W-064 已请求补充独立图稿，收到后再核对。

| 路径 | 依据 | Android 行为 |
| --- | --- | --- |
| 窄屏兼容操作 | [MobileControls 366–372](https://github.com/CroissanTTs/handy/blob/74bde8f506e01db64f75cbdb724748fa1465d479/AppleApp/Handy/MobileControls.swift#L366-L372) | 固定动作显示带读屏名的独立矢量图形。进入「更多」后仍有名称。可用宽度恢复时显示图文。 |
| 连接状态 | [MobileControls 330–357](https://github.com/CroissanTTs/handy/blob/74bde8f506e01db64f75cbdb724748fa1465d479/AppleApp/Handy/MobileControls.swift#L330-L357) | 使用空心或实心的三根柱。仅显示下标明下一次会显示或隐藏状态卡。普通桌面沿用四格信号与既有菜单。 |
| 体感 | [PointerSurface 33–48](https://github.com/CroissanTTs/handy/blob/74bde8f506e01db64f75cbdb724748fa1465d479/AppleApp/Handy/PointerSurface.swift#L33-L48) | 沿用陀螺仪图形语义。Android 的「光标与体感」打开校准与设置，未改变已有操作。 |
| 仅控制 | [M26](https://github.com/CroissanTTs/handy/blob/74bde8f506e01db64f75cbdb724748fa1465d479/docs/collaboration/handy-design-v2-controls.md#m26) | 纯文字、纯鼠标及剪贴板保留文字状态。切换模式即使窗口宽度不变也更新图形。 |

键盘、下折键盘、语音和方向动作使用矢量图标。地区键帽上的 Shift、Tab 和修饰键符号沿用 [Apple 键帽定义](https://github.com/CroissanTTs/handy/blob/74bde8f506e01db64f75cbdb724748fa1465d479/AppleApp/Handy/KeyboardPreferences.swift#L128-L146)。文件路径分隔符沿用 [Apple 文件页](https://github.com/CroissanTTs/handy/blob/74bde8f506e01db64f75cbdb724748fa1465d479/AppleApp/Handy/FileBrowser.swift#L421-L432)。

## 复核方法

[SessionChromeParityTest](../../tests/android/tablet/SessionChromeParityTest.java) 在 240、320、390、810、844 dp 的兼容工具栏中覆盖手机、平板、溢出菜单、输入模式和连接状态。返回键的名称同时检查内容与绘制像素。另用 API 21、28、35 的模拟布局检查缩放窗口前后的点击对象和禁用状态。[MobileActionChecks](../../tests/android/tablet/MobileActionChecks.java) 增加非编辑文本的水平绘制范围检查，覆盖居中单行文字移出可见区域的情况。

重建 Android 补丁得到树 `76f9ede67c1b408a1af0f9b7c62413892017ba4a`，补丁 SHA-256 为 `82c289cee4d8f8d230c63d0c8161448d651f7c0cfbdd7761e63b39c9eeb0006f`。与 RC 27 比较，移动图形新增三个，动作图标共 99 项。业务改动仅涉及 Android 兼容栏和本地状态卡的可见性通知，未更改传输、配对、输入指令和文件权限。界面离线渲染与合成测试没有覆盖真实键盘、读屏、系统菜单定制或跨机操作。

[安装说明](../release-android-0.15.0-rc.28.md) · [控件表](android-v2-controls.json) · [会话标签和配对](windows-apple-android-rc27.md)
