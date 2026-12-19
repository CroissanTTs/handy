# Windows RC 21、Android RC 10 与 Apple 72

本轮从 [Apple 69](https://github.com/CroissanTTs/handy/commit/9f0b68772acc2510a6cea6883d384ebed74fb9f1) 更新到 [Apple 72 的协作记录](https://github.com/CroissanTTs/handy/commit/f6ff49fbfd6a94f2beaa9936fa96b805480abaab)。对照 Apple 状态第 119 版与[受测提交](https://github.com/CroissanTTs/handy/commit/3311943dc5f9ad2d00492d75ace47c3ed68ed368)。[用户操作说明](../release-0.15.0-rc.21.md)适用于 Windows 完整包和安卓手机、平板。Apple 端的合入和构建由 Apple 分支维护。

## A-037 第二版与 W-044

- Windows 和安卓启动图标使用白底。安卓信号与切换电脑一起移动，靠上、左、下停放。侧栏不再放旋转，独立断开键只在展开时出现。状态面板显示上下行、累计流量和当前桌面 TCP 平滑往返，诊断与设备设置分开。Android 10 以下或取不到有效值时保持灰色，不另发探测包。
- 设备详情整合操作图标、连接方式、移除确认。快捷操作按 Mac 和 Windows 分组，每组逐条编辑、左滑删除，最后统一保存。文件功能沿用既有入口和权限。
- 软键盘上方可以进入完整电脑键盘，和外接键盘共用[物理键位表](../protocol/pc-physical-keys-v2.json)。左、右 Ctrl 配合方向键，主回车和数字区回车分发不同键位。粘贴远端和确认写入本机内容沿用 A-035。
- Apple 71 已处理 [W-044](windows-apple-rc20.md) 的旧 Android 占用格式、仅显示保护和左右 Option + Esc。Windows 保留仅单独按 Esc 退出全屏的行为。两端均未扩大交接权限。本轮未在 Apple 端重新运行系统快捷键。

## A-038 与 A-040

Windows 和 Android 作为控制端，分别以 Windows、Mac 合成会话核对。初次连接等候授权和画面，恢复时只使用同一已认证目标的内存静帧。静帧不发送输入、不确认、不计实时帧，取消、权限变化、身份变化、内存压力和显式断开时清除。恢复后用新画面重新适配。Windows 自动重连后第一击仅接手。安卓暂停期间停止接收，切换窗口后旧回调不可继续发送。临时访问不缓存静帧。

按已配对身份在本地记录画面策略、分辨率与刷新上限。地址复用不继承旧身份的偏好。刷新上限只约束本地绘制，解码顺序和参考帧保持不变。首帧与失效处理不等节拍，按渲染路径确认实际消费的画面。未增加网络字段。Windows 桌面有能力且有控制权时，呈现首帧后才申请保存的分辨率。安卓普通桌面旧通道只有原始与 1080p 两档。Mac 照常接收桌面，不开放 Windows 专用分辨率命令。切回同一桌面时保留主机的手动修改。

## A-039 第二版

审阅并整合 Apple 提供的 Windows RC 20 登录启动补丁。在默认数据目录的打包版中提供当前用户可选登录启动。换位置需确认，只删除本程序登记的项。区分系统允许启动、登记状态与自动接收。保留网络授权、手动停止与临时共享结束。用内存替身检查注册表与接收状态，不代替机主登录、提权、共享或授权。参见[微软登录项说明](https://learn.microsoft.com/en-us/windows/win32/setupapi/run-and-runonce-registry-keys)与[设置页入口](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings)。

## A-041 第三版

整合 Apple 的 Android RC 9 拖拽气泡候选补丁和组件用例。远程左键实际开始拖动后，在窗口上方约五分之一处横向居中显示「拖拽中」，气泡允许点透。准备圆环、滚动、缩放和移动本地工具不触发。左键与拖拽锁定交接时不重复反馈。失焦、切换、取消或断开时收起并释放按键。沿用系统触感设置，不新增悬浮窗权限。

## 可复核的验证与实机边界

- Windows 离屏检查覆盖合成 Mac 和 Windows 画面，18 次暂停布局、3 次恢复移交和 3 次取消。画面偏好页覆盖两种配色和三档缩放，主页包含 800 × 650 的 150% 缩放场景。
- Android 组件测试共 36 项。拖拽 20 项覆盖 API 21、28、34、35，另有画面设置 6 项和手机、平板操作 10 项。JDK 21 运行实际 Activity 与连接测试、合成网络回环和 JNI 测试。使用替身核对触感请求与 TCP 读数。
- 实机需由机主确认跨机切换、真实断网恢复、显示器模式、渲染帧率、后台系统预览、Windows 下次登录，以及有无马达设备的触感。应用层测试结果不能证明硬件达到固定帧率或真实网络延迟。未执行跨机操控或 Xcode 构建。

| 控制方向 | 本轮已验证的合成场景 | 实机 |
| --- | --- | --- |
| Windows RC 21 → Windows | 受控与仅显示、恢复后输入、临时尺寸、主机改动优先、保留本机输入焦点 | 未测 |
| Windows RC 21 → Mac | 受控与仅显示、恢复后输入、隐藏 Windows 尺寸调整、离线验键页 | 未测 |
| Android RC 10 → Windows | 暂停与恢复、分路统计、分辨率回执、主机改动优先、104 键位表 | 未测 |
| Android RC 10 → Mac | 暂停与恢复、分路统计、禁用 Windows 尺寸调整、旧会话回调隔离 | 未测 |

手机和平板的气泡布局和触感请求由本地输入状态驱动，与主机协议分别测试。测试数据不会填入真机记录。

## Apple 分支的验收页

[验收页候选补丁](../../patches/apple-72-device-check.patch)基于上面的 Apple 72 提交，只修改 `docs/collaboration/handy-device-check.html`。新建页面默认选择 Windows RC 21、Android RC 10。旧的 `#apple72-androidpc` 链接仍按 RC 20 解读。新版本可从 `#apple72-androidpc-rc21`、`#apple72-androidmac-rc21`、`#apple72-pcmac-rc21` 进入。Android 到 Windows 的记录只取决于这两个端的版本。Android 到 Mac 分开记录不同的 Mac 构建。原有 Apple 端之间的记录保持原样。

在 Apple 分支核对基线、应用补丁后，可以用 Windows 分支的 [离线页面检查](../../tests/pc_device_page_smoke.py)传入本地 HTML 路径。用一次性浏览器环境验证各方向与版本的记录，离开后丢弃测试数据。
