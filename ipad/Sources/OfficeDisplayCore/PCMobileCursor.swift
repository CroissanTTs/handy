import Foundation

/// One cursor per interactive desktop. Slow finger motion must never be
/// integrated against the position in an older video frame.
public struct PCMobileCursor {
    public struct Pixel: Equatable {
        public let x, y: Int
        public init(_ x: Int, _ y: Int) { self.x = x; self.y = y }
    }

    private var width = 0, height = 0
    private var host: Pixel?
    private var local: Pixel?
    private var buttons = Set<Int>()
    private var lastSent: TimeInterval?
    private var path = [Pixel]()
    private var next = 0
    private var hover = true
    public var position: Pixel? { local ?? host }

    public init() {}

    public mutating func observe(width: Int, height: Int, cursor: Pixel?, at now: TimeInterval) {
        if self.width != width || self.height != height {
            self = Self()
            guard (1...4096).contains(width), (1...4096).contains(height) else { return }
            self.width = width
            self.height = height
        }
        host = cursor.flatMap { valid($0) ? $0 : nil }
        guard hover, local != nil, buttons.isEmpty, let lastSent else { return }
        let age = now - lastSent
        // Ignore late positions on our own path, including after reversal.
        // Yield to an unrelated host mouse after a short quiet period and
        // always recover if the application confines or hides its pointer.
        if age < 0.25 || (age < 2 && (host == nil || host.map(path.contains) == true)) { return }
        reset()
    }

    public mutating func reset() {
        local = nil
        buttons.removeAll()
        lastSent = nil
        path.removeAll(keepingCapacity: true)
        next = 0
    }

    public mutating func release() { buttons.removeAll() }

    private func valid(_ point: Pixel) -> Bool {
        (0..<width).contains(point.x) && (0..<height).contains(point.y)
    }

    private mutating func remember(_ point: Pixel) {
        if path.count < 256 { path.append(point) }
        else {
            path[next] = point
            next = (next + 1) % 256
        }
    }

    /// The caller separately checks permissions, foreground, input generation
    /// and desktop mode. Controller-only sessions keep their relative protocol.
    public mutating func route(_ event: PCInput, hover: Bool, at now: TimeInterval) -> PCInput? {
        guard width > 0, height > 0 else { return event }
        let target: Pixel
        let result: PCInput
        switch event {
        case .relative(let dx, let dy):
            let start = position ?? Pixel(width / 2, height / 2)
            let x = start.x + max(-start.x, min(width - 1 - start.x, dx))
            let y = start.y + max(-start.y, min(height - 1 - start.y, dy))
            target = Pixel(x, y)
            guard start != target else { return nil }
            result = .move(x, y)
        case .move(let x, let y):
            target = Pixel(x, y)
            result = event
        case .click(let x, let y, _, _), .scrollAt(let x, let y, _, _):
            target = Pixel(x, y)
            result = event
        case .button(let button, let down):
            guard let point = local else {
                track(button, down)
                return event
            }
            target = point
            result = .click(point.x, point.y, button, down)
        case .scroll(let vertical, let horizontal):
            guard let point = local else { return event }
            target = point
            result = .scrollAt(x: point.x, y: point.y, vertical: vertical, horizontal: horizontal)
        case .key, .text: return event
        }
        guard valid(target) else { return nil }
        self.hover = hover
        if local == nil, let host { remember(host) }
        local = target
        if case .click(_, _, let button, let down) = result { track(button, down) }
        if case .move = result, !hover, buttons.isEmpty { return nil }
        lastSent = now
        remember(target)
        return result
    }

    private mutating func track(_ button: Int, _ down: Bool) {
        if down { buttons.insert(button) } else { buttons.remove(button) }
    }
}
