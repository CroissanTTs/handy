import CryptoKit
import Foundation
import Network

/// Mac's get is text-only. On Windows get can enumerate and stream files,
/// so the editor may use only the explicitly negotiated get_text command.
enum PCClipboardRead: String {
    case mac = "get"
    case windows = "get_text"
}

/// An optional, bounded text write on the already authenticated desktop input
/// stream. Neither the write nor its receipt represents a keyboard command.
enum PCInputClipboard {
    static let capability = "clipboard-input-v1"
    static let write = "clipboard_write"
    static let reply = "clipboard_result"
    private static let maxText = 4096
    private static let maxBody = 8192

    /// A nil result means use the ordinary clipboard channel before sending anything.
    static func packet(_ value: PCClipboardValue, id: UUID) throws -> Data? {
        guard value.runs.isEmpty, value.text.utf8.count <= maxText else { return nil }
        let packet = try OfficeWire.message(["type": write, "id": id.uuidString, "text": value.text])
        return packet.count - 5 <= maxBody ? packet : nil
    }

    static func request(_ data: Data) throws -> (id: UUID, value: PCClipboardValue) {
        guard data.count <= maxBody, let fields = try? JSONDecoder().decode([String: String].self, from: data),
              fields.count == 3, fields["type"] == write,
              let token = fields["id"], let id = UUID(uuidString: token),
              let text = fields["text"], text.utf8.count <= maxText else { throw PCClipboardError.content }
        return (id, try PCClipboardValue(text: text))
    }

    static func receipt(_ data: Data) throws -> (id: UUID, result: Result<Void, PCClipboardError>) {
        guard data.count <= 256, let fields = try? JSONDecoder().decode([String: String].self, from: data),
              fields.count == 3, fields["type"] == reply,
              let token = fields["id"], let id = UUID(uuidString: token) else { throw PCClipboardError.unconfirmed }
        switch fields["result"] {
        case "ok": return (id, .success(()))
        case "denied": return (id, .failure(.denied))
        case "failed": return (id, .failure(.unconfirmed))
        default: throw PCClipboardError.unconfirmed
        }
    }
}

/// A single, deliberate clipboard operation on a separate authenticated socket.
/// The caller must keep the initiating display and UI permission alive throughout.
@MainActor
public final class PCClipboard {
    private let host: String
    private let port: UInt16
    private let pin: String
    private let identity: Curve25519.Signing.PrivateKey
    private let preference: PCPathPreference
    private let allowStyled: Bool
    private let readOperation: PCClipboardRead?
    private let visitor: Bool
    private let current: @MainActor () -> Bool

    public init(host: String, pin: String, identity: Curve25519.Signing.PrivateKey, port: UInt16 = OfficeWire.port,
                preference: PCPathPreference = .system, allowStyled: Bool = false,
                readingFrom features: PCFeatures? = nil, visitor: Bool = false, current: @escaping @MainActor () -> Bool) {
        self.host = host
        self.pin = pin
        self.identity = identity
        self.port = port
        self.preference = preference
        self.allowStyled = allowStyled
        readOperation = features?.clipboardRead
        self.visitor = visitor
        self.current = current
    }

    public func send(_ value: PCClipboardValue) async throws {
        _ = try await exchange(value.packet(allowStyled: allowStyled), writing: true)
    }

    public func fetchText() async throws -> String {
        try requireCurrent()
        guard let readOperation else { throw PCClipboardError.unsupported }
        let response = try await exchange(OfficeWire.message(["type": readOperation.rawValue]), writing: false)
        if response["type"] as? String == "names" { throw PCClipboardError.unsupported }
        return try PCClipboardValue.decode(response, allowStyled: false).text
    }

    private func requireCurrent() throws {
        try Task.checkCancellation()
        guard current() else { throw PCClipboardError.denied }
    }

    private func exchange(_ packet: Data, writing: Bool) async throws -> [String: Any] {
        try requireCurrent()
        guard let port = NWEndpoint.Port(rawValue: port), PCDestination.validated(host) == host,
              PCFingerprintChange.isDigest(pin) else { throw PCClipboardError.identity }
        let queue = DispatchQueue(label: "handy.clipboard", qos: .utility)
        let trust = PCLeafCheck()
        let link = PCTransport.client(host: host, port: port, pin: pin, preference: preference, queue: queue) {
            trust.verify($0)
        }
        let stream = PCStream(link)
        link.start(queue: queue)
        defer { link.cancel() }
        var submitted = false
        do {
            return try await withTaskCancellationHandler {
                let hello = try await stream.json(timeout: 8)
                guard trust.verified else { throw PCClipboardError.identity }
                let nonce = try OfficeWire.validatedHello(hello, fingerprint: pin)
                try requireCurrent()
                let proof = try PCProof(identity: identity, host: pin, nonce: nonce, channel: .clipboard,
                                        name: visitor ? PCProof.appleGuestName : PCProof.appleName)
                try await stream.send(OfficeWire.jsonPacket(proof), timeout: 8)
                let grant = try await read(stream)
                guard grant["type"] as? String == "clipboard", grant.count == 1 else { throw PCClipboardError.denied }
                try requireCurrent()
                submitted = writing
                try await stream.send(packet, timeout: 8)
                let reply = try await read(stream)
                if writing {
                    guard reply["type"] as? String == "done", reply.count == 1 else { throw PCClipboardError.unconfirmed }
                    submitted = false
                }
                try requireCurrent()
                return reply
            } onCancel: { link.cancel() }
        } catch let reason as PCClipboardError {
            if submitted && reason != .content && reason != .denied { throw PCClipboardError.unconfirmed }
            throw reason
        } catch {
            if submitted { throw PCClipboardError.unconfirmed }
            try Task.checkCancellation()
            if let change = trust.change { throw change }
            if trust.rejected { throw PCClipboardError.identity }
            throw PCClipboardError.disconnected
        }
    }

