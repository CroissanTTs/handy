import CryptoKit
import Foundation
import XCTest
@testable import OfficeDisplayCore

final class DeviceNameWireTests: XCTestCase {
    private typealias Name = DeviceNameV1
    private typealias Wire = DeviceNameWire

    private func sample() throws -> [String: Any] {
        let url = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("docs/protocol/device-name-v1.json")
        return try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
    }

    private func envelope(_ text: String, _ type: String = "name_sync") throws -> Data {
        try JSONEncoder().encode(["type": type, "data": text])
    }

    func testExactWindowsMessagesRoundTripAndBindThePCChannel() throws {
        let fixture = try sample()
        func message(_ name: String) throws -> Data {
            try JSONSerialization.data(withJSONObject: XCTUnwrap(fixture[name]))
        }
        let pin = try XCTUnwrap((fixture["hello"] as? [String: Any])?["host"] as? String)
        let nonce = try Wire.greeting(message("hello"), pin: pin)
        let auth = try Wire.proof(message("auth"), pin: pin, nonce: nonce)
        XCTAssertEqual(auth.codec, .deviceName)
        XCTAssertThrowsError(try Wire.proof(message("auth"), pin: pin, nonce: String(repeating: "B", count: 43)))
        let client = try Wire.hello(message("clientHello"))
        let server = try Wire.hello(message("serverHello"))
        let packet = try Wire.packet(message("clientSync"))
        try packet.check(sender: client.node, receiver: server.node, shared: true, now: 1_750_000_000_000)
        XCTAssertEqual(try Wire.packet(Wire.sync(packet).dropFirst(5)).peer, packet.peer)
        XCTAssertEqual(try Wire.packet(message("serverSync")).own, packet.peer)
        XCTAssertEqual(try Wire.confirmation(message("clientConfirm")), packet.own)
        XCTAssertNoThrow(try Wire.done(message("serverDone")))
        XCTAssertThrowsError(try Wire.done(message("hello")))
        let proof = try PCProof(identity: .init(), host: pin, nonce: nonce, channel: .desktop, name: "Handy Apple")
        XCTAssertThrowsError(try Wire.proof(JSONEncoder().encode(proof), pin: pin, nonce: nonce))
    }

    func testAbsenceIsExplicitNullAndNotAnEmptyOrMissingKey() throws {
        let key = Curve25519.Signing.PrivateKey()
        let card = Name.Card(node: key.publicKey.rawRepresentation.hex, ip: "10.0.0.2", kind: "other",
                             host: false, age: 0, hops: 0, edit: nil)
        let frame = try Wire.sync(.init(own: nil, peer: nil, peers: [card]))
        XCTAssertEqual(try OfficeWire.header(frame.prefix(5)).payloadBytes, frame.count - 5)
        let packet = try Wire.packet(frame.dropFirst(5))
        XCTAssertNil(packet.own)
        XCTAssertNil(packet.peer)
        XCTAssertNil(try XCTUnwrap(packet.peers.first).edit)
        XCTAssertNil(try Wire.confirmation(Wire.confirm(nil).dropFirst(5)))
        XCTAssertThrowsError(try Wire.confirmation(envelope("null")))
        XCTAssertThrowsError(try Wire.packet(envelope(#"{"self":null,"peers":[]}"#)))
    }

    func testRejectDuplicateEscapedKeysLooseNumbersAndUnknownFieldsBeforeMerging() throws {
        let card = #"{"node":"v","ip":"x","kind":"k","host":true,"age":23,"hops":0,"edit":null}"#
        let valid = #"{"self":null,"peer":null,"peers":[\#(card)]}"#
        for (from, to) in [("23", "23.0"), ("23", "2.3e1"), ("23", "true"), ("23", "-1"),
                           ("23", "023"), ("23", "9223372036854775808"), ("true", "1"),
                           ("true", "null"), ("23", #"23,"age":1"#), ("23", #"23,"new":1"#),
                           ("23", #"23,"a\u0067e":1"#), ("23", #"[23]"#),
                           ("null}", #"null,"self":null}"#), ("null}", "null,}"),
                           (#""k""#, #""\uD800""#)] {
            XCTAssertThrowsError(try Wire.packet(envelope(valid.replacingOccurrences(of: from, with: to))), to)
        }
        for invalid in [valid + "{}", valid + String(repeating: " ", count: 20_000),
                        String(repeating: "[", count: 9500) + String(repeating: "]", count: 9500),
                        #"{"self":null,"peer":null,"peers":[],"p\u0065er":null}"#,
                        #"{"self":null,"peer":null,"peers":[\#(Array(repeating: card, count: 17).joined(separator: ","))]}"#] {
            XCTAssertThrowsError(try Wire.packet(envelope(invalid)))
        }
        for invalid in [#"{"type":"name_done","type":"name_done"}"#,
                        #"{"type":"name_done","other":null}"#, #"{"type":"name_done",}"#] {
            XCTAssertThrowsError(try Wire.done(Data(invalid.utf8)))
        }
        XCTAssertThrowsError(try Wire.hello(Data(repeating: 32, count: 32769)))
    }
}
