// Mac-only synthetic study. The shipping decoder never imports this file.
import Accelerate
import CoreGraphics
import CryptoKit
import Foundation
import VideoToolbox

enum LabError: Error { case invalid, thermal, sample, mismatch, transfer(OSStatus), image(OSStatus) }
@MainActor private var sceneClock = 0.0
@MainActor func labClock() -> Double { sceneClock }

/// Used by the temporary copy of PCVideoDecoder in build.py.
final class StudyOutput {
    enum Kind: String { case reference, serial, transfer, native, direct }
    private let kind: Kind
    private var session: VTPixelTransferSession?
    private var pool: CVPixelBufferPool?
    private let space = CGColorSpaceCreateDeviceRGB()
    private let limit = [kCVPixelBufferPoolAllocationThresholdKey: 4] as CFDictionary

    init(_ kind: Kind) { self.kind = kind }
    deinit { if let session { VTPixelTransferSessionInvalidate(session) } }

    var format: OSType {
        kind == .native ? kCVPixelFormatType_32BGRA : kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange
    }
    var planes: Int { kind == .native ? 0 : 2 }
    var flags: vImage_Flags { vImage_Flags(kind == .serial ? kvImageDoNotTile : kvImageNoFlags) }

    private func converted(_ pixels: CVPixelBuffer) throws -> CVPixelBuffer {
        if session == nil {
            let spec: [CFString: Any] = [
                kCVPixelBufferWidthKey: CVPixelBufferGetWidth(pixels),
                kCVPixelBufferHeightKey: CVPixelBufferGetHeight(pixels),
                kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_32BGRA,
                kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary
            ]
            guard VTPixelTransferSessionCreate(allocator: nil, pixelTransferSessionOut: &session) == noErr,
                  let session,
                  VTSessionSetProperty(session, key: kVTPixelTransferPropertyKey_RealTime,
                                       value: kCFBooleanTrue) == noErr,
                  CVPixelBufferPoolCreate(nil, nil, spec as CFDictionary, &pool) == kCVReturnSuccess
            else { throw LabError.invalid }
        }
        var result: CVPixelBuffer?
        guard let session, let pool,
              CVPixelBufferPoolCreatePixelBufferWithAuxAttributes(nil, pool, limit, &result) == kCVReturnSuccess,
              let result else { throw LabError.invalid }
        let status = VTPixelTransferSessionTransferImage(session, from: pixels, to: result)
        guard status == noErr else { throw LabError.transfer(status) }
        return result
    }

    func image(_ pixels: CVPixelBuffer, fallback: (CVPixelBuffer) throws -> CGImage) throws -> CGImage {
        if kind == .reference || kind == .serial { return try fallback(pixels) }
        if kind != .native {
            CVBufferSetAttachment(pixels, kCVImageBufferYCbCrMatrixKey, kCVImageBufferYCbCrMatrix_ITU_R_601_4,
                                  .shouldPropagate)
        }
        let src = kind == .transfer ? try converted(pixels) : pixels
        CVBufferSetAttachment(src, kCVImageBufferCGColorSpaceKey, space, .shouldPropagate)
        var result: CGImage?
        let status = VTCreateCGImageFromCVPixelBuffer(src, options: nil, imageOut: &result)
        guard status == noErr, let result, result.width == CVPixelBufferGetWidth(pixels),
              result.height == CVPixelBufferGetHeight(pixels) else { throw LabError.image(status) }
        return result
    }
}

@main @MainActor
private enum ColorStudy {
    static let w = 1920, h = 1080, count = 240, warmup = 12, period = 1000.0 / 60
    static let folder = URL(fileURLWithPath: CommandLine.arguments[0]).standardizedFileURL.deletingLastPathComponent()

    static func now() -> Double { Double(clock_gettime_nsec_np(CLOCK_UPTIME_RAW)) / 1e6 }

    static func checkThermals() throws {
        switch ProcessInfo.processInfo.thermalState {
        case .nominal, .fair: return
        default: throw LabError.thermal
        }
    }

    static func wait(until deadline: Double) {
        let ms = deadline - now()
        if ms > 0 { Thread.sleep(forTimeInterval: ms / 1000) }
    }

