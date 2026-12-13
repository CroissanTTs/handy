import Network
import Security
import XCTest
@testable import OfficeDisplayCore

final class PCDiagnosticsTests: XCTestCase {
    func testDefaultPortAndBareHostUseTheSameBinding() {
        for name in ["127.0.0.1", "test-machine", "office-pc.local", "host.example.invalid."] {
            XCTAssertEqual(PCDestination.validated(name), name)
            XCTAssertEqual(PCDestination.validated("  " + name.uppercased() + ":47993\n"), name)
        }
        for port in ["0", "1", "47992", "65535", "65536", "047993"] {
            for name in ["127.0.0.1", "test-machine", "[::1]"] {
                XCTAssertEqual(PCDestination.parse(name + ":" + port), .failure(.port))
            }
        }
    }

    func testBareIPv6IsNeverSplitAtItsLastGroup() {
        for ip in ["::1", "2001:db8::4799", "2001:db8:0:0:0:0:0:99", "::ffff:127.0.0.1"] {
            XCTAssertEqual(PCDestination.validated(ip), ip)
            XCTAssertEqual(PCDestination.validated("[" + ip + "]"), ip)
            XCTAssertEqual(PCDestination.validated("[" + ip + "]:47993"), ip)
        }
        XCTAssertEqual(PCDestination.parse("2001:db8::1:47993"), .failure(.ipv6))
    }

    func testDestinationRejectsMalformedAddressesAndURLs() {
        for bad in ["", ":::", ":47993", "x:", "x:bad", "example.invalid/path", "https://example.invalid",
                    "[::1", "[::1]:", "[]:47993", "host]", "x[:47993", "[::1]x", "[::1]:47993:47993",
                    "[127.0.0.1]:47993", "127.0.1", "127.0.0.999", "127.0..1", "..", ".", "-x", "y-", "z..t",
                    "test @host", "a." + String(repeating: "b", count: 64), "user@example.invalid"] {
            XCTAssertNil(PCDestination.validated(bad), bad)
        }
    }

    func testPathRestrictionSurvivesGenericWaitingAndCanClear() {
        var paths: [(NWPath.UnsatisfiedReason, PCStep)] = [
            (.localNetworkDenied, .localNetworkDenied), (.wifiDenied, .wifiDenied),
            (.cellularDenied, .cellularDenied)
        ]
        if #available(iOS 17, macOS 14, *) { paths.append((.vpnInactive, .vpnInactive)) }
        for (reason, expected) in paths {
            let denied = PCStep.tcp.pathUpdate(.unsatisfied, reason: reason)
            XCTAssertEqual(denied, expected)
            XCTAssertTrue(denied.blocksRetry)
            XCTAssertEqual(denied.pathUpdate(.unsatisfied, reason: .notAvailable), expected)
            let waiting = denied.transportIssue(.posix(.ENETDOWN), waiting: true)
            XCTAssertEqual(waiting.step, expected)
            XCTAssertNil(waiting.failure)
            XCTAssertEqual(denied.transportIssue(.posix(.EPERM), waiting: false).failure, expected.timeout)
            XCTAssertEqual(PCStep.unreachable.pathUpdate(.unsatisfied, reason: reason), expected)
            XCTAssertEqual(denied.pathUpdate(.satisfied, reason: .notAvailable), .tcp)
        }
        XCTAssertTrue(PCStep.localNetworkDenied.timeout.contains("本地网络"))
        XCTAssertEqual(PCStep.tls.pathUpdate(.satisfied, reason: .notAvailable), .tls)
    }

    func testPermissionNeedsAnExplicitSystemSignal() {
        for code in [POSIXErrorCode.EPERM, .EACCES] {
            XCTAssertEqual(PCStep.tcp.transportIssue(.posix(code), waiting: true).step, .permission)
        }
        for code in [POSIXErrorCode.ENETDOWN, .ENETUNREACH, .EHOSTUNREACH] {
            let issue = PCStep.tcp.transportIssue(.posix(code), waiting: true)
            XCTAssertEqual(issue.step, .unreachable)
            XCTAssertNil(issue.failure)
            XCTAssertFalse(issue.step.blocksRetry)
        }
        XCTAssertEqual(PCStep.tcp.pathUpdate(.requiresConnection, reason: .notAvailable), .waiting)
        XCTAssertEqual(PCStep.tcp.transportIssue(.posix(.ETIMEDOUT), waiting: true).step, .waiting)
        XCTAssertEqual(PCStep.tcp.transportIssue(.dns(0), waiting: true).step, .dns)
        for waiting in [true, false] {
            let tls = PCStep.tcp.transportIssue(.tls(errSSLBadCert), waiting: waiting)
            XCTAssertEqual(tls.step, .beforeCertificate)
            XCTAssertTrue(tls.step.blocksRetry)
            XCTAssertTrue(tls.failure?.contains("TLS 握手失败") == true)
            let refusal = PCStep.tcp.transportIssue(.posix(.ECONNREFUSED), waiting: waiting)
            XCTAssertEqual(refusal.step, .tcp)
            XCTAssertTrue(refusal.failure?.contains("TCP 连接被拒绝") == true)
        }
    }

    func testTLSMilestonesCannotBeInferredFromTheErrorOrRegressOnPathUpdates() {
        for step in [PCStep.beforeCertificate, .certificateRejected, .tls] {
            XCTAssertTrue(step.blocksRetry)
            XCTAssertEqual(step.pathUpdate(.satisfied, reason: .notAvailable), step)
            XCTAssertEqual(step.pathUpdate(.unsatisfied, reason: .localNetworkDenied), step)
        }
        for error in [NWError.tls(errSSLClosedAbort), .posix(.ECONNRESET)] {
            let early = PCStep.tcp.transportIssue(error, waiting: false)
            XCTAssertNotEqual(early.step, .tls)
            XCTAssertTrue(early.failure?.contains("尚未收到可核验") == true)
            let late = PCStep.tls.transportIssue(error, waiting: false)
            XCTAssertEqual(late.step, .tls)
            XCTAssertTrue(late.failure?.contains("已收到") == true)
            let rejected = PCStep.certificateRejected.transportIssue(error, waiting: false)
            XCTAssertEqual(rejected.step, .certificateRejected)
        }
    }

    func testTimeoutDescriptionsAndLimits() {
        let phases: [PCStep] = [.tcp, .waiting, .permission, .localNetworkDenied, .wifiDenied, .cellularDenied,
                                .vpnInactive, .dns, .unreachable, .tls, .hello, .approval, .authorization,
                                .firstFrame, .controls, .ready]
        XCTAssertEqual(Set(phases.map(\.timeout)).count, phases.count)
        XCTAssertEqual(PCStartLimits().approval, 100)
        XCTAssertEqual(PCStartLimits().firstFrame, 35)
        XCTAssertEqual(PCStartLimits(approvalSeconds: -1, firstFrameSeconds: 999).approval, 1)
        XCTAssertEqual(PCStartLimits(approvalSeconds: -1, firstFrameSeconds: 999).firstFrame, 35)
    }
}
