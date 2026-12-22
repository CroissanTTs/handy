#if os(macOS)
import AppKit
import IOKit.hidsystem
import OfficeDisplayCore
import SwiftUI

extension NSView {
    /// AppKit can deliver a late event after focus moves. Some synthesized
    /// scroll events have no window number, so also require the local key view.
    func belongsHere(_ event: NSEvent) -> Bool {
        guard let window, window.isKeyWindow, window.attachedSheet == nil,
              !isHiddenOrHasHiddenAncestor else { return false }
        return event.windowNumber <= 0 || event.windowNumber == window.windowNumber
    }
}

struct MacKeyboard: NSViewRepresentable {
    let command: PCKeyboard.Command
    var layout = PCKeyLayout()
    let macHost: Bool
    let canFocus: () -> Bool
    let send: (PCInput) -> Void

    func makeNSView(context: Context) -> MacKeyboardButton {
        let view = MacKeyboardButton(command: command, layout: layout, macHost: macHost, send: send)
        view.focusOnEntry = canFocus
        return view
    }

    func updateNSView(_ view: MacKeyboardButton, context: Context) {
        view.configure(command: command, layout: layout, macHost: macHost, send: send)
    }

    static func dismantleNSView(_ view: MacKeyboardButton, coordinator: ()) { view.stopForwarding() }
}

