# 在独立 Android 模拟器验证画面与输入

两套测试都使用生成的画面，不需要桌面采集、真实键鼠、相册、共享文件夹或麦克风。请先生成 Android 源码并构建 `nonRootDebug`。需要 JDK 21、Android SDK 平台 `android-37.0` 和 Build Tools 36.1.0，并设置 `JAVA_HOME`、`ANDROID_HOME`。在项目根目录使用已安装项目依赖的 Python。

准备一台命名为 `HandyPure013` 的空白 Android 模拟器。参考环境为 API 36.1、x86_64、软件图形、2 核、2048 MiB 内存。以下命令以独立 ADB 服务端口 5188、模拟器控制台端口 5670 为例。若使用专属回环别名，`--serial` 也可以写成 `127.0.0.1:5671`。请先确认两条命令输出分别为 `1` 和 `HandyPure013`，确认这是新建的测试环境再继续。所有命令明确指定同一台空白模拟器。

```powershell
$adb = Join-Path $env:ANDROID_HOME 'platform-tools\adb.exe'
$guest = @('-H','127.0.0.1','-P','5188','-s','emulator-5670')
& $adb @guest shell getprop ro.kernel.qemu
& $adb @guest shell getprop ro.boot.qemu.avd_name
& $adb @guest shell wm size 1920x1080
```

## 工作台与会话旋转

在下文的空白测试模拟器安装临时签名的应用与测试副本后，可检查独立的工作台页面。只使用内存中的合成证书、保留示例地址和测试身份。动作记录到回调，不向目标建立连接。工作台用测试窗口的密度和字体比例，不需要改动主机分辨率。

```powershell
& $adb @guest shell am instrument -w -e fixture workspace -e widthDp 412 -e heightDp 860 -e density 240 -e theme dark -e render true org.handy.fixture/.HandyAppProbe
& $adb @guest shell am instrument -w -e fixture workspace -e widthDp 800 -e heightDp 1230 -e density 200 -e theme light -e render true org.handy.fixture/.HandyAppProbe
```

每次确认 `complete=true`、`actions=3` 和 `INSTRUMENTATION_CODE: -1`。覆盖重复发现后高亮和动作 UUID、同名设备、删除副本、旧配对回执丢弃、发现弹层的实时状态、配对记录和画面偏好隔离。可将 `-e render true` 改为 `false` 跳过视图绘制。测试仅判断保存授权的前置条件，不会真正请求、确认或删除配对。

```powershell
& $adb @guest shell wm size 1080x2070
& $adb @guest shell wm density 426
python -m tests.office_input_probe @lab --rotate
```

旋转前后保持同一个会话。返回结果中的 `portrait_rows` 为 1 或 2 时会检查桌面底边、手势区、快捷键、输入菜单和返回横屏后的清理。显示空间不足时值为 0。`synthetic-portrait.png` 只绘制合成场景和应用本身的视图，不包含系统窗口。

## 横屏与文件窗口

请先按下文「完整应用和回环 TLS」部分生成并安装临时签名的应用和测试副本，设置与上例同一个模拟器的 `$guest` 和 `$lab`。这些命令仅用于空白测试环境。组合测试会调整模拟器尺寸，运行结束后将尺寸和密度恢复为设备默认值。

```powershell
& $adb @guest shell wm size 1280x720
& $adb @guest shell wm density 340
& $adb @guest shell settings put secure show_ime_with_hard_keyboard 1
& $adb @guest shell am instrument -w -e fixture homeLayout -e widthDp 602 -e heightDp 291 -e render true org.handy.fixture/.HandyAppProbe
python -m tests.office_input_probe @lab --layouts --rotate
python -m tests.android_file_probe @lab --render
python -m tests.android_file_probe @lab --render --preauthorized
& $adb @guest shell wm size 1220x716
& $adb @guest shell wm density 368
python -m tests.office_input_probe @lab
& $adb @guest shell wm size reset
& $adb @guest shell wm density reset
```

