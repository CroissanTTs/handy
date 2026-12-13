#if os(macOS)
import XCTest
@testable import OfficeDisplayCore

final class MacFrameWindowTests: XCTestCase {
    func testWriteAndAckMustBothFinishInEitherOrder() throws {
        var window = MacFrameWindow()
        XCTAssertThrowsError(try window.acknowledge(0))
        try window.sent(start: 10, now: 10, bytes: 1024, rateKbps: 4096)
        XCTAssertThrowsError(try window.acknowledge(2))
        XCTAssertFalse(try window.acknowledge(1))
        XCTAssertThrowsError(try window.acknowledge(1))
        XCTAssertThrowsError(try window.sent(start: 11, now: 11, bytes: 1024, rateKbps: 4096))
        XCTAssertTrue(window.written())
        XCTAssertFalse(window.written())
        try window.sent(start: 12, now: 12, bytes: 1024, rateKbps: 4096)
        XCTAssertFalse(window.written())
        XCTAssertThrowsError(try window.acknowledge(1))
        XCTAssertThrowsError(try window.acknowledge(nil))
        XCTAssertThrowsError(try window.sent(start: 13, now: 13, bytes: 1024, rateKbps: 4096))
        XCTAssertTrue(try window.acknowledge(2))
        XCTAssertThrowsError(try window.acknowledge(2))
        XCTAssertEqual(window.sequence, 2)
    }

    func testPacingChargesEncodedBytesAndCountsTimeSpentWaiting() throws {
        var window = MacFrameWindow()
        XCTAssertEqual(window.remaining(at: 0), 0)
        try window.sent(start: 1, now: 1.01, bytes: 1024, rateKbps: 4096)
        XCTAssertEqual(window.remaining(at: 1.02), 1.0 / 24 - 0.02, accuracy: 0.000001)
        XCTAssertEqual(window.remaining(at: 1.09), 0)
        XCTAssertFalse(window.written())
        XCTAssertTrue(try window.acknowledge(1))
        try window.sent(start: 2, now: 2.2, bytes: 32000, rateKbps: 256)
        XCTAssertEqual(window.remaining(at: 2.5), 0.7, accuracy: 0.000001)
        XCTAssertFalse(window.written())
        XCTAssertTrue(try window.acknowledge(2))
        XCTAssertFalse(try window.skipped(start: 4, now: 4))
        XCTAssertEqual(window.remaining(at: 4), 0.125)
    }

    func testIdleKeepaliveDoesNotConsumeASequenceOrMaskAStuckFrame() throws {
        var window = MacFrameWindow()
        XCTAssertThrowsError(try window.skipped(start: 1, now: 1))
        try window.sent(start: 1, now: 1, bytes: 1024, rateKbps: 4096)
        XCTAssertThrowsError(try window.skipped(start: 3, now: 3))
        XCTAssertFalse(try window.acknowledge(1))
        XCTAssertThrowsError(try window.skipped(start: 4, now: 4))
        XCTAssertTrue(window.written())
        XCTAssertFalse(window.idlePong())
        XCTAssertFalse(try window.skipped(start: 3, now: 3))
        XCTAssertTrue(try window.skipped(start: 4, now: 4))
        XCTAssertTrue(window.idlePong())
        XCTAssertFalse(window.idlePong())
        XCTAssertThrowsError(try window.acknowledge(1))
        XCTAssertTrue(try window.skipped(start: 8, now: 8))
        XCTAssertEqual(window.sequence, 1)
        try window.sent(start: 9, now: 9, bytes: 19, rateKbps: 256)
        XCTAssertEqual(window.sequence, 2)
        XCTAssertFalse(window.idlePong())
        XCTAssertFalse(window.written())
        XCTAssertTrue(try window.acknowledge(2))
        XCTAssertFalse(window.idlePong())
    }

    @MainActor
    func testIdenticalCanvasUsesCursorPacketThenResetsOnChange() async throws {
        let pattern = SyntheticDesktop(compact: true)
        let picture = try pattern.capture()
        let encoder = MacFrameEncoder()
        func frame(_ picture: HostPicture, _ number: UInt32) async throws -> MacFrameEncoder.Encoded {
            let packet = try await encoder.encode(picture, sequence: number)
            return try XCTUnwrap(packet)
        }
        let first = try await frame(picture, 1)
        let second = try await frame(HostPicture(image: picture.image, cursor: CGPoint(x: 44, y: 11)), 2)
        let third = try await frame(HostPicture(image: picture.image, cursor: nil), 3)
        let fourth = try await frame(pattern.capture(), 4)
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
