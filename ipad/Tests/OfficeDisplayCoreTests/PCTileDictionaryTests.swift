import XCTest
@testable import OfficeDisplayCore

final class PCTileDictionaryTests: XCTestCase {
    // Independent Python zlib.compress / compressobj(zdict=...) streams, RGB top-down.
    private let rgb = Data([255, 0, 0, 0, 255, 0, 0, 0, 255, 255, 255, 255])
    private let compressed = Data([120, 94, 251, 207, 192, 192, 240, 31, 132, 129, 0, 0, 29, 238, 5, 251])
    private let relative = Data([120, 125, 29, 238, 5, 251, 251, 143, 96, 179, 3, 0, 28, 246, 5, 3])

    private func frame(_ seq: UInt32, reset: Bool = false, source: Int = 257,
                       slot: Int = 1, data: Data) -> Data {
        var body = Data([1, reset ? 3 : 2])
        func put(_ v: Int) { body.append(UInt8(v >> 8)); body.append(UInt8(v & 255)) }
        put(Int(seq >> 16)); put(Int(seq & 65535))
        for v in [2, 2, 0, 0] { put(v) }
        body.append(0)
        for v in [0, 1, 0, 0, 2, 2, source, slot, 0, data.count] { put(v) }
        body.append(data)
        return body
    }