- `--layouts` 在 340 dpi 下自动检查 10 组首页尺寸和 30 组鼠标布局，包括 480 × 220 和 488 × 235 dp 的极矮横屏窗口。单独使用 `homeLayout` 可用生成的数据检查首页、两种图标、手动输入和键盘遮挡。旋转换列后原首项应在首行，地址保留，操作目标至少 48 dp。
- `mouseLayout` 在没有可用证书的情况下检查 6 组容器和 5 种页面状态，结果为 30。通过画布直接绘制应用控件树，不采集系统界面。不能据此断言某台手机的传感器精度。
- `office_input_probe` 仅和临时回环测试端通信，检查实时指针数据包、两次捏放、手势分流、仅一个配置请求、输入法确认文本、草稿、键盘遮挡、语音编辑、拒绝剪贴板同步等。测试会让手指静止等待真实的长按回调，确认移动前已请求触感反馈且未按下远端左键。模拟器无法验证真机马达的实际振感。`--rotate` 还检查旋转来回后会话未更换、横屏工具栏与触控区域对齐、功能键完整显示以及快捷键与输入入口互斥。需使用允许应用请求方向的手机模拟器。
- `android_file_probe` 使用合成文档提供方和临时回环文件夹。默认从仅传输目录开始，由测试主机保存权限，实测刷新、跨页下载和指定目录上传。`--preauthorized` 会在首次打开前保存并重新读取授权，检查无需刷新即可访问磁盘。测试主机在已选上传目标后撤销授权，手机刷新必须清空选择。主机再授权后，需重选文件和目录才能上传。两种模式都核对收发内容、同名文件和每次操作的独立认证，不使用真实文档。

## 纹理输出和像素

```powershell
python -m tests.build_android_video_probe .cache\pixel-fixture.apk
& $adb @guest install --no-streaming .cache\pixel-fixture.apk
& $adb @guest shell am start -W --ei mode 0 -n org.handy.syntheticvideo/com.limelight.control.SyntheticVideoActivity
& $adb @guest logcat -d -v raw HandyPixelTest:I '*:S'
```

等当前模式的 `done` 出现，再分别把 `mode` 改成 1、2、3 重复最后两条命令。单独的探针不具备网络权限。它直接尝试所选滤镜，逐帧等待对应时间戳，再对合成色块的像素抽样。默认每档 24 帧，核对 `frames=24/24`、`checks=7`、`mismatches=0`、`status=ok`。同时查看 `filter` 与 `final`，确认滤镜是否降档。像素抽查用来识别旧纹理与错误画面，不能替代清晰度评估。

## 完整应用和回环 TLS

```powershell
python -m tests.build_android_app_probe .cache\lab
& $adb @guest install --no-streaming .cache\lab\app.apk
& $adb @guest install --no-streaming .cache\lab\test.apk
$lab = @('--serial','emulator-5670','--server-port','5188')
python -m tests.office_emulator_benchmark @lab --mode 0 --rate 4096 --output .cache\original.json
python -m tests.office_emulator_benchmark @lab --mode 3 --rate 4096 --output .cache\compact.json
python -m tests.office_emulator_benchmark @lab --mode 0 --rate 1024 --output .cache\metered.json
python -m tests.office_emulator_benchmark @lab --mode 0 --rate 4096 --scene coding --ms 12600 --view-only --output .cache\view.json
python -m tests.office_emulator_benchmark @lab --mode 0 --rate 4096 --scene coding --ms 12600 --pc --output .cache\pc.json
```

- 制作工具在新目录创建 `app.apk`、`test.apk`。前者是用一次性测试密钥重签的测试副本，程序逐项核对除 `META-INF` 之外的包内内容与原包一致。后者为 Android instrumentation。两者只用于空白模拟器，不能作为客户安装包。原 APK 不会被改写。可以传入 `--apk <路径>` 指定调试包。
- 每轮用临时身份和临时目录创建回环接收端。ADB 仅将模拟器内 `tcp:47993` 映射到动态本机端口，已存在映射时拒绝覆盖，正常结束后撤销。输入指向内存里的模拟记录器。仅显示须无输入，显示与控制须观察到独立通道和约定测试文本。
- 模式 0 为原尺寸自动均衡，1、2、3 分别请求普通省流、空间超分、神经网络超分，4 为办公优先。`--pc` 只用 0。真实应用分阶段启用增强。`instrument.detail` 是最后观察到的实际模式，`sawSpatial` 和 `sawNeural` 只标记采样时见到的滤镜。标记缺失不能证明从未短暂开启。
- 混合场景的计时从应用首屏后开始，默认持续约 55.6 秒。首个场景略去前 2 秒，后续各略去切换后的 1 秒。数据报告按首个发出媒体包对齐。`ack` 仅计接收端确认过的更新，`packets` 包含分片和光标包，不能直接视作视频帧率。`ping_p50_ms` 和 `ping_p95_ms` 从应用的操作往返显示值采样。
- 验证可选 Whisper 时，制作测试副本的步骤需另加 `--samples <英语.wav> <中文.wav> --whisper-pack dist\Handy-Whisper-base-int8.zip`。两段素材均为 16 kHz、单声道、16 位 PCM，每段不超过 25 秒。测试副本中运行 `& $adb @guest shell am instrument -w -e fixture speech org.handy.fixture/.HandyAppProbe`。会导入、识别和移除测试模型，输出包含转写文字。仅使用可公开的测试语句。
- 一次性签名不能跨批覆盖安装。再次从头生成测试包时使用新的空白模拟器。测试产物、签名、转写和原始记录留在本地。

