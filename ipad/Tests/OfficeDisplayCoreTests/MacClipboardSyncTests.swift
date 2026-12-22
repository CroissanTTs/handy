#if os(macOS)
import XCTest
@testable import OfficeDisplayCore

@MainActor
final class MacClipboardSyncTests: XCTestCase {
    /// No general pasteboard, OS listeners, file reads or generated key events.
    final class Board {
        var count = 0
        var text: String? = "before connecting"
        var reads = 0, writes = 0
        var refuse = false, changeOnRead = false, changeBeforeWrite = false
        func copy(_ value: String?) { count += 1; text = value }
        @MainActor var source: MacClipboardSource {
            MacClipboardSource(revision: { self.count }, read: {
                self.reads += 1
                let current = self.text
                if self.changeOnRead { self.copy("during read") }
                return current
            }, write: { value, expected in
                if self.changeBeforeWrite { self.copy("during write") }
                guard self.count == expected, !self.refuse else { throw PCClipboardError.local }
                self.writes += 1
                self.copy(value.text)
                return self.count
            })
        }
    }

    private struct Pair {
        let a = Board(), b = Board()
        let viewer: MacClipboardSync
        let host: MacClipboardSync
        @MainActor init() throws {
            viewer = MacClipboardSync(controller: a.source)
            host = MacClipboardSync(host: b.source)
            XCTAssertTrue(try viewer.receive(host.greeting()).isEmpty)
        }
        @MainActor func send(_ text: String) throws {
            a.copy(text)
            let changes = try viewer.poll()
            XCTAssertEqual(changes.count, 1)
            let reply = try host.receive(XCTUnwrap(changes.first))
            XCTAssertEqual(reply.count, 1)
            XCTAssertTrue(try viewer.receive(XCTUnwrap(reply.first)).isEmpty)
        }
    }

    func testCopyOnEitherEndThenPasteRepeatedlyDoesNotRewriteEitherClipboard() async throws {
        let p = try Pair()
        for _ in 0..<30 {
            XCTAssertTrue(try p.viewer.poll().isEmpty)
            XCTAssertTrue(try p.host.poll().isEmpty)
        }
        XCTAssertEqual(p.a.reads + p.b.reads, 0)
        let text = "  甲\r\n\n\n 👩🏽‍💻\t  "
        try p.send(text)
        XCTAssertEqual(p.b.text.map { Array($0.utf8) }, Array(text.utf8))
        var pastes = [Bool]()
        for _ in 0..<3 { XCTAssertTrue(try p.viewer.paste { pastes.append($0) }.isEmpty) }
        XCTAssertEqual(pastes, [true, true, true])
        XCTAssertEqual(p.b.writes, 1)
        p.b.copy("乙")
        let back = try XCTUnwrap(p.host.poll().first)
        XCTAssertTrue(try p.viewer.receive(back).isEmpty)
        XCTAssertEqual(p.a.text, "乙")
        for _ in 0..<30 {
            XCTAssertTrue(try p.host.poll().isEmpty)
            XCTAssertTrue(try p.viewer.poll().isEmpty)
            XCTAssertTrue(try p.viewer.paste { pastes.append($0) }.isEmpty)
        }
        XCTAssertEqual(p.b.text, "乙")
        XCTAssertEqual(p.a.writes, 1)
        XCTAssertEqual(p.b.writes, 1)
        XCTAssertEqual(p.a.reads, 1)
        XCTAssertEqual(p.b.reads, 1)
        try p.send(text) // Even an identical string is a new intentional copy.
        XCTAssertEqual(p.b.writes, 2)
        XCTAssertEqual(p.b.text, text)
    }

