#if os(macOS)
import AppKit
import Network
import CryptoKit
import XCTest
@testable import OfficeDisplayCore

final class MacReceiverTests: XCTestCase {
    @MainActor
    func testPeerWatchdogSharesOneWaitAcrossVideoWritesAndAcknowledgements() async throws {
        let watchdog = MacPeerWatchdog { XCTFail("A moving deadline must not expire") }
        defer { watchdog.cancel() }
        let first = ContinuousClock.now + .seconds(15)
        watchdog.arm(until: first)
        let original = try XCTUnwrap(watchdog.task)
        var replacements = 0
        for frame in 0..<600 {
            let sent = first + .microseconds(frame * 16_667)
            for end in [sent, sent + .milliseconds(10)] {
                watchdog.arm(until: end)
                if watchdog.task != original { replacements += 1 }
            }
        }
        XCTAssertEqual(replacements, 0)
        XCTAssertFalse(original.isCancelled)
        // The next outstanding frame may be due before the extended idle timeout.
        watchdog.arm(until: first + .seconds(1))
        XCTAssertEqual(watchdog.task, original)
        watchdog.arm(until: first - .seconds(10))
        XCTAssertTrue(original.isCancelled)
        XCTAssertNotEqual(watchdog.task, original)
    }

    @MainActor
    func testPeerWatchdogRechecksExpiryAndCannotCloseTheNextSession() async throws {
        let expired = expectation(description: "Latest session expires once")
        expired.assertForOverFulfill = true
        var fires = [ContinuousClock.Instant]()
        let watchdog = MacPeerWatchdog {
            fires.append(.now)
            expired.fulfill()
        }
        watchdog.arm(until: .now)
        let stale = try XCTUnwrap(watchdog.task)
        watchdog.cancel()
        XCTAssertNil(watchdog.task)
        watchdog.arm(until: .now)
        let latest = ContinuousClock.now + .milliseconds(40)
        watchdog.arm(until: latest)
        await stale.value
        await fulfillment(of: [expired], timeout: 2)
        XCTAssertEqual(fires.count, 1)
        XCTAssertGreaterThanOrEqual(try XCTUnwrap(fires.first), latest)
        XCTAssertNil(watchdog.task)
    }

    @MainActor
    func testSplitALPNRequiresAPinnedOptInAndNeverStartsAHostSession() async throws {
        let identity = try MacHostIdentity()
        let ready = expectation(description: "Local TLS listener ready")
        var port: UInt16?
        let host = try MacReceiver(identity: identity, loopback: true, capture: {
            XCTFail("An unauthenticated TLS hello cannot start capture")
            throw CancellationError()
        }, input: { if $0 != nil { XCTFail("Unexpected input") } }, event: { event in
            switch event {
            case .listening(let value): port = value; ready.fulfill()
            case .failed, .sharing, .controlling, .review: XCTFail("Unexpected authorization or listener failure")
            default: break
            }
        })
        host.start()
        defer { host.stop() }
        await fulfillment(of: [ready], timeout: 4)
        let endpoint = try XCTUnwrap(NWEndpoint.Port(rawValue: XCTUnwrap(port)))
        let queue = DispatchQueue(label: "test.macos.protocol")
        let pin = identity.fingerprint
        for (pair, offer, known, dictionary) in [(false, false, true, true), (true, true, false, true),
                                                (true, true, true, true), (false, true, true, false),
                                                (false, true, true, true)] {
            let link = PCTransport.client(host: "127.0.0.1", port: endpoint, pin: known ? pin : nil,
                                          pair: pair, split: offer, offerDictionary: dictionary, queue: queue) {
                XCTAssertEqual($0.fingerprint, pin)
            }
            defer { link.cancel() }
            let stream = PCStream(link)
            link.start(queue: queue)
            let hello = try await stream.json(timeout: 3)
            _ = try OfficeWire.validatedHello(hello, fingerprint: pin)
            XCTAssertEqual(PCTransport.isSplit(link), offer && known && !pair && !dictionary)
            XCTAssertEqual(PCTransport.usesDictionary(link), offer && known && !pair && dictionary)
            #if HANDY_REGION_LAB
            XCTAssertEqual(PCTransport.usesRegions(link), offer && known && !pair && dictionary)
            #else
            XCTAssertFalse(PCTransport.usesRegions(link))
            #endif
        }
    }

