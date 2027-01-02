import CryptoKit
import Foundation
import Network

/// One user-initiated connection, including a temporary stay in the background. Each retry creates a new PCSession
/// with its own TLS verification, signed challenge, decoder, input state and ACK sequence.
@MainActor
public final class PCConnection {
    /// Optional local display observation. No wall time or device identity leaves the viewer.
    public var timeToRefreshUS: ((UInt32) -> Int?)?
    /// A verified host explicitly lacks this viewer's pairing. The UI can offer a
    /// manual renewal, but this connection never initiates a pairing on its own.
    public var onPairingRequired: (() -> Void)?
    public var onDesktopConflict: ((PCDesktopNotice) -> Void)?
    /// Called once before a terminal close of a previously usable desktop.
    /// Local stop, admission errors and successful retries never publish one.
    public var onInterruption: ((PCInterruptionReason) -> Void)?
    private var wasUsable = false
    private let host: String
    private let port: UInt16
    private let pin: String?
    private let identity: Curve25519.Signing.PrivateKey
    private let mode: PCMode
    private let pair: Bool
    private let visit: PCVisit
    private var strategy: PCStrategy
    private var rate: PCDisplayRate
    private var supportsRateChanges = false
    private var inputClipboard = false
    private var waitingForInput = false
    private var microphoneParent: String?
    private var microphoneChannel: PCMicChannel?
    private var microphoneTask: Task<Void, Never>?
    private static weak var microphoneOwner: PCConnection?
    public static var isSharingMicrophone: Bool { microphoneOwner?.microphoneStatus.active == true }
    public var onMicrophoneChange: ((PCMicrophoneStatus) -> Void)?
    public private(set) var microphoneStatus = PCMicrophoneStatus.muted {
        didSet { if oldValue != microphoneStatus { onMicrophoneChange?(microphoneStatus) } }
    }
    public var canUseMicrophone: Bool {
        microphoneParent != nil && ready && !stopped && !pair && !inputPaused && !waitingForInput &&
            backgroundSince == nil && mode == .desktop && visit == .regular && validateBinding != nil
    }

    @discardableResult
    func startMicrophone(_ source: PCMicInput) -> Bool {
        guard canUseMicrophone, microphoneChannel == nil, let parent = microphoneParent,
              let pin, let port = NWEndpoint.Port(rawValue: port),
              let validateBinding, validateBinding() else { return false }
        Self.microphoneOwner?.stopMicrophone()
        Self.microphoneOwner = self
        let token = generation
        let channel = PCMicChannel(input: source, current: { [weak self] in
            guard let self else { return false }
            return self.generation == token && self.canUseMicrophone && self.microphoneParent == parent &&
                Self.microphoneOwner === self
        }, status: { [weak self] state in
            guard let self, self.generation == token, Self.microphoneOwner === self else { return }
            if !state.active {
                self.microphoneChannel = nil
                self.microphoneTask = nil
                Self.microphoneOwner = nil
            }
            self.microphoneStatus = state
        })
        microphoneChannel = channel
        microphoneTask = Task { [host, preference, identity] in
            await channel.connect(host: host, port: port, pin: pin, preference: preference,
                                  parent: parent, key: identity, validate: validateBinding)
        }
        microphoneStatus = .starting
        return true
    }

    public func stopMicrophone() {
        microphoneTask?.cancel()
        microphoneChannel?.close()
        microphoneStatus = .muted
    }
    #if os(macOS)
    public var clipboardSource: MacClipboardSource? {
        didSet {
            closeClipboard()
            revisionBeforePause = nil
            legacyRevision = nil
            startClipboardIfReady()
        }
    }
    private var revisionBeforePause: Int?
    private var clipboardGranted = false
    private var legacyRevision: Int?
    private var legacyWrite: Task<Void, Never>?
    private var clipboardParent: String?
    private var clipboardNegotiated = false
    private var clipboardChannel: MacClipboardChannel?
    private var clipboardWorker: Task<Void, Never>?
    public var synchronizingClipboard: Bool { clipboardChannel?.ready == true }

