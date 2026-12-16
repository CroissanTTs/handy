#if os(iOS)
import OfficeDisplayCore
import SwiftUI
import UIKit

enum DirectEdit: Equatable {
    case commit(String), key(RemoteEditingKey)
}

struct DirectTypingPanel: View {
    @ObservedObject var remote: Remote
    let generation: UUID
    @State private var warning: String?

    var body: some View {
        GeometryReader { area in
            // Keep the same text field while iOS resizes the content for
            // the keyboard, its accessory row, and the IME candidate bar.
            let compact = area.size.height < 132
            let gap = min(8, max(0, (area.size.height - 44) / 4))
            panel(compact: compact, width: area.size.width)
                .padding(.vertical, compact ? gap : 10)
                .padding(.horizontal, 10)
                .frame(maxWidth: 540)
                .handyPanel(16)
                .measuredForLayoutCheck("directPanel")
                .padding(.horizontal, 8)
                .padding(.vertical, gap)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottom)
        }
    }

    private func panel(compact: Bool, width: CGFloat) -> some View {
        VStack(spacing: 3) {
            if !compact {
                HStack {
                    Label("直输", systemImage: "keyboard").font(.caption.weight(.semibold))
                    Text(verbatim: remote.address).truncationMode(.middle).privacySensitive()
                    Spacer(minLength: 0)
                    Text(remote.mode == .text ? "纯文字，不能退格" : "选字后立即发送")
                }.lineLimit(1).font(.caption)
            }
            HStack(spacing: 8) {
                if compact {
                    VStack(alignment: .leading, spacing: 1) {
                        Text(verbatim: remote.address).truncationMode(.middle).privacySensitive()
                        if let warning {
                            Text(warning).foregroundStyle(.orange)
                        } else {
                            Text(remote.mode == .text ? "纯文字" : "直输")
                        }
                    }
                    .lineLimit(1).font(.caption)
                    .dynamicTypeSize(...DynamicTypeSize.xxLarge)
                    .frame(width: min(124, width * 0.22), alignment: .leading)
                }
                DirectKeyboard(allowDeletion: remote.mode != .text, onFocusLost: {
                    remote.endDirectTyping(generation: generation)
                }) { edit in
                    do {
                        guard try remote.sendDirect(edit, generation: generation) else {
                            warning = "输入目标已变化，请重新开启直输"
                            return false
                        }
                        warning = nil
                        return true
                    } catch {
                        warning = error.localizedDescription
                        return false
                    }
                }
                .frame(height: 44)
                .measuredForLayoutCheck("directField")
                Button {
                    remote.endDirectTyping(generation: generation)
                } label: {
                    Text("完成").fixedSize().frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
                }
                .accessibilityIdentifier("desktop.directFinish")
                .buttonStyle(.plain)
                .measuredForLayoutCheck("directFinish")
            }
            if !compact, let warning {
                Text(warning).font(.caption).foregroundStyle(.orange)
            }
        }
    }
}

private struct DirectKeyboard: UIViewRepresentable {
    let allowDeletion: Bool
    let onFocusLost: () -> Void
    let send: (DirectEdit) -> Bool

    func makeUIView(context: Context) -> DirectTextField {
        DirectTextField(allowDeletion: allowDeletion, onFocusLost: onFocusLost, send: send)
    }

    func updateUIView(_ view: DirectTextField, context: Context) {}
    static func dismantleUIView(_ view: DirectTextField, coordinator: ()) { view.finish() }
}

private func typingColor(_ path: KeyPath<HandyPalette, Color>) -> UIColor {
    UIColor { traits in
        let palette = HandyPalette(scheme: traits.userInterfaceStyle == .dark ? .dark : .light)
        return UIColor(palette[keyPath: path])
    }
}

/// The system keyboard owns this row. Scrolling and tapping a button must
/// leave both the text field and its pending IME candidate in place.
private final class DirectKeyStrip: UIScrollView {
    private let row = UIStackView()
    private var composing = false
    private var rejected = false

