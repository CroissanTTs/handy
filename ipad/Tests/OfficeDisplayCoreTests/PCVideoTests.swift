import CoreGraphics
import CoreMedia
import CryptoKit
import XCTest
@testable import OfficeDisplayCore

final class PCVideoTests: XCTestCase {
    private func packets() throws -> [[String: Any]] {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let data = try Data(contentsOf: root.appendingPathComponent("docs/protocol/pc-v3-video.json"))
        let fixture = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        XCTAssertEqual(fixture["schema"] as? Int, 1)
        XCTAssertEqual(fixture["rgb_tolerance"] as? Int, 14)
        return try XCTUnwrap(fixture["packets"] as? [[String: Any]])
    }

    private func wire(_ item: [String: Any]) throws -> Data {
        try XCTUnwrap(Data(base64Encoded: try XCTUnwrap(item["wire_base64"] as? String)))
    }

    private func rgb(_ image: CGImage) throws -> [UInt8] {
        let width = image.width, height = image.height
        let canvas = try XCTUnwrap(CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
            bytesPerRow: width * 4, space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue))
        canvas.draw(image, in: CGRect(x: 0, y: 0, width: width, height: height))
        return Array(UnsafeRawBufferPointer(start: try XCTUnwrap(canvas.data), count: height * canvas.bytesPerRow))
    }

    func testOpaqueVideoCanUseNativeBlueFirstLayerContentsWithoutSwizzling() throws {
        let decoder = PCDecoder(dictionary: true)
        let first = try wire(packets()[0])
        let frame = try XCTUnwrap(decoder.decode(.h264, Data(first.dropFirst(5))))
        XCTAssertTrue(frame.isVideoPicture)
        XCTAssertTrue([.noneSkipFirst, .premultipliedFirst].contains(frame.image.alphaInfo))
        XCTAssertTrue(frame.image.bitmapInfo.contains(.byteOrder32Little))
        // Compare a few asymmetric source colors with the RGB raster used
        // to compose subsequent patches. B, G and R must stay in that order.
        let pixels = try rgb(frame.image)
        let data = try XCTUnwrap(frame.image.dataProvider?.data)
        let bytes = try XCTUnwrap(CFDataGetBytePtr(data))
        let stride = frame.image.bytesPerRow
        XCTAssertGreaterThanOrEqual(CFDataGetLength(data), stride * frame.image.height)
        guard CFDataGetLength(data) >= stride * frame.image.height else { return }
        defer { withExtendedLifetime(data) {} }
        var colored = false
        for y in Swift.stride(from: 0, to: frame.image.height, by: 71) {
            for x in Swift.stride(from: 0, to: frame.image.width, by: 83) {
                let offset = (y * frame.image.width + x) * 4
                let actual = bytes + y * stride + x * 4
                if pixels[offset] != pixels[offset + 2] { colored = true }
                guard actual[0] == pixels[offset + 2], actual[1] == pixels[offset + 1],
                      actual[2] == pixels[offset] else { return XCTFail("Swapped video colors") }
            }
        }
        XCTAssertTrue(colored)
    }

    func testVideoRasterPoolNeverReusesALiveImageOrDropsAnOddCrop() throws {
        XCTAssertNil(PCVideoRasters(width: 0, height: 480))
        XCTAssertNil(PCVideoRasters(width: 3840, height: 2160))
        let pool = try XCTUnwrap(PCVideoRasters(width: 322, height: 182))
        func render(_ color: UInt8) -> CGImage? {
            pool.image { bytes, stride in
                for y in 0..<182 {
                    let row = bytes.advanced(by: y * stride).assumingMemoryBound(to: UInt8.self)
                    for x in 0..<322 {
                        row[x * 4] = color
                        row[x * 4 + 1] = UInt8(y)
                        row[x * 4 + 2] = 127
                        row[x * 4 + 3] = 255
                    }
                }
            }
        }
        var held: [CGImage] = []
        for i in 1...9 {
            guard let frame = render(UInt8(i)) else { break }
            held.append(try XCTUnwrap(frame.cropping(to: CGRect(x: 0, y: 0, width: 321, height: 181))))
        }
        XCTAssertGreaterThanOrEqual(held.count, 2)
        pool.releaseUnused()
        for (i, image) in held.enumerated() {
            let pixels = try rgb(image)
            XCTAssertEqual(Array(pixels.prefix(3)), [127, 0, UInt8(i + 1)])
            XCTAssertEqual(Array(pixels.suffix(4).prefix(3)), [127, 180, UInt8(i + 1)])
        }
        held.removeAll()
        pool.releaseUnused()
        XCTAssertNotNil(render(42))
    }

    func testVideoDecoderCanKeepMoreSnapshotsThanTheNativeBufferLimit() throws {
        let items = try packets()
        let decoder = PCDecoder(dictionary: true)
        var retained = [CGImage]()
        var reference = [[UInt8]]()
        for i in 0..<8 {
            var bytes = try wire(items[i % 2])
            bytes[10] = UInt8(i + 1)
            let frame = try XCTUnwrap(decoder.decode(.h264, Data(bytes.dropFirst(5))))
            if i < 2 { reference.append(try rgb(frame.image)) }
            retained.append(frame.image)
            decoder.releaseUnusedSurfaces()
        }
        for (i, image) in retained.enumerated() {
            XCTAssertTrue(try rgb(image) == reference[i % 2], "A retained video buffer was overwritten")
        }
    }

    func testRepeatedWindowsIDRKeepsCompatibleDecoderButResetsItsPrediction() throws {
        let items = try packets()
        let decoder = PCDecoder(dictionary: true)
        func decode(_ index: Int, sequence: UInt8) throws -> PCFrame {
            let bytes = try wire(items[index])
            let kind = try OfficeWire.header(Data(bytes.prefix(5))).kind
            var body = Data(bytes.dropFirst(5))
            body[5] = sequence
            let frame = try XCTUnwrap(decoder.decode(kind, body))
            XCTAssertEqual(frame.sequence, UInt32(sequence))
            return frame
        }
        let key = try decode(0, sequence: 1)
        weak var session: PCVideoDecoder?
        session = decoder.video
        XCTAssertNotNil(session)
        decoder.releaseUnusedSurfaces()
        XCTAssertTrue(decoder.video === session)
        let predicted = try decode(1, sequence: 2)
        _ = try decode(2, sequence: 3)
        let restart = try decode(0, sequence: 4)
        XCTAssertNotNil(session, "Matching IDR should not tear down the decoder")
        XCTAssertTrue(session === decoder.video)
        XCTAssertTrue(try rgb(key.image) == rgb(restart.image))
        let after = try decode(1, sequence: 5)
        XCTAssertTrue(try rgb(predicted.image) == rgb(after.image))
        // Even with the same codec, an odd, smaller desktop is a new session.
        let resized = try decode(3, sequence: 6)
        XCTAssertNil(session)
        XCTAssertEqual([resized.image.width, resized.image.height], [321, 181])
        weak var smaller: PCVideoDecoder?
        smaller = decoder.video
        XCTAssertNotNil(smaller)
        let raw = try Data(wire(items[3]).dropFirst(24))
        let idr = try AVCAccessUnit(raw)
        XCTAssertEqual(smaller?.acceptsRestart(idr, width: 321, height: 181), true)
        XCTAssertEqual(smaller?.acceptsRestart(idr, width: 322, height: 182), false)
        for parameter in [try XCTUnwrap(idr.sps), try XCTUnwrap(idr.pps)] {
            var altered = raw
            altered[try XCTUnwrap(altered.range(of: parameter)).upperBound - 1] ^= 0x40
            XCTAssertEqual(try smaller?.acceptsRestart(AVCAccessUnit(altered), width: 321, height: 181), false)
        }
        _ = try decode(4, sequence: 7)
        _ = try decode(5, sequence: 8)
        XCTAssertNil(smaller, "A non-video picture must discard the predictor")
    }

    func testResetAfterMatchingVideoStillRequiresSelfContainedIDR() throws {
        let items = try packets()
        let first = try Data(wire(items[0]).dropFirst(5))
        var falselyMarked = try Data(wire(items[1]).dropFirst(5))
        falselyMarked[1] |= 1
        let decoder = PCDecoder()
        _ = try decoder.decode(.h264, first)
        XCTAssertThrowsError(try decoder.decode(.h264, falselyMarked)) { error in
            guard case PCDecoder.Failure.video = error else { return XCTFail("Expected a video error") }
        }
    }

    func testWindowsAccessUnitsAndLosslessRepair() throws {
        let packets = try packets()
        XCTAssertEqual(packets.compactMap { $0["kind"] as? String }, ["H", "H", "H", "H", "H", "F"])
        XCTAssertEqual(packets.compactMap { $0["flags"] as? Int }, [3, 2, 2, 3, 2, 3])
        let decoder = PCDecoder()
        var largestDifference = 0
        for (index, item) in packets.enumerated() {
            let data = try wire(item)
            let header = try OfficeWire.header(data.prefix(5))
            let body = Data(data.dropFirst(5))
            XCTAssertEqual(header.payloadBytes, body.count)
            XCTAssertEqual(String(UnicodeScalar(header.kind.rawValue)), item["kind"] as? String)
            XCTAssertEqual(Int(body[1]), item["flags"] as? Int)
            if header.kind == .h264 {
                let raw = Data(body.dropFirst(19))
                XCTAssertEqual(SHA256.hash(data: raw).hex, item["access_unit_sha256"] as? String)
                let unit = try AVCAccessUnit(raw)
                XCTAssertEqual(unit.types, item["nal_types"] as? [Int])
                XCTAssertEqual(unit.types.filter { $0 == 5 || $0 == 1 }.count, index < 3 ? 4 : 2)
                let coded = try XCTUnwrap(item["coded_size"] as? [Int])
                XCTAssertEqual(coded, index < 3 ? [1280, 720] : [322, 182])
                XCTAssertEqual(unit.isIDR, index == 0 || index == 3)
                if unit.isIDR {
                    let independent = try XCTUnwrap(PCDecoder().decode(header.kind, body))
                    XCTAssertEqual(independent.image.width, index == 0 ? 1280 : 321)
                }
            }
            let frame = try XCTUnwrap(decoder.decode(header.kind, body))
            XCTAssertEqual(frame.isVideoPicture, header.kind == .h264)
            XCTAssertEqual(Int(frame.sequence), index + 1)
            XCTAssertEqual(Int(frame.sequence), item["sequence"] as? Int)
            XCTAssertEqual([frame.image.width, frame.image.height], item["size"] as? [Int])
            XCTAssertEqual([frame.x, frame.y, frame.visible] as NSArray, item["cursor"] as? NSArray)
            let pixels = try rgb(frame.image)
            if header.kind == .tiles {
                var raw = Data()
                for i in stride(from: 0, to: pixels.count, by: 4) { raw.append(contentsOf: pixels[i..<(i + 3)]) }
                XCTAssertEqual(SHA256.hash(data: raw).hex, item["rgb8_sha256"] as? String)
                XCTAssertNil(decoder.hardwareVideo)
                continue
            }
            let samples = try XCTUnwrap(item["rgb_samples"] as? [[Int]])
            XCTAssertEqual(samples.count, 4)
            for point in samples {
                let offset = (point[1] * frame.image.width + point[0]) * 4
                for channel in 0..<3 {
                    let difference = abs(Int(pixels[offset + channel]) - point[2 + channel])
                    XCTAssertLessThanOrEqual(difference, 14, "frame \(index+1), sample \(point), channel \(channel)")
                    largestDifference = max(largestDifference, difference)
                }
            }
            print("PC synthetic AVC #\(frame.sequence), \(frame.image.width)x\(frame.image.height), hardware=\(String(describing: decoder.hardwareVideo))")
        }
        print("PC synthetic AVC maximum RGB channel difference: \(largestDifference)")
    }

    // W-013. Reuse the synthetic green 64x64 PNG, cursor and full reset from
    // the Windows fixtures. Only the envelope geometry and sequence change.
    func testSelfContainedPNGAfterJPEGAndAVC() throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let data = try Data(contentsOf: root.appendingPathComponent("docs/protocol/pc-v3-fixture.json"))
        let fixture = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        let items = try XCTUnwrap(fixture["packets"] as? [[String: Any]])
        let office = try items.filter { ($0["kind"] as? String) != "J" }.map { try Data(wire($0).dropFirst(5)) }
        let video = try packets().map { try Data(wire($0).dropFirst(5)) }
        XCTAssertEqual(Array(office[2][15..<19]), [0, 0, 0, 1])
        XCTAssertEqual(Array(office[2][31..<35]), [0, 0, 0, 161])

        for avc in [false, true] {
            let size = avc ? (321, 181) : (128, 64)
            let base = avc ? video[4] : office[0]
            func next(_ packet: Data, _ sequence: UInt32) -> Data {
                var result = packet
                result.replaceSubrange(2..<6, with: withUnsafeBytes(of: sequence.bigEndian) { Data($0) })
                result.replaceSubrange(6..<10, with: base[6..<10])
                return result
            }
            func start(_ media: PCMediaStream) throws -> PCFrame {
                if avc {
                    guard case .frame = try media.consume(.h264, video[3], geometry: size)
                    else { throw PCDecoder.Failure.video }
                }
                guard case .frame(let frame) = try media.consume(avc ? .h264 : .visual, base, geometry: size)
                else { throw PCDecoder.Failure.image }
                return frame
            }
            for cursorFirst in [false, true] {
                let media = PCMediaStream(video: avc)
                let original = try start(media)
                let initial = try rgb(original.image)
                var sequence = original.sequence
                func apply(_ packet: Data) throws -> PCFrame {
                    sequence += 1
                    guard case .frame(let frame) = try media.consume(.tiles, next(packet, sequence), geometry: size)
                    else { throw PCDecoder.Failure.tile }
                    XCTAssertEqual(frame.sequence, sequence)
                    return frame
                }
                if cursorFirst {
                    let cursor = try apply(office[4])
                    XCTAssertTrue(cursor.image === original.image)
                    XCTAssertEqual([cursor.x, cursor.y], [27, 16])
                    XCTAssertNil(media.hardwareVideo)
                }
                let patch = try apply(office[2])
                XCTAssertNil(media.hardwareVideo)
                XCTAssertEqual([patch.x, patch.y], [18, 8])
                var expected = initial
                for y in 0..<64 {
                    for x in 0..<64 {
                        let i = (y * size.0 + x) * 4
                        expected[i] = 82
                        expected[i + 1] = 168
                        expected[i + 2] = 130
                    }
                }
                XCTAssertTrue(try rgb(patch.image) == expected, "PNG must leave the rest of the base intact")
                let cursor = try apply(office[4])
                XCTAssertTrue(cursor.image === patch.image)
                XCTAssertTrue(cursor.visible)
                let reset = avc ? video[5] : office[1]
                let independent = try XCTUnwrap(PCDecoder().decode(.tiles, reset))
                let restored = try apply(reset)
                XCTAssertTrue(try rgb(restored.image) == rgb(independent.image))
                XCTAssertTrue(try rgb(original.image) == initial)
                XCTAssertTrue(try rgb(patch.image) == expected)
            }
            let media = PCMediaStream(video: avc)
            let frame = try start(media)
            // An ID from a pre-video cache cannot supply the first patch.
            XCTAssertThrowsError(try media.consume(.tiles, next(office[3], frame.sequence + 1), geometry: size))
            let wrong = PCMediaStream(video: avc)
            _ = try start(wrong)
            var mismatch = next(office[2], frame.sequence + 1)
            mismatch[7] &+= 1
            XCTAssertThrowsError(try wrong.consume(.tiles, mismatch, geometry: size))
            if avc {
                let interrupted = PCMediaStream(video: true)
                _ = try start(interrupted)
                guard case .frame = try interrupted.consume(.tiles, next(office[2], 6), geometry: size),
                      case .repair = try interrupted.consume(.h264, next(video[4], 7), geometry: size),
                      case .waiting = try interrupted.consume(.tiles, next(office[2], 8), geometry: size),
                      case .frame = try interrupted.consume(.tiles, next(video[5], 9), geometry: size)
                else { return XCTFail("After F, an AVC prediction needs a new keyframe. Lost bases require reset.") }
            }
        }
    }

    func testWindowsProgressiveRepaintAfterJPEGAndAVC() throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let data = try Data(contentsOf: root.appendingPathComponent("docs/protocol/pc-v3-refine.json"))
        let fixture = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        XCTAssertEqual(fixture["schema"] as? Int, 1)
        XCTAssertEqual(fixture["codec"] as? String, "adaptive-v3")
        XCTAssertEqual(fixture["rate_kbps"] as? Int, 256)
        let items = try XCTUnwrap(fixture["packets"] as? [[String: Any]])
        let decoder = PCDecoder()
        var saved = [(image: CGImage, pixels: [UInt8])]()
        let counts = [0, 0, 64, 8, 0, 1, 1, 64, 6, 0, 72]
        guard items.count == counts.count else { return XCTFail("Expected 11 complete packets") }
        for (index, item) in items.enumerated() {
            let n = index + 1
            let raw = try wire(item)
            let header = try OfficeWire.header(raw.prefix(5))
            let body = Data(raw.dropFirst(5))
            XCTAssertEqual(header.payloadBytes, body.count)
            XCTAssertEqual(header.kind, n == 1 ? .visual : (n == 5 ? .h264 : .tiles))
            XCTAssertEqual(String(UnicodeScalar(header.kind.rawValue)), item["kind"] as? String)
            guard body.count >= 19 else { return XCTFail("Truncated frame \(n)") }
            XCTAssertEqual(Int(body[1]), item["flags"] as? Int)
            XCTAssertEqual(body[1], [1, 5, 11].contains(n) ? 3 : 2)
            if header.kind == .tiles {
                XCTAssertEqual(Array(body[15..<19]), [0, 0, 0, UInt8(counts[index])])
            }
            let frame = try XCTUnwrap(decoder.decode(header.kind, body), "No complete frame at \(n)")
            XCTAssertEqual(Int(frame.sequence), n)
            XCTAssertEqual(n, item["sequence"] as? Int)
            XCTAssertEqual([frame.image.width, frame.image.height], [576, 512])
            XCTAssertEqual([frame.image.width, frame.image.height], item["size"] as? [Int])
            XCTAssertEqual([frame.x, frame.y, frame.visible] as NSArray, item["cursor"] as? NSArray)
            let pixels = try rgb(frame.image)
            if n == 2 || n == 10 {
                XCTAssertTrue(frame.image === saved.last?.image)
                XCTAssertTrue(pixels == saved.last?.pixels)
            }
            if n == 7 { XCTAssertEqual(Array(pixels.suffix(4).prefix(3)), [255, 0, 127]) }
            if [4, 9, 10, 11].contains(n) {
                var rgb8 = Data(capacity: frame.image.width * frame.image.height * 3)
                for i in stride(from: 0, to: pixels.count, by: 4) {
                    rgb8.append(contentsOf: pixels[i..<(i + 3)])
                }
                XCTAssertEqual(SHA256.hash(data: rgb8).hex, item["rgb8_sha256"] as? String, "Frame \(n)")
            }
            saved.append((frame.image, pixels))
        }
        for (index, snapshot) in saved.enumerated() {
            XCTAssertTrue(try rgb(snapshot.image) == snapshot.pixels, "Modified snapshot \(index + 1)")
        }
        XCTAssertTrue(saved[3].pixels == saved[10].pixels)
    }

    func testSlicedAnnexBProducesOneIndependentLengthPrefixedBlock() throws {
        // Delimiters of different lengths, an escaped start code and trailing zero bytes.
        let aud: [UInt8] = [9, 0xf0]
        let sets: [[UInt8]] = [[0x67, 66, 0, 42], [0x68, 0xce]]
        let first: [UInt8] = [0x65, 0x80, 0, 0, 3, 1, 0x1f]
        let second: [UInt8] = [0x65, 0x40, 0x05]
        var wire = Data(repeating: 0xaa, count: 19)
        for (index, nal) in ([aud] + sets + [first, second]).enumerated() {
            wire.append(contentsOf: Array(repeating: UInt8(0), count: 2 + index % 3))
            wire.append(1)
            wire.append(contentsOf: nal)
        }
        wire.append(contentsOf: [0, 0, 0])
        let unit = try AVCAccessUnit(wire.dropFirst(19))
        wire.resetBytes(in: 0..<wire.count)
        XCTAssertTrue(unit.isIDR)
        XCTAssertEqual(unit.types, [9, 7, 8, 5, 5])
        XCTAssertEqual(unit.sps, Data(sets[0]))
        XCTAssertEqual(unit.pps, Data(sets[1]))
        var expected = Data()
        for nal in [aud, first, second] {
            expected.append(contentsOf: [0, 0, 0, UInt8(nal.count)])
            expected.append(contentsOf: nal)
        }
        var decoded = Data(count: CMBlockBufferGetDataLength(unit.block))
        let status = decoded.withUnsafeMutableBytes {
            CMBlockBufferCopyDataBytes(unit.block, atOffset: 0, dataLength: $0.count, destination: $0.baseAddress!)
        }
        XCTAssertEqual(status, noErr)
        XCTAssertEqual(decoded, expected)
    }

    func testAnnexBGuardsAllDelimitersAndUnitLimitsBeforeDecoding() throws {
        let frame = Data([0, 0, 1, 0x41, 0x80])
        for tail in [[0, 0, 1], [0, 0, 1, 1], [0, 0, 1, 1, 0], [0, 0, 1, 1, 128]] as [[UInt8]] {
            XCTAssertThrowsError(try AVCAccessUnit(frame + Data(tail)))
        }
        for invalid in [Data(repeating: 0, count: 100), Data(repeating: 1, count: 98),
                        Data([0, 1]) + frame, Data([0, 0, 1]) + frame] {
            XCTAssertThrowsError(try AVCAccessUnit(invalid))
        }
        let sei = Data([0, 0, 1, 6, 0x80])
        let maximum = (0..<255).reduce(into: Data()) { result, _ in result.append(sei) } + frame
        XCTAssertEqual(try AVCAccessUnit(maximum).types.count, 256)
        XCTAssertThrowsError(try AVCAccessUnit(sei + maximum))
        let longest = frame + Data(repeating: 0x33, count: 1_048_576 - frame.count)
        XCTAssertEqual(CMBlockBufferGetDataLength(try AVCAccessUnit(longest).block), 1_048_577)
        XCTAssertThrowsError(try AVCAccessUnit(longest + Data([0x11])))
    }

    func testRejectsIncompleteOrJoinedPicturesAndDimensionMismatch() throws {
        let packets = try packets()
        let first = try Data(wire(packets[0]).dropFirst(5))
        let second = try Data(wire(packets[1]).dropFirst(5))
        let raw = Data(second.dropFirst(19))
        XCTAssertThrowsError(try AVCAccessUnit(raw + raw))
        XCTAssertThrowsError(try AVCAccessUnit(raw + Data([0, 0, 1])))
        XCTAssertThrowsError(try AVCAccessUnit(Data([0, 0, 1, 0xe5, 0x80])))
        XCTAssertThrowsError(try AVCAccessUnit(Data([0, 0, 0, 1, 0x67, 1, 2, 3])))
        XCTAssertThrowsError(try AVCAccessUnit(Data([2, 1, 3]) + raw))
        XCTAssertThrowsError(try PCDecoder().decode(.h264, second))
        XCTAssertThrowsError(try PCDecoder().decode(.h264, first.dropLast()))
        var mismatch = first
        mismatch[7] = 20
        XCTAssertThrowsError(try PCDecoder().decode(.h264, mismatch))
        var fragment = first
        fragment[1] = 1
        XCTAssertThrowsError(try PCDecoder().decode(.h264, fragment))
        var missingHeaders = second
        missingHeaders[1] = 3
        XCTAssertThrowsError(try PCDecoder().decode(.h264, missingHeaders))
    }

    func testEachDecodedVideoPictureHasLocalStageDurationsOnlyUntilReset() throws {
        let media = PCMediaStream(video: true)
        let payload = try Data(wire(packets()[0]).dropFirst(5))
        XCTAssertNil(media.videoTiming)
        for _ in 0..<2 {
            guard case .frame = try media.consume(.h264, payload, geometry: (1280, 720)) else {
                return XCTFail("No video picture")
            }
            let timing = try XCTUnwrap(media.videoTiming)
            XCTAssertGreaterThanOrEqual(timing.decode, 0)
            XCTAssertGreaterThanOrEqual(timing.conversion, 0)
            XCTAssertGreaterThan(timing.decode + timing.conversion, 0)
            media.discardDisplay()
            XCTAssertNil(media.videoTiming)
        }
    }

    func testThirtyFPSKeepsPredictionButOnlyConvertsTheLastPendingPicture() throws {
        let payloads = try packets().map { try Data(wire($0).dropFirst(5)) }
        let reference = PCDecoder()
        let media = PCMediaStream(video: true, dictionary: true)
        let size = (1280, 720)
        var final: PCFrame?
        for index in 0...2 {
            final = try XCTUnwrap(reference.decode(.h264, payloads[index]))
            let result = try media.consume(.h264, payloads[index], geometry: size, deferVideo: true)
            if index == 0 {
                guard case .frame = result else { return XCTFail("Never delay an IDR") }
                XCTAssertNotNil(media.videoTiming)
            } else {
                guard case .deferred(let sequence) = result else { return XCTFail("Converted a pending picture") }
                XCTAssertEqual(sequence, UInt32(index + 1))
                XCTAssertNil(media.videoTiming)
            }
        }
        guard case .frame(let output) = media.takeVideo() else { return XCTFail("Lost final video") }
        let expected = try XCTUnwrap(final)
        XCTAssertEqual(output.sequence, expected.sequence)
        XCTAssertEqual(output.x, expected.x)
        XCTAssertEqual(output.y, expected.y)
        XCTAssertEqual(output.visible, expected.visible)
        XCTAssertTrue(output.includesPixels && output.isVideoPicture)
        XCTAssertTrue(try rgb(output.image) == rgb(expected.image))
        XCTAssertNotNil(media.videoTiming)
        guard case .waiting = media.takeVideo() else { return XCTFail("Duplicate output") }
    }

    func testNewerImmediateVideoSupersedesPendingWithoutLeavingAStaleTimerPicture() throws {
        let payloads = try packets().map { try Data(wire($0).dropFirst(5)) }
        let size = (1280, 720)
        for regions in [false, true] {
            let media = PCMediaStream(video: true, dictionary: true, regions: regions)
            _ = try media.consume(.h264, payloads[0], geometry: size)
            let result = try media.consume(.h264, payloads[1], geometry: size, deferVideo: true)
            if regions {
                guard case .frame = result else { return XCTFail("Region bases require immediate conversion") }
            } else {
                guard case .deferred(2) = result else { return XCTFail("Expected deferred picture") }
            }
            guard case .frame(let output) = try media.consume(.h264, payloads[2], geometry: size)
            else { return XCTFail("Missing current picture") }
            XCTAssertEqual(output.sequence, 3)
            guard case .waiting = media.takeVideo() else { return XCTFail("Stale prediction") }
        }
    }

    func testDeferredOddVideoBecomesTheBasisOfTheNextCursorUpdate() throws {
        let payloads = try packets().map { try Data(wire($0).dropFirst(5)) }
        let media = PCMediaStream(video: true)
        let reference = PCDecoder()
        let size = (321, 181)
        _ = try reference.decode(.h264, payloads[3])
        let expected = try XCTUnwrap(reference.decode(.h264, payloads[4]))
        _ = try media.consume(.h264, payloads[3], geometry: size)
        guard case .deferred(5) = try media.consume(.h264, payloads[4], geometry: size, deferVideo: true)
        else { return XCTFail("No deferred video") }
        media.releaseUnusedSurfaces()
        XCTAssertTrue(media.hasDeferredVideo)
        var cursor = Data(payloads[4].prefix(15))
        cursor[5] = 6
        cursor += Data(repeating: 0, count: 4)
        let pointer = try XCTUnwrap(reference.decode(.tiles, cursor))
        XCTAssertTrue(pointer.image === expected.image)
        XCTAssertFalse(pointer.includesPixels)
        XCTAssertEqual(reference.retainedCanvasBytes, 0)
        XCTAssertNil(reference.video)
        guard case .frame(let update) = try media.consume(.tiles, cursor, geometry: size)
        else { return XCTFail("Cursor lost its canvas") }
        XCTAssertEqual(update.sequence, 6)
        XCTAssertFalse(update.includesPixels)
        XCTAssertTrue(try rgb(update.image) == rgb(expected.image))
        guard case .waiting = media.takeVideo() else { return XCTFail("Stale video after tiles") }
    }

    func testPendingVideoCannotSurviveDiscardDamageOrWrongGeometry() throws {
        let payloads = try packets().map { try Data(wire($0).dropFirst(5)) }
        let size = (1280, 720)
        for index in 0...2 {
            let media = PCMediaStream(video: true)
            _ = try media.consume(.h264, payloads[0], geometry: size)
            _ = try media.consume(.h264, payloads[1], geometry: size, deferVideo: true)
            if index == 0 {
                media.discardDisplay()
            } else {
                let body = index == 1 ? payloads[2].dropLast() : payloads[2]
                let geometry = index == 1 ? size : (1279, 720)
                guard case .repair = try media.consume(.h264, body, geometry: geometry, deferVideo: true)
                else { return XCTFail("Damaged or resized video must request a new base") }
            }
            XCTAssertNil(media.videoTiming)
            guard case .waiting = media.takeVideo() else { return XCTFail("Stale video after reset") }
        }
    }

    func testDamagedPredictionAsksOnceAndWaitsForCanvasReset() throws {
        let payloads = try packets().map { try Data(wire($0).dropFirst(5)) }
        let media = PCMediaStream(video: true)
        guard case .frame(let first) = try media.consume(.h264, payloads[0], geometry: (1280, 720)) else {
            return XCTFail("Missing keyframe")
        }
        XCTAssertEqual(first.sequence, 1)
        guard case .repair = try media.consume(.h264, payloads[1].dropLast(), geometry: (1280, 720))
        else { return XCTFail("Must request video_error") }
        XCTAssertNil(media.hardwareVideo)
        XCTAssertNil(media.videoTiming)
        for packet in payloads[2...4] {
            guard case .waiting = try media.consume(.h264, packet, geometry: (321, 181))
            else { return XCTFail("No ACK for stale video") }
        }
        var delta = payloads[5]
        delta[1] = 2
        guard case .waiting = try media.consume(.tiles, delta, geometry: (321, 181))
        else { return XCTFail("Do not apply a delta to a lost reference") }
        guard case .frame(let restored) = try media.consume(.tiles, payloads[5], geometry: (321, 181))
        else { return XCTFail("Reset was not applied") }
        XCTAssertEqual(restored.sequence, 6)
        XCTAssertEqual(restored.image.width, 321)
        let office = PCMediaStream(video: false)
        guard case .repair = try office.consume(.h264, payloads[0], geometry: (1280, 720))
        else { return XCTFail("Office mode must decline unsolicited AVC") }
        guard case .waiting = try office.consume(.h264, payloads[1], geometry: (1280, 720))
        else { return XCTFail("Must not flood with video_error") }
    }
}
