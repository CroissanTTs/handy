#if os(iOS)
import OfficeDisplayCore
import SwiftUI
import UIKit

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
    private let active: Bool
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
        active = remote.computerKeyRoute == generation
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
            GeometryReader { area in header(compact: area.size.width < 370) }
                .frame(height: 44).id(generation)
                .allowsHitTesting(active).accessibilityHidden(!active)
            GeometryReader { area in
                let layout = ComputerKeyboardLayout(mac: mac, extended: onExtra, available: area.size.width,
                                                    windows: options.windows, region: options.region)
                KeyboardSurface(layout: layout, mac: mac, regional: regional, legacy: legacy, legends: legends,
                                finish: options.finish(mac: mac), travel: options.travel,
                                modifiers: keys.modifiers, route: active ? generation : nil, activate: tap)
                    .frame(width: area.size.width, height: area.size.height)
                    .modifier(HandyReveal()).id([mac, onExtra])
                    .background(paint.surface)
            }
        }
        .onChange(of: mac) { _ in resetKeys() }
        .onChange(of: generation) { _ in _ = keys.takeModifiers() }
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

    private func tap(_ position: UInt16) {
        guard active, remote.computerKeyRoute == generation else { return }
        if PCKeys.regionalCode(position) != nil {
            remote.sendRegionalKey(position, modifiers: keys.takeModifiers(), generation: generation)
        } else if let chord = keys.tap(position) { send(chord) }
    }

    private func send(_ positions: [UInt16]) {
        let button = SavedShortcut(target: target, keys: positions)
        remote.sendKeyboardKey(button, generation: generation, keycap: true)
    }
}

/// The keyboard is one SwiftUI node. A stable native button at each physical
/// position keeps its hit target and accessibility while video is playing.
struct KeyboardSurface: UIViewRepresentable {
    let layout: ComputerKeyboardLayout
    let mac: Bool
    var regional = true
    var legacy = false
    let legends: KeyboardLegends
    let finish: KeyboardFinish
    let travel: Bool
    let modifiers: [UInt16]
    var route: UUID?
    var preview = false
    let activate: (UInt16) -> Void

    func makeUIView(context: Context) -> Scroller {
        let view = Scroller()
        view.contentInsetAdjustmentBehavior = .never
        view.delaysContentTouches = false
        view.canCancelContentTouches = true
        view.isScrollEnabled = !preview
        return view
    }

    func updateUIView(_ view: Scroller, context: Context) {
        let style = KeyStyle(mac: mac, regional: regional, legacy: legacy, legends: legends,
                             finish: finish, scheme: context.environment.colorScheme,
                             depth: KeyTravel.depth(mac: mac, enabled: travel,
                                                    reduceMotion: context.environment.accessibilityReduceMotion))
        view.update(self, style: style)
    }

    static func dismantleUIView(_ view: Scroller, coordinator: ()) { view.reset() }

    final class Scroller: UIScrollView {
        private var previous: KeyStyle?
        private var route: UUID?
        private var keys = [KeyButton]()
        private var onKey: ((UInt16) -> Void)?

        // A swipe that begins over a key must still scroll the keyboard.
        override func touchesShouldCancel(in view: UIView) -> Bool {
            view is KeyButton || super.touchesShouldCancel(in: view)
        }

        fileprivate func reset() {
            onKey = nil
            route = nil
            for key in keys {
                key.cancelTracking(with: nil)
                key.removeTarget(self, action: #selector(tapped), for: .primaryActionTriggered)
                key.removeFromSuperview()
            }
            keys.removeAll()
            previous = nil
        }

        fileprivate func update(_ grid: KeyboardSurface, style: KeyStyle) {
            let slots = grid.layout.keys
            if style != previous || !keys.elementsEqual(slots, by: { $0.code == $1.id }) {
                reset()
                previous = style
                let colors = style.finish.colors(style.scheme)
                let palette = HandyPalette(scheme: style.scheme)
                let selection = (UIColor(palette.accent), UIColor(palette.onAccent))
                for slot in slots {
                    let key = KeyButton(slot.id, style: style, colors: colors, selection: selection,
                                        preview: grid.preview)
                    key.addTarget(self, action: #selector(tapped), for: .primaryActionTriggered)
                    keys.append(key)
                    addSubview(key)
                }
            }
            if grid.route != route {
                for key in keys where key.isTracking || key.isHighlighted {
                    key.cancelTracking(with: nil)
                    key.isHighlighted = false
                }
                route = grid.route
            }
            let enabled = grid.preview || route != nil
            isUserInteractionEnabled = enabled
            accessibilityElementsHidden = !enabled
            onKey = enabled ? grid.activate : nil
            let size = CGSize(width: grid.layout.width, height: grid.layout.contentHeight + (grid.preview ? 0 : 8))
            if contentSize != size { contentSize = size }
            for (key, slot) in zip(keys, slots) {
                if key.frame != slot.frame { key.frame = slot.frame }
                let selected = grid.modifiers.contains(slot.id)
                let allowed = key.supported && (selected || grid.modifiers.count < 4 ||
                                                !PCKeyLayout.modifiers.contains(slot.id))
                if key.isSelected != selected { key.isSelected = selected }
                if key.isEnabled != allowed {
                    key.isEnabled = allowed
                    key.alpha = allowed ? 1 : 0.36
                }
            }
        }

        @objc private func tapped(_ sender: KeyButton) {
            guard sender.isEnabled, sender.superview === self else { return }
            onKey?(sender.code)
        }
    }
}

private struct KeyStyle: Equatable {
    let mac, regional, legacy: Bool
    let legends: KeyboardLegends
    let finish: KeyboardFinish
    let scheme: ColorScheme
    let depth: CGFloat

