#if os(macOS)
import VideoToolbox
import XCTest
@testable import OfficeDisplayCore

/// Independent synthetic IOSurfaces. No desktop capture or user permissions.
final class MacCaptureVideoTests: XCTestCase {
    private static let w = 1280, h = 720

    private final class Submissions {
        weak var source: CVPixelBuffer?
        var fromCapture: [Bool] = []
        var reject = false
        var dropNext = false
        func submit(_ session: VTCompressionSession, _ pixels: CVImageBuffer, _ time: CMTime,
                    _ duration: CMTime, _ options: CFDictionary?, _ flags: UnsafeMutablePointer<VTEncodeInfoFlags>?,
                    _ callback: @escaping VTCompressionOutputHandler) -> OSStatus {
            let direct = source === pixels
            fromCapture.append(direct)
            if direct && dropNext {
                dropNext = false
                callback(noErr, .frameDropped, nil)
                return noErr
            }
            if direct && reject { return kVTVideoEncoderMalfunctionErr }
            return MacVideoEncoder.submit(session, pixels, time, duration, options, flags, callback)
        }
    }

    private static func buffer() throws -> CVPixelBuffer {
        var result: CVPixelBuffer?
        let settings = [kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary] as CFDictionary
        XCTAssertEqual(CVPixelBufferCreate(nil, w, h, kCVPixelFormatType_32BGRA, settings, &result), kCVReturnSuccess)
        return try XCTUnwrap(result)
    }

    @MainActor @available(macOS 14, *)
    private static func paint(_ buffer: CVPixelBuffer, step: Int, opaque: CFTypeRef? = kCFBooleanTrue,
                              matrix: CFString? = nil, space: CFString = CGColorSpace.sRGB) throws -> HostPicture {
        let color = try XCTUnwrap(CGColorSpace(name: space))
        CVBufferRemoveAllAttachments(buffer)
        CVBufferSetAttachment(buffer, kCVImageBufferCGColorSpaceKey, color, .shouldPropagate)
        if let opaque { CVBufferSetAttachment(buffer, kCVImageBufferAlphaChannelIsOpaque, opaque, .shouldPropagate) }
        if let matrix { CVBufferSetAttachment(buffer, kCVImageBufferYCbCrMatrixKey, matrix, .shouldPropagate) }
        guard CVPixelBufferLockBaseAddress(buffer, []) == kCVReturnSuccess else { throw PCDecoder.Failure.image }
        do {
            defer { CVPixelBufferUnlockBaseAddress(buffer, []) }
            let ptr = try XCTUnwrap(CVPixelBufferGetBaseAddress(buffer))
            let canvas = try XCTUnwrap(CGContext(data: ptr, width: w, height: h, bitsPerComponent: 8,
                bytesPerRow: CVPixelBufferGetBytesPerRow(buffer), space: color,
                bitmapInfo: CGBitmapInfo.byteOrder32Little.rawValue | CGImageAlphaInfo.premultipliedFirst.rawValue))
            canvas.setBlendMode(.copy)
            canvas.draw(try MacTestPicture.motion(step, width: w, height: h).image,
                        in: CGRect(x: 0, y: 0, width: w, height: h))
            canvas.flush()
        }
        return try HostPicture(raster: MacDisplayRaster(buffer: buffer, width: w, height: h), cursor: nil)
    }

