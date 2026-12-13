#if os(macOS)
import CryptoKit
import Network
import XCTest
@testable import OfficeDisplayCore

/// Only binds the loopback interface on a system-assigned port. No screen or system input paths.
@MainActor
final class TransferPermissionTests: XCTestCase {
    func testFileOnlyRejectsDesktopAndRevokesConnections() async throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        let (receiver, client, key, port, pin) = try await fixture(folder: folder, display: false)
        defer { receiver.stop() }
        let page = try await client.list()
        XCTAssertTrue(page.entries.isEmpty)
        let denied = expectation(description: "No desktop access in file-only mode")
        let desktop = PCSession(identity: key, mode: .desktop, pair: false) { event in
            guard case .closed(let reason) = event else { return XCTFail("unexpected desktop event") }
            XCTAssertTrue(reason.contains("未授权"))
            denied.fulfill()
        }
        desktop.start(host: "127.0.0.1", pin: pin, port: port)
        await fulfillment(of: [denied], timeout: 4)
        withExtendedLifetime(desktop) {}
        let bytes = Data(repeating: 0x5a, count: 8192)
        let file = folder.appendingPathComponent("data.bin")
        try bytes.write(to: file)
        let name = try await client.download("data.bin", to: folder)
        XCTAssertEqual(name, "data (1).bin")
        XCTAssertEqual(try Data(contentsOf: folder.appendingPathComponent(name)), bytes)
        receiver.stop()
        do { _ = try await client.list(); XCTFail("Listener was not stopped") }
        catch { XCTAssertFalse(error is CancellationError) }
    }

    func testScreenOnlyRejectsFileChannel() async throws {
        let (receiver, client, _, _, _) = try await fixture(folder: nil, display: true)
        defer { receiver.stop() }
        do { _ = try await client.list(); XCTFail("Missing explicit folder permission") }
        catch TransferError.permission {}
    }

    func testReadOnlyViewerSurvivesConfigurationAndRefusesInput() async throws {
        let pattern = SyntheticDesktop()
        var count = 0
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, capture: {
            count += 1
            return try pattern.capture()
        })
        defer { receiver.stop() }
        let queue = DispatchQueue(label: "test.macos.readOnly")
        let link = PCTransport.client(host: "127.0.0.1", port: try XCTUnwrap(NWEndpoint.Port(rawValue: port)),
                                      pin: pin, queue: queue) { XCTAssertEqual($0, pin) }
        let transport = PCStream(link)
        link.start(queue: queue)
        defer { link.cancel() }
        func message(_ type: String) async throws -> [String: Any] {
            let data = try await transport.json(timeout: 3)
            let value = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
            XCTAssertEqual(value["type"] as? String, type)
            return value
        }
        let hello = try await message("hello")
        let proof = try PCProof(identity: key, host: pin, nonce: XCTUnwrap(hello["nonce"] as? String),
                                channel: .desktop, name: "Handy Loopback")
        try await transport.send(OfficeWire.jsonPacket(proof))
        try await transport.send(OfficeWire.displayConfiguration(rateKbps: 4096))
        let ready = try await message("ready")
        XCTAssertEqual(ready["platform"] as? String, "macos")
        XCTAssertEqual(ready["capabilities"] as? [String], [])
        XCTAssertEqual(ready["fps_limit"] as? Int, 24)
        let state = try await message("state")
        XCTAssertEqual(state["adapted"] as? Bool, false)
        let decoder = PCDecoder()
        var times = [TimeInterval]()
        for sequence in 1...13 {
            let header = try OfficeWire.header(await transport.read(5, timeout: 3))
            let body = try await transport.read(header.payloadBytes, timeout: 3)
            let frame = try XCTUnwrap(decoder.decode(header.kind, body))
            XCTAssertEqual(frame.sequence, UInt32(sequence))
            XCTAssertEqual(frame.image.width, 960)
            XCTAssertEqual(frame.image.height, 540)
            if sequence == 1 {
                try await transport.message(["type": "key", "code": 65, "down": true])
                try await transport.message(["type": "pointer_button", "x": 1, "y": 2, "button": 1, "down": true])
                try await transport.message(["type": "text", "text": "仅查看"])
                try await transport.message(["type": "config", "role": "display", "display": true,
                    "width": 1440, "height": 900, "strategy": "video", "adapt": true, "video": true,
                    "rate_kbps": 512, "display_target": "viewport"])
                try await transport.message(["type": "video_error"])
                try await Task.sleep(nanoseconds: 180_000_000)
                XCTAssertEqual(count, 1, "No capture may start before presentation ACK")
            }
            times.append(ProcessInfo.processInfo.systemUptime)
            if sequence.isMultiple(of: 4) {
                _ = try await message("ping")
                try await transport.message(["type": "pong"])
            }
            if sequence != 13 { try await transport.message(["type": "ack", "sequence": sequence]) }
        }
        let elapsed = times[12] - times[1]
        print("Synthetic TLS loopback 960x540, 11 intervals in \(Int(elapsed * 1000)) ms, decoded before ACK")
        XCTAssertGreaterThan(elapsed, 0.35)
        XCTAssertEqual(count, 13)
        try await transport.message(["type": "stop"])
    }

    private func fixture(folder: URL?, display: Bool, capture: MacReceiver.Capture? = nil) async throws
        -> (MacReceiver, PCFiles, Curve25519.Signing.PrivateKey, UInt16, String) {
        let identity = try MacHostIdentity()
        let key = Curve25519.Signing.PrivateKey()
        let ready = expectation(description: "Loopback listener ready")
        let paired = expectation(description: "Synthetic approval")
        var port: UInt16?
        var review: (UUID, String)?
        var check: String?
        weak var accepting: MacReceiver?
        func match() {
            if let review, let check, review.1 == check { accepting?.decide(review.0, allow: true) }
        }
        let server = try MacReceiver(identity: identity, loopback: true, sharedFolder: folder, allowDisplay: display,
                                     capture: capture ?? { XCTFail("Unexpected capture"); throw CancellationError() },
                                     input: { if $0 != nil { XCTFail("Unexpected input") } }) { event in
            switch event {
            case .listening(let value): port = value; ready.fulfill()
            case .review(let id, _, let code): review = (id, code); match()
            case .failed: XCTFail("Unexpected listener failure")
            case .sharing where capture == nil: XCTFail("Unexpected sharing")
            default: break
            }
        }
        accepting = server
        server.start()
        await fulfillment(of: [ready], timeout: 4)
        let endpoint = try XCTUnwrap(port)
        let pair = PCSession(identity: key, mode: .desktop, pair: true) { event in
            DispatchQueue.main.async {
                if case .check(let code) = event { check = code; match() }
                if case .paired(let pin) = event { XCTAssertEqual(identity.fingerprint, pin); paired.fulfill() }
            }
        }
        pair.start(host: "127.0.0.1", pin: identity.fingerprint, port: endpoint)
        await fulfillment(of: [paired], timeout: 5)
        withExtendedLifetime(pair) {}
        let client = PCFiles(host: "127.0.0.1", pin: identity.fingerprint, identity: key, port: endpoint)
        return (server, client, key, endpoint, identity.fingerprint)
    }
}
#endif
