# 独立文件通道 files-v2

## 权限和边界

每次查询根目录、读取一页、下载或上传都新建一条已配对的 TLS 连接。连接只执行一个请求，无需占用桌面或输入连接。被控端先检查设备的文件权限，再使用本轮由本机选择的范围和写入权限。请求不能指定或修改这两项授权。结束本轮后，设备浏览授权随之失效。

| 本轮范围 | 可见内容 | 上传 |
| --- | --- | --- |
| transfer | Handy 传输目录 | 由本轮 writable 决定 |
| device | 被控端开放的本地卷，以及可选的传输目录 | 需同时满足本轮、目标卷和目标目录的写入权限 |

Windows 在当前进程的用户权限内处理文件，无需为这一功能提权。设备视图包含本地固定盘、可移动盘、光盘和内存盘。光盘按只读处理。网络映射、SUBST 别名、重解析点、符号链接、联接、硬链接文件和未完成的临时文件均不开放。Handy 的数据目录含配对密钥和配置，从设备视图隐藏并拒绝直接进入。使用专门的 transfer 根访问其中的 Transfers。

### 从控制端发起申请

1. 新版 Android 在「电脑文件」点「申请浏览磁盘」，横屏窄窗口显示「申请浏览」。选择「只读浏览」或「申请上传」。Windows 控制端可在文件窗口点「申请磁盘访问」。若设备尚无基础文件权限，先由被控端给这台设备开放文件功能。
2. Windows 完整版显示设备名称、身份摘要和请求范围。被控端本机核对后选择只读、允许上传和下载或拒绝，可选 15、30、60 分钟。审核期间 Handy 暂停远程输入并释放已按下的键鼠，避免让请求者点自己的授权。拒绝、超时或取消不扩大权限。
3. 批准后客户端重新认证、刷新位置。Android 可跨页、跨文件夹勾选普通文件，也可「本页全选」。点「下载」核对清单，选手机上的保存目录。要上传，先清空下载勾选，点「上传本机文件」多选，再进入电脑上的目标文件夹，点「上传到这里」确认。上传后如回执不确定，请先刷新确认，避免重复传输。
4. 在 Windows 完整版「文件访问」中也能预先选择已配对设备和开放时间。默认只读 15 分钟。到期、收回、结束本轮接收后恢复原有范围。要提前撤销，点「磁盘开放 · N」，选中该设备后点「收回所选」。关闭主窗口到托盘仍会保留有效授权。

独立 Handy PC 需在接收前通过「本次权限」选定已配对电脑和文件范围。不支持在线申请的被控端由本机用户手动开放，控制端随后刷新「所有位置」。接收端安装目录、配对资料与受保护的数据目录不能作为任意上传目标。

在 Mac 端「共享此 Mac」中可单独选择传输文件夹，也可开启本轮浏览本地卷。一开始只允许下载，上传需要单独开启。未选传输文件夹时设备模式仅提供本地卷及用户主目录，旧版文件通道关闭。仅本轮核准的主设备可以访问，邀请的第二台控制设备不能继承文件权限。隐藏项、符号链接、硬链接文件、钥匙串目录和网络卷不在设备浏览范围。卷目录在首次授权浏览时固定，本轮新增的卷需要重新开始共享。

设备浏览会公开所选范围内的文件名和可读文件内容，Windows 上还包括隐藏文件。允许写入时，对方可以在当前用户可写的位置新建文件。仅向可信设备临时授权，下载场景可选只读。无删除、重命名已有文件、执行文件、创建目录或递归扫描指令。目录的权限提示不保证具体文件可访问，系统 ACL、介质状态和剩余空间仍可能使操作失败。

## 认证和帧

每个文件连接都重新核对已保存的 TLS 主机证书和本次随机挑战。使用哪种身份由用户选中的配对记录决定。

| 配对类型 | 文件连接的认证 | 签名内容 |
| --- | --- | --- |
| Windows、Apple 或 Android 的电脑配对 | pc_auth，Ed25519 公钥和签名均为小写十六进制 | 依次将 LRPC1、host、nonce、files-v2、name 用单个 LF 连接，按 UTF-8 编码 |
| Android 原有的 Windows 手机配对 | auth，保留已配对证书，以 RSA SHA-256 签名 | 依次将 LRO1、host、nonce、files-v2 用单个 LF 连接，按 ASCII 编码 |

