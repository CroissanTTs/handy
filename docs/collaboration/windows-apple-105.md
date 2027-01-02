# Windows 与 Android RC 45 对接 Apple 105

本轮以 [Apple 105](https://github.com/CroissanTTs/handy/commit/b304b83e1116f1545973fdf77c243552da8a40ea) 和 Windows RC 44 的 20885fe 为基线。交付范围见 [Windows 说明](../release-0.15.0-rc.45.md)和 [Android 说明](../release-android-0.15.0-rc.45.md)。以下结果来自模拟设备和本地回环，没有采集真实桌面、录音或输入内容。

## A-082 移动控件和会话

[移动端核对表](windows-apple-android-rc45.md)覆盖 27 组 180 项。Android 补齐两组快捷键预设、长按整行排序、名称和图标选择。20 个图形和虚拟键盘的镂空 V 来自 [Apple 原稿](handy-design-v2-icons.svg)。前台遮挡 3 秒、15 秒和切机分别验证。两台、三台、六台电脑切到最后一台，再次打开列表时选中行完整可见。保留已保存的空表、快捷键排序与安卓特有的分页键盘。

Windows 保留实体键盘、快捷操作和原生窗口切换。快捷操作显示与键位映射分离，切机时释放输入。按设备选择连接，当前桌面可以直接切回。设备与文件、临时授权、改名、共享发现的入口均使用同一套明暗主题。未向 Windows 复制移动端的触摸热区或重置已保存的操作。

## A-083 复制后立即粘贴

已评审并移植 [410ccbc](https://github.com/CroissanTTs/handy/commit/410ccbc) 对应逻辑。左右 Win 加 V 在 Mac 应用内复制前后、写入中、按住、快速松开均按原有映射处理。仅同一前台会话的明确粘贴动作可继续一次。仅复制、写入失败、状态冲突、再次复制、失焦、切机和撤权不补发旧动作。保留 Windows 本机下一次复制和手动远端粘贴。

回归入口为 `tests/test_pc_sync.py`、`tests/test_pc_sync_link.py`、`tests/test_pc_sync_native.py`。待用真实 Mac 应用、Windows 实体左右 Win 键和实际剪贴板复核。

## A-084 登录阶段声明

对照 [2fe479c](https://github.com/CroissanTTs/handy/commit/2fe479c) 的 12 组 v3、v4 声明。非 Windows 主机带 login-v1 时在首帧和输入绑定前拒绝，不能按普通桌面继续。受支持的 Windows 登录会话、普通桌面和旧端行为保留。见 `tests/test_pc_login_view.py`、`tests/java/OfficeUnattendedTest.java` 和 `tests/test_android_unattended.py`。本轮未重启电脑或操作真实登录界面。

## A-085 单向远程麦克风

Windows 与安卓控制端只在已配对且有画面与控制权的普通前台桌面提供手动开麦。要求已显示新帧、v4 独立输入通道有效、对端声明 mic-opus-v1。音频使用自己的连接和一次性请求，绑定同一设备和父会话。收到 mic_ready 后才开始采集，静音、切机、换源、失焦、撤权或断线时停止，重连不自动开麦。Windows 的本机语音输入与远程采集互斥，安卓系统授权后需要再次点按。

- 按 [Apple 规范](https://github.com/CroissanTTs/handy/blob/b304b83e1116f1545973fdf77c243552da8a40ea/docs/protocol/mic-opus-v1.md)处理单声道 48 kHz、960 个采样、20 ms 的 raw Opus。M、R 分别承载音频和确认，最多 6 帧在途。过期帧不排队补播。
- Windows 以 PyAV 解码 [Apple 样例](../protocol/mic-opus-v1.json)，并验证自身编码与回解。请 Apple 端用 [Windows 反向样例](../protocol/mic-opus-windows-v1.json)复核前 3 帧静音和后 6 帧 400 Hz 的信号、编号及确认。安卓 JVM 对两套数据验证帧格式、负例和模拟 MediaCodec 的缓冲区约定，真实 Android 编码输出待硬件验证。
- PC 回环与 Android 合成 TLS 主机覆盖过时会话、未绑定输入、降级、重复连接、错误确认、超时、撤权、设备变更及断线。各入口初始静音，不涉及系统声音下行。没有采集硬件或接收设备时不把音频送往扬声器。
- Windows 接收路径仅用内存接收器验证。正式包未装入虚拟录音驱动，默认没有接收端点，不声明此能力。签名设备交付及两端真机验收前，A-085 仍有阻塞项。

### 本地合成桌面基准

运行 `python -m tests.pc_mic_performance`，使用 1920 × 1080 的合成文字更新、1280 × 720 的隐藏窗口和 60 Hz 刷新上限。3 轮，每轮在同一桌面分别采样 3 秒，结束后留 150 ms 等待已发输入。事件数与音频块数为合计，其他值为三轮中位数。输入计时从客户端提交到模拟接收端处理，不包含屏幕扫描、网络实测或真实音频设备。

| 阶段 | 提交帧/秒 | 鼠标收到/发出 | 鼠标中位耗时 | 键盘收到/发出 | 键盘中位耗时 | 客户端上行 | 接收端音频块 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 开启前 | 60 | 271/271 | 1.17 ms | 45/45 | 1.08 ms | 3.57 KiB/s | 0 |
| 合成音频传输 | 60 | 271/271 | 1.62 ms | 46/46 | 1.74 ms | 8.97 KiB/s | 451 |
| 静音后 | 60 | 271/271 | 1.19 ms | 46/46 | 1.09 ms | 3.61 KiB/s | 0 |

### 接收设备交付与待实测项

建议从微软的 [SYSVAD 音频示例](https://learn.microsoft.com/en-us/windows-hardware/drivers/audio/sample-audio-drivers)评估仅录音端点。驱动与应用分包构建，按[微软的驱动签名要求](https://learn.microsoft.com/en-us/windows-hardware/drivers/dashboard/code-signing-reqs)完成签名和兼容验证后，再作为可选组件随 Handy 交付。安装、停用、卸载由机主明确操作，保留现有默认设备和路由，驱动不可用时不宣告能力。驱动侧须限制本机写入者、只接受单个已授权来源、欠载补零、退出清空。当前没有交付该驱动。

后续须在机主同意后复核会议软件能单独选择「Handy 麦克风」、真实语音可达、静音无尾音、默认输入不变，以及 Android 与 Windows 开关麦前后的画面、键鼠和流量。仅交换汇总指标和合成样例。
