import XCTest
@testable import OfficeDisplayCore

final class PCKeyboardTests: XCTestCase {
    func testOnlyBareEscapeEndsKeyboardForwarding() {
        XCTAssertTrue(PCCanvasKeyboard.endsForwarding(53, flags: [], isRepeat: false))
        XCTAssertFalse(PCCanvasKeyboard.endsForwarding(53, flags: [], isRepeat: true))
        XCTAssertFalse(PCCanvasKeyboard.endsForwarding(49, flags: [], isRepeat: false))
        let modifiers: [PCCanvasKeyboard.Flags] = [.option, .shift, .control, .command, [.option, .command]]
        for modifier in modifiers {
            XCTAssertFalse(PCCanvasKeyboard.endsForwarding(53, flags: modifier, isRepeat: false))
        }
        XCTAssertTrue(PCCanvasKeyboard.keepsLocal(53, flags: [.command, .option]))
    }

    func testCommandShortcutAndEarlyModifierRelease() {
        var keyboard = PCKeyboard(command: .control)
        XCTAssertEqual(keyboard.change(55, down: true), [.key(17, true)])
        XCTAssertEqual(keyboard.change(8, down: true), [.key(67, true)])
        XCTAssertEqual(keyboard.change(55, down: false), [.key(17, false)])
        XCTAssertEqual(keyboard.change(8, down: false), [.key(67, false)])
        XCTAssertEqual(keyboard.change(8, down: true), [.key(0x12e, true)])
        XCTAssertEqual(keyboard.release(), [.key(0x12e, false)])
        XCTAssertEqual(PCKeys.chord([17, 67]), [.key(17, true), .key(67, true), .key(67, false), .key(17, false)])
    }

    func testBothCommandsAsControlHaveOneOwnerUntilLastRelease() {
        var keyboard = PCKeyboard(command: .control)
        XCTAssertEqual(keyboard.change(54, down: true), [.key(17, true)])
        XCTAssertEqual(keyboard.change(55, down: true), [])
        XCTAssertEqual(keyboard.change(54, down: false), [])
        XCTAssertTrue(keyboard.holds(55))
        XCTAssertEqual(keyboard.change(55, down: false), [.key(17, false)])
        XCTAssertEqual(keyboard.release(), [])
        var system = PCKeyboard(command: .system)
        XCTAssertEqual(system.change(55, down: true), [.key(91, true)])
        XCTAssertEqual(system.change(54, down: true), [.key(92, true)])
        XCTAssertEqual(system.release(), [.key(92, false), .key(91, false)])
    }

    func testIndependentAssignmentsAndCanonicalLocalPreferences() throws {
        var layout = PCKeyLayout()
        layout[62] = 54   // right Ctrl -> right Win
        layout[60] = 53   // right Shift -> Esc
        layout[8] = 9     // C -> V
        layout[9] = 8     // V -> C, do not recursively apply mappings
        layout[.max] = 9
        XCTAssertEqual(layout.changed, [8, 9, 60, 62])
        XCTAssertEqual(PCKeyLayout(rawValue: layout.rawValue), layout)
        for invalid in ["1=2,1=3", "1=999", "1=1", "1=2,", "x", "1="] {
            XCTAssertNil(PCKeyLayout(rawValue: invalid))
        }
        var keyboard = PCKeyboard(layout: layout)
        for (key, expected) in [(UInt16(59), 0x11d), (62, 92), (56, 0x12a), (60, 0x101),
                                 (8, 0x12f), (9, 0x12e), (55, 91)] {
            XCTAssertEqual(keyboard.change(key, down: true) + keyboard.release(), PCKeys.chord([expected]))
        }
        layout[60] = 60
        XCTAssertFalse(layout.changed.contains(60))
        XCTAssertEqual(PCKeyLayout.commandToControl[54], 62)
        XCTAssertEqual(PCKeyLayout.commandToControl[55], 59)
    }

