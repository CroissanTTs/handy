#if os(macOS)
import Foundation
import Network
import XCTest
@testable import OfficeDisplayCore

final class DeviceNameGateTests: XCTestCase {
    func testALPNAndCodecMustAgree() {
        XCTAssertTrue(PCTransport.validHintChannel(.deviceName, selected: DeviceNameV1.alpn))
        for value in [nil, PCTransport.hintedV3, "future", PCTransport.tilesALPN] {
            XCTAssertFalse(PCTransport.validHintChannel(.deviceName, selected: value))
        }
        for channel in [PCChannel.pair, .desktop, .splitDesktop, .fileBrowser, .files, .clipboard, .splitInput] {
            XCTAssertFalse(PCTransport.validHintChannel(channel, selected: DeviceNameV1.alpn))
        }
        XCTAssertFalse(PCTransport.protocols(split: true, dictionary: true, hints: true).contains(DeviceNameV1.alpn))
    }

    func testAnExpiredFileLeaseCannotBeExtendedOrAttached() throws {
        let lease = DeviceNameLease()
        lease.limit(to: .init(uptimeNanoseconds: 1))
        lease.limit(to: .now() + 15)
        XCTAssertFalse(lease.valid)
        let link = NWConnection(host: "127.0.0.1", port: 1, using: .tcp)
        defer { link.cancel() }
        XCTAssertThrowsError(try lease.attach(link))
        XCTAssertTrue(lease.close())
        XCTAssertFalse(lease.close())
    }

    func testOnlySameOwnerAndIPAndOnlyOnceWithinTheFileWindow() {
        var window = MacNameWindow()
        let start = DispatchTime.now()
        let source = NWEndpoint.Host("10.0.0.1"), other = NWEndpoint.Host("10.0.0.2")
        XCTAssertNil(window.take("a", source, nonceLease: nil))
        window.allow("a", source, at: start)
        let pending = window.candidate("a", source)
        XCTAssertNil(window.take("b", source, nonceLease: pending))
        XCTAssertNil(window.take("a", other, nonceLease: pending))
        XCTAssertNil(window.take("a", source, nonceLease: nil))
        XCTAssertNotNil(window.take("a", source, nonceLease: pending))
        XCTAssertNil(window.take("a", source, nonceLease: pending))
        window.allow("a", source, at: start)
        let stale = window.candidate("a", source)
        window.allow("a", source, at: start)
        XCTAssertNil(window.take("a", source, nonceLease: stale))
        window.clear()
        XCTAssertNil(window.candidate("a", source))
        window.allow("a", source, at: .init(uptimeNanoseconds: 1))
        XCTAssertNil(window.candidate("a", source))
    }

    func testEndOfDisplayCannotBeRestoredByAnotherSessionOrAddress() {
        let lease = DeviceNameLease()
        let source = NWEndpoint.Host("10.0.0.1"), other = NWEndpoint.Host("10.0.0.2")
        XCTAssertTrue(MacNameWindow.matches(source, source: source, live: lease, challenge: lease))
        XCTAssertFalse(MacNameWindow.matches(other, source: source, live: lease, challenge: lease))
        XCTAssertFalse(MacNameWindow.matches(source, source: source, live: nil, challenge: nil))
        XCTAssertFalse(MacNameWindow.matches(source, source: source, live: DeviceNameLease(), challenge: lease))
        lease.close()
        XCTAssertFalse(MacNameWindow.matches(source, source: source, live: lease, challenge: lease))
    }
}
#endif