/// An explicit, window-local first responder. Never observes another view's typing.
/// No event tap, global monitor, character stream or input monitoring permission.
final class MacKeyboardButton: NSButton {
    private var keyboard: PCKeyboard
    private var send: (PCInput) -> Void
    private var macHost: Bool
    private(set) var forwarding = false
    private var commands: Set<UInt16> = []
    private var commandTap: UInt16?
    var focusOnEntry: (() -> Bool)?

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        guard window != nil, let eligible = focusOnEntry else { return }
        focusOnEntry = nil
        DispatchQueue.main.async { [weak self] in
            guard let self, !self.forwarding, let window = self.window,
                  window.firstResponder == nil || window.firstResponder === window ||
                  window.firstResponder === window.contentView || window.firstResponder === self,
                  !self.isHiddenOrHasHiddenAncestor, eligible() else { return }
            self.toggleForwarding()
        }
    }

    init(command: PCKeyboard.Command, layout: PCKeyLayout = PCKeyLayout(), macHost: Bool, send: @escaping (PCInput) -> Void) {
        self.keyboard = PCKeyboard(command: command, layout: layout)
        self.macHost = macHost
        self.send = send
        super.init(frame: .zero)
        target = self
        action = #selector(toggleForwarding)
        bezelStyle = .rounded
        setButtonType(.momentaryPushIn)
        setAccessibilityIdentifier("desktop.keyboard")
        refreshTitle()
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    func configure(command: PCKeyboard.Command, layout: PCKeyLayout = PCKeyLayout(), macHost: Bool, send: @escaping (PCInput) -> Void) {
        if keyboard.command != command || keyboard.layout != layout || self.macHost != macHost {
            stopForwarding()
            keyboard = PCKeyboard(command: command, layout: layout)
            self.macHost = macHost
            refreshTitle()
        }
        self.send = send
    }

    private func refreshTitle() {
        if forwarding { title = "键盘转发中 · Esc 退出" }
        else if !keyboard.layout.changed.isEmpty { title = "转发键盘 · 自定义" }
        else if macHost { title = "转发实体键盘" }
        else { title = keyboard.command == .control ? "转发键盘 · ⌘ 对应 Ctrl" : "转发键盘 · ⌘ 对应 Win" }
        bezelColor = forwarding ? .controlAccentColor : nil
        toolTip = "仅在此按钮保持焦点时转发实体按键。Esc 退出，中文请用文字框确认后发送。"
    }

    override var acceptsFirstResponder: Bool { true }
    private var focused: Bool {
        forwarding && window?.isKeyWindow == true && window?.firstResponder === self
            && window?.attachedSheet == nil && !isHiddenOrHasHiddenAncestor
    }

    @objc private func toggleForwarding() {
        if forwarding { return stopForwarding() }
        guard let window, window.isKeyWindow, window.attachedSheet == nil, window.makeFirstResponder(self),
              window.firstResponder === self else { return }
        forwarding = true
        refreshTitle()
    }

    @objc func stopForwarding() {
        guard forwarding else { return }
        forwarding = false
        commands.removeAll()
        commandTap = nil
        keyboard.release().forEach(send)
        refreshTitle()
    }

    override func resignFirstResponder() -> Bool {
        stopForwarding()
        return super.resignFirstResponder()
    }

    override func viewWillMove(toWindow next: NSWindow?) {
        stopForwarding()
        let name = NSWindow.didResignKeyNotification
        NotificationCenter.default.removeObserver(self, name: name, object: window)
        if let next {
            NotificationCenter.default.addObserver(self, selector: #selector(stopForwarding), name: name, object: next)
        }
        super.viewWillMove(toWindow: next)
    }

    // Only use the side-specific flags for the modifier in this event. A generic Shift
    // flag can still be set after the right key is released while the left stays down.
    fileprivate static let modifiers: [UInt16: (NSEvent.ModifierFlags, Int32, Int32)] = [
        55: (.command, NX_DEVICELCMDKEYMASK, NX_DEVICERCMDKEYMASK),
        54: (.command, NX_DEVICERCMDKEYMASK, NX_DEVICELCMDKEYMASK),
        56: (.shift, NX_DEVICELSHIFTKEYMASK, NX_DEVICERSHIFTKEYMASK),
        60: (.shift, NX_DEVICERSHIFTKEYMASK, NX_DEVICELSHIFTKEYMASK),
        58: (.option, NX_DEVICELALTKEYMASK, NX_DEVICERALTKEYMASK),
        61: (.option, NX_DEVICERALTKEYMASK, NX_DEVICELALTKEYMASK),
        59: (.control, NX_DEVICELCTLKEYMASK, NX_DEVICERCTLKEYMASK),
        62: (.control, NX_DEVICERCTLKEYMASK, NX_DEVICELCTLKEYMASK)
    ]

    // Quartz uses the same family and device-side masks as NSEvent. Supply
    // both for keys and pointer chords, independently of the local keyboard.
    static func remoteFlags(_ pressed: Set<UInt16>, key: UInt16? = nil) -> CGEventFlags {
        var raw: UInt64 = 0
        for key in pressed {
            guard let (family, side, _) = modifiers[key] else { continue }
            raw |= UInt64(family.rawValue) | UInt64(side)
        }
        // macOS classifies an arrow by its own flags as well as its key code.
        // They belong to this edge only, never to held modifiers or the pointer.
        if let key, (123...126).contains(key) {
            raw |= CGEventFlags.maskNumericPad.rawValue | CGEventFlags.maskSecondaryFn.rawValue
        } else if let key, PCKeys.keypad.contains(key) {
            raw |= CGEventFlags.maskNumericPad.rawValue
        }
        return CGEventFlags(rawValue: raw)
    }

    static func remoteKeyEvent(_ transition: MacKeyState.Transition) -> CGEvent? {
        guard transition.key != 57,
              let event = CGEvent(keyboardEventSource: nil, virtualKey: transition.key, keyDown: transition.down)
        else { return nil }
        var flags = remoteFlags(transition.modifiers, key: transition.key)
        if transition.capsLock { flags.insert(.maskAlphaShift) }
        event.flags = flags
        return event
    }

    override func flagsChanged(with event: NSEvent) {
        guard belongsHere(event) else { return }
        guard focused else { return super.flagsChanged(with: event) }
        if event.keyCode == 57 {
            commandTap = nil
            keyboard.capsChanged(event.modifierFlags.contains(.capsLock)).forEach(send)
            return
        }
        guard let (family, side, other) = Self.modifiers[event.keyCode] else { return }
        let flags = event.modifierFlags
        let hasSides = flags.rawValue & UInt(side | other) != 0
        let key = event.keyCode
        if family == .command {
            if !hasSides && !flags.contains(.command) {
                if let tap = commandTap, tap == key, !keyboard.holds(tap) {
                    keyboard.change(tap, down: true).forEach(send)
                }
                for source in commands.sorted() { keyboard.change(source, down: false).forEach(send) }
                commands.removeAll()
                commandTap = nil
                return
            }
            let down = hasSides ? flags.rawValue & UInt(side) != 0 : !commands.contains(key)
            if down {
                commands.insert(key)
                commandTap = commands.count == 1 && flags.intersection([.control, .option, .shift]).isEmpty ? key : nil
                keyboard.retainSharedCommands(in: commands)
            } else {
                commandTap = nil
                commands.remove(key)
                keyboard.change(key, down: false).forEach(send)
            }
            return
        }
        commandTap = nil
        let down = hasSides ? flags.rawValue & UInt(side) != 0 : flags.contains(family) && !keyboard.holds(key)
        keyboard.change(key, down: down).forEach(send)
        if down { keyboard.retainSharedCommands(in: commands) }
    }

    fileprivate static func routingFlags(_ event: NSEvent) -> PCCanvasKeyboard.Flags {
        var flags: PCCanvasKeyboard.Flags = []
        if event.modifierFlags.contains(.command) { flags.insert(.command) }
        if event.modifierFlags.contains(.control) { flags.insert(.control) }
        if event.modifierFlags.contains(.option) { flags.insert(.option) }
        if event.modifierFlags.contains(.shift) { flags.insert(.shift) }
        if event.modifierFlags.contains(.function) { flags.insert(.function) }
        return flags
    }

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        guard focused, belongsHere(event), event.type == .keyDown,
              event.modifierFlags.contains(.command) else { return false }
        commandTap = nil
        guard !commands.isEmpty,
              !PCCanvasKeyboard.keepsLocal(event.keyCode, flags: Self.routingFlags(event)),
              PCKeys.scanCode(event.keyCode) != nil else { return false }
        // AppKit may consume key-up for a menu equivalent. Complete the chord here.
        if !event.isARepeat && !keyboard.holds(event.keyCode) {
            for source in commands.sorted() { keyboard.change(source, down: true).forEach(send) }
            keyboard.change(event.keyCode, down: true).forEach(send)
            keyboard.change(event.keyCode, down: false).forEach(send)
        }
        return true
    }

    override func keyDown(with event: NSEvent) {
        guard belongsHere(event) else { return }
        guard focused else { return super.keyDown(with: event) }
        if PCCanvasKeyboard.endsForwarding(event.keyCode, flags: Self.routingFlags(event),
                                           isRepeat: event.isARepeat) {
            return stopForwarding()
        }
        if event.modifierFlags.contains(.command) {
            if !performKeyEquivalent(with: event) { super.keyDown(with: event) }
            return
        }
        keyboard.change(event.keyCode, down: true, isRepeat: event.isARepeat).forEach(send)
    }

    override func keyUp(with event: NSEvent) {
        guard belongsHere(event) else { return }
        guard focused else { return super.keyUp(with: event) }
        keyboard.change(event.keyCode, down: false).forEach(send)
    }
}

