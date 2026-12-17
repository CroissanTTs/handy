import CryptoKit
import Foundation

public struct PCDeviceProfile: Equatable, Sendable {
    public let name, alias: String?
    public let pending, denied, share, mutual: Bool
    public var title: String? { name ?? alias }
    public static let empty = PCDeviceProfile(name: nil, alias: nil, pending: false, denied: false,
                                              share: false, mutual: false)
}

public struct PCSharedDevice: Identifiable, Equatable, Sendable {
    public let id, ip: String
    public let name, alias: String?
    public let kind: PCDeviceKind?
    public let host: Bool
    public var title: String { alias ?? name ?? kind?.title ?? "未知设备" }

    public func matches(_ query: String) -> Bool {
        query.isEmpty || title.localizedCaseInsensitiveContains(query)
            || name?.localizedCaseInsensitiveContains(query) == true || ip.contains(query)
            || kind?.title.localizedCaseInsensitiveContains(query) == true
    }
    let via: String
}

/// A local address book, never a credential or a source of access rights.
/// Direct keys are host:<pinned certificate digest> or pc:<granted public key>.
/// Trusted identities and their current control grants come from the caller.
struct DeviceNameLedger: Codable {
    typealias Name = DeviceNameV1
    typealias Key = Curve25519.Signing.PrivateKey
    typealias Grants = [String: Bool]
    static let local = "local"
    private static let invalid = OfficeWire.Failure.invalidIdentity

    private struct Entry: Codable {
        var node, alias: String?
        var edit: Name.Edit?
        var draft: String?
        var edited: Int64 = 0
        var pending = false, denied = false, share = false, mutual = false
        var last: Route?
    }

    private struct Route: Codable {
        let via, node, ip, kind: String
        let host: Bool
        let seen: Int64
        let hops: Int
        var edit: Name.Edit?

        func age(at now: Int64) -> Int? {
            guard seen > 0, seen <= now, now - seen < Int64(Name.lifetime) * 1000 else { return nil }
            let age = Int((now - seen + 999) / 1000)
            return age < Name.lifetime ? age : nil
        }

        static func preferred(_ a: Self, _ b: Self) -> Bool {
            if a.seen != b.seen { return a.seen > b.seen }
            return (a.hops, a.node, a.via) < (b.hops, b.node, b.via)
        }
    }

    private var entries: [String: Entry] = [:]
    private var cards: [Route] = []
    private var aliases: [String: String] = [:]
    private(set) var addresses: [String: String] = [:]
    var own: Name.Edit? { entries[Self.local]?.edit }
    var keys: Set<String> { Set(entries.keys).subtracting([Self.local]) }
    func node(_ key: String) -> String? { entries[key]?.node }

    mutating func remember(_ address: String, as key: String) {
        if let old = addresses[address], old != key { forgetAddress(address) }
        addresses[address] = key
    }

    mutating func forgetAddress(_ address: String) {
        if let old = addresses.removeValue(forKey: address), !addresses.values.contains(old) { forget(old) }
    }

    mutating func forget(_ key: String) {
        let old = entries.removeValue(forKey: key)
        addresses = addresses.filter { $0.value != key }
        cards.removeAll { $0.via == key || $0.node == old?.node }
        if let node = old?.node { aliases[node] = nil }
    }

    func profile(_ key: String) -> PCDeviceProfile {
        let e = entries[key] ?? Entry()
        return PCDeviceProfile(name: e.edit?.name ?? e.draft, alias: e.alias, pending: e.pending,
                               denied: e.denied, share: e.share, mutual: e.mutual)
    }

    private func related(_ key: String) -> [String] {
        guard key != Self.local, let target = node(key) else { return [key] }
        return entries.compactMap { $0.value.node == target ? $0.key : nil }
    }

    /// A proposal made before the peer upgraded is signed with its *original*
    /// timestamp on first authenticated contact. Never sign a discovered alias.
    mutating func bind(_ key: String, node: String, signer: Key) throws {
        guard key != Self.local, signer.publicKey.rawRepresentation.hex != node,
              entries[key]?.node == nil || entries[key]?.node == node else { throw Self.invalid }
        var e = entries[key] ?? Entry()
        e.node = node
        if let draft = e.draft {
            e.edit = try Name.Edit.sign(draft, for: node, at: e.edited, using: signer)
            e.draft = nil
        }
        entries[key] = e
        aliases[node] = nil
        let keys = related(key)
        guard let newest = keys.compactMap({ entries[$0]?.edit }).max(by: { $1.newer(than: $0) }) else { return }
        let pending = keys.contains { entries[$0]?.edit == newest && entries[$0]?.pending == true }
        for id in keys where newest.newer(than: entries[id]?.edit) {
            put(newest, at: id, pending: pending)
        }
    }

    private mutating func put(_ value: Name.Edit?, at key: String, pending: Bool = false, denied: Bool = false) {
        var e = entries[key] ?? Entry()
        e.edit = value
        e.edited = value?.at ?? 0
        e.draft = nil
        e.pending = pending
        e.denied = denied
        entries[key] = e
    }

    mutating func rename(_ key: String, to raw: String, now: Int64, signer: Key) throws {
        let name = try Name.normalize(raw)
        guard profile(key).name != name else { return }
        let group = related(key)
        let prior = group.compactMap { entries[$0]?.edited }.max() ?? 0
        guard now > 0, prior < .max else { throw Self.invalid }
        let at = max(now, prior + 1)
        guard at - now <= 300_000 else { throw Self.invalid }
        if let node = key == Self.local ? signer.publicKey.rawRepresentation.hex : node(key) {
            let value = try Name.Edit.sign(name, for: node, at: at, using: signer)
            for id in group { put(value, at: id, pending: id != Self.local) }
        } else {
            put(nil, at: key, pending: true)
            entries[key]?.edited = at
            entries[key]?.draft = name
        }
    }

