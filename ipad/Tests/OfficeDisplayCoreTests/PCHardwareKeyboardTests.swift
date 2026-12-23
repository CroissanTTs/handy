import XCTest
import OfficeDisplayCore

final class PCHardwareKeyboardTests: XCTestCase {
    func testControlPasteReleasesEitherSideAndPreservesTheNextChord() {
        for (usage, code) in [(0xe0, 0x11d), (0xe4, 0x19d)] {
            var keyboard = PCHardwareKeyboard(command: .system)
            XCTAssertEqual(keyboard.press(usage), [.key(code, true)])
            XCTAssertEqual(keyboard.consumePaste(0x19, modifiers: .control, mac: true), [.key(code, false)])
            XCTAssertTrue(keyboard.lift(0x19).isEmpty)
            XCTAssertEqual(keyboard.press(4, modifiers: .control), [.key(code, true), .key(0x11e, true)])
            XCTAssertEqual(keyboard.release(), [.key(0x11e, false), .key(code, false)])
            XCTAssertEqual(keyboard.press(usage), [.key(code, true)])
            XCTAssertEqual(keyboard.press(6, modifiers: .control), [.key(0x12e, true)])
            XCTAssertEqual(keyboard.lift(6), [.key(0x12e, false)])
            XCTAssertEqual(keyboard.consumePaste(0x19, modifiers: .control, mac: false, shareWindows: true),
                           [.key(code, false)])
            XCTAssertTrue(keyboard.lift(0x19).isEmpty)
            XCTAssertTrue(keyboard.lift(usage).isEmpty)
        }
    }

    func testOnlyPlainUnmappedControlVIsAPasteAliasForMac() {
        var keyboard = PCHardwareKeyboard(command: .system)
        XCTAssertEqual(keyboard.consumePaste(0x19, modifiers: .command, mac: false), [])
        XCTAssertEqual(keyboard.consumePaste(0x19, modifiers: .control, mac: true), [])
        XCTAssertNil(keyboard.consumePaste(0x19, modifiers: .control, mac: false))
        XCTAssertNil(keyboard.consumePaste(0x19, modifiers: [.control, .shift], mac: false, shareWindows: true))
        XCTAssertNil(keyboard.consumePaste(0x19, modifiers: [.control, .shift], mac: true))
        XCTAssertNil(keyboard.consumePaste(0x19, modifiers: [.command, .control], mac: true))
        XCTAssertNil(keyboard.consumePaste(0x1a, modifiers: .control, mac: true))
        var layout = PCKeyLayout()
        layout[62] = 58
        var mapped = PCHardwareKeyboard(command: .system, layout: layout)
        XCTAssertNil(mapped.consumePaste(0x19, modifiers: .control, mac: true))
        XCTAssertEqual(mapped.press(0xe4), [.key(0x138, true)])
        XCTAssertNil(mapped.consumePaste(0x19, modifiers: .control, mac: true))
        XCTAssertNil(mapped.consumePaste(0x19, modifiers: .control, mac: false, shareWindows: true))
        XCTAssertEqual(mapped.lift(0xe4), [.key(0x138, false)])
        XCTAssertEqual(mapped.press(0xe0), [.key(0x11d, true)])
        XCTAssertEqual(mapped.consumePaste(0x19, modifiers: .control, mac: true), [.key(0x11d, false)])
        layout[9] = 4
        var swapped = PCHardwareKeyboard(command: .system, layout: layout)
        XCTAssertNil(swapped.consumePaste(0x19, modifiers: .control, mac: true))
        XCTAssertNil(swapped.consumePaste(0x19, modifiers: .control, mac: false, shareWindows: true))
    }

    func testLocalPasteConsumesEitherCommandWithoutLeavingWindowsKeyDown() {
        for (usage, code) in [(0xe3, 91), (0xe7, 92)] {
            var keyboard = PCHardwareKeyboard(command: .system)
            XCTAssertTrue(keyboard.press(usage).isEmpty)
            XCTAssertTrue(keyboard.consumeLocalCommand().isEmpty)
            XCTAssertTrue(keyboard.lift(usage).isEmpty)
            XCTAssertTrue(keyboard.press(usage).isEmpty)
            XCTAssertEqual(keyboard.press(4, modifiers: .command), [.key(code, true), .key(0x11e, true)])
            XCTAssertEqual(keyboard.lift(4), [.key(0x11e, false)])
            XCTAssertEqual(keyboard.consumeLocalCommand(), [.key(code, false)])
            XCTAssertTrue(keyboard.lift(0x19).isEmpty)
            XCTAssertEqual(keyboard.press(4, modifiers: .command), [.key(code, true), .key(0x11e, true)])
            XCTAssertEqual(keyboard.release(), [.key(0x11e, false), .key(code, false)])
        }
    }

