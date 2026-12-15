import CryptoKit
import Darwin
import Foundation

public enum TransferError: LocalizedError, Equatable {
    case invalidName, unavailable, modified, checksum, size, noSpace, storage, conflict
    case protocolViolation, transport, timeout, identity, permission, peer
    /// The finish message could have reached the host. Retrying may create a second file.
    case uploadUnconfirmed

    public var errorDescription: String? {
        switch self {
        case .invalidName: return "文件名不符合电脑传输规则"
        case .unavailable: return "文件不可用，请选择普通文件"
        case .modified: return "传输期间文件已改变，请重新选择"
        case .checksum: return "文件校验失败，已丢弃临时文件"
        case .size: return "文件长度不符或分块超限"
        case .noSpace: return "目标磁盘可用空间不足"
        case .storage: return "无法写入，请检查目录权限和剩余空间"
        case .conflict: return "同名文件过多，请更换目录"
        case .protocolViolation: return "文件传输响应无效"
        case .transport: return "文件连接已断开"
        case .timeout: return "文件连接超时，请检查网络"
        case .identity: return "主机证书不匹配，已停止连接"
        case .permission: return "未获文件授权，请在被控电脑检查权限"
        case .peer: return "对方未能完成操作，请检查文件和磁盘空间"
        case .uploadUnconfirmed: return "未收到有效回执，文件可能已保存。请先刷新对方的文件列表，核对后再决定是否重新上传。"
        }
    }
}

public struct PCFileEntry: Identifiable, Equatable, Sendable {
    public let name: String
    public let size: Int64
    public let isDirectory: Bool
    public let root: PCFileLocation?
    public var id: Data { Data((root?.root ?? name).utf8) }

    init(_ name: String, size: Int64, directory: Bool = false) throws {
        guard Self.valid(name) else { throw TransferError.invalidName }
        guard size >= 0, !directory || size == 0 else { throw TransferError.size }
        self.name = name
        self.size = size
        isDirectory = directory
        root = nil
    }

    init(root: PCFileLocation) {
        name = root.label
        size = 0
        isDirectory = true
        self.root = root
    }

    static let temporaryPrefix = ".lanremote-tmp-"
    static func shareable(_ name: String) -> Bool {
        // A combining mark can make a leading dot part of a longer Swift Character.
        name.utf8.first != 0x2e && valid(name)
    }
    private static let reserved = Set(["con", "prn", "aux", "nul", "conin$", "conout$"] +
        "0123456789¹²³".flatMap { ["com\($0)", "lpt\($0)"] })

    /// Same flat name restrictions as windows/file_transfer.py. Never interpret paths from the peer.
    static func valid(_ name: String) -> Bool {
        guard !name.isEmpty, name.utf16.count <= 255, let last = name.unicodeScalars.last,
              last != " ", last != ".", !name.lowercased().hasPrefix(temporaryPrefix),
              !name.unicodeScalars.contains(where: { $0.value < 32 || "<>:\"/\\|?*".unicodeScalars.contains($0) })
        else { return false }
        var stem = name.unicodeScalars.prefix(while: { $0 != "." })
        while let last = stem.last, CharacterSet.whitespacesAndNewlines.contains(last) { stem.removeLast() }
        return !reserved.contains(String(stem).lowercased())
    }
}

public struct PCFilePage: Sendable {
    public let entries: [PCFileEntry]
    public let more: Bool
    static let limit = 64
}

/// Opaque root ID plus individual validated names. Display labels are never parsed as paths.
public struct PCFileLocation: Equatable, Sendable {
    public let root: String
    public let label: String
    public let writable: Bool
    public let path: [String]

    /// A root named "transfer" can also be offered inside a device grant.
    /// Never treat a narrower, later grant as permission for that old selection.
    let requiresDevice: Bool

