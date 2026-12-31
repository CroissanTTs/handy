# Apple 移动端本机回环

目标是隔离网络、传输和界面接收的问题。只运行本机临时接收端和脚本新建的独立模拟器。没有真实的设备授权、屏幕采集、系统键鼠、剪贴板、录音、文件传输、VPN 或外网流量测量。请勿将结果标为真机验收。

## 在 Mac 与 Windows 上播放相同画面

这是一份测试内容，方便机主在真实会话中给两端看相同的桌面。它只画合成数据。页面不改系统分辨率、网络、设备授权或配对，不采集桌面，也不会操作剪贴板。请按平常的流程连接，在被控电脑上用本地浏览器打开生成的 HTML，选择场景，点「开始播放」。用 Esc 或点画面退出。切换到后台、改变窗口尺寸和长时间中断都会使本次运行失效。

### 准备与复核

在有 Python 3.11+ 和 Pillow 的仓库根目录运行。两边可分别生成。初版参考使用 Pillow 13.0.0 的内置 Aileron Regular。无需下载系统字体。生成脚本使用临时目录，退出时清理，拒绝覆盖不同内容的同名文件。

- Mac 使用 `nice -n 15 .venv/apple/bin/python -B scripts/mobile-lab/field_source.py`。
- Windows 可在本机已有的 Python 环境用 `python -B scripts/mobile-lab/field_source.py`。请先审阅本分支的场景脚本，在本机按需运行。不会要求登录、启动真实会话或运行对方的二进制。
- 成品为 `build/handy-field-source.html`。这一个文件包含全部合成素材。请勿直接打开不含素材的模板 `scripts/mobile-lab/field_source.html`。如版本不同，可在受信任的两台电脑上使用同一份生成文件。
- 页尾简写为 `01bed72bbce3`。先对照「如何让两端的测量可比」内的完整编号与[初版参考](../../docs/benchmarks/handy-field-source-v1.json)。编号由生成脚本对场景参数和未压缩图像计算，用于区分素材。它不能验证文件来源。不同版本的 Pillow 或字体可能生成不同内容，编号不一致时请分开记录。
- 画布固定为 1920 × 1080。网页可用像素不够时，保持比例缩小。表头和结束记录会注明。比例取自视口与浏览器像素比。还要记录实际会话分辨率、操作系统缩放和浏览器缩放。即使两份源图一致，也不能推定浏览器合成、真实采集和传输后的像素一致。中文输入与字形清晰度另用空白测试文档核对。

在本机模拟器或无界面实验复用这一组像素时，将下文构建素材命令中的 `assets` 改成 `portable`。原命令按当前系统选择字体，`portable` 固定使用 Pillow 内置字体。原生长测准备 2100 个图标相位，网页准备前 1200 个，避免在较长场景提前循环。两种入口的 11 个参考时刻应相同。原生实验仍按各自的计时规则执行，特别是 `full` 没有第 10 秒切回代码页的步骤。

### 观察窗口

| 场景 | 画面 | 采样秒数 | 总时长 |
| --- | --- | --- | --- |
| 代码页 30 / 60 Hz | 每秒 8 个打字进度，图标随素材频率更新 | 2–18 | 18.5 秒 |
| 小窗 / 小窗延长版 | 第 8 至 15 秒播放 640 × 360 小窗，观察窗外文字及停止后恢复 | 9–15 | 23.7 / 29.5 秒 |
| 全屏回到代码 | 首 10 秒全屏视频，随后切回代码 | 2–10 | 26 秒 |
| 左右键回显 | 手动点左上蓝块，左键变红，右键变绿。点其他位置退出 | 2–40 | 40 秒 |

