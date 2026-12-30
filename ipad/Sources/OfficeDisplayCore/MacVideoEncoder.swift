#if os(macOS)
import CoreGraphics
import Foundation
import VideoToolbox

/// Owned by one MacFrameEncoder. No frame queue or predictor is shared across viewers.
final class MacVideoEncoder {
    typealias Submit = (VTCompressionSession, CVImageBuffer, CMTime, CMTime, CFDictionary?,
                        UnsafeMutablePointer<VTEncodeInfoFlags>?, @escaping VTCompressionOutputHandler) -> OSStatus
    static let submit: Submit = VTCompressionSessionEncodeFrame

    struct Picture {
        let body: Data
        let idr: Bool
    }

    // VideoToolbox can call back inline or on a worker. CompleteFrames joins that
    // callback before the owning encoder reads the result or submits another image.
    private final class Output: @unchecked Sendable {
        private let lock = NSLock()
        private var result: Result<CMSampleBuffer?, PCDecoder.Failure>?
        #if HANDY_VIDEO_TIMING
        private var arrived: UInt64 = 0
        var callbackTime: UInt64 { lock.withLock { arrived } }
        #endif

        func store(_ status: OSStatus, _ flags: VTEncodeInfoFlags, _ sample: CMSampleBuffer?) {
            lock.withLock {
                #if HANDY_VIDEO_TIMING
                arrived = clock_gettime_nsec_np(CLOCK_UPTIME_RAW)
                #endif
                // Only a single, successful drop with no output can leave the
                // predictor intact. A missing or contradictory result is unsafe.
                guard result == nil, status == noErr else { result = .failure(.video); return }
                switch (flags.contains(.frameDropped), sample) {
                case (true, nil): result = .success(nil)
                case (false, let sample?): result = .success(sample)
                default: result = .failure(.video)
                }
            }
        }

        func read() throws -> CMSampleBuffer? {
            try lock.withLock { try (result ?? .failure(.video)).get() }
        }
    }

    private let session: VTCompressionSession
    private let submitFrame: Submit
    private let width, height, limit: Int
    private var index: Int64 = 0
    private var canSkip = false
    private let fps: Int
    private static let invalid = PCDecoder.Failure.video
    let hardware: Bool?
    #if HANDY_VIDEO_TIMING
    struct Trial: Sendable {
        let index: Int64
        let submitted, callback, drained: UInt64
    }
    private(set) var trial: Trial?
    #endif

    init(width: Int, height: Int, rateKbps: Int, extendedGroup: Bool = false,
         cadence: MacStreamCadence = .standard, requireHardware: Bool = false,
         submitFrame: @escaping Submit = MacVideoEncoder.submit) throws {
        self.submitFrame = submitFrame
        fps = cadence.rawValue
        self.width = width
        self.height = height
        // Bound a video burst to half a second, including the adaptive-v3 envelope.
        limit = min(OfficeWire.mediaLimit - 19, rateKbps * 125 / 2 - 24)
        let codedWidth = width + width % 2, codedHeight = height + height % 2
        let attributes: [CFString: Any] = [
            kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_32BGRA,
            kCVPixelBufferWidthKey: codedWidth, kCVPixelBufferHeightKey: codedHeight,
            kCVPixelBufferIOSurfacePropertiesKey: [:] as [String: Any]
        ]
        let hardwareKey = requireHardware ? kVTVideoEncoderSpecification_RequireHardwareAcceleratedVideoEncoder
                                         : kVTVideoEncoderSpecification_EnableHardwareAcceleratedVideoEncoder
        let specification = [hardwareKey: true]
        var created: VTCompressionSession?
        guard VTCompressionSessionCreate(allocator: kCFAllocatorDefault, width: Int32(codedWidth),
            height: Int32(codedHeight), codecType: kCMVideoCodecType_H264,
            encoderSpecification: specification as CFDictionary, imageBufferAttributes: attributes as CFDictionary,
            compressedDataAllocator: nil, outputCallback: nil, refcon: nil,
            compressionSessionOut: &created) == noErr, let created else { throw Self.invalid }
        let settings: [CFString: Any] = [
            kVTCompressionPropertyKey_RealTime: true,
            kVTCompressionPropertyKey_AllowFrameReordering: false,
            kVTCompressionPropertyKey_ProfileLevel: kVTProfileLevel_H264_Baseline_AutoLevel,
            kVTCompressionPropertyKey_ExpectedFrameRate: fps,
            // Ordered PC streams restart at an IDR on every encoder change.
            // Reduce periodic refresh bursts while the same predictor remains valid.
            kVTCompressionPropertyKey_MaxKeyFrameInterval: (extendedGroup ? 5 : 2) * fps,
            kVTCompressionPropertyKey_AverageBitRate: rateKbps * 850,
            kVTCompressionPropertyKey_YCbCrMatrix: kCMFormatDescriptionYCbCrMatrix_ITU_R_601_4
        ]
        guard VTSessionSetProperties(created, propertyDictionary: settings as CFDictionary) == noErr else {
            VTCompressionSessionInvalidate(created)
            throw Self.invalid
        }
        if extendedGroup && cadence == .smooth && rateKbps >= 4096 {
            // A single decoder consumes this ordered TCP stream from its
            // initial IDR. Avoid forcing a large refresh every five seconds.
            // Resize, reconfiguration, rejected predictors and returns from
            // tiles still need a fresh IDR. Keep the regular interval if
            // the driver declines this hint. It can also insert earlier IDRs.
            _ = VTSessionSetProperty(created, key: kVTCompressionPropertyKey_MaxKeyFrameInterval,
                                     value: NSNumber(value: Int32.max))
        }
        guard VTCompressionSessionPrepareToEncodeFrames(created) == noErr else {
            VTCompressionSessionInvalidate(created)
            throw Self.invalid
        }
        session = created
        var value: Unmanaged<CFTypeRef>?
        let copied = withUnsafeMutablePointer(to: &value) { pointer in
            VTSessionCopyProperty(created, key: kVTCompressionPropertyKey_UsingHardwareAcceleratedVideoEncoder,
                                  allocator: kCFAllocatorDefault, valueOut: pointer)
        }
        hardware = copied == noErr ? value?.takeRetainedValue() as? Bool : nil
    }

