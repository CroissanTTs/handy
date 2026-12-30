import Accelerate
import CoreMedia
import CoreVideo
import Foundation
import VideoToolbox

/// An adaptive-v3 H packet contains one Annex B access unit, including every slice.
/// The Windows encoder uses progressive baseline AVC without B frames or slice reordering.
struct AVCAccessUnit {
    let types: [Int]
    let isIDR: Bool
    let sps, pps: Data?
    let block: CMBlockBuffer

    init(_ data: Data) throws {
        guard (5...1_048_576).contains(data.count) else { throw PCDecoder.Failure.video }
        self = try data.withUnsafeBytes { try Self(bytes: $0.bindMemory(to: UInt8.self)) }
    }

    // Skip nonzero runs without materializing the entire access unit as
    // [UInt8]. All offsets are relative to this view, even for a Data slice.
    private static func nalRanges(_ bytes: UnsafeBufferPointer<UInt8>) throws -> [Range<Int>] {
        let invalid = PCDecoder.Failure.video
        guard let base = bytes.baseAddress else { throw invalid }
        var ranges = [Range<Int>]()
        var start = 0, cursor = 0, end = bytes.count
        while cursor < end, let zero = memchr(base + cursor, 0, end - cursor) {
            let prefix = UnsafeRawPointer(base).distance(to: zero)
            cursor = prefix + 1
            while cursor < end && bytes[cursor] == 0 { cursor += 1 }
            if cursor == end {
                end = prefix // Annex B trailing_zero_8bits
                break
            }
            if cursor - prefix >= 2 && bytes[cursor] == 1 {
                if start == 0 {
                    guard prefix == 0 else { throw invalid }
                } else {
                    guard ranges.count < 255, prefix - start >= 2 else { throw invalid }
                    ranges.append(start..<prefix)
                }
                start = cursor + 1
            }
            cursor += 1
        }
        guard start != 0, end - start >= 2 else { throw invalid }
        ranges.append(start..<end)
        return ranges
    }

    private init(bytes: UnsafeBufferPointer<UInt8>) throws {
        let invalid = PCDecoder.Failure.video
        var sps, pps: Data?
        var types = [Int]()
        var payload = [Range<Int>]()
        var count = 0
        var pictureType: Int?
        var previousMacroblock = -1
        for (index, range) in try Self.nalRanges(bytes).enumerated() {
            let header = bytes[range.lowerBound]
            guard header & 0x80 == 0 else { throw invalid }
            let type = Int(header & 31)
            let nal = bytes[range]
            types.append(type)
            switch type {
            case 7:
                guard sps == nil, pps == nil, pictureType == nil, (4...4096).contains(nal.count)
                else { throw invalid }
                sps = Data(nal)
                continue
            case 8:
                guard sps != nil, pps == nil, pictureType == nil, nal.count <= 4096 else { throw invalid }
                pps = Data(nal)
                continue
            case 1, 5:
                let first = try Self.firstMacroblock(nal.dropFirst())
                guard (pictureType == nil ? first == 0 : pictureType == type && first > previousMacroblock)
                else { throw invalid }
                pictureType = type
                previousMacroblock = first
            case 9:
                guard index == 0 else { throw invalid }
            case 6, 12: break
            default: throw invalid
            }
            payload.append(range)
            count += 4 + range.count
        }
        guard let pictureType, (sps == nil && pps == nil) || (pictureType == 5 && sps != nil && pps != nil)
        else { throw invalid }
        self.sps = sps
        self.pps = pps
        self.types = types
        self.isIDR = pictureType == 5
        // Write directly to one owned, contiguous Core Media allocation.
        // Source pointers never escape withUnsafeBytes or outlive the packet.
        var storage: CMBlockBuffer?
        var address: UnsafeMutablePointer<Int8>?
        var contiguous = 0
        guard let base = bytes.baseAddress,
              CMBlockBufferCreateWithMemoryBlock(allocator: kCFAllocatorDefault, memoryBlock: nil,
                blockLength: count, blockAllocator: kCFAllocatorDefault, customBlockSource: nil,
                offsetToData: 0, dataLength: count, flags: kCMBlockBufferAssureMemoryNowFlag,
                blockBufferOut: &storage) == noErr, let storage,
              CMBlockBufferGetDataPointer(storage, atOffset: 0, lengthAtOffsetOut: &contiguous,
                totalLengthOut: nil, dataPointerOut: &address) == noErr,
              let address, contiguous == count else { throw invalid }
        var output = UnsafeMutableRawPointer(address)
        for range in payload {
            var length = UInt32(range.count).bigEndian
            memcpy(output, &length, 4)
            memcpy(output + 4, base + range.lowerBound, range.count)
            output += 4 + range.count
        }
        self.block = storage
    }