    mutating func setAlias(_ key: String, _ value: String) throws {
        entries[key, default: Entry()].alias = value.isEmpty ? nil : try Name.normalize(value)
    }

    mutating func setShare(_ key: String, enabled: Bool) {
        entries[key, default: Entry()].share = enabled
        if !enabled {
            entries[key]?.mutual = false
            entries[key]?.last = nil
            cards.removeAll { $0.via == key }
        }
    }

    mutating func acceptLocal(_ edit: Name.Edit?, selfNode: String, trusted: Grants,
                              allowRename: Bool, now: Int64) throws {
        let chosen = try Name.accept(edit, over: own, localNode: selfNode, now: now,
                                     sessionAllowsRename: allowRename) { author in
            entries.contains { $0.value.node == author && trusted[$0.key] == true }
        }
        if chosen != own { put(chosen, at: Self.local) }
    }

    /// Only the directly authenticated target can reject a still-current draft.
    /// A reply to an earlier request cannot remove a newer local edit.
    mutating func reconcile(_ key: String, actual: Name.Edit?, offered: Name.Edit?) {
        for id in related(key) {
            if let offered, let current = entries[id], current.pending, current.edit == offered {
                put(actual, at: id, denied: offered.newer(than: actual))
            } else if let actual, actual.newer(than: entries[id]?.edit) {
                put(actual, at: id)
            }
        }
    }

    func offer(_ key: String, trusted: Grants, now: Int64) -> Name.Edit? {
        guard trusted[key] != nil, let target = node(key) else { return nil }
        let direct = entries[key]?.edit
        if let forwarded = routes(trusted: trusted, now: now)[target]?.edit, forwarded.newer(than: direct) {
            return forwarded
        }
        return direct
    }

    mutating func record(_ key: String, ip: String, kind: String, host: Bool, shared: Bool,
                         cards incoming: [Name.Card], now: Int64) {
        guard var e = entries[key], let node = e.node else { return }
        e.mutual = shared && e.share
        e.last = e.mutual && Name.localIPv4(ip)
            ? Route(via: key, node: node, ip: ip, kind: kind, host: host, seen: now, hops: 0, edit: nil) : nil
        entries[key] = e
        cards.removeAll { $0.via == key || $0.age(at: now) == nil }
        if e.mutual {
            for card in incoming {
                let kind = PCDeviceKind(rawValue: card.kind)?.rawValue ?? "unknown"
                cards.append(Route(via: key, node: card.node, ip: card.ip, kind: kind, host: card.host,
                                   seen: now - Int64(card.age) * 1000, hops: card.hops + 1, edit: card.edit))
            }
            cards.sort(by: Route.preferred)
            if cards.count > 256 { cards.removeLast(cards.count - 256) }
        }
        let retained = Set(cards.map(\.node))
        aliases = aliases.filter { retained.contains($0.key) }
    }

    private func routes(trusted: Grants, now: Int64) -> [String: Route] {
        var found: [String: Route] = [:]
        for card in cards where trusted[card.via] != nil && entries[card.via]?.mutual == true &&
            card.age(at: now) != nil && Name.localIPv4(card.ip) {
            if found[card.node] == nil { found[card.node] = card }
            if let edit = card.edit, edit.newer(than: found[card.node]?.edit) { found[card.node]?.edit = edit }
        }
        return found
    }

    func hints(trusted: Grants, now: Int64) -> [PCSharedDevice] {
        let known = Set(entries.values.compactMap(\.node))
        return routes(trusted: trusted, now: now).values.sorted(by: Route.preferred).compactMap { card in
            guard !known.contains(card.node), addresses[card.ip] == nil else { return nil }
            return PCSharedDevice(id: card.node, ip: card.ip, name: card.edit?.name, alias: aliases[card.node],
                                  kind: PCDeviceKind(rawValue: card.kind), host: card.host, via: card.via)
        }
    }

    mutating func setAlias(_ row: PCSharedDevice, _ value: String, trusted: Grants, now: Int64) throws {
        guard hints(trusted: trusted, now: now).contains(row) else { throw Self.invalid }
        aliases[row.id] = value.isEmpty ? nil : try Name.normalize(value)
    }

    func use(_ row: PCSharedDevice, trusted: Grants, now: Int64) throws -> String {
        guard row.host, hints(trusted: trusted, now: now).contains(row) else { throw Self.invalid }
        return row.ip
    }

    func outgoing(excluding: Set<String>, trusted: Grants, now: Int64) -> [Name.Card] {
        var indirect = routes(trusted: trusted, now: now)
        var direct: [Route] = []
        for (key, entry) in entries {
            if let node = entry.node { indirect[node] = nil }
            guard trusted[key] != nil, entry.share, entry.mutual, var last = entry.last,
                  last.node == entry.node, Name.localIPv4(last.ip) else { continue }
            last.edit = entry.edit
            direct.append(last)
        }
        var output: [Name.Card] = []
        var seen = excluding
        for route in direct.sorted(by: Route.preferred) + indirect.values.sorted(by: Route.preferred) {
            guard route.hops <= 2, let age = route.age(at: now), seen.insert(route.node).inserted else { continue }
            output.append(Name.Card(node: route.node, ip: route.ip, kind: route.kind, host: route.host,
                                    age: age, hops: route.hops, edit: route.edit))
            if output.count == 16 { break }
        }
        return output
    }
}
