# Handy 标志与设备外观

解压后打开[机型图鉴](previews/devices.html)。勾选「显示全部配色」可并排对照 58 组外观。点击图片进入交互原型，点击下方格式名打开独立素材。可直接试用[服务器](index.html#platform=win&scene=models&model=server)、[黄色 MacBook Neo](index.html#platform=win&scene=models&model=neo&finish=citron)或[折叠屏设备的授权页](index.html#platform=win&scene=access&peer=fold)。

## 标志

两块错开的屏幕表示控制端和被控端。前屏右下角留出一道指针轮廓，指针在深浅底色下都应保持通透。图形单独使用时也能表达远程操作。[查看组合字标与小尺寸效果](previews/devices.html#brand)。

- [标准标志](assets/handy.svg)用于 25 像素及以上。[小尺寸标志](assets/handy-small.svg)针对 16、20、24 像素做过调整。保留两屏之间的间距和指针尖端。
- `assets/brand/` 中，`mark-` 是无底色符号，`wordmark-` 是已经转为路径的横向组合字标，`app-` 是带底色的图标预览。后缀按背景命名。
- 石墨底 `#1B1C1E` 配琥珀色 `#FFB45F`，暖白底 `#FCFBF8` 配陶橙色 `#A94320`。陶橙底用暖白色标志。小图标单独使用符号。

| 平台 | 素材位置 | 用途 |
| --- | --- | --- |
| Windows | [主图标](assets/brand/windows/Handy.ico)、[深底托盘](assets/brand/windows/Handy-tray-dark.ico)、[浅底托盘](assets/brand/windows/Handy-tray-light.ico) | 选择与任务栏底色匹配的托盘版本 |
| macOS | [Handy.icns](assets/brand/macos/Handy.icns) | 应用图标 |
| iPhone、iPad | [AppIcon.appiconset](assets/brand/ios/AppIcon.appiconset/Contents.json) | 目录内含尺寸清单及图像，整组交付给 Xcode |
| Android | `assets/brand/android/res/` | 自适应图标前景、底色和多密度图标，资源名 `ic_handy` |
| 鸿蒙 | [Handy.png](assets/brand/harmony/Handy.png) | 1024 × 1024 正方形底稿，供后续平台适配 |

## 26 款外观

| 分类 | 设备 |
| --- | --- |
| Windows 和服务器 | 通用 Windows 电脑、台式机、笔记本、一体机、二合一、平板、迷你主机、机架式服务器 |
| Mac | 通用 Mac、Mac Studio、Mac Pro、Mac mini、iMac、iMac Pro、MacBook、MacBook Air、MacBook Pro、MacBook Neo |
| 手机 | Android 手机、iPhone、折叠屏手机、鸿蒙手机 |
| 平板 | iPad、Android 平板、鸿蒙平板 |
| 未识别的电脑 | 通用电脑 |

`assets/devices/svg/` 存放独立 SVG，`png/` 存放 840 × 492 的透明图，`small/` 存放 144 × 84 的列表图。每个目录各有 58 个文件。部分设备屏幕在 SVG 中内嵌 WebP 壁纸。渲染器缺少对应支持时应使用透明 PNG。列表图针对小尺寸调整了构图，建议保持原比例。

[机型表](devices.json)中每项的 `finishes` 按顺序列出可选颜色。首个颜色使用机型名作为文件名，其余使用 `机型--配色`。例如[默认折叠屏](assets/devices/svg/fold.svg)、[星光色折叠屏](assets/devices/svg/fold--cream.svg)和[银色折叠屏](assets/devices/svg/fold--silver.svg)。颜色用于区分设备，搭配仅作示意。

## 设备身份与外观

点「设备与权限」中的设备插画或铅笔可改外形、机身配色。「跟随识别」恢复样例匹配。折叠屏在「预览对方文件页」中可合上或展开，两种状态共用一条设备记录。修改外观不影响原有配对、权限和文件范围。刷新页面重置预览。

原型只处理本地样例。手机和平板样例有明确类型。Windows 样例可使用机箱类型，Mac 样例可使用机型标识。缺失或冲突时使用通用电脑或通用平台外观。设备名称、IP 地址和配色不参与身份核对。原型不采集硬件信息，也不在系统安装图标。

- Windows 样例的机箱分类参考 [Microsoft 的 Win32_SystemEnclosure 文档](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-systemenclosure)。外观映射是本设计的归类，例如机架机箱和刀片机共用服务器插画。
- Apple 机型标识参照各系列的辨认文档，链接保留在机型表的 `reference` 字段。可查阅 [MacBook Pro](https://support.apple.com/zh-cn/108052)、[MacBook Air](https://support.apple.com/zh-cn/102869)、[iMac](https://support.apple.com/zh-cn/108054) 和 [Mac Studio](https://support.apple.com/zh-cn/102231)。[MacBook Neo](https://www.apple.com.cn/macbook-neo/) 的样例标识参照 [EveryMac 的 Mac17,5 条目](https://everymac.com/ultimate-mac-lookup/?identify=Mac17%2C5)。
- 完整包另含界面和绘制源码、截图、PDF 与构建测试脚本。许可见 [LICENSE](LICENSE) 和 [第三方声明](NOTICE.txt)。
