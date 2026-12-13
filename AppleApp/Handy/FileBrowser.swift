import OfficeDisplayCore
import SwiftUI
import UniformTypeIdentifiers

struct FileTarget: Identifiable {
    let id = UUID()
    let address: String
    let client: PCFiles
}

@MainActor
private final class FileBrowserModel: ObservableObject {
    private let client: PCFiles
    @Published private(set) var entries = [PCFileEntry]()
    @Published private(set) var more = false
    @Published private(set) var offset = 0
    @Published private(set) var busy = false
    @Published private(set) var status = ""
    @Published private(set) var progress: (completed: Int64, total: Int64)?
    private var operation: Task<Void, Never>?
    private var token = UUID()

    init(_ client: PCFiles) { self.client = client }

    func load(_ start: Int) {
        run("正在读取对方传输文件夹…") { [client] model, _ in
            let page = try await client.list(offset: start)
            try Task.checkCancellation()
            model.entries = page.entries
            model.more = page.more
            model.offset = start
            return page.entries.isEmpty ? "本页没有可用文件" : "选择文件下载到本机"
        }
    }

    func transfer(selected: URL, download: PCFileEntry?) {
        let title = download.map { "正在下载 \($0.name)" } ?? "正在上传 \(selected.lastPathComponent)"
        run(title) { [client] model, update in
            let scoped = selected.startAccessingSecurityScopedResource()
            defer { if scoped { selected.stopAccessingSecurityScopedResource() } }
            if let download {
                let name = try await client.download(download.name, to: selected, progress: update)
                return "已校验并保存到 \(selected.lastPathComponent) / \(name)"
            }
            let saved = try await client.upload(selected, progress: update)
            // A failed refresh must not make a completed upload look like a failed transfer.
            if let page = try? await client.list(), !Task.isCancelled {
                model.entries = page.entries
                model.more = page.more
                model.offset = 0
            }
            return "对方已校验并保存 \(saved)"
        }
    }

    private func run(_ title: String,
                     action: @escaping @MainActor (FileBrowserModel, @escaping FileProgress) async throws -> String) {
        guard !busy else { return }
        busy = true
        progress = nil
        status = title
        let current = UUID()
        token = current
        let (updates, sender) = AsyncStream<(Int64, Int64)>.makeStream(bufferingPolicy: .bufferingNewest(1))
        operation = Task { [weak self] in
            guard let self else { return }
            let reader = Task { [weak self] in
                for await event in updates {
                    guard let self, self.token == current, self.busy else { return }
                    self.progress = event
                    try? await Task.sleep(nanoseconds: 100_000_000)
                }
            }
            defer {
                sender.finish()
                reader.cancel()
                self.busy = false
                self.operation = nil
                self.progress = nil
            }
            do {
                self.status = try await action(self) { sent, total in sender.yield((sent, total)) }
            } catch {
                if Task.isCancelled { self.status = "已取消，请刷新确认对方文件状态" }
                else { self.status = (error as? TransferError)?.errorDescription ?? "文件不可用或连接失败，请刷新重试" }
            }
        }
    }

    func cancel() { operation?.cancel() }
}

struct FileBrowser: View {
    let address: String
    @Environment(\.dismiss) private var dismiss
    @StateObject private var model: FileBrowserModel
    @State private var picking = false
    @State private var download: PCFileEntry?
    @State private var failedSelection = false

    init(target: FileTarget) {
        address = target.address
        _model = StateObject(wrappedValue: FileBrowserModel(target.client))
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
                        Button("刷新") { model.load(0) }
                            .buttonStyle(.bordered)
                        Spacer()
                        if model.busy { ProgressView().controlSize(.small) }
                    }.disabled(model.busy)
                    Text(model.status).font(.callout).foregroundStyle(.secondary)
                    if model.busy {
                        HStack {
                            if let progress = model.progress {
                                ProgressView(value: Double(progress.completed), total: Double(max(1, progress.total)))
                                Text("\(bytes(progress.completed)) / \(bytes(progress.total))")
                                    .font(.caption.monospacedDigit())
                            }
                            Button("取消", role: .cancel) { model.cancel() }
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
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("关闭") { dismiss() } } }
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

    private func bytes(_ value: Int64) -> String {
        ByteCountFormatter.string(fromByteCount: value, countStyle: .file)
    }
}