    /// first_mb_in_slice is an unsigned Exp-Golomb code. Never accept a second picture in one H.
    private static func firstMacroblock(_ bytes: Slice<UnsafeBufferPointer<UInt8>>) throws -> Int {
        var prefix = 0, remaining: Int?, value = 0
        for byte in bytes.prefix(4) {
            for shift in (0...7).reversed() {
                let bit = Int(byte >> shift & 1)
                if let count = remaining {
                    value = (value << 1) | bit
                    if count == 1 { return (1 << prefix) - 1 + value }
                    remaining = count - 1
                } else if bit == 0 {
                    prefix += 1
                    guard prefix <= 15 else { throw PCDecoder.Failure.video }
                } else if prefix == 0 {
                    return 0
                } else {
                    remaining = prefix
                }
            }
        }
        throw PCDecoder.Failure.video
    }
}

/// A bounded set of output surfaces shared with Core Animation. A live
/// image (including a crop or the base for later patches) retains its own
/// surface. Leave larger desktops and exhausted pools on the bitmap path.
final class PCVideoRasters {
    private let pool: CVPixelBufferPool
    private let width, height: Int
    private let color = CGColorSpaceCreateDeviceRGB()
    private let limits = [kCVPixelBufferPoolAllocationThresholdKey: 4] as CFDictionary

    init?(width: Int, height: Int) {
        guard (1...4096).contains(width), (1...4096).contains(height),
              width * height <= 1920 * 1080 else { return nil }
        let attributes: [CFString: Any] = [
            kCVPixelBufferWidthKey: width, kCVPixelBufferHeightKey: height,
            kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_32BGRA,
            kCVPixelBufferIOSurfacePropertiesKey: [:] as [String: Any]
        ]
        var pool: CVPixelBufferPool?
        guard CVPixelBufferPoolCreate(nil, nil, attributes as CFDictionary, &pool) == kCVReturnSuccess,
              let pool else { return nil }
        self.pool = pool
        self.width = width
        self.height = height
    }

    // A snapshot in the UI can still own a buffer after the next frame.
    // Core Video returns only surfaces which have no remaining clients.
    func releaseUnused() { CVPixelBufferPoolFlush(pool, .excessBuffers) }

    func image(_ write: (UnsafeMutableRawPointer, Int) throws -> Void) rethrows -> CGImage? {
        var buffer: CVPixelBuffer?
        guard CVPixelBufferPoolCreatePixelBufferWithAuxAttributes(nil, pool, limits, &buffer) == kCVReturnSuccess,
              let buffer, CVPixelBufferGetPixelFormatType(buffer) == kCVPixelFormatType_32BGRA,
              CVPixelBufferGetWidth(buffer) == width, CVPixelBufferGetHeight(buffer) == height,
              CVPixelBufferLockBaseAddress(buffer, []) == kCVReturnSuccess else { return nil }
        do {
            defer { CVPixelBufferUnlockBaseAddress(buffer, []) }
            let stride = CVPixelBufferGetBytesPerRow(buffer)
            guard stride >= width * 4, stride <= CVPixelBufferGetDataSize(buffer) / height,
                  let address = CVPixelBufferGetBaseAddress(buffer) else { return nil }
            try write(address, stride)
        }
        CVBufferSetAttachment(buffer, kCVImageBufferCGColorSpaceKey, color, .shouldPropagate)
        var image: CGImage?
        guard VTCreateCGImageFromCVPixelBuffer(buffer, options: nil, imageOut: &image) == noErr,
              let image, image.width == width, image.height == height else { return nil }
        return image
    }
}

/// Local wall time spent inside the synchronous decoder and pixel conversion.
/// Excludes sample setup, parameter inspection, and any subsequent compositing.
struct PCVideoFrameTiming {
    let decode, conversion: TimeInterval
}

