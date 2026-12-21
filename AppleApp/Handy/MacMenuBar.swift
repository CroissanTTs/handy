#if os(macOS)
import AppKit
import SwiftUI
import ServiceManagement

/// Mirror the system's current-user login item. There is deliberately no
/// default registration, separate helper, or parallel preference for "on".
@MainActor
final class MacLoginItem: ObservableObject {
    typealias Status = SMAppService.Status

    #if HANDY_ENTRY_CHECK
    static let shared = MacLoginItem(read: { .notRegistered }, change: { _ in }, settings: {})
    #else
    static let shared = MacLoginItem(read: { SMAppService.mainApp.status }, change: { enable in
        if enable { try SMAppService.mainApp.register() }
        else { try SMAppService.mainApp.unregister() }
    }, settings: { SMAppService.openSystemSettingsLoginItems() })
    #endif

    private let read: () -> Status
    private let change: (Bool) throws -> Void
    let settings: () -> Void
    @Published private(set) var status: Status
    @Published private(set) var failed = false

    init(read: @escaping () -> Status, change: @escaping (Bool) throws -> Void,
         settings: @escaping () -> Void) {
        self.read = read
        self.change = change
        self.settings = settings
        status = read()
    }

    func refresh() {
        status = read()
        failed = false
    }

    func setEnabled(_ value: Bool) {
        refresh()
        if value && status == .requiresApproval { settings(); return }
        guard value ? status == .notRegistered : (status == .enabled || status == .requiresApproval) else { return }
        do { try change(value) }
        catch { failed = true }
        status = read()
        if (status == .enabled) == value && status != .requiresApproval { failed = false }
    }
}

struct MacLoginToggle: View {
    @ObservedObject private var item = MacLoginItem.shared

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Toggle("登录后自动启动 Handy", isOn: Binding(get: { item.status == .enabled }, set: item.setEnabled))
                .disabled(item.status == .notFound)
                .accessibilityIdentifier("settings.launchAtLogin")
            if item.status == .requiresApproval {
                Text("请在系统设置的登录项中允许 Handy 启动。").font(.caption).foregroundStyle(.secondary)
                HStack {
                    Button("打开登录项", action: item.settings)
                    Button("移除登录项") { item.setEnabled(false) }
                }
            } else if item.status == .notFound {
                Text("系统找不到 Handy。请从“应用程序”文件夹打开后重试。")
                    .font(.caption).foregroundStyle(.secondary)
            } else {
                Text("当前用户登录 Mac 后生效。是否自动接收可在“共享本机”中单独设置。")
                    .font(.caption).foregroundStyle(.secondary)
            }
            if item.failed {
                Text("系统未能更新登录项，请检查系统设置。").font(.caption).foregroundStyle(.secondary)
                Button("查看登录项", action: item.settings)
            }
        }
        .onAppear { item.refresh() }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            item.refresh()
        }
    }
}

/// When Launch Services reopens the running copy, the entry point isn't
/// called again. Order the tucked window back in without creating a host.
@MainActor
final class MacReopenDelegate: NSObject, NSApplicationDelegate {
    weak var menu: MacMenuBar?
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        // AppKit can count the menu or another controller as visible even
        // after the home window itself was ordered out or minimized.
        guard let menu, let window = menu.window else { return true }
        guard menu.tucked || !hasVisibleWindows || !window.isVisible || window.isMiniaturized else {
            return true
        }
        return !menu.restore()
    }
}

/// Ask for each transition even when all Handy windows are hidden. Block
/// observers use the default suspension behaviour, which can coalesce events.
@MainActor
@available(macOS 14, *)
private final class MacLockNotifications: NSObject {
    private weak var session: MacSharingSession?
    private static let unlocked = Notification.Name("com.apple.screenIsUnlocked")

    init(_ session: MacSharingSession) {
        self.session = session
        super.init()
        for name in [MacHostAccess.screenLocked, Self.unlocked] {
            DistributedNotificationCenter.default().addObserver(self, selector: #selector(changed(_:)),
                name: name, object: nil, suspensionBehavior: .deliverImmediately)
        }
    }

    @objc private func changed(_ notification: Notification) {
        session?.consoleChanged(notification.name == Self.unlocked ? .unlocked : .locked)
    }

    deinit { DistributedNotificationCenter.default().removeObserver(self) }
}

/// The application owns one receiver, independent of page and window lifetime.
/// The status menu never shows peer names, addresses or approval decisions.
@MainActor
final class MacMenuBar: ObservableObject {
    enum State: String {
        case off = "接收已关闭"
        case protected = "桌面受保护"
        case starting = "正在启动接收"
        case waiting = "正在等待设备连接"
        case review = "请在主窗口核对安全码"
        case sharing = "正在共享本机"
        case synthetic = "正在合成联调"
    }

