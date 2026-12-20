import SwiftUI
import OfficeDisplayCore

enum ComputerPanel: String, Identifiable {
    case settings, shortcuts
    var id: String { rawValue }
}

#if os(macOS)
struct ComputerTools {
    let files: (() -> Void)?
    let shortcuts: () -> Void
    let settings: () -> Void
    var browsingFiles = false
    var devices: () -> Void = {}
}
#endif

struct ComputerPanelContent: View {
    let page: ComputerPanel
    @ObservedObject var remote: Remote
    let close: () -> Void
    @State private var editorID = UUID()
    #if os(macOS)
    @State private var editingShortcuts = false
    #endif
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }

    var body: some View {
        Group {
            if page == .settings {
                settings
            } else {
                shortcutEditor
            }
        }
        .background(palette.canvas).tint(palette.accent)
        #if os(macOS)
        .frame(width: 480, height: 460)
        #endif
    }

    private var shortcutEditor: some View {
        #if os(iOS)
        RemoteActions(remote: remote, token: editorID, onClose: nil, editingOnly: true)
            .navigationTitle("快捷操作").navigationBarTitleDisplayMode(.inline)
            .background(palette.canvas)
        #else
        RemoteActions(remote: remote, token: editorID, onClose: close, editingOnly: true)
        #endif
    }

    private var settings: some View {
        #if os(iOS)
        NavigationView {
            mobileSettings
                .pickerStyle(.menu)
                .background(palette.canvas)
                .navigationTitle("设置").navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .confirmationAction) {
                        Button("完成", action: close).accessibilityIdentifier("connection.done")
                    }
                }
        }
        .navigationViewStyle(.stack)
        .shortcutButtonEditor(isPresented: $editingKeys)
        .measuredForLayoutCheck("appearanceSettings")
        .preferredColorScheme(appearance.scheme)
        #else
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                if editingShortcuts {
                    MacAction(title: "返回设置", symbol: "chevron.left", id: "settings.back") {
                        editingShortcuts = false
                    }
                }
                Text(editingShortcuts ? "快捷操作" : "连接设置").font(.headline)
                Spacer()
                Button("完成", action: close)
                    .accessibilityIdentifier("connection.done")
                    .frame(minHeight: 44)
            }
            .padding(.horizontal, 20).padding(.top, 10)
            if editingShortcuts {
                RemoteActions(remote: remote, token: editorID, onClose: nil, editingOnly: true)
            } else {
                settingsForm
            }
        }
        #endif
    }

    #if os(iOS)
    @State private var keyEditor: PhysicalKeyEditor.Destination?
    @AppStorage("mobile.macClipboard") private var syncMacText = true
    @AppStorage(MobileInputPreferences.keyboardTouch) private var keyboardTouch = false
    @State private var editingKeys = false
    @AppStorage("handy.mobile.showHardware") private var physicalVisible = false
    @AppStorage(HandyMobileAppearance.key) private var appearance = HandyMobileAppearance.system
    var keyPreferences = PhysicalKeyPreferences()

    private var mobileSettings: some View {
        Form {
            Section("本机与连接") {
                DeviceNameButton(target: .local, title: "本机名称")
                Toggle("短暂断线后自动重连", isOn: Binding(get: { remote.autoReconnect },
                                                         set: remote.setAutoReconnect))
                .accessibilityIdentifier("settings.reconnect")
                Picker("界面外观", selection: $appearance) {
                    ForEach(HandyMobileAppearance.allCases, id: \.self) { option in
                        Text(option.title).tag(option)
                    }
                }
                .accessibilityIdentifier("settings.appearance")
            }
            Section("远程桌面") {
                NavigationLink {
                    pictureSettings
                } label: {
                    HStack {
                        Label("画质与流量", systemImage: "display")
                        Spacer()
                        Text(verbatim: remote.strategy.title).font(.subheadline).foregroundStyle(palette.muted)
                    }
                }
                .accessibilityIdentifier("settings.picture")
                if UIDevice.current.userInterfaceIdiom == .phone {
                    Picker("工作模式", selection: $remote.mode) {
                        ForEach(PCMode.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                    }
                }
            }
            if UIDevice.current.userInterfaceIdiom == .pad {
                Section("共享剪贴板") {
                    Toggle("将新复制的文字同步到 Mac", isOn: $syncMacText)
                        .accessibilityIdentifier("settings.macClipboard")
                    Text("只同步到当前已配对且允许共享剪贴板的 Mac，会替换其剪贴板。Handy 在后台时，回到桌面再同步。")
                        .font(.footnote).foregroundStyle(palette.muted)
                }
            }
            Section("输入与操作") {
                Toggle("键盘打开时允许操作桌面", isOn: $keyboardTouch)
                    .accessibilityIdentifier("settings.keyboardTouch")
                Text("使用系统键盘或 Handy 键盘时，仍可点按、拖动、滚动和缩放。适用于本机连接的所有电脑。")
                    .font(.footnote).foregroundStyle(palette.muted)
                Button { editingKeys = true } label: {
                    Label("快捷键设置", systemImage: "keyboard")
                }
                .accessibilityIdentifier("settings.shortcutList")
                NavigationLink { shortcutEditor } label: { Label("快捷操作", systemImage: "command") }
                    .accessibilityIdentifier("settings.shortcuts")
                NavigationLink { KeyboardSettings() } label: {
                    Label("虚拟键盘", systemImage: "keyboard")
                }.accessibilityIdentifier("settings.virtualKeyboard")
                NavigationLink { keyboardSettings } label: {
                    Label("外接键盘", systemImage: "keyboard")
                }.accessibilityIdentifier("settings.keyboard")
            }
            Section("关于") {
                HStack {
                    Label("Handy", systemImage: "info.circle")
                    Spacer()
                    if let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String,
                       let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String {
                        Text(verbatim: "\(version) (\(build))").foregroundStyle(palette.muted)
                    }
                }
            }
        }
        .handyForm()
    }

    private var pictureSettings: some View {
        Form {
            Section("默认画质") {
                Picker("画面策略", selection: Binding(get: { remote.strategy }, set: remote.setDefaultStrategy)) {
                    ForEach(PCStrategy.ordered, id: \.self) { strategy in
                        Text(verbatim: strategy.title).tag(strategy)
                    }
                }
                .pickerStyle(.menu).accessibilityIdentifier("connection.strategy")
                if let hint = remote.displayHint {
                    Text(hint).font(.caption).foregroundStyle(palette.muted)
                }
            }
            Section("流量控制") {
                Picker("码率上限", selection: Binding(get: { remote.displayRate }, set: remote.setDefaultRate)) {
                    ForEach(PCDisplayRate.allCases, id: \.self) { rate in
                        Text(verbatim: "\(rate.rawValue) kbps").tag(rate)
                    }
                }.pickerStyle(.menu).accessibilityIdentifier("connection.displayRate")
                Text("下次连接时生效。只限制画面流量，短时可能超过上限，文件传输另计。")
                    .font(.footnote).foregroundStyle(palette.muted)
            }
        }
        .pickerStyle(.menu).handyForm().background(palette.canvas)
        .navigationTitle("画质与流量").navigationBarTitleDisplayMode(.inline)
    }

    private var keyboardSettings: some View {
        Form {
            Section("按被控电脑设置键位") {
                ForEach(PhysicalKeyEditor.Destination.allCases) { target in
                    Button { keyEditor = target } label: {
                        HStack {
                            Text(verbatim: target.rawValue)
                            Spacer()
                            Text(keyPreferences[target].changed.isEmpty ? "默认" : "已自定义")
                                .font(.subheadline).foregroundStyle(palette.muted)
                            Image(systemName: "chevron.right").font(.caption)
                        }
                    }
                }
            }
            Section("转发按键") {
                Toggle("在桌面显示外接键盘开关", isOn: $physicalVisible)
                    .accessibilityIdentifier("settings.showHardware")
                Text("开启后可在桌面点「外接键」转发按键。再点「转发中」或按 ⌘. 退出。显示开关不会自动转发。")
                Text("按 ⌘V 将本机文字粘贴到当前电脑。电脑需要允许控制和共享剪贴板。")
            }
        }
        .handyForm().background(palette.canvas)
        .navigationTitle("外接键盘").navigationBarTitleDisplayMode(.inline)
        .sheet(item: $keyEditor) { destination in
            PhysicalKeyEditor(destination: destination, draft: keyPreferences[destination]) { layout in
                keyPreferences[destination] = layout
            }
        }
    }
    #else
    private var settingsForm: some View {
        Form {
            Section("设备与连接") {
                MacLoginToggle()
                DeviceNameButton(target: .local, title: "本机名称")
                MacAction(title: "快捷操作", symbol: "command", id: "settings.shortcuts") {
                    editingShortcuts = true
                }
            }
            Picker("工作模式", selection: $remote.mode) {
                ForEach(PCMode.allCases, id: \.self) { Text($0.rawValue) }
            }
            if remote.mode.displays {
                Picker("画面策略", selection: $remote.strategy) {
                    ForEach(PCStrategy.ordered, id: \.self) { strategy in
                        Text(verbatim: strategy.title).tag(strategy)
                    }
                }
                .accessibilityIdentifier("connection.strategy")
                if let hint = remote.displayHint {
                    Text(hint).font(.caption).foregroundStyle(palette.muted)
                }
                Picker("画面流量上限", selection: $remote.displayRate) {
                    ForEach(PCDisplayRate.allCases, id: \.self) { rate in
                        Text(verbatim: "\(rate.rawValue) kbps").tag(rate)
                    }
                }
                .accessibilityIdentifier("connection.displayRate")
                .handyHelp("只限制画面流量。实际速率可能短时超过上限，文件传输另计。")
            }
            Toggle("短暂断线后自动重连", isOn: $remote.autoReconnect)
            Text("画面限速不包括文件传输。优先直连仅对当前地址生效。")
                .font(.caption).foregroundStyle(palette.muted)
        }
        .handyForm()
    }
    #endif
}

