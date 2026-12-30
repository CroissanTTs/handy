#if os(macOS)
import CoreVideo
import ScreenCaptureKit
import XCTest
@testable import OfficeDisplayCore

final class MacDisplayFeedTests: XCTestCase {
    private func waitForRegistration(_ samples: MacLatestSurface<Int>, _ count: Int) async throws {
        let deadline = ContinuousClock.now + .seconds(1)
        while samples.waitingCount != count {
            guard ContinuousClock.now < deadline else { throw RegistrationTimeout() }
            await Task.yield()
        }
    }

    private struct RegistrationTimeout: Error {}

    func testFirstSurfaceWakesAllSamplersWithoutConsumingOrQueuingPixels() async throws {
        let samples = MacLatestSurface<Int>()
        let deadline = ContinuousClock.now + .seconds(2)
        async let first: Void = samples.waitForChange(until: deadline)
        async let second: Void = samples.waitForChange(until: deadline)
        try await waitForRegistration(samples, 2)
        XCTAssertTrue(samples.offer(1))
        XCTAssertFalse(samples.offer(2))
        _ = try await (first, second)
        XCTAssertLessThan(ContinuousClock.now, deadline)
        XCTAssertEqual(samples.waitingCount, 0)
        // A callback between the initial empty read and registration cannot get lost.
        try await samples.waitForChange(until: .now)
        XCTAssertEqual(try samples.take(), 2)
        XCTAssertNil(try samples.take())
    }

    func testStopAndRevocationWakeFirstSampleWithoutRestoringAFrame() async throws {
        for restricted in [false, true] {
            let samples = MacLatestSurface<Int>()
            let deadline = ContinuousClock.now + .seconds(2)
            async let waiting: Void = samples.waitForChange(until: deadline)
            try await waitForRegistration(samples, 1)
            samples.close(restricted: restricted)
            samples.close()
            try await waiting
            XCTAssertLessThan(ContinuousClock.now, deadline)
            try await samples.waitForChange(until: .now)
            XCTAssertFalse(samples.offer(1))
            XCTAssertEqual(samples.waitingCount, 0)
            XCTAssertThrowsError(try samples.take()) {
                XCTAssertTrue(restricted ? $0 is MacCaptureRestriction : $0 is CancellationError)
            }
        }
    }

    func testCancelledAndTimedOutSamplersLeaveNoWaiterOrStolenFrame() async throws {
        let samples = MacLatestSurface<Int>()
        let cancelled = Task { try await samples.waitForChange(until: .now + .seconds(2)) }
        async let active: Void = samples.waitForChange(until: .now + .seconds(2))
        try await waitForRegistration(samples, 2)
        cancelled.cancel()
        do {
            try await cancelled.value
            XCTFail("Expected cancellation")
        } catch is CancellationError {}
        XCTAssertEqual(samples.waitingCount, 1)
        let deadline = ContinuousClock.now + .milliseconds(10)
        try await samples.waitForChange(until: deadline)
        XCTAssertGreaterThanOrEqual(ContinuousClock.now, deadline)
        XCTAssertEqual(samples.waitingCount, 1)
        XCTAssertTrue(samples.offer(3))
        try await active
        XCTAssertEqual(samples.waitingCount, 0)
        XCTAssertEqual(try samples.take(), 3)
    }

