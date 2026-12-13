# Handy 电脑双向互通

适用于 Mac 控制 Windows、Windows 控制 Mac 和 Apple 移动客户端。默认 TCP 47993。协议以当前分支的实现与回放测试为准。

## 先确认配对和首帧

1. 每条连接独立建立 TLS 1.2+，接收端先发送 J 消息 hello，包含 host 和 nonce。host 必须与本次 TLS 叶证书的 DER 字节 SHA-256 小写十六进制相同。已有绑定时必须同时匹配本地保存的指纹。nonce 是 32 字节随机数的无填充 URL 安全 Base64。
2. 每次都用当前连接的新 nonce 签名。将 LRPC1、host、nonce、codec、name 依次用单个 LF 拼接，末尾不加 LF，使用 UTF-8 和 Ed25519。在设备上持久保存身份，私钥不能出设备。pc_auth 有且只有 type、key、signature、name、codec 五个字段。key 是 32 字节原始公钥，signature 是 64 字节原始签名，均编码为小写十六进制。name 使用 1 至 63 个字母、数字、下划线、空格、点或连字符。两端签名前保持同一字符串，不在验证时重新规范化。
3. 首次连接使用 codec=pair。核对码取签名原始字节的 SHA-256 大写十六进制前 12 位，每 4 位一组。被控端由用户批准，返回 paired 或 denied。只有收到 paired 后才保存指纹。结束这条连接。反向控制须由另一台主机单独授权。
4. 新建连接并签名 codec=adaptive-v3。发送 pc_auth 后立即发 config。若等待 ready 才发 config，双方都会超时。最小互通配置如下。

~~~json
{"type":"config","width":1920,"height":1080,"display":true,"adapt":false,"video":false,"strategy":"office","rate_kbps":4096,"role":"display"}
~~~

5. 接收 ready、state 和媒体包。adapt=false 保持主屏原分辨率，首个 ready 的尺寸为暂定值。按 state 和实际媒体头更新几何，不能把请求的 1920 × 1080 用作固定画布。完整画面显示后开启键鼠输入。显示确认使用 {"type":"ack","sequence":1}，序号取该帧头。首屏 V 同样需要确认。控制器单独使用 role=controller，display、adapt、video 均为 false，不等待画面。
6. J 消息与媒体共用有序通道。收到 ping 及时回 pong，允许 keepalive、status 和后续 state。UI 被阻塞时仍要处理保活。断开前尽力释放键鼠并发 stop，接收端也须在中断时释放该设备按下的键和按钮。

## 传输格式

先读 4 字节无符号大端长度 L，再完整读取 L 字节，含 1 字节类型和正文。不能假设一次读取就是一包。J 正文为 UTF-8 JSON，最多 32768 字节。媒体正文最多 1048576 字节。整数均为大端。以下头部偏移从类型之后的正文开始。

| 偏移 | 字段 |
| --- | --- |
| 0、1 | u8 版本 1、u8 标志。位 0 表示重置，位 1 表示本帧最后一包 |
| 2 | u32 序号，同帧分片共享序号，按无符号 32 位回绕 |
| 6、8 | u16 桌面宽、高 |
| 10、12、14 | u16 光标 x、y 和 u8 可见性 |
| 15 | V/H 的 u32 负载长度，或 F 的 u16 复制数和 u16 图块数 |

- V 为独立 JPEG。H 为 H.264 Annex B 访问单元，重置包带参数集和关键帧。解码失败时客户端发送一次 video_error，请求重建无损基准。不要在依赖帧之间随意跳包。
- F 先应用复制，再应用图块。复制使用 6 个 u16 表示源 x、y、目标 x、y、宽、高，重叠时先存源区域。每个图块为 4 个 u16 的 x、y、宽、高，再跟 u32 缓存号和 u32 PNG 字节数。长度为 0 表示使用已存在且尺寸一致的缓存图块。缓存编号 1 到 256，边长最多 64。重置时清空缓存。
- 只在整批最后一包后展示并发送 ACK。只移动光标的 F 可能同时有零个复制和零个图块。可以合并已完成的待显示画面与累计 ACK，必须保持所有增量依赖，不能把半帧当作完整图像。

### 电脑查看器的渐进重绘样例

用同一个解码器依次读入 [pc-v3-refine.json](pc-v3-refine.json) 的 11 个合成包。每个 `wire_base64` 含完整长度前缀。每包都能独立完成一个序号的显示，解码时仍需保留上一帧。图像为 576 × 512，鼠标单独绘制。

| 序号 | 验证内容 |
| --- | --- |
| 1 至 4 | JPEG 预览、仅光标、两批 PNG。第 4 次显示应完整还原原图。 |
| 5 至 9 | H.264 关键帧，然后以四批 PNG 重绘。第 7 次显示时右下角像素应为 RGB (255, 0, 127)。第 9 次完整还原。 |
| 10 至 11 | 第 10 次仅隐藏光标。最后用一批带重置标志的 PNG 恢复第 4 次的原图。 |

