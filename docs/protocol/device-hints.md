# 在桌面和控制器连接中交换设备外观

机型只用于选择插画。对端可以自报任意外观。身份、证书固定、签名、权限、目录范围和撤销仍按[现有协议](pc-v3-interop.md)独立核验。

## 协商与时序

仅在主连接上用 TLS ALPN 选择扩展。协议名只表明支持该功能，不能包含机型。

| ALPN | 认证与版本 | 原有能力 |
| --- | --- | --- |
| `handy-pc-tiles-hints-v1` | `pc_auth`，`adaptive-v4` | `handy-pc-tiles-v1`，首次配置要求 `tile_codec=dict-v1` |
| `handy-pc-hints-v1` | `pc_auth`，`adaptive-v4` | `handy-pc-v4`，首次配置不带 `tile_codec` |
| `handy-mobile-60-hints-v1` | `auth`，`adaptive-v4` | `handy-mobile-60-v1`，保留高刷新率条件 |
| `handy-mobile-regions-hints-v1` | `auth`，`adaptive-v4` | `handy-mobile-regions-v1`，不启用高刷新率 |
| `handy-mobile-edit-hints-v1` | `auth`，`adaptive-v3` | `handy-mobile-edit-v1`，保留批量输出，显示时可使用紧凑画面 |
| `handy-spatial-hints-v1` | `auth`，`adaptive-v3` | `handy-spatial-v1`，保留紧凑画面 |
| `handy-hints-v1` | `pc_auth` 或 `auth`，`adaptive-v3` | v3 显示或独立控制器 |

1. 只提供自己已实现的模式，保留原有回退顺序。Windows 桌面依次提供压缩图块、普通双通道、v3。前两项各自先提供带外观的版本，再提供原版。如果同一条已核对证书的连接没有选中 ALPN，Windows 按原版 v3 处理。选中旧协议或没有选中扩展时，所有消息保持原样。不得因签名、授权或传输失败重新协商降级。
2. `hello`、`pc_auth`、`auth` 和签名输入保持不变。客户端核对 TLS 证书和 `hello.host`，签名并发送认证消息后立即发送首条 `config`。只有选中表中协议时，才可在这条配置中加一个字符串字段 `device_kind`，例如 `"device_kind":"ipad"`。不等待新的确认包。
3. 接收端先验证签名和设备授权。仅在扩展连接上从首次配置取出这个可选字段，其余字段仍按原有严格格式检查。等待配置后须重新核验授权。已撤销的设备收到 `-4`，双方不记录外观。角色获准且成功取得会话后才可记录外观。接收端可在 `ready` 中带上自己的 `device_kind`。PC 连接保留 `platform` 和 `capabilities`，普通移动连接不增加这两个字段。
4. 客户端验证 `ready` 后按本次连接的证书指纹记忆外观。PC 连接的主机类型须与 `platform` 相符。`windows` 和 `macos` 可分别回退为 `pc` 和 `mac`。同平台的通用提示保留已知的具体类型。缺失、未知或类型不符的提示不授予能力，也不阻断会话。
5. 后续 `config`、发现、配对、独立输入通道、文件、粘贴、同步和剪贴板连接均不携带此字段。独立输入连接保留原协商方式和会话绑定。独立控制器的 `role=controller` 是主连接，区别于 `input-v1`。

## Android 主连接的 ALPN 顺序

表中每行按从左到右的优先级提供协议。普通移动连接按本次尝试的版本选一行。仅查看时从 v4 列表中去掉 `handy-mobile-edit-v1`。不支持 ALPN 时保留原流程并省略外观。

| 本次尝试 | 提供的协议 |
| --- | --- |
| 移动 v4 高刷新率 | `handy-mobile-60-hints-v1`、`handy-mobile-60-v1`、`handy-mobile-regions-v1`、`handy-mobile-edit-v1`、`handy-spatial-v1` |
| 移动 v4 普通刷新率 | `handy-mobile-regions-hints-v1`、`handy-mobile-regions-v1`、`handy-mobile-edit-v1`、`handy-spatial-v1` |
| 移动 v3 桌面 | `handy-mobile-edit-hints-v1`、`handy-mobile-edit-v1`、`handy-spatial-v1` |
| 移动 v3 仅查看 | `handy-spatial-hints-v1`、`handy-spatial-v1` |
| 移动 v3 独立控制器 | `handy-mobile-edit-hints-v1`、`handy-mobile-edit-v1` |
| PC 协议桌面，视频可用 | `handy-pc-tiles-hints-v1`、`handy-pc-tiles-v1`、`handy-pc-hints-v1`、`handy-pc-v4` |
| PC 协议桌面，兼容模式 | `handy-pc-hints-v1`、`handy-pc-v4` |
| PC 协议 v3 独立控制器 | `handy-hints-v1` |

