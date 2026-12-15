import Foundation

/// Keep the AVC failure local to this connection. Never resume from a lost reference frame.
final class PCMediaStream {
    enum Result {
        case waiting, repair, frame(PCFrame)
    }

    private let video: Bool
    private var failedVideo = false
    private var needsReset = false
    private var decoder: PCDecoder
    let dictionary: Bool
    var hardwareVideo: Bool? { decoder.hardwareVideo }

    init(video: Bool, dictionary: Bool = false) {
        self.video = video
        self.dictionary = dictionary
        self.decoder = PCDecoder(dictionary: dictionary)
    }

    func consume(_ kind: OfficeWire.Kind, _ data: Data, geometry: (Int, Int)) throws -> Result {
        if needsReset {
            guard kind == .visual || (kind == .tiles && data.dropFirst().first.map({ $0 & 1 == 1 }) == true)
            else { return .waiting }
            needsReset = false
        }
        if kind == .h264 && failedVideo { throw PCDecoder.Failure.video }
        do {
            if kind == .h264 && !video { throw PCDecoder.Failure.unsupported }
            guard let frame = try decoder.decode(kind, data) else { return .waiting }
            guard (frame.image.width, frame.image.height) == geometry else { throw PCDecoder.Failure.header }
            return .frame(frame)
        } catch where kind == .h264 {
            decoder = PCDecoder(dictionary: dictionary)
            failedVideo = true
            needsReset = true
            return .repair
        }
    }
}
