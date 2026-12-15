import OfficeDisplayCore
import SwiftUI
import UniformTypeIdentifiers

protocol FileBrowserClient {
    func list(offset: Int) async throws -> PCFilePage
    func upload(_ url: URL, progress: @escaping FileProgress) async throws -> String
    func download(_ name: String, to folder: URL, progress: @escaping FileProgress) async throws -> String
}

protocol DeviceFileBrowserClient: FileBrowserClient {
    var browser: Bool { get }
    func browse(_ location: PCFileLocation?, offset: Int, requiringDevice: Bool) async throws -> PCFileListing
    func requestDiskAccess(writable: Bool) async throws -> PCDiskAccess
    func upload(_ url: URL, in location: PCFileLocation, progress: @escaping FileProgress) async throws -> String
    func download(_ name: String, from location: PCFileLocation, to folder: URL,
                  progress: @escaping FileProgress) async throws -> String
}

extension PCFiles: DeviceFileBrowserClient {}

struct FileTarget: Identifiable {
    let id = UUID()
    let address: String
    let model: FileBrowserModel

    @MainActor init(address: String, client: any FileBrowserClient, allowDiskRequests: Bool = true) {
        self.address = address
        model = FileBrowserModel(client, allowDiskRequests: allowDiskRequests)
    }
}

@MainActor
final class FileBrowserModel: ObservableObject {
    private enum Phase { case idle, listing, uploading, downloading, refreshingAfterSave, requesting, verifying }
    private let client: any FileBrowserClient
    private let browser: (any DeviceFileBrowserClient)?
    @Published private(set) var location: PCFileLocation?
    @Published private(set) var device = false
    @Published private(set) var writable = false
    @Published private(set) var legacy = false
    @Published private(set) var offerLegacy = false
    @Published private(set) var entries = [PCFileEntry]()
    @Published private(set) var more = false
    @Published private(set) var offset = 0
    @Published private var phase = Phase.idle
    @Published private(set) var unconfirmedName: String?
    @Published private(set) var status = ""
    @Published private(set) var certificateChange: PCFingerprintChange?
    @Published private(set) var hasError = false
    @Published private(set) var progress: (completed: Int64, total: Int64)?
    private var operation: Task<Void, Never>?
    private var token = UUID()
    private var closed = false
    private var allowDiskRequests: Bool
    private var hasFileGrant = false
    private var deviceWritable = false
    private var usedBrowser = false

    init(_ client: any FileBrowserClient, allowDiskRequests: Bool = true) {
        self.allowDiskRequests = allowDiskRequests
        self.client = client
        browser = client as? any DeviceFileBrowserClient
        legacy = browser?.browser != true
        writable = legacy
    }

    var busy: Bool { phase != .idle }
    var canUpload: Bool { !busy && !closed && writable && (legacy || location != nil) }
    var canRequestDisk: Bool {
        guard allowDiskRequests, !busy, !closed, hasFileGrant, !legacy, unconfirmedName == nil else { return false }
        return !deviceWritable
    }
    var hasParent: Bool { location != nil && (device || location?.path.isEmpty == false) }
    var trail: [String] {
        guard let location else { return [legacy ? "传输目录" : "所有位置"] }
        return [location.label] + location.path
    }
    var awaitingReceipt: Bool {
        guard phase == .uploading, let progress else { return false }
        return progress.completed == progress.total
    }
    var cancelTitle: String {
        if phase == .requesting { return "取消申请" }
        if phase == .verifying { return "停止核对" }
        if phase == .refreshingAfterSave { return "停止刷新" }
        return awaitingReceipt ? "停止等待" : "取消"
    }

    func load(_ start: Int) { show(location, offset: start) }

    func open(_ entry: PCFileEntry) {
        guard !busy, !closed, !legacy, entry.isDirectory, entries.contains(entry) else { return }
        do {
            if let root = entry.root { show(root) }
            else if let location { show(try location.child(entry.name)) }
        } catch {
            hasError = true
            status = "该目录路径超出支持范围"
        }
    }

    func ancestor(_ depth: Int) {
        guard !busy, !closed, let location else { return }
        if depth == -1 && device { show(nil) }
        else if let parent = try? location.ancestor(depth) { show(parent) }
    }

    func goUp() {
        guard let location, hasParent else { return }
        ancestor(location.path.count - 1)
    }

    func openLegacyFolder() {
        guard offerLegacy, !busy, !closed, location == nil else { return }
        legacy = true
        offerLegacy = false
        show(nil)
    }

