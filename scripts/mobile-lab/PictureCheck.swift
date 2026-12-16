#if os(macOS)
import CoreGraphics
import CryptoKit
import Foundation

// Compile only with Pictures.swift. Replace the lab clock and the return-value
// container. The actual scene generator and its pixel writes are unchanged.
struct HostPicture {
    let image: CGImage
    let cursor: CGPoint?
}

enum LabError: Error { case invalid }

@MainActor
private var timestamp: Double = 0
@MainActor
func labClock() -> Double { timestamp }

@main
private struct PictureCheck {
    struct Frame: Decodable {
        let scene, name: String
        let tick, hz: Int
    }
    struct Fixture: Decodable { let frames: [Frame] }

    private static func hash(_ image: CGImage) throws -> String {
        guard image.width == 1920, image.height == 1080, image.bitsPerPixel == 32,
              image.bytesPerRow == image.width * 4, image.alphaInfo == .noneSkipFirst,
              image.bitmapInfo.contains(.byteOrder32Little),
              let data = image.dataProvider?.data, CFDataGetLength(data) == 1920 * 1080 * 4,
              let pixels = CFDataGetBytePtr(data) else { throw LabError.invalid }
        return withExtendedLifetime(data) {
            var rgb = [UInt8](repeating: 0, count: image.width * 3)
            var sha = SHA256()
            for y in 0..<image.height {
                let row = pixels.advanced(by: image.bytesPerRow * y)
                for x in 0..<image.width {
                    rgb[3*x] = row[4*x+2]
                    rgb[3*x+1] = row[4*x+1]
                    rgb[3*x+2] = row[4*x]
                }
                rgb.withUnsafeBytes { sha.update(bufferPointer: $0) }
            }
            return sha.finalize().map { String(format: "%02x", $0) }.joined()
        }
    }

    @MainActor
    static func main() throws {
        guard CommandLine.arguments.count == 3 else { throw LabError.invalid }
        let folder = URL(fileURLWithPath: CommandLine.arguments[1])
        let file = URL(fileURLWithPath: CommandLine.arguments[2])
        let fixture = try JSONDecoder().decode(Fixture.self, from: Data(contentsOf: file))
        var results: [String: String] = [:]
        for (scene, frames) in Dictionary(grouping: fixture.frames, by: { $0.scene }) {
            let pictures = try Pictures(folder, scene)
            timestamp = 0
            _ = try pictures.capture()
            for frame in frames.sorted(by: { $0.tick < $1.tick }) {
                guard frame.hz == pictures.sourceHz, (0..<1200).contains(frame.tick),
                      results[frame.name] == nil else { throw LabError.invalid }
                // Sample inside the requested phase, away from floating-point boundaries.
                timestamp = (Double(frame.tick) + 0.25) / Double(frame.hz)
                let picture = try pictures.capture()
                guard picture.cursor == nil else { throw LabError.invalid }
                results[frame.name] = try hash(picture.image)
            }
        }
        FileHandle.standardOutput.write(try JSONEncoder().encode(results))
    }
}
#endif
