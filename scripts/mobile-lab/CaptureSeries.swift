#if os(macOS)
import CoreGraphics
import CoreVideo
import Foundation

/// One immutable source for the offline encoder study and the paced TLS loop.
/// Both use the same 16 phases, traversed forwards then backwards at 60 Hz.
@MainActor
final class CaptureSeries {
    enum Pattern { case motion, paired, edge, blink, opaqueVideo }
    let frames: [MacDisplayRaster]
    let policy: String
    private var start: Double?

    init(_ pictures: Pictures, width w: Int, height h: Int, policy: String = "native",
         pattern: Pattern = .motion) throws {
        guard (1280...1920).contains(w), (720...1080).contains(h),
              ["native", "ordinary", "composite", "fresh"].contains(policy),
              let space = CGColorSpace(name: CGColorSpace.sRGB)
        else { throw LabError.invalid }
        self.policy = policy
        frames = try (0...15).map { tick in
            try autoreleasepool {
                // The offline repeat study needs distinct capture objects with identical pixels.
                let phase: Int, dot: Int?
                switch pattern {
                case .motion, .opaqueVideo: (phase, dot) = (tick, nil)
                case .paired: (phase, dot) = (tick / 2, nil)
                case .edge: (phase, dot) = (0, tick)
                case .blink: (phase, dot) = (0, tick / 2)
                }
                return try Self.surface(pictures.render(phase), width: w, height: h, space: space, dot: dot,
                                        certifyOpaque: pattern == .opaqueVideo)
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
                                space: CGColorSpace, dot: Int?, certifyOpaque: Bool) throws -> MacDisplayRaster {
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
            if certifyOpaque {
                // Only this synthetic source can assert opacity after checking
                // every pixel once. Never mark real captures from here.
                for y in 0..<h {
                    let bytes = (base + y * context.bytesPerRow).assumingMemoryBound(to: UInt8.self)
                    for x in 0..<w where bytes[4 * x + 3] != 255 { throw LabError.invalid }
                }
                CVBufferSetAttachment(buffer, kCVImageBufferAlphaChannelIsOpaque, kCFBooleanTrue, .shouldPropagate)
            }
            // Keep the rest of the page identical. Alternate the bottom-right
            // pixel every capture or every other phase, including direction changes.
            if let dot {
                let offset = (h - 1) * context.bytesPerRow + (w - 1) * 4
                base.storeBytes(of: UInt32(0xff00_0000) | UInt32(dot * 11), toByteOffset: offset, as: UInt32.self)
            }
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