    /// A true result hands the request to the synchronized desktop. An unavailable
    /// negotiated link cannot silently retry the same paste over a legacy channel.
    public func prepareClipboardPaste(_ completion: @escaping (Bool) -> Void) -> Bool {
        guard let source = clipboardSource, clipboardGranted else { return false }
        guard clipboardActive else { completion(false); return true }
        if !clipboardNegotiated {
            prepareLegacyPaste(source, completion)
            return true
        }
        guard let channel = clipboardChannel else { completion(false); return true }
        channel.paste(completion)
        return true
    }

    /// Legacy hosts cannot report menu copies. Once a local revision is confirmed,
    /// later shortcuts go straight to the host without reading or replacing its clipboard.
    private func prepareLegacyPaste(_ source: MacClipboardSource, _ completion: @escaping (Bool) -> Void) {
        guard legacyWrite == nil, let pin else { return completion(false) }
        let count = source.revision()
        if legacyRevision == count { return completion(true) }
        guard validateBinding?() == true, let text = source.read(), let value = try? PCClipboardValue(text: text),
              source.revision() == count else { return completion(false) }
        let token = generation
        let current: @MainActor () -> Bool = { [weak self] in
            guard let self else { return false }
            return !Task.isCancelled && self.generation == token && self.clipboardActive &&
                !self.clipboardNegotiated && source.revision() == count
        }
        legacyWrite = Task { [weak self] in
            guard let self else { completion(false); return }
            defer { if !Task.isCancelled { self.legacyWrite = nil } }
            guard current() else { return completion(false) }
            do {
                if try await !self.writeShortClipboard(value) {
                    guard current(), self.validateBinding?() == true else { return completion(false) }
                    let channel = PCClipboard(host: self.host, pin: pin, identity: self.identity,
                                              port: self.port, preference: self.preference, current: current)
                    try await channel.send(value)
                }
                guard current() else { return completion(false) }
                self.legacyRevision = count
                completion(true)
            } catch { completion(false) }
        }
    }

    private var clipboardActive: Bool {
        clipboardGranted && ready && !stopped && !pair && !inputPaused && !waitingForInput &&
            backgroundSince == nil && mode == .desktop && visit == .regular && clipboardSource?.permitted() == true
    }

    private func closeClipboard() {
        legacyWrite?.cancel()
        legacyWrite = nil
        clipboardChannel?.close()
        clipboardChannel = nil
        clipboardWorker?.cancel()
        clipboardWorker = nil
    }

