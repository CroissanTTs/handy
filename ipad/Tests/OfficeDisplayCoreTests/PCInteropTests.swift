import CryptoKit
import XCTest
@testable import OfficeDisplayCore

final class PCInteropTests: XCTestCase {
    // Use the same checked-in, synthetic file as Python. Never bundle identities in the app.
    private func fixture() throws -> [String: Any] {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let data = try Data(contentsOf: root.appendingPathComponent("docs/protocol/pc-v3-fixture.json"))
        return try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
    }

    func testPairProofAndWrongChannel() throws {
        let pair = try XCTUnwrap(try fixture()["pairing"] as? [String: Any])
        let auth = try XCTUnwrap(pair["auth"] as? [String: String])
        let host = try XCTUnwrap(pair["host"] as? String), nonce = try XCTUnwrap(pair["nonce"] as? String)
        func proof(_ values: [String: String]) throws -> PCProof {
            try JSONDecoder().decode(PCProof.self, from: JSONEncoder().encode(values))
        }
        let original = try proof(auth)
        XCTAssertEqual(original.codec, .pair)
        XCTAssertEqual(try original.verify(host: host, nonce: nonce).hex, auth["key"])
        XCTAssertEqual(try original.checkCode(), pair["check"] as? String)
        XCTAssertEqual(try original.checkCode(), "2C48 3043 4145")
        var changed = auth
        changed["codec"] = "adaptive-v3"
        XCTAssertThrowsError(try proof(changed).verify(host: host, nonce: nonce))
        XCTAssertThrowsError(try original.verify(host: host, nonce: String(repeating: "A", count: 43)))
    }

    private func packets() throws -> [[String: Any]] {
        try XCTUnwrap(try fixture()["packets"] as? [[String: Any]])
    }

    private func wire(_ item: [String: Any]) throws -> Data {
        try XCTUnwrap(Data(base64Encoded: try XCTUnwrap(item["wire_base64"] as? String)))
    }

    func testDesktopChain() throws {
        let items = try packets()
        XCTAssertEqual(items.compactMap { $0["kind"] as? String }, ["J", "V", "F", "F", "F", "F"])
        let decoder = PCDecoder()
        var previous: CGImage?
        for (index, item) in items.enumerated() {
            let data = try wire(item)
            let header = try OfficeWire.header(data.prefix(5))
            let body = Data(data.dropFirst(5))
            XCTAssertEqual(header.payloadBytes, body.count)
            XCTAssertEqual(String(UnicodeScalar(header.kind.rawValue)), item["kind"] as? String)
            if header.kind == .json {
                let actual = try XCTUnwrap(JSONSerialization.jsonObject(with: body) as? NSDictionary)
                let local = try OfficeWire.displayConfiguration(rateKbps: 4096)
                XCTAssertEqual(actual, item["expected"] as? NSDictionary)
                XCTAssertEqual(actual, try JSONSerialization.jsonObject(with: local.dropFirst(5)) as? NSDictionary)
                continue
            }
            let frame = try XCTUnwrap(decoder.decode(header.kind, body))
            XCTAssertEqual(Int(frame.sequence), index)
            XCTAssertEqual(Int(frame.sequence), item["sequence"] as? Int)
            let image = frame.image
            XCTAssertEqual([image.width, image.height], item["size"] as? [Int])
            XCTAssertEqual([frame.x, frame.y, frame.visible] as NSArray, item["cursor"] as? NSArray)
            if header.kind == .tiles {
                let pixels = try XCTUnwrap(image.dataProvider?.data) as Data
                var rgb = Data()
                for row in 0..<image.height {
                    for x in 0..<image.width {
                        let start = row * image.bytesPerRow + 4 * x
                        rgb.append(pixels[start..<(start + 3)])
                    }
                }
                XCTAssertEqual(SHA256.hash(data: rgb).hex, item["rgb8_sha256"] as? String, "sequence \(index)")
            }
            XCTAssertEqual(frame.includesPixels, index != 5)
            if index == 5 { XCTAssertTrue(previous === image) }
            previous = image
        }
    }

    func testFragmentsAndMissingCache() throws {
        let items = try packets()
        let reset = try Data(wire(items[2]).dropFirst(5))
        var first = reset.prefix(19)
        first[1] = 1
        first[18] = 0
        var rest = reset
        rest[1] = 2
        let decoder = PCDecoder()
        XCTAssertNil(try decoder.decode(.tiles, first))
        XCTAssertTrue(try XCTUnwrap(decoder.decode(.tiles, rest)).includesPixels)
        XCTAssertThrowsError(try decoder.decode(.tiles, rest))
        // A cursor-only final fragment cannot hide a pixel update in an earlier fragment.
        var edits = rest
        edits[1] = 0
        edits[5] = 3
        var empty = Data(first)
        empty[1] = 2
        empty[5] = 3
        XCTAssertNil(try decoder.decode(.tiles, edits))
        XCTAssertTrue(try XCTUnwrap(decoder.decode(.tiles, empty)).includesPixels)
        empty[5] = 4
        XCTAssertFalse(try XCTUnwrap(decoder.decode(.tiles, empty)).includesPixels)
        let interrupted = PCDecoder()
        XCTAssertNil(try interrupted.decode(.tiles, first))
        XCTAssertThrowsError(try interrupted.decode(.tiles, Data(wire(items[3]).dropFirst(5))))
        var reference = try Data(wire(items[4]).dropFirst(5))
        reference[1] = 3
        XCTAssertThrowsError(try PCDecoder().decode(.tiles, reference))
        XCTAssertThrowsError(try PCDecoder().decode(.tiles, reset.dropLast()))
        XCTAssertThrowsError(try OfficeWire.header(Data([0, 0, 0, 1, 74])))
    }
}
