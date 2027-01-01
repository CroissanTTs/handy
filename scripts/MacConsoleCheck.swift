import Foundation
import AppKit
import ScreenCaptureKit
import CryptoKit
@testable import OfficeDisplayCore

// App-owned host plus PCConnection on an ephemeral loopback port. Only
// the host's console snapshots, storage, permissions, picture, input and
// power effects are simulated. --observe-console uses actual console state
// and notifications, keeping all capture, input, grants and power effects fake.
@main
@MainActor
struct MacConsoleCheck {
    enum Failure: Error { case fixture, loopback, timeout, privateSource, unsafe, mismatch, missingDisplayWake
        case refusalRetry, refusalInput, refusalCapture, refusalPower, refusalResumed, refusalGrant }

    @available(macOS 14, *)
    @MainActor
    final class LoginStream: MacLoginStream {
        var handler: (@MainActor (CGImage?) -> Void)?
        var stopped = false
        var failure: MacLoginResult = .interrupted
        var inputs: [PCInput] = []
        func start(_ receive: @escaping @MainActor (CGImage?) -> Void) { handler = receive }
        func stop() { stopped = true } // Keep the callback to deliberately race old frames.
        func send(_ input: PCInput) { inputs.append(input) }

        func emit(_ color: CGFloat = 1) throws {
            guard let context = CGContext(data: nil, width: 480, height: 270, bitsPerComponent: 8,
                                          bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                          bitmapInfo: CGImageAlphaInfo.noneSkipFirst.rawValue)
            else { throw Failure.fixture }
            context.setFillColor(gray: 0, alpha: 1)
            context.fill(CGRect(x: 0, y: 0, width: 480, height: 270))
            context.setFillColor(gray: color, alpha: 1)
            context.fill(CGRect(x: 100, y: 68, width: 280, height: 134))
            guard let image = context.makeImage() else { throw Failure.fixture }
            handler?(image)
        }
    }

    enum Mode: String, CaseIterable {
        case launchOff, launchLocked, retain, detectLater, backgroundUnlock, lateUnlock, missedUnlock, loginWindow
        case pausedLockedReturn, readOnlyLocked, visibleLogin, interactiveLogin, retainedLogin
        case wakeOnly, missingLogin, deniedLogin, declinedLogin, timedOutLogin, declinedDesktop
    }

