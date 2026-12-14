#if os(macOS)
import CryptoKit
import Foundation
import Network

public enum MacCompanionState: Equatable {
    case closed, waiting, review(UUID, String, String), approved, connected
}

public enum MacHostEvent {
    case companion(MacCompanionState)
    case resizing(Bool)
    case metrics(MacHostMetrics)
    case controlling(width: Int, height: Int)
    case listening(UInt16), review(UUID, String, String), authorized, sharing, fileSessions(Int), disconnected, failed
}

/// The primary key is fixed until stop. An explicit, separate invitation can add one
/// input-only peer for the lifetime of an acknowledged display connection.
@MainActor
public final class MacReceiver {
    public typealias Capture = () async throws -> HostPicture
    /// Read the current position without a screen capture. Return nil if the
    /// authorized display or its mapping has changed or is unavailable.
    public typealias ReadCursor = () -> HostCursor?
    public typealias Input = (PCInput?) -> Void
    /// Returns the authorized input coordinate space without capturing a screen.
    public typealias ControllerSize = () -> (Int, Int)?
    private let listener: NWListener
    private let host: String
    private let event: (MacHostEvent) -> Void
    private let capture: Capture
    private let readCursor: ReadCursor?
    private let input: Input
    private var allowed: String?
    private let allowDisplay: Bool
    private let allowInput: Bool
    private let controllerSize: ControllerSize?
    private let shared: TransferDirectory?
    private var fileSessions = 0
    private var incoming: [UUID: (link: NWConnection, operation: Task<Void, Never>)] = [:]
    private var stopped = false
    private var ownership = MacInputOwnership()
    private lazy var primary = MacPeer(
        allowDisplay: allowDisplay, allowInput: allowInput, files: shared != nil,
        controllerSize: controllerSize, readCursor: readCursor, capture: capture,
        input: { [weak self] in self?.route($0, from: .primary) },
        event: { [weak self] in self?.primaryEvent($0) })
    private var companion: MacPeer?
    private var controllerKey: String?
    private var invitation: Task<Void, Never>?
    private var inviteDeadline: ContinuousClock.Instant?

