import XCTest
import OfficeDisplayCore

final class PCMotionPointerTests: XCTestCase {
    func testResponseChangesSpeedWithoutChangingSafetyLimits() {
        for (response, expected) in [(PCMotionPointer.Response.fine, 12), (.standard, 18), (.fast, 27)] {
            var pointer = PCMotionPointer(response: response)
            func pan(_ t: Double, _ rate: Double) -> PCInput? {
                pointer.sample(time: t, rate: (0, -rate, 0), gravity: (0, -1, 0), orientation: .portrait)
            }
            pointer.begin()
            XCTAssertNil(pan(0, 1))
            XCTAssertEqual(pan(0.02, 1), .relative(expected, 0))
            XCTAssertEqual(pan(0.04, 40), .relative(80, 0))
            pointer.stop()
            XCTAssertNil(pan(0.06, 1))
        }
    }

    func testOnlyMovesWhileHeldAndStartsWithAReferenceSample() {
        var pointer = PCMotionPointer()
        func pan(_ t: Double) -> PCInput? {
            pointer.sample(time: t, rate: (0, -1, 0), gravity: (0, -1, 0), orientation: .portrait)
        }
        XCTAssertNil(pan(1))
        pointer.begin()
        XCTAssertNil(pan(1.02))
        XCTAssertEqual(pan(1.04), .relative(18, 0))
        pointer.stop()
        XCTAssertNil(pan(1.06))
        pointer.begin()
        XCTAssertNil(pan(1.08))
        XCTAssertEqual(pan(1.10), .relative(18, 0))
    }

    func testFlatYawPitchAndOrientationChange() {
        var pointer = PCMotionPointer()
        pointer.begin()
        var t = 0.0
        func move(_ orientation: PCMotionPointer.Orientation) -> PCInput? {
            t += 0.02
            return pointer.sample(time: t, rate: (0.5, 1, -1), gravity: (0, 0, -1), orientation: orientation)
        }
        for (orientation, y) in [(PCMotionPointer.Orientation.portrait, -9), (.upsideDown, 9),
                                 (.landscapeLeft, -18), (.landscapeRight, 18)] {
            XCTAssertNil(move(orientation))
            XCTAssertEqual(move(orientation), .relative(18, y))
        }
    }

    func testNoiseSlowPanAndRebaseAfterGap() {
        var pointer = PCMotionPointer()
        pointer.begin()
        func move(_ time: Double, _ speed: Double) -> PCInput? {
            pointer.sample(time: time, rate: (0, 0, -speed), gravity: (0, 0, -1), orientation: .portrait)
        }
        for i in 0...20 { XCTAssertNil(move(Double(i) * 0.02, 0.007)) }
        XCTAssertNil(move(0.42, 0.02))
        XCTAssertEqual(move(0.44, 0.02), .relative(1, 0))
        XCTAssertNil(move(0.43, 1))
        XCTAssertNil(move(2.0, 1))
        XCTAssertEqual(move(2.02, 1), .relative(18, 0))
        XCTAssertEqual(move(2.04, 18), .relative(80, 0))
        XCTAssertNil(move(2.06, 0))
    }

    func testInvalidSamplesRebaseWithoutSending() {
        var pointer = PCMotionPointer()
        pointer.begin()
        func sample(_ time: Double, _ rate: Double = 1, _ g: Double = -1) -> PCInput? {
            pointer.sample(time: time, rate: (rate, 0, 0), gravity: (0, 0, g), orientation: .portrait)
        }
        XCTAssertNil(sample(1))
        XCTAssertNil(sample(1.02, .nan))
        XCTAssertNil(sample(1.04))
        XCTAssertNil(sample(1.06, 1, .infinity))
        XCTAssertNil(sample(.nan))
        XCTAssertNil(sample(1.08))
        XCTAssertEqual(sample(1.10), .relative(0, -18))
    }
}
