import SwiftUI

/// Presentation only. Keyboard dispatch and paste recognition always use the key positions.
enum ShortcutIcon: String, Codable, CaseIterable {
    case text, tab, enter, left, right, up, down, search, copy, paste, undo, redo, backspace, escape, command, control

    static func keycap(_ code: UInt16) -> Self? {
        switch code {
        case 48: return .tab
        case 36: return .enter
        case 123: return .left
        case 124: return .right
        case 125: return .down
        case 126: return .up
        default: return nil
        }
    }

    var title: String {
        switch self {
        case .text: return "文字"
        case .tab: return "Tab"
        case .enter: return "Enter"
        case .left: return "向左"
        case .right: return "向右"
        case .up: return "向上"
        case .down: return "向下"
        case .search: return "搜索"
        case .copy: return "复制"
        case .paste: return "粘贴"
        case .undo: return "撤销"
        case .redo: return "重做"
        case .backspace: return "退格"
        case .escape: return "退出"
        case .command: return "Command"
        case .control: return "Control"
        }
    }

    #if os(iOS)
    /// Small template images are reused by the UIKit rows and SwiftUI
    /// buttons. The shared V2 paths stay independent of emoji and locale.
    private static let images: [Self: UIImage] = {
        let renderer = UIGraphicsImageRenderer(size: CGSize(width: 24, height: 24))
        var result = [Self: UIImage]()
        for icon in allCases {
            let mark: HandyControl
            switch icon {
            case .tab: mark = .tab
            case .enter: mark = .enter
            case .control: mark = .control
            case .left: mark = .left
            case .right: mark = .right
            case .up: mark = .up
            case .down: mark = .down
            case .search: mark = .search
            case .copy: mark = .copy
            case .paste: mark = .paste
            case .text: result[icon] = UIImage(systemName: "textformat"); continue
            case .undo: result[icon] = UIImage(systemName: "arrow.uturn.backward"); continue
            case .redo: result[icon] = UIImage(systemName: "arrow.uturn.forward"); continue
            case .backspace: result[icon] = UIImage(systemName: "delete.left"); continue
            case .escape: result[icon] = UIImage(systemName: "escape"); continue
            case .command: result[icon] = UIImage(systemName: "command"); continue
            }
            let art = mark.art
            result[icon] = renderer.image { context in
                let pen = context.cgContext
                pen.setLineWidth(art.lineWidth)
                pen.setLineJoin(.round)
                pen.setLineCap(.round)
                pen.setStrokeColor(UIColor.black.cgColor)
                pen.addPath(art.line)
                pen.strokePath()
                pen.addPath(art.ink)
                pen.addPath(art.accent)
                pen.fillPath()
            }.withRenderingMode(.alwaysTemplate)
        }
        return result
    }()

    var image: UIImage? { Self.images[self] }

    func glyph(_ size: CGFloat = 19) -> some View {
        Image(uiImage: image ?? UIImage()).renderingMode(.template)
            .resizable().scaledToFit().frame(width: size, height: size)
            .accessibilityHidden(true)
    }
    #endif
}

#if os(iOS)
struct ShortcutBarLabel: View {
    let item: SavedShortcut

    var body: some View {
        let prefix = item.keycapPrefix
        HStack(spacing: prefix == nil ? 5 : 2) {
            if let prefix, !prefix.isEmpty { Text(verbatim: prefix) }
            if let icon = item.buttonIcon { icon.glyph() }
            if prefix == nil {
                Text(verbatim: item.title)
            }
        }
        .font(.system(size: 14, weight: .medium)).lineLimit(1)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Text(verbatim: item.title))
    }
}

struct ShortcutIconPicker: View {
    @Binding var selection: ShortcutIcon?
    let palette: HandyPalette

