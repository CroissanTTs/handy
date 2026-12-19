#if os(iOS)
import OfficeDisplayCore
import SwiftUI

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
                tool("收起快捷栏", id: "foldKeys", image: "chevron.left") {
                    remote.setKeyboardDock(.collapsed, generation: generation)
                }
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

/// Physical positions, as in the shortcut editor. Only the labels vary by host.
/// No synthetic modifier is held on the remote between two separate taps.
struct ComputerKeys {
    static let standard: [[UInt16]] = [
        [53] + (112...123).compactMap(PCKeys.macKey) + [117],
        [50, 18, 19, 20, 21, 23, 22, 26, 28, 25, 29, 27, 24, 51],
        [48, 12, 13, 14, 15, 17, 16, 32, 34, 31, 35, 33, 30, 42],
        [57, 0, 1, 2, 3, 5, 4, 38, 40, 37, 41, 39, 36],
        [56, 6, 7, 8, 9, 11, 45, 46, 43, 47, 44, 60, 126],
        [59, 55, 58, 49, 61, 54, 62, 123, 125, 124]
    ]
    static let extended: [[UInt16]] = [
        [53, 105, 107, 113, 71, 75, 67, 78],
        [114, 115, 116, 51, 89, 91, 92, 69],
        [117, 119, 121, 110, 86, 87, 88, 76],
        [48, 126, 36, 49, 83, 84, 85, 82],
        [123, 125, 124, 57, 56, 60, 65],
        [59, 55, 58, 61, 54, 62]
    ]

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
        case 51: return "⌫"
        case 57: return "Caps"
        case 71: return mac ? "Clear" : "Num"
        case 105: return mac ? "F13" : "PrtSc"
        case 107: return mac ? "F14" : "ScrLk"
        case 114: return mac ? "Help" : "Ins"
        case 116: return "PgUp"
        case 117: return "Del"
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
    @State private var extended = false
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    private var mac: Bool { remote.features?.macOS == true }
    private var target: SavedShortcut.Target { mac ? .mac : .windows }
    private var rows: [[UInt16]] { extended ? ComputerKeys.extended : ComputerKeys.standard }

    static func height(in size: CGSize) -> CGFloat {
        // Six 44 pt hit rows, the page switcher and bottom inset. On a phone
        // leave a portion of the desktop visible and scroll the key surface.
        min(316, max(88, (size.height - DirectTypingPanel.height) * 0.68))
    }

    var body: some View {
        VStack(spacing: 0) {
            header
            GeometryReader { area in
                ScrollView([.horizontal, .vertical], showsIndicators: true) {
                    let width = max(area.size.width - 16, extended ? 8 * 44 : 14 * 44)
                    VStack(spacing: 0) {
                        ForEach(rows.indices, id: \.self) { index in
                            row(rows[index], width: width)
                        }
                    }
                    .padding(.horizontal, 8).padding(.bottom, 8)
                }
                .id(extended)
            }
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

    private func row(_ positions: [UInt16], width: CGFloat) -> some View {
        // Equal-width letters, with room for Enter, Shift and the space bar.
        let extra = !extended && positions.count < 14 ? width * CGFloat(14 - positions.count) / 14 : 0
        let unit = (width - extra) / CGFloat(positions.count)
        return HStack(spacing: 0) {
            ForEach(positions, id: \.self) { position in
                let bonus: CGFloat = position == 49 ? extra :
                    ([36, 57, 56, 60].contains(position) ? extra / 2 : 0)
                key(position, width: unit + bonus)
            }
        }
    }

    private func key(_ position: UInt16, width: CGFloat) -> some View {
        let selected = keys.modifiers.contains(position)
        let legacy = remote.features?.legacyMacKeyboard == true
        let supported = !legacy || SavedShortcut(target: target, keys: [position]).available(legacyMac: true)
        let modifier = PCKeyLayout.modifiers.contains(position)
        let off = !supported || (modifier && keys.modifiers.count >= 4 && !selected)
        return Button {
            if let chord = keys.tap(position) { send(chord) }
        } label: {
            Text(verbatim: ComputerKeys.label(position, mac: mac))
                .font(.system(size: 15, weight: modifier ? .semibold : .medium))
                .lineLimit(1).minimumScaleFactor(0.65)
                .foregroundStyle(selected ? palette.onAccent : (modifier ? palette.accent : palette.ink))
                .frame(width: width - 4, height: 39)
                .background(selected ? palette.accent : palette.surface, in: RoundedRectangle(cornerRadius: 8))
                .shadow(color: .black.opacity(0.14), radius: 0, y: 1)
                .frame(width: width, height: 44).contentShape(Rectangle())
        }
        .accessibilityLabel(Text(PhysicalKeyEditor.name(position, windows: !mac)))
        .accessibilityIdentifier("computer.key.\(position)")
        .accessibilityAddTraits(selected ? .isSelected : [])
        .disabled(off).opacity(off ? 0.36 : 1)
    }

    private func send(_ positions: [UInt16]) {
        let button = SavedShortcut(target: target, keys: positions)
        remote.sendKeyboardKey(button, generation: generation)
    }
}
#endif
