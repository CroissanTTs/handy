import CryptoKit
import Foundation
import Network

public enum PCStrategy: String, CaseIterable {
    case office, auto, video
}

/// Initial display-only media budget, independent of the host's codec policy.
public enum PCDisplayRate: Int, CaseIterable, Sendable {
    case kbps256 = 256, kbps512 = 512, kbps1024 = 1024, kbps2048 = 2048, kbps4096 = 4096
}

/// Optional PC ready hints. The host still checks the signed identity on every channel.
public struct PCFeatures {
    public let macOS, input, files: Bool
    /// Nil when the host predates capability announcements.
    public let canReconfigure: Bool?

    init(platform: String?, capabilities: [String]?) throws {
        guard (capabilities?.count ?? 0) <= 64, capabilities?.allSatisfy({ $0.utf8.count <= 64 }) != false
        else { throw OfficeWire.Failure.invalidConfiguration }
        macOS = platform == "macos"
        input = capabilities?.contains("input") ?? true
        files = capabilities?.contains("files-v1") ?? true
        canReconfigure = capabilities?.contains("reconfigure")
    }
}

public enum PCMode: String, CaseIterable {
    case desktop = "显示与控制", view = "仅显示", control = "仅控制", text = "纯文字输入"
    public var displays: Bool { self == .desktop || self == .view }

    func configuration(_ strategy: PCStrategy = .office, rate: PCDisplayRate = .kbps4096) throws -> Data {
        if displays { return try OfficeWire.displayConfiguration(rateKbps: rate.rawValue, strategy: strategy) }
        return try OfficeWire.message(["type": "config", "width": 1920, "height": 1080,
            "role": "controller", "strategy": "office", "rate_kbps": 4096,
            "display": false, "adapt": false, "video": false])
    }
}

extension OfficeWire {
    static func message(_ fields: [String: Any]) throws -> Data {
        let data = try JSONSerialization.data(withJSONObject: fields)
        guard data.count <= 32768 else { throw Failure.invalidLength }
        var length = UInt32(data.count + 1).bigEndian
        return withUnsafeBytes(of: &length) { Data($0) } + [Kind.json.rawValue] + data
    }
}

public enum PCInput: Equatable {
    case move(Int, Int), click(Int, Int, Int, Bool), button(Int, Bool)
    case scroll(Int, Int), key(Int, Bool), text(String), relative(Int, Int)
    case scrollAt(x: Int, y: Int, vertical: Int, horizontal: Int)

    func packet(_ mode: PCMode) throws -> Data {
        guard mode != .view else { throw OfficeWire.Failure.invalidConfiguration }
        if case let .text(value) = self {
            guard value.utf8.count <= 16384, value.unicodeScalars.allSatisfy({
                $0.value >= 32 && $0.value != 127 || [9, 10, 13].contains($0.value)
            }) else { throw OfficeWire.Failure.invalidLength }
            return try OfficeWire.message(["type": "text", "text": value])
        }
        guard mode != .text else { throw OfficeWire.Failure.invalidConfiguration }
        let fields: [String: Any]
        switch self {
        case let .move(x, y): fields = ["type": "move_abs", "x": x, "y": y]
        case let .relative(x, y): fields = ["type": "move", "dx": x, "dy": y]
        case let .click(x, y, button, down):
            fields = ["type": "pointer_button", "x": x, "y": y, "button": button, "down": down]
        case let .button(button, down): fields = ["type": "button", "button": button, "down": down]
        case let .key(code, down): fields = ["type": "key", "code": code, "down": down]
        case let .scroll(v, h):
            guard Int16(exactly: v) != nil, Int16(exactly: h) != nil else { throw OfficeWire.Failure.invalidConfiguration }
            fields = ["type": "wheel", "vertical": v, "horizontal": h]
        case let .scrollAt(x, y, v, h):
            guard mode == .desktop, (0...4095).contains(x), (0...4095).contains(y),
                  Int16(exactly: v) != nil, Int16(exactly: h) != nil else { throw OfficeWire.Failure.invalidConfiguration }
            fields = ["type": "pointer_wheel", "x": x, "y": y, "vertical": v, "horizontal": h]
        case .text: throw OfficeWire.Failure.invalidConfiguration
        }
        return try OfficeWire.message(fields)
    }
}

