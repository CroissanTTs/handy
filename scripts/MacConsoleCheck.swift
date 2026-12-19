import Foundation
import AppKit
import CryptoKit
@testable import OfficeDisplayCore

// App-owned host plus PCConnection on an ephemeral loopback port. Only
// the host's console snapshots, storage, permissions, picture, input and
// power effects are simulated. --observe-console uses actual console state
// and notifications, keeping all capture, input, grants and power effects fake.
@main
@MainActor
struct MacConsoleCheck {
    enum Failure: Error { case fixture, loopback, timeout, privateSource, unsafe, mismatch, missingDisplayWake }

    enum Mode: String, CaseIterable {
        case launchOff, launchLocked, retain, detectLater, backgroundUnlock, lateUnlock, missedUnlock, loginWindow
        case pausedLockedReturn, readOnlyLocked
    }

    @available(macOS 14, *)
    static func run(_ mode: Mode, observe: Bool = false) async throws {
        typealias Snapshot = MacConsoleState.Snapshot
        let awake = Snapshot(active: true, displayAsleep: false, lockReported: false)
        let asleep = Snapshot(active: true, displayAsleep: true, lockReported: false)
        let restricted = Snapshot(active: true, displayAsleep: true, lockReported: true,
                                  dataAvailable: mode == .loginWindow, systemLoginActive: mode == .loginWindow)
        var console: Snapshot
        switch mode {
        case .launchOff: console = asleep
        case .launchLocked, .backgroundUnlock, .readOnlyLocked: console = restricted
        case .retain, .detectLater, .lateUnlock, .missedUnlock, .loginWindow, .pausedLockedReturn: console = awake
        }
        if observe {
            console = .current()
            guard mode == .launchLocked, console.active, console.lockReported else {
                print("SKIP observation requires an already locked owner session")
                exit(77)
            }
        }
        func snapshot() -> Snapshot { observe ? .current() : console }
        let sleepScreen = try MacPrivacyFrame.make()
        print("Starting isolated TLS case", mode.rawValue)
        // A static, distinct-sized base makes stale frames and unintended resends observable.
        let picture = HostPicture(waitingScreen: try SyntheticDesktop(compact: true).capture().image)
        let name = "HandyConsoleTransport-" + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: name) else { throw Failure.fixture }
        defer { defaults.removePersistentDomain(forName: name) }
        defaults.set(["display": true, "input": true, "clipboard": false, "deviceFiles": false, "fileWrite": false],
                     forKey: "Handy.receiver.scope.v1")
        let identity = try MacHostIdentity(), privateKey = Curve25519.Signing.PrivateKey()
        var stored: Data?
        let ledger = try MacPairings(host: identity.fingerprint, data: nil) { _, new in stored = new }
        try ledger.remember(key: privateKey.publicKey.rawRepresentation.hex, name: "Handy Apple",
                            display: true, input: mode != .readOnlyLocked)
        var port: UInt16?, captures = 0, events = 0, admissions = 0, sessions = 0
        var disconnects = 0, screenRequests = 0, reloads = 0, reviews = 0
        var strayInput = false, pauses = [Bool]()
        var holds = 0
        let power = MacHostPower(observeChanges: false, onDisplayRequest: { screenRequests += 1 }, beginDesktop: {
            holds += 1
            return { holds -= 1 }
        }, begin: { {} })
        let tray = MacMenuBar()
        let session = MacSharingSession(preferences: defaults, power: power,
            inspectConsole: { snapshot() }, reloadPairings: { host in
                reloads += 1
                if mode == .backgroundUnlock && reloads == 1 { throw Devices.Failure.keychain }
                return try MacPairings(host: host, data: stored) { _, _ in throw Failure.unsafe }
            }, checkPermissions: { MacSharingPermissions(screen: true, input: true) }) { setup in
                // Deliberately ignore production identity, desktop and input closures.
                try MacReceiver(identity: identity, loopback: true, allowDisplay: true, allowInput: true,
                    controllerSize: { nil }, pairings: ledger,
                    onDisplayPause: { paused in
                        pauses.append(paused)
                        setup.onDisplayPause(paused)
                    }, onDisplayWake: setup.onDisplayWake, capture: {
                        captures += 1
                        let sample = snapshot()
                        if sample.lockReported || !sample.dataAvailable || !sample.active || sample.systemLoginActive {
                            throw Failure.privateSource
                        }
                        return sample.displayAsleep ? sleepScreen : picture
                    }, input: { input in
                        guard let input else { return }
                        if case .text("resumed") = input { events += 1 }
                        else { strayInput = true }
                    }, event: { state in
                        switch state {
                        case .listening(let value): port = value
                        case .authorized: admissions += 1
                        case .review: reviews += 1
                        case .sharing: sessions += 1
                        case .disconnected: disconnects += 1
                        default: break
                        }
                        setup.event(state)
                    })
            }
        func wait(_ ready: () -> Bool) async throws {
            let deadline = ContinuousClock.now + .seconds(6)
            while !ready() {
                guard ContinuousClock.now < deadline else { throw Failure.timeout }
                try await Task.sleep(for: .milliseconds(50))
            }
        }
        if observe { tray.observeConsoleForCheck(session) }
        session.launch(in: tray)
        defer { session.stop() }
        session.consoleChanged(.initial, snapshot: console)
        try await wait { session.listening }
        guard let port, port != 0, port != OfficeWire.port,
              session.protected == console.lockReported else { throw Failure.loopback }
        var cards = 0, testScreens = 0, wrong = false, closed = false
        let viewer = PCConnection(host: "127.0.0.1", port: port, pin: identity.fingerprint,
            identity: privateKey, mode: .desktop, pair: false, autoReconnect: false) {
                switch $0 {
                case .frame(let frame):
                    switch (frame.image.width, frame.image.height) {
                    case (960, 540): cards += 1
                    case (128, 64): testScreens += 1
                    default: wrong = true
                    }
                case .closed: closed = true
                case .check, .paired, .temporaryPair, .reconnecting: wrong = true
                default: break
                }
            }
        defer { viewer.stop() }
        // No notification this time. The host must discover the restriction
        // while handling the first signed connection, before any real sample.
        if mode == .detectLater { console = restricted }
        viewer.start()
        try await wait { (cards + testScreens > 0 && !session.resizing) || closed || wrong }
        guard !closed && !wrong && admissions == 1 && sessions == 1 else { throw Failure.loopback }
        let retained = [.retain, .lateUnlock, .missedUnlock, .loginWindow, .pausedLockedReturn].contains(mode)
        if retained {
            guard cards == 0, testScreens == 1, !session.protected, holds == 1 else { throw Failure.mismatch }
            if mode == .pausedLockedReturn {
                viewer.enterBackground()
                try await wait { pauses == [true] }
                try await Task.sleep(for: .milliseconds(3_300))
                guard holds == 1, screenRequests == 0, testScreens == 1, captures == 1 else { throw Failure.unsafe }
            }
            console = restricted
            session.consoleChanged(.locked, snapshot: console)
            if mode == .pausedLockedReturn {
                guard holds == 0, screenRequests == 0, cards == 0, session.protected else { throw Failure.unsafe }
                viewer.enterForeground()
                try await wait { pauses == [true, false] }
            }
        }
        try await wait { (cards > 0 && !session.resizing) || closed || wrong }
        let prior = testScreens, before = captures
        guard !wrong, !closed, session.listening, cards == 1, reloads == 0, events == 0 else { throw Failure.unsafe }
        if mode == .readOnlyLocked {
            viewer.input(.click(40, 40, 1, true))
            viewer.input(.click(40, 40, 1, false))
            try await Task.sleep(for: .milliseconds(300))
            guard session.protected, holds == 0, screenRequests == 0, !strayInput,
                  !closed, captures == 0, events == 0 else { throw Failure.unsafe }
            print("OK readOnlyLocked no wake, display assertion, input or capture")
            return
        }
        let connectionWake = (!retained || mode == .pausedLockedReturn) && console.displayAsleep ? 1 : 0
        guard screenRequests == connectionWake else { throw Failure.missingDisplayWake }
        if mode == .launchOff {
            guard !session.protected, screenRequests == 1, tray.state == .sharing else { throw Failure.mismatch }
        } else {
            guard session.protected, holds == 0, !session.canReceiveInput, !session.canShowInvitation,
                  tray.state == .protected else { throw Failure.unsafe }
            viewer.input(.text("ignored"))
        }
        if observe {
            // Observe only. The app must dispatch the real notifications and
            // schedule its own checks. No synthetic unlock or display request.
            let start = ContinuousClock.now
            var reported = 0
            while true {
                let elapsed = Int((ContinuousClock.now - start).components.seconds)
                guard !closed, !wrong, !strayInput, events == 0, admissions == 1, sessions == 1,
                      disconnects == 0, reviews == 0 else { throw Failure.unsafe }
                let state = snapshot()
                if state.active && !state.lockReported && !state.systemLoginActive &&
                    state.dataAvailable && !state.displayAsleep && (state.foregroundActive || !session.protected) {
                    print("Observed local return after", elapsed, "seconds")
                    break
                }
                guard cards == 1, captures == 0, reloads == 0, testScreens == 0, screenRequests == connectionWake,
                      session.protected, !session.canReceiveInput else { throw Failure.unsafe }
                if elapsed >= 600 {
                    print("HOLD ONLY 600 seconds protected, no local return observed. Recovery not tested.")
                    return
                }
                if elapsed >= reported + 60 {
                    reported = elapsed
                    print("Protected for", elapsed, "seconds, one waiting frame, no capture or input")
                }
                try await Task.sleep(for: .seconds(1))
            }
        } else {
            if mode == .lateUnlock { session.consoleChanged(.unlocked, snapshot: console) }
            // Stay past one keepalive interval. A still card is sent only once.
            try await Task.sleep(for: .milliseconds(3_300))
            guard !closed, !strayInput, events == 0, prior == testScreens, before == captures,
                  cards == 1, screenRequests == connectionWake else { throw Failure.unsafe }
            if mode == .retain || mode == .pausedLockedReturn {
                viewer.input(.click(40, 40, 1, true))
                viewer.input(.click(40, 40, 1, false))
                viewer.input(.click(40, 40, 1, true))
                viewer.input(.click(40, 40, 1, false))
                try await wait { screenRequests > connectionWake || closed }
                try await Task.sleep(for: .milliseconds(120))
                guard screenRequests == connectionWake + 1, holds == 0, session.protected,
                      !session.canReceiveInput, events == 0, !strayInput, !closed else { throw Failure.unsafe }
            }
            if mode == .backgroundUnlock {
                viewer.enterBackground()
                try await wait { pauses == [true] }
            }
            switch mode {
            case .missedUnlock, .loginWindow:
                // No activation of Handy, no wake or unlock notification. A
                // return of protected data alone must not unblock the desktop.
                console = awake
                console.systemLoginActive = mode == .loginWindow
                try await Task.sleep(for: .milliseconds(2_300))
                guard session.protected, reloads == 0, !session.canReceiveInput, captures == before,
                      prior == testScreens, !strayInput, !closed else { throw Failure.unsafe }
                console.systemLoginActive = false
                console.foregroundActive = true
            case .lateUnlock:
                console = awake
            default:
                console = awake
                session.consoleChanged(mode == .launchOff ? .displayOn : .unlocked, snapshot: console)
            }
            if mode == .backgroundUnlock {
                // A slow keychain must not reactivate a background tab.
                guard session.protected, reloads == 1 else { throw Failure.unsafe }
                try await wait { reloads == 2 && !session.protected }
                viewer.input(.text("background"))
                try await Task.sleep(for: .milliseconds(3_300))
                guard captures == 0, testScreens == 0, events == 0, !strayInput,
                      screenRequests == connectionWake, pauses == [true] else { throw Failure.unsafe }
                viewer.enterForeground()
                try await wait { pauses == [true, false] }
            }
        }
        try await wait { closed || wrong || (testScreens > prior && !session.resizing) }
        let expectedReads = mode == .backgroundUnlock ? 2 : (mode == .launchOff ? 0 : 1)
        guard !wrong, !closed, !session.protected, session.canReceiveInput, tray.state == .sharing,
              reloads == expectedReads, events == 0, holds == 1,
              session.lastTransition?.locked == (mode != .launchOff),
              session.lastTransition?.outcome == (retained ? .retained : .joined) else { throw Failure.mismatch }
        viewer.input(.text("resumed"))
        try await wait { events == 1 || closed || wrong }
        guard admissions == 1, sessions == 1, disconnects == 0, events == 1, reviews == 0,
              !closed, !wrong, !strayInput else {
            throw Failure.unsafe
        }
        viewer.stop()
        try await wait { disconnects == 1 }
        guard !strayInput, events == 1, holds == 0 else { throw Failure.unsafe }
        print("OK", mode.rawValue, "one signed connection, one privacy frame and fresh synthetic input")
    }

    static func main() {
        guard #available(macOS 14, *) else { exit(77) }
        setbuf(stdout, nil)
        NSApplication.shared.setActivationPolicy(.prohibited)
        Task { @MainActor in
            do {
                if CommandLine.arguments.contains("--observe-console") {
                    try await run(.launchLocked, observe: true)
                } else {
                    for mode in Mode.allCases { try await run(mode) }
                }
                exit(0)
            } catch {
                print("Mac console check failed", (error as? Failure).map(String.init(describing:)) ?? String(describing: type(of: error)))
                exit(1)
            }
        }
        RunLoop.main.run()
    }
}
