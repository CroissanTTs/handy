#if os(iOS)
import OfficeDisplayCore
import SwiftUI

#if HANDY_ENTRY_CHECK
struct TabletWindowKey: EnvironmentKey {
    static let defaultValue = false
}

private struct TabletRailSampleKey: EnvironmentKey {
    static let defaultValue: TabletRailPage? = nil
}

struct TabletSamplesKey: EnvironmentKey {
    static let defaultValue: [TabletComputer] = []
}

extension EnvironmentValues {
    var tabletWindow: Bool {
        get { self[TabletWindowKey.self] }
        set { self[TabletWindowKey.self] = newValue }
    }

    var railSample: TabletRailPage? {
        get { self[TabletRailSampleKey.self] }
        set { self[TabletRailSampleKey.self] = newValue }
    }

    var tabletSamples: [TabletComputer] {
        get { self[TabletSamplesKey.self] }
        set { self[TabletSamplesKey.self] = newValue }
    }
}
#endif

/// Keep the initial connection separate from both settings and the live
/// desktop. Only a pairing challenge needs a visible address and code.
struct MobileConnectionTransition: View {
    @ObservedObject var remote: Remote
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }

    var body: some View {
        GeometryReader { geo in
            ScrollView {
                VStack(spacing: 20) {
                    if geo.size.height > 360 {
                        HandyMark(side: 52).padding(20)
                            .background(palette.tint, in: RoundedRectangle(cornerRadius: 25, style: .continuous))
                    }
                    Text(remote.code != nil ? "核对安全码" : remote.fileIntent ? "正在连接文件" :
                            remote.mode.displays ? "正在连接桌面" : "正在连接电脑")
                        .font(.title2.bold()).multilineTextAlignment(.center)
                    if remote.isTemporary || remote.isGuest {
                        Label("临时连接 · 不保存配对", systemImage: "hourglass").font(.subheadline)
                    }
                    if let code = remote.code {
                        VStack(spacing: 12) {
                            Text(verbatim: remote.deviceLabel()).font(.headline)
                            Text(verbatim: remote.address).font(.subheadline.monospaced())
                                .foregroundStyle(palette.muted)
                            Text(verbatim: code).font(.largeTitle.monospacedDigit().bold())
                                .textSelection(.enabled).foregroundStyle(palette.accent)
                                .accessibilityIdentifier("connection.code")
                            if remote.mode == .desktop && remote.savesBinding && !remote.fileIntent {
                                Text("请在被控电脑核对设备和安全码，并确认允许键鼠和文字输入。")
                                    .font(.callout).foregroundStyle(palette.muted)
                            }
                        }
                        .padding(20).frame(maxWidth: .infinity)
                        .background(palette.surface, in: RoundedRectangle(cornerRadius: 18))
                        .privacySensitive().measuredForLayoutCheck("transitionChallenge")
                    }
                    HStack(spacing: 10) {
                        if remote.code == nil { ProgressView().tint(palette.accent) }
                        Text(remote.connectionNotice).foregroundStyle(palette.muted)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .font(.callout)
                    Button { remote.disconnect() } label: {
                        Text("取消").font(.body.weight(.medium))
                            .frame(minWidth: 124, minHeight: 48)
                            .background(palette.surface, in: Capsule())
                            .overlay(Capsule().strokeBorder(palette.border)).contentShape(Capsule())
                    }
                    .buttonStyle(.plain).accessibilityIdentifier("connection.cancel")
                    .measuredForLayoutCheck("transitionCancel")
                }
                .multilineTextAlignment(.center)
                .frame(maxWidth: 440).padding(24)
                .frame(maxWidth: .infinity, minHeight: geo.size.height)
            }
        }
        .foregroundStyle(palette.ink).background(palette.canvas.ignoresSafeArea())
        .modifier(HandyReveal())
        .accessibilityIdentifier("connection.progress")
    }
}

/// Fit the actual window, including Slide Over and a live keyboard resize.
struct TabletHomeLayout {
    let window: CGSize
    let railWidth, margin, pictureWidth, directoryWidth: CGFloat
    let portrait: Bool

    // Only secondary editors require enough room for a simultaneous sidebar.
    init?(_ size: CGSize, largeType: Bool, bottomInset: CGFloat = 0) {
        guard size.width >= 736, size.height + bottomInset >= 520, !largeType else { return nil }
        self.init(directory: size, largeType: false, bottomInset: bottomInset)
    }

