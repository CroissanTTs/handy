import CryptoKit
import Foundation
import Network

/// Lifetime of an existing authorized operation. Closing it interrupts the
/// optional name socket, never the display, file or controller connection.
final class DeviceNameLease: @unchecked Sendable {
    private let lock = NSLock()
    private var closed = false
    private var link: NWConnection?
    private var expires: DispatchTime?

    var valid: Bool { lock.withLock { !closed && .now() < (expires ?? .distantFuture) } }

    func limit(to deadline: DispatchTime) {
        lock.withLock {
            // No keep-alive, additional file request or delayed callback can extend this authorization.
            expires = min(expires ?? .distantFuture, deadline)
        }
    }

    func attach(_ connection: NWConnection) throws {
        try lock.withLock {
            guard !closed, link == nil, .now() < (expires ?? .distantFuture) else {
                throw CancellationError()
            }
            link = connection
        }
    }

    func detach() { lock.withLock { link = nil } }

    @discardableResult
    func close() -> Bool {
        let result: (Bool, NWConnection?) = lock.withLock {
            guard !closed else { return (false, nil) }
            closed = true
            return (true, link)
        }
        result.1?.cancel()
        return result.0
    }
}

final class DeviceNameClient: @unchecked Sendable {
    weak var book: PCDeviceNames?
    let id = UUID()
    let lease = DeviceNameLease()
    let host, pin: String
    let port: UInt16
    let identity: Curve25519.Signing.PrivateKey
    let preference: PCPathPreference
    let fileOnly: Bool
    var key: String { "host:" + pin }
    private let lock = NSLock()
    private var started = false

    init(book: PCDeviceNames, host: String, port: UInt16, pin: String, identity: Curve25519.Signing.PrivateKey,
         preference: PCPathPreference, fileOnly: Bool = false) {
        self.book = book
        self.host = host
        self.port = port
        self.pin = pin
        self.identity = identity
        self.preference = preference
        self.fileOnly = fileOnly
    }

    /// Called after the first accepted frame's ACK write, first controller
    /// state, or first positive grant on a file page. Never after pairing.
    func ready() {
        guard let book, lock.withLock({ if started { return false }; started = true; return true }) else { return }
        if fileOnly { lease.limit(to: .now() + 15) }
        Task(priority: .utility) { await book.activate(self) }
    }

    func close() {
        guard lease.close(), let book else { return }
        Task { [id] in await book.deactivate(id) }
    }
}