    @MainActor
    private func checkLoopback(_ check: String, folder: URL, id: UUID, host: MacReceiver?) {
        Task { @MainActor [weak host] in
            let file = folder.appendingPathComponent("synthetic-check")
            for _ in 0..<200 {
                if (try? String(contentsOf: file, encoding: .utf8)) == check {
                    host?.decide(id, allow: true)
                    return
                }
                try? await Task.sleep(nanoseconds: 20_000_000)
            }
            XCTFail("No matching loopback challenge")
        }
    }

    /// Publish to external peers as before. Native peers in this test use
    /// the listener's actual port directly, without trusting a marker file.
    @MainActor
    private final class LocalListener {
        let folder: URL
        let listening = XCTestExpectation(description: "Loopback listener ready")
        private var port: UInt16?
        init(_ folder: URL) { self.folder = folder }

        func publish(_ port: UInt16) {
            self.port = port
            do { try String(port).write(to: folder.appendingPathComponent("port"), atomically: true, encoding: .utf8) }
            catch { XCTFail("Cannot signal loopback port") }
            listening.fulfill()
        }

        func peer(_ test: XCTestCase) async throws -> AppleLoopbackPeer {
            await test.fulfillment(of: [listening], timeout: 5)
            return AppleLoopbackPeer(test: test, folder: folder, port: try XCTUnwrap(port))
        }
    }

    @MainActor
    func testVideoHost() async throws {
        guard let path = ProcessInfo.processInfo.environment["HANDY_VIDEO_HOST_DIR"] else {
            throw XCTSkip("Run scripts/test_apple_loopback.py via pytest")
        }
        let folder = URL(fileURLWithPath: path)
        let listener = LocalListener(folder)
        let finished = expectation(description: "Video viewer disconnected")
        let preview = ProcessInfo.processInfo.environment["HANDY_TEST_LARGE_PREVIEW"] == "1"
        let base = preview ? try MacTestPicture.texture(4095, 2159) : nil
        let edit = preview ? try MacTestPicture.texture(4095, 2159, edited: true) : nil
        var step = 0, sharing = false, earlyCursor = false
        weak var host: MacReceiver?
        let server = try MacReceiver(identity: MacHostIdentity(), loopback: true, readCursor: {
            guard preview else { return nil }
            // The user has moved and edited the desktop. Only the position
            // should be sent before the next full capture is affordable.
            return HostCursor(width: 4095, height: 2159, position: CGPoint(x: 350, y: 350))
        }, capture: {
            defer { step += 1 }
            if let base, let edit {
                if step == 0 { return base }
                return HostPicture(image: edit.image, cursor: CGPoint(x: 350, y: 350))
            }
            return try MacTestPicture.motion(min(5, step))
        }, input: { XCTAssertNil($0) }, event: { event in
            switch event {
            case .listening(let port): listener.publish(port)
            case .review(let id, _, let check): self.checkLoopback(check, folder: folder, id: id, host: host)
            case .sharing: sharing = true
            case .metrics(let metrics) where preview && metrics.earlyCursorFrames > 0:
                if !earlyCursor {
                    XCTAssertEqual(step, 1)
                    XCTAssertEqual(metrics.earlyCursorFrames, 1)
                    earlyCursor = true
                }
            case .metrics(let metrics) where metrics.videoFallback:
                XCTAssertTrue([2, 5].contains(metrics.videoFrames))
                XCTAssertNotNil(metrics.firstAckMS)
            case .disconnected where sharing: finished.fulfill()
            case .failed, .controlling, .fileSessions: XCTFail("Unexpected video host event")
            default: break
            }
        })
        host = server
        server.start()
        defer { server.stop() }
        if ProcessInfo.processInfo.environment["HANDY_LOCAL_VIEWER"] == "1" {
            let viewer = try await listener.peer(self)
            if preview { try await viewer.preview() }
            else { try await viewer.video() }
        }
        await fulfillment(of: [finished], timeout: 105)
        if preview {
            XCTAssertTrue(earlyCursor)
            XCTAssertGreaterThanOrEqual(step, 2)
        } else { XCTAssertGreaterThan(step, 6) }
    }