    init(root: String, label: String, writable: Bool, path: [String] = [], requiresDevice: Bool = false) throws {
        guard (1...48).contains(root.utf8.count), root.utf8.allSatisfy({
            (65...90).contains($0) || (97...122).contains($0) || (48...57).contains($0) || $0 == 45 || $0 == 95
        }), (1...255).contains(label.utf16.count), !label.unicodeScalars.contains(where: {
            CharacterSet.controlCharacters.contains($0)
        }), path.count <= 64, path.allSatisfy(PCFileEntry.valid),
        path.joined(separator: "/").utf8.count <= 8192 else { throw TransferError.invalidName }
        self.root = root
        self.label = label
        self.writable = writable
        self.path = path
        self.requiresDevice = requiresDevice || root != "transfer"
    }

    public func child(_ name: String) throws -> PCFileLocation {
        try PCFileLocation(root: root, label: label, writable: writable, path: path + [name],
                           requiresDevice: requiresDevice)
    }

    public func ancestor(_ count: Int) throws -> PCFileLocation {
        guard (0...path.count).contains(count) else { throw TransferError.invalidName }
        return try PCFileLocation(root: root, label: label, writable: writable, path: Array(path.prefix(count)),
                                  requiresDevice: requiresDevice)
    }

    func request(_ type: String) -> [String: Any] {
        ["type": type, "root": root, "path": path]
    }
}

public struct PCFileListing: Sendable {
    public let location: PCFileLocation?
    public let page: PCFilePage
    public let device: Bool
    /// Host-wide permission, independent of an individual read-only volume.
    public let deviceWritable: Bool
    public let writable: Bool
}

private func regular(_ info: stat) -> Bool {
    info.st_mode & S_IFMT == S_IFREG && info.st_nlink == 1 && info.st_size >= 0 &&
        info.st_flags & UInt32(UF_HIDDEN) == 0
}

private func matches(_ lhs: stat, _ rhs: stat) -> Bool {
    regular(lhs) && regular(rhs) && lhs.st_dev == rhs.st_dev && lhs.st_ino == rhs.st_ino &&
        lhs.st_size == rhs.st_size && lhs.st_mtimespec.tv_sec == rhs.st_mtimespec.tv_sec &&
        lhs.st_mtimespec.tv_nsec == rhs.st_mtimespec.tv_nsec
}

/// All peer-supplied components are opened relative to an already pinned descriptor.
final class TransferDirectory: @unchecked Sendable {
    let fd: Int32

    init(_ folder: URL) throws {
        guard folder.isFileURL else { throw TransferError.storage }
        fd = folder.withUnsafeFileSystemRepresentation { path in
            guard let path else { return -1 }
            return open(path, O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW | O_RDONLY)
        }
        guard fd >= 0 else { throw TransferError.storage }
    }

    deinit { if fd >= 0 { close(fd) } }

    func checkSpace(_ bytes: Int64) throws {
        var info = statfs()
        guard bytes >= 0, fstatfs(fd, &info) == 0 else { throw TransferError.storage }
        let reserve: UInt64 = 8 * 1024 * 1024
        let free = UInt64(info.f_bavail).multipliedReportingOverflow(by: UInt64(info.f_bsize))
        guard !free.overflow, free.partialValue >= UInt64(bytes) + reserve else { throw TransferError.noSpace }
    }

    #if os(macOS)
    private init(owning descriptor: Int32) { fd = descriptor }

    func volumeAccess() throws -> (local: Bool, writable: Bool) {
        var info = statfs()
        guard fstatfs(fd, &info) == 0 else { throw TransferError.unavailable }
        return (info.f_flags & UInt32(MNT_LOCAL) != 0, info.f_flags & UInt32(MNT_RDONLY) == 0)
    }

    private func folder(_ info: stat, parent: stat, name: String) -> Bool {
        // Bound each tree to one file system. Other local volumes have their own grant.
        info.st_mode & S_IFMT == S_IFDIR && info.st_dev == parent.st_dev &&
            info.st_flags & UInt32(UF_HIDDEN) == 0 && name.lowercased() != "keychains"
    }

