import CryptoKit
import Foundation
import Network

public enum PCStrategy: String, CaseIterable, Codable, Sendable {
    case office, auto, video
}

/// Requested display-only media budget, independent of the host's codec policy.
public enum PCDisplayRate: Int, CaseIterable, Sendable {
    case kbps256 = 256, kbps512 = 512, kbps1024 = 1024, kbps2048 = 2048, kbps4096 = 4096
}

/// Explicit desktop-size requests for a Windows host offering both display
/// mode control and viewport matching. Never derived from a window resize.
public enum PCDisplayResolution: String, CaseIterable, Codable, Sendable {
    case original, hd, laptop, tablet, fullHD

    public var pixels: (width: Int, height: Int)? {
        switch self {
        case .original: return nil
        case .hd: return (1280, 720)
        case .laptop: return (1600, 900)
        case .tablet: return (1440, 1080)
        case .fullHD: return (1920, 1080)
        }
    }
}

/// The actual desktop returned in state. A host can select another supported
/// size, preserve a local user's adjustment, or decline a requested change.
public struct PCDisplayResult: Equatable, Sendable {
    public enum Reason: String, Sendable {
        case adapted, unchanged, disabled
        case matched = "exact_mode", nearest = "nearest_mode", rejected = "exact_rejected"
        case noMatch = "no_matching_mode", unavailable = "display_unavailable"
        case failed = "display_failed", local = "user_changed"
    }

    public let width, height: Int
    public let adapted: Bool?
    public let reason: Reason?

    init(width: Int, height: Int, adapted: Bool?, reason: String?) {
        self.width = width
        self.height = height
        self.adapted = adapted
        self.reason = reason.flatMap(Reason.init(rawValue:))
    }
}

/// Optional PC ready hints. The host still checks the signed identity on every channel.
public struct PCFeatures {
    struct UnsupportedLogin: Error {}

    public let macOS, input, files: Bool
    /// Mac desktops can change to a protected source with identical dimensions.
    /// The current protocol cannot authorize an app-owned still for that source.
    public let allowsDesktopPreview: Bool
    public let legacyMacKeyboard: Bool
    public let regionalMacKeyboard: Bool
    /// A v4 display may be view-only and therefore have no input TLS stream.
    public let splitDesktop: Bool
    /// True only on a display that negotiated dictionary tiles and sent dict-v1.
    public let dictionaryTiles: Bool
    /// True only after the session has bound its separately authenticated input channel.
    public let splitInput: Bool
    public let fileBrowser: Bool
    public let clipboard, styledClipboard: Bool
    public let clipboardSync: Bool
    public let microphone: Bool
    let inputClipboard: Bool
    let clipboardRead: PCClipboardRead?
    public var canReadClipboardText: Bool { clipboardRead != nil }
    /// Nil when the host predates capability announcements.
    public let canReconfigure: Bool?
    public let canChangeStrategy: Bool
    public let canChangeResolution: Bool
    public let canPauseDisplay: Bool
    let displayPhase: Bool
    public let hostKind: PCDeviceKind?
    public let negotiatedDeviceHints: Bool

    init(platform: String?, capabilities: [String]?, splitMode: PCMode? = nil,
         dictionary: Bool = false, deviceKind: PCDeviceKind? = nil, hints: Bool = false,
         selectedMode: PCMode? = nil) throws {
        if let selectedMode {
            guard platform == "windows", selectedMode.displays, splitMode == nil || splitMode == selectedMode
            else { throw OfficeWire.Failure.invalidConfiguration }
        }
        guard !dictionary || splitMode != nil, (capabilities?.count ?? 0) <= 64, capabilities?.allSatisfy({ $0.utf8.count <= 64 }) != false
        else { throw OfficeWire.Failure.invalidConfiguration }
        // A login screen requires a restricted client: no text entry, clipboard,
        // files or retained pictures. Stop before ready ACK or input binding.
        guard capabilities?.contains("login-v1") != true else { throw UnsupportedLogin() }
        macOS = platform == "macos"
        allowsDesktopPreview = platform == "windows"
        canPauseDisplay = (macOS || platform == "windows") && capabilities?.contains(PCDisplayPause.capability) == true
        hostKind = PCDeviceKind.host(platform: platform, hint: deviceKind)
        negotiatedDeviceHints = hints
        splitDesktop = splitMode != nil
        dictionaryTiles = dictionary
        if let splitMode {
            guard splitMode.displays, platform == "windows" || platform == "macos" else {
                throw OfficeWire.Failure.invalidConfiguration
            }
            splitInput = splitMode == .desktop && capabilities?.contains("input") == true &&
                capabilities?.contains("input-v1") == true
            input = splitInput
        } else {
            splitInput = false
            input = selectedMode != .view && (capabilities?.contains("input") ?? (selectedMode == nil))
        }
        legacyMacKeyboard = input && macOS && capabilities?.contains(PCKeys.fullCapability) != true
        regionalMacKeyboard = input && macOS && !legacyMacKeyboard &&
            capabilities?.contains(PCKeys.regionalCapability) == true
        clipboard = selectedMode == nil && input && capabilities?.contains("clipboard-v1") == true
        // Both desktop hosts can offer short writes. Clipboard reads remain separately negotiated.
        inputClipboard = clipboard && splitInput && capabilities?.contains(PCInputClipboard.capability) == true
        styledClipboard = clipboard && capabilities?.contains("clipboard-runs-v1") == true
        if clipboard && macOS {
            clipboardRead = .mac
        } else if clipboard && platform == "windows" && capabilities?.contains("clipboard-text-read-v1") == true {
            clipboardRead = .windows
        } else {
            clipboardRead = nil
        }
        clipboardSync = splitInput && clipboard && clipboardRead != nil &&
            capabilities?.contains(PCChannel.clipboardSync.rawValue) == true
        microphone = splitInput && selectedMode == nil && capabilities?.contains(PCChannel.microphone.rawValue) == true
        fileBrowser = selectedMode != .view && capabilities?.contains("files-v2") == true
        files = fileBrowser || (selectedMode == nil && (capabilities?.contains("files-v1") ?? !splitDesktop))
        canReconfigure = capabilities?.contains("reconfigure")
        canChangeStrategy = canReconfigure == true && capabilities?.contains("h264") == true
        canChangeResolution = selectedMode == nil && input && platform == "windows" && canReconfigure == true &&
            capabilities?.contains("display-mode") == true && capabilities?.contains("viewport") == true
        displayPhase = dictionary && capabilities?.contains("h264") == true &&
            capabilities?.contains(OfficeWire.displayPhaseCapability) == true
    }
}

