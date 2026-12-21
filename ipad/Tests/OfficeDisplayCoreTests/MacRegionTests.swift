#if os(macOS)
import XCTest
@testable import OfficeDisplayCore

final class MacRegionTests: XCTestCase {
    private typealias Packet = MacFrameEncoder.Encoded

    // The 320 x 256 tile area covers 20/60 tiles, too large for an F delta.
    // Keep a sharp white landmark outside it and change a single pixel on demand.
    private func picture(_ phase: Int, x: Int = 130, edit: (Int, Int)? = nil) throws -> HostPicture {
        try MacTestPicture.draw(640, 384) { context in
            context.setFillColor(gray: 1, alpha: 1)
            context.fill(CGRect(x: 592, y: 12, width: 1, height: 53))
            if let edit { context.fill(CGRect(x: edit.0, y: edit.1, width: 1, height: 1)) }
            if phase > 0 {
                context.setFillColor(red: CGFloat(phase % 3) / 3, green: CGFloat(phase % 2) / 2,
                                     blue: 0.8, alpha: 1)
                context.fill(CGRect(x: x, y: 70, width: 284, height: 187))
            }
        }
    }

    private func fresh() -> MacFrameEncoder {
        MacFrameEncoder(strategy: .auto, dictionary: true, regions: true)
    }

    @discardableResult
    private func replay(_ result: Packet?, _ decoder: PCDecoder, kind: OfficeWire.Kind,
                        version: UInt8, box: [Int]? = nil) throws -> PCFrame {
        let packet = try XCTUnwrap(result).wire
        let header = try OfficeWire.header(packet.prefix(5))
        XCTAssertEqual(header.kind, kind)
        XCTAssertEqual(header.payloadBytes, packet.count - 5)
        XCTAssertEqual(packet[5], version)
        if let box {
            let actual = stride(from: 20, through: 26, by: 2).map { Int(packet[$0]) * 256 + Int(packet[$0+1]) }
            XCTAssertEqual(actual, box)
            XCTAssertThrowsError(try PCDecoder(dictionary: true).decode(header.kind, packet.dropFirst(5)))
        }
        return try XCTUnwrap(decoder.decode(header.kind, packet.dropFirst(5)))
    }

    private func exact(_ encoder: MacFrameEncoder, _ decoder: PCDecoder) async throws {
        let base = try picture(0)
        try replay(try await encoder.encode(base, sequence: 1, at: 0), decoder, kind: .visual, version: 1)
        let quiet = try await encoder.encode(base, sequence: 2, at: 0.1)
        XCTAssertNil(quiet)
        let result = try await encoder.encode(base, sequence: 2, at: 1)
        let image = try replay(result, decoder, kind: .tiles, version: 1)
        XCTAssertEqual(result?.patches, 60)
        XCTAssertEqual(try MacTestPicture.rgba(image.image), try MacTestPicture.rgba(base.image))
    }

    func testWindowMovesAndSinglePixelDamageEventuallyForcesFullAVC() async throws {
        let encoder = fresh(), decoder = PCDecoder(dictionary: true, regions: true)
        try await exact(encoder, decoder)
        let preview = try await encoder.encode(picture(1), sequence: 3, at: 2)
        let v = try replay(preview, decoder, kind: .visual, version: 2, box: [128, 64, 320, 256])
        let first = try await encoder.encode(picture(2), sequence: 4, at: 2.1)
        let h = try replay(first, decoder, kind: .h264, version: 3, box: [128, 64, 320, 256])
        let moved = try await encoder.encode(picture(3, x: 189), sequence: 5, at: 2.2,
                                             deltaLimit: 64000, videoLimit: 64000)
        let move = try replay(moved, decoder, kind: .h264, version: 3, box: [128, 64, 384, 256])
        let extended = try await encoder.encode(picture(4, x: 189, edit: (80, 80)), sequence: 6, at: 2.3)
        let edit = try replay(extended, decoder, kind: .h264, version: 3, box: [64, 64, 448, 256])
        for f in [v, h, move, edit] {
            let rgb = try MacTestPicture.rgba(f.image)
            XCTAssertEqual(rgb[(12 * 640 + 592) * 4], 255)
            XCTAssertEqual(rgb[(12 * 640 + 591) * 4], 0)
            XCTAssertGreaterThan(rgb[(90 * 640 + 200) * 4 + 2], 150)
        }
        let full = try await encoder.encode(picture(5, x: 189, edit: (0, 0)), sequence: 7, at: 2.4)
        try replay(full, decoder, kind: .h264, version: 1)
        let next = try await encoder.encode(picture(6, x: 189), sequence: 8, at: 2.5)
        try replay(next, decoder, kind: .h264, version: 1)
    }

