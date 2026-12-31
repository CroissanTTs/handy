#if os(macOS)
import Accelerate
import CoreVideo
import Foundation
import ImageIO
import UniformTypeIdentifiers

public struct HostPicture: Sendable {
    let raster: MacDisplayRaster
    public var image: CGImage { raster.image }
    public let cursor: CGPoint?
    // Local only. Different displays or Retina modes can have the same output size.
    let captureGeometry: MacCaptureGeometry?
    let isWaitingScreen: Bool
    // Local policy. A permission cover cannot wake or control a desktop.
    let blocksInput: Bool
    // Local only. Identifies the scoped source, never the user or login process.
    let loginSession: UUID?
    #if HANDY_VIDEO_TIMING
    // Only synthetic video and motion fixtures enable this. No hook in an app build.
    var submitted: (@MainActor @Sendable (UInt32, MacFrameEncoder.Encoded) -> Void)?
    var processed: (@MainActor @Sendable (UInt32) -> Void)?
    var forceVideoCopy = false
    #endif

    /// A local waiting card is immutable until the listener refreshes its
    /// source. No cursor, display coordinates or idle recaptures are needed.
    public init(waitingScreen image: CGImage, blocksInput: Bool = false) {
        self.blocksInput = blocksInput
        raster = MacDisplayRaster(image: image)
        cursor = nil
        captureGeometry = nil
        isWaitingScreen = true
        loginSession = nil
    }

    public init(image: CGImage, cursor: CGPoint?, captureGeometry: MacCaptureGeometry? = nil) {
        self.init(raster: MacDisplayRaster(image: image), cursor: cursor, captureGeometry: captureGeometry)
    }

    public init(raster: MacDisplayRaster, cursor: CGPoint?, captureGeometry: MacCaptureGeometry? = nil) {
        self.raster = raster
        self.cursor = cursor
        self.captureGeometry = captureGeometry
        isWaitingScreen = false
        blocksInput = false
        loginSession = nil
    }

    public init(loginWindow image: CGImage, session: UUID) {
        raster = MacDisplayRaster(image: image)
        cursor = nil
        captureGeometry = nil
        isWaitingScreen = false
        blocksInput = false
        loginSession = session
    }
}

/// Pointer location in the last captured pixel space. A nil position hides the pointer.
public struct HostCursor: Sendable {
    public let width, height: Int
    public let position: CGPoint?

    public init(width: Int, height: Int, position: CGPoint?) {
        self.width = width
        self.height = height
        self.position = position
    }
}

private extension Data {
    mutating func put<T: FixedWidthInteger>(_ value: T) {
        Swift.withUnsafeBytes(of: value.bigEndian) { append(contentsOf: $0) }
    }
}

