import XCTest
@testable import OfficeDisplayCore

final class PCMobileCursorTests: XCTestCase {
    func testOldFramesCannotReverseSlowMovementAndHostCanRegainCursor() {
        var pointer = PCMobileCursor()
        pointer.observe(width: 100, height: 100, cursor: .init(30, 10), at: 0)
        for i in 1...50 {
            let t = Double(i) / 8
            XCTAssertEqual(pointer.route(.relative(0, 1), hover: true, at: t), .move(30, 10 + i))
            pointer.observe(width: 100, height: 100, cursor: .init(30, 10 + i / 2), at: t + 0.025)
            XCTAssertEqual(pointer.position, .init(30, 10 + i))
        }
        pointer.observe(width: 100, height: 100, cursor: .init(30, 37), at: 6.9)
        XCTAssertEqual(pointer.position, .init(30, 60))
        pointer.observe(width: 100, height: 100, cursor: .init(41, 5), at: 7.0)
        XCTAssertEqual(pointer.position, .init(41, 5))
        XCTAssertEqual(pointer.route(.relative(0, -1), hover: true, at: 7.2), .move(41, 4))
        pointer.observe(width: 100, height: 100, cursor: nil, at: 9.3)
        XCTAssertNil(pointer.position)
    }

    func testLocalHoverIsSilentUntilActionAndKeepsDragAcrossEchoes() {
        var pointer = PCMobileCursor()
        pointer.observe(width: 1600, height: 900, cursor: .init(300, 200), at: 1)
        XCTAssertNil(pointer.route(.relative(1, 1), hover: false, at: 2))
        pointer.observe(width: 1600, height: 900, cursor: .init(50, 510), at: 25)
        XCTAssertEqual(pointer.position, .init(301, 201))
        XCTAssertEqual(pointer.route(.scroll(120, 0), hover: false, at: 26),
                       .scrollAt(x: 301, y: 201, vertical: 120, horizontal: 0))
        XCTAssertEqual(pointer.route(.button(1, true), hover: false, at: 27), .click(301, 201, 1, true))
        XCTAssertEqual(pointer.route(.relative(2, 2), hover: false, at: 28), .move(303, 203))
        XCTAssertEqual(pointer.route(.button(1, false), hover: false, at: 29), .click(303, 203, 1, false))
        XCTAssertNil(pointer.route(.move(320, 190), hover: false, at: 30))
        XCTAssertEqual(pointer.route(.click(320, 190, 3, true), hover: false, at: 31), .click(320, 190, 3, true))
        XCTAssertEqual(pointer.route(.move(322, 192), hover: false, at: 32), .move(322, 192))
        pointer.release()
        XCTAssertNil(pointer.route(.move(330, 193), hover: false, at: 33))
        pointer.reset()
        XCTAssertEqual(pointer.position, .init(50, 510))
    }

    func testEdgesResizeAndUnrelatedInput() {
        var pointer = PCMobileCursor()
        pointer.observe(width: 1024, height: 768, cursor: nil, at: 1)
        XCTAssertEqual(pointer.route(.relative(0, 1), hover: true, at: 2), .move(512, 385))
        XCTAssertEqual(pointer.route(.relative(Int.min, Int.max), hover: true, at: 3), .move(0, 767))
        XCTAssertNil(pointer.route(.relative(-1, 1), hover: true, at: 4))
        XCTAssertNil(pointer.route(.move(1024, 767), hover: true, at: 5))
        pointer.observe(width: 800, height: 600, cursor: .init(10, 50), at: 5.02)
        XCTAssertEqual(pointer.position, .init(10, 50))
        XCTAssertEqual(pointer.route(.key(91, true), hover: false, at: 6), .key(91, true))
        XCTAssertEqual(pointer.route(.text("测试"), hover: false, at: 7), .text("测试"))
    }
}
