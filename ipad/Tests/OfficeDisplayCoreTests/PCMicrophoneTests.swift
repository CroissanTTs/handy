import AVFoundation
import CryptoKit
import XCTest
@testable import OfficeDisplayCore

final class PCMicrophoneTests: XCTestCase {
    private let silence = Data([0xf8, 0xff, 0xfe])

    func testSharedMicrophoneVectors() throws {
        try checkMicrophoneVectors(file: "mic-opus-v1.json")
    }

    func testWindowsRC45MicrophoneVectors() throws {
        try checkMicrophoneVectors(file: "mic-opus-windows-v1.json")
    }

    private func checkMicrophoneVectors(file: String) throws {
        struct Packet: Decodable {
            let sequence: UInt32
            let m_base64, r_base64: Data
        }
        struct Invalid: Decodable {
            let reason: String
            let m_base64, r_base64: Data?
        }
        struct Vectors: Decodable {
            let schema, rate_hz, channels, samples, frame_ms, silent_frames, probe_hz: Int
            let capability: String
            let packets: [Packet]
            let reject: [Invalid]
        }
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let data = try Data(contentsOf: root.appendingPathComponent("docs/protocol/" + file))
        let fixture = try JSONDecoder().decode(Vectors.self, from: data)
        XCTAssertEqual(fixture.capability, PCChannel.microphone.rawValue)
        XCTAssertEqual([fixture.schema, fixture.rate_hz, fixture.channels, fixture.samples, fixture.frame_ms,
                        fixture.silent_frames, fixture.probe_hz], [1, 48_000, 1, 960, 20, 3, 400], file)
        func parse(_ packet: Data) throws -> (sequence: UInt32, packet: Data) {
            let bodySize = try PCMicWire.payloadSize(packet.prefix(5))
            guard bodySize == packet.count - 5 else { throw PCMicWire.Failure.invalid }
            return try PCMicWire.decodeBody(packet.dropFirst(5))
        }
        let decoder = try PCMicDecoder()
        XCTAssertEqual(fixture.packets.count, 9)
        for (index, vector) in fixture.packets.enumerated() {
            let (number, raw) = try parse(vector.m_base64)
            XCTAssertEqual(vector.sequence, UInt32(index))
            XCTAssertEqual(number, vector.sequence)
            XCTAssertEqual(try PCMicWire.frame(number, packet: raw), vector.m_base64)
            XCTAssertEqual(try PCMicWire.decodeAck(vector.r_base64), number)
            XCTAssertEqual(PCMicWire.ack(number), vector.r_base64)
            let pcm = try decoder.decode(raw)
            XCTAssertEqual(pcm.count, fixture.samples)
            let rms = sqrt(pcm.reduce(Float.zero) { $0 + $1 * $1 } / Float(pcm.count))
            if index < fixture.silent_frames { XCTAssertLessThan(rms, 0.003) }
            else { XCTAssertGreaterThan(rms, 0.02, "Missing tone in \(file) frame \(index)") }
            if index >= 5 {
                let crossings = zip(pcm, pcm.dropFirst()).filter { $0 <= 0 && $1 > 0 }.count
                XCTAssertTrue((6...10).contains(crossings))
                XCTAssertTrue((0.09...0.32).contains(rms))
            }
        }
        XCTAssertEqual(fixture.reject.count, 9)
        for invalid in fixture.reject {
            XCTAssertNotEqual(invalid.m_base64 == nil, invalid.r_base64 == nil)
            if let m = invalid.m_base64 { XCTAssertThrowsError(try parse(m), invalid.reason) }
            if let r = invalid.r_base64 { XCTAssertThrowsError(try PCMicWire.decodeAck(r), invalid.reason) }
        }
    }

