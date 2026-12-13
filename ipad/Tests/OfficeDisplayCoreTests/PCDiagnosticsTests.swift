import Network
import Security
import XCTest
@testable import OfficeDisplayCore

final class PCDiagnosticsTests: XCTestCase {
    func testDestinationRejectsPortsMalformedAddressesAndURLs() {
        XCTAssertEqual(PCDestination.validated("  OFFICE-PC.local \n"), "office-pc.local")
        XCTAssertEqual(PCDestination.validated("127.0.0.1"), "127.0.0.1")
        XCTAssertEqual(PCDestination.validated("::1"), "::1")
        XCTAssertEqual(PCDestination.validated("test-machine"), "test-machine")
        for bad in ["", ":::", "x:47993", "[::1]:47993", "example.invalid/path", "https://example.invalid",
                    "127.0.0.1:80", "127.0.1", "127.0.0.999", "127.0..1", "..", ".", "-x", "y-", "z..t",
                    "test @host", "a." + String(repeating: "b", count: 64), "user@example.invalid"] {
            XCTAssertNil(PCDestination.validated(bad), bad)
        }
    }

    func testPermissionNeedsAnExplicitSystemSignal() {
        XCTAssertEqual(PCStep.transportIssue(.posix(.ENETDOWN), localNetworkDenied: true)?.0, .permission)
        for code in [POSIXErrorCode.EPERM, .EACCES] {
            XCTAssertEqual(PCStep.transportIssue(.posix(code), localNetworkDenied: false)?.0, .permission)
        }
        for code in [POSIXErrorCode.ENETDOWN, .ECONNREFUSED, .EHOSTUNREACH] {
            XCTAssertEqual(PCStep.transportIssue(.posix(code), localNetworkDenied: false)?.0, .tcp)
        }
        XCTAssertEqual(PCStep.transportIssue(.tls(errSSLBadCert), localNetworkDenied: false)?.0, .tls)
    }

    func testTimeoutDescriptionsAndLimits() {
        let phases: [PCStep] = [.tcp, .permission, .tls, .hello, .approval, .authorization, .firstFrame, .controls, .ready]
        XCTAssertEqual(Set(phases.map(\.timeout)).count, phases.count)
        XCTAssertEqual(PCStartLimits().approval, 100)
        XCTAssertEqual(PCStartLimits().firstFrame, 35)
        XCTAssertEqual(PCStartLimits(approvalSeconds: -1, firstFrameSeconds: 999).approval, 1)
        XCTAssertEqual(PCStartLimits(approvalSeconds: -1, firstFrameSeconds: 999).firstFrame, 35)
    }
}
