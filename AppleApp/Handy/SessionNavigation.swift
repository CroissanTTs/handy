import SwiftUI
import OfficeDisplayCore

/// Labels are presentation only. Duplicate labels are resolved using the
/// sorted addresses, so reordering the recent list cannot swap the labels.
enum DeviceLabel {
    static func name(host: String, profile: PCDeviceProfile, kind: String?, saved: Bool) -> String {
        if let name = profile.title, !name.isEmpty, name != host { return name }
        if let kind { return kind }
        if !host.contains(":"), let part = host.split(separator: ".").first,
           part.contains(where: \.isLetter) { return String(part) }
        return saved ? "已配对电脑" : "新电脑"
    }

    static func distinguish(_ title: String, host: String, candidates: [String],
                             name: (String) -> String) -> String {
        let matches = Set(candidates + [host]).filter {
            name($0).localizedCaseInsensitiveCompare(title) == .orderedSame
        }.sorted()
        guard matches.count > 1, let index = matches.firstIndex(of: host) else { return title }
        return "\(title) · \(index + 1)"
    }

    /// Resolve a whole directory in one pass over sorted labels. Preserve the
    /// exact localized equality and address ordering used by a single title.
    static func directory(_ labels: [String: String]) -> [String: String] {
        guard labels.count > 1 else { return labels }
        let ordered = labels.sorted { lhs, rhs in
            let order = lhs.value.localizedCaseInsensitiveCompare(rhs.value)
            return order == .orderedSame ? lhs.key < rhs.key : order == .orderedAscending
        }
        var result = labels
        var first = 0
        while first < ordered.count {
            var end = first + 1
            while end < ordered.count,
                  ordered[first].value.localizedCaseInsensitiveCompare(ordered[end].value) == .orderedSame {
                end += 1
            }
            if end > first + 1 {
                for index in first..<end {
                    let entry = ordered[index]
                    result[entry.key] = "\(entry.value) · \(index - first + 1)"
                }
            }
            first = end
        }
        return result
    }
}

extension Remote {
    func deviceLabel(_ address: String? = nil, among hosts: [String] = []) -> String {
        guard let host = address ?? selectedHost else { return "选择电脑" }
        func name(_ id: String) -> String {
            let saved = listedHosts.contains(id)
            let profile = saved ? DeviceNameBook.shared.profile(.host(id)) : .empty
            let look = lastIllustration(id)
            return DeviceLabel.name(host: id, profile: profile, kind: look?.kind.title, saved: saved)
        }
        return DeviceLabel.distinguish(name(host), host: host, candidates: devices + hosts, name: name)
    }
}

extension ControllerWorkspace {
    func usesLegacyDisplay(_ page: Page) -> Bool {
        page.remote.mode.displays && page.remote.features?.canPauseDisplay == false
    }

    func name(_ page: Page) -> String {
        let host = page.remote.selectedHost
        let title = page.remote.deviceLabel(among: tabs.compactMap { $0.remote.selectedHost })
        let repeated = tabs.filter { $0.remote.selectedHost == host }
        if repeated.count > 1, let index = repeated.firstIndex(where: { $0.id == page.id }) {
            return "\(title) · \(index + 1)"
        }
        return title
    }
}

