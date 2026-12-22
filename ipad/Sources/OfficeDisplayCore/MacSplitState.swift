import Foundation

/// Only the receiver owns the current display nonce. The caller checks the
/// authorized Ed25519 key, the signed nonce and TLS protocol before binding.
struct MacSplitState: Equatable {
    enum Phase: Equatable {
        case legacy
        case configuring(String)
        case view
        case preparing(String)
        case announced(String)
        case bound
    }
    private(set) var phase: Phase
    private(set) var boundParent: String?
    private(set) var reportsDesktopEnd = false
    init(parent: String? = nil) {
        phase = parent.map(Phase.configuring) ?? .legacy
    }
    var enabled: Bool { phase != .legacy }
    var control: Bool {
        switch phase {
        case .preparing, .announced, .bound: return true
        default: return false
        }
    }
    mutating func configure(controller: Bool, request: Bool?, allowed: Bool) -> Bool {
        switch phase {
        case .legacy: return request == nil
        case .configuring(let parent):
            guard !controller, let request else { return false }
            phase = request && allowed ? .preparing(parent) : .view
            return true
        default: return !controller && (request == nil || request == control)
        }
    }
    mutating func announce() {
        if case .preparing(let parent) = phase { phase = .announced(parent) }
    }
    mutating func bind(parent: String) -> Bool {
        guard case .announced(let expected) = phase, parent == expected else { return false }
        boundParent = expected
        phase = .bound
        return true
    }
    mutating func confirmDesktopEnd(_ data: Data, fromInput: Bool, ready: Bool) -> Bool {
        guard ready, !fromInput, !reportsDesktopEnd, PCDesktopEnd.exactSupport(data) else { return false }
        reportsDesktopEnd = true
        return true
    }
    func accepts(_ type: String, fromInput: Bool) -> Bool {
        if fromInput && phase != .bound { return false }
        switch type {
        case "ack", "config", "video_error", "display_pause", PCDesktopEnd.support: return !fromInput
        case "stop", "pong": return true
        case PCInputClipboard.write: return fromInput && phase == .bound
        case "move_abs", "pointer_button", "pointer_wheel", "move", "wheel", "button", "key", "text":
            return fromInput ? phase == .bound : phase == .legacy
        default: return false
        }
    }
}
