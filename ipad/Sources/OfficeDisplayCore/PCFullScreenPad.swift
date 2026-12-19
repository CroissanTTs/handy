import Foundation

/// A relative mouse gesture on a desktop or dedicated controller. A stationary hold alone sends no mouse down.
/// The floating pad keeps its existing move-only behavior.
public struct PCFullScreenPad {
    public enum Role { case desktop, control }
    private enum Phase { case idle, pending, moving, dragging, two, ended }
    private let area: CGRect
    private let holdDelay: TimeInterval
    private var signalled = false
    private var phase = Phase.idle
    private var start: TimeInterval = 0
    private var last: TimeInterval = 0
    private var origin = CGPoint.zero
    private var firstDrift: (point: CGPoint, time: TimeInterval)?
    private var tapPair: (CGPoint, CGPoint)?
    private var scrollStart: (CGPoint, CGPoint)?
    private var motion: PCTouchGesture
    private let viewport: DesktopViewport?
    private let media: CGRect?
    private var pinch: DesktopZoomGesture?
    private var pinchOffset: CGFloat = 0
    public private(set) var pinchZoom: DesktopZoom?

    public init(bounds: CGRect, role: Role = .desktop, viewport: DesktopViewport? = nil, media: CGRect? = nil) {
        self.viewport = role == .desktop ? viewport : nil
        self.media = role == .desktop ? media : nil
        area = bounds
        holdDelay = role == .desktop ? 0.180 : 0.500
        motion = PCTouchGesture(surface: .trackpad, bounds: bounds)
    }

    private func translated(_ points: [CGPoint]) -> [CGPoint] {
        guard pinchOffset != 0 else { return points }
        return points.map { CGPoint(x: $0.x, y: $0.y + pinchOffset) }
    }

    public var feedbackDeadline: TimeInterval? {
        phase == .pending && !signalled ? start + holdDelay : nil
    }

    /// A stationary hold arms the gesture but has not pressed the host button.
    public var isDragging: Bool { phase == .dragging }

    public var showingHold: Bool {
        signalled && (phase == .pending || phase == .dragging)
    }

    /// A timer can race the first dragged sample. Whichever arrives first
    /// consumes only the local cue, never a button event or a touch timestamp.
    public mutating func takeHoldFeedback(at time: TimeInterval) -> Bool {
        guard !signalled, time.isFinite, time >= start + holdDelay,
              phase == .pending || phase == .dragging else { return false }
        signalled = true
        return true
    }

    public mutating func sample(_ points: [CGPoint], at time: TimeInterval, ending: Bool = false) -> [PCInput] {
        guard phase != .ended else { return [] }
        guard time.isFinite, time >= last, (1...2).contains(points.count), !area.isEmpty,
              area.width <= CGFloat(Int16.max), area.height <= CGFloat(Int16.max),
              points.allSatisfy({ $0.x.isFinite && $0.y.isFinite && area.contains($0) })
        else { return cancel() }
        defer { if ending { phase = .ended } }
        last = time
        if phase == .idle {
            guard !ending else { return [] }
            start = time
            origin = points[0]
        }
        if points.count == 2 {
            if phase == .dragging { return cancel() }
            let a = points[0], b = points[1]
            if phase != .two {
                // A second finger can join a swipe to scroll, never to click.
                if phase == .idle || (phase == .pending && time <= start + 0.220 &&
                                      (near(a, origin) || near(b, origin))) {
                    tapPair = (a, b)
                }
                scrollStart = (a, b)
                phase = .two
                return motion.sample(points, ending: ending)
            }
            if let pinch {
                pinchZoom = pinch.update(translated(points))
                return []
            }
            if let (p, q) = tapPair,
               !((near(a, p) && near(b, q)) || (near(a, q) && near(b, p))) {
                tapPair = nil
            }
            if let (p, q) = scrollStart {
                // An arc around one finger can move the midpoint by an entire
                // wheel notch with almost no change in span. Wait for both
                // fingers. Once committed, allow normal drift while scrolling.
                let span = hypot(p.x - q.x, p.y - q.y)
                if abs(hypot(a.x - b.x, a.y - b.y) - span) > 4 {
                    // A pinch below the image starts at its vertical center.
                    // Keep the same translation until both fingers lift.
                    let startY = (p.y + q.y) / 2
                    if let media, startY >= media.maxY { pinchOffset = media.midY - startY }
                    guard let viewport, let gesture = DesktopZoomGesture(viewport: viewport, points: translated([p, q])) else {
                        return cancel()
                    }
                    tapPair = nil
                    scrollStart = nil
                    pinch = gesture
                    pinchZoom = gesture.update(translated(points))
                    return []
                }
                if ending, tapPair != nil, time <= start + 0.320 { return tap(3) }
                guard parallel(a, b, from: p, q) || parallel(b, a, from: p, q) else { return [] }
                scrollStart = nil
                tapPair = nil
            }
            return motion.sample(points, ending: ending)
        }
        guard phase != .two else { return cancel() }
        if phase == .idle {
            phase = .pending
            return motion.sample(points)
        }
        var events: [PCInput] = []
        if phase == .pending {
            let gliding = !signalled && !ending && time < start + holdDelay && slowTravel(points[0], at: time)
            if !gliding && near(origin, points[0]) {
                return ending && time <= start + 0.250 ? tap(1) : []
            }
            if time >= start + holdDelay && !ending {
                phase = .dragging
                events.append(.button(1, true))
            } else { phase = .moving }
        }
        events += motion.sample(points, ending: ending)
        if ending && phase == .dragging { events.append(.button(1, false)) }
        return events
    }

    public mutating func cancel() -> [PCInput] {
        defer { phase = .ended }
        return phase == .dragging ? [.button(1, false)] : []
    }

    private func near(_ a: CGPoint, _ b: CGPoint) -> Bool {
        hypot(a.x - b.x, a.y - b.y) <= 4
    }

    // A slow swipe can still be inside the four-point tap radius when the
    // hold timer expires. Require sustained travel in the same direction,
    // not a single touch correction, before committing to mouse movement.
    private mutating func slowTravel(_ point: CGPoint, at time: TimeInterval) -> Bool {
        let x = point.x - origin.x, y = point.y - origin.y
        let distance = hypot(x, y)
        guard distance >= 0.25 else { firstDrift = nil; return false }
        guard let first = firstDrift else {
            firstDrift = (point, time)
            return false
        }
        let u = first.point.x - origin.x, v = first.point.y - origin.y
        let prior = hypot(u, v)
        guard x * u + y * v >= distance * prior * 0.85 else {
            firstDrift = (point, time)
            return false
        }
        return time - first.time >= 0.04 && distance >= 1 && distance - prior >= 0.5
    }

    // Contacts can arrive in either order. Preserve horizontal wheel gestures.
    private func parallel(_ a: CGPoint, _ b: CGPoint, from p: CGPoint, _ q: CGPoint) -> Bool {
        let ax = a.x - p.x, ay = a.y - p.y
        let bx = b.x - q.x, by = b.y - q.y
        return abs(ax - bx) <= 4 && abs(ay - by) <= 4 &&
            (min(abs(ax), abs(bx)) >= 8 || min(abs(ay), abs(by)) >= 8)
    }

    private func tap(_ button: Int) -> [PCInput] {
        [.button(button, true), .button(button, false)]
    }
}
