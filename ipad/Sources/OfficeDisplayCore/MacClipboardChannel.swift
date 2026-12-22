#if os(macOS)
import CryptoKit
import Foundation
import Network

/// One authenticated, ordered link beside the desktop. Neither clipboard traffic
/// nor a stalled paste acknowledgment can occupy the input or video queue.
@MainActor
final class MacClipboardChannel {
    private let stream: PCStream
    private let sync: MacClipboardSync
    private let current: () -> Bool
    private let validate: () -> Bool
    private var poller: Task<Void, Never>?
    private var closed = false
    private(set) var interrupted = false
    private var queued = 0
    private var waiting: (id: UUID, since: TimeInterval)?
    var ready: Bool { !closed && sync.ready }
    var observedRevision: Int { sync.observed }

    init(stream: PCStream, sync: MacClipboardSync, current: @escaping () -> Bool,
         validate: @escaping () -> Bool = { true }) {
        self.stream = stream
        self.sync = sync
        self.current = current
        self.validate = validate
    }

    func close() {
        guard !closed else { return }
        closed = true
        poller?.cancel()
        poller = nil
        stream.link.cancel()
        sync.close()
    }

    /// Only an established channel lost to transport can be replaced. A local
    /// close, failed admission or malformed reply never requests another dial.
    private func lostTransport() {
        guard !closed else { return }
        interrupted = ready
        close()
    }

    private func check() throws {
        guard !closed, !Task.isCancelled, current(), validate() else { throw PCClipboardError.denied }
    }

    func paste(_ completion: @escaping (Bool) -> Void) {
        // No clipboard exchange for an ordinary target shortcut. The desktop
        // already authorizes keyboard input, as it does for every other key.
        if !closed, !Task.isCancelled, current(), sync.canPasteNatively {
            return completion(true)
        }
        do { try check() } catch { close(); return completion(false) }
        // An accepted request owns its completion until either its ACK or close.
        // A second shortcut cannot replace the first pending one.
        let packets: [PCClipboardUpdate]
        do { packets = try sync.paste(completion) } catch { return completion(false) }
        do { try enqueue(packets) } catch { close() }
    }

    func connect(pin: String, parent: String, key: Curve25519.Signing.PrivateKey, trust: PCLeafCheck) async {
        defer { close() }
        do {
            let hello = try await stream.json(timeout: 8)
            try check()
            guard trust.verified, PCTransport.isSplit(stream.link) else { throw PCClipboardError.identity }
            let nonce = try OfficeWire.validatedHello(hello, fingerprint: pin)
            guard nonce != parent else { throw PCClipboardError.identity }
            let proof = try PCProof(identity: key, host: pin, nonce: nonce, channel: .clipboardSync,
                                    name: PCProof.appleName, session: parent)
            try await stream.send(OfficeWire.jsonPacket(proof), timeout: 8)
            let grant = try PCClipboardUpdate.decode(await stream.json(timeout: 8))
            try check()
            guard case .ready = grant else { throw PCClipboardError.denied }
            try enqueue(sync.receive(grant))
            try await run()
        } catch TransferError.transport, TransferError.timeout {
            lostTransport()
        } catch { /* The desktop stays connected. Never retry an uncertain write. */ }
    }

    func serve() async {
        defer { close() }
        do {
            try check()
            try await stream.send(sync.greeting().packet(), timeout: 8)
            try await run()
        } catch { /* A failed sync does not change the associated display or its grants. */ }
    }

    private func run() async throws {
        try check()
        poller = Task { [weak self] in
            while !Task.isCancelled {
                do { try await Task.sleep(for: .milliseconds(125)) } catch { return }
                guard let self else { return }
                do { try self.observe() }
                catch TransferError.timeout { return self.lostTransport() }
                catch { return self.close() }
            }
        }
        var began = ProcessInfo.processInfo.systemUptime, count = 0
        while !closed {
            // The live parent already supplies liveness. A quiet clipboard needs
            // neither a polling request nor a fresh connection after a timeout.
            let header = try OfficeWire.header(await stream.read(5, timeout: nil))
            guard header.kind == .json else { throw PCClipboardError.content }
            let now = ProcessInfo.processInfo.systemUptime
            if now - began >= 1 { began = now; count = 0 }
            count += 1
            guard count <= 32 else { throw PCClipboardError.content }
            let message = try PCClipboardUpdate.decode(await stream.read(header.payloadBytes, timeout: 8))
            try check()
            try enqueue(sync.receive(message))
        }
    }

    private func observe() throws {
        guard !closed, current() else { throw PCClipboardError.denied }
        if let waiting, ProcessInfo.processInfo.systemUptime - waiting.since >= 8 {
            throw TransferError.timeout
        }
        // Idle observes a counter only. Never reload credentials or clipboard data on every tick.
        guard sync.hasLocalChange else { return }
        try check()
        try enqueue(sync.poll())
    }

    /// Submissions remain in MainActor order. Bound queued sends even if a peer stops reading.
    private func enqueue(_ messages: [PCClipboardUpdate]) throws {
        if let id = sync.awaitingReceipt {
            if waiting?.id != id { waiting = (id, ProcessInfo.processInfo.systemUptime) }
        } else { waiting = nil }
        for message in messages {
            guard !closed, current(), queued < 4 else { throw PCClipboardError.unconfirmed }
            let packet = try message.packet()
            queued += 1
            stream.link.send(content: packet, completion: .contentProcessed { [weak self] error in
                Task { @MainActor [weak self] in
                    guard let self else { return }
                    self.queued -= 1
                    if error != nil { self.lostTransport() }
                }
            })
        }
    }
}
#endif