    func testSeparateChannelRequiresAPinnedLiveDesktop() throws {
        let identity = Curve25519.Signing.PrivateKey()
        let host = String(repeating: "a", count: 64)
        let nonce = String(repeating: "b", count: 43)
        let session = String(repeating: "c", count: 43)
        let mic = try XCTUnwrap(PCChannel(rawValue: "mic-opus-v1"))
        XCTAssertTrue(mic.needsSession)
        func proof(_ parent: String?, visit: PCVisit = .regular) throws -> PCProof {
            try PCProof(identity: identity, host: host, nonce: nonce, channel: mic, visit: visit, session: parent)
        }
        XCTAssertThrowsError(try proof(nil))
        XCTAssertThrowsError(try proof(nonce))
        XCTAssertThrowsError(try proof(session, visit: .guest))
        XCTAssertThrowsError(try proof(session, visit: .selected))
        let signed = try proof(session)
        XCTAssertEqual(try signed.verify(host: host, nonce: nonce), identity.publicKey.rawRepresentation)
        let caps = ["mic-opus-v1", "input", "input-v1"]
        for platform in ["windows", "macos"] {
            let full = try PCFeatures(platform: platform, capabilities: caps, splitMode: .desktop)
            XCTAssertTrue(full.microphone)
            XCTAssertFalse(try PCFeatures(platform: platform, capabilities: caps, splitMode: .view).microphone)
            XCTAssertFalse(try PCFeatures(platform: platform, capabilities: caps).microphone)
            for omitted in caps {
                XCTAssertFalse(try PCFeatures(platform: platform, capabilities: caps.filter { $0 != omitted },
                                              splitMode: .desktop).microphone)
            }
            XCTAssertThrowsError(try PCFeatures(platform: platform, capabilities: caps + ["login-v1"], splitMode: .desktop))
        }
    }

    func testDedicatedFramesAreBoundedAndNeverRecognizedByDesktop() throws {
        let frame = try PCMicWire.frame(0, packet: silence)
        XCTAssertEqual(frame.hex, "000000084d00000000f8fffe")
        XCTAssertEqual(PCMicWire.ack(0).hex, "000000055200000000")
        XCTAssertThrowsError(try OfficeWire.header(frame.prefix(5)))
        XCTAssertEqual(try PCMicWire.payloadSize(frame.prefix(5)), 7)
        let n: UInt32 = 0x12345678
        XCTAssertEqual(try PCMicWire.decodeAck(PCMicWire.ack(n)), n)
        let encoded = try PCMicWire.frame(n, packet: silence)
        let decoded = try PCMicWire.decodeBody(encoded.dropFirst(5))
        XCTAssertEqual(decoded.sequence, n)
        XCTAssertEqual(decoded.packet, silence)
        for header in [Data(), Data([0, 0, 0, 5, 77]), Data([0, 0, 2, 6, 77]), Data([0, 0, 0, 8, 74]),
                       Data([255, 255, 255, 255, 77])] {
            XCTAssertThrowsError(try PCMicWire.payloadSize(header))
        }
        for raw in [Data(), Data([0xf4]), Data([0x00]), Data([0x10]), Data([0x19]),
                    Data([0xf9]), Data([0x85]), Data(repeating: 0xf8, count: 513)] {
            XCTAssertThrowsError(try PCMicWire.frame(0, packet: raw))
            XCTAssertThrowsError(try PCMicWire.decodeBody(Data(repeating: 0, count: 4) + raw))
        }
        XCTAssertThrowsError(try PCMicWire.decodeAck(frame))
        XCTAssertThrowsError(try PCMicWire.decodeAck(PCMicWire.ack(0).dropLast()))
    }

    func testNoReplayAfterBackpressureOrDeliveryStall() throws {
        var window = PCMicWindow()
        for n in 0..<6 { XCTAssertTrue(try window.admit(UInt32(n))) }
        XCTAssertFalse(try window.admit(6))
        XCTAssertThrowsError(try window.confirm(1))
        try window.confirm(0)
        XCTAssertTrue(try window.admit(7))
        XCTAssertThrowsError(try window.confirm(0))
        try window.confirm(1)
        XCTAssertThrowsError(try window.admit(7))
        XCTAssertThrowsError(try window.admit(14))
        var clock = PCMicClock()
        XCTAssertThrowsError(try clock.accept(1, now: 5))
        XCTAssertTrue(try clock.accept(0, now: 5))
        XCTAssertTrue(try clock.accept(1, now: 5.02))
        XCTAssertThrowsError(try clock.accept(1, now: 5.03))
        XCTAssertFalse(try clock.accept(2, now: 5.13))
        XCTAssertFalse(try clock.accept(3, now: 5.131))
        XCTAssertTrue(try clock.accept(6, now: 5.135))
        XCTAssertThrowsError(try clock.accept(7, now: 5.45))
        var flood = PCMicClock()
        XCTAssertTrue(try flood.accept(0, now: 0))
        XCTAssertThrowsError(try flood.accept(6, now: 0.001))
    }

