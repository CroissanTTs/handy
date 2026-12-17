import Combine
import OfficeDisplayCore
import SwiftUI

/// Read-only projection for the list. The app's accepted Keychain bindings
/// stay in Devices. Opening this model cannot start a connection.
@MainActor
final class DeviceNameBook: ObservableObject {
    static let shared = DeviceNameBook(service: Devices.directory)
    let service: PCDeviceNames
    @Published private(set) var list: PCDeviceNames.Snapshot?
    private var observer: AnyCancellable?

    init(service: PCDeviceNames) {
        self.service = service
        observer = NotificationCenter.default.publisher(for: PCDeviceNames.changed)
            .sink { [weak self] _ in Task { @MainActor in await self?.refresh() } }
    }

    func refresh() async {
        let value = try? await service.snapshot()
        if value != list { list = value }
    }

    func profile(_ target: PCDeviceNames.Target) -> PCDeviceProfile {
        switch target {
        case .local: return list?.local ?? .empty
        case .host(let address): return list?.hosts[address] ?? .empty
        case .visitor(let key): return list?.visitors[key] ?? .empty
        }
    }
}

struct DeviceNameSelection: Identifiable {
    let id = UUID()
    let target: PCDeviceNames.Target?
    let profile: PCDeviceProfile
    let row: PCSharedDevice?
    let look: PCDeviceLook?
    let aliasFirst: Bool
    let sharingFirst: Bool
    let use: ((String) -> Void)?

    init(_ target: PCDeviceNames.Target, _ profile: PCDeviceProfile, look: PCDeviceLook? = nil,
         alias: Bool = false, sharing: Bool = false) {
        self.target = target
        self.profile = profile
        self.look = look
        aliasFirst = alias
        sharingFirst = sharing
        row = nil
        use = nil
    }

    init(_ row: PCSharedDevice, use: @escaping (String) -> Void) {
        self.row = row
        self.use = use
        self.look = row.kind.map { PCDeviceLook($0) }
        profile = .empty
        target = nil
        aliasFirst = true
        sharingFirst = false
    }

    var title: String {
        if row != nil { return "共享发现 · 未配对" }
        if target == .local { return "本机名称" }
        if sharingFirst { return "共享发现" }
        return aliasFirst ? "修改本机代号" : "修改设备名称"
    }
}

struct DeviceNameEditor: View {
    let selection: DeviceNameSelection
    let service: PCDeviceNames
    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var scheme
    @State private var name: String
    @State private var alias: String
    @State private var share: Bool
    @State private var error = ""
    @State private var busy = false
    @State private var confirming = false
    private var colors: HandyPalette { HandyPalette(scheme: scheme) }

    init(selection: DeviceNameSelection, service: PCDeviceNames) {
        self.selection = selection
        self.service = service
        _name = State(initialValue: selection.profile.name ?? "")
        _alias = State(initialValue: selection.row?.alias ?? selection.profile.alias ?? "")
        _share = State(initialValue: selection.profile.share)
    }

