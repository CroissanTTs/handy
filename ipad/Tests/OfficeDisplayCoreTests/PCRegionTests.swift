#if os(macOS)
import ImageIO
import UniformTypeIdentifiers
import XCTest
@testable import OfficeDisplayCore

final class PCRegionTests: XCTestCase {
    private let width = 192
    private let height = 128
    private let box = [64, 0, 64, 64]

    private func image(_ width: Int, _ height: Int, jpeg: Bool, white: Bool) throws -> Data {
        let picture = try MacTestPicture.draw(width, height) { context in
            if white {
                context.setFillColor(gray: 1, alpha: 1)
                context.fill(CGRect(x: 0, y: 0, width: width, height: height))
            }
        }
        let bytes = NSMutableData()
        let type: UTType = jpeg ? .jpeg : .png
        let writer = try XCTUnwrap(CGImageDestinationCreateWithData(bytes, type.identifier as CFString, 1, nil))
        CGImageDestinationAddImage(writer, picture.image, nil)
        XCTAssertTrue(CGImageDestinationFinalize(writer))
        return bytes as Data
    }

    private func header(_ n: UInt8, version: UInt8, flags: UInt8) -> Data {
        Data([version, flags, 0, 0, 0, n, 0, UInt8(width), 0, UInt8(height), 0, 9, 0, 20, 1])
    }

    private func pair(_ value: Int) -> [UInt8] {
        [UInt8(value >> 8), UInt8(value & 255)]
    }

    private func visual(_ n: UInt8, area: [Int]? = nil, flags: UInt8 = 3) throws -> Data {
        var data = header(n, version: area == nil ? 1 : 2, flags: flags)
        for value in area ?? [] { data.append(contentsOf: pair(value)) }
        let jpeg = try image(area?[2] ?? width, area?[3] ?? height, jpeg: true, white: true)
        data.append(contentsOf: [0, 0] + pair(jpeg.count))
        data.append(jpeg)
        return data
    }

    private func tiles(_ n: UInt8, _ blocks: [Int], flags: UInt8 = 2, cached: Bool = false) throws -> Data {
        var data = header(n, version: 1, flags: flags)
        data.append(contentsOf: [0, 0] + pair(blocks.count))
        let png = cached ? Data() : try image(64, 64, jpeg: false, white: false)
        for i in blocks {
            for field in [(i % 3) * 64, (i / 3) * 64, 64, 64, 0, 1, 0, png.count] {
                data.append(contentsOf: pair(field))
            }
            data.append(png)
        }
        return data
    }

    private func prepared(dictionary: Bool = true, regions: Bool = true) throws -> PCDecoder {
        let decoder = PCDecoder(dictionary: dictionary, regions: regions)
        _ = try XCTUnwrap(decoder.decode(.tiles, tiles(1, Array(0..<6), flags: 3)))
        return decoder
    }

    func testPreviewAndCursorAllocateNoCanvasUntilAPixelFragment() throws {
        let decoder = PCDecoder(dictionary: true)
        let preview = try XCTUnwrap(decoder.decode(.visual, visual(1)))
        let original = try MacTestPicture.rgba(preview.image)
        XCTAssertEqual(decoder.retainedCanvasBytes, 0)
        let pointer = try XCTUnwrap(decoder.decode(.tiles, tiles(2, [])))
        XCTAssertTrue(preview.image === pointer.image)
        XCTAssertFalse(pointer.includesPixels)
        XCTAssertEqual(decoder.retainedCanvasBytes, 0)
        XCTAssertNil(try decoder.decode(.tiles, tiles(3, [0], flags: 0)))
        XCTAssertEqual(decoder.retainedCanvasBytes, width * height * 4)
        let edited = try XCTUnwrap(decoder.decode(.tiles, tiles(3, [])))
        XCTAssertTrue(edited.includesPixels)
        XCTAssertNotEqual(try MacTestPicture.rgba(edited.image), original)
        XCTAssertEqual(try MacTestPicture.rgba(preview.image), original)
        _ = try XCTUnwrap(decoder.decode(.visual, visual(4)))
        XCTAssertEqual(decoder.retainedCanvasBytes, 0)
        XCTAssertThrowsError(try decoder.decode(.tiles, tiles(5, [0], cached: true)))
    }

