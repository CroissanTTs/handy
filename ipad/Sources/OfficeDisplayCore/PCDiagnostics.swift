import Foundation
import Network

/// Diagnostic values are a closed set. No endpoint, certificate, check code or system error text.
public enum PCStep: String, Equatable, Sendable {
    case address = "检查输入地址"
    case identity = "检查本地身份"
    case temporaryIdentity = "生成一次性身份"
    case tcp = "等待 TCP 连接和主机证书"
    case comparePlain = "1/2 · 普通 TCP"
    case compareSecure = "2/2 · TLS 和 hello"
    case plainConnected = "本机普通 TCP 已建立，未验证对端服务"
    case checkingTCP = "等待 TCP 连接"
    case connectedTCP = "TCP 已建立，等待 TLS 主机证书"
    case waiting = "系统正在等待可用网络，请检查路由和 VPN"
    case dns = "等待主机名解析，请检查名称和 DNS"
    case unreachable = "网络或主机不可达，请检查两端网络和地址"
    case permission = "系统限制网络访问，请检查网络权限和网络策略"
    case localNetworkDenied = "请在「隐私与安全性」的「本地网络」中检查 Handy 权限"
    case wifiDenied = "系统限制了 Wi-Fi 访问，请检查无线网络设置"
    case cellularDenied = "系统限制了蜂窝数据访问，请检查蜂窝网络设置"
    case vpnInactive = "所需 VPN 未连接，请检查 VPN 状态"
    case beforeCertificate = "TLS 中断，尚未收到可核验的主机证书"
    case certificateRejected = "主机证书核验未通过"
    case tls = "已收到主机证书，等待 TLS 握手完成"
    case hello = "TLS 已建立，等待主机 hello"
    case checkedHello = "hello 与本次证书一致"
    case approval = "等待对方批准配对"
    case confirmation = "已批准，核对本机身份"
    case authorization = "等待主机验证授权"
    case firstFrame = "等待完整首帧"
    case controls = "等待控制通道就绪"
    case ready = "连接已就绪"

    var timeout: String {
        switch self {
        case .checkingTCP: return "未确认 TCP 建立，请核对目标和 HandyCheck 的 TCP 到达计数"
        case .connectedTCP: return "TCP 已建立，未收到 TLS 主机证书，请核对服务和 TLS 计数"
        case .tcp: return "连接超时，尚未收到主机证书，请检查地址、网络和对方接收状态"
        case .dns: return "无法解析主机名，请核对名称和 DNS"
        case .waiting, .permission, .localNetworkDenied, .wifiDenied, .cellularDenied, .vpnInactive, .unreachable:
            return rawValue
        case .tls: return "已收到主机证书，TLS 握手未在期限内完成"
        case .hello: return "TLS 已建立，等待主机身份挑战超时"
        case .approval: return "等待对方批准配对超时，请在两端重新核对"
        case .authorization: return "等待主机验证授权超时"
        case .firstFrame: return "已收到主机就绪消息，等待首帧超时"
        case .controls: return "等待控制通道就绪超时"
        default: return "会话接收超时"
        }
    }

    var restricted: Bool {
        switch self {
        case .permission, .localNetworkDenied, .wifiDenied, .cellularDenied, .vpnInactive: return true
        default: return false
        }
    }

    var blocksRetry: Bool {
        restricted || self == .approval || self == .tls || self == .beforeCertificate || self == .certificateRejected
    }

    /// A generic waiting error may arrive before or after the more specific path update.
    /// A first-use permission prompt can also resolve during this same connection attempt.
    func pathUpdate(_ status: NWPath.Status, reason: NWPath.UnsatisfiedReason) -> PCStep {
        guard self != .tls, self != .beforeCertificate, self != .certificateRejected else { return self }
        if status == .satisfied { return .tcp }
        if reason == .localNetworkDenied { return .localNetworkDenied }
        if reason == .wifiDenied { return .wifiDenied }
        if reason == .cellularDenied { return .cellularDenied }
        if #available(macOS 14, iOS 17, *), reason == .vpnInactive { return .vpnInactive }
        return self == .tcp ? .waiting : self
    }

