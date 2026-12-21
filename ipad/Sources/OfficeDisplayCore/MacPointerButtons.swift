#if os(macOS)
import CoreGraphics
import Foundation

/// PC buttons are 1/2/3 for left/middle/right. Quartz numbers them 0/2/1.
/// Independently created up events can default to zero clicks. Carry the same
/// click count and event number through the whole gesture, including cleanup.
public struct MacPointerButtons {
    public init() {}

    private struct Press {
        let button: CGMouseButton
        let number: Int64
        let count: Int64
    }
    /// Only the approved desktop supplies a click context. The separate login
    /// input path and emergency releases retain their single-click behavior.
    public struct Context {
        let time: TimeInterval
        let interval: TimeInterval
        let window: Int
        let epoch: UInt64

        public init(time: TimeInterval, interval: TimeInterval, window: Int, epoch: UInt64) {
            self.time = time
            self.interval = interval
            self.window = window
            self.epoch = epoch
        }
    }
    private struct Series {
        let context: Context
        let origin: CGPoint
        let count: Int64

        func contains(_ point: CGPoint) -> Bool {
            // Display points, independent of the stream scale. Keep the
            // first anchor so small successive offsets cannot walk the target.
            let dx = point.x - origin.x, dy = point.y - origin.y
            return dx * dx + dy * dy <= 16
        }
    }
    private var series: Series?
    public mutating func cancelClicks() { series = nil }
    private var held = [Int: Press]()
    private var serial: Int64 = 0
    public var pressed: [Int] { held.keys.sorted() }

    private func event(_ type: CGEventType, at point: CGPoint, press: Press) -> CGEvent? {
        let result = CGEvent(mouseEventSource: nil, mouseType: type, mouseCursorPosition: point,
                             mouseButton: press.button)
        result?.setIntegerValueField(.mouseEventNumber, value: press.number)
        result?.setIntegerValueField(.mouseEventClickState, value: press.count)
        return result
    }

    public mutating func change(_ button: Int, _ down: Bool, at point: CGPoint,
                                context: Context? = nil) -> CGEvent? {
        guard (held[button] == nil) == down else { return nil }
        let kind: CGEventType, native: CGMouseButton
        switch button {
        case 1: native = .left; kind = down ? .leftMouseDown : .leftMouseUp
        case 2: native = .center; kind = down ? .otherMouseDown : .otherMouseUp
        case 3: native = .right; kind = down ? .rightMouseDown : .rightMouseUp
        default: return nil
        }
        if down {
            serial = serial >= Int64(Int16.max) ? 1 : serial + 1
            let previous = series
            series = nil
            var next: Series?
            if button == 1, held.isEmpty, let context,
               context.interval > 0, context.interval.isFinite, context.time.isFinite {
                if let previous, previous.context.window == context.window,
                   previous.context.epoch == context.epoch, previous.contains(point),
                   context.time >= previous.context.time,
                   context.time - previous.context.time <= context.interval,
                   previous.count < 3 {
                    next = Series(context: context, origin: previous.origin, count: previous.count + 1)
                } else {
                    next = Series(context: context, origin: point, count: 1)
                }
            }
            let press = Press(button: native, number: serial, count: next?.count ?? 1)
            guard let result = event(kind, at: point, press: press) else { return nil }
            series = next
            held[button] = press
            return result
        }
        guard let press = held.removeValue(forKey: button) else { return nil }
        let result = event(kind, at: point, press: press)
        if result == nil || series?.contains(point) == false { cancelClicks() }
        return result
    }

    public mutating func move(to point: CGPoint) -> CGEvent? {
        if series?.contains(point) == false { cancelClicks() }
        guard let button = held.keys.min(), let press = held[button] else {
            return CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: point,
                           mouseButton: .left)
        }
        let kind: CGEventType = button == 1 ? .leftMouseDragged : (button == 3 ? .rightMouseDragged : .otherMouseDragged)
        return event(kind, at: point, press: press)
    }
}
#endif
