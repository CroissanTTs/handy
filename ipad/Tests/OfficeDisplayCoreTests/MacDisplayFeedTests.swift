#if os(macOS)
import CoreVideo
import ScreenCaptureKit
import XCTest
@testable import OfficeDisplayCore

final class MacDisplayFeedTests: XCTestCase {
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
