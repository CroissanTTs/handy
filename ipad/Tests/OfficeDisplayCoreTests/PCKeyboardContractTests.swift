import XCTest
@testable import OfficeDisplayCore

/// Pure in-memory replays. No window, device, network, clipboard or native input APIs.
final class PCKeyboardContractTests: XCTestCase {
    private struct Wire: Decodable, Equatable {
        let type: String
        let code: Int?
        let down: Bool?
        let text: String?
    }

    private struct Packet: Decodable, Equatable { let vk, scan, flags: Int }

    private struct Row: Decodable {
        let id: String
        let wire: [Wire]
        let mac_keycodes: [UInt16]?
        let win_input: [Packet]?
    }

    private struct Fixture: Decodable {
        let schema: Int
        let windows_to_mac, apple_to_windows: [Row]
    }

    private func load(_ file: String) throws -> Data {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        return try Data(contentsOf: root.appendingPathComponent("docs/protocol/" + file))
    }

    private func fixture() throws -> Fixture {
        let data = try load("pc-v3-keys.json")
        let doc = try JSONDecoder().decode(Fixture.self, from: data)
        XCTAssertEqual(doc.schema, 1)
        XCTAssertEqual(doc.windows_to_mac.count, 14)
        XCTAssertEqual(doc.apple_to_windows.count, 10)
        XCTAssertEqual(Set((doc.windows_to_mac + doc.apple_to_windows).map(\.id)).count, 24)
        return doc
    }

    // Windows RC 19 extends the original table without changing earlier positions. Keep this independent
    // of the Swift mapping used by both the controller and receiver.
    private func positions() throws -> [(wire: Int, key: UInt16)] {
        struct Table: Decodable {
            let schema: Int
            let columns: [String]
            let positions: [[Int]]
        }
        let table = try JSONDecoder().decode(Table.self, from: load("pc-physical-keys-v2.json"))
        XCTAssertEqual(table.schema, 2)
        XCTAssertEqual(table.columns, ["wire", "mac_keycode"])
        XCTAssertEqual(table.positions.count, 104)
        let rows = try table.positions.map { row -> (Int, UInt16) in
            guard row.count == 2 else { throw CocoaError(.fileReadCorruptFile) }
            return (row[0], try XCTUnwrap(UInt16(exactly: row[1])))
        }
        XCTAssertEqual(Set(rows.map { $0.0 }).count, rows.count)
        XCTAssertEqual(Set(rows.map { $0.1 }).count, rows.count)
        return rows
    }

    func testPhysicalPositionsMatchWindowsAndMobile() throws {
        let rows = try positions()
        let supported = (UInt16(0)...127).filter(PCKeyLayout.supports)
        XCTAssertEqual(rows.map { $0.key }.sorted(), supported)
        var receiver = MacKeyState()
        for (wire, key) in rows {
            XCTAssertEqual(physical([key]), PCKeys.chord([wire]))
            XCTAssertEqual(receiver.apply(code: wire, down: true)?.key, key)
            XCTAssertEqual(receiver.apply(code: wire, down: false)?.key, key)
        }
        XCTAssertTrue(receiver.release().isEmpty)

        // Include standalone Command taps which are deferred until key-up.
        var mobile = PCHardwareKeyboard(command: .system)
        var taps = [Int]()
        for usage in 0...255 where mobile.captures(usage) {
            let events = mobile.press(usage) + mobile.lift(usage)
            guard case let .key(code, true)? = events.first else {
                return XCTFail("No down for HID usage \(usage)")
            }
            XCTAssertEqual(events, PCKeys.chord([code]), "HID usage \(usage)")
            taps.append(code)
        }
        XCTAssertEqual(taps.sorted(), rows.map { $0.wire }.sorted())
        XCTAssertTrue(mobile.release().isEmpty)
    }

