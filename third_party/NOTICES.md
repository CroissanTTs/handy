# 第三方组件与源码

Handy（原名 LAN Remote）使用以下开源组件。组件名称、标识和商标属于各自权利人。本项目不代表 Moonlight、Sunshine 或其作者。本目录保留已取得的许可证原文，依赖自身携带的许可证和通知仍适用。

| 组件 | 固定版本/来源 | 许可证与用途 |
| --- | --- | --- |
| Moonlight Android | [commit b48494cb96bff23d8886c4775cc4f39a1075495d](https://github.com/moonlight-stream/moonlight-android/tree/b48494cb96bff23d8886c4775cc4f39a1075495d) / v12.2 | GNU GPLv3；安卓客户端基础。`Moonlight-LICENSE.txt` 为上游许可证原文 |
| Moonlight 官方 JNI 二进制 | [v12.2 nonRoot APK](https://github.com/moonlight-stream/moonlight-android/releases/tag/v12.2) | 来自校验过的官方 APK，含其上游原生依赖；对应 Git 提交及递归子模块由根锁文件指定。自有 UTF-8 JNI 桥源码在 `native/` |
| Sunshine | [v2026.914.233613](https://github.com/SunshineStream/Sunshine/releases/tag/v2026.914.233613) | GNU GPLv3；Windows 接收与编码。`Sunshine-GPL-3.0.txt` 附 GPLv3 文本；保持官方二进制及其随附资产 |
| Bouncy Castle bcprov | [1.85.2](https://www.bouncycastle.org/download/bouncy-castle-java/) | Bouncy Castle 许可证；`BouncyCastle-LICENSE.txt` 从固定 JAR 提取 |
| ZXing core | [3.5.3](https://github.com/zxing/zxing/tree/zxing-3.5.3) | Apache License 2.0；二维码编码/解码 |
| Python / Tkinter | 构建环境 Python 3.10+ | Python Software Foundation / Tcl-Tk 各自许可证；PyInstaller 收集运行时随包文件 |
| qrcode | [8.2](https://pypi.org/project/qrcode/8.2/) | BSD；Windows 二维码生成 |
| Pillow | [12.3.0](https://pypi.org/project/pillow/12.3.0/) | HPND/Pillow 许可证；Windows 二维码图像 |
| cryptography | [46.0.3](https://pypi.org/project/cryptography/46.0.3/) | Apache-2.0 OR BSD-3-Clause；一次性授权信封的 RSA-OAEP 解密；随包保留许可证及底层组件通知 |
| pystray | [0.19.5](https://pypi.org/project/pystray/0.19.5/) | LGPLv3；Windows 托盘；未修改的 Python 包及许可证随包，源码可由此版本链接获得 |
| PyInstaller | [6.17.0](https://pyinstaller.org/) | GPLv2-or-later 与引导器例外；Windows 构建工具及打包引导器 |
| PyAV / FFmpeg | [PyAV 17.0.1](https://github.com/PyAV-Org/PyAV/tree/v17.0.1) | Windows 自适应视频。打包前请核对 [FFmpeg 和 x264 的许可与构建信息](PyAV-FFmpeg-NOTICES.md) |

Android 的其余 Java 依赖（bcpkix、jcodec、OkHttp、JmDNS、ShieldControllerExtensions、desugar_jdk_libs）、官方 JNI 内含的原生组件以及 Sunshine 内含的 FFmpeg/编码/网络库，均沿用上游各自的许可证与通知。精确直接依赖在补丁中的 Gradle 文件，原生递归依赖在上游锁定提交的 gitlinks；不要用本简表替代各项目完整许可证清单。

## 对应源码与修改

公开仓库包含项目源码、[Android 补丁](../patches/android.patch) 和[依赖锁定文件](../dependencies.lock.json)。按 [README](../README.md) 运行 `prepare.py` 获取固定 Moonlight 提交及其递归子模块并应用补丁，即可还原修改后的安卓源码。自有代码与对 GPL 组件的修改以 GNU GPLv3 提供，保留上述来源及原有版权声明。

Sunshine Windows 二进制没有作源码修改，其对应源码在 [Sunshine 固定发布标签](https://github.com/SunshineStream/Sunshine/tree/v2026.914.233613)；克隆该标签并初始化递归子模块可取得其构建依赖与上游构建说明。官方 Moonlight 二进制的递归源码见上表固定提交。第三方源码不全部复制进此小型验证包，获取这些源码需要网络；本包不应被视为完成了所有依赖的独立转授权审计或长期分发安排。

下载来源与实际文件 SHA256 以 `dependencies.lock.json` 为准。Windows 私钥、配对状态和日志不属于第三方分发输入；打包脚本从重新校验并解压的官方 Sunshine ZIP 取文件，排除 `config/`、日志、证书与状态文件。