struct SessionStrip: View {
    @ObservedObject var workspace: ControllerWorkspace
    @ObservedObject private var names = DeviceNameBook.shared
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }

    var body: some View {
        let home = !workspace.tabs.contains { $0.id == workspace.current.id }
        HStack(spacing: 6) {
            Button { workspace.showDevices() } label: {
                Label("设备", systemImage: "desktopcomputer")
                    .font(.callout.weight(.medium))
                    .foregroundStyle(home ? palette.accent : palette.ink)
                    .padding(.horizontal, 10).frame(minHeight: height)
                    .background(home ? palette.tint : .clear, in: RoundedRectangle(cornerRadius: 8))
                    .contentShape(Rectangle())
            }
            #if HANDY_ENTRY_CHECK && targetEnvironment(macCatalyst)
            .measuredForLayoutCheck("sessionsHome")
            #endif
            .accessibilityIdentifier("sessions.home")
            .accessibilityAddTraits(home ? .isSelected : [])
            Divider().frame(height: 22)
            ScrollViewReader { reader in
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(workspace.tabs) { page in
                            tab(page).id(page.id)
                        }
                    }
                }
                #if HANDY_ENTRY_CHECK && targetEnvironment(macCatalyst)
                .measuredForLayoutCheck("sessionsScroll")
                #endif
                .onChange(of: workspace.current.id) { id in reader.scrollTo(id, anchor: .center) }
                .onChange(of: workspace.tabs.count) { _ in reader.scrollTo(workspace.current.id, anchor: .center) }
            }
            Button { workspace.newTab() } label: {
                Image(systemName: "plus").font(.body.weight(.medium))
                    .frame(width: height, height: height).contentShape(Rectangle())
            }
            #if HANDY_ENTRY_CHECK && targetEnvironment(macCatalyst)
            .measuredForLayoutCheck("sessionsAdd")
            #endif
            .accessibilityLabel(home ? "添加电脑" : "连接另一台电脑")
            .accessibilityIdentifier("sessions.add")
            .handyHelp(home ? "添加电脑" : "选择另一台电脑，保留现有连接")
        }
        .buttonStyle(.plain)
        .padding(.horizontal, 10).padding(.vertical, 4)
        .background(palette.rail).foregroundStyle(palette.ink)
        .overlay(alignment: .bottom) { Divider() }
        .accessibilityIdentifier("sessions.strip")
        #if os(iOS)
        .measuredForLayoutCheck("sessionsStrip")
        #endif
    }

    private var height: CGFloat {
        #if os(macOS)
        return 32
        #else
        return 44
        #endif
    }

    private func tab(_ page: ControllerWorkspace.Page) -> some View {
        let active = page.id == workspace.current.id
        let title = workspace.name(page)
        let remote = page.remote
        let legacy = workspace.usesLegacyDisplay(page)
        let state = !remote.ready ? "连接中" :
            (active ? "前台" : legacy ? "兼容模式，切回时可能需要重连" : "后台")
        let mode = page.grantedMode == .desktop ? state : page.grantedMode.rawValue + "，" + state
        return HStack(spacing: 0) {
            Button { workspace.select(page.id) } label: {
                HStack(spacing: 7) {
                    Image(systemName: active ? "display" : legacy ? "arrow.triangle.2.circlepath" : "pause.circle")
                        .font(.callout)
                    Text(verbatim: title)
                        .font(.callout.weight(active ? .semibold : .regular))
                        .lineLimit(1).truncationMode(.middle).privacySensitive()
                        .frame(maxWidth: 178)
                }
                .padding(.horizontal, 10).frame(minHeight: height).contentShape(Rectangle())
            }
            .accessibilityValue(Text(mode)).handyHelp(title + " · " + mode)
            .accessibilityAddTraits(active ? .isSelected : [])
            .accessibilityIdentifier("sessions.tab")
            #if HANDY_ENTRY_CHECK && targetEnvironment(macCatalyst)
            .measuredForLayoutCheck("sessionsResume." + page.id.uuidString)
            #endif
            Button { workspace.close(page.id) } label: {
                Image(systemName: "xmark").font(.caption.weight(.medium))
                    .frame(width: height, height: height).contentShape(Rectangle())
            }
            .handyHelp("断开 " + title).accessibilityLabel("断开 " + title)
            .accessibilityIdentifier("sessions.close")
            #if HANDY_ENTRY_CHECK && targetEnvironment(macCatalyst)
            .measuredForLayoutCheck("sessionsClose." + page.id.uuidString)
            #endif
        }
        .foregroundStyle(active ? palette.accent : palette.muted)
        .background(active ? palette.surface : Color.clear, in: RoundedRectangle(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(active ? palette.accent.opacity(0.26) : palette.border))
    }
}

struct SessionMenuContents: View {
    @ObservedObject var workspace: ControllerWorkspace
    @ObservedObject private var names = DeviceNameBook.shared
    var body: some View {
        Section("已打开的连接") {
            ForEach(workspace.tabs) { page in
                let active = page.id == workspace.current.id
                Button { workspace.select(page.id) } label: {
                    let legacy = !active && workspace.usesLegacyDisplay(page)
                    Label(workspace.name(page) + (legacy ? " · 兼容模式" : ""),
                          systemImage: active ? "checkmark" : legacy ? "arrow.triangle.2.circlepath" : "pause.circle")
                }
                .disabled(active)
                .accessibilityIdentifier("sessions.switch")
            }
            Button { workspace.showDevices() } label: {
                Label("连接另一台电脑", systemImage: "plus")
            }.accessibilityIdentifier("sessions.add")
            #if os(macOS)
            Button { workspace.showFiles() } label: {
                Label("选择文件设备", systemImage: "folder")
            }.accessibilityIdentifier("sessions.files")
            #endif
        }
    }
}
