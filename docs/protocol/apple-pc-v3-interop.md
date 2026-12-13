# Windows 查看器验证 Mac 接收端

W-002 revision 1 的离线入口是 [四段 Mac 合成会话](apple-pc-v3-sessions.json) 和 [Windows 回放测试](../../tests/test_apple_interop_fixture.py)。样例由真实的 Swift MacReceiver 和 Windows Python Peer 在 Mac 回环网络中生成，使用一次性测试身份、合成画面和模拟输入。仅供协议验证。

## 先在 Windows 离线回放

在已安装项目测试依赖的仓库中执行。Apple 分支的文件可以用 `git show` 读取，也可以在临时目录中单独解出。下面的 PowerShell 示例使用临时副本，不切换当前分支，不覆盖 Windows 工作区。

```powershell
git fetch origin
$python = (Get-Command python).Source
$dir = Join-Path $env:TEMP ("handy-apple-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $dir | Out-Null
git archive --format=zip --output="$dir/fixture.zip" origin/codex/apple docs/protocol/apple-pc-v3-sessions.json tests/test_apple_interop_fixture.py
Expand-Archive "$dir/fixture.zip" -DestinationPath $dir
# 只使用当前提交已跟踪的 Windows 源文件
git archive --format=zip --output="$dir/windows.zip" HEAD windows
Expand-Archive "$dir/windows.zip" -DestinationPath $dir
Push-Location $dir
try { & $python -m pytest -q tests/test_apple_interop_fixture.py } finally { Pop-Location }
```

如果已经处于 Apple 分支，可直接执行 `python -m pytest -q tests/test_apple_interop_fixture.py`。回放包含四次独立挑战，测试会核对 Ed25519 身份和签名、通道、配对核对码、收发方向、JPEG 帧、点击后的光标变化、ACK、ping 和 pong。

| 会话 | 验证内容 |
| --- | --- |
| pair_denied | 拒绝后返回 denied，没有授权 |
| pair_allowed | 相同合成公钥使用新挑战签名，手动批准流程由回环测试模拟 |
| files_list | 独立 files-v1 会话，空目录、offset 0、more false |
| display_stop | display 角色，先 config 再 ready 和 state。四帧 128 × 64 JPEG，首帧光标 (17, 6)，模拟按下左键后为 (37, 12)。途中追加 config 和 video_error，最后仅光标更新为 (82, 23)，ACK 后 stop |

JSON 事件的 message 不含传输头，V 和 F 的 wire_base64 含四字节大端长度和类型。check 只供两端界面显示。文件数据本身不在样例中。

## 在 Mac 运行双向回环

在根目录执行 `python -m pytest -q scripts/test_apple_loopback.py`。依赖与 Xcode 入口见 [Apple 运行说明](../apple-prototype.md)。Python 端与 Swift 端只监听回环地址的系统分配端口，读写测试专用临时文件。逆向测试还会让 Windows Peer 在桌面连接存在时读取文件列表，检查独立通道。测试不申请屏幕录制或辅助功能权限。

## 可选的跨设备合成联调

只有两端本机用户在场时执行。无需开启屏幕录制、辅助功能或文件共享。

1. Mac 用户在 HandyMac 的「共享此 Mac」中打开「合成联调」，确认显示合成色块说明后点击「开始接收」。该模式在现有 TCP 47993 接收连接，限可信局域网或已加入的虚拟局域网。无需开放公网端口。
2. Windows 用户在「连接电脑」手动输入 Mac 的局域网或虚拟局域网地址，选远程桌面。已有旧授权时选重新授权。两端按真实设备配对流程核对安全码，由 Mac 用户点击同意或拒绝。如果主机证书变更，应先核实设备，禁止自动改绑。
3. Windows 应显示 960 × 540 的四色测试图。上方滑块随已确认的画面移动，下方白条表示收到的模拟事件，圆环跟随模拟光标。按键和文字只改变计数，不向操作系统发事件，不保存文本。
4. Windows 断开后，Mac 用户点击「停止接收并撤销授权」。再次接收需要重新批准。合成模式禁用文件访问。如需验证文件，停止合成模式后另选空传输文件夹，关闭「共享主屏幕」，重新启动和授权。

