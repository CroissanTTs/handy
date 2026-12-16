import OfficeDisplayCore
import SwiftUI
#if os(macOS)
import AppKit
#endif

#if !HANDY_ENTRY_CHECK
@main
#endif
struct HandyApp: App {
    var body: some Scene {
        #if os(macOS)
        Window("Handy · Mac", id: "desktop") {
            Home().frame(minWidth: 600, minHeight: 490)
        }.defaultSize(width: 960, height: 640)
        // Each window gets a fresh Home and Remote. Only the primary window
        // creates MacHome, so another controller cannot start a second listener.
        WindowGroup("连接电脑", id: "controller", for: UUID.self) { _ in
            Home(controllerOnly: true).frame(minWidth: 600, minHeight: 490)
        }.defaultSize(width: 960, height: 640)
        #else
        WindowGroup { Home() }
        #endif
    }
}

// Only the synthetic layout and touch fixtures can select an older UI on a newer OS.
enum HandyLayout {
    #if HANDY_ENTRY_CHECK && os(iOS)
    static let exerciseIOS15 = CommandLine.arguments.contains("--ios15-layout")
    #else
    static let exerciseIOS15 = false
    #endif
}

/// Shared session colours. Keep black letterboxing and system permission sheets intact.
struct HandyPalette {
    let scheme: ColorScheme

    func color(_ dark: UInt32, _ light: UInt32) -> Color {
        let value = scheme == .dark ? dark : light
        return Color(.sRGB, red: Double(value >> 16) / 255, green: Double(value >> 8 & 255) / 255,
                     blue: Double(value & 255) / 255)
    }

    var canvas: Color { color(0x101820, 0xf4f7fb) }
    var surface: Color { color(0x172631, 0xffffff) }
    var accent: Color { color(0x63dfc1, 0x07685b) }
    var onAccent: Color { color(0x0a2d29, 0xffffff) }
    var muted: Color { color(0xa9bdd6, 0x415977) }
    var warning: Color { color(0xffc5a2, 0xa23314) }
}

private struct HandyPanel: ViewModifier {
    let radius: CGFloat
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceTransparency) private var opaque

    func body(content: Content) -> some View {
        let colors = HandyPalette(scheme: scheme)
        let shape = RoundedRectangle(cornerRadius: radius, style: .continuous)
        content.background {
            if !opaque { shape.fill(.regularMaterial) }
            shape.fill(colors.surface.opacity(opaque ? 1 : (scheme == .dark ? 0.93 : 0.68)))
        }
        .overlay(shape.strokeBorder(colors.muted.opacity(0.26), lineWidth: 0.75).allowsHitTesting(false))
    }
}

struct HandyNavigation<Content: View>: View {
    @ViewBuilder var content: () -> Content

    @ViewBuilder var body: some View {
        #if os(macOS)
        NavigationStack { content() }
        #else
        if #available(iOS 16, macCatalyst 16, *), !HandyLayout.exerciseIOS15 {
            NavigationStack { content() }
        } else {
            // Always show the form itself, including in a landscape iPad window.
            NavigationView { content() }.navigationViewStyle(.stack)
        }
        #endif
    }
}

extension View {
    func handyPanel(_ radius: CGFloat) -> some View { modifier(HandyPanel(radius: radius)) }

    @ViewBuilder func handyHelp(_ hint: String) -> some View {
        if #available(iOS 16, macCatalyst 16, *) {
            help(hint)
        } else {
            accessibilityHint(Text(verbatim: hint))
        }
    }

    @ViewBuilder func handyForm() -> some View {
        if #available(iOS 16, macCatalyst 16, *) {
            formStyle(.grouped)
        } else {
            self
        }
    }
}

struct Home: View {
    @StateObject private var remote: Remote
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    @Environment(\.scenePhase) private var phase
    #if os(macOS)
    @Environment(\.openWindow) private var openWindow
    #else
    @Environment(\.horizontalSizeClass) private var homeWidth
    @Environment(\.dynamicTypeSize) private var homeType
    #endif
    private let controllerOnly: Bool
    @State private var forget = false
    @State private var adding = false
    @State private var trial: Remote.Trial?

    init(controllerOnly: Bool = false, preferences: UserDefaults = .standard) {
        _remote = StateObject(wrappedValue: Remote(preferences: preferences))
        self.controllerOnly = controllerOnly
    }

