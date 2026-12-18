import CryptoKit
import Foundation

extension Sequence where Element == UInt8 {
    var hex: String { map { String(format: "%02x", $0) }.joined() }
}

public enum PCChannel: String, Codable {
    case pair, desktop = "adaptive-v3", files = "files-v1", fileBrowser = "files-v2", clipboard = "clipboard-v1"
    case deviceName = "device-name-v1"
    case splitDesktop = "adaptive-v4", splitInput = "input-v1"
}

public struct PCProof: Codable {
    /// A signed label can only narrow what is offered. Neither label can
    /// identify a trusted device or take the place of the owner's decision.
    public static let appleName = "Handy Apple"
    public static let appleGuestName = "Handy Apple Guest"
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
                                  _ name: String, _ session: String?) throws -> Data {
        _ = try bytes(host, count: 32)
        guard nonce.utf8.count == 43, nonce.utf8.allSatisfy({
            (65...90).contains($0) || (97...122).contains($0) || (48...57).contains($0) || $0 == 45 || $0 == 95
        }), validName(name) else { throw OfficeWire.Failure.invalidIdentity }
        var fields = ["LRPC1", host, nonce, channel.rawValue, name]
        if channel == .splitInput {
            guard let session, session.utf8.count == 43, session.utf8.allSatisfy({
                (65...90).contains($0) || (97...122).contains($0) || (48...57).contains($0) || $0 == 45 || $0 == 95
            }) else { throw OfficeWire.Failure.invalidIdentity }
            fields.append(session)
        } else if session != nil { throw OfficeWire.Failure.invalidIdentity }
        return Data(fields.joined(separator: "\n").utf8)
    }

    public init(identity: Curve25519.Signing.PrivateKey, host: String, nonce: String,
                channel: PCChannel, name: String, session: String? = nil) throws {
        type = "pc_auth"
        key = identity.publicKey.rawRepresentation.hex
        self.name = name
        codec = channel
        self.session = session
        signature = try identity.signature(for: Self.challenge(host, nonce, channel, name, session)).hex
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
