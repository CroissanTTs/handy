# Handy 多端界面设计 2.0

这是可离线打开的交互设计稿，版本号只用于区分设计方案。解压后直接打开 [index.html](index.html)，也可以单独复制该文件。图集和图册保留在完整包中。

[![Handy 桌面与手机双主题设计示意](previews/overview.png)](index.html)

| 想看什么 | 从这里开始 |
| --- | --- |
| 亲自切换系统、配色和页面 | [交互原型](index.html) |
| 授权和文件范围 | [设备与权限](index.html#platform=win&scene=access) · [四种状态对照图](previews/access-states.png) |
| 快速对照机型与颜色 | [机型图鉴](previews/devices.html) · [服务器示例](index.html#platform=win&scene=models&model=server) · [折叠屏授权](index.html#platform=win&scene=access&peer=fold) |
| 查看独立标志、字标和平台图标 | [标志对照](previews/devices.html#brand) · [素材说明](VISUALS.md) |
| 先了解整体布局与交互取舍 | [21 页图册](output/pdf/Handy-Design-2.0.pdf) |
| 放大看细节、对照各平台 | [75 张原图](previews/index.html) |
| 开发和视觉参数 | [界面规范](DESIGN.md) · [颜色、字体与画布参数](tokens.json) |

## 先试这四条路径

1. **电脑授权**　打开「共享本机」，点「核对请求」。开启「文件访问」后，点「范围」可以先选只读，再允许连接。进入「设备与权限」，在预览画面下方点「预览对方文件页」。返回后改成「仅传输目录」再试一次。
2. **手机与平板**　在预览顶栏切换机型和系统。点「连接桌面」后默认横屏，点旋转按钮看竖屏布局。「鼠标」可单独进入，遥控器可以选择平板画面校准。
3. **收发文件**　在电脑列表选择在线目标，打开「文件传输」。点上一级可以回到磁盘列表。打开目标目录，勾选多份样例文件下载，或把示例文件上传到当前目录。
4. **更换外观**　在「设备与权限」里选中设备，点设备插画或铅笔，选择外形与机身颜色。选「跟随识别」即可恢复。选中折叠屏时，从预览底栏点「预览对方文件页」，试试「合上」和「展开」。在顶栏切换到「机型图鉴」可以查看所有外观，也能将电脑或服务器放进列表预览。

二维码默认收起。电脑点「共享本机 → 扫码配对」展开，手机和平板从「添加电脑 → 扫码」进入。配对图案、地址和安全码均为示例。

在输入框之外可用 T 切换配色、R 旋转、左右方向键切页、Esc 返回。单独查看界面时，点底部中央的缩小按钮或按 Esc 返回评审工具。小屏会精简工具栏，可点下方的配色和旋转。图集点击图片可切换到原尺寸。图集的「进入对应功能」按平台和页面打开原型，勾选、输入和弹窗等临时状态需要自行操作。

## 演示边界

- 所有操作只影响当前预览。刷新后恢复样例，未写入操作系统权限、设备授权或真实文件。请勿在演示中输入个人资料或密钥。
- 没有实际网络连接、录音、桌面读取、系统剪贴板同步、传感器采样或操作系统分辨率切换。触感、画质、键盘弹出与跨设备延迟需要原生版本另测。
- 浏览器内验证覆盖 41 组平台、配色与尺寸组合，共 580 个页面布局及额外 164 个文件权限布局。交互脚本覆盖 186 次操作，图集另测 6 组窗口尺寸。机型测试另覆盖 92 个匹配与回退用例和 58 种机身配色组合。验证环境是 Windows 上的 Chromium，未做真机平台兼容性认证。

## 开发交接

常用文件如下。请改模板和样式后再重新生成成品。

| 文件 | 用途 |
| --- | --- |
| `tokens.json` | 语义颜色、字体、动效和设备尺寸 |
| `src/core.js`、`src/studio.js` | 数据、各平台外壳与设计预览工具 |
| `src/home.*`、`src/device-ui.*` | 选择电脑、连接入口、外观编辑和图鉴 |
| `devices.json`、`src/devices.js` | 机型、配色与样例匹配规则 |
| `src/hardware.js`、`src/chassis.js`、`src/screens.js` | 设备轮廓、机身细节和屏幕插画 |
| `assets/handy.svg`、`assets/handy-small.svg` | 标准和小尺寸标志源稿 |
| `src/pages.*`、`src/overlays.*` | 共享、授权、文件、设置和二级面板 |
| `src/session.*`、`src/actions.js` | 远程画面、输入、手势和模拟状态变化 |
| `src/artwork.js`、`assets/` | 本地绘制素材、图标、字体和排版库 |
| `src/book.html`、`src/gallery.html`、`src/visuals.html` | 图册、原图图集和机型图鉴模板 |
| `previews/screens/frames.json` | 画面名称、逻辑尺寸、平台、场景和主题 |

仅重建交互原型需要 Node.js，普通构建不需要联网。随附资源已打包。PDF 和截图步骤使用 Python、Playwright 和 Chromium。导出组合字标还需要 Python 的 `fonttools[woff]`。打包只需 Python 标准库。可通过环境变量 `HANDY_CHROME` 指定 Chrome 可执行文件。中文截图依赖系统中文字库。请在本目录执行下列命令。

```sh
node build.cjs
python tests/export_identity.py
python tests/export_devices.py
python tests/check_icons.py
python tests/models.py
python tests/flows.py
python tests/layout.py --extra
python tests/access.py
python tests/export_frames.py
python tests/gallery.py
python tests/visuals.py
python tests/book.py
python tests/verify_gallery.py
python tests/package_design.py ../handy-export
```

图集默认按 1.5 倍导出。打包命令会在指定的外部目录生成完整设计包和独立素材包，并比对压缩包内的文件与源文件。修改壁纸绘制代码后，可先运行 `python tests/render_art.py`，再重建原型和画面。只更新第三方资源时，使用 `node build.cjs --vendor <node_modules路径>`。资源版本见 [第三方声明](NOTICE.txt)，打包使用 esbuild 0.28.2。Handy 自研代码沿用[项目许可证](LICENSE)。
