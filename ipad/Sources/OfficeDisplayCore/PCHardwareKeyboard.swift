/// Maps the hardware usages delivered by UIKit to the same physical keys as
/// the Mac controller. Modifiers are taken from each focused key event.
/// System shortcuts and text-field composition stay with the local application.
public struct PCHardwareKeyboard {
    public typealias Modifiers = PCCanvasKeyboard.Flags
    private var keyboard: PCKeyboard
    private var down = Set<Int>()
    private var inferred: Modifiers = []
    private var explicit = Set<UInt16>()
    private var commandTap: UInt16?
    private static let modifiers: [(Modifiers, UInt16, UInt16)] = [
        (.control, 59, 62), (.option, 58, 61), (.shift, 56, 60), (.command, 55, 54)
    ]

    public init(command: PCKeyboard.Command, layout: PCKeyLayout = PCKeyLayout()) {
        keyboard = PCKeyboard(command: command, layout: layout)
    }

    private static func modifier(_ usage: Int) -> UInt16? {
        guard (0xe0...0xe7).contains(usage) else { return nil }
        // Left Ctrl, Shift, Alt, GUI, then their right-hand counterparts.
        return [59, 56, 58, 55, 62, 60, 61, 54][usage - 0xe0]
    }

    public func captures(_ usage: Int, modifiers: Modifiers = []) -> Bool {
        if modifiers.contains(.command), [0x2b, 0x2c, 0x0b, 0x14, 0x1a, 0x37].contains(usage) { return false }
        return Self.modifier(usage) != nil || Self.key(usage) != nil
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
        case 0x39: code = 0x13a
        case 0x3a...0x45: code = 112 + usage - 0x3a
        case 0x46...0x49: code = [44, 0x146, 19, 0x1d2][usage - 0x46]
        case 0x4a...0x52: code = [36, 33, 46, 35, 34, 39, 37, 40, 38][usage - 0x4a]
        case 0x53...0x58: code = [0x1c5, 0x1b5, 0x137, 0x14a, 0x14e, 0x19c][usage - 0x53]
        case 0x59...0x63:
            code = [0x14f, 0x150, 0x151, 0x14b, 0x14c, 0x14d, 0x147, 0x148, 0x149,
                    0x152, 0x153][usage - 0x59]
        case 0x65: code = 0x1dd
        default: return nil
        }
        return PCKeys.macKey(code)
    }

    /// UIKit can deliver individual modifier usages, family flags, or both.
    /// Never synthesize a left key when either side was already identified.
    private mutating func update(_ flags: Modifiers, includeCommand: Bool = true) -> [PCInput] {
        var wanted = explicit
        for (flag, left, right) in Self.modifiers
            where flags.contains(flag) && !explicit.contains(left) && !explicit.contains(right) {
            wanted.insert(left)
        }
        var events: [PCInput] = []
        for (_, left, right) in Self.modifiers.reversed() {
            for key in [right, left] where !wanted.contains(key) && keyboard.holds(key) {
                events += keyboard.change(key, down: false)
            }
        }
        for (flag, left, right) in Self.modifiers where flag != .command || includeCommand {
            for key in [left, right] where wanted.contains(key) && !keyboard.holds(key) {
                events += keyboard.change(key, down: true)
            }
        }
        if !includeCommand { keyboard.retainSharedCommands(in: explicit) }
        return events
    }

    /// Nil leaves the chord with the normal physical key mapping.
    public mutating func consumePaste(_ usage: Int, modifiers: Modifiers, mac: Bool,
                                      shareWindows: @autoclosure () -> Bool = false) -> [PCInput]? {
        guard usage == 0x19 else { return nil } // HID V
        if modifiers == .command { return consumeLocalCommand() }
        // On Windows keep literal Ctrl+V unless this controller has a newer
        // copy. Only consult the clipboard counter for an unmodified shortcut.
        guard modifiers == .control, keyboard.layout[9] == 9,
              explicit.isSubset(of: [59, 62]) else { return nil }
        let sides: Set<UInt16> = explicit.isEmpty ? [59, 62] : explicit
        guard sides.allSatisfy({ keyboard.layout[$0] == $0 }), mac || shareWindows() else { return nil }
        // A physical Ctrl can already be down on the host. Release before
        // the async write so that the resulting ⌘V does not become Ctrl+⌘V.
        commandTap = nil
        inferred.remove(.control)
        return keyboard.change(59, down: false) + keyboard.change(62, down: false)
    }

    /// A local chord must neither become an isolated Windows-key tap nor
    /// leave the modifier from an earlier forwarded chord down during paste.
    /// Keep tracking the HID keys so that the next chord can re-assert them.
    public mutating func consumeLocalCommand() -> [PCInput] {
        commandTap = nil
        inferred.remove(.command)
        return keyboard.change(55, down: false) + keyboard.change(54, down: false)
    }

    public mutating func press(_ usage: Int, modifiers: Modifiers = []) -> [PCInput] {
        if let key = Self.modifier(usage) {
            guard explicit.insert(key).inserted else { return [] }
            // Wait for the next key or an isolated tap. A system shortcut or
            // blur must not open the Start menu when the user leaves the app.
            let command = key == 54 || key == 55
            commandTap = command && down.isEmpty && explicit.count == 1 ? key : nil
            return update(inferred, includeCommand: false)
        }
        commandTap = nil
        guard captures(usage, modifiers: modifiers), let key = Self.key(usage) else { return [] }
        inferred = modifiers
        var events = update(inferred)
        let repeating = !down.insert(usage).inserted
        events += keyboard.change(key, down: true, isRepeat: repeating)
        return events
    }

    public mutating func lift(_ usage: Int) -> [PCInput] {
        if let key = Self.modifier(usage) {
            guard explicit.remove(key) != nil else { return [] }
            let tap = commandTap == key
            commandTap = nil
            // Flags last seen on a normal key may outlive its modifier.
            if let family = Self.modifiers.first(where: { $0.1 == key || $0.2 == key }) {
                inferred.remove(family.0)
            }
            var events = tap ? keyboard.change(key, down: true) : []
            events += keyboard.change(key, down: false)
            return events
        }
        guard down.remove(usage) != nil, let key = Self.key(usage) else { return [] }
        var events = keyboard.change(key, down: false)
        if down.isEmpty {
            inferred = []
            events += update([], includeCommand: false)
        }
        return events
    }

    public mutating func release() -> [PCInput] {
        down.removeAll()
        explicit.removeAll()
        inferred = []
        commandTap = nil
        return keyboard.release()
    }
}
