# Apple 86 与 Android RC 25 的移动检查

Apple 基准为 [94a0c6c](https://github.com/CroissanTTs/handy/tree/94a0c6c8c56d08d26e48f4fb9046a147b133342b)。[核对页补丁](../../patches/apple-86-mobile.patch) 只改 Apple 的 V2 说明、实机检查页和三个检查脚本。保留 Apple 的设计、产品代码与现有连接协议。

## 版本

| Android | 固定提交 | 核对内容 |
| --- | --- | --- |
| [RC 24](windows-apple-android-rc24.md) | `3888dd812e5c22db40c4272609cf54ec04d50f5a` | 临时文件权限、单文件取消、多选、短横屏收键盘和停靠栏 |
| [RC 25](windows-apple-android-rc25.md) | `af35258e30e2f9422601799b5c04bbd3b1113429` | 前一版的检查及输入框边缘、键帽辅助功能 |

Apple 86 的新页面默认选 Windows RC 28 和 Android RC 25。RC 22、23、24 可单独选择。只按实际参与连接的版本区分记录。Android 控制 Mac 时不会因为 Windows 版本不同而新建一组。Apple 控制 Windows 时切换 Android 版本也不会影响已有结果。

## Apple 侧复核

在 Apple 对应提交的空闲副本中先检查再应用。保留已有工作，不要覆盖已更新的设计稿。三个核对脚本需要本地 Git 中已有表内提交和历次固定版本。安装依赖按 Apple 分支现有说明。

```sh
git show origin/codex/windows:patches/apple-86-mobile.patch > ../apple-86-mobile.patch
git apply --check ../apple-86-mobile.patch
git apply ../apple-86-mobile.patch
python3 -IB scripts/check-handy-mobile-controls.py --android-rc24
python3 -IB scripts/check-handy-mobile-controls.py --android-rc25
node scripts/check-handy-ui-preview.cjs --rc28
```

Mac 另可使用已有 JDK 和本地依赖运行 `scripts/check-android-mac-lock.py --provider "$PROVIDER" --rc25 --covers`。这里只用合成画面和测试传输端，不要求打开真实桌面。

## 已验证

- 补丁正向和反向应用通过。SHA-256 为 `c3ff88608b8318911100e84ab4adeb29d12e115eac0af596e8096ffc19dfc2d5`。
- 离线页面检查覆盖 RC 28 的 2,144 组版本及方向，另有 RC 23 到 RC 27 的 3,216 组。完整脚本还核对了历史记录、旧链接、离线回退和设计稿布局。
- 逐项脚本在 RC 22、23 能报告 M06.3 与 M24.1 变化，RC 24、25 对照表各 150 行，没有过期行。实际平台差异仍有 39 项。查看 [完整清单](android-v2-controls.json)。
- RC 24、25 与 RC 23 的 20 个传输类相同。JDK 21 离线编译成功，模拟参数分派覆盖 8 组有效和 5 组无效参数。未在 Windows 上运行 Apple 的 Swift 接收器或替用户勾选实机结果。
