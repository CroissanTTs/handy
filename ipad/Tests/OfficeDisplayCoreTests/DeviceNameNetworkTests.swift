import CryptoKit
import Foundation
import Network
import XCTest
@testable import OfficeDisplayCore

final class DeviceNameNetworkTests: XCTestCase {
    private let loopback = "127.0.0.1"
    private typealias Book = PCDeviceNames

    private func makeBook(_ kind: PCDeviceKind, pin: String? = nil,
                          identity: Curve25519.Signing.PrivateKey? = nil,
                          signer: Curve25519.Signing.PrivateKey = .init()) -> Book {
        Book(kind: kind, load: { nil }, save: { _ in }, signingKey: { signer },
             pin: { $0 == "127.0.0.1" ? pin : nil }, identity: { identity?.rawRepresentation })
    }

    @MainActor
    private func waitFor(_ book: Book, _ predicate: (Book.Snapshot) -> Bool) async throws {
        for _ in 0..<200 {
            if try await predicate(book.snapshot()) { return }
            try await Task.sleep(nanoseconds: 25_000_000)
        }
        XCTFail("Name exchange did not complete")
        throw TransferError.timeout
    }

    @MainActor
    func testPythonNameExchange() async throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HANDY_DEVICE_NAMES_FIXTURE"] == "1", let source = env["HANDY_NAMES_ROLE"],
              ["desktop", "controller", "files"].contains(source) else {
            throw XCTSkip("Requires a reviewed Windows name channel on loopback")
        }
        let (port, key, pin) = try await AppleLoopbackPeer.external(self).pair()
        let kind = PCDeviceKind(rawValue: env["HANDY_PC_CLIENT_KIND"] ?? "mac") ?? .mac
        let book = makeBook(kind, pin: pin, identity: key)
        let target = Book.Target.host(loopback)
        try await book.update(.local, name: "苹果样例")
        try await book.update(target, alias: "不应向外发出", share: true)
        var count = 0
        var active: PCConnection?
        defer { active?.stop() }
        if source == "files" {
            let page = PCFiles(host: loopback, pin: pin, identity: key, port: port, deviceNames: book)
            _ = try await page.list()
            _ = try await page.list()
        } else {
            let mode: PCMode = source == "controller" ? .control : .desktop
            let session = PCConnection(host: loopback, port: port, pin: pin, identity: key, mode: mode,
                                       pair: false, deviceKind: kind, deviceNames: book) { event in
                switch event {
                case .frame, .controlsReady: count += 1
                case .closed(let reason): XCTFail(reason)
                default: break
                }
            }
            active = session
            session.start()
        }
        try await waitFor(book) { $0.hosts[self.loopback]?.name == "接收端样例" }
        let snapshot = try await book.snapshot()
        XCTAssertEqual(snapshot.hosts[loopback]?.alias, "不应向外发出")
        XCTAssertEqual(snapshot.hosts[loopback]?.mutual, true)
        if source != "files" {
            XCTAssertGreaterThan(count, 0)
            try await book.update(target, name: "已核对的名称")
            try await waitFor(book) { $0.hosts[self.loopback]?.pending == false }
            let response = try await book.snapshot()
            XCTAssertEqual(response.hosts[loopback]?.name, "已核对的名称")
            XCTAssertEqual(response.hosts[loopback]?.denied, false)
        }
        for _ in 0..<200 {
            if await book.exchanging.isEmpty { return }
            try await Task.sleep(nanoseconds: 10_000_000)
        }
        XCTFail("Name connection did not finish")
    }

    @MainActor
    func testPythonGuest() async throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HANDY_GUEST_FIXTURE"] == "1", let role = env["HANDY_GUEST_ROLE"],
              ["view", "control", "files"].contains(role) else {
            throw XCTSkip("Requires a reviewed Windows guest listener on loopback")
        }
        // Ordinary request narrowed by a temporary host. An older host
        // omits the marker and keeps the old signed name on later channels.
        let visitor = env["HANDY_PC_RC9_FIXTURE"] == "1"
        let (port, key, pin) = try await AppleLoopbackPeer.external(self).pair(expectTemporary: visitor)
        if role == "files" {
            let client = PCFiles(host: loopback, pin: pin, identity: key, port: port, visitor: visitor)
            for _ in 0..<2 {
                let listing = try await client.browse(nil)
                XCTAssertFalse(listing.device)
                XCTAssertFalse(listing.writable)
                XCTAssertTrue(listing.page.entries.isEmpty)
            }
            return
        }
        let first = expectation(description: "First video frame from limited guest session")
        var received = false, announced = false
        let session = PCConnection(host: loopback, port: port, pin: pin, identity: key,
                                   mode: role == "view" ? .view : .desktop, pair: false, guestPair: visitor) { event in
            switch event {
            case .features(let scope):
                announced = true
                XCTAssertTrue(scope.splitDesktop)
                XCTAssertEqual(scope.input, role == "control")
                XCTAssertEqual(scope.splitInput, role == "control")
                XCTAssertFalse(scope.files)
                XCTAssertFalse(scope.clipboard)
            case .frame where !received:
                XCTAssertTrue(announced)
                received = true
                first.fulfill()
            case .reconnecting, .restored, .closed:
                XCTFail("Guest unexpectedly ended or retried")
            default: break
            }
        }
        defer { session.stop() }
        session.start()
        await fulfillment(of: [first], timeout: 12)
        // Leave time for the primary video ACK. No synthetic input is injected.
        try await Task.sleep(nanoseconds: 120_000_000)
    }

    #if os(macOS)
    @MainActor
    private func review(_ host: MacReceiver?, id: UUID, code: String, in folder: URL) {
        Task { @MainActor [weak host] in
            let file = folder.appendingPathComponent("synthetic-check")
            for _ in 0..<200 {
                if (try? String(contentsOf: file, encoding: .utf8)) == code {
                    host?.decide(id, allow: true)
                    return
                }
                try await Task.sleep(nanoseconds: 20_000_000)
            }
            XCTFail("Missing synthetic authorization")
        }
    }

    @MainActor
    func testPythonToMacNames() async throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HANDY_DEVICE_NAMES_FIXTURE"] == "1", let path = env["HANDY_NAMES_HOST_DIR"] else {
            throw XCTSkip("Requires a Windows controller on loopback")
        }
        let folder = URL(fileURLWithPath: path)
        let book = makeBook(.mac)
        try await book.update(.local, name: "合成接收器")
        let ended = expectation(description: "One authenticated synthetic controller")
        var sessions = 0, reviews = 0
        weak var reference: MacReceiver?
        let server = try MacReceiver(identity: .init(), loopback: true, allowDisplay: false, allowInput: true,
                                     controllerSize: { (128, 64) }, deviceKind: .mac, deviceNames: book,
                                     capture: { XCTFail("No desktop"); throw CancellationError() },
                                     input: { if $0 != nil { XCTFail("Unexpected input") } }) { event in
            switch event {
            case .listening(let port):
                do {
                    try String(port).write(to: folder.appendingPathComponent("port"), atomically: true, encoding: .utf8)
                } catch {
                    XCTFail("Cannot publish loopback port")
                }
            case .review(let id, _, let check):
                reviews += 1
                self.review(reference, id: id, code: check, in: folder)
            case .controlling: sessions += 1
            case .disconnected where sessions > 0: ended.fulfill()
            case .failed, .sharing: XCTFail("Unexpected listener state")
            default: break
            }
        }
        reference = server
        server.start()
        defer { server.stop() }
        await fulfillment(of: [ended], timeout: 18)
        XCTAssertEqual(sessions, 1)
        XCTAssertEqual(reviews, 1)
        let snapshot = try await book.snapshot()
        XCTAssertEqual(snapshot.local.name, "接收器新名称")
        XCTAssertEqual(snapshot.visitors.values.first?.name, "控制端样例")
        // The Windows harness checks a fresh name socket after desktop teardown.
        let release = folder.appendingPathComponent("released")
        try Data().write(to: release)
        for _ in 0..<250 {
            if FileManager.default.fileExists(atPath: folder.appendingPathComponent("done").path) { return }
            try await Task.sleep(nanoseconds: 20_000_000)
        }
        XCTFail("No post-disconnect check")
    }
    #endif
}
