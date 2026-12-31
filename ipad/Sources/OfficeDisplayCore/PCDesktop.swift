import Accelerate
import Foundation
import ImageIO
import UniformTypeIdentifiers

public struct PCFrame {
    public let sequence: UInt32
    public let image: CGImage
    public let x, y: Int
    public let visible: Bool
    /// True when any fragment replaced pixels, including a tile-cache reference.
    public internal(set) var includesPixels = true
    /// Full, independently presentable output of the video decoder (not a canvas patch).
    public internal(set) var isVideoPicture = false
}

private struct Body {
    private let packet: Data
    private var position: Data.Index

    init(bytes: Data) {
        packet = bytes
        // Framing can pass a slice with a nonzero startIndex.
        position = bytes.startIndex
    }

    var remaining: Int { packet.endIndex - position }
    var bytes: Data { packet[position...] }

    mutating func take(_ count: Int) throws -> Data {
        guard count <= remaining else { throw PCDecoder.Failure.truncated }
        let start = position
        position += count
        return packet[start..<position]
    }

    mutating func number(_ count: Int = 2) throws -> Int {
        // Each tile has seven small big-endian fields. Only slice actual
        // binary payloads, never the individual coordinates and lengths.
        guard count <= remaining else { throw PCDecoder.Failure.truncated }
        let end = position + count
        var value = 0
        for index in position..<end { value = (value << 8) | Int(packet[index]) }
        position = end
        return value
    }

    mutating func image(_ format: UTType, length: Int, width: Int, height: Int) throws -> CGImage {
        let data = try take(length)
        guard let source = CGImageSourceCreateWithData(data as CFData, nil),
              CGImageSourceGetType(source) as String? == format.identifier,
              CGImageSourceGetCount(source) == 1,
              let metadata = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
              metadata[kCGImagePropertyPixelWidth] as? Int == width,
              metadata[kCGImagePropertyPixelHeight] as? Int == height,
              let image = CGImageSourceCreateImageAtIndex(source, 0,
                [kCGImageSourceShouldCacheImmediately: true] as CFDictionary),
              CGImageSourceGetStatusAtIndex(source, 0) == .statusComplete,
              image.width == width, image.height == height else { throw PCDecoder.Failure.image }
        return image
    }
}

/// One decoder per serial session. Discard it on any protocol failure.
public final class PCDecoder {
    public enum Failure: Error { case truncated, header, sequence, image, tile, video, unsupported }
    private var canvas: CGContext?
    var retainedCanvasBytes: Int { canvas.map { $0.bytesPerRow * $0.height } ?? 0 }
    private var scrollCanvas: CGContext?
    var retainedScrollBytes: Int { scrollCanvas.map { $0.bytesPerRow * $0.height } ?? 0 }
    private func discardScrollCanvas() { scrollCanvas = nil }

    // Never flush the pool on the per-frame reset path. Only the spare COPY
    // canvas and unused display buffers can be rebuilt without a new IDR.
    func releaseUnusedSurfaces() {
        discardScrollCanvas()
        video?.releaseUnusedSurfaces()
    }
    private var snapshot: CGImage?
    private(set) var video: PCVideoDecoder?
    public var hardwareVideo: Bool? { video?.hardware }
    private enum Tile {
        case png(CGImage)
        // Keep a single representation for both drawing and zlib dictionaries.
        case rgb(width: Int, height: Int, bytes: Data)
    }
    private var cache = [Int: Tile]()
    private let dictionary: Bool
    private var regionBasis: PCRegionBasis?
    private var regionalVideo = false
    private var pending: UInt32?
    private var last: UInt32?
    private var changed = false

    struct DeferredVideo {
        let sequence: UInt32
        let width, height, x, y: Int
        let visible: Bool
        let surface: PCVideoDecoder.Surface
    }

    private(set) var deferredVideo: DeferredVideo?

    func discardDeferredVideo() { deferredVideo = nil }

