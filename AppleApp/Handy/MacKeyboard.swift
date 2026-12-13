#if os(macOS)
import AppKit
import IOKit.hidsystem
import OfficeDisplayCore
import SwiftUI

struct MacKeyboard: NSViewRepresentable {
    let command: PCKeyboard.Command
    let macHost: Bool
    let send: (PCInput) -> Void

    func makeNSView(context: Context) -> MacKeyboardButton {
        MacKeyboardButton(command: command, macHost: macHost, send: send)
    }

    func updateNSView(_ view: MacKeyboardButton, context: Context) {
        view.configure(command: command, macHost: macHost, send: send)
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

    init(command: PCKeyboard.Command, macHost: Bool, send: @escaping (PCInput) -> Void) {
        self.keyboard = PCKeyboard(command: command)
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

    func configure(command: PCKeyboard.Command, macHost: Bool, send: @escaping (PCInput) -> Void) {
        if keyboard.command != command || self.macHost != macHost {
            stopForwarding()
            keyboard = PCKeyboard(command: command)
            self.macHost = macHost
            refreshTitle()
        }
        self.send = send
    }

    private func refreshTitle() {
        if forwarding { title = "键盘转发中 · Esc 退出" }
        else if macHost { title = "转发实体键盘" }
        else { title = keyboard.command == .control ? "转发键盘 · ⌘ 对应 Ctrl" : "转发键盘 · ⌘ 对应 Win" }
        bezelColor = forwarding ? .controlAccentColor : nil
        toolTip = "仅在此按钮保持焦点时转发实体按键。Esc 退出，中文请用文字框确认后发送。"
    }

    override var acceptsFirstResponder: Bool { true }
    private var focused: Bool { forwarding && window?.isKeyWindow == true && window?.firstResponder === self }

    @objc private func toggleForwarding() {
        if forwarding { return stopForwarding() }
        guard let window, window.isKeyWindow, window.makeFirstResponder(self),
              window.firstResponder === self else { return }
        forwarding = true
        refreshTitle()
    }

    @objc func stopForwarding() {
        guard forwarding else { return }
        forwarding = false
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
    private static let modifiers: [UInt16: (NSEvent.ModifierFlags, Int32, Int32)] = [
        55: (.command, NX_DEVICELCMDKEYMASK, NX_DEVICERCMDKEYMASK),
        54: (.command, NX_DEVICERCMDKEYMASK, NX_DEVICELCMDKEYMASK),
        56: (.shift, NX_DEVICELSHIFTKEYMASK, NX_DEVICERSHIFTKEYMASK),
        60: (.shift, NX_DEVICERSHIFTKEYMASK, NX_DEVICELSHIFTKEYMASK),
        58: (.option, NX_DEVICELALTKEYMASK, NX_DEVICERALTKEYMASK),
        61: (.option, NX_DEVICERALTKEYMASK, NX_DEVICELALTKEYMASK),
        59: (.control, NX_DEVICELCTLKEYMASK, NX_DEVICERCTLKEYMASK),
        62: (.control, NX_DEVICERCTLKEYMASK, NX_DEVICELCTLKEYMASK)
    ]

    override func flagsChanged(with event: NSEvent) {
        guard focused else { return super.flagsChanged(with: event) }
        guard let (family, side, other) = Self.modifiers[event.keyCode] else { return }
        let flags = event.modifierFlags
        let hasSides = flags.rawValue & UInt(side | other) != 0
        let down = hasSides ? flags.rawValue & UInt(side) != 0 : flags.contains(family) && !keyboard.holds(event.keyCode)
        keyboard.change(event.keyCode, down: down).forEach(send)
    }

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        guard focused, event.type == .keyDown, event.modifierFlags.contains(.command),
              keyboard.holds(54) || keyboard.holds(55),
              !Self.localCommandKeys.contains(event.keyCode),
              PCKeys.scanCode(event.keyCode) != nil else { return false }
        // AppKit may consume key-up for a menu equivalent. Complete the chord here.
        if !event.isARepeat && !keyboard.holds(event.keyCode) {
            keyboard.change(event.keyCode, down: true).forEach(send)
            keyboard.change(event.keyCode, down: false).forEach(send)
        }
        return true
    }

    // Leave hide, quit, close, minimize, app switching, Spotlight, Esc and window cycling local.
    private static let localCommandKeys: Set<UInt16> = [4, 12, 13, 46, 48, 49, 53, 50]

    override func keyDown(with event: NSEvent) {
        guard focused else { return super.keyDown(with: event) }
        if event.keyCode == 53 { return stopForwarding() }
        if event.modifierFlags.contains(.command) {
            if !performKeyEquivalent(with: event) { super.keyDown(with: event) }
            return
        }
        keyboard.change(event.keyCode, down: true, isRepeat: event.isARepeat).forEach(send)
    }

    override func keyUp(with event: NSEvent) {
        guard focused else { return super.keyUp(with: event) }
        keyboard.change(event.keyCode, down: false).forEach(send)
    }
}
#endif