    func child(_ name: String) throws -> TransferDirectory {
        guard PCFileEntry.shareable(name) else { throw TransferError.invalidName }
        var parent = stat(), before = stat(), after = stat()
        guard fstat(fd, &parent) == 0,
              fstatat(fd, name, &before, AT_SYMLINK_NOFOLLOW) == 0,
              folder(before, parent: parent, name: name) else { throw TransferError.unavailable }
        let descriptor = openat(fd, name, O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW | O_RDONLY)
        guard descriptor >= 0 else { throw TransferError.unavailable }
        let opened = TransferDirectory(owning: descriptor)
        guard fstat(opened.fd, &after) == 0, folder(after, parent: parent, name: name),
              before.st_ino == after.st_ino else { throw TransferError.modified }
        return opened
    }

    func page(_ offset: Int, tree: Bool = false) throws -> PCFilePage {
        guard (0...Int(Int32.max)).contains(offset) else { throw TransferError.protocolViolation }
        var parent = stat()
        guard fstat(fd, &parent) == 0 else { throw TransferError.unavailable }
        // Use an independent open file description so simultaneous pages don't share a seek offset.
        let copy = openat(fd, ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC)
        guard copy >= 0 else { throw TransferError.unavailable }
        guard let stream = fdopendir(copy) else { close(copy); throw TransferError.unavailable }
        defer { closedir(stream) }
        var items: [(entry: PCFileEntry, date: timespec)] = []
        while true {
            try Task.checkCancellation()
            errno = 0
            guard let row = readdir(stream) else {
                if errno != 0 { throw TransferError.unavailable }
                break
            }
            let name = withUnsafeBytes(of: &row.pointee.d_name) { bytes in
                String(bytes: bytes.prefix(Int(row.pointee.d_namlen)), encoding: .utf8)
            }
            guard let name, PCFileEntry.shareable(name) else { continue }
            var info = stat()
            guard fstatat(fd, name, &info, AT_SYMLINK_NOFOLLOW) == 0 else { continue }
            if tree && folder(info, parent: parent, name: name) {
                items.append((try PCFileEntry(name, size: 0, directory: true), info.st_mtimespec))
            } else if regular(info) {
                items.append((try PCFileEntry(name, size: info.st_size), info.st_mtimespec))
            }
        }
        items.sort { a, b in
            if tree {
                if a.entry.isDirectory != b.entry.isDirectory { return a.entry.isDirectory }
                let first = a.entry.name.lowercased(), second = b.entry.name.lowercased()
                if first != second { return first.utf8.lexicographicallyPrecedes(second.utf8) }
                return a.entry.name.utf8.lexicographicallyPrecedes(b.entry.name.utf8)
            }
            if a.date.tv_sec != b.date.tv_sec { return a.date.tv_sec > b.date.tv_sec }
            if a.date.tv_nsec != b.date.tv_nsec { return a.date.tv_nsec > b.date.tv_nsec }
            return a.entry.name.utf8.lexicographicallyPrecedes(b.entry.name.utf8)
        }
        let entries = items.dropFirst(offset).prefix(PCFilePage.limit).map(\.entry)
        return PCFilePage(entries: entries, more: items.count > offset + entries.count)
    }
    #endif
}

#if os(macOS)
/// Created for a single listener, never persisted. Device roots are discovered
/// lazily after a signed request from the primary approved key.
final class MacFileShare: @unchecked Sendable {
    private struct Root {
        let location: PCFileLocation
        let directory: TransferDirectory
    }

    let device: Bool
    let writable: Bool
    private let transfer: Root?
    var legacy: Bool { transfer != nil }
    private let volumes: () -> [URL]
    private let lock = NSLock()
    private var pinned: [Root]?

