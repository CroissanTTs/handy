# iPad 先连 Windows，安卓手机当遥控器

第一轮只用三台设备。iPad 和安卓手机分别向 Windows 建立加密连接，双方各自授权。Mac 用于编译、签名和调试 Apple 客户端，运行时可以关机。无需先打通 iPad 到 Mac，也无需新增服务器。

| 设备 | 第一次选什么 | 在哪里看结果 |
| --- | --- | --- |
| Windows 完整版 | 打开 `Handy.exe`，在接收页点「开始接收」 | 地址、二维码和新设备授权 |
| iPad | 「连接电脑」选「仅显示」 | 全屏桌面和 Windows 光标 |
| 安卓手机 | 同一台 Windows 下选「鼠标 → 遥控器」 | 按提示对准 iPad 实际画面三点 |

## 在 Mac 准备 iOS 15.0 与 iPadOS 15.0 版本

本分支的 `ipad/` 是协议与布局预览。完整 App 在 Apple 分支。本次把构建 39 的工程、依赖、设备检查脚本、布局和扫码路径一起调整为最低 15.0。此前导出的 16.0 安装包不会自动兼容 15.0。

- 已收到整合工程压缩包时，解压后进入包含 `AppleApp` 的目录，直接跳到「编译和安装」。包内已含补丁，不能重复打。
- 通过 Git 接手时，在新目录执行以下命令。补丁对应 `codex/apple` 的 `afccd2c443587bb11c8e2747eebb33e7f4c807c7`。保留自己的开发分支，先验证这份基线。若未来将它移到更新的 Apple 提交，先核对差异。

```bash
git clone --branch codex/apple https://github.com/CroissanTTs/handy.git handy-ios15
cd handy-ios15
git switch -c local/ios15-build39 afccd2c443587bb11c8e2747eebb33e7f4c807c7
git show origin/codex/windows:patches/apple-ios15-build39.patch > .git/handy-ios15.patch
git apply --check .git/handy-ios15.patch && git apply .git/handy-ios15.patch
git diff --check
```

### 编译和安装

选择同时支持 **15.0 部署和真机调试** 的 Xcode，例如 Xcode 26.5。Xcode 27 系列仍能生成以 15.0 为目标的应用，但其设备调试支持从 17 开始。先根据本机 macOS 版本核对 [Apple 的 Xcode 兼容表](https://developer.apple.com/xcode/system-requirements)。

```bash
bash scripts/check-apple.sh
python3 scripts/build-mobile-local.py --check-target
python3 scripts/check-mobile-layout.py
open AppleApp/Handy.xcodeproj
```

1. 第一条运行 Swift 检查，第二条生成未签名的 arm64 设备构建并检查最低系统与设备族，第三条检查布局。先测标准版。附加的离线语音库也要兼容 15.0。
2. 在 Xcode 选 `HandyMobile`，设置本机签名团队，选择接好的 iPad 并运行。此路径无需先打包或启动 HandyMac。开发证书、描述文件、配对信息和设备标识只留在本机。
3. 允许 iPad 的局域网访问。扫码仅在需要时允许相机。15.0 和不支持新扫描器的设备使用 AVFoundation。无法扫码时直接填写 Windows 地址，默认端口为 TCP 47993。iOS 的附近发现依赖 Bonjour，Windows 没出现时不必一直等搜索。

## 首次连接与协同

1. Windows 在「共享本机 → 常规共享」中开始接收。若使用 Tailscale，选择这台 Windows 的虚拟局域网地址。临时共享限定单台对端和接收时长，三设备组合请使用常规共享。 若在同一个可互访的 Wi-Fi 或有线局域网，可在 Windows 点「Apple 发现」并确认所选地址。Apple 端打开查找后也可直接从列表选择。
2. iPad 扫码或输入 Windows IP，选择「仅显示」并连接。Windows 首次常规授权预选四项。只测画面时，机主取消键鼠、文件传输和剪贴板，再核对两端安全码并允许。iPad 如显示确认提示，按提示完成核对。指纹变化先在两端核验。若校园网代理影响握手，可在网络允许的前提下勾选「为此地址优先直连」。此选项只对当前地址生效。
3. 先用静态文字、滚动、窗口视频测试 iPad 的持续刷新。保留 Windows 原分辨率，用双指缩放检查边缘。iPad 允许输入、文件或剪贴板之前，单独验证显示。
4. 安卓在「鼠标」入口选择遥控器和 iPad 参照，依次对准画面中心、左上和右下。以 Windows 内容边缘为准，忽略留黑。移动 iPad、改变方向或更换站位后重做校准。无需在安卓再开一条桌面视频。
5. 在 Windows「设备与权限」中为这台 iPad 开启键鼠，iPad 断开后选择「显示与控制」重新连接，单独验证 iPad 的左键、右键、拖拽、中文输入和键盘弹出布局。按需验证文件授权、上传和多选下载。最后再扩展到 iPad 连接 Mac。

## 验收边界

- [Windows 回环用例](../tests/test_ipad_windows_session.py) 使用合成身份、画面和输入，覆盖首次拒绝与批准、仅显示、安卓同时控制、三点校准、断开释放、重连和独立输入。Apple 使用 PC 身份与握手，安卓保持自己的授权，两条连接无需共享私钥。
- Windows 侧测试无法代替 Swift 编译、签名、相机、局域网授权和 iPadOS 15.0 真机。上机时分别记录首屏耗时、持续显示、旋转和后台重连。测试一端断开时另一端是否如常工作，并确认撤销后无法重连。
- Android 的 60 Hz 协商在 Windows 完整版与新版安卓间生效。Apple 首轮验收继续使用 PC 协议，不据此推断 iPad 已达 60 帧。
