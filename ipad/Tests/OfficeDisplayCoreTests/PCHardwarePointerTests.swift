import XCTest
@testable import OfficeDisplayCore

final class PCHardwarePointerTests: XCTestCase {
    private let area = CGRect(x: 10, y: 20, width: 200, height: 200)
    private let point = CGPoint(x: 110, y: 120)
    private let outside = CGPoint(x: 110, y: 60)

    private func make(stretch: Bool = false) throws -> PCHardwarePointer {
        try XCTUnwrap(PCHardwarePointer(surface: .desktop(width: 400, height: 200, stretch: stretch), bounds: area))
    }

    func testHoverMapsOnlyVisiblePixelsAndCoalescesRepeats() throws {
        var mouse = try make()
        XCTAssertNil(PCHardwarePointer(surface: .trackpad, bounds: area))
        XCTAssertEqual(mouse.hover(at: outside), [])
        XCTAssertEqual(mouse.hover(at: point), [.move(200, 100)])
        XCTAssertEqual(mouse.hover(at: CGPoint(x: 110.4, y: 120)), [])
        mouse.leave()
        XCTAssertEqual(mouse.hover(at: point), [.move(200, 100)])
        XCTAssertEqual(mouse.hover(at: CGPoint(x: CGFloat.nan, y: 120)), [])
        var stretched = try make(stretch: true)
        XCTAssertEqual(stretched.hover(at: outside), [.move(200, 40)])
    }

    func testHardwareButtonGoesDownImmediatelyAndReleasesAtFinalPosition() throws {
        for (mask, button) in [(1, 1), (2, 3), (4, 2)] {
            var mouse = try make()
            XCTAssertEqual(mouse.press(mask: mask, at: point), [.click(200, 100, button, true)])
            XCTAssertEqual(mouse.hover(at: CGPoint(x: 115, y: 120)), [])
            XCTAssertEqual(mouse.drag(to: point), [])
            XCTAssertEqual(mouse.drag(to: CGPoint(x: 111, y: 121)), [.move(202, 102)])
            XCTAssertEqual(mouse.release(at: CGPoint(x: 112, y: 120)), [.click(204, 100, button, false)])
            XCTAssertEqual(mouse.release(at: point), [])
            XCTAssertEqual(mouse.cancel(), [])
        }
    }

    func testDragFeedbackIgnoresStationaryClicksOtherButtonsAndOutsideMotion() throws {
        for mask in [1, 2, 4] {
            var mouse = try make()
            _ = mouse.press(mask: mask, at: point)
            XCTAssertFalse(mouse.isDragging)
            _ = mouse.drag(to: point)
            XCTAssertFalse(mouse.isDragging)
            let next = CGPoint(x: 117, y: 121)
            _ = mouse.drag(to: next)
            XCTAssertEqual(mouse.isDragging, mask == 1)
            _ = mouse.drag(to: next)
            XCTAssertEqual(mouse.isDragging, mask == 1)
            _ = mouse.release(at: next)
            XCTAssertFalse(mouse.isDragging)
            _ = mouse.press(mask: mask, at: next)
            _ = mouse.drag(to: point)
            _ = mouse.drag(to: outside)
            XCTAssertFalse(mouse.isDragging)
            _ = mouse.press(mask: mask, at: next)
            _ = mouse.drag(to: point)
            _ = mouse.cancel()
            XCTAssertFalse(mouse.isDragging)
        }
    }

    func testContinuousScrollLocksToFirstPixelAndClearsFractionsBetweenGestures() throws {
        var mouse = try make()
        mouse.beginScroll(at: point, continuous: true)
        XCTAssertEqual(mouse.scroll(dx: 0, dy: 18), [])
        XCTAssertEqual(mouse.scroll(dx: 3, dy: 8), [.scrollAt(x: 200, y: 100, vertical: 120, horizontal: 0)])
        XCTAssertEqual(mouse.scroll(dx: 70, dy: 14), [])
        mouse.endScroll()
        XCTAssertEqual(mouse.scroll(dx: 0, dy: 100), [])
        mouse.beginScroll(at: point, continuous: true)
        XCTAssertEqual(mouse.scroll(dx: 0, dy: 10), [])
        XCTAssertEqual(mouse.scroll(dx: -49, dy: 1), [.scrollAt(x: 200, y: 100, vertical: 0, horizontal: 240)])
        XCTAssertEqual(mouse.cancel(), [])
        XCTAssertEqual(mouse.scroll(dx: 0, dy: 48), [])
    }