    func supports(_ code: UInt16) -> Bool {
        if PCKeys.regionalCode(code) != nil { return mac && regional }
        return !legacy || SavedShortcut(target: mac ? .mac : .windows, keys: [code]).available(legacyMac: true)
    }
}

private final class KeyButton: UIButton {
    private static let accents: Set<UInt16> = Set(PCKeyLayout.modifiers + [
        48, 51, 57, 110, 114, 115, 116, 117, 119, 121, 123, 124, 125, 126, 71, 75, 67, 78, 69, 76
    ])
    let code: UInt16
    let supported: Bool
    private let face = UIView()
    private var highlight: UIView?
    private lazy var foot = CALayer()
    private lazy var shade = CALayer()
    private let depth: CGFloat
    private let normal, selection: (UIColor, UIColor)
    private var main, top, guide: UILabel?
    private var symbol: UIImageView?
    private let alignment: Alignment

    init(_ code: UInt16, style: KeyStyle, colors: KeyColors,
         selection: (UIColor, UIColor), preview: Bool) {
        self.code = code
        supported = style.supports(code)
        depth = style.depth
        let mac = style.mac
        let legend = mac ? style.legends.key(code) : KeyboardLegends.windows(code)
        let type = KeyTypography(legend: legend, position: code, mac: mac)
        alignment = type.alignment
        let paint = colors.paint(code, modifiers: Self.accents.contains(code))
        normal = (UIColor(paint.0), UIColor(paint.1))
        self.selection = selection
        super.init(frame: .zero)
        isAccessibilityElement = true
        accessibilityTraits = .button
        accessibilityLabel = PCKeys.regionalCode(code) == nil ? PhysicalKeyEditor.name(code, windows: !mac) : legend.main
        accessibilityIdentifier = (preview ? "keyboard.sample." : "computer.key.") + String(code)
        accessibilityHint = supported ? nil : "当前被控端不支持此键"
        let radius: CGFloat = mac ? 6 : 4
        if depth > 0 {
            foot.cornerRadius = radius
            foot.cornerCurve = .continuous
            shade.cornerRadius = radius
            shade.cornerCurve = .continuous
            shade.backgroundColor = UIColor.black.withAlphaComponent(mac ? 0.35 : 0.28).cgColor
            foot.addSublayer(shade)
            layer.addSublayer(foot)
        }
        face.isUserInteractionEnabled = false
        face.layer.cornerRadius = radius
        face.layer.cornerCurve = .continuous
        face.layer.borderWidth = 0.6
        addSubview(face)

        func label(_ item: UILabel, _ text: String, _ size: CGFloat, _ weight: UIFont.Weight) {
            item.font = .systemFont(ofSize: size, weight: weight)
            item.textAlignment = .center
            item.text = text
            item.adjustsFontSizeToFitWidth = true
            item.minimumScaleFactor = 0.62
            face.addSubview(item)
        }
        if let name = legend.symbol {
            let image = UIImageView(image: UIImage(systemName: name, withConfiguration:
                UIImage.SymbolConfiguration(pointSize: 16, weight: .medium)))
            image.contentMode = .scaleAspectFit
            face.addSubview(image)
            symbol = image
        } else {
            let item = UILabel()
            label(item, legend.main, type.fontSize, mac ? .regular : .medium)
            main = item
        }
        if let upper = legend.upper {
            let item = UILabel()
            label(item, upper, mac && PCKeyLayout.modifiers.contains(code) ? 15 : 12, .medium)
            top = item
        }
        if let hint = legend.guide {
            let item = UILabel()
            label(item, hint, 11, .medium)
            guide = item
        }
        applyPalette()
    }

