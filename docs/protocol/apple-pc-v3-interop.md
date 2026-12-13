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

## Apple 控制端断线测试

在 Mac 的项目根目录执行。第二条命令可指定本机已安装的 iPhone 或 iPad 模拟器，测试仍通过本机回环连接到 Python 接收端。仅测试进程接收本次端口和临时目录。

```bash
python -m pytest -q -s scripts/test_apple_loopback.py::test_swift_reconnect
HANDY_TEST_SIMULATOR='iPhone 17 Pro' python -m pytest -q -s scripts/test_apple_loopback.py::test_swift_reconnect
```

| 场景 | 预期 |
| --- | --- |
| desktop、controller、heartbeat | 断流或桌面保活超时（-7）后新建 TLS 连接，控制角色不启动画面采集 |
| busy、flap、stall | 原显示通道暂时占用（-3）后继续重试。频繁掉线最多重试 3 次。重新签名后迟迟没有 ready 时，恢复限时 20 秒 |
| cancel、disabled、binding | 取消、禁用重连、无法确认原绑定时不再发起连接 |
| rotate、revoked、reauth | 换证后不签名。收到撤销（-4）或重试时未获授权（-2）后停止，不请求重新配对 |
| stop、invalid | 对方主动停止或消息无效时不重连 |

每轮只模拟一次 pair。重新建立 adaptive-v3 时核对同一公钥、新挑战签名和原始配置。显示角色的首帧序号重新从 1 开始。测试检查原连接按下的键鼠全部释放，重连期间和点击继续控制之前没有输入发出，正常退出先释放按键再发 stop。计时从发现中断到接收首帧或控制就绪状态，包含重试等待。

## 可选的跨设备合成联调

只有两端本机用户在场时执行。无需开启屏幕录制、辅助功能或文件共享。

1. Mac 用户在 HandyMac 首页右上角点击「合成联调」，确认显示四色测试图后手动点击「开始接收」。核对左上角显示「合成联调」。该模式在现有 TCP 47993 接收连接，限可信局域网或已加入的虚拟局域网。无需开放公网端口。
2. Windows 用户在「连接电脑」手动输入 Mac 的局域网或虚拟局域网地址，选远程桌面。已有旧授权时选重新授权。两端按真实设备配对流程核对安全码，由 Mac 用户点击同意或拒绝。如果主机证书变更，应先核实设备，禁止自动改绑。
3. Windows 应显示 960 × 540 的四色测试图。上方滑块随已确认的画面移动，下方白条表示收到的模拟事件，圆环跟随模拟光标。按键和文字只改变计数，不向操作系统发事件，不保存文本。
4. Windows 断开后，Mac 用户点击「停止接收并撤销授权」。再次接收需要重新批准。合成模式禁用文件访问。如需验证文件，停止合成模式后进入「共享此 Mac」，另选空传输文件夹，关闭「共享主屏幕」，重新启动和授权。

### W-005 入口检查