    private func startClipboardIfReady(recoverOnce: Bool = true) {
        guard clipboardActive, let clipboardSource else { return }
        guard clipboardNegotiated else {
            if legacyRevision == nil { legacyRevision = clipboardSource.revision() }
            return
        }
        guard clipboardChannel == nil, let parent = clipboardParent,
              let pin, let port = NWEndpoint.Port(rawValue: port), let validateBinding, validateBinding() else { return }
        let queue = DispatchQueue(label: "handy.clipboard.sync", qos: .utility)
        let trust = PCLeafCheck()
        let link = PCTransport.client(host: host, port: port, pin: pin, split: true,
                                      preference: preference, queue: queue) {
            trust.verify($0)
        }
        let token = generation
        let state = MacClipboardSync(controller: clipboardSource, lastActive: revisionBeforePause)
        revisionBeforePause = nil
        let channel = MacClipboardChannel(stream: PCStream(link), sync: state,
            current: { [weak self] in
                guard let self else { return false }
                return self.generation == token && self.clipboardActive && self.clipboardNegotiated &&
                    self.clipboardParent == parent
            }, validate: validateBinding)
        clipboardChannel = channel
        link.start(queue: queue)
        clipboardWorker = Task { [weak self, identity] in
            await withTaskCancellationHandler {
                await channel.connect(pin: pin, parent: parent, key: identity, trust: trust)
            } onCancel: { link.cancel() }
            // Keep the desktop alive. Replace the link once with a new proof
            // and baseline. Never carry a packet, receipt or paste into it.
            guard recoverOnce, channel.interrupted else { return }
            do { try await Task.sleep(for: .milliseconds(600)) } catch { return }
            guard !Task.isCancelled, let self, self.generation == token, self.clipboardChannel === channel,
                  self.clipboardParent == parent, self.clipboardNegotiated, self.clipboardActive else { return }
            self.revisionBeforePause = channel.observedRevision
            self.clipboardChannel = nil
            self.startClipboardIfReady(recoverOnce: false)
        }
    }
    #endif
    private var supportsDisplayPause = false
    private var supportsStrategyChanges = false
    private var supportsResolutionChanges = false
    private let preference: PCPathPreference
    private let split: Bool
    private let deviceKind: PCDeviceKind?
    private let deviceNames: PCDeviceNames?
    private let limits: PCStartLimits
    private let progress: (PCStep) -> Void
    private let certificateChanged: (PCFingerprintChange) -> Void
    private let validateBinding: (() -> Bool)?
    private let autoReconnect: Bool
    private let event: (PCEvent) -> Void
    private var plan = PCRecoveryPlan()
    private var session: PCSession?
    private var generation = UUID()
    private var display: PCDisplayBuffer?
    private var presentation: PCPictureClock
    private var nextPicture: Task<Void, Never>?
    private var retryTask: Task<Void, Never>?
    private var expiryTask: Task<Void, Never>?
    private var backgroundSince: TimeInterval?
    private var parkedVerifiedDisplay = false
    private var deferredEnd: (reason: String, cause: PCEndCause, failedAt: TimeInterval)?
    private var scheduledRetry: PCRecoveryPlan.Retry?
    private var interruptedOpening = false
    private var pendingControls = false
    private var started = false
    private var stopped = false
    private var ready = false
    private var inputPaused = false
    private var now: TimeInterval { ProcessInfo.processInfo.systemUptime }

    /// Compatibility with clients that only distinguish one-time guest keys.
    public convenience init(host: String, port: UInt16 = OfficeWire.port, pin: String?,
                            identity: Curve25519.Signing.PrivateKey, mode: PCMode, pair: Bool, guestPair: Bool,
                            strategy: PCStrategy = .office, rate: PCDisplayRate = .kbps4096,
                            preference: PCPathPreference = .system, split: Bool = true, refresh: PCRefreshLimit = .automatic,
                            deviceKind: PCDeviceKind? = nil, knownV3Hints: Bool = false, deviceNames: PCDeviceNames? = nil,
                            validateBinding: (() -> Bool)? = nil, autoReconnect: Bool = true,
                            limits: PCStartLimits = PCStartLimits(), progress: @escaping (PCStep) -> Void = { _ in },
                            certificateChanged: @escaping (PCFingerprintChange) -> Void = { _ in },
                            event: @escaping (PCEvent) -> Void) {
        self.init(host: host, port: port, pin: pin, identity: identity, mode: mode, pair: pair,
                  visit: guestPair ? .guest : .regular, strategy: strategy, rate: rate,
                  preference: preference, split: split, refresh: refresh, deviceKind: deviceKind,
                  knownV3Hints: knownV3Hints, deviceNames: deviceNames, validateBinding: validateBinding,
                  autoReconnect: autoReconnect, limits: limits, progress: progress,
                  certificateChanged: certificateChanged, event: event)
    }

