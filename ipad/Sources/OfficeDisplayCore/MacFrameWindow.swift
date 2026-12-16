#if os(macOS)
import Foundation

/// One ordered media write. Keep metadata, never captured pixels or queued packets, until presentation.
struct MacFrameWindow {
    enum EarlyUpdate: Sendable { case cursor, edit }
    static let fpsLimit = 30
    static let maxFrames = 8
    private static let maxDelta = 24 * 1024
    private struct Flight {
        let number: UInt32
        let sent: TimeInterval
        let bytes: Int
    }

    private var bytesPerSecond: Int
    var byteLimit: Int { min(64 * 1024, bytesPerSecond / 2) }
    private(set) var sequence: UInt32
    private var writing: UInt32?
    private var pending: [Flight] = []
    private(set) var pendingBytes = 0
    private var retired: UInt32 = 0
    private var draining = false
    private var videoPending = false
    private let pipelineVideo: Bool
    private var videoPaidThrough: TimeInterval?
    private var moving = false
    private var earliest: TimeInterval = 0
    private var lastStart: TimeInterval = 0
    private var idleStart: TimeInterval?
    private var lastIdleWake: TimeInterval?
    var idleWait: Bool { idleStart != nil }
    private var spacing: TimeInterval = 0
    private var nextCursor: TimeInterval?
    private var lastPresentationDelay: TimeInterval = 0
    private static let cursorInterval: TimeInterval = 0.05
    private struct EditPlan {
        var bytes = 0
        var attempts = 3
        var requested: TimeInterval?
        var started: TimeInterval?
        var next: TimeInterval = 0
        var retry = false
        var cursorsWhileWaiting = 0
    }
    private var edit = EditPlan()
    private var lastEdit: TimeInterval?
    private var lastActivity: TimeInterval?
    private var waitingForIdlePong = false

    init(rateKbps: Int = 4096, sequence: UInt32 = 0, pipelineVideo: Bool = false) {
        self.sequence = sequence
        self.pipelineVideo = pipelineVideo
        bytesPerSecond = rateKbps * 125
    }

    /// Debit previously sent bytes at their original rate, even if an ACK
    /// raced the socket completion. Retain the sequence and ACK history.
    mutating func changeBudget(_ rate: PCDisplayRate, at now: TimeInterval) -> Bool {
        guard canSample, pending.isEmpty, remaining(at: now) == 0 else { return false }
        bytesPerSecond = rate.rawValue * 125
        videoPaidThrough = nil
        moving = false
        nextCursor = nil
        edit = EditPlan()
        return true
    }

    var count: Int { pending.count }
    var ackDeadline: TimeInterval? { pending.first.map { $0.sent + 15 } }
    var canSample: Bool {
        writing == nil && !draining && count < Self.maxFrames && byteLimit - pendingBytes >= 24
    }
    /// Never mix AVC and non-AVC flights. A video_error does not carry a sequence.
    var videoLimit: Int? {
        pipelineVideo && videoPending ? byteLimit - pendingBytes : nil
    }
    /// nil permits an exclusive JPEG, first AVC picture, resize or large delta on an empty window.
    var deltaLimit: Int? {
        pending.isEmpty ? nil : min(Self.maxDelta, byteLimit - pendingBytes)
    }

    func remaining(at now: TimeInterval) -> TimeInterval {
        let next = pending.isEmpty ? earliest : max(earliest, lastStart + spacing)
        return max(0, next - now)
    }

    /// Only send early feedback on a fully presented canvas. Leave enough time
    /// for its ACK before the next image, using the last observed delay.
    func cursorDelay(at now: TimeInterval) -> TimeInterval? {
        guard canSample, pending.isEmpty, let nextCursor,
              max(now, nextCursor) + max(Self.cursorInterval, lastPresentationDelay) < earliest
        else { return nil }
        return max(0, nextCursor - now)
    }

    mutating func cursorUnchanged(at now: TimeInterval) {
        edit.started = nil
        nextCursor = now + Self.cursorInterval
    }