    private func discardLocations() {
        hasFileGrant = false
        deviceWritable = false
        writable = false
        device = false
        location = nil
        entries = []
        more = false
        offset = 0
        offerLegacy = false
    }

    /// A receipt can never unlock an existing directory or repeat a transfer.
    /// Only explicitly opening a root from the new listing permits a file action.
    func requestDiskAccess(writable: Bool) {
        guard canRequestDisk, let browser, !device || writable else { return }
        let choice = writable ? "上传和下载" : "只读浏览"
        run(.requesting, "申请\(choice)，等待对方在电脑上确认，最长 60 秒…") { model, _ in
            let answer = try await browser.requestDiskAccess(writable: writable)
            try Task.checkCancellation()
            switch answer {
            case .granted(let canWrite):
                model.discardLocations()
                model.phase = .verifying
                model.status = "对方已回复，正在重新核对磁盘权限…"
                try await model.update(nil, offset: 0, reviewedWrite: canWrite)
                let writableRoot = model.entries.contains { $0.root?.writable == true }
                if !writableRoot { return "当前磁盘只读，请选择位置下载文件" }
                return "已获临时磁盘访问，请选择位置，上传以各目录权限为准"
            case .denied:
                model.hasError = true
                return "对方未同意磁盘申请，原有文件权限不变"
            case .expired:
                model.hasError = true
                return "申请已过期。请先确认对方能在电脑上审批"
            case .busy:
                model.hasError = true
                return "对方正在处理其他申请，稍后可手动申请"
            case .unsupported:
                model.hasError = true
                model.allowDiskRequests = false
                return "此版本不支持在线申请，请在对方电脑本机开放磁盘，再刷新位置"
            }
        }
    }

    private func update(_ target: PCFileLocation?, offset: Int, reviewedWrite: Bool? = nil) async throws {
        let page: PCFilePage
        if let browser, !legacy {
            let listing = try await browser.browse(target, offset: offset, requiringDevice: reviewedWrite != nil)
            try Task.checkCancellation()
            if let reviewedWrite {
                guard listing.device, listing.location == nil,
                      reviewedWrite || !listing.deviceWritable
                else { throw TransferError.permission }
            }
            hasFileGrant = true
            usedBrowser = true
            location = listing.location
            device = listing.device
            deviceWritable = listing.deviceWritable
            writable = listing.writable
            page = listing.page
        } else {
            guard legacy, target == nil else { throw TransferError.permission }
            page = try await client.list(offset: offset)
            try Task.checkCancellation()
            writable = true
        }
        offerLegacy = false
        entries = page.entries
        more = page.more
        self.offset = offset
    }

    private func show(_ target: PCFileLocation?, offset start: Int = 0) {
        run(.listing, "正在读取对方目录…") { model, _ in
            let changed = model.location != target
            do {
                try await model.update(target, offset: start)
            } catch TransferError.permission {
                // Old Mac receivers also use -2 for unknown codecs. Never infer a
                // protocol downgrade from that ambiguous response or repeat an operation.
                model.offerLegacy = !model.legacy && !model.usedBrowser && target == nil && model.location == nil && model.entries.isEmpty
                model.writable = false
                throw TransferError.permission
            }
            if changed { model.unconfirmedName = nil }
            if model.unconfirmedName != nil {
                return "请核对文件名、大小和带编号的副本。刷新列表不会重新上传。"
            }
            if model.device && model.location == nil { return "请选择要浏览的位置" }
            if model.legacy { return "旧版传输目录 · 仅显示普通文件" }
            if !model.writable { return model.entries.isEmpty ? "当前只读，本页没有可用文件" : "当前只读，可下载文件" }
            if model.entries.isEmpty { return "本页没有可用文件" }
            if !model.device { return "仅传输目录 · 其他位置需在被控端临时开放" }
            return "选择文件下载，上传同名文件时自动编号"
        }
    }

