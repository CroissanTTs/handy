import Foundation

/// Local choice for continuous input. Ordinary mouse wheels always use detents.
public enum PCScrollMode: String, CaseIterable, Sendable {
    case automatic, fine, notched

    public func usesFineDeltas(macOS: Bool?) -> Bool {
        switch self {
        case .automatic: return macOS == true
        case .fine: return true
        case .notched: return false
        }
    }
}

/// Convert movement of the content (right/down positive) into PC wheel units.
/// Use a fresh instance per continuous gesture, or per discrete wheel event.
public struct PCScrollMotion {
    private var x: CGFloat = 0, y: CGFloat = 0
    private var vertical: Bool?

    let fine: Bool
    private var nextSend: TimeInterval?
    private var lastSample: TimeInterval?

    public init(fine: Bool = false) { self.fine = fine }

    public mutating func advance(dx: CGFloat, dy: CGFloat, precise: Bool = true,
                                 at time: TimeInterval? = nil, ending: Bool = false) -> (v: Int, h: Int)? {
        guard dx.isFinite, dy.isFinite else { return nil }
        if fine && precise {
            let time = time ?? ProcessInfo.processInfo.systemUptime
            guard time.isFinite, time >= (lastSample ?? 0) else { return nil }
            lastSample = time
            return continuous(dx: dx, dy: dy, time: time, ending: ending)
        }
        let scale: CGFloat = precise ? 24 : 1
        x += dx
        y += dy
        let yAxis = vertical ?? (abs(y) >= abs(x))
        let offset = yAxis ? y : x
        guard abs(offset) >= scale else { return nil }
        vertical = yAxis
        // Keep fractions on the dominant axis. Discard jumps beyond four notches.
        let steps = Int(max(-4, min(4, offset / scale)))
        let remainder = abs(offset) >= 5 * scale ? 0 : offset - CGFloat(steps) * scale
        x = yAxis ? 0 : remainder
        y = yAxis ? remainder : 0
        return yAxis ? (steps * 120, 0) : (0, -steps * 120)
    }

    /// Preserve the 120 units / 24 pt gain. Only the current gesture owns
    /// pending motion. A normal lift flushes it, cancellation drops it.
    private mutating func continuous(dx: CGFloat, dy: CGFloat, time: TimeInterval,
                                     ending: Bool) -> (v: Int, h: Int)? {
        x += dx
        y += dy
        let yAxis = vertical ?? (abs(y) >= abs(x))
        let offset = yAxis ? y : x
        let interval = 1.0 / 60
        // Allow a little dispatch jitter without drifting or sending a
        // backlog after a pause. There is no timer or idle traffic.
        let due = nextSend ?? time
        guard ending || time + interval / 8 >= due else { return nil }
        let units = Int(max(-480, min(480, (offset * 5 + 0.5).rounded(.down))))
        guard units != 0 else { return nil }
        vertical = yAxis
        nextSend = max(due, time) + interval
        let remainder = abs(offset) > 96 ? 0 : offset - CGFloat(units) / 5
        x = yAxis ? 0 : remainder
        y = yAxis ? remainder : 0
        return yAxis ? (units, 0) : (0, -units)
    }
}

/// Resolve two contacts once. A pinch around a stationary finger can move
/// the midpoint by a full wheel notch. Finger order may also change in UIKit.
enum PCTwoFingerIntent {
    case waiting, scroll, pinch

    init(from p: CGPoint, _ q: CGPoint, to a: CGPoint, _ b: CGPoint) {
        // UIKit can return contacts in either order. Align them with the
        // original pair before comparing each finger's signed travel.
        let swapped = (q.x - p.x) * (b.x - a.x) + (q.y - p.y) * (b.y - a.y) < 0
        let first = swapped ? b : a, second = swapped ? a : b
        let ax = first.x - p.x, ay = first.y - p.y
        let bx = second.x - q.x, by = second.y - q.y
        let dx = (ax + bx) / 2, dy = (ay + by) / 2
        let vertical = abs(dy) >= abs(dx)
        let slower = vertical ? min(abs(ay), abs(by)) : min(abs(ax), abs(bx))
        let sameDirection = vertical ? ay * by > 0 : ax * bx > 0
        let travel = max(abs(dx), abs(dy))
        let spread = abs(hypot(a.x - b.x, a.y - b.y) - hypot(p.x - q.x, p.y - q.y))

        // Allow different fingertip speeds and a little lateral drift. Wait
        // with the original anchor while one finger is still settling.
        if sameDirection && slower >= 8 && spread <= max(10, travel * 0.5) {
            self = .scroll
        } else if spread >= 8 && ax * bx + ay * by < 0 && spread > travel {
            self = .pinch
        } else if spread >= 20 && spread > travel * 0.65 {
            // A pinch may pivot on a stationary finger or move its midpoint.
            self = .pinch
        } else { self = .waiting }
    }
}

