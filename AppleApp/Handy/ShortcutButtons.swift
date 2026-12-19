import OfficeDisplayCore
import SwiftUI

/// A local button stores the positions on the destination keyboard. The
/// physical keyboard's remappings and the older text recipes are independent.
struct SavedShortcut: Codable, Equatable, Identifiable {
    typealias Target = PhysicalKeyEditor.Destination
    var id = UUID()
    var target: Target
    var name = ""
    var keys: [UInt16] = []

    var summary: String {
        keys.map { PhysicalKeyEditor.name($0, windows: target == .windows) }.joined(separator: " + ")
    }
    var title: String { name.isEmpty ? summary : name }
    var valid: Bool {
        (1...5).contains(keys.count) && Set(keys).count == keys.count &&
            keys.allSatisfy(PCKeyLayout.supports) && keys.dropLast().allSatisfy(PCKeyLayout.modifiers.contains) &&
            name.utf16.count <= 40 && name == name.trimmingCharacters(in: .whitespacesAndNewlines) &&
            name.rangeOfCharacter(from: .controlCharacters) == nil
    }

    /// A new ordinary key replaces the old one. Modifiers always precede it,
    /// even when the user picked the ordinary key first.
    mutating func toggle(_ key: UInt16) {
        guard PCKeyLayout.supports(key) else { return }
        if let index = keys.firstIndex(of: key) {
            keys.remove(at: index)
        } else if PCKeyLayout.modifiers.contains(key) {
            guard keys.count < 5 else { return }
            keys.insert(key, at: keys.prefix(while: PCKeyLayout.modifiers.contains).count)
        } else {
            keys.removeAll { !PCKeyLayout.modifiers.contains($0) }
            if keys.count < 5 { keys.append(key) }
        }
    }

    func available(legacyMac: Bool) -> Bool {
        !legacyMac || keys.allSatisfy { key in
            if key == 55 || key == 54 { return true }
            guard let code = PCKeys.scanCode(key) else { return false }
            return PCKeys.legacyMacSupports(code)
        }
    }

    func events(mac: Bool) -> [PCInput]? {
        guard valid, mac == (target == .mac) else { return nil }
        var keyboard = PCKeyboard()
        var sequence = keys.flatMap { keyboard.change($0, down: true) }
        guard sequence.count == keys.count else { return nil }
        sequence += keyboard.release()
        return sequence
    }

    enum Failure: LocalizedError {
        case changed, duplicate, invalid, full
        var errorDescription: String? {
            switch self {
            case .changed: return "收藏已发生变化，请重新打开后编辑"
            case .duplicate: return "已有同名按钮，请换个名称"
            case .invalid: return "请选择按键，名称请控制在 40 个字以内"
            case .full: return "每种键盘最多保存 48 个按钮"
            }
        }
    }

    static func decode(_ data: Data) throws -> [Self] {
        guard !data.isEmpty else { return [] }
        guard data.count <= 65_536, let items = try? JSONDecoder().decode([Self].self, from: data),
              items.count <= 96, Set(items.map(\.id)).count == items.count,
              items.allSatisfy(\.valid) else { throw Failure.changed }
        return items
    }

    static func updating(_ data: Data, original: Self?, with value: Self?) throws -> Data {
        var items = try decode(data)
        var index = items.endIndex
        if let original {
            guard let match = items.firstIndex(of: original) else { throw Failure.changed }
            index = match
            items.remove(at: index)
        }
        if var value {
            value.name = value.name.trimmingCharacters(in: .whitespacesAndNewlines)
            guard value.valid else { throw Failure.invalid }
            guard !items.contains(where: { $0.id == value.id }) else { throw Failure.changed }
            let same = items.filter { $0.target == value.target }
            guard same.count < 48 else { throw Failure.full }
            guard !same.contains(where: { $0.title == value.title }) else { throw Failure.duplicate }
            items.insert(value, at: index)
        }
        return try JSONEncoder().encode(items)
    }
}

struct ShortcutShelf: DynamicProperty {
    @AppStorage("handy.shortcutButtons.v1") var data = Data()
    func items(for target: SavedShortcut.Target) -> [SavedShortcut] {
        ((try? SavedShortcut.decode(data)) ?? []).filter { $0.target == target }
    }
}

