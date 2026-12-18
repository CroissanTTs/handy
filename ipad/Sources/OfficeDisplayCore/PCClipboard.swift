import CryptoKit
import Foundation
import Network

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
    private let visitor: Bool
    private let current: @MainActor () -> Bool

    public init(host: String, pin: String, identity: Curve25519.Signing.PrivateKey, port: UInt16 = OfficeWire.port,
                preference: PCPathPreference = .system, allowStyled: Bool = false,
                visitor: Bool = false, current: @escaping @MainActor () -> Bool) {
        self.host = host
        self.pin = pin
        self.identity = identity
        self.port = port
        self.preference = preference
        self.allowStyled = allowStyled
        self.visitor = visitor
        self.current = current
    }

    public func send(_ value: PCClipboardValue) async throws {
        _ = try await exchange(value.packet(allowStyled: allowStyled), writing: true)
    }

    public func fetchText() async throws -> String {
        let response = try await exchange(OfficeWire.message(["type": "get"]), writing: false)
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
/// Injected by the sharing window only after explicit local consent.
/// Tests supply an isolated in-memory implementation.
@MainActor
public struct MacClipboardAccess {
    private let read: () throws -> String
    private let write: (PCClipboardValue) throws -> Void

    public init(read: @escaping () throws -> String, write: @escaping (PCClipboardValue) throws -> Void) {
        self.read = read
        self.write = write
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
            if type == "get", fields.count == 1 {
                let text = try read()
                reply = try PCClipboardValue(text: text).packet(allowStyled: false)
            } else {
                if type != "finish" || fields.count != 1 {
                    let value = try PCClipboardValue.decode(fields, allowStyled: true)
                    try write(value)
                }
                reply = try OfficeWire.message(["type": "done"])
            }
        } catch {
            return try await stream.message(["type": "error", "code": -9])
        }
        try Task.checkCancellation()
        guard current() else { return try await stream.message(["type": "error", "code": -8]) }
        try await stream.send(reply, timeout: 8)
    }
}
#endif