/// One continuous touch sequence, from the first contact until any finger lifts or UIKit cancels.
/// Recreate only after all fingers leave. A frame refresh must not reset a live gesture.
public struct PCTouchGesture {
    public enum Surface: Equatable {
        case desktop(width: Int, height: Int, stretch: Bool = false)
        case trackpad

        func viewport(in bounds: CGRect, zoom: DesktopZoom) -> DesktopViewport? {
            guard case .desktop(let width, let height, let stretch) = self else { return nil }
            return DesktopViewport(desktopWidth: width, desktopHeight: height, in: bounds,
                                   stretch: stretch, zoom: zoom)
        }
    }

    private enum State { case idle, single, dragging, scrolling, finished }
    private let viewport: DesktopViewport?
    private let area: CGRect
    private var state: State = .idle
    public var isDragging: Bool { state == .dragging }
    private var origin = CGPoint.zero
    private var last = CGPoint.zero
    private var motion: PCScrollMotion
    private let allowsPinch: Bool
    private var pair: (CGPoint, CGPoint)?
    private var pinch: DesktopZoomGesture?
    public private(set) var pinchZoom: DesktopZoom?

    public init(surface: Surface, bounds: CGRect, zoom: DesktopZoom = DesktopZoom(),
                allowsPinch: Bool = true, fineScrolling: Bool = false) {
        motion = PCScrollMotion(fine: fineScrolling)
        self.allowsPinch = allowsPinch
        viewport = surface.viewport(in: bounds, zoom: zoom)
        area = surface == .trackpad ? bounds : (viewport?.visibleRect ?? .zero)
    }

    /// Pass all current contacts, including the lifting fingers for the final sample.
    public mutating func sample(_ points: [CGPoint], at time: TimeInterval? = nil,
                                ending: Bool = false) -> [PCInput] {
        guard state != .finished else { return [] }
        guard (1...2).contains(points.count), !area.isEmpty,
              area.width <= CGFloat(Int16.max), area.height <= CGFloat(Int16.max),
              points.allSatisfy({ $0.x.isFinite && $0.y.isFinite && area.contains($0) })
        else { return cancel() }

        defer { if ending { state = .finished } }
        if points.count == 2 {
            let center = CGPoint(x: (points[0].x + points[1].x) / 2, y: (points[0].y + points[1].y) / 2)
            if let pinch {
                pinchZoom = pinch.update(points)
                return []
            }
            if let (p, q) = pair {
                switch PCTwoFingerIntent(from: p, q, to: points[0], points[1]) {
                case .waiting: return []
                case .pinch:
                    guard allowsPinch, let viewport, let zoom = DesktopZoomGesture(viewport: viewport, points: [p, q])
                    else { return cancel() }
                    pair = nil
                    pinch = zoom
                    pinchZoom = zoom.update(points)
                    return []
                case .scroll:
                    pair = nil
                }
            }
            if state == .scrolling { return scroll(to: center, at: time, ending: ending) }
            if motion.fine || (allowsPinch && viewport != nil) { pair = (points[0], points[1]) }
            let release = state == .dragging
            state = .scrolling
            origin = center
            last = center
            return release ? [.button(1, false)] : []
        }
        guard state != .scrolling else { return cancel() }
        let point = points[0]
        if state == .idle {
            state = .single
            origin = point
            last = point
        }
        guard let viewport else {
            // Keep fractional motion even when many small touch updates arrive.
            let dx = Int(point.x - last.x), dy = Int(point.y - last.y)
            guard dx != 0 || dy != 0 else { return [] }
            last.x += CGFloat(dx)
            last.y += CGFloat(dy)
            return [.relative(dx, dy)]
        }
        guard let start = viewport.pixel(at: origin), let pixel = viewport.pixel(at: point) else { return cancel() }
        var events = [PCInput]()
        if state == .single {
            // A second finger may still arrive. Do not send a premature mouse-down.
            if hypot(point.x - origin.x, point.y - origin.y) < 6 {
                return ending ? [.click(start.x, start.y, 1, true), .click(start.x, start.y, 1, false)] : []
            }
            events.append(.click(start.x, start.y, 1, true))
            state = .dragging
        }
        if ending {
            events.append(.click(pixel.x, pixel.y, 1, false))
        } else if point != last {
            last = point
            events.append(.move(pixel.x, pixel.y))
        }
        return events
    }

    /// Idempotent on focus loss, viewport replacement and cancellation.
    public mutating func cancel() -> [PCInput] {
        defer { state = .finished }
        return state == .dragging ? [.button(1, false)] : []
    }

    private mutating func scroll(to point: CGPoint, at time: TimeInterval?, ending: Bool) -> [PCInput] {
        defer { last = point }
        guard let (v, h) = motion.advance(dx: point.x - last.x, dy: point.y - last.y,
                                          at: time, ending: ending) else { return [] }
        if let viewport {
            guard let p = viewport.pixel(at: origin) else { return cancel() }
            return [.scrollAt(x: p.x, y: p.y, vertical: v, horizontal: h)]
        }
        return [.scroll(v, h)]
    }
}
