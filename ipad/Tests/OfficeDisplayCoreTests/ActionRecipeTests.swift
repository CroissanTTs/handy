import XCTest
@testable import OfficeDisplayCore

final class ActionRecipeTests: XCTestCase {
    func testConfirmedTextHandlesMultilineAndEscapedPayloadBeforeSubmission() throws {
        let exact = String(repeating: "\"", count: 16371) + "x"
        for textOnly in [false, true] {
            for value in ["确认 😀\r\n\t下一行", exact] {
                XCTAssertEqual(try ActionRecipe.textInput(value, textOnly: textOnly), .text(value))
            }
            for value in ["", "\u{0}", "a\u{7f}", "a\u{85}", exact + "x", String(repeating: "🖥", count: 4097)] {
                XCTAssertThrowsError(try ActionRecipe.textInput(value, textOnly: textOnly))
            }
        }
    }

    func testTextUsesTheActualPCInputWireLimitBeforeAnyStepOrSave() throws {
        for escape in ["\"", "\\", "\t"] {
            let value = String(repeating: escape, count: 16371) + "x"
            let packet = try PCInput.text(value).packet(.text)
            XCTAssertEqual(packet.count, 32768 + OfficeWire.headerLength)
            let valid = ActionRecipe(label: "边界", macro: "key CTRL+A\ntext " + value)
            XCTAssertEqual(try valid.steps(mac: true).last, .input([.text(value)]))
            for overflow in [value + "x", String(repeating: escape, count: 16384)] {
                XCTAssertLessThanOrEqual(overflow.utf8.count, 16384)
                XCTAssertThrowsError(try PCInput.text(overflow).packet(.desktop))
                let invalid = ActionRecipe(label: "超长", macro: "key CTRL+A\ntext " + overflow)
                XCTAssertThrowsError(try invalid.steps(mac: true))
                XCTAssertThrowsError(try invalid.storing(in: []))
            }
        }
    }

    func testTextOnlyUsesTheActiveFoundationEncoderAndDistinctBudgets() throws {
        for text in [String(repeating: "/", count: 16384), String(repeating: "🖥", count: 4096),
                     String(repeating: "\u{2028}", count: 5461)] {
            let recipe = ActionRecipe(label: "测试", macro: "文字 " + text)
            if (try? PCInput.text(text).packet(.text)) != nil {
                XCTAssertEqual(try recipe.steps(mac: false, textOnly: true), [.input([.text(text)])])
            } else {
                XCTAssertThrowsError(try recipe.steps(mac: false, textOnly: true))
            }
        }
        let split = "text " + String(repeating: "\"", count: 8192) + "\ntext " + String(repeating: "\\", count: 8192)
        XCTAssertEqual(try ActionRecipe(label: "拆分", macro: split).steps(mac: true).count, 2)
        XCTAssertThrowsError(try ActionRecipe(label: "超长", macro: split + "x").steps(mac: false))
        XCTAssertThrowsError(try ActionRecipe(label: "控制符", macro: "text abc\u{85}").steps(mac: false))
    }

