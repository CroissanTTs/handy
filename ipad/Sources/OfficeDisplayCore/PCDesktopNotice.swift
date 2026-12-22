import CryptoKit
import Foundation
import Network

/// Transient result of a signed desktop attempt. Never encode the offer
/// into the device directory or expose it through status and diagnostics.
public struct PCDesktopNotice: Sendable, Equatable {
    public let reason: PCDesktopConflict
    private let offer: String?
    public var mayRelease: Bool { offer != nil }

    init(reason: PCDesktopConflict, offer: String?) {
        self.reason = reason
        if reason == .active || reason == .paused, let offer, offer.utf8.count == 43,
           offer.utf8.allSatisfy({ (65...90).contains($0) || (97...122).contains($0) ||
                                  (48...57).contains($0) || $0 == 45 || $0 == 95 }) {
            self.offer = offer
        } else { self.offer = nil }
    }

    public enum Failure: Error { case stale, noConfirmation }

    /// A status query cannot release the desktop. An old host can still support
    /// signed release without the separate, optional display name lookup.
    @MainActor
    public func ownerName(host: String, port: UInt16, pin: String, identity: Curve25519.Signing.PrivateKey,
                          preference: PCPathPreference, current: @MainActor () -> Bool) async throws -> String? {
        guard let offer else { return nil }
        do {
            let data = try await PCDesktopPresence.query(host: host, port: port, pin: pin, identity: identity,
                                                         preference: preference, offer: offer, current: current)
            if let fields = try? JSONDecoder().decode([String: String].self, from: data),
               fields.count == 2, fields["type"] == "desktop_owner", let label = fields["controller_name"] {
                return PCDesktopPresence.safeName(label)
            }
            throw Failure.stale
        } catch PCDesktopPresence.QueryError.unsupported, PCDesktopPresence.QueryError.noStatusChannel { return nil }
    }

    /// No optimistic reconnect. Only a complete acknowledgment from this
    /// pinned host may trigger a separate, ordinary desktop admission.
    @MainActor
    public func release(host: String, port: UInt16, pin: String, identity: Curve25519.Signing.PrivateKey,
                        preference: PCPathPreference, current: @MainActor () -> Bool) async throws {
        guard let offer, let port = NWEndpoint.Port(rawValue: port),
              PCDestination.validated(host) == host, PCFingerprintChange.isDigest(pin),
              !Task.isCancelled, current() else { throw Failure.stale }
        let queue = DispatchQueue(label: "handy.desktop.release", qos: .utility)
        let trust = PCLeafCheck()
        let link = PCTransport.client(host: host, port: port, pin: pin, preference: preference, queue: queue) {
            trust.verify($0)
        }
        let stream = PCStream(link)
        link.start(queue: queue)
        defer { link.cancel() }
        do {
            try await withTaskCancellationHandler {
                let hello = try await stream.json(timeout: 5)
                guard trust.verified else { throw Failure.stale }
                let nonce = try OfficeWire.validatedHello(hello, fingerprint: pin)
                let proof = try PCProof(identity: identity, host: pin, nonce: nonce, channel: .desktopRelease,
                                        name: PCProof.appleName, session: offer)
                guard !Task.isCancelled, current() else { throw Failure.stale }
                try await stream.send(OfficeWire.jsonPacket(proof), timeout: 5)
                let data = try await stream.json(timeout: 5)
                guard !Task.isCancelled, current() else { throw Failure.stale }
                if let fields = try? JSONDecoder().decode([String: String].self, from: data),
                   fields == ["type": "desktop_released"] { return }
                if let result = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                   result["type"] as? String == "error" { throw Failure.stale }
                throw Failure.noConfirmation
            } onCancel: { link.cancel() }
        } catch {
            if let change = trust.change { throw change }
            throw error
        }
    }
}
