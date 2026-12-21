import Foundation
import XCTest
@testable import OfficeDisplayCore

final class PCClientTimingTests: XCTestCase {
    func testLiveSignalUsesOnlyFreshPrimaryRTTAndNeverGuessesFromTraffic() {
        var timing = PCTransportTiming()
        XCTAssertEqual(timing.signalBars(at: 20), 0)
        for (ms, bars) in [(0.4, 4), (29.9, 4), (30, 3), (59, 3), (60, 2), (119, 2), (120, 1), (900, 1)] {
            timing.record(seconds: ms / 1000, input: false, at: 20)
            timing.record(seconds: 0.005, input: true, at: 21)
            XCTAssertEqual(timing.signalBars(at: 21), bars)
            XCTAssertEqual(timing.signalBars(at: 19), 0)
            XCTAssertEqual(timing.signalBars(at: 23), 0)
            XCTAssertNil(timing.livePrimaryMS(at: 23))
        }
        timing.idle()
        XCTAssertEqual(timing.signalBars(at: 21), 0)
        timing.record(seconds: 0.018, input: false, at: 28)
        XCTAssertEqual(timing.signalBars(at: 28), 4)
        timing.record(seconds: .nan, input: false, at: 29)
        XCTAssertEqual(timing.signalBars(at: 29), 0)
    }

    func testInvalidDesktopSampleClearsExpiryWithoutChangingInputRTT() {
        var timing = PCTransportTiming()
        timing.record(seconds: 0.024, input: true, at: 19)
        timing.record(seconds: 120, input: false, at: 20)
        XCTAssertEqual(timing.signalBars(at: 20), 1)
        timing.record(seconds: 120.000001, input: false, at: 21)
        XCTAssertEqual(timing.signalBars(at: 21), 0)
        XCTAssertNil(timing.primaryMS)
        XCTAssertNil(timing.primaryExpiry)
        XCTAssertEqual(timing.inputMS, 24)
        timing.record(seconds: 0.120, input: false, at: 22)
        XCTAssertEqual(timing.signalBars(at: 22), 1)
        XCTAssertEqual(timing.primaryExpiry, 25)
    }

    func testSkippedUIFrameIsTimedAtTheCumulativeAcceptanceIncludingWrap() throws {
        var value = PCInputFeedback()
        value.note(.click(41, 5, 1, false), at: 1)
        value.frame(.max - 2, began: 0.90, cursorOnly: false)
        value.frame(.max - 1, began: 1.01, cursorOnly: true)
        XCTAssertFalse(value.acknowledge(.max - 1, at: 1.03))
        value.frame(.max, began: 1.05, cursorOnly: false)
        value.note(.text("Sample"), at: 1.06)
        value.frame(0, began: 1.08, cursorOnly: false)
        value.frame(1, began: 1.09, cursorOnly: true)
        XCTAssertNil(value[.left])
        XCTAssertTrue(value.acknowledge(1, at: 1.11))
        XCTAssertEqual(try XCTUnwrap(value[.left]), 110, accuracy: 0.001)
        XCTAssertEqual(try XCTUnwrap(value[.typing]), 50, accuracy: 0.001)
        XCTAssertEqual(value.count, 2)
        XCTAssertFalse(value.acknowledge(1, at: 1.20))
    }

    func testControlTimingNeverBorrowsTheNextDesktopOrCountsASyntheticRelease() throws {
        var value = PCInputFeedback()
        value.note(.scroll(120, 0), at: 1)
        value.frame(2, began: 1.1, cursorOnly: false)
        value.note(.button(3, false), at: 1.2)
        value.discardPending()
        value.frame(3, began: 1.25, cursorOnly: false)
        XCTAssertFalse(value.acknowledge(3, at: 1.30))
        XCTAssertEqual(value.count, 0)
        value.note(.key(65, true), at: 1.40)
        value.note(.key(65, true), at: 1.41)
        value.note(.key(65, false), at: 1.42)
        value.frame(4, began: 1.43, cursorOnly: false)
        XCTAssertTrue(value.acknowledge(4, at: 1.50))
        XCTAssertEqual(try XCTUnwrap(value[.typing]), 90, accuracy: 0.001)
        XCTAssertNil(value[.scroll])
        XCTAssertNil(value[.right])
    }

    func testTransportRatePairsOnlyConcurrentReportsAndClearsOnIdle() throws {
        var sample = PCTransportTiming()
        let main = PCNetworkReport(rtt: 0.012, duration: 1.25, received: 860_000, sent: 125)
        let side = PCNetworkReport(rtt: 0.005, duration: 1.25, received: 15_000, sent: 2_375)
        let a = sample.begin(split: true)
        sample.add(side, input: true, interval: a)
        XCTAssertNil(sample.rates)
        sample.add(main, input: false, interval: a)
        let both = try XCTUnwrap(sample.rates)
        XCTAssertEqual(both.received, 700_000, accuracy: 0.01)
        XCTAssertEqual(both.sent, 2_000, accuracy: 0.01)
        XCTAssertEqual(sample.reports, 2)
        let b = sample.begin(split: false)
        sample.add(side, input: true, interval: a)
        sample.add(main, input: false, interval: b)
        XCTAssertEqual(try XCTUnwrap(sample.rates).received, 688_000, accuracy: 0.01)
        sample.idle()
        sample.add(main, input: false, interval: b)
        XCTAssertNil(sample.rates)
        for duration in [0.0, -1, 2.5, .nan, .infinity] {
            let next = sample.begin(split: true)
            sample.add(main, input: false, interval: next)
            sample.add(PCNetworkReport(rtt: 0, duration: duration, received: 10, sent: 0),
                       input: true, interval: next)
            XCTAssertNil(sample.rates)
        }
    }

    func testNetworkReportIsOptionalAndSeparateForDesktopAndInput() throws {
        var rtt = PCTransportTiming()
        XCTAssertNil(rtt.primaryMS)
        XCTAssertNil(rtt.inputMS)
        for missing in [0.0, -1, .nan, .infinity, Double.greatestFiniteMagnitude] {
            rtt.record(seconds: missing, input: false)
            XCTAssertNil(rtt.primaryMS)
        }
        rtt.record(seconds: 0.032, input: false)
        rtt.record(seconds: 0.004, input: true)
        XCTAssertEqual(try XCTUnwrap(rtt.primaryMS), 32, accuracy: 0.001)
        XCTAssertEqual(try XCTUnwrap(rtt.inputMS), 4, accuracy: 0.001)
        rtt.record(seconds: 0, input: true)
        XCTAssertNil(rtt.inputMS)
        XCTAssertNotNil(rtt.primaryMS)
        rtt.record(seconds: 0.0004, input: false)
        XCTAssertEqual(try XCTUnwrap(rtt.primaryMS), 0.4, accuracy: 0.001)
    }
}
