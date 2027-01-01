# 手机电脑键盘与桌面性能 · RC 43

[Windows](../release-0.15.0-rc.43.md) 和 [Android](../release-android-0.15.0-rc.43.md) 可以分别更新。Android RC 43 以 Apple 101 的控件表为起点，电脑键盘已复核 Apple 103。[Swift 补丁](apple-keyboard-portrait-43.patch)供 Apple 分支合入，尚无 iOS 或 iPadOS 新构建的验收结果。

## 为什么按窗口宽度切换

Apple 的 [iPhone 键盘说明](https://support.apple.com/zh-cn/guide/iphone/iph3c50f96e/15.0/ios/15.0)和 [iPad 键盘说明](https://support.apple.com/zh-cn/guide/ipad/ipad997da459/15.0/ipados/15.0)展示了按需要切换数字和符号、在平板上调整键盘形态的操作。Handy 的控制对象是电脑，方向键、Tab 和组合键都需要直接触达。

现有 [Apple 103 布局](https://github.com/CroissanTTs/handy/blob/e617da5f3f0f19a499c397689464f17c5d3762be/AppleApp/Handy/ComputerKeyboardLayout.swift)为完整键盘预留至少 44 pt 的单位宽度和 6 pt 边距。例如 Mac 主区需要 688 pt，390 pt 竖屏只能一次看到一部分。采用用户选定的 [B 版交互稿](keyboard-portrait-43.html)。下载 HTML 后可离线在 Mac 和 Windows 键位之间切换，试按不会发送任何指令。

Apple 103 的 [手机竖屏](https://github.com/CroissanTTs/handy/blob/e617da5f3f0f19a499c397689464f17c5d3762be/docs/collaboration/handy-design-v2/phonekeys.png)和[手机横屏](https://github.com/CroissanTTs/handy/blob/e617da5f3f0f19a499c397689464f17c5d3762be/docs/collaboration/handy-design-v2/sidekeys.png)仍只能显示部分主区。[平板竖屏](https://github.com/CroissanTTs/handy/blob/e617da5f3f0f19a499c397689464f17c5d3762be/docs/collaboration/handy-design-v2/tallkeys.png)和[平板横屏](https://github.com/CroissanTTs/handy/blob/e617da5f3f0f19a499c397689464f17c5d3762be/docs/collaboration/handy-design-v2/keyboard.png)能放下默认的 Windows 86 键布局。补丁只调整可用宽度不足的键盘，保留新版工具栏、预设快捷键、会话管理及 iPad 亮屏逻辑。

| 被控端配列 | 保留原主区的最小宽度 | 较窄时 |
| --- | ---: | --- |
| Mac，各地区 | 688 | 三页，地区键在功能页 |
| Windows 72 键 | 754 | 三页 |
| Windows 86 键 | 809 | 三页 |
| Windows 104 键 | 996 | 三页 |

Apple 使用 pt，Android 使用实际 dp 换算的像素值，边界随密度取整。计算只用容器可用宽度，涵盖分屏、旋转和安全区。窄屏 5 行各 44 高，顶部 44，底部留 8。字母键宽度随窗口变化，390 宽时每个约 38.4，320 宽时约 31.4。触控区使用整个键位，极短横屏仍可上下滚动。

1. **字母**　前三行只放 10、9、7 个字母，居中且跨平台固定。第四行末尾是退格、↑、Enter。第五行依次放 Tab、占半行的空格和 ← ↓ →。上下对齐，Enter 在 → 正上方。
2. **功能**　F 键、导航、右侧修饰键及已协商的地区键。页面切换不发送输入。修饰键可跨页组合，失焦、切机或换配列后作废。自定义键帽只改变显示。
3. **数字**　左边普通数字和标点，右边 17 键数字区。0 占双宽，小键盘加号与回车占双高。主区数字、回车和小键盘同名键保留不同物理位置。
4. **权限与辅助功能**　保留读屏名称和已选状态。剪贴板操作跟随当前权限。修饰键选中后显示取消和单发。仅查看不能通过分页得到控制权。

## Apple 集成

补丁基线是 `codex/apple` 上的 `e617da5f3f0f19a499c397689464f17c5d3762be`。只涉及 ComputerKeyboardLayout、DesktopKeyboard、HandyApp 和 UIKitLayoutCheck 四个 Swift 文件。布局验证使用真实 PCKeys 表。以临时索引检查正向应用、四份内容和反向还原。未改动 Apple 分支，不变更 iOS 15 部署目标或传输协议。

在 Apple 工作副本先确认本地修改和基线。取回对应的 Windows 分支之后执行下列命令。如果检查报冲突，按当前同名组件移植，保留 Apple 新增的改动。

```sh
git fetch origin codex/windows
handy_patch=$(mktemp)
git show FETCH_HEAD:docs/collaboration/apple-keyboard-portrait-43.patch > "$handy_patch"
git apply --check "$handy_patch" && git apply "$handy_patch"
.venv/apple/bin/python -IB scripts/check-mobile-layout.py --keyboard-headers-only
.venv/apple/bin/python -IB scripts/check-mobile-layout.py
```

Swift 5.10.1 已执行 8 种配列 × 37 种宽度 × 3 个页面选择，共 888 次布局检查，覆盖 104 个标准位置、英国 ISO 和日本 JIS 附加位置。iOS 15 目标通过语法解析。请在 Xcode 构建后复核 UIKit 实际排版、iOS 15 和新版粘贴按钮、VoiceOver、分屏旋转、窄屏点击及组合键。移动差异单见 [M17](windows-apple-android-rc43.md)。

另用 [双端按键检查](../../scripts/check_mobile_key_parity.py)对照 Apple 103 和 Android RC 43。运行 `python3 scripts/check_mobile_key_parity.py /path/to/apple`，工作目录为 Windows 源码根目录，参数指向应用了补丁的 Apple 源码根目录。需要 Swift 和 JDK。测试使用双方的实际布局和 Apple 的按下、释放事件，覆盖 42 种宽度和 8 种配列。46,038 个位置的键码和页签一致，密度为 1 时各边界取整差异不超过半个像素。检查过程不连接设备。原始 175 项清单对照的是 Apple 101，Apple 102 和 103 增加的快捷键、会话列表等差异需另行核对。

## Windows 合成对照

对照 RC 42，使用相同环境与生成画面，先旧后新、先新后旧、再先旧后新。每格为三轮各自中位数的中位数，尾部时间按三轮各自的 P95 取中位数。单位为毫秒，每项只计本机相应处理阶段。

| 路径 | RC 42 中位 | RC 43 中位 | RC 42 P95 | RC 43 P95 |
| --- | ---: | ---: | ---: | ---: |
| 发送端滚动 | 5.28 | 4.52 | 5.89 | 4.95 |
| 发送端视频 | 7.32 | 6.89 | 7.95 | 7.79 |
| 1080p 缩到 720p，滚动 | 13.06 | 9.82 | 14.57 | 10.41 |
| 同样缩放，整幅更新 | 16.10 | 13.02 | 18.40 | 14.15 |
| 同样缩放，字典图块 | 16.41 | 13.04 | 17.71 | 13.61 |
| 同样缩放，视频 | 7.84 | 7.90 | 9.63 | 9.84 |
| 原尺寸滚动 | 3.64 | 3.61 | 4.01 | 4.10 |

同一组模拟条带连续滚动 72 帧，发送数据含应用包头从 110681 降到 90931 字节，普通编辑两版都是 10002 字节。这个差别与重复颜色、行高有关。接收端用相同输入分别复核原尺寸和缩放各 208 帧，输出像素摘要一致。视频编码前的 YUV 平面逐字节核对，压缩后码流可能因编码器调度不同而变化。

## Windows 向模拟移动端发送

1920×1080，30 帧目标，自动模式，4096 kbit/s 上限，预热 3 秒后统计 5 秒。表内为十进制 kB/s，只包括画面负载，不计 TLS、包头、输入和虚拟网络。没有接入实体设备或读取桌面。静止、打字等场景只在内容变化时发图。

| 场景 | RC 42 | RC 43 | RC 43 每秒发出更新 |
| --- | ---: | ---: | ---: |
| 静止 | 0 | 0 | 0 |
| 光标移动 | 0.57 | 0.57 | 30 |
| 打字 | 1.18 | 1.17 | 8 |
| 动效与代码编辑 | 11.42 | 11.41 | 30 |
| 连续滚动 | 23.77 | 23.50 | 30 |
| 小窗视频 | 430.05 | 428.14 | 30 |
| 全屏视频 | 427.96 | 430.70 | 30 |

两组视频码率接近，办公画面在这组稳态回放中保持无损。手机实际显示帧率和触控延迟需要在设备上测量。

## 安卓接收端

使用 JDK 21 和合成图像，交错运行三轮。30 个图块连续解压，预热后取 640 批。模拟图像对象的每批分配量由 1364352 降到 5000 字节，中位耗时由 491 降到 388 微秒，P95 由 626 降到 427 微秒。测试只复用释放最后一个引用的对象，另测队列未显示、缓存覆盖、解压失败及换源。

另将 90 个同源 H.264 包分别交给前后两版的 JVM 解析路径，总计 1372260 字节。逐包校验载荷一致，平均每包分配从 30641 降到 15375 字节。仅统计接收和解析，未测 Android 硬件解码、GPU 或屏幕功耗。安卓模拟运行库内的 286 项测试通过。

## 复现主要对照

各版本在相同机器、相同依赖下独立运行。发送脚本的 scene 还可换成 edit 或 video，接收脚本的 viewport 可换成 native。使用 audit 时只核对像素，不采信该轮计时。

```sh
python -B scripts/benchmark_send_memory.py --scene scroll --frames 72 --idle 0 --rounds 1
python -B scripts/benchmark_receive_memory.py --viewport scaled --idle 0 --rounds 1
python -B scripts/benchmark_receive_memory.py --viewport scaled --audit
python -B -m tests.office_workload_benchmark --targets mobile_tiles --strategies auto --fps 30 --warmup 3 --seconds 5
```

安卓图块可用 [OfficeDesktopLifecycleTest](../../tests/java/OfficeDesktopLifecycleTest.java) 的 `--tile-benchmark` 单独测量。视频边界由 [OfficeVideoFrameTest](../../tests/java/OfficeVideoFrameTest.java) 检查，键盘页切换、渲染和授权由 [DesktopKeyboardTest](../../tests/android/tablet/DesktopKeyboardTest.java) 与 [TabletUiTest](../../tests/android/tablet/TabletUiTest.java) 验收。