Android 0.15 RC 3 的 PC 显示连接会在 Android 10 及以上检查 1080p AVC Baseline 解码器。自动均衡或视频优先且上限至少 1024 kbps 才提供视频候选。选中任一 PC 图块协议后，用原 PC 身份签名 `adaptive-v4`，首条 `config` 带 `tile_codec=dict-v1` 和 `input`。只有 `-hints-v1` 变体可携带机型。若只协商到 `handy-pc-hints-v1`，仍可交换机型，视频与字典均关闭。PC 只接受 H1，保留 `adapt=false`，不发送移动端的心跳扩展、缩放或局部视频配置。

先记录本次连接是否选中了扩展，再把选中的名称映射回原协议判断能力。保留 `offerEdit` 和 `offerSpatial` 的限制。独立控制器可使用批量输出，不能启用显示或剪贴板同步。允许紧凑画面的 v3 显示仍按原规则发送 `video_scale=compact`。不要把普通移动 v3 的扩展放入 v4 的列表。PC 独立输入通道仍只提供 `handy-pc-v4`。

## 类型与本地保存

使用[机型表](../handy-design/devices.json)中的短名称。原始硬件编号、固件内容、颜色和手动外观都不在扩展中发送。未知设备可以省略此字段。

| 平台 | 允许的 `device_kind` |
| --- | --- |
| Windows | `pc`、`tower`、`laptop`、`aio`、`convertible`、`winpad`、`winmini`、`server` |
| macOS | `mac`、`macstudio`、`macpro`、`mini`、`imac`、`imacpro`、`book`、`air`、`pro`、`neo` |
| 手机和平板 | `iphone`、`ipad`、`android`、`droidpad`、`fold`、`harmony`、`matepad` |

Windows 将外观单独原子写入应用私有目录的 `device-hints.json`，最多 256 条，读取上限 32 KiB。摘要和公钥都使用 64 个小写十六进制字符。只存键和机型，不记录地址、名称、证书原文或时间。删除该文件只会清除自动识别历史。更换证书或密钥后不能沿用旧的识别记录。

同一 Windows 进程内，控制端和被控端共用一个后台写入线程。相同目录和身份的重复更新合并，最多保留 64 条待写记录，队列满时丢弃最早的一条。队列排空后线程退出。线程启动失败或存储不可用时跳过相关提示，桌面和输入通道不等候写入。

| 观察对象 | 键 | 可用类型 |
| --- | --- | --- |
| 已核验的主机 | `host:` 加已固定 TLS 叶证书 DER 的 SHA-256 | Windows 或 macOS |
| 已授权的 PC 协议客户端 | `pc:` 加原始 Ed25519 公钥 | 全部，包括使用 PC 协议的手机或平板 |
| 已授权的普通移动客户端 | `mobile:` 加客户端证书 DER 的 SHA-256 | 手机和平板 |

Windows 在后台做一次 [GetSystemFirmwareTable](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-getsystemfirmwaretable) 的 `RSMB` 查询，读取上限 1 MiB。仅解析 [SMBIOS Type 3](https://www.dmtf.org/sites/default/files/standards/documents/DSP0134_3.7.1.pdf#page=38) 偏移 `05h` 的低七位，跳过固件字符串。按机型表的 `chassis` 归类，未完成、不可用、损坏或存在多个互相矛盾的类别时返回 `pc`。

## Apple 端接入

- 现有 iPad v3 客户端可只提供 `handy-hints-v1`。保持 [OfficeWire](../../ipad/Sources/OfficeDisplayCore/OfficeWire.swift) 的认证格式，在首次配置编码器和 `ready` 解码器中按本次连接的协商结果启用可选字段。按设备类型选 `ipad` 或 `iphone`，忽略窗口宽度、横竖屏和多任务布局。
- Mac 端将本地硬件机型标识与 `modelIDs` 精确匹配。旧式标识仅接受 `MacBookPro`、`MacBookAir`、`MacBook`、`Macmini`、`MacPro`、`iMacPro` 或 `iMac` 后跟两个逗号分隔、各在 1 至 99 之间且无前导零的十进制数字。现代 `MacNN,N` 缺少精确匹配时用 `mac`。例如 `Mac17,5` 发送 `neo`，`MacBookAir10,1` 发送 `air`。不发送原始标识。
- Mac 作为接收端时保持 `ready.platform=macos`，根据已实现的能力选择 v3、普通双通道或压缩图块扩展。仅实现 v3 或普通双通道也可与 Windows 交换外观。未升级的 Mac 仍可仅凭原有 `platform` 显示通用 Mac。
- 使用[回环测试](../../tests/test_device_profiles.py)核对旧版报文、双向识别、权限拒绝和身份隔离。这些测试使用合成证书、模拟输入和模拟画面，Apple 和 Android 真机需另行验证。
