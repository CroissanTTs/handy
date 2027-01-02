// Exercise the real Swift wire formats and the C input device in one process.
// Network and signature decisions are tested separately. No files or real audio.
import Foundation

@main
struct StreamTests {
    static func main() throws {
        for rate in [16_000, 44_100, 48_000, 96_000] {
            try check(rate: rate)
        }
        print("Synthetic input: Swift PCM, Opus, M/R, device packets and C ReadInput verified at four source rates")
    }

    private static func check(rate: Int) throws {
        TestInputOpen()
        defer { TestInputClose() }
        let id = UUID(), buffer = PCMicBuffer()
        try buffer.configure(rate: Double(rate))
        defer { buffer.close() }
        let encoder = try PCMicEncoder(), decoder = try PCMicDecoder()
        let tone = (0..<(rate / 50)).map { Float(0.25 * sin(Double($0) * 800 * Double.pi / Double(rate))) }
        var rendered = [Float](repeating: 0, count: 960)
        var previous = rendered, window = PCMicWindow(), clock = PCMicClock()
        TestInputWrite(try MacMicPacket.make(.begin, id: id) as CFData)
        for index in 0..<100 {
            let input = index % 50 < 10 ? [Float](repeating: 0, count: tone.count) : tone
            input.withUnsafeBufferPointer { buffer.append($0) }
            guard let frame = buffer.take(), frame.number == UInt32(index), try window.admit(frame.number) else {
                fatalError("Unexpected capture loss")
            }
            let packet = try PCMicWire.frame(frame.number, packet: encoder.encode(frame.samples))
            let size = try PCMicWire.payloadSize(packet.prefix(5))
            let body = try PCMicWire.decodeBody(packet.suffix(size))
            let accepted = try clock.accept(body.sequence, now: Double(index) * 0.020)
            precondition(accepted)
            let pcm = try decoder.decode(body.packet)
            TestInputWrite(try MacMicPacket.make(.samples, id: id, samples: pcm) as CFData)
            try window.confirm(PCMicWire.decodeAck(PCMicWire.ack(body.sequence)))
            // Vary the requested block size, also on both sides of a ring-buffer wrap.
            rendered.withUnsafeMutableBufferPointer { block in
                var offset = 0
                for count in (index.isMultiple(of: 2) ? [128, 512, 320] : [480, 480]) {
                    TestInputRead(block.baseAddress! + offset, UInt32(count))
                    offset += count
                }
            }
            precondition(rendered == previous, "Input must be bit-exact after the one-packet jitter buffer")
            if index == 8 || index == 58 { precondition(rendered.map(abs).max()! < 0.02) }
            if index == 26 || index == 76 { precondition(rendered.map(abs).max()! > 0.1) }
            previous = pcm
        }
        // End discards the still queued final tone even with an active recording client.
        TestInputWrite(try MacMicPacket.make(.end, id: id) as CFData)
        TestInputRead(&rendered, 960)
        precondition(rendered.allSatisfy { $0 == 0 })
    }
}
