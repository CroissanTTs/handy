import Foundation
import Network
import Security

/// Negotiated on the authenticated desktop only. This is a notification
/// preference, independent of identity, input grants and release authority.
enum PCDesktopEnd {
    static let capability = "desktop-end-v1"
    static let support = "desktop_end_support"
    static let replaced = "desktop_replaced"

    static func acknowledgement(mode: PCMode, capabilities: [String]?) throws -> Data? {
        guard mode.displays, capabilities?.contains(capability) == true else { return nil }
        return try OfficeWire.jsonPacket(["type": support])
    }

    static func exactSupport(_ bytes: Data) -> Bool {
        // JSONDecoder coalesces duplicate keys. Neither literal in this
        // single-field object can contain a comma, including in escaped form.
        guard !bytes.contains(0x2C),
              let object = try? JSONDecoder().decode([String: String].self, from: bytes) else { return false }
        return object == ["type": support]
    }
}

/// Optional, privacy-preserving detail on a signed desktop refusal. An
/// unknown value is treated like a legacy -3, never a request to re-pair.
public enum PCDesktopConflict: String, Sendable {
    case active = "desktop_active"
    case paused = "desktop_paused"
    case controller = "controller_active"
    case approval = "approval_pending"
    case temporary = "temporary_access"
    case transfer = "transfer_active"
    case transition = "desktop_transition"
    case unspecified = "unspecified"

    var explanation: String {
        switch self {
        case .active: return "已有桌面正在使用，请切回原窗口或先断开该桌面"
        case .paused: return "已有桌面在后台保持连接，请切回或关闭原标签"
        case .controller: return "已有键鼠连接，请先断开原来的仅控制会话"
        case .approval: return "对方正在核对连接请求，请稍后重试"
        case .temporary: return "对方仍有临时访问，请先结束临时连接"
        case .transfer: return "另一台设备正在传输文件，请在传输结束后重试"
        case .transition: return "原连接正在建立或释放，请稍后重试"
        case .unspecified: return "远端显示已占用"
        }
    }
}

/// Only stable, allow-listed facts are carried out of the session. Never put
/// an untrusted status string, peer label or network address into a dialog.
public enum PCInterruptionReason: Equatable, Sendable {
    case transport, retryFailed, hostEnded, replaced, accessChanged, binding, busy, unsupportedLogin, unknown

    public var canRetry: Bool {
        switch self {
        case .transport, .retryFailed, .hostEnded, .unknown: return true
        case .replaced, .accessChanged, .binding, .busy, .unsupportedLogin: return false
        }
    }

    static func remote(_ value: String?) -> Self {
        switch value {
        case PCDesktopEnd.replaced: return .replaced
        case "access_revoked": return .accessChanged
        default: return .hostEnded
        }
    }
}

/// A protocol refusal or deliberate disconnect must never be inferred from localized UI strings.
enum PCEndCause: Equatable {
    case network, busy, terminal, pairingRequired
    case occupied(PCDesktopNotice, retryAsBusy: Bool)
    case interruption(PCInterruptionReason)

    func interruption(afterRetry: Bool) -> PCInterruptionReason {
        switch self {
        case .network: return afterRetry ? .retryFailed : .transport
        case .terminal: return .unknown
        case .busy, .occupied: return .busy
        case .pairingRequired: return .accessChanged
        case .interruption(let reason): return reason
        }
    }

    // A legacy refusal may not name the owner or give a reason. Preserve
    // its existing recovery policy independently of the foreground prompt.
    static func refusal(_ raw: String?, offer: String?, mode: PCMode, split: Bool) -> (String, Self) {
        if raw == "host_locked" { return ("暂时无法接入这台 Mac", .busy) }
        let conflict = raw.flatMap(PCDesktopConflict.init(rawValue:)) ?? .unspecified
        let retry = conflict == .transition || (conflict == .unspecified && !split)
        let notice = PCDesktopNotice(reason: conflict, offer: mode == .desktop ? offer : nil)
        return (conflict.explanation, .occupied(notice, retryAsBusy: retry))
    }

    var recoveryCause: Self {
        guard case let .occupied(_, retry) = self else { return self }
        return retry ? .busy : .terminal
    }

    static func transport(_ error: NWError?) -> Self {
        guard let error else { return .network }  // EOF without a stop/disconnect message.
        switch error {
        case .posix(.EACCES), .posix(.EPERM), .posix(.EINVAL), .posix(.ECANCELED): return .terminal
        case .posix, .dns: return .network
        case .tls(let status):
            return status == errSSLClosedAbort || status == errSSLClosedNoNotify ? .network : .terminal
        default: return .terminal
        }
    }

    static func peer(_ code: Int?, streaming: Bool = false) -> Self {
        switch code {
        case -3: return .busy
        case -5: return .network
        // Windows uses -7 for a missed desktop heartbeat and for unrelated file errors.
        case -7 where streaming: return .network
        default: return .terminal
        }
    }
}

public struct PCRecoveryReport: Equatable, Sendable {
    public let interruptions: Int
    public let attempts: Int
    /// From noticing the disconnect to accepting the first new frame or controller state.
    public let elapsedMS: Int
}

struct PCRecoveryPlan {
    struct Retry {
        let attempt, delay: Int
        let notBefore: TimeInterval

