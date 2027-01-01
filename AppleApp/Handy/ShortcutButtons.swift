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
    var icon: ShortcutIcon?

    /// Missing storage means a first visit. A saved empty array is a
    /// deliberate choice and must stay empty, including after a relaunch.
    static func editorItems(_ data: Data) throws -> [Self] {
        #if os(iOS)
        if data.isEmpty { return presets }
        #endif
        return try decode(data)
    }

    #if os(iOS)
    static let presets: [Self] = Target.allCases.flatMap { target -> [Self] in
        let mac = target == .mac
        let edit: UInt16 = mac ? 55 : 59
        return [
            Self(target: target, name: mac ? "Spotlight" : "系统搜索", keys: mac ? [55, 49] : [55, 1], icon: .search),
            Self(target: target, keys: [59, 32]),
            Self(target: target, name: "复制", keys: [edit, 8], icon: .copy),
            Self(target: target, name: "粘贴", keys: [edit, 9], icon: .paste),
            Self(target: target, keys: [48]),
            Self(target: target, keys: [36])
        ]
    }

    var buttonIcon: ShortcutIcon? {
        if let icon { return icon == .text ? nil : icon }
        guard name.isEmpty, let key = keys.last else { return nil }
        return ShortcutIcon.keycap(key)
    }

    /// In a chord an outline can replace only its own key, never the
    /// modifier names. The full accessible title is independent of this.
    var keycapPrefix: String? {
        guard name.isEmpty, let key = keys.last, let keycap = ShortcutIcon.keycap(key),
              buttonIcon == keycap else { return nil }
        return keys.dropLast().map { automaticKeyName($0) + "+" }.joined()
    }
    #endif

    var summary: String {
        keys.map { PhysicalKeyEditor.name($0, windows: target == .windows) }.joined(separator: " + ")
    }
    /// Keep an automatic name out of storage. Changing a key then updates
    /// every presentation, including shortcuts created by older versions.
    var automaticTitle: String {
        keys.map(automaticKeyName).joined(separator: "+")
    }
    private func automaticKeyName(_ key: UInt16) -> String {
        let mac = target == .mac
        switch key {
        case 59: return "Ctrl"
        case 62: return "右Ctrl"
        case 56: return "Shift"
        case 60: return "右Shift"
        case 55: return mac ? "⌘" : "Win"
        case 54: return mac ? "右⌘" : "右Win"
        case 58: return mac ? "⌥" : "Alt"
        case 61: return mac ? "右⌥" : "右Alt"
        default: return PhysicalKeyEditor.name(key, windows: !mac)
        }
    }
    var title: String { name.isEmpty ? automaticTitle : name }
    var mappingDetail: String? {
        let mapping = summary
        return mapping == title ? nil : mapping
    }
    var menuTitle: String {
        guard !name.isEmpty, let mappingDetail else { return title }
        return title + "  " + mappingDetail
    }
    /// Only the destination's plain Paste command has local clipboard
    /// semantics. Keep Shift+V recipes and the other platform's keys literal.
    var isPaste: Bool {
        guard keys.count == 2, keys[1] == 9 else { return false }
        return target == .mac ? keys[0] == 55 || keys[0] == 54 : keys[0] == 59 || keys[0] == 62
    }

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
        try JSONEncoder().encode(updating(decode(data), original: original, with: value))
    }

    static func updating(_ values: [Self], original: Self?, with value: Self?) throws -> [Self] {
        var items = values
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
        return items
    }
}

