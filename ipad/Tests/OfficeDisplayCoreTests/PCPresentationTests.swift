import CoreGraphics
import XCTest
@testable import OfficeDisplayCore

final class PCPresentationTests: XCTestCase {
    func testSeparateCursorFromPictureEvenWhenTheyShareAnAcknowledgement() throws {
        var p = PCPresentation()
        try p.decoded(.max, at: 1, includesPixels: true)
        try p.decoded(0, at: 1.01, includesPixels: false)
        // The pointer frame inherits the previous, not-yet-delivered pixel update.
        XCTAssertTrue(p.accept(0, at: 1.04))
        XCTAssertEqual(p.stats.cursorOnly, 0)
        try p.decoded(1, at: 2, includesPixels: false)
        try p.decoded(2, at: 2.01, includesPixels: false)
        try p.decoded(3, at: 2.02, includesPixels: true)
        XCTAssertTrue(p.accept(2, at: 2.03))
        XCTAssertFalse(p.accept(2, at: 2.04))
        XCTAssertEqual([p.stats.cursorOnly, p.stats.accepted, p.stats.coalesced], [1, 2, 2])
        p.invalidate()
        try p.decoded(4, at: 3, includesPixels: false)
        XCTAssertTrue(p.accept(4, at: 3.01))
        XCTAssertEqual([p.stats.cursorOnly, p.stats.accepted, p.stats.discarded], [2, 3, 1])
    }

    func testOnlyOneQueueCanHoldTheNextVideoPicture() throws {
        var p = PCPresentation()
        let slot = 1.033
        try p.decoded(.max, at: 1)
        // The session produced another immediate picture before the first
        // UI callback's cumulative ACK made it back onto the session queue.
        try p.decoded(0, at: 1.001)
        XCTAssertTrue(p.accept(.max, at: 1.002))
        XCTAssertNil(p.conversionDeadline(slot, replacingDeferred: false))
        // If the UI already owns picture 0, picture 1 must replace it there.
        // Holding picture 1 in the decoder would make two queues wake together.
        try p.decoded(1, at: 1.017)
        XCTAssertNil(p.conversionDeadline(slot, replacingDeferred: false))
        XCTAssertTrue(p.accept(1, at: slot))
        XCTAssertEqual(p.stats.coalesced, 1)
        XCTAssertEqual(p.conversionDeadline(1.066, replacingDeferred: false), 1.066)
        try p.decoded(2, at: 1.041)
        XCTAssertEqual(p.conversionDeadline(1.066, replacingDeferred: true), 1.066)
        try p.decoded(3, at: 1.06)
        XCTAssertNil(p.conversionDeadline(nil, replacingDeferred: true))
        // The timer has published picture 3, but the UI hasn't accepted it.
        XCTAssertNil(p.conversionDeadline(1.066, replacingDeferred: false))
        XCTAssertTrue(p.accept(3, at: 1.067))
        XCTAssertEqual(p.stats.coalesced, 2)
        XCTAssertEqual(p.stats.pending, 0)
    }

    func testPartialCumulativeAcceptanceAndResizeAcrossSequenceWrap() throws {
        var p = PCPresentation()
        for (i, n) in [UInt32.max - 1, .max, 0, 1].enumerated() {
            try p.decoded(n, at: Double(i) / 4)
        }
        XCTAssertFalse(p.accept(2, at: 1))
        XCTAssertTrue(p.accept(.max, at: 1))
        XCTAssertEqual(p.stats.waitMS, 750)
        XCTAssertEqual([p.stats.accepted, p.stats.coalesced, p.stats.pending, p.stats.peak], [1, 1, 2, 4])
        XCTAssertFalse(p.accept(.max, at: 2))
        XCTAssertFalse(p.accept(.max - 1, at: 2))
        XCTAssertEqual(p.stats.waitMS, 750)
        p.invalidate()
        p.invalidate()
        XCTAssertNil(p.stats.waitMS)
        XCTAssertFalse(p.accept(0, at: 3))
        XCTAssertFalse(p.accept(1, at: 3))
        try p.decoded(2, at: 3)
        XCTAssertTrue(p.accept(2, at: 3.125))
        XCTAssertEqual(p.stats.waitMS, 125)
        XCTAssertEqual([p.stats.accepted, p.stats.coalesced, p.stats.discarded, p.stats.pending], [2, 1, 2, 0])
    }

