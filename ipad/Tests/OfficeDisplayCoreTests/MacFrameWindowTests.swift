#if os(macOS)
import XCTest
@testable import OfficeDisplayCore

final class MacFrameWindowTests: XCTestCase {
    private func opened(rate: Int = 4096, sequence: UInt32 = 0) throws -> MacFrameWindow {
        var w = MacFrameWindow(rateKbps: rate, sequence: sequence)
        try w.sent(start: 0, now: 0, bytes: 1024, delta: false)
        XCTAssertFalse(w.written(sequence &+ 1))
        XCTAssertEqual(try w.acknowledge(sequence &+ 1, at: 0.02), 0)
        XCTAssertTrue(w.canSample)
        return w
    }

    func testOnlyOneWriteAndFirstPresentationRequiredInEitherOrder() throws {
        var w = MacFrameWindow()
        XCTAssertThrowsError(try w.acknowledge(0, at: 0))
        try w.sent(start: 1, now: 1, bytes: 1024, delta: false)
        XCTAssertThrowsError(try w.acknowledge(2, at: 1))
        XCTAssertEqual(try w.acknowledge(1, at: 1.1), 1)
        XCTAssertNil(try w.acknowledge(1, at: 1.2))
        XCTAssertFalse(w.written(2))
        XCTAssertFalse(w.canSample)
        XCTAssertThrowsError(try w.sent(start: 2, now: 2, bytes: 24, delta: true))
        XCTAssertTrue(w.written(1))
        XCTAssertFalse(w.written(1))
        try w.sent(start: 2, now: 2, bytes: 128, delta: true)
        XCTAssertFalse(w.written(1))
        XCTAssertFalse(w.canSample)
        XCTAssertTrue(w.written(2))
        try w.sent(start: 3, now: 3, bytes: 2048, delta: true)
        XCTAssertEqual(try w.acknowledge(2, at: 3.1), 2)
        XCTAssertEqual(w.pendingBytes, 2048)
        XCTAssertFalse(w.canSample)
        XCTAssertFalse(w.written(2))
        XCTAssertTrue(w.written(3))
        XCTAssertEqual(try w.acknowledge(3, at: 3.3), 3)
        XCTAssertEqual(w.pendingBytes, 0)
        XCTAssertNil(w.ackDeadline)
    }

    func testCumulativeAckAndLateNumbersAcrossWrap() throws {
        var w = try opened(sequence: UInt32.max - 2)
        for i in 1...5 {
            try w.sent(start: Double(i), now: Double(i), bytes: 100 * i, delta: true)
            XCTAssertTrue(w.written(w.sequence))
        }
        XCTAssertEqual(w.sequence, 3)
        XCTAssertEqual(w.ackDeadline, 16)
        XCTAssertThrowsError(try w.acknowledge(nil, at: 7))
        XCTAssertThrowsError(try w.acknowledge(4, at: 7))
        XCTAssertThrowsError(try w.acknowledge(.max - 2, at: 7), "Never sent")
        XCTAssertEqual(w.count, 5)
        XCTAssertEqual(w.pendingBytes, 1500)
        var metrics = MacHostMetrics(start: 0)
        metrics.observe(w)
        XCTAssertEqual(try w.acknowledge(1, at: 8), 3)
        metrics.observe(w)
        XCTAssertEqual([metrics.pendingFrames, metrics.peakPendingFrames, metrics.pendingBytes], [2, 5, 900])
        XCTAssertEqual(w.count, 2)
        XCTAssertEqual(w.pendingBytes, 900)
        XCTAssertEqual(w.ackDeadline, 19)
        for n: UInt32 in [1, 0, .max, .max - 1] {
            XCTAssertNil(try w.acknowledge(n, at: 18))
            XCTAssertEqual(w.ackDeadline, 19)
        }
        XCTAssertEqual(try w.acknowledge(3, at: 18), 5)
        metrics.observe(w)
        XCTAssertEqual([metrics.pendingFrames, metrics.peakPendingFrames, metrics.pendingBytes], [0, 5, 0])
        XCTAssertTrue(w.canSample)
        XCTAssertEqual(w.pendingBytes, 0)
        XCTAssertThrowsError(try w.acknowledge(4, at: 19))
    }