/// The remote canvas itself is the first responder. Never observe another view's events.
/// AppKit owns composition. Only insertText commits, and no completed text is retained.
class MacCanvasInput: NSView, NSTextInputClient {
    var send: (PCInput) -> Void = { _ in }
    private var keyboard = PCKeyboard(command: .control)
    private var routing = PCCanvasKeyboard()
    private var hint = ""
    private var lastRequest: UInt?
    var inputHint: (String) -> Void = { _ in }
    var desktopPaste: ((@escaping (Bool) -> Void) -> Bool)?
    var desktopIsMac: Bool?
    private var pendingPaste: UUID?
    var pasteSource: () -> String? = {
        let board = NSPasteboard.general
        guard let types = board.types, !types.contains(.fileURL), types.contains(.string) else { return nil }
        return board.string(forType: .string)
    }
    private var physical = false
    private var enabled = false
    private var armed = false
    private var focusRequest: UInt?
    private var hasFocusRequest = false
    private var explicitFocus = false
    private var eligibleForFocus: () -> Bool = { false }
    private var heldModifiers = Set<UInt16>()
    private var commandTap: UInt16?
    private var focus: (Bool) -> Void = { _ in }
    private var anchor = CGPoint.zero
    private var marked = ""
    private var selection = NSRange(location: 0, length: 0)
    private var cancelling = false
    private var interpreting: NSEvent?
    private var interpretingMarked = false

