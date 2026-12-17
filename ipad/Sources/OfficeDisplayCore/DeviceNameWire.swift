import Foundation

/// The name channel has a closed schema. JSONDecoder alone ignores additional
/// keys, loses duplicate keys and may accept decimal spellings of integers.
enum DeviceNameWire {
    typealias Name = DeviceNameV1
    private static let invalid = OfficeWire.Failure.invalidIdentity
    private static let innerLimit = 20_000

    static func greeting(_ bytes: Data, pin: String) throws -> String {
        try check(bytes, .object(["type": .string, "host": .string, "nonce": .string]))
        return try OfficeWire.validatedHello(bytes, fingerprint: pin)
    }

    static func proof(_ bytes: Data, pin: String, nonce: String) throws -> PCProof {
        try check(bytes, .object(["type": .string, "key": .string, "signature": .string,
                                  "name": .string, "codec": .string]))
        let proof = try JSONDecoder().decode(PCProof.self, from: bytes)
        guard proof.codec == .deviceName else { throw invalid }
        _ = try proof.verify(host: pin, nonce: nonce)
        return proof
    }

    static func hello(_ bytes: Data) throws -> Name.Hello {
        try check(bytes, .object(["type": .string, "node": .string, "proof": .string,
                                  "kind": .string, "host": .boolean, "share": .boolean]))
        let h = try JSONDecoder().decode(Name.Hello.self, from: bytes)
        guard h.type == "name_hello" else { throw invalid }
        return h
    }

    static func packet(_ bytes: Data) throws -> Name.Packet {
        let data = try unpack(bytes, "name_sync")
        try check(data, .object(["self": .edit, "peer": .edit, "peers": .cards]))
        return try JSONDecoder().decode(Name.Packet.self, from: data)
    }

    static func confirmation(_ bytes: Data) throws -> Name.Edit? {
        let data = try unpack(bytes, "name_confirm")
        try check(data, .edit)
        return try JSONDecoder().decode(Name.Edit?.self, from: data)
    }

    static func done(_ bytes: Data) throws {
        try check(bytes, .object(["type": .string]))
        guard try JSONDecoder().decode([String: String].self, from: bytes)["type"] == "name_done" else {
            throw invalid
        }
    }

    // Outgoing values include the OfficeWire header. Incoming values never do.
    static func sync(_ value: Name.Packet) throws -> Data { try pack(value, "name_sync") }
    static func confirm(_ value: Name.Edit?) throws -> Data { try pack(value, "name_confirm") }

    private static func unpack(_ bytes: Data, _ tag: String) throws -> Data {
        try check(bytes, .object(["type": .string, "data": .string]))
        let outer = try JSONDecoder().decode([String: String].self, from: bytes)
        guard outer["type"] == tag, let inner = outer["data"], inner.utf8.count <= innerLimit else {
            throw invalid
        }
        return Data(inner.utf8)
    }

    private static func pack<T: Encodable>(_ value: T, _ tag: String) throws -> Data {
        let inner = try JSONEncoder().encode(value)
        guard inner.count <= innerLimit else { throw OfficeWire.Failure.invalidLength }
        return try OfficeWire.jsonPacket(["type": tag, "data": String(decoding: inner, as: UTF8.self)])
    }

    private enum Shape {
        case string, boolean, number, edit, cards, object([String: Shape])
    }

    private static func check(_ bytes: Data, _ shape: Shape) throws {
        guard (1...32_768).contains(bytes.count) else { throw invalid }
        var scanner = Scanner(bytes: Array(bytes))
        try scanner.value(shape)
        scanner.space()
        guard scanner.index == scanner.bytes.count else { throw invalid }
    }

    /// Walk only branches in the schema, never recursively skip unknown input.
    /// Decode escaped keys before removing them from the remaining fields.
    private struct Scanner {
        let bytes: [UInt8]
        var index = 0
        var byte: UInt8? { index < bytes.count ? bytes[index] : nil }

        mutating func space() {
            while let b = byte, b == 32 || b == 9 || b == 10 || b == 13 { index += 1 }
        }

        mutating func take(_ b: UInt8) -> Bool {
            space()
            guard byte == b else { return false }
            index += 1
            return true
        }

        mutating func literal(_ word: String) throws {
            guard bytes[index...].starts(with: word.utf8) else { throw invalid }
            index += word.utf8.count
        }

        mutating func string() throws -> String {
            guard take(34) else { throw invalid }
            let start = index - 1
            while let b = byte, b >= 32 {
                index += 1
                if b == 34 {
                    return try JSONDecoder().decode(String.self, from: Data(bytes[start..<index]))
                }
                if b == 92 {
                    guard byte != nil else { throw invalid }
                    index += 1
                }
            }
            throw invalid
        }

        mutating func value(_ shape: Shape) throws {
            space()
            switch shape {
            case .object(var fields):
                guard take(123) else { throw invalid }
                repeat {
                    let key = try string()
                    guard let next = fields.removeValue(forKey: key), take(58) else { throw invalid }
                    try value(next)
                } while take(44)
                guard fields.isEmpty, take(125) else { throw invalid }
            case .cards:
                guard take(91) else { throw invalid }
                if take(93) { return }
                var count = 0
                repeat {
                    count += 1
                    guard count <= 16 else { throw invalid }
                    try value(.object(["node": .string, "ip": .string, "kind": .string,
                                       "host": .boolean, "age": .number, "hops": .number, "edit": .edit]))
                } while take(44)
                guard take(93) else { throw invalid }
            case .edit:
                if byte == 110 { try literal("null"); return }
                try value(.object(["node": .string, "name": .string, "by": .string,
                                   "at": .number, "sig": .string]))
            case .string: _ = try string()
            case .boolean: try literal(byte == 116 ? "true" : "false")
            case .number:
                let first = index
                while let b = byte, (48...57).contains(b) { index += 1 }
                guard index > first, index - first == 1 || bytes[first] != 48,
                      index - first <= 19, Int64(String(decoding: bytes[first..<index], as: UTF8.self)) != nil
                else { throw invalid }
            }
        }
    }
}
