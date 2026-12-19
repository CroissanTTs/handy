#if os(macOS)
import CoreGraphics
import Foundation

/// No text, selection contents, application name or AX object crosses this boundary.
public struct MacCaretSource {
    let available: @MainActor (MacCaptureGeometry) -> Bool
    let read: @MainActor (MacCaptureGeometry) async -> CGRect?

    public init(available: @escaping @MainActor (MacCaptureGeometry) -> Bool,
                read: @escaping @MainActor (MacCaptureGeometry) async -> CGRect?) {
        self.available = available
        self.read = read
    }
}

extension MacCaptureGeometry {
    /// Both AX bounds and CGDisplayBounds have a top-left global origin.
    /// Use the current encoder's mapping, including any Retina downsampling.
    func caretPixels(_ rect: CGRect) -> [Int]? {
        guard !rect.isNull, !rect.isInfinite, rect.origin.x.isFinite, rect.origin.y.isFinite,
              (0...4).contains(rect.size.width), rect.size.height.isFinite, rect.size.height > 0,
              bounds.contains(rect.origin), rect.maxX <= bounds.maxX, rect.maxY <= bounds.maxY else { return nil }
        let top = imagePoint(rect.origin)
        let bottom = imagePoint(CGPoint(x: rect.minX, y: rect.maxY))
        guard top.x.isFinite, top.y.isFinite, bottom.y.isFinite,
              top.x >= 0, top.x < output.width, top.y >= 0, bottom.y <= output.height else { return nil }
        let x = Int(top.x), y = Int(top.y), height = Int(bottom.y.rounded(.up)) - y
        guard (1...256).contains(height) else { return nil }
        return [x, y, height]
    }
}

/// Read at most one position at a time, only on acknowledged frames following
/// an editing action. No polling timer or capture dependency when idle.
@MainActor
final class MacCaretFeedback {
    private var after: UInt32?
    private var until: ContinuousClock.Instant?
    private var next: ContinuousClock.Instant?
    private var last: [Int]?
    private var work: Task<Void, Never>?
    private var generation: UInt64 = 0

    func reset() {
        generation &+= 1
        work?.cancel()
        work = nil
        after = nil
        until = nil
        last = nil
    }

    func input(_ value: PCInput, after sequence: UInt32, now: ContinuousClock.Instant = .now) {
        switch value {
        case .click(_, _, 1, true), .button(1, true):
            reset()
        case .click(_, _, 1, false), .button(1, false), .text, .key(_, true), .scroll, .scrollAt:
            break
        default: return
        }
        after = sequence
        until = now + .seconds(2)
    }

    func paint(sequence: UInt32, geometry: MacCaptureGeometry, now: ContinuousClock.Instant = .now,
               provider: @escaping @MainActor () -> MacCaretSource?,
               send: @escaping @MainActor ([Int]) -> Void) {
        guard let after, let until else { return }
        guard now < until else { return reset() }
        let distance = sequence &- after
        guard distance > 0, distance < 0x8000_0000, work == nil, next.map({ now >= $0 }) ?? true else { return }
        guard let source = provider(), source.available(geometry) else { return reset() }
        next = now + .milliseconds(100)
        let token = generation
        work = Task { @MainActor [weak self] in
            guard !Task.isCancelled else { return }
            let rect = await source.read(geometry)
            guard let self, self.generation == token, !Task.isCancelled else { return }
            self.work = nil
            guard let current = provider(), current.available(geometry) else { return self.reset() }
            guard let rect, let pixels = geometry.caretPixels(rect) else {
                self.last = nil
                return
            }
            guard self.last != pixels else { return }
            self.last = pixels
            send(pixels)
        }
    }

    deinit { work?.cancel() }
}
#endif