    // A narrow window keeps the same device list and pushes its detail page.
    // The keyboard's bottom inset must not switch the navigation hierarchy.
    init(directory size: CGSize, largeType: Bool, bottomInset: CGFloat = 0) {
        let height = size.height + bottomInset
        window = size
        let shortLandscape = height >= 260 && height < 440
        portrait = size.width <= height || size.width < (shortLandscape ? 600 : 736) || largeType
        // The narrower navigation rail is still used by the file and shortcut editors.
        railWidth = size.width < 800 ? 168 : portrait ? 180 : 192
        directoryWidth = portrait ? size.width : min(356, max(270, (size.width * 0.29).rounded()))
        margin = size.width < 800 ? 20 : 32
        let usable = size.width - (portrait ? 0 : directoryWidth) - 2 * margin
        pictureWidth = max(88, min(usable * 0.8, height < 640 ? 190 : height < 740 ? 238 : 308))
    }
}

struct TabletComputer: Identifiable {
    let row: ComputerRow
    let profile: PCDeviceProfile
    let look: PCDeviceLook?
    let lastSession: Date?

    var id: String { row.host }
    var displayTitle: String?
    var presence: PCDesktopPresence?
    func observing(_ value: PCDesktopPresence?) -> Self {
        var item = self
        item.presence = value ?? presence
        return item
    }

    var title: String {
        displayTitle ?? DeviceLabel.name(host: id, profile: profile, kind: look?.kind.title, saved: row.saved)
    }

    static func named(_ computers: [Self]) -> [Self] {
        let labels = DeviceLabel.directory(Dictionary(uniqueKeysWithValues: computers.map { ($0.id, $0.title) }))
        return computers.map { item in
            var result = item
            result.displayTitle = labels[item.id]
            return result
        }
    }
    func badge(_ palette: HandyPalette, connection: PCMode?) -> DeviceStatusBadge {
        DeviceStatusBadge(palette: palette, presence: presence, saved: row.saved, nearby: row.nearby,
                          connectedMode: connection)
    }

    func matches(_ query: String) -> Bool {
        query.isEmpty || [row.host, title, profile.name, profile.alias, look?.kind.title]
            .contains { $0?.localizedCaseInsensitiveContains(query) == true }
    }
}

enum TabletDeviceFilter: String, CaseIterable {
    case all = "全部设备"
    case paired = "已配对"
    case pinned = "已固定"

