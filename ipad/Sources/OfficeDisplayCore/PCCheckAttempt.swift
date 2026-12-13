import Network

/// One local comparison result. Never retain an endpoint, interface name, raw error or system report.
public struct PCCheckAttempt: Sendable, Identifiable {
    public enum Kind: String, Sendable {
        case plain = "1/2 · 普通 TCP"
        case secure = "2/2 · TLS 和 hello"
    }

    public enum Target: String, Sendable {
        case unknown = "未知"
        case same = "一致"
        case different = "不同"
    }

    public enum Proxy: String, Sendable {
        case unknown = "未知"
        case configuredOnly = "已配置，未使用"
        case unused = "未使用"
        case used = "已使用"
    }

    public var id: Kind { kind }
    public let kind: Kind
    public internal(set) var lastStep = PCStep.address
    public internal(set) var refused = false
    public internal(set) var result = ""
    public internal(set) var elapsedMS = 0
    public private(set) var pathTarget = Target.unknown
    public private(set) var pathType = "未知"
    public private(set) var pathStatus = "未知"
    public private(set) var proxy = Proxy.unknown
    public private(set) var previousAttempts: Int?
    public private(set) var waitReason: String?
    private var restricted = false

    init(kind: Kind) { self.kind = kind }

    // A DNS name and a resolved IP are not directly comparable. Never do an extra lookup.
    static func compare(_ requested: NWEndpoint, _ actual: NWEndpoint?) -> Target {
        guard case let .hostPort(host, port) = requested,
              case let .hostPort(remote, remotePort) = actual else { return .unknown }
        guard port == remotePort else { return .different }
        switch (host, remote) {
        case (.ipv4(let a), .ipv4(let b)): return a.rawValue == b.rawValue ? .same : .different
        case (.ipv6(let a), .ipv6(let b)): return a.rawValue == b.rawValue ? .same : .different
        case (.ipv4, .ipv6), (.ipv6, .ipv4): return .different
        default: return .unknown
        }
    }

    mutating func observe(_ path: NWPath, requested: NWEndpoint) {
        pathTarget = Self.compare(requested, path.remoteEndpoint)
        let types: [(NWInterface.InterfaceType, String)] = [
            (.loopback, "回环"), (.wifi, "Wi-Fi"), (.wiredEthernet, "有线"), (.cellular, "蜂窝"), (.other, "其他")
        ]
        let names = types.compactMap { path.usesInterfaceType($0.0) ? $0.1 : nil }
        pathType = names.isEmpty ? "未知" : names.joined(separator: " / ")
        switch path.status {
        case .satisfied: pathStatus = "可用"
        case .requiresConnection: pathStatus = "需连接"
        case .unsatisfied: pathStatus = "不可用"
        @unknown default: pathStatus = "未知"
        }
        if path.status != .satisfied {
            waiting(PCStep.tcp.pathUpdate(path.status, reason: path.unsatisfiedReason))
        }
    }

    mutating func waiting(_ step: PCStep, error: NWError? = nil) {
        if step.restricted {
            restricted = true
            waitReason = step.rawValue
        } else if !restricted {
            if case .posix(.ETIMEDOUT) = error {
                waitReason = "系统等待超时"
            } else if step != .waiting || waitReason == nil {
                waitReason = step == .waiting ? "系统等待网络，具体原因未知" : step.rawValue
            }
        }
    }

    mutating func established(usedProxy: Bool, proxyConfigured: Bool, previousAttempts: Int) {
        proxy = usedProxy ? .used : (proxyConfigured ? .configuredOnly : .unused)
        self.previousAttempts = previousAttempts
    }
}
