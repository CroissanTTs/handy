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
    var changes: [PCDisplayRate] = []
    func requestDisplayRate(_ value: PCDisplayRate) -> Bool {
        changes.append(value)
        return true
    }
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
        for mode in [PCMode.desktop, .view, .control, .text] {
            try measure(CGSize(width: 844, height: 390), mode, production: true)
            print("UIKit desktop input surface \(mode.rawValue) passed")
        }
    }

    private static func measure(_ size: CGSize, _ mode: PCMode, production: Bool = false) throws {
        let bounds = CGRect(origin: .zero, size: size)
        let container = UIWindow(frame: bounds)
        let remote = Remote()
        let sink = LayoutInput()
        remote.attachFixture(sink)
        remote.mode = mode
        remote.features = try PCFeatures(platform: "windows", capabilities: ["input", "input-v1", "files-v1",
                                                                                    "clipboard-v1", "reconfigure"],
                                         splitMode: mode.displays ? mode : nil)
        if mode.displays {
            let image = UIGraphicsImageRenderer(size: CGSize(width: 128, height: 64)).image { context in
                UIColor.darkGray.setFill()
                context.fill(CGRect(x: 0, y: 0, width: 128, height: 64))
            }
            guard let cg = image.cgImage else { throw Failure(detail: "Synthetic image unavailable") }
            remote.frame = PCFrame(sequence: 1, image: cg, x: 0, y: 0, visible: false)
        }
        var metrics = PCMetrics()
        if mode.displays {
            metrics.requestedRate = .kbps2048
            metrics.reportedRate = .kbps2048
            remote.displayRate = .kbps2048
        }
        metrics.transport.record(seconds: 0.035, input: false)
        if mode == .desktop {
            metrics.transport.record(seconds: 0.021, input: true)
            metrics.feedback.note(.button(3, false), at: 1)
            metrics.feedback.frame(1, began: 1.04, cursorOnly: false)
            _ = metrics.feedback.acknowledge(1, at: 1.09)
        }
        remote.metrics = metrics
        remote.ready = true
        let overlay = Desktop(remote: remote, checkMobileLayout: !production)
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
        var canvases: [TouchCanvas] = []
        func collect(_ node: UIView) {
            if let canvas = node as? TouchCanvas { canvases.append(canvas) }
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
        if production {
            let expected = mode == .desktop || mode == .control ? 1 : 0
            guard container.isHidden, canvases.count == expected else {
                throw Failure(detail: "Expected \(expected) input surfaces for \(mode.rawValue), got \(canvases.count)")
            }
            let changed = remote.changeDisplayRate(.kbps512, generation: remote.inputGeneration)
            guard mode.displays == changed, sink.changes == (mode.displays ? [.kbps512] : []) else {
                throw Failure(detail: "Incorrect rate request for this mode")
            }
            guard let canvas = canvases.first else { return }
            let recognizers = canvas.gestureRecognizers ?? []
            let hover = recognizers.compactMap { $0 as? UIHoverGestureRecognizer }
            let scroll = recognizers.compactMap { $0 as? UIPanGestureRecognizer }
            if mode == .desktop {
                let point = CGPoint(x: 12, y: size.height / 2)
                guard canvas.convert(canvas.bounds, to: root) == bounds, root.hitTest(point, with: nil) === canvas,
                      hover.count == 1, hover[0].allowedTouchTypes == [NSNumber(value: UITouch.TouchType.indirectPointer.rawValue)],
                      scroll.count == 2, scroll.contains(where: { $0.allowedScrollTypesMask == .discrete }),
                      scroll.contains(where: { $0.allowedScrollTypesMask == .continuous }),
                      scroll.allSatisfy({ $0.allowedTouchTypes.isEmpty && !$0.cancelsTouchesInView })
                else { throw Failure(detail: "Desktop pointer routing \(canvas.frame), \(hover.count) hover, \(scroll.count) wheels") }
                let oldInput = remote.routedInput
                let prior = remote.inputGeneration
                remote.sceneActivity(false)
                guard !remote.changeDisplayRate(.kbps256, generation: remote.inputGeneration) else {
                    throw Failure(detail: "Background rate change")
                }
                oldInput(.move(2, 3))
                remote.sceneActivity(true)
                oldInput(.click(4, 5, 1, true))
                guard !remote.changeDisplayRate(.kbps256, generation: prior) else {
                    throw Failure(detail: "Stale rate action")
                }

                func verifyCanvases(_ count: Int, after action: String) throws {
                    RunLoop.current.run(until: Date().addingTimeInterval(0.08))
                    root.layoutIfNeeded()
                    canvases.removeAll()
                    collect(root)
                    guard canvases.count == count, canvases.first !== canvas else {
                        throw Failure(detail: "Unexpected desktop surface after " + action)
                    }
                }

                try verifyCanvases(1, after: "focus change")
                let image = remote.frame
                remote.frame = nil
                try verifyCanvases(0, after: "display invalidation")
                remote.frame = image
                try verifyCanvases(1, after: "new frame")
                remote.features = try PCFeatures(platform: "windows", capabilities: [])
                try verifyCanvases(0, after: "input revocation")
                guard !remote.canChangeDisplayRate, sink.changes == [.kbps512] else {
                    throw Failure(detail: "Revoked rate control remained accessible")
                }
            } else if !hover.isEmpty || !scroll.isEmpty {
                throw Failure(detail: "Relative trackpad acquired desktop pointer gestures")
            }
            return
        }
        let tolerance = bounds.insetBy(dx: -1, dy: -1)
        let permitsKeys = mode == .desktop || mode == .control
        let wantsPad = permitsKeys && size.height > 340 || permitsKeys && size.width > 540
        let error = Failure(detail: "\(size) \(mode.rawValue) \(frames)")
        guard container.isHidden, root.bounds.size == size,
              let bar = frames["toolbar"], bar.height >= 44, bar.width > 0,
              let panel = frames["panel"], tolerance.contains(panel), panel.insetBy(dx: -1, dy: -1).contains(bar),
              (frames["sender"] != nil) == (mode != .view),
              (frames["rate"] != nil) == mode.displays,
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