## W-003 会话能力与兼容性

Mac 在原有 ready 中追加可选字段 `platform` 和 `capabilities`。以下是带模拟输入和临时传输目录的**回环样例**。旧接收端可以不发这两个字段。查看器遇到空数组时应保留查看，关闭对应操作。

```json
{"type":"ready","width":128,"height":64,"tile":64,"codec":"adaptive-v3","fps_limit":24,"platform":"macos","capabilities":["input","files-v1"]}
```

| Mac 上的本次授权 | capabilities |
| --- | --- |
| 仅查看 | `[]` |
| 查看和键鼠 | `["input"]` |
| 合成联调 | `["input"]`，输入只送入合成图 |
| 查看和文件 | `["files-v1"]` |
| 查看、键鼠和文件 | `["input","files-v1"]` |
| 仅文件 | 拒绝桌面通道，没有 ready |

仅查看和允许控制都使用 `role=display`。Mac 在分发前检查是否允许输入，真实注入还检查本机授权和系统权限。每个文件通道都要重新签名。已批准设备另开 `clipboard-v1` 会收到 `-8`，不影响已有桌面。

Mac 暂不声明 `reconfigure`、`display-mode`、`clipboard-v1` 或 `h264`。旧版 Windows 在查看时重发合法的 display 配置（含画质、码率、适配或 viewport 请求）或上报 video_error，Mac 保留初始码率与原始分辨率，继续原有序号和画面，拒绝切换角色。客户端应以 state 的实际尺寸和 adapted 为准。

## 帧确认与复测

1. 在 Mac 执行 `swift test --package-path ipad --filter TransferPermissionTests.testReadOnlyViewerSurvivesConfigurationAndRefusesInput`。使用 960 × 540 合成图，首帧延迟确认 180 毫秒，检查采集次数保持为 1。输入和再次配置后继续解码至第 13 帧。计时范围为第 2 至第 13 帧解码完成之间的 11 个间隔，不包含实际屏幕呈现。
2. 执行 `swift test --package-path ipad --filter MacFrameWindowTests`。验证先收到 ACK 和先完成写入两种顺序、重复与错误 ACK、防积压、码率等待以及光标包复用。
3. 发送端只允许一帧等待写入和确认，动态采集上限为 24 帧/秒。按初始 rate_kbps 和上一帧的媒体字节计算下一次采集时间，允许单帧突发。静止时的采集上限为 8 帧/秒。JPEG 字节相同则复用画布，只发 24 字节 F 包（含传输头），没有复制和 PNG 图块。采集上限与实测屏幕帧率分别记录。

## 互通范围

- TLS 1.2 或更高，叶证书 DER SHA-256 绑定，LRPC1、pc_auth、pair、adaptive-v3、files-v1。一次接收期间只允许一个已批准的客户端公钥和一个 display 画面连接。每条数据通道重新验证签名。
- Mac 接收端使用原分辨率 V 帧和仅更新光标的 F 帧。接受 config 中的 office、auto 和 video 策略值，画面变化时均使用 JPEG。尚无 controller 角色、H.264、分辨率切换或独立 status 性能报告。
- 输入类型为 move_abs(x,y)、move(dx,dy)、button(button,down)、pointer_button(x,y,button,down)、wheel(vertical,horizontal)、pointer_wheel(x,y,vertical,horizontal)、key(code,down)、text(text)。真实模式须额外开启键鼠权限。Windows 虚拟键 91、92 对应左右 Command，0x19D 保持右 Control。支持常用物理键，尚未覆盖所有布局。
- files-v1 每次连接执行一次 list、upload 或 download，每页最多 64 项，分块最多 65536 字节。SHA-256 和长度校验通过后才发布，重名自动编号。Mac 端只公开用户选定目录的非隐藏普通文件，不跟随链接。剪贴板仍关闭。
