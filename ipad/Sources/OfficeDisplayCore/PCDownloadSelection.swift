import Foundation

/// A specific listing result. It carries a location and size, never a grant.
public struct PCDownload: Identifiable, Equatable, Sendable {
    public let location: PCFileLocation?
    public let entry: PCFileEntry
    public let id: Data

    public init?(_ entry: PCFileEntry, at location: PCFileLocation?) {
        guard !entry.isDirectory else { return nil }
        self.location = location
        self.entry = entry
        // Root IDs and validated components cannot contain "/" or be empty.
        // Keep bytes intact even when two names compare equal as Swift Strings.
        let components = [location?.root ?? ""] + (location?.path ?? []) + [entry.name]
        id = Data(components.joined(separator: "/").utf8)
    }

    func checkSize(_ reported: Int64) throws {
        guard entry.size == reported else { throw TransferError.modified }
    }
}

/// Retains the order in which the user chose files, across folders and pages.
public struct PCDownloadSelection: Sendable {
    public private(set) var items: [PCDownload] = []
    private var ids: Set<Data> = []

    public init() {}

    public func contains(_ entry: PCFileEntry, at location: PCFileLocation?) -> Bool {
        guard let file = PCDownload(entry, at: location) else { return false }
        return ids.contains(file.id)
    }

    public func includesPage(_ entries: [PCFileEntry], at location: PCFileLocation?) -> Bool {
        let files = entries.compactMap { PCDownload($0, at: location) }
        return !files.isEmpty && files.allSatisfy { ids.contains($0.id) }
    }

    public mutating func toggle(_ entry: PCFileEntry, at location: PCFileLocation?) {
        guard let file = PCDownload(entry, at: location) else { return }
        if ids.insert(file.id).inserted { items.append(file) }
        else { remove(id: file.id) }
    }

    public mutating func remove(id: Data) {
        guard ids.remove(id) != nil else { return }
        items.removeAll { $0.id == id }
    }

    public mutating func togglePage(_ entries: [PCFileEntry], at location: PCFileLocation?) {
        let files = entries.compactMap { PCDownload($0, at: location) }
        if files.allSatisfy({ ids.contains($0.id) }) {
            let page = Set(files.map(\.id))
            ids.subtract(page)
            items.removeAll { page.contains($0.id) }
        } else {
            for file in files where ids.insert(file.id).inserted { items.append(file) }
        }
    }
}
