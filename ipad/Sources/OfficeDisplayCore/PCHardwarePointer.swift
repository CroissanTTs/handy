import Foundation

/// An indirect pointer belongs to one visible desktop and one input generation.
/// A press is already intentional. It must not wait for the finger drag threshold.
public struct PCHardwarePointer {
    private let viewport: DesktopViewport
    private var button: Int?
    /// Only primary-button motion sent to a real pixel counts as a drag.
    public private(set) var isDragging = false
    private var last: (x: Int, y: Int)?
    private var anchor: (x: Int, y: Int)?
    private var motion: PCScrollMotion?

    public init?(surface: PCTouchGesture.Surface, bounds: CGRect, zoom: DesktopZoom = DesktopZoom()) {
        guard let viewport = surface.viewport(in: bounds, zoom: zoom) else { return nil }
        self.viewport = viewport
    }

    public mutating func hover(at point: CGPoint) -> [PCInput] {
        guard button == nil, anchor == nil else { return [] }
        return move(to: point)
    }

    public mutating func leave() {
        if button == nil { last = nil }
    }

    /// UIKit button masks are 1, 2 and 4 for primary, secondary and middle.
    /// Reject chords and unrecognized buttons instead of guessing a left click.
    public mutating func press(mask: Int, at point: CGPoint) -> [PCInput] {
        guard button == nil, let p = viewport.pixel(at: point) else { return [] }
        let code: Int
        switch mask {
        case 1: code = 1
        case 2: code = 3
        case 4: code = 2
        default: return []
        }
        endScroll()
        button = code
        last = p
        return [.click(p.x, p.y, code, true)]
    }

    public mutating func drag(to point: CGPoint) -> [PCInput] {
        guard button != nil else { return [] }
        let events = move(to: point)
        if button == 1 && !events.isEmpty { isDragging = true }
        return events
    }

    private mutating func move(to point: CGPoint) -> [PCInput] {
        guard let p = viewport.pixel(at: point) else { return cancel() }
        if let last, last == p { return [] }
        last = p
        return [.move(p.x, p.y)]
    }

    public mutating func release(at point: CGPoint) -> [PCInput] {
        guard let button else { return [] }
        guard let p = viewport.pixel(at: point) else { return cancel() }
        self.button = nil
        isDragging = false
        last = p
        return [.click(p.x, p.y, button, false)]
    }

    /// Pin the wheel to the image under the pointer when scrolling begins.
    public mutating func beginScroll(at point: CGPoint, continuous: Bool, fineScrolling: Bool = false) {
        endScroll()
        guard button == nil else { return }
        anchor = viewport.pixel(at: point)
        if continuous { motion = PCScrollMotion(fine: fineScrolling) }
        last = nil
    }

    public mutating func scroll(dx: CGFloat, dy: CGFloat, at time: TimeInterval? = nil,
                                ending: Bool = false) -> [PCInput] {
        guard let anchor, dx.isFinite, dy.isFinite else { return [] }
        let step: (v: Int, h: Int)?
        if motion != nil {
            step = motion?.advance(dx: dx, dy: dy, at: time, ending: ending)
        } else {
            // UIKit delivers point translations even for a discrete wheel.
            // Keep a small detent and cap a large jump like touch scrolling.
            func detents(_ value: CGFloat) -> CGFloat {
                if value == 0 { return 0 }
                return value.sign == .minus ? min(-1, value / 24) : max(1, value / 24)
            }
            var wheel = PCScrollMotion()
            step = abs(dy) >= abs(dx) ? wheel.advance(dx: 0, dy: detents(dy), precise: false)
                                      : wheel.advance(dx: detents(dx), dy: 0, precise: false)
        }
        guard let step else { return [] }
        return [.scrollAt(x: anchor.x, y: anchor.y, vertical: step.v, horizontal: step.h)]
    }

    public mutating func endScroll() {
        anchor = nil
        motion = nil
    }

    public mutating func cancel() -> [PCInput] {
        endScroll()
        defer { last = nil; button = nil; isDragging = false }
        return button.map { [.button($0, false)] } ?? []
    }
}