    func transfer(selected: URL, download: PCFileEntry?) {
        guard !busy, !closed else { return }
        if let download {
            guard !download.isDirectory, entries.contains(download) else { return }
        } else if !canUpload { return }
        let folder = location
        let tree = legacy ? nil : browser
        guard legacy || (tree != nil && folder != nil) else { return }
        unconfirmedName = nil
        let title = download.map { "正在下载 \($0.name)" } ?? "正在上传 \(selected.lastPathComponent)"
        run(download == nil ? .uploading : .downloading, title) { [client] model, update in
            let saved: String
            do {
                let scoped = selected.startAccessingSecurityScopedResource()
                defer { if scoped { selected.stopAccessingSecurityScopedResource() } }
                if let download {
                    let name: String
                    if let tree, let folder {
                        name = try await tree.download(download.name, from: folder, to: selected, progress: update)
                    } else {
                        name = try await client.download(download.name, to: selected, progress: update)
                    }
                    return "已校验并保存到 \(selected.lastPathComponent) / \(name)"
                }
                if let tree, let folder {
                    saved = try await tree.upload(selected, in: folder, progress: update)
                } else {
                    saved = try await client.upload(selected, progress: update)
                }
            } catch TransferError.uploadUnconfirmed {
                model.unconfirmedName = selected.lastPathComponent
                throw TransferError.uploadUnconfirmed
            } catch TransferError.permission {
                model.writable = false
                throw TransferError.permission
            }
            let receipt = "对方已校验并保存 \(saved)"
            model.phase = .refreshingAfterSave
            model.progress = nil
            model.status = receipt + "，正在刷新列表…"
            do { try await model.update(folder, offset: 0) }
            catch {
                if let transfer = error as? TransferError, transfer == .permission {
                    model.discardLocations()
                }
                model.hasError = !Task.isCancelled
                if !model.closed && !Task.isCancelled { model.certificateChange = error as? PCFingerprintChange }
                return receipt + "。列表尚未刷新。"
            }
            return receipt
        }
    }

    private func run(_ phase: Phase, _ title: String,
                     action: @escaping @MainActor (FileBrowserModel, @escaping FileProgress) async throws -> String) {
        guard !busy, !closed else { return }
        self.phase = phase
        certificateChange = nil
        progress = nil
        hasError = false
        status = title
        let current = UUID()
        token = current
        let (updates, sender) = AsyncStream<(Int64, Int64)>.makeStream(bufferingPolicy: .bufferingNewest(1))
        operation = Task { [weak self] in
            guard let self else { return }
            let reader = Task { [weak self] in
                for await event in updates {
                    guard let self, self.token == current, self.phase == phase else { return }
                    self.progress = event
                    try? await Task.sleep(nanoseconds: 100_000_000)
                }
            }
            defer {
                sender.finish()
                reader.cancel()
                self.phase = .idle
                self.operation = nil
                self.progress = nil
            }
            do {
                try Task.checkCancellation()
                self.status = try await action(self) { sent, total in sender.yield((sent, total)) }
            } catch is CancellationError {
                switch self.phase {
                case .requesting: self.status = "已取消申请。若对方已确认，请刷新核对位置"
                case .verifying: self.status = "已停止核对，请刷新位置确认权限"
                case .uploading: self.status = "已取消上传"
                case .downloading: self.status = "已取消下载，未保存新文件"
                default: self.status = "已取消刷新"
                }
            } catch {
                self.hasError = true
                if !self.closed && !Task.isCancelled { self.certificateChange = error as? PCFingerprintChange }
                let transfer = error as? TransferError
                if (self.usedBrowser && transfer == .permission) || self.certificateChange != nil || transfer == .identity {
                    self.discardLocations()
                }
                if self.certificateChange == nil, transfer != .identity, self.phase == .verifying {
                    self.status = "磁盘权限已变化或位置核对失败，请刷新。未开始传输"
                } else if self.phase == .requesting && transfer == .timeout {
                    self.status = "磁盘申请超时，请刷新位置核对结果"
                } else if self.phase == .requesting && transfer == .peer {
                    self.status = "申请未完成，请在对方电脑本机核对文件权限"
                } else {
                    self.status = self.certificateChange?.description ?? transfer?.errorDescription
                        ?? "文件不可用或连接失败，请刷新重试"
                }
            }
        }
    }

    func cancel() {
        certificateChange = nil
        operation?.cancel()
    }

    func close() {
        closed = true
        cancel()
    }

    func finishReview() {
        guard !busy, unconfirmedName != nil else { return }
        unconfirmedName = nil
        hasError = false
        status = "已收起核对提示"
    }
}

struct FileBrowser: View {
    let address: String
    @Environment(\.dismiss) private var dismiss
    @ObservedObject private var model: FileBrowserModel
    @State private var picking = false
    @State private var download: PCFileEntry?
    @State private var pickedLocation: PCFileLocation?
    @State private var pickedLegacy = false
    @State private var appeared = false
    @State private var failedSelection = false
    @State private var requestingDisk = false

