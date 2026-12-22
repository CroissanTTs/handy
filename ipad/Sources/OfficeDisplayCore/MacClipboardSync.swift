#if os(macOS)
import Foundation

/// Read only after the revision changed. Recheck the expected revision immediately
/// before committing, then return the revision owned by that write.
@MainActor
public struct MacClipboardSource {
    let revision: () -> Int
    let read: () -> String?
    let write: (PCClipboardValue, Int) throws -> Int
    let permitted: () -> Bool

    public init(revision: @escaping () -> Int, read: @escaping () -> String?,
                write: @escaping (PCClipboardValue, Int) throws -> Int,
                permitted: @escaping () -> Bool = { true }) {
        self.revision = revision
        self.read = read
        self.write = write
        self.permitted = permitted
    }
}

/// No platform pasteboard representations, device times or local change counts cross this link.
enum PCClipboardUpdate: Equatable {
    enum Result: String { case ok, conflict, failed }
    case ready(UUID)
    case change(UUID, PCClipboardValue?)
    case put(UUID, UUID, PCClipboardValue)
    case result(UUID, UUID, Result)

    func packet() throws -> Data {
        var fields: [String: String]
        switch self {
        case .ready(let version):
            fields = ["type": "sync_ready", "rev": version.uuidString]
        case .change(let version, let value):
            guard value?.runs.isEmpty != false else { throw PCClipboardError.content }
            fields = ["type": "sync_change", "rev": version.uuidString, "text": value?.text].compactMapValues { $0 }
        case .put(let id, let base, let value):
            guard value.runs.isEmpty else { throw PCClipboardError.content }
            fields = ["type": "sync_put", "id": id.uuidString, "base": base.uuidString, "text": value.text]
        case .result(let id, let rev, let result):
            fields = ["type": "sync_result", "id": id.uuidString, "rev": rev.uuidString, "result": result.rawValue]
        }
        return try OfficeWire.message(fields)
    }

    static func decode(_ data: Data) throws -> Self {
        guard data.count <= 32_768,
              let fields = try? JSONDecoder().decode([String: String].self, from: data) else {
            throw PCClipboardError.content
        }
        func uuid(_ key: String) throws -> UUID {
            guard let raw = fields[key], raw.utf8.count == 36, let value = UUID(uuidString: raw) else {
                throw PCClipboardError.content
            }
            return value
        }
        switch fields["type"] {
        case "sync_ready" where fields.count == 2:
            return .ready(try uuid("rev"))
        case "sync_change" where fields.count == (fields["text"] == nil ? 2 : 3):
            return try .change(uuid("rev"), fields["text"].map { try PCClipboardValue(text: $0) })
        case "sync_put" where fields.count == 4:
            return try .put(uuid("id"), uuid("base"), PCClipboardValue(text: fields["text"] ?? ""))
        case "sync_result" where fields.count == 4:
            guard let result = Result(rawValue: fields["result"] ?? "") else { throw PCClipboardError.content }
            return try .result(uuid("id"), uuid("rev"), result)
        default: throw PCClipboardError.content
        }
    }
}

/// One per active desktop. Never retain clipboard text, even to suppress echoes.
/// The host owns the shared version. Only a successful local write changes its baseline.
@MainActor
final class MacClipboardSync {
    typealias Message = PCClipboardUpdate
    private let source: MacClipboardSource
    private let controller: Bool
    private(set) var observed: Int
    private var awaitingExplicitPaste = false
    private var rejected = false
    private var version: UUID?
    private var pending: (id: UUID, base: UUID)?
    private var deferredPaste: (revision: Int, completion: (Bool) -> Void)?
    private var closed = false
    var awaitingReceipt: UUID? { pending?.id }
    var ready: Bool { version != nil && !closed }
    var hasLocalChange: Bool { ready && pending == nil && observed != source.revision() }
    var canPasteNatively: Bool {
        controller && ready && pending == nil && deferredPaste == nil && !awaitingExplicitPaste &&
            !rejected && observed == source.revision()
    }

    init(controller source: MacClipboardSource, lastActive: Int? = nil) {
        self.source = source
        controller = true
        observed = source.revision()
        // Never upload a background copy on return. Explicit paste may choose it once.
        awaitingExplicitPaste = lastActive.map { $0 != observed } ?? false
    }

