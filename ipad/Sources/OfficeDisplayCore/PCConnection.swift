import CryptoKit
import Foundation

/// One foreground connection initiated by the user. Each retry creates a new PCSession
/// with its own TLS verification, signed challenge, decoder, input state and ACK sequence.
@MainActor
public final class PCConnection {
    private let host: String
    private let port: UInt16
    private let pin: String?
    private let identity: Curve25519.Signing.PrivateKey
    private let mode: PCMode
    private let pair: Bool
    private let strategy: PCStrategy
    private var rate: PCDisplayRate
    private var supportsRateChanges = false
    private let preference: PCPathPreference
    private let split: Bool
    private let limits: PCStartLimits
    private let progress: (PCStep) -> Void
    private let certificateChanged: (PCFingerprintChange) -> Void
    private let validateBinding: (() -> Bool)?
    private let event: (PCEvent) -> Void
    private var plan = PCRecoveryPlan()
    private var session: PCSession?
    private var generation = UUID()
    private var display: PCDisplayBuffer?
    private var retryTask: Task<Void, Never>?
    private var expiryTask: Task<Void, Never>?
    private var started = false
    private var stopped = false
    private var ready = false
    private var inputPaused = false
    private var now: TimeInterval { ProcessInfo.processInfo.systemUptime }

    /// Pass a local binding check to enable bounded recovery for an already paired device.
    /// The callback is never used to enroll a device or change its certificate.
    public init(host: String, port: UInt16 = OfficeWire.port, pin: String?,
                identity: Curve25519.Signing.PrivateKey, mode: PCMode, pair: Bool,
                strategy: PCStrategy = .office, rate: PCDisplayRate = .kbps4096,
                preference: PCPathPreference = .system, split: Bool = true,
                validateBinding: (() -> Bool)? = nil,
                limits: PCStartLimits = PCStartLimits(), progress: @escaping (PCStep) -> Void = { _ in },
                certificateChanged: @escaping (PCFingerprintChange) -> Void = { _ in },
                event: @escaping (PCEvent) -> Void) {
        self.host = host
        self.port = port
        self.pin = pin
        self.identity = identity
        self.mode = mode
        self.pair = pair
        self.strategy = strategy
        self.rate = rate
        self.preference = preference
        self.split = split
        self.limits = limits
        self.progress = progress
        self.certificateChanged = certificateChanged
        self.validateBinding = pair || pin == nil ? nil : validateBinding
        self.event = event
    }

    public func start() {
        guard !started, !stopped else { return }
        started = true
        dial()
    }

    public func input(_ input: PCInput) {
        guard ready, !inputPaused else { return }
        session?.input(input)
    }

    /// Only a fresh user action after .restored may re-enable control.
    public func resumeInput() {
        guard ready else { return }
        inputPaused = false
    }

    /// Changes only the current desktop's requested media budget. A later
    /// recovery uses the newest user selection on a new, fully verified link.
    @discardableResult
    public func requestDisplayRate(_ value: PCDisplayRate) -> Bool {
        guard ready, !stopped, !pair, mode.displays, mode == .view || !inputPaused,
              supportsRateChanges, value != rate, let session else { return false }
        rate = value
        session.requestDisplayRate(value)
        return true
    }

    public func releaseInputs() { session?.releaseInputs() }

    /// Invalidate callbacks before releasing the socket, including when the app goes into the background.
    public func stop() {
        guard !stopped else { return }
        stopped = true
        expiryTask?.cancel()
        retryTask?.cancel()
        clearAttempt()
    }

    deinit {
        display?.close()
        retryTask?.cancel()
        expiryTask?.cancel()
        session?.stop()
    }

    private func clearAttempt() {
        generation = UUID()
        ready = false
        supportsRateChanges = false
        display?.close()
        display = nil
        session?.stop()
        session = nil
    }

    private func dial() {
        guard !stopped else { return }
        let token = generation
        let buffer = PCDisplayBuffer()
        display = buffer
        let link = PCSession(identity: identity, mode: mode, pair: pair, strategy: strategy, rate: rate,
                             split: split, limits: limits, progress: { [weak self] step in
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
                    guard let self, self.generation == token, let update = buffer.take() else { return }
                    if update.invalidated { self.accept(.displayPending, token: token) }
                    if let frame = update.frame { self.accept(.frame(frame), token: token) }
                    if let metrics = update.metrics { self.accept(.metrics(metrics), token: token) }
                }
            default:
                DispatchQueue.main.async { [weak self] in self?.accept(value, token: token) }
            }
        })
        session = link
        link.start(host: host, pin: pin, port: port, preference: preference)
    }

    private func accept(_ value: PCEvent, token: UUID) {
        guard generation == token else { return }
        switch value {
        case .features(let features):
            supportsRateChanges = features.canReconfigure == true
            event(value)
        case .displayPending:
            ready = false
            event(value)
        case .frame, .controlsReady:
            if let expires = plan.expires, now >= expires { return timedOut() }
            let report = plan.becameReady(at: now)
            if report != nil { inputPaused = true }
            ready = true
            expiryTask?.cancel()
            expiryTask = nil
            event(value)
            guard generation == token else { return }
            if case .frame(let frame) = value { session?.presented(frame.sequence) }
            if let report { event(.restored(report)) }
        default: event(value)
        }
    }

    private func timedOut() {
        stop()
        event(.closed("重连超时，请检查网络后手动连接"))
    }

    private func ended(_ reason: String, cause: PCEndCause) {
        clearAttempt()
        guard let validateBinding, let retry = plan.retry(cause, at: now), let expires = plan.expires else {
            let endedDuringRetry = plan.expires != nil && cause != .terminal
            stop()
            event(.closed(endedDuringRetry ? "\(reason)，已停止重连" : reason))
            return
        }
        if expiryTask == nil {
            let duration = max(0, expires - now)
            expiryTask = Task { [weak self] in
                do { try await Task.sleep(nanoseconds: UInt64(duration * 1_000_000_000)) }
                catch { return }
                guard !Task.isCancelled, let self, self.plan.expires == expires else { return }
                self.timedOut()
            }
        }
        let token = generation
        retryTask = Task { [weak self] in
            do { try await Task.sleep(nanoseconds: UInt64(retry.delay) * 1_000_000_000) }
            catch { return }
            guard !Task.isCancelled, let self, self.generation == token else { return }
            if self.now >= expires { return self.timedOut() }
            guard validateBinding() else {
                self.stop()
                self.event(.closed("无法确认原配对，已停止重连，请检查本地配对和钥匙串"))
                return
            }
            self.dial()
        }
        event(.reconnecting(attempt: retry.attempt, limit: PCRecoveryPlan.delays.count, reason: reason))
    }
}
