#if os(iOS)
import OfficeDisplayCore
import SwiftUI
import UIKit

/// The visible keyboard button itself owns first responder. It never installs
/// a window monitor and cannot intercept typing in the local draft field.
struct HardwareKeyboardButton: UIViewRepresentable {
    let layout: PCKeyLayout
    let send: (PCInput) -> Void
    var paste: (() -> Void)? = nil
    var mac = false
    var shareWindows: () -> Bool = { false }

    func makeUIView(context: Context) -> KeyTarget {
        KeyTarget(layout: layout, send: send)
    }

    func updateUIView(_ view: KeyTarget, context: Context) {
        view.pasteLocal = paste
        view.mac = mac
        view.shareWindows = shareWindows
        view.scheme = context.environment.colorScheme
        view.apply(layout: layout, send: send)
    }

    static func dismantleUIView(_ view: KeyTarget, coordinator: ()) { view.finish() }

    final class KeyTarget: UIButton {
        var pasteLocal: (() -> Void)?
        var mac = false
        var shareWindows: () -> Bool = { false }
        private var layout: PCKeyLayout
        private var keyboard: PCHardwareKeyboard
        private var send: (PCInput) -> Void
        private var captured = Set<Int>()
        private var activating = false
        var scheme = ColorScheme.light {
            didSet { if scheme != oldValue { refresh() } }
        }

        init(layout: PCKeyLayout, send: @escaping (PCInput) -> Void) {
            self.layout = layout
            keyboard = PCHardwareKeyboard(command: .system, layout: layout)
            self.send = send
            super.init(frame: .zero)
            accessibilityIdentifier = "desktop.hardwareKeyboard"
            refresh()
            addTarget(self, action: #selector(toggle), for: .touchUpInside)
            NotificationCenter.default.addObserver(self, selector: #selector(deactivate(_:)),
                                                   name: UIScene.willDeactivateNotification, object: nil)
            NotificationCenter.default.addObserver(self, selector: #selector(deactivate(_:)),
                                                   name: UIWindow.didResignKeyNotification, object: nil)
        }

        @available(*, unavailable)
        required init?(coder: NSCoder) { fatalError() }

        func apply(layout: PCKeyLayout, send: @escaping (PCInput) -> Void) {
            if layout != self.layout {
                finish()
                keyboard = PCHardwareKeyboard(command: .system, layout: layout)
                self.layout = layout
            }
            self.send = send
        }

        override var canBecomeFirstResponder: Bool { activating || isFirstResponder }

        @objc private func toggle() {
            if isFirstResponder { finish() }
            else if window?.isKeyWindow == true, window?.windowScene?.activationState == .foregroundActive {
                activating = true
                defer { activating = false }
                _ = becomeFirstResponder()
            }
        }

        override func becomeFirstResponder() -> Bool {
            guard activating else { return false }
            let ok = super.becomeFirstResponder()
            refresh()
            return ok
        }

        override func resignFirstResponder() -> Bool {
            releaseKeys()
            let ok = super.resignFirstResponder()
            refresh()
            return ok
        }

        private func refresh() {
            let on = isFirstResponder
            let palette = HandyPalette(scheme: scheme)
            var style = on ? UIButton.Configuration.filled() : .tinted()
            style.title = on ? "转发中" : "外接键"
            style.baseBackgroundColor = UIColor(palette.accent)
            style.baseForegroundColor = UIColor(on ? palette.onAccent : palette.accent)
            style.contentInsets = .zero
            style.titleTextAttributesTransformer = UIConfigurationTextAttributesTransformer { input in
                var output = input
                output.font = UIFontMetrics(forTextStyle: .caption1).scaledFont(
                    for: UIFont.systemFont(ofSize: 13, weight: .semibold), maximumPointSize: 16)
                return output
            }
            configuration = style
            accessibilityLabel = on ? "停止转发实体键盘" : "转发实体键盘"
            accessibilityHint = "再次点按或按 Command 加句号退出，中文请用文字框"
            accessibilityValue = on ? "已开启" : "已关闭"
        }

        private func releaseKeys() {
            captured.removeAll()
            keyboard.release().forEach(send)
        }

        func finish() {
            if isFirstResponder { _ = resignFirstResponder() } else { releaseKeys() }
        }

        override func willMove(toWindow newWindow: UIWindow?) {
            if window !== newWindow { finish() }
            super.willMove(toWindow: newWindow)
        }

        @objc private func deactivate(_ note: Notification) {
            if let lost = note.object as? UIWindow, lost === window { finish() }
            if let scene = note.object as? UIScene, scene === window?.windowScene { finish() }
        }

        override func pressesBegan(_ presses: Set<UIPress>, with event: UIPressesEvent?) {
            guard isFirstResponder, window?.isKeyWindow == true, window?.windowScene?.activationState == .foregroundActive else {
                return super.pressesBegan(presses, with: event)
            }
            if presses.contains(where: { press in
                guard let key = press.key else { return false }
                return key.modifierFlags.contains(.command) && key.keyCode == .keyboardPeriod
            }) {
                finish()
                return
            }
            var local = presses
            // UIPressesEvent is a set. Process both sides before the base
            // key to avoid inferring a left modifier for a right-hand chord.
            let ordered = presses.sorted {
                ($0.key?.keyCode.rawValue ?? 0) > ($1.key?.keyCode.rawValue ?? 0)
            }
            for press in ordered {
                guard let key = press.key else { continue }
                let usage = Int(key.keyCode.rawValue)
                var flags: PCHardwareKeyboard.Modifiers = []
                if key.modifierFlags.contains(.command) { flags.insert(.command) }
                if key.modifierFlags.contains(.control) { flags.insert(.control) }
                if key.modifierFlags.contains(.alternate) { flags.insert(.option) }
                if key.modifierFlags.contains(.shift) { flags.insert(.shift) }
                if let pasteLocal, let releases = keyboard.consumePaste(usage, modifiers: flags, mac: mac,
                                                                       shareWindows: shareWindows()) {
                    releases.forEach(send)
                    if captured.insert(usage).inserted { pasteLocal() }
                    local.remove(press)
                    continue
                }
                // Pass local equivalents through the state machine as well
                // so they cancel a pending Command tap without sending it.
                let remote = keyboard.captures(usage, modifiers: flags)
                keyboard.press(usage, modifiers: flags).forEach(send)
                guard remote else { continue }
                captured.insert(usage)
                local.remove(press)
            }
            if !local.isEmpty { super.pressesBegan(local, with: event) }
        }

        override func pressesEnded(_ presses: Set<UIPress>, with event: UIPressesEvent?) {
            var local = presses
            for press in presses {
                guard let key = press.key else { continue }
                let usage = Int(key.keyCode.rawValue)
                guard captured.remove(usage) != nil else { continue }
                keyboard.lift(usage).forEach(send)
                local.remove(press)
            }
            if !local.isEmpty { super.pressesEnded(local, with: event) }
        }

        override func pressesCancelled(_ presses: Set<UIPress>, with event: UIPressesEvent?) {
            releaseKeys()
            super.pressesCancelled(presses, with: event)
        }
    }
}
#endif