    @MainActor
    func testEditHost() async throws {
        guard let path = ProcessInfo.processInfo.environment["HANDY_EDIT_HOST_DIR"] else {
            throw XCTSkip("Run the synthetic edit peer from scripts/test_apple_loopback.py")
        }
        let folder = URL(fileURLWithPath: path)
        let base = try MacTestPicture.texture(1920, 1080)
        let edit = try MacTestPicture.texture(1920, 1080, edited: true)
        let listener = LocalListener(folder)
        let done = expectation(description: "Editing viewer disconnected")
        var point = base.cursor, inputs = [PCInput](), active = false
        var captures = 0, metrics: MacHostMetrics?
        weak var host: MacReceiver?
        let server = try MacReceiver(identity: MacHostIdentity(), loopback: true, allowInput: true, readCursor: {
            HostCursor(width: 1920, height: 1080, position: point)
        }, capture: {
            captures += 1
            return HostPicture(image: inputs.count == 3 ? edit.image : base.image, cursor: point)
        }, input: { input in
            guard let input else { return }
            inputs.append(input)
            if case .click(let x, let y, _, _) = input { point = CGPoint(x: x, y: y) }
        }, event: { event in
            switch event {
            case .listening(let port): listener.publish(port)
            case .review(let id, _, let code): self.checkLoopback(code, folder: folder, id: id, host: host)
            case .sharing: active = true
            case .metrics(let value): metrics = value
            case .disconnected where active: done.fulfill()
            case .failed, .controlling, .fileSessions: XCTFail("Unexpected editing host event")
            default: break
            }
        })
        host = server
        server.start()
        defer { server.stop() }
        if ProcessInfo.processInfo.environment["HANDY_LOCAL_VIEWER"] == "1" {
            try await listener.peer(self).earlyEdit()
        }
        await fulfillment(of: [done], timeout: 105)
        XCTAssertEqual(inputs, [.click(350, 350, 1, true), .click(350, 350, 1, false), .text("更新🙂")])
        let sent = try XCTUnwrap(metrics)
        XCTAssertEqual(captures, 2)
        XCTAssertEqual([sent.fullFrames, sent.earlyCursorFrames, sent.earlyEditFrames, sent.tileFrames], [1, 1, 1, 1])
        let click = try XCTUnwrap(sent.feedback[.left])
        let typing = try XCTUnwrap(sent.feedback[.typing])
        XCTAssertGreaterThanOrEqual(click, typing)
        XCTAssertGreaterThan(typing, 0)
        XCTAssertNil(sent.feedback[.right])
        XCTAssertEqual(sent.feedback.count, 2)
        print("Synthetic edit host input to pixel ACK (ms)", Int(click), Int(typing))
        XCTAssertEqual(sent.mediaBytes, sent.lastJPEGBytes + 24 + sent.earlyEditBytes)
        XCTAssertEqual(sent.peakPendingFrames, 1)
    }

