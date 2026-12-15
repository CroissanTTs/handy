import Foundation
import OfficeDisplayCore

/// Only the current file holds a security-scoped URL open. Each execution
/// delegates to the normal one-file client with its own signed connection.
enum FileOperation {
    case upload(URL, in: PCFileLocation?)
    case download(PCDownload, to: URL)

    var name: String {
        switch self {
        case .upload(let url, _): return url.lastPathComponent
        case .download(let item, _): return item.entry.name
        }
    }

    var location: PCFileLocation? {
        switch self {
        case .upload(_, let location): return location
        case .download(let item, _): return item.location
        }
    }

    var local: URL {
        switch self {
        case .upload(let url, _), .download(_, let url): return url
        }
    }

    var uploading: Bool {
        if case .upload = self { return true }
        return false
    }

    func perform(using client: any FileBrowserClient, progress: @escaping FileProgress) async throws -> String {
        try Task.checkCancellation()
        let url = local
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        switch self {
        case .download(let item, _):
            return try await client.download(item, to: url, progress: progress)
        case .upload(_, .none):
            return try await client.upload(url, progress: progress)
        case .upload(_, .some(let location)):
            guard let browser = client as? any DeviceFileBrowserClient else { throw TransferError.permission }
            return try await browser.upload(url, in: location, progress: progress)
        }
    }
}

/// Session-only summary. It keeps names and receipts, never an actionable URL.
struct FileTransferReport: Identifiable {
    enum Outcome: Equatable {
        case saved(String)
        case failed, cancelled, unconfirmed, notStarted
    }

    struct Row: Identifiable {
        let id: Int
        let name: String
        let path: String
        let outcome: Outcome
    }

    let id = UUID()
    let rows: [Row]
    let completed: Int
    let uploading: Bool

    init(_ jobs: [FileOperation], saved: [String], stopped: Outcome = .notStarted) {
        uploading = jobs.first?.uploading == true
        completed = saved.count
        rows = jobs.enumerated().map { index, job in
            let outcome: Outcome
            if index < saved.count { outcome = .saved(saved[index]) }
            else if index == saved.count { outcome = stopped }
            else { outcome = .notStarted }
            return Row(id: index, name: job.name, path: job.location.displayPath, outcome: outcome)
        }
    }
}

extension Optional where Wrapped == PCFileLocation {
    var displayPath: String {
        guard let location = self else { return "传输目录" }
        return ([location.label] + location.path).joined(separator: " › ")
    }
}