    var body: some View {
        // Keep lifecycle handlers attached while switching between desktop and connection form.
        ZStack {
            #if os(macOS)
            if controllerOnly {
                client
            } else if #available(macOS 14, *) {
                MacHome(connected: remote.ready) { client }
            } else {
                VStack(spacing: 0) {
                    if !remote.ready {
                        Label("合成联调和共享此 Mac 需要 macOS 14 或更高版本", systemImage: "info.circle")
                            .padding()
                        Divider()
                    }
                    client
                }
            }
            #else
            client
            #endif
        }
        .sheet(isPresented: $adding) {
            DeviceSetup(use: remote.useInvitation, select: remote.useNearby)
        }
        .sheet(item: $remote.fileTarget) { FileBrowser(target: $0) }
        .sheet(item: $trial) { target in
            TrialConfirmation(target: target, cancel: { trial = nil }) { publishLocally in
                trial = nil
                remote.startTrial(target, publishLocally: publishLocally)
            }
        }
        #if os(macOS)
        .background { RemoteWindowBinding(remote: remote).frame(width: 0, height: 0) }
        .navigationTitle(remote.busy ? "Handy · \(remote.address)" : (controllerOnly ? "连接电脑" : "Handy · Mac"))
        .onChange(of: phase) { value in
            // A hidden Mac window or tab is still a live desktop.
            if value != .active { remote.releaseInputs() }
        }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.willTerminateNotification)) { _ in
            remote.clearComparisonSummary()
            remote.disconnect()
        }
        .onReceive(NSWorkspace.shared.notificationCenter.publisher(for: NSWorkspace.willSleepNotification)) { _ in
            remote.clearComparisonSummary()
            if remote.busy || remote.fileTarget != nil { remote.disconnect("电脑进入睡眠，连接结束") }
        }
        .onReceive(NSWorkspace.shared.notificationCenter.publisher(for: NSWorkspace.sessionDidResignActiveNotification)) { _ in
            remote.clearComparisonSummary()
            if remote.busy || remote.fileTarget != nil { remote.disconnect("用户已切换，连接结束") }
        }
        #else
        .onAppear { remote.sceneActivity(phase == .active) }
        .onChange(of: phase) { value in
            remote.sceneActivity(value == .active)
            if value == .background && (remote.busy || remote.fileTarget != nil) { remote.disconnect("已进入后台，连接结束") }
        }
        .onDisappear {
            if remote.busy || remote.fileTarget != nil { remote.disconnect() }
        }
        #endif
    }

    @ViewBuilder private var client: some View {
        if remote.ready { Desktop(remote: remote) }
        else {
            HandyNavigation {
                Form {
                    Section("被控电脑") {
                        if remote.busy {
                            Label(remote.address, systemImage: "desktopcomputer")
                                .privacySensitive()
                        } else {
                            destination
                            if remote.supportsDirect {
                                Toggle("为此地址优先直连", isOn: $remote.preferDirect)
                                    .accessibilityIdentifier("connection.preferDirect")
                                if remote.preferDirect {
                                    Text("仅对当前地址生效，换地址或退出后清除。直连失败时系统仍可能使用代理。")
                                        .font(.caption).foregroundStyle(.secondary)
                                }
                            }
                            Picker("工作模式", selection: $remote.mode) {
                                ForEach(PCMode.allCases, id: \.self) { Text($0.rawValue) }
                            }
                            if remote.mode.displays {
                                Picker("画面策略", selection: $remote.strategy) {
                                    Text("办公 · JPEG 和无损图块").tag(PCStrategy.office)
                                    Text("自动 · 支持 H.264").tag(PCStrategy.auto)
                                    Text("视频优先 · 支持 H.264").tag(PCStrategy.video)
                                }
                                Picker("画面流量上限", selection: $remote.displayRate) {
                                    ForEach(PCDisplayRate.allCases, id: \.self) { rate in
                                        Text(verbatim: "\(rate.rawValue) kbps").tag(rate)
                                    }
                                }
                                .accessibilityIdentifier("connection.displayRate")
                                .handyHelp("只限制画面流量。实际速率可能短时超过上限，文件传输另计。")
                            }
                            Toggle("短暂断线后自动重连", isOn: $remote.autoReconnect)
                        }
                    }
                    Section("连接状态") {
                        if remote.isTemporary {
                            Label("临时联调 · 不保存配对，不自动重连", systemImage: "hourglass")
                                .font(.callout)
                        }
                        HStack {
                            if remote.busy && remote.pending == nil { ProgressView().controlSize(.small) }
                            Text(remote.status)
                        }
                        if let change = remote.certificateChange, !remote.busy {
                            FingerprintReview(change: change)
                        }
                        if let code = remote.code {
                            Text(code).font(.title.monospacedDigit()).textSelection(.enabled).privacySensitive()
                        }
                        if remote.busy {
                            if remote.pending != nil {
                                Button(remote.isTemporary ? "安全码一致，仅连接本次" : "安全码一致，保存并连接") { remote.confirm() }
                                    .buttonStyle(.borderedProminent)
                            }
                            Button("取消", role: .cancel) { remote.disconnect() }
                        }
                        ForEach(remote.comparison) { ConnectionComparison(attempt: $0) }
                        if let hint = PCCheckAttempt.explanation(remote.comparison) {
                            Label(hint, systemImage: "info.circle")
                                .font(.callout).fixedSize(horizontal: false, vertical: true)
                        }
                        #if os(macOS)
                        if remote.canRetryDirect {
                            Text("第二次 TLS 连接使用了代理，未取得证书。网络允许时，可只为此地址优先直连。")
                                .font(.callout).fixedSize(horizontal: false, vertical: true)
                            Button("优先直连并重新对照…") { trial = remote.prepareDirectRetry() }
                                .accessibilityIdentifier("connection.retryDirect")
                        }
                        if remote.comparisonPublished {
                            HStack {
                                Text("本机可读取两次对照的阶段，最长 30 分钟").font(.callout)
                                Spacer()
                                Button("清除摘要") { remote.clearComparisonSummary() }
                            }
                        }
                        #endif
                        if !remote.busy {
                            DisclosureGroup("联调与诊断") {
                                #if os(macOS)
                                HStack { trialButtons }.buttonStyle(.bordered)
                                #else
                                trialButtons
                                #endif
                            }
                            if remote.isListed {
                                DisclosureGroup("管理配对") {
                                    Button("重新请求授权") { remote.connect(renew: true) }
                                    Button("重新授权文件传输") { remote.connect(renew: true, files: true) }
                                    Button("移除本地配对", role: .destructive) { forget = true }
                                }
                            }
                        }
                        if !remote.diagnostics.isEmpty {
                            DisclosureGroup("本次连接诊断") {
                                ForEach(remote.diagnostics) { item in
                                    HStack {
                                        Text(item.step.rawValue)
                                        Spacer()
                                        Text("+\(item.elapsedMS) ms").monospacedDigit()
                                    }
                                }
                                if let endMS = remote.endMS {
                                    HStack {
                                        Text("连接结束")
                                        Spacer()
                                        Text("+\(endMS) ms").monospacedDigit()
                                    }
                                }
                                Text("从点击连接开始计时，包含人工核对。详细诊断仅在本机内存中保留。")
                                    .font(.caption).foregroundStyle(.secondary)
                            }
                        }
                    }
                }
                .handyForm()
                .navigationTitle(remote.busy ? "Handy · \(remote.address)" : "连接电脑")
                .confirmationDialog("请先核实对方身份。下次连接需重新配对。", isPresented: $forget) {
                    Button("移除", role: .destructive) { remote.forget() }
                }
            }
        }
    }

    #if os(iOS)
    @ViewBuilder private func homeLabel(_ title: String, _ symbol: String) -> some View {
        let label = Label(title, systemImage: symbol)
        Group {
            if homeWidth == .regular, homeType <= .xLarge {
                label.labelStyle(.titleAndIcon).fixedSize()
            } else {
                label.labelStyle(.iconOnly)
            }
        }
        .frame(minWidth: 44, minHeight: 44)
        .contentShape(Rectangle())
    }
    #endif

    @ViewBuilder private var destination: some View {
        HStack {
            TextField("IP 或主机名（可带 :47993）", text: $remote.address)
                .autocorrectionDisabled()
                .privacySensitive()
                .accessibilityIdentifier("connection.host")
                #if os(iOS)
                .textInputAutocapitalization(.never)
                .keyboardType(.asciiCapable)
                .frame(minHeight: 44)
                .measuredForLayoutCheck("homeHost")
                #endif
                .onSubmit { remote.connect() }
            Button { adding = true } label: {
                #if os(iOS)
                homeLabel("添加电脑", "qrcode.viewfinder")
                #else
                Label("添加电脑", systemImage: "qrcode.viewfinder").labelStyle(.iconOnly)
                #endif
            }
            .buttonStyle(.borderless)
            .accessibilityIdentifier("connection.add")
            .measuredForLayoutCheck("homeAdd")
            .handyHelp("添加电脑")
            Button { remote.togglePreferredHost() } label: {
                #if os(iOS)
                homeLabel(remote.isPreferred ? "取消固定" : "固定地址", remote.isPreferred ? "pin.fill" : "pin")
                #else
                Label(remote.isPreferred ? "取消固定" : "固定地址",
                      systemImage: remote.isPreferred ? "pin.fill" : "pin")
                    .labelStyle(.iconOnly)
                #endif
            }
            .buttonStyle(.borderless)
            .accessibilityIdentifier("connection.pinHost")
            .measuredForLayoutCheck("homePin")
            .disabled(remote.selectedHost == nil)
            .handyHelp(remote.isPreferred ? "取消固定，下次显示最近使用的已配对设备" : "下次打开时优先显示这个地址")
        }
        if remote.invitation != nil {
            HStack {
                Label("将核对二维码证书", systemImage: "qrcode")
                Spacer()
                Button("取消二维码") { remote.clearInvitation() }.buttonStyle(.borderless)
            }
            .font(.caption)
        }
        #if os(macOS)
        HStack {
            MacAction(title: "连接", symbol: "display", id: "connection.connect", prominent: true) {
                remote.connect()
            }.disabled(remote.address.isEmpty)
            Button("文件传输") { remote.connect(files: true) }
                .buttonStyle(.bordered).disabled(remote.address.isEmpty)
            Button {
                openWindow(id: "controller", value: UUID())
            } label: { Label("新建连接窗口", systemImage: "plus.rectangle.on.rectangle") }
                .buttonStyle(.bordered)
                .accessibilityIdentifier("connection.newWindow")
            Spacer(minLength: 0)
            if !remote.devices.isEmpty || remote.preferredHost != nil {
                Menu("切换设备") { savedDestinations }
                    .fixedSize()
            }
        }
        #else
        if homeType > .xLarge {
            VStack(alignment: .leading, spacing: 8) { mobileActions }
        } else {
            HStack(spacing: 8) { mobileActions }
        }
        #endif
    }

    #if os(iOS)
    @ViewBuilder private var mobileActions: some View {
        Button("连接") { remote.connect() }
            .tint(palette.accent).foregroundStyle(palette.onAccent)
            .buttonStyle(.borderedProminent).disabled(remote.address.isEmpty)
            .controlSize(.large)
            .accessibilityIdentifier("connection.connect")
            .measuredForLayoutCheck("homeConnect")
        Button("文件传输") { remote.connect(files: true) }
            .buttonStyle(.bordered).disabled(remote.address.isEmpty)
            .controlSize(.large)
            .accessibilityIdentifier("connection.files")
            .measuredForLayoutCheck("homeFiles")
        if homeType <= .xLarge { Spacer(minLength: 0) }
        deviceMenu
    }

    @ViewBuilder private var deviceMenu: some View {
        if !remote.devices.isEmpty || remote.preferredHost != nil {
            Menu { savedDestinations } label: {
                if homeType > .xLarge {
                    Text("切换设备").frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
                } else {
                    homeLabel("切换设备", "rectangle.on.rectangle")
                }
            }
            .fixedSize()
            .accessibilityIdentifier("connection.switch")
            .measuredForLayoutCheck("homeSwitch")
        }
    }
    #endif

    @ViewBuilder private var savedDestinations: some View {
        if let host = remote.preferredHost {
            Button { remote.address = host } label: { Label(host, systemImage: "pin") }
        }
        ForEach(remote.devices.filter { $0 != remote.preferredHost }, id: \.self) { host in
            Button(host) { remote.address = host }
        }
    }

    @ViewBuilder private var trialButtons: some View {
        if remote.mode.displays {
            Button { trial = remote.prepareTrial(.pair) } label: {
                Label("临时测试 Windows…", systemImage: "rectangle.dashed")
            }
            .accessibilityIdentifier("connection.temporary")
            .disabled(remote.address.isEmpty)
        }
        Button { trial = remote.prepareTrial(.hello) } label: {
            Label("仅诊断连接…", systemImage: "stethoscope")
        }
        .accessibilityIdentifier("connection.check")
        .disabled(remote.address.isEmpty)
        #if os(macOS)
        Button { trial = remote.prepareTrial(.compare) } label: {
            Label("对照 TCP 和 TLS…", systemImage: "arrow.left.arrow.right")
        }
        .accessibilityIdentifier("connection.compare")
        .disabled(remote.address.isEmpty)
        #endif
    }
}

