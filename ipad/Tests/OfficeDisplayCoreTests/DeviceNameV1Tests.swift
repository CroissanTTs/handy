import CryptoKit
import Foundation
import XCTest
@testable import OfficeDisplayCore

final class DeviceNameV1Tests: XCTestCase {
    private typealias Name = DeviceNameV1

    private struct Vector: Decodable {
        struct Greeting: Decodable { let host, nonce: String }
        struct Auth: Decodable { let codec, key, name, signature: String }
        struct Envelope: Decodable {
            let type, data: String
            func packet() throws -> Name.Packet {
                XCTAssertEqual(type, "name_sync")
                XCTAssertLessThanOrEqual(data.utf8.count, 20_000)
                return try JSONDecoder().decode(Name.Packet.self, from: Data(data.utf8))
            }
        }

        let at: Int64
        let alpn, authorizedWriter, transportChallenge: String
        let initialHostName: Name.Edit
        let hello: Greeting
        let auth: Auth
        let clientHello, serverHello: Name.Hello
        let clientSync, serverSync, clientConfirm: Envelope
    }

    private func fixture() throws -> Vector {
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<4 { root.deleteLastPathComponent() }
        let location = ProcessInfo.processInfo.environment["HANDY_NAME_VECTOR"]
        let url = location.map { URL(fileURLWithPath: $0) }
            ?? root.appendingPathComponent("docs/protocol/device-name-v1.json")
        return try JSONDecoder().decode(Vector.self, from: Data(contentsOf: url))
    }

    func testRelayNeedsTheOriginalWritersDirectGrant() throws {
        let f = try fixture()
        let host = f.hello.host, nonce = f.hello.nonce
        let c = f.clientHello.node, a = f.serverHello.node
        XCTAssertEqual(f.alpn, Name.alpn)
        XCTAssertEqual(f.auth.codec, Name.codec)
        XCTAssertNotEqual(f.auth.key, c)
        XCTAssertNotEqual(f.authorizedWriter, c)
        let text = ["LRPC1", host, nonce, Name.codec, f.auth.name].joined(separator: "\n")
        XCTAssertEqual(text, f.transportChallenge)
        try Name.verify(f.auth.signature, from: f.auth.key, bytes: Data(text.utf8))
        try f.clientHello.check(pin: host, nonce: nonce, server: false, localNode: a, boundNode: c, offered: true)
        try f.serverHello.check(pin: host, nonce: nonce, server: true, localNode: c, boundNode: a, offered: true)
        XCTAssertThrowsError(try f.serverHello.check(pin: host, nonce: nonce, server: true,
                                                    localNode: c, boundNode: a, offered: false))
        XCTAssertThrowsError(try f.clientHello.check(pin: host, nonce: nonce, server: false,
                                                    localNode: a, boundNode: f.authorizedWriter, offered: true))

        let request = try f.clientSync.packet(), reply = try f.serverSync.packet()
        try request.check(sender: c, receiver: a, shared: true, now: f.at)
        try reply.check(sender: a, receiver: c, shared: true, now: f.at)
        XCTAssertThrowsError(try request.check(sender: c, receiver: a, shared: false, now: f.at))
        XCTAssertEqual(request.peers.count, 1)
        XCTAssertEqual(request.peers.first?.hops, 1)
        let proposed = try XCTUnwrap(request.peer)
        try f.initialHostName.check(target: a, now: f.at)
        XCTAssertEqual(proposed.by, f.authorizedWriter)
        XCTAssertThrowsError(try proposed.check(target: c, now: f.at))
        XCTAssertThrowsError(try proposed.check(target: a, now: f.at - 400_000))
        func decide(control: Bool, writer: String) throws -> Name.Edit? {
            try Name.accept(proposed, over: f.initialHostName, localNode: a, now: f.at,
                            sessionAllowsRename: control, directWriter: { $0 == writer })
        }
        XCTAssertEqual(try decide(control: true, writer: c), f.initialHostName)
        XCTAssertEqual(try decide(control: false, writer: f.authorizedWriter), f.initialHostName)
        XCTAssertEqual(try decide(control: true, writer: f.authorizedWriter), proposed)
        XCTAssertEqual(reply.own, proposed)
        XCTAssertEqual(reply.peer, request.own)
        XCTAssertEqual(f.clientConfirm.type, "name_confirm")
        let confirmed = try JSONDecoder().decode(Name.Edit.self, from: Data(f.clientConfirm.data.utf8))
        XCTAssertEqual(confirmed, request.own)
    }

    func testSignatureBytesAndAddressBounds() throws {
        let key = Curve25519.Signing.PrivateKey()
        let node = key.publicKey.rawRepresentation.hex
        let edit = try Name.Edit.sign(" Cafe\u{301} ", for: node, at: 42, using: key)
        XCTAssertEqual(Array(edit.name.utf8), Array("Café".utf8))
        try edit.check(target: node, now: 42)
        XCTAssertFalse(edit.newer(than: edit))
        for invalid in ["Cafe\u{301}", "书房", "", "\u{200B}", String(repeating: "X", count: 33)] {
            let tampered = Name.Edit(node: node, name: invalid, at: edit.at, by: edit.by, sig: edit.sig)
            XCTAssertThrowsError(try tampered.check(target: node, now: 42))
        }
        for address in ["127.0.0.1", "010.0.0.1", "8.8.8.8", "host", "::1", "100.128.0.1"] {
            XCTAssertFalse(Name.localIPv4(address))
        }
        XCTAssertTrue(Name.localIPv4("10.10.7.4"))
    }
}
