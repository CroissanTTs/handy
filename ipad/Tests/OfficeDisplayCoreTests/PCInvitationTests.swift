import XCTest
import OfficeDisplayCore

final class PCInvitationTests: XCTestCase {
    private let digest = String(repeating: "a7", count: 32)

    func testAcceptsWindowsQRCodeWithoutChangingThePCServicePortOrPairing() throws {
        let item = try XCTUnwrap(PCInvitation(uri: "lanremote://add?host=Desk-1.local&port=47989&fp=\(digest)"))
        XCTAssertEqual(item.host, "desk-1.local")
        XCTAssertEqual(OfficeWire.port, 47993)
        XCTAssertEqual(try item.checkedFingerprint(saved: nil), digest)
        XCTAssertEqual(try item.checkedFingerprint(saved: digest), digest)
        XCTAssertThrowsError(try item.checkedFingerprint(saved: String(repeating: "0", count: 64)))
        XCTAssertFalse(String(reflecting: item).contains(digest))
        XCTAssertFalse(String(describing: item).contains("desk-1"))
    }

    func testRequiresAnUnambiguousHostPortAndFullDigest() throws {
        let prefix = "lanremote://add?host=desk.local&port=47989&fp="
        let valid = prefix + digest
        for value in [
            prefix, prefix + digest.dropLast(), prefix + digest.uppercased(),
            valid + "&host=other", valid + "&other=true", valid + "#ignored", valid + "&",
            valid.replacingOccurrences(of: "add?", with: "add/other?"),
            valid.replacingOccurrences(of: "add?", with: "user@add?"),
            valid.replacingOccurrences(of: "47989", with: "22"),
            valid.replacingOccurrences(of: "47989", with: "047989"),
            valid.replacingOccurrences(of: "desk.local", with: "desk.local%3A47993"),
            valid.replacingOccurrences(of: "desk.local", with: "%20desk.local%20"),
            valid.replacingOccurrences(of: "desk.local", with: "host%00"),
            valid.replacingOccurrences(of: "desk.local", with: "desk.local%2Ffolder"),
            valid.replacingOccurrences(of: "desk.local", with: "desk.local@other"),
            valid.replacingOccurrences(of: "desk.local", with: String(repeating: "a", count: 900)),
            valid.replacingOccurrences(of: "lanremote:", with: "https:"),
            " " + valid, valid + "\n"
        ] { XCTAssertNil(PCInvitation(uri: value)) }
    }

    func testIPv6RoundTripMatchesThePCService() throws {
        let item = try XCTUnwrap(PCInvitation(uri: "lanremote://add?host=2001%3Adb8%3A%3A42&port=47989&fp=\(digest)"))
        XCTAssertEqual(item.host, "2001:db8::42")
        let apple = try XCTUnwrap(PCInvitation(host: item.host, fingerprint: digest))
        XCTAssertTrue(apple.uri.contains("&port=47993&"))
        XCTAssertEqual(PCInvitation(uri: apple.uri)?.host, item.host)
        XCTAssertNil(PCInvitation(host: "desk.local:47993", fingerprint: digest))
        XCTAssertNil(PCInvitation(host: "desk.local", fingerprint: "short"))
    }
}