/// An address can be pinned, saved and discovered independently. None of
/// these flags conveys authority to connect or to trust a new certificate.
struct ComputerRow: Identifiable {
    let host: String
    let preferred, saved, nearby: Bool
    var id: String { host }

    static func list(preferred: String?, saved: [String], nearby: [String]) -> [Self] {
        var seen = Set<String>()
        let known = Set(saved), found = Set(nearby)
        return ((preferred.map { [$0] } ?? []) + saved + nearby).compactMap { host in
            guard seen.insert(host).inserted else { return nil }
            return Self(host: host, preferred: host == preferred,
                        saved: known.contains(host), nearby: found.contains(host))
        }
    }
}

/// The idle page never opens a socket by selecting a row. All actions
/// refine or use Remote's current target, including its QR constraint.
/// Keep a refusal out of the layout of the selected computer. The optional
/// release confirmation is scoped to this exact signed refusal and expires
/// along with it when the target, host session or foreground changes.
struct DesktopOccupancyPopup: View {
    let computer: String
    let reason: PCDesktopConflict
    let mayRelease: Bool
    let cancel: () -> Void
    let retry: () -> Void
    let release: (Bool) -> Void
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var type
    @State private var confirming = false
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }

    private var explanation: String {
        if confirming { return "原控制端将退出这个桌面，配对仍会保留。若使用者已更换，操作会取消。" }
        switch reason {
        case .active: return "另一台设备正在控制这台电脑。"
        case .paused: return "另一台设备在后台保留了这个桌面。"
        case .controller: return "另一台设备正在使用键盘和鼠标。"
        case .approval: return "电脑正在处理另一个连接请求。"
        case .temporary: return "电脑正在进行临时访问。"
        case .transfer: return "正在传输文件，请稍后重试。"
        case .transition: return "电脑正在切换连接，请稍后重试。"
        case .unspecified: return "这台电脑目前正忙，请稍后重新连接。"
        }
    }

    private func action(_ title: String, id: String, primary: Bool = false, danger: Bool = false,
                        perform: @escaping () -> Void) -> some View {
        Button(action: perform) {
            Text(title).font(.body.weight(.medium)).multilineTextAlignment(.center)
                .foregroundStyle(primary ? palette.onAccent : danger ? palette.warning : palette.ink)
                .frame(maxWidth: .infinity, minHeight: 46)
                .background(primary ? palette.accent : palette.rail, in: RoundedRectangle(cornerRadius: 12))
                .contentShape(Rectangle())
        }.buttonStyle(.plain).accessibilityIdentifier(id)
    }

    private var card: some View {
        VStack(spacing: 0) {
            Image(systemName: confirming ? "exclamationmark.triangle" : "desktopcomputer")
                .font(.system(size: 23, weight: .medium)).foregroundStyle(palette.accent)
                .frame(width: 54, height: 54).background(palette.tint, in: Circle())
            Text(confirming ? "断开原来的桌面连接？" : "设备使用中")
                .font(.title3.bold()).foregroundStyle(palette.ink).padding(.top, 14)
            Text(verbatim: computer).font(.headline).foregroundStyle(palette.ink)
                .lineLimit(2).truncationMode(.middle).privacySensitive().padding(.top, 6)
            Text(explanation).font(.subheadline).foregroundStyle(palette.muted)
                .fixedSize(horizontal: false, vertical: true).padding(.top, 8).padding(.bottom, 20)
            VStack(spacing: 10) {
                if confirming && mayRelease {
                    action("断开并连接", id: "connection.replaceDesktop", primary: true) { release(true) }
                    action("仅断开", id: "connection.releaseOnly", danger: true) { release(false) }
                } else {
                    action("重新连接", id: "connection.retryDesktop", primary: true, perform: retry)
                    if mayRelease {
                        action("断开原桌面…", id: "connection.releaseDesktop", danger: true) { confirming = true }
                    }
                }
            }
        }
        .multilineTextAlignment(.center).padding(24)
    }

    var body: some View {
        GeometryReader { area in
            ZStack {
                Color.black.opacity(0.38).ignoresSafeArea().contentShape(Rectangle())
                    .onTapGesture(perform: cancel).accessibilityHidden(true)
                Group {
                    if area.size.height < 425 || type > .xLarge {
                        ScrollView { card }.frame(maxHeight: min(528, max(100, area.size.height - 32)))
                    } else { card }
                }
                .frame(maxWidth: min(372, max(240, area.size.width - 28)))
                .background(palette.surface, in: RoundedRectangle(cornerRadius: 24, style: .continuous))
                .overlay(alignment: .topTrailing) {
                    Button(action: cancel) {
                        Image(systemName: "xmark").font(.body.weight(.medium)).foregroundStyle(palette.muted)
                            .frame(width: 44, height: 44).contentShape(Rectangle())
                    }
                    .buttonStyle(.plain).accessibilityLabel("取消").accessibilityIdentifier("connection.dismissOccupancy")
                    .padding(6)
                }
                .shadow(color: .black.opacity(0.18), radius: 22, y: 10)
                .measuredForLayoutCheck("occupancyCard")
            }
            .frame(width: area.size.width, height: area.size.height)
            .accessibilityElement(children: .contain)
            .accessibilityAddTraits(.isModal)
            .accessibilityAction(.escape, cancel)
            .accessibilityIdentifier("connection.occupancy")
        }
    }
}