    func testPendingMetadataBoundDoesNotSilentlyConfirmFrames() throws {
        var p = PCPresentation()
        for n in 1...128 { try p.decoded(UInt32(n), at: Double(n)) }
        XCTAssertThrowsError(try p.decoded(129, at: 129))
        XCTAssertEqual([p.stats.accepted, p.stats.pending, p.stats.peak], [0, 128, 128])
        XCTAssertFalse(p.accept(129, at: 130))
        XCTAssertTrue(p.accept(128, at: 130))
        XCTAssertEqual([p.stats.accepted, p.stats.coalesced, p.stats.pending], [1, 127, 0])
        try p.decoded(129, at: 131)
        XCTAssertTrue(p.accept(129, at: 132))
        XCTAssertEqual(p.stats.peak, 128)
    }

    func testScheduledDeliveryReadsLatestFrameAndStatsOnlyAtDrainTime() throws {
        let b = PCDisplayBuffer()
        let image = try XCTUnwrap(CGContext(data: nil, width: 8, height: 8, bitsPerComponent: 8,
            bytesPerRow: 32, space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)?.makeImage())
        func frame(_ n: UInt32) -> PCEvent {
            .frame(PCFrame(sequence: n, image: image, x: Int(n % 8), y: 0, visible: true))
        }
        XCTAssertTrue(b.offer(frame(1)))
        for n in 2...4096 {
            XCTAssertFalse(b.offer(frame(UInt32(n))))
            var metrics = PCMetrics()
            metrics.frames = n
            XCTAssertFalse(b.offer(.metrics(metrics)))
        }
        let latest = try XCTUnwrap(b.take())
        XCTAssertEqual(latest.frame?.sequence, 4096)
        XCTAssertEqual(latest.metrics?.frames, 4096)
        XCTAssertFalse(latest.invalidated)
        XCTAssertNil(b.take())

        XCTAssertTrue(b.offer(frame(4097)))
        XCTAssertFalse(b.offer(.metrics(PCMetrics())))
        XCTAssertFalse(b.offer(.displayPending))
        let reset = try XCTUnwrap(b.take())
        XCTAssertTrue(reset.invalidated)
        XCTAssertNil(reset.frame)
        XCTAssertNil(reset.metrics)
        XCTAssertTrue(b.offer(.displayPending))
        XCTAssertFalse(b.offer(frame(4098)))
        let fresh = try XCTUnwrap(b.take())
        XCTAssertTrue(fresh.invalidated)
        XCTAssertEqual(fresh.frame?.sequence, 4098)

        XCTAssertTrue(b.offer(frame(4099)))
        b.suspend(true)
        XCTAssertNil(b.take())
        XCTAssertFalse(b.offer(frame(4100)))
        XCTAssertFalse(b.offer(.metrics(PCMetrics())))
        XCTAssertFalse(b.offer(.displayPending))
        b.suspend(false)
        XCTAssertNil(b.take())
        XCTAssertTrue(b.offer(frame(4101)))
        XCTAssertEqual(b.take()?.frame?.sequence, 4101)
        XCTAssertTrue(b.offer(frame(4102)))
        b.close()
        b.suspend(false)
        XCTAssertFalse(b.offer(frame(4103)))
        XCTAssertFalse(b.offer(.metrics(PCMetrics())))
        XCTAssertNil(b.take())
        let retry = PCDisplayBuffer()
        XCTAssertTrue(retry.offer(frame(1)))
        XCTAssertEqual(retry.take()?.frame?.sequence, 1)
    }
}
