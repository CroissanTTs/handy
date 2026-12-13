# 在 Mac 上接续 Handy 开发

> 现有 macOS、iPhone、iPad 工程支持电脑端 Ed25519 配对和办公桌面原型。见 [运行与验证](apple-prototype.md)。下文保留原型设计背景和真机验收要求。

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

打开 [Handy.xcodeproj](../AppleApp/Handy.xcodeproj)，选择 HandyMobile 和目标模拟器。检查未连接时只显示设备与连接状态。局域网授权、Windows 配对、传感器和实际操作延迟须单独在真机验收。

[Xcode 模拟器与真机运行](https://developer.apple.com/documentation/Xcode/running-your-app-on-simulated-or-physical-devices) · [Xcode 本地 Swift Package](https://developer.apple.com/documentation/xcode/organizing-your-code-with-local-packages) · [Apple 局域网权限](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy)

## 协议入口

电脑端认证使用 [PCProof](../ipad/Sources/OfficeDisplayCore/PCPairing.swift) 和 [PCSession](../ipad/Sources/OfficeDisplayCore/PCSession.swift)。原 [OfficeWire](../ipad/Sources/OfficeDisplayCore/OfficeWire.swift) 的 RSA 辅助函数保留给旧协议。两种身份不可混用。显示端禁用输入是本地选项，Windows v3 的 display 角色本身允许输入。

**三点配合。** 手机选择「参照：iPad」，启用传感器。等 iPad 上的 Windows 光标实际出现在目标位置，将手机顶端对准该点，再点手机上的确认。顺序为中心、画面左上、画面右下。以实际画面边缘为准，略过黑边。换站位、移动 iPad 或改变其窗口或方向后重新校准。实机联调再决定是否加入显示端校准标记及几何变化提醒。

## 真机验收清单

- [ ] iPad 首次需 Windows 批准，拒绝、证书不匹配、撤销后都无法继续看画面。
- [ ] iPad 持续刷新办公页面，安卓同时操作。手机进入鼠标页时 Windows 保持当前分辨率。
- [ ] 依次确认三点后，点中画面中心及四角附近的测试目标。按住左键拖拽、松手、右键和滚动都能在 iPad 画面上看到结果。
- [ ] iPad 旋转或移动后能重新校准。iPad 短暂离线时手机仍可控制 Windows，手机断开时 Windows 释放其按键，iPad 继续显示。
- [ ] 先在普通局域网通过，再使用三台设备各自加入的同一虚拟局域网复测。记录首屏、持续刷新、操作延迟和流量。

## Windows 与 Mac 同步

双方分别使用 codex/apple 和 codex/windows，按 Windows 分支 docs/collaboration/README.md 的规则用各自状态文件交接。真实设备信息、证书、私钥、日志、安装包和签名文件只留在本地。

Windows 端改动放在 `windows/`，Apple 共享代码和测试放在 `ipad/`。如需对照 Android 实现，安装 Python 3.10+ 后在仓库根目录运行 `python3 scripts/prepare.py --android-source-only`。生成的 `android/` 是独立的上游工作目录，外层 Git 忽略它。修改 Android 后须将新增源文件和已有改动一起导出至 `patches/android.patch`，核对文件清单，避免导出签名、依赖或生成物。提交前在干净副本验证还原。
