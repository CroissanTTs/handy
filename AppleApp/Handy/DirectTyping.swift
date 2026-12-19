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

struct DirectTypingPanel: View {
    static let height: CGFloat = 44
    @ObservedObject var remote: Remote
    let generation: UUID
    @State private var warning: String?

    var body: some View {
        VStack(spacing: 0) {
            Spacer(minLength: 0)
            if let warning {
                Text(warning).font(.caption).foregroundStyle(.orange)
                    .padding(6).background(.regularMaterial, in: RoundedRectangle(cornerRadius: 8))
            }
            // One row follows the keyboard safe area. Keep shortcuts visible with
            // a floating or hardware keyboard even when UIKit hides accessories.
            HStack(spacing: 0) {
                DirectKeyboard(allowDeletion: remote.mode != .text, mac: remote.features?.macOS == true,
                               pasteSource: remote.mode != .desktop ? .computer :
                                  (remote.savesBinding && remote.features?.clipboard == true ? .local : .unavailable),
                               onFocusLost: { remote.endDirectTyping(generation: generation) }) { edit in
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
                .frame(maxWidth: .infinity).frame(height: Self.height)
                .measuredForLayoutCheck("directField")
                if remote.mode != .text {
                    Button {
                        guard remote.typingDirectly, remote.inputGeneration == generation else { return }
                        remote.endDirectTyping(generation: generation)
                        remote.beginShortcuts(generation: remote.inputGeneration)
                    } label: {
                        Image(systemName: "command").frame(width: 44, height: Self.height).contentShape(Rectangle())
                    }
                    .buttonStyle(.plain).accessibilityLabel("全部快捷键").accessibilityIdentifier("desktop.directShortcuts")
                    .measuredForLayoutCheck("directShortcuts")
                }
                Button {
                    guard remote.typingDirectly, remote.inputGeneration == generation else { return }
                    remote.endDirectTyping(generation: generation)
                    remote.beginActions(at: .voice, generation: remote.inputGeneration)
                } label: {
                    Image(systemName: "mic").frame(width: 44, height: Self.height).contentShape(Rectangle())
                }
                .buttonStyle(.plain).accessibilityLabel("语音输入").accessibilityIdentifier("desktop.directVoice")
                .measuredForLayoutCheck("directVoice")
                Button {
                    remote.endDirectTyping(generation: generation)
                } label: {
                    Image(systemName: "keyboard.chevron.compact.down")
                        .frame(width: 44, height: Self.height).contentShape(Rectangle())
                }
                .accessibilityLabel("收起键盘")
                .accessibilityIdentifier("desktop.directFinish")
                .buttonStyle(.plain)
                .measuredForLayoutCheck("directFinish")
            }
            .background(Color(uiColor: typingColor(\.surface)))
            .measuredForLayoutCheck("directPanel")
        }
    }
}

/// Keep one native IME responder across rotations. Only the text-only mode
/// needs a visible editing field. A desktop exposes just the shortcuts.
private struct DirectKeyboard: UIViewRepresentable {
    let allowDeletion: Bool
    let mac: Bool
    let pasteSource: DirectPasteSource
    let onFocusLost: () -> Void
    let send: (DirectEdit) -> Bool

    func makeUIView(context: Context) -> DirectKeyboardRow {
        DirectKeyboardRow(field: DirectTextField(allowDeletion: allowDeletion, mac: mac, pasteSource: pasteSource,
                                                  onFocusLost: onFocusLost, send: send))
    }

    func updateUIView(_ view: DirectKeyboardRow, context: Context) {}
    static func dismantleUIView(_ view: DirectKeyboardRow, coordinator: ()) { view.field.finish() }
}

private final class DirectKeyboardRow: UIView {
    let field: DirectTextField