#if os(macOS)
private struct RemoteWindowBinding: NSViewRepresentable {
    let remote: Remote
    func makeNSView(context: Context) -> RemoteWindowLink { RemoteWindowLink(remote: remote) }
    func updateNSView(_ view: RemoteWindowLink, context: Context) {}
}

/// Listen only to the exact window containing this Home. The weak list is used
/// for arranging our own windows, never for resolving an input destination.
final class RemoteWindowLink: NSView {
    private static let links = NSHashTable<RemoteWindowLink>.weakObjects()
    private weak var remote: Remote?

    init(remote: Remote) {
        self.remote = remote
        super.init(frame: .zero)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    override func viewWillMove(toWindow next: NSWindow?) {
        if window !== next {
            let names = [NSWindow.didBecomeKeyNotification, NSWindow.didResignKeyNotification,
                         NSWindow.willEnterFullScreenNotification, NSWindow.willExitFullScreenNotification,
                         NSWindow.willCloseNotification]
            Self.links.remove(self)
            if let previous = window {
                for name in names {
                    NotificationCenter.default.removeObserver(self, name: name, object: previous)
                }
                if remote?.controllerWindow === previous { remote?.controllerWindow = nil }
            }
            if let window = next {
                remote?.controllerWindow = window
                Self.links.add(self)
                for name in names {
                    NotificationCenter.default.addObserver(self, selector: #selector(changed(_:)),
                                                           name: name, object: window)
                }
            }
        }
        super.viewWillMove(toWindow: next)
    }

    @objc private func changed(_ note: Notification) {
        guard let remote, let owner = note.object as? NSWindow,
              owner === window, remote.controllerWindow === owner else { return }
        switch note.name {
        case NSWindow.didBecomeKeyNotification: remote.refreshSavedHosts()
        case NSWindow.didResignKeyNotification, NSWindow.willEnterFullScreenNotification,
             NSWindow.willExitFullScreenNotification:
            remote.releaseInputs()
        case NSWindow.willCloseNotification:
            remote.controllerWindow = nil
            Self.links.remove(self)
            remote.clearComparisonSummary()
            remote.disconnect()
        default: break
        }
    }

    static func tile(from current: Remote) -> Bool {
        guard let owner = current.controllerWindow, let screen = owner.screen else { return false }
        let panes = links.allObjects.compactMap { link -> (NSWindow, Remote)? in
            guard let target = link.remote, target.ready, let window = link.window,
                  target.controllerWindow === window, window.isVisible, window.attachedSheet == nil,
                  !window.styleMask.contains(.fullScreen) else { return nil }
            return (window, target)
        }.sorted { $0.0.windowNumber < $1.0.windowNumber }
        guard panes.count >= 2, panes.contains(where: { $0.0 === owner }) else { return false }
        let columns = Int(ceil(sqrt(Double(panes.count))))
        let rows = (panes.count + columns - 1) / columns
        let bounds = screen.visibleFrame
        let width = floor(bounds.width / CGFloat(columns))
        let height = floor(bounds.height / CGFloat(rows))
        guard width >= 606, height >= 528 else { return false }
        for (index, pane) in panes.enumerated() {
            let (window, target) = pane
            target.releaseInputs()
            let rect = NSRect(x: bounds.minX + width * CGFloat(index % columns),
                              y: bounds.maxY - height * CGFloat(index / columns + 1),
                              width: width, height: height)
            window.setFrame(rect.insetBy(dx: 3, dy: 3), display: true)
            window.orderFront(nil)
        }
        owner.makeKeyAndOrderFront(nil)
        return true
    }
}

private struct ControllerMenu: View {
    @Environment(\.openWindow) private var openWindow
    @State private var tileHelp = false
    let remote: Remote
    var body: some View {
        Menu {
            Button("连接另一台电脑…") {
                remote.releaseInputs()
                openWindow(id: "controller", value: UUID())
            }
            Button("并排显示已连接的窗口") {
                tileHelp = !RemoteWindowLink.tile(from: remote)
            }
        } label: {
            Label("电脑", systemImage: "rectangle.on.rectangle")
        }
        .help("在新窗口连接其他电脑，或并排显示各个远程桌面")
        .accessibilityIdentifier("desktop.connections")
        .alert("暂时无法并排显示", isPresented: $tileHelp) {
            Button("知道了", role: .cancel) {}
        } message: {
            Text("请打开至少两个已连接的窗口，退出全屏并关闭弹窗。屏幕较小时可在「窗口」菜单切换电脑。")
        }
    }
}

/// Keep navigation and window state local to the connected desktop.
private struct SessionFullScreen: View {
    let remote: Remote
    @State private var active = false