    public init(identity: MacHostIdentity, loopback: Bool = false,
                sharedFolder: URL? = nil, allowDisplay: Bool = true, allowInput: Bool = false,
                controllerSize: ControllerSize? = nil, readCursor: ReadCursor? = nil,
                capture: @escaping Capture, input: @escaping Input,
                event: @escaping (MacHostEvent) -> Void) throws {
        guard allowDisplay || (allowInput && controllerSize != nil) || sharedFolder != nil else {
            throw TransferError.permission
        }
        shared = try sharedFolder.map(TransferDirectory.init)
        self.allowDisplay = allowDisplay
        self.allowInput = allowInput
        self.controllerSize = allowInput ? controllerSize : nil
        self.host = identity.fingerprint
        self.readCursor = allowDisplay ? readCursor : nil
        self.capture = capture
        self.input = input
        self.event = event
        let tls = NWProtocolTLS.Options()
        guard let local = sec_identity_create(try identity.identity()) else { throw MacHostIdentity.Failure.credentials }
        sec_protocol_options_set_local_identity(tls.securityProtocolOptions, local)
        sec_protocol_options_set_min_tls_protocol_version(tls.securityProtocolOptions, .TLSv12)
        let params = NWParameters(tls: tls, tcp: NWProtocolTCP.Options())
        if loopback { params.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: .any) }
        listener = try NWListener(using: params, on: loopback ? .any : NWEndpoint.Port(rawValue: OfficeWire.port)!)
    }

    public func start() {
        listener.stateUpdateHandler = { [weak self] state in
            MainActor.assumeIsolated {
                guard let self, !self.stopped else { return }
                switch state {
                case .ready: if let port = self.listener.port { self.event(.listening(port.rawValue)) }
                case .failed: self.stop(); self.event(.failed)
                default: break
                }
            }
        }
        listener.newConnectionHandler = { [weak self] link in
            MainActor.assumeIsolated {
                guard let self, !self.stopped, self.incoming.count < 6 else { return link.cancel() }
                let id = UUID()
                let operation = Task { [weak self] in
                    guard let self else { return link.cancel() }
                    defer { self.incoming[id] = nil }
                    await self.accept(link)
                }
                self.incoming[id] = (link, operation)
            }
        }
        listener.start(queue: .main)
    }

    /// Independent challenges keep an in-progress transfer from taking over a viewer or its input.
    private func accept(_ link: NWConnection) async {
        guard !stopped, !Task.isCancelled else { return link.cancel() }
        let channel = PCStream(link)
        // A challenge opened before an invitation or left over from an old one cannot claim it.
        let invited = companion
        link.stateUpdateHandler = { [weak self, weak link] state in
            MainActor.assumeIsolated {
                guard let self, let link else { return }
                switch state {
                case .failed, .cancelled:
                    if self.primary.active === link { self.primary.close() }
                    else if self.companion?.active === link { self.companion?.close() }
                default: break
                }
            }
        }
        link.start(queue: .main)
        var handedOff = false
        defer { if !handedOff { link.cancel() } }
        do {
            let nonce = SymmetricKey(size: .bits256).withUnsafeBytes { Data($0) }.base64EncodedString()
                .replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
                .replacingOccurrences(of: "=", with: "")
            try await channel.send(OfficeWire.message(["type": "hello", "host": host, "nonce": nonce]), timeout: 10)
            let data = try await channel.json(timeout: 10)
            let fields = try JSONDecoder().decode([String: String].self, from: data)
            guard Set(fields.keys) == ["type", "key", "signature", "codec", "name"] else {
                throw OfficeWire.Failure.invalidIdentity
            }
            let proof = try JSONDecoder().decode(PCProof.self, from: data)
            _ = try proof.verify(host: host, nonce: nonce)
            guard !stopped, !Task.isCancelled else { return }
            if proof.codec == .pair {
                let id = UUID()
                let check = try proof.checkCode()
                if primary.active == nil, allowed == nil || allowed == proof.key {
                    primary.begin(link, review: (id, proof.key))
                    event(.review(id, proof.name, check))
                } else if let companion, invited === companion, companion.active == nil,
                          controllerKey == nil, proof.key != allowed, companionSize() != nil {
                    companion.begin(link, review: (id, proof.key))
                    event(.companion(.review(id, proof.name, check)))
                } else {
                    return try await channel.message(["type": "denied"])
                }
            } else if proof.key == controllerKey, let companion, invited === companion {
                guard proof.codec == .desktop else { throw TransferError.permission }
                guard companionSize() != nil else { return try await channel.message(["type": "error", "code": -6]) }
                guard companion.active == nil else { return try await channel.message(["type": "error", "code": -3]) }
                companion.begin(link)
            } else {
                guard proof.key == allowed else { throw TransferError.permission }
                if proof.codec == .clipboard {
                    return try await channel.message(["type": "error", "code": -8])
                }
                if proof.codec == .files, let shared {
                    fileSessions += 1
                    event(.fileSessions(fileSessions))
                    defer {
                        fileSessions -= 1
                        if !stopped { event(.fileSessions(fileSessions)) }
                    }
                    do { try await channel.serveFiles(shared) }
                    catch TransferError.checksum {
                        try? await channel.message(["type": "error", "code": -7, "message": "checksum"])
                    }
                    catch { try? await channel.message(["type": "error", "code": -7]) }
                    return
                }
                guard proof.codec == .desktop, allowDisplay || controllerSize != nil else {
                    throw TransferError.permission
                }
                guard primary.active == nil else { return try await channel.message(["type": "error", "code": -3]) }
                primary.begin(link)
            }
            handedOff = true
        } catch {
            try? await channel.message(["type": "error", "code": -2])
        }
    }

    public func decide(_ id: UUID, allow: Bool) {
        if let pending = primary.review, pending.0 == id {
            if allow { allowed = pending.1 }
            primary.answer(allow)
            if allow { event(.authorized) }
        } else if let companion, let pending = companion.review, pending.0 == id {
            let permit = allow && pending.1 != allowed && companionSize() != nil
            if permit {
                controllerKey = pending.1
                cancelInvitation()
            }
            companion.answer(permit)
            if permit { event(.companion(.approved)) }
        }
    }

    // Check current input permission and display identity, then use the same pixel coordinates
    // as the visible desktop. The standalone controller's logical size can differ on Retina.
    private func companionSize() -> (Int, Int)? {
        guard !stopped, allowInput, controllerSize?() != nil else { return nil }
        if let inviteDeadline, .now >= inviteDeadline { return nil }
        return primary.displayedSize
    }

    public func inviteController() {
        inviteController(until: .now + .seconds(90))
    }

    func inviteController(until deadline: ContinuousClock.Instant) {
        guard companion == nil, companionSize() != nil, deadline > .now else { return }
        inviteDeadline = deadline
        companion = MacPeer(
            allowDisplay: false, allowInput: true, files: false,
            controllerSize: { [weak self] in self?.companionSize() },
            capture: { throw CancellationError() },
            input: { [weak self] in self?.route($0, from: .companion) },
            event: { [weak self] in self?.companionEvent($0) })
        invitation = Task { [weak self] in
            do { try await Task.sleep(until: deadline, clock: .continuous) } catch { return }
            guard !Task.isCancelled else { return }
            self?.revokeController()
        }
        event(.companion(.waiting))
    }

    private func cancelInvitation() {
        invitation?.cancel()
        invitation = nil
        inviteDeadline = nil
    }

    public func revokeController() {
        guard let peer = companion else { return }
        companion = nil
        controllerKey = nil
        cancelInvitation()
        peer.close()
        event(.companion(.closed))
    }

    private func primaryEvent(_ update: MacHostEvent) {
        if case .resizing(true) = update {
            for up in ownership.release() { input(up) }
            // The display ACK cannot order input still in flight on a separate TCP link.
            // Keep its approved key but require a fresh channel with the new dimensions.
            if controllerKey != nil { companion?.endForResize() }
            else { revokeController() }
        }
        event(update)
    }

    private func companionEvent(_ update: MacHostEvent) {
        guard companion != nil else { return }
        switch update {
        case .controlling: event(.companion(.connected))
        case .disconnected:
            if controllerKey != nil, controllerSize?() != nil { event(.companion(.approved)) }
            else { revokeController() }
        default: break
        }
    }

    private func route(_ value: PCInput?, from owner: MacInputOwnership.Owner) {
        if let value {
            if let accepted = ownership.accept(value, from: owner) {
                primary.noteInput(accepted)
                input(accepted)
            }
        } else if owner == .primary {
            revokeController()
            ownership = MacInputOwnership()
            input(nil)
        } else {
            for up in ownership.release(.companion) { input(up) }
        }
    }

    public func stop() {
        stopped = true
        allowed = nil
        listener.cancel()
        for value in incoming.values {
            value.operation.cancel()
            value.link.cancel()
        }
        revokeController()
        primary.close()
    }
}