    /// A saved binding is checked before returning to a still-open socket, even
    /// if the user disables automatic reconnection after network loss.
    /// The callback is never used to enroll a device or change its certificate.
    public init(host: String, port: UInt16 = OfficeWire.port, pin: String?,
                identity: Curve25519.Signing.PrivateKey, mode: PCMode, pair: Bool, visit: PCVisit = .regular,
                strategy: PCStrategy = .office, rate: PCDisplayRate = .kbps4096,
                preference: PCPathPreference = .system, split: Bool = true, refresh: PCRefreshLimit = .automatic,
                deviceKind: PCDeviceKind? = nil, knownV3Hints: Bool = false, deviceNames: PCDeviceNames? = nil,
                validateBinding: (() -> Bool)? = nil, autoReconnect: Bool = true,
                limits: PCStartLimits = PCStartLimits(), progress: @escaping (PCStep) -> Void = { _ in },
                certificateChanged: @escaping (PCFingerprintChange) -> Void = { _ in },
                event: @escaping (PCEvent) -> Void) {
        self.host = host
        self.port = port
        self.pin = pin
        self.identity = identity
        self.mode = mode
        self.pair = pair
        self.visit = visit
        self.strategy = strategy
        presentation = PCPictureClock(refresh)
        self.rate = rate
        self.preference = preference
        self.split = split
        // A Mac running the previous listener closes TLS if a v3-only client
        // offers an unknown ALPN and there is no common protocol. Use plain v3
        // until this pinned host actually negotiated hints in a display session.
        // A failed handshake must never cause a second, downgraded attempt.
        let compatible = mode.offersSplit(enabled: split, pair: pair) || knownV3Hints
        let bound = !pair && visit == .regular && pin != nil
        self.deviceKind = bound && compatible ? deviceKind : nil
        self.deviceNames = bound ? deviceNames : nil
        self.limits = limits
        self.progress = progress
        self.certificateChanged = certificateChanged
        self.validateBinding = bound ? validateBinding : nil
        self.autoReconnect = visit == .regular && autoReconnect
        self.event = event
    }

    public func start() {
        guard !started, !stopped else { return }
        started = true
        dial()
    }

    /// False is a preflight decision only. Never re-send a write that
    /// reached the input queue, even when the receipt was lost.
    public func writeShortClipboard(_ value: PCClipboardValue) async throws -> Bool {
        guard inputClipboard else { return false }
        let id = UUID()
        guard let packet = try PCInputClipboard.packet(value, id: id) else { return false }
        guard backgroundSince == nil, ready, !inputPaused, !stopped, !pair,
              mode == .desktop, visit == .regular, let session else { throw PCClipboardError.denied }
        guard validateBinding?() == true else { throw PCClipboardError.identity }
        let token = generation
        try await withTaskCancellationHandler {
            try Task.checkCancellation()
            try await withCheckedThrowingContinuation { receipt in
                session.writeClipboard(packet, id: id, receipt: receipt)
            }
            try Task.checkCancellation()
        } onCancel: {
            Task { @MainActor in
                guard self.generation == token else { return }
                self.session?.cancelClipboardWrite(id: id)
            }
        }
        guard generation == token, self.session === session, ready, !inputPaused,
              backgroundSince == nil, !stopped else { throw PCClipboardError.unconfirmed }
        return true
    }

    public func input(_ input: PCInput) {
        guard backgroundSince == nil, ready, !inputPaused else { return }
        session?.input(input)
    }

    /// The owner must discard stale input handlers before resuming after .restored.
    public func resumeInput() {
        guard backgroundSince == nil, ready else { return }
        inputPaused = false
        #if os(macOS)
        startClipboardIfReady()
        #endif
    }

    /// Changes only the current desktop's requested media budget. A later
    /// recovery uses the newest user selection on a new, fully verified link.
    @discardableResult
    public func requestDisplayRate(_ value: PCDisplayRate) -> Bool {
        guard backgroundSince == nil, ready, !stopped, !pair, mode.displays, mode == .view || !inputPaused,
              supportsRateChanges, value != rate, let session else { return false }
        rate = value
        session.requestDisplayRate(value)
        return true
    }

    @discardableResult
    public func requestDisplayStrategy(_ value: PCStrategy) -> Bool {
        guard backgroundSince == nil, ready, !stopped, !pair, mode.displays, mode == .view || !inputPaused,
              supportsStrategyChanges, value != strategy, value == .office || rate.rawValue >= 1024,
              let session else { return false }
        strategy = value
        session.requestDisplayRate(rate, strategy: value)
        return true
    }

    /// A resize is local to this authenticated desktop. Recovery always
    /// starts at the host's current size and negotiates permissions anew.
    @discardableResult
    public func requestDisplayResolution(_ value: PCDisplayResolution) -> Bool {
        guard backgroundSince == nil, ready, !stopped, !pair, visit == .regular, pin != nil, !inputPaused,
              mode == .desktop, supportsResolutionChanges, let session else { return false }
        session.requestDisplayRate(rate, resolution: value)
        return true
    }

