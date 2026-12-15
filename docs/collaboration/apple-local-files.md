# W-025 · Apple 控制端改用本机授权

[兼容补丁](apple-local-files.patch) 适用于 Apple 分支 `8d11e67dfb5dbcff7bff89bdc2dfe1d965623e2f`，对应 Windows 代码 `2f49fcce4cca65daa1054bfb5d0e9b89c82b3eeb`。两个版本均可从各自分支取到。此补丁未在 Apple 分支合并、签名或发布。

## 操作变化

- Mac、iPhone 和 iPad 共用的文件页移除「申请磁盘访问」「申请上传」和等待审批。打开时自动读取当前授权。电脑正在运行 Windows 完整版时，在被控电脑「文件访问」设置。Mac 接收端按原有「共享此 Mac」选项设置。
- 权限变化后，点「刷新位置」重新读取授权。「刷新目录」留在当前文件夹。收到上传回执前不得重新选择目标或自动重传。已获保存回执、但刷新被拒绝时，保留回执并清空失效位置。
- 移除申请请求的发送接口。旧客户端的申请仍由 Mac 端直接拒绝。Mac 端的共享时长和卷权限保持原样。后续若要支持 Mac 记住磁盘权限，请单独设计按接收端身份、配对密钥和系统文件授权绑定的存储，并明确收回入口。

## 在 Mac 上复核

从工作目录读取补丁，先对照本地开发版本。以下检查仅适合包含对应提交的干净副本。若本地已有更新，先逐项对照文件浏览器、多选、取消及上传回执的变更。请勿覆盖并行开发中的内容。

```bash
git fetch --no-tags origin codex/windows
win="$(git rev-parse FETCH_HEAD)"
candidate="$(mktemp -d)"
git show "$win:docs/collaboration/apple-local-files.patch" > "$candidate/local.patch"
git apply --check "$candidate/local.patch"
git apply --stat "$candidate/local.patch"
```

核对补丁和固定的 Windows 测试代码后，在验证副本应用并运行工程的 Apple 测试。保留现有签名和项目配置。

```bash
git apply "$candidate/local.patch"
swift test --package-path ipad --filter TransferPermissionTests
python3 scripts/check-apple-windows.py --rc13-3
```

请重新生成工程并验证 Mac、iPhone 和 iPad 编译、文件页以及 MacEntryCheck。联调使用临时配对、虚构卷和回环。预期首次只读显示磁盘，下载后由测试主机开放写入，手动刷新位置，上传到指定目录后收回权限。最后核对 12 条已认证的文件连接，不应出现远程申请或文件重发。

## 此处已验证的范围

Windows 侧已对照 GitHub 原文件的 Git 对象摘要，验证临时副本的正向、反向应用和字节一致性。变更涉及的保留 Swift 文件已做语法解析，两个 Python 脚本已解析。补丁新增的模拟主机和 Windows 测试客户端完成上述 12 次文件连接。Apple 原生编译、Swift 测试、系统选择器和设备签名需在 Mac 上完成。