    func testKeypadAndMainRowStayDistinctDuringRemapAndRelease() {
        var keyboard = PCKeyboard()
        for (key, code) in [(UInt16(18), 0x102), (83, 0x14f), (36, 0x11c), (76, 0x19c),
                            (44, 0x135), (75, 0x1b5), (65, 0x153), (69, 0x14e)] {
            XCTAssertEqual(keyboard.change(key, down: true), [.key(code, true)])
        }
        XCTAssertEqual(keyboard.release(), [0x14e, 0x153, 0x1b5, 0x135, 0x19c, 0x11c, 0x14f, 0x102]
            .map { PCInput.key($0, false) })
        XCTAssertTrue(keyboard.release().isEmpty)
        XCTAssertEqual(Set(PCKeys.keypad).count, 17)
        for (vk, scan) in [(96, 0x152), (97, 0x14f), (105, 0x149), (106, 0x137), (107, 0x14e),
                           (109, 0x14a), (110, 0x153), (111, 0x1b5), (144, 0x1c5), (45, 0x1d2)] {
            XCTAssertEqual(PCKeys.macKey(vk), PCKeys.macKey(scan))
        }
        var caps = MacKeyState()
        XCTAssertNotNil(caps.apply(code: 0x13a, down: true))
        XCTAssertNil(caps.apply(code: 20, down: true))
        XCTAssertNotNil(caps.apply(code: 20, down: false))
        XCTAssertEqual(caps.apply(code: 0x11e, down: true)?.capsLock, true)
        XCTAssertEqual(caps.apply(code: 0x14f, down: true)?.capsLock, false)
        _ = caps.release()
        XCTAssertEqual(caps.apply(code: 0x11e, down: true)?.capsLock, false)
    }

    func testCapsFlagRepeatsLocalCompositionAndMappedTargets() {
        var keyboard = PCKeyboard()
        XCTAssertEqual(keyboard.capsChanged(true), PCKeys.chord([0x13a]))
        XCTAssertTrue(keyboard.capsChanged(true).isEmpty)
        XCTAssertEqual(keyboard.capsChanged(false), PCKeys.chord([0x13a]))
        XCTAssertTrue(keyboard.capsChanged(true, forward: false).isEmpty)
        XCTAssertTrue(keyboard.capsChanged(true).isEmpty)
        XCTAssertTrue(keyboard.release().isEmpty)
        XCTAssertEqual(keyboard.capsChanged(true), PCKeys.chord([0x13a]))
        var layout = PCKeyLayout()
        layout[57] = 83
        var mapped = PCKeyboard(layout: layout)
        XCTAssertEqual(mapped.capsChanged(false), PCKeys.chord([0x14f]))
        XCTAssertTrue(mapped.release().isEmpty)
    }

    func testRegionalMacPositionsAreDistinctFromThe104KeyContract() {
        var keys = MacKeyState()
        for (native, wire): (UInt16, Int) in [(10, 0x156), (93, 0x17d), (94, 0x173), (102, 0x17b), (104, 0x179)] {
            XCTAssertFalse(PCKeyLayout.supports(native))
            XCTAssertEqual(PCKeys.regionalCode(native), wire)
            XCTAssertNil(PCKeys.macKey(wire))
            XCTAssertEqual(PCKeys.receivedMacKey(wire), native)
            XCTAssertFalse(PCKeys.legacyMacSupports(wire))
            XCTAssertEqual(keys.apply(code: wire, down: true)?.key, native)
            XCTAssertNil(keys.apply(code: wire, down: true))
            XCTAssertEqual(keys.release().map(\.key), [native])
        }
    }

    func testNegotiatedKeyboardCannotGrantInputOrReplaceAWindowsLayout() throws {
        let extras = ["input", "input-v1", PCKeys.fullCapability, PCKeys.regionalCapability]
        XCTAssertTrue(try PCFeatures(platform: "macos", capabilities: extras, splitMode: .desktop).regionalMacKeyboard)
        XCTAssertFalse(try PCFeatures(platform: "macos", capabilities: extras, splitMode: .view).regionalMacKeyboard)
        XCTAssertFalse(try PCFeatures(platform: "windows", capabilities: extras, splitMode: .desktop).regionalMacKeyboard)
        for missing in extras {
            let subset = extras.filter { $0 != missing }
            XCTAssertFalse(try PCFeatures(platform: "macos", capabilities: subset, splitMode: .desktop).regionalMacKeyboard)
        }
        let cap = PCKeys.fullCapability
        let invalid = try PCFeatures(platform: "macos", capabilities: [cap], splitMode: .desktop)
        XCTAssertFalse(invalid.input)
        let old = try PCFeatures(platform: "macos", capabilities: ["input"])
        XCTAssertTrue(old.legacyMacKeyboard)
        XCTAssertFalse(try PCFeatures(platform: "windows", capabilities: ["input"]).legacyMacKeyboard)
        let current = try PCFeatures(platform: "macos", capabilities: ["input", "input-v1", cap],
                                     splitMode: .desktop)
        XCTAssertTrue(current.input)
        XCTAssertFalse(current.legacyMacKeyboard)
        XCTAssertFalse(try PCFeatures(platform: "macos", capabilities: ["input", "input-v1", cap],
                                      splitMode: .view).input)
    }

