import CryptoKit
import Foundation
import Network
import Security

/// A foreground choice for one local host name, LAN, virtual LAN or loopback destination. This never
/// changes the system configuration. Network.framework still decides the effective route.
public enum PCPathPreference: Sendable {
    case system, preferDirect

    public static func supportsDirect(_ address: String) -> Bool {
        guard let host = PCDestination.validated(address) else { return false }
        switch NWEndpoint.Host(host) {
        case .ipv4(let ip):
            let bytes = ip.rawValue
            return bytes[0] == 10 || bytes[0] == 127 ||
                (bytes[0] == 172 && (16...31).contains(bytes[1])) ||
                (bytes[0] == 192 && bytes[1] == 168) ||
                (bytes[0] == 100 && (64...127).contains(bytes[1]))
        case .ipv6(let ip):
            let bytes = ip.rawValue
            return bytes[0] & 0xfe == 0xfc || (bytes.last == 1 && bytes.dropLast().allSatisfy { $0 == 0 })
        case .name:
            // Local Windows computer names and Bonjour names use the same
            // explicit, per-address option. Leave public DNS names alone.
            let name = host.hasSuffix(".") ? String(host.dropLast()) : host
            return name.hasSuffix(".local") ||
                (!name.contains(".") && name.contains(where: \.isLetter) && !name.hasPrefix("0x"))
        @unknown default: return false
        }
    }

    func parameters(host: String, tls: NWProtocolTLS.Options?) -> NWParameters {
        let tcp = NWProtocolTCP.Options()
        tcp.noDelay = true
        let parameters = NWParameters(tls: tls, tcp: tcp)
        if self == .preferDirect, Self.supportsDirect(host) { parameters.preferNoProxies = true }
        return parameters
    }
}

/// A transparent Network.framework layer directly above TCP. It never reads or changes TLS bytes.
@available(iOS 16, macCatalyst 16, *)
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

/// Transient evidence, never a trust decision. Keep both values out of logs,
/// status messages, retry summaries and Codable state.
public struct PCFingerprintChange: LocalizedError, Sendable, CustomStringConvertible, CustomDebugStringConvertible {
    public let saved: String
    public let received: String

    static func isDigest(_ value: String) -> Bool {
        value.utf8.count == 64 && value.utf8.allSatisfy { (48...57).contains($0) || (97...102).contains($0) }
    }

    public init?(saved: String, received: String) {
        guard Self.isDigest(saved), Self.isDigest(received), saved != received else { return nil }
        self.saved = saved
        self.received = received
    }

    public var description: String { "证书指纹已变更，已停止连接" }
    public var debugDescription: String { description }
    public var errorDescription: String? { description }
}

/// The Network queue completes certificate checks before the async channel
/// can exchange application messages. Never return the rejected leaf as valid.
final class PCLeafCheck {
    private let lock = NSLock()
    private var result: PCTransport.Verification?
    var verified: Bool { lock.withLock { result?.fingerprint != nil } }
    var rejected: Bool { lock.withLock { result != nil && result?.fingerprint == nil } }
    var change: PCFingerprintChange? {
        lock.withLock {
            guard case .mismatch(let value) = result else { return nil }
            return value
        }
    }
    func verify(_ value: PCTransport.Verification) { lock.withLock { result = value } }
}

/// A fresh certificate check is required on every PC channel, including file connections.
enum PCTransport {
    static let splitALPN = "handy-pc-v4"
    static let tilesALPN = "handy-pc-tiles-v1"
    static let hintedTiles = "handy-pc-tiles-hints-v1"
    static let hintedSplit = "handy-pc-hints-v1"
    static let hintedV3 = "handy-hints-v1"

    static func protocols(split: Bool, dictionary: Bool, hints: Bool) -> [String] {
        var offers: [String] = []
        if split && dictionary {
            if hints { offers.append(hintedTiles) }
            offers.append(tilesALPN)
        }
        if split {
            if hints { offers.append(hintedSplit) }
            offers.append(splitALPN)
        }
        if hints { offers.append(hintedV3) }
        return offers
    }

    static func validHintChannel(_ channel: PCChannel, selected: String?) -> Bool {
        if channel.isDesktopQuery || selected == PCDesktopPresence.alpn {
            return channel.isDesktopQuery && selected == PCDesktopPresence.alpn
        }
        if selected == DeviceNameV1.alpn || channel == .deviceName {
            return channel == .deviceName && selected == DeviceNameV1.alpn
        }
        switch selected {
        case hintedTiles, hintedSplit: return channel == .splitDesktop
        case hintedV3: return channel == .desktop
        default: return true
        }
    }

    static func usesHints(_ link: NWConnection) -> Bool {
        guard let name = selected(link) else { return false }
        return [hintedTiles, hintedSplit, hintedV3].contains(name)
    }

