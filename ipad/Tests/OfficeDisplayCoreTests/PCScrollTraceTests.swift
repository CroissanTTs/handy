import XCTest
@testable import OfficeDisplayCore

/// A repeatable controller trace, before the socket, host or compositor.
/// Milliseconds in this trace are sample offsets, not observed end-to-end latency.
final class PCScrollTraceTests: XCTestCase {
    private let area = CGRect(x: 0, y: 0, width: 600, height: 600)
    private enum Mode: String, CaseIterable { case mouse, touch, control }
    private struct Output: Equatable {
        let sample, delta: Int
    }

    private func trace(_ offsets: [CGFloat], hz: Int, mode: Mode, horizontal: Bool = false,
                       fine: Bool = false, contacts: ((Int, [CGPoint]) -> [CGPoint])? = nil) throws -> [Output] {
        let view = try XCTUnwrap(DesktopViewport(desktopWidth: 600, desktopHeight: 600, in: area))
        var pad = PCFullScreenPad(bounds: area, role: mode == .control ? .control : .desktop,
                                  viewport: mode == .control ? nil : view, fineScrolling: fine)
        var direct = PCTouchGesture(surface: .desktop(width: 600, height: 600), bounds: area, fineScrolling: fine)
        var events = [Output]()
        var anchor: CGPoint?
        for (i, offset) in offsets.enumerated() {
            let dx: CGFloat = horizontal ? offset : 0, dy: CGFloat = horizontal ? 0 : offset
            let pair = [CGPoint(x: 180 + dx, y: 220 + dy), CGPoint(x: 260 + dx, y: 220 + dy)]
            let points = contacts?(i, pair) ?? pair
            let ending = i == offsets.count - 1
            let inputs = mode == .touch ? direct.sample(points, at: Double(i) / Double(hz), ending: ending) :
                pad.sample(points, at: Double(i) / Double(hz), ending: ending)
            XCTAssertNil(mode == .touch ? direct.pinchZoom : pad.pinchZoom, "Scroll became zoom at sample \(i)")
            for event in inputs {
                let v, h: Int
                switch event {
                case let .scroll(vertical, lateral):
                    XCTAssertNotEqual(mode, .touch)
                    (v, h) = (vertical, lateral)
                case let .scrollAt(x, y, vertical, lateral):
                    XCTAssertEqual(mode, .touch)
                    let point = CGPoint(x: x, y: y)
                    XCTAssertEqual(point, anchor ?? point)
                    anchor = point
                    (v, h) = (vertical, lateral)
                default:
                    XCTFail("Two-finger motion issued a click or pointer movement")
                    continue
                }
                XCTAssertEqual(horizontal ? v : h, 0)
                let delta = horizontal ? -h : v
                XCTAssertNotEqual(delta, 0)
                _ = try event.packet(mode == .control ? .control : .desktop)
                events.append(Output(sample: i, delta: delta))
            }
        }
        XCTAssertTrue(pad.cancel().isEmpty && direct.cancel().isEmpty)
        return events
    }

    func testStaggeredFingersAndEarlySpanDriftStillUseTheFirstScrollDelta() throws {
        // The second fingertip settles slightly later. The pair also changes
        // span by 6–10 pt, with UIKit alternating contact order.
        for mode in Mode.allCases {
            for horizontal in [true, false] {
                for direction: CGFloat in [-1, 1] {
                    let path = [0, 4, 12, 24, 32, 0].map { CGFloat($0) * direction }
                    for fine in [true, false] {
                        let clean = try trace(path, hz: 60, mode: mode, horizontal: horizontal, fine: fine)
                        let drift = try trace(path, hz: 60, mode: mode, horizontal: horizontal, fine: fine) { i, pair in
                            guard i != 0 else { return pair }
                            let jitter: CGFloat = i == 1 ? 3 : i == 2 ? 4 : 5
                            let lead: CGFloat = i == 1 ? direction * 4 : 0
                            let a = CGPoint(x: pair[0].x - jitter, y: pair[0].y + (horizontal ? 0 : lead))
                            let b = CGPoint(x: pair[1].x + jitter, y: pair[1].y - (horizontal ? 0 : lead))
                            return i.isMultiple(of: 2) ? [a, b] : [b, a]
                        }
                        XCTAssertEqual(drift, clean, "\(mode) fine=\(fine) horizontal=\(horizontal)")
                    }
                }
            }
        }
    }

