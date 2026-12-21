import OfficeDisplayCore
import SwiftUI
import UniformTypeIdentifiers

struct FileBrowser: View {
    let address: String
    let deviceName: String
    @Environment(\.dismiss) private var dismiss
    @ObservedObject private var model: FileBrowserModel
    @State private var picking = false
    @State private var download: PCFileEntry?
    @State private var approvedDownloads: [PCDownload]?
    @State private var pickerToken: UUID?
    @State private var review: FileReview?
    @State private var confirmed: FileReview?
    private var pickingUploads: Bool { download == nil && approvedDownloads == nil }
    @State private var appeared = false
    @State private var failedSelection = false

    private let close: (() -> Void)?

    init(target: FileTarget, deviceName: String? = nil, close: (() -> Void)? = nil) {
        self.close = close
        address = target.address
        self.deviceName = deviceName ?? "文件传输"
        model = target.model
    }

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dynamicTypeSize) private var typeSize

    private var palette: HandyPalette { HandyPalette(scheme: colorScheme) }
    private var canvas: Color { palette.canvas }
    private var surface: Color { palette.surface }
    private var accent: Color { palette.accent }
    private var muted: Color { palette.muted }
    private var warning: Color { palette.warning }

    var body: some View {
        HandyNavigation {
            GeometryReader { viewport in
                // A fixed header can consume an entire landscape or split-screen window.
                let scrolling = viewport.size.height < 420 || typeSize.isAccessibilitySize
                HStack(spacing: 0) {
                    #if os(iOS)
                    let layout = TabletHomeLayout(viewport.size, largeType: typeSize > .xLarge)
                    if let layout, !model.visitEnded { locationRail(width: layout.railWidth) }
                    listing(scrolling: scrolling)
                        .controlSize(layout == nil ? .regular : .large)
                    #else
                    listing(scrolling: scrolling)
                    #endif
                }
                .background(canvas)
                .tint(accent)
            }
            .navigationTitle("文件传输")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("关闭") {
                        model.close()
                        if let close { close() } else { dismiss() }
                    }
                }
            }
        }
        #if os(macOS)
        .frame(minWidth: 500, minHeight: 420)
        #endif
        .onAppear {
            if !appeared { appeared = true; model.load(0) }
        }
        .onDisappear { model.cancel() }
        .fileImporter(isPresented: $picking, allowedContentTypes: pickingUploads ? [.data] : [.folder],
                      allowsMultipleSelection: pickingUploads) { result in
            defer { pickerToken = nil; approvedDownloads = nil }
            guard let token = pickerToken, token == model.pickerToken, !model.busy,
                  case .success(let urls) = result, let first = urls.first,
                  pickingUploads || urls.count == 1 else {
                failedSelection = true
                return
            }
            if let approvedDownloads {
                guard approvedDownloads == model.selection.items else {
                    failedSelection = true
                    return
                }
                model.downloadSelected(approvedDownloads, to: first)
            } else if pickingUploads && urls.count > 1 {
                review = FileReview(token: token, kind: .upload(urls))
            } else { model.transfer(selected: first, download: download) }
        }
        .sheet(item: $review, onDismiss: finishReview) { current in
            FileReviewSheet(review: current, model: model) { action in
                if case .download = action.kind { approvedDownloads = model.selection.items }
                confirmed = action
                review = nil
            }
        }
        .alert("无法读取所选文件或文件夹", isPresented: $failedSelection) { Button("好") {} }
    }

    private func listing(scrolling: Bool) -> some View {
        VStack(spacing: 0) {
            if !scrolling { controls }
            ScrollViewReader { proxy in
                // While navigation is sizing the viewport, the first
                // listing may still be empty. Never scroll an empty
                // collection view or target a disappearing header.
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 0) {
                        Color.clear.frame(height: 1).id("files.top")
                        if scrolling { controls }
                        ForEach(model.entries) { entry in
                            fileRow(entry)
                                .padding(.horizontal, 16).padding(.vertical, 5)
                                .background(surface)
                                .overlay(alignment: .bottom) { Divider() }
                        }
                    }
                }
                .onChange(of: model.busy) { busy in
                    if busy && !model.entries.isEmpty { proxy.scrollTo("files.top", anchor: .top) }
                }
            }
            if !model.busy && (model.more || model.offset > 0) { pagination }
        }
    }

    #if os(iOS)
    /// Only expose ancestors of the current authorized location. Navigation
    /// still goes through the same model, receipt checks and server grants.
    private func locationRail(width: CGFloat) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("文件位置", systemImage: "folder").font(.headline)
                .padding(.horizontal, 10).frame(minHeight: 44)
            let root = model.device ? "所有位置" : model.trail.first ?? "传输目录"
            let atRoot = model.device ? model.location == nil : model.location?.path.isEmpty != false
            locationButton(root, icon: "externaldrive", selected: atRoot) {
                model.ancestor(model.device ? -1 : 0)
            }
            .measuredForLayoutCheck("tabletFileRoot")
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 6) {
                    if let folder = model.location {
                        ForEach(model.trail.indices, id: \.self) { index in
                            if model.device || index > 0 {
                                let current = index == folder.path.count
                                locationButton(model.trail[index], icon: current ? "folder.fill" : "folder",
                                               selected: current) {
                                    guard model.location == folder else { return }
                                    model.ancestor(index)
                                }
                            }
                        }
                    }
                }
            }
            if model.location != nil && !model.writable {
                Label("只读", systemImage: "lock").font(.callout).foregroundStyle(muted)
                    .padding(.horizontal, 10)
            }
        }
        .padding(.horizontal, 12).padding(.vertical, 14)
        .frame(width: width).frame(maxHeight: .infinity)
        .background(palette.rail)
        .measuredForLayoutCheck("tabletFileRail")
    }

    private func locationButton(_ name: String, icon: String, selected: Bool,
                                action: @escaping () -> Void) -> some View {
        Button { if !selected { action() } } label: {
            Label(name, systemImage: icon).lineLimit(2).truncationMode(.middle)
                .foregroundStyle(selected ? accent : palette.ink)
                .padding(.horizontal, 10).padding(.vertical, 6)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .background(selected ? palette.tint : .clear, in: RoundedRectangle(cornerRadius: 9))
                .contentShape(Rectangle()).privacySensitive()
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(selected ? .isSelected : [])
        .allowsHitTesting(!selected)
        .disabled(model.busy || model.unconfirmedName != nil || model.selecting)
    }
    #endif

    private var controls: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Menu {
                    Text(verbatim: address).privacySensitive()
                } label: {
                    Label(deviceName, systemImage: "desktopcomputer")
                        .font(.headline).lineLimit(1).truncationMode(.middle).privacySensitive()
                }
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityLabel(Text("查看设备地址，") + Text(verbatim: deviceName))
                .accessibilityIdentifier("files.device")
                Spacer(minLength: 0)
                if let report = model.report, !model.selecting {
                    Button { review = FileReview(token: model.pickerToken, kind: .results(report)) } label: {
                        Image(systemName: "list.bullet.rectangle").frame(minWidth: 44, minHeight: 44)
                    }
                    .accessibilityLabel("上次传输结果")
                    .accessibilityIdentifier("files.results")
                    .handyHelp("上次传输结果")
                }
                if model.selecting || (model.hasFiles && model.unconfirmedName == nil) {
                    Button {
                        if model.selecting { model.endSelection() } else { model.beginSelection() }
                    } label: { actionLabel(model.selecting ? "取消多选" : "多选") }
                    .accessibilityIdentifier("files.select")
                    .measuredForLayoutCheck("fileSelect")
                }
            }.disabled(model.busy)
            if !model.visitEnded {
                pathBar
                actionRows.disabled(model.busy)
            }
            if let name = model.unconfirmedName {
                HStack {
                    Label("待核对 · \(model.unconfirmedFolder) / \(name)", systemImage: "exclamationmark.triangle")
                        .font(.callout.bold()).foregroundStyle(warning)
                        .lineLimit(1).truncationMode(.middle)
                        .accessibilityIdentifier("files.unconfirmed")
                    Spacer(minLength: 4)
                    Button { model.finishReview() } label: { actionLabel("收起提示") }
                        .disabled(model.busy)
                        .accessibilityIdentifier("files.dismissWarning")
                }
            }
            HStack(alignment: .firstTextBaseline, spacing: 5) {
                if model.hasError { Image(systemName: "exclamationmark.triangle").accessibilityLabel("请注意") }
                Text(model.awaitingReceipt ? "正在等待对方校验并确认保存…" : model.status)
                    .lineLimit(typeSize.isAccessibilitySize ? nil : 3).truncationMode(.middle)
                    .accessibilityIdentifier("files.status")
            }
            .font(.callout)
            .foregroundStyle(model.hasError ? warning : muted)
            if let change = model.certificateChange {
                FingerprintReview(change: change)
            }
            if model.busy { transferProgress }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 16).padding(.vertical, 10)
    }

    @ViewBuilder private var actionRows: some View {
        if #available(iOS 16, macCatalyst 16, *), !HandyLayout.exerciseIOS15 {
            ViewThatFits(in: .horizontal) {
                HStack { actions; locationsButton }
                VStack(alignment: .leading) {
                    HStack { actions }
                    locationsButton
                }
                VStack(alignment: .leading) { actions; locationsButton }
            }
        } else if typeSize.isAccessibilitySize {
            VStack(alignment: .leading) { actions; locationsButton }
        } else {
            VStack(alignment: .leading) {
                HStack { actions }
                locationsButton
            }
        }
    }

    @ViewBuilder private var actions: some View {
        if model.selecting {
            let all = model.selection.includesPage(model.entries, at: model.location)
            Button(all ? "取消本页" : "本页全选") { model.togglePage() }
                .buttonStyle(.bordered)
                .disabled(!model.hasFiles)
                .accessibilityIdentifier("files.selectPage")
                .measuredForLayoutCheck("fileSelectPage")
            Button {
                review = FileReview(token: model.pickerToken, kind: .download)
            } label: {
                Text("下载 (\(model.selection.items.count))").foregroundStyle(palette.onAccent)
            }
            .buttonStyle(.borderedProminent)
            .disabled(model.selection.items.isEmpty)
            .accessibilityIdentifier("files.downloadSelection")
            .measuredForLayoutCheck("fileDownloadSelection")
        } else {
            transferActions
        }
    }

    @ViewBuilder private var transferActions: some View {
        if model.offerLegacy {
            Button("打开旧版传输目录") { model.openLegacyFolder() }
                .buttonStyle(.bordered).accessibilityIdentifier("files.legacy")
        } else if model.legacy || model.location != nil {
            Button { pick(nil) } label: {
                Label("上传文件", systemImage: "arrow.up.doc")
                    .foregroundStyle(palette.onAccent)
            }
            .buttonStyle(.borderedProminent)
            .disabled(!model.canUpload)
            .accessibilityIdentifier("files.upload")
            .measuredForLayoutCheck("fileUpload")
        }
        if model.legacy || model.location != nil || model.unconfirmedName != nil {
            Button(model.unconfirmedName == nil ? "刷新目录" : "刷新核对") { model.load(0) }
                .buttonStyle(.bordered)
                .accessibilityIdentifier("files.refresh")
                .measuredForLayoutCheck("fileRefresh")
        }
    }

    @ViewBuilder private var locationsButton: some View {
        if !model.legacy && !model.selecting && model.unconfirmedName == nil {
            Button("刷新位置") { model.refreshPermissions() }
                .buttonStyle(.bordered)
                .accessibilityIdentifier("files.locations")
                .measuredForLayoutCheck("fileLocations")
                .accessibilityHint("重新读取被控电脑为这台设备开放的位置，不会重新上传文件")
        }
    }

    private var transferProgress: some View {
        HStack(spacing: 12) {
            if let progress = model.progress, progress.total > 0 {
                VStack(alignment: .leading, spacing: 4) {
                    ProgressView(value: Double(progress.completed), total: Double(progress.total))
                    Text("\(bytes(progress.completed)) / \(bytes(progress.total))")
                        .font(.caption.monospacedDigit()).foregroundStyle(muted)
                }
            } else {
                ProgressView().controlSize(.small)
                Spacer()
            }
            Button(role: .cancel) { model.cancel() } label: { actionLabel(model.cancelTitle) }
                .accessibilityIdentifier("files.cancel")
        }
    }

    private func fileRow(_ entry: PCFileEntry) -> some View {
        let checked = model.selecting && model.selection.contains(entry, at: model.location)
        return Button {
            if entry.isDirectory { model.open(entry) }
            else if model.selecting { model.toggleFile(entry) }
            else { pick(entry) }
        } label: {
            HStack(spacing: 10) {
                Image(systemName: entry.root != nil ? "externaldrive" : (entry.isDirectory ? "folder" : "doc"))
                    .foregroundStyle(entry.isDirectory ? accent : muted)
                VStack(alignment: .leading, spacing: 3) {
                    Text(entry.name).lineLimit(2).truncationMode(.middle)
                    Text(description(entry)).font(.caption).foregroundStyle(muted)
                }
                Spacer(minLength: 0)
                if entry.isDirectory { Image(systemName: "chevron.right").accessibilityLabel("打开") }
                else if model.selecting {
                    Image(systemName: checked ? "checkmark.circle.fill" : "circle")
                        .foregroundStyle(checked ? accent : muted)
                        .accessibilityHidden(true)
                } else { Image(systemName: "arrow.down.to.line").accessibilityLabel("下载") }
            }
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(checked ? .isSelected : [])
        .disabled(model.busy)
    }

    private var pagination: some View {
        HStack {
            Button { model.load(max(0, model.offset - 64)) } label: { actionLabel("上一页") }
                .disabled(model.offset == 0)
            Spacer(minLength: 4)
            Text("第 \(model.offset / 64 + 1) 页").font(.caption.monospacedDigit()).foregroundStyle(muted)
            Spacer(minLength: 4)
            Button { model.load(model.offset + model.entries.count) } label: { actionLabel("下一页") }
                .disabled(!model.more)
        }
        .padding(.horizontal, 16).padding(.vertical, 6)
    }

    private func pick(_ entry: PCFileEntry?, batch: Bool = false) {
        guard !model.busy, !picking, batch == model.selecting else { return }
        download = entry
        if !batch { approvedDownloads = nil }
        pickerToken = model.pickerToken
        picking = true
    }

    private func finishReview() {
        guard let action = confirmed else { return }
        confirmed = nil
        guard action.token == model.pickerToken, !model.busy else {
            approvedDownloads = nil
            failedSelection = true
            return
        }
        switch action.kind {
        case .upload(let files): model.upload(files)
        case .download: pick(nil, batch: true)
        case .results: break
        }
    }

    private var pathBar: some View {
        HStack(spacing: 6) {
            if model.hasParent {
                Button { model.goUp() } label: {
                    Image(systemName: "arrow.up")
                        #if os(iOS)
                        .frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
                        #endif
                }
                .accessibilityLabel("上一级").accessibilityIdentifier("files.up")
                Menu {
                    if model.device { Button("所有位置") { model.ancestor(-1) } }
                    ForEach(model.trail.indices, id: \.self) { index in
                        Button(model.trail[index]) { model.ancestor(index) }
                    }
                } label: {
                    Text(model.trail.joined(separator: "  ›  ")).lineLimit(1).truncationMode(.head)
                        #if os(iOS)
                        .frame(minHeight: 44).contentShape(Rectangle())
                        #endif
                }
                .accessibilityIdentifier("files.path")
            } else {
                Label(model.trail.first ?? "所有位置", systemImage: "folder")
                    .lineLimit(1).truncationMode(.middle)
                    .accessibilityIdentifier("files.path")
            }
            Spacer(minLength: 0)
            if model.location != nil && !model.writable {
                Label("只读", systemImage: "lock").font(.caption).foregroundStyle(muted).fixedSize()
            }
        }.disabled(model.busy)
    }

    private func description(_ entry: PCFileEntry) -> String {
        if let root = entry.root { return root.writable ? "可下载和上传" : "只读，可下载" }
        return entry.isDirectory ? "文件夹" : bytes(entry.size)
    }

    private func actionLabel(_ title: String) -> some View {
        Text(title)
            #if os(iOS)
            .frame(minWidth: 44, minHeight: 44)
            .contentShape(Rectangle())
            #endif
            .fixedSize()
    }

    private func bytes(_ value: Int64) -> String {
        FileReview.sizeLabel(value)
    }
}
