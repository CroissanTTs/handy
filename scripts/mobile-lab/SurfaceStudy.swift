#if os(macOS)
import CoreGraphics
import CoreVideo
import CryptoKit
import Foundation

// Synthetic capture buffers only. No SCStream, socket or global inputs.
enum LabError: Error {
    case invalid, mismatch, thermal
    case repeatCounts(decoded: Int, unchanged: Int, scrolls: Int, videos: Int)
}
@MainActor func labClock() -> Double { 0 }

// These flags affect only the generated study copies of the encoder and decoder.
enum LabVideo {
    enum Comparison: String, Sendable {
        case scroll = "--compare-scroll"
        case offset = "--compare-offset"
        case canvas = "--compare-canvas"
        case identical = "--compare-repeat"
        case scan = "--compare-scan"
        case write = "--compare-write"
        case edge = "--compare-edge"
        case blink = "--compare-blink"
        case motion = "--compare-motion"
        case direct = "--compare-capture"
        case pool = "--compare-pool"
        #if COLUMN_STUDY
        case language = "--compare-language"
        #endif

        var capture: CaptureSeries.Pattern {
            switch self {
            case .identical, .write: return .paired
            case .edge: return .edge
            case .blink: return .blink
            case .direct: return .opaqueVideo
            default: return .motion
            }
        }

        var checksVideo: Bool { self == .direct || self == .pool }
        var checksWrites: Bool { self == .write || self == .edge || self == .blink || self == .motion }
    }

    @TaskLocal static var baseline: Comparison?
    @TaskLocal static var forceWrite = false
    @TaskLocal static var compareCanvasWrites = false
    static var requirePool: Bool { baseline == .direct }
    static var forceCopy: Bool { baseline == .pool }
    static var ordinaryTiles: Bool { baseline == .scroll }
    static var freshOffset: Bool { baseline == .offset }
    static var inPlace: Bool { baseline == .canvas }
    static var rescan: Bool { baseline == .identical }
    static var fullHeight: Bool { baseline == .scan }
}

@main @MainActor
private enum SurfaceStudy {
    private static func tick() -> Double { Double(DispatchTime.now().uptimeNanoseconds) / 1e6 }

    /// Retain published images across the next write, as the desktop view does.
    /// Include snapshot creation in the measurement, but exclude the independent
    /// draw and hash pass below. Use the exact same packets on both paths.
    private static func receiver(_ packets: [Data], warmup: Int) throws -> [String: Any] {
        let decoder = PCDecoder(dictionary: true)
        var visible: CGImage?
        var retained = 0
        var start = controllerUsage(), times = [Double]()
        for (index, packet) in packets.enumerated() {
            if index == warmup { start = controllerUsage() }
            try autoreleasepool {
                let began = tick()
                guard let kind = OfficeWire.Kind(rawValue: packet[4]),
                      let frame = try decoder.decode(kind, packet.dropFirst(5)),
                      frame.sequence == UInt32(index + 1) else { throw LabError.mismatch }
                withExtendedLifetime(visible) {}
                visible = frame.image
                if index >= warmup {
                    times.append(tick() - began)
                    if decoder.retainedScrollBytes > 0 { retained += 1 }
                }
            }
        }
        let end = controllerUsage()
        guard !times.isEmpty, end.cycles > start.cycles, end.cpu_us > start.cpu_us
        else { throw LabError.invalid }
        times.sort()
        let count = Double(times.count)
        return ["in_place": LabVideo.inPlace, "with_spare": retained,
                "samples": times.count, "p50_ms": times[(times.count - 1) / 2],
                "p95_ms": times[(times.count * 95 - 1) / 100],
                "cpu_ms": Double(end.cpu_us - start.cpu_us) / (count * 1e3),
                "mJ": Double(end.energy_nj - start.energy_nj) / (count * 1e6),
                "million_instructions": Double(end.instructions - start.instructions) / (count * 1e6),
                "performance_core_share": Double(end.pcycles - start.pcycles) / Double(end.cycles - start.cycles)]
    }

