// Offline measurements only. All material comes from synthetic test generators.
// Run the sender and receiver in separate processes so their peaks stay distinct.
import CoreVideo
import Darwin
import Foundation
@testable import OfficeDisplayCore

@main
enum MemoryStudy {
    enum Scene: String {
        case scroll, odd, edit, video
        var width: Int { self == .odd ? 1661 : 1920 }
        var count: Int { self == .video ? 48 : 120 }
    }

    private static func report(_ label: String) {
        var usage = rusage_info_v6()
        let result = withUnsafeMutablePointer(to: &usage) {
            $0.withMemoryRebound(to: rusage_info_t?.self, capacity: 1) {
                proc_pid_rusage(getpid(), RUSAGE_INFO_V6, $0)
            }
        }
        precondition(result == 0)
        let mib = 1_048_576.0
        print(String(format: "%@ rss=%.2f footprint=%.2f peak=%.2f", label,
                     Double(usage.ri_resident_size) / mib, Double(usage.ri_phys_footprint) / mib,
                     Double(usage.ri_lifetime_max_phys_footprint) / mib))
    }

    private static func durations(_ samples: [UInt64]) {
        let times = samples.sorted()
        print(String(format: "samples=%d median_ms=%.3f p95_ms=%.3f", times.count,
                     Double(times[times.count / 2]) / 1e6, Double(times[(times.count * 95 + 99) / 100 - 1]) / 1e6))
    }

    @MainActor
    private final class Document {
        let pool: CVPixelBufferPool
        let limits = [kCVPixelBufferPoolAllocationThresholdKey: 4] as CFDictionary
        let space = CGColorSpace(name: CGColorSpace.sRGB)!
        let width: Int
        let height = 1080

        init(width: Int) throws {
            self.width = width
            let attributes: [CFString: Any] = [
                kCVPixelBufferWidthKey: width, kCVPixelBufferHeightKey: height,
                kCVPixelBufferBytesPerRowAlignmentKey: 64, kCVPixelBufferIOSurfacePropertiesKey: [:],
                kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_32BGRA
            ]
            var value: CVPixelBufferPool?
            guard CVPixelBufferPoolCreate(nil, nil, attributes as CFDictionary, &value) == kCVReturnSuccess,
                  let value else { throw PCDecoder.Failure.image }
            pool = value
        }

        func page(_ step: Int, editing: Bool) throws -> HostPicture {
            var next: CVPixelBuffer?
            guard CVPixelBufferPoolCreatePixelBufferWithAuxAttributes(nil, pool, limits, &next) == kCVReturnSuccess,
                  let buffer = next else { throw PCDecoder.Failure.image }
            CVBufferRemoveAllAttachments(buffer)
            CVBufferSetAttachment(buffer, kCVImageBufferCGColorSpaceKey, space, .shouldPropagate)
            guard CVPixelBufferLockBaseAddress(buffer, []) == kCVReturnSuccess else { throw PCDecoder.Failure.image }
            do {
                defer { CVPixelBufferUnlockBaseAddress(buffer, []) }
                let pitch = CVPixelBufferGetBytesPerRow(buffer)
                guard let base = CVPixelBufferGetBaseAddress(buffer), pitch >= width * 4,
                      pitch * height <= CVPixelBufferGetDataSize(buffer) else { throw PCDecoder.Failure.image }
                // Vary padding independently. It must never generate damage.
                memset(base, Int32(step), pitch * height)
                for y in 0..<height {
                    let row = (base + y * pitch).assumingMemoryBound(to: UInt32.self)
                    let line = editing ? y : y + step * 8
                    let end = width - 124 - (line * 47 % (width / 2))
                    for x in 0..<width {
                        let ink = y >= 57 && y < height - 37 && x >= 83 && x < end && line % 13 < 4
                        row[x] = ink ? 0xff151517 : 0xfffafaff
                    }
                    if editing && (16..<48).contains(y) {
                        for k in 0...step { row[172 + k * 6] = 0xff124bd0 }
                    }
                }
            }
            return try HostPicture(raster: MacDisplayRaster(buffer: buffer, width: width, height: height), cursor: nil)
        }
    }