    var body: some View {
        MacAction(title: active ? "退出全屏" : "全屏",
                  symbol: active ? nil : "arrow.up.left.and.arrow.down.right",
                  id: "desktop.fullScreen") {
            guard let owner = remote.controllerWindow, owner.attachedSheet == nil else { return }
            owner.toggleFullScreen(nil)
        }
        .id(active)
        .help("仅切换当前窗口的全屏状态，受控电脑分辨率不变")
        .onAppear { active = remote.controllerWindow?.styleMask.contains(.fullScreen) == true }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didEnterFullScreenNotification)) { note in
            if let owner = note.object as? NSWindow, owner === remote.controllerWindow { active = true }
        }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didExitFullScreenNotification)) { note in
            if let owner = note.object as? NSWindow, owner === remote.controllerWindow { active = false }
        }
    }
}

// Keep the toolbar and its open controls alive when crossing the width threshold.
private struct SessionToolLabel: LabelStyle, Equatable {
    let wide: Bool
    private let symbols: Bool

    init(width: CGFloat) {
        wide = width >= 800
        symbols = width >= 900
    }

    @ViewBuilder func makeBody(configuration: Configuration) -> some View {
        if symbols { Label(configuration).labelStyle(.titleAndIcon) }
        else if wide { Label(configuration).labelStyle(.titleOnly) }
        else { Label(configuration).labelStyle(.iconOnly) }
    }
}
#endif

/// Reveal the complete hashes only on a deliberate local action.
struct FingerprintReview: View {
    private let change: PCFingerprintChange?
    private let current: String
    @State private var expanded = false

    init(change: PCFingerprintChange) {
        self.change = change
        current = change.received
    }

    init(current: String) {
        change = nil
        self.current = current
    }

    private func digest(_ title: String, _ value: String) -> some View {
        let bytes = Array(value.uppercased().utf8)
        let groups = stride(from: 0, to: bytes.count, by: 16).map { start in
            String(decoding: bytes[start..<min(start + 16, bytes.count)], as: UTF8.self)
        }
        return VStack(alignment: .leading, spacing: 2) {
            Text(title).font(.caption.bold())
            Text(verbatim: groups.joined(separator: "\n"))
                .font(.system(.callout, design: .monospaced))
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.disabled)
                .privacySensitive()
        }
    }

    var body: some View {
        DisclosureGroup("核对证书指纹 · SHA-256", isExpanded: $expanded) {
            if expanded {
                VStack(alignment: .leading, spacing: 8) {
                    if let change { digest("已保存", change.saved) }
                    digest(change == nil ? "此 Mac 当前证书" : "本次收到", current)
                    Text(change == nil ? "请与控制端逐行核对全部 64 位。" :
                        "连接已停止。请与机主逐行核对全部 64 位。不会自动信任或覆盖已保存的证书。")
                        .font(.caption).fixedSize(horizontal: false, vertical: true)
                }
                .padding(.vertical, 4)
            }
        }
        .accessibilityIdentifier("certificate.review")
        .onDisappear { expanded = false }
    }
}

struct ConnectionComparison: View {
    let attempt: PCCheckAttempt

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack {
                Text(attempt.kind.rawValue).bold()
                Text(attempt.preference == .preferDirect ? "优先直连" : "系统默认").font(.caption)
                Spacer()
                Text("\(attempt.elapsedMS) ms").monospacedDigit().foregroundStyle(.secondary)
            }
            Text(attempt.result)
            Group {
                Text("请求目标已核对 · 路径目标\(attempt.pathTarget.rawValue) · \(attempt.pathType)（\(attempt.pathStatus)）")
                Text("代理\(attempt.proxy.rawValue) · 系统此前尝试次数 \(attempt.previousAttempts.map(String.init) ?? "未知")")
                if let wait = attempt.waitReason { Text("曾等待 · \(wait)") }
            }
            .font(.caption).foregroundStyle(.secondary)
        }
        .fixedSize(horizontal: false, vertical: true)
        .accessibilityElement(children: .combine)
    }
}

struct TrialConfirmation: View {
    let target: Remote.Trial
    let cancel: () -> Void
    let start: (Bool) -> Void
    @State private var publishLocally = false
    private let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "开发版"
    private var title: String {
        switch target.action {
        case .pair: return "临时测试 Windows"
        case .hello: return "仅诊断连接"
        case .compare: return "对照 TCP 和 TLS"
        }
    }

    private var explanation: String {
        switch target.action {
        case .pair: return "使用一次性身份，不读取或更改正式配对，不传文件。请核对两端安全码和测试图，只发送测试内容。"
        case .hello: return "只连接一次。检查 TCP、TLS 和主机 hello 后立即断开。不发送设备身份，不配对，不获取桌面或文件。检查通过不代表已确认对方身份。"
        case .compare: return "本应用向同一目标连接两次。第 1 次仅建立 TCP，不发应用数据。第 2 次按临时连接的 TLS 设置核对 hello 后断开。预计新增 2 次 TCP 和 1 次 TLS。不配对，不获取桌面或文件。"
        }
    }