    func testExplicitControlAndCommandAliasesUseRecognizedWireKeys() throws {
        for mac in [false, true] {
            for (argument, code) in [("CTRL", mac ? 91 : 17), ("CONTROL",17), ("CMD",91),
                                     ("Command",91), ("WIN",91), ("META",91), ("OPTION",18)] {
                let steps = try ActionRecipe(label: "键盘", macro: "按键 " + argument + "+C").steps(mac: mac)
                XCTAssertEqual(steps, [.input(PCKeys.chord([code,67]))])
                guard case .input(let inputs) = steps[0] else { return XCTFail("missing chord") }
                for input in inputs {
                    guard case .key(let key, _) = input else { return XCTFail("unexpected text") }
                    XCTAssertNotNil(PCKeys.macKey(key))
                    XCTAssertNoThrow(try input.packet(.desktop))
                    XCTAssertNoThrow(try input.packet(.control))
                }
            }
            XCTAssertThrowsError(try ActionRecipe(label: "重复", macro: "key META+CMD+X").steps(mac: mac))
        }
        let explicit = ActionRecipe(label: "控制", macro: "key CONTROL+CMD+S")
        XCTAssertEqual(try explicit.steps(mac: true), [.input(PCKeys.chord([17,91,83]))])
        XCTAssertThrowsError(try ActionRecipe(label: "重复", macro: "key CTRL+CMD+X").steps(mac: true))
        XCTAssertEqual(try ActionRecipe(label: "帮助键", macro: "key INSERT").steps(mac: true),
                       [.input(PCKeys.chord([45]))])
        XCTAssertEqual(try ActionRecipe(label: "小键盘", macro: "key RCTRL+NUM7").steps(mac: false),
                       [.input(PCKeys.chord([0x19d, 0x147]))])
        XCTAssertEqual(try ActionRecipe(label: "小键盘", macro: "key RCMD+NUMPLUS").steps(mac: true),
                       [.input(PCKeys.chord([92, 0x14e]))])
        for (name, code) in [("HELP", 0x1d2), ("CLEAR", 0x1c5), ("F13", 44), ("F14", 0x146), ("F15", 19)] {
            let recipe = ActionRecipe(label: name, macro: "key RCTRL+" + name)
            let multi = ActionRecipe(label: name, macro: "key CMD+S\nkey RCTRL+" + name)
            XCTAssertThrowsError(try multi.steps(mac: true, legacyMacKeyboard: true))
            XCTAssertEqual(try recipe.storing(in: []), [recipe])
            XCTAssertThrowsError(try recipe.steps(mac: false))
            XCTAssertEqual(try recipe.steps(mac: true), [.input(PCKeys.chord([0x19d, code]))])
        }
        XCTAssertEqual(try ActionRecipe(label: "支持", macro: "key INSERT").steps(mac: false),
                       [.input(PCKeys.chord([45]))])
    }

    func testMixedStepsReleaseAndMapping() throws {
        let action = ActionRecipe(label: "示例", macro: "key CTRL+SHIFT+F\r\n等待 200\n文字  你好  🌲")
        XCTAssertEqual(try action.steps(mac: false), [
            .input(PCKeys.chord([17,16,70])), .wait(200), .input([.text(" 你好  🌲")])])
        XCTAssertEqual(try action.steps(mac: true).first, .input(PCKeys.chord([91,16,70])))
        XCTAssertThrowsError(try action.steps(mac: false, textOnly: true))
    }

    func testMappedCommandAndPhysicalControlAreStoredWithoutChangingTheRecipe() throws {
        let recipe = ActionRecipe(label: "组合", macro: "文字 before\n按键 CTRL+CONTROL+S")
        let stored = try recipe.storing(in: [])
        XCTAssertEqual(stored, [recipe])
        XCTAssertEqual(try stored[0].steps(mac: true).last, .input(PCKeys.chord([91,17,83])))
        XCTAssertThrowsError(try stored[0].steps(mac: false))
        XCTAssertThrowsError(try stored[0].steps(mac: true, textOnly: true))
        for invalid in ["key CTRL+CTRL+S", "key CTRL+CONTROL+S\nkey RCTRL+RCTRL+NUM9",
                        "key CTRL+CONTROL+S\nkey CTRL+CMD+X"] {
            XCTAssertThrowsError(try ActionRecipe(label: "冲突", macro: invalid).storing(in: stored))
        }
    }

    func testRejectPartialAndUnboundedRuns() throws {
        for text in ["", "text", "key A+CTRL", "key F13", "key META+WIN", "wait +42",
                     "等待 60000\nwait 1","key CTRL+S\nrun help",String(repeating:"wait 0\n", count:101),
                     "text " + String(repeating: "🌲", count:4097)] {
            XCTAssertThrowsError(try ActionRecipe(label: "测试", macro: text).steps(mac: false))
        }
        let saved = try ActionRecipe(label:"保存",macro:"key CTRL+SHIFT+S").storing(in: ActionRecipe.examples)
        XCTAssertEqual(saved.count, ActionRecipe.examples.count)
        XCTAssertEqual(saved.first?.macro, "key CTRL+SHIFT+S")
    }
}
