import XCTest
@testable import OfficeDisplayCore

final class PCClipboardTests: XCTestCase {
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
        XCTAssertThrowsError(try PCClipboardValue(text: String(repeating: "\n", count: 16384)).packet(allowStyled: false))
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
