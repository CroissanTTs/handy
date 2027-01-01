#if os(macOS)
import AppKit
import IOKit.ps
import IOKit.pwr_mgt

/// Idle assertions belong to the receiver, never to the machine's settings.
/// The listener and a remote desktop have different lifetimes. Neither sets
/// a brightness level, synthesizes input, or overrides an explicit lock.
@MainActor
final class MacHostPower {
    enum Policy: String, CaseIterable {
        case receiving, pluggedIn, connected, system

        var label: String {
            switch self {
            case .pluggedIn: return "仅接电源时"
            case .receiving: return "接电和电池供电时"
            case .connected: return "仅有连接时"
            case .system: return "跟随系统"
            }
        }

        func shouldHold(listening: Bool, connected: Bool, onPower: Bool) -> Bool {
            guard listening else { return false }
            switch self {
            case .pluggedIn: return onPower
            case .receiving: return true
            case .connected: return connected
            case .system: return false
            }
        }
    }

    private var displayActivity: IOPMAssertionID = 0
    private var policy = Policy.system
    private var listening = false
    private var connected = false
    private var desktop = false
    private var release: (() -> Void)?
    private var releaseDesktop: (() -> Void)?
    var onIdleProtectionChanged: ((Bool) -> Void)?
    private var source: CFRunLoopSource?
    private let pluggedIn: () -> Bool
    private let begin: () -> (() -> Void)
    private let beginDesktop: () -> (() -> Void)
    private let observeChanges: Bool
    private let onDisplayRequest: (() -> Void)?
    private var lastDisplayRequest: ContinuousClock.Instant?

    init(pluggedIn: @escaping () -> Bool = {
        guard let snapshot = IOPSCopyPowerSourcesInfo()?.takeRetainedValue(),
              let power = IOPSGetProvidingPowerSourceType(snapshot)?.takeUnretainedValue() else { return false }
        return power as String == kIOPSACPowerValue
    }, observeChanges: Bool = true, onDisplayRequest: (() -> Void)? = nil,
       beginDesktop: (() -> (() -> Void))? = nil, begin: @escaping () -> (() -> Void) = {
        let process = ProcessInfo.processInfo
        let token = process.beginActivity(options: [.idleSystemSleepDisabled], reason: "Handy 远程接收")
        return { process.endActivity(token) }
    }) {
        self.pluggedIn = pluggedIn
        self.observeChanges = observeChanges
        self.begin = begin
        self.beginDesktop = beginDesktop ?? {
            guard observeChanges else { return {} }
            let process = ProcessInfo.processInfo
            let token = process.beginActivity(options: [.idleDisplaySleepDisabled], reason: "Handy 远程桌面连接")
            return { process.endActivity(token) }
        }
        self.onDisplayRequest = onDisplayRequest
    }

    deinit {
        if let source { CFRunLoopSourceInvalidate(source) }
        if displayActivity != 0 { IOPMAssertionRelease(displayActivity) }
        releaseDesktop?()
        release?()
    }

    /// One bounded display request, separate from permission to capture or post input.
    func requestDisplay(loginRetry: Bool = false) {
        let now = ContinuousClock.now
        if let lastDisplayRequest, now - lastDisplayRequest < .seconds(1) { return }
        guard observeChanges else {
            lastDisplayRequest = now
            onDisplayRequest?()
            return
        }
        // The panel can be on while WindowServer still shows a blank
        // screensaver. Only a paired user's explicit retry declares activity.
        guard loginRetry || CGDisplayIsAsleep(CGMainDisplayID()) != 0 else { return }
        lastDisplayRequest = now
        let result = IOPMAssertionDeclareUserActivity("Handy 远程桌面" as CFString,
            kIOPMUserActiveRemote, &displayActivity)
        if result != kIOReturnSuccess { releaseDisplay(resetThrottle: false) }
    }

    func releaseDisplay(resetThrottle: Bool = true) {
        if resetThrottle { lastDisplayRequest = nil }
        guard displayActivity != 0 else { return }
        IOPMAssertionRelease(displayActivity)
        displayActivity = 0
    }

    func update(_ policy: Policy, listening: Bool, connected: Bool, desktop: Bool = false) {
        if !listening || !connected { releaseDisplay() }
        self.policy = policy
        self.listening = listening
        self.connected = connected
        self.desktop = desktop && connected && listening
        if observeChanges && listening && policy == .pluggedIn {
            if source == nil {
                let context = Unmanaged.passUnretained(self).toOpaque()
                let observer = IOPSNotificationCreateRunLoopSource({ pointer in
                    guard let pointer else { return }
                    MainActor.assumeIsolated {
                        Unmanaged<MacHostPower>.fromOpaque(pointer).takeUnretainedValue().refresh()
                    }
                }, context)?.takeRetainedValue()
                if let observer {
                    source = observer
                    CFRunLoopAddSource(CFRunLoopGetMain(), observer, .commonModes)
                }
            }
        } else if let source {
            CFRunLoopSourceInvalidate(source)
            self.source = nil
        }
        refresh()
    }

    func refresh() {
        let external = listening && policy == .pluggedIn && (!observeChanges || source != nil) && pluggedIn()
        let hold = policy.shouldHold(listening: listening, connected: connected, onPower: external)
        if hold && desktop {
            if releaseDesktop == nil { releaseDesktop = beginDesktop() }
        } else {
            releaseDesktop?()
            releaseDesktop = nil
        }
        if hold {
            guard release == nil else { return }
            release = begin()
            onIdleProtectionChanged?(true)
        } else if let end = release {
            end()
            release = nil
            onIdleProtectionChanged?(false)
        }
    }
}
#endif
