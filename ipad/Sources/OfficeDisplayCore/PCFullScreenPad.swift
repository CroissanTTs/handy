import Foundation

/// One opt-in relative gesture. A stationary hold alone sends no mouse down.
/// The floating pad keeps its existing move-only behavior.
public struct PCFullScreenPad {
    private enum Phase { case idle, pending, moving, dragging, two, ended }
    private let area: CGRect
    private var phase = Phase.idle
    private var start: TimeInterval = 0
    private var last: TimeInterval = 0
    private var origin = CGPoint.zero
    private var tapPair: (CGPoint, CGPoint)?
    private var motion: PCTouchGesture

    public init(bounds: CGRect) {
        area = bounds
        motion = PCTouchGesture(surface: .trackpad, bounds: bounds)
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
        let duration = time - start
        if points.count == 2 {
            if phase == .dragging { return cancel() }
            let a = points[0], b = points[1]
            if phase != .two {
                // A second finger can join a swipe to scroll, never to click.
                if phase == .idle || (phase == .pending && (near(a, origin) || near(b, origin))) {
                    tapPair = (a, b)
                }
                phase = .two
            }
            if let (p, q) = tapPair,
               !((near(a, p) && near(b, q)) || (near(a, q) && near(b, p))) {
                tapPair = nil
            }
            let scroll = motion.sample(points, ending: ending)
            if ending, tapPair != nil, duration <= 0.30 { return tap(3) }
            return scroll
        }
        guard phase != .two else { return cancel() }
        if phase == .idle {
            phase = .pending
            return motion.sample(points)
        }
        var events: [PCInput] = []
        if phase == .pending {
            if near(origin, points[0]) {
                return ending && duration <= 0.30 ? tap(1) : []
            }
            if duration >= 0.45 && !ending {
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
        hypot(a.x - b.x, a.y - b.y) < 6
    }

    private func tap(_ button: Int) -> [PCInput] {
        [.button(button, true), .button(button, false)]
    }
}