    private func read(_ stream: PCStream) async throws -> [String: Any] {
        let object = try clipboardFields(await stream.json(timeout: 10))
        if object["type"] as? String == "error" {
            switch clipboardInteger(object["code"]) {
            case -9: throw PCClipboardError.content
            case -2, -8: throw PCClipboardError.denied
            default: throw PCClipboardError.disconnected
            }
        }
        return object
    }
}

#if os(macOS)
/// A Windows copy request is valid for one foreground application and one
/// posted Command-C. An unrelated pasteboard change cannot arm a request.
@MainActor
public final class MacClipboardCopy {
    public typealias Snapshot = (revision: Int, focus: Int32)
    private let snapshot: () -> Snapshot?
    private let canRead: () -> Bool
    @MainActor private final class Request {
        let initial: Snapshot
        var posted = false
        var cancelled = false
        init(_ initial: Snapshot) { self.initial = initial }
    }
    private var pending: Request?
    var timeout = Duration.seconds(8)

    public init(canRead: @escaping () -> Bool = { true }, snapshot: @escaping () -> Snapshot?) {
        self.canRead = canRead
        self.snapshot = snapshot
    }

    public func cancel() { pending = nil }

    /// Called synchronously at the final dispatch site after input checks.
    /// Without a request this never consults the pasteboard or active app.
    public func willPost(_ key: MacKeyState.Transition) {
        guard let request = pending, !request.cancelled, key.down else { return }
        if key.key == 54 || key.key == 55 { return }
        guard !request.posted, key.key == 8, key.modifiers == [54] || key.modifiers == [55],
              let now = snapshot(), now == request.initial else {
            request.cancelled = true
            return
        }
        request.posted = true
    }

    fileprivate func selection(_ stream: PCStream, read: () throws -> String,
                               current: () -> Bool) async throws -> Data {
        guard let initial = snapshot() else { throw PCClipboardError.denied }
        let request = Request(initial)
        pending = request
        defer { if pending === request { pending = nil } }
        // There are no more client messages on this single-use channel.
        // Observe EOF as well as revocation of the associated display.
        stream.link.receive(minimumIncompleteLength: 1, maximumLength: 1) { [weak request] _, _, _, _ in
            Task { @MainActor [weak request] in request?.cancelled = true }
        }
        let deadline = ContinuousClock.now + timeout
        try await stream.message(["type": "copy_ready"])
        while true {
            try await Task.sleep(for: .milliseconds(40))
            guard pending === request, !request.cancelled, current(),
                  let now = snapshot(), now.focus == initial.focus else { throw PCClipboardError.denied }
            guard ContinuousClock.now < deadline else { throw TransferError.timeout }
            guard now.revision != initial.revision else { continue }
            guard request.posted, canRead(), current(), let checked = snapshot(), checked == now else {
                throw PCClipboardError.denied
            }
            let value = try PCClipboardValue(text: read())
            guard current(), pending === request, !request.cancelled,
                  let final = snapshot(), final == now else { throw PCClipboardError.denied }
            guard ContinuousClock.now < deadline else { throw TransferError.timeout }
            return try value.packet(allowStyled: false)
        }
    }
}

/// Injected by the sharing window only after explicit local consent.
/// Tests supply an isolated in-memory implementation.
@MainActor
public struct MacClipboardAccess {
    private let read: () throws -> String
    private let write: (PCClipboardValue) throws -> Void
    private let copy: MacClipboardCopy?
    var supportsCopy: Bool { copy != nil }
    let sync: MacClipboardSource?

    public init(read: @escaping () throws -> String, write: @escaping (PCClipboardValue) throws -> Void,
                copy: MacClipboardCopy? = nil, sync: MacClipboardSource? = nil) {
        self.read = read
        self.write = write
        self.copy = copy
        self.sync = sync
    }

    func writePlainText(_ value: PCClipboardValue) throws {
        guard value.runs.isEmpty else { throw PCClipboardError.content }
        try write(value)
    }

    func serve(_ stream: PCStream, current: () -> Bool) async throws {
        guard current() else { return try await stream.message(["type": "error", "code": -8]) }
        try await stream.message(["type": "clipboard"])
        let request = try await stream.json(timeout: 10)
        try Task.checkCancellation()
        guard current() else { return try await stream.message(["type": "error", "code": -8]) }
        let reply: Data
        do {
            let fields = try clipboardFields(request)
            let type = fields["type"] as? String
            if type == "copy", fields.count == 1 {
                guard let copy else { throw PCClipboardError.denied }
                reply = try await copy.selection(stream, read: read, current: current)
            } else if type == "get", fields.count == 1 {
                let text = try read()
                reply = try PCClipboardValue(text: text).packet(allowStyled: false)
            } else {
                if type != "finish" || fields.count != 1 {
                    let value = try PCClipboardValue.decode(fields, allowStyled: true)
                    try write(value)
                }
                reply = try OfficeWire.message(["type": "done"])
            }
        } catch is CancellationError {
            throw CancellationError()
        } catch PCClipboardError.denied {
            return try await stream.message(["type": "error", "code": -8])
        } catch TransferError.timeout {
            return try await stream.message(["type": "error", "code": -10])
        } catch {
            return try await stream.message(["type": "error", "code": -9])
        }
        try Task.checkCancellation()
        guard current() else { return try await stream.message(["type": "error", "code": -8]) }
        try await stream.send(reply, timeout: 8)
    }
}
#endif
