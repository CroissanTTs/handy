# Handy · 顺手

用手机操作电脑，在平板上看桌面，或在另一台电脑上切换多个已连接的桌面。Handy 直接连接双方设备，局域网内无需注册账号或搭建中转服务器。已有虚拟局域网也可使用，链路是否经过中继由该网络决定。

**Windows 0.15.0-rc.44 · Android 0.15.0-rc.43**　Windows 主程序为 `Handy.exe`。新电脑通过安全码首次常规配对时，预选画面、键鼠、文件和剪贴板。文件默认可读写本机账户有权访问的磁盘，允许上传新文件。请先核对设备和范围，按需改为只读、仅传输目录或关闭。升级本身不扩大已有设备的权限。

**[Windows 远程窗口](docs/release-0.15.0-rc.44.md)**　连接后默认最大化，保留标题栏和任务栏。顶部一排可以切换电脑、调画面、发快捷键或传文件。点击底部的网速和帧率，查看本次流量与绘制耗时。

**[手机电脑键盘](docs/collaboration/keyboard-portrait-43.html)**　安卓窄屏默认显示三排字母，Tab 在左下角，Enter 在右方向键正上方，空格占底行一半。功能键、数字与小键盘分开放。可下载交互稿在浏览器试按。[Windows 画面优化、实测与 Apple 接入说明](docs/collaboration/windows-android-portrait-43.md)包含 iOS 和 iPadOS 待集成的改动。

