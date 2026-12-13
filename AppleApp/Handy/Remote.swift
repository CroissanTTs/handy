import SwiftUI
import OfficeDisplayCore

@MainActor
final class Remote: ObservableObject {
    @Published var address = ""
    @Published var mode = PCMode.desktop
    @Published var strategy = PCStrategy.office
    @Published var features: PCFeatures?
    var canInput: Bool { ready && mode != .view && features?.input == true }
    @Published var devices = UserDefaults.standard.stringArray(forKey: "devices") ?? []
    @Published var status = "在被控电脑上启动 LAN Remote"
    @Published var code: String?
    @Published var pending: String?
    @Published var busy = false
    @Published var ready = false
    @Published var frame: PCFrame?
    @Published var metrics: PCMetrics?
    @Published var fileTarget: FileTarget?
    private var fileIntent = false
    private var session: PCSession?
    private var generation = UUID()
    private var displayTask: Task<Void, Never>?

    func connect(renew: Bool = false, files: Bool = false) {
        guard !busy else { return }
        address = address.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard !address.isEmpty, address.utf8.count <= 253,
              address.utf8.allSatisfy({ (48...57).contains($0) || (97...122).contains($0) || [45,46,58].contains($0) })
        else { status = "请输入 IP 或主机名，无需端口"; return }
        do {
            let pin = try Devices.pin(address)
            let pair = pin == nil || renew
            let identity = try Devices.identity()
            fileIntent = files
            if files, let pin, !renew {
                fileTarget = FileTarget(address: address, client: PCFiles(host: address, pin: pin, identity: identity))
                status = "文件传输独立连接，无需开启桌面"
                return
            }
            busy = true
            let token = UUID()
            generation = token
            status = pair ? "正在请求配对…" : "正在连接并校验证书…"
            // Decode all deltas. At most one complete frame may wait for the UI.
            let (stream, frames) = AsyncStream<PCFrame>.makeStream(bufferingPolicy: .bufferingNewest(1))
            displayTask = Task { [weak self] in
                for await frame in stream {
                    guard let self, self.generation == token else { return }
                    self.frame = frame
                    self.session?.presented(frame.sequence)
                    self.ready = true
                }
            }
            let link = PCSession(identity: identity, mode: mode, pair: pair, strategy: strategy) { [weak self] event in
                if case .frame(let picture) = event { frames.yield(picture); return }
                DispatchQueue.main.async { [weak self] in
                    guard let self, self.generation == token else { return }
                    self.accept(event)
                }
            }
            session = link
            link.start(host: address, pin: pin)
        } catch { status = "无法访问钥匙串，请检查设备权限" }
    }

    private func accept(_ event: PCEvent) {
        switch event {
        case .check(let check): code = check; status = "请在被控电脑核对安全码并点击允许"
        case .paired(let pin): pending = pin; status = "被控电脑已批准，请确认双方安全码一致"
        case .controlsReady: ready = true
        case .features(let value): features = value
        case .metrics(let value): metrics = value
        case .frame: break
        case .closed(let reason):
            if pending == nil { disconnect(reason) }
        }
    }

    func confirm() {
        guard let pending, code != nil else { return }
        do {
            try Devices.remember(address, fingerprint: pending)
            devices = [address] + devices.filter { $0 != address }
            UserDefaults.standard.set(devices, forKey: "devices")
            let files = fileIntent
            disconnect()
            connect(files: files)
        } catch { disconnect("未保存配对，请核实设备和钥匙串权限") }
    }

    func forget() {
        guard !busy else { return }
        do {
            try Devices.forget(address)
            devices.removeAll { $0 == address }
            UserDefaults.standard.set(devices, forKey: "devices")
            status = "已移除本地记录。请在对方电脑单独撤销授权。"
        } catch { status = "无法移除钥匙串记录" }
    }

    func disconnect(_ reason: String = "已断开") {
        generation = UUID()
        displayTask?.cancel()
        displayTask = nil
        session?.stop()
        session = nil
        code = nil
        pending = nil
        busy = false
        ready = false
        fileIntent = false
        fileTarget = nil
        frame = nil
        metrics = nil
        features = nil
        status = reason
    }

    func openFiles() {
        guard ready, features?.files == true else { return }
        do {
            guard let pin = try Devices.pin(address) else { return disconnect("本地配对已移除") }
            fileTarget = FileTarget(address: address,
                                    client: PCFiles(host: address, pin: pin, identity: try Devices.identity()))
        } catch { status = "无法访问钥匙串，请检查设备权限" }
    }

    func input(_ event: PCInput) {
        guard canInput else { return }
        session?.input(event)
    }

    func chord(_ keys: [Int]) {
        for key in keys { input(.key(key, true)) }
        for key in keys.reversed() { input(.key(key, false)) }
    }
}
