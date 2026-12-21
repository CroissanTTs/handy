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

/// Safe replacement while the panel is asleep or macOS has no shareable
/// login surface. Entirely local artwork, never a cached screen or a prompt
/// for credentials. The affordance describes the action the viewer can take.
@MainActor
enum MacPrivacyFrame {
    enum Action: String, CaseIterable {
        case wake, wakeOnly, preparing, retry, permission, restoring, restricted

        var copy: (title: String, hint: String, symbol: String) {
            switch self {
            case .wake: return ("轻点唤醒屏幕", "唤醒显示器会保留 Mac 的锁屏设置", "sun.max")
            case .wakeOnly: return ("此 Mac 仅允许唤醒", "可在 Mac「共享本机」中更改锁屏选项", "lock")
            case .preparing: return ("正在获取系统画面", "连接已保留", "display")
            case .retry: return ("轻点重试画面", "Mac 暂未提供可显示的锁屏画面", "arrow.clockwise")
            case .permission: return ("需在 Mac 上检查共享权限", "请检查 Handy 的屏幕录制权限", "display")
            case .restoring: return ("正在核对桌面状态", "连接已保留", "arrow.triangle.2.circlepath")
            case .restricted: return ("画面已隐藏", "此连接不显示受保护内容", "eye.slash")
            }
        }
    }

    static func make(_ action: Action = .wake) throws -> HostPicture {
        guard let context = CGContext(data: nil, width: 960, height: 540, bitsPerComponent: 8,
                                      bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.noneSkipFirst.rawValue)
        else { throw PCDecoder.Failure.image }
        let background = CGColor(red: 0.075, green: 0.09, blue: 0.12, alpha: 1)
        context.setFillColor(background)
        context.fill(CGRect(x: 0, y: 0, width: 960, height: 540))
        if let glow = CGGradient(colorsSpace: CGColorSpaceCreateDeviceRGB(), colors: [
            CGColor(red: 0.14, green: 0.19, blue: 0.27, alpha: 1), background
        ] as CFArray, locations: [0, 1]) {
            let center = CGPoint(x: 480, y: 312)
            context.drawRadialGradient(glow, startCenter: center, startRadius: 0, endCenter: center,
                                       endRadius: 375, options: [])
        }
        let (label, hint, symbol) = action.copy
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(cgContext: context, flipped: false)
        defer { NSGraphicsContext.restoreGraphicsState() }
        func centered(_ text: String, y: CGFloat, size: CGFloat, color: NSColor) {
            let title = NSAttributedString(string: text, attributes: [
                .font: NSFont.systemFont(ofSize: size, weight: .medium), .foregroundColor: color
            ])
            title.draw(at: CGPoint(x: (480 - title.size().width / 2).rounded(), y: y))
        }
        let accent = NSColor(srgbRed: 0.68, green: 0.85, blue: 1, alpha: 1)
        if let icon = NSImage(systemSymbolName: symbol, accessibilityDescription: nil)?
            .withSymbolConfiguration(.init(pointSize: 38, weight: .medium).applying(.init(hierarchicalColor: accent))) {
            icon.draw(at: CGPoint(x: 480 - icon.size.width / 2, y: 338 - icon.size.height / 2),
                      from: .zero, operation: .sourceOver, fraction: 1)
        }
        centered(label, y: 248, size: 32, color: .white)
        centered(hint, y: 207, size: 22, color: accent)
        guard let image = context.makeImage() else { throw PCDecoder.Failure.image }
        return HostPicture(waitingScreen: image, blocksInput: action == .permission)
    }
}
#endif