    func testVideoErrorCannotFreeAnotherFrameOrCancelTheWriteAndPacingBarriers() throws {
        var window = try opened(rate: 1024)
        XCTAssertFalse(window.rejectVideo(at: 0.5))
        XCTAssertThrowsError(try window.sent(start: 1, now: 1, bytes: 512, delta: true, video: true))
        try window.sent(start: 1, now: 1, bytes: 32_000, delta: false, video: true)
        XCTAssertTrue(window.rejectVideo(at: 1.01))
        XCTAssertEqual(window.remaining(at: 1.01), 0.24, accuracy: 0.00001)
        XCTAssertFalse(window.canSample)
        XCTAssertEqual(window.pendingBytes, 0)
        XCTAssertNil(window.ackDeadline)
        XCTAssertFalse(window.rejectVideo(at: 1.02))
        XCTAssertTrue(window.written(2))
        try window.sent(start: 1.25, now: 1.25, bytes: 2048, delta: false)
        XCTAssertFalse(window.written(3))
        XCTAssertFalse(window.rejectVideo(at: 1.26))
        XCTAssertNil(try window.acknowledge(2, at: 1.27))
        XCTAssertEqual(window.pendingBytes, 2048)
        XCTAssertEqual(try window.acknowledge(3, at: 1.28), 1.25)
        try window.sent(start: 2, now: 2, bytes: 512, delta: false, video: true)
        XCTAssertFalse(window.written(4))
        XCTAssertFalse(window.canSample)
        XCTAssertTrue(window.rejectVideo(at: 2.05))
        XCTAssertTrue(window.canSample)
    }

    func testCountByteBudgetAndExclusiveFrames() throws {
        for (rate, cap) in [(256, 16000), (512, 32000), (1024, 64000), (2048, 65536), (4096, 65536)] {
            var w = try opened(rate: rate)
            XCTAssertEqual(w.byteLimit, cap)
            for i in 1...8 {
                let now = Double(i)
                try w.sent(start: now, now: now, bytes: cap / 8, delta: true)
                XCTAssertEqual(w.written(w.sequence), i < 8)
            }
            XCTAssertEqual(w.pendingBytes, cap)
            XCTAssertEqual(w.count, 8)
            XCTAssertThrowsError(try w.sent(start: 9, now: 9, bytes: 24, delta: true))
            XCTAssertEqual(try w.acknowledge(2, at: 9), 1)
            XCTAssertEqual(w.deltaLimit, cap / 8)
            XCTAssertThrowsError(try w.sent(start: 10, now: 10, bytes: 24, delta: false))
            XCTAssertThrowsError(try w.sent(start: 10, now: 10, bytes: cap / 8 + 1, delta: true))
            w.waitForDrain()
            XCTAssertEqual(try w.acknowledge(8, at: 10), 7)
            XCTAssertFalse(w.canSample)
            XCTAssertEqual(try w.acknowledge(9, at: 11), 8)
            w.waitForDrain()
            XCTAssertTrue(w.canSample)
            XCTAssertNil(w.deltaLimit)
            for delta in [true, false] {
                try w.sent(start: 12, now: 12, bytes: delta ? 25 * 1024 : 512, delta: delta)
                XCTAssertFalse(w.written(w.sequence))
                XCTAssertFalse(w.canSample)
                XCTAssertEqual(try w.acknowledge(w.sequence, at: 13), 12)
            }
        }
        var w = try opened(rate: 256)
        try w.sent(start: 1, now: 1, bytes: 15977, delta: true)
        XCTAssertFalse(w.written(2), "Not enough room for a 24-byte cursor")
        XCTAssertEqual(w.count, 1)
        XCTAssertEqual(w.pendingBytes, 15977)
    }

