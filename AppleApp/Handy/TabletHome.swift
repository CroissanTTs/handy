#if os(iOS)
import OfficeDisplayCore
import SwiftUI

#if HANDY_ENTRY_CHECK
struct TabletSamplesKey: EnvironmentKey {
    static let defaultValue: [TabletComputer] = []
}

extension EnvironmentValues {
    var tabletSamples: [TabletComputer] {
        get { self[TabletSamplesKey.self] }
        set { self[TabletSamplesKey.self] = newValue }
    }
}
#endif

/// Fit the actual window, including Slide Over and a live keyboard resize.
struct TabletHomeLayout {
    let window: CGSize
    let railWidth, margin, pictureWidth: CGFloat
    let portrait, showKind: Bool
    let kindWidth, statusWidth, dateWidth: CGFloat

    init?(_ size: CGSize, largeType: Bool, bottomInset: CGFloat = 0) {
        let height = size.height + bottomInset
        guard size.width >= 736, height >= 520, !largeType else { return nil }
        window = size
        portrait = size.width <= height || size.width < 944
        railWidth = size.width < 800 ? 168 : portrait ? 180 : 192
        margin = size.width < 800 ? 24 : 32
        let usable = min(size.width - railWidth, 1160) - 2 * margin
        showKind = !portrait && usable >= 680
        pictureWidth = portrait ? min(444, usable * 0.76) : min(404, usable * 0.38, usable - 428)
        kindWidth = usable * 0.23
        statusWidth = portrait ? 86 : usable * 0.17
        dateWidth = portrait ? 120 : usable * 0.155
    }
}

struct TabletComputer: Identifiable {
    let row: ComputerRow
    let profile: PCDeviceProfile
    let look: PCDeviceLook?
    let lastSession: Date?

    var id: String { row.host }
    var displayTitle: String?
    var title: String {
        displayTitle ?? DeviceLabel.name(host: id, profile: profile, kind: look?.kind.title, saved: row.saved)
    }

    static func named(_ computers: [Self]) -> [Self] {
        let labels = Dictionary(uniqueKeysWithValues: computers.map { ($0.id, $0.title) })
        return computers.map { item in
            var result = item
            result.displayTitle = DeviceLabel.distinguish(item.title, host: item.id, candidates: Array(labels.keys)) {
                labels[$0] ?? ""
            }
            return result
        }
    }
    var status: String { row.nearby ? "附近发现" : row.saved ? "已配对" : "待核对" }

    func matches(_ query: String) -> Bool {
        query.isEmpty || [row.host, title, profile.name, profile.alias, look?.kind.title]
            .contains { $0?.localizedCaseInsensitiveContains(query) == true }
    }
}

enum TabletDeviceFilter: String, CaseIterable {
    case all = "全部设备"
    case paired = "已配对"
    case pinned = "已固定"
    case nearby = "附近发现"

    func includes(_ row: ComputerRow) -> Bool {
        switch self {
        case .all: return true
        case .paired: return row.saved
        case .pinned: return row.preferred
        case .nearby: return row.nearby
        }
    }
}

struct TabletDots: View {
    let color: Color

    var body: some View {
        Canvas { context, size in
            var dots = Path()
            for x in stride(from: CGFloat(8), to: size.width, by: 16) {
                for y in stride(from: CGFloat(8), to: size.height, by: 16) {
                    dots.addEllipse(in: CGRect(x: x, y: y, width: 1.4, height: 1.4))
                }
            }
            context.fill(dots, with: .color(color))
        }
        .accessibilityHidden(true).allowsHitTesting(false)
    }
}

extension HandyPalette {
    var deviceBackground: Color { color(0x252629, 0xf6f4f0) }
    var controlStroke: Color { color(0x414245, 0xd2cfc7) }
}

struct TabletHeading: View {
    let add: () -> Void
    let palette: HandyPalette

