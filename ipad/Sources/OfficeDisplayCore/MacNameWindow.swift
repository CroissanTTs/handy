#if os(macOS)
import Foundation
import Network

/// The challenge must have begun *after* the corresponding desktop or file
/// authorization. A new operation with the same key cannot revive an old nonce.
struct MacNameWindow {
    private struct Source: Hashable {
        let key: String
        let host: NWEndpoint.Host
    }
    private var files = [Source: DeviceNameLease]()

    mutating func allow(_ key: String, _ address: NWEndpoint.Host, at now: DispatchTime = .now()) {
        files = files.filter { $0.value.valid }
        let source = Source(key: key, host: address)
        guard files.count < 16 || files[source] != nil else { return }
        let lease = DeviceNameLease()
        lease.limit(to: now + 15)
        files.updateValue(lease, forKey: source)?.close()
    }

    func candidate(_ key: String?, _ address: NWEndpoint.Host?) -> DeviceNameLease? {
        guard let key, let address, let item = files[Source(key: key, host: address)], item.valid else { return nil }
        return item
    }

    mutating func take(_ key: String, _ address: NWEndpoint.Host, nonceLease: DeviceNameLease?) -> DeviceNameLease? {
        guard let lease = candidate(key, address), lease === nonceLease else { return nil }
        return files.removeValue(forKey: Source(key: key, host: address))
    }

    mutating func clear() {
        for lease in files.values { lease.close() }
        files.removeAll()
    }

    static func matches(_ address: NWEndpoint.Host, source: NWEndpoint.Host?, live: DeviceNameLease?,
                        challenge: DeviceNameLease?) -> Bool {
        guard let live else { return false }
        return address == source && live === challenge && live.valid
    }

    static func source(_ link: NWConnection?) -> NWEndpoint.Host? {
        guard case .hostPort(let host, _) = link?.endpoint else { return nil }
        return host
    }

    /// Discovery is IPv4-only. Do not publish hostnames or interface suffixes.
    static func ipv4(_ host: NWEndpoint.Host) -> String {
        switch host {
        case .ipv4(let value): return value.rawValue.map { String($0) }.joined(separator: ".")
        case .ipv6(let value):
            let bytes = value.rawValue
            if bytes.prefix(12) == Data(repeating: 0, count: 10) + Data([255, 255]) {
                return bytes.suffix(4).map { String($0) }.joined(separator: ".")
            }
            return ""
        default: return ""
        }
    }
}
#endif
