# 在 Mac 上接续 Handy 开发

> [Swift 包](../ipad/) 已包含本地预览、协议封包、坐标映射和测试。Mac、iPad、iPhone 的联网控制与文件传输还在开发计划中，详见[跨平台开发与验收清单](roadmap.md)。

第一阶段要在 iPad 上查看 Windows 桌面，同时用 Android 手机控制 Windows 光标。两台移动设备各自连接 Windows，分别获得授权。GitHub 用于同步开发，设备间通信走可信局域网或现有虚拟局域网。

| 设备 | 第一阶段用途 | 会话角色 |
| --- | --- | --- |
| Windows | 采集桌面、发画面、执行输入 | 接收端 |
| iPad | 播放完整桌面画面、显示光标 | `display` |
| 安卓 | 遥控器、触控鼠标 | `controller` |

## Windows 侧交付

- [x] Office v3 支持同一台 Windows 上的一条显示连接和独立鼠标连接并存。双连接、角色约束和按键释放有 Python 回环测试。
- [x] 安卓「鼠标 → 遥控器」可切换校准参照为 iPad。切换会释放按键，并从中心重新开始校准。
- [x] [`ipad/`](../ipad/) 包含 Swift Package、协议封包、桌面比例和光标的坐标映射、SwiftUI 画面容器、合成画面示例与测试。
- [ ] iPad 配对、真实网络画面和真机协同待在 Mac 完成。iPad 示例里的校准点是本地预览。

## Mac 上的第一个构建

需要 macOS 13+、Swift 5.9+ 及带有 iOS Simulator SDK 的 Xcode。首次运行 Xcode 时先完成组件安装。已克隆项目的开发者从仓库根目录的 `bash` 命令开始。

```bash
git clone https://github.com/CroissanTTs/handy.git
cd handy
bash scripts/check-apple.sh
swift run --package-path ipad HandyPreview
```

检查脚本运行 Swift 测试、编译 Mac 预览并用 iOS 模拟器 SDK 检查 Swift 源码。预览窗口展示本地合成桌面，按「预览校准」循环切换中心、左上角和右下角。缩放窗口时确认三个点落在画面内。结束预览后，执行 `open ipad/Package.swift` 在 Xcode 中继续工作。

### 在 iPad 或 iPhone 模拟器中打开界面

1. 仓库中暂未包含 iOS App 工程。在 Xcode 建一个 iOS SwiftUI App，最低版本设为 iOS 16，把项目放在仓库根目录下的 `AppleApp/`。将 `ipad/` 作为本地 Swift Package 依赖并给 App target 加入 `OfficeDisplayCore`。把 [`LANRemotePreviewApp.swift`](../ipad/Example/LANRemotePreviewApp.swift) 加入 target，保留这一个 `@main`。
2. 选 iPad 或 iPhone 模拟器启动示例。切换横竖屏，核对桌面比例、黑边和校准点。
3. 加入真实网络功能时，为 target 设置 `NSLocalNetworkUsageDescription`。用实体设备核对局域网授权、Windows 配对和重连。模拟器适合先验证布局和解码，传感器操作、校园网和实时画面用真机验收。