    func testLateSinglePixelCanWidenEitherSideOfAnExistingDamageRegion() async throws {
        // Rows before y=70 are identical. After the window, a matching left
        // margin no longer proves the rest of the row is unchanged.
        for (x, origin) in [(448, 128), (127, 64)] {
            let encoder = fresh(), decoder = PCDecoder(dictionary: true, regions: true)
            try await exact(encoder, decoder)
            let frame = try picture(1, edit: (x, 319))
            let preview = try await encoder.encode(frame, sequence: 3, at: 2)
            try replay(preview, decoder, kind: .visual, version: 2, box: [origin, 64, 384, 256])
            let pending = try await encoder.encode(frame, sequence: 4, at: 2.2)
            XCTAssertNil(pending)
            let repair = try await encoder.encode(frame, sequence: 4, at: 2.8)
            let restored = try replay(repair, decoder, kind: .tiles, version: 1)
            XCTAssertEqual(try MacTestPicture.rgba(restored.image), try MacTestPicture.rgba(frame.image))
        }
    }

    func testOnlyDamagedTilesAreRepairedAfterJPEGAndAVC() async throws {
        for video in [false, true] {
            let encoder = fresh(), decoder = PCDecoder(dictionary: true, regions: true)
            try await exact(encoder, decoder)
            let result = try await encoder.encode(picture(1), sequence: 3, at: 2)
            let v = try replay(result, decoder, kind: .visual, version: 2)
            let before = try MacTestPicture.rgba(v.image)
            var sequence: UInt32 = 4
            if video {
                let h = try await encoder.encode(picture(2), sequence: sequence, at: 2.1)
                try replay(h, decoder, kind: .h264, version: 3)
                sequence += 1
            }
            let final = try picture(video ? 2 : 1)
            let started = try await encoder.encode(final, sequence: sequence, at: 2.2)
            XCTAssertNil(started)
            let repair = try await encoder.encode(final, sequence: sequence, at: 2.8)
            XCTAssertEqual(repair?.isRepair, true)
            XCTAssertEqual(repair?.patches, 20)
            let restored = try replay(repair, decoder, kind: .tiles, version: 1)
            XCTAssertEqual(try MacTestPicture.rgba(restored.image), try MacTestPicture.rgba(final.image))
            XCTAssertEqual(try MacTestPicture.rgba(v.image), before)
            let idle = try await encoder.encode(final, sequence: sequence + 1, at: 4)
            XCTAssertNil(idle)
            let again = try await encoder.encode(picture(3), sequence: sequence + 1, at: 4.1)
            try replay(again, decoder, kind: .visual, version: 2, box: [128, 64, 320, 256])
        }
    }

    func testRejectedVideoDoesNotEnlargeTheDamageOrAdvanceTheDecoder() async throws {
        let encoder = fresh(), decoder = PCDecoder(dictionary: true, regions: true)
        try await exact(encoder, decoder)
        try replay(try await encoder.encode(picture(1), sequence: 3, at: 2), decoder, kind: .visual, version: 2)
        try replay(try await encoder.encode(picture(2), sequence: 4, at: 2.1), decoder, kind: .h264, version: 3)
        do {
            _ = try await encoder.encode(picture(3, edit: (0, 0)), sequence: 5, at: 2.2,
                                         deltaLimit: 24, videoLimit: 24)
            XCTFail("Video exceeded available credit")
        } catch is MacFrameEncoder.NeedsDrain {}
        let freshIDR = try await encoder.encode(picture(4), sequence: 5, at: 2.3)
        XCTAssertEqual(freshIDR?.wire[6], 3)
        try replay(freshIDR, decoder, kind: .h264, version: 3, box: [128, 64, 320, 256])
        await encoder.reconfigure(rate: .kbps2048, strategy: .auto)
        let repriced = try await encoder.encode(picture(5), sequence: 6, at: 2.4)
        try replay(repriced, decoder, kind: .visual, version: 2, box: [128, 64, 320, 256])
        let resized = try MacTestPicture.draw(638, 385)
        try replay(try await encoder.encode(resized, sequence: 7, at: 3), decoder, kind: .visual, version: 1)
        try replay(try await encoder.encode(picture(1), sequence: 8, at: 4), decoder, kind: .visual, version: 1)
        try replay(try await encoder.encode(picture(2), sequence: 9, at: 5), decoder, kind: .visual, version: 1)
    }

