import CryptoKit
import Foundation
import Network

public typealias FileProgress = @Sendable (_ completed: Int64, _ total: Int64) -> Void

private struct FileMessage: Decodable {
    let type: String
    let name, sha256, host, nonce, scope, id, root, message: String?
    let path: [String]?
    let size: Int64?
    let more, writable: Bool?
    let offset, code: Int?

    func file() throws -> PCFileEntry {
        guard let name, let size else { throw TransferError.protocolViolation }
        return try PCFileEntry(name, size: size)
    }
}

private extension PCStream {
    func receive(_ types: String..., timeout: Int = 30, tree: Bool = false) async throws -> FileMessage {
        let data = try await json(timeout: timeout)
        let value = try JSONDecoder().decode(FileMessage.self, from: data)
        if value.type == "error" {
            guard let code = value.code, code < 0 else { throw TransferError.protocolViolation }
            switch code {
            case -2, -4: throw TransferError.permission
            case -7 where value.message == "read_only" || value.message == "root_unavailable":
                throw TransferError.permission
            default: throw TransferError.peer
            }
        }
        guard types.contains(value.type) else { throw TransferError.protocolViolation }
        var keys: Set<String>
        switch value.type {
        case "hello": keys = ["type", "host", "nonce"]
        case "files" where tree:
            guard value.scope == "device" || value.scope == "transfer", value.writable != nil else {
                throw TransferError.protocolViolation
            }
            keys = ["type", "scope", "writable"]
        case "request_access" where tree:
            guard value.writable != nil else { throw TransferError.protocolViolation }
            keys = ["type", "writable"]
        case "root": keys = ["type", "id", "name", "writable"]
        case "dir": keys = ["type", "name"]
        case "list": keys = ["type", "offset"]
        case "file", "upload": keys = ["type", "name", "size"]
        case "end": keys = ["type", "more"]
        case "finish": keys = ["type", "size", "sha256"]
        case "saved": keys = ["type", "name"]
        case "download": keys = value.name == nil ? ["type", "size"] : ["type", "name"]
        default: keys = ["type"]
        }
        if tree && ["list", "download", "upload"].contains(value.type) {
            guard value.root != nil, value.path != nil else { throw TransferError.protocolViolation }
            keys.formUnion(["root", "path"])
        }
        guard let object = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              Set(object.keys) == keys else { throw TransferError.protocolViolation }
        return value
    }

    func page(tree: Bool) async throws -> PCFilePage {
        var entries = [PCFileEntry]()
        var names = Set<Data>()
        while true {
            let response = try await receive("file", "dir", "end")
            if response.type == "end" {
                guard let more = response.more, !more || !entries.isEmpty else { throw TransferError.protocolViolation }
                return PCFilePage(entries: entries, more: more)
            }
            let entry: PCFileEntry
            if response.type == "dir" {
                guard tree, let name = response.name else { throw TransferError.protocolViolation }
                entry = try PCFileEntry(name, size: 0, directory: true)
            } else { entry = try response.file() }
            guard entries.count < PCFilePage.limit, names.insert(entry.id).inserted else {
                throw TransferError.protocolViolation
            }
            entries.append(entry)
        }
    }

    /// Send the chunks and their terminator. The peer cannot publish until it receives
    /// the returned finish packet, even for an empty file.
    func sendChunks(_ file: TransferSource, progress: FileProgress) async throws -> Data {
        var digest = SHA256()
        let size = file.entry.size
        var sent: Int64 = 0
        progress(0, size)
        while sent < size {
            try Task.checkCancellation()
            let chunk = try file.read(Int(min(size - sent, 65536)))
            var header = UInt32(chunk.count).bigEndian
            var packet = withUnsafeBytes(of: &header) { Data($0) }
            packet.append(chunk)
            try await send(packet)
            digest.update(data: chunk)
            sent += Int64(chunk.count)
            progress(sent, size)
        }
        try file.checkUnchanged()
        try await send(Data(repeating: 0, count: 4))
        return try OfficeWire.message(["type": "finish", "size": sent, "sha256": digest.finalize().hex])
    }

