#if os(macOS)
import CoreGraphics
import CryptoKit
import Foundation

/// Only the private, generated fixtures in scroll_replay.py use this entry point.
@main
private enum ScrollReplay {
    struct Fixture: Decodable {
        let size: [Int]
        let base, scroll: [Data]
        let pixels: [String]
    }

    enum Failure: Error { case invalid, mismatch(Int, String), thermal }

    /// Match the Python RGB bytes. Ignore the unused channel and row padding.
    private static func digest(_ image: CGImage, size: [Int]) throws -> String {
        let w = image.width, h = image.height, pitch = image.bytesPerRow
        guard [w, h] == size, image.bitsPerPixel == 32, image.alphaInfo == .noneSkipLast,
              image.bitmapInfo.contains(.byteOrder32Big), pitch >= w * 4,
              let data = image.dataProvider?.data, CFDataGetLength(data) >= pitch * h,
              let raw = CFDataGetBytePtr(data) else { throw Failure.invalid }
        defer { withExtendedLifetime(data) {} }
        var pixels = Data(count: w * h * 3)
        pixels.withUnsafeMutableBytes { buffer in
            let rgb = buffer.bindMemory(to: UInt8.self)
            for y in 0..<h {
                let row = raw + y * pitch
                for x in 0..<w {
                    let to = (y * w + x) * 3
                    rgb[to] = row[x * 4]
                    rgb[to + 1] = row[x * 4 + 1]
                    rgb[to + 2] = row[x * 4 + 2]
                }
            }
        }
        return SHA256.hash(data: pixels).map { String(format: "%02x", $0) }.joined()
    }

    private static func verify(_ fixture: Fixture) throws {
        let decoder = PCDecoder()
        guard !fixture.base.isEmpty, fixture.scroll.count == 16, fixture.pixels.count == 17,
              fixture.pixels.first == fixture.pixels.last else { throw Failure.invalid }
        for fragment in fixture.base.dropLast() {
            guard try decoder.decode(.tiles, fragment) == nil else { throw Failure.invalid }
        }
        guard let packet = fixture.base.last, let first = try decoder.decode(.tiles, packet),
              first.sequence == 0, try digest(first.image, size: fixture.size) == fixture.pixels[0]
        else { throw Failure.mismatch(0, "base") }
        var visible = first
        for (index, update) in fixture.scroll.enumerated() {
            try autoreleasepool {
                guard ProcessInfo.processInfo.thermalState.rawValue < 2 else { throw Failure.thermal }
                guard let frame = try decoder.decode(.tiles, update), Int(frame.sequence) == index + 1,
                      decoder.retainedScrollBytes == fixture.size[0] * fixture.size[1] * 4
                else { throw Failure.mismatch(index + 1, "COPY") }
                guard try digest(frame.image, size: fixture.size) == fixture.pixels[index + 1]
                else { throw Failure.mismatch(index + 1, "current") }
                guard try digest(visible.image, size: fixture.size) == fixture.pixels[index]
                else { throw Failure.mismatch(index, "retained") }
                visible = frame
            }
        }
        guard try digest(first.image, size: fixture.size) == fixture.pixels[0]
        else { throw Failure.mismatch(0, "oldest") }
    }

    static func main() {
        do {
            guard CommandLine.arguments.count == 2 else { throw Failure.invalid }
            let input = try Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))
            try verify(JSONDecoder().decode(Fixture.self, from: input))
        } catch {
            fputs("Scroll replay failed: \(error)\n", stderr)
            exit(1)
        }
    }
}
#endif
