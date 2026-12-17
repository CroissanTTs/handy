#if os(macOS)
import CryptoKit
import Foundation

/// Timing control for HostProbe. Immediately acknowledge each decoded frame.
/// No window exists here. Do not use this sink as evidence of rendered FPS.
@main
private struct ClockSink {
    static func main() throws {
        let env = ProcessInfo.processInfo.environment
        guard let root = env["LAB_CLOCK_DIR"], let nonce = env["LAB_NONCE"], UUID(uuidString: nonce) != nil,
              let expected = env["LAB_LEAF"], let port = UInt16(env["LAB_PORT"] ?? ""), port > 1024 else {
            throw LabError.invalid
        }
        let dir = URL(fileURLWithPath: root)
        let key = Curve25519.Signing.PrivateKey()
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

        if env["LAB_POINTER"] == "1" {
            try pointer(dir, key, port, expected)
            return
        }
        if let scene = env["LAB_WINDOW"] {
            try WindowSink.run(dir, key, port, expected, scene: scene, view: env["LAB_VIEW"] == "1")
            return
        }

        let done = DispatchSemaphore(value: 0)
        weak var sink: PCSession?
        var received: [Double] = []
        var sequences: [UInt32] = []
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
                if !sentText, elapsed >= 0.25 {
                    sentText = true
                    sink?.input(.text("Handy 端侧合成校验"))
                }
                if !complete, elapsed >= 18.5, split {
                    do {
                        var payload: [String: Any] = ["times": received, "split": split, "sequences": sequences,
                                                      "decode": WindowSink.decoded]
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
