#if os(iOS)
import OfficeDisplayCore
import SwiftUI

/// The same hit target and baseline are used on both sides of a fold.
struct KeyboardBarHandle: View {
    let remote: Remote
    let generation: UUID
    let folded: Bool
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = HandyPalette(scheme: scheme)
        let id = folded ? "unfoldKeys" : "foldKeys"
        return Button {
            remote.setKeyboardDock(folded ? .bar : .collapsed, generation: generation)
        } label: {
            Image(systemName: folded ? "chevron.right" : "chevron.left")
                .font(.system(size: 16, weight: .semibold))
                .frame(width: 32, height: 32)
                .foregroundStyle(palette.onAccent)
                .background(palette.accent, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                .frame(width: 44, height: DirectTypingPanel.height)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(folded ? "展开功能栏" : "收起功能栏")
        .accessibilityIdentifier("desktop." + id)
        .measuredForLayoutCheck(id)
    }
}

/// Only the user's shortcuts for this host appear at the left. The computer
/// keyboard and the native input method deliberately have separate lifetimes.
struct DesktopKeyboardBar: View {
    @ObservedObject var remote: Remote
    let generation: UUID
    let prepareShortcut: () -> Bool

    init(remote: Remote, generation: UUID, prepareShortcut: @escaping () -> Bool = { true }) {
        self.remote = remote
        self.generation = generation
        self.prepareShortcut = prepareShortcut
    }
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    private var shelf = ShortcutShelf()
    private var target: SavedShortcut.Target { remote.features?.macOS == true ? .mac : .windows }
    private var computer: Bool { remote.keyboardDock == .computer }
    private var parked: Bool { remote.keyboardDock == .bar }

    var body: some View {
        HStack(spacing: 0) {
            if parked {
                KeyboardBarHandle(remote: remote, generation: generation, folded: false)
            }
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 4) {
                    ForEach(shelf.items(for: target)) { item in
                        Button {
                            guard prepareShortcut() else { return }
                            remote.sendKeyboardKey(item, generation: generation)
                        } label: {
                            Text(verbatim: item.title).font(.system(size: 14, weight: .medium))
                                .lineLimit(1).padding(.horizontal, 12).frame(minWidth: 40, minHeight: 32)
                                .foregroundStyle(palette.accent)
                                .background(palette.tint, in: RoundedRectangle(cornerRadius: 9))
                                .frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
                        }
                        .accessibilityIdentifier("desktop.savedKey")
                        .disabled(!item.available(legacyMac: remote.features?.legacyMacKeyboard == true))
                    }
                }
                .padding(.horizontal, 6)
            }
            .frame(maxWidth: .infinity).frame(height: 44)
            .measuredForLayoutCheck("directField")
            tool("快捷键设置", id: "directShortcuts", image: "slider.horizontal.3") {
                remote.setKeyboardDock(.editing, generation: generation)
            }
            tool(computer ? "收起电脑键盘" : "打开电脑键盘", id: "virtualKeyboard",
                 image: "keyboard", badge: true, active: computer) {
                remote.setKeyboardDock(computer ? .bar : .computer, generation: generation)
            }
            tool("语音输入", id: "directVoice", image: "mic") {
                guard generation == remote.inputGeneration else { return }
                if !parked && !remote.setKeyboardDock(.bar, generation: generation) { return }
                remote.beginActions(at: .voice, generation: remote.inputGeneration)
            }
            tool(parked ? "弹出键盘" : "收起键盘", id: "directFinish",
                 image: parked ? "keyboard" : "keyboard.chevron.compact.down", up: parked) {
                if parked { remote.beginDirectTyping(generation: generation) }
                else { remote.setKeyboardDock(.bar, generation: generation) }
            }
        }
        .buttonStyle(.plain)
        .frame(height: DirectTypingPanel.height)
        .background(palette.surface)
        .overlay(alignment: .top) { palette.border.frame(height: 0.5).allowsHitTesting(false) }
    }

    private func tool(_ title: String, id: String, image: String, badge: Bool = false, up: Bool = false,
                      active: Bool = false, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: image).font(.system(size: 18, weight: .medium))
                .foregroundStyle(active ? palette.onAccent : palette.ink)
                .frame(width: 36, height: 34)
                .background(active ? palette.accent : .clear, in: RoundedRectangle(cornerRadius: 9))
                .overlay(alignment: .bottomTrailing) {
                    if badge || up {
                        Group {
                            if up { Image(systemName: "chevron.up") }
                            else { Text(verbatim: "V") }
                        }
                        .font(.system(size: 10, weight: .heavy))
                        .foregroundStyle(active ? palette.accent : palette.onAccent)
                        .frame(width: 15, height: 15)
                        .background(active ? palette.surface : palette.accent, in: Circle())
                    }
                }
                .frame(width: 44, height: 44).contentShape(Rectangle())
        }
        .accessibilityLabel(Text(title)).accessibilityIdentifier("desktop." + id)
        .measuredForLayoutCheck(id)
    }
}