/// Each peer owns its own transport, watchdog, rate limit and protocol state. It cannot
/// grant permissions or route file channels. Only the primary receives a capture closure.
@MainActor
private final class MacPeer {
    private let allowDisplay, allowInput, files: Bool
    private let controllerSize: MacReceiver.ControllerSize?
    private let readCursor: MacReceiver.ReadCursor?
    private let capture: MacReceiver.Capture
    private let input: MacReceiver.Input
    private let event: (MacHostEvent) -> Void
    private(set) var active: NWConnection?
    private var pending: (UUID, String)?
    private enum Stage { case review, config, stream, controller, closing }
    private var stage = Stage.closing
    private var watchdog: Task<Void, Never>?
    private var work: Task<Void, Never>?
    private var frames = MacFrameWindow()
    private var encoder = MacFrameEncoder()
    private var strategy = PCStrategy.office
    private var metrics = MacHostMetrics(start: 0)
    private var rateKbps = 4096
    private var lastInput: TimeInterval?
    private var geometry: (Int, Int)?
    private enum Resize: Equatable { case idle, resampling, awaiting(UInt32) }
    private var resize = Resize.idle
    private var awaitingControllerPong = false
    private var windowStart: TimeInterval = 0
    private var messageCount = 0

    init(allowDisplay: Bool, allowInput: Bool, files: Bool, controllerSize: MacReceiver.ControllerSize?,
         readCursor: MacReceiver.ReadCursor? = nil,
         capture: @escaping MacReceiver.Capture, input: @escaping MacReceiver.Input,
         event: @escaping (MacHostEvent) -> Void) {
        self.allowDisplay = allowDisplay
        self.allowInput = allowInput
        self.files = files
        self.controllerSize = controllerSize
        self.readCursor = readCursor
        self.capture = capture
        self.input = input
        self.event = event
    }

