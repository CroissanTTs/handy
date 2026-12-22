# 画面核对的离线实验

这组工具只用合成图验证两件事。第一，在同一种算法下改变实现语言，是否足以影响整个编码过程。第二，减少读取和复制能节省多少工作。它们不连接设备，不访问屏幕或剪贴板，不会被打包进 Handy。

## Apple 端列扫描

- [独立函数测试和复测命令](../../docs/collaboration/handy-frame-efficiency.md#本地运行)使用 `compare.py`，按提交读取两版 Swift 方法，`--rust` 增加同算法的 Rust 对照。
- [完整滚动编码](../mobile-lab/README.md#在同一滚动编码器内比较-swift-和-rust)只替换查找变化列的函数。先确认普通编码和两种语言的码流、解码像素和调用次数一致，再比较进程计数。

Mac 91 在完整编码实验中按当前图和参考图各自的实际行距调用 `rust_single_rows`。独立测试沿用原来的紧密行接口，同时把同一批 1,568 个用例写入行距分别多 12 和 36 字节的两个缓冲区。两边的行尾标记不同，最终的变化列必须仍与逐像素参考相同。完整编码重新比较了 1384 × 900、1661 × 1080 和 1920 × 1080。[进程耗时、能量与限制](../../docs/collaboration/handy-frame-efficiency.md#mac-91-再测三种输出尺寸)。

## Windows RC 30 的行块核对

[实验结果与范围](../../docs/collaboration/handy-frame-efficiency.md#在-mac-上复核-windows-的重复采集)。Windows 代码固定在 [d250413](https://github.com/CroissanTTs/handy/tree/d2504130e9c8cfab86119eefc816df1c72a6b23a)。脚本从本地 Git 对象读取 `windows` 的包入口、`office_budget`、`office_delta` 和 `office_adaptive`，保存在独立临时目录。不会跟随远端分支、自动下载工具或改写检出文件。

### 运行条件

在项目根目录使用单独的 Python 3.12 环境。示例中的 `python` 指这个解释器。已测依赖为 Pillow 12.3.0、nanoarrow 0.10.0、CFFI 2.1.1。保留固定版本便于两边复核，不需将这些依赖加入产品的打包清单。需有可用的 `clang`、`rustc` 和系统链接器。Mac 还会包含 [ControllerUsage.h](../mobile-lab/ControllerUsage.h)。没有读取到有效的能量计数时，结果里不生成平均能量。

先人工审查脚本、两份原生函数和引用的固定 Windows 代码。Mac 已运行完整对照。Windows x64 的[独立复核](../../docs/collaboration/handy-frame-efficiency.md#windows-x64-上的复制对照)用 PyArrow 拆分复制开销，未编译这里的 Rust 代码。要复测四种路径，Windows 还需准备 Clang、Rust 和系统开发环境。建议先做下列检查，成功后每次只测一项。macOS 在每条命令前加 `nice -n 19`。

```sh
python -B scripts/column-study/verify_pc_bands.py
python -B scripts/column-study/pc_bands.py renewal --width 1920 --strategy auto --rows
python -B scripts/column-study/pc_bands.py equal --width 1920 --strategy auto --rows
python -B scripts/column-study/pc_bands.py edge --width 1920 --strategy auto --rows
```

先用 `auto` 在 1180 × 820、1366 × 768、1661 × 1080、1920 × 1080、2560 × 1440 各测三项。只需传宽度。再用 `office` 复测 1920 × 1080。启动时分别在临时目录编译 C 与 Rust 库，完成后释放库并清理目录。没有 GPU 采集、视频编码、TLS、真实用户输入或屏幕渲染。

| 场景 | 采样 | 换图和发包规则 |
| --- | ---: | --- |
| `renewal` | 9600 | 每 24 次更换为像素相同的另一张图，其余复用同一对象。核对 400 次，只在移动光标时发包。 |
| `equal` | 720 | 两张内容相同的图交替出现。每次核对，只在移动光标时发包。 |
| `edge` | 720 | 右下角末像素往返变化。每次都应有更新。 |

### 如何解释结果

`rc30` 是原始编码路径。其余三组只在本进程临时替换 `_changed_bands`。`c` 和 `rust` 经同一接口读取不可变的 Pillow RGB 图像。`copy` 将两份视图复制为独立字节后调用和 `c` 相同的函数。该组用来核对复制的代价，不代表原版的内存上限。四轮顺序为原版、C、复制、Rust，然后 C、Rust、原版、复制，然后 Rust、复制、C、原版，最后复制、原版、Rust、C。

- `--rows` 附带每一轮的结果，默认只输出汇总。时间单位为每次采样毫秒，进程能量单位为每次采样毫焦。短预热不参与统计。Windows 不填 Mac 专有的进程计数。没有真实系统测量时，不把时间折算成电量。
- 每组核对顺序、发包时刻、每个包的类型与字节摘要、实际进入原生核对的次数和是否回退。只有四种实现产出一致才计算均值。遇到不连续图像时会退回原逻辑，计量过程拒绝把回退混入成功样本。
- 直接读取仅用于本程序构造的不可修改图片。调用时检查缓冲大小、行布局、像素格式和范围。调用结束后不得保留指针。禁止将仍可被改写的图片或已经解除映射的显存作为输入。
- 比较 CPU、进程能耗及指令数时保留所有场景和轮次，包括方向相反的结果。实机还要核对 CPU 架构、实际依赖体积、是否频繁产生新图片、采集方式、画质和输入回显。公共反馈只发版本和汇总数值。