public struct PCMetrics {
    /// The request sent in this connection's config, not a measurement or a host guarantee.
    public internal(set) var requestedRate: PCDisplayRate?
    public internal(set) var presentation = PCPresentationStats()
    /// Nil until the first interval after the initial state packet.
    public internal(set) var rates: PCSessionRates?
    public internal(set) var mediaReceived = 0
    public internal(set) var received = 0, sent = 0, frames = 0, firstFrameMS = 0
    public internal(set) var decodeMS = 0, encodeMS = 0, pendingWrites = 0
    public internal(set) var codec = ""
    public internal(set) var hardwareVideo: Bool?
    public internal(set) var videoFallback = false
}

public enum PCEvent {
    case check(String), paired(String), controlsReady, frame(PCFrame), metrics(PCMetrics)
    /// The previous canvas is no longer valid. Wait for a fresh full frame before enabling input.
    case displayPending
    case features(PCFeatures)
    case reconnecting(attempt: Int, limit: Int, reason: String), restored(PCRecoveryReport)
    case closed(String)
}

/// All protocol state and callbacks are serialized. Each connection owns exactly one TLS channel.
public final class PCSession {
    private enum Stage { case opening, hello, approval, ready, state, streaming, closing, ended }
    private let queue = DispatchQueue(label: "handy.pc.session", qos: .userInitiated)
    private let identity: Curve25519.Signing.PrivateKey
    private let mode: PCMode
    private let pair: Bool
    private let event: (PCEvent) -> Void
    private let onEnd: (String, PCEndCause) -> Void
    private let limits: PCStartLimits
    private let progress: (PCStep) -> Void
    private var step: PCStep = .address
    private var firstFrameDeadline: DispatchTime?
    private let strategy: PCStrategy
    private let rate: PCDisplayRate
    private let mediaStream: PCMediaStream
    private var stage = Stage.opening
    private var connection: NWConnection?
    private var fingerprint: String?
    private var deadline: DispatchSourceTimer?
    private var geometry: (Int, Int)?
    private var interactive = false
    private var inputAvailable = false
    private var held = PCHeldInputs()
    private var presentation = PCPresentation()
    private var meter = PCSessionRateMeter()
    private var partialMedia = Data()
    private var repairDeadline: DispatchTime?
    private var metrics = PCMetrics()
    private var started = ProcessInfo.processInfo.systemUptime

    public convenience init(identity: Curve25519.Signing.PrivateKey, mode: PCMode, pair: Bool,
                            strategy: PCStrategy = .office, rate: PCDisplayRate = .kbps4096,
                            event: @escaping (PCEvent) -> Void) {
        self.init(identity: identity, mode: mode, pair: pair, strategy: strategy, rate: rate,
                  onEnd: { reason, _ in event(.closed(reason)) }, event: event)
    }

    init(identity: Curve25519.Signing.PrivateKey, mode: PCMode, pair: Bool, strategy: PCStrategy,
         rate: PCDisplayRate = .kbps4096,
         limits: PCStartLimits = PCStartLimits(), progress: @escaping (PCStep) -> Void = { _ in },
         onEnd: @escaping (String, PCEndCause) -> Void, event: @escaping (PCEvent) -> Void) {
        self.identity = identity
        self.mode = mode
        self.pair = pair
        self.strategy = strategy
        self.rate = rate
        self.mediaStream = PCMediaStream(video: mode.displays && strategy != .office)
        self.event = event
        self.onEnd = onEnd
        self.progress = progress
        self.limits = limits
    }

    private func reached(_ value: PCStep) {
        guard step != value, stage != .ended, stage != .closing else { return }
        step = value
        progress(value)
    }

    private func openingError(_ error: NWError, waiting: Bool) {
        var current = step
        if let path = connection?.currentPath, path.status != .satisfied {
            current = current.pathUpdate(path.status, reason: path.unsatisfiedReason)
        }
        let issue = current.transportIssue(error, waiting: waiting)
        reached(issue.step)
        if let failure = issue.failure {
            finish(failure, issue.step.blocksRetry ? .terminal : .transport(error))
        }
    }

