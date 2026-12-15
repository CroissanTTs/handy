#if targetEnvironment(simulator)
import Foundation

// A test-only companion for the simulator's temporary PCSession source.
// Thread-safe because the session queue and the UI are different executors.
public final class DecodeProbe: @unchecked Sendable {
    public static let shared = DecodeProbe()
    private let lock = NSLock()
    private var records: [[Double]] = []

    func decoded(_ sequence: UInt32, duration: Double) {
        let now = Double(DispatchTime.now().uptimeNanoseconds) / 1e9
        lock.lock()
        records.append([now, Double(sequence), duration * 1000])
        lock.unlock()
    }

    public func snapshot() -> [[Double]] {
        lock.lock()
        defer { lock.unlock() }
        return records
    }
}
#endif
