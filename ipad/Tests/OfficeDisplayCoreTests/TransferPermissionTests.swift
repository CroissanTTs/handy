#if os(macOS)
import CryptoKit
import Network
import XCTest
@testable import OfficeDisplayCore

/// Only binds the loopback interface on a system-assigned port. No screen or system input paths.
@MainActor
final class TransferPermissionTests: XCTestCase {
    // No OS devices involved. The desktop, input and mic all use independent pinned TLS sockets.
    func testMicrophoneRequiresActivePairedControlAndDoesNotResume() async throws {
        let picture = try MacTestPicture.draw(128, 64)
        let source = MicTestInput(), sink = MicTestOutput()
        var inputs = [PCInput]()
        let (host, _, key, port, pin) = try await fixture(folder: nil, display: true, remember: true,
            capture: { picture }, input: { if let event = $0 { inputs.append(event) } })
        host.setMicrophone(MacMicDevice { sink })
        defer { host.stop() }
        var ended = false
        let desktop = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                   mode: .desktop, pair: false, validateBinding: { true }) {
            if case .closed = $0 { ended = true }
        }
        defer { desktop.stop() }
        XCTAssertFalse(desktop.startMicrophone(source))
        desktop.start()
        try await waitForHost { desktop.canUseMicrophone }
        XCTAssertEqual(source.authorizations, 0)
        XCTAssertEqual(sink.opens, 0)
        XCTAssertTrue(desktop.startMicrophone(source))
        XCTAssertFalse(desktop.startMicrophone(source))
        try await waitForHost { desktop.microphoneStatus == .live && sink.hasAudio }
        XCTAssertEqual(source.starts, 1)
        desktop.stopMicrophone()
        XCTAssertEqual(source.stops, 1)
        try await waitForHost { sink.ends == 1 }
        desktop.input(.relative(1, 2))
        try await waitForHost { inputs.contains(.relative(1, 2)) }
        XCTAssertTrue(desktop.startMicrophone(source))
        try await waitForHost { desktop.microphoneStatus == .live && sink.opens == 2 }
        desktop.enterBackground()
        XCTAssertEqual(desktop.microphoneStatus, .muted)
        try await waitForHost { sink.ends == 2 }
        XCTAssertFalse(desktop.startMicrophone(source))
        desktop.enterForeground()
        try await waitForHost { desktop.canUseMicrophone }
        XCTAssertEqual(source.starts, 2)
        XCTAssertEqual(desktop.microphoneStatus, .muted)
        XCTAssertTrue(desktop.startMicrophone(source))
        try await waitForHost { desktop.microphoneStatus == .live && sink.opens == 3 }
        host.setMicrophone(nil)
        try await waitForHost { sink.ends == 3 && source.stops == 3 }
        // A newly registered input was never offered to this desktop. It needs a fresh ready.
        host.setMicrophone(MacMicDevice { sink })
        XCTAssertTrue(desktop.startMicrophone(source))
        try await waitForHost { desktop.microphoneStatus != .starting }
        XCTAssertEqual(desktop.microphoneStatus, .interrupted)
        XCTAssertEqual(sink.opens, 3)
        XCTAssertEqual(source.starts, 3)
        desktop.input(.relative(3, 2))
        try await waitForHost { inputs.contains(.relative(3, 2)) }
        XCTAssertFalse(ended)
    }

    func testMicrophoneRequiresBoundInputFirstAckAndExclusiveCurrentParent() async throws {
        let picture = try MacTestPicture.draw(128, 64)
        let sink = MicTestOutput()
        var confirmed = false, moved = false, changes = [Bool]()
        let (host, _, key, port, pin) = try await fixture(
            folder: nil, display: true, remember: true, capture: { picture },
            input: { if $0 == .relative(3, 2) { moved = true } },
            observe: { if case .metrics(let metrics) = $0 { confirmed = metrics.firstAckMS != nil } })
        defer { host.stop() }
        host.setMicrophone(MacMicDevice { sink })
        host.onMicrophoneActivity = { changes.append($0) }
        func denied(_ session: String, _ identity: Curve25519.Signing.PrivateKey, split: Bool = true) async throws {
            let (link, _) = try await authenticated(.microphone, key: identity, port: port, pin: pin,
                                                    session: session, offer: split)
            defer { link.link.cancel() }
            _ = try await controllerReply(link, "error")
        }
        let (display, parent) = try await authenticated(.splitDesktop, key: key, port: port, pin: pin)
        defer { display.link.cancel() }
        try await display.send(PCMode.desktop.configuration(split: true))
        let offer = try await controllerReply(display, "ready")
        XCTAssertTrue((offer["capabilities"] as? [String])?.contains("mic-opus-v1") == true)
        try await denied(parent, key)
        let (input, _) = try await authenticated(.splitInput, key: key, port: port, pin: pin, session: parent)
        defer { input.link.cancel() }
        _ = try await controllerReply(input, "input_ready")
        _ = try await controllerReply(display, "state")
        let header = try OfficeWire.header(await display.read(5, timeout: 3))
        _ = try await display.read(header.payloadBytes, timeout: 3)
        try await denied(parent, key)
        try await display.message(["type": "ack", "sequence": 1])
        try await waitForHost { confirmed }
        try await denied(String(repeating: "z", count: 43), key)
        try await denied(parent, .init())
        try await denied(parent, key, split: false)
        XCTAssertEqual(sink.opens, 0)

        let (mic, _) = try await authenticated(.microphone, key: key, port: port, pin: pin,
                                               session: parent, offer: true)
        defer { mic.link.cancel() }
        _ = try await controllerReply(mic, "mic_ready")
        try await denied(parent, key)
        XCTAssertEqual(sink.opens, 1)
        let silence = try PCMicWire.frame(0, packet: Data([0xf8, 0xff, 0xfe]))
        try await mic.send(silence)
        let receipt = try await mic.read(9, timeout: 2)
        XCTAssertEqual(receipt, PCMicWire.ack(0))
        // A duplicate sequence ends the microphone only. No second write or stale receipt.
        try await mic.send(silence)
        try await waitForHost { changes == [true, false] && sink.ends == 1 }
        XCTAssertEqual(sink.packets, 1)
        XCTAssertFalse(sink.hasAudio)
        try await input.send(PCInput.relative(3, 2).packet(.desktop))
        try await waitForHost { moved }
    }

    func testMicrophoneSustainsAudioAlongsideInteractiveDesktop() async throws {
        let picture = try MacTestPicture.draw(128, 64)
        let source = MicTestInput(), sink = MicTestOutput()
        source.hardwareFrames = 1024
        var inputs = 0, changes = [Bool]()
        let (host, _, key, port, pin) = try await fixture(folder: nil, display: true, remember: true,
            capture: { picture }, input: { if $0 != nil { inputs += 1 } })
        host.setMicrophone(MacMicDevice { sink })
        host.onMicrophoneActivity = { changes.append($0) }
        defer { host.stop() }
        let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
            mode: .desktop, pair: false, validateBinding: { true }) { _ in }
        defer { client.stop() }
        client.start()
        try await waitForHost { client.canUseMicrophone }
        XCTAssertTrue(client.startMicrophone(source))
        for second in 1...5 {
            client.input(.relative(3, 3))
            try await waitForHost { sink.packets >= 50 * second || !client.microphoneStatus.active }
            XCTAssertEqual(client.microphoneStatus, .live)
        }
        XCTAssertEqual(inputs, 5)
        let expected = source.generated / PCMicWire.samples
        let received = sink.packets
        XCTAssertGreaterThanOrEqual(received, expected - 4)
        XCTAssertGreaterThanOrEqual(received, 250)
        print("Synthetic microphone, 1024-sample callbacks: \(received)/\(expected) packets delivered before mute")
        client.stopMicrophone()
        try await waitForHost { sink.ends == 1 && changes.last == false }
        XCTAssertEqual(changes, [true, false])
    }

    func testMicrophoneDoesNotBlockInteractivePixels() async throws {
        // Measure a decoded marker, not a ping. Same two pictures and TLS desktop in both arms.
        let pictures = try [0, 1].map { line in
            try MacTestPicture.draw(320, 240) { context in
                context.setFillColor(gray: 1, alpha: 1)
                context.fill(CGRect(x: 100, y: 50 + line * 40, width: 120, height: 8))
            }
        }
        var current = 0, visible: Int?, arrival: TimeInterval = 0
        let source = MicTestInput(), sink = MicTestOutput()
        let (host, _, key, port, pin) = try await fixture(folder: nil, display: true, remember: true,
            cadence: .smooth, capture: { pictures[current] }, input: { input in
                if case .scrollAt(140, 90, _, 0) = input { current = 1 - current }
            })
        defer { host.stop() }
        host.setMicrophone(MacMicDevice { sink })
        func now() -> TimeInterval { ProcessInfo.processInfo.systemUptime }
        let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
            mode: .desktop, pair: false, validateBinding: { true }) { event in
            if case .closed(let reason) = event { XCTFail(reason) }
            guard case .frame(let frame) = event else { return }
            let delivery = now()
            guard let rgba = try? MacTestPicture.rgba(frame.image),
                  frame.image.width == 320, frame.image.height == 240 else { return XCTFail("Invalid frame") }
            let first = rgba[(54 * 320 + 140) * 4] > 200
            let second = rgba[(94 * 320 + 140) * 4] > 200
            guard first != second else { return XCTFail("Invalid marker") }
            let mark = first ? 0 : 1
            if mark != visible { visible = mark; arrival = delivery }
        }
        defer { client.stop() }
        client.start()
        try await waitForHost { client.canUseMicrophone && visible == 0 }
        var results = [false: [Double](), true: [Double]()]
        for live in [false, true, true, false] {
            if live && !client.microphoneStatus.active {
                XCTAssertTrue(client.startMicrophone(source))
                try await waitForHost { sink.hasAudio }
            } else if !live && client.microphoneStatus.active {
                client.stopMicrophone()
                try await waitForHost { sink.ends == 1 }
            }
            let initialCount = sink.packets
            for i in 1...12 {
                let before = now()
                client.input(.scrollAt(x: 140, y: 90, vertical: i.isMultiple(of: 2) ? -40 : 40, horizontal: 0))
                try await waitForHost { visible == i % 2 }
                XCTAssertTrue(arrival >= before)
                results[live]?.append((arrival - before) * 1000)
                try await Task.sleep(for: .milliseconds(36))
            }
            XCTAssertEqual(client.microphoneStatus, live ? .live : .muted)
            if live { XCTAssertGreaterThan(sink.packets, initialCount) }
            else { XCTAssertEqual(sink.packets, initialCount) }
        }
        for live in [false,true] {
            let values = try XCTUnwrap(results[live]).sorted()
            XCTAssertEqual(values.count, 24)
            print(String(format: "Synthetic scroll mic=%d n=24 decoded_ms p50=%.2f p95=%.2f max=%.2f",
                         live ? 1 : 0, values[11], values[22], values[23]))
        }
    }

    func testMicrophoneDenialInterruptAndLockedHostAreFailClosed() async throws {
        let picture = try MacTestPicture.draw(128, 64)
        let source = MicTestInput(), sink = MicTestOutput()
        let (host, _, key, port, pin) = try await fixture(folder: nil, display: true, remember: true,
            capture: { picture }, input: { _ in })
        host.setMicrophone(MacMicDevice { sink })
        defer { host.stop() }
        var trusted = true
        let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
            mode: .desktop, pair: false, validateBinding: { trusted }) { _ in }
        defer { client.stop() }
        client.start()
        try await waitForHost { client.canUseMicrophone }
        source.permission = { throw PCMicPermission.denied }
        XCTAssertTrue(client.startMicrophone(source))
        try await waitForHost { client.microphoneStatus == .denied }
        XCTAssertEqual(sink.opens, 0)
        source.permission = { trusted = false }
        XCTAssertTrue(client.startMicrophone(source))
        try await waitForHost { client.microphoneStatus == .interrupted }
        XCTAssertEqual(sink.opens, 0)
        XCTAssertEqual(source.starts, 0)
        trusted = true
        source.permission = nil
        XCTAssertTrue(client.startMicrophone(source))
        try await waitForHost { sink.hasAudio }
        source.interrupt?()
        try await waitForHost { sink.ends == 1 }
        XCTAssertEqual(client.microphoneStatus, .interrupted)
        XCTAssertTrue(client.startMicrophone(source))
        try await waitForHost { client.microphoneStatus == .live }
        XCTAssertTrue(host.protectDesktop(capture: { picture }))
        try await waitForHost { sink.ends == 2 && source.stops == 2 }
        XCTAssertFalse(client.microphoneStatus.active)
    }

    func testMicrophoneNeverOffersTemporaryOrViewOnlyAccess() async throws {
        let picture = try MacTestPicture.draw(128, 64)
        for paired in [false,true] {
            let (host, _, key, port, pin) = try await fixture(folder: nil, display: true, remember: paired,
                capture: { picture }, input: { _ in })
            host.setMicrophone(MacMicDevice { XCTFail("Unexpected device open"); return MicTestOutput() })
            defer { host.stop() }
            var ready = false
            let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                mode: paired ? .view : .desktop, pair: false, validateBinding: { true }) {
                if case .features(let features) = $0 { XCTAssertFalse(features.microphone) }
                if case .frame = $0 { ready = true }
            }
            defer { client.stop() }
            client.start()
            try await waitForHost { ready }
            let source = MicTestInput()
            XCTAssertFalse(client.startMicrophone(source))
            XCTAssertEqual(source.authorizations, 0)
        }
    }

    func testFileOnlyRejectsDesktopAndRevokesConnections() async throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        let (receiver, client, key, port, pin) = try await fixture(folder: folder, display: false)
        defer { receiver.stop() }
        let page = try await client.list()
        XCTAssertTrue(page.entries.isEmpty)
        let denied = expectation(description: "No desktop access in file-only mode")
        let desktop = PCSession(identity: key, mode: .desktop, pair: false) { event in
            guard case .closed(let reason) = event else { return XCTFail("unexpected desktop event") }
            XCTAssertTrue(reason.contains("未授权"))
            denied.fulfill()
        }
        desktop.start(host: "127.0.0.1", pin: pin, port: port)
        await fulfillment(of: [denied], timeout: 4)
        withExtendedLifetime(desktop) {}
        let bytes = Data(repeating: 0x5a, count: 8192)
        let file = folder.appendingPathComponent("data.bin")
        try bytes.write(to: file)
        let name = try await client.download("data.bin", to: folder)
        XCTAssertEqual(name, "data (1).bin")
        XCTAssertEqual(try Data(contentsOf: folder.appendingPathComponent(name)), bytes)
        receiver.stop()
        do { _ = try await client.list(); XCTFail("Listener was not stopped") }
        catch { XCTAssertFalse(error is CancellationError) }
    }

    func testScreenOnlyRejectsFileChannel() async throws {
        let (receiver, client, _, _, _) = try await fixture(folder: nil, display: true)
        defer { receiver.stop() }
        do { _ = try await client.list(); XCTFail("Missing explicit folder permission") }
        catch TransferError.permission {}
        do { _ = try await client.browse(nil); XCTFail("Missing browser permission") }
        catch TransferError.permission {}
    }

    func testMacRejectsLegacyDiskRequestsWithoutChangingLocalScope() async throws {
        let fm = FileManager.default
        let folder = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try fm.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? fm.removeItem(at: folder) }
        let (receiver, client, key, port, pin) = try await fixture(folder: folder, display: false, fileWrite: false)
        defer { receiver.stop() }
        for writable in [true, false] {
            let old = try await channel(.fileBrowser, key: key, port: port, pin: pin)
            defer { old.link.cancel() }
            let initial = try await controllerReply(old, "files")
            XCTAssertEqual(initial["scope"] as? String, "transfer")
            XCTAssertEqual(initial["writable"] as? Bool, false)
            // The old operation exists only in this synthetic peer, never in the app.
            try await old.message(["type": "request_access", "writable": writable])
            let refused = try await controllerReply(old, "error")
            XCTAssertEqual(refused["code"] as? Int, -7)
            XCTAssertEqual(refused["message"] as? String, "invalid_request")
            let check = try await client.browse(nil)
            XCTAssertFalse(check.device)
            XCTAssertFalse(check.writable)
            XCTAssertTrue(check.page.entries.isEmpty)
        }
    }

    func testStaleTransferRootFromDeviceChooserCannotUseNarrowerGrant() async throws {
        let fm = FileManager.default
        let base = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let old = base.appendingPathComponent("old")
        let new = base.appendingPathComponent("new")
        for folder in [old, new] {
            try fm.createDirectory(at: folder.appendingPathComponent("nested"), withIntermediateDirectories: true)
        }
        defer { try? fm.removeItem(at: base) }
        try Data("private".utf8).write(to: new.appendingPathComponent("nested/read.bin"))
        let source = base.appendingPathComponent("upload.bin")
        try Data("test".utf8).write(to: source)
        // Only the two disposable directories are visible. Both grants call their first root "transfer".
        let share = try MacFileShare(folder: old, device: true, writable: true, volumes: { [] })
        let root = try XCTUnwrap(share.roots().first)
        let child = try root.child("nested")
        let (receiver, files, _, _, _) = try await fixture(folder: new, display: false, fileWrite: true)
        defer { receiver.stop() }
        do { _ = try await files.browse(child.ancestor(0)); XCTFail("Listed a substituted root") }
        catch TransferError.permission {}
        do { _ = try await files.download("read.bin", from: child, to: base); XCTFail("Downloaded a substituted file") }
        catch TransferError.permission {}
        do { _ = try await files.upload(source, in: child); XCTFail("Saved to a substituted directory") }
        catch TransferError.permission {}
        XCTAssertFalse(fm.fileExists(atPath: base.appendingPathComponent("read.bin").path))
        XCTAssertFalse(fm.fileExists(atPath: new.appendingPathComponent("nested/upload.bin").path))
        let current = try await files.browse(nil)
        XCTAssertFalse(current.device)
        XCTAssertEqual(current.page.entries.map(\.name), ["nested"])
    }

    func testBrowserTreeRoundTripAndReadOnlyLegacyDenied() async throws {
        let fm = FileManager.default
        let base = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let root = base.appendingPathComponent("share")
        let child = root.appendingPathComponent("nested")
        try fm.createDirectory(at: child, withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: base) }
        let original = base.appendingPathComponent("测试 01.bin")
        let data = Data(repeating: 0x72, count: 65537)
        try data.write(to: original)
        for writable in [true, false] {
            let (receiver, files, _, _, _) = try await fixture(folder: root, display: false, fileWrite: writable)
            defer { receiver.stop() }
            do {
                _ = try await files.browse(nil, requiringDevice: true)
                XCTFail("A transfer-only grant cannot satisfy a device-only refresh")
            } catch TransferError.permission {}
            let listing = try await files.browse(nil)
            XCTAssertFalse(listing.device)
            XCTAssertEqual(listing.writable, writable)
            XCTAssertEqual(listing.page.entries.map(\.name), ["nested"])
            XCTAssertTrue(try XCTUnwrap(listing.page.entries.first).isDirectory)
            // Refresh a location opened with transfer-only access. The current
            // greeting now carries the authoritative permission, including for descendants.
            let cached = try PCFileLocation(root: "transfer", label: "传输目录", writable: !writable)
            let refreshed = try await files.browse(cached)
            XCTAssertFalse(refreshed.device)
            XCTAssertEqual(refreshed.location, listing.location)
            XCTAssertEqual(refreshed.writable, writable)
            let previous = try cached.child("nested")
            let nested = try await files.browse(previous)
            let destination = try XCTUnwrap(nested.location)
            XCTAssertEqual(destination, try XCTUnwrap(listing.location).child("nested"))
            XCTAssertEqual(nested.writable, writable)
            let other = try PCFileLocation(root: "C", label: "C:", writable: true)
            do { _ = try await files.browse(other); XCTFail("Revoked drive redirected to transfer") }
            catch TransferError.permission {}
            let flat = try await files.list()
            XCTAssertTrue(flat.entries.isEmpty)
            if writable {
                let saved = try await files.upload(original, in: destination)
                XCTAssertEqual(saved, original.lastPathComponent)
                let duplicate = try await files.upload(original, in: destination)
                XCTAssertNotEqual(saved, duplicate)
            } else {
                do { _ = try await files.upload(original); XCTFail("Legacy bypass") }
                catch TransferError.permission {}
                do { _ = try await files.upload(original, in: destination); XCTFail("Read-only bypass") }
                catch TransferError.permission {}
                do { _ = try await files.upload(original, in: previous); XCTFail("Cached write permission bypass") }
                catch TransferError.permission {}
            }
            let page = try await files.browse(destination)
            XCTAssertEqual(page.page.entries.count, 2)
            let copy = try await files.download(original.lastPathComponent, from: destination, to: base)
            XCTAssertNotEqual(copy, original.lastPathComponent)
            XCTAssertEqual(try Data(contentsOf: base.appendingPathComponent(copy)), data)
        }
    }

    private func channel(_ codec: PCChannel, key: Curve25519.Signing.PrivateKey,
                         port: UInt16, pin: String, check: ((String) -> Void)? = nil) async throws -> PCStream {
        let (stream, _) = try await authenticated(codec, key: key, port: port, pin: pin, check: check)
        return stream
    }

    private func authenticated(_ codec: PCChannel, key: Curve25519.Signing.PrivateKey,
                               port: UInt16, pin: String, session: String? = nil, offer: Bool? = nil,
                               dictionary: Bool = false, hints: Bool = false,
                               check: ((String) -> Void)? = nil) async throws -> (PCStream, String) {
        let queue = DispatchQueue(label: "test.macos.channel")
        let split = offer ?? (codec == .splitDesktop || codec == .splitInput || codec == .clipboardSync)
        let link = PCTransport.client(host: "127.0.0.1", port: try XCTUnwrap(NWEndpoint.Port(rawValue: port)),
                                      pin: pin, split: split, offerDictionary: dictionary, offerHints: hints, queue: queue) { XCTAssertEqual($0.fingerprint, pin) }
        let transport = PCStream(link)
        link.start(queue: queue)
        do {
            let data = try await transport.json(timeout: 3)
            XCTAssertEqual(PCTransport.usesDictionary(link) || PCTransport.isPrimarySplit(link), split)
            XCTAssertEqual(PCTransport.usesHints(link), hints)
            XCTAssertEqual(PCTransport.usesDictionary(link), dictionary)
            let nonce = try OfficeWire.validatedHello(data, fingerprint: pin)
            let proof = try PCProof(identity: key, host: pin, nonce: nonce,
                                    channel: codec, name: "Handy Loopback", session: session)
            try check?(proof.checkCode())
            try await transport.send(OfficeWire.jsonPacket(proof))
            return (transport, nonce)
        } catch { link.cancel(); throw error }
    }

    func testBoundInputRequiresTheApprovedKeyAndActiveDisplayChallenge() async throws {
        let picture = try SyntheticDesktop(compact: true).capture()
        var inputs = [PCInput?](), disconnected = false
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true,
            capture: { picture }, input: { if $0 != nil || !inputs.isEmpty { inputs.append($0) } },
            observe: { if case .disconnected = $0, !inputs.isEmpty { disconnected = true } })
        defer { receiver.stop() }
        let (missing, _) = try await authenticated(.splitDesktop, key: key, port: port, pin: pin, offer: false)
        let refused = try await controllerReply(missing, "error")
        missing.link.cancel()
        XCTAssertEqual(refused["code"] as? Int, -2)
        let (display, parent) = try await authenticated(.splitDesktop, key: key, port: port, pin: pin)
        defer { display.link.cancel() }
        try await display.send(PCMode.desktop.configuration(split: true))
        let ready = try await controllerReply(display, "ready")
        XCTAssertEqual(ready["codec"] as? String, "adaptive-v4")
        XCTAssertEqual(ready["fps_limit"] as? Int, 30)
        let flags = try XCTUnwrap(ready["capabilities"] as? [String])
        XCTAssertTrue(flags.contains("input") && flags.contains("input-v1"))
        func rejected(_ identity: Curve25519.Signing.PrivateKey, _ session: String, _ code: Int,
                      offer: Bool = true) async throws {
            let (side, _) = try await authenticated(.splitInput, key: identity, port: port, pin: pin,
                                                     session: session, offer: offer)
            defer { side.link.cancel() }
            let response = try await controllerReply(side, "error")
            XCTAssertEqual(response["code"] as? Int, code)
        }
        try await rejected(key, parent, -2, offer: false)
        try await rejected(Curve25519.Signing.PrivateKey(), parent, -2)
        let wrong = (parent.first == "A" ? "B" : "A") + String(parent.dropFirst())
        try await rejected(key, wrong, -4)
        let (input, nonce) = try await authenticated(.splitInput, key: key, port: port, pin: pin, session: parent)
        defer { input.link.cancel() }
        XCTAssertNotEqual(nonce, parent)
        _ = try await controllerReply(input, "input_ready")
        _ = try await controllerReply(display, "state")
        // Leave media and its first ACK blocked. A second claimant cannot own or drop the first socket.
        try await rejected(key, parent, -4)
        try await input.send(PCInput.key(65, true).packet(.desktop))
        try await waitForHost { !inputs.isEmpty }
        XCTAssertEqual(inputs, [.key(65, true)])
        input.link.cancel()
        try await waitForHost { disconnected }
        // Drain held controls exactly once before the final connection reset.
        XCTAssertEqual(inputs, [.key(65, true), .key(65, false), nil])
        try await rejected(key, parent, -4)
    }

    func testSplitResizeWaitsForOrderedInputAndRejectsStalePongs() async throws {
        var picture = try MacTestPicture.draw(128, 64)
        var inputs = [PCInput](), changes = [Bool]()
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true,
            capture: { picture }, input: { if let value = $0 { inputs.append(value) } },
            observe: { if case .resizing(let paused) = $0 { changes.append(paused) } })
        defer { receiver.stop() }
        let (display, parent) = try await authenticated(.splitDesktop, key: key, port: port, pin: pin)
        defer { display.link.cancel() }
        try await display.send(PCMode.desktop.configuration(split: true))
        _ = try await controllerReply(display, "ready")
        let (side, _) = try await authenticated(.splitInput, key: key, port: port, pin: pin, session: parent)
        defer { side.link.cancel() }
        _ = try await controllerReply(side, "input_ready")
        func acknowledge(_ number: Int) async throws {
            _ = try await controllerReply(display, "state")
            let header = try OfficeWire.header(await display.read(5, timeout: 3))
            XCTAssertEqual(header.kind, .visual)
            _ = try await display.read(header.payloadBytes, timeout: 3)
            try await display.message(["type": "ack", "sequence": number])
        }
        try await acknowledge(1)
        try await side.send(PCInput.key(17, true).packet(.desktop))
        try await waitForHost { inputs == [.key(17, true)] }
        var stale = UUID().uuidString
        for sequence in 2...4 {
            if sequence == 2 {
                picture = try MacTestPicture.draw(64, 128)
            } else {
                // The final transition changes only the display coordinate space.
                // Both the transmitted dimensions and the pixels are identical.
                let bounds = sequence == 3 ? CGRect(x: 0, y: 0, width: 128, height: 64)
                                           : CGRect(x: 0, y: 0, width: 64, height: 32)
                let mapping = try XCTUnwrap(MacCaptureGeometry(displayID: 1, bounds: bounds,
                                                              pixelWidth: 128, pixelHeight: 64, limit: .native))
                let sample = try MacTestPicture.draw(128, 64)
                picture = HostPicture(image: sample.image, cursor: nil, captureGeometry: mapping)
            }
            try await acknowledge(sequence)
            let data = try await side.json(timeout: 3)
            let ping = try JSONDecoder().decode([String: String].self, from: data)
            let fresh = try XCTUnwrap(ping["fence"])
            XCTAssertEqual(ping["type"], "ping")
            XCTAssertNotEqual(fresh, stale)
            XCTAssertEqual(changes.last, true)
            // All coordinates are valid in both orientations. Only the stream order distinguishes them.
            try await side.message(["type": "pong"])
            try await side.message(["type": "pong", "fence": stale])
            try await side.send(PCInput.click(12, 15, 1, true).packet(.desktop))
            try await side.send(PCInput.text("old").packet(.desktop))
            try await side.send(OfficeWire.inputPong(data))
            try await side.send(PCInput.move(sequence, 12).packet(.desktop))
            try await waitForHost { inputs.last == .move(sequence, 12) }
            XCTAssertEqual(changes.last, false)
            stale = fresh
        }
        XCTAssertEqual(inputs, [.key(17, true), .key(17, false), .move(2, 12), .move(3, 12), .move(4, 12)])
        XCTAssertEqual(changes, [true, false, true, false, true, false])
        try await display.message(["type": "stop"])
    }

    func testDeviceArtworkRejectsWrongChannelUnapprovedKeyAndReconfiguration() async throws {
        var seen = [PCDeviceKind](), ended = 0
        let (host, _, key, port, pin) = try await fixture(folder: nil, display: false, deviceKind: .pro,
            recognized: { _, kind, _ in seen.append(kind) }, input: { _ in },
            observe: { if case .disconnected = $0 { ended += 1 } })
        defer { host.stop() }
        for (codec, signer) in [(PCChannel.desktop, Curve25519.Signing.PrivateKey()), (.files, key), (.pair, key)] {
            let (stream, _) = try await authenticated(codec, key: signer, port: port, pin: pin, hints: true)
            defer { stream.link.cancel() }
            let error = try await controllerReply(stream, "error")
            XCTAssertEqual(error["code"] as? Int, -2)
        }
        let packet = try PCMode.control.configuration()
        var config = try XCTUnwrap(JSONSerialization.jsonObject(with: packet.dropFirst(5)) as? [String: Any])
        for (offer, value) in [(false, "ipad" as Any), (false, NSNull()), (true, 17), (true, "invalid"), (true, "ipad")] {
            let (stream, _) = try await authenticated(.desktop, key: key, port: port, pin: pin, hints: offer)
            defer { stream.link.cancel() }
            let previous = ended
            config["device_kind"] = value
            try await stream.message(config)
            if offer {
                let ready = try await controllerReply(stream, "ready")
                XCTAssertEqual(ready["device_kind"] as? String, "pro")
                XCTAssertEqual(ready["platform"] as? String, "macos")
                _ = try await controllerReply(stream, "state")
                config["device_kind"] = NSNull()
                try await stream.message(config)
            }
            let error = try await controllerReply(stream, "error")
            XCTAssertEqual(error["code"] as? Int, -1)
            try await waitForHost { ended > previous }
        }
        XCTAssertEqual(seen, [.ipad])
    }

    func testDeviceArtworkWaitsForAuthorizedControllerAndSuccessfulCapture() async throws {
        var seen = [PCDeviceKind](), disconnected = false
        let (host, _, key, port, pin) = try await fixture(folder: nil, display: true, deviceKind: .pro,
            recognized: { _, kind, _ in seen.append(kind) },
            capture: { throw PCDecoder.Failure.header },
            observe: { if case .disconnected = $0 { disconnected = true } })
        defer { host.stop() }
        for mode in [PCMode.control, .view] {
            let (stream, _) = try await authenticated(.desktop, key: key, port: port, pin: pin, hints: true)
            defer { stream.link.cancel() }
            disconnected = false
            try await stream.send(mode.configuration(deviceKind: .air))
            try await waitForHost { disconnected }
            XCTAssertTrue(seen.isEmpty)
        }
    }

    func testDeviceArtworkUsesOnlyVerifiedPrimaryConnectionsWithLegacyFallback() async throws {
        let picture = try SyntheticDesktop(compact: true).capture()
        var observations: [(String, PCDeviceKind)] = []
        var live = false
        let (server, _, key, port, pin) = try await fixture(folder: nil, display: true, deviceKind: .air,
            recognized: { key, kind, companion in
                XCTAssertFalse(companion)
                observations.append((key, kind))
            },
            capture: { picture }, input: { _ in }, observe: { event in
                switch event {
                case .sharing, .controlling: live = true
                case .disconnected: live = false
                default: break
                }
            })
        defer { server.stop() }
        XCTAssertTrue(observations.isEmpty, "Pairing is not a desktop or controller session")
        for (mode, split, local) in [(PCMode.desktop, true, PCDeviceKind.ipad as PCDeviceKind?),
                                      (.view, true, .iphone), (.desktop, false, .pro),
                                      (.control, false, .iphone), (.text, false, .ipad),
                                      (.desktop, true, nil), (.control, false, nil)] {
            var info: PCFeatures?, received = false
            observations.removeAll()
            let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                      mode: mode, pair: false, strategy: .auto, split: split, deviceKind: local,
                                      knownV3Hints: true) { e in
                switch e {
                case .features(let value): info = value
                case .frame, .controlsReady: received = true
                case .closed(let reason): XCTFail(reason)
                default: break
                }
            }
            defer { client.stop() }
            client.start()
            try await waitForHost { live && received }
            let result = try XCTUnwrap(info)
            XCTAssertEqual(result.hostKind, local == nil ? .mac : .air)
            XCTAssertEqual(result.negotiatedDeviceHints, local != nil)
            XCTAssertEqual(result.dictionaryTiles, split)
            XCTAssertEqual(result.splitInput, split && mode == .desktop)
            XCTAssertEqual(result.input, mode != .view)
            XCTAssertEqual(observations.count, local == nil ? 0 : 1)
            if let local {
                XCTAssertEqual(observations.first?.0, key.publicKey.rawRepresentation.hex)
                XCTAssertEqual(observations.first?.1, local)
            }
            if mode.displays {
                XCTAssertTrue(client.requestDisplayRate(.kbps2048))
                try await Task.sleep(nanoseconds: 90_000_000)
                XCTAssertEqual(observations.count, local == nil ? 0 : 1)
            }
            client.stop()
            try await waitForHost { !live }
        }
    }

    func testHintClientKeepsTheLegacyDisplayAndControllerFlows() async throws {
        let picture = try SyntheticDesktop(compact: true).capture()
        var disconnected = false
        let (server, _, key, port, pin) = try await fixture(folder: nil, display: true,
            capture: { picture }, input: { _ in }, observe: { e in
                if case .disconnected = e { disconnected = true }
            })
        defer { server.stop() }
        for (mode, split) in [(PCMode.desktop, true), (.desktop, false), (.control, false)] {
            var ready = false, info: PCFeatures?
            disconnected = false
            let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                      mode: mode, pair: false, split: split, deviceKind: .ipad) { event in
                switch event {
                case .features(let value): info = value
                case .frame, .controlsReady: ready = true
                case .closed(let reason): XCTFail(reason)
                default: break
                }
            }
            defer { client.stop() }
            client.start()
            try await waitForHost { ready }
            XCTAssertEqual(info?.hostKind, .mac)
            XCTAssertEqual(info?.negotiatedDeviceHints, false)
            XCTAssertEqual(info?.dictionaryTiles, split)
            client.stop()
            try await waitForHost { disconnected }
        }
    }

    func testPairedDisplayModesKeepInputOnTheirNegotiatedLink() async throws {
        let picture = try SyntheticDesktop(compact: true).capture()
        var inputs = [PCInput](), connected = false
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, capture: { picture },
            input: { if let value = $0 { inputs.append(value) } }, observe: { event in
                if case .sharing = event { connected = true }
                if case .disconnected = event { connected = false }
            })
        defer { receiver.stop() }
        for (mode, offer) in [(PCMode.view, true), (.desktop, false), (.desktop, true)] {
            inputs.removeAll()
            var features: PCFeatures?, hasFrame = false
            let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                      mode: mode, pair: false, split: offer) { event in
                switch event {
                case .features(let value): features = value
                case .frame: hasFrame = true
                case .closed(let reason): XCTFail(reason)
                default: break
                }
            }
            defer { client.stop() }
            client.start()
            client.input(.text("before-ready"))
            try await waitForHost { hasFrame && connected }
            let approved = try XCTUnwrap(features)
            XCTAssertTrue(approved.macOS)
            XCTAssertEqual(approved.splitDesktop, offer)
            XCTAssertEqual(approved.splitInput, offer && mode == .desktop)
            XCTAssertEqual(approved.input, mode == .desktop)
            client.input(.key(65, true))
            client.releaseInputs()
            if mode == .desktop { try await waitForHost { inputs.count >= 2 } }
            client.stop()
            try await waitForHost { !connected }
            XCTAssertEqual(inputs, mode == .desktop ? [.key(65, true), .key(65, false)] : [])
        }
    }

    func testWindowsCopyWaitsForNewSelection() async throws {
        let picture = try SyntheticDesktop(compact: true).capture()
        var acknowledged = false, reads = 0, revision = 0
        var keyboard = MacKeyState(), pressed = false
        let copy = MacClipboardCopy { (revision, 42) }
        let board = MacClipboardAccess(read: {
            reads += 1
            return revision == 0 ? "old" : "选区🙂"
        }, write: { _ in XCTFail("Copy must not write") }, copy: copy)
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true,
            clipboard: board, capture: { picture }, input: { input in
                if case .key(let code, let down) = input, let event = keyboard.apply(code: code, down: down) {
                    copy.willPost(event)
                    if event.key == 8 && down { pressed = true }
                }
            }, observe: { event in
                if case .metrics(let metrics) = event { acknowledged = metrics.firstAckMS != nil }
            })
        defer { receiver.stop() }
        let display = try await startDisplay(key, port, pin, expectingCopy: true)
        defer { display.link.cancel() }
        try await waitForHost { acknowledged }
        let link = try await channel(.clipboard, key: key, port: port, pin: pin)
        defer { link.link.cancel() }
        _ = try await controllerReply(link, "clipboard")
        try await link.message(["type": "copy"])
        let ready = try clipboardFields(await link.json(timeout: 2))
        guard ready["type"] as? String == "copy_ready" else { return XCTFail("Expected copy_ready") }
        XCTAssertEqual(reads, 0)
        for input in PCKeys.chord([91, 67]) { try await display.send(input.packet(.desktop)) }
        try await waitForHost { pressed }
        try await Task.sleep(for: .milliseconds(60))
        XCTAssertEqual(reads, 0)
        revision = 1
        let result = try await controllerReply(link, "text")
        XCTAssertEqual(result["text"] as? String, "选区🙂")
        XCTAssertEqual(reads, 1)
    }

    func testWindowsCopyRefusesStaleOrUnrelatedText() async throws {
        enum End: CaseIterable {
            case unsupported, timeout, noCommand, wrongKey, lostFocus, cancel, concealed, changedDuringRead
            case revoke, closeClipboard, closeDisplay
        }
        let picture = try SyntheticDesktop(compact: true).capture()
        for end in End.allCases {
            var acknowledged = false, reads = 0, revision = 0, focus: Int32 = 42
            var keyboard = MacKeyState(), keys = 0, closed = false
            let copy = MacClipboardCopy(canRead: { end != .concealed }) { (revision, focus) }
            if end == .timeout { copy.timeout = .milliseconds(350) }
            let board = MacClipboardAccess(read: {
                reads += 1
                if end == .changedDuringRead { revision += 1 }
                return "never return this"
            }, write: { _ in XCTFail("Copy must not write") }, copy: end == .unsupported ? nil : copy)
            let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true,
                clipboard: board, capture: { picture }, input: { input in
                    if case .key(let code, let down) = input, let event = keyboard.apply(code: code, down: down) {
                        copy.willPost(event)
                        keys += 1
                    }
                }, observe: { event in
                    if case .metrics(let metrics) = event { acknowledged = metrics.firstAckMS != nil }
                    if case .disconnected = event { closed = true }
                })
            defer { receiver.stop() }
            let display = try await startDisplay(key, port, pin, expectingCopy: end != .unsupported)
            defer { display.link.cancel() }
            try await waitForHost { acknowledged }
            let link = try await channel(.clipboard, key: key, port: port, pin: pin)
            defer { link.link.cancel() }
            _ = try await controllerReply(link, "clipboard")
            try await link.message(["type": "copy"])
            if end != .unsupported {
                _ = try await controllerReply(link, "copy_ready")
                if end != .noCommand {
                    for input in PCKeys.chord([92, end == .wrongKey ? 86 : 67]) {
                        try await display.send(input.packet(.desktop))
                    }
                    try await waitForHost { keys == 4 }
                }
                switch end {
                case .lostFocus: focus += 1
                case .cancel: copy.cancel()
                case .revoke: receiver.revokeClipboard()
                case .closeClipboard:
                    link.link.cancel()
                    try await Task.sleep(for: .milliseconds(100))
                case .closeDisplay:
                    display.link.cancel()
                    try await waitForHost { closed }
                default: break
                }
                if end != .timeout { revision += 1 }
            }
            if [.revoke, .closeClipboard, .closeDisplay].contains(end) {
                try await Task.sleep(for: .milliseconds(120))
                if let data = try? await link.json(timeout: 1) {
                    XCTAssertEqual(try clipboardFields(data)["type"] as? String, "error")
                }
            } else {
                let reply = try await controllerReply(link, "error")
                XCTAssertEqual(clipboardInteger(reply["code"]), end == .timeout ? -10 : -8, "\(end)")
            }
            XCTAssertEqual(reads, end == .changedDuringRead ? 1 : 0, "\(end)")
        }
    }

    func testClipboardSyncRequiresTheBoundParentAckAndOneLink() async throws {
        let picture = try SyntheticDesktop(compact: true).capture()
        let board = MacClipboardSyncTests.Board()
        let access = MacClipboardAccess(read: { throw PCClipboardError.local }, write: { _ in }, sync: board.source)
        var confirmed = false
        let (receiver, _, key, port, pin) = try await fixture(
            folder: nil, display: true, clipboard: access, remember: true,
            capture: { picture }, input: { _ in },
            observe: { if case .metrics(let metrics) = $0 { confirmed = metrics.firstAckMS != nil } })
        defer { receiver.stop() }
        func denied(_ parent: String, _ identity: Curve25519.Signing.PrivateKey, split: Bool = true) async throws {
            let (link, _) = try await authenticated(.clipboardSync, key: identity, port: port, pin: pin,
                                                    session: parent, offer: split)
            defer { link.link.cancel() }
            _ = try await controllerReply(link, "error")
        }
        let (display, parent) = try await authenticated(.splitDesktop, key: key, port: port, pin: pin)
        defer { display.link.cancel() }
        try await display.send(PCMode.desktop.configuration(split: true))
        let offer = try await controllerReply(display, "ready")
        XCTAssertTrue((offer["capabilities"] as? [String])?.contains("clipboard-sync-v1") == true)
        try await denied(parent, key)
        let (side, _) = try await authenticated(.splitInput, key: key, port: port, pin: pin, session: parent)
        defer { side.link.cancel() }
        _ = try await controllerReply(side, "input_ready")
        _ = try await controllerReply(display, "state")
        let header = try OfficeWire.header(await display.read(5, timeout: 3))
        _ = try await display.read(header.payloadBytes, timeout: 3)
        try await denied(parent, key)
        try await display.message(["type": "ack", "sequence": 1])
        try await waitForHost { confirmed }
        try await denied(String(repeating: "z", count: 43), key)
        try await denied(parent, .init())
        try await denied(parent, key, split: false)
        let (sync, _) = try await authenticated(.clipboardSync, key: key, port: port, pin: pin, session: parent)
        defer { sync.link.cancel() }
        _ = try await controllerReply(sync, "sync_ready")
        try await denied(parent, key)
        XCTAssertEqual(board.reads + board.writes, 0)
        try await sync.message(["type": "clipboard_write", "text": "wrong channel"])
        do { _ = try await sync.json(timeout: 2); XCTFail("Unexpected response on malformed channel") }
        catch TransferError.transport {}
        XCTAssertEqual(board.reads + board.writes, 0)
    }

    func testClipboardSyncResumesOnlyAfterAReplacementDisplayIsAcknowledged() async throws {
        var picture = try MacTestPicture.draw(128, 64)
        let mac = MacClipboardSyncTests.Board(), other = MacClipboardSyncTests.Board()
        let access = MacClipboardAccess(read: { throw PCClipboardError.local }, write: { _ in }, sync: mac.source)
        var transitions = [Bool]()
        let (host, _, key, port, pin) = try await fixture(
            folder: nil, display: true, clipboard: access, remember: true, capture: { picture }, input: { _ in },
            observe: { if case .resizing(let paused) = $0 { transitions.append(paused) } })
        defer { host.stop() }
        let desktop = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                   mode: .desktop, pair: false, validateBinding: { true }) { _ in }
        desktop.clipboardSource = other.source
        defer { desktop.stop() }
        desktop.start()
        try await waitForHost { desktop.synchronizingClipboard }
        picture = try MacTestPicture.draw(64, 128)
        try await waitForHost { transitions == [true, false] && desktop.synchronizingClipboard }
        mac.copy("replacement")
        try await waitForHost { other.text == "replacement" }
        let book = try XCTUnwrap(host.pairings)
        let protected = HostPicture(waitingScreen: picture.image, blocksInput: true)
        XCTAssertTrue(host.protectDesktop { protected })
        try await waitForHost { transitions.count == 4 && !desktop.synchronizingClipboard }
        other.copy("while protected")
        mac.copy("not shared")
        try host.restoreDesktop(pairings: book)
        try await waitForHost { transitions.count == 6 && desktop.synchronizingClipboard }
        XCTAssertEqual(mac.text, "not shared")
        XCTAssertEqual(other.text, "while protected")
        mac.copy("restored")
        try await waitForHost { other.text == "restored" }
        XCTAssertEqual(other.writes, 2)
        XCTAssertEqual(mac.writes, 0)
    }

    func testClipboardSyncTracksCopiesOnOneAuthorizedDesktopOnly() async throws {
        let picture = try SyntheticDesktop(compact: true).capture()
        let mac = MacClipboardSyncTests.Board(), other = MacClipboardSyncTests.Board()
        let access = MacClipboardAccess(read: { throw PCClipboardError.local },
                                        write: { _ in XCTFail("Unexpected fallback") }, sync: mac.source)
        var input = [PCInput]()
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, clipboard: access,
            remember: true, capture: { picture }, input: { if let value = $0 { input.append(value) } })
        defer { receiver.stop() }
        var checks = 0
        let desktop = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                   mode: .desktop, pair: false, validateBinding: { checks += 1; return true }) { _ in }
        defer { desktop.stop() }
        desktop.clipboardSource = other.source
        desktop.start()
        try await waitForHost { desktop.synchronizingClipboard }
        XCTAssertEqual(mac.reads + other.reads, 0)
        other.copy("  a\n\n\n \t ")
        var results = [Bool]()
        XCTAssertTrue(desktop.prepareClipboardPaste { results.append($0) })
        try await waitForHost { results.count == 1 }
        XCTAssertEqual(mac.text, "  a\n\n\n \t ")
        mac.copy("copied by menu")
        try await waitForHost { other.text == "copied by menu" }
        let atCopy = checks
        XCTAssertGreaterThan(atCopy, 0)
        for _ in 0..<4 { XCTAssertTrue(desktop.prepareClipboardPaste { results.append($0) }) }
        XCTAssertEqual(results, Array(repeating: true, count: 5))
        try await Task.sleep(for: .milliseconds(260))
        XCTAssertEqual(checks, atCopy, "Idle and ordinary paste should not re-read the keychain")
        XCTAssertEqual(mac.writes, 1)
        XCTAssertEqual(other.writes, 1)
        XCTAssertEqual(mac.reads + other.reads, 2)
        XCTAssertTrue(input.isEmpty)
        desktop.enterBackground()
        XCTAssertFalse(desktop.synchronizingClipboard)
        try await Task.sleep(for: .milliseconds(220))
        mac.copy("while paused")
        other.copy("also paused")
        desktop.enterForeground()
        try await waitForHost { desktop.synchronizingClipboard }
        try await Task.sleep(for: .milliseconds(220))
        XCTAssertEqual(mac.text, "while paused")
        XCTAssertEqual(other.text, "also paused")
        // Copying in a different app while the canvas is inactive needs an explicit paste.
        XCTAssertTrue(desktop.prepareClipboardPaste { results.append($0) })
        try await waitForHost { results.count == 6 && mac.text == "also paused" }
        XCTAssertEqual(results.last, true)
        XCTAssertTrue(desktop.prepareClipboardPaste { results.append($0) })
        XCTAssertEqual(mac.writes, 2)
        other.copy("a new copy")
        try await waitForHost { mac.text == "a new copy" }
        receiver.revokeClipboard()
        try await waitForHost { !desktop.synchronizingClipboard }
        mac.copy("after revocation")
        other.copy("private")
        try await Task.sleep(for: .milliseconds(1100))
        XCTAssertFalse(desktop.synchronizingClipboard)
        XCTAssertTrue(desktop.prepareClipboardPaste { results.append($0) })
        XCTAssertEqual(results.last, false)
        XCTAssertEqual(mac.text, "after revocation")
        XCTAssertEqual(other.text, "private")
        XCTAssertEqual(mac.writes, 3)
        XCTAssertEqual(other.writes, 1)
        desktop.input(.relative(3, 4))
        try await waitForHost { input == [.relative(3, 4)] }
    }

    func testClipboardSyncRecoversAnInterruptedChannelWithoutReplayingAnUnconfirmedPaste() async throws {
        let picture = try MacTestPicture.draw(128, 64)
        let mac = MacClipboardSyncTests.Board(), other = MacClipboardSyncTests.Board()
        let board = mac.source
        var available = true
        // Lose the connection between a successful local write and its receipt.
        let source = MacClipboardSource(revision: board.revision, read: board.read, write: { value, base in
            let count = try board.write(value, base)
            available = false
            return count
        }, permitted: { available })
        let access = MacClipboardAccess(read: { throw PCClipboardError.local },
                                        write: { _ in XCTFail("Unexpected fallback") }, sync: source)
        var input = [PCInput](), results = [Bool]()
        let (host, _, key, port, pin) = try await fixture(folder: nil, display: true, clipboard: access,
            remember: true, capture: { picture }, input: { if let value = $0 { input.append(value) } })
        defer { host.stop() }
        let desktop = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                   mode: .desktop, pair: false, validateBinding: { true }) { _ in }
        desktop.clipboardSource = other.source
        defer { desktop.stop() }
        desktop.start()
        try await waitForHost { desktop.synchronizingClipboard }
        other.copy("written once")
        XCTAssertTrue(desktop.prepareClipboardPaste { results.append($0) })
        try await waitForHost { results == [false] && !desktop.synchronizingClipboard }
        XCTAssertEqual(mac.writes, 1)
        mac.copy("newer local copy")
        available = true
        desktop.input(.relative(2, 1))
        try await waitForHost { input == [.relative(2, 1)] }
        try await waitForHost { desktop.synchronizingClipboard }
        guard desktop.synchronizingClipboard else { return }
        try await Task.sleep(for: .milliseconds(270))
        XCTAssertEqual(mac.text, "newer local copy")
        XCTAssertEqual(other.text, "written once")
        XCTAssertEqual(mac.reads + other.reads, 1)
        XCTAssertEqual(results, [false])
        mac.copy("by menu after recovery")
        try await waitForHost { other.text == "by menu after recovery" }
        XCTAssertTrue(desktop.prepareClipboardPaste { results.append($0) })
        XCTAssertEqual(results, [false, true])
        XCTAssertEqual(mac.writes, 1)
        XCTAssertEqual(input, [.relative(2, 1)])
        // A flapping peer must not start a background reconnect loop.
        other.copy("lost again")
        XCTAssertTrue(desktop.prepareClipboardPaste { results.append($0) })
        try await waitForHost { results == [false, true, false] && !desktop.synchronizingClipboard }
        available = true
        try await Task.sleep(for: .milliseconds(1100))
        XCTAssertFalse(desktop.synchronizingClipboard)
        XCTAssertEqual(mac.writes, 2)
        XCTAssertEqual(other.writes, 1)
        XCTAssertEqual(results, [false, true, false])
    }

    func testClipboardSyncRecoveryRequiresTheSameActiveBinding() async throws {
        let picture = try MacTestPicture.draw(128, 64)
        for pause in [true, false] {
            let mac = MacClipboardSyncTests.Board(), other = MacClipboardSyncTests.Board()
            let board = mac.source
            var available = true, bound = true, checks = 0
            let source = MacClipboardSource(revision: board.revision, read: board.read, write: board.write,
                                            permitted: { available })
            let access = MacClipboardAccess(read: { throw PCClipboardError.local },
                                            write: { _ in XCTFail("Unexpected fallback") }, sync: source)
            let (host, _, key, port, pin) = try await fixture(folder: nil, display: true, clipboard: access,
                remember: true, capture: { picture }, input: { _ in })
            defer { host.stop() }
            let desktop = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                       mode: .desktop, pair: false, validateBinding: { checks += 1; return bound }) { _ in }
            desktop.clipboardSource = other.source
            defer { desktop.stop() }
            desktop.start()
            try await waitForHost { desktop.synchronizingClipboard }
            available = false
            try await waitForHost { !desktop.synchronizingClipboard }
            if pause { desktop.enterBackground() } else { bound = false }
            let before = checks
            available = true
            other.copy("private")
            try await Task.sleep(for: .milliseconds(1100))
            XCTAssertFalse(desktop.synchronizingClipboard)
            XCTAssertEqual(checks - before, pause ? 0 : 1)
            XCTAssertEqual(mac.reads + mac.writes + other.reads + other.writes, 0)
        }
    }

    func testLegacyPasteOnlyWritesANewLocalRevisionAndNeverPollsTheHost() async throws {
        let picture = try SyntheticDesktop(compact: true).capture()
        let other = MacClipboardSyncTests.Board()
        var writes = [String](), confirmed = false
        let access = MacClipboardAccess(read: { XCTFail("No legacy polling"); return "never" },
                                        write: { writes.append($0.text) })
        let (host, _, key, port, pin) = try await fixture(
            folder: nil, display: true, clipboard: access, remember: true, capture: { picture }, input: { _ in },
            observe: { if case .metrics(let metrics) = $0 { confirmed = metrics.firstAckMS != nil } })
        defer { host.stop() }
        let desktop = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                   mode: .desktop, pair: false, validateBinding: { true }) { _ in }
        desktop.clipboardSource = other.source
        defer { desktop.stop() }
        desktop.start()
        try await waitForHost { confirmed }
        XCTAssertFalse(desktop.synchronizingClipboard)
        var pastes = [Bool]()
        XCTAssertTrue(desktop.prepareClipboardPaste { pastes.append($0) })
        XCTAssertEqual(pastes, [true])
        XCTAssertTrue(writes.isEmpty)
        other.copy("first")
        XCTAssertTrue(desktop.prepareClipboardPaste { pastes.append($0) })
        try await waitForHost { pastes.count == 2 }
        for _ in 0..<3 { XCTAssertTrue(desktop.prepareClipboardPaste { pastes.append($0) }) }
        XCTAssertEqual(pastes, Array(repeating: true, count: 5))
        XCTAssertEqual(writes, ["first"])
        other.copy("first")
        XCTAssertTrue(desktop.prepareClipboardPaste { pastes.append($0) })
        try await waitForHost { pastes.count == 6 }
        XCTAssertEqual(writes, ["first", "first"])
        other.copy(String(repeating: "x", count: 4097))
        XCTAssertTrue(desktop.prepareClipboardPaste { pastes.append($0) })
        try await waitForHost { pastes.count == 7 }
        XCTAssertEqual(writes.last?.count, 4097)
        XCTAssertEqual(other.reads, 3)
        other.copy(nil)
        for _ in 0..<2 { XCTAssertTrue(desktop.prepareClipboardPaste { pastes.append($0) }) }
        XCTAssertEqual(pastes.suffix(2), [false, false])
        XCTAssertEqual(writes.count, 3)
    }

    func testBoundClipboardChecksIdentityRevocationAndNeverInjectsKeys() async throws {
        let picture = try SyntheticDesktop(compact: true).capture()
        let sample = try PCClipboardValue(text: "  中 e\u{301}  \r\n\n\n\t✅ ")
        var written: [PCClipboardValue] = []
        let memory = MacClipboardAccess(read: { XCTFail("Unexpected pasteboard read"); return "" },
                                        write: { written.append($0) })
        var acknowledged = false, offered = false, valid = true
        var input: [PCInput] = []
        let (receiver, _, key, port, pin) = try await fixture(
            folder: nil, display: true, clipboard: memory, remember: true, capture: { picture },
            input: { if let value = $0 { input.append(value) } },
            observe: { if case .metrics(let stats) = $0 { acknowledged = stats.firstAckMS != nil } })
        defer { receiver.stop() }
        let desktop = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                   mode: .desktop, pair: false, validateBinding: { valid }) { event in
            if case .features(let features) = event { offered = features.inputClipboard }
        }
        defer { desktop.stop() }
        desktop.start()
        try await waitForHost { offered && acknowledged }

        valid = false
        do { _ = try await desktop.writeShortClipboard(sample); XCTFail("Changed pairing was reused") }
        catch PCClipboardError.identity {}
        valid = true
        let large = try PCClipboardValue(text: String(repeating: "w", count: 4097))
        let sent = try await desktop.writeShortClipboard(large)
        XCTAssertFalse(sent)
        XCTAssertTrue(written.isEmpty)
        let confirmed = try await desktop.writeShortClipboard(sample)
        XCTAssertTrue(confirmed)
        XCTAssertTrue(try XCTUnwrap(written.first).text.utf8.elementsEqual(sample.text.utf8))

        receiver.revokeClipboard()
        do { _ = try await desktop.writeShortClipboard(sample); XCTFail("Write after revocation") }
        catch PCClipboardError.denied {}
        XCTAssertTrue(input.isEmpty)
        desktop.input(.relative(3, 4))
        try await waitForHost { input == [.relative(3, 4)] }
        desktop.enterBackground()
        do { _ = try await desktop.writeShortClipboard(sample); XCTFail("Write on parked desktop") }
        catch PCClipboardError.denied {}
        XCTAssertEqual(written.count, 1)
    }

    func testClipboardRequiresSameLiveControllingDisplayAndExplicitPermission() async throws {
        let picture = try SyntheticDesktop(compact: true).capture()
        var reads = 0
        var written: [PCClipboardValue] = []
        let memory = MacClipboardAccess(read: { reads += 1; return "合成文字🙂" },
                                        write: { written.append($0) })
        for (permission, mode, split) in [(false, PCMode.desktop, true), (true, .view, true),
                                          (true, .desktop, true), (true, .desktop, false)] {
            var acknowledged = false
            var disconnected = false
            let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true,
                clipboard: permission ? memory : nil, capture: { picture }, input: { _ in },
                observe: { event in
                    if case .metrics(let metrics) = event { acknowledged = metrics.firstAckMS != nil }
                    if case .sharing = event { disconnected = false }
                    if case .disconnected = event { disconnected = true }
                })
            defer { receiver.stop() }
            var allowed = true
            let mac = try PCFeatures(platform: "macos", capabilities: ["input", "clipboard-v1"])
            let client = PCClipboard(host: "127.0.0.1", pin: pin, identity: key, port: port,
                                     allowStyled: true, readingFrom: mac, current: { allowed })
            func expectDenied(_ link: PCClipboard) async throws {
                do { _ = try await link.fetchText(); XCTFail("Clipboard authorization bypass") }
                catch PCClipboardError.denied {}
            }
            try await expectDenied(client)
            let before = reads, count = written.count
            var features: PCFeatures?
            let desktop = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                       mode: mode, pair: false, split: split) { event in
                if case .features(let next) = event { features = next }
            }
            desktop.start()
            defer { desktop.stop() }
            try await waitForHost { acknowledged && features != nil }
            let authorized = permission && mode == .desktop
            XCTAssertEqual(features?.clipboard, authorized)
            XCTAssertEqual(features?.styledClipboard, authorized)
            XCTAssertEqual(features?.canReadClipboardText, authorized)
            XCTAssertEqual(features?.inputClipboard, false) // Not a remembered pairing.
            if authorized {
                let guest = PCClipboard(host: "127.0.0.1", pin: pin, identity: Curve25519.Signing.PrivateKey(),
                                        port: port, readingFrom: mac, current: { true })
                try await expectDenied(guest)
                let plain = try await client.fetchText()
                XCTAssertEqual(plain, "合成文字🙂")
                let payload = try PCClipboardValue(text: "文🙂字", runs: [.init(start: 1, length: 2, style: 3)])
                try await client.send(payload)
                XCTAssertEqual(written.last, payload)
                allowed = false
                try await expectDenied(client)
                allowed = true
                let stale = try await channel(.clipboard, key: key, port: port, pin: pin)
                defer { stale.link.cancel() }
                _ = try await controllerReply(stale, "clipboard")
                if !split {
                    receiver.revokeClipboard()
                    try await expectDenied(client)
                    XCTAssertFalse(disconnected, "Revoking the clipboard also closed the main display")
                }
                desktop.stop()
                try await waitForHost { disconnected }
                try? await stale.message(["type": "text", "text": "stale"])
                if let response = try? await stale.json(timeout: 2) {
                    let error = try clipboardFields(response)
                    XCTAssertEqual(error["type"] as? String, "error")
                    XCTAssertEqual(clipboardInteger(error["code"]), -8)
                }
                try await expectDenied(client)
            } else { try await expectDenied(client) }
            XCTAssertEqual(reads, before + (authorized ? 1 : 0))
            XCTAssertEqual(written.count, count + (authorized ? 1 : 0))
        }
    }

    func testInterruptedUploadDoesNotBlockDesktopOrExposePartialFile() async throws {
        let fm = FileManager.default
        let folder = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try fm.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? fm.removeItem(at: folder) }
        let pattern = SyntheticDesktop(compact: true)
        let (receiver, client, key, port, pin) = try await fixture(folder: folder, display: true,
            capture: { try pattern.capture() }, input: { pattern.apply($0) })
        defer { receiver.stop() }
        let initial = expectation(description: "Desktop ready")
        let moved = expectation(description: "Synthetic input applied while receiving a file")
        let resumed = expectation(description: "Desktop still active after file retry")
        var cursor = 0
        let desktop = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                   mode: .desktop, pair: false) { event in
            if case .features(let features) = event { XCTAssertTrue(features.splitInput && features.files) }
            if case .frame(let frame) = event, frame.x != cursor {
                cursor = frame.x
                if cursor == 17 { initial.fulfill() }
                if cursor == 81 { moved.fulfill() }
                if cursor == 98 { resumed.fulfill() }
            }
            if case .closed(let reason) = event { XCTFail(reason) }
        }
        desktop.start()
        defer { desktop.stop() }
        await fulfillment(of: [initial], timeout: 4)
        let name = "测试.bin"
        let original = folder.appendingPathComponent(name)
        let contents = Data(repeating: 0x24, count: 65537)
        try contents.write(to: original)
        func partialUpload() async throws -> PCStream {
            let stream = try await channel(.files, key: key, port: port, pin: pin)
            for kind in ["files", "accept"] {
                let data = try await stream.json(timeout: 3)
                XCTAssertEqual(try JSONDecoder().decode([String: String].self, from: data), ["type": kind])
                if kind == "files" {
                    try await stream.message(["type": "upload", "name": name, "size": -1])
                }
            }
            try await stream.send(Data([0, 1, 0, 0]) + contents.prefix(65536))
            for _ in 0..<200 {
                let items = try fm.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)
                if let temp = items.first(where: { $0.lastPathComponent.hasPrefix(PCFileEntry.temporaryPrefix) }),
                   try temp.resourceValues(forKeys: [.fileSizeKey]).fileSize == 65536 { return stream }
                try await Task.sleep(nanoseconds: 10_000_000)
            }
            stream.link.cancel()
            throw TransferError.timeout
        }
        func checkCleanup(_ expected: Set<String>) async throws {
            for _ in 0..<200 {
                if try Set(fm.contentsOfDirectory(atPath: folder.path)) == expected { return }
                try await Task.sleep(nanoseconds: 10_000_000)
            }
            XCTFail("Partial upload survived cancellation")
        }
        let interrupted = try await partialUpload()
        desktop.input(.move(81, 25))
        await fulfillment(of: [moved], timeout: 3)
        let page = try await client.list()
        XCTAssertEqual(page.entries.map(\.name), [name])
        interrupted.link.cancel()
        try await checkCleanup([name])
        let saved = try await client.upload(original)
        XCTAssertEqual(saved, "测试 (1).bin")
        desktop.input(.move(98, 30))
        await fulfillment(of: [resumed], timeout: 3)
        let revoked = try await partialUpload()
        desktop.stop()
        receiver.stop()
        try await checkCleanup([name, saved])
        revoked.link.cancel()
        for item in [name, saved] {
            XCTAssertEqual(try Data(contentsOf: folder.appendingPathComponent(item)), contents)
        }
    }

    func testWindowsFileTranscriptsAgainstMacReceiver() async throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let data = try Data(contentsOf: root.appendingPathComponent("docs/protocol/pc-v3-files.json"))
        let document = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        XCTAssertEqual(document["schema"] as? Int, 1)
        XCTAssertEqual(document["codec"] as? String, "files-v1")
        let cases = try XCTUnwrap(document["sessions"] as? [[String: Any]])
        XCTAssertEqual(cases.compactMap { $0["scenario"] as? String },
                       ["upload_empty", "upload_boundary", "upload_collision", "reject_checksum",
                        "download_boundary", "list_end"])
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        let (receiver, client, key, port, pin) = try await fixture(folder: folder, display: false)
        defer { receiver.stop() }
        for scenario in cases {
            let transport = try await channel(.files, key: key, port: port, pin: pin)
            defer { transport.link.cancel() }
            for event in try XCTUnwrap(scenario["events"] as? [[String: Any]]) {
                let direction = try XCTUnwrap(event["direction"] as? String)
                XCTAssertTrue(["client_to_host", "host_to_client"].contains(direction))
                let send = direction == "client_to_host"
                if let message = event["message"] as? [String: Any] {
                    if send { try await transport.message(message) }
                    else {
                        let response = try await transport.json(timeout: 3)
                        XCTAssertEqual(try JSONSerialization.jsonObject(with: response) as? NSDictionary,
                                       message as NSDictionary)
                    }
                    continue
                }
                var offset = 0
                for chunk in try XCTUnwrap(event["chunks"] as? [[String: Any]]) {
                    let length = try XCTUnwrap(chunk["length"] as? Int)
                    guard (0...65536).contains(length) else { return XCTFail("Invalid fixture chunk") }
                    var value = UInt32(length).bigEndian
                    let prefix = withUnsafeBytes(of: &value) { Data($0) }
                    XCTAssertEqual(prefix.hex, chunk["prefix_hex"] as? String)
                    let bytes = Data((offset..<(offset + length)).map { UInt8($0 % 251) })
                    if length > 0 { XCTAssertEqual(SHA256.hash(data: bytes).hex, chunk["sha256"] as? String) }
                    if send { try await transport.send(prefix + bytes) }
                    else {
                        let size = try await transport.read(4, timeout: 3)
                        XCTAssertEqual(size, prefix)
                        if length > 0 {
                            let received = try await transport.read(length, timeout: 3)
                            XCTAssertEqual(received, bytes)
                        }
                    }
                    offset += length
                }
            }
        }
        let page = try await client.list()
        XCTAssertFalse(page.more)
        XCTAssertEqual(Set(page.entries.map(\.name)), ["空文件.txt", "协作 café 📄.bin", "协作 café 📄 (1).bin"])
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: folder.path).count, 3)
    }

    func testControllerRequiresExplicitInputAndNeverStartsScreenCapture() async throws {
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true)
        defer { receiver.stop() }
        let link = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { link.link.cancel() }
        try await link.send(PCMode.control.configuration())
        let body = try await link.json(timeout: 3)
        let reply = try XCTUnwrap(JSONSerialization.jsonObject(with: body) as? [String: Any])
        XCTAssertEqual(reply["type"] as? String, "error")
        XCTAssertEqual(reply["code"] as? Int, -6)
    }

    func testControllerOnlyAcceptsInputWithoutAllowingDisplay() async throws {
        let delivered = expectation(description: "Text and trackpad reached the synthetic host")
        var received = [PCInput]()
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: false, readCursor: {
            XCTFail("A controller must not sample the host pointer")
            return nil
        }, input: { value in
            guard let value else { return }
            received.append(value)
            if case .text = value { delivered.fulfill() }
        })
        defer { receiver.stop() }
        let link = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { link.link.cancel() }
        try await link.send(PCMode.control.configuration())
        for type in ["ready", "state"] {
            let body = try await link.json(timeout: 3)
            let reply = try XCTUnwrap(JSONSerialization.jsonObject(with: body) as? [String: Any])
            XCTAssertEqual(reply["type"] as? String, type)
            if type == "state" { XCTAssertEqual(reply["display"] as? Bool, false) }
        }
        let expected: [PCInput] = [.relative(12, -8), .scroll(120, 0), .button(1, true), .key(65, true), .text("输入🖱")]
        for input in expected { try await link.send(input.packet(.control)) }
        await fulfillment(of: [delivered], timeout: 3)
        XCTAssertEqual(received, expected)
        try await link.send(PCMode.desktop.configuration())
        let body = try await link.json(timeout: 3)
        let reply = try XCTUnwrap(JSONSerialization.jsonObject(with: body) as? [String: Any])
        XCTAssertEqual(reply["type"] as? String, "error")
    }

    func testControllerLosesAccessBeforeNextInputAndReleasesHeldKeys() async throws {
        var trusted = true
        var received = [PCInput?]()
        let held = expectation(description: "Synthetic key held")
        let released = expectation(description: "Input cleared after revocation")
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: false, input: { value in
            if value != nil || !received.isEmpty { received.append(value) }
            if value == .key(65, true) { held.fulfill() }
            if value == nil, !received.isEmpty { released.fulfill() }
        }, controllerSize: { trusted ? (128, 64) : nil })
        defer { receiver.stop() }
        let transport = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { transport.link.cancel() }
        try await transport.send(PCMode.control.configuration())
        _ = try await controllerReply(transport, "ready")
        _ = try await controllerReply(transport, "state")
        try await transport.send(PCInput.key(65, true).packet(.control))
        await fulfillment(of: [held], timeout: 2)
        trusted = false
        try await transport.send(PCInput.text("blocked").packet(.control))
        let refused = try await controllerReply(transport, "error")
        XCTAssertEqual(refused["code"] as? Int, -6)
        await fulfillment(of: [released], timeout: 2)
        // Revocation may release the old key, but must never forward the new text.
        XCTAssertEqual(received, [.key(65, true), .key(65, false), nil])
    }

    private func controllerReply(_ transport: PCStream, _ type: String, timeout: Int = 3) async throws -> [String: Any] {
        let body = try await transport.json(timeout: timeout)
        let value = try XCTUnwrap(JSONSerialization.jsonObject(with: body) as? [String: Any])
        XCTAssertEqual(value["type"] as? String, type)
        return value
    }

    private func waitForHost(_ condition: () -> Bool, file: StaticString = #filePath, line: UInt = #line) async throws {
        let deadline = ContinuousClock.now + .seconds(3)
        while !condition(), ContinuousClock.now < deadline { try await Task.sleep(for: .milliseconds(10)) }
        XCTAssertTrue(condition(), "Missing loopback event", file: file, line: line)
    }

    private func startDisplay(_ key: Curve25519.Signing.PrivateKey, _ port: UInt16, _ pin: String,
                              expectingCopy: Bool? = nil,
                              beforeACK: () -> Void = {}) async throws -> PCStream {
        let display = try await channel(.desktop, key: key, port: port, pin: pin)
        try await display.send(PCMode.desktop.configuration())
        let ready = try await controllerReply(display, "ready")
        if let expectingCopy {
            let capabilities = try XCTUnwrap(ready["capabilities"] as? [String])
            XCTAssertTrue(capabilities.contains("input") && capabilities.contains("clipboard-v1"))
            XCTAssertEqual(capabilities.contains("clipboard-copy-v1"), expectingCopy)
        }
        _ = try await controllerReply(display, "state")
        let header = try OfficeWire.header(await display.read(5, timeout: 3))
        _ = try await display.read(header.payloadBytes, timeout: 3)
        beforeACK()
        try await display.message(["type": "ack", "sequence": 1])
        return display
    }

    func testCompanionInvitationExpiresAndPrimaryDisconnectEndsActiveControl() async throws {
        var state = MacCompanionState.closed, displayed = false
        var received = [PCInput?]()
        let picture = try SyntheticDesktop(compact: true).capture()
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true,
            capture: { picture }, input: { if displayed { received.append($0) } }, observe: { event in
                if case .companion(let next) = event { state = next }
                if case .metrics(let metrics) = event { displayed = metrics.firstAckMS != nil }
            })
        defer { receiver.stop() }
        let display = try await startDisplay(key, port, pin)
        try await waitForHost { displayed }
        let guest = Curve25519.Signing.PrivateKey()
        receiver.inviteController(until: .now + .seconds(1))
        let slow = try await channel(.pair, key: guest, port: port, pin: pin)
        defer { slow.link.cancel() }
        try await waitForHost { state != .waiting }
        guard case .review(let expired, _, _) = state else { return XCTFail("Missing pending review") }
        try await waitForHost { state == .closed }
        receiver.decide(expired, allow: true)
        XCTAssertEqual(state, .closed)
        receiver.inviteController()
        var check: String?
        let pair = try await channel(.pair, key: guest, port: port, pin: pin) { check = $0 }
        defer { pair.link.cancel() }
        try await waitForHost { state != .waiting }
        guard case .review(let id, _, let code) = state, check == code else { return XCTFail("Missing review") }
        receiver.decide(id, allow: true)
        _ = try await controllerReply(pair, "paired")
        let control = try await channel(.desktop, key: guest, port: port, pin: pin)
        defer { control.link.cancel() }
        try await control.send(PCMode.control.configuration())
        _ = try await controllerReply(control, "ready")
        _ = try await controllerReply(control, "state")
        try await control.send(PCInput.button(3, true).packet(.control))
        try await waitForHost { received == [.button(3, true)] }
        display.link.cancel()
        try await waitForHost { state == .closed }
        XCTAssertEqual(received, [.button(3, true), .button(3, false), nil])
        let refused = try await channel(.desktop, key: guest, port: port, pin: pin)
        defer { refused.link.cancel() }
        let error = try await controllerReply(refused, "error")
        XCTAssertEqual(error["code"] as? Int, -2)
    }

    func testCompanionNeedsSeparateReviewAndCannotReadFilesOrDisplay() async throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        var state = MacCompanionState.closed, displayed = false, trusted = true
        let picture = try SyntheticDesktop(compact: true).capture()
        let (receiver, files, key, port, pin) = try await fixture(folder: folder, display: true,
            capture: { picture }, input: { if $0 != nil { XCTFail("Unexpected input") } },
            controllerSize: { trusted ? (128, 64) : nil }, observe: { event in
                if case .companion(let next) = event { state = next }
                if case .metrics(let metrics) = event { displayed = metrics.firstAckMS != nil }
            })
        defer { receiver.stop() }
        let guest = Curve25519.Signing.PrivateKey()
        let display = try await startDisplay(key, port, pin) {
            receiver.inviteController()
            XCTAssertEqual(state, .closed)
        }
        defer { display.link.cancel() }
        try await waitForHost { displayed }

        func denied(_ identity: Curve25519.Signing.PrivateKey) async throws {
            let pair = try await channel(.pair, key: identity, port: port, pin: pin)
            defer { pair.link.cancel() }
            _ = try await controllerReply(pair, "denied")
        }
        func request() async throws -> (PCStream, UUID) {
            receiver.inviteController()
            XCTAssertEqual(state, .waiting)
            try await denied(key)
            var check: String?
            let pair = try await channel(.pair, key: guest, port: port, pin: pin) { check = $0 }
            try await waitForHost { state != .waiting }
            guard case .review(let id, let name, let code) = state, code == check, name == "Handy Loopback" else {
                pair.link.cancel()
                throw OfficeWire.Failure.invalidIdentity
            }
            return (pair, id)
        }
        try await denied(guest)
        let (first, staleID) = try await request()
        receiver.revokeController()
        first.link.cancel()
        let (second, secondID) = try await request()
        defer { second.link.cancel() }
        receiver.decide(staleID, allow: true)
        guard case .review(let pending, _, _) = state, pending == secondID else { return XCTFail("Stale grant") }
        trusted = false
        receiver.decide(secondID, allow: true)
        _ = try await controllerReply(second, "denied")
        try await waitForHost { state == .closed }
        trusted = true
        let (pair, id) = try await request()
        defer { pair.link.cancel() }
        receiver.decide(id, allow: true)
        _ = try await controllerReply(pair, "paired")
        try await denied(Curve25519.Signing.PrivateKey())
        let (side, _) = try await authenticated(.splitInput, key: guest, port: port, pin: pin,
                                                 session: String(repeating: "A", count: 43))
        defer { side.link.cancel() }
        let rejected = try await controllerReply(side, "error")
        XCTAssertEqual(rejected["code"] as? Int, -2)
        for codec in [PCChannel.files, .clipboard, .splitDesktop, .desktop] {
            let other = try await channel(codec, key: guest, port: port, pin: pin)
            defer { other.link.cancel() }
            if codec == .desktop { try await other.send(PCMode.view.configuration()) }
            let error = try await controllerReply(other, "error")
            XCTAssertEqual(error["code"] as? Int, codec == .desktop ? -1 : -2)
        }
        let listing = try await files.list()
        XCTAssertTrue(listing.entries.isEmpty)
        try await waitForHost { state == .approved }
        try await display.message(["type": "stop"])
        try await waitForHost { state == .closed }
        let expired = try await channel(.desktop, key: guest, port: port, pin: pin)
        defer { expired.link.cancel() }
        let refusal = try await controllerReply(expired, "error")
        XCTAssertEqual(refusal["code"] as? Int, -2)
    }

    func testCompanionDragAndSharedKeySurviveDisconnectAndRevocation() async throws {
        var received = [PCInput?](), state = MacCompanionState.closed, displayed = false
        let picture = try SyntheticDesktop(compact: true).capture()
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true,
            capture: { picture }, input: { if displayed { received.append($0) } }, observe: { event in
                if case .companion(let next) = event { state = next }
                if case .metrics(let metrics) = event { displayed = metrics.firstAckMS != nil }
            })
        defer { receiver.stop() }
        let display = try await startDisplay(key, port, pin)
        defer { display.link.cancel() }
        try await waitForHost { displayed }
        let guest = Curve25519.Signing.PrivateKey()
        receiver.inviteController()
        var check: String?
        let pair = try await channel(.pair, key: guest, port: port, pin: pin) { check = $0 }
        defer { pair.link.cancel() }
        try await waitForHost { state != .waiting }
        guard case .review(let id, _, let code) = state, check == code else { return XCTFail("Missing review") }
        receiver.decide(id, allow: true)
        _ = try await controllerReply(pair, "paired")
        try await display.send(PCInput.key(17, true).packet(.desktop))
        try await waitForHost { received.last == .some(.key(17, true)) }

        func connect() async throws -> PCStream {
            let link = try await channel(.desktop, key: guest, port: port, pin: pin)
            try await link.send(PCMode.control.configuration())
            let ready = try await controllerReply(link, "ready")
            XCTAssertEqual(ready["capabilities"] as? [String], ["input"])
            let info = try await controllerReply(link, "state")
            XCTAssertEqual(info["display"] as? Bool, false)
            XCTAssertEqual(state, .connected)
            return link
        }
        let first = try await connect()
        try await first.send(PCInput.key(0x11d, true).packet(.control))
        try await first.send(PCInput.button(1, true).packet(.control))
        try await waitForHost { received.last == .some(.button(1, true)) }
        try await display.send(PCInput.move(1, 2).packet(.desktop))
        try await display.send(PCInput.text("主").packet(.desktop))
        try await waitForHost { received.last == .some(.text("主")) }
        first.link.cancel()
        try await waitForHost { state == .approved }
        XCTAssertEqual(received, [.key(17, true), .button(1, true), .text("主"), .button(1, false)])
        let second = try await connect()
        defer { second.link.cancel() }
        try await second.send(PCInput.key(65, true).packet(.control))
        try await waitForHost { received.last == .some(.key(65, true)) }
        receiver.revokeController()
        XCTAssertEqual(state, .closed)
        let revoked = try await channel(.desktop, key: guest, port: port, pin: pin)
        defer { revoked.link.cancel() }
        let error = try await controllerReply(revoked, "error")
        XCTAssertEqual(error["code"] as? Int, -2)
        try await display.send(PCInput.key(17, false).packet(.desktop))
        try await display.send(PCInput.move(1, 2).packet(.desktop))
        try await waitForHost { received.last == .some(.move(1, 2)) }
        XCTAssertEqual(received.suffix(4), [.key(65, true), .key(65, false), .key(17, false), .move(1, 2)])
        XCTAssertFalse(received.contains(nil))
    }

    func testControllerRejectsDisplayConfigInvalidGeometryAndFakeFrameACK() async throws {
        var size: (Int, Int)? = (128, 64)
        var sessions = 0
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: false,
            input: { if $0 != nil { XCTFail("Unexpected input") } }, controllerSize: { size },
            observe: { if case .controlling = $0 { sessions += 1 } })
        defer { receiver.stop() }
        let fields = try PCMode.control.configuration().dropFirst(5)
        let config = try XCTUnwrap(JSONSerialization.jsonObject(with: fields) as? [String: Any])
        func rejected(_ message: [String: Any], code: Int) async throws {
            let connection = try await channel(.desktop, key: key, port: port, pin: pin)
            defer { connection.link.cancel() }
            try await connection.message(message)
            let reply = try await controllerReply(connection, "error")
            XCTAssertEqual(reply["code"] as? Int, code)
        }
        for update: [String: Any] in [["display": true], ["adapt": true], ["display_target": "viewport"],
                                      ["role": "display", "display": true], ["role": "unknown"],
                                      ["width": 4097], ["video_scale": "compact"], ["rate_kbps": 0]] {
            try await rejected(config.merging(update) { _, new in new }, code: -1)
        }
        for invalid: (Int, Int)? in [nil, (0, 64), (128, -1), (4096, 4096), (Int.max, 1)] {
            size = invalid
            try await rejected(config, code: -6)
        }
        XCTAssertEqual(sessions, 0)
        size = (128, 64)
        let active = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { active.link.cancel() }
        try await active.message(config)
        _ = try await controllerReply(active, "ready")
        _ = try await controllerReply(active, "state")
        try await active.message(["type": "ack", "sequence": 1])
        let error = try await controllerReply(active, "error")
        XCTAssertEqual(error["code"] as? Int, -1)
        XCTAssertEqual(sessions, 1)
    }

    func testControllerSharesOnlyFilesAndReleasesOnAbruptDisconnect() async throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        var captures = 0, received = [PCInput?]()
        let down = expectation(description: "Held mouse button")
        let release = expectation(description: "Released on abrupt controller disconnect")
        let (receiver, files, key, port, pin) = try await fixture(folder: folder, display: true, capture: {
            captures += 1
            return try SyntheticDesktop(compact: true).capture()
        }, input: { event in
            if event == .button(1, true) { received.append(event); down.fulfill() }
            else if event == nil, received.count == 1 { received.append(nil); release.fulfill() }
        })
        defer { receiver.stop() }
        let control = try await channel(.desktop, key: key, port: port, pin: pin)
        try await control.send(PCMode.control.configuration())
        let ready = try await controllerReply(control, "ready")
        XCTAssertEqual(ready["capabilities"] as? [String], ["input", "files-v1", "files-v2"])
        _ = try await controllerReply(control, "state")
        try await control.send(PCInput.button(1, true).packet(.control))
        await fulfillment(of: [down], timeout: 2)
        for (identity, error) in [(key, -3), (Curve25519.Signing.PrivateKey(), -2)] {
            let other = try await channel(.desktop, key: identity, port: port, pin: pin)
            defer { other.link.cancel() }
            let denied = try await controllerReply(other, "error")
            XCTAssertEqual(denied["code"] as? Int, error)
        }
        let listing = try await files.list()
        XCTAssertTrue(listing.entries.isEmpty)
        XCTAssertEqual(captures, 0)
        XCTAssertEqual(received, [.button(1, true)])
        control.link.cancel()
        await fulfillment(of: [release], timeout: 3)
        XCTAssertEqual(received, [.button(1, true), nil])
        let display = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { display.link.cancel() }
        try await display.send(PCMode.view.configuration())
        _ = try await controllerReply(display, "ready")
        let state = try await controllerReply(display, "state")
        XCTAssertEqual(state["display"] as? Bool, true)
        let header = try OfficeWire.header(await display.read(5, timeout: 3))
        XCTAssertEqual(header.kind, .visual)
        XCTAssertEqual(captures, 1)
    }

    func testControllerPongRenewsWatchdogThenSilenceReleasesHeldKey() async throws {
        var held = false
        let release = expectation(description: "Silent controller released")
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: false, input: { value in
            if value == .key(65, true) { held = true }
            if value == nil, held { held = false; release.fulfill() }
        })
        defer { receiver.stop() }
        let link = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { link.link.cancel() }
        try await link.send(PCMode.control.configuration())
        _ = try await controllerReply(link, "ready")
        _ = try await controllerReply(link, "state")
        try await link.send(PCInput.key(65, true).packet(.control))
        _ = try await controllerReply(link, "ping", timeout: 6)
        XCTAssertTrue(held)
        let start = ProcessInfo.processInfo.systemUptime
        try await link.send(OfficeWire.pong())
        await fulfillment(of: [release], timeout: 20)
        XCTAssertGreaterThanOrEqual(ProcessInfo.processInfo.systemUptime - start, 14.5)
        XCTAssertFalse(held)
    }

    func testAndroidPCVideoBaseFailureAfterAckResetsWithAnIndependentDesktop() async throws {
        // A PC display on Android RC3 can present and ACK H1, but still fail to read
        // its Surface when the first bitmap patch arrives. No patch ACK will follow.
        let picture = try MacTestPicture.draw(1280, 720)
        var recognized = [PCDeviceKind]()
        let (host, _, key, port, pin) = try await fixture(folder: nil, display: true, cadence: .smooth,
            deviceKind: .pro, recognized: { _, kind, _ in recognized.append(kind) }, capture: { picture })
        defer { host.stop() }
        let (stream, _) = try await authenticated(.splitDesktop, key: key, port: port, pin: pin,
                                                   dictionary: true, hints: true)
        defer { stream.link.cancel() }
        try await stream.message(["type": "config", "role": "display", "display": true, "input": false,
            "width": 1920, "height": 1080, "adapt": false, "strategy": "video", "video": true,
            "rate_kbps": 4096, "tile_codec": "dict-v1", "device_kind": "android"])
        let ready = try await controllerReply(stream, "ready")
        XCTAssertEqual(ready["platform"] as? String, "macos")
        XCTAssertEqual(ready["codec"] as? String, "adaptive-v4")
        XCTAssertEqual(ready["capabilities"] as? [String], ["reconfigure", "display-pause-v1", "h264", "display-phase-v1", "desktop-end-v1"])
        XCTAssertEqual(ready["fps_limit"] as? Int, 60)
        XCTAssertEqual(ready["device_kind"] as? String, "pro")
        _ = try await controllerReply(stream, "state")
        XCTAssertEqual(recognized, [.android])
        let video = try OfficeWire.header(await stream.read(5, timeout: 3))
        XCTAssertEqual(video.kind, .h264)
        let data = try await stream.read(video.payloadBytes, timeout: 3)
        XCTAssertEqual(try PCDecoder(dictionary: true).decode(video.kind, data)?.sequence, 1)
        // An optional malformed timing hint must never swallow the ACK itself.
        try await stream.message(["type": "ack", "sequence": 1, "refresh_us": "unavailable"])
        var expected: UInt32 = 2
        for _ in 0..<(2 * MacFrameWindow.maxFrames + 2) {
            let header = try OfficeWire.header(await stream.read(5, timeout: 3))
            let body = try await stream.read(header.payloadBytes, timeout: 3)
            if header.kind == .json {
                let ping = try XCTUnwrap(JSONSerialization.jsonObject(with: body) as? [String: Any])
                XCTAssertEqual(ping["type"] as? String, "ping")
                try await stream.message(["type": "pong"])
                continue
            }
            if header.kind == .tiles {
                XCTAssertGreaterThan(header.payloadBytes + 5, 24)
                if expected == 2 { try await stream.message(["type": "video_error"]) }
                expected &+= 1
                continue
            }
            XCTAssertGreaterThan(expected, 2)
            XCTAssertEqual(header.kind, .visual)
            let empty = PCDecoder(dictionary: true)
            let fresh = try XCTUnwrap(empty.decode(header.kind, body))
            XCTAssertEqual(fresh.sequence, expected)
            XCTAssertEqual(fresh.image.width, 1280)
            XCTAssertEqual(fresh.image.height, 720)
            try await stream.message(["type": "ack", "sequence": expected])
            try await stream.message(["type": "stop"])
            return
        }
        XCTFail("An unacknowledged patch must not block the recovery picture")
    }

    func testSmoothDisplayWakesOnlyAfterApprovalAndFirstAcknowledgement() async throws {
        var step = 1, captures = 0
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, cadence: .smooth,
            capture: { captures += 1; return try MacTestPicture.sample(step) })
        defer { receiver.stop() }
        receiver.displayChanged()
        XCTAssertEqual(captures, 0)
        let (display, _) = try await authenticated(.splitDesktop, key: key, port: port, pin: pin)
        defer { display.link.cancel() }
        try await display.send(PCMode.view.configuration(.auto, split: true))
        let ready = try await controllerReply(display, "ready")
        XCTAssertEqual(ready["fps_limit"] as? Int, 60)
        _ = try await controllerReply(display, "state")
        let decoder = PCDecoder()
        for sequence in 1...2 {
            let header = try OfficeWire.header(await display.read(5, timeout: 3))
            let body = try await display.read(header.payloadBytes, timeout: 3)
            let frame = try XCTUnwrap(decoder.decode(header.kind, body))
            XCTAssertEqual(Int(frame.sequence), sequence)
            if sequence == 1 {
                step = 2
                for _ in 0..<120 { receiver.displayChanged() }
                try await Task.sleep(nanoseconds: 50_000_000)
                XCTAssertEqual(captures, 1, "Source changes must not bypass the initial display ACK")
            }
            try await display.message(["type": "ack", "sequence": sequence])
        }
        receiver.stop()
        let stopped = captures
        receiver.displayChanged()
        try await Task.sleep(nanoseconds: 25_000_000)
        XCTAssertEqual(captures, stopped)
    }

    func testPausedWireHasOnlyHeartbeatThenFreshBaseEvenWithoutLastAck() async throws {
        var step = 1, captures = 0
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, capture: {
            captures += 1
            return try MacTestPicture.sample(step)
        })
        defer { receiver.stop() }
        let (display, _) = try await authenticated(.desktop, key: key, port: port, pin: pin)
        defer { display.link.cancel() }
        try await display.send(PCMode.view.configuration())
        let ready = try await controllerReply(display, "ready")
        XCTAssertTrue((ready["capabilities"] as? [String])?.contains(PCDisplayPause.capability) == true)
        _ = try await controllerReply(display, "state")
        func independentFrame() async throws -> PCFrame {
            let header = try OfficeWire.header(await display.read(5, timeout: 3))
            XCTAssertEqual(header.kind, .visual)
            let data = try await display.read(header.payloadBytes, timeout: 3)
            return try XCTUnwrap(PCDecoder().decode(header.kind, data))
        }
        let first = try await independentFrame()
        try await display.send(PCDisplayPause.packet(true))
        let paused = try await controllerReply(display, "display_paused")
        XCTAssertEqual(paused["paused"] as? Bool, true)
        step = 2
        let before = captures
        receiver.displayChanged()
        // Read the very next two packets. A single media byte before the ping
        // would fail the framing or the strict JSON check.
        for _ in 0..<2 {
            _ = try await controllerReply(display, "ping", timeout: 5)
            try await display.message(["type": "pong"])
        }
        XCTAssertEqual(captures, before)
        try await display.send(PCDisplayPause.packet(false))
        let resumed = try await controllerReply(display, "display_paused")
        XCTAssertEqual(resumed["paused"] as? Bool, false)
        let next = try await independentFrame()
        XCTAssertEqual(next.sequence, first.sequence &+ 1)
        try await display.message(["type": "ack", "sequence": next.sequence])
        XCTAssertGreaterThan(captures, before)
        try await display.message(["type": "display_pause", "paused": 1])
        _ = try await controllerReply(display, "error")
    }

    func testLiveBudgetCoalescesBeforeAckWithoutChangingViewGrantOrCanvas() async throws {
        var step = 1
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true,
            capture: { try MacTestPicture.sample(step) })
        defer { receiver.stop() }
        let (display, _) = try await authenticated(.splitDesktop, key: key, port: port, pin: pin)
        defer { display.link.cancel() }
        try await display.send(PCMode.view.configuration(split: true))
        let ready = try await controllerReply(display, "ready")
        let capabilities = try XCTUnwrap(ready["capabilities"] as? [String])
        XCTAssertEqual(capabilities, ["reconfigure", "display-pause-v1", "desktop-end-v1"])
        _ = try await controllerReply(display, "state")
        let decoder = PCDecoder()
        func frame(_ expected: OfficeWire.Kind) async throws -> PCFrame {
            let header = try OfficeWire.header(await display.read(5, timeout: 3))
            XCTAssertEqual(header.kind, expected)
            let body = try await display.read(header.payloadBytes, timeout: 3)
            return try XCTUnwrap(decoder.decode(header.kind, body))
        }
        let first = try await frame(.visual)
        try await display.send(PCMode.view.configuration(.video, rate: .kbps1024))
        try await display.send(PCMode.view.configuration(.video, rate: .kbps512))
        step = 2
        try await display.message(["type": "ack", "sequence": 1])
        let status = try await controllerReply(display, "status")
        XCTAssertEqual(status["rate_kbps"] as? Int, 512)
        XCTAssertEqual(status["strategy"] as? String, "office")
        XCTAssertEqual(status["role"] as? String, "display")
        XCTAssertEqual(status["width"] as? Int, first.image.width)
        XCTAssertEqual(status["height"] as? Int, first.image.height)
        let next = try await frame(.tiles)
        XCTAssertEqual(next.sequence, 2)
        XCTAssertEqual(try MacTestPicture.rgba(next.image), try MacTestPicture.rgba(MacTestPicture.sample(2).image))
        // Neither an increased budget nor the original display key grants input.
        try await display.send(PCMode.desktop.configuration(rate: .kbps2048, split: true))
        _ = try await controllerReply(display, "error")
    }

    func testLiveStrategySwitchesDoNotRenegotiateInputOrResetTheCanvas() async throws {
        let initial = try SyntheticDesktop(compact: true).capture()
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, cadence: .smooth,
            capture: { initial })
        defer { receiver.stop() }
        var latest: PCMetrics?, features: PCFeatures?, first: PCFrame?
        let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                  mode: .view, pair: false, strategy: .auto, split: true) { event in
            switch event {
            case .features(let value): features = value
            case .frame(let frame): if first == nil { first = frame }
            case .metrics(let metrics): latest = metrics
            case .closed(let reason): XCTFail(reason)
            default: break
            }
        }
        XCTAssertFalse(client.requestDisplayStrategy(.office))
        client.start()
        defer { client.stop() }
        try await waitForHost { first != nil }
        XCTAssertTrue(try XCTUnwrap(features).canChangeStrategy)
        XCTAssertFalse(try XCTUnwrap(features).input)
        for next in [PCStrategy.office, .video, .auto] {
            XCTAssertTrue(client.requestDisplayStrategy(next))
            XCTAssertFalse(client.requestDisplayStrategy(next))
            try await waitForHost { latest?.reportedStrategy == next }
            XCTAssertEqual(latest?.requestedStrategy, next)
            XCTAssertEqual(latest?.reportedRate, .kbps4096)
        }
        XCTAssertTrue(client.requestDisplayRate(.kbps512))
        try await waitForHost { latest?.reportedRate == .kbps512 }
        XCTAssertEqual(latest?.reportedStrategy, .office)
        XCTAssertFalse(client.requestDisplayStrategy(.video))
        XCTAssertTrue(client.requestDisplayRate(.kbps2048))
        try await waitForHost { latest?.reportedRate == .kbps2048 }
        XCTAssertEqual(latest?.reportedStrategy, .auto)
        XCTAssertFalse(try XCTUnwrap(features).input)
        client.stop()
        XCTAssertFalse(client.requestDisplayStrategy(.office))
    }

    func testAppleSplitViewerTimesIndirectPointerAndTypingAtTheAcceptedFrame() async throws {
        let synthetic = SyntheticDesktop(compact: true)
        var received = [PCInput](), hostReady = false
        var hostRate: PCDisplayRate?
        // Freeze the automatic test ticker until input to distinguish a
        // reconfiguration from an unrelated frame already on the wire.
        let initial = try synthetic.capture()
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true,
            capture: { received.isEmpty ? initial : try synthetic.capture() }, input: { value in
                if let value { received.append(value) }
                synthetic.apply(value)
            }, observe: { event in
                if case .metrics(let stats) = event, stats.firstAckMS != nil {
                    hostReady = true
                    hostRate = stats.displayRate
                }
            })
        defer { receiver.stop() }
        var last: PCMetrics?, features: PCFeatures?, newest: PCFrame?
        let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                  mode: .desktop, pair: false, split: true) { event in
            switch event {
            case .features(let value): features = value
            case .frame(let frame): newest = frame
            case .metrics(let metrics): last = metrics
            case .closed(let reason): XCTFail(reason)
            default: break
            }
        }
        client.start()
        defer { client.stop() }
        try await waitForHost { hostReady && newest != nil }
        XCTAssertTrue(try XCTUnwrap(features).splitInput)
        XCTAssertEqual(features?.canReconfigure, true)
        XCTAssertEqual(hostRate, .kbps4096)
        XCTAssertTrue(client.requestDisplayRate(.kbps1024))
        try await waitForHost { last?.reportedRate == .kbps1024 }
        XCTAssertEqual(last?.requestedRate, .kbps1024)
        XCTAssertEqual(hostRate, .kbps1024)
        XCTAssertEqual(newest?.sequence, 1)
        let bounds = CGRect(x: 0, y: 0, width: 256, height: 128)
        var mouse = try XCTUnwrap(PCHardwarePointer(surface: .desktop(width: 128, height: 64), bounds: bounds))
        let point = CGPoint(x: 160, y: 80)
        mouse.hover(at: point).forEach(client.input)
        mouse.press(mask: 2, at: point).forEach(client.input)
        mouse.release(at: point).forEach(client.input)
        mouse.beginScroll(at: point, continuous: true)
        mouse.scroll(dx: 0, dy: -24).forEach(client.input)
        mouse.endScroll()
        client.input(.text("输入🙂"))
        try await waitForHost { last?.feedback.count == 3 }
        XCTAssertEqual(received, [.move(80, 40), .click(80, 40, 3, true), .click(80, 40, 3, false),
                                  .scrollAt(x: 80, y: 40, vertical: -120, horizontal: 0), .text("输入🙂")])
        let measured = try XCTUnwrap(last)
        XCTAssertGreaterThan(measured.presentation.accepted, 1)
        XCTAssertNil(measured.feedback[.left])
        for action in [PCInputFeedback.Action.right, .scroll, .typing] {
            XCTAssertGreaterThan(try XCTUnwrap(measured.feedback[action]), 0)
        }
        XCTAssertEqual(newest?.x, 80)
        XCTAssertEqual(newest?.y, 40)
        // Local transport can legitimately round to zero. Never synthesize RTT from an ACK.
        try await waitForHost { (last?.transport.reports ?? 0) >= 2 }
        for ms in [last?.transport.primaryMS, last?.transport.inputMS].compactMap({ $0 }) {
            XCTAssertTrue(ms.isFinite && ms > 0)
        }
    }

    func testMacReceivesAtomicAndRelativeWheelInOrder() async throws {
        let pattern = SyntheticDesktop(compact: true)
        var inputs = [PCInput]()
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true,
            capture: { try pattern.capture() }, input: { input in
                if let input { inputs.append(input) }
                pattern.apply(input)
            })
        defer { receiver.stop() }
        let transport = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { transport.link.cancel() }
        try await transport.send(OfficeWire.displayConfiguration(rateKbps: 4096))
        for kind in ["ready", "state"] {
            let data = try await transport.json(timeout: 3)
            let message = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
            XCTAssertEqual(message["type"] as? String, kind)
        }
        let decoder = PCDecoder()
        for sequence in 1...2 {
            let header = try OfficeWire.header(await transport.read(5, timeout: 3))
            let body = try await transport.read(header.payloadBytes, timeout: 3)
            let frame = try XCTUnwrap(decoder.decode(header.kind, body))
            if sequence == 1 {
                try await transport.message(["type": "pointer_wheel", "x": 83, "y": 42,
                                             "vertical": -120, "horizontal": 0])
                try await transport.message(["type": "wheel", "vertical": 0, "horizontal": 240])
            } else {
                XCTAssertEqual([frame.x, frame.y], [83, 42])
                XCTAssertEqual(inputs, [.scrollAt(x: 83, y: 42, vertical: -120, horizontal: 0), .scroll(0, 240)])
            }
            try await transport.message(["type": "ack", "sequence": sequence])
        }
        try await transport.message(["type": "stop"])
    }

    func testShortTouchScrollAndReverseReachDecodedPixelsOverSplitLink() async throws {
        // The desktop is synthetic. Sample a bright stripe in the decoded
        // picture, not the ACK, metadata, cursor or a frame counter.
        let positions = [0, 40, 60, 50]
        var pictures: [Int: HostPicture] = [:]
        for offset in positions {
            pictures[offset] = try MacTestPicture.draw(320, 240) { canvas in
                canvas.setFillColor(gray: 1, alpha: 1)
                canvas.fill(CGRect(x: 100, y: 50 + offset, width: 120, height: 8))
            }
        }
        for cadence in [MacStreamCadence.standard, .smooth] {
            var offset = 0, ready = false, arrivals: [PCInput] = []
            var frames = [(position: Int, at: TimeInterval)]()
            var atHost: TimeInterval = 0, sampled: TimeInterval = 0
            var dirty = false
            func time() -> TimeInterval { ProcessInfo.processInfo.systemUptime }
            let (host, _, key, port, pin) = try await fixture(folder: nil, display: true, cadence: cadence,
                capture: {
                    if dirty { sampled = time(); dirty = false }
                    return try XCTUnwrap(pictures[offset])
                }, input: { input in
                    guard let input else { return }
                    guard case .scrollAt(140, 90, let v, 0) = input else { return XCTFail("Unexpected input") }
                    atHost = time()
                    arrivals.append(input)
                    offset += v
                    dirty = true
                }, observe: {
                    if case .metrics(let m) = $0 { ready = m.firstAckMS != nil }
                })
            defer { host.stop() }
            var features: PCFeatures?
            let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                      mode: .desktop, pair: false, split: true, autoReconnect: false) { event in
                switch event {
                case .features(let value): features = value
                case .frame(let frame):
                    let delivered = time()
                    guard frame.image.width == 320, frame.image.height == 240,
                          let rgba = try? MacTestPicture.rgba(frame.image) else { return XCTFail("Invalid picture") }
                    let hits = positions.filter { rgba[((54 + $0) * 320 + 140) * 4] > 200 }
                    guard hits.count == 1 else { return XCTFail("Missing or ambiguous stripe") }
                    if frames.last?.position != hits[0] { frames.append((hits[0], delivered)) }
                case .closed(let reason): XCTFail(reason)
                default: break
                }
            }
            client.start()
            defer { client.stop() }
            try await waitForHost { ready && frames.first?.position == 0 }
            XCTAssertTrue(try XCTUnwrap(features).splitInput)
            let fine = PCScrollMode.automatic.usesFineDeltas(macOS: features?.macOS)
            XCTAssertTrue(fine)
            var gesture = PCTouchGesture(surface: .desktop(width: 320, height: 240),
                                         bounds: CGRect(x: 0, y: 0, width: 320, height: 240),
                                         fineScrolling: fine)
            try await Task.sleep(for: .milliseconds(160))
            for (index, y) in [0, 8, 12, 10, 0].enumerated() {
                let points = [CGPoint(x: 100, y: 90 + y), CGPoint(x: 180, y: 90 + y)]
                let events = gesture.sample(points, at: Double(index) / 60, ending: index == 4)
                if index == 0 { XCTAssertTrue(events.isEmpty); continue }
                XCTAssertEqual(events.count, 1)
                let sent = time()
                events.forEach(client.input)
                try await waitForHost { frames.count > index }
                let shown = try XCTUnwrap(frames.last)
                XCTAssertEqual(shown.position, y * 5)
                XCTAssertEqual(arrivals.count, index)
                XCTAssertTrue(sent <= atHost && atHost <= sampled && sampled <= shown.at)
                func ms(_ dt: Double) -> String { String(format: "%.2f", dt * 1000) }
                print("wheel-loopback fps_limit=\(cadence.rawValue) step=\(index) send_to_host_ms=\(ms(atHost - sent)) " +
                      "host_to_sample_ms=\(ms(sampled - atHost)) send_to_decoded_ms=\(ms(shown.at - sent))")
            }
            XCTAssertEqual(frames.map(\.position), [0, 40, 60, 50, 0])
        }
    }

    func testFineWheelValuesStayOrderedAcrossReversals() async throws {
        let pattern = SyntheticDesktop(compact: true)
        var inputs = [PCInput]()
        var displayed = false
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true,
            capture: { try pattern.capture() }, input: { input in
                if let input { inputs.append(input) }
            }, observe: { event in
                if case .metrics(let m) = event { displayed = m.firstAckMS != nil }
            })
        defer { receiver.stop() }
        let link = try await startDisplay(key, port, pin)
        defer { link.link.cancel() }
        try await waitForHost { displayed }
        let path = [40] + Array(repeating: 10, count: 52) + Array(repeating: -10, count: 56)
        let relative: [PCInput] = path.map { .scroll($0, 0) }
        let anchored: [PCInput] = [1, 2, 3, -2, -3, -1].map {
            .scrollAt(x: 83, y: 42, vertical: 0, horizontal: $0)
        }
        let expected = relative + anchored + [.move(12, 16)]
        for event in expected { try await link.send(event.packet(.desktop)) }
        try await waitForHost { inputs.last == .move(12, 16) }
        XCTAssertEqual(inputs, expected)
        try await link.message(["type": "stop"])
    }

    func testWeakPreviewKeepsInputLiveAndSamplesOnlyTheLatestCursor() async throws {
        let image = try MacTestPicture.texture(1920, 1080).image
        var cursor = CGPoint(x: 0, y: 0), captures = 0, reads = 0, events = [PCInput]()
        var sent: MacHostMetrics?
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, readCursor: {
            reads += 1
            return HostCursor(width: image.width, height: image.height, position: cursor)
        }, capture: {
            captures += 1
            return HostPicture(image: image, cursor: cursor)
        }, input: { event in
            guard let event else { return }
            events.append(event)
            if case let .move(x, y) = event { cursor = CGPoint(x: x, y: y) }
        }, observe: { event in
            if case .metrics(let value) = event { sent = value }
        })
        defer { receiver.stop() }
        let stream = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { stream.link.cancel() }
        try await stream.send(PCMode.desktop.configuration(.office, rate: .kbps256))
        _ = try await controllerReply(stream, "ready")
        _ = try await controllerReply(stream, "state")
        let header = try OfficeWire.header(await stream.read(5, timeout: 3))
        XCTAssertEqual(header.kind, .visual)
        XCTAssertLessThanOrEqual(header.payloadBytes + 5, 64_000)
        let data = try await stream.read(header.payloadBytes, timeout: 3)
        let decoder = PCDecoder()
        let initial = try XCTUnwrap(decoder.decode(.visual, data))
        let start = ProcessInfo.processInfo.systemUptime
        let batch: [PCInput] = [.move(5, 7), .key(65, true), .key(65, false), .text("联调"), .move(1919, 1079)]
        for event in batch { try await stream.send(event.packet(.desktop)) }
        try await waitForHost { events == batch }
        try await Task.sleep(nanoseconds: 85_000_000)
        XCTAssertEqual(captures, 1)
        XCTAssertEqual(reads, 0)
        let ack = ProcessInfo.processInfo.systemUptime
        try await stream.message(["type": "ack", "sequence": 1])
        let next = try OfficeWire.header(await stream.read(5, timeout: 4))
        let body = try await stream.read(next.payloadBytes, timeout: 3)
        let elapsed = ProcessInfo.processInfo.systemUptime - start
        XCTAssertEqual(next.kind, .tiles)
        XCTAssertEqual(next.payloadBytes + 5, 24)
        let moved = try XCTUnwrap(decoder.decode(.tiles, body))
        XCTAssertEqual(moved.sequence, 2)
        XCTAssertEqual([moved.x, moved.y], [1919, 1079])
        XCTAssertTrue(moved.image === initial.image)
        XCTAssertLessThan(elapsed, 0.75, "Cursor waited for the whole JPEG charge")
        XCTAssertEqual(captures, 1, "Pointer feedback should not require a second desktop capture")
        XCTAssertEqual(reads, 1)
        XCTAssertEqual(sent?.earlyCursorFrames, 1)
        XCTAssertEqual(sent?.mediaBytes, header.payloadBytes + 5 + 24)
        let afterAck = ProcessInfo.processInfo.systemUptime - ack
        for value in [PCInput.move(0, 2), .move(3, 4)] { try await stream.send(value.packet(.desktop)) }
        try await waitForHost { events.count == 7 }
        try await Task.sleep(nanoseconds: 85_000_000)
        XCTAssertEqual(reads, 1, "Only one early cursor may be awaiting presentation")
        try await stream.message(["type": "ack", "sequence": 2])
        let last = try OfficeWire.header(await stream.read(5, timeout: 3))
        let finalData = try await stream.read(last.payloadBytes, timeout: 3)
        XCTAssertEqual(last.kind, .tiles)
        XCTAssertEqual(last.payloadBytes, 19)
        let final = try XCTUnwrap(decoder.decode(.tiles, finalData))
        XCTAssertEqual(final.sequence, 3)
        XCTAssertEqual([final.x, final.y], [3, 4])
        XCTAssertTrue(final.image === initial.image)
        XCTAssertEqual(captures, 1)
        try await stream.message(["type": "ack", "sequence": 3])
        try await stream.message(["type": "stop"])
        print("Synthetic preview TLS 256 kbps: first body to latest cursor \(elapsed) s, after ACK \(afterAck) s")
    }

    func testEarlyEditAfterTypingWaitsForPresentationAndKeepsTheNextCapturePaced() async throws {
        let base = try MacTestPicture.texture(1920, 1080)
        let edit = try MacTestPicture.texture(1920, 1080, edited: true)
        var captures = 0, typed = false
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, readCursor: {
            HostCursor(width: 1920, height: 1080, position: base.cursor)
        }, capture: {
            captures += 1
            return typed ? edit : base
        }, input: { value in
            if case .text("预览") = value { typed = true }
        })
        defer { receiver.stop() }
        let stream = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { stream.link.cancel() }
        try await stream.send(PCMode.desktop.configuration(.office, rate: .kbps256))
        _ = try await controllerReply(stream, "ready")
        _ = try await controllerReply(stream, "state")
        let header = try OfficeWire.header(await stream.read(5, timeout: 3))
        XCTAssertEqual(header.kind, .visual)
        let decoder = PCDecoder()
        let data = try await stream.read(header.payloadBytes, timeout: 3)
        let original = try XCTUnwrap(decoder.decode(.visual, data))
        let start = ProcessInfo.processInfo.systemUptime
        try await stream.send(PCInput.text("预览").packet(.desktop))
        try await waitForHost { typed }
        try await Task.sleep(nanoseconds: 90_000_000)
        XCTAssertEqual(captures, 1, "The preview has not been acknowledged yet")
        try await stream.message(["type": "ack", "sequence": 1])
        let next = try OfficeWire.header(await stream.read(5, timeout: 3))
        let body = try await stream.read(next.payloadBytes, timeout: 3)
        let elapsed = ProcessInfo.processInfo.systemUptime - start
        XCTAssertEqual(next.kind, .tiles)
        XCTAssertTrue((40...3200).contains(next.payloadBytes + 5))
        let frame = try XCTUnwrap(decoder.decode(.tiles, body))
        XCTAssertEqual(frame.sequence, 2)
        XCTAssertFalse(original.image === frame.image)
        XCTAssertEqual(captures, 2)
        XCTAssertLessThan(elapsed, 0.75, "A small edit should not wait for the full JPEG charge")
        try await stream.message(["type": "ack", "sequence": 2])
        try await Task.sleep(nanoseconds: 200_000_000)
        XCTAssertEqual(captures, 2, "The remaining JPEG wait was lost")
        try await waitForHost { captures >= 3 }
        let resumed = ProcessInfo.processInfo.systemUptime - start
        XCTAssertGreaterThan(resumed, Double(header.payloadBytes + next.payloadBytes + 10) / 32_000 - 0.10)
        try await stream.message(["type": "stop"])
        print("Early edit TLS: \(next.payloadBytes + 5) B, edit \(elapsed) s, next capture \(resumed) s")
    }

    func testEarlyEditBurstThenTwoWayScrollRestoresLatestDocument() async throws {
        let width = 769, height = 641
        let events: [PCInput] = [.text("编辑"), .key(65, true), .key(65, false),
                                .scrollAt(x: 120, y: 85, vertical: 120, horizontal: 0),
                                .text("改"), .scroll(-120, 0), .text("完")]
        var received = [PCInput](), edited = false, shifted = false
        var samples = [(event: Int, start: TimeInterval, elapsed: TimeInterval)]()
        var metrics: MacHostMetrics?
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, capture: {
            let start = ProcessInfo.processInfo.systemUptime
            let picture = try MacTestPicture.document(width, height, edited: edited, shifted: shifted)
            samples.append((received.count, start, ProcessInfo.processInfo.systemUptime - start))
            return picture
        }, input: { input in
            guard let input else { return }
            received.append(input)
            switch input {
            case .text, .key: edited.toggle()
            case .scrollAt: shifted = true
            case .scroll: shifted = false
            default: XCTFail("Unexpected synthetic input")
            }
        }, observe: { if case .metrics(let value) = $0 { metrics = value } })
        defer { receiver.stop() }
        let stream = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { stream.link.cancel() }
        try await stream.send(PCMode.desktop.configuration(.office, rate: .kbps256))
        _ = try await controllerReply(stream, "ready")
        _ = try await controllerReply(stream, "state")
        let decoder = PCDecoder()
        func read(_ sequence: Int) async throws -> (CGImage, Data) {
            let deadline = ContinuousClock.now + .seconds(5)
            while ContinuousClock.now < deadline {
                let header = try OfficeWire.header(await stream.read(5, timeout: 5))
                var data = Data()
                while data.count < header.payloadBytes {
                    data += try await stream.read(min(65536, header.payloadBytes - data.count), timeout: 3)
                }
                if header.kind == .json {
                    let fields = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: String])
                    XCTAssertEqual(fields, ["type": "ping"])
                    try await stream.message(["type": "pong"])
                    continue
                }
                XCTAssertEqual(header.kind, sequence == 1 ? .visual : .tiles)
                let frame = try XCTUnwrap(decoder.decode(header.kind, data))
                XCTAssertEqual(frame.sequence, UInt32(sequence))
                return (frame.image, data)
            }
            throw TransferError.timeout
        }
        func region(_ image: CGImage, x: Int, y: Int) throws -> Data {
            let rect = CGRect(x: x, y: y, width: 64, height: 64)
            return try MacTestPicture.rgba(XCTUnwrap(image.cropping(to: rect)))
        }
        func ack(_ number: Int) async throws { try await stream.message(["type": "ack", "sequence": number]) }
        let (preview, first) = try await read(1)
        let start = ProcessInfo.processInfo.systemUptime
        let previewBytes = first.count + 5
        var earlyBytes = 0
        let final = try MacTestPicture.document(width, height, edited: true)
        let target = try MacTestPicture.rgba(final.image)
        let original = try MacTestPicture.rgba(preview)
        var previous = preview
        for (index, event) in events.enumerated() {
            // Queue each input before acknowledging the last picture. A duplicate ACK
            // must not start another capture while the first changed tile is outstanding.
            try await stream.send(event.packet(.desktop))
            if index == 1 {
                try await ack(1)
                try await waitForHost { received.count == 2 }
                try await Task.sleep(for: .milliseconds(170))
                XCTAssertEqual(samples.count, 2)
            }
            try await ack(index + 1)
            let (image, body) = try await read(index + 2)
            if index < 3 { earlyBytes += body.count + 5 }
            switch event {
            case .scrollAt, .scroll:
                // COPY must move the viewer's existing JPEG pixels, including their
                // approximation, until the static document is repaired losslessly.
                XCTAssertEqual(Array(body[15...16]), [0, 1])
                let before = try region(previous, x: 256, y: 128)
                XCTAssertNotEqual(try region(image, x: 256, y: 128), before)
                XCTAssertEqual(try region(image, x: 256, y: shifted ? 133 : 123), before)
            default:
                XCTAssertEqual(Array(body[15...18]), [0, 0, 0, 1])
                let expected = try MacTestPicture.document(width, height, edited: edited, shifted: shifted)
                XCTAssertEqual(try region(image, x: 0, y: 0), try region(expected.image, x: 0, y: 0))
            }
            if index == 2 || index == events.count - 1 {
                XCTAssertEqual(body.count + 5, 40, "Reuse the first caret tile even after scrolling")
                XCTAssertEqual(Array(body.suffix(8)), [0, 0, 0, 1, 0, 0, 0, 0])
            }
            previous = image
        }
        XCTAssertEqual(received, events)
        XCTAssertEqual(samples.prefix(5).map(\.event), [0, 1, 2, 3, 4])
        let resumed = try XCTUnwrap(samples.first { $0.event == 4 }).start - start
        XCTAssertGreaterThan(resumed, Double(previewBytes + earlyBytes) / 32_000 - 0.1)
        XCTAssertLessThanOrEqual(earlyBytes, min(3200, previewBytes / 8))
        let probes = samples.filter { (1...3).contains($0.event) }
        XCTAssertEqual(probes.count, 3)
        let drawingMS = probes.reduce(0.0) { $0 + $1.elapsed } * 1000
        XCTAssertNotEqual(try MacTestPicture.rgba(previous), target)
        let settled = ProcessInfo.processInfo.systemUptime
        try await ack(events.count + 1)
        var repairBytes = 0, complete = false
        for n in (events.count + 2)...(events.count + 17) {
            let (image, body) = try await read(n)
            if repairBytes == 0 { XCTAssertGreaterThan(ProcessInfo.processInfo.systemUptime - settled, 0.9) }
            XCTAssertEqual(Array(body[15...16]), [0, 0])
            XCTAssertLessThanOrEqual(body.count + 5, 3200)
            repairBytes += body.count + 5
            try await ack(n)
            if try MacTestPicture.rgba(image) == target { complete = true; break }
        }
        XCTAssertTrue(complete)
        XCTAssertLessThanOrEqual(repairBytes, 128_000)
        XCTAssertEqual(try MacTestPicture.rgba(preview), original)
        let sent = try XCTUnwrap(metrics)
        XCTAssertEqual([sent.fullFrames, sent.earlyEditFrames, sent.earlyEditBytes, sent.scrollFrames],
                       [1, 3, earlyBytes, 2])
        try await stream.message(["type": "stop"])
        print("Mixed TLS preview \(previewBytes) B, edits \(earlyBytes) B, repairs \(repairBytes) B, " +
              "first scroll \(resumed) s, \(probes.count) extra synthetic draws \(drawingMS) ms")
    }

    func testEarlyEditResizePausesInputAndResamplesOnlyAfterTheOriginalCharge() async throws {
        let first = try MacTestPicture.texture(1920, 1080)
        let intermediate = try MacTestPicture.draw(640, 480)
        let current = try MacTestPicture.draw(320, 180)
        var captures = 0, resizing = false, inputs = [PCInput]()
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, capture: {
            captures += 1
            return captures == 1 ? first : (captures == 2 ? intermediate : current)
        }, input: { if let value = $0 { inputs.append(value) } }, observe: { event in
            if case .resizing(let flag) = event { resizing = flag }
        })
        defer { receiver.stop() }
        let stream = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { stream.link.cancel() }
        try await stream.send(PCMode.desktop.configuration(.office, rate: .kbps256))
        _ = try await controllerReply(stream, "ready")
        _ = try await controllerReply(stream, "state")
        let header = try OfficeWire.header(await stream.read(5, timeout: 3))
        XCTAssertEqual(header.kind, .visual)
        _ = try await stream.read(header.payloadBytes, timeout: 3)
        let start = ProcessInfo.processInfo.systemUptime
        try await stream.message(["type": "ack", "sequence": 1])
        try await stream.send(PCInput.click(1100, 900, 1, true).packet(.desktop))
        try await waitForHost { resizing }
        XCTAssertLessThan(ProcessInfo.processInfo.systemUptime - start, 0.75)
        XCTAssertEqual(captures, 2)
        XCTAssertEqual(inputs, [.click(1100, 900, 1, true), .button(1, false)])
        try await stream.send(PCInput.text("旧画面").packet(.desktop))
        let state = try await controllerReply(stream, "state")
        XCTAssertEqual(state["width"] as? Int, 320, "The speculative picture is already stale")
        XCTAssertGreaterThan(ProcessInfo.processInfo.systemUptime - start, Double(header.payloadBytes + 5) / 32_000 - 0.1)
        let next = try OfficeWire.header(await stream.read(5, timeout: 3))
        XCTAssertEqual(next.kind, .visual)
        let data = try await stream.read(next.payloadBytes, timeout: 3)
        let frame = try XCTUnwrap(PCDecoder().decode(.visual, data))
        XCTAssertEqual(frame.sequence, 2)
        XCTAssertEqual(frame.image.width, 320)
        XCTAssertTrue(resizing)
        try await stream.message(["type": "ack", "sequence": 1])
        try await stream.send(PCInput.move(1100, 900).packet(.desktop))
        try await stream.message(["type": "ack", "sequence": 2])
        try await stream.send(PCInput.move(319, 179).packet(.desktop))
        try await waitForHost { inputs.last == .move(319, 179) }
        XCTAssertFalse(resizing)
        XCTAssertEqual(inputs, [.click(1100, 900, 1, true), .button(1, false), .move(319, 179)])
        try await stream.message(["type": "stop"])
    }

    func testCursorPollDoesNotBypassGeometryChangeOrSuppressKeepalive() async throws {
        let first = try MacTestPicture.texture(4095, 2159)
        let rotated = try MacTestPicture.texture(1080, 1920)
        var captures = 0, checks = 0, resizing = false, stopped = false
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, readCursor: {
            checks += 1
            XCTAssertFalse(resizing)
            if captures == 1 {
                // Missing, unchanged and changed coordinate spaces must all be silent.
                if checks == 1 { return nil }
                if checks == 2 { return HostCursor(width: 4095, height: 2159, position: first.cursor) }
            }
            return HostCursor(width: 1080, height: 1920, position: CGPoint(x: 18, y: 30))
        }, capture: {
            captures += 1
            return captures == 1 ? first : rotated
        }, observe: { event in
            if case .resizing(let flag) = event { resizing = flag }
            if case .disconnected = event, captures > 0 { stopped = true }
        })
        defer { receiver.stop() }
        let stream = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { stream.link.cancel() }
        try await stream.send(PCMode.view.configuration(.office, rate: .kbps256))
        _ = try await controllerReply(stream, "ready")
        _ = try await controllerReply(stream, "state")
        let header = try OfficeWire.header(await stream.read(5, timeout: 3))
        XCTAssertEqual(header.kind, .visual)
        XCTAssertGreaterThan(header.payloadBytes, 96_000)
        for offset in stride(from: 0, to: header.payloadBytes, by: 65_536) {
            _ = try await stream.read(min(65_536, header.payloadBytes - offset), timeout: 3)
        }
        try await stream.message(["type": "ack", "sequence": 1])
        _ = try await controllerReply(stream, "ping", timeout: 5)
        XCTAssertTrue((3...61).contains(checks))
        XCTAssertTrue(resizing, "A changed cursor coordinate space must suspend input before the next capture")
        XCTAssertEqual(captures, 1)
        try await stream.message(["type": "pong"])
        let state = try await controllerReply(stream, "state")
        XCTAssertEqual(state["width"] as? Int, 1080)
        let fresh = try OfficeWire.header(await stream.read(5, timeout: 3))
        XCTAssertEqual(fresh.kind, .visual)
        let decoder = PCDecoder()
        let data = try await stream.read(fresh.payloadBytes, timeout: 3)
        let canvas = try XCTUnwrap(decoder.decode(.visual, data))
        XCTAssertEqual(canvas.sequence, 2)
        XCTAssertEqual(captures, 2)
        XCTAssertTrue(resizing)
        let paused = checks
        try await stream.message(["type": "ack", "sequence": 1])
        try await Task.sleep(nanoseconds: 110_000_000)
        XCTAssertEqual(checks, paused)
        try await stream.message(["type": "ack", "sequence": 2])
        let h = try OfficeWire.header(await stream.read(5, timeout: 3))
        XCTAssertEqual(h.kind, .tiles)
        XCTAssertEqual(h.payloadBytes, 19)
        let body = try await stream.read(h.payloadBytes, timeout: 3)
        let update = try XCTUnwrap(decoder.decode(.tiles, body))
        XCTAssertEqual(update.sequence, 3)
        XCTAssertTrue(update.image === canvas.image)
        XCTAssertEqual([update.x, update.y], [18, 30])
        XCTAssertFalse(resizing)
        XCTAssertEqual(captures, 2)
        try await stream.message(["type": "ack", "sequence": 3])
        try await stream.message(["type": "stop"])
        try await waitForHost { stopped }
        let final = checks
        try await Task.sleep(nanoseconds: 100_000_000)
        XCTAssertEqual(checks, final)
        XCTAssertEqual(captures, 2)
    }

    func testCumulativePresentationReleasesOnlyCoveredFramesAndResamples() async throws {
        var captures = 0, x = 0, released = false
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, capture: {
            captures += 1
            return try MacTestPicture.sample(captures, cursor: CGPoint(x: x + captures, y: 42))
        }, input: { if $0 == nil, captures > 0 { released = true } })
        defer { receiver.stop() }
        let stream = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { stream.link.cancel() }
        try await stream.send(OfficeWire.displayConfiguration(rateKbps: 256))
        for type in ["ready", "state"] {
            let data = try await stream.json(timeout: 3)
            let fields = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
            XCTAssertEqual(fields["type"] as? String, type)
        }
        let decoder = PCDecoder()
        func read(_ sequence: Int) async throws {
            let header = try OfficeWire.header(await stream.read(5, timeout: 2))
            let data = try await stream.read(header.payloadBytes, timeout: 2)
            let frame = try XCTUnwrap(decoder.decode(header.kind, data))
            XCTAssertEqual(frame.sequence, UInt32(sequence))
            XCTAssertEqual(Int(frame.x), sequence + x)
            if sequence > 1 { XCTAssertEqual(header.kind, .tiles) }
            if sequence > 3 { XCTAssertEqual(header.payloadBytes + 5, 24) }
            if sequence.isMultiple(of: 4) {
                let ping = try await stream.json(timeout: 2)
                let fields = try XCTUnwrap(JSONSerialization.jsonObject(with: ping) as? [String: String])
                XCTAssertEqual(fields["type"], "ping")
                try await stream.message(["type": "pong"])
            }
        }
        func ack(_ n: Int) async throws { try await stream.message(["type": "ack", "sequence": n]) }
        try await read(1)
        try await Task.sleep(nanoseconds: 180_000_000)
        XCTAssertEqual(captures, 1)
        try await ack(1)
        for n in 2...9 { try await read(n) }
        try await ack(1)
        try await Task.sleep(nanoseconds: 150_000_000)
        XCTAssertEqual(captures, 9)
        x = 100
        try await ack(4)
        try await ack(3)
        try await ack(4)
        for n in 10...12 { try await read(n) }
        try await Task.sleep(nanoseconds: 150_000_000)
        XCTAssertEqual(captures, 12)
        XCTAssertFalse(released)
        try await stream.message(["type": "stop"])
        for _ in 0..<50 where !released { try await Task.sleep(nanoseconds: 10_000_000) }
        XCTAssertTrue(released)
        XCTAssertEqual(captures, 12)
    }

    func testResizeFencesStaleInputEvenIfDimensionsRevertWhileDraining() async throws {
        for revert in [false, true] {
            var picture = try MacTestPicture.draw(259, 131, cursor: CGPoint(x: 1, y: 1))
            var displayed = false, sampledResize = false
            var inputs = [PCInput?]()
            var state = MacCompanionState.closed
            let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, capture: {
                if picture.image.width == 128 { sampledResize = true }
                return picture
            }, input: { if displayed { inputs.append($0) } }, observe: { event in
                if case .metrics(let value) = event { displayed = value.firstAckMS != nil }
                if case .companion(let next) = event { state = next }
            })
            defer { receiver.stop() }
            let display = try await startDisplay(key, port, pin)
            defer { display.link.cancel() }
            try await waitForHost { displayed }
            try await display.send(PCInput.key(17, true).packet(.desktop))
            try await display.send(PCInput.click(250, 110, 1, true).packet(.desktop))
            try await waitForHost { inputs.count == 2 }
            let second = try MacTestPicture.draw(259, 131, cursor: CGPoint(x: 2, y: 1))
            picture = second
            let delta = try OfficeWire.header(await display.read(5, timeout: 3))
            XCTAssertEqual(delta.kind, .tiles)
            _ = try await display.read(delta.payloadBytes, timeout: 3)
            receiver.inviteController()
            XCTAssertEqual(state, .waiting)
            picture = try MacTestPicture.draw(128, 64)
            try await waitForHost { sampledResize }
            XCTAssertEqual(state, .closed)
            let released: [PCInput?] = [.key(17, true), .click(250, 110, 1, true), .button(1, false), .key(17, false)]
            XCTAssertEqual(inputs, released)
            if revert { picture = second }
            try await display.send(PCInput.text("旧画面").packet(.desktop))
            try await display.message(["type": "ack", "sequence": 2])
            if !revert {
                let size = try await controllerReply(display, "state")
                XCTAssertEqual(size["width"] as? Int, 128)
            }
            let fresh = try OfficeWire.header(await display.read(5, timeout: 3))
            XCTAssertEqual(fresh.kind, .visual)
            let data = try await display.read(fresh.payloadBytes, timeout: 3)
            let frame = try XCTUnwrap(PCDecoder().decode(fresh.kind, data))
            XCTAssertEqual(frame.sequence, 3)
            XCTAssertEqual(frame.image.width, revert ? 259 : 128)
            receiver.inviteController()
            XCTAssertEqual(state, .closed)
            try await display.message(["type": "ack", "sequence": 2])
            try await display.message(["type": "pong"])
            for stale in [PCInput.move(1, 1), .key(17, false), .click(250, 110, 1, false),
                          .scrollAt(x: 252, y: 111, vertical: 120, horizontal: 0), .relative(5, 1)] {
                try await display.send(stale.packet(.desktop))
            }
            try await display.message(["type": "ack", "sequence": 3])
            try await display.send(PCInput.move(127, 63).packet(.desktop))
            try await waitForHost { inputs.last == .some(.move(127, 63)) }
            XCTAssertEqual(inputs, released + [.move(127, 63)])
            receiver.inviteController()
            XCTAssertEqual(state, .waiting)
        }
    }

    func testCompanionResizeReleasesDragAndReconnectsOnlyOnConfirmedDesktop() async throws {
        var picture = try MacTestPicture.draw(259, 131)
        var state = MacCompanionState.closed, displayed = false
        var inputs = [PCInput?]()
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true,
            capture: { picture }, input: { if displayed { inputs.append($0) } }, observe: { event in
                if case .companion(let next) = event { state = next }
                if case .metrics(let metrics) = event { displayed = metrics.firstAckMS != nil }
            })
        defer { receiver.stop() }
        let display = try await startDisplay(key, port, pin)
        defer { display.link.cancel() }
        try await waitForHost { displayed }
        receiver.inviteController()
        let guest = Curve25519.Signing.PrivateKey()
        var check: String?
        let pair = try await channel(.pair, key: guest, port: port, pin: pin) { check = $0 }
        defer { pair.link.cancel() }
        try await waitForHost { state != .waiting }
        guard case .review(let id, _, let code) = state, code == check else { return XCTFail("Missing review") }
        receiver.decide(id, allow: true)
        _ = try await controllerReply(pair, "paired")
        func connect(width: Int, height: Int) async throws -> PCStream {
            let link = try await channel(.desktop, key: guest, port: port, pin: pin)
            try await link.send(PCMode.control.configuration())
            let ready = try await controllerReply(link, "ready")
            XCTAssertEqual(ready["width"] as? Int, width)
            XCTAssertEqual(ready["height"] as? Int, height)
            XCTAssertEqual(ready["capabilities"] as? [String], ["input"])
            _ = try await controllerReply(link, "state")
            return link
        }
        let first = try await connect(width: 259, height: 131)
        defer { first.link.cancel() }
        try await display.send(PCInput.key(17, true).packet(.desktop))
        try await waitForHost { inputs.count == 1 }
        try await first.send(PCInput.key(0x11d, true).packet(.control))
        try await first.send(PCInput.button(1, true).packet(.control))
        try await waitForHost { inputs.count == 2 }
        picture = try MacTestPicture.draw(131, 259)
        _ = try await controllerReply(display, "state")
        let full = try OfficeWire.header(await display.read(5, timeout: 3))
        XCTAssertEqual(full.kind, .visual)
        _ = try await display.read(full.payloadBytes, timeout: 3)
        XCTAssertEqual(inputs, [.key(17, true), .button(1, true), .button(1, false), .key(17, false)])
        let ended = try await controllerReply(first, "error")
        XCTAssertEqual(ended["code"] as? Int, -6)
        try await waitForHost { state == .approved }
        let early = try await channel(.desktop, key: guest, port: port, pin: pin)
        defer { early.link.cancel() }
        let paused = try await controllerReply(early, "error")
        XCTAssertEqual(paused["code"] as? Int, -6)
        try await display.message(["type": "ack", "sequence": 2])
        try await display.send(PCInput.text("已更新").packet(.desktop))
        try await waitForHost { inputs.last == .some(.text("已更新")) }
        let next = try await connect(width: 131, height: 259)
        defer { next.link.cancel() }
        try await next.send(PCInput.move(130, 258).packet(.control))
        try await waitForHost { inputs.last == .some(.move(130, 258)) }
        try await display.message(["type": "stop"])
        try await waitForHost { state == .closed && inputs.last == .some(nil) }
        displayed = false
        let replacement = try await startDisplay(key, port, pin)
        defer { replacement.link.cancel() }
        try await waitForHost { displayed }
        let expired = try await channel(.desktop, key: guest, port: port, pin: pin)
        defer { expired.link.cancel() }
        let refusal = try await controllerReply(expired, "error")
        XCTAssertEqual(refusal["code"] as? Int, -2)
    }

    func testResizeResamplesAfterDrainAndRejectsFuturePresentation() async throws {
        var captures = 0, width = 259
        let resize = expectation(description: "Speculative resize")
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, capture: {
            captures += 1
            if captures == 3 { width = 333; resize.fulfill() }
            return try MacTestPicture.draw(width, 131, cursor: CGPoint(x: captures, y: 1))
        })
        defer { receiver.stop() }
        let stream = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { stream.link.cancel() }
        func message(_ type: String) async throws -> [String: Any] {
            let data = try await stream.json(timeout: 3)
            let result = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
            XCTAssertEqual(result["type"] as? String, type)
            return result
        }
        let decoder = PCDecoder()
        func read(_ n: UInt32, kind: OfficeWire.Kind) async throws -> PCFrame {
            let header = try OfficeWire.header(await stream.read(5, timeout: 3))
            XCTAssertEqual(header.kind, kind)
            let data = try await stream.read(header.payloadBytes, timeout: 3)
            let frame = try XCTUnwrap(decoder.decode(header.kind, data))
            XCTAssertEqual(frame.sequence, n)
            return frame
        }
        try await stream.send(OfficeWire.displayConfiguration(rateKbps: 4096))
        _ = try await message("ready")
        _ = try await message("state")
        _ = try await read(1, kind: .visual)
        try await stream.message(["type": "ack", "sequence": 1])
        _ = try await read(2, kind: .tiles)
        await fulfillment(of: [resize], timeout: 2)
        try await Task.sleep(nanoseconds: 150_000_000)
        XCTAssertEqual(captures, 3)
        width = 501
        try await stream.message(["type": "ack", "sequence": 2])
        let state = try await message("state")
        XCTAssertEqual(state["width"] as? Int, 501)
        let fresh = try await read(3, kind: .visual)
        XCTAssertEqual(fresh.image.width, 501)
        XCTAssertEqual(fresh.x, 4)
        try await Task.sleep(nanoseconds: 150_000_000)
        XCTAssertEqual(captures, 4)
        try await stream.message(["type": "ack", "sequence": 4])
        let error = try await message("error")
        XCTAssertEqual(error["code"] as? Int, -1)
        XCTAssertEqual(captures, 4)
    }

    func testImmediateExitDuringFirstCaptureStopsAndStaysIdle() async throws {
        let started = expectation(description: "First screen sample requested")
        let stopped = expectation(description: "Unfinished first sample cancelled")
        var captures = 0
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, capture: {
            captures += 1
            started.fulfill()
            do { try await Task.sleep(for: .seconds(5)) }
            catch is CancellationError { stopped.fulfill(); throw CancellationError() }
            XCTFail("A disconnected viewer kept the first sample alive")
            return try MacTestPicture.sample(captures)
        })
        defer { receiver.stop() }
        XCTAssertEqual(captures, 0)
        let stream = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { stream.link.cancel() }
        XCTAssertEqual(captures, 0)
        try await stream.send(OfficeWire.displayConfiguration(rateKbps: 4096))
        await fulfillment(of: [started], timeout: 2)
        // The owner can leave before the first ready, picture or ACK.
        try await stream.message(["type": "stop"])
        await fulfillment(of: [stopped], timeout: 2)
        receiver.displayChanged()
        try await Task.sleep(for: .milliseconds(100))
        XCTAssertEqual(captures, 1)
    }

    func testAckDuringSuspendedCaptureCannotSpawnAnotherSamplerAndStopCancelsIt() async throws {
        let suspended = expectation(description: "Waiting for the next capture")
        let cancelled = expectation(description: "Stop cancels the live capture")
        var captures = 0
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, capture: {
            captures += 1
            if captures == 3 {
                suspended.fulfill()
                do { try await Task.sleep(nanoseconds: 5_000_000_000) }
                catch is CancellationError { cancelled.fulfill(); throw CancellationError() }
            }
            return try MacTestPicture.sample(captures)
        })
        defer { receiver.stop() }
        let stream = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { stream.link.cancel() }
        try await stream.send(OfficeWire.displayConfiguration(rateKbps: 4096))
        for _ in 0..<2 { _ = try await stream.json(timeout: 3) }
        let decoder = PCDecoder()
        for n in 1...2 {
            let header = try OfficeWire.header(await stream.read(5, timeout: 3))
            let data = try await stream.read(header.payloadBytes, timeout: 3)
            let frame = try XCTUnwrap(decoder.decode(header.kind, data))
            XCTAssertEqual(frame.sequence, UInt32(n))
            if n == 2 { await fulfillment(of: [suspended], timeout: 2) }
            try await stream.message(["type": "ack", "sequence": n])
        }
        try await Task.sleep(nanoseconds: 150_000_000)
        XCTAssertEqual(captures, 3)
        try await stream.message(["type": "stop"])
        await fulfillment(of: [cancelled], timeout: 2)
        XCTAssertEqual(captures, 3)
    }

    func testUnconfirmedMediaTimesOutDespitePongsAndRetiredAcks() async throws {
        var captures = 0, oldest: TimeInterval?, released: TimeInterval?
        let disconnected = expectation(description: "Release input on stalled presentation")
        let picture = try MacTestPicture.sample(1)
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, capture: {
            captures += 1
            if captures == 4 { oldest = ProcessInfo.processInfo.systemUptime }
            return HostPicture(image: picture.image, cursor: CGPoint(x: captures, y: 1))
        }, input: { input in
            // Closing the synthetic pairing channel also releases keys, before the first capture.
            if input == nil, captures > 0 {
                released = ProcessInfo.processInfo.systemUptime
                disconnected.fulfill()
            }
        })
        defer { receiver.stop() }
        let stream = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { stream.link.cancel() }
        try await stream.send(OfficeWire.displayConfiguration(rateKbps: 4096))
        for _ in 0..<2 { _ = try await stream.json(timeout: 3) }
        let decoder = PCDecoder()
        for n in 1...9 {
            let header = try OfficeWire.header(await stream.read(5, timeout: 3))
            let data = try await stream.read(header.payloadBytes, timeout: 3)
            let frame = try XCTUnwrap(decoder.decode(header.kind, data))
            XCTAssertEqual(frame.sequence, UInt32(n))
            if n == 1 { try await stream.message(["type": "ack", "sequence": n]) }
            if n.isMultiple(of: 4) { _ = try await stream.json(timeout: 3) }
        }
        // A late partial ACK frees two slots, but frame 4 still expires 15 s after it was sent.
        for i in 1...12 {
            try await Task.sleep(nanoseconds: 1_000_000_000)
            try await stream.message(["type": "pong"])
            try await stream.message(["type": "ack", "sequence": i < 6 ? 1 : 3])
        }
        XCTAssertEqual(captures, 11)
        XCTAssertNil(released)
        await fulfillment(of: [disconnected], timeout: 5)
        let lifetime = try XCTUnwrap(released) - XCTUnwrap(oldest)
        XCTAssertGreaterThanOrEqual(lifetime, 14.9)
        XCTAssertLessThan(lifetime, 17.5)
        XCTAssertEqual(captures, 11)
    }

    func testReadOnlyViewerSurvivesConfigurationAndRefusesInput() async throws {
        let pattern = SyntheticDesktop()
        var count = 0
        let (receiver, _, key, port, pin) = try await fixture(folder: nil, display: true, capture: {
            count += 1
            return try pattern.capture()
        })
        defer { receiver.stop() }
        let transport = try await channel(.desktop, key: key, port: port, pin: pin)
        defer { transport.link.cancel() }
        func message(_ type: String) async throws -> [String: Any] {
            let data = try await transport.json(timeout: 3)
            let value = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
            XCTAssertEqual(value["type"] as? String, type)
            return value
        }
        try await transport.send(OfficeWire.displayConfiguration(rateKbps: 4096))
        let ready = try await message("ready")
        XCTAssertEqual(ready["platform"] as? String, "macos")
        XCTAssertEqual(ready["capabilities"] as? [String], ["reconfigure", "display-pause-v1", "desktop-end-v1"])
        XCTAssertEqual(ready["fps_limit"] as? Int, 30)
        let state = try await message("state")
        XCTAssertEqual(state["adapted"] as? Bool, false)
        let decoder = PCDecoder()
        var times = [TimeInterval]()
        for sequence in 1...13 {
            let header = try OfficeWire.header(await transport.read(5, timeout: 3))
            let body = try await transport.read(header.payloadBytes, timeout: 3)
            let frame = try XCTUnwrap(decoder.decode(header.kind, body))
            XCTAssertEqual(frame.sequence, UInt32(sequence))
            XCTAssertEqual(frame.image.width, 960)
            XCTAssertEqual(frame.image.height, 540)
            if sequence == 1 {
                try await transport.message(["type": "key", "code": 65, "down": true])
                try await transport.message(["type": "pointer_button", "x": 1, "y": 2, "button": 1, "down": true])
                try await transport.message(["type": "pointer_wheel", "x": 1, "y": 2, "vertical": 120, "horizontal": 0])
                try await transport.message(["type": "wheel", "vertical": 0, "horizontal": 120])
                try await transport.message(["type": "text", "text": "仅查看"])
                try await transport.message(["type": "config", "role": "display", "display": true,
                    "width": 1440, "height": 900, "strategy": "video", "adapt": true, "video": true,
                    "rate_kbps": 512, "display_target": "viewport"])
                try await transport.message(["type": "video_error"])
                try await Task.sleep(nanoseconds: 180_000_000)
                XCTAssertEqual(count, 1, "No capture may start before presentation ACK")
            }
            times.append(ProcessInfo.processInfo.systemUptime)
            if sequence.isMultiple(of: 4) {
                _ = try await message("ping")
                try await transport.message(["type": "pong"])
            }
            if sequence != 13 { try await transport.message(["type": "ack", "sequence": sequence]) }
        }
        let elapsed = times[12] - times[1]
        print("Synthetic TLS loopback 960x540, 11 intervals in \(Int(elapsed * 1000)) ms, decoded before ACK")
        XCTAssertGreaterThan(elapsed, 0.35)
        XCTAssertEqual(count, 13)
        try await transport.message(["type": "stop"])
    }

    private func isolatedNames(pin: String? = nil, identity: Curve25519.Signing.PrivateKey? = nil,
                               expectSigner: Bool = true) -> PCDeviceNames {
        let signer = Curve25519.Signing.PrivateKey()
        return PCDeviceNames(kind: .mac, load: { nil }, save: { _ in }, signingKey: {
            XCTAssertTrue(expectSigner, "An unsupported or untrusted channel touched the signing key")
            return signer
        }, pin: { $0 == "127.0.0.1" ? pin : nil }, identity: { identity?.rawRepresentation })
    }

    func testDeviceNameFileGrantIsSingleUseAndCannotRenameTheHost() async throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        let host = isolatedNames()
        try await host.update(.local, name: "只读设备")
        let (server, plain, key, port, pin) = try await fixture(folder: folder, display: false,
                                                              fileWrite: false, names: host)
        defer { server.stop() }
        let address = "127.0.0.1", visitor = key.publicKey.rawRepresentation.hex
        let client = isolatedNames(pin: pin, identity: key)
        try await client.update(.local, name: "文件访问者")
        try await client.update(.host(address), name: "无权修改", alias: "本机测试", share: true)
        try await host.update(.visitor(visitor), share: true)

        func probe() async {
            let candidate = DeviceNameClient(book: client, host: address, port: port, pin: pin,
                                             identity: key, preference: .system, fileOnly: true)
            await client.activate(candidate)
        }

        // Pair approval by itself cannot reveal names.
        await probe()
        var incoming = try await host.snapshot()
        XCTAssertNil(incoming.visitors[visitor]?.name)
        let listing = try await plain.browse(nil)
        XCTAssertFalse(listing.writable)
        await probe()
        incoming = try await host.snapshot()
        let outgoing = try await client.snapshot()
        XCTAssertEqual(incoming.local.name, "只读设备")
        XCTAssertEqual(incoming.visitors[visitor]?.name, "文件访问者")
        XCTAssertNil(incoming.visitors[visitor]?.alias)
        XCTAssertEqual(outgoing.hosts[address]?.name, "只读设备")
        XCTAssertEqual(outgoing.hosts[address]?.alias, "本机测试")
        XCTAssertEqual(outgoing.hosts[address]?.denied, true)
        XCTAssertEqual(outgoing.hosts[address]?.mutual, true)

        try await client.update(.local, name: "下次访问")
        await probe()
        incoming = try await host.snapshot()
        XCTAssertEqual(incoming.visitors[visitor]?.name, "文件访问者")
        let files = PCFiles(host: address, pin: pin, identity: key, port: port, deviceNames: client)
        _ = try await files.browse(nil)
        for _ in 0..<200 {
            incoming = try await host.snapshot()
            if incoming.visitors[visitor]?.name == "下次访问", await client.exchanging.isEmpty { break }
            try await Task.sleep(nanoseconds: 15_000_000)
        }
        XCTAssertEqual(incoming.visitors[visitor]?.name, "下次访问")
        server.stop()
        incoming = try await host.snapshot()
        XCTAssertTrue(incoming.visitors.isEmpty)
    }

    func testDeviceNameOldListenerOrChangedKeyDoesNotSignAndFileAccessSurvives() async throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        let (server, files, key, port, pin) = try await fixture(folder: folder, display: false)
        defer { server.stop() }
        for current in [key, Curve25519.Signing.PrivateKey()] {
            let client = isolatedNames(pin: pin, identity: current, expectSigner: false)
            let probe = DeviceNameClient(book: client, host: "127.0.0.1", port: port, pin: pin,
                                         identity: key, preference: .system, fileOnly: true)
            _ = try await files.list()
            await client.activate(probe)
            let snapshot = try await client.snapshot()
            XCTAssertTrue(snapshot.hosts.isEmpty)
            let page = try await files.list()
            XCTAssertTrue(page.entries.isEmpty)
        }
    }

    private func fixture(folder: URL?, display: Bool, fileWrite: Bool = true,
                         clipboard: MacClipboardAccess? = nil, remember: Bool = false,
                         readCursor: MacReceiver.ReadCursor? = nil,
                         cadence: MacStreamCadence = .standard,
                         deviceKind: PCDeviceKind? = nil, recognized: MacReceiver.Recognition? = nil,
                         names: PCDeviceNames? = nil,
                         capture: MacReceiver.Capture? = nil,
                         input: MacReceiver.Input? = nil,
                         controllerSize: MacReceiver.ControllerSize? = { (128, 64) },
                         observe: @escaping (MacHostEvent) -> Void = { _ in }) async throws
        -> (MacReceiver, PCFiles, Curve25519.Signing.PrivateKey, UInt16, String) {
        let identity = try MacHostIdentity()
        let key = Curve25519.Signing.PrivateKey()
        let ready = expectation(description: "Loopback listener ready")
        let paired = expectation(description: "Synthetic approval")
        var port: UInt16?
        var review: (UUID, String)?
        var check: String?
        weak var accepting: MacReceiver?
        let book = remember ? try MacPairings(host: identity.fingerprint, data: nil) { _, _ in } : nil
        func match() {
            guard let review, let check, review.1 == check else { return }
            if remember { XCTAssertNoThrow(try accepting?.remember(review.0)) }
            else { accepting?.decide(review.0, allow: true) }
        }
        let server = try MacReceiver(identity: identity, loopback: true, sharedFolder: folder,
                                     fileWrite: fileWrite, allowDisplay: display,
                                     allowInput: input != nil, clipboard: clipboard, controllerSize: controllerSize,
                                     readCursor: readCursor, cadence: cadence,
                                     deviceKind: deviceKind, recognized: recognized, deviceNames: names, pairings: book,
                                     capture: capture ?? { XCTFail("Unexpected capture"); throw CancellationError() },
                                     input: input ?? { if $0 != nil { XCTFail("Unexpected input") } }) { event in
            observe(event)
            switch event {
            case .listening(let value): port = value; ready.fulfill()
            case .review(let id, _, let code): review = (id, code); match()
            case .failed: XCTFail("Unexpected listener failure")
            case .sharing where capture == nil: XCTFail("Unexpected sharing")
            default: break
            }
        }
        accepting = server
        server.start()
        await fulfillment(of: [ready], timeout: 4)
        let endpoint = try XCTUnwrap(port)
        let pair = PCSession(identity: key, mode: .desktop, pair: true) { event in
            DispatchQueue.main.async {
                if case .check(let code) = event { check = code; match() }
                if case .paired(let pin) = event { XCTAssertEqual(identity.fingerprint, pin); paired.fulfill() }
            }
        }
        pair.start(host: "127.0.0.1", pin: identity.fingerprint, port: endpoint)
        await fulfillment(of: [paired], timeout: 5)
        withExtendedLifetime(pair) {}
        let client = PCFiles(host: "127.0.0.1", pin: identity.fingerprint, identity: key, port: endpoint)
        return (server, client, key, endpoint, identity.fingerprint)
    }
}
#endif
