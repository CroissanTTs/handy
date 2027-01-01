#if os(macOS)
import CryptoKit
import Network
import XCTest
@testable import OfficeDisplayCore

final class MacPairingTests: XCTestCase {
    @MainActor
    private final class Ledger {
        var bytes: Data?
        var canWrite = true
        let pin = String(repeating: "2d", count: 32)

        func open(_ fingerprint: String? = nil) throws -> MacPairings {
            try MacPairings(host: fingerprint ?? pin, data: bytes) { old, new in
                guard self.canWrite, self.bytes == old else { throw MacPairings.Failure.changed }
                self.bytes = new
            }
        }
    }

    @MainActor
    func testTrustSurvivesReopeningAndOnlyMatchesThisHostAndSignedPeer() async throws {
        let ledger = Ledger()
        let a = Curve25519.Signing.PrivateKey().publicKey.rawRepresentation.hex
        let b = Curve25519.Signing.PrivateKey().publicKey.rawRepresentation.hex
        let book = try ledger.open()
        try book.remember(key: a, name: "Handy Apple", display: true, input: false)
        let next = try ledger.open()
        XCTAssertEqual(next.peers.first?.id, a)
        XCTAssertTrue(next.peer(a)?.display == true)
        XCTAssertFalse(next.peer(a)?.input == true)
        XCTAssertNil(next.peer(b))
        try next.remember(key: b, name: "Handy Apple", display: false, input: true)
        XCTAssertEqual(try ledger.open().peers.count, 2)
        XCTAssertThrowsError(try ledger.open(String(repeating: "93", count: 32)))
        try next.remove(a)
        XCTAssertNil(try ledger.open().peer(a))
        XCTAssertEqual(try ledger.open().peers.map(\.id), [b])
        XCTAssertThrowsError(try book.remember(key: a, name: "old", display: true, input: true))
        XCTAssertNil(try ledger.open().peer(a))
    }

    @MainActor
    func testFailedWriteAndInvalidDataNeverGrantOrSilentlyResetTrust() async throws {
        let ledger = Ledger()
        let book = try ledger.open()
        let key = Curve25519.Signing.PrivateKey().publicKey.rawRepresentation.hex
        ledger.canWrite = false
        XCTAssertThrowsError(try book.remember(key: key, name: "Viewer", display: true, input: true))
        XCTAssertTrue(book.peers.isEmpty)
        XCTAssertNil(ledger.bytes)
        ledger.canWrite = true
        for invalid in ["", "network-address", String(key.dropLast()), String(repeating: "Z", count: 64)] {
            XCTAssertThrowsError(try book.remember(key: invalid, name: "Viewer", display: true, input: true))
        }
        XCTAssertThrowsError(try book.remember(key: key, name: "bad\nlabel", display: true, input: true))
        XCTAssertThrowsError(try book.remember(key: key, name: "Viewer", display: false, input: false))
        try book.remember(key: key, name: "Viewer", display: true, input: false)
        let saved = try XCTUnwrap(ledger.bytes)
        ledger.canWrite = false
        XCTAssertThrowsError(try book.remove(key))
        XCTAssertThrowsError(try book.remember(key: key, name: "Viewer", display: true, input: true))
        XCTAssertEqual(ledger.bytes, saved)
        XCTAssertEqual(book.peer(key)?.input, false)
        ledger.bytes = saved.dropLast()
        XCTAssertThrowsError(try ledger.open())
        XCTAssertEqual(ledger.bytes, saved.dropLast())
    }

    #if HANDY_VIDEO_TIMING
    /// Publish a phase and the applied input count independently of the sampler.
    /// Rendering is lazy so a missed tick cannot queue work or full-size images.
    @MainActor
    private final class VideoClock {
        private let aligned = ProcessInfo.processInfo.environment["HANDY_PC_TIMER_ONLY"] != "1"
        private let offset = Int(ProcessInfo.processInfo.environment["HANDY_PC_SOURCE_AGE_MS"] ?? "")
        private(set) var anchor = 0
        private var timer: DispatchSourceTimer?
        private var tick = 0
        private var marker = 0
        private var picture: HostPicture?
        private(set) var offers = [[UInt64]]()
        private(set) var costs = [[UInt64]]()
        var surfaces: MacTestPicture.VideoSurfaces?

        private func usage() -> [UInt64] {
            var r = rusage_info_v6()
            var cpu = rusage()
            let rc = withUnsafeMutablePointer(to: &r) { value in
                value.withMemoryRebound(to: rusage_info_t?.self, capacity: 1) {
                    proc_pid_rusage(getpid(), RUSAGE_INFO_V6, $0)
                }
            }
            guard rc == 0, getrusage(RUSAGE_SELF, &cpu) == 0 else { return [] }
            let micros = UInt64(cpu.ru_utime.tv_sec + cpu.ru_stime.tv_sec) * 1_000_000 +
                UInt64(cpu.ru_utime.tv_usec + cpu.ru_stime.tv_usec)
            return [micros, r.ri_energy_nj, r.ri_instructions, r.ri_cycles, r.ri_pcycles]
        }

        private func publish(_ count: Int, host: Host) {
            tick += count
            marker = host.injected.count
            offers.append([UInt64(tick), clock_gettime_nsec_np(CLOCK_UPTIME_RAW), UInt64(marker)])
            let wake = picture != nil
            picture = nil
            // Match the capture feed. An outstanding offer is replaced in place.
            if wake {
                if aligned && (offset == nil || (anchor > 0 && tick > anchor + 3)) {
                    host.receiver.surfaceAvailable()
                }
                else { host.receiver.displayChanged() }
            }
        }

        func take(_ host: Host) throws -> HostPicture {
            if timer == nil {
                publish(1, host: host)
                let source = DispatchSource.makeTimerSource(flags: .strict, queue: .main)
                timer = source
                source.setEventHandler { [weak self, weak host] in
                    MainActor.assumeIsolated {
                        guard let self, let host, let timer = self.timer else { return }
                        self.publish(max(1, Int(timer.data)), host: host)
                    }
                }
                let tick = DispatchTimeInterval.nanoseconds(16_666_667)
                source.schedule(deadline: .now() + tick, repeating: tick, leeway: .microseconds(100))
                source.activate()
            }
            let start = clock_gettime_nsec_np(CLOCK_UPTIME_RAW)
            if let offset, anchor == 0, tick >= 60, marker == 0 {
                // Move the producer once in warm-up. Never adjust its clock
                // from the measured sender or from the input stream.
                anchor = tick
                timer?.schedule(deadline: .now() + .nanoseconds(16_666_667 - offset * 1_000_000),
                                repeating: .nanoseconds(16_666_667), leeway: .microseconds(100))
            }
            if (marker == 1 && costs.isEmpty) || (marker == 71 && costs.count == 1) {
                costs.append([UInt64(tick), start] + usage())
            }
            if picture == nil {
                if let surfaces { picture = try surfaces.picture(tick, inputs: marker) }
                else { picture = try MacTestPicture.videoPlane(tick, inputs: marker) }
            }
            let drawn = clock_gettime_nsec_np(CLOCK_UPTIME_RAW)
            let arrival = marker > 0 ? host.injected[marker - 1] : 0
            return try host.traced(XCTUnwrap(picture), marker: marker, injected: arrival, start: start, drawn: drawn)
        }

        func stop() {
            timer?.cancel()
            timer = nil
        }
    }
    #endif

    @MainActor
    private final class Host {
        let pattern = SyntheticDesktop(compact: true)
        let ledger: Ledger
        let identity: MacHostIdentity
        var receiver: MacReceiver!
        var port: NWEndpoint.Port?
        var pending: (UUID, String)?
        var approvals = 0
        var reviews = 0
        var fileSessions = 0
        var unlinked = 0
        var captures = 0
        var nextPicture: (@MainActor () async throws -> HostPicture)?
        var pauseChanges: [Bool] = []
        var changing = false
        var conflicts: [PCDesktopConflict] = []
        var incoming = [PCInput]()
        var observeInput: ((PCInput) -> Void)?
        var onSecondInput: (() -> Void)?
        #if HANDY_VIDEO_TIMING
        var injected = [UInt64]()
        var submissions = [[UInt64]]()
        var encodingTimes = [[UInt64]]()
        var onsetIndex: Int64?
        var processedTimes = [[UInt64]]()
        var surfacePaths = [[UInt32]]()
        var motionSamples = [[UInt64]]()

        func traced(_ source: HostPicture, marker: Int, injected: UInt64,
                    start: UInt64, drawn: UInt64) -> HostPicture {
            var picture = source
            picture.submitted = { [weak self] sequence, encoded in
                let now = clock_gettime_nsec_np(CLOCK_UPTIME_RAW)
                self?.submissions.append([UInt64(marker), UInt64(sequence), injected,
                                          start, drawn, now, UInt64(encoded.wire.count)])
                if let trial = encoded.trial {
                    self?.encodingTimes.append([UInt64(sequence), trial.submitted, trial.callback, trial.drained])
                }
                let path: UInt32
                if !encoded.isVideo || encoded.hardwareVideo != true { path = 0 }
                else if encoded.usedCaptureSurface { path = 2 }
                else if encoded.usedVideoSurface { path = 1 }
                else { path = 3 }
                self?.surfacePaths.append([sequence, path])
            }
            picture.processed = { [weak self] sequence in
                self?.processedTimes.append([UInt64(sequence), clock_gettime_nsec_np(CLOCK_UPTIME_RAW)])
            }
            return picture
        }
        #endif
        var firstDisplayAcknowledged = false
        var lastDisplayMetrics: MacHostMetrics?
        var loginInputs = [(UUID, PCInput)]()
        var wakes = 0
        var splitParent: String?

        init() throws {
            ledger = Ledger()
            identity = try MacHostIdentity()
        }

        func listen(input: Bool = true, display: Bool = true, files: URL? = nil,
                    device: Bool = false, writable: Bool = false, clipboard: Bool = false,
                    testClipboard: MacClipboardAccess? = nil, pause: Bool = true, caret: MacCaretSource? = nil,
                    cadence: MacStreamCadence = .standard) async throws {
            receiver?.stop()
            port = nil
            pending = nil
            let book = try ledger.open(identity.fingerprint)
            let board = testClipboard ?? (clipboard ? MacClipboardAccess(read: { "sample" }, write: { _ in }) : nil)
            receiver = try MacReceiver(identity: identity, loopback: true, sharedFolder: files,
                deviceFiles: device, fileWrite: writable, allowDisplay: display, allowInput: input,
                clipboard: board, controllerSize: { (128, 64) }, caretSource: caret,
                cadence: cadence, deviceKind: caret == nil ? nil : .mac,
                pairings: book, allowDisplayPause: pause, onDisplayPause: { [weak self] in self?.pauseChanges.append($0) },
                onDisplayWake: { [weak self] in self?.wakes += 1 },
                onLoginInput: { [weak self] id, input in self?.loginInputs.append((id, input)) },
                onDesktopConflict: { [weak self] in self?.conflicts.append($0) },
                capture: { [unowned self] in
                    captures += 1
                    if let nextPicture { return try await nextPicture() }
                    return try pattern.capture()
                }, input: { [weak self] in
                    guard let self, let value = $0 else { return }
                    #if HANDY_VIDEO_TIMING
                    self.injected.append(clock_gettime_nsec_np(CLOCK_UPTIME_RAW))
                    #endif
                    self.incoming.append(value)
                    self.observeInput?(value)
                    if self.incoming.count == 2 { self.onSecondInput?() }
                },
                event: { [weak self] in
                    switch $0 {
                    case .listening(let number): self?.port = NWEndpoint.Port(rawValue: number)
                    case .review(let id, _, let code):
                        self?.reviews += 1
                        self?.pending = (id, code)
                    case .authorized: self?.approvals += 1
                    case .metrics(let stats) where stats.firstAckMS != nil:
                        self?.firstDisplayAcknowledged = true
                        self?.lastDisplayMetrics = stats
                    case .resizing(let value): self?.changing = value
                    case .fileSessions(let count): self?.fileSessions = count
                    case .disconnected: self?.unlinked += 1
                    case .failed: XCTFail("Loopback listener failed")
                    default: break
                    }
                })
            receiver.start()
            try await waitUntil { self.port != nil }
        }

        func waitUntil(seconds: Int = 3, _ check: () -> Bool) async throws {
            let interval: UInt64 = seconds > 3 ? 100 : 10
            for _ in 0..<(UInt64(seconds) * 1000 / interval) {
                if check() { return }
                try await Task.sleep(nanoseconds: interval * 1_000_000)
            }
            throw LoopbackFailure.timeout
        }
        private enum LoopbackFailure: Error { case timeout }

        typealias Key = Curve25519.Signing.PrivateKey
        func prove(_ key: Key, _ channel: PCChannel, name: String = PCProof.appleName,
                   release: String? = nil, parent: String? = nil) async throws -> (NWConnection, PCStream, String) {
            let q = DispatchQueue(label: "test.handypair")
            let pin = identity.fingerprint
            let link = PCTransport.client(host: "127.0.0.1", port: try XCTUnwrap(port), pin: pin,
                pair: channel == .pair, split: channel == .splitDesktop || channel == .splitInput, offerDictionary: false,
                queue: q) { XCTAssertEqual($0.fingerprint, pin) }
            let stream = PCStream(link)
            link.start(queue: q)
            let hello = try await stream.json(timeout: 3)
            let nonce = try OfficeWire.validatedHello(hello, fingerprint: pin)
            if channel == .splitDesktop { splitParent = nonce }
            let proof = try PCProof(identity: key, host: pin, nonce: nonce, channel: channel, name: name,
                                    session: channel == .splitInput ? parent ?? String(repeating: "s", count: 43) : release)
            try await stream.send(OfficeWire.jsonPacket(proof), timeout: 3)
            return (link, stream, try proof.checkCode())
        }

        func read(_ stream: PCStream) async throws -> [String: Any] {
            let data = try await stream.json(timeout: 3)
            return try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        }

        func conflict(_ key: Key, mode: PCMode = .desktop) async throws -> PCDesktopNotice {
            let before = unlinked
            var notice: PCDesktopNotice?, ended = false
            let attempt = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(port).rawValue,
                                       pin: identity.fingerprint, identity: key, mode: mode, pair: false) {
                switch $0 {
                case .closed: ended = true
                case .reconnecting, .check, .frame, .paired: XCTFail("Checking occupancy changed a session")
                default: break
                }
            }
            attempt.onDesktopConflict = { notice = $0 }
            attempt.start()
            defer { attempt.stop() }
            try await waitUntil { ended }
            XCTAssertEqual(unlinked, before)
            return try XCTUnwrap(notice)
        }

        func presence(_ key: Key, pin: String? = nil) async throws -> PCDesktopPresence {
            await PCDesktopPresence.check(host: "127.0.0.1", port: try XCTUnwrap(port).rawValue,
                                          pin: pin ?? identity.fingerprint, identity: key, preference: .system)
        }

        func owner(_ notice: PCDesktopNotice, _ key: Key) async throws -> String? {
            try await notice.ownerName(host: "127.0.0.1", port: try XCTUnwrap(port).rawValue,
                                       pin: identity.fingerprint, identity: key, preference: .system,
                                       current: { true })
        }

        func release(_ notice: PCDesktopNotice, _ key: Key, current: @MainActor () -> Bool = { true }) async throws {
            try await notice.release(host: "127.0.0.1", port: try XCTUnwrap(port).rawValue,
                                     pin: identity.fingerprint, identity: key, preference: .system, current: current)
        }