    var body: some View {
        HStack {
            Text("我的电脑").font(.title2.bold()).measuredForLayoutCheck("tabletHeading")
            Spacer()
            Button(action: add) {
                Label("添加电脑", systemImage: "plus").font(.callout.weight(.medium))
                    .padding(.horizontal, 16).frame(minHeight: 44)
                    .background(palette.surface, in: RoundedRectangle(cornerRadius: 9))
                    .overlay(RoundedRectangle(cornerRadius: 9).strokeBorder(palette.controlStroke))
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("connection.add")
            .measuredForLayoutCheck("homeAdd")
        }
    }
}

struct TabletDestination<Actions: View>: View {
    let layout: TabletHomeLayout
    let palette: HandyPalette
    @ObservedObject var remote: Remote
    let computers: [TabletComputer]
    let open: () -> Void
    @ViewBuilder let actions: () -> Actions

    @State private var editingAddress = false
    @FocusState private var addressFocused: Bool

    private var selected: TabletComputer? {
        computers.first { $0.id == remote.selectedHost }
    }
    private var targets: [TabletComputer] {
        computers.filter { $0.row.saved || $0.row.preferred }
    }
    private var centered: Bool { layout.portrait }

    var body: some View {
        // Keep the controls in the same hierarchy while the window rotates.
        ZStack(alignment: .trailing) {
            VStack(spacing: 16) {
                if centered { picture }
                controls
            }
            .padding(.trailing, centered ? 0 : layout.pictureWidth + 16)
            if !centered { picture }
        }
        .padding(.horizontal, 24)
        .padding(.top, centered ? 40 : 20)
        .padding(.bottom, centered ? 24 : 20)
        .frame(maxWidth: .infinity, minHeight: centered ? 378 : 236)
        .background(palette.deviceBackground, in: RoundedRectangle(cornerRadius: 15, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 15, style: .continuous).strokeBorder(palette.border))
        .measuredForLayoutCheck("tabletHero")
    }

    private var picture: some View {
        DeviceIllustration(look: selected?.look, width: layout.pictureWidth)
            .measuredForLayoutCheck("tabletPicture")
            .background {
                TabletDots(color: palette.muted.opacity(0.2))
                .mask(RadialGradient(colors: [.black, .clear], center: .center,
                                     startRadius: 64, endRadius: layout.pictureWidth * 0.63))
                .padding(-16).allowsHitTesting(false).accessibilityHidden(true)
            }
    }

    private var controls: some View {
        VStack(alignment: centered ? .center : .leading, spacing: 4) {
            HStack(spacing: 6) {
                Circle().fill(selected?.row.nearby == true ? palette.online : palette.muted)
                    .frame(width: 7, height: 7).accessibilityHidden(true)
                Text(selected?.status ?? (remote.selectedHost == nil ? "尚未选择" : "待核对"))
                if selected?.row.nearby == true {
                    Text(selected?.row.saved == true ? "· 已配对" : "· 未配对")
                }
                if let look = selected?.look, selected?.profile.title != nil {
                    Text("· " + look.kind.title).lineLimit(1)
                }
            }
            .font(.subheadline).foregroundStyle(palette.muted).accessibilityElement(children: .combine)
                .lineLimit(1).minimumScaleFactor(0.8)
            selection
            address
            actions().frame(maxWidth: 376, alignment: centered ? .center : .leading).padding(.top, 8)
        }
        .frame(maxWidth: .infinity, alignment: centered ? .center : .leading)
    }

    private var title: String {
        selected?.title
            ?? (remote.selectedHost == nil ? "选择或添加电脑" : remote.isListed ? "已配对的电脑" : "电脑地址")
    }

    private var heading: some View {
        Text(verbatim: title)
            .font(centered ? .title.bold() : .largeTitle.bold()).lineLimit(1)
            .truncationMode(.middle).minimumScaleFactor(0.78).privacySensitive()
            .measuredForLayoutCheck("tabletTitle")
    }

