#if os(macOS)
import Foundation

/// Pacing for one approved viewer. Byte budgets and acknowledgment barriers apply to both rates.
public enum MacStreamCadence: Int, Sendable {
    case standard = 30
    case smooth = 60

    func permitsPointerRepair(rateKbps: Int) -> Bool { self == .smooth && rateKbps >= 1024 }
}

/// One ordered media write. Keep metadata, never captured pixels or queued packets, until presentation.
struct MacFrameWindow {
    enum EarlyUpdate: Sendable { case cursor, edit }
    static let fpsLimit = MacStreamCadence.standard.rawValue
    let cadence: MacStreamCadence
    static let maxFrames = 8
    private static let maxDelta = 24 * 1024
    // Only a rolling relative interval from the peer is used. Microseconds
    // straddling a refresh (e.g. 16,200 and 500) belong to the same cluster.
    private struct DisplayPhase {
        private var samples = [Int]()
        private var last: TimeInterval?
        private var eligible: TimeInterval = 0
        private var adjustmentUS = 0
        var hasFeedback: Bool { last != nil }

        mutating func reset() {
            samples.removeAll(keepingCapacity: true)
            last = nil
            adjustmentUS = 0
        }

        mutating func observe(_ us: Int?, at now: TimeInterval) {
            guard let us, OfficeWire.refreshRange.contains(us), now >= eligible else { return }
            if let last, !(0...0.09).contains(now - last) { reset() }
            last = now
            samples.append(us)
            guard samples.count == 16 else { return }
            var ordered = samples.sorted()
            samples.removeAll(keepingCapacity: true)
            // Measure the spread before choosing a correction. Splitting
            // at the correction threshold turns a tight 2–4 ms cluster
            // into apparent jitter. Only unwrap a group spanning a refresh.
            if ordered[12] - ordered[4] > 4_500 {
                ordered = ordered.map { $0 < 8_333 ? $0 + 16_667 : $0 }.sorted()
                guard ordered[12] - ordered[4] <= 4_500 else { return }
            }
            let median = ordered[8] % 16_667
            guard median < 3_500 || median > 7_000 else { return }
            let wait = median < 3_500 ? median + 16_667 : median
            // Target 5.5 ms ahead of a refresh. Only one correction per
            // second, spread over future captures. A large step can miss
            // an entire refresh and disturb hardware encoder timing.
            adjustmentUS = min(12_000, wait - 5_500)
            eligible = now + 1
        }

        mutating func take(at now: TimeInterval) -> TimeInterval {
            guard adjustmentUS > 0 else { return 0 }
            guard let last, (0..<0.09).contains(now - last) else {
                adjustmentUS = 0
                return 0
            }
            let step = min(4_000, adjustmentUS)
            adjustmentUS -= step
            return Double(step) / 1e6
        }
    }
    private var phase = DisplayPhase()

    // ScreenCaptureKit and the sender may both run at 60 Hz but wake at
    // different points in the interval. Track only actual surface offers.
    // A mouse event or an idle wake tells us nothing about display phase.
    private struct SurfacePhase {
        private(set) var latest: TimeInterval?
        private var regular = 0
        private var floor: TimeInterval?
        private var releaseAfter: TimeInterval?
        private var woke = false

        mutating func wake(at now: TimeInterval) -> Bool {
            guard regular == 4, let releaseAfter, now >= releaseAfter else { return false }
            self.releaseAfter = nil
            woke = true
            return true
        }

        mutating func cancelWake() {
            releaseAfter = nil
            woke = false
        }

        mutating func observe(_ now: TimeInterval) {
            if let latest, (0.015...0.0185).contains(now - latest) {
                regular = min(regular + 1, 4)
            } else {
                regular = 0
            }
            latest = now
        }

