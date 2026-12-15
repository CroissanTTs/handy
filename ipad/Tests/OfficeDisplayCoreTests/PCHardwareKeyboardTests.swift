import XCTest
import OfficeDisplayCore

final class PCHardwareKeyboardTests: XCTestCase {
    func testSemanticCommandFollowsHostAndStopsOnBlur() {
        var win = PCHardwareKeyboard(command: .control)
        XCTAssertEqual(win.press(0x06, modifiers: [.command]), [.key(17, true), .key(67, true)])
        XCTAssertEqual(win.lift(0x06), [.key(67, false), .key(17, false)])
        XCTAssertTrue(win.lift(0x06).isEmpty)
        var mac = PCHardwareKeyboard(command: .system)
        XCTAssertEqual(mac.press(0x06, modifiers: [.command]), [.key(91, true), .key(0x12e, true)])
        XCTAssertEqual(mac.release(), [.key(0x12e, false), .key(91, false)])
        XCTAssertTrue(mac.lift(0x06).isEmpty)
    }

    func testRepeatedAndOverlappingKeysRetainOneModifierUntilLastLift() {
        var keyboard = PCHardwareKeyboard(command: .control)
        XCTAssertEqual(keyboard.press(4, modifiers: [.shift]), [.key(0x12a, true), .key(0x11e, true)])
        XCTAssertEqual(keyboard.press(4, modifiers: [.shift]), [.key(0x11e, false), .key(0x11e, true)])
        XCTAssertEqual(keyboard.press(5, modifiers: [.shift]), [.key(0x130, true)])
        XCTAssertEqual(keyboard.lift(4), [.key(0x11e, false)])
        XCTAssertEqual(keyboard.lift(5), [.key(0x130, false), .key(0x12a, false)])
        XCTAssertTrue(keyboard.release().isEmpty)
    }

    func testNavigationTopRowAndLocalShortcuts() {
        var keyboard = PCHardwareKeyboard(command: .control)
        for (usage, code) in [(0x28, 0x11c), (0x2a, 0x10e), (0x29, 0x101), (0x50, 0x1cb),
                              (0x4c, 0x1d3), (0x3a, 0x13b), (0x45, 0x158), (0x27, 0x10b)] {
            XCTAssertEqual(keyboard.press(usage), [.key(code, true)])
            XCTAssertEqual(keyboard.lift(usage), [.key(code, false)])
        }
        for usage in [0x2b, 0x2c, 0x0b, 0x14, 0x1a, 0x37] {
            XCTAssertFalse(keyboard.captures(usage, modifiers: [.command]))
            XCTAssertTrue(keyboard.press(usage, modifiers: [.command]).isEmpty)
        }
        XCTAssertFalse(keyboard.captures(0xffff))
        XCTAssertTrue(keyboard.press(0xffff, modifiers: [.shift]).isEmpty)
        XCTAssertTrue(keyboard.release().isEmpty)
    }
}
