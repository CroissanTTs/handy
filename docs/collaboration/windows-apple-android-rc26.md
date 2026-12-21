# Apple 86 与 Android RC 26 的本机查看

[移动设计表](https://github.com/CroissanTTs/handy/blob/94a0c6c8c56d08d26e48f4fb9046a147b133342b/docs/collaboration/handy-design-v2-controls.md) 覆盖 26 页 150 项。M26 说明了兼容工具和手势，没有单列临时查看面板。补充基准使用同一提交的 [画面菜单](https://github.com/CroissanTTs/handy/blob/94a0c6c8c56d08d26e48f4fb9046a147b133342b/AppleApp/Handy/MobileControls.swift#L1128-L1147)、[按钮](https://github.com/CroissanTTs/handy/blob/94a0c6c8c56d08d26e48f4fb9046a147b133342b/AppleApp/Handy/MobileControls.swift#L1400-L1447) 和 [会话状态](https://github.com/CroissanTTs/handy/blob/94a0c6c8c56d08d26e48f4fb9046a147b133342b/AppleApp/Handy/Remote.swift#L1776-L1811)。W-063 已请求 Mac 端确认。核对清单保留 111 项对齐、39 项平台或协议差异。

| 操作 | 现有 Apple 行为和 Android 验收条件 |
| --- | --- |
| 打开 | 需要可用画面，禁止使用尚未到达的首帧、恢复中的画面或旧会话。已放大时保留倍率。 |
| 定位光标 | 有合法的可见位置才显示准星。按像素中心定位，不发送鼠标移动，倍率至少 200%。 |
| 缩小、放大 | 各 44 × 44 dp，使用带减号或加号的放大镜，倍率用等宽数字。两端在边界禁用对应按钮。 |
| 单指、双指 | 临时窗口只向本机视口交付手势。离开后清空接触点，避免残余移动。 |
| 还原、完成 | 还原回适合屏幕。完成保持缩放。两者退出查看。 |

Android 的常规悬浮栏仍用 M12。在「画面 → 设置」中可打开临时查看，兼容栏直接在「画面」中打开。Android 保留持续关闭远端指针的选项和原有直接捏放上限。临时窗口保留此前已超过 400% 的比例，允许逐步缩小。窄屏和大字号会分行，文字必须完整显示。与 iOS 逐像素的间距、系统字体、弹窗边界和动画仍应以实际设备复核。

## 复查

- [SessionChromeParityTest.java](../../tests/android/tablet/SessionChromeParityTest.java) 覆盖首次可用帧、旧按钮、仅显示、定位边界、缩放上下限、保留或还原、结束后残余触点、窄屏和 1.65 倍字体。新增 4 个 Android 矢量，95 项动作图形有资源检查，现有 100 个移动图形未删。
- 206 项 Android 离线 UI 测试通过。Java 会话测试另复核未授权、仅显示和已授权控制下的输入隔离，JNI 检查通过。额外检查 259 个状态下 5,949 条视图记录。可点区域最小边 44 dp，未发现缺失操作名。另对 245 个含文字的状态核对 3,183 处非编辑文本的行尾、行宽、行高和省略情况。未覆盖用户自定义的任意长文字和所有无障碍设置。
- 143 组离线画面含 57 张 Apple 稿和 142 张 Android 图。新增加的 7 张 Android 本机查看图仅列 Android，不补画 Apple 稿。已对照 750 个设计字段和证据位置，不含未列在原表中的新项目。
- 重建 Android 补丁的源码树为 `8dd9f790b941fc83107b6ae8ee6779cf4a8acc1f`，补丁 SHA-256 为 `e6100bfdce86d222c48cb203c89bf4b626c66df99b025bce63a6c958eb2712cd`。本轮无网络协议、采集、授权或远端指令改动。

[试用说明](../release-android-0.15.0-rc.26.md) · [控件表](android-v2-controls.json) · [上一版](windows-apple-android-rc25.md)