    @Published private(set) var state = State.off
    @Published private(set) var tucked = false
    private(set) weak var window: NSWindow?
    private(set) var stop: (() -> Void)?
    private var listener: UUID?
    private var applicationHost: AnyObject?
    private var lockNotifications: AnyObject?
    private var observers: [(NotificationCenter, NSObjectProtocol)] = []

    @available(macOS 14, *)
    var sharing: MacSharingSession? { applicationHost as? MacSharingSession }

    init(ownsReceiver: Bool = false) {
        #if !HANDY_ENTRY_CHECK
        if ownsReceiver, #available(macOS 14, *) {
            let session = MacSharingSession(power: MacHostPower(), inspectConsole: MacConsoleState.Snapshot.current,
                                            makeLoginStream: { MacSystemLoginStream(requests: $0) },
                                            open: { try $0.open() })
            applicationHost = session
            bind(session)
            // Let SwiftUI finish creating the global StateObject first.
            Task { @MainActor [weak self] in
                if let self {
                    session.launch(in: self)
                    session.consoleChanged(.initial)
                }
            }
        }
        #endif
    }

    deinit {
        for (center, token) in observers { center.removeObserver(token) }
    }

    #if HANDY_ENTRY_CHECK
    @available(macOS 14, *)
    func observeConsoleForCheck(_ session: MacSharingSession) {
        precondition(applicationHost == nil && observers.isEmpty)
        bind(session)
    }
    #endif

    @available(macOS 14, *)
    private func bind(_ session: MacSharingSession) {
        let workspace = NSWorkspace.shared.notificationCenter
        lockNotifications = MacLockNotifications(session)
        func observe(_ source: NotificationCenter, _ name: Notification.Name,
                     _ handle: @escaping @MainActor (MacSharingSession) -> Void) {
            let observer = source.addObserver(forName: name, object: nil, queue: .main) { [weak session] _ in
                MainActor.assumeIsolated {
                    if let session { handle(session) }
                }
            }
            observers.append((source, observer))
        }
        observe(workspace, NSWorkspace.willSleepNotification) { $0.suspend(.sleep) }
        observe(workspace, NSWorkspace.didWakeNotification) {
            $0.consoleChanged(.wake)
            $0.resume(.sleep)
        }
        observe(workspace, NSWorkspace.screensDidSleepNotification) { $0.consoleChanged(.displayOff) }
        observe(workspace, NSWorkspace.screensDidWakeNotification) { $0.consoleChanged(.displayOn) }
        observe(workspace, NSWorkspace.sessionDidResignActiveNotification) { $0.suspend(.switched) }
        observe(workspace, NSWorkspace.sessionDidBecomeActiveNotification) {
            $0.consoleChanged(.wake)
            $0.resume(.switched)
        }
        observe(.default, .NSApplicationProtectedDataWillBecomeUnavailable) { $0.consoleChanged(.dataUnavailable) }
        observe(.default, .NSApplicationProtectedDataDidBecomeAvailable) { $0.consoleChanged(.dataAvailable) }
        observe(workspace, NSWorkspace.didActivateApplicationNotification) { $0.consoleChanged(.foregroundChanged) }
        observe(.default, NSApplication.didBecomeActiveNotification) {
            $0.consoleChanged(.activated)
            $0.checkAfterActivation()
        }
        observe(.default, NSApplication.willTerminateNotification) { $0.stop() }
    }

    static let icon: NSImage = {
        if let url = Bundle.main.url(forResource: "mark-graphite", withExtension: "png", subdirectory: "Brand"),
           let image = NSImage(contentsOf: url) {
            image.size = NSSize(width: 18, height: 18)
            image.isTemplate = true
            return image
        }
        return NSImage(systemSymbolName: "rectangle.on.rectangle", accessibilityDescription: "Handy") ?? NSApp.applicationIconImage
    }()

    func attach(_ primary: NSWindow) {
        if window !== primary {
            window = primary
            tucked = false
        }
    }

    func detach(_ primary: NSWindow) {
        guard primary === window else { return }
        window = nil
        tucked = false
    }

    func becameKey(_ primary: NSWindow) {
        if primary === window && tucked { tucked = false }
    }

    @discardableResult
    func tuck() -> Bool {
        guard let window, window.attachedSheet == nil, state != .review else { return false }
        if tucked && !window.isVisible { return true }
        tucked = true
        window.orderOut(nil)
        return true
    }

    @discardableResult
    func restore() -> Bool {
        guard let window else { return false }
        tucked = false
        if window.isMiniaturized { window.deminiaturize(nil) }
        window.makeKeyAndOrderFront(nil)
        #if !HANDY_ENTRY_CHECK
        if #available(macOS 14, *) { NSApp.activate() }
        else { NSApp.activate(ignoringOtherApps: true) }
        #endif
        return true
    }

    func start(_ token: UUID, stop: @escaping () -> Void) {
        listener = token
        self.stop = stop
        state = .starting
    }

    func update(_ value: State, for token: UUID) {
        guard listener == token, state != value else { return }
        state = value
        if value == .review && (tucked || window?.isMiniaturized == true) { restore() }
    }

    func finish(_ token: UUID) {
        guard listener == token else { return }
        stop = nil
        listener = nil
        state = .off
    }
}

