import XCTest
@testable import OfficeDisplayCore

final class PCSessionRateTests: XCTestCase {
    func testVideoCostsUseSuccessfulPicturesOnlyAndStayWithinOneRateSample() throws {
        var meter = PCSessionRateMeter()
        var metrics = PCMetrics()
        meter.recordVideo(.init(decode: 0.30, conversion: 0.60))
        XCTAssertTrue(meter.begin(metrics, accepted: 0, at: 10))
        metrics.frames += 6 // Four other packets were tiles or cursor updates.
        meter.recordVideo(.init(decode: 0.001, conversion: 0.00025))
        meter.recordVideo(.init(decode: 0.005, conversion: 0.00075))
        XCTAssertNil(meter.sample(metrics, accepted: 6, at: 10))
        let video = try XCTUnwrap(meter.sample(metrics, accepted: 6, at: 11.3)?.video)
        XCTAssertEqual(video.samples, 2)
        XCTAssertEqual(video.decodeMS, 3, accuracy: 0.000001)
        XCTAssertEqual(video.conversionMS, 0.5, accuracy: 0.000001)
        let idle = try XCTUnwrap(meter.sample(metrics, accepted: 6, at: 12.3))
        XCTAssertTrue(idle.isIdle)
        XCTAssertNil(idle.video)
        XCTAssertFalse(meter.active)
    }

    func testReplacedPicturesDoNotDiluteConversionTimeOrCarryAcrossResets() throws {
        var meter = PCSessionRateMeter()
        var metrics = PCMetrics()
        meter.avoidedVideoConversion()
        XCTAssertTrue(meter.begin(metrics, accepted: 0, at: 0))
        metrics.frames = 3
        meter.avoidedVideoConversion()
        meter.avoidedVideoConversion()
        meter.recordVideo(.init(decode: 0.002, conversion: 0.0006))
        let first = try XCTUnwrap(meter.sample(metrics, accepted: 1, at: 1))
        XCTAssertEqual(first.avoidedVideoConversions, 2)
        XCTAssertEqual(first.video?.samples, 1)
        XCTAssertEqual(try XCTUnwrap(first.video).conversionMS, 0.6, accuracy: 0.000001)
        meter.avoidedVideoConversion()
        meter.discardVideo()
        let second = try XCTUnwrap(meter.sample(metrics, accepted: 1, at: 2))
        XCTAssertEqual(second.avoidedVideoConversions, 0)
        XCTAssertNil(second.video)
    }

    func testDiscardedDisplayDoesNotCarryDecodeCostsToNewGeometry() throws {
        var meter = PCSessionRateMeter()
        var metrics = PCMetrics()
        XCTAssertTrue(meter.begin(metrics, accepted: 0, at: 0))
        meter.recordVideo(.init(decode: 0.25, conversion: 0.5))
        metrics.frames += 1
        meter.discardVideo()
        meter.recordVideo(.init(decode: 0.002, conversion: 0.0004))
        metrics.frames += 1
        let sample = try XCTUnwrap(meter.sample(metrics, accepted: 1, at: 1))
        let video = try XCTUnwrap(sample.video)
        XCTAssertEqual(sample.decodedFrames, 2)
        XCTAssertEqual(sample.acceptedFrames, 1)
        XCTAssertEqual(video.samples, 1)
        XCTAssertEqual(video.decodeMS, 2, accuracy: 0.000001)
        XCTAssertEqual(video.conversionMS, 0.4, accuracy: 0.000001)
    }

    func testPictureRateExcludesCursorOnlyCallbacksAcrossIntervals() throws {
        var meter = PCSessionRateMeter()
        let metrics = PCMetrics()
        XCTAssertTrue(meter.begin(metrics, accepted: 10, cursorOnly: 4, at: 0))
        let first = try XCTUnwrap(meter.sample(metrics, accepted: 20, cursorOnly: 10, at: 2))
        XCTAssertEqual(first.acceptedFPS, 5)
        XCTAssertEqual(first.pictureFPS, 2)
        XCTAssertEqual(first.cursorOnlyFrames, 6)
        let next = try XCTUnwrap(meter.sample(metrics, accepted: 21, cursorOnly: 11, at: 3))
        XCTAssertEqual(next.pictureFPS, 0)
        XCTAssertFalse(next.isIdle)
        let idle = try XCTUnwrap(meter.sample(metrics, accepted: 21, cursorOnly: 11, at: 4))
        XCTAssertTrue(idle.isIdle)
        XCTAssertEqual(idle.cursorOnlyFrames, 0)
    }