## 高刷新、缩放与快捷键

同样的命令可在单独创建的空白 `HandyPerf014` 中运行，先核对 AVD 名称、串号及独立 ADB 端口。下面的例子沿用上文 `$adb`、`@guest` 和 `@lab`，以 1920 × 1080、360 dpi 为例。仅使用本项目的测试签名和回环数据，不要指向日常使用的设备。每次为 `--output` 选择新文件名。

```powershell
& $adb @guest shell wm size 1920x1080
& $adb @guest shell wm density 360
python -m tests.office_input_probe @lab --layouts --rotate
python -m tests.office_emulator_benchmark @lab --scene coding --fixed-pointer --source-fps 60 --avatar-fps 60 --ms 20000 --output .cache/coding60.json
python -m tests.office_emulator_benchmark @lab --scene coding --fixed-pointer --source-fps 60 --avatar-fps 60 --echo-clicks --ms 20000 --output .cache/echo60.json
python -m tests.office_emulator_benchmark @lab --scene scroll --fixed-pointer --source-fps 60 --ms 18000 --output .cache/scroll60.json
python -m tests.office_emulator_benchmark @lab --scene static --fixed-pointer --view-only --compare-editor --ms 8000 --output .cache/compare-editor.json
python -m tests.office_emulator_benchmark @lab --scene video-full --fixed-pointer --source-fps 60 --prepared-motion --ms 18000 --output .cache/avc60.json
python -m tests.office_emulator_benchmark @lab --scene video-to-code --fixed-pointer --source-fps 60 --avatar-fps 60 --verify-editor --ms 27500 --output .cache/restore60.json
```

- `--source-fps` 控制合成时钟，默认 30。另用 `--avatar-fps` 控制图标实际变化频率，上限与时钟相同。按相同分辨率分别测试默认桌面、`--view-only` 和 `--immersive`。最后一项在显示与控制下收起工具栏。
- `--prepared-motion` 仅用于固定指针、单一视频场景。它缓存 16 帧来隔离图片生成成本，帧图案往返循环。仍走完整的抓取接口、分类、编码、加密、解码和提交路径。与真实视频、动态生成的合成视频分开报告。
- `bitmap_draws_s` 从显示后第 2 秒开始计算有待绘制内容的位图绘制次数，一次合并多份增量也只计一次。`bitmapFrames`、`largestBatch` 和 `allDraws` 可区分合并提交和其他界面重绘。H.264 使用独立显示层，应看 `steady` 中的确认速率和视频计数。不能把确认或绘制数说成物理屏扫描帧率。
- `--software-bitmap` 在测试程序内强制使用软件绘制，作为同机对照。`--compare-editor` 只在固定指针的静态仅显示窗口上用 PixelCopy 对照硬件绘制路径，比较中央区域和分区边界，像素不传回测试机。先用原尺寸，再测缩小、放大和不规则宽高比。
- 组合探针同时检查首页、鼠标布局、快捷键分组、控制栏所占区域、输入法和手势。普通连接不会启用测试操作。

## 输入、授权和语音设置

仅使用本节指定的空白 HandyPure013 或 HandyPerf014 和测试签名。已有的 HandyPure012 可继续运行普通画面基准，不能运行新的整机输入探针。先安装上一步生成的两份测试 APK，再使用相同的显式目标。

