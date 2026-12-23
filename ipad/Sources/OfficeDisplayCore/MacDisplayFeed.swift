#if os(macOS)
import Foundation
import ScreenCaptureKit
import VideoToolbox

/// A positive preflight does not imply that a subsequent direct capture
/// was accepted. Carry only this decision across the delegate boundary.
public struct MacCaptureRestriction: Error {
    public init() {}

    public static func matches(_ error: Error) -> Bool {
        if error is Self { return true }
        let error = error as NSError
        guard error.domain == SCStreamError.errorDomain else { return false }
        switch SCStreamError.Code(rawValue: error.code) {
        case .userDeclined, .userStopped, .missingEntitlements: return true
        default: return false
        }
    }
}

/// Serial capture callbacks race the main-actor sampler. Keep one unconsumed
/// surface, never a queue of historical frames or work items.
final class MacLatestSurface<Surface>: @unchecked Sendable {
    private typealias Waiters = [UUID: AsyncStream<Void>.Continuation]
    private let lock = NSLock()
    private var closed = false
    private var restricted = false
    private var pending: Surface?
    private var waiters = Waiters()

    var waitingCount: Int { lock.withLock { waiters.count } }

    /// Wait only while the first raster is missing. A signal never owns a
    /// pixel buffer. The main actor must still check cancellation, restrictions
    /// and the newest surface after waking, even if the deadline won the race.
    func waitForChange(until deadline: ContinuousClock.Instant) async throws {
        try Task.checkCancellation()
        let (signal, continuation) = AsyncStream<Void>.makeStream()
        let id = UUID()
        let registered = lock.withLock {
            guard !closed, pending == nil else { return false }
            waiters[id] = continuation
            return true
        }
        guard registered else { return }
        let timeout = Task {
            try await Task.sleep(until: deadline, clock: .continuous)
            continuation.finish()
        }
        defer {
            timeout.cancel()
            _ = lock.withLock { waiters.removeValue(forKey: id) }
        }
        // Finishing is idempotent and also works before iteration starts.
        for await _ in signal {}
        try Task.checkCancellation()
    }

    /// Only the first outstanding surface needs a wake-up.
    func offer(_ surface: Surface) -> Bool {
        var ready = Waiters()
        let wake = lock.withLock {
            guard !closed else { return false }
            let wake = pending == nil
            pending = surface
            if !waiters.isEmpty { swap(&ready, &waiters) }
            return wake
        }
        for waiter in ready.values { waiter.finish() }
        return wake
    }

    func take() throws -> Surface? {
        try lock.withLock {
            if restricted { throw MacCaptureRestriction() }
            guard !closed else { throw CancellationError() }
            defer { pending = nil }
            return pending
        }
    }

    func close(restricted: Bool = false) {
        var ready = Waiters()
        lock.withLock {
            self.restricted = self.restricted || restricted
            closed = true
            pending = nil
            swap(&ready, &waiters)
        }
        for waiter in ready.values { waiter.finish() }
    }
}

@available(macOS 14, *)
private final class DisplayOutput: NSObject, SCStreamOutput, SCStreamDelegate, @unchecked Sendable {
    let samples = MacLatestSurface<CVPixelBuffer>()
    let changed: @MainActor @Sendable () -> Void

    private let notifyOnStop: Bool

    init(notifyOnStop: Bool, changed: @escaping @MainActor @Sendable () -> Void) {
        self.notifyOnStop = notifyOnStop
        self.changed = changed
    }

    private func invalidate(restricted: Bool = false) {
        samples.close(restricted: restricted)
        // A protected viewer has no polling loop to detect an invalid frame.
        if notifyOnStop { DispatchQueue.main.async { [changed] in changed() } }
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        invalidate(restricted: MacCaptureRestriction.matches(error))
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sample: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen, sample.isValid,
              let attachments = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false)
                as? [[SCStreamFrameInfo: Any]],
              let raw = attachments.first?[.status] as? Int, let status = SCFrameStatus(rawValue: raw) else {
            return
        }
        switch status {
        case .idle, .started: return
        case .complete:
            guard CMSampleBufferDataIsReady(sample), let pixels = sample.imageBuffer else { return }
            if samples.offer(pixels) { DispatchQueue.main.async { [changed] in changed() } }
        case .blank, .suspended, .stopped:
            invalidate()
        @unknown default: invalidate()
        }
    }
}

/// A full converted surface knows its original stride. Subimages, screenshots
/// and app-created images cannot inherit that evidence from another CGImage.
public struct MacDisplayRaster: Sendable {
    public let image: CGImage
    let surfaceRowBytes: Int?
    private let opaqueSurface: OpaqueSurface?

    // ScreenCaptureKit hands out completed immutable frames. Keep the producer's
    // reference for the lifetime of the read. A generic CGImage cannot claim it.
    private struct OpaqueSurface: @unchecked Sendable {
        let buffer: CVPixelBuffer

        init?(_ source: CVPixelBuffer) {
            guard let opaque = CVBufferCopyAttachment(source, kCVImageBufferAlphaChannelIsOpaque, nil),
                  CFGetTypeID(opaque) == CFBooleanGetTypeID(), CFEqual(opaque, kCFBooleanTrue),
                  CVPixelBufferGetIOSurface(source) != nil else { return nil }
            buffer = source
        }
    }

