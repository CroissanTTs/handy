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

    func testHealthySmoothVideoDoesNotAccumulateFourMillisecondsOfSchedulerDelayPerFrame() throws {
        let period = 1.0 / 60
        func next(ack: TimeInterval, slip: TimeInterval) throws -> TimeInterval {
            var window = MacFrameWindow(pipelineVideo: true, cadence: .smooth)
            try window.sent(start: 1, now: 1.004, bytes: 4096, delta: false, video: true)
            _ = window.written(1)
            _ = try window.acknowledge(1, at: 1.004 + ack)
            let start = 1 + period + slip
            try window.sent(start: start, now: start + 0.006, bytes: 6600, delta: false, video: true)
            return window.remaining(at: start)
        }
        XCTAssertEqual(try next(ack: 0.010, slip: 0.004), period - 0.004, accuracy: 0.000001)
        XCTAssertEqual(try next(ack: 0.010, slip: 0.007), period * 2 / 3, accuracy: 0.000001)
        XCTAssertEqual(try next(ack: 0.010, slip: 0.010), period, accuracy: 0.000001)
        var slow = MacFrameWindow(pipelineVideo: true, cadence: .smooth)
        try slow.sent(start: 1, now: 1, bytes: 4096, delta: false, video: true)
        _ = slow.written(1)
        _ = try slow.acknowledge(1, at: 1.08)
        try slow.sent(start: 1.1, now: 1.104, bytes: 4096, delta: false, video: true)
        _ = slow.written(2)
        let due = 1.1 + period + 0.004
        try slow.sent(start: due, now: due + 0.006, bytes: 6600, delta: false, video: true)
        XCTAssertEqual(slow.remaining(at: due), period, accuracy: 0.000001)
    }

    func testSmoothVideoAndTilesFollowTheDisplayClockAndPayForAllBytes() throws {
        for video in [false, true] {
            var window = MacFrameWindow(pipelineVideo: true, cadence: .smooth)
            let tick = 1.0 / 60.0
            for i in 0..<180 {
                let start = 10 + Double(i) * tick
                XCTAssertEqual(window.remaining(at: start), 0, accuracy: 0.00001)
                try window.sent(start: start, now: start + 0.003, bytes: video ? 7000 : 600,
                                delta: !video, video: video)
                _ = window.written(window.sequence)
                _ = try window.acknowledge(window.sequence, at: start + 0.012)
                XCTAssertEqual(window.remaining(at: start + 0.012), tick - 0.012, accuracy: 0.00001)
            }
            XCTAssertEqual(window.sequence, 180)
            XCTAssertEqual(window.count, 0)
            try window.sent(start: 15, now: 15.004, bytes: 102400, delta: false)
            _ = window.written(window.sequence)
            _ = try window.acknowledge(window.sequence, at: 15.012)
            XCTAssertFalse(window.noteDisplayChange(at: 15.015))
            XCTAssertFalse(window.noteInput(.relative(3, 8), at: 15.015))
            XCTAssertEqual(window.remaining(at: 15.1), 0.104, accuracy: 0.00001)
        }
    }

    func testChangeArrivingDuringAnUnchangedCaptureDoesNotSleepFor125Milliseconds() throws {
        for input: PCInput? in [nil, .relative(1, -1), .scroll(-120, 0), .button(1, true)] {
            var window = MacFrameWindow(pipelineVideo: true, cadence: .smooth)
            try window.sent(start: 1, now: 1, bytes: 800, delta: false)
            _ = window.written(1)
            _ = try window.acknowledge(1, at: 1.01)
            // The fresh surface arrives after the first one was read, while
            // its duplicate check is still running on the encoder actor.
            if let input { XCTAssertFalse(window.noteInput(input, at: 3.003)) }
            else { XCTAssertFalse(window.noteDisplayChange(at: 3.003)) }
            XCTAssertFalse(try window.skipped(start: 3, now: 3.009))
            XCTAssertEqual(window.remaining(at: 3), 1.0 / 60, accuracy: 0.00001)
            XCTAssertFalse(try window.skipped(start: 3.02, now: 3.021))
            XCTAssertEqual(window.remaining(at: 3.02), 0.125, accuracy: 0.00001)
        }
    }

    func testVideoAtATurningPointCanHoldTwoIdenticalSamplesWithoutGoingIdle() throws {
        // An integer-position window can stop changing for several source
        // ticks at the apex of a drag. No duplicate picture should be sent.
        for cadence in [MacStreamCadence.smooth, .standard] {
            let period = 1 / Double(cadence.rawValue)
            var window = MacFrameWindow(pipelineVideo: true, cadence: cadence)
            for i in 0...2 {
                let start = 1 + Double(i) * period
                try window.sent(start: start, now: start + 0.002, bytes: 800, delta: false, video: i > 0)
                _ = window.written(UInt32(i+1))
                _ = try window.acknowledge(UInt32(i+1), at: start + 0.008)
            }
            let lastVideo = 1 + 2 * period
            let probes = cadence == .smooth ? 3 : 1
            for i in 1...probes {
                let now = lastVideo + Double(i) * period + 0.001
                XCTAssertFalse(try window.skipped(start: now, now: now + 0.001))
                XCTAssertEqual(window.remaining(at: now), period, accuracy: 0.00001)
            }
            let still = lastVideo + Double(probes + 1) * period + 0.002
            XCTAssertFalse(try window.skipped(start: still, now: still + 0.001))
            XCTAssertEqual(window.remaining(at: still), 0.125, accuracy: 0.00001)
            XCTAssertEqual(window.sequence, 3)
            XCTAssertEqual(window.pendingBytes, 0)
        }
    }

    func testLocalPointerGetsOneRefreshOfGraceAcrossAnUnchangedSample() throws {
        // The stream omits the pointer. A physical mouse can move without a
        // remote input message or a fresh ScreenCaptureKit image.
        var window = MacFrameWindow(pipelineVideo: true, cadence: .smooth)
        try window.sent(start: 1, now: 1, bytes: 800, delta: false)
        _ = window.written(1)
        _ = try window.acknowledge(1, at: 1.01)
        try window.sent(start: 1.02, now: 1.021, bytes: 24, delta: true)
        _ = window.written(2)
        _ = try window.acknowledge(2, at: 1.029)
        XCTAssertFalse(try window.skipped(start: 1.04, now: 1.041))
        XCTAssertEqual(window.remaining(at: 1.04), 1.0 / 60, accuracy: 0.00001)
        XCTAssertFalse(try window.skipped(start: 1.06, now: 1.061))
        XCTAssertEqual(window.remaining(at: 1.06), 0.125, accuracy: 0.00001)
    }

    func testFreshSurfaceWakesIdleSplitViewerWithSmallDeltaStillInFlight() throws {
        var window = MacFrameWindow(pipelineVideo: true, cadence: .smooth)
        try window.sent(start: 1, now: 1, bytes: 800, delta: false)
        _ = window.written(1)
        _ = try window.acknowledge(1, at: 1.01)
        try window.sent(start: 2, now: 2.001, bytes: 4096, delta: true)
        XCTAssertTrue(window.written(2))
        XCTAssertFalse(try window.skipped(start: 2.02, now: 2.021))
        XCTAssertTrue(window.noteDisplayChange(at: 2.023))
        XCTAssertEqual(window.remaining(at: 2.02), 1.0 / 60, accuracy: 0.00001)
        XCTAssertEqual(window.count, 1)
        XCTAssertEqual(window.pendingBytes, 4096)
        XCTAssertEqual(window.deltaLimit, 24 * 1024)
        XCTAssertFalse(window.changeBudget(.kbps4096, at: 2.04))
        XCTAssertEqual(try window.acknowledge(2, at: 2.05), 2.001)
    }

    func testFreshScreenOrPointerWakesIdleSamplingWithoutExceedingSixty() throws {
        for input: PCInput? in [nil, .relative(1, 3), .scroll(0, 20), .move(100, 100)] {
            var window = MacFrameWindow(pipelineVideo: true, cadence: .smooth)
            try window.sent(start: 1, now: 1, bytes: 800, delta: false)
            _ = window.written(1)
            _ = try window.acknowledge(1, at: 1.01)
            XCTAssertFalse(try window.skipped(start: 3, now: 3.003))
            XCTAssertEqual(window.remaining(at: 3), 0.125, accuracy: 0.00001)
            if let input { XCTAssertTrue(window.noteInput(input, at: 3.006)) }
            else { XCTAssertTrue(window.noteDisplayChange(at: 3.006)) }
            XCTAssertFalse(window.noteDisplayChange(at: 3.008))
            XCTAssertEqual(window.remaining(at: 3.01), 1.0 / 60.0 - 0.01, accuracy: 0.00001)
            XCTAssertFalse(try window.skipped(start: 3.5, now: 3.503))
            XCTAssertTrue(window.noteDisplayChange(at: 3.58))
            XCTAssertEqual(window.remaining(at: 3.58), 0)
        }
    }

    func testLiveBudgetKeepsChargesAndSequenceThroughWriteAndPresentation() throws {
        var w = try opened(rate: 256)
        try w.sent(start: 1, now: 1, bytes: 32000, delta: false)
        XCTAssertFalse(w.changeBudget(.kbps4096, at: 1.1))
        XCTAssertEqual(try w.acknowledge(2, at: 1.2), 1)
        var beforeWriteCompletes = w
        XCTAssertFalse(beforeWriteCompletes.changeBudget(.kbps4096, at: 2))
        XCTAssertTrue(w.written(2))
        XCTAssertFalse(w.changeBudget(.kbps4096, at: 1.9))
        XCTAssertEqual(w.remaining(at: 1.9), 0.1, accuracy: 0.001)
        XCTAssertTrue(w.changeBudget(.kbps4096, at: 2))
        XCTAssertEqual(w.byteLimit, 65536)
        XCTAssertNil(w.cursorDelay(at: 2))
        try w.sent(start: 2, now: 2, bytes: 20480, delta: true)
        XCTAssertTrue(w.written(3))
        XCTAssertEqual(w.remaining(at: 2), 0.04, accuracy: 0.001)
        XCTAssertFalse(w.changeBudget(.kbps256, at: 3))
        XCTAssertEqual(try w.acknowledge(3, at: 3), 2)
        XCTAssertTrue(w.changeBudget(.kbps256, at: 3))
        XCTAssertEqual(w.byteLimit, 16000)
        XCTAssertEqual(w.sequence, 3)
        XCTAssertNil(try w.acknowledge(2, at: 3))
        try w.sent(start: 3, now: 3, bytes: 3200, delta: true)
        // The 1 s ACK established the spacing for the next in-flight delta.
        XCTAssertEqual(w.remaining(at: 3), 1.0 / 6, accuracy: 0.001)
        XCTAssertEqual(w.sequence, 4)
        XCTAssertTrue(w.written(4))
        XCTAssertEqual(try w.acknowledge(4, at: 3.02), 3)
        XCTAssertEqual(w.remaining(at: 3.02), 0.08, accuracy: 0.001)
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

    func testRefreshFeedbackSpreadsOneCorrectionOnlyOnStableNegotiatedVideo() throws {
        func steps(_ values: [Int?], split: Bool = true, tiles: Bool = true,
                   hz: MacStreamCadence = .smooth, load: Int = 1024, rate: Int = 4096,
                   lag: Double = 0.012) throws -> [Int] {
            var w = MacFrameWindow(rateKbps: rate, sequence: UInt32.max - 6,
                                   pipelineVideo: split, pcTiles: tiles, cadence: hz)
            let period = 1.0 / Double(hz.rawValue)
            var start = 1.0, added = [Int]()
            for value in values {
                try w.sent(start: start, now: start + 0.002, bytes: load, delta: false, video: true)
                _ = w.written(w.sequence)
                let now = start + lag
                _ = try w.acknowledge(w.sequence, at: now, refreshUS: value)
                XCTAssertNil(try w.acknowledge(w.sequence, at: now, refreshUS: 15_000))
                let next = now + w.remaining(at: now)
                let extra = Int(((next - start - period) * 1e6).rounded())
                XCTAssertGreaterThanOrEqual(extra, 0)
                if extra != 0 { added.append(extra) }
                start = next
            }
            return added
        }
        let late = [Int?](repeating: 14_000, count: 49)
        XCTAssertEqual(try steps(late), [4_000, 4_000, 500])
        // A late sample that straddles the old 3.5 ms cut is still a
        // single cluster. First picture starts motion. Observe sixteen
        // subsequent ACKs and adjust at most 4 ms on each of three
        // future deadlines. No additional adjustment for one second.
        let edge: [Int?] = [2_200, 2_900, 3_200, 4_100]
        XCTAssertEqual(try steps((0..<18).map { edge[$0 % 4] }), [4_000])
        XCTAssertEqual(try steps((0..<19).map { _ in 13_000 }), [4_000, 3_500])
        XCTAssertEqual(try steps(Array(late.prefix(17))), [])
        // Isolated or stale hints cannot complete a group.
        XCTAssertEqual(try steps(Array(late.prefix(8)) + [Int?](repeating: nil, count: 9)
            + Array(late.prefix(9))), [])
        XCTAssertEqual(try steps([Int?](repeating: 500, count: 49)), [4_000, 4_000, 3_667])
        XCTAssertEqual(try steps([Int?](repeating: 1250, count: 49)), [4_000, 4_000, 4_000])
        XCTAssertEqual(try steps((0..<49).map { $0.isMultiple(of: 2) ? 400 : 16_200 }), [4_000, 4_000, 3_567])
        XCTAssertEqual(try steps((0..<49).map { $0.isMultiple(of: 2) ? 4_500 : 14_000 }), [])
        for value: Int? in [nil, -1, 16_667, 4_001, 5_500, 7_000] {
            XCTAssertEqual(try steps([Int?](repeating: value, count: 60)), [])
        }
        XCTAssertEqual(try steps(late, split: false), [])
        XCTAssertEqual(try steps(late, tiles: false), [])
        XCTAssertEqual(try steps(late, hz: .standard), [])
        XCTAssertEqual(try steps(late, rate: 1024), [])
    }

    func testRefreshHintCannotAdmitAnInvalidAckOrSpendAnUnpaidBudget() throws {
        var w = MacFrameWindow(pipelineVideo: true, pcTiles: true, cadence: .smooth)
        try w.sent(start: 1, now: 1.005, bytes: 128_000, delta: false, video: true)
        _ = w.written(1)
        XCTAssertThrowsError(try w.acknowledge(2, at: 1.01, refreshUS: 14_000))
        XCTAssertEqual(w.pendingBytes, 128_000)
        _ = try w.acknowledge(1, at: 1.05, refreshUS: 14_000)
        XCTAssertEqual(w.remaining(at: 1.05), 0.20, accuracy: 0.000001)
        XCTAssertFalse(w.changeBudget(.kbps1024, at: 1.1))
    }

    func testVideoBaseRecoverySpansCursorAndUnacknowledgedPatchGroupAcrossWrap() throws {
        var w = MacFrameWindow(sequence: UInt32.max - 2, pipelineVideo: true,
                               pcTiles: true, cadence: .smooth)
        try w.sent(start: 1, now: 1, bytes: 1200, delta: false, video: true)
        _ = w.written(.max - 1)
        _ = try w.acknowledge(.max - 1, at: 1.01)
        XCTAssertFalse(w.rejectVideo(at: 1.02), "A displayed video is not pending")
        try w.sent(start: 2, now: 2, bytes: 24, delta: true)
        _ = w.written(.max)
        XCTAssertFalse(w.rejectVideo(at: 2.01), "A cursor does not need a bitmap")
        try w.sent(start: 3, now: 3, bytes: 512, delta: true)
        _ = w.written(0)
        _ = try w.acknowledge(.max, at: 3.01)
        try w.sent(start: 4, now: 4, bytes: 4096, delta: true)
        XCTAssertTrue(w.rejectVideo(at: 4.001))
        XCTAssertEqual(w.count, 0)
        XCTAssertEqual(w.pendingBytes, 0)
        XCTAssertFalse(w.canSample, "The last write must still finish")
        XCTAssertFalse(w.rejectVideo(at: 4.002))
        XCTAssertTrue(w.written(1))
        XCTAssertGreaterThan(w.remaining(at: 4.003), 0)
        XCTAssertNil(try w.acknowledge(0, at: 4.02))
        try w.sent(start: 5, now: 5, bytes: 1_024, delta: false)
        XCTAssertEqual(w.sequence, 2)
        XCTAssertFalse(w.rejectVideo(at: 5.01))
        XCTAssertEqual(w.pendingBytes, 1_024)
    }

    func testVideoBaseRecoveryExpiresOnPatchAckIndependentResetOrUnsupportedLink() throws {
        for (split, supportsTransfer, reset) in [(true, true, false), (true, true, true),
                                                 (true, false, false), (false, true, false)] {
            var w = MacFrameWindow(pipelineVideo: split, pcTiles: supportsTransfer)
            try w.sent(start: 1, now: 1, bytes: 1200, delta: false, video: true)
            _ = w.written(1)
            _ = try w.acknowledge(1, at: 1.01)
            try w.sent(start: 2, now: 2, bytes: 512, delta: !reset)
            _ = w.written(2)
            if !supportsTransfer || !split || reset { XCTAssertFalse(w.rejectVideo(at: 2.01)) }
            if !reset {
                try w.sent(start: 3, now: 3, bytes: 640, delta: true)
                _ = w.written(3)
            }
            _ = try w.acknowledge(w.sequence, at: 3.01)
            try w.sent(start: 4, now: 4, bytes: 1024, delta: true)
            XCTAssertFalse(w.rejectVideo(at: 4.01))
            XCTAssertEqual(w.pendingBytes, 1024, "A late video_error must never release ordinary tiles")
        }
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

    func testFullVideoWindowWaitsBeforeEncodingAndResumesOnPartialCredit() throws {
        var w = MacFrameWindow(pipelineVideo: true, cadence: .smooth)
        try w.sent(start: 0, now: 0, bytes: 1024, delta: false)
        _ = w.written(1)
        _ = try w.acknowledge(1, at: 0.01)
        for i in 0..<4 {
            let t = 1 + Double(i) * 0.03
            try w.sent(start: t, now: t, bytes: 15_360, delta: false, video: true)
            XCTAssertEqual(w.written(w.sequence), i < 3)
        }
        XCTAssertEqual(w.videoLimit, 4096)
        XCTAssertFalse(w.canSample, "A fifth similar picture would erase the prediction chain")
        XCTAssertEqual(w.ackDeadline, 16)
        XCTAssertNil(try w.acknowledge(1, at: 1.095))
        XCTAssertFalse(w.canSample)
        let unpaid = w.remaining(at: 1.10)
        XCTAssertGreaterThan(unpaid, 0)
        XCTAssertEqual(try w.acknowledge(2, at: 1.10), 1)
        XCTAssertTrue(w.canSample, "One ACK freed enough room without draining the group")
        XCTAssertEqual(w.remaining(at: 1.10), unpaid, accuracy: 0.000001)
        XCTAssertEqual(w.videoLimit, 19_456)
        try w.sent(start: 1.13, now: 1.13, bytes: 15_360, delta: false, video: true)
        _ = try w.acknowledge(5, at: 1.135)
        XCTAssertFalse(w.canSample, "Credit cannot overtake the active socket write")
        XCTAssertTrue(w.written(6))
        XCTAssertEqual(w.count, 1)
        XCTAssertEqual(w.pendingBytes, 15_360)
    }

    func testVariableVideoSizesAndNonVideoUpdatesKeepTheirExistingCredit() throws {
        func ready(_ sizes: [Int], cadence: MacStreamCadence = .smooth, video: Bool = true) throws -> Bool {
            var w = MacFrameWindow(pipelineVideo: true, cadence: cadence)
            try w.sent(start: 0, now: 0, bytes: 1024, delta: false)
            _ = w.written(1)
            _ = try w.acknowledge(1, at: 0.01)
            for (index, size) in sizes.enumerated() {
                let t = 1 + Double(index) * 0.12
                try w.sent(start: t, now: t, bytes: size, delta: !video, video: video)
                _ = w.written(w.sequence)
            }
            return w.canSample
        }
        XCTAssertTrue(try ready([61_440]), "An IDR alone does not predict the next frame")
        XCTAssertTrue(try ready([53_000, 2_000, 6_000]), "A small recent P frame still fits")
        XCTAssertTrue(try ready([28_000, 29_003]), "One full tick of credit is sufficient")
        XCTAssertTrue(try ready([15_360, 15_360, 15_360, 15_360], cadence: .standard))
        XCTAssertTrue(try ready([22_000, 22_000, 21_512], video: false), "A cursor can use the last 24 bytes")
    }

    func testSlowFullVideoStreamWaitsForPartialCreditBeforeAReferenceCanBeLost() throws {
        // Six consecutive 1080p packets from the RC 35 synthetic bottleneck.
        // 9,707 bytes remain. Even a typical 12 KiB change no longer fits.
        func pressure(ack: TimeInterval, tiles: Bool = true, animate: Bool = false) throws -> MacFrameWindow {
            var w = MacFrameWindow(rateKbps: 4096, sequence: .max - 4,
                                   pipelineVideo: true, pcTiles: tiles, cadence: .smooth)
            try w.sent(start: 0, now: 0, bytes: 1024, delta: false)
            _ = w.written(w.sequence)
            _ = try w.acknowledge(w.sequence, at: ack)
            if animate { _ = w.noteInput(.key(0x1cd, true), at: 0.99, animated: true) }
            for (index, bytes) in [10696, 6292, 4395, 11868, 13441, 9137].enumerated() {
                let start = 1 + 0.046 * Double(index)
                try w.sent(start: start, now: start + 0.010, bytes: bytes, delta: false, video: true)
                _ = w.written(w.sequence)
            }
            return w
        }
        var slow = try pressure(ack: 0.226)
        XCTAssertEqual(slow.videoLimit, 9707)
        XCTAssertFalse(slow.canSample)
        XCTAssertNil(try slow.acknowledge(.max - 3, at: 1.246))
        XCTAssertFalse(slow.canSample, "Duplicate ACK cannot restore headroom")
        XCTAssertEqual(try slow.acknowledge(.max - 2, at: 1.25), 1.010)
        XCTAssertTrue(slow.canSample)
        XCTAssertEqual(slow.videoLimit, 20403)
        XCTAssertEqual(slow.count, 5)
        XCTAssertTrue(try pressure(ack: 0.011).canSample)
        XCTAssertTrue(try pressure(ack: 0.226, tiles: false).canSample)
        // One desktop switch starts with the prior static screen's delay.
        // Allow its original burst, then use the first video ACK as evidence.
        var motion = try pressure(ack: 0.226, animate: true)
        XCTAssertTrue(motion.canSample, "Do not stall a switch on a previous still image's ACK")
        _ = try motion.acknowledge(.max - 2, at: 1.25)
        try motion.sent(start: 1.28, now: 1.29, bytes: 9000, delta: false, video: true)
        XCTAssertFalse(motion.written(motion.sequence), "The video link itself is slow")
    }

    func testFastVideoRespondsToQueueGrowthWithoutThrottlingAConsistentlyLongLink() throws {
        func congested(initial: TimeInterval = 0.016, after: TimeInterval = 0.2,
                       rate: Int = 4096, tiles: Bool = true,
                       cadence: MacStreamCadence = .smooth) throws -> MacFrameWindow {
            var w = MacFrameWindow(rateKbps: rate, pipelineVideo: true, pcTiles: tiles, cadence: cadence)
            try w.sent(start: 0, now: 0, bytes: 4000, delta: false, video: true)
            _ = w.written(1)
            _ = try w.acknowledge(1, at: initial)
            // The first delayed ACK arrives during a capture. It must not
            // retroactively close the window for the already admitted image.
            for i in 0..<4 {
                let t = after + 0.042 * Double(i)
                try w.sent(start: t, now: t, bytes: 4500, delta: false, video: true)
                XCTAssertTrue(w.written(w.sequence))
            }
            _ = try w.acknowledge(2, at: after + 0.17)
            XCTAssertTrue(w.canSample)
            try w.sent(start: after + 0.168, now: after + 0.175, bytes: 4500, delta: false, video: true)
            _ = w.written(6)
            return w
        }
        var w = try congested()
        XCTAssertFalse(w.canSample)
        XCTAssertEqual(w.count, 4, "Already admitted frames are not discarded")
        _ = try w.acknowledge(3, at: 0.38)
        XCTAssertFalse(w.canSample)
        _ = try w.acknowledge(3, at: 0.39)
        XCTAssertFalse(w.canSample, "A duplicate cannot free credit")
        _ = try w.acknowledge(5, at: 0.40)
        XCTAssertTrue(w.canSample)
        _ = try w.acknowledge(6, at: 0.41)
        for i in 0..<3 {
            let t = 0.44 + 0.03 * Double(i)
            try w.sent(start: t, now: t, bytes: 3000, delta: false, video: true)
            _ = w.written(w.sequence)
        }
        XCTAssertFalse(w.canSample, "A three-tick delay alone cannot oscillate the queue")
        _ = try w.acknowledge(w.sequence, at: 0.521)
        for i in 0..<4 {
            let t = 0.55 + 0.03 * Double(i)
            try w.sent(start: t, now: t, bytes: 3000, delta: false, video: true)
            XCTAssertTrue(w.written(w.sequence), "Fast presentation restores normal depth")
        }
        XCTAssertTrue(try congested(initial: 0.18).canSample)
        XCTAssertTrue(try congested(after: 16).canSample, "Expired observations do not constrain a new route")
        XCTAssertTrue(try congested(rate: 1024).canSample)
        XCTAssertTrue(try congested(tiles: false).canSample)
        XCTAssertTrue(try congested(cadence: .standard).canSample)
    }

    func testPartialAckDuringEncodingCannotInvalidateAnAdmittedFrame() throws {
        var w = MacFrameWindow(pipelineVideo: true, pcTiles: true, cadence: .smooth)
        try w.sent(start: 0, now: 0, bytes: 1024, delta: false)
        _ = w.written(1)
        _ = try w.acknowledge(1, at: 0.01)
        for (i, size) in [1200, 14500, 13700, 13200, 13000].enumerated() {
            let t = 1 + 0.032 * Double(i)
            try w.sent(start: t, now: t, bytes: size, delta: false, video: true)
            _ = w.written(w.sequence)
        }
        XCTAssertTrue(w.canSample)
        let room = try XCTUnwrap(w.videoLimit)
        XCTAssertEqual(try w.acknowledge(2, at: 1.17), 1)
        XCTAssertGreaterThan(try XCTUnwrap(w.videoLimit), room)
        XCTAssertTrue(w.canSample)
        try w.sent(start: 1.165, now: 1.176, bytes: 8400, delta: false, video: true)
        XCTAssertFalse(w.written(w.sequence), "New pressure applies to the next capture")
    }

    func testSmallScrollUpdatesUseOneMoreSlotOnlyOnSplitSmoothLongLinks() throws {
        func trial(sizes: [Int], scroll: Bool = true, split: Bool = true,
                   rate: Int = 4096, cadence: MacStreamCadence = .smooth,
                   rtt: TimeInterval = 0.189) throws -> TimeInterval {
            var w = MacFrameWindow(rateKbps: rate, pipelineVideo: split, pcTiles: split, cadence: cadence)
            try w.sent(start: 0, now: 0, bytes: 1024, delta: false)
            _ = w.written(1)
            _ = try w.acknowledge(1, at: rtt)
            if scroll { _ = w.noteInput(.scroll(120, 0), at: 1) }
            for (i, size) in sizes.enumerated() {
                let start = 1 + Double(i) * 0.035
                try w.sent(start: start, now: start + 0.002, bytes: size, delta: true)
                XCTAssertTrue(w.written(w.sequence))
            }
            return w.remaining(at: 1 + Double(sizes.count - 1) * 0.035)
        }
        let small = [1300, 1150, 1340]
        XCTAssertEqual(try trial(sizes: small), 0.027, accuracy: 1e-6)
        for original in [try trial(sizes: small, scroll: false), try trial(sizes: small, split: false),
                         try trial(sizes: small, rate: 1024), try trial(sizes: [1300, 4200, 1340])] {
            XCTAssertEqual(original, 0.0315, accuracy: 1e-6)
        }
        XCTAssertEqual(try trial(sizes: small, cadence: .standard, rtt: 0.24), 0.04, accuracy: 1e-6)
        XCTAssertEqual(try trial(sizes: small, rtt: 0.42), 0.07, accuracy: 1e-6)
        XCTAssertEqual(try trial(sizes: small, rtt: 0.01), 1.0 / 60, accuracy: 1e-6)
    }

    func testSplitVideoFlightsStaySeparateFromDeltasAndRespectByteCap() throws {
        var w = MacFrameWindow(rateKbps: 1024, pipelineVideo: true)
        try w.sent(start: 0, now: 0, bytes: 1234, delta: false)
        XCTAssertFalse(w.written(1))
        _ = try w.acknowledge(1, at: 0.2)
        XCTAssertNil(w.videoLimit)
        try w.sent(start: 1, now: 1.02, bytes: 4000, delta: false, video: true)
        XCTAssertTrue(w.written(2))
        XCTAssertEqual(w.videoLimit, 60_000)
        // A 20 ms encode and a 31.25 ms transmission can overlap in steady state.
        XCTAssertEqual(w.remaining(at: 1.02), 1 / 30.0 - 0.02, accuracy: 0.00001)
        XCTAssertThrowsError(try w.sent(start: 2, now: 2, bytes: 1024, delta: true))
        XCTAssertThrowsError(try w.sent(start: 2, now: 2, bytes: 1024, delta: false))
        XCTAssertThrowsError(try w.sent(start: 2, now: 2, bytes: 60_001, delta: false, video: true))
        try w.sent(start: 2, now: 2, bytes: 60_000, delta: false, video: true)
        XCTAssertFalse(w.written(3))
        XCTAssertEqual(w.pendingBytes, 64_000)
        XCTAssertFalse(w.changeBudget(.kbps4096, at: 3))
        XCTAssertNil(w.cursorDelay(at: 3))
        XCTAssertEqual(try w.acknowledge(2, at: 2.03), 1.02)
        XCTAssertTrue(w.rejectVideo(at: 2.04))
        XCTAssertNil(try w.acknowledge(3, at: 2.07))
        XCTAssertEqual(w.pendingBytes, 0)
        XCTAssertGreaterThan(w.remaining(at: 2.07), 0.30)
        try w.sent(start: 3, now: 3, bytes: 1200, delta: true)
        XCTAssertTrue(w.written(4))
        XCTAssertNil(w.videoLimit)
        XCTAssertFalse(w.rejectVideo(at: 3.01))
        XCTAssertThrowsError(try w.sent(start: 4, now: 4, bytes: 4000, delta: false, video: true))
    }

    func testSplitCadenceAbsorbsShortTimerSlipsButDoesNotChaseAStall() throws {
        var w = MacFrameWindow(rateKbps: 4096, pipelineVideo: true)
        try w.sent(start: 0, now: 0, bytes: 1000, delta: false)
        XCTAssertFalse(w.written(1))
        _ = try w.acknowledge(1, at: 0.01)
        let period = 1.0 / Double(MacFrameWindow.fpsLimit)
        for i in 0..<60 {
            let planned = 1 + Double(i) * period
            let t = planned + (i == 0 ? 0 : 0.003)
            try w.sent(start: t, now: t + 0.006, bytes: 500, delta: true)
            XCTAssertTrue(w.written(w.sequence))
            _ = try w.acknowledge(w.sequence, at: t + 0.013)
            if i == 59 {
                XCTAssertEqual(w.remaining(at: t), planned + period - t, accuracy: 0.00001)
            }
        }
        try w.sent(start: 4, now: 4.006, bytes: 500, delta: true)
        XCTAssertEqual(w.remaining(at: 4), period, accuracy: 0.00001)
        XCTAssertTrue(w.written(w.sequence))
        _ = try w.acknowledge(w.sequence, at: 4.013)
        try w.sent(start: 4.04, now: 4.05, bytes: 100_000, delta: false)
        XCTAssertEqual(w.remaining(at: 4.05), 100000.0 / 512000, accuracy: 0.00001)
    }

    func testLightSplitDeltasKeepTheirClockAfterRepeatedLateWakes() throws {
        let period = 1.0 / Double(MacFrameWindow.fpsLimit)
        var w = MacFrameWindow(pipelineVideo: true)
        try w.sent(start: 1, now: 1, bytes: 1024, delta: false)
        XCTAssertFalse(w.written(1))
        _ = try w.acknowledge(1, at: 1.007)
        let delays = [0.29, 0.04, 0.25, 0.31, 0.03, 0.22]
        for i in 1...120 {
            let planned = 1 + Double(i) * period
            let due = planned + delays[i % delays.count] * period
            let wait = w.remaining(at: due)
            guard wait == 0 else { return XCTFail("Lost the original cadence on frame \(i)") }
            try w.sent(start: due, now: due + 0.007, bytes: 700, delta: true)
            XCTAssertTrue(w.written(w.sequence))
            _ = try w.acknowledge(w.sequence, at: due + 0.014)
            let next = w.remaining(at: due)
            guard abs(next - (planned + period - due)) < 0.000001 else {
                return XCTFail("A short late wake moved the next deadline on frame \(i)")
            }
        }
    }

    func testSplitCorrectionIsBoundedAndStillPaysForTheLastWrite() throws {
        let period = 1.0 / Double(MacFrameWindow.fpsLimit)
        func delay(_ slip: Double, split: Bool = true, ack: Double? = 0.007, size: Int = 700,
                   video: Bool = false, encoding: Double = 0.007) throws -> Double {
            var w = MacFrameWindow(pipelineVideo: split)
            try w.sent(start: 1, now: 1, bytes: 1024, delta: false)
            _ = w.written(1)
            _ = try w.acknowledge(1, at: 1.007)
            let start = 2.0
            try w.sent(start: start, now: start, bytes: 700, delta: true)
            _ = w.written(2)
            if let ack { _ = try w.acknowledge(2, at: start + ack) }
            let t = start + period * (1 + slip)
            XCTAssertEqual(w.remaining(at: t), 0, accuracy: 0.000001)
            try w.sent(start: t, now: t + encoding, bytes: size, delta: !video, video: video)
            return w.remaining(at: t)
        }
        XCTAssertEqual(try delay(0.28), period * 0.72, accuracy: 0.000001)
        XCTAssertEqual(try delay(0.46), period * 2 / 3, accuracy: 0.000001)
        XCTAssertEqual(try delay(0.51), period, accuracy: 0.000001)
        XCTAssertEqual(try delay(0.28, split: false), period, accuracy: 0.000001)
        XCTAssertEqual(try delay(0.28, ack: nil), period, accuracy: 0.000001)
        XCTAssertEqual(try delay(0.28, ack: period * 1.1), period, accuracy: 0.000001)
        XCTAssertEqual(try delay(0.28, size: 24), period, accuracy: 0.000001)
        XCTAssertEqual(try delay(0.28, size: 5000), period, accuracy: 0.000001)
        XCTAssertEqual(try delay(0.28, video: true), period, accuracy: 0.000001)
        XCTAssertEqual(try delay(0.46, size: 4096, encoding: 0.021),
                       0.021 + 4096 / 512_000.0, accuracy: 0.000001)
    }

    func testOnlyStableSurfaceOffersCanAdvanceTheNextPaidVideoSlot() throws {
        let period = 1.0 / 60
        func deadline(age: TimeInterval = 0.008, interval: TimeInterval = 1 / 60,
                      fresh: Bool = true, rate: Int = 4096, tiles: Bool = true, bytes: Int = 6000,
                      priorBytes: Int = 512, captureTime: TimeInterval = 0.003) throws -> TimeInterval {
            var w = MacFrameWindow(rateKbps: rate, pipelineVideo: true, pcTiles: tiles, cadence: .smooth)
            let start = 1.0 + period
            try w.sent(start: 1, now: 1.002, bytes: priorBytes, delta: false, video: true)
            _ = w.written(1)
            _ = try w.acknowledge(1, at: 1.007)
            let remaining = w.remaining(at: 1.008)
            for index in (0...4).reversed() {
                w.noteDisplayChange(at: start - age - Double(index) * interval, surface: fresh)
            }
            XCTAssertEqual(w.remaining(at: 1.008), remaining)
            try w.sent(start: start, now: start + captureTime, bytes: bytes, delta: false, video: true)
            return w.remaining(at: start)
        }

        let shifted = try deadline()
        XCTAssertLessThan(shifted, period - 0.001)
        XCTAssertGreaterThanOrEqual(shifted, period - 0.003)
        XCTAssertEqual(try deadline(fresh: false), period, accuracy: 1e-6)
        XCTAssertEqual(try deadline(tiles: false), period, accuracy: 1e-6)
        XCTAssertEqual(try deadline(interval: period / 2), period, accuracy: 1e-6)
        XCTAssertEqual(try deadline(interval: period * 2), period, accuracy: 1e-6)
        XCTAssertEqual(try deadline(age: 0.0005), period, accuracy: 1e-6)
        XCTAssertEqual(try deadline(age: period + 0.002), period, accuracy: 1e-6)
        XCTAssertEqual(try deadline(rate: 2048, bytes: 2000), period, accuracy: 1e-6)
        // A surface can arrive during the encode, before the next deadline.
        XCTAssertEqual(try deadline(age: -0.005, captureTime: 0.008), shifted, accuracy: 1e-6)
        let almostDue = try deadline(bytes: 9100, priorBytes: 7600)
        XCTAssertEqual(almostDue, 16700.0 / 512000 - period, accuracy: 1e-6)
        XCTAssertEqual(try deadline(bytes: 18000), 18512.0 / 512000 - period, accuracy: 1e-6)
    }

    func testSurfaceClockCannotOutrunSixtyHertzOrOverrideViewerFeedback() throws {
        let period = 1.0 / 60
        func run(peer: Bool) throws -> TimeInterval {
            var window = MacFrameWindow(pipelineVideo: true, pcTiles: true, cadence: .smooth)
            var start = 1.0
            var offer = start - 0.008
            for n in 0..<180 {
                // A slightly fast callback stream must not act as a faster frame cap.
                while offer <= start + 0.004 {
                    window.noteDisplayChange(at: offer, surface: true)
                    offer += peer ? period : 0.016
                }
                try window.sent(start: start, now: start + 0.004, bytes: 5000, delta: false, video: true)
                _ = window.written(window.sequence)
                _ = try window.acknowledge(window.sequence, at: start + 0.009, refreshUS: peer ? 5500 : nil)
                let interval = window.remaining(at: start)
                XCTAssertGreaterThanOrEqual(interval, period - 0.003001)
                if peer { XCTAssertEqual(interval, period, accuracy: 1e-6) }
                start += interval
                XCTAssertGreaterThanOrEqual(start + 1e-6, 1 + Double(n) * period)
            }
            return start
        }
        XCTAssertLessThan(try run(peer: false), 4 - 0.003)
        XCTAssertEqual(try run(peer: true), 4, accuracy: 1e-6)
    }

    func testOnlyAStableSurfaceMayReleaseTheCurrentPaidVideoTimer() throws {
        let period = 1.0 / 60, start = 1.0 + period
        func ready(age: TimeInterval = 0.002, feedback: Int? = nil,
                   bytes: Int = 5000, prior: Int = 512) throws -> MacFrameWindow {
            var w = MacFrameWindow(pipelineVideo: true, pcTiles: true, cadence: .smooth)
            try w.sent(start: 1, now: 1.003, bytes: prior, delta: false, video: true)
            _ = w.written(1)
            _ = try w.acknowledge(1, at: 1.007)
            for index in (0...4).reversed() {
                w.noteDisplayChange(at: start - age - Double(index) * period, surface: true)
            }
            try w.sent(start: start, now: start + 0.004, bytes: bytes, delta: false, video: true)
            _ = w.written(2)
            _ = try w.acknowledge(2, at: start + 0.009, refreshUS: feedback)
            return w
        }
        let offer = start + period - 0.002
        var w = try ready()
        XCTAssertTrue(w.needsPreciseTimer)
        XCTAssertGreaterThan(w.remaining(at: offer), 0)
        XCTAssertTrue(w.noteDisplayChange(at: offer, surface: true, waitingForPace: true))
        XCTAssertEqual(w.remaining(at: offer), 0)
        XCTAssertFalse(w.noteDisplayChange(at: offer, surface: true, waitingForPace: true))

        // No wake outside a pending timer, on input or on delayed viewer feedback.
        for (surface, pacing, refresh) in [(true, false, nil), (false, true, nil), (true, true, 5300)] {
            var copy = try ready(feedback: refresh)
            let remaining = copy.remaining(at: offer)
            XCTAssertFalse(copy.noteDisplayChange(at: offer, surface: surface, waitingForPace: pacing))
            XCTAssertEqual(copy.remaining(at: offer), remaining)
        }
        var early = try ready(age: 0.006)
        XCTAssertFalse(early.noteDisplayChange(at: start + period - 0.006, surface: true, waitingForPace: true))
        var irregular = try ready(age: 0.008)
        XCTAssertFalse(irregular.noteDisplayChange(at: start + period - 0.004, surface: true, waitingForPace: true))
        var charged = try ready(bytes: 9100, prior: 7600)
        XCTAssertFalse(charged.noteDisplayChange(at: offer, surface: true, waitingForPace: true))
        XCTAssertGreaterThan(charged.remaining(at: offer), 0)
        var retry = try ready()
        _ = try retry.skipped(start: start + period, now: start + period + 0.001)
        XCTAssertFalse(retry.noteDisplayChange(at: start + 2 * period - 0.002, surface: true, waitingForPace: true))
    }

    func testReleasedVideoClockKeepsFallbackAndCannotGainTwoFrames() throws {
        let period = 1.0 / 60
        for step in [period, 0.016] {
            var w = MacFrameWindow(pipelineVideo: true, pcTiles: true, cadence: .smooth)
            var start = 1.0, offer = 1.0 - 0.002, wakes = 0
            for n in 0..<180 {
                while offer <= start + 0.004 {
                    w.noteDisplayChange(at: offer, surface: true)
                    offer += step
                }
                try w.sent(start: start, now: start + 0.004, bytes: 5000, delta: false, video: true)
                _ = w.written(w.sequence)
                _ = try w.acknowledge(w.sequence, at: start + 0.008)
                let fallback = start + w.remaining(at: start)
                XCTAssertLessThanOrEqual(fallback - start, period + 0.001501)
                var next = fallback
                if offer < fallback {
                    if w.noteDisplayChange(at: offer, surface: true, waitingForPace: true) {
                        next = offer
                        wakes += 1
                        XCTAssertEqual(w.remaining(at: next), 0)
                    }
                    offer += step
                }
                XCTAssertGreaterThanOrEqual(next - start, period - 0.003001)
                start = next
                XCTAssertGreaterThanOrEqual(start + 1e-6, 1 + Double(n) * period)
            }
            if step == period { XCTAssertGreaterThan(wakes, 160) }
        }
    }

    func testActiveWakeNeverCutsAcrossAnUnfinishedWriteOrLongPresentation() throws {
        let period = 1.0 / 60
        var w = MacFrameWindow(pipelineVideo: true, pcTiles: true, cadence: .smooth)
        for n in 0...7 {
            let start = 1 + Double(n) * period
            w.noteDisplayChange(at: start - 0.002, surface: true)
            try w.sent(start: start, now: start + 0.003, bytes: 5000, delta: false, video: true)
            if n < 7 {
                _ = w.written(w.sequence)
                _ = try w.acknowledge(w.sequence, at: start + 0.009)
            }
        }
        let offer = 1 + 8 * period - 0.002
        XCTAssertGreaterThan(w.remaining(at: offer), 0)
        var pending = w
        XCTAssertFalse(pending.noteDisplayChange(at: offer, surface: true, waitingForPace: true))
        _ = w.written(w.sequence)
        XCTAssertTrue(w.noteDisplayChange(at: offer, surface: true, waitingForPace: true))
        // The slow ACK arrives after the active slot. Even with a new series of
        // regular offers, the next packet must not use the preceding hint.
        _ = try w.acknowledge(w.sequence, at: offer + 0.040)
        let next = offer + 3 * period
        for n in 1...3 { w.noteDisplayChange(at: offer + Double(n) * period, surface: true) }
        try w.sent(start: next, now: next + 0.003, bytes: 5000, delta: false, video: true)
        _ = w.written(w.sequence)
        XCTAssertFalse(w.needsPreciseTimer)
        XCTAssertFalse(w.noteDisplayChange(at: next + period - 0.001, surface: true, waitingForPace: true))
    }

    func testTightWakeAppliesOnlyDuringLightLiveSplitVideoOrSmallDelta() throws {
        func prepared(hz: MacStreamCadence = .smooth, rate: Int = 4096, split: Bool = true,
                      video: Bool = true, lag: TimeInterval = 0.012, bytes: Int = 6000) throws -> MacFrameWindow {
            var w = MacFrameWindow(rateKbps: rate, pipelineVideo: split, pcTiles: split, cadence: hz)
            XCTAssertFalse(w.needsPreciseTimer)
            try w.sent(start: 1, now: 1.002, bytes: 300, delta: false, video: video)
            _ = w.written(1)
            _ = try w.acknowledge(1, at: 1.002 + lag)
            XCTAssertFalse(w.needsPreciseTimer)
            let start = max(1.020, 1.003 + lag)
            try w.sent(start: start, now: start + 0.005, bytes: bytes, delta: !video, video: video)
            _ = w.written(2)
            return w
        }
        var live = try prepared()
        XCTAssertTrue(live.needsPreciseTimer)
        _ = try live.acknowledge(2, at: 1.035)
        XCTAssertTrue(live.needsPreciseTimer)
        XCTAssertFalse(try live.skipped(start: 1.04, now: 1.041))
        XCTAssertFalse(live.needsPreciseTimer)
        XCTAssertFalse(try prepared(hz: .standard).needsPreciseTimer)
        XCTAssertFalse(try prepared(rate: 1024).needsPreciseTimer)
        XCTAssertFalse(try prepared(split: false).needsPreciseTimer)
        XCTAssertFalse(try prepared(video: false).needsPreciseTimer)
        XCTAssertFalse(try prepared(lag: 0.15).needsPreciseTimer)
        XCTAssertFalse(try prepared(bytes: 90_000).needsPreciseTimer)

        for bytes in [24, 25, 2048] {
            var small = try prepared(video: false, bytes: bytes)
            XCTAssertTrue(small.needsPreciseTimer)
            var queued = small
            try queued.sent(start: 1.04, now: 1.041, bytes: bytes, delta: true)
            XCTAssertFalse(queued.needsPreciseTimer)
            _ = try small.acknowledge(2, at: 1.035)
            XCTAssertTrue(small.needsPreciseTimer)
            var reset = small
            XCTAssertTrue(reset.changeBudget(.kbps4096, at: 2))
            XCTAssertFalse(reset.needsPreciseTimer)
            XCTAssertFalse(try small.skipped(start: 1.04, now: 1.041))
            XCTAssertFalse(small.needsPreciseTimer)
        }
        XCTAssertFalse(try prepared(video: false, bytes: 2049).needsPreciseTimer)
        XCTAssertFalse(try prepared(hz: .standard, video: false, bytes: 24).needsPreciseTimer)
        XCTAssertFalse(try prepared(rate: 1024, video: false, bytes: 24).needsPreciseTimer)
        XCTAssertFalse(try prepared(split: false, video: false, bytes: 24).needsPreciseTimer)
        XCTAssertFalse(try prepared(video: false, lag: 0.15, bytes: 24).needsPreciseTimer)
    }

    func testEncoderSkipAfterLargeIDRRetainsPacingAndDoesNotEnterIdleWait() throws {
        for hz in [MacStreamCadence.smooth, .standard] {
            let tick = 1.0 / Double(hz.rawValue)
            var w = MacFrameWindow(rateKbps: 4096, pipelineVideo: hz == .smooth, pcTiles: true, cadence: hz)
            try w.sent(start: 1, now: 1.01, bytes: 51200, delta: false, video: true)
            _ = w.written(1)
            _ = try w.acknowledge(1, at: 1.07)
            XCTAssertGreaterThan(w.remaining(at: 1.07), 0)
            let start = 1.12
            XCTAssertEqual(w.remaining(at: start), 0)
            var duplicate = w
            XCTAssertFalse(try duplicate.skipped(start: start, now: start + 0.001))
            XCTAssertTrue(duplicate.idleWait)
            XCTAssertEqual(duplicate.remaining(at: start), 0.125, accuracy: 0.000001)
            XCTAssertFalse(try w.skipped(start: start, now: start + 0.001, videoDropped: true))
            XCTAssertFalse(w.idleWait)
            XCTAssertEqual(w.sequence, 1)
            XCTAssertEqual(w.pendingBytes, 0)
            XCTAssertEqual(w.remaining(at: start), tick, accuracy: 0.000001)
            try w.sent(start: start + tick, now: start + tick + 0.003, bytes: 4096, delta: false, video: true)
            XCTAssertEqual(w.sequence, 2)
            XCTAssertEqual(w.pendingBytes, 4096)
            _ = w.written(2)
            if hz == .smooth {
                let third = start + tick * 2.1
                XCTAssertFalse(try w.skipped(start: third, now: third + 0.001, videoDropped: true))
                XCTAssertEqual(w.count, 1)
                XCTAssertEqual(w.pendingBytes, 4096)
                XCTAssertEqual(w.sequence, 2)
                XCTAssertTrue(w.rejectVideo(at: third + 0.002))
            }
        }
    }

    func testEncoderSkipIsNeitherAStillImageNorASentOrRejectedPicture() {
        var stats = MacHostMetrics(start: 0)
        _ = stats.record(nil, began: 0.2, captured: 0.21, now: 0.22)
        XCTAssertTrue(stats.record(nil, began: 1, captured: 1.01, now: 1.02, videoDropped: true))
        XCTAssertEqual(stats.skipped, 1)
        XCTAssertEqual(stats.skippedVideoFrames, 1)
        XCTAssertFalse(stats.videoFallback)
        XCTAssertEqual(stats.videoFrames, 0)
        XCTAssertEqual(stats.mediaBytes, 0)
        XCTAssertEqual(stats.pictureUpdatesPerSecond, 0)
    }

    func testEarlyDuplicateGetsOneRetryAtTheLastVideoPicturesRealDeadline() throws {
        let tick = 1.0 / 60
        func feed(_ video: Bool) throws -> MacFrameWindow {
            var w = MacFrameWindow(rateKbps: 4096, pipelineVideo: true, pcTiles: true, cadence: .smooth)
            for start in [1.0, 1 + tick + 0.004] {
                try w.sent(start: start, now: start + 0.006, bytes: 4096, delta: !video, video: video)
                _ = w.written(w.sequence)
                _ = try w.acknowledge(w.sequence, at: start + 0.010)
            }
            return w
        }
        var w = try feed(true)
        let early = 1 + 2 * tick + 0.0001
        let actual = 1 + 2 * tick + 0.004
        XCTAssertEqual(w.remaining(at: early), 0)
        XCTAssertFalse(try w.skipped(start: early, now: early + 0.001))
        XCTAssertEqual(w.remaining(at: early), actual - early, accuracy: 0.000001)
        XCTAssertEqual(w.sequence, 2)
        var advanced = w
        try advanced.sent(start: actual, now: actual + 0.005, bytes: 4096, delta: false, video: true)
        _ = advanced.written(3)
        _ = try advanced.acknowledge(3, at: actual + 0.009)
        // A successful retry must not move every future tick by the
        // amount of the original wake-up delay.
        XCTAssertEqual(advanced.remaining(at: actual), tick - 0.004, accuracy: 0.000001)
        XCTAssertFalse(try w.skipped(start: actual, now: actual + 0.001))
        XCTAssertEqual(w.remaining(at: actual), tick, accuracy: 0.000001)
        XCTAssertEqual(w.sequence, 2)
        for video in [false, true] {
            var normal = try feed(video)
            XCTAssertFalse(try normal.skipped(start: actual + 0.001, now: actual + 0.002))
            XCTAssertEqual(normal.remaining(at: actual + 0.001), tick, accuracy: 0.000001)
        }
    }

    func testSmoothVideoKeepsTheClockForAPaidFrameButNeverSpendsFutureCredit() throws {
        let period = 1.0 / 60
        func next(_ bytes: Int) throws -> TimeInterval {
            var w = MacFrameWindow(rateKbps: 4096, pipelineVideo: true, pcTiles: true, cadence: .smooth)
            for i in 0..<5 {
                let t = 1 + Double(i) * period
                try w.sent(start: t, now: t + 0.002, bytes: 4_096, delta: false, video: true)
                _ = w.written(w.sequence)
                _ = try w.acknowledge(w.sequence, at: t + 0.010)
            }
            let t = 1 + 5 * period + 0.004
            try w.sent(start: t, now: t + 0.005, bytes: bytes, delta: false, video: true)
            _ = w.written(w.sequence)
            _ = try w.acknowledge(w.sequence, at: t + 0.010)
            return w.remaining(at: t)
        }
        XCTAssertEqual(try next(11_200), period - 0.004, accuracy: 0.000001)
        XCTAssertGreaterThan(try next(49_152), period * 2)
    }

    func testOneDuplicateInContinuousMotionGetsOneExtraTickOnly() throws {
        var w = MacFrameWindow(pipelineVideo: true)
        try w.sent(start: 0, now: 0, bytes: 1000, delta: false)
        XCTAssertFalse(w.written(1))
        _ = try w.acknowledge(1, at: 0.01)
        for i in 1...3 {
            let t = Double(i) * 0.04
            try w.sent(start: t, now: t, bytes: 1000, delta: false, video: true)
            XCTAssertTrue(w.written(w.sequence))
        }
        XCTAssertFalse(try w.skipped(start: 0.16, now: 0.17))
        XCTAssertEqual(w.count, 3)
        XCTAssertEqual(w.remaining(at: 0.16), 1.0 / 30, accuracy: 0.00001)
        _ = try w.acknowledge(4, at: 0.18)
        XCTAssertFalse(try w.skipped(start: 0.20, now: 0.21))
        XCTAssertEqual(w.remaining(at: 0.20), 0.125, accuracy: 0.00001)
        XCTAssertTrue(w.idleWait)
    }

    func testSplitVideoUsesOnlyEarnedCreditAndNeverBanksIdleSeconds() throws {
        var w = MacFrameWindow(rateKbps: 1024, pipelineVideo: true)
        try w.sent(start: 0, now: 0.01, bytes: 512, delta: false)
        XCTAssertFalse(w.written(1))
        _ = try w.acknowledge(1, at: 0.03)
        let step = 1 / Double(MacFrameWindow.fpsLimit)
        for i in 0..<12 {
            let t = 1 + Double(i) * step
            // 8,400 bytes per pair fit within two display intervals at 1024 kbps.
            try w.sent(start: t, now: t + 0.01, bytes: i.isMultiple(of: 2) ? 1000 : 7400,
                       delta: false, video: true)
            XCTAssertTrue(w.written(w.sequence))
            _ = try w.acknowledge(w.sequence, at: t + 0.02)
            XCTAssertEqual(w.remaining(at: t + 0.02), step - 0.02, accuracy: 0.00001)
        }
        // No idle bonus. Never carry old-rate credit across a live reconfiguration.
        try w.sent(start: 8, now: 8, bytes: 32000, delta: false, video: true)
        XCTAssertTrue(w.written(w.sequence))
        _ = try w.acknowledge(w.sequence, at: 8.01)
        XCTAssertEqual(w.remaining(at: 8), 0.25, accuracy: 0.00001)
        XCTAssertFalse(w.changeBudget(.kbps4096, at: 8.23))
        XCTAssertTrue(w.changeBudget(.kbps4096, at: 8.25))
        try w.sent(start: 8.32, now: 8.32, bytes: 51200, delta: false, video: true)
        XCTAssertEqual(w.remaining(at: 8.32), 0.1, accuracy: 0.00001)
    }

    func testVideoErrorDiscardsOnlyQueuedVideoAndKeepsTheLastWriteBarrier() throws {
        var w = MacFrameWindow(rateKbps: 4096, sequence: .max - 2, pipelineVideo: true)
        try w.sent(start: 0, now: 0, bytes: 1024, delta: false)
        XCTAssertFalse(w.written(.max - 1))
        _ = try w.acknowledge(.max - 1, at: 0.2)
        for i in 0..<MacFrameWindow.maxFrames {
            let t = 1 + 0.04 * Double(i)
            try w.sent(start: t, now: t, bytes: 2000, delta: false, video: true)
            if i+1 < MacFrameWindow.maxFrames {
                XCTAssertTrue(w.written(w.sequence))
            }
        }
        let last = w.sequence
        XCTAssertEqual(w.count, MacFrameWindow.maxFrames)
        XCTAssertFalse(w.canSample)
        XCTAssertEqual(try w.acknowledge(0, at: 1.3), 1.04)
        XCTAssertEqual(w.count, MacFrameWindow.maxFrames - 2)
        XCTAssertTrue(w.rejectVideo(at: 1.31))
        XCTAssertFalse(w.rejectVideo(at: 1.32))
        XCTAssertEqual(w.pendingBytes, 0)
        XCTAssertNil(w.ackDeadline)
        XCTAssertNil(try w.acknowledge(last, at: 1.33))
        XCTAssertFalse(w.canSample)
        XCTAssertTrue(w.written(last))
        try w.sent(start: 1.5, now: 1.5, bytes: 10_000, delta: false)
        XCTAssertFalse(w.written(last &+ 1))
        XCTAssertFalse(w.rejectVideo(at: 1.6))
        XCTAssertEqual(w.pendingBytes, 10_000)
        XCTAssertEqual(try w.acknowledge(last &+ 1, at: 1.7), 1.5)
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
        XCTAssertEqual(w.remaining(at: 1.02), 1.0 / Double(MacFrameWindow.fpsLimit) - 0.02, accuracy: 0.000001)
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
            XCTAssertThrowsError(try w.sent(start: 0.01, now: 0.01, bytes: 24, delta: true, early: .cursor))
            XCTAssertThrowsError(try w.sent(start: 0.06, now: 0.06, bytes: 25, delta: true, early: .cursor))
            XCTAssertThrowsError(try w.sent(start: 0.06, now: 0.06, bytes: 24, delta: false, early: .cursor))
            for i in 0..<12 {
                let t = Double(i + 1) * 0.06
                XCTAssertEqual(w.cursorDelay(at: t), 0)
                try w.sent(start: t, now: t, bytes: 24, delta: true, early: .cursor)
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
            XCTAssertThrowsError(try w.sent(start: t + 0.1, now: t + 0.1, bytes: 24, delta: true, early: .cursor))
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

    func testEarlyEditBudgetIsSharedByEveryProbeAndSurvivesNewInputWhileEncoding() throws {
        for rate in [256, 512, 1024, 2048, 4096] {
            let b = rate * 125
            var w = MacFrameWindow(rateKbps: rate, sequence: .max - 1)
            w.noteInput(.text("A"), at: 0.05)
            try w.sent(start: 0, now: 0.1, bytes: b, delta: false)
            XCTAssertNil(w.beginEdit(at: 0.2))
            XCTAssertFalse(w.written(.max))
            XCTAssertNil(w.beginEdit(at: 0.2))
            _ = try w.acknowledge(.max, at: 0.13)
            XCTAssertThrowsError(try w.sent(start: 0.2, now: 0.2, bytes: 100, delta: true, early: .edit))
            let limit = min(16_384, b / 10)
            XCTAssertEqual(w.beginEdit(at: 0.2), limit)
            XCTAssertNil(w.beginEdit(at: 0.21))
            XCTAssertThrowsError(try w.sent(start: 0.2, now: 0.21, bytes: limit + 1, delta: true, early: .edit))
            w.noteInput(.key(65, true), at: 0.205)
            try w.sent(start: 0.2, now: 0.21, bytes: 500, delta: true, early: .edit)
            XCTAssertEqual(w.sequence, 0)
            XCTAssertFalse(w.written(0))
            XCTAssertNil(w.beginEdit(at: 0.4))
            _ = try w.acknowledge(0, at: 0.23)
            XCTAssertNil(w.beginEdit(at: 0.28))
            try w.sent(start: 0.3, now: 0.3, bytes: 24, delta: true, early: .cursor)
            XCTAssertFalse(w.written(1))
            _ = try w.acknowledge(1, at: 0.32)
            XCTAssertEqual(w.beginEdit(at: 0.4), limit - 500)
            try w.sent(start: 0.4, now: 0.41, bytes: limit - 500, delta: true, early: .edit)
            XCTAssertFalse(w.written(2))
            _ = try w.acknowledge(2, at: 0.43)
            w.noteInput(.click(12, 6, 1, true), at: 0.5)
            XCTAssertNil(w.beginEdit(at: 0.7))
            XCTAssertEqual(w.remaining(at: 1.1), Double(limit + 24) / Double(b), accuracy: 0.000001)
        }
    }

    func testAnAcknowledgedCursorCannotStarveAnEditDuringContinuousMotion() throws {
        var w = try opened(rate: 256)
        try w.sent(start: 1, now: 1, bytes: 32_000, delta: false)
        XCTAssertFalse(w.written(2))
        _ = try w.acknowledge(2, at: 1.004)
        w.noteInput(.click(3, 8, 3, false), at: 1.005)
        XCTAssertNil(w.beginEditAfterCursor(at: 1.055), "Let the first moving cursor through")
        try w.sent(start: 1.055, now: 1.056, bytes: 24, delta: true, early: .cursor)
        XCTAssertNil(w.beginEditAfterCursor(at: 1.10))
        XCTAssertFalse(w.written(3))
        XCTAssertNil(w.beginEditAfterCursor(at: 1.10), "Do not sample past an unacknowledged cursor")
        _ = try w.acknowledge(3, at: 1.061)
        XCTAssertNil(w.beginEditAfterCursor(at: 1.08), "Respect the media rate ceiling")
        w.noteInput(.move(4, 8), at: 1.08)
        XCTAssertNil(w.beginEditAfterCursor(at: 1.09), "A short cursor burst should not trigger a capture")
        XCTAssertEqual(w.cursorDelay(at: 1.09), 0, "A stationary cursor leaves this slot for typing")
        try w.sent(start: 1.09, now: 1.091, bytes: 24, delta: true, early: .cursor)
        XCTAssertFalse(w.written(4))
        _ = try w.acknowledge(4, at: 1.10)
        w.noteInput(.move(8, 8), at: 1.11)
        XCTAssertEqual(w.beginEditAfterCursor(at: 1.13), 3200)
        try w.sent(start: 1.13, now: 1.134, bytes: 800, delta: true, early: .edit)
        XCTAssertFalse(w.written(5))
        _ = try w.acknowledge(5, at: 1.14)
        XCTAssertNil(w.beginEditAfterCursor(at: 1.25))
        XCTAssertEqual(w.remaining(at: 2), 848 / 32000.0, accuracy: 0.0001)
    }

    func testInputDuringAnUnchangedCaptureKeepsAnEarlierCheck() throws {
        var w = try opened()
        XCTAssertFalse(w.noteInput(.text("During capture"), at: 1.013))
        XCTAssertFalse(try w.skipped(start: 1, now: 1.016))
        XCTAssertLessThan(w.remaining(at: 1.016), 0.04)
        XCTAssertGreaterThanOrEqual(w.remaining(at: 1.016), 0.017)
        XCTAssertFalse(try w.skipped(start: 1.04, now: 1.042))
        XCTAssertEqual(w.remaining(at: 1.042), 0.123, accuracy: 0.0001)
    }

    func testControlPrefixDoesNotSpendTheIdleWakeBeforeItsArrow() throws {
        for control in [17, 0x11d, 0x19d] {
            var w = MacFrameWindow(pipelineVideo: true, pcTiles: true, cadence: .smooth)
            try w.sent(start: 0, now: 0, bytes: 1000, delta: false)
            _ = w.written(1)
            _ = try w.acknowledge(1, at: 0.012)
            _ = try w.skipped(start: 1, now: 1.001)
            XCTAssertTrue(w.idleWait)
            XCTAssertFalse(w.noteInput(.key(control, true), at: 1.060))
            XCTAssertTrue(w.idleWait)
            XCTAssertFalse(w.expectsMotion(at: 1.060))
            var released = w, changed = w, ordinary = w
            XCTAssertTrue(released.noteInput(.key(control, false), at: 1.061))
            XCTAssertTrue(changed.noteDisplayChange(at: 1.061))
            XCTAssertTrue(ordinary.noteInput(.key(67, true), at: 1.061))
            XCTAssertTrue(w.noteInput(.key(0x1cd, true), at: 1.061, animated: true))
            XCTAssertEqual(w.remaining(at: 1.061), 0)
            XCTAssertTrue(w.expectsMotion(at: 1.061))
            XCTAssertEqual(w.sequence, 1)
        }
    }

    func testAnimatedInputRequiresClearAcknowledgedWindowAndExpiresWithoutReplay() throws {
        var w = MacFrameWindow(pipelineVideo: true, pcTiles: true, cadence: .smooth)
        try w.sent(start: 0, now: 0, bytes: 1000, delta: false)
        _ = w.written(1)
        _ = try w.acknowledge(1, at: 0.012)
        w.noteInput(.key(37, true), at: 1, animated: true)
        w.noteInput(.key(37, false), at: 1.005)
        w.noteInput(.key(17, false), at: 1.007)
        XCTAssertFalse(w.expectsMotion(at: 0.98))
        XCTAssertTrue(w.expectsMotion(at: 1.018))
        XCTAssertFalse(w.expectsMotion(at: 1.21))
        w.noteInput(.move(200, 400), at: 2, animated: true)
        XCTAssertTrue(w.expectsMotion(at: 2.02))
        w.noteInput(.text("abc"), at: 2.03)
        XCTAssertFalse(w.expectsMotion(at: 2.04))
        w.noteInput(.scroll(1, 0), at: 3)
        XCTAssertFalse(w.expectsMotion(at: 3.01))
        w.noteInput(.scroll(0, 1), at: 3.03)
        XCTAssertTrue(w.expectsMotion(at: 3.04))
        w.cancelScroll()
        XCTAssertFalse(w.expectsMotion(at: 3.05))
        w.noteInput(.scroll(0, 1), at: 4, primary: false)
        w.noteInput(.scroll(0, 1), at: 4.02, primary: false)
        XCTAssertFalse(w.expectsMotion(at: 4.03))
        for i in 0...8 {
            w.noteInput(.scroll(1, 0), at: 4.2 + Double(i) * 0.003)
        }
        XCTAssertTrue(w.expectsMotion(at: 4.23), "Sub-tick trackpad samples form one continuous gesture")
        w.cancelScroll()
        try w.sent(start: 5, now: 5, bytes: 51_200, delta: false)
        _ = w.written(2)
        let debt = w.remaining(at: 5.01)
        w.noteInput(.key(39, true), at: 5.01, animated: true)
        XCTAssertEqual(w.remaining(at: 5.01), debt)
        XCTAssertFalse(w.expectsMotion(at: 5.011))
        _ = try w.acknowledge(2, at: 5.012)
        XCTAssertFalse(w.expectsMotion(at: 5.014))
        XCTAssertTrue(w.expectsMotion(at: 5.11))
        XCTAssertTrue(w.changeBudget(.kbps4096, at: 5.12))
        XCTAssertFalse(w.expectsMotion(at: 5.13))
    }

    private func paidMotionWindow(rate: Int = 4096, cadence: MacStreamCadence = .smooth,
                                  pcTiles: Bool = true, ack: Double = 0.010) throws -> MacFrameWindow {
        var w = MacFrameWindow(rateKbps: rate, pipelineVideo: true, pcTiles: pcTiles, cadence: cadence)
        try w.sent(start: 0, now: 0, bytes: 1000, delta: false)
        _ = w.written(1)
        _ = try w.acknowledge(1, at: ack)
        return w
    }

    func testFirstMotionPreparationRequiresAnIdleIntervalOnAFastPaidDesktop() throws {
        var window = try paidMotionWindow()
        XCTAssertFalse(window.canPrepareFirstMotion(at: 1))
        _ = try window.skipped(start: 0.02, now: 0.021)
        XCTAssertFalse(window.canPrepareFirstMotion(at: 0.120))
        _ = try window.skipped(start: 0.145, now: 0.146)
        XCTAssertTrue(window.canPrepareFirstMotion(at: 0.146))
        window.noteInput(.scroll(120, 0), at: 0.175)
        XCTAssertFalse(window.canPrepareFirstMotion(at: 0.176))
        for initial in try [paidMotionWindow(ack: 0.060), paidMotionWindow(rate: 2048),
                            paidMotionWindow(pcTiles: false), paidMotionWindow(cadence: .standard)] {
            var limited = initial
            _ = try limited.skipped(start: 0.2, now: 0.201)
            XCTAssertFalse(limited.canPrepareFirstMotion(at: 0.201))
        }
    }

    func testFirstAnimatedRefreshPaysDuringRealCaptureWithoutBankingIdleTime() throws {
        let period = 1.0 / 60, firstBytes = 12855
        let charge = Double(firstBytes) / 512_000
        // Measured startup after a confirmed shortcut on a 1080p desktop.
        for start in [1.0, 200.0] {
            var w = try paidMotionWindow()
            w.noteInput(.key(0x1cd, true), at: start - 0.001, animated: true)
            let finished = start + 0.02339
            try w.sent(start: start, now: finished, bytes: firstBytes, delta: false, video: true)
            XCTAssertTrue(w.written(2))
            _ = try w.acknowledge(2, at: finished + 0.001)
            let due = finished + w.remaining(at: finished)
            XCTAssertLessThan(due, start + 0.027)
            XCTAssertGreaterThanOrEqual(due + 1e-9, finished + period / 8)
            XCTAssertGreaterThanOrEqual(due + 1e-9, start + charge)
            XCTAssertFalse(w.changeBudget(.kbps512, at: start + charge - 0.0001))
            // A second expensive frame must pay its entire charge on top of the first.
            try w.sent(start: due, now: due + 0.02339, bytes: firstBytes, delta: false, video: true)
            XCTAssertEqual(w.remaining(at: due), charge, accuracy: 0.000001)
        }
    }

    func testFirstMotionOverlapDoesNotApplyToSlowLegacyOrUnpromptedFrames() throws {
        for (rate, tiles, ack, hint, bytes, work) in [
            (4096, true, 0.010, false, 12855, 0.023), (2048, true, 0.010, true, 6430, 0.023),
            (4096, false, 0.010, true, 12855, 0.023), (4096, true, 0.055, true, 12855, 0.023),
            (4096, true, 0.010, true, 25000, 0.023), (4096, true, 0.010, true, 12855, 0.110)
        ] {
            var w = try paidMotionWindow(rate: rate, pcTiles: tiles, ack: ack)
            if hint { w.noteInput(.key(0x1cd, true), at: 0.999, animated: true) }
            try w.sent(start: 1, now: 1 + work, bytes: bytes, delta: false, video: true)
            XCTAssertEqual(w.remaining(at: 1), work - 1.0 / 60 + Double(bytes) / Double(rate * 125),
                           accuracy: 0.000001)
        }
    }

    func testHighRoundTripMayChooseACompactVideoStartButCannotAccelerateSamplingOrSpendUnpaidBytes() throws {
        for delay in [0.040, 0.180, 0.800] {
            for scrolling in [false, true] {
                var w = try paidMotionWindow(ack: delay)
                _ = try w.skipped(start: 1, now: 1.001)
                if scrolling {
                    w.noteInput(.scroll(120, 0), at: 1.02)
                    XCTAssertFalse(w.expectsMotion(at: 1.021))
                    w.noteInput(.scroll(-120, 0), at: 1.06)
                } else {
                    w.noteInput(.key(0x1cd, true), at: 1.06, animated: true)
                }
                XCTAssertTrue(w.expectsMotion(at: 1.061))
                XCTAssertFalse(w.expectsMotion(at: 1.211))
                var stale = w
                _ = try stale.skipped(start: 1.061, now: 1.062)
                XCTAssertFalse(stale.waitingForMotionSurface)
                try w.sent(start: 1.061, now: 1.084, bytes: 12855, delta: false, video: true)
                let cost = 0.023 - 1.0 / 60 + 12855.0 / 512000
                XCTAssertEqual(w.remaining(at: 1.061), max(cost, delay / 6), accuracy: 0.000001)
                _ = w.written(2)
                XCTAssertFalse(w.expectsMotion(at: 1.10), "The in-flight frame still owns the window")
                _ = try w.acknowledge(2, at: 1.084 + delay)
                XCTAssertFalse(w.expectsMotion(at: 1.211 + delay))
            }
        }
    }

    func testFreshSurfaceAfterStaleWheelOrSpaceSampleSpendsOnePaidSlot() throws {
        let period = 1.0 / 60
        for animation in [false, true] {
            for millisecond in 1...16 {
                var w = try paidMotionWindow()
                let input: PCInput = animation ? .key(0x1cd, true) : .scrollAt(x: 40, y: 50, vertical: -5, horizontal: 0)
                w.noteInput(input, at: 0.999, animated: animation)
                _ = try w.skipped(start: 1, now: 1.0005)
                let arrival = 1 + Double(millisecond) / 1000
                XCTAssertEqual(w.remaining(at: 1), period, accuracy: 0.000001)
                XCTAssertTrue(w.noteDisplayChange(at: arrival, surface: true, waitingForPace: true))
                XCTAssertEqual(w.remaining(at: arrival), 0)
                XCTAssertFalse(w.noteDisplayChange(at: arrival, surface: true, waitingForPace: true))
                XCTAssertEqual(w.sequence, 1)
                try w.sent(start: arrival, now: arrival + 0.0005, bytes: 1024, delta: true)
                XCTAssertEqual(w.remaining(at: arrival), period, accuracy: 0.000001)
                XCTAssertEqual(w.pendingBytes, 1024)
            }
        }
    }

    func testSurfaceOfferedWhileComparingAStaleWheelSampleIsNotLost() throws {
        var w = try paidMotionWindow()
        w.noteInput(.scroll(3, 0), at: 1)
        XCTAssertFalse(w.noteDisplayChange(at: 1.004, surface: true))
        _ = try w.skipped(start: 1.001, now: 1.006)
        XCTAssertEqual(w.remaining(at: 1.006), 0)
        _ = try w.skipped(start: 1.006, now: 1.007)
        XCTAssertFalse(w.noteDisplayChange(at: 1.010, surface: true, waitingForPace: true))
        XCTAssertGreaterThan(w.remaining(at: 1.010), 0)
    }

    func testFreshMotionOfferDoesNotAdvanceOtherWaits() throws {
        for scenario in ["legacy", "standard", "slow", "limited", "ordinary", "secondary", "cancelled",
                         "unpaid", "pending", "dropped", "notSurface", "noTimer", "late"] {
            var w = try paidMotionWindow(rate: scenario == "limited" ? 2048 : 4096,
                                         cadence: scenario == "standard" ? .standard : .smooth,
                                         pcTiles: scenario != "legacy", ack: scenario == "slow" ? 0.05 : 0.01)
            if scenario == "unpaid" || scenario == "pending" {
                let start = scenario == "pending" ? 0.95 : 0.98
                try w.sent(start: start, now: start + 0.001, bytes: 15000, delta: true)
                _ = w.written(2)
                if scenario == "unpaid" { _ = try w.acknowledge(2, at: 0.995) }
            }
            w.noteInput(scenario == "ordinary" ? .move(10, 10) : .scroll(-2, 0), at: 1,
                        primary: scenario != "secondary")
            // A normal repaint can shorten an idle wait. Compare the active fallback timer here.
            if scenario == "ordinary" { w.noteDisplayChange(at: 1.0015) }
            _ = try w.skipped(start: 1.001, now: 1.002, videoDropped: scenario == "dropped")
            if scenario == "cancelled" { w.cancelScroll() }
            let now = scenario == "late" ? 1.030 : 1.005
            let before = w.remaining(at: now)
            XCTAssertFalse(w.noteDisplayChange(at: now, surface: scenario != "notSurface",
                                               waitingForPace: scenario != "noTimer"), scenario)
            XCTAssertEqual(w.remaining(at: now), before, accuracy: 0.000001, scenario)
        }
    }

    func testWheelBurstSurvivesThreeOldSurfacesWithoutCreatingFrameCredit() throws {
        let tick = 1.0 / 60
        for (rate, ack, second, cancel) in [(4096, 0.010, true, false), (4096, 0.010, false, false),
                                           (4096, 0.010, true, true), (4096, 0.060, true, false),
                                           (512, 0.010, true, false)] {
            var w = MacFrameWindow(rateKbps: rate, pipelineVideo: true, pcTiles: true, cadence: .smooth)
            try w.sent(start: 0, now: 0, bytes: 1000, delta: false)
            _ = w.written(1)
            _ = try w.acknowledge(1, at: ack)
            if second { w.noteInput(.scrollAt(x: 24, y: 32, vertical: 120, horizontal: 0), at: 0.96) }
            w.noteInput(.scroll(-120, 0), at: 1.0)
            if cancel { w.cancelScroll() }
            let active = second && !cancel && rate == 4096 && ack < 2 * tick
            _ = try w.skipped(start: 1.002, now: 1.003)
            for i in 1...2 {
                let time = 1.002 + Double(i) * tick
                _ = try w.skipped(start: time, now: time + 0.001)
                XCTAssertEqual(w.idleWait, !active)
                XCTAssertEqual(w.remaining(at: time), active ? tick : 0.125, accuracy: 0.000001)
                if !active { break }
            }
            if active {
                _ = try w.skipped(start: 1.052, now: 1.053)
                XCTAssertTrue(w.idleWait, "No continued polling without new input")
            }
            XCTAssertEqual(w.sequence, 1)
            XCTAssertEqual(w.pendingBytes, 0)
        }
    }

    func testScrollWakeSurvivesAStaleImageAtBothRatesWithoutPollingAfterLift() throws {
        for cadence in [MacStreamCadence.standard, .smooth] {
            let tick = 1.0 / Double(cadence.rawValue)
            for wheel: PCInput in [.scroll(5, 0), .scrollAt(x: 20, y: 30, vertical: 0, horizontal: -2)] {
                var w = MacFrameWindow(rateKbps: 4096, pipelineVideo: true, cadence: cadence)
                try w.sent(start: 1, now: 1, bytes: 800, delta: false)
                _ = w.written(1)
                _ = try w.acknowledge(1, at: 1.01)
                _ = try w.skipped(start: 3, now: 3.001)
                let old = w.remaining(at: 3.005)
                XCTAssertTrue(w.noteInput(wheel, at: 3.005))
                let after = w.remaining(at: 3.005)
                XCTAssertEqual(after, tick - 0.005, accuracy: 0.00001)
                XCTAssertFalse(w.noteInput(wheel, at: 3.006))
                XCTAssertEqual(w.remaining(at: 3.006), tick - 0.006, accuracy: 0.00001)
                _ = try w.skipped(start: 3 + tick, now: 3 + tick + 0.001)
                XCTAssertEqual(w.remaining(at: 3 + tick), tick, accuracy: 0.00001)
                XCTAssertFalse(w.idleWait)
                _ = try w.skipped(start: 3 + 3 * tick, now: 3 + 3 * tick + 0.001)
                XCTAssertTrue(w.idleWait)
                XCTAssertEqual(w.remaining(at: 3 + 3 * tick), 0.125, accuracy: 0.00001)
                XCTAssertEqual(w.sequence, 1)
                XCTAssertEqual(w.pendingBytes, 0)
                print("wheel-idle rate=\(cadence.rawValue)Hz was_ms=\(old * 1000) wait_ms=\(after * 1000)")
            }
        }
    }

    func testOnlyAnAcknowledgedQuietScrollCanAskForEarlierTextRepair() throws {
        var w = try opened()
        XCTAssertFalse(w.canRepairAfterScroll(at: 1, lastInput: nil))
        _ = w.noteInput(.scroll(40, 0), at: 1)
        XCTAssertFalse(w.canRepairAfterScroll(at: 1.249, lastInput: 1))
        XCTAssertTrue(w.canRepairAfterScroll(at: 1.25, lastInput: 1))
        XCTAssertFalse(w.canRepairAfterScroll(at: 1.26, lastInput: 1.1))
        XCTAssertFalse(w.canRepairAfterScroll(at: 3, lastInput: 1))
        try w.sent(start: 1.3, now: 1.3, bytes: 800, delta: true)
        _ = w.written(2)
        XCTAssertFalse(w.canRepairAfterScroll(at: 1.4, lastInput: 1))
        _ = try w.acknowledge(2, at: 1.42)
        XCTAssertFalse(w.canRepairAfterScroll(at: 1.45, lastInput: 1), "Slow presentation must keep normal repair timing")
        var weak = try opened(rate: 512)
        _ = weak.noteInput(.scroll(-1, 0), at: 1)
        XCTAssertFalse(weak.canRepairAfterScroll(at: 1.25, lastInput: 1))
    }

    func testReplacedSourceCannotInheritWheelWakeOrRepair() throws {
        var w = try opened()
        _ = w.noteInput(.scrollAt(x: 10, y: 10, vertical: 20, horizontal: 0), at: 2)
        XCTAssertTrue(w.canRepairAfterScroll(at: 2.25, lastInput: 2))
        w.cancelScroll()
        XCTAssertFalse(w.canRepairAfterScroll(at: 2.25, lastInput: 2))
    }

    func testWheelArrivingDuringCaptureDoesNotWaitForIdleOrBypassUnpaidTraffic() throws {
        var w = try opened()
        XCTAssertFalse(w.noteInput(.scroll(1, 0), at: 1.011))
        _ = try w.skipped(start: 1, now: 1.012)
        XCTAssertEqual(w.remaining(at: 1), 1.0 / 30, accuracy: 0.00001)
        try w.sent(start: 1.1, now: 1.1, bytes: 128_000, delta: false)
        _ = w.written(2)
        _ = try w.acknowledge(2, at: 1.12)
        let cost = w.remaining(at: 1.13)
        XCTAssertGreaterThan(cost, 0.21)
        XCTAssertFalse(w.noteInput(.scroll(-5, 0), at: 1.13))
        XCTAssertEqual(w.remaining(at: 1.13), cost, accuracy: 0.00001)
        _ = try w.skipped(start: 2, now: 2.001)
        XCTAssertFalse(w.noteInput(.scroll(0, 0), at: 2.005))
        XCTAssertEqual(w.remaining(at: 2.005), 0.12, accuracy: 0.00001)
    }

    func testIdleInputShortensOneWaitWithoutExtraCreditOrMotionPolling() throws {
        var w = try opened(rate: 256)
        XCTAssertFalse(try w.skipped(start: 1, now: 1.003))
        XCTAssertFalse(w.noteInput(.move(5, 5), at: 1.005))
        XCTAssertFalse(w.noteInput(.scroll(-120, 0), at: 1.006))
        XCTAssertEqual(w.remaining(at: 1.006), 0.119, accuracy: 0.0001)
        XCTAssertTrue(w.noteInput(.key(65, true), at: 1.007))
        let wait = w.remaining(at: 1)
        XCTAssertGreaterThanOrEqual(wait, 1 / Double(MacFrameWindow.fpsLimit) - 0.00001)
        XCTAssertLessThan(wait, 0.05)
        XCTAssertFalse(w.noteInput(.key(65, false), at: 1.01))
        XCTAssertEqual(w.remaining(at: 1), wait)
        XCTAssertFalse(try w.skipped(start: 1.04, now: 1.043))
        XCTAssertFalse(w.noteInput(.text("Held"), at: 1.05), "At most one early idle check per 125 ms")
        XCTAssertFalse(try w.skipped(start: 1.17, now: 1.172))
        XCTAssertTrue(w.noteInput(.button(3, false), at: 1.23))
        XCTAssertEqual(w.remaining(at: 1.23), 0.02, accuracy: 0.0001)
        try w.sent(start: 1.25, now: 1.25, bytes: 32_000, delta: false)
        XCTAssertFalse(w.noteInput(.text("Wait"), at: 1.27))
        XCTAssertEqual(w.remaining(at: 1.27), 0.98, accuracy: 0.0001)
    }

    func testEditTriggerCoalescingRetriesAndScrollCancellation() throws {
        var w = try opened(rate: 256)
        try w.sent(start: 1, now: 1, bytes: 48_000, delta: false)
        XCTAssertFalse(w.written(2))
        _ = try w.acknowledge(2, at: 1.01)
        w.noteInput(.move(3, 5), at: 1.1)
        w.noteInput(.relative(1, 2), at: 1.11)
        XCTAssertNil(w.beginEdit(at: 1.2))
        w.noteInput(.text("编辑"), at: 1.21)
        w.noteInput(.scrollAt(x: 3, y: 5, vertical: 120, horizontal: 0), at: 1.22)
        XCTAssertNil(w.beginEdit(at: 1.3))
        w.noteInput(.button(1, true), at: 1.31)
        XCTAssertNil(w.beginEdit(at: 1.33))
        w.noteInput(.button(1, false), at: 1.36)
        XCTAssertEqual(w.beginEdit(at: 1.37), 3200)
        w.cursorUnchanged(at: 1.38)
        XCTAssertNil(w.beginEdit(at: 1.47))
        XCTAssertEqual(w.beginEdit(at: 1.51), 3200)
        w.cursorUnchanged(at: 1.52)
        XCTAssertNil(w.beginEdit(at: 1.7), "Only retry once on identical pixels")
        w.noteInput(.key(65, true), at: 1.71)
        XCTAssertEqual(w.beginEdit(at: 1.8), 3200)
        w.cursorUnchanged(at: 1.81)
        w.noteInput(.text("B"), at: 1.9)
        XCTAssertNil(w.beginEdit(at: 2.1), "Continuous input must not fund more than three captures")
        try w.sent(start: 3, now: 3, bytes: 12_800, delta: false)
        XCTAssertFalse(w.written(3))
        _ = try w.acknowledge(3, at: 3.01)
        XCTAssertNil(w.beginEdit(at: 3.06))
        w.noteInput(.click(6, 2, 1, true), at: 3.07)
        XCTAssertEqual(w.beginEdit(at: 3.12), 1600)
        w.deferLargeEdit()
        w.cursorUnchanged(at: 3.13)
        XCTAssertNil(w.beginEdit(at: 3.26), "Do not retry an unaffordable change")
        try w.sent(start: 4, now: 4, bytes: 4800, delta: false)
        XCTAssertFalse(w.written(4))
        _ = try w.acknowledge(4, at: 4.01)
        w.noteInput(.text("C"), at: 4.02)
        XCTAssertNil(w.beginEdit(at: 4.07))
        XCTAssertEqual(w.cursorDelay(at: 4.07), 0)
    }

    func testPresentedVideoDoesNotNeedFifteenExtraHeartbeatsPerSecond() throws {
        func trace(split: Bool = true, video: Bool = true, cadence: MacStreamCadence = .smooth) throws -> [Double] {
            var w = MacFrameWindow(rateKbps: 4096, sequence: .max - 7, pipelineVideo: split,
                                   pcTiles: split, cadence: cadence)
            var pings: [Double] = []
            for i in 0..<960 {
                let now = Double(i) / Double(cadence.rawValue)
                try w.sent(start: now, now: now, bytes: 1024, delta: !video, video: video)
                if w.mediaPing(at: now) { pings.append(now) }
                _ = w.written(w.sequence)
                _ = try w.acknowledge(w.sequence, at: now + 0.010)
            }
            XCTAssertFalse(w.idlePong(), "A regular media pong cannot reset the idle deadline")
            let final = 959.0 / Double(cadence.rawValue)
            XCTAssertFalse(w.idlePing(at: final + 2.99))
            XCTAssertTrue(w.idlePing(at: final + 3.02))
            XCTAssertTrue(w.idlePong())
            return pings
        }
        let smooth = try trace()
        XCTAssertEqual(smooth.count, 6)
        XCTAssertEqual(try XCTUnwrap(smooth.first), 0.05, accuracy: 1e-6)
        XCTAssertTrue(zip(smooth, smooth.dropFirst()).allSatisfy { (3...3.07).contains($1 - $0) })
        XCTAssertEqual(try trace(split: false).count, 240)
        XCTAssertEqual(try trace(video: false).count, 240)
        XCTAssertEqual(try trace(cadence: .standard).count, 240)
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
            let tickMS = (1000 + MacFrameWindow.fpsLimit - 1) / MacFrameWindow.fpsLimit
            XCTAssertEqual(old.sent.count, (9999 / max(tickMS, delay)) + 1)
            for measured in [current, grouped] {
                XCTAssertGreaterThanOrEqual(measured.sent[1], delay)
                XCTAssertGreaterThanOrEqual(measured.recovered, 70)
                XCTAssertLessThanOrEqual(measured.steadyGap, max(tickMS, delay / 4))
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