```powershell
& $adb @guest shell wm size 1080x1920
& $adb @guest shell wm density 420
python -m tests.office_input_probe @lab
& $adb @guest shell wm size 720x1280
& $adb @guest shell wm density 340
python -m tests.office_input_probe @lab
& $adb @guest shell wm size 1280x720
& $adb @guest shell wm density 240
python -m tests.office_input_probe @lab
& $adb @guest shell am instrument -w -e fixture vault org.handy.fixture/.HandyAppProbe
```

- 每次等待布局稳定，再执行下一项。运行前确保空白来宾的系统软键盘可用。如果使用外接键盘，打开「显示虚拟键盘」。测试构造本地 `InputConnection` 回调，复现组词和提交。键盘窗口真实弹出，不自动点系统候选。
- 检查 `committed=5`（汉字、A、表情，切换目标后输入“新”）、`buttons=8`、`key_events=8`、`batches=2`、`declined=1`。检查 `zoom_percent` 大于 100，在拼音未确认时切换局部放大与全图不能提前提交。模拟电脑先拒绝一份格式化草稿，再确认手动重试。另一份草稿的回执在窗口关闭后才到达，先失败保留再成功清空。键盘上方的功能栏不能与输入法窗口或桌面内容重叠。授权页先选择「暂不开启」，再次发起后模拟主机保持待授权，检查手动输出时暂时中止同步，自动重新请求后由模拟主机明确拒绝。测试不能发出 `sync_ready`，也不接入系统剪贴板。
- 只将合成视图的绘制结果存到测试应用的私有目录，不捕获系统画面、设置密钥或真实桌面。语音设置仅打开、返回，不会录音或访问服务。双向剪贴板内容传输另外由 `tests/test_android_mobile_sync.py` 在 JVM 和回环接收端之间使用内存数据验证。
- `vault` 在应用自己的 Android Keystore 和私有目录内检查虚构数据的保存、换地址拒绝、密文篡改和清除。存在同名密钥或密文时拒绝触碰。只有空白测试机允许执行，预期为 `vault=verified`。测试结束后丢弃整个测试环境。

## 限速、往返延迟和用途切换

下列测试继续使用上一步的空白模拟器、一次性身份和 `$lab` 变量。分配新的输出路径。后两行需要用包含用途切换探针的最新版 `test.apk`。

```powershell
python -m tests.office_emulator_benchmark @lab --scene coding --ms 17000 --rtt-ms 4 --down-kbps 10000 --output .cache\coding-link.json
python -m tests.office_emulator_benchmark @lab --scene coding --ms 18500 --rtt-ms 4 --down-kbps 10000 --rate 4096 --fixed-pointer --avatar-fps 30 --output .cache\motion30.json
python -m tests.office_emulator_benchmark @lab --scene video-full --ms 22500 --rtt-ms 180 --down-kbps 1600 --output .cache\movie-link.json
python -m tests.office_emulator_benchmark @lab --scene mixed --rtt-ms 180 --down-kbps 1600 --output .cache\mix-link.json
python -m tests.office_emulator_benchmark @lab --scene coding --ms 12200 --switch-purpose --rtt-ms 120 --down-kbps 2100 --output .cache\switch.json
python -m tests.office_emulator_benchmark @lab --scene coding --ms 10500 --pc --switch-purpose --rtt-ms 60 --down-kbps 4000 --output .cache\pc-switch.json
```

- 启用 `--rtt-ms` 或 `--down-kbps` 后，独立的回环代理分段转发加密流量。两个方向均增加给定往返值的一半，下行由同一轮的画面及操作连接共同使用。`tls_down_bytes`、`tls_up_bytes` 为转发的字节数，不含 IP、TCP、虚拟局域网和无线重传。和系统计费口径有差异。`video_caps` 记录当前编码上限的变化，实际发送速率按时间窗内字节数计算。
- `--switch-purpose` 先模拟按住 Ctrl 和鼠标键，然后快速切到鼠标模式并请求切回。主机确认后再次返回画面。只检查内存中的按下、释放、用途序列和文本投递，不访问实体键盘、鼠标或剪贴板。不能与 `--view-only` 同用。

## 小窗视频与静止文字

在同一台独立模拟器上，保留 1920 × 1080 的合成桌面。用测试版的 Windows 编码器和 Android 应用建立回环 TLS 连接。以下三次分别测试原生视频、缩小传输的视频，以及限制带宽和增加时延后的原生视频。

