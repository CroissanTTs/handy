import CryptoKit
import Foundation
import Network

public typealias FileProgress = @Sendable (_ completed: Int64, _ total: Int64) -> Void

private struct FileMessage: Decodable {
    let type: String
    let name, sha256, host, nonce: String?
    let size: Int64?
    let more: Bool?
    let offset, code: Int?

    func file() throws -> PCFileEntry {
        guard let name, let size else { throw TransferError.protocolViolation }
        return try PCFileEntry(name, size: size)
    }
}

private extension PCStream {
    func receive(_ types: String..., timeout: Int = 30) async throws -> FileMessage {
        let data = try await json(timeout: timeout)
        let value = try JSONDecoder().decode(FileMessage.self, from: data)
        if value.type == "error" {
            guard let code = value.code, code < 0 else { throw TransferError.protocolViolation }
            switch code {
            case -2, -4: throw TransferError.permission
            default: throw TransferError.peer
            }
        }
        guard types.contains(value.type) else { throw TransferError.protocolViolation }
        let keys: Set<String>
        switch value.type {
        case "hello": keys = ["type", "host", "nonce"]
        case "list": keys = ["type", "offset"]
        case "file", "upload": keys = ["type", "name", "size"]
        case "end": keys = ["type", "more"]
        case "finish": keys = ["type", "size", "sha256"]
        case "saved": keys = ["type", "name"]
        case "download": keys = value.name == nil ? ["type", "size"] : ["type", "name"]
        default: keys = ["type"]
        }
        guard let object = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              Set(object.keys) == keys else { throw TransferError.protocolViolation }
        return value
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

/// One signed files-v1 connection per operation. No display, clipboard or input connection is needed.
public struct PCFiles {
    private let identity: Curve25519.Signing.PrivateKey
    private let host, pin: String
    private let port: UInt16
    private let preference: PCPathPreference

    public init(host: String, pin: String, identity: Curve25519.Signing.PrivateKey, port: UInt16 = OfficeWire.port,
                preference: PCPathPreference = .system) {
        self.host = host
        self.pin = pin
        self.identity = identity
        self.port = port
        self.preference = preference
    }

    private func withChannel<T>(_ operation: (PCStream) async throws -> T) async throws -> T {
        try Task.checkCancellation()
        guard let port = NWEndpoint.Port(rawValue: port), !host.isEmpty, pin.utf8.count == 64 else {
            throw TransferError.identity
        }
        let queue = DispatchQueue(label: "handy.files", qos: .utility)
        let trust = LeafCheck()
        let link = PCTransport.client(host: host, port: port, pin: pin, preference: preference, queue: queue) {
            trust.verify($0.fingerprint)
        }
        let channel = PCStream(link)
        link.start(queue: queue)
        defer { link.cancel() }
        do {
            return try await withTaskCancellationHandler {
                let hello = try await channel.receive("hello", timeout: 10)
                guard trust.verified, hello.host == pin, let nonce = hello.nonce else { throw TransferError.identity }
                let proof = try PCProof(identity: identity, host: pin, nonce: nonce, channel: .files, name: "Handy Apple")
                try await channel.send(OfficeWire.jsonPacket(proof))
                _ = try await channel.receive("files")
                return try await operation(channel)
            } onCancel: { link.cancel() }
        } catch TransferError.uploadUnconfirmed {
            // Preserve the uncertain outcome even if the user cancelled the wait for "saved".
            throw TransferError.uploadUnconfirmed
        } catch {
            try Task.checkCancellation()
            if trust.rejected { throw TransferError.identity }
            throw error
        }
    }

    private final class LeafCheck {
        private let lock = NSLock()
        private var result: Bool?
        var verified: Bool { lock.withLock { result == true } }
        var rejected: Bool { lock.withLock { result == false } }
        func verify(_ fingerprint: String?) { lock.withLock { result = fingerprint != nil } }
    }

    public func list(offset: Int = 0) async throws -> PCFilePage {
        guard (0...Int(Int32.max)).contains(offset) else { throw TransferError.protocolViolation }
        return try await withChannel { channel in
            try await channel.message(["type": "list", "offset": offset])
            var entries: [PCFileEntry] = []
            var names = Set<Data>()
            while true {
                let response = try await channel.receive("file", "end")
                if response.type == "end" {
                    guard let more = response.more, !more || !entries.isEmpty else { throw TransferError.protocolViolation }
                    return PCFilePage(entries: entries, more: more)
                }
                let entry = try response.file()
                guard entries.count < PCFilePage.limit, names.insert(entry.id).inserted else {
                    throw TransferError.protocolViolation
                }
                entries.append(entry)
            }
        }
    }

    /// Progress reports payload bytes. Only a valid "saved" response confirms publication.
    /// Do not automatically retry an uploadUnconfirmed result, including after cancellation.
    public func upload(_ url: URL, progress: @escaping FileProgress = { _, _ in }) async throws -> String {
        try Task.checkCancellation()
        let source = try TransferSource(selected: url)
        return try await withChannel { channel in
            try await channel.message(["type": "upload", "name": source.entry.name, "size": source.entry.size])
            _ = try await channel.receive("accept")
            let finish = try await channel.sendChunks(source, progress: progress)
            return try await channel.confirmUpload(finish)
        }
    }

    public func download(_ name: String, to folder: URL, progress: @escaping FileProgress = { _, _ in }) async throws -> String {
        try Task.checkCancellation()
        guard PCFileEntry.valid(name) else { throw TransferError.invalidName }
        let directory = try TransferDirectory(folder)
        return try await withChannel { channel in
            try await channel.message(["type": "download", "name": name])
            guard let size = try await channel.receive("download").size, size >= 0 else { throw TransferError.size }
            let sink = try TransferSink(directory: directory, name: name, size: size)
            return try await channel.receiveFile(sink, size: size, progress: progress)
        }
    }
}

#if os(macOS)
extension PCStream {
    /// Called only after signature verification and explicit approval of both the device and folder.
    func serveFiles(_ directory: TransferDirectory) async throws {
        try await message(["type": "files"])
        let request = try await receive("list", "upload", "download")
        switch request.type {
        case "list":
            guard let offset = request.offset else { throw TransferError.protocolViolation }
            let page = try directory.page(offset)
            for entry in page.entries {
                try await message(["type": "file", "name": entry.name, "size": entry.size])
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
