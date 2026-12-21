#if os(iOS)
import OfficeDisplayCore
import SwiftUI

/// The settings row gives the two saved target profiles a visible preview.
struct KeyboardAppearanceRow: View {
    private var options = KeyboardOptions()
    @Environment(\.dynamicTypeSize) private var type

    var body: some View {
        HStack(spacing: 10) {
            Label {
                VStack(alignment: .leading, spacing: 3) {
                    Text("虚拟键盘")
                    Text("配列与配色 · 按键特效").font(.caption).foregroundStyle(.secondary)
                }
            } icon: { Image(systemName: "paintpalette") }
            Spacer(minLength: 0)
            if !type.isAccessibilitySize {
                HStack(spacing: -6) {
                    KeyboardSwatch(finish: options.finish(mac: true), selected: false)
                    KeyboardSwatch(finish: options.finish(mac: false), selected: false)
                }
                .frame(width: 66, height: 36).accessibilityHidden(true)
            }
        }
        .frame(minHeight: 44)
        .accessibilityElement(children: .combine)
    }
}

/// Uses the same legends, paint and button style as the live keyboard. There
/// is deliberately no Remote or transport reference in this settings page.
struct KeyboardSettings: View {
    @State private var mac: Bool
    @State private var previewShift = false
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    private var options = KeyboardOptions()
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    private var finish: KeyboardFinish { options.finish(mac: mac) }

    init(mac: Bool = false) {
        _mac = State(initialValue: mac)
    }

    var body: some View {
        GeometryReader { bounds in
            let pinned = bounds.size.height >= 480
            VStack(spacing: 0) {
                if pinned { preview }
                ScrollView {
                    VStack(alignment: .leading, spacing: 20) {
                        if !pinned { preview }
                        layout
                        styles
                        if mac { lettering }
                        Text("设置保存在这台设备上。连接电脑时，Handy 会按被控系统选择对应的键盘。")
                            .font(.footnote).foregroundStyle(palette.muted).fixedSize(horizontal: false, vertical: true)
                    }
                    .frame(maxWidth: 620).padding(.horizontal, 16).padding(.bottom, 28)
                    .frame(maxWidth: .infinity)
                }
            }
        }
        .background(palette.canvas.ignoresSafeArea())
        .foregroundStyle(palette.ink).tint(palette.accent)
        .onChange(of: mac) { _ in previewShift = false }
        .navigationTitle("配列与配色").navigationBarTitleDisplayMode(.inline)
    }

    private var preview: some View {
        let colors = finish.colors(scheme)
        let legends = options.legends
        let positions: [UInt16] = [56, 0, 8, 9, 36]
        return VStack(spacing: 12) {
            KeyboardSegments(choices: [false, true], selection: $mac) { $0 ? "Mac" : "Windows" }
            .accessibilityIdentifier("keyboard.platform")
            .measuredForLayoutCheck("virtual.platform")
            VStack(spacing: 10) {
                HStack {
                    Text(verbatim: "\(finish.line) · \(finish.title)").font(.subheadline.weight(.semibold))
                    Spacer(minLength: 4)
                    Text("试按").font(.caption)
                }
                .foregroundStyle(colors.onPlate).padding(.horizontal, 6)
                HStack(spacing: 0) {
                    ForEach(positions, id: \.self) { id in
                        Button {
                            previewShift = id == 56 && !previewShift
                        } label: {
                            KeycapText(legend: mac ? legends.key(id) : KeyboardLegends.windows(id),
                                       position: id, mac: mac)
                        }
                        .buttonStyle(KeycapPress(colors: colors, mac: mac, position: id,
                                                 selected: id == 56 && previewShift, travel: options.travel))
                        .accessibilityLabel(Text(PhysicalKeyEditor.name(id, windows: !mac)))
                        .accessibilityAddTraits(id == 56 && previewShift ? .isSelected : [])
                        .frame(minWidth: 44, maxWidth: id == 56 || id == 36 ? 132 : 84, minHeight: 52)
                    }
                }
                .frame(height: 52)
            }
            .padding(10)
            .background(colors.surface, in: RoundedRectangle(cornerRadius: 16, style: .continuous))
            .measuredForLayoutCheck("virtual.demo")
        }
        .frame(maxWidth: 620).padding(.horizontal, 16).padding(.vertical, 14)
    }