public enum PCMode: String, CaseIterable {
    case desktop = "显示与控制", view = "仅显示", control = "仅控制", text = "纯文字输入"
    public var displays: Bool { self == .desktop || self == .view }

    func offersSplit(enabled: Bool, pair: Bool) -> Bool { enabled && !pair && displays }

    func configuration(_ strategy: PCStrategy = .office, rate: PCDisplayRate = .kbps4096,
                       split: Bool = false, dictionary: Bool = false, deviceKind: PCDeviceKind? = nil,
                       resolution: PCDisplayResolution = .original) throws -> Data {
        guard resolution == .original || self == .desktop else { throw OfficeWire.Failure.invalidConfiguration }
        guard !dictionary || (split && displays) else { throw OfficeWire.Failure.invalidConfiguration }
        if displays {
            return try OfficeWire.displayConfiguration(rateKbps: rate.rawValue, strategy: strategy,
                                                       input: split ? self == .desktop : nil, dictionary: dictionary,
                                                       deviceKind: deviceKind, resolution: resolution)
        }
        guard !split else { throw OfficeWire.Failure.invalidConfiguration }
        var values: [String: Any] = ["type": "config", "width": 1920, "height": 1080,
            "role": "controller", "strategy": "office", "rate_kbps": 4096,
            "display": false, "adapt": false, "video": false]
        if let deviceKind { values["device_kind"] = deviceKind.rawValue }
        return try OfficeWire.message(values)
    }
}

extension OfficeWire {
    static let displayPhaseCapability = "display-phase-v1"
    static let refreshRange = 0...16_666

    static func displayAck(_ sequence: UInt32, refreshUS: Int?) throws -> Data {
        // This hot path contains only unsigned decimal numbers. Keep text and
        // extensible messages on the regular JSON encoders.
        let body: String
        if let refreshUS, refreshRange.contains(refreshUS) {
            body = #"{"type":"ack","sequence":\#(sequence),"refresh_us":\#(refreshUS)}"#
        } else {
            body = #"{"type":"ack","sequence":\#(sequence)}"#
        }
        return try framedJSON(Data(body.utf8))
    }