    func testPacingChargesEncodedBytesAndCountsTimeSpentWaiting() throws {
        var w = MacFrameWindow(rateKbps: 256)
        XCTAssertEqual(w.remaining(at: 0), 0)
        try w.sent(start: 1, now: 1.01, bytes: 512, delta: false)
        XCTAssertEqual(w.remaining(at: 1.02), 1.0 / 24 - 0.02, accuracy: 0.000001)
        XCTAssertEqual(w.remaining(at: 1.09), 0)
        XCTAssertFalse(w.written(1))
        XCTAssertEqual(try w.acknowledge(1, at: 1.1), 1.01)
        try w.sent(start: 2, now: 2.2, bytes: 32000, delta: false)
        XCTAssertEqual(w.remaining(at: 2.5), 0.7, accuracy: 0.000001)
        XCTAssertFalse(w.written(2))
        XCTAssertEqual(try w.acknowledge(2, at: 3.5), 2.2)
        XCTAssertEqual(w.remaining(at: 3.5), 0)
        XCTAssertFalse(try w.skipped(start: 4, now: 4))
        XCTAssertEqual(w.remaining(at: 4), 0.125)
    }

    func testEarlyCursorRequiresPresentationAndWriteAndPaysEveryByte() throws {
        for rate in [256, 512, 1024, 2048, 4096] {
            let budget = rate * 125
            var w = MacFrameWindow(rateKbps: rate, sequence: .max - 1)
            XCTAssertNil(w.cursorDelay(at: 0))
            try w.sent(start: 0, now: 0, bytes: budget, delta: false)
            XCTAssertNil(w.cursorDelay(at: 0.06))
            XCTAssertEqual(try w.acknowledge(.max, at: 0.01), 0)
            XCTAssertNil(w.cursorDelay(at: 0.06), "ACK cannot complete a local write")
            XCTAssertTrue(w.written(.max))
            XCTAssertGreaterThan(try XCTUnwrap(w.cursorDelay(at: 0.01)), 0)
            XCTAssertThrowsError(try w.sent(start: 0.01, now: 0.01, bytes: 24, delta: true, earlyCursor: true))
            XCTAssertThrowsError(try w.sent(start: 0.06, now: 0.06, bytes: 25, delta: true, earlyCursor: true))
            XCTAssertThrowsError(try w.sent(start: 0.06, now: 0.06, bytes: 24, delta: false, earlyCursor: true))
            for i in 0..<12 {
                let t = Double(i + 1) * 0.06
                XCTAssertEqual(w.cursorDelay(at: t), 0)
                try w.sent(start: t, now: t, bytes: 24, delta: true, earlyCursor: true)
                XCTAssertEqual(w.sequence, UInt32(i))
                XCTAssertEqual(w.pendingBytes, 24)
                XCTAssertFalse(w.written(w.sequence))
                XCTAssertNil(w.cursorDelay(at: t + 0.055))
                XCTAssertEqual(try w.acknowledge(w.sequence, at: t + 0.01), t)
                XCTAssertEqual(w.remaining(at: t), Double(budget + 24 * (i + 1)) / Double(budget) - t,
                               accuracy: 0.000001)
            }
            w.cursorUnchanged(at: 0.81)
            XCTAssertGreaterThan(try XCTUnwrap(w.cursorDelay(at: 0.82)), 0)
            XCTAssertEqual(w.remaining(at: 1), 288 / Double(budget), accuracy: 0.000001)
            XCTAssertNil(w.cursorDelay(at: 0.99), "Do not delay the next image to send another cursor")
            XCTAssertEqual(w.remaining(at: 1.01), 0)
            XCTAssertFalse(try w.skipped(start: 1.01, now: 1.01))
            XCTAssertNil(w.cursorDelay(at: 1.02))
        }
    }

    func testEarlyCursorStaysOutOfVideoRecoveryAndAllowsLargeExclusiveTiles() throws {
        var w = try opened(rate: 1024)
        for reject in [false, true] {
            let t = reject ? 2.0 : 1.0
            try w.sent(start: t, now: t, bytes: 64_000, delta: false, video: true)
            XCTAssertFalse(w.written(w.sequence))
            if reject { XCTAssertTrue(w.rejectVideo(at: t + 0.01)) }
            else { _ = try w.acknowledge(w.sequence, at: t + 0.01) }
            XCTAssertNil(w.cursorDelay(at: t + 0.06))
            XCTAssertThrowsError(try w.sent(start: t + 0.1, now: t + 0.1, bytes: 24, delta: true, earlyCursor: true))
        }
        try w.sent(start: 3, now: 3, bytes: 64_000, delta: true)
        XCTAssertFalse(w.written(w.sequence))
        XCTAssertNil(w.cursorDelay(at: 3.1))
        _ = try w.acknowledge(w.sequence, at: 3.1)
        XCTAssertEqual(w.cursorDelay(at: 3.1), 0)
        XCTAssertNil(w.cursorDelay(at: 3.45), "Leave room for the observed acknowledgement delay")
        try w.sent(start: 4, now: 4, bytes: 2048, delta: false)
        XCTAssertFalse(w.written(w.sequence))
        _ = try w.acknowledge(w.sequence, at: 4.01)
        XCTAssertNil(w.cursorDelay(at: 4.02))
    }

