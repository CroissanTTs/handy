# Apple 78 跨端验收

本轮接续 W-051、A-052 第 2 版和 A-054。Mac 接收端与 Apple 控制端沿用现有画面和输入协议。Windows 0.15 RC 22 是联调基准，RC 21 做兼容对照。Android RC 13 作为待实测端，尚未确认新滚动逻辑已集成。

## 先按两端实际版本打开记录

| 方向 | 入口 |
| --- | --- |
| Windows 控制 Mac | [双击、唤醒与授权](handy-device-check.html#apple78-pcmac-rc22a13) |
| Android 控制 Mac | [采集与恢复](handy-device-check.html#apple78-androidmac-rc22a13) |
| iPad 控制 Mac | [两端 78](handy-device-check.html#apple78-pad-rc22a13) · [移动 75 和 Mac 78](handy-device-check.html#apple75mac78-pad-rc22a13) · [移动 78 和 Mac 77](handy-device-check.html#apple78mac77-pad-rc22a13) |
| iPhone 控制 Mac | [双指滚动与连击](handy-device-check.html#apple78-phone-rc22a13) |
| Apple 控制 Windows | [Mac](handy-device-check.html#apple78-macpc-rc22a13) · [iPhone](handy-device-check.html#apple78-phonepc-rc22a13) · [iPad](handy-device-check.html#apple78-padpc-rc22a13) |
| Android 控制 Windows | [基准组](handy-device-check.html#apple78-androidpc-rc22a13) |

下载到同一目录后以本地文件打开。参与端版本、方向、画面策略和双指模式应与本轮实测相符。更换条件后重新测量。只回传脱敏的结论、版本和汇总数据。

## W-051　Finder 与选词

Windows 发送端无需改变消息。原 Mac 主桌面把每一对鼠标事件的点击次数都设成 1。78 使用 Mac 本机的双击间隔。连续左键必须来自同一输入设备、同一窗口，距第一次落点不超过 4 个显示点。每次按下与抬起共享编号和点击次数，下一次使用新编号。三击后重新计数。位置越界、拖出再返回、右键、滚轮、键盘、暂停、坐标变化与控制权移交均会隔开连续点击。登录输入不使用桌面连击。

- 在专用测试目录里先单击选中一个空文件夹，再用系统双击速度双击另一空文件夹，应只打开一次。使用不含私人内容的文档检查双击选词、三击选段。不同应用的选段规则可能不同，先用本机鼠标对照。
- 对照慢点两次、拖动、换窗口、断开后新接入、后台恢复及第二控制端切换。后一组的第一次点击均应算单击。若失败请分别说明按键数量、目标应用与哪种连续操作有问题。
- 采用 Windows 分支 72c78c4 所交接的候选修复，鼠标事件构造移到 [MacPointerButtons.swift](../../ipad/Sources/OfficeDisplayCore/MacPointerButtons.swift) 供应用与测试共用。Windows RC 21、RC 22 的 Controls 与 Peer 在本机经绑定的 TLS 输入连接发出三对左键，Swift 验证 Quartz 编号与 AppKit 的 1、1、2、2、3、3。模拟时钟和窗口，不向真实桌面注入。Finder 和选词实机表现待核验。

## A-052 第 2 版　起步、反向、停手

默认「自动」仅在确认目标为 Mac 的连续输入上选择精细滚动。Windows 或未知目标沿用整格。控制端可以切到「精细」进行对照，或切回「整格」兼容依赖固定刻度的控件。普通机械滚轮仍使用整格。

**控制端样本**　[离线演示](handy-scroll-lab.html)和 [15 组 Swift 结果](handy-78-scroll.json)覆盖 60、120、240 Hz 采样与 5 档手速。单程 112 点后立即折返至起点。下表取 60 Hz、120 点/秒。第一条正向指令从起步计时，第一条反向指令从折返点计时。

| 模式 | 起步到首条指令 | 折返到反向指令 | 去程消息 | 去程滚轮单位 | 往返上行应用字节 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 整格 | 200.0 ms | 333.3 ms | 4 | 480 | 412 |
| 精细 | 66.7 ms | 16.7 ms | 53 | 560 | 5,506 |

精细模式保留 8 点双指意图判定。确定方向后每点 5 单位，单次最多 480，常规发送节拍 60 Hz。正常结束时补发尚未发送的整单位，取消时丢弃。手指未移动时没有滚动包。发送节拍从第一次有效指令开始计时，快速反转时可能抵消尚未发出的量。样本中往返净位移为零。JSON 中 first250 是去程前 250 毫秒内的消息数，roundTripBytes 包含相对滚轮 JSON 和 5 字节包头，不含 TLS 与链路开销。指令数增加会提高上行流量。

**Mac 发送端**　1,024 kbps 及以上允许非零滚动打断空闲等待，不越过 ACK、发送预算或帧率上限。若此次取帧早于应用重绘，下一节拍仍可复查。确定性测试中，在 125 ms 空闲等待开始 5 ms 后收到滚动，30 帧档剩余等待从 120 ms 缩至 28.3 ms，60 帧档为 11.7 ms。满足最近滚动、已确认帧、展示延迟和单帧预算条件时，输入与画面均静止 250 ms 后可以提前发送小块无损补清。4,096 kbps 测试图的首包为 8,222 字节、34 个图块。提前发出首包不等于整屏在 250 ms 内恢复清晰。

**本机回环**　真实协议与编解码，合成 320 × 240 亮条。四次输入的解码像素按 0 → 40 → 60 → 50 → 0 变化。本轮发送至解码的观测范围为 30 帧档 23.96–31.52 ms，60 帧档 4.99–26.08 ms。样本少，不包含识别手势前的等待、真机屏幕采集、外网或面板显示。全屏视频尚未按同一轮总下载低于 700 KB/s、回显低于 30 ms、实际显示 60 帧/秒验收。

**Windows 与 Android 待核对**　在 [同一份离线文档](handy-scroll-target.html)、文件管理器、编辑器和依赖整格的控件上，先测本机鼠标，再测触控板、远程鼠标和直接触控。分别检查相对滚轮与带坐标滚轮。比较单次 120、同向 12 次 10、正反等量和 12 点短划。请分开记录触摸至首包、接收至执行、可见变化、反转、最长停帧、停手补清与双向流量。没有观察到事件时留空。请先回复哪些 Windows 应用需要累计满格，再决定是否更改默认值。

## 屏幕共享与系统提醒

1. 本机先确认接收与配对，保持所有查看端断开。分别记录同一路径同版本重开、从固定路径升级、第一台已批准设备连接时系统提示出现的阶段与次数。手动授权只由机主操作。
2. 普通熄屏与系统锁屏分开测试，登录画面仍遵循 [77 的共享范围](handy-77-plan.md)。系统无画面时不得用旧帧冒充实时桌面。
3. 系统明确拒绝或机主停止共享时，桌面显示保护画面。远端输入和桌面剪贴板不得继续，重连、切回前台和重新打开应用不得替机主再次发起请求。若机主选择继续，在 Mac 上恢复。无须为测试重置系统权限。
4. 屏幕和系统音频是 macOS 的统一权限名称。本轮采集关闭系统音频。当前包没有 Apple 需单独批准的持续采集权限。固定安装的 78 在已配对设备首次取画面时仍有系统提醒报告。尚未证实同一进程每次重连都会提醒。固定路径便于复用应用身份，不能关闭该提醒。见 [本机安装与恢复说明](../apple-prototype.md)。

## 低负载复验

等其他开发轮次结束后再执行，每次只运行一项。界面和回环使用合成画面、临时配对和隔离数据。跨端脚本固定已审阅的源代码版本，不使用正在运行的主机。

```sh
nice -n 19 swift test --package-path ipad -j 1 --no-parallel -Xswiftc -j1 --filter 'PCScrollTraceTests|PCHardwarePointerTests|MacInputOwnershipTests|MacFrameWindowTests|MacFrameEncoderTests|MacDisplayFeedTests|TransferPermissionTests'
nice -n 19 bash scripts/check-mac-entry.sh
nice -n 19 bash scripts/check-mac-entry.sh --receiver
nice -n 19 bash scripts/check-mac-entry.sh --console
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-22 --input-only
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-21 --input-only
nice -n 19 python3 -B -m pytest -q -p no:cacheprovider scripts/test_install_mac_local.py
nice -n 19 python3 -IB scripts/check-mobile-layout.py --tablet-only
nice -n 19 node scripts/check-handy-scroll-lab.cjs
nice -n 19 node scripts/check-handy-ui-preview.cjs --v2
```

离线页面检查需要本地 playwright-core 和 Chromium。RC 22 在写入本机原生文本时转换成 CRLF，RC 21 保留 LF。测试分别校验连续空行、空格、Unicode、HTML 样式范围和拒绝写入，不读取真实剪贴板。
