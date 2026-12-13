import AppKit
import OfficeDisplayCore
import SwiftUI

// Only renders the current process's hidden content view. No screen capture, global
// events, accessibility permissions, real devices, listeners or pairing approvals.
@MainActor
@main
struct MacEntryCheck {
    private struct Failure: Error, CustomStringConvertible {
        let description: String
        init(_ text: String) { description = text }
    }

    @MainActor
    private final class TestListener: MacListener {
        var starts = 0, stops = 0, decisions = 0
        var setup: MacHostSetup?
        func start() {
            starts += 1
            setup?.event(.listening(OfficeWire.port))
        }
        func stop() { stops += 1 }
        func decide(_ id: UUID, allow: Bool) { decisions += 1 }
    }

    static func main() {
        do { try run() }
        catch { print("Mac entry check failed: \(error)"); exit(1) }
    }

    private static func run() throws {
        guard #available(macOS 14, *) else { throw Failure("Requires macOS 14 or later") }
        let app = NSApplication.shared
        app.setActivationPolicy(.prohibited)
        app.finishLaunching()
        for size in [CGSize(width: 960, height: 640), CGSize(width: 600, height: 490)] {
            try check(size)
        }
    }

    @available(macOS 14, *)
    private static func check(_ size: CGSize) throws {
        let window = NSWindow(contentRect: NSRect(origin: .zero, size: size),
                              styleMask: [.titled, .resizable], backing: .buffered, defer: false)
        defer { window.contentView = nil }
        window.appearance = NSAppearance(named: size.width > 600 ? .darkAqua : .aqua)

        func show<Content: View>(_ content: Content) -> NSView {
            let view = NSHostingView(rootView: content.background(Color(nsColor: .windowBackgroundColor)))
            window.contentView = view
            window.setContentSize(size)
            window.center()
            return view
        }
        func settle(_ view: NSView) {
            view.layoutSubtreeIfNeeded()
            RunLoop.main.run(until: Date().addingTimeInterval(0.25))
            view.layoutSubtreeIfNeeded()
        }
        func find(_ view: NSView, _ id: String) -> NSButton? {
            if let button = view as? NSButton, button.accessibilityIdentifier() == id { return button }
            for child in view.subviews {
                if let button = find(child, id) { return button }
            }
            return nil
        }
        func visible(_ view: NSView, _ id: String, _ title: String) throws -> NSButton {
            guard let button = find(view, id), button.title == title, button.isEnabled,
                  !button.isHiddenOrHasHiddenAncestor, button.window === window,
                  view.bounds.size == size, !window.isVisible else { throw Failure("Missing " + id) }
            let frame = button.convert(button.bounds, to: view)
            print("\(Int(size.width)) × \(Int(size.height)) \(title) \(frame)")
            guard frame.width > 50, frame.height >= 20, view.bounds.contains(frame),
                  button.visibleRect.contains(button.bounds.insetBy(dx: 1, dy: 1)) else {
                throw Failure("Clipped " + id)
            }
            return button
        }
        let home = show(Home().frame(minWidth: 600, minHeight: 490))
        settle(home)
        let entry = try visible(home, "home.synthetic", "合成联调")
        guard entry.convert(entry.bounds, to: home).maxY < 84,
              find(home, "synthetic.start") == nil else { throw Failure("Unexpected initial page") }
        entry.performClick(nil)
        settle(home)
        _ = try visible(home, "synthetic.start", "开始接收")
        // The second pass uses the same MacHome and an in-memory listener instead
        // of a network service. Only this instance ever receives a Start click.
        let fake = TestListener()
        let sample = show(MacHome(connected: false, open: { setup in
            guard setup.sharedFolder == nil, setup.allowDisplay, setup.allowInput, fake.setup == nil else {
                throw Failure("Unexpected configuration")
            }
            fake.setup = setup
            return fake
        }) { Color.clear })
        settle(sample)
        try visible(sample, "home.synthetic", "合成联调").performClick(nil)
        settle(sample)
        let start = try visible(sample, "synthetic.start", "开始接收")
        guard fake.setup == nil, fake.starts == 0 else { throw Failure("Unexpected automatic start") }
        start.performClick(nil)
        settle(sample)
        guard fake.starts == 1, find(sample, "synthetic.start") == nil else {
            throw Failure("Manual action did not fire exactly once")
        }
        try visible(sample, "home.share", "共享此 Mac").performClick(nil)
        settle(sample)
        guard fake.stops == 0 else { throw Failure("Changing pages stopped the listener") }
        try visible(sample, "home.client", "连接电脑").performClick(nil)
        settle(sample)
        fake.setup?.event(.review(UUID(), "Synthetic", "TEST CODE"))
        settle(sample)
        guard fake.decisions == 0, fake.starts == 1, fake.stops == 0 else {
            throw Failure("A request must wait for the user")
        }
        fake.setup?.event(.failed)
        settle(sample)
        guard fake.stops == 1, fake.decisions == 0, find(sample, "synthetic.start") != nil else {
            throw Failure("Failed listener did not return to manual setup")
        }
        print("Manual synthetic start, page changes, pending review and failure passed")
    }
}