        mutating func next(start: TimeInterval, now: TimeInterval, period: TimeInterval,
                           deadline: TimeInterval, paid: TimeInterval, align: Bool) -> TimeInterval {
            // Move the clock forward by one period for each picture. No
            // continuous video group can gain more than one picture overall.
            let bound = max(start, (floor ?? (start - period)) + period)
            floor = bound
            let released = woke
            cancelWake()
            guard align, regular == 4, let latest, latest <= now, latest > start - period else {
                return deadline
            }
            // If a newer image arrived during compression it is already the
            // next source. Allow for jitter and avoid a large one-frame jump.
            let target = (latest > start ? latest : latest + period) + 0.0015
            let limit = max(bound, start + period * 2 / 3, paid, deadline - 0.003)
            releaseAfter = limit
            // If a real offer beat the timer, leave room for the next
            // callback. A missing offer still has a bounded fallback.
            if released && target > deadline { return min(target, deadline + 0.0015) }
            guard deadline - target > 0.0005 else { return deadline }
            return min(deadline, max(limit, target))
        }
    }
    private var surfacePhase = SurfacePhase()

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
    private var awaitingMotionAck = false
    private var reserveVideoSpace = false
    private var lastFastVideoAck: TimeInterval?
    private var shortenQueue = false
    private let pipelineVideo: Bool
    // A PC viewer can ACK a full H on its video surface before importing it
    // into a bitmap. Only the first pixel-bearing F needs that import.
    private enum VideoBase { case none, surface, patch(UInt32) }
    private let pcTiles: Bool
    private var videoBase = VideoBase.none
    private var videoPaidThrough: TimeInterval?
    private var moving = false
    private enum LastPayload { case video, smallDelta, other }
    private var lastPayload = LastPayload.other
    private var earliest: TimeInterval = 0
    private var retryAnchor: TimeInterval?
    private var lastStart: TimeInterval = 0
    private var idleStart: TimeInterval?
    private var lastIdleWake: TimeInterval?
    private var lastChange: TimeInterval?
    private var lastWheel: TimeInterval?
    private var wheelBegan: TimeInterval?
    private var lastMotion: TimeInterval?
    private var retriedMotionAt: TimeInterval?
    private(set) var waitingForMotionSurface = false
    var idleWait: Bool { idleStart != nil }

    /// A first duplicate can be followed immediately by input. Wait for
    /// a full quiet interval, without scheduling another timer or capture.
    func canPrepareFirstMotion(at now: TimeInterval) -> Bool {
        guard pcTiles, responsive, idleWait, let lastActivity else { return false }
        return now - lastActivity >= 0.125
    }

    /// Short 60 Hz waits alone need sub-millisecond leeway. Avoid strict
    /// timers on still desktops, slow links and exclusive refreshes.
    var needsPreciseTimer: Bool {
        pipelineVideo && cadence == .smooth && bytesPerSecond >= 4096 * 125 &&
            lastPayload != .other && moving && !draining && !idleWait &&
            count <= 2 && pendingBytes <= byteLimit / 2 && lastPresentationDelay < 2.0 / 60
    }
    private var spacing: TimeInterval = 0
    private var nextCursor: TimeInterval?
    private var lastPresentationDelay: TimeInterval = 0
    private var cursorInterval: TimeInterval { cadence == .smooth ? 1 / 60 : 0.05 }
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
    private var lastVideoPing: TimeInterval?
    private var waitingForIdlePong = false

    init(rateKbps: Int = 4096, sequence: UInt32 = 0, pipelineVideo: Bool = false,
         pcTiles: Bool = false, cadence: MacStreamCadence = .standard) {
        self.cadence = cadence
        self.sequence = sequence
        self.pipelineVideo = pipelineVideo
        self.pcTiles = pipelineVideo && pcTiles
        bytesPerSecond = rateKbps * 125
    }

    /// Debit previously sent bytes at their original rate, even if an ACK
    /// raced the socket completion. Retain the sequence and ACK history.
    mutating func changeBudget(_ rate: PCDisplayRate, at now: TimeInterval) -> Bool {
        guard canSample, pending.isEmpty, remaining(at: now) == 0 else { return false }
        bytesPerSecond = rate.rawValue * 125
        cancelScroll()
        phase.reset()
        surfacePhase = SurfacePhase()
        videoPaidThrough = nil
        lastFastVideoAck = nil
        shortenQueue = false
        moving = false
        retryAnchor = nil
        lastPayload = .other
        nextCursor = nil
        edit = EditPlan()
        return true
    }

