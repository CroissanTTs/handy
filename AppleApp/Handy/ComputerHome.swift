import SwiftUI
import OfficeDisplayCore

enum ComputerPanel: String, Identifiable {
    case settings, shortcuts
    var id: String { rawValue }
}

#if os(macOS)
struct ComputerTools {
    let files: (() -> Void)?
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
    @AppStorage(PCScrollMode.preferenceKey) private var scrollMode = PCScrollMode.automatic
    #if os(macOS)
    @State private var editingShortcuts = false
    @AppStorage(DeviceClipboard.syncPreference) private var syncDesktopText = true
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

    private var scrollPicker: some View {
        Picker("双指滚动", selection: $scrollMode) {
            Text("自动").tag(PCScrollMode.automatic)
            Text("精细").tag(PCScrollMode.fine)
            Text("整格").tag(PCScrollMode.notched)
        }
        .pickerStyle(.menu)
        .accessibilityIdentifier("settings.scrollMode")
        .handyHelp("自动模式连接 Mac 时使用精细滚动，连接 Windows 时使用整格。若应用对小幅滚动没有反应，请选整格。")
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
                scrollPicker
                Text("自动模式连接 Mac 时使用精细滚动，连接 Windows 时使用整格。小幅滚动没有反应时，请选整格。")
                    .font(.footnote).foregroundStyle(palette.muted)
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
                    KeyboardAppearanceRow()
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
                Toggle("控制电脑时同步新复制的文字", isOn: $syncDesktopText)
                    .accessibilityIdentifier("settings.desktopClipboard")
                    .handyHelp("仅同步当前已配对桌面的新文字。旧版电脑仅在粘贴时接收新文字。")
                    .onChange(of: syncDesktopText) { _ in remote.updateDesktopClipboard() }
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
            scrollPicker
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


/// Per visible directory, never stored on a device record. Across windows only
/// one low-priority status exchange runs at a time, even during cancellation.
@MainActor
final class DirectoryPresence: ObservableObject {
    struct Plan: Equatable {
        let page: ObjectIdentifier
        let targets: [String]
        let direct: String?
        let revision: UInt
        var inactive = false
    }
    // A probe changes one badge, not the order or names of the directory.
    // The list and the selected detail share a reading while either is visible.
    final class Reading: ObservableObject {
        @Published fileprivate(set) var value: PCDesktopPresence?

        init(_ value: PCDesktopPresence?) { self.value = value }
    }

    private(set) var values: [String: PCDesktopPresence] = [:]
    private let visible = NSMapTable<NSString, Reading>.strongToWeakObjects()

    func reading(_ host: String) -> Reading {
        let key = host as NSString
        if let current = visible.object(forKey: key) { return current }
        let next = Reading(values[host])
        visible.setObject(next, forKey: key)
        return next
    }

    private func set(_ value: PCDesktopPresence?, for host: String) {
        guard values[host] != value else { return }
        values[host] = value
        visible.object(forKey: host as NSString)?.value = value
    }

    @Published private(set) var revision: UInt = 0
    @Published private var completed: UInt = 0
    var refreshing: Bool { revision != completed }

    func requestRefresh() {
        guard !refreshing else { return }
        revision &+= 1
    }

    static func targets(in rows: [ComputerRow], connected: (String) -> Bool) -> [String] {
        rows.filter { $0.saved && !connected($0.host) }.map(\.host)
    }

    static func shouldProbe(_ value: PCDesktopPresence?, age: TimeInterval, manual: Bool) -> Bool {
        guard !manual, let value, age >= 0 else { return true }
        return age >= (value == .unsupported ? 120 : 20)
    }

    private var updated: [String: TimeInterval] = [:]
    private var last: Plan?
    private static var probing = false

    private func expire(_ targets: Set<String>) {
        let cutoff = ProcessInfo.processInfo.systemUptime - 45
        let stale = updated.keys.filter { !targets.contains($0) || (values[$0] != .unsupported && (updated[$0] ?? 0) < cutoff) }
        for host in stale {
            updated[host] = nil
            set(nil, for: host)
        }
    }

    func refresh(_ plan: Plan, probe: (String) async -> PCDesktopPresence) async {
        guard !Task.isCancelled else { return }
        if last?.page != plan.page || last?.direct != plan.direct || plan.targets.isEmpty {
            for host in Array(values.keys) { set(nil, for: host) }
            updated.removeAll()
        }
        last = plan
        // Brief interruptions keep only the visible status. A closed page,
        // real background transition or changed route still clears it.
        if plan.targets.isEmpty {
            if refreshing && revision == plan.revision { completed = plan.revision }
            return
        }
        let targets = Set(plan.targets)
        expire(targets)
        guard !plan.inactive else { return }
        var manual = plan.revision != completed
        do {
            // Debounce foreground/navigation churn without delaying real connections.
            try await Task.sleep(nanoseconds: 200_000_000)
            while !Task.isCancelled {
                var wait: TimeInterval = 20
                for host in plan.targets {
                    if let previous = updated[host] {
                        let age = ProcessInfo.processInfo.systemUptime - previous
                        if !Self.shouldProbe(values[host], age: age, manual: manual) {
                            let interval: TimeInterval = values[host] == .unsupported ? 120 : 20
                            wait = min(wait, interval - age)
                            continue
                        }
                    }
                    while Self.probing { try await Task.sleep(nanoseconds: 200_000_000) }
                    try Task.checkCancellation()
                    guard plan == last else { return }
                    Self.probing = true
                    let result = await probe(host)
                    Self.probing = false
                    try Task.checkCancellation()
                    guard plan == last else { return }
                    updated[host] = ProcessInfo.processInfo.systemUptime
                    set(result, for: host)
                    expire(targets)
                    try await Task.sleep(nanoseconds: 120_000_000)
                }
                if manual, plan == last, revision == plan.revision { completed = plan.revision }
                manual = false
                try await Task.sleep(nanoseconds: UInt64(max(0.1, wait) * 1_000_000_000))
            }
        } catch { /* The owning SwiftUI task ended. */ }
    }
}

struct DirectoryValue<Content: View>: View {
    @ObservedObject var reading: DirectoryPresence.Reading
    @ViewBuilder var content: (PCDesktopPresence?) -> Content

    var body: some View { content(reading.value) }
}

struct DeviceStatusBadge: View {
    let palette: HandyPalette
    let presence: PCDesktopPresence?
    let saved: Bool
    let nearby: Bool
    var connectedMode: PCMode?
    @Environment(\.accessibilityReduceMotion) private var reduced

    var label: String {
        if let connectedMode { return connectedMode == .view ? "仅显示" : "已连接" }
        if !saved { return nearby ? "附近发现" : "待核对" }
        switch presence {
        case .idle: return "空闲"
        case .controlled: return "控制中"
        case .busy: return "忙碌"
        case .offline: return "离线"
        case .unknown: return "状态未知"
        case .unsupported: return "不支持查询"
        case .locked: return "访问受限"
        case .restricted: return "权限受限"
        case .unpaired: return "需核对配对"
        case .identityChanged: return "身份已变化"
        case nil: return "检测中"
        }
    }

    private var tint: Color {
        if connectedMode != nil || (saved && presence == .controlled) || presence == .busy {
            return palette.color(0xffbd67, 0x935200)
        }
        switch presence {
        case .idle: return palette.color(0x76cda5, 0x16734f)
        case .offline: return palette.color(0xa4a6af, 0x60636a)
        case .locked, .restricted, .identityChanged, .unpaired: return palette.warning
        default: return palette.color(0x9abada, 0x3f617d)
        }
    }

    var body: some View {
        HStack(spacing: 6) {
            Circle().fill(tint).frame(width: 8, height: 8).accessibilityHidden(true)
            Text(verbatim: label).fontWeight(.medium).lineLimit(1).minimumScaleFactor(0.8)
                .id(label).transition(reduced ? .identity : .opacity)
        }
        .foregroundStyle(tint)
        .animation(HandyMotion.selection(reduced), value: label)
    }
}

/// Local interface transitions never animate a video frame or a pointer.
enum HandyMotion {
    static func selection(_ reduced: Bool) -> Animation? { reduced ? nil : .easeOut(duration: 0.14) }
    static func modal(_ reduced: Bool) -> Animation? { reduced ? nil : .easeOut(duration: 0.18) }
    static func panel(_ reduced: Bool) -> Animation? { reduced ? nil : .easeOut(duration: 0.20) }
    static func appear(_ reduced: Bool) -> AnyTransition {
        reduced ? .identity : .opacity
    }
    static func slide(_ reduced: Bool, x: CGFloat = 0, y: CGFloat = 0) -> AnyTransition {
        reduced ? .identity : .opacity.combined(with: .offset(x: x, y: y))
    }
}

/// Local buttons can acknowledge a press without moving their layout
/// or delaying its action. Never apply this to the remote canvas or keycaps.
struct HandyActionPress: ButtonStyle {
    @Environment(\.accessibilityReduceMotion) private var reduced
    @Environment(\.isEnabled) private var enabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .opacity(enabled ? (configuration.isPressed ? 0.78 : 1) : 0.5)
            .scaleEffect(!reduced && configuration.isPressed ? 0.975 : 1)
            .animation(reduced ? nil : .easeOut(duration: 0.10), value: configuration.isPressed)
    }
}

/// Animate opacity alone. Implicit animation on the directory HStack also
/// interpolates window size when rotation and selection arrive together.
struct HandyReveal: ViewModifier {
    @Environment(\.accessibilityReduceMotion) private var reduced
    @State private var shown = false