    @MainActor
    private static func send(_ scene: Scene, to folder: URL) async throws {
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        let document = scene == .video ? nil : try Document(width: scene.width)
        let video = scene == .video ? try MacTestPicture.VideoSurfaces(mode: "opaque") : nil
        let encoder = MacFrameEncoder(strategy: scene == .video ? .video : .office, dictionary: true, cadence: .smooth)
        var last: HostPicture?
        var samples = [UInt64]()
        var copies = 0, patches = 0, bytes = 0
        for i in 0..<scene.count {
            let picture: HostPicture
            if let document {
                picture = try autoreleasepool { try document.page(i, editing: scene == .edit) }
            } else if let video {
                picture = try video.picture(i, inputs: i / 12)
            } else { throw PCDecoder.Failure.image }
            let when = 10 + Double(i) / 60
            let begin = clock_gettime_nsec_np(CLOCK_UPTIME_RAW)
            guard let packet = try await encoder.encode(picture, sequence: UInt32(i + 1), at: when, lastInput: when,
                                                        afterScroll: scene == .scroll || scene == .odd)
            else { throw PCDecoder.Failure.sequence }
            if i >= 6 { samples.append(clock_gettime_nsec_np(CLOCK_UPTIME_RAW) - begin) }
            guard packet.isVideo == (scene == .video) else { throw PCDecoder.Failure.video }
            if scene == .video && i == 0 { print("hardware=\(packet.hardwareVideo == true)") }
            if packet.isScroll { copies += 1 }
            patches += packet.patches
            bytes += packet.wire.count
            try packet.wire.write(to: folder.appendingPathComponent(String(i)), options: .withoutOverwriting)
            last = picture
            if i == 0 { report("first") }
            if scene == .video { try await Task.sleep(nanoseconds: 5_000_000) }
        }
        durations(samples)
        print("copies=\(copies) patches=\(patches) wire_bytes=\(bytes)")
        report("moving")
        guard let last else { throw PCDecoder.Failure.image }
        if scene == .video {
            let picture = HostPicture(raster: last.raster, cursor: CGPoint(x: 123, y: 10))
            guard let move = try await encoder.encode(picture, sequence: UInt32(scene.count + 1),
                                                      at: 10.85, lastInput: 10.85), move.cursorOnly
            else { throw PCDecoder.Failure.tile }
            try move.wire.write(to: folder.appendingPathComponent(String(scene.count)), options: .withoutOverwriting)
        } else {
            // Reuse a fixed source identity with synthetic sample times.
            for i in 1...32 {
                let when = 12 + Double(i) * 0.125
                let update = try await encoder.encode(last, sequence: UInt32(scene.count + 1), at: when, lastInput: when)
                guard update == nil else { throw PCDecoder.Failure.sequence }
            }
        }
        report("still")
        withExtendedLifetime((last, encoder, document, video)) {}
    }

    @MainActor
    private static func receive(_ scene: Scene, from folder: URL, trim: Bool) throws {
        let stream = PCMediaStream(video: true, dictionary: true)
        var held: PCFrame?
        var samples = [UInt64]()
        let count = scene.count + (scene == .video ? 1 : 0)
        for i in 0..<count {
            try autoreleasepool {
                let file = folder.appendingPathComponent(String(i))
                let packet = try Data(contentsOf: file)
                let header = try OfficeWire.header(packet.prefix(5))
                guard header.payloadBytes == packet.count - 5 else { throw PCDecoder.Failure.truncated }
                let payload = packet.dropFirst(5)
                let start = clock_gettime_nsec_np(CLOCK_UPTIME_RAW)
                guard case .frame(let frame) = try stream.consume(header.kind, payload, geometry: (scene.width, 1080)),
                      frame.sequence == UInt32(i + 1) else { throw PCDecoder.Failure.sequence }
                let elapsed = clock_gettime_nsec_np(CLOCK_UPTIME_RAW) - start
                if i == scene.count {
                    guard !frame.includesPixels, held?.image === frame.image else { throw PCDecoder.Failure.tile }
                    print(String(format: "cursor_ms=%.3f", Double(elapsed) / 1e6))
                } else if i >= 6 { samples.append(elapsed) }
                held = frame
            }
            if i == 0 { report("first") }
            if i == 39 && trim {
                report("before_trim")
                stream.releaseUnusedSurfaces()
                report("trimmed")
            }
            if i == scene.count - 1 { report("moving") }
        }
        durations(samples)
        report("final")
        stream.releaseUnusedSurfaces()
        report("still")
        stream.discardDisplay()
        report("paused")
        withExtendedLifetime(held) {}
        held = nil
        report("closed")
    }

