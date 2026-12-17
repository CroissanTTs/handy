# W-032 · Apple 接入 Handy 设备名称

[值校验和单元测试补丁](apple-device-names.patch) 对应 Apple `e23be29cda8f8c2af30bcabbcfa342a9b15eed45`。在 Windows 上已检查补丁适用性和 Swift 语法。还需在 Mac 上编译和运行 XCTest。补丁只增加 Swift 类型和测试，应用行为保持不变。

## 先核验同一份样例

在 Apple 分支的干净副本中，从仓库根目录执行。若分支已实现同名类型，请直接对照[协议](../protocol/device-name-v1.md)与[样例](../protocol/device-name-v1.json)，保留正在开发的功能。

```bash
git fetch --no-tags origin codex/windows
win="$(git rev-parse FETCH_HEAD)"
scratch="$(mktemp -d)"
git show "$win:docs/collaboration/apple-device-names.patch" > "$scratch/names.patch"
git show "$win:docs/protocol/device-name-v1.json" > "$scratch/names.json"
git apply --check "$scratch/names.patch" &&
git apply "$scratch/names.patch" &&
HANDY_NAME_VECTOR="$scratch/names.json" swift test --package-path ipad --filter DeviceNameV1Tests
```

测试以样例内的毫秒值作为时钟。控制端 C 只有转交权限，修改由 B 签名。A 核对与 C 的会话、B 的现有授权和签名后，可以采用更新的名称。撤销 B、禁止本次修改、改目标、改时间或篡改字节时，原名均应保留。Python 和 Android 的相同样例测试位于 `tests/test_device_name_vectors.py` 和 `tests/test_android_device_names.py`。

## 接入顺序

1. 在 Apple 共用的设备记录中，为每个安装生成独立 Ed25519 名称密钥，私钥留在本机。固定名称公钥时必须已经核验对端 TLS 指纹或客户端配对身份。设备模型和外观仍走 `PCDeviceKind`、`PCDeviceArtwork`。分开保存用户离线修改、已确认名称、本机代号和按来源划分的发现记录。
2. 在 `PCPairing.swift` 增加 `device-name-v1`。先在 `MacReceiver.swift` 明确拒绝未启用的名称通道，避免落入桌面、输入和文件分支。`PCTransport.swift` 单独支持只提供 `handy-name-v1` 的 TLS 连接，严格校验证书和选中的 ALPN。连接必须使用与主会话相同的地址、端口、路径偏好和已保存身份。出现不支持、超时、指纹不符或主会话结束时，只终止名称交换。禁止重新配对、自动发现或降低校验要求。
3. 在 `PCSession.swift` 的首个实际显示回执后发起一次交换。文件端在 `PCFiles.swift` 取得正式授权后发起一次。接收端核验当前会话身份与地址，短连接文件操作只有 15 秒和一次机会。禁止启动应用、打开列表、更新局域网搜索、配对或后台轮询时同步。只有用户在活动会话中改名时才需要再次交换。
4. 复用 `OfficeWire` 的帧长度与 `PCProof`。在网络入口严格拒绝重复、未知或缺失字段，拒绝非整数、过深嵌套与超长输入，再调用补丁中的值校验。测试中的 `JSONDecoder` 只用于固定本地样例。Windows `device_name_wire.py` 和 Android `DeviceNameSync.java` 给出了线格式的限制。
5. 将 `directWriter` 绑定到本机授权表，每一步重查。只有本机和仍有直接授权的编辑者可更新本机名。Mac 接收端按本轮控制权限设定 `sessionAllowsRename`。比较 `(at, by, sig)`，原样转交，保持原作者和编辑时间。拒绝回执只能清除它对应的草稿。仅从别人列表获得的设备只允许修改本机代号。这个代号不能用作正式改名提议。
6. 每对设备都明确同意后才交换参与共享的线索。关闭时清理该来源。不能从线索写入证书、权限或可信列表。新设备先由用户确认地址并独立授权。类型未知时采用通用外观。首次只支持直接改名也可以先关闭 `share`，按 `peers=[]` 与 Windows 互通。

## 验收和交接

- 用合成身份验证未连接时零请求、直接改名、断线改名后重连、撤销原作者、拒绝过时回执和旧端回退。桌面、文件和输入时延均不应依赖此通道的完成。
- 分别检查 A 和 B、C 和 D 已连接后，A 和 C 才首次连接的情况。B 和 D 必须各自再次连接才能看见新条目。首次选择彼此时仍要配对，不继承任何访问权限。
- 在 `apple-status.json` 回执 W-032。请注明通过的测试、已接入的平台和剩余限制。无需真实指纹、地址、密钥、安全码、剪贴板或桌面内容。