    func testCursorOnlyFastPathCannotBypassFrameValidation() throws {
        let cursor = try tiles(2, [])
        XCTAssertThrowsError(try PCDecoder().decode(.tiles, cursor))
        for problem in [cursor + Data([0]), cursor.dropLast(), try tiles(3, [])] {
            let decoder = PCDecoder()
            _ = try decoder.decode(.visual, visual(1))
            XCTAssertThrowsError(try decoder.decode(.tiles, problem))
        }
        let decoder = PCDecoder()
        _ = try decoder.decode(.visual, visual(1))
        var resized = cursor
        resized[7] -= 1
        XCTAssertThrowsError(try decoder.decode(.tiles, resized))
    }

    func testCroppedJPEGUpdatesOnlyTheDeclaredTopLeftRegion() throws {
        let decoder = try prepared()
        let next = try XCTUnwrap(decoder.decode(.visual, visual(2, area: box)))
        XCTAssertEqual(next.x, 9)
        XCTAssertEqual(next.y, 20)
        XCTAssertTrue(next.includesPixels && next.visible)
        let expected = try MacTestPicture.draw(width, height) { context in
            context.setFillColor(gray: 1, alpha: 1)
            context.fill(CGRect(x: 64, y: 0, width: 64, height: 64))
        }
        XCTAssertEqual(try MacTestPicture.rgba(next.image), try MacTestPicture.rgba(expected.image))
        let repaired = try XCTUnwrap(decoder.decode(.tiles, tiles(3, [1])))
        XCTAssertEqual(try MacTestPicture.rgba(repaired.image), try MacTestPicture.rgba(MacTestPicture.draw(width, height).image))
        XCTAssertEqual(try MacTestPicture.rgba(next.image), try MacTestPicture.rgba(expected.image))
    }

    func testOrdinaryTileAndUnnegotiatedDecodersStillRefuseRegionalHeaders() throws {
        let data = try visual(2, area: box)
        for decoder in [try prepared(regions: false), try prepared(dictionary: false),
                        try prepared(dictionary: false, regions: false)] {
            XCTAssertThrowsError(try decoder.decode(.visual, data))
        }
    }

    func testMissingPartialAndPreviewBasesDoNotPermitAPatch() throws {
        let data = try visual(2, area: box)
        XCTAssertThrowsError(try PCDecoder(dictionary: true, regions: true).decode(.visual, data))
        for flags: UInt8 in [1, 3] {
            let decoder = PCDecoder(dictionary: true, regions: true)
            _ = try decoder.decode(.tiles, tiles(1, [0, 1, 2, 3, 4], flags: flags))
            XCTAssertThrowsError(try decoder.decode(.visual, data))
        }
        let decoder = PCDecoder(dictionary: true, regions: true)
        _ = try decoder.decode(.visual, visual(1))
        XCTAssertThrowsError(try decoder.decode(.visual, data))
        let fresh = PCDecoder(dictionary: true, regions: true)
        _ = try fresh.decode(.visual, visual(1))
        XCTAssertNil(try fresh.decode(.tiles, tiles(2, [0, 1, 2], flags: 0)))
        XCTAssertNotNil(try fresh.decode(.tiles, tiles(2, [3, 4, 5])))
        XCTAssertNotNil(try fresh.decode(.visual, visual(3, area: box)))
    }

