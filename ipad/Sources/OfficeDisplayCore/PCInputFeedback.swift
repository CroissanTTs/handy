import Foundation

/// Input to the first subsequent pixel frame covered by a cumulative acceptance.
/// This is a timing correlation. An unrelated app can change pixels too.
/// Keep only input classes, monotonic timestamps and frame sequence numbers.
public struct PCInputFeedback: Sendable {
    public enum Action: CaseIterable, Sendable { case left, right, typing, scroll }
    private struct Sample: Sendable {
        let number: UInt32
        let action: Action
        let received: TimeInterval
    }

    private var latest: [Action: Double] = [:]
    private var waiting: [Action: TimeInterval] = [:]
    private var sent: [Sample] = []
    private var lastReport: TimeInterval?
    public private(set) var count = 0

    public subscript(_ action: Action) -> Double? { latest[action] }

    mutating func note(_ input: PCInput, at time: TimeInterval) {
        switch input {
        case .click(_, _, 1, false), .button(1, false): waiting[.left] = time
        case .click(_, _, 3, false), .button(3, false): waiting[.right] = time
        case .key(let code, true):
            guard let key = PCKeys.macKey(code), !(54...62).contains(key) else { return }
            waiting[.typing] = time
        case .text(let text) where !text.isEmpty: waiting[.typing] = time
        case .scroll(let v, let h), .scrollAt(_, _, let v, let h):
            if v != 0 || h != 0 { waiting[.scroll] = time }
        default: break
        }
    }

    mutating func frame(_ number: UInt32, began: TimeInterval, cursorOnly: Bool, repair: Bool = false) {
        guard !waiting.isEmpty, !cursorOnly, !repair else { return }
        // At most one sample per action per in-flight frame. Coalesce repeated
        // inputs before capture (host) or the first frame header (viewer).
        for action in Action.allCases {
            guard let time = waiting[action], time <= began else { continue }
            waiting[action] = nil
            // A much later refresh after no visible response is not informative.
            if began - time <= 5 {
                sent.append(Sample(number: number, action: action, received: time))
            }
        }
        assert(sent.count <= PCPresentation.maxPending * Action.allCases.count)
    }

    /// Called only for a validated cumulative ACK. Serial numbers wrap at UInt32.max.
    /// Return true when the UI should refresh before the usual one-second update.
    mutating func acknowledge(_ number: UInt32, at now: TimeInterval) -> Bool {
        guard !sent.isEmpty else { return false }
        let before = count
        var covered = 0
        for sample in sent {
            guard number &- sample.number < 0x8000_0000 else { break }
            covered += 1
            if now >= sample.received {
                latest[sample.action] = (now - sample.received) * 1000
                count += 1
            }
        }
        sent.removeFirst(covered)
        guard count > before, lastReport.map({ now - $0 >= 1 }) ?? true else { return false }
        lastReport = now
        return true
    }

    mutating func discardPending() {
        waiting.removeAll()
        sent.removeAll()
    }
}
