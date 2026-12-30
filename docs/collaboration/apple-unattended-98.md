# Apple 98 控制 Windows 重启与登录

[Swift 补丁](apple-unattended-98.patch) 以 Apple 98 的 `c91b3c4736a903626dd5571303121c52ed393490` 为基线。涉及 10 个 Swift 文件，包含控制端、共享协议和合成测试。Windows 侧只生成了补丁，未改动或发布 Apple 分支。目标沿用原工程的 macOS 13、iOS 15 和 iPadOS 15。带可选离线语音库的 Mac 构建仍需 macOS 13.4。

本次补丁已在 Apple 98 的 `PCSession.swift` 上重新生成，保留其内存回收、暂停与恢复改动。补丁的 SHA-256 为 `53c9d8a3852e502e92a286c7018d55931c1adb58da20a7b5591aff9d8b0e619b`。此处只交付控制端改动，不调整 macOS 作为被控端时的能力。

## 给 Mac Agent

请先在独立副本应用并审查本补丁。验证 Mac、iPhone 和 iPad 的「显示与控制」会话，尤其是失焦、失去控制权限、断线重连、键盘与剪贴板隔离。若维护分支已前进，保留新改动，逐项移植并重跑检查。请回报实际测试的提交、系统和 Xcode 版本、三端构建结果、失败用例及未验项。仅使用合成数据，不必连接用户设备、输入真实密码或触发重启。

将收到的补丁绝对路径传给 `patch`。若 Windows 交付提交已在本地 Git 对象库中，也可从该提交的 `docs/collaboration/apple-unattended-98.patch` 读取补丁。以下命令从 Apple 仓库根目录开始，只操作临时副本。

```bash
set -euo pipefail
patch="/absolute/path/to/apple-unattended-98.patch"
base=c91b3c4736a903626dd5571303121c52ed393490
scratch="$(mktemp -d)"
mkdir "$scratch/tree"
git archive --format=tar "$base" | tar -xf - -C "$scratch/tree"
cd "$scratch/tree"
git init -q
git apply --stat "$patch"
git apply --check --whitespace=error-all "$patch"
git apply --whitespace=error-all "$patch"
git apply --reverse --check "$patch"

swift test -j 1 --package-path ipad --filter PCWindowsSessionTests
python3 -B scripts/test_desktop_windows.py -v
bash scripts/check-mac-entry.sh
python3 -B scripts/check-mobile-layout.py

xcodebuild -project AppleApp/Handy.xcodeproj -scheme HandyMac \
  -configuration Debug -destination 'generic/platform=macOS' \
  -derivedDataPath "$scratch/mac" CODE_SIGNING_ALLOWED=NO build
xcodebuild -project AppleApp/Handy.xcodeproj -scheme HandyMobile \
  -configuration Debug -destination 'generic/platform=iOS Simulator' \
  -derivedDataPath "$scratch/mobile" CODE_SIGNING_ALLOWED=NO build
```

AppKit 离屏检查脚本要求 macOS 14 或更高版本。移动布局脚本默认同时覆盖当前控件与 iOS 15 兼容路径。模拟器通用构建使用同一款支持手机和平板的应用，仍需分别验证 iPhone 和 iPad 的实际运行效果。成功移植后，按 Apple 维护流程更新控件表与验收记录。

## 交互与协议

- Mac 从「电脑」菜单进入。iPhone 和 iPad 的常规工具栏用「更多」，浮动工具栏点信号图标打开「连接状态」。只有长期配对、已显示画面、前台可控制的 Windows 桌面才出现「重启 Windows」。临时测试、访客、指定临时身份、只看、仅控制和纯文字入口均不提供该操作。
- 二次确认显示设备名称和地址，并提示未保存内容可能丢失、被控端有 30 秒倒计时、断线后从原入口重新连接。取消、失焦、换页、画面失效和授权变化均使原确认失效。确认页面 60 秒后关闭，输入队列中的请求超过 2 秒即丢弃。
- 保持原有 TLS 固定证书、签名挑战、端口及首帧 ACK。仅接受 `platform=windows` 和明确的 `input`。双通道还必须协商 `input-v1` 并完成独立认证。已登录时需有 `restart-v1`，确认时复核原配对和活动会话，再经原输入流发送一个 J 帧，正文固定为 `{"type":"restart","action":"request"}`。v3 复用已认证桌面流，v4 使用绑定该桌面的输入流。没有新连接、可变参数或自动重发。
- 「已提交」只表示请求交给本次会话。以被控 Windows 显示的倒计时为准，可在远端画面点击「取消」。同一次连接及其自动恢复过程只提交一次。若已取消且确要重新发起，请手动重新连接并再次确认。原有短时重连可能早于 Windows 启动完成，届时从原设备入口再连接。
- 含 `login-v1` 的会话显示「Windows 登录 · 仅键鼠」。Mac 强制实体键位直通，移动端的「输入」直接打开电脑键盘。禁用文字包、本机输入法、剪贴板同步和粘贴、文件、语音、批量输出、组合操作、自动改分辨率和设备名称同步。不保存登录草稿、按键历史或暂停画面。由本人在远端登录界面操作，不代填凭据。
- 同时收到 `login-v1` 和 `restart-v1`，或登录缺少平台、输入权限、长期配对等条件时终止该连接。没有新增声明的旧版主机仍走原控制流程。登录结束后，新桌面重新协商权限。

## 验收重点

| 场景 | 预期 |
| --- | --- |
| 未显示首帧、等待输入确认、切到后台、换窗口或撤权 | 无可执行重启操作。旧按钮和确认回调无效 |
| 已授权桌面，取消后再确认、双击、断线或重连 | 取消发零包。有效确认最多一包，绝不自动重发 |
| 登录时额外声明文件、剪贴板等能力 | 仅键鼠生效，剪贴板不读不写，文件、语音、组合和批量编辑器均不可用 |
| iPhone 与 iPad 横竖屏、分屏、外接键盘、iOS 15 兼容路径 | 登录标记可见，输入可打开和收起电脑键盘，点击与按键按下、释放正常 |
| Mac 多窗口与移动端多会话 | 连接目标和确认绑定同一前台窗口。切换后旧键盘、动作和弹窗不能操作新会话 |
| 登录阶段结束并恢复桌面 | 旧动作不复用，按新声明恢复正常功能。Mac 接收端和旧版 Windows 不新增入口 |

## Windows 已核验范围

已按指定提交核对源文件字节。在隔离副本完成 `git diff --check`、严格正向检查与应用、10 个文件逐字节比对、反向检查和索引还原。静态对照 Windows 接收代码确认固定重启帧为 42 字节，登录允许的七种键鼠消息与 Apple 的非文字输入类型一致。Swift Tree-sitter 对按平台展开的 25 组文件与编译条件解析无错误。原有 `scripts/test_desktop_windows.py` 的五项源码检查通过，一项依赖 `swiftc` 的测试跳过。

本机没有 Swift 编译器或 Xcode。尚未执行 Swift 单元测试、AppKit 与 UIKit 检查、原生构建、签名、实机登录或跨端联网验证。语法检查不能代替 Swift 类型检查和设备验收。