    var count: Int { pending.count }
    var ackDeadline: TimeInterval? { pending.first.map { $0.sent + 15 } }
    var canSample: Bool {
        let room = byteLimit - pendingBytes
        guard writing == nil, !draining, count < Self.maxFrames, room >= 24 else { return false }
        guard pipelineVideo, videoPending, cadence == .smooth, count >= 2 else { return true }
        if shortenQueue && count >= 3 { return false }
        // On a slow split stream the source advances several ticks per sample.
        // A small P-picture at a turning point is a poor estimate for the next
        // one. Keep a quarter of the byte window available before encoding.
        // A partial ACK can reopen it without draining or resetting the GOP.
        if reserveVideoSpace && room < byteLimit / 4 { return false }
        // Encoding a P picture that cannot be sent destroys its reference chain.
        // Stop before sampling when even the smaller of two recent pictures
        // would not fit. Cap the estimate at one tick so a large keyframe or
        // burst cannot stall a healthy stream. A partial ACK can reopen this
        // window immediately. The caller samples the latest surface then.
        let recent = min(pending[count - 1].bytes, pending[count - 2].bytes)
        return room >= min(recent, bytesPerSecond / cadence.rawValue)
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
        guard !pending.isEmpty else { return max(0, earliest - now) }
        var interval = spacing
        // Small scroll deltas take a fraction of a frame to transfer. Use the
        // same single spare slot as video only while every outstanding packet
        // is small. Never advance a byte deadline or the source cadence.
        if pcTiles, cadence == .smooth, bytesPerSecond >= 4096 * 125,
           !videoPending, !draining, (0.100...0.250).contains(lastPresentationDelay),
           wheelBegan != nil, let lastWheel, (0..<0.5).contains(now - lastWheel),
           pending.allSatisfy({ $0.bytes <= 2048 }) {
            interval = lastPresentationDelay / Double(Self.maxFrames - 1)
        }
        return max(0, max(earliest, lastStart + interval) - now)
    }

    /// Only send early feedback on a fully presented canvas. Leave enough time
    /// for its ACK before the next image, using the last observed delay.
    func cursorDelay(at now: TimeInterval) -> TimeInterval? {
        guard canSample, pending.isEmpty, let nextCursor,
              max(now, nextCursor) + max(cursorInterval, lastPresentationDelay) < earliest
        else { return nil }
        return max(0, nextCursor - now)
    }

    mutating func cursorUnchanged(at now: TimeInterval) {
        edit.started = nil
        nextCursor = now + cursorInterval
    }

    /// Retain a time only. Coalesce successive keys without pushing the deadline
    /// back forever. Wheel motion supersedes a pending small-edit check.
    @discardableResult
    mutating func noteInput(_ input: PCInput, at now: TimeInterval,
                            primary: Bool = true, animated: Bool = false) -> Bool {
        if !primary {
            lastMotion = nil
            waitingForMotionSurface = false
        } else if animated {
            lastMotion = now
        } else {
            switch input {
            case .text, .button(_, true), .click(_, _, _, true), .key(_, true):
                // A new edit cancels speculation. Releasing the keys of
                // a shortcut usually precedes the compositor's first frame.
                cancelScroll()
            default: break
            }
        }
        // The input router already delivered Control. Sampling its unchanged
        // desktop now can consume the only idle wake before the arrow arrives.
        // A display update, the next key, or Control-up still wakes normally.
        if primary, !animated, idleWait, pcTiles, responsive,
           case .key(let code, true) = input, let key = PCKeys.receivedMacKey(code),
           key == 59 || key == 62 { return false }
        switch input {
        case .button, .click, .key, .text:
            lastEdit = now
            if edit.requested == nil { edit.requested = now }
            return cadence == .smooth ? noteDisplayChange(at: now) : shortenIdleWait(after: now)
        case let .scroll(v, h), let .scrollAt(_, _, v, h):
            guard v != 0 || h != 0 else { return false }
            lastEdit = nil
            edit.requested = nil
            edit.retry = false
            edit.cursorsWhileWaiting = 0
            // A wheel packet can beat the application's first repaint. Wake
            // both rates, keeping the low-bandwidth profile conservative.
            if bytesPerSecond >= 1024 * 125 {
                // Several packets in the same refresh can be a single
                // notch. Also handle trackpads sending sub-tick increments.
                if !primary { wheelBegan = nil }
                else if let lastWheel, let wheelBegan, (0..<0.12).contains(now - lastWheel) {
                    if now - wheelBegan >= 1.0 / 60 { lastMotion = now }
                } else { wheelBegan = now }
                lastWheel = now
                return noteDisplayChange(at: now)
            }
        case .move, .relative: break
        }
        return cadence == .smooth && noteDisplayChange(at: now)
    }