/// Only local selections survive between taps. Pressing a non-modifier
/// sends one complete chord through the target's existing key map.
struct ComputerKeys {
    private(set) var modifiers: [UInt16] = []

    mutating func tap(_ key: UInt16) -> [UInt16]? {
        guard PCKeyLayout.supports(key) else { return nil }
        if PCKeyLayout.modifiers.contains(key) {
            if let index = modifiers.firstIndex(of: key) { modifiers.remove(at: index) }
            else if modifiers.count < 4 { modifiers.append(key) }
            return nil
        }
        defer { modifiers.removeAll() }
        return modifiers + [key]
    }

    mutating func takeModifiers() -> [UInt16] {
        defer { modifiers.removeAll() }
        return modifiers
    }

    static func label(_ key: UInt16, mac: Bool) -> String {
        switch key {
        case 54, 55: return mac ? "⌘" : "Win"
        case 58, 61: return mac ? "⌥" : "Alt"
        case 59, 62: return "Ctrl"
        case 56, 60: return "Shift"
        case 51: return mac ? "delete" : "Backspace"
        case 57: return mac ? "caps lock" : "Caps Lock"
        case 36: return mac ? "return" : "Enter"
        case 53: return mac ? "esc" : "Esc"
        case 48: return mac ? "tab" : "Tab"
        case 113: return mac ? "F15" : "Pause"
        case 110: return "Menu"
        case 71: return mac ? "Clear" : "Num"
        case 105: return mac ? "F13" : "PrtSc"
        case 107: return mac ? "F14" : "ScrLk"
        case 114: return mac ? "Help" : "Ins"
        case 116: return "PgUp"
        case 117: return mac ? "⌦" : "Del"
        case 121: return "PgDn"
        default:
            return PhysicalKeyEditor.name(key, windows: !mac).replacingOccurrences(of: "数字键盘 ", with: "")
        }
    }
}

struct DesktopComputerKeyboard: View {
    @ObservedObject var remote: Remote
    let generation: UUID
    @Environment(\.colorScheme) private var scheme
    @State private var keys = ComputerKeys()
    @State private var extended: Bool

    init(remote: Remote, generation: UUID, extended: Bool = false) {
        self.remote = remote
        self.generation = generation
        _extended = State(initialValue: extended)
    }

    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    private var mac: Bool { remote.features?.macOS == true }
    private var target: SavedShortcut.Target { mac ? .mac : .windows }

    static func height(in size: CGSize) -> CGFloat {
        // Six 44 pt hit rows, the page switcher and bottom inset. On a phone
        // leave a portion of the desktop visible and scroll the key surface.
        min(316, max(88, (size.height - DirectTypingPanel.height) * 0.68))
    }