    /// Retain a time only. Coalesce successive keys without pushing the deadline
    /// back forever. Wheel motion supersedes a pending small-edit check.
    @discardableResult
    mutating func noteInput(_ input: PCInput, at now: TimeInterval) -> Bool {
        switch input {
        case .button, .click, .key, .text:
            lastEdit = now
            if edit.requested == nil { edit.requested = now }
            return shortenIdleWait(after: now)
        case .scroll, .scrollAt:
            lastEdit = nil
            edit.requested = nil
            edit.retry = false
            edit.cursorsWhileWaiting = 0
        case .move, .relative: break
        }
        return false
    }

    /// Only shorten an idle wait, never a bandwidth charge. Give the
    /// application time to repaint and coalesce key repeats.
    private mutating func shortenIdleWait(after input: TimeInterval) -> Bool {
        guard let idleStart, pending.isEmpty, canSample,
              lastIdleWake.map({ input - $0 >= 0.125 }) ?? true else { return false }
        let sooner = max(idleStart + 1 / Double(Self.fpsLimit), input + 0.02)
        guard sooner < earliest else { return false }
        earliest = sooner
        self.idleStart = nil
        lastIdleWake = input
        return true
    }

    /// After a brief burst of two cursors, a pending click or typed edit takes
    /// priority at the next eligible slot, even if the mouse keeps moving.
    mutating func beginEditAfterCursor(at now: TimeInterval) -> Int? {
        guard edit.cursorsWhileWaiting >= 2 else { return nil }
        return beginEdit(at: now)
    }

    /// Consume a request before suspending capture so new input cannot be lost.
    /// A still-unchanged desktop gets one retry for UI work arriving a little later.
    mutating func beginEdit(at now: TimeInterval) -> Int? {
        guard edit.bytes >= 40, edit.attempts > 0, edit.started == nil,
              cursorDelay(at: now) == 0, earliest - now >= 0.125, now >= edit.next,
              edit.requested.map({ now - $0 >= 0.04 }) ?? edit.retry else { return nil }
        edit.cursorsWhileWaiting = 0
        edit.attempts -= 1
        edit.started = now
        edit.next = now + 0.125
        edit.retry = edit.requested != nil
        edit.requested = nil
        return edit.bytes
    }

    mutating func deferLargeEdit() { edit.retry = false }

