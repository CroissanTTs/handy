import CryptoKit
import Foundation
import Network
import Security

/// A transparent Network.framework layer directly above TCP. It never reads or changes TLS bytes.
private final class PCTransportMarker: NWProtocolFramerImplementation {
    static let label = "Handy TCP milestone"
    static let definition = NWProtocolFramer.Definition(implementation: PCTransportMarker.self)

    required init(framer: NWProtocolFramer.Instance) {}

    func start(framer: NWProtocolFramer.Instance) -> NWProtocolFramer.StartResult {
        framer.passThroughInput()
        framer.passThroughOutput()
        (framer.options["connected"] as? () -> Void)?()
        return .ready
    }

    func handleInput(framer: NWProtocolFramer.Instance) -> Int { 0 }
    func handleOutput(framer: NWProtocolFramer.Instance, message: NWProtocolFramer.Message,
                      messageLength: Int, isComplete: Bool) {}
    func wakeup(framer: NWProtocolFramer.Instance) {}
    func stop(framer: NWProtocolFramer.Instance) -> Bool { true }
    func cleanup(framer: NWProtocolFramer.Instance) {}
}

/// A fresh certificate check is required on every PC channel, including file connections.
enum PCTransport {
    static func client(host: String, port: NWEndpoint.Port, pin: String?, pair: Bool = false,
                       queue: DispatchQueue, connected: (() -> Void)? = nil,
                       verified: @escaping (String?) -> Void) -> NWConnection {
        let tls = NWProtocolTLS.Options()
        let options = tls.securityProtocolOptions
        sec_protocol_options_set_min_tls_protocol_version(options, .TLSv12)
        sec_protocol_options_set_tls_resumption_enabled(options, false)
        sec_protocol_options_set_tls_tickets_enabled(options, false)
        sec_protocol_options_set_verify_block(options, { _, trust, done in
            let reference = sec_trust_copy_ref(trust).takeRetainedValue()
            guard let chain = SecTrustCopyCertificateChain(reference) as? [SecCertificate],
                  let leaf = chain.first else { verified(nil); return done(false) }
            let actual = SHA256.hash(data: SecCertificateCopyData(leaf) as Data).hex
            let valid = actual == pin || (pair && pin == nil)
            verified(valid ? actual : nil)
            done(valid)
        }, queue)
        let tcp = NWProtocolTCP.Options()
        tcp.noDelay = true
        let parameters = NWParameters(tls: tls, tcp: tcp)
        if let connected {
            // Only the explicit hello check requests this milestone. TLS stays above the marker.
            let marker = NWProtocolFramer.Options(definition: PCTransportMarker.definition)
            marker["connected"] = { queue.async { connected() } } as () -> Void
            parameters.defaultProtocolStack.applicationProtocols.append(marker)
        }
        return NWConnection(host: NWEndpoint.Host(host), port: port, using: parameters)
    }
}

/// One outstanding operation at a time. A single timer bounds both reads and writes.
/// The owner can hand a live, authenticated socket to a desktop session after disarming the timer.
final class PCStream: @unchecked Sendable {
    let link: NWConnection
    private let timer: DispatchSourceTimer
    private let lock = NSLock()
    private var failure: TransferError = .transport

    init(_ link: NWConnection) {
        self.link = link
        timer = DispatchSource.makeTimerSource(queue: .global(qos: .utility))
        timer.setEventHandler { [weak self] in
            self?.fail(.timeout)
            self?.link.cancel()
        }
        timer.resume()
    }

    deinit { timer.cancel() }

    func fail(_ reason: TransferError) {
        lock.lock()
        failure = reason
        lock.unlock()
    }

    private func error() -> TransferError {
        lock.lock()
        defer { lock.unlock() }
        return failure
    }

    func send(_ data: Data, timeout: Int = 30) async throws {
        try Task.checkCancellation()
        timer.schedule(deadline: .now() + .seconds(timeout))
        defer { timer.schedule(deadline: .distantFuture) }
        try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
            link.send(content: data, completion: .contentProcessed { [self] error in
                if error != nil { continuation.resume(throwing: self.error()) }
                else { continuation.resume() }
            })
        }
    }

    func message(_ fields: [String: Any]) async throws {
        try await send(OfficeWire.message(fields))
    }

    func read(_ count: Int, timeout: Int = 30) async throws -> Data {
        try Task.checkCancellation()
        guard (1...65536).contains(count) else { throw TransferError.size }
        timer.schedule(deadline: .now() + .seconds(timeout))
        defer { timer.schedule(deadline: .distantFuture) }
        return try await withCheckedThrowingContinuation { continuation in
            link.receive(minimumIncompleteLength: count, maximumLength: count) { [self] data, _, _, error in
                guard let data, data.count == count, error == nil else {
                    return continuation.resume(throwing: self.error())
                }
                continuation.resume(returning: data)
            }
        }
    }

    func json(timeout: Int = 30) async throws -> Data {
        let header = try OfficeWire.header(await read(5, timeout: timeout))
        guard header.kind == .json else { throw TransferError.protocolViolation }
        return try await read(header.payloadBytes, timeout: timeout)
    }
}