    private var changed: Bool {
        name != (selection.profile.name ?? "") || share != selection.profile.share ||
            alias != (selection.row?.alias ?? selection.profile.alias ?? "")
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 10) {
                Button("取消") { dismiss() }.disabled(busy)
                    .frame(minHeight: 44).accessibilityIdentifier("names.cancel")
                Spacer(minLength: 0)
                Text(selection.title).font(.headline).multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
                Button("保存") { save() }.font(.body.weight(.semibold)).disabled(busy || !changed)
                    .frame(minHeight: 44).accessibilityIdentifier("names.save")
            }
            .padding(.horizontal, 18).padding(.vertical, 6)
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    if let row = selection.row {
                        hint(row)
                    } else {
                        if selection.aliasFirst { aliasField }
                        if case .host(let address) = selection.target {
                            HStack(spacing: 12) {
                                DeviceIllustration(look: selection.look, width: 54)
                                Text(verbatim: address).font(.callout).privacySensitive()
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        if selection.sharingFirst {
                            sharingControls
                            Divider()
                        }
                        if selection.profile.denied {
                            Text("对方未接受改名，已恢复对方确认的名称。").foregroundStyle(colors.warning)
                        } else if selection.profile.pending {
                            Label("等待对方确认", systemImage: "clock").font(.callout).foregroundStyle(colors.muted)
                        }
                        field(selection.target == .local ? "本机名称" : "设备名称",
                              placeholder: "输入 1 至 32 个字符", value: $name, identifier: "names.official")
                        Text("仅修改 Handy 内的名称。先保存在本机，成功连接支持此功能的设备后同步。")
                            .font(.callout).foregroundStyle(colors.muted)
                        if selection.target != .local {
                            if !selection.aliasFirst { aliasField }
                            if !selection.sharingFirst {
                                Divider()
                                sharingControls
                            }
                        }
                    }
                    if !error.isEmpty {
                        Label(error, systemImage: "exclamationmark.circle")
                            .foregroundStyle(colors.warning).accessibilityIdentifier("names.error")
                    }
                }
                .frame(maxWidth: 540, alignment: .leading).padding(20)
                .frame(maxWidth: .infinity)
            }
            .disabled(busy)
        }
        .background(colors.canvas).foregroundStyle(colors.ink).tint(colors.accent)
        .interactiveDismissDisabled(busy)
        #if os(macOS)
        .frame(width: 470, height: selection.target == .local ? 272 : 536)
        #endif
    }

    private func field(_ title: String, placeholder: String, value: Binding<String>,
                       identifier: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.headline)
            TextField(placeholder, text: value)
                .textFieldStyle(.roundedBorder).privacySensitive().accessibilityLabel(title)
                .accessibilityIdentifier(identifier)
        }
    }

    @ViewBuilder private var sharingControls: some View {
        Toggle("共享发现", isOn: $share)
            .accessibilityIdentifier("names.share")
        Text(share && selection.profile.mutual ? "双方已开启。关闭后清除从对方收到的发现记录。" :
                "双方都开启并连接后，才会交换同意被发现的设备名称、类型和内网地址。新设备仍需单独配对。")
            .font(.callout).foregroundStyle(colors.muted)
    }

    private func validate() -> Bool {
        if name != (selection.profile.name ?? ""), !PCDeviceNames.acceptsName(name) {
            error = "名称需含 1 至 32 个可见字符，不可包含换行或隐藏控制符。"
            return false
        }
        if !alias.isEmpty, !PCDeviceNames.acceptsName(alias) {
            error = "本机代号需含 1 至 32 个可见字符，清空可移除。"
            return false
        }
        error = ""
        return true
    }

    private var aliasField: some View {
        VStack(alignment: .leading, spacing: 6) {
            field("本机代号", placeholder: "可选，清空可移除", value: $alias, identifier: "names.alias")
            Text("只在此设备显示和搜索，不会发给对方。").font(.callout).foregroundStyle(colors.muted)
        }
    }

    @ViewBuilder private func hint(_ row: PCSharedDevice) -> some View {
        HStack(spacing: 12) {
            DeviceIllustration(look: selection.look, width: 56)
            VStack(alignment: .leading, spacing: 4) {
                Text(verbatim: row.name ?? row.kind?.title ?? "未知设备").font(.headline).privacySensitive()
                Text(verbatim: row.ip).font(.body.monospacedDigit()).privacySensitive()
                Text(row.host ? "可接收连接 · 未授权" : "仅控制端").font(.callout).foregroundStyle(colors.muted)
            }
        }
        aliasField
        if row.host {
            Text("请向设备所有者核对地址，再填入连接页。连接时需要重新核对安全码。")
                .font(.callout).foregroundStyle(colors.muted)
            Toggle("已核对地址", isOn: $confirming)
                .accessibilityIdentifier("names.checked")
            Button(changed ? "保存代号并填入地址" : "填入地址") { suggest(row) }.buttonStyle(.borderedProminent)
                .disabled(!confirming || busy).accessibilityIdentifier("names.use")
        } else {
            Text("这台设备只能用来控制其他电脑。").font(.callout).foregroundStyle(colors.muted)
        }
    }

    private func suggest(_ row: PCSharedDevice) {
        guard !busy, confirming, row.host, let use = selection.use, validate() else { return }
        busy = true
        Task {
            do {
                let address = try await service.suggestedAddress(row, savingAlias: changed ? alias : nil)
                use(address)
                dismiss()
            } catch {
                self.error = "设备记录已变化或过期，请重新核对。"
                busy = false
            }
        }
    }

    private func save() {
        guard !busy, changed, validate() else { return }
        busy = true
        let original = selection.profile
        Task {
            do {
                if let row = selection.row {
                    try await service.setAlias(row, to: alias)
                } else if let target = selection.target {
                    try await service.update(target, name: name == (original.name ?? "") ? nil : name,
                                             alias: alias == (original.alias ?? "") ? nil : alias,
                                             share: share == original.share ? nil : share, expected: original)
                }
                dismiss()
            } catch Devices.Failure.keychain {
                self.error = "暂时无法读取钥匙串。请解锁设备后重试。"
                busy = false
            } catch {
                self.error = "设备记录或授权已变化。请重新打开此设备核对后再保存。"
                busy = false
            }
        }
    }
}

struct DeviceNameButton: View {
    let target: PCDeviceNames.Target
    let title: String
    @ObservedObject private var book = DeviceNameBook.shared
    @State private var edit: DeviceNameSelection?

    var body: some View {
        let profile = book.profile(target)
        Button {
            edit = .init(target, profile, look: target == .local ? LocalArtwork.kind.map { PCDeviceLook($0) } : nil)
        } label: {
            HStack(spacing: 8) {
                Text(title)
                Spacer(minLength: 0)
                if let value = profile.title {
                    Text(verbatim: value).lineLimit(1).truncationMode(.middle).privacySensitive()
                }
                Image(systemName: "pencil")
            }.contentShape(Rectangle())
        }
        .buttonStyle(.borderless).accessibilityIdentifier(target == .local ? "names.local" : "names.device")
        .sheet(item: $edit) { DeviceNameEditor(selection: $0, service: book.service) }
        .task { await book.refresh() }
    }
}

#if os(macOS)
struct VisitorNameRows: View {
    @ObservedObject private var book = DeviceNameBook.shared
    var body: some View {
        ForEach((book.list?.visitors.keys.map { $0 } ?? []).sorted(), id: \.self) { key in
            DeviceNameButton(target: .visitor(key), title: book.list?.secondary.contains(key) == true
                             ? "第二台控制设备" : "已批准的设备")
        }
        .task { await book.refresh() }
    }
}
#endif
