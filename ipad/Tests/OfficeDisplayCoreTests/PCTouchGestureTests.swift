import XCTest
@testable import OfficeDisplayCore

final class PCTouchGestureTests: XCTestCase {
    private let bounds = CGRect(x: 0, y: 0, width: 400, height: 300)

    private func desktop() -> PCTouchGesture {
        // 400 x 200 image in a 400 x 300 view. The black bars must not accept gestures.
        PCTouchGesture(surface: .desktop(width: 800, height: 400), bounds: bounds)
    }

    private func point(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: x, y: y) }
    private func pair(_ x: CGFloat, _ y: CGFloat) -> [CGPoint] { [point(x - 12, y), point(x + 12, y)] }

    func testFirstFingerWaitsForTapOrDrag() {
        var g = desktop()
        XCTAssertEqual(g.sample([point(20, 60)]), [])
        XCTAssertEqual(g.sample([point(21, 62)]), [])
        XCTAssertEqual(g.sample([point(21, 63)], ending: true),
                       [.click(40, 20, 1, true), .click(40, 20, 1, false)])
        XCTAssertEqual(g.cancel(), [])
        XCTAssertEqual(g.sample([point(62, 63)], ending: true), [])
    }

    func testDragStartsAtOriginalPixelAndReleasesOnce() {
        var g = desktop()
        XCTAssertEqual(g.sample([point(5, 55)]), [])
        XCTAssertEqual(g.sample([point(15, 66)]), [.click(10, 10, 1, true), .move(30, 32)])
        XCTAssertEqual(g.sample([point(110, 100)]), [.move(220, 100)])
        XCTAssertEqual(g.sample([point(399.9, 249.9)], ending: true), [.click(799, 399, 1, false)])
        XCTAssertEqual(g.cancel(), [])
    }

    func testSecondFingerBeforeDragScrollsAtInitialMidpointWithoutButton() {
        var g = desktop()
        XCTAssertEqual(g.sample([point(88, 115)]), [])
        XCTAssertEqual(g.sample([point(89, 115)]), [])
        XCTAssertEqual(g.sample(pair(100, 115)), [])
        XCTAssertEqual(g.sample(pair(102, 100)), [])
        XCTAssertEqual(g.sample(pair(102, 90)), [.scrollAt(x: 200, y: 130, vertical: -120, horizontal: 0)])
        XCTAssertEqual(g.sample(pair(155, 65)), [.scrollAt(x: 200, y: 130, vertical: -120, horizontal: 0)])
        XCTAssertEqual(g.sample(pair(155, 65), ending: true), [])
        XCTAssertEqual(g.sample([point(170, 145)]), [])
        XCTAssertEqual(g.sample([point(170, 145)], ending: true), [])
    }

    func testDragToScrollReleasesBeforeScrolling() {
        var g = desktop()
        _ = g.sample([point(70, 100)])
        _ = g.sample([point(100, 100)])
        XCTAssertEqual(g.sample(pair(112, 100)), [.button(1, false)])
        XCTAssertEqual(g.sample(pair(112, 150)), [.scrollAt(x: 224, y: 100, vertical: 240, horizontal: 0)])
        XCTAssertEqual(g.cancel(), [])
    }

    func testCancellationAndExtraFingerCannotResumeAnOldGesture() {
        for invalid in [[], [point(8, 30)], [point(.infinity, 50)], [point(9, .nan)],
                        [point(80, 100), point(120, 100), point(130, 100)]] {
            var g = desktop()
            _ = g.sample([point(30, 120)])
            _ = g.sample([point(42, 120)])
            XCTAssertEqual(g.sample(invalid), [.button(1, false)])
            XCTAssertEqual(g.sample([point(50, 120)], ending: true), [])
            XCTAssertEqual(g.cancel(), [])
        }
        var interrupted = desktop()
        _ = interrupted.sample([point(30, 120)])
        _ = interrupted.sample([point(50, 120)])
        XCTAssertEqual(interrupted.cancel(), [.button(1, false)])
        XCTAssertEqual(interrupted.cancel(), [])
        XCTAssertEqual(interrupted.sample([point(90, 120)]), [])
    }

    func testLetterboxAndInvalidViewportNeverStartInput() {
        for touches in [[point(30, 49)], [point(0, 250)], [point(9, 90), point(20, 1)]] {
            var g = desktop()
            XCTAssertEqual(g.sample(touches), [])
            XCTAssertEqual(g.sample([point(30, 100)], ending: true), [])
        }
        for g in [PCTouchGesture(surface: .desktop(width: 0, height: 10), bounds: bounds),
                  PCTouchGesture(surface: .trackpad, bounds: .zero)] {
            var invalid = g
            XCTAssertEqual(invalid.sample([point(1, 2)]), [])
            XCTAssertEqual(invalid.sample([point(8, 9)], ending: true), [])
        }
    }

    func testNaturalTrackpadScrollingLocksAxisAndPreservesRemainder() {
        var horizontal = PCTouchGesture(surface: .trackpad, bounds: bounds)
        XCTAssertEqual(horizontal.sample(pair(200, 80)), [])
        XCTAssertEqual(horizontal.sample(pair(182, 82)), [])
        XCTAssertEqual(horizontal.sample(pair(176, 87)), [.scroll(0, 120)])
        XCTAssertEqual(horizontal.sample(pair(150, 160)), [.scroll(0, 120)])
        XCTAssertEqual(horizontal.sample(pair(200, 160)), [.scroll(0, -240)])
        var vertical = PCTouchGesture(surface: .trackpad, bounds: bounds)
        _ = vertical.sample(pair(130, 50))
        XCTAssertEqual(vertical.sample(pair(130, 73.5)), [])
        XCTAssertEqual(vertical.sample(pair(130, 74)), [.scroll(120, 0)])
        XCTAssertEqual(vertical.sample(pair(130, 26)), [.scroll(-240, 0)])
        XCTAssertEqual(vertical.sample(pair(130, 290)), [.scroll(480, 0)])
        XCTAssertEqual(vertical.sample(pair(130, 290), ending: true), [])
    }

    func testPreciseAndDiscreteWheelsShareDirectionAndPacketBounds() {
        var motion = PCScrollMotion()
        XCTAssertNil(motion.advance(dx: .nan, dy: .infinity))
        for _ in 1...23 { XCTAssertNil(motion.advance(dx: 1, dy: 0)) }
        XCTAssertEqual(motion.advance(dx: 1, dy: 0)?.h, -120)
        XCTAssertNil(motion.advance(dx: 0, dy: 240))
        XCTAssertEqual(motion.advance(dx: -2000, dy: 100)?.h, 480)
        XCTAssertNil(motion.advance(dx: 0, dy: 0))
        var wheel = PCScrollMotion()
        XCTAssertEqual(wheel.advance(dx: 0, dy: 1, precise: false)?.v, 120)
        XCTAssertEqual(wheel.advance(dx: 0, dy: -3, precise: false)?.v, -360)
    }

    func testDirectPinchWithMovingMidpointDoesNotScrollOrClick() throws {
        var gesture = desktop()
        XCTAssertEqual(gesture.sample([point(80, 100), point(120, 100)]), [])
        XCTAssertEqual(gesture.sample([point(160, 150), point(80, 150)]), [])
        XCTAssertEqual(try XCTUnwrap(gesture.pinchZoom).scale, 2, accuracy: 0.001)
        XCTAssertEqual(gesture.sample([point(100, 180), point(180, 180)], ending: true), [])
        XCTAssertEqual(gesture.sample([point(100, 180)], ending: true), [])
        XCTAssertEqual(gesture.cancel(), [])
    }

    func testDirectScrollKeepsOriginalAnchorAcrossDriftAndReorderedContacts() {
        var wheel = desktop()
        XCTAssertEqual(wheel.sample([point(80, 100), point(120, 100)]), [])
        XCTAssertEqual(wheel.sample([point(120, 109), point(80, 109)]), [])
        XCTAssertEqual(wheel.sample([point(70, 124), point(130, 124)]),
                       [.scrollAt(x: 200, y: 100, vertical: 120, horizontal: 0)])
        XCTAssertEqual(wheel.sample([point(140, 148), point(60, 148)], ending: true),
                       [.scrollAt(x: 200, y: 100, vertical: 120, horizontal: 0)])
        XCTAssertNil(wheel.pinchZoom)
    }

    func testTapPinchAndLiftOfOneFingerNeverClickOrMove() {
        for surface in [PCTouchGesture.Surface.trackpad, .desktop(width: 800, height: 400)] {
            var g = PCTouchGesture(surface: surface, bounds: bounds)
            XCTAssertEqual(g.sample(pair(100, 100)), [])
            XCTAssertEqual(g.sample([point(140, 100), point(60, 100)]), [])
            XCTAssertEqual(g.sample(pair(100, 102), ending: true), [])
            XCTAssertEqual(g.sample([point(195, 120)]), [])
            XCTAssertEqual(g.sample([point(195, 120)], ending: true), [])
        }
    }

    func testTrackpadRetainsFractionalMovementAndNeverStartsADrag() {
        var pad = PCTouchGesture(surface: .trackpad, bounds: bounds)
        XCTAssertEqual(pad.sample([point(10, 10)]), [])
        XCTAssertEqual(pad.sample([point(10.5, 9.5)]), [])
        XCTAssertEqual(pad.sample([point(11.25, 8.75)]), [.relative(1, -1)])
        XCTAssertEqual(pad.sample([point(11.75, 8.25)]), [])
        XCTAssertEqual(pad.sample([point(12, 8)]), [.relative(1, -1)])
        XCTAssertEqual(pad.sample(pair(24, 8)), [])
        XCTAssertEqual(pad.sample(pair(24, 40), ending: true), [.scroll(120, 0)])
        XCTAssertEqual(pad.cancel(), [])
    }

    func testAtomicPointerWheelWireFormatAndRoles() throws {
        let event = PCInput.scrollAt(x: 31, y: 42, vertical: -120, horizontal: 0)
        let packet = try event.packet(.desktop)
        let header = try OfficeWire.header(packet.prefix(5))
        XCTAssertEqual(header.payloadBytes, packet.count - 5)
        XCTAssertEqual(header.kind, .json)
        let body = try XCTUnwrap(JSONSerialization.jsonObject(with: packet.dropFirst(5)) as? NSDictionary)
        XCTAssertEqual(body, ["type": "pointer_wheel", "x": 31, "y": 42, "vertical": -120, "horizontal": 0])
        for mode in [PCMode.control, .view, .text] { XCTAssertThrowsError(try event.packet(mode)) }
        for mode in [PCMode.view, .text] { XCTAssertThrowsError(try PCInput.scroll(120, 0).packet(mode)) }
        XCTAssertNoThrow(try PCInput.scroll(-120, 0).packet(.control))
        XCTAssertThrowsError(try PCInput.scrollAt(x: -1, y: 1, vertical: 0, horizontal: 1).packet(.desktop))
        XCTAssertThrowsError(try PCInput.scrollAt(x: 0, y: 4096, vertical: 0, horizontal: 1).packet(.desktop))
        XCTAssertThrowsError(try PCInput.scrollAt(x: 0, y: 0, vertical: 32768, horizontal: 0).packet(.desktop))
        XCTAssertThrowsError(try PCInput.scroll(0, -32769).packet(.desktop))
    }

    func testOptInFillMapsEveryLocalPointUsingTheSameRectAsThePicture() throws {
        let fit = try XCTUnwrap(DesktopViewport(desktopWidth: 800, desktopHeight: 400, in: bounds))
        XCTAssertNil(fit.pixel(at: point(10, 10)))
        let fill = try XCTUnwrap(DesktopViewport(desktopWidth: 800, desktopHeight: 400, in: bounds, stretch: true))
        XCTAssertEqual(fill.rect, bounds)
        for (x, y) in [(0, 0), (1, 1), (400, 120), (799, 399)] {
            let center = try XCTUnwrap(fill.position(x: x, y: y))
            var touch = PCTouchGesture(surface: .desktop(width: 800, height: 400, stretch: true), bounds: bounds)
            XCTAssertEqual(touch.sample([center], ending: true), [.click(x, y, 1, true), .click(x, y, 1, false)])
        }
    }
}