    func testLegacyKeypadDoesNotReleaseExistingKeysOrForwardUnsupportedChords() throws {
        let old = try JSONSerialization.jsonObject(with: load("pc-physical-keys-v1.json")) as? [String: Any]
        let pairs = try XCTUnwrap(old?["positions"] as? [[Int]])
        let rows = try positions()
        XCTAssertEqual(pairs.count, 82)
        for pair in pairs {
            XCTAssertEqual(pair.count, 2)
            XCTAssertTrue(rows.contains { $0.wire == pair[0] && Int($0.key) == pair[1] })
        }
        let unsupported = rows.map(\.wire).filter { !PCKeys.legacyMacSupports($0) }
        XCTAssertEqual(Set(unsupported), [19, 44, 0x13a, 0x146, 0x1c5, 0x1d2, 0x1dd])
        var held = PCHeldInputs()
        for code in unsupported {
            XCTAssertEqual(held.legacyMacEvents(for: .key(code, true)), [])
            XCTAssertEqual(held.legacyMacEvents(for: .key(code, false)), [])
        }
        let digits = [0x152,0x14f,0x150,0x151,0x14b,0x14c,0x14d,0x147,0x148,0x149]
        let operators = [0x153,0x14e,0x14a,0x137,0x1b5]
        for (wire, symbol) in zip(digits + operators, "0123456789.+-*/") {
            XCTAssertEqual(held.legacyMacEvents(for: .key(wire, true)), [.text(String(symbol))])
            XCTAssertTrue(held.legacyMacEvents(for: .key(wire, false)).isEmpty)
        }
        XCTAssertEqual(held.legacyMacEvents(for: .key(0x19c, true)), [.key(0x19c, true)])
        held.record(.key(0x19d, true))
        XCTAssertEqual(held.legacyMacEvents(for: .key(0x14e, true)), PCKeys.chord([0x12a, 0x10d]))
        held.record(.key(0x136, true))
        XCTAssertEqual(held.legacyMacEvents(for: .key(0x14e, true)), PCKeys.chord([0x10d]))
        held.record(.key(187, true))
        XCTAssertTrue(held.legacyMacEvents(for: .key(0x14e, true)).isEmpty)
        XCTAssertEqual(held.release(), [.key(187, false), .key(0x136, false), .key(0x19d, false)])
    }

    func testEverySourceCanShareAnyPhysicalDestinationAfterSaving() throws {
        let rows = try positions()
        for (_, source) in rows {
            for (wire, target) in rows {
                var layout = PCKeyLayout()
                layout[source] = target
                let saved = try XCTUnwrap(PCKeyLayout(rawValue: layout.rawValue))
                var keys = PCKeyboard(command: .system, layout: saved)
                XCTAssertEqual(keys.change(source, down: true), [.key(wire, true)])
                if source != target {
                    XCTAssertTrue(keys.change(target, down: true).isEmpty)
                    XCTAssertTrue(keys.change(source, down: false).isEmpty)
                }
                XCTAssertEqual(keys.change(target, down: false), [.key(wire, false)])
                XCTAssertTrue(keys.release().isEmpty)
            }
        }
    }

    private func unpack(_ packet: Data) throws -> Wire {
        let header = try OfficeWire.header(packet.prefix(5))
        XCTAssertEqual(header.kind, .json)
        XCTAssertEqual(header.payloadBytes, packet.count - 5)
        return try JSONDecoder().decode(Wire.self, from: packet.dropFirst(5))
    }

    func testEveryWindowsKeyBecomesTheExpectedMacKey() throws {
        var total = 0
        for row in try fixture().windows_to_mac {
            let codes = try XCTUnwrap(row.mac_keycodes, row.id)
            XCTAssertEqual(codes.count, row.wire.count, row.id)
            var held = [UInt16]()
            var receiver = MacKeyState()
            for (event, expected) in zip(row.wire, codes) {
                XCTAssertEqual(event.type, "key")
                let code = try XCTUnwrap(event.code)
                let down = try XCTUnwrap(event.down)
                XCTAssertEqual(PCKeys.macKey(code), expected, row.id)
                let transition = try XCTUnwrap(receiver.apply(code: code, down: down), row.id)
                XCTAssertEqual(transition.key, expected, row.id)
                XCTAssertEqual(transition.down, down, row.id)
                if down { held.append(expected) }
                else { XCTAssertEqual(held.popLast(), expected, row.id) }
                XCTAssertEqual(transition.modifiers, Set(held.filter { (54...62).contains($0) }), row.id)
                total += 1
            }
            XCTAssertTrue(held.isEmpty && receiver.release().isEmpty, row.id)
        }
        XCTAssertEqual(total, 52)
    }

