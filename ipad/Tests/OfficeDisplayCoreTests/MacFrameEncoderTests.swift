#if os(macOS)
import XCTest
@testable import OfficeDisplayCore

final class MacFrameEncoderTests: XCTestCase {
    private typealias Packet = MacFrameEncoder.Encoded

    private func encode(_ encoder: MacFrameEncoder, _ sequence: UInt32,
                        _ picture: HostPicture) async throws -> Packet {
        let result = try await encoder.encode(picture, sequence: sequence)
        return try XCTUnwrap(result)
    }

    @discardableResult
    private func decode(_ packet: Packet, _ decoder: PCDecoder, _ kind: OfficeWire.Kind,
                        _ sequence: UInt32) throws -> PCFrame {
        let header = try OfficeWire.header(packet.wire.prefix(5))
        XCTAssertEqual(header.kind, kind)
        XCTAssertEqual(header.payloadBytes, packet.wire.count - 5)
        XCTAssertEqual(packet.wire[6], kind == .tiles ? 2 : 3)
        let frame = try XCTUnwrap(decoder.decode(kind, packet.wire.dropFirst(5)))
        XCTAssertEqual(frame.sequence, sequence)
        return frame
    }

    private func rgb(_ image: CGImage) throws -> Data {
        let space = try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB))
        let canvas = try XCTUnwrap(CGContext(data: nil, width: image.width, height: image.height,
            bitsPerComponent: 8, bytesPerRow: image.width * 4, space: space,
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue))
        canvas.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
        return Data(bytes: try XCTUnwrap(canvas.data), count: image.height * canvas.bytesPerRow)
    }

    func testEdgeTileColorsOrientationReferencesAndSequenceWrap() async throws {
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let first = try await encode(encoder, .max - 1, MacTestPicture.sample(1))
        try decode(first, decoder, .visual, .max - 1)
        let second = try await encode(encoder, .max, MacTestPicture.sample(2))
        XCTAssertEqual(second.patches, 2)
        XCTAssertEqual(second.references, 0)
        let prior = try decode(second, decoder, .tiles, .max)
        let third = try await encode(encoder, 0, MacTestPicture.sample(3))
        XCTAssertEqual(third.patches, 1)
        XCTAssertEqual(third.references, 1)
        XCTAssertEqual(third.wire.count, 40)
        let current = try decode(third, decoder, .tiles, 0)
        XCTAssertEqual(try rgb(prior.image), try rgb(MacTestPicture.sample(2).image))
        XCTAssertEqual(try rgb(current.image), try rgb(MacTestPicture.sample(3).image))
    }

    func testFreshBuffersAndOnlyVisibleCursorChangesProduceMedia() async throws {
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let first = try await encode(encoder, 1, MacTestPicture.sample(1))
        let base = try decode(first, decoder, .visual, 1)
        for point in [nil, CGPoint(x: -1, y: 0), CGPoint(x: 259, y: 0),
                      CGPoint(x: 0, y: 131), CGPoint(x: CGFloat.nan, y: 1)] {
            let skipped = try await encoder.encode(MacTestPicture.sample(1, cursor: point), sequence: 2)
            XCTAssertNil(skipped)
        }
        let moved = try await encode(encoder, 2, MacTestPicture.sample(1, cursor: CGPoint(x: 258.8, y: 130.1)))
        let cursor = try decode(moved, decoder, .tiles, 2)
        XCTAssertTrue(moved.cursorOnly)
        XCTAssertTrue(cursor.image === base.image)
        XCTAssertEqual([cursor.x, cursor.y], [258, 130])
        let unchanged = try await encoder.encode(MacTestPicture.sample(1, cursor: CGPoint(x: 258, y: 130)), sequence: 3)
        XCTAssertNil(unchanged)
        let hidden = try await encode(encoder, 3, MacTestPicture.sample(1))
        XCTAssertTrue(hidden.cursorOnly)
        XCTAssertFalse(try decode(hidden, decoder, .tiles, 3).visible)
    }

    func testLargeChangesAndResizeDiscardReferences() async throws {
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let base = try MacTestPicture.sample(1), stripe = try MacTestPicture.sample(2)
        let white = try MacTestPicture.draw { canvas in
            canvas.setFillColor(gray: 1, alpha: 1)
            canvas.fill(CGRect(x: 0, y: 0, width: 259, height: 131))
        }
        for (i, picture) in [base, stripe, white, base, stripe, try MacTestPicture.draw(131, 259), base, stripe].enumerated() {
            let number = UInt32(i + 1)
            let packet = try await encode(encoder, number, picture)
            let incremental = [2, 5, 8].contains(number)
            XCTAssertEqual(packet.references, 0)
            XCTAssertEqual(packet.patches, incremental ? 2 : 0)
            let frame = try decode(packet, decoder, incremental ? .tiles : .visual, number)
            XCTAssertEqual(frame.image.width, picture.image.width)
            XCTAssertEqual(frame.image.height, picture.image.height)
        }
    }

    func testCacheWrapOverwritesOldSlotAndPreservesCurrentReference() async throws {
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        var wire = Data()
        // Black base, one green band, then 258 distinct colors in a single tile.
        // Revisit the evicted first color and the still-resident last color.
        for (i, color) in ([0, 0] + Array(1...258) + [1, 258]).enumerated() {
            let picture = try MacTestPicture.draw(1024, 1024) { canvas in
                if i > 0 {
                    canvas.setFillColor(red: 0, green: 1, blue: 0, alpha: 1)
                    canvas.fill(CGRect(x: 0, y: 0, width: 1024, height: 256))
                }
                if color > 0 {
                    canvas.setFillColor(red: CGFloat(color & 255) / 255, green: CGFloat(color >> 8) / 255,
                                        blue: 1, alpha: 1)
                    canvas.fill(CGRect(x: 960, y: 960, width: 64, height: 64))
                }
            }
            let sequence = UInt32(i + 1)
            let packet = try await encode(encoder, sequence, picture)
            if i == 1 {
                // Exactly 64 tiles and a quarter of the canvas. One PNG supplies all references.
                XCTAssertEqual(packet.patches, 64)
                XCTAssertEqual(packet.references, 63)
            } else {
                XCTAssertEqual(packet.patches, i == 0 ? 0 : 1)
                XCTAssertEqual(packet.references, i == 261 ? 1 : 0)
            }
            let frame = try decode(packet, decoder, i == 0 ? .visual : .tiles, sequence)
            if i < 2 || i >= 256 { XCTAssertEqual(try rgb(frame.image), try rgb(picture.image)) }
            wire.append(packet.wire)
        }
        // Optional offline replay. Only generated pixels and framing, no live session data.
        if let directory = ProcessInfo.processInfo.environment["HANDY_CACHE_TEST_DIR"] {
            let url = URL(fileURLWithPath: directory).appendingPathComponent("synthetic-cache.bin")
            try wire.write(to: url, options: .withoutOverwriting)
        }
    }

    func testTileCountAndAreaCutoffsFallBackSeparately() async throws {
        // 65 of 320 tiles exceeds just the count. 5 of 16 exceeds just the area.
        for (columns, rows, changed) in [(16, 20, 65), (4, 4, 5)] {
            let encoder = MacFrameEncoder(), decoder = PCDecoder()
            let width = columns * 64, height = rows * 64
            let start = try await encode(encoder, 1, MacTestPicture.draw(width, height))
            try decode(start, decoder, .visual, 1)
            let picture = try MacTestPicture.draw(width, height) { canvas in
                canvas.setFillColor(red: 0, green: 1, blue: 0, alpha: 1)
                for i in 0..<changed {
                    canvas.fill(CGRect(x: (i % columns) * 64, y: (i / columns) * 64, width: 64, height: 64))
                }
            }
            let packet = try await encode(encoder, 2, picture)
            XCTAssertEqual(packet.patches, 0)
            XCTAssertEqual(packet.references, 0)
            try decode(packet, decoder, .visual, 2)
            let duplicate = try await encoder.encode(picture, sequence: 3)
            XCTAssertNil(duplicate)
        }
    }

    func testInvalidDimensionsCannotReplaceTheBase() async throws {
        let encoder = MacFrameEncoder()
        let base = try MacTestPicture.sample(1)
        _ = try await encode(encoder, 1, base)
        for (w, h) in [(4097, 1), (3072, 2881)] {
            do {
                _ = try await encoder.encode(MacTestPicture.draw(w, h), sequence: 2)
                XCTFail("Out-of-range desktop dimensions")
            } catch PCDecoder.Failure.header {}
        }
        let skipped = try await encoder.encode(base, sequence: 2)
        XCTAssertNil(skipped)
    }

    func testPatchBudgetFallsBackWithoutPublishingPartialCache() async throws {
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let base = try MacTestPicture.draw(512, 512)
        func noisy(_ blocks: Int) throws -> HostPicture {
            try MacTestPicture.draw(512, 512) { canvas in
                var state: UInt32 = 42
                func component() -> CGFloat {
                    state = state &* 1664525 &+ 1013904223
                    return CGFloat(state >> 24) / 255
                }
                for x in 0..<(64 * blocks) {
                    for y in 0..<64 {
                        canvas.setFillColor(red: component(), green: component(), blue: component(), alpha: 1)
                        canvas.fill(CGRect(x: x, y: y, width: 1, height: 1))
                    }
                }
            }
        }
        let first = try await encode(encoder, 1, base)
        try decode(first, decoder, .visual, 1)
        let second = try await encode(encoder, 2, noisy(2))
        try decode(second, decoder, .visual, 2)
        let third = try await encode(encoder, 3, noisy(1))
        try decode(third, decoder, .tiles, 3)
        let fourth = try await encode(encoder, 4, base)
        try decode(fourth, decoder, .tiles, 4)
        let fifth = try await encode(encoder, 5, noisy(1))
        XCTAssertEqual(fifth.references, 0, "Abandoned PNG batches must not seed the cache")
        try decode(fifth, decoder, .tiles, 5)
    }

    func testLocalTimingsSeparateCaptureEncodingAndAckFromIdle() async throws {
        let encoder = MacFrameEncoder()
        let first = try await encode(encoder, 1, MacTestPicture.sample(1))
        let delta = try await encode(encoder, 2, MacTestPicture.sample(2))
        let reuse = try await encode(encoder, 3, MacTestPicture.sample(3))
        let cursor = try await encode(encoder, 4, MacTestPicture.sample(3, cursor: .zero))
        var m = MacHostMetrics(start: 10)
        XCTAssertNil(m.firstAckMS)
        XCTAssertFalse(m.record(first, began: 10.01, captured: 10.02, now: 10.05))
        XCTAssertEqual(m.captureMS, 10, accuracy: 0.001)
        XCTAssertEqual(m.encodeMS, 30, accuracy: 0.001)
        XCTAssertTrue(m.acknowledge(at: 10.25))
        XCTAssertEqual(try XCTUnwrap(m.firstAckMS), 250, accuracy: 0.001)
        XCTAssertEqual(try XCTUnwrap(m.ackMS), 200, accuracy: 0.001)
        XCTAssertFalse(m.record(delta, began: 10.3, captured: 10.32, now: 10.35))
        XCTAssertFalse(m.acknowledge(at: 10.4))
        XCTAssertFalse(m.record(reuse, began: 10.5, captured: 10.52, now: 10.55))
        XCTAssertFalse(m.acknowledge(at: 10.6))
        XCTAssertTrue(m.record(cursor, began: 10.9, captured: 10.98, now: 11))
        XCTAssertFalse(m.acknowledge(at: 11.02))
        XCTAssertFalse(m.acknowledge(at: 11.15))
        XCTAssertEqual(try XCTUnwrap(m.ackMS), 20, accuracy: 0.001)
        let bytes = first.wire.count + delta.wire.count + 40 + 24
        XCTAssertEqual(m.framesPerSecond, 4)
        XCTAssertEqual(m.bytesPerSecond, Double(bytes))
        XCTAssertTrue(m.record(nil, began: 11.98, captured: 11.99, now: 12))
        XCTAssertEqual(m.bytesPerSecond, 0)
        XCTAssertEqual(m.framesPerSecond, 0)
        XCTAssertEqual(m.mediaBytes, bytes)
        XCTAssertEqual([m.fullFrames, m.tileFrames, m.cursorFrames, m.skipped], [1, 2, 1, 1])
        XCTAssertEqual([m.patches, m.references], [3, 1])
    }

    func testSyntheticFullHDStaticAndLocalEditCosts() async throws {
        // Fixed inputs outside the timed section. These numbers measure local encoding only.
        func document(_ edit: Bool) throws -> HostPicture {
            try MacTestPicture.draw(1920, 1080) { canvas in
                canvas.setFillColor(gray: 1, alpha: 1)
                canvas.fill(CGRect(x: 0, y: 0, width: 1920, height: 1080))
                canvas.setFillColor(gray: 0.18, alpha: 1)
                for y in stride(from: 24, to: 1080, by: 24) {
                    canvas.fill(CGRect(x: 96, y: y, width: 1152 + y % 240, height: 4))
                }
                if edit {
                    canvas.setFillColor(red: 0, green: 0, blue: 1, alpha: 1)
                    canvas.fill(CGRect(x: 992, y: 542, width: 2, height: 18))
                }
            }
        }
        let plain = try document(false), edited = try document(true)
        let encoder = MacFrameEncoder()
        let first = try await encode(encoder, 1, plain)
        let clock = ProcessInfo.processInfo
        let start = clock.systemUptime
        for _ in 0..<24 {
            let skipped = try await encoder.encode(plain, sequence: 2)
            XCTAssertNil(skipped)
        }
        let idle = clock.systemUptime - start
        let changed = try await encode(encoder, 2, edited)
        let change = clock.systemUptime - start - idle
        let reset = try await encode(MacFrameEncoder(), 1, edited)
        XCTAssertEqual(changed.patches, 1)
        XCTAssertEqual(changed.references, 0)
        XCTAssertLessThan(changed.wire.count * 4, reset.wire.count)
        print("Synthetic 1920x1080, initial \(first.wire.count) B, 24 skipped 0 B, " +
              "one edit \(changed.wire.count) B vs full \(reset.wire.count) B, " +
              "idle mean \(Int(idle * 1_000_000 / 24)) us, edit \(Int(change * 1_000_000)) us")
    }
}
#endif