    var displayedSize: (Int, Int)? {
        stage == .stream && resize == .idle && metrics.firstAckMS != nil ? geometry : nil
    }

    var review: (UUID, String)? { stage == .review ? pending : nil }

    func begin(_ link: NWConnection, review: (UUID, String)? = nil) {
        active = link
        pending = review
        stage = review == nil ? .config : .review
        windowStart = ProcessInfo.processInfo.systemUptime
        messageCount = 0
        timeout(review == nil ? 10 : 90)
        read()
    }

    func answer(_ allow: Bool) {
        pending = nil
        send(["type": allow ? "paired" : "denied"], final: true)
    }

    func noteInput(_ input: PCInput) {
        let now = ProcessInfo.processInfo.systemUptime
        lastInput = now
        if stage == .stream, resize == .idle { frames.noteInput(input, at: now) }
    }

    func endForResize() {
        guard stage == .config || stage == .controller else { return }
        send(["type": "error", "code": -6], final: true)
    }

    func close() {
        guard let link = active else { return }
        active = nil
        stage = .closing
        link.cancel()
        work?.cancel()
        work = nil
        watchdog?.cancel()
        pending = nil
        geometry = nil
        resize = .idle
        awaitingControllerPong = false
        lastInput = nil
        frames = MacFrameWindow()
        strategy = .office
        encoder = MacFrameEncoder()
        metrics = MacHostMetrics(start: 0)
        input(nil)
        event(.disconnected)
    }

    private func timeout(_ seconds: TimeInterval) {
        watchdog?.cancel()
        watchdog = Task { [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(max(0, seconds) * 1_000_000_000))
            if !Task.isCancelled { self?.close() }
        }
    }

    private func send(_ fields: [String: Any], final: Bool = false) {
        guard let data = try? OfficeWire.message(fields) else { return close() }
        if final { stage = .closing }
        active?.send(content: data, completion: .contentProcessed { [weak self, weak link = active] error in
            MainActor.assumeIsolated {
                guard let self, let link, self.active === link else { return }
                if final || error != nil { self.close() }
            }
        })
    }

    private func read() {
        guard let link = active, stage != .closing else { return }
        link.receive(minimumIncompleteLength: 5, maximumLength: 5) { [weak self, weak link] data, _, _, _ in
            MainActor.assumeIsolated {
                guard let self, let link, self.active === link, self.stage != .closing else { return }
                guard let data, let header = try? OfficeWire.header(data), header.kind == .json else {
                    return self.close()
                }
                link.receive(minimumIncompleteLength: header.payloadBytes, maximumLength: header.payloadBytes) {
                    [weak self, weak link] body, _, _, _ in
                    MainActor.assumeIsolated {
                        guard let self, let link, self.active === link, self.stage != .closing else { return }
                        guard let body, body.count == header.payloadBytes else { return self.close() }
                        do {
                            try self.handle(body)
                            self.read()
                        } catch {
                            self.send(["type": "error", "code": -1], final: true)
                        }
                    }
                }
            }
        }
    }

    private struct Request: Decodable {
        let type: String
        let sequence: UInt32?
        let x, y, dx, dy, button, vertical, horizontal, code: Int?
        let down, display, adapt, video: Bool?
        let text, role, strategy, display_target, video_scale: String?
        let width, height, rate_kbps: Int?

        func configuration(controller: Bool) throws -> Int {
            guard type == "config", display == !controller, role == (controller ? "controller" : "display"),
                  video != nil, adapt != nil, ["auto", "office", "video"].contains(strategy ?? ""),
                  let rate_kbps, PCDisplayRate(rawValue: rate_kbps) != nil,
                  let width, let height, (1...4096).contains(width), (1...4096).contains(height)
            else { throw MacHostIdentity.Failure.protocolError }
            if controller {
                guard adapt == false, display_target == nil, video_scale == nil else {
                    throw MacHostIdentity.Failure.protocolError
                }
            }
            if let display_target {
                guard display_target == "viewport", adapt == true,
                      min(width, height) >= 600, width * height <= 8_847_360
                else { throw MacHostIdentity.Failure.protocolError }
            }
            return rate_kbps
        }
    }