    func takeVideo() throws -> PCFrame? {
        guard let picture = deferredVideo else { return nil }
        deferredVideo = nil
        guard let video else { throw Failure.video }
        let image = try video.image(from: picture.surface)
        snapshot = image
        return PCFrame(sequence: picture.sequence, image: image, x: picture.x, y: picture.y,
                       visible: picture.visible, isVideoPicture: true)
    }

    public convenience init() { self.init(dictionary: false) }

    // No public or ordinary PC session opts in. The interoperability lab
    // requires explicit regional support as well as the RGB tile dictionary.
    init(dictionary: Bool, regions: Bool = false) {
        self.dictionary = dictionary
        if regions && dictionary { regionBasis = PCRegionBasis() }
    }

    private func decodeVideo(_ unit: AVCAccessUnit, reset: Bool, width: Int, height: Int) throws -> CGImage {
        if reset || unit.sps != nil {
            guard reset || video != nil else { throw Failure.video }
            // Keep the hardware session for identical in-stream keyframes. Only
            // a self-contained picture can be retried after a failed warm decode.
            if let video, video.acceptsRestart(unit, width: width, height: height),
               let image = try? video.decode(unit, width: width, height: height) { return image }
            video = nil
            video = try PCVideoDecoder(unit: unit, width: width, height: height)
        }
        guard let video else { throw Failure.video }
        return try video.decode(unit, width: width, height: height)
    }