    static func isPrimarySplit(_ link: NWConnection) -> Bool {
        isSplit(link) || selected(link) == hintedSplit
    }

    // A-011 remains confined to a separate, loopback-only lab build. No
    // user preference, capability JSON or media header can enable it.
    #if HANDY_REGION_LAB
    static let regionsALPN: String? = "handy-pc-regions-v1"
    #else
    static let regionsALPN: String? = nil
    #endif

    static func selected(_ link: NWConnection) -> String? {
        guard let tls = link.metadata(definition: NWProtocolTLS.definition) as? NWProtocolTLS.Metadata,
              let name = sec_protocol_metadata_get_negotiated_protocol(tls.securityProtocolMetadata)
        else { return nil }
        return String(cString: name)
    }

    // The input connection must negotiate the original v4 protocol.
    static func isSplit(_ link: NWConnection) -> Bool { selected(link) == splitALPN }
    static func usesRegions(_ link: NWConnection) -> Bool {
        guard let regionsALPN else { return false }
        return selected(link) == regionsALPN
    }
    static func usesDictionary(_ link: NWConnection) -> Bool {
        selected(link) == tilesALPN || selected(link) == hintedTiles || usesRegions(link)
    }

    enum Verification {
        case unavailable, mismatch(PCFingerprintChange), accepted(String)

        var fingerprint: String? {
            if case .accepted(let fingerprint) = self { return fingerprint }
            return nil
        }
    }

    static func client(host: String, port: NWEndpoint.Port, pin: String?, pair: Bool = false, split: Bool = false,
                       offerDictionary: Bool = false, offerHints: Bool = false, namesOnly: Bool = false,
                       statusOnly: Bool = false,
                       preference: PCPathPreference = .system, queue: DispatchQueue, connected: (() -> Void)? = nil,
                       verified: @escaping (Verification) -> Void) -> NWConnection {
        let tls = NWProtocolTLS.Options()
        let options = tls.securityProtocolOptions
        sec_protocol_options_set_min_tls_protocol_version(options, .TLSv12)
        if statusOnly {
            sec_protocol_options_add_tls_application_protocol(options, PCDesktopPresence.alpn)
        } else if namesOnly {
            sec_protocol_options_add_tls_application_protocol(options, DeviceNameV1.alpn)
        } else if !pair && pin != nil {
            if split, offerDictionary, let regionsALPN, host == "127.0.0.1" {
                sec_protocol_options_add_tls_application_protocol(options, regionsALPN)
            }
            for name in protocols(split: split, dictionary: offerDictionary, hints: offerHints) {
                sec_protocol_options_add_tls_application_protocol(options, name)
            }
        }
        sec_protocol_options_set_tls_resumption_enabled(options, false)
        sec_protocol_options_set_tls_tickets_enabled(options, false)
        sec_protocol_options_set_verify_block(options, { _, trust, done in
            let reference = sec_trust_copy_ref(trust).takeRetainedValue()
            guard let chain = SecTrustCopyCertificateChain(reference) as? [SecCertificate],
                  let leaf = chain.first else { verified(.unavailable); return done(false) }
            let actual = SHA256.hash(data: SecCertificateCopyData(leaf) as Data).hex
            if actual == pin || (pair && pin == nil && !namesOnly && !statusOnly) {
                verified(.accepted(actual))
                done(true)
            } else {
                if let pin, let change = PCFingerprintChange(saved: pin, received: actual) {
                    verified(.mismatch(change))
                } else {
                    verified(.unavailable)
                }
                done(false)
            }
        }, queue)
        let parameters = preference.parameters(host: host, tls: tls)
        if #available(iOS 16, macCatalyst 16, *), let connected {
            // Older systems lack the framer option API. PCHelloCheck also records
            // this diagnostic milestone at certificate verification on that path.
            // Neither the TLS options nor certificate policy depend on the marker.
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
    private var receiveFailure: NWError?
    var readError: NWError? { lock.withLock { receiveFailure } }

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

    private func error(reading cause: NWError? = nil) -> TransferError {
        lock.lock()
        defer { lock.unlock() }
        if let cause { receiveFailure = cause }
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

    func read(_ count: Int, timeout: Int? = 30) async throws -> Data {
        try Task.checkCancellation()
        guard (1...65536).contains(count) else { throw TransferError.size }
        if let timeout { timer.schedule(deadline: .now() + .seconds(timeout)) }
        defer { timer.schedule(deadline: .distantFuture) }
        return try await withCheckedThrowingContinuation { continuation in
            link.receive(minimumIncompleteLength: count, maximumLength: count) { [self] data, _, _, error in
                guard let data, data.count == count, error == nil else {
                    return continuation.resume(throwing: self.error(reading: error))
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
