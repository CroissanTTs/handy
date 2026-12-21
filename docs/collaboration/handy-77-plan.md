# Handy 77 开发计划 · 锁屏接入与移动端统一

[可操作的手机与平板对照](handy-77.html) · [七种锁屏画面](handy-77.html#lock) · [Android 复刻和验收规格](handy-mobile-parity.md) · [颜色、尺寸与测试向量](handy-77/session-ui.json) · [图标文件](handy-77/controls.svg) · [Android 参考补丁](handy-77/android/README.md)

**结论**　Android 连接已经锁屏的 Mac，有时会看到「画面暂不可用」和 Handy。要让用户知道连接还在、当前能做什么，以及恢复后何时可以开始操作。手机和平板共同使用 [Apple 76 的 V2 交互稿](handy-design-v2.md)，新增规则细化当前稿的信号与键盘。现有版本继续可用，本文不代表已发布或通过实机验收。

## 本轮分工

| 优先级 | 任务 | Apple 端负责 | Windows 端负责 | 合入前交付 |
|---|---|---|---|---|
| P0 | A-054　锁屏接入 | 保护画面显示具体原因，复核冷接入、已连接后锁屏与恢复 | Android、Windows 实际接收同一组 Mac 画面，验证状态、首帧、断开和输入丢弃 | 分开回报主机产生的画面、接收端实际显示和系统是否接受操作 |
| P1 | A-055　移动端状态与输入 | 以 iPad 76 为准，提供两端共用的颜色、图形、交互和测试向量 | 将同一套控件用于 Android 手机和平板，核对 Windows 和 Mac 两类目标 | 对照正反转、深浅色、读屏、空列表与自定义列表，记录折叠前后画面边界 |
| 已排期 | A-052　滚动和停手补清 | 继续按[滚动实验](handy-reference-study.md)拆分首包与回显 | 保留整格兼容，分应用测试细粒度滚动 | 单独回报性能数据，不能拿界面一致性替代流畅度验收 |

两项可以分别开发。先用现有受保护画面和现有 TCP 样本，不增设握手、探测包或对端权限。不修改系统电源、亮度和锁屏策略。限于主机确认的认证界面，不能在 Handy 里仿制登录或输入密码。

## A-054 · 从手机进入已锁屏的 Mac

### 问题边界

- Mac 74、76 均有「仅唤醒」「查看系统锁屏」「查看并操作系统锁屏」三个本机选项，默认仅唤醒。登录窗口可能包含账户和通知。只能由机主在 Mac 上选择查看或操作。取证见 [MacLoginScreen.swift:6–28](https://github.com/CroissanTTs/handy/blob/c408686a583a8a6c8e0e289cf39fb7a0970fe32c/AppleApp/Handy/MacLoginScreen.swift#L6-L28)、[MacSharing.swift:390–397](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/MacSharing.swift#L390-L397) 和 [MacSharing.swift:1898–1906](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/MacSharing.swift#L1898-L1906)。
- 已找到与反馈吻合的画面。Mac 把「画面暂不可用」和 Handy 画进同一张等待图，发送给控制端。策略限制、短暂换源等多条路径会共用这一张图。仅凭看到这张图不能认定网络断开，也无法确证当时设备的权限或系统采集结果。见 [MacConsoleState.swift:130–177](https://github.com/CroissanTTs/handy/blob/c408686a583a8a6c8e0e289cf39fb7a0970fe32c/AppleApp/Handy/MacConsoleState.swift#L130-L177) 与 [MacSharing.swift:710–718](https://github.com/CroissanTTs/handy/blob/2b0ea9bd3667d9988520ff70b4ee9b9df6b9531d/AppleApp/Handy/MacSharing.swift#L710-L718)。
- 已有 W-048 修正同尺寸换源。A-043 的真机部分仍未关闭。本轮补充的是主机占位图含义和现场接入验收，保留现有主机校验、前后台控制、输入隔离与旧客户端兼容。

### 用户应看到的结果

| 情形 | 显示与操作 | 必须避免 |
|---|---|---|
| 仅熄屏，机主桌面仍可用 | 对已配对且获准控制的前台连接尝试唤醒。若仍在熄屏则显示「轻点唤醒屏幕」。桌面恢复后直接返回 | 把熄屏当锁屏。把唤醒点击投到恢复后的桌面 |
| 确认锁屏，机主选仅唤醒 | 保留连接。用一行说明「此 Mac 仅允许唤醒」，附 Mac 端设置位置。机主解锁后恢复 | 泛称不可用、要求重配对、给出无效重试按钮 |
| 确认锁屏，已允许查看或操作 | 尝试获取真实系统登录窗口。等待时指明在取画面，成功后只显示有效的系统窗口。仅查看时不能控制 | 退回旧桌面、透出其他用户画面、自制登录框 |
| 取不到窗口、返回空白、超时或中断 | 撤下旧画面。仅在有资格重试时显示轻点重试。Mac 本地保留最近一次原因，避免把详细系统信息发给对端 | 用黑屏表示成功、后台持续采集、无限高频重试 |
| 主机会话正在回到桌面 | 保持中性过渡，重新检查主机权限和配对。切回有效桌面并完成新首帧同步后再允许输入 | 过早提示已解锁、越过首帧接收确认、回放旧输入 |
| 临时、只读、无对应范围或用户切换 | 维持原权限边界。仅给出必要的受保护状态或结束连接，按已有授权范围处理 | 暴露锁屏细节、提升权限、允许唤醒或登录操作 |
| 连接确实中断或整机休眠 | 由真实传输状态驱动断开、重连或失败。主动断开、撤销权限立即停止 | 根据图片内容判定连接状态、误导为仍在线 |

Android、Windows 不扫描图中文字。Mac 负责绘制保护画面。接收端只处理实际的会话代次、画面、输入与断开。对照 [Android 换源代码](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L19275-L19302) 和 [已有跨端验收](apple-windows-controls.md#a-043android-和-windows-连接锁屏中的-mac)。

### 联调步骤

1. 用已配对设备依次测两种进入顺序。先锁屏后从安卓连接，再试连接后锁屏。单测只熄屏、本地解锁、控制端切后台再恢复、同尺寸换源。Windows 重复同一组。每轮只使用一台控制端。
2. 三种主机选项分别记录。对机主未选择的范围，只用隔离用例验证。测试机和机主在场时，再验证真实系统窗口是否出现。权限受限或系统不给画面，按受限或阻塞记录。
3. 分别核对占位图、系统画面、解锁后的第一张新桌面。点击唤醒或重试最多触发一次对应操作。页面变化时丢弃旧按键、拖拽、粘贴和晚到的帧。用返回、断开和重新连接核对占用释放。
4. 真实系统登录仅由机主操作。锁屏和回到桌面各自记录是否成功与耗时。画面获取成功、对端显示成功、可操作是三个独立结果。不要上传屏幕内容、凭证、设备标识、网络地址或实际按键。

### 保护画面样例

以下均为 Mac 77 候选源码生成的 960 × 540 静态提示，不含真实系统画面。只有唤醒和重试两张允许对应的提示操作。这些操作都不能变成下一屏的点击。

| 目的 | 本地生成的样本 | 退出条件 |
|---|---|---|
| 确认显示器在休眠 | [轻点唤醒屏幕](handy-77/cover-wake.jpg) | 显示器已醒后重新确认主机状态 |
| 机主设置仅唤醒 | [此 Mac 仅允许唤醒](handy-77/cover-wakeOnly.jpg) | 机主正常解锁后重新核对 |
| 已允许查看，尚未取到画面 | [正在获取系统画面](handy-77/cover-preparing.jpg) | 有效系统画面或采集失败 |
| 无可用画面 | [轻点重试画面](handy-77/cover-retry.jpg) | 重试得到有效画面或原桌面恢复 |
| 录屏权限失效 | [需在 Mac 上检查共享权限](handy-77/cover-permission.jpg) | 主机重新确认权限后按原授权范围恢复 |
| 正在重新核对原桌面 | [正在核对桌面状态](handy-77/cover-restoring.jpg) | 原用户、当前授权和新画面都已确认，或安全退出 |
| 只读等无可见范围的连接 | [画面已隐藏](handy-77/cover-restricted.jpg) | 恢复获准桌面或结束连接，不泄露机主具体选择 |

**复验。** 在 Mac 上依次执行 `nice -n 19 bash scripts/check-mac-entry.sh --receiver`、`nice -n 19 bash scripts/check-mac-entry.sh --console`。另用 [Android 回环准备说明](../apple-first-release.md#android-源码与-mac-接收端回环)中的锁定依赖执行 `nice -n 19 python3 -B scripts/check-android-mac-lock.py --provider "$PROVIDER" --rc13 --covers`。只接受临时身份和本机回环。测试主体为真实接收代码，系统事件、权限、配对存储、系统窗口和普通桌面全是替身。

17 条 Mac 控制台路径覆盖熄屏、仅唤醒、查看、允许操作、无窗口、超时、权限失效、画面中断、切后台、重新入前台、延迟解锁和只读限制。Android RC13 的传输代码在 JVM 中解码三张不同的同尺寸提示并确认帧，接收一次模拟的仅查看窗口，两次恢复至新桌面。只配对一次，未重放失效操作。仍缺 Android 手机 UI、真实 macOS 系统窗口及 Windows 实机回执。

## A-055 · 手机和平板共用一份交互规格

先打开 [统一稿与 RC13 对照](handy-77.html)，点击「对照 RC13」并切换延迟。手机侧按当前代码简绘，iPad 侧保留目标行为。点击底部左下角检查折叠，切换 Windows 或 Mac 检查快捷键。对端可执行 `python3 -IB scripts/package-handy-77.py` 打包成单文件。

Android RC13 已经使用桌面 TCP 往返样本，阈值与 iPad 相同。差异来自绘制、入口及数据来源。不能用可调主题色表示连接质量。

| 对照项 | Android RC13 | 统一目标 |
|---|---|---|
| 信号 | [按时延分格](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L6403-L6420)，[所有有效格都用 accent](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29551-L29589) | 4、3 格薄荷绿 #78E8BD，2 格琥珀 #FFB45F，1 格珊瑚红 #FF8C82。失效为四根半透明空柱。保持分格和读屏信息 |
| 顶部 | [带流量文字和分栏图标](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L29342-L29357) | 信号与叠窗图标加会话数，统一组合 104 × 48。流量和延迟点开再看，松手吸附上、左、下。右边留给侧栏 |
| 输入 | [设置、键盘、语音已有图形](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L11995-L12041)，[键盘开合用字符](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L12382-L12390) | 保留设置、电脑键盘加 V、语音、系统键盘开合，四个固定位置均使用矢量图标。开启状态可见，读屏有名称 |
| 左侧快捷键 | [预置大量按键并混入收藏](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L12185-L12224) | 只显示对应目标系统的已保存项。空列表留空。保留名称、Esc、Tab 等真实键名。方向和系统功能使用图形，不用字形拼图标。完整键位、远端粘贴及批量输入保留可达入口 |
| 折叠 | [右下收起和展开，释放占位](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/patches/android.patch#L12024-L12039) | 收起系统键盘后只保留功能栏，左侧向左折叠，原位向右展开。折叠和展开都占相同一行，桌面不跳、点击位置不偏移。为极短横屏保留安全布局 |
| 核对依据 | [Android 构建对应说明](https://github.com/CroissanTTs/handy/blob/7d6cdae2ef3c12c44957196794f677bf345ecdb0/docs/collaboration/mobile-keyboard-75.md) | 对照 iPad 实际 [信号](handy-design-v2.html#rail)、[功能栏](handy-design-v2.html#padbar)、[折叠](handy-design-v2.html#padfold)和[编辑草稿](handy-design-v2.html#edits)。界面与行为都对齐才可关闭 |

**回执格式**　任务编号和构建、系统及窗口档位、对应设备方向、场景、预期、观察结果、通过或阻塞、实机或模拟。信号测无数据、29.999、30、60、120 毫秒及样本满 3 秒。键盘测手机和平板、横竖屏、深浅主题、切机、系统返回、外接键盘、折叠、语音中断及无权限。A-053 的其他界面继续沿用原清单，不重复要求合入已有交互。