    private func handle(_ data: Data) throws {
        let invalid = MacHostIdentity.Failure.protocolError
        let now = ProcessInfo.processInfo.systemUptime
        if now - windowStart >= 1 { windowStart = now; messageCount = 0 }
        messageCount += 1
        guard messageCount <= 500 else { throw invalid }
        let r = try JSONDecoder().decode(Request.self, from: data)
        switch stage {
        case .config:
            let controller = r.role == "controller"
            rateKbps = try r.configuration(controller: controller)
            if controller { return startController() }
            guard allowDisplay else { throw invalid }
            let requested = r.video == true ? PCStrategy(rawValue: r.strategy ?? "") ?? .office : .office
            strategy = MacFrameEncoder.strategy(requested, rateKbps: rateKbps)
            encoder = MacFrameEncoder(rateKbps: rateKbps, strategy: strategy)
            frames = MacFrameWindow(rateKbps: rateKbps)
            stage = .stream
            metrics = MacHostMetrics(start: now)
            timeout(15)
            event(.sharing)
            nextFrame()
        case .stream, .controller:
            if r.type == "stop" { return close() }
            if r.type == "pong" {
                if stage == .controller {
                    if awaitingControllerPong {
                        awaitingControllerPong = false
                        timeout(15)
                    }
                } else if frames.idlePong() { timeout(15) }
                return
            }
            if r.type == "video_error", stage == .stream {
                // Both viewers omit the ACK on decode failure. Sample a fresh JPEG even
                // if the desktop has stopped moving, keeping this session on office media.
                guard frames.rejectVideo(at: now) else { return }
                strategy = .office
                encoder = MacFrameEncoder(rateKbps: rateKbps)
                metrics.videoRejected()
                metrics.observe(frames)
                event(.metrics(metrics))
                timeout(15 + frames.remaining(at: now))
                nextFrame()
                return
            }
            // Older viewers re-send config on every quality or display-mode change. The current
            // Mac sender keeps its original size, bitrate and codec, without resetting the canvas.
            if r.type == "config" { _ = try r.configuration(controller: stage == .controller); return }
            if r.type == "ack" {
                guard stage == .stream else { throw invalid }
                guard let sent = try frames.acknowledge(r.sequence, at: now) else { return }
                if case .awaiting(let sequence) = resize, r.sequence == sequence {
                    resize = .idle
                    event(.resizing(false))
                }
                // Never extend another frame's life by accepting a partial or repeated ACK.
                if let deadline = frames.ackDeadline { timeout(deadline - now) }
                else { timeout(15 + frames.remaining(at: now)) }
                metrics.observe(frames)
                if metrics.acknowledge(sent: sent, at: now) { event(.metrics(metrics)) }
                nextFrame()
                return
            }
            guard let (w, h) = geometry else { throw invalid }
            // Drop late old-canvas events before checking their coordinates against the new size.
            guard allowInput, resize == .idle else {
                if ["move_abs", "pointer_button", "pointer_wheel", "move", "wheel", "button", "key", "text"]
                    .contains(r.type) { return }
                throw invalid
            }
            if stage == .controller {
                guard let size = controllerSize?(), size == (w, h) else {
                    return send(["type": "error", "code": -6], final: true)
                }
            }
            switch r.type {
            case "move_abs", "pointer_button", "pointer_wheel":
                guard let x = r.x, let y = r.y, (0..<w).contains(x), (0..<h).contains(y) else { throw invalid }
                if r.type == "pointer_button" {
                    guard let b = r.button, (1...3).contains(b), let down = r.down else { throw invalid }
                    input(.click(x, y, b, down))
                } else {
                    if r.type == "pointer_wheel" {
                        guard let v = r.vertical, let h = r.horizontal, Int16(exactly: v) != nil,
                              Int16(exactly: h) != nil else { throw invalid }
                        input(.scrollAt(x: x, y: y, vertical: v, horizontal: h))
                    } else { input(.move(x, y)) }
                }
            case "move":
                guard let dx = r.dx, let dy = r.dy, Int16(exactly: dx) != nil,
                      Int16(exactly: dy) != nil else { throw invalid }
                input(.relative(dx, dy))
            case "wheel":
                guard let v = r.vertical, let h = r.horizontal, Int16(exactly: v) != nil,
                      Int16(exactly: h) != nil else { throw invalid }
                input(.scroll(v, h))
            case "button":
                guard let b = r.button, (1...3).contains(b), let down = r.down else { throw invalid }
                input(.button(b, down))
            case "key":
                guard let code = r.code, (0...65535).contains(code), let down = r.down else { throw invalid }
                input(.key(code, down))
            case "text":
                guard let text = r.text else { throw invalid }
                _ = try PCInput.text(text).packet(.desktop)
                input(.text(text))
            default: throw invalid
            }
        case .review, .closing: throw invalid
        }
    }

