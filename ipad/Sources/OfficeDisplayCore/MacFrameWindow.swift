#if os(macOS)
import Foundation

/// One ordered media write. Keep metadata, never captured pixels or queued packets, until presentation.
struct MacFrameWindow {
    static let fpsLimit = 24
    static let maxFrames = 8
    private static let maxDelta = 24 * 1024
    private struct Flight {
        let number: UInt32
        let sent: TimeInterval
        let bytes: Int
    }

    private let bytesPerSecond: Int
    let byteLimit: Int
    private(set) var sequence: UInt32
    private var writing: UInt32?
    private var pending: [Flight] = []
    private(set) var pendingBytes = 0
    private var retired: UInt32 = 0
    private var draining = false
    private var videoPending = false
    private var earliest: TimeInterval = 0
    private var lastStart: TimeInterval = 0
    private var spacing: TimeInterval = 0
    private var nextCursor: TimeInterval?
    private var lastPresentationDelay: TimeInterval = 0
    private static let cursorInterval: TimeInterval = 0.05
    private var lastActivity: TimeInterval?
    private var waitingForIdlePong = false

    init(rateKbps: Int = 4096, sequence: UInt32 = 0) {
        self.sequence = sequence
        bytesPerSecond = rateKbps * 125
        byteLimit = min(64 * 1024, bytesPerSecond / 2)
    }

    var count: Int { pending.count }
    var ackDeadline: TimeInterval? { pending.first.map { $0.sent + 15 } }
    var canSample: Bool {
        writing == nil && !draining && count < Self.maxFrames && byteLimit - pendingBytes >= 24
    }
    /// nil permits an exclusive JPEG, AVC picture, resize or large delta on an empty window.
    var deltaLimit: Int? {
        pending.isEmpty ? nil : min(Self.maxDelta, byteLimit - pendingBytes)
    }

    func remaining(at now: TimeInterval) -> TimeInterval {
        let next = pending.isEmpty ? earliest : max(earliest, lastStart + spacing)
        return max(0, next - now)
    }

    /// Only sample the pointer on a fully presented canvas. Leave enough time
    /// for a cursor ACK before the next image, using the last observed delay.
    func cursorDelay(at now: TimeInterval) -> TimeInterval? {
        guard canSample, pending.isEmpty, let nextCursor,
              max(now, nextCursor) + max(Self.cursorInterval, lastPresentationDelay) < earliest
        else { return nil }
        return max(0, nextCursor - now)
    }

    mutating func cursorUnchanged(at now: TimeInterval) {
        nextCursor = now + Self.cursorInterval
    }

    mutating func sent(start: TimeInterval, now: TimeInterval, bytes: Int, delta: Bool,
                       video: Bool = false, earlyCursor: Bool = false) throws {
        guard canSample, !(video && delta), bytes >= 24, bytes <= OfficeWire.mediaLimit + OfficeWire.headerLength else {
            throw MacHostIdentity.Failure.protocolError
        }
        if earlyCursor, !delta || bytes != 24 || cursorDelay(at: start) != 0 {
            throw MacHostIdentity.Failure.protocolError
        }
        if let deltaLimit, !delta || bytes > deltaLimit { throw MacHostIdentity.Failure.protocolError }
        draining = earlyCursor || retired == 0 || !delta || bytes > min(Self.maxDelta, byteLimit)
        videoPending = video
        sequence &+= 1
        writing = sequence
        pending.append(Flight(number: sequence, sent: now, bytes: bytes))
        pendingBytes += bytes
        lastActivity = now
        waitingForIdlePong = false
        lastStart = start
        // Sending a pointer during a long wait adds to the outstanding charge.
        // Never replace the still-unpaid bytes of the previous desktop image.
        let charge = Double(bytes) / Double(bytesPerSecond)
        let base = earlyCursor ? max(now, earliest) : now
        earliest = max(start + 1 / Double(Self.fpsLimit), base + charge)
        let allowCursor = earlyCursor || (!video && draining && charge >= 0.125)
        nextCursor = allowCursor ? now + Self.cursorInterval : nil
    }

    /// Discard a sample that needed a larger packet. Resample after the last ACK, even
    /// if that ACK raced the encoder and has already emptied the window.
    mutating func waitForDrain() {
        draining = !pending.isEmpty
    }

    mutating func skipped(start: TimeInterval, now: TimeInterval) throws -> Bool {
        guard canSample, let lastActivity else { throw MacHostIdentity.Failure.protocolError }
        nextCursor = nil
        earliest = start + 0.125
        guard pending.isEmpty, now - lastActivity >= 3 else { return false }
        self.lastActivity = now
        waitingForIdlePong = true
        return true
    }

    mutating func idlePong() -> Bool {
        guard waitingForIdlePong, pending.isEmpty, writing == nil else { return false }
        waitingForIdlePong = false
        return true
    }

    /// Return the send time of the displayed sequence, not that of a later queued delta.
    /// Ignore only previously sent and retired numbers within the unambiguous serial half-range.
    mutating func acknowledge(_ number: UInt32?, at now: TimeInterval) throws -> TimeInterval? {
        guard let number else { throw MacHostIdentity.Failure.protocolError }
        guard let index = pending.firstIndex(where: { $0.number == number }) else {
            let last = sequence &- UInt32(count)
            guard last &- number < retired else { throw MacHostIdentity.Failure.protocolError }
            return nil
        }
        let sent = pending[index].sent
        retire(through: index, at: now)
        // Spread small packets across a long RTT. Reserve two slots for coalesced paints.
        lastPresentationDelay = max(0, now - sent)
        spacing = min(0.25, lastPresentationDelay / Double(Self.maxFrames - 2))
        return sent
    }

    /// video_error carries no sequence. It can retire only the one exclusive AVC picture.
    /// Keep its bandwidth charge and write barrier, without recording a presentation or RTT.
    mutating func rejectVideo(at now: TimeInterval) -> Bool {
        guard videoPending, count == 1 else { return false }
        retire(through: 0, at: now)
        return true
    }

    private mutating func retire(through index: Int, at now: TimeInterval) {
        videoPending = false
        for entry in pending.prefix(index + 1) { pendingBytes -= entry.bytes }
        pending.removeFirst(index + 1)
        retired = min(0x8000_0000, retired + UInt32(index + 1))
        if pending.isEmpty { draining = false }
        lastActivity = now
    }

    mutating func written(_ number: UInt32) -> Bool {
        guard writing == number else { return false }
        writing = nil
        return canSample
    }
}
#endif
