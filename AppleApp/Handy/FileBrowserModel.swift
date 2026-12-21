import Combine
import Foundation
import OfficeDisplayCore

protocol FileBrowserClient {
    func list(offset: Int) async throws -> PCFilePage
    func upload(_ url: URL, progress: @escaping FileProgress) async throws -> String
    func download(_ item: PCDownload, to folder: URL, progress: @escaping FileProgress) async throws -> String
}

protocol DeviceFileBrowserClient: FileBrowserClient {
    var browser: Bool { get }
    func browse(_ location: PCFileLocation?, offset: Int, requiringDevice: Bool) async throws -> PCFileListing
    func upload(_ url: URL, in location: PCFileLocation, progress: @escaping FileProgress) async throws -> String
}

extension PCFiles: DeviceFileBrowserClient {}

struct FileTarget: Identifiable {
    let id = UUID()
    let address: String
    let model: FileBrowserModel

    @MainActor init(address: String, client: any FileBrowserClient, temporary: Bool = false) {
        self.address = address
        model = FileBrowserModel(client, temporary: temporary)
    }
}

@MainActor
final class FileBrowserModel: ObservableObject {
    private enum Phase { case idle, listing, uploading, downloading, refreshingAfterSave }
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
    private(set) var unconfirmedFolder = ""
    @Published private(set) var status = ""
    @Published private(set) var certificateChange: PCFingerprintChange?
    @Published private(set) var hasError = false
    @Published private(set) var progress: (completed: Int64, total: Int64)?
    @Published private(set) var selection = PCDownloadSelection()
    @Published private(set) var selecting = false
    @Published private(set) var report: FileTransferReport?
    private var currentFile = 0
    private var operation: Task<Void, Never>?
    private var token = UUID()
    private var closed = false
    private let temporary: Bool
    @Published private(set) var visitEnded = false
    private var deviceWritable = false
    private var usedBrowser = false

    init(_ client: any FileBrowserClient, temporary: Bool = false) {
        self.temporary = temporary
        self.client = client
        browser = client as? any DeviceFileBrowserClient
        legacy = browser?.browser != true
        writable = legacy
    }

    var busy: Bool { phase != .idle }
    var hasFiles: Bool { entries.contains { !$0.isDirectory } }
    var pickerToken: UUID { token }
    var canUpload: Bool {
        !busy && !closed && !selecting && unconfirmedName == nil && writable && (legacy || location != nil)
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
        if phase == .refreshingAfterSave { return "停止刷新" }
        return awaitingReceipt ? "停止等待" : "取消"
    }

    func load(_ start: Int) { show(location, offset: start) }

    func open(_ entry: PCFileEntry) {
        guard !busy, !closed, !legacy, entry.isDirectory,
              entries.contains(where: { $0.id == entry.id && $0 == entry }) else { return }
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
        clearSelection()
        deviceWritable = false
        writable = false
        device = false
        location = nil
        entries = []
        more = false
        offset = 0
        offerLegacy = false
    }

    /// Each visit is bound to one short-lived receiver. Losing contact does
    /// not prove revocation, but the old page can no longer assume that the
    /// same service is listening. Leave cancelled and unconfirmed saves alone.
    private func endVisitIfNeeded(_ error: Error) -> String? {
        guard temporary else { return nil }
        let transfer = error as? TransferError
        let message: String
        if transfer == .permission || transfer == .identity || error is PCFingerprintChange {
            message = "临时文件授权已失效，请关闭此页并重新接受邀请"
        } else if transfer == .transport || transfer == .timeout {
            message = "临时文件连接中断，请关闭此页，向机主确认邀请后重新连接"
        } else {
            return nil
        }
        discardLocations()
        visitEnded = true
        token = UUID()
        return message
    }

    /// Reload only the locations the host already grants. An unconfirmed
    /// upload stays in its current folder so a refresh cannot change its target.
    func refreshPermissions() {
        guard !busy, !closed else { return }
        if legacy || unconfirmedName != nil { load(0) }
        else { show(nil) }
    }

