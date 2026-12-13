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
    public var id: Data { Data(name.utf8) }

    init(_ name: String, size: Int64) throws {
        guard Self.valid(name) else { throw TransferError.invalidName }
        guard size >= 0 else { throw TransferError.size }
        self.name = name
        self.size = size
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
        let stem = String(name.unicodeScalars.prefix(while: { $0 != "." }))
        return !reserved.contains(stem.trimmingCharacters(in: .whitespaces).lowercased())
    }
}

public struct PCFilePage: Sendable {
    public let entries: [PCFileEntry]
    public let more: Bool
    static let limit = 64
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

/// The directory descriptor stays pinned across every read, write and publish.
/// Nothing in a protocol message can select a parent folder.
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
    func page(_ offset: Int) throws -> PCFilePage {
        guard (0...Int(Int32.max)).contains(offset) else { throw TransferError.protocolViolation }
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
            guard fstatat(fd, name, &info, AT_SYMLINK_NOFOLLOW) == 0, regular(info) else { continue }
            items.append((try PCFileEntry(name, size: info.st_size), info.st_mtimespec))
        }
        items.sort { a, b in
            if a.date.tv_sec != b.date.tv_sec { return a.date.tv_sec > b.date.tv_sec }
            if a.date.tv_nsec != b.date.tv_nsec { return a.date.tv_nsec > b.date.tv_nsec }
            return a.entry.name.utf8.lexicographicallyPrecedes(b.entry.name.utf8)
        }
        let entries = items.dropFirst(offset).prefix(PCFilePage.limit).map(\.entry)
        return PCFilePage(entries: entries, more: items.count > offset + entries.count)
    }
    #endif
}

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
        if !published { unlinkat(directory.fd, temporary, 0) }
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
        let ext = (name as NSString).pathExtension
        let stem = ext.isEmpty ? name : (name as NSString).deletingPathExtension
        let suffix = ext.isEmpty ? "" : "." + ext
        for index in 0..<10000 {
            try Task.checkCancellation()
            let candidate = index == 0 ? name : "\(stem) (\(index))\(suffix)"
            guard PCFileEntry.valid(candidate) else { throw TransferError.invalidName }
            if renameatx_np(directory.fd, temporary, directory.fd, candidate, UInt32(RENAME_EXCL)) == 0 {
                published = true
                return candidate
            }
            if errno != EEXIST { throw TransferError.storage }
        }
        throw TransferError.conflict
    }
}
