import SwiftUI
import OfficeDisplayCore

/// Commands on the target. The mobile Paste action first delivers the
/// explicitly selected local text and waits for the clipboard receipt.
enum RemoteEditingKey: String, CaseIterable {
    case copy, paste, escape, tab, undo, left, right, up, down
    case selectAll, cut, save, backward, delete, enter, switchApp, systemAction

    var title: String {
        switch self {
        case .copy: return "复制"
        case .paste: return "粘贴"
        case .escape: return "Esc"
        case .tab: return "Tab"
        case .undo: return "撤销"
        case .left: return "←"
        case .right: return "→"
        case .up: return "↑"
        case .down: return "↓"
        case .selectAll: return "全选"
        case .cut: return "剪切"
        case .save: return "保存"
        case .backward: return "退格"
        case .delete: return "删除"
        case .enter: return "回车"
        case .switchApp: return "切换应用"
        case .systemAction: return "系统快捷键"
        }
    }

    func shortcut(mac: Bool) -> String? {
        let modifier = mac ? "⌘" : "Ctrl+"
        switch self {
        case .copy: return modifier + "C"
        case .paste: return modifier + "V"
        case .undo: return modifier + "Z"
        case .selectAll: return modifier + "A"
        case .cut: return modifier + "X"
        case .save: return modifier + "S"
        case .switchApp: return mac ? "⌘Tab" : "Alt+Tab"
        case .systemAction: return mac ? "⌘Space" : "Win+D"
        default: return nil
        }
    }

    func codes(mac: Bool) -> [Int] {
        let modifier = mac ? 91 : 17
        switch self {
        case .copy: return [modifier, 67]
        case .paste: return [modifier, 86]
        case .escape: return [27]
        case .tab: return [9]
        case .undo: return [modifier, 90]
        case .left: return [37]
        case .right: return [39]
        case .up: return [38]
        case .down: return [40]
        case .selectAll: return [modifier, 65]
        case .cut: return [modifier, 88]
        case .save: return [modifier, 83]
        case .backward: return [8]
        case .delete: return [46]
        case .enter: return [13]
        case .switchApp: return [mac ? 91 : 18, 9]
        case .systemAction: return [91, mac ? 32 : 68]
        }
    }
}

/// Keep shortcut names and the actual wire keys together for both Apple clients.
struct RemoteShortcut: Identifiable {
    let id, title, hint: String
    let keys: [Int]

    init(_ id: String, _ title: String, _ hint: String, _ keys: [Int]) {
        self.id = id
        self.title = title
        self.hint = hint
        self.keys = keys
    }

    static func common(mac: Bool, localPaste: Bool = false) -> [Self] {
        let key = mac ? "⌘" : "Ctrl+"
        return [
            Self("copy", "远端复制", key + "C", RemoteEditingKey.copy.codes(mac: mac)),
            Self("paste", localPaste ? "粘贴本机" : "远端粘贴", localPaste ? "⌘V" : key + "V",
                 RemoteEditingKey.paste.codes(mac: mac)),
            Self("undo", "撤销", key + "Z", RemoteEditingKey.undo.codes(mac: mac)),
            Self("save", "保存", key + "S", RemoteEditingKey.save.codes(mac: mac)),
            Self("switch", mac ? "切换应用" : "切换窗口", mac ? "⌘Tab" : "Alt+Tab", RemoteEditingKey.switchApp.codes(mac: mac)),
            Self(mac ? "search" : "desktop", mac ? "系统搜索" : "显示桌面", mac ? "⌘Space" : "Win+D",
                 RemoteEditingKey.systemAction.codes(mac: mac))
        ]
    }

    static let explorer = Self("explorer", "文件资源管理器", "Win+E", [91, 69])
    static let arrows = ["←", "↑", "→", "↓"]
}

#if os(macOS)
struct RemoteShortcutItems: View {
    private let mac: Bool
    private let legacyMac: Bool
    private let send: (PCInput) -> Void
    private let play: (SavedShortcut) -> Void
    private var shelf = ShortcutShelf()

    init(remote: Remote) {
        mac = remote.features?.macOS == true
        legacyMac = remote.features?.legacyMacKeyboard == true
        // A menu can outlive the session in which it was opened.
        send = remote.routedInput
        let generation = remote.inputGeneration
        play = { [weak remote] in remote?.sendSavedShortcut($0, generation: generation) }
    }