    private var layout: some View {
        VStack(alignment: .leading, spacing: 8) {
            if mac {
                HStack {
                    Text("键盘地区").font(.headline)
                    Spacer(minLength: 2)
                    Picker("键盘地区", selection: options.$region) {
                        ForEach(MacKeyboardRegion.allCases) { Text($0.title).tag($0) }
                    }
                    .labelsHidden().pickerStyle(.menu).frame(minHeight: 44)
                    .accessibilityIdentifier("keyboard.region")
                }
                if options.region == .hongKong {
                    KeyboardSegments(choices: HongKongLegend.allCases, selection: options.$hongKong) { $0.rawValue }
                }
                Text(options.region.doubleReturn ?
                     "地区键位需被控 Mac 支持。不支持的按键将置灰。字符由 Mac 当前输入法和键盘类型决定。" :
                     "地区决定键帽标识。输入内容仍由 Mac 当前输入法决定。")
                    .font(.footnote).foregroundStyle(palette.muted)
            } else {
                Text("键盘配列").font(.headline)
                KeyboardSegments(choices: WindowsKeyboardSize.allCases, selection: options.$windows) {
                    "\($0.rawValue) 键"
                }.accessibilityIdentifier("keyboard.size")
                Text(options.windows.explanation).font(.footnote).foregroundStyle(palette.muted)
            }
            Divider().padding(.top, 6)
            Toggle("按键下沉特效", isOn: options.$travel).toggleStyle(SwitchToggleStyle(tint: palette.accent))
                .frame(minHeight: 44).accessibilityIdentifier("keyboard.travel")
                .measuredForLayoutCheck("virtual.travel")
            if reduceMotion && options.travel {
                Text("系统已开启减弱动态效果，当前仅显示高亮。").font(.footnote).foregroundStyle(palette.muted)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .padding(.horizontal, 16).padding(.vertical, 12)
        .background(palette.surface, in: RoundedRectangle(cornerRadius: 16))
        .measuredForLayoutCheck("virtual.layout")
    }

    private var styles: some View {
        VStack(alignment: .leading, spacing: 16) {
            if mac {
                swatches("MacBook Neo", KeyboardFinish.neo)
                swatches("MacBook Air", KeyboardFinish.air)
                swatches("MacBook Pro", [.graphite])
            } else {
                swatches("键盘配色", KeyboardFinish.pc)
            }
        }
    }

    private func swatches(_ title: String, _ choices: [KeyboardFinish]) -> some View {
        let columns = Array(repeating: GridItem(.flexible(), spacing: 4), count: mac ? 4 : 3)
        return VStack(alignment: .leading, spacing: 8) {
            Text(title).font(.headline)
            LazyVGrid(columns: columns, spacing: 8) {
                ForEach(choices) { item in
                    let selected = item == finish
                    Button { withAnimation(HandyMotion.selection(reduceMotion)) { options.choose(item) } } label: {
                        VStack(spacing: 6) {
                            KeyboardSwatch(finish: item, selected: selected).frame(width: 42, height: 42)
                            Text(item.title).font(.footnote.weight(selected ? .semibold : .regular))
                                .foregroundStyle(selected ? palette.accent : palette.ink)
                                .lineLimit(1).minimumScaleFactor(0.8)
                        }
                        .padding(.vertical, 4).frame(maxWidth: .infinity).contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(Text(verbatim: "\(item.line) \(item.title)"))
                    .accessibilityIdentifier("keyboard.finish." + item.rawValue)
                    .accessibilityAddTraits(selected ? .isSelected : [])
                }
            }
        }
    }

    private var lettering: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("键帽文字").font(.headline)
            Text("Shift 键").font(.subheadline).foregroundStyle(palette.muted)
            KeyboardSegments(choices: ShiftLegend.allCases, selection: options.$shift) { $0.rawValue }
            NavigationLink { KeycapEditor(region: options.region) } label: {
                HStack {
                    Label("自定义键帽文字", systemImage: "character.cursor.ibeam")
                    Spacer()
                    Image(systemName: "chevron.right").font(.footnote)
                }.frame(minHeight: 44).contentShape(Rectangle())
            }.accessibilityIdentifier("keyboard.lettering")
        }
        .padding(16)
        .background(palette.surface, in: RoundedRectangle(cornerRadius: 16))
    }
}

/// Equal tap areas and a visible selection even in an inactive scene.
private struct KeyboardSegments<Value: Hashable>: View {
    let choices: [Value]
    @Binding var selection: Value
    let title: (Value) -> String
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = HandyPalette(scheme: scheme)
        HStack(spacing: 4) {
            ForEach(choices, id: \.self) { value in
                let active = value == selection
                Button { selection = value } label: {
                    Text(title(value)).font(.subheadline.weight(.semibold))
                        .foregroundStyle(active ? palette.accent : palette.muted)
                        .lineLimit(1).minimumScaleFactor(0.75)
                        .frame(maxWidth: .infinity, minHeight: 44)
                        .background(active ? palette.surface : .clear, in: RoundedRectangle(cornerRadius: 10))
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain).accessibilityAddTraits(active ? .isSelected : [])
            }
        }
        .padding(4).background(palette.rail, in: RoundedRectangle(cornerRadius: 14))
    }
}

