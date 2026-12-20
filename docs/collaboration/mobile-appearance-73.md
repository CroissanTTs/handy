# W-046 · iPhone 和 iPad 外观

[Apple 构建 74](https://github.com/CroissanTTs/handy/commit/c408686a583a8a6c8e0e289cf39fb7a0970fe32c) 已接入。Apple 端回报四份移动导出通过签名、最低目标和图标资源检查。隐藏窗口覆盖四种尺寸、重启状态和连接保持。iPhone 模拟器切到深色后因负载中断，iPad 模拟器和两代系统的真机验收仍待完成。详见 [Apple 验收记录](https://github.com/CroissanTTs/handy/blob/codex/apple/docs/apple-first-release.md)。

构建 74 及以上无需再次应用下方补丁。[原候选补丁](../../patches/apple-73-mobile-appearance.patch)基于 `codex/apple` 构建 73，提交 `982c4bf5f9980b0af846e9cb8a80dfb9c23f7b9e`，供复现与差异检查。Windows 和安卓均不需要更新协议。

## 用户可见效果

- iPhone 和 iPad 默认跟随系统深浅模式。打开「设置 → 本机与连接 → 界面外观」，可选「跟随系统」「浅色」和「深色」。选择保存在本机。设置页和主窗口同时更新，保留同一份会话状态。
- 继续使用现有的石墨与暖白色板。远端画面、黑边和连接权限保持原样。macOS 分支不读取这项偏好。
- iOS 和 iPadOS 最低目标保持 15.0。系统支持深色主屏图标时，由主屏幕外观控制图标。Handy 内的外观开关只调整应用界面。参见 [Apple 主屏幕图标说明](https://support.apple.com/en-us/121162)。
- Android RC 11 在「设置 → 外观」增加了本地桌面图标选择。在桌面会话的侧栏恢复了独立旋转键，覆盖「仅显示」与控制模式。Apple 若增加手动旋转，请保持本机旋转与远端分辨率设置独立。

## 在构建 73 工作副本复现

先确认分支已有改动是否重叠，再执行检查。补丁包含二进制资源，请通过 Git 取出，避免复制粘贴改动编码。

```sh
git fetch origin codex/windows
candidate="$(mktemp)"
git show FETCH_HEAD:patches/apple-73-mobile-appearance.patch > "$candidate"
git apply --stat "$candidate"
git apply --check "$candidate"
```

检查通过并确认范围后，在 Apple 开发分支用 `git apply "$candidate"` 接入。若已推进到新构建，请先看现有实现，保留 Apple 侧更新。

补丁将原来的 18 个 iOS 固定尺寸图位改为通用尺寸的普通和深色两个图位。普通版保留 Apple 73 的原始白底图，深色版由共用的 Handy 矢量标志绘制，留出约 16% 边距，背景透明。移除目录中未引用的 17 个旧尺寸文件，由资产编译器从 1024 图生成各尺寸。原有 Swift 导出脚本支持两种图位，macOS 图标绘制逻辑保留。详见 [Xcode AppIcon 设置](https://developer.apple.com/documentation/xcode/configuring-your-app-icon) 和 [Xcode 14 的单尺寸支持](https://developer.apple.com/documentation/xcode-release-notes/xcode-14-release-notes)。

## 验收

可独立采用[联调页补丁](../../patches/apple-73-mobile-check.patch)。在同一 Apple 73 基线上，只修改联调 HTML。版本菜单可选「Windows 0.15 RC 21 · Android 0.15 RC 11」，链接后缀为 `-rc21a11`。旧版链接和默认值保留。仅 Android 参与时分开记录 RC 10 与 RC 11。Windows 和 Apple 端点都未变的组合继续复用原记录。外观补丁与联调页补丁可以分开应用。

1. 用 Apple 现有构建流程验证 iPhone 和 iPad 两个目标与 macOS 目标，保持部署目标 15.0。确认资产目录没有孤立图位或缺失图标告警。
2. 在手机、平板横竖屏分别打开设置，试三个选项，关闭设置并冷启动。回到「跟随系统」后切换系统外观，检查连接页、设置、弹层和工具栏。在已连接的合成画面上确认切换不会重建会话或改变画面内容。
3. 在 iOS 或 iPadOS 18 及以上检查主屏幕浅色、深色和自动三种外观。15 系列检查普通图标和应用内两套主题。主屏图标不随应用内选择强制切换。
4. Windows 侧已检查补丁正向套用和反向还原、两张图的尺寸与边距，并分别解析 iOS、Mac Catalyst、macOS 和测试条件下的 Swift 源码。请在 Apple 状态文件回传 Xcode 构建和系统外观切换结果。
