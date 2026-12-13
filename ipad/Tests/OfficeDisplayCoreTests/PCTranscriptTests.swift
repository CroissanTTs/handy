import XCTest
@testable import OfficeDisplayCore

final class PCTranscriptTests: XCTestCase {
    func testMacShortcutsPreserveControl() {
        XCTAssertEqual(PCKeys.macKey(91), 55)
        XCTAssertEqual(PCKeys.macKey(92), 54)
        XCTAssertEqual(PCKeys.macKey(17), 59)
        XCTAssertEqual(PCKeys.macKey(0x19d), 62)
        XCTAssertEqual(PCKeys.macKey(0x12e), PCKeys.macKey(67))
        XCTAssertNotEqual(PCKeys.macKey(0x11c), PCKeys.macKey(0x19c))
        XCTAssertNil(PCKeys.macKey(0xffff))
    }

    func testViewportRejectsBarsAndRoundTripsEdges() throws {
        let viewport = try XCTUnwrap(DesktopViewport(desktopWidth: 1920, desktopHeight: 1080,
                                                     in: CGRect(x: 0, y: 0, width: 800, height: 600)))
        XCTAssertNil(viewport.pixel(at: .zero))
        for (x, y) in [(0, 0), (960, 540), (1919, 1079)] {
            let p = try XCTUnwrap(viewport.position(x: x, y: y))
            XCTAssertEqual(viewport.pixel(at: p)?.x, x)
            XCTAssertEqual(viewport.pixel(at: p)?.y, y)
        }
    }

    func testWindowsSessions() throws {
        typealias Object = [String: Any]
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let bytes = try Data(contentsOf: root.appendingPathComponent("docs/protocol/pc-v3-sessions.json"))
        let doc = try XCTUnwrap(JSONSerialization.jsonObject(with: bytes) as? Object)
        let sessions = try XCTUnwrap(doc["sessions"] as? [Object])
        XCTAssertEqual(sessions.compactMap { $0["scenario"] as? String },
                       ["pair_denied", "pair_allowed", "display_stop", "display_revoked", "revoked_reconnect"])
        var nonces = Set<String>()
        for (i, session) in sessions.enumerated() {
            let events = try XCTUnwrap(session["events"] as? [Object])
            let decoder = PCDecoder()
            let hello = try XCTUnwrap(events.first?["message"] as? Object)
            XCTAssertEqual(hello["type"] as? String, "hello")
            let host = try XCTUnwrap(hello["host"] as? String)
            let nonce = try XCTUnwrap(hello["nonce"] as? String)
            XCTAssertTrue(nonces.insert(nonce).inserted)
            let proof = try JSONDecoder().decode(PCProof.self, from: JSONSerialization.data(withJSONObject:
                try XCTUnwrap(events[1]["message"] as? Object)))
            _ = try proof.verify(host: host, nonce: nonce)
            XCTAssertEqual(proof.codec.rawValue, session["codec"] as? String)
            if i < 2 { XCTAssertEqual(try proof.checkCode(), session["check"] as? String) }
            var pending: Int?
            var ping = false, configured = false
            for event in events {
                if let message = event["message"] as? Object {
                    let type = try XCTUnwrap(message["type"] as? String)
                    let fromHost = ["hello", "ready", "state", "status", "ping", "error", "paired", "denied"].contains(type)
                    XCTAssertEqual(event["direction"] as? String, fromHost ? "host_to_client" : "client_to_host")
                    switch type {
                    case "state": configured = true
                    case "ping": ping = true
                    case "pong": XCTAssertTrue(ping); ping = false
                    case "ack": XCTAssertEqual(message["sequence"] as? Int, try XCTUnwrap(pending)); pending = nil
                    case "error": XCTAssertEqual(message["code"] as? Int, i == 3 ? -4 : -2)
                    default: break
                    }
                } else {
                    XCTAssertTrue(configured)
                    XCTAssertEqual(event["direction"] as? String, "host_to_client")
                    let raw = try XCTUnwrap(Data(base64Encoded: try XCTUnwrap(event["wire_base64"] as? String)))
                    let header = try OfficeWire.header(raw.prefix(5))
                    XCTAssertEqual(raw.count, header.payloadBytes + 5)
                    if let frame = try decoder.decode(header.kind, raw.dropFirst(5)) {
                        XCTAssertNil(pending)
                        pending = Int(frame.sequence)
                    }
                }
            }
            let final = try XCTUnwrap(events.last?["message"] as? Object)
            XCTAssertEqual(final["type"] as? String, ["denied", "paired", "stop", "error", "error"][i])
            XCTAssertFalse(ping)
            XCTAssertNil(pending)
        }
    }
}