    func testIdleKeepaliveDoesNotConsumeASequenceOrMaskAStuckFrame() throws {
        var w = MacFrameWindow()
        XCTAssertThrowsError(try w.skipped(start: 1, now: 1))
        try w.sent(start: 1, now: 1, bytes: 1024, delta: false)
        XCTAssertThrowsError(try w.skipped(start: 3, now: 3))
        XCTAssertFalse(w.written(1))
        XCTAssertThrowsError(try w.skipped(start: 4, now: 4))
        XCTAssertEqual(try w.acknowledge(1, at: 4), 1)
        XCTAssertFalse(w.idlePong())
        XCTAssertFalse(try w.skipped(start: 5, now: 5))
        XCTAssertTrue(try w.skipped(start: 7, now: 7))
        XCTAssertTrue(w.idlePong())
        XCTAssertFalse(w.idlePong())
        XCTAssertNil(try w.acknowledge(1, at: 9))
        XCTAssertTrue(try w.skipped(start: 10, now: 10))
        XCTAssertEqual(w.sequence, 1)
        try w.sent(start: 11, now: 11, bytes: 24, delta: true)
        XCTAssertTrue(w.written(2))
        XCTAssertFalse(w.idlePong())
        XCTAssertFalse(try w.skipped(start: 18, now: 18))
        XCTAssertNil(try w.acknowledge(1, at: 22))
        XCTAssertFalse(w.idlePong())
        XCTAssertEqual(w.ackDeadline, 26)
        XCTAssertEqual(w.sequence, 2)
    }

    /// One millisecond offline ticks. Small edit every fourth sample, otherwise cursor motion.
    /// The reference waits for each presentation. Both paths use the same wire-byte charge.
    func testDelayedPresentationAndRecovery() throws {
        struct Run {
            var sent = [Int]()
            var steadyGap = 0, recovered = 0, peak = 0, peakBytes = 0
        }
        func run(delay: Int, serial: Bool, coalesce: Bool = false) throws -> Run {
            var w = MacFrameWindow(rateKbps: 256)
            var result = Run()
            var acks = [(due: Int, number: UInt32)]()
            var total = 0
            for tick in 0..<15000 {
                let now = Double(tick) / 1000
                while let ack = acks.first, ack.due <= tick {
                    acks.removeFirst()
                    XCTAssertNotNil(try w.acknowledge(ack.number, at: now))
                }
                guard w.canSample, !serial || w.count == 0, w.remaining(at: now) == 0 else { continue }
                let first = w.sequence == 0
                let bytes = w.sequence.isMultiple(of: 4) ? 1024 : 24
                try w.sent(start: now, now: now, bytes: bytes, delta: !first)
                _ = w.written(w.sequence)
                total += bytes
                XCTAssertLessThanOrEqual(total - bytes, tick * 32)
                if first || !coalesce || w.sequence % 3 == 1 {
                    // The same ordered connection recovers at 10 s. New ACKs cannot pass older ones.
                    let due = max(tick + (tick < 10000 ? delay : 20), acks.last?.due ?? 0)
                    acks.append((due, w.sequence))
                }
                if tick < 10000 {
                    if result.sent.count >= 2, let previous = result.sent.last {
                        result.steadyGap = max(result.steadyGap, tick - previous)
                    }
                    result.sent.append(tick)
                } else if tick >= 12000 { result.recovered += 1 }
                result.peak = max(result.peak, w.count)
                result.peakBytes = max(result.peakBytes, w.pendingBytes)
                XCTAssertLessThanOrEqual(w.pendingBytes, w.byteLimit)
                XCTAssertLessThanOrEqual(w.count, MacFrameWindow.maxFrames)
            }
            return result
        }
        for delay in [20, 350, 1600] {
            let old = try run(delay: delay, serial: true)
            let current = try run(delay: delay, serial: false)
            let grouped = try run(delay: delay, serial: false, coalesce: true)
            XCTAssertEqual(old.sent.count, (9999 / max(42, delay)) + 1)
            for measured in [current, grouped] {
                XCTAssertGreaterThanOrEqual(measured.sent[1], delay)
                XCTAssertGreaterThanOrEqual(measured.recovered, 70)
                XCTAssertLessThanOrEqual(measured.steadyGap, max(42, delay / 4))
                if delay == 20 { XCTAssertEqual(measured.sent, old.sent) }
                else { XCTAssertGreaterThanOrEqual(measured.sent.count, old.sent.count * 4) }
            }
            print("Mac ACK \(delay) ms: serial \(old.sent.count), window \(current.sent.count), " +
                  "grouped \(grouped.sent.count), gaps \(current.steadyGap)/\(grouped.steadyGap) ms, " +
                  "peak \(grouped.peak) frames \(grouped.peakBytes) B, recovered \(current.recovered)/\(grouped.recovered)")
        }
    }

