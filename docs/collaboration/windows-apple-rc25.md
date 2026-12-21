# Mac 81 与 Windows RC 25、Android RC 17

参考 Apple [d92096a 的 V2 设计表](https://github.com/CroissanTTs/handy/blob/d92096a13999f732b4c5a6445894535744aa2a1f/docs/collaboration/handy-design-v2.md)和[Mac 81 对照方法](https://github.com/CroissanTTs/handy/blob/d92096a13999f732b4c5a6445894535744aa2a1f/docs/collaboration/handy-81.md)。移动 Apple 端保持版本 80，iOS 和 iPadOS 仍支持 15.0。Mac 已确认上一组 RC 24、RC 16 的 W-056 验收页与历史记录可用。请单独记录这次两端的新版本。

## A-042 与 A-059

RC 22 起已经采用固定帧率时钟。只有在上一时限内稍晚到达才沿用原来的节拍。代次改变和长停顿后直接交付新的首帧，待取队列只保留最新的完整结果。RC 25 没有改变轮询间隔、网络协议和确认时机。

Windows 的性能详情与原先绘制统计共用两秒窗口。新项只统计同一画面来源中验证通过的 H.264 数据。解码计时围绕 PyAV 的解码调用，转色计时围绕原尺寸 RGB 转换。构造包、复制到 Pillow 和缩放预览都不计入这两项。固定档等刷新只计完成解码并可供取帧后到允许取帧时刻之间的时间，迟到的轮询不计。较新的完整画面可替换尚未取走的旧帧。画面来源切换或失效时旧样本随画布一起清空。

Android 在现有统计周期取最近一秒的成功输出，最多 128 项。输入到取出包含 MediaCodec 内部排队和提前提交的时间。纹理时间从释放输出到收到匹配时间戳的 SurfaceTexture 确认。被替换的帧计入完成解码的分母，不能计入纹理接收。只有完成过固定档等待时才附带等待和替换计数。直接输出纹理无法独立获取转色时间。切换、取消和失效会清空本地窗口。未改变原有 ACK、超时或流量心跳。

## 复现滚动与切换

运行 `python -m tests.pc_switch_smoke --apple81`。沿用 MacTestPicture.motionSequence 的 1920 × 1080 条纹页、24 步、每步 32 像素滚动或 80 像素横移。5 位二进制标记分别从横坐标 8 和 512 开始。另保留无标记滚动基线。原来的六步测试仍可通过不带参数的命令运行。

Windows 发端使用自动策略、4096 kbps、60 Hz 档，按 10 ms 模拟确认和各帧大小推进时钟。只统计初始画面修复后的 24 次变化，包含每包五字节媒体头，未计信令和 TLS。每次更新交给 Windows 接收解码器，再逐像素校验。表中每一项都是无损传输。

| 文档画面 | RC 24 字节 | RC 25 字节 | RC 25 复用正文的次数 |
| --- | ---: | ---: | ---: |
| 纯正文滚动 | 24,435 | 24,435 | 24 |
| 标记在侧栏上方 | 228,954 | 25,510 | 24 |
| 标记在正文上方 | 25,140 | 25,140 | 24 |
| 横向切换桌面 | 212,624 | 212,624 | 0 |

本样本的侧栏场景少传约 88.9%。原先全宽搜索要求固定侧栏也匹配正文的位移。RC 25 在全宽失败后，仅对中段有静止边缘的画面再搜索一次。核对每个被复制的像素并裁去左右两边仍有编辑的行。新露出的正文与变化的角标仍然用普通补丁更新。重复行、反向滚动、侧栏单个像素改变均需与原图一致。

Mac 81 使用不同编码器且统计范围含应用控制消息。上述数字只比较 Windows 两版在相同条件下的编码结果。真实端到端延迟不靠阶段均值相加。60 Hz 实显、全屏视频总下行低于 700 KB/s、反馈 P95 低于 30 ms 仍需同窗实机验收。

## 给 Mac 的复验入口

[联调补丁](../../patches/apple-81-interop.patch)仅供 Apple `d92096a` 的临时副本使用。补丁只增加测试脚本的版本选择，Windows 和 Android 的源代码都固定在 `5875963`。保留 RC 24 和 RC 16 作为对照。请在包含上述两个提交的本地克隆里审阅后应用，使用已校验的 bcprov-jdk18on-1.85.2.jar。

```sh
.venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-25 --sessions-only handoff
.venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-25 --sessions-only motion --release-motion
.venv/apple/bin/python -IB scripts/check-apple-windows.py --rc15 --rc15-25 --sessions-only video --release-motion
python3 -IB scripts/check-android-mac-lock.py --provider "$PROVIDER" --rc17 --covers
```

Windows 侧已核对补丁正反应用、选定版本、20 个 Android 传输类和测试程序编译。上述四项为 Mac 侧的合成回环，需在有 Xcode 的 Mac 上运行。请只交换测试版本和匿名汇总，真实设备、地址和内容均留在本机。