        func pair(_ key: Key, persist: Bool = true, failWrite: Bool = false,
                  temporary: MacTemporaryAccess? = nil, lifetime: Duration = .seconds(60)) async throws {
            pending = nil
            let before = unlinked
            let (link, stream, signature) = try await prove(key, .pair)
            defer { link.cancel() }
            try await waitUntil { self.pending != nil }
            let (id, code) = try XCTUnwrap(pending)
            guard code == signature else { return XCTFail("Check digits differ") }
            XCTAssertThrowsError(try receiver.remember(UUID()))
            if failWrite {
                ledger.canWrite = false
                XCTAssertThrowsError(try receiver.remember(id))
                ledger.canWrite = true
                receiver.decide(id, allow: false)
            } else if let temporary {
                receiver.allowTemporarily(id, access: temporary, until: .now + lifetime)
            } else if persist {
                try receiver.remember(id)
            } else {
                receiver.decide(id, allow: true)
            }
            let result = try await read(stream)
            XCTAssertEqual(result["type"] as? String, failWrite ? "denied" : "paired")
            XCTAssertEqual(result["temporary"] as? Bool, temporary == nil ? nil : true)
            try await waitUntil { self.unlinked > before }
            XCTAssertThrowsError(try receiver.remember(id))
        }

        func access(_ key: Key, channel: PCChannel = .desktop, mode: PCMode = .control,
                    error: Int? = nil, input: Bool = true, clipboard: Bool = false, files: Bool = false) async throws {
            let before = unlinked
            let (link, stream, _) = try await prove(key, channel)
            defer { link.cancel() }
            if (error == nil || error == -6) && (channel == .desktop || channel == .splitDesktop) {
                try await stream.send(mode.configuration(split: channel == .splitDesktop), timeout: 3)
            }
            let reply = try await read(stream)
            if let error {
                XCTAssertEqual(reply["code"] as? Int, error)
                return
            }
            XCTAssertEqual(reply["type"] as? String, "ready")
            let capabilities = try XCTUnwrap(reply["capabilities"] as? [String])
            XCTAssertEqual(capabilities.contains("desktop-end-v1"), mode.displays)
            XCTAssertEqual(capabilities.contains("input"), input)
            XCTAssertEqual(capabilities.contains(PCKeys.fullCapability), input && mode.displays)
            XCTAssertEqual(capabilities.contains("mac-regional-keys-v1"), input && mode.displays)
            XCTAssertEqual(capabilities.contains("clipboard-v1"), clipboard)
            XCTAssertEqual(capabilities.contains("files-v2"), files)
            link.cancel()
            try await waitUntil { self.unlinked > before }
        }
    }

    @MainActor
    func testClipboardSyncPeer() async throws {
        guard let path = ProcessInfo.processInfo.environment["HANDY_SYNC_HOST"] else {
            throw XCTSkip("Run the isolated Windows clipboard checks")
        }
        let root = URL(fileURLWithPath: path)
        let h = try Host(), board = MacClipboardSyncTests.Board()
        let menu = ProcessInfo.processInfo.environment["HANDY_TEST_MENU_PASTE"] == "1"
        let viewer = ProcessInfo.processInfo.environment["HANDY_TEST_SYNC_VIEWER"] == "1"
        // A legacy host must not advertise a second channel that the legacy
        // test intentionally never starts. Exercise the RC 33 viewer separately.
        let access = MacClipboardAccess(read: { XCTFail("No polling the host"); throw PCClipboardError.local },
            write: { value in
                XCTAssertTrue(menu)
                board.writes += 1
                board.copy(value.text)
            }, copy: MacClipboardCopy(snapshot: { nil }), sync: menu ? nil : board.source)
        let desktop = try h.pattern.capture()
        h.nextPicture = { desktop }
        try await h.listen(testClipboard: access)
        defer { h.receiver.stop() }
        let port = try XCTUnwrap(h.port)
        try String(port.rawValue).write(to: root.appendingPathComponent("port"), atomically: true, encoding: .utf8)
        let check = root.appendingPathComponent("check")
        try await h.waitUntil(seconds: 8) { h.pending != nil && FileManager.default.fileExists(atPath: check.path) }
        let pending = try XCTUnwrap(h.pending)
        guard try String(contentsOf: check, encoding: .utf8) == pending.1 else { return XCTFail("Pair mismatch") }
        try h.receiver.remember(pending.0)
        try await h.waitUntil(seconds: 8) { h.firstDisplayAcknowledged }
        try Data().write(to: root.appendingPathComponent("ack"))
        let sample = "  A中\r\n\n\n\t🙂  "
        if menu || viewer {
            // Observe the exact board at V-down. The test input sink never
            // posts a key, reads the system board or captures a real window.
            let expected = [sample, "menu B", "menu B", sample]
            let quickWin = Int(ProcessInfo.processInfo.environment["HANDY_TEST_QUICK_WIN"] ?? "0") ?? -1
            guard quickWin == 0 || (viewer && [91, 92].contains(quickWin)) else {
                return XCTFail("Unexpected physical shortcut fixture")
            }
            var pastes = 0
            h.observeInput = { input in
                guard input == .key(86, true) else { return }
                guard pastes < expected.count else { return XCTFail("Unexpected paste") }
                XCTAssertTrue(board.text?.utf8.elementsEqual(expected[pastes].utf8) == true)
                pastes += 1
            }
            var offset = 0
            for index in expected.indices {
                // A quick Win+V releases the physical modifier before the
                // confirmed paste. Only that modifier pair may precede Cmd+V.
                let physical: [PCInput] = index == 1 && quickWin != 0
                    ? [.key(quickWin, true), .key(quickWin, false)] : []
                let edges = physical + [.key(91, true), .key(86, true), .key(86, false), .key(91, false)]
                let end = offset + edges.count
                try await h.waitUntil(seconds: 8) { h.incoming.count >= end }
                XCTAssertEqual(Array(h.incoming[offset..<end]), edges)
                offset = end
                XCTAssertEqual(pastes, index + 1)
                XCTAssertEqual(board.writes, index == 3 ? 2 : 1)
                if index == 0 { board.copy("menu B") }
                try Data().write(to: root.appendingPathComponent("pasted-\(index)"))
            }
            try await h.waitUntil(seconds: 8) { FileManager.default.fileExists(atPath: root.appendingPathComponent("done").path) }
            XCTAssertEqual(h.incoming.count, offset)
            XCTAssertEqual(board.reads, viewer ? 1 : 0)
            XCTAssertEqual(h.reviews, 1)
            return
        }
        try await h.waitUntil(seconds: 8) { board.writes == 1 }
        XCTAssertTrue(board.text?.utf8.elementsEqual(sample.utf8) == true)
        board.copy("menu B")
        try await h.waitUntil(seconds: 8) { board.writes == 2 }
        XCTAssertEqual(board.reads, 1)
        XCTAssertEqual(board.text, sample)
        try await h.waitUntil(seconds: 8) { FileManager.default.fileExists(atPath: root.appendingPathComponent("done").path) }
        XCTAssertTrue(h.incoming.isEmpty)
        XCTAssertEqual(h.reviews, 1)
    }

    @MainActor
    func testAndroidDesktopCompatibilityAndViewOnlyOwnerDoNotLoseTheirSeat() async throws {
        let host = try Host(), owner = Host.Key(), next = Host.Key()
        try await host.listen()
        defer { host.receiver.stop() }
        try await host.pair(next)
        try await host.pair(owner)
        let old = "Handy Android", current = "Handy Android v2"

        @discardableResult
        func check(_ name: String, offers: Bool) async throws -> String? {
            let (link, stream, _) = try await host.prove(next, .splitDesktop, name: name)
            defer { link.cancel() }
            let reply = try await host.read(stream)
            XCTAssertEqual(reply["code"] as? Int, -3)
            XCTAssertEqual(reply["reason"] as? String, "desktop_active")
            if offers {
                XCTAssertEqual((reply["release"] as? String)?.utf8.count, 43)
            } else {
                XCTAssertEqual(Set(reply.keys), ["type", "code", "reason"])
            }
            return reply["release"] as? String
        }

        for name in [old, current] {
            let before = host.unlinked
            let (link, stream, _) = try await host.prove(owner, .desktop, name: name)
            defer { link.cancel() }
            try await stream.send(PCMode.desktop.configuration())
            let ready = try await host.read(stream)
            XCTAssertEqual(ready["type"] as? String, "ready")
            try await check(old, offers: false)
            let offer = try await check(current, offers: name == current)
            XCTAssertEqual(host.unlinked, before)
            if name == current {
                // RC 9 keeps the older name on its confirmed handoff socket.
                let (sender, request, _) = try await host.prove(next, .desktopRelease, name: old,
                                                             release: XCTUnwrap(offer))
                defer { sender.cancel() }
                let result = try await host.read(request)
                XCTAssertEqual(result["type"] as? String, "desktop_released")
            } else {
                link.cancel()
            }
            try await host.waitUntil { host.unlinked > before }
        }
        var visible = false
        let view = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(host.port).rawValue,
                                pin: host.identity.fingerprint, identity: owner, mode: .view, pair: false,
                                split: true, validateBinding: { true }) {
            if case .frame = $0 { visible = true }
        }
        defer { view.stop() }
        view.start()
        try await host.waitUntil { visible }
        XCTAssertTrue(host.receiver.primaryIsPairedViewer)
        XCTAssertFalse(host.receiver.primaryHasPairedControl)
        try await check(current, offers: false)
    }

    @MainActor
    func testLoginFrameRequiresControlEvenIfTheSourceReturnsItForAViewOnlyRequest() async throws {
        let host = try Host(), key = Host.Key()
        try await host.listen()
        defer { host.receiver.stop() }
        try await host.pair(key)
        let image = try MacTestPicture.document(128, 64).image
        XCTAssertTrue(host.receiver.protectDesktop { HostPicture(loginWindow: image, session: UUID()) })
        var shown = false, closed = false
        let view = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(host.port?.rawValue),
            pin: host.identity.fingerprint, identity: key, mode: .view, pair: false,
            split: true, validateBinding: { true }, autoReconnect: false) {
            if case .frame = $0 { shown = true }
            if case .closed = $0 { closed = true }
        }
        defer { view.stop() }
        view.start()
        try await host.waitUntil { shown || closed }
        XCTAssertFalse(shown)
        XCTAssertTrue(closed)
        XCTAssertTrue(host.loginInputs.isEmpty && host.incoming.isEmpty)
        XCTAssertEqual(host.captures, 0)
    }

    /// Real Android transport and frame parser with a headless JVM sink.
    /// The receiver is loopback-only; colors, approvals and inputs are synthetic.
    @MainActor
    func testAndroidViewerUsesFreshLockFrames() async throws {
        guard let path = ProcessInfo.processInfo.environment["HANDY_ANDROID_LOCK_HOST"] else {
            throw XCTSkip("Use scripts/check-android-mac-lock.py with the pinned Android provider")
        }
        let folder = URL(fileURLWithPath: path)
        let mode = folder.appendingPathComponent("video-rows")
        let videoRows = FileManager.default.fileExists(atPath: mode.path)
        let host = try Host()
        try await host.listen(clipboard: true, cadence: videoRows ? .smooth : .standard)
        defer { host.receiver.stop() }
        func mark(_ name: String, _ text: String = "") throws {
            try text.write(to: folder.appendingPathComponent(name), atomically: true, encoding: .utf8)
        }
        func wait(_ check: () -> Bool) async throws {
            let abort = folder.appendingPathComponent("abort").path
            try await host.waitUntil(seconds: 35) { check() || FileManager.default.fileExists(atPath: abort) }
            guard !FileManager.default.fileExists(atPath: abort) else { throw CancellationError() }
        }
        func solid(_ w: Int, _ h: Int, _ r: CGFloat, _ g: CGFloat, _ b: CGFloat) throws -> CGImage {
            try MacTestPicture.draw(w, h) { context in
                context.setFillColor(red: r, green: g, blue: b, alpha: 1)
                context.fill(CGRect(x: 0, y: 0, width: w, height: h))
            }.image
        }
        try mark("port", String(try XCTUnwrap(host.port).rawValue))
        let check = folder.appendingPathComponent("check")
        try await wait { host.pending != nil && FileManager.default.fileExists(atPath: check.path) }
        let (ticket, expected) = try XCTUnwrap(host.pending)
        guard try String(contentsOf: check, encoding: .utf8) == expected else {
            return XCTFail("Synthetic pairing codes differ")
        }
        host.pending = nil
        try host.receiver.remember(ticket)
        try await wait { host.unlinked == 1 }
        if videoRows {
            // Auto sends two inexpensive previews before the video group.
            // Both strategies must then submit seven frames via the pool.
            let policy = try String(contentsOf: mode, encoding: .ascii)
            guard ["auto", "video"].contains(policy) else { return XCTFail("Unknown video fixture") }
            var index = policy == "auto" ? -2 : 0
            var last: HostPicture?
            host.nextPicture = {
                if index == 8 { return try XCTUnwrap(last) }
                let edge = index.isMultiple(of: 2) ? 235 : 20
                let picture = try MacTestPicture.draw(1661, 1080, cursor: CGPoint(x: 1660, y: 1079)) { canvas in
                    let level = index == -2 ? 32 : index == -1 ? 220 : 28 + index * 28
                    canvas.setFillColor(gray: CGFloat(level) / 255, alpha: 1)
                    canvas.fill(CGRect(x: 0, y: 0, width: 1661, height: 1080))
                    canvas.setFillColor(gray: CGFloat(255 - edge) / 255, alpha: 1)
                    canvas.fill(CGRect(x: 0, y: 1079, width: 1661, height: 1))
                    canvas.setFillColor(gray: CGFloat(edge) / 255, alpha: 1)
                    canvas.fill(CGRect(x: 1660, y: 0, width: 1, height: 1080))
                }
                index += 1
                last = picture
                return picture
            }
            try mark("rows-ready")
            try await wait { (host.lastDisplayMetrics?.videoFrames ?? 0) >= 8 || host.unlinked > 1 }
            let stats = try XCTUnwrap(host.lastDisplayMetrics)
            XCTAssertEqual(stats.videoFrames, 8)
            XCTAssertEqual(stats.pooledVideoFrames, 7)
            XCTAssertEqual(stats.directVideoFrames, 0)
            XCTAssertEqual(stats.hardwareVideo, true)
            XCTAssertFalse(stats.videoFallback)
            XCTAssertTrue(host.incoming.isEmpty && host.loginInputs.isEmpty)
            try mark("rows-ok")
            try await wait { host.unlinked == 2 }
            return
        }
        let id = UUID()
        var picture = HostPicture(waitingScreen: try solid(960, 540, 1, 0, 0))
        XCTAssertTrue(host.receiver.protectDesktop { picture })
        try mark("locked")
        try await wait { host.wakes == 1 }
        XCTAssertTrue(host.loginInputs.isEmpty && host.incoming.isEmpty)
        picture = HostPicture(loginWindow: try solid(960, 540, 0, 1, 0), session: id)
        host.receiver.refreshDesktop()
        XCTAssertTrue(host.changing)
        try await wait { !host.changing }
        try mark("login-ready")
        try await wait { host.loginInputs.last?.1 == .text("sample") }
        XCTAssertTrue(host.loginInputs.allSatisfy { $0.0 == id })
        XCTAssertEqual(host.loginInputs.map(\.1), [
            .click(40, 30, 1, true), .click(40, 30, 1, false),
            .key(9, true), .key(9, false), .text("sample")
        ])
        picture = HostPicture(loginWindow: try solid(960, 540, 1, 1, 0), session: id)
        host.receiver.displayChanged()
        try await wait { host.pauseChanges == [true] }
        let next = UUID()
        picture = HostPicture(loginWindow: try solid(960, 540, 1, 0, 1), session: next)
        host.receiver.refreshDesktop()
        try mark("resume")
        try await wait {
            !host.changing && host.pauseChanges == [true, false] &&
                FileManager.default.fileExists(atPath: folder.appendingPathComponent("changed").path)
        }
        try mark("resumed-ready")
        try await wait { host.loginInputs.last?.1 == .text("again") }
        XCTAssertEqual(host.loginInputs.last?.0, next)
        XCTAssertEqual(host.captures, 0)
        XCTAssertTrue(host.incoming.isEmpty && !host.receiver.primaryAllowsInput)
        let desktop = HostPicture(image: try solid(1024, 640, 0, 0, 1), cursor: nil)
        host.nextPicture = { desktop }
        try host.receiver.restoreDesktop(pairings: host.ledger.open(host.identity.fingerprint))
        XCTAssertTrue(host.changing)
        try await wait { !host.changing && host.receiver.primaryAllowsInput }
        try mark("desktop-ready")
        try await wait { !host.incoming.isEmpty }
        XCTAssertEqual(host.incoming, [.text("desktop")])
        XCTAssertEqual(host.loginInputs.count, 6)
        XCTAssertEqual(host.reviews, 1)
        XCTAssertEqual(host.unlinked, 1)
        try mark("done")
        try await wait { host.unlinked == 2 }
    }

    /// Exercise the Android RC 10 split-desktop wire contract. Even a
    /// same-size lock surface needs both ACK and the input-lane fence.
    @MainActor
    func testAndroidSplitLoginNeverRoutesInputToAnUnseenCanvas() async throws {
        let host = try Host(), key = Host.Key(), id = UUID()
        try await host.listen(clipboard: true)
        defer { host.receiver.stop() }
        try await host.pair(key)
        let base = try MacTestPicture.document(128, 64).image
        var picture = HostPicture(waitingScreen: base)
        XCTAssertTrue(host.receiver.protectDesktop { picture })
        let (main, screen, _) = try await host.prove(key, .splitDesktop, name: "Handy Android v2")
        defer { main.cancel() }
        try await screen.send(PCMode.desktop.configuration(split: true))
        let ready = try await host.read(screen)
        XCTAssertEqual(ready["type"] as? String, "ready")
        let (side, input, _) = try await host.prove(key, .splitInput, name: "Handy Android",
                                                    parent: XCTUnwrap(host.splitParent))
        defer { side.cancel() }
        let inputReady = try await host.read(input)
        XCTAssertEqual(inputReady["type"] as? String, "input_ready")
        let decoder = PCDecoder()
        func frame(expectedStates: Int = 1) async throws -> PCFrame {
            var states = 0
            for _ in 0..<10 {
                let header = try OfficeWire.header(await screen.read(5, timeout: 3))
                var payload = Data()
                while payload.count < header.payloadBytes {
                    payload += try await screen.read(min(65536, header.payloadBytes - payload.count), timeout: 3)
                }
                if header.kind == .json {
                    let fields = try JSONSerialization.jsonObject(with: payload) as? [String: Any]
                    // A heartbeat follows each fourth frame. It does not
                    // change the active surface or reset the input fence.
                    if fields?["type"] as? String == "ping" {
                        try await screen.message(["type": "pong"])
                        continue
                    }
                    XCTAssertEqual(fields?["type"] as? String, "state")
                    states += 1
                } else if let decoded = try decoder.decode(header.kind, payload) {
                    XCTAssertEqual(states, expectedStates, "Only a change of source should announce a replacement")
                    return decoded
                }
            }
            throw PCDecoder.Failure.header
        }
        func drain(_ next: PCFrame) async throws {
            try await screen.send(OfficeWire.displayAck(next.sequence, refreshUS: nil))
            let ping = try await host.read(input)
            XCTAssertEqual(ping["type"] as? String, "ping")
            // Commands ahead of this marker still belong to the old canvas.
            try await input.send(PCInput.key(9, true).packet(.desktop))
            try await input.message(["type": "pong", "fence": try XCTUnwrap(ping["fence"] as? String)])
            try await host.waitUntil { !host.changing }
        }
        let cover = try await frame()
        try await screen.send(OfficeWire.displayAck(cover.sequence, refreshUS: nil))
        try await input.send(PCInput.text("cover").packet(.desktop))
        picture = HostPicture(loginWindow: base, session: id)
        host.receiver.refreshDesktop()
        let login = try await frame()
        XCTAssertEqual(login.image.width, cover.image.width)
        try await input.send(PCInput.text("too early").packet(.desktop))
        try await drain(login)
        let click = PCInput.click(40, 30, 1, true)
        try await input.send(click.packet(.desktop))
        try await host.waitUntil { !host.loginInputs.isEmpty }
        XCTAssertEqual(host.loginInputs.map(\.0), [id])
        XCTAssertEqual(host.loginInputs.map(\.1), [click])
        XCTAssertTrue(host.incoming.isEmpty)
        XCTAssertEqual(host.captures, 0)
        // A login-to-cover and a cover-to-desktop transition both clear
        // login identity and can have identical dimensions and pixels.
        picture = HostPicture(waitingScreen: base)
        host.receiver.refreshDesktop()
        let waiting = try await frame()
        XCTAssertEqual(waiting.image.width, login.image.width)
        try await drain(waiting)
        XCTAssertTrue(host.incoming.isEmpty)
        host.nextPicture = { HostPicture(image: base, cursor: nil) }
        try host.receiver.restoreDesktop(pairings: host.ledger.open(host.identity.fingerprint))
        let desktop = try await frame()
        try await input.send(PCInput.text("stale").packet(.desktop))
        try await drain(desktop)
        try await input.send(PCInput.text("current").packet(.desktop))
        try await host.waitUntil { !host.incoming.isEmpty }
        XCTAssertEqual(host.incoming, [.text("current")])
        XCTAssertEqual(host.loginInputs.count, 1)
        // An ordinary edit within that desktop must not start another fence.
        let edited = try MacTestPicture.document(128, 64, edited: true).image
        host.nextPicture = { HostPicture(image: edited, cursor: nil) }
        let update = try await frame(expectedStates: 0)
        XCTAssertNotEqual(update.sequence, desktop.sequence)
        XCTAssertFalse(host.changing)
        try await screen.send(OfficeWire.displayAck(update.sequence, refreshUS: nil))
    }

    @MainActor
    func testDesktopEndOptInIsPerConnectionAndReachesBothLanes() async throws {
        let host = try Host(), owner = Host.Key(), next = Host.Key()
        try await host.listen()
        defer { host.receiver.stop() }
        try await host.pair(next)
        try await host.pair(owner)
        for confirmed in [false, true, false] {
            let (main, screen, _) = try await host.prove(owner, .splitDesktop)
            defer { main.cancel() }
            try await screen.send(PCMode.desktop.configuration(split: true))
            let ready = try await host.read(screen)
            let capabilities = try XCTUnwrap(ready["capabilities"] as? [String])
            XCTAssertEqual(capabilities.filter { $0 == "desktop-end-v1" }.count, 1)
            if confirmed { try await screen.message(["type": "desktop_end_support"]) }
            let (side, input, _) = try await host.prove(owner, .splitInput, parent: XCTUnwrap(host.splitParent))
            defer { side.cancel() }
            let bound = try await host.read(input)
            XCTAssertEqual(bound["type"] as? String, "input_ready")
            try await screen.send(PCDisplayPause.packet(true))
            var paused = false
            for _ in 0..<10 {
                let header = try OfficeWire.header(await screen.read(5, timeout: 3))
                var payload = Data()
                while payload.count < header.payloadBytes {
                    payload += try await screen.read(min(65536, header.payloadBytes - payload.count), timeout: 3)
                }
                guard header.kind == .json else { continue }
                let fields = try JSONSerialization.jsonObject(with: payload) as? [String: Any]
                if fields?["type"] as? String == "display_paused" {
                    paused = try PCDisplayPause.value(payload, reply: true)
                    break
                }
                XCTAssertTrue(["state", "status", "ping"].contains(fields?["type"] as? String ?? ""))
            }
            XCTAssertTrue(paused)
            let offer = try await host.conflict(next)
            XCTAssertTrue(offer.mayRelease)
            var expected = ["type": "disconnect"]
            if confirmed { expected["reason"] = "desktop_replaced" }
            try await host.release(offer, next)
            for stream in [screen, input] {
                let values = try await host.read(stream)
                XCTAssertEqual(values as? [String: String], expected)
            }
        }
        XCTAssertEqual(host.reviews, 2)
    }

    @MainActor
    func testDesktopReleaseOnlyAfterExplicitChoiceKeepsListenerAndPairings() async throws {
        for split in [true, false] {
            let host = try Host(), owner = Host.Key(), next = Host.Key()
            try await host.listen()
            defer { host.receiver.stop() }
            try await host.pair(next)
            try await host.pair(owner)
            let before = host.unlinked
            var ready = false, closed = false
            var interruptions: [PCInterruptionReason] = []
            let current = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(host.port).rawValue,
                                       pin: host.identity.fingerprint, identity: owner, mode: .desktop, pair: false,
                                       split: split, validateBinding: { true }) {
                switch $0 {
                case .frame: ready = true
                case .reconnecting: XCTFail("Old desktop must not fight the new owner")
                case .closed: closed = true
                default: break
                }
            }
            defer { current.stop() }
            current.onInterruption = { interruptions.append($0) }
            current.start()
            try await host.waitUntil { ready }
            current.input(.key(17, true))
            try await host.waitUntil { host.incoming.contains(.key(17, true)) }
            if !split {
                current.enterBackground()
                try await host.waitUntil { host.pauseChanges == [true] }
            }
            let offer = try await host.conflict(next)
            XCTAssertEqual(offer.reason, split ? .active : .paused)
            XCTAssertTrue(offer.mayRelease)
            XCTAssertFalse(closed)
            try await host.release(offer, next)
            try await host.waitUntil { host.unlinked == before + 1 && closed }
            XCTAssertEqual(interruptions, [.replaced])
            XCTAssertEqual(host.incoming.filter { $0 == .key(17, false) }.count, 1)
            XCTAssertEqual(host.receiver.pairings?.peers.count, 2)
            try await host.access(next, mode: .desktop, input: true)
            XCTAssertEqual(host.reviews, 2)
        }
    }

    @MainActor
    func testReleaseOffersRejectWrongKeyChangedOwnerReplayAndRevocation() async throws {
        let host = try Host(), owner = Host.Key(), next = Host.Key(), other = Host.Key()
        try await host.listen(device: true)
        defer { host.receiver.stop() }
        try await host.pair(next)
        try await host.pair(other)
        try await host.pair(owner)
        let port = try XCTUnwrap(host.port).rawValue
        var frames = 0
        func start(_ key: Host.Key) async throws -> PCConnection {
            let before = frames
            let current = PCConnection(host: "127.0.0.1", port: port, pin: host.identity.fingerprint,
                                       identity: key, mode: .desktop, pair: false, autoReconnect: false) {
                if case .frame = $0 { frames += 1 }
            }
            current.start()
            try await host.waitUntil { frames > before }
            return current
        }
        func reject(_ offer: PCDesktopNotice, as key: Host.Key, current: @MainActor () -> Bool = { true }) async throws {
            let before = host.unlinked
            do {
                try await host.release(offer, key, current: current)
                XCTFail("Invalid desktop release accepted")
            } catch PCDesktopNotice.Failure.stale {}
            XCTAssertEqual(before, host.unlinked)
        }
        let first = try await start(owner)
        defer { first.stop() }
        let same = try await host.conflict(owner), viewer = try await host.conflict(next, mode: .view)
        XCTAssertFalse(same.mayRelease)
        XCTAssertFalse(viewer.mayRelease)
        let stale = try await host.conflict(next)
        XCTAssertTrue(stale.mayRelease)
        try await reject(stale, as: other)
        var valid = true
        try await reject(stale, as: next) { defer { valid = false }; return valid }
        let before = host.unlinked
        first.stop()
        try await host.waitUntil { host.unlinked > before }
        let second = try await start(owner)
        defer { second.stop() }
        try await reject(stale, as: next)
        let offer = try await host.conflict(next)
        let (file, stream, _) = try await host.prove(owner, .fileBrowser)
        defer { file.cancel() }
        let result = try await host.read(stream)
        XCTAssertEqual(result["type"] as? String, "files")
        try await reject(offer, as: next)
        XCTAssertEqual(host.fileSessions, 1)
        file.cancel()
        try await host.waitUntil { host.fileSessions == 0 }
        let another = try await host.conflict(other)
        try host.receiver.pairings?.remove(other.publicKey.rawRepresentation.hex)
        try await reject(another, as: other)
        let replacement = try await host.conflict(next)
        try await reject(offer, as: next)
        try await host.release(replacement, next)
        let third = try await start(next)
        defer { third.stop() }
        try await reject(replacement, as: next)
        let pending = try await host.conflict(owner)
        XCTAssertTrue(host.receiver.protectDesktop { try host.pattern.capture() })
        try await reject(pending, as: owner)
    }

    @MainActor
    func testOnlyTrustedDesktopProbesLearnOccupancyWithoutOpeningADesktop() async throws {
        let host = try Host(), saved = Host.Key(), unknown = Host.Key(), limited = Host.Key()
        try await host.listen()
        defer { host.receiver.stop() }
        try await host.pair(saved)
        try host.receiver.pairings?.remember(key: limited.publicKey.rawRepresentation.hex,
                                             name: "Controls", display: false, input: true)
        let before = host.unlinked, approvals = host.approvals
        let idle = try await host.presence(saved)
        let unbound = try await host.presence(unknown)
        let denied = try await host.presence(limited)
        let changed = try await host.presence(saved, pin: String(repeating: "12", count: 32))
        XCTAssertEqual(idle, .idle)
        XCTAssertEqual(unbound, .unpaired)
        XCTAssertEqual(denied, .restricted)
        XCTAssertEqual(changed, .identityChanged)
        XCTAssertEqual(host.reviews, 1)
        XCTAssertEqual(host.approvals, approvals)
        XCTAssertEqual(host.unlinked, before)
        XCTAssertEqual(host.captures, 0)
        XCTAssertTrue(host.incoming.isEmpty && host.conflicts.isEmpty)
        XCTAssertEqual(host.wakes, 0)
        XCTAssertEqual(host.receiver.pairings?.peers.count, 2)
        try await host.access(saved, mode: .desktop, input: true)
    }

    @MainActor
    func testOwnerIsVisibleOnlyToCurrentClaimantAndLookupNeverConsumesRelease() async throws {
        let host = try Host(), owner = Host.Key(), next = Host.Key(), other = Host.Key()
        try await host.listen()
        defer { host.receiver.stop() }
        try await host.pair(next)
        try await host.pair(other)
        try await host.pair(owner)
        try host.receiver.pairings?.remember(key: owner.publicKey.rawRepresentation.hex,
                                             name: "Handy Windows - Study", display: true, input: true)
        let port = try XCTUnwrap(host.port).rawValue
        var live = false, closed = false
        let session = PCConnection(host: "127.0.0.1", port: port, pin: host.identity.fingerprint,
                                   identity: owner, mode: .desktop, pair: false, autoReconnect: false) {
            if case .frame = $0 { live = true }
            if case .closed = $0 { closed = true }
        }
        session.start()
        defer { session.stop() }
        try await host.waitUntil { live }
        let active = try await host.presence(next)
        XCTAssertEqual(active, .controlled)
        XCTAssertTrue(host.conflicts.isEmpty)
        session.enterBackground()
        try await host.waitUntil { host.pauseChanges == [true] }
        let paused = try await host.presence(next)
        XCTAssertEqual(paused, .controlled)
        let offer = try await host.conflict(next)
        XCTAssertTrue(offer.mayRelease)
        do {
            _ = try await host.owner(offer, other)
            XCTFail("Another peer should not learn the name")
        } catch PCDesktopNotice.Failure.stale {}
        for _ in 0..<2 {
            let label = try await host.owner(offer, next)
            XCTAssertEqual(label, "Study")
        }
        XCTAssertFalse(closed)
        XCTAssertEqual(host.conflicts, [.paused])
        try await host.release(offer, next)
        try await host.waitUntil { closed }
        do {
            _ = try await host.owner(offer, next)
            XCTFail("An expired offer must not resolve")
        } catch PCDesktopNotice.Failure.stale {}
    }

    @MainActor
    func testLegacyListenerProvidesUnknownStatusAndCannotReceiveDesktopProof() async throws {
        let server = try Host()
        server.receiver = try MacReceiver(identity: server.identity, loopback: true, capture: {
            XCTFail("A status request captured a frame")
            return try server.pattern.capture()
        }, input: { _ in XCTFail("A status request sent input") }, event: { event in
            if case .listening(let number) = event { server.port = NWEndpoint.Port(rawValue: number) }
            if case .review = event { XCTFail("A status request prompted for pairing") }
        })
        defer { server.receiver.stop(); server.receiver = nil }
        server.receiver.start()
        try await server.waitUntil { server.port != nil }
        let result = try await server.presence(Host.Key())
        XCTAssertEqual(result, .unknown)
    }

    func testPresenceWireRequiresExplicitNegotiationAndSafeOwnerLabels() throws {
        for codec in [PCChannel.desktopStatus, .desktopOwner] {
            XCTAssertTrue(PCTransport.validHintChannel(codec, selected: PCDesktopPresence.alpn))
            for alpn in [nil, DeviceNameV1.alpn, PCTransport.splitALPN, "unknown"] {
                XCTAssertFalse(PCTransport.validHintChannel(codec, selected: alpn))
            }
        }
        for codec in [PCChannel.desktopRelease, .pair, .fileBrowser, .splitDesktop, .desktop, .deviceName] {
            XCTAssertFalse(PCTransport.validHintChannel(codec, selected: PCDesktopPresence.alpn))
        }
        for bad in ["", "Handy Apple", "Handy Android v2", "Handy Windows - ", "local" + "@example.invalid",
                    "Local\nDevice", "Mac\u{202e}iPad", "127.0.0.1", "fd00::1", "machine.local",
                    String(repeating: "f", count: 64), "/private/path", "设备」正在控制「电脑"] {
            XCTAssertNil(PCDesktopPresence.safeName(bad))
        }
        XCTAssertEqual(PCDesktopPresence.safeName(" 书房平板 "), "书房平板")
        XCTAssertEqual(PCDesktopPresence.decode(["type":"desktop_status","state":"unknown"]), .unknown)
        XCTAssertEqual(PCDesktopPresence.decode(["type":"desktop_status","state":"idle","release":"x"]), .unknown)
        XCTAssertEqual(PCDesktopPresence.decode(["type":"desktop_status","state":"transfer_active"]), .busy)
        XCTAssertEqual(PCDesktopPresence.decode(["type":"desktop_status","state":"host_locked"]), .locked)
    }

    func testPresenceReadsTheHandshakeErrorEvenWhileTheStateIsStillPreparing() {
        for reason in [NWError.tls(errSSLClosedAbort), .posix(.ECONNRESET)] {
            XCTAssertEqual(PCDesktopPresence.beforeVerification(reason, state: .preparing), .unsupported)
            XCTAssertEqual(PCDesktopPresence.beforeVerification(nil, state: .waiting(reason)), .unsupported)
            XCTAssertEqual(PCDesktopPresence.beforeVerification(nil, state: .failed(reason)), .unsupported)
        }
        for reason in [NWError.posix(.ECONNREFUSED), .posix(.ETIMEDOUT), .posix(.ENETUNREACH)] {
            XCTAssertEqual(PCDesktopPresence.beforeVerification(reason, state: .preparing), .unreachable)
        }
        XCTAssertEqual(PCDesktopPresence.beforeVerification(nil, state: .cancelled), .unreachable)
        XCTAssertEqual(PCDesktopPresence.beforeVerification(.posix(.EACCES), state: .preparing), .restricted)
        XCTAssertEqual(PCDesktopPresence.beforeVerification(.posix(.ECANCELED),
                                                            state: .failed(.posix(.EPERM))), .restricted)
    }

    func testDesktopReleaseRequiresKnownConflictAndWellFormedOffer() {
        let valid = String(repeating: "s", count: 43)
        for reason in [PCDesktopConflict.transfer, .controller, .temporary, .transition, .approval] {
            XCTAssertFalse(PCDesktopNotice(reason: reason, offer: valid).mayRelease)
        }
        for bad: String? in [nil, "", "bad", String(valid.dropLast()), valid + "=", String(repeating: "/", count: 43)] {
            XCTAssertFalse(PCDesktopNotice(reason: .active, offer: bad).mayRelease)
        }
    }

    @MainActor
    func testFastReturnLetsPreviousOwnerFinishWithoutClosingTheListener() async throws {
        let host = try Host(), first = Host.Key(), second = Host.Key()
        defer { host.receiver?.stop() }
        try await host.listen()
        try await host.pair(first)
        try await host.pair(second)
        // A fresh signed hello can reach the receiver before the old display's
        // stop or TCP FIN. Do not require another manual connect or approval.
        for (current, next, explicit) in [(first, first, true), (first, second, false)] {
            let (owner, old, _) = try await host.prove(current, .desktop)
            defer { owner.cancel() }
            try await old.send(PCMode.control.configuration())
            let start = try await host.read(old)
            XCTAssertEqual(start["type"] as? String, "ready")
            let (new, stream, _) = try await host.prove(next, .splitDesktop)
            defer { new.cancel() }
            try await stream.send(PCMode.desktop.configuration(split: true))
            let before = host.unlinked
            try await Task.sleep(for: .milliseconds(80))
            XCTAssertEqual(host.unlinked, before, "Connecting must not evict a live owner")
            if explicit { try await old.message(["type": "stop"]) } else { owner.cancel() }
            let reply = try await host.read(stream)
            try await host.waitUntil { host.unlinked > before }
            guard reply["type"] as? String == "ready" else {
                XCTFail("Fast return rejected with \(reply["code"] as? Int ?? 0)")
                continue
            }
            let oldCount = host.unlinked
            new.cancel()
            try await host.waitUntil { host.unlinked > oldCount }
        }
        XCTAssertEqual(host.receiver.pairings?.peers.count, 2)
    }

    @MainActor
    func testBusyReasonRequiresARecognizedPeerAndNeverEvictsTheOwner() async throws {
        let host = try Host(), owner = Host.Key(), other = Host.Key()
        defer { host.receiver?.stop() }
        try await host.listen(device: true)
        try await host.pair(other)
        try await host.pair(owner)
        func expect(_ key: Host.Key, code: Int = -3, reason: String) async throws {
            let (link, stream, _) = try await host.prove(key, .splitDesktop)
            defer { link.cancel() }
            let answer = try await host.read(stream)
            XCTAssertEqual(answer["code"] as? Int, code)
            XCTAssertEqual(answer["reason"] as? String, reason)
            XCTAssertEqual(Set(answer.keys), ["type", "code", "reason"])
        }
        let (link, control, _) = try await host.prove(owner, .desktop)
        defer { link.cancel() }
        try await expect(Host.Key(), code: -2, reason: "pairing_required")
        try await expect(other, reason: "desktop_transition")
        try await control.send(PCMode.control.configuration())
        let ready = try await host.read(control)
        XCTAssertEqual(ready["type"] as? String, "ready")
        try await expect(other, reason: "controller_active")
        let before = host.unlinked
        try await control.message(["type": "stop"])
        try await host.waitUntil { host.unlinked > before }
        let (file, stream, _) = try await host.prove(owner, .fileBrowser)
        defer { file.cancel() }
        let files = try await host.read(stream)
        XCTAssertEqual(files["type"] as? String, "files")
        try await expect(other, reason: "transfer_active")
        XCTAssertEqual(host.fileSessions, 1)
        file.cancel()
        try await host.waitUntil { host.fileSessions == 0 }
        // An unused invitation can outlive the pairing socket.
        try await host.pair(Host.Key(), temporary: .files)
        try await expect(other, reason: "temporary_access")
        XCTAssertEqual(host.receiver.temporaryAccess, .files)
        host.receiver.endTemporaryAccess()
        try await host.access(other, input: true, files: true)
    }

    @MainActor
    func testActiveAndPausedTabsHaveDifferentRefusalsAndKeepTheirSocket() async throws {
        let host = try Host(), viewer = Host.Key()
        try await host.listen(input: false)
        defer { host.receiver.stop() }
        try await host.pair(viewer)
        let port = try XCTUnwrap(host.port?.rawValue)
        var frames = 0
        let current = PCConnection(host: "127.0.0.1", port: port, pin: host.identity.fingerprint, identity: viewer,
                                   mode: .view, pair: false, validateBinding: { true }) { event in
            if case .frame = event { frames += 1 }
        }
        defer { current.stop() }
        current.start()
        try await host.waitUntil { frames > 0 }
        let ends = host.unlinked
        for reason in [PCDesktopConflict.active, .paused] {
            if reason == .paused {
                current.enterBackground()
                try await host.waitUntil { host.pauseChanges == [true] }
            }
            var ended: String?
            let second = PCConnection(host: "127.0.0.1", port: port, pin: host.identity.fingerprint,
                                      identity: viewer, mode: .view, pair: false) {
                switch $0 {
                case .closed(let text): ended = text
                case .reconnecting, .check, .paired, .frame: XCTFail("A refusal opened another session")
                default: break
                }
            }
            defer { second.stop() }
            second.start()
            try await host.waitUntil { ended != nil }
            XCTAssertEqual(ended, reason.explanation)
            XCTAssertEqual(host.conflicts.last, reason)
            XCTAssertEqual(host.unlinked, ends)
        }
        let before = frames
        current.enterForeground()
        try await host.waitUntil { frames > before && host.pauseChanges == [true, false] }
        XCTAssertEqual(host.unlinked, ends)
        XCTAssertEqual(host.conflicts, [.active, .paused])
    }

    @MainActor
    func testPendingReviewAndRevocationWinDuringHandoff() async throws {
        let host = try Host(), current = Host.Key(), next = Host.Key()
        try await host.listen()
        defer { host.receiver.stop() }
        try await host.pair(next)
        try await host.pair(current)
        host.pending = nil
        let (request, decision, _) = try await host.prove(Host.Key(), .pair)
        defer { request.cancel() }
        try await host.waitUntil { host.pending != nil }
        try await host.access(current, error: -3)
        XCTAssertEqual(host.conflicts, [.approval])
        let id = try XCTUnwrap(host.pending?.0)
        let closed = host.unlinked
        host.receiver.decide(id, allow: false)
        let rejection = try await host.read(decision)
        XCTAssertEqual(rejection["type"] as? String, "denied")
        try await host.waitUntil { host.unlinked > closed }
        let (link, old, _) = try await host.prove(current, .desktop)
        defer { link.cancel() }
        try await old.send(PCMode.control.configuration())
        let owner = try await host.read(old)
        XCTAssertEqual(owner["type"] as? String, "ready")
        let (candidate, stream, _) = try await host.prove(next, .desktop)
        defer { candidate.cancel() }
        try await Task.sleep(for: .milliseconds(80))
        try host.receiver.forget(next.publicKey.rawRepresentation.hex)
        try await old.message(["type": "stop"])
        let result = try await host.read(stream)
        XCTAssertEqual(result["code"] as? Int, -2)
        XCTAssertEqual(result["reason"] as? String, "pairing_required")
        XCTAssertEqual(host.conflicts, [.approval])
        try await host.access(current)
    }

    @MainActor
    func testSavedPermissionsSurviveRestartAndOnlyNarrowUntilLocalEdit() async throws {
        let server = try Host(), key = Host.Key(), old = Host.Key()
        defer { server.receiver?.stop() }
        try await server.listen(input: false)
        try await server.pair(old)
        try await server.listen(device: true, writable: true, clipboard: true)
        try await server.access(old, mode: .desktop, input: false)
        let before = try XCTUnwrap(server.receiver.pairings?.peers.first)
        XCTAssertFalse(before.deviceFiles || before.clipboard || before.fileWrite)
        try server.receiver.applyCurrentScope(to: before)
        XCTAssertThrowsError(try server.receiver.applyCurrentScope(to: before))
        try await server.access(old, mode: .desktop, clipboard: true, files: true)
        try await server.pair(key)
        try await server.listen(device: true, writable: true, clipboard: true)
        try await server.access(key, mode: .desktop, clipboard: true, files: true)
        try await server.listen(device: true, writable: false)
        try await server.access(key, mode: .desktop, clipboard: false, files: true)
        try await server.listen(input: false)
        try await server.access(key, mode: .desktop, input: false)
        try await server.access(key, channel: .fileBrowser, error: -2)
        try await server.listen(device: true, writable: true, clipboard: true)
        try await server.access(old, mode: .desktop, clipboard: true, files: true)
        XCTAssertNil(server.pending)
    }


    @MainActor
    func testTrustedDeviceOpensFilesBeforeAndAfterDesktopWithoutReview() async throws {
        let host = try Host(), key = Host.Key()
        defer { host.receiver?.stop() }
        try await host.listen(device: true, writable: true, clipboard: true)
        try await host.pair(key)
        try await host.listen(device: true, writable: true, clipboard: true)
        let reviews = host.reviews
        func openFiles(writable: Bool) async throws {
            // Stop at the synthetic greeting. No directory or clipboard reads.
            let (link, stream, _) = try await host.prove(key, .fileBrowser)
            defer { link.cancel() }
            let greeting = try await host.read(stream)
            XCTAssertEqual(greeting["type"] as? String, "files")
            XCTAssertEqual(greeting["writable"] as? Bool, writable)
        }
        try await openFiles(writable: true)
        try await host.access(key, mode: .desktop, input: true, clipboard: true, files: true)
        try await openFiles(writable: true)
        try await host.listen(device: true, writable: false, clipboard: true)
        try await openFiles(writable: false)
        try await host.listen(device: true, writable: true, clipboard: true)
        try await host.pair(key, temporary: .control)
        try await host.access(key, channel: .fileBrowser, error: -2)
        try await host.access(key, mode: .desktop, input: true, clipboard: false, files: false)
        try await host.waitUntil { host.receiver.temporaryAccess == nil }
        try await openFiles(writable: true)
        XCTAssertEqual(host.reviews, reviews + 1)
        XCTAssertEqual(host.receiver.pairings?.peers.count, 1)
        XCTAssertTrue(host.incoming.isEmpty)
    }

    @MainActor
    func testOnlyMissingFullDesktopGrantsFollowCurrentHostScope() async throws {
        let host = try Host()
        let full = Host.Key(), view = Host.Key(), control = Host.Key(), denied = Host.Key()
        defer { host.receiver?.stop() }
        func saved(_ key: Host.Key, _ display: Bool, _ input: Bool) -> [String: Any] {
            ["id": key.publicKey.rawRepresentation.hex, "name": "Handy Apple",
             "display": display, "input": input]
        }
        var explicit = saved(denied, true, true)
        explicit["access"] = ["deviceFiles": false, "fileWrite": false, "clipboard": false]
        let peers = [saved(full, true, true), saved(view, true, false), saved(control, false, true), explicit]
        host.ledger.bytes = try JSONSerialization.data(withJSONObject: [
            "version": 1, "host": host.identity.fingerprint, "peers": peers
        ])
        let original = host.ledger.bytes
        try await host.listen(device: true, writable: true, clipboard: true)
        for key in [view, control, denied] {
            try await host.access(key, channel: .fileBrowser, error: -2)
        }
        try await host.access(denied, mode: .desktop, input: true, clipboard: false, files: false)
        try await host.access(full, mode: .desktop, input: true, clipboard: true, files: true)
        try await host.listen(device: true, writable: false, clipboard: false)
        let (link, stream, _) = try await host.prove(full, .fileBrowser)
        defer { link.cancel() }
        let greeting = try await host.read(stream)
        XCTAssertEqual(greeting["type"] as? String, "files")
        XCTAssertEqual(greeting["writable"] as? Bool, false)
        link.cancel()
        try await host.listen(device: false, clipboard: false)
        try await host.access(full, channel: .fileBrowser, error: -2)
        try await host.access(full, mode: .desktop, clipboard: false, files: false)
        XCTAssertEqual(host.reviews, 0)
        XCTAssertEqual(host.ledger.bytes, original)
        explicit["access"] = NSNull()
        host.ledger.bytes = try JSONSerialization.data(withJSONObject: [
            "version": 1, "host": host.identity.fingerprint, "peers": [explicit]
        ])
        XCTAssertThrowsError(try host.ledger.open(host.identity.fingerprint))
    }

    @MainActor
    func testFullDesktopWithExplicitDenyStoresThatDistinction() throws {
        let ledger = Ledger()
        let key = Host.Key().publicKey.rawRepresentation.hex
        let book = try ledger.open()
        try book.remember(key: key, name: "Handy Apple", display: true, input: true,
                          deviceFiles: false, fileWrite: false, clipboard: false)
        let fields = try XCTUnwrap(JSONSerialization.jsonObject(with: XCTUnwrap(ledger.bytes)) as? [String: Any])
        let first = try XCTUnwrap((fields["peers"] as? [[String: Any]])?.first)
        let flags = try XCTUnwrap(first["access"] as? [String: Bool])
        XCTAssertEqual(flags, ["deviceFiles": false, "fileWrite": false, "clipboard": false])
        let peer = try XCTUnwrap(ledger.open().peer(key))
        XCTAssertFalse(peer.deviceFiles || peer.fileWrite || peer.clipboard)
    }

    @MainActor
    func testSavedFilesRequireBothGrantsAndNeverExpandReadonly() async throws {
        let server = try Host(), readOnly = Host.Key(), writer = Host.Key()
        defer { server.receiver?.stop() }
        try await server.listen(device: true)
        try await server.pair(readOnly)
        try await server.listen(device: true, writable: true)
        try await server.pair(writer)
        // Inspect the synthetic greeting only. No real directory listing.
        for (key, listenerWrites, expected) in [(writer, true, true), (writer, false, false), (readOnly, true, false)] {
            try await server.listen(device: true, writable: listenerWrites)
            let (link, stream, _) = try await server.prove(key, .fileBrowser)
            let greeting = try await server.read(stream)
            XCTAssertEqual(greeting["type"] as? String, "files")
            XCTAssertEqual(greeting["scope"] as? String, "device")
            XCTAssertEqual(greeting["writable"] as? Bool, expected)
            link.cancel()
            try await server.access(key, channel: .files, error: -2)
        }
        XCTAssertEqual(server.captures, 0)
        XCTAssertTrue(server.incoming.isEmpty)
    }

    @MainActor
    func testPrimaryApprovalAndTransferCannotChangeEachOthersScope() async throws {
        let server = try Host(), key = Host.Key()
        defer { server.receiver?.stop() }
        try await server.listen(device: true, writable: true)
        try await server.pair(key)
        server.pending = nil
        let (file, stream, _) = try await server.prove(key, .fileBrowser)
        defer { file.cancel() }
        let greeting = try await server.read(stream)
        XCTAssertEqual(greeting["type"] as? String, "files")
        let (request, reply, _) = try await server.prove(key, .pair)
        defer { request.cancel() }
        let denial = try await server.read(reply)
        XCTAssertEqual(denial["type"] as? String, "denied")
        XCTAssertNil(server.pending)
        XCTAssertEqual(server.fileSessions, 1)
        file.cancel()
        try await server.waitUntil { server.fileSessions == 0 }
        let (next, response, _) = try await server.prove(key, .pair)
        defer { next.cancel() }
        try await server.waitUntil { server.pending != nil }
        try await server.access(key, channel: .fileBrowser, error: -2)
        let approval = try XCTUnwrap(server.pending)
        server.receiver.allowTemporarily(approval.0, access: .view)
        let answer = try await server.read(response)
        XCTAssertEqual(answer["temporary"] as? Bool, true)
        try await server.access(key, channel: .fileBrowser, error: -2)
        XCTAssertEqual(server.fileSessions, 0)
    }

    @MainActor
    func testTemporarySignalsForOtherPlatformsAndOldAndroid() async throws {
        for (name, marked, guest) in [
            ("Handy Apple", true, false), ("Handy Android", false, false),
            ("Handy Android v2", true, false), ("Handy Windows - Desk", true, false),
            ("Handy Windows - ", false, false), ("Handy Apple Guest", true, true),
            ("Handy Windows Guest", true, true), ("Handy Android Guest", true, true)
        ] {
            let host = try Host(), key = Host.Key()
            defer { host.receiver?.stop() }
            try await host.listen()
            let (link, stream, signature) = try await host.prove(key, .pair, name: name)
            defer { link.cancel() }
            try await host.waitUntil { host.pending != nil }
            let (id, code) = try XCTUnwrap(host.pending)
            XCTAssertEqual(code, signature)
            if guest {
                XCTAssertThrowsError(try host.receiver.remember(id))
                host.receiver.decide(id, allow: true)
                XCTAssertNil(host.receiver.temporaryAccess)
                XCTAssertFalse(host.receiver.primaryAllowsInput)
            }
            host.receiver.allowTemporarily(id, access: .view)
            let result = try await host.read(stream)
            XCTAssertEqual(result["type"] as? String, "paired")
            XCTAssertEqual(result.count, marked ? 2 : 1)
            XCTAssertEqual(result["temporary"] as? Bool, marked ? true : nil)
            XCTAssertTrue(try XCTUnwrap(host.receiver.pairings).peers.isEmpty)
        }
    }

    @MainActor
    func testVisitorProofNeverRestoresAnExistingDeviceAfterTemporaryAccess() async throws {
        let host = try Host(), key = Host.Key()
        defer { host.receiver?.stop() }
        try await host.listen(device: true, writable: true, clipboard: true)
        try await host.pair(key)
        try await host.pair(key, temporary: .view)
        let (link, stream, _) = try await host.prove(key, .desktop, name: PCProof.appleGuestName)
        defer { link.cancel() }
        try await stream.send(PCMode.desktop.configuration())
        let first = try await host.read(stream)
        XCTAssertEqual(first["type"] as? String, "ready")
        XCTAssertFalse(try XCTUnwrap(first["capabilities"] as? [String]).contains("input"))
        link.cancel()
        try await host.waitUntil { host.receiver.temporaryAccess == nil }
        for name in [PCProof.appleGuestName, "Handy Windows Guest", "Handy Android Guest"] {
            for channel in [PCChannel.desktop, .splitDesktop, .splitInput, .fileBrowser, .files, .clipboard] {
                let (late, messages, _) = try await host.prove(key, channel, name: name)
                defer { late.cancel() }
                let reply = try await host.read(messages)
                XCTAssertEqual(reply["code"] as? Int, -4, "late visitor on \(channel)")
            }
        }
        try await host.access(key, mode: .desktop, input: true, clipboard: true, files: true)
    }

    @MainActor
    func testTemporaryAccessEndsAtDesktopCloseOrExpiryWithoutExtras() async throws {
        let server = try Host(), one = Host.Key(), two = Host.Key()
        defer { server.receiver?.stop() }
        try await server.listen(device: true, writable: true, clipboard: true)
        try await server.pair(one, temporary: .view)
        XCTAssertEqual(server.receiver.temporaryAccess, .view)
        try await server.access(one, channel: .fileBrowser, error: -2)
        try await server.access(one, mode: .desktop, input: false)
        XCTAssertNil(server.receiver.temporaryAccess)
        try await server.access(one, error: -2)
        try await server.pair(two, temporary: .control, lifetime: .milliseconds(550))
        let (link, stream, _) = try await server.prove(two, .desktop)
        defer { link.cancel() }
        try await stream.send(PCMode.control.configuration())
        let reply = try await server.read(stream)
        XCTAssertEqual(reply["type"] as? String, "ready")
        let disconnected = server.unlinked
        try await server.waitUntil { server.unlinked > disconnected }
        XCTAssertNil(server.receiver.temporaryAccess)
        try await server.access(two, error: -2)
        try await server.pair(two, temporary: .files)
        try await server.access(two, channel: .splitDesktop, mode: .desktop, error: -2)
        server.receiver.endTemporaryAccess()
        try await server.access(two, channel: .fileBrowser, error: -2)
        XCTAssertEqual(server.receiver.pairings?.peers.count, 0)
        XCTAssertNil(server.ledger.bytes)
    }

    @MainActor
    func testDisplaySleepCancelsSuspendedCaptureAndReplacesSameSizeCardWithoutReconnecting() async throws {
        let host = try Host(), key = Host.Key()
        try await host.listen()
        defer { host.receiver.stop() }
        try await host.pair(key)
        let approvals = host.approvals
        var frames = 0, closed = false, suspended = false, cancelled = false
        let view = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(host.port?.rawValue),
            pin: host.identity.fingerprint, identity: key, mode: .desktop, pair: false, autoReconnect: false) {
            if case .frame(let frame) = $0 {
                XCTAssertEqual(frame.image.width, 128)
                frames += 1
            }
            if case .closed = $0 { closed = true }
        }
        defer { view.stop() }
        view.start()
        try await host.waitUntil { frames == 1 && !host.changing }
        XCTAssertTrue(host.receiver.primaryIsPairedViewer)
        let card = HostPicture(waitingScreen: try host.pattern.capture().image)
        host.nextPicture = {
            suspended = true
            do { try await Task.sleep(for: .seconds(15)) }
            catch { cancelled = true; throw error }
            return card
        }
        host.receiver.displayChanged()
        try await host.waitUntil { suspended }
        host.nextPicture = { card }
        host.receiver.refreshDesktop()
        try await host.waitUntil { cancelled && frames == 2 && !host.changing }
        let count = host.captures
        try await Task.sleep(for: .milliseconds(300))
        XCTAssertEqual(host.captures, count)
        XCTAssertTrue(host.receiver.protectDesktop { card })
        try await host.waitUntil { frames == 3 && !host.changing }
        view.input(.text("ignored while locked"))
        host.nextPicture = nil
        try host.receiver.restoreDesktop(pairings: host.ledger.open(host.identity.fingerprint))
        try await host.waitUntil { frames == 4 && !host.changing }
        view.input(.text("awake"))
        try await host.waitUntil { host.incoming.last == .text("awake") }
        XCTAssertEqual(host.incoming, [.text("awake")])
        XCTAssertEqual(host.approvals, approvals)
        XCTAssertFalse(closed)
    }

    @MainActor
    func testProtectedDesktopRejectsVisitorsAndControlOnlyAndPreservesReadOnlyGrant() async throws {
        let host = try Host(), read = Host.Key(), keys = Host.Key(), guest = Host.Key()
        defer { host.receiver?.stop() }
        try await host.listen(input: false)
        try await host.pair(read)
        try await host.listen(display: false)
        try await host.pair(keys)
        try await host.listen()
        try await host.pair(guest, temporary: .control)
        let card = HostPicture(waitingScreen: try host.pattern.capture().image)
        XCTAssertTrue(host.receiver.protectDesktop { card })
        XCTAssertNil(host.receiver.temporaryAccess)
        try await host.access(guest, error: -2)
        try await host.access(keys, error: -2)
        try await host.access(read, channel: .splitDesktop, mode: .desktop, input: false)
        XCTAssertFalse(host.receiver.primaryAllowsInput)
        XCTAssertEqual(host.captures, 0)
        try host.receiver.restoreDesktop(pairings: host.ledger.open(host.identity.fingerprint))
        try await host.access(read, error: -6)
        try await host.access(guest, error: -2)
        XCTAssertTrue(host.incoming.isEmpty)
    }

    @MainActor
    func testProtectedDesktopKeepsPairedViewerAndNeverSendsTheUnlockedSourceOrRoutesStaleInput() async throws {
        let host = try Host(), key = Host.Key()
        try await host.listen(clipboard: true)
        defer { host.receiver.stop() }
        try await host.pair(key)
        host.pending = nil
        let locked = SyntheticDesktop()
        var frames = [Int](), closed = false
        let view = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(host.port?.rawValue),
            pin: host.identity.fingerprint, identity: key, mode: .desktop, pair: false, autoReconnect: false) {
            if case .frame(let frame) = $0 { frames.append(frame.image.width) }
            if case .closed = $0 { closed = true }
        }
        defer { view.stop() }
        view.start()
        try await host.waitUntil { frames.last == 128 }
        view.input(.key(0x19d, true))
        try await host.waitUntil { host.incoming.count == 1 }
        let initial = (host.captures, host.unlinked, host.approvals)
        XCTAssertTrue(host.receiver.protectDesktop { try locked.capture() })
        try await host.waitUntil { frames.last == 960 }
        XCTAssertFalse(host.receiver.primaryAllowsInput)
        view.input(.text("locked"))
        try await host.access(key, channel: .clipboard, error: -2)
        try await host.access(key, channel: .fileBrowser, error: -2)
        try await host.access(key, channel: .pair, error: -2)
        try await host.access(Host.Key(), channel: .desktop, error: -2)
        host.receiver.inviteController()
        XCTAssertNil(host.pending)
        XCTAssertEqual(host.captures, initial.0)
        XCTAssertFalse(closed)
        XCTAssertEqual(host.incoming, [.key(0x19d, true), .key(0x19d, false)])
        let book = try host.ledger.open(host.identity.fingerprint)
        try host.receiver.restoreDesktop(pairings: book)
        try await host.waitUntil { frames.last == 128 && !host.changing }
        view.input(.text("fresh"))
        try await host.waitUntil { host.incoming.last == .text("fresh") }
        XCTAssertEqual(host.incoming.count, 3)
        XCTAssertEqual(host.unlinked, initial.1)
        XCTAssertEqual(host.approvals, initial.2)
        XCTAssertFalse(closed)
    }

    @MainActor
    func testPairedViewerRefreshesOnlyTheProtectedSourceAfterDisplayWake() async throws {
        let host = try Host(), key = Host.Key()
        try await host.listen()
        defer { host.receiver.stop() }
        try await host.pair(key)
        let cover = HostPicture(waitingScreen: try SyntheticDesktop().capture().image)
        // An explicitly refreshed protected surface must never call host.capture.
        let second = try SyntheticDesktop(compact: true).capture()
        let third = try SyntheticDesktop().capture()
        var requests = 0, widths = [Int](), closed = false
        XCTAssertTrue(host.receiver.protectDesktop {
            requests += 1
            return requests == 1 ? cover : (requests == 2 ? second : third)
        })
        let view = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(host.port?.rawValue),
            pin: host.identity.fingerprint, identity: key, mode: .desktop, pair: false, autoReconnect: false) {
            if case .frame(let frame) = $0 { widths.append(frame.image.width) }
            if case .closed = $0 { closed = true }
        }
        defer { view.stop() }
        view.start()
        try await host.waitUntil { widths == [960] && !host.changing }
        view.input(.text("ignored"))
        host.receiver.refreshDesktop()
        try? await host.waitUntil { widths.count >= 2 && !host.changing }
        XCTAssertEqual(widths, [960, 128], "Display wake must invalidate the old cover on the existing connection")
        view.input(.text("also ignored"))
        host.receiver.displayChanged()
        try? await host.waitUntil { widths.count >= 3 && !host.changing }
        XCTAssertEqual(widths, [960, 128, 960], "A new protected frame must reach the viewer without a reconnect")
        try await Task.sleep(for: .milliseconds(200))
        XCTAssertEqual(requests, 3, "No polling while static")
        XCTAssertEqual(host.captures, 0)
        XCTAssertTrue(host.incoming.isEmpty)
        XCTAssertFalse(host.receiver.primaryAllowsInput)
        XCTAssertFalse(closed)
    }

    @MainActor
    func testPairedViewerCanDialDuringLockAndRevocationWinsBeforeResuming() async throws {
        let host = try Host(), key = Host.Key()
        try await host.listen()
        defer { host.receiver.stop() }
        try await host.pair(key)
        let locked = SyntheticDesktop()
        XCTAssertTrue(host.receiver.protectDesktop { try locked.capture() })
        var widths = [Int](), closed = false
        let view = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(host.port?.rawValue),
            pin: host.identity.fingerprint, identity: key, mode: .desktop, pair: false, autoReconnect: false) {
            if case .frame(let frame) = $0 { widths.append(frame.image.width) }
            if case .closed = $0 { closed = true }
        }
        defer { view.stop() }
        view.start()
        try await host.waitUntil { widths.last == 960 }
        view.input(.text("private"))
        XCTAssertThrowsError(try host.receiver.restoreDesktop(pairings: host.ledger.open(String(repeating: "8d", count: 32))))
        XCTAssertFalse(host.receiver.primaryAllowsInput)
        let book = try host.ledger.open(host.identity.fingerprint)
        try book.remove(key.publicKey.rawRepresentation.hex)
        try host.receiver.restoreDesktop(pairings: book)
        try await host.waitUntil { closed }
        XCTAssertFalse(widths.contains(128))
        XCTAssertEqual(host.captures, 0)
        XCTAssertTrue(host.incoming.isEmpty)
        try await host.access(key, error: -2)
    }

    @MainActor
    func testLockedListenerOnlyReportsStatusToRememberedDesktop() async throws {
        let server = try Host()
        let viewer = Host.Key()
        try await server.listen()
        defer { server.receiver.stop() }
        try await server.pair(viewer)
        server.pending = nil
        let (active, stream, _) = try await server.prove(viewer, .desktop)
        defer { active.cancel() }
        try await stream.send(PCMode.control.configuration())
        let initial = try await server.read(stream)
        XCTAssertEqual(initial["type"] as? String, "ready")
        let before = server.unlinked
        let approvals = server.approvals
        server.receiver.lockForStatus()
        let protected = try await server.presence(viewer)
        let stranger = try await server.presence(Host.Key())
        XCTAssertEqual(protected, .locked)
        XCTAssertEqual(stranger, .unpaired)
        XCTAssertEqual(server.unlinked, before + 1)
        XCTAssertFalse(server.receiver.primaryAllowsInput)
        for channel in [PCChannel.desktop, .splitDesktop] {
            let (link, check, _) = try await server.prove(viewer, channel)
            defer { link.cancel() }
            let reply = try await server.read(check)
            XCTAssertEqual(reply["code"] as? Int, -3)
            XCTAssertEqual(reply["reason"] as? String, "host_locked")
        }
        let (late, messages, _) = try await server.prove(viewer, .desktop, name: "Handy Windows Guest")
        defer { late.cancel() }
        let rejected = try await server.read(messages)
        XCTAssertEqual(rejected["code"] as? Int, -2)
        XCTAssertNil(rejected["reason"])
        try await server.access(Host.Key(), error: -2)
        try await server.access(viewer, channel: .pair, error: -2)
        try await server.access(viewer, channel: .fileBrowser, error: -2)
        try await server.access(viewer, channel: .clipboard, error: -2)
        XCTAssertEqual(server.approvals, approvals)
        XCTAssertNil(server.pending)
        XCTAssertEqual(server.captures, 0)
        XCTAssertTrue(server.incoming.isEmpty)
        var ended: String?
        let client = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(server.port?.rawValue),
            pin: server.identity.fingerprint, identity: viewer, mode: .desktop, pair: false) {
            if case .closed(let reason) = $0 { ended = reason }
        }
        defer { client.stop() }
        client.start()
        try await server.waitUntil { ended != nil }
        XCTAssertEqual(ended, "暂时无法接入这台 Mac")
        XCTAssertEqual(server.approvals, approvals)
        XCTAssertNil(server.pending)
        try await server.listen()
        try await server.access(viewer)
        XCTAssertNil(server.pending)
    }

    /// Exercise the actual RC 9 Windows peer against a loopback-only receiver.
    /// The lock below changes only this fixture, never the user's desktop.
    @MainActor
    func testWindowsApprovalAndLock() async throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HANDY_PC_RC9_FIXTURE"] == "1", let path = env["HANDY_RC9_AUTH_DIR"] else {
            throw XCTSkip("Use scripts/check-apple-windows.py --rc15 --rc15-9")
        }
        let folder = URL(fileURLWithPath: path)
        let host = try Host()
        try await host.listen()
        defer { host.receiver.stop() }
        func mark(_ name: String, _ text: String = "") throws {
            try text.write(to: folder.appendingPathComponent(name), atomically: true, encoding: .utf8)
        }
        func wait(_ name: String) async throws {
            try await host.waitUntil(seconds: 10) {
                FileManager.default.fileExists(atPath: folder.appendingPathComponent(name).path)
            }
        }
        try mark("port", String(try XCTUnwrap(host.port).rawValue))
        // The first request is explicitly temporary. The second starts as a
        // normal request but is narrowed by the Mac owner. Only the third persists.
        for (index, access) in [MacTemporaryAccess.view, .control, nil].enumerated() {
            try await host.waitUntil(seconds: 10) { host.pending != nil }
            let (id, code) = try XCTUnwrap(host.pending)
            host.pending = nil
            try await wait("check-\(index)")
            let check = try String(contentsOf: folder.appendingPathComponent("check-\(index)"), encoding: .utf8)
            guard code == check else { return XCTFail("Mismatched synthetic review") }
            let prior = host.unlinked
            if let access {
                if index == 0 { XCTAssertThrowsError(try host.receiver.remember(id)) }
                host.receiver.allowTemporarily(id, access: access)
                XCTAssertTrue(try XCTUnwrap(host.receiver.pairings).peers.isEmpty)
            } else {
                try host.receiver.remember(id)
                XCTAssertEqual(try XCTUnwrap(host.receiver.pairings).peers.count, 1)
            }
            try await wait("end-\(index)")
            try await host.waitUntil { host.unlinked >= prior + 2 }
            if access != nil {
                try await host.waitUntil { host.receiver.temporaryAccess == nil }
                XCTAssertFalse(host.receiver.primaryAllowsInput)
                XCTAssertTrue(try XCTUnwrap(host.receiver.pairings).peers.isEmpty)
            }
            try mark("ended-\(index)")
        }
        try await wait("lock")
        XCTAssertEqual(host.approvals, 3)
        XCTAssertNil(host.pending)
        XCTAssertTrue(host.incoming.isEmpty)
        host.receiver.lockForStatus()
        try mark("locked")
        try await wait("done")
        XCTAssertFalse(host.receiver.primaryAllowsInput)
        XCTAssertNil(host.pending)
    }

    @MainActor
    func testSignedViewerResumesAfterListenerRestartWithoutNewReviewAndRevocationWins() async throws {
        let server = try Host()
        defer { server.receiver?.stop() }
        let first = Host.Key(), second = Host.Key(), stranger = Host.Key()
        try await server.listen()
        try await server.pair(first)
        try await server.access(first)
        try await server.pair(second)
        try await server.listen()
        try await server.access(stranger, error: -2)
        XCTAssertNil(server.pending)
        XCTAssertEqual(server.captures, 0)
        try await server.access(first, channel: .splitDesktop, mode: .view, input: false)
        try await server.access(second)
        try await server.access(first)
        XCTAssertNil(server.pending)
        let id = first.publicKey.rawRepresentation.hex
        let (link, stream, _) = try await server.prove(first, .desktop)
        defer { link.cancel() }
        try await stream.send(PCMode.control.configuration())
        let ready = try await server.read(stream)
        XCTAssertEqual(ready["type"] as? String, "ready")
        let ends = server.unlinked
        try server.receiver.forget(id)
        XCTAssertGreaterThan(server.unlinked, ends)
        try await server.access(first, error: -2)
        try await server.access(second)
        try await server.listen()
        try await server.access(first, error: -2)
        try await server.access(second)
        XCTAssertEqual(server.receiver.pairings?.peers.count, 1)
        XCTAssertNil(server.pending)
        XCTAssertTrue(server.incoming.isEmpty)
    }

    @MainActor
    func testTemporaryDenialAndNarrowGrantsNeverAcquireMorePermissions() async throws {
        let server = try Host()
        defer { server.receiver?.stop() }
        let viewer = Host.Key(), once = Host.Key(), failed = Host.Key()
        try await server.listen(input: false)
        try await server.pair(viewer)
        try await server.pair(once, persist: false)
        try await server.pair(failed, failWrite: true)
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        try await server.listen(files: folder)
        try await server.access(once, error: -2)
        try await server.access(failed, error: -2)
        try await server.access(viewer, channel: .splitDesktop, mode: .desktop, input: false)
        try await server.access(viewer, channel: .fileBrowser, error: -2)
        try await server.access(viewer, error: -6)
        try await server.listen(display: false)
        try await server.access(viewer, error: -6)
        XCTAssertEqual(server.receiver.pairings?.peers.count, 1)
        XCTAssertNil(server.pending)
        XCTAssertTrue(server.incoming.isEmpty)
    }

    /// Verify the production connection, cumulative acknowledgments and pause boundary.
    /// This uses a 128 × 64 test pattern, not a physical display or a video benchmark.
    @MainActor
    func testControllerRefreshLimitAndResumeUseOnlyCurrentPictures() async throws {
        for limit in PCRefreshLimit.allCases {
            let server = try Host()
            try await server.listen(cadence: .smooth)
            defer { server.receiver.stop() }
            let viewer = Host.Key()
            try await server.pair(viewer)
            let initialReviews = server.reviews
            var times = [TimeInterval](), sequences = [UInt32](), positions = [Int]()
            let connection = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(server.port?.rawValue),
                pin: server.identity.fingerprint, identity: viewer, mode: .desktop, pair: false,
                refresh: limit, autoReconnect: false) { event in
                switch event {
                case .frame(let frame):
                    times.append(ProcessInfo.processInfo.systemUptime)
                    sequences.append(frame.sequence)
                    positions.append(frame.x)
                case .closed, .reconnecting, .check, .paired:
                    XCTFail("Changing a local presentation limit cannot require a new session")
                default: break
                }
            }
            defer { connection.stop() }
            connection.start()
            try await server.waitUntil { times.count >= 34 }
            // Ignore the preview and initial geometry change. Scheduler delays can
            // reduce throughput, so only test the upper bound, never a minimum fps.
            let duration = times[33] - times[3]
            if limit != .automatic {
                // Allow one half-period of previous timer slip and the 4 ms early edge.
                XCTAssertGreaterThanOrEqual(duration, 29.5 / Double(limit.rawValue) - 0.005)
            }
            XCTAssertTrue(zip(sequences, sequences.dropFirst()).allSatisfy { $0 < $1 })
            print("Synthetic desktop limit \(limit.rawValue), 30 intervals \(Int(duration * 1000)) ms, sequence delta \(Int(sequences[33]) - Int(sequences[3]))")
            let before = times.count
            connection.enterBackground()
            try await server.waitUntil { server.pauseChanges == [true] }
            let paused = server.captures
            server.pattern.apply(.move(93, 28))
            try await Task.sleep(nanoseconds: 90_000_000)
            XCTAssertEqual(times.count, before)
            XCTAssertEqual(server.captures, paused)
            connection.enterForeground()
            try await server.waitUntil { times.count >= before + 6 }
            XCTAssertTrue(positions.dropFirst(before).allSatisfy { $0 == 93 })
            XCTAssertEqual(server.pauseChanges, [true, false])
            XCTAssertEqual(server.reviews, initialReviews)
            XCTAssertTrue(server.incoming.isEmpty)
            connection.stop()
            let stopped = times.count
            try await Task.sleep(nanoseconds: 60_000_000)
            XCTAssertEqual(times.count, stopped)
        }
    }

    @MainActor
    func testForegroundUsesSameVerifiedSocketWhileOpeningAndWhileStreaming() async throws {
        let server = try Host()
        try await server.listen()
        defer { server.receiver.stop() }
        let viewer = Host.Key()
        try await server.pair(viewer)
        server.pending = nil
        var reviews = 0, frames = 0, checks = 0, retries = 0, ended = false, valid = true
        let before = server.unlinked
        let viewerLink = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(server.port?.rawValue),
            pin: server.identity.fingerprint, identity: viewer, mode: .desktop, pair: false,
            validateBinding: { checks += 1; return valid }) { event in
            switch event {
            case .check: reviews += 1
            case .frame: frames += 1
            case .reconnecting: retries += 1
            case .closed: ended = true
            default: break
            }
        }
        defer { viewerLink.stop() }
        viewerLink.start()
        viewerLink.enterBackground()
        try await server.waitUntil { server.captures > 0 }
        try await Task.sleep(nanoseconds: 150_000_000)
        XCTAssertEqual(frames, 0)
        viewerLink.enterForeground()
        try await server.waitUntil { frames > 0 }
        viewerLink.input(.key(65, true))
        try await server.waitUntil { server.incoming.contains(.key(65, true)) }
        viewerLink.enterBackground()
        viewerLink.enterBackground()
        viewerLink.input(.text("never send"))
        server.pattern.requestMotion()
        let count = frames
        try await Task.sleep(nanoseconds: 300_000_000)
        XCTAssertEqual(frames, count)
        XCTAssertEqual(server.incoming, [.key(65, true), .key(65, false)])
        XCTAssertEqual(server.unlinked, before)
        viewerLink.enterForeground()
        viewerLink.enterForeground()
        try await server.waitUntil { frames > count }
        XCTAssertEqual(checks, 2)
        XCTAssertEqual(reviews, 0)
        XCTAssertEqual(retries, 0)
        XCTAssertNil(server.pending)
        XCTAssertFalse(ended)
        viewerLink.enterBackground()
        valid = false
        viewerLink.enterForeground()
        XCTAssertTrue(ended)
        try await server.waitUntil { server.unlinked > before }
        XCTAssertEqual(retries, 0)
    }

    @MainActor
    func testResumeCreditsElapsedBackoffAndRechecksBindingBeforeDial() async throws {
        for lostWhileAway in [false, true] {
            let server = try Host()
            try await server.listen()
            defer { server.receiver.stop() }
            let viewer = Host.Key()
            try await server.pair(viewer)
            var ready = false, retries = 0, checks = 0
            var interruption: PCInterruptionReason?
            let link = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(server.port?.rawValue),
                pin: server.identity.fingerprint, identity: viewer, mode: .view, pair: false,
                validateBinding: { checks += 1; return checks == 1 }) { event in
                    switch event {
                    case .frame: ready = true
                    case .reconnecting: retries += 1
                    case .paired, .temporaryPair, .check: XCTFail("Returning must not request a new grant")
                    default: break
                    }
                }
            defer { link.stop() }
            link.onInterruption = { interruption = $0 }
            link.start()
            try await server.waitUntil { ready }
            if lostWhileAway { link.enterBackground() }
            server.receiver.stop()
            if !lostWhileAway {
                try await server.waitUntil { retries == 1 }
                link.enterBackground()
            }
            try await Task.sleep(nanoseconds: 1_250_000_000)
            XCTAssertEqual(checks, 0)
            XCTAssertEqual(retries, lostWhileAway ? 0 : 1)
            XCTAssertNil(interruption)
            let start = ProcessInfo.processInfo.systemUptime
            link.enterForeground()
            try await server.waitUntil { interruption != nil }
            let elapsed = ProcessInfo.processInfo.systemUptime - start
            print("Resume after network loss while parked=\(lostWhileAway), binding decision \(Int(elapsed * 1000)) ms")
            XCTAssertLessThan(elapsed, 0.75, "Restarted a complete one-second backoff on return")
            XCTAssertEqual(interruption, .binding)
            XCTAssertEqual(checks, 2)
            XCTAssertEqual(retries, 1)
        }
    }

    @MainActor
    func testReturningStillChecksLocalRevocationWithAutoReconnectOff() async throws {
        let server = try Host()
        try await server.listen()
        defer { server.receiver.stop() }
        let viewer = Host.Key()
        try await server.pair(viewer)
        server.pending = nil
        var valid = true, ready = false, closed = false, checks = 0
        let link = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(server.port?.rawValue),
            pin: server.identity.fingerprint, identity: viewer, mode: .control, pair: false,
            validateBinding: { checks += 1; return valid }, autoReconnect: false) { event in
            switch event {
            case .controlsReady: ready = true
            case .closed: closed = true
            case .check, .paired, .temporaryPair, .reconnecting: XCTFail("Unexpected reconnection or pairing")
            default: break
            }
        }
        link.start()
        defer { link.stop() }
        try await server.waitUntil { ready }
        link.enterBackground()
        valid = false
        link.enterForeground()
        XCTAssertTrue(closed)
        XCTAssertEqual(checks, 1)
        XCTAssertNil(server.pending)
        XCTAssertTrue(server.incoming.isEmpty)
    }

    @MainActor
    func testWindows104PositionsAtMacReceiver() async throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HANDY_PC_RC19_FIXTURE"] == "1", let path = env["HANDY_104_HOST"] else {
            throw XCTSkip("Use scripts/check-apple-windows.py --rc15 --rc15-19 --input-only")
        }
        let folder = URL(fileURLWithPath: path)
        let host = try Host()
        try await host.listen()
        defer { host.receiver.stop() }
        func mark(_ name: String, _ text: String = "") throws {
            try text.write(to: folder.appendingPathComponent(name), atomically: true, encoding: .utf8)
        }
        try mark("port", String(try XCTUnwrap(host.port).rawValue))
        let check = folder.appendingPathComponent("synthetic-check")
        try await host.waitUntil(seconds: 8) { host.pending != nil && FileManager.default.fileExists(atPath: check.path) }
        let (id, code) = try XCTUnwrap(host.pending)
        guard try String(contentsOf: check, encoding: .utf8) == code else { return XCTFail("Wrong test approval") }
        try host.receiver.remember(id)
        try await host.waitUntil { host.unlinked == 1 }
        try mark("ready")
        var receiver = MacKeyState()
        let positions = (UInt16(0)...127).filter(PCKeyLayout.supports)
        XCTAssertEqual(positions.count, 104)
        for (index, key) in positions.enumerated() {
            let offset = index * 2
            try await host.waitUntil { host.incoming.count >= offset + 2 }
            for edge in 0...1 {
                guard case let .key(wire, down) = host.incoming[offset + edge],
                      let event = receiver.apply(code: wire, down: down) else { return XCTFail("Missing edge") }
                XCTAssertEqual(event.key, key)
                XCTAssertEqual(event.down, edge == 0)
            }
            if (index + 1) % 8 == 0 { try mark("keys-\(index + 1)") }
        }
        var shortcuts = [[17, 37], [17, 39], [0x11d, 0x1cb], [0x19d, 0x1cd],
                         [0x11d, 0x1cb], [91, 0x1cd], [0x19d, 0x1cb]].flatMap(PCKeys.chord)
        let rc37 = env["HANDY_PC_RC37_KEYS"] == "1"
        if rc37 {
            // Menu Command-comma, then physical Win+comma, right Win+A, left Win+1.
            shortcuts += [[91, 0x133], [91, 0x133], [92, 0x11e], [91, 0x102]].flatMap(PCKeys.chord)
        }
        let tail: [PCInput] = [.click(37, 12, 3, true), .click(37, 12, 3, false)]
            + PCKeys.chord([0x102, 0x14f, 0x19d, 0x14e]) + shortcuts
        try await host.waitUntil { host.incoming.count >= positions.count * 2 + tail.count }
        XCTAssertEqual(Array(host.incoming.dropFirst(positions.count * 2)), tail)
        XCTAssertTrue(host.receiver.primaryHasPairedControl)
        XCTAssertTrue(host.receiver.primaryAllowsInput)
        var state = MacKeyState(), keys = [UInt16]()
        for input in host.incoming.suffix(shortcuts.count) {
            guard case let .key(code, down) = input else { return XCTFail("Expected keyboard shortcut") }
            let edge = try XCTUnwrap(state.apply(code: code, down: down))
            keys.append(edge.key)
            if keys.count.isMultiple(of: 4) {
                XCTAssertTrue(state.modifiers.isEmpty)
                XCTAssertTrue(state.release().isEmpty)
            }
        }
        // The sixth chord deliberately maps the left Control to Command.
        var expected: [UInt16] = [59, 123, 123, 59, 59, 124, 124, 59,
                                  59, 123, 123, 59, 62, 124, 124, 62,
                                  59, 123, 123, 59, 55, 124, 124, 55, 62, 123, 123, 62]
        if rc37 {
            expected += [55, 43, 43, 55, 55, 43, 43, 55, 54, 0, 0, 54, 55, 18, 18, 55]
        }
        XCTAssertEqual(keys, expected)
        try mark("done")
        try await host.waitUntil { host.unlinked == 2 }
        XCTAssertEqual(host.reviews, 1)
        XCTAssertEqual(host.incoming.count, positions.count * 2 + tail.count)
    }

    @MainActor
    func testWindowsViewerReadsCaretOnlyOnApprovedForegroundDesktop() async throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HANDY_PC_CARET_FIXTURE"] == "1", let path = env["HANDY_CARET_HOST"],
              let mode = env["HANDY_CARET_MODE"] else {
            throw XCTSkip("Use scripts/check-apple-windows.py --rc15 --rc15-18 --sessions-only caret")
        }
        let folder = URL(fileURLWithPath: path)
        let host = try Host(), screen = SyntheticDesktop()
        let mapping = try XCTUnwrap(MacCaptureGeometry(displayID: 3, bounds: CGRect(x: -15, y: 4, width: 64, height: 32),
                                                       pixelWidth: 128, pixelHeight: 64, limit: .native))
        var displayed = 0, reads = 0
        host.nextPicture = { [unowned host] in
            while displayed < host.incoming.count {
                host.pattern.apply(host.incoming[displayed])
                displayed += 1
            }
            let frame = try host.pattern.capture()
            return HostPicture(image: frame.image, cursor: frame.cursor, captureGeometry: mapping)
        }
        let caret = MacCaretSource(available: { $0 == mapping && mode != "denied" }, read: { [unowned host] _ in
            reads += 1
            guard case .text(let action) = host.incoming.last else { return nil }
            if action == "secure" { return nil }
            let line = action == "line"
            return CGRect(x: line ? -12 : -2.5, y: line ? 18 : 8, width: 0, height: 7)
        })
        try await host.listen(caret: caret)
        defer { host.receiver.stop() }
        func mark(_ name: String, _ text: String = "") throws {
            try text.write(to: folder.appendingPathComponent(name), atomically: true, encoding: .utf8)
        }
        func wait(_ name: String) async throws {
            try await host.waitUntil(seconds: 10) { FileManager.default.fileExists(atPath: folder.appendingPathComponent(name).path) }
        }
        try mark("port", String(try XCTUnwrap(host.port).rawValue))
        try await host.waitUntil(seconds: 8) { host.pending != nil }
        try await wait("check")
        let (id, code) = try XCTUnwrap(host.pending)
        guard try String(contentsOf: folder.appendingPathComponent("check"), encoding: .utf8) == code else {
            return XCTFail("Unexpected test approval")
        }
        try host.receiver.remember(id)
        try await host.waitUntil { host.unlinked == 1 }
        if mode == "locked" { XCTAssertTrue(host.receiver.protectDesktop { try screen.capture() }) }
        try mark("ready")
        if mode == "control" {
            // The input lane can legitimately overtake the first display ACK.
            try await host.waitUntil(seconds: 8) { !host.incoming.isEmpty }
            try mark("input")
            try await wait("protect")
            XCTAssertEqual(host.pauseChanges, [true, false])
            XCTAssertGreaterThanOrEqual(reads, 3)
            XCTAssertTrue(host.receiver.protectDesktop { try screen.capture() })
            let before = reads
            try await wait("covered")
            XCTAssertEqual(reads, before)
            XCTAssertEqual(host.incoming, ["one", "same", "secure", "line", "line"].map(PCInput.text))
        }
        try await wait("finish")
        if mode != "control" { XCTAssertEqual(reads, 0) }
        try mark("done")
        try await host.waitUntil { host.unlinked == 2 }
        XCTAssertEqual(host.reviews, 1)
    }

    @MainActor
    func testWindowsViewerEntersProtectedMacAndRecoversWithoutPairingAgain() async throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HANDY_PC_RC12_FIXTURE"] == "1", let path = env["HANDY_LOCK_HOST"] else {
            throw XCTSkip("Use scripts/check-apple-windows.py --rc15 --rc15-14 --sessions-only lock")
        }
        let folder = URL(fileURLWithPath: path)
        let host = try Host(), screen = SyntheticDesktop()
        try await host.listen(clipboard: true)
        defer { host.receiver.stop() }
        func mark(_ name: String, _ text: String = "") throws {
            try text.write(to: folder.appendingPathComponent(name), atomically: true, encoding: .utf8)
        }
        func wait(_ name: String, seconds: Int = 9) async throws {
            try await host.waitUntil(seconds: seconds) {
                FileManager.default.fileExists(atPath: folder.appendingPathComponent(name).path)
            }
        }
        try mark("port", String(try XCTUnwrap(host.port).rawValue))
        try await host.waitUntil(seconds: 8) { host.pending != nil }
        try await wait("check")
        let (id, code) = try XCTUnwrap(host.pending)
        let check = try String(contentsOf: folder.appendingPathComponent("check"), encoding: .utf8)
        guard code == check else { return XCTFail("Unexpected test approval") }
        host.pending = nil
        try host.receiver.remember(id)
        try await host.waitUntil { host.unlinked == 1 }
        XCTAssertTrue(host.receiver.protectDesktop { try screen.capture() })
        try mark("locked")
        for index in 0..<2 {
            try await wait("resume-\(index)", seconds: 24)
            XCTAssertEqual(host.unlinked, 1)
            XCTAssertTrue(host.incoming.isEmpty)
            XCTAssertFalse(host.receiver.primaryAllowsInput)
            try host.receiver.restoreDesktop(pairings: host.ledger.open(host.identity.fingerprint))
            try await host.waitUntil(seconds: 8) { !host.changing && host.receiver.primaryAllowsInput }
            try mark("restored-\(index)")
            try await host.waitUntil(seconds: 8) { host.incoming.last == .text("new") }
            XCTAssertEqual(host.incoming, [.text("new")])
            host.incoming.removeAll()
            if index == 0 {
                let last = host.captures
                XCTAssertTrue(host.receiver.protectDesktop { try screen.capture() })
                try await wait("relocked")
                XCTAssertEqual(host.captures, last)
            }
        }
        try mark("done")
        try await host.waitUntil { host.unlinked == 2 }
        XCTAssertEqual(host.reviews, 1)
        XCTAssertTrue(host.conflicts.isEmpty && host.pending == nil)
    }

    @MainActor
    func testWindowsViewerStartsMotionOnMac() async throws {
        let env = ProcessInfo.processInfo.environment
        let cases = ["space", "wheel", "space24", "wheel24", "wheelBody24", "video16"]
        let parts = env["HANDY_MOTION_GESTURE"]?.split(separator: "-") ?? []
        let fullOnset = env["HANDY_RELEASE_MOTION"] == "1"
        let onset = env["HANDY_PC_ONSET"] == "1" && parts.count == 3 &&
            ["space", "wheel"].contains(parts[0]) &&
            (["offer", "timer"].contains(parts[1]) || (fullOnset && parts[1] == "cold")) &&
            ["4", "8", "12"].contains(parts[2])
        guard env["HANDY_PC_MOTION_FIXTURE"] == "1", let path = env["HANDY_MOTION_HOST"],
              let kind = env["HANDY_MOTION_GESTURE"], cases.contains(kind) || onset else {
            throw XCTSkip("Use scripts/check-apple-windows.py --rc15 --rc15-23 --sessions-only motion")
        }
        let root = URL(fileURLWithPath: path)
        let host = try Host()
        let space = kind.hasPrefix("space")
        let video = kind == "video16"
        #if HANDY_VIDEO_TIMING
        let videoClock = video && env["HANDY_PC_VIDEO_CLOCK"] == "1" ? VideoClock() : nil
        if let mode = env["HANDY_PC_SYNTHETIC_SURFACE"] {
            try XCTUnwrap(videoClock).surfaces = MacTestPicture.VideoSurfaces(mode: mode)
        }
        defer { videoClock?.stop() }
        #endif
        let expected: [PCInput]
        if video {
            expected = Array(repeating: .scrollAt(x: 400, y: 400, vertical: 120, horizontal: 0), count: 71)
        } else if space {
            expected = [.key(0x19d, true), .key(0x1cd, true), .key(0x1cd, false), .key(0x19d, false)]
        } else {
            expected = [.scrollAt(x: 22, y: 13, vertical: 120, horizontal: 0),
                        .scrollAt(x: 22, y: 13, vertical: -120, horizontal: 0)]
        }
        var ticks = 0
        var onsetTimes = [UInt64]()
        var triggered: TimeInterval?
        var waitMS = 0.0, drawMS = 0.0
        if video {
            host.nextPicture = { [unowned host] in
                ticks += 1
                #if HANDY_VIDEO_TIMING
                if let videoClock { return try videoClock.take(host) }
                // Associate the marker with this exact surface. Another input
                // may arrive while the actor is awaiting hardware compression.
                let marker = host.incoming.count
                let start = clock_gettime_nsec_np(CLOCK_UPTIME_RAW)
                let picture = try MacTestPicture.videoPlane(ticks, inputs: marker)
                let drawn = clock_gettime_nsec_np(CLOCK_UPTIME_RAW)
                let arrival = marker > 0 ? host.injected[marker - 1] : 0
                return host.traced(picture, marker: marker, injected: arrival, start: start, drawn: drawn)
                #else
                return try MacTestPicture.videoPlane(ticks, inputs: host.incoming.count)
                #endif
            }
        } else if kind.hasSuffix("24") {
            host.onSecondInput = { triggered = ProcessInfo.processInfo.systemUptime }
            let frame = try MacTestPicture.motionSequence(space: space, markerX: kind == "wheelBody24" ? 512 : 8)
            var current = try frame(0)
            var start: TimeInterval?
            host.nextPicture = { [unowned host] in
                guard let triggered, host.incoming.count >= 2 else { return current }
                #if HANDY_VIDEO_TIMING
                let sampled = clock_gettime_nsec_np(CLOCK_UPTIME_RAW)
                #endif
                let now = ProcessInfo.processInfo.systemUptime
                let origin = start ?? now
                start = origin
                // Advance by elapsed time, never by capture count. A slow
                // sender must skip stale positions and still deliver the last.
                let due = min(24, 1 + Int((now - origin) * 60))
                if due > ticks {
                    current = try frame(due)
                    if ticks == 0 {
                        waitMS = (now - triggered) * 1000
                        drawMS = (ProcessInfo.processInfo.systemUptime - now) * 1000
                    }
                    ticks = due
                }
                #if HANDY_VIDEO_TIMING
                // The second event starts either gesture. Keep sampling and
                // submission separate, even when this phase has not advanced.
                let drawn = clock_gettime_nsec_np(CLOCK_UPTIME_RAW)
                let arrival = host.injected[1]
                host.motionSamples.append([UInt64(due), arrival, sampled, drawn])
                return host.traced(current, marker: due, injected: arrival, start: sampled, drawn: drawn)
                #else
                return current
                #endif
            }
        } else if onset {
            let w = fullOnset ? 1920 : 321, h = fullOnset ? 1080 : 181
            let base = try MacTestPicture.motion(0, width: w, height: h)
            var moved = try MacTestPicture.motion(1, width: w, height: h)
            #if HANDY_VIDEO_TIMING
            if parts[1] == "cold" { MacReceiver.skipMotionPreparationForTrial() }
            moved.submitted = { [weak host] _, encoded in
                guard let host, host.onsetIndex == nil else { return }
                host.onsetIndex = encoded.trial?.index
            }
            #endif
            let delay = try XCTUnwrap(Int(parts[2]))
            let notify = parts[1] == "offer"
            host.nextPicture = { [unowned host] in
                guard host.incoming.count >= 2 else { return base }
                if onsetTimes.isEmpty {
                    // Both paths first sample the old surface. Only the offer path
                    // can tell the sampler when the replacement is actually ready.
                    onsetTimes.append(clock_gettime_nsec_np(CLOCK_UPTIME_RAW))
                    DispatchQueue.main.asyncAfter(deadline: .now() + .milliseconds(delay)) { [weak host] in
                        onsetTimes.append(clock_gettime_nsec_np(CLOCK_UPTIME_RAW))
                        if notify { host?.receiver.surfaceAvailable() }
                    }
                }
                guard onsetTimes.count > 1 else { return base }
                if onsetTimes.count == 2 { onsetTimes.append(clock_gettime_nsec_np(CLOCK_UPTIME_RAW)) }
                return moved
            }
        } else {
            let base = try MacTestPicture.motion(0), moved = try MacTestPicture.motion(1)
            host.nextPicture = { [unowned host] in
                if host.incoming.count >= 2 { ticks += 1 }
                // Model two stale display surfaces before the compositor catches up.
                return ticks > 2 ? moved : base
            }
        }
        try await host.listen(cadence: .smooth)
        defer { host.receiver.stop() }
        let port = try XCTUnwrap(host.port)
        try String(port.rawValue).write(to: root.appendingPathComponent("port"), atomically: true, encoding: .utf8)
        let approval = root.appendingPathComponent("check")
        try await host.waitUntil(seconds: 8) { host.pending != nil && FileManager.default.fileExists(atPath: approval.path) }
        let (id, code) = try XCTUnwrap(host.pending)
        guard try String(contentsOf: approval, encoding: .utf8) == code else { return XCTFail("Loopback mismatch") }
        try host.receiver.remember(id)
        // Input and frame ACKs use independent sockets. Wait for the host's
        // receipt before testing a gesture on an already drawn desktop.
        try await host.waitUntil { host.firstDisplayAcknowledged }
        try Data().write(to: root.appendingPathComponent("acknowledged"))
        try await host.waitUntil(seconds: video ? 28 : 8) {
            host.incoming.count >= expected.count && (onset ? onsetTimes.count == 3 : ticks > 2)
        }
        XCTAssertEqual(host.incoming, expected)
        XCTAssertEqual(host.reviews, 1)
        try await host.waitUntil(seconds: 8) { FileManager.default.fileExists(atPath: root.appendingPathComponent("end").path) }
        XCTAssertEqual(host.incoming, expected)
        if onset {
            #if HANDY_VIDEO_TIMING
            if fullOnset {
                try JSONEncoder().encode(XCTUnwrap(host.onsetIndex)).write(
                    to: root.appendingPathComponent("index.json"), options: .atomic)
            }
            #endif
            try JSONEncoder().encode(onsetTimes).write(to: root.appendingPathComponent("onset.json"), options: .atomic)
        }
        #if HANDY_VIDEO_TIMING
        if let videoClock {
            videoClock.stop()
            if videoClock.surfaces != nil {
                try JSONEncoder().encode(host.encodingTimes).write(
                    to: root.appendingPathComponent("encoder.json"), options: .atomic)
                try JSONEncoder().encode(host.processedTimes).write(
                    to: root.appendingPathComponent("processed.json"), options: .atomic)
                try JSONEncoder().encode(host.surfacePaths).write(
                    to: root.appendingPathComponent("surfaces.json"), options: .atomic)
            }
            try JSONEncoder().encode(videoClock.anchor).write(
                to: root.appendingPathComponent("anchor.json"), options: .atomic)
            try JSONEncoder().encode(videoClock.costs).write(
                to: root.appendingPathComponent("costs.json"), options: .atomic)
            try JSONEncoder().encode(videoClock.offers).write(
                to: root.appendingPathComponent("offers.json"), options: .atomic)
        }
        if kind.hasSuffix("24") {
            try JSONEncoder().encode(host.motionSamples).write(
                to: root.appendingPathComponent("sampled.json"), options: .atomic)
        }
        if video || kind.hasSuffix("24") {
            // Transfer numeric fixture timings only, after the measurement window.
            try JSONEncoder().encode(host.submissions).write(
                to: root.appendingPathComponent("submitted.json"), options: .atomic)
        }
        #endif
        if kind.hasSuffix("24") {
            XCTAssertEqual(ticks, 24)
            print(String(format: "source24 %@ input_to_capture_ms=%.2f draw_ms=%.2f", kind, waitMS, drawMS))
        }
    }

    @MainActor
    func testWindowsViewerHandsOffMacDesktop() async throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HANDY_PC_RC20_FIXTURE"] == "1", let path = env["HANDY_HANDOFF_HOST"] else {
            throw XCTSkip("Use scripts/check-apple-windows.py --rc15 --rc15-20 --sessions-only handoff")
        }
        let root = URL(fileURLWithPath: path)
        func mark(_ name: String, _ text: String = "") throws {
            try text.write(to: root.appendingPathComponent(name), atomically: true, encoding: .utf8)
        }
        let host = try Host()
        try await host.listen()
        defer { host.receiver.stop() }
        try mark("port", String(try XCTUnwrap(host.port).rawValue))
        for index in 0..<2 {
            let path = root.appendingPathComponent("check-\(index)")
            try await host.waitUntil(seconds: 10) { host.pending != nil && FileManager.default.fileExists(atPath: path.path) }
            let (id, check) = try XCTUnwrap(host.pending)
            host.pending = nil
            guard try String(contentsOf: path, encoding: .utf8) == check else {
                return XCTFail("Synthetic viewer mismatch")
            }
            try host.receiver.remember(id)
        }
        try await host.waitUntil(seconds: 8) { host.incoming == [.text("owner")] }
        XCTAssertTrue(host.receiver.primaryHasPairedControl)
        let before = host.unlinked
        try mark("ready")
        try await host.waitUntil(seconds: 8) { host.incoming.last == .text("still-active") }
        XCTAssertEqual(host.unlinked, before)
        try mark("retained")
        try await host.waitUntil(seconds: 8) { host.pauseChanges == [true] }
        try mark("parked")
        try await host.waitUntil(seconds: 8) { host.unlinked > before }
        try await host.waitUntil(seconds: 8) { host.incoming.last == .text("replacement") }
        XCTAssertEqual(host.incoming, [.text("owner"), .text("still-active"), .text("replacement")])
        XCTAssertEqual(host.conflicts, [.active, .active, .paused])
        XCTAssertEqual(host.unlinked, before + 1)
        XCTAssertEqual(host.reviews, 2)
        XCTAssertEqual(host.receiver.pairings?.peers.count, 2)
        try mark("received")
        try await host.waitUntil(seconds: 8) { host.unlinked > before + 1 }
    }

    @MainActor
    func testWindowsViewerSwitchesMacHosts() async throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HANDY_PC_RC12_FIXTURE"] == "1", let path = env["HANDY_TABS_HOST"] else {
            throw XCTSkip("Use scripts/check-apple-windows.py --rc15 --rc15-12 --sessions-only")
        }
        let folder = URL(fileURLWithPath: path)
        let a = try Host(), b = try Host()
        try await a.listen()
        defer { a.receiver.stop() }
        try await b.listen(input: false)
        defer { b.receiver.stop() }

        func mark(_ name: String, _ text: String = "") throws {
            try text.write(to: folder.appendingPathComponent(name), atomically: true, encoding: .utf8)
        }
        for (index, host) in [a, b].enumerated() {
            try mark("port-\(index)", String(try XCTUnwrap(host.port).rawValue))
            let file = folder.appendingPathComponent("check-\(index)")
            try await host.waitUntil(seconds: 10) { host.pending != nil && FileManager.default.fileExists(atPath: file.path) }
            let (id, check) = try XCTUnwrap(host.pending)
            host.pending = nil
            guard try String(contentsOf: file, encoding: .utf8) == check else {
                return XCTFail("Synthetic device mismatch")
            }
            try host.receiver.remember(id)
        }
        try await a.waitUntil(seconds: 8) { a.incoming == [.key(0x19d, true), .button(1, true)] }
        try mark("held")
        try await a.waitUntil { a.pauseChanges == [true] }
        let baseline = a.captures
        let sessions = (a.unlinked, b.unlinked)
        XCTAssertEqual(a.incoming.count, 4)
        XCTAssertTrue(a.incoming.contains(.key(0x19d, false)))
        XCTAssertTrue(a.incoming.contains(.button(1, false)))
        a.pattern.requestMotion()
        try await b.waitUntil(seconds: 8) { b.captures > 0 }
        try await b.waitUntil(seconds: 24) { b.pauseChanges == [true] }
        XCTAssertEqual(a.captures, baseline)
        XCTAssertEqual(a.unlinked, sessions.0)
        let parked = b.captures
        try mark("idle")
        try await a.waitUntil(seconds: 8) { a.incoming.last == .text("first") }
        XCTAssertEqual(a.pauseChanges, [true, false])
        XCTAssertGreaterThan(a.captures, baseline)
        try mark("returned")
        try await b.waitUntil(seconds: 8) { b.unlinked > sessions.1 }
        XCTAssertEqual(a.unlinked, sessions.0)
        XCTAssertEqual(b.captures, parked)
        XCTAssertEqual(a.pauseChanges, [true, false, true, false])
        XCTAssertTrue(b.incoming.isEmpty)
        try mark("closed")
        try await a.waitUntil { a.incoming.last == .key(0x12a, true) }
        try mark("finish")
        try await a.waitUntil { a.unlinked > sessions.0 }
        XCTAssertEqual(Array(a.incoming.dropFirst(4)), [
            .click(12, 14, 1, true), .click(12, 14, 1, false), .text("first"), .text("last"),
            .key(0x12a, true), .key(0x12a, false)
        ])
        for host in [a, b] {
            XCTAssertEqual(host.approvals, 1)
            XCTAssertNil(host.pending)
            XCTAssertEqual(host.receiver.pairings?.peers.count, 1)
            XCTAssertTrue(host.conflicts.isEmpty)
        }
        try mark("done")
    }

    @MainActor
    func testTwoDesktopsKeepTheirOwnBindingsAndStopInactiveCapturePastWatchdog() async throws {
        let a = try Host(), b = try Host()
        try await a.listen()
        defer { a.receiver.stop() }
        try await b.listen(input: false)
        defer { b.receiver.stop() }
        let key = Host.Key()
        try await a.pair(key)
        try await b.pair(key)
        a.pending = nil
        b.pending = nil
        let closed = [a.unlinked, b.unlinked]
        let approvals = [a.approvals, b.approvals]
        var frames = [0, 0]
        func connect(_ host: Host, _ index: Int) throws -> PCConnection {
            let link = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(host.port?.rawValue),
                pin: host.identity.fingerprint, identity: key, mode: index == 0 ? .desktop : .view, pair: false,
                validateBinding: { true }) { event in
                switch event {
                case .features(let features):
                    XCTAssertTrue(features.canPauseDisplay)
                    XCTAssertEqual(features.splitInput, index == 0)
                case .frame: frames[index] += 1
                case .reconnecting, .restored, .check, .paired, .temporaryPair, .closed:
                    XCTFail("A tab switch changed the original session")
                default: break
                }
            }
            link.start()
            return link
        }
        let first = try connect(a, 0)
        defer { first.stop() }
        try await a.waitUntil { frames[0] > 0 }
        first.input(.key(0x19d, true))
        try await a.waitUntil { a.incoming == [.key(0x19d, true)] }
        first.enterBackground()
        first.input(.text("blocked"))
        try await a.waitUntil { a.pauseChanges == [true] && a.incoming.count == 2 }
        let saved = (a.captures, frames[0])
        a.pattern.requestMotion()
        let second = try connect(b, 1)
        defer { second.stop() }
        try await b.waitUntil { frames[1] > 0 }
        second.input(.button(1, true))
        // Beyond the real primary watchdog and at least one independent input ping.
        try await Task.sleep(for: .seconds(16))
        XCTAssertEqual(a.captures, saved.0)
        XCTAssertEqual(frames[0], saved.1)
        XCTAssertEqual(a.incoming, [.key(0x19d, true), .key(0x19d, false)])
        XCTAssertTrue(b.incoming.isEmpty)
        second.enterBackground()
        first.enterForeground()
        try await b.waitUntil { b.pauseChanges == [true] }
        try await a.waitUntil { frames[0] > saved.1 && a.pauseChanges == [true, false] }
        let other = (b.captures, frames[1])
        first.input(.text("only A"))
        try await a.waitUntil { a.incoming.last == .text("only A") }
        for _ in 0..<5 {
            first.enterBackground()
            first.enterForeground()
        }
        try await a.waitUntil { a.pauseChanges.count >= 4 && a.pauseChanges.last == false && frames[0] > saved.1 + 1 }
        XCTAssertEqual(b.captures, other.0)
        XCTAssertEqual(frames[1], other.1)
        first.enterBackground()
        second.enterForeground()
        try await b.waitUntil { frames[1] > other.1 }
        XCTAssertEqual([a.unlinked, b.unlinked], closed)
        XCTAssertEqual([a.approvals, b.approvals], approvals)
        XCTAssertNil(a.pending)
        XCTAssertNil(b.pending)
        XCTAssertTrue(b.incoming.isEmpty)
    }

    @MainActor
    func testLegacyHostTimeoutWhileAwayRestoresOnceAndDoesNotReplayOldActions() async throws {
        let server = try Host()
        try await server.listen(pause: false)
        defer { server.receiver.stop() }
        let viewer = Host.Key()
        try await server.pair(viewer)
        let before = server.unlinked
        server.pending = nil
        var count = 0, retries = 0, validations = 0, reports = [PCRecoveryReport]()
        let link = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(server.port?.rawValue),
            pin: server.identity.fingerprint, identity: viewer, mode: .desktop, pair: false,
            validateBinding: { validations += 1; return true }) { event in
            switch event {
            case .frame: count += 1
            case .reconnecting: retries += 1
            case .restored(let report): reports.append(report)
            case .check, .paired, .temporaryPair, .closed: XCTFail("Should recover a trusted desktop without pairing")
            default: break
            }
        }
        link.start()
        defer { link.stop() }
        try await server.waitUntil { count > 0 }
        link.input(.button(1, true))
        try await server.waitUntil { !server.incoming.isEmpty }
        link.enterBackground()
        let previous = count
        server.pattern.requestMotion()
        // Exercise the real 15 second display watchdog, without closing the
        // viewer, replacing the server or manipulating any private socket.
        try await server.waitUntil(seconds: 20) { server.unlinked > before }
        try await Task.sleep(nanoseconds: 1_150_000_000)
        XCTAssertEqual(server.incoming, [.button(1, true), .button(1, false)])
        XCTAssertEqual(count, previous)
        XCTAssertEqual(validations, 0)
        XCTAssertEqual(retries, 0)
        link.enterForeground()
        try await server.waitUntil(seconds: 5) { reports.count == 1 }
        XCTAssertEqual(reports.first?.interruptions, 1)
        XCTAssertEqual(retries, 1)
        XCTAssertEqual(validations, 2)
        XCTAssertGreaterThan(count, previous)
        XCTAssertNil(server.pending)
        link.input(.text("stale"))
        link.resumeInput()
        link.input(.text("fresh"))
        try await server.waitUntil { server.incoming.count >= 3 }
        XCTAssertEqual(server.incoming, [.button(1, true), .button(1, false), .text("fresh")])
    }

    @MainActor
    func testNoBackgroundReconnectOrAutomaticPairingWhenReceiverRevokesAccess() async throws {
        let server = try Host()
        try await server.listen()
        defer { server.receiver.stop() }
        let viewer = Host.Key()
        try await server.pair(viewer)
        server.pending = nil
        var frames = 0, retries = 0
        var closed: String?
        let link = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(server.port?.rawValue),
            pin: server.identity.fingerprint, identity: viewer, mode: .view, pair: false,
            validateBinding: { true }) { event in
            switch event {
            case .frame: frames += 1
            case .closed(let reason): closed = reason
            case .reconnecting: retries += 1
            case .paired, .temporaryPair, .check: XCTFail("Revocation requested a new grant")
            default: break
            }
        }
        defer { link.stop() }
        var interruptions: [PCInterruptionReason] = []
        link.onInterruption = { interruptions.append($0) }
        link.start()
        try await server.waitUntil { frames > 0 }
        link.enterBackground()
        try server.receiver.forget(viewer.publicKey.rawRepresentation.hex)
        try await Task.sleep(nanoseconds: 180_000_000)
        XCTAssertEqual(retries, 0)
        link.enterForeground()
        try await server.waitUntil { closed != nil }
        XCTAssertNil(server.pending)
        XCTAssertTrue(closed?.contains("配对") == true)
        XCTAssertEqual(interruptions, [.accessChanged])
        XCTAssertLessThanOrEqual(retries, 1)
    }
}
#endif
