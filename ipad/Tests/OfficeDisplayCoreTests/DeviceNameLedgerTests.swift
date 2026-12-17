import CryptoKit
import XCTest
@testable import OfficeDisplayCore

final class DeviceNameLedgerTests: XCTestCase {
    private typealias Ledger = DeviceNameLedger
    private typealias Name = DeviceNameV1
    private let a = Curve25519.Signing.PrivateKey()
    private let b = Curve25519.Signing.PrivateKey()
    private let c = Curve25519.Signing.PrivateKey()
    private let d = Curve25519.Signing.PrivateKey()
    private let now: Int64 = 1_750_000_000_000

    private func id(_ key: Curve25519.Signing.PrivateKey) -> String { key.publicKey.rawRepresentation.hex }
    private let pc = "pc:" + String(repeating: "1", count: 64)
    private let host = "host:" + String(repeating: "2", count: 64)
    private let other = "host:" + String(repeating: "3", count: 64)

    func testOlderWindowsOfflineEditKeepsItsTimeAfterBindingAndLateDenialCannotRollback() throws {
        var db = Ledger()
        try db.rename(host, to: "  工作室  ", now: now, signer: a)
        let encoded = try JSONEncoder().encode(db)
        db = try JSONDecoder().decode(Ledger.self, from: encoded)
        XCTAssertEqual(db.profile(host).name, "工作室")
        XCTAssertTrue(db.profile(host).pending)
        try db.bind(host, node: id(b), signer: a)
        let first = try XCTUnwrap(db.offer(host, trusted: [host: true], now: now + 6000))
        XCTAssertEqual(first.at, now)
        try first.check(target: id(b), now: now + 6000)
        XCTAssertThrowsError(try db.bind(host, node: id(d), signer: a))
        try db.rename(host, to: "新名称", now: now - 1, signer: a)
        let later = try XCTUnwrap(db.offer(host, trusted: [host: true], now: now))
        XCTAssertEqual(later.at, now + 1)
        db.reconcile(host, actual: nil, offered: first)
        XCTAssertEqual(db.profile(host).name, "新名称")
        let accepted = try Name.Edit.sign("办公桌", for: id(b), at: now - 300, using: b)
        db.reconcile(host, actual: accepted, offered: later)
        XCTAssertEqual(db.profile(host).name, "办公桌")
        XCTAssertFalse(db.profile(host).pending)
        XCTAssertTrue(db.profile(host).denied)
        try db.rename(host, to: "待确认", now: now + 5, signer: a)
        let last = try XCTUnwrap(db.offer(host, trusted: [host: true], now: now + 5))
        db.reconcile(host, actual: last, offered: last)
        XCTAssertFalse(db.profile(host).denied)
        XCTAssertFalse(db.profile(host).pending)
    }

    func testHostAndControllerForSameNameKeyKeepOneEditButSeparateOptIns() throws {
        var db = Ledger()
        try db.bind(host, node: id(b), signer: a)
        try db.bind(pc, node: id(b), signer: a)
        db.setShare(host, enabled: true)
        try db.setAlias(host, "夜间")
        try db.rename(pc, to: "工作室", now: now, signer: a)
        XCTAssertEqual(db.profile(host).name, db.profile(pc).name)
        XCTAssertEqual(db.profile(host).alias, "夜间")
        XCTAssertFalse(db.profile(pc).share)
        let before = db.profile(pc).name
        db.forget(host)
        XCTAssertEqual(db.profile(pc).name, before)
        XCTAssertNil(db.profile(host).name)
        XCTAssertFalse(db.profile(host).share)
        XCTAssertNil(db.node(host))
    }

    func testForwardedOfflineEditRequiresTheOriginalAuthorAndCurrentGrant() throws {
        var db = Ledger()
        try db.bind(host, node: id(c), signer: a)
        try db.bind(pc, node: id(b), signer: a)
        try db.rename(Ledger.local, to: "旧名称", now: now - 1000, signer: a)
        let edit = try Name.Edit.sign("办公桌", for: id(a), at: now, using: b)
        for (access, allows) in [([host: true], true), ([host: true, pc: false], true),
                                ([host: true, pc: true], false)] {
            try db.acceptLocal(edit, selfNode: id(a), trusted: access, allowRename: allows, now: now + 1)
            XCTAssertEqual(db.profile(Ledger.local).name, "旧名称")
        }
        try db.acceptLocal(edit, selfNode: id(a), trusted: [host: true, pc: true], allowRename: true, now: now + 1)
        XCTAssertEqual(db.profile(Ledger.local).name, "办公桌")
        XCTAssertEqual(db.own, edit)
        db.forget(pc)
        let changed = try Name.Edit.sign("不能采用", for: id(a), at: now + 1, using: b)
        try db.acceptLocal(changed, selfNode: id(a), trusted: [host: true], allowRename: true, now: now + 2)
        XCTAssertEqual(db.own, edit)
    }

