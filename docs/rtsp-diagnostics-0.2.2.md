# Android v0.2.2 RTSP 诊断版

当前实机已进入串流启动：主机日志出现 Executing Desktop，TCP 48010 出现手机连接，但未建立 streaming session，手机仅显示 RTSP handshake / -1。现有证据不足以区分接收空响应、解析、加密校验或其他具体步骤。

此版只增强诊断，不宣称修复 RTSP。Windows 仍使用 v0.2.1，端口、加密、视频参数、握手超时与配对流程不变；安卓版本为 0.2.2-diagnostics / code 5，同签名覆盖安装并保留数据。

错误窗口会尝试显示当前 App 进程中最近的原生 RTSP 错误，如 OPTIONS/DESCRIBE/SETUP/ANNOUNCE/PLAY 失败，响应解析或解密失败。使用只读 logcat、限制 PID/日志标签/条数/字节数，最多等待 1.5 秒后结束自有读取进程；不申请读取其他应用日志的权限，不清空系统日志，不连接诊断服务器。输出仅允许预定义错误文字与错误码，排除 URL、密钥、凭据或原始报文。OEM 禁止读取时保留原错误提示，仍可通过 USB 调试读取。

主机当前 ping_timeout 为 10000ms。对应版本 Sunshine 的 src/rtsp.cpp session_raise 同时使用该值作为整个待连接 RTSP 会话的寿命；到期会丢弃会话并对后续 TCP 连接静默关闭。实际 Tailscale 走 DERP 中继、测得一次 592ms RTT，这使总握手期限成为待验证的假设；尚未得到新一轮握手耗时或手机原生日志，不能把它写成已确认根因。

Java 回归验证只提取预定义 RTSP 错误，保留失败步骤、去除模拟日志中的密钥/URL/其他内容。构建与签名验证不代表实体手机已成功串流。下一步需复现一次并读取错误窗口中的“手机端 RTSP 诊断”。
