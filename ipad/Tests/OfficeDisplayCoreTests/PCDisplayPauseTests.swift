import Foundation
import XCTest
@testable import OfficeDisplayCore

final class PCDisplayPauseTests: XCTestCase {
    func testSharedDisplayPauseVectors() throws {
        struct Offer: Decodable {
            let platform: String?, capabilities: [String], display: Bool, enabled: Bool
        }
        struct Packet: Decodable {
            let reply: Bool, payload: String, paused: Bool?, packet_hex: String?
        }
        struct Step: Decodable {
            let want: Bool?, reply: Bool?, emit: Bool?, blocked: Bool?, error: Bool?
        }
        struct Trace: Decodable { let name: String, steps: [Step] }
        struct Vectors: Decodable {
            let schema: Int, capability: String, lane: String, kind: String
            let offers: [Offer], packets: [Packet], reject: [Packet], traces: [Trace]
        }
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let data = try Data(contentsOf: root.appendingPathComponent("docs/protocol/display-pause-v1.json"))
        let vectors = try JSONDecoder().decode(Vectors.self, from: data)
        XCTAssertEqual(vectors.schema, 1)
        XCTAssertEqual(vectors.capability, PCDisplayPause.capability)
        XCTAssertEqual(vectors.lane, "desktop")
        XCTAssertEqual(vectors.kind, "J")
        XCTAssertEqual(vectors.offers.count, 6)
        for offer in vectors.offers {
            let features = try PCFeatures(platform: offer.platform, capabilities: offer.capabilities)
            XCTAssertEqual(offer.display && features.canPauseDisplay, offer.enabled)
        }
        XCTAssertEqual(vectors.packets.count, 4)
        for vector in vectors.packets {
            let payload = Data(vector.payload.utf8)
            let wire = try PCDisplayPause.packet(XCTUnwrap(vector.paused), reply: vector.reply)
            let header = try OfficeWire.header(wire.prefix(5))
            XCTAssertEqual(header.kind, .json)
            XCTAssertEqual(header.payloadBytes, payload.count)
            XCTAssertEqual(try PCDisplayPause.value(payload, reply: vector.reply), vector.paused)
            let canonical = Data(wire.prefix(5)) + payload
            XCTAssertEqual(canonical.map { String(format: "%02x", $0) }.joined(), vector.packet_hex)
        }
        XCTAssertEqual(vectors.reject.count, 14)
        for item in vectors.reject {
            XCTAssertThrowsError(try PCDisplayPause.value(Data(item.payload.utf8), reply: item.reply))
        }
        XCTAssertEqual(vectors.traces.count, 5)
        for trace in vectors.traces {
            var state = PCDisplayPause()
            var desired = false
            for step in trace.steps {
                XCTAssertNotEqual(step.want == nil, step.reply == nil, trace.name)
                if step.error == true {
                    let invalid = try XCTUnwrap(step.reply)
                    XCTAssertThrowsError(try state.confirm(invalid), trace.name)
                    break
                }
                if let value = step.want { desired = value }
                if let value = step.reply { try state.confirm(value) }
                XCTAssertEqual(state.request(desired), step.emit, trace.name)
                XCTAssertEqual(state.blocksMedia, step.blocked, trace.name)
            }
        }
    }