    @available(macOS 14, *)
    static func run(_ mode: Mode, observe: Bool = false, androidSession: URL? = nil) async throws {
        typealias Snapshot = MacConsoleState.Snapshot
        let awake = Snapshot(active: true, displayAsleep: false, lockReported: false)
        let asleep = Snapshot(active: true, displayAsleep: true, lockReported: false)
        let restricted = Snapshot(active: true, displayAsleep: true, lockReported: true,
                                  dataAvailable: mode == .loginWindow, systemLoginActive: mode == .loginWindow)
        var console: Snapshot
        switch mode {
        case .launchOff: console = asleep
        case .wakeOnly, .missingLogin, .deniedLogin, .declinedLogin, .timedOutLogin:
            console = Snapshot(active: true, displayAsleep: false, lockReported: true, systemLoginActive: true)
        case .launchLocked, .backgroundUnlock, .readOnlyLocked, .visibleLogin, .interactiveLogin: console = restricted
        case .retain, .detectLater, .lateUnlock, .missedUnlock, .loginWindow, .pausedLockedReturn, .retainedLogin, .declinedDesktop: console = awake
        }
        if androidSession != nil { console = awake }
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
        if androidSession == nil {
            try ledger.remember(key: privateKey.publicKey.rawRepresentation.hex, name: "Handy Apple",
                                display: true, input: mode != .readOnlyLocked)
        }
        var port: UInt16?, captures = 0, events = 0, admissions = 0, sessions = 0
        var disconnects = 0, screenRequests = 0, reloads = 0, reviews = 0
        var strayInput = false, pauses = [Bool]()
        var holds = 0
        let power = MacHostPower(observeChanges: false, onDisplayRequest: { screenRequests += 1 }, beginDesktop: {
            holds += 1
            return { holds -= 1 }
        }, begin: { {} })
        var loginStreams = [LoginStream]()
        var screenAllowed = true
        let tray = MacMenuBar()
        weak var captureOwner: MacSharingSession?
        let session = MacSharingSession(preferences: defaults, power: power,
            inspectConsole: { snapshot() }, reloadPairings: { host in
                reloads += 1
                if mode == .backgroundUnlock && reloads == 1 { throw Devices.Failure.keychain }
                return try MacPairings(host: host, data: stored) { _, _ in throw Failure.unsafe }
            }, checkPermissions: { MacSharingPermissions(screen: screenAllowed, input: true) },
            makeLoginStream: { _ in
                let stream = LoginStream()
                loginStreams.append(stream)
                return stream
            }) { setup in
                // Deliberately ignore production identity, desktop and input closures.
                try MacReceiver(identity: identity, loopback: true, allowDisplay: true, allowInput: true,
                    controllerSize: { nil }, pairings: ledger,
                    onDisplayPause: { paused in
                        pauses.append(paused)
                        setup.onDisplayPause(paused)
                    }, onDisplayWake: setup.onDisplayWake, onLoginInput: setup.onLoginInput, capture: {
                        guard let captureOwner else { throw Failure.fixture }
                        return try await captureOwner.captureWithConsent {
                            captures += 1
                            if mode == .declinedDesktop, captures == 1 {
                                throw NSError(domain: SCStreamError.errorDomain,
                                              code: SCStreamError.Code.userDeclined.rawValue)
                            }
                            let sample = snapshot()
                            if sample.lockReported || !sample.dataAvailable || !sample.active || sample.systemLoginActive {
                                throw Failure.privateSource
                            }
                            return sample.displayAsleep ? sleepScreen : picture
                        }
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
        captureOwner = session
        func wait(_ ready: () -> Bool) async throws {
            let deadline = ContinuousClock.now + .seconds(6)
            while !ready() {
                guard ContinuousClock.now < deadline else { throw Failure.timeout }
                try await Task.sleep(for: .milliseconds(50))
            }
        }
        if [.visibleLogin, .missingLogin, .deniedLogin, .declinedLogin, .timedOutLogin].contains(mode) { session.loginAccess = .view }
        if [.interactiveLogin, .readOnlyLocked, .retainedLogin].contains(mode) { session.loginAccess = .control }
        if observe { tray.observeConsoleForCheck(session) }
        session.launch(in: tray)
        defer { session.stop() }
        session.consoleChanged(.initial, snapshot: console)
        try await wait { session.listening }
        guard let port, port != 0, port != OfficeWire.port,
              session.protected == console.lockReported else { throw Failure.loopback }
        if let folder = androidSession {
            // Pair only with the matching synthetic peer in the runner's fresh
            // directory. All screen, power, identity and input hooks are fakes.
            guard !observe, mode == .wakeOnly, folder.lastPathComponent == "session",
                  folder.deletingLastPathComponent().lastPathComponent.hasPrefix("handy-android-lock-"),
                  (try FileManager.default.contentsOfDirectory(atPath: folder.path)).isEmpty
            else { throw Failure.fixture }
            func mark(_ file: String, _ body: String = "") throws {
                try body.write(to: folder.appendingPathComponent(file), atomically: true, encoding: .utf8)
            }
            func has(_ file: String) -> Bool {
                FileManager.default.fileExists(atPath: folder.appendingPathComponent(file).path)
            }
            try mark("port", String(port))
            try await wait { session.review != nil && has("check") }
            guard let review = session.review,
                  try String(contentsOf: folder.appendingPathComponent("check"), encoding: .utf8) == review.2
            else { throw Failure.loopback }
            session.approvePrimary(review.0)
            try await wait { disconnects == 1 }
            let locked = Snapshot(active: true, displayAsleep: false, lockReported: true, systemLoginActive: true)
            console = locked
            session.consoleChanged(.locked, snapshot: console)
            try mark("locked")
            try await wait { has("first") && !session.resizing }
            try await Task.sleep(for: .milliseconds(200))
            guard session.lastCover == .wakeOnly, session.protected, loginStreams.isEmpty,
                  captures == 0, screenRequests == 0, !strayInput, events == 0 else { throw Failure.unsafe }

            console = awake
            session.consoleChanged(.unlocked, snapshot: console)
            try await wait { !session.protected && captures > 0 && !session.resizing }
            try mark("desktop-ready")
            try await wait { events == 1 }
            let baseline = captures
            session.loginAccess = .view
            console = locked
            session.consoleChanged(.locked, snapshot: console)
            try await wait { has("waiting") && !session.resizing }
            guard session.lastCover == .preparing, let stream = loginStreams.first else { throw Failure.mismatch }
            stream.failure = .noWindow
            stream.handler?(nil)
            try await wait { session.lastCover == .retry && !session.resizing }
            try await Task.sleep(for: .milliseconds(800))
            try mark("retry-ready")
            try await wait { loginStreams.count == 2 && screenRequests == 1 }
            let source = loginStreams[1]
            try source.emit()
            try await wait { !session.resizing && session.lastLoginResult == .captured }
            try mark("login-ready")
            try await wait { has("viewed") }
            try await Task.sleep(for: .milliseconds(200))
            guard session.protected, captures == baseline, stream.stopped,
                  source.inputs.isEmpty, events == 1, !strayInput else { throw Failure.unsafe }

            console = awake
            session.consoleChanged(.unlocked, snapshot: console)
            try await wait { !session.protected && captures > baseline && !session.resizing }
            try mark("second-ready")
            try await wait { events == 2 }
            guard source.stopped, source.inputs.isEmpty, reviews == 1, sessions == 1, reloads == 2,
                  disconnects == 1, !strayInput, screenRequests == 1 else { throw Failure.unsafe }
            try mark("done")
            try await wait { disconnects == 2 }
            print("OK Android Mac covers, one pairing, same-size retry, two local returns, no stale input")
            if ProcessInfo.processInfo.environment["HANDY_ANDROID_REFERENCE_COVERS"] == "1" {
                // Independent of the state-machine exercise above. Use only the app's
                // fixed artwork and the synthetic desktop, never a live login window.
                let sequence: [MacPrivacyFrame.Action?] = [.wake, .wakeOnly, .preparing, nil,
                    .retry, .permission, .restricted, .restoring, nil]
                guard let receiver = session.receiver as? MacReceiver,
                      Set(sequence.compactMap { $0 }) == Set(MacPrivacyFrame.Action.allCases)
                else { throw Failure.fixture }
                for role in ["view", "control"] {
                    let initialDisconnects = disconnects
                    var protectedCard: HostPicture?
                    var protects = false
                    for (index, action) in sequence.enumerated() {
                        if let action {
                            protectedCard = try MacPrivacyFrame.make(action)
                            if protects {
                                receiver.refreshDesktop()
                            } else {
                                guard receiver.protectDesktop(capture: {
                                    guard let protectedCard else { throw Failure.privateSource }
                                    return protectedCard
                                }) else { throw Failure.unsafe }
                                protects = true
                            }
                        } else {
                            let checked = try MacPairings(host: identity.fingerprint, data: stored) { _, _ in
                                throw Failure.unsafe
                            }
                            try receiver.restoreDesktop(pairings: checked)
                            protects = false
                        }
                        if index == 0 { try mark(role + "-start") }
                        try await wait { has(role + "-ack-" + String(index + 1)) && !session.resizing }
                        guard receiver.primaryIsPairedViewer, receiver.primaryHasPairedControl == (role == "control"),
                              events == 2, !strayInput, reviews == 1, disconnects == initialDisconnects else {
                            throw Failure.unsafe
                        }
                    }
                    try mark(role + "-done")
                    try await wait { disconnects == initialDisconnects + 1 }
                }
                print("OK Android reference sequences, one saved test peer, view and control kept separate")
            }
            return
        }
        var loginFrames = 0
        var cards = 0, testScreens = 0, wrong = false, closed = false
        func makeViewer() -> PCConnection {
            PCConnection(host: "127.0.0.1", port: port, pin: identity.fingerprint,
                         identity: privateKey, mode: .desktop, pair: false, autoReconnect: false) {
                switch $0 {
                case .frame(let frame):
                    switch (frame.image.width, frame.image.height) {
                    case (960, 540): cards += 1
                    case (128, 64): testScreens += 1
                    case (480, 270): loginFrames += 1
                    default: wrong = true
                    }
                case .closed: closed = true
                case .check, .paired, .temporaryPair, .reconnecting: wrong = true
                default: break
                }
            }
        }
        // Recreate the application model with the same isolated preferences.
        // Never touch real devices or permissions on this path.
        func reopenedHost() -> MacSharingSession {
            MacSharingSession(preferences: defaults, inspectConsole: { snapshot() },
                checkPermissions: { MacSharingPermissions(screen: screenAllowed, input: true) },
                open: { _ in throw Failure.fixture })
        }
        let viewer = makeViewer()
        defer { viewer.stop() }
        // No notification this time. The host must discover the restriction
        // while handling the first signed connection, before any real sample.
        if mode == .detectLater { console = restricted }
        viewer.start()
        try await wait { (cards + testScreens > 0 && !session.resizing) || closed || wrong }
        guard !closed && !wrong && admissions == 1 && sessions == 1 else { throw Failure.loopback }
        if mode == .declinedDesktop {
            guard screenAllowed, session.captureNeedsAttention, cards == 1, captures == 1, !session.canReceiveInput
            else { throw Failure.refusalCapture }
            let reopened = reopenedHost()
            guard reopened.captureNeedsAttention else { throw Failure.refusalRetry }
            let cover = try await reopened.captureWithConsent { throw Failure.refusalRetry }
            guard cover.image.width == 960, cover.image.height == 540 else { throw Failure.refusalCapture }
            viewer.input(.text("blocked"))
            viewer.stop()
            try await wait { disconnects == 1 }
            closed = false
            let retry = makeViewer()
            defer { retry.stop() }
            retry.start()
            try await wait { cards == 2 && !session.resizing }
            retry.input(.text("blocked"))
            retry.input(.click(1, 1, 1, true))
            try await Task.sleep(for: .milliseconds(120))
            guard !closed, !wrong, !strayInput, captures == 1, screenRequests == 0,
                  session.captureNeedsAttention, !session.canReceiveInput, testScreens == 0, holds == 0
            else { throw Failure.refusalInput }
            guard session.resumeCaptureLocally(), !reopenedHost().captureNeedsAttention
            else { throw Failure.refusalGrant }
            try await wait { testScreens == 1 && !session.resizing }
            retry.input(.text("resumed"))
            try await wait { events == 1 }
            // Both signed connections use the same peer. The listener
            // deliberately retains one admission until the peer changes.
            guard !session.captureNeedsAttention, !strayInput, captures == 2, reviews == 0,
                  admissions == 1, sessions == 2, disconnects == 1, !closed, !wrong else { throw Failure.mismatch }
            print("OK declinedDesktop one refusal across signed reconnect and recreated host, input only after local resume")
            return
        }
        let retained = [.retain, .lateUnlock, .missedUnlock, .loginWindow, .pausedLockedReturn, .retainedLogin].contains(mode)
        if retained {
            guard cards == 0, testScreens == 1, !session.protected, holds == 1 else { throw Failure.mismatch }
            if mode == .pausedLockedReturn {
                viewer.enterBackground()
                try await wait { pauses == [true] }
                try await Task.sleep(for: .milliseconds(3_300))
                guard holds == 1, screenRequests == 0, testScreens == 1, captures == 1 else { throw Failure.unsafe }
            }
            console = restricted
            // The distributed lock notification can be lost. A transition
            // to the system login owner must still fence the old desktop.
            session.consoleChanged(mode == .retainedLogin ? .foregroundChanged : .locked, snapshot: console)
            guard session.protected else { throw Failure.privateSource }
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
            guard session.lastCover == .restricted else { throw Failure.privateSource }
            console = Snapshot(active: true, displayAsleep: false, lockReported: true, systemLoginActive: true)
            session.consoleChanged(.displayOn, snapshot: console)
            viewer.input(.click(40, 40, 1, true))
            viewer.input(.click(40, 40, 1, false))
            try await Task.sleep(for: .milliseconds(300))
            guard session.protected, holds == 0, screenRequests == 0, !strayInput,
                  !closed, captures == 0, events == 0, loginStreams.isEmpty else { throw Failure.unsafe }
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
        if [.missingLogin, .wakeOnly, .deniedLogin, .declinedLogin, .timedOutLogin].contains(mode) {
            guard screenRequests == 0, captures == 0, session.protected else { throw Failure.unsafe }
            if mode == .deniedLogin {
                guard session.lastCover == .preparing, let stream = loginStreams.first else { throw Failure.mismatch }
                try stream.emit()
                try await wait { loginFrames == 1 && !session.resizing }
                screenAllowed = false
                session.consoleChanged(.check, snapshot: console)
                try await wait { cards == 2 && !session.resizing }
                viewer.input(.click(40, 40, 1, true))
                viewer.input(.click(40, 40, 1, false))
                try stream.emit()
                try await Task.sleep(for: .milliseconds(200))
                guard session.lastCover == .permission, session.lastLoginResult == .denied,
                      screenRequests == 0, cards == 2, loginFrames == 1, stream.stopped else { throw Failure.unsafe }
                screenAllowed = true
                session.consoleChanged(.check, snapshot: console)
                try await wait { cards == 3 && !session.resizing }
                guard session.lastCover == .preparing else { throw Failure.mismatch }
            } else if mode == .declinedLogin {
                // Direct capture can be refused even when the preflight
                // still says "allowed". Neither a retry tap nor a timer
                // may make macOS ask the owner again after that decision.
                guard let stream = loginStreams.first else { throw Failure.mismatch }
                stream.failure = .restricted
                stream.handler?(nil)
                try await wait { cards == 2 && !session.resizing }
                try await Task.sleep(for: .milliseconds(1100))
                session.consoleChanged(.check, snapshot: console)
                viewer.input(.click(40, 40, 1, true))
                viewer.input(.click(40, 40, 1, false))
                try stream.emit()
                try await Task.sleep(for: .milliseconds(180))
                guard stream.stopped, screenAllowed, session.lastCover == .permission,
                      loginStreams.count == 1, loginFrames == 0, session.captureNeedsAttention,
                      !session.resumeCaptureLocally() else { throw Failure.refusalRetry }
            } else if mode == .timedOutLogin {
                guard let stream = loginStreams.first else { throw Failure.mismatch }
                try await wait { cards == 2 && !session.resizing }
                guard stream.stopped, session.lastLoginResult == .timeout,
                      session.lastCover == .retry else { throw Failure.mismatch }
                try stream.emit()
                guard loginFrames == 0, session.lastCover == .retry else { throw Failure.unsafe }
            } else if mode == .missingLogin {
                // No login frame has ever arrived. A transition from loading to a
                // retryable failure must refresh even a previously static cover.
                guard session.lastCover == .preparing, let stream = loginStreams.first else { throw Failure.mismatch }
                stream.failure = .noWindow
                stream.handler?(nil)
                try await wait { cards == 2 && !session.resizing }
                guard stream.stopped, session.lastLoginResult == .noWindow,
                      session.lastCover == .retry else { throw Failure.mismatch }
            } else {
                viewer.input(.click(40, 40, 1, true))
                viewer.input(.click(40, 40, 1, false))
                session.consoleChanged(.check, snapshot: console)
                try await Task.sleep(for: .milliseconds(300))
                guard session.loginAccess == .wake, session.lastCover == .wakeOnly,
                      loginStreams.isEmpty, cards == 1, screenRequests == 0 else { throw Failure.unsafe }
                // The lock bit disappears first. Do not keep claiming that the
                // user is locked out or show a desktop before revalidation.
                console = awake
                session.consoleChanged(.check, snapshot: console)
                try await wait { cards == 2 && !session.resizing }
                guard session.lastCover == .restoring, session.protected else { throw Failure.unsafe }
            }
            guard captures == 0, !strayInput, !closed, events == 0 else { throw Failure.unsafe }
            console = awake
            session.consoleChanged(.unlocked, snapshot: console)
        } else if mode == .retainedLogin {
            guard session.lastCover == .wake, loginStreams.isEmpty else { throw Failure.unsafe }
            console = Snapshot(active: true, displayAsleep: false, lockReported: true)
            session.consoleChanged(.displayOn, snapshot: console)
            try await wait { cards == 2 && !session.resizing }
            guard session.lastCover == .preparing, let first = loginStreams.first else { throw Failure.unsafe }
            try first.emit()
            try await wait { loginFrames == 1 && !session.resizing }
            guard session.lastCover == nil, session.lastLoginResult == .captured, session.lastLoginCheck != nil,
                  session.unattendedReception == .protected else { throw Failure.mismatch }
            try first.emit(0) // WindowServer delivered an opaque black replacement.
            guard session.lastLoginResult == .blank, session.lastLoginCheck != nil else { throw Failure.mismatch }
            try await wait { cards == 3 && !session.resizing }
            guard session.lastCover == .retry else { throw Failure.mismatch }
            viewer.input(.key(9, true))
            viewer.input(.key(9, false))
            try first.emit() // A late callback must not expose a discarded source.
            try await Task.sleep(for: .milliseconds(850))
            guard first.stopped, first.inputs.isEmpty, loginFrames == 1,
                  loginStreams.count == 1, screenRequests == 0 else { throw Failure.unsafe }
            viewer.input(.click(50, 50, 1, true))
            viewer.input(.click(50, 50, 1, false))
            try await wait { loginStreams.count == 2 }
            guard screenRequests == 1 else { throw Failure.missingDisplayWake }
            let second = loginStreams[1]
            try second.emit()
            try await wait { loginFrames == 2 && !session.resizing }
            viewer.enterBackground()
            try await wait { pauses == [true] }
            try second.emit(0.55)
            guard second.stopped else { throw Failure.unsafe }
            viewer.enterForeground()
            try await wait { pauses == [true, false] && loginStreams.count == 3 }
            try await wait { cards == 4 && !session.resizing }
            let third = loginStreams[2]
            try third.emit()
            try await wait { loginFrames == 3 && !session.resizing }
            // A positive local unlock takes precedence, even before the app
            // receives its notification. No key may enter either desktop.
            console = awake
            viewer.input(.key(9, true))
            viewer.input(.key(9, false))
            try await Task.sleep(for: .milliseconds(120))
            session.consoleChanged(.unlocked, snapshot: console)
            guard loginStreams.allSatisfy({ $0.stopped && $0.inputs.isEmpty }),
                  captures == before, !strayInput else { throw Failure.unsafe }
        } else if mode == .visibleLogin || mode == .interactiveLogin {
            console = Snapshot(active: true, displayAsleep: false, lockReported: true, systemLoginActive: true)
            session.consoleChanged(.displayOn, snapshot: console)
            try await wait { cards >= 2 || closed || wrong }
            guard loginStreams.count == 1, let stream = loginStreams.first else { throw Failure.unsafe }
            try stream.emit()
            try await wait { loginFrames == 1 && !session.resizing }
            guard let check = session.lastLoginCheck, session.unattendedReception == .protected else {
                throw Failure.mismatch
            }
            let keys: [PCInput] = [.click(90, 68, 1, true), .click(90, 68, 1, false),
                                   .key(9, true), .key(9, false)]
            keys.forEach(viewer.input)
            if mode == .interactiveLogin {
                try await wait { stream.inputs.count >= keys.count }
                guard stream.inputs == keys else { throw Failure.unsafe }
            }
            try stream.emit(0.55)
            try await wait { loginFrames == 2 && !session.resizing }
            guard stream.inputs == (mode == .interactiveLogin ? keys : []) else { throw Failure.unsafe }
            guard session.protected, !closed, !wrong, captures == 0, !strayInput else { throw Failure.privateSource }
            console = awake
            session.consoleChanged(.unlocked, snapshot: console)
            guard stream.stopped, session.lastLoginResult == .captured, session.lastLoginCheck == check else {
                throw Failure.unsafe
            }
            try stream.emit()
        } else if observe {
            // Observe only. The app must dispatch the real notifications and
            // schedule its own checks. No synthetic unlock or display request.
            let start = ContinuousClock.now
            let requested = Int(ProcessInfo.processInfo.environment["HANDY_OBSERVE_SECONDS"] ?? "") ?? 600
            let limit = max(16, min(600, requested))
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
                // Sleep and wake have distinct cards while this viewer stays
                // in wake-only mode. Neither is a login or a desktop frame.
                guard cards >= 1, loginStreams.isEmpty, loginFrames == 0, captures == 0,
                      reloads == 0, testScreens == 0, screenRequests == connectionWake,
                      session.protected, !session.canReceiveInput else { throw Failure.unsafe }
                if elapsed >= limit {
                    print("HOLD ONLY", elapsed, "seconds protected, no local return observed. Recovery not tested.")
                    return
                }
                if elapsed >= reported + 60 {
                    reported = elapsed
                    print("Protected for", elapsed, "seconds, waiting frames", cards, "no capture or input")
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
        if mode == .declinedLogin {
            try await wait { !session.protected && cards >= 3 && !session.resizing }
            viewer.input(.text("blocked"))
            viewer.enterBackground()
            try await wait { pauses == [true] }
            viewer.enterForeground()
            try await wait { pauses == [true, false] && cards >= 4 && !session.resizing }
            guard captures == 0 else { throw Failure.refusalCapture }
            guard !session.canReceiveInput, !strayInput else { throw Failure.refusalInput }
            guard screenRequests == 0, holds == 0 else { throw Failure.refusalPower }
            guard session.captureNeedsAttention, reopenedHost().captureNeedsAttention else { throw Failure.refusalResumed }
            screenAllowed = false
            guard !session.resumeCaptureLocally() else { throw Failure.refusalGrant }
            screenAllowed = true
            guard session.resumeCaptureLocally(), !session.captureNeedsAttention, !reopenedHost().captureNeedsAttention
            else { throw Failure.mismatch }
        }
        try await wait { closed || wrong || (testScreens > prior && !session.resizing) }
        let expectedReads = mode == .backgroundUnlock ? 2 : (mode == .launchOff ? 0 : 1)
        guard !wrong, !closed, !session.protected, session.lastCover == nil,
              session.canReceiveInput, tray.state == .sharing,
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
        print("OK", mode.rawValue, "one signed connection, covers", cards, "login frames", loginFrames, "fresh synthetic input")
    }

    @available(macOS 14, *)
    static func checkCaptureRequests() async throws {
        var paused = false, asks = 0
        let requests = MacScreenRequests(paused: { paused }, pause: { paused = true })
        var dismissal: CheckedContinuation<Void, Never>?
        let first = Task { @MainActor in
            try await requests.perform {
                asks += 1
                await withCheckedContinuation { dismissal = $0 }
                throw NSError(domain: SCStreamError.errorDomain, code: SCStreamError.Code.userDeclined.rawValue)
            }
        }
        while dismissal == nil { await Task.yield() }
        first.cancel() // A lock-screen deadline elapsed while the system decision was outstanding.
        let retry = Task { @MainActor in
            try await requests.perform { asks += 1 }
        }
        await Task.yield()
        dismissal?.resume()
        for result in [await first.result, await retry.result] {
            guard case .failure(let error) = result, MacCaptureRestriction.matches(error)
            else { throw Failure.refusalRetry }
        }
        guard asks == 1, paused else { throw Failure.refusalRetry }
        paused = false
        let fresh = try await requests.perform { asks += 1; return 9 }
        guard fresh == 9, asks == 2 else { throw Failure.refusalGrant }
        do {
            try await requests.perform { throw CancellationError() }
        } catch is CancellationError {}
        guard !paused else { throw Failure.refusalCapture }
        print("OK one outstanding request, late refusal honored after timeout, no replay until local resume")
    }

    static func main() {
        guard #available(macOS 14, *) else { exit(77) }
        setbuf(stdout, nil)
        NSApplication.shared.setActivationPolicy(.prohibited)
        Task { @MainActor in
            do {
                if CommandLine.arguments.contains("--android-covers") {
                    guard let path = ProcessInfo.processInfo.environment["HANDY_ANDROID_LOCK_HOST"] else {
                        throw Failure.fixture
                    }
                    try await run(.wakeOnly, androidSession: URL(fileURLWithPath: path))
                } else if CommandLine.arguments.contains("--observe-console") {
                    try await run(.launchLocked, observe: true)
                } else if CommandLine.arguments.contains("--login") {
                    try await checkCaptureRequests()
                    try await run(.deniedLogin)
                    try await run(.declinedDesktop)
                    try await run(.declinedLogin)
                    try await run(.timedOutLogin)
                    try await run(.missingLogin)
                    try await run(.wakeOnly)
                    try await run(.visibleLogin)
                    try await run(.interactiveLogin)
                    try await run(.readOnlyLocked)
                    try await run(.retainedLogin)
                } else {
                    try await checkCaptureRequests()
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
