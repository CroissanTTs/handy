#if os(macOS)
import CryptoKit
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

    private func fixture(folder: URL?, display: Bool) async throws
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
                                     capture: { XCTFail("Unexpected capture"); throw CancellationError() },
                                     input: { if $0 != nil { XCTFail("Unexpected input") } }) { event in
            switch event {
            case .listening(let value): port = value; ready.fulfill()
            case .review(let id, _, let code): review = (id, code); match()
            case .failed, .sharing: XCTFail("Unexpected listener event")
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