    public func start(host: String, pin: String?, port: UInt16 = OfficeWire.port,
                      preference: PCPathPreference = .system) {
        queue.async {
            guard self.connection == nil, self.stage == .opening else { return }
            guard self.pair || pin != nil else { return self.finish("请先配对") }
            guard port > 0, let endpoint = NWEndpoint.Port(rawValue: port) else { return self.finish("端口无效") }
            let destination: String
            switch PCDestination.parse(host) {
            case .success(let name): destination = name
            case .failure(let error): return self.finish(error.rawValue)
            }
            self.started = ProcessInfo.processInfo.systemUptime
            self.reached(.tcp)
            let link = PCTransport.client(host: destination, port: endpoint, pin: pin, pair: self.pair,
                                          preference: preference, queue: self.queue) { [weak self] result in
                guard let self, self.stage == .opening else { return }
                switch result {
                case .accepted(let fingerprint):
                    self.fingerprint = fingerprint
                    self.reached(.tls)
                case .mismatch:
                    self.reached(.certificateRejected)
                    self.finish("证书指纹已变更，已停止连接")
                case .unavailable:
                    self.reached(.certificateRejected)
                    self.finish("无法读取主机证书，已停止连接")
                }
            }
            self.connection = link
            link.pathUpdateHandler = { [weak self] path in
                guard let self, self.stage == .opening else { return }
                self.reached(self.step.pathUpdate(path.status, reason: path.unsatisfiedReason))
            }
            link.stateUpdateHandler = { [weak self] state in
                guard let self, self.stage != .ended else { return }
                switch state {
                case .ready:
                    guard self.fingerprint != nil else {
                        self.reached(.certificateRejected)
                        return self.finish("未核对 TLS 主机证书，已停止连接")
                    }
                    self.stage = .hello
                    self.reached(.hello)
                    self.receive()
                case .waiting(let error) where self.stage == .opening: self.openingError(error, waiting: true)
                case .failed(let error) where self.stage == .opening: self.openingError(error, waiting: false)
                case .failed(let error): self.finish(self.interrupted, .transport(error))
                case .cancelled: self.finish("连接已取消")
                default: break
                }
            }
            let timer = DispatchSource.makeTimerSource(queue: self.queue)
            timer.setEventHandler { [weak self] in
                guard let self else { return }
                if let repair = self.repairDeadline, repair <= (self.firstFrameDeadline ?? .distantFuture) {
                    self.finish("等待无损恢复超时")
                } else {
                    self.finish(self.step.timeout, self.step.blocksRetry ? .terminal : .network)
                }
            }
            self.deadline = timer
            timer.schedule(deadline: .now() + 10)
            timer.resume()
            link.start(queue: self.queue)
        }
    }

    public func input(_ value: PCInput) {
        queue.async {
            guard self.interactive, self.inputAvailable, self.mode != .view, self.stage == .streaming else { return }
            do {
                let data = try value.packet(self.mode)
                guard self.held.record(value) else { return }
                self.write(data)
            }
            catch { self.finish("输入格式或长度无效") }
        }
    }

    public func releaseInputs() {
        queue.async {
            guard self.stage == .streaming else { return }
            do {
                let data = try self.releases()
                if !data.isEmpty { self.write(data) }
            } catch { self.finish("无法释放按键，已断开") }
        }
    }

    private func releases() throws -> Data {
        var data = Data()
        for input in held.release() { data.append(try input.packet(mode)) }
        return data
    }

    /// Cumulative ACK only after a complete frame has been accepted by the display.
    public func presented(_ sequence: UInt32) {
        let accepted = ProcessInfo.processInfo.systemUptime
        queue.async {
            guard self.stage == .streaming else { return }
            self.startSampling()
            guard self.presentation.accept(sequence, at: accepted) else { return }
            do {
                self.write(try OfficeWire.message(["type": "ack", "sequence": sequence]))
                self.interactive = true
            } catch { self.finish("无法确认画面") }
        }
    }

    private func report() {
        metrics.presentation = presentation.stats
        event(.metrics(metrics))
    }

    // Capture counters before the first event after silence. No regular host status is required.
    private func startSampling() {
        guard stage == .streaming, !meter.active,
              meter.begin(metrics, accepted: presentation.stats.accepted, at: ProcessInfo.processInfo.systemUptime)
        else { return }
        scheduleSample()
    }

    private func scheduleSample() {
        queue.asyncAfter(deadline: .now() + 1) { [weak self] in
            guard let self, self.stage == .streaming else { return }
            if let rates = self.meter.sample(self.metrics, accepted: self.presentation.stats.accepted,
                                             at: ProcessInfo.processInfo.systemUptime) {
                self.metrics.rates = rates
                self.report()
            }
            // Publish a final zero interval, then sleep until there is new traffic.
            if self.meter.active { self.scheduleSample() }
        }
    }

