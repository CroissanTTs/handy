import Foundation

/// An untrusted LAN Remote QR code. It can constrain TLS, never grant access.
/// The Windows host also advertises its legacy 47989 service. PC always uses OfficeWire.port.
public struct PCInvitation: Sendable, CustomStringConvertible, CustomDebugStringConvertible {
    public let host: String
    private let fingerprint: String
    private static let prefix = "lanremote://add?"
    public enum Failure: Error { case conflict }

    public init?(host: String, fingerprint: String) {
        guard host.utf8.count <= 253, host.utf8.allSatisfy({ $0 < 128 }),
              let name = PCDestination.validated(host), name == host.lowercased(),
              PCFingerprintChange.isDigest(fingerprint) else { return nil }
        self.host = name
        self.fingerprint = fingerprint
    }

    public init?(uri: String) {
        guard uri.utf8.count <= 512, uri.hasPrefix(Self.prefix),
              uri.utf8.allSatisfy({ (33...126).contains($0) }) else { return nil }
        var fields = [Substring: String]()
        let components = uri.dropFirst(Self.prefix.count).split(separator: "&", omittingEmptySubsequences: false)
        guard components.count == 3 else { return nil }
        for component in components {
            let pair = component.split(separator: "=", omittingEmptySubsequences: false)
            guard pair.count == 2, fields[pair[0]] == nil else { return nil }
            fields[pair[0]] = String(pair[1])
        }
        guard let port = fields["port"], port == "47989" || port == String(OfficeWire.port),
              let host = fields["host"]?.removingPercentEncoding, let fp = fields["fp"] else { return nil }
        self.init(host: host, fingerprint: fp)
    }

    public var uri: String {
        let encoded = host.replacingOccurrences(of: ":", with: "%3A")
        return Self.prefix + "host=\(encoded)&port=\(OfficeWire.port)&fp=\(fingerprint)"
    }

    /// Only called after the user chooses to connect. Existing bindings take precedence.
    public func checkedFingerprint(saved: String?) throws -> String {
        guard saved == nil || saved == fingerprint else { throw Failure.conflict }
        return fingerprint
    }

    public var description: String { "Handy 设备二维码" }
    public var debugDescription: String { description }
}
