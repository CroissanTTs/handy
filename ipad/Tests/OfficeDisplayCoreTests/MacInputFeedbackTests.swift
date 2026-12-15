#if os(macOS)
import XCTest
@testable import OfficeDisplayCore

final class MacInputFeedbackTests: XCTestCase {
    func testCaptureMustBeginAfterReleaseAndContainPixels() throws {
        var value = MacInputFeedback()
        value.note(.click(2, 3, 3, true), at: 0.90)
        value.note(.click(2, 3, 3, false), at: 1.00)
        value.frame(1, began: 0.99, cursorOnly: false, repair: false)
        value.frame(2, began: 1.01, cursorOnly: true, repair: false)
        value.frame(3, began: 1.02, cursorOnly: false, repair: true)
        XCTAssertFalse(value.acknowledge(3, at: 1.03))
        XCTAssertNil(value[.right])
        value.frame(4, began: 1.04, cursorOnly: false, repair: false)
        XCTAssertNil(value[.right])
        XCTAssertTrue(value.acknowledge(4, at: 1.07))
        XCTAssertEqual(try XCTUnwrap(value[.right]), 70, accuracy: 0.001)
        XCTAssertEqual(value.count, 1)
        XCTAssertFalse(value.acknowledge(4, at: 1.10))
    }

    func testCumulativeAcksCoverOnlyEligibleInputsAcrossWraparound() throws {
        var value = MacInputFeedback()
        value.note(.button(1, false), at: 1.00)
        value.note(.text("Sample"), at: 1.01)
        value.note(.key(65, true), at: 1.02)
        value.frame(.max, began: 1.03, cursorOnly: false, repair: false)
        value.note(.scrollAt(x: 3, y: 2, vertical: 120, horizontal: 0), at: 1.04)
        value.frame(0, began: 1.05, cursorOnly: false, repair: false)
        XCTAssertFalse(value.acknowledge(.max - 1, at: 1.06))
        XCTAssertTrue(value.acknowledge(.max, at: 1.08))
        XCTAssertEqual(try XCTUnwrap(value[.left]), 80, accuracy: 0.001)
        XCTAssertEqual(try XCTUnwrap(value[.typing]), 60, accuracy: 0.001)
        XCTAssertNil(value[.scroll])
        value.note(.text("Another"), at: 1.09)
        value.frame(1, began: 1.10, cursorOnly: false, repair: false)
        XCTAssertFalse(value.acknowledge(1, at: 1.14), "Don't refresh the panel for every keystroke")
        XCTAssertEqual(try XCTUnwrap(value[.typing]), 50, accuracy: 0.001)
        XCTAssertEqual(try XCTUnwrap(value[.scroll]), 100, accuracy: 0.001)
        XCTAssertEqual(value.count, 4)
    }

    func testMotionModifiersAndUnrelatedLateOutputDoNotCreateSamples() {
        var value = MacInputFeedback()
        for input in [PCInput.click(0, 0, 1, true), .button(2, false), .relative(3, 5), .move(3, 6),
                      .key(0x12a, true), .key(65, false), .text(""), .scroll(0, 0)] {
            value.note(input, at: 1.0)
        }
        value.frame(1, began: 1.02, cursorOnly: false, repair: false)
        XCTAssertFalse(value.acknowledge(1, at: 1.05))
        value.note(.text("No change"), at: 2.00)
        value.frame(2, began: 8.00, cursorOnly: false, repair: false)
        XCTAssertFalse(value.acknowledge(2, at: 8.03))
        XCTAssertEqual(value.count, 0)
    }

    func testResetClearsPendingAndSentSamplesButNotCompletedOnes() throws {
        var value = MacInputFeedback()
        value.note(.scroll(-120, 0), at: 1)
        value.frame(1, began: 1.03, cursorOnly: false, repair: false)
        XCTAssertTrue(value.acknowledge(1, at: 1.05))
        value.note(.key(0x11e, true), at: 1.1)
        value.frame(2, began: 1.12, cursorOnly: false, repair: false)
        value.note(.button(3, false), at: 1.14)
        value.discardPending()
        value.frame(3, began: 1.18, cursorOnly: false, repair: false)
        XCTAssertFalse(value.acknowledge(3, at: 1.2))
        XCTAssertNil(value[.typing])
        XCTAssertNil(value[.right])
        XCTAssertEqual(try XCTUnwrap(value[.scroll]), 50, accuracy: 0.001)
        XCTAssertEqual(value.count, 1)
    }
}
#endif