    // Before and after timing, verify that the actual capture pixels and
    // source colour attachments have not been replaced by the compressor.
    private static func sourceDigest(_ frames: [MacDisplayRaster], tagged: Bool) throws -> SHA256.Digest {
        var digest = SHA256()
        for frame in frames {
            if !tagged {
                let image = frame.image
                guard frame.opaqueVideoBuffer == nil, frame.surfaceRowBytes == image.bytesPerRow,
                      image.bytesPerRow >= image.width * 4, let data = image.dataProvider?.data,
                      CFDataGetLength(data) == image.height * image.bytesPerRow,
                      let bytes = CFDataGetBytePtr(data) else { throw LabError.invalid }
                withExtendedLifetime(data) {
                    digest.update(bufferPointer: UnsafeRawBufferPointer(start: bytes, count: CFDataGetLength(data)))
                }
                continue
            }
            guard let source = frame.opaqueVideoBuffer,
                  CVPixelBufferLockBaseAddress(source, .readOnly) == kCVReturnSuccess else { throw LabError.invalid }
            defer { CVPixelBufferUnlockBaseAddress(source, .readOnly) }
            let length = CVPixelBufferGetBytesPerRow(source) * CVPixelBufferGetHeight(source)
            guard length == frame.image.width * frame.image.height * 4,
                  let bytes = CVPixelBufferGetBaseAddress(source) else { throw LabError.invalid }
            digest.update(bufferPointer: UnsafeRawBufferPointer(start: bytes, count: length))
        }
        return digest.finalize()
    }

    private struct Evidence: Equatable {
        let stream, pixels: SHA256.Digest
        let decoded, scrolls, scanHits, columnCalls: Int
    }