    func testOutstandingDamageMustFitAndCachedTilesDoNotCrossAJPEG() throws {
        let other = [128, 0, 64, 64]
        let decoder = try prepared()
        _ = try decoder.decode(.visual, visual(2, area: box))
        XCTAssertThrowsError(try decoder.decode(.visual, visual(3, area: other)))
        let fresh = try prepared()
        _ = try fresh.decode(.visual, visual(2, area: box))
        _ = try fresh.decode(.visual, visual(3, area: [64, 0, 128, 64]))
        _ = try fresh.decode(.tiles, tiles(4, [1]))
        XCTAssertNotNil(try fresh.decode(.visual, visual(5, area: other)))
        XCTAssertThrowsError(try fresh.decode(.tiles, tiles(6, [0], cached: true)))
    }

    func testAreaLengthFlagsAndActualCroppedDimensions() throws {
        let correct = try visual(2, area: box)
        for area in [[0, 0, 0, 64], [0, 0, 64, 0], [1, 0, 64, 64], [0, 1, 64, 64],
                     [0, 0, 65, 64], [0, 0, 64, 63], [128, 64, 128, 64], [64, 64, 64, 128],
                     [65535, 0, 65535, 64], [0, 0, 128, 128], [0, 0, 128, 64]] {
            var data = correct
            data.replaceSubrange(15..<23, with: area.flatMap(pair))
            XCTAssertThrowsError(try prepared().decode(.visual, data), "area " + String(describing: area))
        }
        for (index, value) in [(0, 3), (0, 4), (1, 0), (1, 1), (1, 2), (6, 1), (9, 127), (14, 2)] {
            var data = correct
            data[index] = UInt8(value)
            XCTAssertThrowsError(try prepared().decode(.visual, data))
        }
        XCTAssertThrowsError(try prepared().decode(.visual, correct.dropLast()))
        XCTAssertThrowsError(try prepared().decode(.visual, correct + Data([0])))
        XCTAssertNotNil(try prepared().decode(.visual, visual(2, area: [0, 0, 192, 64])))
    }

    private func copy(_ n: UInt8, _ fields: [Int], complete: Bool = true) -> Data {
        var data = header(n, version: 1, flags: complete ? 2 : 0)
        for value in [1, 0] + fields { data.append(contentsOf: pair(value)) }
        return data
    }

    func testFirstScrollImportsTheColorPreviewOnceAndPreservesEveryPublishedImage() throws {
        let picture = try MacTestPicture.draw(width, height) { context in
            for i in 0..<8 {
                context.setFillColor(red: CGFloat(i % 3) / 2, green: CGFloat(i) / 7,
                                     blue: CGFloat(7 - i) / 7, alpha: 1)
                context.fill(CGRect(x: i * 7, y: i * 16, width: 124, height: 16))
            }
        }
        let bytes = NSMutableData()
        let writer = try XCTUnwrap(CGImageDestinationCreateWithData(bytes, UTType.jpeg.identifier as CFString, 1, nil))
        CGImageDestinationAddImage(writer, picture.image, nil)
        XCTAssertTrue(CGImageDestinationFinalize(writer))
        var initial = header(1, version: 1, flags: 3)
        initial.append(contentsOf: [0, 0] + pair(bytes.length))
        initial.append(bytes as Data)
        for dy in [0, 9] {
            let decoder = PCDecoder(dictionary: true, regions: false)
            let first = try XCTUnwrap(decoder.decode(.visual, initial))
            let original = try MacTestPicture.rgba(first.image)
            let cursor = try XCTUnwrap(decoder.decode(.tiles, tiles(2, [])))
            XCTAssertTrue(first.image === cursor.image)
            XCTAssertEqual(decoder.retainedCanvasBytes, 0)
            let sy = 9 - dy
            let fields = [7, sy, 7, dy, width - 19, height - 9]
            let second = try XCTUnwrap(decoder.decode(.tiles, copy(3, fields)))
            XCTAssertEqual(decoder.retainedScrollBytes, 0, "A fresh import is private until publication")
            XCTAssertEqual(decoder.retainedCanvasBytes, width * height * 4)
            var expected = original
            for y in 0..<(height - 9) {
                let from = ((y + sy) * width + 7) * 4, to = ((y + dy) * width + 7) * 4
                let count = (width - 19) * 4
                expected.replaceSubrange(to..<(to + count), with: original[from..<(from + count)])
            }
            XCTAssertEqual(try MacTestPicture.rgba(second.image), expected)
            _ = try decoder.decode(.tiles, copy(4, fields))
            XCTAssertEqual(decoder.retainedScrollBytes, width * height * 4)
            XCTAssertEqual(try MacTestPicture.rgba(second.image), expected)
            XCTAssertEqual(try MacTestPicture.rgba(first.image), original)
        }
    }