    static func canvas() throws -> CGContext {
        let info = CGImageAlphaInfo.noneSkipFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue
        guard let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                                  space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: info),
              ctx.bytesPerRow == w * 4, ctx.data != nil else { throw LabError.invalid }
        ctx.setBlendMode(.copy)
        ctx.interpolationQuality = .none
        return ctx
    }

    static func paint(_ image: CGImage, in ctx: CGContext) {
        ctx.draw(image, in: CGRect(x: 0, y: 0, width: w, height: h))
        ctx.flush()
    }

    static func capture(_ scene: Pictures, index: Int, into ctx: CGContext) throws {
        sceneClock = (Double(index + 1) + 0.25) / 60
        let image = try scene.capture().image
        if try !MacFrameEncoder.copyNativeBGRA(image, into: ctx) { paint(image, in: ctx) }
    }

    static func prepare(_ scene: String, at path: URL) throws {
        let pictures = try Pictures(folder, scene)
        let encoder = try MacVideoEncoder(width: w, height: h, rateKbps: 4096,
                                          extendedGroup: true, cadence: .smooth)
        guard encoder.hardware == true else { throw LabError.invalid }
        _ = try pictures.capture()
        let input = try canvas()
        var units = [Data]()
        let start = now()
        for index in 0..<(count + warmup) {
            try checkThermals()
            wait(until: start + Double(index) * period)
            try autoreleasepool {
                try capture(pictures, index: index, into: input)
                units.append(try encoder.encode(input).body)
            }
        }
        let coder = PropertyListEncoder()
        coder.outputFormat = .binary
        let data = try coder.encode(units)
        try data.write(to: path, options: .withoutOverwriting)
        print("units=\(units.count) bytes=\(data.count)", SHA256.hash(data: data))
    }

    // Equality checks and quality calculations stay out of the timing loop.
    // Rotate the sample phase so that all 16 positions participate uniformly.
    @MainActor struct Quality {
        var squared: Int64 = 0, edgeSquared: Int64 = 0
        var large = 0, largeEdges = 0, pixels = 0, edges = 0
        var digest = SHA256()

        mutating func sample(_ original: CGContext, _ actual: CGContext, index: Int) {
            let a = original.data!.assumingMemoryBound(to: UInt8.self)
            let b = actual.data!.assumingMemoryBound(to: UInt8.self)
            var rgb = [UInt8](repeating: 0, count: w * h * 3 / 16)
            var cursor = 0
            defer { withExtendedLifetime((original, actual)) {} }
            for y in stride(from: (index / 4) % 4, to: h, by: 4) {
                for x in stride(from: index % 4, to: w, by: 4) {
                    let off = (y * w + x) * 4
                    let nextX = off + (x + 1 < w ? 4 : -4)
                    let nextY = off + (y + 1 < h ? w * 4 : -w * 4)
                    var delta = 0, contrast = 0, error = 0
                    for c in 0..<3 {
                        let raw = Int(a[off + c])
                        let gap = abs(raw - Int(b[off + c]))
                        error += gap * gap
                        delta = max(delta, gap)
                        contrast = max(contrast, abs(raw - Int(a[nextX + c])), abs(raw - Int(a[nextY + c])))
                        rgb[cursor] = b[off + c]
                        cursor += 1
                    }
                    squared += Int64(error)
                    if delta > 14 { large += 1 }
                    if contrast >= 48 {
                        edges += 1
                        edgeSquared += Int64(error)
                        if delta > 14 { largeEdges += 1 }
                    }
                    pixels += 1
                }
            }
            rgb.withUnsafeBytes { digest.update(bufferPointer: $0) }
        }

        func report() throws {
            guard pixels == w * h / 16 * count, edges > 0 else { throw LabError.sample }
            func db(_ sq: Int64, _ n: Int) -> Double { 10 * log10(65025 * 3 * Double(n) / Double(sq)) }
            print("psnr=\(db(squared, pixels)) above14=\(large)/\(pixels)",
                  "edgePSNR=\(db(edgeSquared, edges)) edge14=\(largeEdges)/\(edges)", digest.finalize())
        }
    }

    static func quality(_ decoder: PCVideoDecoder, _ scene: String, _ units: [AVCAccessUnit]) throws {
        let pictures = try Pictures(folder, scene)
        _ = try pictures.capture()
        let original = try canvas(), actual = try canvas()
        var result = Quality()
        for i in 0..<count {
            try checkThermals()
            let end = now() + period
            try autoreleasepool {
                let image = try decoder.decode(units[i], width: w, height: h)
                try capture(pictures, index: i, into: original)
                paint(image, in: actual)
                result.sample(original, actual, index: i + 1)
            }
            wait(until: end)
        }
        try result.report()
    }

    static func checkSerial(_ decoder: PCVideoDecoder, _ units: [AVCAccessUnit]) throws {
        let base = try PCVideoDecoder(unit: units[0], width: w, height: h)
        let a = try canvas(), b = try canvas()
        for unit in units {
            try checkThermals()
            let end = now() + period
            try autoreleasepool {
                paint(try base.decode(unit, width: w, height: h), in: a)
                paint(try decoder.decode(unit, width: w, height: h), in: b)
                // The padding channel of noneSkipFirst is undefined.
                let x = a.data!.assumingMemoryBound(to: UInt32.self)
                let y = b.data!.assumingMemoryBound(to: UInt32.self)
                defer { withExtendedLifetime((a, b)) {} }
                if memcmp(x, y, w * h * 4) != 0 {
                    for i in 0..<(w * h) where (x[i] ^ y[i]) & 0x00ff_ffff != 0 {
                        throw LabError.mismatch
                    }
                }
            }
            wait(until: end)
        }
        guard base.hardware == true else { throw LabError.invalid }
        print("matchingRGB=\(units.count)")
    }

    static func measure(_ decoder: PCVideoDecoder, _ units: [AVCAccessUnit], draw: Bool) throws {
        let target = try canvas()
        var ring = [CGImage?](repeating: nil, count: 2)
        var durations = [Double](), conversion = [Double](), painting = [Double]()
        var late = 0, first = controllerUsage()
        let start = now()
        for (i, unit) in units.enumerated() {
            try checkThermals()
            let due = start + Double(i) * period
            wait(until: due)
            if i == warmup { first = controllerUsage() }
            try autoreleasepool {
                let begin = now()
                let image = try decoder.decode(unit, width: w, height: h)
                let ready = now()
                ring[i % ring.count] = image
                if draw { paint(image, in: target) }
                let end = now()
                guard let stats = decoder.timing else { throw LabError.invalid }
                if i >= warmup {
                    durations.append(end - begin)
                    conversion.append(stats.conversion * 1000)
                    if draw { painting.append(end - ready) }
                    if end - due > period { late += 1 }
                }
            }
        }
        let last = controllerUsage()
        guard ring.allSatisfy({ $0 != nil }), durations.count == count,
              first.cycles > 0, last.cycles > first.cycles, last.instructions > first.instructions,
              last.cpu_us > first.cpu_us, last.energy_nj > first.energy_nj,
              last.pcycles >= first.pcycles else { throw LabError.invalid }
        func avg(_ x: [Double]) -> Double { x.reduce(0, +) / Double(count) }
        let p95 = durations.sorted()[Int(ceil(Double(count) * 0.95)) - 1]
        let cpu = Double(last.cpu_us - first.cpu_us) / Double(count) / 1e3
        let mj = Double(last.energy_nj - first.energy_nj) / Double(count) / 1e6
        let pc = 100 * Double(last.pcycles - first.pcycles) / Double(last.cycles - first.cycles)
        print("frames=\(count) late=\(late) mean_ms=\(avg(durations)) p95_ms=\(p95)",
              "conversion_ms=\(avg(conversion)) draw_ms=\(avg(painting))")
        print("cpu_ms=\(cpu) process_mJ=\(mj) instructions=\((last.instructions - first.instructions) / UInt64(count))",
              "performance_cycle_pct=\(pc)")
        withExtendedLifetime(ring) {}
    }

    static func run() throws {
        let args = Array(CommandLine.arguments.dropFirst())
        guard args.count >= 2, ["drag60", "full60"].contains(args[0]) else { throw LabError.invalid }
        let scene = args[0], command = args[1]
        try checkThermals()
        let file = folder.appendingPathComponent("color-\(scene).plist")
        if command == "prepare", args.count == 2 {
            try prepare(scene, at: file)
            return
        }
        guard args.count == 3, let kind = StudyOutput.Kind(rawValue: args[2]) else { throw LabError.invalid }
        let info = try file.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey])
        guard info.isRegularFile == true, info.isSymbolicLink == false,
              let size = info.fileSize, (1...16_777_216).contains(size) else { throw LabError.sample }
        let data = try Data(contentsOf: file)
        let raw = try PropertyListDecoder().decode([Data].self, from: data)
        guard raw.count == count + warmup else { throw LabError.sample }
        let units = try raw.map { try AVCAccessUnit($0) }
        guard units[0].isIDR else { throw LabError.sample }
        print(scene, command, kind.rawValue, SHA256.hash(data: data))
        let decoder = try PCVideoDecoder(unit: units[0], width: w, height: h, output: StudyOutput(kind))
        switch command {
        case "quality": try quality(decoder, scene, units)
        case "check" where kind == .serial: try checkSerial(decoder, units)
        case "image", "draw": try measure(decoder, units, draw: command == "draw")
        default: throw LabError.invalid
        }
        guard decoder.hardware == true else { throw LabError.invalid }
    }

    static func main() {
        do { try run() }
        catch let error as LabError {
            print("Color study stopped:", error)
            exit(1)
        } catch {
            print("Check the private asset folder, prepared stream and selected mode")
            exit(1)
        }
    }
}
