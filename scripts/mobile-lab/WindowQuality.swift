#if os(macOS)
import CoreGraphics
import Foundation

// Offline reference clock for Pictures. No socket, desktop, or system inputs.
enum LabError: Error { case invalid }
@MainActor private var clock = 0.0
@MainActor func labClock() -> Double { clock }

/// Hold the source phase fixed when comparing the two inputs to VideoToolbox.
/// Measure only the 640 x 360 moving material, never the synthetic padding.
@main
private enum WindowQuality {
    struct Errors {
        var absolute: Int64 = 0, squared: Int64 = 0
        var channels = 0
        var samples: [Double] = []

        mutating func compare(_ source: CGContext, _ decoded: CGImage) throws {
            let box = CGRect(x: 853, y: 360, width: 640, height: 360)
            guard let crop = decoded.cropping(to: box), let rgb = source.colorSpace,
                  let patch = CGContext(data: nil, width: 640, height: 360, bitsPerComponent: 8,
                                        bytesPerRow: 640 * 4, space: rgb, bitmapInfo: source.bitmapInfo.rawValue),
                  let a = source.data?.assumingMemoryBound(to: UInt8.self),
                  let b = patch.data?.assumingMemoryBound(to: UInt8.self) else { throw LabError.invalid }
            patch.interpolationQuality = .none
            patch.draw(crop, in: CGRect(x: 0, y: 0, width: 640, height: 360))
            var difference: Int64 = 0, energy: Int64 = 0
            withExtendedLifetime((source, patch)) {
                for y in 0..<360 {
                    let row = a + (360 + y) * source.bytesPerRow + 853 * 4
                    let actual = b + y * patch.bytesPerRow
                    for x in stride(from: 0, to: 640 * 4, by: 4) {
                        for channel in 0..<3 {
                            let d = Int64(row[x + channel]) - Int64(actual[x + channel])
                            difference += abs(d)
                            energy += d * d
                        }
                    }
                }
            }
            let n = 640 * 360 * 3
            absolute += difference
            squared += energy
            channels += n
            samples.append(Double(difference) / Double(n))
        }
    }

    @MainActor static func main() throws {
        let args = CommandLine.arguments
        guard args.count == 4, let kbps = Int(args[3]), [1024, 4096].contains(kbps),
              ["full", "plain"].contains(args[2]),
              let area = PCRegion(x: 832, y: 320, width: 704, height: 448,
                                  desktopWidth: 1920, desktopHeight: 1080),
              let space = CGColorSpace(name: CGColorSpace.sRGB),
              let bitmap = CGContext(data: nil, width: 1920, height: 1080, bitsPerComponent: 8,
                                     bytesPerRow: 1920 * 4, space: space,
                                     bitmapInfo: CGBitmapInfo.byteOrder32Little.rawValue |
                                         CGImageAlphaInfo.premultipliedFirst.rawValue)
        else { throw LabError.invalid }
        let scene = try Pictures(URL(fileURLWithPath: args[1]), "window")
        _ = try scene.capture()
        let encoder = try MacVideoEncoder(width: 1920, height: 1080, rateKbps: kbps, extendedGroup: true)
        var decoder: PCVideoDecoder?
        var errors = Errors(), sizes = [Int](), keySizes = [Int](), keyPhases = [Int]()
        bitmap.setBlendMode(.copy)
        bitmap.interpolationQuality = .none
        // Phase 0 is normally a JPEG. Start at 1 and include the periodic IDR.
        for phase in 1...209 {
            try autoreleasepool {
                clock = (240 + Double(phase) + 0.25) / 30
                let input = try scene.capture()
                bitmap.draw(input.image, in: CGRect(x: 0, y: 0, width: 1920, height: 1080))
                let frame = try encoder.encode(bitmap, area: args[2] == "plain" ? area : nil)
                let unit = try AVCAccessUnit(frame.body)
                if frame.idr {
                    keySizes.append(frame.body.count)
                    keyPhases.append(phase)
                    decoder = try PCVideoDecoder(unit: unit, width: 1920, height: 1080)
                }
                guard let decoder else { throw LabError.invalid }
                sizes.append(frame.body.count)
                try errors.compare(bitmap, decoder.decode(unit, width: 1920, height: 1080))
            }
        }
        guard errors.samples.count == 209, errors.squared > 0, keyPhases.first == 1,
              let worst = errors.samples.max() else { throw LabError.invalid }
        func rounded(_ n: Double) -> Double { (n * 1000).rounded() / 1000 }
        let total = Double(errors.channels)
        let row: [String: Any] = ["source": args[2], "kbps": kbps, "frames": sizes.count,
                                 "idr_phases": keyPhases, "idr_bytes": keySizes,
                                 "avc_bytes": sizes.reduce(0, +),
                                 "mae": rounded(Double(errors.absolute) / total), "worst_frame_mae": rounded(worst),
                                 "psnr": rounded(10 * log10(255 * 255 * total / Double(errors.squared)))]
        FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: row, options: .sortedKeys))
        print()
    }
}
#endif
