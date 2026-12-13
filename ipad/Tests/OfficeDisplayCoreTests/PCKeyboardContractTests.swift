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

    private func fixture() throws -> Fixture {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let data = try Data(contentsOf: root.appendingPathComponent("docs/protocol/pc-v3-keys.json"))
        let doc = try JSONDecoder().decode(Fixture.self, from: data)
        XCTAssertEqual(doc.schema, 1)
        XCTAssertEqual(doc.windows_to_mac.count, 14)
        XCTAssertEqual(doc.apple_to_windows.count, 10)
        XCTAssertEqual(Set((doc.windows_to_mac + doc.apple_to_windows).map(\.id)).count, 24)
        return doc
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