    func includes(_ row: ComputerRow) -> Bool {
        switch self {
        case .all: return true
        case .paired: return row.saved
        case .pinned: return row.preferred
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

/// In landscape this is the leading pane. In portrait the same list takes
/// the full window. Only the list scrolls, keeping Add Computer in reach.
struct TabletDirectory<Shared: View>: View {
    let palette: HandyPalette
    let computers: [TabletComputer]
    let directory: DirectoryPresence
    let selected: String?
    let portrait: Bool
    let height: CGFloat
    @Binding var query: String
    @Binding var filter: TabletDeviceFilter
    let hasShared: Bool
    let canRefresh: Bool
    let refreshing: Bool
    let refresh: () -> Void
    let choose: (String) -> Void
    let settings: () -> Void
    let add: () -> Void
    let activity: (String) -> PCMode?
    @ViewBuilder let shared: () -> Shared
    @FocusState private var editing: Bool
    @Environment(\.accessibilityReduceMotion) private var reduced
    @Environment(\.dynamicTypeSize) private var type

    var body: some View {
        let term = query.trimmingCharacters(in: .whitespacesAndNewlines)
        let visible = computers.filter { filter.includes($0.row) && $0.matches(term) }
        return VStack(alignment: .leading, spacing: 0) {
            if !compact {
                HStack(spacing: 10) {
                    HandyMark(side: 30)
                    Text("我的电脑").font(.title2.bold()).lineLimit(1).minimumScaleFactor(0.75)
                    Spacer(minLength: 2)
                    settingsButton
                }
                .padding(.leading, 6).padding(.top, 16).padding(.bottom, 12)
                .measuredForLayoutCheck("tabletHeading")
            }

            HStack(spacing: 6) {
                searchField
                if compact { settingsButton }
            }
            HStack(spacing: 4) {
                Menu {
                    Picker("筛选设备", selection: $filter) {
                        ForEach(TabletDeviceFilter.allCases, id: \.self) { scope in
                            Text(scope.rawValue).tag(scope)
                        }
                    }
                } label: {
                    HStack(spacing: 6) {
                        Text(filter.rawValue).font(.subheadline.weight(.medium))
                        Text("\(visible.count)").font(.caption.monospacedDigit())
                        Image(systemName: "chevron.down").font(.caption2.bold())
                    }.frame(minHeight: 44).contentShape(Rectangle())
                }
                .accessibilityIdentifier("connection.tablet.scope")
                .accessibilityLabel("筛选设备").accessibilityValue(Text(filter.rawValue))
                .measuredForLayoutCheck("tabletFilter")
                Spacer(minLength: 4)
                Button(action: refresh) {
                    Group {
                        if refreshing {
                            ProgressView().controlSize(.small)
                        } else {
                            Image(systemName: "arrow.clockwise")
                        }
                    }
                    .frame(width: 44, height: 44).contentShape(Rectangle())
                }
                .disabled(!canRefresh || refreshing)
                .opacity(canRefresh || refreshing ? 1 : 0.45)
                .accessibilityLabel(refreshing ? "正在刷新设备状态" : "刷新已知设备状态")
                .accessibilityIdentifier("connection.refreshStatus")
                .measuredForLayoutCheck("tabletRefresh")
            }
            .padding(.leading, 8).padding(.vertical, 4).foregroundStyle(palette.muted)

            ScrollView {
                VStack(alignment: .leading, spacing: 6) {
                    ForEach(visible) { item in
                        DirectoryValue(reading: directory.reading(item.id)) { value in
                            computer(item.observing(value))
                        }
                    }
                    if visible.isEmpty && !hasShared {
                        VStack(spacing: 10) {
                            Image(systemName: term.isEmpty ? "display" : "magnifyingglass").font(.largeTitle)
                            Text(term.isEmpty && filter == .all ? "还没有电脑" : "没有符合条件的电脑")
                                .font(.headline).multilineTextAlignment(.center)
                            if !term.isEmpty || filter != .all {
                                Button("显示全部电脑") { query = ""; filter = .all }
                                    .foregroundStyle(palette.accent).frame(minHeight: 44)
                            }
                        }
                        .foregroundStyle(palette.muted).frame(maxWidth: .infinity)
                        .padding(.vertical, 32)
                    }
                    shared()
                    if !pinnedAdd { addButton }
                }
                .padding(.vertical, 2)
                .frame(maxWidth: .infinity, alignment: .leading)
                .measuredForLayoutCheck("tabletTable")
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .measuredForLayoutCheck("tabletScroll")

            if pinnedAdd { addButton }
        }
        .padding(.horizontal, portrait ? 22 : 14)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(palette.rail)
        .buttonStyle(.plain)
        .measuredForLayoutCheck("tabletRail")
    }

    // Keep the same text field when the keyboard shrinks a split window.
    // Let the footer scroll with the list if it would cover the first result.
    private var compact: Bool { height < (type.isAccessibilitySize ? 460 : 344) }

    private var pinnedAdd: Bool { height >= (type.isAccessibilitySize ? 460 : 280) }

    private var settingsButton: some View {
        Button(action: settings) {
            Image(systemName: "gearshape").font(.title3)
                .frame(width: 44, height: 44).contentShape(Rectangle())
        }
        .accessibilityLabel("设置").accessibilityIdentifier("home.settings")
        .measuredForLayoutCheck("tabletSettings")
    }

    private var addButton: some View {
        Button {
            editing = false
            add()
        } label: {
            Label("添加电脑", systemImage: "plus")
                .font(.body.weight(.semibold))
                .frame(maxWidth: .infinity, minHeight: 48)
                .foregroundStyle(palette.accent)
                .background(palette.surface, in: RoundedRectangle(cornerRadius: 12))
                .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(palette.controlStroke))
                .contentShape(Rectangle())
        }
        .accessibilityIdentifier("connection.add")
        .measuredForLayoutCheck("homeAdd")
        .padding(.vertical, 16)
    }

    private var searchField: some View {
        HStack(spacing: 8) {
            Image(systemName: "magnifyingglass").accessibilityHidden(true)
            TextField("搜索电脑", text: $query)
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
                }.accessibilityLabel("清除搜索")
            }
        }
        .foregroundStyle(palette.muted).padding(.leading, 12).padding(.trailing, 4)
        .background(palette.surface, in: RoundedRectangle(cornerRadius: 11))
        .overlay(RoundedRectangle(cornerRadius: 11).strokeBorder(palette.border))
        .measuredForLayoutCheck("tabletSearch")
    }

    private func computer(_ item: TabletComputer) -> some View {
        let active = selected == item.id && !portrait
        let live = activity(item.id)
        let badge = item.badge(palette, connection: live)
        return Button {
            editing = false
            choose(item.id)
        } label: {
            HStack(spacing: 10) {
                if !type.isAccessibilitySize {
                    DeviceIllustration(look: item.look, width: portrait ? 72 : 54)
                }
                VStack(alignment: .leading, spacing: 5) {
                    Text(verbatim: item.title).font(.body.weight(.semibold))
                        .lineLimit(type.isAccessibilitySize ? 3 : 1).truncationMode(.middle)
                    badge.font(.caption)
                }.frame(maxWidth: .infinity, alignment: .leading)
                if item.row.preferred {
                    Image(systemName: "pin.fill").font(.caption).foregroundStyle(palette.accent)
                        .accessibilityLabel("已固定")
                }
                if portrait {
                    Image(systemName: "chevron.right").font(.footnote.weight(.medium)).foregroundStyle(palette.muted)
                }
            }
            .padding(.horizontal, 12).padding(.vertical, 10)
            .frame(maxWidth: .infinity, minHeight: portrait ? 84 : 72, alignment: .leading)
            .contentShape(Rectangle())
            .background {
                RoundedRectangle(cornerRadius: 12).fill(active ? palette.tint : portrait ? palette.surface : .clear)
                    .animation(HandyMotion.selection(reduced), value: active)
            }
            .overlay(alignment: .leading) {
                Capsule().fill(palette.accent).frame(width: 3, height: 26)
                    .opacity(active ? 1 : 0)
                    .animation(HandyMotion.selection(reduced), value: active)
                    .allowsHitTesting(false)
            }
        }
        .accessibilityLabel(Text(verbatim: item.title)).accessibilityValue(Text(verbatim: badge.label))
        .accessibilityAddTraits(active ? .isSelected : [])
        .accessibilityIdentifier("connection.tabletComputer")
        .privacySensitive()
        .measuredForLayoutCheck(active ? "tabletSelected" : "tabletComputer")
    }
}

enum TabletDevicePage {
    case detail, options, network, advanced, reauthorize, remove
}

struct TabletDeviceAction: View {
    let title: String
    let icon: String
    let id: String
    var danger = false
    let action: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = HandyPalette(scheme: scheme)
        let color = danger ? palette.warning : palette.accent
        Button(action: action) {
            VStack(spacing: 10) {
                Image(systemName: icon).font(.system(size: 20, weight: .medium))
                    .foregroundStyle(color).frame(width: 44, height: 44)
                    .background(danger ? color.opacity(0.10) : palette.tint,
                                in: RoundedRectangle(cornerRadius: 13, style: .continuous))
                Text(verbatim: title).font(.subheadline.weight(.medium))
                    .foregroundStyle(danger ? color : palette.ink).multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, 4).padding(.vertical, 14)
            .frame(maxWidth: .infinity, minHeight: 112)
            .background(palette.surface, in: RoundedRectangle(cornerRadius: 17, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 17).strokeBorder(palette.border))
            .contentShape(Rectangle())
        }
        .buttonStyle(HandyActionPress()).accessibilityIdentifier(id).measuredForLayoutCheck(id)
    }
}