    private var actionTitle: String {
        switch target.action {
        case .pair: return "已开启测试图，发起临时配对"
        case .hello: return "开始单次诊断"
        case .compare: return "开始两次对照"
        }
    }

    var body: some View {
        #if os(macOS)
        contents.frame(width: 450)
        #else
        if #available(iOS 16, macCatalyst 16, *) {
            ScrollView { contents }.presentationDetents([.large])
        } else {
            ScrollView { contents }
        }
        #endif
    }

    private var contents: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text(title).font(.headline)
                Spacer()
                Text("构建 \(build)").foregroundStyle(.secondary).font(.caption)
            }
            VStack(alignment: .leading, spacing: 5) {
                Text("本次目标 · TCP").font(.caption).foregroundStyle(.secondary)
                Text(verbatim: target.endpoint)
                    .font(.body.monospaced().bold()).fixedSize(horizontal: false, vertical: true)
                    .privacySensitive().accessibilityIdentifier("trial.destination")
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(12).background(.quaternary, in: RoundedRectangle(cornerRadius: 10))
            Text("请确认 Windows 已开启 HandyCheck，且目标与 Windows 窗口中的本机地址一致。")
            if target.retryDirect {
                Text("确认后，本窗口对照与后续连接都将为此地址优先直连。切换地址后恢复默认方式。")
                    .font(.callout).fixedSize(horizontal: false, vertical: true)
            } else if target.preference == .preferDirect {
                Text("已选优先直连。系统仍可能使用代理，TLS 与主机验证要求保持不变。")
                    .font(.callout).fixedSize(horizontal: false, vertical: true)
            }
            Text(explanation).font(.callout).foregroundStyle(.secondary)
            #if os(macOS)
            if target.action == .compare {
                Toggle("允许本机协作者读取匿名阶段摘要", isOn: $publishLocally)
                    .accessibilityIdentifier("trial.localSummary")
                Text("仅存两次连接的阶段，限当前用户读取，最长 30 分钟。无地址或身份信息，不自动上传。")
                    .font(.caption).foregroundStyle(.secondary)
            }
            #endif
            #if os(macOS)
            HStack { cancelButton; Spacer(); startButton }
            #else
            startButton
            cancelButton
            #endif
        }
        .padding(22)
    }

    private var startButton: some View {
        Button(actionTitle) { start(target.action == .compare && publishLocally) }
            .buttonStyle(.borderedProminent)
            .accessibilityIdentifier("trial.start")
    }

    private var cancelButton: some View {
        Button("取消", role: .cancel, action: cancel).accessibilityIdentifier("trial.cancel")
    }
}

struct DesktopRateLabels {
    let throughput: String
    let frames: String?
    let compactTraffic: String?
    let stackedTraffic: String?
    let accepted: String?
    let spoken: String

    init(_ metrics: PCMetrics) {
        guard let rates = metrics.rates, rates.interval.isFinite, rates.interval > 0 else {
            throughput = "速率采样中…"
            spoken = throughput
            frames = nil
            compactTraffic = nil
            stackedTraffic = nil
            accepted = nil
            return
        }
        func decimal(_ value: Double) -> String {
            String(format: "%.1f", locale: Locale(identifier: "en_US_POSIX"), value)
        }
        func bytes(_ value: Double) -> String {
            if value >= 1_000_000 { return "\(decimal(value / 1_000_000)) MB/s" }
            if value >= 1_000 { return "\(decimal(value / 1_000)) KB/s" }
            return "\(Int(value.rounded())) B/s"
        }
        let down = bytes(rates.receivedBytesPerSecond), up = bytes(rates.sentBytesPerSecond)
        throughput = "下行 \(down) · 上行 \(up)"
        compactTraffic = "↓ \(down)   ↑ \(up)"
        stackedTraffic = "↓ \(down)\n↑ \(up)"
        if metrics.requestedRate != nil {
            let label = "界面接收 \(decimal(rates.acceptedFPS)) 帧/秒"
            accepted = label
            spoken = throughput + "，" + label
            frames = "其中画面 \(bytes(rates.mediaBytesPerSecond))\n" +
                "解码 \(decimal(rates.decodedFPS)) 帧/秒 · " + label
        } else {
            spoken = throughput
            accepted = nil
            frames = nil
        }
    }
}

struct DesktopTimingLabels {
    let network: String
    let processing: String
    let actions: String?

    init(_ metrics: PCMetrics, splitInput: Bool) {
        func time(_ ms: Double?) -> String {
            guard let ms, ms.isFinite, ms >= 0 else { return "—" }
            if ms < 1 { return "<1 ms" }
            return String(format: "%.0f ms", locale: Locale(identifier: "en_US_POSIX"), ms)
        }
        let primary = time(metrics.transport.primaryMS)
        network = splitInput ? "TCP 往返 · 画面 \(primary) · 输入 \(time(metrics.transport.inputMS))"
                             : "TCP 往返 \(primary)"
        let encoded = metrics.reportedEncodeMS.map { "\($0) ms" } ?? "—"
        processing = "编码 \(encoded) · 解码 \(metrics.decodeMS) ms"
        let value = metrics.feedback
        if metrics.requestedRate != nil, value.count > 0 {
            actions = "本机操作至界面收到新画面（估算）\n" +
                "左键 \(time(value[.left])) · 右键 \(time(value[.right]))\n" +
                "键盘 \(time(value[.typing])) · 滚动 \(time(value[.scroll]))"
        } else { actions = nil }
    }
}

struct Desktop: View {
    @ObservedObject var remote: Remote
    @State private var draft = ""
    @State private var draftHint = ""
    #if os(iOS)
    @State private var draftRequest: UUID?
    @FocusState private var draftFocused: Bool
    #endif
    @State private var expanded = true
    @State private var stats = false
    @State private var pad = false
    @State private var stretch = false
    #if os(macOS)
    @State private var commandAsControl = true
    @State private var physicalKeys = false
    @State private var quickRight = false
    @State private var oneKeyRequest: UInt = 0
    @State private var inputHint = ""
    @State private var rightTiming = ""
    @State private var typing = false
    @State private var toolLabels = SessionToolLabel(width: 0)
    #endif

    #if HANDY_ENTRY_CHECK && (os(macOS) || targetEnvironment(macCatalyst))
    var checkMobileLayout = false
    #endif

    var body: some View {
        #if HANDY_ENTRY_CHECK && (os(macOS) || targetEnvironment(macCatalyst))
        if checkMobileLayout {
            MobileControls(remote: remote, stretch: $stretch, statistics: statistics,
                           textSender: textSender, showStatistics: true, showPad: true)
        } else { content }
        #else
        content
        #endif
    }