    init(folder: URL?, device: Bool, writable: Bool,
         volumes: @escaping () -> [URL] = MacFileShare.localVolumes) throws {
        guard device || folder != nil else { throw TransferError.permission }
        self.device = device
        self.volumes = volumes
        if let folder {
            let directory = try TransferDirectory(folder)
            let access = try directory.volumeAccess()
            let location = try PCFileLocation(root: "transfer", label: "传输目录",
                                              writable: writable && access.writable, requiresDevice: device)
            transfer = Root(location: location, directory: directory)
        } else { transfer = nil }
        // A transfer-only client lists the directory immediately and relies on the greeting.
        self.writable = writable && (device || transfer?.location.writable == true)
    }

    private static func localVolumes() -> [URL] {
        let fm = FileManager.default
        let mounted = fm.mountedVolumeURLs(includingResourceValuesForKeys: [.volumeIsLocalKey],
                                           options: [.skipHiddenVolumes]) ?? []
        let local = mounted.filter { (try? $0.resourceValues(forKeys: [.volumeIsLocalKey]).volumeIsLocal) == true }
        return [fm.homeDirectoryForCurrentUser, URL(fileURLWithPath: "/", isDirectory: true)] + local
    }

    private func catalog() throws -> [Root] {
        try lock.withLock {
            if let pinned { return pinned }
            var roots = [Root]()
            if let transfer { roots.append(transfer) }
            if device {
                for url in volumes() {
                    try Task.checkCancellation()
                    if roots.count == PCFilePage.limit { break }
                    let path = url.standardizedFileURL.path
                    let id = "mac_" + SHA256.hash(data: Data(path.utf8)).prefix(16).hex
                    guard !roots.contains(where: { $0.location.root == id }),
                          let directory = try? TransferDirectory(url),
                          let access = try? directory.volumeAccess(), access.local else { continue }
                    let label = path == "/" ? "Mac 启动磁盘" : url.lastPathComponent
                    guard let location = try? PCFileLocation(root: id, label: label,
                                                            writable: writable && access.writable) else { continue }
                    roots.append(Root(location: location, directory: directory))
                }
            }
            guard !roots.isEmpty else { throw TransferError.unavailable }
            pinned = roots
            return roots
        }
    }

    func roots() throws -> [PCFileLocation] { try catalog().map(\.location) }

    func directory(root: String, path: [String], writing: Bool) throws -> TransferDirectory {
        try Task.checkCancellation()
        _ = try PCFileLocation(root: root, label: root, writable: false, path: path)
        let choice: Root?
        if root == "transfer" { choice = transfer }
        else if device { choice = try catalog().first { $0.location.root == root } }
        else { choice = nil }
        guard let choice, !writing || choice.location.writable else { throw TransferError.permission }
        var directory = choice.directory
        for component in path {
            try Task.checkCancellation()
            directory = try directory.child(component)
        }
        return directory
    }
}
#endif

final class TransferSource {
    let entry: PCFileEntry
    private let file: FileHandle
    private let original: stat

    convenience init(selected url: URL) throws {
        guard url.isFileURL else { throw TransferError.unavailable }
        try self.init(parent: AT_FDCWD, path: url.path, name: url.lastPathComponent)
    }

    #if os(macOS)
    convenience init(shared directory: TransferDirectory, name: String) throws {
        guard PCFileEntry.shareable(name) else { throw TransferError.invalidName }
        try self.init(parent: directory.fd, path: name, name: name)
    }
    #endif

    private init(parent: Int32, path: String, name: String) throws {
        guard PCFileEntry.valid(name) else { throw TransferError.invalidName }
        var before = stat(), after = stat()
        guard fstatat(parent, path, &before, AT_SYMLINK_NOFOLLOW) == 0, regular(before) else {
            throw TransferError.unavailable
        }
        let fd = openat(parent, path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)
        guard fd >= 0 else { throw TransferError.unavailable }
        file = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
        guard fstat(fd, &after) == 0, matches(before, after) else { throw TransferError.modified }
        original = after
        entry = try PCFileEntry(name, size: after.st_size)
    }

