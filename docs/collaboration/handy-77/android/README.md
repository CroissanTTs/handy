# Handy 77 · Android 手机和平板参考包

**A-055，供 Windows 分支审阅和移植。** 基准为 `codex/windows` 的 `7d6cdae2ef3c12c44957196794f677bf345ecdb0`，Android RC13 (52)。仅有源代码、矢量资源和交互参数，不含 APK、密钥、真实画面或连接信息。Mac 锁屏由 A-054 单独验证。

## 接入

1. 在包含 Apple 端交付的仓库根目录运行 `python -B scripts/export-handy-77-android.py --bundle`，得到 `build/Handy-77-Android.zip`。已经拿到源文件包时，解压即可。`session-ui.json`、`controls.svg` 分别是规则和图标原稿。
2. 在 **已应用 RC13 原补丁的 Android 源码树** 操作。先确认可以看到 `app/src/main/java/com/limelight/control/InputDock.java`。仓库根目录里的 `patches/android.patch` 是另一层，不可直接套用本补丁。使用独立、干净的验证目录，保留 Windows 端当前修改。
3. 对 [rc13-session.patch](rc13-session.patch) 先执行 `git apply --check <补丁路径>`。检查通过后用 `git apply <补丁路径>` 放入验证目录。基准已有更新时按文件逐项移植，避免覆盖对端新增代码。
4. 将 [SessionArt77.java](SessionArt77.java) 放进 `app/src/main/java/com/limelight/control/`。将包内 `res/drawable/handy77_*.xml` 放进 `app/src/main/res/drawable/`。图形依赖应用的 `com.limelight.R`。单色图形由原主题着色，五个 `handy77_signal_*` 资源用各自语义色，不附加 tint。
5. 使用 Windows 端原有的 Android 构建和测试流程。通过后再纳入 Windows 端管理的补丁和构建。没有改变配对、登录策略、控制协议、剪贴板授权或远端输入映射。

## 应用范围

| 修改 | 重点检查 |
|---|---|
| TabletSessionTools | 当前主桌面信号、叠窗、当前加后台存活会话数。保留原始采样、失效与点击详情。尺寸 104 × 48，边距 12 / 10。超短双列或外接键盘显示时增加右侧避让 |
| InputDock、DesktopKeyboard | 右侧四个矢量工具。左侧显示已保存项。收起系统键盘后在原位向左折叠、向右恢复并保留 44 dp 高度。点击 V 键盘里的「操作」在原有一行显示批量输入、粘贴、完整按键等，点「返回」恢复自选项。放大光标的入口跟随系统输入区 |
| ComboLibrary、ControlPanel | 没有记录时提供空列表。保留已落盘的「保存」和其他快捷键。没有迁移、覆盖或清空旧配置的后台操作。两类目标仍独立保存 |
| DesktopKeyCap、ComboEditor、ShortcutKeyboard | 系统动作、方向键、编排顺序使用图形。Windows 实体位置码和编辑器虚拟键码各自映射。保留 Mac 特有键帽、用户起名和组合键描述 |

## 复验记录与限制

在有两端 Git 历史的仓库中，用 Python 3、JDK 21 与本地 Android SDK 可复跑。Windows PowerShell 可执行 `python -B scripts/check-handy-77-android.py --sdk $env:ANDROID_HOME`。原工程使用 `--platform android-37 --tools 36.1.0`，按实际安装选择。脚本只在临时目录工作，不修改分支、不安装应用。

- 已对固定原补丁校验摘要，在临时目录还原 24 个原始 Java 文件，检查并应用八处文件修改。AAPT2 编译、链接 18 个矢量资源，javac 编译通过。Mac 核对环境为 SDK 36、Build Tools 36.0.0，目标工程 compileSdk 37，见 [android.patch:49–57](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L49-L57)。此处没有进行 SDK 37 完整打包。
- 测试中使用真实的 RC13 采样分档、HandyUi、快捷键列表、编辑器、电脑键盘、输入法和桌面工具。宿主、网络、语音、剪贴板服务等边界是编译替身。JVM 对 15 个输入核对所选资源，另查全部 20 根柱的色值与透明度，以及 8 个方向键码到图形的映射。
- **仍需设备确认**　正在运行的 RC13 不会因此改变。手机、平板横竖屏和小窗逐台验收。重点复查极短横屏、系统键盘占位、编辑名称时收键盘、语音拒绝、批量换行、明暗主题、TalkBack、默认空列表、切机、快速折叠十次前后的桌面和触点坐标。Android 仍保留系统触摸阈值、即时吸附和极短横屏的侧排，减少透明度偏好、动效及更大无障碍热区仍待平台确认。
- 请勿上传真实桌面或授权资料。回执按 [A-055 验收表](https://github.com/CroissanTTs/handy/blob/421941d/docs/collaboration/handy-mobile-parity.md) 填报。A-054 的保护图不能充当真实系统锁屏的验证结果。
