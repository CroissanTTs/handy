import XCTest
@testable import OfficeDisplayCore

final class PCFullScreenPadTests: XCTestCase {
    private let bounds = CGRect(x: 0, y: 0, width: 390, height: 550)
    private let a = CGPoint(x: 7, y: 9), b = CGPoint(x: 109, y: 9)
    private let moved = CGPoint(x: 27, y: 8)

    func testDragFeedbackOnlyTracksAPressedDragUntilReleaseOrCancellation() {
        for cancel in [false, true] {
            var pad = PCFullScreenPad(bounds: bounds)
            _ = pad.sample([a], at: 0)
            XCTAssertTrue(pad.takeHoldFeedback(at: 0.6))
            XCTAssertFalse(pad.isDragging)
            XCTAssertTrue(pad.sample([moved], at: 0.7).contains(.button(1, true)))
            XCTAssertTrue(pad.isDragging)
            let events = cancel ? pad.cancel() : pad.sample([moved], at: 0.8, ending: true)
            XCTAssertEqual(events.last, .button(1, false))
            XCTAssertFalse(pad.isDragging)
            XCTAssertTrue(pad.cancel().isEmpty)
        }
        var direct = PCTouchGesture(surface: .desktop(width: 390, height: 550, stretch: false), bounds: bounds)
        _ = direct.sample([a])
        XCTAssertFalse(direct.isDragging)
        _ = direct.sample([moved])
        XCTAssertTrue(direct.isDragging)
        _ = direct.sample([moved, b])
        XCTAssertFalse(direct.isDragging)
    }

    func testSlowContinuousTravelIsNotAStationaryHoldInEitherDirection() {
        for direction in [-1, 1] {
            for rate in [60, 120] {
                var pad = PCFullScreenPad(bounds: bounds)
                var events = [PCInput]()
                for i in 0...(rate * 2) {
                    let t = Double(i) / Double(rate)
                    let p = CGPoint(x: 120, y: 230 + CGFloat(direction) * t * 8)
                    events += pad.sample([p], at: t, ending: i == rate * 2)
                    _ = pad.takeHoldFeedback(at: t)
                }
                XCTAssertEqual(events, Array(repeating: .relative(0, direction), count: 16))
            }
        }
    }

    func testSlowReversalsKeepFractionsAndNeverInjectButtonPresses() {
        var pad = PCFullScreenPad(bounds: bounds)
        var trace = [PCInput]()
        for sample in 0...320 {
            let y = 240 + CGFloat(min(sample, 320 - sample)) / 8
            trace += pad.sample([CGPoint(x: 160.25, y: y)], at: Double(sample) / 60, ending: sample == 320)
        }
        XCTAssertEqual(trace, Array(repeating: .relative(0, 1), count: 20)
                       + Array(repeating: .relative(0, -1), count: 20))
    }

    func testPortraitPinchBelowTheImageUsesImageCenterInsteadOfBottomEdge() throws {
        let bounds = CGRect(x: 0, y: 0, width: 390, height: 763)
        let plan = try XCTUnwrap(PCMobilePortrait(size: bounds.size, width: 1920, height: 1080))
        let viewport = try XCTUnwrap(DesktopViewport(desktopWidth: 1920, desktopHeight: 1080, in: plan.media))
        var pad = PCFullScreenPad(bounds: bounds, viewport: viewport, media: plan.media)
        func pair(_ distance: CGFloat, _ y: CGFloat) -> [CGPoint] {
            [CGPoint(x: 195 - distance, y: y), CGPoint(x: 195 + distance, y: y)]
        }
        let y = plan.pad.midY
        XCTAssertTrue(pad.sample(pair(30, y), at: 1).isEmpty)
        XCTAssertTrue(pad.sample(pair(60, y), at: 1.02).isEmpty)
        let zoom = try XCTUnwrap(pad.pinchZoom)
        XCTAssertEqual(zoom.scale, 2, accuracy: 0.001)
        XCTAssertEqual(zoom.center.y, 0.5, accuracy: 0.001)
        XCTAssertTrue(pad.sample(pair(60, y + 12), at: 1.05, ending: true).isEmpty)
        XCTAssertLessThan(try XCTUnwrap(pad.pinchZoom).center.y, 0.5)
    }

