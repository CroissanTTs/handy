import CryptoKit
import SwiftUI
import OfficeDisplayCore

protocol ClientDeviceStore {
    static func read(_ account: String) throws -> Data?
    static func identity() throws -> Curve25519.Signing.PrivateKey
    static func pin(_ address: String) throws -> String?
    static func remember(_ address: String, fingerprint: String) throws
    static func forget(_ address: String) throws
}

extension Devices: ClientDeviceStore {}

@MainActor
final class Remote: ObservableObject {
    struct Trial: Identifiable {
        enum Action { case hello, pair, compare }
        let id = UUID()
        let action: Action
        let host: String
        let preference: PCPathPreference
        var endpoint: String {
            let display = host.contains(":") ? "[\(host)]" : host
            return "\(display):\(OfficeWire.port)"
        }
    }

    struct Milestone: Identifiable {
        let id = UUID()
        let step: PCStep
        let elapsedMS: Int
    }

    @Published var address = "" {
        didSet {
            if preferDirect && PCDestination.validated(oldValue) != PCDestination.validated(address) {
                preferDirect = false
            }
        }
    }
    @Published var preferDirect = false
    var supportsDirect: Bool { PCPathPreference.supportsDirect(address) }
    private var preference: PCPathPreference { preferDirect && supportsDirect ? .preferDirect : .system }
    private var activePreference = PCPathPreference.system
    @Published var mode = PCMode.desktop
    @Published var strategy = PCStrategy.office
    @Published var displayRate = PCDisplayRate.kbps4096
    @Published var autoReconnect = true
    @Published var recovery: PCRecoveryReport?
    @Published var features: PCFeatures?
    @Published private var inputPaused = false
    var waitingForDisplay: Bool { ready && mode.displays && frame == nil }
    private var supportsInput: Bool { ready && !waitingForDisplay && mode != .view && features?.input == true }
    var canInput: Bool { supportsInput && !inputPaused }
    var needsResume: Bool { supportsInput && inputPaused }
    var canOpenFiles: Bool { ready && !isTemporary && features?.files == true }
    @Published private(set) var isTemporary = false
    @Published private(set) var diagnostics: [Milestone] = []
    @Published private(set) var comparison: [PCCheckAttempt] = []
    #if os(macOS)
    @Published private(set) var comparisonPublished = false
    private var publication: MacCheckSummary.Publication?
    private var publicationExpiry: Task<Void, Never>?
    #endif
    @Published private(set) var endMS: Int?
    @Published private(set) var devices: [String]
    @Published private(set) var preferredHost: String?
    var selectedHost: String? { PCDestination.validated(address) }
    var isPreferred: Bool { preferredHost != nil && preferredHost == selectedHost }
    var isListed: Bool { selectedHost.map(devices.contains) ?? false }
    @Published var status = "在被控电脑上启动 LAN Remote"
    @Published var code: String?
    @Published var pending: String?
    @Published var busy = false
    @Published var ready = false
    @Published var frame: PCFrame?
    @Published var metrics: PCMetrics?
    @Published var fileTarget: FileTarget? {
        willSet {
            // End file access immediately, before the sheet's dismissal animation.
            if fileTarget?.id != newValue?.id { fileTarget?.model.close() }
        }
    }
    private var fileIntent = false
    private var session: PCConnection?
    private var check: PCHelloCheck?
    private var pairingKey: Curve25519.Signing.PrivateKey?
    private var target: String?
    private var began: TimeInterval = 0
    private var retryNumber: String?
    private let store: ClientDeviceStore.Type
    private let preferences: UserDefaults
    private let port: UInt16
    private let limits: PCStartLimits

    init(store: ClientDeviceStore.Type = Devices.self, preferences: UserDefaults = .standard,
         port: UInt16 = OfficeWire.port, limits: PCStartLimits = PCStartLimits()) {
        self.store = store
        self.preferences = preferences
        self.port = port
        self.limits = limits
        // An address is only a form default. Never load credentials or dial on launch.
        var seen = Set<String>()
        let known = (preferences.stringArray(forKey: "devices") ?? [])
            .compactMap(PCDestination.validated).filter { seen.insert($0).inserted }
        let preferred = preferences.string(forKey: "preferredHost").flatMap(PCDestination.validated)
        devices = known
        preferredHost = preferred
        address = preferred ?? known.first ?? ""
    }

    func togglePreferredHost() {
        guard !busy, fileTarget == nil, let host = selectedHost else { return }
        address = host
        preferredHost = preferredHost == host ? nil : host
        preferences.set(preferredHost, forKey: "preferredHost")
    }

    private func rememberPairedHost(_ host: String) {
        guard devices.first != host else { return }
        devices = [host] + devices.filter { $0 != host }
        preferences.set(devices, forKey: "devices")
    }

    private func becameReady() {
        guard !ready else { return }
        record(.ready)
        ready = true
        if !isTemporary, let target { rememberPairedHost(target) }
    }