    // Only a packed, unchanged sRGB capture can skip compositing. Additional
    // attachments (transfer function, clean aperture, matrix, etc.) could
    // change how VideoToolbox interprets the input compared with our own pool.
    var opaqueVideoBuffer: CVPixelBuffer? {
        guard let source = opaqueSurface?.buffer,
              let marker = CVBufferCopyAttachment(source, kCVImageBufferAlphaChannelIsOpaque, nil),
              CFGetTypeID(marker) == CFBooleanGetTypeID(), CFEqual(marker, kCFBooleanTrue),
              let color = CVBufferCopyAttachment(source, kCVImageBufferCGColorSpaceKey, nil),
              CFGetTypeID(color) == CGColorSpace.typeID, (color as! CGColorSpace).name == CGColorSpace.sRGB
        else { return nil }
        for mode in [CVAttachmentMode.shouldPropagate, .shouldNotPropagate] {
            if let values = CVBufferCopyAttachments(source, mode) {
                for (key, value) in values as NSDictionary {
                    guard let name = key as? String else { return nil }
                    if name == kCVImageBufferAlphaChannelIsOpaque as String ||
                        name == kCVImageBufferCGColorSpaceKey as String { continue }
                    // Core Video also supplies a neutral disparity on ordinary 2D images.
                    if #available(macOS 14, *), name == kCMFormatDescriptionExtension_HorizontalDisparityAdjustment as String,
                       (value as? NSNumber)?.doubleValue == 0 { continue }
                    return nil
                }
            }
        }
        return source
    }

    public init(image: CGImage) {
        self.image = image
        surfaceRowBytes = nil
        opaqueSurface = nil
    }

    @available(macOS 14, *)
    @MainActor
    init(buffer: CVPixelBuffer, width: Int, height: Int) throws {
        image = try MacDisplayFeed.convert(buffer, width: width, height: height)
        surfaceRowBytes = CVPixelBufferGetBytesPerRow(buffer)
        opaqueSurface = OpaqueSurface(buffer)
    }
}

/// Exactly one approved display and exclusion filter. The owner invalidates
/// this feed before changing viewer, display geometry or excluded processes.
@available(macOS 14, *)
@MainActor
public final class MacDisplayFeed {
    private let stream: SCStream
    private let output: DisplayOutput
    private let width, height: Int
    private var last: MacDisplayRaster?
    private var stopped = false

    static func configuration(width: Int, height: Int, cadence: MacStreamCadence,
                              loginWindow: Bool = false) -> SCStreamConfiguration {
        let config = SCStreamConfiguration()
        config.width = width
        config.height = height
        config.preservesAspectRatio = true
        config.showsCursor = false
        config.capturesAudio = false
        config.pixelFormat = kCVPixelFormatType_32BGRA
        config.colorSpaceName = CGColorSpace.sRGB
        config.queueDepth = loginWindow ? 3 : 4
        config.minimumFrameInterval = CMTime(value: 1, timescale: loginWindow ? 6 : Int32(cadence.rawValue))
        return config
    }

    public init(filter: SCContentFilter, width: Int, height: Int, cadence: MacStreamCadence,
                loginWindow: Bool = false, changed: @escaping @MainActor @Sendable () -> Void) throws {
        self.width = width
        self.height = height
        output = DisplayOutput(notifyOnStop: loginWindow, changed: changed)
        let config = Self.configuration(width: width, height: height, cadence: cadence, loginWindow: loginWindow)
        stream = SCStream(filter: filter, configuration: config, delegate: output)
        try stream.addStreamOutput(output, type: .screen,
                                   sampleHandlerQueue: DispatchQueue(label: "Handy.DisplayCapture"))
    }

    deinit {
        output.samples.close()
        if !stopped { stream.stopCapture(completionHandler: nil) }
    }

    public func start() async throws {
        guard !stopped else { throw CancellationError() }
        try await stream.startCapture()
        if stopped || Task.isCancelled {
            try? await stream.stopCapture()
            throw CancellationError()
        }
    }

    public func stop() {
        guard !stopped else { return }
        stopped = true
        output.samples.close()
        last = nil
        stream.stopCapture(completionHandler: nil)
    }

    static func convert(_ buffer: CVPixelBuffer, width: Int, height: Int) throws -> CGImage {
        guard CVPixelBufferGetWidth(buffer) == width, CVPixelBufferGetHeight(buffer) == height,
              CVPixelBufferGetPixelFormatType(buffer) == kCVPixelFormatType_32BGRA else {
            throw PCDecoder.Failure.header
        }
        var image: CGImage?
        guard VTCreateCGImageFromCVPixelBuffer(buffer, options: nil, imageOut: &image) == noErr,
              let image else { throw PCDecoder.Failure.image }
        return image
    }

    /// Wait only for initial delivery. During a still screen, keep the current
    /// image for cursor updates and lossless repairs without starting a capture.
    public func image() async throws -> CGImage { try await raster().image }

    public func raster() async throws -> MacDisplayRaster {
        let deadline = last == nil ? ContinuousClock.now + .seconds(2) : nil
        while !stopped {
            try Task.checkCancellation()
            if let buffer = try output.samples.take() {
                last = try MacDisplayRaster(buffer: buffer, width: width, height: height)
            }
            if let last { return last }
            guard let deadline, ContinuousClock.now < deadline else { throw PCDecoder.Failure.image }
            try await output.samples.waitForChange(until: deadline)
        }
        throw CancellationError()
    }
}
#endif
