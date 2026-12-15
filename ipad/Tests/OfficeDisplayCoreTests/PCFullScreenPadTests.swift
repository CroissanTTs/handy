import XCTest
@testable import OfficeDisplayCore

final class PCFullScreenPadTests: XCTestCase {
    private let bounds = CGRect(x: 0, y: 0, width: 390, height: 550)
    private let a = CGPoint(x: 7, y: 9), b = CGPoint(x: 109, y: 9)
    private let moved = CGPoint(x: 27, y: 8)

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
