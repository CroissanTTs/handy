#if os(macOS)
import XCTest
@testable import OfficeDisplayCore

/// Opaque sRGB, top-left coordinates. Shared by the Swift tests and the Windows peer loopback.
enum MacTestPicture {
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
                         cursor: CGPoint? = nil, edited: Bool = false) throws -> HostPicture {
        try draw(width, height, cursor: cursor) { canvas in
            canvas.setFillColor(gray: 1, alpha: 1)
            canvas.fill(CGRect(x: 0, y: 0, width: width, height: height))
            canvas.setFillColor(red: 0, green: 0, blue: 1, alpha: 1)
            for row in stride(from: 3, to: height, by: 16) {
                canvas.fill(CGRect(x: 2, y: row, width: width - 4, height: 1))
            }
            canvas.setFillColor(red: 1, green: 0, blue: 0, alpha: 1)
            canvas.fill(CGRect(x: width - 3, y: height - 3, width: 3, height: 3))
            if edited { canvas.fill(CGRect(x: 12, y: 5, width: 1, height: 13)) }
        }
    }
}
#endif
