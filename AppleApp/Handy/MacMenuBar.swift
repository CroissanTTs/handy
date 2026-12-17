#if os(macOS)
import AppKit
import SwiftUI

/// The application owns one receiver, independent of page and window lifetime.
/// The status menu never shows peer names, addresses or approval decisions.
@MainActor
final class MacMenuBar: ObservableObject {
    enum State: String {
        case off = "接收已关闭"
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
    private var observers: [(NotificationCenter, NSObjectProtocol)] = []

    @available(macOS 14, *)
    var sharing: MacSharingSession? { applicationHost as? MacSharingSession }

    init(ownsReceiver: Bool = false) {
        #if !HANDY_ENTRY_CHECK
        if ownsReceiver, #available(macOS 14, *) {
            let session = MacSharingSession(open: { try $0.open() })
            applicationHost = session
            bind(session)
            // Let SwiftUI finish creating the global StateObject first.
            Task { @MainActor [weak self] in
                if let self { session.launch(in: self) }
            }
        }
        #endif
    }

    deinit {
        for (center, token) in observers { center.removeObserver(token) }
    }

    @available(macOS 14, *)
    private func bind(_ session: MacSharingSession) {
        let workspace = NSWorkspace.shared.notificationCenter
        let locks = DistributedNotificationCenter.default()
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
        observe(workspace, NSWorkspace.didWakeNotification) { $0.resume(.sleep) }
        observe(workspace, NSWorkspace.sessionDidResignActiveNotification) { $0.suspend(.switched) }
        observe(workspace, NSWorkspace.sessionDidBecomeActiveNotification) { $0.resume(.switched) }
        observe(locks, MacHostAccess.screenLocked) { $0.suspend(.locked) }
        observe(locks, Notification.Name("com.apple.screenIsUnlocked")) { $0.resume(.locked) }
        observe(.default, NSApplication.didBecomeActiveNotification) { $0.checkAfterActivation() }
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

    func tuck() {
        guard let window, !tucked, window.attachedSheet == nil, state != .review else { return }
        tucked = true
        window.orderOut(nil)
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

struct MacMainWindow: View {
    @ObservedObject var menu: MacMenuBar

    var body: some View {
        Home()
            .environment(\.handyMenuBar, menu)
            .frame(minWidth: 600, minHeight: 490)
            .toolbar {
                ToolbarItem(placement: .primaryAction) {
                    Button { menu.tuck() } label: {
                        Label("收起到菜单栏", systemImage: "arrow.up.right.square")
                    }
                    .disabled(menu.state == .review)
                    .help("收起到右上角菜单栏，保持连接和接收状态")
                    .accessibilityIdentifier("home.tuck")
                }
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