本地运行入口和旧版本区别见[在 Mac 上找到合成联调](../apple-prototype.md#在-mac-上找到合成联调)。用 `bash scripts/check-mac-entry.sh` 可以重测。离屏检查在默认 960 × 640 和最小 600 × 490 窗口中均通过。右上角按钮完整可见，距内容区顶部 14 点。点击后「开始接收」在初始可视范围内，无需向下滚动。

第二次检查给同一界面传入内存模拟接收端。进入测试页未启动接收，点击「开始接收」只启动一次，未配置共享目录。切换页面保持原接收模式。模拟请求停留在人工核对状态，模拟监听失败后回到手动开启页。这项检查不访问真实桌面，不占用接收端口，不替代跨机配对和实际画面验收。

### W-006 临时配对与连接诊断

反向测试使用[临时连接 Windows 测试图](../apple-prototype.md#apple-临时连接-windows-测试图)。连接由 Apple 用户确认发起。先在 Windows 手动开启临时接收，避免用正式连接保存短期证书。配对、重新签名和原分辨率的 display 请求继续使用现有 PC 协议。临时模式在 Apple 端独立禁止文件通道，即使对端未声明能力也不会打开文件入口。

`python -m pytest -q scripts/test_apple_diagnostics.py` 编译并运行实际 Swift 应用连接模型。仅使用回环端口、合成身份和内存配对存储。覆盖地址、TCP 拒绝、等待证书、证书与主机身份不符、审批拒绝与超时、确认期间更改地址、已配对后换证或撤销、保活不断但缺少首帧、正常与临时配对，以及临时会话中断。审批和首帧超时测试使用 1 秒限时，应用默认分别为 100 秒和 35 秒。

可选的合成桌面和诊断测试使用 Windows 分支的 `tests/pc_synthetic_host.py`，缺少该样例时跳过。复测构建 12 时，在 Windows bc95106 的隔离源码副本中加入 Apple 的 Swift 包、应用源码和测试脚本。用 `python -m pytest -q scripts/test_apple_diagnostics.py -k current_windows_pattern` 检查办公、自动和优先直连三种情形。三者均通过回环接收 1920 × 1080 测试图，核对两次连接、两次 hello、两次身份请求、一次模拟批准、一次 ready、首帧确认、模拟点击、滚动与光标回显。真实跨机授权仍由双方本机用户操作。

自动模式还要等动态画面转入 H.264，随后恢复图块。应用在本地断开时异步发送释放按键和 stop 消息。为避免短时测试进程提前退出，测试程序最多等 4 秒，直到合成接收器报告会话关闭。每轮必须恰好收到一次 stop，且接收端没有记录失败。这个等待只用回环测试目录里的标记文件，不改变应用退出流程或网络协议。

### W-007 地址与网络等待

Apple 连接页支持省略端口、显式默认端口和带方括号的 IPv6。去掉默认端口后再查找配对记录。裸 IPv6 的末段永远属于地址。非默认端口在读取身份或创建连接前被拒绝。

连接使用同一条 Network.framework TLS 通道。建立阶段限时 10 秒，`waiting` 和路径变化不会刷新时限。若系统给出明确的本地网络、Wi-Fi、蜂窝数据或 VPN 限制，优先显示具体原因。后续普通等待错误会保留该原因，路径恢复可继续连接。普通超时不会被推断为拒绝权限。收到证书前，单凭等待时间无法区分 TCP 尚未到达和 TCP 已到达但对端未提供证书。终端单独探测成功也无法证明应用已经完成 TLS。

`PCDiagnosticsTests` 用模拟路径事件验证拒绝、恢复和事件顺序，不修改真实权限。`scripts/test_apple_diagnostics.py` 在回环上区分未监听、TCP 接入后无证书、TLS 服务主动拒绝握手及指纹变化。地址附带默认端口时，临时身份可连通合成桌面，正式身份仍会拒绝错误的原有指纹。详见[地址与连接排查](../apple-prototype.md#地址与连接排查)。

### W-008 手动验证到 hello

构建 9 加入[仅诊断连接](../apple-prototype.md#仅诊断连接)。临时配对与诊断各自确认，均在本机显示构建号和已解析的目标。确认时若地址改变则中止。应用只连接用户指定的目标和默认端口。测试桩可在本机回环使用临时端口。

诊断用一条 Network.framework 连接，沿用临时连接的 TLS 参数和叶证书校验。仅诊断在 TCP 与 TLS 间加入透传标记，区分 TCP 尚未确认与已建立后等待证书。连接阶段限时 10 秒，TLS 就绪后用另一个 10 秒期限读取首个 J 包。校验长度、类型、主机与叶证书摘要一致、挑战为规范编码的 32 字节后立即断开。既不读写配对存储，也不发送 pc_auth 或其他应用消息。此检查不能代替双方人工核对身份。

`scripts/test_apple_diagnostics.py` 覆盖拒绝、无应答、TCP 已通但无证书、取消、TLS 失败、异常主机或挑战、无效头、截断、超时和正常 hello。HandyCheck 回环计数增量为 TCP 1、TLS 1、批准 0、画面确认 0。服务端等待认证时断开。另用 `scripts/test_apple_loopback.py::test_swift_hello_only` 在 Mac、iPhone 和 iPad 模拟器核对连接只开关一次、无认证或输入。

### W-009 同进程连接对照

Mac 用户按[对照步骤](../apple-prototype.md#在同一个-mac-应用里对照-tcp-和-tls)发起一次操作。应用将确认时的主机和固定端口冻结为同一个 `NWEndpoint`，逐次核对 `NWConnection.endpoint` 后才启动。第一条为普通 TCP，建立后立即关闭，不写应用数据。第二条沿用临时配对的 `PCTransport.client`，不插入 W-008 的 TCP 标记。只验证 TLS 和首个 hello，不发 pc_auth。普通 TCP 建立和第二次 TLS 连接分别限时 10 秒，TLS 就绪后再给 hello 10 秒。用户取消或第一次明确受系统策略限制时不再启动第二条连接。

每条连接单独读取 [NWPath.remoteEndpoint](https://developer.apple.com/documentation/network/nwpath/remoteendpoint)，仅对 IP 字面量逐字节比对地址和端口。遇到主机名或缺失信息时标记未知，不额外解析。界面保留接口类型和等待原因，不推断某一接口必为 VPN。每次就绪后最多等待 200 ms 获取 [NWConnection.EstablishmentReport](https://developer.apple.com/documentation/network/nwconnection/establishmentreport)。系统此前尝试次数与应用发起的两次操作分别显示。代理已配置、实际使用和未知是不同状态，拿不到报告时不猜测。不指定网卡，不改变系统代理、权限或 TLS 策略。

本机摘要默认关闭。仅在用户勾选并正常完成对照或被系统策略阻止后，才在用户临时目录生成一份权限为 `0600` 的快照。内容限于版本标识和两个枚举值。`tcpReady` 和 `helloOK` 表示第一次 TCP 在本机就绪、第二次 hello 通过。身份、目标、路由和原始错误均不写入。读取器只接受当前用户、运行中的应用进程、有效文件锁、30 分钟内和格式合规的结果。异常退出可能留下无效临时文件，失去锁后读取器会拒绝它。

测试用 `python -m pytest -q scripts/test_apple_diagnostics.py -k 'compare or comparison or probe_against'`。回环验证第一条连接零字节，第二条只有 TLS 握手，没有应用消息。HandyCheck r2 对照增量为 TCP 2、TLS 1、身份请求 0、批准 0、帧 0。接收端分别在等待 TLS 和认证时断开，两个结束事件没有固定顺序。另覆盖拒绝、无应答、无证书、握手拒绝、主机不符、重复点击、更改地址以及两个阶段的取消。`bash scripts/check-mac-entry.sh` 用合成结果验证独立进程读取、冲突、过期与清除。以上验证均在本机完成。

### W-011 和 W-012 本机就绪与 TLS 阶段

HandyCheck r2 的 TCP 计数只覆盖接收端已接受且通过来源检查的连接。本机的普通 TCP 就绪不能证明远端计数已增加。构建 10、11 的 `tls` 只表示停在 TLS，无法倒推证书回调是否发生。构建 12 保留旧读数兼容性，并按下表区分阶段。

| 匿名阶段 | 可确认的事实 |
| --- | --- |
| `opening`、`waiting` | 连接就绪尚未确认。第二次连接也可能在等待证书。 |
| `beforeCertificate` | 系统报告 TLS 失败时，应用还未拿到可核验的证书。不能据此断言对方没有发送。 |
| `certificateRejected` | 证书读取或核验失败。正式配对绑定的指纹不匹配时立即中止。诊断只用本次证书，不读取正式绑定。 |
| `certificateSeen` | 证书回调已提供本次证书摘要，握手尚未就绪。 |
| `hello` | TLS 已就绪，但未核验完整的首条 Handy 消息。 |
| `helloOK` | hello 的格式、随机挑战和本次证书摘要相符。未发送设备身份，未发起配对。 |

普通 TCP 和 TLS 独立记录建立报告。在两份报告均可用时比较代理使用状态。只有一份时不推断另一条路径。路径目标和接口类型差异保留在本机。默认使用系统路由。Mac 用户可为数字内网地址选择优先直连，由 [Network.framework 的连接偏好](https://developer.apple.com/documentation/network/nwparameters/prefernoproxies)表达，[直连失败时系统仍可能选择代理](https://developer.apple.com/forums/thread/828775)。设置不会保存到设备记录。确认后改变目标或偏好会中止操作，普通与 TLS 对照共用一项偏好。未更改 TLS 版本下限、叶证书绑定或身份签名。

执行 `python -m pytest -q scripts/test_apple_diagnostics.py`。在隔离回环中分别让测试服务提前关闭、拒绝握手、在提供服务器证书后要求客户端证书、握手完成后不发 hello，以及正常发送 hello。检查阶段、应用数据、额外连接和匿名摘要。另用正式绑定的模拟存储覆盖错误指纹与证书轮换。Windows 7768e34 的合成接收器还覆盖来源不符时两个连接已被接受而五项计数均为零的情形。该回环仅验证计数边界，无法定位实际跨机故障。

使用 Windows bc95106 的 HandyCheck r3 合成接收器时，运行 `python -m pytest -q scripts/test_apple_diagnostics.py -k 'probe_against_handycheck or peer_filter or retries_accept'`。下表列出各自从空状态开始的期望增量。后两列为 r3 新增，r2 不提供。测试用独立回环端口和临时证书，不打开系统授权或操作真实设备。

| 合成情形 | TCP | TLS | 身份请求 | 配对 | 帧 | 接收异常 | 来源不符 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 单次诊断 | 1 | 1 | 0 | 0 | 0 | 0 | 0 |
| 默认路径或选择优先直连的双次对照 | 2 | 1 | 0 | 0 | 0 | 0 | 0 |
| 双次对照均被来源检查拒绝 | 0 | 0 | 0 | 0 | 0 | 0 | 2 |
| 仅在两条连接之间模拟一次接收异常，随后恢复 | 2 | 1 | 0 | 0 | 0 | 1 | 0 |

最后一项在同一个合成接收器上连续执行 24 轮，默认路径和优先直连各 12 轮。每种偏好各 6 轮正常、6 轮在普通 TCP 后注入一次接收异常。逐轮断言累计计数，预期总计 TCP 48、TLS 24、接收异常 12，其余为 0。验证 Swift 每轮只发起两次连接即可收到 hello。该测试模拟接收错误，Windows 的 AcceptEx 排队复位需要在 Windows 本机另测。

### W-010 双向键盘

[原始键盘样例](pc-v3-keys.json) 来自 Windows 分支 d2d96ed，与 1fb3371 逐字节相同。运行 `swift test --package-path ipad --filter PCKeyboard`。Swift 测试只使用内存，Windows 测试使用替代输入接收器。不得把样例送往真实桌面。

| 方向 | 在内存中核对的内容 |
| --- | --- |
| Windows 控制 Mac | 14 组、52 个事件。每条 wire 都经过 PCKeys.macKey 和 MacKeyState，核对 Mac 键码、按下与松开、修饰状态及最终无残留。键码 0 是 A。 |
| Apple 控制 Windows | 10 组、37 条消息。核对 J 头、键值或确认文字、UTF-16 代理对及模拟接收端的 42 个输入结构。另在 Windows 源码副本运行 `tests/test_pc_keyboard_contract.py`。 |

Mac 发送端用 PC Set 1 将物理按键编码为 `0x100 | scan`，扩展键再置 `0x80`。主回车、数字键盘回车分别为 `0x11c` 和 `0x19c`。语义菜单使用明确的虚拟键，Windows 复制为 17 和 67，Win+E 为 91 和 69。按下时确定键码并保留至抬起。左右 Command 同时映射到 Ctrl 时只在最后一个抬起时松开。失焦或中断按相反顺序释放，忽略迟到的抬起事件。

测试同时回放原始和实际会话路径。`held-modifier-with-repeat` 样例含多余的修饰键按下与抬起，真实会话会过滤已释放的抬起事件。`stop-releases` 样例直接结束，Apple 正常停止时会在 stop 前显式补发松键。两条路径的模拟 Windows 输入结果均与样例一致。Mac 端也会在连接意外结束时释放本会话仍持有的键。

[Mac 实体键盘](../apple-prototype.md#mac-实体键盘)仅处理用户启用后送达该按钮的 AppKit 事件。`bash scripts/check-mac-entry.sh` 在离屏窗口核对焦点、快捷键、左右 Shift、Esc、改映射、切换输入框及受限模式。真实键盘布局、系统保留快捷键、输入法与实际注入仍需单独验收。

## 桌面指针与滚动

桌面画面上的滚动使用现有的 `pointer_wheel`，在同一条消息中携带原图坐标和滚动量。浮动触控板使用 `wheel`，保持远端光标位置。正的 vertical 向上滚动，正的 horizontal 向右滚动。Mac 将横向值反号后交给 Quartz。两个分量都限制在有符号 16 位内。

Apple 端连续滑动累计 24 点发送一格，每格为 120。按第一格确定主轴，保留零头，每次采样最多发送四格。触摸中点不移动的捏合不会产生滚动。失焦、窗口调整或桌面尺寸改变会结束当前拖拽。

- `PCTouchGestureTests` 覆盖触点序列、坐标换算、分数累积、取消与消息编码。模拟器界面测试使用实际触摸视图和本地计数器，覆盖单击、双指轻点、黑边和拖动。
- `scripts/test_apple_loopback.py::test_swift_desktop` 驱动 Swift 通过 TLS 发送合成触点产生的滚动，分别核对 Windows 端收到的消息及模拟输入事件。Mac 接收端的 TLS 回环另行验证坐标、事件顺序和仅查看时拒绝输入。
- `bash scripts/check-mac-entry.sh` 通过离屏窗口直接调用事件处理函数，检查左中右键、拖动、失焦释放、触控板与滚轮，以及接收后四个方向的实际视口变化。测试不会向系统投递事件。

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
| 仅键鼠和文字 | `["input"]`，仅接受 controller |
| 键鼠、文字和文件，不共享画面 | `["input","files-v1"]`，仅接受 controller 和独立文件通道 |
| 仅文件 | 拒绝桌面通道，没有 ready |

需要画面的连接使用 `role=display`。构建 20 起，无画面输入使用 `role=controller`。Mac 在分发前检查是否允许输入，真实注入还检查本机授权和系统权限。每个文件通道都要重新签名。已批准设备另开 `clipboard-v1` 会收到 `-8`，不影响已有桌面。

上表列出办公模式和无画面连接的能力。构建 23 起，符合视频条件的显示连接在数组末尾追加 `h264`，表示可尝试视频，硬件状态另计。Mac 暂不声明 `reconfigure`、`display-mode` 或 `clipboard-v1`。旧版 Windows 重发合法的 display 配置时，Mac 保留初始策略、码率与原始分辨率，拒绝切换角色。客户端应以 state 的实际尺寸和 adapted 为准。仅在有待确认 H 帧时处理 `video_error`。

## 帧确认与复测

1. 在 Mac 执行 `swift test --package-path ipad --filter TransferPermissionTests.testReadOnlyViewerSurvivesConfigurationAndRefusesInput`。使用 960 × 540 合成图，首帧延迟确认 180 毫秒，检查采集次数保持为 1。输入和再次配置后继续解码至第 13 帧。计时范围为第 2 至第 13 帧解码完成之间的 11 个间隔，不包含实际屏幕呈现。
2. 执行 `swift test --package-path ipad --filter MacFrameWindowTests`。验证先收到 ACK 和先完成写入两种顺序、重复与错误 ACK、防积压、码率等待以及光标包复用。
3. 动态采集上限为 24 帧/秒。按初始 rate_kbps 和上一帧的媒体字节计算下一次采集时间，允许单帧突发。构建 16 起，写入仍逐包完成，显示确认可合并。只改变光标位置或可见性时发送 24 字节 F 包（含传输头）。完成静止修复后，像素和光标都未变时每秒最多采集 8 次，不发媒体、不增加序号。没有待确认画面时约每 3 秒发一次 ping。等待画面确认时，pong 不能代替 ACK。

## Mac 发送端的增量图块

构建 12 在后台将相邻采集归一为 sRGB，按左上角坐标比较像素。首屏或尺寸改变时发送重置 V。局部变化发送一包完整 F，复制数为 0，PNG 图块边长最多 64，边缘按实际宽高截取。缓存号 1 至 256 循环使用，只有宽、高和像素完全相同才引用缓存。重置 V、重新连接和停止接收时均清空缓存。

实时画面变化每次最多发送 64 块，覆盖面积最多为画布的四分之一。图块头和 PNG 合计以最近一次 JPEG 的长度为预算，最少 16 KiB、最多 128 KiB。任一条件超出时改发独立 JPEG，放弃未发送的缓存变更。

### 构建 13 的静止修复

发送 JPEG 后，Mac 记录尚未用 PNG 覆盖的位置。第一次观察到画面与光标重复时开始计时，等待 ACK 的时间不能单独证明画面已静止。码率为 256 或 512 kbps 时等待 1 秒，其他档位等待 0.5 秒。光标变化或多个图块变化会重启观察，距离最近一次远端输入也须满足相同等待时间。单块变化优先发送，但不会让闪烁的插入点一直推迟整页修复。

每次从最新采集取像素，最多检查 64 块。先前已用 PNG 更新的位置直接跳过。每个修复包都是独立的完整 F 帧，沿用原有序号、ACK、缓存和码率控制。每包含头最多 24 KiB，同时不超过协商码率 100 毫秒对应的字节数。每次 JPEG 的修复总字节数不超过协商码率 4 秒对应的量。两个上限都只计算应用层媒体字节，实际发送用时受网络和确认速度影响。

单个图块连同 16 字节图块头超过 6 KiB 或放不下一个空包时跳过。仅因本包余量不足而推迟的图块不占用缓存号。新 JPEG 会替换上次修复计划，断开连接会清除它。复杂照片和超预算区域可能保留预览画质。

### 构建 14 的纵向滚动与超大预览

当普通增量超过图块数或面积上限时，发送端在横向变化范围内采样每行最多 96 个像素，寻找绝对值不超过 512 像素的纵向位移。采样只用于选择候选。两侧固定区域逐字节确认未变，候选范围内逐行检查复制后的每个像素。重复空白行可以延长复制范围。露出的条带、固定插入点和采样点之间的修改都由 PNG 或已确认的缓存内容补齐。

每个 F 最多有一条 COPY，顺序为源 x、源 y、目标 x、目标 y、宽、高，均为大端 UInt16。只复制时含传输头共 36 字节。补丁最多 64 块，面积不超过画布四分之一，复制指令与补丁共用原有字节预算。无法容纳时整批放弃并发 V。滚动中的 JPEG 近似区域随复制移动，静止后再从当前采集修复，不重置修复总预算。

V 正文上限取 1048576 字节和初始码率 8 秒对应字节数中的较小值。高频纹理即使在低 JPEG 质量下仍可能超限。此时仅平滑预览图，再按原尺寸编码。真实采集、光标、输入坐标及后续修复仍使用原始像素。预算只限制应用层正文，无法保证实际传输时间。

### 复测方法

- `swift test -c release --package-path ipad --filter MacFrameEncoderTests` 核对跨边缘像素、序号回绕、光标、缓存淘汰、尺寸变化、弱网预算和输入打断。1920 × 1080 合成文档在计时区外生成，分别记录整帧、修复、后续 24 次静止采样和局部编辑的应用层媒体包大小。耗时仅覆盖本地编码。
- `python -m pytest -q scripts/test_apple_loopback.py -k mac_tile_ -rs` 离线生成 262 帧 1024 × 1024 合成画面，交给 Windows 解码器逐帧比较 RGB。第 2 帧恰好占画布四分之一，用 1 块 PNG 和 63 次同包引用画出绿色条带。随后在右下角依次写入 258 种颜色，检查缓存淘汰、重新写入和命中。Swift 另测只超块数和只超面积两种回退。
- Apple 分支自带的旧版 Windows 查看器复用 JPEG 画布，跳过局部重绘专用检查。使用 Windows bc95106 或 471998c 的隔离副本时，还要验证已提交的 JPEG 和图块画面不会被后续帧改写，且只对正确的上一帧返回刷新区域。回放只读写合成数据，不启动接收器。
- `python -m pytest -q scripts/test_apple_loopback.py::test_mac_receiver` 在原四段会话后另建 256 kbps TLS 回环。Windows 解码器逐像素核对 259 × 131 测试图、右下角 3 × 3 蓝块和缓存引用。切换到 513 × 513 合成文档后，在两批修复之间插入模拟按键，检查编辑先送达，修复后整幅 RGB 与原图相同。序号 9 和 10 分别用 pointer_wheel 和 wheel 触发相反方向的复制，逐像素核对固定插入点与滚动内容。静止超过 15 秒仅交换 ping 和 pong，随后移动光标继续序号 11。停止回应后检查超时释放。本段不写入公开会话样例。

## W-013 非重置 PNG 的适用范围

执行 `swift test --package-path ipad --filter PCVideoTests`。在 macOS、iPhone 和 iPad 模拟器上用相同的 PCMediaStream 测试。沿用 pc-v3-fixture.json 的 64 × 64 PNG 和光标，以及 pc-v3-video.json 的 H.264 关键帧和预测帧。只在内存中调整合成包的尺寸和序号。

| 上一帧 | 新消息 | Swift 查看器结果 |
| --- | --- | --- |
| 完整 V 128 × 64 或正常解码的 H 321 × 181 | 同尺寸、连续序号、flags=2、无复制、自带 PNG 的 F | 生成完整新画面。补丁内 RGB 与 PNG 一致，区域外保留原解码像素。旧快照不变 |
| 上述预览或补丁 | 仅光标 F | 更新光标并复用原图。光标先到也能继续打补丁 |
| V 或 H | 引用预览前的缓存号、尺寸不匹配的非重置 F | 拒绝，不能依赖旧缓存 |
| 正常补丁与光标之后 | flags=3 的完整重置 F | 与全新解码器独立解码结果一致 |
| H 之后已处理任意 F | 仅有预测数据的 H | 已结束原视频链，触发 video_error。需要在出错前用独立关键帧重启视频 |
| 视频解码失败或办公模式拒收 H | 非重置 F | 等待重置，不展示、不确认。收到完整重置 F 或独立 V 才恢复 |

这些结果限 Swift 查看器。未调整正式解码规则，不能据此假设其他平台也可省略重置。

第 2 版另用 [Windows 合成样例](pc-v3-refine.json) 验证。样例与 b780db2 逐字节一致。`PCVideoTests.testWindowsProgressiveRepaintAfterJPEGAndAVC` 在同一个 PCDecoder 中顺序解码全部 11 包，逐包检查长度、类型、标志、序号、576 × 512 尺寸与光标。第 2、10 帧仅更新光标，复用原图。第 4、9、10、11 帧按左上角起逐行紧密排列的 RGB8 核对 SHA-256。第 7 帧右下角 (575, 511) 为 RGB (255, 0, 127)。最后重新读取 11 份快照，像素均保持不变。macOS、iPhone 和 iPad 模拟器均通过。

## W-014 显示连接的画面流量上限

构建 15 只设置已有的 config.rate_kbps。显示连接支持 256、512、1024、2048、4096 kbps，默认 4096。每次 PCConnection 创建时固定本次选择，各次重拨建立新的 PCSession 并发送相同的显示配置。纯控制和文字连接保留原有 controller 配置，配对、文件和只读连接诊断均不附加显示配置。低层 OfficeWire 示例的默认参数仍为 2048，应用会话显式传入所选档位。

统计区取值来自本次会话发出的配置，不能据此推断实际吞吐量或接收端是否按该值限速。已声明能力但未声明 reconfigure 时，明确提示对方不支持在线调整。构建 15 只在连接前选择，连接中不重发配置、不切换显示模式。

- `swift test --package-path ipad --filter PCSessionTests.testDisplay` 核对五档、三种策略和四种模式的 60 种组合，检查只有带画面的请求才会随选择改变 rate_kbps，非法档位仍被拒绝。
- `python -m pytest -q scripts/test_apple_loopback.py::test_swift_desktop scripts/test_apple_loopback.py::test_swift_reconnect` 在 TLS 回环核对服务端实际收到的配置。仅显示时选择自动策略和 512 kbps，即便对方允许输入，模拟键鼠与文字也不得发出。重连覆盖 256、512、1024、2048 kbps 和默认档，纯控制仍使用 4096。
- `python -m pytest -q scripts/test_apple_diagnostics.py::test_stages_and_temporary_identity` 覆盖通过实际 Mac 应用模型建立的临时和正式合成会话。只使用测试内存身份、合成屏幕与回环地址。

## W-015 Mac 发送端的累计确认

构建 16 沿用原有 `ack.sequence`。Windows 和 Swift 查看器依序解码所有媒体包，可以只确认最终显示的那一帧。收到有效确认后，发送端一次释放从最早待确认帧到该序号的记录。统计里的「最近确认」从该序号提交写入时起算。已确认范围内的重复或迟到序号不产生进度。缺失、未发送、超前或超出 32 位序号可判定范围的确认按协议错误处理。

- 同一时刻只有一次媒体写入。首屏、尺寸切换、完整 V、H 以及超过单包限制的 F 必须单独发送，写入完成且已确认才能继续。写入回调按连接和序号匹配。确认先于写入回调到达时仍须等写入完成。
- 小 F 最多同时等待 8 帧。待确认字节上限为半秒画面预算和 65,536 字节的小者，五档依次为 16,000、32,000、64,000、65,536、65,536 字节。单包还受 24 KiB 限制。全部按含 5 字节传输头的媒体包计费。只保存序号、字节数和单调时钟时间。首屏等单独发送的大包沿用已有大小上限。
- 仍有帧待确认时，结合最近一次确认耗时的六分之一安排下一次采集，额外间隔最多 250 毫秒。码率和采集频率限制始终生效。窗口满时停止采集。采集后才发现需重置或包太大时，不提交参考图、缓存号、光标或修复进度，等已有帧确认完再采最新内容。
- 每一帧从提交写入时起最多等 15 秒。新发送、部分确认、重复确认、输入和 pong 均不能延长其他帧的期限。断开会取消采集并释放按键。

`swift test --package-path ipad --filter MacFrameWindowTests.testDelayedPresentationAndRecovery` 使用 1 毫秒步长的离线时钟。固定 256 kbps，首帧为 1,024 字节，此后每 4 帧中有一帧为 1,024 字节，其余为 24 字节。前 10 秒含首帧，之后回到 20 毫秒，按 TCP 顺序交付回执。逐帧等待的对照采用相同字节计费。表内是调度发送次数，未测实际网络、编解码耗时或显示帧率。

| 确认延迟 | 逐帧等待 | 连续发送，逐帧确认 | 连续发送，每 3 帧确认 | 合并确认时最大间隔（首屏确认后） |
| --- | ---: | ---: | ---: | ---: |
| 20 毫秒 | 239 | 239 | 239 | 42 毫秒 |
| 350 毫秒 | 29 | 165 | 165 | 59 毫秒 |
| 1,600 毫秒 | 7 | 35 | 33 | 350 毫秒 |

两种连续发送方式恢复后的第 12 至 15 秒均发出 71 至 72 帧。合并确认组最多待确认 8 帧、2,192 字节。另用五档边界测试分别填满帧数和字节预算。

`swift test --package-path ipad --filter 'MacFrameWindowTests|MacFrameEncoderTests|TransferPermissionTests'` 覆盖序号回绕、回调乱序、部分确认、静止、超时、停止、重新采集和编码缓存。TLS 回环中第 2 至 9 帧占满窗口，确认到第 4 帧只允许新发 3 帧。另一次回环在等待第 2 帧时尝试改宽至 333，恢复后只发最新宽度 501 的重置 V。持续发送 pong 和过期确认也会在最早的未确认帧超时后释放输入。

`python -m pytest -q scripts/test_apple_loopback.py::test_mac_receiver` 使用 Windows 解码器在本机 TLS 回环中接收第 2 帧的 PNG 缓存和第 3 帧的引用，只确认第 3 帧，再重发第 2、3 帧的旧确认。后续静止修复、改尺寸、编辑与双向滚动仍逐像素核对。测试仅使用合成桌面。

### 构建 15 和 16 的本机计时对照

另用临时测试程序运行 Release 发送端和 Windows `725a75b` 的 Python 解码器。Mac 在本机 TLS 回环发送 640 × 360 合成图，使用 256 kbps，每帧移动光标，每 4 帧切换一个 64 × 64 图块。逐帧核对序号、光标和图块颜色。解码后推迟 ACK，10 秒时把延迟调回 20 毫秒，旧 ACK 仍按序送达。下表统计前 10 秒解码完成的帧数。每组单次计时，首帧均独立确认。

| 人为延迟 | 构建 15 逐帧确认 | 构建 16 逐帧确认 | 构建 16 每 3 帧确认 |
| --- | ---: | ---: | ---: |
| 20 毫秒 | 218 | 212 | 211 |
| 350 毫秒 | 28 | 155 | 151 |
| 1,600 毫秒 | 7 | 34 | 33 |

1,600 毫秒组首屏确认后的最大解码间隔依次为 1,613、266、318 毫秒。恢复后第 12 至 15 秒内，全部组合各解出 64 至 68 帧。20 毫秒逐帧确认另做三轮并行对照，构建 15 分别为 217、223、225 帧，构建 16 分别为 215、222、225 帧。低延迟组未观察到提速。仅延后应用层确认，没有模拟带宽抖动、丢包或系统桌面采集，也没有测量实体屏幕刷新。

## 构建 17 的 Apple 查看器

Mac、iPhone 和 iPad 仍在会话队列按顺序解码所有媒体包。主线程一次只排入一个取画面的回调，执行时取最新完整画面和最新统计。图块、引用和分片按原规则处理。最多保留 128 条待确认的序号和解码时刻，界面缓冲区只保留一张待交付的完整图。主线程回调返回后才提交累计 ACK。解码后等待时间不包含之后的 ACK 排队、网络传输或屏幕刷新。

收到尺寸不同的 state 或进入 H.264 修复时，先停用输入、撤销旧画布的待确认序号、逆序释放按住的鼠标按钮和键，再通过 Swift 事件 `PCEvent.displayPending` 清除旧画面。松开鼠标时不复用旧坐标。旧帧的迟到确认无效。需要等待有效新画面，重复 state 和 ping 不会延长首帧等待上限。此事件仅在本地使用，线上消息格式不变。

- `swift test --package-path ipad --filter PCPresentationTests` 检查 4,096 次连续更新、序号回绕、部分确认、上限、撤销和关闭后隔离。
- `python -m pytest -q scripts/test_apple_loopback.py::test_swift_busy_display` 在 TLS 回环中让主线程暂停，接收端通过 pong 确认会话队列已处理完带缓存依赖的第 2 至 5 帧和 24 次状态更新。恢复后只交付第 5 帧和最新状态。另两组分别在恢复前改变尺寸或破坏视频包，只确认第 1、6 帧或第 1、7 帧。逐条检查松键、松按钮、视频错误和新画面后的文字，确认等待期间不发送过期输入。

### Windows 0.10.14 合成图回环

临时测试程序在同一台 Mac 上连接 Windows 分支 `7005afe` 的 Python 发送端和 Swift Release 仅显示客户端。从启动连接到界面收到对应画面分别计时。小图使用办公策略和合成噪声，大图使用自动策略和重复的高细节图块。逐帧检查尺寸和光标，以整个 RGB8 画布的 SHA-256 验证无损恢复。每组各测一次。

| 合成图 | 请求上限 | 预览 | 完整 RGB 一致 | 媒体包 | ACK | pong |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 384 × 480 | 256 kbps | 15 ms | 17,101 ms | 10 | 2 | 10 |
| 2048 × 1024 | 2048 kbps | 1,542 ms | 1,812 ms | 9 | 9 | 1 |
| 2560 × 1600 | 4096 kbps | 1,637 ms | 2,125 ms | 17 | 17 | 1 |

第一组的 9 个 F 分片拼成一幅完整画面，只确认预览和重绘。作为对照，Apple 分支 `ea93acd` 自带的旧 Python 发送端在第一组只送达预览后中断，第二组能还原但预览超过新版预算，第三组在 35 秒内未还原。重测新版行为时请核实实际加载的 Python 源文件。以上只测合成数据和本机回环，不代表跨机带宽、真实桌面性能或物理屏幕帧率。

## 构建 19 的查看器流量与帧率

Apple 查看器只在本机计算，沿用现有消息和确认时机。累计值从本次连接开始计数，实时采样从首个有效 `state` 开始。采样间隔取会话队列上实际经过的单调时钟时间。接收按网络框架交付的字节计数，发送按成功完成本地写入的字节计数。对端收到或执行输入的时间还需单独测量。流量均包含 Handy 的五字节包头，排除 TLS、底层网络和独立文件连接。

- 下行包含 J、V、F、H，其中画面只计 V、F、H。先校验媒体长度上限 1 MiB，分段接收时每次至少请求 8 KiB 或剩余长度中的较小值。各段共用原包的截止时间。最后一段到齐才交给解码器，分片组成完整画面后才增加解码帧数。
- 界面接收按接受的完整帧计数。累计 ACK 覆盖的早先帧不会重复计入。空闲窗口发布一次零值后停止定时采样，下次收发或接受画面时重新开始。重连使用新会话，重复 `state` 和 `status` 不重置采样。
- `swift test --package-path ipad --filter PCSessionRateTests` 验证非整数间隔、跨窗口接受、空闲后恢复和时钟异常。`python -m pytest -q scripts/test_apple_loopback.py::test_swift_live_rates` 使用两幅合成 JPEG。第二包共 60,804 字节，发送 32,773 字节后等待客户端观测到进度和归零。期间经独立连接上传和下载各 256 KiB。核对解码和确认没有提前，再核对媒体总量及 ping、pong 和 ACK 的逐字节差额。
- `test_swift_reconnect` 的 desktop、controller 场景先观察有流量的采样，再中断连接。恢复时首份统计必须从未采样状态开始。

### 合成画面的收发核对

在同一台 Mac 上，用 Windows 分支 `7005afe` 的 Python 发送端和 Swift Release 仅显示客户端复测上面的三组合成图。临时测试程序把每个采样窗口的媒体字节相加，与客户端累计值、发送端逐包字节和对照，三者逐字节相等。再用整幅 RGB8 的 SHA-256 确认图像恢复。下表记录一次完整复测，单位为字节，包含每包的五字节头。

| 合成图 | 请求上限 | 媒体字节 | 媒体包 | 完整解码帧 | 界面接收帧 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 384 × 480 | 256 kbps | 612,332 | 10 | 2 | 2 |
| 2048 × 1024 | 2048 kbps | 464,415 | 9 | 9 | 9 |
| 2560 × 1600 | 4096 kbps | 816,387 | 17 | 17 | 17 |

第一组有 15 个窗口收到了媒体字节但没有新的完整帧，确认序号只覆盖预览和重绘完成的画面。数据来自本机 TLS 回环，未测量跨机吞吐量、输入到画面延迟或实际屏幕帧率。

## 构建 20 的 Mac 无画面控制

沿用 `adaptive-v3` 的 TLS 认证及签名。Apple 客户端的「仅控制」和「纯文字输入」发送相同的配置。纯文字限制由客户端执行，主机的授权范围包含键鼠和文字。接收端默认关闭输入，用户可独立选择是否共享画面。

```json
{"type":"config","width":1920,"height":1080,"role":"controller","strategy":"office","rate_kbps":4096,"display":false,"adapt":false,"video":false}
```

1. 校验配置、权限和输入坐标范围。控制连接要求 `display=false`、`adapt=false`，不接受 `display_target` 或 `video_scale`。未启用输入或无法取得有效坐标范围时返回 `-6`。纯文件接收端在认证阶段拒绝桌面通道。无效配置或同一连接更换角色返回 `-1`。
2. 依次发出 `ready` 和 `state`。两者使用相同的输入坐标范围，后者含 `display=false`、`adapted=false`、`reason="disabled"`。从主屏幕逻辑边界等比缩小至协议允许的范围，原尺寸合规时直接使用。既不采集屏幕，也不切换显示模式。测试图使用自身的尺寸。
3. 仅在收到有效 `state` 后开放控制。无画面连接没有 V、F、H 或画面 ACK，接收端每 3 秒发送 ping，收到相应 pong 后重置 15 秒超时。没有待响应 ping 时的 pong 不延长时限。控制连接误发画面 ACK 返回 `-1`。
4. 收到输入和心跳检查时重新确认权限及坐标范围。如果输入权限失效、主显示器切换或坐标范围改变，结束当前控制连接。在断线、超时或停止接收时清理按键和按钮状态。停止接收会撤销授权。
5. 同一已批准设备另开桌面或控制连接时收到 `-3`。其他设备未获授权时返回 `-2`。已单独授权的文件通道可并行使用。单独控制时不能再邀请另一台设备。

### 复测方式

- `swift test --package-path ipad --filter TransferPermissionTests.testController` 验证授权、无画面输入、错误配置、坐标边界、按住键时撤权、并行文件和同一密钥重复连接被拒绝。先回复一次 ping，再停止响应并检查超时释放。
- `python -m pytest -q scripts/test_apple_loopback.py::test_swift_mac_controller scripts/test_apple_loopback.py::test_windows_mac_controller` 分别用 Swift 和 Windows Python Peer 驱动独立的 Mac XCTest 接收进程。第一次连接发送移动、滚动、按键、鼠标按钮和合成文字，按相反顺序释放。第二次只发送含 emoji 和换行的文字。两次共用同一次合成授权。测试接收端仅监听回环地址，若调用采集或产生画面统计，测试失败。
- 设置 `HANDY_TEST_SIMULATOR` 为已安装的模拟器名称可用 iPhone 或 iPad 运行上述 Swift 客户端。Windows 用例组装了现有协议的 controller 配置，未验证 Windows 产品界面入口。以上检查未操作实际键鼠、真实桌面或移动真机。

## 构建 21 的双设备协作

沿用现有 `pair` 和 `adaptive-v3`，没有增加协议角色或字段。邀请和撤销只在 Mac 本地操作。默认仍只接受一个主设备。

1. 主设备以 `role=display` 连接且 Mac 收到首帧 ACK 后，只有已启用输入的接收端才允许邀请。Mac 用户点击邀请后有 90 秒核对另一台设备。配对必须使用邀请后发出的挑战、不同的 Ed25519 公钥和独立安全码。等待决定时再次检查邀请是否有效、主桌面是否仍在共享及当前输入权限。过期、拒绝、取消或撤销的请求号不能再次使用。
2. 第二台设备只允许 `role=controller` 和 `display=false`。与主桌面共用像素坐标范围，独立收发心跳和限制消息速率。它的 `ready.capabilities` 只有 `input`，不会获得画面、文件或剪贴板。请求显示返回 `-1`，请求文件或剪贴板返回 `-2`。同一公钥重复占用活动连接返回 `-3`。主设备文件通道的授权和传输不变。
3. 每个设备分别记录映射到的 Mac 键位。两个键码指向同一个键时，第一次按下和最后一次释放才产生系统事件。第一个按住鼠标按钮的设备独占指针，其他设备的移动、点击和滚动直接丢弃，不会事后补发。文字和键盘仍共用同一个输入焦点。
4. 第二台设备断开时，以按下顺序的逆序清理其独占按键和按钮。主桌面在线时可用已批准的密钥重连。Mac 用户可撤销第二台设备而不关闭桌面。主桌面断开会清除邀请、第二台设备的授权及全部输入状态，主设备重连后仍需重新邀请。

### 复测方式

- `swift test --package-path ipad --filter 'MacInputOwnershipTests|TransferPermissionTests.testCompanion'` 检查键位别名、拖拽互斥、异常断线、拒绝跨角色、撤销、授权过期和主桌面断开。超时用例将邀请期限缩短到 1 秒，同时验证待确认的请求不会延长期限。
- `python -m pytest -q scripts/test_apple_loopback.py::test_swift_mac_controller scripts/test_apple_loopback.py::test_windows_mac_controller` 分别执行单控制器和双设备两组。双设备测试中，独立 Swift 查看器收到 128 × 64 合成图并确认首帧后，测试主机才邀请另一台设备。控制端移动光标、滚动、按键、按住鼠标按钮、发送文字并断开，之后以同一身份重连发送含换行和 emoji 的文字。初始光标为 (17, 6)，控制端将其移至 (29, 0)。从构建 22 起，两次连接之间还会切换到 64 × 128 测试图。查看器在第二次断开后仍须收到光标位于 (63, 29) 的纵向画面。
- [双模拟器命令](../apple-prototype.md#验证和限制)使用 `HANDY_TEST_DISPLAY_SIMULATOR` 指定显示端、`HANDY_TEST_SIMULATOR` 指定控制端。省略两者时使用独立 Mac 测试进程。iPad 和 iPhone 模拟器互换角色均已通过。检查的是本机 TLS、解码和合成输入。未测移动真机、物理显示刷新或 Windows 跨机控制。

## 构建 22 的画面尺寸变化

使用已有 `state`、V 帧、累计 ACK 和错误码，不新增协议字段。改变查看器本地窗口尺寸不会主动要求 Mac 调整真实分辨率。

1. Mac 采集到与已发送尺寸不同的画面时，先暂停输入并逆序释放两端持有的按键与按钮，共用键只释放一次。取消未完成的邀请。主连接继续处理心跳、ACK 和停止请求。旧画布的移动、点击、滚动、按键和文字直接丢弃，避免按新尺寸解释旧坐标。
2. 等待旧画面的未确认队列清空，再采集最新画面。尺寸确实改变时先发 `state`，再发完整 JPEG。若在等待期间又恢复原尺寸，仍发完整 JPEG。继续使用原序号和码率预算。仅对这张完整画面的有效 ACK 恢复主连接输入，重复 ACK 和 pong 均无效。初次建连的输入时序不变。
3. 主连接的 ACK 无法保证另一条 TCP 连接上的旧输入已送完。Mac 用 `-6` 结束第二台设备的旧控制连接，保留已批准公钥。新画面确认前再次连接也返回 `-6`。确认后须重新签名并读取新尺寸。主桌面断开后公钥失效，即使主设备已重连，旧控制设备仍收到 `-2`。
4. 真实共享时，Mac 在主显示器标识变化时结束当前显示连接。收到输入时若当前逻辑边界与采集时不同，先释放按键和按钮，避免用新边界映射旧像素。合成模式的横竖切换只在下一次采样时改变测试图。

### 复测方式

- `TransferPermissionTests.testResizeFencesStaleInputEvenIfDimensionsRevertWhileDraining` 在第二帧待确认时缩小画布或短暂改变后恢复。注入迟到的点击、滚动、按键及文本，确认不误点、不中断，第三帧确认后新输入可用。
- `TransferPermissionTests.testCompanionResizeReleasesDragAndReconnectsOnlyOnConfirmedDesktop` 在两端按住同一修饰键且第二台设备拖拽时改变宽高，核对松键顺序、旧控制连接关闭、新坐标边界及主设备重连后拒绝旧授权。
- `test_mac_receiver` 通过 Windows Python 查看器在新 JPEG 后重发旧 ACK 和合成输入。双设备回环还覆盖 Swift 与 Windows Python 控制端在横竖切换后重新连接。均未使用真实设备授权或操作系统输入。
- [移动模拟器复测](../apple-prototype.md#验证和限制)使用实际显示和触控组件。检查触点映射、黑边、拖拽中更换横竖画布后只松一次按钮及新手势。iPad 窗口模式下调整测试区宽高，另用全屏测试工程请求窗口转向。正式应用未强制全屏。

## 构建 23 的 Mac 视频发送

显示连接在初始 `config` 同时具备 `video=true`、`strategy=auto` 或 `video`、`rate_kbps` 至少 1024 时可发送 H。当前 Windows 查看器以自动模式发起桌面连接。关闭视频、办公策略或较低码率保持原有 V 和 F。controller 不接收画面。

- 首屏和尺寸变化后的第一张图使用独立 V。优先发送光标、局部 PNG 和可复用的滚动区域。剩下需要整张编码的画面在两个边长均至少 64 像素时才尝试 H。视频优先直接尝试。自动策略在首屏之后需要两次连续的整张更新，间隔至多 500 毫秒。发出任一 F 后重新判断。
- 每条连接独享 VideoToolbox 的实时 H.264 Baseline 编码器。禁用帧重排，按每秒 24 帧设置时间戳，最长关键帧间隔 48 帧，平均编码目标为协商码率的 85%。复用归一化的 BGRA 画面，按视频范围 BT.601 转换。宽高为奇数时复制末列或末行补齐偶数，包头和输入坐标保持原始尺寸。
- H 与 V 复用 19 字节正文头。IDR 的标志位为 3，带 SPS 和 PPS。预测帧标志位为 2。长度是一个完整 Annex B 访问单元的字节数，每个 NAL 使用四字节起始码。H 后首个 F 可以相对最后解码图修补像素，不引用 H 前的缓存。切出视频后下个 H 必须以 IDR 重建解码器。
- 每个 H 含外层头的总预算为协商码率的半秒流量，正文仍受 1 MiB 限制。一次只允许一张 H 等待确认。初始采集上限为每秒 24 帧，实际速度还受采集、编码、码率和对端确认限制。静止后沿用有预算的 PNG 修复。
- 编码失败或超限时立即改发本次画面的独立 JPEG。若查看端解码失败，跳过该帧 ACK 并发送 `video_error`。Mac 仅释放这张待确认 H，不记为已显示，不取消写入屏障或带宽扣费。即使画面静止，也要重新采样并用下个序号发 V。两种失败均在本次连接内停用视频，重复错误和迟到的 ACK 不能释放新的 V。

### 复测视频发送

1. `swift test -c release --package-path ipad --filter 'MacVideoEncoderTests|MacFrameWindowTests'` 覆盖奇数边缘、颜色、顺序、关键帧、多切片、坏长度、速率、切换、确认和逐像素补清。1080p 用例对同一组 24 次合成更新分别统计 H 与 V 包含传输头的字节数，排除共同首屏。耗时只含本机归一化、差分、编码和封包，不含实际采集、传输、确认和显示。
2. `python -m pytest -q scripts/test_apple_loopback.py::test_windows_mac_video` 在本机用 Windows Python 查看器的解码器和 Swift 接收端交互。分别在运动中及最后一帧破坏预测帧，不发 ACK，核验 JPEG 恢复、重复报错、后续无 H 和静止补清。另测自动策略、关闭视频与 512 kbps。
3. `python -m pytest -q scripts/test_apple_loopback.py::test_swift_mac_video` 通过同一回环主机测试 Apple 查看端。可用 `HANDY_TEST_SIMULATOR` 选择 iPhone 或 iPad 模拟器。测试只使用临时身份和合成图，不触及真实屏幕或键鼠。

### 构建 23 的本机测量

在 Apple Silicon Mac 上连续运行 5 轮 Release 测试，VideoToolbox 报告硬件编码。每轮 24 次 1920 × 1080 色块和移动白条更新，H 合计 221,435 字节（1 个 IDR、23 个预测帧），同组 JPEG 合计 984,414 字节。H 的本地处理时间每轮中位数为 6.96 至 8.23 毫秒，第 95 百分位为 9.48 至 20.82 毫秒。这里没有真实桌面或网络，不能据此推算实际显示帧率。

另用本机临时程序生成 1080p 和 4K 随机噪声，在 1024 和 4096 kbps 下均触发了本地编码回退，后续仍能解码。H 的半秒预算不适用于回退后的 V。一次 1080p 噪声 JPEG 含头为 622,270 字节，在 1024 kbps 下需扣除约 4.86 秒的发送预算。这个换算没有计入传输与解码时间，复杂画面仍可能出现较长刷新间隔。

## 互通范围

- TLS 1.2 或更高，叶证书 DER SHA-256 绑定，LRPC1、pc_auth、pair、adaptive-v3、files-v1。主设备只能使用一个 display 或 controller 连接。主设备显示画面时，Mac 用户可另行审批一个仅供 controller 使用的公钥。每条数据通道重新验证签名。
- Mac 接收端支持原分辨率 V、H 和含 PNG 图块、缓存引用或光标的 F 帧。跟随采集尺寸变化，不主动切换显示器分辨率。发送统计仅在 Mac 本地可见，未增加独立 status 报告。
- 输入类型为 move_abs(x,y)、move(dx,dy)、button(button,down)、pointer_button(x,y,button,down)、wheel(vertical,horizontal)、pointer_wheel(x,y,vertical,horizontal)、key(code,down)、text(text)。真实模式须额外开启键鼠权限。Windows 虚拟键 91、92 对应左右 Command，0x19D 保持右 Control。支持常用物理键，尚未覆盖所有布局。
- files-v1 每次连接执行一次 list、upload 或 download，每页最多 64 项，分块最多 65536 字节。SHA-256 和长度校验通过后才发布，重名自动编号。Mac 端只公开用户选定目录的非隐藏普通文件，不跟随链接。剪贴板仍关闭。

## 构建 18 的文件取消与保存确认

沿用 files-v1，每个操作单独建立认证连接。最后一个数据块和零长度结束标记都不能单独触发落盘发布。发送端还要发送含长度和 SHA-256 的 `finish`，接收端核对后才发布并通过 `saved.name` 返回实际文件名。

Swift 上传接口在提交 `finish` 前取消会抛出 `CancellationError`。提交后如连接中断、等待被取消或回执无效，返回 `TransferError.uploadUnconfirmed`。此时对方可能已有完整文件，应用允许手动刷新列表，不自动补发。对方明确返回校验失败或未授权时仍按拒绝处理。合法回执后的列表刷新使用独立连接，失败不会改变已确认的保存结果。未增加线上字段或新的授权方式。

- `python -m pytest -q scripts/test_apple_loopback.py::test_swift_files scripts/test_apple_loopback.py::test_swift_file_recovery` 连接本机 Python 合成接收端。可设置 `HANDY_TEST_SIMULATOR` 选择 iPhone 或 iPad 模拟器。保持同一条桌面连接，分别在上传第一个分块和最后一个分块后取消。用 131,073 字节测试文件重试和重名。下载暂停在 65,536 字节时，先验证按键、中文文本、光标画面及该帧 ACK，再中断文件连接。另行取消一次下载，最后核对成功重试的全部字节和保留的同名原文件。
- 同一测试在发布后分别丢弃回执、等待取消、返回无效名称或缺少错误码的响应。四次均要求提示待核对，包含空文件。另用错误摘要验证明确拒绝。检查请求次数、最终目录和文件内容，确保没有自动重传或遗留临时文件。
- 最后再发送一条合成文字，等测试端应用后移动光标，并等查看器收到相应画面再断开。此前在本机观察到，发送文字后立即停止会话时，输入可能尚未应用。测试只验证连接期间的输入和画面反馈，不保证断开前排队的输入全部执行。
- `swift test --package-path ipad --filter TransferPermissionTests.testInterruptedUpload` 反向验证 Mac 接收端。独立的 TLS 连接上传长度未知的文件，收到第一块后保持等待，同时通过桌面移动模拟光标、列出共享文件。临时文件不可见。断开上传后重新传输并核对编号副本，再在下一次上传中停止接收，确认临时文件清理完成。
- `bash scripts/check-mac-entry.sh` 使用离屏模型核对取消上传、取消下载、回执缺失、刷新中止、关闭会话和迟到的文件选择回调。以上仅用合成内容，未连接真实电脑或测试第三方文件提供方。

## W-004 Windows 视频与文件回放

两份合成样例来自 Windows 分支的 9457c93。以下测试使用仓库内相同的原始字节。Mac 运行 Swift 包测试时可用 `swift test --package-path ipad --filter PCVideoTests` 单独复测视频。

- [视频](pc-v3-video.json)含五个 H 和一个 F。每个 H 都按一个 Annex B 访问单元处理，识别三字节或四字节起始码，校验摘要、切片顺序、编码尺寸、序号与光标。1280 × 720 每帧四切片，尺寸切换后按新的 SPS 和 PPS 重建会话，322 × 182 每帧两切片，裁掉右边和底边各一个补齐像素后按 321 × 181 显示。使用 VideoToolbox 解码和 vImage 视频范围 BT.601 转换。第六帧的无损 PNG 重置按左上角开始的 RGB8 行序核对 SHA-256。
- Mac 合成样例的五帧均由系统报告硬件解码。Mac、iPhone 17 Pro 和 iPad Pro 11 英寸模拟器的 20 个采样点最大单通道误差均为 3，样例容差为 14。两个模拟器都没有报告是否使用硬件。这些样例不测真实桌面帧率。
- `python -m pytest -q scripts/test_apple_loopback.py::test_swift_video` 通过 PC 认证与 TLS 回环回放正常链和截断第 2 帧的故障链。正常链确认 1 至 6。故障链只确认第 1 和第 6 帧，其间仅发一次 video_error，并丢弃尚在传输中的预测画面，等待独立画布恢复。
- `swift test --package-path ipad --filter TransferPermissionTests.testWindowsFileTranscriptsAgainstMacReceiver` 使用六个独立签名连接向 Mac 回放[文件轨迹](pc-v3-files.json)。覆盖空文件、65536 加 1 字节、Unicode 重名、错误摘要拒绝、下载和分页末尾。最终保留三个正确文件，没有残余临时文件。
