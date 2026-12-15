import SwiftUI
import UIKit
@testable import OfficeDisplayCore

/// Test-only views inside the real SwiftUI hierarchy. Read actual UIKit
/// coordinates instead of the calculated PCMobileLayout rectangles.
struct MobileLayoutMarker: UIViewRepresentable {
    let name: String

    func makeUIView(context: Context) -> UIView {
        let mark = UIView()
        mark.backgroundColor = .clear
        mark.isUserInteractionEnabled = false
        mark.accessibilityIdentifier = "fixture." + name
        return mark
    }

    func updateUIView(_ view: UIView, context: Context) {}
}

@MainActor
private final class LayoutInput: DesktopInputLink {
    func input(_ value: PCInput) { assertionFailure("No input expected in a layout test") }
    func stop() {}
    func releaseInputs() {}
    func resumeInput() {}
}

@main
final class UIKitLayoutCheck: UIResponder, UIApplicationDelegate {
    var window: UIWindow?

    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        DispatchQueue.main.async {
            do { try Self.check(); exit(0) }
            catch { print("Layout check failed", error); exit(1) }
        }
        return true
    }

    private struct Failure: Error { let detail: String }

    private static func check() throws {
        let cases: [(Int, Int, PCMode)] = [
            (320, 480, .desktop), (390, 763, .control), (568, 276, .desktop),
            (744, 320, .control), (507, 730, .desktop), (834, 1194, .desktop),
            (1194, 834, .view), (375, 224, .text), (320, 216, .desktop), (844, 188, .desktop)
        ]
        for (width, height, mode) in cases {
            let size = CGSize(width: width, height: height)
            try measure(size, mode)
            print("UIKit layout \(width) × \(height) \(mode.rawValue) passed")
        }
    }

    private static func measure(_ size: CGSize, _ mode: PCMode) throws {
        let bounds = CGRect(origin: .zero, size: size)
        let container = UIWindow(frame: bounds)
        let remote = Remote()
        remote.attachFixture(LayoutInput())
        remote.mode = mode
        remote.features = try PCFeatures(platform: "windows", capabilities: ["input", "files-v1", "clipboard-v1"])
        if mode.displays {
            let image = UIGraphicsImageRenderer(size: CGSize(width: 128, height: 64)).image { context in
                UIColor.darkGray.setFill()
                context.fill(CGRect(x: 0, y: 0, width: 128, height: 64))
            }
            guard let cg = image.cgImage else { throw Failure(detail: "Synthetic image unavailable") }
            remote.frame = PCFrame(sequence: 1, image: cg, x: 0, y: 0, visible: false)
        }
        var metrics = PCMetrics()
        if mode.displays { metrics.requestedRate = .kbps2048 }
        remote.metrics = metrics
        remote.ready = true
        let overlay = Desktop(remote: remote, checkMobileLayout: true)
            .environment(\.horizontalSizeClass, size.width < 600 ? .compact : .regular)
            .environment(\.verticalSizeClass, size.height < 400 ? .compact : .regular)
            .environment(\.locale, Locale(identifier: "zh-Hans"))
            .frame(width: size.width, height: size.height)
            .ignoresSafeArea()
        let host = UIHostingController(rootView: overlay)
        guard let root = host.view else { throw Failure(detail: "No UIKit root") }
        root.frame = bounds
        container.rootViewController = host
        if root.superview == nil { container.addSubview(root) }
        host.beginAppearanceTransition(true, animated: false)
        host.endAppearanceTransition()
        defer {
            host.beginAppearanceTransition(false, animated: false)
            host.endAppearanceTransition()
            root.removeFromSuperview()
            container.rootViewController = nil
        }
        root.setNeedsLayout()
        root.layoutIfNeeded()
        RunLoop.current.run(until: Date().addingTimeInterval(0.09))
        root.layoutIfNeeded()
        var frames: [String: CGRect] = [:]
        func collect(_ node: UIView) {
            if let name = node.accessibilityIdentifier, name.hasPrefix("fixture.") {
                frames[String(name.dropFirst("fixture.".count))] = node.convert(node.bounds, to: root)
            }
            if let key = node as? HardwareKeyboardButton.KeyTarget {
                frames["keyboard"] = key.convert(key.bounds, to: root)
                if key.isFirstResponder || key.canBecomeFirstResponder {
                    frames["unexpectedFocus"] = .zero
                }
            }
            node.subviews.forEach(collect)
        }
        collect(root)
        let tolerance = bounds.insetBy(dx: -1, dy: -1)
        let permitsKeys = mode == .desktop || mode == .control
        let wantsPad = permitsKeys && size.height > 340 || permitsKeys && size.width > 540
        let error = Failure(detail: "\(size) \(mode.rawValue) \(frames)")
        guard container.isHidden, root.bounds.size == size,
              let bar = frames["toolbar"], bar.height >= 44, bar.width > 0,
              let panel = frames["panel"], tolerance.contains(panel), panel.insetBy(dx: -1, dy: -1).contains(bar),
              (frames["sender"] != nil) == (mode != .view),
              (frames["pad"] != nil) == wantsPad, (frames["keyboard"] != nil) == permitsKeys,
              frames["unexpectedFocus"] == nil else { throw error }
        if let pad = frames["pad"] {
            guard tolerance.contains(pad), pad.width >= 248, !panel.intersects(pad) else { throw error }
        }
        if let sender = frames["sender"] {
            guard tolerance.contains(sender), !bar.intersects(sender), sender.height >= 24 else { throw error }
        }
        if let keyboard = frames["keyboard"] {
            guard tolerance.contains(keyboard), keyboard.width >= 43, !bar.intersects(keyboard),
                  !(frames["sender"]?.intersects(keyboard) ?? true) else { throw error }
        }
    }
}