    func testTileCopiesUseTheCurrentPixelsAndLeavePublishedFramesIntact() throws {
        let picture = try MacTestPicture.draw(width, height) { context in
            for y in 0..<height {
                for x in 0..<width {
                    context.setFillColor(gray: CGFloat((13 * y + 17 * x) % 256) / 255, alpha: 1)
                    context.fill(CGRect(x: x, y: y, width: 1, height: 1))
                }
            }
        }
        let bytes = NSMutableData()
        let writer = try XCTUnwrap(CGImageDestinationCreateWithData(bytes, UTType.jpeg.identifier as CFString, 1, nil))
        CGImageDestinationAddImage(writer, picture.image, nil)
        XCTAssertTrue(CGImageDestinationFinalize(writer))
        var start = header(1, version: 1, flags: 3)
        start.append(contentsOf: [0, 0] + pair(bytes.length))
        start.append(bytes as Data)

        func moved(_ source: Data, _ fields: [Int]) -> Data {
            var result = source
            for row in 0..<fields[5] {
                let from = ((fields[1] + row) * width + fields[0]) * 4
                let to = ((fields[3] + row) * width + fields[2]) * 4
                let count = fields[4] * 4
                result.replaceSubrange(to..<(to + count), with: source[from..<(from + count)])
            }
            return result
        }

        let decoder = PCDecoder(dictionary: true, regions: true)
        let first = try XCTUnwrap(decoder.decode(.visual, start))
        var expected = try MacTestPicture.rgba(first.image)
        var earlier = [(first.image, expected)]
        var number: UInt8 = 2
        for fields in [
            [0, 0, 0, 1, width, height - 1], [0, 3, 0, 0, width, height - 3],
            // Reuse both planes while all older CGImages are still live.
            [0, 11, 0, 6, width, 111], [0, 3, 0, 13, width, 114],
            [17, 5, 17, 8, 57, 117], [0, 14, 0, 3, 31, 109],
            [width - 1, 0, width - 1, 4, 1, 122], [16, 9, 16, 0, width - 16, 119],
            [0, 24, 0, 7, width, 86], [0, 0, 0, 64, width, 64],
            [1, 0, 0, 0, width - 1, height], [0, 0, 3, 0, width - 3, height],
            [2, 1, 7, 6, 175, 118], [7, 6, 2, 1, 175, 118],
            [0, 0, width - 1, height - 1, 1, 1], [0, 0, 0, 0, width, height]
        ] {
            let current = try XCTUnwrap(decoder.decode(.tiles, copy(number, fields)))
            expected = moved(expected, fields)
            XCTAssertEqual(try MacTestPicture.rgba(current.image), expected, "COPY \(fields)")
            earlier.append((current.image, expected))
            number += 1
        }
        // A fragmented update reads the result of its previous fragment.
        let a = [0, 0, 100, 10, 32, 30], b = [100, 10, 105, 50, 32, 30]
        XCTAssertNil(try decoder.decode(.tiles, copy(number, a, complete: false)))
        let final = try XCTUnwrap(decoder.decode(.tiles, copy(number, b)))
        XCTAssertEqual(try MacTestPicture.rgba(final.image), moved(moved(expected, a), b))
        for (image, prior) in earlier {
            XCTAssertEqual(try MacTestPicture.rgba(image), prior)
        }
    }