    private func makeCanvas(width: Int, height: Int) -> CGContext? {
        // Dictionary patches carry top-down sRGB. The destination must use
        // the same primaries and transfer curve for direct channel expansion.
        guard let space = dictionary ? CGColorSpace(name: CGColorSpace.sRGB) : CGColorSpaceCreateDeviceRGB()
        else { return nil }
        let surface = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                                bytesPerRow: width * 4, space: space,
                                bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue)
        surface?.setBlendMode(.copy)
        surface?.interpolationQuality = .none
        return surface
    }

    /// A tall scroll would otherwise detach the whole published image, then
    /// overwrite the moved part. Build each row once from the prior bitmap.
    /// Both source and destination rectangles have already been checked.
    private func scrolled(_ source: CGContext, from sy: Int, to dy: Int, rows: Int,
                          x: Int, columns: Int) -> CGContext? {
        let width = source.width, height = source.height, pitch = source.bytesPerRow
        guard rows > height / 2, sy != dy, width * height <= 1920 * 1080,
              pitch == width * 4, source.bitsPerPixel == 32, let src = source.data,
              let target = scrollCanvas ?? makeCanvas(width: width, height: height),
              target !== source, target.width == width, target.height == height,
              target.bytesPerRow == pitch, target.bitsPerPixel == 32 else { return nil }
        // An older CGImage may still be on screen. Trigger Quartz copy-on-write
        // before looking up the destination pointer. Every byte is replaced.
        target.clear(CGRect(x: 0, y: 0, width: 1, height: 1))
        guard let dst = target.data else { return nil }
        if dy > 0 { memcpy(dst, src, dy * pitch) }
        if columns == width {
            memcpy(dst + dy * pitch, src + sy * pitch, rows * pitch)
        } else {
            let left = x * 4, right = (x + columns) * 4
            for row in 0..<rows {
                let to = (dy + row) * pitch, from = (sy + row) * pitch
                if left > 0 { memcpy(dst + to, src + to, left) }
                memcpy(dst + to + left, src + from + left, right - left)
                if right < pitch { memcpy(dst + to + right, src + to + right, pitch - right) }
            }
        }
        let end = (dy + rows) * pitch
        if end < height * pitch { memcpy(dst + end, src + end, height * pitch - end) }
        scrollCanvas = source
        return target
    }

    /// Coordinates are validated by the caller. Our bitmap stores top-left
    /// rows, so an overlapping downward move must start at its bottom edge.
    private func copyPixels(_ canvas: CGContext, sx: Int, sy: Int, dx: Int, dy: Int,
                            width w: Int, height h: Int) throws {
        guard sx != dx || sy != dy else { return }
        // Force Quartz to detach any snapshot held by the desktop view before
        // accessing writable bytes. This destination corner is outside the
        // source and will be overwritten, even when the move is only one pixel.
        let x = dx > sx ? dx + w - 1 : dx
        let y = dy > sy ? dy + h - 1 : dy
        canvas.clear(CGRect(x: x, y: canvas.height - y - 1, width: 1, height: 1))
        let pitch = canvas.bytesPerRow
        guard canvas.bitsPerPixel == 32, pitch >= canvas.width * 4, let bytes = canvas.data
        else { throw Failure.image }
        let from = bytes + sy * pitch + sx * 4, to = bytes + dy * pitch + dx * 4
        if w * 4 == pitch {
            memmove(to, from, pitch * h)
        } else {
            for i in 0..<h {
                let offset = (dy > sy ? h - i - 1 : i) * pitch
                memmove(to + offset, from + offset, w * 4)
            }
        }
    }

    private func compressed(_ body: inout Body, size: Int, source: Int, width: Int, height: Int) throws -> Tile {
        guard dictionary, (1...PCTileCodec.independent).contains(source) else { throw Failure.tile }
        let basis: Data?
        if source == PCTileCodec.independent { basis = nil }
        else if case .rgb(_, _, let bytes) = cache[source] { basis = bytes }
        else { throw Failure.tile }
        let rgb = try PCTileCodec.unpack(body.take(size), size: width * height * 3, basis: basis)
        return .rgb(width: width, height: height, bytes: rgb)
    }

    private func drawRGB(_ rgb: Data, on canvas: CGContext, x: Int, y: Int,
                         width: Int, height: Int) throws {
        guard let base = canvas.data, rgb.count == width * height * 3 else { throw Failure.image }
        let pitch = canvas.bytesPerRow
        var output = vImage_Buffer(data: base + y * pitch + x * 4, height: vImagePixelCount(height),
                                   width: vImagePixelCount(width), rowBytes: pitch)
        try rgb.withUnsafeBytes { bytes in
            var input = vImage_Buffer(data: UnsafeMutableRawPointer(mutating: bytes.baseAddress),
                                      height: output.height, width: output.width, rowBytes: width * 3)
            guard vImageConvert_RGB888toRGBA8888(&input, nil, 255, &output, false,
                                                  vImage_Flags(kvImageDoNotTile)) == kvImageNoError
            else { throw Failure.image }
        }
    }

    public func decode(_ kind: OfficeWire.Kind, _ payload: Data) throws -> PCFrame? {
        try decode(kind, payload, deferVideo: false)
    }

    func decode(_ kind: OfficeWire.Kind, _ payload: Data, deferVideo: Bool) throws -> PCFrame? {
        guard kind == .tiles || kind == .visual || kind == .h264 else { throw Failure.unsupported }
        var body = Body(bytes: payload)
        let version = try body.number(1)
        guard payload.count <= 1_048_576, version == 1 ||
                (regionBasis != nil && ((kind == .visual && version == 2) || (kind == .h264 && version == 3)))
        else { throw Failure.header }
        let flags = try body.number(1), sequence = try UInt32(body.number(4))
        let width = try body.number(), height = try body.number()
        let x = try body.number(), y = try body.number(), visible = try body.number(1)
        guard flags <= 3, visible <= 1, x < width, y < height,
              max(width, height) <= 4096, width * height <= 8_847_360 else { throw Failure.header }
        let reset = flags & 1 != 0, complete = flags & 2 != 0
        if let pending {
            guard kind == .tiles, !reset, pending == sequence else { throw Failure.sequence }
        } else if let last, sequence != last &+ 1 {
            throw Failure.sequence
        }
        var area: PCRegion?
        if version != 1 {
            guard complete, reset || (kind == .h264 && regionalVideo), let snapshot,
                  snapshot.width == width, snapshot.height == height,
                  let patch = try PCRegion(x: body.number(), y: body.number(), width: body.number(),
                                           height: body.number(), desktopWidth: width, desktopHeight: height),
                  regionBasis?.permits(patch, width: width, height: height) == true else { throw Failure.header }
            area = patch
        }
        if reset || kind != .tiles { discardScrollCanvas() }
        if kind == .h264 {
            let length = try body.number(4)
            guard complete, length == body.remaining else { throw Failure.truncated }
            let unit = try AVCAccessUnit(body.bytes)
            // A newer full picture makes the previous surface unnecessary. Reset,
            // regional and restart paths still validate and convert immediately.
            deferredVideo = nil
            if deferVideo, regionBasis == nil, !reset, !unit.isIDR, let video {
                let surface = try video.decodeSurface(unit, width: width, height: height)
                deferredVideo = DeferredVideo(sequence: sequence, width: width, height: height,
                                              x: x, y: y, visible: visible == 1, surface: surface)
                last = sequence
                snapshot = nil
                return nil
            }
            let image = try decodeVideo(unit, reset: reset, width: width, height: height)
            if let area {
                guard let patch = image.cropping(to: area.rect) else { throw Failure.image }
                return try apply(patch, to: area, sequence: sequence, x: x, y: y, visible: visible == 1)
            }
            return replaceImage(image, sequence: sequence, x: x, y: y, visible: visible == 1, isVideo: true)
        }
        // Video stays in its native image until an F update actually needs a writable canvas.
        video = nil
        regionalVideo = false
        if let area {
            let size = try body.number(4)
            guard body.remaining == size else { throw Failure.truncated }
            let patch = try body.image(.jpeg, length: size, width: area.width, height: area.height)
            return try apply(patch, to: area, sequence: sequence, x: x, y: y, visible: visible == 1)
        }
        if kind == .visual, regionBasis == nil {
            // ImageIO has already decoded the entire preview. As for a full
            // video image, import it only if a later tile needs to write.
            let size = try body.number(4)
            guard complete, body.remaining == size else { throw Failure.truncated }
            let image = try body.image(.jpeg, length: size, width: width, height: height)
            return replaceImage(image, sequence: sequence, x: x, y: y, visible: visible == 1, isVideo: false)
        }
        if kind == .tiles, canvas == nil, !reset, complete, pending == nil,
           body.remaining == 4, body.bytes.allSatisfy({ $0 == 0 }),
           let snapshot, snapshot.width == width, snapshot.height == height {
            // A complete F packet with zero copies and zero patches updates
            // only the pointer. Do not import a second full-size bitmap.
            last = sequence
            regionBasis?.completedTiles()
            return PCFrame(sequence: sequence, image: snapshot, x: x, y: y,
                           visible: visible == 1, includesPixels: false)
        }
        let freshImport = !reset && kind == .tiles && canvas == nil
        if reset || kind == .visual || freshImport {
            if !freshImport { regionBasis?.reset(width: width, height: height) }
            if freshImport && (snapshot?.width != width || snapshot?.height != height) { throw Failure.header }
            cache.removeAll(keepingCapacity: true)
            canvas = makeCanvas(width: width, height: height)
            if freshImport, let snapshot {
                canvas?.draw(snapshot, in: CGRect(x: 0, y: 0, width: width, height: height))
            }
            changed = !freshImport
        }
        guard var canvas, canvas.width == width, canvas.height == height else { throw Failure.header }
        if kind == .visual {
            let size = try body.number(4)
            guard complete, body.remaining == size else { throw Failure.truncated }
            let jpeg = try body.image(.jpeg, length: size, width: width, height: height)
            canvas.draw(jpeg, in: CGRect(x: 0, y: 0, width: width, height: height))
        } else {
            let copies = try body.number(), patches = try body.number()
            guard copies <= 1, patches <= 4096 else { throw Failure.tile }
            // CGImage crops from the top left. Quartz draws from the bottom left.
            func destination(_ x: Int, _ y: Int, _ w: Int, _ h: Int) throws -> CGRect {
                guard w > 0, h > 0, x + w <= width, y + h <= height else { throw Failure.tile }
                return CGRect(x: x, y: height - y - h, width: w, height: h)
            }
            if copies == 1 {
                let sx = try body.number(), sy = try body.number()
                let dx = try body.number(), dy = try body.number()
                let w = try body.number(), h = try body.number()
                _ = try destination(dx, dy, w, h)
                guard sx + w <= width, sy + h <= height else { throw Failure.tile }
                // The import has never been published. A first COPY can
                // safely move its bytes without allocating a second canvas.
                if !freshImport, !changed, sx == dx, let next = scrolled(canvas, from: sy, to: dy, rows: h,
                                                          x: dx, columns: w) {
                    self.canvas = next
                    canvas = next
                } else {
                    discardScrollCanvas()
                    try copyPixels(canvas, sx: sx, sy: sy, dx: dx, dy: dy, width: w, height: h)
                }
                regionBasis?.copied(sx: sx, sy: sy, dx: dx, dy: dy, width: w, height: h)
            } else if pending == nil {
                discardScrollCanvas()
            }
            var detached = false
            for _ in 0..<patches {
                let px = try body.number(), py = try body.number()
                let w = try body.number(), h = try body.number()
                let source = try body.number(), id = try body.number(), size = try body.number(4)
                let target = try destination(px, py, w, h)
                guard (1...256).contains(id), max(w, h) <= 64, size <= 65536 else { throw Failure.tile }
                if source > 0 {
                    cache[id] = try compressed(&body, size: size, source: source, width: w, height: h)
                } else if size > 0 {
                    cache[id] = .png(try body.image(.png, length: size, width: w, height: h))
                }
                switch cache[id] {
                case .png(let image) where image.width == w && image.height == h:
                    canvas.draw(image, in: target)
                case .rgb(let tw, let th, let bytes) where tw == w && th == h:
                    if !detached {
                        // Detach the published snapshot before accessing raw
                        // bytes. This corner is covered by the current patch.
                        canvas.clear(CGRect(x: px, y: height - py - 1, width: 1, height: 1))
                        detached = true
                    }
                    try drawRGB(bytes, on: canvas, x: px, y: py, width: w, height: h)
                default: throw Failure.tile
                }
                regionBasis?.repaired(x: px, y: py, width: w, height: h)
            }
            guard body.remaining == 0 else { throw Failure.tile }
            changed = changed || copies > 0 || patches > 0
            if !complete {
                pending = sequence
                return nil
            }
            regionBasis?.completedTiles()
        }
        pending = nil
        last = sequence
        let includesPixels = changed
        if changed {
            snapshot = canvas.makeImage()
            changed = false
        }
        guard let snapshot else { throw Failure.image }
        return PCFrame(sequence: sequence, image: snapshot, x: x, y: y, visible: visible == 1,
                       includesPixels: includesPixels)
    }

    private func replaceImage(_ image: CGImage, sequence: UInt32, x: Int, y: Int,
                              visible: Bool, isVideo: Bool) -> PCFrame {
        regionalVideo = false
        regionBasis?.reset(width: image.width, height: image.height)
        last = sequence
        cache.removeAll(keepingCapacity: true)
        canvas = nil
        snapshot = image
        changed = false
        return PCFrame(sequence: sequence, image: image, x: x, y: y, visible: visible, isVideoPicture: isVideo)
    }

    /// A regional reset replaces the AVC predictor, never the background.
    /// No painting until both the header and the complete payload validate.
    private func apply(_ patch: CGImage, to area: PCRegion, sequence: UInt32,
                       x: Int, y: Int, visible: Bool) throws -> PCFrame {
        guard let canvas, patch.width == area.width, patch.height == area.height else { throw Failure.image }
        canvas.draw(patch, in: CGRect(x: area.x, y: canvas.height - area.y - area.height,
                                      width: area.width, height: area.height))
        guard let image = canvas.makeImage() else { throw Failure.image }
        regionBasis?.damaged(area)
        regionalVideo = video != nil
        cache.removeAll(keepingCapacity: true)
        last = sequence
        snapshot = image
        changed = false
        return PCFrame(sequence: sequence, image: image, x: x, y: y, visible: visible)
    }
}
