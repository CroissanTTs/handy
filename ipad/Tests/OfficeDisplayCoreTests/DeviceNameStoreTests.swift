import CryptoKit
import Foundation
import XCTest
@testable import OfficeDisplayCore

final class DeviceNameStoreTests: XCTestCase {
    private typealias Book = PCDeviceNames
    private let address = "10.0.0.2", alternate = "10.0.0.3"
    private let pin = String(repeating: "b", count: 64)
    private let pc = String(repeating: "c", count: 64)

    final class Memory: @unchecked Sendable {
        private let lock = NSLock()
        let key = Curve25519.Signing.PrivateKey()
        let identity = Curve25519.Signing.PrivateKey()
        var data: Data?
        var pins = [String: String]()
        var reads = 0
        func book() -> PCDeviceNames {
            PCDeviceNames(kind: .ipad, load: { self.data }, save: { self.data = $0 },
                          signingKey: { self.lock.withLock { self.reads += 1; return self.key } },
                          pin: { host in self.lock.withLock { self.reads += 1; return self.pins[host] } },
                          identity: { self.identity.rawRepresentation })
        }
    }

    func testColdStartListAndEditingCannotDialAndOnlyEditsUseCredentials() async throws {
        let memory = Memory()
        let names = memory.book()
        memory.pins = [address: pin, alternate: pin]
        let cold = try await names.snapshot()
        XCTAssertNil(cold.local.name)
        XCTAssertTrue(cold.hosts.isEmpty)
        XCTAssertEqual(memory.reads, 0)
        try await names.update(.local, name: "  平板  ")
        try await names.update(.host(address), name: "工作室", alias: "我的", share: true)
        try await names.update(.host(alternate), alias: "也是它")
        let n = memory.reads
        let warm = try await memory.book().snapshot()
        XCTAssertEqual(memory.reads, n)
        XCTAssertEqual(warm.local.name, "平板")
        XCTAssertEqual(warm.hosts[address]?.name, "工作室")
        XCTAssertEqual(warm.hosts[address], warm.hosts[alternate])
        XCTAssertEqual(warm.hosts[address]?.alias, "也是它")
        XCTAssertEqual(warm.hosts[address]?.pending, true)
        XCTAssertEqual(warm.hosts[address]?.share, true)
        XCTAssertEqual(warm.hosts[address]?.mutual, false)
        let bytes = try XCTUnwrap(memory.data)
        XCTAssertNil(bytes.range(of: memory.key.rawRepresentation))
        XCTAssertNil(bytes.range(of: memory.identity.rawRepresentation))
        memory.pins[address] = nil
        try await names.forgot(address)
        let one = try await names.snapshot()
        XCTAssertNil(one.hosts[address])
        XCTAssertEqual(one.hosts[alternate]?.name, "工作室")
        memory.pins[alternate] = nil
        try await names.forgot(alternate)
        let none = try await names.snapshot()
        XCTAssertTrue(none.hosts.isEmpty)
        XCTAssertEqual(none.local.name, "平板")
        do {
            try await names.update(.host(alternate), name: "不能改")
            XCTFail("No pin")
        } catch {}
    }

    func testUnrelatedSavedHostsDoNotAddCredentialReadsOnEveryNamePacket() async throws {
        let memory = Memory(), names = memory.book()
        let otherPin = String(repeating: "a", count: 64)
        let key = "host:" + pin, other = "host:" + otherPin
        memory.pins = [address: pin, alternate: otherPin]
        var db = DeviceNameLedger()
        db.remember(address, as: key)
        db.remember(alternate, as: other)
        try db.bind(key, node: pc, signer: memory.key)
        try db.bind(other, node: otherPin, signer: memory.key)
        let initial = await names.grants(db)
        XCTAssertTrue(initial.isEmpty)
        XCTAssertEqual(memory.reads, 0)

        db.setShare(key, enabled: true)
        let oneWay = await names.grants(db)
        XCTAssertTrue(oneWay.isEmpty)
        XCTAssertEqual(memory.reads, 0)
        db.record(key, ip: address, kind: "windows", host: true, shared: true, cards: [], now: 1)
        let mutual = await names.grants(db)
        XCTAssertEqual(mutual, [key: true])
        XCTAssertEqual(memory.reads, 1)
        memory.pins[address] = nil
        let revoked = await names.grants(db)
        XCTAssertTrue(revoked.isEmpty)
        XCTAssertEqual(memory.reads, 2)

        let none = await names.grants(db, for: .author(nil))
        XCTAssertTrue(none.isEmpty)
        let excluded = await names.grants(db, for: .author(otherPin), excluding: other)
        XCTAssertTrue(excluded.isEmpty)
        XCTAssertEqual(memory.reads, 2)
        let author = await names.grants(db, for: .author(otherPin))
        XCTAssertEqual(author, [other: true])
        XCTAssertEqual(memory.reads, 3)
        memory.pins[alternate] = pin
        let changed = await names.grants(db, for: .author(otherPin))
        XCTAssertTrue(changed.isEmpty)
        XCTAssertEqual(memory.reads, 4)
    }

    func testClosingVisitorSessionRemovesItsAccessAndDoesNotRestoreItOnRestart() async throws {
        let memory = Memory(), target = Book.Target.visitor(pc)
        let names = memory.book()
        do {
            try await names.update(target, name: "未知")
            XCTFail("Not yet approved")
        } catch {}
        let grant = try names.admit(pc, control: false)
        try await names.update(target, name: "来访电脑", share: true)
        let open = try await names.snapshot()
        XCTAssertEqual(open.visitors[pc]?.name, "来访电脑")
        let afterRestart = try await memory.book().snapshot()
        XCTAssertNil(afterRestart.visitors[pc])
        names.revoke(grant)
        do {
            try await names.update(target, alias: "失效")
            XCTFail("Grant ended")
        } catch {}
        let closed = try await names.snapshot()
        XCTAssertNil(closed.visitors[pc])
    }

    func testDiscardAnOutdatedEditorAndRejectACorruptBookWithoutOverwritingIt() async throws {
        let memory = Memory()
        let names = memory.book()
        try await names.update(.local, name: "旧设备")
        let old = try await names.snapshot()
        try await names.update(.local, name: "新设备", expected: old.local)
        do {
            try await names.update(.local, name: "陈旧窗口", expected: old.local)
            XCTFail("Stale edit")
        } catch {}
        let current = try await names.snapshot()
        XCTAssertEqual(current.local.name, "新设备")
        memory.data = Data([1, 2, 3])
        do {
            try await memory.book().update(.local, name: "忽略错误")
            XCTFail("Corrupt input")
        } catch {}
        XCTAssertEqual(memory.data, Data([1, 2, 3]))
    }
}