按每包的 `sequence`、`size`、`cursor` 核对结果。仅对提供 `rgb8_sha256` 的序号核对像素，使用从左上角开始的 RGB8 行数据，不含行填充。保留的旧快照不可被后续更新改写。

渐进阶段只更新完整图块，不做滚动复制。V、H 或显式重置均清除图块缓存。新引用必须来自清除后已经收到的 PNG。旧版安卓查看器需要完整重置，不能直接套用此样例。

## 键鼠

绝对坐标以被控端实际画面左上角为原点，扣除等比显示的黑边并处理 Retina 缩放。末像素映射到宽减一和高减一。点击及滚轮使用含坐标的原子消息。按钮 1、2、3 分别为左、中、右。滚轮竖向正值向上，标准一格为 120。

~~~json
{"type":"move_abs","x":64,"y":32}
{"type":"pointer_button","x":64,"y":32,"button":1,"down":true}
{"type":"pointer_button","x":64,"y":32,"button":1,"down":false}
{"type":"pointer_wheel","x":64,"y":32,"vertical":120,"horizontal":0}
{"type":"key","code":17,"down":true}
{"type":"key","code":17,"down":false}
{"type":"text","text":"输入法已确认的文字"}
~~~

key.code 支持虚拟键和 PC Set 1 物理扫描码。物理编码为 0x100 | scan，E0 扩展键再置 0x80，例如主回车为 0x11C，小键盘回车为 0x19C。不能直接使用 macOS 的硬件 keyCode。语义快捷键和物理键分别处理。text 每条最多 16384 字节 UTF-8，允许换行、回车和制表符。输入法只发送确认后的文本。

## 双向快捷键约定

Windows 查看器可在「键盘」中选择「控制 Mac 时将左 Ctrl 映射为 ⌘」。对端明确报告 platform=macos 时默认开启，其他对端默认保留物理键位。启用后，左 Ctrl 发送虚拟键 91，右 Ctrl 保留扩展扫描码 0x19D。菜单中的 Mac 快捷键始终发送明确的虚拟键。例如 ⌘C 为 91 按下、67 按下、67 抬起、91 抬起。实体 C 则会发送物理码 0x12E。退出控制仍用本机 Ctrl + Alt + Home。

建议 Mac 接收端将虚拟键 91、92 分别映射为左右 Command，17 为 Control，18 为 Option，16 为 Shift。请保留物理 Ctrl、Alt、Shift 的原始语义。Mac 控制 Windows 时，可由 Mac 查看器在快捷键模式把 Command 映射成 Windows Ctrl，显式提供 Win 键操作。两端只在发送端选择语义映射，避免重复交换修饰键。

[双向键盘样例](pc-v3-keys.json) 使用合成输入。每条 wire 记录是一条 J 消息的 JSON 内容。只在内存回放，切勿将样例送往真实桌面。

- `windows_to_mac` 有 14 组。physical 中的 vk 是消息虚拟键，scan 是不含前缀的扫描码，extended 表示 E0。release 模拟失去焦点，shortcut 则直接调用菜单组合。mac_keycodes 与 wire 逐项对应，Apple 端可用 `PCKeys.macKey` 核对。0 对应实体 A 键，不能作为未匹配的标记。
- `apple_to_windows` 有 10 组，覆盖语义快捷键、物理键、重复修饰键、断开释放和已提交的 Unicode 文本。win_input 给出模拟 Windows 接收端产生的 KEYBDINPUT 字段 wVk、wScan、dwFlags，依次记为 vk、scan、flags。text 使用标准 UTF-8 传输，Windows 端逐个 UTF-16 码元生成按下和抬起。stop 用于检查清理，连接中止时也须释放本会话的按键。
- 使用 `python -m pytest -q tests/test_pc_keyboard_contract.py` 核对 Windows 发送与接收。真实键盘布局、系统保留快捷键和输入法组合状态需要独立验证。

## 文件

每个操作单独用 files-v1 签名连接，等待 files 消息。上传时发送 upload(name,size)，待 accept 再发文件。下载时发送 download(name)，先收 download(size)。数据块使用 4 字节大端长度和原始文件字节，每块最多 65536 字节，不加 J 类型字节。发送 0 长度结束后恢复 J 消息，发送 finish(size,sha256)，摘要用小写十六进制。上传成功回复 saved(name)。列表使用 list(offset) 和多条 file(name,size)，以 end(more) 结束。临时文件校验通过才发布，名称只接受单层普通文件。clipboard-v1 需要额外的剪贴板授权和同一身份的活动显示连接。

## PC 接收端可选能力

