import Foundation

/// Counts complete decoded frames. Acceptance means the UI callback returned, not display scanout.
public struct PCPresentationStats: Sendable {
    public fileprivate(set) var accepted = 0, coalesced = 0, discarded = 0
    /// Subset of accepted callbacks with no new desktop pixels since the previous acceptance.
    public fileprivate(set) var cursorOnly = 0
    public fileprivate(set) var pending = 0, peak = 0
    public fileprivate(set) var waitMS: Int?
}

/// Only metadata lives on the session queue. A cumulative ACK retires the covered prefix,
/// including across a UInt32 wrap. Obsolete geometry and failed video cannot enable input.
struct PCPresentation {
    static let maxPending = 128
    private var waiting = [(sequence: UInt32, decoded: TimeInterval, includesPixels: Bool)]()
    private(set) var stats = PCPresentationStats()

    /// A late ACK can cross a newer image already buffered on the main actor.
    /// In that case let the UI coalesce the whole slot. Otherwise the main
    /// timer can deliver an older image just before the native surface is ready.
    func conversionDeadline(_ deadline: TimeInterval?, replacingDeferred: Bool) -> TimeInterval? {
        waiting.isEmpty || replacingDeferred ? deadline : nil
    }

    mutating func decoded(_ sequence: UInt32, at time: TimeInterval, includesPixels: Bool = true) throws {
        guard waiting.count < Self.maxPending else { throw PCDecoder.Failure.sequence }
        waiting.append((sequence, time, includesPixels))
        stats.pending = waiting.count
        stats.peak = max(stats.peak, waiting.count)
    }

    mutating func accept(_ sequence: UInt32, at time: TimeInterval) -> Bool {
        guard let index = waiting.firstIndex(where: { $0.sequence == sequence }) else { return false }
        stats.waitMS = Int(max(0, time - waiting[index].decoded) * 1000)
        // A newer cursor can carry a coalesced image. Count the entire retired prefix once.
        if !waiting[...index].contains(where: { $0.includesPixels }) { stats.cursorOnly += 1 }
        stats.accepted += 1
        stats.coalesced += index
        waiting.removeFirst(index + 1)
        stats.pending = waiting.count
        return true
    }

    mutating func invalidate() {
        stats.discarded += waiting.count
        waiting.removeAll(keepingCapacity: true)
        stats.pending = 0
        stats.waitMS = nil
    }
}

/// Session queue to main actor. The scheduled callback owns no image. It picks up the
/// latest complete frame and statistics at execution time, even if the UI was asleep.
final class PCDisplayBuffer: @unchecked Sendable {
    struct Update {
        var invalidated = false
        var frame: PCFrame?
        var metrics: PCMetrics?
    }

    private let lock = NSLock()
    private var pending: Update?
    private var closed = false
    private var suspended = false
    private var deferred = false

    /// The main actor closes this gate immediately. Only the session queue
    /// may reopen it, after it has stopped publishing the previous picture.
    func suspend(_ value: Bool) {
        lock.lock()
        defer { lock.unlock() }
        suspended = value
        if value { pending = nil; deferred = false }
    }

    /// True only for the producer responsible for scheduling the next UI callback.
    func offer(_ event: PCEvent) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        guard !closed, !suspended else { return false }
        let schedule = pending == nil
        switch event {
        case .displayPending:
            pending = Update(invalidated: true)
            // Only wake an extra consumer if the original one is asleep.
            defer { deferred = false }
            return schedule || deferred
        case .frame(let frame):
            if schedule { pending = Update() }
            pending?.frame = frame
        case .metrics(let metrics):
            if schedule { pending = Update() }
            pending?.metrics = metrics
        default: return false
        }
        return schedule
    }

    /// Invalidations, the first fresh frame and standalone diagnostics
    /// never wait behind a local refresh limit.
    func deferPicture() -> Bool {
        lock.lock()
        defer { lock.unlock() }
        deferred = pending?.invalidated == false && pending?.frame != nil
        return deferred
    }

    func take() -> Update? {
        lock.lock()
        defer { lock.unlock() }
        defer { pending = nil; deferred = false }
        return pending
    }

    func close() {
        lock.lock()
        defer { lock.unlock() }
        closed = true
        deferred = false
        pending = nil
    }
}