**[重启后再次连接 Windows](docs/release-0.15.0-rc.42.md)**　候选功能，默认关闭。已有桌面或鼠标连接时，打开「无人值守」只查看状态，远程键鼠可以继续操作。首次设置请先断开控制端，保持常规接收，在 Windows 本机核对授权并启用。组件已安装时仍需确认界面显示「已启用」。首次验证请留在电脑旁。Apple 100 的 [Swift 评审补丁](https://github.com/CroissanTTs/handy/blob/e167dd5c0fcdcda20709d92e51cf396865ad562b/docs/collaboration/apple-unattended-100.md) 仅在隔离副本验证。

**[Windows 窗口预览](docs/release-0.15.0-rc.42.md)**　连接 Mac 或 Windows 后按住 Alt 再按 Tab，默认能看到当前远程画面。可在「画面」中按设备关闭。Mac 锁屏也可能出现在预览里，切机和断线不保留 Mac 画面。[Windows 端减少重复图块与缩放计算](docs/collaboration/windows-rc39-performance.md)，暂停后释放不再使用的画布。文档突然滚过多行时，[先核对重叠内容再决定是否切换视频](docs/collaboration/windows-rc40-scroll.md)，减少整屏重绘。

**快捷键**　Windows 和 Android 按目标系统分别保存顺序。名称留空时根据实际按键生成。可以拖动，也可使用上移和下移。编辑或调整顺序不会发送远程按键。

**[用 Win 键操作 Mac](docs/release-0.15.0-rc.37.md)**　Windows 控制 Mac 时，快速按 Win 加逗号、字母和数字会保留组合顺序。可用 `Win + ,` 或「键盘 → Mac 快捷键 → 当前应用设置」打开访达等应用的设置。

**[共享桌面开始播放视频](docs/release-0.15.0-rc.35.md)**　Windows 共享桌面时，预览后开始全屏播放或画面确认变慢后，减少估算传输量时的重复压缩。保留原有分辨率、画质和带宽设置。

**[桌面响应与断线恢复](docs/release-0.15.0-rc.34.md)**　Windows 收到滚轮或快捷键输入后会提前准备刷新。视频画面由解码线程准备好再交给窗口。已授权的双向剪贴板意外断开时只尝试恢复一次。若看到「未确认剪贴板内容，已停止粘贴」，先核对输入位置和剪贴板，再决定是否重试。

**[电脑间的剪贴板](docs/release-0.15.0-rc.33.md)**　Windows 控制端会记住本次桌面已经同步的复制序号，连续粘贴时保留远端菜单新复制的文字。双方都支持新版通道时，常规桌面在授权并激活后可自动双向同步新复制的纯文字。可在「剪贴板」菜单关闭。在其他应用中新复制后，回到同一控制画面并主动粘贴才发送，默认控制 Mac 按 Win + V。切换设备后不补发旧内容。

**[短文字粘贴](docs/release-0.15.0-rc.32.md)**　Android RC 36 起，在控制 Windows RC 32 及以上或 Mac 92 及以上时，已配对、有控制和剪贴板权限的前台桌面可以复用独立输入连接。Android RC 38 刚连 Windows 时，Ctrl+V 使用电脑当前内容。在电脑按快捷键复制或剪切后，连续粘贴也留在电脑。手机重新复制后，首次粘贴会等电脑确认写入，再次粘贴直接使用电脑当前内容。需要使用连接前复制的文字时点「粘贴本机」。控制 Mac 时可用 ⌘V 和未改映射的 Ctrl+V。长文、格式和旧接收端继续用独立剪贴板连接。

**[手机、平板和电脑的连续滚动](docs/release-0.15.0-rc.31.md)**　Windows 共享桌面时，移动端 60 Hz 与 PC 图块两条通道都能在核实画面连续滚动后减少重复计算。保留 [静止画面与光标优化](docs/release-0.15.0-rc.30.md)。

**[滚动和视频诊断](docs/collaboration/windows-apple-rc25.md)**　滚动长文档时，页眉数字变化也能复用正文。Windows 在「显示流量与性能详情」里区分视频解码与转色，Android 在「连接状态 → 详细诊断」里区分视频取出和纹理接收。

**[设备状态与接管](docs/collaboration/windows-apple-rc24.md)**　打开电脑列表即可查看已配对电脑的桌面状态。查询不会打开桌面或中断其他设备。桌面被占用时，可返回或确认「断开并连接」。旧版没有提供状态时会显示「状态未知」，仍可手动尝试连接。

**[Windows 控制 Mac](docs/collaboration/windows-apple-rc23.md)**　请在被控 Mac 使用构建 78 或后续版本。早期 Mac 接收端会把双击当成两次单击。无需更换 Windows 鼠标映射。

**[Android](docs/release-android-0.15.0-rc.43.md)**　快捷键列表适配短横屏，分平台保存顺序，空名称显示组合键。同名设备按地址顺序编号。短暂遮挡时保留电脑键盘的滚动位置，清除已选修饰键。Mac 实时显示，切机和断线不留图。切回视频桌面时会丢弃已过期的帧，新画面确认后开放输入。刷新只核对已配对电脑，新设备从「添加电脑 → 查找附近电脑」发现。双指先后起步也能滚动，明确捏合只缩放本机画面。普通桌面与仅显示使用同一指针。放大后箭头尖端仍指向目标像素中心。窄屏和大字号下，右上角工具栏可展开输入、画面和统计。点带 V 的键盘切换电脑键盘，点键盘下箭头收起。配列、地区、特效和颜色在同一页调整，试按只在本机生效。更改修饰键组合后，「取消」和「单独发送」只作用于当前组合。授权后可直接粘贴或打开剪贴板，切换电脑后原按钮失效。普通配对时在被控电脑核对设备和安全码，电脑同意后手机自动继续。会话中点「切换电脑」只切换，右上角电源键只断开当前桌面。回到「我的电脑」可用顶部标签切回或关闭指定会话。同名电脑按序号区分。长按侧栏「画面」打开本机选项，旋转、临时放大、平移与定位光标在「仅显示」下也能用。放大后单指平移，双指缩放。「完成」保留位置，「还原」回到初始大小。

在「设置 → 输入与操作 → 虚拟键盘」中切换 Windows 或 Mac 配列并试按。试按只在本机预览。Windows 有 6 套配色，Mac 有 9 套，按键下沉特效默认关闭。键盘下折图标收起键盘并保留快捷键。应用图标与默认桌面方向在「设置 → Android 选项」。

**[Windows 与 Android](docs/release-0.15.0-rc.23.md)**　首次核对页勾选「本次连接不授权文件系统」后，只允许本次桌面访问，最多 15 分钟。若要指定地址、时长或仅开放文件，请从「共享本机」进入[临时共享](docs/release-0.15.0-rc.9.md)。

**[iPhone 与 iPad](docs/collaboration/mobile-appearance-73.md)**　在「设置 → 本机与连接 → 界面外观」选择跟随系统、浅色或深色。主屏幕图标由系统控制。Apple 移动版 92 连接 Windows 时仍通过独立剪贴板连接粘贴。后续开发代码已通过 [Windows RC 32 短文字回环](docs/collaboration/windows-apple-android-rc36.md#w-069-联调结果)，尚未包含在移动版 92 中。

**[104 键与数字小键盘](docs/release-0.15.0-rc.19.md)**　Windows 控制 Mac 时，可单独设置小键盘的数字、运算符和回车。Mac 构建 64–67 兼容普通数字和运算符输入。Apple 构建 68 起已合入双向 104 键支持。[离线验键页](docs/collaboration/keyboard-104-check.html)可下载到被控电脑上打开，详见[验证方法和兼容范围](docs/collaboration/apple-physical-keys.md)。

**[Windows 输入法定位](docs/release-0.15.0-rc.17.md)**　在远程画面里点入输入位置即可选词，候选框跟随点入位置和窗口缩放。选词确认后才发送文字。旧接收端的持续跟随取决于画面中能否识别闪烁的插入点。

**[从 Windows 粘贴到 Mac](docs/release-0.15.0-rc.16.md)**　已授权的桌面会话默认开启跨机文字快捷键。在 Windows 复制，切回原先控制的 Mac 画面，按 Win + V（⌘V）即可粘贴。连接其他 Windows 用 Ctrl + V。只在触发操作时交换文字。

**[点选快捷键](docs/release-0.15.0-rc.15.md)**　在 Windows 或 Android 的「快捷操作」里新建按钮。选 Mac，依次点 Cmd 和空格，起名「聚焦搜索」。保存后在已连接的桌面点一下按钮，就能发送这组按键。实体键盘仍按原有设置工作。

**多会话**　Windows 用顶栏标签，安卓用桌面工具栏的「会话」。双方支持暂停时，切走的设备停止发送画面，保留连接心跳。全局「文件传输」单独选择设备。Windows 控制 Mac 时，点入画面后可用 Win + 空格打开聚焦搜索。[快捷键、重新连接与多会话](docs/release-0.15.0-rc.14.md)

**设备名称**　可以给本机和已配对的设备改名。离线修改保存在当前设备，双方成功连接后再交换名称。要发现对方认识的设备，请在两端为这对设备开启「共享发现」。只从列表发现的设备可以设置本机代号，首次连接仍须单独授权。[改名与共享步骤](docs/release-0.15.0-rc.6.md) · [同步规则](docs/protocol/device-name-v1.md)

**Windows**　再次打开当前版本可唤回窗口。打开不同版本时，会先弹出[切换确认](docs/release-0.15.0-rc.18.md)，默认选中「关闭旧版并打开新版」。若要继续当前连接，按 Esc 或选「保留旧版」。标题栏跟随石墨和暖白主题。[设计稿](https://github.com/CroissanTTs/handy/blob/codex/windows/docs/handy-design/README.md) · [设备外观](docs/protocol/device-hints.md) · [动态画面刷新](docs/release-0.15.0-rc.5.md) · [视频对照](docs/collaboration/windows-video-015.md)

**手机与平板**　Android 从「我的电脑」选择设备，进入桌面、控制器或文件。设置中可分别编辑快捷键和多步操作，进入[画质与流量](docs/release-android-0.15.0-rc.22.md)设置下次连接的画面。iPhone 与 iPad 的最低部署目标为 15.0。Apple 端的独立开发进度见 [Apple 协作状态](https://github.com/CroissanTTs/handy/blob/codex/apple/docs/collaboration/apple-status.json)。[工作台与手势](docs/release-0.15.0-rc.2.md) · [iPad 直连 Windows](docs/ipad-handoff.md)

[Windows RC 44](docs/release-0.15.0-rc.44.md) · [Android RC 43](docs/release-android-0.15.0-rc.43.md) · [移动端控件核对](docs/collaboration/windows-apple-android-rc43.md) · [快速连接](#快速连接) · [手机输入和剪贴板](docs/mobile-input-013.md) · [语音设置](docs/speech-013.md) · [实测与复现](docs/performance-012.md) · [逐秒交互图](docs/benchmarks/handy-012.html) · [一分钟实机对照](docs/benchmarks/handy-comparison.html) · [文件权限](docs/files-v2.md) · [组合操作](docs/combo-012.md) · [Mac 开发](#在-mac-上继续开发) · [源码构建](#从源码构建) · [许可证](#许可证)

在 0.12 的 1080p 合成代码页中，固定光标，图标每秒变化 30 次，Windows 到 Android 模拟器的加密下行由 **55.98 降至 24.51 kB/s**。另一次混合测试中，小窗和全屏视频每秒确认 29.89 和 29.67 次，媒体流量约为 407 和 427 kB/s。这些是[特定负载下的实测值](docs/performance-012.md)，实际用量取决于内容、链路和设备。

## 选择你的用法

| 场景 | 入口 | 适用范围 |
| --- | --- | --- |
| 手机看桌面、改文档、看视频 | 打开 Windows 完整版的 `Handy.exe`，Android 选择「桌面」 | 全屏鼠标、实时打字、批量输出、语音、可选双向剪贴板和动态画质 |
| 只用手机当鼠标 | 从电脑菜单选择「鼠标」 | 触控、倾斜摇杆、桌面平移和指向遥控，全程不下载桌面 |
| 平板看、手机指 | 平板选「仅显示」，另一台设备以控制器身份加入 | Windows 可接收一路画面和最多三路独立控制器 |
| 在不同主机之间切换 | Windows 选择桌面标签或「设备」，安卓选择「会话」 | 分别认证、传输和断开，仅当前桌面接受操作 |
| 连接 Mac 或按设备核对安全码 | Android 选「添加 Mac / Handy PC」，电脑或 Apple 移动端使用电脑连接入口 | Ed25519 配对，安卓按协商使用 H.264 和压缩图块，旧连接保留 JPEG/PNG |
| 只上传或下载 | 直接打开「文件传输」 | 每次传输独立建立加密连接，接收端决定可见范围和能否上传 |

**临时共享**　选择「共享本机 → 临时共享」，填写本机和对方地址，核对已配对身份或选择本次安全码。时长可输入 1 到 1440 分钟。可只看画面、允许键鼠，或仅开放文件。点击开始并确认后，原有常规接收会断开。到期、结束或断开桌面后停止接收。关闭窗口仍在托盘计时。恢复常规使用时，请手动点「常规共享 → 开始接收」。[电脑互联和诊断](docs/handy-pc.md)

## 快速连接

### 1. 启动被控电脑

将 Windows x64 测试包完整解压，保留 `_internal` 和 `Sunshine` 文件夹。运行 `Handy.exe`，在「共享本机」页查看本机接收状态，必要时点「开始接收」。在「设备与权限」管理文件和剪贴板，网络授权与日志在「设置」。从旧版升级时请解压到新目录，并将旧快捷方式指向新包的 `Handy.exe`。配对和设置目录不变，首次接收时可能需要重新确认网络授权。

让设备接入同一个可信局域网。跨网络时也可使用已有的虚拟局域网，例如 Tailscale。手动添加时填写**被控电脑的虚拟 IP**。

### 2. 从另一台设备发起连接

**Android**　使用 Windows 完整版时可扫码、搜索或手动输 IP。电脑端核对并批准，手机上选「桌面」「鼠标」或「文件传输」。连接 Mac 或 Handy PC 时用「添加主机 → 添加 Mac / Handy PC」，按两端提示核对安全码。

**Mac、iPhone 或 iPad**　在「连接电脑」中填写目标地址，从「仅显示」开始。要使用键鼠或传文件，请在被控端分别允许相应权限。Mac 用「共享此 Mac」作为接收端。

**Windows**　在第二台电脑运行同一款程序，在「我的电脑」选择搜索结果或点「添加电脑」输入地址。选择「连接桌面」、旁边的「仅显示」或「文件传输」，核对两边显示的安全码，在被控端点「允许连接」。交换控制方向时需单独授权。

Windows 控制 Mac 时，左右 Ctrl 保持 Control，Win 对应 ⌘，Alt 对应 Option。可在「键盘 → 自定义物理键位（左 / 右）…」分左右调整并保存。安卓虚拟键盘上方横滑可见切换窗口或应用、显示桌面或聚焦搜索。Windows 开始常规共享后还可开启[局域网 Apple 发现](docs/collaboration/windows-bonjour.md)。[跨端进展和实机待验项](docs/collaboration/windows-multisession.md)

### 3. 操作与退出

- **双指滚动**　在安卓桌面的「鼠标 → 双指滚动」选择自动、精细或整格。自动连接 Mac 时使用精细滚动，Windows 和未识别主机使用整格。小幅拖动没有反馈时可手动选择精细。
- **鼠标和缩放**　在右侧「鼠标」中选择鼠标模式和光标大小。单指滑动移动光标，轻点左击，双击连点。双指轻触右击，平行上下滑动滚屏，张开或合拢只缩放手机画面。按稳约 180 毫秒后移动，出现「拖拽中」时才开始拖动。设备和系统允许时会轻振一次。在「画面」中可切到浏览模式平移画面，或点「重置本机画面缩放」回到全图。
- **横屏与工具栏**　手机进入桌面默认横屏。点右侧「旋转」可直接切换横竖屏，在「画面 → 设置」可恢复「跟随设备旋转」。点信号看流量，按住信号或切换电脑按钮一起拖动。工具栏收起时点箭头展开。文件传输在设备详情中。
- **手机输入**　先点电脑上的编辑位置，再展开「输入」。手机选词确认后即输入。键盘上方有编辑、电脑键盘和语音入口。想先修改、保留格式或追加语音，请用批量输出。可在快捷操作中分组编辑 Windows 与 Mac 的按键，最后统一保存。
- **双向剪贴板**　新版 Android 和 Windows 完整版在支持剪贴板的桌面控制连接中可用。需要自动同步时，先在手机「画面 → 设置」中检查「剪贴板同步」，再到 Windows「手机剪贴板」核对设备并允许。之后可直接使用两端的系统粘贴。详见[授权与边界](docs/mobile-input-013.md)。
- **电脑键盘**　点击远程画面后转发按键。按 <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>Home</kbd> 将键盘交还本机。可从「键盘」菜单发送 `Alt + Tab` 等快捷键。
- **结束连接**　关闭远程桌面窗口即可断开。被控端的主窗口关闭后仍在托盘运行，要停止接收请点「停止接收」或右键托盘图标退出。

<details>
<summary>试一试，在手机上添加一个常用输入按钮</summary>

在电脑上打开记事本，将光标放进编辑区。在手机的控制面板点「组合操作」，将按钮命名为「会议记录」，填入以下三行并保存。

```text
text 会议记录
key ENTER
text 待办事项
```

按一次按钮，记事本就会分两行输入这两个标题。宏可以组合 `text`、`key` 和 `wait`，其中 `wait 200` 表示等待 200 毫秒。执行前请确认远端输入焦点。

</details>

## 一屏多控

试试用一台 Android 平板和一部 Android 手机控制同一台 Windows 电脑。两台设备分别完成授权后，按以下顺序操作。

1. **平板**长按「桌面」，选择「仅显示（搭配另一台设备）」。将平板摆到合适的位置，固定屏幕方向。
2. **手机**打开「鼠标 → 遥控器」，选择另一台设备作为校准参照，启用传感器。
3. 用手机顶端依次对准平板上桌面画面的**中心、左上角、右下角**，每次对准后确认。以画面边缘为准，跳过黑边。
4. 移动手机指向目标，轻点下方控制区单击，长按后移动即可拖拽。换站位或旋转平板后重新校准。

独立鼠标模式保留电脑当前的分辨率。体感功能依赖手机传感器，桌面平移仍属实验功能。

## 画质与流量

首次使用建议保留当前桌面分辨率，选择「自动均衡」和自动媒体限速。升级会保留原来的选择，请在「画面」中核对。Android 完整桌面入口在非计费网络采用 4096 kbps，计费或无法判断的网络采用 1024 kbps。它限制媒体负载，静止时不会为了达到上限而重复发送整屏。

| 模式 | 如何工作 |
| --- | --- |
| 自动均衡 | 文本传变化像素、滚动复制已核实的区域。持续高成本运动切到 H.264，回到办公后逐步修复清晰度 |
| 办公优先 | 适合打字、阅读代码，保持无损局部更新。频繁播放视频时优先选择自动 |
| 视频优先 | 更早切入视频编码。选择「视频超分」下的省流档可只缩小视频，文字图块和鼠标坐标保持原尺寸 |

Android 10 及以上的「桌面」可与新版 Windows 协商局部视频显示。已有完整的无损桌面时，系统将连续变化限制在覆盖它们的矩形内，外围保留清晰原图。矩形超过桌面一半、首屏仍在补清或正在整页滚动时，仍可能使用全屏视频。停止后会逐块补回清晰文字。操作与文件通道不受这个选项影响。

Android 状态卡显示最近一秒的画面更新、操作或画面心跳往返、本次上下行和累计用量。更新数包含单独的光标更新，合并在一次绘制中的多份位图只计一次。心跳不包含采集、编码和显示耗时。「上限 60」表示双方支持高刷新，静止时不会补发重复帧。具体机型兼容性与流量统计见 [Android 使用说明](docs/android-channels.md)。

在 [1080p 合成对照](docs/performance-012.md) 中可以比较代码、小窗、全屏及静止场景。下载 [逐秒交互图](docs/benchmarks/handy-012.html) 后用浏览器本地打开，可切换档位、拖动时间轴查看流量和确认耗时。加密连接的限速结果另列，便于分清编码流量和连接流量。

要在自己的设备上比较，先在被控电脑下载并打开[一分钟实机对照](docs/benchmarks/handy-comparison.html)，然后连接手机。选择「全屏播放」，保持手机上的流量卡可见。换应用、网络或画质档位时每次只改一项，按 R 重播。页面在本机合成内容，不会访问个人屏幕、输入记录或外部服务。

## 文件与权限

- **调整已配对设备的范围**　已在首次核对时开放磁盘的设备可直接使用。要更改范围，打开 Windows 完整版的「设备与权限」，选中已配对的设备，核对名称和身份摘要。在「文件访问」一行选择「全部文件 · 只读」或「全部文件 · 读写」并确认。需要 15、30 或 60 分钟的限时授权时用页面底部的「文件访问」。若该电脑的文件传输已关闭，可先在同一页点「开启文件传输」。
- **在控制端直接打开**　Android 或 Windows 打开「文件传输」，从已开放的磁盘选择目录和多个文件下载。上传时先选本机文件，进入被控电脑的目标目录，再点「上传到这里」。已打开的页面在权限变化后点「刷新」或「刷新位置」。
- **收回磁盘权限**　回到「文件访问」，选择设备并点「收回所选」。仍有文件传输权限的设备可继续收发传输目录中的文件。Windows 默认位置为 `%LOCALAPPDATA%\LANRemote\Transfers`。Windows 临时共享在「本次权限」中单独设置范围，Mac 在「共享此 Mac」中设置。
- 目录、上传和下载分别使用独立的 TLS 连接，数据与画面、操作分开。使用 Handy 的 files-v2 协议，无需架设 FTP 或 SFTP 服务。上传同名文件自动编号，完成后核对 SHA-256。详见[路径限制和旧版回退](docs/files-v2.md)。
- 手机双向剪贴板默认关闭。Android 10 及以上与 Windows 完整版双方允许后，同步前台控制期间新复制的文字和部分格式。跨应用复制还可单独开启「返回时同步」。口令等内容也可能被复制，使用共享电脑前请关闭并收回授权。电脑之间的剪贴板选项独立。Mac 本地输入支持手动发送纯文本。与支持样式的 Apple 客户端配合时，Windows 完整版可[接收手动富文本](docs/handy-pc.md#电脑之间的手动富文本)。文件走文件入口。
- 扫码和发现仅添加设备。只批准由自己发起、地址与设备均已核对的请求。两端提供安全码时应逐组比对，证书变化时先停止并核实原因。避免把授权码、屏幕、私钥或配对记录发到公开仓库。

## 常见问题

<details>
<summary>能上网，但搜不到电脑或一直连接失败</summary>

校园网、访客 Wi-Fi 和虚拟局域网可能不转发广播。先手动输入被控电脑的 IP，再检查接收端是否就绪、两端是否可互通。网络发现使用 UDP 47994，Handy 桌面和文件传输使用 TCP 47993。Android 使用 Windows 扫码与搜索配对时还依赖 Sunshine 的连接端口。

新版 Windows 完整包会在接收之前检查本目录两项程序的规则。需要新增规则时，请核对一次 `HandyNetwork.exe` 的管理员提示。取消后接收会暂停，主程序仍按原有权限运行。用「网络授权」可以重试、仅本次沿用已有规则或撤销本目录的自动规则。范围限于专用网络的本地子网及检测到的 Tailscale 网卡地址和对端网段。移动安装位置、拦截规则或组织策略可能影响结果。「临时共享」只在勾选并获准后为指定 Tailscale 设备创建有时限的规则。

</details>

<details>
<summary>一台电脑能不能同时打开两个远程桌面？</summary>

可以同时连接不同的主机，例如一台 Windows 和一台 Mac。每台 Windows 被控端同一时间只发送一路自适应桌面画面。如果要另一台设备负责鼠标，选择控制器入口。Mac 接收端的额外控制器需要单独邀请。每台设备都要经过授权。

</details>

<details>
<summary>如何报告连接问题？</summary>

在 Windows 主窗口打开「连接日志」，记录出错时间、两端版本、网络类型、操作入口和完整错误码。提交 [Issue](https://github.com/CroissanTTs/handy/issues) 前，请遮盖 IP、设备名称和二维码。不要上传私钥、配对记录或整个应用数据目录。

</details>

## 在 Mac 上继续开发

**给 iPadOS 15.0 和 iOS 15.0 用户**　请从 [Apple 分支的构建与验收流程](https://github.com/CroissanTTs/handy/blob/codex/apple/docs/apple-first-release.md)开始。Apple 92 工程的最低部署目标仍为 15.0。iPad 可直接连 Windows，Mac 用于编译和安装。[构建 39 兼容工程](docs/ipad-handoff.md)供旧版复现。

**复现旧版 Mac 构建 29**　在已有 Handy 克隆中执行下列命令。脚本从公开 Apple 构建 27 和本分支的补丁创建独立的构建 29 目录，保留本机正在开发的工程。

```bash
git fetch --no-tags origin codex/windows &&
rev="$(git rev-parse FETCH_HEAD)" &&
git show "${rev}:scripts/build-mac-input.sh" | /bin/bash -s -- "$rev" --prepare-only
```

用 Xcode 打开新目录内的 `AppleApp/Handy.xcodeproj`，选择 HandyMac 或 HandyMobile。要直接测试和签名 Mac 版，将末尾参数改为 `--build` 或 `--build-voice`。开发签名、离线语音与验收见 [构建 29 交接](docs/collaboration/mac-native-input.md)。本分支根目录的 `ipad` 是早期离线预览，联机功能位于脚本生成的工程中。

## 从源码构建

以下步骤在完整源码根目录的 Windows PowerShell 中运行。需要 Git、带 Tkinter 的 Python 3.10+ 和 Windows x64。首次准备依赖需要联网。

<details>
<summary>Windows 桌面程序</summary>

```powershell
python -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements-build.txt
& $python .\scripts\prepare.py
.\scripts\package.ps1 -Python $python -WindowsOnly
```

构建脚本会校验或下载内置控制台原件及对应 GPL 源码。已准备好缓存时可离线构建。Windows 只生成 `dist\Handy-Windows-0.15.0-rc.44.zip` 及其解压目录。需要 Windows 离线语音时，先运行 `& $python .\scripts\prepare-voice.py --platform windows`，再为打包命令增加 `-Voice`。旧脚本 `package-handy-pc.py` 也会构建同一份 Windows 包，已有同版本产物时会停止，避免覆盖。

</details>

<details>
<summary>Android 客户端与完整回归测试</summary>

沿用上面的 Python 虚拟环境。另需 JDK 21、Android SDK Platform 37.0 revision 2、Build Tools 36.1.0，以及支持 Android 和 Windows 目标的 LLVM Clang 与 LLD。按实际安装位置调整路径。

```powershell
$jdk = "C:\Program Files\Java\jdk-21"
$sdk = "$env:LOCALAPPDATA\Android\Sdk"
$clang = "C:\Program Files\LLVM\bin\clang.exe"

.\scripts\build-android.ps1 -Python $python -JavaHome $jdk -Sdk $sdk -Clang $clang
.\scripts\test.ps1 -Python $python -JavaHome $jdk -Clang $clang
```

Android 只构建一个 APK。首次构建需要获取锁定的语音运行库和许可文件，不打包模型。使用系统输入法、系统识别或配置自己的服务都无需导入模型。要使用本机 Whisper，另执行 `& $python .\scripts\prepare-voice.py --platform android-pack`，把 `dist\Handy-Whisper-base-int8.zip` 原样复制到手机，在电脑列表的「离线语音包」中导入。

构建脚本会按 `dependencies.lock.json` 获取固定版本的 Moonlight Android，应用 `patches/android.patch`，并构建 UTF-8 JNI 桥。调试 APK 输出到 `android\app\build\outputs\apk\nonRoot\debug\app-nonRoot-debug.apk`。

</details>

[windows/](windows/) 包含桌面端和传输协议，[native/](native/) 包含 JNI 桥，[tests/](tests/) 包含回归测试。Android 的全部定制改动保存在 [补丁](patches/android.patch) 中。在 Mac 或 Windows 上只想阅读或修改 Android 源码时，用 Python 3.10+ 执行 `python3 scripts/prepare.py --android-source-only`（Windows 可用 `python`）。此命令还原上游源码和子模块并应用补丁，跳过安装包等构建依赖。旧版说明和宏配置示例见[历史文档](docs/lan-remote-archive.md)。

## 开发计划

Windows、macOS、Android、iPadOS 和 iOS 控制端已有连接 Windows 与 Mac 的实现。各组合仍需实机验收。Apple 端的最新变更和复验进度请查 [Apple 交接记录](https://github.com/CroissanTTs/handy/blob/codex/apple/docs/collaboration/apple-status.json)。

- [ ] 对十种控制端和被控端组合分别验证首次授权、连续更新、输入法选词、失焦释放、重连和撤销。
- [ ] 在桌面、文件和另一台控制器同时繁忙时测量操作往返与实际显示延迟，核对两端文件摘要。
- [ ] 对照同一段滚动、代码输入和视频，在不同芯片的 Android 真机检查硬解、超分降档与流量。
- [ ] 验证 iPad 全屏显示和手机指向校准，比较不同机型离线中英文转写的错误率与耗时。

组合操作支持按键、文本、等待和收藏。安卓的实时键盘只提交输入法已确认的文字。语音转写和可选的改写先进入草稿，核对后再输出。详见[组合操作](docs/combo-012.md)和[安卓语音](docs/speech-013.md)。

### Agent 操作（设想）

例如，说「把会议记录整理成待办，贴到电脑上的文档里」。语音输入负责转写，Agent 可以列出整理步骤、目标窗口和待写入内容。用户可以修改、取消或确认执行。当前版本尚未接入 Agent。

欢迎在 [Issues](https://github.com/CroissanTTs/handy/issues) 留下你的设备组合和最想完成的操作。

## 许可证

Handy 的自研代码及对 GPL 组件的修改采用 [GNU GPL 第 3 版](LICENSE)。Android 客户端基于 [Moonlight Android](https://github.com/moonlight-stream/moonlight-android)，Windows 端使用 [Sunshine](https://github.com/SunshineStream/Sunshine)，自适应画面处理使用 Pillow、PyAV 和 FFmpeg。

第三方组件保留各自的版权声明和许可证。依赖来源和二进制分发注意事项见[第三方声明](third_party/NOTICES.md)和 [PyAV / FFmpeg 说明](third_party/PyAV-FFmpeg-NOTICES.md)。
