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
    private(set) var selectionRevision: UInt = 0
    private(set) var modifiers: [UInt16] = [] {
        didSet {
            if modifiers != oldValue { selectionRevision &+= 1 }
        }
    }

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

/// Keep the keyboard's input route attached to its header actions, including
/// text delivered asynchronously by the system PasteButton.
@MainActor
struct ComputerKeyHeader {
    private let remote: Remote
    private let generation: UUID
    private let selection, grant: UInt
    @Binding private var keys: ComputerKeys

    init(remote: Remote, generation: UUID, keys: Binding<ComputerKeys>) {
        self.remote = remote
        self.generation = generation
        self._keys = keys
        selection = keys.wrappedValue.selectionRevision
        grant = remote.keyboardGrantRevision
    }

    private var current: Bool {
        remote.inputGeneration == generation && remote.keyboardDock == .computer &&
            remote.keyboardGrantRevision == grant && keys.selectionRevision == selection
    }

    private var canUseClipboard: Bool {
        current && keys.modifiers.isEmpty && remote.canExchangeClipboard
    }

    @discardableResult
    func paste(read: (() -> String?)? = nil) -> Bool {
        guard canUseClipboard else { return false }
        return remote.pasteLocal(generation: generation, read: read)
    }

    @discardableResult
    func showClipboard() -> Bool {
        guard canUseClipboard else { return false }
        return remote.beginActions(at: .clipboard, generation: generation) != nil
    }

    func cancel() {
        guard current else { return }
        _ = keys.takeModifiers()
    }

    func takeModifiers() -> [UInt16]? {
        guard current, !keys.modifiers.isEmpty else { return nil }
        return keys.takeModifiers()
    }
}

/// Desktop observes the session. Only copy keyboard-relevant properties here,
/// so a new video frame doesn't invalidate every key or decode custom labels.
struct DesktopComputerKeyboard: View {
    let remote: Remote
    let generation: UUID
    private let mac, regional, legacy, clipboard: Bool
    @Environment(\.colorScheme) private var scheme
    @State private var keys = ComputerKeys()
    @State private var extended: Bool
    private var options = KeyboardOptions()

    init(remote: Remote, generation: UUID, extended: Bool = false) {
        self.remote = remote
        self.generation = generation
        mac = remote.features?.macOS == true
        regional = remote.features?.regionalMacKeyboard == true
        legacy = remote.features?.legacyMacKeyboard == true
        clipboard = remote.canExchangeClipboard
        _extended = State(initialValue: extended)
    }

    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    private var target: SavedShortcut.Target { mac ? .mac : .windows }
    private var hasExtra: Bool { mac || options.windows != .full104 }
    private var onExtra: Bool { hasExtra && extended }
    private var extraTitle: String {
        if onExtra { return "主键盘" }
        if mac { return "导航与数字" }
        return options.windows == .compact72 ? "功能与数字" : "数字与菜单"
    }

    static func height(in size: CGSize, compact: Bool = false) -> CGFloat {
        // Leave a portion of the desktop visible on short phones.
        min(compact ? 272 : 316, max(88, (size.height - DirectTypingPanel.height) * 0.68))
    }

    var body: some View {
        let paint = options.finish(mac: mac).colors(scheme)
        let legends = options.legends
        VStack(spacing: 0) {
            GeometryReader { area in header(compact: area.size.width < 370) }.frame(height: 44)
            GeometryReader { area in
                let layout = ComputerKeyboardLayout(mac: mac, extended: onExtra, available: area.size.width,
                                                    windows: options.windows, region: options.region)
                ScrollView([.horizontal, .vertical], showsIndicators: true) {
                    ZStack(alignment: .topLeading) {
                        ForEach(layout.keys) { slot in
                            key(slot.id, size: slot.frame.size, colors: paint, legends: legends)
                                .position(x: slot.frame.midX, y: slot.frame.midY)
                        }
                    }
                    .frame(width: layout.width, height: layout.contentHeight, alignment: .topLeading)
                    .padding(.bottom, 8)
                }
                .modifier(HandyReveal()).id([mac, onExtra])
                .background(paint.surface)
            }
        }
        .onChange(of: mac) { _ in resetKeys() }
        .onChange(of: options.region) { _ in resetKeys() }
        .onChange(of: options.windows) { _ in resetKeys() }
        .background(palette.rail)
        .foregroundStyle(palette.ink)
        .buttonStyle(.plain)
        .measuredForLayoutCheck("computerKeys")
    }