private struct MacMenuBarKey: EnvironmentKey {
    static let defaultValue: MacMenuBar? = nil
}

extension EnvironmentValues {
    var handyMenuBar: MacMenuBar? {
        get { self[MacMenuBarKey.self] }
        set { self[MacMenuBarKey.self] = newValue }
    }
}

// Attach at the main window itself. A zero-sized child in a changing
// navigation hierarchy is not a reliable lifetime anchor for a toolbar item.
private struct MainWindowAnchor: NSViewRepresentable {
    let menu: MacMenuBar
    final class Anchor: NSView {
        weak var tray: MacMenuBar?
        override func viewWillMove(toWindow next: NSWindow?) {
            if let window, window !== next { tray?.detach(window) }
            super.viewWillMove(toWindow: next)
        }
        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            if let window { tray?.attach(window) }
        }
        override func hitTest(_ point: NSPoint) -> NSView? { nil }
    }
    func makeNSView(context: Context) -> Anchor {
        let view = Anchor(frame: .zero)
        view.tray = menu
        return view
    }
    func updateNSView(_ view: Anchor, context: Context) {
        if let window = view.window, view.tray !== menu { view.tray?.detach(window) }
        view.tray = menu
        if let window = view.window { menu.attach(window) }
    }
}

struct MacMainWindow: View {
    @ObservedObject var menu: MacMenuBar
    var preferences: UserDefaults = .standard
    @State private var tuckError = false

    var body: some View {
        Home(preferences: preferences)
            .environment(\.handyMenuBar, menu)
            .frame(minWidth: 600, minHeight: 490)
            .background { MainWindowAnchor(menu: menu).frame(width: 1, height: 1) }
            .alert("暂时无法收起", isPresented: $tuckError) {
                Button("知道了", role: .cancel) {}
            } message: { Text("请先关闭弹窗或处理连接请求。") }
            .toolbar {
                ToolbarItem(placement: .primaryAction) {
                    Button { tuckError = !menu.tuck() } label: {
                        HStack(spacing: 5) {
                            Image(systemName: "menubar.arrow.up.rectangle")
                            Text("收起到菜单栏")
                        }.fixedSize()
                    }
                    .help(menu.state == .review ? "请先核对连接请求" : "收起到菜单栏，从右上角 Handy 图标重新显示。继续接收连接。")
                    .accessibilityIdentifier("home.tuck")
                }
            }
    }
}

struct HandyWindowCommands: Commands {
    @FocusedObject private var workspace: ControllerWorkspace?

    var body: some Commands {
        CommandGroup(replacing: .appSettings) {
            Button("设置…") { workspace?.showSettings() }
                .keyboardShortcut(",", modifiers: .command)
                .disabled(workspace == nil)
        }
        CommandGroup(after: .newItem) {
            Button("新建连接标签页") { workspace?.newTab() }
                .keyboardShortcut("t", modifiers: .command)
                .disabled(workspace == nil)
        }
        CommandGroup(after: .toolbar) {
            Button("切换全屏") { workspace?.toggleFullScreen() }
                .keyboardShortcut("f", modifiers: [.control, .command])
                .disabled(workspace == nil)
            Divider()
            Button("上一个连接") { workspace?.cycle(-1) }
                .keyboardShortcut("[", modifiers: [.command, .shift])
                .disabled(workspace?.tabs.isEmpty != false || workspace?.canSwitch != true)
            Button("下一个连接") { workspace?.cycle(1) }
                .keyboardShortcut("]", modifiers: [.command, .shift])
                .disabled(workspace?.tabs.isEmpty != false || workspace?.canSwitch != true)
        }
    }
}

struct MacMenuCommands: View {
    @ObservedObject var menu: MacMenuBar
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        Text(menu.state.rawValue)
        Button(menu.state == .review ? "核对连接请求…" : "显示 Handy") {
            if !menu.restore() {
                openWindow(id: "desktop")
                if #available(macOS 14, *) { NSApp.activate() }
                else { NSApp.activate(ignoringOtherApps: true) }
            }
        }
        if let stop = menu.stop {
            Button("停止接收，保留配对", action: stop)
        }
        if #available(macOS 14, *), let host = menu.sharing {
            Button("接收与配对设置…") {
                host.requestsSharing = true
                if !menu.restore() { openWindow(id: "desktop") }
                NSApp.activate()
                if host.receiver == nil { host.refreshPermissions() }
            }
        }
        Divider()
        Button("退出 Handy") { NSApp.terminate(nil) }
    }
}
#endif