    func confirmUpload(_ finish: Data) async throws -> String {
        // PCStream.send checks cancellation before submitting any bytes. Once submitted,
        // a socket error or cancelling the wait cannot revoke a possible remote save.
        do { try await send(finish) }
        catch is CancellationError { throw CancellationError() }
        catch { throw TransferError.uploadUnconfirmed }
        do {
            guard let saved = try await receive("saved").name, PCFileEntry.valid(saved) else {
                throw TransferError.protocolViolation
            }
            return saved
        } catch let error as TransferError where error == .peer || error == .permission {
            throw error
        } catch {
            throw TransferError.uploadUnconfirmed
        }
    }

    func receiveFile(_ sink: TransferSink, size: Int64?, progress: FileProgress) async throws -> String {
        progress(0, size ?? -1)
        while true {
            let length = try await read(4).reduce(0) { ($0 << 8) | Int($1) }
            if length == 0 { break }
            guard length <= 65536, Int64(length) <= (size ?? Int64.max) - sink.count else {
                throw TransferError.size
            }
            try await sink.append(read(length))
            progress(sink.count, size ?? -1)
        }
        let finish = try await receive("finish")
        guard let finalSize = finish.size, let hash = finish.sha256 else { throw TransferError.protocolViolation }
        return try sink.finish(size: finalSize, hash: hash)
    }
}

/// One signed connection per operation. The legacy methods always target the flat transfer folder.
public struct PCFiles {
    private let identity: Curve25519.Signing.PrivateKey
    private let host, pin: String
    private let port: UInt16
    private let preference: PCPathPreference
    public let browser: Bool
    private let reportCertificateChanges: Bool
    private let visit: PCVisit
    private let names: DeviceNameClient?

    public init(host: String, pin: String, identity: Curve25519.Signing.PrivateKey, port: UInt16 = OfficeWire.port,
                preference: PCPathPreference = .system, browser: Bool = true,
                reportCertificateChanges: Bool = false, deviceNames: PCDeviceNames? = nil,
                visitor: Bool) {
        self.init(host: host, pin: pin, identity: identity, port: port, preference: preference, browser: browser,
                  reportCertificateChanges: reportCertificateChanges, deviceNames: deviceNames,
                  visit: visitor ? .guest : .regular)
    }

    public init(host: String, pin: String, identity: Curve25519.Signing.PrivateKey, port: UInt16 = OfficeWire.port,
                preference: PCPathPreference = .system, browser: Bool = true,
                reportCertificateChanges: Bool = false, deviceNames: PCDeviceNames? = nil,
                visit: PCVisit = .regular) {
        self.host = host
        self.pin = pin
        self.identity = identity
        self.port = port
        self.preference = preference
        self.browser = browser
        self.visit = visit
        self.reportCertificateChanges = visit == .regular && reportCertificateChanges
        names = visit != .regular ? nil : deviceNames.map {
            DeviceNameClient(book: $0, host: host, port: port, pin: pin,
                             identity: identity, preference: preference, fileOnly: true)
        }
    }

    private func withChannel<T>(_ codec: PCChannel = .files,
                                _ operation: (PCStream, FileMessage) async throws -> T) async throws -> T {
        try Task.checkCancellation()
        if visit == .selected && codec != .fileBrowser { throw TransferError.permission }
        if codec == .fileBrowser && !browser { throw TransferError.permission }
        guard let port = NWEndpoint.Port(rawValue: port), !host.isEmpty, pin.utf8.count == 64 else {
            throw TransferError.identity
        }
        let queue = DispatchQueue(label: "handy.files", qos: .utility)
        let trust = PCLeafCheck()
        let link = PCTransport.client(host: host, port: port, pin: pin, preference: preference, queue: queue) {
            trust.verify($0)
        }
        let channel = PCStream(link)
        link.start(queue: queue)
        defer { link.cancel() }
        do {
            return try await withTaskCancellationHandler {
                let hello = try await channel.receive("hello", timeout: 10)
                guard trust.verified, hello.host == pin, let nonce = hello.nonce else { throw TransferError.identity }
                let proof = try PCProof(identity: identity, host: pin, nonce: nonce, channel: codec,
                                        visit: visit)
                try await channel.send(OfficeWire.jsonPacket(proof))
                let grant = try await channel.receive("files", tree: codec == .fileBrowser)
                names?.ready()
                return try await operation(channel, grant)
            } onCancel: { link.cancel() }
        } catch TransferError.uploadUnconfirmed {
            // Preserve the uncertain outcome even if the user cancelled the wait for "saved".
            throw TransferError.uploadUnconfirmed
        } catch {
            try Task.checkCancellation()
            if reportCertificateChanges, let change = trust.change { throw change }
            if trust.rejected { throw TransferError.identity }
            throw error
        }
    }

