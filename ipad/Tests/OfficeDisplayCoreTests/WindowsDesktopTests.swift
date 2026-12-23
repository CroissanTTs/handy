#if os(macOS)
import XCTest
@testable import OfficeDisplayCore

/// Isolated, independently approved desktop connections to the reviewed Windows peer.
final class WindowsDesktopTests: XCTestCase {
    @MainActor
    func testReadOnlyWindowsPresence() async throws {
        guard ProcessInfo.processInfo.environment["HANDY_PC_RC20_FIXTURE"] == "1" else {
            throw XCTSkip("Run --sessions-only presence with a reviewed Windows receiver")
        }
        let peer = try AppleLoopbackPeer.external(self)
        let (port, key, pin) = try await peer.pair()
        let supported = ProcessInfo.processInfo.environment["HANDY_PC_RC24_FIXTURE"] == "1"
        let result = await PCDesktopPresence.check(host: "127.0.0.1", port: port, pin: pin,
                                                    identity: key, preference: .system)
        XCTAssertEqual(result, supported ? .idle : .unsupported)
    }

    @MainActor
    func testSwiftViewerHandsOffWindowsDesktop() async throws {
        guard ProcessInfo.processInfo.environment["HANDY_PC_RC20_FIXTURE"] == "1" else {
            throw XCTSkip("Use scripts/check-apple-windows.py --rc15 --rc15-20 --sessions-only handoff")
        }
        let peer = try AppleLoopbackPeer.external(self)
        let (port, owner, pin) = try await peer.pair()
        let (_, next, secondPin) = try await peer.pair()
        XCTAssertEqual(pin, secondPin)
        let host = "127.0.0.1"
        func wait(_ label: String, _ check: () -> Bool) async throws {
            for _ in 0..<400 {
                if check() { return }
                try await Task.sleep(nanoseconds: 20_000_000)
            }
            XCTFail("Timed out at \(label)")
            throw CocoaError(.fileReadUnknown)
        }
        func marker(_ name: String) async throws {
            try await wait(name) { FileManager.default.fileExists(atPath: peer.folder.appendingPathComponent(name).path) }
        }
        func mark(_ name: String) throws {
            try Data().write(to: peer.folder.appendingPathComponent(name), options: .withoutOverwriting)
        }
        var visible = false, ended = false
        let first = PCConnection(host: host, port: port, pin: pin, identity: owner, mode: .desktop,
                                 pair: false, validateBinding: { true }) {
            switch $0 {
            case .frame: visible = true
            case .closed: ended = true
            case .reconnecting, .check: XCTFail("Displaced viewer retried or asked to pair")
            default: break
            }
        }
        var endedReasons = [PCInterruptionReason]()
        first.onInterruption = { endedReasons.append($0) }
        first.start()
        defer { first.stop() }
        try await wait("owner frame") { visible }
        first.input(.text("owner"))
        try await marker("ready")

        func conflict(_ mode: PCMode = .desktop) async throws -> PCDesktopNotice {
            var result: PCDesktopNotice?, closed = false
            let contender = PCConnection(host: host, port: port, pin: pin, identity: next, mode: mode,
                                         pair: false, validateBinding: { true }) {
                switch $0 {
                case .closed: closed = true
                case .reconnecting, .frame, .check: XCTFail("A conflict changed the desktop")
                default: break
                }
            }
            contender.onDesktopConflict = { result = $0 }
            contender.start()
            defer { contender.stop() }
            try await wait("occupancy") { closed }
            XCTAssertFalse(ended)
            return try XCTUnwrap(result)
        }

        let protected = try await conflict()
        XCTAssertEqual(protected.reason, .active)
        XCTAssertFalse(protected.mayRelease)
        try mark("allow")
        try await marker("allowed")
        let viewOnly = try await conflict(.view)
        XCTAssertFalse(viewOnly.mayRelease)
        let cancelled = try await conflict()
        XCTAssertEqual(cancelled.reason, .active)
        XCTAssertTrue(cancelled.mayRelease)
        // Dismissing leaves the original desktop usable. The next explicit
        // connection obtains its own offer for the paused owner.
        first.input(.key(0x12a, true))
        first.input(.text("still-active"))
        try await marker("retained")
        first.enterBackground()
        try await marker("parked")
        let offer = try await conflict()
        XCTAssertEqual(offer.reason, .paused)
        XCTAssertTrue(offer.mayRelease)
        try await offer.release(host: host, port: port, pin: pin, identity: next, preference: .system, current: { true })
        first.enterForeground()
        try await wait("terminal disconnect") { ended }

        var delivered = false
        let replacement = PCConnection(host: host, port: port, pin: pin, identity: next, mode: .desktop,
                                       pair: false, validateBinding: { true }) {
            switch $0 {
            case .frame: delivered = true
            case .reconnecting, .check, .closed: XCTFail("Confirmed handoff required another approval")
            default: break
            }
        }
        replacement.start()
        defer { replacement.stop() }
        try await wait("replacement") { delivered }
        replacement.input(.text("replacement"))
        try await marker("received")
        let optedIn = ProcessInfo.processInfo.environment["HANDY_TEST_END_OFFERED"] == "1"
        XCTAssertEqual(endedReasons, [optedIn ? .replaced : .hostEnded])
    }