    required init?(coder: NSCoder) { nil }

    override func layoutSubviews() {
        super.layoutSubviews()
        let rect = CGRect(x: 2, y: 2, width: bounds.width - 4, height: bounds.height - 4 - depth)
        face.bounds = CGRect(origin: .zero, size: rect.size)
        face.center = CGPoint(x: rect.midX, y: rect.midY)
        if depth > 0 {
            foot.frame = rect.offsetBy(dx: 0, dy: depth)
            shade.frame = foot.bounds
        }
        highlight?.frame = face.bounds
        let box = face.bounds.insetBy(dx: alignment == .center ? 4 : 7, dy: 2)
        let hint = guide?.intrinsicContentSize ?? .zero
        let upper = top?.intrinsicContentSize ?? .zero
        let lower = symbol?.intrinsicContentSize ?? main?.intrinsicContentSize ?? .zero
        let reserve = guide == nil ? 0 : hint.width + 2
        let width = min(max(upper.width, lower.width).rounded(.up), max(0, box.width - reserve))
        let x = alignment == .leading ? box.minX : alignment == .trailing ? box.maxX - width - reserve :
            box.midX - (width + reserve) / 2
        let y = box.midY - (upper.height + lower.height) / 2
        top?.frame = CGRect(x: x, y: y, width: width, height: upper.height)
        let line = CGRect(x: x, y: y + upper.height, width: width, height: lower.height)
        if let symbol { symbol.frame = line } else { main?.frame = line }
        guide?.frame = CGRect(x: x + width + 2, y: box.maxY - hint.height - 2, width: hint.width, height: hint.height)
    }

    override var isSelected: Bool {
        didSet {
            if isSelected { accessibilityTraits.insert(.selected) }
            else { accessibilityTraits.remove(.selected) }
            applyPalette()
        }
    }

    override var isEnabled: Bool {
        didSet {
            if isEnabled { accessibilityTraits.remove(.notEnabled) }
            else { accessibilityTraits.insert(.notEnabled) }
        }
    }

    override var isHighlighted: Bool {
        didSet {
            guard isHighlighted != oldValue else { return }
            // A keyboard has up to 104 positions. Only allocate feedback for
            // the keys actually used, before starting the first animation.
            if isHighlighted, highlight == nil {
                let overlay = UIView(frame: face.bounds)
                overlay.isUserInteractionEnabled = false
                overlay.layer.cornerCurve = face.layer.cornerCurve
                overlay.layer.cornerRadius = face.layer.cornerRadius
                overlay.backgroundColor = (isSelected ? selection : normal).1.withAlphaComponent(0.19)
                overlay.alpha = 0
                face.addSubview(overlay)
                highlight = overlay
            }
            guard depth > 0 else { applyPress(); return }
            UIView.animate(withDuration: isHighlighted ? 0.045 : 0.095, delay: 0,
                           options: [.curveEaseOut, .beginFromCurrentState, .allowUserInteraction]) {
                self.applyPress()
            }
        }
    }

    private func applyPress() {
        highlight?.alpha = isHighlighted ? 1 : 0
        face.transform = CGAffineTransform(translationX: 0, y: isHighlighted ? depth : 0)
    }

    private func applyPalette() {
        let (fill, ink) = isSelected ? selection : normal
        face.layer.borderColor = ink.withAlphaComponent(0.13).cgColor
        highlight?.backgroundColor = ink.withAlphaComponent(0.19)
        face.backgroundColor = fill
        if depth > 0 { foot.backgroundColor = fill.cgColor }
        main?.textColor = ink
        top?.textColor = ink
        guide?.textColor = ink
        symbol?.tintColor = ink
    }
}

private struct KeyTypography {
    let legend: KeyLegend
    let position: UInt16
    let mac: Bool

    var fontSize: CGFloat {
        if legend.main.count > 1 {
            if legend.main.count > 5 || (legend.upper != nil && mac) { return 11 }
            return 13
        }
        return legend.upper == nil ? 18 : 15
    }

    var alignment: Alignment {
        if !mac && legend.upper != nil { return .leading }
        switch position {
        case 48, 57, 56: return .leading
        case 51, 36, 60: return .trailing
        default: return .center
        }
    }
}
#endif