    func testSustainedLateAudioEndsTheChannelInsteadOfAcknowledgingSilence() throws {
        // A route change adds 80 ms one way. Packets keep coming on time relative
        // to each other, so a timeout based only on the previous arrival never fires.
        var clock = PCMicClock()
        XCTAssertTrue(try clock.accept(0, now: 1))
        XCTAssertTrue(try clock.accept(1, now: 1.020))
        for number: UInt32 in 2...4 {
            XCTAssertFalse(try clock.accept(number, now: 1.080 + Double(number) * 0.020))
        }
        XCTAssertThrowsError(try clock.accept(6, now: 1.200))
    }

    func testBoundedJitterAndClockDriftKeepDeliveringRecentAudio() throws {
        var clock = PCMicClock()
        // Model a ten-minute call without playing or recording anything.
        for number: UInt32 in 0..<30_000 {
            let jitter = number % 71 == 6 ? 0.009 : 0
            let now = 60 + Double(number) * 0.020004 + jitter
            XCTAssertTrue(try clock.accept(number, now: now))
        }
        let t = 60 + 30_000 * 0.020004
        XCTAssertFalse(try clock.accept(30_000, now: t + 0.080))
        XCTAssertFalse(try clock.accept(30_001, now: t + 0.082))
        XCTAssertTrue(try clock.accept(30_002, now: t + 0.084))
        XCTAssertTrue(try clock.accept(30_005, now: t + 0.100))
    }

    func testSystemCodecInterpretsOneOpusPacketAtATime() throws {
        let decoder = try PCMicDecoder()
        let zero = try decoder.decode(silence)
        XCTAssertEqual(zero.count, 960)
        XCTAssertLessThan(zero.map(abs).max()!, 0.0001)
        let encoder = try PCMicEncoder()
        XCTAssertThrowsError(try encoder.encode([0]))
        let signal: [Float] = (0..<960).map { Float(sin(Double($0) * Double.pi / 30)) * 0.2 }
        var bytes = 0
        for _ in 0..<40 {
            let packet = try encoder.encode(signal)
            bytes += packet.count
            let frame = try PCMicWire.frame(0, packet: packet)
            let samples = try decoder.decode(PCMicWire.decodeBody(frame.dropFirst(5)).packet)
            XCTAssertEqual(samples.count, 960)
            XCTAssertTrue(samples.allSatisfy { $0.isFinite && abs($0) <= 1 })
            XCTAssertGreaterThan(samples.map(abs).max()!, 0.01)
        }
        XCTAssertLessThan(bytes, 40 * 160)
    }
}

extension PCMicrophoneTests {
    func testHardwareCallbacksThatCrossTwoOpusFramesDoNotLoseEverySixteenthPacket() throws {
        let buffer = PCMicBuffer()
        try buffer.configure(rate: 48_000)
        var numbers = [UInt32]()
        for _ in 0..<30 {
            [Float](repeating: 0.25, count: 1024).withUnsafeBufferPointer { buffer.append($0) }
            while let frame = buffer.take() { numbers.append(frame.number) }
        }
        XCTAssertEqual(numbers, Array(0..<32))
    }

    func testCaptureFramesMixedHardwareRatesWithoutUnboundedBacklog() throws {
        for rate in [8_000, 16_000, 22_050, 24_000, 32_000, 44_100, 48_000, 96_000] {
            let capture = PCMicBuffer()
            try capture.configure(rate: Double(rate))
            var signal = [Float](repeating: 0.25, count: rate / 50)
            signal[0] = .nan
            for part in [signal.prefix(64),signal.dropFirst(64)] {
                part.withUnsafeBufferPointer { capture.append($0) }
            }
            let frame = try XCTUnwrap(capture.take())
            XCTAssertEqual(frame.number, 0)
            XCTAssertEqual(frame.samples.count, 960)
            XCTAssertTrue(frame.samples.allSatisfy { $0.isFinite && abs($0) <= 1 })
            XCTAssertEqual(frame.samples.last, 0.25)
            XCTAssertNil(capture.take())
            signal.withUnsafeBufferPointer { samples in
                for _ in 1...6 { capture.append(samples) }
            }
            let newest = try XCTUnwrap(capture.take())
            XCTAssertEqual(newest.number, 6)
            capture.close()
            signal.withUnsafeBufferPointer { capture.append($0) }
            XCTAssertNil(capture.take())
        }
        for rate in [Double.nan,0,500,400_000] {
            XCTAssertThrowsError(try PCMicBuffer().configure(rate: rate))
        }
    }
}