    @MainActor
    func testChangedCertificateStopsBeforeApprovalAndKeepsOnlyLocalComparison() async throws {
        let identity = try MacHostIdentity()
        var previous = Array(identity.fingerprint.utf8)
        previous[32] = previous[32] == 48 ? 49 : 48
        let expected = String(decoding: previous, as: UTF8.self)
        let listening = expectation(description: "Local listener")
        var port: UInt16?
        let host = try MacReceiver(identity: identity, loopback: true, capture: {
            XCTFail("Certificate mismatch started capture")
            throw CancellationError()
        }, input: { if $0 != nil { XCTFail("Unexpected input") } }, event: {
            switch $0 {
            case .listening(let p): port = p; listening.fulfill()
            case .failed, .review, .authorized, .sharing, .controlling: XCTFail("Unexpected session")
            default: break
            }
        })
        host.start()
        defer { host.stop() }
        await fulfillment(of: [listening], timeout: 4)
        let end = expectation(description: "Fail closed")
        var change: PCFingerprintChange?
        var count = 0
        let client = PCConnection(host: "127.0.0.1", port: try XCTUnwrap(port), pin: expected,
                                  identity: Curve25519.Signing.PrivateKey(), mode: .desktop, pair: false,
                                  validateBinding: { XCTFail("Unexpected recovery"); return false },
                                  certificateChanged: { change = $0; count += 1 }) { event in
            guard case .closed(let reason) = event else { return XCTFail("Unexpected authorization or retry") }
            XCTAssertFalse(reason.contains(expected))
            XCTAssertFalse(reason.contains(identity.fingerprint))
            end.fulfill()
        }
        client.start()
        defer { client.stop() }
        await fulfillment(of: [end], timeout: 5)
        let value = try XCTUnwrap(change)
        XCTAssertEqual(count, 1)
        XCTAssertTrue(value.saved == expected)
        XCTAssertTrue(value.received == identity.fingerprint && host.certificateFingerprint == value.received)
        XCTAssertFalse(String(reflecting: value).contains(value.received))
        XCTAssertFalse(String(describing: value).contains(value.saved))
        XCTAssertNil(PCFingerprintChange(saved: expected, received: expected))
        XCTAssertNil(PCFingerprintChange(saved: String(expected.dropFirst()), received: identity.fingerprint))
        let browser = PCFiles(host: "127.0.0.1", pin: expected, identity: Curve25519.Signing.PrivateKey(),
                              port: try XCTUnwrap(port), reportCertificateChanges: true)
        do {
            _ = try await browser.browse(nil)
            XCTFail("Files opened without the saved identity")
        } catch let evidence as PCFingerprintChange {
            XCTAssertTrue(evidence.saved == expected && evidence.received == identity.fingerprint)
        }

    }

    func testCertificateRoundTrip() throws {
        let identity = try MacHostIdentity()
        let stored = try JSONEncoder().encode(identity)
        let loaded = try JSONDecoder().decode(MacHostIdentity.self, from: stored)
        XCTAssertEqual(loaded.fingerprint, identity.fingerprint)
        _ = try loaded.identity()
        let old = try JSONDecoder().decode([String: Data].self, from: stored)
        XCTAssertEqual(Set(old.keys), ["key", "certificate"])
        let rewritten = try JSONEncoder().encode(loaded)
        let roundTrip = try JSONDecoder().decode([String: Data].self, from: rewritten)
        XCTAssertTrue(roundTrip == old, "The stored host identity must not rotate during migration")
        var damaged = old
        for key in ["key", "certificate"] {
            damaged[key] = Data([0, 1, 2])
            let blob = try JSONEncoder().encode(damaged)
            XCTAssertThrowsError(try JSONDecoder().decode(MacHostIdentity.self, from: blob))
            damaged = old
        }
        let otherData = try JSONEncoder().encode(MacHostIdentity())
        damaged["key"] = try JSONDecoder().decode([String: Data].self, from: otherData)["key"]
        let mismatched = try JSONEncoder().encode(damaged)
        XCTAssertThrowsError(try JSONDecoder().decode(MacHostIdentity.self, from: mismatched))
    }

