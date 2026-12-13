#if os(macOS)
import CoreText
import XCTest
@testable import OfficeDisplayCore

final class MacPreviewTests: XCTestCase {
    private func pixels(_ image: CGImage) throws -> Data {
        let space = try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB))
        let canvas = try XCTUnwrap(CGContext(data: nil, width: image.width, height: image.height,
            bitsPerComponent: 8, bytesPerRow: image.width * 4, space: space,
            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue))
        canvas.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
        return Data(bytes: try XCTUnwrap(canvas.data), count: image.height * canvas.bytesPerRow)
    }

    func testNoiseFitsAllFiveRatesAndKeepsOddEdgesAndRawReference() async throws {
        for (w, h, floor) in [(1920, 1080, 64_000), (4095, 2159, 120_512)] {
            let picture = try MacTestPicture.texture(w, h)
            let edit = try MacTestPicture.texture(w, h, edited: true)
            for rate in PCDisplayRate.allCases.map(\.rawValue) {
                let encoder = MacFrameEncoder(rateKbps: rate), decoder = PCDecoder()
                let value = try await encoder.encode(picture, sequence: 1)
                let first = try XCTUnwrap(value)
                let bytes = first.wire.count
                var metrics = MacHostMetrics(start: 0)
                _ = metrics.record(first, began: 0, captured: 0, now: 0)
                XCTAssertEqual(metrics.lastJPEGBytes, bytes)
                XCTAssertEqual(try XCTUnwrap(metrics.lastJPEGCharge), Double(bytes) / Double(rate * 125), accuracy: 0.000001)
                if rate <= 1024 { XCTAssertEqual(metrics.softenedPreviews, 1) }
                XCTAssertLessThanOrEqual(bytes, max(floor, rate * 125))
                XCTAssertEqual(first.wire[4], OfficeWire.Kind.visual.rawValue)
                let frame = try XCTUnwrap(decoder.decode(.visual, first.wire.dropFirst(5)))
                XCTAssertEqual([frame.image.width, frame.image.height, frame.x, frame.y], [w, h, w - 1, h - 1])
                let base = try pixels(frame.image)
                XCTAssertGreaterThan(base[(110 * w + 110) * 4 + 2], 180)
                XCTAssertGreaterThan(base[((h - 110) * w + w - 110) * 4], 180)
                let moved = HostPicture(image: picture.image, cursor: CGPoint(x: 350, y: 350))
                let cursor = try await encoder.encode(moved, sequence: 2)
                let point = try XCTUnwrap(cursor)
                XCTAssertEqual(point.wire.count, 24)
                _ = metrics.record(point, began: 1, captured: 1, now: 1)
                XCTAssertEqual(metrics.lastJPEGBytes, bytes)
                XCTAssertEqual(metrics.mediaBytes, bytes + 24)
                let same = try XCTUnwrap(decoder.decode(.tiles, point.wire.dropFirst(5)))
                XCTAssertTrue(same.image === frame.image)
                let next = try await encoder.encode(edit, sequence: 3)
                let tile = try XCTUnwrap(next)
                XCTAssertEqual(tile.patches, 1)
                let changed = try XCTUnwrap(decoder.decode(.tiles, tile.wire.dropFirst(5)))
                let rgb = try pixels(changed.image)
                let index = (350 * w + 350) * 4
                XCTAssertEqual(Array(rgb[index..<(index + 3)]), [0, 255, 0])
                XCTAssertEqual(rgb.prefix(w * 320 * 4), base.prefix(w * 320 * 4))
                print("Synthetic preview \(w)x\(h) \(rate) kbps: \(bytes) B, \(Double(bytes) / Double(rate * 125)) s budget")
            }
        }
    }

    func testUnchangedSmallJPEGAndLosslessTextAfterTightPreview() async throws {
        let small = try MacTestPicture.sample(1)
        let normal = try await MacFrameEncoder().encode(small, sequence: 1)
        let slow = try await MacFrameEncoder(rateKbps: 256).encode(small, sequence: 1)
        XCTAssertEqual(normal?.wire, slow?.wire)
        XCTAssertEqual(slow?.softened, false)
        let encoder = MacFrameEncoder(rateKbps: 1024), decoder = PCDecoder()
        let page = try MacTestPicture.scrolling(0)
        let encoded = try await encoder.encode(page, sequence: 1)
        let preview = try XCTUnwrap(encoded)
        XCTAssertLessThanOrEqual(preview.wire.count, 128_000)
        var frame = try XCTUnwrap(decoder.decode(.visual, preview.wire.dropFirst(5)))
        let initial = try pixels(frame.image)
        let original = try pixels(page.image)
        XCTAssertNotEqual(initial, original)
        let quiet = try await encoder.encode(page, sequence: 2, at: 1)
        XCTAssertNil(quiet)
        var bytes = 0
        for i in 1...40 {
            guard let repair = try await encoder.encode(page, sequence: frame.sequence + 1,
                                                        at: 1 + Double(i)) else { break }
            XCTAssertTrue(repair.isRepair)
            XCTAssertLessThanOrEqual(repair.wire.count, 12_800)
            bytes += repair.wire.count
            frame = try XCTUnwrap(decoder.decode(.tiles, repair.wire.dropFirst(5)))
        }
        XCTAssertEqual(try pixels(frame.image), original)
        XCTAssertLessThanOrEqual(bytes, 512_000)
        let idle = try await encoder.encode(page, sequence: frame.sequence + 1, at: 90)
        XCTAssertNil(idle)
        print("Synthetic preview text: \(preview.wire.count) B, PNG repair \(bytes) B")
    }

    func testMaximumCanvasWithDenseColouredBlocksAndLateCursor() async throws {
        let picture = try MacTestPicture.draw(4096, 2160) { canvas in
            var seed: UInt32 = 123
            for y in stride(from: 0, to: 2160, by: 16) {
                for x in stride(from: 0, to: 4096, by: 16) {
                    seed = seed &* 1664525 &+ 1013904223
                    canvas.setFillColor(red: CGFloat(seed >> 24) / 255, green: CGFloat((seed >> 16) & 255) / 255,
                                        blue: CGFloat((seed >> 8) & 255) / 255, alpha: 1)
                    canvas.fill(CGRect(x: x, y: y, width: 16, height: 16))
                }
            }
        }
        let encoder = MacFrameEncoder(rateKbps: 256)
        let value = try await encoder.encode(picture, sequence: .max)
        let packet = try XCTUnwrap(value)
        XCTAssertLessThanOrEqual(packet.wire.count, 120_512)
        let decoder = PCDecoder()
        let frame = try XCTUnwrap(decoder.decode(.visual, packet.wire.dropFirst(5)))
        XCTAssertEqual([frame.image.width, frame.image.height], [4096, 2160])
        let cursor = HostPicture(image: picture.image, cursor: CGPoint(x: 4095, y: 2159))
        let next = try await encoder.encode(cursor, sequence: 0)
        let delta = try XCTUnwrap(next)
        XCTAssertTrue(delta.cursorOnly)
        XCTAssertEqual(try decoder.decode(.tiles, delta.wire.dropFirst(5))?.sequence, 0)
        print("Synthetic preview 4096x2160 block texture: \(packet.wire.count) B")
    }

    func testAutoAccountsForTimeSpentPayingForThePreviousJPEG() async throws {
        let encoder = MacFrameEncoder(rateKbps: 1024, strategy: .auto)
        let start = try MacTestPicture.motion(0, width: 1920, height: 1080)
        let end = try MacTestPicture.motion(1, width: 1920, height: 1080)
        _ = try await encoder.encode(start, sequence: 1, at: 0)
        let value = try await encoder.encode(MacTestPicture.scrolling(0), sequence: 2, at: 1)
        let page = try XCTUnwrap(value)
        let charge = Double(page.wire.count) / 128_000
        XCTAssertGreaterThan(charge, 0.25)
        let pointer = HostCursor(width: 1920, height: 1080, position: .zero)
        let early = try await encoder.encodeCursor(pointer, sequence: 3)
        XCTAssertEqual(early?.earlyCursor, true)
        let resumed = try await encoder.encode(end, sequence: 4, at: 1 + charge + 0.3)
        XCTAssertEqual(resumed?.isVideo, true)
        let blocked = try await encoder.encodeCursor(pointer, sequence: 5)
        XCTAssertNil(blocked)
        let idle = try await encoder.encode(start, sequence: 5, at: 1 + charge + 2)
        XCTAssertEqual(idle?.wire[4], OfficeWire.Kind.visual.rawValue)
    }

    func testEarlyCursorReusesTheCanvasAndLeavesTheTileCacheAndRepairIntact() async throws {
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let visible = HostCursor(width: 259, height: 131, position: CGPoint(x: 258, y: 130))
        let before = try await encoder.encodeCursor(visible, sequence: 1)
        XCTAssertNil(before)
        let first = try await encoder.encode(MacTestPicture.sample(1), sequence: 1, at: 0)
        let jpeg = try XCTUnwrap(first)
        var metrics = MacHostMetrics(start: 0)
        _ = metrics.record(jpeg, began: 0, captured: 0.01, now: 0.04)
        let base = try XCTUnwrap(decoder.decode(.visual, jpeg.wire.dropFirst(5)))
        let wrong = HostCursor(width: 131, height: 259, position: .zero)
        let stale = try await encoder.encodeCursor(wrong, sequence: 2)
        XCTAssertNil(stale)
        let moved = try await encoder.encodeCursor(visible, sequence: 2)
        let update = try XCTUnwrap(moved)
        _ = metrics.record(update, began: 0.1, captured: 0.1, now: 0.1)
        XCTAssertEqual(metrics.captureMS, 10, accuracy: 0.001)
        XCTAssertEqual(metrics.encodeMS, 30, accuracy: 0.001)
        XCTAssertEqual([metrics.cursorFrames, metrics.earlyCursorFrames, metrics.fullFrames], [1, 1, 1])
        XCTAssertEqual(metrics.mediaBytes, jpeg.wire.count + 24)
        XCTAssertTrue(update.earlyCursor && update.cursorOnly && update.isDelta)
        let cursor = try XCTUnwrap(decoder.decode(.tiles, update.wire.dropFirst(5)))
        XCTAssertTrue(cursor.image === base.image)
        XCTAssertTrue(cursor.visible)
        XCTAssertEqual([cursor.x, cursor.y], [258, 130])
        let unchanged = try await encoder.encodeCursor(visible, sequence: 3)
        XCTAssertNil(unchanged)
        let current = try MacTestPicture.sample(2, cursor: visible.position)
        let edit = try await encoder.encode(current, sequence: 3, at: 1)
        let tile = try XCTUnwrap(edit)
        XCTAssertEqual(tile.patches, 2)
        let edited = try XCTUnwrap(decoder.decode(.tiles, tile.wire.dropFirst(5)))
        let outside = HostCursor(width: 259, height: 131, position: CGPoint(x: -1, y: 4))
        let hidden = try await encoder.encodeCursor(outside, sequence: 4)
        let frame = try XCTUnwrap(decoder.decode(.tiles, XCTUnwrap(hidden).wire.dropFirst(5)))
        XCTAssertTrue(frame.image === edited.image)
        XCTAssertFalse(frame.visible)
        let same = try await encoder.encodeCursor(HostCursor(width: 259, height: 131, position: nil), sequence: 5)
        XCTAssertNil(same)
        let reuse = try await encoder.encode(MacTestPicture.sample(3), sequence: 5, at: 2)
        let reference = try XCTUnwrap(reuse)
        XCTAssertEqual(reference.references, 1)
        XCTAssertNotNil(try decoder.decode(.tiles, reference.wire.dropFirst(5)))
        let still = try await encoder.encode(MacTestPicture.sample(3), sequence: 6, at: 3)
        XCTAssertNil(still)
        let repair = try await encoder.encode(MacTestPicture.sample(3), sequence: 6, at: 4)
        let packet = try XCTUnwrap(repair)
        XCTAssertTrue(packet.isRepair)
        let final = try XCTUnwrap(decoder.decode(.tiles, packet.wire.dropFirst(5)))
        XCTAssertEqual(try pixels(final.image), try pixels(MacTestPicture.sample(3).image))
    }

    func testDenseTextStillHasDarkStrokesBeforeRepair() async throws {
        // Mimic an editor. A low-rate PNG repair allowance can expire before the
        // bottom of a page, so check the initial JPEG independently of repair.
        let w = 1920, h = 1080
        for size in [15, 21] {
            let page = try MacTestPicture.draw(w, h) { canvas in
                canvas.translateBy(x: 0, y: CGFloat(h))
                canvas.scaleBy(x: 1, y: -1)
                canvas.setFillColor(gray: 1, alpha: 1)
                canvas.fill(CGRect(x: 0, y: 0, width: w, height: h))
                let attrs: [NSAttributedString.Key: Any] = [
                    .init(kCTFontAttributeName as String): CTFontCreateWithName("PingFangSC-Regular" as CFString, CGFloat(size), nil),
                    .init(kCTForegroundColorAttributeName as String): CGColor(red: 0.12, green: 0.16, blue: 0.22, alpha: 1)
                ]
                let step = Int(Double(size) * 1.55)
                for (i, y) in stride(from: h - 36, through: 32, by: -step).enumerated() {
                    let text = "第 \(i + 1) 行  设备连接确认   session \(i * 23)   显示器、键盘与文件传输   \(i + 32)  画面调整后继续输入   // let value = \(i * 527)    恢复颜色和文字"
                    let line = CTLineCreateWithAttributedString(NSAttributedString(string: text, attributes: attrs))
                    canvas.textPosition = CGPoint(x: 24, y: y)
                    CTLineDraw(line, canvas)
                }
            }
            let source = try pixels(page.image)
            let dark = stride(from: 1, to: source.count, by: 4).filter { source[$0] < 128 }
            XCTAssertGreaterThan(dark.count, 80_000)
            for rate in [256, 512, 1024] {
                let value = try await MacFrameEncoder(rateKbps: rate).encode(page, sequence: 1)
                let packet = try XCTUnwrap(value)
                let first = try XCTUnwrap(PCDecoder().decode(.visual, packet.wire.dropFirst(5)))
                let output = try pixels(first.image)
                let kept = dark.filter { output[$0] < 160 }.count
                XCTAssertGreaterThan(kept * 100 / dark.count, 65)
                XCTAssertLessThanOrEqual(packet.wire.count, rate == 1024 ? 192_000 : 144_000)
                print("Synthetic text \(size) pt \(rate) kbps: \(packet.wire.count) B, dark samples \(kept)/\(dark.count)")
            }
        }
    }
}
#endif