struct ShortcutShelf: DynamicProperty {
    @AppStorage("handy.shortcutButtons.v1") var data = Data()
    func items(for target: SavedShortcut.Target) -> [SavedShortcut] {
        ((try? SavedShortcut.editorItems(data)) ?? []).filter { $0.target == target }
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

/// One editor owns a snapshot of both keyboard groups. A row edit only
/// changes this copy. Compare against storage again at the outer Save so an
/// editor in a second window cannot silently discard the first one's work.
struct ShortcutEdits {
    private let original: Data
    private(set) var items: [SavedShortcut]
    private let initial: [SavedShortcut]
    var hasChanges: Bool { items != initial }

    init(_ data: Data) throws {
        original = data
        initial = try SavedShortcut.editorItems(data)
        items = initial
    }

    mutating func apply(_ value: SavedShortcut?, replacing old: SavedShortcut?) throws {
        guard old != nil || value != nil else { throw SavedShortcut.Failure.invalid }
        if let old, let value, old.id != value.id || old.target != value.target {
            throw SavedShortcut.Failure.changed
        }
        items = try SavedShortcut.updating(items, original: old, with: value)
    }

    #if os(iOS)
    func missingPresets(for target: SavedShortcut.Target) -> [SavedShortcut] {
        let rows = items.filter { $0.target == target }
        return SavedShortcut.presets.filter { preset in
            preset.target == target && !rows.contains { $0.keys == preset.keys || $0.title == preset.title }
        }
    }

    mutating func addPresets(_ presets: [SavedShortcut], for target: SavedShortcut.Target) throws {
        var draft = self
        for preset in presets {
            guard draft.missingPresets(for: target).contains(preset) else { throw SavedShortcut.Failure.changed }
            var item = preset
            item.id = UUID()
            try draft.apply(item, replacing: nil)
        }
        self = draft
    }
    #endif

    /// List offsets refer to a single destination. Reject a stale snapshot
    /// before moving, and leave the other destination in its original slots.
    mutating func move(fromOffsets offsets: IndexSet, toOffset destination: Int,
                       visible: [SavedShortcut]) throws {
        guard let target = visible.first?.target, !offsets.isEmpty,
              offsets.allSatisfy(visible.indices.contains), (0...visible.count).contains(destination)
        else { throw SavedShortcut.Failure.changed }
        let slots = items.indices.filter { items[$0].target == target }
        guard slots.map({ items[$0] }) == visible else { throw SavedShortcut.Failure.changed }
        var reordered = visible
        reordered.move(fromOffsets: offsets, toOffset: destination)
        for (slot, item) in zip(slots, reordered) { items[slot] = item }
    }

    func commit(over data: Data) throws -> Data {
        guard data == original else { throw SavedShortcut.Failure.changed }
        return hasChanges ? try JSONEncoder().encode(items) : original
    }
}

/// No session or input callback is available in either level of the editor.
extension View {
    // Own the editor at a stable ancestor. A lazy settings row can leave
    // the hierarchy while UIKit resizes a form to show or hide the keyboard.
    @ViewBuilder func shortcutButtonEditor(isPresented: Binding<Bool>,
                                           target: SavedShortcut.Target = .windows) -> some View {
        #if os(iOS)
        self.allowsHitTesting(!isPresented.wrappedValue)
            .accessibilityHidden(isPresented.wrappedValue)
            .overlay {
                if isPresented.wrappedValue {
                    ShortcutButtonEditor(target: target, close: { isPresented.wrappedValue = false })
                        .frame(maxWidth: 660, maxHeight: .infinity)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                        .background(Color(uiColor: .systemGroupedBackground).ignoresSafeArea())
                        .accessibilityAddTraits(.isModal)
                }
            }
            .interactiveDismissDisabled(isPresented.wrappedValue)
        #else
        sheet(isPresented: isPresented) { ShortcutButtonEditor(target: target) }
        #endif
    }
}

struct ShortcutButtonEditor: View {
    @Environment(\.dismiss) private var dismissSheet
    private let close: (() -> Void)?
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    private var shelf = ShortcutShelf()
    @State private var target: SavedShortcut.Target
    @State private var batch: ShortcutEdits?
    @State private var editing: SavedShortcut?
    @State private var notice = ""
    @State private var discarding = false
    #if os(iOS)
    @State private var choosingPresets = false
    #endif

    init(target: SavedShortcut.Target = .windows, close: (() -> Void)? = nil) {
        _target = State(initialValue: target)
        self.close = close
    }

    #if HANDY_ENTRY_CHECK && os(iOS)
    init(composing draft: SavedShortcut, close: @escaping () -> Void) {
        self.init(target: draft.target, close: close)
        _editing = State(initialValue: draft)
    }
    #endif

    private func dismiss() {
        if let close { close() } else { dismissSheet() }
    }

    var body: some View {
        Group {
            if let editing {
                let original = batch?.items.first { $0.id == editing.id }
                ShortcutComposer(value: editing, existing: original != nil,
                                 back: { self.editing = nil }) { value in
                    guard batch != nil else { throw SavedShortcut.Failure.changed }
                    try batch?.apply(value, replacing: original)
                    self.editing = nil
                    notice = ""
                }
                .id(editing.id)
            } else { settings }
        }
        .foregroundStyle(palette.ink).background(palette.canvas).tint(palette.accent)
        .onAppear {
            guard batch == nil else { return }
            do { batch = try ShortcutEdits(shelf.data) }
            catch { notice = "无法读取快捷键，已保留原有设置。" }
        }
        .interactiveDismissDisabled(batch?.hasChanges == true || editing != nil)
        .alert("放弃未保存的修改？", isPresented: $discarding) {
            Button("继续编辑", role: .cancel) {}
            Button("放弃修改", role: .destructive) { dismiss() }
        }
        #if os(macOS)
        .frame(width: 560, height: 610)
        #endif
    }

    @ViewBuilder private var settings: some View {
        #if os(iOS)
        if choosingPresets, let batch {
            ShortcutPresetPicker(target: target, batch: batch, palette: palette, close: { choosingPresets = false }) {
                try self.batch?.addPresets($0, for: target)
                notice = ""
            }
        } else { editorList }
        #else
        editorList
        #endif
    }

    private var editorList: some View {
        GeometryReader { area in
            let compact = area.size.height < 440 && area.size.width >= 440
            #if os(iOS)
            let inlineFooter = compact || (area.size.width >= 480 && area.size.height < 680)
            #else
            let inlineFooter = compact
            #endif
            overview(compact: compact, inlineFooter: inlineFooter)
        }
    }

    private var platforms: some View {
        HStack(spacing: 4) {
            ForEach(SavedShortcut.Target.allCases) { platform in
                let active = platform == target
                Button { target = platform } label: {
                    Text(platform.rawValue).font(.subheadline.weight(.semibold))
                        .frame(maxWidth: .infinity, minHeight: 44)
                        .foregroundStyle(active ? palette.accent : palette.muted)
                        .background(active ? palette.surface : .clear, in: RoundedRectangle(cornerRadius: 11))
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain).accessibilityAddTraits(active ? .isSelected : [])
            }
        }
        .padding(4).background(palette.rail, in: RoundedRectangle(cornerRadius: 15))
        .accessibilityIdentifier("chord.platform").measuredForLayoutCheck("chord.platform")
    }

    private func overview(compact: Bool, inlineFooter: Bool) -> some View {
        let rows = (batch?.items ?? []).filter { $0.target == target }
        return VStack(spacing: 0) {
            HStack {
                Button("取消") {
                    if batch?.hasChanges == true { discarding = true }
                    else { dismiss() }
                }.frame(minWidth: 44, minHeight: 44)
                    .accessibilityIdentifier("chord.cancel")
                Spacer(minLength: 4)
                if !compact {
                    Text("快捷键设置").font(.headline).foregroundStyle(palette.ink)
                } else {
                    platforms.frame(maxWidth: 254)
                }
                Spacer(minLength: 4)
                Button("保存", action: save).font(.body.weight(.semibold))
                    .frame(minWidth: 44, minHeight: 44)
                    .disabled(batch == nil)
                    .accessibilityIdentifier("chord.save").measuredForLayoutCheck("chord.save")
            }
            .buttonStyle(.plain).foregroundStyle(palette.accent)
            .padding(.horizontal, 18).padding(.vertical, compact ? 2 : 6)
            if !compact {
                platforms.padding(.horizontal, 20).padding(.bottom, 14)
            }
            Divider()
            if rows.isEmpty {
                VStack(spacing: 12) {
                    Image(systemName: "keyboard").font(.largeTitle).foregroundStyle(palette.accent)
                        .frame(width: 72, height: 72).background(palette.tint, in: RoundedRectangle(cornerRadius: 21))
                    Text("暂无快捷键").font(.headline)
                    Text(verbatim: "添加后会出现在 \(target.rawValue) 的键盘上方。")
                        .font(.subheadline).foregroundStyle(palette.muted).multilineTextAlignment(.center)
                }
                .padding(16).frame(maxWidth: .infinity, maxHeight: .infinity)
                .measuredForLayoutCheck("chord.empty")
            } else {
                #if os(iOS)
                MobileShortcutList(rows: rows, palette: palette, edit: { editing = $0 }, remove: remove) { from, to, visible in
                    // UIKit reports the final row. SwiftUI inserts before removing the source.
                    move(IndexSet(integer: from), to: from < to ? to + 1 : to, in: visible)
                }
                .frame(minHeight: 0, maxHeight: .infinity)
                .id(target)
                .measuredForLayoutCheck("chord.list")
                #else
                List {
                    ForEach(Array(rows.enumerated()), id: \.element.id) { index, item in
                        HStack(spacing: 4) {
                            shortcutRow(item)
                            if rows.count > 1 {
                                ShortcutMoveHandle(title: item.title, index: index, count: rows.count) { destination in
                                    move(IndexSet(integer: index), to: destination, in: rows)
                                }
                                .foregroundStyle(palette.muted)
                                .measuredForLayoutCheck("chord.move." + item.id.uuidString)
                            }
                        }
                        .moveDisabled(rows.count < 2)
                        .listRowInsets(EdgeInsets(top: 0, leading: 18, bottom: 0, trailing: 12))
                        .listRowBackground(palette.surface)
                        .swipeActions(edge: .trailing, allowsFullSwipe: true) {
                            Button(role: .destructive) { remove(item) } label: {
                                Label("删除", systemImage: "trash")
                            }
                            .accessibilityIdentifier("chord.swipeDelete")
                        }
                    }
                    .onMove { offsets, destination in
                        move(offsets, to: destination, in: rows)
                    }
                }
                .listStyle(.plain)
                .frame(minHeight: 0, maxHeight: .infinity)
                .id(target)
                .measuredForLayoutCheck("chord.list")
                #endif
            }
            Divider()
            let add = HStack(spacing: 10) {
                #if os(iOS)
                Button { choosingPresets = true } label: {
                    Text("预设").font(.body.weight(.medium))
                        .padding(.horizontal, 16).frame(minWidth: 62, minHeight: 50)
                        .foregroundStyle(palette.accent)
                        .background(palette.tint, in: RoundedRectangle(cornerRadius: 14))
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain).disabled(batch == nil)
                .accessibilityIdentifier("chord.presets").measuredForLayoutCheck("chord.presets")
                #endif
                addButton.disabled(batch == nil || rows.count >= 48)
            }
            Group {
                if inlineFooter {
                    HStack(spacing: 12) {
                        editNotice(count: rows.count)
                        Spacer(minLength: 0)
                        add.frame(width: 226)
                    }
                } else {
                    VStack(spacing: 10) {
                        editNotice(count: rows.count)
                        add
                    }
                }
            }
            .padding(.horizontal, 20).padding(.vertical, compact ? 2 : inlineFooter ? 4 : 14)
            .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var addButton: some View {
        Button { editing = SavedShortcut(target: target) } label: {
            Label("添加快捷键", systemImage: "plus").font(.headline)
                .frame(maxWidth: .infinity, minHeight: 50)
                .foregroundStyle(palette.onAccent)
                .background(palette.accent, in: RoundedRectangle(cornerRadius: 14))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("chord.add").measuredForLayoutCheck("chord.add")
    }

    @ViewBuilder
    private func editNotice(count: Int) -> some View {
        if !notice.isEmpty {
            Text(verbatim: notice).foregroundStyle(palette.warning).font(.callout)
        } else if batch?.hasChanges == true {
            Text("修改尚未保存").font(.footnote).foregroundStyle(palette.muted)
        } else if count > 1 {
            #if os(iOS)
            Text("长按整行，上下拖动排序").font(.footnote).foregroundStyle(palette.muted)
            #else
            Text("按住右侧把手上下拖动排序").font(.footnote).foregroundStyle(palette.muted)
            #endif
        }
    }

    #if os(macOS)
    private func shortcutRow(_ item: SavedShortcut) -> some View {
        Button { editing = item } label: {
            HStack(spacing: 12) {
                Image(systemName: "command").font(.headline).foregroundStyle(palette.accent)
                    .frame(width: 38, height: 38).background(palette.tint, in: RoundedRectangle(cornerRadius: 10))
                VStack(alignment: .leading, spacing: 5) {
                    Text(verbatim: item.title)
                        .font(.body.weight(.semibold)).foregroundStyle(palette.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    if let mapping = item.mappingDetail {
                        Text(verbatim: mapping).font(.subheadline.monospaced())
                            .foregroundStyle(palette.muted).fixedSize(horizontal: false, vertical: true)
                    }
                }
                .multilineTextAlignment(.leading)
                Spacer(minLength: 0)
                Image(systemName: "chevron.right").font(.caption.bold()).foregroundStyle(palette.muted)
            }
            .padding(.vertical, 12).frame(maxWidth: .infinity, minHeight: 70)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain).accessibilityIdentifier("chord.item")
        .measuredForLayoutCheck("chord.item." + item.id.uuidString)
    }
    #endif

    private func remove(_ item: SavedShortcut) {
        do { try batch?.apply(nil, replacing: item); notice = "" }
        catch { notice = error.localizedDescription }
    }

    @discardableResult
    private func move(_ offsets: IndexSet, to destination: Int, in rows: [SavedShortcut]) -> Bool {
        guard batch != nil, editing == nil, rows.first?.target == target else { return false }
        do {
            try batch?.move(fromOffsets: offsets, toOffset: destination, visible: rows)
            notice = ""
            return true
        } catch {
            notice = error.localizedDescription
            return false
        }
    }

    private func save() {
        guard let batch else { return }
        do {
            if batch.hasChanges { shelf.data = try batch.commit(over: shelf.data) }
            dismiss()
        } catch { notice = error.localizedDescription }
    }
}

#if os(macOS)
/// Keep the grab area outside the editor button. List owns the drag and
/// scrolling. A tap offers the same move without requiring a drag gesture.
private struct ShortcutMoveHandle: View {
    let title: String
    let index: Int
    let count: Int
    let move: (Int) -> Void
    @State private var options = false

    var body: some View {
        Image(systemName: "line.3.horizontal")
            .font(.body.weight(.medium))
            .frame(width: 44, height: 44)
            .contentShape(Rectangle())
            .onTapGesture { options = true }
            .accessibilityLabel(Text("移动\(title)"))
            .accessibilityHint("按住拖动排序，或轻点选择上移或下移")
            .accessibilityAddTraits(.isButton)
            .accessibilityIdentifier("chord.move")
            .confirmationDialog("移动快捷键", isPresented: $options, titleVisibility: .visible) {
                if index > 0 { Button("上移") { move(index - 1) } }
                // List insertion offsets refer to positions before removal.
                if index + 1 < count { Button("下移") { move(index + 2) } }
                Button("取消", role: .cancel) {}
            }
    }
}

#endif

struct ShortcutComposer: View {
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    @State private var draft: SavedShortcut
    @State private var page: ShortcutKeyPage
    @State private var right: Bool
    @State private var notice = ""
    @State private var deleting = false
    @FocusState private var enteringName: Bool
    let existing: Bool
    let back: () -> Void
    let apply: (SavedShortcut?) throws -> Void
    private static let rightKeys: Set<UInt16> = [62, 60, 61, 54]

    init(value: SavedShortcut, existing: Bool, back: @escaping () -> Void,
         apply: @escaping (SavedShortcut?) throws -> Void) {
        _draft = State(initialValue: value)
        _right = State(initialValue: value.keys.contains(where: Self.rightKeys.contains))
        _page = State(initialValue: ShortcutKeyPage.allCases.first { $0.keys.contains(where: value.keys.contains) } ?? .navigation)
        self.existing = existing
        self.back = back
        self.apply = apply
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 6) {
                Button(action: back) {
                    Label("返回", systemImage: "chevron.left").labelStyle(.iconOnly)
                        .frame(width: 44, height: 44).contentShape(Rectangle())
                }
                .accessibilityIdentifier("chord.back")
                Spacer(minLength: 2)
                Text(existing ? "编辑快捷键" : "添加快捷键").font(.headline).foregroundStyle(palette.ink)
                Spacer(minLength: 2)
                Button("完成") { finish(draft) }.font(.body.weight(.semibold))
                    .frame(minWidth: 44, minHeight: 44).disabled(draft.keys.isEmpty)
                    .accessibilityIdentifier("chord.done").measuredForLayoutCheck("chord.done")
            }
            .padding(.horizontal, 14).padding(.vertical, 6).buttonStyle(.plain).foregroundStyle(palette.accent)
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    #if os(iOS)
                    ShortcutIconPicker(selection: $draft.icon, palette: palette)
                    #endif
                    HStack(spacing: 4) {
                        TextField("名称（选填）", text: $draft.name,
                                  prompt: Text(verbatim: draft.keys.isEmpty ? "名称（选填）" : draft.automaticTitle))
                            .textFieldStyle(.plain).focused($enteringName)
                            .submitLabel(.done).onSubmit { enteringName = false }
                            .accessibilityLabel("快捷键名称").accessibilityIdentifier("chord.name")
                            .onChange(of: draft.name) { _ in notice = "" }
                        #if os(iOS)
                        if enteringName {
                            Button { enteringName = false } label: {
                                Image(systemName: "keyboard.chevron.compact.down")
                                    .frame(width: 44, height: 44).contentShape(Rectangle())
                            }
                            .buttonStyle(.plain).foregroundStyle(palette.accent)
                            .accessibilityLabel("收起键盘").accessibilityIdentifier("chord.hideKeyboard")
                        }
                        #endif
                    }
                    .submitScope()
                    .padding(.leading, 14).padding(.trailing, 6).frame(minHeight: 50)
                    .background(palette.surface, in: RoundedRectangle(cornerRadius: 12))
                    .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(palette.border).allowsHitTesting(false))
                    HStack(spacing: 8) {
                        Text(verbatim: draft.keys.isEmpty ? "选择 \(draft.target.rawValue) 按键" : draft.summary)
                            .font(.body.weight(.semibold)).fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("chord.keys")
                        Spacer(minLength: 4)
                        Button("清空") { draft.keys.removeAll(); notice = "" }.disabled(draft.keys.isEmpty)
                            .frame(minWidth: 44, minHeight: 44)
                    }
                    .padding(.horizontal, 12).background(palette.tint, in: RoundedRectangle(cornerRadius: 12))
                    HStack {
                        Text("修饰键").font(.subheadline.weight(.semibold))
                        Spacer()
                        Button(right ? "切换到左侧" : "切换到右侧") { right.toggle() }
                            .frame(minHeight: 44).accessibilityIdentifier("chord.side")
                    }
                    grid(PCKeyLayout.modifiers.filter { Self.rightKeys.contains($0) == right }, fourAcross: true)
                    Picker("按键分组", selection: $page) {
                        ForEach(ShortcutKeyPage.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                    }.labelsHidden().pickerStyle(.segmented)
                    if page == .navigation {
                        grid(Array(page.keys.prefix(4)), fourAcross: true)
                        grid(Array(page.keys.dropFirst(4)))
                    } else {
                        grid(page.keys)
                    }
                    Text("最多五个键，普通键选一个。点「完成」返回列表，点「保存」统一生效。")
                        .font(.footnote).foregroundStyle(palette.muted)
                    if existing {
                        Button(role: .destructive) { deleting = true } label: {
                            Label("删除快捷键", systemImage: "trash")
                                .frame(maxWidth: .infinity, minHeight: 48)
                                .foregroundStyle(palette.warning)
                                .background(palette.warning.opacity(0.1), in: RoundedRectangle(cornerRadius: 12))
                        }
                        .buttonStyle(.plain).accessibilityIdentifier("chord.delete")
                    }
                }
                .padding(18).frame(maxWidth: 620)
                .frame(maxWidth: .infinity)
            }
            if !notice.isEmpty { Text(notice).font(.callout).foregroundStyle(palette.warning).padding(12) }
        }
        .background(palette.canvas).tint(palette.accent)
        .alert("从列表中删除这个快捷键？", isPresented: $deleting) {
            Button("删除", role: .destructive) { finish(nil) }
            Button("取消", role: .cancel) {}
        }
    }

    private func finish(_ value: SavedShortcut?) {
        do { try apply(value) }
        catch { notice = error.localizedDescription }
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
                    enteringName = false
                    draft.toggle(key)
                    notice = ""
                } label: {
                    HStack(spacing: 5) {
                        #if os(iOS)
                        if let icon = ShortcutIcon.keycap(key) {
                            icon.glyph()
                            if icon == .tab || icon == .enter { Text(icon.title) }
                        } else { Text(verbatim: label) }
                        #else
                        Text(verbatim: label)
                        #endif
                    }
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
}
