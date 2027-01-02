import OfficeDisplayCore
import Combine
import SwiftUI
#if os(macOS)
import AppKit
#if !HANDY_ENTRY_CHECK
@main
@MainActor
private enum HandyMacLaunch {
    static func main() {
        guard MacBuildSwitch.prepare() else { return }
        HandyApp.main()
    }
}
#endif
#endif

#if !HANDY_ENTRY_CHECK && !os(macOS)
@main
#endif
struct HandyApp: App {
    #if os(macOS)
    @NSApplicationDelegateAdaptor(MacReopenDelegate.self) private var reopen
    @StateObject private var menuBar = MacMenuBar(ownsReceiver: true)
    #else
    @Environment(\.scenePhase) private var appPhase
    #endif

    var body: some Scene {
        #if os(macOS)
        Window("Handy · Mac", id: "desktop") {
            MacMainWindow(menu: menuBar)
                .onAppear { reopen.menu = menuBar }
        }.defaultSize(width: 960, height: 640)
        .commands { HandyWindowCommands() }
        MenuBarExtra {
            MacMenuCommands(menu: menuBar)
        } label: {
            Image(nsImage: MacMenuBar.icon).accessibilityLabel("Handy，" + menuBar.state.rawValue)
        }
        .menuBarExtraStyle(.menu)
        // Each controller window gets a separate Remote. Only the primary
        // Home is attached to the application's shared receiver.
        WindowGroup("连接电脑", id: "controller", for: UUID.self) { _ in
            Home(controllerOnly: true).frame(minWidth: 600, minHeight: 490)
        }.defaultSize(width: 960, height: 640)
        #else
        MobileWindowGroup(phase: appPhase) { Home() }
        #endif
    }
}

#if os(iOS)
/// The idle timer belongs to the app. Use the aggregate phase from App so
/// backgrounding one iPad window cannot turn off another window's display.
struct MobileWindowGroup<Content: View>: Scene {
    let phase: ScenePhase
    @ViewBuilder let content: () -> Content

    var body: some Scene {
        WindowGroup {
            content().onAppear { updateIdleTimer(phase) }
        }
        .onChange(of: phase, perform: updateIdleTimer)
    }

    private func updateIdleTimer(_ phase: ScenePhase) {
        #if !targetEnvironment(macCatalyst)
        guard UIDevice.current.userInterfaceIdiom == .pad, !ProcessInfo.processInfo.isiOSAppOnMac else { return }
        // Notification Center can briefly make every window inactive but still foreground.
        let keepAwake = phase != .background
        let app = UIApplication.shared
        if app.isIdleTimerDisabled != keepAwake { app.isIdleTimerDisabled = keepAwake }
        #endif
    }
}
#endif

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

    var canvas: Color { color(0x1b1c1e, 0xfcfbf8) }
    var rail: Color { color(0x151618, 0xf2f0eb) }
    var surface: Color { color(0x222326, 0xffffff) }
    var ink: Color { color(0xf1f0ed, 0x222321) }
    var muted: Color { color(0xa2a3a6, 0x686a67) }
    var accent: Color { color(0xffb45f, 0xa94320) }
    var onAccent: Color { color(0x2b1907, 0xffffff) }
    var tint: Color { color(0x362c22, 0xf5e5da) }
    var border: Color { color(0x363739, 0xe0ddd6) }
    var online: Color { color(0x78c7a1, 0x1a7050) }
    var warning: Color { color(0xff9287, 0xa12c22) }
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
        .overlay(shape.strokeBorder(colors.border, lineWidth: 0.75).allowsHitTesting(false))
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

    /// Keep the session mounted and the workspace state intact while resizing
    /// an iPad window. A standard form sheet is too narrow for both columns.
    @ViewBuilder func handyWorkspace<Item: Identifiable, Page: View>(
        item: Binding<Item?>, @ViewBuilder page: @escaping (Item) -> Page
    ) -> some View {
        #if os(iOS)
        if UIDevice.current.userInterfaceIdiom == .pad || UIDevice.current.userInterfaceIdiom == .mac {
            self.allowsHitTesting(item.wrappedValue == nil)
                .accessibilityHidden(item.wrappedValue != nil)
                .overlay {
                    if let current = item.wrappedValue {
                        page(current)
                            .id(current.id)
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                            .background(Color(uiColor: .systemBackground).ignoresSafeArea())
                            .accessibilityAddTraits(.isModal)
                            .accessibilityAction(.escape) { item.wrappedValue = nil }
                    }
                }
        } else {
            sheet(item: item, content: page)
        }
        #else
        sheet(item: item, content: page)
        #endif
    }

    @ViewBuilder func handyHelp(_ hint: String) -> some View {
        if #available(iOS 16, macCatalyst 16, *) {
            help(hint)
        } else {
            accessibilityHint(Text(verbatim: hint))
        }
    }

    @ViewBuilder func handyForm() -> some View {
        if #available(iOS 16, macCatalyst 16, *) {
            formStyle(.grouped).scrollContentBackground(.hidden)
        } else {
            self
        }
    }
}

#if os(iOS)
/// Follow the owning scene, including iPad multitasking. A sheet disappearing
/// or a short interruption of focus does not mean the user ended the session.
struct MobileSessionLifecycle: ViewModifier {
    @AppStorage("mobile.macClipboard") private var syncMacText = true
    @AppStorage(MobileInputPreferences.keyboardTouch) private var keyboardTouch = false
    let remote: Remote
    var workspace: ControllerWorkspace? = nil
    @Environment(\.scenePhase) private var phase
    @Environment(\.colorScheme) private var scheme

    func body(content: Content) -> some View {
        let palette = HandyPalette(scheme: scheme)
        content
            .overlay {
                if phase == .background {
                    palette.canvas.ignoresSafeArea()
                        .overlay(Text("Handy").font(.title2.bold()).foregroundStyle(palette.muted))
                        .accessibilityHidden(true)
                }
            }
            .onAppear { changed(phase) }
            .onChange(of: phase, perform: changed)
            .onChange(of: syncMacText) { _ in remote.clipboardPreferenceChanged() }
            .onChange(of: keyboardTouch) { _ in
                remote.keyboardTouchPreferenceChanged()
                workspace?.tabs.forEach { $0.remote.keyboardTouchPreferenceChanged() }
            }
            .onReceive(NotificationCenter.default.publisher(for: UIPasteboard.changedNotification)) { _ in
                if phase == .active { remote.clipboardChanged() }
            }
            .onReceive(NotificationCenter.default.publisher(for: UIApplication.didReceiveMemoryWarningNotification)) { _ in
                workspace?.tabs.forEach { $0.remote.discardPicture() }
                remote.discardPicture()
            }
            .onDisappear { remote.sceneActivity(false) }
    }

    private func changed(_ value: ScenePhase) {
        if let workspace { workspace.sceneChanged(value) }
        else { remote.sceneChanged(value) }
    }
}
#endif

#if os(iOS)
/// One choice for every iPhone/iPad window. Nil releases the override back to iOS.
enum HandyMobileAppearance: String, CaseIterable {
    static let key = "handy.mobile.appearance"
    case system, light, dark

    var scheme: ColorScheme? {
        switch self {
        case .system: return nil
        case .light: return .light
        case .dark: return .dark
        }
    }

    var title: String {
        switch self {
        case .system: return "跟随系统"
        case .light: return "浅色"
        case .dark: return "深色"
        }
    }
}
#endif

struct Home: View {
    @StateObject private var workspace: ControllerWorkspace
    private let controllerOnly: Bool
    #if os(iOS)
    @AppStorage(HandyMobileAppearance.key) private var appearance = HandyMobileAppearance.system
    #endif

    #if HANDY_ENTRY_CHECK
    init(rendering workspace: ControllerWorkspace) {
        _workspace = StateObject(wrappedValue: workspace)
        controllerOnly = false
    }
    #endif

    init(controllerOnly: Bool = false, preferences: UserDefaults = .standard) {
        _workspace = StateObject(wrappedValue: ControllerWorkspace(initial: Remote(preferences: preferences)))
        self.controllerOnly = controllerOnly
    }

    var body: some View {
        WorkspacePage(filePage: workspace.filePage, workspace: workspace, remote: workspace.current.remote,
                      controllerOnly: controllerOnly)
            .environment(\.handySessions, workspace)
            #if os(iOS)
            .measuredForLayoutCheck("appearanceHome")
            .preferredColorScheme(appearance.scheme)
            #endif
    }
}

struct VisitInvitation: View {
    @ObservedObject var remote: Remote
    @State var expanded = false
    @State var selectedVisitHost: String?
    @State private var guestScope = Remote.GuestScope.view

    private func reset() {
        guestScope = .view
        selectedVisitHost = nil
    }

