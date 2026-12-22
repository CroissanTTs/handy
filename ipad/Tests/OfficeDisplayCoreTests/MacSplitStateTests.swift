import XCTest
@testable import OfficeDisplayCore

final class MacSplitStateTests: XCTestCase {
    func testUnannouncedAndDuplicateCannotBind() {
        var gate = MacSplitState(parent: "display")
        XCTAssertFalse(gate.configure(controller: true, request: true, allowed: true))
        XCTAssertFalse(gate.configure(controller: false, request: nil, allowed: true))
        XCTAssertTrue(gate.configure(controller: false, request: true, allowed: true))
        XCTAssertFalse(gate.bind(parent: "display"))
        gate.announce()
        XCTAssertFalse(gate.bind(parent: "other"))
        XCTAssertFalse(gate.accepts("clipboard_write", fromInput: true))
        XCTAssertTrue(gate.bind(parent: "display"))
        XCTAssertFalse(gate.bind(parent: "display"))
        for input in ["key","move_abs","move","pointer_button","pointer_wheel","text","button","wheel","clipboard_write"] {
            XCTAssertTrue(gate.accepts(input,fromInput: true))
            XCTAssertFalse(gate.accepts(input,fromInput: false))
        }
        for media in ["config","video_error","ack","desktop_end_support"] {
            XCTAssertTrue(gate.accepts(media,fromInput: false))
            XCTAssertFalse(gate.accepts(media,fromInput: true))
        }
        XCTAssertTrue(gate.accepts("pong",fromInput: true))
        XCTAssertTrue(gate.accepts("stop",fromInput: true))
        XCTAssertFalse(gate.accepts("upload",fromInput: true))
    }

    func testReadOnlyCannotUpgradeThroughReconfigure() {
        for (allowed,requested) in [(true,false),(false,true),(false,false)] {
            var gate = MacSplitState(parent: "display")
            XCTAssertTrue(gate.configure(controller: false,request: requested,allowed: allowed))
            gate.announce()
            XCTAssertFalse(gate.control)
            XCTAssertFalse(gate.bind(parent: "display"))
            XCTAssertFalse(gate.configure(controller: false,request: true,allowed: true))
            XCTAssertTrue(gate.configure(controller: false,request: nil,allowed: true))
            XCTAssertFalse(gate.accepts("key",fromInput: true))
            XCTAssertFalse(gate.accepts("key",fromInput: false))
            XCTAssertFalse(gate.accepts("clipboard_write", fromInput: true))
        }
    }

    func testLegacyMainChannelOnly() {
        var gate = MacSplitState()
        XCTAssertFalse(gate.enabled)
        XCTAssertFalse(gate.bind(parent: "display"))
        XCTAssertFalse(gate.configure(controller: false,request: true,allowed: true))
        XCTAssertTrue(gate.configure(controller: true,request: nil,allowed: true))
        XCTAssertTrue(gate.accepts("button",fromInput: false))
        XCTAssertFalse(gate.accepts("button",fromInput: true))
        XCTAssertFalse(gate.accepts("clipboard_write", fromInput: false))
        XCTAssertFalse(gate.accepts("clipboard_write", fromInput: true))
    }
}