    /// Forget only speculative motion, never outstanding byte or ACK debt.
    mutating func cancelScroll() {
        lastWheel = nil
        wheelBegan = nil
        lastMotion = nil
        waitingForMotionSurface = false
    }

    private var clearMotionWindow: Bool {
        pipelineVideo && cadence == .smooth && bytesPerSecond >= 4096 * 125 &&
            pending.isEmpty && canSample
    }

    private var responsive: Bool { lastPresentationDelay < 2.0 / 60 && clearMotionWindow }

    /// Choosing an independent video picture in place of a large JPEG is
    /// useful even on a long link. Only a fast link may shorten a wait.
    func expectsMotion(at now: TimeInterval) -> Bool {
        guard pcTiles, let lastMotion, (0..<0.15).contains(now - lastMotion) else { return false }
        return clearMotionWindow && remaining(at: now) == 0
    }

    /// Try a small lossless update only on a clear, fully acknowledged
    /// link. A change in input, rate, or source invalidates the opportunity.
    func canRepairAfterScroll(at now: TimeInterval, lastInput: TimeInterval?) -> Bool {
        guard let lastWheel, lastWheel == lastInput, (0.25..<1).contains(now - lastWheel),
              canSample, pending.isEmpty, remaining(at: now) == 0,
              lastPresentationDelay < 2 / Double(cadence.rawValue) else { return false }
        return true
    }

    /// Only a completed capture can release a paid, active video timer.
    /// Input or display invalidation alone may interrupt speculative idle sleep.
    @discardableResult
    mutating func noteDisplayChange(at now: TimeInterval, surface: Bool = false,
                                    waitingForPace: Bool = false) -> Bool {
        // A callback may arrive while the encoder compares an older image.
        // Keep only its time so an unchanged sample cannot swallow this wake.
        if cadence == .smooth {
            lastChange = now
            if surface && pcTiles && bytesPerSecond >= 4096 * 125 {
                surfacePhase.observe(now)
                if waitingForPace, waitingForMotionSurface, responsive, now < earliest {
                    resumeMotion(at: now)
                    return true
                }
                if waitingForPace, canSample, needsPreciseTimer, !phase.hasFeedback,
                   now < earliest, pending.isEmpty || now >= lastStart + spacing,
                   surfacePhase.wake(at: now) {
                    earliest = now
                    return true
                }
            }
        }
        guard let idleStart, now >= idleStart, canSample,
              pending.isEmpty || (cadence == .smooth && pipelineVideo) else { return false }
        let next = max(idleStart + 1 / Double(cadence.rawValue), now)
        guard next < earliest else { return false }
        earliest = next
        self.idleStart = nil
        return true
    }