    func testApplePacketsAgainstWindowsFixture() throws {
        var totalWire = 0, totalPackets = 0
        for row in try fixture().apple_to_windows {
            let source: [PCInput]
            let stop = row.id == "stop-releases"
            switch row.id {
            case "copy-shortcut": source = PCKeys.chord([17, 67])
            case "paste-physical": source = physical([59, 9])
            case "right-control": source = physical([62, 8])
            case "system-key-explicit": source = PCKeys.chord([91, 69])
            case "shift-right-arrow": source = physical([56, 124])
            case "return-keypad-enter": source = physical([36]) + physical([76])
            case "delete-forward": source = physical([117])
            case "held-modifier-with-repeat":
                source = [.key(17, true), .key(17, true)] + PCKeys.chord([67]) + PCKeys.chord([67])
                    + [.key(17, false), .key(17, false)]
            case "stop-releases": source = [.key(0x19d, true)]
            case "committed-unicode": source = [.text("中A🖱")]
            default: return XCTFail("Unknown keyboard contract case")
            }
            var actual = try source.map { try unpack($0.packet(.desktop)) }
            if stop { actual.append(try unpack(OfficeWire.jsonPacket(["type": "stop"]))) }
            XCTAssertEqual(actual, row.wire, row.id)
            let expected = try XCTUnwrap(row.win_input)
            XCTAssertEqual(try windowsSink(actual), expected, row.id)
            totalWire += actual.count
            totalPackets += expected.count

            // Exercise PCSession's late-up filter and explicit release before stop as well.
            var held = PCHeldInputs()
            let accepted = source.filter { held.record($0) }
            let releases = held.release()
            XCTAssertEqual(releases, stop ? [.key(0x19d, false)] : [], row.id)
            var session = try (accepted + releases).map { try unpack($0.packet(.desktop)) }
            if stop { session.append(try unpack(OfficeWire.jsonPacket(["type": "stop"]))) }
            XCTAssertEqual(try windowsSink(session), expected, row.id)
            XCTAssertTrue(held.release().isEmpty)
        }
        XCTAssertEqual(totalWire, 37)
        XCTAssertEqual(totalPackets, 42)
    }

    private func physical(_ keys: [UInt16]) -> [PCInput] {
        var keyboard = PCKeyboard(command: .system)
        let pressed = keys.flatMap { keyboard.change($0, down: true) }
        let released = keys.reversed().flatMap { keyboard.change($0, down: false) }
        XCTAssertTrue(keyboard.release().isEmpty)
        return pressed + released
    }

    // Compare the documented KEYBDINPUT fields in memory. No Win32 calls.
    private func windowsSink(_ wire: [Wire]) throws -> [Packet] {
        var result = [Packet]()
        var held = Set<Int>()
        func key(_ code: Int, _ down: Bool) {
            if down ? !held.insert(code).inserted : held.remove(code) == nil { return }
            let up = down ? 0 : 2
            if (0x101...0x1fe).contains(code) {
                result.append(Packet(vk: 0, scan: code & 0x7f, flags: 8 | up | ((code & 0x80 == 0) ? 0 : 1)))
            } else {
                let extended = (0x21...0x28).contains(code) || [45, 46, 91, 92, 111, 163, 165].contains(code)
                result.append(Packet(vk: code, scan: 0, flags: up | (extended ? 1 : 0)))
            }
        }
        for message in wire {
            switch message.type {
            case "key": key(try XCTUnwrap(message.code), try XCTUnwrap(message.down))
            case "stop": for code in held.sorted() { key(code, false) }
            case "text":
                for unit in try XCTUnwrap(message.text).utf16 {
                    result.append(Packet(vk: 0, scan: Int(unit), flags: 4))
                    result.append(Packet(vk: 0, scan: Int(unit), flags: 6))
                }
            default: XCTFail("Unexpected message in keyboard contract")
            }
        }
        XCTAssertTrue(held.isEmpty)
        return result
    }
}
