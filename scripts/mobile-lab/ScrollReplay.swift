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
        let dictionary: Bool?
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
        let negotiated = fixture.dictionary ?? false
        let decoder = PCDecoder(dictionary: negotiated)
        guard !fixture.base.isEmpty, fixture.scroll.count == (negotiated ? 18 : 16),
              fixture.pixels.count == fixture.scroll.count + 1,
              fixture.pixels[0] == fixture.pixels[16] else { throw Failure.invalid }
        if negotiated {
            // The next two offsets were seen on the outward leg. The last
            // image differs by one pixel outside the pane.
            guard fixture.pixels[1] == fixture.pixels[17], fixture.pixels[2] != fixture.pixels[18]
            else { throw Failure.invalid }
            let plain = PCDecoder()
            for fragment in fixture.base { _ = try plain.decode(.tiles, fragment) }
            var refused = false
            for update in fixture.scroll {
                do { _ = try plain.decode(.tiles, update) }
                catch PCDecoder.Failure.tile { refused = true; break }
            }
            guard refused else { throw Failure.mismatch(1, "missing dictionary negotiation") }
        }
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

    private struct Repeated: Decodable {
        let size: [Int]
        let groups: [[Data]]
        let pixels: [String]
    }

    private static func verifyRepeated(_ input: Repeated) throws {
        guard input.groups.count == 26, input.pixels.count == 2,
              input.pixels.first != input.pixels.last else { throw Failure.invalid }
        let decoder = PCDecoder()
        var first: PCFrame?
        for (i, packets) in input.groups.enumerated() {
            try autoreleasepool {
                guard ProcessInfo.processInfo.thermalState.rawValue < 2 else { throw Failure.thermal }
                let tick = i - 1
                if (0..<24).contains(tick), !tick.isMultiple(of: 3) {
                    guard packets.isEmpty else { throw Failure.mismatch(i, "idle") }
                    return
                }
                for packet in packets.dropLast() {
                    guard try decoder.decode(.tiles, packet) == nil else { throw Failure.invalid }
                }
                guard let packet = packets.last, let frame = try decoder.decode(.tiles, packet),
                      frame.includesPixels == (i == 0 || i == 25),
                      try digest(frame.image, size: input.size) == input.pixels[i == 25 ? 1 : 0]
                else { throw Failure.mismatch(i, "pixels") }
                if i == 0 {
                    guard !frame.visible else { throw Failure.mismatch(i, "hidden pointer") }
                    first = frame
                } else {
                    let pointer = min(tick / 3, 7)
                    guard let first, frame.visible, frame.x == 32 + pointer, frame.y == 7,
                          frame.sequence == first.sequence &+ UInt32(i == 25 ? 9 : pointer + 1)
                    else { throw Failure.mismatch(i, "cursor") }
                }
            }
        }
        guard let first, try digest(first.image, size: input.size) == input.pixels[0]
        else { throw Failure.mismatch(0, "retained") }
    }

    private struct PageStep: Decodable {
        let packets: [Data]
        let pixels: String?
    }

    /// Feed the original Windows encoder fragments to the production decoder.
    /// Each segment starts with a preview and a verified complete document.
    private static func verifyPages(_ steps: [PageStep]) throws {
        guard steps.count == 92, steps.dropFirst().allSatisfy({ $0.pixels != nil }),
              let base = steps[1].pixels,
              let final = steps.last?.pixels, final != base else { throw Failure.invalid }
        let decoder = PCDecoder(dictionary: true)
        var initial: CGImage?, previous: (CGImage, String)?
        for (index, step) in steps.enumerated() {
            try autoreleasepool {
                guard ProcessInfo.processInfo.thermalState.rawValue < 2 else { throw Failure.thermal }
                var frame: PCFrame?
                for packet in step.packets {
                    guard frame == nil, let byte = packet.first, let kind = OfficeWire.Kind(rawValue: byte),
                          kind != .json, packet.count > 1, packet.count - 1 <= OfficeWire.mediaLimit
                    else { throw Failure.invalid }
                    frame = try decoder.decode(kind, packet.dropFirst())
                }
                guard let frame, Int(frame.sequence) == index + 1, frame.includesPixels,
                      (frame.image.width, frame.image.height) == (1920, 1080)
                else { throw Failure.mismatch(index, "incomplete page") }
                if let (image, pixels) = previous, try digest(image, size: [1920, 1080]) != pixels {
                    throw Failure.mismatch(index - 1, "mutated page")
                }
                if let pixels = step.pixels {
                    guard try digest(frame.image, size: [1920, 1080]) == pixels else {
                        throw Failure.mismatch(index, "document pixels")
                    }
                    previous = (frame.image, pixels)
                    if index == 1 { initial = frame.image }
                } else { previous = nil }
            }
        }
        guard let initial, try digest(initial, size: [1920, 1080]) == base else {
            throw Failure.mismatch(1, "retained document")
        }
    }

    static func main() {
        do {
            let args = CommandLine.arguments
            guard args.count == 2 || (args.count == 3 && ["--repeat", "--pages"].contains(args[2]))
            else { throw Failure.invalid }
            let input = try Data(contentsOf: URL(fileURLWithPath: args[1]))
            if args.count == 3 && args[2] == "--pages" {
                try verifyPages(JSONDecoder().decode([PageStep].self, from: input))
            }
            else if args.count == 3 { try verifyRepeated(JSONDecoder().decode(Repeated.self, from: input)) }
            else { try verify(JSONDecoder().decode(Fixture.self, from: input)) }
        } catch {
            fputs("Desktop replay failed: \(error)\n", stderr)
            exit(1)
        }
    }
}
#endif
