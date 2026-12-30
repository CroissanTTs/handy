import Foundation

/// Keep the AVC failure local to this connection. Never resume from a lost reference frame.
final class PCMediaStream {
    enum Result {
        case waiting, repair, deferred(UInt32), frame(PCFrame)
    }

    private var video: Bool
    private var failedVideo = false
    private var needsReset = false
    private var decoder: PCDecoder
    let dictionary: Bool
    let regions: Bool
    var hardwareVideo: Bool? { decoder.hardwareVideo }
    var videoTiming: PCVideoFrameTiming? { decoder.video?.timing }

    init(video: Bool, dictionary: Bool = false, regions: Bool = false) {
        self.video = video
        self.dictionary = dictionary
        self.regions = regions && dictionary
        self.decoder = PCDecoder(dictionary: dictionary, regions: self.regions)
    }

    /// A host that advertised live H.264 may start it after an office-only
    /// request. Do not reset the canvas, tile dictionary or a failed predictor.
    func allowRequestedVideo() {
        if !failedVideo { video = true }
    }

    /// The host may have discarded several in-flight pictures. A fresh
    /// decoder forgets both the previous sequence and all reference images.
    func discardDisplay() {
        decoder = PCDecoder(dictionary: dictionary, regions: regions)
        needsReset = false
    }

    var deferredVideoDecode: TimeInterval? { decoder.deferredVideo?.surface.decode }
    var hasDeferredVideo: Bool { deferredVideoDecode != nil }
    func discardDeferredVideo() { decoder.discardDeferredVideo() }
    var retainedScrollBytes: Int { decoder.retainedScrollBytes }
    func releaseUnusedSurfaces() { decoder.releaseUnusedSurfaces() }

    private func repairVideo() -> Result {
        decoder = PCDecoder(dictionary: dictionary, regions: regions)
        failedVideo = true
        needsReset = true
        return .repair
    }

    func takeVideo() -> Result {
        do {
            guard let frame = try decoder.takeVideo() else { return .waiting }
            return .frame(frame)
        } catch {
            return repairVideo()
        }
    }

    func consume(_ kind: OfficeWire.Kind, _ data: Data, geometry: (Int, Int),
                 deferVideo: Bool = false) throws -> Result {
        if needsReset {
            // A V2 patch cannot recreate the canvas lost with the predictor.
            guard (kind == .visual && (!regions || data.first == 1)) ||
                    (kind == .tiles && data.dropFirst().first.map({ $0 & 1 == 1 }) == true)
            else { return .waiting }
            needsReset = false
        }
        if kind == .h264 && failedVideo { throw PCDecoder.Failure.video }
        // An F cursor or patch may need the most recent decoded desktop.
        if kind != .h264, hasDeferredVideo, case .repair = takeVideo() { return .repair }
        do {
            if kind == .h264 && !video { throw PCDecoder.Failure.unsupported }
            guard let frame = try decoder.decode(kind, data, deferVideo: deferVideo) else {
                guard let pending = decoder.deferredVideo else { return .waiting }
                guard (pending.width, pending.height) == geometry else { throw PCDecoder.Failure.header }
                return .deferred(pending.sequence)
            }
            guard (frame.image.width, frame.image.height) == geometry else { throw PCDecoder.Failure.header }
            return .frame(frame)
        } catch where kind == .h264 {
            return repairVideo()
        }
    }
}