    var body: some View {
        VStack(spacing: 0) {
            header
            GeometryReader { area in
                let layout = ComputerKeyboardLayout(mac: mac, extended: extended, available: area.size.width)
                ScrollView([.horizontal, .vertical], showsIndicators: true) {
                    ZStack(alignment: .topLeading) {
                        ForEach(layout.keys) { slot in
                            key(slot.id, size: slot.frame.size)
                                .position(x: slot.frame.midX, y: slot.frame.midY)
                        }
                    }
                    .frame(width: layout.width, height: ComputerKeyboardLayout.height, alignment: .topLeading)
                    .padding(.bottom, 8)
                }
                .id([mac, extended])
                .background(mac ? palette.color(0x101113, 0xd1d2d6) : palette.color(0x1c1e21, 0xe5e9ef))
            }
        }
        .onChange(of: mac) { _ in
            keys = ComputerKeys()
            extended = false
        }
        .background(palette.rail)
        .foregroundStyle(palette.ink)
        .buttonStyle(.plain)
        .measuredForLayoutCheck("computerKeys")
    }

    private var header: some View {
        HStack(spacing: 4) {
            Button { extended.toggle() } label: {
                Label(extended ? "主键盘" : "导航与数字", systemImage: extended ? "keyboard" : "square.grid.3x3")
                    .font(.system(size: 14, weight: .medium))
                    .frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
            }
            .accessibilityIdentifier("computer.page")
            Spacer(minLength: 0)
            if !keys.modifiers.isEmpty {
                Button("取消") { keys = ComputerKeys() }.frame(minWidth: 44, minHeight: 44)
                Button("单独发送") { send(keys.takeModifiers()) }
                    .padding(.horizontal, 6).frame(minHeight: 44)
                    .accessibilityIdentifier("computer.modifiers")
            } else if remote.canExchangeClipboard {
                if #available(iOS 16, macCatalyst 16, *), !HandyLayout.exerciseIOS15 {
                    PasteButton(payloadType: String.self) { values in
                        guard let text = values.first else { return }
                        remote.pasteLocal(generation: generation, read: { text })
                    }
                    .labelStyle(.iconOnly).accessibilityLabel("粘贴本机文字")
                    .accessibilityIdentifier("computer.paste").frame(width: 44, height: 44)
                } else {
                    Button("粘贴本机") { remote.pasteLocal(generation: generation) }
                        .frame(minWidth: 44, minHeight: 44).accessibilityIdentifier("computer.paste")
                }
                Button("剪贴板") { remote.beginActions(at: .clipboard, generation: generation) }
                    .frame(minWidth: 58, minHeight: 44).accessibilityIdentifier("computer.clipboard")
            }
        }
        .font(.system(size: 14, weight: .medium)).lineLimit(1).minimumScaleFactor(0.75)
        .foregroundStyle(palette.accent).tint(palette.accent)
        .padding(.horizontal, 12).frame(height: 44)
    }

    private func key(_ position: UInt16, size: CGSize) -> some View {
        let selected = keys.modifiers.contains(position)
        let legacy = remote.features?.legacyMacKeyboard == true
        let supported = !legacy || SavedShortcut(target: target, keys: [position]).available(legacyMac: true)
        let modifier = PCKeyLayout.modifiers.contains(position)
        let off = !supported || (modifier && keys.modifiers.count >= 4 && !selected)
        return Button {
            if let chord = keys.tap(position) { send(chord) }
        } label: {
            ComputerKeyFace(position: position, mac: mac, extended: extended, selected: selected, palette: palette)
                .frame(width: size.width, height: size.height)
                .contentShape(Rectangle())
        }
        .buttonStyle(ComputerKeyPress())
        .accessibilityLabel(Text(PhysicalKeyEditor.name(position, windows: !mac)))
        .accessibilityIdentifier("computer.key.\(position)")
        .measuredForLayoutCheck("computerKey.\(position)")
        .accessibilityAddTraits(selected ? .isSelected : [])
        .disabled(off).opacity(off ? 0.36 : 1)
    }

    private func send(_ positions: [UInt16]) {
        let button = SavedShortcut(target: target, keys: positions)
        remote.sendKeyboardKey(button, generation: generation)
    }
}