private struct KeyboardSwatch: View {
    let finish: KeyboardFinish
    let selected: Bool
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = HandyPalette(scheme: scheme)
        let colors = finish.colors(scheme)
        ZStack {
            colors.plate
            if !finish.mac {
                colors.alternate.offset(y: 16)
                (colors.special ?? colors.cap).offset(y: 26)
            }
            LinearGradient(colors: [.black.opacity(0.12), .white.opacity(0.19), .clear, .black.opacity(0.10)],
                           startPoint: .topLeading, endPoint: .bottomTrailing)
            Canvas { context, size in
                var grain = Path()
                for row in stride(from: CGFloat(0), to: size.height, by: 1.5) {
                    grain.move(to: CGPoint(x: 0, y: row))
                    grain.addLine(to: CGPoint(x: size.width, y: row))
                }
                context.stroke(grain, with: .color(.white.opacity(0.12)), lineWidth: 0.5)
            }
        }
        .clipShape(Circle())
        .overlay(Circle().strokeBorder(.black.opacity(0.12), lineWidth: 0.5))
        .padding(4)
        .overlay(Circle().strokeBorder(selected ? palette.accent : .clear, lineWidth: 2))
    }
}

/// One editor per controller/region. Only Apply changes the local name and
/// clearing the field restores that position's current regional legend.
private struct KeycapEditor: View {
    let region: MacKeyboardRegion
    @Environment(\.colorScheme) private var scheme
    private var options = KeyboardOptions()
    @State private var key: UInt16 = 56
    @State private var page = 0
    @State private var text = ""
    @State private var failure = false
    @FocusState private var typing: Bool

    init(region: MacKeyboardRegion) { self.region = region }

    private var groups: [(String, [UInt16])] {
        var list = PhysicalKeyEditor.groups
        if region == .uk { list.append(("英国 ISO", [10])) }
        if region == .japan { list.append(("日本 JIS", [93, 94, 102, 104])) }
        return list
    }

    var body: some View {
        let palette = HandyPalette(scheme: scheme)
        let originals = KeyboardLegends(region: region, shift: options.shift, hongKong: options.hongKong)
        let labels = KeycapLabels.region(region, in: options.labels)
        let name = PCKeys.regionalCode(key) == nil ? PhysicalKeyEditor.name(key, windows: false) : originals.key(key).main
        return ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text(region.title).font(.subheadline).foregroundStyle(palette.muted)
                Text(verbatim: name).font(.headline)
                HStack {
                    TextField("留空恢复默认，最多 8 个字", text: $text)
                        .focused($typing).submitLabel(.done).onSubmit { typing = false }
                        .textFieldStyle(.roundedBorder).accessibilityIdentifier("keycap.text")
                    Button("应用") {
                        typing = false
                        guard let value = KeycapLabels.setting(key, text, region: region, in: options.labels) else {
                            failure = true
                            return
                        }
                        options.labels = value
                        text = KeycapLabels.region(region, in: value)[key] ?? ""
                        failure = false
                    }
                    .frame(minWidth: 44, minHeight: 44)
                    .disabled(text == (labels[key] ?? ""))
                    .accessibilityIdentifier("keycap.apply")
                }
                .submitScope()
                if failure {
                    Text("文字过长或无法读取原设置，未修改键帽。").font(.footnote).foregroundStyle(palette.warning)
                }
                Text("只更改这个地区的键帽标识。按键功能和外接键盘映射保持原样。")
                    .font(.footnote).foregroundStyle(palette.muted)
                Divider()
                Picker("按键分组", selection: $page) {
                    ForEach(groups.indices, id: \.self) { Text(groups[$0].0).tag($0) }
                }
                .pickerStyle(.menu).frame(minHeight: 44)
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 72), spacing: 6)], spacing: 6) {
                    ForEach(groups[page].1, id: \.self) { id in
                        let standard = PCKeyLayout.modifiers.contains(id) ?
                            PhysicalKeyEditor.name(id, windows: false) : originals.key(id).main
                        let caption = labels[id] ?? standard
                        Button {
                            typing = false
                            key = id
                            text = labels[id] ?? ""
                            failure = false
                        } label: {
                            Text(verbatim: caption.isEmpty ? "空格" : caption)
                                .lineLimit(1).minimumScaleFactor(0.65)
                                .font(.subheadline.weight(.medium))
                                .frame(maxWidth: .infinity, minHeight: 48)
                                .foregroundStyle(id == key ? palette.onAccent : palette.ink)
                                .background(id == key ? palette.accent : palette.surface, in: RoundedRectangle(cornerRadius: 9))
                                .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("keycap.\(id)").accessibilityAddTraits(id == key ? .isSelected : [])
                    }
                }
            }
            .frame(maxWidth: 580).padding(16).frame(maxWidth: .infinity)
        }
        .onAppear { text = labels[key] ?? "" }
        .onChange(of: text) { _ in failure = false }
        .onChange(of: page) { index in
            if let first = groups[index].1.first {
                key = first
                text = labels[first] ?? ""
                typing = false
            }
        }
        .background(palette.canvas.ignoresSafeArea()).tint(palette.accent)
        .navigationTitle("自定义键帽文字").navigationBarTitleDisplayMode(.inline)
    }
}
#endif