    func testSharedTargetsReleaseOnlyOnceAndNeverRepeatModifiers() {
        var layout = PCKeyLayout()
        layout[0] = 62
        layout[60] = 62
        var keyboard = PCKeyboard(layout: layout)
        XCTAssertEqual(keyboard.change(0, down: true), [.key(0x19d, true)])
        XCTAssertEqual(keyboard.change(0, down: true, isRepeat: true), [])
        XCTAssertEqual(keyboard.change(60, down: true), [])
        XCTAssertEqual(keyboard.change(62, down: true), [])
        XCTAssertEqual(keyboard.change(60, down: false), [])
        XCTAssertEqual(keyboard.release(), [.key(0x19d, false)])
        XCTAssertEqual(keyboard.change(0, down: false), [])
    }

    func testWindowsModifiersRoundTripWithoutShortcutTranslation() {
        var incoming = MacKeyState()
        for (key, code, alternate) in [(UInt16(55), 91, 0x1db), (54, 92, 0x1dc),
                                       (59, 0x11d, 162), (62, 0x19d, 163),
                                       (58, 0x138, 164), (61, 0x1b8, 165),
                                       (56, 0x12a, 160), (60, 0x136, 161)] {
            var outgoing = PCKeyboard(command: .system)
            XCTAssertEqual(outgoing.change(key, down: true), [.key(code, true)])
            XCTAssertEqual(outgoing.release(), [.key(code, false)])
            XCTAssertEqual(incoming.apply(code: alternate, down: true)?.key, key)
            XCTAssertNil(incoming.apply(code: code, down: true))
            XCTAssertEqual(incoming.apply(code: code, down: false)?.key, key)
            XCTAssertTrue(incoming.release().isEmpty)
        }
    }

    func testPhysicalSidesAndZeroRoundTrip() {
        for (key, expected) in [(UInt16(0), 0x11e), (56, 0x12a), (60, 0x136), (59, 0x11d),
                                 (62, 0x19d), (58, 0x138), (61, 0x1b8), (36, 0x11c), (76, 0x19c)] {
            XCTAssertEqual(PCKeys.scanCode(key), expected)
            XCTAssertEqual(PCKeys.macKey(expected), key)
        }
        for code in 0x101...0x1fe {
            if let key = PCKeys.macKey(code), ![0x1db, 0x1dc].contains(code) { XCTAssertEqual(PCKeys.scanCode(key), code) }
        }
        var keyboard = PCKeyboard(command: .system)
        XCTAssertTrue(keyboard.change(.max, down: true).isEmpty)
        XCTAssertTrue(keyboard.release().isEmpty)
    }

    func testKeyRepeatAndLateEventsAfterFocusLoss() {
        var keyboard = PCKeyboard(command: .control)
        XCTAssertEqual(keyboard.change(62, down: true), [.key(413, true)])
        XCTAssertEqual(keyboard.change(62, down: true, isRepeat: true), [])
        XCTAssertEqual(keyboard.change(8, down: true), [.key(302, true)])
        XCTAssertEqual(keyboard.change(8, down: true), [])
        XCTAssertEqual(keyboard.change(8, down: true, isRepeat: true), [.key(302, false), .key(302, true)])
        XCTAssertEqual(keyboard.release(), [.key(302, false), .key(413, false)])
        XCTAssertEqual(keyboard.change(8, down: true, isRepeat: true), [])
        XCTAssertEqual(keyboard.change(8, down: false), [])
        XCTAssertEqual(keyboard.release(), [])
    }

    func testMacDisconnectReleasesLastPressedFirstWithCorrectFlags() {
        var receiver = MacKeyState()
        XCTAssertNil(receiver.apply(code: 0xffff, down: true))
        XCTAssertEqual(receiver.apply(code: 91, down: true)?.modifiers, [55])
        XCTAssertEqual(receiver.apply(code: 298, down: true)?.modifiers, [55, 56])
        XCTAssertEqual(receiver.apply(code: 344, down: true)?.key, 111)
        XCTAssertNil(receiver.apply(code: 344, down: true))
        let events = receiver.release()
        XCTAssertEqual(events.map(\.key), [111, 56, 55])
        XCTAssertEqual(events.map(\.down), [false, false, false])
        XCTAssertEqual(events.map(\.modifiers), [[55, 56], [55], []])
        XCTAssertNil(receiver.apply(code: 91, down: false))
        XCTAssertTrue(receiver.release().isEmpty)
    }