    private func invalidateDisplay() throws {
        interactive = false
        presentation.invalidate()
        let data = try releases()
        if !data.isEmpty { write(data) }
        if metrics.frames > 0 { event(.displayPending) }
    }

    public func stop() {
        queue.async {
            guard self.stage != .closing && self.stage != .ended else { return }
            guard self.stage == .streaming, let link = self.connection,
                  var data = try? self.releases(), let stop = try? OfficeWire.jsonPacket(["type": "stop"]) else {
                return self.finish("已断开")
            }
            data.append(stop)
            self.stage = .closing
            self.interactive = false
            self.deadline?.schedule(deadline: .now() + 1)
            link.send(content: data, completion: .contentProcessed { _ in self.finish("已断开") })
        }
    }

    deinit { connection?.cancel(); deadline?.cancel() }

    private func finish(_ reason: String, _ cause: PCEndCause = .terminal) {
        guard stage != .ended else { return }
        let stopping = stage == .closing
        stage = .ended
        deadline?.cancel()
        connection?.cancel()
        connection = nil
        onEnd(stopping ? "已断开" : reason, stopping ? .terminal : cause)
    }

    private func write(_ data: Data) {
        guard stage != .ended else { return }
        guard metrics.pendingWrites < 128 else { return finish("发送积压，已断开以释放按键") }
        metrics.pendingWrites += 1
        connection?.send(content: data, completion: .contentProcessed { [weak self] error in
            guard let self else { return }
            self.metrics.pendingWrites -= 1
            if let error { self.finish("发送失败", .transport(error)) }
            else {
                self.startSampling()
                self.metrics.sent += data.count
            }
        })
    }

    private var interrupted: String {
        stage == .hello ? "TLS 已建立，连接在收到完整 hello 前中断" : "远端连接中断"
    }

    private func read(_ count: Int, media: Bool = false, then: @escaping (PCSession, Data) throws -> Void) {
        connection?.receive(minimumIncompleteLength: media ? min(8192, count) : count, maximumLength: count) {
            [weak self] data, _, complete, error in
            guard let self, self.stage != .ended, self.stage != .closing else { return }
            guard error == nil, let data, !data.isEmpty, data.count <= count,
                  data.count == count || (media && !complete) else {
                return self.finish(self.interrupted, .transport(error))
            }
            self.startSampling()
            self.metrics.received += data.count
            if media { self.metrics.mediaReceived += data.count }
            // Only a validated media body can be fragmented. Keep the original packet
            // deadline and pass the decoder exactly one complete, bounded payload.
            if data.count < count {
                if self.partialMedia.isEmpty { self.partialMedia.reserveCapacity(count) }
                self.partialMedia.append(data)
                return self.read(count - data.count, media: true, then: then)
            }
            do {
                if self.partialMedia.isEmpty { try then(self, data) }
                else {
                    self.partialMedia.append(data)
                    let payload = self.partialMedia
                    self.partialMedia = Data()
                    try then(self, payload)
                }
            } catch { self.finish("远端数据无效，已断开") }
        }
    }

    private func receive() {
        guard stage != .ended else { return }
        let timeout = stage == .approval ? limits.approval : (stage == .hello ? 10 : 35)
        let cutoff = min(firstFrameDeadline ?? .distantFuture, repairDeadline ?? .distantFuture)
        deadline?.schedule(deadline: min(cutoff, .now() + .seconds(timeout)))
        read(5) { session, prefix in
            let header = try OfficeWire.header(prefix)
            let media = header.kind != .json
            if media { session.metrics.mediaReceived += prefix.count }
            session.read(header.payloadBytes, media: media) { session, data in
                if header.kind == .json { try session.message(data) }
                else { try session.media(header.kind, data) }
                session.receive()
            }
        }
    }

    private struct Control: Decodable {
        let type: String
        let host, nonce, codec, role, platform: String?
        let capabilities: [String]?
        let width, height, tile, code, encode_ms: Int?
        let display: Bool?
    }

