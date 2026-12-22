#if os(macOS)
import CoreVideo
import XCTest
@testable import OfficeDisplayCore

/// Opaque sRGB, top-left coordinates. Shared by the Swift tests and the Windows peer loopback.
enum MacTestPicture {
    /// Normalize both the synthetic source and the decoder's snapshots, including the alpha byte.
    static func rgba(_ image: CGImage) throws -> Data {
        let space = try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB))
        let canvas = try XCTUnwrap(CGContext(data: nil, width: image.width, height: image.height,
            bitsPerComponent: 8, bytesPerRow: image.width * 4, space: space,
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue))
        canvas.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
        return Data(bytes: try XCTUnwrap(canvas.data), count: image.height * canvas.bytesPerRow)
    }

    static func draw(_ width: Int = 259, _ height: Int = 131, cursor: CGPoint? = nil,
                     paint: (CGContext) -> Void = { _ in }) throws -> HostPicture {
        let space = try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB))
        let canvas = try XCTUnwrap(CGContext(data: nil, width: width, height: height,
            bitsPerComponent: 8, bytesPerRow: width * 4, space: space,
            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue))
        canvas.translateBy(x: 0, y: CGFloat(height))
        canvas.scaleBy(x: 1, y: -1)
        canvas.setFillColor(red: 0, green: 0, blue: 0, alpha: 1)
        canvas.fill(CGRect(x: 0, y: 0, width: width, height: height))
        paint(canvas)
        return HostPicture(image: try XCTUnwrap(canvas.makeImage()), cursor: cursor)
    }

    // Synthetic full-screen noise with asymmetric landmarks and one optional, aligned edit.
    static func texture(_ width: Int, _ height: Int, edited: Bool = false) throws -> HostPicture {
        try draw(width, height, cursor: CGPoint(x: width - 1, y: height - 1)) { canvas in
            let pixels = canvas.data!.assumingMemoryBound(to: UInt32.self)
            var seed: UInt32 = 0x1234_5678
            for i in 0..<(width * height) {
                seed ^= seed << 13
                seed ^= seed >> 17
                seed ^= seed << 5
                pixels[i] = seed | 0xff00_0000
            }
            canvas.setFillColor(red: 0, green: 0, blue: 1, alpha: 1)
            canvas.fill(CGRect(x: 0, y: 0, width: 256, height: 256))
            canvas.setFillColor(red: 1, green: 0, blue: 0, alpha: 1)
            canvas.fill(CGRect(x: width - 256, y: height - 256, width: 256, height: 256))
            if edited {
                canvas.setFillColor(red: 0, green: 1, blue: 0, alpha: 1)
                canvas.fill(CGRect(x: 320, y: 320, width: 64, height: 64))
            }
        }
    }

    // Slow full-screen colour change, moving white bar and high-contrast odd edges.
    static func motion(_ step: Int, width: Int = 321, height: Int = 181) throws -> HostPicture {
        try draw(width, height, cursor: CGPoint(x: width - 1, y: height - 1)) { canvas in
            let t = CGFloat((step % 12) * 4) / 255
            canvas.setFillColor(red: 0.8, green: 0.2 + t, blue: 0.1, alpha: 1)
            canvas.fill(CGRect(x: 0, y: 0, width: width, height: height))
            canvas.setFillColor(red: 0.1, green: 0.2 + t, blue: 0.8, alpha: 1)
            canvas.fill(CGRect(x: 0, y: height / 2, width: width, height: height - height / 2))
            canvas.setFillColor(gray: 1, alpha: 1)
            canvas.fill(CGRect(x: 32 + (step % 12) * 16, y: 0, width: 16, height: height))
        }
    }

    static func sample(_ step: Int, cursor: CGPoint? = nil) throws -> HostPicture {
        try draw(cursor: cursor) { canvas in
            func stripe(_ x: Int, _ y: Int) {
                canvas.setFillColor(red: 1, green: 0, blue: 0, alpha: 1)
                canvas.fill(CGRect(x: x, y: y, width: 64, height: 32))
                canvas.setFillColor(red: 0, green: 1, blue: 0, alpha: 1)
                canvas.fill(CGRect(x: x, y: y + 32, width: 64, height: 32))
            }
            if step >= 2 {
                stripe(64, 0)
                canvas.setFillColor(red: 0, green: 0, blue: 1, alpha: 1)
                canvas.fill(CGRect(x: 256, y: 128, width: 3, height: 3))
            }
            if step >= 3 { stripe(128, 64) }
        }
    }

    // One-pixel strokes and a clipped corner expose JPEG ringing and tile orientation.
    static func document(_ width: Int = 259, _ height: Int = 131,
                         cursor: CGPoint? = nil, edited: Bool = false, shifted: Bool = false) throws -> HostPicture {
        try draw(width, height, cursor: cursor) { canvas in
            canvas.setFillColor(gray: 1, alpha: 1)
            canvas.fill(CGRect(x: 0, y: 0, width: width, height: height))
            canvas.setFillColor(red: 0, green: 0, blue: 1, alpha: 1)
            for row in stride(from: shifted ? 8 : 3, to: height, by: 16) {
                canvas.fill(CGRect(x: 2, y: row, width: width - 4, height: 1))
            }
            canvas.setFillColor(red: 1, green: 0, blue: 0, alpha: 1)
            canvas.fill(CGRect(x: width - 3, y: height - 3, width: 3, height: 3))
            if edited { canvas.fill(CGRect(x: 12, y: 5, width: 1, height: 13)) }
        }
    }

    /// Same synthetic 240 x 135 panning gradient and 8-bit input marker as
    /// Windows RC 24 pc_scroll_smoke. Nearest-neighbour at 1920 x 1080.
    static func videoPlane(_ step: Int, inputs: Int) throws -> HostPicture {
        let width = 1920, height = 1080
        let space = try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB))
        let bits = CGImageAlphaInfo.noneSkipFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue
        let canvas = try XCTUnwrap(CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                                            bytesPerRow: width * 4, space: space, bitmapInfo: bits))
        let pixels = try XCTUnwrap(canvas.data).assumingMemoryBound(to: UInt32.self)
        fillVideoPlane(pixels, step: step, inputs: inputs)
        return HostPicture(image: try XCTUnwrap(canvas.makeImage()), cursor: nil)
    }

    private static func fillVideoPlane(_ pixels: UnsafeMutablePointer<UInt32>, step: Int, inputs: Int,
                                       width: Int = 1920, height: Int = 1080, pitch: Int = 1920) {
        // Keep all 240 × 135 cells when lowering the capture limit. Rounded
        // cell boundaries match nearest-neighbour sampling at pixel centres.
        // The original odd-width fixture still crops the right edge.
        let columns = height == 1080 ? (width + 7) / 8 : 240
        func edge(_ cell: Int) -> Int { (cell * height + 67) / 135 }
        for y in 0..<135 {
            let top = edge(y)
            let row = pixels + top * pitch
            let sy = (y + 135 - step / 3 % 135) % 135
            for x in 0..<columns {
                let sx = (x + 240 - step % 240) % 240
                let red = (sx * 5 + sy) & 255, green = (sy * 4 + sx) & 255, blue = (sx + sy) & 255
                var pixel = UInt32(0xff000000 | red << 16 | green << 8 | blue)
                if y < 4, (4..<36).contains(x) {
                    pixel = inputs & (1 << ((x - 4) / 4)) == 0 ? 0xff000000 : 0xffffffff
                }
                for i in edge(x)..<min(width, edge(x + 1)) { row[i] = pixel }
            }
            for i in 1..<(edge(y + 1) - top) { (row + i * pitch).update(from: row, count: width) }
        }
    }

    /// A bounded synthetic producer. Each pair fills identical sRGB BGRA
    /// pixels, without a display, system events or a screen recording prompt.
    @MainActor
    final class VideoSurfaces {
        private let pool: CVPixelBufferPool
        private let limit = [kCVPixelBufferPoolAllocationThresholdKey: 4] as CFDictionary
        private let color: CGColorSpace
        private let width: Int
        private let height: Int
        private let opaque: Bool
        private let forceCopy: Bool

        init(mode: String) throws {
            switch mode {
            case "opaque-900": (width, height) = (1600, 900)
            case "opaque-720": (width, height) = (1280, 720)
            case "odd-copy", "odd-pool": (width, height) = (1661, 1080)
            case "pool", "opaque": (width, height) = (1920, 1080)
            default: throw PCDecoder.Failure.header
            }
            opaque = mode.hasPrefix("opaque")
            forceCopy = mode == "odd-copy"
            color = try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB))
            let settings: [CFString: Any] = [
                kCVPixelBufferWidthKey: width, kCVPixelBufferHeightKey: height,
                kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_32BGRA,
                kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary
            ]
            var result: CVPixelBufferPool?
            guard CVPixelBufferPoolCreate(nil, nil, settings as CFDictionary, &result) == kCVReturnSuccess,
                  let result else { throw PCDecoder.Failure.image }
            pool = result
        }

        func picture(_ step: Int, inputs: Int) throws -> HostPicture {
            guard #available(macOS 14, *) else { throw XCTSkip("Requires the streaming capture API") }
            var value: CVPixelBuffer?
            guard CVPixelBufferPoolCreatePixelBufferWithAuxAttributes(nil, pool, limit, &value) == kCVReturnSuccess,
                  let value else { throw PCDecoder.Failure.image }
            let rowBytes = CVPixelBufferGetBytesPerRow(value)
            guard rowBytes >= width * 4, rowBytes.isMultiple(of: 4),
                  rowBytes * height <= CVPixelBufferGetDataSize(value) else { throw PCDecoder.Failure.image }
            CVBufferRemoveAllAttachments(value)
            CVBufferSetAttachment(value, kCVImageBufferCGColorSpaceKey, color, .shouldPropagate)
            if opaque {
                CVBufferSetAttachment(value, kCVImageBufferAlphaChannelIsOpaque, kCFBooleanTrue, .shouldPropagate)
            }
            guard CVPixelBufferLockBaseAddress(value, []) == kCVReturnSuccess else { throw PCDecoder.Failure.image }
            do {
                defer { CVPixelBufferUnlockBaseAddress(value, []) }
                guard let start = CVPixelBufferGetBaseAddress(value) else { throw PCDecoder.Failure.image }
                fillVideoPlane(start.assumingMemoryBound(to: UInt32.self), step: step, inputs: inputs,
                               width: width, height: height, pitch: rowBytes / 4)
            }
            var result = try HostPicture(raster: MacDisplayRaster(buffer: value, width: width, height: height), cursor: nil)
            #if HANDY_VIDEO_TIMING
            result.forceVideoCopy = forceCopy
            #endif
            return result
        }
    }

    /// A fixed 24-step, 1080p source. Render only the currently due image,
    /// keeping two source pages rather than a queue of full-size bitmaps.
    static func motionSequence(space: Bool, markerX: Int = 8) throws -> (Int) throws -> HostPicture {
        let width = 1920, height = 1080
        let left = try scrolling(0, width: width, height: height)
        let right = try scrolling(37, width: width, height: height)
        return { phase in
            precondition((0...24).contains(phase))
            let page = try space ? left : scrolling(phase * 32, width: width, height: height)
            return try draw(width, height) { canvas in
                let x = space ? width * phase / 24 : 0
                canvas.saveGState()
                canvas.translateBy(x: 0, y: CGFloat(height))
                canvas.scaleBy(x: 1, y: -1)
                canvas.draw(page.image, in: CGRect(x: -x, y: 0, width: width, height: height))
                if x > 0 {
                    canvas.draw(right.image, in: CGRect(x: width - x, y: 0, width: width, height: height))
                }
                canvas.restoreGState()
                // Fixed header outside the scrolling text. The viewer reads
                // only the centres, away from chroma and quantisation edges.
                for bit in 0..<5 {
                    canvas.setFillColor(gray: phase & (1 << bit) == 0 ? 0 : 1, alpha: 1)
                    canvas.fill(CGRect(x: markerX + 32 * bit, y: 8, width: 32, height: 32))
                }
            }
        }
    }

    /// Fixed title bar, striped sidebar and footer around a scrolling document.
    static func scrolling(_ offset: Int, width: Int = 1920, height: Int = 1080,
                          edit: Bool = false) throws -> HostPicture {
        try draw(width, height) { canvas in
            canvas.setFillColor(gray: 1, alpha: 1)
            canvas.fill(CGRect(x: 0, y: 0, width: width, height: height))
            canvas.setFillColor(red: 0, green: 0, blue: 1, alpha: 1)
            for y in stride(from: 0, to: height, by: 17) {
                canvas.fill(CGRect(x: 4, y: y, width: 76, height: 6))
            }
            canvas.fill(CGRect(x: 83, y: 8, width: width - 124, height: 35))
            canvas.fill(CGRect(x: 83, y: height - 30, width: width - 124, height: 20))
            canvas.clip(to: CGRect(x: 83, y: 57, width: width - 124, height: height - 94))
            canvas.setFillColor(gray: 0, alpha: 1)
            for y in stride(from: 0, to: height + offset, by: 13) {
                let length = width - 124 - (y * 47 % (width / 2))
                canvas.fill(CGRect(x: 83, y: y - offset, width: length, height: 4))
            }
            if edit {
                canvas.setFillColor(red: 1, green: 0, blue: 0, alpha: 1)
                canvas.fill(CGRect(x: 111, y: 212, width: 1, height: 1))
            }
        }
    }
}
#endif
