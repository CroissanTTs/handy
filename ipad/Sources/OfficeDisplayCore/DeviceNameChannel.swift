import CryptoKit
import Foundation
import Network

extension PCDeviceNames {
    func activate(_ client: DeviceNameClient) async {
        guard client.lease.valid else { return }
        if !client.fileOnly { connections[client.id] = client }
        await enqueue(client)
    }

    func deactivate(_ id: UUID) {
        connections[id] = nil
        waiting = waiting.filter { $0.value.id != id }
    }

    func edited(_ key: String) {
        var used = Set<String>()
        for client in connections.values where client.lease.valid &&
            (key == Ledger.local || client.key == key) && used.insert(client.key).inserted {
            Task(priority: .utility) { await self.enqueue(client) }
        }
    }

    /// Serialize one pair without making other windows or media wait for I/O.
    /// More edits during a transfer need only one follow-up with the latest data.
    private func enqueue(_ first: DeviceNameClient) async {
        let key = first.key
        guard first.lease.valid else { return }
        guard exchanging.insert(key).inserted else {
            waiting[key] = first
            return
        }
        defer { exchanging.remove(key) }
        var next: DeviceNameClient? = first
        while let client = next {
            do { try await synchronize(client) }
            catch { /* Unsupported, expired or rejected. Keep the local edit and primary session. */ }
            next = waiting.removeValue(forKey: key)
        }
    }

    private func synchronize(_ client: DeviceNameClient) async throws {
        func authorized() throws {
            try Task.checkCancellation()
            guard client.lease.valid, try pin(client.host) == client.pin,
                  try identity() == client.identity.rawRepresentation else { throw TransferError.permission }
        }
        func permissions(_ db: Ledger, for scope: GrantScope) throws -> Ledger.Grants {
            var trusted = grants(db, for: scope, excluding: client.key)
            try authorized()
            trusted[client.key] = true
            return trusted
        }
        try authorized()
        guard let port = NWEndpoint.Port(rawValue: client.port),
              PCDeviceArtwork.Identity.host(client.pin).key != nil,
              PCDestination.validated(client.host) == client.host else { throw TransferError.identity }
        let queue = DispatchQueue(label: "handy.device-names", qos: .utility)
        let trust = PCLeafCheck()
        let link = PCTransport.client(host: client.host, port: port, pin: client.pin, namesOnly: true,
                                      preference: client.preference, queue: queue) { trust.verify($0) }
        let stream = PCStream(link)
        try client.lease.attach(link)
        defer { client.lease.detach(); link.cancel() }
        link.start(queue: queue)
        let greeting = try await stream.json(timeout: 4)
        guard trust.verified, PCTransport.selected(link) == DeviceNameV1.alpn else { throw TransferError.permission }
        let nonce = try DeviceNameWire.greeting(greeting, pin: client.pin)
        try authorized()
        let proof = try PCProof(identity: client.identity, host: client.pin, nonce: nonce,
                                channel: .deviceName, name: "Handy Apple")
        let signing = try signer()
        guard signing.publicKey.rawRepresentation != client.identity.publicKey.rawRepresentation else {
            throw OfficeWire.Failure.invalidIdentity
        }
        try await stream.send(OfficeWire.jsonPacket(proof), timeout: 4)
        try authorized()
        var db = try read()
        db.remember(client.host, as: client.key)
        var exchange = try DeviceNameExchange(key: client.key, ip: client.host, pin: client.pin, nonce: nonce,
                                              kind: kind, server: false, signer: signing, db: db, trusted: [client.key: true])
        try await stream.send(OfficeWire.jsonPacket(exchange.hello()), timeout: 4)
        let hello = try DeviceNameWire.hello(await stream.json(timeout: 4))
        try authorized()
        // Always re-read after an await. Another window can edit or unpair during the round trip.
        db = try read()
        db.remember(client.host, as: client.key)
        try exchange.accept(hello, db: &db, trusted: [client.key: true])
        try commit(db)
        let outbound = try permissions(db, for: .sharing)
        try await stream.send(exchange.sync(db: db, trusted: outbound, now: Self.now), timeout: 4)
        let reply = try DeviceNameWire.packet(await stream.json(timeout: 4))
        try authorized()
        db = try read()
        let incoming = try permissions(db, for: .author(reply.peer?.by))
        try exchange.receive(reply, db: &db, trusted: incoming, now: Self.now)
        try commit(db)
        try authorized()
        try await stream.send(exchange.confirmation(db: db, trusted: [client.key: true]), timeout: 4)
        try DeviceNameWire.done(await stream.json(timeout: 4))
        try authorized()
    }

    #if os(macOS)
    func respond(_ stream: PCStream, pin: String, nonce: String, ip: String,
                 grant: VisitorAdmissions.Grant, session: DeviceNameLease) async throws {
        func authorized() throws {
            try Task.checkCancellation()
            guard grant.lease.valid, session.valid else { throw TransferError.permission }
        }
        try authorized()
        try grant.lease.attach(stream.link)
        defer { grant.lease.detach() }
        try session.attach(stream.link)
        defer { session.detach() }
        let hello = try DeviceNameWire.hello(await stream.json(timeout: 4))
        try authorized()
        var db = try read()
        var exchange = try DeviceNameExchange(key: grant.key, ip: ip, pin: pin, nonce: nonce, kind: kind,
                                              server: true, signer: signer(), db: db, trusted: visitors)
        try exchange.accept(hello, db: &db, trusted: visitors)
        try authorized()
        try commit(db)
        try await stream.send(OfficeWire.jsonPacket(exchange.hello()), timeout: 4)
        let packet = try DeviceNameWire.packet(await stream.json(timeout: 4))
        try authorized()
        db = try read()
        let incoming = grants(db, for: .author(packet.peer?.by))
        try exchange.receive(packet, db: &db, trusted: incoming, now: Self.now)
        try authorized()
        try commit(db)
        try await stream.send(exchange.sync(db: db, trusted: grants(db), now: Self.now), timeout: 4)
        let actual = try DeviceNameWire.confirmation(await stream.json(timeout: 4))
        try authorized()
        db = try read()
        try exchange.confirm(actual, db: &db, trusted: visitors, now: Self.now)
        try authorized()
        try commit(db)
        try await stream.send(OfficeWire.jsonPacket(["type": "name_done"]), timeout: 4)
    }
    #endif
}