    private func resetKeys() {
        _ = keys.takeModifiers()
        extended = false
    }

    private func header(compact: Bool) -> some View {
        let actions = ComputerKeyHeader(remote: remote, generation: generation, keys: $keys)
        return HStack(spacing: 4) {
            if hasExtra {
                Button { extended.toggle() } label: {
                    Label(extraTitle, systemImage: onExtra ? "keyboard" : "square.grid.3x3")
                        .font(.system(size: 14, weight: .medium))
                        .frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
                }
                .accessibilityIdentifier("computer.page")
                .measuredForLayoutCheck("computer.page")
            } else {
                Text("104 键").foregroundStyle(palette.muted)
            }
            Spacer(minLength: 0)
            Button {
                guard remote.setKeyboardDock(.appearance, generation: generation) else { return }
                _ = keys.takeModifiers()
            } label: {
                HStack(spacing: 5) {
                    Image(systemName: "paintpalette").font(.system(size: 17, weight: .medium))
                    Text(compact ? "配色" : "配列与配色")
                }
                .padding(.horizontal, 5)
                .frame(minWidth: 44, minHeight: 44)
                .contentShape(Rectangle())
            }
            .accessibilityLabel("配列与配色")
            .accessibilityIdentifier("computer.appearance")
            .measuredForLayoutCheck("computer.appearance")
            if !keys.modifiers.isEmpty {
                Button("取消") { actions.cancel() }.frame(minWidth: 44, minHeight: 44)
                Button("单独发送") { if let positions = actions.takeModifiers() { send(positions) } }
                    .padding(.horizontal, 6).frame(minHeight: 44)
                    .accessibilityIdentifier("computer.modifiers")
            } else if clipboard {
                if #available(iOS 16, macCatalyst 16, *), !HandyLayout.exerciseIOS15 {
                    PasteButton(payloadType: String.self) { values in
                        guard let text = values.first else { return }
                        actions.paste(read: { text })
                    }
                    .labelStyle(.iconOnly).accessibilityLabel("粘贴本机文字")
                    .accessibilityIdentifier("computer.paste").frame(width: 44, height: 44)
                    .measuredForLayoutCheck("computer.paste")
                } else {
                    Button("粘贴本机") { actions.paste() }
                        .frame(minWidth: 44, minHeight: 44).accessibilityIdentifier("computer.paste")
                        .measuredForLayoutCheck("computer.paste")
                }
                Button("剪贴板") { actions.showClipboard() }
                    .frame(minWidth: 58, minHeight: 44).accessibilityIdentifier("computer.clipboard")
                    .measuredForLayoutCheck("computer.clipboard")
            }
        }
        .font(.system(size: 14, weight: .medium)).lineLimit(1).minimumScaleFactor(0.75)
        .foregroundStyle(palette.accent).tint(palette.accent)
        .padding(.horizontal, 12).frame(height: 44)
    }

    private func key(_ position: UInt16, size: CGSize, colors: KeyColors, legends: KeyboardLegends) -> some View {
        let selected = keys.modifiers.contains(position)
        let extra = PCKeys.regionalCode(position) != nil
        let supported = extra ? mac && regional :
            (!legacy || SavedShortcut(target: target, keys: [position]).available(legacyMac: true))
        let modifier = PCKeyLayout.modifiers.contains(position)
        let off = !supported || (modifier && keys.modifiers.count >= 4 && !selected)
        let legend = mac ? legends.key(position) : KeyboardLegends.windows(position)
        let name = extra ? legend.main : PhysicalKeyEditor.name(position, windows: !mac)
        return Button {
            if extra {
                remote.sendRegionalKey(position, modifiers: keys.takeModifiers(), generation: generation)
            } else if let chord = keys.tap(position) { send(chord) }
        } label: {
            KeycapText(legend: legend, position: position, mac: mac)
        }
        .buttonStyle(KeycapPress(colors: colors, mac: mac, position: position, selected: selected,
                                 travel: options.travel))
        .frame(width: size.width, height: size.height)
        .accessibilityLabel(Text(verbatim: name))
        .accessibilityHint(!supported ? "当前被控端不支持此键" : "")
        .accessibilityIdentifier("computer.key.\(position)")
        .measuredForLayoutCheck("computerKey.\(position)")
        .accessibilityAddTraits(selected ? .isSelected : [])
        .disabled(off).opacity(off ? 0.36 : 1)
    }

    private func send(_ positions: [UInt16]) {
        let button = SavedShortcut(target: target, keys: positions)
        remote.sendKeyboardKey(button, generation: generation, keycap: true)
    }
}

