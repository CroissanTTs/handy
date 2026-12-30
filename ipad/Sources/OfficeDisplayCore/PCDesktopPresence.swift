import CryptoKit
import Foundation
import Network

/// A fresh, read-only observation. None of these values grants desktop access.
public enum PCDesktopPresence: Equatable, Sendable {
    case idle, controlled, busy, offline, unknown, unsupported, locked, restricted, unpaired, identityChanged
    static let alpn = "handy-desktop-status-v1"

    static func decode(_ reply: [String: String]) -> Self {
        guard reply.count == 2, reply["type"] == "desktop_status", let value = reply["state"] else {
            return .unknown
        }
        switch value {
        case "idle": return .idle
        case "host_locked": return .locked
        default:
            switch PCDesktopConflict(rawValue: value) {
            case .active, .paused: return .controlled
            case .approval, .transfer, .controller, .temporary, .transition: return .busy
            case .unspecified, nil: return .unknown
            }
        }
    }

    /// The name is for one alert only. Never display raw handshake labels, addresses,
    /// account identifiers, terminal controls, or delimiters used by the alert.
    static func safeName(_ raw: String?) -> String? {
        guard var raw else { return nil }
        let prefix = "Handy Windows - "
        if raw.hasPrefix(prefix) { raw.removeFirst(prefix.count) }
        guard let name = try? DeviceNameV1.normalize(raw),
              !PCProof.isVisitor(name), !["Handy Apple", "Handy Android", "Handy Android v2",
                                          "Handy Windows", "Handy Windows -", "Handy"].contains(name),
              name.rangeOfCharacter(from: CharacterSet(charactersIn: ".:/\\@「」<>")) == nil,
              !name.unicodeScalars.allSatisfy({ CharacterSet.decimalDigits.contains($0) }) else { return nil }
        return name
    }

    @MainActor
    public static func check(host: String, port: UInt16 = OfficeWire.port, pin: String,
                             identity: Curve25519.Signing.PrivateKey, preference: PCPathPreference,
                             current: @MainActor () -> Bool = { true }) async -> Self {
        do {
            let data = try await query(host: host, port: port, pin: pin, identity: identity,
                                       preference: preference, offer: nil, current: current)
            if let fields = try? JSONDecoder().decode([String: String].self, from: data) {
                return decode(fields)
            }
            struct Refusal: Decodable { let type: String; let code: Int }
            guard let reply = try? JSONDecoder().decode(Refusal.self, from: data),
                  reply.type == "error" else { return .unknown }
            switch reply.code {
            case -2: return .unpaired
            case -4, -6: return .restricted
            default: return .unknown
            }
        } catch is PCFingerprintChange { return .identityChanged }
        catch QueryError.unreachable { return .offline }
        catch QueryError.restricted { return .restricted }
        catch QueryError.noStatusChannel { return .unsupported }
        catch { return .unknown }
    }

    enum QueryError: Error { case unreachable, restricted, unsupported, noStatusChannel }

    /// Network.framework can finish the read before updating connection.state.
    /// A TLS alert or reset alone proves neither an offline host nor a legacy
    /// Handy version. Only a verified hello can establish missing support.
    static func beforeVerification(_ readError: NWError?, state: NWConnection.State) -> QueryError {
        let stateError: NWError?
        switch state {
        case .waiting(let reason), .failed(let reason): stateError = reason
        default: stateError = nil
        }
        var result = QueryError.unreachable
        for case let error? in [readError, stateError] {
            switch error {
            case .posix(.EACCES), .posix(.EPERM): return .restricted
            case .tls, .posix(.ECONNRESET): result = .unsupported
            default: break
            }
        }
        return result
    }

    /// ALPN is exclusive. Old peers never receive a probe framed as a desktop request.
    /// A total deadline also covers partial messages, rather than resetting per read.
    @MainActor
    static func query(host: String, port: UInt16, pin: String, identity: Curve25519.Signing.PrivateKey,
                      preference: PCPathPreference, offer: String?, current: @MainActor () -> Bool) async throws -> Data {
        guard let port = NWEndpoint.Port(rawValue: port), PCDestination.validated(host) == host,
              PCFingerprintChange.isDigest(pin), !Task.isCancelled, current() else { throw CancellationError() }
        let trust = PCLeafCheck()
        let queue = DispatchQueue(label: "handy.desktop.status", qos: .utility)
        let link = PCTransport.client(host: host, port: port, pin: pin, statusOnly: true,
                                      preference: preference, queue: queue) { trust.verify($0) }
        let stream = PCStream(link)
        let deadline = DispatchWorkItem { [weak link] in link?.cancel() }
        queue.asyncAfter(deadline: .now() + .seconds(3), execute: deadline)
        defer { deadline.cancel(); link.cancel() }
        link.start(queue: queue)
        do {
            return try await withTaskCancellationHandler {
                let hello = try await stream.json(timeout: 3)
                guard trust.verified else { throw QueryError.unsupported }
                let nonce = try OfficeWire.validatedHello(hello, fingerprint: pin)
                // Only a pinned Handy hello without a negotiated status channel
                // proves this receiver doesn't offer queries. A TLS failure alone
                // can also be a transient network error. Send no proof in either case.
                guard PCTransport.selected(link) == alpn else { throw QueryError.noStatusChannel }
                guard !Task.isCancelled, current(), nonce != offer else { throw CancellationError() }
                let proof = try PCProof(identity: identity, host: pin, nonce: nonce,
                                        channel: offer == nil ? .desktopStatus : .desktopOwner,
                                        name: PCProof.appleName, session: offer)
                try await stream.send(OfficeWire.jsonPacket(proof), timeout: 3)
                let reply = try await stream.json(timeout: 3)
                guard !Task.isCancelled, current() else { throw CancellationError() }
                return reply
            } onCancel: { link.cancel() }
        } catch {
            guard !Task.isCancelled, current() else { throw CancellationError() }
            if let change = trust.change { throw change }
            if link.currentPath?.unsatisfiedReason == .localNetworkDenied { throw QueryError.restricted }
            if trust.rejected { throw QueryError.unsupported }
            if !trust.verified {
                throw beforeVerification(stream.readError, state: link.state)
            }
            throw error
        }
    }
}
