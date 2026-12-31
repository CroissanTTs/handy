import Foundation

/// One ordered exchange at a time. While a reply is in flight the caller
/// keeps the current UI intent, then calls request again after confirm.
struct PCDisplayPause {
    static let capability = "display-pause-v1"
    static let idleTimeout: TimeInterval = 15
    private(set) var paused = false
    private(set) var pending: Bool?
    // A switch discards the local canvas immediately. If the preceding
    // Windows input marker has not arrived, the next pause must wait for
    // its pong even if the viewer comes back before then.
    private var refreshAfterFence = false
    var blocksMedia: Bool { paused || pending != nil || refreshAfterFence }

    mutating func request(_ desired: Bool, waitingForFence: Bool = false) -> Bool? {
        guard pending == nil else { return nil }
        if waitingForFence {
            if desired { refreshAfterFence = true }
            return nil
        }
        let pause = desired || refreshAfterFence
        guard pause != paused else { return nil }
        refreshAfterFence = false
        pending = pause
        return pause
    }

    mutating func confirm(_ value: Bool) throws {
        guard pending == value else { throw OfficeWire.Failure.invalidConfiguration }
        paused = value
        pending = nil
    }

    static func packet(_ paused: Bool, reply: Bool = false) throws -> Data {
        try OfficeWire.message(["type": reply ? "display_paused" : "display_pause", "paused": paused])
    }

    static func value(_ data: Data, reply: Bool = false) throws -> Bool {
        struct Message: Decodable { let type: String, paused: Bool }
        let message = try JSONDecoder().decode(Message.self, from: data)
        guard message.type == (reply ? "display_paused" : "display_pause") else {
            throw OfficeWire.Failure.invalidConfiguration
        }
        return message.paused
    }
}

/// Windows RC 12 confirms split input after the replacement display ACK.
/// macOS currently exchanges its fence before display_paused(false). The
/// ordered single-stream path and read-only viewers need no extra round trip.
enum PCInputResume {
    case unused, ready, picture, marker

    init(_ features: PCFeatures? = nil) {
        if let features, features.splitInput && features.canPauseDisplay && !features.macOS {
            self = .ready
        } else {
            self = .unused
        }
    }

    var waiting: Bool { self == .picture || self == .marker }
    var waitingForFence: Bool { self == .marker }

    mutating func pause() -> Bool {
        guard self == .ready else { return false }
        self = .picture
        return true
    }

    mutating func presented() -> Bool {
        guard self == .picture else { return false }
        self = .marker
        return true
    }

    mutating func fence() -> Bool {
        guard self == .marker else { return false }
        self = .ready
        return true
    }
}
