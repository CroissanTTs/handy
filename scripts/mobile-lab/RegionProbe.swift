// This test-only companion is compiled in the same private file as PCDesktop.
// Only this offline test opts into regional decoding. The ordinary decoder
// must still refuse every regional packet. No communication with a live peer.
private let screen = CGRect(x: 0, y: 0, width: 1920, height: 1080)
private let advertised = CGRect(x: 832, y: 320, width: 704, height: 448)
private let material = CGRect(x: 853, y: 360, width: 640, height: 360)

private func bitmap(_ image: CGImage) throws -> CGContext {
    let flags = CGImageAlphaInfo.noneSkipLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue
    guard image.width == 1920, image.height == 1080,
          let context = CGContext(data: nil, width: 1920, height: 1080, bitsPerComponent: 8,
                                  bytesPerRow: 1920 * 4, space: CGColorSpaceCreateDeviceRGB(),
                                  bitmapInfo: flags) else { throw PCDecoder.Failure.image }
    context.setBlendMode(.copy)
    context.interpolationQuality = .none
    context.draw(image, in: screen)
    return context
}

private func overlay(_ base: CGImage, _ patch: CGImage, _ area: CGRect) throws -> CGImage {
    let context = try bitmap(base)
    let source = area.offsetBy(dx: -advertised.minX, dy: -advertised.minY)
    guard let piece = patch.cropping(to: source) else { throw PCDecoder.Failure.image }
    context.draw(piece, in: CGRect(x: area.minX, y: screen.height - area.maxY,
                                   width: area.width, height: area.height))
    guard let result = context.makeImage() else { throw PCDecoder.Failure.image }
    return result
}

// Top-left coordinates. Right and bottom are exclusive. Count a pixel once
// even if all three channels differ. The fourth byte is not an RGB channel.
private func mismatch(_ image: CGImage, _ rgb: Data, ignoring area: CGRect = .zero) throws -> Int {
    let context = try bitmap(image)
    guard let actual = context.data?.assumingMemoryBound(to: UInt8.self),
          rgb.count == 1920 * 1080 * 3 else { throw PCDecoder.Failure.image }
    let rows = Int(area.minY)..<Int(area.maxY), cols = Int(area.minX)..<Int(area.maxX)
    return withExtendedLifetime(context) {
        rgb.withUnsafeBytes { (bytes: UnsafeRawBufferPointer) in
            let expected = bytes.bindMemory(to: UInt8.self)
            var count = 0
            for y in 0..<1080 {
                let masked = rows.contains(y)
                for x in 0..<1920 where !masked || !cols.contains(x) {
                    let o = y * 1920 + x, i = o * 4, j = o * 3
                    if actual[i] != expected[j] || actual[i+1] != expected[j+1] || actual[i+2] != expected[j+2] {
                        count += 1
                    }
                }
            }
            return count
        }
    }
}

private extension PCDecoder {
    var completeImage: CGImage? { pending == nil ? snapshot : nil }

    func fixturePatch(_ kind: OfficeWire.Kind, _ packet: Data, index: Int) throws -> CGImage {
        let avc = kind == .h264
        var body = Body(bytes: packet)
        guard avc == (index < 8), snapshot != nil, pending == nil,
              try body.number(1) == (avc ? 3 : 2),
              try body.number(1) == (index == 0 || !avc ? 3 : 2) else { throw Failure.header }
        _ = try body.number(4) // The original sequence is validated by decode below.
        guard try body.number() == 1920, try body.number() == 1080,
              try body.number() == 960, try body.number() == 540, try body.number(1) == 1 else {
            throw Failure.header
        }
        let rect = try CGRect(x: body.number(), y: body.number(), width: body.number(), height: body.number())
        guard rect == advertised, try body.number(4) == packet.count - 27 else { throw Failure.header }

        // Replay the *original* header and payload, then independently take
        // the displayed rectangle for the counterfactual exact-boundary test.
        guard let frame = try decode(kind, packet), cache.isEmpty, bases.isEmpty,
              frame.image.width == 1920, frame.image.height == 1080, frame.includesPixels,
              let patch = frame.image.cropping(to: rect),
              patch.width == 704, patch.height == 448 else { throw Failure.image }
        return patch
    }
}