    private func update(_ target: PCFileLocation?, offset: Int) async throws {
        let page: PCFilePage
        if let browser, !legacy {
            let listing = try await browser.browse(target, offset: offset, requiringDevice: target != nil && device)
            try Task.checkCancellation()
            if device != listing.device || deviceWritable != listing.deviceWritable { clearSelection() }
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
            do {
                try await model.update(target, offset: start)
            } catch TransferError.permission {
                // Old Mac receivers also use -2 for unknown codecs. Never infer a
                // protocol downgrade from that ambiguous response or repeat an operation.
                model.offerLegacy = !model.temporary && !model.legacy && !model.usedBrowser
                    && target == nil && model.location == nil && model.entries.isEmpty
                model.writable = false
                throw TransferError.permission
            }
            if model.unconfirmedName != nil {
                return "请核对文件名、大小和带编号的副本。刷新列表不会重新上传。"
            }
            if model.device && model.location == nil {
                return model.entries.contains { $0.root?.writable == true }
                    ? "请选择位置，上传以各目录权限为准" : "当前只读，可浏览和下载文件"
            }
            if model.legacy { return "旧版传输目录 · 仅显示普通文件" }
            if !model.device {
                let scope = model.writable ? "仅传输目录" : "传输目录只读"
                return scope + " · 其他位置请在被控电脑的「文件访问」或「共享此 Mac」中授权，再刷新位置"
            }
            if !model.writable { return model.entries.isEmpty ? "当前只读，本页没有可用文件" : "当前只读，可下载文件" }
            if model.entries.isEmpty { return "本页没有可用文件" }
            return "选择文件下载，上传同名文件时自动编号"
        }
    }

    func beginSelection() {
        guard !busy, !closed, !selecting, unconfirmedName == nil, hasFiles else { return }
        selecting = true
    }

    func endSelection() {
        guard !busy else { return }
        clearSelection()
    }

    private func clearSelection() {
        selection = PCDownloadSelection()
        selecting = false
    }

    func togglePage() {
        guard selecting, !busy, !closed else { return }
        selection.togglePage(entries, at: location)
    }

    func toggleFile(_ entry: PCFileEntry) {
        guard selecting, !busy, !closed, let item = listedFile(entry) else { return }
        selection.toggle(item.entry, at: location)
    }

    func removeSelected(id: Data) {
        guard selecting, !busy, !closed else { return }
        selection.remove(id: id)
    }

    private func listedFile(_ entry: PCFileEntry) -> PCDownload? {
        guard let row = entries.first(where: { $0.id == entry.id && $0 == entry }) else { return nil }
        return PCDownload(row, at: location)
    }

    /// Never substitute a new selection for the one the user reviewed before
    /// the document picker took focus.
    func downloadSelected(_ approved: [PCDownload], to folder: URL) {
        guard selecting, !busy, !closed, !approved.isEmpty, approved == selection.items else { return }
        let jobs = approved.map { FileOperation.download($0, to: folder) }
        clearSelection()
        transfer(jobs)
    }

    func upload(_ files: [URL]) {
        guard canUpload, !files.isEmpty else { return }
        transfer(files.map { .upload($0, in: location) })
    }

    func transfer(selected: URL, download: PCFileEntry?) {
        guard !busy, !closed, !selecting else { return }
        guard let download else { return upload([selected]) }
        guard let item = listedFile(download) else { return }
        transfer([.download(item, to: selected)])
    }