    func body(content: Content) -> some View {
        content.opacity(shown || reduced ? 1 : 0.32)
            .onAppear { withAnimation(HandyMotion.selection(reduced)) { shown = true } }
    }
}

/// Shared by admission refusals and interruptions. A narrow or very short
/// device can always scroll to both controls without changing the home layout.
struct DesktopNoticePanel: View {
    let title: String
    let icon: String
    let explanation: String
    let primary: String?
    let identifier: String
    let waiting: Bool
    let cancel: () -> Void
    let confirm: () -> Void
    @Environment(\.accessibilityReduceMotion) private var reduced
    @State private var visible = false
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var type
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }

    private func action(_ title: String, id: String, prominent: Bool = false,
                        perform: @escaping () -> Void) -> some View {
        Button(action: perform) {
            Text(title).font(.body.weight(.semibold)).multilineTextAlignment(.center)
                .foregroundStyle(prominent ? palette.onAccent : palette.ink)
                .frame(maxWidth: .infinity, minHeight: 46)
                .background(prominent ? palette.accent : palette.rail, in: RoundedRectangle(cornerRadius: 12))
                .contentShape(Rectangle())
        }
        .buttonStyle(HandyActionPress()).accessibilityIdentifier(id)
        .disabled(prominent && waiting)
    }

