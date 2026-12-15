#if os(iOS)
import OfficeDisplayCore
import SwiftUI
import UIKit

enum DirectEdit: Equatable {
    case commit(String), backward, enter
}

struct DirectTypingPanel: View {
    @ObservedObject var remote: Remote
    let generation: UUID
    @State private var warning: String?

    var body: some View {
        VStack(spacing: 3) {
            HStack {
                Label("直输", systemImage: "keyboard").fontWeight(.semibold)
                Text(verbatim: remote.address).truncationMode(.middle).privacySensitive()
                Spacer(minLength: 0)
                Text(remote.mode == .text ? "纯文字，不能退格" : "选字后立即发送")
            }.lineLimit(1).font(.caption)
            HStack(spacing: 8) {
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
            if let warning {
                Text(warning).font(.caption).foregroundStyle(.orange)
            }
        }
        .padding(10)
        .frame(maxWidth: 540)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 16))
        .measuredForLayoutCheck("directPanel")
        .padding(8)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottom)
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
        placeholder = "在电脑上直接打字"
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
        guard markedTextRange == nil, let value = text, !value.isEmpty else { return }
        text = ""
        rejected = !send(.commit(value))
    }

    override func deleteBackward() {
        guard !finishing, active(self) else { return }
        if markedTextRange != nil || !(text ?? "").isEmpty {
            super.deleteBackward()
        } else if !rejected {
            _ = send(.backward)
        }
    }

    func textFieldShouldReturn(_ textField: UITextField) -> Bool {
        guard !finishing, active(self), markedTextRange == nil else { return false }
        commitIfReady()
        // Never submit the remote form if the preceding edit was rejected.
        // The next valid commit (or an explicit restart) re-enables editing keys.
        if !rejected { _ = send(.enter) }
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