    func testDesktopPinchZoomsLocallyWithoutClicksOrWheelAndLocksUntilLift() throws {
        let viewport = try XCTUnwrap(DesktopViewport(desktopWidth: 1920, desktopHeight: 1080, in: bounds))
        var pad = PCFullScreenPad(bounds: bounds, viewport: viewport)
        let left = CGPoint(x: 140, y: 275), right = CGPoint(x: 250, y: 275)
        XCTAssertEqual(pad.sample([left], at: 0), [])
        XCTAssertEqual(pad.sample([right, left], at: 0.08), [])
        XCTAssertNil(pad.pinchZoom)
        XCTAssertEqual(pad.sample([CGPoint(x: 85, y: 275), CGPoint(x: 305, y: 275)], at: 0.1), [])
        XCTAssertEqual(try XCTUnwrap(pad.pinchZoom).scale, 2, accuracy: 0.001)
        XCTAssertNil(pad.feedbackDeadline)
        XCTAssertEqual(pad.sample([CGPoint(x: 305, y: 300), CGPoint(x: 85, y: 300)], at: 0.15), [])
        XCTAssertEqual(try XCTUnwrap(pad.pinchZoom).scale, 2, accuracy: 0.001)
        XCTAssertEqual(pad.sample([right, left], at: 0.2, ending: true), [])
        XCTAssertEqual(try XCTUnwrap(pad.pinchZoom).scale, 1, accuracy: 0.001)
        XCTAssertEqual(pad.sample([right], at: 0.21, ending: true), [])
        XCTAssertEqual(pad.cancel(), [])
    }

    func testDesktopScrollStaysAWheelAndDragCancelsBeforePinch() throws {
        let viewport = try XCTUnwrap(DesktopViewport(desktopWidth: 1280, desktopHeight: 720, in: bounds))
        var wheel = PCFullScreenPad(bounds: bounds, viewport: viewport)
        XCTAssertEqual(wheel.sample([a, b], at: 0), [])
        XCTAssertEqual(wheel.sample([CGPoint(x: 7, y: 33), CGPoint(x: 109, y: 33)], at: 0.1), [.scroll(120, 0)])
        XCTAssertEqual(wheel.sample([CGPoint(x: 7, y: 57), CGPoint(x: 191, y: 57)], at: 0.2), [.scroll(120, 0)])
        XCTAssertNil(wheel.pinchZoom)
        var drag = PCFullScreenPad(bounds: bounds, viewport: viewport)
        XCTAssertEqual(drag.sample([a], at: 0), [])
        XCTAssertEqual(drag.sample([moved], at: 0.19), [.button(1, true), .relative(20, -1)])
        XCTAssertEqual(drag.sample([moved, b], at: 0.2), [.button(1, false)])
        XCTAssertEqual(drag.sample([a, b], at: 0.21), [])
        XCTAssertNil(drag.pinchZoom)
    }

    func testHoldFeedbackIsLocalOnceAndOnlyMotionStartsADrag() throws {
        for (role, delay) in [(PCFullScreenPad.Role.desktop, 0.180), (.control, 0.500)] {
            var pad = PCFullScreenPad(bounds: bounds, role: role)
            XCTAssertNil(pad.feedbackDeadline)
            XCTAssertEqual(pad.sample([a], at: 12), [])
            let fire = try XCTUnwrap(pad.feedbackDeadline)
            XCTAssertEqual(fire, 12 + delay, accuracy: 0.00001)
            XCTAssertFalse(pad.takeHoldFeedback(at: fire - 0.001))
            XCTAssertFalse(pad.takeHoldFeedback(at: .nan))
            XCTAssertEqual(pad.sample([CGPoint(x: 9, y: 11)], at: fire), [])
            XCTAssertTrue(pad.takeHoldFeedback(at: fire))
            XCTAssertNil(pad.feedbackDeadline)
            XCTAssertTrue(pad.showingHold)
            XCTAssertFalse(pad.takeHoldFeedback(at: fire + 0.1))
            XCTAssertEqual(pad.sample([moved], at: fire + 0.1), [.button(1, true), .relative(20, -1)])
            XCTAssertFalse(pad.takeHoldFeedback(at: fire + 0.2))
            XCTAssertEqual(pad.cancel(), [.button(1, false)])
            XCTAssertFalse(pad.showingHold)
            XCTAssertFalse(pad.takeHoldFeedback(at: 20))
        }
    }