    func testAmbiguousStartWaitsForTheSecondFingerButRealPinchesStayLocal() throws {
        let start = [CGPoint(x: 155, y: 160), CGPoint(x: 205, y: 220)]
        let lead = [start[0], CGPoint(x: 205, y: 234)]
        let together = [CGPoint(x: 205, y: 239), CGPoint(x: 155, y: 189)]
        var scroll = PCTouchGesture(surface: .desktop(width: 600, height: 600), bounds: area, fineScrolling: true)
        XCTAssertEqual(scroll.sample(start, at: 0), [])
        XCTAssertEqual(scroll.sample(lead, at: 0.01), [])
        XCTAssertNil(scroll.pinchZoom)
        XCTAssertEqual(scroll.sample(together, at: 0.03), [.scrollAt(x: 180, y: 190, vertical: 120, horizontal: 0)])
        XCTAssertNil(scroll.pinchZoom)

        for sign: CGFloat in [-1, 1] {
            var gesture = PCTouchGesture(surface: .desktop(width: 600, height: 600), bounds: area,
                                         zoom: DesktopZoom(scale: 2), fineScrolling: true)
            func pair(_ delta: CGFloat) -> [CGPoint] {
                [CGPoint(x: 170 - delta, y: 220), CGPoint(x: 250 + delta, y: 220)]
            }
            XCTAssertEqual(gesture.sample(pair(0), at: 0), [])
            XCTAssertEqual(gesture.sample(pair(3 * sign), at: 0.01), [])
            XCTAssertNil(gesture.pinchZoom)
            XCTAssertEqual(gesture.sample(pair(6 * sign).reversed(), at: 0.02), [])
            XCTAssertEqual(try XCTUnwrap(gesture.pinchZoom).scale, 2 * (1 + 0.15 * sign), accuracy: 0.001)
            XCTAssertEqual(gesture.sample(pair(7 * sign), at: 0.03, ending: true), [])
        }
    }

    func testFirstWheelAndReversalAtKnownSampleOffsets() throws {
        for hz in [60, 120, 240] {
            for speed in [60, 120, 240, 480, 960] {
                let turn = 112 * hz / speed
                let path = (0...turn).map { CGFloat($0) * CGFloat(speed) / CGFloat(hz) }
                let both = path + Array(path.dropLast().reversed())
                let output = try trace(both, hz: hz, mode: .mouse)
                for mode in Mode.allCases {
                    if mode != .mouse { XCTAssertEqual(try trace(both, hz: hz, mode: mode), output) }
                    XCTAssertEqual(try trace(both, hz: hz, mode: mode, horizontal: true), output)
                }
                let first = try XCTUnwrap(output.first)
                let back = try XCTUnwrap(output.first { $0.delta < 0 })
                XCTAssertTrue(output.allSatisfy { ($0.sample <= turn) == ($0.delta > 0) })
                XCTAssertEqual(output.map(\.delta).reduce(0, +), 0)
                let outward = output.filter { $0.sample <= turn }
                // The controller must not lose more than a notch of the reference displacement.
                let units = outward.map(\.delta).reduce(0, +)
                XCTAssertTrue((441...560).contains(units))
                let gaps = zip(outward, outward.dropFirst()).map { $1.sample - $0.sample }
                func ms(_ ticks: Int) -> String { String(format: "%.1f", Double(ticks) * 1000 / Double(hz)) }
                print("scroll-trace hz=\(hz) pt/s=\(speed) first_ms=\(ms(first.sample)) " +
                      "reverse_ms=\(ms(back.sample - turn)) first_250ms=\(outward.filter { 4 * $0.sample <= hz }.count) " +
                      "out_packets=\(outward.count) out_units=\(units) max_gap_ms=\(ms(gaps.max() ?? 0))")
            }
        }
    }