    var body: some View {
        let host = remote.selectedHost
        let selected = remote.canSelectVisit && selectedVisitHost != nil && selectedVisitHost == host
        DisclosureGroup("临时邀请", isExpanded: $expanded) {
            VStack(alignment: .leading, spacing: 10) {
                Text("请机主先打开「临时共享」，核对电脑地址和本次权限。若对方提示长期授权，请取消。本机不新增配对、不同步设备、不自动重连。")
                    .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                Picker("本次用途", selection: $guestScope) {
                    ForEach(Remote.GuestScope.allCases, id: \.self) { scope in
                        Text(scope.rawValue).tag(scope)
                    }
                }.pickerStyle(.menu)
                #if os(iOS)
                .frame(minHeight: 44)
                #endif
                .measuredForLayoutCheck("visitRole")
                if remote.canSelectVisit {
                    Toggle("机主已指定这台设备", isOn: Binding(get: { selected }, set: { enabled in
                        selectedVisitHost = enabled ? remote.selectedHost : nil
                    }))
                    #if os(iOS)
                    .frame(minHeight: 44)
                    #endif
                    .measuredForLayoutCheck("visitSelection")
                    .accessibilityIdentifier("connection.guest.selected")
                    Text(selected
                         ? "需 Windows RC 28 或更高版本。仅按本次授权访问，不共享剪贴板。对方不支持时，请关闭开关并与机主核对本次安全码。"
                         : "默认使用本次安全码。只有机主在临时共享中选中这台设备时才打开。平时可从「我的电脑」直接连接。")
                        .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                        .measuredForLayoutCheck("visitHelp")
                }
                Button {
                    let role = guestScope
                    let expected = selectedVisitHost
                    reset()
                    guard let host, host == remote.selectedHost,
                          expected == nil || (remote.canSelectVisit && expected == host) else { return }
                    remote.connectGuest(role, selected: expected != nil)
                } label: {
                    Text(selected ? "使用指定身份连接" : "本次核对安全码")
                        #if os(iOS)
                        .frame(minHeight: 44)
                        .contentShape(Rectangle())
                        #endif
                }
                .measuredForLayoutCheck("visitAction")
                .disabled(host == nil)
                .accessibilityIdentifier("connection.guest")
            }
            .padding(.vertical, 6)
        }
        .onChange(of: expanded) { if !$0 { reset() } }
        .onChange(of: host) { _ in reset() }
        .onChange(of: remote.canSelectVisit) { if !$0 { reset() } }
        .onDisappear(perform: reset)
    }
}

private struct WorkspacePage: View {
    @ObservedObject var filePage: Remote
    @ObservedObject var workspace: ControllerWorkspace
    @ObservedObject var remote: Remote
    @ObservedObject private var names = DeviceNameBook.shared
    #if os(macOS)
    @Environment(\.handyMenuBar) private var receiverMenu
    #endif
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    @Environment(\.scenePhase) private var phase
    let controllerOnly: Bool
    @State private var trial: Remote.Trial?

