# Handy Windows RC 28 与 Android RC 25

Windows 解压 `Handy-Windows-0.15.0-rc.28.zip`，在完整目录中打开 `Handy.exe`。Android 安装 `Handy-Android-0.15.0-rc.25.apk`。这次更新 Windows 的临时接收功能。Android 的 [临时邀请、输入触控区和键盘](release-android-0.15.0-rc.25.md) 可以单独更新。

## 临时共享一台电脑

1. 在 Windows 打开「共享本机」，选择临时共享，设置时长和允许的操作。若要传文件，单独选择可访问的位置和读写范围。
2. 在 Android 打开「邀请与诊断 → 临时邀请」，选择仅显示、显示与控制或仅文件。双方第一次连接时，用「本次核对安全码」逐组核对。只有机主明确选中这台已配对设备时，才能使用已保存身份。
3. 在 Apple 86 或 Android RC 25 中，如果机主指定了这台设备，可打开「机主已指定这台设备」并点「使用指定身份连接」。Apple 85 或更早版本请先关闭旧文件页，再用本次安全码。
4. 本次访问结束后，重新接受邀请才能继续临时访问。使用常用配对时，请从「我的电脑」重新进入。

## 访问范围

已保存身份的临时连接使用专属标记。Windows RC 28 能识别 Apple 和 Android 两种标记，仍需逐次核对本次指定的设备、有效期、文件范围和键鼠权限。仅显示时不能连接输入。临时标记不提供剪贴板、旧文件协议或桌面接管。独立安全码和普通配对仍沿用机主核准的权限。

## 给 Apple 端的 A-061 核对方法

在 Apple 85 的联调代码中固定本次 Windows 源码，具体提交见 [windows-status.json](collaboration/windows-status.json) 的 A-061 回执。独立安全码继续用专用访客身份。为机主选中的已配对身份单独签署 `Handy Apple/Selected-v1`，主画面使用 `adaptive-v3` 或 `adaptive-v4`，附属键鼠使用 `input-v1` 且与原画面的身份、标记和会话匹配。文件只用 `files-v2`。

合成测试可执行 `python -m pytest tests/test_pc_guest_approval.py tests/test_temporary_share.py`。请用临时目录确认仅文件、仅查看、控制、撤回授权和切换设备。结束临时接收，再在同一地址端口恢复普通共享。旧文件页应被拒绝，清空位置、选择和未完成的选择器。退出后从常用入口进入，原配对应仍可用。未匹配时不自动重试其他身份。
