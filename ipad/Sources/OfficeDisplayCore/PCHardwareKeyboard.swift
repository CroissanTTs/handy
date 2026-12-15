/// Maps the hardware usages delivered by UIKit to the same physical keys as
/// the Mac controller. Modifiers are taken from each focused key event.
/// System shortcuts and text-field composition stay with the local application.
public struct PCHardwareKeyboard {
    public typealias Modifiers = PCCanvasKeyboard.Flags
    private var keyboard: PCKeyboard
    private var down = Set<Int>()
    private var flags: Modifiers = []
    private static let modifiers: [(Modifiers, UInt16)] = [(.control, 59), (.option, 58), (.shift, 56), (.command, 55)]

    public init(command: PCKeyboard.Command) {
        keyboard = PCKeyboard(command: command)
    }

    public func captures(_ usage: Int, modifiers: Modifiers = []) -> Bool {
        if modifiers.contains(.command), [0x2b, 0x2c, 0x0b, 0x14, 0x1a, 0x37].contains(usage) { return false }
        return Self.key(usage) != nil
    }

    /// USB HID keyboard page as exposed by UIKeyboardHIDUsage. Translate
    /// through the shared table so punctuation, extended navigation and F-keys
    /// use exactly the same PC wire values as their Mac equivalents.
    private static func key(_ usage: Int) -> UInt16? {
        let code: Int
        switch usage {
        case 0x04...0x1d: code = 65 + usage - 0x04
        case 0x1e...0x26: code = 49 + usage - 0x1e
        case 0x27: code = 48
        case 0x28...0x31: code = [13, 27, 8, 9, 32, 0x10c, 0x10d, 0x11a, 0x11b, 0x12b][usage - 0x28]
        case 0x33...0x38: code = [0x127, 0x128, 0x129, 0x133, 0x134, 0x135][usage - 0x33]
        case 0x3a...0x45: code = 112 + usage - 0x3a
        case 0x4a...0x52: code = [36, 33, 46, 35, 34, 39, 37, 40, 38][usage - 0x4a]
        case 0x58: code = 0x19c
        default: return nil
        }
        return PCKeys.macKey(code)
    }

    private mutating func update(_ next: Modifiers) -> [PCInput] {
        var events: [PCInput] = []
        for (flag, key) in Self.modifiers.reversed() where flags.contains(flag) && !next.contains(flag) {
            events += keyboard.change(key, down: false)
        }
        for (flag, key) in Self.modifiers where !flags.contains(flag) && next.contains(flag) {
            events += keyboard.change(key, down: true)
        }
        flags = next
        return events
    }

    public mutating func press(_ usage: Int, modifiers: Modifiers = []) -> [PCInput] {
        guard captures(usage, modifiers: modifiers), let key = Self.key(usage) else { return [] }
        var events = update(modifiers)
        let repeating = !down.insert(usage).inserted
        events += keyboard.change(key, down: true, isRepeat: repeating)
        return events
    }

    public mutating func lift(_ usage: Int) -> [PCInput] {
        guard down.remove(usage) != nil, let key = Self.key(usage) else { return [] }
        var events = keyboard.change(key, down: false)
        if down.isEmpty { events += update([]) }
        return events
    }

    public mutating func release() -> [PCInput] {
        down.removeAll()
        flags = []
        return keyboard.release()
    }
}