private struct ComputerKeyPress: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.opacity(configuration.isPressed ? 0.76 : 1)
            .offset(y: configuration.isPressed ? 1 : 0)
    }
}

private struct ComputerKeyFace: View {
    let position: UInt16
    let mac: Bool
    let extended: Bool
    let selected: Bool
    let palette: HandyPalette

    private var fill: Color {
        if selected { return palette.accent }
        return mac ? Color(white: 0.17) : palette.color(0x33363a, 0xfdfefe)
    }
    private var ink: Color {
        if selected { return palette.onAccent }
        return mac ? .white : palette.color(0xf5f6f7, 0x222a35)
    }
    private var name: String { ComputerKeys.label(position, mac: mac) }
    private static let shifted: [UInt16: String] = [
        50: "~", 18: "!", 19: "@", 20: "#", 21: "$", 23: "%", 22: "^", 26: "&",
        28: "*", 25: "(", 29: ")", 27: "_", 24: "+", 33: "{", 30: "}", 42: "|",
        41: ":", 39: "\"", 43: "<", 47: ">", 44: "?"
    ]

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: mac ? 6 : 3, style: .continuous)
        legend
            .lineLimit(1).minimumScaleFactor(0.70).foregroundStyle(ink)
            .padding(.horizontal, 4).padding(.vertical, 2)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(fill, in: shape)
            .overlay(shape.stroke(mac ? .white.opacity(0.12) : .black.opacity(0.10), lineWidth: 0.7))
            .shadow(color: .black.opacity(mac ? 0.50 : 0.22), radius: 0, y: 1)
            .padding(.horizontal, 2).padding(.top, 2).padding(.bottom, 3)
    }

    @ViewBuilder private var legend: some View {
        if position == 49 {
            Color.clear
        } else if mac, let (symbol, word) = macModifier {
            let edge: HorizontalAlignment = [54, 61, 62].contains(position) ? .leading : .trailing
            VStack(alignment: edge, spacing: 1) {
                Text(verbatim: symbol).font(.system(size: 15, weight: .medium))
                Text(verbatim: word).font(.system(size: 11))
            }
        } else if let upper = Self.shifted[position] {
            VStack(spacing: 0) {
                Text(verbatim: upper).font(.system(size: 12))
                Text(verbatim: name).font(.system(size: 15, weight: .medium))
            }
            .frame(maxWidth: .infinity, alignment: mac ? .center : .leading)
            .padding(.leading, mac ? 0 : 5)
        } else if extended && position == 51 {
            Image(systemName: "delete.left").font(.system(size: 16))
        } else if mac && (position == 56 || position == 60) {
            Text("⇧").font(.system(size: 19, weight: .medium))
        } else if [123, 124, 125, 126].contains(position) {
            Image(systemName: arrow).font(.system(size: 15, weight: .medium))
        } else {
            Text(verbatim: name)
                .font(.system(size: name.count == 1 ? 18 : 13, weight: mac ? .regular : .medium))
                .frame(maxWidth: .infinity, alignment: alignment)
                .padding(.horizontal, alignment == .center ? 0 : 3)
        }
    }

    private var macModifier: (String, String)? {
        switch position {
        case 55, 54: return ("⌘", "command")
        case 58, 61: return ("⌥", "option")
        case 59: return ("⌃", extended ? "L ctrl" : "control")
        case 62: return ("⌃", "R ctrl")
        default: return nil
        }
    }
    private var alignment: Alignment {
        switch position {
        case 48, 57, 56: return .leading
        case 51, 36, 60: return .trailing
        default: return .center
        }
    }
    private var arrow: String {
        let prefix = mac ? "arrowtriangle." : "arrow."
        let side: String
        switch position {
        case 123: side = "left"
        case 124: side = "right"
        case 125: side = "down"
        default: side = "up"
        }
        return prefix + side + (mac ? ".fill" : "")
    }
}
#endif