    private func message(_ data: Data) throws {
        let value = try JSONDecoder().decode(Control.self, from: data)
        if value.type == "error" {
            return finish([-2: "设备未授权，请重新配对", -3: "远端显示已占用", -4: "对方已撤销授权",
                           -5: "对方连接超时", -6: "对方输入不可用", -7: "远端传输中断"][value.code ?? 0] ?? "远端拒绝请求",
                          .peer(value.code, streaming: stage == .streaming))
        }
        let invalid = OfficeWire.Failure.invalidConfiguration
        func size() throws -> (Int, Int) {
            guard let w = value.width, let h = value.height, (1...4096).contains(w),
                  (1...4096).contains(h), w * h <= 8_847_360 else { throw invalid }
            return (w, h)
        }
        switch (stage, value.type) {
        case (.hello, "hello"):
            guard let fingerprint, value.host == fingerprint else {
                return finish("主机身份与 TLS 证书不一致，已停止连接")
            }
            guard let nonce = value.nonce else { throw OfficeWire.Failure.invalidHello }
            let proof = try PCProof(identity: identity, host: fingerprint, nonce: nonce,
                                    channel: pair ? .pair : .desktop, name: "Handy Apple")
            write(try OfficeWire.jsonPacket(proof))
            if pair {
                stage = .approval
                reached(.approval)
                event(.check(try proof.checkCode()))
            } else {
                stage = .ready
                reached(.authorization)
                write(try mode.configuration(strategy, rate: rate))
                if mode.displays { metrics.requestedRate = rate }
            }
        case (.approval, "denied"): finish("授权被拒绝或已超时")
        case (.approval, "paired"):
            guard let fingerprint else { throw invalid }
            reached(.confirmation)
            event(.paired(fingerprint))
            finish("对方已批准")
        case (.ready, "ready"):
            guard value.codec == "adaptive-v3", value.tile == 64 else { throw invalid }
            _ = try size()
            let features = try PCFeatures(platform: value.platform, capabilities: value.capabilities)
            guard mode.displays || features.input else { return finish("对方只允许查看，请选择显示模式") }
            inputAvailable = features.input
            event(.features(features))
            stage = .state
            firstFrameDeadline = .now() + .seconds(limits.firstFrame)
            reached(mode.displays ? .firstFrame : .controls)
        case (.state, "state"), (.streaming, "state"):
            guard value.display == mode.displays else { throw invalid }
            let updated = try size()
            if mode.displays, let geometry, geometry != updated {
                try invalidateDisplay()
                // A stream of pings or repeated changes must not hide a missing replacement.
                if firstFrameDeadline == nil { firstFrameDeadline = .now() + .seconds(limits.firstFrame) }
            }
            geometry = updated
            stage = .streaming
            startSampling()
            if !mode.displays {
                interactive = true
                firstFrameDeadline = nil
                reached(.ready)
                event(.controlsReady)
                report()
            }
        case (.streaming, "ping"): write(try OfficeWire.pong())
        case (.streaming, "keepalive"): break
        case (.streaming, "status"):
            guard value.role == (mode.displays ? "display" : "controller"),
                  let geometry, try size() == geometry else { throw invalid }
            metrics.encodeMS = value.encode_ms ?? 0
            report()
        case (.streaming, "stop"), (.streaming, "disconnect"): finish("对方已断开")
        default: throw invalid
        }
    }

    private func media(_ kind: OfficeWire.Kind, _ data: Data) throws {
        guard stage == .streaming, mode.displays, let geometry else {
            throw OfficeWire.Failure.invalidConfiguration
        }
        let began = ProcessInfo.processInfo.systemUptime
        let frame: PCFrame
        switch try mediaStream.consume(kind, data, geometry: geometry) {
        case .repair:
            try invalidateDisplay()
            metrics.videoFallback = true
            metrics.hardwareVideo = nil
            repairDeadline = .now() + .seconds(15)
            write(try OfficeWire.jsonPacket(["type": "video_error"]))
            report()
            return
        case .waiting: return
        case .frame(let complete): frame = complete
        }
        repairDeadline = nil
        let previousCodec = metrics.codec
        metrics.hardwareVideo = mediaStream.hardwareVideo
        metrics.codec = kind == .h264 ? "H.264" : (kind == .visual ? "JPEG" : "图块")
        let now = ProcessInfo.processInfo.systemUptime
        metrics.decodeMS = Int((now - began) * 1000)
        metrics.frames += 1
        if metrics.frames == 1 { metrics.firstFrameMS = Int((now - started) * 1000) }
        try presentation.decoded(frame.sequence, at: now)
        firstFrameDeadline = nil
        reached(.ready)
        event(.frame(frame))
        if metrics.frames == 1 || metrics.codec != previousCodec { report() }
    }
}