    func testFineTrackpadFlushesTheOriginalAnchorButDiscreteWheelsRemainNotched() throws {
        var mouse = try make()
        mouse.beginScroll(at: point, continuous: true, fineScrolling: true)
        XCTAssertEqual(mouse.scroll(dx: 0, dy: 2, at: 0),
                       [.scrollAt(x: 200, y: 100, vertical: 10, horizontal: 0)])
        XCTAssertEqual(mouse.scroll(dx: 3, dy: -1, at: 0.003), [])
        XCTAssertEqual(mouse.scroll(dx: 0, dy: 0, at: 0.005, ending: true),
                       [.scrollAt(x: 200, y: 100, vertical: -5, horizontal: 0)])
        mouse.endScroll()
        XCTAssertTrue(mouse.scroll(dx: 0, dy: 0, at: 0.02, ending: true).isEmpty)
        mouse.beginScroll(at: point, continuous: true, fineScrolling: true)
        XCTAssertEqual(mouse.scroll(dx: 3, dy: 0, at: 1),
                       [.scrollAt(x: 200, y: 100, vertical: 0, horizontal: -15)])
        XCTAssertTrue(mouse.scroll(dx: 2, dy: 0, at: 1.002).isEmpty)
        XCTAssertTrue(mouse.cancel().isEmpty)
        XCTAssertTrue(mouse.scroll(dx: 0, dy: 0, at: 1.005, ending: true).isEmpty)
        mouse.beginScroll(at: point, continuous: false, fineScrolling: true)
        XCTAssertEqual(mouse.scroll(dx: 0, dy: 1, at: 2),
                       [.scrollAt(x: 200, y: 100, vertical: 120, horizontal: 0)])
    }

    func testDiscreteWheelBoundsMagnitudeAndRejectsInvalidOrCompetingInput() throws {
        var mouse = try make()
        mouse.beginScroll(at: outside, continuous: false)
        XCTAssertEqual(mouse.scroll(dx: 1, dy: 0), [])
        mouse.beginScroll(at: point, continuous: false)
        XCTAssertEqual(mouse.scroll(dx: 0, dy: -.infinity), [])
        XCTAssertEqual(mouse.scroll(dx: 0, dy: 0), [])
        XCTAssertEqual(mouse.scroll(dx: 0, dy: -1), [.scrollAt(x: 200, y: 100, vertical: -120, horizontal: 0)])
        XCTAssertEqual(mouse.scroll(dx: 0, dy: 15), [.scrollAt(x: 200, y: 100, vertical: 120, horizontal: 0)])
        XCTAssertEqual(mouse.scroll(dx: 2000, dy: 0), [.scrollAt(x: 200, y: 100, vertical: 0, horizontal: -480)])
        XCTAssertEqual(mouse.press(mask: 1, at: point), [.click(200, 100, 1, true)])
        XCTAssertEqual(mouse.scroll(dx: 0, dy: 24), [])
        mouse.beginScroll(at: point, continuous: true)
        XCTAssertEqual(mouse.scroll(dx: 0, dy: 24), [])
        XCTAssertEqual(mouse.release(at: point), [.click(200, 100, 1, false)])
    }

    func testLetterboxingUnknownButtonsAndFocusLossCannotClickOrLeaveButtonDown() throws {
        var mouse = try make()
        for mask in [0, 3, 8, 16, -1] { XCTAssertEqual(mouse.press(mask: mask, at: point), []) }
        XCTAssertEqual(mouse.press(mask: 1, at: outside), [])
        XCTAssertEqual(mouse.drag(to: point), [])
        XCTAssertEqual(mouse.release(at: point), [])
        XCTAssertEqual(mouse.press(mask: 2, at: point), [.click(200, 100, 3, true)])
        XCTAssertEqual(mouse.drag(to: outside), [.button(3, false)])
        XCTAssertEqual(mouse.drag(to: point), [])
        XCTAssertEqual(mouse.release(at: point), [])
        XCTAssertEqual(mouse.press(mask: 1, at: point), [.click(200, 100, 1, true)])
        XCTAssertEqual(mouse.cancel(), [.button(1, false)])
        XCTAssertEqual(mouse.cancel(), [])
        XCTAssertEqual(mouse.release(at: point), [])
        XCTAssertEqual(mouse.press(mask: 4, at: point), [.click(200, 100, 2, true)])
        XCTAssertEqual(mouse.release(at: outside), [.button(2, false)])
    }
}