/// The editor, desktop menu and mobile panel use the same destination positions.
enum ShortcutKeyPage: String, CaseIterable {
    case navigation = "常用", letters = "字母", numbers = "数字", pad = "小键盘", functions = "功能"

    // Keep the first row of the live panel and its existing accessibility
    // identifiers stable. These aliases are never used as input events.
    private static let quick: [Int] = [27, 9, 13, 8, 46, 37, 38, 40, 39, 32]
    private static let aliases = Dictionary(uniqueKeysWithValues:
        (quick + Array(112...123) + [17, 18, 16, 91, 92]).compactMap { code in
            PCKeys.macKey(code).map { ($0, code) }
        })

    static func identifier(_ position: UInt16) -> Int {
        aliases[position] ?? PCKeys.scanCode(position) ?? Int(position)
    }

    static func modifiers(right: Bool) -> [UInt16] {
        right ? [62, 61, 60, 54] : [59, 58, 56, 55]
    }

    var panelKeys: [UInt16] {
        guard self == .navigation else { return keys }
        let first = Self.quick.compactMap(PCKeys.macKey)
        return first + keys.filter { !first.contains($0) }
    }

    var keys: [UInt16] {
        switch self {
        case .navigation: return [123, 126, 125, 124, 49, 48, 36, 53, 51, 117, 115, 119, 116, 121, 114, 110, 57]
        case .pad: return PCKeys.keypad
        case .letters: return (65...90).compactMap(PCKeys.macKey)
        case .numbers: return (48...57).compactMap(PCKeys.macKey) + [50, 27, 24, 33, 30, 42, 41, 39, 43, 47, 44]
        case .functions: return (112...123).compactMap(PCKeys.macKey) + [105, 107, 113]
        }
    }
}

