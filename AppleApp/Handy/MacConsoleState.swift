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

/// Always available even when the WindowServer cannot supply a shareable
/// surface. Never reuse a desktop frame, account name, icon or cursor.
@MainActor
enum MacWaitingScreen {
    enum Message { case locked, asleep, wakeable }

    static func make(_ message: Message = .locked) throws -> HostPicture {
        guard let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 960, pixelsHigh: 540,
                bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0),
              let context = NSGraphicsContext(bitmapImageRep: bitmap) else { throw PCDecoder.Failure.image }
        NSGraphicsContext.saveGraphicsState()
        defer { NSGraphicsContext.restoreGraphicsState() }
        NSGraphicsContext.current = context
        func color(_ rgb: Int) -> NSColor {
            NSColor(srgbRed: CGFloat(rgb >> 16) / 255, green: CGFloat((rgb >> 8) & 255) / 255,
                    blue: CGFloat(rgb & 255) / 255, alpha: 1)
        }
        func line(_ text: String, _ size: CGFloat, _ weight: NSFont.Weight, y: CGFloat, tint: Int) {
            let label = NSAttributedString(string: text, attributes: [
                .foregroundColor: color(tint), .font: NSFont.systemFont(ofSize: size, weight: weight)])
            label.draw(at: CGPoint(x: (960 - label.size().width) / 2, y: y))
        }
        color(0x101923).setFill()
        NSRect(x: 0, y: 0, width: 960, height: 540).fill()
        color(0x21384B).setFill()
        NSBezierPath(ovalIn: NSRect(x: 444, y: 320, width: 72, height: 72)).fill()
        color(0xA5DBFF).setStroke()
        if message == .locked {
            let handle = NSBezierPath(roundedRect: NSRect(x: 470, y: 349, width: 20, height: 24), xRadius: 10, yRadius: 10)
            handle.lineWidth = 4
            handle.stroke()
            color(0xA5DBFF).setFill()
            NSBezierPath(roundedRect: NSRect(x: 464, y: 337, width: 32, height: 21), xRadius: 5, yRadius: 5).fill()
        } else {
            let monitor = NSBezierPath(roundedRect: NSRect(x: 460, y: 346, width: 40, height: 27), xRadius: 4, yRadius: 4)
            monitor.move(to: NSPoint(x: 480, y: 346))
            monitor.line(to: NSPoint(x: 480, y: 338))
            monitor.move(to: NSPoint(x: 471, y: 338))
            monitor.line(to: NSPoint(x: 489, y: 338))
            monitor.lineWidth = 3
            monitor.lineCapStyle = .round
            monitor.stroke()
        }
        line("已连接到 Mac", 34, .semibold, y: 248, tint: 0xF5F8FB)
        let hint: String
        switch message {
        case .locked: hint = "等待系统解锁，随后自动恢复桌面"
        case .asleep: hint = "显示器已熄屏，亮屏后自动恢复桌面"
        case .wakeable: hint = "显示器已熄屏，点一下画面可请求唤醒"
        }
        line(hint, 22, .regular, y: 200, tint: 0xC1D1DF)
        line("Handy   ·   桌面画面和输入已暂停", 16, .medium, y: 76, tint: 0x91ADC2)
        context.flushGraphics()
        guard let image = bitmap.cgImage else { throw PCDecoder.Failure.image }
        return HostPicture(waitingScreen: image)
    }
}
#endif
