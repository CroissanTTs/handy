import CryptoKit
import Foundation

extension Sequence where Element == UInt8 {
    var hex: String { map { String(format: "%02x", $0) }.joined() }
}

public enum PCChannel: String, Codable {
    case pair, desktop = "adaptive-v3", files = "files-v1", fileBrowser = "files-v2", clipboard = "clipboard-v1"
    case clipboardSync = "clipboard-sync-v1"
    case microphone = "mic-opus-v1"
    case deviceName = "device-name-v1"
    case splitDesktop = "adaptive-v4", splitInput = "input-v1"
    case desktopRelease = "desktop-release-v1"
    case desktopStatus = "desktop-status-v1", desktopOwner = "desktop-owner-v1"

    var needsSession: Bool {
        self == .splitInput || self == .clipboardSync || self == .microphone ||
            self == .desktopRelease || self == .desktopOwner
    }
    var isDesktopQuery: Bool { self == .desktopStatus || self == .desktopOwner }
}

/// An old peer can omit the field. A peer that sends null or a non-boolean
/// cannot establish a durable pairing by accident.
struct PCPairApproval: Decodable {
    let temporary: Bool
    private enum CodingKeys: String, CodingKey { case type, temporary }

    init(from decoder: Decoder) throws {
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        guard try fields.decode(String.self, forKey: .type) == "paired" else {
            throw OfficeWire.Failure.invalidConfiguration
        }
        temporary = fields.contains(.temporary) ? try fields.decode(Bool.self, forKey: .temporary) : false
    }
}

/// How the controller identifies this visit. A selected visit is authorized
/// only by a temporary receiver with a preselected device and a live grant.
public enum PCVisit: Sendable {
    case regular, guest, selected

    fileprivate var label: String {
        switch self {
        case .regular: return PCProof.appleName
        case .guest: return PCProof.appleGuestName
        case .selected: return "Handy Apple/Selected-v1"
        }
    }
}

public struct PCProof: Codable {
    /// A signed label can only narrow what is offered. Neither label can
    /// identify a trusted device or take the place of the owner's decision.
    public static let appleName = "Handy Apple"
    public static let appleGuestName = "Handy Apple Guest"

    /// A-027. Only consult these labels after checking the signature. A label
    /// may request a less privileged visit or a reply format, never a grant.
    public static func isVisitor(_ name: String?) -> Bool {
        name == appleGuestName || name == "Handy Windows Guest" || name == "Handy Android Guest"
    }

    static func acceptsTemporaryFlag(_ name: String?) -> Bool {
        guard let name else { return false }
        if isVisitor(name) || name == appleName || name == "Handy Android v2" { return true }
        let prefix = "Handy Windows - "
        return name.hasPrefix(prefix) && name.dropFirst(prefix.count).contains { $0 != " " }
    }
    public let type, key, name, signature: String
    public let codec: PCChannel
    public let session: String?

    private static func bytes(_ value: String, count: Int) throws -> Data {
        guard value.utf8.count == count * 2,
              value.utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }) else {
            throw OfficeWire.Failure.invalidIdentity
        }
        var bytes = Data()
        var digits = value.makeIterator()
        while let first = digits.next(), let second = digits.next() {
            bytes.append(UInt8(String([first, second]), radix: 16)!)
        }
        return bytes
    }

    static func validName(_ name: String) -> Bool {
        (1...63).contains(name.unicodeScalars.count) &&
        name.unicodeScalars.allSatisfy { CharacterSet.alphanumerics.contains($0) || "_. -".unicodeScalars.contains($0) } &&
        !name.allSatisfy { $0 == " " }
    }

    private static func challenge(_ host: String, _ nonce: String, _ channel: PCChannel,
                                  _ name: String, _ session: String?, selected: Bool = false) throws -> Data {
        _ = try bytes(host, count: 32)
        if selected {
            guard name == PCVisit.selected.label, [.desktop, .splitDesktop, .splitInput, .fileBrowser].contains(channel)
            else { throw OfficeWire.Failure.invalidIdentity }
        }
        guard nonce.utf8.count == 43, nonce.utf8.allSatisfy({
            (65...90).contains($0) || (97...122).contains($0) || (48...57).contains($0) || $0 == 45 || $0 == 95
        }), selected || validName(name) else { throw OfficeWire.Failure.invalidIdentity }
        var fields = ["LRPC1", host, nonce, channel.rawValue, name]
        if channel == .microphone, session == nonce || isVisitor(name) {
            throw OfficeWire.Failure.invalidIdentity
        }
        if channel.needsSession {
            guard let session, session.utf8.count == 43, session.utf8.allSatisfy({
                (65...90).contains($0) || (97...122).contains($0) || (48...57).contains($0) || $0 == 45 || $0 == 95
            }) else { throw OfficeWire.Failure.invalidIdentity }
            fields.append(session)
        } else if session != nil { throw OfficeWire.Failure.invalidIdentity }
        return Data(fields.joined(separator: "\n").utf8)
    }

    public init(identity: Curve25519.Signing.PrivateKey, host: String, nonce: String,
                channel: PCChannel, name: String, session: String? = nil) throws {
        try self.init(identity: identity, host: host, nonce: nonce, channel: channel,
                      label: name, session: session, selected: false)
    }

    /// Only the outgoing, typed visit can request the reserved label.
    /// Generic name validation and verification remain unchanged on the Mac.
    init(identity: Curve25519.Signing.PrivateKey, host: String, nonce: String,
         channel: PCChannel, visit: PCVisit, session: String? = nil) throws {
        try self.init(identity: identity, host: host, nonce: nonce, channel: channel,
                      label: visit.label, session: session, selected: visit == .selected)
    }

    private init(identity: Curve25519.Signing.PrivateKey, host: String, nonce: String,
                 channel: PCChannel, label name: String, session: String?, selected: Bool) throws {
        type = "pc_auth"
        key = identity.publicKey.rawRepresentation.hex
        self.name = name
        codec = channel
        self.session = session
        signature = try identity.signature(for: Self.challenge(host, nonce, channel, name, session, selected: selected)).hex
    }

    public func verify(host: String, nonce: String) throws -> Data {
        guard type == "pc_auth" else { throw OfficeWire.Failure.invalidIdentity }
        let publicKey = try Curve25519.Signing.PublicKey(rawRepresentation: Self.bytes(key, count: 32))
        guard try publicKey.isValidSignature(Self.bytes(signature, count: 64),
                                             for: Self.challenge(host, nonce, codec, name, session)) else {
            throw OfficeWire.Failure.invalidIdentity
        }
        return publicKey.rawRepresentation
    }

    public func checkCode() throws -> String {
        let digits = SHA256.hash(data: try Self.bytes(signature, count: 64)).prefix(6).hex.uppercased()
        return "\(digits.prefix(4)) \(digits.dropFirst(4).prefix(4)) \(digits.suffix(4))"
    }
}
