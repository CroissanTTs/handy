import XCTest
@testable import OfficeDisplayCore

final class PCKeyboardTests: XCTestCase {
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

    func testPhysicalSidesAndZeroRoundTrip() {
        for (key, expected) in [(UInt16(0), 0x11e), (56, 0x12a), (60, 0x136), (59, 0x11d),
                                 (62, 0x19d), (58, 0x138), (61, 0x1b8), (36, 0x11c), (76, 0x19c)] {
            XCTAssertEqual(PCKeys.scanCode(key), expected)
            XCTAssertEqual(PCKeys.macKey(expected), key)
        }
        for code in 0x101...0x1fe {
            if let key = PCKeys.macKey(code) { XCTAssertEqual(PCKeys.scanCode(key), code) }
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
}