    deinit { VTCompressionSessionInvalidate(session) }

    private func newBuffer() throws -> CVPixelBuffer {
        var value: CVPixelBuffer?
        guard let pool = VTCompressionSessionGetPixelBufferPool(session),
              CVPixelBufferPoolCreatePixelBuffer(nil, pool, &value) == kCVReturnSuccess, let value,
              CVPixelBufferGetWidth(value) == width + width % 2,
              CVPixelBufferGetHeight(value) == height + height % 2,
              CVPixelBufferGetPixelFormatType(value) == kCVPixelFormatType_32BGRA else { throw Self.invalid }
        return value
    }

    /// The display rectangle can be one pixel smaller than the coded H.264
    /// rectangle. Neither rectangle includes the allocator's row alignment.
    static func fitsFullFrame(_ buffer: CVPixelBuffer, width: Int, height: Int) -> Bool {
        guard (1...4096).contains(width), (1...4096).contains(height) else { return false }
        let w = width + width % 2, h = height + height % 2
        let pitch = CVPixelBufferGetBytesPerRow(buffer)
        return CVPixelBufferGetPixelFormatType(buffer) == kCVPixelFormatType_32BGRA &&
            CVPixelBufferGetWidth(buffer) == w && CVPixelBufferGetHeight(buffer) == h &&
            (w * 4...4096 * 4).contains(pitch) && pitch.isMultiple(of: 4) &&
            CVPixelBufferGetDataSize(buffer) >= pitch * h
    }

    func makeFullSurface() -> CVPixelBuffer? {
        guard hardware == true, let pixels = try? newBuffer(),
              Self.fitsFullFrame(pixels, width: width, height: height) else { return nil }
        return pixels
    }

    /// Start the hardware on a private, solid surface. The first desktop submitted
    /// afterwards must reset the predictor. No packet is returned to the caller.
    func prepareIndependentStart() throws {
        guard index == 0, let pixels = makeFullSurface(),
              CVPixelBufferLockBaseAddress(pixels, []) == kCVReturnSuccess else { throw Self.invalid }
        do {
            defer { CVPixelBufferUnlockBaseAddress(pixels, []) }
            guard let base = CVPixelBufferGetBaseAddress(pixels) else { throw Self.invalid }
            memset(base, 0xff, CVPixelBufferGetBytesPerRow(pixels) * CVPixelBufferGetHeight(pixels))
        }
        guard try encodeFull(pixels).idr else { throw Self.invalid }
    }