    mutating func sent(start: TimeInterval, now: TimeInterval, bytes: Int, delta: Bool,
                       video: Bool = false, early: EarlyUpdate? = nil) throws {
        guard canSample, !(video && delta), bytes >= 24, bytes <= OfficeWire.mediaLimit + OfficeWire.headerLength else {
            throw MacHostIdentity.Failure.protocolError
        }
        if let early {
            let fits = early == .cursor ? bytes == 24 : edit.started == start && bytes >= 40 && bytes <= edit.bytes
            guard delta, fits, cursorDelay(at: start) == 0 else { throw MacHostIdentity.Failure.protocolError }
        }
        if let videoLimit {
            guard video, bytes <= videoLimit else { throw MacHostIdentity.Failure.protocolError }
        } else if let deltaLimit, !delta || bytes > deltaLimit { throw MacHostIdentity.Failure.protocolError }
        let pipelined = video && pipelineVideo
        draining = early != nil || retired == 0 ||
            (pipelined ? bytes > byteLimit : !delta || bytes > min(Self.maxDelta, byteLimit))
        videoPending = video
        sequence &+= 1
        writing = sequence
        pending.append(Flight(number: sequence, sent: now, bytes: bytes))
        pendingBytes += bytes
        lastActivity = now
        waitingForIdlePong = false
        moving = pipelineVideo && early == nil && (video || (delta && bytes > 24))
            && lastStart > 0 && start - lastStart < 2 / Double(Self.fpsLimit)
        lastStart = start
        idleStart = nil
        // Sending feedback during a long wait adds to the outstanding charge.
        // Never replace the still-unpaid bytes of the previous desktop image.
        let charge = Double(bytes) / Double(bytesPerSecond)
        let period = 1 / Double(Self.fpsLimit)
        // The prior write can travel while the next video frame is being encoded.
        // Credit at most one capture interval, retaining all unpaid byte charges.
        let paid: TimeInterval
        if pipelined {
            let anchor = max(start, now - period)
            // Variable-size P-pictures can earn up to 120 ms (at most 64 KiB)
            // for the next burst. No credit from a stall or a different stream.
            if let prior = videoPaidThrough, anchor - prior <= 0.25 {
                let spare = min(0.12, Double(byteLimit) / Double(bytesPerSecond))
                paid = max(prior, anchor - spare) + charge
            } else {
                paid = max(earliest, anchor) + charge
            }
            videoPaidThrough = paid
        } else {
            videoPaidThrough = nil
            paid = (early != nil ? max(now, earliest) : now) + charge
        }
        // On a clear split link, a small delta can tolerate a late wake
        // without moving every later deadline. Never recover more than a
        // third of one period or carry a missed frame into the next slot.
        let slip = start - earliest
        let lightDelta = moving && !video && !draining && pending.count == 1
            && charge <= period / 4 && lastPresentationDelay < period
        let tolerance = lightDelta ? period / 2 : period / 6
        let onTime = pipelineVideo && early == nil && earliest > 0 && slip >= 0 && slip <= tolerance
        let anchor = onTime ? max(earliest, start - period / 3) : start
        earliest = max(anchor + period, paid)
        let allowCursor = early != nil || (!video && draining && charge >= 0.125)
        nextCursor = allowCursor ? now + Self.cursorInterval : nil
        if early == .cursor, edit.requested != nil, edit.bytes >= 40, edit.attempts > 0 {
            edit.cursorsWhileWaiting = min(2, edit.cursorsWhileWaiting + 1)
            nextCursor = min(now + Self.cursorInterval, max(now + 1 / Double(Self.fpsLimit), edit.next))
        }
        if early == .edit {
            edit.started = nil
            edit.bytes -= bytes
            edit.retry = false
        } else if early == nil {
            // At most three extra captures per exclusive image, never more than
            // 100 ms of traffic or one eighth of the original framed bytes.
            let limit = allowCursor && charge >= 0.25 ? min(16 * 1024, bytesPerSecond / 10, bytes / 8) : 0
            // Input accepted during capture or JPEG encoding may not be in this image yet.
            edit = EditPlan(bytes: limit, requested: lastEdit.flatMap { $0 >= start ? $0 : nil })
            lastEdit = nil
        }
    }

    /// Discard a sample that needed a larger packet. Resample after the last ACK, even
    /// if that ACK raced the encoder and has already emptied the window.
    mutating func waitForDrain() {
        draining = !pending.isEmpty
    }

    mutating func skipped(start: TimeInterval, now: TimeInterval) throws -> Bool {
        guard canSample, let lastActivity else { throw MacHostIdentity.Failure.protocolError }
        nextCursor = nil
        edit = EditPlan()
        // A single duplicate at a moving source's refresh boundary is not
        // evidence of idle. Probe once at normal cadence, then return to 8 Hz.
        if moving {
            moving = false
            earliest = start + 1 / Double(Self.fpsLimit)
            return false
        }
        idleStart = pending.isEmpty ? start : nil
        videoPaidThrough = nil
        earliest = start + 0.125
        // Capture and encode suspend. Preserve an input received after the
        // sampled image was taken even if that image turned out unchanged.
        if let lastEdit, lastEdit >= start { _ = shortenIdleWait(after: lastEdit) }
        lastEdit = nil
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
        let reserve = videoPending && pipelineVideo ? 1 : 2
        retire(through: index, at: now)
        // Keep room for coalesced paints, with at least one free slot on long links.
        lastPresentationDelay = max(0, now - sent)
        spacing = min(0.25, lastPresentationDelay / Double(Self.maxFrames - reserve))
        return sent
    }

    /// A decoder waiting for a clean canvas will ignore queued AVC predictors.
    /// Retire only the outstanding all-AVC group, preserving the write and byte barriers.
    mutating func rejectVideo(at now: TimeInterval) -> Bool {
        guard videoPending, !pending.isEmpty else { return false }
        videoPaidThrough = nil
        moving = false
        retire(through: count - 1, at: now)
        return true
    }

    private mutating func retire(through index: Int, at now: TimeInterval) {
        if index == count - 1 { videoPending = false }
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