    /// Only shorten an idle wait, never a bandwidth charge. Give the
    /// application time to repaint and coalesce key repeats.
    private mutating func shortenIdleWait(after input: TimeInterval) -> Bool {
        guard let idleStart, pending.isEmpty, canSample,
              lastIdleWake.map({ input - $0 >= 0.125 }) ?? true else { return false }
        let sooner = max(idleStart + 1 / Double(cadence.rawValue), input + 0.02)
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
        waitingForMotionSurface = false
        let pipelined = video && pipelineVideo
        let motionStart = pipelined && videoPaidThrough == nil && expectsMotion(at: start)
        let firstMotion = motionStart && responsive
        // A short desktop switch can finish within one round trip. Its
        // previous still image says little about the size of the next P
        // picture. Keep the normal limit until we hear about this burst.
        if !pipelined || videoPaidThrough == nil { awaitingMotionAck = motionStart }
        draining = early != nil || retired == 0 ||
            (pipelined ? bytes > byteLimit : !delta || bytes > min(Self.maxDelta, byteLimit))
        videoPending = video
        // Freeze the estimate on submission. A partial ACK during encoding
        // may increase the delay estimate but must never take away credit.
        let smoothVideo = pipelined && pcTiles && cadence == .smooth && bytesPerSecond >= 4096 * 125
        reserveVideoSpace = smoothVideo && !awaitingMotionAck && lastPresentationDelay >= 0.100
        // A previously quick stream can build up several stale pictures when
        // capacity drops. Enter at four display ticks and release below two.
        // A consistently long route needs the full pipeline. Do not carry a
        // short delay observation beyond one ACK timeout or into a new stream.
        if !smoothVideo { lastFastVideoAck = nil }
        let recentlyFast = lastFastVideoAck.map { (0..<15).contains(now - $0) } ?? false
        shortenQueue = recentlyFast && lastPresentationDelay >= (shortenQueue ? 2.0 : 4.0) / 60
        sequence &+= 1
        if pcTiles {
            if !delta { videoBase = video ? .surface : .none }
            else if bytes > 24, case .surface = videoBase { videoBase = .patch(sequence) }
        }
        writing = sequence
        pending.append(Flight(number: sequence, sent: now, bytes: bytes))
        pendingBytes += bytes
        lastActivity = now
        waitingForIdlePong = false
        // A split 60 Hz viewer may be watching a physical mouse. A cursor-only
        // packet cannot rely on a screen change or an incoming input to wake us.
        let motion = video || (delta && (bytes > 24 || cadence == .smooth))
        moving = pipelineVideo && early == nil && motion
            && lastStart > 0 && start - lastStart < 2 / Double(cadence.rawValue)
        lastStart = start
        // A cursor (24 bytes) or a copy/scroll update is cheap enough to
        // keep the 60 Hz deadline while it is the only packet in flight.
        if video { lastPayload = .video }
        else if delta && bytes <= 2048 && pending.count == 1 { lastPayload = .smallDelta }
        else { lastPayload = .other }
        idleStart = nil
        // Sending feedback during a long wait adds to the outstanding charge.
        // Never replace the still-unpaid bytes of the previous desktop image.
        let charge = Double(bytes) / Double(bytesPerSecond)
        let period = 1 / Double(cadence.rawValue)
        // The prior write can travel while the next video frame is being encoded.
        let paid: TimeInterval
        if pipelined {
            // On a clear, confirmed motion start the first independent frame
            // can cost more than a tick to draw and encode. Count that work
            // (at most half an extra tick), never time spent idle or stalled.
            // Keep at least 1/8 tick of the original charge after submission.
            let overlap = firstMotion && now - start < 2 * period && charge <= 2 * period
                ? min(1.5 * period, max(period, charge - period / 8)) : period
            let anchor = max(start, now - overlap)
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
        // A duplicate can be retried at the source's actual deadline.
        // Preserve the original clock for a successful H retry. The same
        // slip bound and byte ledger still apply to the next capture.
        let retrying = retryAnchor != nil
        let scheduled = pipelined ? (retryAnchor ?? earliest) : earliest
        retryAnchor = nil
        let slip = start - scheduled
        let lightDelta = moving && !video && !draining && pending.count == 1
            && charge <= period / 4 && lastPresentationDelay < period
        // At 60 Hz a normal scheduler slip is a larger fraction of a frame.
        // Keep the display clock for healthy, lightly queued H groups only.
        let lightVideo = cadence == .smooth && moving && video && !draining
            && pending.count <= 2 && pendingBytes <= byteLimit / 2
            && (charge <= period * 1.25 || (charge <= period * 2 && paid <= scheduled + period))
            && lastPresentationDelay < period * 2
        let tolerance = lightDelta || lightVideo ? period / 2 : period / 6
        let onTime = pipelineVideo && early == nil && scheduled > 0 && slip >= 0 && slip <= tolerance
        let anchor = onTime ? max(scheduled, start - period / 3) : start
        if !pipelined { phase.reset() }
        let delay = lightVideo && onTime && paid <= anchor + period ? phase.take(at: now) : 0
        earliest = max(anchor + period + delay, paid)
        if pcTiles && pipelined && cadence == .smooth && bytesPerSecond >= 4096 * 125 {
            earliest = surfacePhase.next(start: start, now: now, period: period, deadline: earliest, paid: paid,
                                         align: lightVideo && onTime && !retrying && !phase.hasFeedback && delay == 0)
        } else {
            surfacePhase = SurfacePhase()
        }
        let allowCursor = early != nil || (!video && draining && charge >= 0.125)
        nextCursor = allowCursor ? now + cursorInterval : nil
        if early == .cursor, edit.requested != nil, edit.bytes >= 40, edit.attempts > 0 {
            edit.cursorsWhileWaiting = min(2, edit.cursorsWhileWaiting + 1)
            nextCursor = min(now + cursorInterval, max(now + 1 / Double(cadence.rawValue), edit.next))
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

    // One stale read consumed no frame and no bytes. Spend that already-paid slot
    // when the compositor supplies a surface, without polling or moving the next frame up.
    private mutating func resumeMotion(at now: TimeInterval) {
        waitingForMotionSurface = false
        retriedMotionAt = now
        earliest = now
    }

    mutating func skipped(start: TimeInterval, now: TimeInterval, videoDropped: Bool = false) throws -> Bool {
        guard canSample, lastActivity != nil else { throw MacHostIdentity.Failure.protocolError }
        waitingForMotionSurface = false
        nextCursor = nil
        retryAnchor = nil
        surfacePhase.cancelWake()
        edit = EditPlan()
        // At a change of direction several source ticks can land on the
        // same integer pixel. Only a recent split 60 Hz video may poll for
        // up to three more ticks. A duplicate never extends this deadline.
        let turning = pipelineVideo && cadence == .smooth && lastPayload == .video &&
            start >= lastStart && start - lastStart < 4 / Double(cadence.rawValue)
        // A skipped encode was a changed image. The IDR before it may have
        // cost more than four ticks. Do not mistake that delay for idle time,
        // spend credit early or retry at the duplicate-surface deadline.
        // A capture begun less than one tick after a wheel event can
        // still contain the old surface. Recheck at the next tick, never
        // extending that window with duplicates or bypassing a byte charge.
        let awaitingScroll = lastWheel.map { now >= $0 && start - $0 < 1 / Double(cadence.rawValue) } ?? false
        // The compositor can publish several identical surfaces while a
        // gesture starts. At most two additional ticks on an empty, fast
        // window. Duplicates never extend the deadline or generate packets.
        let awaitingMotion = lastMotion.map { (0..<3.0 / 60).contains(now - $0) } == true && responsive
        if videoDropped || moving || turning || awaitingScroll || awaitingMotion ||
            (lastChange.map { $0 >= start } ?? false) {
            idleStart = nil
            lastChange = nil
            let period = 1 / Double(cadence.rawValue)
            // The capture clock can recover part of a late wake. If that
            // earlier read still got the previous surface, sample once at
            // its actual refresh deadline instead of losing a whole tick.
            // Only an already paid, healthy H group can use this retry.
            let retry = !videoDropped && turning && moving && start >= earliest && start - lastStart >= period * 2 / 3
                && start < lastStart + period && (videoPaidThrough ?? .infinity) <= start
                && pending.count <= 2 && pendingBytes <= byteLimit / 2 && lastPresentationDelay < period * 2
            moving = false
            let gesture = awaitingScroll && wheelBegan != nil ? lastWheel : (awaitingMotion ? lastMotion : nil)
            if let gesture, !retry, !videoDropped, pcTiles, responsive, start >= earliest,
               start >= lastStart + period, now < start + period,
               retriedMotionAt.map({ gesture > $0 && start >= $0 + period }) ?? true {
                // The notification can race an asynchronous comparison of the previous pixels.
                if let offer = surfacePhase.latest, offer > start, offer <= now {
                    resumeMotion(at: now)
                    return false
                }
                waitingForMotionSurface = true
            }
            if retry { retryAnchor = earliest }
            earliest = retry ? lastStart + period : max(earliest, start + period)
            return false
        }
        // A speculative duplicate is not a drain barrier. A fresh surface can
        // interrupt this wait while an older small packet awaits its ACK.
        // remaining(at:), canSample and deltaLimit still bound the next write.
        idleStart = pending.isEmpty || (cadence == .smooth && pipelineVideo) ? start : nil
        videoPaidThrough = nil
        lastFastVideoAck = nil
        shortenQueue = false
        phase.reset()
        surfacePhase = SurfacePhase()
        earliest = start + 0.125
        // Capture and encode suspend. Preserve an input received after the
        // sampled image was taken even if that image turned out unchanged.
        if let lastEdit, lastEdit >= start { _ = shortenIdleWait(after: lastEdit) }
        lastEdit = nil
        return idlePing(at: now)
    }

    mutating func mediaPing(at now: TimeInterval) -> Bool {
        guard sequence.isMultiple(of: 4) else { return false }
        // A split smooth stream already provides an ACK on presentation.
        // Retain the first normal probe and the idle heartbeat interval.
        // Input, pause and resize probes have their own independent fences.
        guard pcTiles, cadence == .smooth, videoPending else { return true }
        if let lastVideoPing, (0..<3).contains(now - lastVideoPing) { return false }
        lastVideoPing = now
        return true
    }

    mutating func idlePing(at now: TimeInterval) -> Bool {
        guard let lastActivity, pending.isEmpty, writing == nil, now - lastActivity >= 3 else { return false }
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
    mutating func acknowledge(_ number: UInt32?, at now: TimeInterval,
                              refreshUS: Int? = nil) throws -> TimeInterval? {
        guard let number else { throw MacHostIdentity.Failure.protocolError }
        guard let index = pending.firstIndex(where: { $0.number == number }) else {
            let last = sequence &- UInt32(count)
            guard last &- number < retired else { throw MacHostIdentity.Failure.protocolError }
            return nil
        }
        let sent = pending[index].sent
        if pcTiles, videoPending, cadence == .smooth, bytesPerSecond == 4096 * 125,
           moving, index == 0, count <= 3, pendingBytes <= byteLimit,
           (0...0.030).contains(now - sent) {
            phase.observe(refreshUS, at: now)
        } else { phase.reset() }
        let reserve = videoPending && pipelineVideo ? 1 : 2
        awaitingMotionAck = false
        if videoPending && pcTiles && (0..<2.0 / 60).contains(now - sent) {
            lastFastVideoAck = now
        }
        retire(through: index, at: now)
        // Keep room for coalesced paints, with at least one free slot on long links.
        lastPresentationDelay = max(0, now - sent)
        spacing = min(0.25, lastPresentationDelay / Double(Self.maxFrames - reserve))
        return sent
    }

    /// A failed decoder or surface import ignores dependent frames and omits
    /// their ACKs. Keep write completion, sequence and byte pacing intact.
    mutating func rejectVideo(at now: TimeInterval) -> Bool {
        guard !pending.isEmpty else { return false }
        if !videoPending {
            guard case .patch = videoBase else { return false }
        }
        videoBase = .none
        phase.reset()
        surfacePhase = SurfacePhase()
        videoPaidThrough = nil
        lastFastVideoAck = nil
        shortenQueue = false
        moving = false
        retryAnchor = nil
        lastPayload = .other
        retire(through: count - 1, at: now)
        return true
    }

    private mutating func retire(through index: Int, at now: TimeInterval) {
        if index == count - 1 { videoPending = false }
        for entry in pending.prefix(index + 1) {
            if case let .patch(number) = videoBase, entry.number == number { videoBase = .none }
            pendingBytes -= entry.bytes
        }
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
