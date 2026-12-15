import Foundation
import XCTest
@testable import OfficeDisplayCore

final class PCClientTimingTests: XCTestCase {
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