    init(field: DirectTextField) {
        self.field = field
        super.init(frame: .zero)
        addSubview(field)
        if let strip = field.keyStrip { addSubview(strip) }
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    override func layoutSubviews() {
        super.layoutSubviews()
        if let strip = field.keyStrip {
            // A tiny, live responder anchors the system candidate list. No
            // duplicate text, destination address or send action is drawn.
            field.frame = CGRect(x: 0, y: max(0, bounds.height - 2), width: 1, height: 1)
            strip.frame = bounds
        } else {
            field.frame = bounds.insetBy(dx: 8, dy: 4)
        }
    }
}

private func typingColor(_ path: KeyPath<HandyPalette, Color>) -> UIColor {
    UIColor { traits in
        let palette = HandyPalette(scheme: traits.userInterfaceStyle == .dark ? .dark : .light)
        return UIColor(palette[keyPath: path])
    }
}

/// Scrolling and tapping a key in the keyboard row must
/// leave both the text field and its pending IME candidate in place.
private final class DirectKeyStrip: UIScrollView {
    private let row = UIStackView()
    private var composing = false
    private var rejected = false

    init(mac: Bool, pasteTarget: DirectTextField, pasteSource: DirectPasteSource,
         press: @escaping (RemoteEditingKey) -> Void) {
        super.init(frame: CGRect(x: 0, y: 0, width: 320, height: DirectTypingPanel.height))
        autoresizingMask = [.flexibleWidth]
        backgroundColor = typingColor(\.surface)
        tintColor = typingColor(\.accent)
        contentInsetAdjustmentBehavior = .never
        showsVerticalScrollIndicator = false
        accessibilityIdentifier = "desktop.directKeys"
        row.spacing = 2
        row.translatesAutoresizingMaskIntoConstraints = false
        addSubview(row)
        NSLayoutConstraint.activate([
            row.leadingAnchor.constraint(equalTo: contentLayoutGuide.leadingAnchor, constant: 8),
            row.trailingAnchor.constraint(equalTo: contentLayoutGuide.trailingAnchor, constant: -8),
            row.topAnchor.constraint(equalTo: contentLayoutGuide.topAnchor),
            row.bottomAnchor.constraint(equalTo: contentLayoutGuide.bottomAnchor),
            row.heightAnchor.constraint(equalToConstant: 44)
        ])
        for key in RemoteEditingKey.allCases {
            if key == .paste, pasteSource == .local, #available(iOS 16, macCatalyst 16, *),
               !HandyLayout.exerciseIOS15 {
                let config = UIPasteControl.Configuration()
                config.displayMode = .iconOnly
                config.baseForegroundColor = typingColor(\.accent)
                config.baseBackgroundColor = typingColor(\.tint)
                let paste = UIPasteControl(configuration: config)
                paste.target = pasteTarget
                paste.accessibilityIdentifier = "directKey.paste"
                paste.accessibilityLabel = "粘贴本机文字"
                paste.accessibilityHint = "⌘V"
                paste.widthAnchor.constraint(equalToConstant: 44).isActive = true
                row.addArrangedSubview(paste)
                continue
            }
            var style = UIButton.Configuration.tinted()
            style.cornerStyle = .medium
            let hint = key.shortcut(mac: mac)
            if key == .switchApp || key == .systemAction {
                style.title = hint
            } else {
                style.title = key.title
            }
            style.titleTextAttributesTransformer = UIConfigurationTextAttributesTransformer { value in
                var result = value
                result.font = .systemFont(ofSize: 13, weight: .medium)
                return result
            }
            style.contentInsets = .init(top: 0, leading: 5, bottom: 0, trailing: 5)
            style.background.backgroundInsets = .init(top: 6, leading: 1, bottom: 6, trailing: 1)
            let button = UIButton(configuration: style)
            button.accessibilityIdentifier = "directKey." + key.rawValue
            button.accessibilityHint = hint
            switch key {
            case .paste where pasteSource != .computer:
                button.accessibilityLabel = "粘贴本机文字"
                button.accessibilityHint = pasteSource == .local ? "⌘V" : "需要已配对且允许共享剪贴板的桌面"
            case .left: button.accessibilityLabel = "远端向左"
            case .right: button.accessibilityLabel = "远端向右"
            case .up: button.accessibilityLabel = "远端向上"
            case .down: button.accessibilityLabel = "远端向下"
            case .backward: button.accessibilityLabel = "退格"
            case .systemAction: button.accessibilityLabel = mac ? "远端系统搜索" : "远端显示桌面"
            default: button.accessibilityLabel = "远端" + key.title
            }
            button.widthAnchor.constraint(greaterThanOrEqualToConstant: 48).isActive = true
            button.addAction(UIAction { [weak button] _ in
                // A delayed action may outlive a marked range cleared by
                // local backspace. Respect the state shown to the user.
                guard button?.isEnabled == true else { return }
                press(key)
            }, for: .touchUpInside)
            row.addArrangedSubview(button)
        }
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    override func safeAreaInsetsDidChange() {
        super.safeAreaInsetsDidChange()
        contentInset = .init(top: 0, left: safeAreaInsets.left, bottom: 0, right: safeAreaInsets.right)
    }

    func update(composing: Bool, rejected: Bool) {
        guard self.composing != composing || self.rejected != rejected else { return }
        self.composing = composing
        self.rejected = rejected
        for (key, view) in zip(RemoteEditingKey.allCases, row.arrangedSubviews) {
            if let button = view as? UIButton {
                button.isEnabled = composing ? key == .backward : !rejected
            } else {
                view.isUserInteractionEnabled = !composing && !rejected
            }
        }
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
    private let pasteSource: DirectPasteSource

    private(set) var keyStrip: UIScrollView?

    init(allowDeletion: Bool, mac: Bool = false, pasteSource: DirectPasteSource = .computer,
         onFocusLost: @escaping () -> Void,
         active: @escaping (UITextField) -> Bool = { field in
        field.isFirstResponder && field.window?.isKeyWindow == true &&
            field.window?.windowScene?.activationState == .foregroundActive
    }, send: @escaping (DirectEdit) -> Bool) {
        self.send = send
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
        if allowDeletion {
            // Keep the system IME, but omit its second row of local paste/undo
            // actions. The row above it always targets the authenticated host.
            inputAssistantItem.leadingBarButtonGroups = []
            inputAssistantItem.trailingBarButtonGroups = []
            if pasteSource == .local { pasteConfiguration = UIPasteConfiguration(forAccepting: NSString.self) }
            keyStrip = DirectKeyStrip(mac: mac, pasteTarget: self, pasteSource: pasteSource) { [weak self] key in
                self?.press(key)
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

    override func paste(_ sender: Any?) {
        if keyStrip != nil { press(.paste) }
        else { super.paste(sender) }
    }

    override func paste(itemProviders: [NSItemProvider]) {
        guard keyStrip != nil else { return super.paste(itemProviders: itemProviders) }
        // A system-supplied provider must never turn a denied Paste into
        // plain keyboard typing via UITextField's default insertion.
        guard pasteSource == .local else { return press(.paste) }
        guard !finishing, active(self), markedTextRange == nil, !rejected,
              let provider = itemProviders.first(where: { $0.canLoadObject(ofClass: NSString.self) }) else { return }
        provider.loadObject(ofClass: NSString.self) { [weak self] object, _ in
            let value = (object as? NSString).map { $0 as String } ?? ""
            DispatchQueue.main.async {
                guard let self, !self.finishing, self.active(self), self.markedTextRange == nil else { return }
                self.commitIfReady()
                if !self.rejected { _ = self.send(.pasteText(value)) }
            }
        }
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
        defer {
            (keyStrip as? DirectKeyStrip)?.update(composing: markedTextRange != nil, rejected: rejected)
        }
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
        guard markedTextRange == nil else { return }
        // A button can arrive before the deferred editingChanged callback.
        commitIfReady()
        guard !rejected, !finishing, active(self) else { return }
        _ = send(.key(key))
    }

    func textFieldShouldReturn(_ textField: UITextField) -> Bool {
        press(.enter)
        return false
    }

    private func discard() {
        pending = false
        text = ""
    }

    override func resignFirstResponder() -> Bool {
        discard()
        let ok = super.resignFirstResponder()
        discard()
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
