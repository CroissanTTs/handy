#if os(macOS)
import Foundation
import ImageIO
import UniformTypeIdentifiers

public struct HostPicture: Sendable {
    public let image: CGImage
    public let cursor: CGPoint?
    public init(image: CGImage, cursor: CGPoint?) {
        self.image = image
        self.cursor = cursor
    }
}

private extension Data {
    mutating func put<T: FixedWidthInteger>(_ value: T) {
        Swift.withUnsafeBytes(of: value.bigEndian) { append(contentsOf: $0) }
    }
}

/// One encoder per approved display connection. Its two bitmaps and cache never cross sessions.
/// Only call again after the viewer has acknowledged the preceding non-nil result.
actor MacFrameEncoder {
    struct Encoded: Sendable {
        let wire: Data
        let patches: Int
        let references: Int
        var cursorOnly: Bool { wire.count == 24 }
    }

    private struct Cursor: Equatable {
        var x: UInt16 = 0, y: UInt16 = 0
        var visible = false
        init(_ picture: HostPicture) {
            if let p = picture.cursor, p.x >= 0, p.y >= 0,
               p.x < CGFloat(picture.image.width), p.y < CGFloat(picture.image.height) {
                x = UInt16(p.x)
                y = UInt16(p.y)
                visible = true
            }
        }
    }

    private struct Region {
        let x, y, width, height: Int
    }

    /// Normalize stride, pixel format and color space before comparing captures. The bitmap's
    /// first row is the top of the desktop, matching the wire coordinates.
    private struct Bitmap {
        let context: CGContext
        var width: Int { context.width }
        var height: Int { context.height }

        init(width: Int, height: Int) throws {
            guard let space = CGColorSpace(name: CGColorSpace.sRGB),
                  let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                    bytesPerRow: width * 4, space: space,
                    bitmapInfo: CGBitmapInfo.byteOrder32Little.rawValue | CGImageAlphaInfo.premultipliedFirst.rawValue),
                  context.data != nil else { throw PCDecoder.Failure.image }
            context.interpolationQuality = .none
            self.context = context
        }

        func draw(_ image: CGImage) {
            let rect = CGRect(x: 0, y: 0, width: width, height: height)
            switch image.alphaInfo {
            case .none, .noneSkipLast, .noneSkipFirst:
                context.setBlendMode(.copy)
            default:
                context.setBlendMode(.normal)
                context.setFillColor(gray: 0, alpha: 1)
                context.fill(rect)
            }
            context.draw(image, in: rect)
        }

        // Stop before PNG compression if too many blocks changed. A full V resets the cache.
        func changes(from base: Bitmap) -> [Region]? {
            // A context may detach its storage on a draw after makeImage(). Borrow only
            // during comparison, never retain the pointer across draws.
            let bytes = context.data!, old = base.context.data!
            var changes: [Region] = []
            var area = 0
            let row = width * 4
            for y in stride(from: 0, to: height, by: 64) {
                let h = min(64, height - y)
                if memcmp(bytes + y * row, old + y * row, row * h) == 0 { continue }
                for x in stride(from: 0, to: width, by: 64) {
                    let w = min(64, width - x)
                    for line in y..<(y + h) {
                        let offset = line * row + x * 4
                        if memcmp(bytes + offset, old + offset, w * 4) == 0 { continue }
                        area += w * h
                        guard changes.count < 64, area <= width * height / 4 else { return nil }
                        changes.append(Region(x: x, y: y, width: w, height: h))
                        break
                    }
                }
            }
            return changes
        }

        func tile(_ p: Region) -> Tile {
            let bytes = context.data!
            let row = p.width * 4
            var data = Data(count: row * p.height)
            data.withUnsafeMutableBytes { target in
                for line in 0..<p.height {
                    let source = bytes + ((p.y + line) * width + p.x) * 4
                    memcpy(target.baseAddress! + line * row, source, row)
                }
            }
            return Tile(width: p.width, height: p.height, data: data)
        }
    }

    private struct Tile: Hashable {
        let width, height: Int
        let data: Data

        func png() throws -> Data {
            guard let provider = CGDataProvider(data: data as CFData),
                  let space = CGColorSpace(name: CGColorSpace.sRGB),
                  let image = CGImage(width: width, height: height, bitsPerComponent: 8, bitsPerPixel: 32,
                    bytesPerRow: width * 4, space: space,
                    bitmapInfo: [.byteOrder32Little, CGBitmapInfo(rawValue: CGImageAlphaInfo.noneSkipFirst.rawValue)],
                    provider: provider, decode: nil, shouldInterpolate: false, intent: .defaultIntent)
            else { throw PCDecoder.Failure.image }
            return try compress(image, as: .png)
        }
    }

    /// A hit requires matching dimensions and all pixels. Reuse an ID only after overwriting
    /// that slot on the wire. The viewer processes patches in the same order.
    private struct Cache {
        var ids: [Tile: UInt32] = [:]
        var slots: [Tile] = []
        var next = 0

        mutating func resolve(_ tile: Tile) throws -> (UInt32, Data) {
            if let id = ids[tile] { return (id, Data()) }
            let png = try tile.png()
            let id = UInt32(next + 1)
            if slots.count < 256 {
                slots.append(tile)
            } else {
                ids[slots[next]] = nil
                slots[next] = tile
            }
            ids[tile] = id
            next = (next + 1) % 256
            return (id, png)
        }
    }

    private var previous: Bitmap?
    private var scratch: Bitmap?
    private var cursor: Cursor?
    private var cache = Cache()
    private var patchBudget = 0

    private static func compress(_ image: CGImage, as type: UTType, quality: Double? = nil) throws -> Data {
        let data = NSMutableData()
        guard let destination = CGImageDestinationCreateWithData(data, type.identifier as CFString, 1, nil)
        else { throw PCDecoder.Failure.image }
        let options = quality.map { [kCGImageDestinationLossyCompressionQuality: $0] as CFDictionary }
        CGImageDestinationAddImage(destination, image, options)
        guard CGImageDestinationFinalize(destination) else { throw PCDecoder.Failure.image }
        return data as Data
    }

    func encode(_ picture: HostPicture, sequence: UInt32) throws -> Encoded? {
        try Task.checkCancellation()
        let w = picture.image.width, h = picture.image.height
        guard (1...4096).contains(w), (1...4096).contains(h), w * h <= 8_847_360
        else { throw PCDecoder.Failure.header }
        if previous?.width != w || previous?.height != h {
            previous = nil
            scratch = nil
            cache = Cache()
        }
        let bitmap = try scratch ?? Bitmap(width: w, height: h)
        bitmap.draw(picture.image)
        let point = Cursor(picture)

        func packet(_ kind: OfficeWire.Kind, body: Data, patches: Int = 0, references: Int = 0) -> Encoded {
            var wire = Data(capacity: 24 + body.count)
            wire.put(UInt32(20 + body.count))
            wire.append(contentsOf: [kind.rawValue, 1, kind == .visual ? 3 : 2])
            wire.put(sequence)
            wire.put(UInt16(w))
            wire.put(UInt16(h))
            wire.put(point.x)
            wire.put(point.y)
            wire.append(point.visible ? 1 : 0)
            // F has zero copies and a 16-bit patch count. V has a 32-bit JPEG length.
            wire.put(UInt32(kind == .visual ? body.count : patches))
            wire.append(body)
            scratch = previous
            previous = bitmap
            cursor = point
            return Encoded(wire: wire, patches: patches, references: references)
        }

        if let previous, let regions = bitmap.changes(from: previous) {
            if regions.isEmpty {
                scratch = bitmap
                guard point != cursor else { return nil }
                return packet(.tiles, body: Data())
            }
            var draft = cache
            var body = Data()
            var references = 0
            for p in regions {
                try Task.checkCancellation()
                let (id, png) = try draft.resolve(bitmap.tile(p))
                body.put(UInt16(p.x))
                body.put(UInt16(p.y))
                body.put(UInt16(p.width))
                body.put(UInt16(p.height))
                body.put(id)
                body.put(UInt32(png.count))
                body.append(png)
                if png.isEmpty { references += 1 }
                if body.count > patchBudget { break }
            }
            if body.count <= patchBudget {
                cache = draft
                return packet(.tiles, body: body, patches: regions.count, references: references)
            }
        }

        guard let image = bitmap.context.makeImage() else { throw PCDecoder.Failure.image }
        for quality in [0.7, 0.45, 0.25] {
            try Task.checkCancellation()
            let jpeg = try Self.compress(image, as: .jpeg, quality: quality)
            guard jpeg.count + 19 <= 1_048_576 else { continue }
            cache = Cache()
            // Allow a single high-entropy tile even on a plain desktop. Bound larger updates
            // by the last full frame and an absolute limit to avoid long bursts on slow links.
            patchBudget = min(128 * 1024, max(16 * 1024, jpeg.count))
            return packet(.visual, body: jpeg)
        }
        throw PCDecoder.Failure.image
    }
}
#endif