    private func buffer(_ bitmap: CGContext, area: PCRegion?) throws -> CVPixelBuffer {
        let value = try newBuffer()
        guard bitmap.width == width, bitmap.height == height, bitmap.bitsPerPixel == 32,
              let source = bitmap.data, CVPixelBufferLockBaseAddress(value, []) == kCVReturnSuccess
        else { throw Self.invalid }
        defer { CVPixelBufferUnlockBaseAddress(value, []) }
        guard let destination = CVPixelBufferGetBaseAddress(value) else { throw Self.invalid }
        let stride = CVPixelBufferGetBytesPerRow(value)
        if let area {
            // H3 keeps the negotiated AVC dimensions. No decoder paints the
            // exterior. Give it flat padding instead of coding the whole
            // editor again on each periodic keyframe. Never edit the capture.
            guard area.x + area.width <= width, area.y + area.height <= height else { throw Self.invalid }
            let bytes = stride * CVPixelBufferGetHeight(value)
            guard bytes <= CVPixelBufferGetDataSize(value) else { throw Self.invalid }
            memset(destination, 0, bytes)
            let start = area.x * 4
            for y in area.y..<(area.y + area.height) {
                let row = destination + y * stride
                memcpy(row + start, source + y * bitmap.bytesPerRow + start, area.width * 4)
                if width % 2 != 0 { memcpy(row + width * 4, row + (width - 1) * 4, 4) }
            }
        } else if width.isMultiple(of: 2), stride == width * 4, stride == bitmap.bytesPerRow {
            // A tightly packed surface has no row or right-edge padding.
            guard height * stride <= CVPixelBufferGetDataSize(value) else { throw Self.invalid }
            memcpy(destination, source, height * stride)
        } else {
            for y in 0..<height {
                let row = destination + y * stride
                memcpy(row, source + y * bitmap.bytesPerRow, width * 4)
                if width % 2 != 0 { memcpy(row + width * 4, row + (width - 1) * 4, 4) }
            }
        }
        if height % 2 != 0 {
            memcpy(destination + height * stride, destination + (height - 1) * stride, (width + width % 2) * 4)
        }
        return value
    }

    /// Skip one encoder tick without advancing the wire sequence.
    struct Dropped: Error {}

    func encode(_ bitmap: CGContext, area: PCRegion? = nil, restart: Bool = false) throws -> Picture {
        try compress(buffer(bitmap, area: area), region: area != nil, restart: restart)
    }

    func encodeFull(_ pixels: CVPixelBuffer, captured: Bool = false) throws -> Picture {
        guard Self.fitsFullFrame(pixels, width: width, height: height),
              !captured || (width.isMultiple(of: 2) && height.isMultiple(of: 2)) else { throw Self.invalid }
        return try compress(pixels, region: false, restart: false, captured: captured)
    }

    private func compress(_ pixels: CVPixelBuffer, region: Bool, restart: Bool, captured: Bool = false) throws -> Picture {
        // The session already specifies BT.601. Never write attachments to a
        // capture. Even a separate wrapper can share them via the IOSurface.
        if !captured {
            CVBufferSetAttachment(pixels, kCVImageBufferYCbCrMatrixKey, kCVImageBufferYCbCrMatrix_ITU_R_601_4,
                                  .shouldPropagate)
        }
        // The region header needs eight additional bytes. A padded picture
        // that cannot fit must be discarded, never relabelled as full H1.
        let limit = self.limit - (region ? 8 : 0)
        let output = Output()
        let time = CMTime(value: index, timescale: Int32(fps))
        let independent = restart || index == 0
        let force = [kVTEncodeFrameOptionKey_ForceKeyFrame: true] as CFDictionary
        #if HANDY_VIDEO_TIMING
        let submitted = clock_gettime_nsec_np(CLOCK_UPTIME_RAW)
        #endif
        let status = submitFrame(session, pixels, time,
            CMTime(value: 1, timescale: time.timescale), independent ? force : nil, nil) { status, flags, sample in
                output.store(status, flags, sample)
            }
        guard status == noErr,
              VTCompressionSessionCompleteFrames(session, untilPresentationTimeStamp: .invalid) == noErr
        else { throw Self.invalid }
        #if HANDY_VIDEO_TIMING
        trial = Trial(index: index, submitted: submitted, callback: output.callbackTime,
                      drained: clock_gettime_nsec_np(CLOCK_UPTIME_RAW))
        #endif
        guard let sample = try output.read() else {
            // Never wait indefinitely for a first picture or a stalled encoder.
            guard !independent, canSkip else { throw Self.invalid }
            canSkip = false
            index += 1
            throw Dropped()
        }
        guard CMSampleBufferGetNumSamples(sample) == 1,
              let format = CMSampleBufferGetFormatDescription(sample),
              let block = CMSampleBufferGetDataBuffer(sample) else { throw Self.invalid }
        var length: Int32 = 0
        func parameter(_ number: Int) throws -> Data {
            var bytes: UnsafePointer<UInt8>?, count = 0
            guard CMVideoFormatDescriptionGetH264ParameterSetAtIndex(format, parameterSetIndex: number,
                parameterSetPointerOut: &bytes, parameterSetSizeOut: &count, parameterSetCountOut: nil,
                nalUnitHeaderLengthOut: &length) == noErr, let bytes, (2...4096).contains(count)
            else { throw Self.invalid }
            return Data(bytes: bytes, count: count)
        }
        let sps = try parameter(0), pps = try parameter(1)
        let picture = try Self.annexB(block, length: Int(length), sps: sps, pps: pps, limit: limit)
        guard !independent || picture.idr else { throw Self.invalid }
        canSkip = true
        index += 1
        return picture
    }