    func testHIDSidesNeverCollapseIntoTheLeftModifier() {
        var keyboard = PCHardwareKeyboard(command: .system)
        for (left, right, flag, lcode, rcode): (Int, Int, PCHardwareKeyboard.Modifiers, Int, Int) in [
            (0xe0, 0xe4, .control, 0x11d, 0x19d), (0xe1, 0xe5, .shift, 0x12a, 0x136),
            (0xe2, 0xe6, .option, 0x138, 0x1b8)
        ] {
            XCTAssertTrue(keyboard.captures(right))
            XCTAssertEqual(keyboard.press(right), [.key(rcode, true)])
            XCTAssertTrue(keyboard.press(right).isEmpty)
            XCTAssertEqual(keyboard.press(left), [.key(lcode, true)])
            XCTAssertEqual(keyboard.lift(left), [.key(lcode, false)])
            XCTAssertEqual(keyboard.press(4, modifiers: flag), [.key(0x11e, true)])
            XCTAssertEqual(keyboard.lift(4), [.key(0x11e, false)])
            XCTAssertEqual(keyboard.lift(right), [.key(rcode, false)])
            XCTAssertTrue(keyboard.release().isEmpty)
        }
    }

    func testHardwareLayoutSharesOrdinaryKeysDuplicatesAndSideFallback() {
        var layout = PCKeyLayout()
        layout[62] = 54
        layout[60] = 53
        layout[0] = 11
        var keyboard = PCHardwareKeyboard(command: .system, layout: layout)
        XCTAssertEqual(keyboard.press(0xe4), [.key(92, true)])
        XCTAssertEqual(keyboard.press(0xe5), [.key(0x101, true)])
        XCTAssertEqual(keyboard.press(4, modifiers: [.control, .shift]), [.key(0x130, true)])
        XCTAssertTrue(keyboard.press(5, modifiers: [.control, .shift]).isEmpty)
        XCTAssertTrue(keyboard.lift(4).isEmpty)
        XCTAssertEqual(keyboard.release(), [.key(0x130, false), .key(0x101, false), .key(92, false)])
        XCTAssertTrue(keyboard.lift(0xe4).isEmpty)
        // A flag without an HID usage has no side. Fall back to left only.
        XCTAssertEqual(keyboard.press(4, modifiers: .control), [.key(0x11d, true), .key(0x130, true)])
        XCTAssertEqual(keyboard.lift(4), [.key(0x130, false), .key(0x11d, false)])
    }

    func testDeferredCommandSharesMappedKeyInBothPressAndReleaseOrders() {
        for ctrlFirst in [false, true] {
            for liftCtrlFirst in [false, true] {
                var layout = PCKeyLayout()
                layout[62] = 54
                var keys = PCHardwareKeyboard(command: .system, layout: layout)
                let presses = ctrlFirst ? [0xe4, 0xe7] : [0xe7, 0xe4]
                let lifts = liftCtrlFirst ? [0xe4, 0xe7] : [0xe7, 0xe4]
                XCTAssertEqual(presses.flatMap { keys.press($0) }, [.key(92, true)])
                XCTAssertTrue(keys.lift(lifts[0]).isEmpty, "Early release, presses \(presses), lifts \(lifts)")
                XCTAssertEqual(keys.lift(lifts[1]), [.key(92, false)])
                XCTAssertTrue(keys.release().isEmpty)
            }
        }
    }

    func testCommandSharingAlsoWorksForRemappedCommandAndBlur() {
        for (target, wire) in [(59, 0x11d), (53, 0x101), (55, 91)] {
            var layout = PCKeyLayout()
            layout[55] = UInt16(target)
            layout[60] = UInt16(target)
            var keys = PCHardwareKeyboard(command: .system, layout: layout)
            XCTAssertTrue(keys.press(0xe3).isEmpty)
            XCTAssertEqual(keys.press(0xe5), [.key(wire, true)])
            XCTAssertTrue(keys.lift(0xe5).isEmpty)
            XCTAssertEqual(keys.release(), [.key(wire, false)])
            XCTAssertTrue(keys.lift(0xe3).isEmpty)
            XCTAssertTrue(keys.release().isEmpty)
        }
        // An unrelated pending Command should not become a Win key.
        var keys = PCHardwareKeyboard(command: .system)
        XCTAssertEqual(keys.press(0xe0), [.key(0x11d, true)])
        XCTAssertTrue(keys.press(0xe7).isEmpty)
        XCTAssertTrue(keys.press(0x2b, modifiers: [.command, .control]).isEmpty)
        XCTAssertEqual(keys.release(), [.key(0x11d, false)])
    }

    func testCommandTapLocalShortcutsAndBlur() {
        var keyboard = PCHardwareKeyboard(command: .system)
        XCTAssertTrue(keyboard.press(0xe7).isEmpty)
        XCTAssertEqual(keyboard.lift(0xe7), [.key(92, true), .key(92, false)])
        XCTAssertTrue(keyboard.press(0xe3).isEmpty)
        XCTAssertTrue(keyboard.press(0x2b, modifiers: .command).isEmpty)
        XCTAssertTrue(keyboard.lift(0xe3).isEmpty)
        XCTAssertTrue(keyboard.press(0xe7).isEmpty)
        XCTAssertTrue(keyboard.release().isEmpty)
        XCTAssertTrue(keyboard.press(0xe7).isEmpty)
        XCTAssertEqual(keyboard.press(0x15, modifiers: .command), [.key(92, true), .key(0x113, true)])
        XCTAssertEqual(keyboard.lift(0x15), [.key(0x113, false)])
        XCTAssertEqual(keyboard.lift(0xe7), [.key(92, false)])
    }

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
