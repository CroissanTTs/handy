#if os(macOS)
import VideoToolbox
import XCTest
@testable import OfficeDisplayCore

/// The displayed rectangle can end before the H.264 edge and before the next row.
final class MacVideoRowTests: XCTestCase {
    private func pattern(_ w: Int, _ h: Int, _ n: Int, edited: Bool = false) throws -> HostPicture {
        try MacTestPicture.draw(w, h) { context in
            context.setFillColor(red: 0.1, green: CGFloat(n + 1) / 8, blue: 0.9, alpha: 1)
            context.fill(CGRect(x: 0, y: 0, width: w, height: h))
            for y in stride(from: 0, to: h, by: 19) {
                context.setFillColor(red: 1, green: 0, blue: 0, alpha: 1)
                context.fill(CGRect(x: w - 7, y: y, width: 7, height: 9))
            }
            context.setFillColor(gray: 1, alpha: 1)
            context.fill(CGRect(x: 0, y: h - 1, width: w, height: 1))
            if edited {
                context.setFillColor(gray: 0, alpha: 1)
                context.fill(CGRect(x: w - 1, y: h - 1, width: 1, height: 1))
            }
        }
    }

    private func checkRows(_ source: CGImage, submitted buffer: CVPixelBuffer) throws {
        let w = source.width, h = source.height
        let space = try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB))
        let expected = try XCTUnwrap(CGContext(data: nil, width: w, height: h, bitsPerComponent: 8,
            bytesPerRow: w * 4, space: space,
            bitmapInfo: CGBitmapInfo.byteOrder32Little.rawValue | CGImageAlphaInfo.premultipliedFirst.rawValue))
        expected.draw(source, in: CGRect(x: 0, y: 0, width: w, height: h))
        let reference = try XCTUnwrap(expected.data)
        let stride = CVPixelBufferGetBytesPerRow(buffer)
        XCTAssertEqual(CVPixelBufferGetWidth(buffer), w + w % 2)
        XCTAssertEqual(CVPixelBufferGetHeight(buffer), h + h % 2)
        guard stride >= (w + w % 2) * 4,
              CVPixelBufferGetDataSize(buffer) >= stride * (h + h % 2),
              CVPixelBufferLockBaseAddress(buffer, .readOnly) == kCVReturnSuccess else {
            return XCTFail("Invalid coded extent")
        }
        defer { CVPixelBufferUnlockBaseAddress(buffer, .readOnly) }
        let base = try XCTUnwrap(CVPixelBufferGetBaseAddress(buffer))
        withExtendedLifetime(expected) {
            for y in 0..<(h + h % 2) {
                let row = base + y * stride, original = reference + min(y, h - 1) * w * 4
                if memcmp(row, original, w * 4) != 0 { return XCTFail("Visible row \(y) changed") }
                if w % 2 != 0, memcmp(row + w * 4, original + (w - 1) * 4, 4) != 0 {
                    return XCTFail("Last column was not replicated at row \(y)")
                }
            }
        }
    }

    func testOddAndPaddedSurfacesKeepCodedEdgesAndRestoreVisiblePixels() async throws {
        for (w, h) in [(1661, 1080), (1384, 900), (1280, 721), (1281, 721)] {
            var submitted: CVPixelBuffer?
            let encoder = MacFrameEncoder(strategy: .video, dictionary: true, cadence: .smooth) {
                session, pixels, time, duration, properties, info, callback in
                submitted = pixels
                return MacVideoEncoder.submit(session, pixels, time, duration, properties, info, callback)
            }
            let decoder = PCDecoder(dictionary: true)
            var stats = MacHostMetrics(start: 0)
            for i in 0..<3 {
                let source = try pattern(w, h, i)
                let output = try await encoder.encode(source, sequence: UInt32(i + 1), at: Double(i) / 60)
                let packet = try XCTUnwrap(output)
                guard packet.hardwareVideo == true else { throw XCTSkip("Requires hardware H.264") }
                XCTAssertTrue(packet.isVideo)
                XCTAssertFalse(packet.usedCaptureSurface)
                XCTAssertEqual(packet.usedVideoSurface, i > 0, "\(w) x \(h)")
                let seen = try XCTUnwrap(try decoder.decode(.h264, packet.wire.dropFirst(5)))
                XCTAssertEqual(seen.image.width, w)
                XCTAssertEqual(seen.image.height, h)
                try checkRows(source.image, submitted: XCTUnwrap(submitted))
                _ = stats.record(packet, began: 0, captured: 0, now: Double(i + 1) / 60)
                XCTAssertEqual(stats.pooledVideoFrames, i)
                XCTAssertEqual(stats.directVideoFrames, 0)
            }
            let duplicate = try pattern(w, h, 2)
            let empty = try await encoder.encode(duplicate, sequence: 4, at: 0.045)
            XCTAssertNil(empty, "Padding outside the image must not be compared")
            var sequence: UInt32 = 4
            var restored: PCFrame?
            for pass in 0..<48 {
                guard let packet = try await encoder.encode(duplicate, sequence: sequence, at: 1 + Double(pass) / 10)
                else { break }
                XCTAssertTrue(packet.isRepair)
                restored = try decoder.decode(.tiles, packet.wire.dropFirst(5))
                sequence += 1
            }
            let original = try MacTestPicture.rgba(duplicate.image)
            XCTAssertTrue(try MacTestPicture.rgba(XCTUnwrap(restored).image) == original)
            let corner = try pattern(w, h, 2, edited: true)
            let delta = try await encoder.encode(corner, sequence: sequence, at: 7)
            let changed = try XCTUnwrap(delta)
            XCTAssertEqual(changed.patches + changed.references, 1)
            let image = try XCTUnwrap(try decoder.decode(.tiles, changed.wire.dropFirst(5))).image
            XCTAssertTrue(try MacTestPicture.rgba(image) == MacTestPicture.rgba(corner.image))
        }
    }
}
#endif
