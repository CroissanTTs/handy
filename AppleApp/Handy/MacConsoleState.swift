#if os(macOS)
import AppKit
import OfficeDisplayCore

/// A display power event never decides whether to admit a viewer. Treat the
/// optional lock bit only as additional evidence to restrict access. In
/// particular its absence is common on an unlocked console.
struct MacConsoleState {
    enum Signal {
        case initial, locked, unlocked, displayOff, displayOn, wake, activated, check
        case dataUnavailable, dataAvailable, foregroundChanged
    }
    struct Snapshot {
        let active: Bool
        let displayAsleep: Bool
        let lockReported: Bool
        var dataAvailable = true
        var foregroundActive = false
        var systemLoginActive = false

        @MainActor
        static func current() -> Self {
            let info = CGSessionCopyCurrentDictionary() as? [String: Any]
            let active = info?[kCGSessionOnConsoleKey] as? Bool == true &&
                info?[kCGSessionLoginDoneKey] as? Bool == true &&
                info?[kCGSessionUserIDKey] as? UInt32 == getuid()
            let app = NSWorkspace.shared.frontmostApplication
            let login = app?.isActive == true && app?.bundleIdentifier == "com.apple.loginwindow" &&
                app?.bundleURL?.path == "/System/Library/CoreServices/loginwindow.app"
            return Self(active: active, displayAsleep: CGDisplayIsAsleep(CGMainDisplayID()) != 0,
                        lockReported: info?["CGSSessionScreenIsLocked"] as? Bool == true,
                        dataAvailable: NSApplication.shared.isProtectedDataAvailable,
                        foregroundActive: app?.isActive == true && app?.activationPolicy == .regular && !login,
                        systemLoginActive: login)
        }
    }

    private(set) var protected = false
    private(set) var ownerActive = false
    private(set) var displayAsleep = false
    private(set) var unlockPending = false
    private(set) var locked = false
    private var dataWasUnavailable = false
    private var sawLoginWindow = false
    private var candidateSince: ContinuousClock.Instant?
    var confirmingReturn: Bool { candidateSince != nil }

    mutating func invalidateReturn() {
        unlockPending = false
        dataWasUnavailable = false
        sawLoginWindow = false
        candidateSince = nil
    }

    mutating func update(_ signal: Signal, _ state: Snapshot, now: ContinuousClock.Instant = .now) -> Bool {
        ownerActive = state.active
        displayAsleep = signal == .displayOff || (signal != .displayOn && state.displayAsleep)
        if signal == .locked || signal == .dataUnavailable {
            invalidateReturn()
            locked = true
        } else if signal == .unlocked {
            unlockPending = true
        }
        if state.lockReported { locked = true }
        // A real GUI lock can leave protected data available throughout.
        // Only count loginwindow in a positively locked owner session.
        if !state.active { sawLoginWindow = false }
        else if state.lockReported && state.systemLoginActive { sawLoginWindow = true }
        if locked && (!state.dataAvailable || signal == .dataUnavailable || signal == .dataAvailable) {
            dataWasUnavailable = true
        }
        let accessible = state.active && state.dataAvailable && !state.lockReported && !state.systemLoginActive &&
            signal != .locked && signal != .dataUnavailable
        // Protected data alone describes the keybag, not the graphical login.
        // If the distributed unlock was lost, require a transition in this
        // lock cycle AND a stable return to the owner's active desktop.
        let candidate = locked && accessible && (dataWasUnavailable || sawLoginWindow) && !displayAsleep &&
            !state.displayAsleep && state.foregroundActive
        if !candidate { candidateSince = nil }
        else if candidateSince == nil { candidateSince = now }
        let confirmed = candidateSince.map { now - $0 >= .milliseconds(180) } ?? false
        if accessible && (unlockPending || signal == .activated || confirmed) {
            locked = false
            invalidateReturn()
        }
        // A session switch or unavailable console temporarily restricts access.
        // Neither is evidence of a lock that would require a new unlock event.
        protected = locked || !state.active || !state.dataAvailable || state.systemLoginActive
        return protected
    }
}

/// Only the most recent display transition is shown locally. A transfer
/// or a pairing socket is not a desktop. Never count a redial as continuity.
struct MacReceptionTransition {
    enum Outcome { case retained, joined, ended, listening }
    struct Result {
        let time = Date()
        let locked: Bool
        let outcome: Outcome

        var label: String {
            let event = locked ? "上次锁屏" : "上次熄屏"
            switch outcome {
            case .retained: return event + "期间，原桌面连接保持"
            case .joined: return event + "期间，有新桌面接入"
            case .ended: return event + "期间，桌面连接已断开"
            case .listening: return event + "期间，接收保持开启"
            }
        }
    }

    private let startedWithDesktop: Bool
    private var interrupted = false
    private var joined = false
    var locked = false

    init(streaming: Bool) { startedWithDesktop = streaming }
    mutating func connected() { joined = true }
    mutating func disconnected() { if startedWithDesktop || joined { interrupted = true } }

    func result(streaming: Bool) -> Result {
        let outcome: Outcome
        if streaming { outcome = startedWithDesktop && !interrupted && !joined ? .retained : .joined }
        else { outcome = startedWithDesktop || joined ? .ended : .listening }
        return Result(locked: locked, outcome: outcome)
    }
}

/// Replace the last desktop with one opaque frame. Never send a message,
/// title, account, cursor or stale desktop while the screen is unavailable.
@MainActor
enum MacPrivacyFrame {
    static func make() throws -> HostPicture {
        guard let context = CGContext(data: nil, width: 960, height: 540, bitsPerComponent: 8,
                                      bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.noneSkipFirst.rawValue)
        else { throw PCDecoder.Failure.image }
        context.setFillColor(gray: 0, alpha: 1)
        context.fill(CGRect(x: 0, y: 0, width: 960, height: 540))
        guard let image = context.makeImage() else { throw PCDecoder.Failure.image }
        return HostPicture(waitingScreen: image)
    }
}
#endif