        // The active-session deadline pauses in the background. The minimum
        // interval between network attempts can elapse without a running task.
        func remaining(at now: TimeInterval) -> TimeInterval {
            max(0, min(Double(delay), notBefore - now))
        }
    }

    static let delays = [1, 2, 4]
    private var onlineSince: TimeInterval?
    private var interruptedAt: TimeInterval?
    private var attemptsUsed = 0
    private var interruptions = 0
    private var attemptsThisTime = 0
    private var displayReturn: (at: TimeInterval, idleDeadline: TimeInterval)?

    var expires: TimeInterval? { interruptedAt.map { $0 + 20 } }

    mutating func becameReady(at now: TimeInterval) -> PCRecoveryReport? {
        displayReturn = nil
        guard onlineSince == nil else { return nil }
        onlineSince = now
        guard let start = interruptedAt else { return nil }
        interruptedAt = nil
        return PCRecoveryReport(interruptions: interruptions, attempts: attemptsThisTime,
                                elapsedMS: Int(max(0, now - start) * 1000))
    }

    /// Count foreground time only, both for the deadline and for earning a fresh budget.
    mutating func pause(for interval: TimeInterval, resumingDisplayAt resumed: TimeInterval? = nil) {
        let elapsed = max(0, interval)
        interruptedAt = interruptedAt.map { $0 + elapsed }
        onlineSince = onlineSince.map { $0 + elapsed }
        // A suspended process can learn about the peer's 15 s idle timeout
        // only after waking. No timer, dial or extension of the host lease.
        displayReturn = nil
        if let resumed, onlineSince != nil, interruptedAt == nil, elapsed > PCDisplayPause.idleTimeout {
            displayReturn = (resumed, resumed - elapsed + PCDisplayPause.idleTimeout)
        }
    }

    mutating func retry(_ cause: PCEndCause, at now: TimeInterval, interruptedOpening: Bool = false,
                        failedAt: TimeInterval? = nil) -> Retry? {
        defer { displayReturn = nil }
        // An occupied desktop is retryable only while the previous socket is being released.
        guard cause == .network || (cause == .busy && interruptedAt != nil) else { return nil }
        if onlineSince != nil || (interruptedOpening && interruptedAt == nil) {
            if let since = onlineSince, now - since >= 30 { attemptsUsed = 0 }
            interruptedAt = now
            onlineSince = nil
            interruptions += 1
            attemptsThisTime = 0
        }
        guard let expires, attemptsUsed < Self.delays.count else { return nil }
        let delay = Self.delays[attemptsUsed]
        var notBefore = min(now, failedAt ?? now) + Double(delay)
        // Only credit the first network failure while awaiting the resumed
        // picture. Never accelerate a later failure or refill the retry budget.
        if attemptsUsed == 0, cause == .network, let displayReturn,
           now >= displayReturn.at, now - displayReturn.at < Double(delay) {
            notBefore = min(notBefore, displayReturn.idleDeadline + Double(delay))
        }
        guard max(now, notBefore) < expires else { return nil }
        attemptsUsed += 1
        attemptsThisTime += 1
        return Retry(attempt: attemptsUsed, delay: delay, notBefore: notBefore)
    }
}

/// Lives for exactly one TLS channel. No motion, text or completed action can be replayed.
struct PCHeldInputs {
    private enum Held: Equatable { case key(Int), button(Int) }
    private var order: [Held] = []

    /// For pre-104 Mac peers only. Never turn a chord into text, release
    /// someone else's held main-row key, or copy digits via the clipboard.
    func legacyMacEvents(for input: PCInput) -> [PCInput] {
        guard case let .key(code, down) = input else { return [input] }
        guard PCKeys.legacyMacSupports(code), let key = PCKeys.macKey(code) else { return [] }
        guard let tap = PCKeys.legacyPad[key] else { return [input] }
        guard down else { return [] }
        let active = Set(order.compactMap { item -> UInt16? in
            guard case let .key(code) = item else { return nil }
            return PCKeys.macKey(code)
        })
        if active.isDisjoint(with: PCKeyLayout.modifiers) { return [.text(tap.text)] }
        guard let main = PCKeys.macKey(tap.main), !active.contains(main) else { return [] }
        let addShift = tap.shift && active.isDisjoint(with: [56, 60])
        return PCKeys.chord(addShift ? [0x12a, tap.main] : [tap.main])
    }

    /// Ignore late key-up and pointer-up events once focus loss or a disconnect released them.
    @discardableResult
    mutating func record(_ input: PCInput) -> Bool {
        let item: Held, down: Bool
        switch input {
        case .key(let code, let pressed): item = .key(code); down = pressed
        case .button(let button, let pressed), .click(_, _, let button, let pressed):
            item = .button(button); down = pressed
        default: return true
        }
        if down {
            if !order.contains(item) { order.append(item) }
        } else {
            guard let index = order.firstIndex(of: item) else { return false }
            order.remove(at: index)
        }
        return true
    }

    mutating func release() -> [PCInput] {
        defer { order.removeAll() }
        return order.reversed().map {
            switch $0 {
            case .key(let code): return .key(code, false)
            case .button(let button): return .button(button, false)
            }
        }
    }
}