    @MainActor
    func testSwiftViewerSwitchesWindowsHosts() async throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HANDY_PC_RC12_FIXTURE"] == "1", let path = env["HANDY_TABS_VIEWER"] else {
            throw XCTSkip("Use scripts/check-apple-windows.py --rc15 --rc15-12 --sessions-only")
        }
        let root = URL(fileURLWithPath: path)
        func wait(_ name: String, for condition: () -> Bool) async throws {
            for _ in 0..<400 {
                if condition() { return }
                try await Task.sleep(nanoseconds: 20_000_000)
            }
            XCTFail("Timed out at \(name)")
            throw CocoaError(.fileReadUnknown)
        }
        func marker(_ name: String) async throws {
            try await wait(name) { FileManager.default.fileExists(atPath: root.appendingPathComponent(name).path) }
        }
        var frames = [0, 0], links = [0, 0]
        var suspended = false
        var changes = [Bool]()
        func connect(_ index: Int) async throws -> PCConnection {
            let folder = root.appendingPathComponent(String(index))
            let text = try String(contentsOf: folder.appendingPathComponent("port"), encoding: .utf8)
            let peer = AppleLoopbackPeer(test: self, folder: folder, port: try XCTUnwrap(UInt16(text)))
            let (port, key, pin) = try await peer.pair()
            let connection = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                mode: index == 0 ? .desktop : .view, pair: false, autoReconnect: false) { event in
                switch event {
                case .features(let info):
                    links[index] += 1
                    XCTAssertTrue(info.canPauseDisplay && !info.macOS && info.splitDesktop)
                    XCTAssertEqual(info.splitInput, index == 0)
                    XCTAssertEqual(info.input, index == 0)
                case .frame: frames[index] += 1
                case .waitingForInput(let waiting):
                    XCTAssertEqual(index, 0)
                    suspended = waiting
                    changes.append(waiting)
                case .check, .paired, .temporaryPair, .restored, .reconnecting, .closed:
                    XCTFail("A tab changed its original connection")
                default: break
                }
            }
            connection.start()
            return connection
        }
        let a = try await connect(0)
        defer { a.stop() }
        try await wait("A frame") { frames[0] > 0 }
        a.input(.key(0x19d, true))
        a.input(.click(20, 30, 1, true))
        try await marker("held")
        a.enterBackground()
        try await marker("idle")
        a.input(.text("background"))
        let initial = frames[0]
        let b = try await connect(1)
        defer { b.stop() }
        try await wait("B frame") { frames[1] > 0 }
        b.input(.text("read-only"))
        try await Task.sleep(nanoseconds: 16_000_000_000)
        XCTAssertEqual(initial, frames[0])
        XCTAssertTrue(suspended)
        b.enterBackground()
        try await marker("parked")
        let other = frames[1]
        a.enterForeground()
        try await wait("A replacement") { frames[0] > initial }
        XCTAssertTrue(suspended) // Host deliberately delays its fence.
        a.input(.text("too early"))
        // Drop the replacement while its Windows input fence is still on
        // the other socket. No later motion is available to unstick the UI.
        let interrupted = frames[0]
        a.enterBackground()
        a.enterForeground()
        a.input(.text("old replacement"))
        try await wait("fresh A after switching during the input fence") { frames[0] > interrupted && !suspended }
        XCTAssertEqual(changes, [true, false])
        a.input(.text("first"))
        try await marker("returned")

        let resumed = frames[0]
        for _ in 0..<6 {
            a.enterBackground()
            a.enterForeground()
        }
        try await wait("rapid return") { frames[0] > resumed && !suspended && changes.count >= 4 }
        XCTAssertEqual(changes, [true, false, true, false])
        XCTAssertEqual(other, frames[1])
        b.stop()
        try await marker("closed")
        a.input(.key(0x12a, true))
        a.input(.text("last"))
        try await marker("done")
        a.stop()
        try await marker("released")
        XCTAssertEqual(links, [1, 1])
    }
}
#endif
