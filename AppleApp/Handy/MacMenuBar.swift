#if os(macOS)
import AppKit
import SwiftUI

/// Only the primary window can own a receiver. The menu exposes its
/// status, not peer names, addresses, invitations or approval decisions.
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
            Button("停止接收并撤销本次授权", action: stop)
        }
        Divider()
        Button("退出 Handy") { NSApp.terminate(nil) }
    }
}
#endif
