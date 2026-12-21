# Android RC 29 与 Apple 87 候选稿

按 [Apple 87 本机查看](https://github.com/CroissanTTs/handy/blob/78b8124b3f7e21aa0b9334ba3ff99212d110ad91/docs/collaboration/handy-design-v2.md#87-兼容桌面的本机查看) 和 [M26 控件表](https://github.com/CroissanTTs/handy/blob/78b8124b3f7e21aa0b9334ba3ff99212d110ad91/docs/collaboration/handy-design-v2-controls.md#m26) 补齐 M26.6 至 M26.12。基线是 Mac 团队提供的四张手机、平板横竖屏原图以及实现和控件表。Apple 当时签名版本仍为 86。26 组共 157 项，122 项按功能和交互对齐，35 项保留平台或协议差异，可按 [控件表](android-v2-controls.json) 的 `platform` 状态逐项查看。

## 这次核对了什么

| 控件 | Android 行为 |
| --- | --- |
| M26.6 进入 | 前台桌面已收到首帧并且没有其他输入面板在编辑时才可打开。保留普通桌面与兼容工具栏各自的入口。 |
| M26.7 说明 | 右上外距 6 dp，宽度上限 262 dp，圆角 16 dp，标题与按钮之间 2 dp。窄屏可换行。安卓沿用原生主题的面板底色与强调色。 |
| M26.8 准星 | 只在有光标位置时占位，定位到像素中心，保持已有的较高倍率。「仅显示」可用。 |
| M26.9 调节 | 两个放大镜图标、等宽百分比和半倍步进。捏合可连续调整。在 1 倍禁用缩小，在 4 倍及以上禁用放大。保留进入前已有的更高倍率。 |
| M26.10、11 退出 | 「还原」回到 1 倍居中，「完成」保留当前视口。都收起面板。 |
| M26.12 手势 | 本机视口直接处理平移与双指缩放，双指初始间距至少 4 dp。切换手指数时重建基准。移入面板空隙、画布或面板尺寸变化、取消触摸或失焦时结束旧手势。 |

[SessionChromeParityTest](../../tests/android/tablet/SessionChromeParityTest.java) 覆盖手势隔离、定位、倍率边界及面板显隐。[MobileWindowRangeTest](../../tests/android/tablet/MobileWindowRangeTest.java) 用两种方向及密度、四档字号、三种用途、两套主题和每次 28 步缩放窗口，检查兼容工具的热区、图标和边界。225 项 Android 界面测试通过。另在 277 个布局状态记录 6,113 个可见动作，最小触控边长 44 dp。离线检查使用合成桌面，不能代表真机键盘、系统读屏或跨机连接的表现。

缩放样图由真正的 OfficeDesktopView 合成 1920 × 1080 测试画布。390 × 844、844 × 390、820 × 1180、1180 × 820、320 × 568 五种尺寸都在适配和放大边缘之间取样，检查 200% 时能看到桌面、还原后同一点回到黑边。未读取真实设备。

补丁重建树为 `21a741c8a84c49e3f17b01bad6e26188d586735e`，补丁 SHA-256 为 `1067a59bea686adbf5a5d6b5bba884c241fe875c3f4592542a7fd8773b0cb017`。与 RC 28 相比，改动限于版本号、OfficeActivity、LocalZoomDialog、OfficeDesktopView 和 DesktopViewport。配对、传输、文件权限及按键协议不变。

[安装与使用](../release-android-0.15.0-rc.29.md) · [兼容工具栏](windows-apple-android-rc28.md) · [会话标签和配对](windows-apple-android-rc27.md) · [Apple 87 复核脚本](windows-apple-check-87-android29.md)