    func testPasteBeforeNextPollUsesExactlyOneWriteAndOnlyItsAcknowledgment() async throws {
        let p = try Pair()
        var results = [Bool]()
        p.a.copy("one")
        let put = try XCTUnwrap(p.viewer.paste { results.append($0) }.first)
        XCTAssertTrue(results.isEmpty)
        XCTAssertTrue(try p.viewer.poll().isEmpty)
        let receipt = try XCTUnwrap(p.host.receive(put).first)
        XCTAssertEqual(p.b.text, "one")
        XCTAssertTrue(results.isEmpty)
        XCTAssertTrue(try p.viewer.receive(receipt).isEmpty)
        XCTAssertEqual(results, [true])
        XCTAssertThrowsError(try p.viewer.receive(receipt))
        XCTAssertEqual(results, [true])
    }

    func testSimultaneousCopiesCannotOverwriteOneAnotherOrReplay() async throws {
        let p = try Pair()
        p.a.copy("from controller")
        var results = [Bool]()
        let stale = try XCTUnwrap(p.viewer.paste { results.append($0) }.first)
        p.b.copy("from host")
        let reply = try p.host.receive(stale)
        XCTAssertEqual(reply.count, 2)
        for packet in reply { XCTAssertTrue(try p.viewer.receive(packet).isEmpty) }
        XCTAssertEqual(results, [false])
        XCTAssertEqual(p.a.text, "from controller")
        XCTAssertEqual(p.b.text, "from host")
        XCTAssertEqual(p.a.writes + p.b.writes, 0)
        XCTAssertTrue(try p.viewer.poll().isEmpty)
        XCTAssertTrue(try p.host.poll().isEmpty)
        try p.send("next")
        XCTAssertEqual(p.b.text, "next")
        XCTAssertEqual(p.b.writes, 1)
        _ = try p.host.receive(stale)
        XCTAssertEqual(p.b.writes, 1)
    }

    func testImmediatePasteAfterReturningToCanvasWaitsForTheBoundGreeting() async throws {
        for cancelled in [false, true] {
            let board = Board(), remote = Board()
            let previous = board.count
            board.copy("just copied")
            let client = MacClipboardSync(controller: board.source, lastActive: previous)
            let host = MacClipboardSync(host: remote.source)
            var results = [Bool]()
            XCTAssertTrue(try client.paste { results.append($0) }.isEmpty)
            XCTAssertEqual(board.reads, 0)
            XCTAssertTrue(results.isEmpty)
            if cancelled {
                client.close()
                XCTAssertEqual(results, [false])
                XCTAssertThrowsError(try client.receive(host.greeting()))
            } else {
                let put = try XCTUnwrap(client.receive(host.greeting()).first)
                XCTAssertTrue(results.isEmpty)
                XCTAssertTrue(try client.receive(XCTUnwrap(host.receive(put).first)).isEmpty)
                XCTAssertEqual(results, [true])
                XCTAssertEqual(remote.text, "just copied")
            }
        }
    }

    func testPasteWhilePreviousUpdateIsInFlightWaitsForTheNewCopyOnly() async throws {
        let p = try Pair()
        p.a.copy("previous")
        let first = try XCTUnwrap(p.viewer.poll().first)
        p.a.copy("new")
        var results = [Bool]()
        XCTAssertTrue(try p.viewer.paste { results.append($0) }.isEmpty)
        XCTAssertTrue(results.isEmpty)
        let followup = try XCTUnwrap(p.viewer.receive(XCTUnwrap(p.host.receive(first).first)).first)
        XCTAssertTrue(results.isEmpty)
        XCTAssertTrue(try p.viewer.receive(XCTUnwrap(p.host.receive(followup).first)).isEmpty)
        XCTAssertEqual(results, [true])
        XCTAssertEqual(p.b.text, "new")
    }

    func testCrossingUnobservedChangesDoNotRebaseAnOldCopyOnNewHostContent() async throws {
        for alreadyInFlight in [false, true] {
            let p = try Pair()
            p.a.copy("controller")
            let stale = alreadyInFlight ? try XCTUnwrap(p.viewer.poll().first) : nil
            if alreadyInFlight { p.a.copy("queued before the host copy") }
            p.b.copy("newer host menu copy")
            let messages = try stale.map { try p.host.receive($0) } ?? p.host.poll()
            for message in messages { XCTAssertTrue(try p.viewer.receive(message).isEmpty) }
            var paste = [Bool]()
            for _ in 0..<3 {
                XCTAssertTrue(try p.viewer.poll().isEmpty)
                XCTAssertTrue(try p.viewer.paste { paste.append($0) }.isEmpty)
            }
            XCTAssertEqual(paste, [true, true, true])
            XCTAssertEqual(p.a.writes + p.b.writes, 0)
            XCTAssertEqual(p.b.text, "newer host menu copy")
            try p.send("new explicit copy")
            XCTAssertEqual(p.b.text, "new explicit copy")
        }
    }

