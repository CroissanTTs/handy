#if os(iOS)
import OfficeDisplayCore
import SwiftUI
import UIKit

enum DirectEdit: Equatable {
    case commit(String), key(RemoteEditingKey), pasteText(String)
}

enum DirectPasteSource {
    case computer, local, unavailable
}

extension PCKeyLayout {
    /// UIKit does not identify the side of Control. Leave mapped positions
    /// to the physical keyboard, and keep Mac Control+C/X literal.
    func controlEditingKeys(mac: Bool) -> [String: RemoteEditingKey] {
        guard self[59] == 59, self[62] == 62 else { return [:] }
        var commands: [String: RemoteEditingKey] = [:]
        if self[9] == 9 { commands["v"] = .paste }
        if !mac, self[8] == 8 { commands["c"] = .copy }
        if !mac, self[7] == 7 { commands["x"] = .cut }
        return commands
    }
}

struct DirectTypingPanel: View {
    static let height: CGFloat = 44
    @ObservedObject var remote: Remote
    let generation: UUID
    var controlKeys: [String: RemoteEditingKey] = [:]
    @State private var warning: String?
    @StateObject private var responder = DesktopIMEReference()

    private var input: some View {
        DirectKeyboard(allowDeletion: remote.mode != .text, controlKeys: controlKeys,
                       pasteSource: remote.mode != .desktop ? .computer :
                          (remote.savesBinding && remote.features?.clipboard == true ? .local : .unavailable),
                       reference: remote.mode == .text ? nil : responder,
                       onHide: { remote.setKeyboardDock(.bar, generation: generation) },
                       onFocusLost: { remote.directKeyboardLostFocus(generation: generation) }) { edit in
            do {
                guard try remote.sendDirect(edit, generation: generation) else {
                    warning = remote.pasteNotice == nil ? "连接已变化，请重新打开键盘" : nil
                    return false
                }
                warning = nil
                return true
            } catch {
                warning = error.localizedDescription
                return false
            }
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            Spacer(minLength: 0)
            if let warning {
                Text(warning).font(.caption).foregroundStyle(.orange)
                    .padding(6).background(.regularMaterial, in: RoundedRectangle(cornerRadius: 8))
            }
            // One row follows the keyboard safe area. Keep shortcuts visible with
            // a floating or hardware keyboard even when UIKit hides accessories.
            Group {
                if remote.mode != .text {
                    DesktopKeyboardBar(remote: remote, generation: generation) {
                        responder.field?.prepareShortcut() == true
                    }
                    .background(alignment: .bottomLeading) {
                        input.frame(width: 1, height: 1).allowsHitTesting(false)
                    }
                } else {
                    HStack(spacing: 0) {
                        input
                            .padding(.horizontal, 8).padding(.vertical, 4)
                            .frame(maxWidth: .infinity).frame(height: Self.height)
                            .measuredForLayoutCheck("directField")
                        Button {
                            guard remote.typingDirectly, remote.inputGeneration == generation else { return }
                            remote.endDirectTyping(generation: generation)
                            remote.beginActions(at: .voice, generation: remote.inputGeneration)
                        } label: {
                            HandyGlyph(.voice, accent: Color(uiColor: typingColor(\.accent)))
                                .foregroundStyle(Color(uiColor: typingColor(\.ink)))
                                .frame(width: 44, height: Self.height).contentShape(Rectangle())
                        }
                        .buttonStyle(.plain).accessibilityLabel("语音输入").accessibilityIdentifier("desktop.directVoice")
                        .measuredForLayoutCheck("directVoice")
                        Button {
                            remote.endDirectTyping(generation: generation)
                        } label: {
                            HandyGlyph(.hideKeyboard, accent: Color(uiColor: typingColor(\.accent)))
                                .foregroundStyle(Color(uiColor: typingColor(\.ink)))
                                .frame(width: 44, height: Self.height).contentShape(Rectangle())
                        }
                        .accessibilityLabel("收起键盘")
                        .accessibilityIdentifier("desktop.directFinish")
                        .buttonStyle(.plain)
                        .measuredForLayoutCheck("directFinish")
                    }
                    .background(Color(uiColor: typingColor(\.surface)))
                }
            }
            .measuredForLayoutCheck("directPanel")
        }
    }
}

