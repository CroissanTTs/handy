import OfficeDisplayCore
import SwiftUI

/// Each controller owns its layout. Only the final position crosses the wire.
struct PhysicalKeyPreferences: DynamicProperty {
    @AppStorage("keyboard.windows.positions.v1") private var windows = PCKeyLayout()
    @AppStorage("keyboard.mac.positions.v1") private var mac = PCKeyLayout()

    subscript(_ destination: PhysicalKeyEditor.Destination) -> PCKeyLayout {
        get { destination == .windows ? windows : mac }
        nonmutating set {
            if destination == .windows { windows = newValue } else { mac = newValue }
        }
    }
}

struct PhysicalKeyEditor: View {
    enum Destination: String, Identifiable, Codable, CaseIterable {
        case windows = "Windows", mac = "Mac"
        var id: Self { self }
    }

    let destination: Destination
    @State var draft: PCKeyLayout
    let save: (PCKeyLayout) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var extra: [UInt16] = []

    // All names describe positions. A shortcut action such as Copy still
    // selects its modifier by destination, not by this keyboard's layout.
    static let groups: [(String, [UInt16])] = [
        ("修饰键", PCKeyLayout.modifiers),
        ("字母", (65...90).compactMap(PCKeys.macKey)),
        ("数字", (48...57).compactMap(PCKeys.macKey)),
        ("小键盘", PCKeys.keypad),
        ("编辑与导航", [36, 49, 48, 51, 117, 53, 115, 119, 116, 121, 123, 124, 125, 126, 114, 110, 57]),
        ("标点", [50, 27, 24, 33, 30, 42, 41, 39, 43, 47, 44]),
        ("功能键", (112...123).compactMap(PCKeys.macKey) + [105, 107, 113])
    ]

    // Shared by keycaps, VoiceOver, shortcut rows and the mapping menus.
    // Build the common labels once, keeping target-dependent names separate.
    private static let commonNames: [UInt16: String] = {
        var labels: [UInt16: String] = [
            59: "左 Ctrl", 62: "右 Ctrl", 56: "左 Shift", 60: "右 Shift",
            36: "Enter", 76: "数字键盘 Enter", 49: "空格", 48: "Tab", 51: "退格", 117: "Delete",
            57: "Caps Lock", 110: "菜单键",
            65: "数字键盘 .", 67: "数字键盘 *", 69: "数字键盘 +", 75: "数字键盘 /", 78: "数字键盘 -",
            82: "数字键盘 0", 83: "数字键盘 1", 84: "数字键盘 2", 85: "数字键盘 3", 86: "数字键盘 4",
            87: "数字键盘 5", 88: "数字键盘 6", 89: "数字键盘 7", 91: "数字键盘 8", 92: "数字键盘 9",
            53: "Esc", 115: "Home", 119: "End", 116: "Page Up", 121: "Page Down",
            123: "←", 124: "→", 125: "↓", 126: "↑", 50: "`", 27: "-", 24: "=", 33: "[", 30: "]",
            42: "\\", 41: ";", 39: "'", 43: ",", 47: ".", 44: "/"
        ]
        for vk in 112...123 {
            if let key = PCKeys.macKey(vk) { labels[key] = "F\(vk - 111)" }
        }
        for vk in 48...90 {
            if let key = PCKeys.macKey(vk), let scalar = UnicodeScalar(vk) { labels[key] = String(scalar) }
        }
        return labels
    }()

    static func name(_ key: UInt16, windows: Bool) -> String {
        switch key {
        case 58: return windows ? "左 Alt" : "左 ⌥ Option"
        case 61: return windows ? "右 Alt" : "右 ⌥ Option"
        case 55: return windows ? "左 Win" : "左 ⌘ Command"
        case 54: return windows ? "右 Win" : "右 ⌘ Command"
        case 71: return windows ? "Num Lock" : "数字键盘 Clear"
        case 105: return windows ? "Print Screen" : "F13"
        case 107: return windows ? "Scroll Lock" : "F14"
        case 113: return windows ? "Pause" : "F15"
        case 114: return windows ? "Insert" : "Help"
        default: return commonNames[key] ?? "键 \(key)"
        }
    }

