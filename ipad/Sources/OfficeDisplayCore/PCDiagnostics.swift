import Foundation
import Network

/// Diagnostic values are a closed set. No endpoint, certificate, check code or system error text.
public enum PCStep: String, Equatable, Sendable {
    case address = "检查输入地址"
    case identity = "检查本地身份"
    case temporaryIdentity = "生成一次性身份"
    case tcp = "等待 TCP 连接和主机证书"
    case permission = "检查系统网络权限"
    case tls = "验证 TLS 证书"
    case hello = "等待主机身份挑战"
    case approval = "等待对方批准配对"
    case confirmation = "等待本机核对安全码"
    case authorization = "等待主机验证授权"
    case firstFrame = "等待完整首帧"
    case controls = "等待控制通道就绪"
    case ready = "连接已就绪"

    var timeout: String {
        switch self {
        case .address: return "解析主机名超时，请核对地址和网络"
        case .tcp: return "连接超时，尚未收到主机证书，请检查地址、网络和对方接收状态"
        case .permission: return "系统限制网络访问，请检查本地网络权限和网络策略"
        case .tls: return "TLS 验证超时"
        case .hello: return "TLS 已建立，等待主机身份挑战超时"
        case .approval: return "等待对方批准配对超时，请在两端重新核对"
        case .authorization: return "等待主机验证授权超时"
        case .firstFrame: return "已收到主机就绪消息，等待首帧超时"
        case .controls: return "等待控制通道就绪超时"
        default: return "会话接收超时"
        }
    }

    static func transportIssue(_ error: NWError, localNetworkDenied: Bool) -> (PCStep, String)? {
        if localNetworkDenied { return (.permission, "系统已阻止本地网络访问，请检查隐私与安全性中的本地网络权限") }
        switch error {
        case .posix(.EACCES), .posix(.EPERM): return (.permission, PCStep.permission.timeout)
        case .posix(.ECONNREFUSED): return (.tcp, "TCP 连接被拒绝，请确认对方已开始接收并核对端口")
        case .posix(.ENETUNREACH), .posix(.EHOSTUNREACH), .posix(.ENETDOWN):
            return (.tcp, "网络或主机不可达，请检查两端网络和地址")
        case .dns: return (.address, "无法解析主机名，请核对地址")
        case .tls: return (.tls, "TLS 握手失败，请核对对端服务和证书")
        default: return nil
        }
    }
}

/// Bound the initial approval and first usable frame independently from keepalive traffic.
public struct PCStartLimits: Sendable {
    let approval, firstFrame: Int
    public init(approvalSeconds: Int = 100, firstFrameSeconds: Int = 35) {
        approval = min(100, max(1, approvalSeconds))
        firstFrame = min(35, max(1, firstFrameSeconds))
    }
}

public enum PCDestination {
    /// Preserve the original address spelling used for Keychain lookup after trimming and lowercasing.
    public static func validated(_ raw: String) -> String? {
        let value = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard !value.isEmpty, value.utf8.count <= 253,
              value.utf8.allSatisfy({ (48...57).contains($0) || (97...122).contains($0) || [45,46,58].contains($0) })
        else { return nil }
        if value.contains(":") { return IPv6Address(value) != nil ? value : nil }
        if value.allSatisfy({ $0.isNumber || $0 == "." }) {
            guard value.split(separator: ".", omittingEmptySubsequences: false).count == 4,
                  IPv4Address(value) != nil else { return nil }
            return value
        }
        let hostname = value.hasSuffix(".") ? value.dropLast() : value[...]
        guard hostname.split(separator: ".", omittingEmptySubsequences: false).allSatisfy({
            (1...63).contains($0.utf8.count) && $0.first != "-" && $0.last != "-"
        }) else { return nil }
        return value
    }
}