    func testLargeScrollWithPatchesReleasesOnlyTheSpareCanvasOnPause() throws {
        let stream = PCMediaStream(video: false, dictionary: true, regions: true)
        let geometry = (width, height)
        let down = [0, 0, 0, 8, width, height - 8]
        let up = [0, 8, 0, 0, width, height - 8]
        guard case .frame(let original) = try stream.consume(.visual, visual(1), geometry: geometry),
              case .waiting = try stream.consume(.tiles, copy(2, down, complete: false), geometry: geometry),
              case .frame(let mixed) = try stream.consume(.tiles, tiles(2, [0]), geometry: geometry)
        else { return XCTFail("COPY followed by a patch should be presented once") }
        XCTAssertEqual(stream.retainedScrollBytes, width * height * 4)
        let pixels = try MacTestPicture.rgba(mixed.image)
        XCTAssertNotEqual(pixels, try MacTestPicture.rgba(original.image))
        // A legacy pause must retain both the current pixels and dictionary.
        stream.releaseUnusedSurfaces()
        XCTAssertEqual(stream.retainedScrollBytes, 0)
        guard case .frame(let moved) = try stream.consume(.tiles, copy(3, up), geometry: geometry),
              case .frame = try stream.consume(.tiles, tiles(4, [4], cached: true), geometry: geometry)
        else { return XCTFail("Lost the display base on resume") }
        let row = width * 4
        let movedPixels = try MacTestPicture.rgba(moved.image)
        XCTAssertEqual(movedPixels.prefix((height - 8) * row), pixels.suffix((height - 8) * row))
        XCTAssertEqual(movedPixels.suffix(8 * row), pixels.suffix(8 * row))
        XCTAssertEqual(try MacTestPicture.rgba(mixed.image), pixels)
        XCTAssertEqual(stream.retainedScrollBytes, 0)
        _ = try stream.consume(.tiles, copy(5, down), geometry: geometry)
        XCTAssertEqual(stream.retainedScrollBytes, width * height * 4)
        stream.discardDisplay()
        XCTAssertEqual(stream.retainedScrollBytes, 0)
    }

    func testScrollCanvasIsBoundedAndRetiredOnOtherPictures() throws {
        let decoder = try prepared(regions: false)
        let up = [0, 1, 0, 0, width, height - 1]
        let bytes = width * height * 4
        _ = try decoder.decode(.tiles, copy(2, up))
        XCTAssertEqual(decoder.retainedScrollBytes, bytes)
        _ = try decoder.decode(.tiles, copy(3, [0, 0, 0, 1, width, height / 2]))
        XCTAssertEqual(decoder.retainedScrollBytes, 0)
        _ = try decoder.decode(.tiles, copy(4, up))
        XCTAssertEqual(decoder.retainedScrollBytes, bytes)
        _ = try decoder.decode(.tiles, copy(5, [0, 0, 1, 1, width - 1, height - 1]))
        XCTAssertEqual(decoder.retainedScrollBytes, 0)
        _ = try decoder.decode(.tiles, copy(6, up))
        _ = try decoder.decode(.tiles, copy(7, [19, 8, 19, 0, 32, height - 8]))
        XCTAssertEqual(decoder.retainedScrollBytes, bytes)
        _ = try decoder.decode(.visual, visual(8))
        XCTAssertEqual(decoder.retainedScrollBytes, 0)
        // Exercise the actual packet boundary without decoding a large JPEG.
        for w in [1920, 1921] {
            var base = header(8, version: 1, flags: 3)
            base.replaceSubrange(6..<10, with: pair(w) + pair(1080))
            base.append(contentsOf: [0, 0, 0, 0])
            var scroll = copy(9, [0, 0, 0, 1, w, 1079])
            scroll.replaceSubrange(6..<10, with: pair(w) + pair(1080))
            let bounded = PCDecoder()
            _ = try bounded.decode(.tiles, base)
            _ = try bounded.decode(.tiles, scroll)
            XCTAssertEqual(bounded.retainedScrollBytes, w == 1920 ? 1920 * 1080 * 4 : 0)
        }
    }

