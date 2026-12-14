#if os(macOS)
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