/// Only the inner key moves. The hit area, scroller and desktop never change.
struct KeycapPress: ButtonStyle {
    let colors: KeyColors
    let mac: Bool
    let position: UInt16
    let selected, travel: Bool
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    private static let accents: Set<UInt16> = Set(PCKeyLayout.modifiers + [
        48, 51, 57, 110, 114, 115, 116, 117, 119, 121, 123, 124, 125, 126, 71, 75, 67, 78, 69, 76
    ])

    func makeBody(configuration: Configuration) -> some View {
        let palette = HandyPalette(scheme: scheme)
        let shape = RoundedRectangle(cornerRadius: mac ? 6 : 4, style: .continuous)
        let depth = KeyTravel.depth(mac: mac, enabled: travel, reduceMotion: reduceMotion)
        let pressed = configuration.isPressed
        let base = colors.paint(position, modifiers: Self.accents.contains(position))
        let fill = selected ? palette.accent : base.0
        let ink = selected ? palette.onAccent : base.1
        return configuration.label
            .foregroundStyle(ink)
            .padding(.horizontal, 4).padding(.vertical, 2)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(fill, in: shape)
            .overlay(shape.fill(ink.opacity(pressed ? 0.19 : 0)))
            .overlay(shape.strokeBorder(ink.opacity(0.13), lineWidth: 0.6))
            .offset(y: pressed ? depth : 0)
            .background {
                if depth > 0 {
                    shape.fill(fill).overlay(shape.fill(.black.opacity(mac ? 0.35 : 0.28)))
                        .offset(y: depth)
                }
            }
            .animation(depth > 0 ? .easeOut(duration: pressed ? 0.045 : 0.095) : nil, value: pressed)
            .padding(.horizontal, 2).padding(.top, 2).padding(.bottom, 2 + depth)
            .contentShape(Rectangle())
    }
}

struct KeycapText: View {
    let legend: KeyLegend
    let position: UInt16
    let mac: Bool

    var body: some View {
        HStack(spacing: 2) {
            VStack(spacing: 0) {
                if let upper = legend.upper {
                    Text(verbatim: upper)
                        .font(.system(size: mac && PCKeyLayout.modifiers.contains(position) ? 15 : 12, weight: .medium))
                }
                if let symbol = legend.symbol {
                    Image(systemName: symbol).renderingMode(.template)
                        .font(.system(size: 16, weight: .medium))
                        .accessibilityLabel(Text(verbatim: legend.main))
                } else {
                    Text(verbatim: legend.main).font(.system(size: fontSize, weight: mac ? .regular : .medium))
                }
            }
            if let guide = legend.guide {
                Text(verbatim: guide).font(.system(size: 11, weight: .medium))
                    .frame(maxHeight: .infinity, alignment: .bottom).padding(.bottom, 2)
            }
        }
        .lineLimit(1).minimumScaleFactor(0.62)
        .frame(maxWidth: .infinity, alignment: alignment)
        .padding(.horizontal, alignment == .center ? 0 : 3)
    }

    private var fontSize: CGFloat {
        if legend.main.count > 1 {
            if legend.main.count > 5 || (legend.upper != nil && mac) { return 11 }
            return 13
        }
        return legend.upper == nil ? 18 : 15
    }

    private var alignment: Alignment {
        if !mac && legend.upper != nil { return .leading }
        switch position {
        case 48, 57, 56: return .leading
        case 51, 36, 60: return .trailing
        default: return .center
        }
    }
}
#endif