    func testFineTouchUsesRealGesturesForShortStrokesAndReversal() throws {
        let path = (0...56).map { CGFloat($0) * 2 }
        let both = path + path.dropLast().reversed()
        for mode in Mode.allCases {
            let result = try trace(both, hz: 60, mode: mode, fine: true)
            XCTAssertEqual(result.first, Output(sample: 4, delta: 40))
            XCTAssertEqual(result.first { $0.delta < 0 }, Output(sample: 57, delta: -10))
            XCTAssertEqual(result.filter { $0.delta > 0 }.map(\.delta).reduce(0, +), 560)
            XCTAssertEqual(result.map(\.delta).reduce(0, +), 0)
            XCTAssertEqual(try trace([0, 3, 7, 12], hz: 60, mode: mode, fine: true),
                           [Output(sample: 3, delta: 60)])
            XCTAssertTrue(try trace([0, 3, 7, 6], hz: 60, mode: mode, fine: true).isEmpty)
        }
    }

    func testFineRateAndQuantizationOnTheSameSyntheticPath() throws {
        for hz in [60, 120, 240] {
            for speed in [60, 120, 240, 480, 960] {
                let turn = 112 * hz / speed
                let path = (0...turn).map { CGFloat($0) * CGFloat(speed) / CGFloat(hz) }
                let both = path + path.dropLast().reversed()
                let old = try trace(both, hz: hz, mode: .mouse)
                let fine = try trace(both, hz: hz, mode: .mouse, fine: true)
                for mode in Mode.allCases {
                    XCTAssertEqual(try trace(both, hz: hz, mode: mode, fine: true), fine)
                    XCTAssertEqual(try trace(both, hz: hz, mode: mode, horizontal: true, fine: true), fine)
                }
                let a = try XCTUnwrap(fine.first)
                let b = try XCTUnwrap(fine.first { $0.delta < 0 })
                let before = fine.filter { $0.sample <= turn }
                let outward = before.map(\.delta).reduce(0, +)
                // On a fast swipe, a turn between two sends can be shorter
                // than the sampled peak by at most one packet interval.
                XCTAssertTrue((560 - speed * 5 / 60...560).contains(outward))
                XCTAssertEqual(fine.map(\.delta).reduce(0, +), 0)
                XCTAssertTrue(fine.allSatisfy { ($0.sample <= turn) == ($0.delta > 0) })
                XCTAssertLessThanOrEqual(a.sample, try XCTUnwrap(old.first).sample)
                XCTAssertLessThanOrEqual(b.sample - turn, hz / 60)
                XCTAssertTrue(zip(fine, fine.dropFirst()).allSatisfy {
                    $1.sample - $0.sample >= hz / 60 || $1.sample == both.count - 1
                })
                func bytes(_ outputs: [Output]) throws -> Int {
                    try outputs.reduce(0) { try $0 + PCInput.scroll($1.delta, 0).packet(.desktop).count }
                }
                func ms(_ ticks: Int) -> String { String(format: "%.1f", Double(ticks) * 1000 / Double(hz)) }
                print("scroll-fine hz=\(hz) pt/s=\(speed) first_ms=\(ms(a.sample)) " +
                      "reverse_ms=\(ms(b.sample - turn)) first_250ms=\(before.filter { 4 * $0.sample <= hz }.count) " +
                      "out_packets=\(before.count) out_units=\(outward) old_up_B=\(try bytes(old)) fine_up_B=\(try bytes(fine))")
            }
        }
    }

    func testAutomaticModeHonorsKnownHostAndManualOverride() {
        XCTAssertTrue(PCScrollMode.automatic.usesFineDeltas(macOS: true))
        XCTAssertFalse(PCScrollMode.automatic.usesFineDeltas(macOS: nil))
        XCTAssertFalse(PCScrollMode.automatic.usesFineDeltas(macOS: false))
        for peer in [true, false, nil] {
            XCTAssertTrue(PCScrollMode.fine.usesFineDeltas(macOS: peer))
            XCTAssertFalse(PCScrollMode.notched.usesFineDeltas(macOS: peer))
        }
    }