    static func message(_ fields: [String: Any]) throws -> Data {
        try framedJSON(JSONSerialization.data(withJSONObject: fields))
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

/// The most recent optional display status, separate from received media and local rendering.
public struct PCHostVideoStatus: Equatable, Sendable {
    public enum Codec: String, Sendable { case jpeg, png, h264 }
    public enum Reason: String, Sendable {
        case office, auto, video, waiting, reset, configured
        case still = "static"
        case firstFrame = "first_frame"
        case motionCost = "motion_cost"
        case sparseMotion = "sparse_motion"
        case encodeFailed = "video_encode_failed"
        case decodeFailed = "video_decode_failed"
        case videoUnavailable = "video_unavailable"
        case videoDisabled = "video_disabled"
        case videoPriority = "video_priority"
        case pointerBusy = "pointer_busy"
        case budgetLimited = "budget_limited"
    }

    public let codec: Codec?
    public let reason: Reason?
    public let fps: Int?

    init?(codec: String?, reason: String?, fps: Int?) {
        self.codec = codec.flatMap(Codec.init(rawValue:))
        self.reason = reason.flatMap(Reason.init(rawValue:))
        self.fps = fps.flatMap { (0...60).contains($0) ? $0 : nil }
        if self.codec == nil && self.reason == nil && self.fps == nil { return nil }
    }
}

public struct PCMetrics {
    public internal(set) var hostVideo: PCHostVideoStatus?
    /// The request sent in this connection's config, not a measurement or a host guarantee.
    public internal(set) var requestedRate: PCDisplayRate?
    /// Last supported setting explicitly reported in status. Never inferred from incoming bytes.
    public internal(set) var reportedRate: PCDisplayRate?
    public internal(set) var requestedStrategy: PCStrategy?
    public internal(set) var reportedStrategy: PCStrategy?
    public internal(set) var requestedResolution: PCDisplayResolution = .original
    public internal(set) var reportedResolution: PCDisplayResult?
    public internal(set) var presentation = PCPresentationStats()
    public internal(set) var transport = PCTransportTiming()
    /// Time between submission and UI acceptance of a subsequent pixel update.
    public internal(set) var feedback = PCInputFeedback()
    /// Nil until the first interval after the initial state packet.
    public internal(set) var rates: PCSessionRates?
    public internal(set) var mediaReceived = 0
    public internal(set) var received = 0, sent = 0, frames = 0, firstFrameMS = 0
    public internal(set) var decodeMS = 0, pendingWrites = 0
    public internal(set) var reportedEncodeMS: Int?
    /// Retain the legacy numeric accessor for previous callers.
    public var encodeMS: Int { reportedEncodeMS ?? 0 }
    public internal(set) var codec = ""
    public internal(set) var hardwareVideo: Bool?
    public internal(set) var videoFallback = false
}

public enum PCEvent {
    case check(String), paired(String), temporaryPair(String), controlsReady, frame(PCFrame), metrics(PCMetrics)
    /// The previous canvas is no longer valid. Wait for a fresh full frame before enabling input.
    case displayPending
    /// A fresh picture is visible before Windows accepts split input.
    case waitingForInput(Bool)
    case features(PCFeatures)
    case reconnecting(attempt: Int, limit: Int, reason: String), restored(PCRecoveryReport)
    case closed(String)
}

/// All protocol state and callbacks are serialized. Each attempt owns its desktop and optional
/// input TLS streams. A stream, certificate check or signed challenge never crosses attempts.
public final class PCSession {
    private enum Stage { case opening, hello, approval, ready, binding, state, streaming, closing, ended }
    private enum Lane { case desktop, input }
    private let queue = DispatchQueue(label: "handy.pc.session", qos: .userInitiated)
    var names: DeviceNameClient?
    var clipboardDidBind: ((String?) -> Void)?
    var microphoneDidBind: ((String?) -> Void)?
    private var hasMacSideChannels = false
    private var sideChannelsNeedFence = false
    private var firstAckSent = false
    private let identity: Curve25519.Signing.PrivateKey
    private let mode: PCMode
    private let pair: Bool
    private let visit: PCVisit
    private let offerSplit: Bool
    private let deviceKind: PCDeviceKind?
    private var hints = false
    private let event: (PCEvent) -> Void
    private let onEnd: (String, PCEndCause) -> Void
    private let limits: PCStartLimits
    private let progress: (PCStep) -> Void
    private let certificateChanged: (PCFingerprintChange) -> Void
    private var step: PCStep = .address
    private var firstFrameDeadline: DispatchTime?
    private let strategy: PCStrategy
    private let rate: PCDisplayRate
    private var mediaStream: PCMediaStream
    private var stage = Stage.opening
    private var inBackground = false
    private var parkedRead = false
    private var supportsDisplayPause = false
    private var displayPause = PCDisplayPause()
    private var inputResume = PCInputResume()
    private var fenceDeadline: DispatchTime?
    private var pauseDeadline: DispatchTime?
    private var requireBase = false
    private var connection: NWConnection?
    private var split = false
    private var inputTarget: (host: String, port: NWEndpoint.Port, preference: PCPathPreference)?
    private var desktopNonce: String?
    private var inputConnection: NWConnection?
    private var inputVerified = false
    private var inputDeadline: DispatchSourceTimer?
    private let inputWrites = DispatchGroup()
    private var fingerprint: String?
    private var deadline: DispatchSourceTimer?
    private var memoryPressure: DispatchSourceMemoryPressure?
    private var geometry: (Int, Int)?
    private var interactive = false
    private var inputAvailable = false
    private var inputClipboard = false
    private var clipboardWrite: (id: UUID, receipt: CheckedContinuation<Void, Error>)?
    private var legacyMacKeyboard = false
    private var supportsRateChanges = false
    private var supportsStrategyChanges = false
    private var supportsResolutionChanges = false
    private var reportsDisplayPhase = false
    private var held = PCHeldInputs()
    private var presentation = PCPresentation()
    private var videoDeadline: TimeInterval?
    private var videoDelivery: DispatchWorkItem?
    private var deferredDecode: TimeInterval = 0
    private var meter = PCSessionRateMeter()
    private let primaryTiming = PCTransportMeter()
    private let inputTiming = PCTransportMeter()
    private var firstMediaHeader: TimeInterval?
    private var partialMedia = Data()
    private var repairDeadline: DispatchTime?
    private var metrics = PCMetrics()
    private var started = ProcessInfo.processInfo.systemUptime

    public convenience init(identity: Curve25519.Signing.PrivateKey, mode: PCMode, pair: Bool,
                            strategy: PCStrategy = .office, rate: PCDisplayRate = .kbps4096, split: Bool = true,
                            deviceKind: PCDeviceKind? = nil, event: @escaping (PCEvent) -> Void) {
        self.init(identity: identity, mode: mode, pair: pair, strategy: strategy, rate: rate, split: split,
                  deviceKind: deviceKind, onEnd: { reason, _ in event(.closed(reason)) }, event: event)
    }

    init(identity: Curve25519.Signing.PrivateKey, mode: PCMode, pair: Bool, visit: PCVisit = .regular, strategy: PCStrategy,
         rate: PCDisplayRate = .kbps4096, split: Bool = true,
         deviceKind: PCDeviceKind? = nil, limits: PCStartLimits = PCStartLimits(), progress: @escaping (PCStep) -> Void = { _ in },
         certificateChanged: @escaping (PCFingerprintChange) -> Void = { _ in },
         onEnd: @escaping (String, PCEndCause) -> Void, event: @escaping (PCEvent) -> Void) {
        self.identity = identity
        self.mode = mode
        self.pair = pair
        // Keep the signed guest label on the desktop and its auxiliary lane too.
        self.visit = visit
        self.offerSplit = mode.offersSplit(enabled: split, pair: pair)
        self.deviceKind = pair || visit != .regular ? nil : deviceKind
        self.strategy = strategy
        self.rate = rate
        self.mediaStream = PCMediaStream(video: mode.displays && strategy != .office)
        self.event = event
        self.onEnd = onEnd
        self.certificateChanged = certificateChanged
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
            if self.visit == .selected, self.pair || !self.mode.displays {
                return self.finish("指定身份只能用于本次远程桌面")
            }
            guard self.pair || pin != nil else { return self.finish("请先配对") }
            guard port > 0, let endpoint = NWEndpoint.Port(rawValue: port) else { return self.finish("端口无效") }
            let destination: String
            switch PCDestination.parse(host) {
            case .success(let name): destination = name
            case .failure(let error): return self.finish(error.rawValue)
            }
            self.started = ProcessInfo.processInfo.systemUptime
            self.reached(.tcp)
            if self.offerSplit { self.inputTarget = (destination, endpoint, preference) }
            let link = PCTransport.client(host: destination, port: endpoint, pin: pin, pair: self.pair,
                                          split: self.offerSplit, offerDictionary: self.offerSplit,
                                          offerHints: self.deviceKind != nil,
                                          preference: preference, queue: self.queue) { [weak self] result in
                guard let self, self.stage == .opening else { return }
                switch result {
                case .accepted(let fingerprint):
                    self.fingerprint = fingerprint
                    self.reached(.tls)
                case .mismatch(let change):
                    self.reached(.certificateRejected)
                    self.certificateChanged(change)
                    self.finish(change.description)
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
                    guard self.stage == .opening, self.fingerprint != nil, let primary = self.connection else {
                        self.reached(.certificateRejected)
                        return self.finish("未核对 TLS 主机证书，已停止连接")
                    }
                    let dictionary = self.offerSplit && PCTransport.usesDictionary(primary)
                    self.split = self.offerSplit && (dictionary || PCTransport.isPrimarySplit(primary))
                    self.hints = self.deviceKind != nil && PCTransport.usesHints(primary)
                    if dictionary {
                        self.mediaStream = PCMediaStream(video: self.strategy != .office, dictionary: true,
                                                         regions: PCTransport.usesRegions(primary))
                    }
                    self.stage = .hello
                    self.reached(.hello)
                    self.receive()
                case .waiting(let error) where self.stage == .opening: self.openingError(error, waiting: true)
                case .failed(let error) where self.stage == .opening: self.openingError(error, waiting: false)
                case .failed(let error): self.finish(self.interrupted, self.stage == .binding ? .terminal : .transport(error))
                case .cancelled: self.finish("连接已取消")
                default: break
                }
            }
            let timer = DispatchSource.makeTimerSource(queue: self.queue)
            timer.setEventHandler { [weak self] in
                guard let self else { return }
                if self.stage == .binding {
                    self.finish("独立输入通道验证超时，已停止连接")
                } else if let repair = self.repairDeadline, repair <= (self.firstFrameDeadline ?? .distantFuture) {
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

    /// One write at a time on this exact input stream. The receipt is
    /// scoped to this session and cannot migrate through a reconnect.
    func writeClipboard(_ packet: Data, id: UUID, receipt: CheckedContinuation<Void, Error>) {
        queue.async {
            guard self.inputClipboard, self.clipboardWrite == nil, self.inputConnection != nil,
                  self.stage == .streaming, self.interactive, !self.inBackground,
                  !self.displayPause.blocksMedia, !self.inputResume.waiting else {
                return receipt.resume(throwing: PCClipboardError.denied)
            }
            self.clipboardWrite = (id, receipt)
            self.write(packet, lane: .input)
            self.queue.asyncAfter(deadline: .now() + 4) { [weak self] in
                self?.completeClipboard(id: id)
            }
        }
    }

    func cancelClipboardWrite(id: UUID) {
        queue.async { self.completeClipboard(id: id) }
    }

    private func completeClipboard(id: UUID? = nil, result: Result<Void, PCClipboardError> = .failure(.unconfirmed)) {
        guard let pending = clipboardWrite, id == nil || pending.id == id else { return }
        clipboardWrite = nil
        pending.receipt.resume(with: result.mapError { $0 as Error })
    }

    public func input(_ value: PCInput) {
        let submitted = ProcessInfo.processInfo.systemUptime
        queue.async {
            guard !self.inBackground, !self.displayPause.blocksMedia, !self.inputResume.waiting,
                  self.interactive, self.inputAvailable, self.mode != .view, self.stage == .streaming else { return }
            do {
                let data: Data
                if self.legacyMacKeyboard, case .key = value {
                    let events = self.held.legacyMacEvents(for: value)
                    guard !events.isEmpty else { return }
                    var batch = Data()
                    for event in events {
                        let packet = try event.packet(self.mode)
                        if self.held.record(event) { batch.append(packet) }
                    }
                    guard !batch.isEmpty else { return }
                    data = batch
                } else {
                    data = try value.packet(self.mode)
                    guard self.held.record(value) else { return }
                }
                if self.mode.displays { self.metrics.feedback.note(value, at: submitted) }
                self.write(data, lane: self.inputLane)
            }
            catch { self.finish("输入格式或长度无效") }
        }
    }

    /// Reuse the display stream. Omit the immutable v4 input grant even when
    /// the original request asked for more control than the host approved.
    func requestDisplayRate(_ value: PCDisplayRate, strategy choice: PCStrategy? = nil,
                            resolution target: PCDisplayResolution? = nil) {
        queue.async {
            guard self.stage == .streaming, !self.inBackground, !self.displayPause.blocksMedia, self.supportsRateChanges,
                  target == nil || self.supportsResolutionChanges,
                  choice == nil || (self.supportsStrategyChanges && !self.metrics.videoFallback) else { return }
            let strategy = self.metrics.videoFallback ? .office : (choice ?? self.metrics.requestedStrategy ?? self.strategy)
            // A rate or codec change must not reset a Windows desktop that
            // the user explicitly resized earlier in this same connection.
            let resolution = target ?? self.metrics.requestedResolution
            guard value != self.metrics.requestedRate || strategy != self.metrics.requestedStrategy ||
                    resolution != self.metrics.requestedResolution else { return }
            do {
                let config = try self.mode.configuration(strategy, rate: value, resolution: resolution)
                if strategy != .office && self.supportsStrategyChanges {
                    self.mediaStream.allowRequestedVideo()
                }
                self.write(config)
                guard self.stage == .streaming else { return }
                if resolution != self.metrics.requestedResolution {
                    self.metrics.requestedResolution = resolution
                    self.metrics.reportedResolution = nil
                }
                self.metrics.requestedRate = value
                self.metrics.reportedRate = nil
                self.metrics.requestedStrategy = strategy
                self.metrics.reportedStrategy = nil
                self.metrics.hostVideo = nil
                self.report()
            } catch { self.finish("画面流量设置无效") }
        }
    }

    public func releaseInputs() {
        queue.async {
            self.completeClipboard()
            guard self.stage == .streaming else { return }
            do {
                self.metrics.feedback.discardPending()
                let data = try self.releases()
                if !data.isEmpty { self.write(data, lane: self.inputLane) }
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
        presented(sequence, refreshUS: nil)
    }

    func presented(_ sequence: UInt32, refreshUS: Int?, convertAt: TimeInterval? = nil) {
        let accepted = ProcessInfo.processInfo.systemUptime
        queue.async {
            guard self.stage == .streaming else { return }
            self.startSampling()
            guard !self.displayPause.blocksMedia, self.presentation.accept(sequence, at: accepted) else { return }
            self.videoDeadline = convertAt
            let publish = self.metrics.feedback.acknowledge(sequence, at: accepted)
            do {
                self.write(try OfficeWire.displayAck(sequence, refreshUS: self.reportsDisplayPhase ? refreshUS : nil),
                           firstAck: !self.firstAckSent && (self.names != nil || self.clipboardDidBind != nil ||
                                                           self.microphoneDidBind != nil))
                self.firstAckSent = true
                if self.inputResume.presented() {
                    let limit = DispatchTime.now() + .seconds(15)
                    self.fenceDeadline = limit
                    self.inputDeadline?.schedule(deadline: limit)
                }
                self.interactive = true
                if publish { self.report() }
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
              meter.begin(metrics, accepted: presentation.stats.accepted, cursorOnly: presentation.stats.cursorOnly,
                          at: ProcessInfo.processInfo.systemUptime)
        else { return }
        primaryTiming.begin(connection)
        inputTiming.begin(inputConnection)
        scheduleSample()
    }

    private func updateTransport() {
        // Publish on the next existing metrics event. Async path reports must
        // not replay a rate interval or keep a stopped connection alive.
        let interval = metrics.transport.begin(split: inputConnection != nil)
        primaryTiming.collect(connection, queue: queue) { [weak self] sample in
            guard let self, self.stage == .streaming else { return }
            self.metrics.transport.add(sample, input: false, interval: interval)
        }
        inputTiming.collect(inputConnection, queue: queue) { [weak self] sample in
            guard let self, self.stage == .streaming else { return }
            self.metrics.transport.add(sample, input: true, interval: interval)
        }
    }

    private func scheduleSample() {
        queue.asyncAfter(deadline: .now() + 1) { [weak self] in
            guard let self, self.stage == .streaming else { return }
            if let rates = self.meter.sample(self.metrics, accepted: self.presentation.stats.accepted,
                                             cursorOnly: self.presentation.stats.cursorOnly,
                                             at: ProcessInfo.processInfo.systemUptime) {
                self.metrics.rates = rates
                if rates.isIdle {
                    self.mediaStream.releaseUnusedSurfaces()
                    self.primaryTiming.discard()
                    self.inputTiming.discard()
                    self.metrics.transport.idle()
                } else { self.updateTransport() }
                self.report()
            }
            // Publish a final zero interval, then sleep until there is new traffic.
            if self.meter.active { self.scheduleSample() }
        }
    }

    private func invalidateDisplay() throws {
        completeClipboard()
        interactive = false
        cancelVideoDelivery()
        presentation.invalidate()
        meter.discardVideo()
        metrics.hostVideo = nil
        if metrics.rates?.video != nil {
            metrics.rates?.video = nil
            report()
        }
        firstMediaHeader = nil
        metrics.feedback.discardPending()
        let data = try releases()
        if !data.isEmpty { write(data, lane: inputLane) }
        if metrics.frames > 0 { event(.displayPending) }
    }

    public func stop() {
        names?.close()
        queue.async {
            guard self.stage != .closing && self.stage != .ended else { return }
            guard self.stage == .streaming, let link = self.connection,
                  let releases = try? self.releases(), let stop = try? OfficeWire.jsonPacket(["type": "stop"]) else {
                return self.finish("已断开")
            }
            if self.split && !releases.isEmpty {
                self.write(releases, lane: .input)
                guard self.stage == .streaming else { return }
            }
            self.completeClipboard()
            self.stage = .closing
            self.cancelVideoDelivery()
            self.interactive = false
            self.inputDeadline?.cancel()
            self.deadline?.schedule(deadline: .now() + 1)
            if self.split {
                // Focus loss may already have cleared the held set while its releases are still
                // queued on the other socket. Wait for them without blocking either stream.
                self.inputWrites.notify(queue: self.queue) {
                    guard self.stage == .closing else { return }
                    link.send(content: stop, completion: .contentProcessed { _ in self.finish("已断开") })
                }
            } else {
                link.send(content: releases + stop, completion: .contentProcessed { _ in self.finish("已断开") })
            }
        }
    }

    deinit {
        names?.close()
        memoryPressure?.cancel()
        connection?.cancel()
        inputConnection?.cancel()
        deadline?.cancel()
        inputDeadline?.cancel()
    }

    private func finish(_ reason: String, _ cause: PCEndCause = .terminal) {
        guard stage != .ended else { return }
        let stopping = stage == .closing
        names?.close()
        stage = .ended
        completeClipboard()
        cancelVideoDelivery()
        memoryPressure?.cancel()
        memoryPressure = nil
        mediaStream.discardDisplay()
        partialMedia = Data()
        deadline?.cancel()
        inputDeadline?.cancel()
        inputConnection?.cancel()
        inputConnection = nil
        connection?.cancel()
        connection = nil
        onEnd(stopping ? "已断开" : reason, stopping ? .terminal : cause)
    }

    private var inputLane: Lane { split ? .input : .desktop }

    private func channel(_ lane: Lane) -> NWConnection? {
        lane == .desktop ? connection : inputConnection
    }

    private func write(_ data: Data, lane: Lane = .desktop, firstAck: Bool = false,
                       sideChannelFence: Bool = false) {
        guard stage != .ended, stage != .closing else { return }
        guard let link = channel(lane) else { return finish("连接未就绪，已停止发送") }
        guard metrics.pendingWrites < 128 else { return finish("发送积压，已断开以释放按键") }
        metrics.pendingWrites += 1
        let group = lane == .input ? inputWrites : nil
        group?.enter()
        link.send(content: data, completion: .contentProcessed { [weak self] error in
            defer { group?.leave() }
            guard let self else { return }
            self.metrics.pendingWrites -= 1
            if let error { self.finish("发送失败", self.stage == .binding ? .terminal : .transport(error)) }
            else {
                self.startSampling()
                self.metrics.sent += data.count
                if firstAck, self.stage == .streaming { self.names?.ready() }
                if firstAck || sideChannelFence, self.stage == .streaming, !self.sideChannelsNeedFence {
                    if let parent = self.desktopNonce {
                        self.clipboardDidBind?(parent)
                        self.microphoneDidBind?(parent)
                    }
                }
            }
        })
    }

    private var interrupted: String {
        stage == .hello ? "TLS 已建立，连接在收到完整 hello 前中断" : "远端连接中断"
    }

    private func read(_ count: Int, media: Bool = false, lane: Lane = .desktop,
                      then: @escaping (PCSession, Data) throws -> Void) {
        guard let link = channel(lane) else { return finish("连接未就绪，已停止接收") }
        link.receive(minimumIncompleteLength: media ? min(8192, count) : count, maximumLength: count) {
            [weak self] data, _, complete, error in
            guard let self, self.stage != .ended, self.stage != .closing else { return }
            guard error == nil, let data, !data.isEmpty, data.count <= count,
                  data.count == count || (media && !complete) else {
                return self.finish(self.interrupted, self.stage == .binding ? .terminal : .transport(error))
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
                if !media || self.partialMedia.isEmpty { try then(self, data) }
                else {
                    self.partialMedia.append(data)
                    let payload = self.partialMedia
                    self.partialMedia = Data()
                    try then(self, payload)
                }
            } catch is PCFeatures.UnsupportedLogin {
                self.finish("此版本暂不支持远程登录 Windows。请先在电脑上登录，再连接桌面。", .interruption(.unsupportedLogin))
            } catch { self.finish("远端数据无效，已断开") }
        }
    }

    /// Never interrupt a partial packet. New hosts stop at the source and
    /// retain both heartbeats. Legacy hosts rely on the bounded ACK window.
    func setBackground(_ value: Bool, resuming buffer: PCDisplayBuffer? = nil) {
        queue.async { [weak self] in
            guard let self, self.inBackground != value else { return }
            self.inBackground = value
            if value { self.mediaStream.releaseUnusedSurfaces() }
            else { buffer?.suspend(false) }
            do { try self.updateDisplayPause() }
            catch { return self.finish("无法切换画面状态") }
            if !value && self.parkedRead {
                self.parkedRead = false
                self.receive()
            }
        }
    }

    private func updateDisplayPause(afterInputFence: Bool = false) throws {
        // A second pause can retire a Windows marker already in flight on
        // the other TLS stream. Finish that round trip before the next cycle.
        guard supportsDisplayPause, stage == .streaming,
              let desired = displayPause.request(inBackground, waitingForFence: inputResume.waitingForFence)
        else { return }
        if desired {
            // A second cycle continues the existing input hold. Do not
            // publish a spurious enabled state or two consecutive holds.
            if inputResume.pause(), !afterInputFence { event(.waitingForInput(true)) }
            try invalidateDisplay()
            mediaStream.discardDisplay()
            firstFrameDeadline = nil
            repairDeadline = nil
            requireBase = true
        }
        let limit = DispatchTime.now() + .seconds(15)
        pauseDeadline = limit
        deadline?.schedule(deadline: limit)
        write(try PCDisplayPause.packet(desired))
    }

    private func acceptDisplayPause(_ data: Data) throws {
        guard supportsDisplayPause else { throw OfficeWire.Failure.invalidConfiguration }
        let paused = try PCDisplayPause.value(data, reply: true)
        try displayPause.confirm(paused)
        pauseDeadline = nil
        firstMediaHeader = nil
        if !paused { firstFrameDeadline = .now() + .seconds(limits.firstFrame) }
        try updateDisplayPause()
    }

    private func receive() {
        guard stage != .ended, stage != .closing, stage != .binding else { return }
        if inBackground && !supportsDisplayPause && stage == .streaming && mode.displays {
            // A legacy peer may finish a partial packet after setBackground.
            mediaStream.releaseUnusedSurfaces()
            parkedRead = true
            deadline?.schedule(deadline: .distantFuture)
            return
        }
        let timeout = stage == .approval ? limits.approval : (stage == .hello ? 10 : 35)
        let cutoff = min(firstFrameDeadline ?? .distantFuture, repairDeadline ?? .distantFuture)
        deadline?.schedule(deadline: min(cutoff, pauseDeadline ?? .distantFuture, .now() + .seconds(timeout)))
        read(5) { session, prefix in
            let header = try OfficeWire.header(prefix)
            let media = header.kind != .json
            if media {
                session.metrics.mediaReceived += prefix.count
                // Don't credit a partially received frame to a later click.
                if session.firstMediaHeader == nil { session.firstMediaHeader = ProcessInfo.processInfo.systemUptime }
            }
            session.read(header.payloadBytes, media: media) { session, data in
                if header.kind == .json { try session.message(data) }
                else { try session.media(header.kind, data) }
                session.receive()
            }
        }
    }

    // An unsupported diagnostic is absent. Only optional telemetry is
    // decoded this way. Required role, dimensions and configuration stay strict.
    private struct Diagnostic<Value: Decodable>: Decodable {
        let value: Value?
        init(from decoder: Decoder) throws {
            value = try? decoder.singleValueContainer().decode(Value.self)
        }
    }

    private struct Control: Decodable {
        let type: String
        let host, nonce, codec, role, platform, strategy, fence: String?
        let status_codec, reason, release: Diagnostic<String>?
        let fps: Diagnostic<Int>?
        let adapted: Diagnostic<Bool>?
        let device_kind: PCDeviceHint?
        let capabilities: [String]?
        let width, height, tile, code, encode_ms, rate_kbps: Int?
        let display: Bool?
    }

    private func accept(_ features: PCFeatures) {
        if !features.clipboardSync || mode != .desktop || visit != .regular || pair { clipboardDidBind = nil }
        if !features.microphone || mode != .desktop || visit != .regular || pair { microphoneDidBind = nil }
        hasMacSideChannels = features.macOS && (clipboardDidBind != nil || microphoneDidBind != nil)
        inputAvailable = features.input
        inputClipboard = features.inputClipboard && mode == .desktop && visit == .regular && !pair
        legacyMacKeyboard = features.legacyMacKeyboard
        inputResume = PCInputResume(features)
        supportsRateChanges = mode.displays && !pair && features.canReconfigure == true
        supportsStrategyChanges = supportsRateChanges && features.canChangeStrategy
        supportsResolutionChanges = supportsRateChanges && mode == .desktop && features.canChangeResolution &&
            visit == .regular
        reportsDisplayPhase = features.displayPhase
        supportsDisplayPause = mode.displays && features.canPauseDisplay
        event(.features(features))
        stage = .state
        reached(mode.displays ? .firstFrame : .controls)
    }

    /// Keep the primary paused at ready until both TLS streams have authenticated. No frame,
    /// action button or input is exposed for a partially bound desktop.
    private func bindInput(_ features: PCFeatures) throws {
        guard split, mode == .desktop, let target = inputTarget, let fingerprint, let desktopNonce else {
            throw OfficeWire.Failure.invalidConfiguration
        }
        stage = .binding
        deadline?.schedule(deadline: min(firstFrameDeadline ?? .distantFuture, .now() + 10))
        let side = PCTransport.client(host: target.host, port: target.port, pin: fingerprint, split: true,
                                      preference: target.preference, queue: queue) { [weak self] result in
            guard let self, self.stage == .binding else { return }
            guard result.fingerprint == fingerprint else {
                self.reached(.certificateRejected)
                if case .mismatch(let change) = result { self.certificateChanged(change) }
                return self.finish("独立输入通道证书与主机不一致，已停止连接")
            }
            self.inputVerified = true
        }
        inputConnection = side
        side.stateUpdateHandler = { [weak self] state in
            guard let self, self.stage != .ended, self.stage != .closing else { return }
            switch state {
            case .ready:
                guard self.stage == .binding, self.inputVerified, let side = self.inputConnection,
                      PCTransport.isSplit(side) else { return self.finish("独立输入通道验证失败，已停止连接") }
                self.readInput { session, hello in
                    let nonce = try OfficeWire.validatedHello(hello, fingerprint: fingerprint)
                    guard nonce != desktopNonce else { throw OfficeWire.Failure.invalidHello }
                    let proof = try PCProof(identity: session.identity, host: fingerprint, nonce: nonce,
                                            channel: .splitInput,
                                            visit: session.visit,
                                            session: desktopNonce)
                    session.write(try OfficeWire.jsonPacket(proof), lane: .input)
                    session.readInput { session, data in
                        guard try JSONDecoder().decode([String: String].self, from: data) == ["type": "input_ready"]
                        else { return session.finish("主机未批准独立输入通道，已停止连接") }
                        session.accept(features)
                        session.startInputHeartbeat()
                        session.receive()
                    }
                }
            case .failed(let error):
                self.finish("独立输入通道中断", self.stage == .binding ? .terminal : .transport(error))
            case .cancelled: self.finish("独立输入通道已关闭")
            default: break
            }
        }
        side.start(queue: queue)
    }

    private func readInput(_ then: @escaping (PCSession, Data) throws -> Void) {
        read(5, lane: .input) { session, prefix in
            let header = try OfficeWire.header(prefix)
            guard header.kind == .json else { throw OfficeWire.Failure.invalidHeader }
            session.read(header.payloadBytes, lane: .input, then: then)
        }
    }

    private func startInputHeartbeat() {
        let timer = DispatchSource.makeTimerSource(queue: queue)
        timer.setEventHandler { [weak self] in self?.finish("独立输入通道超时", .network) }
        inputDeadline = timer
        timer.resume()
        receiveInput()
    }

    private func receiveInput() {
        guard stage == .state || stage == .streaming else { return }
        inputDeadline?.schedule(deadline: fenceDeadline ?? (.now() + 35))
        readInput { session, data in
            let message = try JSONDecoder().decode(Control.self, from: data)
            switch message.type {
            case "ping":
                // The same serial queue submits all input. A resize response must follow the
                // last old-canvas command already submitted on this TLS connection.
                let rebind = session.sideChannelsNeedFence && message.fence != nil
                if rebind { session.sideChannelsNeedFence = false }
                session.write(try OfficeWire.inputPong(data), lane: .input, sideChannelFence: rebind)
                // Pong is now ahead of every subsequent input on this lane.
                if message.fence != nil, session.inputResume.fence() {
                    session.fenceDeadline = nil
                    try session.updateDisplayPause(afterInputFence: true)
                    if !session.inputResume.waiting {
                        session.event(.waitingForInput(false))
                    }
                }
            case PCInputClipboard.reply:
                guard session.inputClipboard else { throw OfficeWire.Failure.invalidConfiguration }
                let receipt = try PCInputClipboard.receipt(data)
                session.completeClipboard(id: receipt.id, result: receipt.result)
            case "keepalive": break
            case "stop", "disconnect":
                return session.finish("主机已关闭独立输入通道", .interruption(.remote(message.reason?.value)))
            case "error":
                let changed = message.code == -4 || message.code == -2 || message.code == -6
                return session.finish("主机已关闭独立输入通道", changed ? .interruption(.accessChanged) : .terminal)
            default: throw OfficeWire.Failure.invalidConfiguration
            }
            session.receiveInput()
        }
    }

    private func message(_ data: Data) throws {
        let value = try JSONDecoder().decode(Control.self, from: data)
        if value.type == "error" {
            if value.code == -3, stage == .ready {
                let (message, cause) = PCEndCause.refusal(value.reason?.value, offer: value.release?.value,
                                                           mode: mode, split: split)
                return finish(message, cause)
            }
            if visit == .selected, stage == .ready, [-2, -4, -6].contains(value.code ?? 0) {
                return finish("指定访问未获允许或已结束。请核对机主选择，或改用本次安全码", .interruption(.accessChanged))
            }
            if value.code == -2 && value.reason?.value == "pairing_required" {
                return finish("这台 Mac 未保存当前设备的配对，请重新请求授权", .pairingRequired)
            }
            if (value.code == -2 || value.code == -6) && value.reason?.value == "scope" {
                return finish("当前配对未授权此操作，请在 Mac 核对共享范围", .interruption(.accessChanged))
            }
            let cause: PCEndCause
            if value.code == -4 || value.code == -2 || value.code == -6 { cause = .interruption(.accessChanged) }
            else { cause = split && stage != .streaming ? .terminal : .peer(value.code, streaming: stage == .streaming) }
            return finish([-2: "设备未授权，请重新配对", -3: "远端显示已占用", -4: "对方已撤销授权",
                           -5: "对方连接超时", -6: "对方输入不可用", -7: "远端传输中断"][value.code ?? 0] ?? "远端拒绝请求",
                          cause)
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
            if split { desktopNonce = try OfficeWire.validatedHello(data, fingerprint: fingerprint) }
            let channel: PCChannel = pair ? .pair : (split ? .splitDesktop : .desktop)
            let proof = try PCProof(identity: identity, host: fingerprint, nonce: nonce,
                                    channel: channel, visit: visit)
            write(try OfficeWire.jsonPacket(proof))
            if pair {
                stage = .approval
                reached(.approval)
                event(.check(try proof.checkCode()))
            } else {
                stage = .ready
                reached(.authorization)
                write(try mode.configuration(strategy, rate: rate, split: split, dictionary: mediaStream.dictionary,
                                             deviceKind: hints ? deviceKind : nil))
                if mode.displays { metrics.requestedRate = rate; metrics.requestedStrategy = strategy }
            }
        case (.approval, "denied"):
            if value.reason?.value == "temporary_required" {
                finish("请机主在「共享本机 → 临时共享」开启本次邀请，再重新连接")
            } else { finish("授权被拒绝或已超时") }
        case (.approval, "paired"):
            guard let fingerprint else { throw invalid }
            let approval = try JSONDecoder().decode(PCPairApproval.self, from: data)
            reached(.confirmation)
            let temporary = visit == .guest || approval.temporary
            event(temporary ? .temporaryPair(fingerprint) : .paired(fingerprint))
            finish("对方已批准")
        case (.ready, "ready"):
            let channel: PCChannel = split ? .splitDesktop : .desktop
            guard value.codec == channel.rawValue, value.tile == 64 else { throw invalid }
            _ = try size()
            let features = try PCFeatures(platform: value.platform, capabilities: value.capabilities,
                                          splitMode: split ? mode : nil, dictionary: mediaStream.dictionary,
                                          deviceKind: hints ? value.device_kind?.kind : nil, hints: hints,
                                          selectedMode: visit == .selected ? mode : nil)
            guard mode.displays || features.input else { return finish("对方只允许查看，请选择显示模式") }
            // Only this transition consumes a first authenticated ready. No
            // reply or round trip is required before binding the input lane.
            if let packet = try PCDesktopEnd.acknowledgement(mode: mode, capabilities: value.capabilities) {
                write(packet, lane: .desktop)
                guard stage == .ready else { return }
            }
            firstFrameDeadline = .now() + .seconds(limits.firstFrame)
            if features.splitInput { try bindInput(features) }
            else { accept(features) }
        case (.state, "state"), (.streaming, "state"):
            guard value.display == mode.displays else { throw invalid }
            let updated = try size()
            // A Mac source replacement, including lock/unlock at unchanged dimensions,
            // needs an acknowledged new picture and its ordered input pong.
            if hasMacSideChannels, stage == .streaming, !displayPause.blocksMedia {
                sideChannelsNeedFence = true
                clipboardDidBind?(nil)
                microphoneDidBind?(nil)
            }
            if mode.displays, !displayPause.blocksMedia, let geometry, geometry != updated {
                try invalidateDisplay()
                // A stream of pings or repeated changes must not hide a missing replacement.
                if firstFrameDeadline == nil { firstFrameDeadline = .now() + .seconds(limits.firstFrame) }
            }
            geometry = updated
            if supportsResolutionChanges {
                let result = PCDisplayResult(width: updated.0, height: updated.1,
                                             adapted: value.adapted?.value, reason: value.reason?.value)
                if result.reason == .local { metrics.requestedResolution = .original }
                metrics.reportedResolution = result
                report()
            }
            stage = .streaming
            if mode.displays, memoryPressure == nil {
                let source = DispatchSource.makeMemoryPressureSource(eventMask: [.warning, .critical], queue: queue)
                source.setEventHandler { [weak self] in self?.mediaStream.releaseUnusedSurfaces() }
                memoryPressure = source
                source.activate()
            }
            try updateDisplayPause()
            startSampling()
            if !mode.displays {
                interactive = true
                firstFrameDeadline = nil
                reached(.ready)
                event(.controlsReady)
                names?.ready()
                report()
            }
        case (.streaming, "display_paused"): try acceptDisplayPause(data)
        case (.streaming, "ping"): write(try OfficeWire.pong())
        case (.streaming, "keepalive"): break
        case (.streaming, "status"):
            guard value.role == (mode.displays ? "display" : "controller"),
                  let geometry, try size() == geometry else { throw invalid }
            if mode.displays {
                // Controller status can carry a placeholder zero without a video stream.
                metrics.reportedEncodeMS = value.encode_ms.flatMap { $0 >= 0 ? $0 : nil }
                metrics.reportedRate = value.rate_kbps.flatMap(PCDisplayRate.init(rawValue:))
                metrics.reportedStrategy = value.strategy.flatMap(PCStrategy.init(rawValue:))
                metrics.hostVideo = PCHostVideoStatus(codec: value.status_codec?.value, reason: value.reason?.value,
                                                      fps: value.fps?.value)
            }
            report()
        case (.streaming, "stop"), (.streaming, "disconnect"):
            finish("对方已断开", .interruption(.remote(value.reason?.value)))
        default: throw invalid
        }
    }

    private func cancelVideoDelivery() {
        videoDelivery?.cancel()
        videoDelivery = nil
        videoDeadline = nil
        mediaStream.discardDeferredVideo()
    }

    private func repairVideo() throws {
        try invalidateDisplay()
        metrics.videoFallback = true
        metrics.hardwareVideo = nil
        repairDeadline = .now() + .seconds(15)
        write(try OfficeWire.jsonPacket(["type": "video_error"]))
        report()
    }

    // Wake once at the existing presentation slot, even if the source stops.
    // No queued work item retains a surface or owns an ACK.
    private func scheduleVideoDelivery(at deadline: TimeInterval) {
        guard videoDelivery == nil else { return }
        let task = DispatchWorkItem { [weak self] in
            guard let self else { return }
            self.videoDelivery = nil
            guard self.stage == .streaming, !self.displayPause.blocksMedia else { return }
            do { try self.deliverVideo() }
            catch { self.finish("远端数据无效，已断开") }
        }
        videoDelivery = task
        queue.asyncAfter(deadline: .now() + max(0, deadline - ProcessInfo.processInfo.systemUptime),
                         execute: task)
    }

    private func deliverVideo() throws {
        switch mediaStream.takeVideo() {
        case .frame(let frame):
            if let timing = mediaStream.videoTiming {
                meter.recordVideo(timing)
                metrics.decodeMS = Int((deferredDecode + timing.conversion) * 1000)
            }
            event(.frame(frame))
        case .repair: try repairVideo()
        case .waiting, .deferred: break
        }
    }

    private func media(_ kind: OfficeWire.Kind, _ data: Data) throws {
        guard stage == .streaming, mode.displays, let geometry else {
            throw OfficeWire.Failure.invalidConfiguration
        }
        if displayPause.blocksMedia {
            // Only bytes ordered before the pause confirmation may still be
            // in flight. A confirmed idle stream must carry no more media.
            guard !displayPause.paused else { throw OfficeWire.Failure.invalidConfiguration }
            firstMediaHeader = nil
            return
        }
        if requireBase {
            guard data.first == 1,
                  kind == .visual || (data.dropFirst().first ?? 0) & 1 == 1 else {
                throw PCDecoder.Failure.header
            }
            requireBase = false
        }
        // Flush before a fragmented tile update. Even a cursor-only packet
        // must see the newest video, and a partial update may stall.
        if kind != .h264, mediaStream.hasDeferredVideo {
            videoDelivery?.cancel()
            videoDelivery = nil
            try deliverVideo()
        }
        let began = ProcessInfo.processInfo.systemUptime
        let replacing = mediaStream.hasDeferredVideo
        let deadline = presentation.conversionDeadline(videoDeadline, replacingDeferred: replacing) ?? 0
        let frame: PCFrame?
        let sequence: UInt32
        switch try mediaStream.consume(kind, data, geometry: geometry, deferVideo: deadline > began) {
        case .repair: return try repairVideo()
        case .waiting: return
        case .deferred(let pending):
            sequence = pending
            frame = nil
        case .frame(let complete):
            sequence = complete.sequence
            frame = complete
            videoDelivery?.cancel()
            videoDelivery = nil
        }
        if replacing { meter.avoidedVideoConversion() }
        repairDeadline = nil
        let previousCodec = metrics.codec
        metrics.hardwareVideo = mediaStream.hardwareVideo
        metrics.codec = kind == .h264 ? "H.264" : (kind == .visual ? "JPEG" : "图块")
        let now = ProcessInfo.processInfo.systemUptime
        metrics.decodeMS = Int((now - began) * 1000)
        if kind == .h264, let timing = mediaStream.videoTiming { meter.recordVideo(timing) }
        metrics.frames += 1
        if metrics.frames == 1 { metrics.firstFrameMS = Int((now - started) * 1000) }
        let includesPixels = frame?.includesPixels ?? true
        try presentation.decoded(sequence, at: now, includesPixels: includesPixels)
        if let firstMediaHeader {
            metrics.feedback.frame(sequence, began: firstMediaHeader, cursorOnly: !includesPixels)
            self.firstMediaHeader = nil
        }
        firstFrameDeadline = nil
        reached(.ready)
        if let frame {
            event(.frame(frame))
        } else {
            deferredDecode = now - began
            scheduleVideoDelivery(at: deadline)
        }
        if metrics.frames == 1 || metrics.codec != previousCodec { report() }
    }
}
