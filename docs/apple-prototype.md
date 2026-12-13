# Apple 双向桌面开发版

在 Xcode 打开 [Handy.xcodeproj](../AppleApp/Handy.xcodeproj)，选择 HandyMac 或 HandyMobile。工程直接引用本地 [Swift 包](../ipad)，无需安装 XcodeGen。修改工程结构时同步维护 [project.yml](../AppleApp/project.yml)，在 AppleApp 下执行 `xcodegen generate`。iOS 真机需在本地选择自己的签名团队。

## Apple 控制 Windows

1. 在可信局域网或已有的虚拟局域网启动 Windows 接收端。Apple 端输入 Windows IP 或主机名，选择工作模式，点击「连接」。如系统询问，请允许访问局域网。
2. 在两端核对本次安全码。仅在设备和安全码均符合预期时，在 Windows 点击允许，再在 Apple 点击「安全码一致，保存并连接」。私钥和叶证书指纹保存在钥匙串，已配对地址列表保存在本地偏好设置。指纹变化会中止连接。先独立核实主机身份，再决定是否移除旧记录。
3. 显示模式在收到完整画面后进入桌面。点击或拖动画面，打开触控板使用右键和滚动按钮。键盘区支持已确认的文字和常用快捷键，发送回车为独立动作。仅显示模式在本地禁用输入。仅控制和纯文字输入使用独立 controller 角色，在 state 就绪后开放操作。
4. 点击「断开」结束，断线后可手动重连。移除本地配对不会撤销对方记录。要撤销授权，请在 Windows 端移除该设备。

## Windows 控制 Mac

需要 macOS 14 或更高版本。Mac 控制端和合成预览支持 macOS 13 起。

1. 在 HandyMac 共享区授权「屏幕录制」。如需远端键鼠控制，在「系统设置 / 隐私与安全性 / 辅助功能」允许本开发版，按系统提示重新打开应用，再勾选键鼠选项。
2. 在可信网络点击「开始接收」。服务在 TCP 47993 等待连接，默认仅查看。Windows 端输入 Mac 地址并请求配对。核对安全码后由 Mac 本机用户批准。反向授权独立于正向配对。
3. 本轮只允许一个已批准的公钥，每次启动接收服务须重新授权。已绑定的 Windows 端如收到未授权提示，请选择重新授权。停止接收即断开并清除本次授权。不要将端口映射到公网。
4. 使用主屏幕原始像素尺寸。没有更改显示模式。单边上限为 4096，总像素上限为 8,847,360。首版每次等待上一帧确认后再采集一帧 JPEG，间隔至少 250 毫秒。未接入反向 PNG 增量和视频编码。Windows 查看器的 Mac 模式可将左 Ctrl 作为 Command，右 Ctrl 仍为物理 Control。

## 验证和限制

```bash
bash scripts/check-apple.sh
swift run --package-path ipad HandyPreview
# 以下在仓库根目录的 Python 3.12 虚拟环境中执行
python -m pip install pytest cryptography Pillow av==17.0.1
python -m pytest -q scripts/test_apple_loopback.py
```

Swift 普通测试使用 [合成画面](protocol/pc-v3-fixture.json) 和 [五段合成会话](protocol/pc-v3-sessions.json)。两项需要对端的 XCTest 由 Python 脚本单独启动，使用回环地址、临时身份、合成画面与模拟输入。脚本不读取真实屏幕、剪贴板或钥匙串。HandyPreview 仍是离线校准工具。

当前客户端使用 office、原分辨率、JPEG 和 PNG。逐包应用增量，界面只保留最新待显示完整帧。ACK 表示主线程已接收完整画面。诊断值区分首帧解码完成、最近一包解码、服务端编码和应用层累计字节，不代表屏幕实际呈现时刻或端到端延迟。真机权限、网络中断、物理键位、拖拽、滚动、清晰度、实际帧率和延迟仍需独立验收。设备发现、自动恢复、完整实体键盘转发、双指滚动、文件、剪贴板和 H.264 仍在开发计划中。