    func testUnnegotiatedResumeOfferKeepsTheOriginalPauseAndInputOrder() throws {
        // A-074 is a draft. Advertising it must not opt a current client in.
        for extra in [[], ["display-resume-fence-v1"]] {
            let capabilities = [PCDisplayPause.capability, "input", "input-v1"] + extra
            let features = try PCFeatures(platform: "windows", capabilities: capabilities, splitMode: .desktop)
            XCTAssertTrue(features.canPauseDisplay && features.splitInput)
            var input = PCInputResume(features)
            var state = PCDisplayPause()
            XCTAssertTrue(input.pause())
            for paused in [true, false] {
                let request = try XCTUnwrap(state.request(paused))
                let data = try PCDisplayPause.packet(request).dropFirst(5)
                let json = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
                XCTAssertEqual(Set(json.keys), ["type", "paused"])
                XCTAssertEqual(json["type"] as? String, "display_pause")
                XCTAssertEqual(json["paused"] as? Bool, paused)
                try state.confirm(paused)
            }
            XCTAssertFalse(input.fence())
            XCTAssertTrue(input.waiting)
            // A cursor may retire the first picture before the host sees an ACK.
            var presentation = PCPresentation()
            try presentation.decoded(.max, at: 1)
            try presentation.decoded(0, at: 1.01, includesPixels: false)
            XCTAssertTrue(presentation.accept(0, at: 1.02))
            XCTAssertFalse(presentation.accept(.max, at: 1.03))
            XCTAssertEqual(presentation.stats.coalesced, 1)
            XCTAssertEqual(presentation.stats.cursorOnly, 0)
            XCTAssertTrue(input.presented())
            XCTAssertTrue(input.waitingForFence)
            XCTAssertTrue(input.fence())
            XCTAssertFalse(input.waiting)
            XCTAssertFalse(input.fence())
        }
        let alone = try PCFeatures(platform: "windows", capabilities: ["display-resume-fence-v1", "input", "input-v1"],
                                   splitMode: .desktop)
        XCTAssertFalse(alone.canPauseDisplay)
    }

    func testOnlySplitWindowsInputWaitsForAPostPresentationFence() throws {
        let full = [PCDisplayPause.capability, "input", "input-v1"]
        for (platform, caps, mode) in [
            ("windows", full, PCMode.view as PCMode?), ("windows", full, nil),
            ("windows", [PCDisplayPause.capability], .desktop),
            ("macos", full, .desktop), ("windows", ["input", "input-v1"], .desktop)
        ] {
            let features = try PCFeatures(platform: platform, capabilities: caps, splitMode: mode)
            var resume = PCInputResume(features)
            XCTAssertFalse(resume.pause())
            XCTAssertFalse(resume.waiting)
            XCTAssertFalse(resume.presented())
            XCTAssertFalse(resume.fence())
        }

        let windows = try PCFeatures(platform: "windows", capabilities: full, splitMode: .desktop)
        var resume = PCInputResume(windows)
        XCTAssertFalse(resume.waiting)
        XCTAssertFalse(resume.presented())  // Initial desktop.
        XCTAssertTrue(resume.pause())
        XCTAssertTrue(resume.waiting)
        XCTAssertFalse(resume.fence())      // A marker from old geometry.
        XCTAssertFalse(resume.pause())      // Switched away again before any image.
        XCTAssertTrue(resume.presented())
        XCTAssertTrue(resume.waitingForFence)
        XCTAssertFalse(resume.presented())  // Extra pictures never extend the deadline.
        XCTAssertFalse(resume.pause())
        XCTAssertTrue(resume.waitingForFence)
        XCTAssertTrue(resume.fence())
        XCTAssertFalse(resume.waiting)
        XCTAssertFalse(resume.fence())
        XCTAssertTrue(resume.pause())
        XCTAssertFalse(resume.fence())
        XCTAssertTrue(resume.presented())
        XCTAssertTrue(resume.fence())
    }

    func testReturningBeforeWindowsInputFenceStillRequiresOneFreshBase() throws {
        var state = PCDisplayPause()
        XCTAssertNil(state.request(false, waitingForFence: true))
        XCTAssertFalse(state.blocksMedia)
        for _ in 0..<6 {
            XCTAssertNil(state.request(true, waitingForFence: true))
            XCTAssertTrue(state.blocksMedia)
            XCTAssertNil(state.pending)
            XCTAssertNil(state.request(false, waitingForFence: true))
            XCTAssertTrue(state.blocksMedia)
        }
        XCTAssertThrowsError(try state.confirm(true))
        XCTAssertEqual(state.request(false), true)
        XCTAssertNil(state.request(false))
        try state.confirm(true)
        XCTAssertEqual(state.request(false), false)
        XCTAssertTrue(state.blocksMedia)
        try state.confirm(false)
        XCTAssertNil(state.request(false))
        XCTAssertFalse(state.blocksMedia)
    }