@main
private enum RegionProbe {
    // Independent expected rectangles for the two moves, two one-pixel
    // edits, the shortened last row and the final half-screen crossover.
    static func moving(_ scenario: String) throws -> [String: Any] {
        let fallback = scenario == "fallback"
        guard fallback || scenario == "moving" else { throw PCDecoder.Failure.header }
        let edge = CGRect(x: 640, y: 320, width: 1280, height: 760)
        let areas = [advertised, advertised, CGRect(x: 832, y: 320, width: 768, height: 448),
                     CGRect(x: 768, y: 320, width: 832, height: 448),
                     CGRect(x: 768, y: 320, width: 1152, height: 760), edge, edge, edge, edge]
        var input = Body(bytes: FileHandle.standardInput.readDataToEndOfFile())
        let base = try input.take(1920 * 1080 * 3)
        let final = try input.take(1920 * 1080 * 3)
        let decoder = PCDecoder(dictionary: true, regions: true)
        var pictures = 0, repairs = 0, rejected = 0, full = 0, baseErrors = -1
        var outside = [Int](), inside = [Int]()
        while !input.bytes.isEmpty {
            let header = try OfficeWire.header(input.take(OfficeWire.headerLength))
            let payload = try input.take(header.payloadBytes)
            let kind = header.kind
            if pictures == 0 && kind != .h264 {
                _ = try decoder.decode(kind, payload)
                continue
            }
            if pictures == areas.count {
                guard kind == .tiles else { throw PCDecoder.Failure.sequence }
                repairs += 1
                _ = try decoder.decode(kind, payload)
                continue
            }
            if pictures == 0 {
                guard let initial = decoder.completeImage else { throw PCDecoder.Failure.header }
                baseErrors = try mismatch(initial, base)
            }
            let avc = pictures < 8
            let regional = !fallback || pictures < 6
            var fields = Body(bytes: payload)
            guard kind == (avc ? .h264 : .visual),
                  try fields.number(1) == (regional ? (avc ? 3 : 2) : 1),
                  try fields.number(1) == (pictures == 0 || !avc ? 3 : 2) else { throw PCDecoder.Failure.header }
            let area = areas[pictures]
            if regional {
                _ = try fields.take(13)
                let actual = try CGRect(x: fields.number(), y: fields.number(),
                                        width: fields.number(), height: fields.number())
                guard actual == area else { throw PCDecoder.Failure.header }
                do {
                    _ = try PCDecoder(dictionary: true).decode(kind, payload)
                    throw PCDecoder.Failure.unsupported
                } catch PCDecoder.Failure.header { rejected += 1 }
            }
            guard let frame = try decoder.decode(kind, payload), frame.includesPixels,
                  frame.image.width == 1920, frame.image.height == 1080 else { throw PCDecoder.Failure.image }
            if regional {
                let wrong = try mismatch(frame.image, base, ignoring: area)
                outside.append(wrong)
                inside.append(try mismatch(frame.image, base) - wrong)
            } else { full += 1 }
            pictures += 1
        }
        guard pictures == areas.count, let last = decoder.completeImage else { throw PCDecoder.Failure.sequence }
        return ["base_errors": baseErrors, "repaired_errors": try mismatch(last, final),
                "regional": outside.count, "standard_rejected": rejected, "full_after_motion": full,
                "outside": outside, "changed_inside": inside, "repair_packets": repairs]
    }

    static func replay() throws -> [String: Any] {
        if CommandLine.arguments.count == 2 { return try moving(CommandLine.arguments[1]) }
        var input = Body(bytes: FileHandle.standardInput.readDataToEndOfFile())
        let base = try input.take(1920 * 1080 * 3)
        let final = try input.take(1920 * 1080 * 3)
        let decoder = PCDecoder(dictionary: true, regions: true)
        var reference: CGImage?
        var baseErrors = -1, rejected = 0, repairs = 0
        var rows = [[Int]]()
        var changedInside = [Int]()
        while !input.bytes.isEmpty {
            let header = try OfficeWire.header(input.take(OfficeWire.headerLength))
            let body = try input.take(header.payloadBytes)
            if body.first == 1 {
                if !rows.isEmpty {
                    guard rows.count == 9, header.kind == .tiles else { throw PCDecoder.Failure.sequence }
                    repairs += 1
                }
                _ = try decoder.decode(header.kind, body)
                continue
            }
            guard rows.count < 9, header.kind == (rows.count < 8 ? .h264 : .visual),
                  let before = decoder.completeImage else { throw PCDecoder.Failure.header }
            if rows.isEmpty {
                baseErrors = try mismatch(before, base)
                guard baseErrors == 0 else { throw PCDecoder.Failure.image }
                reference = before
            }
            do {
                _ = try PCDecoder(dictionary: true).decode(header.kind, body)
                throw PCDecoder.Failure.unsupported
            } catch PCDecoder.Failure.header {
                rejected += 1
            }
            let patch = try decoder.fixturePatch(header.kind, body, index: rows.count)
            guard let previous = reference, let current = decoder.completeImage else { throw PCDecoder.Failure.image }
            // Only the offline source knows this clip. Never infer it from decoded RGB.
            let precise = try overlay(previous, patch, material)
            reference = precise
            let outside = try mismatch(current, base, ignoring: material)
            let inside = try mismatch(current, base) - outside
            let trimmed = try mismatch(precise, base, ignoring: material)
            guard try mismatch(precise, base) - trimmed == inside else { throw PCDecoder.Failure.image }
            changedInside.append(inside)
            rows.append(try [outside, mismatch(current, base, ignoring: advertised), trimmed])
        }
        guard rows.count == 9, repairs > 0, let last = decoder.completeImage else {
            throw PCDecoder.Failure.sequence
        }
        return ["base_errors": baseErrors, "standard_rejected": rejected,
                "changed_inside": changedInside,
                "H3": Array(rows.prefix(8)), "V2": rows[8], "repair_packets": repairs,
                "repaired_errors": try mismatch(last, final)]
    }

    static func main() {
        do {
            let row = try replay()
            FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: row))
        } catch {
            FileHandle.standardError.write(Data("Region fixture failed: \(error)\n".utf8))
            exit(1)
        }
    }
}
