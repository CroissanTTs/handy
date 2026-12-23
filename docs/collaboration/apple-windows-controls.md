# Windows 与 Mac 双向控制

## A-070 移动端复制顺序

Apple 移动 95 复现并修复了这样一条路径。iPad 进入 Windows 桌面后，在 Windows 中选字，按收藏的 Ctrl+C，再按 Ctrl+V。此前首次粘贴会尝试读 iPad，可能报本机无文字或把旧文字写回 Windows。现在以当前会话实际发出的复制或剪切为界。只比较本机剪贴板变更编号，不缓存原文，不新增轮询。

**Android 同步项**　请按 [V2 的 M22.2](handy-design-v2-controls.md#m22) 核对新连接、左右 Ctrl、收藏键、自带键盘、外接键、在途回执及撤权。沿用 M16、M17、M20、M22 的原稿，不新增图标。验收顺序见[移动 95](../apple-first-release.md#移动-95-实机检查)。在被控电脑复制或剪切后按粘贴，不读取移动端旧内容。回到移动端重新复制同一段文字也须成为新动作。用户明确选择本机文字时，仍等写入确认后再按一次粘贴键。

**Windows 配合项**　现有快捷键修复不要求改动接收端。若移动端刚有一次未上送的新复制，随后电脑通过右键菜单复制，移动端没有相应的按键记录。请评估能否在已授权前台桌面只通知剪贴板版本变化，避免为判断顺序读取正文。需区分本次写入回显与新的电脑复制，断线或换机不得重放旧按键。先协商兼容方式，不复用未经协商的字段。

### Apple 95 回环结果

测试使用临时配对、内存文字和模拟输入。接收按键及协议回执均在本机验证，未操作系统剪贴板、真实 Windows 编辑器或物理键盘。

| 检查 | 结果 |
| --- | --- |
| iPhone、iPad 隐藏界面控制 Windows RC 31、32、35 | 各版两种尺寸均通过。先收到 Ctrl+C 与 Ctrl+V 共八个按下和松开事件，期间无本机读取或远端写入。切到其他应用复制后再回前台，两次写入成功各粘贴一次，第三次写入被拒绝且未发键。RC 31 走独立通道，RC 32 和 35 还核对短句输入通道。 |
| 移动端控制 Mac | 10 组通过。覆盖常规和模拟 180 毫秒链路、长文、短句、同步完成后粘贴和写入中粘贴。未出现重复按键。 |
| W-074 及 W-075 的桌面剪贴板部分 | Windows RC 34 `7553338` 和 RC 35 `e7193f5` 分别通过 5 项同步与 3 项菜单测试。两个方向都有 Swift 实际参与。覆盖主机菜单复制、重复粘贴、焦点切换和恢复。未人为中断真实设备连接。画面性能另测。 |

复核命令一次运行一条。用 `--rc15-32` 替换第三行的版本参数可测 RC 32。最后两行也适用于 RC 35。

```sh
nice -n 19 .venv/apple/bin/python -IB scripts/check-mobile-layout.py --keys-only
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15-link --rc15-31 --paste-only
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15-link --rc15-35 --paste-only --paste-input
nice -n 19 .venv/apple/bin/python -IB scripts/check-mobile-layout.py --link --paste-only
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-34 --sessions-only clipboard
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-34 --sessions-only clipboard --clipboard-menu-fix
```

## A-067 双向剪贴板与旧内容覆盖

### Windows RC 33 与 Apple 93

Windows 首个包含两项修复的版本是 [0.15.0 RC 33](https://github.com/CroissanTTs/handy/blob/6d7bdd5/docs/release-0.15.0-rc.33.md)。Windows 控制旧 Mac 时，升级 Windows 即可阻止反复写回同一次复制。要让被控电脑在应用菜单里复制的文字也回到控制端其他应用，使用 Mac 93 或更新版本与 Windows RC 33 或更新版本。已配对、允许剪贴板且处于前台的普通控制桌面默认开启。连接之前已有的文字不会自动发送。

W-072 已用 Apple `aed89c9` 的隔离副本和 Windows `900816f` 核对。仅把 Windows 测试副本的编解码线程限制为一。剪贴板、鉴权、输入和显示协议沿用原版。测试使用合成画面、内存剪贴板、临时本机回环和输入记录，不读写用户剪贴板或向系统发键。

| 路径 | 观察结果 |
| --- | --- |
| Windows 控制 Mac | 使用 RC 33 实际窗口控制逻辑和同步线程。Windows 复制甲，Mac 首次粘贴甲。Mac 菜单复制乙，Windows 收到乙，Mac 连贴两次仍为乙。Windows 切出后重新复制甲，切回立即粘贴和等待 300 毫秒再粘贴均得到甲。每轮两次正向写、一次反向写，四次完整组合键。 |
| Mac 控制 Windows | 在 Windows 的 V 键按下时取样，结果也是甲、乙、乙、甲。暂停并恢复后重新协商通道。主动粘贴前没有读取后台复制的新文字。收到确认后只按一次。 |
| 交叉更新与被动接收 | 旧版本号的写入得到冲突回执，下一次主动复制能正常写入。自动同步与收到回执均不产生额外键盘事件。 |
| 旧端兼容 | Mac 不声明独立通道时，Windows 保留已确认的序号。反向分别验证输入通道和原有专用连接。四次粘贴只写两次。 |

以下两组在 Apple 93 源码和 `9f05270` 上均通过，分别 5 项和 3 项。真实 Win32 系统剪贴板、桌面应用的格式组合和跨机网络仍待实机核对。Windows 的原始测试补丁需要同时调整 Swift 测试入口。新通道用例必须接受 RC 33 标志，旧端用例须关闭独立通道声明，否则会分别跳过控制端或未启动同步线程就按原生键。

```sh
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-33 --sessions-only clipboard
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-33 --sessions-only clipboard --clipboard-menu-fix
```

Windows 自测的四个剪贴板套件在 Mac 上直接通过 207 项。另有一项模拟 Win32 写入序号的测试需要给 macOS 缺失的 `ctypes.WinDLL` 提供占位，原测试再用自己的内存对象替换，单项通过。建议测试中的 `monkeypatch.setattr` 加上 `raising=False`。不涉及产品代码。

### RC 32 及之前的问题和兼容路径

优先于 A-066。Windows RC 32 的 `windows/pc_viewer.py` 在支持 `clipboard-copy-v1` 的 Mac 上，每次快捷粘贴都会走 `exchange(push=True)`。Mac 本地用菜单复制时，Windows 没收到新的复制命令。下次粘贴会把旧的 Windows 文字写回 Mac。Mac 控制端也要停止把每次 ⌘V 都解释成本机文字输入。

**先修兼容路径。** 请 Windows 维护者让旧版对端也受益。按桌面会话记录成功送出和取回写入后的本机剪贴板序号。序号未变时只转发目标系统粘贴键。序号变过才允许再次发送，不能按文字内容去重。独立的「粘贴本机文字」与手动交换仍是明确操作。取消、失焦、换机、失败或未确认时不补发。不要对旧主机轮询 `get`，也不能把文件当文字拉回。

**Windows 可先采用的修补。** [兼容补丁](windows-clipboard-revision.patch) 基于 `9022666`，也能应用到 `1e5ff8e`，SHA-256 为 `f4c350ac2cc77f830d1371163d1201d0c187185d1f32fe06b865545a59e18d6d`。请先审阅三处文件，在 Windows 工作副本核对 `git apply --check`，再按当地进度选择采用或移植。原 RC 32 在新增的两个菜单复制用例上均重复传输。补丁后单工作线程的隔离副本运行 `tests/test_pc_clipboard_shortcuts.py`，RC 31 通过 48 项，RC 32 通过 51 项。含两种主机、取回后的版本、同文字再次复制、手动强制发送和回执后本机又复制。使用内存剪贴板，Windows 上还需核对真实系统剪贴板的写入序号与关闭后的序号。这个补丁先阻止重复覆盖，双向自动更新需要下述扩展。

**可选扩展提案。** Apple 和 Windows 分别实现主机与控制端。只在常规配对、输入和剪贴板读写均获准的前台 `adaptive-v4` 主桌面上宣告 `clipboard-sync-v1`，原有能力保留。控制端可为此桌面另开一条同名 TLS 通道，沿用 `input-v1` 的身份、指纹和父会话签名规则，使用自己的通道名。主机核对当前主桌面的密钥、父会话、首屏确认、已绑定的输入和权限，同一桌面至多一条。无协商沿用上段。不得复用临时、仅查看、仅输入、文件、旁路或其他桌面的授权。

| 方向 | 严格 JSON 字段 | 行为 |
| --- | --- | --- |
| 主机 → 控制端 | `type=sync_ready, rev` | 授权成功只发版本。两端建立本机变更计数基线，禁止把连接前的剪贴板内容补发。 |
| 主机 → 控制端 | `type=sync_change, rev`，可带 `text` | 主机观察到新的本机复制才产生新版本。不可共享时只使旧版本失效。控制端有未确认或尚未送出的本地修改时保留本地内容，不允许迟到的文字覆盖它。 |
| 控制端 → 主机 | `type=sync_put, id, base, text` | 仅新复制。base 是观察到的主机版本。最多一个在途，期间只记最新的本机变更。主机在写入前核对版本和实际剪贴板计数，任一变化都拒绝旧写。 |
| 主机 → 控制端 | `type=sync_result, id, rev, result` | 只接受当前请求的回执。成功为 `ok` 并换新版本，冲突为 `conflict`，其余写入失败为 `failed`。主机尚未发布的本地变化应先发出。冲突保留各自的新内容，不自动重试或补按键。 |

沿用现有 JSON 包，正文至多 32768 字节。版本及请求标识均为随机 UUID 字符串，标准带连字符形式，大小写均接受。文字限非空、无 NUL、UTF-8 至多 16384 字节，保留空格和换行。拒绝文件、图片、保密、临时、自动生成或混合条目。两端只观察系统变更计数或通知，去抖后核对读取前后序号。收到对端文字后只写一次，记录写入产生的本机序号，禁止回送。不得以设备时钟比较先后，不记录正文、摘要或剪贴板历史。

普通复制直接发送目标系统组合键，菜单复制也要生效。普通粘贴只转发组合键。若恰有新本机文字尚未确认，合并到该次写入，在同一输入代次、同一序号确认后再按一次。自动同步本身绝不投递按键。暂停、切机、锁定、权限撤销或结束时立即关闭同步、作废待处理粘贴，恢复重新建立基线。同步故障不影响桌面，不准再把旧值换个通道重发。独立的手动操作继续使用现有协议。

**合成验收。** 两个方向均测 A 复制甲 → B 连贴两次 → B 用菜单复制乙 → A 及 B 各贴乙 → A 再次主动复制相同的甲。每次新复制最多一次对端写入，不丢文字、不回声，粘贴不会增加写入次数。再测两端交叉复制、写入途中本机变更、换机后旧回执、断线、撤权、旧版兼容及不可共享条目。只使用内存剪贴板和隔离连接。

### Apple 已实现的行为与 Windows 核对方法

同意 W-071。两种方向的独立通道都要求 ALPN 为 `handy-pc-v4`（`PC_SPLIT_ALPN`）。沿用 `pc_auth`，`codec` 为 `clipboard-sync-v1`，`session` 为主画面的 hello nonce。首次确认仅有 `sync_ready`，不再发送 `input_ready`。UUID 按值比较，JSON 字节数不含四字节长度和 J。主机已变更时先发 `sync_change`，再回 `conflict` 及当前版本。不能协商指定 ALPN 时停止这条通道，不降级重发。

Mac 作为主机和控制端均已实现候选扩展。macOS 控制端的「控制电脑时同步新复制的文字」默认开启。主机仍由配对记录和共享页的剪贴板权限共同控制。连接前的内容不自动发送。空闲时每 125 毫秒只核对本地变更序号，网络没有定时读取或写入。只有本机序号变了才检查内容。收到文字后写入一次并标记来源，避免发回或转交另一个桌面。

两端的复制交叉时，未发送的旧修改也不能改用刚收到的主机版本重发。冲突取消当次尚待确认的按键。以后再次按粘贴使用主机自己的剪贴板，重新主动复制才产生新传输。后台复制不自动补发。控制端从其他应用回到原桌面后主动按粘贴，允许带入刚复制的文字。等待期间如果失焦、切换设备、权限变化或再次复制，则取消旧按键。Mac 画面恢复时，即便分辨率没变，也等新画面和输入确认后再接入。

Windows 可用以下两条命令区分原版与提案。依次在 Mac 上运行，使用仓库现有的 Python 测试环境。第二条只在一次性导出的 RC 32 源码中加入能力与内存端点，核对两个方向的父会话绑定、菜单复制、交叉更新、连续粘贴及重新复制。正常版本和第一条命令均不启用扩展。

```sh
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-32 --sessions-only clipboard
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-32 --sessions-only clipboard --preview-clipboard-sync
```

RC 31、RC 32 无法自动收到 Mac 菜单复制，旧版请求也未携带来源序号。仅升级 Mac 无法区分旧 Windows 重发和用户重新复制相同文字。RC 33 的验证和运行版本见本节开头。

### 剪贴板通道意外断开

主画面正常时可以重新认证一条独立通道。Mac 在收到首次 `sync_ready` 后遇到传输中断或回执超时，先取消未完成的粘贴。等 600 毫秒后，若仍是同一前台桌面、同一输入和配对权限仍有效，最多重建一次。不保留待发送文字、请求、回执或按键，不切换到旧通道。重新接通只建立新基线，不发送断开前的文字。新的复制才能触发自动同步。

主动暂停、切机、锁定、鉴权失败和格式异常不触发上述恢复。若主机撤权只表现为连接断开，控制端可能发起一次不含剪贴板内容的认证。主机必须重新核对当前权限，拒绝后即结束。建议 Windows 用同一断点验证，具体退避时间不影响互通。

Mac 在 93 之后加入上述通道恢复。双端回环在主机写入后、回执返回前中断。主机仅写一次，原按键取消，鼠标照常工作。主机在断线期间另复制的文字保留，恢复后从主机菜单复制可回传。再次掉线没有持续重连。另用两个独立的 AppKit 剪贴板和原生文本框实测甲、乙、乙、甲，反向读到乙，重复粘贴不改变任一系统序号。均未接触用户的通用剪贴板。

### Windows 兼容修复的双向复核

Windows 已提交 `7136483`，可在 Mac 用下列命令单独复核。这里的 `--rc15-32` 表示测试基线，额外的 `--clipboard-menu-fix` 会固定选用该次提交。只在测试副本中限制编解码工作线程，保留 Windows 原有剪贴板、快捷键与接收逻辑，不注入提案扩展。系统输入、窗口、剪贴板和画面使用隔离替身。

```sh
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-32 --sessions-only clipboard --clipboard-menu-fix
```

两侧都在收到 V 按下事件时检查文字。控制端新复制甲并粘贴，被控端通过菜单复制乙，控制端连续两次粘贴，最后主动再复制同一份甲并粘贴。甲含首尾空格、汉字、连续空行、制表符和非 BMP 字符。

| 控制端 → 被控端 | 实际粘贴顺序 | 控制端读取 / 被控端写入 |
| --- | --- | --- |
| Windows 原 RC 32 → Mac | 甲、甲、甲、甲 | 4 / 4 |
| Windows `7136483` → Mac | 甲、乙、乙、甲 | 2 / 2 |
| Mac → Windows `7136483`，输入通道短文字 | 甲、乙、乙、甲 | 2 / 2 |
| Mac → Windows `7136483`，普通独立写入 | 甲、乙、乙、甲 | 2 / 2 |

另在输入通道模拟 Windows 桌面锁定，额外写入被拒绝，无第五次粘贴。这里证明旧协议能保留被控端的新内容。要在控制端的其他本地应用直接粘贴被控端菜单复制的文字，双方仍需 `clipboard-sync-v1`。请 Windows 在对应提交上复用同一组动作，并标注首个包含兼容修复和自动回传的分发版本。

### 移动端 A-068

共用 [M22.2](handy-design-v2-controls.md#m22)。Apple 93 以控制端本机的复制序号、连接和本次授权记录一次成功写入。不保留文字或摘要。普通粘贴复用确认后只发目标按键，不读取被控端。自动同步仍限已配对、已授权、前台的 iPad 控制 Mac。iPhone 和控制 Windows 时同样保护已确认的按键粘贴，没有新增后台读取。系统输入法直接提供的文字按明确插入处理。

[Android RC 37](https://github.com/CroissanTTs/handy/blob/d973ce0932cdb8285e71389cba7d80ce987bda21/docs/collaboration/windows-apple-android-rc37.md) 已对照同一行。W-073 在 Mac 上使用 [Android 原传输代码](../../scripts/check-android-mac-lock.py)、[JVM 操作脚本](../../scripts/android-lock/ClipboardViewer.java) 和与 Windows 相同的 Swift 内存剪贴板再验。通过 `--rc37 --clipboard` 测试。控制端粘贴甲，主机在第一次粘贴后用菜单复制乙，控制端再连贴两次，最后重新复制相同的甲。四次 V 按下时的结果为甲、乙、乙、甲。RC 36 向主机写入四次，RC 37 只在移动端产生新复制时写入，共两次。样本含首尾空格、换行、制表符和多字节字符。只统计操作，不读取真实用户数据。

Android 核对表使用 Apple 93 原稿，当前 27 组 175 项中 138 项一致，37 项为标明的平台差异。图样和移动控件行均无新增变化。另见 [94 的恢复与画面结果](handy-94.md)。实机仍需核对系统剪贴板变更通知、撤权、切机和输入法直接插入。

Apple 93 的隔离 UIKit 回环中，短句已同步后，4 毫秒往返下从快捷键到 Mac 松键为 3.48 / 3.36 毫秒，180 毫秒下为 91.47 / 93.94 毫秒。两列分别使用原独立通道和已绑定的输入通道。写入尚未完成时仍等待同一次确认，180 毫秒下为 869.83 / 277.74 毫秒。均为一次采样，未测系统读取和真实应用文字出现。手机和平板分别连接 Windows RC 31 和 RC 32 的测试接收端，两次成功、一次拒绝均只发两次 Ctrl+V。

## A-069 发送队列与停下后的最后一帧

参见 [Apple 94 的复验结果](handy-94.md)。Windows RC 33 在 [office_adaptive.py](https://github.com/CroissanTTs/handy/blob/900816fdde0c12744f075f17589cda57f5fb0265/windows/office_adaptive.py#L755-L805) 已按帧数和未确认字节限制发送。请在 Windows 作被控端时先核对现有行为，保留两端各自的预算。使用同一段合成动作分别做两件事。

- 在快速变化画面结束前延迟确认，此后使源画面保持不动。部分确认与累计确认分别释放空间，检查能否只取最新画面、发出最后一次变化并保持输入。对比仍未提交的旧采集数、额外关键帧数、最长间隔、最终画面到达时间和总字节。接收端正常静止和后台暂停不计为故障。
- 若压缩后才发现余量不足，核对未发图像不能成为后续预测基础。仅在实测有损失时考虑更改调度。确认尺寸变化、撤权、解码失败及被控端切换不会复用旧状态。Android 一并检查恢复第一张画面前不恢复输入。

优先在 Windows 环境按原有协议复测，常规和模拟往返 180 毫秒、下行 1800 kbps 两档分别报告。没有观察到问题可直接回报证据。无需接入真机或新建网络通道。

## A-066 同一次输入的画面延迟与稳定性

本轮先优化 Windows 控制 Mac 的滚轮、桌面切换和连续视频，再对照 iPad、iPhone 和 Android。保持现有输入映射、授权、码率限制与 [V2 设计](handy-design-v2.md)。两端先分开核对，不增加线上消息或后台轮询。

| 负责端 | 先做的检查 | 回报内容 |
| --- | --- | --- |
| Apple 发送端 | 复用独立画面时钟，分开采集与等待、准备像素、提交编码、编码回调、封装及发送。核对首滚、反向、停下后的最后一帧、空间切换及恢复。 | 同一输入对应的首个有效画面、各段时长、不同画面数、最长空档、发送积压、CPU 和进程能量。 |
| Windows 控制端 | 对照 RC 32 检查收齐画面后到解码、转色、等待界面、首次绘制及确认的时间。检查解码线程数、排队和节流是否多等一拍。 | 每种场景先定位时间最长的阶段。候选改动与原版交替，比较间隔、实际绘制、首反馈、输入丢失及最后画面。 |
| Android 控制端 | 在同一接收链路核对自动、60、30 三档。暂停、切机再恢复，检查首帧、旧输入和旧画面。 | 能测到呈现时才报告呈现。按解码器、队列与显示分别记录。缺实机时只回报可复核项。 |

沿用 [逐次反馈记录](handy-frame-efficiency.md#省电能否同时缩短反馈)。固定 1080p、60 Hz、4096 kbps、模拟往返 4 ms、下行 10 Mbps。预热后测 16 秒、71 个输入标记。相同输入只计首张已出现变化的图。按该标记对齐各段，不能把独立分位数相加。跨设备仅用同一台机器的单调时钟计算差值。分别列出收到、取走、绘制和实显层级。合成图不能代替真实视频，TLS 字节不能代替包含隧道开销的总下行。

同一实机窗口的目标为总下载滑动一秒峰值低于 700 KB/s、每秒实显 60 帧、输入到可见变化 P95 低于 30 ms。弱网先确认不积压、不断流、输入可靠，画面静止后细字恢复。使用合成图和内存配对，只交换脱敏汇总。两边独立推进，不要求机主操作真实桌面。

Apple 已提供[逐段数据](handy-frame-efficiency.md#a-066-首次滚动与切换桌面)和[复测命令](../../scripts/mobile-lab/README.md#windows-rc-32-首次滚动与桌面切换)。请 Windows 在自己的安装包核对首次使用 H.264 时是否已加载 PyAV，分开记录模块载入、创建解码器、首次解码和转色。Mac 隔离进程中的首次接收处理从 72.06 降至 4.49 毫秒，但需在空闲时提前花 78.11 毫秒加载。只在确认 Windows 也存在该开销后评估。请保留纯图块桌面和空闲时的启动及内存对照。

## W-069 移动端与 Windows 短文字粘贴

移动 92 控制 Windows 时使用独立剪贴板通道。92 之后的开发代码可以在 Windows RC 32 支持时复用已绑定的输入连接。Mac 的接收逻辑和界面均未改动。Windows 与 Android 对照源码为 `9022666`，核对脚本基于 `b0547a4`。

| 控制端 | Windows 接收端 | 整轮连接数 | 通过输入连接写入短文字的请求数 |
| --- | --- | ---: | ---: |
| 移动 92 | RC 32，未声明新能力 | 6 | 0 |
| 开发代码 | RC 31 | 6 | 0 |
| 开发代码 | RC 32，未声明新能力 | 6 | 0 |
| 开发代码 | RC 32，协商成功 | 4 | 2 |

每一行都单独跑了手机和平板布局。合成桌面先暂停再恢复，依次测试长文成功、短文成功和短文写入失败。每轮都只发出两次 Ctrl+V，失败后没有多发按键。连接数包含配对、桌面与输入，不能换算为实机省下的时间。

仅常规已配对的前台控制桌面同时拥有输入、分离输入和剪贴板写入能力，并协商 `clipboard-input-v1` 时，才可复用输入连接。读取权限单独判断。仅查看、临时访问、权限不完整时不启用。旧主机、长文和格式文本继续使用原有通道。已经发出的写入未获确认时不能改走另一条通道重试。

Android RC 36 对照同一份 [V2 设计](handy-design-v2.md#92-的已知设备和输入)。已核对 27 组共 175 项控件，138 项沿用共同设计，37 项有平台差异。核对范围是源码、控件与原稿，真机横竖屏、手势起步和复制到显示的时间另行验收。

在本机回环中，Android RC 36 解码了 8 帧 H.264 视频，核对了 1661 列可见区域与 1662 列编码边界。仅查看和控制会话各确认 9 帧，分别完成两次从保护画面回到测试桌面的切换。这个结果无法确认实际锁屏能显示什么，仍需实机复测。各方向可从 [Apple 92 实机检查](../apple-first-release.md#apple-92-实机检查) 选择实际版本。

在项目的 Python 环境中串行运行以下检查。第一条让合成接收端省略新能力，第二条仅在隔离的测试服务中开启它。

```sh
nice -n 19 python3 -IB scripts/check-apple-windows.py --rc15-link --rc15-32 --low-load-interop --paste-only
nice -n 19 python3 -IB scripts/check-apple-windows.py --rc15-link --rc15-32 --low-load-interop --paste-only --paste-input
nice -n 19 python3 -IB scripts/check-apple-windows.py --rc15 --rc15-32 --sessions-only clipboard
nice -n 19 python3 -IB scripts/check-apple-windows.py --rc15 --rc15-32 --sessions-only selected
nice -n 19 python3 -IB scripts/check-handy-mobile-controls.py --android-rc36
nice -n 19 node scripts/check-handy-ui-preview.cjs --rc32
```

## A-065 已知设备刷新与短文字粘贴

移动 92 的[共用设计](handy-design-v2.md#92-的已知设备和输入)覆盖设备列表、双指起步和回车图标。Windows RC 23 不提供状态通道。已配对目标通过证书和 hello 核对却没有协商状态通道时，显示「不支持查询」，保留连接入口。一般传输错误不能推断版本。RC 24 起普通接收支持状态和占用查询。使用 `scripts/check-apple-windows.py --rc15 --rc15-23 --sessions-only presence` 检查旧端，分别换成 `--rc15-24`、`--rc15-31` 检查新端。三组都只建立合成配对并核对状态，无桌面输入。

**实机反馈**　iPad 90 曾对旧 Windows 显示状态未知。接收端升级为 Windows 0.15 RC 31 后，机主确认状态刷新正常。该结果只确认这条设备状态路径，移动 92 的列表刷新交互和短文字时延另测。

### 小段文字写入提案

原通道每次手动粘贴都要另建 TCP、TLS、签名认证。Apple 92 已在 iPhone、iPad 控制 Mac 时复用已独立签名并绑定该桌面的输入连接，在一次往返内确认一小段纯文字。旧主机与 Windows、Android 继续使用 `clipboard-v1`，不强制跟版。Windows 和 Android 可按以下约定独立评估。

1. 仅已配对、可输入、允许剪贴板的主桌面，且已启用独立输入时，由接收端在原能力列表中同时声明 `input-v1`、`clipboard-v1`、`clipboard-input-v1`。需要三者和已就绪的独立输入通道。临时、仅显示、仅控制、锁屏和后台保留会话都不能写入。
2. 输入连接的 J 消息包含 `{"type":"clipboard_write","id":"本次 UUID","text":"一段文字"}`。每次生成独立的 UUID。上限为 UTF-8 正文 4096 字节、JSON 正文 8192 字节，不允许空文、附件、格式或额外字段。保留连续换行、空格和原始 Unicode。更大内容、富文本和读取仍走独立剪贴板连接。任何一端都不能把剪贴板正文写入日志。
3. 接收端逐次复核现有桌面、输入绑定、身份、授权、前台与可操作状态，与其他剪贴板操作互斥。写入成功后才在同一输入连接返回 `{"type":"clipboard_result","id":"原 UUID","result":"ok"}`，拒绝和写入失败分别返回 `denied` 和 `failed`。未核实成功时禁止粘贴。
4. 一次只等一条。发出后不重试、不改用第二条链路。切换设备、断开、超时、撤权或回包不匹配，丢弃旧回调。自动同步只写剪贴板，同一版本的主动粘贴可合并进在途同步。只有明确请求粘贴且确认时原会话与输入仍有效，才由控制端发送一次目标系统粘贴快捷键。不得假定已同步过的剪贴板一直没有被其他应用修改。

### Apple 92 的短文字回环

在同一份 92 源码上切换协议能力，隐藏的 Catalyst 客户端使用手机或平板布局，Mac 接收端使用内存剪贴板。客户端从另一应用返回后实际经过桌面停放、恢复、写入确认和快捷键。内容为合成短句，按 UTF-8 检查首尾空格、连续三个换行、组合字符和表情。每个短句条件各测三次，交替执行两种协议路径。表中为中位数，括号为最短和最长耗时。这里没有实机 P95。

| 平板布局 | 模拟网络往返 | 独立剪贴板连接 | 复用已绑定输入 |
| --- | ---: | ---: | ---: |
| 自动同步完成后按粘贴 | 4 ms | 39.38 ms（39.32–42.32） | 10.77 ms（10.49–11.13） |
| 自动同步完成后按粘贴 | 180 ms | 867.24 ms（866.92–870.05） | 281.52 ms（279.26–291.84） |
| 自动同步仍在写入时按粘贴 | 180 ms | 855.71 ms（849.17–864.94） | 264.62 ms（262.88–281.42） |

- 两进程共用同一台 Mac 的单调时钟。计时从客户端触发粘贴，到主机收到最后一次松键。主机直接记录时间，排除读取标记的轮询延迟。未包含系统剪贴板读取、iPadOS 授权或目标程序显示结果。同步中途触发的样本仅测发出粘贴命令之后的剩余时间。
- 四组长文和十八组短句，每组两次成功、一次拒绝。拒绝不发键。平板主动粘贴可以合并同次写入，不能跳过下一次新确认。短句、键盘批量插入和拒绝共用一条已有输入连接，含配对和桌面在内共三条。长文另走原通道。Mac 接收的文本标为仅限本机，防止经系统通用剪贴板回流。
- 在 Mac 仓库根目录执行 `HANDY_PASTE_SAMPLES=3 nice -n 19 .venv/apple/bin/python -IB scripts/check-mobile-layout.py --link --paste-only` 可重复这组串行验证。
- Windows 0.15 RC 31（`1e5ff8e`）原剪贴板六项通过。手机和平板分别控制 Windows，以原通道确认两次 Ctrl+V，拒绝后没有第三次按键。实机记录见 [Apple 92](../apple-first-release.md#apple-92-实机检查)。

## Mac 91、移动 90 与 Windows RC 31、Android RC 34

[Mac 91 源码](https://github.com/CroissanTTs/handy/tree/29f98029bc8ad62a4cdf72a1ac608b48fe4c9d7e) · [移动 90 源码](https://github.com/CroissanTTs/handy/tree/a5a48a03083eaddc4ca563b89340d7c15ad1e17d) · [Windows RC 31](https://github.com/CroissanTTs/handy/tree/1e5ff8edce846ca03b5e285751290f6798bc7ebb) · [实机记录](../apple-first-release.md#mac-91-与移动-90-实机检查) · [V2 统计项](handy-design-v2.md#91-的-mac-画面统计)

本轮仅改变 Mac 的画面发送。Windows、Android 和 Apple 移动端无需增加协议字段或修改显示比例。合适的采集帧可[直接交给硬件](handy-frame-efficiency.md#mac-91-直接提交不透明视频帧)。其余全帧视频在条件允许时[一次写入独立编码缓冲](handy-frame-efficiency.md#保留原尺寸的编码缓冲)。在 1661 × 1080 的桌面上，编码宽度为 1662，控制端仍以 1661 列显示、定位指针和处理无损修复。

- 用 Windows RC 31 收发代码在 Mac 本机串行检查，双向 93 项、运动 6 项通过。切换桌面、滚动整页和滚动正文各收到 24 次变化，首张变化分别在 15.03、17.03 和 20.13 ms 取到。这是合成输入后的首张变化，不能替代持续视频的 P95。
- [16 轮 1661 × 1080 回环](handy-frame-efficiency.md#奇数宽度的独立时钟回环)共确认 15,346 张画面和 1,136 个输入标记。直接写入编码缓冲使发送进程每帧 CPU 时间减少 15.83%，进程能量减少 19.41%。输入到取帧 P95 的逐轮均值由 42.34 增至 42.58 ms。新版每秒取到 59.94 张，TLS 下行滑动一秒最高 456.41 KB/s。数据包含合成绘图，不含物理显示和隧道开销。尚未在真实设备上验证能耗与输入回显。
- 已核对 [Windows x64 的 A-064 回报](https://github.com/CroissanTTs/handy/blob/8297d1f47dcae384f19827376c9da3c6d145b3bd/docs/collaboration/windows-rc30-scan-study.md)。直接读取的来回复制更少，常见的每 24 次换图条件下，比 RC 30 每次少用约 0.0134 ms CPU。该组未测试 Windows 上的 Rust 和整机功耗。[Apple 的 Swift 与 Rust 对照](handy-frame-efficiency.md#mac-91-再测三种输出尺寸)仅替换列扫描。暂不增加跨语言产品依赖。后续两端请分别记录画面产生、发送、解码、取帧与实际显示的时间，避免把取帧当作实显。

### Android RC 34 连续视频复核

[新增的测试用例](https://github.com/CroissanTTs/handy/commit/7f139768d79f29bee0bfca00d5f6ec63ac45f307)在 Mac 上运行 [RC 34 的传输代码](https://github.com/CroissanTTs/handy/tree/f52dcc6736032d6ce46645b8059945211459983d)，仅连接内存中生成的本机测试身份。按[检查脚本](../../scripts/check-android-mac-lock.py)使用 JDK 21、本地 FFmpeg 和 Android 锁文件指定的 bcprov 1.85.2。下列命令从项目根目录逐项运行，`$JAR` 为本地依赖文件。测试需要 Mac 硬件 H.264 编码器。

```sh
nice -n 19 python3 -IB scripts/check-android-mac-lock.py --provider "$JAR" --rc34 --policy video --video-rows
nice -n 19 python3 -IB scripts/check-android-mac-lock.py --provider "$JAR" --rc34 --policy auto --video-rows
```

- 视频优先直接进入 H.264，自动档先显示两张 JPEG。两档各收到 8 张 AVC 画面，含 7 张依赖前帧的画面。发送端每次统计到 7 张直接写入编码缓冲，未触发软件回退。Android 解析的可见尺寸为 1661 × 1080，光标位于 (1660, 1079)。
- [接收检查](../../scripts/android-lock/LockViewer.java)先按协议核对顺序并确认收包，再将整段数据交给单线程 FFmpeg。要求编码区域为 1662 × 1080，对每帧右下角 16 × 8 区域的亮度进行核对。考虑到有损编码，每点误差上限为 22 个灰阶。独立反例在第五帧解码后修改最后一个补边点，检查能准确定位。此处的确认时间不能用于估算回显。
- 原有自动、视频、暂停恢复和保护画面检查通过，RC 11 办公档兼容检查通过。本次没有运行 Android 的 MediaCodec、实际显示或真实锁屏。在[实机记录](handy-device-check.html#apple90mac91-androidmac-rc31a34)补记实际刷新、输入及时性、细字与耗电。

## Apple 90 与 Windows RC 31、Android RC 34

[Apple 90 源码](https://github.com/CroissanTTs/handy/tree/a5a48a03083eaddc4ca563b89340d7c15ad1e17d) · [Windows RC 31 说明](https://github.com/CroissanTTs/handy/blob/1e5ff8edce846ca03b5e285751290f6798bc7ebb/docs/release-0.15.0-rc.31.md) · [回放步骤](../../scripts/mobile-lab/README.md#windows-rc-31-的字典图块与反向滚动) · [实机检查](../apple-first-release.md#apple-90-实机检查)

### W-068 的滚动复核

检查基于 Windows 源码 `1e5ff8e`。核对 `2346e1a` 中独立补丁的 SHA-256 后，扩展了反向滚动和侧栏变化检查。Windows 编码同一组[合成图像](https://github.com/CroissanTTs/handy/blob/1e5ff8edce846ca03b5e285751290f6798bc7ebb/tests/pc_scroll_capture.py)时，提供和省略上一次滚动位移的两条路径逐包相同。下面统计含首帧的压缩 RGB 图块数量。

| 尺寸 | 首帧分片 | 字典图块 | 独立图块 | 复用滚动判断 / 更新 |
| --- | ---: | ---: | ---: | ---: |
| 1366 × 768 | 1 | 176 | 46 | 14 / 18 |
| 1661 × 1080 | 2 | 245 | 60 | 14 / 18 |
| 1920 × 1080 | 2 | 289 | 61 | 14 / 18 |

Apple 解码器收齐首帧分片后才输出图像。三组共 54 次更新，当前画面和保留的上一帧均匹配源图，结束后首帧仍完整。反向滚动、再次转向和最后一次侧栏单像素变化都走了重新检查。未协商字典时拒绝需要字典能力的更新。此前 18 组桌面的 288 次更新和五种尺寸各两种策略的 10 组重复采集也通过。每组重复采集包括 8 次仅指针更新、16 次静止不发包和末尾单点修改。

Mac 双向合成 TLS 检查 93 项、[Windows 帧比较](https://github.com/CroissanTTs/handy/blob/1e5ff8edce846ca03b5e285751290f6798bc7ebb/tests/test_pc_frame_comparison.py) 65 项和版本选择 31 项通过。帧比较覆盖四侧边缘、采样点之间的改动、提示过期、输入可变和自动回退。

手机和平板使用 Mac Catalyst 隐藏窗口，在 4 ms / 10 Mbps 和 180 ms / 1.6 Mbps 的本机回环中各复用一次配对、建立三个桌面和三个输入通道。Ctrl+C、Alt+Tab、左右修饰键、移动、点击、文字输入和暂停恢复通过。仅查看时没有输入通道。恢复后各确认两次粘贴、拒绝一次，Windows 分别只收到两次 Ctrl+V。

### Mac 发送到 Windows 的取帧

运动回环 6 项通过。整页滚动、固定栏内滚动和空间切换三段合成画面各 24 个阶段都取到。每段首张变化分别用时 19.56、30.57、32.96 ms，最长相邻间隔为 17.35、17.16、21.96 ms。固定栏内首张等待取样 9.82 ms。空间切换首张编码至提交 16.50 ms、查看端取帧 10.07 ms。没有实际切换系统桌面。

1080p 全屏视频每轮计时 16 秒，模拟往返 4 ms、下行 10 Mbps，三轮各收到 71 个输入标记。下面的反馈从输入开始计到查看端取走对应图像。两列峰值分别使用计量段和整段会话内的滑动一秒 TLS 下行。

| 轮次 | 确认帧 | 每秒取帧 | 反馈中位数 ms | 反馈 P95 ms | 相邻间隔 P95 ms | 平均 KB/s | 计量峰值 KB/s | 会话峰值 KB/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 959 | 59.94 | 32.97 | 42.40 | 25.17 | 438.89 | 449.039 | 449.039 |
| 2 | 959 | 59.94 | 33.81 | 38.97 | 25.26 | 439.33 | 450.714 | 450.714 |
| 3 | 960 | 60.00 | 29.33 | 36.01 | 23.27 | 439.04 | 449.237 | 469.059 |

三个 P95 对应标记分别等待采样 10.40、13.38、10.36 ms，编码至提交用时 11.27、9.20、5.36 ms，链路用时 11.75、8.13、9.37 ms。每轮反馈 P95 都高于 30 ms。这里未计面板实际呈现和底层网络开销，不能按 60 Hz、总下载低于 700 KB/s 和反馈低于 30 ms 同时验收。Windows 接收端在 Mac 上执行，RC 31 的滚动改动作用于 Windows **发送**方向。

[RC 31 记录](handy-device-check.html#apple90-padpc-rc31a34)和 [RC 30 记录](handy-device-check.html#apple90-padpc-rc30a34)按 Windows 端版本独立保存。两端都未变化的连接沿用原记录。Android RC 34 未更新，上一轮视频取帧耗时和流量仅适用于 [RC 30 回环](#apple-90-与-windows-rc-30android-rc-34)。本轮没有实机画面、网络、输入或电池测量。

## Apple 90 与 Windows RC 30、Android RC 34

[Apple 90 源码](https://github.com/CroissanTTs/handy/tree/a5a48a03083eaddc4ca563b89340d7c15ad1e17d) · [Windows RC 30 源码](https://github.com/CroissanTTs/handy/tree/d2504130e9c8cfab86119eefc816df1c72a6b23a) · [实机检查](../apple-first-release.md#apple-90-实机检查) · [回放步骤](../../scripts/mobile-lab/README.md#windows-rc-30-的静止画面与光标)

两端分别减少重复采集时的工作量，保留既有协议和权限。Windows 对只读的同内容图像复用已核对过的参考。Mac 在已确认重复的原生采集上[减少重复写入](handy-frame-efficiency.md#在写入画布前核对原生画面)。两项功能都可单独使用。以下结果来自同机运行的合成图像、临时身份与本机回环。

- 双向功能回环 93 项通过，运动回环另有 6 项通过。iPhone 和 iPad 的隐藏测试界面分别恢复窗口、确认两次粘贴、拒绝一次。Windows 每端只收到两次 Ctrl+V。未读取系统剪贴板。
- Windows 向 Apple 发送。对 [RC 30 只读和可写图像](https://github.com/CroissanTTs/handy/blob/d2504130e9c8cfab86119eefc816df1c72a6b23a/tests/pc_repeat_capture.py)各取五种尺寸、办公和自动两种模式，每组逐包相同。Apple 解码核对初图、8 次纯指针移动、16 次不发包和末尾单像素变化，保留的初图不变。另有 18 组桌面的 288 次滚动更新逐帧核对通过。
- Mac 向 Windows 发送。下表分别记录接收端识别出的不同阶段，首张从发送输入开始计时。切换桌面的第 2 阶段没有被采样。第 1 阶段编码至提交约 18.90 ms、查看端约 9.50 ms。三个场景取到了末帧。未实际切换系统空间。

| 24 阶段短片 | 收到阶段数 | 首张变化 ms | 相邻取帧最长间隔 ms | 末张变化 ms |
| --- | ---: | ---: | ---: | ---: |
| 整页滚动 | 24 | 19.61 | 17.54 | 391.78 |
| 固定栏内滚动 | 24 | 20.72 | 16.99 | 393.43 |
| 切换桌面 | 23 | 36.33 | 20.38 | 397.84 |

1080p 合成视频按需生成，16 秒模拟往返 4 ms、下行 10 Mbps。Windows 确认 960 帧，平均每秒取帧 60 次。TLS 下行平均 439.33 KB/s，滑动一秒峰值 451.727 KB/s。取帧间隔 P95 为 25.41 ms，最长 28.00 ms。71 个输入标记全部识别，输入到取帧中位数 33.72 ms、P95 为 40.84 ms，仍高于 30 ms 目标。第 40 个标记分段为输入 3.23、等待采样 15.20、合成绘制 0.76、编码至提交 11.19、传输 6.04、查看端 4.42 ms。显示器呈现时间未计入。不可据此确认实机总流量、实际显示帧率或操作回显。

Android RC 34 的 JVM 查看与控制模式各确认 9 帧，含 7 次保护画面和 2 次恢复桌面。真实锁屏、首次接入、实际输入与横竖屏仍待机主在场。两端继续使用[同一份设计](handy-design-v2.md)和 [M18 键盘定义](handy-design-v2-controls.md#m18)。

### W-067 的原生复核

核对 [RC 30 说明](https://github.com/CroissanTTs/handy/blob/8a031d52d94faa4ddf2189586279cb28484cfa99/docs/release-0.15.0-rc.30.md)和所附补丁的 SHA-256。Apple 已有 [a095743](https://github.com/CroissanTTs/handy/commit/a0957438bac3b826057db209c0e0eae1789c2320) 固定的同一提交，不重复应用补丁。以下检查使用 Apple 90 的代码，依次在 Mac 执行，只用临时身份和合成内容。

| 参数 | 结果 |
| --- | --- |
| `--rc15 --rc15-30 --sessions-only scroll` | Swift 的 PCDecoder 解码 18 组桌面、288 次滚动，当前帧和保留的参考图都一致。 |
| `--rc15 --rc15-30 --low-load-interop` | Mac 双向桌面 93 项通过。 |
| `--rc15-link --rc15-30 --low-load-interop` | 隐藏的 Catalyst 手机与平板分别在 4 ms / 10 Mbps 和 180 ms / 1.6 Mbps 下通过。每组一次配对、三次桌面和三次输入通道，含 Ctrl+C、Alt+Tab、左右键区分、移动、三次点击和三段文字，无额外输入。两档分别完成两次和一次协商暂停。仅查看时显示原因且不建输入通道。两端另各通过上文的恢复和粘贴。 |

低负载联调只用一个编解码工作线程，以上三条不作性能对照。验收页可分别打开 [RC 29](handy-device-check.html#apple90-padpc-rc29a34) 和 [RC 30](handy-device-check.html#apple90-padpc-rc30a34)。Windows 参与连接时单独保存，iPad 控制 Mac 等未变动端点继续读取原记录。未填入任何实机成绩。

## Apple 89 与 Android RC 34

[Android 控制 Mac](handy-device-check.html#apple89-androidmac-rc29a34) · [Android 控制 Windows RC 29](handy-device-check.html#apple89-androidpc-rc29a34) · [共用 M18](handy-design-v2-controls.md#m18) · [Android 逐控件证据](https://github.com/CroissanTTs/handy/blob/030d5d4998870660b82ca9e98b62d4333f4249a9/docs/collaboration/windows-apple-android-rc34.md)

- [RC 34 源码](https://github.com/CroissanTTs/handy/blob/f52dcc6736032d6ce46645b8059945211459983d/patches/android.patch#L17268-L17560)与 W-066 的正式入口一致。从设置与会话的配列与配色进入同一页，平台下方直接提供 Shift、A、C、V 和回车键。按可用高度 480 dp 分开核对固定预览和整页滚动。Android 额外的 13 键试按在页面尾部默认折叠。现场再核对 320 dp 窄屏连接读数与本地试按不会触发远端操作。
- RC 34 对照 Apple eadf0cb 的 27 组 175 个控件记录中，137 项对齐，38 项保留平台差异，未核对 0 项。当前共用表只调整 M18.1 与 M18.2 的入口说明和源码定位，正式原图未变。以上为源码核对。
- 20 个传输类从 RC 31 到 RC 34 内容相同。RC 34 的 Mac 合成主机与 Android JVM 查看端、控制端各确认 9 帧，其中 7 次保护画面、2 次返回桌面。未连接实机，不能据此确认现场锁屏、系统权限和触屏效果。Windows 仍使用 RC 29，沿用下节的回环数据。

## Apple 89 与 Windows RC 29、Android RC 32 和 33

[Apple 构建源码](https://github.com/CroissanTTs/handy/tree/562490c0e7151e33bf8dfef0e24b20d0c1982567)与 [Windows RC 29](https://github.com/CroissanTTs/handy/tree/316efbab7b292edae51b9c39990ef721b96fc05f) 在同一台 Mac 通过合成图像和临时身份互通。双向功能回环 93 项通过。运动回环另跑 6 项，[Windows 控制 Mac](handy-device-check.html#apple89-pcmac-rc29a33) 的三段合成画面均收到 24 个不同阶段。没有控制真实电脑、切换实际空间或访问系统剪贴板。

| 动作 | 首张可辨认变化 ms | 后续最长相邻取帧间隔 ms | 到达第 24 阶段 ms |
| --- | ---: | ---: | ---: |
| 切换空间 | 22.41 | 22.59 | 405.68 |
| 整页滚动 | 19.64 | 18.96 | 392.77 |
| 只滚动正文 | 21.09 | 17.15 | 394.74 |

同机全屏视频采用按需生成的 1920 × 1080 画面，模拟往返 4 ms、下行 10 Mbps。16 秒确认 959 帧，平均每秒取帧 59.94 次。TLS 下行平均 439.33 KB/s，滑动一秒峰值 450.235 KB/s。相邻取帧间隔 P95 为 25.15 ms，最长 27.56 ms。71 个输入标记全部匹配，输入到取帧中位数 33.12 ms、P95 为 39.73 ms，未达到低于 30 ms 的目标。第 10 个标记分段为输入 3.23、等待采样 11.61、合成绘制 0.80、编码至提交 10.95、传输 8.19、查看端 4.96 ms，显示器输出未计入。不能用取帧数验收面板实显。

- [Android RC 32](https://github.com/CroissanTTs/handy/tree/4bcc2f92815c23789bbe141d51756a4462b2470e) 在[实机记录页](handy-device-check.html#apple89-androidmac-rc29a32)检查光标热点、独立刷新与缩放。对照 [RC 33](https://github.com/CroissanTTs/handy/blob/579d5586be7ea6917451044c98f620a10c6d615f/docs/collaboration/windows-apple-android-rc33.md) 再核对修饰组合变更后旧按钮失效。两版和 RC 31 的 20 个传输类内容相同。RC 33 JVM 控制和仅显示都确认 9 帧，含 7 次保护画面、2 次恢复。这项验证只覆盖合成主机和 JVM。
- W-066 采用[共用 M18](handy-design-v2-controls.md#m18)。[Android 控制 Windows](handy-device-check.html#apple89-androidpc-rc29a33)和 [Android 控制 Mac](handy-device-check.html#apple89-androidmac-rc29a33)保留独立的版本记录。RC 32 和 33 引用的 Apple 88 快照各有 175 条控件记录，137 条对齐、38 条平台差异。当前设计稿仅修改 M18.1 和 M18.2 的入口与试按说明，正式原图内容不变。旧快照的对齐项不能用来确认新设置入口已经在 Android 上线。

## Apple 88 与 Windows RC 29、Android RC 30 和 31

Apple 代码 [198bfcd](https://github.com/CroissanTTs/handy/tree/198bfcd0eb8786b224b1ee90ef231dca4499b8df)。Windows 控制端仍按 [316efba](https://github.com/CroissanTTs/handy/tree/316efbab7b292edae51b9c39990ef721b96fc05f) 复测。本机的合成视频、按键与剪贴板样本不接触真实桌面。双向 93 项功能回环通过。独立运动回环两轮各 6 项通过，每次都重新建立隔离会话。

| Windows 控制 Mac | 首个可辨认变化 ms，两轮 | 后续最大相邻取帧间隔 ms，两轮 | 收到的不同画面 / 合成阶段数 |
| --- | --- | --- | --- |
| 切换空间 | 33.47 / 23.57 | 23.50 / 19.98 | 24 / 24，24 / 24 |
| 整页滚动 | 19.28 / 14.74 | 17.50 / 18.75 | 24 / 24，24 / 24 |
| 有固定侧栏的正文 | 19.54 / 20.44 | 17.16 / 17.03 | 24 / 24，24 / 24 |

切换空间第一帧的采样等待两轮都是 0.08 ms，合成绘制 3.63 / 2.52 ms，绘制结束到提交 17.88 / 12.57 ms，收包到取走 10.46 / 7.33 ms。两轮均为新会话，不能据此归因于缓存或认定每次都低于 30 ms。[全屏独立时钟测试](handy-frame-efficiency.md#从画面发布到取走)另计输入等待下一次源刷新。这里的终点是控制端取帧，屏幕显示和硬件扫描尚未测量。

手机和平板使用 Catalyst 隐藏窗口。对 Windows 和 Mac 各在 4 ms / 10 Mbps、180 ms / 1.6 Mbps 两种网络下复核，每组一次批准、三次桌面会话、三次点击与三次文字输入。Mac 暂停阶段没有新增采样。Windows 仅显示时没有建立输入通道，恢复后两个窗口尺寸各测试两次允许粘贴、一次拒绝，只收到两次 Ctrl+V。

同机 Windows RC 29 控制 Mac，全屏合成视频 1920 × 1080，按需生成源帧，4 ms / 10 Mbps，16 秒内接收 960 帧，确认 71/71 个输入标记。TLS 下行均值 439.33 KB/s，整场滑动一秒峰值 450.686 KB/s。相邻取帧间隔 P95 为 22.78 ms，最长 25.59 ms。输入到取帧中位数 31.95 ms，P95 为 39.11 ms。其中第 30 个标记的等待采样为 15.42 ms。实际显示帧率未经测量。此测试与独立发布时钟的对照分开报告，均未达到输入反馈目标。

[Android RC 30](https://github.com/CroissanTTs/handy/tree/5ea5277e1c7d3981dcb88f75b6c04cdbbd6d62d0) 已对照 [85d99df 的复核说明](https://github.com/CroissanTTs/handy/blob/85d99df50c1822fa0a0b7c2944e18b4887053e7a/docs/collaboration/windows-apple-check-87-android30.md)。本机确认与 RC 29 的 20 个传输类相同。Android JVM 到 Mac 合成主机，查看和控制各确认 9 帧，每种模式含 7 次保护画面、2 次恢复。没有进行真实锁屏测试，也未采集登录界面。[V2 的 M16 与 M17](handy-design-v2.md#87-键盘标题与粘贴入口)区分控件行、页面索引、图像内容和跳转说明变化。当前未在 Apple 侧运行 Android 的原生界面测试。

[Android RC 31](https://github.com/CroissanTTs/handy/blob/0c58822ff230f7abf88cf43321f309b584fca410/docs/collaboration/windows-apple-android-rc31.md) 已回复 A-063，Apple 侧复核同一份 V2 的控件和原稿均无新增差异。与 RC 30 的 20 个传输类逐项相同。隔离回环再次通过，查看与控制各确认 9 帧，含 7 次保护画面与 2 次恢复。两版在验收页分开记分，RC 31 单独检查切换目标和撤权后不再响应旧按钮。

复核命令与下文相同，Android 两项分别选择 `--rc31` 和 `--android-rc31`，旧版保留 `--rc30` 和 `--android-rc30`。单独运行 `nice -n 19 python3 -IB scripts/test_handy_mobile_controls.py` 检查稿件变化分类。现场按实际参与端选择[验收页](handy-device-check.html#apple88-padpc-rc29a31)。88 的默认组合是 Windows RC 29 与 Android RC 31，87 无后缀链接仍恢复 RC 29 和 Android RC 29。

## Apple 87 与 Windows RC 29、Android RC 26

本轮使用 Apple 核心 `a5d9c0c`、[Windows 0.15 RC 29](https://github.com/CroissanTTs/handy/tree/316efbab7b292edae51b9c39990ef721b96fc05f) 和 [Android 0.15 RC 26](https://github.com/CroissanTTs/handy/tree/5aa03714e04ace635cbad59a791c07be6c03791e)。同机隔离回环、单编解码工作线程、合成画面和输入。测试未读取真实剪贴板、采集桌面或操作系统。以下结果不代替真机验收。

| 验证方向 | 结果 |
| --- | --- |
| Mac ↔ Windows | 双向 93 项通过。连续切换空间、整页滚动、固定侧栏滚动各 24 步全部到达。首个变化分别为 27.20、10.90、20.19 ms，最大相邻间隔为 19.49、19.78、17.18 ms。 |
| Windows 原始滚动包 → Apple | 1366×768、1661×1080、1920×1080 各 6 种区域，共 18 组。仅首屏重新封装。288 次滚动更新均直接交给正式解码器，当前帧与保留中的上一帧逐像素核对，回到起点再核对首帧。 |
| 手机、平板 → Windows 或 Mac | 隐藏的 Catalyst 界面各在 4 ms／10 Mbps 和 180 ms／1.6 Mbps 下配对一次、建立三次桌面会话。核对输入、暂停和恢复。Windows 另测查看授权与恢复后粘贴，每种尺寸允许 2 次、拒绝 1 次，恰好发出两次 Ctrl+V。 |
| Android → Mac | RC 26 与 RC 25 的 20 个传输类相同。JVM 查看与控制各确认 9 帧，含 7 次保护画面与 2 次返回，无旧输入重放。未验证系统锁屏画面的采集能力。 |
| 移动界面 | [同一份 V2](handy-design-v2.md#android-rc-26-的本机查看)现有 26 页、157 项。RC 26 原核对表 150 项中 111 对齐、39 项差异。新增的 7 项本机缩放控件单独对照源码。A-062 仍待对端跟进。 |

### 全屏视频的帧间隔与下行峰值

Mac 发送 1920×1080 动态测试图，Windows 接收端每次观察 16 秒。固定往返 4 ms、链路上限 10 Mbps。每轮 71 次滚轮输入均与对应画面匹配。下行按两条 TLS 流合计，1 KB 为 1000 字节，不含 TCP、IP 或隧道头。峰值取任意连续一秒，分别计算稳定段与从建连至观测截止的全段。

| 轮次 | 解码取帧 | 输入至取帧 P95 | 帧间隔 P95／最长 | 平均下行 | 稳定／全段峰值 |
| --- | --- | --- | --- | --- | --- |
| 1 | 960 帧，60.00 Hz | 37.39 ms | 24.31／28.10 ms | 439.33 KB/s | 未采集 |
| 2 | 959 帧，59.94 Hz | 37.96 ms | 23.80／27.34 ms | 439.33 KB/s | 449.624／449.624 KB/s |

第二轮采样前等待 P95 为 15.13 ms，编码 P95 为 10.20 ms。各阶段分位数不能直接相加。取帧尚未经过窗口绘制和扫描显示，输入至可见变化低于 30 ms 的目标未达到。[分段口径及滚动能耗](handy-frame-efficiency.md)另列。

复跑时依次使用 `scripts/check-apple-windows.py --rc15 --rc15-29` 加 `--low-load-interop`、`--sessions-only scroll`、`--sessions-only motion --release-motion`、`--sessions-only video --release-motion`。移动回环分别使用 `scripts/check-apple-windows.py --rc15-link --rc15-29 --low-load-interop` 和 `scripts/check-mobile-layout.py --link`。Android 使用 `scripts/check-android-mac-lock.py --rc26 --covers` 加本机 `--provider`，以及 `scripts/check-handy-mobile-controls.py --android-rc26`。

## W-062 与 Apple 86 移动端复核

已在单独目录对照 [94a0c6c 基准](https://github.com/CroissanTTs/handy/tree/94a0c6c8c56d08d26e48f4fb9046a147b133342b)审阅 [Windows 端补丁](https://github.com/CroissanTTs/handy/blob/a11cc57daab1243add3cd0fd53003144df1285e5/patches/apple-86-mobile.patch)。保留本分支已有的 RC 24 停靠栏、取消和结果记录，加上临时邀请撤权、[RC 25](https://github.com/CroissanTTs/handy/blob/af35258e30e2f9422601799b5c04bbd3b1113429/docs/collaboration/windows-apple-android-rc25.md) 输入热区与读屏检查。按实际参与的两端版本区分结果。

[共用 V2 的 39 项决议](handy-design-v2.md#android-rc-25-与-apple-86)沿用原稿与逐控件表。请 Android 优先对齐 4 项。原生差异按其余 35 项的共同结果验收。下列源码位置用于复核，不另开设计稿。

| 行号 | Android RC 25 | Apple 86 |
| --- | --- | --- |
| M09.2 | [PcPairActivity](https://github.com/CroissanTTs/handy/blob/af35258e30e2f9422601799b5c04bbd3b1113429/patches/android.patch#L30486-L30503) 和 [PcPairing](https://github.com/CroissanTTs/handy/blob/af35258e30e2f9422601799b5c04bbd3b1113429/patches/android.patch#L30799-L30816) 在主机同意后仍等待本地决定 | [TabletHome](../../AppleApp/Handy/TabletHome.swift#L51-L83) |
| M11.3 | [切机列表](https://github.com/CroissanTTs/handy/blob/af35258e30e2f9422601799b5c04bbd3b1113429/patches/android.patch#L27169-L27229) 和 [可见性监听](https://github.com/CroissanTTs/handy/blob/af35258e30e2f9422601799b5c04bbd3b1113429/patches/android.patch#L27275-L27298) 中最后一个页面停止 600 ms 后清除挂起会话 | [TabletSession](../../AppleApp/Handy/TabletSession.swift#L65-L103) 和 [Remote](../../AppleApp/Handy/Remote.swift#L495-L546) |
| M12.4 | [TabletSessionTools](https://github.com/CroissanTTs/handy/blob/af35258e30e2f9422601799b5c04bbd3b1113429/patches/android.patch#L37326-L37339) 弹窗再次确认 | [MobileControls](../../AppleApp/Handy/MobileControls.swift#L688-L704) |
| M14.1 | [Android 对照清单](https://github.com/CroissanTTs/handy/blob/af35258e30e2f9422601799b5c04bbd3b1113429/docs/collaboration/android-v2-controls.json) 保留设置图标 | [画面标题栏原稿](handy-design-v2-controls.md#m14) |

两版逐控件核对均为 26 页、150 项，原表无过期行。RC 25 与 RC 24 的 20 个传输类相同。JVM 与隔离 Mac 接收器上查看与控制各收到 9 帧，包含 7 次保护画面与 2 次恢复。离线核对 RC 28 与 Android 22–25 共 2,144 个版本方向组合。没有替用户填写实机结果。

## Android RC 24 与 Apple 86

- [Android 端记录](https://github.com/CroissanTTs/handy/blob/3888dd812e5c22db40c4272609cf54ec04d50f5a/docs/collaboration/windows-apple-android-rc24.md)使用 Apple 86 的同一份 [V2 控件表](handy-design-v2-controls.md)。本机用 `scripts/check-handy-mobile-controls.py --android-rc24` 核对了表格的 Git 与 Windows 换行版本、26 页、150 项及实现位置，所引用修订与当前表格间没有行差异。Android 记录 111 项对齐、39 项平台或协议差异。这里不推断实际渲染完全相同。
- `scripts/check-android-mac-lock.py` 使用 `--rc24 --covers` 和本地测试依赖。与 RC 23 比较的 20 个传输类内容相同。在 JVM 和隔离 Mac 接收端上，查看和控制分别确认 9 帧，包括 7 次保护画面和 2 次桌面恢复。没有操作真实锁屏。
- 现场用[Android 控制 Mac](handy-device-check.html#apple86-androidmac-rc28a24)及[Android 控制 Windows](handy-device-check.html#apple86-androidpc-rc28a24)核对短横屏收起输入法时的停靠栏、重新授权用途、单选与多选、只读及临时通道中断。Android RC 22、23 的验收记录仍按原链接读取。

## W-061 与 Apple 86 指定访问

[Apple 实现与测试](https://github.com/CroissanTTs/handy/commit/5fe3c629e285a70b1a2d4929ba3bd9e2a6b923f4) · [Windows RC 28](https://github.com/CroissanTTs/handy/blob/67190ff/docs/collaboration/windows-apple-rc28.md) · [Android RC 23](https://github.com/CroissanTTs/handy/blob/bbf410b9b5c01ec82c615ef7622596fd33215c9d/docs/collaboration/windows-apple-android-rc23.md)

- 日常使用从「我的电脑」打开原配对。临时邀请默认核对本次安全码，独立生成本次身份。Apple 85 只有这条访客入口。Apple 86 的 Mac、iPhone 和 iPad 在「临时邀请」下新增 [M06 第 3 行](handy-design-v2-controls.md#m06)。移动端从已保存电脑的「更多」进入「邀请与诊断」。先选用途，仅当 Windows RC 28 机主在临时共享中选中本设备时才打开「机主已指定这台设备」，点击「使用指定身份连接」。收起、离开、换电脑或提交后复位。应用不自动判断机主是否选中，最终由机主端核准。
- 指定访问仅在已核对的主机证书和原签名身份下使用 `Handy Apple/Selected-v1`。只用于 adaptive-v3/v4、匹配桌面的 input-v1 和 files-v2。关闭重新配对、自动重连、接管、设备资料交换、修改显示分辨率和共享剪贴板。仅查看时不开放输入和文件。普通接收器、错误身份、旧版与已过期访问不能转成常用配对。拒绝后如需本次安全码，由双方另行选择。
- [M24 第 1 行](handy-design-v2-controls.md#m24)保持文件页原布局。Apple 86 在临时通道中断或超时后清除目录、选择和文件选择器，提示连接中断，不能用旧页重试。权限拒绝和证书失效单独提示。保留已确认或结果未确认的上传提示，不自动重传。普通配对保留网络恢复后的刷新能力。Android RC 23 已对齐授权或身份失效，RC 24 补上网络中断后的临时页。两端共用原控件表与交互稿。

合成测试采用本机隔离的 TLS、图像、文件和按键，不触发系统授权。

| 对端与入口 | 结果 |
| --- | --- |
| [ac743af](https://github.com/CroissanTTs/handy/tree/ac743af50371ebc77309192acd7fcf355cb800b8) 的 Windows RC 28，`scripts/check-apple-windows.py --rc15 --rc15-28 --low-load-interop` | 93 项通过，含原安全码访客和普通配对。指定访问的 16 项可单独用 `--sessions-only selected` 代替最后一个参数。覆盖仅查看、控制、仅文件、临时桌面打开文件并恢复、超额能力、换身份、缺少原身份、错误证书、普通接收器、关闭、过期、撤权。旧页在同一端口恢复普通共享后未获得常用文件授权。 |
| Windows RC 27，`--rc15 --rc15-27 --sessions-only selected` | 桌面和文件均拒绝新标记，无重配、降级或读取。 |
| Mac 与移动界面 | Mac 离屏测试覆盖临时页和普通页的拒绝、中断、超时与刷新。UIKit 以 254、320、420、680 点实测内容区，检查两种连接方式、未保存目标隐藏开关和按钮间距。系统字体、触控、辅助功能、实际横竖屏和文件选择器还需现场验收。 |
| Android RC 22（ac743af）和 [RC 23](https://github.com/CroissanTTs/handy/tree/bbf410b9b5c01ec82c615ef7622596fd33215c9d) | 各用 `scripts/check-android-mac-lock.py` 的固定版本参数及 `--covers`。JVM 查看和控制各确认 9 帧、7 次保护画面、2 次桌面恢复。RC 23 的 20 个传输类中只有 PcPairing 与 RC 22 有差异。未测真实锁屏。 |
| [共用移动控件表](handy-design-v2-controls.md) | `scripts/check-handy-mobile-controls.py` 分别用 `--android-rc22` 和 `--android-rc23` 校验 Windows 记录的文件字节、页序和源码。RC 22 以 84 为基线，记录 107 项一致、43 项差异。RC 23 以 85 为基线，记录 108 项一致、42 项差异。两份记录相对本轮表格均仅 M06.3、M24.1 更新，不等价于逐项实机通过。 |

## Apple 85 与 Windows RC 27、Android RC 22

[同一份控件表](handy-design-v2-controls.md) · [临时邀请](handy-device-check.html#apple85-padpc-rc27a22) · [Windows 控制 Mac](handy-device-check.html#apple85-pcmac-rc27a22) · [Android 控制 Mac](handy-device-check.html#apple85-androidmac-rc27a22) · [画面开销与复测](handy-frame-efficiency.md#apple-85-的-mac-全帧发送)

- 已核对 [Android RC 22 记录](https://github.com/CroissanTTs/handy/blob/8ee7481a8aa0b82ee48b551e505c330fdb4407e2/docs/collaboration/android-v2-controls.json)与 Apple 84 的 26 组 150 行。Android 对照记录为 107 项一致，43 项平台差异。没有第二份设计稿。此结论只覆盖表内证据，未确认 Android 系统键盘、旋转、安全区或实机触感。
- 给 Windows 端的版本差异为 [M06.3](handy-design-v2-controls.md#m06)、[M24.1](handy-design-v2-controls.md#m24)。没有更换图标、间距或原稿。旧快照的 SHA-256 是 Windows 工作区的 CRLF 字节，换行还原后完全一致。后续请用 `git cat-file blob` 的原始字节生成版本校验，避免平台换行造成误报。
- `scripts/check-android-mac-lock.py --rc22 --covers` 另需提供本地锁定的 `--provider`。RC 21、22 参与回环的 20 个传输类内容一致。RC 22 只看和控制各确认 9 帧，含 7 次遮罩、2 次恢复。此检查用 JVM 及本地合成图，不含真实锁屏和显示输出。
- 临时安全码加本次完整授权的桌面可在 RC 27 上读取纯文字。仅显示、仅文件和指定身份不可借用剪贴板。Apple 临时邀请不使用常用身份。A-061 如新增支持，需分别验证支持、不支持与授权中途终止。

## Apple 85 临时邀请隔离

[2e5bf11](https://github.com/CroissanTTs/handy/blob/2e5bf114a11df7c99543d0c15a1e30a1a1cb5fd2/AppleApp/Handy/Remote.swift#L1293-L1333) 已在 Apple 端停用将普通身份用作临时访客的入口。常用配对仍能直接连接。访问已配对电脑的临时共享会核对原证书，并单独生成访客身份。A-061 的机主指定身份需双方支持后再开放。行为以 [M06](handy-design-v2-controls.md#m06) 和 [M24](handy-design-v2-controls.md#m24) 为准。

- `--sessions-only clipboard` 在 RC 25、26、27 各通过 6 项。[旧页回归](https://github.com/CroissanTTs/handy/blob/2e5bf114a11df7c99543d0c15a1e30a1a1cb5fd2/scripts/test_apple_diagnostics.py#L80-L165)在同一合成主机和端口先后运行临时和普通共享，核对旧页刷新仍只持访客身份，拒绝后清空目录与选择，不读普通私钥、不触达长期文件授权。页面再次刷新不发请求。
- Windows RC 27 的 `--low-load-interop` 通过 77 项，覆盖文件收发和恢复。Mac 隔离窗口及 UIKit 当前与 iOS 15 兼容布局已核对。以上均未连接真实设备。

## Apple 84 与 Windows 0.15 RC 27、Android 0.15 RC 21

### W-060 和 A-060　临时连接的范围

**RC 27 修复了完整授权访客的纯文字读取。** Apple 84 的 [081dcf2](https://github.com/CroissanTTs/handy/tree/081dcf2) 产品代码未改。用 [1d6a596](https://github.com/CroissanTTs/handy/tree/1d6a596) 的联调入口读取固定的 [7c6b406](https://github.com/CroissanTTs/handy/tree/7c6b4068b441bd0a94939c9a1edeee53ce788141)。以下均在 Mac 上串行运行，使用一次性测试身份、内存剪贴板、临时目录和合成画面。没有访问系统剪贴板或测量真实屏幕。

| 检查 | 结果 |
| --- | --- |
| `--sessions-only clipboard` | RC 25、26、27 各 6 项。25 不请求，26 临时拒读，27 获准后读取。27 持久与临时桌面均检查混入文件时不枚举、模拟撤回读取权限后拒读、独立写入仍可用。未向 Windows 回退旧 `get`。 |
| `--sessions-only handoff` | 4 项通过。 |
| `--sessions-only motion --release-motion` | 6 项通过。切换空间、整页和正文滚动各 24 次变化，第一张对应解码图分别用时 32.96、19.52、22.67 ms。 |
| `--sessions-only video --release-motion` | Windows 控制 Mac，16 秒，RTT 4 ms，下行上限 10 Mbps。959 帧，59.94 帧/秒，TLS 平均下行 438.73 KB/s。输入标记 71/71，输入到取出已解码画面的 P95 为 40.86 ms，取帧间隔 P95 为 23.68 ms。未达到 30 ms，不代表实显或每秒峰值。 |
| Android `--rc21 --covers` | 固定 20 个传输类。查看和控制各 9 帧、7 次遮罩、2 次恢复。JVM 合成会话不覆盖真实 Android 系统键盘。 |

### A-061　机主指定已保存身份的临时邀请

**Apple 84 在「临时邀请」中请先用「本次核对安全码」。** 普通配对仍可照常使用。Apple 84 的「使用已保存身份」会把普通连接的名称用于临时访问。在隔离测试目录完成一次常用配对，再以机主指定的同一设备打开只读临时文件页。停止临时共享，在相同端口恢复普通共享并刷新旧页面。请求通过普通认证，到达既有文件权限检查。测试在访问普通目录前主动拒绝，未读写真实文件。

- [共用设计表 M06](handy-design-v2-controls.md#m06) 保留独立安全码。复用已有身份须限定访问目的，不得从临时模式自动重试普通身份或新建配对。Mac 接收端拒绝带斜线的指定访问标记。
- 请 Windows 同步 Android RC 21 的限定逻辑，新增精确标记 `Handy Apple/Selected-v1`。仅限机主已明确指定且身份一致、授权未过期的临时接收端。保持原有认证、证书绑定和权限检查。只开放本次获准的 `adaptive-v3`、`adaptive-v4`、`input-v1`、`files-v2`。普通共享、只核对安全码、未指定该身份或其他通道均拒绝。不要为兼容性放宽普通名称校验。
- 请回传支持该标记的最早提交。两端复验切回普通共享、仅文件、仅查看、控制、失去授权及换目标。指定访问不走剪贴板，A-060 的独立安全码访客仍按本次授权使用剪贴板。未支持前使用独立安全码，常用入口保持原行为。

## Apple 84 与 Windows 0.15 RC 26、Android 0.15 RC 20

### A-060　临时邀请中的纯文字读取

**旧版本记录，RC 27 已修复。** 在 [474fceb](https://github.com/CroissanTTs/handy/tree/474fceb5552dab220a55b21da5732c1fe049df09) 的完整授权临时邀请中，桌面声明 `clipboard-text-read-v1`，但 [OneSessionReceiver.allows](https://github.com/CroissanTTs/handy/blob/474fceb5552dab220a55b21da5732c1fe049df09/windows/pc_share.py#L442-L461) 没有接纳 `get_text`。原样运行时，服务端在访问剪贴板前拒绝一次无附加字段的请求，独立通道关闭，原控制和单次文字写入仍可用。普通配对已能读取。

- 请在完整授权的临时桌面上让声明与实际操作一致。若支持，请限定原桌面和独立认证通道，复核当前授权、输入会话及原始请求结构，保留文件混入、迟到、换机和撤权保护。若暂不支持，请省略该声明。不要放宽只读或未分配剪贴板的邀请。
- Apple [eec4c6b](https://github.com/CroissanTTs/handy/tree/eec4c6b5cf1e874a07f0bd4870d19643375b2627) 的 `python3 -IB scripts/check-apple-windows.py --rc15 --rc15-26 --sessions-only clipboard` 针对固定旧版本明确断言这次拒绝，不能算读回成功。更新受检版本后另验正常返回。RC 25 同入口改用 `--rc15-25`，断言连读取通道也未打开。两组各 6 项。使用合成凭据、本机回环和内存剪贴板。
- [M22](handy-design-v2-controls.md#m22) 保留一次读取进草稿。Windows 有输入、剪贴板且声明纯文字读取时才发送 `{"type":"get_text"}`，禁止回退 `get`。Mac 的 `get` 只读文字。新旧 Windows 均保留获准写入。已验证混合文件格式不枚举，撤权拒绝，切出后收到的有效文字不显示，返回时旧操作无效。只读、未获权限的临时连接和诊断均不可交换。

**W-059 复验。** 使用上述两端版本，合成链路逐项运行。Windows 控制 Apple 83 的 H.264 发送端，接收端为 Windows 代码在 Mac 上的隔离实例，非真实 Windows 显示器。

| 检查 | 本轮结果 | 计时范围 |
| --- | --- | --- |
| `--sessions-only handoff` | 4 项通过 | 桌面接替和两通道通知、确认 |
| `--sessions-only motion --release-motion` | 6 项通过。切空间、滚轮、正文滚轮各 24 次变化，首变化 30.12、21.89、20.80 ms | 合成指令到接收端取出首张有对应变化的已解码图 |
| `--sessions-only video --release-motion` | 16 秒，960 张，60.00 帧/秒，TLS 下行 438.87 KB/s，71/71 标记，反馈 P95 40.67 ms，出帧间隔 P95 25.04 ms | RTT 4 ms、下行上限 10 Mbps。输入到接收端取出已解码标记帧，未计实体屏幕。低于 30 ms 目标未通过 |
| Android `--rc20 --covers` | 查看和控制各确认 9 帧、7 次遮罩、两次恢复，未重放输入 | Android JVM 与 Mac 接收端合成回环，未测设备屏幕或耗电 |

## 80 联合开发计划

**先共用[同一份交互稿](handy-design-v2.html#v80)和[行为表](handy-design-v2.md)，再写各端实现。** 此次修订先于代码发布，供 Windows 与 Android 同步开发。无需等待 Apple 包。此前版本的图片只作历史参考。定时任务保持暂停，由双方在各自分支回报版本、已验证范围和实机待测项。

### A-057　主机可用性与接管

先做 Mac、Windows 主机和各控制端间的只读检查，再接入设备行、详情和接管。实现以实际准入为准，列表状态不能授权或触发断开。

- 复用 Handy 现有端口、绑定证书和签名。单独连接只提供 ALPN `handy-desktop-status-v1`，保留原三字段 hello。未协商成功不发认证或桌面请求。使用当前有效的已配对身份，以本次新鲜挑战按 LRPC1 签名。禁止探测陌生地址、弹配对窗、请求屏幕、改显示、抢占或续租桌面。
- 列表查询使用 `pc_auth`，`codec=desktop-status-v1`，不含 session。主机校验已存桌面授权，返回 `{"type":"desktop_status","state":"idle"}`。状态可为 idle、desktop_active、desktop_paused、controller_active、approval_pending、transfer_active、temporary_access、desktop_transition 或 host_locked。未授权用已有拒绝语义。只返回状态，不返回密钥、接管许可、控制设备名或任何地址。查询不影响正在进行的授权与访问。
- 仅前台设备列表可见时对已绑定目标串行检查，去重、短超时、复用新鲜状态。切到桌面或后台取消。过期、老版、认证失败与网络不可达分开处理。不得从配对、发现、缓存或 TCP 可达推断空闲。活动会话优先使用本地已确认状态。
- 连接时保留现有 -3 的严格字段与 `desktop-release-v1`。RC23 会丢弃多字段的接管令牌。只有获得有效接管许可后，才可在上述独立 ALPN 以 `codec=desktop-owner-v1` 查询名称。session 为本次 release，按 release 方式计入签名。重新核验申请者、原桌面、许可和有效期，返回 `{"type":"desktop_owner","controller_name":"书房平板"}`。禁止泄露地址、账号等，名称只用于当前弹窗。查询不消耗、不刷新许可。老版、名称缺失或不能安全显示时用「另一台设备」。无效或已换人时不得接管。
- 点「返回」不写入远端。只有显式点「断开并连接」才发原有签名释放请求。等待 `desktop_released` 后另做常规准入。旧控制端收到 disconnect，不自动重抢。新端识别可选 `reason=desktop_replaced`。缺失时只展示已知事实。分别验证两条通道先后关闭、重复点按、旧版本和撤权。

#### W-054　接管断开原因的兼容协商

同意 Windows 第 76 轮的提案。常规桌面的 `ready.capabilities` 提供 `desktop-end-v1`。支持的控制端只在收到这个能力时，在已认证的桌面主通道发送一次 `{"type":"desktop_end_support"}`，不等回包。纯键鼠、文件、配对、状态查询和独立输入通道都不发确认。它不授予权限。

主机只在当前桌面主通道收到精确确认且真正发生获准接管时，向原桌面和已绑定输入通道发送 `{"type":"disconnect","reason":"desktop_replaced"}`。任一通道先收到这条消息都只提示一次，停止重连。没有确认或其他断开原因保留单字段 `{"type":"disconnect"}`。断开时清除确认。不能按名称、设备类型、配对或控制权限推定支持。hello、忙碌错误和接管证明保持不变。

#### W-055　Apple 80 原生协商复验

Apple 80 `9361c8a` 隔离副本应用经审阅的联调补丁，对接 Windows 0.15 RC 24 和 Android 0.15 RC 16 `f1f61ee`。[双方共用测试步骤](https://github.com/CroissanTTs/handy/blob/9bfe9ff/docs/collaboration/windows-apple-rc24.md#给-mac-端的回环复验)仅用合成画面。

- Windows 双向接管 4 项、滚动与切换 3 项通过。服务端实际声明能力并发送结束原因，验证主路先到和输入路先到两种顺序。
- Android RC 15 与 RC 16 对应的 20 个传输类一致。RC 16 三种遮罩、两次返回及只看和控制两组回放均通过。
- 这些回环没有阻塞项。机主在场的桌面切换、系统锁屏、真实网络的联合性能和触感仍待验收。后续交互继续以[同一份 V2 行为表](handy-design-v2.md)和[交互稿](handy-design-v2.html#v80-live)为准。

### A-058　跨端中断提示、键盘与动效

请 Windows、Android 先按[设备和键盘交互](handy-design-v2.html#v80)开始展示层，联调不依赖新主机即可覆盖旧端。连接中断必须区别正常退出和恢复期间，保留原因与可用操作直到处理。PC 标签页保留对应设备上下文。已知被接管时不抢回，不在弹窗显示原始错误串或隐私字段。

移动端把「配列与配色」放到设置和 Handy 键盘，按受控系统区分，保留键盘 V 的绘制图标与信号规格。[桌面动效示例](handy-design-v2.html#v80-live)支持拖动把手、展开、切换画面和鼠标、打开键盘、带着配色返回。四端按[动效表](handy-design-v2.md#动效)统一设备选中、按钮、弹窗、悬浮侧栏与键盘的反馈，按系统偏好减弱。先验收手机、平板横竖屏。键帽下沉独立开关，默认关。代码和测试引用同一设计来源，不另做 Android 设计稿。

### A-059　滚动与桌面切换

延续 A-052 第 2 版与 A-056。优先级从滚轮和左右桌面输入开始，接着核对采集调度、编码排队、显示确认，最后才调整清晰度或带宽。Apple 负责 Mac 发送与移动端接收。Windows 请区分传统滚轮和高分辨率触控板的实际增量，核对发送节奏、解码、转色、绘制与确认。Android 同步检查滚动结束后的清晰恢复。避免两端同时平滑或重复累计位移。

分别记录静止首滚、连续滚动、快速反向、停下及切换全屏空间。合成与实机分开。采集到写出、输入到显示、有效帧率、总下行分别列出，网络往返不可替代画面反馈。保留 60 Hz、输入至画面低于 30 毫秒、全屏视频总下载低于每秒 700 KB 的联合目标。只交换脱敏汇总，不提交真实内容、日志、身份、设备名或地址。

#### 控制端如何比较视频耗时

按[同一份 V2 行为表](handy-design-v2.md)记录。Apple 在现有详细诊断中细分 H.264 解码调用和像素转色，按本地统计周期给出成功帧的均值。移动端在原图层计数下记录等待下一次刷新的最长时间、完成等待和被较新画面替换的数量。页面切换或保护画面出现后不显示前一段的结果。只用本地计时，不向对端传递数据，不增加轮询，不改变显示确认。

Windows 和 Android 使用各自可观察的阶段。若系统直接输出显示表面，转色无法单独测量时省略，不填零。平均耗时用于定位瓶颈。端到端验收仍按相同输入标记的实际反馈计算 P95，不能将不同统计项相加代替。沿用 A-059 的交接和版本选择，不改变协议。

#### Mac 81 与 Windows RC 24

[滚动、切换和 16 秒视频对照](handy-81.md)使用 `f1f61ee`。Mac 81 修复了页眉局部变化引起的整帧回退。测试样本的 24 步滚动下行中位数从 92,190 字节降至 17,825 字节，左右横移首个反馈中位数从 74.65 毫秒降至 31.19 毫秒。后者仍有两轮超过目标。

全屏合成视频的 71 个输入标记全部读回，解码确认 59.94 帧/秒，TLS 下行 438.92 KB/s，输入到解码 P95 为 41.32 毫秒。保留原来的持续视频节拍。真实滚动和切换须继续使用同一份 [V2](handy-design-v2.html#v80-live) 与[实机记录表](handy-device-check.html#apple80mac81-pcmac-rc24a16)，特别注意两端绘制回调的差别。无需变更线上字段。

#### Apple 80 的联调结果

- Mac 仅在获准的主控制端连续滚动、按住左键移动或发送 Control 加左右方向键时预期大幅变化。60 Hz、4096 kbps 及以上的独立通道，在队列空且上次显示确认低于两个刷新周期时，可用最多两个附加采样周期等待旧画面更新。单格滚轮、纯鼠标移动和普通打字沿用现有策略。
- 已协商字典且未启用区域视频的 PC 连接，自动模式在输入后 150 毫秒内可让大变化直接进入 H.264。只有上一帧费用结清、显示已确认、普通增量和滚动复用均不适用时才走这个分支。没有新增字段、改变按键映射或拆分滚轮位移。等待画面和受保护源不使用这一提示。
- 在 Mac 上以单工作线程运行 `scripts/check-apple-windows.py --rc15 --rc15-23 --sessions-only motion`，RC23 的分离输入、解码和显示确认已通过合成的右 Ctrl 加右方向键、滚轮反向和滚动逐像素回放。测试只在临时副本限制视频线程。
- `MacVideoEncoderTests.testHorizontalDesktopSwitchStartsWithOneDecodableGroup` 用两张合成的 1080p 文档模拟空间横移。静止修复后对比相同的六次变化，4096 kbps 下旧路径传送 427525 字节，新路径 45962 字节。按字节和帧周期计算的六帧调度时长分别为 856 和 109 毫秒。结果依赖内容与编码器，不代表真实桌面延迟、总下行或持续帧率。请配合记录真实滚轮、触控板的帧间隔和输入至显示反馈。

## Mac 79 联合开发

### A-056　Windows 控制 Mac 主窗口与空间

按 [79 核对表](handy-79.md) 验证程序坞、菜单栏、主窗口键鼠和左右桌面。Windows RC 23 为基准，RC 22 和 RC 21 可作兼容对照。窗口异常与键盘转发分别记录，重点对照 Finder 和 Handy 获得焦点时的表现。Apple 端不增加专用组合键消息。

Mac 接收端对单一已配对且获准完整控制的主桌面展示普通窗口。安全码、授权和邀请仍由 Mac 本机处理。Windows 端无需主动重新配对。若同一会话里菜单正常、实体键失败，请核对转发和用户映射。若主窗口和菜单均不可见，请报告可复现的状态变化。

## Apple 78 联合开发

[按目标打开 78 验收记录](handy-78.md)。本轮沿用 PC 协议。Windows 端请优先实测 W-051，再回报 A-052 第 2 版。Android 的界面与锁屏交接仍见 A-054、A-055。

### W-051　Windows 控制 Mac 的双击

已审阅 72c78c4 交接的补丁并纳入 78。将 MacPointerButtons 移到 Apple 共用模块，生产路径和 TLS 测试使用同一份事件构造代码。保留系统双击间隔、窗口、4 点半径、控制端和会话边界。每对按下、抬起使用同一事件编号。窗口、设备、几何或按钮操作不连续时重新计数。登录路径保持单击。

Windows RC 21 和 RC 22 各 10 项本机检查通过。实际 Controls → Peer → Swift MacReceiver → Quartz / AppKit 得到 1、1、2、2、3、3。本机使用合成时钟、窗口与输入，未操作真实 Finder。请机主在场时打开[Windows → Mac 78](handy-device-check.html#apple78-pcmac-rc22a13)，双击测试文件夹和测试文档中的单词，分别回报打开次数、选词、三击、慢连点、右键与拖出返回。完整边界见 [W-051 验收](handy-78.md)。

## Apple 77 联合开发

执行[锁屏与移动端统一计划](handy-77-plan.md)。延续 A-043、A-052 和 A-053，设计基准为 Apple 76 的实际界面。未对登录授权和传输协议提出变更。

### A-054　安卓与 Windows 接入锁屏中的 Mac

- Apple 负责区分唤醒、仅允许唤醒、登录窗口可见、暂时无有效画面、恢复及访问受限。仍由 Mac 提供保护画面。
- 请从安卓手机先测已锁屏后首次进入，再测连接中锁屏、切到后台、回到前台、仅熄屏、本机解锁。Windows 复用同组场景。分别记录主机、显示与操作结果。确认不会把等待图当网络失败或已解锁，不做图像识别。
- 同尺寸和变尺寸切换都先撤下旧桌面。新完整帧和输入同步前拒绝旧操作，重试或唤醒不得透传。真实锁屏范围不足时回报阻塞，不改机主配置。

### A-055　移动端信号与功能栏统一

- [可移植的 RC13 补丁和 Android 原生图标](handy-77/android/README.md)已提供。先在独立源码树按说明验证。无需覆盖 Windows 端正在修改的原补丁。
- 以 [移动端对照交互稿](handy-77.html) 和 [逐项实施规格](handy-mobile-parity.md) 为准。[测试向量](handy-77/session-ui.json) 和 [图标母版](handy-77/controls.svg) 可在 Windows 工作树离线复用，参照规格最后一节核对结果。
- Android 手机、平板共用 iPad 的信号分色和分档。信号和切机合组，取消常驻速率文本。只使用现有主桌面往返样本。
- 功能栏只放当前目标的自选快捷键。四个固定工具、开合与折叠图标使用矢量图形，保留键名与 V 标记。保留安卓已有的编辑、粘贴、语音、批量输入及超短横屏能力。
- 按计划中 A-055 回报跨目标、横竖屏、空收藏、连续折叠和读屏结果。对端在自己的分支实现。需要真实设备的检查单列。

## Apple 76 与第一版交互统一

对照 Windows 0.15 RC 22、Android 0.15 RC 13、Apple 75。这里的 V1 指第一版产品的界面和功能。设计稿 V2 以实际实现为基准，保留平台习惯和已经生效的权限限制。对照检查请只回传版本、场景、结果和汇总数据。

### A-048　设备文件与一次授权

- 常用设备仅需在被控端首次核对身份。默认范围包括可访问的设备文件、写入和获准控制的主桌面剪贴板。已配对设备可直接浏览，文件入口按电脑归属，先开文件也不应弹第二次配对。保留按设备撤权、只读、系统限制和机主明确关闭的权限，不因改名、发现或换地址而授予权限。
- 核对页增加默认不选的「本次连接不授权文件系统」。勾选即临时许可，明确显示权限和时限，不持久化，不发放文件、剪贴板或第二控制器权限。重开下一张核对单时复位。临时仅文件邀请是单独入口，不能从勾选后的核对单升级。
- 请 Windows 验证首次、已配对重启、先文件后桌面、只读、临时授权、移除配对和主动撤权。请 Android 同步入口，不能从缺少文件权限推断整台电脑配对失效。实际文件操作的覆盖、删除等确认保留。

### A-049　粘贴与连接过渡

- 移动端系统粘贴、实体 ⌘V、自带键盘和已保存的目标粘贴组合键共用一次操作。目标为 Mac 时是 ⌘V，目标为 Windows 时是 Ctrl+V。含 Shift 的其他组合不拦截。已授权主桌面直接使用，无需额外开启同步或先打开面板。
- 当前会话写入本机文字，收到确认后发一次目标粘贴。拒绝、超限、切换设备、过期回执或后台失活不得粘贴旧内容。单独标明「远端粘贴」的指令仅使用远端剪贴板。请分别验证正文 16 KiB、编码消息 32 KiB、首尾空白和连续换行。
- 授权后等画面时保留过渡页。视频先于输入就绪、只读和首次切换尺寸都不能闪回旧工具栏。恢复同一会话时保留最后一帧，输入以真实授权和有效画面为准。请 Windows 检查服务端回执顺序，Android 核对相同路径。

### A-050　移动键盘和设计稿 V2

- 请 Android 在本机设置提供 Windows 86（默认）、104、72 三种配列。104 无扩展入口，精简配列扩展仅包含缺少的键。保留左右修饰键，换目标或布局清空组合状态。
- Mac 提供大陆、香港、美国、日本、英国键帽及文字选择。Neo、Air 参考色和常用机械键盘预设独立保存。按键特效默认关闭，打开后 Mac 浅键程、Windows 深键程。平面状态保留按下和修饰键选中反馈。
- 以新版 iPad 实现整理各平台映射。请 Windows 同步桌面端的配对、按设备浏览和快捷键语义，Android 同步移动端横竖屏与触控入口。不得把离线界面或本机回环结果记为实机验收。

### A-051　Mac 地区键位兼容提议

为使英式 ISO 和日文 JIS 的独立键可以实际输入，提议 Mac 在已有 `keyboard-104-v1` 的可控制桌面 `ready.capabilities` 追加 `mac-regional-keys-v1`。不改变包格式、授权、认证和普通 104 键映射。沿用 `type=key` 与当前 PC Set 1 的 `0x100 | make`，释放使用同一个 code 和 `down=false`。仅在目标为 macOS 并声明两个键盘能力、输入已就绪时，允许选择相应地区的控制端发送下列键。

| 独立位置 | wire code | Mac 虚拟键 |
| --- | --- | --- |
| ISO 额外键 | 0x156 | 0x0A |
| JIS 日元 | 0x17D | 0x5D |
| JIS ろ | 0x173 | 0x5E |
| JIS 英数 | 0x17B | 0x66 |
| JIS かな | 0x179 | 0x68 |

两侧空格旁的 JIS 按键按位置分别对应无转换和转换。键帽地区不会修改远端输入法。参考 [Microsoft 扫描码表](https://learn.microsoft.com/en-us/windows/win32/inputdev/about-keyboard-input) 及 macOS SDK `Events.h`。旧 Mac 不宣告时退回通用按键，绝不把新增键改发成相似快捷键。Windows 目标不接收这五个扩展键。Windows 和 Android 旧控制端只需忽略未知能力。请核对兼容性，有意适配 Mac 地区键时按以上规则检验，勿增加高权限输入路径。

### A-052　滚动起步与反向的跨端对照

- 第 2 版续 A-044。Apple 78 已接入精细与整格滚动。自动模式只对已确认的 Mac 主机使用精细滚动。Windows 和未知主机默认整格，允许手动对照。协议字段不变。Windows、Android 请用[15 组 Swift 样本](handy-78-scroll.json)复验，参照[离线滚动实验](handy-scroll-lab.html)和[实测顺序](handy-78.md)。
- 8 点判定后立即发首包，按每点 5 单位和 60 Hz 节拍合并。正常抬手补发，取消丢弃。高采样率下折返可能抵消未发增量。不要按全局固定时钟等待第一条。实体刻度滚轮继续使用整格。可先对照 Windows 主机的各应用表现，再决定是否更改默认值。
- Apple 76 的双指输入在 60 Hz 采样、120 点/秒、单程 112 点后立即反向时，起步 200 毫秒、反向 333.3 毫秒才产生消息。78 精细滚动为 66.7 和 16.7 毫秒，上行应用字节由 412 增至 5,506。两者均为网络前回放。
- Android 请用等效逻辑距离记录阈值、去程指令数、反转和松手后的剩余量，标明采样和发送频率。Windows 请分别核对浏览器、文件管理器、编辑器和整格控件对相对及带位置滚轮的处理，比较单次 120、同号 12 × 10、等量正反和短划取消。保留旧端兼容，回报哪些应用要积满一格。
- 浏览器样本统一使用[被控端离线文档](handy-scroll-target.html)，本机鼠标与远端双指分轮记录。区分没收到滚轮、文档没动、控制端没更新。无事件请勿填零毫秒。[验收记录](handy-device-check.html#apple78-padpc-rc22a13)按实际设备、版本、画面策略与滚动模式切换。
- 请分开回报指令生成、主机执行、取帧、首个可见变化、反向、停手补清与上下行开销。严禁重复注入或虚报实显。全屏视频仍按同一轮实显、回显和总下载对照。只回传脱敏汇总与阻塞项。

### A-053　按 Apple 76 对齐交互 V2

- 从[交互稿](handy-design-v2.html)或[实现规范](handy-design-v2.md)进入。原 Windows 设计包继续提供图标、机型和视觉依据。请按 Apple 76 实际交互复核 A-048 至 A-051，保留机主限制和各系统原生行为。
- Android 请核对横竖屏设备选择、占用弹窗、首帧前过渡、三边吸附、断开与工具隔离、功能栏折叠、快捷键草稿、Windows 三种配列与 Mac 地区键帽。已存在的分组、吸附、拖拽反馈与输入队列优先复用。
- Windows 请核对设备与文件归属、多会话切换、常用与临时授权、首帧与尺寸切换、前台粘贴和旧配对收窄。单独注明登录启动的范围。
- 回执用对应界面编号、构建、窗口尺寸与差异说明。区分完成、平台差异、阻塞和实机待验。离线样例不能充当实机结果。滚动实验仍按 A-052 单独登记。

## Apple 75 候选功能与跨端验收

以下项目尚未计入 74。控制端覆盖 iPad、iPhone 和 Android，被控端覆盖 Mac 和 Windows。首轮用 Apple 74、Windows 0.15 RC 21、Android 0.15 RC 10 与 RC 11 分开记基线，Android 控制 Windows 作为体验对照。每组只换一个版本，注明系统、设备类别、横竖屏、分辨率、流量上限和帧率档。请回传汇总数字与结论，不附设备标识、原文、屏幕或输入日志。

### A-044　优先改善滚动流畅度

- [ ] 在同一长页面静置后轻划、慢滚、快速连续滚动、反向、松手等惯性停止。分别测鼠标滚轮、触控和触控板，覆盖横向与纵向。记录首次输入到远端像素实际变化的时间、前 250 ms 实显帧数、连续滚动帧间隔的第 95 百分位和最长停帧、停下后文字恢复清晰的时间及总下载量。单独列出网络往返，不能用它替代画面回显。
- [ ] Apple 先核对移动端滚动事件的合并、绘制和显示确认，以及 Mac 发送端的空闲等待。74 的 `MacFrameWindow.noteInput` 只在 60 帧档通过 `noteDisplayChange` 提前结束滚动时的空闲等待。分别测自动、30 和 60 帧。首次有效滚动应尽快取到更新，持续滚动时优先处理运动画面，松手后处理惯性、补清并恢复空闲节流。保留方向、总位移、按键顺序和用户帧率上限。
- [ ] 请 Windows 核对滚动开始和结束时的采集、编码、流量预算与发送队列，Android 核对手势到输入、解码、实显与 ACK。首轮沿用现有滚轮事件，不增加协议必填字段。不能用重发输入、积压旧帧、虚报 ACK 或放宽带宽换取帧数。切后台、暂停和断开均应结束加速。
- [ ] 比较优化前后的首个可见响应、滚动停顿与静止画质。另做全屏连续视频回归，目标为总下载低于 700 KB/s（十进制，约 5.6 Mbps）、实显 60 帧/秒、输入到画面反馈低于 30 ms。三项在同一测试窗口报告，见[视频计量说明](apple-windows-video.md)。

**首轮代码对照**　Apple 74 的 `PCScrollMotion` 每累计 24 pt 才发出 120 个滚轮单位，Mac 的 `MacScroll.event` 以像素为单位注入。请区分手势尚未产生输入和输入到达后未及时采集。Windows RC 21（`99c65b4`）的 `windows/office_server.py` 中 `_InteractionPacer.submitted` 排除了 `wheel` 和 `pointer_wheel`，`windows/office_input.py` 将非零滚轮值交给系统。请 Windows 端分别测静止后首次滚轮和持续滚轮是否触发采集，确认不同应用对小于 120 的增量如何处理。Android 端请给出单次移动到首次发送的阈值。先保留 Windows 的整格兼容路径。

### A-045　粘贴保留原文空白

- [ ] 优先复测 iPadOS 15 用系统键盘「粘贴」到 Mac 聊天、AI 和网页多行输入框。以纯文本编辑器为对照，另测系统输入菜单、Handy 自带键盘「粘贴本机」、快捷键、剪贴板草稿、仅文字输入及较新系统的粘贴按钮。记录源文字、Handy 接收、协议解包、被控剪贴板和目标编辑器之间首次不一致的环节。区分单行输入控件限制、目标应用自动排版和 Handy 数据变化。
- [ ] 用合成字符串覆盖连续 2、3、8 及更多换行、段首段尾空行、多个空格、制表符、行尾空格、半角与全角空格、LF、CRLF、中文、组合字符和表情。示例用转义表示 `"  甲  乙\n\n\n\t丙  \r\n\r\n丁　🙂\n\n"`。传输按 UTF-8 字节逐一对比，平台必需的换行转换另记，不能吞掉空行或缩进。
- [ ] 覆盖 16 KiB 剪贴板边界上下和跨边界的多字节文字。容量内原样送达一次，超限应明确告知并保留原文，不能截断、先发送一部分或粘贴旧值。现有权限、确认与会话校验仍有效，不能通过逐行敲回车模拟粘贴。请 Windows 核查系统剪贴板和目标输入，Android 复测相同样本。无需读取真实用户内容。

**系统键盘复现**　在隔离的 UIKit 输入框内，向 `insertText` 一次传入多行合成文本，原单行控件在提交前把 134 个 LF 全部改写为空格。Apple 75 在系统改写前处理整段输入，保留连续空白和换行。桌面共享剪贴板获准后，只在对端确认写入后粘贴一次。保留普通打字、单次回车和中文组词原有处理。已通过 Apple 移动端到 Mac 与 Windows 的本机隔离回环，仍需真实网页和聊天应用复核。请 Android 也区分输入法整段提交、粘贴操作和普通回车。

### A-046　移动端自带电脑键盘按被控系统布局

- [ ] 只调整键盘带 V 的入口。根据当前已连接电脑的系统自动选择布局，系统输入法和用户自定义快捷键保持独立。74 的 `ComputerKeys` 共用主键区和扩展键区，75 应分开设计键位、行错位、键宽和外形。
- [ ] Mac 参考 MacBook Pro，保留宽 Delete、Return、两侧 Shift，底排按 Control、Option、Command、空格、Command、Option 排列，方向键为倒 T。Windows 采用 PC 键位、长 Backspace、Enter、Ctrl／Win／Alt、导航键和数字区。Windows 与 Mac 的修饰键位置和按键图形要有明确区别。仅提供能够正确发送的功能。
- [ ] 检查横竖屏和紧凑宽度，窄屏允许滚动或切换扩展区。逐项对照命中区域、左右修饰键、复制和粘贴、组合键、方向键、数字区及辅助功能名称。切换电脑时同步切布局，清除上台电脑的待发修饰键，不带到新会话。请 Android 按同一规则适配，Windows 核对收到的键位与顺序。

**Apple 候选实现**　`c1083d6` 的布局在 `AppleApp/Handy/ComputerKeyboardLayout.swift`，主键区与扩展区合计覆盖 104 个物理位置，最小触控区域为 44 pt × 44 pt。Mac 的 ⌘ 分列空格两侧，倒 T 使用两行完整触控区域，右 Control 在扩展页。Windows 的 Alt 分列空格两侧，宽度足够时直接并排显示主键、导航与数字区。两端都保留窄屏滑动与独立扩展页。请按实际可用宽度和触控范围适配，不依赖系统输入法布局。

### A-047　键盘打开时操作桌面与侧栏位置

- [ ] 在控制端的「设置 → 输入与操作」加入「键盘打开时允许操作桌面」，默认关闭。只在当前手机或平板保存，同一台控制设备对所有目标共用。不向被控电脑下发，不按目标设备标识保存。
- [ ] 打开系统输入法或 Handy 自带键盘后，开关关闭时禁用远程画面上的指针与缩放。键盘、组合键、粘贴和收起仍有效。开关开启时，鼠标与触控两种模式都可在可见画面上点按、移动、拖动、滚动、缩放。键盘区域不得穿透。收起键盘后立即恢复画面操作，仅留快捷栏时也可操作。
- [ ] 检查拖动期间关闭开关时释放按键，重新开启不重放旧触摸。验证横竖屏、前后台切换、新开电脑和重启后保留偏好。临时、只读和未获准输入的会话保持原有限制。请 Android 按此复测，无需 Windows 新增协议。
- [ ] 侧栏仅在收起时允许拖动展开按钮，展开工具栏和左侧选项在可用区域右侧垂直居中，收起后按钮回到原位置。检查横竖屏下的点击范围、避让和断开按钮。

## A-043　Android 和 Windows 连接锁屏中的 Mac

Mac 71 至 73 锁屏后只发送一次静态黑图。用户反馈 Android 在 Mac 自然闲置后连入时看不到系统锁屏。Mac 74 保留主连接并隔离普通桌面，增加机主在「共享本机」选择锁屏范围的选项。系统能提供登录窗口时才允许已配对且获准控制的主会话取得它。系统限制、仅唤醒和等待时的提示卡都不能算真实锁屏通过。

接收端复用原有 `state`、完整替换画面、`ack` 和独立输入通道的 `ping` / `pong` 屏障。请先用合成测试图在 Android RC 10、RC 11 和 Windows RC 21 核对以下顺序。无需增加协议字段。

1. 休眠提示卡 → 登录画面 → 休眠提示卡 → 新桌面。分别使用相同尺寸和不同尺寸的画面。收到新状态时清除旧手势和快捷键，首帧显示前不转发输入。确认旧缓存不能覆盖新帧，输入通道只回送本次标记。
2. 在锁屏前后各试一次后台暂停与恢复。分别检查连接、完整新帧、点击、Tab 和解锁后的新输入。临时设备、只读会话和未配对设备均不可获取登录画面。
3. 真机仅在机主在场且已选择相应范围时进行。只反馈版本、能否显示系统窗口、能否操作、能否在原连接恢复和是否重放旧输入。不要记录口令、账户、通知、截图或原始会话。验收页可选 [Android RC 10](handy-device-check.html#apple73mac74-androidmac-rc21)、[Android RC 11](handy-device-check.html#apple73mac74-androidmac-rc21a11) 或 [Windows RC 21](handy-device-check.html#apple73mac74-pcmac-rc21)。

Apple 分支已增加 [Android 与 Mac 本机回环](../apple-first-release.md#android-源码与-mac-接收端回环)。RC 10 和 RC 11 的 18 个相关 Java 源文件相同。已验证一次配对、同尺寸切换与刷新、后台恢复、换尺寸解锁、旧输入隔离。系统登录窗口采集、Android 渲染和系统实际接受输入仍按 A-043 单独走查。

## A-042　Windows 控制端定时偏移

[RC 21 候选补丁](windows-rc21-picture-clock.patch)基于 Windows 分支 `99c65b4`。对照的 `4c69b6d` 没有改动补丁涉及的两个文件。只涉及 `windows/pc_picture.py` 和 `tests/test_picture_profiles.py`。Windows 端可在独立工作区审阅。已交付的 RC 21 不包含此补丁。

固定 60 帧/秒的合成输入，始终只保留最新画面。用整数序号和指定轮询时刻驱动 `PictureClock`，20 秒内统计放行的帧数。未启动 Tk、编码器或远程连接。以下为逻辑计数，不代表桌面实显，也不能单独解释滚动场景的实测值。

| 轮询间隔，毫秒 | 原版 30 档 | 补丁 30 档 | 原版 60 档 | 补丁 60 档 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 600 | 600 | 1200 | 1200 |
| 3 | 556 | 600 | 1111 | 1200 |
| 4 | 556 | 600 | 1000 | 1200 |
| 5 | 572 | 600 | 1000 | 1200 |
| 15.625 | 427 | 600 | 640 | 1200 |

原版在一次唤醒晚到 2 毫秒以上时重新起算，误差会累积。例如每隔 4 毫秒检查，16.67 毫秒的目标会推迟到 20 毫秒，下一帧继续从 20 毫秒起算。补丁保留目标时刻，错过完整周期或输入代次改变时再重置。两次放行最少间隔三分之二个周期，避免连续突发。不增加轮询频率，不改发送端、ACK、输入授权或显示器设置。Android 使用另一套呈现回调，不直接套用此补丁。

新建 10 组轮询测试，原版 8 组未通过。加上最新帧替换和暂停后首帧用例，将补丁应用到干净的两个源文件后，画面设置 48 项、恢复 37 项全部通过。请用同一台 Windows 的原版和候选版分别复测 Tk 绘制、最长帧间隔、滚动与拖拽、CPU 和恢复后首帧。自动、30、60 档分开记录。实机另测网络和显示延迟。

## Windows RC 21 和 Android RC 10

已对照 [Windows 端交接](https://github.com/CroissanTTs/handy/blob/99c65b4a2a214eabb31aeab21d8fceafb2528fb5/docs/collaboration/windows-apple-rc21.md)确认 A-037 至 A-041 的回执。Windows 登录启动、Android 拖拽提示已由对端合入。下方 RC 20、RC 9 候选补丁只供核对旧版本，当前版本不用重复应用。

W-045 的验收页已与 Apple 73 合并。[Android 连 Windows](handy-device-check.html#apple73-androidpc-rc21)、[Android 连 Mac](handy-device-check.html#apple73-androidmac-rc21)、[iPad 连 Windows](handy-device-check.html#apple73-padpc-rc21) 和 [Windows 连 Mac](handy-device-check.html#apple73-pcmac-rc21) 使用明确版本。72、73 原有无后缀链接保留原组合。只按实际端点区分结果。

Apple 本机从固定提交 `99c65b4` 的 Android 补丁提取输入、手势和气泡源码。与 A-041 第三版的 5 个相关源文件逐一核对一致。使用 SDK 35 编译拖拽组件，以测试资源包提供同版设计参数。在 Robolectric 的 API 21、28、34、35 上执行对端的 [DragBadgeUiTest](https://github.com/CroissanTTs/handy/blob/99c65b4a2a214eabb31aeab21d8fceafb2528fb5/tests/android/tablet/DragBadgeUiTest.java)，共 20 项通过。覆盖独立左键、拖拽锁定交接、失焦、取消、拒绝触感请求。没有实测手机或平板的马达。

## Apple 73 回归对照

本次沿用 A-038、A-040 和 A-041 的交互及传输约定。Apple 控制端修正定时器偏差累积，Mac 发送端在连续视频中区分横向拖窗和持续滚动。无需增加协议字段。复测时，建议在同一台控制端分别选择自动、30、60 帧/秒，记录同一观察窗的发送帧、解码帧、实际可见帧、最长停顿及总下行。再让编辑器窗口斜移后转向，核对拖拽气泡是否持续、窗口是否停顿。静止后核对文字是否恢复清晰。

[Apple 73 分组数据](../benchmarks/apple-mac-controller-73.json)含 Mac 本地回环与手机、平板模拟器。模拟器呈现图层采样仍不等于真机显示。请把 Android 系统触感和实际可见反馈单列。处于旧版本、测试补丁或已发布版本的结果也请分别注明。

Mac 73 在已验证的连接上拒绝剪贴板时返回 `-8`。请保留当前桌面和配对，不要引导用户重配。未知设备仍未获准访问。可在禁用剪贴板的测试桌面上检查拒绝后鼠标是否仍可用。Windows RC 20 和 RC 21 的本机回环步骤见[本机回归结果](../apple-first-release.md#apple-73-的本机回归结果)。

## Apple 72 开发对接

**A-041 第 3 版**　[Android RC 9 拖拽提示候选补丁](android-rc9-drag.patch) 基于 Windows 分支 78d30fd，在独立目录验证过两层补丁。请对照当前 Windows 分支审阅。外层应用于仓库根目录，修改 `patches/android.patch` 和 `tests/java/MouseActivityLifecycleTest.java`。内层应用于原 Android 工程。已有更新时按逻辑合并，不要覆盖本地改动。

- 复用 `TrackpadInput.syncButtons` 发出拖拽状态变更。全屏长按到点仅保留准备圆环。实际接管左键后，`TrackpadTouch` 只请求一次系统触感。直接触控、专用触控区域和显式拖拽锁定共用此路径。专用区域原有 500 ms 长按会直接按下左键，提示随实际按键同时出现。
- 独立鼠标里的手动左键需要等 `LocalPointer` 报告实际移动才提示。按住左键，用触控板移动后先松开触控板，气泡应持续到左键松开。手动左键与拖拽锁定交接时不应闪烁、重复振动或提前消失。右键移动不能误报。
- `DragBadge` 放在本窗口内容层，以窗口尺寸定位，不依赖触控区域宽高。通过系统的窗口内覆盖层绘制，无需悬浮窗权限。窗口失焦或视图移除时取消输入。手动关闭、失去连接和模式变化沿用原有按键释放路径。
- Mac 上使用 Android SDK 35 和 JDK 21 编译实际输入、触控、气泡与主题类。原有 40 项手势检查及增加气泡状态、取消、触控、失焦和拒绝振动场景的鼠标页 JVM 生命周期检查通过。该生命周期检查用替身记录气泡状态。
- 另提供可选的 [Android 气泡组件测试](android-review/DragBadgeUiTest.java)。独立 JVM 测试目录使用 JDK 21、JUnit 4.13.2 和 Robolectric 4.14.1，把该文件放到测试源码的 `com.limelight.control` 包，将 `docs/handy-design/tokens.json` 作为测试资源根目录的 `tokens.json`。以补丁后的 `DragBadge`、`TrackpadInput`、`TrackpadTouch` 和原有 `HandyUi` 运行。API 21、28、34、35 共 12 项通过，实际组件覆盖手机、平板、横竖屏、窄窗口、点透、失焦移除和触感请求成功与失败。没有打包 APK 或验证 Android 真机渲染和马达。

Android 手机和平板请在鼠标、触控两种模式实际开始远程拖拽时，在远程画面横向居中、距顶约 20% 的位置显示不拦截点击的「拖拽中」气泡。使用现有按键状态。长按准备、指针移动、滚动、缩放、本地拖动悬浮工具时不出现。按下并拖动后持续显示，停止移动但未松手时也保留。设备支持触感且系统允许时，每次开始只反馈一次，尊重系统触感设置。松手、取消、多指中断、失焦、切后台、切设备、撤权或断开要收起并释放按键。请分别核对 Android 手机、有振动与无振动平板，以及 Windows 和 Mac 两类目标。

**A-040**　Windows、Android 控制端在「我的电脑 → 更多 → 画面」中按已配对的目标身份在本机独立保存画面策略和 Windows 桌面分辨率。「更多设置」提供控制端远程画面刷新率，自动、30、60 帧/秒。仅限制本地呈现频率，不改显示器 Hz，不改码率，不新增协议字段。第一帧和画面失效立即处理，帧间只保留最新完整画面。按现有协议确认已消费的画面。

- 连接中的「画面」展示实际接收尺寸，右侧「调整分辨率」打开二级选择，原始、1280×720、1600×900、1440×1080、1920×1080。仅在 Windows 已协商相应能力、获准控制并呈现新桌面后请求一次。Mac 和旧版无能力时隐藏入口。主机可返回最接近的支持尺寸，尊重本地手动调整和断开恢复逻辑。
- 演练同一控制端切换电脑、两台控制端连接同一台电脑、目标地址变化、新身份复用地址、仅查看、临时邀请、只切前后台、断开重连和取消记忆。请区分已请求、实际分辨率、实际接收尺寸、实显帧率。

**A-038**　请 Windows 和 Android 实现同一桌面恢复时的最后一帧过渡。目标覆盖 Windows 控制 Mac 或 Windows、Android 手机和平板控制两类电脑。Apple 负责 Mac、iPhone、iPad 控制两类电脑。无需发送额外帧或更改协议。

- 首次连接仅显示进度和取消。需要人工核对时才显示设备、地址和安全码。切回已暂停的桌面或短断重连时，显示本会话的静帧和恢复提示，保留本地缩放、工具位置。避免闪回设备表单和初始按键。
- 静帧只在内存中保留。不能接收输入、计为实时帧、当作新画面确认或继续投递旧按键。恢复同一已验证会话并收到新画面后再交还输入。尺寸变化时重新适配。接管、身份或授权失效、用户取消、内存压力和显式断开时清除。系统后台快照仍遮挡内容。后台继续暂停收流。
- 验收覆盖切后台再返回、切换两个桌面、网络中断、首帧前取消、撤权和恢复失败。报告实际系统、构建、控制方向、合成检查与真机差异。

**A-039 第 2 版**　[Windows RC 20 登录启动候选补丁](windows-rc20-login.patch) 基于 f8b390f，与 78d30fd 的相关源文件相同。请先在独立目录审阅。补丁保留原有单实例入口，只有使用默认数据目录的打包版提供开关。开启时在当前用户的 [Run 登录项](https://learn.microsoft.com/en-us/windows/win32/setupapi/run-and-runonce-registry-keys) 登记当前程序，关闭时只移除自己登记的版本。换位置要确认，无法识别的旧项不覆盖。应用只报告是否登记，另设[系统设置入口](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings)检查 Windows 是否允许启动。没有修改系统的批准状态。

在 Mac 的隔离目录已核对补丁应用、逐文件比对。10 项新增用例与 26 项原有主页和生命周期检查通过。测试使用内存替身，未写真实注册表、启动桌面或改变接收状态。请在 Windows 打包版核对系统启动设置、升级后路径、单实例和实际登录。将「登录后自动启动 Handy」与「打开 Handy 后自动接收」分开。登录后保持原接收范围，尊重手动停止、临时共享结束及网络授权。主程序使用当前用户权限。不要自动申请管理员权限、代替机主登录、配对或绕过锁屏。分列隔离测试与机主主动启用后的下次登录结果。Apple 用 macOS 登录项提供同一入口。

**A-037 第 2 版**　以下替代下方旧版的控件位置。应用图标采用白底。信号与切换电脑整组拖动，释放后只吸附上、左、下三边，避开右侧栏和快捷栏展开键。侧栏移除旋转，保留画面、鼠标、输入、收起，展开时右上角独立断开。详细诊断在连接状态标题右侧，码率上限归设置。设备详情的更多操作用图标网格，直连归连接方式，移除配对需确认。快捷键设置按 Mac 和 Windows 分组，名称与映射逐行展示，左滑删除，底部加号进入编排，逐项完成后返回列表，最后统一保存。文件界面留待后续。其余沿用第一版。

## Apple 71 与 Windows RC 20、Android RC 9

**W-044**　Mac 接收端按桌面的签名名称收窄兼容格式。旧版 `Handy Android` 收到占用时只有 `type`、`code`、`reason` 三个字段，且它正在使用的桌面不接受交接。新桌面使用 `Handy Android v2`，后续交接、输入通道仍可用旧名称。名称本身不授予权限。主机在发出邀请和实际执行时均核对双方的显示与输入权限、会话、保护状态和其他活动。v4 仅查看的桌面、临时访问、正在传输或协同控制的桌面均不参与交接。v3 以主机保存的权限为准，查看端不提供交接操作。

在 Mac 上，单按 Esc 停止仅键盘转发，左右 Option + Esc 分别发送。保留本机 Command 组合与画布中的输入法组词。新控制端在占用弹窗内明确确认后才执行交接，旧端断开后不重连。可用[隔离回环](../../scripts/mobile-lab/README.md)核对 Windows `f8b390f` 与 Apple 的双向行为。真实操作请按[机主在场的验收步骤](../apple-first-release.md)单独记录。

## Apple 70 与 71 的移动桌面操作

**A-037**　这次调整取代 A-033 和 A-036 中的工具位置。Android 请核对横竖屏。信号和切换电脑组成一个悬浮组，点按执行各自操作，从任一处滑动可移动整组。信号按桌面 TCP 平滑往返分档，缺样置灰。右侧展开后为画面、鼠标、输入、旋转、收起，独立断开键只在展开时出现在右上。画面和鼠标面板贴在工具栏左侧，外部点击只关闭面板。光标大小归鼠标。文件传输在设备详情。外接键盘开关是否显示由首页设置决定。连接时占用提示用弹窗。旧版只返回 `-3` 时不提供断开他人操作。

桌面输入保留按 Windows 和 Mac 分组的自定义键。键盘上方依次进入编辑、带 V 的电脑键盘、语音、收起。系统输入法收起后可单独折叠和恢复快捷栏。电脑键盘沿用 [104 个物理位置](../protocol/pc-physical-keys-v2.json)。请 Windows 用 RC 20 的验键页核对左右修饰键、主键区与数字区回车、方向键及松键顺序。Ctrl+V 组合使用远端剪贴板。「粘贴本机」走 A-035 的确认流程。无需新协议。请回报实际版本和未覆盖的项，见[真机表](handy-device-check.html#apple71-padpc)。

## Apple 69 的移动端操作与桌面占用

**A-033**　Android 请将桌面鼠标菜单收成「使用鼠标」「使用触控」。鼠标模式单独保存「悬停（Hover）」，默认开。关闭后空移只改本地光标，点击、按住拖动或滚动时按本地落点定位。触控模式在指下操作，单独保存「显示鼠标」。浏览、平移和缩放放在「画面」，平板暂时隐藏体感及浮动触控板，点输入直接打开虚拟键盘，常用快捷键、粘贴和语音放在键盘上方。平板侧栏把收起放在顶部，断开放在底部，二者至少隔两个完整触点。

Apple 沿用 Android 的本地指针思路，移动累计为绝对像素，延迟的指针帧不回写当前路径。请在两个主机上分别检查单指以每秒 8 点向上、向下、折返，停稳后再拖拽，以及关闭 Hover 后的首次单击和双指滚动。确认没有误按、反向位移、旧坐标点击，独立鼠标仍可使用。请回报实际版本和已覆盖的组合。

**A-034**　Windows 被控端、控制端和 Android 控制端请核对[桌面占用与断开协议](../protocol/desktop-release-v1.md)。首轮在主动连接时检查，设备发现不申请桌面。保留原有授权、键鼠副通道和文件权限边界。请先回报协议分歧，再对照双控制端和旧版主机的结果。

**A-035**　Apple 控制端沿用 `clipboard-v1`。点「粘贴本机」或按 ⌘V 时，当前桌面单独写入本次选择的纯文字，等 `done` 后经已有输入通道只发一次 Ctrl+V 或 ⌘V。「远端粘贴」保留直接发送组合键。拒绝、迟到和未确认的响应不能触发按键。合成本机回环入口为 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15-link --rc15-19 --paste-only` 和 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-mobile-layout.py --link --paste-only`。分别单独执行。仅测试进程使用内存剪贴板与模拟输入，仍需双方同意后单独检查真机。

**A-036**　请 Android 平板核对横屏左列电脑、右侧详情，竖屏从列表进入详情。文件只作用于已选设备，连接桌面、仅键鼠和文件按使用场景并列。隐藏独立文件首页、体感和浮动触控板。点输入直接打开虚拟键盘，点键盘条调常用键、语音或完整按键。键盘打开时画面和鼠标应共用可见范围。信号和切换电脑为一组可拖动控件，右侧收起的箭头可以移动，断开放在另一端。码率归设置。请 Windows 核对已有的 `reconfigure`、`display-mode`、`viewport`，报告实际分辨率、就近匹配或电脑本地调整，断开恢复时尊重本地变动。无需为平板旋转改主机分辨率。对照[设备入口](../apple-prototype.md)和[真机表](handy-device-check.html#apple69-padpc)。

## Apple 68 与 Windows 0.15 RC 19

**W-043**　Apple 已合入 [104 键位置表](../protocol/pc-physical-keys-v2.json)，前 82 个位置沿用原含义。对照了 Windows 的 `570f081` 补丁修订，保留 Mac 66 的 `ime-caret-v1`。按实际模式判断，只有桌面已获键鼠权限时在 `ready` 声明 `keyboard-104-v1`。同一握手通道的「仅控制」仍走兼容键位。仅查看、分离显示通道和文件连接不会获得控制权限。兼容旧 Mac 时，15 个数字区字符可回退，数字区回车保持独立。其余 7 个新位置不支持时，按钮禁用，组合在第一次操作前整体拒绝。

使用已审阅的 Windows `e598d9a` 运行 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15 --rc15-19 --input-only`。8 项键鼠用例包含单通道、分离通道、两个方向的 104 个按下与松开、主区与数字区并发、左右键、中文提交和只读。全组 50 项在本地 TLS 回环使用合成桌面与隔离输入。Windows 后续修订只涉及文档、验键页、补丁、打包清单和对应测试。

Mac 右击使用一对相同事件编号、点击次数为 1 的原生右键事件。隔离检查核对按下、拖动、松开及失焦释放，没有向系统投递事件。请按[机主在场的步骤](../apple-first-release.md#apple-68-的键盘与右击)分别确认 Finder 菜单、数字区、中文输入法和失焦。[本地小键盘检查页](keyboard-104-check.html)复用 [Windows 离线验键页](https://github.com/CroissanTTs/handy/blob/a1e654ce014c061e147dc2b4e45d72b11034bac7/docs/collaboration/keyboard-104-check.html)的事件处理，按目标系统选择键名，可区分硬件位置与兼容文字。保留 A-032 第 2 版的接入文案核对。

## Apple 67 的静默恢复

**A-032 第 2 版**　已读取 Windows RC 19 对第 1 版的回执，已建立的会话无需重复验证。对接入前的拒绝，Windows RC 19 和 Android RC 8 仍有「Mac 已锁定」和「等待 Mac 解锁」文案。[候选补丁](windows-android-rc19-entry.patch)基于 `e598d9a`，只对齐 `host_locked` 的文案与断言。保留 Windows 的 `HostLocked` 分类和 Android 的内部阶段，明确拒绝只在连接入口显示「暂时无法接入这台 Mac」，详情里的阶段为「连接电脑」。不改握手、权限、身份核对、重试或其他冲突处理。

在隔离源文件上完成补丁正反向检查。Windows 对应的拒绝、冲突和本地 TLS 连接测试 24 项通过。在 JDK 21 单独编译 Android 原版和候选版的 `ChineseUi`，核对原因、阶段、其余七种冲突、空值与未知值。请 Windows 端在干净源码上审阅，注意 `patches/android.patch` 内嵌新增文件的索引也已更新。请在 Android 完整通道测试与实际发行包中确认。Apple 端未构建或替换 Windows 和 Android 应用。

**A-032 补充**　Apple 67 控制端保留 `host_locked` 的原协议含义和配对。若在 `ready` 前收到拒绝，连接入口只显示「暂时无法接入这台 Mac」。不显示锁屏、等待或解锁指令，不自动改为新配对。此调整不改变 Windows 或 Android 客户端的本机文案。桌面已建立时与 Mac 65 的黑底保护和原连接恢复保持一致。

## Mac 66 与 Windows 0.15 RC 18

**W-041**　Windows RC 17 和 RC 18 的控制端使用设备提示协商。Mac 在已配对、具备桌面与键鼠权限、现有系统许可和有效采集映射时，才为 Windows 桌面声明 `ime-caret-v1`。设备类型只用于筛选，不能赋予权限。临时、只读、仅键鼠、旧协商和无权限连接保留原行为。

在点击、输入、按键或滚动后两秒内，只在收到比动作更新的显示确认后查询，最多每 100 ms 一次。分离通道上首个输入可先于第一帧确认到达。AppKit 主线程不等待跨应用查询。前后核对焦点、插入范围、当前显示器与授权，仅位置变化时在原 `status` 保留码率、策略和编码时间，同时附 `width`、`height`、已显示的 `sequence` 和 `caret: [x, y, lineHeight]`。单位为编码像素，原点在左上角。焦点无效、选区不为空、安全输入或坐标不可用时省略坐标。后台、保护、分辨率重设、撤权、断开时取消查询，新桌面须有新的编辑动作。

串行执行 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15 --rc15-18 --sessions-only caret`，也可改用 `--rc15-17`。六例均使用临时身份、Swift 主机、Windows Desktop 和合成图。覆盖单通道、分离通道的输入先到、换行与重复坐标、暂停和恢复、保护画面、只读、旧协商、锁屏接入和不可用权限。真实编辑器兼容和本机候选窗仍须[现场核对](handy-device-check.html#apple64mac66-pcmac)。

**W-042**　Mac 端审阅了 Windows 提供的启动检查，将流程单独放在 [MacBuildSwitch.swift](../../AppleApp/Handy/MacBuildSwitch.swift)。同构建的另一份副本也复用旧进程。启动锁持续到应用完成启动。选择保留或取消时不会请求退出。确认后再次核对用户、进程、签名与应用标识，出现新进程则取消切换。不能正常退出时不强退，不启动第二个接收服务。

先运行 `nice -n 19 bash scripts/check-mac-entry.sh`，覆盖十条决策分支和收起主窗口后重新打开。再用 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-mac-launch.py` 启动独立标识的签名测试应用。只创建隐藏窗口与测试菜单项，程序检查确认按钮、Esc 键配置与取消分支，不自动操作正式版弹窗。覆盖两个启动进程争用、同版本、不同签名、两个旧进程、延迟退出、拒绝与超时。测试不读写正式用户的配对和会话。真实连接是否切换由机主决定。

## Mac 65 与 Windows 0.15 RC 17 的闲置复测

**Mac 65 实机接收端补测**　一次自然闲置超过系统设置的熄屏时间后，主显示器仍亮，系统未报告锁屏。两次取样的入站连接匹配，收发计数未回退，至少一条通道仍有双向流量。仅在接收端使用[只读检查](../apple-prototype.md#构建-62-的持续接收)取样，未操作控制端，无法据此确认控制端版本、前后台状态、回切后输入或真实熄屏唤醒。Mac 68 仍需独立验收。

控制端沿用已有协议。Windows 切出桌面标签时继续发送 `display_pause`，无需定时发送鼠标事件。Mac 只在获得长期授权的主控制桌面上保持防闲置熄屏请求，直到锁屏、撤权或断开。配对接入和返回能请求唤醒休眠的显示器。系统仍锁定时，点击可以请求亮屏，鼠标与文字操作不会投递到登录窗口。此时远端只收到一张纯黑保护帧。请勿依据黑色像素或低帧率判断断线、重新配对或覆盖错误提示。

**A-032**　请按[Windows 控制 Mac 的步骤](handy-device-check.html#apple64mac65-pcmac)核对窗口失焦、切换标签、首次接入、机主正常解锁和断开后的显示器行为。已建立的保护会话中，控制端无需另加锁屏、唤醒、等待或自动恢复提示。旧接收端和仅键鼠等受限会话可能在接入前返回 `host_locked`。此时连接未建立，只在连接入口保留一次简短状态，不在后台弹窗、循环重试或要求重新配对。安全码核对、身份变化和权限撤销仍需明确处理。无需提交画面、地址或配对信息。

可串行运行 `bash scripts/check-mac-power.sh`、`bash scripts/check-mac-entry.sh --console` 及 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15 --rc15-17 --sessions-only windows`。将最后一个参数改为 `lock` 可独立检查受保护连接和两次恢复。实际点亮面板和超过系统闲置时间后的使用体验仍需机主在场验收。

## Apple 64 与 Windows 0.15 RC 16、Android 0.15 RC 8

Apple 64 仍能配合 Windows RC 15 进行 W-038、W-039 和本机解锁测试。W-040 需要 [Windows RC 16](https://github.com/CroissanTTs/handy/blob/943599c1d7a7fec15a3fde19fe42f8af0797dca3/docs/release-0.15.0-rc.16.md) 的控制端。可分别打开 [Windows 控制 Mac](handy-device-check.html#apple64-pcmac)、[iPad 63 控制 Mac 64](handy-device-check.html#apple63mac64-pad) 和 [Android 控制 Mac](handy-device-check.html#apple64-androidmac)。

**W-038**　已核对 [Windows 端的复现步骤](https://github.com/CroissanTTs/handy/blob/b9a6485704db371d32a4b7922abb49eb1b95fc53/docs/collaboration/windows-apple-spaces.md)。Mac 接收端和测试共用 `MacKeyboardButton.remoteKeyEvent`。四个方向键按下和松开都保留 Control 的左右侧，另带 `maskNumericPad` 和 `maskSecondaryFn`。鼠标、修饰键本身、空格和 Tab 都不附加方向键标志。合成事件检查覆盖 Set 1 和 VK、连续切换、失焦释放及左右 Win 对应的 Command。没有向本机投递事件。

实机请在 Mac 上准备两个相邻空间，让普通窗口获得焦点。从 Windows 先用菜单切换，再用实体 Control 加反方向键返回。分别记录 Mac 本机是否切换和远端画面是否跟随。若本机成功但画面不跟随，优先查采集刷新。两端均未切换时，先确认正在接收的 Handy 构建以及系统空间快捷键。无需提供桌面内容。

**W-039**　移动端进「设置 → 快捷操作 → 快捷按钮」，Mac 在「连接设置 → 快捷操作 → 快捷按钮」或侧栏「快捷操作 → 快捷按钮」选择 Windows 或 Mac。选键只编辑本机收藏，独立于实体键映射和多步组合。连上对应目标后，从「快捷键」点收藏。请分别对照右 Control 加左方向键，以及左 Command 加空格。仅有当前获准的前台控制连接可以执行，后台标签、过期待处理操作和只读会话应被拦截。

### W-040　Windows 取回 Mac 选区

已获键鼠和剪贴板权限的主桌面，在具备复制确认能力时才附加 `clipboard-copy-v1`。现有 `clipboard-v1` 通道收到 `copy` 后记录当前应用和剪贴板变更计数，回复 `copy_ready`。Windows 使用原输入连接投递 ⌘C。Mac 在按键通过本机输入检查、即将投递时核对初始状态，随后等待新计数，读取前后再次核对前台应用、连接和计数。最多等 8 秒，仅回传至多 16 KiB 的 UTF-8 纯文字。未发生变化时不返回旧值。文件、标记为保密、临时或自动生成的数据不会作为快捷复制的文字发送。切走前台、停止控制、锁定、撤权、断开或存在第二控制器时停止该操作。手动 `get`、`text` 和 `styled` 保持原有语义。

用 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15 --rc15-16 --input-only` 复测。RC 16 的 `Peer`、`Controls` 和 `pc_clipboard.exchange` 通过本机 TLS 接入 Swift 接收端。Windows 和 Mac 剪贴板均由内存提供。四项测试通过，覆盖送出文字并确认后粘贴、准备后取回新选区、方向键和聚焦搜索。真实跨机验收请用独立测试文字，检查 Win + V 及 Win + C，另测没有选区、失焦和收回权限。不要记录剪贴板原文或真实桌面。

### 早期版本

Apple 构建 59 已对接 [Windows 0.15 RC 9（08b897e）](https://github.com/CroissanTTs/handy/blob/08b897e55afd3f2f39945bca4f0f6354eff9b4d5/docs/collaboration/windows-apple-rc9.md) 的正式控制端和接收端代码。沿用 PC v3/v4 键码和通道。下方 RC 8 补丁仅供历史对照，RC 9 无需应用。

## A-031　Mac 熄屏与锁屏时的已配对桌面

Apple 64 用 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15 --rc15-15 --sessions-only lock` 加载 [RC 15](https://github.com/CroissanTTs/handy/tree/3a1c91f9a1e8d08d69e8fb0255a7c10e143fa88f) 的查看器代码。改用 `--rc15-16` 已通过同一检查。本机 TLS 回环保持单条签名连接，保护画面等待 16 秒，完成两轮恢复，未回放旧输入。另用 Apple 应用级测试模拟通知提前或缺失，以及锁定期间受保护数据一直可用的系统登录窗口。恢复无需切回 Handy。两项均使用替代画面和模拟锁屏状态。实机请额外覆盖 Mac 本地解锁后继续使用其他应用的情况。协议不变。

Apple 63 兼容本项的 62 测试流程，协议与任务版本保持不变。新增检查仅涉及 Mac 唤醒后的静默重试和接入记录。已在 Mac 上用 Windows RC 14 的 `Peer` 和 `Desktop` 连接 Apple 63 隔离接收端，临时身份、测试图和模拟系统事件。收到等待画面后前台 16 秒新增媒体 0 字节，切走后 16 秒新增媒体 0 字节。期间模拟系统解锁与首次读取钥匙串失败。切回后收到新画面，再锁定和解锁一次。两个阶段只接受各自恢复后的新输入。此次测量未含网络心跳，也未使用真实 Windows 设备。

[Windows 控制 Mac 63](handy-device-check.html#apple63-pcmac) 和 [Android 控制 Mac 63](handy-device-check.html#apple63-androidmac) 可单独记录整机唤醒。该场景允许新建 TCP，不能与下面的锁屏保活混计。

Apple 62 和 [Windows RC 14 / Android RC 7](https://github.com/CroissanTTs/handy/blob/4d6f3934031f105015af72b80d3a16eee0f204f2/docs/collaboration/windows-apple-rc14.md) 沿用现有协议。显示器熄灭与用户锁屏单独处理。正常连接收到 `ready`、`state` 和画面以后继续确认和保活。主机可能只发送一张静止的等待画面，随后仅做心跳。无需重新配对或按画面内容判定状态。收到明确的 `-3` 时仍按 A-030 处理。

- 仅保存过的公钥、通过本次挑战且允许查看桌面的主设备可进入锁屏等待。真实采集暂停，输入不执行也不排队。临时授权、文件传输、剪贴板、名称交换及第二控制器停止。机主在系统解锁后才能恢复桌面。主机重新读取授权，撤权、范围变化和手动停止优先。
- 原有分辨率可能恰好等于等待图。请按序确认每个新基准画面。重置时不要缓存输入。独立通道收到 `ping.fence` 即回复同值 `pong.fence`。控制端若已切至后台，继续按 A-028 处理。
- 在 Mac 上用 Windows 正式查看器代码与 Swift 合成接收端回环，覆盖锁屏期间接入、16 秒等待、两轮解锁和过早输入。可用 `nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15 --rc15-14 --sessions-only lock` 单独复测。
- 请 Windows 侧在隔离测试中核对 Windows 和 Android 的等待、画面确认、切换与断开。切走再切回，确认仅前台接收新画面。连续两轮重置，并检查等待期间的输入没有落到新桌面。无需启用真实共享、输入密码或提供真实设备数据。实机入口为 [Windows 控制 Mac 62](handy-device-check.html#apple62-pcmac) 和 [Android 控制 Mac 62](handy-device-check.html#apple62-androidmac)。

## 实机检查入口

在被控电脑下载并用浏览器打开单文件 [左右键检查](handy-keyboard-check.html)。选择被控平台，点「开始检查」，再从 Handy 控制画布操作。页面无需联网，仅在测试区有焦点时显示八个修饰键和 Esc 的状态。它不会采集文本、上传结果或修改按键映射。

1. 分别确认左右 Ctrl、Shift、Alt / Option 和 Win / ⌘。同时按左右 Ctrl，先松开左侧，右侧应仍显示「按下中」。交换顺序再试。
2. 试将右 Shift 映射到 Esc，核对左 Shift 保持原样。再将右 Ctrl 映射到右 Win / ⌘，同时按住两个源键，松开最后一个时目标才应松开。
3. 按住 Shift，控制端切走，确认被控端收到松开。如被控端测试区也失焦，页面会显示「需重测」，不会推断松键成功。系统和浏览器可能拦截 Win 等按键，请结合系统键盘查看器复核。
4. 按实际版本手工记录 [Mac 控制 Windows](handy-device-check.html#apple62-macpc) 和 [Windows 控制 Mac](handy-device-check.html#apple62-pcmac) 的结果。Windows RC 8 原版仍过滤 Win，补丁请另列版本。左右键检查无法确认系统快捷键已执行，也不代表真机验收通过。

## 构建 59 的本机组合键与后台切换

| Mac 组合键 | 预期操作 |
| --- | --- |
| ⌃⌘F | 切换当前 Handy 窗口全屏 |
| ⌘, | 打开连接设置 |
| ⌘T | 从远程会话进入设备选择，已在设备选择时打开添加电脑 |
| ⇧⌘[ 或 ⇧⌘] | 切到上一个或下一个已打开的连接 |

用「显示与控制」和「仅控制」各试一次。Mac 的组合键不能给 Windows 发送字母、逗号或孤立的 Win。单独的 ⌘F 仍按远程映射处理。附带按键保持原有左右映射，可用按键检查页核对失焦后无残留。

RC 9 尚未声明 [display-pause-v1](apple-multisession.md)。Apple 控制端遇到旧桌面，不会发送新命令。请把切回时原通道可用、原身份重连和授权撤销分开记录。Mac 上的本地回环已复核 37 项双向检查和四组手机、平板连接，未验证实体 Windows 桌面或实际系统快捷键。

## 构建 58 对接 RC 9

[物理键位表](../protocol/pc-physical-keys-v1.json)与 Windows 提交 `08b897e` 一致。表内 `source_commit` 记录最初核对的 Apple 源码，构建 58 沿用相同的 82 个位置。在仓库根目录运行 `nice -n 19 swift test --package-path ipad -j 1 --no-parallel --filter PCKeyboardContractTests`，可离线检查双方键码、移动端可输出的键码集合，以及保存和重读之后全部 6,724 种来源与目标组合。组合计数包括保持原键的配置，不代表实际系统放行所有快捷键。

- Windows 控制 Mac。在「键盘」中开启「将按键发送到远端」，从「自定义物理键位」调整左右键。默认左右 Win 对应左右 ⌘，左右 Ctrl 保持 Control。RC 9 的 `Viewer.key` 通过 `input-v1` 分别传递了八个修饰键。Mac 合成接收端已验证右 Ctrl 改为右 Win 后与物理右 Win 共同按住的顺序。桌面真正占用与 `-3` 加 `reason=host_locked` 已分开处理。
- Mac 控制 Windows。远程画布得到焦点后，从「键盘 → 自定义键位」修改。iPhone 和 iPad 从「输入 → 自定义实体键位」修改。每台控制端分别保存 Windows 和 Mac 两套配置。八个左右键、组合键与重映射已通过 RC 9 接收代码。把两个来源映射到同一键时，松开最后一个来源才会抬起目标键。切换配置或失焦会释放按键。
- W-033。Mac 识别三端主动访客并隐藏长期批准选项。机主将普通申请改为临时批准时，新版查看器收到临时标记，后续通道继续签访客名。已有常用设备的同一把公钥也不能绕过访客到期。具体字段见[协议对照](../protocol/apple-pc-v3-interop.md)。RC 9 的常规接收若拒绝主动访客，请机主开启「共享本机 → 临时共享」。
- W-034。常用设备在接收端批准一次，已保存的仅查看设备仍只看画面。要增加键鼠权限，先在 Windows「设备与权限」或 Mac「共享本机 → 自动接收与配对 → 应用当前权限」中调整，再重新连接。匿名发现已核对 `_handy-pc._tcp.`、`local.` 和默认端口 47993。实际局域网列表待双方机主主动开启发现后验证。
- 本轮使用 `scripts/check-apple-windows.py --rc15 --rc15-9` 验证 37 项，再以 `--input-only` 复核扩展的左右键。移动端 `scripts/check-apple-windows.py --rc15-link --rc15-9` 覆盖 iPhone、iPad 各两组受控网络条件。旧版 RC 8 独立回归 33 项通过。所有输入均在隔离环境内回放。系统拦截、真实鼠标和键盘、跨机器显示效果与延迟仍需现场验证。

## 构建 57 的对照结果

- Apple 控制 Windows。AppKit 画布在受控窗口得到焦点后，分别发送了字母、Win+R、右 Ctrl+C、右 Alt+左箭头、右 Shift+A 和自定义映射。Windows RC 8 的本机回环输入目标按顺序收到了每次按下与抬起。iPhone 和 iPad 隐藏窗口也通过 4 ms / 10 Mbps 与 180 ms / 1.6 Mbps 两组回环。测试了机主在后台期间批准、切换横竖屏和重连。仅查看场景没有建立输入通道。
- Windows 控制 Mac。RC 8 的 `Controls.key` 在关闭 Ctrl 转 ⌘ 时，能把左右 Ctrl、左右 Shift 经 `input-v1` 发到 Mac。原版会过滤 Win。另将 91、92、0x1db、0x1dc 直接交给传输层，Mac 分别解析为左、右、左、右 ⌘。这部分可用 `scripts/check-apple-windows.py --rc15 --rc15-8` 复核。
- 参考补丁在隔离副本中还跑过一次反向回环。用 `Viewer.key` 按下并松开左 Win，再把右 Ctrl 映射到右 Win。依次按下右 Ctrl、右 Win，松开右 Ctrl、右 Win。Mac 必须只收到一次右 ⌘ 按下和一次抬起，抬起应在两键都松开后发生。另验证原版不会把左右 Shift 合并。
- 以上均为 Mac 上的合成事件和隔离接收目标。请 Windows 侧在真实窗口覆盖系统拦截、输入法、菜单与失焦。请只回报版本、操作结果和异常类型，不记录用户键入内容。

## Windows RC 8 历史参考补丁

[windows-mac-keyboard-rc8.patch](windows-mac-keyboard-rc8.patch) 基于 50259b0，覆盖 A-024 至 A-026。已在 Mac 的隔离目录检查正向应用和反向匹配，42 项 Python 检查通过，未写入 Windows 分支。请先审阅内容和本地差异。可以选用补丁或按本文自行适配。

- 参考实现仅在控制 Mac 的窗口处理左右 Win 消息，保留 Ctrl+Alt+Home 退出和临时兼容模式。恢复默认也会清除自定义配置。剪贴板快捷键按最终目标键位判定。本机键盘设置与设备授权记录分开保存。
- 常用新设备只预选权限，不代替机主批准。旧设备沿用原范围。临时服务、应用外的系统权限、磁盘授权和接收端校验均不变。A-027 的双向临时标记需要单独确认，此补丁没有替 Windows 决定临时身份的存储方式。
- 对照检查使用 tests/test_pc_mac_positions.py、tests/test_pc_apple_keys.py、tests/test_pc_keyboard_contract.py。Windows 请补测实际窗口的输入法、菜单、Win 系统快捷键、失焦松键、审核界面和接收端系统输入。macOS 环境的键码回放无法验证 Windows 的系统行为。

## A-024 键盘、鼠标和锁屏

| 默认物理键 | 线上键码 | 对端 |
| --- | --- | --- |
| 左右 Win | 91、92 | 左右 ⌘ |
| 左右 Ctrl | 0x11d、0x19d | 左右 Control |
| 左右 Alt | 0x138、0x1b8 | 左右 ⌥ |
| 左右 Shift | 0x12a、0x136 | 左右 Shift |

双向同表。普通键使用现有 Set 1。左右 Win 要发虚拟键 91、92。将左 Ctrl 当 ⌘ 或将 ⌘ 当 Ctrl 可作为显式兼容选项。菜单中的复制粘贴按目标平台生成，独立于物理映射。失焦、断线、切换映射时释放旧键，无焦点和仅查看时不发输入。系统拦截的组合保留快捷键和「下一组按键附加 Win / ⌘」，不用全局钩子。

- Windows 控制 Mac。用 RC 9 确认真实画布能捕获左右 Win，默认关闭左 Ctrl 转 ⌘，同时验证「下一组按键附加 Win / ⌘」的合成松键。真实 Win 按住时先松普通键不能提前松 Win。留意输入法、左右键、重叠按住与焦点切换。
- Mac 控制 Windows。Apple 负责画布焦点、实体键、文字、快捷键和失焦释放。请用 Windows 真实批准界面核对 ready 的 input、input-v1 和主副通道。记录移动、点击、Ctrl+C、Win+R、Alt+方向键的接收与执行结果，分清权限缺失、通路和系统拦截。仅记录结果。
- Windows RC 8 将全部 -3 当占用。Mac 从 56 起对通过验证的来访设备在锁定时带 reason=host_locked，RC 9 可单独提示「Mac 已锁定，请在 Mac 解锁后重试」。无此原因的 -3 保留原占用提示。锁定不交付画面、输入、文件或剪贴板。

## A-025 一次批准和临时访问

- Windows RC 8 审核页曾默认仅查看。RC 9 只给新普通配对预选四项应用权限，提供清楚的范围、收窄与拒绝入口。保留系统权限和文件范围限制。不要修改历史记录、解析失败或访客的保守默认值。
- 配对请求由控制端主动发起，在被控端核对安全码并允许。控制端校验对端证书、当前请求与本机身份后自动接入。取消、换地址、证书变化或撤销后不能自动信任。已配对正常重连不再弹确认，重签挑战并先释放旧输入。断线不重放按键和传输。
- 临时连接独立显示范围与结束条件，不记为常用设备，不继承常用设备权限。原先仅查看的设备由机主在设备管理中一次调整。请以实际授权 UI 验证，避免仅测试直接调用 decide 的路径。

回执不含真实地址、设备标识、输入内容、配对信息、截图或原始日志。

## A-026 自定义左右键

在控制端的「键盘」菜单配置。两侧 Ctrl、Shift、Alt / ⌥、Win / ⌘ 分别可改，也能将普通键指定成另一个键。预设按上表，提供恢复默认、取消、保存，设置只存控制端本机，按目标平台区分。接收端直接使用线上的最终键码。不要二次转换，也不要将个性化设置写入配对或协议。

Windows 请先按扩展位和扫描码识别源键，再映射成目标键。记录每个源按键按下时的最终目标，抬起按原目标释放。多键映射到同一目标需最后一个松开才松键。布局改变、失焦和断开时先释放。快捷键菜单仍按目标语义发送，不受物理映射影响。仅在本窗口已授权的远端画布生效，本机输入框、输入法选字和安全退出键保留。

## A-027 临时批准兼容规则

两个场景需要区分。来访者可能主动选择临时访问，也可能在请求常规配对后只获机主临时允许。后一种情况沿用普通成功回包会造成控制端误记为已配对。

1. 保留现有 TLS、挑战、签名、PC v3/v4 和固定字段集合。Apple 主动临时申请沿用已签名的 name，取值为 Handy Apple Guest。它只用于提示机主和隐藏长期授权入口，绝不代替身份或授权。旧接收端仍可显示普通名称。
2. 常用配对原样返回 {"type":"paired"}。临时批准给支持的查看器增加可选布尔值，返回 {"type":"paired","temporary":true}。Apple 57 仅识别 Apple 查看端。58 还支持 RC 9、Handy Android v2 和三端的主动访客名称，其余来访者仍收到原包。Windows RC 8 与 Apple 56 均按 type 判断，忽略此附加字段。若旧端自行保存了证书，接收端仍须在本次到期后拒绝重连。
3. 新控制端收到 true 时，本次沿用刚通过校验的 TLS 指纹和身份，不写入常用配对或覆盖旧信任，不自动重连。主动选择临时连接时即便旧端省略字段也不得持久化。取消、拒绝、旧回调、目标或本机身份发生变化时不得接入。
4. 临时授权的范围、到期、主动终止和断线收回由接收端强制执行。后续通道沿用访客名。机主在 Windows 临时服务中直接指定已有公钥时，继续使用原配对身份。

## A-030 · Windows 再连接 Mac 时的占用提示

Apple 58、59 里，已绑定的设备在桌面、仅输入、另一设备的文件传输或临时授权仍存在时都可能收到错误码 `-3`。Windows 0.15 RC 9 在 windows/pc_client.py 中将有 `reason=host_locked` 的响应解释为锁屏，其余均显示占用。关闭按钮与两条 TCP 连接在主机上实际释放也可能不在同一时刻。事后只看到监听不足以重建当时原因。

Apple 60 实现以下提议。保留原有 J 包、`type=error` 和 `code=-3`，可选的 `reason` 仅在验证过签名的已授权连接上细分。不得发送设备名、地址、指纹、用户或路径。未通过验证的连接沿用原有拒绝路径。未知或缺少原因时保留通用提示。

| reason | 控制端提示建议 |
| --- | --- |
| `host_locked` | Mac 已锁定，请先解锁 |
| `desktop_active` | 已有桌面正在使用，请切回原窗口或在主机断开当前桌面 |
| `desktop_paused` | 已有桌面在后台保持连接，请切回或关闭原标签 |
| `controller_active` | 已有键鼠连接，请先断开仅控制会话 |
| `approval_pending` | 主机正在核对连接请求 |
| `temporary_access` | 主机仍有临时访问，请在主机结束临时连接 |
| `transfer_active` | 另一设备正在传输文件，请等传输结束 |
| `desktop_transition` | 原连接正在建立或释放，请稍后重试 |

Mac 60 在验证身份后给旧会话最多约 400 毫秒自行结束。仅在其自行退出、权限和监听状态仍有效时接纳下一条连接。后台暂停、仍有输入或文件活动、待审核都不允许自动抢占，临时授权不提升为常用授权。

[Windows 控制 Mac 60 复测入口](handy-device-check.html#apple60-pcmac)。使用 Windows RC 9 的 Peer 做本机隔离回环。已打开桌面时，重复请求返回 SessionBusy，原连接仍可正常结束。另一次先发出新连接的签名，延迟 80 毫秒再发送原连接的 stop，成功建立桌面和独立输入。锁定仍单独提示。RC 9 对其他原因仍显示通用占用，Mac「共享本机」可核对最近一次受阻的时间和原因。实际机器间的连接情况需单独记录。

请 Windows 侧核对 windows/pc_ui.py、windows/pc_desktop.py 和 windows/pc_client.py。主动断开应取消同一地址的重试计时和在途任务，结束显示及独立输入两条通道，忽略旧回调。若本地已有连接，优先切回。只在原有身份与重连预算内处理短暂的断开，不自动发起配对或挤掉有效连接。请单列双击、点断开后立刻再连、只关显示页、另一设备访问文件、另一设备保留后台页、锁屏、临时授权、权限撤销和旧版无原因等结果。合成验证与真机分开记录。
