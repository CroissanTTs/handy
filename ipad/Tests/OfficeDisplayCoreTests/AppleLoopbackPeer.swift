import CoreGraphics
import CryptoKit
import XCTest
@testable import OfficeDisplayCore

/// A synthetic endpoint in one XCTest case. Each call to pair generates a new
/// identity, including when a viewer and controller share the same test process.
struct AppleLoopbackPeer {
    let test: XCTestCase
    let folder: URL
    let port: UInt16
    typealias Pair = (UInt16, Curve25519.Signing.PrivateKey, String)

    static func external(_ test: XCTestCase) throws -> Self {
        let env = ProcessInfo.processInfo.environment
        guard let port = UInt16(env["HANDY_TEST_PORT"] ?? ""), let folder = env["HANDY_TEST_DIR"]
        else { throw XCTSkip("Run scripts/test_apple_loopback.py via pytest") }
        return Self(test: test, folder: URL(fileURLWithPath: folder), port: port)
    }

    private func beginPairing(expectTemporary: Bool = false) -> (done: XCTestExpectation, result: () throws -> Pair) {
        let key = Curve25519.Signing.PrivateKey()
        let paired = test.expectation(description: "pair")
        var pin: String?
        let pair = PCSession(identity: key, mode: .desktop, pair: true) { event in
            switch event {
            case .check(let code):
                let path = folder.appendingPathComponent("synthetic-check")
                do { try code.write(to: path, atomically: true, encoding: .utf8) }
                catch { XCTFail("Failed to exchange synthetic code") }
            case .paired(let fingerprint):
                XCTAssertFalse(expectTemporary)
                pin = fingerprint
            case .temporaryPair(let fingerprint):
                XCTAssertTrue(expectTemporary)
                pin = fingerprint
            case .closed(let reason):
                XCTAssertNotNil(pin, reason)
                paired.fulfill()
            default: XCTFail()
            }
        }
        pair.start(host: "127.0.0.1", pin: nil, port: port)
        return (paired, {
            withExtendedLifetime(pair) {}
            return (port, key, try XCTUnwrap(pin))
        })
    }

    func pairForPython() throws -> Pair {
        let pairing = beginPairing()
        test.wait(for: [pairing.done], timeout: 12)
        return try pairing.result()
    }

    func pair(expectTemporary: Bool = false) async throws -> Pair {
        let pairing = beginPairing(expectTemporary: expectTemporary)
        await test.fulfillment(of: [pairing.done], timeout: 12)
        return try pairing.result()
    }

    func preview() async throws {
        let (port, key, pin) = try await pair()
        let edited = test.expectation(description: "Weak link preview, cursor and local edit")
        let closed = test.expectation(description: "Preview stopped")
        var seen = [UInt32]()
        weak var display: PCSession?
        let client = PCSession(identity: key, mode: .view, pair: false, rate: .kbps256) { event in
            switch event {
            case .frame(let frame):
                seen.append(frame.sequence)
                XCTAssertEqual([frame.image.width, frame.image.height], [4095, 2159])
                XCTAssertEqual([frame.x, frame.y], frame.sequence == 1 ? [4094, 2158] : [350, 350])
                XCTAssertTrue(frame.visible)
                display?.presented(frame.sequence)
                if frame.sequence == 3 { edited.fulfill() }
            case .metrics(let value):
                XCTAssertFalse(value.videoFallback)
                XCTAssertNotEqual(value.codec, "H.264")
            case .closed(let reason):
                XCTAssertEqual(seen, [1, 2, 3], reason)
                closed.fulfill()
            case .displayPending, .controlsReady: XCTFail("Unexpected preview viewer event")
            default: break
            }
        }
        display = client
        client.start(host: "127.0.0.1", pin: pin, port: port)
        await test.fulfillment(of: [edited], timeout: 15)
        client.stop()
        await test.fulfillment(of: [closed], timeout: 3)
    }

    func earlyEdit() async throws {
        let (port, key, pin) = try await pair()
        let edited = test.expectation(description: "Received an early PNG after input")
        let closed = test.expectation(description: "Edit session closed")
        var base: CGImage?, seen = [UInt32]()
        weak var display: PCSession?
        let client = PCSession(identity: key, mode: .desktop, pair: false, rate: .kbps256) { event in
            switch event {
            case .frame(let frame):
                seen.append(frame.sequence)
                XCTAssertEqual([frame.image.width, frame.image.height], [1920, 1080])
                XCTAssertTrue(frame.visible)
                display?.presented(frame.sequence)
                if frame.sequence == 1 {
                    base = frame.image
                    display?.input(.click(350, 350, 1, true))
                    display?.input(.click(350, 350, 1, false))
                    display?.input(.text("更新🙂"))
                } else {
                    XCTAssertEqual([frame.x, frame.y], [350, 350])
                    if frame.sequence == 2 { XCTAssertTrue(frame.image === base) }
                    if frame.sequence == 3 {
                        XCTAssertFalse(frame.image === base)
                        guard let pixel = frame.image.cropping(to: CGRect(x: 350, y: 350, width: 1, height: 1)),
                              let context = CGContext(data: nil, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
                                space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)
                        else { return XCTFail("Cannot read the edited pixel") }
                        context.draw(pixel, in: CGRect(x: 0, y: 0, width: 1, height: 1))
                        XCTAssertEqual(Data(bytes: context.data!, count: 3), Data([0, 255, 0]))
                        edited.fulfill()
                    }
                }
            case .closed(let reason):
                XCTAssertEqual(seen, [1, 2, 3], reason)
                closed.fulfill()
            case .displayPending, .controlsReady: XCTFail("Unexpected edit viewer event")
            default: break
            }
        }
        display = client
        client.start(host: "127.0.0.1", pin: pin, port: port)
        await test.fulfillment(of: [edited], timeout: 12)
        client.stop()
        await test.fulfillment(of: [closed], timeout: 3)
    }

