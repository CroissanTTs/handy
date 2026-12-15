import XCTest
import OfficeDisplayCore

final class PCNearbyTests: XCTestCase {
    func testDiscoveryAcceptsOnlyPrivateNumericPCService() {
        let local = "fd00:1234::a"
        XCTAssertEqual(PCNearby.destination(local, port: 47993), local)
        XCTAssertNil(PCNearby.destination(local, port: 47989))
        XCTAssertNil(PCNearby.destination("office.local", port: 47993))
        XCTAssertNil(PCNearby.destination("127.0.0.1", port: 47993))
        XCTAssertNil(PCNearby.destination("::1", port: 47993))
        XCTAssertNil(PCNearby.destination("203.0.113.17", port: 47993))
        XCTAssertNil(PCNearby.destination("2001:db8::1", port: 47993))
        XCTAssertNil(PCNearby.destination("[fd00:1234::a]:47993", port: 47993))
    }

    #if os(macOS)
    func testWindowsManualDiscoveryMatchesOneQueryExactly() {
        let a = PCNearby.Query(), b = PCNearby.Query()
        let prefix = Data("LANREMOTE/1 DISCOVER\0".utf8)
        XCTAssertTrue(a.packet.starts(with: prefix))
        XCTAssertEqual(a.packet.count, prefix.count + 16)
        XCTAssertNotEqual(a.packet, b.packet)
        let response = Data("LANREMOTE/1 FOUND\0".utf8) + a.packet.suffix(16)
        XCTAssertTrue(a.matches(response, port: 47994))
        XCTAssertFalse(b.matches(response, port: 47994))
        XCTAssertFalse(a.matches(response, port: 47993))
        XCTAssertFalse(a.matches(response + Data([0]), port: 47994))
        XCTAssertFalse(a.matches(response.dropLast(), port: 47994))
        XCTAssertFalse(a.matches(a.packet, port: 47994))
    }
    #endif

    func testBonjourRequiresAnIntactMatchingSocketAddress() throws {
        var raw = sockaddr_in6()
        raw.sin6_len = UInt8(MemoryLayout<sockaddr_in6>.size)
        raw.sin6_family = sa_family_t(AF_INET6)
        raw.sin6_port = UInt16(47993).bigEndian
        XCTAssertEqual(inet_pton(AF_INET6, "fd00:1234::a", &raw.sin6_addr), 1)
        let good = withUnsafeBytes(of: &raw) { Data($0) }
        XCTAssertEqual(PCNearby.resolved(good, servicePort: 47993), "fd00:1234::a")
        XCTAssertNil(PCNearby.resolved(good.dropLast(), servicePort: 47993))
        XCTAssertNil(PCNearby.resolved(good + Data([0]), servicePort: 47993))
        XCTAssertNil(PCNearby.resolved(good, servicePort: 47989))
        raw.sin6_port = UInt16(47989).bigEndian
        let wrongPort = withUnsafeBytes(of: &raw) { Data($0) }
        XCTAssertNil(PCNearby.resolved(wrongPort, servicePort: 47993))
        XCTAssertNil(PCNearby.resolved(Data(), servicePort: 47993))
    }
}