两种签名末尾都不带换行。Android 连接 Mac 使用电脑配对。首次配对时，两边核对屏幕上的安全码并分别批准。此后从应用私有存储中按主机地址、已固定证书和客户端公钥共同匹配身份。文件页不创建新密钥，身份缺失或证书变更时直接停止。主机只允许本轮批准且具备文件权限的设备访问。Android 电脑配对的文件连接仅使用 files-v2，失败后不会换用手机证书。

Android 原有的 Windows 手机配对仅在初次协商收到旧版明确返回的代码 -1 和消息 Invalid office request 时，才会新建 files-v1 连接浏览旧版传输目录。Windows 控制端可在首次探测收到旧版针对未知电脑通道的专门响应（-2，Invalid PC identity）时浏览旧版目录。Apple 桌面内入口按已认证的能力列表选择协议，独立入口遇到旧版无法区分的权限错误时需手动点「打开旧版传输目录」。普通授权拒绝、超时、证书、校验或存储失败不自动回退。禁止因出错把已选择的设备路径改投传输目录，禁止自动重发上传或下载。

控制消息以四字节无符号大端长度、一个 ASCII 字节 J 和 UTF-8 JSON 对象传输，长度包含 J，JSON 正文上限 32768 字节。认证通过后，接收端首先发送一条问候消息。

~~~json
{"type":"files","scope":"device","writable":true}
~~~

旧版 files-v1 保持原有问候、请求和列表格式，始终限于传输目录中的单层普通文件。本轮只读约束也适用于旧版上传。旧版问候无法携带只读提示，接收端在发送 accept 前拒绝写入。

## 可选的磁盘访问申请

一条已通过普通文件认证的 files-v2 连接可以只发送一个 `{"type":"request_access","writable":false}`，需要上传时将布尔值改为 `true`。Windows 完整版在等待本机确认期间返回 `{"type":"waiting"}`，等待上限 60 秒。终态为 `{"type":"access","result":"granted","writable":false}`。result 也可能是 denied、expired 或 busy。申请写入后仍然可能只获准读取。客户端只能以接收端给出的结果为准。

当前申请连接不能继续读写。批准后客户端必须重新建立文件连接、取得新的范围并重新请求位置。旧连接不会继承新权限。申请不支持时不要重发上传，也不能用传输目录替代原来的磁盘路径。

## 根和路径

下面的示例依次展示单个请求及其响应。根的 id 仅用于请求，name 仅用于显示。Windows 使用 transfer 和大写盘符作为标识。Mac 可仅返回本地卷，不要求存在 transfer。跨平台客户端将标识视为不透明的字符串，不从显示名推导路径。

~~~jsonl
{"type":"roots"}
{"type":"root","id":"transfer","name":"传输目录","writable":true}
{"type":"root","id":"C","name":"C:\\","writable":true}
{"type":"root","id":"E","name":"E:\\","writable":false}
{"type":"end","more":false}
~~~

- 根 id 由 1 至 48 个 ASCII 字母、数字、下划线或连字符组成，必须匹配本轮提供的根。每次请求重新核对。
- path 是从根起的目录名数组，根目录用空数组。最多 64 个分量。以单个正斜杠拼接后 UTF-8 长度不超过 8192 字节。文件名另由 name 提供。上一级通过移除末尾分量实现。
- 每个目录名和文件名均为 1 至 255 个 UTF-16 代码单元。允许中英文、内部空格、扩展名和有效的非 BMP 字符。禁止未配对的代理项、U+0000 至 U+001F、尖括号、冒号、双引号、正反斜杠、竖线、问号和星号。禁止结尾的点或空格、以 .lanremote-tmp- 开始的名称和 Windows 保留设备名。保留名按第一个点前的部分去尾空白，忽略大小写，包含 CON、PRN、AUX、NUL、CONIN$、CONOUT$ 和以 COM 或 LPT 加单个 0–9、¹、² 或 ³ 组成的名称。

## 分页

~~~jsonl
{"type":"list","root":"C","path":["工作 资料"],"offset":0}
{"type":"dir","name":"图片"}
{"type":"file","name":"记录.txt","size":3}
{"type":"end","more":false}
~~~

offset 为 0 至 2147483647 的整数。每页最多 64 个条目。Windows 先列目录，再列文件，各组按不区分大小写的名称排序，同名时按原名排序。more 为真时，用本次 offset 加返回的条目数请求下一页。各页独立读取，目录发生变化时可从第一页刷新。

## 上传和下载

~~~jsonl
{"type":"upload","root":"C","path":["工作 资料"],"name":"记录.txt","size":3}
{"type":"accept"}
~~~

