/// One physical keyboard and pointer, serialized by the Mac listener's main actor.
/// Each slot can hold a mapped key once, regardless of the VK or scan-code spelling.
struct MacInputOwnership {
    enum Owner { case primary, companion }
    private enum Control: Equatable {
        case key(UInt16), button(Int)

        var isButton: Bool {
            if case .button = self { return true }
            return false
        }
    }
    private struct Press {
        let owner: Owner
        let control: Control
        let up: PCInput
    }
    private var presses = [Press]()
    private var dragOwner: Owner?
    private var previousButtonOwner: Owner?
    private(set) var pointerEpoch: UInt64 = 0

    mutating func accept(_ input: PCInput, from owner: Owner) -> PCInput? {
        let control: Control, down: Bool, up: PCInput
        switch input {
        case .key(let code, let pressed):
            guard let key = PCKeys.receivedMacKey(code) else { return nil }
            control = .key(key)
            down = pressed
            up = .key(code, false)
        case .text: return input
        case .button(let number, let pressed), .click(_, _, let number, let pressed):
            guard dragOwner == nil || dragOwner == owner, (1...3).contains(number) else { return nil }
            control = .button(number)
            down = pressed
            up = .button(number, false)
        case .move, .relative, .scroll, .scrollAt:
            return dragOwner == nil || dragOwner == owner ? input : nil
        }
        let index = presses.firstIndex { $0.owner == owner && $0.control == control }
        if down {
            guard index == nil else { return nil }
            let first = !presses.contains { $0.control == control }
            presses.append(Press(owner: owner, control: control, up: up))
            if control.isButton {
                if previousButtonOwner != owner { pointerEpoch &+= 1 }
                previousButtonOwner = owner
                dragOwner = owner
            }
            return first ? input : nil
        }
        guard let index else { return nil }
        presses.remove(at: index)
        if control.isButton, !presses.contains(where: { $0.control.isButton }) {
            dragOwner = nil
        }
        return presses.contains { $0.control == control } ? nil : input
    }

    /// Called only for accepted input. Reuse the same normalized controls as
    /// the input router. No second key state to clear on pause or handoff.
    func expectsAnimation(_ accepted: PCInput, from owner: Owner) -> Bool {
        guard owner == .primary else { return false }
        switch accepted {
        case .key(let code, true):
            guard let arrow = PCKeys.receivedMacKey(code), arrow == 123 || arrow == 124 else { return false }
            return presses.contains {
                $0.owner == owner && ($0.control == .key(59) || $0.control == .key(62))
            }
        case .relative(0, 0):
            return false
        case .relative, .move:
            return dragOwner == owner && presses.contains { $0.control == .button(1) }
        default:
            return false
        }
    }

    /// A change of coordinate space invalidates both sets of held controls.
    mutating func release(_ owner: Owner? = nil) -> [PCInput] {
        // Even a completed click must not combine with the next controller,
        // a reconnected socket or the first input in a new coordinate space.
        if owner == nil || owner == previousButtonOwner {
            previousButtonOwner = nil
            pointerEpoch &+= 1
        }
        let pending = presses.reversed().filter { owner == nil || $0.owner == owner }
        return pending.compactMap { accept($0.up, from: $0.owner) }
    }
}
