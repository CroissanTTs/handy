import Foundation

/// Framing and outgoing control messages over a TLS connection with a pinned host.
/// The caller owns socket deadlines, TLS pinning, device enrollment and the signing key.
public enum OfficeWire {
    public static let port: UInt16 = 47993
    public static let headerLength = 5
    private static let jsonLimit = 32_768
    static let mediaLimit = 1_048_576

    public enum Kind: UInt8 {
        case json = 74, tiles = 70, visual = 86, h264 = 72
    }

    public enum Failure: Error, Equatable {
        case invalidHeader, invalidLength, unknownKind, invalidHello, invalidIdentity,
             invalidConfiguration
    }

    public struct Header: Equatable {
        public let kind: Kind
        public let payloadBytes: Int
    }

    /// Read exactly five bytes before allocating any payload storage. The header includes the kind.
    public static func header(_ bytes: Data) throws -> Header {
        guard bytes.count == headerLength else { throw Failure.invalidHeader }
        let start = bytes.startIndex
        let high = (Int(bytes[start]) << 8) | Int(bytes[start + 1])
        let low = (Int(bytes[start + 2]) << 8) | Int(bytes[start + 3])
        let length = (high << 16) | low
        guard length >= 2 else { throw Failure.invalidLength }
        guard let kind = Kind(rawValue: bytes[start + 4]) else { throw Failure.unknownKind }
        let payloadBytes = length - 1
        guard payloadBytes <= (kind == .json ? jsonLimit : mediaLimit) else {
            throw Failure.invalidLength
        }
        return Header(kind: kind, payloadBytes: payloadBytes)
    }

    static func validatedHello(_ payload: Data, fingerprint: String) throws -> String {
        struct Hello: Decodable { let type: String; let host: String; let nonce: String }
        guard payload.count <= jsonLimit,
              let hello = try? JSONDecoder().decode(Hello.self, from: payload),
              hello.type == "hello", hello.host == fingerprint,
              hello.host.utf8.count == 64,
              hello.host.utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }),
              hello.nonce.utf8.count == 43,
              let nonce = Data(base64Encoded: hello.nonce
                .replacingOccurrences(of: "-", with: "+")
                .replacingOccurrences(of: "_", with: "/") + "="),
              nonce.count == 32, base64URL(nonce) == hello.nonce else {
            throw Failure.invalidHello
        }
        return hello.nonce
    }

    public static func helloChallenge(_ payload: Data, pinnedHostFingerprint: String) throws -> Data {
        let nonce = try validatedHello(payload, fingerprint: pinnedHostFingerprint)
        return Data("LRO1\n\(pinnedHostFingerprint)\n\(nonce)".utf8)
    }

    /// The signature covers helloChallenge's bytes with RSA PKCS#1 v1.5 and SHA-256.
    public static func authorization(clientCertificate: Data, signature: Data) throws -> Data {
        struct Auth: Encodable {
            let cert: String
            let signature: String
            let type = "auth"
            let codec = "adaptive-v3"
        }
        guard (1...16_384).contains(clientCertificate.count), (1...1_024).contains(signature.count) else {
            throw Failure.invalidIdentity
        }
        return try jsonPacket(Auth(cert: base64URL(clientCertificate), signature: base64URL(signature)))
    }

    public static func displayConfiguration(width: Int = 1920, height: Int = 1080,
                                            rateKbps: Int = 2048, strategy: PCStrategy = .office,
                                            input: Bool? = nil, dictionary: Bool = false,
                                            deviceKind: PCDeviceKind? = nil,
                                            resolution: PCDisplayResolution = .original) throws -> Data {
        struct Config: Encodable {
            let type = "config"
            let role = "display"
            let strategy: String
            let display = true
            let adapt: Bool
            let display_target: String?
            let video: Bool
            let width: Int
            let height: Int
            let rate_kbps: Int
            let input: Bool?
            let tile_codec: String?
            let device_kind: String?
        }
        guard !dictionary || input != nil, (1...4096).contains(width), (1...4096).contains(height),
              PCDisplayRate(rawValue: rateKbps) != nil else {
            throw Failure.invalidConfiguration
        }
        let target = resolution.pixels
        guard target == nil || input != false else { throw Failure.invalidConfiguration }
        return try jsonPacket(Config(strategy: strategy.rawValue, adapt: target != nil,
                                     display_target: target == nil ? nil : "viewport", video: strategy != .office,
                                     width: target?.width ?? width, height: target?.height ?? height,
                                     rate_kbps: rateKbps, input: input,
                                     tile_codec: dictionary ? PCTileCodec.name : nil,
                                     device_kind: deviceKind?.rawValue))
    }

    private static let heartbeat = Result { try jsonPacket(["type": "pong"]) }

    public static func pong() throws -> Data { try heartbeat.get() }

    /// Only an authenticated input-v1 stream may request the resize round trip.
    static func inputPong(_ payload: Data) throws -> Data {
        let fields = try JSONDecoder().decode([String: String].self, from: payload)
        guard fields["type"] == "ping" else { throw Failure.invalidConfiguration }
        if fields.count == 1 { return try pong() }
        guard fields.count == 2, let token = fields["fence"], token.utf8.count == 36,
              let id = UUID(uuidString: token), id.uuidString == token.uppercased()
        else { throw Failure.invalidConfiguration }
        return try jsonPacket(["type": "pong", "fence": token])
    }

    static func jsonPacket<T: Encodable>(_ value: T) throws -> Data {
        try framedJSON(JSONEncoder().encode(value))
    }

    static func framedJSON(_ body: Data) throws -> Data {
        guard body.count <= jsonLimit else { throw Failure.invalidLength }
        let length = body.count + 1
        var packet = Data([UInt8((length >> 24) & 255), UInt8((length >> 16) & 255),
                           UInt8((length >> 8) & 255), UInt8(length & 255), Kind.json.rawValue])
        packet.append(body)
        return packet
    }

    private static func base64URL(_ data: Data) -> String {
        data.base64EncodedString().replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
    }
}