final class PCVideoDecoder {
    private(set) var timing: PCVideoFrameTiming?
    private let rasters: PCVideoRasters?
    private let format: CMVideoFormatDescription
    private let session: VTDecompressionSession
    private let width, height: Int
    private let sps, pps: Data
    private(set) var hardware: Bool?
    private var conversion = vImage_YpCbCrToARGB()

    func releaseUnusedSurfaces() { rasters?.releaseUnused() }

    init(unit: AVCAccessUnit, width: Int, height: Int) throws {
        let invalid = PCDecoder.Failure.video
        guard unit.isIDR, let sps = unit.sps, let pps = unit.pps else { throw invalid }
        var description: CMVideoFormatDescription?
        let result = sps.withUnsafeBytes { s in
            pps.withUnsafeBytes { p in
                CMVideoFormatDescriptionCreateFromH264ParameterSets(allocator: kCFAllocatorDefault,
                    parameterSetCount: 2,
                    parameterSetPointers: [s.bindMemory(to: UInt8.self).baseAddress!,
                                           p.bindMemory(to: UInt8.self).baseAddress!],
                    parameterSetSizes: [s.count, p.count], nalUnitHeaderLength: 4,
                    formatDescriptionOut: &description)
            }
        }
        guard result == noErr, let description else { throw invalid }
        let dimensions = CMVideoFormatDescriptionGetDimensions(description)
        guard dimensions.width == width + width % 2, dimensions.height == height + height % 2 else { throw invalid }
        self.sps = sps
        self.pps = pps
        self.width = width
        self.height = height
        format = description
        var specification: [CFString: Any] = [:]
        if #available(iOS 17, macOS 13, *) {
            specification[kVTVideoDecoderSpecification_EnableHardwareAcceleratedVideoDecoder] = true
        }
        let attributes: [CFString: Any] = [
            kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange,
            kCVPixelBufferIOSurfacePropertiesKey: [:] as [String: Any]
        ]
        var created: VTDecompressionSession?
        guard VTDecompressionSessionCreate(allocator: kCFAllocatorDefault, formatDescription: description,
            decoderSpecification: specification as CFDictionary, imageBufferAttributes: attributes as CFDictionary,
            outputCallback: nil, decompressionSessionOut: &created) == noErr, let created else { throw invalid }
        session = created
        rasters = PCVideoRasters(width: Int(dimensions.width), height: Int(dimensions.height))
        VTSessionSetProperty(created, key: kVTDecompressionPropertyKey_RealTime, value: kCFBooleanTrue)
        // The Windows PyAV RGB -> yuv420p path uses video-range BT.601, also for HD.
        // Avoid implicit display-profile and resolution-dependent RGB conversion.
        var range = vImage_YpCbCrPixelRange(Yp_bias: 16, CbCr_bias: 128, YpRangeMax: 235, CbCrRangeMax: 240,
                                          YpMax: 255, YpMin: 0, CbCrMax: 255, CbCrMin: 0)
        guard vImageConvert_YpCbCrToARGB_GenerateConversion(kvImage_YpCbCrToARGBMatrix_ITU_R_601_4,
                &range, &conversion, kvImage420Yp8_CbCr8, kvImageARGB8888, vImage_Flags(kvImageNoFlags))
                == kvImageNoError else { throw invalid }
    }

    deinit { VTDecompressionSessionInvalidate(session) }

    // A complete IDR resets prediction itself. Compare the unpadded viewport too:
    // neighboring odd and even desktop sizes can have the same coded dimensions.
    func acceptsRestart(_ unit: AVCAccessUnit, width: Int, height: Int) -> Bool {
        unit.isIDR && width == self.width && height == self.height && unit.sps == sps && unit.pps == pps
    }

    struct Surface {
        fileprivate let pixels: CVPixelBuffer
        let decode: TimeInterval
    }

    func decode(_ unit: AVCAccessUnit, width: Int, height: Int) throws -> CGImage {
        try image(from: decodeSurface(unit, width: width, height: height))
    }

    // Prediction must advance in wire order even when a 30 Hz client will
    // coalesce this picture. Keep only a decoded, validated native surface.
    func decodeSurface(_ unit: AVCAccessUnit, width: Int, height: Int) throws -> Surface {
        timing = nil
        let invalid = PCDecoder.Failure.video
        guard width == self.width, height == self.height else { throw invalid }
        let count = CMBlockBufferGetDataLength(unit.block)
        var sample: CMSampleBuffer?
        guard CMSampleBufferCreateReady(allocator: kCFAllocatorDefault,
                dataBuffer: unit.block, formatDescription: format, sampleCount: 1,
                sampleTimingEntryCount: 0, sampleTimingArray: nil,
                sampleSizeEntryCount: 1, sampleSizeArray: [count], sampleBufferOut: &sample) == noErr,
              let sample else { throw invalid }
        // With neither asynchronous nor temporal processing enabled, the callback finishes before return.
        var pixels: CVPixelBuffer?
        let clock = ProcessInfo.processInfo
        let start = clock.systemUptime
        let status = VTDecompressionSessionDecodeFrame(session, sampleBuffer: sample, flags: [],
                                                       infoFlagsOut: nil) { result, _, image, _, _ in
            if result == noErr { pixels = image }
        }
        let decoded = clock.systemUptime
        guard status == noErr, let pixels,
              CVPixelBufferGetPixelFormatType(pixels) == kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange,
              CVPixelBufferGetPlaneCount(pixels) == 2,
              CVPixelBufferGetWidth(pixels) == width + width % 2,
              CVPixelBufferGetHeight(pixels) == height + height % 2 else { throw invalid }
        if hardware == nil, #available(iOS 17, macOS 13, *) {
            var property: Unmanaged<CFTypeRef>?
            let copied = withUnsafeMutablePointer(to: &property) { pointer in
                VTSessionCopyProperty(session, key: kVTDecompressionPropertyKey_UsingHardwareAcceleratedVideoDecoder,
                                      allocator: kCFAllocatorDefault, valueOut: pointer)
            }
            if copied == noErr { hardware = property?.takeRetainedValue() as? Bool }
        }
        return Surface(pixels: pixels, decode: decoded - start)
    }

    func image(from surface: Surface) throws -> CGImage {
        let clock = ProcessInfo.processInfo
        let converting = clock.systemUptime
        let result = try rgb(surface.pixels)
        timing = PCVideoFrameTiming(decode: surface.decode, conversion: clock.systemUptime - converting)
        return result
    }

    private func rgb(_ pixels: CVPixelBuffer) throws -> CGImage {
        let invalid = PCDecoder.Failure.video
        let w = CVPixelBufferGetWidth(pixels), h = CVPixelBufferGetHeight(pixels)
        guard CVPixelBufferLockBaseAddress(pixels, .readOnly) == kCVReturnSuccess else { throw invalid }
        defer { CVPixelBufferUnlockBaseAddress(pixels, .readOnly) }
        func plane(_ index: Int) throws -> vImage_Buffer {
            guard let base = CVPixelBufferGetBaseAddressOfPlane(pixels, index) else { throw invalid }
            return vImage_Buffer(data: base, height: vImagePixelCount(CVPixelBufferGetHeightOfPlane(pixels, index)),
                                 width: vImagePixelCount(CVPixelBufferGetWidthOfPlane(pixels, index)),
                                 rowBytes: CVPixelBufferGetBytesPerRowOfPlane(pixels, index))
        }
        var luma = try plane(0), chroma = try plane(1)
        // Use the same explicit BT.601 conversion for pooled surfaces
        // and for the fallback. Never wait for an image held by the UI.
        func write(_ data: UnsafeMutableRawPointer, _ stride: Int) throws {
            var output = vImage_Buffer(data: data, height: vImagePixelCount(h), width: vImagePixelCount(w),
                                       rowBytes: stride)
            guard vImageConvert_420Yp8_CbCr8ToARGB8888(&luma, &chroma, &output, &conversion,
                    [3, 2, 1, 0], 255, vImage_Flags(kvImageNoFlags)) == kvImageNoError else { throw invalid }
        }
        let image: CGImage
        if let pooled = try rasters?.image(write) {
            image = pooled
        } else {
            guard let canvas = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                    space: CGColorSpaceCreateDeviceRGB(),
                    bitmapInfo: CGImageAlphaInfo.noneSkipFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue),
                  let data = canvas.data else { throw invalid }
            try write(data, canvas.bytesPerRow)
            guard let snapshot = canvas.makeImage() else { throw invalid }
            image = snapshot
        }
        if image.width == width && image.height == height { return image }
        guard let cropped = image.cropping(to: CGRect(x: 0, y: 0, width: width, height: height)),
              cropped.width == width, cropped.height == height else { throw invalid }
        return cropped
    }
}