    func testFineMotionDoesNotDriftAtFractionalOffsetsOrSendAfterCancellation() throws {
        for mode in Mode.allCases {
            let path: [CGFloat] = [0, 8, 8.1, 8.1, 8.1, 8.1, 8.2, 8.35, 8.2, 8, 0]
            let events = try trace(path, hz: 60, mode: mode, fine: true)
            XCTAssertTrue(events.allSatisfy { $0.sample <= 7 ? $0.delta > 0 : $0.delta < 0 })
            XCTAssertEqual(events.map(\.delta).reduce(0, +), 0)
        }
        let start = [CGPoint(x: 150, y: 170), CGPoint(x: 220, y: 170)]
        func pair(_ n: CGFloat) -> [CGPoint] { start.map { CGPoint(x: $0.x, y: $0.y + n) } }
        var pad = PCFullScreenPad(bounds: area, fineScrolling: true)
        XCTAssertTrue(pad.sample(start, at: 1).isEmpty)
        XCTAssertEqual(pad.sample(pair(10), at: 1.1), [.scroll(50, 0)])
        XCTAssertTrue(pad.sample(pair(11), at: 1.103).isEmpty)
        XCTAssertTrue(pad.cancel().isEmpty)
        XCTAssertTrue(pad.sample(pair(12), at: 1.2, ending: true).isEmpty)
        var pad2 = PCFullScreenPad(bounds: area, fineScrolling: true)
        XCTAssertTrue(pad2.sample(start, at: 2).isEmpty)
        XCTAssertEqual(pad2.sample(start, at: 2.1, ending: true), [.button(3, true), .button(3, false)])
        var direct = PCTouchGesture(surface: .desktop(width: 600, height: 600), bounds: area, fineScrolling: true)
        XCTAssertTrue(direct.sample(start, at: 1).isEmpty)
        XCTAssertTrue(direct.sample([start[0], CGPoint(x: 250, y: 190)], at: 1.1).isEmpty)
        XCTAssertNotNil(direct.pinchZoom)
        XCTAssertTrue(direct.sample(pair(30), at: 1.2, ending: true).isEmpty)
    }

    func testFineInputWithoutAnExplicitClockStillMovesAndFlushes() {
        var wheel = PCScrollMotion(fine: true)
        XCTAssertEqual(wheel.advance(dx: 0, dy: 2)?.v, 10)
        XCTAssertEqual(wheel.advance(dx: 0, dy: -3, ending: true)?.v, -15)
        var gesture = PCTouchGesture(surface: .trackpad, bounds: CGRect(x: 0, y: 0, width: 200, height: 200),
                                     fineScrolling: true)
        XCTAssertTrue(gesture.sample([CGPoint(x: 20, y: 50), CGPoint(x: 90, y: 50)]).isEmpty)
        XCTAssertEqual(gesture.sample([CGPoint(x: 20, y: 62), CGPoint(x: 90, y: 62)], ending: true), [.scroll(60, 0)])
    }

    func testJitterAndLongPausesDoNotDoubleOrStarveThePacketBudget() {
        var motion = PCScrollMotion(fine: true)
        var delivered: [Int] = []
        for i in 0..<601 {
            let t = Double(i) / 60 + (i.isMultiple(of: 2) ? 0.001 : -0.001)
            if let event = motion.advance(dx: 0, dy: 0.25, at: t, ending: i == 600) {
                delivered.append(event.v)
            }
        }
        XCTAssertTrue((590...601).contains(delivered.count))
        XCTAssertEqual(delivered.reduce(0, +), 751)
        XCTAssertNil(motion.advance(dx: 1, dy: 80, at: 0))
        XCTAssertNil(motion.advance(dx: 1, dy: 80, at: .infinity))
        XCTAssertEqual(motion.advance(dx: 100, dy: -3, at: 60)?.v, -15)
        XCTAssertNil(motion.advance(dx: 0, dy: 1, at: 60.001))
        XCTAssertEqual(motion.advance(dx: 0, dy: 0, at: 60.002, ending: true)?.v, 5)
        XCTAssertEqual(motion.advance(dx: 0, dy: -500, at: 63)?.v, -480)
        XCTAssertNil(motion.advance(dx: 0, dy: 0, at: 64))
    }

    func testVeryShortStrokesDoNotTriggerActionsOnRelease() throws {
        for distance in [12, 23, 24, 25] {
            let offsets = (0...distance).map { CGFloat($0) }
            var counts = [Int]()
            for mode in Mode.allCases {
                let output = try trace(offsets, hz: 60, mode: mode)
                XCTAssertTrue(output.allSatisfy { $0.delta > 0 })
                counts.append(output.count)
            }
            XCTAssertEqual(Set(counts).count, 1)
            print("scroll-short pt=\(distance) packets=\(counts[0])")
        }
    }
}