    init(host source: MacClipboardSource) {
        self.source = source
        controller = false
        observed = source.revision()
    }

    func greeting() throws -> Message {
        guard !controller, !closed, version == nil else { throw PCClipboardError.denied }
        let id = UUID()
        version = id
        return .ready(id)
    }

    func close() {
        closed = true
        pending = nil
        version = nil
        finishPaste(false)
    }

    private func finishPaste(_ success: Bool) {
        let completion = deferredPaste?.completion
        deferredPaste = nil
        completion?(success)
    }

    /// A second change while waiting supersedes the first. Read only the last value after its ACK.
    func poll(explicit: Bool = false) throws -> [Message] {
        guard !closed else { throw PCClipboardError.denied }
        guard let version, pending == nil else { return [] }
        let count = source.revision()
        guard count != observed || (explicit && awaitingExplicitPaste) else { return [] }
        let value = source.read().flatMap { try? PCClipboardValue(text: $0) }
        guard count == source.revision(), !closed else { return [] }
        observed = count
        awaitingExplicitPaste = false
        let id = UUID()
        if controller {
            rejected = true
            guard let value else { return [] }
            let message = Message.put(id, version, value)
            guard (try? message.packet()) != nil else { return [] }
            rejected = false
            pending = (id, version)
            return [message]
        }
        self.version = id
        let message = Message.change(id, value)
        return [(try? message.packet()) == nil ? .change(id, nil) : message]
    }

    /// Only the user's shortcut can create a pending paste. An automatic update never can.
    func paste(_ completion: @escaping (Bool) -> Void) throws -> [Message] {
        guard controller, !closed, deferredPaste == nil else { throw PCClipboardError.denied }
        deferredPaste = (source.revision(), completion)
        return try advanceController()
    }

    private func advanceController() throws -> [Message] {
        // A paste can precede the authenticated greeting or the previous
        // automatic write's receipt. It may follow only the revision requested.
        if let requested = deferredPaste?.revision, requested != source.revision() {
            finishPaste(false)
        }
        let packets = try poll(explicit: deferredPaste != nil)
        if let requested = deferredPaste?.revision, ready, pending == nil {
            finishPaste(!rejected && requested == observed && requested == source.revision())
        }
        return packets
    }

    private func apply(_ value: PCClipboardValue) throws {
        guard !closed, observed == source.revision() else { throw PCClipboardError.denied }
        observed = try source.write(value, observed)
    }

    func receive(_ message: Message) throws -> [Message] {
        guard !closed else { throw PCClipboardError.denied }
        switch message {
        case .ready(let id) where controller && version == nil:
            version = id
            return try advanceController()
        case .put(let id, let base, let value) where !controller && version != nil:
            // Detect an intervening local copy even when the next observation has not run.
            var changes = try poll()
            var result = Message.Result.conflict
            if base == version, observed == source.revision() {
                do {
                    try apply(value)
                    version = UUID()
                    result = .ok
                } catch {
                    if observed == source.revision() { result = .failed }
                    else { changes += try poll() }
                }
            }
            guard let version, !closed else { throw PCClipboardError.denied }
            return changes + [.result(id, version, result)]
        case .change(let id, let value) where controller && version != nil && id != version:
            version = id
            awaitingExplicitPaste = false
            rejected = false
            let local = source.revision()
            if observed != local {
                // These edits crossed. Keep both boards intact. Advancing the
                // base on an unsent copy would silently undo the host's copy.
                observed = local
            } else if let value, pending == nil {
                try apply(value)
            }
            return []
        case .result(let id, let rev, let result) where controller:
            guard let sent = pending, sent.id == id,
                  result == .ok ? (sent.base == version && rev != version) : rev == version
            else { throw PCClipboardError.unconfirmed }
            version = rev
            pending = nil
            // A conflict cancels this particular shortcut. The next deliberate
            // paste may use the host's current board without resending anything.
            rejected = result == .failed
            if result != .ok { finishPaste(false) }
            return try advanceController()
        default: throw PCClipboardError.content
        }
    }
}
#endif