struct ComputerHome<Status: View>: View {
    @ObservedObject var remote: Remote
    @Binding var panel: ComputerPanel?
    @Binding var forget: Bool
    var browsingFiles = false
    @Environment(\.handySessions) private var workspace
    @State private var editingAddress = false
    @FocusState private var addressFocused: Bool
    @State private var details: ComputerRow?
    @State private var picture: Remote.PictureSelection?
    @State private var pictureUnavailable = false

    private func showPicture(_ row: ComputerRow) {
        picture = remote.pictureSelection(for: row.host)
        pictureUnavailable = picture == nil
    }

    var add: () -> Void
    var open: () -> Void
    @ViewBuilder var status: () -> Status
    @StateObject private var search = NearbyComputerList()
    @ObservedObject private var book = DeviceNameBook.shared
    @State private var nameEditor: DeviceNameSelection?
    @State private var query = ""
    @State private var filtering = false
    @Environment(\.colorScheme) private var scheme
    #if os(macOS)
    @Environment(\.openWindow) private var openWindow
    @Environment(\.computerNavigation) private var navigation
    @State private var tileHelp = false
    private let stacked = false
    #else
    #if HANDY_ENTRY_CHECK
    @Environment(\.tabletSamples) private var tabletSamples
    @Environment(\.tabletWindow) private var tabletWindow
    #endif
    @State private var tabletFilter = TabletDeviceFilter.all
    @Environment(\.dynamicTypeSize) private var type
    private var stacked: Bool { type > .xLarge }
    #endif
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    private var selected: String? { remote.selectedHost }
    private func connectTitle(_ host: String?) -> String {
        if let host, remote.invitation == nil, workspace?.existing(host, mode: remote.mode) != nil {
            return remote.mode == .desktop ? "切回桌面" : "切回连接"
        }
        return remote.mode == .desktop ? "连接桌面" : remote.mode.rawValue
    }

