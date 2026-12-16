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

        if let scene = env["LAB_WINDOW"] {
            try WindowSink.run(dir, key, port, expected, scene: scene, view: env["LAB_VIEW"] == "1")
            return
        }

        let done = DispatchSemaphore(value: 0)
        weak var sink: PCSession?
        var received: [Double] = []
        var split = false
        var sentText = false
        var complete = false
        let client = PCSession(identity: key, mode: .desktop, pair: false, strategy: .auto, rate: .kbps4096) { event in
            switch event {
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
                sink?.presented(frame.sequence)
                let elapsed = now - received[0]
                if !sentText, elapsed >= 0.25 {
                    sentText = true
                    sink?.input(.text("Handy 端侧合成校验"))
                }
                if !complete, elapsed >= 18.5, split {
                    do {
                        try output(["times": received, "split": split], to: dir.appendingPathComponent("sink.json"))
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
}
#endif