    var body: some View {
        ScrollViewReader { reader in
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 5) {
                    option(nil)
                    ForEach(ShortcutIcon.allCases, id: \.self) { icon in
                        option(icon).id(icon)
                    }
                }
            }
            .onAppear { if let selection { reader.scrollTo(selection, anchor: .center) } }
        }
        .frame(height: 46)
        .measuredForLayoutCheck("chord.icons")
    }

    private func option(_ icon: ShortcutIcon?) -> some View {
        let chosen = selection == icon
        return Button { selection = icon } label: {
            Group {
                if let icon, icon != .text { icon.glyph(21) }
                else { Text(icon?.title ?? "自动").font(.subheadline.weight(.medium)).padding(.horizontal, 7) }
            }
            .frame(minWidth: 44, minHeight: 44)
            .foregroundStyle(chosen ? palette.onAccent : palette.ink)
            .background(chosen ? palette.accent : palette.surface, in: RoundedRectangle(cornerRadius: 11))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text("图标，" + (icon?.title ?? "自动")))
        .accessibilityAddTraits(chosen ? .isSelected : [])
        .accessibilityIdentifier("chord.icon." + (icon?.rawValue ?? "auto"))
    }
}

struct ShortcutPresetPicker: View {
    let target: SavedShortcut.Target
    let batch: ShortcutEdits
    let palette: HandyPalette
    let close: () -> Void
    let insert: ([SavedShortcut]) throws -> Void
    @State private var error = ""

    var body: some View {
        let missing = batch.missingPresets(for: target)
        let slots = 48 - batch.items.filter { $0.target == target }.count
        VStack(spacing: 0) {
            HStack {
                Button(action: close) {
                    Label("返回", systemImage: "chevron.left").labelStyle(.iconOnly)
                        .frame(width: 44, height: 44).contentShape(Rectangle())
                }
                .accessibilityIdentifier("chord.presets.back")
                Spacer()
                Text("常用快捷键").font(.headline).foregroundStyle(palette.ink)
                Spacer()
                Button("全部添加") { append(missing) }
                    .frame(minHeight: 44).disabled(missing.isEmpty || missing.count > slots)
                    .accessibilityIdentifier("chord.presets.all")
            }
            .padding(.horizontal, 14).padding(.vertical, 6)
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Text(verbatim: target.rawValue).font(.headline).foregroundStyle(palette.ink)
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 130), spacing: 12)], spacing: 12) {
                        ForEach(SavedShortcut.presets.filter { $0.target == target }) { item in
                            let added = !missing.contains(item)
                            Button { append([item]) } label: {
                                VStack(alignment: .leading, spacing: 8) {
                                    HStack {
                                        (item.buttonIcon ?? .control).glyph(22)
                                        Spacer()
                                        Image(systemName: added ? "checkmark.circle.fill" : "plus.circle")
                                    }
                                    .foregroundStyle(added ? palette.muted : palette.accent)
                                    Text(verbatim: item.title).font(.body.weight(.semibold)).foregroundStyle(palette.ink)
                                    Text(verbatim: item.name.isEmpty ? item.mappingDetail ?? (added ? "已添加" : "添加") : item.automaticTitle)
                                        .font(.caption).foregroundStyle(palette.muted)
                                }
                                .padding(14).frame(maxWidth: .infinity, minHeight: 108, alignment: .topLeading)
                                .background(palette.surface, in: RoundedRectangle(cornerRadius: 14))
                            }
                            .disabled(added || slots == 0)
                            .accessibilityLabel(Text(verbatim: item.title + (added ? "，已添加" : "，添加")))
                            .accessibilityIdentifier("chord.preset." + String(item.keys.last ?? 0))
                        }
                    }
                    Text(error.isEmpty ? (slots == 0 ? "最多保存 48 个快捷键。" : "添加后返回列表，点「保存」生效。") : error)
                        .font(.footnote).foregroundStyle(error.isEmpty ? palette.muted : palette.warning)
                }
                .padding(18)
            }
        }
        .buttonStyle(.plain).foregroundStyle(palette.accent)
    }

    private func append(_ items: [SavedShortcut]) {
        do {
            try insert(items)
            error = ""
        } catch { self.error = error.localizedDescription }
    }
}
#endif