    func testTextOnlyAfterCommitAndValidUTF8() throws {
        let committed = PCInput.text("中文输入法\tA🖱\r\n")
        for mode in [PCMode.text, .desktop, .control] {
            let data = try committed.packet(mode)
            let payload = try XCTUnwrap(JSONSerialization.jsonObject(with: data.dropFirst(5)) as? [String:String])
            XCTAssertEqual(payload, ["type": "text", "text": "中文输入法\tA🖱\r\n"])
        }
        XCTAssertThrowsError(try committed.packet(.view))
        XCTAssertThrowsError(try PCInput.key(13, true).packet(.text))
        XCTAssertNoThrow(try PCInput.text(String(repeating: "🖱", count: 4096)).packet(.text))
        XCTAssertThrowsError(try PCInput.text(String(repeating: "🖱", count: 4097)).packet(.text))
        XCTAssertThrowsError(try PCInput.text("bad\u{7F}").packet(.text))
    }

    func testCanvasTextIsCompleteAndFitsEveryJSONPacket() throws {
        for input in ["我在 Mac 输入🙂\r\n\tCafe\u{301} ", String(repeating: "/\"\n\\", count: 16384),
                      String(repeating: "x", count: 8191) + "👩🏽‍💻中文\r\n", String(repeating: "🙂", count: 16384)] {
            let pieces = try PCCanvasKeyboard.committed(input)
            XCTAssertTrue((1...16).contains(pieces.count))
            var output = ""
            for piece in pieces {
                guard case .text(let value) = piece else { return XCTFail("Expected text only") }
                let data = try piece.packet(.desktop)
                XCTAssertLessThanOrEqual(data.count, 32773)
                let payload = try XCTUnwrap(JSONSerialization.jsonObject(with: data.dropFirst(5)) as? [String:String])
                XCTAssertEqual(payload["text"], value)
                output += value
            }
            XCTAssertEqual(Array(output.utf8), Array(input.utf8))
        }
        let chunk = String(repeating: "x", count: 8191)
        XCTAssertEqual(try PCCanvasKeyboard.committed(chunk + "👩🏽‍💻"), [.text(chunk), .text("👩🏽‍💻")])
        XCTAssertEqual(try PCCanvasKeyboard.committed(""), [])
        XCTAssertThrowsError(try PCCanvasKeyboard.committed(chunk + "\u{0000}"))
        XCTAssertThrowsError(try PCCanvasKeyboard.committed("hi\u{7f}"))
        XCTAssertThrowsError(try PCCanvasKeyboard.committed(String(repeating: "a", count: 65537)))
    }

    func testHandyCommandsStayLocalInBothModesWithoutStealingRemoteKeys() {
        for physical in [false, true] {
            var keyboard = PCCanvasKeyboard()
            let local: [(UInt16, PCCanvasKeyboard.Flags)] = [
                (3, [.control, .command]), (43, [.command]), (17, [.command]),
                (33, [.shift, .command]), (30, [.shift, .command])
            ]
            for (key, flags) in local {
                XCTAssertEqual(keyboard.route(key, flags: flags, physical: physical), .local)
                XCTAssertEqual(keyboard.route(key, flags: flags, physical: physical, repeating: true), .local)
            }
            for key: UInt16 in [3, 33, 30] {
                XCTAssertEqual(keyboard.route(key, flags: .command, physical: physical), .shortcut)
            }
            XCTAssertEqual(keyboard.route(17, flags: [.command, .shift], physical: physical), .shortcut)
            XCTAssertEqual(keyboard.route(43, flags: .control, physical: physical), .raw)
            XCTAssertEqual(keyboard.route(3, flags: .control, physical: physical), .raw)
        }
    }