    func testReplaceOptOutExpiryAliasAndHopLimitsNeverPromoteHints() throws {
        var db = Ledger()
        try db.bind(host, node: id(b), signer: a)
        try db.bind(other, node: id(c), signer: a)
        let grants = [host: true, other: true]
        let edit = try Name.Edit.sign("客厅", for: id(d), at: now - 6000, using: d)
        let ip = "10.10.0.4"
        let card = Name.Card(node: id(d), ip: ip, kind: "newmodel", host: false, age: 15, hops: 1, edit: edit)
        db.setShare(host, enabled: true)
        db.record(host, ip: "10.10.0.2", kind: "pc", host: true, shared: false, cards: [], now: now)
        XCTAssertTrue(db.outgoing(excluding: [id(a), id(c)], trusted: grants, now: now).isEmpty)
        db.record(host, ip: "10.10.0.2", kind: "pc", host: true, shared: true, cards: [card], now: now)
        XCTAssertTrue(db.hints(trusted: [other: true], now: now).isEmpty)
        let rows = db.hints(trusted: grants, now: now)
        XCTAssertEqual(rows.count, 1)
        let row = try XCTUnwrap(rows.first)
        XCTAssertEqual(row.name, "客厅")
        XCTAssertFalse(row.host)
        XCTAssertNil(row.kind)
        XCTAssertThrowsError(try db.use(row, trusted: grants, now: now))
        try db.setAlias(row, "不转交", trusted: grants, now: now)
        let out = db.outgoing(excluding: [id(a), id(c)], trusted: grants, now: now + 1001)
        XCTAssertEqual(out.count, 2)
        let relay = try XCTUnwrap(out.first { $0.node == self.id(self.d) })
        XCTAssertEqual(relay.hops, 2)
        XCTAssertEqual(relay.age, 17)
        XCTAssertEqual(relay.edit, edit)
        XCTAssertFalse(String(decoding: try JSONEncoder().encode(out), as: UTF8.self).contains("不转交"))
        let third = Name.Card(node: id(d), ip: ip, kind: "pc", host: true, age: 15, hops: 2, edit: edit)
        db.record(host, ip: "10.10.0.2", kind: "pc", host: true, shared: true, cards: [third], now: now)
        XCTAssertEqual(db.outgoing(excluding: [id(a), id(c)], trusted: grants, now: now).count, 1)
        let fresh = try XCTUnwrap(db.hints(trusted: grants, now: now).first)
        XCTAssertEqual(try db.use(fresh, trusted: grants, now: now), ip)
        XCTAssertEqual(fresh.alias, "不转交")
        for term in ["", "不转交", "客厅", "Windows", "电脑", ip] {
            XCTAssertTrue(fresh.matches(term), "Search failed for \(term)")
        }
        XCTAssertFalse(fresh.matches("另一台电脑"))
        XCTAssertTrue(db.hints(trusted: grants, now: now + 604_800_000).isEmpty)
        XCTAssertThrowsError(try db.use(fresh, trusted: grants, now: now + 604_800_000))
        db.record(host, ip: "10.10.0.2", kind: "pc", host: true, shared: true, cards: [], now: now)
        XCTAssertTrue(db.hints(trusted: grants, now: now).isEmpty)
        XCTAssertThrowsError(try db.use(fresh, trusted: grants, now: now))
        db.record(host, ip: "10.10.0.2", kind: "pc", host: true, shared: true, cards: [card], now: now)
        db.setShare(host, enabled: false)
        XCTAssertTrue(db.hints(trusted: grants, now: now).isEmpty)
        XCTAssertTrue(db.outgoing(excluding: [id(a), id(c)], trusted: grants, now: now).isEmpty)
    }
}