    var body: some View {
        let buttons = shelf.items(for: mac ? .mac : .windows)
        if !buttons.isEmpty {
            Section("我的快捷按钮") {
                ForEach(buttons) { item in
                    Button(item.menuTitle) {
                        play(item)
                    }
                    .disabled(!item.available(legacyMac: legacyMac))
                }
            }
        }
        ForEach(RemoteShortcut.common(mac: mac)) { item in
            Button(item.title + "  " + item.hint) { PCKeys.chord(item.keys).forEach(send) }
        }
        if !mac {
            let item = RemoteShortcut.explorer
            Button(item.title + "  " + item.hint) { PCKeys.chord(item.keys).forEach(send) }
            Button("运行  Win+R") { PCKeys.chord([91, 82]).forEach(send) }
            Button("任务视图  Win+Tab") { PCKeys.chord([91, 9]).forEach(send) }
            Button("切换输入法  Win+空格") { PCKeys.chord([91, 32]).forEach(send) }
            Button("最小化所有窗口  Win+M") { PCKeys.chord([91, 77]).forEach(send) }
        }
        Button("回车") { PCKeys.chord([13]).forEach(send) }
        Button("退格") { PCKeys.chord([8]).forEach(send) }
        Button("Esc") { PCKeys.chord([27]).forEach(send) }
        Section("方向键") {
            ForEach(37...40, id: \.self) { code in
                Button(RemoteShortcut.arrows[code - 37]) { PCKeys.chord([code]).forEach(send) }
            }
        }
        Menu("完整键盘") {
            if legacyMac { Text("当前连接仅支持兼容键位") }
            Menu("修饰键") { keyButtons(PCKeyLayout.modifiers) }
            ForEach(ShortcutKeyPage.allCases, id: \.self) { page in
                Menu(page.rawValue) { keyButtons(page.keys) }
            }
        }
    }

    private func keyButtons(_ positions: [UInt16]) -> some View {
        ForEach(positions, id: \.self) { key in
            let item = SavedShortcut(target: mac ? .mac : .windows, keys: [key])
            Button(item.summary) { play(item) }
                .disabled(!item.available(legacyMac: legacyMac))
        }
    }
}
#elseif os(iOS)
struct MobileShortcutPanel: View {
    @ObservedObject var remote: Remote
    let generation: UUID
    @State private var keys = false
    @State private var modifiers: [UInt16] = []
    @State private var right = false
    @State private var page = ShortcutKeyPage.navigation
    private var shelf = ShortcutShelf()
    @Environment(\.sizeCategory) private var textSize
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    private var mac: Bool { remote.features?.macOS == true }

    init(remote: Remote, generation: UUID) {
        self.remote = remote
        self.generation = generation
    }

    #if HANDY_ENTRY_CHECK && targetEnvironment(macCatalyst)
    init(measuring page: ShortcutKeyPage, remote: Remote, right: Bool) {
        self.init(remote: remote, generation: remote.inputGeneration)
        _keys = State(initialValue: true)
        _page = State(initialValue: page)
        _right = State(initialValue: right)
        _modifiers = State(initialValue: right ? [62] : [])
    }
    #endif

