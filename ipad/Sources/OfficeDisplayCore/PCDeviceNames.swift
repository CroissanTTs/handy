import CryptoKit
import Foundation

/// Shares one directory across windows. The storage callbacks must be local.
/// A list refresh uses only cached display data. No credentials, DNS or sockets.
public actor PCDeviceNames {
    public enum Target: Sendable, Equatable {
        case local, host(String), visitor(String)
    }
    public struct Snapshot: Equatable, Sendable {
        public let local: PCDeviceProfile
        public let hosts, visitors: [String: PCDeviceProfile]
        public let discovered: [PCSharedDevice]
        public let secondary: Set<String>
    }

    public static let changed = Notification.Name("Handy.DeviceNamesChanged")
    typealias Ledger = DeviceNameLedger
    private let load: @Sendable () throws -> Data?
    private let save: @Sendable (Data) throws -> Void
    let signer: @Sendable () throws -> Curve25519.Signing.PrivateKey
    let pin: @Sendable (String) throws -> String?
    let identity: @Sendable () throws -> Data?
    let kind: PCDeviceKind
    private var current: Ledger?
    private nonisolated let admissions = VisitorAdmissions()
    var connections = [UUID: DeviceNameClient]()
    var exchanging = Set<String>()
    var waiting = [String: DeviceNameClient]()

    public init(kind: PCDeviceKind, load: @escaping @Sendable () throws -> Data?,
                save: @escaping @Sendable (Data) throws -> Void,
                signingKey: @escaping @Sendable () throws -> Curve25519.Signing.PrivateKey,
                pin: @escaping @Sendable (String) throws -> String?,
                identity: @escaping @Sendable () throws -> Data?) {
        self.kind = kind
        self.load = load
        self.save = save
        self.signer = signingKey
        self.pin = pin
        self.identity = identity
    }

    public static func acceptsName(_ value: String) -> Bool {
        (try? DeviceNameV1.normalize(value)) != nil
    }

    static var now: Int64 { Int64(Date().timeIntervalSince1970 * 1000) }

    func read() throws -> Ledger {
        if let current { return current }
        var db = Ledger()
        if let data = try load() {
            guard data.count <= 1_048_576 else { throw OfficeWire.Failure.invalidLength }
            db = try PropertyListDecoder().decode(Ledger.self, from: data)
            // The Mac grants incoming access for one listener lifetime only.
            for id in db.keys where id.hasPrefix("pc:") { db.forget(id) }
        }
        current = db
        return db
    }

    func commit(_ db: Ledger) throws {
        let data = try PropertyListEncoder().encode(db)
        guard data.count <= 1_048_576 else { throw OfficeWire.Failure.invalidLength }
        try save(data)
        current = db
        NotificationCenter.default.post(name: Self.changed, object: self)
    }

    /// Only used on explicit edits/selections or within an authorized exchange.
    /// Never confer authority from an IP, a contact card or a cached display label.
    enum GrantScope {
        case sharing, author(String?)
    }

    var visitors: Ledger.Grants { admissions.active }

    /// Only look up another host when forwarding its shared information or
    /// validating its signature. The direct connection rechecks its own binding.
    func grants(_ db: Ledger, for scope: GrantScope = .sharing,
                excluding direct: String? = nil) -> Ledger.Grants {
        var values = visitors
        for (address, key) in db.addresses where key != direct && values[key] == nil {
            switch scope {
            case .sharing:
                guard db.profile(key).mutual else { continue }
            case .author(let id):
                guard let id, db.node(key) == id else { continue }
            }
            if let digest = try? pin(address), PCDeviceArtwork.Identity.host(digest).key == key {
                values[key] = true
            }
        }
        return values
    }

    public func snapshot() throws -> Snapshot {
        let db = try read()
        let active = admissions.active
        let hosts = db.addresses.mapValues { db.profile($0) }
        var visitors = [String: PCDeviceProfile]()
        for id in active.keys { visitors[String(id.dropFirst(3))] = db.profile(id) }
        var cached = active
        for key in db.addresses.values { cached[key] = true }
        return Snapshot(local: db.profile(Ledger.local), hosts: hosts, visitors: visitors,
                        discovered: db.hints(trusted: cached, now: Self.now), secondary: admissions.secondary)
    }

    /// An editor sends only fields it actually changed. Removing a local alias
    /// is represented by the empty string. No device name ever updates a pin.
    public func update(_ target: Target, name: String? = nil, alias: String? = nil,
                       share: Bool? = nil, expected: PCDeviceProfile? = nil) throws {
        var db = try read()
        let key: String
        switch target {
        case .local:
            guard alias == nil, share == nil else { throw OfficeWire.Failure.invalidIdentity }
            key = Ledger.local
        case .host(let address):
            guard let value = try pin(address), let id = PCDeviceArtwork.Identity.host(value).key,
                  db.addresses[address] == nil || db.addresses[address] == id else {
                throw OfficeWire.Failure.invalidIdentity
            }
            key = id
            db.remember(address, as: id)
        case .visitor(let raw):
            guard let id = PCDeviceArtwork.Identity.controller(raw).key,
                  admissions.active[id] != nil else { throw OfficeWire.Failure.invalidIdentity }
            key = id
        }
        let before = db.profile(key)
        guard expected == nil || before == expected else { throw OfficeWire.Failure.invalidIdentity }
        if let name { try db.rename(key, to: name, now: Self.now, signer: signer()) }
        if let alias { try db.setAlias(key, alias) }
        if let share { db.setShare(key, enabled: share) }
        try commit(db)
        // No background poll. Only a new official edit can trigger another
        // exchange and then only with an already active, approved connection.
        if before.name != db.profile(key).name { edited(key) }
    }

    public func setAlias(_ row: PCSharedDevice, to value: String) throws {
        var db = try read()
        try db.setAlias(row, value, trusted: grants(db), now: Self.now)
        try commit(db)
    }

    /// Returns only a suggested address. The user must separately initiate and
    /// approve a first pairing. An old or already pinned address is not usable.
    public func suggestedAddress(_ row: PCSharedDevice, savingAlias alias: String? = nil) throws -> String {
        var db = try read()
        guard try pin(row.ip) == nil else { throw OfficeWire.Failure.invalidIdentity }
        let permissions = grants(db), now = Self.now
        let ip = try db.use(row, trusted: permissions, now: now)
        if let alias {
            try db.setAlias(row, alias, trusted: permissions, now: now)
            try commit(db)
        }
        return ip
    }

    public func forgot(_ address: String) throws {
        var db = try read()
        guard db.addresses[address] != nil else { return }
        db.forgetAddress(address)
        try commit(db)
    }

    nonisolated func admit(_ raw: String, control: Bool, secondary: Bool = false) throws -> VisitorAdmissions.Grant {
        let grant = try admissions.admit(raw, control: control, secondary: secondary)
        NotificationCenter.default.post(name: Self.changed, object: self)
        return grant
    }

    nonisolated func revoke(_ grant: VisitorAdmissions.Grant) {
        admissions.revoke(grant)
        Task { try? await self.purge(grant.key) }
    }

    private func purge(_ key: String) throws {
        guard admissions.active[key] == nil else { return }
        var db = try read()
        db.forget(key)
        try commit(db)
    }
}