[Xcode 模拟器与真机运行](https://developer.apple.com/documentation/Xcode/running-your-app-on-simulated-or-physical-devices) · [Xcode 本地 Swift Package](https://developer.apple.com/documentation/xcode/organizing-your-code-with-local-packages) · [Apple 局域网权限](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy)

## 原生连接实现顺序

建议第一项任务是用同一个 Apple 设备身份打通首次授权、桌面和文件连接。先阅读 [Windows 电脑配对](../windows/pc_pairing.py)、[主控端](../windows/pc_client.py)和[文件传输](../windows/file_transfer.py)，验证是否可以共用现有 Ed25519 授权流程。当前 [OfficeWire](../ipad/Sources/OfficeDisplayCore/OfficeWire.swift) 仅实现下方 Android 兼容方案的部分封包，没有注册设备或建立 TLS 连接。两种认证消息不能混用。

1. **设备身份。** iPad 创建独立 RSA 身份并将私钥保存在 Keychain。从 Windows 二维码取得主机指纹，要求 Windows 本机确认此设备，绑定当前请求及客户端证书。把已批准证书接入现有 Windows 授权与吊销流程。开发期使用合成身份做回环测试。
2. **会话。** 使用 TLS 1.2+ 直连主机 TCP 47993。握手阶段核对实际叶证书，使用其 DER SHA-256 校验 `hello.host`。用 iPad 私钥以 RSA PKCS#1 v1.5 和 SHA-256 签名 `LRO1\n<host>\n<nonce>`。依次发送 `auth` 与 `config`，处理 `ready`、实际 `state` 尺寸、错误和掉线，收到 `ping` 后及时发送 `pong`。生产握手实现还须严格校验 JSON 键、报文类型和读写时限。
3. **第一幅和后续画面。** 初版请求 `role=display, strategy=office, display=true, adapt=false, video=false`。先解首帧 `V` JPEG，再实现 `F` 的 PNG、缓存引用和滚动复制。按序验证序号与尺寸，完整批次到齐后提交到屏幕，并同步光标的位置和可见状态。保留 Windows 原分辨率，iPad 等比完整显示。H.264 留到办公链路通过验收后。
4. **显示权限。** 当前 v3 的 `display` 角色还供安卓桌面控制使用，主机会接收其键鼠输入。iPad 第一版客户端只发连接与保活报文。若要求 Windows 强制 iPad 只能看，按已授权设备身份加服务端权限，并由 Windows 拒绝这类设备的输入报文。
5. **三点配合。** 手机选择「参照：iPad」，启用传感器。等 iPad 上的 Windows 光标实际出现在目标位置，将手机顶端对准该点，再点手机上的确认。顺序为中心、画面左上、画面右下。以实际画面边缘为准，略过黑边。换站位、移动 iPad 或改变其窗口或方向后重新校准。实机联调再决定是否加入显示端校准标记及几何变化提醒。

实现参照 [Windows 会话](../windows/office_server.py)、[图块编码](../windows/office_delta.py)、[媒体切换](../windows/office_adaptive.py)、[多连接与角色回环](../tests/test_office_session_v3.py)。安卓解析和配对流程随 [Android 补丁](../patches/android.patch) 一起提交。

## 真机验收清单

- [ ] iPad 首次需 Windows 批准，拒绝、证书不匹配、撤销后都无法继续看画面。
- [ ] iPad 持续刷新办公页面，安卓同时操作。手机进入鼠标页时 Windows 保持当前分辨率。
- [ ] 依次确认三点后，点中画面中心及四角附近的测试目标。按住左键拖拽、松手、右键和滚动都能在 iPad 画面上看到结果。
- [ ] iPad 旋转或移动后能重新校准。iPad 短暂离线时手机仍可控制 Windows，手机断开时 Windows 释放其按键，iPad 继续显示。
- [ ] 先在普通局域网通过，再使用三台设备各自加入的同一虚拟局域网复测。记录首屏、持续刷新、操作延迟和流量。

## Windows 与 Mac 同步

两台电脑各自克隆同一仓库。开始一项新工作前，在工作区干净时更新 `main`，再从它创建分支。下面以 Apple 配对为例。

```bash
git switch main
git pull --ff-only
git switch -c feature/apple-pairing
```

提交后用 `git push -u origin feature/apple-pairing` 共享分支，通过 PR 合并。另一台电脑可用 `git fetch origin` 和 `git switch --track origin/feature/apple-pairing` 首次接手。运行数据、配对证书、私钥、日志、安装包和签名文件都留在本地。

Windows 端改动放在 `windows/`，Apple 共享代码和测试放在 `ipad/`。如需对照 Android 实现，安装 Python 3.10+ 后在仓库根目录运行 `python3 scripts/prepare.py --android-source-only`。生成的 `android/` 是独立的上游工作目录，外层 Git 忽略它。修改 Android 后须将新增源文件和已有改动一起导出至 `patches/android.patch`，核对文件清单，避免导出签名、依赖或生成物。提交前在干净副本验证还原。