    @ViewBuilder private var selection: some View {
        if targets.isEmpty {
            heading.frame(minHeight: 44)
        } else {
            Menu {
                ForEach(targets) { item in
                    Button { remote.selectComputer(item.id) } label: {
                        Label(item.title,
                              systemImage: item.id == remote.selectedHost ? "checkmark" : "display")
                    }
                }
            } label: {
                heading.padding(.horizontal, centered ? 24 : 0)
                    .padding(.trailing, centered ? 0 : 24)
                    .overlay(alignment: .trailing) {
                        Image(systemName: "chevron.down").font(.footnote.weight(.semibold))
                            .foregroundStyle(palette.muted)
                    }
                    .frame(minHeight: 44).contentShape(Rectangle())
            }
            .buttonStyle(.plain).tint(palette.ink)
            .accessibilityLabel("切换设备").accessibilityValue(Text(verbatim: title))
            .accessibilityIdentifier("connection.switch")
            .measuredForLayoutCheck("homeSwitch")
        }
    }

    private var address: some View {
        HStack(spacing: 8) {
            if remote.isListed && remote.invitation == nil && !editingAddress && !addressFocused {
                Button { editingAddress = true } label: {
                    Label("查看地址", systemImage: "pencil")
                        .font(.subheadline).frame(minWidth: 100, minHeight: 44)
                        .foregroundStyle(palette.muted).contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("connection.host")
                .measuredForLayoutCheck("homeHost")
            } else {
                // Size the edit area to the address up to the available width. A
                // fixed gap to the pin keeps short local addresses grouped with it.
                Text(verbatim: remote.address.isEmpty ? "IP、主机名或 Tailscale 地址" : remote.address)
                    .font(.callout.monospacedDigit()).lineLimit(1).padding(.horizontal, 4)
                    .frame(minWidth: 100, minHeight: 44).hidden().accessibilityHidden(true)
                    .overlay {
                        TextField("IP、主机名或 Tailscale 地址", text: $remote.address)
                            .font(.callout.monospacedDigit()).foregroundStyle(palette.ink)
                            .textFieldStyle(.plain).autocorrectionDisabled()
                            .textInputAutocapitalization(.never).keyboardType(.asciiCapable)
                            .multilineTextAlignment(centered ? .center : .leading)
                            .frame(minWidth: 100, minHeight: 44)
                            .privacySensitive().accessibilityLabel("电脑地址")
                            .accessibilityIdentifier("connection.host")
                            .measuredForLayoutCheck("homeHost")
                            .focused($addressFocused)
                            .onAppear { if editingAddress { addressFocused = true } }
                            .onSubmit(open)
                    }
            }
            Button { remote.togglePreferredHost() } label: {
                Label(remote.isPreferred ? "取消固定" : "固定地址",
                      systemImage: remote.isPreferred ? "pin.fill" : "pin")
                    .font(.subheadline).fixedSize().padding(.horizontal, 4)
                    .frame(minHeight: 44).contentShape(Rectangle())
            }
            .buttonStyle(.plain).foregroundStyle(palette.muted)
            .disabled(remote.selectedHost == nil)
            .handyHelp(remote.isPreferred ? "取消固定，下次打开显示最近的电脑" : "下次打开优先显示此地址")
            .accessibilityIdentifier("connection.pinHost")
            .measuredForLayoutCheck("homePin")
        }
        .onChange(of: addressFocused) { if !$0 { editingAddress = false } }
        .frame(maxWidth: 400, alignment: centered ? .center : .leading)
    }
}

struct TabletDirectory<More: View>: View {
    let layout: TabletHomeLayout
    let palette: HandyPalette
    let computers: [TabletComputer]
    let selected: String?
    @ObservedObject var search: NearbyComputerList
    @Binding var query: String
    @Binding var filter: TabletDeviceFilter
    let hasShared: Bool
    let toggleSearch: () -> Void
    let reveal: () -> Void
    let choose: (String) -> Void
    @FocusState private var editing: Bool
    @ViewBuilder let more: (ComputerRow) -> More

    private var visible: [TabletComputer] {
        let text = query.trimmingCharacters(in: .whitespacesAndNewlines)
        return computers.filter { filter.includes($0.row) && $0.matches(text) }
    }

