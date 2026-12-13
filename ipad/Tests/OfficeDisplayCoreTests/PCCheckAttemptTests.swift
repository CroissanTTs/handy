import Network
import XCTest
@testable import OfficeDisplayCore

final class PCCheckAttemptTests: XCTestCase {
    private func endpoint(_ host: String, port: UInt16 = OfficeWire.port) -> NWEndpoint {
        .hostPort(host: NWEndpoint.Host(host), port: NWEndpoint.Port(rawValue: port)!)
    }

    func testRequestAndObservedRouteAreSeparate() {
        let requested = endpoint("127.0.0.1")
        XCTAssertEqual(PCCheckAttempt.compare(requested, nil), .unknown)
        XCTAssertEqual(PCCheckAttempt.compare(requested, requested), .same)
        XCTAssertEqual(PCCheckAttempt.compare(requested, endpoint("127.0.0.2")), .different)
        XCTAssertEqual(PCCheckAttempt.compare(requested, endpoint("127.0.0.1", port: 1)), .different)
        XCTAssertEqual(PCCheckAttempt.compare(endpoint("::1"), endpoint("0:0:0:0:0:0:0:1")), .same)
        XCTAssertEqual(PCCheckAttempt.compare(endpoint("::1"), requested), .different)
        // Never try to resolve a name separately or describe the resulting IP as a mismatch.
        XCTAssertEqual(PCCheckAttempt.compare(endpoint("example.invalid"), requested), .unknown)
        XCTAssertEqual(PCCheckAttempt.compare(endpoint("example.invalid"), endpoint("example.invalid")), .unknown)
    }

    func testNoReportIsUnknownEvenWhenPathIsKnown() {
        var report = PCCheckAttempt(kind: .plain)
        XCTAssertEqual(report.proxy, .unknown)
        XCTAssertNil(report.previousAttempts)
        XCTAssertEqual(report.pathTarget, .unknown)
        report.established(usedProxy: false, proxyConfigured: true, previousAttempts: 0)
        XCTAssertEqual(report.proxy, .configuredOnly)
        XCTAssertEqual(report.previousAttempts, 0)
        report.established(usedProxy: false, proxyConfigured: false, previousAttempts: 2)
        XCTAssertEqual(report.proxy, .unused)
        XCTAssertEqual(report.previousAttempts, 2)
        report.established(usedProxy: true, proxyConfigured: false, previousAttempts: 0)
        XCTAssertEqual(report.proxy, .used)
    }

    func testWaitReasonPreservesPolicyAndDoesNotImplyProxy() {
        var report = PCCheckAttempt(kind: .secure)
        report.waiting(.waiting, error: .posix(.ETIMEDOUT))
        XCTAssertTrue(report.waitReason?.contains("超时") == true)
        report.waiting(.localNetworkDenied)
        report.waiting(.waiting, error: .posix(.ENETDOWN))
        XCTAssertEqual(report.waitReason, PCStep.localNetworkDenied.rawValue)
        XCTAssertEqual(report.proxy, .unknown)
        XCTAssertNil(report.previousAttempts)
    }

    @MainActor
    func testComparisonRejectsUnexpectedPortsWithoutStarting() {
        for (host, port) in [("example.invalid", UInt16(54321)), ("127.0.0.1", 0), ("[::1]:1", OfficeWire.port)] {
            var failures = [String]()
            let check = PCHelloCheck(progress: { _ in XCTFail("Connection started") },
                                     attemptEnded: { _ in XCTFail("Unexpected attempt") },
                                     completed: { failures.append($0) })
            check.start(host: host, port: port, compare: true)
            check.start(host: host, port: port, compare: true)
            XCTAssertEqual(failures, [PCDestination.Failure.port.rawValue])
        }
    }
}
