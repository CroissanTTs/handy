#if os(macOS)
import Foundation

/// Local sender measurements, scoped to one display connection. Media bytes include framing,
/// but exclude TLS, JSON and independent file transfers. ACK delay includes the viewer's work.
public struct MacHostMetrics {
    public internal(set) var feedback = MacInputFeedback()
    /// Currently applied media budget. Not a throughput sample or a pending request.
    public internal(set) var displayRate: PCDisplayRate
    public private(set) var captureMS = 0.0, encodeMS = 0.0
    public private(set) var firstAckMS: Double?
    public private(set) var ackMS: Double?
    public private(set) var pendingFrames = 0, pendingBytes = 0, peakPendingFrames = 0
    public private(set) var mediaBytes = 0
    public private(set) var fullFrames = 0, tileFrames = 0, cursorFrames = 0, skipped = 0
    /// Subset of cursorFrames sent without another desktop capture.
    public private(set) var earlyCursorFrames = 0
    /// Subset of tileFrames and mediaBytes sent while waiting for a large image's budget.
    public private(set) var earlyEditFrames = 0, earlyEditBytes = 0
    /// Cost at the configured rate, in seconds. Independent of timing and ACK measurements.
    public private(set) var lastJPEGCharge: TimeInterval?
    public private(set) var lastJPEGBytes = 0, softenedPreviews = 0
    /// Video is included in fullFrames. Report the last encoder's actual acceleration, if available.
    public private(set) var videoFrames = 0, videoBytes = 0, skippedVideoFrames = 0
    /// Locally counted subset of submitted video frames. No pixel data is retained.
    public private(set) var directVideoFrames = 0
    /// Disjoint subset painted directly into an owned VideoToolbox buffer.
    public private(set) var pooledVideoFrames = 0
    public private(set) var hardwareVideo: Bool?
    public private(set) var videoFallback = false
    public private(set) var patches = 0, references = 0
    /// Subset of tileFrames and mediaBytes, never an additional charge.
    public private(set) var repairFrames = 0, repairBytes = 0
    public private(set) var scrollFrames = 0, scrollBytes = 0
    public private(set) var framesPerSecond: Double?
    /// Excludes standalone sharpening and cursor packets. This is a sender count, not screen refresh.
    public private(set) var pictureUpdatesPerSecond: Double?
    public private(set) var bytesPerSecond: Double?

    private let start: TimeInterval
    private var sampleStart: TimeInterval
    private var sampleFrames = 0, samplePictures = 0, sampleBytes = 0

    init(start: TimeInterval, displayRate: PCDisplayRate = .kbps4096) {
        self.displayRate = displayRate
        self.start = start
        sampleStart = start
    }

    mutating func record(_ packet: MacFrameEncoder.Encoded?, began: TimeInterval,
                         captured: TimeInterval, now: TimeInterval, videoDropped: Bool = false) -> Bool {
        if packet?.earlyCursor == true {
            earlyCursorFrames += 1
        } else {
            captureMS = (captured - began) * 1000
            encodeMS = (now - captured) * 1000
        }
        if let packet {
            mediaBytes += packet.wire.count
            sampleFrames += 1
            if !packet.cursorOnly && !packet.isRepair { samplePictures += 1 }
            sampleBytes += packet.wire.count
            patches += packet.patches
            references += packet.references
            if let charge = packet.jpegCharge {
                lastJPEGBytes = packet.wire.count
                lastJPEGCharge = charge
                if packet.softened { softenedPreviews += 1 }
            }
            if packet.isVideo {
                videoFrames += 1
                if packet.usedCaptureSurface { directVideoFrames += 1 }
                else if packet.usedVideoSurface { pooledVideoFrames += 1 }
                videoBytes += packet.wire.count
                hardwareVideo = packet.hardwareVideo
            }
            if packet.videoFailed { videoFallback = true }
            if packet.early == .edit {
                earlyEditFrames += 1
                earlyEditBytes += packet.wire.count
            }
            if packet.isRepair {
                repairFrames += 1
                repairBytes += packet.wire.count
            }
            if packet.isScroll {
                scrollFrames += 1
                scrollBytes += packet.wire.count
            }
            if packet.cursorOnly { cursorFrames += 1 }
            else if packet.isScroll || packet.patches > 0 { tileFrames += 1 }
            else { fullFrames += 1 }
        } else if videoDropped {
            skippedVideoFrames += 1
        } else {
            skipped += 1
        }
        let duration = now - sampleStart
        guard duration >= 1 else { return false }
        framesPerSecond = Double(sampleFrames) / duration
        pictureUpdatesPerSecond = Double(samplePictures) / duration
        bytesPerSecond = Double(sampleBytes) / duration
        sampleFrames = 0
        samplePictures = 0
        sampleBytes = 0
        sampleStart = now
        return true
    }

    mutating func videoRejected() {
        videoFallback = true
        feedback.discardPending()
    }

    mutating func observe(_ window: MacFrameWindow) {
        pendingFrames = window.count
        pendingBytes = window.pendingBytes
        peakPendingFrames = max(peakPendingFrames, pendingFrames)
    }

    mutating func acknowledge(sent: TimeInterval, at now: TimeInterval, through sequence: UInt32? = nil) -> Bool {
        ackMS = (now - sent) * 1000
        var report = false
        if let sequence { report = feedback.acknowledge(sequence, at: now) }
        guard firstAckMS == nil else { return report }
        firstAckMS = (now - start) * 1000
        return true
    }
}
#endif
