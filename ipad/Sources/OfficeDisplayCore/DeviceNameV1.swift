import CryptoKit
import Foundation

/// Value-level checks only. The caller supplies an authenticated, directly
/// bound peer and fresh access decisions. No sockets, keychain or permissions.
enum DeviceNameV1 {
    static let alpn = "handy-name-v1"
    static let codec = PCChannel.deviceName.rawValue
    static let lifetime = 604_800
    private static let invalid = OfficeWire.Failure.invalidIdentity

    private static func unhex(_ text: String, bytes: Int) throws -> Data {
        let ascii = Array(text.utf8)
        guard ascii.count == 2 * bytes else { throw invalid }
        func digit(_ byte: UInt8) throws -> UInt8 {
            switch byte {
            case 48...57: return byte - 48
            case 97...102: return byte - 87
            default: throw invalid
            }
        }
        var data = Data()
        for i in stride(from: 0, to: ascii.count, by: 2) {
            let high = try digit(ascii[i])
            let low = try digit(ascii[i + 1])
            data.append((high << 4) | low)
        }
        return data
    }

    static func verify(_ signature: String, from author: String, bytes: Data) throws {
        let key = try Curve25519.Signing.PublicKey(rawRepresentation: unhex(author, bytes: 32))
        guard try key.isValidSignature(unhex(signature, bytes: 64), for: bytes) else { throw invalid }
    }

    static func challenge(host: String, nonce: String, server: Bool) throws -> Data {
        _ = try unhex(host, bytes: 32)
        guard nonce.utf8.count == 43, nonce.utf8.allSatisfy({
            (65...90).contains($0) || (97...122).contains($0) || (48...57).contains($0) || $0 == 45 || $0 == 95
        }) else { throw invalid }
        let role = server ? "server" : "client"
        return Data("Handy-name-link-v1\n\(host)\n\(nonce)\n\(role)".utf8)
    }

    struct Hello: Codable, Sendable {
        let type, node, proof, kind: String
        let host, share: Bool

        func check(pin: String, nonce: String, server: Bool, localNode: String, boundNode: String?,
                   offered: Bool) throws {
            guard type == "name_hello", node != localNode, boundNode == nil || boundNode == node,
                  !server || (host && (!share || offered)), kind.unicodeScalars.count <= 32 else {
                throw invalid
            }
            try verify(proof, from: node, bytes: challenge(host: pin, nonce: nonce, server: server))
        }
    }

    static func normalize(_ value: String) throws -> String {
        guard value.unicodeScalars.count <= 256 else { throw invalid }
        let clean = value.trimmingCharacters(in: .whitespaces).precomposedStringWithCanonicalMapping
        guard (1...32).contains(clean.unicodeScalars.count) else { throw invalid }
        var visible = false
        for scalar in value.unicodeScalars {
            switch scalar.properties.generalCategory {
            case .control, .format, .surrogate, .lineSeparator, .paragraphSeparator:
                throw invalid
            case .spaceSeparator, .enclosingMark, .nonspacingMark, .spacingMark, .privateUse, .unassigned:
                continue
            default: visible = true
            }
        }
        guard visible else { throw invalid }
        return clean
    }

    struct Edit: Codable, Equatable, Sendable {
        let node, name: String
        let at: Int64
        let by, sig: String

        private static func message(_ node: String, _ name: String, _ at: Int64) throws -> Data {
            _ = try unhex(node, bytes: 32)
            // Swift == considers composed and decomposed strings equivalent.
            // The bytes covered by the signature must correspond to the NFC spelling.
            let canonical = try normalize(name)
            guard at > 0, canonical.utf8.elementsEqual(name.utf8) else { throw invalid }
            return Data("Handy-name-edit-v1\n\(node)\n\(at)\n\(name)".utf8)
        }

        static func sign(_ raw: String, for node: String, at: Int64,
                         using key: Curve25519.Signing.PrivateKey) throws -> Self {
            let name = try normalize(raw)
            let signature = try key.signature(for: message(node, name, at))
            return Self(node: node, name: name, at: at, by: key.publicKey.rawRepresentation.hex, sig: signature.hex)
        }

        func check(target: String, now: Int64) throws {
            guard node == target, now > 0, at > 0, at - now <= 300_000 else { throw invalid }
            try verify(sig, from: by, bytes: Self.message(node, name, at))
        }

        func newer(than other: Self?) -> Bool {
            guard let other else { return true }
            return (at, by, sig) > (other.at, other.by, other.sig)
        }
    }

    /// For a proposed edit of this device. The relay and the author are different roles.
    static func accept(_ incoming: Edit?, over current: Edit?, localNode: String, now: Int64,
                       sessionAllowsRename: Bool, directWriter: (String) -> Bool) throws -> Edit? {
        guard let incoming else { return current }
        try incoming.check(target: localNode, now: now)
        guard sessionAllowsRename, incoming.by == localNode || directWriter(incoming.by),
              incoming.newer(than: current) else { return current }
        return incoming
    }

    static func localIPv4(_ address: String) -> Bool {
        guard address.utf8.count <= 15 else { return false }
        let fields = address.split(separator: ".", omittingEmptySubsequences: false)
        guard fields.count == 4 else { return false }
        var octets = [UInt8]()
        for field in fields {
            guard let octet = UInt8(field), String(octet) == String(field) else { return false }
            octets.append(octet)
        }
        switch (octets[0], octets[1]) {
        case (10, _), (172, 16...31), (192, 168), (100, 64...127): return true
        default: return false
        }
    }

    struct Card: Codable, Sendable {
        let node, ip, kind: String
        let host: Bool
        let age, hops: Int
        let edit: Edit?

        private enum CodingKeys: CodingKey { case node, ip, kind, host, age, hops, edit }

        func encode(to encoder: Encoder) throws {
            var c = encoder.container(keyedBy: CodingKeys.self)
            try c.encode(node, forKey: .node)
            try c.encode(ip, forKey: .ip)
            try c.encode(kind, forKey: .kind)
            try c.encode(host, forKey: .host)
            try c.encode(age, forKey: .age)
            try c.encode(hops, forKey: .hops)
            try c.encode(edit, forKey: .edit)
        }
    }

    struct Packet: Codable, Sendable {
        let own, peer: Edit?
        let peers: [Card]
        enum CodingKeys: String, CodingKey {
            case own = "self", peer, peers
        }

        func encode(to encoder: Encoder) throws {
            var c = encoder.container(keyedBy: CodingKeys.self)
            try c.encode(own, forKey: .own)
            try c.encode(peer, forKey: .peer)
            try c.encode(peers, forKey: .peers)
        }

        /// Validate an already strictly parsed packet before any state is written.
        func check(sender: String, receiver: String, shared: Bool, now: Int64) throws {
            guard sender != receiver, peers.count <= 16, shared || peers.isEmpty else { throw invalid }
            try own?.check(target: sender, now: now)
            try peer?.check(target: receiver, now: now)
            var seen: Set<String> = [sender, receiver]
            for card in peers {
                _ = try unhex(card.node, bytes: 32)
                guard seen.insert(card.node).inserted, localIPv4(card.ip),
                      (0..<lifetime).contains(card.age), (0...2).contains(card.hops),
                      card.kind.unicodeScalars.count <= 32 else { throw invalid }
                try card.edit?.check(target: card.node, now: now)
            }
        }
    }
}
