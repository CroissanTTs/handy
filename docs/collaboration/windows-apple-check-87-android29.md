# Apple 87 复核 Android RC 27 至 RC 29

[检查补丁](../../patches/apple-87-android-checks.patch) 以 [Apple 87 候选稿 78b8124](https://github.com/CroissanTTs/handy/commit/78b8124b3f7e21aa0b9334ba3ff99212d110ad91) 为基准，只改两个现有的检查脚本。保留原有对照表、已签名版本和实机记录。若 Apple 端已经更新过脚本，优先用当前脚本对照下表。补丁 SHA-256 为 `f8d5ff5c17efb69c60ce57f747eb8811682492c16ccfae50d2552b49ca2e4194`。

| Android | 代码 | 控件 | 与上版相比，20 个传输类中的变化 |
| --- | --- | --- | --- |
| [26](windows-apple-android-rc26.md) | [5aa0371](https://github.com/CroissanTTs/handy/commit/5aa03714e04ace635cbad59a791c07be6c03791e) | 111 项对齐，39 项差异 | 无 |
| [27](windows-apple-android-rc27.md) | [da68f39](https://github.com/CroissanTTs/handy/commit/da68f392eb52966526745f9a6032f4494b4f4573) | 115 项对齐，35 项差异 | 仅 `PcPairing`、`OfficeConnection` |
| [28](windows-apple-android-rc28.md) | [7fd2efb](https://github.com/CroissanTTs/handy/commit/7fd2efb1d72123797d1de16c8d09129d0eadb9ab) | 115 项对齐，35 项差异 | 无 |
| [29](windows-apple-android-rc29.md) | [7f90ae0](https://github.com/CroissanTTs/handy/commit/7f90ae076db2f7177b2016c8c3fa5b7dbf03ed15) | 122 项对齐，35 项差异 | 无 |

RC 27 起 M09.2、M11.3、M12.4、M14.1 需归入已对齐。加上 35 项平台差异，每行都要在 [Apple 的 39 项处理表](https://github.com/CroissanTTs/handy/blob/78b8124b3f7e21aa0b9334ba3ff99212d110ad91/docs/collaboration/handy-design-v2.md#android-rc-25-与-apple-86) 中恰好出现一次。RC 26 沿用原来的 39 项历史判断。RC 29 对照 87 候选稿，补齐 M26.6 至 M26.12。之前版本的报告会列出这 7 条新增项。

## 在 Android 一侧检查后续设计变化

[本地核对脚本](../../scripts/check_mobile_design.py) 从当前工作区的 [Android 记录](android-v2-controls.json) 取出已对照的 Apple 版本。在含两端历史的 Git 仓库运行。脚本只读本地文件和 Git 对象，不拉取代码、不切换分支，也不会运行对方的程序。第二条命令可以用已下载的提交号代替分支名。

```sh
python -X utf8 -IB scripts/check_mobile_design.py
python -X utf8 -IB scripts/check_mobile_design.py --apple origin/codex/apple
```

核对文案、图标、布局、显示条件、操作和依据。按页码和行号区分新增、移除和修改。移动界面代码、设备图、品牌资源或共用稿有变化时会列出文件，供人工判断。若改了界面但未附对应的逐控件表或原图，请向 Apple 端索取。不要仅凭文件变化改动 Android 的交互。

退出码 0 表示引用匹配，指定候选时没有待复核差异。1 表示有待复核内容。2 表示资料缺失、格式变化或本地核对记录有误。仍需用 Android 的界面测试和对应设备验证实际渲染及输入。

## 在 Mac 复核

在已有两端提交记录的本地仓库检查补丁能否应用。新脚本若已具备对应参数可直接运行检查。保留后续修改，不要为应用补丁回退版本。

```sh
git show origin/codex/windows:patches/apple-87-android-checks.patch | git apply --check -
git show origin/codex/windows:patches/apple-87-android-checks.patch | git apply -
python3 -IB scripts/check-handy-mobile-controls.py --android-rc27
python3 -IB scripts/check-handy-mobile-controls.py --android-rc28
python3 -IB scripts/check-handy-mobile-controls.py --android-rc29
python3 -IB scripts/check-handy-mobile-controls.py --android-rc29 --page M26
```

Mac 合成接收测试需要 JDK 21 和 Xcode。将 `$PROVIDER` 指向已有的 bcprov-jdk18on-1.85.2.jar，脚本会核对 SHA-256。依次使用临时目录及回环连接。不要用真实会话替代合成接收测试。

```sh
python3 -IB scripts/check-android-mac-lock.py --provider "$PROVIDER" --rc29 --covers
```

Windows 已检查补丁应用与撤销、八版设计引用、四组传输差异和七个故意不一致的控件示例，并编译原版 LockViewer 与 RC 29。参数分发的 72 个组合经模拟验证。传输差异检查另含 5 个正例、100 个反例，均在创建 Java 会话前停止。Mac 原生接收与真机验收仍由 Apple 端记录。