    @ViewBuilder private var controls: some View {
        action("返回", id: identifier + ".back", perform: cancel)
            .keyboardShortcut(.cancelAction)
        if let primary {
            action(primary, id: identifier == "connection.occupancy" ? "connection.replaceDesktop" : identifier + ".reconnect",
                   prominent: true, perform: confirm)
        }
    }

    private var card: some View {
        VStack(alignment: .leading, spacing: 0) {
            Label(title, systemImage: icon)
                .font(.title3.bold()).foregroundStyle(palette.ink)
                .accessibilityAddTraits(.isHeader)
            Text(verbatim: explanation).font(.body).foregroundStyle(palette.muted).privacySensitive()
                .fixedSize(horizontal: false, vertical: true).padding(.top, 12).padding(.bottom, 22)
            if type > .large {
                VStack(spacing: 10) { controls }
            } else {
                HStack(spacing: 10) { controls }
            }
        }
        .padding(22).frame(minHeight: 208)
    }

    var body: some View {
        GeometryReader { area in
            ZStack {
                Color.black.opacity(0.40).ignoresSafeArea().contentShape(Rectangle())
                    .onTapGesture(perform: cancel).accessibilityHidden(true)
                Group {
                    if area.size.height < 425 || type > .large {
                        ScrollView { card }.frame(maxHeight: min(440, max(100, area.size.height - 32)))
                    } else { card }
                }
                .frame(maxWidth: min(396, max(220, area.size.width - 28)))
                .background(palette.surface, in: RoundedRectangle(cornerRadius: 21, style: .continuous))
                .shadow(color: .black.opacity(0.18), radius: 22, y: 10)
                .measuredForLayoutCheck("occupancyCard")
                // The scrim must continue to cover the entire input surface.
                .scaleEffect(visible || reduced ? 1 : 0.97)
                .onAppear { withAnimation(HandyMotion.modal(reduced)) { visible = true } }
            }
            .frame(width: area.size.width, height: area.size.height)
            .accessibilityElement(children: .contain)
            .accessibilityAddTraits(.isModal)
            .accessibilityAction(.escape, cancel)
            .accessibilityIdentifier(identifier)
        }
    }
}