    var usesLocalText: Bool { enabled && !physical }
    override var acceptsFirstResponder: Bool { enabled && armed }
    private var focused: Bool {
        enabled && armed && window?.firstResponder === self && window?.isKeyWindow == true
            && window?.attachedSheet == nil && !isHiddenOrHasHiddenAncestor
    }

    func configureKeyboard(command: PCKeyboard.Command, layout: PCKeyLayout = PCKeyLayout(),
                           physical: Bool, enabled: Bool, focus: @escaping (Bool) -> Void) {
        if keyboard.command != command || keyboard.layout != layout ||
            self.physical != physical || self.enabled != enabled {
            if enabled && focused { releaseTyping() } else { endTyping() }
            if !enabled { hasFocusRequest = false }
            keyboard = PCKeyboard(command: command, layout: layout)
        }
        self.focus = focus
        self.physical = physical
        self.enabled = enabled
    }

    // Request focus once on entry or from the keyboard menu. A frame update,
    // an exited canvas or a different window must never acquire local typing.
    func requestKeyboardFocus(_ request: UInt, eligible: @escaping () -> Bool) {
        eligibleForFocus = eligible
        guard enabled, focusRequest != request else { return }
        explicitFocus = focusRequest != nil
        focusRequest = request
        hasFocusRequest = true
        scheduleKeyboardFocus()
    }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        scheduleKeyboardFocus()
    }

    @objc func scheduleKeyboardFocus() {
        guard hasFocusRequest, window != nil else { return }
        DispatchQueue.main.async { [weak self] in
            guard let self, self.hasFocusRequest, let window = self.window,
                  window.isKeyWindow, !self.bounds.isEmpty else { return }
            self.hasFocusRequest = false
            if self.eligibleForFocus() { self.focusKeyboard(explicit: self.explicitFocus) }
        }
    }

    func focusKeyboard(explicit: Bool = false) {
        guard enabled, let window, !isHiddenOrHasHiddenAncestor, !focused,
              !(window.firstResponder is NSTextView), !(window.firstResponder is NSTextField),
              explicit || window.firstResponder == nil || window.firstResponder === window ||
              window.firstResponder === window.contentView || window.firstResponder === self else { return }
        beginTyping(at: CGPoint(x: bounds.midX, y: bounds.midY), flags: [])
    }

    func beginTyping(at point: CGPoint, flags: NSEvent.ModifierFlags) {
        guard enabled, let window, window.isKeyWindow, window.attachedSheet == nil else { return }
        if !focused {
            armed = true
            guard window.makeFirstResponder(self), focused else {
                endTyping()
                return
            }
            let notify = focus
            DispatchQueue.main.async { [weak self] in
                if self?.focused == true { notify(true) }
            }
        }
        hasFocusRequest = false
        commandTap = nil
        discardComposition()
        anchor = point
        syncModifiers(flags)
    }

    func releaseTyping() {
        pendingPaste = nil
        heldModifiers.removeAll()
        commandTap = nil
        routing.reset()
        updateHint()
        keyboard.release().forEach(send)
        if armed { discardComposition() }
    }

    func endTyping() {
        guard armed else { return }
        armed = false
        releaseTyping()
        discardComposition()
        let notify = focus
        DispatchQueue.main.async { [weak self] in
            if self?.armed != true { notify(false) }
        }
    }

    override func resignFirstResponder() -> Bool {
        endTyping()
        return super.resignFirstResponder()
    }

    // Postpone modifiers until a real shortcut, navigation key or click. A local
    // input-source change or a composed capital letter must not toggle the PC IME.
    private func syncModifiers(_ flags: NSEvent.ModifierFlags) {
        for key: UInt16 in [55, 54, 59, 62, 58, 61, 56, 60] {
            guard let (family, side, other) = MacKeyboardButton.modifiers[key] else { continue }
            let sides = flags.rawValue & UInt(side | other)
            let knownSide = heldModifiers.contains { MacKeyboardButton.modifiers[$0]?.0 == family }
            let down = sides != 0 ? sides & UInt(side) != 0 :
                flags.contains(family) && (knownSide ? heldModifiers.contains(key) : [55, 59, 58, 56].contains(key))
            keyboard.change(key, down: down).forEach(send)
        }
    }

    override func flagsChanged(with event: NSEvent) {
        guard belongsHere(event) else { return }
        guard focused else { return super.flagsChanged(with: event) }
        if event.keyCode == 57 {
            commandTap = nil
            // Local composition keeps Caps Lock for its own input source.
            let forward = !hasMarkedText() && (physical || routing.nextKey || keyboard.layout[57] != 57)
            let taps = keyboard.capsChanged(event.modifierFlags.contains(.capsLock), forward: forward)
            if routing.nextKey && !taps.isEmpty { routing.reset(); updateHint() }
            taps.forEach(send)
            return
        }
        guard let (family, side, other) = MacKeyboardButton.modifiers[event.keyCode] else { return }
        let flags = event.modifierFlags
        let sides = flags.rawValue & UInt(side | other)
        if family != .command { commandTap = nil }
        if sides == 0 && !flags.contains(family) {
            if family == .command {
                // Delay a lone Win until release. Local ⌘ shortcuts, focus
                // loss and Escape never leave a Win key pressed on the PC.
                if let tap = commandTap, tap == event.keyCode, !keyboard.holds(tap) {
                    keyboard.change(tap, down: true).forEach(send)
                }
                commandTap = nil
            }
            // A device may omit left/right bits on release. Clear the whole
            // family when none remain, even if its down used a fallback side.
            for code in MacKeyboardButton.modifiers.keys.sorted() {
                if MacKeyboardButton.modifiers[code]?.0 == family {
                    heldModifiers.remove(code)
                    keyboard.change(code, down: false).forEach(send)
                }
            }
            return
        }
        let down = sides != 0 ? sides & UInt(side) != 0 : !heldModifiers.contains(event.keyCode)
        if down { heldModifiers.insert(event.keyCode) } else { heldModifiers.remove(event.keyCode) }
        if family == .command {
            commandTap = physical && down && heldModifiers.count == 1 ? event.keyCode : nil
        }
        if !down || (physical && family != .command) {
            keyboard.change(event.keyCode, down: down).forEach(send)
        }
        if physical && down { keyboard.retainSharedCommands(in: heldModifiers) }
    }

    private func route(_ event: NSEvent) -> PCCanvasKeyboard.Action {
        let flags = MacKeyboardButton.routingFlags(event)
        let previous = routing.nextKey
        // Only explicit layout overrides bypass local text conversion. The
        // marked IME, reserved shortcuts and the one-key toggle retain priority.
        let mapped = keyboard.layout[event.keyCode] != event.keyCode
            && !hasMarkedText() && !flags.contains(.command)
        let action = routing.route(event.keyCode, flags: flags, physical: physical || mapped,
                                   marked: hasMarkedText(), repeating: event.isARepeat,
                                   held: keyboard.holds(event.keyCode))
        if previous != routing.nextKey { updateHint() }
        return action
    }

    private func updateHint(_ message: String = "") {
        let text = routing.nextKey ? "下一键直通 · ⌘⌥K 取消" : message
        guard text != hint else { return }
        hint = text
        let notify = inputHint
        DispatchQueue.main.async { [weak self] in
            if self?.hint == text { notify(text) }
        }
    }

    func configureOneKey(_ request: UInt) {
        defer { lastRequest = request }
        guard let previous = lastRequest, request != previous, focused, !physical else { return }
        guard !hasMarkedText() else { return updateHint("请先完成本地选词") }
        routing.toggle()
        updateHint()
    }

    // A synchronized desktop already holds the text. An outstanding write owns
    // precisely one shortcut, scoped to this focus and input generation.
    private func prepareNativePaste() -> Bool {
        guard let desktopPaste, let desktopIsMac else { return false }
        guard pendingPaste == nil else { return true }
        let id = UUID()
        pendingPaste = id
        let handled = desktopPaste { [weak self] ready in
            guard let self, self.pendingPaste == id else { return }
            self.pendingPaste = nil
            guard self.focused, !self.physical, !self.hasMarkedText(), self.desktopIsMac == desktopIsMac else { return }
            guard ready else { return self.updateHint("未确认剪贴板内容，已停止粘贴") }
            self.syncModifiers([])
            PCKeys.chord(RemoteEditingKey.paste.codes(mac: desktopIsMac)).forEach(self.send)
            self.updateHint()
        }
        if !handled { pendingPaste = nil }
        return handled
    }

    private func pasteLocalText() {
        guard focused, !physical else { return }
        guard !hasMarkedText() else { return updateHint("请先完成本地选词") }
        if prepareNativePaste() { return }
        guard let text = pasteSource(), !text.isEmpty else {
            return updateHint("Mac 剪贴板没有可粘贴的文字")
        }
        commit(text, paste: true)
    }

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        guard focused, belongsHere(event), event.type == .keyDown,
              event.modifierFlags.contains(.command) else { return false }
        commandTap = nil
        if !physical, !routing.nextKey, !hasMarkedText(), desktopIsMac == false,
           MacKeyboardButton.routingFlags(event) == [.command], event.keyCode == 8 || event.keyCode == 7 {
            if !event.isARepeat {
                syncModifiers([])
                let key: RemoteEditingKey = event.keyCode == 8 ? .copy : .cut
                PCKeys.chord(key.codes(mac: false)).forEach(send)
            }
            return true
        }
        switch route(event) {
        case .exit:
            endTyping()
            window?.makeFirstResponder(nil)
        case .paste: pasteLocalText()
        case .shortcut:
            discardComposition()
            syncModifiers(event.modifierFlags)
            if !keyboard.holds(event.keyCode) {
                keyboard.change(event.keyCode, down: true).forEach(send)
                keyboard.change(event.keyCode, down: false).forEach(send)
            }
        case .toggle, .ignore: break
        default: return false
        }
        return true
    }

    private func passKey(_ event: NSEvent) {
        guard focused else { return }
        syncModifiers(event.modifierFlags)
        keyboard.change(event.keyCode, down: true, isRepeat: event.isARepeat).forEach(send)
    }

    override func keyDown(with event: NSEvent) {
        guard belongsHere(event) else { return }
        guard focused else { return super.keyDown(with: event) }
        if event.modifierFlags.contains(.command) {
            if !performKeyEquivalent(with: event) { super.keyDown(with: event) }
            return
        }
        if !physical, !routing.nextKey, !hasMarkedText(), desktopIsMac == false,
           event.keyCode == 9, MacKeyboardButton.routingFlags(event) == [.control],
           event.isARepeat || prepareNativePaste() { return }
        switch route(event) {
        case .raw:
            passKey(event)
        case .compose:
            // The local IME owns candidates, arrows, Space, Return and Escape while marked.
            interpreting = event
            interpretingMarked = hasMarkedText()
            defer { interpreting = nil; interpretingMarked = false }
            interpretKeyEvents([event])
        default: break
        }
    }

    override func keyUp(with event: NSEvent) {
        guard belongsHere(event) else { return }
        guard focused else { return super.keyUp(with: event) }
        keyboard.change(event.keyCode, down: false).forEach(send)
    }

    override func doCommand(by selector: Selector) {
        guard focused, let event = interpreting, !interpretingMarked, !hasMarkedText() else { return }
        passKey(event)
    }

    // There is no local copy of the remote document. Keep only the current preedit.
    private func string(_ value: Any) -> String? {
        (value as? NSAttributedString)?.string ?? (value as? String)
    }

    private func discardComposition() {
        guard !cancelling else { return }
        cancelling = true
        defer { cancelling = false }
        unmarkText()
        inputContext?.discardMarkedText()
    }

    func insertText(_ value: Any, replacementRange: NSRange) {
        guard focused, !cancelling, !physical, let text = string(value) else { return }
        if interpreting != nil { interpretingMarked = true }
        unmarkText()
        commit(text, paste: false)
    }

    private func commit(_ text: String, paste: Bool) {
        guard focused, !cancelling, !physical else { return }
        do {
            let events = try PCCanvasKeyboard.committed(text)
            guard !events.isEmpty, focused else { return }
            syncModifiers([])
            events.forEach(send)
            updateHint(paste ? "已发送 Mac 剪贴板文字" : "")
        } catch PCCanvasKeyboard.TextFailure.tooLong {
            updateHint("超过 64 KiB，请分段粘贴")
        } catch {
            updateHint("含不支持的字符，未发送")
        }
    }

    func setMarkedText(_ value: Any, selectedRange span: NSRange, replacementRange: NSRange) {
        guard focused, !cancelling, !physical, let text = string(value) else { return }
        if interpreting != nil { interpretingMarked = true }
        guard text.utf8.count <= 16384 else { return discardComposition() }
        updateHint()
        marked = text
        let count = marked.utf16.count
        let start = min(count, max(0, span.location))
        selection = NSRange(location: start, length: min(count - start, max(0, span.length)))
        needsDisplay = true
        inputContext?.invalidateCharacterCoordinates()
    }

    func unmarkText() {
        marked = ""
        selection = NSRange(location: 0, length: 0)
        needsDisplay = true
    }

    func hasMarkedText() -> Bool { !marked.isEmpty }
    func markedRange() -> NSRange {
        NSRange(location: marked.isEmpty ? NSNotFound : 0, length: marked.utf16.count)
    }
    func selectedRange() -> NSRange { selection }
    func validAttributesForMarkedText() -> [NSAttributedString.Key] { [] }

    func attributedSubstring(forProposedRange range: NSRange,
                             actualRange: NSRangePointer?) -> NSAttributedString? {
        let length = marked.utf16.count
        guard range.location >= 0, range.location < length, range.length > 0 else { return nil }
        let slice = NSRange(location: range.location, length: min(length - range.location, range.length))
        actualRange?.pointee = slice
        return NSAttributedString(string: marked).attributedSubstring(from: slice)
    }

    private var preeditRect: NSRect {
        let width = min(300, bounds.width)
        let x = max(bounds.minX, min(bounds.maxX - width, anchor.x))
        let y = max(bounds.minY, min(bounds.maxY - 30, anchor.y + 12))
        return NSRect(x: x, y: y, width: width, height: 25)
    }

    func firstRect(forCharacterRange range: NSRange, actualRange: NSRangePointer?) -> NSRect {
        guard let window else { return .zero }
        actualRange?.pointee = selection
        return window.convertToScreen(convert(preeditRect, to: nil))
    }

    func characterIndex(for point: NSPoint) -> Int { NSNotFound }

    override func draw(_ dirtyRect: NSRect) {
        super.draw(dirtyRect)
        guard focused, hasMarkedText() else { return }
        let rect = preeditRect
        NSColor.black.withAlphaComponent(0.82).setFill()
        NSBezierPath(roundedRect: rect, xRadius: 5, yRadius: 5).fill()
        (marked as NSString).draw(in: rect.insetBy(dx: 6, dy: 3), withAttributes: [
            .font: NSFont.systemFont(ofSize: 14), .foregroundColor: NSColor.white
        ])
    }
}
#endif