    private var primaryTitle: String { connectTitle(selected) }
    private var rows: [ComputerRow] {
        ComputerRow.list(preferred: remote.preferredHost, saved: remote.devices, nearby: search.addresses)
    }

    var body: some View {
        GeometryReader { geo in
            let width = geo.size.width
            let compact = geo.size.height < 535 || stacked
            #if os(iOS)
            #if targetEnvironment(macCatalyst) && HANDY_ENTRY_CHECK
            let pad = tabletWindow
            #elseif targetEnvironment(macCatalyst)
            let pad = false
            #else
            let pad = UIDevice.current.userInterfaceIdiom == .pad
            #endif
            let tablet = TabletHomeLayout(geo.size, largeType: stacked, bottomInset: geo.safeAreaInsets.bottom,
                                          tabletWindow: pad)
            let tabBar = tablet == nil && geo.size.height >= 535 && !stacked
            #endif
            ScrollViewReader { reader in
                Group {
                    if browsingFiles, let workspace {
                        DeviceFileDirectory(files: workspace.filePage, close: workspace.showDevices,
                                            compact: width < 430 || stacked)
                    } else {
                        #if os(iOS)
                        if let tablet {
                            tabletHome(tablet)
                        } else {
                            standardPage(width: width, compact: compact, reader: reader)
                        }
                        #else
                        standardPage(width: width, compact: compact, reader: reader)
                        #endif
                    }
                }
                #if os(iOS)
                .safeAreaInset(edge: .bottom, spacing: 0) {
                    if tabBar { navigation { reader.scrollTo("top", anchor: .top) } }
                }
                #endif
            }
        }
        .background(palette.canvas).tint(palette.accent)
        .foregroundStyle(palette.ink)
        .disabled(remote.occupancy != nil)
        .accessibilityHidden(remote.occupancy != nil)
        .overlay {
            if let result = remote.occupancy {
                DesktopOccupancyPopup(computer: remote.deviceLabel(result.host), reason: result.notice.reason,
                                      mayRelease: result.notice.mayRelease,
                                      cancel: { remote.dismissOccupancy(result.id) },
                                      retry: { remote.retryOccupancy(result.id) },
                                      release: { remote.releaseDesktop(result.id, reconnect: $0) })
                    .id(result.id)
            }
        }
        .onDisappear { search.stop() }
        .onChange(of: browsingFiles) { if $0 { search.stop() } }
        .onChange(of: addressFocused) { if !$0 { editingAddress = false } }
        .alert(item: $details) { row in
            Alert(title: Text(verbatim: remote.deviceLabel(row.host)), message: Text(verbatim: row.host),
                  dismissButton: .default(Text("知道了")))
        }
        #if !HANDY_ENTRY_CHECK
        .task { await book.refresh() }
        #endif
        .sheet(item: $nameEditor) { DeviceNameEditor(selection: $0, service: book.service) }
        .sheet(item: $picture) { DevicePictureSettings(remote: remote, selection: $0) }
        .alert("暂时无法读取配对", isPresented: $pictureUnavailable) {
            Button("知道了", role: .cancel) {}
        } message: {
            Text("请在本机解锁后重试，或先连接这台电脑确认配对。")
        }
        #if os(macOS)
        .alert("暂时无法并排显示", isPresented: $tileHelp) {
            Button("知道了", role: .cancel) {}
        } message: {
            Text("请打开至少两个已连接的窗口，退出全屏并关闭弹窗。")
        }
        #endif
    }