    func testUnsentLocalCopyIsPreservedAndInFlightChangesCoalesce() async throws {
        let p = try Pair()
        p.b.copy("older")
        let transfer = try XCTUnwrap(p.host.poll().first)
        p.a.copy("local")
        XCTAssertTrue(try p.viewer.receive(transfer).isEmpty)
        XCTAssertEqual(p.a.text, "local")
        XCTAssertTrue(try p.viewer.poll().isEmpty)
        p.a.copy("deliberate new copy")
        let first = try XCTUnwrap(p.viewer.poll().first)
        var results = [Bool]()
        XCTAssertTrue(try p.viewer.paste { results.append($0) }.isEmpty)
        p.a.copy("intermediate")
        p.a.copy("last")
        XCTAssertTrue(try p.viewer.poll().isEmpty)
        let ack = try XCTUnwrap(p.host.receive(first).first)
        let newest = try XCTUnwrap(p.viewer.receive(ack).first)
        XCTAssertEqual(results, [false])
        let second = try XCTUnwrap(p.host.receive(newest).first)
        XCTAssertTrue(try p.viewer.receive(second).isEmpty)
        XCTAssertEqual(p.a.reads, 2)
        XCTAssertEqual(p.b.writes, 2)
        XCTAssertEqual(p.b.text, "last")
    }

    func testNonTextInvalidatesOldVersionAndIsNeverSharedOrPastedOver() async throws {
        let p = try Pair()
        try p.send("a")
        p.b.copy(nil)
        let event = try XCTUnwrap(p.host.poll().first)
        guard case .change(_, nil) = event else { return XCTFail("Only the revision may be sent") }
        XCTAssertTrue(try p.viewer.receive(event).isEmpty)
        XCTAssertEqual(p.a.writes, 0)
        XCTAssertEqual(p.a.text, "a")
        p.a.copy(String(repeating: "x", count: 16_385))
        XCTAssertTrue(try p.viewer.poll().isEmpty)
        p.a.copy("a\0b")
        XCTAssertTrue(try p.viewer.poll().isEmpty)
        p.a.copy(nil)
        XCTAssertTrue(try p.viewer.poll().isEmpty)
        XCTAssertEqual(p.b.writes, 1)
    }

    func testChangeDuringReadingOrWritingCannotReturnStaleText() async throws {
        let p = try Pair()
        p.a.changeOnRead = true
        p.a.copy("original")
        XCTAssertTrue(try p.viewer.poll().isEmpty)
        p.a.changeOnRead = false
        let put = try XCTUnwrap(p.viewer.poll().first)
        p.b.changeBeforeWrite = true
        let reply = try p.host.receive(put)
        XCTAssertEqual(p.b.text, "during write")
        XCTAssertEqual(p.b.writes, 0)
        for msg in reply { XCTAssertTrue(try p.viewer.receive(msg).isEmpty) }
        XCTAssertTrue(try p.viewer.poll().isEmpty)
    }

    func testFailedWriteOrCancelledSyncCannotPasteOrRetryOldText() async throws {
        for cancel in [true, false] {
            let p = try Pair()
            p.b.refuse = true
            var result = [Bool]()
            p.a.copy("test")
            let request = try XCTUnwrap(p.viewer.paste { result.append($0) }.first)
            let receipt = try XCTUnwrap(p.host.receive(request).first)
            if cancel {
                p.viewer.close()
                XCTAssertThrowsError(try p.viewer.receive(receipt))
            } else {
                XCTAssertTrue(try p.viewer.receive(receipt).isEmpty)
                XCTAssertTrue(try p.viewer.poll().isEmpty)
            }
            XCTAssertEqual(result, [false])
            XCTAssertEqual(p.b.writes, 0)
        }
    }

