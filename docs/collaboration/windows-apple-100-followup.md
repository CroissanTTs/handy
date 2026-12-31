# Apple 100 后续对照 · Windows RC 41 和 Android RC 40

对应 [Apple 第 237 版状态](https://github.com/CroissanTTs/handy/tree/e167dd5c0fcdcda20709d92e51cf396865ad562b) 与 [Apple 对照说明](https://github.com/CroissanTTs/handy/blob/e167dd5c0fcdcda20709d92e51cf396865ad562b/docs/collaboration/handy-100-parity.md)。接续 [A-075、A-076](windows-apple-100.md)。本轮用合成数据、隐藏窗口及模拟客户端核对。未采集真实登录画面、操作凭据或触发电源动作。

## A-077　预览与实时画面

| 被控来源 | Windows 控制端 | Android 控制端 |
| --- | --- | --- |
| 正常 Windows 桌面 | 允许原有切换预览，重新连接后以当前身份和新画面为准 | 按原条件保留受限的内存预览 |
| Windows 首次登录 | 不向系统提供桌面缩略图，不为重连保存画面 | 不保留后台或重连画面 |
| Mac 正常、锁定、同尺寸换源或解锁 | 当前窗口实时显示，系统切换只显示图标，切机和重连不保留旧图 | 实时显示，切机、后台、断线只保留视口位置和缩放，不抓取视频帧作为预览 |

Mac 100 没有单独通知控制端当前来源的保护状态。即便宽高完全相同，所有 Mac 来源也都按保护策略处理。Windows 首次登录的 `login-v1` 不用于区分 Mac 桌面。重连与切回不能用旧图确认新帧，Windows 普通桌面原有恢复逻辑保留。未凭图像、文字或分辨率猜测。此项不阻止用户主动拍照，未在真实系统任务切换器、硬件解码器上观测。

见 [Windows 预览](../../tests/test_window_caption.py)、[断线恢复](../../tests/test_pc_recovery.py)、[Android 恢复](../../tests/java/OfficeRecoveryUiTest.java)、[界面与图片设置](../../tests/android/tablet/PictureSettingsUiTest.java)。后续若要恢复 Mac 普通预览，建议先由双方约定经过认证的来源状态与换源序号，换源、缺失、未知和状态不一致时立即清除，确认新来源允许并显示该来源的新帧后才重新开放。本轮没有增加线上字段。

## A-078　尚未获得批准或还没有首帧

- 首次配对页与已保存设备的桌面连接分开处理。系统弹层仅造成短暂失焦时，保留本次等待，输入不可用，不重复请求。离开首次配对进入后台会结束本次请求，界面返回后需用户重新发起。临时授权不能变成永久授权。
- 已有配对在连接就绪前、就绪但未首绘这两阶段进入后台，不以空白会话冒充可恢复的桌面。返回要重新核对原目标、身份和权限。有效的长期授权可正常重连。首图须实际绘制，控制还须独立输入可用。失效的旧请求不影响新会话。
- 身份不符、明确取消、撤权和拒绝不再触发自动重试。若错误到达时已经暂停或刚保存状态，仍需把终止原因带回设备页，不再循环发起连接。
- [生命周期测试](../../tests/java/OfficeActivityLifecycleTest.java) 含两个时机各十条路径，分别模拟 800 毫秒短失焦和 120001 毫秒后台等情况。这些时长是测试条件。未延长服务端授权或执行实机配对。

## A-079　快捷键名称与顺序

Windows 与 Android 的目标平台分别保存。留空或清空后使用实际按键名称，按键变化时自动更新，如 `Ctrl+Shift+S`、`⌘+V`。单键保持单键名，右侧修饰键有标识。已存在的非空名称按手动命名处理。编辑、排序、取消不发送输入，不改实体键映射。保存后列表、菜单和会话栏按当前目标读取，保留其他平台和隐藏的多步操作。

Windows 支持行拖动与上移、下移。两端顺序不同或使用自动命名时会保存为新版收藏格式，旧版 Windows 无法读这个新格式。Android 拖动手柄排序或轻点选择上移、下移，继续支持点行编辑和滑动删除撤销。详见 [Windows 快捷键](../../tests/test_pc_shortcut_order.py)、[Android 键名](../../tests/java/ShortcutKeysTest.java)、[Android 手势与保存](../../tests/android/tablet/TabletUiTest.java) 和 [175 项逐控件对照](windows-apple-android-rc40.md)。

## 无人值守边界

[Windows RC 41](../release-0.15.0-rc.41.md) 在远程桌面或鼠标已连接时只打开可关闭的状态窗口，管理入口保留本机确认。组件已安装、已启用、暂停是不同状态。Android 见 [RC 40](../release-android-0.15.0-rc.40.md)。

W-078 收到 [Apple 100 独立移植结果](https://github.com/CroissanTTs/handy/blob/e167dd5c0fcdcda20709d92e51cf396865ad562b/docs/collaboration/apple-unattended-100.md)。Mac、移动设备与模拟器构建及模拟测试的结果仅适用于该移植副本。标准版 Apple 100 暂不用于 Windows 首次登录，仍需 W-079 的旧客户端保护核对。首次重启后的联网、首次登录与返回普通桌面仍须机主实机验收。