    @MainActor
    func testControllerHost() async throws {
        guard let path = ProcessInfo.processInfo.environment["HANDY_CONTROLLER_HOST_DIR"] else {
            throw XCTSkip("Run scripts/test_apple_loopback.py via pytest")
        }
        let folder = URL(fileURLWithPath: path)
        let listener = LocalListener(folder)
        let dual = ProcessInfo.processInfo.environment["HANDY_COMPANION_DISPLAY"] == "1"
        let pattern = SyntheticDesktop(compact: true)
        var invited = false
        var resizing = false
        let finished = expectation(description: "Both no-display clients disconnected")
        var seen = [PCInput](), sessions = 0, reviews = 0, active = false
        weak var host: MacReceiver?
        func mark(_ name: String, _ value: String = "") {
            do { try value.write(to: folder.appendingPathComponent(name), atomically: true, encoding: .utf8) }
            catch { XCTFail("Cannot signal synthetic controller") }
        }
        func released() {
            guard active else { return }
            active = false
            if sessions == 1 {
                XCTAssertEqual(seen, [.relative(12, -8), .scroll(120, 0), .key(65, true),
                                      .button(1, true), .text("控制😀"), .button(1, false), .key(65, false)])
            } else {
                XCTAssertEqual(seen, [.text("纯文字🙂\n")])
            }
            seen.removeAll()
            if dual, sessions == 1 {
                pattern.requestRotation()
                return
            }
            mark("released-\(sessions)")
            if !dual, sessions == 2 { finished.fulfill() }
        }
        let server = try MacReceiver(identity: MacHostIdentity(), loopback: true, allowDisplay: dual,
            allowInput: true, controllerSize: { (128, 64) }, capture: {
                if dual { return try pattern.capture() }
                XCTFail("Controller requested a frame")
                throw CancellationError()
            }, input: { value in
                if let value {
                    XCTAssertTrue(active)
                    seen.append(value)
                    if dual { pattern.apply(value) }
                    if case .text = value { mark("delivered-\(sessions)") }
                } else if !dual { released() }
            }, event: { event in
                switch event {
                case .listening(let port): listener.publish(port)
                case .review(let id, _, let check), .companion(.review(let id, _, let check)):
                    reviews += 1
                    self.checkLoopback(check, folder: folder, id: id, host: host)
                case .controlling(let w, let h):
                    XCTAssertFalse(dual)
                    XCTAssertEqual([w, h], [128, 64])
                    XCTAssertFalse(active)
                    sessions += 1
                    active = true
                case .sharing: XCTAssertTrue(dual)
                case .metrics(let metrics):
                    XCTAssertTrue(dual)
                    if !invited, metrics.firstAckMS != nil {
                        invited = true
                        host?.inviteController()
                    }
                case .companion(.waiting): mark("invited")
                case .resizing(let pending):
                    XCTAssertTrue(dual && !active && sessions == 1)
                    XCTAssertNotEqual(resizing, pending)
                    resizing = pending
                    if !pending {
                        XCTAssertTrue(pattern.inputSize == (64, 128))
                        mark("released-1")
                    }
                case .companion(.connected):
                    XCTAssertTrue(dual && invited && !active)
                    sessions += 1
                    active = true
                case .companion(.approved): released()
                case .disconnected where invited:
                    XCTAssertFalse(active)
                    XCTAssertEqual(sessions, 2)
                    finished.fulfill()
                case .fileSessions, .failed: XCTFail("Unexpected host event")
                default: break
                }
            })
        host = server
        server.start()
        defer { server.stop() }
        let localDisplay = dual && ProcessInfo.processInfo.environment["HANDY_LOCAL_VIEWER"] == "1"
        let localController = ProcessInfo.processInfo.environment["HANDY_LOCAL_CONTROLLER"] == "1"
        if localDisplay {
            try await listener.peer(self).display(includingController: localController)
        } else if localController {
            try await listener.peer(self).controller()
        }
        await fulfillment(of: [finished], timeout: dual ? 195 : 100)
        XCTAssertEqual(reviews, dual ? 2 : 1)
        XCTAssertEqual(sessions, 2)
    }

