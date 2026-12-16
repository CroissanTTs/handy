#if os(macOS)
import Foundation

// Linked only into the lab's copy of the Swift receiver. Capture sizes and
// timestamps on successful Network.framework write completion, never payloads.
@MainActor
enum PacketProbe {
    static var records: [[Any]] = []
    static var times: [[Double]] = []
    static var acks: [[Double]] = []
    static var sleeps: [[Double]] = []
    static var headers: [[Int]] = []
    static func wrote(_ wire: Data, sequence: UInt32) {
        records.append([labClock(), wire.count, String(UnicodeScalar(wire[4]))])
        var fields = [Int(sequence), Int(wire[5])]
        if wire[5] != 1 {
            for i in stride(from: 20, through: 26, by: 2) {
                fields.append(Int(wire[i]) * 256 + Int(wire[i+1]))
            }
        }
        headers.append(fields)
    }
}

@MainActor
private final class HostProbe {
    let path: URL
    let nonce: String
    let pictures: Pictures
    var receiver: MacReceiver?
    var pressed: Int?
    var reviews = 0, pairs = 0, streams = 0, texts = 0, clicks = 0, incorrect = 0
    var peak = 0, repairs = 0, skipped = 0
    var fallback = false
    var hardware: Bool?

    init(_ directory: URL, _ scenario: String, _ token: String) throws {
        guard MacFrameWindow.fpsLimit == (scenario == "trial60" ? 60 : 30) else { throw LabError.invalid }
        path = directory
        nonce = token
        pictures = try Pictures(directory.deletingLastPathComponent(), scenario)
    }

    func start() throws {
        receiver = try MacReceiver(identity: MacHostIdentity(), loopback: true, allowInput: true,
                                   capture: { [unowned self] in try pictures.capture() },
                                   input: { [weak self] in self?.apply($0) },
                                   event: { [weak self] in self?.receive($0) })
        receiver?.start()
    }

    func apply(_ event: PCInput?) {
        switch event {
        case nil:
            if pressed != nil { incorrect += 1 }
            pressed = nil
        case .text(let text):
            if text == "Handy 端侧合成校验" { texts += 1 } else { incorrect += 1 }
        case .click(let x, let y, let button, let down):
            guard x == 32, y == 32, button == (clicks % 2 == 0 ? 1 : 3),
                  down ? pressed == nil : pressed == button else { incorrect += 1; return }
            pressed = down ? button : nil
            if !down {
                clicks += 1
                pictures.marker = button == 1 ? 0xffff0000 : 0xff00ff00
            }
        default: incorrect += 1
        }
    }

    func receive(_ event: MacHostEvent) {
        switch event {
        case .listening(let port):
            guard let receiver else { return }
            try? output(["port": Int(port), "leaf": receiver.certificateFingerprint],
                        to: path.appendingPathComponent("listener"))
        case .review(let id, _, let code):
            reviews += 1
            guard reviews == 1 else { receiver?.decide(id, allow: false); incorrect += 1; return }
            let expected = proof(code, nonce: nonce)
            Task { @MainActor [weak self] in
                guard let self else { return }
                let url = path.appendingPathComponent("proof")
                for _ in 0..<240 {
                    if let response = try? Data(contentsOf: url) {
                        receiver?.decide(id, allow: response == expected)
                        return
                    }
                    try? await Task.sleep(nanoseconds: 30_000_000)
                }
                receiver?.decide(id, allow: false)
            }
        case .authorized: pairs += 1
        case .sharing:
            streams += 1
            pictures.restart()
        case .metrics(let m):
            peak = max(peak, m.peakPendingFrames)
            skipped = max(skipped, m.skipped)
            repairs = max(repairs, m.repairFrames)
            if let h = m.hardwareVideo { hardware = h }
            fallback = fallback || m.videoFallback
        case .disconnected: break
        default: incorrect += 1
        }
    }

    func finish() throws {
        receiver?.stop()
        var data: [String: Any] = ["packets": PacketProbe.records, "ack": PacketProbe.acks,
            "headers": PacketProbe.headers,
            "source_hz": pictures.sourceHz, "fps_limit": MacFrameWindow.fpsLimit,
            "times": PacketProbe.times, "sleeps": PacketProbe.sleeps,
            "pairs": pairs, "reviews": reviews, "streams": streams, "texts": texts, "clicks": clicks,
            "incorrect": incorrect, "peak": peak, "skipped": skipped, "repairs": repairs, "fallback": fallback]
        if let hardware { data["hardware"] = hardware }
        try output(data, to: path.appendingPathComponent("host.json"))
    }
}

@main
enum MobileLabHost {
    @MainActor static func main() async throws {
        let args = CommandLine.arguments
        guard args.count == 4, let _ = UUID(uuidString: args[3]) else { throw LabError.invalid }
        let dir = URL(fileURLWithPath: args[1], isDirectory: true)
        let host = try HostProbe(dir, args[2], args[3])
        try host.start()
        let until = labClock() + 140
        while labClock() < until && !FileManager.default.fileExists(atPath: dir.appendingPathComponent("end").path) {
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        try host.finish()
    }
}
#endif