    func read(_ count: Int) throws -> Data {
        guard let chunk = try file.read(upToCount: count), !chunk.isEmpty else { throw TransferError.modified }
        return chunk
    }

    func checkUnchanged() throws {
        var after = stat()
        guard fstat(file.fileDescriptor, &after) == 0, matches(original, after) else { throw TransferError.modified }
    }
}

/// A partially received file never appears under its final name, even on cancellation.
final class TransferSink {
    private let directory: TransferDirectory
    private let file: FileHandle
    private let name: String
    private let expected: Int64?
    private let temporary = PCFileEntry.temporaryPrefix + UUID().uuidString
    private var published = false
    private var digest = SHA256()
    private var nextCheck: Int64 = 0
    private(set) var count: Int64 = 0

    init(directory: TransferDirectory, name: String, size: Int64?) throws {
        guard PCFileEntry.valid(name) else { throw TransferError.invalidName }
        guard (size ?? 0) >= 0 else { throw TransferError.size }
        self.directory = directory
        self.name = name
        self.expected = size
        try directory.checkSpace(size ?? 0)
        let fd = openat(directory.fd, temporary, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0o600)
        guard fd >= 0 else { throw TransferError.storage }
        file = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
    }

    deinit {
        // If the local user replaced the name while this transfer was running,
        // cancellation must not remove that unrelated file.
        var held = stat(), path = stat()
        if !published, fstat(file.fileDescriptor, &held) == 0,
           fstatat(directory.fd, temporary, &path, AT_SYMLINK_NOFOLLOW) == 0,
           held.st_dev == path.st_dev, held.st_ino == path.st_ino {
            unlinkat(directory.fd, temporary, 0)
        }
    }

    func append(_ data: Data) throws {
        guard !published, (1...65536).contains(data.count),
              Int64(data.count) <= (expected ?? Int64.max) - count else { throw TransferError.size }
        if count >= nextCheck {
            try directory.checkSpace(Int64(data.count))
            nextCheck = count + 8 * 1024 * 1024
        }
        try Task.checkCancellation()
        do { try file.write(contentsOf: data) }
        catch { throw TransferError.storage }
        count += Int64(data.count)
        digest.update(data: data)
    }

    func finish(size: Int64, hash: String) throws -> String {
        guard !published, size == count, expected == nil || expected == count,
              digest.finalize().hex == hash else { throw TransferError.checksum }
        try file.synchronize()
        var held = stat(), path = stat()
        guard fstat(file.fileDescriptor, &held) == 0, held.st_size == size,
              fstatat(directory.fd, temporary, &path, AT_SYMLINK_NOFOLLOW) == 0, matches(held, path)
        else { throw TransferError.modified }
        for index in 0..<10000 {
            try Task.checkCancellation()
            let candidate = index == 0 ? name : numbered(index)
            guard PCFileEntry.valid(candidate) else { throw TransferError.invalidName }
            if renameatx_np(directory.fd, temporary, directory.fd, candidate, UInt32(RENAME_EXCL)) == 0 {
                published = true
                return candidate
            }
            if errno != EEXIST { throw TransferError.storage }
        }
        throw TransferError.conflict
    }

    private func numbered(_ index: Int) -> String {
        let marker = " (\(index))"
        let ext = (name as NSString).pathExtension
        var suffix = ext.isEmpty ? "" : "." + ext
        if marker.utf16.count + suffix.utf16.count > 253 { suffix = "" }
        var stem = suffix.isEmpty ? name : (name as NSString).deletingPathExtension
        let available = 255 - marker.utf16.count - suffix.utf16.count
        while stem.utf16.count > available { stem.unicodeScalars.removeLast() }
        return stem + marker + suffix
    }
}