/// Revocation must be visible synchronously even when a previous exchange is
/// awaiting a read. Incoming grants never become permanent pairings.
final class VisitorAdmissions: @unchecked Sendable {
    struct Grant: Sendable {
        let id = UUID()
        let key: String
        let control, secondary: Bool
        let lease: DeviceNameLease
    }
    private let lock = NSLock()
    private var grants: [UUID: Grant] = [:]

    func admit(_ raw: String, control: Bool, secondary: Bool = false) throws -> Grant {
        guard let key = PCDeviceArtwork.Identity.controller(raw).key else { throw OfficeWire.Failure.invalidIdentity }
        let grant = Grant(key: key, control: control, secondary: secondary, lease: DeviceNameLease())
        lock.withLock { grants[grant.id] = grant }
        return grant
    }

    func revoke(_ grant: Grant) {
        grant.lease.close()
        _ = lock.withLock { grants.removeValue(forKey: grant.id) }
    }

    var secondary: Set<String> {
        lock.withLock { Set(grants.values.filter(\.secondary).map { String($0.key.dropFirst(3)) }) }
    }

    var active: DeviceNameLedger.Grants {
        lock.withLock {
            Dictionary(grants.values.map { ($0.key, $0.control) }, uniquingKeysWith: { $0 && $1 })
        }
    }
}