/// Keep one native IME responder across rotations. Only the text-only mode
/// needs a visible editing field. A desktop exposes just the shortcuts.
private final class DesktopIMEReference: ObservableObject {
    weak var field: DirectTextField?
}

private struct DirectKeyboard: UIViewRepresentable {
    let allowDeletion: Bool
    let controlKeys: [String: RemoteEditingKey]
    let pasteSource: DirectPasteSource
    let reference: DesktopIMEReference?
    let onHide: () -> Void
    let onFocusLost: () -> Void
    let send: (DirectEdit) -> Bool

    func makeUIView(context: Context) -> DirectTextField {
        let field = DirectTextField(allowDeletion: allowDeletion, pasteSource: pasteSource,
                                    onKeyboardHide: reference == nil ? nil : onHide,
                                    onFocusLost: onFocusLost, send: send)
        reference?.field = field
        return field
    }

    func updateUIView(_ view: DirectTextField, context: Context) { view.controlKeys = controlKeys }
    static func dismantleUIView(_ view: DirectTextField, coordinator: ()) { view.finish() }
}

private func typingColor(_ path: KeyPath<HandyPalette, Color>) -> UIColor {
    UIColor { traits in
        let palette = HandyPalette(scheme: traits.userInterfaceStyle == .dark ? .dark : .light)
        return UIColor(palette[keyPath: path])
    }
}

/// The field holds only unfinished input. Never keep a shadow copy of the
/// remote document or try to edit already submitted text via guessed ranges.
final class DirectTextField: UITextField, UITextFieldDelegate {
    private let send: (DirectEdit) -> Bool
    private let onFocusLost: () -> Void
    private var rejected = false
    private let active: (UITextField) -> Bool
    private var finishing = false
    private var pending = false
    private var started = false
    private let remoteEditing: Bool
    private let onKeyboardHide: (() -> Void)?
    private var softwareKeyboardShown = false
    private var hideRequest: UUID?
    private let pasteSource: DirectPasteSource

