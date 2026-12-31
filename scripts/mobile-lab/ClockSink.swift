#if os(macOS)
import CryptoKit
import Foundation

/// Acknowledge immediately for decoder tests, or use PCConnection's actual
/// main-actor presentation and acknowledgement path for a controller test.
/// No window exists here. Do not use this sink as evidence of rendered FPS.
@main
private struct ClockSink {
    @MainActor
    static func main() async throws {
        let env = ProcessInfo.processInfo.environment
        guard let root = env["LAB_CLOCK_DIR"], let nonce = env["LAB_NONCE"], UUID(uuidString: nonce) != nil,
              let expected = env["LAB_LEAF"], let port = UInt16(env["LAB_PORT"] ?? ""), port > 1024 else {
            throw LabError.invalid
        }
        let dir = URL(fileURLWithPath: root)
        let key = Curve25519.Signing.PrivateKey()
        try enroll(dir, key, port, expected, nonce)

        if let raw = env["LAB_REFRESH_LIMIT"] {
            guard let n = Int(raw), let limit = PCRefreshLimit(rawValue: n),
                  env["LAB_POINTER"] == nil, env["LAB_WINDOW"] == nil, env["LAB_WINDOWS"] == nil else {
                throw LabError.invalid
            }
            try await controller(dir, key, port, expected, limit)
            return
        }

        if env["LAB_POINTER"] == "1" {
            try pointer(dir, key, port, expected)
            return
        }
        if let scene = env["LAB_WINDOW"] {
            try WindowSink.run(dir, key, port, expected, scene: scene, view: env["LAB_VIEW"] == "1")
            return
        }

        try immediate(dir, key, port, expected, env)
    }

    // These two control paths use only PCSession's serial queue. Keep their
    // synchronous waits separate from PCConnection's main-actor callbacks.
    private static func enroll(_ dir: URL, _ key: Curve25519.Signing.PrivateKey,
                               _ port: UInt16, _ expected: String, _ nonce: String) throws {
        var matched = false
        let paired = DispatchSemaphore(value: 0)
        let pair = PCSession(identity: key, mode: .desktop, pair: true) { event in
            switch event {
            case .check(let code):
                try? proof(code, nonce: nonce).write(to: dir.appendingPathComponent("proof"), options: .atomic)
            case .paired(let fp): matched = fp == expected
            case .closed: paired.signal()
            default: break
            }
        }
        pair.start(host: "127.0.0.1", pin: nil, port: port)
        guard paired.wait(timeout: .now() + 12) == .success, matched else { throw LabError.invalid }
    }

    private static func immediate(_ dir: URL, _ key: Curve25519.Signing.PrivateKey,
                                  _ port: UInt16, _ expected: String, _ env: [String: String]) throws {
        let done = DispatchSemaphore(value: 0)
        weak var sink: PCSession?
        var received: [Double] = []
        var sequences: [UInt32] = []
        let checkStop = env["LAB_MARK_STOP"] == "1"
        var terminal: [UInt32] = []
        var split = false
        var sentText = false
        var complete = false
        var report: PCHostVideoStatus?
        guard let strategy = PCStrategy(rawValue: env["LAB_STRATEGY"] ?? "auto") else { throw LabError.invalid }
        let client = PCSession(identity: key, mode: .desktop, pair: false, strategy: strategy, rate: .kbps4096,
                               deviceKind: env["LAB_STRATEGY"] == nil ? nil : .pro) { event in
            switch event {
            case .metrics(let metrics): report = metrics.hostVideo
            case .features(let f):
                split = f.splitDesktop && f.splitInput && f.dictionaryTiles &&
                    f.macOS == (env["LAB_WINDOWS"] != "1")
            case .frame(let frame):
                let now = labClock()
                guard frame.image.width == 1920, frame.image.height == 1080 else {
                    done.signal()
                    return
                }
                if !frame.includesPixels && env["LAB_WINDOWS"] == "1" {
                    sink?.presented(frame.sequence)
                    return
                }
                guard frame.includesPixels else { done.signal(); return }
                received.append(now)
                sequences.append(frame.sequence)
                sink?.presented(frame.sequence)
                let elapsed = now - received[0]
                if checkStop, elapsed >= 17, labStopMarker(frame.image) { terminal.append(frame.sequence) }
                if !sentText, elapsed >= 0.25 {
                    sentText = true
                    sink?.input(.text("Handy 端侧合成校验"))
                }
                if !complete, elapsed >= (checkStop ? 19.3 : 18.5), split {
                    do {
                        var payload: [String: Any] = ["times": received, "split": split, "sequences": sequences,
                                                      "decode": WindowSink.decoded]
                        if checkStop { payload["terminal"] = terminal }
                        if let status = report?.labStatus { payload["host_status"] = status }
                        try output(payload, to: dir.appendingPathComponent("sink.json"))
                        complete = true
                    } catch { /* Missing output rejects the entire trial. */ }
                    done.signal()
                }
            case .closed: done.signal()
            default: break
            }
        }
        sink = client
        client.start(host: "127.0.0.1", pin: expected, port: port)
        guard done.wait(timeout: .now() + 34) == .success, complete else { throw LabError.invalid }
        client.stop()
    }