    func testWirePreservesBytesAndRejectsPartialOrUnexpectedFields() async throws {
        let version = UUID(), id = UUID()
        let value = try PCClipboardValue(text: "  甲\n\n\n\t👨🏼‍💻\r\n   ")
        let packets: [PCClipboardUpdate] = [.ready(version), .change(version, value), .change(version, nil),
            .put(id, version, value), .result(id, version, .ok), .result(id, version, .conflict),
            .result(id, version, .failed)]
        for packet in packets {
            let bytes = try packet.packet()
            XCTAssertEqual(try OfficeWire.header(bytes.prefix(5)).payloadBytes, bytes.count - 5)
            XCTAssertEqual(try PCClipboardUpdate.decode(bytes.dropFirst(5)), packet)
        }
        var padded = try JSONSerialization.data(withJSONObject: [
            "type": "sync_ready", "rev": version.uuidString.lowercased()
        ])
        padded.append(Data(repeating: 32, count: 32_768 - padded.count))
        XCTAssertEqual(try PCClipboardUpdate.decode(padded), .ready(version))
        padded.append(32)
        XCTAssertThrowsError(try PCClipboardUpdate.decode(padded))
        let plain = try PCClipboardValue(text: String(repeating: "🙂", count: 4096))
        let packet = try PCClipboardUpdate.put(id, version, plain).packet()
        XCTAssertEqual(try PCClipboardUpdate.decode(packet.dropFirst(5)), .put(id, version, plain))
        let escaped = try PCClipboardValue(text: String(repeating: "\n", count: 16_384))
        XCTAssertThrowsError(try PCClipboardUpdate.put(id, version, escaped).packet())
        for item: [String: Any] in [
            ["type": "sync_ready", "rev": "abc"], ["type": "sync_ready", "rev": version.uuidString, "extra": 1],
            ["type": "sync_change", "rev": version.uuidString, "text": NSNull()],
            ["type": "sync_change", "rev": version.uuidString, "text": ""],
            ["type": "sync_change", "rev": version.uuidString, "file": "skip"],
            ["type": "sync_put", "id": id.uuidString, "base": version.uuidString, "text": "a\0b"],
            ["type": "sync_put", "id": id.uuidString, "base": version.uuidString, "text": String(repeating: "x", count: 16385)],
            ["type": "sync_result", "id": id.uuidString, "rev": version.uuidString, "result": "done"],
            ["type": "get"], ["type": "clipboard_write", "text": "oops", "id": id.uuidString]
        ] {
            let bytes = try JSONSerialization.data(withJSONObject: item)
            XCTAssertThrowsError(try PCClipboardUpdate.decode(bytes))
        }
    }

    func testOnlyControlWithReadWriteAndExplicitOptInCanSync() async throws {
        let base = ["input", "input-v1", "clipboard-v1", "clipboard-text-read-v1", "clipboard-sync-v1"]
        XCTAssertTrue(try PCFeatures(platform: "windows", capabilities: base, splitMode: .desktop).clipboardSync)
        for removed in base {
            let subset = base.filter { $0 != removed }
            XCTAssertFalse(try PCFeatures(platform: "windows", capabilities: subset, splitMode: .desktop).clipboardSync)
        }
        XCTAssertTrue(try PCFeatures(platform: "macos", capabilities: base.filter { $0 != "clipboard-text-read-v1" },
                                    splitMode: .desktop).clipboardSync)
        XCTAssertFalse(try PCFeatures(platform: "macos", capabilities: base).clipboardSync)
        XCTAssertFalse(try PCFeatures(platform: "windows", capabilities: base, splitMode: .view).clipboardSync)
        XCTAssertTrue(PCChannel.clipboardSync.needsSession)
    }
}
#endif
