import OfficeDisplayCore
import SwiftUI
import UniformTypeIdentifiers

protocol FileBrowserClient {
    func list(offset: Int) async throws -> PCFilePage
    func upload(_ url: URL, progress: @escaping FileProgress) async throws -> String
    func download(_ name: String, to folder: URL, progress: @escaping FileProgress) async throws -> String
}

extension PCFiles: FileBrowserClient {}

struct FileTarget: Identifiable {
    let id = UUID()
    let address: String
    let model: FileBrowserModel

    @MainActor init(address: String, client: any FileBrowserClient) {
        self.address = address
        model = FileBrowserModel(client)
    }
}

@MainActor
final class FileBrowserModel: ObservableObject {
    private enum Phase { case idle, listing, uploading, downloading, refreshingAfterSave }
    private let client: any FileBrowserClient
    @Published private(set) var entries = [PCFileEntry]()
    @Published private(set) var more = false
    @Published private(set) var offset = 0
    @Published private var phase = Phase.idle
    @Published private(set) var unconfirmedName: String?
    @Published private(set) var status = ""
    @Published private(set) var progress: (completed: Int64, total: Int64)?
    private var operation: Task<Void, Never>?
    private var token = UUID()
    private var closed = false

    init(_ client: any FileBrowserClient) { self.client = client }

    var busy: Bool { phase != .idle }
    var awaitingReceipt: Bool {
        guard phase == .uploading, let progress else { return false }
        return progress.completed == progress.total
    }
    var cancelTitle: String {
        if phase == .refreshingAfterSave { return "停止刷新" }
        return awaitingReceipt ? "停止等待" : "取消"
    }

    func load(_ start: Int) {
        run(.listing, "正在读取对方传输文件夹…") { [client] model, _ in
            let page = try await client.list(offset: start)
            try Task.checkCancellation()
            model.entries = page.entries
            model.more = page.more
            model.offset = start
            if model.unconfirmedName != nil {
                return "请核对文件名、大小和带编号的副本。刷新列表不会重新上传。"
            }
            return page.entries.isEmpty ? "本页没有可用文件" : "选择文件下载到本机"
        }
    }

    func transfer(selected: URL, download: PCFileEntry?) {
        guard !busy, !closed else { return }
        unconfirmedName = nil
        let title = download.map { "正在下载 \($0.name)" } ?? "正在上传 \(selected.lastPathComponent)"
        run(download == nil ? .uploading : .downloading, title) { [client] model, update in
            let saved: String
            do {
                let scoped = selected.startAccessingSecurityScopedResource()
                defer { if scoped { selected.stopAccessingSecurityScopedResource() } }
                if let download {
                    let name = try await client.download(download.name, to: selected, progress: update)
                    return "已校验并保存到 \(selected.lastPathComponent) / \(name)"
                }
                saved = try await client.upload(selected, progress: update)
            } catch TransferError.uploadUnconfirmed {
                model.unconfirmedName = selected.lastPathComponent
                throw TransferError.uploadUnconfirmed
            }
            let receipt = "对方已校验并保存 \(saved)"
            model.phase = .refreshingAfterSave
            model.progress = nil
            model.status = receipt + "，正在刷新列表…"
            guard let page = try? await client.list(offset: 0), !Task.isCancelled else {
                return receipt + "。列表尚未刷新。"
            }
            model.entries = page.entries
            model.more = page.more
            model.offset = 0
            return receipt
        }
    }

    private func run(_ phase: Phase, _ title: String,
                     action: @escaping @MainActor (FileBrowserModel, @escaping FileProgress) async throws -> String) {
        guard !busy, !closed else { return }
        self.phase = phase
        progress = nil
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
                switch phase {
                case .uploading: self.status = "已取消上传"
                case .downloading: self.status = "已取消下载，未保存新文件"
                default: self.status = "已取消刷新"
                }
            } catch {
                self.status = (error as? TransferError)?.errorDescription ?? "文件不可用或连接失败，请刷新重试"
            }
        }
    }

    func cancel() { operation?.cancel() }

    func close() {
        closed = true
        cancel()
    }

    func finishReview() {
        guard !busy, unconfirmedName != nil else { return }
        unconfirmedName = nil
        status = "已收起核对提示"
    }
}