    public func releaseInputs() { session?.releaseInputs() }

    #if os(iOS)
    /// An inactive foreground scene still owns its live desktop. Keep the
    /// normal display ACKs, pairing and decoder, changing only delivery pace.
    public func setSystemOverlay(_ covered: Bool) {
        guard started, !stopped, mode.displays, presentation.systemOverlay != covered else { return }
        presentation.systemOverlay = covered
        if covered && microphoneStatus == .live { stopMicrophone() }
        guard nextPicture != nil else { return }
        nextPicture?.cancel()
        nextPicture = nil
        drain(generation)
    }
    #endif

    /// Keep the authenticated channel and any pending approval. No background
    /// execution entitlement, retry timer, fresh input or display ACK is needed.
    public func enterBackground() {
        guard started, !stopped, backgroundSince == nil else { return }
        backgroundSince = now
        stopMicrophone()
        parkedVerifiedDisplay = ready && supportsDisplayPause && autoReconnect &&
            !pair && visit == .regular && pin != nil && validateBinding != nil
        #if os(macOS)
        revisionBeforePause = clipboardChannel?.observedRevision
        closeClipboard()
        #endif
        cancelPicture()
        if !ready && plan.expires == nil { interruptedOpening = true }
        session?.releaseInputs()
        if supportsDisplayPause {
            display?.suspend(true)
            if ready {
                ready = false
                event(.displayPending)
            }
        }
        session?.setBackground(true)
        retryTask?.cancel()
        retryTask = nil
        expiryTask?.cancel()
        expiryTask = nil
    }

    public func enterForeground() {
        guard !stopped, let since = backgroundSince else { return }
        backgroundSince = nil
        let resumed = now
        plan.pause(for: resumed - since, resumingDisplayAt: parkedVerifiedDisplay ? resumed : nil)
        parkedVerifiedDisplay = false
        guard validateBinding?() != false else { return invalidBinding() }
        if let ended = deferredEnd {
            deferredEnd = nil
            return recover(ended.reason, cause: ended.cause, failedAt: ended.failedAt)
        }
        if let expires = plan.expires {
            guard now < expires else { return timedOut() }
            armExpiry(expires)
            if let retry = scheduledRetry { return schedule(retry, expires: expires) }
        }
        let token = generation
        session?.setBackground(false, resuming: supportsDisplayPause ? display : nil)
        if pendingControls {
            pendingControls = false
            accept(.controlsReady, token: token)
        }
        drain(token)
        #if os(macOS)
        startClipboardIfReady()
        #endif
    }

    /// Invalidate callbacks before releasing the socket on an explicit stop.
    public func stop() {
        guard !stopped else { return }
        stopped = true
        deferredEnd = nil
        backgroundSince = nil
        scheduledRetry = nil
        expiryTask?.cancel()
        retryTask?.cancel()
        clearAttempt()
    }

    deinit {
        microphoneTask?.cancel()
        if let channel = microphoneChannel { Task { @MainActor in channel.close() } }
        #if os(macOS)
        legacyWrite?.cancel()
        clipboardWorker?.cancel()
        #endif
        nextPicture?.cancel()
        display?.close()
        retryTask?.cancel()
        expiryTask?.cancel()
        session?.stop()
    }

    private func cancelPicture() {
        nextPicture?.cancel()
        nextPicture = nil
        presentation.reset()
    }

    private func clearAttempt() {
        stopMicrophone()
        microphoneParent = nil
        waitingForInput = false
        #if os(macOS)
        revisionBeforePause = nil
        legacyRevision = nil
        clipboardGranted = false
        clipboardNegotiated = false
        clipboardParent = nil
        closeClipboard()
        #endif
        cancelPicture()
        generation = UUID()
        pendingControls = false
        ready = false
        supportsRateChanges = false
        supportsDisplayPause = false
        supportsStrategyChanges = false
        supportsResolutionChanges = false
        display?.close()
        display = nil
        session?.stop()
        session = nil
    }