/// All three actions address the same selected computer. There is no second
/// device chooser in Files and no mode picker changing the primary action.
struct TabletDestination<More: View, Status: View>: View {
    let layout: TabletHomeLayout
    let palette: HandyPalette
    @ObservedObject var remote: Remote
    let item: TabletComputer
    let desktopMode: PCMode?
    let open: () -> Void
    let control: () -> Void
    @ViewBuilder let more: () -> More
    @ViewBuilder let status: () -> Status
    @State var page = TabletDevicePage.detail
    @Environment(\.dynamicTypeSize) private var type

    var body: some View {
        VStack(spacing: 0) {
            heading
            ScrollView {
                VStack(spacing: short ? 12 : 20) {
                    if remote.certificateChange != nil || page == .advanced {
                        status()
                    } else if page == .options {
                        deviceOptions
                    } else if page == .reauthorize {
                        renewPairing
                    } else if page == .remove {
                        removePairing
                    } else if page == .network {
                        direct
                    } else {
                        identity
                        if !item.row.saved || remote.invitation != nil {
                            Text(verbatim: item.id).font(.callout.monospacedDigit())
                                .foregroundStyle(palette.muted).privacySensitive()
                                .accessibilityIdentifier("connection.host")
                        }
                        if remote.invitation != nil {
                            HStack {
                                Label("将核对二维码证书", systemImage: "qrcode")
                                Button("取消二维码") { remote.clearInvitation() }.frame(minHeight: 44)
                            }.font(.subheadline)
                        }
                        actions
                        if item.row.saved, item.presence == .unsupported, desktopMode == nil {
                            Text("这台电脑未提供状态查询，仍可尝试连接。请更新电脑上的 Handy 并使用常规接收。")
                                .font(.callout).foregroundStyle(palette.muted)
                                .fixedSize(horizontal: false, vertical: true)
                                .accessibilityIdentifier("connection.statusUnavailable")
                        }
                        if let message = remote.tabletMessage {
                            Text(verbatim: message).font(.callout).foregroundStyle(palette.muted)
                                .fixedSize(horizontal: false, vertical: true)
                                .accessibilityIdentifier("connection.feedback")
                        }
                        if remote.canRequestPairing {
                            Button("重新请求授权") { remote.requestPairingAgain() }
                                .accessibilityIdentifier("connection.renew").frame(minHeight: 44)
                        }
                    }
                }
                .frame(maxWidth: page == .options ? 620 : 520)
                .padding(.horizontal, layout.margin)
                .padding(.top, layout.window.height > 740 ? 32 : 8)
                .padding(.bottom, 28)
                .frame(maxWidth: .infinity)
            }
            .modifier(HandyReveal()).id(page)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .background(palette.canvas)
        .measuredForLayoutCheck("tabletDetail")
    }

    private var heading: some View {
        HStack(spacing: 6) {
            if layout.portrait || page != .detail {
                Button {
                    switch page {
                    case .detail: remote.tabletDetailVisible = false
                    case .options: page = .detail
                    case .advanced, .network, .reauthorize, .remove: page = .options
                    }
                } label: {
                    Label(page == .detail ? "我的电脑" : "返回", systemImage: "chevron.left")
                        .lineLimit(1).frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
                }
                .accessibilityIdentifier("connection.back")
                .measuredForLayoutCheck("tabletBack")
            } else {
                Text("设备详情").font(.headline).foregroundStyle(palette.muted)
            }
            Spacer(minLength: 0)
            if page == .detail {
                Button { remote.togglePreferredHost() } label: {
                    Image(systemName: remote.isPreferred ? "pin.fill" : "pin")
                        .frame(width: 44, height: 44).contentShape(Rectangle())
                }
                .accessibilityLabel(remote.isPreferred ? "取消固定" : "固定这台电脑")
                .accessibilityIdentifier("connection.pinHost").measuredForLayoutCheck("homePin")
                Button { page = .options } label: {
                    Image(systemName: "ellipsis.circle").font(.title3)
                        .frame(width: 44, height: 44).contentShape(Rectangle())
                }
                .accessibilityIdentifier("names.more").accessibilityLabel("设备选项")
                .measuredForLayoutCheck("tabletOptions")
            } else {
                Text(verbatim: item.title).font(.subheadline.weight(.medium))
                    .lineLimit(1).truncationMode(.middle).foregroundStyle(palette.muted).privacySensitive()
            }
        }
        .buttonStyle(.plain).foregroundStyle(palette.accent)
        .padding(.horizontal, max(12, layout.margin - 6)).padding(.vertical, short ? 4 : 12)
    }

    private var deviceOptions: some View {
        let available = layout.window.width - (layout.portrait ? 0 : layout.directoryWidth) - 2 * layout.margin
        let count = type.isAccessibilitySize ? (available < 340 ? 1 : 2) :
            (available >= 452 ? 4 : available >= 342 ? 3 : 2)
        return VStack(alignment: .leading, spacing: 22) {
            Text("设备选项").font(.title2.bold())
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 12), count: count), spacing: 12) {
                more()
                TabletDeviceAction(title: "连接方式", icon: "network",
                                   id: "connection.network") { page = .network }
                TabletDeviceAction(title: "邀请与诊断", icon: "stethoscope", id: "connection.advanced") {
                    page = .advanced
                }
                if item.row.saved {
                    TabletDeviceAction(title: "重新授权", icon: "checkmark.shield", id: "connection.reauthorize") {
                        page = .reauthorize
                    }
                    TabletDeviceAction(title: "移除配对", icon: "trash", id: "connection.remove", danger: true) {
                        page = .remove
                    }
                }
            }
            .measuredForLayoutCheck("tabletOptionsGrid")
        }
    }

    private var renewPairing: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text("重新授权").font(.title2.bold())
            Text("仅在原配对失效或需要增加权限时使用。正常连接无需重复授权。")
                .foregroundStyle(palette.muted).fixedSize(horizontal: false, vertical: true)
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 12),
                                     count: type.isAccessibilitySize ? 1 : 2), spacing: 12) {
                TabletDeviceAction(title: "桌面控制", icon: "display", id: "connection.renewDesktop") {
                    renew(files: false)
                }
                TabletDeviceAction(title: "文件传输", icon: "folder", id: "connection.renewFiles") {
                    renew(files: true)
                }
            }
        }
    }

    private func renew(files: Bool) {
        guard remote.selectedHost == item.id, remote.isListed, !remote.busy, remote.fileTarget == nil else { return }
        if !files { remote.mode = .desktop }
        remote.connect(renew: true, files: files)
    }

    private var removePairing: some View {
        VStack(spacing: 16) {
            Image(systemName: "trash").font(.title).foregroundStyle(palette.warning)
                .frame(width: 66, height: 66).background(palette.warning.opacity(0.11), in: Circle())
            Text("移除这台电脑的配对？").font(.title2.bold())
            Text(verbatim: item.title).font(.headline).privacySensitive()
            Text("这会移除本机保存的配对记录。下次连接需要在电脑上重新授权。")
                .foregroundStyle(palette.muted).fixedSize(horizontal: false, vertical: true)
            Button(role: .destructive) {
                guard remote.selectedHost == item.id, remote.isListed, !remote.busy else { return }
                page = .detail
                remote.forget()
            } label: {
                Text("确认移除").font(.headline).frame(maxWidth: .infinity, minHeight: 50)
                    .foregroundStyle(palette.warning)
                    .background(palette.warning.opacity(0.12), in: RoundedRectangle(cornerRadius: 14))
            }
            .accessibilityIdentifier("connection.confirmRemove").measuredForLayoutCheck("tabletConfirmRemove")
            Button("取消") { page = .options }.frame(minHeight: 44).foregroundStyle(palette.accent)
        }
        .buttonStyle(.plain).multilineTextAlignment(.center)
        .padding(24).frame(maxWidth: 410)
        .background(palette.surface, in: RoundedRectangle(cornerRadius: 24, style: .continuous))
    }

    private var short: Bool { layout.window.height < 440 }

    private var identity: some View {
        Group {
            if short {
                HStack(spacing: 16) {
                    DeviceIllustration(look: item.look, width: 90).measuredForLayoutCheck("tabletPicture")
                    VStack(alignment: .leading, spacing: 4) { identityText }
                }
            } else {
                fullIdentity
            }
        }
        .frame(maxWidth: .infinity)
        .measuredForLayoutCheck("tabletHero")
    }

    private var fullIdentity: some View {
        VStack(spacing: 10) {
            DeviceIllustration(look: item.look, width: layout.pictureWidth)
                .measuredForLayoutCheck("tabletPicture")
                .background {
                    TabletDots(color: palette.muted.opacity(0.24))
                        .mask(RadialGradient(colors: [.black, .clear], center: .center, startRadius: 44,
                                             endRadius: layout.pictureWidth * 0.66))
                        .padding(-20)
                }
                .padding(.bottom, 12)
            identityText
        }
    }

    @ViewBuilder private var identityText: some View {
        Text(verbatim: item.title)
            .font(short ? .title3.bold() : .largeTitle.bold()).multilineTextAlignment(short ? .leading : .center)
            .lineLimit(2).minimumScaleFactor(0.76).privacySensitive()
            .accessibilityIdentifier("connection.tabletTitle")
            .measuredForLayoutCheck("tabletTitle")
        HStack(spacing: 6) {
            item.badge(palette, connection: desktopMode)
            if let kind = item.look?.kind.title, kind != item.title {
                Text(verbatim: "· " + kind)
            }
        }
        .font(.subheadline).foregroundStyle(palette.muted).lineLimit(2)
        if item.profile.denied || item.profile.pending {
            Text(item.profile.denied ? "对方未接受改名" : "改名待确认")
                .font(.caption).foregroundStyle(palette.muted)
        }
    }

    private var actions: some View {
        VStack(spacing: 12) {
            Button {
                guard remote.selectedHost == item.id else { return }
                open()
            } label: {
                Label(desktopMode != nil ? "切回桌面" : "连接桌面", systemImage: "display")
                    .font(.headline)
                    .frame(maxWidth: .infinity, minHeight: 56)
                    .foregroundStyle(palette.onAccent)
                    .background(palette.accent, in: RoundedRectangle(cornerRadius: 14))
                    .contentShape(Rectangle())
            }.accessibilityIdentifier("connection.connect").measuredForLayoutCheck("homeConnect")
            #if HANDY_ENTRY_CHECK && targetEnvironment(macCatalyst)
            .measuredForLayoutCheck(desktopMode == .view ? "sessionsViewOnly" : "sessionsDisplay")
            #endif
            if type.isAccessibilitySize || layout.window.width < 365 {
                VStack(spacing: 10) { secondary }
            } else {
                HStack(spacing: 12) { secondary }
            }
        }
        .buttonStyle(HandyActionPress())
        .frame(maxWidth: 440)
    }

    @ViewBuilder private var secondary: some View {
        Button {
            guard remote.selectedHost == item.id else { return }
            control()
        } label: { task("鼠标与键盘", "computermouse") }
            .accessibilityIdentifier("connection.mouse").accessibilityHint("仅控制，不接收画面")
            .measuredForLayoutCheck("homeMouse")
        files
    }

    private var files: some View {
        Button {
            guard remote.selectedHost == item.id else { return }
            remote.connect(files: true)
        } label: { task("文件传输", "folder") }
            .accessibilityIdentifier("connection.files").measuredForLayoutCheck("homeFiles")
    }

    private func task(_ title: String, _ symbol: String) -> some View {
        Label(title, systemImage: symbol).font(.body.weight(.medium))
            .lineLimit(2).minimumScaleFactor(0.82)
            .padding(.horizontal, 4).frame(maxWidth: .infinity, minHeight: 52)
            .background(palette.surface, in: RoundedRectangle(cornerRadius: 13))
            .overlay(RoundedRectangle(cornerRadius: 13).strokeBorder(palette.controlStroke))
            .contentShape(Rectangle())
    }

    private var direct: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("连接方式", systemImage: "network").font(.title2.bold())
            Text(verbatim: item.id).font(.callout.monospacedDigit())
                .foregroundStyle(palette.muted).privacySensitive().accessibilityIdentifier("connection.host")
            Divider()
            Toggle("优先直连", isOn: $remote.preferDirect)
                .disabled(!remote.supportsDirect)
                .accessibilityIdentifier("connection.preferDirect")
                .frame(minHeight: 44)
            if !remote.supportsDirect {
                Text("局域网电脑名和内网地址可选直连，此地址使用系统网络。")
                    .font(.caption).foregroundStyle(palette.muted)
            } else if remote.preferDirect {
                Text("优先跳过系统代理。使用 Tailscale 时仍需保持连接，换地址或退出后恢复默认。")
                    .font(.caption).foregroundStyle(palette.muted)
            } else {
                Text("内网电脑受系统代理影响时可尝试开启。不会关闭 Tailscale 或更改系统设置。")
                    .font(.callout).foregroundStyle(palette.muted)
            }
        }
        .padding(20).frame(maxWidth: 440, alignment: .leading)
        .background(palette.surface, in: RoundedRectangle(cornerRadius: 18))
        .measuredForLayoutCheck("tabletDirect")
    }
}
#endif
