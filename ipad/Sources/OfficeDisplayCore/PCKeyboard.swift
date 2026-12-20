/// Per-destination physical keyboard preferences. Keys use macOS hardware
/// positions, including the two sides of each modifier. Map exactly once on
/// the controller, never reinterpret shortcuts or text sent by the toolbar.
public struct PCKeyLayout: Equatable, RawRepresentable, Sendable {
    public static let modifiers: [UInt16] = [59, 62, 56, 60, 58, 61, 55, 54]
    private var assignments = [UInt16: UInt16]()

    public init() {}

    public static var commandToControl: Self {
        var value = Self()
        value[55] = 59
        value[54] = 62
        return value
    }

    public static func supports(_ key: UInt16) -> Bool {
        key == 55 || key == 54 || PCKeys.scanCode(key) != nil
    }

    public var changed: [UInt16] { assignments.keys.sorted() }

    public subscript(key: UInt16) -> UInt16 {
        get { assignments[key] ?? key }
        set {
            guard Self.supports(key), Self.supports(newValue) else { return }
            assignments[key] = key == newValue ? nil : newValue
        }
    }

    public var rawValue: String {
        changed.map { "\($0)=\(self[$0])" }.joined(separator: ",")
    }

    public init?(rawValue: String) {
        self.init()
        if rawValue.isEmpty { return }
        guard rawValue.utf8.count <= 1024 else { return nil }
        for entry in rawValue.split(separator: ",", omittingEmptySubsequences: false) {
            let pair = entry.split(separator: "=", omittingEmptySubsequences: false)
            guard pair.count == 2, let source = UInt16(pair[0]), let target = UInt16(pair[1]),
                  source != target, Self.supports(source), Self.supports(target),
                  assignments[source] == nil else { return nil }
            self[source] = target
        }
    }
}

/// Translates only explicitly focused Mac key events. The binding chosen on key-down
/// stays attached to that physical key until key-up, even if modifiers change first.
public struct PCKeyboard {
    public enum Command: Equatable { case control, system }

    public let command: Command
    public let layout: PCKeyLayout
    private var pressed: [(key: UInt16, code: Int)] = []
    private var lastCapsFlag: Bool?

    /// AppKit reports the toggle as a flag. Some keyboards repeat the
    /// same flag at release. Emit one complete tap per observed change.
    public mutating func capsChanged(_ active: Bool, forward: Bool = true) -> [PCInput] {
        guard lastCapsFlag != active else { return [] }
        lastCapsFlag = active
        guard forward, !holds(57) else { return [] }
        let events = change(57, down: true)
        return events + change(57, down: false)
    }

    public init(command: Command = .system, layout: PCKeyLayout = PCKeyLayout()) {
        self.command = command
        self.layout = layout
    }

    public func holds(_ key: UInt16) -> Bool { pressed.contains { $0.key == key } }

    private func code(_ source: UInt16) -> Int? {
        let key = layout[source]
        // The legacy Command-as-Control shortcut policy applies only when
        // no per-key layout was chosen.
        let legacy = command == .control && layout == PCKeyLayout()
        if key == 55 || key == 54 {
            if legacy { return 17 }
            return key == 55 ? 91 : 92
        }
        if legacy, holds(55) || holds(54), let letter = PCKeys.letter(key) {
            return letter
        }
        return PCKeys.scanCode(key)
    }

    /// Command may be waiting for a shortcut so that local app switching
    /// never sends a stray Win. When another source already pressed the
    /// same destination, keep ownership without emitting a second down.
    public mutating func retainSharedCommands(in modifiers: Set<UInt16>) {
        for source: UInt16 in [55, 54] where modifiers.contains(source) && !holds(source) {
            guard let target = code(source), pressed.contains(where: { $0.code == target }) else { continue }
            pressed.append((source, target))
        }
    }