    // 256 distinct slots. Build the three wire bodies once, excluding
    // compression and the refresh of the original dictionary from timing.
    private enum Tiles: String, CaseIterable {
        case independent, references, relative

        func packet() throws -> Data {
            var body = Data([1, self == .independent ? 3 : 2, 0, 0, 0, 0])
            func put(_ value: Int) {
                body.append(UInt8(value >> 8))
                body.append(UInt8(value & 255))
            }
            for value in [1024, 1024, 0, 0] { put(value) }
            body.append(0)
            put(0)
            put(256)
            for index in 0..<256 {
                let slot = index + 1
                let source: Int, payload: Data
                switch self {
                case .independent:
                    source = PCTileCodec.independent
                    payload = try PCTileCodec.pack(Data(repeating: UInt8(index), count: 64 * 64 * 3), basis: nil)
                case .references:
                    source = 0
                    payload = Data()
                case .relative:
                    let basis = Data(repeating: UInt8(index), count: 64 * 64 * 3)
                    var edited = basis
                    edited[1] &+= 1
                    source = slot
                    payload = try PCTileCodec.pack(edited, basis: basis)
                }
                for value in [index % 16 * 64, index / 16 * 64, 64, 64, source, slot, 0, payload.count] {
                    put(value)
                }
                body.append(payload)
            }
            return body
        }
    }

    private static func measureTiles() throws {
        let decoder = PCDecoder(dictionary: true)
        let base = try Tiles.independent.packet()
        var sequence: UInt32 = 0
        func decode(_ body: Data) throws -> UInt64 {
            var packet = body
            sequence += 1
            withUnsafeBytes(of: sequence.bigEndian) { packet.replaceSubrange(2..<6, with: $0) }
            let start = clock_gettime_nsec_np(CLOCK_UPTIME_RAW)
            let frame = try decoder.decode(.tiles, packet)
            let elapsed = clock_gettime_nsec_np(CLOCK_UPTIME_RAW) - start
            guard let frame, frame.sequence == sequence, frame.image.width == 1024, frame.image.height == 1024,
                  frame.includesPixels else { throw PCDecoder.Failure.tile }
            return elapsed
        }
        for mode in Tiles.allCases {
            let packet = try mode.packet()
            _ = try decode(base)
            var samples = [UInt64]()
            for i in 0..<42 {
                try autoreleasepool {
                    if mode == .relative { _ = try decode(base) }
                    let elapsed = try decode(packet)
                    if i >= 6 { samples.append(elapsed) }
                }
            }
            report(mode.rawValue)
            durations(samples)
        }
    }

    @MainActor static func main() async throws {
        let args = CommandLine.arguments
        guard let root = Bundle.main.executableURL?.deletingLastPathComponent().resolvingSymlinksInPath(),
              root.lastPathComponent.hasPrefix("mobile-lab-") else { throw PCDecoder.Failure.header }
        if args.count == 2 && args[1] == "tiles" {
            report("start")
            try measureTiles()
            report("released")
            return
        }
        guard args.count == 3, let scene = Scene(rawValue: args[2]),
              ["send", "receive", "cycles", "trim"].contains(args[1]),
              args[1] == "send" || args[1] == "receive" || scene == .video else { throw PCDecoder.Failure.header }
        let folder = root.appendingPathComponent("packets-\(scene.rawValue)", isDirectory: true)
        report("start")
        if args[1] == "send" {
            try await send(scene, to: folder)
        } else {
            let cycles = args[1] == "receive" ? 1 : 120
            for _ in 0..<cycles {
                try autoreleasepool { try receive(scene, from: folder, trim: args[1] == "trim") }
                report("drained")
            }
            if cycles > 1 { try await Task.sleep(nanoseconds: 5_000_000_000) }
        }
        report("released")
    }
}
