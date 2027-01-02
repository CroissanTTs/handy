import Foundation

/// A-085. Never extend the desktop packet parser with these two kinds.
enum PCMicWire {
    enum Failure: Error { case invalid, unavailable, stale, overflow }
    static let samples = 960
    static let maxPacket = 512
    static let window = 6

    private static func number(_ n: UInt32) -> [UInt8] {
        [UInt8(n >> 24), UInt8(truncatingIfNeeded: n >> 16),
         UInt8(truncatingIfNeeded: n >> 8), UInt8(truncatingIfNeeded: n)]
    }

    private static func read(_ data: Data) -> UInt32 {
        data.prefix(4).reduce(0) { ($0 << 8) | UInt32($1) }
    }

    static func validate(_ packet: Data) throws {
        // RFC 6716 §3.1. One mono frame (code 0) of exactly 20 ms.
        guard packet.count <= maxPacket, let toc = packet.first, toc & 7 == 0 else { throw Failure.invalid }
        let config = toc >> 3
        let twenty = config < 12 ? config % 4 == 1 : config < 16 ? config % 2 == 1 : config % 4 == 3
        guard twenty else { throw Failure.invalid }
    }

    static func frame(_ sequence: UInt32, packet: Data) throws -> Data {
        try validate(packet)
        return Data(number(UInt32(5 + packet.count)) + [0x4d] + number(sequence)) + packet
    }

    static func payloadSize(_ header: Data) throws -> Int {
        guard header.count == 5, header.last == 0x4d else { throw Failure.invalid }
        let count = Int(read(header))
        guard (6...5 + maxPacket).contains(count) else { throw Failure.invalid }
        return count - 1
    }

    static func decodeBody(_ data: Data) throws -> (sequence: UInt32, packet: Data) {
        let packet = data.dropFirst(4)
        try validate(packet)
        return (read(data), packet)
    }

    static func ack(_ sequence: UInt32) -> Data {
        Data([0, 0, 0, 5, 0x52] + number(sequence))
    }

    static func decodeAck(_ packet: Data) throws -> UInt32 {
        guard packet.count == 9, packet.starts(with: [0, 0, 0, 5, 0x52]) else { throw Failure.invalid }
        return read(packet.dropFirst(5))
    }

    static func step(_ number: UInt32, after prior: UInt32?) throws -> Int {
        if let prior {
            guard number > prior, number - prior <= window else { throw Failure.stale }
            return Int(number - prior)
        }
        guard number == 0 else { throw Failure.invalid }
        return 0
    }
}

/// Keep only receipt numbers. A blocked connection must never store a speech backlog.
struct PCMicWindow {
    private var outstanding = [UInt32]()
    private var last: UInt32?

    mutating func admit(_ number: UInt32) throws -> Bool {
        _ = try PCMicWire.step(number, after: last)
        guard outstanding.count < PCMicWire.window else { return false }
        last = number
        outstanding.append(number)
        return true
    }

    mutating func confirm(_ number: UInt32) throws {
        guard outstanding.first == number else { throw PCMicWire.Failure.invalid }
        outstanding.removeFirst()
    }
}

/// Receiver clock measured from the first frame, never from either device's wall clock.
struct PCMicClock {
    private var last: UInt32?
    private var arrived: TimeInterval = 0
    private var delivered: TimeInterval = 0
    private var expected: TimeInterval = 0

    mutating func accept(_ number: UInt32, now: TimeInterval) throws -> Bool {
        let delta = try PCMicWire.step(number, after: last)
        let due = last == nil ? now : expected + Double(delta) * 0.020
        let fresh = now - due <= 0.060
        // A route change can deliver an unbroken stream of expired frames.
        // Do not let receipts keep the UI live while the device gets only silence.
        guard now.isFinite, now >= arrived, last == nil || now - arrived <= 0.160,
              now >= due - 0.060, fresh || now - delivered <= 0.160 else {
            throw PCMicWire.Failure.stale
        }
        // Follow slow clock drift, never retime a burst of delayed speech to "now".
        expected = due + min(0.00002, max(-0.00002, now - due))
        last = number
        arrived = now
        if fresh { delivered = now }
        return fresh
    }
}
