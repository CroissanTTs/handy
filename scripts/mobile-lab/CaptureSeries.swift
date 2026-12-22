#if os(macOS)
import CoreGraphics
import CoreVideo
import Foundation

/// One immutable source for the offline encoder study and the paced TLS loop.
/// Both use the same 16 phases, traversed forwards then backwards at 60 Hz.
@MainActor
final class CaptureSeries {
    let frames: [MacDisplayRaster]
    let policy: String
    private var start: Double?

    init(_ pictures: Pictures, width w: Int, height h: Int, policy: String = "native", paired: Bool = false) throws {
        guard (1280...1920).contains(w), (720...1080).contains(h),
              ["native", "ordinary", "composite", "fresh"].contains(policy),
              let space = CGColorSpace(name: CGColorSpace.sRGB)
        else { throw LabError.invalid }
        self.policy = policy
        frames = try (0...15).map { tick in
            try autoreleasepool {
                // The offline repeat study needs distinct capture objects with identical pixels.
                try Self.surface(pictures.render(paired ? tick / 2 : tick), width: w, height: h, space: space)
            }
        }
    }

    var receipt: [String: Any] {
        let image = frames[0].image
        return ["width": image.width, "height": image.height, "pitch": image.bytesPerRow, "policy": policy]
    }

    func capture(at now: Double) -> HostPicture {
        let origin = start ?? now
        start = origin
        let phase = max(0, Int((now - origin) * 60)) % 30
        let sample = frames[min(phase, 30 - phase)]
        return policy == "composite" ? HostPicture(image: sample.image, cursor: nil)
                                     : HostPicture(raster: sample, cursor: nil)
    }

    private static func canvas(_ w: Int, _ h: Int, _ space: CGColorSpace) throws -> CGContext {
        let info = CGBitmapInfo.byteOrder32Little.rawValue | CGImageAlphaInfo.noneSkipFirst.rawValue
        guard let context = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8,
                                      bytesPerRow: w * 4, space: space, bitmapInfo: info)
        else { throw LabError.invalid }
        return context
    }

    /// Use integral source pixels. The fixture never scales a page to fit
    /// the test width, which would change the scroll detector's workload.
    private static func surface(_ image: CGImage, width w: Int, height h: Int,
                                space: CGColorSpace) throws -> MacDisplayRaster {
        let properties = [kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary] as CFDictionary
        var buffer: CVPixelBuffer?
        guard CVPixelBufferCreate(nil, w, h, kCVPixelFormatType_32BGRA, properties, &buffer) == kCVReturnSuccess,
              let buffer, CVPixelBufferLockBaseAddress(buffer, []) == kCVReturnSuccess
        else { throw LabError.invalid }
        do {
            defer { CVPixelBufferUnlockBaseAddress(buffer, []) }
            let info = CGBitmapInfo.byteOrder32Little.rawValue | CGImageAlphaInfo.premultipliedFirst.rawValue
            guard let base = CVPixelBufferGetBaseAddress(buffer),
                  let context = CGContext(data: base, width: w, height: h, bitsPerComponent: 8,
                                          bytesPerRow: CVPixelBufferGetBytesPerRow(buffer), space: space,
                                          bitmapInfo: info) else { throw LabError.invalid }
            context.setBlendMode(.copy)
            context.draw(image, in: CGRect(x: (w - image.width) / 2, y: (h - image.height) / 2,
                                           width: image.width, height: image.height))
            context.flush()
        }
        CVBufferSetAttachment(buffer, kCVImageBufferCGColorSpaceKey, space, .shouldPropagate)
        let raster = try MacDisplayRaster(buffer: buffer, width: w, height: h)
        let expected = try canvas(w, h, space), actual = try canvas(w, h, space)
        expected.draw(raster.image, in: CGRect(x: 0, y: 0, width: w, height: h))
        guard try MacFrameEncoder.copyNativeBGRA(raster, into: actual),
              let a = expected.data?.assumingMemoryBound(to: UInt32.self),
              let b = actual.data?.assumingMemoryBound(to: UInt32.self) else { throw LabError.invalid }
        for i in 0..<(w * h) where a[i] | 0xff00_0000 != b[i] { throw LabError.invalid }
        return raster
    }
}
#endif
