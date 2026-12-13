#if os(macOS)
import XCTest
@testable import OfficeDisplayCore

final class MacFrameWindowTests: XCTestCase {
    func testWriteAndAckMustBothFinishInEitherOrder() throws {
        var window = MacFrameWindow()
        XCTAssertThrowsError(try window.acknowledge(0))
        try window.sent(start: 10, now: 10, bytes: 1024, rateKbps: 4096, idle: false)
        XCTAssertThrowsError(try window.acknowledge(2))
        XCTAssertFalse(try window.acknowledge(1))
        XCTAssertThrowsError(try window.acknowledge(1))
        XCTAssertThrowsError(try window.sent(start: 11, now: 11, bytes: 1024, rateKbps: 4096, idle: false))
        XCTAssertTrue(window.written())
        XCTAssertFalse(window.written())
        try window.sent(start: 12, now: 12, bytes: 1024, rateKbps: 4096, idle: false)
        XCTAssertFalse(window.written())
        XCTAssertThrowsError(try window.acknowledge(1))
        XCTAssertThrowsError(try window.acknowledge(nil))
        XCTAssertThrowsError(try window.sent(start: 13, now: 13, bytes: 1024, rateKbps: 4096, idle: false))
        XCTAssertTrue(try window.acknowledge(2))
        XCTAssertThrowsError(try window.acknowledge(2))
        XCTAssertEqual(window.sequence, 2)
    }

    func testPacingChargesEncodedBytesAndCountsTimeSpentWaiting() throws {
        var window = MacFrameWindow()
        XCTAssertEqual(window.remaining(at: 0), 0)
        try window.sent(start: 1, now: 1.01, bytes: 1024, rateKbps: 4096, idle: false)
        XCTAssertEqual(window.remaining(at: 1.02), 1.0 / 24 - 0.02, accuracy: 0.000001)
        XCTAssertEqual(window.remaining(at: 1.09), 0)
        XCTAssertFalse(window.written())
        XCTAssertTrue(try window.acknowledge(1))
        try window.sent(start: 2, now: 2.2, bytes: 32000, rateKbps: 256, idle: false)
        XCTAssertEqual(window.remaining(at: 2.5), 0.7, accuracy: 0.000001)
        XCTAssertFalse(window.written())
        XCTAssertTrue(try window.acknowledge(2))
        try window.sent(start: 4, now: 4, bytes: 19, rateKbps: 256, idle: true)
        XCTAssertEqual(window.remaining(at: 4), 0.125)
    }

    @MainActor
    func testIdenticalCanvasUsesCursorPacketThenResetsOnChange() throws {
        let pattern = SyntheticDesktop(compact: true)
        let picture = try pattern.capture()
        let first = try picture.packet(sequence: 1, previous: nil)
        let second = try HostPicture(image: picture.image, cursor: CGPoint(x: 44, y: 11))
            .packet(sequence: 2, previous: first.jpeg)
        let third = try HostPicture(image: picture.image, cursor: nil).packet(sequence: 3, previous: second.jpeg)
        let fourth = try pattern.capture().packet(sequence: 4, previous: third.jpeg)
        XCTAssertFalse(first.cursorOnly)
        XCTAssertTrue(second.cursorOnly)
        XCTAssertTrue(third.cursorOnly)
        XCTAssertFalse(fourth.cursorOnly)
        let decoder = PCDecoder()
        var frames = [PCFrame]()
        for packet in [first, second, third, fourth] {
            let header = try OfficeWire.header(packet.wire.prefix(5))
            XCTAssertEqual(packet.wire.count, header.payloadBytes + 5)
            if packet.cursorOnly { XCTAssertEqual(packet.wire.count, 24) }
            frames.append(try XCTUnwrap(decoder.decode(header.kind, packet.wire.dropFirst(5))))
        }
        XCTAssertTrue(frames[0].image === frames[1].image)
        XCTAssertEqual(frames[1].x, 44)
        XCTAssertEqual(frames[1].y, 11)
        XCTAssertFalse(frames[2].visible)
        XCTAssertFalse(frames[2].image === frames[3].image)
    }
}
#endif