    public func list(offset: Int = 0) async throws -> PCFilePage {
        guard (0...Int(Int32.max)).contains(offset) else { throw TransferError.protocolViolation }
        return try await withChannel { channel, _ in
            try await channel.message(["type": "list", "offset": offset])
            return try await channel.page(tree: false)
        }
    }

    /// Nil requests the root chooser, or the transfer directory when that is the sole grant.
    public func browse(_ location: PCFileLocation?, offset: Int = 0,
                       requiringDevice: Bool = false) async throws -> PCFileListing {
        guard (0...Int(Int32.max)).contains(offset) else { throw TransferError.protocolViolation }
        return try await withChannel(.fileBrowser) { channel, grant in
            let device = grant.scope == "device"
            if !device && (requiringDevice || location?.requiresDevice == true) { throw TransferError.permission }
            let write = grant.writable == true
            if location == nil && device {
                guard offset == 0 else { throw TransferError.protocolViolation }
                try await channel.message(["type": "roots"])
                var entries = [PCFileEntry]()
                var ids = Set<String>()
                while true {
                    let item = try await channel.receive("root", "end")
                    if item.type == "end" {
                        guard item.more == false, !entries.isEmpty else { throw TransferError.protocolViolation }
                        return PCFileListing(location: nil, page: PCFilePage(entries: entries, more: false),
                                             device: true, deviceWritable: write, writable: false)
                    }
                    guard let id = item.id, let label = item.name, let writable = item.writable,
                          entries.count < PCFilePage.limit, ids.insert(id).inserted else {
                        throw TransferError.protocolViolation
                    }
                    let root = try PCFileLocation(root: id, label: label, writable: write && writable,
                                                  requiresDevice: true)
                    entries.append(PCFileEntry(root: root))
                }
            }
            let folder: PCFileLocation
            if device, let location {
                // A device grant may include individual read-only roots.
                folder = location
            } else {
                // A location originally opened under a transfer-only grant can
                // refresh its write permission, including in a subdirectory.
                folder = try PCFileLocation(root: "transfer", label: location?.label ?? "传输目录",
                                            writable: write, path: location?.path ?? [])
            }
            var fields = folder.request("list")
            fields["offset"] = offset
            try await channel.message(fields)
            let page = try await channel.page(tree: true)
            return PCFileListing(location: folder, page: page, device: device,
                                 deviceWritable: device && write, writable: write && folder.writable)
        }
    }

    /// Progress reports payload bytes. Only a valid "saved" response confirms publication.
    /// Do not automatically retry an uploadUnconfirmed result, including after cancellation.
    public func upload(_ url: URL, progress: @escaping FileProgress = { _, _ in }) async throws -> String {
        try await sendFile(url, to: nil, progress: progress)
    }

    public func upload(_ url: URL, in location: PCFileLocation,
                       progress: @escaping FileProgress = { _, _ in }) async throws -> String {
        try await sendFile(url, to: location, progress: progress)
    }

    private func sendFile(_ url: URL, to location: PCFileLocation?, progress: @escaping FileProgress) async throws -> String {
        try Task.checkCancellation()
        guard location?.writable != false else { throw TransferError.permission }
        let source = try TransferSource(selected: url)
        return try await withChannel(location == nil ? .files : .fileBrowser) { channel, grant in
            if let location {
                guard grant.writable == true, grant.scope == "device" || !location.requiresDevice else {
                    throw TransferError.permission
                }
            }
            var fields = location?.request("upload") ?? ["type": "upload"]
            fields["name"] = source.entry.name
            fields["size"] = source.entry.size
            try await channel.message(fields)
            _ = try await channel.receive("accept")
            let finish = try await channel.sendChunks(source, progress: progress)
            return try await channel.confirmUpload(finish)
        }
    }