    var body: some View {
        let devices = visible
        VStack(alignment: .leading, spacing: 0) {
            tools(count: devices.count).padding(.bottom, 12)
            if !search.message.isEmpty {
                Text(search.message).foregroundStyle(palette.muted).font(.callout)
                    .padding(.vertical, 8)
            }
            if !devices.isEmpty {
                headings
                ForEach(devices) { item in
                    computer(item)
                    if item.id != devices.last?.id {
                        Rectangle().fill(palette.border).frame(height: 0.5)
                            .padding(.horizontal, 12).accessibilityHidden(true)
                    }
                }
            } else if !hasShared {
                Text(search.searching ? "正在查找附近的电脑…" :
                        computers.isEmpty && query.isEmpty && filter == .all
                        ? "还没有电脑。点「添加电脑」查找附近设备或输入地址。"
                        : "没有匹配的设备。请更换关键词或重置筛选。")
                    .foregroundStyle(palette.muted).font(.callout)
                    .frame(maxWidth: .infinity).padding(.vertical, 24)
            }
        }
        .measuredForLayoutCheck("tabletTable")
        // Keeping just the field above the keyboard can still obscure all
        // matches after rotation. Bring the first result into view as well.
        .onChange(of: editing) { active in if active { reveal() } }
        .onChange(of: layout.window) { _ in if editing { reveal() } }
    }

    private func tools(count: Int) -> some View {
        HStack(spacing: 8) {
            Text("设备列表").font(.headline).fixedSize()
            Text("\(count)").font(.callout).foregroundStyle(palette.muted)
            Spacer(minLength: 0)
            HStack(spacing: 8) {
                Image(systemName: "magnifyingglass").accessibilityHidden(true)
                TextField(layout.portrait ? "搜索设备" : "搜索名称、机型或 IP", text: $query)
                    .font(.subheadline).autocorrectionDisabled().textInputAutocapitalization(.never)
                    .textFieldStyle(.plain).foregroundStyle(palette.ink)
                    .frame(minWidth: 60, minHeight: 44).privacySensitive()
                    .accessibilityLabel("搜索名称、代号、地址或机型")
                    .focused($editing)
                    .submitLabel(.search)
                    .onSubmit { editing = false }
                    .accessibilityIdentifier("connection.filter")
                if !query.isEmpty {
                    Button { query = "" } label: {
                        Image(systemName: "xmark.circle.fill").frame(width: 44, height: 44)
                    }.buttonStyle(.plain).accessibilityLabel("清除搜索")
                }
            }
            .foregroundStyle(palette.muted).padding(.leading, 12).padding(.trailing, 4)
            .frame(maxWidth: layout.portrait ? 172 : 226)
            .overlay(RoundedRectangle(cornerRadius: 9).strokeBorder(palette.border))
            .measuredForLayoutCheck("tabletSearch")
            Button(action: toggleSearch) {
                Image(systemName: search.searching ? "stop.circle" : "arrow.clockwise")
                    .frame(width: 44, height: 44).contentShape(Rectangle())
            }
            .buttonStyle(.plain).foregroundStyle(palette.muted)
            .accessibilityLabel(search.searching ? "停止搜索" : "搜索局域网")
            .accessibilityIdentifier("connection.search")
            .measuredForLayoutCheck("tabletRefresh")
            Menu {
                Picker("筛选设备", selection: $filter) {
                    ForEach(TabletDeviceFilter.allCases, id: \.self) { scope in
                        Text(scope.rawValue).tag(scope)
                    }
                }
            } label: {
                Image(systemName: filter == .all ? "line.3.horizontal.decrease" : "line.3.horizontal.decrease.circle.fill")
                    .frame(width: 44, height: 44).contentShape(Rectangle())
            }
            .tint(filter == .all ? palette.muted : palette.accent)
            .accessibilityLabel("筛选设备").accessibilityValue(Text(filter.rawValue))
            .accessibilityIdentifier("connection.tablet.scope")
            .measuredForLayoutCheck("tabletFilter")
        }
    }

