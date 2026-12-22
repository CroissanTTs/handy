# Handy Windows RC 31 与 Android RC 34

解压 `Handy-Windows-0.15.0-rc.31.zip`，从完整目录启动 `Handy.exe`。Android 沿用 [`Handy-Android-0.15.0-rc.34.apk`](release-android-0.15.0-rc.34.md)，界面详见 [Apple 89 移动端核对表](collaboration/windows-apple-android-rc34.md)。无需更改已有配对、键盘、分辨率或画质设置。

## 滚动长文档

Windows 共享桌面时，连续上下滚动同一区域可以减少编码计算。支持 Android 的移动端 60 Hz 通道，也支持 iOS、iPadOS 和电脑控制端可协商的 PC 图块通道。适用于自动或办公模式中仍有准确无损底图、采集端交付只读 RGB 画面的情况。保留 [RC 30 的静止画面优化](release-0.15.0-rc.30.md)。

程序用上一次滚动的方向和距离推测本次移动范围，重新检查四条边、区域外每个像素和移动后所有重合的行。PC 图块通道还会检查原来的行匹配算法是否选中同一段内容。全部吻合后，图块编码只需计算新露出部分的像素差。其他处理需要移动区域的原始差异时仍会补算。如果转向、侧栏更新或单个像素的改动使这些条件不再成立，就按原流程比较。没有改动协议、码率、控制权限或视频播放策略。

## 如何复核

在开发环境的源码根目录运行下列命令。第一组采用移动端 60 Hz 通道，第二组采用协商压缩字典的 PC 图块通道。程序生成模拟文字笔画，先向一个方向每次滚动 11 像素，随后反向返回，再滚动两次。最后一次在滚动区域外额外更改一个像素。每条路径交替运行四轮，对比每一帧发出的包，并用解码器检查还原后的画面。

```sh
python -B -m tests.pc_scroll_capture --all
python -B -m tests.pc_scroll_capture --all --pc --dictionary
python -B -m pytest tests/test_pc_frame_comparison.py -k repeated_scroll
```

下表记录这台 Windows 开发机的一次自动模式测试。每轮取 18 次编码调用耗时的中位数，表中是四轮中位数的中位数，单位为毫秒。两类通道分别与自身关闭优化时比较。

| 合成画面 | 移动端原流程 | 移动端优化后 | PC 原流程 | PC 优化后 |
| --- | ---: | ---: | ---: | ---: |
| 1280 × 720 | 5.7804 | 2.9949 | 7.7294 | 3.8237 |
| 1366 × 768 | 5.6073 | 2.4896 | 7.9578 | 3.4448 |
| 1661 × 1080 | 9.0048 | 3.4668 | 12.5232 | 5.2698 |
| 1920 × 1080 | 10.2695 | 3.8857 | 14.0748 | 5.7004 |
| 2560 × 1440 | 18.1104 | 7.2785 | 23.9517 | 9.755 |

另用 RC 30 原始 Windows 模块对照。五种尺寸、办公与自动两种策略、两条通道、压缩字典开关共 40 种组合。计入首帧后共 760 个采样时刻、832 个数据包，类型、长度和内容摘要逐一相同。测试没有连接真实设备，数字不代表实际帧率、Apple 端的解码速度或端到端延迟。本项优化节省的是编码计算，测试中的传输字节数没有下降。

## Apple 90 合成回放

在 Mac 上复核 `1e5ff8e` 时，使用隔离的联调工作目录。Apple `aac4be1` 已经支持 RC 30。直接审阅 [RC 31 的独立校验增量](../patches/apple-90-windows-rc31-checks.patch)，无需再应用 Apple 89 时的脚本。它只涉及开发脚本、选项测试和实验室解码器入口。若已有相同参数，请保留现有实现并核对差异。

```sh
python3 -B scripts/check-apple-windows.py --rc15 --rc15-31 --sessions-only scroll
python3 -B scripts/check-apple-windows.py --rc15 --rc15-31 --sessions-only repeat
python3 -B scripts/check-apple-windows.py --rc15 --rc15-31 --low-load-interop
python3 -B scripts/check-apple-windows.py --rc15-link --rc15-31 --low-load-interop
```

重复采集仍用原来的 10 组检查，滚动检查沿用 18 组 PNG 与 COPY 回放。选 RC 31 时再用 1366 × 768、1661 × 1080 和 1920 × 1080 三个合成桌面，分别生成 16 次 PC 图块更新。新增样例明确启用字典，旧样例缺少该字段时仍关闭。每次核对当前画面、保留的上一帧和最终返回的首帧。Windows 侧检查过数据包、字典引用和像素，Swift 编译与原生客户端仍由 Mac 侧复核。
