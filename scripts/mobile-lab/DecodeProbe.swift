#if targetEnvironment(simulator) || (targetEnvironment(macCatalyst) && HANDY_HIDDEN_VIDEO)
import Foundation

// A test-only companion for the mobile lab's temporary PCSession source.
// Thread-safe because the session queue and the UI are different executors.
public final class DecodeProbe: @unchecked Sendable {
    public static let shared = DecodeProbe()
    private let lock = NSLock()
    private var records: [[Double]] = []
    private var received: [[Double]] = []

    func fragment(_ data: Data) {
        // F, V and H share the final-fragment flag and big-endian sequence.
        guard data.count >= 6, data[data.startIndex + 1] & 2 != 0 else { return }
        let now = Double(DispatchTime.now().uptimeNanoseconds) / 1e9
        let number = data.dropFirst(2).prefix(4).reduce(UInt32(0)) { $0 << 8 | UInt32($1) }
        lock.lock()
        received.append([now, Double(number)])
        lock.unlock()
    }

    func decoded(_ sequence: UInt32, duration: Double) {
        let now = Double(DispatchTime.now().uptimeNanoseconds) / 1e9
        lock.lock()
        records.append([now, Double(sequence), duration * 1000])
        lock.unlock()
    }

    public func snapshot() -> (decoded: [[Double]], received: [[Double]]) {
        lock.lock()
        defer { lock.unlock() }
        return (records, received)
    }
}
#endif