    init(target: FileTarget) {
        address = target.address
        model = target.model
    }

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dynamicTypeSize) private var typeSize

    private func color(_ dark: UInt32, _ light: UInt32) -> Color {
        let value = colorScheme == .dark ? dark : light
        return Color(red: Double(value >> 16) / 255, green: Double(value >> 8 & 255) / 255,
                     blue: Double(value & 255) / 255)
    }

    private var canvas: Color { color(0x0b1220, 0xf4f7fb) }
    private var surface: Color { color(0x111d30, 0xffffff) }
    private var accent: Color { color(0x81e2cc, 0x07685b) }
    private var muted: Color { color(0xa9bdd6, 0x415977) }
    private var warning: Color { color(0xffc5a2, 0xa23314) }

    var body: some View {
        NavigationStack {
            GeometryReader { viewport in
                // A fixed header can consume an entire landscape or split-screen window.
                let scrolling = viewport.size.height < 420 || typeSize.isAccessibilitySize
                VStack(spacing: 0) {
                    if !scrolling { controls }
                    ScrollViewReader { proxy in
                        List {
                            if scrolling {
                                controls
                                    .buttonStyle(.borderless)
                                    .listRowInsets(EdgeInsets())
                                    .listRowBackground(canvas)
                                    .id("files.controls")
                            }
                            ForEach(model.entries) { entry in
                                fileRow(entry).listRowBackground(surface)
                            }
                        }
                        .listStyle(.plain)
                        .scrollContentBackground(.hidden)
                        .onChange(of: model.busy) { busy in
                            if scrolling && busy { proxy.scrollTo("files.controls", anchor: .top) }
                        }
                    }
                    if !model.busy && (model.more || model.offset > 0) { pagination }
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
                    Button("关闭") { model.close(); dismiss() }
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
        .fileImporter(isPresented: $picking, allowedContentTypes: download == nil ? [.data] : [.folder]) { result in
            switch result {
            case .success(let url):
                guard pickedLocation == model.location, pickedLegacy == model.legacy else {
                    failedSelection = true
                    return
                }
                model.transfer(selected: url, download: download)
            case .failure: failedSelection = true
            }
        }
        .alert("无法读取所选文件或文件夹", isPresented: $failedSelection) { Button("好") {} }
        .confirmationDialog("申请临时磁盘访问", isPresented: $requestingDisk, titleVisibility: .visible) {
            if !model.device {
                Button("只读浏览") { model.requestDiskAccess(writable: false) }
                    .accessibilityIdentifier("files.askRead")
            }
            Button("申请上传和下载") { model.requestDiskAccess(writable: true) }
                .accessibilityIdentifier("files.askWrite")
            Button("取消", role: .cancel) {}
        } message: {
            Text("由对方在电脑上选择范围和时间，审批期间远程操作会暂停。上传需要单独批准。")
        }
    }

    private var controls: some View {
        VStack(alignment: .leading, spacing: 8) {
            Label(address, systemImage: "desktopcomputer")
                .font(.headline).lineLimit(1).truncationMode(.middle)
            pathBar
            ViewThatFits(in: .horizontal) {
                HStack { actions }
                VStack(alignment: .leading) { actions }
            }.disabled(model.busy)
            if let name = model.unconfirmedName {
                HStack {
                    Label("待核对 · \(name)", systemImage: "exclamationmark.triangle")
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

    @ViewBuilder private var actions: some View {
        if model.offerLegacy {
            Button("打开旧版传输目录") { model.openLegacyFolder() }
                .buttonStyle(.bordered).accessibilityIdentifier("files.legacy")
        } else if model.legacy || model.location != nil {
            Button { pick(nil) } label: {
                Label("上传文件", systemImage: "arrow.up.doc")
                    .foregroundStyle(color(0x0b1220, 0xffffff))
            }
            .buttonStyle(.borderedProminent)
            .disabled(!model.canUpload)
            .accessibilityIdentifier("files.upload")
        }
        Button(model.unconfirmedName == nil ? "刷新" : "刷新核对") { model.load(0) }
            .buttonStyle(.bordered)
            .accessibilityIdentifier("files.refresh")
        if model.canRequestDisk {
            Button { requestingDisk = true } label: {
                Text(model.device ? "申请上传" : "申请磁盘访问").fixedSize()
            }
            .buttonStyle(.bordered)
            .accessibilityIdentifier("files.askAccess")
            .accessibilityHint("申请对方临时开放本地磁盘，等待对方在电脑上确认")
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
        Button {
            if entry.isDirectory { model.open(entry) }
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
                else { Image(systemName: "arrow.down.to.line").accessibilityLabel("下载") }
            }
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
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

    private func pick(_ entry: PCFileEntry?) {
        guard !model.busy, !picking else { return }
        download = entry
        pickedLocation = model.location
        pickedLegacy = model.legacy
        picking = true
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
        ByteCountFormatter.string(fromByteCount: value, countStyle: .file)
    }
}