/// There is deliberately no session or input callback in the editor.
struct ShortcutButtonEditor: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    private var shelf = ShortcutShelf()
    @State private var draft: SavedShortcut

    init(target: SavedShortcut.Target = .windows) {
        _draft = State(initialValue: SavedShortcut(target: target))
    }
    @State private var original: SavedShortcut?
    @State private var page = ShortcutKeyPage.navigation
    @State private var right = false
    @State private var notice = ""
    @State private var deleting = false
    private static let rightKeys: Set<UInt16> = [62, 60, 61, 54]

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Button("取消") { dismiss() }.frame(minHeight: 44)
                Spacer()
                Text("快捷键设置").font(.headline)
                Spacer()
                Button("保存") { save() }
                    .accessibilityIdentifier("chord.save")
                    .disabled(draft.keys.isEmpty).frame(minHeight: 44)
            }
            .padding(.horizontal, 16)
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Picker("目标键盘", selection: Binding(get: { draft.target }, set: { reset($0) })) {
                        ForEach(SavedShortcut.Target.allCases) { Text($0.rawValue).tag($0) }
                    }
                    .labelsHidden().pickerStyle(.segmented)
                    favorites
                    TextField("按钮名称，留空使用按键名", text: $draft.name)
                        .textFieldStyle(.roundedBorder).accessibilityIdentifier("chord.name")
                    HStack {
                        Text(draft.keys.isEmpty ? "点选下方按键" : draft.summary)
                            .font(.body.weight(.semibold)).foregroundStyle(palette.ink)
                            .accessibilityIdentifier("chord.keys")
                        Spacer(minLength: 4)
                        Button("清空") { draft.keys.removeAll() }.disabled(draft.keys.isEmpty)
                            .frame(minHeight: 44)
                    }
                    HStack {
                        Text("修饰键").font(.subheadline.weight(.semibold))
                        Spacer()
                        Button(right ? "切换到左侧" : "切换到右侧") { right.toggle() }
                            .frame(minHeight: 44).accessibilityIdentifier("chord.side")
                    }
                    grid(PCKeyLayout.modifiers.filter { Self.rightKeys.contains($0) == right }, fourAcross: true)
                    Picker("按键分组", selection: $page) {
                        ForEach(ShortcutKeyPage.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                    }
                    .labelsHidden().pickerStyle(.segmented)
                    if page == .navigation {
                        VStack(spacing: 6) {
                            grid(Array(page.keys.prefix(4)), fourAcross: true)
                            grid(Array(page.keys.dropFirst(4)))
                        }
                    } else {
                        grid(page.keys)
                    }
                    Text("最多五个键，普通键选一个。再点一次取消。编辑和保存只在本机进行。")
                        .font(.caption).foregroundStyle(palette.muted)
                    if original != nil {
                        Button("删除按钮", role: .destructive) { deleting = true }.frame(minHeight: 44)
                    }
                }
                .padding(16)
            }
            if !notice.isEmpty { Text(notice).font(.callout).foregroundStyle(palette.warning).padding(12) }
        }
        .background(palette.canvas).tint(palette.accent)
        .confirmationDialog("删除这个快捷按钮？", isPresented: $deleting) {
            Button("删除", role: .destructive) { save(deleting: true) }
        }
        #if os(macOS)
        .frame(width: 532, height: 590)
        #endif
    }

    private var favorites: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack {
                Button { reset(draft.target) } label: { Label("新建", systemImage: "plus").frame(minHeight: 44) }
                ForEach(shelf.items(for: draft.target)) { item in
                    Button {
                        original = item
                        draft = item
                        right = item.keys.contains(where: Self.rightKeys.contains)
                        page = ShortcutKeyPage.allCases.first { $0.keys.contains(where: item.keys.contains) } ?? .navigation
                        notice = ""
                    } label: {
                        Text(verbatim: item.title).lineLimit(1)
                            .padding(.horizontal, 12).frame(minHeight: 44)
                            .background(original?.id == item.id ? palette.tint : palette.surface,
                                        in: RoundedRectangle(cornerRadius: 9))
                    }
                    .foregroundStyle(original?.id == item.id ? palette.accent : palette.ink)
                    .buttonStyle(.plain)
                }
            }
        }
    }

    private func grid(_ keys: [UInt16], fourAcross: Bool = false) -> some View {
        let columns = (fourAcross || page == .pad) ? Array(repeating: GridItem(.flexible(minimum: 44), spacing: 6), count: 4)
                                : [GridItem(.adaptive(minimum: page == .navigation || page == .functions ? 92 : 44), spacing: 6)]
        return LazyVGrid(columns: columns, spacing: 6) {
            ForEach(keys, id: \.self) { key in
                let selected = draft.keys.contains(key)
                let name = PhysicalKeyEditor.name(key, windows: draft.target == .windows)
                let compact = page == .pad ? name.replacingOccurrences(of: "数字键盘 ", with: "") : name
                let label = compact.replacingOccurrences(of: "⌘ Command", with: "⌘ Cmd")
                    .replacingOccurrences(of: "⌥ Option", with: "⌥ Opt")
                    .replacingOccurrences(of: "数字键盘 Enter", with: "小键盘 ↵")
                Button {
                    draft.toggle(key)
                    notice = ""
                } label: {
                    Text(verbatim: label)
                        .font(.callout.weight(.medium)).lineLimit(1).minimumScaleFactor(0.72)
                        .padding(.horizontal, 2)
                        .frame(maxWidth: .infinity, minHeight: 44)
                        .foregroundStyle(selected ? palette.onAccent : palette.ink)
                        .background(selected ? palette.accent : palette.surface, in: RoundedRectangle(cornerRadius: 8))
                        .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(palette.border))
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .disabled(!selected && draft.keys.count == 5 &&
                    (PCKeyLayout.modifiers.contains(key) || draft.keys.allSatisfy(PCKeyLayout.modifiers.contains)))
                .accessibilityAddTraits(selected ? .isSelected : [])
                .accessibilityLabel(Text(verbatim: name))
                .accessibilityIdentifier("chord.key.\(key)")
                .measuredForLayoutCheck("chord.\(key)")
            }
        }
    }

    private func reset(_ target: SavedShortcut.Target) {
        original = nil
        draft = SavedShortcut(target: target)
        right = false
        page = .navigation
        notice = ""
    }

    private func save(deleting: Bool = false) {
        do {
            shelf.data = try SavedShortcut.updating(shelf.data, original: original, with: deleting ? nil : draft)
            dismiss()
        } catch { notice = error.localizedDescription }
    }
}
