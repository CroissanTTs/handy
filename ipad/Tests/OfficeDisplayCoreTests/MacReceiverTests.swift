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
        var last: HostPicture?
        var samples = 0, cursor: CGPoint?
        var document = false, edited = false, shifted = false
        var metrics: MacHostMetrics?
        let stopped = expectation(description: "unresponsive viewer released after idle")
        let pattern = SyntheticDesktop(compact: true)
        let shared = folder.appendingPathComponent("shared")
        try FileManager.default.createDirectory(at: shared, withIntermediateDirectories: false)
        let server = try MacReceiver(identity: MacHostIdentity(), loopback: true, sharedFolder: shared,
                                     allowInput: true, capture: {
            if document {
                return try MacTestPicture.document(513, 513, cursor: cursor, edited: edited, shifted: shifted)
            }
            if released {
                samples += 1
                return try MacTestPicture.sample(samples, cursor: cursor)
            }
            reads += 1
            if reads == 5, let last {
                return HostPicture(image: last.image, cursor: CGPoint(x: 82, y: 23))
            }
            let frame = try pattern.capture()
            last = frame
            return frame
        }, input: { input in
            pattern.apply(input)
            switch input {
            case .click(37, 12, 1, true): clicked = true
            case nil where clicked && !released:
                released = true
                do { try Data().write(to: folder.appendingPathComponent("released")) }
                catch { XCTFail("Cannot signal display release") }
            case .move(258, 130) where released: cursor = CGPoint(x: 258, y: 130)
            case .move(10, 10) where released: document = true
            case .key(65, true) where document: edited = true
            case .scrollAt(x: 120, y: 85, vertical: 120, horizontal: 0) where edited: shifted = true
            case .scroll(-120, 0) where shifted: shifted = false
            case nil where cursor != nil: stopped.fulfill()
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
            case .metrics(let value) where released: metrics = value
            default: break
            }
        })
        receiver = server
        server.start()
        defer { server.stop(); receiver = nil }
        await fulfillment(of: [stopped], timeout: 60)
        XCTAssertEqual(reviews, 2)
        XCTAssertGreaterThanOrEqual(reads, 5)
        XCTAssertTrue(released)
        let stats = try XCTUnwrap(metrics)
        XCTAssertTrue(edited)
        XCTAssertEqual(stats.fullFrames, 2)
        XCTAssertEqual(stats.tileFrames, 8)
        XCTAssertEqual(stats.scrollFrames, 2)
        XCTAssertGreaterThan(stats.scrollBytes, 72)
        XCTAssertLessThan(stats.scrollBytes, 2 * 3200)
        XCTAssertEqual(stats.repairFrames, 3)
        XCTAssertGreaterThan(stats.repairBytes, 0)
        XCTAssertLessThanOrEqual(stats.repairBytes, 3 * 3200)
        XCTAssertEqual(stats.cursorFrames, 1)
        XCTAssertEqual(stats.patches, 15 + 81 + 1 + 8 + 1)
        XCTAssertGreaterThan(stats.references, 64)
        XCTAssertGreaterThan(stats.skipped, 10)
        XCTAssertEqual(stats.bytesPerSecond, 0)
        XCTAssertEqual(stats.framesPerSecond, 0)
        XCTAssertNotNil(stats.firstAckMS)
    }
}
#endif
