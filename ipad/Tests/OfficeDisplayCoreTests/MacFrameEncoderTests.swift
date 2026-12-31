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

    private let rgb = MacTestPicture.rgba

    func testReturningDocumentKeepsNativeDetailAndReducesBytesOnSlowAcknowledgements() async throws {
        func page(_ edit: Bool) throws -> HostPicture {
            try MacTestPicture.draw(1920, 1080) { canvas in
                canvas.setFillColor(gray: 0.1, alpha: 1)
                canvas.fill(CGRect(x: 0, y: 0, width: 1920, height: 1080))
                canvas.setFillColor(gray: 0.92, alpha: 1)
                for y in stride(from: 64, to: 980, by: 26) {
                    for x in stride(from: 192, to: 400 + y % 240, by: 9) {
                        canvas.fill(CGRect(x: x, y: y, width: 2, height: 13))
                    }
                }
                if edit { canvas.fill(CGRect(x: 717, y: 92, width: 2, height: 13)) }
            }
        }
        let picture = try page(false)
        func sender(_ ack: Double?, modern: Bool = true) -> MacFrameEncoder {
            MacFrameEncoder(strategy: .auto, dictionary: modern, cadence: .smooth, resumeAckMS: ack)
        }
        let regular = try await encode(sender(nil), 12, picture)
        let fast = try await encode(sender(12), 12, picture)
        let legacy = try await encode(sender(510, modern: false), 12, picture)
        let compact = sender(510)
        let slow = try await encode(compact, 12, picture)
        // Only a fresh auto desktop with negotiated smooth dictionary
        // updates should compact the opening document on a fast link.
        let opening = try await encode(sender(nil), 1, picture)
        let office = try await encode(MacFrameEncoder(dictionary: true, cadence: .smooth), 1, picture)
        let standard = try await encode(MacFrameEncoder(strategy: .auto, dictionary: true), 1, picture)
        let low = try await encode(MacFrameEncoder(rateKbps: 2048, strategy: .auto, dictionary: true,
                                                   cadence: .smooth), 1, picture)
        XCTAssertEqual(opening.wire.dropFirst(11), slow.wire.dropFirst(11))
        XCTAssertEqual(office.wire.dropFirst(11), regular.wire.dropFirst(11))
        XCTAssertEqual(standard.wire, office.wire)
        XCTAssertEqual(low.wire, office.wire)
        XCTAssertFalse(opening.softened)
        let decoder = PCDecoder(dictionary: true)
        let before = try decode(regular, PCDecoder(dictionary: true), .visual, 12)
        let after = try decode(slow, decoder, .visual, 12)
        XCTAssertEqual(fast.wire, regular.wire)
        XCTAssertEqual(legacy.wire.count, regular.wire.count)
        let original = try rgb(picture.image), baseline = try rgb(before.image), result = try rgb(after.image)
        var peak = 0, total = 0, oldError = 0, newError = 0
        XCTAssertEqual(before.image.width, after.image.width)
        XCTAssertEqual(before.image.height, after.image.height)
        for index in baseline.indices {
            let difference = abs(Int(baseline[index]) - Int(result[index]))
            peak = max(peak, difference)
            total += difference
            oldError += abs(Int(baseline[index]) - Int(original[index]))
            newError += abs(Int(result[index]) - Int(original[index]))
        }
        // Different ImageIO decode paths round the inverse transform slightly
        // differently. Bound both local differences and absolute source error.
        print("Returning document channel error \(peak) peak, sum \(total), source \(oldError) vs \(newError)")
        XCTAssertLessThanOrEqual(peak, 3)
        XCTAssertLessThan(total, baseline.count / 20)
        XCTAssertLessThanOrEqual(newError, oldError + oldError / 50)
        XCTAssertFalse(slow.softened)
        print("Returning document bytes: regular \(regular.wire.count), slow \(slow.wire.count)")
        XCTAssertLessThan(slow.wire.count, regular.wire.count)
        let edited = try page(true)
        let next = try await encode(compact, 13, edited)
        let patched = try decode(next, decoder, .tiles, 13)
        let offset = (92 * 1920 + 717) * 4
        let expected = try rgb(edited.image)[offset]
        XCTAssertNotEqual(baseline[offset], expected)
        XCTAssertEqual(try rgb(patched.image)[offset], expected)
    }

    func testReturningSparseDocumentUsesOnlyOneCompactPreview() async throws {
        func sparse(_ width: Int) throws -> HostPicture {
            try MacTestPicture.draw(width, 1080) { canvas in
                canvas.setFillColor(gray: 0.12, alpha: 1)
                canvas.fill(CGRect(x: 0, y: 0, width: width, height: 1080))
                canvas.setFillColor(gray: 0.94, alpha: 1)
                for y in stride(from: 48, to: 920, by: 28) {
                    for x in stride(from: 192, to: 316, by: 9) {
                        canvas.fill(CGRect(x: x, y: y, width: 2, height: 11))
                    }
                }
            }
        }
        let before = try sparse(1920), changed = try sparse(1824)
        let normal = MacFrameEncoder(dictionary: true)
        let slow = MacFrameEncoder(dictionary: true, resumeAckMS: 240)
        let first = try await encode(normal, 7, before)
        let reduced = try await encode(slow, 7, before)
        XCTAssertLessThan(reduced.wire.count, first.wire.count)
        let opening = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth)
        let compact = try await encode(opening, 1, before)
        XCTAssertEqual(compact.wire.dropFirst(11), reduced.wire.dropFirst(11))
        let following = try await encode(opening, 2, changed)
        let resized = try await encode(normal, 8, changed)
        let next = try await encode(slow, 8, changed)
        XCTAssertEqual(following.wire.dropFirst(11), resized.wire.dropFirst(11))
        XCTAssertEqual(next.wire, resized.wire)
    }

    func testIdleImageReleasesScratchButPreservesCursorAndDictionary() async throws {
        let encoder = MacFrameEncoder(dictionary: true)
        let decoder = PCDecoder(dictionary: true)
        let a = try MacTestPicture.draw(256, 192)
        let b = try MacTestPicture.draw(256, 192) { canvas in
            canvas.setFillColor(gray: 1, alpha: 1)
            canvas.fill(CGRect(x: 64, y: 64, width: 64, height: 64))
        }
        func send(_ picture: HostPicture, _ sequence: UInt32, _ time: Double) async throws -> Packet? {
            try await encoder.encode(picture, sequence: sequence, at: time, lastInput: time)
        }
        func expectScratch(_ expected: Int) async {
            let bytes = await encoder.retainedScratchBytes
            XCTAssertEqual(bytes, expected)
        }
        let first = try await send(a, 1, 1)
        try decode(XCTUnwrap(first), decoder, .visual, 1)
        let edit = try await send(b, 2, 1.02)
        let edited = try decode(XCTUnwrap(edit), decoder, .tiles, 2)
        let original = try rgb(edited.image)
        let duplicate = try await send(b, 3, 1.04)
        XCTAssertNil(duplicate)
        await expectScratch(256 * 192 * 4)
        let pointer = HostPicture(image: b.image, cursor: CGPoint(x: 12, y: 21))
        let movement = try await send(pointer, 3, 2.5)
        let moved = try decode(XCTUnwrap(movement), decoder, .tiles, 3)
        XCTAssertTrue(edited.image === moved.image)
        XCTAssertFalse(moved.includesPixels)
        await expectScratch(0)
        let clear = try await send(a, 4, 2.52)
        try decode(XCTUnwrap(clear), decoder, .tiles, 4)
        await expectScratch(256 * 192 * 4)
        await encoder.releaseUnusedSurfaces()
        await expectScratch(0)
        let restore = try await send(b, 5, 2.54)
        XCTAssertEqual(restore?.references, 1)
        let restored = try decode(XCTUnwrap(restore), decoder, .tiles, 5)
        XCTAssertEqual(try rgb(restored.image), original)
        XCTAssertEqual(try rgb(edited.image), original)
    }

    func testNativeBGRAFastPathPreservesSnapshotsAndRejectsNonNativeRasters() throws {
        let w = 127, h = 93, row = w * 4
        let space = try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB))
        let order = CGBitmapInfo.byteOrder32Little.rawValue
        let output = try XCTUnwrap(CGContext(data: nil, width: w, height: h, bitsPerComponent: 8,
            bytesPerRow: row, space: space, bitmapInfo: order | CGImageAlphaInfo.noneSkipFirst.rawValue))
        func source(_ alpha: CGImageAlphaInfo, value: UInt8 = 17,
                    padding: Int = 0, gamut: CGColorSpace? = nil) throws -> CGImage {
            let pitch = row + padding
            var bytes = Data(repeating: 0, count: pitch * h)
            for y in 0..<h {
                for x in 0..<w {
                    let i = y * pitch + x * 4
                    bytes[i] = value
                    bytes[i + 1] = UInt8(x)
                    bytes[i + 2] = UInt8(y)
                    bytes[i + 3] = alpha == .noneSkipFirst ? 0 : 160
                }
            }
            return try XCTUnwrap(CGImage(width: w, height: h, bitsPerComponent: 8, bitsPerPixel: 32,
                bytesPerRow: pitch, space: gamut ?? space, bitmapInfo: CGBitmapInfo(rawValue: order | alpha.rawValue),
                provider: XCTUnwrap(CGDataProvider(data: bytes as CFData)), decode: nil,
                shouldInterpolate: false, intent: .defaultIntent))
        }
        XCTAssertTrue(try MacFrameEncoder.copyNativeBGRA(source(.noneSkipFirst), into: output))
        let first = try XCTUnwrap(output.makeImage())
        XCTAssertTrue(try MacFrameEncoder.copyNativeBGRA(source(.premultipliedFirst, value: 44), into: output))
        let second = try XCTUnwrap(output.makeImage())
        let pixels = try XCTUnwrap(output.data).assumingMemoryBound(to: UInt8.self)
        XCTAssertEqual(pixels[3], 255)
        XCTAssertEqual(pixels[w * h * 4 - 1], 255)
        for (image, blue) in [(first, UInt8(17)), (second, 44)] {
            let data = try XCTUnwrap(image.dataProvider?.data)
            let p = try XCTUnwrap(CFDataGetBytePtr(data))
            let last = image.bytesPerRow * (h - 1) + (w - 1) * 4
            withExtendedLifetime(data) {
                XCTAssertEqual([p[0], p[1], p[2]], [blue, 0, 0])
                XCTAssertEqual([p[last], p[last + 1], p[last + 2]], [blue, 126, 92])
            }
        }
        let p3 = try XCTUnwrap(CGColorSpace(name: CGColorSpace.displayP3))
        for other in try [source(.noneSkipFirst, padding: 4), source(.noneSkipFirst, gamut: p3),
                          source(.first), XCTUnwrap(first.cropping(to: CGRect(x: 1, y: 0, width: 80, height: 91)))] {
            XCTAssertFalse(try MacFrameEncoder.copyNativeBGRA(other, into: output))
        }
        XCTAssertEqual(try XCTUnwrap(output.data).assumingMemoryBound(to: UInt8.self)[0], 44)
    }

    func testOpaqueDesktopIgnoresSkipBytesAndCompositesAlphaOnBlack() async throws {
        // Row padding and unused XRGB bytes are not screen content.
        func picture(_ alpha: CGImageAlphaInfo, _ unused: UInt8) throws -> HostPicture {
            let w = 127, h = 95, pitch = 512
            var bytes = Data(repeating: unused, count: h * pitch)
            for y in 0..<h {
                for x in 0..<w {
                    let p = y * pitch + x * 4
                    bytes[p] = 14
                    bytes[p + 1] = 38
                    bytes[p + 2] = 64
                }
            }
            let image = try XCTUnwrap(CGImage(width: w, height: h, bitsPerComponent: 8,
                bitsPerPixel: 32, bytesPerRow: pitch, space: XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB)),
                bitmapInfo: CGBitmapInfo(rawValue: CGBitmapInfo.byteOrder32Little.rawValue | alpha.rawValue),
                provider: XCTUnwrap(CGDataProvider(data: bytes as CFData)), decode: nil,
                shouldInterpolate: false, intent: .defaultIntent))
            return HostPicture(image: image, cursor: nil)
        }
        let encoder = MacFrameEncoder(dictionary: true, cadence: .smooth)
        let first = try picture(.noneSkipFirst, 0)
        _ = try await encoder.encode(first, sequence: 1, at: 1)
        for alpha in [UInt8(127), 255] {
            let same = try await encoder.encode(picture(.noneSkipFirst, alpha), sequence: 2, at: 1.01)
            XCTAssertNil(same, "Only the unused byte changed")
        }
        // Premultiplied components over opaque black have those same RGB values.
        let blended = try await encoder.encode(picture(.premultipliedFirst, 128), sequence: 2, at: 1.02)
        XCTAssertNil(blended)
    }

    func testIdenticalReplacementIsReusedButARejectedEdgePixelIsNot() async throws {
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let first = try MacTestPicture.draw()
        let duplicate = try MacTestPicture.draw()
        let speculative = try MacTestPicture.draw()
        let changed = try MacTestPicture.draw { canvas in
            canvas.setFillColor(red: 1, green: 1, blue: 1, alpha: 1)
            canvas.fill(CGRect(x: 258, y: 130, width: 1, height: 1))
        }
        XCTAssertFalse(first.image === duplicate.image)
        XCTAssertFalse(speculative.image === duplicate.image)
        let initial = try await encoder.encode(first, sequence: 1, at: 1)
        try decode(XCTUnwrap(initial), decoder, .visual, 1)
        for (i, sample) in [duplicate, speculative].enumerated() {
            let before = await encoder.canReusePixels(of: sample)
            XCTAssertFalse(before)
            let packet = try await encoder.encode(sample, sequence: 2, at: 1.01 + Double(i) * 0.01,
                                                   deltaLimit: i == 1 ? 24 : nil, earlyEdit: i == 1)
            XCTAssertNil(packet)
            let after = await encoder.canReusePixels(of: sample)
            XCTAssertTrue(after, "The most recent verified identical surface should skip the next full scan")
        }
        do {
            _ = try await encoder.encode(changed, sequence: 2, at: 1.03, deltaLimit: 24, earlyEdit: true)
            XCTFail("A single pixel still requires payload bytes")
        } catch is MacFrameEncoder.NeedsDrain {}
        let rejected = await encoder.canReusePixels(of: changed)
        XCTAssertFalse(rejected)
        let retained = await encoder.canReusePixels(of: speculative)
        XCTAssertTrue(retained)
        let moved = HostPicture(image: speculative.image, cursor: CGPoint(x: 8, y: 9))
        let pointer = try await encoder.encode(moved, sequence: 2, at: 1.04)
        XCTAssertTrue(pointer?.cursorOnly == true)
        try decode(XCTUnwrap(pointer), decoder, .tiles, 2)
        let edit = try await encoder.encode(changed, sequence: 3, at: 1.05)
        XCTAssertEqual(edit?.patches, 1)
        let frame = try decode(XCTUnwrap(edit), decoder, .tiles, 3)
        XCTAssertEqual(try rgb(frame.image), try rgb(changed.image))
        let stale = await encoder.canReusePixels(of: speculative)
        XCTAssertFalse(stale)
    }

    func testRetainedSurfaceAllowsPointerAndRepairWithoutCorruptingTheNextDelta() async throws {
        let encoder = MacFrameEncoder(cadence: .smooth), decoder = PCDecoder()
        let still = try MacTestPicture.sample(1)
        let moved = HostPicture(image: still.image, cursor: CGPoint(x: 42, y: 63))
        let changed = try MacTestPicture.sample(2, cursor: moved.cursor)
        let first = try await encoder.encode(still, sequence: 1, at: 1)
        try decode(XCTUnwrap(first), decoder, .visual, 1)
        let pointer = try await encoder.encode(moved, sequence: 2, at: 1.02)
        XCTAssertTrue(pointer?.cursorOnly == true)
        try decode(XCTUnwrap(pointer), decoder, .tiles, 2)
        let quiet = try await encoder.encode(moved, sequence: 3, at: 1.04)
        XCTAssertNil(quiet)
        let repair = try await encoder.encode(moved, sequence: 3, at: 2)
        XCTAssertTrue(repair?.isRepair == true)
        try decode(XCTUnwrap(repair), decoder, .tiles, 3)
        var m = MacHostMetrics(start: 1)
        XCTAssertTrue(m.record(repair, began: 1.97, captured: 1.99, now: 2))
        XCTAssertEqual(m.framesPerSecond, 1)
        XCTAssertEqual(m.pictureUpdatesPerSecond, 0)
        do {
            _ = try await encoder.encode(changed, sequence: 4, at: 2.1, deltaLimit: 24)
            XCTFail("No room for edits, retain the last committed image")
        } catch is MacFrameEncoder.NeedsDrain {}
        let unchanged = try await encoder.encode(moved, sequence: 4, at: 2.12)
        XCTAssertNil(unchanged)
        let actual = try await encoder.encode(changed, sequence: 4, at: 2.14)
        let frame = try decode(XCTUnwrap(actual), decoder, .tiles, 4)
        XCTAssertEqual(actual?.patches, 2)
        XCTAssertEqual(try rgb(frame.image), try rgb(changed.image))
    }

    func testEarlyEditRequiresEveryTileToFitBeforeCommittingCacheAndCursor() async throws {
        let encoder = MacFrameEncoder(), control = MacFrameEncoder(), decoder = PCDecoder()
        let base = try MacTestPicture.sample(1)
        let point = CGPoint(x: 127, y: 63)
        let edit = try MacTestPicture.sample(2, cursor: point)
        let reuse = try MacTestPicture.sample(3, cursor: point)
        try decode(try await encode(encoder, 1, base), decoder, .visual, 1)
        _ = try await encode(control, 1, base)
        let expected = try await encode(control, 2, edit)
        XCTAssertEqual(expected.patches, 2)
        do {
            _ = try await encoder.encode(edit, sequence: 2, deltaLimit: expected.wire.count - 1, earlyEdit: true)
            XCTFail("A partial edit would make the next cache reference unsafe")
        } catch is MacFrameEncoder.NeedsDrain {}
        let unchanged = try await encoder.encode(base, sequence: 2)
        XCTAssertNil(unchanged)
        let result = try await encoder.encode(edit, sequence: 2, deltaLimit: expected.wire.count, earlyEdit: true)
        let packet = try XCTUnwrap(result)
        XCTAssertEqual(packet.early, .edit)
        XCTAssertEqual(packet.wire, expected.wire)
        try decode(packet, decoder, .tiles, 2)
        let reference = try await encode(encoder, 3, reuse)
        let normal = try await encode(control, 3, reuse)
        XCTAssertEqual(reference.references, 1)
        XCTAssertEqual(reference.wire, normal.wire)
        let final = try decode(reference, decoder, .tiles, 3)
        XCTAssertEqual(try rgb(final.image), try rgb(reuse.image))
    }

    func testEarlyEditLeavesScrollAndQuietRepairToNormalSampling() async throws {
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let page = try MacTestPicture.scrolling(0, width: 1024, height: 768)
        let edited = try MacTestPicture.scrolling(0, width: 1024, height: 768, edit: true)
        let moved = try MacTestPicture.scrolling(31, width: 1024, height: 768, edit: true)
        try decode(try await encode(encoder, 1, page), decoder, .visual, 1)
        _ = try await encoder.encode(page, sequence: 2, at: 0)
        let silent = try await encoder.encode(page, sequence: 2, at: 1, deltaLimit: 16_384, earlyEdit: true)
        XCTAssertNil(silent, "A probe must not send even a ready repair")
        let result = try await encoder.encode(edited, sequence: 2, at: 1.1, deltaLimit: 3200, earlyEdit: true)
        let update = try XCTUnwrap(result)
        XCTAssertEqual(update.early, .edit)
        XCTAssertEqual(update.patches, 1)
        try decode(update, decoder, .tiles, 2)
        do {
            _ = try await encoder.encode(moved, sequence: 3, at: 1.3, deltaLimit: 16_384, earlyEdit: true)
            XCTFail("Large scrolls must retain the prior canvas until the scheduled capture")
        } catch is MacFrameEncoder.NeedsDrain {}
        let next = try await encoder.encode(moved, sequence: 3, at: 1.4)
        let scroll = try XCTUnwrap(next)
        XCTAssertTrue(scroll.isScroll)
        XCTAssertNil(scroll.early)
        var last = try decode(scroll, decoder, .tiles, 3)
        for tick in 2...12 {
            let number = last.sequence + 1
            if let repair = try await encoder.encode(moved, sequence: number, at: Double(tick)) {
                XCTAssertTrue(repair.isRepair)
                last = try decode(repair, decoder, .tiles, number)
            }
        }
        XCTAssertEqual(try rgb(last.image), try rgb(moved.image))
    }

    func testConsecutiveScrollRechecksBlankEdgesAndEveryPixelBeforeReusingAnOffset() async throws {
        let width = 768, height = 448
        func page(_ offset: Int, dot: Bool = false, margin: Int = 0) throws -> HostPicture {
            try MacTestPicture.draw(width, height) { c in
                c.setFillColor(gray: 1, alpha: 1)
                c.fill(CGRect(x: 0, y: 0, width: width, height: height))
                c.setFillColor(gray: 0, alpha: 1)
                for y in stride(from: 0, to: height + 150, by: 13) {
                    let line = y - offset
                    c.fill(CGRect(x: margin, y: line, width: 385 + (y * 29) % 241 - margin, height: 5))
                    c.fill(CGRect(x: width - 6, y: line, width: 6, height: 5))
                }
                if dot {
                    c.setFillColor(red: 1, green: 0, blue: 0, alpha: 1)
                    c.fill(CGRect(x: 207, y: 215, width: 1, height: 1))
                }
            }
        }
        for dictionary in [false, true] {
            let encoder = MacFrameEncoder(dictionary: dictionary, cadence: .smooth)
            let decoder = PCDecoder(dictionary: dictionary)
            let initial = try page(0)
            let preview = try await encoder.encode(initial, sequence: 1, at: 0)
            var last = try decode(XCTUnwrap(preview), decoder, .visual, 1)
            for t in 1...10 {
                let n = last.sequence + 1
                if let packet = try await encoder.encode(initial, sequence: n, at: Double(t)) {
                    last = try decode(packet, decoder, .tiles, n)
                }
            }
            XCTAssertEqual(try rgb(last.image), try rgb(initial.image))
            let offsets = [9, 18, 27, 36, 45, 54, 63, 54, 45, 31, 17, 3, 12, 21, 30, 39]
            let fastSteps: Set<Int> = [1, 2, 3, 6, 8, 10, 11, 14]
            for (i, offset) in offsets.enumerated() {
                let source = try page(offset, dot: i == 4, margin: i >= 12 ? 28 : 0)
                let n = last.sequence + 1
                let now = 11 + Double(i) / 60 + (i == 15 ? 2 : 0)
                if i == 2 {
                    // A different, unpaid displacement must not become the next hint.
                    do {
                        _ = try await encoder.encode(page(39), sequence: n, at: now - 0.004, deltaLimit: 24)
                        XCTFail("An unpaid shift advanced the reference")
                    } catch is MacFrameEncoder.NeedsDrain {}
                }
                let encoded = try await encoder.encode(source, sequence: n, at: now)
                let packet = try XCTUnwrap(encoded)
                XCTAssertTrue(packet.isScroll, "step \(i)")
                let displacement = offset - (i == 0 ? 0 : offsets[i - 1])
                let exposed = displacement > 0 ? (height - displacement)..<height : 0..<(-displacement)
                XCTAssertEqual(packet.repeatedScrollScan, fastSteps.contains(i) ? exposed : nil, "step \(i)")
                last = try decode(packet, decoder, .tiles, n)
                XCTAssertEqual(try rgb(last.image), try rgb(source.image), "step \(i)")
            }
        }
    }

    func testChangingScrollSpeedRechecksTheDocumentInBothDirections() async throws {
        let measure = ProcessInfo.processInfo.environment["HANDY_SCROLL_TRIAL"] == "1"
        let (w, h) = measure ? (1920, 1080) : (768, 448)
        let steps = [5, 6, 8, 11, 14, 16, 17, 15, 12, 9, 7, 6]
        let repeats = measure ? 5 : 1
        let forwards = Array(repeating: steps, count: repeats).flatMap { $0 }
        let deltas = forwards + forwards.reversed().map { -$0 }
        func page(_ offset: Int, edited: Bool = false) throws -> HostPicture {
            try MacTestPicture.draw(w, h) { c in
                c.setFillColor(gray: 1, alpha: 1)
                c.fill(CGRect(x: 0, y: 0, width: w, height: h))
                c.setFillColor(gray: 0, alpha: 1)
                c.clip(to: CGRect(x: 64, y: 29, width: w-128, height: h-73))
                for y in stride(from: 0, to: h + offset, by: 13) {
                    c.fill(CGRect(x: 64, y: y-offset, width: 256 + y*29 % (w-418), height: 5))
                    c.fill(CGRect(x: w-68, y: y-offset, width: 4, height: 5))
                }
                if edited {
                    c.setFillColor(red: 1, green: 0, blue: 0, alpha: 1)
                    c.fill(CGRect(x: 207, y: 215, width: 1, height: 1))
                }
            }
        }
        let encoder = MacFrameEncoder(dictionary: true, cadence: .smooth)
        let decoder = PCDecoder(dictionary: true)
        let initial = try page(0)
        let preview = try await encoder.encode(initial, sequence: 1, at: 0)
        var last = try decode(XCTUnwrap(preview), decoder, .visual, 1)
        for tick in 1...12 {
            let n = last.sequence + 1
            if let packet = try await encoder.encode(initial, sequence: n, at: Double(tick)) {
                last = try decode(packet, decoder, .tiles, n)
            }
        }
        XCTAssertEqual(try rgb(last.image), try rgb(initial.image))
        var offset = 0, fast = 0, bytes = 0
        var elapsed = [Double]()
        for (i, delta) in deltas.enumerated() {
            offset += delta
            let next = try page(offset, edited: !measure && i == 6)
            let n = last.sequence + 1
            let start = ProcessInfo.processInfo.systemUptime
            let encoded = try await encoder.encode(next, sequence: n, at: 13 + Double(i) / 60)
            elapsed.append((ProcessInfo.processInfo.systemUptime - start) * 1000)
            let packet = try XCTUnwrap(encoded)
            XCTAssertTrue(packet.isScroll, "step \(i)")
            if let rows = packet.repeatedScrollScan {
                fast += 1
                // Include the fixed footer/header when newly exposed pixels
                // are inside the document rather than at the display edge.
                XCTAssertEqual(delta > 0 ? rows.upperBound : rows.lowerBound, delta > 0 ? h : 0)
                XCTAssertLessThanOrEqual(rows.count, abs(delta) + (delta > 0 ? 44 : 29))
            }
            if !measure && [0, 6, 7, forwards.count].contains(i) { XCTAssertNil(packet.repeatedScrollScan) }
            bytes += packet.wire.count
            last = try decode(packet, decoder, .tiles, n)
            XCTAssertEqual(try rgb(last.image), try rgb(next.image), "step \(i)")
        }
        if measure {
            let sorted = elapsed.sorted()
            print("scroll-speed frames=\(deltas.count) fast=\(fast) bytes=\(bytes) " +
                  "median_ms=\(sorted[sorted.count/2]) p95_ms=\(sorted[sorted.count*95/100])")
        } else {
            XCTAssertGreaterThanOrEqual(fast, deltas.count - 5)
        }
    }

    func testRepeatedScrollKeepsBothEndsOfAnExposedStripWiderThanOneTile() async throws {
        let w = 577, h = 419, distance = 65
        func page(_ offset: Int, mark rows: Range<Int>? = nil) throws -> HostPicture {
            try MacTestPicture.draw(w, h) { c in
                c.setFillColor(gray: 1, alpha: 1)
                for y in stride(from: 0, to: h + 2 * distance, by: 11) {
                    c.fill(CGRect(x: 0, y: y - offset, width: 302 + (y * 7) % 251, height: 4))
                    c.fill(CGRect(x: w - 3, y: y - offset, width: 3, height: 4))
                }
                if let rows {
                    c.setFillColor(red: 1, green: 0, blue: 0, alpha: 1)
                    for y in [rows.lowerBound, rows.upperBound - 1] {
                        c.fill(CGRect(x: w - 1, y: y, width: 1, height: 1))
                    }
                }
            }
        }
        let encoder = MacFrameEncoder(dictionary: true, cadence: .smooth)
        let decoder = PCDecoder(dictionary: true)
        let initial = try page(0)
        let preview = try await encoder.encode(initial, sequence: 1, at: 0)
        var last = try decode(XCTUnwrap(preview), decoder, .visual, 1)
        for tick in 1...10 {
            let n = last.sequence + 1
            if let update = try await encoder.encode(initial, sequence: n, at: Double(tick)) {
                last = try decode(update, decoder, .tiles, n)
            }
        }
        XCTAssertEqual(try rgb(last.image), try rgb(initial.image))
        let bottom = (h - distance)..<h, top = 0..<distance
        for (i, offset) in [distance, 2 * distance, distance, 0].enumerated() {
            let rows = i == 1 ? bottom : (i == 3 ? top : nil)
            let source = try page(offset, mark: rows)
            let n = last.sequence + 1
            let encoded = try await encoder.encode(source, sequence: n, at: 11 + Double(i) / 60)
            let packet = try XCTUnwrap(encoded)
            XCTAssertTrue(packet.isScroll, "step \(i)")
            XCTAssertEqual(packet.repeatedScrollScan, rows, "step \(i)")
            last = try decode(packet, decoder, .tiles, n)
            XCTAssertEqual(try rgb(last.image), try rgb(source.image), "step \(i)")
        }
    }

    func testNarrowScrollWaitsForExactPixelsThenCopiesAndRepairsInBothDirections() async throws {
        let width = 1366, height = 768, left = 320, right = 512
        func page(_ offset: Int, edit: Bool = false) throws -> HostPicture {
            try MacTestPicture.draw(width, height) { canvas in
                canvas.setFillColor(gray: 1, alpha: 1)
                canvas.fill(CGRect(x: 0, y: 0, width: width, height: height))
                // Narrow text area with a fixed neighbour at each edge.
                for y in stride(from: 0, to: height + 80, by: 13) {
                    canvas.setFillColor(gray: 0, alpha: 1)
                    canvas.fill(CGRect(x: left, y: y - offset, width: 140 + y * 29 % 51, height: 5))
                }
                if edit {
                    canvas.setFillColor(red: 1, green: 0, blue: 0, alpha: 1)
                    canvas.fill(CGRect(x: left + 75, y: 335, width: 1, height: 1))
                }
            }
        }
        for dictionary in [false, true] {
            let encoder = MacFrameEncoder(strategy: .auto, dictionary: dictionary, cadence: .smooth)
            let decoder = PCDecoder(dictionary: dictionary)
            let preview = try await encoder.encode(page(0), sequence: 1, at: 0)
            try decode(XCTUnwrap(preview), decoder, .visual, 1)
            let first = try await encoder.encode(page(9), sequence: 2, at: 0.25)
            let initial = try XCTUnwrap(first)
            XCTAssertFalse(initial.isScroll, "Finish the visible strips of the first JPEG before reusing them")
            XCTAssertGreaterThanOrEqual(initial.patches, 24)
            var last = try decode(initial, decoder, .tiles, 2)
            let next = try page(18, edit: true)
            do {
                _ = try await encoder.encode(next, sequence: 3, at: 0.26, deltaLimit: 24)
                XCTFail("A deferred COPY must leave its previous surface and cache intact")
            } catch is MacFrameEncoder.NeedsDrain { }
            let final = try page(0)
            for (i, source) in [next, try page(27), try page(18), final].enumerated() {
                let number = last.sequence + 1
                let result = try await encoder.encode(source, sequence: number, at: 0.28 + Double(i) / 60)
                let packet = try XCTUnwrap(result)
                XCTAssertTrue(packet.isScroll, "Did not reuse the narrow scrolling pane at step \(i)")
                XCTAssertLessThan(packet.patches, initial.patches / 2)
                last = try decode(packet, decoder, .tiles, number)
                let actual = try rgb(last.image), expected = try rgb(source.image)
                // Exact text and a one-pixel edit between sampled columns.
                for y in 0..<height {
                    let bytes = ((y * width + left) * 4)..<((y * width + right) * 4)
                    guard actual[bytes] == expected[bytes] else {
                        return XCTFail("Text or the interleaved edit changed on row \(y)")
                    }
                }
            }
            for t in 1...16 {
                let number = last.sequence + 1
                if let packet = try await encoder.encode(final, sequence: number, at: Double(t)) {
                    XCTAssertTrue(packet.isRepair)
                    last = try decode(packet, decoder, .tiles, number)
                }
            }
            XCTAssertEqual(try rgb(last.image), try rgb(final.image))
        }
    }

    func testNarrowScrollDoesNotCopySkippedPhotoAfterRepairScanEnds() async throws {
        let photo = try textured(columns: 1, rows: 1, noisyLines: 40).image
        func page(_ offset: Int) throws -> HostPicture {
            try MacTestPicture.draw(832, 512) { canvas in
                canvas.setFillColor(gray: 1, alpha: 1)
                canvas.fill(CGRect(x: 0, y: 0, width: 832, height: 512))
                for y in stride(from: 0, to: 580, by: 13) {
                    canvas.setFillColor(gray: 0, alpha: 1)
                    canvas.fill(CGRect(x: 256, y: y - offset, width: 84 + y * 29 % 44, height: 4))
                }
                canvas.draw(photo, in: CGRect(x: 256, y: 192 - offset, width: 64, height: 64))
            }
        }
        let encoder = MacFrameEncoder(strategy: .office), decoder = PCDecoder()
        let original = try page(0)
        var last = try decode(try await encode(encoder, 1, original), decoder, .visual, 1)
        var repaired = 0
        for tick in 1...8 {
            let n = last.sequence + 1
            if let p = try await encoder.encode(original, sequence: n, at: Double(tick)) {
                repaired += p.patches
                last = try decode(p, decoder, .tiles, n)
            }
        }
        XCTAssertEqual(repaired, 13 * 8 - 1)
        XCTAssertNotEqual(try rgb(last.image), try rgb(original.image))
        for offset in [9, 18] {
            let moved = try page(offset), n = last.sequence + 1
            let result = try await encoder.encode(moved, sequence: n, at: 9 + Double(offset) / 60)
            let p = try XCTUnwrap(result)
            XCTAssertEqual(p.isScroll, offset == 18, "Only reuse the photograph once the remote pixels are exact")
            last = try decode(p, decoder, .tiles, n)
            XCTAssertEqual(try rgb(last.image), try rgb(moved.image))
        }
    }

    func testQuietScrollSharpensTextWithinOneTickAndYieldsToNewInput() async throws {
        let page = try MacTestPicture.scrolling(0, width: 768, height: 512)
        let moved = try MacTestPicture.scrolling(37, width: 768, height: 512)
        let encoder = MacFrameEncoder(rateKbps: 4096, cadence: .smooth)
        let decoder = PCDecoder()
        let preview = try await encoder.encode(page, sequence: 1, at: 0)
        _ = try decode(XCTUnwrap(preview), decoder, .visual, 1)
        let shifted = try await encoder.encode(moved, sequence: 2, at: 0.2, lastInput: 0.18)
        let scroll = try XCTUnwrap(shifted)
        XCTAssertTrue(scroll.isScroll)
        var last = try decode(scroll, decoder, .tiles, 2)
        for now in [0.25, 0.49] {
            let busy = try await encoder.encode(moved, sequence: 3, at: now, lastInput: 0.18, afterScroll: true)
            XCTAssertNil(busy)
        }
        let interrupted = try await encoder.encode(moved, sequence: 3, at: 0.50, lastInput: 0.4, afterScroll: true)
        XCTAssertNil(interrupted)
        let pending = try await encoder.encode(moved, sequence: 3, at: 0.65, lastInput: 0.4,
                                               afterScroll: true, deltaLimit: 24)
        XCTAssertNil(pending)
        let eligible = try await encoder.encode(moved, sequence: 3, at: 0.65, lastInput: 0.4, afterScroll: true)
        let first = try XCTUnwrap(eligible)
        XCTAssertTrue(first.isRepair)
        XCTAssertLessThanOrEqual(first.wire.count, 4096 * 125 / 60)
        last = try decode(first, decoder, .tiles, 3)
        let typing = try await encoder.encode(moved, sequence: 4, at: 0.76, lastInput: 0.71)
        XCTAssertNil(typing)
        for tick in 2...10 {
            let n = last.sequence + 1
            guard let packet = try await encoder.encode(moved, sequence: n, at: Double(tick)) else { break }
            XCTAssertTrue(packet.isRepair)
            last = try decode(packet, decoder, .tiles, n)
        }
        XCTAssertEqual(try rgb(last.image), try rgb(moved.image))
        let done = try await encoder.encode(moved, sequence: last.sequence + 1, at: 12)
        XCTAssertNil(done)
        print("wheel-repair stable_ms=250 first_bytes=\(first.wire.count) first_tiles=\(first.patches)")
    }

    func testSettledDocumentRestoresSharpEdgesThenStopsSending() async throws {
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let document = try MacTestPicture.document()
        let original = try rgb(document.image)
        let packet = try await encode(encoder, 1, document)
        let preview = try decode(packet, decoder, .visual, 1)
        XCTAssertNotEqual(try rgb(preview.image), original)
        let settling = try await encoder.encode(document, sequence: 2, at: 15)
        XCTAssertNil(settling)
        let pending = try await encoder.encode(document, sequence: 2, at: 15.49)
        XCTAssertNil(pending)
        let ready = try await encoder.encode(document, sequence: 2, at: 15.5)
        let repair = try XCTUnwrap(ready)
        let restored = try decode(repair, decoder, .tiles, 2)
        XCTAssertEqual(try rgb(restored.image), original)
        let idle = try await encoder.encode(document, sequence: 3, at: 27)
        XCTAssertNil(idle)
    }

    func testSmoothPlainTilesRepairWhileTheCaretKeepsBlinking() async throws {
        // Android PC v4 and older PC clients can lack dict-v1. A caret can
        // change every frame even if the rest of the document is at rest.
        for (rate, strategy) in [(1024, PCStrategy.office), (1024, .auto), (4096, .auto)] {
            let encoder = MacFrameEncoder(rateKbps: rate, strategy: strategy, dictionary: false, cadence: .smooth)
            let decoder = PCDecoder()
            let images = try [false, true].map { try MacTestPicture.document(1025, 769, edited: $0) }
            let preview = try await encode(encoder, 1, images[0])
            var frame = try decode(preview, decoder, .visual, 1)
            var restored = 0
            for index in 1...48 {
                let sequence = UInt32(index + 1)
                let update = try await encoder.encode(images[index % 2], sequence: sequence,
                    at: Double(index) / 10, lastInput: 0.4, deltaLimit: 4096)
                let packet = try XCTUnwrap(update)
                XCTAssertLessThanOrEqual(packet.wire.count, min(4096, rate * 125 / 60))
                XCTAssertFalse(packet.isRepair)
                if index < 9 { XCTAssertEqual(packet.patches, 1) }
                restored += packet.patches - 1
                frame = try decode(packet, decoder, .tiles, sequence)
            }
            XCTAssertEqual(restored, 17 * 13 - 1)
            XCTAssertTrue(try rgb(frame.image) == rgb(images[0].image))
            let idle = try await encoder.encode(images[0], sequence: 50, at: 10)
            XCTAssertNil(idle)
        }
    }

    func testSmoothAndroidPointerCanRestoreStillDocumentWithinOneTick() async throws {
        // RC 2 Android's Mac / Handy PC connection defaults to office, 1024 and no dictionary.
        // Repeated pointer feedback must not leave the page behind it at preview quality.
        let base = try MacTestPicture.document(1025, 769)
        let edited = try MacTestPicture.document(1025, 769, edited: true)
        for blinking in [false, true] {
            let encoder = MacFrameEncoder(rateKbps: 1024, strategy: .office, dictionary: false, cadence: .smooth)
            let decoder = PCDecoder()
            let preview = try await encoder.encode(base, sequence: 1, at: 1)
            var result = try decode(XCTUnwrap(preview), decoder, .visual, 1)
            var restored = 0
            for tick in 1...96 {
                let x = tick + 12, point = CGPoint(x: x, y: 12)
                let frame = HostPicture(image: blinking && tick % 2 == 1 ? edited.image : base.image, cursor: point)
                let id = UInt32(tick + 1)
                let budget = tick == 39 ? (blinking ? 55 : 24) : 4096
                let update = try await encoder.encode(frame, sequence: id, at: 1 + Double(tick) / 60,
                                                       lastInput: 1.1, deltaLimit: budget)
                let packet = try XCTUnwrap(update)
                XCTAssertLessThanOrEqual(packet.wire.count, min(budget, 1024 * 125 / 60))
                let extra = packet.patches - (blinking ? 1 : 0)
                if tick <= 35 || tick == 39 { XCTAssertEqual(extra, 0) }
                restored += extra
                result = try decode(packet, decoder, .tiles, id)
                XCTAssertEqual(Int(result.x), x)
            }
            XCTAssertEqual(restored, 17 * 13 - (blinking ? 1 : 0))
            XCTAssertTrue(try rgb(result.image) == rgb(base.image))
        }
    }

    func testSparseAnimationRepairsTextWithinSpareBudgetWithoutDelayingInput() async throws {
        let encoder = MacFrameEncoder(rateKbps: 1024, dictionary: true)
        let decoder = PCDecoder(dictionary: true)
        let images = try [false, true].map { try MacTestPicture.document(1025, 769, edited: $0) }
        let preview = try await encode(encoder, 1, images[0])
        var frame = try decode(preview, decoder, .visual, 1)
        var repairs = 0
        for index in 1...36 {
            let sequence = UInt32(index + 1)
            let cap = index == 10 ? 55 : 4096
            let update = try await encoder.encode(images[index % 2], sequence: sequence,
                at: Double(index) / 10, lastInput: 0.4, deltaLimit: cap)
            let packet = try XCTUnwrap(update)
            XCTAssertLessThanOrEqual(packet.wire.count, cap)
            XCTAssertFalse(packet.isRepair, "The current edit must take priority")
            if index < 9 || index == 10 { XCTAssertEqual(packet.patches, 1) }
            repairs += packet.patches - 1
            frame = try decode(packet, decoder, .tiles, sequence)
        }
        XCTAssertEqual(repairs, 17 * 13 - 1)
        XCTAssertTrue(try rgb(frame.image) == rgb(images[0].image))
        let idle = try await encoder.encode(images[0], sequence: 38, at: 10)
        XCTAssertNil(idle)
    }

    func testSlowLinkRepairsOnceWithinBudgetAndInterleavesCurrentPixels() async throws {
        let encoder = MacFrameEncoder(rateKbps: 256), decoder = PCDecoder()
        let base = try MacTestPicture.document(1025, 769)
        let edited = try MacTestPicture.document(1025, 769, edited: true)
        let first = try await encode(encoder, 1, base)
        try decode(first, decoder, .visual, 1)
        // A delayed ACK is not evidence of a still scene. Start timing at the first repeat.
        for now in [40.0, 40.99] {
            let result = try await encoder.encode(base, sequence: 2, at: now)
            XCTAssertNil(result)
        }
        let second = try await encoder.encode(base, sequence: 2, at: 41)
        let correction = try XCTUnwrap(second)
        XCTAssertLessThanOrEqual(correction.wire.count, 3200)
        try decode(correction, decoder, .tiles, 2)
        let third = try await encoder.encode(edited, sequence: 3, at: 41.1)
        let edit = try XCTUnwrap(third)
        XCTAssertEqual(edit.patches, 1)
        var frame = try decode(edit, decoder, .tiles, 3)
        var repaired = correction.patches
        for number in 4...15 {
            let next = try await encoder.encode(edited, sequence: UInt32(number), at: Double(number) + 42)
            guard let packet = next else { break }
            XCTAssertLessThanOrEqual(packet.wire.count, 3200)
            XCTAssertLessThanOrEqual(packet.patches, 64)
            repaired += packet.patches
            frame = try decode(packet, decoder, .tiles, UInt32(number))
        }
        XCTAssertEqual(repaired, 17 * 13)
        XCTAssertEqual(try rgb(frame.image), try rgb(edited.image))
        let idle = try await encoder.encode(edited, sequence: frame.sequence &+ 1, at: 100)
        XCTAssertNil(idle)
    }

    func testMotionRestartsQuietPeriodAndNewJPEGDiscardsPreviousWork() async throws {
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let black = try MacTestPicture.sample(1)
        let stripe = try MacTestPicture.sample(2)
        let moved = try MacTestPicture.sample(2, cursor: CGPoint(x: 48, y: 3))
        try decode(try await encode(encoder, 1, black), decoder, .visual, 1)
        _ = try await encoder.encode(black, sequence: 2, at: 0)
        let change = try await encoder.encode(stripe, sequence: 2, at: 0.48)
        let delta = try XCTUnwrap(change)
        XCTAssertEqual(delta.patches, 2)
        try decode(delta, decoder, .tiles, 2)
        let afterMotion = try await encoder.encode(stripe, sequence: 3, at: 0.6)
        XCTAssertNil(afterMotion)
        let position = try await encoder.encode(moved, sequence: 3, at: 1.2)
        let cursor = try XCTUnwrap(position)
        XCTAssertTrue(cursor.cursorOnly)
        try decode(cursor, decoder, .tiles, 3)
        let afterCursor = try await encoder.encode(moved, sequence: 4, at: 1.3)
        XCTAssertNil(afterCursor)
        // At the same size, a second full-frame change must invalidate both coverage and IDs.
        let page = try MacTestPicture.document()
        let replacement = try await encoder.encode(page, sequence: 4, at: 1.95)
        try decode(try XCTUnwrap(replacement), decoder, .visual, 4)
        let delayed = try await encoder.encode(page, sequence: 5, at: 5)
        XCTAssertNil(delayed)
        let final = try await encoder.encode(page, sequence: 5, at: 5.5)
        let correction = try XCTUnwrap(final)
        XCTAssertEqual(correction.patches, 15)
        let restored = try decode(correction, decoder, .tiles, 5)
        XCTAssertEqual(try rgb(restored.image), try rgb(page.image))
    }

    private func textured(columns: Int, rows: Int, noisyLines: Int, firstOnly: Bool = false) throws -> HostPicture {
        try MacTestPicture.draw(columns * 64, rows * 64) { canvas in
            var state: UInt32 = 0x5343
            func component() -> CGFloat {
                state = state &* 1664525 &+ 1013904223
                return CGFloat(state >> 24) / 255
            }
            for block in 0..<(firstOnly ? 1 : rows * columns) {
                for y in 0..<noisyLines {
                    for x in 0..<64 {
                        canvas.setFillColor(red: component(), green: component(), blue: component(), alpha: 1)
                        canvas.fill(CGRect(x: (block % columns) * 64 + x, y: (block / columns) * 64 + y,
                                           width: 1, height: 1))
                    }
                }
            }
        }
    }

    func testExpensivePhotoTileCannotCrowdOutLaterDocumentTiles() async throws {
        let picture = try textured(columns: 8, rows: 4, noisyLines: 64, firstOnly: true)
        for rate in [256, 4096] {
            let encoder = MacFrameEncoder(rateKbps: rate), decoder = PCDecoder()
            try decode(try await encode(encoder, 1, picture), decoder, .visual, 1)
            _ = try await encoder.encode(picture, sequence: 2, at: 0)
            let result = try await encoder.encode(picture, sequence: 2, at: 1)
            let repair = try XCTUnwrap(result)
            XCTAssertEqual(repair.patches, 31)
            XCTAssertEqual(repair.references, 30)
            XCTAssertLessThan(repair.wire.count, 1500)
            try decode(repair, decoder, .tiles, 2)
            let idle = try await encoder.encode(picture, sequence: 3, at: 20)
            XCTAssertNil(idle)
        }
    }

    func testWeakLinkHasOneFiniteRepairAllowancePerJPEG() async throws {
        let encoder = MacFrameEncoder(rateKbps: 256), decoder = PCDecoder()
        let picture = try textured(columns: 12, rows: 12, noisyLines: 6)
        try decode(try await encode(encoder, 1, picture), decoder, .visual, 1)
        _ = try await encoder.encode(picture, sequence: 2, at: 0)
        var total = 0, frames = 0, tiles = 0
        for i in 0..<160 {
            // A user may experiment with the budget. The original preview
            // must not buy another repair pass on each settings change.
            if i == 30 || i == 90 {
                await encoder.reconfigure(rate: .kbps4096, strategy: .auto)
                await encoder.reconfigure(rate: .kbps256, strategy: .office)
            }
            let sequence = UInt32(frames + 2)
            guard let packet = try await encoder.encode(picture, sequence: sequence, at: 1 + Double(i) / 8)
            else { continue }
            XCTAssertLessThanOrEqual(packet.wire.count, 3200)
            try decode(packet, decoder, .tiles, sequence)
            total += packet.wire.count
            frames += 1
            tiles += packet.patches
        }
        XCTAssertGreaterThan(total, 100_000)
        XCTAssertLessThanOrEqual(total, 128_000)
        XCTAssertLessThan(tiles, 144)
        let idle = try await encoder.encode(picture, sequence: UInt32(frames + 2), at: 300)
        XCTAssertNil(idle)
        print("Weak-link repair: 256 kbps, \(frames) packets, \(tiles) tiles, \(total) B")
    }

    func testLiveBudgetPreservesPixelReferenceAndCache() async throws {
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        try decode(try await encode(encoder, 1, MacTestPicture.sample(1)), decoder, .visual, 1)
        try decode(try await encode(encoder, 2, MacTestPicture.sample(2)), decoder, .tiles, 2)
        await encoder.reconfigure(rate: .kbps256, strategy: .auto)
        let same = try await encoder.encode(MacTestPicture.sample(2), sequence: 3)
        XCTAssertNil(same)
        let reused = try await encode(encoder, 3, MacTestPicture.sample(3))
        XCTAssertEqual(reused.references, 1)
        XCTAssertEqual(reused.wire.count, 40)
        let frame = try decode(reused, decoder, .tiles, 3)
        XCTAssertEqual(try rgb(frame.image), try rgb(MacTestPicture.sample(3).image))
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

    func testDictionaryKeepsOnlyCanonicalRGBIncludingOddEdges() async throws {
        for (w, h) in [(1, 1), (3, 19), (17, 13), (63, 63), (64, 64)] {
            let encoder = MacFrameEncoder(dictionary: true)
            let decoder = PCDecoder(dictionary: true)
            let plain = try MacTestPicture.draw(256 + w, 128 + h)
            let first = try await encode(encoder, 1, plain)
            try decode(first, decoder, .visual, 1)
            let painted = try MacTestPicture.draw(256 + w, 128 + h) { context in
                context.setFillColor(red: 1, green: 0, blue: 0.5, alpha: 1)
                context.fill(CGRect(x: 256, y: 128, width: w, height: h))
                context.setFillColor(red: 0.125, green: 0.5, blue: 1, alpha: 1)
                context.fill(CGRect(x: 255 + w, y: 127 + h, width: 1, height: 1))
            }
            let patch = try await encode(encoder, 2, painted)
            let output = try decode(patch, decoder, .tiles, 2)
            let bytes = await encoder.retainedTileBytes
            XCTAssertEqual(bytes, w * h * 3)
            XCTAssertEqual(patch.patches, 1)
            XCTAssertEqual(try rgb(output.image), try rgb(painted.image))
            try decode(try await encode(encoder, 3, plain), decoder, .tiles, 3)
            let cached = try await encode(encoder, 4, painted)
            XCTAssertEqual(cached.references, 1)
            let restored = try decode(cached, decoder, .tiles, 4)
            XCTAssertEqual(try rgb(restored.image), try rgb(painted.image))
        }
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

    func testDeferredSamplesCannotChangePixelsCacheCursorOrRepairBudget() async throws {
        let encoder = MacFrameEncoder(), reference = MacFrameEncoder()
        let base = try MacTestPicture.sample(1)
        let edit = try MacTestPicture.sample(2, cursor: CGPoint(x: 23, y: 3))
        let next = try MacTestPicture.sample(3, cursor: CGPoint(x: 81, y: 53))
        let resized = try MacTestPicture.draw(512, 256)
        let decoder = PCDecoder()
        func compare(_ image: HostPicture, sequence: UInt32, at now: TimeInterval) async throws -> Packet {
            let a = try await encoder.encode(image, sequence: sequence, at: now)
            let b = try await reference.encode(image, sequence: sequence, at: now)
            let value = try XCTUnwrap(a)
            XCTAssertEqual(value.wire, b?.wire)
            return value
        }
        func deferSample(_ image: HostPicture, limit: Int) async throws {
            do {
                _ = try await encoder.encode(image, sequence: 2, at: 0.25, deltaLimit: limit)
                XCTFail("An unpublishable sample must not advance the encoder")
            } catch is MacFrameEncoder.NeedsDrain {}
        }
        let first = try await compare(base, sequence: 1, at: 0)
        try decode(first, decoder, .visual, 1)
        let probe = MacFrameEncoder()
        _ = try await encode(probe, 1, base)
        let editBytes = try await encode(probe, 2, edit).wire.count
        // The first PNG fits. Its cache ID cannot leak from the unfinished second tile.
        try await deferSample(edit, limit: editBytes - 1)
        try await deferSample(resized, limit: 24 * 1024)
        try await deferSample(MacTestPicture.document(), limit: 24 * 1024)
        let second = try await compare(next, sequence: 2, at: 0.5)
        let frame = try decode(second, decoder, .tiles, 2)
        XCTAssertEqual(try rgb(frame.image), try rgb(next.image))
        XCTAssertEqual(frame.x, 81)
        let cursor = HostPicture(image: next.image, cursor: .zero)
        let actual = try await encoder.encode(cursor, sequence: 3, at: 0.6, deltaLimit: 24)
        let expected = try await reference.encode(cursor, sequence: 3, at: 0.6)
        XCTAssertEqual(actual?.wire, expected?.wire)
        XCTAssertEqual(actual?.wire.count, 24)
        try decode(XCTUnwrap(actual), decoder, .tiles, 3)
        for source in [encoder, reference] {
            let idle = try await source.encode(cursor, sequence: 4, at: 1)
            XCTAssertNil(idle)
        }
        let limited = try await encoder.encode(cursor, sequence: 4, at: 2, deltaLimit: 24)
        XCTAssertNil(limited)
        let repair = try await compare(cursor, sequence: 4, at: 3)
        XCTAssertTrue(repair.isRepair)
        try decode(repair, decoder, .tiles, 4)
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
        XCTAssertTrue(m.acknowledge(sent: 10.05, at: 10.25))
        XCTAssertEqual(try XCTUnwrap(m.firstAckMS), 250, accuracy: 0.001)
        XCTAssertEqual(try XCTUnwrap(m.ackMS), 200, accuracy: 0.001)
        XCTAssertFalse(m.record(delta, began: 10.3, captured: 10.32, now: 10.35))
        XCTAssertFalse(m.record(reuse, began: 10.5, captured: 10.52, now: 10.55))
        XCTAssertFalse(m.acknowledge(sent: 10.35, at: 10.6))
        XCTAssertEqual(try XCTUnwrap(m.ackMS), 250, accuracy: 0.001)
        XCTAssertTrue(m.record(cursor, began: 10.9, captured: 10.98, now: 11))
        XCTAssertFalse(m.acknowledge(sent: 11, at: 11.02))
        XCTAssertEqual(try XCTUnwrap(m.ackMS), 20, accuracy: 0.001)
        let bytes = first.wire.count + delta.wire.count + 40 + 24
        XCTAssertEqual(m.framesPerSecond, 4)
        XCTAssertEqual(m.pictureUpdatesPerSecond, 3)
        XCTAssertEqual(m.bytesPerSecond, Double(bytes))
        XCTAssertTrue(m.record(nil, began: 11.98, captured: 11.99, now: 12))
        XCTAssertEqual(m.bytesPerSecond, 0)
        XCTAssertEqual(m.framesPerSecond, 0)
        XCTAssertEqual(m.pictureUpdatesPerSecond, 0)
        XCTAssertEqual(m.mediaBytes, bytes)
        XCTAssertEqual([m.fullFrames, m.tileFrames, m.cursorFrames, m.skipped], [1, 2, 1, 1])
        XCTAssertEqual([m.patches, m.references], [3, 1])
    }

    func testChangingSidebarDoesNotReuseSignaturesFromAnotherViewportOrAnUnsentFrame() async throws {
        func page(_ offset: Int, _ left: Int) throws -> HostPicture {
            try MacTestPicture.draw(512, 512) { canvas in
                for y in 0..<512 {
                    let source = (y + offset) % 512
                    canvas.setFillColor(red: CGFloat(source % 256) / 255,
                                        green: CGFloat(source / 256), blue: 0, alpha: 1)
                    canvas.fill(CGRect(x: left, y: y, width: 501 - left, height: 1))
                }
            }
        }
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let start = try page(0, 40)
        let first = try await encode(encoder, 1, start)
        var wire = first.wire
        var last = try decode(first, decoder, .visual, 1)
        _ = try await encoder.encode(start, sequence: 2, at: 0)
        for tick in 1...8 {
            guard let packet = try await encoder.encode(start, sequence: last.sequence + 1, at: Double(tick))
            else { break }
            wire.append(packet.wire)
            last = try decode(packet, decoder, .tiles, last.sequence + 1)
        }
        for (offset, left) in [(12, 40), (26, 40), (51, 55), (42, 55), (24, 40), (2, 40)] {
            let next = try page(offset, left)
            let sequence = last.sequence + 1
            do {
                _ = try await encoder.encode(try page(99, left), sequence: sequence, deltaLimit: 36)
                XCTFail("A copy without its exposed pixels cannot advance the reference")
            } catch is MacFrameEncoder.NeedsDrain {}
            let packet = try await encode(encoder, sequence, next)
            XCTAssertTrue(packet.isScroll)
            wire.append(packet.wire)
            last = try decode(packet, decoder, .tiles, sequence)
            XCTAssertEqual(try rgb(last.image), try rgb(next.image))
        }
        if let directory = ProcessInfo.processInfo.environment["HANDY_SCROLL_TEST_DIR"] {
            let url = URL(fileURLWithPath: directory).appendingPathComponent("synthetic-scroll.bin")
            try wire.write(to: url, options: .withoutOverwriting)
        }
    }

    func testScrollWithIdenticalMiddleColumnsStillRepairsAnOffGridPixel() async throws {
        // The moving columns span [31, 414). Both interior samples are blank
        // throughout the picture. They cannot decide whether or where to COPY.
        func page(_ shifted: Bool) throws -> HostPicture {
            try MacTestPicture.draw(512, 512) { canvas in
                for y in 0..<512 {
                    let source = shifted && y < 477 ? y + 35 : y
                    canvas.setFillColor(gray: CGFloat(1 + (source * 73 % 251)) / 255, alpha: 1)
                    for x in [31, 350] { canvas.fill(CGRect(x: x, y: y, width: 64, height: 1)) }
                }
                if shifted {
                    canvas.setFillColor(red: 1, green: 0, blue: 0, alpha: 1)
                    canvas.fill(CGRect(x: 32, y: 201, width: 1, height: 1))
                }
            }
        }
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let start = try page(false), moved = try page(true)
        var frame = try decode(try await encode(encoder, 1, start), decoder, .visual, 1)
        _ = try await encoder.encode(start, sequence: 2, at: 0)
        for tick in 1...8 {
            let seq = frame.sequence + 1
            guard let update = try await encoder.encode(start, sequence: seq, at: Double(tick)) else { break }
            frame = try decode(update, decoder, .tiles, seq)
        }
        XCTAssertEqual(try rgb(frame.image), try rgb(start.image))
        let seq = frame.sequence + 1
        let result = try await encode(encoder, seq, moved)
        XCTAssertTrue(result.isScroll)
        XCTAssertEqual(result.patches, 1)
        let decoded = try decode(result, decoder, .tiles, seq)
        XCTAssertEqual(try rgb(decoded.image), try rgb(moved.image))
    }

    func testVideoPlaneMatchesWindowsGradientAndWrapsAtBothEdges() throws {
        for step in [1, 3, 239, 240, 405, 1283] {
            let frame = try MacTestPicture.videoPlane(step, inputs: 69)
            let bytes = try rgb(frame.image)
            func color(_ x: Int, _ y: Int) -> [UInt8] {
                let i = (y * 1920 + x) * 4
                return Array(bytes[i..<(i + 3)])
            }
            for bit in 0..<8 {
                let expected: UInt8 = 69 & (1 << bit) == 0 ? 0 : 255
                XCTAssertEqual(color(48 + 32 * bit, 16), [expected, expected, expected])
            }
            for (x, y) in [(0, 0), (1919, 1079), (176, 32), (903, 412)] {
                let a = (x / 8 - step % 240 + 240) % 240
                let b = (y / 8 - step / 3 % 135 + 135) % 135
                XCTAssertEqual(color(x, y), [UInt8(truncatingIfNeeded: a * 5 + b),
                                            UInt8(truncatingIfNeeded: b * 4 + a), UInt8(truncatingIfNeeded: a + b)])
            }
        }
    }

    func testDocumentScrollKeepsChangingHeaderOutsideTheCopiedSidebar() async throws {
        for markerX in [8, 1752] {
            let page = try MacTestPicture.motionSequence(space: false, markerX: markerX)
            let encoder = MacFrameEncoder(), decoder = PCDecoder()
            let start = try page(0)
            let first = try await encode(encoder, 1, start)
            var last = try decode(first, decoder, .visual, 1)
            _ = try await encoder.encode(start, sequence: 2, at: 0)
            for tick in 1...16 {
                guard let packet = try await encoder.encode(start, sequence: last.sequence + 1,
                                                            at: Double(tick)) else { break }
                last = try decode(packet, decoder, .tiles, last.sequence + 1)
            }
            XCTAssertEqual(try rgb(last.image), try rgb(start.image))
            // Include two or three intervals in a single update after a delayed ACK.
            for phase in [1, 2, 3, 4, 5, 6, 7, 8, 7, 6, 5, 4, 3, 2, 1, 0, 1, 4, 7, 9, 11, 8, 5, 3, 0] {
                let next = try page(phase), sequence = last.sequence + 1
                let packet = try await encode(encoder, sequence, next)
                guard packet.isScroll else {
                    return XCTFail("Changing marker at \(markerX) displaced the document copy at step \(phase)")
                }
                last = try decode(packet, decoder, .tiles, sequence)
                XCTAssertEqual(try rgb(last.image), try rgb(next.image), "step \(phase), header \(markerX)")
            }
        }
    }

    func testFullHDScrollReusesPixelsInBothDirections() async throws {
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let original = try MacTestPicture.scrolling(0)
        let initial = try await encode(encoder, 1, original)
        var last = try decode(initial, decoder, .visual, 1)
        _ = try await encoder.encode(original, sequence: 2, at: 0)
        for tick in 1...16 {
            guard let packet = try await encoder.encode(original, sequence: last.sequence + 1,
                                                        at: Double(tick)) else { break }
            last = try decode(packet, decoder, .tiles, last.sequence + 1)
        }
        XCTAssertEqual(try rgb(last.image), try rgb(original.image))
        for offset in [23, 8] {
            let next = try MacTestPicture.scrolling(offset)
            let full = try await encode(MacFrameEncoder(), 1, next)
            let packet = try await encode(encoder, last.sequence + 1, next)
            print("Scroll \(offset): \(packet.wire.count) B vs JPEG \(full.wire.count) B")
            XCTAssertLessThan(packet.wire.count * 3, full.wire.count)
            let header = try OfficeWire.header(packet.wire.prefix(5))
            guard header.kind == .tiles else { return XCTFail("Expected a copy and the exposed strip") }
            XCTAssertEqual(Array(packet.wire[20...21]), [0, 1])
            last = try decode(packet, decoder, .tiles, last.sequence + 1)
            XCTAssertEqual(try rgb(last.image), try rgb(next.image))
        }
    }

    func testScrollDuringPartialRepairRestartsQuietPeriodAndMovesUnfinishedContent() async throws {
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let page = try MacTestPicture.scrolling(0, width: 1024, height: 768)
        let moved = try MacTestPicture.scrolling(31, width: 1024, height: 768, edit: true)
        try decode(try await encode(encoder, 1, page), decoder, .visual, 1)
        _ = try await encoder.encode(page, sequence: 2, at: 0)
        let first = try await encoder.encode(page, sequence: 2, at: 1)
        let partial = try XCTUnwrap(first)
        XCTAssertEqual(partial.patches, 64)
        try decode(partial, decoder, .tiles, 2)
        let next = try await encoder.encode(moved, sequence: 3, at: 1.1)
        let motion = try XCTUnwrap(next)
        XCTAssertFalse(motion.isRepair)
        XCTAssertEqual(Array(motion.wire[20...21]), [0, 1])
        var last = try decode(motion, decoder, .tiles, 3)
        let settle = try await encoder.encode(moved, sequence: 4, at: 1.2)
        XCTAssertNil(settle, "A scroll starts a fresh stillness check")
        let early = try await encoder.encode(moved, sequence: 4, at: 1.69)
        XCTAssertNil(early)
        for tick in 2...12 {
            let number = last.sequence + 1
            if let packet = try await encoder.encode(moved, sequence: number, at: Double(tick)) {
                XCTAssertTrue(packet.isRepair)
                last = try decode(packet, decoder, .tiles, number)
            }
        }
        XCTAssertEqual(try rgb(last.image), try rgb(moved.image))
    }

    func testCopyWithoutExposedPixelsCountsAsOneDelta() async throws {
        func page(shifted: Bool) throws -> HostPicture {
            try MacTestPicture.draw(256, 256) { canvas in
                for y in 0..<256 {
                    let line = shifted && y < 240 ? y + 16 : y
                    canvas.setFillColor(gray: CGFloat(line) / 255, alpha: 1)
                    canvas.fill(CGRect(x: 0, y: y, width: 256, height: 1))
                }
            }
        }
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let original = try page(shifted: false), next = try page(shifted: true)
        try decode(try await encode(encoder, 1, original), decoder, .visual, 1)
        _ = try await encoder.encode(original, sequence: 2, at: 0)
        let restoration = try await encoder.encode(original, sequence: 2, at: 1)
        let prior = try decode(try XCTUnwrap(restoration), decoder, .tiles, 2)
        let motion = try await encode(encoder, 3, next)
        XCTAssertEqual(motion.wire.count, 36)
        XCTAssertEqual(motion.patches, 0)
        XCTAssertFalse(motion.cursorOnly)
        let frame = try decode(motion, decoder, .tiles, 3)
        XCTAssertEqual(try rgb(frame.image), try rgb(next.image))
        XCTAssertEqual(try rgb(prior.image), try rgb(original.image))
        var m = MacHostMetrics(start: 0)
        _ = m.record(motion, began: 0, captured: 0.001, now: 0.002)
        XCTAssertEqual([m.fullFrames, m.tileFrames, m.cursorFrames], [0, 1, 0])
        XCTAssertEqual([m.scrollFrames, m.scrollBytes, m.repairFrames, m.repairBytes], [1, 36, 0, 0])
        XCTAssertEqual(m.mediaBytes, 36)
    }

    func testDense4KDocumentKeepsNativeGeometryAndScrolls() async throws {
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let page = try MacTestPicture.scrolling(0, width: 3840, height: 2160)
        let first = try await encode(encoder, 1, page)
        XCTAssertLessThanOrEqual(first.wire.count - 5, 1_048_576)
        var frame = try decode(first, decoder, .visual, 1)
        XCTAssertEqual([frame.image.width, frame.image.height], [3840, 2160])
        _ = try await encoder.encode(page, sequence: 2, at: 0)
        for tick in 1...64 {
            guard let packet = try await encoder.encode(page, sequence: frame.sequence + 1,
                                                        at: Double(tick)) else { break }
            frame = try decode(packet, decoder, .tiles, frame.sequence + 1)
        }
        XCTAssertEqual(try rgb(frame.image), try rgb(page.image))
        // Blank rows around the viewport do not vote. Missing them can force two
        // strips of ~60 patches, exceeding the single-frame limit on a 4K screen.
        for offset in [23, 46, 69, 46, 23, 0] {
            let moved = try MacTestPicture.scrolling(offset, width: 3840, height: 2160, edit: offset == 23)
            let motion = try await encode(encoder, frame.sequence + 1, moved)
            guard motion.isScroll else { return XCTFail("Unexpected full frame at offset \(offset)") }
            XCTAssertLessThanOrEqual(motion.patches, 64)
            XCTAssertLessThan(motion.wire.count * 4, first.wire.count)
            frame = try decode(motion, decoder, .tiles, frame.sequence + 1)
            XCTAssertEqual(try rgb(frame.image), try rgb(moved.image))
            print("Scroll 4K: \(motion.wire.count) B vs initial \(first.wire.count) B")
        }
    }

    func testComplex4KPreviewDoesNotBreakSessionOrReplaceTheReference() async throws {
        let noisy = try MacTestPicture.draw(3840, 2160) { canvas in
            let pixels = canvas.data!.assumingMemoryBound(to: UInt32.self)
            var state: UInt32 = 2735
            for i in 0..<(3840 * 2160) {
                state = state &* 1664525 &+ 1013904223
                pixels[i] = state | 0xff00_0000
            }
        }
        for rate in [256, 4096] {
            let encoder = MacFrameEncoder(rateKbps: rate)
            let preview = try await encode(encoder, 1, noisy)
            XCTAssertLessThanOrEqual(preview.wire.count - 5, min(1_048_576, rate * 125 * 8))
            let decoder = PCDecoder()
            let first = try decode(preview, decoder, .visual, 1)
            XCTAssertEqual([first.image.width, first.image.height], [3840, 2160])
            let cursor = HostPicture(image: noisy.image, cursor: CGPoint(x: 3839, y: 2159))
            let change = try await encode(encoder, 2, cursor)
            XCTAssertTrue(change.cursorOnly)
            let second = try decode(change, decoder, .tiles, 2)
            XCTAssertEqual([second.x, second.y], [3839, 2159])
            XCTAssertTrue(first.image === second.image)
            print("4K noise \(rate) kbps: \(preview.wire.count) B, cursor \(change.wire.count) B")
        }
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
        let decoder = PCDecoder()
        var last = try decode(first, decoder, .visual, 1)
        var metrics = MacHostMetrics(start: 0)
        _ = metrics.record(first, began: 0, captured: 0.01, now: 0.02)
        _ = metrics.acknowledge(sent: 0.02, at: 0.04)
        _ = try await encoder.encode(plain, sequence: 2, at: 0.1)
        var correctionBytes = 0, correctionFrames = 0
        for i in 0..<32 {
            let now = 0.75 + Double(i) / 8
            guard let packet = try await encoder.encode(plain, sequence: last.sequence + 1, at: now) else { break }
            last = try decode(packet, decoder, .tiles, last.sequence + 1)
            _ = metrics.record(packet, began: now, captured: now, now: now)
            _ = metrics.acknowledge(sent: now, at: now + 0.01)
            correctionBytes += packet.wire.count
            correctionFrames += 1
        }
        XCTAssertEqual(try rgb(last.image), try rgb(plain.image))
        XCTAssertGreaterThan(correctionFrames, 1)
        XCTAssertLessThan(correctionBytes, first.wire.count)
        XCTAssertEqual(metrics.repairBytes, correctionBytes)
        XCTAssertEqual(metrics.repairFrames, correctionFrames)
        XCTAssertEqual(metrics.mediaBytes, first.wire.count + correctionBytes)
        XCTAssertEqual(metrics.patches, 30 * 17)
        let clock = ProcessInfo.processInfo
        let start = clock.systemUptime
        for i in 0..<24 {
            let skipped = try await encoder.encode(plain, sequence: last.sequence + 1, at: 5 + Double(i) / 8)
            XCTAssertNil(skipped)
        }
        let idle = clock.systemUptime - start
        let changed = try await encode(encoder, last.sequence + 1, edited)
        let change = clock.systemUptime - start - idle
        let reset = try await encode(MacFrameEncoder(), 1, edited)
        XCTAssertEqual(changed.patches, 1)
        XCTAssertEqual(changed.references, 0)
        XCTAssertLessThan(changed.wire.count * 4, reset.wire.count)
        print("Synthetic 1920x1080, initial \(first.wire.count) B, repair \(correctionFrames) packets \(correctionBytes) B, 24 skipped 0 B, " +
              "one edit \(changed.wire.count) B vs full \(reset.wire.count) B, " +
              "idle mean \(Int(idle * 1_000_000 / 24)) us, edit \(Int(change * 1_000_000)) us")
    }
}
#endif
