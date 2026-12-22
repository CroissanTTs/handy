import XCTest
@testable import OfficeDisplayCore

final class PCClipboardTests: XCTestCase {
    func testTextReadNegotiatesAnExactCommandWithoutChangingWrites() throws {
        let base = ["input", "input-v1", "clipboard-v1"]
        let current = base + ["clipboard-text-read-v1"]
        let old = try PCFeatures(platform: "windows", capabilities: base + ["clipboard-runs-v1"])
        XCTAssertTrue(old.clipboard)
        XCTAssertTrue(old.styledClipboard)
        XCTAssertFalse(old.canReadClipboardText)
        let windows = try PCFeatures(platform: "windows", capabilities: current, splitMode: .desktop)
        XCTAssertTrue(windows.canReadClipboardText)
        XCTAssertEqual(windows.clipboardRead?.rawValue, "get_text")
        for caps in [base, current] {
            let mac = try PCFeatures(platform: "macos", capabilities: caps, splitMode: .desktop)
            XCTAssertEqual(mac.clipboardRead?.rawValue, "get")
        }
        for features in try [
            PCFeatures(platform: nil, capabilities: current),
            PCFeatures(platform: "other", capabilities: current),
            PCFeatures(platform: "windows", capabilities: current, splitMode: .view),
            PCFeatures(platform: "macos", capabilities: current, splitMode: .view),
            PCFeatures(platform: "windows", capabilities: base + ["clipboard-text-read-v10"]),
            PCFeatures(platform: "windows", capabilities: ["input", "clipboard-text-read-v1"]),
            PCFeatures(platform: "windows", capabilities: ["clipboard-v1", "clipboard-text-read-v1"])
        ] {
            XCTAssertFalse(features.canReadClipboardText)
            XCTAssertNil(features.clipboardRead)
        }
    }

    @MainActor
    func testUnavailableReadFailsBeforeOpeningTransportAndStaleActionsStillFailClosed() async throws {
        let old = try PCFeatures(platform: "windows", capabilities: ["input", "clipboard-v1"])
        var current = true
        for features: PCFeatures? in [nil, old] {
            let channel = PCClipboard(host: "", pin: "", identity: .init(), readingFrom: features) { current }
            current = true
            do {
                _ = try await channel.fetchText()
                XCTFail("Unexpected read without a text-only command")
            } catch PCClipboardError.unsupported {}
            current = false
            do {
                _ = try await channel.fetchText()
                XCTFail("Expired action remained usable")
            } catch PCClipboardError.denied {}
        }
    }

    func testInputClipboardRequiresEveryGrantAndAControllingSplitDesktop() throws {
        let all = ["input", "input-v1", "clipboard-v1", "clipboard-input-v1"]
        for platform in ["macos", "windows"] {
            for omitted in all {
                let caps = all.filter { $0 != omitted }
                XCTAssertFalse(try PCFeatures(platform: platform, capabilities: caps, splitMode: .desktop).inputClipboard,
                               "\(platform) missing \(omitted)")
            }
            XCTAssertFalse(try PCFeatures(platform: platform, capabilities: all).inputClipboard)
            XCTAssertFalse(try PCFeatures(platform: platform, capabilities: all, splitMode: .view).inputClipboard)
            let paired = try PCFeatures(platform: platform, capabilities: all, splitMode: .desktop)
            XCTAssertTrue(paired.inputClipboard, platform)
            XCTAssertEqual(paired.canReadClipboardText, platform == "macos", "A write grant must not enable reads")
        }
        for mode in [PCMode.desktop, .view] {
            let selected = try PCFeatures(platform: "windows", capabilities: all, splitMode: mode, selectedMode: mode)
            XCTAssertFalse(selected.inputClipboard)
        }
        XCTAssertThrowsError(try PCFeatures(platform: nil, capabilities: all, splitMode: .desktop))
        XCTAssertThrowsError(try PCFeatures(platform: "other", capabilities: all, splitMode: .desktop))
    }