    func testCaptureRefusalSurvivesStreamTeardownWithoutConflatingDisplaySleep() throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires macOS 14") }
        for code: SCStreamError.Code in [.userDeclined, .userStopped, .missingEntitlements] {
            let error = NSError(domain: SCStreamError.errorDomain, code: code.rawValue)
            XCTAssertTrue(MacCaptureRestriction.matches(error))
            XCTAssertFalse(MacCaptureRestriction.matches(NSError(domain: "unrelated", code: code.rawValue)))
            let samples = MacLatestSurface<Int>()
            XCTAssertTrue(samples.offer(42))
            samples.close(restricted: true)
            samples.close()
            XCTAssertThrowsError(try samples.take()) { XCTAssertTrue(MacCaptureRestriction.matches($0)) }
            XCTAssertFalse(samples.offer(56))
        }
        XCTAssertFalse(MacCaptureRestriction.matches(CancellationError()))
        XCTAssertFalse(MacCaptureRestriction.matches(NSError(domain: SCStreamError.errorDomain,
                                                             code: SCStreamError.Code.failedToStart.rawValue)))
        let asleep = MacLatestSurface<Int>()
        asleep.close()
        XCTAssertThrowsError(try asleep.take()) { XCTAssertTrue($0 is CancellationError) }
    }

    func testOnlyNewestSurfaceSurvivesBackpressureAndNoLateCallbackCanReopen() throws {
        let samples = MacLatestSurface<Int>()
        XCTAssertNil(try samples.take())
        XCTAssertTrue(samples.offer(1))
        for value in 2...120 { XCTAssertFalse(samples.offer(value)) }
        XCTAssertEqual(try samples.take(), 120)
        XCTAssertNil(try samples.take())
        XCTAssertTrue(samples.offer(121))
        samples.close()
        samples.close()
        XCTAssertFalse(samples.offer(122))
        XCTAssertThrowsError(try samples.take())
    }

    func testUnconsumedAndStoppedFramesReleaseTheirSurfaces() throws {
        final class Surface {
            let release: () -> Void
            init(release: @escaping () -> Void) { self.release = release }
            deinit { release() }
        }
        let samples = MacLatestSurface<Surface>()
        var released: [Int] = []
        XCTAssertTrue(samples.offer(Surface { released.append(1) }))
        XCTAssertEqual(released, [])
        XCTAssertFalse(samples.offer(Surface { released.append(2) }))
        XCTAssertEqual(released, [1])
        samples.close()
        XCTAssertEqual(released, [1, 2])
    }

    @MainActor
    func testOnlyCompletePaddedSRGBSurfacesCanUseTheNativeRowStride() throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires macOS 14") }
        let width = 127, height = 93, packed = width * 4
        let sRGB = try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB))
        let p3 = try XCTUnwrap(CGColorSpace(name: CGColorSpace.displayP3))
        let order = CGBitmapInfo.byteOrder32Little.rawValue
        func context(_ w: Int) throws -> CGContext {
            try XCTUnwrap(CGContext(data: nil, width: w, height: height, bitsPerComponent: 8,
                                    bytesPerRow: w * 4, space: sRGB,
                                    bitmapInfo: order | CGImageAlphaInfo.noneSkipFirst.rawValue))
        }
        func raster(_ space: CGColorSpace, padding: UInt8) throws -> MacDisplayRaster {
            var out: CVPixelBuffer?
            let attributes = [kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary,
                              kCVPixelBufferBytesPerRowAlignmentKey: 64 as CFNumber] as CFDictionary
            XCTAssertEqual(CVPixelBufferCreate(nil, width, height, kCVPixelFormatType_32BGRA,
                                               attributes, &out), kCVReturnSuccess)
            let buffer = try XCTUnwrap(out)
            CVBufferSetAttachment(buffer, kCVImageBufferCGColorSpaceKey, space, .shouldPropagate)
            let pitch = CVPixelBufferGetBytesPerRow(buffer)
            XCTAssertGreaterThan(pitch, packed)
            XCTAssertEqual(CVPixelBufferLockBaseAddress(buffer, []), kCVReturnSuccess)
            do {
                defer { CVPixelBufferUnlockBaseAddress(buffer, []) }
                let base = try XCTUnwrap(CVPixelBufferGetBaseAddress(buffer))
                for y in 0..<height {
                    let p = base.advanced(by: y * pitch).assumingMemoryBound(to: UInt8.self)
                    for x in 0..<width {
                        p[x * 4] = UInt8(x)
                        p[x * 4 + 1] = UInt8(y)
                        p[x * 4 + 2] = 60
                        p[x * 4 + 3] = (x + y).isMultiple(of: 3) ? 128 : 255
                    }
                    memset(p + packed, Int32(padding), pitch - packed)
                }
            }
            return try MacDisplayRaster(buffer: buffer, width: width, height: height)
        }

        let output = try context(width)
        for padding in [UInt8(0), 255] {
            let sample = try raster(sRGB, padding: padding)
            let expected = try context(width)
            expected.setFillColor(gray: 0, alpha: 1)
            let bounds = CGRect(x: 0, y: 0, width: width, height: height)
            expected.fill(bounds)
            expected.draw(sample.image, in: bounds)
            guard try MacFrameEncoder.copyNativeBGRA(sample, into: output) else {
                return XCTFail("Full padded sRGB capture fell back to a second composite")
            }
            let actual = try XCTUnwrap(output.data).assumingMemoryBound(to: UInt8.self)
            let reference = try XCTUnwrap(expected.data).assumingMemoryBound(to: UInt8.self)
            for i in stride(from: 0, to: packed * height, by: 4) {
                guard memcmp(actual + i, reference + i, 3) == 0, actual[i + 3] == 255 else {
                    return XCTFail("Padding, alpha or origin changed pixel \(i / 4)")
                }
            }
            // Losing the provenance must restore the generic crop guard, even at equal height.
            XCTAssertFalse(try MacFrameEncoder.copyNativeBGRA(sample.image, into: output))
            let crop = try XCTUnwrap(sample.image.cropping(to: CGRect(x: 1, y: 0, width: width - 2, height: height)))
            XCTAssertFalse(try MacFrameEncoder.copyNativeBGRA(crop, into: context(width - 2)))
        }
        XCTAssertFalse(try MacFrameEncoder.copyNativeBGRA(raster(p3, padding: 0), into: output))
    }

    @available(macOS 14, *)
    @MainActor
    private func desktop(_ width: Int, height: Int = 131, change: Int? = nil,
                         padding: UInt8 = 0, alpha: UInt8 = 255, nonOpaqueAt: Int? = nil) throws -> MacDisplayRaster {
        var out: CVPixelBuffer?
        let settings = [kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary,
                        kCVPixelBufferBytesPerRowAlignmentKey: 64 as CFNumber] as CFDictionary
        let space = try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB))
        XCTAssertEqual(CVPixelBufferCreate(nil, width, height, kCVPixelFormatType_32BGRA,
                                           settings, &out), kCVReturnSuccess)
        let buffer = try XCTUnwrap(out)
        CVBufferSetAttachment(buffer, kCVImageBufferCGColorSpaceKey, space, .shouldPropagate)
        let pitch = CVPixelBufferGetBytesPerRow(buffer)
        XCTAssertEqual(CVPixelBufferLockBaseAddress(buffer, []), kCVReturnSuccess)
        do {
            defer { CVPixelBufferUnlockBaseAddress(buffer, []) }
            let start = try XCTUnwrap(CVPixelBufferGetBaseAddress(buffer))
            for y in 0..<height {
                let row = start.advanced(by: y * pitch)
                memset(row, Int32(padding), pitch)
                let p = row.assumingMemoryBound(to: UInt32.self)
                for x in 0..<width { p[x] = UInt32(alpha) << 24 | 0x0030_2010 }
                if change == y { p[width - 1] ^= 1 }
                if y == height - 1, let nonOpaqueAt { p[nonOpaqueAt] &= 0xfeff_ffff }
            }
        }
        return try MacDisplayRaster(buffer: buffer, width: width, height: height)
    }

    @MainActor
    func testReadOnlyOfficeCapturePreservesStrideAndRejectsEveryNonOpaqueEdge() async throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires macOS 14") }
        for w in [1280, 1281] {
            let h = 720
            let encoder = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth)
            let decoder = PCDecoder(dictionary: true)
            func page(_ y: Int?, padding: UInt8 = 7, alphaAt: Int? = nil) throws -> HostPicture {
                try HostPicture(raster: desktop(w, height: h, change: y, padding: padding,
                                                nonOpaqueAt: alphaAt), cursor: nil)
            }
            let initial = try page(nil)
            let first = try await encoder.encode(initial, sequence: 1, at: 1)
            _ = try decoder.decode(.visual, XCTUnwrap(first).wire.dropFirst(5))
            let edited = try page(h - 1, padding: 99)
            let next = try await encoder.encode(edited, sequence: 2, at: 1.02, lastInput: 1.02)
            let frame = try XCTUnwrap(decoder.decode(.tiles, XCTUnwrap(next).wire.dropFirst(5)))
            let original = try MacTestPicture.rgba(frame.image)
            let native = await encoder.retainedReferenceCanvasBytes
            let scratch = await encoder.retainedScratchBytes
            XCTAssertEqual(native + scratch, 0)
            let repeatPage = try page(h - 1, padding: 255)
            let duplicate = try await encoder.encode(repeatPage, sequence: 3, at: 1.04)
            XCTAssertNil(duplicate)
            do {
                _ = try await encoder.encode(initial, sequence: 3, at: 1.06, deltaLimit: 24, earlyEdit: true)
                XCTFail("An unsent pixel must not replace the previous image")
            } catch is MacFrameEncoder.NeedsDrain {}
            let still = try await encoder.encode(repeatPage, sequence: 3, at: 1.07)
            XCTAssertNil(still)
            for (i, x) in [0, 3, 14, w - 1].enumerated() {
                let sequence = UInt32(3 + i)
                let changed = try page(i, alphaAt: x)
                let time = 1.08 + Double(i) * 0.02
                let result = try await encoder.encode(changed, sequence: sequence, at: time, lastInput: time)
                _ = try XCTUnwrap(decoder.decode(.tiles, XCTUnwrap(result).wire.dropFirst(5)))
                let bytes = await encoder.retainedReferenceCanvasBytes
                XCTAssertEqual(bytes, w * h * 4)
            }
            XCTAssertEqual(try MacTestPicture.rgba(frame.image), original)
        }
    }

    @MainActor
    func testComparisonSkipsOnlyCompleteMatchingBandsAndLeavesSpareUntouched() throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires macOS 14") }
        let space = try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB))
        let order = CGBitmapInfo.byteOrder32Little.rawValue | CGImageAlphaInfo.noneSkipFirst.rawValue
        func canvas(_ w: Int) throws -> CGContext {
            try XCTUnwrap(CGContext(data: nil, width: w, height: 131, bitsPerComponent: 8,
                                    bytesPerRow: w * 4, space: space, bitmapInfo: order))
        }
        for width in [127, 128] {
            let reference = try canvas(width), scratch = try canvas(width)
            let original = try desktop(width)
            XCTAssertTrue(try MacFrameEncoder.copyNativeBGRA(original, into: reference))
            let length = width * 4 * 131
            let bytes = try XCTUnwrap(scratch.data)
            memset(bytes, 0x5a, length)
            let duplicate = try desktop(width, padding: 255)
            let before = Data(bytes: bytes, count: length)
            XCTAssertEqual(try MacFrameEncoder.writeNative(duplicate, into: scratch, comparing: reference),
                           .unchanged)
            XCTAssertEqual(Data(bytes: try XCTUnwrap(scratch.data), count: length), before)
            for y in [0, 63, 64, 65, 127, 128, 130] {
                let edit = try desktop(width, change: y, padding: 37)
                XCTAssertEqual(try MacFrameEncoder.writeNative(edit, into: scratch, comparing: reference),
                               .copied(skipping: y / 64 * 64))
                let pixel = (y * width + width - 1) * 4
                XCTAssertEqual(try XCTUnwrap(scratch.data).load(fromByteOffset: pixel, as: UInt8.self), 0x11)
                XCTAssertEqual(try XCTUnwrap(reference.data).load(fromByteOffset: pixel, as: UInt8.self), 0x10)
            }
            // A skipped or translucent channel must go through normal normalization.
            let alpha = try desktop(width, alpha: 128)
            XCTAssertEqual(try MacFrameEncoder.writeNative(alpha, into: scratch, comparing: reference),
                           .copied(skipping: 0))
            XCTAssertEqual(memcmp(try XCTUnwrap(scratch.data), try XCTUnwrap(reference.data), length), 0)
            XCTAssertEqual(try MacFrameEncoder.writeNative(original, into: scratch, comparing: canvas(64)),
                           .copied(skipping: 0))
            let untrusted = MacDisplayRaster(image: original.image)
            let plain = try MacFrameEncoder.writeNative(untrusted, into: scratch, comparing: reference)
            if original.image.bytesPerRow == width * 4 { XCTAssertEqual(plain, .copied(skipping: 0)) }
            else { XCTAssertNil(plain) }
        }
    }

    @MainActor
    func testNativeRepeatWindowPreservesCursorAndRejectsSpeculativeLastPixel() async throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires macOS 14") }
        let encoder = MacFrameEncoder(), decoder = PCDecoder()
        let still = try desktop(127)
        let pointer = CGPoint(x: 31, y: 62)
        func sample(_ raster: MacDisplayRaster, at point: CGPoint? = nil) -> HostPicture {
            HostPicture(raster: raster, cursor: point)
        }
        func checkBudget(_ expected: Int) async {
            let budget = await encoder.nativeProbeBudget
            XCTAssertEqual(budget, expected)
        }
        let first = try await encoder.encode(sample(still), sequence: 1, at: 1)
        let initial = try decoder.decode(.visual, XCTUnwrap(first).wire.dropFirst(5))
        let preview = try MacTestPicture.rgba(XCTUnwrap(initial).image)
        await checkBudget(0)
        let same = sample(try desktop(127, padding: 255))
        let idle = try await encoder.encode(same, sequence: 2, at: 1.005)
        XCTAssertNil(idle)
        await checkBudget(2)
        let again = try await encoder.encode(same, sequence: 2, at: 1.010)
        XCTAssertNil(again)
        await checkBudget(2)
        let moved = sample(try desktop(127, padding: 17), at: pointer)
        let cursor = try await encoder.encode(moved, sequence: 2, at: 1.015)
        XCTAssertEqual(cursor?.cursorOnly, true)
        _ = try decoder.decode(.tiles, XCTUnwrap(cursor).wire.dropFirst(5))
        await checkBudget(2)
        let edit = sample(try desktop(127, change: 130), at: pointer)
        do {
            _ = try await encoder.encode(edit, sequence: 3, at: 1.020, deltaLimit: 24, earlyEdit: true)
            XCTFail("The final pixel requires a real patch")
        } catch is MacFrameEncoder.NeedsDrain {}
        let rejected = await encoder.canReusePixels(of: edit)
        let retained = await encoder.canReusePixels(of: moved)
        XCTAssertFalse(rejected)
        XCTAssertTrue(retained)
        await checkBudget(1)
        let update = try await encoder.encode(edit, sequence: 3, at: 1.03)
        XCTAssertEqual(update?.patches, 1)
        let frame = try decoder.decode(.tiles, XCTUnwrap(update).wire.dropFirst(5))
        let observed = try MacTestPicture.rgba(XCTUnwrap(frame).image)
        let expected = try MacTestPicture.rgba(edit.image)
        // Only the newly transmitted edge tile is lossless until the
        // outstanding JPEG repairs arrive. Its final RGB byte changed by one.
        var patched = preview
        for y in 128..<131 {
            let start = (y * 127 + 64) * 4
            let range = start..<(start + 63 * 4)
            patched.replaceSubrange(range, with: expected[range])
        }
        XCTAssertEqual(observed, patched)
        await checkBudget(0)
        let duplicate = try await encoder.encode(sample(try desktop(127, change: 130), at: pointer),
                                                 sequence: 4, at: 1.035)
        XCTAssertNil(duplicate)
        await checkBudget(2)
        let repair = try await encoder.encode(sample(try desktop(127, change: 130, padding: 79), at: pointer),
                                              sequence: 4, at: 2.1)
        XCTAssertEqual(repair?.isRepair, true)
        let complete = try decoder.decode(.tiles, XCTUnwrap(repair).wire.dropFirst(5))
        XCTAssertEqual(try MacTestPicture.rgba(XCTUnwrap(complete).image), expected)
        await checkBudget(2)
        _ = try await encoder.encode(sample(try desktop(128)), sequence: 5, at: 2.2)
        await checkBudget(0)
    }

    @MainActor
    func testSurfaceConversionPreservesColorOrientationAndRejectsStaleGeometry() throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires macOS 14") }
        let width = 32, height = 16
        func make(_ format: OSType) throws -> CVPixelBuffer {
            var value: CVPixelBuffer?
            let attributes = [kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary] as CFDictionary
            XCTAssertEqual(CVPixelBufferCreate(kCFAllocatorDefault, width, height, format, attributes, &value),
                           kCVReturnSuccess)
            return try XCTUnwrap(value)
        }
        let buffer = try make(kCVPixelFormatType_32BGRA)
        XCTAssertEqual(CVPixelBufferLockBaseAddress(buffer, []), kCVReturnSuccess)
        do {
            defer { CVPixelBufferUnlockBaseAddress(buffer, []) }
            let base = try XCTUnwrap(CVPixelBufferGetBaseAddress(buffer))
            for y in 0..<height {
                let row = base.advanced(by: y * CVPixelBufferGetBytesPerRow(buffer)).assumingMemoryBound(to: UInt32.self)
                for x in 0..<width {
                    row[x] = y < height / 2 ? 0xffff0000 : (x < width / 2 ? 0xff00ff00 : 0xff0000ff)
                }
            }
        }
        let image = try MacDisplayFeed.convert(buffer, width: width, height: height)
        let pixels = try MacTestPicture.rgba(image)
        XCTAssertEqual(Array(pixels.prefix(4)), [255, 0, 0, 255])
        XCTAssertEqual(Array(pixels.suffix(4 * width).prefix(4)), [0, 255, 0, 255])
        XCTAssertEqual(Array(pixels.suffix(4)), [0, 0, 255, 255])
        XCTAssertThrowsError(try MacDisplayFeed.convert(buffer, width: height, height: width))
        let other = try make(kCVPixelFormatType_32ARGB)
        XCTAssertThrowsError(try MacDisplayFeed.convert(other, width: width, height: height))
    }

    @MainActor
    func testLoginWindowFeedLimitsSamplingAndNeverCapturesAudio() throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires macOS 14") }
        let config = MacDisplayFeed.configuration(width: 1280, height: 720, cadence: .smooth, loginWindow: true)
        XCTAssertEqual(config.minimumFrameInterval.seconds, 1.0 / 6, accuracy: 0.000001)
        XCTAssertFalse(config.capturesAudio)
        XCTAssertFalse(config.showsCursor)
        XCTAssertEqual(config.queueDepth, 3)
    }

    @MainActor
    func testStreamConfigurationHasBoundedSurfacesAndNoCursorOrAudio() throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires macOS 14") }
        for cadence in [MacStreamCadence.smooth, .standard] {
            let config = MacDisplayFeed.configuration(width: 1920, height: 1080, cadence: cadence)
            XCTAssertEqual(config.width, 1920)
            XCTAssertEqual(config.height, 1080)
            XCTAssertTrue(config.preservesAspectRatio)
            XCTAssertEqual(config.minimumFrameInterval.seconds, 1 / Double(cadence.rawValue), accuracy: 0.000001)
            XCTAssertEqual(config.pixelFormat, kCVPixelFormatType_32BGRA)
            XCTAssertTrue((3...5).contains(config.queueDepth))
            XCTAssertFalse(config.showsCursor)
            XCTAssertFalse(config.capturesAudio)
        }
    }
}
#endif
