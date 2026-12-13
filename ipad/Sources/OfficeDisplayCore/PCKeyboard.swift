/// Translates only explicitly focused Mac key events. The binding chosen on key-down
/// stays attached to that physical key until key-up, even if modifiers change first.
public struct PCKeyboard {
    public enum Command: Equatable { case control, system }

    public let command: Command
    private var pressed: [(key: UInt16, code: Int)] = []

    public init(command: Command) { self.command = command }

    public func holds(_ key: UInt16) -> Bool { pressed.contains { $0.key == key } }

    private func code(_ key: UInt16) -> Int? {
        if key == 55 || key == 54 {
            if command == .control { return 17 }
            return key == 55 ? 91 : 92
        }
        if command == .control, holds(55) || holds(54), let letter = PCKeys.letter(key) {
            return letter
        }
        return PCKeys.scanCode(key)
    }

    public mutating func change(_ key: UInt16, down: Bool, isRepeat: Bool = false) -> [PCInput] {
        if let index = pressed.firstIndex(where: { $0.key == key }) {
            let code = pressed[index].code
            if down {
                // Both receivers suppress duplicate downs. Repeat a key without cycling its modifiers.
                guard isRepeat, !(54...62).contains(key) else { return [] }
                return [.key(code, false), .key(code, true)]
            }
            pressed.remove(at: index)
            guard !pressed.contains(where: { $0.code == code }) else { return [] }
            return [.key(code, false)]
        }
        guard down, !isRepeat, let code = code(key) else { return [] }
        let alreadyDown = pressed.contains { $0.code == code }
        pressed.append((key, code))
        return alreadyDown ? [] : [.key(code, true)]
    }

    public mutating func release() -> [PCInput] {
        var result = [PCInput]()
        while let key = pressed.last?.key { result += change(key, down: false) }
        return result
    }
}

/// Mac receiving state, separate from CoreGraphics so all releases and flags can be replayed in memory.
public struct MacKeyState {
    public struct Transition: Equatable {
        public let key: UInt16
        public let down: Bool
        public let modifiers: Set<UInt16>
    }

    private var pressed = [UInt16]()
    public init() {}

    public mutating func apply(code: Int, down: Bool) -> Transition? {
        guard let key = PCKeys.macKey(code), pressed.contains(key) != down else { return nil }
        if down { pressed.append(key) } else { pressed.removeAll { $0 == key } }
        return transition(key, down)
    }

    public mutating func release() -> [Transition] {
        var result = [Transition]()
        while let key = pressed.popLast() { result.append(transition(key, false)) }
        return result
    }

    private func transition(_ key: UInt16, _ down: Bool) -> Transition {
        Transition(key: key, down: down, modifiers: Set(pressed.filter { (54...62).contains($0) }))
    }
}