    @MainActor
    func testWindowsSplitClient() async throws {
        guard let path = ProcessInfo.processInfo.environment["HANDY_RC_HOST_DIR"] else {
            throw XCTSkip("Use scripts/check-apple-windows.py --rc")
        }
        let folder = URL(fileURLWithPath: path)
        let shared = folder.appendingPathComponent("shared")
        try FileManager.default.createDirectory(at: shared.appendingPathComponent("资料"), withIntermediateDirectories: true)
        func signal(_ marker: String, _ value: String = "") {
            do { try value.write(to: folder.appendingPathComponent(marker), atomically: true, encoding: .utf8) }
            catch { XCTFail("Cannot signal the synthetic peer") }
        }
        // A single changed 64 x 64 tile in a compact 128 x 64 test image
        // legitimately triggers a whole JPEG. Use a larger canvas to verify deltas.
        var sample = 0
        var host: MacReceiver?
        var active = false, sessions = 0, reviews = 0, releases = 0, reads = 0
        var acknowledgments = Set<Int>()
        var inputs = [PCInput]()
        var copied = [PCClipboardValue]()
        let hints = ProcessInfo.processInfo.environment["HANDY_PC_HINTS_FIXTURE"] == "1"
        var seen = [PCDeviceKind]()
        let done = expectation(description: "Reconnected with an independent viewer")
        let rc16 = ProcessInfo.processInfo.environment["HANDY_PC_RC16_FIXTURE"] == "1"
        var revision = 0, copyKeys = MacKeyState()
        var desktopButtons = MacPointerButtons(), counts = [Int](), numbers = [Int64]()
        let selection = MacClipboardCopy { (revision, 17) }
        let board = MacClipboardAccess(read: {
            reads += 1
            return revision == 0 ? "SYNTHETIC" : "Mac 新选区🙂"
        }, write: { copied.append($0) }, copy: rc16 ? selection : nil)
        let server = try MacReceiver(identity: MacHostIdentity(), loopback: true, sharedFolder: shared,
                                     fileWrite: true, allowInput: true, clipboard: board,
                                     deviceKind: hints ? .air : nil, recognized: { _, kind, secondary in
            XCTAssertFalse(secondary)
            seen.append(kind)
        }, capture: {
            sample = min(2, sample + 1)
            let image = try MacTestPicture.sample(sample, cursor: CGPoint(x: 17, y: 6))
            let changed = sessions == 1 && FileManager.default.fileExists(atPath: folder.appendingPathComponent("remap").path)
            let bounds = changed ? CGRect(x: 0, y: 0, width: 129.5, height: 65.5)
                                 : CGRect(x: 0, y: 0, width: 259, height: 131)
            let mapping = try XCTUnwrap(MacCaptureGeometry(displayID: 1, bounds: bounds,
                                                          pixelWidth: 259, pixelHeight: 131, limit: .native))
            return HostPicture(image: image.image, cursor: image.cursor, captureGeometry: mapping)
        }, input: { event in
            guard active else { return }
            guard let event else { releases += 1; return }
            XCTAssertEqual(sessions, 1)
            inputs.append(event)
            // Exercise Quartz and AppKit without system posting. Use a synthetic
            // window and clock so scheduler jitter cannot cause a false failure.
            if case .click(let x, let y, let button, let down) = event, let host {
                let context = MacPointerButtons.Context(time: Double(counts.count) * 0.05, interval: 0.5,
                                                        window: 42, epoch: host.pointerEpoch)
                let point = CGPoint(x: x, y: y)
                guard let edge = desktopButtons.change(button, down, at: point, context: down ? context : nil),
                      let appKit = NSEvent(cgEvent: edge) else { return XCTFail("Missing button event") }
                counts.append(appKit.clickCount)
                numbers.append(edge.getIntegerValueField(.mouseEventNumber))
            }
            if rc16, case .key(let code, let down) = event,
               let key = copyKeys.apply(code: code, down: down) {
                selection.willPost(key)
                if down && key.modifiers == [55] {
                    if key.key == 9 { XCTAssertEqual(copied.last?.text, "Windows 新选区🙂") }
                    if key.key == 8 { revision += 1 }
                }
            }
            if case .text = event { signal("input") }
            if event == .key(65, true) { signal("held") }
        }, event: { event in
            switch event {
            case .listening(let port): signal("port", String(port))
            case .review(let id, _, let code):
                reviews += 1
                self.checkLoopback(code, folder: folder, id: id, host: host)
            case .sharing:
                active = true
                sample = 0
                sessions += 1
            case .resizing(let paused):
                XCTAssertEqual(sessions, 1)
                signal(paused ? "source-paused" : "source-confirmed")
            case .metrics(let value) where value.firstAckMS != nil:
                if acknowledgments.insert(sessions).inserted { signal("ack-\(sessions)") }
            case .disconnected where active:
                active = false
                XCTAssertEqual(sessions, releases)
                signal("released-\(sessions)")
                if sessions == 2 { done.fulfill() }
            case .failed, .controlling: XCTFail("Unexpected session or listener failure")
            default: break
            }
        })
        host = server
        server.start()
        defer { server.stop() }
        await fulfillment(of: [done], timeout: 45)
        XCTAssertEqual(sessions, 2)
        XCTAssertEqual(reviews, 1)
        XCTAssertEqual(acknowledgments, [1, 2])
        XCTAssertEqual(seen, hints ? [.tower, .tower] : [])
        let rc9 = ProcessInfo.processInfo.environment["HANDY_PC_RC9_FIXTURE"] == "1"
        let pair: [PCInput] = [.click(37, 12, 1, true), .click(37, 12, 1, false)]
        var expectedKeys = (rc16 ? pair + pair + pair : pair) + [.text("更新🙂")]
        XCTAssertEqual(counts, rc16 ? [1, 1, 2, 2, 3, 3] : [1, 1])
        XCTAssertTrue(desktopButtons.pressed.isEmpty)
        XCTAssertEqual(Set(numbers).count, rc16 ? 3 : 1)
        XCTAssertTrue(zip(numbers, numbers.dropFirst()).enumerated().allSatisfy { index, pair in
            (pair.0 == pair.1) == index.isMultiple(of: 2)
        })
        if rc16 {
            for keys in [[91, 86], [91, 67], [17, 37], [17, 39], [91, 32]] {
                expectedKeys += PCKeys.chord(keys)
            }
        }
        expectedKeys += [
            .key(0x11d, true), .key(0x19d, true), .key(0x11d, false), .key(0x19d, false),
            .key(0x12a, true), .key(0x136, true), .key(0x136, false), .key(0x12a, false)
        ]
        if rc9 {
            expectedKeys += [.key(0x138, true), .key(0x1b8, true), .key(0x138, false), .key(0x1b8, false)]
        }
        expectedKeys += [.key(91, true), .key(91, false), .key(92, true), .key(92, false)]
        if rc9 {
            expectedKeys += [.key(92, true), .key(0x101, true), .key(0x101, false), .key(92, false),
                             .key(91, true), .key(91, false)]
        }
        expectedKeys += [.key(0x1db, true), .key(0x1db, false), .key(0x1dc, true), .key(0x1dc, false),
                         .key(65, true), .key(65, false)]
        XCTAssertEqual(inputs, expectedKeys)
        // Exercise the same translation and release state as Quartz, with no system input.
        var keyboard = MacKeyState()
        let positions = inputs.compactMap { event -> UInt16? in
            guard case .key(let code, let down) = event else { return nil }
            return keyboard.apply(code: code, down: down)?.key
        }
        var expectedPositions: [UInt16] = rc16 ? [
            55, 9, 9, 55, 55, 8, 8, 55, 59, 123, 123, 59, 59, 124, 124, 59, 55, 49, 49, 55
        ] : []
        expectedPositions += [59, 62, 59, 62, 56, 60, 60, 56]
        if rc9 { expectedPositions += [58, 61, 58, 61] }
        expectedPositions += [55, 55, 54, 54]
        if rc9 { expectedPositions += [54, 53, 53, 54, 55, 55] }
        XCTAssertEqual(positions, expectedPositions + [55, 55, 54, 54, 0, 0])
        XCTAssertTrue(keyboard.release().isEmpty)
        XCTAssertTrue(keyboard.modifiers.isEmpty)
        XCTAssertEqual(reads, rc16 ? 2 : 1)
        var expected = [try PCClipboardValue(text: "本机回环🙂")]
        if ProcessInfo.processInfo.environment["HANDY_PC_STYLED_FIXTURE"] == "1" {
            expected.append(try PCClipboardValue(text: "A中🙂<&>\n混排Z", runs: [
                .init(start: 1, length: 3, style: 1), .init(start: 4, length: 3, style: 6),
                .init(start: 8, length: 2, style: 7)
            ]))
        }
        if rc16 { expected.append(try PCClipboardValue(text: "Windows 新选区🙂")) }
        XCTAssertEqual(copied, expected)
    }