    private var content: some View {
        ZStack(alignment: .topTrailing) {
            if let frame = remote.frame {
                OfficeDisplaySurface(width: frame.image.width, height: frame.image.height,
                                     cursor: frame.visible ? (frame.x, frame.y) : nil, stretch: stretch,
                                     zoom: remote.desktopZoom, pointerSize: remote.pointerSize) {
                    Image(decorative: frame.image, scale: 1).resizable()
                }
                #if os(macOS)
                .allowsHitTesting(false)
                #endif
                #if os(iOS)
                if remote.adjustingZoom {
                    let generation = remote.inputGeneration
                    LocalZoomSurface(width: frame.image.width, height: frame.image.height,
                                     stretch: stretch, zoom: remote.desktopZoom) { zoom in
                        remote.updateZoom(zoom, generation: generation)
                    }
                    .id(generation)
                }
                #endif
                if remote.canInput && remote.mode == .desktop && remote.actionToken == nil && remote.fileTarget == nil {
                    #if os(iOS)
                    MobileTouchSurface(surface: .desktop(width: frame.image.width, height: frame.image.height,
                                                         stretch: stretch),
                                       zoom: remote.desktopZoom, send: remote.routedInput)
                        .id(remote.inputGeneration)
                        .accessibilityLabel("桌面，轻点单击，单指拖动，双指滚动")
                    #else
                    let generation = remote.inputGeneration
                    PointerSurface(width: frame.image.width, height: frame.image.height,
                                   command: remote.features?.macOS == true || !commandAsControl ? .system : .control,
                                   physical: physicalKeys, keyboardEnabled: !remote.isTemporary && remote.fileTarget == nil,
                                   quickRight: quickRight && !remote.isTemporary, oneKeyRequest: oneKeyRequest,
                                   inputHint: { if generation == remote.inputGeneration { inputHint = $0 } },
                                   rightTiming: { if generation == remote.inputGeneration { rightTiming = $0 } },
                                   focus: { if generation == remote.inputGeneration { typing = $0 } },
                                   send: remote.routedInput)
                        .id(remote.inputGeneration)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                    #endif
                }
            } else {
                Color.black.ignoresSafeArea()
                Text(remote.waitingForDisplay ? "正在等待新画面…" : remote.mode.rawValue)
                    .foregroundStyle(.white).frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            #if os(iOS)
            MobileControls(remote: remote, stretch: $stretch, statistics: statistics, textSender: textSender,
                           focusDraft: { draftRequest = $0 }, editingDraft: draftFocused)
            #else
            if remote.canInput && remote.actionToken == nil && remote.fileTarget == nil && (remote.mode == .control || pad) {
                Trackpad(remote: remote)
                    .id(remote.inputGeneration)
                    .frame(maxWidth: 320, maxHeight: 210)
                    .padding().frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomTrailing)
            }
            VStack(alignment: .trailing) {
                HStack(spacing: 10) {
                    if expanded {
                        if remote.canInput && remote.mode == .desktop {
                            Button { pad.toggle() } label: {
                                Label("触控板", systemImage: pad ? "hand.draw.fill" : "hand.draw")
                            }
                            .help(pad ? "收起触控板" : "显示触控板")
                            .measuredForLayoutCheck("header.pad")
                        }
                        Button { stats.toggle() } label: {
                            Label(statusTitle, systemImage: stats ? "chart.bar.fill" : "chart.bar")
                                .font(.caption.monospacedDigit()).lineLimit(1)
                        }
                        .accessibilityLabel("连接状态")
                        .accessibilityValue(Text(verbatim: remote.activeRateLabels?.spoken ?? ""))
                        .help("连接状态、流量与延迟")
                        .measuredForLayoutCheck("header.status")
                        Divider().frame(height: 14)
                    }
                    Text(verbatim: remote.address)
                        .font(.caption.bold()).lineLimit(1).truncationMode(.middle)
                        .frame(maxWidth: 275, alignment: .trailing).privacySensitive()
                        .measuredForLayoutCheck("header.target")
                }
                .controlSize(.small)
                .buttonStyle(.borderless)
                .measuredForLayoutCheck("macSessionHeader")
                HStack(spacing: 5) {
                    if remote.isTemporary {
                        Text("临时联调").font(.caption.bold()).foregroundStyle(.secondary)
                    }
                    if expanded {
                        let generation = remote.inputGeneration
                        if remote.mode.displays && !remote.isTemporary {
                            pictureMenu
                        }
                        if showsKeyboardMenu {
                            keyboardMenu
                        }
                        if remote.canExchangeClipboard {
                            Button { remote.beginActions(at: .clipboard, generation: generation) } label: {
                                Label("剪贴板", systemImage: "doc.on.clipboard")
                            }
                            .accessibilityIdentifier("desktop.clipboard")
                            .help("剪贴板 · 选择发送、粘贴或取回文字")
                            .measuredForLayoutCheck("session.clipboard")
                        }
                        if remote.canInput && !remote.isTemporary {
                            MacAction(title: toolLabels.wide ? "组合与语音" : "操作", symbol: "waveform",
                                      id: "desktop.actions") {
                                remote.beginActions(generation: generation)
                            }
                            .help("组合操作与语音输入")
                            .measuredForLayoutCheck("session.actions")
                        }
                        if remote.canOpenFiles {
                            Button { remote.openFiles() } label: {
                                Label(toolLabels.wide ? "文件传输" : "文件", systemImage: "folder")
                            }
                            .help("文件传输")
                            .measuredForLayoutCheck("session.files")
                        }
                        ControllerMenu(remote: remote)
                            .measuredForLayoutCheck("session.computers")
                        if remote.mode.displays {
                            SessionFullScreen(remote: remote)
                                .measuredForLayoutCheck("session.fullScreen")
                            Divider().frame(height: 16)
                        }
                        Button("断开", role: .destructive) { remote.disconnect() }
                            .measuredForLayoutCheck("session.disconnect")
                    }
                    Button { expanded.toggle() } label: {
                        if expanded {
                            Image(systemName: "chevron.right").accessibilityLabel("收起工具栏")
                        } else {
                            Text("工具")
                        }
                    }
                    .help(expanded ? "收起工具栏" : "显示工具栏")
                    .measuredForLayoutCheck("session.collapse")
                }
                .labelStyle(toolLabels)
                .fixedSize()
                .measuredForLayoutCheck("macSessionBar")
                if remote.needsResume {
                    Button(remote.isTemporary ? "确认是测试图，启用操作" : "已重连，继续控制") { remote.resumeInput() }
                        .buttonStyle(.borderedProminent)
                } else if expanded && remote.waitingForDisplay {
                    Label("等待新画面", systemImage: "clock").font(.caption)
                        .accessibilityIdentifier("desktop.waitingForDisplay")
                } else if expanded && remote.mode.displays && !remote.canInput {
                    Label("仅查看", systemImage: "eye").font(.caption)
                }
                if expanded && stats {
                    ViewThatFits(in: .vertical) {
                        statistics.fixedSize(horizontal: false, vertical: true)
                        ScrollView { statistics }.frame(maxWidth: 310)
                    }
                }
                if expanded && remote.canInput && remote.isTemporary {
                    HStack {
                        Button("测试按键") { remote.chord([65]) }
                        Button("测试文字") { remote.input(.text("Handy test")) }
                    }
                } else if expanded && remote.canInput && remote.actionToken == nil && remote.fileTarget == nil {
                    if remote.mode != .text {
                        let mac = remote.features?.macOS == true
                        if remote.mode == .desktop {
                            VStack(alignment: .trailing, spacing: 3) {
                                Label(typing ? (physicalKeys ? "按键直通 · ⌘. 退出" : "本地输入 · ⌘. 退出")
                                             : "点击画面直接打字", systemImage: "keyboard")
                                if typing && !physicalKeys {
                                    Text(mac ? "⌘V 发送本机文字" : "⌘V 粘贴 Mac 文字 · ⌃V 粘贴 Windows 内容")
                                }
                                if typing && !inputHint.isEmpty {
                                    Text(inputHint).foregroundStyle(.tint).bold()
                                }
                                if quickRight {
                                    Text(physicalKeys ? "快速右键已开" : "快速右键已开 · 也可 ⌃单击")
                                        .foregroundStyle(.secondary)
                                }
                            }
                            .font(.caption)
                            .allowsHitTesting(false)
                        } else {
                            MacKeyboard(command: mac || !commandAsControl ? .system : .control,
                                        macHost: mac, send: remote.routedInput)
                                .id(remote.inputGeneration)
                                .frame(width: 184, height: 28)
                        }
                    }
                    if remote.mode != .desktop { textSender }
                }
            }
            .buttonStyle(.bordered)
            .padding(10).handyPanel(14).padding(8)
            #endif
        }
        .disabled(remote.actionToken != nil)
        .allowsHitTesting(remote.actionToken == nil)
        .overlay {
            if let token = remote.actionToken {
                ZStack {
                    Color.black.opacity(0.42).ignoresSafeArea()
                        .onTapGesture { remote.endActions(token: token) }
                    ScrollView {
                        RemoteActions(remote: remote, token: token, onClose: { remote.endActions(token: token) },
                                      page: remote.actionPage)
                            .id(token)
                            .padding(16)
                    }
                    .frame(maxWidth: 530, maxHeight: 570)
                    .handyPanel(18)
                    .padding(12)
                }
                .id(token)
            }
        }
        .onDisappear { remote.releaseInputs() }
        #if os(macOS)
        .background {
            GeometryReader { area in
                let labels = SessionToolLabel(width: area.size.width)
                Color.clear.onAppear { toolLabels = labels }
                    .onChange(of: labels) { toolLabels = $0 }
            }
        }
        .onChange(of: remote.inputGeneration) { _ in
            typing = false
            inputHint = ""
        }
        #endif
    }

