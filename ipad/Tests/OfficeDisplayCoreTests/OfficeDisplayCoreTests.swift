import Foundation
import XCTest
import OfficeDisplayCore

final class OfficeDisplayCoreTests: XCTestCase {
    func testHeaderUsesWindowsLengthAndKind() throws {
        let header = try OfficeWire.header(Data([0, 0, 1, 1, 70]))
        XCTAssertEqual(header.kind, .tiles)
        XCTAssertEqual(header.payloadBytes, 256)
        XCTAssertThrowsError(try OfficeWire.header(Data([0, 0, 0, 1])))
        XCTAssertThrowsError(try OfficeWire.header(Data([0, 0, 0, 0, 74])))
        XCTAssertThrowsError(try OfficeWire.header(Data([0, 0, 0, 1, 88])))
        XCTAssertThrowsError(try OfficeWire.header(Data([0, 0, 128, 2, 74])))
        XCTAssertThrowsError(try OfficeWire.header(Data([0, 16, 0, 2, 86])))
    }

    func testChallengeMatchesPinnedWindowsCertificateFingerprint() throws {
        let fingerprint = String(repeating: "a", count: 64)
        let nonce = String(repeating: "A", count: 43)
        let hello = Data("{\"type\":\"hello\",\"host\":\"\(fingerprint)\",\"nonce\":\"\(nonce)\"}".utf8)
        let challenge = try OfficeWire.helloChallenge(hello, pinnedHostFingerprint: fingerprint)
        XCTAssertEqual(challenge, Data("LRO1\n\(fingerprint)\n\(nonce)".utf8))
        XCTAssertThrowsError(try OfficeWire.helloChallenge(hello, pinnedHostFingerprint: String(repeating: "b", count: 64)))
        let noncanonical = Data("{\"type\":\"hello\",\"host\":\"\(fingerprint)\",\"nonce\":\"\(nonce.dropLast())B\"}".utf8)
        XCTAssertThrowsError(try OfficeWire.helloChallenge(noncanonical, pinnedHostFingerprint: fingerprint))
    }

    func testOutboundMessagesMatchDisplayRoleAndKeepNativeResolution() throws {
        let config = try object(OfficeWire.displayConfiguration())
        XCTAssertEqual(config as NSDictionary, [
            "type": "config", "role": "display", "strategy": "office",
            "display": true, "adapt": false, "video": false, "width": 1920, "height": 1080,
            "rate_kbps": 2048
        ] as NSDictionary)
        XCTAssertThrowsError(try OfficeWire.displayConfiguration(width: 0))
        XCTAssertThrowsError(try OfficeWire.displayConfiguration(rateKbps: 30))
        let auth = try object(OfficeWire.authorization(clientCertificate: Data([255]), signature: Data([250])))
        XCTAssertEqual(auth as NSDictionary, ["type": "auth", "codec": "adaptive-v3",
                                                "cert": "_w", "signature": "-g"] as NSDictionary)
        XCTAssertEqual(try object(OfficeWire.pong())["type"] as? String, "pong")
    }

    func testCalibrationTargetsUseLetterboxedContentRectangle() throws {
        let bounds = CGRect(x: 0, y: 0, width: 1024, height: 768)
        let viewport = try XCTUnwrap(DesktopViewport(desktopWidth: 1920, desktopHeight: 1080, in: bounds))
        XCTAssertEqual(viewport.rect.width, 1024, accuracy: 0.001)
        XCTAssertEqual(viewport.rect.height, 576, accuracy: 0.001)
        XCTAssertEqual(viewport.rect.minY, 96, accuracy: 0.001)
        let topLeft = try XCTUnwrap(viewport.position(x: 0, y: 0))
        let center = try XCTUnwrap(viewport.position(x: 960, y: 540))
        let bottomRight = try XCTUnwrap(viewport.position(x: 1919, y: 1079))
        XCTAssertEqual(center.x, 512, accuracy: 1)
        XCTAssertEqual(center.y, 384, accuracy: 1)
        XCTAssertGreaterThan(topLeft.y, 96)
        XCTAssertLessThan(topLeft.y, 97)
        XCTAssertLessThan(bottomRight.y, 672)
        XCTAssertGreaterThan(bottomRight.y, 671)
        XCTAssertNil(viewport.position(x: 1920, y: 1080))
        XCTAssertNil(DesktopViewport(desktopWidth: 0, desktopHeight: 1080, in: bounds))
    }

    private func object(_ packet: Data) throws -> [String: Any] {
        let header = try OfficeWire.header(Data(packet.prefix(OfficeWire.headerLength)))
        let payload = packet.dropFirst(OfficeWire.headerLength)
        XCTAssertEqual(header.kind, .json)
        XCTAssertEqual(header.payloadBytes, payload.count)
        return try XCTUnwrap(JSONSerialization.jsonObject(with: Data(payload)) as? [String: Any])
    }
}