struct FileBrowser: View {
    let address: String
    @Environment(\.dismiss) private var dismiss
    @ObservedObject private var model: FileBrowserModel
    @State private var picking = false
    @State private var download: PCFileEntry?
    @State private var failedSelection = false

    init(target: FileTarget) {
        address = target.address
        model = target.model
    }

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                VStack(alignment: .leading, spacing: 10) {
                    Label(address, systemImage: "desktopcomputer")
                        .font(.headline).lineLimit(1).truncationMode(.middle)
                    HStack {
                        Button {
                            download = nil
                            picking = true
                        } label: { Label("上传文件", systemImage: "arrow.up.doc") }
                        .buttonStyle(.borderedProminent)
                        .accessibilityIdentifier("files.upload")
                        Button(model.unconfirmedName == nil ? "刷新" : "刷新核对") { model.load(0) }
                            .buttonStyle(.bordered)
                            .accessibilityIdentifier("files.refresh")
                        Spacer()
                        if model.busy { ProgressView().controlSize(.small) }
                    }.disabled(model.busy)
                    if let name = model.unconfirmedName {
                        HStack {
                            Label("待核对 · \(name)", systemImage: "exclamationmark.triangle")
                                .font(.callout.bold()).lineLimit(1).truncationMode(.middle)
                                .accessibilityIdentifier("files.unconfirmed")
                            Spacer()
                            Button { model.finishReview() } label: { actionLabel("收起提示") }
                                .disabled(model.busy)
                                .accessibilityIdentifier("files.dismissWarning")
                        }
                    }
                    Text(model.awaitingReceipt ? "正在等待对方校验并确认保存…" : model.status)
                        .font(.callout).foregroundStyle(.secondary)
                        .lineLimit(3).truncationMode(.middle)
                        .accessibilityIdentifier("files.status")
                    if model.busy {
                        HStack {
                            if let progress = model.progress, progress.total > 0 {
                                ProgressView(value: Double(progress.completed), total: Double(max(1, progress.total)))
                                Text("\(bytes(progress.completed)) / \(bytes(progress.total))")
                                    .font(.caption.monospacedDigit())
                            }
                            Button(role: .cancel) { model.cancel() } label: { actionLabel(model.cancelTitle) }
                                .accessibilityIdentifier("files.cancel")
                        }
                    }
                }.padding()
                Divider()
                List(model.entries) { entry in
                    Button {
                        download = entry
                        picking = true
                    } label: {
                        HStack {
                            Image(systemName: "doc")
                            VStack(alignment: .leading) {
                                Text(entry.name).lineLimit(2).truncationMode(.middle)
                                Text(bytes(entry.size)).font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                            Image(systemName: "arrow.down.to.line").accessibilityLabel("下载")
                        }
                        .contentShape(Rectangle())
                    }.buttonStyle(.plain).disabled(model.busy)
                }.listStyle(.plain)
                if model.more || model.offset > 0 {
                    HStack {
                        Button("上一页") { model.load(max(0, model.offset - 64)) }.disabled(model.offset == 0)
                        Spacer()
                        Text("第 \(model.offset / 64 + 1) 页")
                        Spacer()
                        Button("下一页") { model.load(model.offset + model.entries.count) }.disabled(!model.more)
                    }.disabled(model.busy).padding()
                }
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
        .onAppear { model.load(0) }
        .onDisappear { model.cancel() }
        .fileImporter(isPresented: $picking, allowedContentTypes: download == nil ? [.data] : [.folder]) { result in
            switch result {
            case .success(let url): model.transfer(selected: url, download: download)
            case .failure: failedSelection = true
            }
        }
        .alert("无法读取所选文件或文件夹", isPresented: $failedSelection) { Button("好") {} }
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
