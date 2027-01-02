// Optional independent interop test. Only this standalone executable links libopus.
// Use a synthetic 400 Hz probe, never a device, microphone recording or user data.
import Foundation

@main
struct CodecTests {
    static func main() throws {
        var status: Int32 = 0
        guard let referenceDecoder = opus_decoder_create(48_000, 1, &status), status == OPUS_OK else {
            fatalError("Cannot open the reference decoder")
        }
        defer { opus_decoder_destroy(referenceDecoder) }
        guard let referenceEncoder = opus_encoder_create(48_000, 1, OPUS_APPLICATION_VOIP, &status), status == OPUS_OK else {
            fatalError("Cannot open the reference encoder")
        }
        defer { opus_encoder_destroy(referenceEncoder) }
        let encoder = try PCMicEncoder(), decoder = try PCMicDecoder()
        let probe = (0..<960).map { Float(0.25 * sin(Double($0) * Double.pi / 60)) }
        let silence = [Float](repeating: 0, count: 960)
        var bytes = 0, native = [Float](), independent = [Float]()
        var packet = [UInt8](repeating: 0, count: 1_275)
        var decoded = [Float](repeating: 0, count: 960)
        // Two seconds of transitions, including two silent stretches.
        for index in 0..<100 {
            let samples = index % 50 < 10 ? silence : probe
            let data = try encoder.encode(samples)
            let count = opus_decode_float(referenceDecoder, [UInt8](data), Int32(data.count), &decoded, 960, 0)
            precondition(count == 960)
            bytes += data.count
            independent.append(contentsOf: decoded)
            let n = opus_encode_float(referenceEncoder, samples, 960, &packet, 1_275)
            precondition(n > 0 && n <= 512)
            native.append(contentsOf: try decoder.decode(Data(packet.prefix(Int(n)))))
        }
        for pcm in [native, independent] {
            precondition(pcm.count == 96_000 && pcm.allSatisfy(\.isFinite))
            for index in [0,50] {
                let start = index * 960
                let quiet = pcm[(start + 7 * 960)..<(start + 10 * 960)]
                precondition(quiet.map(abs).max()! < 0.02)
                let tone = pcm[(start + 20 * 960)..<(start + 40 * 960)]
                let crossings = zip(tone, tone.dropFirst()).filter { $0 <= 0 && $1 > 0 }.count
                precondition((156...164).contains(crossings) && tone.map(abs).max()! > 0.1)
            }
        }
        print("Apple <-> \(String(cString: opus_get_version_string())): 100 x 20 ms each way, 400 Hz and silence verified")
        print("Synthetic Apple Opus: \(bytes / 2) B/s payload, \((bytes + 900) / 2) B/s including M headers, excluding TLS")
    }
}