    @MainActor
    func testWindowsClient() async throws {
        guard let directory = ProcessInfo.processInfo.environment["HANDY_REVERSE_TEST_DIR"] else {
            throw XCTSkip("Run scripts/test_apple_loopback.py via pytest")
        }
        let folder = URL(fileURLWithPath: directory)
        var receiver: MacReceiver?
        var reviews = 0, reads = 0
        var clicked = false, released = false
        var last: HostPicture?
        var samples = 0, cursor: CGPoint?
        var document = false, edited = false, shifted = false
        var metrics: MacHostMetrics?
        let stopped = expectation(description: "unresponsive viewer released after idle")
        let pattern = SyntheticDesktop(compact: true)
        let shared = folder.appendingPathComponent("shared")
        try FileManager.default.createDirectory(at: shared, withIntermediateDirectories: false)
        let server = try MacReceiver(identity: MacHostIdentity(), loopback: true, sharedFolder: shared,
                                     allowInput: true, capture: {
            if document {
                return try MacTestPicture.document(513, 513, cursor: cursor, edited: edited, shifted: shifted)
            }
            if released {
                samples += 1
                return try MacTestPicture.sample(samples, cursor: cursor)
            }
            reads += 1
            if reads == 5, let last {
                return HostPicture(image: last.image, cursor: CGPoint(x: 82, y: 23))
            }
            let frame = try pattern.capture()
            last = frame
            return frame
        }, input: { input in
            pattern.apply(input)
            switch input {
            case .click(37, 12, 1, true): clicked = true
            case nil where clicked && !released:
                released = true
                do { try Data().write(to: folder.appendingPathComponent("released")) }
                catch { XCTFail("Cannot signal display release") }
            case .move(258, 130) where released: cursor = CGPoint(x: 258, y: 130)
            case .move(10, 10) where released: document = true
            case .text("obsolete"): XCTFail("Old input reached the replacement canvas")
            case .key(65, true) where document: edited = true
            case .scrollAt(x: 120, y: 85, vertical: 120, horizontal: 0) where edited: shifted = true
            case .scroll(-120, 0) where shifted: shifted = false
            case nil where cursor != nil: stopped.fulfill()
            default: break
            }
        }, event: { event in
            switch event {
            case .listening(let port):
                do { try String(port).write(to: folder.appendingPathComponent("port"), atomically: true, encoding: .utf8) }
                catch { XCTFail("Cannot publish test port") }
            case .review(let id, _, let check):
                XCTAssertEqual(reads, 0)
                reviews += 1
                let approve = reviews == 2
                Task { @MainActor in
                    for _ in 0..<100 {
                        let path = folder.appendingPathComponent("check-\(approve ? 2 : 1)")
                        if (try? String(contentsOf: path, encoding: .utf8)) == check {
                            receiver?.decide(id, allow: approve)
                            return
                        }
                        try? await Task.sleep(nanoseconds: 20_000_000)
                    }
                    XCTFail("Mismatched check")
                }
            case .failed: XCTFail("Listener failed")
            case .metrics(let value) where released: metrics = value
            default: break
            }
        })
        receiver = server
        server.start()
        defer { server.stop(); receiver = nil }
        await fulfillment(of: [stopped], timeout: 60)
        XCTAssertEqual(reviews, 2)
        XCTAssertGreaterThanOrEqual(reads, 5)
        XCTAssertTrue(released)
        let stats = try XCTUnwrap(metrics)
        XCTAssertTrue(edited)
        XCTAssertEqual(stats.fullFrames, 2)
        XCTAssertEqual(stats.tileFrames, 8)
        XCTAssertEqual(stats.scrollFrames, 2)
        XCTAssertGreaterThan(stats.scrollBytes, 72)
        XCTAssertLessThan(stats.scrollBytes, 2 * 3200)
        XCTAssertEqual(stats.repairFrames, 3)
        XCTAssertGreaterThan(stats.repairBytes, 0)
        XCTAssertLessThanOrEqual(stats.repairBytes, 3 * 3200)
        XCTAssertEqual(stats.cursorFrames, 1)
        XCTAssertEqual(stats.patches, 15 + 81 + 1 + 8 + 1)
        XCTAssertGreaterThan(stats.references, 64)
        XCTAssertGreaterThan(stats.skipped, 10)
        XCTAssertEqual(stats.bytesPerSecond, 0)
        XCTAssertEqual(stats.framesPerSecond, 0)
        XCTAssertNotNil(stats.firstAckMS)
    }
}
#endif