    init(allowDeletion: Bool, pasteSource: DirectPasteSource = .computer,
         onKeyboardHide: (() -> Void)? = nil, onFocusLost: @escaping () -> Void,
         active: @escaping (UITextField) -> Bool = { field in
        field.isFirstResponder && field.window?.isKeyWindow == true &&
            field.window?.windowScene?.activationState == .foregroundActive
    }, send: @escaping (DirectEdit) -> Bool) {
        self.send = send
        self.remoteEditing = allowDeletion
        self.onKeyboardHide = onKeyboardHide
        self.pasteSource = pasteSource
        self.onFocusLost = onFocusLost
        self.active = active
        super.init(frame: .zero)
        borderStyle = allowDeletion ? .none : .roundedRect
        tintColor = typingColor(\.accent)
        if !allowDeletion {
            attributedPlaceholder = NSAttributedString(string: "在电脑上直接打字",
                                                       attributes: [.foregroundColor: typingColor(\.muted)])
        }
        accessibilityLabel = "远程键盘"
        accessibilityIdentifier = "desktop.directField"
        autocapitalizationType = .none
        autocorrectionType = .no
        spellCheckingType = .no
        smartQuotesType = .no
        smartDashesType = .no
        smartInsertDeleteType = .no
        if #available(iOS 18.0, *) { writingToolsBehavior = .none }
        // Keep multiline Paste out of the single-line IME buffer. Text-only
        // sessions commit local text without requesting a clipboard channel.
        if !allowDeletion || pasteSource == .local {
            pasteConfiguration = UIPasteConfiguration(forAccepting: NSString.self)
        }
        if allowDeletion {
            // Keep the system IME, but omit its second row of local paste/undo
            // actions. The row above it always targets the authenticated host.
            inputAssistantItem.leadingBarButtonGroups = []
            inputAssistantItem.trailingBarButtonGroups = []
            if onKeyboardHide != nil {
                NotificationCenter.default.addObserver(self, selector: #selector(keyboardShown(_:)),
                                                       name: UIResponder.keyboardWillShowNotification, object: nil)
                NotificationCenter.default.addObserver(self, selector: #selector(keyboardShown(_:)),
                                                       name: UIResponder.keyboardDidShowNotification, object: nil)
                NotificationCenter.default.addObserver(self, selector: #selector(keyboardHidden(_:)),
                                                       name: UIResponder.keyboardDidHideNotification, object: nil)
            }
        }
        setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        delegate = self
        addTarget(self, action: #selector(changed), for: .editingChanged)
        NotificationCenter.default.addObserver(self, selector: #selector(deactivate(_:)),
                                               name: UIWindow.didResignKeyNotification, object: nil)
        NotificationCenter.default.addObserver(self, selector: #selector(deactivate(_:)),
                                               name: UIScene.willDeactivateNotification, object: nil)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    override var undoManager: UndoManager? { nil }

    // Some system keyboards deliver Paste as one UIKeyInput insertion.
    // UITextField turns every line break into a space before editingChanged.
    // Keep ordinary keys, Return, marked text and corrections on UIKit's path.
    private func insertDocument(_ value: String) -> Bool {
        guard markedTextRange == nil, value.utf8.count > 1,
              value.contains(where: { $0.isNewline || $0 == "\t" }) || value.contains("  ") else { return false }
        if remoteEditing && pasteSource == .unavailable {
            press(.paste)
        } else {
            deliverPaste(value)
        }
        return true
    }

    override func insertText(_ text: String) {
        if !insertDocument(text) { super.insertText(text) }
    }

    override func replace(_ range: UITextRange, withText text: String) {
        if range.isEmpty && insertDocument(text) { return }
        super.replace(range, withText: text)
    }

    var controlKeys: [String: RemoteEditingKey] = [:]
    override var keyCommands: [UIKeyCommand]? {
        guard !controlKeys.isEmpty, remoteEditing, pasteSource != .computer,
              markedTextRange == nil else { return super.keyCommands }
        let commands = controlKeys.keys.sorted().map { input in
            let command = UIKeyCommand(input: input, modifierFlags: .control, action: #selector(controlEdit(_:)))
            command.wantsPriorityOverSystemBehavior = true
            return command
        }
        return commands + (super.keyCommands ?? [])
    }

    @objc private func controlEdit(_ command: UIKeyCommand) {
        guard remoteEditing, pasteSource != .computer, command.modifierFlags == .control,
              let input = command.input, let edit = controlKeys[input] else { return }
        press(edit)
    }

    override func paste(_ sender: Any?) {
        if remoteEditing { return press(.paste) }
        guard prepareShortcut(), let value = DeviceClipboard.localText(from: .general) else { return }
        deliverPaste(value)
    }

    override func paste(itemProviders: [NSItemProvider]) {
        // A denied desktop Paste must never fall back to plain typing.
        if remoteEditing && pasteSource != .local { return press(.paste) }
        guard !finishing, active(self), markedTextRange == nil, !rejected,
              let provider = itemProviders.first(where: { $0.canLoadObject(ofClass: NSString.self) }) else { return }
        provider.loadObject(ofClass: NSString.self) { [weak self] object, _ in
            guard let value = object as? String else { return }
            DispatchQueue.main.async { [weak self] in self?.deliverPaste(value) }
        }
    }

    private func deliverPaste(_ value: String) {
        guard !value.isEmpty, prepareShortcut() else { return }
        if remoteEditing && pasteSource == .local { _ = send(.pasteText(value)) }
        else { rejected = !send(.commit(value)) }
    }

    override func didMoveToWindow() {
        super.didMoveToWindow()
        guard window != nil, !started else { return }
        started = true
        DispatchQueue.main.async { [weak self] in
            guard let self, !self.finishing, self.window?.isKeyWindow == true,
                  self.window?.windowScene?.activationState == .foregroundActive else { return }
            _ = self.becomeFirstResponder()
        }
    }

    override func willMove(toWindow newWindow: UIWindow?) {
        if let old = window, old !== newWindow { finish() }
        super.willMove(toWindow: newWindow)
    }

    // Wait until UIKit has updated markedTextRange. Some keyboards notify
    // editingChanged and unmarkText for the very same candidate.
    @objc private func changed() {
        guard !finishing else { discard(); return }
        guard !pending else { return }
        pending = true
        DispatchQueue.main.async { [weak self] in
            guard let self, self.pending else { return }
            self.pending = false
            self.commitIfReady()
        }
    }

    override func unmarkText() {
        super.unmarkText()
        changed()
    }

    private func commitIfReady() {
        guard !finishing, active(self) else { discard(); return }
        guard markedTextRange == nil, let value = text, !value.isEmpty else { return }
        text = ""
        rejected = !send(.commit(value))
    }

    override func deleteBackward() {
        guard !finishing, active(self) else { return }
        if markedTextRange != nil || !(text ?? "").isEmpty {
            super.deleteBackward()
        } else if !rejected {
            _ = send(.key(.backward))
        }
    }

    private func press(_ key: RemoteEditingKey) {
        guard !finishing, active(self) else { return }
        if key == .backward { deleteBackward(); return }
        guard prepareShortcut() else { return }
        _ = send(.key(key))
    }

    func prepareShortcut() -> Bool {
        guard !finishing, active(self), markedTextRange == nil else { return false }
        // A shortcut can arrive before the deferred editingChanged callback.
        commitIfReady()
        return !rejected && !finishing && active(self)
    }

    func textFieldShouldReturn(_ textField: UITextField) -> Bool {
        press(.enter)
        return false
    }

    private func discard() {
        pending = false
        text = ""
    }

    @objc private func keyboardShown(_ note: Notification) {
        guard !finishing, active(self) else { return }
        hideRequest = nil
        softwareKeyboardShown = true
    }

    @objc private func keyboardHidden(_ note: Notification) {
        // On iPad, the keyboard's own dismiss key may leave focus in the
        // text field. Ignore a hardware keyboard and transient rotations.
        guard softwareKeyboardShown, !finishing, active(self),
              window?.rootViewController?.transitionCoordinator == nil else { return }
        softwareKeyboardShown = false
        let request = UUID()
        hideRequest = request
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) { [weak self] in
            guard let self, self.hideRequest == request, !self.finishing, self.active(self) else { return }
            self.onKeyboardHide?()
        }
    }

    override func resignFirstResponder() -> Bool {
        let dismissed = !finishing && isFirstResponder && onKeyboardHide != nil
        discard()
        let ok = super.resignFirstResponder()
        discard()
        if ok, dismissed {
            hideRequest = nil
            DispatchQueue.main.async { [weak self] in
                guard let self, !self.finishing, !self.isFirstResponder else { return }
                self.onKeyboardHide?()
            }
        }
        return ok
    }

    @objc private func deactivate(_ note: Notification) {
        guard !finishing else { return }
        if let scene = note.object as? UIScene, scene === window?.windowScene {
            finish()
            onFocusLost()
        } else if let lost = note.object as? UIWindow, lost === window {
            finish()
            onFocusLost()
        }
    }

    func finish() {
        finishing = true
        discard()
        if isFirstResponder { _ = resignFirstResponder() }
    }
}
#endif