    @MainActor
    func testScaledSurfaceFollowsTheActualCaptureLimitAndWholeScene() throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires the streaming capture API") }
        let original = try MacTestPicture.rgba(MacTestPicture.videoPlane(239, inputs: 69).image)
        for (mode, limit) in [("opaque-900", MacCaptureLimit.balanced), ("opaque-720", .hd)] {
            let geometry = try XCTUnwrap(MacCaptureGeometry(displayID: 1,
                bounds: CGRect(x: 0, y: 0, width: 1920, height: 1080),
                pixelWidth: 1920, pixelHeight: 1080, limit: limit))
            let source = try MacTestPicture.VideoSurfaces(mode: mode)
            let picture = try source.picture(239, inputs: 69)
            let w = Int(geometry.output.width), h = Int(geometry.output.height)
            XCTAssertEqual(picture.image.width, w)
            XCTAssertEqual(picture.image.height, h)
            XCTAssertNotNil(picture.raster.opaqueVideoBuffer)
            let scaled = try MacTestPicture.rgba(picture.image)
            // Test marker bits, pixel boundaries, interior and the last row/column.
            for y in [0, 4, 5, 6, 7, 10, 21, 27, h / 2, h - 1] {
                for x in Array(stride(from: 0, to: w, by: 7)) + [w - 1] {
                    let sx = (x * 2 + 1) * 1920 / (w * 2)
                    let sy = (y * 2 + 1) * 1080 / (h * 2)
                    let a = (y * w + x) * 4, b = (sy * 1920 + sx) * 4
                    guard scaled[a..<(a + 4)] == original[b..<(b + 4)] else {
                        return XCTFail("Unexpected scaled pixel at (\(x), \(y)) for \(mode)")
                    }
                }
            }
        }
    }

    @MainActor
    func testSyntheticPoolMatchesTheWindowsGradientWithAndWithoutAnOpaqueTag() throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires the streaming capture API") }
        for mode in ["pool", "opaque", "odd-copy", "odd-pool"] {
            let source = try MacTestPicture.VideoSurfaces(mode: mode)
            for step in [1, 3, 239, 240, 405, 1283] {
                try autoreleasepool {
                    let result = try source.picture(step, inputs: 69)
                    let original = try MacTestPicture.videoPlane(step, inputs: 69)
                    let width = mode.hasPrefix("odd-") ? 1661 : 1920
                    let expected = try XCTUnwrap(original.image.cropping(to: CGRect(x: 0, y: 0, width: width, height: 1080)))
                    XCTAssertEqual(result.image.width, width)
                    XCTAssertTrue(try MacTestPicture.rgba(result.image) == MacTestPicture.rgba(expected))
                    XCTAssertEqual(result.raster.opaqueVideoBuffer != nil, mode == "opaque")
                }
            }
        }
        XCTAssertThrowsError(try MacTestPicture.VideoSurfaces(mode: "unsupported"))
    }

    @MainActor
    func testOnlyTaggedOpaqueNativeVideoCanReuseTheCapturedPixels() async throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires the streaming capture API") }
        let calls = Submissions()
        let encoder = MacFrameEncoder(strategy: .video, dictionary: true, cadence: .smooth, submitVideo: calls.submit)
        let decoder = PCDecoder(dictionary: true)
        for step in 0...7 {
            let source = try Self.buffer()
            calls.source = source
            let matrix = step == 4 ? kCVImageBufferYCbCrMatrix_ITU_R_709_2 : nil
            let frame: HostPicture
            switch step {
            case 2: frame = try Self.paint(source, step: step, opaque: nil)
            case 3: frame = try Self.paint(source, step: step, opaque: kCFBooleanFalse)
            case 5: frame = try Self.paint(source, step: step, space: CGColorSpace.displayP3)
            case 6: frame = HostPicture(image: try Self.paint(source, step: step).image, cursor: nil)
            default: frame = try Self.paint(source, step: step, matrix: matrix)
            }
            let before = try MacTestPicture.rgba(frame.image)
            let sequence = UInt32(step + 1)
            let result = try await encoder.encode(frame, sequence: sequence, at: Double(step) / 60)
            let packet = try XCTUnwrap(result)
            guard packet.hardwareVideo == true else { throw XCTSkip("Requires hardware H.264") }
            XCTAssertTrue(packet.isVideo)
            XCTAssertEqual(calls.fromCapture.count, step + 1)
            XCTAssertEqual(calls.fromCapture.last, step == 1 || step == 7, "step \(step)")
            XCTAssertEqual(try decoder.decode(.h264, packet.wire.dropFirst(5))?.sequence, sequence)
            XCTAssertEqual(try MacTestPicture.rgba(frame.image), before)
            XCTAssertEqual(CVBufferCopyAttachment(source, kCVImageBufferYCbCrMatrixKey, nil) as? String, matrix as String?)
        }
    }

    @MainActor
    func testNetworkBackpressureDoesNotDisableCaptureSubmission() async throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires the streaming capture API") }
        let calls = Submissions()
        let encoder = MacFrameEncoder(strategy: .video, dictionary: true, cadence: .smooth, submitVideo: calls.submit)
        let decoder = PCDecoder(dictionary: true)
        for step in 0...3 {
            let source = try Self.buffer()
            let frame = try Self.paint(source, step: step)
            calls.source = source
            let sequence = UInt32(step + 1)
            let now = Double(step) / 60
            if step == 2 {
                do {
                    _ = try await encoder.encode(frame, sequence: sequence, at: now - 0.001,
                                                 deltaLimit: 24_576, videoLimit: 24, refreshedVideoLimit: { 25 })
                    XCTFail("An unacknowledged video group has insufficient credit")
                } catch is MacFrameEncoder.NeedsDrain {}
                let committed = await encoder.canReusePixels(of: frame)
                XCTAssertFalse(committed)
                XCTAssertEqual(calls.fromCapture.last, true)
            }
            let result = try await encoder.encode(frame, sequence: sequence, at: now)
            let packet = try XCTUnwrap(result)
            if step == 0, packet.hardwareVideo != true { throw XCTSkip("Requires hardware H.264") }
            XCTAssertTrue(packet.isVideo && !packet.videoFailed)
            if step == 2 { XCTAssertEqual(packet.wire[6], 3, "Discard the unsent predictor and restart with an IDR") }
            XCTAssertEqual(try decoder.decode(.h264, packet.wire.dropFirst(5))?.sequence, sequence)
        }
        XCTAssertEqual(calls.fromCapture, [false, true, true, false, true],
                       "After the restart a healthy capture must bypass the copy again")
    }

    @MainActor
    func testRejectedCaptureRestartsInTheOwnedPoolAndDoesNotTryTheDriverAgain() async throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires the streaming capture API") }
        for pending in [false, true] {
            let calls = Submissions()
            calls.reject = true
            let encoder = MacFrameEncoder(strategy: .video, dictionary: true, cadence: .smooth, submitVideo: calls.submit)
            let decoder = PCDecoder(dictionary: true)
            for step in 0...2 {
                let source = try Self.buffer()
                let frame = try Self.paint(source, step: step)
                calls.source = source
                let sequence = UInt32(step + 1)
                let now = Double(step) / 60
                if step == 1, pending {
                    do {
                        _ = try await encoder.encode(frame, sequence: sequence, at: now - 0.001,
                                                     deltaLimit: 24_576, videoLimit: 60_000)
                        XCTFail("A rejected capture must never start a new prediction group with a pending ACK")
                    } catch is MacFrameEncoder.NeedsDrain {}
                    let committed = await encoder.canReusePixels(of: frame)
                    XCTAssertFalse(committed)
                }
                let result = try await encoder.encode(frame, sequence: sequence, at: now)
                let packet = try XCTUnwrap(result)
                if step == 0, packet.hardwareVideo != true { throw XCTSkip("Requires hardware H.264") }
                XCTAssertTrue(packet.isVideo && !packet.videoFailed)
                if step == 1 { XCTAssertEqual(packet.wire[6], 3, "Restart with an independent IDR") }
                XCTAssertEqual(try decoder.decode(.h264, packet.wire.dropFirst(5))?.sequence, sequence)
                XCTAssertNil(CVBufferCopyAttachment(source, kCVImageBufferYCbCrMatrixKey, nil))
            }
            XCTAssertEqual(calls.fromCapture, [false, true, false, false])
        }
    }

    private func checkoutFromFourSurfaces() throws -> () throws -> CVPixelBuffer {
        let settings: [CFString: Any] = [
            kCVPixelBufferWidthKey: Self.w, kCVPixelBufferHeightKey: Self.h,
            kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_32BGRA,
            kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary
        ]
        var result: CVPixelBufferPool?
        XCTAssertEqual(CVPixelBufferPoolCreate(nil, nil, settings as CFDictionary, &result), kCVReturnSuccess)
        let pool = try XCTUnwrap(result)
        let limit = [kCVPixelBufferPoolAllocationThresholdKey: 4] as CFDictionary
        func checkout() throws -> CVPixelBuffer {
            var source: CVPixelBuffer?
            let status = CVPixelBufferPoolCreatePixelBufferWithAuxAttributes(nil, pool, limit, &source)
            guard status == kCVReturnSuccess else {
                XCTFail("Capture stalled at threshold 4 with status \(status)")
                throw PCDecoder.Failure.image
            }
            return try XCTUnwrap(source)
        }
        return checkout
    }

    @MainActor
    func testOfficeEditsAndDuplicatesDoNotStarveAFourSurfaceQueue() async throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires the streaming capture API") }
        let checkout = try checkoutFromFourSurfaces()
        let encoder = MacFrameEncoder(strategy: .office, dictionary: true, cadence: .smooth)
        let color = try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB))
        var pending = try checkout()
        var sequence: UInt32 = 1
        for step in 0..<24 {
            let current = pending
            pending = try checkout()
            let incoming = try checkout()
            let frame = try autoreleasepool {
                CVBufferSetAttachment(current, kCVImageBufferCGColorSpaceKey, color, .shouldPropagate)
                guard CVPixelBufferLockBaseAddress(current, []) == kCVReturnSuccess else { throw PCDecoder.Failure.image }
                do {
                    defer { CVPixelBufferUnlockBaseAddress(current, []) }
                    let base = try XCTUnwrap(CVPixelBufferGetBaseAddress(current))
                    memset(base, 255, CVPixelBufferGetBytesPerRow(current) * Self.h)
                    base.storeBytes(of: UInt8(step / 2), as: UInt8.self)
                }
                return try HostPicture(raster: MacDisplayRaster(buffer: current, width: Self.w, height: Self.h),
                                       cursor: nil)
            }
            let time = Double(step) / 60
            let packet = try await encoder.encode(frame, sequence: sequence, at: time, lastInput: time)
            if step % 2 == 0 {
                XCTAssertNotNil(packet)
                sequence += 1
            } else { XCTAssertNil(packet) }
            if step >= 2 {
                let ref = await encoder.retainedReferenceCanvasBytes
                let spare = await encoder.retainedScratchBytes
                XCTAssertEqual(ref + spare, 0)
            }
            withExtendedLifetime(pending) {}
            pending = incoming
        }
    }

    @MainActor
    func testCaptureReferenceDoesNotStarveAFourSurfaceQueue() async throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires the streaming capture API") }
        let checkout = try checkoutFromFourSurfaces()
        let calls = Submissions()
        let encoder = MacFrameEncoder(strategy: .video, dictionary: true, cadence: .smooth, submitVideo: calls.submit)
        var pending = try checkout()
        for step in 0..<12 {
            // A committed reference, the current sample, one queued sample and
            // a fourth sample about to replace it must fit without queue growth.
            let current = pending
            pending = try checkout()
            let frame = try Self.paint(current, step: step)
            calls.source = current
            let incoming = try checkout()
            let sample = try await encoder.encode(frame, sequence: UInt32(step + 1), at: Double(step) / 60)
            let packet = try XCTUnwrap(sample)
            guard packet.hardwareVideo == true else { throw XCTSkip("Requires hardware H.264") }
            XCTAssertTrue(packet.isVideo)
            withExtendedLifetime(pending) {}
            pending = incoming
        }
        XCTAssertEqual(calls.fromCapture, [false] + Array(repeating: true, count: 11))
    }

    @MainActor
    func testOnlyCommittedVideoCountsAndSkippedFramesCanBeRetried() async throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires the streaming capture API") }
        let calls = Submissions()
        let encoder = MacFrameEncoder(strategy: .video, dictionary: true, cadence: .smooth, submitVideo: calls.submit)
        let decoder = PCDecoder(dictionary: true)
        var stats = MacHostMetrics(start: 0)
        XCTAssertEqual(stats.directVideoFrames, 0)
        for step in 0..<5 {
            let source = try Self.buffer()
            let frame = try Self.paint(source, step: step, opaque: step == 3 ? nil : kCFBooleanTrue)
            calls.source = source
            let now = Double(step + 1) / 60, sequence = UInt32(step + 1)
            if step == 2 {
                calls.dropNext = true
                do {
                    _ = try await encoder.encode(frame, sequence: sequence, at: now - 0.001)
                    XCTFail("An isolated drop must not advance the video sequence")
                } catch is MacVideoEncoder.Dropped {}
                _ = stats.record(nil, began: now - 0.003, captured: now - 0.002, now: now - 0.001, videoDropped: true)
                XCTAssertEqual(stats.directVideoFrames, 1)
            }
            let output = try await encoder.encode(frame, sequence: sequence, at: now)
            let packet = try XCTUnwrap(output)
            guard packet.hardwareVideo == true else { throw XCTSkip("Requires hardware H.264") }
            XCTAssertEqual(try decoder.decode(.h264, packet.wire.dropFirst(5))?.sequence, sequence)
            _ = stats.record(packet, began: now, captured: now + 0.001, now: now + 0.002)
            let repeated = try await encoder.encode(frame, sequence: sequence + 1, at: now + 0.003)
            XCTAssertNil(repeated)
        }
        XCTAssertEqual(calls.fromCapture, [false, true, true, true, false, true])
        XCTAssertEqual(stats.skippedVideoFrames, 1)
        XCTAssertEqual(stats.videoFrames, 5)
        XCTAssertEqual(stats.directVideoFrames, 3)
        XCTAssertEqual(stats.pooledVideoFrames, 1)
        XCTAssertEqual(MacHostMetrics(start: 1).pooledVideoFrames, 0)
        XCTAssertEqual(MacHostMetrics(start: 1).directVideoFrames, 0)
    }

    @MainActor
    func testARejectedVideoBudgetCannotPublishTheBorrowedImage() async throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires the streaming capture API") }
        let calls = Submissions()
        let encoder = MacFrameEncoder(strategy: .video, dictionary: true, cadence: .smooth, submitVideo: calls.submit)
        let decoder = PCDecoder(dictionary: true)
        let base = try Self.paint(Self.buffer(), step: 0)
        let initial = try await encoder.encode(base, sequence: 1, at: 0)
        let first = try XCTUnwrap(initial)
        guard first.hardwareVideo == true else { throw XCTSkip("Requires hardware H.264") }
        XCTAssertEqual(try decoder.decode(.h264, first.wire.dropFirst(5))?.sequence, 1)
        let buffer = try Self.buffer()
        let second = try Self.paint(buffer, step: 1)
        calls.source = buffer
        do {
            _ = try await encoder.encode(second, sequence: 2, at: 0.02, deltaLimit: 1_024, videoLimit: 24)
            XCTFail("An oversized video cannot advance the reference")
        } catch is MacFrameEncoder.NeedsDrain {}
        let stale = await encoder.canReusePixels(of: second)
        XCTAssertFalse(stale)
        let previous = await encoder.canReusePixels(of: base)
        XCTAssertTrue(previous)
        let retried = try await encoder.encode(second, sequence: 2, at: 0.04)
        let independent = try XCTUnwrap(retried)
        XCTAssertEqual(independent.wire[6], 3)
        XCTAssertFalse(independent.usedCaptureSurface)
        XCTAssertEqual(try decoder.decode(.h264, independent.wire.dropFirst(5))?.sequence, 2)
        let next = try Self.buffer()
        calls.source = next
        let third = try await encoder.encode(Self.paint(next, step: 2), sequence: 3, at: 0.06)
        XCTAssertTrue(try XCTUnwrap(third).usedCaptureSurface)
        XCTAssertEqual(calls.fromCapture, [false, true, false, true])
    }

    @MainActor
    func testUnrecognisedMetadataAndNumericOpacityAreNotProofOfOpaqueSRGB() throws {
        guard #available(macOS 14, *) else { throw XCTSkip("Requires the streaming capture API") }
        let unknown = try Self.buffer()
        _ = try Self.paint(unknown, step: 1)
        CVBufferSetAttachment(unknown, "synthetic-extension" as CFString, kCFBooleanTrue, .shouldNotPropagate)
        let raster = try MacDisplayRaster(buffer: unknown, width: Self.w, height: Self.h)
        XCTAssertNil(raster.opaqueVideoBuffer)
        let number = try Self.paint(Self.buffer(), step: 2, opaque: 1 as NSNumber)
        XCTAssertNil(number.raster.opaqueVideoBuffer)
        let depth = try Self.buffer()
        _ = try Self.paint(depth, step: 3)
        CVBufferSetAttachment(depth, kCMFormatDescriptionExtension_HorizontalDisparityAdjustment,
                              10 as NSNumber, .shouldPropagate)
        let nonzero = try MacDisplayRaster(buffer: depth, width: Self.w, height: Self.h)
        XCTAssertNil(nonzero.opaqueVideoBuffer)
    }
}
#endif