    public mutating func change(_ key: UInt16, down: Bool, isRepeat: Bool = false) -> [PCInput] {
        if let index = pressed.firstIndex(where: { $0.key == key }) {
            let code = pressed[index].code
            if down {
                // Both receivers suppress duplicate downs. Repeat a key without cycling its modifiers.
                guard isRepeat, !PCKeyLayout.modifiers.contains(layout[key]),
                      ![57, 71, 107].contains(layout[key]),
                      !pressed.contains(where: { $0.key != key && $0.code == code }) else { return [] }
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
        lastCapsFlag = nil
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
        public let capsLock: Bool
    }

    // A remote Caps Lock affects this keyboard's letter events only.
    // It never changes the user's HID settings or the source of local input.
    private var capsLock = false
    private var pressed = [UInt16]()
    public init() {}

    public var modifiers: Set<UInt16> { Set(pressed.filter(PCKeyLayout.modifiers.contains)) }

    public mutating func apply(code: Int, down: Bool) -> Transition? {
        guard let key = PCKeys.receivedMacKey(code), pressed.contains(key) != down else { return nil }
        if key == 57 && down { capsLock.toggle() }
        if down { pressed.append(key) } else { pressed.removeAll { $0 == key } }
        return transition(key, down)
    }

    public mutating func release() -> [Transition] {
        var result = [Transition]()
        while let key = pressed.popLast() { result.append(transition(key, false)) }
        capsLock = false
        return result
    }

    private func transition(_ key: UInt16, _ down: Bool) -> Transition {
        Transition(key: key, down: down, modifiers: modifiers,
                   capsLock: capsLock && PCKeys.letter(key) != nil)
    }
}

/// Routing for the focused remote canvas. No global shortcuts or event monitors.
public struct PCCanvasKeyboard {
    public enum Action { case compose, raw, paste, shortcut, local, exit, toggle, ignore }
    public struct Flags: OptionSet {
        public let rawValue: UInt8
        public init(rawValue: UInt8) { self.rawValue = rawValue }
        public static let command = Flags(rawValue: 1)
        public static let control = Flags(rawValue: 2)
        public static let option = Flags(rawValue: 4)
        public static let shift = Flags(rawValue: 8)
        public static let function = Flags(rawValue: 16)
    }
    public enum TextFailure: Error { case tooLong, unsupported }

    public static let localCommandKeys: Set<UInt16> = [4, 12, 13, 46, 48, 49, 53, 50]
    /// Only the initial, unmodified Escape leaves the keyboard-only controller.
    /// The canvas and local composition keep their existing handling.
    public static func endsForwarding(_ key: UInt16, flags: Flags, isRepeat: Bool) -> Bool {
        key == 53 && !isRepeat && flags.intersection([.command, .control, .option, .shift]).isEmpty
    }

    /// AppKit reserves these exact combinations in both the canvas and the
    /// keyboard-only controller. In particular, plain Command-F stays remote.
    public static func keepsLocal(_ key: UInt16, flags: Flags) -> Bool {
        guard flags.contains(.command) else { return false }
        if localCommandKeys.contains(key) { return true }
        switch key {
        case 43, 17: return flags == .command                  // Settings, new tab
        case 3: return flags == [.command, .control]           // Full screen
        case 33, 30: return flags == [.command, .shift]        // Previous / next tab
        default: return false
        }
    }

    private static let editing: Set<UInt16> = [36, 48, 51, 53, 71, 76, 105, 107, 110, 113, 114,
                                               115, 116, 117, 119, 121, 123, 124, 125, 126]
    public private(set) var nextKey = false
    public init() {}
    public mutating func toggle() { nextKey.toggle() }
    public mutating func reset() { nextKey = false }

    public mutating func route(_ key: UInt16, flags: Flags = [], physical: Bool = false,
                               marked: Bool = false, repeating: Bool = false, held: Bool = false) -> Action {
        if flags.contains(.command) {
            if key == 47 { return .exit }
            if Self.keepsLocal(key, flags: flags) || PCKeys.scanCode(key) == nil { return .local }
            guard !repeating else { return .ignore }
            if !physical && key == 40 && flags == [.command, .option] {
                guard !marked else { return .ignore }
                toggle()
                return .toggle
            }
            if !physical && !nextKey && key == 9 && flags == [.command] { return .paste }
            reset()
            return .shortcut
        }
        if held { return .raw }
        if !physical && marked { return .compose }
        if nextKey {
            guard !repeating, PCKeys.scanCode(key) != nil else { return .ignore }
            reset()
            return .raw
        }
        if physical || Self.editing.contains(key) || flags.contains(.control) || flags.contains(.function) {
            return .raw
        }
        return .compose
    }

    /// Validate every byte before emitting any event. A frame may contain up to
    /// 16 KiB of UTF-8 and 32 KiB of JSON including escape sequences and keys.
    public static func committed(_ text: String) throws -> [PCInput] {
        guard text.utf8.count <= 65536 else { throw TextFailure.tooLong }
        guard text.unicodeScalars.allSatisfy({
            $0.value >= 32 && $0.value != 127 || [9, 10, 13].contains($0.value)
        }) else { throw TextFailure.unsupported }
        guard !text.isEmpty else { return [] }
        let limit = 8192
        if text.utf8.count <= limit { return [.text(text)] }
        var output: [PCInput] = []
        var start = text.startIndex
        var used = 0
        for index in text.indices {
            let bytes = text[index].utf8.count
            guard bytes <= limit else { throw TextFailure.unsupported }
            if used + bytes > limit {
                output.append(.text(String(text[start..<index])))
                used = 0
                start = index
            }
            used += bytes
        }
        output.append(.text(String(text[start...])))
        return output
    }
}

/// A quick secondary click completes immediately. Hold its local contact
/// until release so duplicate downs, drag samples and late ups stay local.
public struct PCCanvasButtons {
    private var pressed = Set<Int>()
    private var quickContact: Int?
    public init() {}
    public var isEmpty: Bool { pressed.isEmpty && quickContact == nil }
    public func drags(_ button: Int) -> Bool { pressed.contains(button) }

    public mutating func begin(_ button: Int, x: Int, y: Int, quickRight: Bool,
                               controlClick: Bool = false) -> [PCInput] {
        guard (1...3).contains(button), !pressed.contains(button), button != quickContact else { return [] }
        if quickRight && (button == 3 || (button == 1 && controlClick)) {
            guard quickContact == nil, !pressed.contains(3) else { return [] }
            quickContact = button
            return [.click(x, y, 3, true), .click(x, y, 3, false)]
        }
        pressed.insert(button)
        return [.click(x, y, button, true)]
    }

    public mutating func end(_ button: Int, at point: (x: Int, y: Int)?) -> [PCInput] {
        if button == quickContact { quickContact = nil }
        guard pressed.remove(button) != nil else { return [] }
        guard let point else { return [.button(button, false)] }
        return [.click(point.x, point.y, button, false)]
    }

    public mutating func cancel() -> [PCInput] {
        defer { self = PCCanvasButtons() }
        return pressed.sorted().map { .button($0, false) }
    }
}
