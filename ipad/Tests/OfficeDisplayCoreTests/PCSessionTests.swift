import CryptoKit
import XCTest
@testable import OfficeDisplayCore

final class PCSessionTests: XCTestCase {
    func testRoleGates() throws {
        for mode in PCMode.allCases {
            let data = try mode.configuration()
            let config = try XCTUnwrap(JSONSerialization.jsonObject(with: data.dropFirst(5)) as? [String: Any])
            XCTAssertEqual(config["role"] as? String, mode.displays ? "display" : "controller")
            XCTAssertEqual(config["display"] as? Bool, mode.displays)
            XCTAssertEqual(config["adapt"] as? Bool, false)
        }
        XCTAssertThrowsError(try PCInput.key(13, true).packet(.view))
        XCTAssertThrowsError(try PCInput.move(0, 1).packet(.text))
        XCTAssertThrowsError(try PCInput.text("\0").packet(.desktop))
        XCTAssertThrowsError(try PCInput.text(String(repeating: "文", count: 5500)).packet(.desktop))
        XCTAssertNoThrow(try PCInput.text("中😀\n").packet(.text))
    }

    #if os(macOS)
    func testPythonLoopback() throws {
        let env = ProcessInfo.processInfo.environment
        guard let port = UInt16(env["HANDY_TEST_PORT"] ?? ""), let folder = env["HANDY_TEST_DIR"]
        else { throw XCTSkip("Run scripts/test_apple_loopback.py via pytest") }
        let key = Curve25519.Signing.PrivateKey()
        let paired = expectation(description: "pair")
        var pin: String?
        let pair = PCSession(identity: key, mode: .desktop, pair: true) { event in
            switch event {
            case .check(let code):
                let path = URL(fileURLWithPath: folder).appendingPathComponent("synthetic-check")
                do { try code.write(to: path, atomically: true, encoding: .utf8) }
                catch { XCTFail("Failed to exchange synthetic code") }
            case .paired(let fingerprint): pin = fingerprint
            case .closed(let reason):
                XCTAssertNotNil(pin, reason)
                paired.fulfill()
            default: XCTFail()
            }
        }
        pair.start(host: "127.0.0.1", pin: nil, port: port)
        wait(for: [paired], timeout: 12)
        let expected = try XCTUnwrap(pin)
        let mismatch = expectation(description: "mismatched leaf")
        let wrong = PCSession(identity: key, mode: .desktop, pair: false) { event in
            guard case .closed(let reason) = event else { return XCTFail() }
            XCTAssertTrue(reason.contains("证书"), reason)
            mismatch.fulfill()
        }
        wrong.start(host: "127.0.0.1", pin: String(repeating: "0", count: 64), port: port)
        wait(for: [mismatch], timeout: 5)
        let received = expectation(description: "first frame")
        let closed = expectation(description: "stop")
        let session = PCSession(identity: key, mode: .desktop, pair: false) { event in
            switch event {
            case .frame(let frame):
                XCTAssertEqual(frame.image.width, 80)
                if frame.sequence == 1 { received.fulfill() }
            case .closed(let reason):
                XCTAssertEqual(reason, "已断开")
                closed.fulfill()
            default: break
            }
        }
        session.start(host: "127.0.0.1", pin: expected, port: port)
        wait(for: [received], timeout: 8)
        session.presented(1)
        session.input(.click(12, 30, 1, true))
        session.input(.click(12, 30, 1, false))
        session.input(.key(65, true))
        session.input(.text("输入😀"))
        Thread.sleep(forTimeInterval: 1.6)
        session.stop()
        wait(for: [closed], timeout: 2)
        withExtendedLifetime((pair, wrong, session)) {}
    }
    #endif
}