struct DesktopOccupancyPopup: View {
    let computer: String
    let reason: PCDesktopConflict
    let mayRelease: Bool
    var owner: String?
    var checkingOwner = false
    let cancel: () -> Void
    let release: () -> Void

    var explanation: String {
        let source = owner.map { "「\($0)」" } ?? "另一台设备"
        let target = "「\(computer)」"
        switch reason {
        case .active, .paused:
            if checkingOwner { return "正在核对控制\(target)的设备…" }
            let action = reason == .paused ? "在后台保留了\(target)的桌面连接" : "正在控制\(target)"
            return "\(source)\(action)。" + (mayRelease ? "继续将断开它的桌面连接。" : "请稍后重试。")
        case .controller: return "另一台设备正在使用\(target)的键盘和鼠标。"
        case .approval: return "\(target)正在处理另一个连接请求。"
        case .temporary: return "\(target)正在进行临时访问。"
        case .transfer: return "\(target)正在传输文件，请稍后重试。"
        case .transition: return "\(target)正在切换连接，请稍后重试。"
        case .unspecified: return "\(target)目前正忙，请稍后重新连接。"
        }
    }

    var body: some View {
        DesktopNoticePanel(title: "设备使用中", icon: "desktopcomputer", explanation: explanation,
                           primary: mayRelease ? "断开并连接" : nil, identifier: "connection.occupancy",
                           waiting: checkingOwner, cancel: cancel, confirm: release)
    }
}

struct ComputerHome<Status: View>: View {
    @ObservedObject var remote: Remote
    @Binding var panel: ComputerPanel?
    var browsingFiles = false
    @Environment(\.handySessions) private var workspace
    #if os(macOS)
    @State private var editingAddress = false
    @FocusState private var addressFocused: Bool
    @State private var details: ComputerRow?
    @State private var removal: ComputerRow?
    @State private var filtering = false
    #endif
    @State private var picture: Remote.PictureSelection?
    @State private var pictureUnavailable = false

    private func showPicture(_ row: ComputerRow) {
        picture = remote.pictureSelection(for: row.host)
        pictureUnavailable = picture == nil
    }

    var add: () -> Void
    var open: () -> Void
    @ViewBuilder var status: () -> Status
    @Environment(\.accessibilityReduceMotion) private var reducedMotion
    #if os(macOS)
    @StateObject private var search = NearbyComputerList()
    #endif
    @StateObject private var directory = DirectoryPresence()
    @Environment(\.scenePhase) private var scenePhase

