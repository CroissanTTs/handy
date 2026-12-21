# Apple 87 复核 Android RC 30

以 [Apple fc868cb](https://github.com/CroissanTTs/handy/commit/fc868cbeb76e58c1590709485a71428c83f2935c) 的控件表、样图和检查脚本为准。[新版核对补丁](../../patches/apple-87-android-rc30-checks.patch) 用于 Apple 分支已包含 RC 27 至 RC 29 的情况，不叠加面向候选稿的旧补丁。只涉及移动控件核对和合成连接检查脚本，不改 App 或实机记录。

| Android 版本 | 固定代码 | 核对时依据 | 当前表新增或变更 | 20 个传输类 |
| --- | --- | --- | --- | --- |
| [RC 28](windows-apple-android-rc28.md) | [7fd2efb](https://github.com/CroissanTTs/handy/commit/7fd2efb1d72123797d1de16c8d09129d0eadb9ab) | Apple 86，150 项 | 25 项 | 基线 |
| [RC 29](windows-apple-android-rc29.md) | [7f90ae0](https://github.com/CroissanTTs/handy/commit/7f90ae076db2f7177b2016c8c3fa5b7dbf03ed15) | Apple 87 候选，157 项 | 18 项 | 与 RC 28 相同 |
| [RC 30](windows-apple-android-rc30.md) | [5ea5277](https://github.com/CroissanTTs/handy/commit/5ea5277e1c7d3981dcb88f75b6c04cdbbd6d62d0) | Apple 87，175 项 | 0 项 | 与 RC 29 相同 |

这里的变更数是设计表行的差异。界面实现与手感要单独核对。RC 30 统计为 137 项对齐、38 项平台差异。M26.17、M26.19、M27.4 的差异由 Android 侧记录，保留给 Apple 侧复核。W-065 的键盘工具栏示例已收到。f2b5fd9 调整了原稿索引，没有改变这 175 项的具体字段，补充实测依据另按 A-063 跟进。

## 在 Mac 检查

本地 Git 需要包含上表列出的提交。核对补丁的 Git 内容 SHA-256 为 `6ad3d6a8e68284f9c85c98771d9b4b4ee0b7bc9f69961f2b1bfabb1e51eec78b`。在独立的 Apple 87 检查目录中合入后，可执行以下命令。如果 Apple 端已有这两个开关，可直接运行已有脚本。

```sh
python3 -B scripts/check-handy-mobile-controls.py --android-rc30
python3 -B scripts/check-handy-mobile-controls.py --android-rc30 --page M27
python3 -B scripts/check-android-mac-lock.py --rc30 --covers --provider "$PROVIDER_JAR"
```

最后一条需要在 Mac 预先设置 `PROVIDER_JAR` 指向已校验的 bcprov-jdk18on-1.85.2.jar。Windows 端已比对 20 个传输类、编译检查器并模拟验证命令分派。未在 Windows 运行 Mac 原生回环，未记为实机通过。

## 后续变更

运行 Windows 分支的 `python -X utf8 -IB scripts/check_mobile_design.py --apple origin/codex/apple` 可看到新增行、图稿和实现文件。表格内容与实际界面需分别复核。若只有 Apple 实现发生变化，请同步对应的控件表与合成样图。