    private func standardPage(width: CGFloat, compact: Bool, reader: ScrollViewProxy) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: compact ? 10 : 18) {
                standardHome(width: width, compact: compact) { reader.scrollTo("top", anchor: .top) }
            }
            .padding(.horizontal, width > 670 ? 28 : 14).padding(.vertical, compact ? 8 : 14)
            .frame(maxWidth: 1160, alignment: .leading)
            .frame(maxWidth: .infinity).id("top")
        }
    }

    @ViewBuilder private func standardHome(width: CGFloat, compact: Bool, top: @escaping () -> Void) -> some View {
        heading(wide: width >= 650, short: compact)
        if remote.certificateChange != nil { statusBlock }
        destination(width: width, short: compact)
        directory(wide: width >= 650, top: top)
        if remote.certificateChange == nil { statusBlock }
    }

    private var statusBlock: some View {
        VStack(alignment: .leading, spacing: 10) {
            status()
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(14).handyPanel(14)
        .buttonStyle(.bordered)
    }

    @ViewBuilder private func heading(wide: Bool, short: Bool) -> some View {
        HStack(spacing: 8) {
            #if os(iOS)
            if !wide {
                HandyMark(side: 24)
                Text("Handy").font(.title3.bold()).lineLimit(1).minimumScaleFactor(0.65)
            } else {
                Text("我的电脑").font(.title2.bold())
            }
            #else
            Text("我的电脑").font(.title2.weight(.semibold))
            #endif
            Spacer(minLength: 0)
            #if os(iOS)
            if remote.preferredHost != nil || !remote.devices.isEmpty {
                Menu {
                    ForEach(rows.filter { $0.preferred || $0.saved }) { row in
                        Button { remote.selectComputer(row.host) } label: {
                            Label(remote.deviceLabel(row.host), systemImage: row.preferred ? "pin" : "display")
                        }
                    }
                } label: {
                    tool("切换设备", icon: "rectangle.on.rectangle", text: wide && !stacked)
                }
                .accessibilityIdentifier("connection.switch")
                .measuredForLayoutCheck("homeSwitch")
            }
            if short { panelMenu }
            Button(action: add) {
                tool("添加电脑", icon: "plus", text: !stacked)
            }
            .buttonStyle(.borderless)
            .accessibilityIdentifier("connection.add")
            .measuredForLayoutCheck("homeAdd")
            #else
            if navigation != .detail {
                panelMenu
                if let workspace {
                    MacAction(title: "文件传输", symbol: "folder", id: "home.files", action: workspace.showFiles)
                        .help("选择文件设备")
                }
            }
            MacAction(title: "添加电脑", symbol: "plus", id: "connection.add", action: add)
            #endif
        }
    }

    private var panelMenu: some View {
        #if os(iOS)
        Button { panel = .settings } label: {
            Image(systemName: "gearshape").frame(width: 44, height: 44)
        }.accessibilityLabel("设置").accessibilityIdentifier("home.settings")
        #else
        Menu {
            Button { panel = .settings } label: { Label("连接设置", systemImage: "gearshape") }
            Button { panel = .shortcuts } label: { Label("快捷操作", systemImage: "command") }
        } label: { Image(systemName: "ellipsis.circle") }
        .fixedSize()
        .accessibilityLabel("设置与快捷操作")
        .accessibilityIdentifier("connection.tools")
        #endif
    }

    @ViewBuilder private func destination(width: CGFloat, short: Bool) -> some View {
        let wide = width >= 700 && !stacked
        let look = remote.lastIllustration(selected)
        #if os(macOS)
        let pictureWidth = min(252, max(126, width * 0.27))
        #else
        let pictureWidth = wide ? min(310, width * 0.29) : min(242, width * 0.53)
        #endif
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 10) {
                    #if os(iOS)
                    if !wide && !short {
                        DeviceIllustration(look: look, width: pictureWidth)
                            .frame(maxWidth: .infinity)
                    }
                    #endif
                    address(wide: wide)
                    invitationNotice
                    if let look {
                        Text("上次连接 · " + look.kind.title).font(.caption).foregroundStyle(palette.muted)
                    }
                    actions(wide: wide)
                }
                #if os(iOS)
                if wide { DeviceIllustration(look: look, width: pictureWidth) }
                #else
                DeviceIllustration(look: look, width: pictureWidth)
                #endif
            }
            routeOptions
        }
        .padding(.horizontal, width >= 700 ? 22 : 12)
        .padding(.vertical, short ? 8 : 16)
        .frame(maxWidth: .infinity)
        .background(palette.surface, in: RoundedRectangle(cornerRadius: 16, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).strokeBorder(palette.border))
    }

    @ViewBuilder private var invitationNotice: some View {
        if remote.invitation != nil {
            HStack {
                Label("将核对二维码证书", systemImage: "qrcode")
                Spacer()
                Button("取消二维码") { remote.clearInvitation() }.buttonStyle(.borderless)
            }
            .font(.caption)
        }
    }

    @ViewBuilder private var routeOptions: some View {
        if remote.supportsDirect {
            Toggle("为此地址优先直连", isOn: $remote.preferDirect)
                .accessibilityIdentifier("connection.preferDirect")
                .handyHelp("换地址或退出后清除。直连失败时系统仍可能使用代理。")
                #if os(macOS)
                .toggleStyle(.checkbox)
                #endif
        }
        if remote.preferDirect && remote.supportsDirect {
            Text("仅对当前地址生效，换地址或退出后清除。直连失败时系统仍可能使用代理。")
                .font(.caption).foregroundStyle(palette.muted)
        }
        if !remote.diagnostics.isEmpty && remote.certificateChange == nil {
            Text(remote.status).font(.callout).foregroundStyle(palette.muted).fixedSize(horizontal: false, vertical: true)
            if remote.canRequestPairing {
                Button { remote.requestPairingAgain() } label: {
                    Label("重新请求授权", systemImage: "checkmark.shield")
                        .frame(minHeight: 44)
                }
                .accessibilityIdentifier("connection.renew")
            }
        }
    }

    private func address(wide: Bool) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 6) {
                Image(systemName: remote.isListed ? "checkmark.circle" : "display")
                Text(remote.isListed ? "有配对记录" : selected == nil ? "电脑地址" : "待核对")
                if remote.isPreferred { Text("· 已固定") }
            }
            .font(.caption).foregroundStyle(palette.muted)
            HStack(spacing: 8) {
                if remote.isListed && !editingAddress && !addressFocused && remote.invitation == nil {
                    Button { editingAddress = true } label: {
                        HStack(spacing: 6) {
                            Text(verbatim: remote.deviceLabel()).font(.title3.weight(.semibold))
                                .lineLimit(1).truncationMode(.middle).privacySensitive()
                            Image(systemName: "pencil").font(.callout).foregroundStyle(palette.muted)
                        }
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain).handyHelp("查看或更改地址")
                    .accessibilityIdentifier("connection.host")
                    #if os(iOS)
                    .measuredForLayoutCheck("homeHost")
                    #endif
                } else {
                    TextField("IP、主机名或 Tailscale 地址", text: $remote.address)
                        .privacySensitive()
                        .textFieldStyle(.plain)
                        .font(.body)
                        .focused($addressFocused)
                        .onAppear { if editingAddress { addressFocused = true } }
                        .accessibilityIdentifier("connection.host")
                        #if os(iOS)
                        .autocorrectionDisabled()
                        .textInputAutocapitalization(.never)
                        .keyboardType(.asciiCapable)
                        .frame(minHeight: 44)
                        .measuredForLayoutCheck("homeHost")
                        #else
                        .frame(minHeight: 34)
                        #endif
                        .onSubmit(open)
                }
                Button { remote.togglePreferredHost() } label: {
                    #if os(iOS)
                    tool(remote.isPreferred ? "取消固定" : "固定地址",
                         icon: remote.isPreferred ? "pin.fill" : "pin", text: wide && !stacked)
                    #else
                    Label(remote.isPreferred ? "取消固定" : "固定地址", systemImage: remote.isPreferred ? "pin.fill" : "pin")
                        .labelStyle(.iconOnly)
                    #endif
                }
                .buttonStyle(.borderless)
                .accessibilityIdentifier("connection.pinHost")
                #if os(iOS)
                .measuredForLayoutCheck("homePin")
                #endif
                .disabled(selected == nil)
                .handyHelp(remote.isPreferred ? "取消固定，下次显示最近使用的已配对设备" : "下次打开时优先显示这个地址")
            }
        }
    }

    private var modePicker: some View {
        Picker("工作模式", selection: $remote.mode) {
            ForEach(PCMode.allCases, id: \.self) { mode in
                Text(mode == .desktop ? "连接桌面" : mode.rawValue).tag(mode)
            }
        }
    }

    @ViewBuilder private func actions(wide: Bool) -> some View {
        #if os(macOS)
        HStack(spacing: 8) {
            MacAction(title: primaryTitle, symbol: "display", id: "connection.connect", prominent: true, action: open)
                .disabled(remote.address.isEmpty)
            Menu { modePicker } label: { Image(systemName: "chevron.down") }
                .menuIndicator(.hidden).fixedSize().accessibilityLabel("工作模式")
            MacAction(title: "这台电脑的文件", symbol: "folder", id: "connection.files") {
                remote.connect(files: true)
            }
            .disabled(remote.address.isEmpty)
        }
        #else
        if stacked {
            VStack(alignment: .leading, spacing: 8) { mobileActions(wide: false) }
        } else {
            HStack(spacing: 8) { mobileActions(wide: wide) }
        }
        #endif
    }

    #if os(iOS)
    @ViewBuilder private func tool(_ title: String, icon: String, text: Bool) -> some View {
        Group {
            if text { Label(title, systemImage: icon).font(.callout).fixedSize() }
            else { Label(title, systemImage: icon).labelStyle(.iconOnly) }
        }
        .foregroundStyle(palette.accent)
        .frame(minWidth: 44, minHeight: 44)
        .contentShape(Rectangle())
    }

    private func utility(_ title: String, icon: String, wide: Bool) -> some View {
        HStack(spacing: 5) {
            Image(systemName: icon)
            if wide || stacked { Text(title).lineLimit(1).minimumScaleFactor(0.74) }
        }
        .font(.callout).padding(.horizontal, wide ? 12 : 0)
        .frame(minWidth: 44, minHeight: 44)
        .background(palette.surface, in: RoundedRectangle(cornerRadius: 10))
        .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(palette.border))
        .contentShape(Rectangle())
    }

    @ViewBuilder private func mobileActions(wide: Bool) -> some View {
        HStack(spacing: 0) {
            Button(action: open) {
                HStack(spacing: 6) {
                    if wide { Image(systemName: "display") }
                    Text(primaryTitle).font(.body.weight(.semibold)).lineLimit(1).minimumScaleFactor(0.73)
                }
                .padding(.horizontal, 8).frame(minWidth: 44, maxWidth: wide ? 144 : .infinity, minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(remote.address.isEmpty)
            .accessibilityIdentifier("connection.connect")
            .measuredForLayoutCheck("homeConnect")
            Rectangle().fill(palette.onAccent.opacity(0.32)).frame(width: 1, height: 25)
            Menu { modePicker } label: {
                Image(systemName: "chevron.down").font(.footnote.bold())
                    .frame(width: 44, height: 44).contentShape(Rectangle())
            }
            .accessibilityLabel("工作模式")
            .accessibilityIdentifier("connection.chooseMode")
        }
        .foregroundStyle(palette.onAccent).tint(palette.onAccent)
        .background(palette.accent, in: RoundedRectangle(cornerRadius: 10))
        .opacity(remote.address.isEmpty ? 0.65 : 1)
        Button { remote.connectMouse() } label: {
            utility("鼠标", icon: "computermouse", wide: wide)
        }
        .buttonStyle(.plain).disabled(remote.address.isEmpty)
        .accessibilityLabel("鼠标")
        .accessibilityHint("仅连接控制通道，不接收画面")
        .accessibilityIdentifier("connection.mouse")
        .measuredForLayoutCheck("homeMouse")
        Button { remote.connect(files: true) } label: {
            utility("文件", icon: "folder", wide: wide)
        }
        .buttonStyle(.plain).disabled(remote.address.isEmpty)
        .accessibilityLabel("文件传输")
        .accessibilityIdentifier("connection.files")
        .measuredForLayoutCheck("homeFiles")
    }

    private var tabletRows: [ComputerRow] {
        var entries = rows
        if let host = selected, !entries.contains(where: { $0.id == host }) {
            entries.append(ComputerRow(host: host, preferred: false, saved: false, nearby: false))
        }
        return entries
    }

    @ViewBuilder private func tabletHome(_ layout: TabletHomeLayout) -> some View {
        let computers = TabletComputer.named(tabletRows.map { row in
            #if HANDY_ENTRY_CHECK
            if let sample = tabletSamples.first(where: { $0.id == row.host }) { return sample }
            #endif
            return TabletComputer(row: row, profile: row.saved ? book.profile(.host(row.host)) : .empty,
                                  look: remote.lastIllustration(row.host), lastSession: remote.lastSessions[row.host])
        })
        let term = query.trimmingCharacters(in: .whitespacesAndNewlines)
        let shared = tabletFilter == .all ? (book.list?.discovered ?? []).filter {
            $0.host && (term.isEmpty || $0.matches(term))
        } : []
        let target = computers.first { $0.id == selected }
        let detail = target != nil && (!layout.portrait || remote.tabletDetailVisible)
        HStack(spacing: 0) {
            if !layout.portrait || !detail {
                TabletDirectory(palette: palette, computers: computers, selected: selected, portrait: layout.portrait,
                                height: layout.window.height, search: search, query: $query, filter: $tabletFilter,
                                hasShared: !shared.isEmpty,
                                toggleSearch: toggleSearch, choose: remote.selectComputer,
                                settings: { panel = .settings }, add: add, activity: { host in
                    workspace?.existing(host, mode: .desktop) == nil ? nil : "已连接"
                }) {
                    sharedDevices(shared, top: {})
                }
                .frame(width: layout.directoryWidth)
            }
            if !layout.portrait { Divider() }
            if let item = target, detail {
                TabletDestination(layout: layout, palette: palette, remote: remote, item: item,
                                  desktopOpen: remote.invitation == nil && workspace?.existing(item.id, mode: .desktop) != nil,
                                  open: open, control: {
                    if remote.invitation == nil, workspace?.openExisting(item.id, mode: .control) == true { return }
                    remote.connectMouse()
                }) {
                    tabletOptions(item)
                } status: {
                    invitationNotice
                    statusBlock
                }
                .id(item.id)
            } else if !layout.portrait {
                VStack(spacing: 18) {
                    DeviceIllustration(look: nil, width: layout.pictureWidth)
                    Text(computers.isEmpty ? "添加第一台电脑" : "选择一台电脑")
                        .font(.title2.bold())
                    Text(computers.isEmpty ? "从左下角添加，或搜索附近的 Handy 电脑。" : "在左侧点选电脑，查看可用操作。")
                        .font(.callout).foregroundStyle(palette.muted)
                }
                .multilineTextAlignment(.center).padding(20)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .measuredForLayoutCheck("tabletEmpty")
            }
        }
        .frame(width: layout.window.width, height: layout.window.height)
    }

    @ViewBuilder func tabletOptions(_ item: TabletComputer) -> some View {
        if item.row.saved {
            TabletDeviceAction(title: "画面", icon: "display", id: "connection.picture") { showPicture(item.row) }
            TabletDeviceAction(title: "修改名称", icon: "pencil", id: "names.rename") {
                nameEditor = .init(.host(item.id), item.profile, look: item.look)
            }
            TabletDeviceAction(title: "本机备注", icon: "tag", id: "names.alias") {
                nameEditor = .init(.host(item.id), item.profile, look: item.look, alias: true)
            }
            TabletDeviceAction(title: "共享发现", icon: "person.2", id: "names.share") {
                nameEditor = .init(.host(item.id), item.profile, look: item.look, sharing: true)
            }
        }
    }

    private func navigation(top: @escaping () -> Void) -> some View {
        HStack(spacing: 4) {
            Button {
                if browsingFiles { workspace?.showDevices() } else { top() }
            } label: {
                Label("电脑", systemImage: "display").frame(maxWidth: .infinity, minHeight: 48)
            }
            Button { panel = .settings } label: {
                Label("设置", systemImage: "gearshape").frame(maxWidth: .infinity, minHeight: 48)
            }
            .accessibilityIdentifier("home.settings")
        }
        .font(.subheadline.weight(.medium))
        .buttonStyle(.plain).padding(4).background(palette.rail)
    }
    #endif

    private func directory(wide: Bool, top: @escaping () -> Void) -> some View {
        let all = rows
        let value = query.trimmingCharacters(in: .whitespacesAndNewlines)
        let discovered = book.list?.discovered ?? []
        let shared = filtering ? discovered.filter { $0.matches(value) } : discovered
        let visible = all.filter {
            !filtering || value.isEmpty || $0.host.localizedCaseInsensitiveContains(value)
                || remote.deviceLabel($0.host).localizedCaseInsensitiveContains(value)
                || remote.lastIllustration($0.host)?.kind.title.localizedCaseInsensitiveContains(value) == true
                || book.list?.hosts[$0.host]?.title?.localizedCaseInsensitiveContains(value) == true
                || book.list?.hosts[$0.host]?.alias?.localizedCaseInsensitiveContains(value) == true
        }
        return VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Text("设备列表").font(.headline)
                Text("\(all.count)").font(.callout).foregroundStyle(palette.muted)
                Spacer(minLength: 0)
                #if os(macOS)
                Button("新建连接窗口") { openWindow(id: "controller", value: UUID()) }
                    .accessibilityIdentifier("connection.newWindow")
                Button("并排显示") { tileHelp = !RemoteWindowLink.tile(from: remote) }
                    .accessibilityIdentifier("connection.tile")
                MacAction(title: search.searching ? "停止搜索" : "搜索局域网", symbol: "arrow.clockwise",
                          id: "connection.search", action: toggleSearch)
                #else
                Button(action: toggleSearch) {
                    tool(search.searching ? "停止搜索" : "搜索局域网",
                         icon: search.searching ? "stop.circle" : "arrow.clockwise", text: wide && !stacked)
                }
                .accessibilityIdentifier("connection.search")
                #endif
                Button {
                    filtering.toggle()
                    if !filtering { query = "" }
                } label: {
                    Image(systemName: filtering ? "xmark.circle" : "magnifyingglass")
                        #if os(iOS)
                        .frame(width: 44, height: 44)
                        #endif
                }
                .buttonStyle(.borderless).accessibilityLabel(filtering ? "关闭筛选" : "筛选设备")
            }
            if filtering {
                TextField("搜索名称、代号、地址或机型", text: $query)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityIdentifier("connection.filter")
            }
            if !search.message.isEmpty {
                Text(search.message).foregroundStyle(palette.muted).font(.callout)
            } else if visible.isEmpty && shared.isEmpty {
                Text(!all.isEmpty || !discovered.isEmpty ? "没有匹配的设备" : search.searching ? "正在查找附近的电脑…" : "还没有设备，可搜索局域网或直接输入地址。")
                    .foregroundStyle(palette.muted).font(.callout)
            }
            ForEach(visible) { row in
                computer(row, wide: wide) {
                    remote.selectComputer(row.host)
                    top()
                }
            }
            sharedDevices(shared, top: top)
            #if os(macOS)
            if remote.isListed {
                HStack {
                    Button("重新请求授权") { remote.connect(renew: true) }
                    Button("重新授权文件传输") { remote.connect(renew: true, files: true) }
                    Spacer()
                    Button("移除本地配对", role: .destructive) { forget = true }
                }.buttonStyle(.bordered)
            }
            #endif
        }
    }

    @ViewBuilder
    private func sharedDevices(_ items: [PCSharedDevice], top: @escaping () -> Void) -> some View {
        if !items.isEmpty {
            Divider().padding(.vertical, 6)
            Label("共享发现 · 未配对", systemImage: "person.2").font(.headline)
            Text("仅供核对设备。新设备需单独配对。").font(.callout).foregroundStyle(palette.muted)
            ForEach(items) { row in
                Button {
                    nameEditor = DeviceNameSelection(row) { address in
                        remote.useSharedAddress(address)
                        top()
                    }
                } label: {
                    HStack(spacing: 10) {
                        DeviceIllustration(look: row.kind.map { PCDeviceLook($0) }, width: 48)
                        VStack(alignment: .leading, spacing: 4) {
                            Text(verbatim: row.title).font(.body.weight(.medium)).lineLimit(1)
                            Text(verbatim: row.ip).font(.caption.monospacedDigit()).foregroundStyle(palette.muted)
                            Text(row.host ? "可接收连接" : "仅控制端").font(.caption).foregroundStyle(palette.muted)
                        }.privacySensitive()
                        Spacer(minLength: 2)
                        Image(systemName: "chevron.right").foregroundStyle(palette.muted)
                    }.padding(10).contentShape(Rectangle())
                }
                .buttonStyle(.plain).accessibilityIdentifier("names.discovered")
            }
        }
    }

    private func toggleSearch() {
        if search.searching { search.stop() } else { search.start() }
    }

    @ViewBuilder private func deviceMenu(_ row: ComputerRow) -> some View {
        let look = remote.lastIllustration(row.host)
        let profile = row.saved ? book.profile(.host(row.host)) : .empty
        if row.saved {
            Menu {
                Button { showPicture(row) } label: { Label("画面", systemImage: "display") }
                    .accessibilityIdentifier("connection.picture")
                Button("查看设备地址") { details = row }
                if let workspace {
                    Button("浏览这台电脑的文件") { workspace.openFiles(row.host) }
                }
                Divider()
                Button("修改设备名称") { nameEditor = .init(.host(row.host), profile, look: look) }
                Button("修改本机代号") { nameEditor = .init(.host(row.host), profile, look: look, alias: true) }
                Button("共享发现") { nameEditor = .init(.host(row.host), profile, look: look, sharing: true) }
            } label: {
                Image(systemName: "ellipsis.circle").frame(width: 44, height: 44)
            }
            #if os(macOS)
            .menuStyle(.borderlessButton).fixedSize()
            #endif
            .accessibilityLabel("更多设备设置").accessibilityIdentifier("names.more")
        }
    }

    private func computer(_ row: ComputerRow, wide: Bool, select: @escaping () -> Void) -> some View {
        let selected = row.host == self.selected
        let look = remote.lastIllustration(row.host)
        let profile = row.saved ? book.profile(.host(row.host)) : .empty
        let state = row.saved ? "有配对记录" : "待核对"
        return HStack(spacing: 8) {
            Button(action: select) {
                HStack(spacing: 10) {
                    DeviceIllustration(look: look, width: wide ? 58 : 48)
                    VStack(alignment: .leading, spacing: 3) {
                        HStack(spacing: 5) {
                            if row.preferred { Image(systemName: "pin.fill").font(.caption) }
                            Text(verbatim: remote.deviceLabel(row.host, among: rows.map(\.host)))
                                .font(.body.weight(.medium)).lineLimit(1)
                                .truncationMode(.middle).privacySensitive()
                        }
                        if !row.saved {
                            Text(verbatim: row.host).font(.caption.monospacedDigit()).foregroundStyle(palette.muted)
                                .lineLimit(1).truncationMode(.middle).privacySensitive()
                        }
                        if profile.denied {
                            Text("对方未接受改名").font(.caption).foregroundStyle(palette.warning)
                        } else if profile.pending {
                            Text("改名待确认").font(.caption).foregroundStyle(palette.muted)
                        }
                        HStack(spacing: 6) {
                            if let look { Text("上次 · " + look.kind.title) }
                            if row.nearby { Text("局域网发现") }
                            if !wide || look == nil && !row.nearby { Text(state) }
                        }
                        .font(.caption).foregroundStyle(palette.muted)
                    }
                    Spacer(minLength: 2)
                    if wide && (look != nil || row.nearby) { Text(state).foregroundStyle(palette.muted) }
                    if selected { Image(systemName: "checkmark").foregroundStyle(palette.accent) }
                }
                .frame(minHeight: 48).contentShape(Rectangle())
            }
            .buttonStyle(.plain).accessibilityAddTraits(selected ? .isSelected : [])
            deviceMenu(row)
            #if os(macOS)
            if row.saved {
                Button(connectTitle(row.host)) {
                    remote.selectComputer(row.host)
                    guard self.selected == row.host else { return }
                    open()
                }
            }
            #endif
        }
        .padding(.horizontal, 10).padding(.vertical, 4)
        .background(selected ? palette.tint : palette.canvas, in: RoundedRectangle(cornerRadius: 10))
    }
}