    @MainActor
    private static func controller(_ dir: URL, _ key: Curve25519.Signing.PrivateKey,
                                   _ port: UInt16, _ pin: String, _ limit: PCRefreshLimit) async throws {
        var times = [Double](), sequences = [UInt32]()
        var sentText = false, split = false, failed = false, finished = false
        var usage = [[UInt64]]()
        let clicks = try ProcessInfo.processInfo.environment["LAB_CLICK_ECHO"] == "1" ? LabVideoClicks() : nil
        guard !WindowSink.eager || limit == .thirty else { throw LabError.invalid }
        let spec = ProcessInfo.processInfo.environment["LAB_CAPTURE"]
        let size = (spec ?? "1920x1080").split(separator: "x").compactMap { Int($0) }
        guard size.count == 2, (1280...1920).contains(size[0]), (720...1080).contains(size[1]),
              spec == nil || (limit.rawValue == 60 && spec == "\(size[0])x\(size[1])")
        else { throw LabError.invalid }
        weak var sink: PCConnection?
        let client = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                  mode: .desktop, pair: false, strategy: .auto, rate: .kbps4096,
                                  refresh: limit, autoReconnect: false) { event in
            switch event {
            case .features(let features):
                split = features.macOS && features.splitDesktop && features.splitInput && features.dictionaryTiles
            case .frame(let frame):
                let time = labClock()
                guard split, frame.image.width == size[0], frame.image.height == size[1],
                      frame.includesPixels else { failed = true; return }
                times.append(time)
                sequences.append(frame.sequence)
                if let clicks, !clicks.record(frame.image) { failed = true; return }
                let elapsed = time - times[0]
                if usage.count < 2, elapsed >= (usage.isEmpty ? 2 : 18) {
                    let cost = controllerUsage()
                    usage.append([UInt64(frame.sequence), cost.cpu_us, cost.energy_nj,
                                  cost.instructions, cost.cycles, cost.pcycles])
                }
                if !sentText && elapsed >= 0.25 {
                    sentText = true
                    sink?.input(.text("Handy 端侧合成校验"))
                }
                if elapsed >= 18.5 { finished = true }
            case .closed, .check, .reconnecting, .paired: failed = true
            default: break
            }
        }
        sink = client
        defer { client.stop() }
        let start = labClock()
        client.start()
        while !finished && !failed && labClock() - start < 34 {
            if let clicks, let first = times.first, clicks.pending {
                try await clicks.next(from: first) { client.input($0) }
            } else {
                try await Task.sleep(nanoseconds: 50_000_000)
            }
        }
        guard finished, !failed, sentText, split else { throw LabError.invalid }
        let samples = WindowSink.controllerSamples()
        var data: [String: Any] = ["times": times, "sequences": sequences, "split": split,
                                   "refresh_limit": limit.rawValue, "controller_decode": samples.all,
                                   "video_stages": samples.video, "eager_rgb": WindowSink.eager, "usage": usage]
        if let clicks {
            data["click_sent"] = clicks.sent
            data["click_markers"] = clicks.markers
        }
        if spec != nil {
            data["capture"] = size
            data["in_place"] = WindowSink.inPlace
            data["with_spare"] = samples.retained
        }
        try output(data, to: dir.appendingPathComponent("sink.json"))
    }

    /// A real split PCSession carries only generated coordinates. The host
    /// returns x over the display lane on a cached, stationary 1080p image.
    private static func pointer(_ directory: URL, _ key: Curve25519.Signing.PrivateKey,
                                _ port: UInt16, _ expected: String) throws {
        let ready = DispatchSemaphore(value: 0)
        let lock = NSLock()
        var split = false, started = false, invalid = false
        var echoes = [[Double]]()
        weak var sink: PCSession?
        let client = PCSession(identity: key, mode: .desktop, pair: false, strategy: .auto, rate: .kbps4096) { event in
            lock.withLock {
                switch event {
                case .features(let f):
                    split = f.splitDesktop && f.splitInput && f.dictionaryTiles && f.macOS
                case .frame(let frame):
                    let now = labClock()
                    guard frame.image.width == 1920, frame.image.height == 1080,
                          frame.visible, frame.y == 540, split else {
                        invalid = true
                        ready.signal()
                        return
                    }
                    sink?.presented(frame.sequence)
                    if !started {
                        started = true
                        ready.signal()
                    }
                    if !frame.includesPixels { echoes.append([Double(frame.x), now]) }
                case .closed:
                    invalid = true
                    ready.signal()
                default: break
                }
            }
        }
        sink = client
        client.start(host: "127.0.0.1", pin: expected, port: port)
        defer { client.stop() }
        guard ready.wait(timeout: .now() + 12) == .success, lock.withLock({ started && !invalid }) else {
            throw LabError.invalid
        }
        client.input(.text("Handy 端侧合成校验"))
        let origin = labClock()
        var moves = [[Double]]()
        var x = 1
        while x <= 1120 {
            let remaining = origin + Double(x) / 60 - labClock()
            if remaining > 0 { Thread.sleep(forTimeInterval: remaining) }
            let now = labClock()
            // Do not issue a burst to catch up after the process was descheduled.
            x = max(x, Int(60 * (now - origin)))
            guard x <= 1120 else { break }
            moves.append([Double(x), now])
            client.input(.move(x, 540))
            x += 1
        }
        Thread.sleep(forTimeInterval: 0.15)
        try lock.withLock {
            guard !invalid, split, !echoes.isEmpty else { throw LabError.invalid }
            try output(["moves": moves, "echoes": echoes, "split": split], to: directory.appendingPathComponent("sink.json"))
        }
    }
}
#endif