取样含起点，不含终点。页面用第一次动画时钟回调起算，只计当前画布实际提交的相位，错过的相位不补发。最长间隔包括取样窗两端。回显的按键计数覆盖整次播放，颜色反馈不换算手指到屏幕延迟。延长版不施加限速。速率、联网方式与实际延迟要在两端另记。若与[Windows 模拟脚本](https://github.com/CroissanTTs/handy/blob/04aa46c/tests/office_emulator_benchmark.py)比较，要另标实际会话开始、首包和本页起点。网页生成、发送、确认、应用绘制与物理显示分开报告。

### 可重复的像素检查

参考文件提供 11 张合成图片的 RGB 摘要，不含像素内容。按从上到下、从左到右、每像素红绿蓝三个字节计算 SHA-256。核对的时刻含一轮文字回退后的 15.5 秒和 16 秒、小窗出现和播放中、全屏首帧与播放中。核对点使用素材相位编号，不使用机器时间。

Windows 可用第一项的 Python 文件单独检查 11 张参考图，只需 Python 与 Pillow。该检查整帧绘制，独立于条带拼合和网页端。请记录实际 Pillow 版本，出现差异时先检查字体，无需改变系统设置。

在空闲 Mac 上低优先级逐项执行。第一项在 macOS 上以一个编译任务把 `Pictures.swift` 与测试时钟链接，验证 Swift 生成的原图。第二项需要已安装的 `playwright-core` 和 Chromium，只访问本地生成文件，用可控动画时钟检查布局、相位、点击回显和中止行为。

```sh
nice -n 15 .venv/apple/bin/python -B scripts/mobile-lab/test_field_source.py
nice -n 15 node scripts/check-handy-field-source.cjs
```

构建 43 的原始无界面实验固定在 [4e34fc0](https://github.com/CroissanTTs/handy/tree/4e34fc0/scripts/mobile-lab)。旧素材把闪烁的插入光标随打字一起循环，内置字体下每 15.5 秒会改变闪烁相位。新素材按两个周期的最小公倍数预计算打字行，空白尾部由底图保留。每次只准备当前实验的素材。在不同提交之间复用主机时，两份目录应使用相同一代素材。

## 受控桌面交接

Windows 0.15 RC 20 采用已审阅的代码 `f8b390f`。每次只运行一条命令，使用临时配对、回环监听、模拟屏幕与内存输入。接收端只在该测试实例模拟可交互状态。不会打开真实桌面，不使用已经保存的设备。

```sh
nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15 --rc15-20 --sessions-only handoff
```

Apple 控制 Windows 和 Windows 控制 Mac 依次各运行一例。先保持原端可操作，再主动确认后台桌面的交接。断开后原端不得重连，接替端复用自己的原配对。另核对仅查看、取消、保护、按键释放和重复请求。省去 `handoff` 可在同轮加入前后台、光标插入点与解锁恢复检查。`--input-only` 单独核对按键和分辨率。旧版 `--rc15-19` 仍可复测键盘与粘贴。

## 移动端显式粘贴

先确认没有其他构建、回环或模拟器测试，依次运行以下两条命令。Windows 用例使用审阅过的 RC 20 接收代码与临时目录，Mac 用例使用隔离的 `MacReceiver`。两者都只监听回环，使用新建的临时身份和内存中的文字、画面及输入记录。不会读取本机剪贴板或发送系统按键。

```sh
nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15-link --rc15-20 --paste-only
nice -n 19 .venv/apple/bin/python -I -B scripts/check-mobile-layout.py --link --paste-only
```

Windows 用例先从收藏快捷键在远端按 Ctrl+C、Ctrl+V。检查接收端收到的八个按下与松开事件。此时没有读取移动端文字，也没有写入 Windows 剪贴板。可将版本参数换为 `--rc15-31` 验证旧通道，或用 `--rc15-32 --paste-input` 验证短句走输入通道。

接着在手机和平板布局里模拟切换到其他应用复制测试文字。失去焦点、停在后台和返回后的旧回调都不能读取剪贴板。等待主机确认暂停，再恢复同一桌面。依次执行桌面粘贴、系统键盘批量插入和被主机拒绝的粘贴。前两次均需先写入再收到完整的四个按下与松开事件，失败时没有新事件。

同一套件同时覆盖独立剪贴板通道与 Apple 92 的绑定输入通道。手机和平板都核对长文回退，平板另测同一句话在自动同步完成后和写入中按粘贴。主机按字节比对内容，核对连接数、写入次数、按键、停放和恢复。短句按同机单调时钟计算客户端命令到主机收到最后一次松键的时间。计时不包含读取标记的轮询延迟。使用 `HANDY_PASTE_SAMPLES=3` 可按条件串行测三次并交替顺序，默认一次，最多五次。结果不能代表 iPadOS 剪贴板实际读取和应用显示耗时。测试不接触系统剪贴板或真实输入。

Apple 93 起，短句在自动同步完成后按粘贴只发送按键。在途时仍等待同一次写入。长文和拒绝场景各模拟一次新复制。旧通道短句整轮应为 6 条连接，绑定输入通道为 3 条。电脑端两个方向的菜单复制另按[兼容复核步骤](../../docs/collaboration/apple-windows-controls.md#windows-兼容修复的双向复核)测试。

## 不开模拟器检查固定地址与断线恢复

在 Apple Silicon Mac 上使用 Xcode、Python 3.11+ 和 Pillow。先确认没有其他编译或测试在运行。在仓库根目录执行一条命令。

```sh
nice -n 15 .venv/apple/bin/python -I -B scripts/check-mobile-layout.py --link
```

普通布局检查仍用不带 `--link` 的原命令。加上该选项后，脚本分别编译隐藏的 Catalyst 客户端和 Mac 测试主机，按顺序跑四个用例。客户端加载真实的 `Remote`、`Desktop` 和触摸画布。主机只监听本机回环端口，以合成画面和内存事件接收器代替屏幕采集与系统输入。每组用新进程、一次性身份、随机核对凭据和私有偏好。每次只核对本轮合成主机的证书指纹。退出时移除临时文件，不联系已保存的设备。

1. 依次测试手机和平板两个可用区域。先给本机回环附加 4 毫秒往返、下行 10 Mbps，再改为 180 毫秒、下行 1.6 Mbps 重测。
2. 客户端固定测试目标，确认授权前无法输入。首次建立显示、输入两个通道，在竖屏可用区域核对蓝块的命中目标。发送测试文字和左键，回显应变红。调整同一个隐藏窗口为横屏，再检查同一点。
3. 在快捷键面板打开时中断两个通道。恢复后检查原面板已关闭、缩放位置保留，已验证的常用设备可以继续输入。试用旧回调，任何多余事件都会使测试失败。发送测试文字和右键，回显应变绿。
4. 正常断开，在同一进程内新建客户端模型。核对目标自动带回、没有自行拨号。主动连接后沿用本次内存身份，检查无需重复配对。发送测试文字和左键，回显应变红。

手机横屏可用区域为 750 × 382 点时，默认的信号按钮会挡住远端桌面坐标 `(32, 32)`。布局检查先验证该处由按钮接收触摸，再把按钮吸附到左下角，确认蓝色标记可见并能触达桌面。隐藏窗口和模拟器的 `link` 场景使用同一吸附位置，其他场景和正式应用保留默认位置。

每组必须只有一次核对和配对、三次画面会话、三次点按、三次文字，七次指定颜色检查依次为蓝、红、红、红、绿、绿、红。计数由主机与客户端独立记录。缺少确认、触摸目标不对或错误输入都会失败。该检查没有真实手势注入、系统旋转、钥匙串读取或物理屏幕刷新采样。结果单独报告，不写入模拟器的性能数据。

### 在同一界面核对 Windows 连接

Apple 86 联调使用 [Windows 0.15 RC 28 源码](https://github.com/CroissanTTs/handy/tree/ac743af50371ebc77309192acd7fcf355cb800b8)。下列命令在隔离副本中使用一个编解码工作线程，依次检查只看权限、手机和平板的恢复、快捷键、移动与粘贴。只将结果用于功能验收。

```sh
nice -n 19 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc15-link --rc15-28 --low-load-interop
```

如需回归旧版，在 Mac 上也可用[已审阅的 Windows 0.14 RC 1 源码](https://github.com/CroissanTTs/handy/tree/ef2c2379d98ee92e85c36351428efea0b45bd22d)代替 Mac 测试主机。先结束上面的检查，确认本地已有固定版本的 Git 对象和跨端回环依赖，再单独执行。

```sh
nice -n 15 .venv/apple/bin/python -I -B scripts/check-apple-windows.py --rc14-link
```

沿用同一套 Swift 界面、步骤、尺寸与网络限制。Windows 接收代码在本机使用固定测试目标、原有 PC 分路和假输入对象。首次显示前和从保存记录再次连接时都核对主机平台。中断前必须恰有画面与输入两个活动通道。接收端独立核对一次配对、三个画面通道、三个输入通道以及每次会话的确认。每次点击应拆成到达指定坐标、按下、再次到达相同坐标和松开，且仅收到一次对应文字。检查覆盖左、右、左三个按钮动作与三次中文。临时身份、证书、事件、合成素材和窗口只用于本轮。

该检查不运行 Windows 桌面或 Android 应用。要验收 Android 掉线时的输入面板行为，仍需在对端按[联合评审](../../docs/collaboration/handy-ui-alignment.md)核对。

## 运行

需要 Apple Silicon Mac、Xcode、iOS 26.5 模拟器运行时、Python 3.11+ 和 Pillow。在仓库根目录使用已有开发环境。确认没有其他构建、测试和实验运行。所有命令用低优先级，每次只跑一项。在机器变热或负载高时暂缓后续步骤。编译器使用一个作业，生成探针时不改正式源码。

```sh
py=.venv/apple/bin/python
lab=scripts/mobile-lab
nice -n 15 "$py" -B "$lab/test_lab.py"
folder=$(nice -n 15 "$py" -B "$lab/build.py" new)
nice -n 15 "$py" -B "$lab/build.py" assets "$folder"
nice -n 15 "$py" -B "$lab/build.py" mac "$folder"
nice -n 15 "$py" -B "$lab/build.py" mobile "$folder"
```

以下以 iPhone 为例。新建后等待冷启动完成、负载恢复，再逐条执行。每次仅一个场景。其他模拟器正在启动或使用时，新建、恢复、安装和测量都会停止。仍可单独清理本轮专用设备。使用同一份素材测 iPad 时，先销毁本轮 iPhone，再把下方的 `phone` 换成 `pad`。退出、测试中断或安装失败时也要执行对应的 `dispose`。该指令校验本轮临时目录记录的设备标识、名字、机型和运行时，不处理已有的其他模拟器。如果本轮专用模拟器已关机，可将下方的 `new` 换成 `boot` 恢复这台设备。

```sh
nice -n 15 "$py" -B "$lab/run.py" "$folder" phone new
nice -n 15 "$py" -B "$lab/run.py" "$folder" phone install
nice -n 15 "$py" -B "$lab/run.py" "$folder" phone link
nice -n 15 "$py" -B "$lab/run.py" "$folder" phone window
nice -n 15 "$py" -B "$lab/run.py" "$folder" phone weak
nice -n 15 "$py" -B "$lab/run.py" "$folder" phone coding
nice -n 15 "$py" -B "$lab/run.py" "$folder" phone echo
# 60 Hz 点击对照。若同一轮已生成 host60，省略下一行。
nice -n 15 "$py" -B "$lab/build.py" trial60 "$folder"
nice -n 15 "$py" -B "$lab/run.py" "$folder" phone echo60
nice -n 15 "$py" -B "$lab/run.py" "$folder" phone full
nice -n 15 "$py" -B "$lab/run.py" "$folder" phone dispose
```

在本轮私有目录查看 `summaries.jsonl`，只保留经审核的聚合数字。销毁设备后清理本轮生成的编译产物与合成素材。不可签发该包给真机使用。仅更改模拟器 UI 探针时，可用 `build.py ui` 复用本轮核心对象，再执行 `install`。

当前实验包要求两端协商 `handy-pc-tiles-v1` 并使用 `dict-v1`。若要逐项复现普通 PNG 路径的构建 39 基线，请使用提交 `57a87ed` 中同一目录的脚本及其对应业务代码。

## 30 与 60 帧上限的代码页对照

先完成上方素材与两端探针构建。另在空闲时执行一次 `nice -n 15 "$py" -B "$lab/build.py" trial60 "$folder"`。构建 49 起，`host60` 选择与真实主屏共享相同的 `.smooth`，`host` 继续用 `.standard` 作为 30 帧对照。两者不再替换发送上限的源码。不要把这个探针打入候选包。

在已安装回环应用的唯一实验模拟器上，先后执行以下两项。等上一项完成，且负载恢复后再执行下一项。按正常步骤销毁设备。

```sh
nice -n 15 "$py" -B "$lab/run.py" "$folder" phone source60
nice -n 15 "$py" -B "$lab/run.py" "$folder" phone trial60
```

两项都按 [Android 0.14 的 60 Hz 代码页](https://github.com/CroissanTTs/handy/blob/1de03b6/docs/collaboration/windows-ui-014.md#加密链路实测)设置。代码页每秒 8 个字符、60 个图标相位，光标隐藏，首次接收后运行 18.5 秒，按首包发出后的 2–18 秒计。接收器按采集时刻选择当前内容，不排队补发旧相位。共用同一查看端和静态区摘要。前者用 30 次/秒上限，后者用 60。命令名 `trial60` 来自旧版试验，便于继续读取以往记录。记录实际生成时钟 `source_hz`、运行时发送上限 `fps_limit` 和 `experimental`。主机和汇总脚本都检查上限。任何一处不符即拒绝结果。查看端的 `accepted_s` 不计入实际屏幕刷新率。

### 观察应用图层

给上面的 `source60` 或 `trial60` 命令追加 `--layers`，可额外观察本次模拟器应用的图层内容。默认关闭，单独记录此类样本。只在本应用的主要窗口内比较合成图像对象，不取屏幕像素，不强制重绘。窗口树遍历本身会产生开销。

从构建 52 的实验工具开始，每个回调都按同一时间戳独立记录两种内容。Mac 发送实验保留 `layers`，Windows 发送实验保留 `layer`。两者都来自应用提交的模型图层 `contents`。新增的 `presentation_layer` 读取同一个图层的 `presentation()` 副本。副本缺失、图片对象无法识别或覆盖不完整时不填换图率和时延。不能用前者补后者。若两组的回调不一一对应，或副本序号领先模型，则拒绝该轮。两者均未测量面板的物理输出。旧报告不补算新字段。

- `ticks_s` 为每秒实际收到的显示时钟回调次数，`matched_percent` 为窗口内成功匹配已接收图像的回调比例。
- `baseline_known` 要求取样区间之前紧邻的回调也有可识别的图像。只有基线已知且区间内每次回调都匹配时，才给出 `distinct_s` 和 `to_layer_ms`。前者统计首次观察到的不同画面序号，后者为主线程收到到首次观察到的毫秒数中位和 P95。缺少证据写 `null`。
- SwiftUI 可以合成、缓存或转换图像。即使界面正常，图层也可能无法按对象身份识别。该检查不统计应用绘图调用，不能当作 Android 位图绘制、屏幕刷新或肉眼看到的帧率。显示时钟请求为每秒 60 次，不能假定每个时钟周期都有回调。

比较两份 Mac 代码时，可用同一台本轮专用模拟器、同一应用与同一份合成素材。给具体测量命令加 `--host-folder "$candidate"`，其中 `candidate` 为按上面步骤另建并编译的主机目录。两份目录必须有相同的 `scene.json`，第二份不能带设备记录。只有主机程序改从后者读取，素材、设备及结果均保留在原目录。使用同一份素材发生器，另行记录代码提交和实验顺序。请勿用此选项执行设备管理命令。带该选项的结果标有 `alternate_host`，单列在 `alternate.jsonl`。

## 不开模拟器定位 Mac 发送间隔

这组检查用于判断去掉 SwiftUI、显示合成与模拟器开销后，发送端还有多大差距。它会创建一份临时身份，仅在本机回环连接由同一脚本启动的合成主机。使用同一套 TLS、输入与画面通道，确认指纹，发送一条固定的合成文字。接收端在完整解码后立即确认。不要把这种确认当作应用收到、自然绘制或屏幕显示。

使用上面的新目录、素材与 `mac` 构建。请勿与同一目录的模拟器实验交错执行。在没有其他测试时依次运行下列命令，每项结束后再检查负载。整个过程不需要启动模拟器或开启 Mac 的共享、录屏、辅助功能。

```sh
nice -n 15 "$py" -B "$lab/build.py" sink "$folder"
nice -n 15 "$py" -B "$lab/clock_loop.py" "$folder" coding
nice -n 15 "$py" -B "$lab/clock_loop.py" "$folder" source60
```

如需 60 帧上限的代码页对照，按上一节另行构建 `trial60`，将最后一条的 `source60` 换成 `trial60`。两档二进制分开。汇总仅写入本轮私有目录的 `clock.jsonl`，同次临时证明、帧时间戳和身份在结束时清理。三个场景都播放合成代码页约 18.5 秒，从首个媒体包写完起取第 2–18 秒。往返额外增加 4 ms，下行 10 Mbps，媒体上限 4096 kbps。

- `pixels_s` 与 `decoded_s` 分别按发送完成和解码回调计数。相同时间窗内可能相差一帧。只比较同一素材频率、同一发送上限的多轮结果。
- `capture_ms` 观察合成画面生成，`encode_ms` 观察编码，`ack_ms` 记录确认往返。每项给出中位数与 P95。`work_over_period` 统计生成加编码超过一帧周期的次数。没有合成画面就没有可计入的编码耗时。
- `requested_ms` 和 `wake_late_ms` 记录活动发送期间请求的等待时间、超过该时间后回到主执行器的耗时，含系统调度。`late_over_sixth` 是额外耗时超过帧周期六分之一的次数。长时间限速、闲置和断线重试不计入此计时。
- `max_gap_ms` 是窗口内最长无图像发出的间隔，包含两端边界。`skipped_session` 和 `peak_session` 分别是整个会话的未生成新包次数与未确认画面包峰值，包含预热阶段。没有新包可能是画面未变，不能当作网络丢包。

### 同一窗口测全屏视频、滚动和拖动

构建 49 复用上述素材、`trial60` 主机和 `sink` 解码端。每条命令单独执行。需要测模拟器图层时，单独安装上面的移动实验包，用 `run.py` 代替 `clock_loop.py`，在场景名前加 `phone` 或 `pad`，最后加 `--layers`。仅在本轮专用设备内操作，两种机型依次测。

```sh
nice -n 15 "$py" -B "$lab/clock_loop.py" "$folder" full60
nice -n 15 "$py" -B "$lab/clock_loop.py" "$folder" scroll60
nice -n 15 "$py" -B "$lab/clock_loop.py" "$folder" drag60
```

三项都使用 1920 × 1080、60 Hz 合成源、自动平衡、4096 kbps、附加 4 ms 往返与 10 Mbps 下行，观察首包写出后第 2 至 18 秒。全屏视频沿用 30 Hz 场景的纹理与轨迹，按 60 Hz 计算位置，保持运动速度。滚动每相位纵移 9 像素，拖动在静止桌面上移动 1024 × 640 的编辑器片段。它们只覆盖发送、传输和接收路径，不包含真实采集或远端鼠标事件。

- `down_kB_s` 是同一时窗内各条 TLS 连接下行总量除以时长。`peak_down_kB_s` 是其中任意连续一秒的最高下行量。单位为十进制 KB/s，包含 TLS 开销，未计 IP、TCP 头部与无线链路重传。
- 启动单列。无界面端用 `first_capture_decode_ms` 记录首次合成开始到解码耗时，模拟器用 `first_capture_ui_ms` 记录到主线程接收耗时，均不含配对。`startup_max_decode_gap_ms` 和 `startup_max_ui_gap_ms` 统计前两秒内开始的最长相邻帧间隔，包含跨过第 2 秒的间隔。`session_peak_down_kB_s` 覆盖从建连到结束的全部回环下行，包含配对与首屏。不能用去掉启动阶段的稳态峰值代替它。
- 按帧序号对应合成开始、解码和确认。无界面端 `capture_decode_ms`、`capture_ack_ms` 分别到完整解码、主机收到解码回执为止，均给出中位数和 P95。`decode_gap_ms` 同样统计相邻解码间隔，`max_decode_gap_ms` 单列最长间隔。
- 模拟器的 `capture_ui_ms` 计到主线程接收。同一帧在本应用图层首次被观察到的时刻用于计算 `layers.capture_layer_ms`。缺少基线或任一刷新点无法识别时，图层帧率与图层时延留空。以上指标都不能证明真机触摸至可见反馈低于 30 ms。
- 用同一场景的流量、延迟和每秒不同画面数检查目标。60 Hz 源、配置上限、网络往返、代码页峰值都不能代替持续视频的显示帧率及交互时延。

### 控制端回调与显示上限

从构建 73 开始，可在同一组 `full60`、`scroll60`、`drag60` 测试中加 `--controller-refresh auto`、`30` 或 `60`。先按上文构建 `trial60` 和 `sink`，逐条执行。无此选项时 `clock_loop.py` 保留解码后立即确认的对照路径。加上选项后，测试通过 `PCConnection` 交给主线程并确认。上限只作用于当前控制端，不改变主机显示器模式、源帧率或编码码率。

```sh
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" full60 --controller-refresh auto
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" full60 --controller-refresh 30
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" full60 --controller-refresh 60
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" scroll60 --controller-refresh 60
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" drag60 --controller-refresh 60
```

- `pixels_s`、`decoded_s` 和 `accepted_s` 分别按写出、解码和主线程回调时刻统计，每秒取不同帧数。跨越窗口边界的帧可能只进入其中一项。`coalesced` 是窗口内已解码、未交付给主线程的帧数。30 帧/秒会主动合并等待中的画面。
- `capture_to_callback_ms` 从合成开始计到主线程收到帧。`capture_to_ack_ms` 计到主机收到对应的确认。仅匹配相同序号。两项都给出中位数与 P95。缺少匹配、确认、时间顺序或双向流量时，测试拒绝生成结果。
- 主机提供完整分段时，`mean_callback_ms` 对同一批主线程回调逐帧计算源图生成、编码、交付、媒体处理、交给主线程及总耗时的平均值。`delivery` 从主机完成编码到接收端即将处理媒体，含队列、发包、限速链路和收包开销。它不能当作单向网络延迟。各段取平均后可核对总均值，分位数不能相加。
- 构建 82 的接收端另存 `avc`。仅统计在观察窗内完成解码的 H.264，包含交付主线程前被合并的画面。按帧序号核对每一个 H 包，只取成功样本。`frames` 为样本数，`vt_ms` 和 `rgb_ms` 分别为同步解码和像素转换的中位数与 P95，`mean_vt_ms`、`mean_rgb_ms` 为均值。像素转换含缓冲区访问及 CGImage 输出。两段均计入 `decode_ms`，后者还包含其他媒体种类和准备工作。旧接收器或没有 H.264 的窗口省略 `avc`，避免将缺失测量写成零。
- `stalls_40ms` 统计大于 40 ms 的回调间隔，包含观察窗两端。`first_gap_over_40ms` 分开列出边界、合并、相邻帧最早超过阈值的环节。`worst_adjacent_gap_ms` 仅记录连续序号中超过阈值的最长回调间隔及对应各阶段的数据。`source_offsets` 给出这两张源图相对首次采样的毫秒数，用于检查合成内容是否发生了变化。采样间隔可能包含源图像未变的时间。

移动版按前文另行构建 `mobile`，只启动一台专用模拟器。示例为 `nice -n 19 "$py" -B "$lab/run.py" "$folder" pad full60 --layers --controller-refresh 60`。用本次合成主机身份将偏好写入隔离的测试设置，应用自动完成批准后的连接。测试核对实际生效值，模拟器结果区分应用接收、图层内容及呈现图层采样。上述测试均不测量物理屏幕扫描或触摸至可见反馈。详见[构建 73 分组记录](../../docs/benchmarks/apple-mac-controller-73.json)。

### 复现关键帧后单次跳帧

构建 51 的 `trial60` 合成主机支持 `--drop-one`。先按上文构建 `trial60` 和 `sink`，准备好 `assets`，然后单独运行下列命令。解码回环要求该测试目录没有活动模拟器。

```sh
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" full60 --drop-one
```

要测到移动图层，按上文单独构建并安装 `mobile`，在专用模拟器运行以下命令。测完 iPad 先清理它，再单独创建 iPhone，参数从 `pad` 改成 `phone`。去掉 `--drop-one` 可以保留同机型正常播放的对照。

```sh
nice -n 19 "$py" -B "$lab/run.py" "$folder" pad full60 --layers --drop-one
```

这一轮只用 `full60` 的连续合成源。第二次送入 H.264 编码器时，实验主机模拟一次成功但没有输出样本的 `frameDropped` 回调。其他画面照常编码。这个开关只在实验主机生效。正式应用和对端都无需支持新参数。不能与 `--prepared-motion` 混用。

仅当发送端在第一张 H 后记录到单次跳帧、接收端继续取得序号 1 与 2、两次确认到达、第二包沿用预测链并且本次未停用视频时，结果才包含 `forced_video_skip: 1`。对照组不设此字段。启动最长间隔和第 2 到第 18 秒的稳定期分列。没有接收到成功的跳帧回调，或者跳帧时实际有输出，都不能按本案例放行。单测另覆盖连续跳帧、没有回调、重复回调、编码失败、错误附带样本和待确认的视频。

### 单独测鼠标移动回显

```sh
nice -n 15 "$py" -B "$lab/clock_loop.py" "$folder" pointer60
```

仅使用无界面端。通过临时密钥建立分路会话，在 1920 × 1080 静态画面上以 60 Hz 目标发送带唯一横坐标的移动。主机只更新内存里的指针，复用同一张底图，不向系统注入事件。收发端共用本机单调时钟，仍使用 4 ms 附加往返、10 Mbps 下行和相同的 2–18 秒窗口。

- `moves_s` 与 `cursor_echo_s` 分别是实际发送和收到的不同位置数。每个通过输入通道发出的坐标都须到达主机。两个位置落在同一个采样间隔时只回传较新的位置，`coalesced` 计入未单独回传的数量，`max_cursor_gap_ms` 记录最长停顿。画面像素更新应为零。
- `input_host_ms` 从提交输入计到主机应用位置，`input_echo_ms` 计到控制端收到同一坐标。各报中位数和 P95。后者只包含有对应回显的样本，必须同时看合并数量。两者都不含物理触摸、系统注入或屏幕显示。

## 不开模拟器比较 Windows PC 发送与 Mac 发送

使用上面的新目录、`portable` 素材和 `sink` 构建。沿用同一个 Swift PC 解码器。先确认没有其他构建、测试或本实验的设备记录。在 Mac 的仓库根目录按需运行，单项完成后再选下一项。需要本地已有经过审阅的 Windows 0.14 RC 1 源码 `ef2c237` 和回环测试依赖。

```sh
nice -n 15 "$py" -I -B scripts/check-apple-windows.py --rc14-clock "$folder" coding
nice -n 15 "$py" -I -B scripts/check-apple-windows.py --rc14-clock "$folder" source60
```

- 两项分别使用 30、60 Hz 的 1080p 代码页。按 `Pictures.swift` 的相位拼合像素，先对照第 1 版的 6 个代码页 RGB 摘要。图标每个相位更新，文字每秒更新 8 次。Windows 接收端使用原有 60 次上限、自动策略、4096 kbps 和 PC 分路字典图块。Android 的 60 Hz 专用协商不参与。
- 只使用本机临时端口、一次性身份、测试显示器和内存输入。匹配本轮随机值与双方口令的摘要后核对证书指纹。驱动一个画面通道和一个输入通道，要求模拟输入准确收到一条合成中文。运行中不接触真实屏幕、剪贴板或系统输入。
- 每次从首个媒体包发送完成起取第 2–18 秒。按发送完成、收到像素并解码、主机收到确认三个时刻分别计数，采样边界处会有差异。确认等待按 Windows 原脚本从进入媒体写入到收到确认计时，包含写入与解码。与 Mac 的计时点略有差别。最大积压覆盖整次会话。结果追加至实验目录的 `windows-clock.jsonl`，不保存验证码、临时身份或逐包日志。
- 测量包括 Python 在 macOS 上的调度、合成图像拼合、编码和 Swift 解码，不能外推到 Windows 系统采集、Android 绘制或 iOS 模拟器。不同发送上限应单列。与 Windows 原有 Android 指标对照时还要核对客户端协议和计时窗口。

## 对照 Windows 0.15 PC 的办公、自动、视频与仅显示

使用已审阅的 Windows 0.15 RC 1（`0fd6eac`）和本地回环依赖。应用与主机都使用临时身份，输入为固定合成内容。先按上文准备新的 `assets` 或 `portable` 素材、构建 `mobile` 并在独占的 Handy 模拟器上执行 `new` 与 `install`。一次选一条，检查负载后再运行下一条，结束后执行同一设备的 `dispose`。不向正式应用或设备发送事件。

```sh
nice -n 19 "$py" -I -B scripts/check-apple-windows.py --rc15-video-mobile "$folder" office --prepared-motion
nice -n 19 "$py" -I -B scripts/check-apple-windows.py --rc15-video-mobile "$folder" auto --prepared-motion
nice -n 19 "$py" -I -B scripts/check-apple-windows.py --rc15-video-mobile "$folder" view --prepared-motion
nice -n 19 "$py" -I -B scripts/check-apple-windows.py --rc15-video-mobile "$folder" video --prepared-motion
```

- `auto` 不覆写启动策略或上限。仅显示 `view` 只改工作模式，断言首条配置 `input=false`、不建立副通道，模拟文字被拒绝。其余场景使用显示与控制。四项都核对 `pc_auth`、`adaptive-v4`、`dict-v1`、真实 ALPN、配置次数、机型、回退和模拟输入。
- `--prepared-motion` 使用 Windows [video_path_probe](https://github.com/CroissanTTs/handy/blob/6016b9e/tests/video_path_probe.py) 的 16 帧往返顺序，首帧和末帧不重复。去掉该选项则采用逐次生成、与 Mac 的 `full60` 同相位公式的运动。两者不能直接合并统计。
- 复测 [W-028](../../docs/collaboration/apple-windows-video.md) 时在 `auto`、`view` 和 `video` 的命令末尾追加 `--pc-cadence`，只切换到已审阅的候选 `297007b`，保留 `--prepared-motion`。另行测弱网可以追加 `--weak-link`，此时附加 RTT 180 ms，共享下行 1800 kbps。不要混用两种链路的数据。
- 在任一 `--rc15` 系列命令末尾加 `--rc15-2` 使用 [Windows 0.15 RC 2](https://github.com/CroissanTTs/handy/blob/699c496/docs/release-0.15.0-rc.2.md)，固定源码 `699c496`。未指定时继续复现 RC 1。发布版与单项改动候选不能同时指定。
- [Windows 0.15 RC 3](https://github.com/CroissanTTs/handy/blob/47a377b4/docs/release-0.15.0-rc.3.md) 用 `--rc15-3` 固定源码 `f677822`。复测启动与图层间隔可用 `--rc15-video-mobile "$folder" auto --prepared-motion --rc15-3`。同一设备再加 `--weak-link` 复测积压和限带宽。每组重新建会话，分别记录启动 2 秒内的预览、视频和最长停顿，以及稳定窗口的最长换图间隔。
- [Windows 0.15 RC 4](https://github.com/CroissanTTs/handy/blob/4e0095b/docs/release-0.15.0-rc.4.md) 用 `--rc15-4` 固定源码 `4e0095b`。W-030 的弱网优先使用 `--rc15-video-mobile "$folder" auto --prepared-motion --weak-link --rc15-4`。把 `capture_origin.write_ms` 加到 `transition` 的各个时间点，可以换算成从首次采集开始的耗时。最长间隔是时长，无需加偏移。`capture_origin.ack_ms` 直接从首次采集起算。`ack_offset` 为零时首张画面有独立确认，大于零时首个确认覆盖多张。
- 相同 iPad 模拟器上另跑 `nice -n 19 "$py" -B "$lab/run.py" "$folder" pad full60 --layers --prepared-motion`，使用 Mac 的 `host60` 和同样的 16 幅图。iPhone 改用 `phone`。两端分别在开会话前生成图像，每份约 127 MiB，依次运行。合成素材取每帧从上到下的 RGB 字节，按第 0 至 15 张串联，计算 SHA-256。两端都以 `source_rgb_sha256` 记录摘要，校验失败则不接受该次结果。和不加该选项的长轨迹分开记录。
- 在上条 Mac 发送命令后追加 `--prepared-height 900` 或 `--prepared-height 720`，可以单独量化减少像素后编码至图层的变化。默认 1080。仅用于 `full60 --prepared-motion`。先计算同一份 1080p 原图摘要，再等比缩小，预处理不计入稳态时间。模拟器逐帧核对实际尺寸，汇总的 `raster` 为接收宽高。它不包含 ScreenCaptureKit 采集或实机缩放开销。缩小后的图像与原图分开记录。使用更新前编译的实验程序需要重编 `trial60` 和移动测试应用。
- 如要对照图层刷新，报告 `refresh_hints` 和 `next_refresh_ms`。前者是接受的刷新提示数，后者是相对下一次刷新回调的预计等待（中位数、P95）。只在协商了可选能力时有意义。另看 `layers.distinct_s`、`layers.capture_layer_ms` 和 `layers.max_layer_gap_ms`。这些来自窗口图层观测。独立观察器和统计页的滚动数值取样起点不同，不能直接替代物理屏幕数据。
- 对照 [W-029](../../docs/collaboration/apple-windows-video.md) 时，单独启动两次自动 4096。观察 `transition`，从首个媒体片段写完开始，取前 2 秒。单片 V1 的起点即预览写完。按相同序号列出预览和首个 H 的写完、收齐、解码完成、界面接收、刷新时看到图像的毫秒偏移。未在窗口内观测到的阶段为 `null`，不借用后续帧。另看图层首次出现视频、第一次换图和最长间隔。间隔从第一张开始，右侧截到窗口结束。开头等待不计入相邻间隔。
- 将 `--pc-cadence` 替换为 `--pc-preview` 可对照启动候选 `b0aec37`。在移动端的视频和运动测试中，`startup_pair` 回查界面接收最长启动间隔两端的同一对序号。依次记录采集、写完、收全、解码、界面的时间差及媒体类型和字节数，`skipped` 表示两个界面序号之间还有多少次媒体更新。包含跨过稳定窗口起点的间隔，不能用稳定均值盖过首屏后的停顿。
- 对完整画面写完、末包收全、解码完成和图层换图分别统计大于 30 ms 的间隔，窗口两端按交集长度计。一次上游停顿可能影响多个阶段。同一阶段只有前后两次更新，无法仅凭次数差确定卡顿原因。
- [W-027 的结果](../../docs/collaboration/apple-windows-video.md)按首个媒体包写完后第 2 秒至第 18 秒前统计。TLS 代理附加 RTT 4 ms，共享下行 10 Mbps。分包按各自写完时间计费，画面只计完整的有图更新。接收按末分片进入媒体解码前计时。由解码提交、界面接收、图层换图到回执分别计数。图层由 CADisplayLink 定时取样。ACK 从主机末包入队到收到确认，不代表屏幕响应。统计追加在实验目录的 `windows-video.jsonl`。
- 只测解码时，在没有设备记录的独立实验目录用同样的素材并构建 `sink`。将上面的选项换为 `--rc15-video`，仅支持 `office`、`auto`、`video`，不产生真实界面或图层数据。

### Windows 0.15 RC 5 的主机状态

[Windows RC 5](https://github.com/CroissanTTs/handy/blob/930edca/docs/release-0.15.0-rc.5.md) 更新了 Android 移动视频刷新，Apple 走 PC 通道。以下命令使用已审阅的固定提交 `930edca`。先按上文准备实验目录和全屏素材。构建 51 的新 `sink` 或 `mobile` 需要重新编译才能读到主机报告。一次只执行一行，测试时不连接真实设备。

```sh
nice -n 19 "$py" -I -B scripts/check-apple-windows.py --rc15 --rc15-5
nice -n 19 "$py" -B "$lab/build.py" sink "$folder"
nice -n 19 "$py" -I -B scripts/check-apple-windows.py --rc15-video "$folder" auto --prepared-motion --rc15-5
```

在无模拟器的回环中，可单独把 `auto` 换成 `office` 或 `video`。移动模拟器请沿用上一节的准备与清理步骤，使用 `--rc15-video-mobile` 和 `--rc15-5`，可追加仅显示的 `view` 对照。比对 RC 4 时只把最后一个参数改为 `--rc15-4`。原有版本和测量窗口保留独立记录。

使用 RC 5 时，`windows-video.jsonl` 的 `host_status` 必须是 Apple 客户端实际收到的某一条完整显示状态。检查编码、原因、整数帧率三项能同时对应到同一会话的主机状态。缺字段或拼接自多条消息时，本轮不记为有效。采样结束时主机还可能有状态正在路上。该值是最后一次读到的主机统计，不能代替稳定窗口内的发送、解码、图层或实显结果。

### Windows 0.15 RC 8 的图层对照

先按上文完成移动查看端的编译、创建和安装。选择一台模拟器，逐行执行，完成后按原步骤清理。以下命令只运行 [RC 8 固定提交](https://github.com/CroissanTTs/handy/tree/50259b0c21196b5fe7254b344d74e54652e29d0b)的回环测试端。文件里只有合成素材和临时身份。旧版移动探针没有 `presentation_layer`，需要重新编译移动端。

```sh
nice -n 19 "$py" -I -B scripts/check-apple-windows.py --rc15-video-mobile "$folder" auto --prepared-motion --rc15-8
nice -n 19 "$py" -I -B scripts/check-apple-windows.py --rc15-video-mobile "$folder" view --prepared-motion --rc15-8
nice -n 19 "$py" -I -B scripts/check-apple-windows.py --rc15-video-mobile "$folder" auto --prepared-motion --weak-link --rc15-8
```

校对输出里的 `revision`、`source_rgb_sha256`、`device_kind`、`host_status` 和 `input`。将首屏时间与第 2 至 18 秒的稳态性能分开报告。实际设备网络接口总下载、屏幕实显和物理输入到反馈仍需单独测量。

给上述 RC 8 的 `auto` 或 `view` 命令追加 `--pc-names`，可将 W-032 的一轮真实协议交换计入同一次合成连接。仅允许经审阅的 RC 6 至 RC 8 移动回环。控制端只用进程内身份，接收端只用临时文件夹。先核对首帧确认，再核对独立名称通道、双方正式名称、共享开关和本机代号隔离。额外 TLS 连接的下行计入同一条模拟链路。失败时整轮报错，旧客户端或缺少对端证据时不能写成通过。

### 区分采样重复、编码输出与写出

在上面的 RC 8 移动模拟器命令追加 `--source-cadence`。仅用于 `--prepared-motion` 加 `auto` 或 `view`，可以同时用 `--pc-names`。此选项只在本次回环内记录 H.264 编码调用并在退出时恢复。没有修改 Windows 的发行代码、采集时机、帧确认或码率。常规测量和附加观测分列。

`cadence` 使用首个媒体分片写出后第 2 到 18 秒的半开区间。先以采集开始时间选样本，再用同一时钟下的写出时间核对窗口两端。数据只含计数。

- `same_tick` 表示读到与上次相同的 60 Hz 时间片。`same_frame_new_tick` 表示时间片已经前进，但往返播放又读到相同的源图。两项都以上一次实际采样为准。`skipped_ticks` 统计相邻采样间越过的时段。
- `repeat_no_write` 和 `changed_no_write` 区分未写出完整画面的采样。加上 `written_captures` 应等于 `captures`。`changed_no_attempt` 是画面变化后既未提交 H.264 编码也未写出画面的次数。
- `encode_attempts` 在 H.264 编码器提交处计数。`encode_failures` 是异常或空输出，`encoded_no_write` 是得到视频单元后没有对应完整视频写出。RGB 转换等编码器调用前的步骤不属于这两项。编码失败、主动略过相同画面和跨窗口写出须分开看。
- `writes` 与 `video_writes` 按采集时间归组，分别统计所有画面和 H.264 画面。跨边界时，`writes + from_before - after_window = sent_in_window`。后者按写出时间统计。一个采样可以对应多条媒体消息。

### 沿同一对画面检查超过 30 毫秒的显示间隔

对 Windows 发送、移动模拟器接收的连续视频，实验结束后在 `presentation_gaps` 中核对 `presentation_layer` 的长间隔。无需新增协议、运行开关或定时采样。沿用 [2, 18) 秒稳定窗口。若显示副本缺失、无法匹配或窗口前缺少基线，指标留空。不要从模型图层或回调次数推算实显。

- `over_30ms` 计严格大于 30 毫秒的间隔，等于完整的 `pairs` 加裁切边界的 `edges`。只有窗口内两次相邻换图都有序号才分析这对画面。首尾被窗口切掉的间隔单列。
- 对每一对画面，按序号查采集开始、完整写出、收齐、解码完成、界面接收、模型图层和显示副本的时间。采集只看有完整画面的写出，未写出的采集另查 `cadence`。按画面的实际顺序数两端之间有多少张，排除只有指针的包。不能把序号差直接当丢帧数。
- `with_intermediate` 统计各阶段存在中间画面的对数。`first_missing` 标出中间画面数首次减少的阶段。若一直相邻，记 `none`。`first_long_adjacent` 标出这两张已经相邻且跨过 30 毫秒的首个阶段。两个统计都按画面对计数。一次 50 毫秒的间隔可以横跨多张按时发送的画面。
- `max_tick_over_30ms` 统计内部至少有一次显示回调间隔也超过 30 毫秒的画面对。`missing_model_pairs` 表示某个端点只在显示副本中观察到，采样时可能恰好错过模型变化。对应模型数值留空，遇到缺失时无法继续判断的阶段记 `unknown`。
- `worst` 只保留最久的完整画面对、各段同一对画面的间隔、中间画面数和最长显示回调间隔。没有完整长间隔就留空。这些时间差用于定位抖动，不能单凭首次变长的位置判定根因，也不包含物理输入、面板扫描或光学测量。

### W-031 的开关对照

`--pc-phase` 专供本机模拟器的 16 帧合成桌面。开关两侧使用同一份[隔离主机](https://github.com/CroissanTTs/handy/blob/cfbee367b9953d2fc1c2904776246363d657d993/tests/pc_display_phase.py)，不要再加 `--rc15-5`。省略 `--pc-phase` 走原路径，发布版不带实验模块。无需桌面授权或真实主机地址。

按上文创建**一台**专用移动模拟器并安装新的 `mobile`。先固定设备、场景、画面设置和合帧逻辑，再为每一轮单独开启进程。准备连续复查时交换开关顺序。前两行是显示与控制，第二对仅显示，第三对将显示与控制改为附加 RTT 180 ms、下行 1800 kbps。仅显示不能发送输入。最后按原步骤释放本次模拟器。

```sh
nice -n 19 "$py" -I -B scripts/check-apple-windows.py --rc15-video-mobile "$folder" auto --prepared-motion --pc-phase off
nice -n 19 "$py" -I -B scripts/check-apple-windows.py --rc15-video-mobile "$folder" auto --prepared-motion --pc-phase on
nice -n 19 "$py" -I -B scripts/check-apple-windows.py --rc15-video-mobile "$folder" view --prepared-motion --pc-phase off
nice -n 19 "$py" -I -B scripts/check-apple-windows.py --rc15-video-mobile "$folder" view --prepared-motion --pc-phase on
nice -n 19 "$py" -I -B scripts/check-apple-windows.py --rc15-video-mobile "$folder" auto --prepared-motion --weak-link --pc-phase off
nice -n 19 "$py" -I -B scripts/check-apple-windows.py --rc15-video-mobile "$folder" auto --prepared-motion --weak-link --pc-phase on
```

关闭时不声明能力、没有刷新提示。开启时只允许已协商的主画面通道携带可选字段。检查 `phase` 下的 `announced`、`received`、`valid` 与 `adjustments`。有效数是落入主机采样条件的提示数，调整数是推迟后续采集的次数。收到过提示仍可能不采纳任何一条。首个 V1、首个 H1、首次观察到的视频图层分别记录。图层计数只说明应用更换了视频画面，不能代替硬件实显和物理回显。

## 用同一台模拟器检查 Windows 接收端

只验证 Windows 时，无需准备合成素材、测量程序或正式配对。需要仓库内已有 Windows 0.15 RC 1 的固定源码 `0fd6eac` 和回环测试依赖。下例用 `--rc15-mobile`，还会核对独立控制通道的重连。换成 `--rc14-mobile` 则检查 0.14 RC 1 的 `ef2c237`。先确认没有其他模拟器、构建和测试正在运行。每条完成后再运行下一条。若中间步骤失败，仍用同一目录和机型执行最后一条，释放本次虚拟设备。

```sh
py=.venv/apple/bin/python
lab=scripts/mobile-lab
folder=$(nice -n 15 "$py" -B "$lab/build.py" new)
nice -n 15 "$py" -B "$lab/run.py" "$folder" pad new
nice -n 15 "$py" -B scripts/check-apple-windows.py --rc15-mobile "$folder"
nice -n 15 "$py" -B "$lab/run.py" "$folder" pad dispose
```

将上面两处 `pad` 同时替换为 `phone` 可复测 iPhone。脚本核对本次记录、设备名称、机型、运行时和唯一活动设备，并通过标识选择这一台模拟器。测试覆盖不配对的握手检查、仅显示、显示与控制、只切断画面、只切断输入和合成文件传输。两次断线都在合成键鼠按住时触发，核对重新鉴权、旧按键释放、继续前不发输入和新会话的流量设置。Swift 客户端运行在模拟器内，Windows 接收逻辑在 Mac 上用 Python 加载，只在回环地址接受连接。不能据此判断实际 Windows 桌面、局域网、真实权限或 Android 同时控制已经通过。

测试结束后，按[本机构建清理步骤](../../docs/apple-prototype.md#清理本机构建)预览 `.tmp/RecoveryTests-*` 下的 Xcode 缓存。只清理工作区与当前项目匹配的可再生产物。

生产包最低系统为 15.0。独立性能探针需调用系统的窗口旋转接口，依然用 iOS 16 模拟器 SDK 部署目标和 iOS 26.5 运行时。正式设备包的系统兼容性请用 [设备构建检查](../../docs/apple-prototype.md) 单列。

## 不开模拟器核对 Windows 局部视频

使用前述 Apple 开发环境、PyAV 和本地已有的 [Windows 0.14 RC 1 源码对象](https://github.com/CroissanTTs/handy/tree/ef2c237)。在仓库根目录单独执行 `nice -n 15 .venv/apple/bin/python -B scripts/mobile-lab/region.py`。不需要 Xcode 设备、网络或系统授权。

- 生成过程复用 [Windows 探针](https://github.com/CroissanTTs/handy/blob/1de03b6/tests/pc_region_probe.py) 的固定时刻和种子。在私有临时目录只读取固定提交中的素材、图块、策略、预算与 AVC 模块。为控制本机负载，把该副本的颜色转换和编码限制为一个工作线程。记录编码字节摘要、字体、Pillow、PyAV 与底图摘要。结束时清理临时目录。
- 在临时 Swift 副本中追加同文件测试，读取缓存和画布状态。实验解码器直接使用 Windows 编码的完整 H3、V2、F 包，不重写版本、区域、尺寸和载荷。未开启局部模式的解码器须拒绝固定场景的 9 份局部头。另验证拖动、右下角、窗外单像素编辑和合并范围超过半屏的回退，分别拒绝 9 和 6 份未协商的局部头。
- 输出的 `H3` 每行和 `V2` 依次为原始素材框外、实际声明区外、假设发送端另提供精确边界时素材框外的 RGB 不一致像素数。右侧和下侧边界不含。精确边界取自编码前的实际变化并集。每份画面还要检查素材框内确实有变化，防止完全没贴图却得到窗外全对。最后核对 `repaired_errors` 覆盖整张画面。不同平台即使像素计数相同，颜色误差也可能不同。

## 局部视频的本机加密对照

只使用 Mac 回环。用新的私有目录逐条运行，等前一项退出后再开始下一项。这里使用 `assets`，与本轮的合成样本一致。无需模拟器或屏幕权限。初版代码和原始整帧对照见 [b0bd158](https://github.com/CroissanTTs/handy/tree/b0bd158/scripts/mobile-lab)，填充实验见 [53caadf](https://github.com/CroissanTTs/handy/tree/53caadf/scripts/mobile-lab)。各版本使用独立目录。

```sh
py=.venv/apple/bin/python
lab=scripts/mobile-lab
folder="$(nice -n 15 "$py" -B "$lab/build.py" new)"
nice -n 15 "$py" -B "$lab/build.py" assets "$folder"
nice -n 15 "$py" -B "$lab/build.py" mac "$folder"
nice -n 15 "$py" -B "$lab/build.py" sink "$folder"
nice -n 15 "$py" -B "$lab/build.py" region-host "$folder"
nice -n 15 "$py" -B "$lab/build.py" region-sink "$folder"
nice -n 15 "$py" -B "$lab/clock_loop.py" "$folder" window --regions off
nice -n 15 "$py" -B "$lab/clock_loop.py" "$folder" window --regions host
nice -n 15 "$py" -B "$lab/clock_loop.py" "$folder" window --regions sink
nice -n 15 "$py" -B "$lab/clock_loop.py" "$folder" window --regions both
nice -n 15 "$py" -B "$lab/clock_loop.py" "$folder" window --regions both --view
nice -n 15 "$py" -B "$lab/clock_loop.py" "$folder" weak --regions off
nice -n 15 "$py" -B "$lab/clock_loop.py" "$folder" weak --regions both
```

- 仅 `region-host`、`region-sink` 使用 `HANDY_REGION_LAB`。额外的 TLS 协商限定于本机回环、已绑定指纹的主画面。主机核对分路身份和首次配置的 `dict-v1`。只选 `host` 或 `sink` 时，对面没有实验标志，应只看到 H1、V1 和 F。首次配对与独立输入不提议局部协议。只看画面时，客户端尝试发送文字，主机必须收到零次。
- 每次只连一个合成接收端。结果追加在私有目录的 `clock.jsonl`。每个场景按首个画面包写完后第 9–15 秒单独统计发送、解码、ACK 和流量。H1、H3、V1、V2 计数覆盖整个会话，`video` 只统计取样窗内 H 包。界面未参与，不能换算应用绘制或实显。普通和受限场景的播放时间、链路和预算见[对照结果](../../docs/apple-mobile-acceptance.md#局部视频的加密回环)。
- 播放前、播放中和停播后各保留一张合成图的内存引用，连接结束后再数 RGB 差异。播放中的样本必须对应取样窗内同一序号的 H 帧。先检查素材内有变化，再分别检查 640 × 360 素材和 704 × 448 对齐区之外的像素。单次采样不能代表每帧。原图、身份、时间轨迹、地址和原始会话文件不进入仓库。

### 单独核对素材内部画质

在填充实验目录继续逐条运行。每次只使用一套编码器和解码器。取相同的 209 个视频相位。两组都按 1920 × 1080 编解码，`full` 保留完整桌面，`plain` 在视频编码输入缓冲区将对齐区外清零，原始桌面和修复依据不变。只比较原始视频框内的 RGB。整段采样给出平均绝对误差、最差单帧的平均绝对误差和峰值信噪比。关键帧和总字节数均为 Annex B 正文，不含包头或加密开销。这项离线实验没有网络限速或 ACK。

```sh
nice -n 15 "$py" -B "$lab/build.py" quality "$folder"
nice -n 15 "$folder/quality" "$folder" full 1024
nice -n 15 "$folder/quality" "$folder" plain 1024
nice -n 15 "$folder/quality" "$folder" plain 4096
nice -n 15 "$folder/quality" "$folder" full 4096
```

## 链路与取样

- iPad 首次用普通窗口请求旋转未成功。此脚本在独立模拟器包声明全屏，要求同一会话内量到前后两种实际可用尺寸，不能代表生产包的 iPad 多任务模式。该声明不会写入产品工程。
- 两个监听器只绑定 IPv4 回环和系统分配的临时端口。每次重建 Mac 临时身份、客户端内存身份与偏好。只对合成接收端的首个请求核对同轮安全码摘要，客户端还验证本轮叶证书指纹。正式应用的设备库和批准流程保持不变。
- Mac 使用 `MacReceiver`，采集回调生成 1920 × 1080 测试图，输入回调只识别预期文本和色块按键。移动端使用 `Remote`、`PCConnection`、`Desktop` 和原有解码显示路径，替换启动入口和身份存储。输入直接送入应用模型，不含手指命中、系统输入法或真实应用响应。探针按一处固定像素取样，只在合成窗口中作颜色判定。
- 两条 TLS 流按方向共用模拟链路，双向各加半个 RTT。下行每次最多 1440 字节，流量含 TLS，不含 IP 和 TCP 头。常规为 4 ms、10 Mbps，媒体上限 4096 kbps。弱网为 180 ms、1.6 Mbps，媒体上限 1024 kbps。策略选自动，按 30 Hz 时间轴取最新场景。Mac、模拟器和转发器共用同一台机器的单调时钟。
- 参考 [Windows 模拟器方法](https://github.com/CroissanTTs/handy/blob/0b9e163/tests/office_emulator_benchmark.py) 和 [素材发生器](https://github.com/CroissanTTs/handy/blob/0b9e163/tests/office_workload_benchmark.py)。字体由 Pillow 本地选择，素材相近，未做跨机器逐字节对齐。使用固定不可见指针。保留输入通道，移动端确认可操作后发送一次合成中文。
- `link` 验证核对、首帧、竖转横、色块、主动断掉两条流、静帧和缩放保留、等待期间禁止输入、收到新画面后自动恢复控制、旧输入失效及第二次中文和色块回显。每个阶段均有截止时间，断开后不得再次申请配对。
- 统计窗以首个媒体包写完为零点，含起点不含终点。`coding` 取 2–65 秒，并保留 `motion30` 的 2–18 秒。`echo` 取 2–40 秒，81 对交替左右键在发送后等到指定颜色再继续。`window` 和 `weak` 在第 8 至 15 秒播放 640 × 360 视频，取 9–15 秒。`full` 保留构建 39 使用的 2–18 秒，另用 `full8` 记录[Windows 0.14 RC 1 明确的 2–10 秒](https://github.com/CroissanTTs/handy/blob/1de03b6/docs/collaboration/windows-ui-014.md#加密链路实测)。此处持续播放全屏视频，没有验证 Windows 的后续场景切换。视频窗口是源素材区域，Apple 没有宣告 Android 区域视频能力。
- `initial_ms` 从确认指纹开始到首张画面进入主线程。`pair_to_first_ms` 另含本轮合成配对。`pixels_s` 仅计有像素的 F、V、H 消息，排除只有光标的 24 字节包。`accepted_s` 是进入界面回调的更新数。`ack_s` 为主机收到的有效确认。三个事件各按自己的时间落窗。
- `media_kB_s` 为媒体包，`down_kB_s` 和 `up_kB_s` 为转发的 TLS 字节，每 kB 按 1000 字节。`synthetic_ms` 为合成图生成，`encode_ms` 含差分策略，`decode_ms` 为解码，`to_ui_ms` 为解码后至主线程，`ack_ms` 含传输和查看器处理。这些数组依次列中位数和 95 分位。分位数采用最近秩。
- `echo60` 保留 `echo` 的 81 对交替左右键和 41 秒时长，改用 60 Hz 合成桌面和 60 Hz 主机上限。画面持续变化，不代表静止节流。额外记录应用开始提交输入到本机测试主机处理完对应抬键的 `input_host_ms`，列出中位数、P95 和最大值。逐一核对主机收到的顺序和颜色到达时间，仅输出汇总。
- `arrive_ms` 是操作开始到界面回调收到目标色，`echo_ms` 是到应用窗口取样命中，两者额外列最大值。窗口取样会引入开销和轮询误差，不能等同物理屏幕刷新、手指到屏幕延迟或 Android 自然绘制回调。
- [构建 40 汇总](../../docs/benchmarks/apple-mobile-40.json)里的 `source_rgb_sha256` 只含合成原图摘要。`coding_static`、`window_static`、`window_outside` 分别取 `scene.json` 的 `static`、`windowStatic`、`outside`。先对照 Pillow 版本、字体和三个摘要，再比较不同主机。摘要一致仍不保证动效时刻和渲染耗时相同。
- `static_exact` 取结束时的已解码 RGB 画布，排除顶部 68 行和第 544 至 607 行，以 SHA-256 核对 1,820,160 个像素。持续输入期间和视频停止后分别判断。结果为 false 仍保留以便定位，脚本成功退出只说明取样有效。
- `playing_outside_exact` 另取首张画面约 12 秒后收到的一张解码画布。用帧序号回查主机，必须是第 9–15 秒内已成功发送的 H.264 帧。只排除从 (853, 360) 开始的 640 × 360 小窗，比较窗外全部 1,843,200 个 RGB 像素。取样结束后才计算摘要。单帧相等也不能证明整段保持一致，未检查区域透明度、真机温升或实际网络吞吐。

## 同一次操作的视频反馈分段

在空闲 Mac 上运行。使用已审阅的 Windows 控制端进程、单工作线程编解码器和 Swift Release 测试。每次只运行一条。均为本机隔离的合成会话。

```sh
nice -n 19 .venv/apple/bin/python -B -m pytest -q -p no:cacheprovider scripts/test_apple_video_trace.py
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-28 --sessions-only motion --release-motion
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-28 --sessions-only video --release-motion
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-25 --sessions-only video --release-motion
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-24 --sessions-only video --release-motion
```

只有这两种 `--release-motion` 回环会给 Swift 测试打开 `HANDY_VIDEO_TIMING`。采集合成图时绑定当前输入标记。提交网络写入之前，按实际发送帧号记录该图的生成时刻、提交时刻和应用层媒体字节。测量窗结束后才在私有临时目录写入这些数字。普通 App 不编译这段回调。

`motion` 沿用本机回环，不施加视频场景的链路限制。桌面切换从按下 Control 开始计时，第二个按键触发画面。滚动从第二个滚轮事件开始计时。合成源按经过的时间推进 24 步，允许跳过过时内容，仍须到达最后一步。`trace24` 用画内步号与媒体序号核对三段记录。

- `not_sampled` 为源没有采到的步号，`not_submitted` 为采到却没有提交的步号，`not_taken` 为已提交但查看端没取到的步号。一个步号只归类一次。重复取样另记为 `repeats`。
- `first_ms` 计算输入到取到第一张变化画面的时间，`first_*` 列出该次输入的分段和包大小。`max_read_gap_ms` 与 `max_read_at` 给出相邻源采样的最长间隔和对应步号。
- `gap_ms` 是连续两张不同画面在接收队列中被取出的最长间隔。它等于这两张图的采样间隔 `sample_gap_ms` 加后一张交付时间 `after_ms` 再减前一张交付时间 `before_ms`。`between_ms` 从前一张提交算到后一张采样，可能包含未交付的中间采样、限速、排队和线程唤醒。这里不测显示器。

`video` 仍要求全部 71 次输入分别取到反馈。本机两个进程共享单调时钟。Python 先验证 `perf_counter_ns` 能包围同一时刻的 `CLOCK_UPTIME_RAW`，再以标记和取到的实际序号联结两端。禁止跨机器按绝对时钟相减。漏掉任一标记、序号不符或时刻倒置都会失败。主指标保持从发送操作到取出相同标记画面的 P95。每个输入只选第一次取到的匹配帧。

- `median` 和 `p95` 分别统计每列。每列 P95 可能来自不同操作。要看排在反馈 P95 的**同一次**操作，读 `tail`。共 71 个，按反馈升序取第 68 个。时间均为毫秒。
- `input` 从控制端发出到主机内存输入回调。`sample` 从该回调到目标帧开始生成。`draw` 是合成画面生成。`encode` 从生成后到提交前，包括差分、编码、封包和任务调度。`link` 从提交前到接收端收齐并准备入队，包括本机 I/O、模拟限速和传播。`viewer` 从收齐到取帧。以上六段可在同一行内相加，存在舍入误差。
- `decode` 是 `viewer` 中较宽的解码路径。RC 25 的 `pyav` 和 `rgb` 是其内部子区间。未观测到时不输出。`bytes` 是该帧写出前的媒体字节。`prior` 是同标记下已提交的更早帧数。
- `sample` 分成上一帧仍未提交的 `busy` 和其余等待 `room`。这部分仍可能包括字节预算、写入屏障或等新像素，不能全部消除。模型 `no_wait` 逐次减去整个 `sample`，`serial` 逐次只减 `room`，再重新排序。两者均假设其他时段不变。`over` 是模型中仍达到或超过 30 毫秒的个数。模型用于筛查瓶颈，不构成优化后的实测。

这里没有物理屏幕或操作系统重绘，合成画面在取样时现场生成。优先观察真实的显示回调和已经付清预算的时间窗。不可通过强行提前采集、放宽流量或确认约束来改善回环分数。

### 独立发布的 60 Hz 合成画面

```sh
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-29 --sessions-only video --release-motion --display-clock
```

普通 `video` 每次取图都立即生成下一步。加上 `--display-clock` 后，测试主机用另一个定时器每 16.67 毫秒发布画面编号和当前合成输入计数，只保留最新一张可取的图。未取走时只更换编号，按需绘制像素。屏幕刷新与采样进度独立，两者都在主线程运行，因此本机调度和绘制仍可能推迟回调。没有真实捕获、系统重绘或面板扫描。

保留 16 秒窗口、71 次输入和原来的带宽。每次输入在原定时刻上加上 31 步循环偏移，最大为 30/31 帧，避免 225 毫秒刚好落在 13.5 个显示周期上。不要把两种输入分布直接当成优化前后对照。

- `surface` 从主机应用输入到首次发布相应标记。再过 `pickup` 才取到接收端看到的那一帧。两项之和为 `sample`。新图覆盖旧图时，`age` 只从最新发布算起。
- `clock` 按接收端实际消费的序号回查全部源帧。`distinct` 去掉重复取到的源编号，`skipped` 是首尾之间跳过的源编号数。源编号不同仍不能证明屏幕实际显示过这些像素。
- `advance` 最多扣去新图已经可用、前帧编码已提交之后的空档。`fresh_p95` 逐个匹配输入扣除该值后排序。与 `serial_p95` 一样，这是保留其余阶段耗时的假设，不是实测优化。
- `host` 在首次取到第 1 和第 71 个标记时读两次发送进程计数。分母是两次读取之间接收端取到的不同源编号数，含起点、不含终点。CPU、进程能量和指令数含测试绘制。能量或性能核占比缺失时记为 `unavailable`。这不包含整机和面板功耗。

`--display-clock` 默认将每次新画面通知交给采样器。加 `--timer-only` 时保留同一个画面源和闲置唤醒，关闭按画面到达时刻校准的路径。合成程序单独读取这个参数，正式应用没有实验开关。可在预热的第 60 次发布后把画面发布时刻偏移一次。三档 `--source-age-ms` 可选 3、8、13，不能用于真实设备或其他测试。

```sh
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-29 --sessions-only video --release-motion --display-clock --source-age-ms 8 --timer-only
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-29 --sessions-only video --release-motion --display-clock --source-age-ms 8
```

复测时逐条运行，两两交替。两种方式均让最初三次发布使用旧节奏，`warm_age_ms` 是这三张画面实际取用时间减去各自发布时间的中位数。少于两张则检查失败。比较时核对实际起始差距，不能仅按参数认定条件相同。测量期不再移动画面源的时钟。

## Mac 控制端的画面和光标

只在空闲 Mac 上顺序执行。需要 macOS 14 或更高版本及 Xcode。第一项单独检查几何、可见性、切机、断开、缩放后的光标和画面像素。第二组用发布优化参数编译一次，在隐藏窗口中对照 33e5be6 的 SwiftUI 绘制和当前 Mac 绘制。没有真实采集、解码、远程输入、剪贴板、网络或模拟器。

```sh
nice -n 19 bash scripts/check-mac-entry.sh --frames
lab="$(python3 -IB scripts/mobile-lab/build.py new)"
nice -n 19 python3 -IB scripts/mobile-lab/build.py viewer "$lab"
nice -n 19 "$lab/viewer" move ABBA
nice -n 19 "$lab/viewer" still BAAB
nice -n 19 "$lab/viewer" move BAAB
nice -n 19 "$lab/viewer" still ABBA
```

A 用 SwiftUI 重新建立图像与指针。B 从当前工作区复制帧发布器和桌面视图，只在临时副本里加 `body` 计数。每轮预热 15 帧后，四张 1920 × 1080 合成图按 60 Hz 轮流投给 960 × 640 点的隐藏窗口，共 240 帧。两种场景始终显示光标，`move` 每帧水平移动一个源像素，`still` 固定在同一位置。B 结束时还检查最后一张图和光标位置。热状态达到 serious 时退出并返回 75。

`bodies` 是此次窗口内 SwiftUI 桌面视图主体的执行次数。B 收到的图层更新独立于该计数。`missed` 表示提交和布局返回时已超过当前发布周期末端的次数，非零时单列该轮。`cpu_ms`、`instructions_k`、`energy_mJ` 是本进程每次投递的 CPU 毫秒、千条指令与能量计数毫焦。`p_cycles` 是性能核周期占比。能量计数不可用时应略去该列。隐藏窗口不能测出实际面板刷新率、系统合成开销或整机能耗。

## 解码后转色与首次绘制

使用 [Apple 88 对照记录](../../docs/collaboration/handy-frame-efficiency.md#转色和首次绘制分别计时)的两种 1080p 合成画面。需要 macOS 14 或更高版本、Xcode、可用的硬件 H.264 编解码器及项目的 Python 环境。所有画面和压缩字节都在临时目录生成。每种画面只生成一次，后续调用复用同一份数据。命令会显示压缩文件的 SHA-256 摘要，确保在同一批数据上比较。重新生成时码流可能改变。遇到温度过高、缺失硬件或格式不符合预期会退出。

```sh
py=.venv/apple/bin/python
build=scripts/mobile-lab/build.py
folder="$(nice -n 19 "$py" -B "$build" new)"
nice -n 19 "$py" -B "$build" portable "$folder"
nice -n 19 "$py" -B "$build" color "$folder"
nice -n 19 "$folder/color" full60 prepare
nice -n 19 "$folder/color" full60 check serial
nice -n 19 "$folder/color" full60 quality reference
nice -n 19 "$folder/color" full60 quality native
nice -n 19 "$folder/color" full60 image reference
nice -n 19 "$folder/color" full60 image native
nice -n 19 "$folder/color" full60 draw reference
nice -n 19 "$folder/color" full60 draw native
```

| 参数 | 用途 |
| --- | --- |
| `full60` / `drag60` | 全屏视频或拖动窗口。每个场景先执行一次 `prepare`。文件已存在时拒绝覆盖。 |
| `check serial` | 逐像素核对 252 张图与当前转色的 RGB 是否一致，不比较填充字节。 |
| `quality` | 单独比较前 240 张图和原图。输出采样 RGB 摘要、整体与高反差区域的 PSNR，以及任一通道误差超过 14 的样本数。 |
| `image` / `draw` | 解码到图像返回或再绘入同尺寸 BGRA 位图。预热 12 帧，后续 240 帧以 60 Hz 顺序送入，保留最后两张。 |
| `reference` / `serial` | 现有 vImage 处理或仅关闭 vImage 转色内部分块。 |
| `native` / `transfer` / `direct` | 解码器输出 BGRA、从 NV12 转到 BGRA 池、直接从 NV12 创建图像。 |

每轮只运行一个进程。正式比较先正序再倒序，换场景时对调首轮顺序。关闭分块单独使用 reference、serial、serial、reference 的顺序复核。计时排除合成画面、准备压缩数据、解析与质量检查。只在退出码为零且相同场景的输入摘要一致时比较数据。`late` 计入调度迟到，表示晚于预定 16.67 ms 周期末端的次数。`conversion_ms` 仅记录解码返回后到取得图像的耗时，申请 BGRA 时有些工作已发生在解码器内。进程能耗和 CPU 时间按解码帧数归一。首次位图绘制无法覆盖 Core Animation、面板或整机能耗。

## 按需转色与接收进程开销

在 Mac 项目根目录运行。仅使用合成视频、内存中的临时身份和回环，不启动模拟器。在同一份临时二进制里控制变量，按 A、B、B、A 顺序逐条执行，持续高负载时先停止。A 只关闭延后转色，不改变刷新上限或编码器。参数 `--eager-rgb` 只在本实验的 30 帧控制端路径生效，不进入发布包。

```sh
py=.venv/apple/bin/python
lab=scripts/mobile-lab
folder="$(nice -n 19 "$py" -B "$lab/build.py" new)"
nice -n 19 "$py" -B "$lab/build.py" portable "$folder"
nice -n 19 "$py" -B "$lab/build.py" trial60 "$folder"
nice -n 19 "$py" -B "$lab/build.py" sink "$folder"
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" full60 --controller-refresh 30 --eager-rgb
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" full60 --controller-refresh 30
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" full60 --controller-refresh 30
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" full60 --controller-refresh 30 --eager-rgb
```

- `avc.frames` 是第 2 至 18 秒在接收端完成原生解码的 H 帧。存在推迟时，`deferred` 表示当时只保留原生表面，`avoided` 是其中未执行转色的数量，`converted` 是全部实际转色数量。三列旧数据为帧号、VideoToolbox 解码调用耗时和转色耗时。推迟的帧有第四列记录转色完成时刻，零表示被替换。接收回调对应的帧必须已转换。推迟的转色包含在交接时间内，不能再计入同步解码时间。转色均值只使用实际转换的样本。
- `newer_decode_lead_ms` 在每次交付序号 N 时对照 N+1 完成解码的时刻。若后者更早，记录次数、领先超过 4 ms 的次数与最大差值。它能发现交付间隔稳定但画面滞后一帧的情况。解码完成时转色可能尚未执行，不能把计数直接当成屏幕丢帧。
- `receiver_usage` 只在第一帧回调后满 2 秒和 18 秒的首次回调各读取一次接收进程自身的计数，按这两次之间实际回调数归一化。与主机首包起算的窗口有边界差异，另记时长和回调数。CPU 时间为进程用户态与内核态合计。能量采用 `RUSAGE_INFO_V6` 的 `ri_energy_nj` 差值，无法读取或不增长时省略。只用同档、相同场景与接近的 CPU 调度分布比较，不外推整机或移动设备功耗。
- 使用 `--controller-refresh auto` 或 `--controller-refresh 60` 做回归。两种模式不应出现推迟转色。可把 `full60` 换成 `drag60` 或 `scroll60`。结果保留在本轮私有目录的 `clock.jsonl`，详见[实测与限制](../../docs/collaboration/handy-frame-efficiency.md)。

## 采集行宽与发送进程开销

Mac 上的 `surface` 用合成图生成固定的 BGRA 表面，运行同一个编码器，切换是否提供采集行宽。逐项执行，复用已生成的 `portable` 目录可跳过前两步。无需屏幕录制、联网、模拟器或真实设备。下方用滚动举例。

```sh
folder=$(nice -n 19 .venv/apple/bin/python -B scripts/mobile-lab/build.py new)
nice -n 19 .venv/apple/bin/python -B scripts/mobile-lab/build.py portable "$folder"
nice -n 19 .venv/apple/bin/python -B scripts/mobile-lab/build.py surface "$folder"
nice -n 19 "$folder/surface" "$folder" scroll60 1663 1080
```

- 场景还可以用 `drag60`、`full60`。宽 1280–1920，高 720–1080，取中心矩形原始像素。1920 × 1080 是两种输入都能使用紧密排列行的对照。先检查 `pitch` 是否大于 `width × 4`。
- 依次输出四行 JSON，`stride` 为关、开、开、关。每行先预热 12 帧，记录随后 120 个采样点的进程 CPU 时间、指令数、能耗和性能核周期占比。P50 和 P95 只覆盖编码调用。遇到系统严重热压力时停止。
- 预先核对未压缩画面。在计量结束后逐帧解码，连预热一起核对 `decoded`、`pixels` 和 `wire_bytes_including_warmup`。硬件视频可能仅 `stream` 不同。比较同一程序中的两种行宽路径，后续编码策略变化需要另行比较。详见[测量及局限](../../docs/collaboration/handy-frame-efficiency.md#apple-86-的采集行宽)。

## 在同一滚动编码器内比较 Swift 和 Rust

这组对照只在 Mac 上运行，使用上节的合成素材和普通 `surface`。可选工具 `surface-rust` 另需本机的 `rustc`。应用和普通测量程序不依赖它。试验用 Rust 1.100.1，同一时间只编译或测量一项。先确认 [1,568 组扫描样例](../column-study/compare.py)通过，再编译可选工具。

```sh
py=.venv/apple/bin/python
lab=scripts/mobile-lab
nice -n 19 "$py" -B scripts/column-study/compare.py verify --rust
nice -n 19 "$py" -B "$lab/build.py" surface-rust "$folder"
```

下面以 1920 × 1080 为例。逐条执行，通过退出码确认每次都成功后再继续。其他四种尺寸为 1280 × 720、1366 × 768、1512 × 982、1663 × 1080。要复现[五个尺寸的汇总](../../docs/collaboration/handy-frame-efficiency.md#在完整滚动编码里替换列扫描)，每批遍历一次全部尺寸。第 1、3 批按照宽度递增，第 2、4 批递减。

```sh
w=1920
h=1080
out="$folder/columns-${w}x${h}"
nice -n 19 "$folder/surface" "$folder" scroll60 "$w" "$h" --compare-scan > "$out-reference"
nice -n 19 "$folder/surface-rust" "$folder" scroll60 "$w" "$h" --compare-language > "$out-1"
nice -n 19 "$folder/surface-rust" "$folder" scroll60 "$w" "$h" --compare-language-baab > "$out-2"
nice -n 19 "$folder/surface-rust" "$folder" scroll60 "$w" "$h" --compare-language-baab > "$out-3"
nice -n 19 "$folder/surface-rust" "$folder" scroll60 "$w" "$h" --compare-language > "$out-4"
nice -n 19 "$py" -B "$lab/column_result.py" "$out-reference" "$out-1" "$out-2" "$out-3" "$out-4"
```

- A 使用现有 Swift 列扫描，B 同步借用两块位图，按各自的行距调用 `rust_single_rows`。默认顺序为 ABBA，另一个选项为 BAAB。两者都在每次扫描入口读取一次开关、记一次调用。原生画面、线程、偏移量判定、残余修复与编码不变。两端不会重新分配跨语言图像。
- `column_calls` 只计 120 次正式取样。部分画面需要按新边界再查一次。汇总前要求各轮调用数相同、路径没有混用、位移复核次数与参考相同。对照 132 帧的逐包内容和解码像素摘要，并检查输出总字节数。
- 汇总的 `rust_change_pct` 使用各语言八轮均值计算，正数表示 Rust 数值更高。`batch_change_pct` 分四批列出变化。应检查顺序、性能核周期占比和方向是否一致。计时仅覆盖离线合成编码，不能替代实际会话的输入响应或整机功耗。

Mac 91 的[复测](../../docs/collaboration/handy-frame-efficiency.md#mac-91-再测三种输出尺寸)采用上面的顺序，三组 `w h` 分别为 `1384 900`、`1661 1080`、`1920 1080`。列比较传入当前画面和参考画面的独立行距。比较时从每行起点读取有效像素，不把编码器补边或行尾填充当成画面。实验不会向产品链接 Rust 代码。

## 相同画面再次取样

沿用前面的 `surface` 构建和合成素材。检查新的一张图与已发送像素完全相同、采集源随后继续提供这张新图的情况。普通连续滚动另用 `--compare-offset` 与 `--compare-canvas`，将两种负载分开记录。

```sh
nice -n 19 "$folder/surface" "$folder" scroll60 1366 768 --compare-repeat
nice -n 19 "$folder/surface" "$folder" scroll60 1440 900 --compare-repeat
nice -n 19 "$folder/surface" "$folder" scroll60 1920 1080 --compare-repeat
```

每轮 12 次预热与 120 次计量，使用模拟的取样时刻。每四次依次给出变化画面、像素相同的新对象、沿用该对象两次。A 保持上次发送时的对象标识，B 在比较整张图一致后更新弱引用。每个尺寸按 A、B、B、A 执行。除首次预览，只有每四次中的第一张能发出图块更新。其余三次均须无包。验证含预热的 33 张画面逐一可解码，码流和绘制后的像素摘要逐轮相同。`scroll` 和 `lossless_updates` 分别记录正式段内复制滚动与完整无损更新次数，两项相加应为 30。`lossless_bytes` 只计这类完整无损更新的字节数。未修复的预览图块需要重新发送，不以复制次数代替画质检查。

## 写入画布前确认重复采集

沿用[采集行宽](#采集行宽与发送进程开销)一节的 `folder` 和 `surface`。A 保留相同对象的复用，每张新采集图都先写入画布再检查变化。B 在确认过重复画面后，最多尝试两张新图。未发现重复时不额外读取图像。测试开关只阻止 A 打开这个窗口。两边使用同样的桌面、光标、位移检查和压缩器。

```sh
nice -n 19 "$folder/surface" "$folder" scroll60 1920 1080 --compare-write
nice -n 19 "$folder/surface" "$folder" scroll60 1920 1080 --compare-write --reverse
nice -n 19 "$folder/surface" "$folder" scroll60 1366 768 --compare-blink
nice -n 19 "$folder/surface" "$folder" scroll60 1366 768 --compare-edge
nice -n 19 "$folder/surface" "$folder" scroll60 1920 1080 --compare-motion
nice -n 19 "$folder/surface" "$folder" drag60 1920 1080 --compare-motion
nice -n 19 "$folder/surface" "$folder" full60 1920 1080 --compare-motion
```

每组先跑 ABBA，再加 `--reverse` 跑 BAAB。批量复查时将第二批的场景和尺寸顺序也反过来。先核对每行 `force_write`、`skipped_writes` 与 `unchanged`。前两项指强制写入和实际省掉的画布写入数，后一项是没有输出的次数。每轮预热 12 次、计量 120 次。取样使用合成时钟。

- `--compare-write` 每四次给一张变化画面、一张内容相同的新采集图、两次相同对象。B 应省掉 30 次写入，A 和 B 都有 90 次不发包。较早的 `--compare-repeat` 仍仅检查同一对象复用，双方都关闭写入前核对。
- `--compare-blink` 每两个相位改变最右下的一个像素，往返经过 16 个相位。计量段有 56 次单点变化和 64 次重复。每次变化都要有无损补丁，重复时允许发送 `repair_packets` 记录的修复包。B 应省掉 64 次写入。内容相同仍要完成旧 JPEG 的无损修复。
- `--compare-edge` 每个相位改变最右下像素。它与持续滚动、拖窗和视频的 `--compare-motion` 都不得跳过写入。检查码流摘要和解码像素。只有硬件视频允许码流变化，解码像素仍要相同。
- [进程能耗、各尺寸结果和限制](../../docs/collaboration/handy-frame-efficiency.md#在写入画布前核对原生画面)。普通运行无需 Rust、屏幕录制或联网。

手动复核两批次时可以保存标准输出交给 [write_result.py](write_result.py)。在仓库根目录用同一份已经准备好的 `surface` 串行运行。下例只需代替上面同一尺寸的两条 `--compare-write` 命令。

```sh
nice -n 19 "$folder/surface" "$folder" scroll60 1920 1080 --compare-write > "$folder/write-abba.jsonl"
nice -n 19 "$folder/surface" "$folder" scroll60 1920 1080 --compare-write --reverse > "$folder/write-baab.jsonl"
nice -n 19 python3 -B scripts/mobile-lab/write_result.py write "$folder/write-abba.jsonl" "$folder/write-baab.jsonl"
```

首个参数用 `write`、`blink`、`edge` 或 `--compare-motion` 对应的 `scroll60`、`drag60`、`full60`。每次只比较同尺寸、同场景的两批。工具检查试验次序、行宽、计数、总字节与解码摘要。拖窗和全屏视频允许同字节数下的硬件码流差异。若字节数或解码画面有差异，应单独评估码率和画质。重复画面有 30 次有效变化，允许其中一部分用无损图块表示。例如 1440 × 900 使用 26 次滚动加 4 次无损更新。`change_pct` 表示 B 相对 A 的变化，`batch_change_pct` 保留两批各自的结果，包括变化方向相反的情况。

## 比较 Mac 视频的两种输入

用[行宽试验](#采集行宽与发送进程开销)准备的 `folder`、`surface` 和同一份素材。只用生成的图像，不访问桌面。需要 macOS 14 及硬件 H.264。以下命令串行执行。

```sh
nice -n 19 "$folder/surface" "$folder" full60 1920 1080 --compare-capture > "$folder/pixels-abba.jsonl"
nice -n 19 "$folder/surface" "$folder" full60 1920 1080 --compare-capture --reverse > "$folder/pixels-baab.jsonl"
nice -n 19 .venv/apple/bin/python -B scripts/mobile-lab/write_result.py capture-full60 "$folder/pixels-abba.jsonl" "$folder/pixels-baab.jsonl"
```

两边使用同样的 16 个不透明 sRGB 缓冲区和相同的硬件编码参数。A 在临时编译副本中只关闭直接提交，仍绘入编码池。B 按产品条件判断是否直接提交。只接受偶数尺寸、紧凑行宽和每轮 120 个计量视频帧。在 12 帧预热之后，A 的 `pooled` 和 B 的 `captured` 都必须为 120。分别核对源像素与附件未改变、132 张解码图摘要一致、总字节相同。硬件压缩字节的摘要允许不同。再倒序运行 BAAB、ABBA，汇总前跨四批核对尺寸、行宽、场景、解码摘要和字节数。

把尺寸改为 1280 × 720 可测试像素下限。把场景和报告参数改成 `drag60` 和 `capture-drag60` 可测试自动档的拖动。普通无标记输入仍用上一节的 `--compare-motion`，不要把无标记组当成直接提交组。

### 有行尾填充的画面

保留原来的宽高、缓冲区行距和 H.264 可见矩形。下面的 A 先绘到单独画布再复制，B 直接写到编码池。两组都没有透明度标记。测试调用只在临时编译副本中切换，首帧和协议不变。

```sh
nice -n 19 "$folder/surface" "$folder" full60 1661 1080 --compare-pool > "$folder/pool-abba.jsonl"
nice -n 19 "$folder/surface" "$folder" full60 1661 1080 --compare-pool --reverse > "$folder/pool-baab.jsonl"
nice -n 19 .venv/apple/bin/python -B scripts/mobile-lab/write_result.py pool-full60 "$folder/pool-abba.jsonl" "$folder/pool-baab.jsonl"
```

计量阶段 `captured` 必须始终为 0。A 的 `force_copy` 为真、`pooled` 为 0，B 的 `force_copy` 为假、`pooled` 为 120。核对源图未变和全部解码图一致。拖动用 `drag60` 和 `pool-drag60`。正式尺寸还包含偶数宽但有行尾填充的 1384 × 900。另在 Swift 测试内验证奇数高度、最右列、最底行、恢复无损补丁和重新滚动。

### Windows RC 31 确认的帧

固定 [RC 31](https://github.com/CroissanTTs/handy/tree/1e5ff8edce846ca03b5e285751290f6798bc7ebb)，使用本机 TLS、独立的 60 Hz 时钟及最多四块循环使用的合成 BGRA 缓冲区。以下是两种输入各一轮的命令。两边都在采样时绘制同一图案。唯一的输入差别是 `opaque` 会为已填满的图像加上 Core Video 不透明标记。`pool` 缺少标记，必须走普通路径。

```sh
nice -n 19 env PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/apple/bin/python -B -m pytest -q -p no:cacheprovider scripts/test_apple_windows_releases.py scripts/test_apple_video_trace.py
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-31 --sessions-only video --release-motion --display-clock --source-age-ms 8 --synthetic-surface pool
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-31 --sessions-only video --release-motion --display-clock --source-age-ms 8 --synthetic-surface opaque
```

按 ABBA、BAAB 交替比较。去掉 `--synthetic-surface` 和参数值可复测原来的 CGImage。只统计 16 秒窗口中控制端实际取走并确认的序号。至少 800 个有效序号，预期路径占比至少 95%，普通组直接提交必须为零。这些是判断试验是否有效的条件。产品的流量、帧率和时延目标分别核对。观察 `direct_ack`、`pool_ack`、`other_ack` 及 `distinct`，同时记录 71 个输入、TLS 全会话滑动一秒峰值和进程计数。进程对照含人工绘图，取帧时间不含面板呈现。详见[数据与适用条件](../../docs/collaboration/handy-frame-efficiency.md#mac-91-直接提交不透明视频帧)。

对比 1661 × 1080 时，将两条回环命令末尾的参数分别换成 `--synthetic-surface odd-copy` 与 `--synthetic-surface odd-pool`。两者用 1920 × 1080 图案中从左边起的 1661 列。首列和所有输入标记位置不变。控制组复制后提交，实验组直接写入编码池，均不借用采集帧。控制端每帧检查解码宽高。只有硬件 H.264 计入 `copy_ack`、`pool_ack` 或 `direct_ack`，其余计入 `other_ack`。可把预热偏移 8 ms 换成 3 或 13 ms，按组分开记录。[奇数宽度结果](../../docs/collaboration/handy-frame-efficiency.md#保留原尺寸的编码缓冲)。

比较 Mac 发送上限时，另将 `--synthetic-surface opaque` 分别改为 `--synthetic-surface opaque-900`、`--synthetic-surface opaque-720`。依次对应 1920 × 1080、1600 × 900、1280 × 720。测试保持完整合成图案和相同的运动时间线，接收端按尺寸复核输入标记。只在取得的缓冲上比较，未测系统采集缩放的时间或实际面板。记录性能核周期占比，避免把调度变化当成单纯的缩放收益。

## Apple 99 全屏视频中的点击

在前文准备了 `assets` 的独立临时目录内，依次单独执行。不要启动模拟器。历史名称 `hidden-pad` 会同时生成用于两种隐藏窗口大小的同一个应用。每次只运行一种布局。

```sh
nice -n 19 "$py" -B "$lab/build.py" trial60 "$folder"
nice -n 19 "$py" -B "$lab/build.py" sink "$folder"
nice -n 19 "$py" -B "$lab/build.py" hidden-pad "$folder"
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" full60 --controller-refresh auto --click-echo
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" full60 --controller-refresh auto --click-echo --hidden-mobile pad
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" full60 --controller-refresh auto --click-echo --hidden-mobile phone
```

- 三个方向使用同一合成主机、1080p 全屏视频、4 毫秒往返和 10 Mbps 下行。控制端每隔 393 毫秒交替点击左右键，计时与帧到达独立。发送 40 次，主机在松键时改变左上角 64 × 64 区域中的六位编号，另有黑白参照。输入只送到新建的回环连接，主机没有系统键鼠权限需求。
- `video_clicks` 各组数字依次为中位、P95、最大毫秒数。计时起点是提交点击，终点是携带正确编号的画面首次到达应用的主线程回调。中间另记主机处理、这张图的采集和交付。回调被合并时，使用真正到达的那一帧。分段百分位不要相加。缺号、重排、跨时段、无法解析的画面和未确认的帧不能算成功。
- `--hidden-mobile` 仅用自动档。进入真实的移动桌面视图、核对触控落点并使用当前输入通道，计时覆盖从提交开始的处理。没有设备触摸采样、系统窗口合成和实显时钟。Mac 无窗口控制端也可把自动档改为 `30` 或 `60`。读数仅代表各自客户端。不要混合计算多个布局的分位数。

在隐藏手机或平板命令末尾加 `--cycle-keyboard`，对照不带此参数的同布局。测试只在隔离的偏好设置中允许键盘和指针同时使用。依次切到自带电脑键盘、快捷栏、折叠、展开、关闭，共 8 轮。每步都从当前路由提交点击。每次切换后的 200 毫秒内取相交回调间隔的最大值，按动作列出八次的中位、最大和超过 40 毫秒的次数。首次展开在 1.7 秒左右，早于视频稳定窗口。记录加载前和每轮关闭后的本进程内存占用，共九点。包含 UIKit 和解码器缓存，无法据此认定内存泄漏。性能模式关闭了专为几何验证添加的测量视图，常规界面检查继续使用它们。

隐藏窗口在切换键盘时可能只更新状态，等下次手动排版才创建按键。构建 100 的对照在每次切换时让主循环先处理状态，再主动完成排版，把这段开销包含在上述 200 毫秒内。展开时核对回车键有效宽度至少 44 点，收起后再次检查。若没有挂载、时限内未完成或缺任一次布局记录，整轮无效。`open_layout_ms` 从切换开始计至完成布局检查，含每次检查前的 4 毫秒调度等待，不等于 CPU 用时或实显时间。旧版只测状态切换的记录单列。

## Apple 100 与 Windows RC 40 的手机和平板视频

复用上节的 `hidden-pad` 应用与独立目录。两条命令串行执行，再逐条附加 `--weak-link`。仅运行经核对的 RC 40 普通桌面，使用临时配对和合成图像、输入，不调用登录或重启处理。

```sh
nice -n 19 "$py" -IB scripts/check-apple-windows.py --rc15-video-mobile "$folder" auto --rc15-40 --prepared-motion --hidden-pad
nice -n 19 "$py" -IB scripts/check-apple-windows.py --rc15-video-mobile "$folder" auto --rc15-40 --prepared-motion --hidden-phone
```

平板窗口为 1210 × 777 点，手机为 750 × 382 点。Catalyst 隐藏窗口只改变大小不会自动切换系统报告的机型。仅在手机视频测试中指定 iPhone 类型，Windows 必须实际收到对应类型。报告核对窗口、设备、输入授权、视频状态与末帧标记，拒收带实显样本的隐藏窗口记录。正常网络为 4 毫秒往返与 10 Mbps 下行，弱网为 180 毫秒往返与 1.8 Mbps 下行。编解码限单工作线程。只在相同条件内比较回调和流量，不能推断实机显示帧率或触控延迟。

每组可另加 `--cycle-keyboard`。沿用上节的 8 轮、40 次状态变更和内存采样，Windows 使用默认 86 键，保留合成文字验证，不发送点击。比较 `max_gap_ms`（发送）、`max_receive_gap_ms`（收齐）、`max_decode_gap_ms`（解码完成）、`max_callback_gap_ms`（界面回调）和 `gap_pairs`（同一对帧在哪个阶段已出现间隔）。窗口边缘的间隔按窗口边界截断。各阶段最大值不一定来自同一对帧，不能相减计算阶段耗时。

## Apple 99 前后台、连接与输入

按顺序单独运行，每轮结束后再开始下一轮。[恢复计时说明](../../docs/collaboration/handy-99.md)区分收到新画面、允许输入和真实显示。短暂失焦的测量只含本地回调。持续失焦、回前台和切回标签分别检查暂停、画面和输入。Windows 的默认测试在输入标记前插入 120 毫秒等待，单独的 `--return-timing` 取消人为等待，仍检查完整授权。

```sh
nice -n 19 .venv/apple/bin/python -IB scripts/check-mobile-layout.py --sessions-only
nice -n 19 .venv/apple/bin/python -IB scripts/check-mobile-layout.py --motion-only
nice -n 19 .venv/apple/bin/python -IB scripts/check-mobile-layout.py --link
nice -n 19 .venv/apple/bin/python -IB scripts/check-mobile-layout.py --link --suspend-only
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15-link --rc15-40 --low-load-interop
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15-link --rc15-40 --low-load-interop --return-timing
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15-link --rc15-40 --paste-only --paste-input
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-40 --sessions-only swift
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-40 --sessions-only scroll
```

Windows RC 40 固定为 `7e2e6fa`。仅使用临时目录中的普通合成桌面，编解码单工作线程，不调用系统登录或重启处理。前四条 Windows 命令也可单独换用 `--rc15-38` 校验旧版。最后一条只用于 RC 40 的七组翻页。每组从预览和校正图开始，再回放 90 帧，每次滚动 8 像素。每帧必须保持无损图块，Apple 解码后的 RGB 必须与原图一致。另检查上一帧和最初校正图的内容。时钟和确认均为合成值，不测实际帧率。

`--suspend-only` 只暂停这次创建的隐藏 Catalyst 客户端。等到它保留画面、放开输入并进入后台后，用进程信号分别模拟手机挂起 5 秒、平板挂起 17 秒。测试主机、回环转发与正常的 15 秒闲置期限保持运行。前者要求复用两条现有流，后者要求恰好重开一对画面与输入流。两种都要求只配对一次、暂停期间采样为零，旧手势不生效。输出的 `suspended` 分别记录返回回调、第一张新图和恢复输入距回前台的毫秒数。进程暂停无法模拟移动系统的全部行为。

要单独检验原生场景通知，在前文已经建好并安装实验包的专用模拟器上，将 `phone link` 或 `pad link` 加上 `--app-return`。该选项用系统设置覆盖实验应用，收到真实后台回调后等待 15 秒，再打开同一应用，不操作设置。只允许同一台专用模拟器和原进程继续运行。输出 `app_return`，含离开时长、收到新图、开放输入和模型图层显示的毫秒数。这一项专测原连接可用的路径，若系统已挂起进程且连接超时，不能记作原连接通过。后续主动断网重连另算。原生验证会启动模拟器中的其他进程，负载高时不运行。

Android RC 39 使用 Windows 分支 `8b882c8` 中的 20 个传输与输入类，只有 `OfficeConnection` 相对 RC 38 有改动。仅连接 Mac 合成接收端。使用本机 JDK 21、FFmpeg 和下文锁定摘要的依赖。把 `$provider` 指向本机已准备的 jar。无需启动 Android 模拟器、系统登录服务或重启操作。

```sh
nice -n 19 .venv/apple/bin/python -IB scripts/check-android-mac-lock.py --provider "$provider" --rc39
nice -n 19 .venv/apple/bin/python -IB scripts/check-android-mac-lock.py --provider "$provider" --rc39 --clipboard
nice -n 19 .venv/apple/bin/python -IB scripts/check-android-mac-lock.py --provider "$provider" --rc39 --policy auto --video-rows
nice -n 19 .venv/apple/bin/python -IB scripts/check-android-mac-lock.py --provider "$provider" --rc39 --policy video --idle
nice -n 19 .venv/apple/bin/python -IB scripts/check-android-mac-lock.py --provider "$provider" --rc39 --covers
```

## Apple 98 独立内存测试

使用 macOS 14 或更新版本和 Xcode。每次新建私有测试目录。下列命令逐条运行，等待上一条结束。只用本地合成图，不启动 Handy，不连接设备，不读取屏幕和剪贴板。测试程序独立链接 Release 核心与 XCTest 画面生成器，不随 App 分发。

```sh
folder="$(python3 -B scripts/mobile-lab/build.py new)"
nice -n 19 python3 -B scripts/mobile-lab/build.py memory "$folder"
nice -n 19 "$folder/memory" send scroll
nice -n 19 "$folder/memory" receive scroll
nice -n 19 "$folder/memory" send video
nice -n 19 "$folder/memory" receive video
nice -n 19 "$folder/memory" cycles video
nice -n 19 "$folder/memory" trim video
nice -n 19 "$folder/memory" tiles
```

- `scroll`、`odd` 和 `edit` 各生成 120 张画面，分别对应 1080p 滚动、1661 像素宽滚动和 1080p 编辑。发送端与接收端为不同进程。同一目录每个场景只生成一次，跨版本可逐个比较 `packets-场景` 里的完整消息。重复生成请另建目录。
- `video` 生成 48 张连续视频和一次光标更新。记录硬件状态。常规回放读一次，`cycles` 和 `trim` 各回放 120 轮，后者在每轮第 40 张后直接调用回收函数。两者都在最终释放 5 秒后复查。生成与回放没有模拟显示时钟或网络延迟。
- `tiles` 无需素材文件。1024 × 1024 全画面由 256 个 64 × 64 图块组成。依次测独立压缩、已有槽位引用和相对字典更新，每类预热 6 帧、计时 36 帧。相对更新每帧开始前还原原字典，压缩准备和还原不计入解码耗时。
- 计时跳过前 6 张，不含生成、文件读写和末尾的纯光标。静置用合成采样时间。所有内存数字均为 MiB，`footprint` 是进程物理占用，`peak` 是截至当前的历史物理峰值，`rss` 是驻留集。保留编译版本和负载条件，交替前后顺序比较。详情见[实测记录](../../docs/collaboration/handy-98.md)。

## Apple 97 弱网视频

Mac 发端与 RC 35 收端在本机单独运行。使用 [97 的同一组标记](../../docs/collaboration/handy-97.md)。每次只运行下面一行。常规链路保留 96 的检查，弱网只用于对照拥塞和恢复。

```sh
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-35 --sessions-only video --release-motion --display-clock --synthetic-surface opaque
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-35 --sessions-only video --release-motion --display-clock --synthetic-surface opaque --weak-link
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-35 --sessions-only video --release-motion --display-clock --synthetic-surface opaque --bandwidth-drop --source-age-ms 8
```

弱网下仍协商自动档 4096 kbps，链路为 180 ms 往返、下行 1800 kbps。只统计 16 秒内实际取帧，末次反馈允许额外等待 2 秒。先看未提交的输入画面标记 `unsent` 和已提交但未取到的标记 `unobserved`，再看相邻提交间隔至少 100 ms 的次数 `send_stalls`。缺失标记时测试失败。弱网帧数受确认窗口限制，保留完整的标记和图源检查，进程开销只在常规链路对比。

`--bandwidth-drop` 单独运行，往返时间固定为 4 ms。下行从 10 Mbps 在第 4 秒降到 1.8 Mbps，第 10 秒恢复。保留已排队的数据和解码器。按实际切换时间分为降速前、限速期间、恢复后首秒、余下时间四段。`frames` 报告各段取帧数。`smooth_ms` 是恢复后第一段连续 10 个取帧间隔均不超过 25 ms 的起点距恢复时刻的时间。单张积压画面到达不算恢复。四段中有空段、未持续恢复或 71 次操作有缺失都判失败。

### Windows RC 35 发送间隔

先按下节生成 `portable`、`sink` 和 `hidden-pad`，分别运行桌面与隐藏平板的 `--rc15-35 --prepared-motion`。加 `--source-cadence` 对照采集次数、同一时隙重复采集、漏采时隙、相同图像及实际编码写出。常规与 `--weak-link` 分开记录。

`gap_pairs` 只比较窗口内相邻解码完成的两张画面。超过 30 ms 的间隔按同一对序号分别对照发送写完、移动端收到末片的间隔。这里排除了窗口两端的残缺间隔。统计 AVC 独立刷新帧 `idr` 使用实际切片类型，协议的重置位另有含义。`longest_after_regular_send` 记录发送间隔不超过 30 ms 时最长的接收端停顿，以及后帧的字节数和处理耗时。传输、排队和本机调度都可能改变到达节奏。

仅对上述 RC 35 本地测试可另加 `--trial-rolling-refresh`，在临时副本中将编码器的 `rolling_refresh` 参数设为真。使用同一接收端、协商方式、码率上限和测试图源。常规结果写入 `windows-video.jsonl`，试验结果带 `trial` 标记并单独写入 `windows-video-rolling.jsonl`。该试验不进入应用。参见 [97 的发送端对照](../../docs/collaboration/handy-97.md#rc-35-发送到-apple)。

## Apple 96 与 Windows RC 34、35

[实测记录与范围](../../docs/collaboration/handy-96.md)。需要本地 Git 对象含 `7553338` 和 `e7193f5`。使用合成图源与本地临时身份，桌面为 Swift 解码端，平板为不显示窗口的 Catalyst 客户端。两者均不启动模拟器。以下每行单独执行，前一项结束后再跑下一项。

```sh
py=.venv/apple/bin/python
build=scripts/mobile-lab/build.py
check=scripts/check-apple-windows.py
folder="$(nice -n 19 "$py" -B "$build" new)"
nice -n 19 "$py" -B "$build" portable "$folder"
nice -n 19 "$py" -B "$build" sink "$folder"
nice -n 19 "$py" -B "$build" hidden-pad "$folder"
nice -n 19 "$py" -IB "$check" --rc15-video "$folder" auto --rc15-35 --prepared-motion
nice -n 19 "$py" -IB "$check" --rc15-video-mobile "$folder" auto --rc15-35 --prepared-motion --hidden-pad
nice -n 19 "$py" -IB "$check" --rc15 --rc15-35 --sessions-only swift
```

仅对两条 `--prepared-motion` 命令，依次追加 `--weak-link` 测弱网，换成 `--rc15-34` 重复常规和弱网。可另加 `--source-cadence` 记录相同图源时隙、编码与写出次数，附加观测的结果单列。要跑已部署的移动模拟器，沿用前文独占实验目录的步骤并去掉 `--hidden-pad`。

稳态保持首包写出后的 [2, 18) 秒。18.05 秒换成独特的五条纹图案，保持到 19.30 秒。按序号核对解码像素、接收回调和累计确认。终图缺失、过早出现、确认顺序错误都使测试失败。未改变发送端的帧确认策略。结果中的 `motion` 以毫秒计，`stop_delivery_ms` 和 `stop_ack_ms` 从图源切换算起，包含等待下一次采集。未测实际屏幕呈现。

## Apple 94 与 Windows RC 33

详见 [拥塞恢复和跨端实测](../../docs/collaboration/handy-94.md)。所有命令在仓库根目录逐条执行。采用合成画面、临时配对、内存剪贴板和本机回环。Swift 与接收端编解码均限制单工作线程。机器繁忙或发热时暂停。先确认本地 Git 对象包含 Windows `900816f` 和 Android `d973ce0`。

```sh
nice -n 19 swift test -j 1 --no-parallel -Xswiftc -j1 --package-path ipad --filter 'MacFrameWindowTests|MacCaptureVideoTests|MacVideoEncoderTests'
nice -n 19 swift build -j 1 -Xswiftc -j1 --package-path ipad -c release -Xswiftc -enable-testing -Xswiftc -num-threads -Xswiftc 1 -Xswiftc -DHANDY_VIDEO_TIMING --build-tests
nice -n 19 env HANDY_CREDIT_TRIAL=1 VECLIB_MAXIMUM_THREADS=1 xcrun xctest -XCTest OfficeDisplayCoreTests.MacVideoEncoderTests/testCreditMissReusesHealthyHardwareOnlyForAFreshIndependentPicture ipad/.build/release/OfficeDisplayCorePackageTests.xctest
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-33 --sessions-only motion --release-motion
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-33 --sessions-only motion --release-motion --weak-link
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-33 --sessions-only onset --release-motion
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-33 --sessions-only video --release-motion --display-clock --source-age-ms 8 --synthetic-surface opaque
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-33 --sessions-only clipboard
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-33 --sessions-only clipboard --clipboard-menu-fix
```

每条 `credit-recovery` 记录只含恢复方式、处理毫秒数和字节数。`normal` 强制独立帧并复用硬件，`expired` 让备用位过期后重新创建。两者各 12 条。耗时受硬件和负载影响，测试只断言顺序、实际硬件复用、像素和独立解码。常规运行还验证改档、取消和硬件重启失败。

Android RC 37 需已准备 JDK 21、锁定版本的 bcprov-jdk18on 1.85.2 和本地 FFmpeg。下方 `$provider` 指向本地 jar，脚本核对摘要。保留较早的 `--rc36` 选项供比较，剪贴板回归支持 RC 37、38、39。

```sh
nice -n 19 .venv/apple/bin/python -IB scripts/check-handy-mobile-controls.py --android-rc37
nice -n 19 .venv/apple/bin/python -IB scripts/check-android-mac-lock.py --provider "$provider" --rc37
nice -n 19 .venv/apple/bin/python -IB scripts/check-android-mac-lock.py --provider "$provider" --rc37 --clipboard
nice -n 19 .venv/apple/bin/python -IB scripts/check-android-mac-lock.py --provider "$provider" --rc37 --policy auto --video-rows
nice -n 19 .venv/apple/bin/python -IB scripts/check-android-mac-lock.py --provider "$provider" --rc37 --policy video --video-rows
nice -n 19 .venv/apple/bin/python -IB scripts/check-android-mac-lock.py --provider "$provider" --rc37 --policy video --idle
nice -n 19 .venv/apple/bin/python -IB scripts/check-android-mac-lock.py --provider "$provider" --rc37 --covers
```

## Windows RC 32 首次滚动与桌面切换

固定 Windows RC 32 的隔离源码，编码和接收各使用一个编解码工作线程。一次只运行一条命令。沿用本节前面的 Python 环境，首轮 Swift 发布配置构建用时较长。电脑热状态异常或另有构建时先暂停。本组只用合成画面、临时身份和回环连接。

```sh
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-32 --sessions-only motion --release-motion
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-32 --sessions-only motion --release-motion --weak-link
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-32 --sessions-only onset --release-motion
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-32 --sessions-only onset --release-motion --preload-decoder
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-32 --sessions-only video --release-motion --display-clock --source-age-ms 8 --synthetic-surface opaque
```

- `motion` 在首次确认后立即操作，另测有明确时间线的 24 个变化阶段。各项打印未采样、未提交、未取走的阶段，终点必须到达。完成测试不保证看见所有中间画面。
- `motion --weak-link` 单独跑空间切换、整页和正文滚动。使用 RC 32 的往返 180 毫秒、下行 1800 kbps 模拟链路。主机仍协商自动档，接收端逐张确认。每段须到达第 24 阶段、看到至少 3 次不同变化，动作期间媒体增量小于 225,000 字节。这个上限用于捕捉连续发送两张全屏静态图的退化。它只适用于这三段合成动作，不代表真实总下载或交互时延达标。
- `onset` 从 JPEG 首屏确认后等待 400 毫秒。每轮用新进程生成 Mac 端，在两次相反滚轮输入或切换空间的第二个按键后先取一次旧图，让新图在约 4、8、12 毫秒后到达。按交错顺序测冷启动（cold）、仅等待计时器（timer）和新画面通知（offer）。校验 H.264 首图内的白条实际从 x=32 移至 x=48。每种时机以实际耗时为准。生产版不含选择冷启动的测试入口。
- `video_index` 为首次发送的硬件编码帧在当前编码会话中的序号。0 表示没有提前准备，1 表示私有准备帧已丢弃，首张真实画面独立编码。低电量模式、热状态、硬件能力或慢确认可让准备跳过。报告时区分实际序号。未加 `--release-motion` 的 `onset` 仅核对 321 × 181 两条计时路径，不输出序号。
- `feedback_ms` 计第二次滚轮或第一个按键发出至 Python 取走首张变化画面。`pickup_ms` 计新画面到下一次采样，`to_receiver_ms` 计采样到接收端收齐数据。`decode_ms` 包含 H.264 初始化、解码和转色。使用同一台 Mac 的时钟，不含原生窗口绘制。首轮的 `av_loaded=0` 表示尚未载入 PyAV。加 `--preload-decoder` 只在原有空闲时间内先导入一次库，单列 `preload_ms`。不能把首次加载和后续会话直接比较。
- `video` 的 `opaque` 和 `odd-pool` 分别测 1920 × 1080 直接提交与 1661 × 1080 奇数宽缓冲池。按确认序号关联主机各段。准备、VideoToolbox 提交到回调、取回结果和封装合计为编码耗时。单列的 `processed` 是本机网络框架处理完成回调，可能与传输重叠，不加进总反馈时间。

## Windows RC 31 的字典图块与反向滚动

沿用 RC 30 的隔离目录和版本校验。固定 [Windows RC 31 源码](https://github.com/CroissanTTs/handy/tree/1e5ff8edce846ca03b5e285751290f6798bc7ebb)，按顺序运行以下命令，每次等待上一项结束。两项完整回环将临时副本的编解码工作线程限制为一个，仅用于功能检查。运动和视频也限制为单个编解码工作线程，使用优化编译的 Mac 发送端，另计同机取帧和流量。

```sh
nice -n 19 env PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/apple/bin/python -IB -m pytest -q -p no:cacheprovider scripts/test_apple_windows_releases.py
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-31 --sessions-only scroll
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-31 --sessions-only repeat
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-31 --low-load-interop
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15-link --rc15-31 --low-load-interop
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-31 --sessions-only motion --release-motion
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-31 --sessions-only video --release-motion
```

`scroll` 先核对原有 18 组桌面，再按 [RC 31 合成文档](https://github.com/CroissanTTs/handy/blob/1e5ff8edce846ca03b5e285751290f6798bc7ebb/tests/pc_scroll_capture.py)生成 1366 × 768、1661 × 1080 和 1920 × 1080 三组画面。协商图块字典，用相同的输入分别启用和省略上次滚动位移提示。每个分片应逐字节相同。每组 18 次更新，只有第 2 至 8 次及第 10 至 16 次应复用滚动判断。第 16 次回到首帧，第 17 次与第 1 次相同，第 18 次比第 2 次多改了滚动区域外的一个像素。

Swift 解码器等首帧分片收齐才输出序号 0，每次更新核对当前帧及保留的上一帧，最后重验首帧。未协商字典的解码器应拒绝需要该能力的数据。另用 `repeat` 核对下节的只读与可写输入。详见[跨端结果](../../docs/collaboration/apple-windows-controls.md#apple-90-与-windows-rc-31android-rc-34)。

## Windows RC 30 的静止画面与光标

以下检查用固定版本的 Windows 发送代码和 Apple `PCDecoder`。不接入正在运行的 Handy。先核对版本选择，再依次运行，不能并行。

```sh
nice -n 19 env PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/apple/bin/python -IB -m pytest -q -p no:cacheprovider scripts/test_apple_windows_releases.py
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-30 --sessions-only repeat
nice -n 19 .venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-30 --sessions-only scroll
```

`repeat` 比较 [Windows RC 30](https://github.com/CroissanTTs/handy/blob/d2504130e9c8cfab86119eefc816df1c72a6b23a/tests/pc_repeat_capture.py) 可修改图片和只读采集图两种输入的每个原始包。在 1180 × 820、1366 × 768、1661 × 1080、1920 × 1080、2560 × 1440 上分别跑办公和自动模式。Apple 端核对初图、8 次纯光标变化和末尾单像素修改，另有 16 次静止时不发包。每步确认像素、光标状态和序号，末尾复查保留的第一张图。`scroll` 沿用 RC 29 的 18 组回放。

## 窄栏滚动与实时链路

先按上一节建立私有目录，准备 `portable` 素材并构建 `surface`。固定采集行宽，只对照窄栏滚动策略。每次只执行一条命令。四行的 `ordinary_tiles` 应为真、假、假、真，`stride` 均为真。同一尺寸四次的 `decoded` 均应为 132，`pixels` 应完全相同。

```sh
nice -n 19 "$folder/surface" "$folder" scroll60 1280 720 --compare-scroll
nice -n 19 "$folder/surface" "$folder" scroll60 1366 768 --compare-scroll
nice -n 19 "$folder/surface" "$folder" scroll60 1663 1080 --compare-scroll
```

对照相邻滚动帧时，使用 `--compare-offset`。两边都启用窄栏检测，仅在 A 组忽略前一张已发送画面的位移。B 组按当前画面重新确定可复制行并逐字节验证。每个尺寸自动运行 A、B、B、A。若任一轮缺帧、没有滚动、开关未生效，或四轮的 `stream`、`pixels` 不一致，命令失败。核对退出状态后再使用计时输出。`reused_offsets` 只计 120 次正式采样。

```sh
nice -n 19 "$folder/surface" "$folder" scroll60 1280 720 --compare-offset
nice -n 19 "$folder/surface" "$folder" scroll60 1366 768 --compare-offset
nice -n 19 "$folder/surface" "$folder" scroll60 1512 982 --compare-offset
nice -n 19 "$folder/surface" "$folder" scroll60 1663 1080 --compare-offset
nice -n 19 "$folder/surface" "$folder" scroll60 1920 1080 --compare-offset
```

验证连续滚动时的剩余区域扫描，把上组命令的 `--compare-offset` 换成 `--compare-scan`。四轮都启用位移复核，先验证相同列内的前后空白边和整个移动区域。A 的剩余图块比较遍历整幅高度，跳过已确认的复制区。B 只检查没有来源行的新露出部分。分支选择在每次残余扫描入口，行循环内没有测试开关。

- 核对 `full_height` 按 true、false、false、true 出现。四轮的 `reused_offsets` 必须相同且非零。合成页面每次移动 9 行，`exposed_rows` 是所有复用命中对应的新露出行数。
- 程序核对暖机与正式段共解码 132 帧，正式段 120 次滚动。码流和解码像素须逐轮完全相同。测试用 9 行位移的固定页面。其他工作负载另测，尤其是换方向、改变速度、弹窗遮盖和静止后的细字修复。
- [结果与核调度差异](../../docs/collaboration/handy-frame-efficiency.md#连续滚动时只复查新露出的行)。

验证接收端时，把上组命令的 `--compare-offset` 换为 `--compare-canvas`。四轮都使用相同的当前发送端。A 强制单画布原地移动，B 按实际区域选择，使用第二张画布时每一行均从前一帧生成。比较数据在 `receiver`。先核对 `in_place` 和 `with_spare`。前者表示强制单画布，后者统计采样中仍持有备用画布的帧数。若开关未生效或任一轮的帧数、码流或解码像素不一致，测试失败。

下面给同一组画面加上发送时钟、流量预算、TLS 与 Mac 控制端回调。每轮独立启动一对本机进程，无需屏幕录制或模拟器。比较时按 A、B、B、A 顺序交替运行同组命令。程序检查两端选择的尺寸、主机使用的路径与实际行宽。测试开关只写入临时编译副本。

```sh
py=.venv/apple/bin/python
lab=scripts/mobile-lab
nice -n 19 "$py" -B "$lab/build.py" trial60 "$folder"
nice -n 19 "$py" -B "$lab/build.py" sink "$folder"

# 滚动 A、B
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" scroll60 --controller-refresh 60 --capture 1366x768 --ordinary-tiles
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" scroll60 --controller-refresh 60 --capture 1366x768

# 连续滚动位移 A、B
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" scroll60 --controller-refresh 60 --capture 1920x1080 --fresh-offset
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" scroll60 --controller-refresh 60 --capture 1920x1080

# 只切换接收端的滚动复制路径 A、B
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" scroll60 --controller-refresh 60 --capture 1920x1080 --in-place
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" scroll60 --controller-refresh 60 --capture 1920x1080

# 视频 A、B
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" full60 --controller-refresh 60 --capture 1663x1080 --composite
nice -n 19 "$py" -B "$lab/clock_loop.py" "$folder" full60 --controller-refresh 60 --capture 1663x1080
```

`--capture` 仅用于 `full60`、`scroll60` 或 `drag60`，要求控制端指定 60。它按实际时钟选取固定帧序列，慢速接收可能跳过中间画面。图像很快重复，短增量包可以复用已传过的内容。请同时比较 `accepted_s`、`stalls_40ms`、`capture_to_callback_ms`、`first_capture_callback_ms` 和 `session_peak_down_kB_s`。控制端回调早于实际显示，且不包含用户输入时间。[结果与限制](../../docs/collaboration/handy-frame-efficiency.md#apple-86-的窄栏滚动)。

实时滚动对照需要重建 `sink`。`with_spare` 统计本轮控制端全部解码采样，包含预热。A 应为 0。B 若为 0 表示未覆盖备用画布，不作为有效对照。最长的相邻回调间隔超过 40 ms 时，`worst_adjacent_gap_ms` 中 `decode_start` 用完成时刻减去各自耗时，估计两个解码开始时刻之差，`decode_costs` 列出这两帧各自的耗时。写出到开始解码还包含本机传输和调度。

`surface` 的 `scroll60` 输出还会在 `receiver` 内单列同一批数据包的解码成本。依次运行上一节的 `surface` 命令，在两个修订各自构建的程序间交替，尺寸相同，去掉 `--compare-scroll`。先确认所有行的 `stream`、`pixels` 和 `decoded` 相同，再比较 `receiver` 下的 CPU、指令数、性能核占比、进程 mJ 和 P95。测试会保留上一张图到下一次解码结束，模拟桌面视图持有快照的情况。实时对照保持同一 `host60` 与素材，在各自目录使用对应修订构建的 `clock-sink`，两边都运行滚动 B 命令。[基线、实现与结果](../../docs/collaboration/handy-frame-efficiency.md#apple-86-的接收端滚动)。