    private var presencePlan: DirectoryPresence.Plan {
        #if HANDY_ENTRY_CHECK
        let hosts: [String] = []  // UI snapshots never read credentials or make connections.
        #else
        let visible = scenePhase != .background && !browsingFiles && !remote.busy && !remote.isParked &&
            remote.invitation == nil && remote.fileTarget == nil && !remote.devices.isEmpty &&
            panel == nil && remote.occupancy == nil && remote.certificateChange == nil
        let hosts = visible ? DirectoryPresence.targets(in: rows) { workspace?.savedDisplay($0) != nil } : []
        #endif
        return .init(page: ObjectIdentifier(remote), targets: hosts,
                     direct: remote.preferDirect ? selected : nil, revision: directory.revision,
                     inactive: scenePhase != .active)
    }
    @ObservedObject private var book = DeviceNameBook.shared
    @State private var nameEditor: DeviceNameSelection?
    @State private var query = ""
    @Environment(\.colorScheme) private var scheme
    #if os(macOS)
    @Environment(\.openWindow) private var openWindow
    @Environment(\.computerNavigation) private var navigation
    @State private var tileHelp = false
    private let stacked = false
    #else
    #if HANDY_ENTRY_CHECK
    @Environment(\.tabletSamples) private var tabletSamples
    #endif
    @State private var tabletFilter = TabletDeviceFilter.all
    @Environment(\.dynamicTypeSize) private var type
    private var stacked: Bool { type > .xLarge }
    #endif
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    private var selected: String? { remote.selectedHost }
    #if os(macOS)
    private func connectTitle(_ host: String?) -> String {
        if let host, remote.invitation == nil, workspace?.existing(host, mode: remote.mode) != nil {
            return remote.mode == .desktop ? "切回桌面" : "切回连接"
        }
        return remote.mode == .desktop ? "连接桌面" : remote.mode.rawValue
    }

    private var primaryTitle: String { connectTitle(selected) }
    #endif
    private var rows: [ComputerRow] {
        #if os(macOS)
        let nearby = search.addresses
        #else
        let nearby: [String] = []
        #endif
        return ComputerRow.list(preferred: remote.preferredHost, saved: remote.devices, nearby: nearby)
    }