    private var additional: [UInt16] {
        let keys = draft.changed.filter { !PCKeyLayout.modifiers.contains($0) }
        return Array(Set(keys + extra)).sorted()
    }

    @ViewBuilder private func keys(source: Bool, select: @escaping (UInt16) -> Void) -> some View {
        ForEach(Self.groups.indices, id: \.self) { index in
            let group = Self.groups[index]
            if !source || index > 0 {
                Menu(group.0) {
                    ForEach(group.1, id: \.self) { key in
                        Button(Self.name(key, windows: !source && destination == .windows)) { select(key) }
                            .disabled(source && additional.contains(key))
                    }
                }
            }
        }
    }

    @ViewBuilder private var presets: some View {
        Button("按物理键位对应") { draft = PCKeyLayout(); extra = [] }
        Button("左右 ⌘ 分别对应左右 Ctrl") { draft = .commandToControl; extra = [] }
    }

    #if os(macOS)
    private func row(_ key: UInt16, removable: Bool = false) -> some View {
        let changed = draft[key] != key
        return HStack(spacing: 10) {
            Text(Self.name(key, windows: false)).frame(width: 148, alignment: .leading)
            Image(systemName: "arrow.right").font(.callout)
                .foregroundStyle(changed ? Color.accentColor : Color.secondary)
                .frame(width: 16)
            Menu {
                Button("使用默认键位") { draft[key] = key }
                Divider()
                keys(source: false) { draft[key] = $0 }
            } label: {
                Text(Self.name(draft[key], windows: destination == .windows))
            }
            .menuStyle(.borderlessButton)
            .padding(.horizontal, 10)
            .frame(maxWidth: .infinity, minHeight: 25)
            .background(changed ? Color.accentColor.opacity(0.12) : Color.secondary.opacity(0.10),
                        in: RoundedRectangle(cornerRadius: 6))
            .accessibilityLabel(Self.name(key, windows: false) + " 对应 " +
                                Self.name(draft[key], windows: destination == .windows))
            .accessibilityIdentifier("keyboard.map.\(key)")
            Button {
                draft[key] = key
                if removable { extra.removeAll { $0 == key } }
            } label: {
                Image(systemName: removable ? "minus.circle" : "arrow.uturn.backward")
            }
            .buttonStyle(.borderless)
            .frame(width: 20)
            .disabled(!removable && !changed)
            .help(removable ? "移除这一行" : "恢复此键")
        }
        .frame(minHeight: 26)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("自定义键位").font(.title2.bold())
                Spacer()
                Menu("选择预设") { presets }.fixedSize()
            }
            Text("保存后，控制 \(destination.rawValue) 时启用按键直通。按 ⌘. 退出转发。\n系统保留的快捷键仍在本机执行。")
                .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            HStack {
                Text("Mac 按键").frame(width: 178, alignment: .leading)
                Text("发送到 \(destination.rawValue)")
                Spacer()
                if !draft.changed.isEmpty { Text("已修改 \(draft.changed.count) 个键").foregroundStyle(Color.accentColor) }
            }.font(.caption.bold()).foregroundStyle(.secondary)
            ScrollView {
                VStack(alignment: .leading, spacing: 5) {
                    ForEach(PCKeyLayout.modifiers, id: \.self) { key in row(key) }
                    Divider()
                    ForEach(additional, id: \.self) { key in row(key, removable: true) }
                    Menu("添加普通键") { keys(source: true) { extra.append($0) } }.fixedSize()
                        .accessibilityIdentifier("keyboard.add")
                }.padding(.trailing, 8)
            }
            Divider()
            HStack {
                Button("恢复默认") { draft = PCKeyLayout(); extra = [] }
                Spacer()
                Button("取消") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("保存") { save(draft); dismiss() }
                    .buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
            }
        }
        .padding(20)
        .frame(width: 510, height: 520)
    }
    #else
    @Environment(\.sizeCategory) private var textSize

    private func row(_ key: UInt16, removable: Bool = false) -> some View {
        let changed = draft[key] != key
        let from = Self.name(key, windows: false)
        let to = Self.name(draft[key], windows: destination == .windows)
        return Menu {
            Button("使用默认键位") { draft[key] = key }
            if removable {
                Button("移除这一行", role: .destructive) {
                    draft[key] = key
                    extra.removeAll { $0 == key }
                }
            }
            Divider()
            keys(source: false) { draft[key] = $0 }
        } label: {
            VStack(alignment: .leading, spacing: 4) {
                if textSize.isAccessibilityCategory {
                    Text(from).foregroundColor(.primary).fixedSize(horizontal: false, vertical: true)
                }
                HStack(spacing: 6) {
                    if !textSize.isAccessibilityCategory {
                        Text(from).foregroundColor(.primary)
                        Spacer(minLength: 2)
                    }
                    Image(systemName: "arrow.right").font(.caption).foregroundColor(.secondary)
                    Text(to).foregroundColor(changed ? .accentColor : .primary)
                        .fixedSize(horizontal: false, vertical: true)
                    if textSize.isAccessibilityCategory { Spacer(minLength: 2) }
                    Image(systemName: "chevron.up.chevron.down").font(.caption)
                }
            }
            .font(.callout)
            .frame(maxWidth: .infinity, minHeight: 44)
            .contentShape(Rectangle())
        }
        .accessibilityLabel(from + " 对应 " + to)
        .accessibilityIdentifier("keyboard.map.\(key)")
        .measuredForLayoutCheck("keyboardMap\(key)")
        .listRowInsets(EdgeInsets(top: 3, leading: 16, bottom: 3, trailing: 16))
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 6) {
                Button { dismiss() } label: {
                    Text("取消").frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
                }
                Spacer(minLength: 0)
                Text("自定义键位")
                    .font(.headline).foregroundColor(.primary)
                    .accessibilityAddTraits(.isHeader)
                    .measuredForLayoutCheck("keyboardTitle")
                Spacer(minLength: 0)
                Button { save(draft); dismiss() } label: {
                    Text("保存").fontWeight(.semibold).frame(minWidth: 44, minHeight: 44)
                        .contentShape(Rectangle())
                }
                .accessibilityIdentifier("keyboard.save")
            }
            .lineLimit(1).minimumScaleFactor(0.75)
            .dynamicTypeSize(...DynamicTypeSize.accessibility1)
            .padding(.horizontal, 16).padding(.vertical, 5)
            Divider()
            List {
                Section {
                    Menu("选择预设") { presets }
                } footer: {
                    Text("控制 \(destination.rawValue) 时生效。未提供左右信息的组合键按左键处理。系统快捷键仍在本机执行。")
                }
                Section("修饰键") {
                    ForEach(PCKeyLayout.modifiers, id: \.self) { key in row(key) }
                }
                Section("普通键") {
                    ForEach(additional, id: \.self) { key in row(key, removable: true) }
                    Menu("添加普通键") { keys(source: true) { extra.append($0) } }
                        .accessibilityIdentifier("keyboard.add")
                }
                Section {
                    Button("恢复默认") { draft = PCKeyLayout(); extra = [] }
                        .disabled(draft.changed.isEmpty && extra.isEmpty)
                } footer: {
                    Text("点按「外接键」开始转发。再次点按或按 ⌘. 退出。虚拟键盘和快捷键不受影响。")
                }
            }
            .listStyle(.insetGrouped)
        }
    }
    #endif
}
