import CryptoKit
import Foundation
import XCTest
@testable import OfficeDisplayCore

final class DeviceNameExchangeTests: XCTestCase {
    private typealias Name = DeviceNameV1
    private typealias Ledger = DeviceNameLedger
    private typealias Link = DeviceNameExchange
    private typealias Wire = DeviceNameWire
    private let pin = String(repeating: "2", count: 64)
    private let pc = "pc:" + String(repeating: "3", count: 64)
    private let nonce = String(repeating: "Z", count: 43)
    private let at: Int64 = 1_750_000_000_000

    private func exchange(control: Bool, localShare: Bool, remoteShare: Bool) throws {
        let a = Curve25519.Signing.PrivateKey(), b = Curve25519.Signing.PrivateKey()
        var client = Ledger(), server = Ledger()
        let host = "host:" + pin
        let ca = [host: true], sa = [pc: control]
        try client.rename(host, to: "工作室", now: at, signer: a)
        try client.setAlias(host, "只在这里")
        try server.rename(Ledger.local, to: "书房", now: at - 2000, signer: b)
        client.setShare(host, enabled: localShare)
        server.setShare(pc, enabled: remoteShare)
        var c = try Link(key: host, ip: "10.0.0.1", pin: pin, nonce: nonce, kind: .ipad, server: false,
                         signer: a, db: client, trusted: ca)
        var s = try Link(key: pc, ip: "10.0.0.2", pin: pin, nonce: nonce, kind: .mac, server: true,
                         signer: b, db: server, trusted: sa)
        XCTAssertThrowsError(try s.hello())
        XCTAssertThrowsError(try c.sync(db: client, trusted: ca, now: at))
        let offer = try c.hello()
        XCTAssertFalse(offer.host)
        try s.accept(offer, db: &server, trusted: sa)
        let reply = try s.hello()
        XCTAssertTrue(reply.host)
        XCTAssertEqual(reply.share, localShare && remoteShare)
        try c.accept(reply, db: &client, trusted: ca)
        XCTAssertThrowsError(try c.accept(reply, db: &client, trusted: ca))
        let request = try c.sync(db: client, trusted: ca, now: at + 100)
        XCTAssertFalse(String(decoding: request, as: UTF8.self).contains("只在这里"))
        let packet = try Wire.packet(request.dropFirst(5))
        XCTAssertEqual(packet.peer?.at, at)
        XCTAssertThrowsError(try s.receive(packet, db: &server, trusted: [:], now: at + 200))
        try s.receive(packet, db: &server, trusted: sa, now: at + 200)
        let response = try s.sync(db: server, trusted: sa, now: at + 220)
        try c.receive(Wire.packet(response.dropFirst(5)), db: &client, trusted: ca, now: at + 250)
        let actual = try Wire.confirmation(c.confirmation(db: client, trusted: ca).dropFirst(5))
        try s.confirm(actual, db: &server, trusted: sa, now: at + 300)
        XCTAssertEqual(server.own?.name, control ? "工作室" : "书房")
        XCTAssertEqual(client.profile(host).name, server.own?.name)
        XCTAssertEqual(client.profile(host).denied, !control)
        XCTAssertEqual(client.profile(host).alias, "只在这里")
        XCTAssertEqual(client.profile(host).mutual, localShare && remoteShare)
        XCTAssertEqual(server.profile(pc).mutual, localShare && remoteShare)
        if localShare && remoteShare {
            client.setShare(host, enabled: false)
            XCTAssertThrowsError(try c.confirmation(db: client, trusted: ca))
        }
        server.forget(pc)
        XCTAssertThrowsError(try s.confirm(actual, db: &server, trusted: sa, now: at + 301))
    }

    func testBothDirectionsRequireAnActiveGrantAndTwoOptIns() throws {
        for local in [false, true] {
            for remote in [false, true] {
                try exchange(control: true, localShare: local, remoteShare: remote)
                try exchange(control: false, localShare: local, remoteShare: remote)
            }
        }
    }