    var body: some View {
        let plan = presencePlan
        GeometryReader { geo in
            if browsingFiles, let workspace {
                DeviceFileDirectory(files: workspace.filePage, close: workspace.showDevices,
                                    compact: geo.size.width < 430 || stacked)
            } else {
                #if os(iOS)
                tabletHome(TabletHomeLayout(directory: geo.size, largeType: stacked,
                                            bottomInset: geo.safeAreaInsets.bottom), canRefresh: !plan.targets.isEmpty)
                #else
                ScrollViewReader { reader in
                    standardPage(width: geo.size.width, compact: geo.size.height < 535, reader: reader)
                        .modifier(HandyReveal())
                }
                #endif
            }
        }
        .background(palette.canvas).tint(palette.accent)
        .foregroundStyle(palette.ink)
        .disabled(remote.occupancy != nil || workspace?.interruption != nil)
        .accessibilityHidden(remote.occupancy != nil || workspace?.interruption != nil)
        .overlay {
            // Keep the transaction off the device grid and its active hit regions.
            ZStack {
                if let result = remote.occupancy {
                    DesktopOccupancyPopup(computer: remote.deviceLabel(result.host), reason: result.notice.reason,
                                          mayRelease: result.notice.mayRelease, owner: result.owner,
                                          checkingOwner: result.checkingOwner,
                                          cancel: { remote.dismissOccupancy(result.id) },
                                          release: { remote.releaseDesktop(result.id, reconnect: true) })
                        .id(result.id).transition(HandyMotion.appear(reducedMotion))
                } else if let workspace, let item = workspace.interruption {
                    DesktopNoticePanel(title: "连接中断", icon: "bolt.slash", explanation: item.explanation,
                                       primary: item.canRetry ? "重新连接" : nil, identifier: "connection.interruption",
                                       waiting: false,
                                       cancel: { workspace.respondToInterruption(item.id, retry: false) },
                                       confirm: { workspace.respondToInterruption(item.id, retry: true) })
                        .id(item.id).transition(HandyMotion.appear(reducedMotion))
                }
            }
            .animation(HandyMotion.selection(reducedMotion), value: remote.occupancy?.id ?? workspace?.interruption?.id)
        }
        .task(id: plan, priority: .utility) {
            await directory.refresh(plan, probe: remote.checkDesktopPresence)
        }
        #if os(macOS)
        .onDisappear { search.stop() }
        .onChange(of: browsingFiles) { if $0 { search.stop() } }
        .onChange(of: addressFocused) { if !$0 { editingAddress = false } }
        .confirmationDialog("移除本地配对？", isPresented: Binding(
            get: { removal != nil }, set: { if !$0 { removal = nil } }
        ), titleVisibility: .visible, presenting: removal) { row in
            Button("移除", role: .destructive) {
                guard remote.selectSavedForManagement(row.host) else { return }
                remote.forget()
            }
            Button("取消", role: .cancel) {}
        } message: { row in
            Text("将移除本机与「\(remote.deviceLabel(row.host))」的配对。下次连接需重新授权。")
        }
        .alert(item: $details) { row in
            Alert(title: Text(verbatim: remote.deviceLabel(row.host)), message: Text(verbatim: row.host),
                  dismissButton: .default(Text("知道了")))
        }
        #endif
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

    private var statusBlock: some View {
        VStack(alignment: .leading, spacing: 10) {
            status()
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(14).handyPanel(14)
        .buttonStyle(.bordered)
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

    #if os(iOS)
    private var tabletRows: [ComputerRow] {
        var entries = rows
        if let host = selected, !entries.contains(where: { $0.id == host }) {
            entries.append(ComputerRow(host: host, preferred: false, saved: false, nearby: false))
        }
        return entries
    }

    @ViewBuilder private func tabletHome(_ layout: TabletHomeLayout, canRefresh: Bool) -> some View {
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
                TabletDirectory(palette: palette, computers: computers, directory: directory,
                                selected: selected, portrait: layout.portrait,
                                height: layout.window.height, query: $query, filter: $tabletFilter,
                                hasShared: !shared.isEmpty, canRefresh: canRefresh,
                                refreshing: directory.refreshing, refresh: directory.requestRefresh,
                                choose: remote.selectComputer,
                                settings: { panel = .settings }, add: add, activity: { host in
                    workspace?.savedDisplay(host)?.grantedMode
                }) {
                    sharedDevices(shared, top: {})
                }
                .frame(width: layout.directoryWidth)
                .modifier(HandyReveal())
            }
            if !layout.portrait { Divider() }
            if let item = target, detail {
                let saved = remote.invitation == nil ? workspace?.savedDisplay(item.id) : nil
                DirectoryValue(reading: directory.reading(item.id)) { value in
                    TabletDestination(layout: layout, palette: palette, remote: remote, item: item.observing(value),
                                      desktopMode: saved?.grantedMode, open: {
                        if let saved {
                            workspace?.resumeDisplay(saved.id, host: item.id)
                            return
                        }
                        remote.mode = .desktop
                        open()
                    }, control: {
                        if remote.invitation == nil, workspace?.openExisting(item.id, mode: .control) == true { return }
                        remote.connectMouse()
                    }) {
                        tabletOptions(item)
                    } status: {
                        invitationNotice
                        statusBlock
                    }
                }
                // The destination owns its fade. Two nested reveals would
                // briefly darken every device change to almost black.
                .id(item.id)
            } else if !layout.portrait {
                VStack(spacing: 18) {
                    DeviceIllustration(look: nil, width: layout.pictureWidth)
                    Text(computers.isEmpty ? "添加第一台电脑" : "选择一台电脑")
                        .font(.title2.bold())
                    Text(computers.isEmpty ? "点「添加电脑」输入地址、扫码或查找附近电脑。" : "在左侧点选电脑，查看可用操作。")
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
    #else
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

    @ViewBuilder private func heading(wide: Bool, short: Bool) -> some View {
        HStack(spacing: 8) {
            Text("我的电脑").font(.title2.weight(.semibold))
            Spacer(minLength: 0)
            if navigation != .detail {
                MacAction(title: "连接设置", symbol: "gearshape", id: "home.settings") {
                    panel = .settings
                }
                if let workspace {
                    MacAction(title: "文件传输", symbol: "folder", id: "home.files", action: workspace.showFiles)
                        .help("选择文件设备")
                }
            }
            MacAction(title: "添加电脑", symbol: "plus", id: "connection.add", action: add)
        }
    }

    @ViewBuilder private func destination(width: CGFloat, short: Bool) -> some View {
        let wide = width >= 700 && !stacked
        let look = remote.lastIllustration(selected)
        let pictureWidth = min(252, max(126, width * 0.27))
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 10) {
                    address(wide: wide)
                    invitationNotice
                    if let look {
                        Text(verbatim: look.kind.title).font(.caption).foregroundStyle(palette.muted)
                    }
                    actions(wide: wide)
                }
                DeviceIllustration(look: look, width: pictureWidth)
            }
            routeOptions
        }
        .padding(.horizontal, width >= 700 ? 22 : 12)
        .padding(.vertical, short ? 8 : 16)
        .frame(maxWidth: .infinity)
        .background(palette.surface, in: RoundedRectangle(cornerRadius: 16, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).strokeBorder(palette.border))
    }

    @ViewBuilder private var routeOptions: some View {
        if remote.supportsDirect {
            Toggle("为此地址优先直连", isOn: $remote.preferDirect)
                .accessibilityIdentifier("connection.preferDirect")
                .handyHelp("尽量跳过系统代理，仍需保持虚拟局域网连接。换地址或退出后清除。")
                .toggleStyle(.checkbox)
        }
        if remote.preferDirect && remote.supportsDirect {
            Text("优先跳过系统代理。通过 Tailscale 连接时仍需开启 Tailscale。换地址或退出后恢复默认。")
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
                } else {
                    TextField("IP、主机名或 Tailscale 地址", text: $remote.address)
                        .privacySensitive()
                        .textFieldStyle(.plain)
                        .font(.body)
                        .focused($addressFocused)
                        .onAppear { if editingAddress { addressFocused = true } }
                        .accessibilityIdentifier("connection.host")
                        .frame(minHeight: 34)
                        .onSubmit(open)
                }
                Button { remote.togglePreferredHost() } label: {
                    Label(remote.isPreferred ? "取消固定" : "固定地址", systemImage: remote.isPreferred ? "pin.fill" : "pin")
                        .labelStyle(.iconOnly)
                }
                .buttonStyle(.borderless)
                .accessibilityIdentifier("connection.pinHost")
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
    }

    private func directory(wide: Bool, top: @escaping () -> Void) -> some View {
        let all = rows
        let titles = DeviceLabel.directory(Dictionary(uniqueKeysWithValues: all.map { row in
            let profile = row.saved ? book.profile(.host(row.host)) : .empty
            return (row.host, DeviceLabel.name(host: row.host, profile: profile,
                    kind: remote.lastIllustration(row.host)?.kind.title, saved: row.saved))
        }))
        let value = query.trimmingCharacters(in: .whitespacesAndNewlines)
        let discovered = book.list?.discovered ?? []
        let shared = filtering ? discovered.filter { $0.matches(value) } : discovered
        let visible = all.filter {
            !filtering || value.isEmpty || $0.host.localizedCaseInsensitiveContains(value)
                || titles[$0.host]?.localizedCaseInsensitiveContains(value) == true
                || remote.lastIllustration($0.host)?.kind.title.localizedCaseInsensitiveContains(value) == true
                || book.list?.hosts[$0.host]?.title?.localizedCaseInsensitiveContains(value) == true
                || book.list?.hosts[$0.host]?.alias?.localizedCaseInsensitiveContains(value) == true
        }
        return VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Text("设备列表").font(.headline)
                Text("\(all.count)").font(.callout).foregroundStyle(palette.muted)
                Spacer(minLength: 0)
                Button("新建连接窗口") { openWindow(id: "controller", value: UUID()) }
                    .accessibilityIdentifier("connection.newWindow")
                Button("并排显示") { tileHelp = !RemoteWindowLink.tile(from: remote) }
                    .accessibilityIdentifier("connection.tile")
                MacAction(title: search.searching ? "停止搜索" : "搜索局域网", symbol: "arrow.clockwise",
                          id: "connection.search", action: toggleSearch)
                Button {
                    filtering.toggle()
                    if !filtering { query = "" }
                } label: {
                    Image(systemName: filtering ? "xmark.circle" : "magnifyingglass")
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
                computer(row, title: titles[row.host] ?? "电脑", wide: wide) {
                    remote.selectComputer(row.host)
                    top()
                }
            }
            sharedDevices(shared, top: top)
        }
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
                Divider()
                Menu("管理配对") {
                    Button("重新请求授权") {
                        guard remote.selectSavedForManagement(row.host) else { return }
                        remote.connect(renew: true)
                    }
                    Button("重新授权文件传输") {
                        guard remote.selectSavedForManagement(row.host) else { return }
                        remote.connect(renew: true, files: true)
                    }
                    Divider()
                    Button("移除本地配对…", role: .destructive) { removal = row }
                }
                .disabled(remote.busy || remote.fileTarget != nil || remote.invitation != nil || remote.certificateChange != nil)
            } label: {
                Image(systemName: "ellipsis.circle").frame(width: 44, height: 44)
            }
            .menuStyle(.borderlessButton).fixedSize()
            .accessibilityLabel("更多设备设置").accessibilityIdentifier("names.more")
        }
    }

    private func computer(_ row: ComputerRow, title: String, wide: Bool, select: @escaping () -> Void) -> some View {
        let selected = row.host == self.selected
        let look = remote.lastIllustration(row.host)
        let profile = row.saved ? book.profile(.host(row.host)) : .empty
        let mode = workspace?.savedDisplay(row.host)?.grantedMode
        return HStack(spacing: 8) {
            Button(action: select) {
                HStack(spacing: 10) {
                    DeviceIllustration(look: look, width: wide ? 58 : 48)
                    VStack(alignment: .leading, spacing: 3) {
                        HStack(spacing: 5) {
                            if row.preferred { Image(systemName: "pin.fill").font(.caption) }
                            Text(verbatim: title)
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
                            DirectoryValue(reading: directory.reading(row.host)) { value in
                                DeviceStatusBadge(palette: palette, presence: value, saved: row.saved,
                                                  nearby: row.nearby, connectedMode: mode)
                            }
                            if wide, let look { Text("· " + look.kind.title).lineLimit(1) }
                        }
                        .font(.caption).foregroundStyle(palette.muted)
                    }
                    Spacer(minLength: 2)
                    if selected { Image(systemName: "checkmark").foregroundStyle(palette.accent) }
                }
                .frame(minHeight: 48).contentShape(Rectangle())
            }
            .buttonStyle(.plain).accessibilityAddTraits(selected ? .isSelected : [])
            deviceMenu(row)
            if row.saved {
                Button(connectTitle(row.host)) {
                    remote.selectComputer(row.host)
                    guard self.selected == row.host else { return }
                    open()
                }
            }
        }
        .padding(.horizontal, 10).padding(.vertical, 4)
        .background {
            RoundedRectangle(cornerRadius: 10).fill(selected ? palette.tint : palette.canvas)
                .animation(HandyMotion.selection(reducedMotion), value: selected)
        }
    }
    #endif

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

    #if os(macOS)
    private func toggleSearch() {
        if search.searching { search.stop() } else {
            directory.requestRefresh()
            search.start()
        }
    }
    #endif
}