    private var headings: some View {
        HStack(spacing: 8) {
            Text("电脑名称").frame(maxWidth: .infinity, alignment: .leading)
            if layout.showKind {
                Text("设备类型").frame(width: layout.kindWidth, alignment: .leading)
                    .measuredForLayoutCheck("tabletKindHeading")
            }
            Text("状态").frame(width: layout.statusWidth, alignment: .leading)
            Text("上次连接").frame(width: layout.dateWidth, alignment: .leading)
            Color.clear.frame(width: 44, height: 1)
        }
        .foregroundStyle(palette.muted).font(.caption.weight(.medium))
        .padding(.horizontal, 12).padding(.vertical, 10)
        .accessibilityHidden(true)
    }

    private func computer(_ item: TabletComputer) -> some View {
        let active = item.id == selected
        return HStack(spacing: 8) {
            Button { editing = false; choose(item.id) } label: {
                HStack(spacing: 8) {
                    label(item).frame(maxWidth: .infinity, alignment: .leading)
                    if layout.showKind {
                        Text(item.look?.kind.title ?? "电脑").font(.subheadline)
                            .lineLimit(1).truncationMode(.middle).foregroundStyle(palette.muted)
                            .frame(width: layout.kindWidth, alignment: .leading).privacySensitive()
                    }
                    HStack(spacing: 5) {
                        Circle().fill(item.row.nearby ? palette.online : palette.muted)
                            .frame(width: 7, height: 7).accessibilityHidden(true)
                        Text(item.status).font(.subheadline).foregroundStyle(palette.muted)
                            .lineLimit(1).minimumScaleFactor(0.82)
                    }
                    .frame(width: layout.statusWidth, alignment: .leading)
                    lastUse(item).frame(width: layout.dateWidth, alignment: .leading)
                }
                .padding(.vertical, 8).frame(minHeight: 76).contentShape(Rectangle())
            }
            .buttonStyle(.plain).accessibilityAddTraits(active ? .isSelected : [])
            if item.row.saved {
                more(item.row)
            } else {
                Color.clear.frame(width: 44, height: 1).accessibilityHidden(true)
            }
        }
        .padding(.horizontal, 12)
        .background(active ? palette.deviceBackground : palette.canvas, in: RoundedRectangle(cornerRadius: 9))
    }

    private func label(_ item: TabletComputer) -> some View {
        HStack(spacing: 10) {
            DeviceIllustration(look: item.look, width: 50)
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 4) {
                    if item.row.preferred {
                        Image(systemName: "pin.fill").font(.caption).accessibilityLabel("已固定")
                    }
                    Text(verbatim: item.title).font(.body.weight(.semibold)).foregroundStyle(palette.ink)
                        .lineLimit(1).truncationMode(.middle)
                }
                if item.profile.denied {
                    Text("对方未接受改名").foregroundStyle(palette.warning)
                } else if item.profile.pending {
                    Text("改名待确认")
                } else if !item.row.saved {
                    Text(verbatim: item.id).lineLimit(1).truncationMode(.middle)
                } else if !layout.showKind, let look = item.look, item.profile.title != nil, item.title != look.kind.title {
                    Text(look.kind.title)
                } else {
                    Text(item.row.saved ? "有配对记录" : "尚未配对")
                }
            }
            .font(.caption).foregroundStyle(palette.muted)
        }
        .foregroundStyle(palette.ink).privacySensitive()
    }

    private func lastUse(_ item: TabletComputer) -> some View {
        Group {
            if let date = item.lastSession {
                if Calendar.current.isDateInToday(date) {
                    Text(date, style: .time)
                } else {
                    Text(date.formatted(.dateTime.month(.twoDigits).day(.twoDigits)))
                }
            } else {
                Text("—").accessibilityLabel("暂无记录")
            }
        }
        .font(.subheadline.monospacedDigit()).foregroundStyle(palette.muted)
        .lineLimit(1).minimumScaleFactor(0.8)
        .accessibilityLabel("上次连接")
        .accessibilityValue(item.lastSession.map { Text($0, style: .date) } ?? Text("暂无记录"))
        .privacySensitive()
    }
}
#endif
