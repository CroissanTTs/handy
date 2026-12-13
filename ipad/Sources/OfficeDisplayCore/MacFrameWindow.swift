#if os(macOS)
import Foundation

/// One full frame may be outstanding. Receive and write callbacks can arrive in either order.
/// Pacing uses a monotonic deadline, so time already spent encoding or awaiting ACK is not slept twice.
struct MacFrameWindow {
    static let fpsLimit = 24
    private enum Pending { case none, both, write, acknowledgement }
    private var pending = Pending.none
    private(set) var sequence: UInt32 = 0
    private var earliest: TimeInterval = 0
    private var lastActivity: TimeInterval?
    private var waitingForIdlePong = false

    func remaining(at now: TimeInterval) -> TimeInterval { max(0, earliest - now) }

    mutating func sent(start: TimeInterval, now: TimeInterval, bytes: Int, rateKbps: Int) throws {
        guard pending == .none else { throw MacHostIdentity.Failure.protocolError }
        sequence &+= 1
        pending = .both
        lastActivity = now
        waitingForIdlePong = false
        // Never queue a stale capture to wait for bandwidth. Charge this payload to the next start.
        earliest = max(start + 1 / Double(Self.fpsLimit), now + Double(bytes) / (Double(rateKbps) * 125))
    }

    /// A static capture consumes neither bandwidth credit nor a sequence number.
    /// Return true when the viewer needs a keepalive instead of media.
    mutating func skipped(start: TimeInterval, now: TimeInterval) throws -> Bool {
        guard pending == .none, let lastActivity else { throw MacHostIdentity.Failure.protocolError }
        earliest = start + 0.125
        guard now - lastActivity >= 3 else { return false }
        self.lastActivity = now
        waitingForIdlePong = true
        return true
    }

    mutating func idlePong() -> Bool {
        guard waitingForIdlePong, pending == .none else { return false }
        waitingForIdlePong = false
        return true
    }

    mutating func acknowledge(_ number: UInt32?) throws -> Bool {
        guard number == sequence else { throw MacHostIdentity.Failure.protocolError }
        switch pending {
        case .both: pending = .write
        case .acknowledgement: pending = .none
        default: throw MacHostIdentity.Failure.protocolError
        }
        return pending == .none
    }

    mutating func written() -> Bool {
        switch pending {
        case .both: pending = .acknowledgement
        case .write: pending = .none
        default: return false
        }
        return pending == .none
    }
}
#endif