    var body: some View {
        GeometryReader { area in
            let width = min(380, max(0, area.size.width - 16))
            let large = textSize.isAccessibilityCategory
            let favorites = shelf.items(for: mac ? .mac : .windows)
            let columns = large ? 2 : (page == .functions ? 3 : (width < 316 || page == .pad ? 4 : 5))
            let rows = (page.panelKeys.count + columns - 1) / columns
            let panelHeight = keys ? CGFloat(max(392, 216 + 48 * rows + (large ? 48 : 0))) :
                (large || !favorites.isEmpty ? 392 : (mac ? 194 : 256))
            let height = min(panelHeight, max(0, area.size.height - 16))
            VStack(spacing: 6) {
                HStack(spacing: 4) {
                    section("常用", selected: !keys) { selectKeys(false) }
                    section("按键", selected: keys) { selectKeys(true) }
                    section("组合") {
                        guard generation == remote.inputGeneration, remote.showingShortcuts else { return }
                        remote.endShortcuts(generation: generation)
                        remote.beginActions(generation: remote.inputGeneration)
                    }
                    Button { remote.endShortcuts(generation: generation) } label: {
                        Image(systemName: "chevron.up")
                            .frame(width: 44, height: 44).contentShape(Rectangle())
                    }
                    .accessibilityLabel("收起快捷键")
                    .measuredForLayoutCheck("shortcutClose")
                }
                ScrollView {
                    if keys {
                        keyGrid(columns: columns, large: large)
                    } else {
                        commonGrid(columns: large ? 1 : (width < 280 || textSize > .extraLarge ? 2 : 3),
                                   favorites: favorites, available: height - 66)
                        if !mac { explorerButton.padding(.top, 6) }
                    }
                }
                .id(keys ? page.rawValue : "")
            }
            .padding(8)
            .buttonStyle(.plain)
            .frame(width: width, height: height)
            .handyPanel(16)
            .padding(8)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topTrailing)
        }
    }

    private func section(_ title: String, selected: Bool = false, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(verbatim: title).font(.callout.weight(.semibold)).lineLimit(1).minimumScaleFactor(0.65)
                .frame(maxWidth: .infinity, minHeight: 44).contentShape(Rectangle())
        }
        .foregroundStyle(selected ? palette.onAccent : palette.accent)
        .background(selected ? palette.accent : Color.clear, in: RoundedRectangle(cornerRadius: 10))
        .accessibilityAddTraits(selected ? .isSelected : [])
    }

    private func selectKeys(_ next: Bool) {
        modifiers.removeAll()
        if !next {
            right = false
            page = .navigation
        }
        keys = next
    }

    private func favorite(_ item: SavedShortcut, compact: Bool) -> some View {
        let available = item.available(legacyMac: remote.features?.legacyMacKeyboard == true)
        return Button { remote.sendSavedShortcut(item, generation: generation) } label: {
            VStack(spacing: 2) {
                ShortcutBarLabel(item: item)
                if !compact {
                    if !available { Text("当前连接不支持").font(.caption) }
                    else if !item.name.isEmpty, let mapping = item.mappingDetail {
                        Text(verbatim: mapping).font(.caption)
                    }
                }
            }
            .lineLimit(2).minimumScaleFactor(0.8)
            .padding(.horizontal, compact ? 12 : 0)
            .frame(minWidth: compact ? 64 : 0, maxWidth: .infinity, minHeight: compact ? 44 : 54)
            .background(palette.tint, in: RoundedRectangle(cornerRadius: 10))
            .contentShape(Rectangle())
        }
        .disabled(!available)
        .accessibilityHint(available ? "发送自定义快捷键" : "当前连接不支持")
    }

    private func commonGrid(columns: Int, favorites: [SavedShortcut], available: CGFloat) -> some View {
        let rows = (favorites.count + columns - 1) / columns
        // Reserve a complete row for remote copy and paste. The compact
        // shelf scrolls independently, in the same order as the bottom bar.
        let compact = rows > 0 && CGFloat(rows * 60 + 54) > available
        return VStack(spacing: 6) {
            if compact {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(favorites) { favorite($0, compact: true) }
                    }
                }
                .frame(height: 44)
                .measuredForLayoutCheck("shortcut.shelf")
            }
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 6), count: columns), spacing: 6) {
                if !compact {
                    ForEach(favorites) { favorite($0, compact: false) }
                }
                commonActions
            }
        }
    }

    private var commonActions: some View {
        ForEach(RemoteShortcut.common(mac: mac)) { item in
            Button { remote.sendShortcut(item.keys, generation: generation) } label: {
                VStack(spacing: 2) {
                    Text(verbatim: item.title).font(.callout.weight(.semibold))
                    Text(verbatim: item.hint).font(.caption.monospaced()).foregroundStyle(palette.muted)
                }
                .lineLimit(2).minimumScaleFactor(0.8)
                .frame(maxWidth: .infinity, minHeight: 54)
                .background(palette.muted.opacity(0.12), in: RoundedRectangle(cornerRadius: 10))
                .contentShape(Rectangle())
            }
            .accessibilityLabel(Text(verbatim: item.title + " " + item.hint))
            .accessibilityIdentifier("shortcut." + item.id)
            .measuredForLayoutCheck("shortcut." + item.id)
        }
    }

    private var explorerButton: some View {
        let item = RemoteShortcut.explorer
        return Button { remote.sendShortcut(item.keys, generation: generation) } label: {
            HStack {
                Label(item.title, systemImage: "folder").font(.callout.weight(.medium))
                Spacer(minLength: 4)
                Text(verbatim: item.hint).font(.caption.monospaced()).foregroundStyle(palette.muted)
            }
            .padding(.horizontal, 12)
            .frame(minHeight: 48)
            .background(palette.muted.opacity(0.12), in: RoundedRectangle(cornerRadius: 10))
            .contentShape(Rectangle())
        }
        .accessibilityLabel(Text(verbatim: item.title + " " + item.hint))
        .accessibilityIdentifier("shortcut." + item.id)
    }

    private func keyGrid(columns: Int, large: Bool) -> some View {
        VStack(spacing: 6) {
            HStack(spacing: 6) {
                Menu {
                    ForEach(ShortcutKeyPage.allCases, id: \.self) { group in
                        Button { page = group } label: {
                            if group == page {
                                Label(groupName(group), systemImage: "checkmark")
                            } else {
                                Text(groupName(group))
                            }
                        }
                    }
                } label: {
                    Label(groupName(page), systemImage: "chevron.down")
                        .font(.callout.weight(.semibold)).lineLimit(1).minimumScaleFactor(0.65)
                        .frame(maxWidth: .infinity, minHeight: 44)
                        .background(palette.tint, in: RoundedRectangle(cornerRadius: 10))
                        .contentShape(Rectangle())
                }
                .accessibilityIdentifier("shortcut.group")
                .measuredForLayoutCheck("liveGroup")
                section("左侧", selected: !right) { right = false }
                    .measuredForLayoutCheck("liveLeft")
                section("右侧", selected: right) { right = true }
                    .accessibilityIdentifier("shortcut.right")
                    .measuredForLayoutCheck("liveRight")
            }
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 4), count: large ? 2 : 4), spacing: 4) {
                ForEach(ShortcutKeyPage.modifiers(right: right), id: \.self) { key in
                    section(modifierName(key), selected: modifiers.contains(key)) {
                        if modifiers.contains(key) { modifiers.removeAll { $0 == key } }
                        else if modifiers.count < 4 { modifiers.append(key) }
                    }
                    .disabled(modifiers.count >= 4 && !modifiers.contains(key))
                    .accessibilityLabel(Text(verbatim: PhysicalKeyEditor.name(key, windows: !mac)))
                    .accessibilityIdentifier("shortcut.modifier.\(ShortcutKeyPage.identifier(key))")
                    .accessibilityHint("只与下一次按键组合")
                    .measuredForLayoutCheck("liveKey\(key)")
                }
            }
            selection
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 4), count: columns), spacing: 4) {
                ForEach(page.panelKeys, id: \.self) { key in
                    positionButton(key)
                }
            }
        }
    }

    @ViewBuilder private var selection: some View {
        HStack(spacing: 6) {
            if modifiers.isEmpty {
                Text(remote.features?.legacyMacKeyboard == true ? "当前连接仅支持兼容键位" : "修饰键只用于下一次按键")
                    .font(.caption).foregroundStyle(palette.muted)
            } else {
                let item = SavedShortcut(target: mac ? .mac : .windows, keys: modifiers)
                Text(verbatim: item.summary).font(.caption).lineLimit(3).minimumScaleFactor(0.75)
                Spacer(minLength: 0)
                Button("清空") { modifiers.removeAll() }.frame(minWidth: 44, minHeight: 44)
                Button("发送") { play(item) }.frame(minWidth: 44, minHeight: 44)
                    .accessibilityLabel("单独发送修饰键")
            }
        }
        .frame(minHeight: 44)
    }

    private func play(_ item: SavedShortcut) {
        modifiers.removeAll()
        remote.sendSavedShortcut(item, generation: generation)
    }

    private func positionButton(_ key: UInt16) -> some View {
        let item = SavedShortcut(target: mac ? .mac : .windows, keys: modifiers + [key])
        let available = item.available(legacyMac: remote.features?.legacyMacKeyboard == true)
        return Button { play(item) } label: {
            Text(verbatim: keyName(key)).font(.callout).lineLimit(1).minimumScaleFactor(0.65)
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(palette.muted.opacity(0.12), in: RoundedRectangle(cornerRadius: 8))
                .contentShape(Rectangle())
        }
        .disabled(!available)
        .accessibilityLabel(Text(verbatim: item.summary))
        .accessibilityIdentifier("shortcut.key.\(ShortcutKeyPage.identifier(key))")
        .accessibilityHint(available ? "发送按键" : "当前连接不支持")
        .measuredForLayoutCheck("liveKey\(key)")
    }

    private func groupName(_ group: ShortcutKeyPage) -> String {
        group == .navigation ? "导航" : group.rawValue
    }

    private func modifierName(_ key: UInt16) -> String {
        switch key {
        case 59, 62: return "Ctrl"
        case 58, 61: return mac ? "⌥" : "Alt"
        case 56, 60: return "Shift"
        default: return mac ? "⌘" : "Win"
        }
    }

    private func keyName(_ key: UInt16) -> String {
        switch key {
        case 36, 76: return "回车"
        case 117: return "删除"
        case 116: return "PgUp"
        case 121: return "PgDn"
        case 57: return "Caps"
        case 105 where !mac: return "PrtSc"
        case 107 where !mac: return "ScrLk"
        default: return PhysicalKeyEditor.name(key, windows: !mac)
            .replacingOccurrences(of: "数字键盘 ", with: "")
        }
    }
}
#endif