    /// AB and CD are isolated. AC may carry a discovery hint. It must never
    /// extend A's own authorization to B, or proactively connect B and D.
    func testFourDevicesDiscoverOnlyOnTheirNextAuthorizedConnection() throws {
        final class Device {
            let key = Curve25519.Signing.PrivateKey()
            let pc = "pc:" + Curve25519.Signing.PrivateKey().publicKey.rawRepresentation.hex
            let pin = Curve25519.Signing.PrivateKey().publicKey.rawRepresentation.hex
            var host: String { "host:" + pin }
            var node: String { key.publicKey.rawRepresentation.hex }
            let address: String
            var db = DeviceNameLedger()
            var grants = DeviceNameLedger.Grants()
            init(_ number: Int, _ now: Int64) throws {
                address = "10.0.0.\(number)"
                try db.rename("local", to: "设备 \(number)", now: now, signer: key)
            }
        }
        let a = try Device(1, at), b = try Device(2, at), c = try Device(3, at), d = try Device(4, at)
        var now = at
        func connect(_ first: Device, _ second: Device, shared: Bool = true) throws {
            let host = second.host, pc = first.pc
            let challenge = SymmetricKey(size: .bits256).withUnsafeBytes { Data($0) }
                .base64EncodedString().replacingOccurrences(of: "+", with: "-")
                .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
            first.grants[host] = true
            second.grants[pc] = true
            first.db.setShare(host, enabled: shared)
            second.db.setShare(pc, enabled: true)
            now += 2_000
            var client = try Link(key: host, ip: second.address, pin: second.pin, nonce: challenge, kind: .mac,
                                  server: false, signer: first.key, db: first.db, trusted: first.grants)
            var server = try Link(key: pc, ip: first.address, pin: second.pin, nonce: challenge, kind: .mac,
                                  server: true, signer: second.key, db: second.db, trusted: second.grants)
            try server.accept(client.hello(), db: &second.db, trusted: second.grants)
            try client.accept(server.hello(), db: &first.db, trusted: first.grants)
            let offer = try client.sync(db: first.db, trusted: first.grants, now: now)
            try server.receive(Wire.packet(offer.dropFirst(5)), db: &second.db, trusted: second.grants, now: now)
            let reply = try server.sync(db: second.db, trusted: second.grants, now: now)
            try client.receive(Wire.packet(reply.dropFirst(5)), db: &first.db, trusted: first.grants, now: now)
            let last = try client.confirmation(db: first.db, trusted: first.grants)
            try server.confirm(Wire.confirmation(last.dropFirst(5)), db: &second.db, trusted: second.grants, now: now)
        }
        func listed(_ value: Device) -> [PCSharedDevice] { value.db.hints(trusted: value.grants, now: now) }
        try connect(a, b)
        try connect(c, d)
        XCTAssertTrue(listed(a).isEmpty && listed(c).isEmpty)
        try connect(a, c)
        XCTAssertEqual(listed(a).map(\.id), [d.node])
        XCTAssertEqual(listed(c).map(\.id), [b.node])
        XCTAssertTrue(listed(b).isEmpty && listed(d).isEmpty)
        let stillIndependent = b.grants
        try connect(a, b)
        XCTAssertTrue(listed(d).isEmpty)
        let hint = try XCTUnwrap(listed(b).first { $0.id == d.node })
        XCTAssertEqual(hint.name, "设备 4")
        XCTAssertEqual(try b.db.use(hint, trusted: b.grants, now: now), d.address)
        XCTAssertNil(b.db.node(d.host))
        XCTAssertNil(b.db.addresses[d.address])
        XCTAssertEqual(b.grants, stillIndependent)
        try connect(c, d)
        XCTAssertTrue(listed(d).contains { $0.id == b.node })
        XCTAssertNil(d.grants[b.pc])
        try connect(a, b, shared: false)
        XCTAssertTrue(listed(b).isEmpty)
        XCTAssertThrowsError(try b.db.use(hint, trusted: b.grants, now: now))
    }

    func testWrongPinMissingGrantAndReuseOfTransportIdentityAreDenied() throws {
        let a = Curve25519.Signing.PrivateKey()
        let host = "host:" + pin
        for grants in [[String: Bool](), ["host:" + String(repeating: "a", count: 64): true]] {
            XCTAssertThrowsError(try Link(key: host, ip: "", pin: pin, nonce: nonce, kind: .mac,
                                          server: false, signer: a, db: Ledger(), trusted: grants))
        }
        XCTAssertThrowsError(try Link(key: host, ip: "", pin: String(repeating: "4", count: 64),
                                      nonce: nonce, kind: .mac, server: false, signer: a, db: Ledger(),
                                      trusted: [host: true]))
        let k = "pc:" + a.publicKey.rawRepresentation.hex
        var s = try Link(key: k, ip: "", pin: pin, nonce: nonce, kind: .mac, server: true,
                         signer: .init(), db: Ledger(), trusted: [k: true])
        let c = try Link(key: host, ip: "", pin: pin, nonce: nonce, kind: .ipad, server: false,
                         signer: a, db: Ledger(), trusted: [host: true])
        var db = Ledger()
        XCTAssertThrowsError(try s.accept(c.hello(), db: &db, trusted: [k: true]))
        XCTAssertNil(db.node(k))
    }
}
