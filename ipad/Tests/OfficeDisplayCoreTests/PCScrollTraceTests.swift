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

    private func trace(_ offsets: [CGFloat], hz: Int, mode: Mode, horizontal: Bool = false) throws -> [Output] {
        let view = try XCTUnwrap(DesktopViewport(desktopWidth: 600, desktopHeight: 600, in: area))
        var pad = PCFullScreenPad(bounds: area, role: mode == .control ? .control : .desktop,
                                  viewport: mode == .control ? nil : view)
        var direct = PCTouchGesture(surface: .desktop(width: 600, height: 600), bounds: area)
        var events = [Output]()
        var anchor: CGPoint?
        for (i, offset) in offsets.enumerated() {
            let dx: CGFloat = horizontal ? offset : 0, dy: CGFloat = horizontal ? 0 : offset
            let points = [CGPoint(x: 180 + dx, y: 220 + dy), CGPoint(x: 260 + dx, y: 220 + dy)]
            let ending = i == offsets.count - 1
            let inputs = mode == .touch ? direct.sample(points, ending: ending) :
                pad.sample(points, at: Double(i) / Double(hz), ending: ending)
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

    func testFirstWheelAndReversalAtKnownSampleOffsets() throws {
        for hz in [60, 120] {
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

    // Research comparator only. Keep Apple's two-contact arbitration and
    // the existing 120 units / 24 pt gain, then quantize to signed units.
    // A 60 Hz packet budget prevents a 120 Hz panel doubling traffic.
    private func fineTrace(_ offsets: [CGFloat], hz: Int) -> [Output] {
        let a = CGPoint(x: 180, y: 220), b = CGPoint(x: 260, y: 220)
        var active = false, sent = 0
        var samples = [Output]()
        for (tick, distance) in offsets.enumerated() {
            if !active {
                let intent = PCTwoFingerIntent(from: a, b, to: CGPoint(x: a.x, y: a.y + distance),
                                                CGPoint(x: b.x, y: b.y + distance))
                if intent == .pinch { break }
                active = intent == .scroll
            }
            guard active, tick.isMultiple(of: hz / 60) || tick == offsets.count - 1 else { continue }
            let target = Int(distance * 5)
            if target != sent {
                samples.append(Output(sample: tick, delta: target - sent))
                sent = target
            }
        }
        return samples
    }

    func testCompareQuantizationOnTheSameSyntheticPath() throws {
        for hz in [60, 120] {
            for speed in [60, 120, 240, 480, 960] {
                let turn = 112 * hz / speed
                let path = (0...turn).map { CGFloat($0) * CGFloat(speed) / CGFloat(hz) }
                let both = path + Array(path.dropLast().reversed())
                let old = try trace(both, hz: hz, mode: .mouse)
                let fine = fineTrace(both, hz: hz)
                let a = try XCTUnwrap(fine.first)
                let b = try XCTUnwrap(fine.first { $0.delta < 0 })
                let before = fine.filter { $0.sample <= turn }
                XCTAssertEqual(before.map(\.delta).reduce(0, +), 560)
                XCTAssertEqual(fine.map(\.delta).reduce(0, +), 0)
                XCTAssertTrue(fine.allSatisfy { ($0.sample <= turn) == ($0.delta > 0) })
                XCTAssertLessThanOrEqual(a.sample, try XCTUnwrap(old.first).sample)
                XCTAssertLessThanOrEqual(b.sample, try XCTUnwrap(old.first { $0.delta < 0 }).sample)
                XCTAssertTrue(zip(fine, fine.dropFirst()).allSatisfy { $1.sample - $0.sample >= hz / 60 })
                func bytes(_ outputs: [Output]) throws -> Int {
                    try outputs.reduce(0) { try $0 + PCInput.scroll($1.delta, 0).packet(.desktop).count }
                }
                func ms(_ ticks: Int) -> String { String(format: "%.1f", Double(ticks) * 1000 / Double(hz)) }
                print("scroll-model hz=\(hz) pt/s=\(speed) first_ms=\(ms(a.sample)) " +
                      "reverse_ms=\(ms(b.sample - turn)) first_250ms=\(before.filter { 4 * $0.sample <= hz }.count) " +
                      "out_packets=\(before.count) old_up_B=\(try bytes(old)) fine_up_B=\(try bytes(fine))")
            }
        }
        XCTAssertTrue(fineTrace([0, 1, 4, 6, 7, 3, 0], hz: 60).isEmpty)
        let fractions: [CGFloat] = [0, 8, 8.1, 8.2, 8.3, 8.2, 8.1, 8, 0]
        XCTAssertEqual(fineTrace(fractions, hz: 60).map(\.delta).reduce(0, +), 0)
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
