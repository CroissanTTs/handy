import CryptoKit
import Foundation

/// One authenticated subchannel. The network driver enforces message order.
/// The directory supplies fresh grants to every state transition.
struct DeviceNameExchange {
    typealias Name = DeviceNameV1
    typealias Ledger = DeviceNameLedger
    typealias Grants = Ledger.Grants
    private static let invalid = OfficeWire.Failure.invalidIdentity

    let key: String
    private let pin, nonce, ip, node: String
    private let signer: Ledger.Key
    private let kind: PCDeviceKind
    private let server, offered: Bool
    private var peer: Name.Hello?
    private var shared = false
    private var proposed: Name.Edit?

    init(key: String, ip: String, pin: String, nonce: String, kind: PCDeviceKind, server: Bool,
         signer: Ledger.Key, db: Ledger, trusted: Grants) throws {
        let node = signer.publicKey.rawRepresentation.hex
        guard trusted[key] != nil,
              server ? key.hasPrefix("pc:") : key == "host:" + pin,
              db.own == nil || db.own?.node == node else { throw Self.invalid }
        self.key = key
        self.pin = pin
        self.nonce = nonce
        self.ip = ip
        self.kind = kind
        self.server = server
        self.signer = signer
        self.node = node
        self.offered = db.profile(key).share
    }

    func hello() throws -> Name.Hello {
        guard !server || peer != nil else { throw Self.invalid }
        let proof = try signer.signature(for: Name.challenge(host: pin, nonce: nonce, server: server)).hex
        return Name.Hello(type: "name_hello", node: node, proof: proof, kind: kind.rawValue,
                          host: server || kind.platform == "macos", share: server ? shared : offered)
    }

    mutating func accept(_ incoming: Name.Hello, db: inout Ledger, trusted: Grants) throws {
        guard trusted[key] != nil, peer == nil, key != "pc:" + incoming.node else { throw Self.invalid }
        try incoming.check(pin: pin, nonce: nonce, server: !server, localNode: node, boundNode: db.node(key),
                           offered: offered)
        if offered && incoming.share && !db.profile(key).share { throw Self.invalid }
        try db.bind(key, node: incoming.node, signer: signer)
        shared = offered && incoming.share
        peer = incoming
    }

    private func check(_ db: Ledger, _ trusted: Grants) throws -> Name.Hello {
        guard let peer, db.node(key) == peer.node, trusted[key] != nil,
              !shared || db.profile(key).share else { throw Self.invalid }
        return peer
    }

    mutating func sync(db: Ledger, trusted: Grants, now: Int64) throws -> Data {
        let remote = try check(db, trusted)
        proposed = db.offer(key, trusted: trusted, now: now)
        let cards = shared ? db.outgoing(excluding: [node, remote.node], trusted: trusted, now: now) : []
        let packet = Name.Packet(own: db.own, peer: proposed, peers: cards)
        try packet.check(sender: node, receiver: remote.node, shared: shared, now: now)
        return try DeviceNameWire.sync(packet)
    }

    func receive(_ packet: Name.Packet, db: inout Ledger, trusted: Grants, now: Int64) throws {
        let remote = try check(db, trusted)
        try packet.check(sender: remote.node, receiver: node, shared: shared, now: now)
        try db.acceptLocal(packet.peer, selfNode: node, trusted: trusted, allowRename: trusted[key] == true, now: now)
        db.reconcile(key, actual: packet.own, offered: server ? nil : proposed)
        let known = PCDeviceKind(rawValue: remote.kind)?.rawValue ?? "unknown"
        db.record(key, ip: ip, kind: known, host: remote.host, shared: shared, cards: packet.peers, now: now)
    }

    func confirmation(db: Ledger, trusted: Grants) throws -> Data {
        guard !server else { throw Self.invalid }
        _ = try check(db, trusted)
        return try DeviceNameWire.confirm(db.own)
    }

    func confirm(_ actual: Name.Edit?, db: inout Ledger, trusted: Grants, now: Int64) throws {
        guard server else { throw Self.invalid }
        let remote = try check(db, trusted)
        try actual?.check(target: remote.node, now: now)
        db.reconcile(key, actual: actual, offered: proposed)
    }
}