    private func record(_ step: PCStep) {
        guard diagnostics.last?.step != step else { return }
        let elapsed = Int((ProcessInfo.processInfo.systemUptime - began) * 1000)
        if diagnostics.count == 32 { diagnostics.removeFirst() }
        diagnostics.append(Milestone(step: step, elapsedMS: elapsed))
        let prefix = diagnostics.last { $0.step == .comparePlain || $0.step == .compareSecure }?.step
        if let prefix, prefix != step {
            status = (prefix == .comparePlain ? "1/2 · " : "2/2 · ") + step.rawValue
        } else {
            status = (retryNumber ?? "") + step.rawValue
        }
    }

    private func beginTimeline() {
        #if os(macOS)
        clearComparisonSummary()
        #endif
        began = ProcessInfo.processInfo.systemUptime
        diagnostics.removeAll()
        comparison.removeAll()
        endMS = nil
        record(.address)
    }

    /// Freeze the destination for the local confirmation sheet. Opening it performs no I/O.
    func prepareTrial(_ action: Trial.Action) -> Trial? {
        guard !busy, fileTarget == nil else { return nil }
        switch PCDestination.parse(address) {
        case .success(let name): return Trial(action: action, host: name, preference: preference)
        case .failure(let error):
            beginTimeline()
            status = error.rawValue
            return nil
        }
    }

    func startTrial(_ trial: Trial, publishLocally: Bool = false) {
        guard !busy, fileTarget == nil else { return }
        guard PCDestination.validated(address) == trial.host else {
            beginTimeline()
            status = "地址已更改，请重新核对目标"
            return
        }
        guard preference == trial.preference else {
            beginTimeline()
            status = "连接方式已更改，请重新核对目标"
            return
        }
        if trial.action == .pair {
            connect(temporary: true)
            return
        }
        beginTimeline()
        busy = true
        let check = PCHelloCheck(progress: { [weak self] in self?.record($0) },
                                 attemptEnded: { [weak self] in self?.comparison.append($0) },
                                 completed: { [weak self] reason in
            guard let self else { return }
            self.disconnect(self.comparison.count == 2 ? "两次对照已结束，未发起配对" : reason)
            #if os(macOS)
            if publishLocally { self.publishComparisonSummary() }
            #endif
        })
        self.check = check
        check.start(host: trial.host, port: port, compare: trial.action == .compare, preference: trial.preference)
    }

    #if os(macOS)
    func clearComparisonSummary() {
        publicationExpiry?.cancel()
        publicationExpiry = nil
        publication = nil
        comparisonPublished = false
    }

    private func publishComparisonSummary() {
        func stage(_ item: PCCheckAttempt) -> MacCheckSummary.Stage {
            if item.refused { return .refused }
            switch item.lastStep {
            case .plainConnected: return .tcpReady
            case .beforeCertificate: return .beforeCertificate
            case .certificateRejected: return .certificateRejected
            case .tls: return .certificateSeen
            case .hello: return .hello
            case .checkedHello: return .helloOK
            case .dns: return .dns
            case .waiting: return .waiting
            case .unreachable: return .unreachable
            case .permission, .localNetworkDenied, .wifiDenied, .cellularDenied, .vpnInactive: return .restricted
            default: return .opening
            }
        }
        guard let first = comparison.first, first.kind == .plain else { return }
        let second = comparison.first { $0.kind == .secure }
        let summary = MacCheckSummary(plain: stage(first), secure: second.map(stage) ?? .notStarted)
        guard let result = MacCheckSummary.Publication(summary) else {
            status += "。本机摘要不可用"
            return
        }
        publication = result
        comparisonPublished = true
        publicationExpiry = Task { [weak self] in
            do { try await Task.sleep(nanoseconds: UInt64(MacCheckSummary.lifetime * 1_000_000_000)) }
            catch { return }
            self?.clearComparisonSummary()
        }
    }
    #endif

    func connect(renew: Bool = false, files: Bool = false, temporary: Bool = false) {
        guard !busy, fileTarget == nil else { return }
        beginTimeline()
        let host: String
        switch PCDestination.parse(address) {
        case .success(let name): host = name
        case .failure(let error):
            status = error.rawValue
            return
        }
        address = host
        activePreference = preference
        if temporary {
            guard mode.displays, !files, !renew else {
                status = "临时测试仅支持显示模式，不提供文件传输"
                return
            }
            // Never read or modify the permanent key or binding, even for a known host.
            isTemporary = true
            inputPaused = true
            record(.temporaryIdentity)
            start(host: host, pin: nil, identity: Curve25519.Signing.PrivateKey(), pair: true)
            return
        }
        record(.identity)
        do {
            let pin = try store.pin(host)
            if !renew, pin == nil, devices.contains(host) {
                status = "找不到已保存的配对，请核实目标后选择「重新请求授权」"
                return
            }
            let identity: Curve25519.Signing.PrivateKey
            if !renew, pin != nil {
                guard let data = try store.read("ed25519") else {
                    status = "找不到本机身份，请核实目标后重新请求授权"
                    return
                }
                identity = try Curve25519.Signing.PrivateKey(rawRepresentation: data)
            } else {
                identity = try store.identity()
            }
            if files, let pin, !renew {
                fileTarget = FileTarget(address: host, client: PCFiles(host: host, pin: pin, identity: identity,
                                                                       port: port, preference: activePreference))
                status = "文件传输独立连接，无需开启桌面"
                return
            }
            fileIntent = files
            start(host: host, pin: pin, identity: identity, pair: pin == nil || renew)
        } catch { status = "无法读取本机钥匙串，请检查 Handy 的钥匙串访问权限" }
    }

