# v0.8.6 扫码连接与局域网发现

## 扫码连接

1. Windows 选择手机可访问的地址并更新二维码。
2. 安卓点「＋ → 扫描连接二维码」，确认地址后点「连接」。扫码与手动输入使用同一套地址探测。第一次未收到主机信息时自动再试一次。
3. 新设备自动进入现有 Windows 授权流程。电脑点击「允许连接」后进入「桌面」「鼠标」列表。已有授权时可以直接进入该列表。

失败时页面保留地址并显示具体结果。重试同一地址会保留扫码时的主机指纹。已有信任记录与二维码冲突时，核对当前 Windows 接收端与二维码。

## 搜索局域网

Android 初次打开电脑列表会在本地进行一次 UDP 发现，也可从「＋ → 搜索局域网」重新搜索。App 保留了 Sunshine 的 mDNS，并对本地网段发出发现请求。Windows 伴随程序用 UDP 47994 回复，安卓收到后仍会验证该地址能返回主机信息。选择发现的电脑时，Windows 继续确认新设备授权。

两端更新后，在可信专用网络上为本解压目录运行 `firewall.ps1`，以启用新增发现端口。脚本只为本目录的 Windows 程序启用专用网络本地子网上的发现。校园 Wi‑Fi 隔离时，可以使用能互通的 Tailscale IP 扫码或手动连接。

[Tailscale 设备地址连接](https://tailscale.com/docs/how-to/connect-to-devices) · [Sunshine 的 Windows mDNS 注册](https://docs.lizardbyte.dev/projects/sunshine/latest/windows_2publish_8cpp.html)
