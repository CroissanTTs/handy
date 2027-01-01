import CoreGraphics
import CryptoKit
import XCTest
@testable import OfficeDisplayCore

final class PCSessionTests: XCTestCase {
    func testTemporaryFlagRequiresABooleanWhenPresent() throws {
        func approval(_ value: String) throws -> Bool {
            try JSONDecoder().decode(PCPairApproval.self, from: Data(value.utf8)).temporary
        }
        XCTAssertFalse(try approval(#"{"type":"paired"}"#))
        XCTAssertFalse(try approval(#"{"type":"paired","temporary":false}"#))
        XCTAssertTrue(try approval(#"{"type":"paired","temporary":true}"#))
        for value in ["null", "0", "1", "{}", "[]", #""true""#] {
            XCTAssertThrowsError(try approval(#"{"type":"paired","temporary":\#(value)}"#))
        }
        XCTAssertThrowsError(try approval(#"{"type":"denied"}"#))
    }

    func testOnlyKnownHostVideoStatusFieldsAreReported() throws {
        XCTAssertNil(PCHostVideoStatus(codec: nil, reason: nil, fps: nil))
        XCTAssertNil(PCHostVideoStatus(codec: "future", reason: "untrusted text", fps: 61))
        XCTAssertNil(PCHostVideoStatus(codec: "control", reason: "control", fps: -1))
        let known = try XCTUnwrap(PCHostVideoStatus(codec: "png", reason: "video_decode_failed", fps: 0))
        XCTAssertEqual(known.fps, 0)
        XCTAssertEqual(known.codec, .png)
        XCTAssertEqual(known.reason, .decodeFailed)
        let partial = try XCTUnwrap(PCHostVideoStatus(codec: "other", reason: "budget_limited", fps: 1000))
        XCTAssertNil(partial.codec)
        XCTAssertNil(partial.fps)
        XCTAssertEqual(partial.reason, .budgetLimited)
    }

    // Keep the same new client for legacy Windows: only negotiated peers
    // should see an artwork code. These are fixture values, never hardware IDs.
    private var clientKind: PCDeviceKind {
        let value = ProcessInfo.processInfo.environment["HANDY_PC_CLIENT_KIND"]
        return value.flatMap(PCDeviceKind.init(rawValue:)) ?? .pro
    }

    private var expectsHints: Bool {
        ProcessInfo.processInfo.environment["HANDY_PC_HINTS_FIXTURE"] == "1"
    }

    func testInputFenceEchoesExactUUIDOnlyOnSidePings() throws {
        func reply(_ fields: [String: Any]) throws -> [String: String] {
            let ping = try JSONSerialization.data(withJSONObject: fields)
            let response = try OfficeWire.inputPong(ping)
            XCTAssertEqual(try OfficeWire.header(response.prefix(5)).kind, .json)
            return try JSONDecoder().decode([String: String].self, from: response.dropFirst(5))
        }
        XCTAssertEqual(try reply(["type": "ping"]), ["type": "pong"])
        let id = UUID().uuidString
        for token in [id, id.lowercased()] {
            XCTAssertEqual(try reply(["type": "ping", "fence": token]), ["type": "pong", "fence": token])
        }
        for invalid: Any in [true, 1, NSNull(), id + " ", "", "fake", String(repeating: "-", count: 36)] {
            XCTAssertThrowsError(try reply(["type": "ping", "fence": invalid]))
        }
        XCTAssertThrowsError(try reply(["type": "ping", "fence": id, "extra": "x"]))
        XCTAssertThrowsError(try reply(["type": "ack", "fence": id]))
    }

    func testSplitIsConfinedToPairedDisplayLinks() throws {
        for mode in PCMode.allCases {
            XCTAssertEqual(mode.offersSplit(enabled: true, pair: false), mode.displays)
            XCTAssertFalse(mode.offersSplit(enabled: false, pair: false))
            XCTAssertFalse(mode.offersSplit(enabled: true, pair: true))
            func fields(_ data: Data) throws -> NSDictionary {
                let header = try OfficeWire.header(data.prefix(5))
                XCTAssertEqual(header.kind, .json)
                XCTAssertEqual(header.payloadBytes, data.count - 5)
                return try XCTUnwrap(JSONSerialization.jsonObject(with: data.dropFirst(5)) as? NSDictionary)
            }
            let legacy = try fields(mode.configuration(.video, rate: .kbps512))
            XCTAssertNil(legacy["input"])
            if !mode.displays {
                XCTAssertThrowsError(try mode.configuration(split: true))
                continue
            }
            let split = try fields(mode.configuration(.video, rate: .kbps512, split: true))
            let expected = try XCTUnwrap(legacy.mutableCopy() as? NSMutableDictionary)
            expected["input"] = mode == .desktop
            XCTAssertEqual(split, expected)
            XCTAssertNil(split["tile_codec"])
        }
    }

    func testSplitControlRequiresBothGrantsAndAnExplicitDesktopRequest() throws {
        for platform in ["windows", "macos"] {
            for names: [String]? in [nil, [], ["input"], ["input-v1"], ["input", "input-v1"]] {
                let desktop = try PCFeatures(platform: platform, capabilities: names, splitMode: .desktop)
                XCTAssertTrue(desktop.splitDesktop)
                XCTAssertFalse(desktop.files)
                XCTAssertEqual(desktop.input, names?.count == 2)
                XCTAssertEqual(desktop.splitInput, desktop.input)
                XCTAssertEqual(desktop.macOS, platform == "macos")
                let view = try PCFeatures(platform: platform, capabilities: names, splitMode: .view)
                XCTAssertTrue(view.splitDesktop)
                XCTAssertFalse(view.input || view.splitInput)
                let legacy = try PCFeatures(platform: platform, capabilities: names)
                XCTAssertFalse(legacy.splitDesktop || legacy.splitInput)
                XCTAssertEqual(legacy.input, names?.contains("input") ?? true)
            }
            let files = try PCFeatures(platform: platform, capabilities: ["files-v2"], splitMode: .view)
            XCTAssertTrue(files.files && files.fileBrowser)
            XCTAssertFalse(files.input)
        }
        XCTAssertThrowsError(try PCFeatures(platform: nil, capabilities: ["input", "input-v1"], splitMode: .desktop))
        XCTAssertThrowsError(try PCFeatures(platform: "windows", capabilities: ["input", "input-v1"], splitMode: .text))
    }

    func testOnlyOrdinaryWindowsDesktopsMayRetainAPreview() throws {
        for split: PCMode? in [nil, .desktop, .view] {
            for caps: [String]? in [nil, [], ["input", "display-pause-v1"]] {
                let mac = try PCFeatures(platform: "macos", capabilities: caps, splitMode: split)
                let pc = try PCFeatures(platform: "windows", capabilities: caps, splitMode: split)
                XCTAssertFalse(mac.allowsDesktopPreview)
                XCTAssertTrue(pc.allowsDesktopPreview)
            }
        }
        for platform: String? in [nil, "", "unknown", "Windows"] {
            let legacy = try PCFeatures(platform: platform, capabilities: ["input"], deviceKind: .pc)
            XCTAssertFalse(legacy.allowsDesktopPreview)
        }
    }

    func testLoginOnlyReadyCannotBecomeOrdinaryDesktop() throws {
        for split: PCMode? in [nil, .desktop, .view] {
            let regular = ["input", "input-v1", "display-pause-v1"]
            let normal = try PCFeatures(platform: "windows", capabilities: regular + ["restart-v1", "future-v1"],
                                        splitMode: split)
            XCTAssertEqual(normal.input, split != .view)
            XCTAssertTrue(normal.canPauseDisplay)
            for caps in [["login-v1"], regular + ["login-v1"],
                         regular + ["files-v2", "clipboard-v1", "login-v1", "restart-v1"]] {
                XCTAssertThrowsError(try PCFeatures(platform: "windows", capabilities: caps, splitMode: split)) {
                    XCTAssertTrue($0 is PCFeatures.UnsupportedLogin)
                }
            }
            XCTAssertThrowsError(try PCFeatures(platform: "windows", capabilities: regular + ["login-v1"],
                                                splitMode: split, selectedMode: split ?? .desktop))
        }
        // An incomplete or contradictory platform announcement cannot opt out of protection.
        for host in [nil, "macos", "unknown"] {
            XCTAssertThrowsError(try PCFeatures(platform: host, capabilities: ["input", "login-v1"]))
        }
    }

    // A-084 covers the same twelve offers on Apple, Windows and Android.
    // An ordinary controller must not downgrade a login offer to a desktop,
    // even when the host also lists ordinary clipboard and file capabilities.
    func testLoginFeatureMatrixOnBothDesktopPlatforms() throws {
        for split: PCMode? in [nil, .desktop] {
            let base = ["input", "display-pause-v1"] + (split == nil ? [] : ["input-v1"])
            let regular = base + ["clipboard-v1", "files-v1", "files-v2"]
            for platform in ["windows", "macos"] {
                let desk = try PCFeatures(platform: platform, capabilities: regular, splitMode: split)
                XCTAssertTrue(desk.input && desk.clipboard && desk.files && desk.fileBrowser)
                XCTAssertEqual(desk.splitInput, split != nil)
                for offer in [base, regular] {
                    XCTAssertThrowsError(try PCFeatures(platform: platform,
                                                       capabilities: offer + ["login-v1"],
                                                       splitMode: split)) { error in
                        XCTAssertTrue(error is PCFeatures.UnsupportedLogin)
                    }
                }
            }
        }
    }

    func testResolutionRequiresWindowsInputAndBothDisplayCapabilities() throws {
        let required = ["input", "input-v1", "reconfigure", "display-mode", "viewport"]
        func offered(_ platform: String?, _ fields: [String]?, _ mode: PCMode?) throws -> Bool {
            try PCFeatures(platform: platform, capabilities: fields, splitMode: mode).canChangeResolution
        }
        XCTAssertTrue(try offered("windows", required, .desktop))
        XCTAssertTrue(try offered("windows", required, nil))
        XCTAssertFalse(try offered("windows", required, .view))
        XCTAssertFalse(try offered("windows", nil, nil))
        XCTAssertFalse(try offered("macos", required, .desktop))
        XCTAssertFalse(try offered(nil, required, nil))
        for remove in required {
            XCTAssertFalse(try offered("windows", required.filter { $0 != remove }, .desktop))
        }
    }

    func testExplicitDesktopPresetsPreserveStreamOptionsAndDefaultToNoResize() throws {
        func fields(_ data: Data) throws -> [String: Any] {
            try XCTUnwrap(JSONSerialization.jsonObject(with: data.dropFirst(5)) as? [String: Any])
        }
        for split in [true, false] {
            let baseline = try fields(PCMode.desktop.configuration(.auto, split: split))
            XCTAssertNil(baseline["display_target"])
            XCTAssertEqual(baseline["adapt"] as? Bool, false)
            for resolution in PCDisplayResolution.allCases {
                let config = try fields(PCMode.desktop.configuration(.auto, rate: .kbps2048, split: split,
                                                                     resolution: resolution))
                XCTAssertEqual(config["input"] as? Bool, split ? true : nil)
                XCTAssertEqual(config["rate_kbps"] as? Int, 2048)
                XCTAssertEqual(config["strategy"] as? String, "auto")
                XCTAssertEqual(config["video"] as? Bool, true)
                XCTAssertEqual(config["adapt"] as? Bool, resolution != .original)
                guard let size = resolution.pixels else { XCTAssertNil(config["display_target"]); continue }
                XCTAssertEqual(config["display_target"] as? String, "viewport")
                XCTAssertEqual(config["width"] as? Int, size.width)
                XCTAssertEqual(config["height"] as? Int, size.height)
                XCTAssertGreaterThanOrEqual(min(size.width, size.height), 600)
                XCTAssertLessThanOrEqual(size.width * size.height, 8_847_360)
                for mode in [PCMode.view, .control, .text] {
                    XCTAssertThrowsError(try mode.configuration(split: split, resolution: resolution))
                }
            }
        }
        XCTAssertThrowsError(try OfficeWire.displayConfiguration(input: false, resolution: .hd))
    }

    func testDisplayRateOnlyChangesTheDisplayBudget() throws {
        XCTAssertEqual(PCDisplayRate.allCases.map(\.rawValue), [256, 512, 1024, 2048, 4096])
        func fields(_ wire: Data) throws -> NSDictionary {
            let header = try OfficeWire.header(wire.prefix(5))
            XCTAssertEqual(header.kind, .json)
            XCTAssertEqual(header.payloadBytes, wire.count - 5)
            return try XCTUnwrap(JSONSerialization.jsonObject(with: wire.dropFirst(5)) as? NSDictionary)
        }
        for mode in PCMode.allCases {
            for strategy in PCStrategy.allCases {
                let original = try fields(mode.configuration(strategy))
                XCTAssertEqual(original["rate_kbps"] as? Int, 4096)
                for rate in PCDisplayRate.allCases {
                    let request = try fields(mode.configuration(strategy, rate: rate))
                    let expected = try XCTUnwrap(original.mutableCopy() as? NSMutableDictionary)
                    if mode.displays { expected["rate_kbps"] = rate.rawValue }
                    XCTAssertEqual(request, expected)
                }
            }
        }
        for invalid in [0, 255, 257, 768, 4097, Int.max] {
            XCTAssertNil(PCDisplayRate(rawValue: invalid))
            XCTAssertThrowsError(try OfficeWire.displayConfiguration(rateKbps: invalid))
        }
    }

    func testDisplayStrategiesAndLegacyCapabilities() throws {
        for mode in PCMode.allCases {
            for choice in PCStrategy.allCases {
                let raw = try mode.configuration(choice)
                let config = try XCTUnwrap(JSONSerialization.jsonObject(with: raw.dropFirst(5)) as? [String: Any])
                XCTAssertEqual(config["strategy"] as? String, mode.displays ? choice.rawValue : "office")
                XCTAssertEqual(config["video"] as? Bool, mode.displays && choice != .office)
                XCTAssertEqual(config["adapt"] as? Bool, false)
            }
        }
        let legacy = try PCFeatures(platform: nil, capabilities: nil)
        XCTAssertNil(legacy.canReconfigure)
        XCTAssertTrue(legacy.input && legacy.files && !legacy.macOS)
        let view = try PCFeatures(platform: "macos", capabilities: [])
        XCTAssertEqual(view.canReconfigure, false)
        XCTAssertEqual(try PCFeatures(platform: "windows", capabilities: ["reconfigure"]).canReconfigure, true)
        XCTAssertTrue(view.macOS && !view.input && !view.files)
        let limited = try PCFeatures(platform: "windows", capabilities: ["files-v1", "future"])
        XCTAssertTrue(limited.files && !limited.input && !limited.macOS)
        XCTAssertThrowsError(try PCFeatures(platform: nil, capabilities: Array(repeating: "x", count: 65)))
        XCTAssertThrowsError(try PCFeatures(platform: nil, capabilities: [String(repeating: "x", count: 65)]))
    }

    func testRefreshHintOnlyOnNegotiatedVideoAndNeverOnLegacyAcks() throws {
        let all = ["h264", "display-phase-v1"]
        for (split, tiles, capabilities, enabled) in [
            (true, true, all, true), (true, true, ["h264"], false),
            (true, true, ["display-phase-v1"], false), (true, false, all, false),
            (false, false, all, false)
        ] {
            let host = try PCFeatures(platform: "macos", capabilities: capabilities,
                                      splitMode: split ? .view : nil, dictionary: tiles)
            XCTAssertEqual(host.displayPhase, enabled)
            for us: Int? in [-1, nil, 0, 4175, 16_666, 16_667] {
                let ack = try OfficeWire.displayAck(8, refreshUS: host.displayPhase ? us : nil)
                let json = try XCTUnwrap(JSONSerialization.jsonObject(with: ack.dropFirst(5)) as? [String: Any])
                XCTAssertEqual(json["type"] as? String, "ack")
                XCTAssertEqual(json["sequence"] as? Int, 8)
                let reports = enabled && (0...16_666).contains(us ?? -1)
                XCTAssertEqual(json["refresh_us"] as? Int, reports ? us : nil)
                XCTAssertEqual(json.count, reports ? 3 : 2)
            }
        }
    }

    func testDisplayAckFramingAtWrapAndRefreshBoundaries() throws {
        for sequence: UInt32 in [0, 1, 9, 10, 65536, .max - 1, .max] {
            for us: Int? in [.min, -1, nil, 0, 8, 16_666, 16_667, .max] {
                let packet = try OfficeWire.displayAck(sequence, refreshUS: us)
                var wire = Data([74, 0, 1])
                wire.append(packet)
                let part = wire.dropFirst(3)
                let header = try OfficeWire.header(part.prefix(OfficeWire.headerLength))
                let body = part.dropFirst(OfficeWire.headerLength)
                XCTAssertEqual(header.kind, .json)
                XCTAssertEqual(header.payloadBytes, body.count)
                let hint = us.flatMap { (0...16_666).contains($0) ? #","refresh_us":\#($0)"# : nil } ?? ""
                XCTAssertEqual(String(decoding: body, as: UTF8.self),
                               #"{"type":"ack","sequence":\#(sequence)\#(hint)}"#)
            }
        }
    }

    func testHeartbeatRemainsIndependentOfLastFenceAndMutatingCaller() throws {
        var packet = try OfficeWire.pong()
        let expected = packet
        packet[4] = 0
        let fence = UUID().uuidString
        let side = try OfficeWire.inputPong(Data(#"{"type":"ping","fence":"\#(fence)"}"#.utf8))
        XCTAssertNotEqual(side, expected)
        XCTAssertEqual(try OfficeWire.pong(), expected)
        XCTAssertEqual(try OfficeWire.inputPong(Data(#"{"type":"ping"}"#.utf8)), expected)
    }

    func testRoleGates() throws {
        for mode in PCMode.allCases {
            let data = try mode.configuration()
            let config = try XCTUnwrap(JSONSerialization.jsonObject(with: data.dropFirst(5)) as? [String: Any])
            XCTAssertEqual(config["role"] as? String, mode.displays ? "display" : "controller")
            XCTAssertEqual(config["display"] as? Bool, mode.displays)
            XCTAssertEqual(config["adapt"] as? Bool, false)
        }
        XCTAssertThrowsError(try PCInput.key(13, true).packet(.view))
        XCTAssertThrowsError(try PCInput.move(0, 1).packet(.text))
        XCTAssertThrowsError(try PCInput.text("\0").packet(.desktop))
        XCTAssertThrowsError(try PCInput.text(String(repeating: "文", count: 5500)).packet(.desktop))
        XCTAssertNoThrow(try PCInput.text("中😀\n").packet(.text))
    }

    private func pairForPython() throws -> AppleLoopbackPeer.Pair {
        try AppleLoopbackPeer.external(self).pairForPython()
    }

    #if os(macOS)
    func testPythonVideo() throws {
        guard let damage = ProcessInfo.processInfo.environment["HANDY_TEST_AVC_DAMAGE"] else {
            throw XCTSkip("Run scripts/test_apple_loopback.py via pytest")
        }
        let (port, key, pin) = try pairForPython()
        let repaired = expectation(description: "Lossless reset received")
        let closed = expectation(description: "Session stopped")
        let scenario = ProcessInfo.processInfo.environment["HANDY_TEST_AVC_SCENARIO"]
        let capped = scenario == "coalesced"
        let inFlight = scenario == "inflight"
        let expected: [UInt32] = damage == "1" ? [1, 6] : (capped ? [1, 3, 4, 5, 6] : [1, 2, 3, 4, 5, 6])
        var coalesced = 0
        var seen = [UInt32]()
        var fallback = false
        // Hold exactly one ordinary ACK through a rate boundary. The peer
        // waits for that ACK before sending another access unit, so no
        // timing sleeps or user screen activity are needed.
        let measure: UInt32 = damage == "1" ? 1 : 5
        var sampled = false
        weak var viewer: PCSession?
        let session = PCSession(identity: key, mode: .desktop, pair: false, strategy: .auto) { event in
            switch event {
            case .frame(let frame):
                seen.append(frame.sequence)
                XCTAssertEqual(frame.image.width, frame.sequence < 4 ? 1280 : 321)
                XCTAssertEqual(frame.image.height, frame.sequence < 4 ? 720 : 181)
                if inFlight && frame.sequence == 1 { break }
                if inFlight && frame.sequence == 2 {
                    // A deliberately distant boundary makes this deterministic:
                    // picture 3 must supersede 2 at the UI before this timer.
                    viewer?.presented(1, refreshUS: nil, convertAt: ProcessInfo.processInfo.systemUptime + 60)
                } else if capped && (frame.sequence == 1 || frame.sequence == 4) {
                    // Make the slot long enough for both TLS packets even under load.
                    viewer?.presented(frame.sequence, refreshUS: nil,
                                      convertAt: ProcessInfo.processInfo.systemUptime + 0.25)
                } else if frame.sequence != measure {
                    viewer?.presented(frame.sequence)
                }
                if frame.sequence == 6 { repaired.fulfill() }
            case .metrics(let metrics):
                coalesced = metrics.presentation.coalesced
                fallback = metrics.videoFallback
                if fallback { XCTAssertNil(metrics.rates?.video) }
                if !sampled, seen.last == measure, let video = metrics.rates?.video {
                    XCTAssertTrue((1...(measure == 1 ? 1 : 2)).contains(video.samples))
                    XCTAssertGreaterThan(video.decodeMS, 0)
                    XCTAssertGreaterThan(video.conversionMS, 0)
                    sampled = true
                    viewer?.presented(measure)
                }
            case .closed(let reason):
                XCTAssertEqual(reason, "已断开")
                XCTAssertEqual(seen, expected)
                XCTAssertEqual(fallback, damage == "1")
                XCTAssertEqual(coalesced, capped || inFlight ? 1 : 0)
                XCTAssertTrue(sampled)
                closed.fulfill()
            default: break
            }
        }
        viewer = session
        session.start(host: "127.0.0.1", pin: pin, port: port)
        wait(for: [repaired], timeout: 10)
        session.stop()
        wait(for: [closed], timeout: 3)
    }
    #endif

    @MainActor
    func testApple104PositionsAtWindowsReceiver() async throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HANDY_PC_RC19_FIXTURE"] == "1", let path = env["HANDY_TEST_DIR"],
              let lane = env["HANDY_104_SPLIT"] else {
            throw XCTSkip("Use scripts/check-apple-windows.py --rc15 --rc15-19 --input-only")
        }
        let (port, key, pin) = try pairForPython()
        let folder = URL(fileURLWithPath: path)
        let first = expectation(description: "Keyboard stream")
        let closed = expectation(description: "Disconnected")
        let split = lane == "1"
        var verified = false
        let session = PCSession(identity: key, mode: .desktop, pair: false, split: split) { event in
            switch event {
            case .features(let features):
                XCTAssertTrue(features.input)
                XCTAssertEqual(features.splitInput, split)
                verified = true
            case .frame(let frame):
                if frame.sequence == 1 { first.fulfill() }
            case .closed(let reason):
                XCTAssertEqual(reason, "已断开")
                closed.fulfill()
            default: break
            }
        }
        session.start(host: "127.0.0.1", pin: pin, port: port)
        await fulfillment(of: [first], timeout: 8)
        XCTAssertTrue(verified)
        session.presented(1)
        var keyboard = PCKeyboard()
        func received(_ count: Int) async throws {
            let file = folder.appendingPathComponent("events-\(count)")
            for _ in 0..<300 {
                if FileManager.default.fileExists(atPath: file.path) { return }
                try await Task.sleep(nanoseconds: 10_000_000)
            }
            throw CocoaError(.fileReadUnknown)
        }
        let positions = (UInt16(0)...127).filter(PCKeyLayout.supports)
        XCTAssertEqual(positions.count, 104)
        for (i, position) in positions.enumerated() {
            for down in [true, false] { keyboard.change(position, down: down).forEach(session.input) }
            if (i + 1) % 8 == 0 { try await received((i + 1) * 2) }
        }
        // Main 1, keypad 1, right Control and keypad +. Release on focus loss.
        for key: UInt16 in [18, 83, 62, 69] { keyboard.change(key, down: true).forEach(session.input) }
        session.releaseInputs()
        keyboard.release().forEach(session.input) // late ups must be ignored
        session.input(.text("中文"))
        try await received(positions.count * 2 + 9)
        session.stop()
        await fulfillment(of: [closed], timeout: 3)
    }

    @MainActor
    func testWindowsResolutionAndRestoration() async throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HANDY_PC_RC19_FIXTURE"] == "1", let lane = env["HANDY_RESOLUTION_SPLIT"] else {
            throw XCTSkip("Use scripts/check-apple-windows.py --rc15 --rc15-19 --input-only")
        }
        let (port, key, pin) = try pairForPython()
        let split = lane == "1"
        var latest: PCMetrics?, width: Int?, verified = false, ended = false
        let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                  mode: .desktop, pair: false, split: split, autoReconnect: false) { update in
            switch update {
            case .features(let features):
                verified = features.canChangeResolution && features.splitInput == split
            case .metrics(let metrics): latest = metrics
            case .frame(let frame): width = frame.image.width
            case .displayPending: width = nil
            case .closed: ended = true
            default: break
            }
        }
        func wait(_ condition: () -> Bool) async throws {
            for _ in 0..<400 {
                if condition() { return }
                if ended { break }
                try await Task.sleep(nanoseconds: 20_000_000)
            }
            throw CocoaError(.fileReadUnknown)
        }
        XCTAssertFalse(client.requestDisplayResolution(.hd))
        client.start()
        defer { client.stop() }
        try await wait { verified && width == 80 && latest?.reportedResolution?.width == 80 }
        XCTAssertEqual(latest?.requestedResolution, .original)
        XCTAssertTrue(client.requestDisplayResolution(.tablet))
        try await wait { width == 800 && latest?.reportedResolution?.reason == .nearest }
        XCTAssertEqual(latest?.reportedResolution?.height, 600)
        XCTAssertEqual(latest?.reportedResolution?.adapted, true)
        XCTAssertEqual(latest?.requestedResolution, .tablet)
        XCTAssertTrue(client.requestDisplayRate(.kbps2048))
        try await wait { latest?.reportedRate == .kbps2048 }
        XCTAssertEqual(latest?.requestedResolution, .tablet)
        XCTAssertTrue(client.requestDisplayResolution(.original))
        try await wait { width == 80 && latest?.reportedResolution?.adapted == false }
        XCTAssertEqual(latest?.requestedResolution, .original)
        client.stop()
        XCTAssertFalse(client.requestDisplayResolution(.tablet))
    }

    func testPythonLoopback() throws {
        let (port, key, expected) = try pairForPython()
        let mismatch = expectation(description: "mismatched leaf")
        let wrong = PCSession(identity: key, mode: .desktop, pair: false, deviceKind: clientKind) { event in
            guard case .closed(let reason) = event else { return XCTFail() }
            XCTAssertTrue(reason.contains("证书"), reason)
            mismatch.fulfill()
        }
        wrong.start(host: "127.0.0.1", pin: String(repeating: "0", count: 64), port: port)
        wait(for: [mismatch], timeout: 5)
        let received = expectation(description: "first frame")
        let closed = expectation(description: "stop")
        let viewOnly = ProcessInfo.processInfo.environment["HANDY_TEST_VIEW_ONLY"] == "1"
        let rate: PCDisplayRate = viewOnly ? .kbps512 : .kbps4096
        var sawBudget = false, sawFeatures = false
        let session = PCSession(identity: key, mode: viewOnly ? .view : .desktop, pair: false,
                                strategy: viewOnly ? .auto : .office, rate: rate, deviceKind: clientKind) { event in
            switch event {
            case .features(let features):
                if self.expectsHints { XCTAssertEqual(features.hostKind, .laptop) }
                if viewOnly {
                    XCTAssertEqual(features.input, !features.splitDesktop)
                    XCTAssertFalse(features.splitInput)
                    XCTAssertEqual(features.canReconfigure, false)
                }
                sawFeatures = true
            case .metrics(let metrics):
                XCTAssertEqual(metrics.requestedRate, rate)
                sawBudget = true
            case .frame(let frame):
                XCTAssertEqual(frame.image.width, 80)
                if frame.sequence == 1 { received.fulfill() }
            case .closed(let reason):
                XCTAssertEqual(reason, "已断开")
                XCTAssertTrue(sawFeatures && sawBudget)
                closed.fulfill()
            default: break
            }
        }
        session.start(host: "127.0.0.1", pin: expected, port: port)
        wait(for: [received], timeout: 8)
        session.presented(1)
        session.input(.click(12, 30, 1, true))
        session.input(.click(12, 30, 1, false))
        let bounds = CGRect(x: 0, y: 0, width: 320, height: 320)
        var desktop = PCTouchGesture(surface: .desktop(width: 80, height: 80), bounds: bounds)
        desktop.sample([CGPoint(x: 100, y: 160)]).forEach(session.input)
        desktop.sample([CGPoint(x: 100, y: 160), CGPoint(x: 140, y: 160)]).forEach(session.input)
        desktop.sample([CGPoint(x: 100, y: 112), CGPoint(x: 140, y: 112)], ending: true).forEach(session.input)
        var pad = PCTouchGesture(surface: .trackpad, bounds: bounds)
        pad.sample([CGPoint(x: 100, y: 90), CGPoint(x: 180, y: 90)]).forEach(session.input)
        pad.sample([CGPoint(x: 76, y: 90), CGPoint(x: 156, y: 90)], ending: true).forEach(session.input)
        session.input(.key(65, true))
        session.input(.text("输入😀"))
        Thread.sleep(forTimeInterval: 1.6)
        session.stop()
        wait(for: [closed], timeout: 2)
        withExtendedLifetime((wrong, session)) {}
    }

    func testAppleLargePreview() async throws {
        try await AppleLoopbackPeer.external(self).preview()
    }

    func testAppleEarlyEdit() async throws {
        try await AppleLoopbackPeer.external(self).earlyEdit()
    }

    func testAppleVideoDisplay() async throws {
        try await AppleLoopbackPeer.external(self).video()
    }

    func testAppleCompanionDisplay() async throws {
        try await AppleLoopbackPeer.external(self).display()
    }

    func testAppleControllerClient() async throws {
        try await AppleLoopbackPeer.external(self).controller()
    }

    #if os(macOS)
    @MainActor
    func testMenuPasteHost() async throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HANDY_TEST_MENU_PASTE"] == "1", let path = env["HANDY_TEST_DIR"] else {
            throw XCTSkip("Run --clipboard-menu-fix against the isolated Windows receiver")
        }
        let (port, key, pin) = try pairForPython()
        let board = MacClipboardSyncTests.Board()
        let inline = env["HANDY_TEST_MENU_INLINE"] == "1"
        var offered = false, displayed = false
        let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
            mode: .desktop, pair: false, validateBinding: { true }, autoReconnect: false) { event in
                if case .features(let features) = event {
                    offered = features.clipboard && !features.clipboardSync && !features.macOS
                    XCTAssertEqual(features.inputClipboard, inline)
                }
                if case .frame = event { displayed = true }
            }
        client.clipboardSource = board.source
        defer { client.stop() }
        func waitUntil(_ condition: () -> Bool) async throws {
            let end = ContinuousClock.now + .seconds(6)
            while !condition() && ContinuousClock.now < end { try await Task.sleep(for: .milliseconds(15)) }
            guard condition() else { throw PCClipboardError.unconfirmed }
        }
        client.start()
        try await waitUntil { offered && displayed }
        let folder = URL(fileURLWithPath: path)
        for index in 0..<4 {
            if index == 0 || index == 3 { board.copy("  A中\r\n\n\n\t🙂  ") }
            var results = [Bool]()
            XCTAssertTrue(client.prepareClipboardPaste { results.append($0) })
            try await waitUntil { !results.isEmpty }
            guard results == [true] else { return XCTFail("Expected one confirmed paste") }
            PCKeys.chord([17, 86]).forEach(client.input)
            let marker = folder.appendingPathComponent("pasted-\(index)")
            try await waitUntil { FileManager.default.fileExists(atPath: marker.path) }
            XCTAssertEqual(board.reads, index == 3 ? 2 : 1)
        }
        if inline {
            board.copy("blocked by synthetic lock")
            var denied = [Bool]()
            XCTAssertTrue(client.prepareClipboardPaste { denied.append($0) })
            try await waitUntil { !denied.isEmpty }
            XCTAssertEqual(denied, [false])
            XCTAssertEqual(board.reads, 3)
        }
        XCTAssertEqual(board.writes, 0)
    }

    @MainActor
    func testClipboardSyncHost() async throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HANDY_SYNC_PREVIEW"] == "1" || env["HANDY_SYNC_RC33"] == "1" else {
            throw XCTSkip("Run the RC 33 clipboard loopback or the RC 32 preview")
        }
        let (port, key, pin) = try pairForPython()
        let board = MacClipboardSyncTests.Board()
        var offered = false
        let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
            mode: .desktop, pair: false, validateBinding: { true }, autoReconnect: false) { event in
                if case .features(let features) = event { offered = features.clipboardSync && !features.macOS }
            }
        client.clipboardSource = board.source
        defer { client.stop() }
        func waitUntil(_ condition: () -> Bool) async throws {
            let end = ContinuousClock.now + .seconds(6)
            while !condition() && ContinuousClock.now < end { try await Task.sleep(for: .milliseconds(15)) }
            guard condition() else { throw PCClipboardError.unconfirmed }
        }
        client.start()
        try await waitUntil { offered && client.synchronizingClipboard }
        XCTAssertEqual(board.writes + board.reads, 0)
        let sample = "  A中\r\n\n\n\t🙂  "
        board.copy(sample)
        try await waitUntil { board.text == "menu B" }
        var taps = [Bool]()
        for _ in 0..<4 { XCTAssertTrue(client.prepareClipboardPaste { taps.append($0) }) }
        board.copy(sample)
        XCTAssertTrue(client.prepareClipboardPaste { taps.append($0) })
        try await waitUntil { taps.count == 5 }
        XCTAssertEqual(taps, [true, true, true, true, true])
        XCTAssertEqual(board.writes, 1)
        XCTAssertEqual(board.reads, 2)
    }

    @MainActor
    func testClipboardSyncReturn() async throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HANDY_SYNC_RC33"] == "1", let path = env["HANDY_TEST_DIR"] else {
            throw XCTSkip("Run the isolated Windows RC 33 clipboard checks")
        }
        let (port, key, pin) = try pairForPython()
        let folder = URL(fileURLWithPath: path)
        let board = MacClipboardSyncTests.Board()
        var offered = false
        let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
            mode: .desktop, pair: false, validateBinding: { true }, autoReconnect: false) { event in
                if case .features(let f) = event { offered = f.clipboardSync && f.canPauseDisplay && !f.macOS }
            }
        client.clipboardSource = board.source
        defer { client.stop() }
        func waitFor(_ label: String, _ condition: () -> Bool) async throws {
            let end = ContinuousClock.now + .seconds(5)
            while !condition() && ContinuousClock.now < end { try await Task.sleep(for: .milliseconds(15)) }
            guard condition() else {
                XCTFail("Timed out at " + label)
                throw PCClipboardError.unconfirmed
            }
        }
        func marker(_ name: String) async throws {
            try await waitFor(name) { FileManager.default.fileExists(atPath: folder.appendingPathComponent(name).path) }
        }
        client.start()
        try await waitFor("initial binding") { offered && client.synchronizingClipboard }
        let text = "  A中\r\n\n\n\t🙂  "
        board.copy(text)
        try await marker("receipt-1")
        for index in 1...4 {
            if index == 2 { try await waitFor("menu copy") { board.text == "menu B" } }
            if index == 4 {
                client.enterBackground()
                try await marker("parked")
                XCTAssertFalse(client.synchronizingClipboard)
                board.copy(text)
                client.enterForeground()
                try await waitFor("replacement frame and binding") { client.synchronizingClipboard }
                try await Task.sleep(for: .milliseconds(300))
                XCTAssertEqual(board.reads, 1, "The background copy needs an explicit paste")
            }
            var result = [Bool]()
            XCTAssertTrue(client.prepareClipboardPaste { result.append($0) })
            try await waitFor("paste receipt") { !result.isEmpty }
            guard result == [true] else { return XCTFail("One paste should be accepted") }
            PCKeys.chord([17, 86]).forEach(client.input)
            try await marker("pasted-\(index)")
        }
        XCTAssertEqual(board.reads, 2)
        XCTAssertEqual(board.writes, 1)
    }
    #endif

    @MainActor
    func testPythonLiveRates() async throws {
        let (port, key, pin) = try pairForPython()
        let path = try XCTUnwrap(ProcessInfo.processInfo.environment["HANDY_TEST_DIR"])
        let folder = URL(fileURLWithPath: path)
        let first = expectation(description: "First frame accepted, then idle")
        let partial = expectation(description: "Partial bytes before second frame")
        let stalled = expectation(description: "Back to zero during the paused JPEG")
        let last = expectation(description: "Second frame accepted, then idle")
        var baseline: PCMetrics?, final: PCMetrics?
        var progress = 0, stopped = false
        var bytesIn = 0, bytesOut = 0, media = 0, decoded = 0, accepted = 0
        let link = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                mode: .view, pair: false) { event in
            switch event {
            case .metrics(let m):
                guard let r = m.rates else { return }
                guard let baseline else {
                    if r.isIdle, m.frames == 1, m.presentation.accepted == 1 {
                        XCTAssertEqual(m.mediaReceived, 800)
                        baseline = m
                        first.fulfill()
                    }
                    return
                }
                // With no host status or codec switch, each event is a new local interval.
                bytesIn += r.receivedBytes
                bytesOut += r.sentBytes
                media += r.mediaBytes
                decoded += r.decodedFrames
                accepted += r.acceptedFrames
                if m.frames == 1 {
                    XCTAssertEqual(m.presentation.accepted, 1)
                    XCTAssertEqual(r.decodedFPS, 0)
                    XCTAssertEqual(r.acceptedFPS, 0)
                    XCTAssertEqual(m.sent, baseline.sent)
                    XCTAssertEqual(m.received - baseline.received, media)
                    XCTAssertEqual(m.mediaReceived - baseline.mediaReceived, media)
                    XCTAssertLessThanOrEqual(media, 32773)
                    if progress == 0, media >= 16384 {
                        XCTAssertGreaterThan(r.mediaBytesPerSecond, 0)
                        XCTAssertEqual(r.receivedBytesPerSecond, r.mediaBytesPerSecond)
                        progress = media
                        partial.fulfill()
                    } else if progress > 0, r.isIdle, !stopped {
                        stopped = true
                        stalled.fulfill()
                    }
                } else if m.frames == 2, m.presentation.accepted == 2, r.isIdle, final == nil {
                    final = m
                    last.fulfill()
                }
            case .closed(let reason): XCTFail(reason)
            default: break
            }
        }
        link.start()
        defer { link.stop() }
        await fulfillment(of: [first], timeout: 6)
        try Data().write(to: folder.appendingPathComponent("start-large"))
        await fulfillment(of: [partial], timeout: 4)
        // A separate authenticated upload and download must not inflate desktop rates.
        let files = PCFiles(host: "127.0.0.1", pin: pin, identity: key, port: port)
        let source = folder.appendingPathComponent("other-channel.bin")
        let content = Data(repeating: 71, count: 256 * 1024)
        try content.write(to: source)
        let remote = try await files.upload(source)
        let copy = try await files.download(remote, to: folder)
        XCTAssertNotEqual(copy, source.lastPathComponent)
        XCTAssertEqual(try Data(contentsOf: folder.appendingPathComponent(copy)), content)
        await fulfillment(of: [stalled], timeout: 4)
        try Data().write(to: folder.appendingPathComponent("finish-large"))
        await fulfillment(of: [last], timeout: 5)
        let before = try XCTUnwrap(baseline), after = try XCTUnwrap(final)
        XCTAssertEqual([decoded, accepted], [1, 1])
        XCTAssertEqual(media, 60804)
        XCTAssertEqual(bytesIn, try media + OfficeWire.message(["type": "ping"]).count)
        XCTAssertEqual(bytesOut, try OfficeWire.message(["type": "ack", "sequence": 2]).count + OfficeWire.pong().count)
        XCTAssertEqual(after.received - before.received, bytesIn)
        XCTAssertEqual(after.sent - before.sent, bytesOut)
        XCTAssertEqual(after.mediaReceived, 800 + media)
    }

    @MainActor
    func testPythonBusyDisplay() async throws {
        let env = ProcessInfo.processInfo.environment
        guard let scenario = env["HANDY_TEST_BUSY_DISPLAY"], let path = env["HANDY_TEST_DIR"] else {
            throw XCTSkip("Run scripts/test_apple_loopback.py via pytest")
        }
        let folder = URL(fileURLWithPath: path)
        let resize = scenario == "resize", repair = scenario == "repair"
        let reset = resize || repair
        let final: UInt32 = repair ? 7 : (resize ? 6 : 5)
        let (port, key, pin) = try pairForPython()
        let displayed = expectation(description: "Final frame accepted")
        let reported = expectation(description: "Statistics after cumulative ACK")
        var frames = [UInt32](), updates = [Int](), invalidations = 0
        weak var current: PCConnection?
        // Do not pump the UI queue. The synthetic peer signals after a pong proves that the
        // session queue has processed the whole burst, including the resize when present.
        func occupyUI() {
            current?.input(.key(65, true))
            current?.input(.click(7, 5, 1, true))
            let file = folder.appendingPathComponent("decoded")
            let deadline = ProcessInfo.processInfo.systemUptime + 5
            while !FileManager.default.fileExists(atPath: file.path), ProcessInfo.processInfo.systemUptime < deadline {
                Thread.sleep(forTimeInterval: 0.005)
            }
            XCTAssertTrue(FileManager.default.fileExists(atPath: file.path))
            DispatchQueue.main.async {
                if reset {
                    current?.input(.text("stale"))
                    current?.input(.click(7, 5, 1, false))
                    current?.input(.key(65, false))
                }
                do { try Data().write(to: folder.appendingPathComponent("resumed")) }
                catch { XCTFail("Could not signal the synthetic peer") }
            }
        }
        let link = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                mode: .desktop, pair: false, strategy: repair ? .auto : .office) { event in
            switch event {
            case .displayPending:
                invalidations += 1
                XCTAssertEqual(frames, [1])
            case .frame(let frame):
                frames.append(frame.sequence)
                if frame.sequence == 1 { DispatchQueue.main.async { occupyUI() } }
                if frame.sequence == final {
                    XCTAssertEqual(frame.image.width, resize ? 576 : 128)
                    XCTAssertEqual(frame.x, reset ? 0 : 27)
                    displayed.fulfill()
                }
            case .metrics(let m):
                if (1...24).contains(m.encodeMS), m.frames == 5, m.presentation.accepted == 1 {
                    updates.append(m.encodeMS)
                }
                if m.encodeMS == 900 {
                    let p = m.presentation
                    XCTAssertEqual(m.frames, reset ? 6 : 5)
                    XCTAssertEqual(m.videoFallback, repair)
                    XCTAssertEqual([p.accepted, p.pending, p.peak], [2, 0, 4])
                    XCTAssertEqual(p.coalesced, reset ? 0 : 3)
                    XCTAssertEqual(p.discarded, reset ? 4 : 0)
                    XCTAssertNotNil(p.waitMS)
                    reported.fulfill()
                }
            case .closed(let reason): XCTFail(reason)
            default: break
            }
        }
        current = link
        link.start()
        defer { link.stop() }
        await fulfillment(of: [displayed, reported], timeout: 12)
        XCTAssertEqual(frames, [1, final])
        XCTAssertEqual(invalidations, reset ? 1 : 0)
        XCTAssertEqual(updates, [24])
        link.input(.text("fresh"))
    }

    @MainActor
    func testPythonHelloCheck() async throws {
        guard let port = UInt16(ProcessInfo.processInfo.environment["HANDY_TEST_HELLO_PORT"] ?? "") else {
            throw XCTSkip("Run scripts/test_apple_loopback.py via pytest")
        }
        let ended = expectation(description: "Read-only check stopped after hello")
        var steps = [PCStep]()
        let check = PCHelloCheck(progress: { steps.append($0) }, completed: { reason in
            XCTAssertTrue(reason.contains("未发起配对"))
            XCTAssertFalse(reason.contains("127.0.0.1"))
            ended.fulfill()
        })
        check.start(host: "127.0.0.1", port: port)
        check.start(host: "127.0.0.1", port: port)
        await fulfillment(of: [ended], timeout: 8)
        check.cancel()
        XCTAssertEqual(steps, [.checkingTCP, .connectedTCP, .tls, .hello, .checkedHello])
    }

    @MainActor
    private func checkResumedTouches(_ drag: inout PCTouchGesture, on connection: PCConnection) {
        // Late samples from the portrait canvas and an already queued mouse-up must be inert.
        let late = [CGPoint(x: 144, y: 216)]
        XCTAssertTrue(drag.sample(late).isEmpty)
        XCTAssertTrue(drag.sample(late, ending: true).isEmpty)
        connection.input(.click(28, 40, 1, false))

        // Keep the remote dimensions unchanged. Only the local viewport rotated.
        let landscape = CGRect(x: 0, y: 0, width: 480, height: 320)
        let surface = PCTouchGesture.Surface.desktop(width: 80, height: 80)
        var tap = PCTouchGesture(surface: surface, bounds: landscape)
        let point = [CGPoint(x: 280, y: 96)]
        tap.sample(point).forEach(connection.input)
        tap.sample(point, ending: true).forEach(connection.input)
        var scroll = PCTouchGesture(surface: surface, bounds: landscape)
        scroll.sample([CGPoint(x: 180, y: 160), CGPoint(x: 220, y: 160)]).forEach(connection.input)
        scroll.sample([CGPoint(x: 180, y: 112), CGPoint(x: 220, y: 112)], ending: true).forEach(connection.input)
    }

    @MainActor
    func testPythonLoginBoundary() async throws {
        guard let sample = ProcessInfo.processInfo.environment["HANDY_TEST_LOGIN_BOUNDARY"] else {
            throw XCTSkip("Run the isolated Windows RC 40 login-guard fixture")
        }
        let (port, key, pin) = try pairForPython()
        let split = sample.hasPrefix("v4-"), recovering = sample.hasSuffix("-recovery")
        let closed = expectation(description: "Login must terminate the ordinary client")
        var ready = 0, attempts = 0, pictures = 0
        var interruptions: [PCInterruptionReason] = []
        let connection = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                      mode: .desktop, pair: false, split: split, validateBinding: { true }) { event in
            switch event {
            case .features(let features):
                XCTAssertTrue(recovering && attempts == 0 && features.input)
                XCTAssertEqual(features.splitInput, split)
                ready += 1
            case .frame:
                XCTAssertTrue(recovering && attempts == 0)
                pictures += 1
            case .reconnecting:
                attempts += 1
                XCTAssertTrue(recovering && attempts == 1)
            case .closed(let message):
                XCTAssertTrue(message.contains("暂不支持远程登录 Windows"))
                closed.fulfill()
            case .metrics: break
            default: XCTFail("Unexpected pairing, restored session or input on login")
            }
        }
        connection.onInterruption = { interruptions.append($0) }
        connection.start()
        defer { connection.stop() }
        await fulfillment(of: [closed], timeout: 10)
        XCTAssertEqual(ready, recovering ? 1 : 0)
        XCTAssertEqual(pictures > 0, recovering)
        XCTAssertEqual(attempts, recovering ? 1 : 0)
        XCTAssertEqual(interruptions, recovering ? [.unsupportedLogin] : [])
    }

    @MainActor
    func testPythonReconnect() async throws {
        guard let testCase = ProcessInfo.processInfo.environment["HANDY_TEST_RECONNECT"] else {
            throw XCTSkip("Run scripts/test_apple_loopback.py via pytest")
        }
        let controllerFailure = testCase.hasPrefix("controller-")
        let scenario = controllerFailure ? String(testCase.dropFirst("controller-".count)) : testCase
        let (port, key, pin) = try pairForPython()
        let first = expectation(description: "Initial connection is usable")
        let outcome = expectation(description: "Restored, cancelled or stopped")
        let mode: PCMode = controllerFailure || scenario == "controller" ? .control : .desktop
        var afterClose: XCTestExpectation?
        let touch = scenario == "touch"
        var drag = PCTouchGesture(surface: .desktop(width: 80, height: 80),
                                  bounds: CGRect(x: 0, y: 0, width: 320, height: 480))
        let checkRates = scenario == "desktop" || scenario == "controller"
        let earlyStatus = ProcessInfo.processInfo.environment["HANDY_TEST_EARLY_STATUS"] == "1"
        var sample = checkRates ? expectation(description: "Measured traffic before interruption") : nil
        var fresh = checkRates ? expectation(description: "Fresh metrics after reconnect") : nil
        let beforeLoss = sample, afterLoss = fresh
        var bindingChecks = 0, retries = 0, readyCount = 0
        var firstFrames = [UInt32]()
        var failure: String?
        var summary: PCRecoveryReport?
        var sawReady = false
        var firstLoss: TimeInterval?
        var validate: (() -> Bool)?
        if scenario != "disabled" {
            validate = {
                bindingChecks += 1
                return scenario != "binding"
            }
        }
        weak var current: PCConnection?
        let rate: PCDisplayRate
        switch scenario {
        case "desktop", "controller": rate = .kbps256
        case "busy": rate = .kbps512
        case "flap": rate = .kbps1024
        case "heartbeat": rate = .kbps2048
        default: rate = .kbps4096
        }
        let connection = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                      mode: mode, pair: false, rate: rate,
                                      deviceKind: clientKind, knownV3Hints: expectsHints, validateBinding: validate,
                                      progress: { _ in afterClose?.fulfill() }) { event in
            if let afterClose { afterClose.fulfill(); return }
            switch event {
            case .features(let features):
                if self.expectsHints { XCTAssertEqual(features.hostKind, .laptop) }
                sawReady = false
            case .waitingForInput: XCTFail("Reconnect requires a new input link, not a resume marker")
            case .displayPending: sawReady = false
            case .frame, .controlsReady:
                if sawReady { return }
                sawReady = true
                readyCount += 1
                if case .frame(let frame) = event {
                    firstFrames.append(frame.sequence)
                    if touch {
                        XCTAssertEqual(frame.image.width, 80)
                        XCTAssertEqual(frame.image.height, 80)
                        if readyCount == 2 { current?.input(.move(4, 9)) }
                    }
                }
                if readyCount == 1 { first.fulfill() }
            case .reconnecting(let attempt, let limit, _):
                if firstLoss == nil { firstLoss = ProcessInfo.processInfo.systemUptime }
                retries += 1
                XCTAssertEqual(attempt, retries)
                XCTAssertEqual(limit, 3)
                if touch {
                    let release = drag.cancel()
                    XCTAssertEqual(release, [.button(1, false)])
                    release.forEach { current?.input($0) }
                    XCTAssertTrue(drag.cancel().isEmpty)
                }
                current?.input(.text("stale"))
                current?.resumeInput()
                if scenario == "cancel" { current?.stop(); outcome.fulfill() }
            case .restored(let recovered):
                summary = recovered
                current?.input(.text("before user resumed"))
                if scenario == "flap" {
                    XCTAssertEqual(recovered.interruptions, retries)
                    XCTAssertEqual(recovered.attempts, 1)
                } else { outcome.fulfill() }
            case .closed(let reason):
                failure = reason
                if controllerFailure {
                    afterClose = self.expectation(description: "No callbacks after controller termination")
                    afterClose?.isInverted = true
                }
                outcome.fulfill()
            case .check, .paired, .temporaryPair: XCTFail("No automatic pairing during reconnect")
            case .metrics(let metrics):
                if !mode.displays {
                    XCTAssertNil(metrics.reportedEncodeMS)
                    XCTAssertNil(metrics.hostVideo)
                }
                if scenario != "desktop" || sample != nil {
                    XCTAssertEqual(metrics.requestedRate, mode.displays ? rate : nil)
                } else if readyCount == 2 {
                    XCTAssertEqual(metrics.requestedRate, .kbps512)
                }
                if readyCount == 1, let r = metrics.rates, r.sentBytes > 0, sample != nil {
                    if mode.displays {
                        XCTAssertEqual(metrics.reportedEncodeMS, 71)
                        XCTAssertEqual(metrics.hostVideo?.reason, .encodeFailed)
                        XCTAssertEqual(metrics.hostVideo?.codec, .jpeg)
                        XCTAssertEqual(metrics.hostVideo?.fps, 1)
                        XCTAssertFalse(metrics.videoFallback, "Peer telemetry must not trigger a local decoder error")
                    }
                    if !mode.displays {
                        XCTAssertEqual(r.mediaBytes, 0)
                        XCTAssertEqual(r.decodedFrames, 0)
                    }
                    sample?.fulfill()
                    sample = nil
                } else if readyCount == 2, fresh != nil {
                    XCTAssertNil(metrics.rates)
                    XCTAssertNil(metrics.transport.primaryMS)
                    XCTAssertNil(metrics.transport.inputMS)
                    XCTAssertEqual(metrics.transport.reports, 0)
                    XCTAssertEqual(metrics.feedback.count, 0)
                    // The display may send its own status before or alongside
                    // the restored frame. The old connection's marker (71)
                    // must never appear. Input-only recovery forces an early
                    // status (72) to exercise both timings deterministically.
                    if mode.displays && (earlyStatus || metrics.reportedEncodeMS != nil) {
                        XCTAssertEqual(metrics.reportedEncodeMS, 72)
                        XCTAssertEqual(metrics.hostVideo?.codec, .h264)
                        XCTAssertEqual(metrics.hostVideo?.fps, 60)
                        XCTAssertEqual(metrics.hostVideo?.reason, .motionCost)
                    } else {
                        XCTAssertNil(metrics.reportedEncodeMS)
                        XCTAssertNil(metrics.hostVideo)
                    }
                    fresh?.fulfill()
                    fresh = nil
                }
            }
        }
        current = connection
        connection.start()
        defer { connection.stop() }
        await fulfillment(of: [first], timeout: 6)
        connection.input(.key(65, true))
        if touch {
            drag.sample([CGPoint(x: 48, y: 200)]).forEach(connection.input)
            drag.sample([CGPoint(x: 112, y: 240)]).forEach(connection.input)
        } else {
            connection.input(.button(1, true))
            if controllerFailure {
                var pad = PCTouchGesture(surface: .trackpad, bounds: CGRect(x: 0, y: 0, width: 320, height: 180))
                pad.sample([CGPoint(x: 80, y: 90)]).forEach(connection.input)
                pad.sample([CGPoint(x: 97, y: 81)]).forEach(connection.input)
                pad.sample([CGPoint(x: 97, y: 81), CGPoint(x: 137, y: 81)]).forEach(connection.input)
                pad.sample([CGPoint(x: 121, y: 81), CGPoint(x: 161, y: 81)], ending: true).forEach(connection.input)
            }
        }
        if let beforeLoss { await fulfillment(of: [beforeLoss], timeout: 4) }
        // A controller and a legacy host must never receive a live display config.
        XCTAssertEqual(connection.requestDisplayRate(.kbps512), scenario == "desktop")
        XCTAssertFalse(connection.requestDisplayRate(.kbps512))
        connection.input(.text("before"))
        await fulfillment(of: [outcome], timeout: scenario == "stall" ? 27 : 14)
        if let afterLoss { await fulfillment(of: [afterLoss], timeout: 4) }
        if scenario == "flap" || scenario == "stall" {
            let elapsed = ProcessInfo.processInfo.systemUptime - (try XCTUnwrap(firstLoss))
            let stalled = scenario == "stall"
            let reason = try XCTUnwrap(failure)
            XCTAssertTrue(reason.contains(stalled ? "重连超时" : "已停止重连"), reason)
            XCTAssertGreaterThanOrEqual(elapsed, stalled ? 19.9 : 6.9)
            XCTAssertLessThan(elapsed, stalled ? 25 : 13)
            XCTAssertEqual(bindingChecks, stalled ? 1 : 3)
            XCTAssertEqual(retries, bindingChecks)
            XCTAssertEqual(readyCount, stalled ? 1 : 4)
            XCTAssertEqual(firstFrames, Array(repeating: 1, count: readyCount))
            XCTAssertEqual(summary?.interruptions, stalled ? nil : 3)
            print("Synthetic \(scenario) stopped after \(Int(elapsed * 1000)) ms, attempts \(retries)")
            return
        }
        let shouldRecover = ["desktop", "controller", "busy", "heartbeat", "touch"].contains(scenario)
        if shouldRecover {
            let report = try XCTUnwrap(summary, failure ?? "No recovery")
            let attempts = scenario == "busy" ? 2 : 1
            XCTAssertEqual(report.interruptions, 1)
            XCTAssertEqual(report.attempts, attempts)
            XCTAssertGreaterThanOrEqual(report.elapsedMS, attempts == 1 ? 1000 : 3000)
            XCTAssertEqual(readyCount, 2)
            XCTAssertEqual(firstFrames, mode.displays ? [1, 1] : [])
            XCTAssertEqual(bindingChecks, attempts)
            XCTAssertEqual(retries, attempts)
            print("Synthetic \(scenario) recovery after \(report.elapsedMS) ms, attempts \(attempts)")
            connection.input(.text("still paused"))
            if touch {
                connection.input(.click(1, 1, 1, true))
                connection.input(.click(1, 1, 1, false))
                connection.input(.scrollAt(x: 9, y: 9, vertical: 120, horizontal: 0))
            }
            connection.resumeInput()
            connection.input(.key(65, false))
            if touch { checkResumedTouches(&drag, on: connection) }
            connection.input(.button(1, false))
            connection.input(.key(66, true))
            connection.input(.button(2, true))
            connection.releaseInputs()
            connection.input(.button(2, false))
            connection.input(.text("after"))
            connection.input(.key(67, true))
            connection.stop()
            let directory = try XCTUnwrap(ProcessInfo.processInfo.environment["HANDY_TEST_DIR"])
            let marker = URL(fileURLWithPath: directory).appendingPathComponent("stop-seen")
            for _ in 0..<100 where !FileManager.default.fileExists(atPath: marker.path) {
                try await Task.sleep(nanoseconds: 20_000_000)
            }
            XCTAssertTrue(FileManager.default.fileExists(atPath: marker.path))
            return
        }
        if scenario == "cancel" {
            try await Task.sleep(nanoseconds: 1_250_000_000)
            XCTAssertNil(failure)
        } else {
            let reason = try XCTUnwrap(failure)
            let expected = ["revoked": "撤销", "reauth": "未授权", "rotate": "证书", "binding": "原配对",
                            "stop": "对方已断开", "invalid": "数据无效", "readonly": "只允许查看"]
            if let text = expected[scenario] { XCTAssertTrue(reason.contains(text), reason) }
        }
        if controllerFailure {
            // Late UI actions must not revive a terminal connection or replay input.
            connection.start()
            connection.resumeInput()
            connection.input(.button(1, false))
            connection.input(.key(65, false))
            connection.input(.relative(8, 4))
            connection.input(.text("late"))
            connection.releaseInputs()
            let quiet = try XCTUnwrap(afterClose)
            await fulfillment(of: [quiet], timeout: 1.2)
            XCTAssertTrue(firstFrames.isEmpty)
        }
        XCTAssertEqual(retries, ["cancel", "binding", "rotate", "reauth", "readonly"].contains(scenario) ? 1 : 0)
        XCTAssertEqual(bindingChecks, ["binding", "rotate", "reauth", "readonly"].contains(scenario) ? 1 : 0)
        XCTAssertEqual(readyCount, 1)
        XCTAssertNil(summary)
    }
}