    private func start(host: String, pin: String?, identity: Curve25519.Signing.PrivateKey, pair: Bool) {
        target = host
        busy = true
        pairingKey = pair ? identity : nil
        var validate: (() -> Bool)?
        if autoReconnect, !isTemporary, !pair, !fileIntent, let pin {
            validate = { [store] in
                do {
                    guard try store.pin(host) == pin,
                          let stored = try store.read("ed25519") else { return false }
                    return stored == identity.rawRepresentation
                } catch { return false }
            }
        }
        let link = PCConnection(host: host, port: port, pin: pin, identity: identity, mode: mode, pair: pair,
                                strategy: strategy, rate: displayRate, preference: activePreference,
                                validateBinding: validate,
                                limits: limits, progress: { [weak self] step in
            if step != .ready { self?.record(step) }
        }) { [weak self] event in
            self?.accept(event)
        }
        session = link
        link.start()
    }

    private func accept(_ event: PCEvent) {
        switch event {
        case .check(let check): code = check; status = "请在被控电脑核对安全码并点击允许"
        case .paired(let pin): pending = pin; status = "被控电脑已批准，请确认双方安全码一致"
        case .controlsReady: becameReady()
        case .features(let value): features = value
        case .metrics(let value): metrics = value
        case .displayPending:
            frame = nil
        case .frame(let picture):
            frame = picture
            becameReady()
        case .reconnecting(let attempt, let limit, let reason):
            ready = false
            frame = nil
            features = nil
            metrics = nil
            retryNumber = "重连 \(attempt)/\(limit) · "
            status = "\(reason)，正在重连（\(attempt)/\(limit)）"
        case .restored(let report):
            inputPaused = true
            retryNumber = nil
            recovery = report
            status = "连接已恢复"
        case .closed(let reason):
            if pending == nil { disconnect(reason) }
        }
    }

    func confirm() {
        guard let pending, let pairingKey, let host = target, code != nil else { return }
        guard address == host else { return disconnect("地址已更改，请重新连接") }
        guard activePreference == preference else { return disconnect("连接方式已更改，请重新连接") }
        if !isTemporary {
            do {
                guard try store.read("ed25519") == pairingKey.rawRepresentation else {
                    return disconnect("本地设备身份已更改，请重新配对")
                }
                try store.remember(host, fingerprint: pending)
                rememberPairedHost(host)
            } catch { return disconnect("未保存配对，请核实设备和钥匙串权限") }
        }
        session?.stop()
        session = nil
        self.pending = nil
        self.pairingKey = nil
        code = nil
        if fileIntent {
            disconnect()
            connect(files: true)
        } else {
            start(host: host, pin: pending, identity: pairingKey, pair: false)
        }
    }

    func forget() {
        guard !busy, fileTarget == nil, let host = selectedHost else { return }
        do {
            try store.forget(host)
            devices.removeAll { $0 == host }
            preferences.set(devices, forKey: "devices")
            if preferredHost == host {
                preferredHost = nil
                preferences.removeObject(forKey: "preferredHost")
            }
            address = preferredHost ?? devices.first ?? ""
            status = "已移除本地记录。请在对方电脑单独撤销授权。"
        } catch { status = "无法移除钥匙串记录" }
    }

    func disconnect(_ reason: String = "已断开") {
        if busy { endMS = Int((ProcessInfo.processInfo.systemUptime - began) * 1000) }
        check?.cancel()
        check = nil
        session?.stop()
        session = nil
        code = nil
        pending = nil
        pairingKey = nil
        isTemporary = false
        target = nil
        activePreference = .system
        retryNumber = nil
        busy = false
        ready = false
        fileIntent = false
        fileTarget = nil
        frame = nil
        metrics = nil
        recovery = nil
        inputPaused = false
        features = nil
        status = reason
    }

    func openFiles() {
        guard canOpenFiles, address == target, fileTarget == nil else { return }
        do {
            guard let pin = try store.pin(address) else { return disconnect("本地配对已移除") }
            releaseInputs()
            fileTarget = FileTarget(address: address,
                                    client: PCFiles(host: address, pin: pin, identity: try store.identity(),
                                                    port: port, preference: activePreference))
        } catch { status = "无法访问钥匙串，请检查设备权限" }
    }

    func input(_ event: PCInput) {
        guard canInput else { return }
        session?.input(event)
    }

    func releaseInputs() { session?.releaseInputs() }

    func resumeInput() {
        guard needsResume else { return }
        session?.resumeInput()
        inputPaused = false
    }

    func chord(_ keys: [Int]) {
        PCKeys.chord(keys).forEach(input)
    }
}