#if os(macOS)
extension PCMicrophoneTests {
    func testRegistrationProbeNeverWritesSamplesOrAdvertisesABlockedDevice() {
        let sink = MicTestOutput()
        let device = MacMicDevice { sink }
        guard case .ready(let accepted) = device.probe() else { return XCTFail("Valid input rejected") }
        XCTAssertTrue(accepted === device)
        XCTAssertEqual(sink.opens, 1)
        XCTAssertEqual(sink.ends, 1)
        XCTAssertEqual(sink.packets, 0)
        let blocked = MacMicDevice { throw PCMicWire.Failure.unavailable }
        guard case .unavailable = blocked.probe() else { return XCTFail("Unverified device was offered") }
    }

    func testLocalHALMessageIsVersionedAndUsesOnePrivateStreamID() throws {
        let id = UUID()
        let open = try MacMicPacket.make(.begin, id: id)
        XCTAssertEqual(open.count, 17)
        XCTAssertEqual(open.first, 1)
        let end = try MacMicPacket.make(.end, id: id)
        XCTAssertEqual(end.first, 3)
        XCTAssertEqual(end.dropFirst(), open.dropFirst())
        let audio = try MacMicPacket.make(.samples, id: id, samples: Array(repeating: 0.25, count: 960))
        XCTAssertEqual(audio.count, 17 + 960 * 4)
        XCTAssertEqual(audio.first, 2)
        XCTAssertEqual(audio.dropFirst().prefix(16), open.dropFirst())
        XCTAssertEqual(Array(audio.suffix(4)), [0,0,128,62])
        XCTAssertThrowsError(try MacMicPacket.make(.samples, id: id))
        XCTAssertThrowsError(try MacMicPacket.make(.end, id: id, samples: [0.1]))
        XCTAssertThrowsError(try MacMicPacket.make(.samples, id: id, samples: Array(repeating: .nan, count: 960)))
    }
}

@MainActor
final class MicTestInput: PCMicInput {
    var authorizations = 0, starts = 0, stops = 0
    var hardwareFrames = 960
    var generated = 0
    var pump: Task<Void,Never>?
    var interrupt: (() -> Void)?
    var permission: (() async throws -> Void)?
    func authorize() async throws {
        authorizations += 1
        try await permission?()
    }
    func start(into buffer: PCMicBuffer, interrupted: @escaping () -> Void) throws {
        starts += 1
        try buffer.configure(rate: 48_000)
        interrupt = interrupted
        pump = Task {
            let samples = (0..<hardwareFrames).map { Float(sin(Double($0) * Double.pi / 50)) * 0.12 }
            let clock = ContinuousClock()
            let start = clock.now
            var produced = 0
            while !Task.isCancelled {
                samples.withUnsafeBufferPointer { buffer.append($0) }
                generated += hardwareFrames
                produced += hardwareFrames
                try? await clock.sleep(until: start + .seconds(Double(produced) / 48_000))
            }
        }
    }
    func stop() {
        if pump != nil { stops += 1 }
        pump?.cancel()
        pump = nil
        interrupt = nil
    }
}

final class MicTestOutput: MacMicOutput, @unchecked Sendable {
    private let lock = NSLock()
    private var opened = 0, ended = 0, signal = false
    private var delivered = 0
    var packets: Int { lock.withLock { delivered } }
    var opens: Int { lock.withLock { opened } }
    var ends: Int { lock.withLock { ended } }
    var hasAudio: Bool { lock.withLock { signal } }
    func begin() throws { lock.withLock { opened += 1 } }
    func append(_ pcm: [Float]) throws {
        lock.withLock {
            XCTAssertEqual(opened, ended + 1)
            delivered += 1
            XCTAssertEqual(pcm.count, 960)
            if pcm.contains(where: { abs($0) > 0.01 }) { signal = true }
        }
    }
    func end() { lock.withLock { ended += 1 } }
}
#endif