    /// Keep the sample alive until every NAL is in the owned output. A length
    /// field or slice may straddle segments, so only borrow a complete block.
    static func annexB(_ block: CMBlockBuffer, length: Int, sps: Data, pps: Data, limit: Int) throws -> Picture {
        let size = CMBlockBufferGetDataLength(block)
        guard size > 0, size <= limit else { throw invalid }
        var contiguous = 0
        var address: UnsafeMutablePointer<Int8>?
        if CMBlockBufferGetDataPointer(block, atOffset: 0, lengthAtOffsetOut: &contiguous,
            totalLengthOut: nil, dataPointerOut: &address) == noErr, contiguous == size, let address {
            return try withExtendedLifetime(block) {
                let bytes = UnsafeRawBufferPointer(start: address, count: size)
                return try annexB(bytes, length: length, sps: sps, pps: pps, limit: limit)
            }
        }
        var copy = Data(count: size)
        let status = copy.withUnsafeMutableBytes {
            CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: size, destination: $0.baseAddress!)
        }
        guard status == noErr else { throw invalid }
        return try annexB(copy, length: length, sps: sps, pps: pps, limit: limit)
    }

    static func annexB(_ data: Data, length: Int, sps: Data, pps: Data, limit: Int) throws -> Picture {
        try data.withUnsafeBytes { try annexB($0, length: length, sps: sps, pps: pps, limit: limit) }
    }

    /// Validate the entire picture before copying any slices. Parameter sets
    /// from the format description precede all original metadata on an IDR.
    private static func annexB(_ data: UnsafeRawBufferPointer, length: Int, sps: Data, pps: Data,
                               limit: Int) throws -> Picture {
        guard [1, 2, 4].contains(length), data.count <= limit,
              let base = data.baseAddress?.assumingMemoryBound(to: UInt8.self),
              sps.first.map({ $0 & 31 }) == 7, pps.first.map({ $0 & 31 }) == 8 else { throw invalid }
        var offset = 0, size = 0, slices = [Range<Int>](), kind: UInt8?
        while offset < data.count {
            guard data.count - offset >= length, slices.count < 254 else { throw invalid }
            var count = 0
            for _ in 0..<length {
                count = (count << 8) | Int(data[offset])
                offset += 1
            }
            guard count >= 2, count <= data.count - offset, data[offset] & 128 == 0 else { throw invalid }
            let type = data[offset] & 31
            let range = offset..<(offset + count)
            offset += count
            switch type {
            case 1, 5:
                guard kind == nil || kind == type else { throw invalid }
                kind = type
            case 6, 12: break
            case 7, 8, 9: continue
            default: throw invalid
            }
            size += count + 4
            guard size <= limit else { throw invalid }
            slices.append(range)
        }
        guard let kind else { throw invalid }
        if kind == 5 { size += sps.count + pps.count + 8 }
        guard size <= limit else { throw invalid }
        var body = Data(capacity: size)
        if kind == 5 {
            body.append(contentsOf: [0, 0, 0, 1])
            body.append(sps)
            body.append(contentsOf: [0, 0, 0, 1])
            body.append(pps)
        }
        for range in slices {
            body.append(contentsOf: [0, 0, 0, 1])
            body.append(base + range.lowerBound, count: range.count)
        }
        return Picture(body: body, idr: kind == 5)
    }
}
#endif