    private var capabilities: [String] {
        var result = [String]()
        if allowInput { result.append("input") }
        if files { result.append("files-v1") }
        if stage == .stream, strategy != .office { result.append("h264") }
        return result
    }

    private func ready(width: Int, height: Int) {
        send(["type": "ready", "width": width, "height": height, "codec": "adaptive-v3",
              "tile": 64, "fps_limit": MacFrameWindow.fpsLimit,
              "platform": "macos", "capabilities": capabilities])
    }

    private func startController() {
        guard let current = active, let controllerSize, let (width, height) = controllerSize(),
              (1...4096).contains(width), (1...4096).contains(height), width * height <= 8_847_360 else {
            return send(["type": "error", "code": -6], final: true)
        }
        stage = .controller
        geometry = (width, height)
        timeout(15)
        ready(width: width, height: height)
        send(["type": "state", "width": width, "height": height, "display": false,
              "adapted": false, "reason": "disabled"])
        // No capture, frame ACKs or media deadlines on the controller channel.
        work = Task { [weak self] in
            while !Task.isCancelled {
                do { try await Task.sleep(nanoseconds: 3_000_000_000) } catch { return }
                guard let self, self.active === current, self.stage == .controller else { return }
                guard let size = controllerSize(), size == (width, height) else {
                    return self.send(["type": "error", "code": -6], final: true)
                }
                self.awaitingControllerPong = true
                self.send(["type": "ping"])
            }
        }
        event(.controlling(width: width, height: height))
    }

    // A write completion or a cumulative ACK can free space. Both converge on a single sampler.
    private func nextFrame() {
        guard let current = active, stage == .stream, work == nil, frames.canSample else { return }
        work = Task { [weak self] in
            guard let self else { return }
            // An ACK may arrive while capture or the encoder is suspended. There must
            // only ever be one sampler, including across a rapid disconnect/reconnect.
            defer { if self.active === current { self.work = nil } }
            do {
                var nextPing = ProcessInfo.processInfo.systemUptime + 3
                while self.active === current, self.stage == .stream, self.frames.canSample {
                    try Task.checkCancellation()
                    let now = ProcessInfo.processInfo.systemUptime
                    let remaining = self.frames.remaining(at: now)
                    if remaining > 0 {
                        if now >= nextPing {
                            self.send(["type": "ping"])
                            nextPing = now + 3
                        }
                        var wait = min(nextPing - now, remaining)
                        if (self.readCursor != nil || self.allowInput), self.displayedSize != nil,
                           let delay = self.frames.cursorDelay(at: now) {
                            if delay == 0 {
                                try await self.sampleFeedback(current, started: now)
                                continue
                            }
                            wait = min(wait, delay)
                        }
                        try await Task.sleep(nanoseconds: UInt64(wait * 1_000_000_000))
                        continue
                    }
                    try await self.sample(current)
                    nextPing = ProcessInfo.processInfo.systemUptime + 3
                }
            } catch {
                if !Task.isCancelled && self.active === current { self.close() }
            }
        }
    }