    private static func trial(_ frames: [MacDisplayRaster], useStride: Bool, scene: String,
                              comparison: LabVideo.Comparison?) async throws -> Evidence {
        let compareRepeat = comparison?.capture == .paired
        let tagged = comparison == .direct
        let sourceBefore = comparison?.checksVideo == true ? try sourceDigest(frames, tagged: tagged) : nil
        var captured = 0, pooled = 0
        #if COLUMN_STUDY
        let compareScan = comparison == .language
        #else
        let compareScan = comparison == .scan
        #endif
        let encoder = MacFrameEncoder(strategy: scene == "full60" ? .video : .auto,
                                      dictionary: true, cadence: .smooth)
        let warmup = 12, count = 120
        var timings = [Double](), packets = [Data]()
        #if !COLUMN_STUDY
        var warmupSkips = 0
        #endif
        var fallbackTiles = 0, fallbackBytes = 0, exposedRows = 0
        var repairs = 0
        var start = ControllerUsage(), videos = 0, scrolls = 0, reusedOffsets = 0, unchanged = 0
        timings.reserveCapacity(count)
        packets.reserveCapacity(warmup + count)
        for i in 0..<(warmup + count) {
            if i.isMultiple(of: 10), ProcessInfo.processInfo.thermalState.rawValue >= 2 { throw LabError.thermal }
            if i == warmup {
                #if COLUMN_STUDY
                _ = LabColumns.takeCounts()
                #else
                if comparison?.checksWrites == true { warmupSkips = await encoder.skippedWrites }
                #endif
                start = controllerUsage()
            }
            let phase = i % 30
            // On a repeat cycle the feed publishes a new picture, then a
            // pixel-identical replacement which remains current for two more polls.
            let pair = i / 4 % 14
            let even = 2 * min(pair, 14 - pair)
            let sample = compareRepeat ? frames[even + (i.isMultiple(of: 4) ? 0 : 1)] : frames[min(phase, 30 - phase)]
            let picture = useStride ? HostPicture(raster: sample, cursor: nil)
                                    : HostPicture(image: sample.image, cursor: nil)
            let began = tick()
            let result = try await encoder.encode(picture, sequence: UInt32(packets.count + 1),
                                                  at: 1 + Double(i) / 60, afterScroll: scene == "scroll60")
            if i >= warmup { timings.append(tick() - began) }
            if compareRepeat {
                guard (result != nil) == i.isMultiple(of: 4) else { throw LabError.mismatch }
                if let result, i != 0 {
                    // A narrow pane can require lossless tiles to avoid copying
                    // unrepaired preview pixels. It must still be an exact update.
                    guard result.wire.count >= 5, OfficeWire.Kind(rawValue: result.wire[4]) == .tiles,
                          !result.isRepair, result.isScroll || result.patches > 0 else { throw LabError.mismatch }
                    if i >= warmup && !result.isScroll {
                        fallbackTiles += 1
                        fallbackBytes += result.wire.count
                    }
                }
            }
            if i > 0, comparison == .blink || comparison == .edge {
                let before = (i - 1) % 30
                let changed = comparison == .edge ||
                    min(before, 30 - before) / 2 != min(phase, 30 - phase) / 2
                if changed {
                    guard let result, !result.isRepair, result.patches > 0,
                          !result.isVideo, !result.isScroll else { throw LabError.mismatch }
                } else if let result {
                    // A duplicate may still carry lossless JPEG repairs.
                    guard result.isRepair, result.patches > 0 else { throw LabError.mismatch }
                    if i >= warmup { repairs += 1 }
                }
            }
            guard let result else {
                if i >= warmup { unchanged += 1 }
                continue
            }
            guard !result.videoFailed, !result.isVideo || result.hardwareVideo == true else { throw LabError.invalid }
            packets.append(result.wire)
            if i >= warmup {
                if result.isVideo { videos += 1 }
                if comparison?.checksVideo == true {
                    if result.usedCaptureSurface { captured += 1 }
                    if result.usedVideoSurface { pooled += 1 }
                }
                if result.isScroll { scrolls += 1 }
                if let rows = result.repeatedScrollScan {
                    reusedOffsets += 1
                    exposedRows += rows.count
                }
            }
        }
        let end = controllerUsage()
        guard end.cycles > start.cycles, end.cpu_us > start.cpu_us, !packets.isEmpty else { throw LabError.invalid }
        #if COLUMN_STUDY
        let calls = LabColumns.takeCounts()
        let rust = LabVideo.baseline == nil
        let columnCalls = rust ? calls.rust : calls.swift
        guard columnCalls >= count, (rust ? calls.swift : calls.rust) == 0,
              end.energy_nj > start.energy_nj, end.instructions > start.instructions,
              end.pcycles >= start.pcycles else { throw LabError.mismatch }
        #else
        let columnCalls = 0
        #endif
        // Verify after sampling. Hardware bitstreams may differ even when
        // their decoded pixels match. Include the entire warmup in both.
        var wireHash = SHA256(), pixels = SHA256()
        let decoder = PCDecoder(dictionary: true)
        let w = frames[0].image.width, h = frames[0].image.height
        guard let color = CGColorSpace(name: CGColorSpace.sRGB),
              let output = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8,
                                     bytesPerRow: w * 4, space: color,
                                     bitmapInfo: CGBitmapInfo.byteOrder32Little.rawValue |
                                         CGImageAlphaInfo.premultipliedFirst.rawValue)
        else { throw LabError.invalid }
        output.setBlendMode(.copy)
        for (index, packet) in packets.enumerated() {
            try autoreleasepool {
                guard let kind = OfficeWire.Kind(rawValue: packet[4]),
                      let frame = try decoder.decode(kind, packet.dropFirst(5)),
                      frame.sequence == UInt32(index + 1), frame.image.width == w, frame.image.height == h
                else { throw LabError.mismatch }
                output.draw(frame.image, in: CGRect(x: 0, y: 0, width: w, height: h))
                guard let bytes = output.data else { throw LabError.invalid }
                pixels.update(bufferPointer: UnsafeRawBufferPointer(start: bytes, count: w * h * 4))
                wireHash.update(data: packet)
            }
        }
        let denominator = Double(count)
        timings.sort()
        let evidence = Evidence(stream: wireHash.finalize(), pixels: pixels.finalize(),
                                decoded: packets.count, scrolls: scrolls, scanHits: compareScan ? reusedOffsets : 0,
                                columnCalls: columnCalls)
        if compareScan {
            guard evidence.decoded == warmup + count, scrolls == count, reusedOffsets > 0,
                  exposedRows == 9 * reusedOffsets else { throw LabError.mismatch }
        }
        if comparison == .offset {
            guard evidence.decoded == warmup + count, scrolls == count,
                  LabVideo.freshOffset ? reusedOffsets == 0 : reusedOffsets > 0
            else { throw LabError.mismatch }
        }
        var row: [String: Any] = [
            "ordinary_tiles": LabVideo.ordinaryTiles, "fresh_offset": LabVideo.freshOffset,
            "reused_offsets": reusedOffsets,
            "source": scene, "stride": useStride, "width": frames[0].image.width, "height": frames[0].image.height,
            "pitch": frames[0].image.bytesPerRow, "samples": count, "warmup": warmup,
            "video": videos, "scroll": scrolls, "unchanged": unchanged, "decoded": packets.count,
            "wire_bytes_including_warmup": packets.reduce(0) { $0 + $1.count },
            "pixels": evidence.pixels.map { String(format: "%02x", $0) }.joined(),
            "stream": evidence.stream.map { String(format: "%02x", $0) }.joined(),
            "p50_ms": timings[(count - 1) / 2], "p95_ms": timings[(count * 95 - 1) / 100],
            "cpu_ms": Double(end.cpu_us - start.cpu_us) / (denominator * 1e3),
            "mJ": Double(end.energy_nj - start.energy_nj) / (denominator * 1e6),
            "million_instructions": Double(end.instructions - start.instructions) / (denominator * 1e6),
            "performance_core_share": Double(end.pcycles - start.pcycles) / Double(end.cycles - start.cycles)
        ]
        #if COLUMN_STUDY
        row["language"] = rust ? "rust" : "swift"
        row["column_calls"] = columnCalls
        #endif
        #if !COLUMN_STUDY
        if let sourceBefore {
            guard (scene == "full60" || scene == "drag60"), videos == count, packets.count == warmup + count,
                  captured == (tagged && !LabVideo.requirePool ? count : 0),
                  pooled == (LabVideo.forceCopy ? 0 : count - captured),
                  try sourceDigest(frames, tagged: tagged) == sourceBefore, end.energy_nj > start.energy_nj,
                  end.instructions > start.instructions, end.pcycles >= start.pcycles else { throw LabError.mismatch }
            if tagged { row["require_pool"] = LabVideo.requirePool }
            else { row["force_copy"] = LabVideo.forceCopy }
            row["captured"] = captured
            row["pooled"] = pooled
            row["unmodified"] = true
            row["force_write"] = LabVideo.forceWrite
            row["skipped_writes"] = await encoder.skippedWrites
        }
        if let comparison, comparison.checksWrites {
            let skipped = await encoder.skippedWrites - warmupSkips
            let eligible = comparison == .write ? 30 : comparison == .blink ? 64 : 0
            guard skipped == (LabVideo.forceWrite ? 0 : eligible),
                  end.energy_nj > start.energy_nj else { throw LabError.mismatch }
            if comparison == .blink {
                guard packets.count == 62 + repairs, unchanged + repairs == 64,
                      videos == 0, scrolls == 0 else { throw LabError.mismatch }
                row["repair_packets"] = repairs
            } else if comparison != .write {
                guard packets.count == warmup + count, unchanged == 0 else { throw LabError.mismatch }
            }
            row["force_write"] = LabVideo.forceWrite
            row["skipped_writes"] = skipped
        }
        #endif
        if compareScan {
            row["full_height"] = LabVideo.fullHeight
            row["exposed_rows"] = exposedRows
        }
        if compareRepeat {
            guard frames[0].image !== frames[1].image else { throw LabError.mismatch }
            guard evidence.decoded == (count + warmup) / 4, unchanged == 3 * count / 4,
                  scrolls > 0, scrolls + fallbackTiles == count / 4 else {
                throw LabError.repeatCounts(decoded: evidence.decoded, unchanged: unchanged, scrolls: scrolls, videos: videos)
            }
            row["rescan"] = LabVideo.rescan
            row["lossless_updates"] = fallbackTiles
            row["lossless_bytes"] = fallbackBytes
        } else if scene == "scroll60" {
            let trial = try receiver(packets, warmup: warmup)
            if comparison == .canvas {
                guard evidence.decoded == warmup + count, scrolls == count,
                      let retained = trial["with_spare"] as? Int,
                      LabVideo.inPlace ? retained == 0 : retained > 0 else { throw LabError.mismatch }
            }
            row["receiver"] = trial
        }
        let json = try JSONSerialization.data(withJSONObject: row, options: .sortedKeys)
        print(String(decoding: json, as: UTF8.self))
        return evidence
    }

    static func main() async {
        do {
            let args = CommandLine.arguments
            guard (5...7).contains(args.count),
                  ["full60", "scroll60", "drag60"].contains(args[2]),
                  let w = Int(args[3]), let h = Int(args[4]) else { throw LabError.invalid }
            #if COLUMN_STUDY
            guard args.count == 6, args[2] == "scroll60",
                  ["--compare-language", "--compare-language-baab"].contains(args[5])
            else { throw LabError.invalid }
            let comparison: LabVideo.Comparison? = .language
            let reverse = args[5].hasSuffix("-baab")
            #else
            let comparison = args.count >= 6 ? LabVideo.Comparison(rawValue: args[5]) : nil
            let reverse = args.count == 7
            let allowed = comparison?.checksVideo == true ? args[2] != "scroll60" : args[2] == "scroll60" || comparison == .motion
            guard args.count == 5 || (comparison != nil && allowed),
                  !reverse || (args[6] == "--reverse" && (comparison?.checksWrites == true || comparison?.checksVideo == true))
            else { throw LabError.invalid }
            #endif
            let pictures = try Pictures(URL(fileURLWithPath: args[1]), args[2])
            let frames = try CaptureSeries(pictures, width: w, height: h, pattern: comparison?.capture ?? .motion).frames
            var reference: Evidence?
            for updated in [reverse, !reverse, !reverse, reverse] {
                // Keep both sides of the earlier identity-only study on the same write policy.
                let copy = comparison == .identical || (comparison?.checksWrites == true && !updated)
                let canvas = comparison == .identical || comparison?.checksWrites == true
                let result = try await LabVideo.$compareCanvasWrites.withValue(canvas) {
                    try await LabVideo.$forceWrite.withValue(copy) {
                        try await LabVideo.$baseline.withValue(updated ? nil : comparison) {
                            try await trial(frames, useStride: comparison != nil || updated, scene: args[2],
                                            comparison: comparison)
                        }
                    }
                }
                if let comparison, comparison != .scroll, let reference, reference != result {
                    // Hardware video may use different bitstreams with identical decoded frames.
                    guard comparison == .motion || comparison.checksVideo, args[2] != "scroll60",
                          reference.pixels == result.pixels,
                          reference.decoded == result.decoded, reference.scrolls == result.scrolls
                    else { throw LabError.mismatch }
                }
                reference = result
            }
        } catch {
            fputs("Surface comparison failed: \(error)\n", stderr)
            exit(1)
        }
    }
}
#endif
