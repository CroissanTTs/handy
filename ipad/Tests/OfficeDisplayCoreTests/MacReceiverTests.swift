#if os(macOS)
import XCTest
@testable import OfficeDisplayCore

final class MacReceiverTests: XCTestCase {
    func testCertificateRoundTrip() throws {
        let identity = try MacHostIdentity()
        let stored = try JSONEncoder().encode(identity)
        let loaded = try JSONDecoder().decode(MacHostIdentity.self, from: stored)
        XCTAssertEqual(loaded.fingerprint, identity.fingerprint)
        _ = try loaded.identity()
    }

    @MainActor
    func testWindowsClient() async throws {
        guard let directory = ProcessInfo.processInfo.environment["HANDY_REVERSE_TEST_DIR"] else {
            throw XCTSkip("Run scripts/test_apple_loopback.py via pytest")
        }
        let folder = URL(fileURLWithPath: directory)
        var receiver: MacReceiver?
        var reviews = 0, reads = 0
        var clicked = false, released = false
        let stopped = expectation(description: "user disconnect after input")
        let server = try MacReceiver(identity: MacHostIdentity(), loopback: true, capture: {
            reads += 1
            let bitmap = try XCTUnwrap(CGContext(data: nil, width: 128, height: 64, bitsPerComponent: 8,
                bytesPerRow: 512, space: CGColorSpaceCreateDeviceRGB(),
                bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue))
            bitmap.setFillColor(red: 0.2, green: 0.4, blue: 0.6, alpha: 1)
            bitmap.fill(CGRect(x: 0, y: 0, width: 128, height: 64))
            return HostPicture(image: try XCTUnwrap(bitmap.makeImage()), cursor: CGPoint(x: 17, y: 6))
        }, input: { input in
            switch input {
            case .click(37, 12, 1, true): clicked = true
            case nil where clicked && !released: released = true; stopped.fulfill()
            default: break
            }
        }, event: { event in
            switch event {
            case .listening(let port):
                do { try String(port).write(to: folder.appendingPathComponent("port"), atomically: true, encoding: .utf8) }
                catch { XCTFail("Cannot publish test port") }
            case .review(let id, _, let check):
                XCTAssertEqual(reads, 0)
                reviews += 1
                let approve = reviews == 2
                Task { @MainActor in
                    for _ in 0..<100 {
                        let path = folder.appendingPathComponent("check-\(approve ? 2 : 1)")
                        if (try? String(contentsOf: path, encoding: .utf8)) == check {
                            receiver?.decide(id, allow: approve)
                            return
                        }
                        try? await Task.sleep(nanoseconds: 20_000_000)
                    }
                    XCTFail("Mismatched check")
                }
            case .failed: XCTFail("Listener failed")
            default: break
            }
        })
        receiver = server
        server.start()
        defer { server.stop(); receiver = nil }
        await fulfillment(of: [stopped], timeout: 20)
        XCTAssertEqual(reviews, 2)
        XCTAssertGreaterThanOrEqual(reads, 2)
        XCTAssertTrue(released)
    }
}
#endif