    func video() async throws {
        let (port, key, pin) = try await pair()
        let repaired = test.expectation(description: "Mac motion and lossless repair")
        let closed = test.expectation(description: "Video display stopped")
        var seen = [UInt32](), sawVideo = false
        weak var display: PCSession?
        let client = PCSession(identity: key, mode: .view, pair: false, strategy: .video) { event in
            switch event {
            case .frame(let frame):
                seen.append(frame.sequence)
                XCTAssertEqual([frame.image.width, frame.image.height, frame.x, frame.y], [321, 181, 320, 180])
                XCTAssertTrue(frame.visible)
                display?.presented(frame.sequence)
                if frame.sequence == 7 { repaired.fulfill() }
            case .metrics(let value):
                if value.codec == "H.264" { sawVideo = true }
                XCTAssertFalse(value.videoFallback)
            case .closed(let reason):
                XCTAssertEqual(seen, [1, 2, 3, 4, 5, 6, 7], reason)
                XCTAssertTrue(sawVideo)
                closed.fulfill()
            case .displayPending, .controlsReady: XCTFail("Unexpected video viewer event")
            default: break
            }
        }
        display = client
        client.start(host: "127.0.0.1", pin: pin, port: port)
        await test.fulfillment(of: [repaired], timeout: 12)
        client.stop()
        await test.fulfillment(of: [closed], timeout: 3)
    }

    func display(includingController: Bool = false) async throws {
        let (port, key, pin) = try await pair()
        let released = folder.appendingPathComponent("released-2")
        let feedback = test.expectation(description: "Controller moved the cursor and reconnected for text")
        let closed = test.expectation(description: "Display stopped")
        var done = false, rotated = false
        weak var display: PCSession?
        let client = PCSession(identity: key, mode: .view, pair: false) { event in
            switch event {
            case .frame(let frame):
                XCTAssertEqual([frame.image.width, frame.image.height], rotated ? [64, 128] : [128, 64])
                if frame.sequence == 1 { XCTAssertEqual([frame.x, frame.y], [17, 6]) }
                display?.presented(frame.sequence)
                if rotated { XCTAssertEqual([frame.x, frame.y], [63, 29]) }
                if rotated, !done, FileManager.default.fileExists(atPath: released.path) {
                    done = true
                    feedback.fulfill()
                }
            case .displayPending:
                XCTAssertFalse(rotated)
                rotated = true
            case .closed(let reason):
                XCTAssertTrue(done, reason)
                closed.fulfill()
            case .controlsReady: XCTFail("Display became a controller")
            default: break
            }
        }
        display = client
        client.start(host: "127.0.0.1", pin: pin, port: port)
        if includingController {
            // Keep the display session alive while one independent controller
            // joins, releases its inputs, and reconnects for text after rotation.
            try await waitForHost("invited")
            try await controller()
        }
        await test.fulfillment(of: [feedback], timeout: 95)
        client.stop()
        await test.fulfillment(of: [closed], timeout: 3)
    }

    @MainActor
    func controller() async throws {
        let (port, key, pin) = try await pair()
        for (index, mode) in [PCMode.control, .text].enumerated() {
            let ready = test.expectation(description: "No-display state received")
            var authorized = false
            let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                      mode: mode, pair: false) { event in
                switch event {
                case .features(let features):
                    authorized = features.macOS && features.input && !features.files
                case .controlsReady:
                    XCTAssertTrue(authorized)
                    ready.fulfill()
                case .metrics(let m):
                    XCTAssertNil(m.requestedRate)
                    XCTAssertEqual(m.mediaReceived, 0)
                    XCTAssertEqual(m.frames, 0)
                case .closed(let reason): XCTFail(reason)
                default: XCTFail("Unexpected event for a controller")
                }
            }
            client.start()
            defer { client.stop() }
            client.input(.text("before ready"))
            await test.fulfillment(of: [ready], timeout: 5)
            if mode == .control {
                client.input(.relative(12, -8))
                client.input(.scroll(120, 0))
                client.input(.key(65, true))
                client.input(.button(1, true))
                client.input(.text("控制😀"))
            } else { client.input(.text("纯文字🙂\n")) }
            try await waitForHost("delivered-\(index + 1)")
            client.stop()
            try await waitForHost("released-\(index + 1)")
        }
    }

    private func waitForHost(_ name: String) async throws {
        let file = folder.appendingPathComponent(name)
        for _ in 0..<200 {
            if FileManager.default.fileExists(atPath: file.path) { return }
            try await Task.sleep(nanoseconds: 20_000_000)
        }
        XCTFail("Missing synthetic host marker \(name)")
    }
}