    @MainActor
    func testSyntheticOrientationUsesTheNextCaptureAndResetsOnDisconnect() throws {
        let pattern = SyntheticDesktop(compact: true)
        pattern.apply(.move(120, 7))
        pattern.requestRotation()
        XCTAssertTrue(pattern.inputSize == (128, 64))
        let portrait = try pattern.capture()
        XCTAssertEqual([portrait.image.width, portrait.image.height], [64, 128])
        XCTAssertEqual(portrait.cursor, CGPoint(x: 56, y: 120))
        pattern.requestRotation()
        let restored = try pattern.capture()
        XCTAssertEqual([restored.image.width, restored.image.height], [128, 64])
        XCTAssertEqual(restored.cursor, CGPoint(x: 120, y: 7))
        pattern.requestRotation()
        _ = try pattern.capture()
        pattern.apply(nil)
        XCTAssertTrue(pattern.inputSize == (128, 64))
        XCTAssertEqual(try pattern.capture().cursor, CGPoint(x: 17, y: 6))
        pattern.requestRotation()
        pattern.apply(nil)
        XCTAssertEqual(try pattern.capture().image.width, 128)
    }

    @MainActor
    func testIdenticalCanvasUsesCursorPacketThenResetsOnChange() async throws {
        let pattern = SyntheticDesktop(compact: true)
        let picture = try pattern.capture()
        let encoder = MacFrameEncoder()
        func frame(_ picture: HostPicture, _ number: UInt32) async throws -> MacFrameEncoder.Encoded {
            let packet = try await encoder.encode(picture, sequence: number)
            return try XCTUnwrap(packet)
        }
        let first = try await frame(picture, 1)
        let second = try await frame(HostPicture(image: picture.image, cursor: CGPoint(x: 44, y: 11)), 2)
        let third = try await frame(HostPicture(image: picture.image, cursor: nil), 3)
        let fourth = try await frame(pattern.capture(), 4)
        XCTAssertFalse(first.cursorOnly)
        XCTAssertTrue(second.cursorOnly)
        XCTAssertTrue(third.cursorOnly)
        XCTAssertFalse(fourth.cursorOnly)
        let decoder = PCDecoder()
        var frames = [PCFrame]()
        for packet in [first, second, third, fourth] {
            let header = try OfficeWire.header(packet.wire.prefix(5))
            XCTAssertEqual(packet.wire.count, header.payloadBytes + 5)
            if packet.cursorOnly { XCTAssertEqual(packet.wire.count, 24) }
            frames.append(try XCTUnwrap(decoder.decode(header.kind, packet.wire.dropFirst(5))))
        }
        XCTAssertTrue(frames[0].image === frames[1].image)
        XCTAssertEqual(frames[1].x, 44)
        XCTAssertEqual(frames[1].y, 11)
        XCTAssertFalse(frames[2].visible)
        XCTAssertFalse(frames[2].image === frames[3].image)
    }
}
#endif