```powershell
python -m tests.office_emulator_benchmark @lab --scene window-on-editor --mode 0 --rate 4096 --ms 23700 --rtt-ms 4 --down-kbps 10000 --output .cache\window-native.json
python -m tests.office_emulator_benchmark @lab --scene window-on-editor --mode 3 --rate 4096 --ms 23700 --rtt-ms 4 --down-kbps 10000 --output .cache\window-compact.json
python -m tests.office_emulator_benchmark @lab --scene window-on-editor --mode 0 --rate 1024 --ms 29500 --rtt-ms 180 --down-kbps 1600 --output .cache\window-metered.json
```

前 8 秒显示静止编辑器，接下来播放 7 秒 640 × 360 的局部合成视频，随后回到同一编辑器。测试包在视频出现时检验保留位图，并把应用自己的位图层绘到临时透明画布，检查视频中央透明且旁边不透明。视频结束后还要通过下面的 1,820,160 像素核对、关闭透明区并结束有损预览。断连、无更新、整屏替代或未补清均不能通过。测试不获取系统屏幕内容，不测量屏幕面板的实际刷新率。

要检查视频解码失败后的兼容路径，可使用下面的合成回退测试。测试包只在这一个场景主动触发一次解码失败，随后验证至少三帧局部 JPEG、窗口左侧的静态文字和最终精确恢复。正常视频场景出现解码失败会报错。

```powershell
python -m tests.office_emulator_benchmark @lab --scene window-fallback --rate 4096 --ms 25300 --rtt-ms 4 --down-kbps 10000 --output .cache\window-fallback.json
```

## 从视频返回编辑器的清晰度

仅使用上面的离线合成数据集，主机和测试包都需要包含同一版校验逻辑。使用不同的输出文件名运行以下两组测试。

```powershell
python -m tests.office_emulator_benchmark @lab --scene video-to-code --verify-editor --rtt-ms 4 --down-kbps 10000 --ms 26000 --output .cache\exact-normal.json
python -m tests.office_emulator_benchmark @lab --scene video-to-code --verify-editor --rtt-ms 1000 --down-kbps 1600 --ms 46500 --output .cache\exact-lag.json
```

主机先播放 10 秒全屏合成视频，再显示有光标、打字和小动效的编辑器。要求测试 APK 确认先进入视频、再退出视频，并在最后检查安卓图块解码后的 RGB 像素。跳过正在变化的顶部 68 行和输入位置所在的第 544 到 607 行（从 0 起算）。剩余 1,820,160 个像素按行计算 SHA-256，与主机上同一工作负载的参考结果比对。只回传匹配的像素数量。此检查不包含缩放后的物理显示像素、OS 叠层、动态区域或实际用户桌面。

## 从按钮到画布的闭环

先用当前源码重建测试专用 `test.apk`。以下示例继续使用上面的 `$lab`，并给回环链路额外加入 4 ms 往返延时和 10 Mbps 共享下行上限。

```powershell
python -m tests.office_emulator_benchmark @lab --scene coding --ms 63000 --rtt-ms 4 --down-kbps 10000 --rate 4096 --fixed-pointer --avatar-fps 30 --echo-clicks --output .cache\clicks.json
```

- `--fixed-pointer` 隐藏并固定合成桌面的系统箭头，避免把纯位置更新算成像素变化。用 `--avatar-fps 12` 与 `30` 区分低频动效和持续变化。`--echo-clicks` 会额外改变画面左上角的颜色，测纯流量时要去掉它。
- 使用 `coding`、`static` 或 `scroll`，时长 10–120 秒，授予测试身份显示和操作权限。不能同时启用 `--view-only` 或 `--switch-purpose`。默认验证安卓「桌面」，`--pc` 切到「电脑」入口。两者均通过回环连接，使用临时密钥和模拟输入接收器。
- 探针经 `LocalPointer.button` 交替发送左右键。模拟主机核对落点和完整的按下、松开，改变 64 × 64 色块。探针在 `OfficeDesktopView` 绘制时核对颜色。`click_to_draw` 使用安卓同一单调时钟，涵盖键鼠队列、往返、主机重绘、编解码和客户端画布绘制。未计入手势识别、真实应用处理和屏幕扫描输出，也不代表网络 RTT。不会向真实系统注入操作。