在完成 PC 认证后的 ready 中，可以附带 platform 和 capabilities。Windows 显示会话使用 platform 值 windows，macOS 使用 macos。capabilities 是字符串数组，空数组表示仅观看。客户端忽略陌生能力。没有该字段的旧版 Windows 沿用原有操作。早期 Mac 接收端报告的上限是 4 fps，缺少能力数组时，Windows 查看器不会在同一连接中再次发送 config。

| 能力 | 含义 |
| --- | --- |
| input | 当前会话允许发送键鼠和文字 |
| reconfigure | 连接中接受后续 config |
| display-mode | 支持临时更改显示模式，仍需用户主动选择 |
| viewport | 支持可选 display_target 字段匹配平板像素 |
| files-v1 | 可另开签名文件通道 |
| clipboard-v1 | 允许活动显示会话另开剪贴板通道 |
| h264 | 接收端能编码 H.264 |

能力列表用于界面提示。接收端仍要对每个操作独立验证授权。不会因客户端声明能力而授予权限。桌面与文件操作保留独立通道。仅在 PC 身份通道增加这些字段，移动端原有认证和消息格式保持兼容。

## 视频和文件联调

[视频样例](pc-v3-video.json) 记录 Windows 编码器生成的五个 H 包和一个无损 F 重置包。每个 wire_base64 包含四字节大端长度、类型和正文。H 正文的 v1 头为 version(u8)、flags(u8)、sequence(u32)、桌面宽高(u16 × 2)、光标 x 和 y(u16 × 2)、visible(u8)、压缩数据字节数(u32)，全部使用大端序。flags 的位 0 表示重置，位 1 表示完整帧。

每个 H 包包含一个完整的 Annex B 访问单元。同一帧可能含多个切片，起始码可能为三或四字节。遇到重置时读取新的 SPS 和 PPS，按帧提交全部切片。coded_size 是编码尺寸，奇数宽高的最后一个补齐像素不属于桌面，显示和输入均用 size。验证时按 rgb_samples 中的 x、y、R、G、B 比较，允许各通道相差 rgb_tolerance。不同硬件色彩转换可能有微小差别。最后的 F 清空缓存并按 RGB8 行序校验 SHA-256。无法解码 H 时，一次发送 video_error 请求无损恢复，避免继续使用失去参考帧的预测链。

[文件样例](pc-v3-files.json) 展示同一空目录中先后执行的六个操作，每次新建已经授权的 files-v1 通道。每个文件第 i 个字节为 i 对 251 取余，i 从 0 开始。message 是 J 包正文，chunks 是未经 J 封装的数据块。prefix_hex 表示长度的四字节大端编码。单块摘要只供自测，线上仅发送最终文件摘要。校验失败的测试特意用错误摘要，应收到错误且目录中没有残留。样例里的重名后缀为 Windows 保存结果，客户端应使用对端实际返回的名称。

从仓库根目录执行 `python -m pytest -q tests/test_pc_wire_examples.py` 可离线解码 H/F 并用临时目录和真实 Windows TLS 接收代码回放文件操作。性能测量入口为 tests/pc_performance_smoke.py，需要将仓库根目录加入 PYTHONPATH。使用隐藏窗口与合成内容，不会采集或控制真实桌面。帧率统计到 Tk 提交绘制为止，不包含硬件扫描输出。

## 自测

[五段会话样例](pc-v3-sessions.json) 来自 Windows v0.10.0 协议基线 7dca67f 的本机 TLS 回环。使用同一临时接收端和同一合成控制端，每段建立新的 TLS 连接。方向以主控端为 client、被控端为 host。J 的 message 是解码后的 JSON，媒体的 wire_base64 是包含长度和类型的完整包。check 是本地展示的核对码，revoke_after_event_count 表示执行撤销前已记录的事件数。这两个值都不放入协议字段。

| 场景 | 预期 |
| --- | --- |
| pair_denied | 拒绝首次配对，返回 denied，无数字错误码 |
| pair_allowed | 新挑战下重新签名，同意后返回 paired |
| display_stop | 新连接发送 pc_auth 和 config，接收真实 ready、state、status，完整画面确认、心跳、合成输入、stop |
| display_revoked | 保持按键和鼠标按下时撤销。主机异步检测，可能仍有在途画面，随后 error -4，主机释放输入 |
| revoked_reconnect | 用原密钥和新挑战重新连接，授权失败，error -2，不开始捕获 |

状态和定时消息允许交错。不要固定比对随机挑战、延迟和帧率。用 python -m pytest -q tests/test_pc_sessions.py 验证现有样例并运行一次新会话测试。

从仓库根目录运行 python -m pytest -q tests/test_pc_interop_fixture.py tests/test_pc_remote.py。Swift 离线解析使用同目录的 pc-v3-fixture.json。先比较签名和帧边界，再比较 PNG 像素，JPEG 仅比较几何和光标。样例不包含可用于真实配对的私钥。
