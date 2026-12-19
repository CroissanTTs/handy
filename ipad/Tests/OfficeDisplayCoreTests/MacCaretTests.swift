#if os(macOS)
import XCTest
@testable import OfficeDisplayCore

final class MacCaretTests: XCTestCase {
    private func geometry(_ limit: MacCaptureLimit = .native) throws -> MacCaptureGeometry {
        try XCTUnwrap(MacCaptureGeometry(displayID: 5, bounds: CGRect(x: -400, y: 37, width: 1440, height: 900),
                                          pixelWidth: 2880, pixelHeight: 1800, limit: limit))
    }

    func testRetinaScaleWrapAndDisplayEdges() throws {
        let screen = try geometry(), smaller = try geometry(.balanced)
        let cursor = CGRect(x: 100.5, y: 107, width: 0, height: 13.5)
        XCTAssertEqual(screen.caretPixels(cursor), [1001, 140, 27])
        XCTAssertEqual(smaller.caretPixels(cursor), [500, 70, 14])
        XCTAssertEqual(smaller.caretPixels(CGRect(x: -400, y: 121, width: 1, height: 14)), [0, 84, 14])
        XCTAssertEqual(screen.caretPixels(CGRect(x: 1039.5, y: 925, width: 0, height: 12)), [2879, 1776, 24])
        for rect in [CGRect(x: 1040, y: 50, width: 0, height: 10),
                     CGRect(x: -403, y: 50, width: 1, height: 6),
                     CGRect(x: 0, y: 36, width: 1, height: 14),
                     CGRect(x: 0, y: 926, width: 1, height: 12),
                     CGRect(x: 0, y: 50, width: 0, height: 129),
                     CGRect(x: 0, y: 50, width: 20, height: 12),
                     CGRect(x: 0, y: 50, width: 0, height: 0),
                     CGRect(x: CGFloat.nan, y: 50, width: 0, height: 20), .null, .infinite] {
            XCTAssertNil(screen.caretPixels(rect))
        }
    }

    @MainActor
    func testOnlyNewPaintAfterEditingWithOneOutstandingReadAndNoStaleReply() async throws {
        let mapping = try geometry(.balanced)
        let feedback = MacCaretFeedback()
        var reads = 0, hints = [[Int]](), permitted = true, hold = false
        var result: CGRect? = CGRect(x: 2, y: 40, width: 0, height: 12)
        let source = MacCaretSource(available: { _ in permitted }, read: { _ in
            reads += 1
            while hold { await Task.yield() }
            return result
        })
        var time = ContinuousClock.now
        func paint(_ number: UInt32) async {
            feedback.paint(sequence: number, geometry: mapping, now: time,
                           provider: { source }, send: { hints.append($0) })
            for _ in 0..<8 { await Task.yield() }
        }
        await paint(11)
        feedback.input(.move(3, 8), after: 11, now: time)
        await paint(12)
        feedback.input(.click(3, 8, 1, true), after: .max, now: time)
        await paint(.max)
        XCTAssertEqual(reads, 0)
        await paint(0)
        XCTAssertEqual(hints, [[402, 3, 12]])
        await paint(1)
        XCTAssertEqual(reads, 1)
        time += .milliseconds(130)
        await paint(2)
        XCTAssertEqual(reads, 2)
        XCTAssertEqual(hints.count, 1)
        result = nil
        time += .milliseconds(130)
        await paint(3)
        result = CGRect(x: 2, y: 40, width: 0, height: 12)
        time += .milliseconds(130)
        await paint(4)
        XCTAssertEqual(hints.count, 2)
        result = CGRect(x: 4, y: 51, width: 0, height: 15)
        hold = true
        time += .milliseconds(130)
        await paint(5)
        time += .milliseconds(130)
        await paint(6)
        XCTAssertEqual(reads, 5)
        permitted = false
        hold = false
        for _ in 0..<10 { await Task.yield() }
        XCTAssertEqual(hints.count, 2)
        permitted = true
        time += .seconds(5)
        await paint(7)
        XCTAssertEqual(reads, 5)
        feedback.input(.text("合成"), after: 7, now: time)
        hold = true
        await paint(8)
        feedback.reset()
        hold = false
        time += .milliseconds(130)
        await paint(9)
        XCTAssertEqual(hints.count, 2)
        feedback.input(.key(28, true), after: 9, now: time)
        await paint(10)
        XCTAssertEqual(hints.last, [404, 14, 15])
    }
}
#endif