    func testInputClipboardBoundsExactBytesAndReceipts() throws {
        let id = UUID(), sample = "  a\r\n\r\n\t\n中e\u{301}  "
        let value = try PCClipboardValue(text: sample)
        let packet = try XCTUnwrap(PCInputClipboard.packet(value, id: id))
        let request = try PCInputClipboard.request(Data(packet.dropFirst(5)))
        XCTAssertEqual(request.id, id)
        XCTAssertTrue(request.value.text.utf8.elementsEqual(sample.utf8))
        for text in [String(repeating: "a", count: 4097), String(repeating: "\n", count: 4096),
                     String(repeating: "字", count: 1366)] {
            XCTAssertNil(try PCInputClipboard.packet(PCClipboardValue(text: text), id: id))
        }
        XCTAssertNotNil(try PCInputClipboard.packet(PCClipboardValue(text: String(repeating: "x", count: 4096)), id: id))
        XCTAssertNil(try PCInputClipboard.packet(PCClipboardValue(text: "a", runs: [.init(start: 0, length: 1, style: 1)]), id: id))
        let fields = ["type": "clipboard_write", "id": id.uuidString, "text": sample]
        for invalid in [["text": ""], ["text": "x\0"], ["text": String(repeating: "a", count: 4097)],
                        ["type": "text"], ["path": "ignored"], ["id": "bad"]] {
            let bad = fields.merging(invalid) { _, new in new }
            XCTAssertThrowsError(try PCInputClipboard.request(JSONSerialization.data(withJSONObject: bad)))
        }
        let reply = ["type": "clipboard_result", "id": id.uuidString, "result": "ok"]
        let data = try JSONSerialization.data(withJSONObject: reply)
        XCTAssertEqual(try PCInputClipboard.receipt(data).id, id)
        XCTAssertNoThrow(try PCInputClipboard.receipt(data).result.get())
        for code in ["denied", "failed"] {
            let fields = reply.merging(["result": code]) { _, new in new }
            let response = try PCInputClipboard.receipt(JSONSerialization.data(withJSONObject: fields))
            XCTAssertThrowsError(try response.result.get())
        }
        for invalid in [["result": "done"], ["type": "clipboard_write"], ["id": "bad"], ["text": sample]] {
            let bad = reply.merging(invalid) { _, new in new }
            XCTAssertThrowsError(try PCInputClipboard.receipt(JSONSerialization.data(withJSONObject: bad)))
        }
    }

    func testPermissionsRequireBothInputAndAnExplicitClipboardCapability() throws {
        for capabilities: [String]? in [nil, [], ["input"], ["clipboard-v1"], ["input", "clipboard-runs-v1"]] {
            let result = try PCFeatures(platform: "windows", capabilities: capabilities)
            XCTAssertFalse(result.clipboard)
            XCTAssertFalse(result.styledClipboard)
        }
        let text = try PCFeatures(platform: "windows", capabilities: ["input", "clipboard-v1"])
        XCTAssertTrue(text.clipboard)
        XCTAssertFalse(text.styledClipboard)
        let both = ["input", "input-v1", "clipboard-v1", "clipboard-runs-v1"]
        let allowed = try PCFeatures(platform: "macos", capabilities: both, splitMode: .desktop)
        XCTAssertTrue(allowed.styledClipboard)
        let view = try PCFeatures(platform: "macos", capabilities: both, splitMode: .view)
        XCTAssertFalse(view.clipboard)
        XCTAssertFalse(view.styledClipboard)
    }

    func testTextRoundTripsWithoutLeakingIntoDescriptionsOrExceedingTheWireBudget() throws {
        let text = "Synthetic 私有草稿🙂\n"
        let value = try PCClipboardValue(text: text)
        let body = try value.packet(allowStyled: false).dropFirst(5)
        XCTAssertEqual(try PCClipboardValue.decode(Data(body), allowStyled: false), value)
        XCTAssertFalse(String(reflecting: value).contains(text))
        XCTAssertFalse(String(describing: value).contains("Synthetic"))
        XCTAssertNoThrow(try PCClipboardValue(text: String(repeating: "🙂", count: 4096)))
        for bad in ["", "x\0y", String(repeating: "🙂", count: 4096) + "a"] {
            XCTAssertThrowsError(try PCClipboardValue(text: bad))
        }
    }