    func testMovementBeatingTheHoldCallbackAndLateTimers() {
        var desktop = PCFullScreenPad(bounds: bounds, role: .desktop)
        XCTAssertEqual(desktop.sample([a], at: 0), [])
        XCTAssertEqual(desktop.sample([moved], at: 0.18), [.button(1, true), .relative(20, -1)])
        XCTAssertTrue(desktop.takeHoldFeedback(at: 0.18))
        XCTAssertEqual(desktop.sample([moved], at: 0.2, ending: true), [.button(1, false)])
        XCTAssertFalse(desktop.showingHold)
        for role in [PCFullScreenPad.Role.desktop, .control] {
            for stop in 0..<5 {
                var pad = PCFullScreenPad(bounds: bounds, role: role)
                _ = pad.sample([a], at: 0)
                switch stop {
                case 0: _ = pad.cancel()
                case 1: _ = pad.sample([a], at: 0.1, ending: true)
                case 2: _ = pad.sample([a,b], at: 0.1)
                case 3: _ = pad.sample([CGPoint(x: -1, y: 9)], at: 0.1)
                default:
                    let early = role == .desktop ? 0.179 : 0.499
                    XCTAssertEqual(pad.sample([moved], at: early), [.relative(20, -1)])
                }
                XCTAssertNil(pad.feedbackDeadline)
                XCTAssertFalse(pad.takeHoldFeedback(at: 2))
                XCTAssertFalse(pad.showingHold)
            }
        }
    }

    func testDesktopTapAndFingerJoinWindowsMatchMobile() {
        for (lift, click) in [(0.250, true), (0.251, false)] {
            var pad = PCFullScreenPad(bounds: bounds)
            XCTAssertEqual(pad.sample([a], at: 0), [])
            XCTAssertEqual(pad.sample([a], at: lift, ending: true), click ? [.button(1, true), .button(1, false)] : [])
        }
        for (join, lift, click) in [(0.220, 0.320, true), (0.221, 0.30, false), (0.1, 0.321, false)] {
            var pad = PCFullScreenPad(bounds: bounds)
            XCTAssertEqual(pad.sample([a], at: 0), [])
            XCTAssertEqual(pad.sample([a, b], at: join), [])
            XCTAssertEqual(pad.sample([a, b], at: lift, ending: true), click ? [.button(3, true), .button(3, false)] : [])
        }
    }

    func testBothFingersMustTravelBeforeTheWheelCanMove() {
        var pad = PCFullScreenPad(bounds: bounds)
        let far = CGPoint(x: 370, y: 9)
        let raised = CGPoint(x: 370, y: 57)
        XCTAssertEqual(pad.sample([a, far], at: 0), [])
        // A long arc around one still finger barely changes the span.
        XCTAssertEqual(pad.sample([raised, a], at: 0.1), [])
        XCTAssertEqual(pad.sample([CGPoint(x: 7, y: 57), raised], at: 0.2), [.scroll(240, 0)])
        // Some separation after a committed scroll must not kill the wheel.
        XCTAssertEqual(pad.sample([CGPoint(x: 378, y: 81), CGPoint(x: 7, y: 81)], at: 0.3), [.scroll(120, 0)])
        XCTAssertEqual(pad.cancel(), [])
    }

    func testPinchNeverScrollsOrClicksInRelativeMode() {
        var pad = PCFullScreenPad(bounds: bounds)
        XCTAssertEqual(pad.sample([a, b], at: 0), [])
        for y in stride(from: 24, through: 84, by: 12) {
            let d = CGFloat(y / 2)
            XCTAssertEqual(pad.sample([CGPoint(x: b.x + d, y: CGFloat(y)), a], at: Double(y) / 500), [])
        }
        XCTAssertEqual(pad.sample([a, b], at: 0.30, ending: true), [])
    }

    func testTapJitterDoesNotMoveCursorAndLiftCannotClickTwice() {
        var pad = PCFullScreenPad(bounds: bounds)
        XCTAssertEqual(pad.sample([a], at: 12), [])
        XCTAssertEqual(pad.sample([CGPoint(x: 9, y: 8)], at: 12.05), [])
        XCTAssertEqual(pad.sample([a], at: 12.1, ending: true), [.button(1, true), .button(1, false)])
        XCTAssertEqual(pad.sample([a], at: 12.15, ending: true), [])
        XCTAssertEqual(pad.cancel(), [])
    }