    #if os(macOS)
    private var statusTitle: String {
        guard let accepted = remote.activeRateLabels?.accepted, let image = remote.frame?.image else {
            return "连接状态"
        }
        guard toolLabels.wide, let codec = remote.metrics?.codec, !codec.isEmpty else { return accepted }
        return "\(image.width) × \(image.height) · \(codec) · \(accepted)"
    }

    private var showsKeyboardMenu: Bool {
        remote.canInput && !remote.isTemporary && remote.mode != .text &&
            remote.actionToken == nil && remote.fileTarget == nil
    }

    private var keyboardMenu: some View {
        let generation = remote.inputGeneration
        // AppKit can finish tracking an old menu after the session has changed.
        func current(_ field: Binding<Bool>) -> Binding<Bool> {
            Binding(get: { field.wrappedValue }, set: { value in
                guard generation == remote.inputGeneration, showsKeyboardMenu else { return }
                field.wrappedValue = value
            })
        }
        return Menu {
            if remote.mode == .desktop {
                Section("键盘与鼠标") {
                    Toggle("持续按键直通", isOn: current($physicalKeys))
                    Button("切换下一键直通  ⌘⌥K") {
                        guard generation == remote.inputGeneration, showsKeyboardMenu,
                              typing, !physicalKeys else { return }
                        oneKeyRequest &+= 1
                    }
                    .disabled(!typing || physicalKeys)
                    Toggle("快速右键 · 按下即发，不支持右拖", isOn: current($quickRight))
                }
            }
            if remote.features?.macOS != true {
                Toggle("转发时将 ⌘ 映射为 Ctrl", isOn: current($commandAsControl))
            }
            Section("快捷键") { RemoteShortcutItems(remote: remote) }
        } label: {
            Label("键盘", systemImage: "keyboard")
        }
        .fixedSize()
        .accessibilityIdentifier("desktop.keyMenu")
        .help("键盘映射、按键直通与远端快捷键")
        .measuredForLayoutCheck("session.keys")
    }

    private var pictureMenu: some View {
        Menu {
            Toggle("显示流量与性能详情", isOn: $stats)
            if remote.canChangeDisplayRate {
                Divider()
                displayRateOptions
            } else if remote.waitingForDisplay {
                Text("等待新画面")
            } else if remote.features?.canReconfigure != true {
                Text("画面流量上限需在连接前设置")
            }
        } label: {
            Label("画面", systemImage: "display")
        }
        .fixedSize()
        .accessibilityIdentifier("desktop.picture")
        .help("流量与性能详情、画面流量上限")
        .measuredForLayoutCheck("session.picture")
    }
    #endif

    private var displayRateOptions: some View {
        let generation = remote.inputGeneration
        return Picker("画面流量上限", selection: Binding(get: { remote.displayRate }, set: { value in
            remote.changeDisplayRate(value, generation: generation)
        })) {
            ForEach(PCDisplayRate.allCases, id: \.self) { rate in
                Text(verbatim: "\(rate.rawValue) kbps").tag(rate)
            }
        }
    }

