#if HANDY_LAUNCH_CHECK
import AppKit
import SwiftUI

// Only built with the isolated harness. No receiver, network, credentials,
// application data, visible windows or actual key events are involved.
@main
@MainActor
enum MacLaunchCheck {
    static let identifier: String = {
        let prefix = "org.lanremote.handy.launchcheck."
        guard let id = Bundle.main.bundleIdentifier, id.hasPrefix(prefix),
              UUID(uuidString: String(id.dropFirst(prefix.count))) != nil else { fatalError() }
        return id
    }()
    static let mode = CommandLine.arguments[1]
    static let root = Bundle.main.bundleURL.deletingLastPathComponent()

    static func mark(_ event: String) {
        FileHandle.standardOutput.write(Data((event + "\n").utf8))
    }

    static func respond(to alert: NSAlert) -> Bool {
        let buttons = alert.buttons
        if buttons.count == 1 {
            mark(alert.messageText == "旧版 Handy 尚未退出" ? "busy" : "unverified")
            return false
        }
        precondition(buttons.map(\.title) == ["关闭旧版并打开新版", "保留旧版"])
        precondition(buttons.map(\.keyEquivalent) == ["\r", "\u{1b}"])
        mark("confirm")
        if mode == "cancel" { return false }
        let key = mode == "esc" ? "\u{1b}" : "\r"
        return buttons.first(where: { $0.keyEquivalent == key }) === buttons.first
    }

    static func main() {
        _ = identifier
        if mode != "legacy", !MacBuildSwitch.prepare() {
            mark("stopped")
            return
        }
        if mode == "starting" {
            mark("starting")
            // Let the second launch contend for the startup lock.
            let deadline = ContinuousClock.now + .seconds(6)
            while !FileManager.default.fileExists(atPath: root.appendingPathComponent("release").path) {
                guard ContinuousClock.now < deadline else { exit(2) }
                Thread.sleep(forTimeInterval: 0.04)
            }
        }
        Shell.main()
    }

    struct Shell: App {
        @NSApplicationDelegateAdaptor(Delegate.self) private var delegate
        var body: some Scene { Settings { EmptyView() } }
    }

    final class Delegate: NSObject, NSApplicationDelegate {
        private var icon: NSStatusItem?
        private var window: NSWindow?
        func applicationDidFinishLaunching(_ notification: Notification) {
            let bar = NSStatusBar.system.statusItem(withLength: 0)
            bar.isVisible = false
            bar.menu = NSMenu()
            icon = bar
            let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1, height: 1),
                             styleMask: [], backing: .buffered, defer: true)
            w.orderOut(nil)
            window = w
            precondition(!w.isVisible && bar.menu != nil)
            let finish = root.appendingPathComponent("done-\(getpid())")
            let deadline = ContinuousClock.now + .seconds(60)
            // AppKit can be in its modal terminateLater loop. A default-mode
            // timer will not run there. Only this fixture can finish itself.
            DispatchQueue.global(qos: .background).async {
                while ContinuousClock.now < deadline {
                    if FileManager.default.fileExists(atPath: finish.path) { exit(0) }
                    Thread.sleep(forTimeInterval: 0.1)
                }
                exit(3)
            }
            DispatchQueue.main.async { mark("menu") }
        }

        func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
            precondition(window?.isVisible == false)
            mark("reopen")
            return false
        }

        func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
            mark("quit")
            switch mode {
            case "refuse": return .terminateCancel
            case "timeout": return .terminateLater
            case "delay":
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) {
                    mark("released")
                    sender.reply(toApplicationShouldTerminate: true)
                }
                return .terminateLater
            default: return .terminateNow
            }
        }

        func applicationWillTerminate(_ notification: Notification) {
            mark("exit")
        }
    }
}
#endif