    func testRightTapAllowsReorderedFingersAndSuppressesTheRemainingFinger() {
        var pad = PCFullScreenPad(bounds: bounds)
        XCTAssertEqual(pad.sample([a], at: 33), [])
        XCTAssertEqual(pad.sample([a, b], at: 33.05), [])
        XCTAssertEqual(pad.sample([b, a], at: 33.12, ending: true), [.button(3, true), .button(3, false)])
        XCTAssertEqual(pad.sample([b], at: 33.2, ending: true), [])
    }

    func testDragRequiresAStationaryHoldAndReleasesOnceOnLiftOrCancellation() {
        for stop in 0..<7 {
            var pad = PCFullScreenPad(bounds: bounds)
            XCTAssertEqual(pad.sample([a], at: 8), [])
            XCTAssertEqual(pad.sample([a], at: 8.52), [])
            XCTAssertEqual(pad.sample([moved], at: 8.6), [.button(1, true), .relative(20, -1)])
            let release: [PCInput] = [.button(1, false)]
            switch stop {
            case 0: XCTAssertEqual(pad.sample([moved], at: 8.7, ending: true), release)
            case 1: XCTAssertEqual(pad.cancel(), release)
            case 2: XCTAssertEqual(pad.sample([a, b], at: 8.7), release)
            case 3: XCTAssertEqual(pad.sample([.zero, a, b], at: 8.7), release)
            case 4: XCTAssertEqual(pad.sample([CGPoint(x: -1, y: 2)], at: 8.7), release)
            case 5: XCTAssertEqual(pad.sample([a], at: 8.5), release)
            default: XCTAssertEqual(pad.sample([a], at: .nan), release)
            }
            XCTAssertEqual(pad.cancel(), [])
        }
    }

    func testSwipeNeverTurnsIntoADelayedDragOrTapAndKeepsSubpixels() {
        var pad = PCFullScreenPad(bounds: bounds)
        XCTAssertEqual(pad.sample([a], at: 0), [])
        XCTAssertEqual(pad.sample([moved], at: 0.1), [.relative(20, -1)])
        XCTAssertEqual(pad.sample([CGPoint(x: 27.8, y: 8)], at: 0.75), [])
        XCTAssertEqual(pad.sample([CGPoint(x: 28.2, y: 8)], at: 0.8), [.relative(1, 0)])
        XCTAssertEqual(pad.sample([a], at: 0.9, ending: true), [.relative(-21, 1)])
    }

    func testScrollPinchHoldAndExtraFingerNeverBecomeRightClicks() {
        for point in [CGPoint(x: 7, y: 15), moved] {
            var pad = PCFullScreenPad(bounds: bounds)
            XCTAssertEqual(pad.sample([a, b], at: 3), [])
            XCTAssertEqual(pad.sample([point, b], at: 3.05), [])
            XCTAssertEqual(pad.sample([a, b], at: 3.1, ending: true), [])
        }
        var scroll = PCFullScreenPad(bounds: bounds)
        XCTAssertEqual(scroll.sample([a, b], at: 1), [])
        XCTAssertEqual(scroll.sample([CGPoint(x: 7, y: 33), CGPoint(x: 109, y: 33)], at: 1.1), [.scroll(120, 0)])
        XCTAssertEqual(scroll.sample([a, b], at: 1.2, ending: true), [.scroll(-120, 0)])
        for points in [[a], [a, b], [a, b, moved]] {
            var pad = PCFullScreenPad(bounds: bounds)
            XCTAssertEqual(pad.sample(points, at: 7), [])
            XCTAssertEqual(pad.sample(points, at: 7.7, ending: true), [])
        }
        var switched = PCFullScreenPad(bounds: bounds)
        XCTAssertEqual(switched.sample([moved], at: 4), [])
        XCTAssertEqual(switched.sample([a], at: 4.1), [.relative(-20, 1)])
        XCTAssertEqual(switched.sample([a, b], at: 4.15), [])
        XCTAssertEqual(switched.sample([a, b], at: 4.25, ending: true), [])
    }
}
