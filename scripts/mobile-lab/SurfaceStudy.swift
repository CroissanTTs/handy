#if os(macOS)
import CoreGraphics
import CoreVideo
import CryptoKit
import Foundation

// Synthetic capture buffers only. No SCStream, socket or global inputs.
enum LabError: Error { case invalid, mismatch, thermal }
@MainActor private var clock = 0.0
@MainActor func labClock() -> Double { clock }

@main @MainActor
private enum SurfaceStudy {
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
        for i in 0..<(w * h) where a[i] | 0xff00_0000 != b[i] { throw LabError.mismatch }
        return raster
    }

    private static func tick() -> Double { Double(DispatchTime.now().uptimeNanoseconds) / 1e6 }

    private static func trial(_ frames: [MacDisplayRaster], useStride: Bool, scene: String) async throws {
        let encoder = MacFrameEncoder(strategy: scene == "full60" ? .video : .auto,
                                      dictionary: true, cadence: .smooth)
        let warmup = 12, count = 120
        var timings = [Double](), packets = [Data]()
        var start = ControllerUsage(), videos = 0, scrolls = 0, unchanged = 0
        timings.reserveCapacity(count)
        packets.reserveCapacity(warmup + count)
        for i in 0..<(warmup + count) {
            if i.isMultiple(of: 10), ProcessInfo.processInfo.thermalState.rawValue >= 2 { throw LabError.thermal }
            if i == warmup { start = controllerUsage() }
            let phase = i % 30
            let sample = frames[min(phase, 30 - phase)]
            let picture = useStride ? HostPicture(raster: sample, cursor: nil)
                                    : HostPicture(image: sample.image, cursor: nil)
            let began = tick()
            let result = try await encoder.encode(picture, sequence: UInt32(packets.count + 1),
                                                  at: 1 + Double(i) / 60, afterScroll: scene == "scroll60")
            if i >= warmup { timings.append(tick() - began) }
            guard let result else {
                if i >= warmup { unchanged += 1 }
                continue
            }
            guard !result.videoFailed, !result.isVideo || result.hardwareVideo == true else { throw LabError.invalid }
            packets.append(result.wire)
            if i >= warmup {
                if result.isVideo { videos += 1 }
                if result.isScroll { scrolls += 1 }
            }
        }
        let end = controllerUsage()
        guard end.cycles > start.cycles, end.cpu_us > start.cpu_us, !packets.isEmpty else { throw LabError.invalid }
        // Verify after sampling. Hardware bitstreams may differ even when
        // their decoded pixels match. Include the entire warmup in both.
        var wireHash = SHA256(), pixels = SHA256()
        let decoder = PCDecoder(dictionary: true)
        let w = frames[0].image.width, h = frames[0].image.height
        guard let color = CGColorSpace(name: CGColorSpace.sRGB),
              let output = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8,
                                     bytesPerRow: w * 4, space: color,
                                     bitmapInfo: CGBitmapInfo.byteOrder32Little.rawValue |
                                         CGImageAlphaInfo.premultipliedFirst.rawValue)
        else { throw LabError.invalid }
        output.setBlendMode(.copy)
        for (index, packet) in packets.enumerated() {
            try autoreleasepool {
                guard let kind = OfficeWire.Kind(rawValue: packet[4]),
                      let frame = try decoder.decode(kind, packet.dropFirst(5)),
                      frame.sequence == UInt32(index + 1), frame.image.width == w, frame.image.height == h
                else { throw LabError.mismatch }
                output.draw(frame.image, in: CGRect(x: 0, y: 0, width: w, height: h))
                guard let bytes = output.data else { throw LabError.invalid }
                pixels.update(bufferPointer: UnsafeRawBufferPointer(start: bytes, count: w * h * 4))
                wireHash.update(data: packet)
            }
        }
        let denominator = Double(count)
        timings.sort()
        let row: [String: Any] = [
            "source": scene, "stride": useStride, "width": frames[0].image.width, "height": frames[0].image.height,
            "pitch": frames[0].image.bytesPerRow, "samples": count, "warmup": warmup,
            "video": videos, "scroll": scrolls, "unchanged": unchanged, "decoded": packets.count,
            "wire_bytes_including_warmup": packets.reduce(0) { $0 + $1.count },
            "pixels": pixels.finalize().map { String(format: "%02x", $0) }.joined(),
            "stream": wireHash.finalize().map { String(format: "%02x", $0) }.joined(),
            "p50_ms": timings[(count - 1) / 2], "p95_ms": timings[(count * 95 - 1) / 100],
            "cpu_ms": Double(end.cpu_us - start.cpu_us) / (denominator * 1e3),
            "mJ": Double(end.energy_nj - start.energy_nj) / (denominator * 1e6),
            "million_instructions": Double(end.instructions - start.instructions) / (denominator * 1e6),
            "performance_core_share": Double(end.pcycles - start.pcycles) / Double(end.cycles - start.cycles)
        ]
        let json = try JSONSerialization.data(withJSONObject: row, options: .sortedKeys)
        print(String(decoding: json, as: UTF8.self))
    }

    static func main() async {
        do {
            let args = CommandLine.arguments
            guard args.count == 5, ["full60", "scroll60", "drag60"].contains(args[2]),
                  let w = Int(args[3]), let h = Int(args[4]), (1280...1920).contains(w),
                  (720...1080).contains(h), let space = CGColorSpace(name: CGColorSpace.sRGB)
            else { throw LabError.invalid }
            let pictures = try Pictures(URL(fileURLWithPath: args[1]), args[2])
            var frames = [MacDisplayRaster]()
            for tick in 0...15 {
                clock = tick == 0 ? 0 : (Double(tick) + 0.25) / 60
                let frame = try autoreleasepool {
                    try surface(pictures.capture().image, width: w, height: h, space: space)
                }
                frames.append(frame)
            }
            for useStride in [false, true, true, false] {
                try await trial(frames, useStride: useStride, scene: args[2])
            }
        } catch {
            fputs("Surface comparison failed: \(error)\n", stderr)
            exit(1)
        }
    }
}
#endif