/// One encoder per approved display connection. Its two bitmaps and cache never cross sessions.
/// The caller sends every non-nil result in order, and discards the encoder on write failure.
actor MacFrameEncoder {
    /// Nothing from this sample was committed. Sample again when a full packet is allowed.
    struct NeedsDrain: Error {}

    struct Encoded: Sendable {
        let wire: Data
        let patches: Int
        let references: Int
        let isRepair: Bool
        let isScroll: Bool
        let hardwareVideo: Bool?
        let videoFailed: Bool
        let jpegCharge: TimeInterval?
        let softened: Bool
        let early: MacFrameWindow.EarlyUpdate?
        let usedVideoSurface: Bool
        var usedCaptureSurface = false
        var repeatedScrollScan: Range<Int>?
        #if HANDY_VIDEO_TIMING
        var trial: MacVideoEncoder.Trial?
        var processed: (@MainActor @Sendable (UInt32) -> Void)?
        #endif
        var earlyCursor: Bool { early == .cursor }
        var isVideo: Bool { wire[4] == OfficeWire.Kind.h264.rawValue }
        var cursorOnly: Bool { wire.count == 24 }
        var isDelta: Bool { cursorOnly || patches > 0 || isScroll }
    }

    private struct Cursor: Equatable {
        var x: UInt16 = 0, y: UInt16 = 0
        var visible = false
        init(_ position: CGPoint?, width: Int, height: Int) {
            if let p = position, p.x >= 0, p.y >= 0,
               p.x < CGFloat(width), p.y < CGFloat(height) {
                x = UInt16(p.x)
                y = UInt16(p.y)
                visible = true
            }
        }
    }

    private struct Region {
        let x, y, width, height: Int
    }

    private struct Scroll {
        let destination: Region
        let offset: Int  // Source row minus destination row.
        let changed: Range<Int>  // Includes edits outside the moving document.
        // Set only when this sample proved all overlapping rows, including
        // the unchanged margins, across the entire changed column range.
        let exposedRows: Range<Int>?
    }

    static func copyNativeBGRA(_ image: CGImage, into context: CGContext) throws -> Bool {
        try copyNativeBGRA(MacDisplayRaster(image: image), into: context)
    }

    enum NativeWrite: Equatable {
        // No destination bytes were written. Keep the committed bitmap.
        case unchanged
        // The entire destination was written. Only complete tile bands
        // already proved equal may be skipped when finding changes.
        case copied(skipping: Int)
    }

    private static func matchingRows(_ source: UnsafeRawPointer, pitch: Int,
                                     reference: CGContext) -> Int {
        guard let old = reference.data else { return 0 }
        let row = reference.bytesPerRow, height = reference.height
        var y = 0
        while y < height {
            let end = min(y + 64, height)
            if pitch == row {
                if memcmp(source + y * row, old + y * row, (end - y) * row) != 0 { return y }
            } else {
                for line in y..<end {
                    if memcmp(source + line * pitch, old + line * row, row) != 0 { return y }
                }
            }
            y = end
        }
        return height
    }

    /// ScreenCaptureKit supplies sRGB BGRA. In premultiplied storage its
    /// color channels are already the result of compositing over black.
    /// Generic images still require tight rows. Only a complete, unmodified
    /// surface may vouch for its padding. Never infer stride from a crop.
    static func copyNativeBGRA(_ raster: MacDisplayRaster, into context: CGContext) throws -> Bool {
        try writeNative(raster, into: context, comparing: nil) != nil
    }

    private static func nativeBytes(_ raster: MacDisplayRaster) -> CFData? {
        let image = raster.image
        let w = image.width, h = image.height, pitch = image.bytesPerRow
        let order = CGBitmapInfo.byteOrder32Little.rawValue
        guard (1...4096).contains(w), (1...4096).contains(h),
              image.bitsPerComponent == 8, image.bitsPerPixel == 32,
              pitch == w * 4 || (pitch == raster.surfaceRowBytes && pitch > w * 4 &&
                  pitch <= 4096 * 4 && pitch.isMultiple(of: 4)),
              image.alphaInfo == .noneSkipFirst || image.alphaInfo == .premultipliedFirst,
              image.bitmapInfo.rawValue == order | image.alphaInfo.rawValue,
              image.colorSpace?.name == CGColorSpace.sRGB, image.decode == nil, image.utType == nil,
              let data = image.dataProvider?.data, CFDataGetLength(data) == pitch * h else { return nil }
        return data
    }

    static func writeNative(_ raster: MacDisplayRaster, into context: CGContext,
                            comparing reference: CGContext?) throws -> NativeWrite? {
        let image = raster.image
        let w = image.width, h = image.height, pitch = image.bytesPerRow
        let order = CGBitmapInfo.byteOrder32Little.rawValue
        guard w == context.width, h == context.height,
              context.bitsPerPixel == 32, (w * 4...4096 * 4).contains(context.bytesPerRow),
              context.bytesPerRow.isMultiple(of: 4),
              context.bitmapInfo.rawValue == order | CGImageAlphaInfo.noneSkipFirst.rawValue,
              context.colorSpace?.name == CGColorSpace.sRGB,
              let data = nativeBytes(raster), let bytes = CFDataGetBytePtr(data) else { return nil }
        // Full equality against an opaque reference also proves the alpha
        // byte. Differences (including skip bytes) still go through normal
        // channel conversion. Padding never belongs to the visible rectangle.
        var verified = 0
        if pitch == raster.surfaceRowBytes, let reference, reference !== context,
           reference.width == w, reference.height == h, reference.bytesPerRow == w * 4,
           reference.bitsPerPixel == 32, reference.bitmapInfo == context.bitmapInfo,
           reference.colorSpace?.name == CGColorSpace.sRGB {
            verified = withExtendedLifetime((data, reference)) {
                matchingRows(bytes, pitch: pitch, reference: reference)
            }
            if verified == h { return .unchanged }
        }
        // Detach any snapshot taken for an earlier JPEG before writing
        // through the raw pointer. Never mutate the incoming surface.
        context.clear(CGRect(x: 0, y: 0, width: 1, height: 1))
        guard let dest = context.data else { throw PCDecoder.Failure.image }
        var source = vImage_Buffer(data: UnsafeMutableRawPointer(mutating: bytes), height: vImagePixelCount(h),
                                   width: vImagePixelCount(w), rowBytes: pitch)
        var output = vImage_Buffer(data: dest, height: source.height, width: source.width, rowBytes: context.bytesPerRow)
        let result = withExtendedLifetime(data) {
            vImageOverwriteChannelsWithScalar_ARGB8888(255, &source, &output, 0x01, vImage_Flags(kvImageDoNotTile))
        }
        guard result == kvImageNoError else { throw PCDecoder.Failure.image }
        return .copied(skipping: verified)
    }

    /// A CGContext borrowing a pool buffer is local to this encoder. Release
    /// CPU write access before handing the surface to VideoToolbox. Only a
    /// read-only mapping may become the next video's comparison reference.
    private final class SurfaceMapping {
        let buffer: CVPixelBuffer
        let base: UnsafeMutableRawPointer
        enum Usage { case drawing, capture, reference }
        let usage: Usage
        private let flags: CVPixelBufferLockFlags
        private var locked = true

        init(_ buffer: CVPixelBuffer, usage: Usage) throws {
            let flags: CVPixelBufferLockFlags = usage == .drawing ? [] : .readOnly
            guard CVPixelBufferLockBaseAddress(buffer, flags) == kCVReturnSuccess else {
                throw PCDecoder.Failure.image
            }
            guard let base = CVPixelBufferGetBaseAddress(buffer) else {
                CVPixelBufferUnlockBaseAddress(buffer, flags)
                throw PCDecoder.Failure.image
            }
            self.buffer = buffer
            self.base = base
            self.flags = flags
            self.usage = usage
        }

        func finishForSubmission() throws {
            guard locked, usage != .reference else { throw PCDecoder.Failure.image }
            locked = false
            guard CVPixelBufferUnlockBaseAddress(buffer, flags) == kCVReturnSuccess else {
                throw PCDecoder.Failure.image
            }
        }

        deinit {
            if locked { CVPixelBufferUnlockBaseAddress(buffer, flags) }
        }
    }

    /// Retain the actual stride of each normalized image. Comparisons, COPY
    /// and tiling operate only on visible pixels in top-down desktop order.
    private struct Bitmap {
        private enum Storage {
            case canvas(CGContext)
            case surface(SurfaceMapping)
            case readOnly(CFData)
        }

        private let storage: Storage
        let width, height, rowBytes: Int

        /// Borrow only while this bitmap remains alive and mapped. The next
        /// frame can have a different pitch even at the same desktop size.
        private struct Rows {
            let origin: UnsafeRawPointer
            let pitch: Int
            subscript(_ y: Int) -> UnsafeRawPointer { origin + y * pitch }
        }

        private var lines: Rows { Rows(origin: pixels, pitch: rowBytes) }
        // Owned by these pixels only. Never read a scratch bitmap's previous
        // signatures after redraw, or those of a rejected speculative frame.
        private var fingerprints: (columns: Range<Int>, keys: [UInt64])?

        var mapping: SurfaceMapping? {
            if case let .surface(value) = storage { return value }
            return nil
        }

        private var pixels: UnsafeRawPointer {
            switch storage {
            case .canvas(let context): return UnsafeRawPointer(context.data!)
            case .surface(let mapping): return UnsafeRawPointer(mapping.base)
            case .readOnly(let bytes): return UnsafeRawPointer(CFDataGetBytePtr(bytes)!)
            }
        }

        // A full immutable capture can supply comparison and tile pixels.
        // An unchanged region already has the reference's canonical high
        // bytes. For small edits, check opacity only in the damaged tiles.
        init?(reading raster: MacDisplayRaster, comparing reference: Bitmap, changes: inout [Region]?) {
            let image = raster.image
            guard reference.mapping == nil, reference.width == image.width, reference.height == image.height,
                  raster.surfaceRowBytes == image.bytesPerRow,
                  let bytes = MacFrameEncoder.nativeBytes(raster),
                  CFDataGetBytePtr(bytes) != nil else { return nil }
            width = image.width
            height = image.height
            rowBytes = image.bytesPerRow
            storage = .readOnly(bytes)
            let damage = self.changes(from: reference, skipping: 0)
            if let damage {
                guard damage.allSatisfy(isOpaque) else { return nil }
            } else {
                guard isOpaque(Region(x: 0, y: 0, width: width, height: height)) else { return nil }
            }
            changes = damage
        }

        private func isOpaque(_ area: Region) -> Bool {
            let rows = lines
            var high = SIMD16<UInt32>(repeating: .max)
            for y in area.y..<(area.y + area.height) {
                let row = rows[y] + area.x * 4
                var x = 0
                while x + 16 <= area.width {
                    high &= row.loadUnaligned(fromByteOffset: x * 4, as: SIMD16<UInt32>.self)
                    x += 16
                }
                while x < area.width {
                    guard row.load(fromByteOffset: x * 4 + 3, as: UInt8.self) == 255 else { return false }
                    x += 1
                }
            }
            return high.indices.allSatisfy { high[$0] >> 24 == 255 }
        }

        private static func canvas(_ width: Int, _ height: Int, data: UnsafeMutableRawPointer? = nil,
                                   pitch: Int? = nil) throws -> CGContext {
            guard let space = CGColorSpace(name: CGColorSpace.sRGB),
                  let context = CGContext(data: data, width: width, height: height, bitsPerComponent: 8,
                    bytesPerRow: pitch ?? width * 4, space: space,
                    bitmapInfo: CGBitmapInfo.byteOrder32Little.rawValue | CGImageAlphaInfo.noneSkipFirst.rawValue),
                  context.bytesPerRow == (pitch ?? width * 4), context.data != nil, data == nil || context.data == data else { throw PCDecoder.Failure.image }
            context.interpolationQuality = .none
            return context
        }

        init(width: Int, height: Int, mapping: SurfaceMapping? = nil) throws {
            self.width = width
            self.height = height
            if let mapping {
                guard MacVideoEncoder.fitsFullFrame(mapping.buffer, width: width, height: height)
                else { throw PCDecoder.Failure.image }
                rowBytes = CVPixelBufferGetBytesPerRow(mapping.buffer)
                storage = .surface(mapping)
            } else {
                rowBytes = width * 4
                storage = .canvas(try Self.canvas(width, height))
            }
        }

        // The converted image must reference this exact capture. No crops,
        // padded edges, alternate colors or alpha normalisation are allowed.
        init?(borrowing raster: MacDisplayRaster) {
            let image = raster.image, w = image.width, h = image.height
            let order = CGBitmapInfo.byteOrder32Little.rawValue
            guard w.isMultiple(of: 2), h.isMultiple(of: 2), raster.surfaceRowBytes == w * 4,
                  image.bytesPerRow == w * 4, image.bitsPerComponent == 8, image.bitsPerPixel == 32,
                  image.alphaInfo == .noneSkipFirst || image.alphaInfo == .premultipliedFirst,
                  image.bitmapInfo.rawValue == order | image.alphaInfo.rawValue,
                  image.colorSpace?.name == CGColorSpace.sRGB, image.decode == nil, image.utType == nil,
                  let source = raster.opaqueVideoBuffer, CVPixelBufferGetDataSize(source) >= w * h * 4,
                  let mapping = try? SurfaceMapping(source, usage: .capture),
                  let data = image.dataProvider?.data, CFDataGetLength(data) == w * h * 4,
                  let address = CFDataGetBytePtr(data),
                  UnsafeRawPointer(address) == UnsafeRawPointer(mapping.base)
            else { return nil }
            self.width = w
            self.height = h
            rowBytes = w * 4
            storage = .surface(mapping)
        }

        init(drawing raster: MacDisplayRaster, into surface: CVPixelBuffer) throws {
            try self.init(width: raster.image.width, height: raster.image.height, mapping: SurfaceMapping(surface, usage: .drawing))
            try draw(raster)
        }

        /// Reuse a normal canvas. When leaving video, an image snapshot
        /// must not outlive a CPU lock or expose a writable reference to VT.
        func independentCanvas() throws -> CGContext {
            if case .canvas(let context) = storage { return context }
            let copy = try Self.canvas(width, height)
            let target = copy.data!, row = width * 4
            if rowBytes == row {
                memcpy(target, pixels, row * height)
            } else {
                let source = lines
                for y in 0..<height { memcpy(target + y * row, source[y], row) }
            }
            return copy
        }

        /// Submitted buffers may remain owned by the compressor. They must
        /// never become mutable scratch, including after drops or duplicates.
        var reusable: Self? {
            if case .canvas = storage { return self }
            return nil
        }

        var readOnly: Bool {
            if case .readOnly = storage { return true }
            return false
        }

        mutating func compress(_ encoder: MacVideoEncoder, area: PCRegion?, reused: Bool) throws -> MacVideoEncoder.Picture {
            guard !reused, area == nil, let mapping, mapping.usage != .reference else {
                return try encoder.encode(independentCanvas(), area: area)
            }
            if mapping.usage == .drawing {
                // Only the owned pool has a writable coded edge. Match the
                // copy path, including the bottom-right corner for odd sizes.
                if width % 2 != 0 {
                    for y in 0..<height {
                        let end = mapping.base + y * rowBytes + width * 4
                        memcpy(end, end - 4, 4)
                    }
                }
                if height % 2 != 0 {
                    let end = mapping.base + height * rowBytes
                    memcpy(end, end - rowBytes, (width + width % 2) * 4)
                }
            }
            try mapping.finishForSubmission()
            // On failure discard the unmapped surface. JPEG fallback redraws
            // from the original capture, never from a stale base address.
            let picture = try encoder.encodeFull(mapping.buffer, captured: mapping.usage == .capture)
            let reference = try SurfaceMapping(mapping.buffer, usage: .reference)
            self = try Bitmap(width: width, height: height, mapping: reference)
            return picture
        }

        mutating func draw(_ raster: MacDisplayRaster) throws {
            _ = try draw(raster, comparing: nil)
        }

        mutating func draw(_ raster: MacDisplayRaster, comparing previous: Bitmap?) throws -> NativeWrite {
            let image = raster.image
            // Only draw() owns a context borrowing a CVPixelBuffer. It is
            // gone before unlock, and never created for a read-only mapping.
            let context: CGContext
            switch storage {
            case .canvas(let owned): context = owned
            case .readOnly: throw PCDecoder.Failure.image
            case .surface(let mapping):
                guard mapping.usage == .drawing else { throw PCDecoder.Failure.image }
                context = try Self.canvas(width, height, data: mapping.base, pitch: rowBytes)
            }
            defer { if mapping != nil { context.flush() } }
            fingerprints = nil
            let reference: CGContext?
            if case .canvas(let prior) = previous?.storage { reference = prior }
            else { reference = nil }
            if let write = try MacFrameEncoder.writeNative(raster, into: context, comparing: reference) {
                return write
            }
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

            // Opaque BGRA avoids a blending pass on full desktop copies. The
            // skipped high byte can vary between IOSurfaces. Canonicalize it
            // before byte comparisons, hashing, COPY detection or encoding.
            var pixels = vImage_Buffer(data: context.data, height: vImagePixelCount(height),
                                       width: vImagePixelCount(width), rowBytes: context.bytesPerRow)
            var destination = pixels
            guard vImageOverwriteChannelsWithScalar_ARGB8888(255, &pixels, &destination, 0x01,
                    vImage_Flags(kvImageDoNotTile)) == kvImageNoError else { throw PCDecoder.Failure.image }
            return .copied(skipping: 0)
        }

        // Give thin light or dark strokes on a flat background more of the
        // initial budget. Count local luminance differences only, without OCR.
        func hasFineStrokes(includingSparseText: Bool = false) -> Bool {
            guard width > 4 else { return false }
            let data = pixels.assumingMemoryBound(to: UInt8.self)
            var samples = 0, flat = 0, strokes = 0
            for line in 0..<min(height, 67) {
                let row = data + (line * height / min(height, 67)) * rowBytes
                func light(_ x: Int) -> Int {
                    let p = row + x * 4
                    return (Int(p[0]) + 2 * Int(p[1]) + Int(p[2])) / 4
                }
                for x in stride(from: 2 + line % 4, to: width - 2, by: 4) {
                    let center = light(x)
                    let a = light(x - 2) - center, b = light(x + 2) - center
                    samples += 1
                    if abs(a) < 12, abs(b) < 12 { flat += 1 }
                    if min(a, b) > 64 || max(a, b) < -64 { strokes += 1 }
                }
            }
            guard samples > 0 else { return false }
            if includingSparseText && flat * 10 >= samples * 9 { return strokes * 400 >= samples }
            return flat * 10 >= samples * 6 && strokes * 100 >= samples
        }

        // Stop before PNG compression if too many blocks changed. A full V resets the cache.
        func changes(from base: Bitmap, skipping verifiedRows: Int) -> [Region]? {
            // A context may detach its storage on a draw after makeImage(). Borrow only
            // during comparison, never retain the pointer across draws.
            let bytes = lines, old = base.lines
            var changes: [Region] = []
            var area = 0
            let row = width * 4
            for y in stride(from: verifiedRows, to: height, by: 64) {
                let h = min(64, height - y)
                if bytes.pitch == row && old.pitch == row {
                    if memcmp(bytes[y], old[y], row * h) == 0 { continue }
                } else if (y..<(y + h)).allSatisfy({ memcmp(bytes[$0], old[$0], row) == 0 }) {
                    continue
                }
                for x in stride(from: 0, to: width, by: 64) {
                    let w = min(64, width - x)
                    for line in y..<(y + h) {
                        if memcmp(bytes[line] + x * 4, old[line] + x * 4, w * 4) == 0 { continue }
                        area += w * h
                        guard changes.count < 64, area <= width * height / 4 else { return nil }
                        changes.append(Region(x: x, y: y, width: w, height: h))
                        break
                    }
                }
            }
            return changes
        }

        // Exclude fixed sidebars, including those with a different pattern on each row.
        // All columns outside the result match at their original positions on these rows.
        private func changedColumns(from base: Bitmap, rows: Range<Int>? = nil) -> Range<Int> {
            let bytes = lines, old = base.lines
            var left = width, right = 0
            for y in rows ?? (0..<height) {
                let a = bytes[y], b = old[y]
                if left > 0, memcmp(a, b, left * 4) != 0 {
                    var x = 0
                    while x < left && memcmp(a + x * 4, b + x * 4, 4) == 0 { x += 1 }
                    left = x
                } else if right == 0 {
                    // Before the first change, left still spans the entire row.
                    // Its successful comparison also proves the suffix unchanged.
                    continue
                }
                if right < width, memcmp(a + right * 4, b + right * 4, (width - right) * 4) != 0 {
                    var x = width
                    while x > right && memcmp(a + (x - 1) * 4, b + (x - 1) * 4, 4) == 0 { x -= 1 }
                    right = x
                }
                if left == 0 && right == width { break }
            }
            return min(left, right)..<right
        }

        /// Unlike the short-circuit tile budget, this must include even a
        /// single changed pixel next to a playing video. Compare whole rows.
        func damage(from base: Bitmap, basis: PCRegionBasis) -> PCRegion? {
            let columns = changedColumns(from: base)
            guard !columns.isEmpty else { return nil }
            let bytes = lines, old = base.lines, size = width * 4
            func equal(_ row: Int) -> Bool {
                memcmp(bytes[row], old[row], size) == 0
            }
            var first = 0, last = height
            while first < height && equal(first) { first += 1 }
            while last > first && equal(last - 1) { last -= 1 }
            return basis.enclosing(left: columns.lowerBound, top: first, right: columns.upperBound, bottom: last)
        }

        // Reuse only a displacement, never the old vertical bounds. Trim
        // unchanged margins again, then prove every byte in the new COPY.
        private func repeatedScroll(from base: Bitmap, hint: Scroll, columns: Range<Int>) -> Scroll? {
            let p = hint.destination, offset = hint.offset
            guard p.x == columns.lowerBound, p.width == columns.count,
                  offset != 0, abs(offset) < height else { return nil }
            let x = p.x * 4, size = p.width * 4
            let current = lines, previous = base.lines
            func matches(_ y: Int, _ shift: Int) -> Bool {
                memcmp(current[y] + x, previous[y + shift] + x, size) == 0
            }
            func verified(_ shift: Int) -> Scroll? {
                let overlap = max(0, -shift)..<min(height, height - shift)
                var top = overlap.lowerBound, end = overlap.upperBound
                while top < end && matches(top, 0) { top += 1 }
                while top < end && matches(end - 1, 0) { end -= 1 }
                guard end - top >= 64 else { return nil }
                // A fixed toolbar can move the exposed strip inside the
                // display. Walk from the opposite edge and leave that strip
                // to the exact residual comparison, never to the COPY.
                var exposed = shift > 0 ? overlap.upperBound..<height : 0..<overlap.lowerBound
                if shift > 0 {
                    for y in top..<end where !matches(y, shift) {
                        guard end - y <= shift, y - top >= 64 else { return nil }
                        end = y
                        exposed = end..<height
                        break
                    }
                } else {
                    for y in (top..<end).reversed() where !matches(y, shift) {
                        guard y + 1 - top <= -shift, end - y - 1 >= 64 else { return nil }
                        top = y + 1
                        exposed = 0..<top
                        break
                    }
                }
                let target = Region(x: p.x, y: top, width: p.width, height: end - top)
                return Scroll(destination: target, offset: shift, changed: columns, exposedRows: exposed)
            }
            if let exact = verified(offset) { return exact }

            // During acceleration and deceleration, the next displacement
            // often differs by a few rows. Probe a small interior strip to
            // nominate at most one alternative before the full search.
            guard p.height >= 64 else { return nil }
            let center = p.y + p.height / 2
            let strip = (center - 6)..<(center + 7)
            guard let changed = strip.first(where: { !matches($0, 0) }) else { return nil }
            for delta in [-1, 1, -2, 2, -3, 3, -4, 4] {
                let shift = offset + delta
                guard shift * offset > 0, abs(shift) <= 512,
                      strip.lowerBound + shift >= 0, strip.upperBound + shift <= height,
                      matches(changed, shift), strip.allSatisfy({ matches($0, shift) }) else { continue }
                return verified(shift)
            }
            return nil
        }

        // Fingerprints only nominate a vertical shift. Never use them as proof of equality.
        mutating func scroll(from base: Bitmap, hint: Scroll? = nil) -> Scroll? {
            let height = self.height
            guard height >= 128 else { return nil }
            let columns = changedColumns(from: base)
            guard columns.count >= 64 else { return nil }
            if let hint, let exact = repeatedScroll(from: base, hint: hint, columns: columns) {
                return exact
            }
            let step = (columns.count + 95) / 96
            let old = base.lines, bytes = lines
            let minimumVotes = 8
            if height >= 384 {
                // Include columns shared by the full and trimmed grids.
                // A pair of repeated colors in a moving picture should not
                // trigger a full scan of both frames. This can only reject
                // a shift, never authorize COPY without the residual check.
                let pitchX = ((columns.count - 1) / step / 8) * step * 4
                let x = columns.lowerBound * 4
                func sample(_ pointer: Rows, _ y: Int) -> UInt64 {
                    let row = pointer[y] + x
                    var digest: UInt64 = 0
                    for k in 1...7 {
                        digest = digest &* 16_777_619 ^ UInt64(row.load(fromByteOffset: k * pitchX, as: UInt32.self))
                    }
                    return digest
                }
                var prior = Set<UInt64>(minimumCapacity: height)
                for y in 0..<height { prior.insert(sample(old, y)) }
                var candidates = 0
                for y in 0..<height where prior.contains(sample(bytes, y)) {
                    // Unchanged title bars and letterboxing cannot vote for a move.
                    if memcmp(bytes[y] + x, old[y] + x, columns.count * 4) == 0 { continue }
                    candidates += 1
                    if candidates >= minimumVotes { break }
                }
                guard candidates >= minimumVotes else { return nil }
            }
            typealias Vote = (count: Int, first: Int, last: Int)
            func fingerprintsFor(_ pointer: Rows, _ range: Range<Int>) -> [UInt64] {
                (0..<height).map { y in
                    let row = pointer[y]
                    var key: UInt64 = 0
                    var x = range.lowerBound
                    while x < range.upperBound {
                        key = (key &* 16_777_619) ^ UInt64(row.load(fromByteOffset: x * 4, as: UInt32.self))
                        x += step
                    }
                    return key
                }
            }
            func aligned(_ vote: Vote, _ offset: Int, in range: Range<Int>) -> Bool {
                func matches(_ y: Int) -> Bool {
                    let x = range.lowerBound * 4
                    return memcmp(bytes[y] + x, old[y + offset] + x, range.count * 4) == 0
                }
                return matches(vote.first) && matches(vote.last)
            }
            func estimate(_ prior: [UInt64], _ current: [UInt64], verify: Range<Int>? = nil) -> (Int, Vote)? {
                var rows = [UInt64: [Int]]()
                for (y, key) in prior.enumerated() { rows[key, default: []].append(y) }
                var votes: [Int: Vote] = [:]
                for (y, key) in current.enumerated() {
                    guard prior[y] != key, let matches = rows[key], matches.count <= 64 else { continue }
                    for source in matches where abs(source - y) <= 512 {
                        let delta = source - y
                        let vote = votes[delta] ?? (0, y, y)
                        votes[delta] = (vote.count + 1, vote.first, y)
                    }
                }
                // Only the retry checks alternatives. Bound the work even for
                // rows with many identical sampled patterns.
                for _ in 0..<(verify == nil ? 1 : 4) {
                    guard let (offset, vote) = votes.max(by: {
                        if $0.value.count != $1.value.count { return $0.value.count < $1.value.count }
                        if abs($0.key) == abs($1.key) { return $0.key < $1.key }
                        return abs($0.key) > abs($1.key)
                    }), vote.count >= minimumVotes, vote.last - vote.first >= 63 else { return nil }
                    if let verify, !aligned(vote, offset, in: verify) {
                        votes.removeValue(forKey: offset)
                        continue
                    }
                    return (offset, vote)
                }
                return nil
            }

            let cache = base.fingerprints
            let prior = cache.flatMap { $0.columns == columns ? $0.keys : nil } ?? fingerprintsFor(old, columns)
            let current = fingerprintsFor(bytes, columns)
            fingerprints = (columns, current)
            var shift = estimate(prior, current)
            if shift == nil, columns.count >= 256 {
                // A changing sidebar or gutter can spoil every full-width
                // fingerprint. Try the interior once, on the same sample grid.
                // The byte-for-byte residual check still spans both edges.
                let trim = min(64, columns.count / 16) / step * step
                let body = (columns.lowerBound + trim)..<(columns.upperBound - trim)
                shift = estimate(fingerprintsFor(old, body), fingerprintsFor(bytes, body))
            }
            guard var (offset, vote) = shift else { return nil }

            // A clock or badge above the viewport can extend the full damage
            // bounds into a fixed sidebar. Copy only across the document rows.
            // Residuals still compare *all* damage, including both side margins.
            let rows = vote.first..<(vote.last + 1)
            let body = rows.count == height ? columns : changedColumns(from: base, rows: rows)
            guard body.count >= 64 else { return nil }
            // Repeating rows can give more votes to a nearby line whose end
            // differs by just one pixel. Recheck a few candidates against the
            // document itself. The residual scan remains authoritative.
            if !aligned(vote, offset, in: body),
               let refined = estimate(body == columns ? prior : fingerprintsFor(old, body),
                                      body == columns ? current : fingerprintsFor(bytes, body), verify: body) {
                (offset, vote) = refined
            }

            // Repeated blank rows cannot vote but can still belong to the move.
            // Extend across exact matches, trimming unchanged outer margins.
            func edge(from anchor: Int, by step: Int) -> Int {
                var end = anchor, y = anchor + step
                while (0..<height).contains(y), (0..<height).contains(y + offset) {
                    let x = body.lowerBound * 4
                    if memcmp(bytes[y] + x, old[y + offset] + x, body.count * 4) != 0 { break }
                    if memcmp(bytes[y] + x, old[y] + x, body.count * 4) != 0 { end = y }
                    y += step
                }
                return end
            }
            let top = edge(from: vote.first, by: -1), bottom = edge(from: vote.last, by: 1)
            let target = Region(x: body.lowerBound, y: top, width: body.count, height: bottom - top + 1)
            return Scroll(destination: target, offset: offset, changed: columns, exposedRows: nil)
        }

        // Compare against the exact result of applying COPY to the previous capture.
        // This also catches edits between the sample columns. Pack short exposed strips
        // from their first changed row, without rounding up to a full row of tiles.
        func residuals(from base: Bitmap, after scroll: Scroll) -> [Region]? {
            let old = base.lines, bytes = lines, p = scroll.destination
            let moved = p.y..<(p.y + p.height)
            let width = self.width, height = self.height
            let rows = scroll.exposedRows ?? (0..<height)
            var regions = [Region](), area = 0
            // Split at COPY boundaries so a tile never mixes source row offsets.
            let right = p.x + p.width
            var x = scroll.changed.lowerBound
            while x < scroll.changed.upperBound {
                let inside = x >= p.x && x < right
                let end = x < p.x ? p.x : (inside ? right : scroll.changed.upperBound)
                let w = min(64, end - x)
                var first: Int?, last = 0
                for y in rows.lowerBound...rows.upperBound {
                    if let start = first, y == rows.upperBound || y - start == 64 {
                        let h = last - start + 1
                        area += w * h
                        guard regions.count < 64, area <= width * height / 4 else { return nil }
                        regions.append(Region(x: x, y: start, width: w, height: h))
                        first = nil
                    }
                    if y == rows.upperBound { break }
                    let source = inside && moved.contains(y) ? y + scroll.offset : y
                    if memcmp(bytes[y] + x * 4, old[source] + x * 4, w * 4) != 0 {
                        if first == nil { first = y }
                        last = y
                    }
                }
                x += w
            }
            return regions
        }

        func tile(_ p: Region, dictionary: Bool) throws -> Tile {
            let bytes = lines
            // Canonical top-down RGB8, not ImageIO output or a previously decoded preview.
            // The dictionary never changes during a session. Read the visible
            // rectangle once, and reuse the very same bytes as future zlib bases.
            if dictionary {
                var data = Data(count: p.width * p.height * 3)
                let first = bytes[p.y] + p.x * 4
                let status = data.withUnsafeMutableBytes { output in
                    var source = vImage_Buffer(data: UnsafeMutableRawPointer(mutating: first),
                        height: vImagePixelCount(p.height), width: vImagePixelCount(p.width),
                        rowBytes: bytes.pitch)
                    var destination = vImage_Buffer(data: output.baseAddress, height: source.height,
                        width: source.width, rowBytes: p.width * 3)
                    return vImageConvert_BGRA8888toRGB888(&source, &destination, vImage_Flags(kvImageDoNotTile))
                }
                guard status == kvImageNoError else { throw PCDecoder.Failure.image }
                return Tile(width: p.width, height: p.height, data: data)
            }
            let row = p.width * 4
            var data = Data(count: row * p.height)
            data.withUnsafeMutableBytes { target in
                for line in 0..<p.height {
                    let source = bytes[p.y + line] + p.x * 4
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
            guard data.count == width * height * 4, let provider = CGDataProvider(data: data as CFData),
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
        // Location is only a compression hint. Reuse always requires exact pixels.
        var latest: [Int: UInt32] = [:]
        var locations: [UInt32: Int] = [:]

        var patterns: [UInt32: PCTileCodec.Pattern] = [:]

        func closest(to pattern: PCTileCodec.Pattern, at location: Int) -> UInt32? {
            var best: UInt32?, distance = Int.max
            for (id, prior) in patterns where locations[id] == location {
                let d = pattern.distance(to: prior)
                if d < distance || (d == distance && id < (best ?? .max)) {
                    best = id
                    distance = d
                }
            }
            return best
        }

        mutating func insert(_ tile: Tile, at location: Int?, pattern: PCTileCodec.Pattern?) -> UInt32 {
            let id = UInt32(next + 1)
            if slots.count < 256 {
                slots.append(tile)
            } else {
                ids[slots[next]] = nil
                slots[next] = tile
            }
            if let location {
                if let old = locations[id], latest[old] == id { latest[old] = nil }
                locations[id] = location
                latest[location] = id
                patterns[id] = pattern
            }
            ids[tile] = id
            next = (next + 1) % 256
            return id
        }
    }

    /// Only commit the tentative cache for a packet actually emitted to the viewer.
    private struct Batch {
        enum Result { case added, full, expensive }
        var cache: Cache
        let dictionary: Bool
        var body = Data()
        var count = 0, references = 0
        var sent: [Region]?
        var searchBytes = PCTileCodec.maxRGB

        mutating func append(_ p: Region, from bitmap: Bitmap, limit: Int,
                             tileLimit: Int = .max) throws -> Result {
            try Task.checkCancellation()
            let tile = try bitmap.tile(p, dictionary: dictionary)
            let known = cache.ids[tile]
            let grid = dictionary ? (p.y / 64) * 64 + p.x / 64 : nil
            var payload: Data
            var pattern: PCTileCodec.Pattern?
            var source: UInt32 = 0
            if known != nil {
                payload = Data()
            } else if let grid {
                // Read the old slot first: it may also be this patch's destination.
                let slot = cache.latest[grid]
                let raw = tile.data
                let basis = slot.map { cache.slots[Int($0)-1].data }
                source = slot ?? UInt32(PCTileCodec.independent)
                payload = try PCTileCodec.pack(raw, basis: basis)
                // Match the PC sender's bounded same-grid search for repeated animation.
                // Skip cheap text and noisy patches. The selected basis is always sent by ID.
                if payload.count >= 384, payload.count * 4 < raw.count * 3, raw.count <= searchBytes {
                    searchBytes -= raw.count
                    let candidate = PCTileCodec.Pattern(raw)
                    pattern = candidate
                    if let id = cache.closest(to: candidate, at: grid), id != source {
                        let other = try PCTileCodec.pack(raw, basis: cache.slots[Int(id)-1].data)
                        if other.count < payload.count { source = id; payload = other }
                    }
                }
            } else {
                payload = try tile.png()
            }
            guard 16 + payload.count <= tileLimit else { return .expensive }
            guard body.count + 16 + payload.count <= limit else { return .full }
            let id = known ?? cache.insert(tile, at: grid, pattern: pattern)
            body.put(UInt16(p.x))
            body.put(UInt16(p.y))
            body.put(UInt16(p.width))
            body.put(UInt16(p.height))
            body.put(id | (source << 16))
            body.put(UInt32(payload.count))
            body.append(payload)
            sent?.append(p)
            if known != nil { references += 1 }
            count += 1
            return .added
        }
    }

    /// A JPEG or AVC preview has no exact pixels we can rely on. Keep only tile positions,
    /// never a second queue of images. Read every repair from the latest capture.
    private struct Repair {
        let columns: Int
        var pending: [Bool]
        var remainingBytes: Int
        var next = 0
        var sparseNext = 0
        var quietSince: TimeInterval?

        init(width: Int, height: Int, rateKbps: Int, area: PCRegion? = nil) {
            columns = (width + 63) / 64
            pending = Array(repeating: area == nil, count: columns * ((height + 63) / 64))
            if let area {
                next = (area.y / 64) * columns + area.x / 64
                for row in (area.y / 64)...((area.y + area.height - 1) / 64) {
                    for col in (area.x / 64)...((area.x + area.width - 1) / 64) {
                        pending[row * columns + col] = true
                    }
                }
            }
            // Each preview gets at most four seconds of negotiated bandwidth, even
            // if the connection stays open or a blinking caret interrupts the scan.
            remainingBytes = 4 * rateKbps * 125
        }

        func region(_ index: Int, in bitmap: Bitmap) -> Region {
            let x = (index % columns) * 64, y = (index / columns) * 64
            return Region(x: x, y: y, width: min(64, bitmap.width - x), height: min(64, bitmap.height - y))
        }

        // COPY uses pixels already in the viewer. During the first
        // repairs a narrow update can afford to replace its whole pane.
        // Reuse it only after all source tiles have been made exact.
        func needsSourceRepair(_ scroll: Scroll) -> Bool {
            let p = scroll.destination
            let top = p.y + scroll.offset
            for row in (top / 64)...((top + p.height - 1) / 64) {
                for col in (p.x / 64)...((p.x + p.width - 1) / 64) {
                    if pending[row * columns + col] { return true }
                }
            }
            return false
        }

        mutating func covered(_ regions: [Region]) {
            for p in regions { pending[(p.y / 64) * columns + p.x / 64] = false }
        }

        // A copy moves the viewer's JPEG approximation too. A shifted tile may
        // straddle two source rows. Carry over both using the pre-copy map, keep
        // partial edges conservative, and never replenish this JPEG's budget.
        mutating func moved(_ scroll: Scroll) {
            quietSince = nil
            sparseNext = 0
            let prior = pending, p = scroll.destination
            for row in (p.y / 64)...((p.y + p.height - 1) / 64) {
                let top = max(row * 64, p.y)
                let bottom = min(row * 64 + 63, p.y + p.height - 1)
                let first = (top + scroll.offset) / 64
                let last = (bottom + scroll.offset) / 64
                for col in (p.x / 64)...((p.x + p.width - 1) / 64) {
                    let index = row * columns + col
                    if prior[first * columns + col] || prior[last * columns + col] {
                        pending[index] = true
                        next = min(next, index)
                    } else if bottom - top == 63 && col * 64 >= p.x && (col + 1) * 64 <= p.x + p.width {
                        pending[index] = false
                    }
                }
            }
        }
    }

    // ScreenCaptureKit retains the latest immutable CGImage while the screen is still.
    // Track its identity without extending a capture surface's lifetime.
    private weak var previousImage: CGImage?
    // Arm after a verified duplicate. Allow one intervening edit and its
    // duplicate, then stop probing if new captures keep changing.
    private(set) var nativeProbeBudget = 0
    private var previous: Bitmap?
    private var scratch: Bitmap?
    private var lastRasterChange: TimeInterval?
    var retainedScratchBytes: Int { scratch.map { $0.rowBytes * $0.height } ?? 0 }
    var retainedReferenceCanvasBytes: Int { previous?.reusable.map { $0.rowBytes * $0.height } ?? 0 }
    private var cursor: Cursor?
    private var cache = Cache()
    var retainedTileBytes: Int { cache.slots.reduce(0) { $0 + $1.data.count } }
    private let dictionary: Bool
    private var regionBasis: PCRegionBasis?
    private var patchBudget = 0
    private var repair: Repair?
    private var rateKbps: Int
    private var strategy: PCStrategy
    private var motionWindow: ClosedRange<TimeInterval>?
    private var lastSmoothVideo: TimeInterval?
    private var tileRunBegan: TimeInterval?
    private struct ScrollCheck {
        let at: TimeInterval
        let scroll: Scroll?
    }
    private var videoScrollCheck: ScrollCheck?
    private var committedScroll: ScrollCheck?
    private var videoEncoder: MacVideoEncoder?
    // One rejected source is enough to prefer our own pool for this session.
    private var acceptsCapturedVideo = true
    // One short-lived hardware session after a quiet repair or credit miss. The viewer
    // may have discarded every video reference, so require an IDR on reuse.
    private static let standbySeconds: TimeInterval = 3
    // One producer initializes a private encoder. Only the owning actor may
    // consume it, once, after the task has returned and the slot is rechecked.
    private struct Primed: @unchecked Sendable { let encoder: MacVideoEncoder }
    private enum Standby {
        case ready(MacVideoEncoder)
        case creditMiss(MacVideoEncoder)
        case preparing(Task<Primed?, Never>)

        func cancel() {
            if case .preparing(let task) = self { task.cancel() }
        }
    }
    private var standby: (source: Standby, since: TimeInterval, expiry: Task<Void, Never>)? {
        didSet {
            oldValue?.expiry.cancel()
            oldValue?.source.cancel()
        }
    }
    private let submitVideo: MacVideoEncoder.Submit
    private let cadence: MacStreamCadence
    private var progressiveResume: Bool

    func releaseUnusedSurfaces() {
        scratch = nil
        standby = nil
    }

    static func strategy(_ requested: PCStrategy, rateKbps: Int) -> PCStrategy {
        rateKbps >= 1024 ? requested : .office
    }

    init(rateKbps: Int = 4096, strategy: PCStrategy = .office, dictionary: Bool = false,
         regions: Bool = false, cadence: MacStreamCadence = .standard,
         resumeAckMS: Double? = nil,
         submitVideo: @escaping MacVideoEncoder.Submit = MacVideoEncoder.submit) {
        self.submitVideo = submitVideo
        self.cadence = cadence
        progressiveResume = dictionary && !regions && (resumeAckMS ?? 0) >= 180
        self.dictionary = dictionary
        if regions && dictionary { regionBasis = PCRegionBasis() }
        self.rateKbps = rateKbps
        self.strategy = Self.strategy(strategy, rateKbps: rateKbps)
    }

    deinit {
        standby?.expiry.cancel()
        standby?.source.cancel()
    }

    /// Use the existing short-lived standby slot after the first still desktop.
    /// Return whether preparation was scheduled. No live image or capture closure
    /// crosses to the worker. A slow first VT submit must not stall the sampler.
    func prepareFirstMotion(at now: TimeInterval) -> Bool {
        guard !Task.isCancelled, cadence == .smooth, strategy == .auto, dictionary, regionBasis == nil,
              rateKbps >= 4096, videoEncoder == nil, standby == nil, let previous,
              min(previous.width, previous.height) >= 64, previous.width * previous.height <= 1920 * 1080
        else { return false }
        let width = previous.width, height = previous.height
        let task = Task.detached(priority: .utility) { [rateKbps, cadence, submitVideo] () -> Primed? in
            guard !Task.isCancelled,
                  let encoder = try? MacVideoEncoder(width: width, height: height, rateKbps: rateKbps,
                      extendedGroup: true, cadence: cadence, requireHardware: true, submitFrame: submitVideo),
                  !Task.isCancelled, (try? encoder.prepareIndependentStart()) != nil, !Task.isCancelled
            else { return nil }
            return Primed(encoder: encoder)
        }
        park(.preparing(task), at: now)
        return true
    }

    private func park(_ source: Standby, at now: TimeInterval) {
        // Release even when a static capture source stops producing frames.
        // The task holds neither the encoder nor its owner across the sleep.
        let expiry = Task { [weak self] in
            do { try await Task.sleep(for: .seconds(Self.standbySeconds)) } catch { return }
            await self?.expireStandby()
        }
        standby = (source, now, expiry)
    }

    private func expireStandby() {
        // Check after the actor hop in case a newer allocation replaced it.
        if !Task.isCancelled { standby = nil }
    }

    private func restartHardware(_ bitmap: Bitmap, at now: TimeInterval,
                                 anticipated: Bool) async throws -> MacVideoEncoder.Picture? {
        guard let slot = standby, (0..<Self.standbySeconds).contains(now - slot.since) else { return nil }
        let encoder: MacVideoEncoder
        switch slot.source {
        case .ready(let existing):
            guard anticipated else { return nil }
            encoder = existing
        case .creditMiss(let existing):
            // A previously active stream already selected video again.
            // A forced IDR must replace the picture the viewer never saw.
            encoder = existing
        case .preparing(let task):
            // Join only when this very frame already requires a new encoder.
            // Cursor, COPY, tiles, JPEG and duplicate checks never wait on VT.
            let prepared = await task.value
            try Task.checkCancellation()
            guard case .preparing(let current) = standby?.source, task == current,
                  !task.isCancelled, let prepared else { return nil }
            encoder = prepared.encoder
        }
        standby = nil
        // A dropped or non-IDR restart must fall back to a fresh encoder.
        guard let key = try? encoder.encode(bitmap.independentCanvas(), restart: true) else { return nil }
        videoEncoder = encoder
        return key
    }

    private func newBatch() -> Batch {
        Batch(cache: cache, dictionary: dictionary, sent: regionBasis == nil ? nil : [])
    }

    /// Account for exactly the patches that fit on the wire. A rejected
    /// speculative encode must not make any tile eligible as background.
    private func commit(_ batch: Batch, scroll: Scroll? = nil) {
        cache = batch.cache
        guard let regions = batch.sent else { return }
        if let scroll {
            let p = scroll.destination
            regionBasis?.copied(sx: p.x, sy: p.y + scroll.offset, dx: p.x, dy: p.y,
                                width: p.width, height: p.height)
        }
        for p in regions {
            regionBasis?.repaired(x: p.x, y: p.y, width: p.width, height: p.height)
        }
        regionBasis?.completedTiles()
    }

    /// Keep the viewer's exact tile references and the original repair allowance.
    /// A bitrate change on an AVC stream requires a new independently decodable picture.
    func reconfigure(rate: PCDisplayRate, strategy requested: PCStrategy) {
        let next = Self.strategy(requested, rateKbps: rate.rawValue)
        guard rate.rawValue != rateKbps || next != strategy else { return }
        rateKbps = rate.rawValue
        strategy = next
        motionWindow = nil
        lastSmoothVideo = nil
        tileRunBegan = nil
        videoScrollCheck = nil
        committedScroll = nil
        videoEncoder = nil
        standby = nil
        if let remaining = repair?.remainingBytes {
            repair?.remainingBytes = min(remaining, 4 * rateKbps * 125)
        }
    }

    /// Finishing a scan does not make skipped photographs lossless.
    /// Keep their source map for COPY, without buying another repair pass.
    private func saveRepair(_ plan: Repair) {
        if plan.next < plan.pending.count, plan.remainingBytes >= 40 {
            repair = plan
        } else if plan.pending.contains(true) {
            repair = plan
            repair?.remainingBytes = 0
        } else {
            repair = nil
        }
    }

    /// A blinking caret or animated icon should not hold the whole page at JPEG quality.
    /// Append only after all current changes fit. No extra packet, capture or byte credit.
    private func restoreBackground(_ bitmap: Bitmap, to batch: inout Batch, at now: TimeInterval,
                                   lastInput: TimeInterval?, limit: Int) throws {
        guard var plan = repair, plan.remainingBytes > 0 else { return }
        guard let since = plan.quietSince else {
            repair?.quietSince = now
            return
        }
        guard now - max(since, lastInput ?? since) >= 0.5 else { return }
        let initial = batch.body.count
        let ceiling = min(limit, rateKbps * 125 / cadence.rawValue - 24,
                          initial + min(6144, plan.remainingBytes))
        guard ceiling >= initial + 16 else { return }
        // A photographic tile too large for this packet remains eligible for
        // ordinary idle repair. Don't retry it on every frame of an animation.
        plan.sparseNext = max(plan.sparseNext, plan.next)
        let end = min(plan.sparseNext + 32, plan.pending.count)
        while plan.sparseNext < end {
            let index = plan.sparseNext
            if plan.pending[index] {
                let result = try batch.append(plan.region(index, in: bitmap), from: bitmap, limit: ceiling)
                if result == .full, batch.body.count > initial { break }
                if result == .added { plan.pending[index] = false }
            }
            plan.sparseNext += 1
        }
        plan.remainingBytes -= batch.body.count - initial
        while plan.next < plan.pending.count, !plan.pending[plan.next] { plan.next += 1 }
        saveRepair(plan)
    }

    private func nextRepair(_ bitmap: Bitmap, at now: TimeInterval, lastInput: TimeInterval?,
                            afterScroll: Bool, deltaLimit: Int?) throws -> Batch? {
        guard var plan = repair, plan.remainingBytes > 0 else { return nil }
        guard let since = plan.quietSince else {
            repair?.quietSince = now
            return nil
        }
        let quiet = now - max(since, lastInput ?? since)
        // Normal repairs use up to 100 ms. An early post-scroll packet must
        // fit a single period and leave every normally affordable tile eligible.
        let header = 24, tileCap = 6144
        var budget = min(24 * 1024, rateKbps * 125 / 10, plan.remainingBytes)
        if quiet < (rateKbps <= 512 ? 1.0 : 0.5) {
            let tick = rateKbps * 125 / cadence.rawValue
            guard afterScroll, quiet >= 0.25, deltaLimit == nil, tick >= tileCap + header else { return nil }
            budget = min(budget, tick)
        }
        let limit = budget - header
        // A nearly full window must not make repair permanently skip an otherwise affordable tile.
        if let deltaLimit, limit + 24 > deltaLimit { return nil }
        var batch = newBatch()
        let end = min(plan.next + 64, plan.pending.count)
        while plan.next < end {
            let index = plan.next
            if !plan.pending[index] { plan.next += 1; continue }
            let region = plan.region(index, in: bitmap)
            // Skip costly photographic tiles once. A tile that would fit in a fresh
            // packet stays pending, without publishing its cache ID in this batch.
            let result = try batch.append(region, from: bitmap, limit: limit, tileLimit: min(tileCap, limit))
            if result == .full { break }
            if result == .added { plan.pending[index] = false }
            plan.next += 1
        }
        if batch.count > 0 { plan.remainingBytes -= 24 + batch.body.count }
        saveRepair(plan)
        return batch.count > 0 ? batch : nil
    }

    private static func compress(_ image: CGImage, as type: UTType, quality: Double? = nil,
                                 progressive: Bool = false) throws -> Data {
        let data = NSMutableData()
        guard let destination = CGImageDestinationCreateWithData(data, type.identifier as CFString, 1, nil)
        else { throw PCDecoder.Failure.image }
        var options: [CFString: Any] = [:]
        if let quality { options[kCGImageDestinationLossyCompressionQuality] = quality }
        if progressive { options[kCGImagePropertyJFIFDictionary] = [kCGImagePropertyJFIFIsProgressive: true] }
        CGImageDestinationAddImage(destination, image, options.isEmpty ? nil : options as CFDictionary)
        guard CGImageDestinationFinalize(destination) else { throw PCDecoder.Failure.image }
        return data as Data
    }

    private func preview(_ bitmap: Bitmap, openingDocument: Bool = false) throws -> (jpeg: Data, softened: Bool) {
        guard let image = try bitmap.independentCanvas().makeImage() else { throw PCDecoder.Failure.image }
        // One second of media, including the wire header. Allow 64,000 bytes for
        // the lowest rate and a size-dependent floor for large native canvases.
        // Even a flat 4K progressive JPEG costs about 90 KB on this encoder.
        let w = image.width, h = image.height
        let blocks = ((w + 15) / 16) * ((h + 15) / 16)
        let target = max(rateKbps * 125, 64_000, 8192 + blocks * 13 / 4) - 24
        let ceiling = min(OfficeWire.mediaLimit - 19, rateKbps * 125 * 8 - 24)
        try Task.checkCancellation()
        // The first replacement document blocks input until it arrives. On a
        // slow link use the existing progressive encoder once, with the same
        // quantization and native geometry. Keep subsequent edits on the fast path.
        let compactDocument = openingDocument || (progressiveResume && previous == nil && strategy != .video &&
            rateKbps >= 2048 && (1280 * 720...1920 * 1200).contains(w * h) &&
            bitmap.hasFineStrokes(includingSparseText: true))
        progressiveResume = false
        let normal: Data
        do {
            normal = try Self.compress(image, as: .jpeg, quality: 0.7, progressive: compactDocument)
        } catch where compactDocument {
            // A failed size optimization must not strand a paused viewer.
            try Task.checkCancellation()
            normal = try Self.compress(image, as: .jpeg, quality: 0.7)
        }
        if normal.count <= min(target, ceiling) {
            // The first JPEG is exclusive. A large photographic preview can
            // block the first moving sample for most of a second. Make one
            // native-size alternative, preserving the regular office, text
            // and legacy paths and keeping the original pixels for repair.
            if previous == nil, cadence == .smooth, dictionary, strategy != .office,
               rateKbps >= 4096, normal.count + 24 > rateKbps * 125 / 2, !bitmap.hasFineStrokes() {
                try Task.checkCancellation()
                if let compact = try? Self.compress(image, as: .jpeg, quality: 0.22),
                   compact.count < normal.count * 9 / 10 {
                    return (compact, false)
                }
            }
            return (normal, false)
        }
        // A dense page may exhaust the finite PNG allowance before the last
        // line. Keep some contrast in the very first JPEG at the three low rates.
        let fine = rateKbps <= 1024 && bitmap.hasFineStrokes()
        let textTarget = (rateKbps == 1024 ? 192_000 : 144_000) - 24
        let limit = min(fine ? max(target, textTarget) : target, ceiling)
        if normal.count <= limit { return (normal, false) }

        // Preserve text edges when the original just missed the budget. Avoid
        // repeated full-size quality trials for high-entropy photos and noise.
        var best = (jpeg: normal, softened: false)
        let density = w * h / limit
        var strokeScale: Double?
        if fine || normal.count <= (density < 10 ? 4 : 2) * limit {
            try Task.checkCancellation()
            let quality = fine ? 0.04 : (normal.count <= limit * 11 / 10 ? 0.7 : 0.16)
            let jpeg = try Self.compress(image, as: .jpeg, quality: quality, progressive: true)
            if jpeg.count <= limit { return (jpeg, false) }
            if jpeg.count < best.jpeg.count { best = (jpeg, false) }
            if fine, jpeg.count < limit * 2 {
                let ratio = Double(jpeg.count) / Double(limit)
                strokeScale = ratio <= 1.15 ? 0.75 : (ratio <= 1.32 ? 0.5 : 0.375)
            }
        }

        // Only the temporary preview is filtered. Never feed it back into
        // comparisons, COPY, tile IDs or lossless repair. Bound both the number
        // of retries and the memory retained between independent encodes.
        var full = try Bitmap(width: w, height: h)
        var divisor = min(16, max(2, density / 4))
        for attempt in 0..<4 {
            try Task.checkCancellation()
            let aligned = attempt >= 2
            if aligned { divisor = attempt == 2 ? 32 : 64 }
            let scale = attempt == 0 ? strokeScale : nil
            let jpeg = try autoreleasepool {
                let sw = scale.map { max(1, Int(Double(w) * $0)) } ?? ((w + divisor - 1) / divisor)
                let sh = scale.map { max(1, Int(Double(h) * $0)) } ?? ((h + divisor - 1) / divisor)
                var small = try Bitmap(width: sw, height: sh)
                let smallContext = try small.independentCanvas()
                let fullContext = try full.independentCanvas()
                smallContext.interpolationQuality = .high
                try small.draw(MacDisplayRaster(image: image))
                guard let reduced = smallContext.makeImage() else { throw PCDecoder.Failure.image }
                if aligned {
                    // Flat, JPEG-aligned cells for the tightest budgets. Clip
                    // the last row and column instead of changing wire geometry.
                    let height = small.height * divisor
                    fullContext.interpolationQuality = .none
                    fullContext.draw(reduced, in: CGRect(x: 0, y: h - height,
                        width: small.width * divisor, height: height))
                } else {
                    fullContext.interpolationQuality = scale == nil ? .low : .high
                    try full.draw(MacDisplayRaster(image: reduced))
                }
                guard let smooth = fullContext.makeImage() else { throw PCDecoder.Failure.image }
                return try Self.compress(smooth, as: .jpeg, quality: scale == nil ? 0.12 : 0.04,
                                         progressive: scale != nil || aligned || density >= 40)
            }
            if jpeg.count <= limit { return (jpeg, true) }
            if jpeg.count < best.jpeg.count { best = (jpeg, true) }
            divisor = min(24, max(divisor + 2, divisor * jpeg.count / limit + 1))
        }
        // An OS encoder may ignore progressive output. Prefer a decodable
        // native-size frame over disconnecting, still respecting the hard cap.
        if best.jpeg.count <= ceiling { return best }
        throw PCDecoder.Failure.image
    }

    private static func frame(_ kind: OfficeWire.Kind, sequence: UInt32, width: Int, height: Int,
                              point: Cursor, body: Data, patches: Int = 0, copy: Bool = false,
                              idr: Bool = false, area: PCRegion? = nil) -> Data {
        let extra = area == nil ? 0 : 8
        let version: UInt8 = area == nil ? 1 : (kind == .h264 ? 3 : 2)
        var wire = Data(capacity: 24 + extra + body.count)
        wire.put(UInt32(20 + extra + body.count))
        wire.append(contentsOf: [kind.rawValue, version, kind == .visual || idr ? 3 : 2])
        wire.put(sequence)
        wire.put(UInt16(width))
        wire.put(UInt16(height))
        wire.put(point.x)
        wire.put(point.y)
        wire.append(point.visible ? 1 : 0)
        if let area {
            for n in [area.x, area.y, area.width, area.height] { wire.put(UInt16(n)) }
        }
        if kind != .tiles {
            wire.put(UInt32(body.count))
        } else {
            wire.put(UInt16(copy ? 1 : 0))
            wire.put(UInt16(patches))
        }
        wire.append(body)
        return wire
    }

    /// A pointer observation carries no evidence of a new image. Keep the last
    /// pixel reference, cache and motion history. Never interrupt an AVC chain.
    func encodeCursor(_ sample: HostCursor, sequence: UInt32) throws -> Encoded? {
        try Task.checkCancellation()
        guard videoEncoder == nil, let previous,
              previous.width == sample.width, previous.height == sample.height else { return nil }
        let point = Cursor(sample.position, width: sample.width, height: sample.height)
        guard point != cursor else { return nil }
        let wire = Self.frame(.tiles, sequence: sequence, width: sample.width, height: sample.height,
                              point: point, body: Data())
        cursor = point
        if !cadence.permitsPointerRepair(rateKbps: rateKbps) { repair?.quietSince = nil }
        if let window = motionWindow {
            let charge = Double(wire.count) / Double(rateKbps * 125)
            motionWindow = window.lowerBound...(window.upperBound + charge)
        }
        return Encoded(wire: wire, patches: 0, references: 0, isRepair: false, isScroll: false,
                       hardwareVideo: nil, videoFailed: false, jpegCharge: nil, softened: false, early: .cursor, usedVideoSurface: false)
    }

    func canReusePixels(of picture: HostPicture) -> Bool { previousImage === picture.image }

    func encode(_ picture: HostPicture, sequence: UInt32, at now: TimeInterval = ProcessInfo.processInfo.systemUptime,
                lastInput: TimeInterval? = nil, afterScroll: Bool = false, motionHint: Bool = false,
                deltaLimit: Int? = nil, videoLimit: Int? = nil,
                earlyEdit: Bool = false,
                refreshedVideoLimit: (@MainActor @Sendable () -> Int?)? = nil) async throws -> Encoded? {
        try Task.checkCancellation()
        let w = picture.image.width, h = picture.image.height
        guard (1...4096).contains(w), (1...4096).contains(h), w * h <= 8_847_360
        else { throw PCDecoder.Failure.header }
        if let deltaLimit, deltaLimit < 24 { throw NeedsDrain() }
        if videoLimit != nil && (earlyEdit || deltaLimit == nil) { throw NeedsDrain() }
        if earlyEdit, deltaLimit == nil || videoEncoder != nil { throw NeedsDrain() }
        if previous?.width != w || previous?.height != h {
            guard deltaLimit == nil else { throw NeedsDrain() }
            previous = nil
            previousImage = nil
            nativeProbeBudget = 0
            scratch = nil
            cache = Cache()
            repair = nil
            videoEncoder = nil
            standby = nil
            motionWindow = nil
            lastSmoothVideo = nil
            tileRunBegan = nil
            videoScrollCheck = nil
            committedScroll = nil
        }
        // Do not draw over, or ever put into scratch, the committed reference
        // when the sampler supplies that very same surface for pointer or repair work.
        var reused = canReusePixels(of: picture)
        var verifiedRows = 0
        var nativeChanges: [Region]?
        var bitmap: Bitmap
        // Only an established, full-screen hardware session can borrow its
        // pool. Never stage a region or a size outside the negotiated frame.
        let smoothVideo = cadence == .smooth && dictionary && rateKbps >= 4096
        if videoEncoder != nil || picture.raster.surfaceRowBytes == nil { nativeProbeBudget = 0 }
        if reused, let previous {
            // The capture feed keeps returning the same immutable surface when
            // still. Keep short animation gaps cheap, then release the spare
            // canvas without losing the committed COPY or dictionary reference.
            if scratch != nil, let lastRasterChange, now - lastRasterChange >= 1 {
                scratch = nil
            }
            bitmap = previous
        } else {
            lastRasterChange = now
            let eligible = smoothVideo && regionBasis == nil && w * h >= 1280 * 720
            #if HANDY_VIDEO_TIMING
            let fullVideo = eligible && !picture.forceVideoCopy
            #else
            let fullVideo = eligible
            #endif
            if let previous, videoEncoder == nil, strategy != .video, regionBasis == nil,
               w * h >= 1280 * 720,
               let reference = Bitmap(reading: picture.raster, comparing: previous, changes: &nativeChanges) {
                bitmap = reference
            } else if fullVideo, acceptsCapturedVideo, videoEncoder?.hardware == true,
               let capture = Bitmap(borrowing: picture.raster) {
                bitmap = capture
            } else if fullVideo,
               let surface = videoEncoder?.makeFullSurface(),
               let direct = try? Bitmap(drawing: picture.raster, into: surface) {
                bitmap = direct
            } else {
                bitmap = try scratch ?? Bitmap(width: w, height: h)
                let probe = nativeProbeBudget > 0 ? previous : nil
                if nativeProbeBudget > 0 { nativeProbeBudget -= 1 }
                switch try bitmap.draw(picture.raster, comparing: probe) {
                case .unchanged:
                    guard let probe else { throw PCDecoder.Failure.image }
                    bitmap = probe
                    reused = true
                    nativeProbeBudget = 2
                    previousImage = picture.image
                case .copied(let count):
                    verifiedRows = count
                }
            }
        }
        let captureInput = bitmap.mapping?.usage == .capture
        // Pointer comparisons borrow the mapped storage until this sample is complete.
        defer { withExtendedLifetime(bitmap) {} }
        // A newer capture can contain exactly the committed pixels. After a
        // full comparison the feed may keep returning that immutable image.
        // Keep the committed bitmap and predictor. Only the weak image
        // identity changes. Recycle the comparison buffer as before.
        func rememberIdenticalSurface() {
            guard !reused else { return }
            if videoEncoder == nil, picture.raster.surfaceRowBytes != nil { nativeProbeBudget = 2 }
            previousImage = picture.image
            scratch = bitmap.reusable
        }

        let point = Cursor(picture.cursor, width: w, height: h)
        // A dragged window can briefly look like COPY or a strip of tiles.
        // Hold briefly before switching back to sustained COPY. Small
        // edits still use lossless tiles immediately. Commit only on send.
        let recentVideo = smoothVideo && lastSmoothVideo.map { (0..<0.25).contains(now - $0) } == true
        var tileCandidate: TimeInterval?
        let scrollCheck = recentVideo && strategy == .auto && regionBasis == nil ? videoScrollCheck : nil
        var nextCheck: ScrollCheck?

        // A small moving pane often travels vertically for a few frames
        // while turning. Give it longer than a full-page scroll before
        // discarding the video predictor and paying for another IDR.
        func hold(_ scroll: Scroll) -> TimeInterval {
            let p = scroll.destination
            return p.width * p.height < w * h / 2 ? 0.20 : 0.10
        }
        func sustained(_ scroll: Scroll) -> Bool {
            let delay = hold(scroll)
            guard let check = scrollCheck, let prior = check.scroll,
                  hold(prior) == delay, (delay..<0.25).contains(now - check.at) else { return false }
            // Two vertical samples can bracket a sideways window drag. A
            // scrolling document may vary in width, but both edges of the
            // moving pane should not have translated together.
            let a = prior.destination, b = scroll.destination
            let left = b.x - a.x, right = left + b.width - a.width
            return min(left, right) <= 4 && max(left, right) >= -4
        }
        func keepPredictor(scroll: Scroll? = nil) -> Bool {
            let delay = scroll.map(hold) ?? 0.10
            if let scroll, sustained(scroll) { return false }
            let began = tileRunBegan ?? now
            guard videoEncoder != nil, recentVideo, (0..<delay).contains(now - began) else { return false }
            tileCandidate = began
            return true
        }

        func localArea() -> PCRegion? {
            guard strategy == .auto, let previous, let basis = regionBasis, basis.established else { return nil }
            return bitmap.damage(from: previous, basis: basis)
        }

        func packet(_ kind: OfficeWire.Kind, body: Data, patches: Int = 0, references: Int = 0,
                    isRepair: Bool = false, scroll: Scroll? = nil, idr: Bool = false,
                    videoFailed: Bool = false, softened: Bool = false, area: PCRegion? = nil) -> Encoded {
            let wire = Self.frame(kind, sequence: sequence, width: w, height: h, point: point, body: body,
                                  patches: patches, copy: scroll != nil, idr: idr, area: area)
            if kind != .tiles {
                cache = Cache()
                if let area { regionBasis?.damaged(area) }
                else { regionBasis?.reset(width: w, height: h) }
                repair = Repair(width: w, height: h, rateKbps: rateKbps, area: area)
            }
            // Both viewers must be able to discard the AVC predictor on any non-video frame.
            if isRepair, smoothVideo, strategy == .auto, regionBasis == nil,
               let videoEncoder, videoEncoder.hardware == true {
                park(.ready(videoEncoder), at: now)
            }
            if kind != .h264 { videoEncoder = nil }
            if kind != .tiles { standby = nil }
            tileRunBegan = kind == .h264 ? tileCandidate : nil
            videoScrollCheck = kind == .h264 ? nextCheck : nil
            committedScroll = scroll.map { ScrollCheck(at: now, scroll: $0) }
            if kind == .h264, smoothVideo { lastSmoothVideo = now }
            if kind == .visual { lastSmoothVideo = nil }
            let charge = Double(wire.count) / Double(rateKbps * 125)
            // Time deliberately spent pacing the last full update is not idle
            // desktop time. A fresh IDR starts motion even before a second capture.
            // A high-entropy first preview can already cost most of a
            // second. When the next capture also has large motion, avoid a
            // second preview. A small edit, scroll or idle pause still exits.
            let costlyStart = smoothVideo && previous == nil && charge >= 0.20
            motionWindow = kind != .tiles && (previous != nil || costlyStart || kind == .h264)
                ? now...(now + charge + 0.5) : nil
            if !reused {
                scratch = bitmap.readOnly ? nil : previous?.reusable
                previous = bitmap
                previousImage = picture.image
            }
            cursor = point
            let onSurface = kind == .h264 && area == nil && !reused && bitmap.mapping?.usage == .reference
            let frame = Encoded(wire: wire, patches: patches, references: references, isRepair: isRepair,
                           isScroll: scroll != nil, hardwareVideo: videoEncoder?.hardware, videoFailed: videoFailed,
                           jpegCharge: kind == .visual ? charge : nil, softened: softened, early: earlyEdit ? .edit : nil,
                           usedVideoSurface: onSurface && !captureInput, usedCaptureSurface: onSurface && captureInput,
                           repeatedScrollScan: scroll?.exposedRows)
            #if HANDY_VIDEO_TIMING
            var measured = frame
            measured.trial = videoEncoder?.trial
            measured.processed = picture.processed
            return measured
            #else
            return frame
            #endif
        }

        if let videoLimit {
            // Only an existing predictor may continue an outstanding H-only group.
            // If the picture stops moving or becomes a small edit, resample after
            // the ACK instead of interleaving a cache or repair with rejected H data.
            guard let previous, let encoder = videoEncoder else { throw NeedsDrain() }
            if let changes = reused ? [] : bitmap.changes(from: previous, skipping: verifiedRows) {
                // Two captures can straddle a delayed source refresh. Suppress
                // the duplicate without advancing the predictor or its repair plan.
                if changes.isEmpty, point == cursor {
                    rememberIdenticalSurface()
                    return nil
                }
                guard changes.count > 4 && keepPredictor() else { throw NeedsDrain() }
            } else if recentVideo, strategy == .auto, regionBasis == nil {
                // An ACK can stay one frame behind indefinitely. Give a
                // sustained scroll a way out of this H-only group. At most
                // ten probes per second, none on a video-only preference.
                if let scrollCheck, (0..<(scrollCheck.scroll.map(hold) ?? 0.10)).contains(now - scrollCheck.at) {
                    nextCheck = scrollCheck
                } else {
                    let scroll = bitmap.scroll(from: previous).flatMap {
                        bitmap.residuals(from: previous, after: $0) != nil ? $0 : nil
                    }
                    // Never send COPY while an H picture is unacknowledged.
                    // Drain first, then recheck the pixels and byte limit.
                    if let scroll, sustained(scroll) { throw NeedsDrain() }
                    nextCheck = ScrollCheck(at: now, scroll: scroll)
                }
            }
            let area = localArea()
            let picture: MacVideoEncoder.Picture
            do {
                picture = try bitmap.compress(encoder, area: area, reused: reused)
            } catch let drop as MacVideoEncoder.Dropped {
                if !reused { scratch = bitmap.reusable }
                throw drop
            } catch {
                if bitmap.mapping?.usage == .capture { acceptsCapturedVideo = false }
                videoEncoder = nil
                throw NeedsDrain()
            }
            let bytes = picture.body.count + (area == nil ? 24 : 32)
            if bytes > videoLimit {
                // An ACK can retire older pictures while VideoToolbox is busy.
                // Recheck once. Never queue, wait for, or retry the rejected bytes.
                let room = await refreshedVideoLimit?()
                guard videoEncoder === encoder else { throw NeedsDrain() }
                guard !Task.isCancelled, let room, bytes <= room else {
                    videoEncoder = nil
                    if !Task.isCancelled, smoothVideo, regionBasis == nil, encoder.hardware == true {
                        park(.creditMiss(encoder), at: now)
                    }
                    throw NeedsDrain()
                }
            }
            return packet(.h264, body: picture.body, idr: picture.idr, area: area)
        }

        let limit = min(patchBudget, (deltaLimit ?? Int.max) - 24)
        // A dragged textured edge can occupy just a handful of tiles yet
        // cost several frame periods. Do not leave a live predictor for a
        // multi-tile or COPY packet that cannot sustain the current cadence.
        // Keep isolated edits lossless, even for a noisy individual tile.
        let motionLimit = recentVideo && videoEncoder != nil
            ? min(limit, rateKbps * 125 / cadence.rawValue - 24) : limit
        func scrollPacket(from prior: Bitmap, replacing tileCount: Int? = nil) throws -> Encoded? {
            let hint = committedScroll.flatMap { previous in
                cadence == .smooth && !recentVideo && (0..<0.12).contains(now - previous.at)
                    ? previous.scroll : nil
            }
            guard let scroll = bitmap.scroll(from: prior, hint: hint) else { return nil }
            if tileCount != nil, repair?.needsSourceRepair(scroll) == true { return nil }
            guard let regions = bitmap.residuals(from: prior, after: scroll) else { return nil }
            // With an affordable ordinary update, require a clear saving
            // before allocating a second batch or displacing cache entries.
            if let tileCount, regions.count * 2 > tileCount { return nil }
            try Task.checkCancellation()
            var batch = newBatch()
            let p = scroll.destination
            for n in [p.x, p.y + scroll.offset, p.x, p.y, p.width, p.height] {
                batch.body.put(UInt16(n))
            }
            for region in regions {
                if try batch.append(region, from: bitmap, limit: motionLimit) != .added { break }
            }
            if batch.count == regions.count, batch.body.count <= motionLimit, !keepPredictor(scroll: scroll) {
                commit(batch, scroll: scroll)
                repair?.moved(scroll)
                return packet(.tiles, body: batch.body, patches: batch.count, references: batch.references,
                              scroll: scroll)
            }
            return nil
        }
        func damage(from previous: Bitmap) -> [Region]? {
            if reused { return [] }
            return bitmap.readOnly ? nativeChanges : bitmap.changes(from: previous, skipping: verifiedRows)
        }
        if let previous, let regions = damage(from: previous) {
            // A cursor on an unchanged page is not desktop motion. At 60 Hz share
            // only the remainder of this tick with the pending lossless scan.
            let pointerRepair = cadence.permitsPointerRepair(rateKbps: rateKbps)
            if regions.isEmpty {
                rememberIdenticalSurface()
                // A speculative capture cannot start repairs or replace a cursor packet.
                if earlyEdit { return nil }
                if point != cursor {
                    if pointerRepair, (repair?.remainingBytes ?? 0) > 0 {
                        var batch = newBatch()
                        try restoreBackground(bitmap, to: &batch, at: now, lastInput: lastInput, limit: limit)
                        if batch.count > 0 {
                            commit(batch)
                            return packet(.tiles, body: batch.body, patches: batch.count,
                                          references: batch.references, isRepair: true)
                        }
                    } else { repair?.quietSince = nil }
                    return packet(.tiles, body: Data())
                }
                guard let batch = try nextRepair(bitmap, at: now, lastInput: lastInput,
                                                 afterScroll: afterScroll, deltaLimit: deltaLimit) else { return nil }
                commit(batch)
                return packet(.tiles, body: batch.body, patches: batch.count, references: batch.references, isRepair: true)
            }
            if earlyEdit, regions.count > 8 { throw NeedsDrain() }
            if regions.count <= 4 || !keepPredictor() {
                // A narrow scrolling pane can still fit in 64 tiles. Keep
                // small edits, early input and the live video predictor cheap.
                if !earlyEdit, !recentVideo, regions.count >= 12,
                   let first = regions.first, let last = regions.last, last.y - first.y >= 192,
                   let result = try scrollPacket(from: previous, replacing: regions.count) {
                    return result
                }
                var batch = newBatch()
                let tileLimit = regions.count <= 4 ? limit : motionLimit
                for p in regions {
                    if try batch.append(p, from: bitmap, limit: tileLimit) != .added { break }
                }
                if batch.count == regions.count {
                    // PC clients without dict-v1 (including Android) still support
                    // PNG repairs. A blinking caret should not hold the rest of
                    // a 60 Hz desktop at JPEG quality until the animation stops.
                    let sparse = (dictionary || cadence == .smooth) && rateKbps >= 1024 &&
                        !earlyEdit && (point == cursor || pointerRepair) && regions.count <= 4
                    if !sparse && (earlyEdit || point != cursor || regions.count > 1) { repair?.quietSince = nil }
                    repair?.covered(regions)
                    if sparse {
                        try restoreBackground(bitmap, to: &batch, at: now, lastInput: lastInput, limit: limit)
                    }
                    commit(batch)
                    return packet(.tiles, body: batch.body, patches: batch.count, references: batch.references)
                }
            }
        } else if !earlyEdit, let previous, let result = try scrollPacket(from: previous) {
            return result
        }

        guard deltaLimit == nil else { throw NeedsDrain() }
        // A large first JPEG followed by a second full refresh can block
        // movement for several hundred ms. A negotiated full HD canvas can
        // start with a self-contained H1. Keep text, cheap previews, legacy
        // peers, region streams, resizes and decoder recovery on JPEG.
        var initial: (jpeg: Data, softened: Bool)?
        var startAVC = false
        if previous == nil, sequence == 1, smoothVideo, regionBasis == nil,
           strategy != .office, min(w, h) >= 64, (1280 * 720...1920 * 1080).contains(w * h) {
            if strategy == .video {
                startAVC = true
            } else {
                // Debit the actual opening JPEG. Keep dense text out of
                // AVC, and compare sparse text against the same byte limit
                // as other candidate previews. Reuse the chosen preview.
                let dense = bitmap.hasFineStrokes()
                let compact = strategy == .auto && rateKbps == 4096 &&
                    (dense || bitmap.hasFineStrokes(includingSparseText: true))
                if !dense || compact {
                    let candidate = try preview(bitmap, openingDocument: compact)
                    initial = candidate
                    startAVC = !dense && candidate.jpeg.count + 24 >= rateKbps * 125 / 5
                }
            }
        }
        var videoFailed = false
        // Windows starts in auto. Keep isolated page changes on JPEG and wait for a
        // second full change within half a second of the next sampling opportunity.
        // A short tile interlude invalidates the predictor but does not
        // require an extra JPEG before the new independently decodable IDR.
        let repeated = motionWindow?.contains(now) == true || recentVideo
        // A confirmed gesture may spare a costly full JPEG before the first
        // independently decodable frame. COPY, patches, pending writes and
        // explicitly selected office mode still take precedence.
        let anticipated = motionHint && smoothVideo && regionBasis == nil
        let useAVC = strategy == .video || (strategy == .auto && (repeated || anticipated))
        if startAVC || (previous != nil && min(w, h) >= 64 && useAVC) {
            if standby != nil, let key = try await restartHardware(bitmap, at: now, anticipated: anticipated) {
                return packet(.h264, body: key.body, idr: key.idr)
            }
            standby = nil
            func startVideo() throws -> MacVideoEncoder {
                try MacVideoEncoder(width: w, height: h, rateKbps: rateKbps, extendedGroup: dictionary,
                                    cadence: cadence, submitFrame: submitVideo)
            }
            do {
                let encoder = try videoEncoder ?? startVideo()
                let area = localArea()
                let picture = try bitmap.compress(encoder, area: area, reused: reused)
                videoEncoder = encoder
                if startAVC {
                    // Delta packing normally inherits its limit from the JPEG.
                    patchBudget = min(128 * 1024, max(16 * 1024, picture.body.count))
                }
                return packet(.h264, body: picture.body, idr: picture.idr, area: area)
            } catch let drop as MacVideoEncoder.Dropped {
                if !reused { scratch = bitmap.reusable }
                throw drop
            } catch {
                // Never send a later P-picture after dropping a reference, even for an oversized IDR.
                videoEncoder = nil
                if let usage = bitmap.mapping?.usage {
                    // A driver can reject an external surface even if it accepts
                    // the same BGRA format in its own pool. The mapping may be
                    // unlocked. Redraw from the source and restart exactly once.
                    let retry = usage == .capture
                    if retry { acceptsCapturedVideo = false }
                    bitmap = try Bitmap(width: w, height: h)
                    try bitmap.draw(picture.raster)
                    if retry, let own = try? startVideo(),
                       let independent = try? own.encode(bitmap.independentCanvas()), independent.idr {
                        videoEncoder = own
                        return packet(.h264, body: independent.body, idr: true)
                    }
                }
                // No reference has been sent on a failed first attempt.
                // Allow a normal transition after the independent JPEG.
                if !startAVC {
                    strategy = .office
                    videoFailed = true
                }
            }
        }
        if !videoFailed, let area = localArea(),
           let crop = try bitmap.independentCanvas().makeImage()?.cropping(to: area.rect) {
            try Task.checkCancellation()
            let jpeg = try Self.compress(crop, as: .jpeg, quality: 0.7)
            if jpeg.count <= min(OfficeWire.mediaLimit - 27, rateKbps * 125 - 32) {
                patchBudget = min(128 * 1024, max(16 * 1024, jpeg.count))
                return packet(.visual, body: jpeg, area: area)
            }
        }
        let (jpeg, softened) = try initial ?? preview(bitmap)
        // Allow a single high-entropy tile even on a plain desktop. Bound larger updates
        // by the last full frame and an absolute limit to avoid long bursts on slow links.
        patchBudget = min(128 * 1024, max(16 * 1024, jpeg.count))
        return packet(.visual, body: jpeg, videoFailed: videoFailed, softened: softened)
    }
}
#endif
