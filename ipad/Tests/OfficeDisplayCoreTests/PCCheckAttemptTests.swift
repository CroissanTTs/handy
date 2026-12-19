import Network
import XCTest
@testable import OfficeDisplayCore

final class PCCheckAttemptTests: XCTestCase {
    private func endpoint(_ host: String, port: UInt16 = OfficeWire.port) -> NWEndpoint {
        .hostPort(host: NWEndpoint.Host(host), port: NWEndpoint.Port(rawValue: port)!)
    }

    func testDirectPreferenceForLocalNamesNumericLANAndLoopbackTargets() {
        for (a, b, eligible) in [(10, 1, true), (127, 0, true), (172, 15, false), (172, 16, true),
                                 (172, 31, true), (172, 32, false), (192, 168, true), (192, 169, false),
                                 (100, 63, false), (100, 64, true), (100, 127, true), (100, 128, false)] {
            let address = "\(a).\(b).0.1"
            XCTAssertEqual(PCPathPreference.supportsDirect(address), eligible)
            XCTAssertEqual(PCPathPreference.supportsDirect(address + ":47993"), eligible)
            XCTAssertEqual(PCPathPreference.preferDirect.parameters(host: address, tls: nil).preferNoProxies, eligible)
        }
        for host in ["[::1]:47993", "fc00::1", "fd00::1", "pc.local", "BOOK.local.:47993", "Office-PC"] {
            XCTAssertTrue(PCPathPreference.supportsDirect(host))
            XCTAssertTrue(PCPathPreference.preferDirect.parameters(host: host, tls: nil).preferNoProxies)
            XCTAssertFalse(PCPathPreference.system.parameters(host: host, tls: nil).preferNoProxies)
        }
        for host in ["::", "2001:db8::1", "fe80::1", "example.invalid", "pc.local.invalid", "127.0.0.1:1", ""] {
            XCTAssertFalse(PCPathPreference.supportsDirect(host))
            XCTAssertFalse(PCPathPreference.preferDirect.parameters(host: host, tls: nil).preferNoProxies)
        }
    }

    func testPlainAndTLSConnectionsRespectTheSamePreferenceWithoutStarting() {
        for preference in [PCPathPreference.system, .preferDirect] {
            let direct = preference == .preferDirect
            let host = "127.0.0.1"
            let plain = preference.parameters(host: host, tls: nil)
            XCTAssertEqual(plain.preferNoProxies, direct)
            XCTAssertTrue(plain.defaultProtocolStack.applicationProtocols.isEmpty)
            for pair in [true, false] {
                let connection = PCTransport.client(host: host, port: .https, pin: nil, pair: pair,
                                                    preference: preference, queue: .main) { _ in
                    XCTFail("Unstarted connection must not receive certificates")
                }
                XCTAssertEqual(connection.parameters.preferNoProxies, direct)
                XCTAssertTrue(connection.parameters.defaultProtocolStack.applicationProtocols.first is NWProtocolTLS.Options)
            }
        }
    }

    func testPlainProxyDoesNotEstablishTLSDestinationOrCertificateFailure() {
        var first = PCCheckAttempt(kind: .plain)
        var second = PCCheckAttempt(kind: .secure)
        first.lastStep = .plainConnected
        second.lastStep = .beforeCertificate
        XCTAssertNil(PCCheckAttempt.explanation([first]))
        for configured in [true, false] {
            first.established(usedProxy: false, proxyConfigured: configured, previousAttempts: 0)
            XCTAssertTrue(PCCheckAttempt.explanation([first, second])?.contains("仅在本机") == true)
        }
        first.established(usedProxy: true, proxyConfigured: true, previousAttempts: 0)
        XCTAssertTrue(PCCheckAttempt.explanation([first, second])?.contains("无法据此判断") == true)
        XCTAssertEqual(second.proxy, .unknown)
        second.lastStep = .tls
        XCTAssertTrue(second.receivedCertificate)
        XCTAssertTrue(PCCheckAttempt.explanation([first, second])?.contains("已收到证书") == true)
        second.lastStep = .certificateRejected
        XCTAssertTrue(PCCheckAttempt.explanation([first, second])?.contains("证书核验时") == true)
        second.lastStep = .hello
        XCTAssertTrue(PCCheckAttempt.explanation([first, second])?.contains("已完成 TLS") == true)
        second.established(usedProxy: false, proxyConfigured: true, previousAttempts: 0)
        XCTAssertTrue(PCCheckAttempt.explanation([first, second])?.contains("代理使用情况不同") == true)
        second.cancelled = true
        XCTAssertNil(PCCheckAttempt.explanation([first, second]))
    }

    func testRetryIsOfferedOnlyForTheSameUnresolvedProxiedTLSAttempt() {
        let host = "127.0.0.1"
        var tcp = PCCheckAttempt(kind: .plain)
        tcp.lastStep = .plainConnected
        var tls = PCCheckAttempt(kind: .secure)
        tls.lastStep = .beforeCertificate
        func offered(_ address: String = "127.0.0.1", _ compared: String = "127.0.0.1",
                     preference: PCPathPreference = .system) -> Bool {
            PCCheckAttempt.canRetryDirect([tcp, tls], address: address, comparedHost: compared, preference: preference)
        }
        tcp.established(usedProxy: true, proxyConfigured: true, previousAttempts: 0)
        XCTAssertFalse(offered())
        tls.established(usedProxy: false, proxyConfigured: true, previousAttempts: 0)
        XCTAssertFalse(offered())
        tls.established(usedProxy: true, proxyConfigured: true, previousAttempts: 0)
        XCTAssertTrue(offered())
        XCTAssertFalse(offered("127.0.0.2", host))
        XCTAssertFalse(offered("example.invalid", "example.invalid"))
        XCTAssertFalse(offered("203.0.113.42", "203.0.113.42"))
        XCTAssertFalse(offered(preference: .preferDirect))
        tcp.cancelled = true
        XCTAssertFalse(offered())
        tcp.cancelled = false
        tls.cancelled = true
        XCTAssertFalse(offered())
        tls.cancelled = false
        for step in [PCStep.certificateRejected, .tls, .hello, .checkedHello, .localNetworkDenied] {
            tls.lastStep = step
            XCTAssertFalse(offered())
        }
        tls = PCCheckAttempt(kind: .secure, preference: .preferDirect)
        tls.lastStep = .beforeCertificate
        tls.established(usedProxy: true, proxyConfigured: true, previousAttempts: 0)
        XCTAssertFalse(offered())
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