    public func download(_ name: String, to folder: URL, progress: @escaping FileProgress = { _, _ in }) async throws -> String {
        try await receiveFile(name, from: nil, to: folder, progress: progress)
    }

    public func download(_ name: String, from location: PCFileLocation, to folder: URL,
                         progress: @escaping FileProgress = { _, _ in }) async throws -> String {
        try await receiveFile(name, from: location, to: folder, progress: progress)
    }

    /// Check the freshly announced size before creating any local file. The
    /// usual stream length and digest checks still apply to the actual bytes.
    public func download(_ item: PCDownload, to folder: URL,
                         progress: @escaping FileProgress = { _, _ in }) async throws -> String {
        try await receiveFile(item.entry.name, from: item.location, to: folder, selected: item, progress: progress)
    }

    private func receiveFile(_ name: String, from location: PCFileLocation?, to folder: URL,
                             selected: PCDownload? = nil, progress: @escaping FileProgress) async throws -> String {
        try Task.checkCancellation()
        guard PCFileEntry.valid(name) else { throw TransferError.invalidName }
        let directory = try TransferDirectory(folder)
        return try await withChannel(location == nil ? .files : .fileBrowser) { channel, grant in
            if let location, grant.scope != "device", location.requiresDevice { throw TransferError.permission }
            var fields = location?.request("download") ?? ["type": "download"]
            fields["name"] = name
            try await channel.message(fields)
            guard let size = try await channel.receive("download").size, size >= 0 else { throw TransferError.size }
            try selected?.checkSize(size)
            let sink = try TransferSink(directory: directory, name: name, size: size)
            return try await channel.receiveFile(sink, size: size, progress: progress)
        }
    }
}

#if os(macOS)
extension PCStream {
    /// Called only after the listener verifies the primary key and its signed codec.
    func serveFiles(_ share: MacFileShare, tree: Bool,
                    granted: (@MainActor @Sendable () -> Void)? = nil) async throws {
        if tree {
            try await message(["type": "files", "scope": share.device ? "device" : "transfer",
                               "writable": share.writable])
        } else {
            guard share.legacy else { throw TransferError.permission }
            try await message(["type": "files"])
        }
        await granted?()
        let request = try await receive("roots", "list", "upload", "download", "request_access", tree: tree)
        if request.type == "request_access" {
            // Mac permissions remain local-only for the lifetime of this share.
            guard tree else { throw TransferError.protocolViolation }
            return try await message(["type": "error", "code": -7, "message": "invalid_request"])
        }
        if request.type == "roots" {
            guard tree else { throw TransferError.protocolViolation }
            for root in try share.roots() {
                try await message(["type": "root", "id": root.root, "name": root.label, "writable": root.writable])
            }
            return try await message(["type": "end", "more": false])
        }
        let directory = try share.directory(root: request.root ?? "transfer", path: request.path ?? [],
                                             writing: request.type == "upload")
        switch request.type {
        case "list":
            guard let offset = request.offset else { throw TransferError.protocolViolation }
            let page = try directory.page(offset, tree: tree)
            for entry in page.entries {
                if entry.isDirectory { try await message(["type": "dir", "name": entry.name]) }
                else { try await message(["type": "file", "name": entry.name, "size": entry.size]) }
            }
            try await message(["type": "end", "more": page.more])
        case "download":
            guard let name = request.name else { throw TransferError.protocolViolation }
            let source = try TransferSource(shared: directory, name: name)
            try await message(["type": "download", "size": source.entry.size])
            let finish = try await sendChunks(source) { _, _ in }
            try await send(finish)
        case "upload":
            guard let name = request.name, PCFileEntry.shareable(name), let declared = request.size, declared >= -1 else {
                throw TransferError.protocolViolation
            }
            let size = declared == -1 ? nil : declared
            let sink = try TransferSink(directory: directory, name: name, size: size)
            try await message(["type": "accept"])
            let saved = try await receiveFile(sink, size: size) { _, _ in }
            try await message(["type": "saved", "name": saved])
        default: throw TransferError.protocolViolation
        }
    }
}
#endif
