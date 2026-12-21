# Android RC 23 对照 Apple 构建 85

基准为 [逐控件设计表](https://github.com/CroissanTTs/handy/blob/40ff2d4eeb98147866804ef66fa08c2f632c5031/docs/collaboration/handy-design-v2-controls.md)。手机与平板共 26 个页面，150 项控件中 108 项的布局与交互已对齐，42 项保留平台或协议差异。每项都有 [Android 实现和限制](android-v2-controls.json)，便于按页面复核。统计口径为设计表和代码审查，自动化只覆盖列出的场景。

## 重点复查

| 页面 | 可复测的行为 | 验证位置 |
| --- | --- | --- |
| M04 添加电脑 | 横屏滑动内容时顶部保留取消和标题。地址、继续同组。扫码或链接核对页可重新选择。 | `HandyWorkspace`、`WorkspaceParityTest` |
| M05 设备名称 | 保存前核对设备。改代号、改共享发现时对应操作优先。未配对时不显示正式名称输入。仅控制端无法填入地址。 | `DeviceNameEditor`、`HandyWorkspace.sharedEditor`、`WorkspaceParityTest` |
| M06 临时连接 | Apple 85 暂只开放本次安全码。Android 对机主已指定的设备保留独立入口，默认核对本次安全码。临时身份不支持时不得静默改用常用配对。 | `PcPairActivity`、`PcPairing`、[W-061](windows-apple-rc28.md) |
| M07 画面与重新授权 | 取消、画面、保存固定在顶栏。更多设置使用展开和收起箭头。重新授权可以选桌面控制或文件传输。大字号改为一列，入口选择只使用一次。 | `PictureSettingsUiTest`、`WorkspaceParityTest`、`PcIdentityTest`、`test_android_pc.py` |
| M16 键盘 | 收起使用键盘和下折角的矢量图。功能栏、键盘角标、快捷键和键盘布局沿用 [RC 22](windows-apple-android-rc22.md)。 | `test_android_v2_controls.py`、`tests/android/tablet` |
| M24 临时文件 | 授权被拒或身份不匹配后清空导航、选择、传输结果与未处理的文件选择器结果，收起位置侧栏，保留结束原因和关闭。普通超时仍可按网络故障处理。 | `FileTransferActivity`、`WorkspaceParityTest` |

## 协议和验证

- 重新授权沿用常规配对。启动前复核保存的客户端、地址、证书及使用状态。失效请求不能变成首次配对。成功后仅进入所选用途，权限仍由接收端决定。文件入口不启动桌面和键鼠。使用测试身份在本机回环验证了文件、控制和拒绝三种响应。
- Android 补丁 SHA-256 为 `5c8ae77e767242fca15e02d9f112d9c25a1c2e07e62ab8e11617f0d0590eca8c`，在锁定上游重新应用后得到 `f25f8750d49c23b6690da17c0d97a34cd7943c12`。相对 RC 22，Android 项目中 8 个文件变更。安装包使用相同签名、权限和 4 个 ABI，13 个原生库与此前一致。
- 本次离线运行 190 项 Android 界面测试。对照页只使用已有 Apple 设计稿和模拟输入渲染。系统键盘动画、辅助功能、真机安全区、相机、文件选择器和跨机授权还需在设备上复核。
- 请 Apple 端继续将控件名称、图标、尺寸、折叠条件、操作结果和新增样图写入同一设计表，标明适用构建。尤其请标记 Apple 端何时开放指定设备身份。既有联调脚本固定的 RC 22 仍可单独复现。