    private func transfer(_ jobs: [FileOperation]) {
        guard let first = jobs.first,
              jobs.allSatisfy({ ($0.location == nil) == legacy && $0.uploading == first.uploading })
        else { return }
        let uploading = first.uploading
        let batch = jobs.count > 1
        func label(_ index: Int) -> String {
            let number = batch ? "\(index + 1)/\(jobs.count) · " : ""
            return number + (uploading ? "正在上传 " : "正在下载 ") + jobs[index].name
        }
        report = nil
        run(uploading ? .uploading : .downloading, label(0)) { [client] model, updates in
            var saved = [String]()
            for (index, job) in jobs.enumerated() {
                if Task.isCancelled {
                    if batch { model.report = FileTransferReport(jobs, saved: saved) }
                    throw CancellationError()
                }
                model.currentFile = index
                model.progress = nil
                model.status = label(index)
                do {
                    let name = try await job.perform(using: client, progress: updates(index))
                    // Once saved, account for this file even if cancellation
                    // arrived on the way back from the peer.
                    saved.append(name)
                } catch {
                    let outcome: FileTransferReport.Outcome
                    if error as? TransferError == .uploadUnconfirmed {
                        model.unconfirmedFolder = job.location.displayPath
                        model.unconfirmedName = job.name
                        outcome = .unconfirmed
                    } else {
                        if error as? TransferError == .permission { model.writable = false }
                        outcome = error is CancellationError ? .cancelled : .failed
                    }
                    if batch { model.report = FileTransferReport(jobs, saved: saved, stopped: outcome) }
                    throw error
                }
            }
            if batch { model.report = FileTransferReport(jobs, saved: saved) }
            if !uploading {
                let folder = first.local.lastPathComponent
                if batch { return "已校验并保存 \(saved.count) 个文件到 \(folder)" }
                return "已校验并保存到 \(folder) / \(saved[0])"
            }
            let receipt = batch ? "对方已校验并保存 \(saved.count) 个文件" : "对方已校验并保存 \(saved[0])"
            model.phase = .refreshingAfterSave
            model.progress = nil
            model.status = receipt + "，正在刷新列表…"
            do {
                try Task.checkCancellation()
                try await model.update(first.location, offset: 0)
            } catch {
                if !model.closed, !Task.isCancelled, let message = model.endVisitIfNeeded(error) {
                    model.hasError = true
                    return receipt + "。" + message + "。"
                }
                let failure = error as? TransferError
                if failure == .permission || failure == .identity || error is PCFingerprintChange {
                    model.discardLocations()
                }
                model.hasError = !Task.isCancelled
                if !model.closed && !Task.isCancelled { model.certificateChange = error as? PCFingerprintChange }
                return receipt + "。列表尚未刷新。"
            }
            return receipt
        }
    }

    private typealias ProgressForFile = @Sendable (Int) -> FileProgress

    private func run(_ phase: Phase, _ title: String,
                     action: @escaping @MainActor (FileBrowserModel, @escaping ProgressForFile) async throws -> String) {
        guard !busy, !closed, !visitEnded else { return }
        currentFile = 0
        self.phase = phase
        certificateChange = nil
        progress = nil
        hasError = false
        status = title
        let current = UUID()
        token = current
        let (updates, sender) = AsyncStream<(Int, Int64, Int64)>.makeStream(bufferingPolicy: .bufferingNewest(1))
        operation = Task { [weak self] in
            guard let self else { return }
            let reader = Task { [weak self] in
                for await event in updates {
                    guard let self, self.token == current, self.phase == phase else { return }
                    guard self.currentFile == event.0 else { continue }
                    self.progress = (event.1, event.2)
                    try? await Task.sleep(nanoseconds: 100_000_000)
                }
            }
            defer {
                sender.finish()
                reader.cancel()
                if (phase == .uploading || phase == .downloading), let report = self.report,
                   report.completed < report.rows.count {
                    self.status = "已完成 \(report.completed)/\(report.rows.count) · " + self.status
                }
                if self.closed {
                    self.report = nil
                    self.unconfirmedName = nil
                    self.unconfirmedFolder = ""
                }
                self.phase = .idle
                self.operation = nil
                self.progress = nil
            }
            do {
                try Task.checkCancellation()
                self.status = try await action(self) { index in
                    { sent, total in sender.yield((index, sent, total)) }
                }
            } catch is CancellationError {
                switch self.phase {
                case .uploading: self.status = "已取消上传"
                case .downloading:
                    self.status = (self.report?.completed ?? 0) > 0 ? "其余下载已取消" : "已取消下载，未保存新文件"
                default: self.status = "已取消刷新"
                }
            } catch {
                self.hasError = true
                if !self.closed, !Task.isCancelled, let message = self.endVisitIfNeeded(error) {
                    self.status = message
                    return
                }
                if !self.closed && !Task.isCancelled { self.certificateChange = error as? PCFingerprintChange }
                let transfer = error as? TransferError
                if (self.usedBrowser && transfer == .permission) || self.certificateChange != nil || transfer == .identity {
                    self.discardLocations()
                }
                self.status = self.certificateChange?.description ?? transfer?.errorDescription
                    ?? "文件不可用或连接失败，请刷新重试"
            }
        }
    }

    func cancel() {
        certificateChange = nil
        operation?.cancel()
    }

    func close() {
        closed = true
        if temporary { discardLocations() }
        token = UUID()
        clearSelection()
        unconfirmedName = nil
        unconfirmedFolder = ""
        report = nil
        cancel()
    }

    func finishReview() {
        guard !busy, unconfirmedName != nil else { return }
        unconfirmedName = nil
        unconfirmedFolder = ""
        hasError = false
        status = "已收起核对提示"
    }
}