    private func dial() {
        guard !stopped, backgroundSince == nil else { return }
        scheduledRetry = nil
        let token = generation
        let buffer = PCDisplayBuffer()
        display = buffer
        let link = PCSession(identity: identity, mode: mode, pair: pair, visit: visit, strategy: strategy, rate: rate,
                             split: split, deviceKind: deviceKind, limits: limits, progress: { [weak self] step in
            DispatchQueue.main.async { [weak self] in
                guard let self, self.generation == token else { return }
                self.progress(step)
            }
        }, certificateChanged: { [weak self] change in
            DispatchQueue.main.async { [weak self] in
                guard let self, self.generation == token, self.pin == change.saved else { return }
                self.certificateChanged(change)
            }
        }, onEnd: { [weak self] reason, cause in
            buffer.close()
            DispatchQueue.main.async { [weak self] in
                guard let self, self.generation == token else { return }
                self.ended(reason, cause: cause)
            }
        }, event: { [weak self] value in
            switch value {
            case .displayPending, .frame, .metrics:
                guard buffer.offer(value) else { return }
                DispatchQueue.main.async { [weak self] in
                    self?.drain(token)
                }
            default:
                DispatchQueue.main.async { [weak self] in self?.accept(value, token: token) }
            }
        })
        if let deviceNames, let pin {
            link.names = DeviceNameClient(book: deviceNames, host: host, port: port, pin: pin,
                                          identity: identity, preference: preference)
        }
        link.microphoneDidBind = { [weak self] parent in
            DispatchQueue.main.async { [weak self] in
                guard let self, self.generation == token else { return }
                if parent != self.microphoneParent { self.stopMicrophone() }
                self.microphoneParent = parent
            }
        }
        #if os(macOS)
        link.clipboardDidBind = { [weak self] parent in
            DispatchQueue.main.async { [weak self] in
                guard let self, self.generation == token else { return }
                self.clipboardParent = parent
                if parent == nil { self.closeClipboard(); return }
                self.startClipboardIfReady()
            }
        }
        #endif
        session = link
        link.start(host: host, pin: pin, port: port, preference: preference)
    }

    private func drain(_ token: UUID) {
        guard generation == token, backgroundSince == nil, let display else { return }
        let delay = presentation.wait(at: now)
        if delay > 0, ready, display.deferPicture() {
            guard nextPicture == nil else { return }
            // The buffer owns just the newest complete picture. There is no
            // extra decode queue, repeating timer or change to the wire format.
            nextPicture = Task { [weak self] in
                do { try await Task.sleep(nanoseconds: UInt64(ceil(delay * 1_000_000_000))) }
                catch { return }
                guard !Task.isCancelled, let self, self.generation == token else { return }
                self.nextPicture = nil
                self.drain(token)
            }
            return
        }
        guard let update = display.take() else { return }
        if update.invalidated {
            cancelPicture()
            accept(.displayPending, token: token)
        }
        if let frame = update.frame {
            presentation.delivered(at: now)
            accept(.frame(frame), token: token)
        }
        if let metrics = update.metrics { accept(.metrics(metrics), token: token) }
    }

    private func accept(_ value: PCEvent, token: UUID) {
        guard generation == token else { return }
        switch value {
        case .features(let features):
            inputClipboard = features.inputClipboard
            #if os(macOS)
            clipboardGranted = features.clipboard
            clipboardNegotiated = features.clipboardSync
            if !clipboardNegotiated { closeClipboard() }
            #endif
            supportsDisplayPause = mode.displays && features.canPauseDisplay
            if supportsDisplayPause, backgroundSince != nil { display?.suspend(true) }
            supportsRateChanges = features.canReconfigure == true
            supportsStrategyChanges = features.canChangeStrategy
            supportsResolutionChanges = features.canChangeResolution
            event(value)
        case .metrics(let metrics):
            if metrics.videoFallback { supportsStrategyChanges = false }
            event(value)
        case .displayPending:
            ready = false
            stopMicrophone()
            #if os(macOS)
            closeClipboard()
            #endif
            event(value)
        case .waitingForInput(let waiting):
            waitingForInput = waiting
            if waiting { stopMicrophone() }
            #if os(macOS)
            if waiting { closeClipboard() }
            else { startClipboardIfReady() }
            #endif
            event(value)
        case .frame, .controlsReady:
            if backgroundSince != nil { pendingControls = true; return }
            interruptedOpening = false
            if let expires = plan.expires, now >= expires { return timedOut() }
            let report = plan.becameReady(at: now)
            #if os(macOS)
            let newlyReady = !ready
            #endif
            if report != nil { inputPaused = true }
            ready = true
            wasUsable = true
            expiryTask?.cancel()
            expiryTask = nil
            event(value)
            guard generation == token else { return }
            if case .frame(let frame) = value {
                let timing = frame.isVideoPicture ? timeToRefreshUS?(frame.sequence) : nil
                session?.presented(frame.sequence, refreshUS: timing,
                                   convertAt: frame.isVideoPicture ? presentation.videoConversionDeadline : nil)
            }
            if let report { event(.restored(report)) }
            #if os(macOS)
            if newlyReady { startClipboardIfReady() }
            #endif
        default: event(value)
        }
    }