    func testRepairBudgetExhaustionDoesNotCertifyPhotographicTiles() async throws {
        let encoder = fresh(), decoder = PCDecoder(dictionary: true, regions: true)
        let base = try MacTestPicture.texture(640, 384)
        try replay(try await encoder.encode(base, sequence: 1, at: 0), decoder, kind: .visual, version: 1)
        _ = try await encoder.encode(base, sequence: 2, at: 0.1)
        let partial = try await encoder.encode(base, sequence: 2, at: 1)
        let restored = try replay(partial, decoder, kind: .tiles, version: 1)
        XCTAssertLessThan(try XCTUnwrap(partial).patches, 60)
        XCTAssertNotEqual(try MacTestPicture.rgba(restored.image), try MacTestPicture.rgba(base.image))
        let stopped = try await encoder.encode(base, sequence: 3, at: 2)
        XCTAssertNil(stopped)
        let change = try MacTestPicture.draw(640, 384, cursor: base.cursor) { context in
            context.resetClip()
            context.translateBy(x: 0, y: 384)
            context.scaleBy(x: 1, y: -1)
            context.draw(base.image, in: CGRect(x: 0, y: 0, width: 640, height: 384))
            context.setFillColor(gray: 1, alpha: 1)
            context.fill(CGRect(x: 128, y: 64, width: 320, height: 256))
        }
        let changed = try await encoder.encode(change, sequence: 3, at: 3)
        try replay(changed, decoder, kind: .visual, version: 1)
    }

    func testUnusedAVCRasterIsPlainAndNeverPaintedEvenAtOddScreenEdges() async throws {
        let encoder = fresh(), decoder = PCDecoder(dictionary: true, regions: true)
        func edge(_ phase: Int) throws -> HostPicture {
            try MacTestPicture.draw(577, 321) { c in
                c.setFillColor(gray: 1, alpha: 1)
                c.fill(CGRect(x: 0, y: 0, width: 577, height: 321))
                if phase != 0 {
                    c.setFillColor(red: phase == 1 ? 1 : 0, green: 0, blue: phase == 1 ? 0 : 1, alpha: 1)
                    c.fill(CGRect(x: 320, y: 128, width: 257, height: 193))
                }
            }
        }
        let base = try edge(0)
        try replay(try await encoder.encode(base, sequence: 1, at: 0), decoder, kind: .visual, version: 1)
        _ = try await encoder.encode(base, sequence: 2, at: 0.1)
        try replay(try await encoder.encode(base, sequence: 2, at: 1), decoder, kind: .tiles, version: 1)
        let box = [320, 128, 257, 193]
        let jpeg = try await encoder.encode(edge(1), sequence: 3, at: 2)
        try replay(jpeg, decoder, kind: .visual, version: 2, box: box)
        let h = try await encoder.encode(edge(2), sequence: 4, at: 2.1)
        let image = try replay(h, decoder, kind: .h264, version: 3, box: box)
        let unit = try AVCAccessUnit(XCTUnwrap(h).wire.dropFirst(32))
        let video = try PCVideoDecoder(unit: unit, width: 577, height: 321)
        let raw = try MacTestPicture.rgba(video.decode(unit, width: 577, height: 321))
        let shown = try MacTestPicture.rgba(image.image)
        let corner = 4 * (577 * 321 - 1)
        XCTAssertLessThan(raw[0], 20)
        XCTAssertEqual(shown[0], 255)
        XCTAssertGreaterThan(raw[corner+2], 200)
        XCTAssertGreaterThan(shown[corner+2], 200)
        XCTAssertLessThan(shown[corner], 40)
        XCTAssertEqual(shown[(127 * 577 + 576) * 4], 255)
        XCTAssertEqual(shown[(320 * 577 + 319) * 4], 255)
        let entire = try MacTestPicture.motion(4, width: 577, height: 321)
        let full = try await encoder.encode(entire, sequence: 5, at: 2.2)
        let visible = try replay(full, decoder, kind: .h264, version: 1)
        let restored = try MacTestPicture.rgba(visible.image)
        XCTAssertGreaterThan(restored[0], 130)
        XCTAssertGreaterThan(restored[corner+2], 130)
    }

    func testDefaultDictionaryAndExplicitVideoRemainFullFrame() async throws {
        for encoder in [MacFrameEncoder(strategy: .auto, dictionary: true),
                        MacFrameEncoder(strategy: .video, dictionary: true, regions: true)] {
            let decoder = PCDecoder(dictionary: true)
            try await exact(encoder, decoder)
            let first = try await encoder.encode(picture(1), sequence: 3, at: 2)
            let kind = try OfficeWire.header(XCTUnwrap(first).wire.prefix(5)).kind
            XCTAssertTrue(kind == .visual || kind == .h264)
            try replay(first, decoder, kind: kind, version: 1)
            try replay(try await encoder.encode(picture(2), sequence: 4, at: 2.1), decoder, kind: .h264, version: 1)
        }
    }
}
#endif
