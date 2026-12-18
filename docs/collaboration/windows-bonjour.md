# Apple 在局域网发现 Windows · A-006

## 如何使用

在 Windows 启动常规共享，选中本机 Wi-Fi 或有线局域网的 IPv4 地址，主动开启 Bonjour 发现。同一局域网的设备能看到连接地址和服务端口。Apple 端打开查找界面，选中一台电脑后仍要走原有的证书校验和设备授权。地址提示不能证明设备的身份。

关闭发现、停止接收或切换临时共享会撤销公告。换地址要先撤销原公告。网络或网卡发生变化时，检查所选地址并重新开启发现。Windows 提示已发布仅表示系统接受了公告。校园网隔离、组播策略、系统防火墙和 Apple 本地网络权限都会影响查找结果。仍可扫码或手填地址。

## 互通边界

- [Apple PCNearby](https://github.com/CroissanTTs/handy/blob/ec87d9cc5705a059e39113d1ab7263dbb77f4668/ipad/Sources/OfficeDisplayCore/PCNearby.swift) 检查 `_handy-pc._tcp.`、`local.` 与 TCP 47993。[Apple 查找页面](https://github.com/CroissanTTs/handy/blob/ec87d9cc5705a059e39113d1ab7263dbb77f4668/AppleApp/Handy/NearbyComputers.swift) 仅在用户打开查找时短时间浏览。
- `windows/bonjour.py` 只在指定地址对应唯一、已连接的物理以太网或 Wi-Fi 网卡时请求发布。仅允许 RFC 1918 范围，拒绝环回、虚拟隧道、链路本地、共享地址范围和通配地址。公告仅用所选接口。服务实例和目标主机使用同一随机临时前缀，未附加 TXT 内容。程序不在发现消息中提供设备名称、配对材料或其他网卡地址。
- Windows 使用[系统 DNS-SD 注册请求](https://learn.microsoft.com/en-us/windows/win32/api/windns/ns-windns-dns_service_register_request)，指定非零接口和 mDNS。无需安装常驻服务，不修改防火墙，不改变二维码或既有 UDP 发现。
- [注册](https://learn.microsoft.com/en-us/windows/win32/api/windns/nf-windns-dnsserviceregister)和[撤销](https://learn.microsoft.com/en-us/windows/win32/api/windns/nf-windns-dnsservicederegister)均为异步操作。取消注册请求没有可靠的第二次回调保证，见 [Microsoft 对取消语义的说明](https://learn.microsoft.com/en-us/answers/questions/1332109/no-cancelled-callback-from-dnsserviceregister-afte)。工作线程在结果返回前保留原请求和回调。关闭时如注册仍在进行，迟到的成功会立即触发撤销。撤销未确认前不会发布下一条。系统卡住时客户端会提示，完全退出进程可终止该进程的注册。其他设备的缓存可能暂时保留旧条目。

## 已测和待测

运行 `python -m pytest -q tests/test_bonjour.py`。测试替换网卡表、注册和撤销操作，覆盖选项关闭、临时或非标准监听条件、地址范围、虚拟网卡、切换地址、网络变化、重复调用、异步失败、关闭竞态及超时回收。Windows 本地只加载系统函数并构造和释放内存中的合成记录。

仍需在获准的局域网实测 Windows 广播与 Apple 发现、名称冲突、缓存移除和跨设备配对。测试时先停止临时共享，使用无敏感内容的测试账号。关闭发现后重新打开 Apple 搜索核实条目消失，并确认已有的连接授权未改变。
