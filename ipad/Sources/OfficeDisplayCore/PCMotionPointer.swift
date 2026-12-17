/// Converts a held gyroscope gesture into ordinary relative mouse events.
/// All vectors are in device coordinates. No sensor samples go over the wire.
public struct PCMotionPointer {
    public enum Orientation { case portrait, upsideDown, landscapeLeft, landscapeRight }
    public typealias Vector = (x: Double, y: Double, z: Double)

    private var held = false
    private var reference: (time: Double, orientation: Orientation)?
    private var dx = 0.0, dy = 0.0

    public enum Response: Int, CaseIterable, Sendable {
        case fine = 600, standard = 900, fast = 1350
    }

    private let response: Response
    public init(response: Response = .standard) { self.response = response }

    public mutating func begin() {
        stop()
        held = true
    }

    public mutating func stop() {
        held = false
        reference = nil
        dx = 0
        dy = 0
    }

    public mutating func sample(time: Double, rate: Vector, gravity: Vector,
                                orientation: Orientation) -> PCInput? {
        guard held else { return nil }
        let norm = gravity.x * gravity.x + gravity.y * gravity.y + gravity.z * gravity.z
        guard time.isFinite, time >= 0, (0.8...1.2).contains(norm),
              abs(rate.x) <= 50, abs(rate.y) <= 50, abs(rate.z) <= 50 else {
            begin()
            return nil
        }
        let dt = time - (reference?.time ?? time)
        let rotated = reference?.orientation != orientation
        reference = (time, orientation)
        guard !rotated, dt > 0, dt <= 0.08 else {
            dx = 0
            dy = 0
            return nil
        }
        // Project gravity away from the pitch axis so a tilted grip cannot mix pitch into yaw.
        let sideways = orientation == .landscapeLeft || orientation == .landscapeRight
        let horizontal = (sideways ? rate.x * gravity.x : rate.y * gravity.y) + rate.z * gravity.z
        let vertical: Double
        switch orientation {
        case .portrait: vertical = -rate.x
        case .upsideDown: vertical = rate.x
        case .landscapeLeft: vertical = -rate.y
        case .landscapeRight: vertical = rate.y
        }
        // Preserve subpixel movement, but never queue a jump after a sudden wrist motion.
        func advance(_ remainder: Double, _ speed: Double) -> Double {
            guard abs(speed) >= 0.015 else { return 0 }
            return max(-80, min(80, remainder + speed * dt * Double(response.rawValue)))
        }
        dx = advance(dx, horizontal)
        dy = advance(dy, vertical)
        let x = Int(dx.rounded()), y = Int(dy.rounded())
        dx -= Double(x)
        dy -= Double(y)
        return x == 0 && y == 0 ? nil : .relative(x, y)
    }
}
