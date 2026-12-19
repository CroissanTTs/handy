import SwiftUI
import OfficeDisplayCore

/// Same order as the Android input dock. Copy and paste are shortcuts
/// *on the target*, never an implicit local clipboard transfer.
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

    static func common(mac: Bool) -> [Self] {
        let key = mac ? "⌘" : "Ctrl+"
        return [
            Self("copy", "远端复制", key + "C", RemoteEditingKey.copy.codes(mac: mac)),
            Self("paste", "远端粘贴", key + "V", RemoteEditingKey.paste.codes(mac: mac)),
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
    private let send: (PCInput) -> Void
    private let play: (SavedShortcut) -> Void
    private var shelf = ShortcutShelf()

    init(remote: Remote) {
        mac = remote.features?.macOS == true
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
                    Button(item.name.isEmpty ? item.summary : item.title + "  " + item.summary) {
                        play(item)
                    }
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
    }
}
#elseif os(iOS)
struct MobileShortcutPanel: View {
    @ObservedObject var remote: Remote
    let generation: UUID
    @State private var keys = false
    @State private var modifiers: Set<Int> = []
    private var shelf = ShortcutShelf()
    @Environment(\.sizeCategory) private var textSize
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    private var mac: Bool { remote.features?.macOS == true }
    private let modifierOrder = [17, 18, 16, 91]

    init(remote: Remote, generation: UUID) {
        self.remote = remote
        self.generation = generation
    }

    var body: some View {
        GeometryReader { area in
            let width = min(380, max(0, area.size.width - 16))
            let large = textSize.isAccessibilityCategory
            let favorites = shelf.items(for: mac ? .mac : .windows)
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
                        keyGrid(width: width, large: large)
                    } else {
                        commonGrid(columns: large ? 1 : (width < 280 || textSize > .extraLarge ? 2 : 3),
                                   favorites: favorites)
                        if !mac { explorerButton.padding(.top, 6) }
                    }
                }
                .id(keys)
            }
            .padding(8)
            .buttonStyle(.plain)
            .frame(width: width, height: min(large || keys || !favorites.isEmpty ? 392 : (mac ? 194 : 256),
                                             max(0, area.size.height - 16)))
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
        keys = next
    }

    private func commonGrid(columns: Int, favorites: [SavedShortcut]) -> some View {
        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 6), count: columns), spacing: 6) {
            ForEach(favorites) { item in
                Button { remote.sendSavedShortcut(item, generation: generation) } label: {
                    VStack(spacing: 2) {
                        Text(verbatim: item.title).font(.callout.weight(.semibold))
                        if !item.name.isEmpty { Text(verbatim: item.summary).font(.caption) }
                    }
                    .lineLimit(2).minimumScaleFactor(0.8)
                    .frame(maxWidth: .infinity, minHeight: 54)
                    .background(palette.tint, in: RoundedRectangle(cornerRadius: 10))
                    .contentShape(Rectangle())
                }
                .accessibilityHint("发送自定义快捷键")
            }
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

    private func keyGrid(width: CGFloat, large: Bool) -> some View {
        VStack(spacing: 6) {
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 4), count: large ? 2 : 4), spacing: 4) {
                ForEach(modifierOrder, id: \.self) { code in
                    section(modifierName(code), selected: modifiers.contains(code)) {
                        if !modifiers.insert(code).inserted { modifiers.remove(code) }
                    }
                    .accessibilityIdentifier("shortcut.modifier.\(code)")
                    .accessibilityHint("只与下一次按键组合")
                }
            }
            Text("修饰键只用于下一次按键").font(.caption).foregroundStyle(palette.muted)
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 4),
                                     count: large ? 2 : (width < 316 ? 4 : 5)), spacing: 4) {
                ForEach([27, 9, 13, 8, 46, 37, 38, 40, 39, 32] + Array(112...123), id: \.self) { code in
                    Button {
                        let chord = modifierOrder.filter { modifiers.contains($0) } + [code]
                        modifiers.removeAll()
                        remote.sendShortcut(chord, generation: generation)
                    } label: {
                        Text(verbatim: keyName(code)).font(.callout).lineLimit(1).minimumScaleFactor(0.7)
                            .frame(maxWidth: .infinity, minHeight: 44)
                            .background(palette.muted.opacity(0.12), in: RoundedRectangle(cornerRadius: 8))
                            .contentShape(Rectangle())
                    }
                    .accessibilityIdentifier("shortcut.key.\(code)")
                }
            }
        }
    }

    private func modifierName(_ code: Int) -> String {
        switch code {
        case 17: return "Ctrl"
        case 18: return mac ? "⌥" : "Alt"
        case 16: return "Shift"
        default: return mac ? "⌘" : "Win"
        }
    }

    private func keyName(_ code: Int) -> String {
        switch code {
        case 27: return "Esc"
        case 9: return "Tab"
        case 13: return "回车"
        case 8: return "退格"
        case 46: return "删除"
        case 32: return "空格"
        case 37...40: return RemoteShortcut.arrows[code - 37]
        default: return "F\(code - 111)"
        }
    }
}
#endif