    func testStayingInBackgroundThroughFenceDoesNotWakeTheHost() throws {
        var state = PCDisplayPause()
        XCTAssertNil(state.request(true, waitingForFence: true))
        XCTAssertEqual(state.request(true), true)
        try state.confirm(true)
        XCTAssertNil(state.request(true))
        XCTAssertTrue(state.blocksMedia)
        XCTAssertEqual(state.request(false), false)
        try state.confirm(false)
        XCTAssertFalse(state.blocksMedia)
    }

    func testOnlyExplicitDisplayCapabilityChangesTheWire() throws {
        let name = PCDisplayPause.capability
        for platform in ["macos", "windows"] {
            XCTAssertFalse(try PCFeatures(platform: platform, capabilities: nil).canPauseDisplay)
            XCTAssertFalse(try PCFeatures(platform: platform, capabilities: ["reconfigure", "h264"]).canPauseDisplay)
            XCTAssertTrue(try PCFeatures(platform: platform, capabilities: [name]).canPauseDisplay)
            let view = try PCFeatures(platform: platform, capabilities: [name], splitMode: .view)
            XCTAssertTrue(view.canPauseDisplay)
            XCTAssertFalse(view.input)
        }
        XCTAssertFalse(try PCFeatures(platform: nil, capabilities: [name]).canPauseDisplay)
    }

    func testRapidSwitchesHaveOneOutstandingRequestAndPreserveFinalIntent() throws {
        var state = PCDisplayPause()
        XCTAssertNil(state.request(false))
        XCTAssertEqual(state.request(true), true)
        XCTAssertTrue(state.blocksMedia)
        XCTAssertNil(state.request(false))
        XCTAssertNil(state.request(true))
        XCTAssertThrowsError(try state.confirm(false))
        XCTAssertTrue(state.blocksMedia)
        try state.confirm(true)
        XCTAssertNil(state.request(true))
        XCTAssertEqual(state.request(false), false)
        XCTAssertTrue(state.blocksMedia)
        XCTAssertNil(state.request(true))
        try state.confirm(false)
        XCTAssertEqual(state.request(true), true)
        try state.confirm(true)
        XCTAssertThrowsError(try state.confirm(true))
        XCTAssertEqual(state.request(false), false)
        try state.confirm(false)
        XCTAssertFalse(state.blocksMedia)
    }

    func testPauseAndConfirmRequireMatchingTypeAndBoolean() throws {
        for ack in [false, true] {
            for flag in [false, true] {
                let data = try PCDisplayPause.packet(flag, reply: ack)
                XCTAssertEqual(try OfficeWire.header(data.prefix(5)).kind, .json)
                XCTAssertEqual(try PCDisplayPause.value(Data(data.dropFirst(5)), reply: ack), flag)
                XCTAssertThrowsError(try PCDisplayPause.value(Data(data.dropFirst(5)), reply: !ack))
            }
            let name = ack ? "display_paused" : "display_pause"
            for bad in ["", ",\"paused\":0", ",\"paused\":\"true\"", ",\"paused\":null", ",\"paused\":1"] {
                let data = Data("{\"type\":\"\(name)\"\(bad)}".utf8)
                XCTAssertThrowsError(try PCDisplayPause.value(data, reply: ack))
            }
        }
    }

    #if os(macOS)
    func testOnlyPrimaryDesktopCanReceiveDisplayPause() {
        var state = MacSplitState(parent: "display")
        XCTAssertTrue(state.configure(controller: false, request: true, allowed: true))
        state.announce()
        XCTAssertTrue(state.bind(parent: "display"))
        XCTAssertTrue(state.accepts("display_pause", fromInput: false))
        XCTAssertFalse(state.accepts("display_pause", fromInput: true))
        XCTAssertFalse(state.accepts("display_paused", fromInput: false))
        XCTAssertTrue(MacSplitState().accepts("display_pause", fromInput: false))
    }
    #endif
}
