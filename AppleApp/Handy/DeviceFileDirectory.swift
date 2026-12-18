import SwiftUI
import OfficeDisplayCore

/// Opening this directory is a local operation. Only a named row's action or
/// the explicit address form can create a file connection, never the desktop
/// selection or a search result changing under the user.
struct DeviceFileDirectory: View {
    @ObservedObject var files: Remote
    let close: () -> Void
    var compact = false
    @ObservedObject private var names = DeviceNameBook.shared
    @Environment(\.colorScheme) private var scheme
    @State private var query = ""
    @State private var address = ""
    @State private var expanded = false
    @State private var details: ComputerRow?
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    private var rows: [ComputerRow] {
        ComputerRow.list(preferred: files.preferredHost, saved: files.devices, nearby: [])
    }
    private var locked: Bool { files.busy || files.fileTarget != nil }
    private var matches: [ComputerRow] {
        let term = query.trimmingCharacters(in: .whitespacesAndNewlines)
        return rows.filter {
            term.isEmpty || $0.host.localizedCaseInsensitiveContains(term)
                || files.deviceLabel($0.host).localizedCaseInsensitiveContains(term)
                || names.profile(.host($0.host)).alias?.localizedCaseInsensitiveContains(term) == true
        }
    }

    var body: some View {
        ScrollViewReader { reader in
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    HStack {
                        Text("文件传输").font(.title2.bold()).accessibilityAddTraits(.isHeader)
                        Spacer()
                        Button("返回电脑", action: close)
                            .frame(minHeight: 44).accessibilityIdentifier("directory.back")
                            .measuredForLayoutCheck("directoryBack")
                    }.id("directory.top")
                    Text("选择一台电脑查看已授权的文件夹。桌面连接会保留。")
                        .font(.callout).foregroundStyle(palette.muted)
                    if !files.address.isEmpty { status }
                    if !rows.isEmpty {
                        HStack(spacing: 10) {
                            Image(systemName: "magnifyingglass").foregroundStyle(palette.muted)
                            TextField("搜索设备名称或地址", text: $query)
                                .textFieldStyle(.plain).privacySensitive().frame(minHeight: 44)
                                .accessibilityIdentifier("directory.search")
                                .measuredForLayoutCheck("directorySearch")
                            if !query.isEmpty {
                                Button { query = "" } label: {
                                    Image(systemName: "xmark.circle.fill").frame(width: 44, height: 44)
                                }.accessibilityLabel("清除搜索")
                            }
                        }
                        .padding(.horizontal, 12).handyPanel(10)
                        .disabled(locked)
                        if matches.isEmpty { Text("没有匹配的电脑").foregroundStyle(palette.muted) }
                        ForEach(matches) { row in
                            device(row).disabled(locked)
                        }
                        DisclosureGroup("使用其他地址", isExpanded: $expanded) { manual }
                            .disabled(locked)
                    } else {
                        Text("还没有已保存的电脑").font(.headline)
                        manual.disabled(locked)
                    }
                }
                .frame(maxWidth: 850, alignment: .leading)
                .padding(18).frame(maxWidth: .infinity)
            }
            .onChange(of: files.status) { _ in reader.scrollTo("directory.top", anchor: .top) }
        }
        .accessibilityIdentifier("directory.devices")
        .onAppear { files.refreshSavedHosts() }
        .alert(item: $details) { row in
            Alert(title: Text(verbatim: files.deviceLabel(row.host)), message: Text(verbatim: row.host),
                  dismissButton: .default(Text("知道了")))
        }
    }

    private var status: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                if files.busy { ProgressView().controlSize(.small) }
                Text(verbatim: files.deviceLabel()).font(.headline).lineLimit(1)
                    .truncationMode(.middle).privacySensitive()
                Spacer()
                if files.busy {
                    Button("取消", role: .cancel) { files.disconnect() }.frame(minHeight: 44)
                }
            }
            Text(files.connectionNotice).font(.callout)
            if let code = files.code {
                Text(code).font(.title.monospacedDigit()).textSelection(.enabled).privacySensitive()
            }
            if let change = files.certificateChange, !files.busy {
                FingerprintReview(change: change)
            }
        }
        .padding(12).handyPanel(12)
    }

    private func identity(_ row: ComputerRow) -> some View {
        HStack(spacing: 8) {
            DeviceIllustration(look: files.lastIllustration(row.host), width: compact ? 36 : 48)
            VStack(alignment: .leading, spacing: 3) {
                Text(verbatim: files.deviceLabel(row.host)).font(.body.weight(.semibold))
                    .lineLimit(1).truncationMode(.middle).privacySensitive().foregroundStyle(palette.ink)
                    .measuredForLayoutCheck("directoryName")
                Text(row.saved ? "已配对" : "需核对身份").font(.caption)
                    .lineLimit(1).foregroundStyle(palette.muted)
            }
            #if os(iOS)
            Image(systemName: "chevron.down").font(.caption).foregroundStyle(palette.muted)
            #endif
        }
        .frame(minHeight: 44, alignment: .leading).contentShape(Rectangle())
    }

    @ViewBuilder private func options(_ row: ComputerRow) -> some View {
        Button("查看设备地址") { details = row }
        if row.saved {
            Button("重新请求文件授权") { connect(row.host, renew: true) }
        }
    }

    private func device(_ row: ComputerRow) -> some View {
        HStack(spacing: 8) {
            #if os(macOS)
            // AppKit flattens a Menu label into one icon and one title.
            // Keep both lines and the scaled artwork in a regular button.
            Button { details = row } label: { identity(row) }
                .buttonStyle(.plain).help("查看设备地址").accessibilityIdentifier("directory.address")
            Spacer(minLength: 0)
            Menu { options(row) } label: { Image(systemName: "ellipsis.circle") }
                .menuIndicator(.hidden).menuStyle(.borderlessButton).fixedSize()
                .accessibilityLabel("设备地址与文件授权")
            #else
            Menu { options(row) } label: { identity(row) }
                .menuIndicator(.hidden).handyHelp("设备地址与文件授权")
                .accessibilityIdentifier("directory.address")
            Spacer(minLength: 0)
            #endif
            Button { connect(row.host) } label: {
                HStack(spacing: 7) {
                    Image(systemName: "folder")
                    if !compact { Text("打开文件") }
                }
                .font(.body.weight(.medium))
                .padding(.horizontal, compact ? 0 : 14)
                .frame(minWidth: 44, minHeight: 44)
                .foregroundStyle(palette.onAccent)
                .background(palette.accent, in: RoundedRectangle(cornerRadius: 10))
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain).fixedSize().accessibilityIdentifier("directory.open")
            .accessibilityLabel("打开文件").handyHelp("打开这台电脑的文件")
            .measuredForLayoutCheck("directoryOpen")
        }
        .padding(12).handyPanel(12)
    }

    private var manual: some View {
        VStack(alignment: .leading, spacing: 8) {
            TextField("IP、主机名或 Tailscale 地址", text: $address)
                .textFieldStyle(.roundedBorder).privacySensitive().frame(minHeight: 44)
                #if os(iOS)
                .autocorrectionDisabled().textInputAutocapitalization(.never).keyboardType(.asciiCapable)
                #endif
                .accessibilityIdentifier("directory.manual")
            Button { connect(address) } label: {
                Text("连接文件").foregroundStyle(palette.onAccent)
            }
            .buttonStyle(.borderedProminent).frame(minHeight: 44)
            .disabled(PCDestination.validated(address) == nil)
        }
    }

    private func connect(_ value: String, renew: Bool = false) {
        guard !locked, let host = PCDestination.validated(value) else { return }
        files.selectComputer(host)
        guard files.selectedHost == host else { return }
        files.connect(renew: renew, files: true)
    }
}
