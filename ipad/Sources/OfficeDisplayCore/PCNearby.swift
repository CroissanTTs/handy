import Foundation
import Network

/// Untrusted discovery hints. A selection only fills the usual host field.
public enum PCNearby {
    public static let service = "_handy-pc._tcp."
    public static let domain = "local."

    public static func destination(_ name: String, port: Int) -> String? {
        guard port == Int(OfficeWire.port), let host = PCDestination.validated(name), name == host else { return nil }
        switch NWEndpoint.Host(host) {
        case .ipv4(let ip):
            let bytes = ip.rawValue
            guard bytes[0] != 127, PCPathPreference.supportsDirect(host) || (bytes[0] == 169 && bytes[1] == 254)
            else { return nil }
        case .ipv6(let ip):
            // A link-local v6 address would require a retained interface index.
            guard ip.rawValue[0] & 0xfe == 0xfc else { return nil }
        default: return nil
        }
        return host
    }

    /// Only interpret a complete Darwin socket structure with the exact advertised TCP port.
    public static func resolved(_ data: Data, servicePort: Int) -> String? {
        guard servicePort == Int(OfficeWire.port), data.count >= 2,
              data.first == UInt8(exactly: data.count) else { return nil }
        switch Int32(data[data.startIndex + 1]) {
        case AF_INET:
            guard data.count == MemoryLayout<sockaddr_in>.size else { return nil }
            let address = data.withUnsafeBytes { $0.loadUnaligned(as: sockaddr_in.self) }
            guard UInt16(bigEndian: address.sin_port) == OfficeWire.port else { return nil }
            let host = withUnsafeBytes(of: address.sin_addr) { IPv4Address(Data($0)) }
            return host.flatMap { destination($0.debugDescription, port: servicePort) }
        case AF_INET6:
            guard data.count == MemoryLayout<sockaddr_in6>.size else { return nil }
            let address = data.withUnsafeBytes { $0.loadUnaligned(as: sockaddr_in6.self) }
            guard UInt16(bigEndian: address.sin6_port) == OfficeWire.port else { return nil }
            let host = withUnsafeBytes(of: address.sin6_addr) { IPv6Address(Data($0)) }
            return host.flatMap { destination($0.debugDescription, port: servicePort) }
        default: return nil
        }
    }

    #if os(macOS)
    /// One LANREMOTE/1 broadcast from Mac, compatible with the Windows host.
    public struct Query {
        public static let port: UInt16 = 47994
        private let nonce: Data
        public init() { nonce = Data((0..<16).map { _ in UInt8.random(in: 0...255) }) }
        public var packet: Data { Data("LANREMOTE/1 DISCOVER\0".utf8) + nonce }
        public func matches(_ response: Data, port: UInt16) -> Bool {
            port == Self.port && response == Data("LANREMOTE/1 FOUND\0".utf8) + nonce
        }
    }
    #endif
}