    private func colors(_ image: CGImage) throws -> Data {
        let w = image.width, h = image.height
        let context = try XCTUnwrap(CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
            space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue))
        context.draw(image, in: CGRect(x: 0, y: 0, width: w, height: h))
        let bytes = try XCTUnwrap(context.data?.assumingMemoryBound(to: UInt8.self))
        return Data((0..<(w * h * 4)).filter { $0 % 4 != 3 }.map { bytes[$0] })
    }

    #if os(macOS)
    func testRGBTilesKeepOddEdgesOrderAndEarlierSnapshots() throws {
        let decoder = PCDecoder(dictionary: true)
        typealias Patch = (Int, Int, Int, Int, Int, Data?)
        func draw(_ seq: Int, _ patches: [Patch]) throws -> CGImage {
            var body = Data([1, seq == 1 ? 3 : 2])
            func put(_ v: Int) { body.append(UInt8(v >> 8)); body.append(UInt8(v & 255)) }
            for v in [0, seq, 5, 3, 0, 0] { put(v) }
            body.append(0)
            put(0)
            put(patches.count)
            for (x, y, w, h, id, pixels) in patches {
                let z = try pixels.map { try PCTileCodec.pack($0, basis: nil) } ?? Data()
                for v in [x, y, w, h, z.isEmpty ? 0 : 257, id, 0, z.count] { put(v) }
                body.append(z)
            }
            let frame = try decoder.decode(.tiles, body)
            return try XCTUnwrap(frame).image
        }
        let page = Data(0..<45)
        let first = try draw(1, [(0, 0, 5, 3, 1, page)])
        XCTAssertEqual(first.colorSpace?.name, CGColorSpace.sRGB)
        let column = Data(107..<116), row = Data(153..<168)
        let second = try draw(2, [(4, 0, 1, 3, 2, column), (0, 2, 5, 1, 3, row)])
        var edited = page
        edited[12..<15] = column[0..<3]
        edited[27..<30] = column[3..<6]
        edited[30..<45] = row
        decoder.releaseUnusedSurfaces()
        let third = try draw(3, [(0, 0, 5, 3, 1, nil), (0, 0, 1, 3, 2, nil)])
        var reused = page
        for i in 0..<3 { reused[(i * 15)..<(i * 15 + 3)] = column[(i * 3)..<(i * 3 + 3)] }
        XCTAssertEqual(try colors(first), page)
        XCTAssertEqual(try colors(second), edited)
        XCTAssertEqual(try colors(third), reused)
        XCTAssertThrowsError(try draw(4, [(0, 0, 3, 1, 2, nil)]))
    }
    #endif

    func testSlicedTilePacketHonorsEveryFieldBoundaryAndSequenceWrap() throws {
        let packet = frame(UInt32.max, reset: true, slot: 256, data: compressed)
        let decoder = PCDecoder(dictionary: true)
        let padded = Data(repeating: 0xff, count: 7) + packet + Data(repeating: 0, count: 5)
        let body = padded.dropFirst(7).dropLast(5)
        XCTAssertEqual(body.startIndex, 7)
        for end in body.indices {
            let partial = body[..<end]
            XCTAssertThrowsError(try PCDecoder(dictionary: true).decode(.tiles, partial)) { error in
                guard case PCDecoder.Failure.truncated = error else {
                    return XCTFail("Expected truncation at offset \(end - body.startIndex), got \(error)")
                }
            }
        }
        let first = try XCTUnwrap(decoder.decode(.tiles, body))
        XCTAssertEqual(first.sequence, .max)
        XCTAssertEqual(try colors(first.image), rgb)
        let reuse = frame(0, source: 0, slot: 256, data: Data())
        let second = try XCTUnwrap(decoder.decode(.tiles, reuse))
        XCTAssertEqual(second.sequence, 0)
        XCTAssertEqual(try colors(second.image), rgb)
        XCTAssertThrowsError(try PCDecoder(dictionary: true).decode(.tiles, padded.dropFirst(7)))
    }

    func testExistingPCCodecIsOptInAndRequiredOnlyInFirstConfig() throws {
        for mode: PCMode in [.desktop, .view] {
            let config = try mode.configuration(.auto, split: true, dictionary: true)
            let json = try XCTUnwrap(JSONSerialization.jsonObject(with: config.dropFirst(5)) as? [String: Any])
            XCTAssertEqual(json["tile_codec"] as? String, "dict-v1")
            XCTAssertEqual(json["input"] as? Bool, mode == .desktop)
            XCTAssertThrowsError(try mode.configuration(dictionary: true))
            XCTAssertFalse(try String(decoding: mode.configuration(), as: UTF8.self).contains("tile_codec"))
        }
        XCTAssertThrowsError(try PCMode.control.configuration(split: true, dictionary: true))
        XCTAssertThrowsError(try PCMode.text.configuration(dictionary: true))
        XCTAssertEqual(PCTransport.tilesALPN, "handy-pc-tiles-v1")
    }

    func testMixedPythonDictionaryOverwriteSlotAndReference() throws {
        let first = frame(1, reset: true, data: compressed)
        XCTAssertThrowsError(try PCDecoder().decode(.tiles, first))
        let decoder = PCDecoder(dictionary: true)
        let result = try XCTUnwrap(decoder.decode(.tiles, first))
        XCTAssertEqual(try colors(result.image), rgb)
        let second = try XCTUnwrap(decoder.decode(.tiles, frame(2, source: 1, data: relative)))
        var expected = rgb
        expected[11] = 7
        XCTAssertEqual(try colors(second.image), expected)
        let reused = try XCTUnwrap(decoder.decode(.tiles, frame(3, source: 0, data: Data())))
        XCTAssertEqual(try colors(reused.image), expected)
        XCTAssertEqual(try colors(result.image), rgb)
        XCTAssertThrowsError(try decoder.decode(.tiles, frame(4, reset: true, source: 1, data: relative)))
    }

    func testPNGOverwritingPackedRGBIsVisibleAndCannotSupplyAZlibBasis() throws {
        let png = try XCTUnwrap(Data(base64Encoded:
            "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEElEQVR4nGNgNy4AIgYIBQARAgKp3Bcq/gAAAABJRU5ErkJggg=="))
        let decoder = PCDecoder(dictionary: true)
        let first = try XCTUnwrap(decoder.decode(.tiles, frame(1, reset: true, data: compressed)))
        var mixed = frame(2, source: 0, data: png)
        mixed[18] = 3
        mixed.append(frame(2, slot: 2, data: compressed).dropFirst(19))
        mixed.append(frame(2, source: 0, data: Data()).dropFirst(19))
        let next = try XCTUnwrap(decoder.decode(.tiles, mixed))
        let reused = try XCTUnwrap(decoder.decode(.tiles, frame(3, source: 0, slot: 2, data: Data())))
        XCTAssertEqual(try colors(first.image), rgb)
        XCTAssertEqual(try colors(next.image), Data(Array(repeating: [7, 51, 112] as [UInt8], count: 4).joined()))
        XCTAssertEqual(try colors(reused.image), rgb)
        XCTAssertThrowsError(try decoder.decode(.tiles, frame(4, source: 1, data: relative)))
    }

    func testVideoFailureKeepsNegotiationButRequiresAFreshDictionary() throws {
        let stream = PCMediaStream(video: true, dictionary: true)
        let size = (2, 2)
        guard case .frame = try stream.consume(.tiles, frame(1, reset: true, data: compressed),
                                              geometry: size) else { return XCTFail("No first tile") }
        guard case .repair = try stream.consume(.h264, Data(), geometry: size) else { return XCTFail("No reset") }
        for _ in 0..<4 {
            guard case .waiting = try stream.consume(.h264, Data(), geometry: size) else {
                return XCTFail("Queued predictors require a fresh canvas")
            }
        }
        let recovery = frame(7, reset: true, data: compressed)
        guard case .frame(let first) = try stream.consume(.tiles, recovery, geometry: size) else {
            return XCTFail("Lost dict-v1 after video_error")
        }
        XCTAssertEqual(try colors(first.image), rgb)
        guard case .frame(let next) = try stream.consume(.tiles, frame(8, source: 1, data: relative),
                                                        geometry: size) else { return XCTFail("No new basis") }
        XCTAssertEqual(try colors(next.image).last, 7)
    }

    func testMalformedTileOrMissingBasisCannotBecomePixels() throws {
        for (src, slot, payload) in [(1, 1, relative), (257, 1, relative), (258, 1, compressed),
            (257, 0, compressed), (257, 257, compressed), (257, 1, Data()), (257, 1, compressed + Data([0])),
            (257, 1, Data(compressed.dropLast())), (257, 1, Data(repeating: 0, count: 141))] {
            let packet = frame(1, reset: true, source: src, slot: slot, data: payload)
            XCTAssertThrowsError(try PCDecoder(dictionary: true).decode(.tiles, packet))
        }
        let decoder = PCDecoder(dictionary: true)
        _ = try decoder.decode(.tiles, frame(1, reset: true, data: compressed))
        XCTAssertThrowsError(try decoder.decode(.tiles, frame(2, source: 1, data: compressed)))
        XCTAssertThrowsError(try PCTileCodec.unpack(relative, size: 12, basis: Data(repeating: 0, count: 12)))
        XCTAssertThrowsError(try PCTileCodec.unpack(compressed, size: 11, basis: nil))
        XCTAssertThrowsError(try PCTileCodec.unpack(compressed, size: 13, basis: nil))
        XCTAssertThrowsError(try PCTileCodec.unpack(compressed, size: 64*64*3+1, basis: nil))
    }

    #if os(macOS)
    func testRawAndRelativeZlibAreBoundedAndExact() throws {
        for count in [3, 12, 3072, 64*64*3] {
            let raw = Data((0..<count).map { UInt8(truncatingIfNeeded: $0 * 17) })
            for basis in [nil, rgb, raw] {
                let packed = try PCTileCodec.pack(raw, basis: basis)
                XCTAssertLessThanOrEqual(packed.count, raw.count + 128)
                XCTAssertEqual(try PCTileCodec.unpack(packed, size: raw.count, basis: basis), raw)
                XCTAssertThrowsError(try PCTileCodec.unpack(packed + Data([0]), size: raw.count, basis: basis))
            }
        }
    }

    func testRepeatedAnimationCanUseAnOlderBasisWithoutAssumingThePixelsMatch() async throws {
        let encoder = MacFrameEncoder(dictionary: true)
        let decoder = PCDecoder(dictionary: true)
        func image(_ n: Int) throws -> HostPicture {
            try MacTestPicture.draw(320, 192) { context in
                guard n > 0 else { return }
                var random: UInt32 = n == 2 ? 1009 : 711
                for y in 0..<16 {
                    for x in 0..<16 {
                        random = random &* 1664525 &+ 1013904223
                        context.setFillColor(red: CGFloat(random >> 24) / 255,
                            green: CGFloat((random >> 16) & 255) / 255, blue: 0.75, alpha: 1)
                        context.fill(CGRect(x: x*4, y: y*4, width: 4, height: 4))
                    }
                }
                if n == 3 {
                    context.setFillColor(gray: 1, alpha: 1)
                    context.fill(CGRect(x: 10, y: 10, width: 2, height: 2))
                }
            }
        }
        var independent = 0
        for n in 0...3 {
            let picture = try image(n)
            let encoded = try await encoder.encode(picture, sequence: UInt32(n+1), at: Double(n)/30)
            let update = try XCTUnwrap(encoded)
            let packet = update.wire
            let kind = try OfficeWire.header(packet.prefix(5)).kind
            let frame = try XCTUnwrap(decoder.decode(kind, packet.dropFirst(5)))
            if n == 1 { independent = packet.count }
            if n == 3 {
                XCTAssertEqual(kind, .tiles)
                XCTAssertEqual(update.references, 0)
                XCTAssertEqual(packet[32..<34].reduce(0) { $0*256 + Int($1) }, 1)
                XCTAssertLessThan(packet.count, independent / 2)
                XCTAssertTrue(try MacTestPicture.rgba(frame.image) == MacTestPicture.rgba(picture.image))
            }
        }
    }

    func testEncoderNegotiatesRawThenBasisThenCacheWithoutLeakingSpeculativeSlots() async throws {
        let encoder = MacFrameEncoder(dictionary: true)
        let decoder = PCDecoder(dictionary: true)
        func picture(_ number: Int) throws -> HostPicture {
            try MacTestPicture.draw(320, 192) { context in
                context.setFillColor(red: 0.5, green: 0.125, blue: 1, alpha: 1)
                context.fill(CGRect(x: 2, y: 2, width: 58, height: 58))
                if number > 0 {
                    context.setFillColor(red: 1, green: 0, blue: 0, alpha: 1)
                    context.fill(CGRect(x: 3, y: 3, width: number*3, height: 6))
                }
            }
        }
        for (index, variant) in [0, 1, 2, 1].enumerated() {
            let sequence = UInt32(index + 1)
            let picture = try picture(variant)
            if index == 2 {
                do {
                    _ = try await encoder.encode(picture, sequence: sequence, deltaLimit: 24)
                    XCTFail("Rejected tile must not occupy a dictionary slot")
                } catch is MacFrameEncoder.NeedsDrain {}
            }
            let sent = try await encoder.encode(picture, sequence: sequence)
            let packet = try XCTUnwrap(sent).wire
            let kind = try OfficeWire.header(packet.prefix(5)).kind
            if index > 0 {
                XCTAssertEqual(kind, .tiles)
                let source = packet[32..<34].reduce(0) { $0 * 256 + Int($1) }
                XCTAssertEqual(source, [0, 257, 1, 0][index])
            }
            let frame = try XCTUnwrap(decoder.decode(kind, packet.dropFirst(5)))
            XCTAssertEqual(frame.sequence, sequence)
            if index > 0 {
                let crop = CGRect(x: 0, y: 0, width: 64, height: 64)
                let got = try XCTUnwrap(frame.image.cropping(to: crop))
                let ref = try XCTUnwrap(picture.image.cropping(to: crop))
                XCTAssertEqual(try MacTestPicture.rgba(got), try MacTestPicture.rgba(ref))
            }
        }
    }
    #endif
}