    init(press: @escaping (RemoteEditingKey) -> Void) {
        super.init(frame: CGRect(x: 0, y: 0, width: 320, height: 52))
        autoresizingMask = [.flexibleWidth]
        backgroundColor = typingColor(\.surface)
        tintColor = typingColor(\.accent)
        contentInsetAdjustmentBehavior = .never
        showsVerticalScrollIndicator = false
        accessibilityIdentifier = "desktop.directKeys"
        row.spacing = 6
        row.distribution = .fillEqually
        row.translatesAutoresizingMaskIntoConstraints = false
        addSubview(row)
        NSLayoutConstraint.activate([
            row.leadingAnchor.constraint(equalTo: contentLayoutGuide.leadingAnchor, constant: 8),
            row.trailingAnchor.constraint(equalTo: contentLayoutGuide.trailingAnchor, constant: -8),
            row.topAnchor.constraint(equalTo: contentLayoutGuide.topAnchor, constant: 4),
            row.bottomAnchor.constraint(equalTo: contentLayoutGuide.bottomAnchor, constant: -4),
            row.widthAnchor.constraint(greaterThanOrEqualTo: safeAreaLayoutGuide.widthAnchor, constant: -16),
            row.heightAnchor.constraint(equalToConstant: 44)
        ])
        for key in RemoteEditingKey.allCases {
            var style = UIButton.Configuration.tinted()
            style.cornerStyle = .medium
            style.title = key.title
            style.contentInsets = .init(top: 0, leading: 10, bottom: 0, trailing: 10)
            let button = UIButton(configuration: style)
            button.accessibilityIdentifier = "directKey." + key.rawValue
            switch key {
            case .left: button.accessibilityLabel = "远端向左"
            case .right: button.accessibilityLabel = "远端向右"
            case .up: button.accessibilityLabel = "远端向上"
            case .down: button.accessibilityLabel = "远端向下"
            case .backward: button.accessibilityLabel = "退格"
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
            (view as? UIButton)?.isEnabled = composing ? key == .backward : !rejected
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

    init(allowDeletion: Bool, onFocusLost: @escaping () -> Void,
         active: @escaping (UITextField) -> Bool = { field in
        field.isFirstResponder && field.window?.isKeyWindow == true &&
            field.window?.windowScene?.activationState == .foregroundActive
    }, send: @escaping (DirectEdit) -> Bool) {
        self.send = send
        self.onFocusLost = onFocusLost
        self.active = active
        super.init(frame: .zero)
        borderStyle = .roundedRect
        tintColor = typingColor(\.accent)
        attributedPlaceholder = NSAttributedString(string: "在电脑上直接打字",
                                                   attributes: [.foregroundColor: typingColor(\.muted)])
        accessibilityLabel = "直接打字，确认后立即发送"
        accessibilityIdentifier = "desktop.directField"
        autocapitalizationType = .none
        autocorrectionType = .no
        spellCheckingType = .no
        smartQuotesType = .no
        smartDashesType = .no
        smartInsertDeleteType = .no
        if #available(iOS 18.0, *) { writingToolsBehavior = .none }
        if allowDeletion {
            inputAccessoryView = DirectKeyStrip { [weak self] key in self?.press(key) }
            // Some software keyboards do not call deleteBackward for an empty field.
            let button = UIButton(type: .system)
            button.frame = CGRect(x: 0, y: 0, width: 44, height: 44)
            button.setImage(UIImage(systemName: "delete.left"), for: .normal)
            button.accessibilityLabel = "退格"
            button.accessibilityHint = "先修改正在组词的内容，没有组词时向远端发送退格"
            button.accessibilityIdentifier = "desktop.directBackward"
            button.addTarget(self, action: #selector(deleteBackward), for: .touchUpInside)
            rightView = button
            rightViewMode = .always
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
            (inputAccessoryView as? DirectKeyStrip)?.update(composing: markedTextRange != nil, rejected: rejected)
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