    func testCanvasModesKeepShortcutsSeparateFromLocalComposition() {
        var k = PCCanvasKeyboard()
        for key: UInt16 in [0, 1, 8, 9, 49] {
            XCTAssertEqual(k.route(key), .compose)
            XCTAssertEqual(k.route(key, flags: [.shift]), .compose)
            XCTAssertEqual(k.route(key, flags: [.option]), .compose)
            XCTAssertEqual(k.route(key, physical: true), .raw)
        }
        for key: UInt16 in [36, 48, 51, 53, 76, 123, 124, 125, 126] {
            XCTAssertEqual(k.route(key), .raw)
            XCTAssertEqual(k.route(key, marked: true), .compose)
        }
        XCTAssertEqual(k.route(9, flags: [.command]), .paste)
        XCTAssertEqual(k.route(9, flags: [.command], repeating: true), .ignore)
        XCTAssertEqual(k.route(9, flags: [.control]), .raw)
        XCTAssertEqual(k.route(9, flags: [.command], physical: true), .shortcut)
        XCTAssertEqual(k.route(8, flags: [.command]), .shortcut)
        XCTAssertEqual(k.route(12, flags: [.command]), .local)
        XCTAssertEqual(k.route(47, flags: [.command], physical: true), .exit)
        XCTAssertEqual(k.route(40, flags: [.command, .option], marked: true), .ignore)
        XCTAssertFalse(k.nextKey)
        XCTAssertEqual(k.route(40, flags: [.command, .option]), .toggle)
        XCTAssertTrue(k.nextKey)
        XCTAssertEqual(k.route(0, repeating: true), .ignore)
        XCTAssertEqual(k.route(0), .raw)
        XCTAssertFalse(k.nextKey)
        XCTAssertEqual(k.route(0, repeating: true, held: true), .raw)
        XCTAssertEqual(k.route(0), .compose)
        k.toggle()
        XCTAssertEqual(k.route(9, flags: [.command]), .shortcut)
        XCTAssertFalse(k.nextKey)
        k.toggle()
        k.reset()
        XCTAssertEqual(k.route(0), .compose)
    }

    func testQuickControlClickUsesPhysicalLeftRelease() {
        var buttons = PCCanvasButtons()
        XCTAssertEqual(buttons.begin(1, x: 2, y: 8, quickRight: false, controlClick: true), [.click(2, 8, 1, true)])
        XCTAssertEqual(buttons.end(1, at: nil), [.button(1, false)])
        let pair = [PCInput.click(2, 8, 3, true), .click(2, 8, 3, false)]
        XCTAssertEqual(buttons.begin(1, x: 2, y: 8, quickRight: true, controlClick: true), pair)
        XCTAssertFalse(buttons.drags(1))
        XCTAssertEqual(buttons.begin(1, x: 2, y: 8, quickRight: true), [])
        XCTAssertEqual(buttons.end(1, at: nil), [])
        XCTAssertTrue(buttons.isEmpty)
        XCTAssertEqual(buttons.begin(1, x: 2, y: 8, quickRight: true), [.click(2, 8, 1, true)])
        XCTAssertEqual(buttons.cancel(), [.button(1, false)])
    }

    func testRightClickModeIsFixedOnDownAndNeverReplaysAnUp() {
        var buttons = PCCanvasButtons()
        let down = PCInput.click(54, 7, 3, true)
        let up = PCInput.click(54, 7, 3, false)
        XCTAssertEqual(buttons.begin(3, x: 54, y: 7, quickRight: true), [down, up])
        XCTAssertFalse(buttons.drags(3))
        XCTAssertEqual(buttons.begin(3, x: 54, y: 7, quickRight: false), [])
        XCTAssertEqual(buttons.end(3, at: (90, 65)), [])
        XCTAssertEqual(buttons.end(3, at: nil), [])
        XCTAssertEqual(buttons.begin(3, x: 54, y: 7, quickRight: false), [down])
        XCTAssertTrue(buttons.drags(3))
        XCTAssertEqual(buttons.end(3, at: (90, 65)), [.click(90, 65, 3, false)])
        XCTAssertEqual(buttons.begin(1, x: 54, y: 7, quickRight: true), [.click(54, 7, 1, true)])
        XCTAssertTrue(buttons.drags(1))
        XCTAssertEqual(buttons.begin(3, x: 54, y: 7, quickRight: true), [down, up])
        XCTAssertEqual(buttons.cancel(), [.button(1, false)])
        XCTAssertEqual(buttons.end(1, at: nil), [])
        XCTAssertTrue(buttons.isEmpty)
    }
}