    var body: some View {
        // Keep lifecycle handlers attached while switching between desktop and connection form.
        ZStack {
            #if os(macOS)
            if controllerOnly {
                client
            } else if #available(macOS 14, *) {
                MacHome(connected: presentsDesktop, session: receiverMenu?.sharing, tools: remote.busy ? nil : ComputerTools(
                    files: workspace.showFiles,
                    settings: { workspace.panel = .settings }, browsingFiles: workspace.showingFiles,
                    devices: workspace.showDevices
                )) { client }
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
        .handyWorkspace(item: $workspace.panel) { page in
            ComputerPanelContent(page: page, remote: workspace.settingsRemote, close: { workspace.panel = nil })
        }
        .onChange(of: workspace.current.id) { _ in
            trial = nil
        }
        .sheet(isPresented: $workspace.adding) {
            #if os(iOS)
            DeviceSetup(use: remote.useInvitation, select: remote.useNearby, manualHost: remote.selectComputer)
            #else
            DeviceSetup(use: remote.useInvitation, select: remote.useNearby)
            #endif
        }
        .handyWorkspace(item: $filePage.fileTarget) { target in
            FileBrowser(target: target, deviceName: filePage.deviceLabel(target.address)) {
                guard filePage.fileTarget?.id == target.id else { return }
                filePage.fileTarget = nil
            }
        }
        .handyWorkspace(item: $remote.fileTarget) { target in
            FileBrowser(target: target, deviceName: remote.deviceLabel(target.address)) {
                guard remote.fileTarget?.id == target.id else { return }
                remote.fileTarget = nil
            }
        }
        .sheet(item: $trial) { target in
            TrialConfirmation(target: target, cancel: { trial = nil }) { publishLocally in
                trial = nil
                remote.startTrial(target, publishLocally: publishLocally)
            }
        }
        #if os(macOS)
        .background { RemoteWindowBinding(remote: remote, workspace: workspace).frame(width: 1, height: 1) }
        .navigationTitle(remote.busy ? "Handy · \(workspace.name(workspace.current))" :
                            (workspace.showingFiles ? "文件传输" : controllerOnly ? "连接电脑" : "Handy · Mac"))
        .focusedSceneObject(workspace)
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button(action: workspace.showSettings) {
                    Label("设置", systemImage: "gearshape").labelStyle(.iconOnly)
                }
                .help("连接设置  ⌘,")
                .disabled(remote.actionToken != nil || workspace.panel != nil || workspace.adding ||
                          remote.fileTarget != nil || filePage.fileTarget != nil)
                .accessibilityIdentifier("home.windowSettings")
            }
        }
        .onChange(of: phase) { value in
            if value != .active { remote.releaseInputs() }
            workspace.windowActivity(value == .active && workspace.window?.isKeyWindow == true)
        }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.willTerminateNotification)) { _ in
            workspace.closeAll()
        }
        .onReceive(NSWorkspace.shared.notificationCenter.publisher(for: NSWorkspace.willSleepNotification)) { _ in
            workspace.closeAll("电脑进入睡眠，连接结束")
        }
        .onReceive(NSWorkspace.shared.notificationCenter.publisher(for: NSWorkspace.sessionDidResignActiveNotification)) { _ in
            workspace.closeAll("用户已切换，连接结束")
        }
        #else
        .modifier(MobileSessionLifecycle(remote: remote, workspace: workspace))
        #endif
    }

    @ViewBuilder private var client: some View {
        VStack(spacing: 0) {
            #if os(macOS)
            if !workspace.tabs.isEmpty && !workspace.showingFiles {
                SessionStrip(workspace: workspace).disabled(!workspace.canSwitch)
            }
            #else
            if !remote.busy && !remote.ready && !workspace.tabs.isEmpty && !workspace.showingFiles {
                let covered = remote.occupancy != nil || workspace.interruption != nil
                SessionStrip(workspace: workspace)
                    .disabled(!workspace.canSwitch || covered)
                    .accessibilityHidden(covered)
            }
            #endif
            clientPage.id(workspace.current.id)
        }
    }

    private var presentsDesktop: Bool {
        #if os(iOS)
        // A display-mode change can invalidate the first frame after approval.
        // Keep the transition, or the frozen session, until video is available.
        remote.pausedPicture != nil || (remote.ready && !remote.waitingForDisplay)
        #else
        remote.ready || remote.pausedPicture != nil
        #endif
    }

    @ViewBuilder private var clientPage: some View {
        if presentsDesktop {
            Desktop(remote: remote)
        } else if remote.busy || remote.waitingForDisplay {
            #if os(iOS)
            MobileConnectionTransition(remote: remote)
            #else
            HandyNavigation {
                Form {
                    Section("正在连接") {
                        Label(remote.deviceLabel(), systemImage: "desktopcomputer").privacySensitive()
                        if remote.code != nil || remote.certificateChange != nil {
                            Text(verbatim: remote.address).font(.caption).foregroundStyle(.secondary).privacySensitive()
                        } else {
                            DisclosureGroup("连接地址") { Text(verbatim: remote.address).privacySensitive() }
                        }
                    }
                    Section("连接状态") { connectionStatus }
                }
                .handyForm().background(palette.canvas)
                .tint(palette.accent)
                .navigationTitle("Handy · \(remote.deviceLabel())")
            }
            #endif
        } else {
            ComputerHome(remote: remote, panel: $workspace.panel, browsingFiles: workspace.showingFiles,
                         add: workspace.newTab, open: openDesktop) {
                connectionStatus
            }
        }
    }

    // Opening a saved row does not silently create duplicate Mac sessions.
    private func openDesktop() {
        guard !remote.busy, remote.fileTarget == nil else { return }
        if remote.invitation == nil, let host = remote.selectedHost,
           workspace.openExisting(host, mode: remote.mode) { return }
        #if os(macOS)
        if remote.mode == .desktop, remote.invitation == nil,
           let host = remote.selectedHost, RemoteWindowLink.focusDesktop(host: host, from: remote) { return }
        #endif
        remote.connect()
    }

    @ViewBuilder private var connectionStatus: some View {
        if remote.isGuest {
            Label("临时邀请 · 不新增配对，不自动重连", systemImage: "hourglass").font(.callout)
        }
        if remote.isTemporary {
            Label("临时联调 · 不保存配对，不自动重连", systemImage: "hourglass")
                .font(.callout)
        }
        HStack {
            if remote.busy && remote.pending == nil { ProgressView().controlSize(.small) }
            Text(remote.connectionNotice)
        }
        if let change = remote.certificateChange, !remote.busy {
            FingerprintReview(change: change)
        }
        if let code = remote.code {
            Text(code).font(.title.monospacedDigit()).textSelection(.enabled).privacySensitive()
            if remote.mode == .desktop && remote.savesBinding && !remote.fileIntent {
                Text("由被控端选择本次授权范围。使用旧版 Windows 时，请确认已允许键鼠和文字输入。")
                    .font(.callout).fixedSize(horizontal: false, vertical: true)
            }
        }
        if remote.busy {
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
            VisitInvitation(remote: remote)
            DisclosureGroup("联调与诊断") {
                #if os(macOS)
                HStack { trialButtons }.buttonStyle(.bordered)
                #else
                trialButtons
                #endif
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
    let workspace: ControllerWorkspace
    @Environment(\.handyMenuBar) private var menuBar
    func makeNSView(context: Context) -> RemoteWindowLink {
        RemoteWindowLink(remote: remote, menuBar: menuBar, workspace: workspace)
    }
    func updateNSView(_ view: RemoteWindowLink, context: Context) {
        view.bind(remote, menuBar: menuBar, workspace: workspace)
    }
}

/// Listen only to the exact window containing this Home. The weak list is used
/// for arranging our own windows, never for resolving an input destination.
final class RemoteWindowLink: NSView {
    private static let links = NSHashTable<RemoteWindowLink>.weakObjects()
    private weak var remote: Remote?

    private weak var menuBar: MacMenuBar?

    private weak var workspace: ControllerWorkspace?

    init(remote: Remote, menuBar: MacMenuBar? = nil, workspace: ControllerWorkspace? = nil) {
        self.remote = remote
        self.menuBar = menuBar
        self.workspace = workspace
        super.init(frame: .zero)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    func bind(_ target: Remote, menuBar: MacMenuBar?, workspace: ControllerWorkspace) {
        if let owner = window {
            if remote !== target && remote?.controllerWindow === owner { remote?.controllerWindow = nil }
            target.controllerWindow = owner
            workspace.window = owner
        }
        self.remote = target
        self.menuBar = menuBar
        self.workspace = workspace
    }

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
                if workspace?.window === previous { workspace?.window = nil }
            }
            if let window = next {
                workspace?.window = window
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
        guard let remote = workspace?.current.remote ?? remote, let owner = note.object as? NSWindow,
              owner === window, remote.controllerWindow === owner else { return }
        switch note.name {
        case NSWindow.didBecomeKeyNotification:
            menuBar?.becameKey(owner)
            if let workspace { workspace.windowActivity(true) }
            else { remote.refreshSavedHosts() }
        case NSWindow.didResignKeyNotification:
            if let workspace { workspace.windowActivity(false) }
            else { remote.releaseInputs() }
        case NSWindow.willEnterFullScreenNotification,
             NSWindow.willExitFullScreenNotification:
            remote.releaseInputs()
        case NSWindow.willCloseNotification:
            menuBar?.detach(owner)
            remote.controllerWindow = nil
            Self.links.remove(self)
            if let workspace {
                workspace.window = nil
                workspace.closeAll()
            } else {
                remote.clearComparisonSummary()
                remote.disconnect()
            }
        default: break
        }
    }

    /// Prefer the already authenticated desktop for a manual or saved
    /// destination. A new QR pairing must always verify its own fingerprint.
    static func focusDesktop(host: String, from current: Remote) -> Bool {
        for link in links.allObjects {
            guard let window = link.window, current.controllerWindow !== window else { continue }
            if let workspace = link.workspace, workspace.canSwitch,
               workspace.openExisting(host, mode: .desktop) {
                current.releaseInputs()
                if window.isMiniaturized { window.deminiaturize(nil) }
                window.makeKeyAndOrderFront(nil)
                return true
            }
            guard let target = link.remote, target !== current, target.ready, target.mode == .desktop,
                  target.savesBinding, target.selectedHost == host, target.controllerWindow === window else { continue }
            current.releaseInputs()
            if window.isMiniaturized { window.deminiaturize(nil) }
            window.makeKeyAndOrderFront(nil)
            return true
        }
        return false
    }

    static func tile(from current: Remote) -> Bool {
        guard let owner = current.controllerWindow, let screen = owner.screen else { return false }
        let panes = links.allObjects.compactMap { link -> (NSWindow, Remote)? in
            guard let target = link.remote, target.ready, let window = link.window,
                  target.controllerWindow === window, window.isVisible, window.attachedSheet == nil,
                  !window.styleMask.contains(.fullScreen) else { return nil }
            return (window, target)
        }.sorted { $0.0.windowNumber < $1.0.windowNumber }
        guard panes.count >= 2, !current.ready || panes.contains(where: { $0.0 === owner }) else { return false }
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
        (current.ready ? owner : panes[0].0).makeKeyAndOrderFront(nil)
        return true
    }
}

private struct ControllerMenu: View {
    @Environment(\.handySessions) private var workspace
    @Environment(\.openWindow) private var openWindow
    @State private var tileHelp = false
    let remote: Remote
    var body: some View {
        Menu {
            if let workspace { SessionMenuContents(workspace: workspace) }
            Button("新建独立连接窗口…") {
                remote.releaseInputs()
                openWindow(id: "controller", value: UUID())
            }
            Button("并排显示已连接的窗口") {
                tileHelp = !RemoteWindowLink.tile(from: remote)
            }
        } label: {
            Label("电脑", systemImage: "rectangle.on.rectangle")
        }
        .help("切换会话、连接其他电脑或并排查看窗口")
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

private extension PCHostVideoStatus {
    var lines: String {
        let media = [codec.map { kind -> String in
            switch kind {
            case .h264: return "H.264"
            case .jpeg: return "JPEG"
            case .png: return "图块"
            }
        }, fps.map { "\($0) 帧/秒" }].compactMap { $0 }.joined(separator: " · ")
        let detail: String
        switch reason {
        case .encodeFailed: detail = "视频编码失败 · 已回办公"
        case .decodeFailed: detail = "视频解码失败 · 已切换兼容画面"
        case .budgetLimited: detail = "正在按媒体限速发送"
        case .videoDisabled: detail = "视频已停用 · 使用办公图块"
        case .videoUnavailable: detail = "视频不可用 · 使用办公图块"
        case .office: detail = "使用办公图块"
        case .firstFrame: detail = "正在发送首屏预览"
        case .motionCost: detail = "大范围运动 · 切换视频"
        case .sparseMotion: detail = "稀疏变化 · 使用办公图块"
        case .videoPriority, .video: detail = "视频优先"
        case .auto: detail = PCStrategy.auto.title
        case .pointerBusy: detail = "其他设备正在拖拽，请稍后接管"
        case .still: detail = "画面静止 · 不重复发送"
        case .reset: detail = "正在恢复清晰画面"
        case .configured: detail = "配置已更新"
        case .waiting: detail = "正在等待画面变化"
        case nil: detail = ""
        }
        return "主机上次报告 " + [media, detail].filter { !$0.isEmpty }.joined(separator: "\n")
    }

    var warning: String? {
        switch reason {
        case .encodeFailed: return "主机编码失败，重连后可再试"
        case .decodeFailed: return "主机报告解码失败，重连后可再试"
        default: return nil
        }
    }
}

struct DesktopRateLabels {
    let hostVideo: String?
    let hostWarning: String?
    let policy: String?
    let throughput: String
    let transport: String?
    let frames: String?
    let download: String?
    let compactTraffic: String?
    let stackedTraffic: String?
    let pictureRate: String?
    let accepted: String?
    let spoken: String

    init(_ metrics: PCMetrics) {
        let status = metrics.requestedRate == nil ? nil : metrics.hostVideo
        hostVideo = status?.lines
        hostWarning = status?.warning
        if let requested = metrics.requestedStrategy {
            let reported = metrics.reportedStrategy.map { "主机报告" + $0.title } ?? "主机未报告策略"
            policy = "请求" + requested.title + " · " + reported
        } else { policy = nil }
        guard let rates = metrics.rates, rates.interval.isFinite, rates.interval > 0 else {
            throughput = "速率采样中…"
            transport = nil
            spoken = throughput
            frames = nil
            download = nil
            compactTraffic = nil
            stackedTraffic = nil
            pictureRate = nil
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
        transport = metrics.transport.rates.map { values in
            "上次传输层采样 ↓ \(bytes(values.received)) ↑ \(bytes(values.sent))"
        }
        let down = bytes(rates.receivedBytesPerSecond), up = bytes(rates.sentBytesPerSecond)
        throughput = "下行 \(down) · 上行 \(up)"
        download = down
        compactTraffic = "↓ \(down)   ↑ \(up)"
        stackedTraffic = "↓ \(down)\n↑ \(up)"
        if metrics.requestedRate != nil {
            let rate = "\(decimal(rates.pictureFPS)) 帧/秒"
            pictureRate = rate
            let label = "界面接收 " + rate
            accepted = label
            spoken = throughput + "，" + label
            frames = "其中画面 \(bytes(rates.mediaBytesPerSecond))\n" +
                "解码 \(decimal(rates.decodedFPS)) 帧/秒 · " + label +
                (rates.cursorOnlyFrames > 0
                    ? "\n另有仅光标 \(decimal(Double(rates.cursorOnlyFrames) / rates.interval)) 次/秒" : "")
        } else {
            spoken = throughput
            pictureRate = nil
            accepted = nil
            frames = nil
        }
    }
}

struct DesktopTimingLabels {
    let network: String
    let pictureRTT: String?
    let processing: String
    let actions: String?
    private let sample: PCSessionRates.Video?
    private let avoidedConversions: Int

    // Format only for expanded diagnostics. The floating signal uses the RTT alone.
    var video: String? {
        guard let sample else { return nil }
        func cost(_ ms: Double) -> String {
            ms < 0.05 ? "<0.1 ms" : String(format: "%.1f ms", locale: Locale(identifier: "en_US_POSIX"), ms)
        }
        let result = "H.264 \(sample.samples) 帧均值 · 解码 \(cost(sample.decodeMS)) · 转色 \(cost(sample.conversionMS))"
        return avoidedConversions > 0 ? result + "\n合并画面，省去 \(avoidedConversions) 次转色" : result
    }

    init(_ metrics: PCMetrics, splitInput: Bool) {
        func time(_ ms: Double?) -> String {
            guard let ms, ms.isFinite, ms >= 0 else { return "—" }
            if ms < 1 { return "<1 ms" }
            return String(format: "%.0f ms", locale: Locale(identifier: "en_US_POSIX"), ms)
        }
        let primary = time(metrics.transport.primaryMS)
        pictureRTT = primary == "—" ? nil : "画面 TCP 往返 \(primary)"
        network = splitInput ? "TCP 往返 · 画面 \(primary) · 输入 \(time(metrics.transport.inputMS))"
                             : "TCP 往返 \(primary)"
        let encoded = metrics.reportedEncodeMS.map { "\($0) ms" } ?? "—"
        sample = metrics.requestedRate == nil || metrics.videoFallback ? nil : metrics.rates?.video
        avoidedConversions = metrics.rates?.avoidedVideoConversions ?? 0
        let local = metrics.codec == "H.264" ? "最近一帧处理" : "解码"
        processing = "编码 \(encoded) · \(local) \(metrics.decodeMS) ms"
        let value = metrics.feedback
        if metrics.requestedRate != nil, value.count > 0 {
            actions = "本机操作至界面收到新画面（估算）\n" +
                "左键 \(time(value[.left])) · 右键 \(time(value[.right]))\n" +
                "键盘 \(time(value[.typing])) · 滚动 \(time(value[.scroll]))"
        } else { actions = nil }
    }
}

extension PCStrategy {
    #if os(iOS)
    static var ordered: [PCStrategy] { [.office, .auto, .video] }
    #else
    static var ordered: [PCStrategy] { [.auto, .office, .video] }
    #endif
    var title: String {
        switch self {
        #if os(iOS)
        case .auto: return "自动均衡"
        case .office: return "办公优先"
        #else
        case .auto: return "自动平衡"
        case .office: return "办公清晰"
        #endif
        case .video: return "视频优先"
        }
    }
}

struct SessionPictureOptions: View {
    @ObservedObject var remote: Remote
    let generation: UUID
    var showRate = true

    var body: some View {
        if let warning = remote.activeRateLabels?.hostWarning, remote.metrics?.videoFallback != true {
            Text(verbatim: warning).accessibilityIdentifier("desktop.hostVideoWarning")
        }
        if remote.canChangeDisplayRate {
            if remote.canChangeDisplayStrategy && remote.displayRate.rawValue >= 1024 {
                Picker("画面策略", selection: Binding(get: { remote.strategy }, set: {
                    remote.changeDisplayStrategy($0, generation: generation)
                })) {
                    ForEach(PCStrategy.ordered, id: \.self) { value in
                        Text(verbatim: value.title).tag(value)
                    }
                }
                .accessibilityIdentifier("desktop.strategy")
            } else if remote.displayRate.rawValue < 1024 {
                Text("低于 1024 kbps 时使用\(PCStrategy.office.title)")
            } else if remote.metrics?.videoFallback == true {
                Text("视频已回退，重新连接后可再试")
            } else if remote.strategy == .office {
                Text("播放视频请在连接前改选\(PCStrategy.auto.title)或视频优先")
            } else if showRate {
                Text("当前连接仅能调整流量上限")
            }
            if showRate {
                Picker("画面流量上限", selection: Binding(get: { remote.displayRate }, set: {
                    remote.changeDisplayRate($0, generation: generation)
                })) {
                    ForEach(PCDisplayRate.allCases, id: \.self) { rate in
                        Text(verbatim: "\(rate.rawValue) kbps").tag(rate)
                    }
                }
            }
        } else if remote.waitingForDisplay {
            Text("等待新画面")
        } else if remote.features?.canReconfigure != true {
            Text("画面选项需在连接前设置")
        }
    }
}

#if os(iOS)
/// Count distinct layer assignments at refresh boundaries. This measures
/// the app's output, not the compositor or the physical panel.
struct VideoLayerRate {
    struct Reading {
        let framesPerSecond: Double
        let longestGapMS: Double
        var wait = Wait()
    }

    /// Count only pictures held for a later tick, independently of frame ACKs.
    struct Wait {
        var completed = 0
        var replaced = 0
        var longestMS = 0.0

        var summary: String? {
            guard completed > 0 else { return replaced > 0 ? "等刷新时替换 \(replaced) 帧" : nil }
            return String(format: "等刷新 %d 帧 · 最长 %.1f ms · 替换 %d 帧",
                          locale: Locale(identifier: "en_US_POSIX"), completed, longestMS, replaced)
        }
    }

    private(set) var restarted = false
    private var start: CFTimeInterval = 0
    private var lastTick: CFTimeInterval?
    private var lastChange: CFTimeInterval = 0
    private var previous: UInt = 0
    private var changes = 0
    private var longest: CFTimeInterval = 0

    mutating func observe(_ serial: UInt, at now: CFTimeInterval) -> Reading? {
        defer {
            lastTick = now
            previous = serial
        }
        restarted = false
        guard let tick = lastTick, now > tick, now - tick <= 0.10 else {
            restarted = true
            start = now
            lastChange = now
            changes = 0
            longest = 0
            return nil
        }
        longest = max(longest, now - lastChange)
        if previous != serial {
            changes += 1
            lastChange = now
        }
        let elapsed = now - start
        guard elapsed >= 1 else { return nil }
        let result = Reading(framesPerSecond: Double(changes) / elapsed, longestGapMS: longest * 1000)
        start = now
        changes = 0
        longest = 0
        return result
    }
}

/// When a second video image arrives just before the same refresh, keep
/// the first one visible through the boundary. Never build a playback queue.
struct VideoRefresh<Value> {
    private var next: CFTimeInterval?
    private var sixtyHz = false

    func remainingUS(at now: CFTimeInterval) -> Int? {
        guard sixtyHz, let next, (0...1.0/60).contains(next - now) else { return nil }
        return Int((next - now) * 1e6)
    }

    private var painted = false
    private var flushedAtTick = false
    private var pending: (value: Value, at: CFTimeInterval)?
    private var wait = VideoLayerRate.Wait()

    mutating func takeWait() -> VideoLayerRate.Wait {
        defer { wait = .init() }
        return wait
    }

    mutating func submit(_ value: Value, at now: CFTimeInterval, immediate: Bool = false) -> Value? {
        if pending != nil { wait.replaced += 1 }
        // Once the previous pair has been separated, give the next
        // complete picture the current refresh if there is time. Holding
        // every arrival near the edge adds a whole tick indefinitely.
        let margin = flushedAtTick ? 0.0015 : 0.005
        if !immediate, painted, let next, (0...margin).contains(next - now) {
            pending = (value, now)
            return nil
        }
        pending = nil
        painted = true
        return value
    }

    mutating func tick(at now: CFTimeInterval, interval: CFTimeInterval) -> Value? {
        // A throttled or paused screen must not stall the connection.
        let stable = next.map { abs($0 - now) < 0.003 } ?? false
        sixtyHz = stable && (0.016...0.0173).contains(interval)
        next = (0.006...0.019).contains(interval) ? now + interval : nil
        painted = pending != nil
        flushedAtTick = painted
        guard let item = pending else { return nil }
        pending = nil
        if (0...0.10).contains(now - item.at) {
            wait.completed += 1
            wait.longestMS = max(wait.longestMS, (now - item.at) * 1000)
        }
        return item.value
    }
}

/// The layer subscribes on the main actor. SwiftUI owns fit, zoom and clipping.
private struct DesktopBitmap: UIViewRepresentable {
    let frames: RemoteDisplayFrames
    let width, height: Int

    final class Canvas: UIView {
        private weak var source: RemoteDisplayFrames?
        private var size: CGSize = .zero
        private var watch: AnyCancellable?

        @MainActor private final class Pulse: NSObject {
            weak var canvas: Canvas?
            @objc func tick(_ link: CADisplayLink) {
                guard let canvas else { return link.invalidate() }
                canvas.refresh(link)
            }
        }

        private var clock: CADisplayLink?
        private var pacing = VideoRefresh<CGImage>()
        private var observed = VideoLayerRate()
        private var paintSerial: UInt = 0
        private var lastVideo: CFTimeInterval = 0
        private var pointer: CGPoint?

        private func stopClock() {
            clock?.invalidate()
            clock = nil
            pacing = VideoRefresh()
            observed = VideoLayerRate()
            source?.layerReading = nil
            lastVideo = 0
        }

        private func refresh(_ link: CADisplayLink) {
            guard clock === link else { return }
            let now = CACurrentMediaTime()
            if var sample = observed.observe(paintSerial, at: now) {
                sample.wait = pacing.takeWait()
                source?.layerReading = sample
            } else if observed.restarted {
                _ = pacing.takeWait()
                source?.layerReading = nil
            }
            if let image = pacing.tick(at: now, interval: link.targetTimestamp - link.timestamp) {
                paint(image)
            }
            if now - lastVideo > 0.10 { stopClock() }
        }

        private func paint(_ image: CGImage) {
            guard (layer.contents as AnyObject?) !== image else { return }
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            layer.contents = image
            paintSerial &+= 1
            CATransaction.commit()
        }

        private func show(_ frame: PCFrame) {
            let position = frame.visible ? CGPoint(x: frame.x, y: frame.y) : nil
            defer { pointer = position }
            // Input feedback, bitmap patches, and the first frame after a
            // change of canvas supersede any queued video image immediately.
            guard frame.isVideoPicture, window != nil else {
                stopClock()
                return paint(frame.image)
            }
            let now = CACurrentMediaTime()
            if clock == nil, lastVideo > 0, now - lastVideo < 0.04 {
                let pulse = Pulse()
                pulse.canvas = self
                let link = CADisplayLink(target: pulse, selector: #selector(Pulse.tick(_:)))
                clock = link
                link.add(to: .main, forMode: .common)
            }
            lastVideo = now
            if let wait = pacing.remainingUS(at: now) { source?.refresh = (frame.sequence, wait) }
            if let image = pacing.submit(frame.image, at: now, immediate: pointer != position) { paint(image) }
        }

        override func didMoveToWindow() {
            super.didMoveToWindow()
            if window == nil {
                stopClock()
            } else if let frame = source?.frame, size == CGSize(width: frame.image.width, height: frame.image.height) {
                paint(frame.image)
            }
        }

        func bind(_ frames: RemoteDisplayFrames, width: Int, height: Int) {
            let next = CGSize(width: width, height: height)
            guard frames !== source || size != next else { return }
            detach()
            source = frames
            size = next
            watch = frames.updates.sink { [weak self] frame in
                guard let self else { return }
                // Never place a post-resize image in the previous input bounds.
                guard let frame, frame.image.width == width, frame.image.height == height else {
                    self.stopClock()
                    self.pointer = nil
                    self.layer.contents = nil
                    return
                }
                self.show(frame)
            }
        }

        func detach() {
            stopClock()
            pointer = nil
            watch?.cancel()
            watch = nil
            source = nil
            layer.contents = nil
        }
    }

    func makeUIView(context: Context) -> Canvas {
        let view = Canvas(frame: .zero)
        view.isUserInteractionEnabled = false
        view.accessibilityElementsHidden = true
        view.layer.contentsGravity = .resize
        return view
    }

    func updateUIView(_ view: Canvas, context: Context) {
        view.bind(frames, width: width, height: height)
    }

    static func dismantleUIView(_ view: Canvas, coordinator: ()) { view.detach() }
}

/// The cursor can move locally between pictures. Keep it above the complete
/// viewport so its outline is not cut off at a letterboxed desktop edge.
struct MobileDesktopPointer: UIViewRepresentable {
    let frames: RemoteDisplayFrames
    let width, height: Int
    let stretch: Bool
    let zoom: DesktopZoom
    let size: PCMobilePointerSize

    final class Canvas: UIView {
        private weak var source: RemoteDisplayFrames?
        private var watch: AnyCancellable?
        private var width = 0, height = 0
        private var stretch = false
        private var zoom = DesktopZoom()
        private var viewport: DesktopViewport?
        private var size: PCMobilePointerSize?
        private(set) var pointer: CALayer?

        override func layoutSubviews() {
            super.layoutSubviews()
            layoutPointer()
        }

        override func didMoveToWindow() {
            super.didMoveToWindow()
            layoutPointer()
        }

        private func layoutPointer() {
            viewport = DesktopViewport(desktopWidth: width, desktopHeight: height,
                                       in: bounds, stretch: stretch, zoom: zoom)
            updatePosition()
        }

        private func updatePosition() {
            guard let pointer else { return }
            var tip: CGPoint?
            if window != nil, let source, let frame = source.frame,
               frame.image.width == width, frame.image.height == height, let pixel = source.pointer {
                tip = viewport?.position(x: pixel.x, y: pixel.y)
            }
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            if let tip { pointer.position = tip }
            pointer.isHidden = tip == nil
            CATransaction.commit()
        }

        func bind(_ input: MobileDesktopPointer, scale: CGFloat) {
            if source !== input.frames {
                watch?.cancel()
                source = input.frames
                watch = input.frames.pointerUpdates.sink { [weak self] in self?.updatePosition() }
            }
            if size != input.size {
                pointer?.removeFromSuperlayer()
                let next = DesktopPointer.makeMobileLayer(size: input.size)
                layer.addSublayer(next)
                pointer = next
                size = input.size
            }
            if pointer?.contentsScale != scale {
                pointer?.contentsScale = scale
                pointer?.sublayers?.forEach { $0.contentsScale = scale }
            }
            width = input.width
            height = input.height
            stretch = input.stretch
            zoom = input.zoom
            layoutPointer()
        }

        func detach() {
            watch?.cancel()
            watch = nil
            source = nil
            updatePosition()
        }
    }

    func makeUIView(context: Context) -> Canvas {
        let view = Canvas(frame: .zero)
        view.isUserInteractionEnabled = false
        view.accessibilityElementsHidden = true
        view.backgroundColor = .clear
        view.clipsToBounds = true
        return view
    }

    func updateUIView(_ view: Canvas, context: Context) {
        view.bind(self, scale: context.environment.displayScale)
    }

    static func dismantleUIView(_ view: Canvas, coordinator: ()) { view.detach() }
}
#elseif os(macOS)
/// One viewport and one subscription keep the image and the pointer in the
/// same transaction without rebuilding the SwiftUI layout as the mouse moves.
struct DesktopBitmap: NSViewRepresentable {
    let frames: RemoteDisplayFrames
    let width, height: Int
    let stretch: Bool
    let zoom: DesktopZoom
    let showPointer: Bool

    final class Canvas: NSView {
        private weak var source: RemoteDisplayFrames?
        private var width = 0, height = 0
        private var stretch = false, showPointer = false
        private var zoom = DesktopZoom()
        private var watch: AnyCancellable?
        private var viewport: DesktopViewport?
        let bitmap = CALayer()
        let pointer = DesktopPointer.makeMacLayer()

        override init(frame: NSRect) {
            super.init(frame: frame)
            let surface = CALayer()
            clipsToBounds = true
            surface.backgroundColor = NSColor.black.cgColor
            bitmap.contentsGravity = .resize
            surface.addSublayer(bitmap)
            surface.addSublayer(pointer)
            // Install a hosted layer before opting into layer support.
            layer = surface
            wantsLayer = true
            setAccessibilityElement(false)
        }

        @available(*, unavailable)
        required init?(coder: NSCoder) { fatalError() }

        override func hitTest(_ point: NSPoint) -> NSView? { nil }

        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            layoutDesktop()
        }

        override func viewDidChangeBackingProperties() {
            super.viewDidChangeBackingProperties()
            layoutDesktop()
        }

        override func layout() {
            super.layout()
            layoutDesktop()
        }

        private func layoutDesktop() {
            viewport = DesktopViewport(desktopWidth: width, desktopHeight: height,
                                       in: bounds, stretch: stretch, zoom: zoom)
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            if let rect = viewport?.rect {
                bitmap.frame = CGRect(x: rect.minX, y: bounds.height - rect.maxY,
                                      width: rect.width, height: rect.height)
            }
            let scale = window?.backingScaleFactor ?? 1
            pointer.contentsScale = scale
            pointer.sublayers?.forEach { $0.contentsScale = scale }
            show(source?.frame)
            CATransaction.commit()
        }

        private func show(_ frame: PCFrame?) {
            var image: CGImage?
            var tip: CGPoint?
            if window != nil, let viewport, let frame,
               frame.image.width == width, frame.image.height == height {
                image = frame.image
                if showPointer, frame.visible, let point = viewport.position(x: frame.x, y: frame.y) {
                    tip = CGPoint(x: point.x, y: bounds.height - point.y)
                }
            }
            // Clear synchronously on resize or disconnect. Never paint
            // a new desktop in the previous desktop's input coordinates.
            let changed = (bitmap.contents as AnyObject?) !== image
            let moved = tip != nil && pointer.position != tip
            let hidden = tip == nil
            guard changed || moved || pointer.isHidden != hidden else { return }
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            if changed { bitmap.contents = image }
            if moved, let tip { pointer.position = tip }
            if pointer.isHidden != hidden { pointer.isHidden = hidden }
            CATransaction.commit()
        }

        func bind(_ frames: RemoteDisplayFrames, width: Int, height: Int,
                  stretch: Bool = false, zoom: DesktopZoom = DesktopZoom(), showPointer: Bool = true) {
            let rebind = source !== frames
            guard rebind || self.width != width || self.height != height || self.stretch != stretch ||
                self.zoom != zoom || self.showPointer != showPointer else { return }
            if rebind { detach() }
            source = frames
            self.width = width
            self.height = height
            self.stretch = stretch
            self.zoom = zoom
            self.showPointer = showPointer
            layoutDesktop()
            if rebind {
                watch = frames.updates.sink { [weak self] frame in self?.show(frame) }
            }
        }

        func detach() {
            watch?.cancel()
            watch = nil
            source = nil
            show(nil)
        }
    }

    func makeNSView(context: Context) -> Canvas { Canvas(frame: .zero) }

    func updateNSView(_ view: Canvas, context: Context) {
        view.bind(frames, width: width, height: height, stretch: stretch, zoom: zoom, showPointer: showPointer)
    }

    static func dismantleNSView(_ view: Canvas, coordinator: ()) { view.detach() }
}
#endif

struct LiveDesktop: View {
    @ObservedObject var frames: RemoteDisplayFrames
    let stretch: Bool
    let zoom: DesktopZoom
    let pointerSize: PCMobilePointerSize
    let showPointer: Bool

    var body: some View {
        if let frame = frames.frame {
            #if os(macOS)
            DesktopBitmap(frames: frames, width: frame.image.width, height: frame.image.height,
                          stretch: stretch, zoom: zoom, showPointer: showPointer)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            #else
            OfficeDisplaySurface(width: frame.image.width, height: frame.image.height,
                                 stretch: stretch, zoom: zoom) {
                DesktopBitmap(frames: frames, width: frame.image.width, height: frame.image.height)
            }
            .overlay {
                if showPointer {
                    MobileDesktopPointer(frames: frames, width: frame.image.width, height: frame.image.height,
                                         stretch: stretch, zoom: zoom, size: pointerSize)
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                }
            }
            #endif
        }
    }
}

/// Keep the previous viewport in the same Desktop view. The still has
/// no touch canvas, keyboard responder, video acknowledgement or frame timer.
struct PausedDesktop: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State var revealing = false
    let picture: Remote.PausedPicture
    let stretch: Bool
    let cancel: () -> Void

    var body: some View {
        ZStack(alignment: .top) {
            OfficeDisplaySurface(width: picture.image.width, height: picture.image.height,
                                 cursor: nil, stretch: stretch, zoom: picture.zoom, pointerSize: .standard) {
                Image(decorative: picture.image, scale: 1).resizable()
            }
            .privacySensitive().allowsHitTesting(false).accessibilityHidden(true)
            Color.black.opacity(revealing ? 0.14 : 0).allowsHitTesting(false)
            HStack(spacing: 10) {
                ProgressView().tint(.white)
                Text("正在恢复桌面").font(.subheadline.weight(.medium))
                Divider().frame(height: 16)
                Button("取消", action: cancel).frame(minWidth: 44, minHeight: 44)
                    .accessibilityLabel("取消恢复并断开")
            }
            .padding(.horizontal, 16).background(Color.black.opacity(0.8), in: Capsule())
            .foregroundStyle(.white).buttonStyle(.plain)
            .measuredForLayoutCheck("resumeWaiting")
            .padding(.top, 12).opacity(revealing ? 1 : 0).allowsHitTesting(revealing)
        }
        .task {
            // A quick foreground refresh can finish before any HUD is necessary.
            do { try await Task.sleep(nanoseconds: 140_000_000) } catch { return }
            withAnimation(HandyMotion.selection(reduceMotion)) { revealing = true }
        }
        .accessibilityIdentifier("desktop.resuming")
    }
}

struct Desktop: View {
    @Environment(\.handySessions) private var workspace
    #if os(iOS)
    @AppStorage(KeyboardOptions.windowsKey) private var windowsSize = WindowsKeyboardSize.tkl86
    @State private var controlsMounted = false
    private var showTools: Bool { controlsMounted || !remote.mode.displays }
    #else
    private let showTools = true
    #endif
    @ObservedObject var remote: Remote
    @State private var draft = ""
    @State private var draftHint = ""
    #if os(iOS)
    @State var floatingExpanded = false
    @State private var railSelection: TabletRailPage?
    @State var signalOpen = false
    @State private var compatibilityBounds: CGRect?
    @State private var showDraft = false
    @Environment(\.sizeCategory) private var textSize
    @State private var draftRequest: UUID?
    @FocusState private var draftFocused: Bool
    #endif
    @State var expanded = true
    @State var floatingPlacement = PCFloatingPlacement()
    @AppStorage("handy.mobile.showHardware") private var physicalVisible = false
    @State private var showInputHelp = false
    @State private var stats = false
    @State private var pad = false
    @State private var stretch = false
    var keyPreferences = PhysicalKeyPreferences()
    #if os(macOS)
    @State private var physicalOverride: Bool?
    @State private var editingLayout: PhysicalKeyEditor.Destination?
    @State private var keyboardRequest: UInt = 0
    private var macTarget: Bool { remote.features?.macOS == true }
    private var physicalKeys: Bool { physicalOverride ?? (!macTarget || !keyboardLayout.changed.isEmpty) }
    private var keyboardLayout: PCKeyLayout { keyPreferences[macTarget ? .mac : .windows] }
    @State private var quickRight = false
    @State private var oneKeyRequest: UInt = 0
    @State private var inputHint = ""
    @State private var rightTiming = ""
    @State private var typing = false
    @State private var toolLabels = SessionToolLabel(width: 0)
    #endif

    #if HANDY_ENTRY_CHECK && (os(macOS) || targetEnvironment(macCatalyst))
    var checkMobileLayout = false
    #if targetEnvironment(macCatalyst)
    mutating func showLayoutStatistics() { _stats = State(initialValue: true) }
    #endif
    #endif

    var body: some View {
        #if HANDY_ENTRY_CHECK && (os(macOS) || targetEnvironment(macCatalyst))
        if checkMobileLayout {
            MobileControls(remote: remote, stretch: $stretch, statistics: { statistics },
                           textSender: { textSender }, expanded: .constant(true),
                           showStatistics: .constant(true), showPad: .constant(true), showDraft: .constant(false),
                           placement: $floatingPlacement, physicalVisible: $physicalVisible)
        } else { content }
        #else
        content
        #endif
    }

    #if os(iOS)
    private func mobileStage(_ size: CGSize) -> PCMobileStage? {
        guard remote.keyboardDock != .computer, !remote.keyboardDock.localEditor,
              !stats, !pad, !showDraft, !draftFocused, textSize <= .extraLarge, !remote.isTemporary,
              remote.fileTarget == nil, remote.actionToken == nil, !remote.adjustingZoom,
              let image = remote.frame?.image else { return nil }
        let interactive = remote.canInput && remote.mode == .desktop
        let floating = remote.floatingControls && PCMobileStage.supportsFloating(size)
        // Split streams have a valid picture before input is attached.
        // Keep the tablet chrome stable without enabling pointer events.
        guard interactive || (floating && remote.mode.displays) else { return nil }
        return PCMobileStage(size: size, width: image.width, height: image.height,
                             expanded: floating ? floatingExpanded : expanded,
                             allowPortrait: !stretch && remote.mobilePointing == .mouse,
                             floating: floating, interactive: interactive,
                             placement: floatingPlacement, physical: physicalVisible)
    }

    private func canUseLowerBand(_ size: CGSize) -> Bool {
        guard !stretch, remote.desktopZoom == DesktopZoom(), let image = remote.frame?.image,
              image.width > 0 else { return false }
        let fitHeight = size.width * CGFloat(image.height) / CGFloat(image.width)
        return size.height - fitHeight >= 2 * DirectTypingPanel.height
    }
    #endif

    private var content: some View {
        #if os(iOS)
        let generation = remote.inputGeneration
        let dock = remote.keyboardDock
        let editor = remote.keyboardEditorID
        return GeometryReader { area in
            let compact = remote.features?.macOS == false && windowsSize == .compact72
            let computerHeight = dock.showsComputer ? DesktopComputerKeyboard.height(in: area.size, compact: compact) : 0
            let parked = dock == .bar || dock == .collapsed
            let bar = parked || dock.showsComputer ? DirectTypingPanel.height : 0
            let height = max(0, area.size.height - computerHeight - bar)
            let stage = mobileStage(CGSize(width: area.size.width, height: height))
            // Both states use a single viewport. Where the width-fitted
            // desktop already has a black band, put the row in that band.
            let lowerBand = parked && stage?.floating == true && canUseLowerBand(area.size)
            let underlap = lowerBand ? bar : 0
            let blocked = CGRect(x: 0, y: height, width: dock == .bar ? area.size.width : 44, height: bar)
            VStack(spacing: 0) {
                desktop(stage: stage, shortcutHandle: lowerBand ? blocked : nil, toolsInset: underlap)
                    .frame(width: area.size.width, height: height + underlap)
                    .frame(height: height + (parked ? bar : 0), alignment: .top)
                    .background(Color.black)
                    .overlay(alignment: .bottomLeading) {
                        // Swap hit targets immediately. Animating removal of a
                        // full-width bar leaves an invisible control over the desktop.
                        if dock == .collapsed {
                            KeyboardBarHandle(remote: remote, generation: generation, folded: true)
                                .modifier(HandyReveal())
                        } else if dock == .bar {
                            DesktopKeyboardBar(remote: remote, generation: generation)
                                .id(generation).modifier(HandyReveal())
                                .measuredForLayoutCheck("restingBar")
                        }
                    }
                if dock.showsComputer {
                    DesktopKeyboardBar(remote: remote, generation: generation)
                        .id(generation)
                        .measuredForLayoutCheck("restingBar")
                    DesktopComputerKeyboard(remote: remote, generation: generation)
                        .frame(height: computerHeight).id(remote.keyboardSurfaceID)
                }
            }
        }
        .sheet(isPresented: Binding(get: { remote.keyboardDock == .appearance }, set: { open in
            if !open { remote.dismissKeyboardEditor(editor) }
        })) {
            NavigationView {
                KeyboardSettings(mac: remote.features?.macOS == true)
                    .toolbar {
                        ToolbarItem(placement: .confirmationAction) {
                            Button("完成") { remote.dismissKeyboardEditor(editor) }
                        }
                    }
            }
            .navigationViewStyle(.stack)
        }
        .shortcutButtonEditor(isPresented: Binding(get: { remote.keyboardDock == .editing }, set: { open in
            if !open { remote.dismissKeyboardEditor(editor) }
        }), target: remote.features?.macOS == true ? .mac : .windows)
        #else
        desktop(stage: nil)
        #endif
    }

    private var waitingMessage: some View {
        Text(remote.waitingForDisplay ? "正在等待新画面…" : remote.mode.rawValue)
            .foregroundStyle(.white).frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private func desktop(stage: PCMobileStage?, shortcutHandle: CGRect? = nil, toolsInset: CGFloat = 0) -> some View {
        #if os(iOS)
        // A SwiftUI tap gesture alone cannot exclude the underlying UIKit
        // view from hit testing. Temporarily reserve the whole desktop.
        let panelOpen = stage?.floating == true && (signalOpen || (floatingExpanded && railSelection != nil))
        let reserved = panelOpen ? CGRect.infinite : (stage?.reservedTouches ?? compatibilityBounds)
        #endif
        let portrait = stage?.portrait
        // Both floating corners own their contacts only while visible.
        let signal = stage?.floatingGroup
        return ZStack(alignment: .topTrailing) {
            if let frame = remote.frame {
                LiveDesktop(frames: remote.displayFrames, stretch: stretch, zoom: remote.desktopZoom,
                            pointerSize: remote.pointerSize, showPointer: remote.showPointer)
                #if os(iOS)
                .padding(.top, stage?.media.minY ?? 0)
                .padding(.bottom, remote.typingDirectly ? DirectTypingPanel.height :
                            (portrait.map { $0.dock.maxY - $0.media.maxY } ?? 0))
                .background(Color.black)
                #endif
                #if os(macOS)
                .allowsHitTesting(false)
                #endif
                #if os(iOS)
                if showTools && (remote.adjustingZoom || remote.mode == .view) {
                    let generation = remote.inputGeneration
                    let editing = remote.adjustingZoom
                    LocalZoomSurface(width: frame.image.width, height: frame.image.height,
                                     stretch: stretch, zoom: remote.desktopZoom,
                                     reservedTouches: reserved, signal: signal,
                                     disconnect: stage?.floatingDisconnect) { zoom in
                        if editing { remote.updateZoom(zoom, generation: generation) }
                        else { remote.zoomFromTouch(zoom, generation: generation) }
                    }
                    .id(generation)
                    .accessibilityLabel("本机浏览，单指平移，双指缩放")
                }
                #endif
                if showTools && remote.desktopPointerEnabled && remote.mode == .desktop && remote.actionToken == nil && remote.fileTarget == nil {
                    #if os(iOS)
                    let generation = remote.inputGeneration
                    let mouse = remote.mobilePointing == .mouse
                    MobileTouchSurface(surface: .desktop(width: frame.image.width, height: frame.image.height, stretch: stretch),
                                       macTarget: remote.features?.macOS, zoom: remote.desktopZoom,
                                       relativeTouches: mouse, media: stage?.touchMedia,
                                       reservedTouches: reserved, signal: signal,
                                       disconnect: stage?.floatingDisconnect, shortcutHandle: shortcutHandle,
                                       inputGeneration: generation,
                                       zoomChanged: { remote.zoomFromTouch($0, generation: generation) },
                                       send: remote.typingWithPointer ? remote.typingPointer : remote.routedInput)
                        .padding(.top, stage?.touchTop ?? 0)
                        .padding(.bottom, remote.typingDirectly ? DirectTypingPanel.height :
                                    (portrait.map { $0.dock.maxY - $0.keys.minY } ?? 0))
                        .accessibilityLabel(mouse ? "鼠标，单指移动，按稳再拖动，双指轻点右击或滚动，捏合缩放" :
                                                   "直接触摸，轻点单击，单指拖动，双指滚动")
                    #else
                    let generation = remote.inputGeneration
                    PointerSurface(width: frame.image.width, height: frame.image.height,
                                   macTarget: remote.features?.macOS,
                                   command: .system, layout: physicalKeys ? keyboardLayout : PCKeyLayout(),
                                   keyboardRequest: keyboardRequest,
                                   canFocus: { [weak remote] in remote?.canFocusDesktop(generation: generation) == true },
                                   physical: physicalKeys, keyboardEnabled: !remote.isTemporary && remote.fileTarget == nil,
                                   quickRight: quickRight && !remote.isTemporary, oneKeyRequest: oneKeyRequest,
                                   inputHint: { if generation == remote.inputGeneration { inputHint = $0 } },
                                   rightTiming: { if generation == remote.inputGeneration { rightTiming = $0 } },
                                   focus: { if generation == remote.inputGeneration { typing = $0 } },
                                   desktopPaste: { remote.prepareDesktopPaste(generation: generation, completion: $0) },
                                   send: remote.routedInput)
                        .id(remote.inputGeneration)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                    #endif
                }
            } else {
                Color.black.ignoresSafeArea()
                if let picture = remote.pausedPicture {
                    PausedDesktop(picture: picture, stretch: stretch) { remote.disconnect() }
                } else {
                    waitingMessage
                }
            }
            #if os(iOS)
            if remote.pausedPicture != nil {
                // The restored scene owns no input until a fresh frame arrives.
                EmptyView()
            } else if showTools && remote.keyboardDock != .computer && !remote.keyboardDock.localEditor {
                MobileControls(remote: remote, stretch: $stretch, statistics: { statistics }, textSender: { textSender },
                               focusDraft: { draftRequest = $0 }, editingDraft: draftFocused,
                               expanded: stage?.floating == true ? $floatingExpanded : $expanded,
                               showStatistics: $stats, showPad: $pad,
                               showDraft: $showDraft, placement: $floatingPlacement, physicalVisible: $physicalVisible,
                               portrait: portrait, tabletBar: stage?.tablet == true,
                               floating: stage?.floating == true, railSelection: $railSelection, signalPanel: $signalOpen)
                    .padding(.bottom, toolsInset)
            } else if !showTools {
                Color.clear.allowsHitTesting(false)
                    .task {
                        // Give the first bitmap a refresh interval before SwiftUI
                        // lays out menus. The image stream keeps running. Mount
                        // controls and touch targets together to avoid tap-through.
                        do { try await Task.sleep(nanoseconds: 1_000_000_000 / 60) }
                        catch { return }
                        if !Task.isCancelled { controlsMounted = true }
                    }
            }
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
                    Text(verbatim: remote.deviceLabel())
                        .font(.caption.bold()).lineLimit(1).truncationMode(.middle)
                        .frame(maxWidth: 275, alignment: .trailing).privacySensitive()
                        .measuredForLayoutCheck("header.target")
                }
                .controlSize(.small)
                .buttonStyle(.borderless)
                .measuredForLayoutCheck("macSessionHeader")
                HStack(spacing: 5) {
                    if remote.isGuest {
                        Text("临时邀请").font(.caption.bold()).foregroundStyle(.secondary)
                    }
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
                        if remote.offersMicrophone && !remote.microphone.active {
                            RemoteMicrophoneControl(remote: remote, compact: true)
                                .help("向当前电脑的 Handy 麦克风发送声音，切换电脑后自动静音")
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
                } else if expanded && remote.waitingForDisplay && remote.pausedPicture == nil {
                    Label("等待新画面", systemImage: "clock").font(.caption)
                        .accessibilityIdentifier("desktop.waitingForDisplay")
                } else if expanded && remote.mode.displays && !remote.canInput && remote.pausedPicture == nil {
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
                                if typing {
                                    Label(physicalKeys ? physicalHint : "本地输入 · ⌘. 退出", systemImage: "keyboard")
                                } else {
                                    Button("启用键盘") { keyboardRequest &+= 1 }
                                        .accessibilityIdentifier("desktop.focusKeyboard")
                                }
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
                        } else {
                            let generation = remote.inputGeneration
                            MacKeyboard(command: .system, layout: keyboardLayout, macHost: mac,
                                        canFocus: { [weak remote] in
                                            remote?.canFocusDesktop(generation: generation, mode: .control) == true
                                        }, send: remote.routedInput)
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
        #if os(iOS)
        .coordinateSpace(name: "desktopTools")
        .onPreferenceChange(CompatibilityPanelBounds.self) { compatibilityBounds = $0 }
        .background {
            if remote.mode == .desktop, remote.canInput, !remote.isTemporary, !showDraft,
               !draftFocused, !remote.keyboardDock.localEditor, remote.fileTarget == nil, remote.actionToken == nil {
                let mac = remote.features?.macOS == true
                let keys = keyPreferences[mac ? .mac : .windows].controlEditingKeys(mac: mac)
                let send = remote.routedInput
                if keys["c"] == .copy {
                    Button("远端复制") { PCKeys.chord(RemoteEditingKey.copy.codes(mac: false)).forEach(send) }
                        .keyboardShortcut("c", modifiers: .control)
                        .frame(width: 0, height: 0).clipped().accessibilityHidden(true)
                }
                if keys["x"] == .cut {
                    Button("远端剪切") { PCKeys.chord(RemoteEditingKey.cut.codes(mac: false)).forEach(send) }
                        .keyboardShortcut("x", modifiers: .control)
                        .frame(width: 0, height: 0).clipped().accessibilityHidden(true)
                }
                if keys["v"] == .paste {
                    Button("粘贴", action: remote.routedPaste)
                        .keyboardShortcut("v", modifiers: .control)
                        .frame(width: 0, height: 0).clipped().accessibilityHidden(true)
                }
                Button("粘贴", action: remote.routedPaste)
                    .keyboardShortcut("v", modifiers: .command)
                    .frame(width: 0, height: 0).clipped().accessibilityHidden(true)
            }
        }
        .overlay(alignment: .top) {
            if let message = remote.pasteNotice {
                Text(message).font(.callout).padding(10).foregroundStyle(.white)
                    .background(.black.opacity(0.84), in: RoundedRectangle(cornerRadius: 10))
                    .padding(10).allowsHitTesting(false)
                    .accessibilityIdentifier("desktop.pasteNotice")
            }
        }
        #endif
        .overlay(alignment: .bottom) {
            if let notice = remote.hostInputNotice {
                Button { showInputHelp = true } label: {
                    Label("仅查看 · " + notice.title, systemImage: "info.circle")
                        .font(.callout.weight(.medium))
                        .padding(.horizontal, 14).frame(minHeight: 44)
                        .foregroundStyle(.white).background(.black.opacity(0.82), in: Capsule())
                }
                .buttonStyle(.plain)
                .accessibilityHint("查看如何开启鼠标和快捷键")
                .accessibilityIdentifier("desktop.hostInputNotice")
                .measuredForLayoutCheck("hostInputNotice")
                .padding(8)
                .alert(notice.title, isPresented: $showInputHelp) {
                    Button("知道了", role: .cancel) {}
                } message: { Text(notice.help) }
            }
        }
        .overlay(alignment: .top) {
            if remote.microphone.active {
                Button { remote.muteMicrophone() } label: {
                    HStack(spacing: 6) {
                        Image(systemName: "mic.fill").foregroundStyle(.orange)
                        Text(verbatim: remote.deviceLabel()).lineLimit(1).truncationMode(.middle)
                            .frame(maxWidth: 112).privacySensitive()
                        Text(remote.microphone == .live ? "静音" : "取消").bold()
                    }
                    .font(.caption).foregroundStyle(.white)
                    .padding(.horizontal, 12).frame(minHeight: 44)
                    .background(.black.opacity(0.84), in: Capsule())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("desktop.muteMicrophone")
                .padding(.top, (signal?.minY ?? 100) < 56 ? 60 : 8)
            }
        }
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
        .onDisappear {
            if remote.microphone.active { remote.muteMicrophone() }
            #if os(iOS)
            // A compact-height settings sheet can cover the entire desktop.
            // Its input route is already suspended until dismissal.
            if remote.keyboardDock.localEditor || remote.isParked { return }
            #endif
            remote.releaseInputs()
        }
        #if os(macOS)
        .background {
            GeometryReader { area in
                let labels = SessionToolLabel(width: area.size.width)
                Color.clear.onAppear { toolLabels = labels }
                    .onChange(of: labels) { toolLabels = $0 }
            }
        }
        .sheet(item: $editingLayout, onDismiss: { keyboardRequest &+= 1 }) { destination in
            PhysicalKeyEditor(destination: destination, draft: keyPreferences[destination]) { layout in
                keyPreferences[destination] = layout
                physicalOverride = true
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

    private var physicalHint: String {
        if !keyboardLayout.changed.isEmpty { return "自定义键位 · ⌘. 退出" }
        return macTarget ? "按键直通 · ⌘. 退出" : "⌘ 对应 Win · ⌘. 退出"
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
                    Button("将键盘焦点移到远端") {
                        guard generation == remote.inputGeneration, showsKeyboardMenu else { return }
                        keyboardRequest &+= 1
                    }
                    Picker("输入方式", selection: current(Binding(get: { physicalKeys }, set: {
                        physicalOverride = $0
                        keyboardRequest &+= 1
                    }))) {
                        Text("按键直通").tag(true)
                        Text("使用本机输入法").tag(false)
                    }.pickerStyle(.inline)
                    Button("切换下一键直通  ⌘⌥K") {
                        guard generation == remote.inputGeneration, showsKeyboardMenu,
                              typing, !physicalKeys else { return }
                        oneKeyRequest &+= 1
                    }
                    .disabled(!typing || physicalKeys)
                    Toggle("快速右键 · 按下即发，不支持右拖", isOn: current($quickRight))
                }
            }
            Button("自定义键位…") {
                guard generation == remote.inputGeneration, showsKeyboardMenu else { return }
                remote.releaseInputs()
                editingLayout = macTarget ? .mac : .windows
            }
            .accessibilityIdentifier("desktop.keyLayout")
            if !macTarget {
                Button("发送 Win 键") {
                    guard generation == remote.inputGeneration, showsKeyboardMenu else { return }
                    remote.chord([91])
                }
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
            Divider()
            SessionPictureOptions(remote: remote, generation: remote.inputGeneration)
            Divider()
            SessionResolutionOptions(remote: remote, generation: remote.inputGeneration)
        } label: {
            Label("画面", systemImage: "display")
        }
        .fixedSize()
        .accessibilityIdentifier("desktop.picture")
        .help("画面策略、流量上限与性能详情")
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
        let target = "发送至 \(remote.deviceLabel())"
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

    var statistics: some View {
        #if os(iOS)
        let alignment: HorizontalAlignment = .leading
        #else
        let alignment: HorizontalAlignment = .trailing
        #endif
        return VStack(alignment: alignment, spacing: 7) {
            #if os(macOS)
            if remote.ready, remote.savesBinding, let host = remote.selectedHost, remote.isListed {
                DeviceNameButton(target: .host(host), title: "修改设备名称")
                DeviceNameButton(target: .local, title: "本机名称")
            }
            if let device = remote.sessionDevice {
                DeviceAppearanceMenu(device: device)
            }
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
                if let transport = labels.transport {
                    Text(verbatim: transport)
                        .font(.caption.monospacedDigit())
                        .accessibilityIdentifier("desktop.transportRates")
                        .handyHelp("包含本次会话的画面和输入通道，不含独立传输的文件")
                }
                if let frames = labels.frames {
                    Text(verbatim: frames)
                        .font(.caption.monospacedDigit())
                        .accessibilityIdentifier("desktop.frameRates")
                }
                #if os(iOS)
                if let sample = remote.displayFrames.layerReading {
                    Text(verbatim: String(format: "视频图层 %.1f 次/秒 · 最长间隔 %.0f ms",
                                          sample.framesPerSecond, sample.longestGapMS))
                        .font(.caption.monospacedDigit())
                        .accessibilityIdentifier("desktop.videoLayerRates")
                        .handyHelp("统计刷新回调之间更换的视频画面，无法测量物理屏幕延迟")
                    if let wait = sample.wait.summary {
                        Text(verbatim: wait).font(.caption.monospacedDigit())
                            .accessibilityIdentifier("desktop.videoLayerWait")
                            .measuredForLayoutCheck("videoLayerWait")
                    }
                }
                #endif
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
                if let policy = labels.policy {
                    Text(verbatim: policy).font(.caption).accessibilityIdentifier("desktop.picturePolicy")
                }
                if let video = labels.hostVideo {
                    Text(verbatim: video).font(.caption.monospacedDigit())
                        .multilineTextAlignment(.trailing)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("desktop.hostVideo")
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
                    #if os(macOS)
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
                    #endif
                }
                if !m.codec.isEmpty {
                    Text("本机收到 " + m.codec + (m.hardwareVideo.map { $0 ? " · 硬件解码" : " · 软件解码" } ?? ""))
                        .font(.caption.bold())
                }
                if m.videoFallback { Text("视频解码已停用，回退至办公画面").font(.caption) }
                if m.requestedRate != nil {
                    if m.frames > 0 {
                        Text(verbatim: "首帧解码完成 \(m.firstFrameMS) ms · 已解码 \(m.frames) 帧\n\(timing.processing)")
                            .font(.caption.monospacedDigit())
                    }
                    if let video = timing.video {
                        Text(verbatim: video).font(.caption.monospacedDigit())
                            .accessibilityIdentifier("desktop.videoStages")
                            #if os(iOS)
                            .measuredForLayoutCheck("videoStages")
                            #endif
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
            if UIDevice.current.userInterfaceIdiom != .pad && !remote.isTemporary {
                MotionHold(send: remote.routedInput, response: remote.motionResponse)
                    .id(remote.motionResponse).frame(height: 44)
            }
            Text("单指移动 · 双指滚动")
                .font(.callout)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .overlay {
                    MobileTouchSurface(surface: .trackpad, macTarget: remote.features?.macOS, send: remote.routedInput)
                }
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