    private func terminate(_ message: String, reason: PCInterruptionReason) {
        guard !stopped else { return }
        stop()
        if wasUsable { onInterruption?(reason) }
        event(.closed(message))
    }

    private func timedOut() {
        terminate("重连超时，请检查网络后手动连接", reason: .retryFailed)
    }

    private func ended(_ reason: String, cause reported: PCEndCause) {
        clearAttempt()
        if case .occupied(let notice, _) = reported, !pair, visit == .regular, pin != nil, mode.displays,
           backgroundSince == nil, plan.expires == nil {
            onDesktopConflict?(notice)
        }
        if wasUsable, case .occupied(_, false) = reported {
            return terminate(reason, reason: .busy)
        }
        let cause = reported.recoveryCause
        if cause == .pairingRequired, !pair, visit == .regular, pin != nil { onPairingRequired?() }
        if backgroundSince != nil, autoReconnect, validateBinding != nil, cause == .network || cause == .busy {
            deferredEnd = (reason, cause, now)
            return
        }
        recover(reason, cause: cause)
    }

    private func recover(_ reason: String, cause: PCEndCause, failedAt: TimeInterval? = nil) {
        guard autoReconnect, validateBinding != nil,
              let retry = plan.retry(cause, at: now, interruptedOpening: interruptedOpening, failedAt: failedAt),
              let expires = plan.expires else {
            let endedDuringRetry = plan.expires != nil && (cause == .network || cause == .busy)
            terminate(endedDuringRetry ? "\(reason)，已停止重连" : reason,
                      reason: cause.interruption(afterRetry: endedDuringRetry))
            return
        }
        armExpiry(expires)
        schedule(retry, expires: expires)
        event(.reconnecting(attempt: retry.attempt, limit: PCRecoveryPlan.delays.count, reason: reason))
    }

    private func invalidBinding() {
        terminate("无法确认原配对，已停止连接，请检查本地配对和钥匙串", reason: .binding)
    }

    private func armExpiry(_ expires: TimeInterval) {
        guard expiryTask == nil else { return }
        let duration = max(0, expires - now)
        expiryTask = Task { [weak self] in
            do { try await Task.sleep(nanoseconds: UInt64(duration * 1_000_000_000)) }
            catch { return }
            guard !Task.isCancelled, let self, self.backgroundSince == nil,
                  self.plan.expires == expires else { return }
            self.timedOut()
        }
    }

    private func schedule(_ retry: PCRecoveryPlan.Retry, expires: TimeInterval) {
        let token = generation
        scheduledRetry = retry
        retryTask = Task { [weak self] in
            guard let start = self?.now else { return }
            let remaining = retry.remaining(at: start)
            if remaining > 0 {
                do { try await Task.sleep(nanoseconds: UInt64((remaining * 1_000_000_000).rounded(.up))) }
                catch { return }
            }
            guard !Task.isCancelled, let self, self.generation == token, self.backgroundSince == nil else { return }
            guard self.now < expires else { return self.timedOut() }
            guard self.validateBinding?() == true else { return self.invalidBinding() }
            self.dial()
        }
    }
}