    func testActualElapsedTimeExcludesHandshakeAndSeparatesMediaAndCoalescedFrames() throws {
        var meter = PCSessionRateMeter(), m = PCMetrics()
        m.received = 512
        m.sent = 300
        XCTAssertTrue(meter.begin(m, accepted: 0, at: 4))
        m.received += 12000
        m.sent += 240
        m.mediaReceived = 11250
        m.frames = 5
        XCTAssertFalse(meter.begin(m, accepted: 1, at: 5))
        let first = try XCTUnwrap(meter.sample(m, accepted: 2, at: 5.25))
        XCTAssertEqual(first.interval, 1.25)
        XCTAssertEqual(first.receivedBytesPerSecond, 9600)
        XCTAssertEqual(first.sentBytesPerSecond, 192)
        XCTAssertEqual(first.mediaBytesPerSecond, 9000)
        XCTAssertEqual(first.decodedFPS, 4)
        XCTAssertEqual(first.acceptedFPS, 1.6)
        XCTAssertFalse(first.isIdle)
        XCTAssertTrue(meter.active)
        m.frames += 3
        m.received += 90
        m.mediaReceived += 90
        let burst = try XCTUnwrap(meter.sample(m, accepted: 2, at: 6.25))
        XCTAssertEqual(burst.decodedFPS, 3)
        XCTAssertEqual(burst.acceptedFPS, 0)
        XCTAssertEqual(burst.receivedBytes, 90)
        XCTAssertEqual(burst.sentBytes, 0)
        let late = try XCTUnwrap(meter.sample(m, accepted: 3, at: 7.25))
        XCTAssertEqual(late.acceptedFPS, 1)
        XCTAssertEqual(late.decodedFPS, 0)
        XCTAssertFalse(late.isIdle)
    }

    func testIdlePublishesOneZeroThenNextByteRestartsWithoutDilution() throws {
        var meter = PCSessionRateMeter(), m = PCMetrics()
        XCTAssertNil(meter.sample(m, accepted: 0, at: 0))
        XCTAssertTrue(meter.begin(m, accepted: 0, at: 0))
        XCTAssertTrue(try XCTUnwrap(meter.sample(m, accepted: 0, at: 1)).isIdle)
        XCTAssertFalse(meter.active)
        XCTAssertNil(meter.sample(m, accepted: 0, at: 20))
        XCTAssertTrue(meter.begin(m, accepted: 0, at: 210))
        m.sent += 231
        let controller = try XCTUnwrap(meter.sample(m, accepted: 0, at: 211))
        XCTAssertEqual(controller.sentBytesPerSecond, 231)
        XCTAssertEqual(controller.mediaBytesPerSecond, 0)
        XCTAssertFalse(controller.isIdle)
        XCTAssertTrue(try XCTUnwrap(meter.sample(m, accepted: 0, at: 212)).isIdle)
        XCTAssertFalse(meter.active)
    }

    func testInvalidIntervalDoesNotConsumeBytesOrPublishNonfiniteValues() throws {
        var meter = PCSessionRateMeter(), m = PCMetrics()
        XCTAssertTrue(meter.begin(m, accepted: 0, at: 1))
        m.received = 321
        XCTAssertNil(meter.sample(m, accepted: 0, at: 1))
        XCTAssertNil(meter.sample(m, accepted: 0, at: .nan))
        XCTAssertEqual(try XCTUnwrap(meter.sample(m, accepted: 0, at: 3)).receivedBytesPerSecond, 160.5)
    }
}