    @ViewBuilder private var draftEditor: some View {
        let target = "发送至 \(remote.address)"
        if #available(iOS 16, macCatalyst 16, *), !HandyLayout.exerciseIOS15 {
            TextField(target, text: $draft, axis: .vertical)
                .textFieldStyle(.roundedBorder).lineLimit(1...3)
        } else {
            // Keep multi-line composition separate from direct IME commits.
            TextEditor(text: $draft)
                .frame(height: 58)
                .overlay(alignment: .topLeading) {
                    if draft.isEmpty {
                        Text(verbatim: target).lineLimit(1).foregroundStyle(.secondary)
                            .padding(.horizontal, 5).padding(.top, 8)
                            .accessibilityHidden(true).allowsHitTesting(false)
                    }
                }
                .clipShape(RoundedRectangle(cornerRadius: 7))
                .accessibilityLabel(Text(verbatim: target))
                .accessibilityIdentifier("desktop.legacyDraft")
        }
    }

    #if os(iOS)
    private func focusRequestedDraft() {
        guard let requested = draftRequest else { return }
        draftRequest = nil
        draftFocused = requested == remote.inputGeneration && remote.canInput
    }
    #endif

    private var textSender: some View {
        let generation = remote.inputGeneration
        return VStack(alignment: .leading, spacing: 4) {
            HStack {
                #if os(iOS)
                Button {
                    remote.beginDirectTyping(generation: generation)
                } label: {
                    Text("直输").fixedSize().frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("直接打字")
                .accessibilityHint("输入法确认的文字立即发送到电脑，保留原草稿")
                .accessibilityIdentifier("desktop.directStart")
                .measuredForLayoutCheck("directStart")
                #endif
                draftEditor
                    .onChange(of: draft) { _ in draftHint = "" }
                    #if os(iOS)
                    .focused($draftFocused)
                    .onAppear(perform: focusRequestedDraft)
                    .onChange(of: draftRequest) { _ in focusRequestedDraft() }
                    .accessibilityLabel("批量输出")
                    #endif
                Button("发送") {
                    do {
                        if try remote.sendDraft(draft, generation: generation) {
                            draft = ""
                            draftHint = ""
                        } else {
                            draftHint = "输入目标已变化，请核对连接后重试"
                        }
                    } catch {
                        draftHint = error.localizedDescription
                    }
                }.disabled(draft.isEmpty)
            }
            if !draftHint.isEmpty {
                Text(draftHint).font(.caption).foregroundStyle(.orange)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }.frame(maxWidth: 310)
    }

    private var statistics: some View {
        VStack(alignment: .trailing, spacing: 5) {
            #if os(macOS)
            if !rightTiming.isEmpty && remote.mode == .desktop && remote.canInput {
                Text(rightTiming).font(.caption.monospacedDigit())
            }
            #endif
            if let last = remote.recovery {
                Text("断线 \(last.interruptions) 次 · 上次尝试 \(last.attempts) 次 · 恢复 \(last.elapsedMS) ms")
                    .font(.caption.monospacedDigit())
            }
            if remote.recovery == nil, let last = remote.diagnostics.last, last.step == .ready {
                Text("从连接到就绪 \(last.elapsedMS) ms（含人工核对）")
                    .font(.caption.monospacedDigit())
            }
            if let m = remote.metrics, let labels = remote.rateLabels {
                let timing = DesktopTimingLabels(m, splitInput: remote.features?.splitInput == true)
                Text(verbatim: labels.throughput)
                    .font(.caption.monospacedDigit().bold())
                    .accessibilityIdentifier("desktop.throughput")
                if let frames = labels.frames {
                    Text(verbatim: frames)
                        .font(.caption.monospacedDigit())
                        .accessibilityIdentifier("desktop.frameRates")
                }
                Text("收 \(m.received) B · 发 \(m.sent) B · 待发 \(m.pendingWrites)")
                    .font(.caption.monospacedDigit())
                Text(verbatim: timing.network)
                    .font(.caption.monospacedDigit())
                    .accessibilityIdentifier("desktop.transportRTT")
                if let actions = timing.actions {
                    Text(verbatim: actions)
                        .font(.caption.monospacedDigit())
                        .multilineTextAlignment(.trailing)
                        .accessibilityIdentifier("desktop.inputFeedback")
                    Text("排除纯光标，其他画面变化也可能计入。")
                        .font(.caption).foregroundStyle(.secondary)
                }
                if remote.features?.dictionaryTiles == true {
                    Text("已协商无损图块压缩 · RGB / zlib")
                        .font(.caption)
                        .accessibilityIdentifier("desktop.dictionaryTiles")
                }
                if let rate = m.requestedRate {
                    Text(verbatim: "请求画面上限 \(rate.rawValue) kbps")
                        .font(.caption.monospacedDigit())
                        .accessibilityIdentifier("desktop.requestedRate")
                    if let reported = m.reportedRate {
                        Text(verbatim: "主机报告上限 \(reported.rawValue) kbps")
                            .font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                            .accessibilityIdentifier("desktop.reportedRate")
                    }
                    if remote.canChangeDisplayRate {
                        Menu {
                            displayRateOptions
                        } label: {
                            Label("调整画面上限", systemImage: "speedometer")
                        }
                        .fixedSize()
                        .accessibilityIdentifier("desktop.changeRate")
                        .measuredForLayoutCheck("rate")
                        .handyHelp("在线调整画面流量，不改变分辨率或输入授权。")
                    } else if remote.features?.canReconfigure != true || remote.isTemporary {
                        Text("本次连接不支持在线调整，请在连接前更改。")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                }
                if !m.codec.isEmpty {
                    Text(m.codec + (m.hardwareVideo.map { $0 ? " · 硬件解码" : " · 软件解码" } ?? ""))
                        .font(.caption.bold())
                }
                if m.videoFallback { Text("视频解码已停用，回退至办公画面").font(.caption) }
                if m.requestedRate != nil {
                    if m.frames > 0 {
                        Text(verbatim: "首帧解码完成 \(m.firstFrameMS) ms · 已解码 \(m.frames) 帧\n\(timing.processing)")
                            .font(.caption.monospacedDigit())
                    }
                    let p = m.presentation
                    let wait = p.waitMS.map { "\($0) ms" } ?? "—"
                    Text(verbatim: "界面接收 \(p.accepted) 帧 · 解码后等待 \(wait)\n待确认 \(p.pending) 帧 · 峰值 \(p.peak) 帧\n合并 \(p.coalesced) 帧 · 切换丢弃 \(p.discarded) 帧")
                        .font(.caption.monospacedDigit())
                        .accessibilityIdentifier("desktop.presentation")
                }
            }
        }
    }
}

struct Trackpad: View {
    @ObservedObject var remote: Remote
    #if os(macOS)
    @State private var last = CGSize.zero
    #endif

    var body: some View {
        VStack {
            #if os(iOS)
            if !remote.isTemporary {
                MotionHold(send: remote.routedInput).frame(height: 44)
            }
            Text("单指移动 · 双指滚动")
                .font(.callout)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .overlay { MobileTouchSurface(surface: .trackpad, send: remote.routedInput) }
            #else
            Text("滑动移动光标").frame(maxWidth: .infinity, maxHeight: .infinity)
                .contentShape(Rectangle())
                .gesture(DragGesture(minimumDistance: 1).onChanged { value in
                    remote.input(.relative(Int(value.translation.width - last.width),
                                           Int(value.translation.height - last.height)))
                    last = value.translation
                }.onEnded { _ in last = .zero })
            #endif
            HStack {
                Button("左键") { click(1) }
                Button("右键") { click(3) }
                Button("上滚") { remote.input(.scroll(120, 0)) }
                Button("下滚") { remote.input(.scroll(-120, 0)) }
            }
            .controlSize(.small)
        }.padding(12).background(.thinMaterial, in: RoundedRectangle(cornerRadius: 16))
    }

    private func click(_ button: Int) {
        remote.input(.button(button, true))
        remote.input(.button(button, false))
    }
}