    func testTileCopyRejectsBothOutOfBoundsRectanglesBeforeWriting() throws {
        for rect in [[1, 0, 0, 0, width, 1], [0, 0, 0, 1, 1, height],
                     [0, 0, 0, 0, 0, 5], [0, 65535, 0, 0, 1, 1]] {
            let decoder = PCDecoder()
            let first = try XCTUnwrap(decoder.decode(.visual, visual(1)))
            let prior = try MacTestPicture.rgba(first.image)
            XCTAssertThrowsError(try decoder.decode(.tiles, copy(2, rect)))
            let after = try XCTUnwrap(decoder.decode(.tiles, copy(2, [0, 0, 0, 0, width, height])))
            XCTAssertEqual(try MacTestPicture.rgba(after.image), prior)
        }
    }

    func testCopyDoesNotMoveOrProveTheWrongTiles() throws {
        // Copy a one-pixel diagonal overlap into a distant, otherwise clean tile.
        let decoder = try prepared()
        _ = try decoder.decode(.visual, visual(2, area: box))
        var copy = header(3, version: 1, flags: 2)
        for n in [1, 0, 63, 63, 128, 64, 2, 2] { copy.append(contentsOf: pair(n)) }
        _ = try decoder.decode(.tiles, copy)
        XCTAssertThrowsError(try decoder.decode(.visual, visual(4, area: box)))
    }

    func testEdgeTileAtColumn63AndOddDesktopHeight() throws {
        let edge = try XCTUnwrap(PCRegion(x: 4032, y: 64, width: 64, height: 3,
                                          desktopWidth: 4096, desktopHeight: 67))
        var map = PCRegionBasis()
        map.reset(width: 4096, height: 67)
        for x in stride(from: 0, to: 4096, by: 64) {
            map.repaired(x: x, y: 0, width: 64, height: 64)
            map.repaired(x: x, y: 64, width: 64, height: x == 4032 ? 2 : 3)
        }
        map.completedTiles()
        XCTAssertFalse(map.permits(edge, width: 4096, height: 67))
        map.repaired(x: 4032, y: 64, width: 64, height: 3)
        map.completedTiles()
        XCTAssertTrue(map.permits(edge, width: 4096, height: 67))
        map.damaged(edge)
        let top = try XCTUnwrap(PCRegion(x: 0, y: 0, width: 64, height: 64, desktopWidth: 4096, desktopHeight: 67))
        XCTAssertFalse(map.permits(top, width: 4096, height: 67))
        XCTAssertFalse(map.permits(edge, width: 4096, height: 68))
        map.reset(width: 4096, height: 67)
        XCTAssertFalse(map.permits(edge, width: 4096, height: 67))
    }

    func testBrokenVideoKeepsRegionalModeButRequiresACompleteNewBase() throws {
        let stream = PCMediaStream(video: true, dictionary: true, regions: true)
        let size = (width, height)
        _ = try stream.consume(.tiles, tiles(1, Array(0..<6), flags: 3), geometry: size)
        var bad = try visual(2, area: box)
        bad[0] = 3
        guard case .repair = try stream.consume(.h264, bad, geometry: size) else { return XCTFail("No reset") }
        guard case .waiting = try stream.consume(.visual, visual(3, area: box), geometry: size),
              case .waiting = try stream.consume(.h264, bad, geometry: size) else {
            return XCTFail("A late regional picture was accepted during reset")
        }
        _ = try stream.consume(.tiles, tiles(5, Array(0..<6), flags: 3), geometry: size)
        guard case .frame = try stream.consume(.visual, visual(6, area: box), geometry: size) else {
            return XCTFail("Unable to resume with JPEG")
        }
        XCTAssertThrowsError(try stream.consume(.h264, bad, geometry: size))
    }
}
#endif