    func transportIssue(_ error: NWError, waiting: Bool) -> (step: PCStep, failure: String?) {
        if self == .tls { return (.tls, "已收到主机证书，但 TLS 握手失败，未进入 hello") }
        if self == .certificateRejected { return (self, rawValue) }
        // A TLS error alone does not imply a certificate was available for verification.
        switch error {
        case .posix(.ECONNREFUSED): return (.tcp, "TCP 连接被拒绝，请确认对方已开始接收并核对端口")
        case .tls: return (.beforeCertificate, "TLS 握手失败，尚未收到可核验的主机证书")
        default: break
        }
        let next: PCStep
        if restricted {
            next = self
        } else {
            switch error {
            case .posix(.EACCES), .posix(.EPERM): next = .permission
            case .posix(.ENETUNREACH), .posix(.EHOSTUNREACH), .posix(.ENETDOWN): next = .unreachable
            case .dns: next = .dns
            default:
                if !waiting && self == .tcp {
                    return (self, "连接中断，尚未收到可核验的主机证书，请检查接收状态")
                }
                next = self == .tcp ? .waiting : self
            }
        }
        return (next, waiting ? nil : next.timeout)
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
    public enum Failure: String, Error {
        case invalid = "请输入有效的 IP 或主机名"
        case port = "Handy 仅使用 TCP 47993，请省略端口或填写 :47993"
        case ipv6 = "请核对 IPv6 地址，附带端口时请使用 [IPv6]:47993 格式"
    }

    public static func validated(_ raw: String) -> String? { try? parse(raw).get() }

    /// Accept an optional default port without changing the host key used by existing bindings.
    public static func parse(_ raw: String) -> Result<String, Failure> {
        let value = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard !value.isEmpty, value.utf8.count <= 259,
              value.utf8.allSatisfy({ (48...57).contains($0) || (97...122).contains($0) || [45,46,58,91,93].contains($0) })
        else { return .failure(.invalid) }
        if value.hasPrefix("[") {
            guard let end = value.firstIndex(of: "]") else { return .failure(.ipv6) }
            let literal = String(value[..<end].dropFirst())
            guard IPv6Address(literal) != nil else { return .failure(.ipv6) }
            let suffix = value[end...].dropFirst()
            if suffix.isEmpty { return .success(literal) }
            guard suffix.first == ":" else { return .failure(.ipv6) }
            return withPort(suffix.dropFirst(), host: literal)
        }
        guard !value.contains("["), !value.contains("]") else { return .failure(.invalid) }
        // A bare IPv6 address is always one literal, including a numeric last group.
        if value.firstIndex(of: ":") != value.lastIndex(of: ":") {
            return IPv6Address(value) != nil ? .success(value) : .failure(.ipv6)
        }
        let parts = value.split(separator: ":", omittingEmptySubsequences: false)
        let host = String(parts[0])
        guard !host.isEmpty, host.utf8.count <= 253 else { return .failure(.invalid) }
        if host.allSatisfy({ $0.isNumber || $0 == "." }) {
            guard host.split(separator: ".", omittingEmptySubsequences: false).count == 4,
                  IPv4Address(host) != nil else { return .failure(.invalid) }
        } else {
            let hostname = host.hasSuffix(".") ? host.dropLast() : host[...]
            guard hostname.split(separator: ".", omittingEmptySubsequences: false).allSatisfy({
                (1...63).contains($0.utf8.count) && $0.first != "-" && $0.last != "-"
            }) else { return .failure(.invalid) }
        }
        return parts.count == 1 ? .success(host) : withPort(parts[1], host: host)
    }

    private static func withPort(_ digits: Substring, host: String) -> Result<String, Failure> {
        guard !digits.isEmpty, digits.allSatisfy(\.isNumber) else { return .failure(.invalid) }
        return digits == String(OfficeWire.port) ? .success(host) : .failure(.port)
    }
}