上传 size 为 0 至 2⁶³−1，未知长度用 -1。收到 accept 后，发送方直接写入四字节无符号大端长度和 1 至 65536 字节原始数据，无 J 字节。发送四个零字节终止数据流，随后恢复 JSON 帧。以下示例对应三个 ASCII 字节 abc。

~~~jsonl
{"type":"finish","size":3,"sha256":"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"}
{"type":"saved","name":"记录 (1).txt"}
~~~

在目标目录内先写临时文件，校验实际长度和小写 SHA-256，发布前复核当前授权。原子发布遇到重名时自动加序号，保留原文件。只有 saved 确认最终名称。提交后丢失回复时结果未知，应刷新核对后再决定是否重传。校验失败、取消或未提交即断开时清理临时文件。

~~~jsonl
{"type":"download","root":"C","path":["工作 资料"],"name":"记录 (1).txt"}
{"type":"download","size":3}
~~~

接收端随后发送同样的数据块、零长度和 finish。即使为空文件也需要零长度和摘要。下载方校验通过后方可报告完成。传输期间撤销权限或连接中断时，未完整接收并校验的数据不可当作成功结果。

## 错误

文件操作失败可返回 type 为 error、code 为 -7 的消息。常见 message 包括 read_only、invalid_request、invalid_path、invalid_name、invalid_size、root_unavailable、folder_unavailable、file_unavailable、file_changed、disk_full、name_conflict、checksum 和 storage_error。服务端不回传本机绝对路径或系统异常文本。身份未通过或授权撤销沿用外层的 -2 和 -4。中途断流时直接终止当前操作。

## 跨端验证

### 可重复的自动测试

在项目根目录运行以下测试。Windows 端需要 Python 测试依赖、JDK 21 和 Android 项目内的 Bouncy Castle 库。用例临时生成身份和证书，TLS 只绑定 127.0.0.1，磁盘枚举替换为模拟卷。测试不需要用户的证书、配对文件、真实磁盘清单或桌面会话。

~~~powershell
python -m pytest -p no:cacheprovider -q tests/test_android_pc.py tests/test_android_files.py tests/test_file_browser.py tests/test_file_transfer.py tests/test_pc_browser.py tests/test_pc_files_resilience.py tests/test_pc_upload_confirmation.py tests/test_pc_remote.py
~~~

其中 `test_pc_and_mobile_use_independent_concurrent_grants` 让两个客户端在接收端同时提交同名文件，随后同时下载原件。另一个分支在提交前仅撤销手机授权。应保留原件和各自成功保存的副本，无未完成文件，也不应触发屏幕采集或输入。回执用例还会模拟连接中断、错误的响应类型和无效的保存文件名，确保客户端提示先核对目录。

在有 Xcode 的 Apple 源码目录中运行以下 Swift 测试。缺少可选联调环境变量时，依赖外部测试夹具的用例会跳过。

~~~sh
swift test --package-path ipad --filter PCFileTests
swift test --package-path ipad --filter TransferPermissionTests
~~~

### 已运行的跨语言联调

本轮另用临时测试适配器验证了两条链路。应用层消息和二进制块原样转发。Windows 端负责本机 TLS，Swift 端在临时 Linux 副本中经标准输入输出传递数据，使用 OpenSSL 执行 Ed25519 和 SHA-256，并适配文件系统调用。测试适配器和临时身份均不随应用分发。

1. **Android 到 Swift 接收端**。实际运行 Android 的 PcPairing、PcIdentity 和 FileTransfer，用临时目录模拟 Android 私有存储。测试端核对双方安全码后批准配对。Swift 使用 PCProof 校验公钥、随机挑战和 files-v2 签名，再由 PCStream.serveFiles 提供仅含模拟卷的设备视图。忘记配对后再次打开身份应失败。
2. **Swift 到 Windows 接收端**。通过 OfficeReceiver 的配对审核授权测试公钥，仅授予文件权限。Swift 的 PCFiles 按同一身份逐次签名，Windows 在真实文件服务入口校验签名和本轮授权。

两条链路各执行四个独立文件连接，依次读取位置、列出子目录、上传、下载。使用带中文、空格和表情符号的文件名，上传 65,539 字节以跨越分块边界。检查原件未变、回执返回带编号的实际名称，下载后逐字节比对。上述联调覆盖应用协议，Apple 原生网络栈、系统选择器、设备权限弹窗和界面需在对应平台另行验证。
