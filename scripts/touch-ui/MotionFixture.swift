import SwiftUI
import UIKit
@testable import OfficeDisplayCore

private struct MotionKey: EnvironmentKey {
    static let defaultValue: RailMotionFixture? = nil
}

extension EnvironmentValues {
    var motionFixture: RailMotionFixture? {
        get { self[MotionKey.self] }
        set { self[MotionKey.self] = newValue }
    }
}

/// Drive only the local actions of a hidden, synthetic desktop. No system setting,
/// accessibility event, touch injection or network connection is involved.
@MainActor
final class RailMotionFixture {
    struct Actions {
        let toggle: () -> Void
        let select: (TabletRailPage) -> Void
        let showSignal, hideSignal: () -> Void
    }
    struct Failure: Error { let detail: String }

    let reduced: Bool
    var actions: Actions?
    var animated = false
    init(reduced: Bool) { self.reduced = reduced }

    func exercise(root: UIView, remote: Remote, placement: PCFloatingPlacement) throws {
        defer { actions = nil }
        guard let actions, let frame = remote.frame else { throw Failure(detail: "Missing motion fixture actions") }
        var expected = frame.image
        func pixels(in view: UIView) -> UIView? {
            if view.layer.contents as AnyObject? === expected { return view }
            for child in view.subviews {
                if let found = pixels(in: child) { return found }
            }
            return nil
        }
        guard let surface = pixels(in: root) else { throw Failure(detail: "Missing desktop surface") }
        let viewport = surface.convert(surface.bounds, to: root)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let picture = CGSize(width: expected.width, height: expected.height)
        let rendered = UIGraphicsImageRenderer(size: picture, format: format).image { context in
            UIColor.blue.setFill()
            context.fill(CGRect(origin: .zero, size: picture))
        }
        guard let fresh = rendered.cgImage else { throw Failure(detail: "Missing motion sample") }
        let size = root.bounds.size
        let group = placement.groupRect(in: size)
        let center = CGPoint(x: size.width / 2, y: size.height / 2)
        guard let touchSurface = root.hitTest(center, with: nil) as? TouchCanvas else {
            throw Failure(detail: "No desktop contact at the start of the motion test")
        }
        let stale = remote.routedInput
        let exit = PCMobileStage.disconnect(in: size)
        let zoom = remote.desktopZoom
        let overlay = placement.rail(in: size, expanded: true, interactive: true)
        let handle = placement.rail(in: size, expanded: false, interactive: true)
        func check(_ label: String, _ condition: Bool) throws {
            if !condition { throw Failure(detail: "\(label) at \(size), reduced=\(reduced)") }
        }
        func step(_ seconds: Double) {
            // A hidden Catalyst window has no continuous display refresh. Drain
            // the main run loop and perform pending layout throughout the step.
            let end = ProcessInfo.processInfo.systemUptime + seconds
            repeat {
                root.layoutIfNeeded()
                RunLoop.current.run(until: Date().addingTimeInterval(1.0 / 60))
            } while ProcessInfo.processInfo.systemUptime < end
            root.layoutIfNeeded()
        }
        func targets(_ view: UIView, _ name: String) -> [CGRect] {
            if view.accessibilityIdentifier == "fixture." + name { return [view.convert(view.bounds, to: root)] }
            return view.subviews.flatMap { targets($0, name) }
        }
        func remoteHit(_ point: CGPoint) -> Bool {
            root.hitTest(point, with: nil) is TouchCanvas
        }
        func validatePixels() throws {
            try check("unchanged video surface", surface.layer.contents as AnyObject? === expected &&
                      surface.convert(surface.bounds, to: root) == viewport &&
                      surface.layer.animation(forKey: "contents") == nil &&
                      surface.layer.animation(forKey: "bounds") == nil)
        }
        func validate(_ expanded: Bool, modal: String? = nil) throws {
            try validatePixels()
            try check("rail identity", targets(root, "floatingRail") == [expanded ? overlay : handle])
            try check("signal group", targets(root, "connectionGroup") == [group])
            try check("disconnect target", targets(root, "disconnect") == (expanded ? [exit] : []))
            for name in ["railOptions", "signalSummary"] {
                let frames = targets(root, name)
                try check("\(name) expected \(modal ?? "no panel"), observed \(frames)",
                          frames.count == (name == modal ? 1 : 0))
            }
            try check("unchanged desktop", remote.ready && remote.busy && expected === remote.frame?.image &&
                      remote.desktopZoom == zoom)
            try check("desktop contact", remoteHit(center) == (modal == nil))
            if modal == nil {
                try check("same touch surface across rail changes", root.hitTest(center, with: nil) === touchSurface)
            }
            try check("safe disconnect", remoteHit(CGPoint(x: exit.midX, y: exit.midY)) == (!expanded && modal == nil))
            let rail = expanded ? overlay : handle
            for rect in [group, rail] {
                try check("protected tools", !remoteHit(CGPoint(x: rect.midX, y: rect.midY)))
            }
        }

        try validate(false)
        animated = false
        // Reverse twice inside a normal 200 ms transition.
        actions.toggle()
        step(0.04)
        stale(.button(1, true))
        // A new image with a cursor update must not wait for the rail to finish.
        var next = PCFrame(sequence: frame.sequence + 1, image: fresh, x: 1, y: 2, visible: true)
        next.isVideoPicture = true
        expected = fresh
        remote.frame = next
        try validatePixels()
        try check("opening exit protected", !remoteHit(CGPoint(x: exit.midX, y: exit.midY)))
        actions.toggle()
        step(0.04)
        actions.toggle()
        step(0.30)
        try validate(true)
        try check("animation policy", animated == !reduced)
        actions.select(.picture)
        step(0.04)
        try check("opening panel protected", !remoteHit(center))
        actions.select(.mouse)
        step(0.30)
        try validate(true, modal: "railOptions")
        try check("selected panel", !targets(root, "pointerSizes").isEmpty && targets(root, "railResolution").isEmpty)
        actions.showSignal()
        step(0.30)
        try validate(true, modal: "signalSummary")
        actions.hideSignal()
        step(0.04)
        actions.toggle()
        step(0.30)
        try validate(false)
    }
}