    private func sampleFeedback(_ current: NWConnection, started: TimeInterval) async throws {
        if let readCursor {
            guard let size = displayedSize, let pointer = readCursor(), size == (pointer.width, pointer.height) else {
                return frames.cursorUnchanged(at: ProcessInfo.processInfo.systemUptime)
            }
            let number = frames.sequence &+ 1
            let packet = try await encoder.encodeCursor(pointer, sequence: number)
            guard !Task.isCancelled, active === current, stage == .stream else { return }
            if let packet {
                let now = ProcessInfo.processInfo.systemUptime
                let report = metrics.record(packet, began: started, captured: started, now: now)
                return try write(packet, to: current, number: number, started: started, now: now,
                                 report: report || metrics.earlyCursorFrames == 1)
            }
        }
        // A moving pointer wins the slot without paying for a new screen capture.
        if allowInput, let limit = frames.beginEdit(at: started) {
            try await sample(current, started: started, editLimit: limit)
        } else { frames.cursorUnchanged(at: ProcessInfo.processInfo.systemUptime) }
    }

    private func sample(_ current: NWConnection, started: TimeInterval = ProcessInfo.processInfo.systemUptime,
                        editLimit: Int? = nil) async throws {
        let picture = try await capture()
        let captured = ProcessInfo.processInfo.systemUptime
        try Task.checkCancellation()
        guard active === current, stage == .stream else { return }
        let w = picture.image.width, h = picture.image.height
        if let geometry, geometry != (w, h), resize == .idle {
            resize = .resampling
            event(.resizing(true))
        }
        if resize == .resampling {
            // Pause input immediately, but pay for the previous picture before sampling the new size.
            guard editLimit == nil else { return }
            // Never send a stale speculative sample. Even if the size reverts while draining,
            // send a full image so there is a definite ACK to reopen the input path.
            guard frames.count == 0 else { return frames.waitForDrain() }
            encoder = MacFrameEncoder(rateKbps: rateKbps, strategy: strategy)
        }
        let number = frames.sequence &+ 1
        let encoded: MacFrameEncoder.Encoded?
        do {
            encoded = try await encoder.encode(picture, sequence: number, at: captured,
                                               lastInput: lastInput, deltaLimit: editLimit ?? frames.deltaLimit,
                                               earlyEdit: editLimit != nil)
        } catch is MacFrameEncoder.NeedsDrain {
            guard !Task.isCancelled, active === current, stage == .stream else { return }
            if editLimit != nil {
                frames.deferLargeEdit()
                return frames.cursorUnchanged(at: ProcessInfo.processInfo.systemUptime)
            }
            frames.waitForDrain()
            return
        }
        guard !Task.isCancelled, active === current, stage == .stream else { return }
        let now = ProcessInfo.processInfo.systemUptime
        if editLimit != nil, encoded == nil { return frames.cursorUnchanged(at: now) }
        let report = metrics.record(encoded, began: started, captured: captured, now: now)
        guard let encoded else {
            if try frames.skipped(start: started, now: now) { send(["type": "ping"]) }
            if report { event(.metrics(metrics)) }
            return
        }

        if geometry == nil {
            ready(width: w, height: h)
        }
        if geometry?.0 != w || geometry?.1 != h {
            geometry = (w, h)
            send(["type": "state", "width": w, "height": h, "display": true,
                  "adapted": false, "reason": "disabled"])
        }
        try write(encoded, to: current, number: number, started: started, now: now,
                  report: report || (encoded.early == .edit && metrics.earlyEditFrames == 1))
    }

    private func write(_ encoded: MacFrameEncoder.Encoded, to current: NWConnection, number: UInt32,
                       started: TimeInterval, now: TimeInterval, report: Bool) throws {
        if encoded.videoFailed { strategy = .office }
        try frames.sent(start: started, now: now, bytes: encoded.wire.count, delta: encoded.isDelta,
                        video: encoded.isVideo, early: encoded.early)
        if resize == .resampling { resize = .awaiting(number) }
        // A full window stops sampling, so publish a new peak even before the next one-second sample.
        let newPeak = frames.count > metrics.peakPendingFrames
        metrics.observe(frames)
        if frames.count == 1 { timeout(15) }
        current.send(content: encoded.wire, completion: .contentProcessed { [weak self, weak current] error in
            MainActor.assumeIsolated {
                guard let self, let current, self.active === current, self.stage == .stream else { return }
                if error != nil { return self.close() }
                if self.frames.written(number) { self.nextFrame() }
            }
        })
        if number % 4 == 0 { send(["type": "ping"]) }
        if report || newPeak { event(.metrics(metrics)) }
    }
}
#endif