    func testBodyAndEscapedMessageRejectDifferentLimitsBeforeExchange() throws {
        let line = String(repeating: "\n", count: 16_384)
        let value = try PCClipboardValue(text: line)
        XCTAssertThrowsError(try value.packet(allowStyled: false)) { error in
            XCTAssertEqual(error as? PCClipboardError, .messageSize)
            XCTAssertTrue(error.localizedDescription.contains("32 KiB"))
            XCTAssertFalse(error.localizedDescription.contains("16 KiB"))
        }
        XCTAssertThrowsError(try PCClipboardValue(text: line + " ")) { error in
            XCTAssertEqual(error as? PCClipboardError, .content)
            XCTAssertTrue(error.localizedDescription.contains("16 KiB"))
        }
        let overhead = try PCClipboardValue(text: "x").packet(allowStyled: false).count - OfficeWire.headerLength - 1
        let escapes = 16_384 - overhead
        let exact = String(repeating: "\n", count: escapes) + String(repeating: " ", count: overhead)
        let boundary = try PCClipboardValue(text: exact)
        let packet = try boundary.packet(allowStyled: false)
        XCTAssertEqual(packet.count, 32_768 + OfficeWire.headerLength)
        XCTAssertEqual(try PCClipboardValue.decode(Data(packet.dropFirst(5)), allowStyled: false), boundary)
        let tooLarge = try PCClipboardValue(text: exact.dropLast() + "\n")
        XCTAssertThrowsError(try tooLarge.packet(allowStyled: false)) { error in
            XCTAssertTrue(error.localizedDescription.contains("32 KiB"))
        }
    }

    func testClipboardAndTextInputKeepExactWhitespaceAndUnicodeBytes() throws {
        let block = "\t  甲  乙 \r\n\r\n\r\n空格　e\u{301}🙂  \n\n\n\n"
        let nearLimit = String(repeating: " ", count: 16_384 - block.utf8.count) + block
        let samples = ["\n\n", "\t \n\n\n  \t", String(repeating: "\n", count: 256),
                       block, String(repeating: block, count: 220), nearLimit]
        for text in samples {
            let value = try PCClipboardValue(text: text)
            let packet = try value.packet(allowStyled: false)
            let decoded = try PCClipboardValue.decode(Data(packet.dropFirst(5)), allowStyled: false)
            XCTAssertTrue(text.utf8.elementsEqual(decoded.text.utf8))
            for mode in [PCMode.desktop, .text] {
                let event = try ActionRecipe.textInput(text, textOnly: mode == .text)
                let wire = try event.packet(mode)
                let root = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(wire.dropFirst(5))) as? [String: String])
                XCTAssertEqual(root["type"], "text")
                XCTAssertTrue(try XCTUnwrap(root["text"]).utf8.elementsEqual(text.utf8))
            }
        }
        XCTAssertThrowsError(try PCClipboardValue(text: nearLimit + "\n"))
        XCTAssertThrowsError(try ActionRecipe.textInput(nearLimit + "\n", textOnly: true))
    }

    func testStyledRequestNeedsNegotiationAndValidUTF16Runs() throws {
        let plain = "文🙂字"
        let value = try PCClipboardValue(text: plain, runs: [.init(start: 0, length: 1, style: 3),
                                                                .init(start: 1, length: 2, style: 4)])
        let body = Data(try value.packet(allowStyled: true).dropFirst(5))
        XCTAssertEqual(try PCClipboardValue.decode(body, allowStyled: true), value)
        XCTAssertThrowsError(try PCClipboardValue.decode(body, allowStyled: false))
        XCTAssertThrowsError(try value.packet(allowStyled: false))
        for (start, length, style) in [(0, 2, 1), (2, 1, 1), (-1, 1, 1), (1, 0, 1), (4, 1, 1), (1, Int.max, 1),
                                      (Int.max, 1, 1), (0, 1, 8), (0, 1, 0), (0, 1, -1)] {
            XCTAssertThrowsError(try PCClipboardValue(text: plain, runs: [.init(start: start, length: length, style: style)]))
        }
        XCTAssertThrowsError(try PCClipboardValue(text: plain, runs: [.init(start: 0, length: 3, style: 1),
                                                                       .init(start: 1, length: 2, style: 2)]))
        XCTAssertThrowsError(try PCClipboardValue(text: String(repeating: "a", count: 129), runs:
            (0..<129).map { .init(start: $0, length: 1, style: 1) }))
    }

    func testRejectsPathsAttachmentsUnknownFieldsAndNonIntegerRuns() {
        for packet in [
            #"{"type":"names","names":["sample.txt"]}"#,
            #"{"type":"text","text":"sample","extra":1}"#,
            #"{"type":"text","text":"x","runs":[]}"#,
            #"{"type":"styled","text":"x","runs":[]}"#,
            #"{"type":"styled","text":"x","runs":[{"start":0,"length":1,"style":true}]}"#,
            #"{"type":"styled","text":"x","runs":[{"start":0.0,"length":1,"style":1}]}"#,
            #"{"type":"styled","text":"x","runs":[{"start":0,"length":1,"style":1,"url":"invalid"}]}"#
        ] {
            XCTAssertThrowsError(try PCClipboardValue.decode(Data(packet.utf8), allowStyled: true))
        }
    }
}
