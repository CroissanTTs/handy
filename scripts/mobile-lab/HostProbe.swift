#if os(macOS)
import Foundation
import VideoToolbox

#if HANDY_SMOOTH_LAB
enum LabVideo {
    static let copyVideo = CommandLine.arguments.last == "--copy-video"
    static let ordinaryTiles = CommandLine.arguments.last == "ordinary"
    static let freshOffset = CommandLine.arguments.last == "fresh"
    // Submit all real pictures to the usual encoder except for the second
    // tick of the first full-screen video. The normal receiver handles its
    // completion, presentation ACKs, retries and bandwidth unchanged.
    static let submit: MacVideoEncoder.Submit = {
        guard CommandLine.arguments.last == "--drop-one" else { return MacVideoEncoder.submit }
        var injected = false // One synthetic connection, one encoder owner at a time.
        return { session, buffer, time, duration, props, info, done in
            if !injected && time.value == 1 {
                injected = true
                done(noErr, .frameDropped, nil)
                return noErr
            }
            return MacVideoEncoder.submit(session, buffer, time, duration, props, info, done)
        }
    }()
}
#endif

// Linked only into the lab's copy of the Swift receiver. Capture sizes and
// timestamps on successful Network.framework write completion, never payloads.
@MainActor
enum PacketProbe {
    static var records: [[Any]] = []
    static var usage = [[UInt64]]()
    static var surfaces = [Int]()
    static var times: [[Double]] = []
    static var acks: [[Double]] = []
    static var refresh: [[Double]] = []
    static var sleeps: [[Double]] = []
    static var headers: [[Int]] = []
    static var starts: [[Double]] = []
    // Reuse the next sequence for a capture that produced no wire packet.
    static var unchanged: [[Double]] = []
    static var receipts: [[Double]] = []
    static var keyframes: [Int] = []
    static var copies: [Int] = []
    static func sample(_ number: UInt32, _ started: Double, _ captured: Double, _ now: Double) {
        let timestamp = labClock()
        times.append([timestamp, 1000*(captured-started), 1000*(now-captured)])
        starts.append([Double(number), timestamp-(now-started)])
    }
    static func acknowledged(_ number: UInt32?, after elapsed: Double, refreshUS: Int?) {
        let timestamp = labClock()
        if let refreshUS { refresh.append([timestamp, Double(refreshUS) / 1000]) }
        acks.append([timestamp, elapsed * 1000])
        if let number { receipts.append([Double(number), timestamp]) }
    }
    static func wrote(_ wire: Data, sequence: UInt32, pooled: Bool) {
        let stamp = labClock()
        records.append([stamp, wire.count, String(UnicodeScalar(wire[4]))])
        if pooled { surfaces.append(Int(sequence)) }
        if usage.count < 2, let first = records.first?[0] as? Double,
           stamp - first >= (usage.isEmpty ? 2 : 18) {
            let cost = controllerUsage()
            usage.append([UInt64(sequence), cost.cpu_us, cost.energy_nj,
                          cost.instructions, cost.cycles, cost.pcycles])
        }
        if wire[4] == OfficeWire.Kind.h264.rawValue && wire[6] & 1 != 0 { keyframes.append(Int(sequence)) }
        if wire[4] == OfficeWire.Kind.tiles.rawValue && wire[21] != 0 { copies.append(Int(sequence)) }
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
    #if HANDY_SMOOTH_LAB
    let cadence = MacStreamCadence.smooth
    var series: CaptureSeries?
    #else
    let cadence = MacStreamCadence.standard
    #endif
    var receiver: MacReceiver?
    private var testingPaste = false
    private var pairedPaste = false
    private var writes = 0, keyEvents = 0, mirrored = 0

    private var testClipboard: MacClipboardAccess {
        MacClipboardAccess(read: { throw PCClipboardError.denied }, write: { [unowned self] value in
            if value.text.utf8.elementsEqual(LabPaste.mirroredText.utf8), value.runs.isEmpty,
               self.writes == 0, self.keyEvents == 0, self.mirrored == 0 {
                self.mirrored += 1
                let marker = self.path.appendingPathComponent(self.nonce).appendingPathComponent("mirrored")
                try Data().write(to: marker, options: .atomic)
                // The short-text case must reuse this write even after the receipt.
                if !LabPaste.short { return }
            }
            let samples = [LabPaste.short ? LabPaste.sentence : LabPaste.button, LabPaste.provider, "not committed"]
            guard self.writes < samples.count, value.text.utf8.elementsEqual(samples[self.writes].utf8),
                  value.runs.isEmpty,
                  self.keyEvents == self.writes * 4 else {
                self.incorrect += 1
                throw PCClipboardError.content
            }
            self.writes += 1
            if self.writes == 3 { throw PCClipboardError.denied }
        })
    }
    var pressed: Int?
    var reviews = 0, pairs = 0, streams = 0, texts = 0, clicks = 0, incorrect = 0
    var pauses = 0, resumes = 0, extraSamples = 0
    private var sampleAtPause: Int?
    var peak = 0, repairs = 0, skipped = 0
    var videoSkips = 0, firstSkipAfter = 0
    var fallback = false
    var hardware: Bool?
    var applied: [[Double]] = []
    var clickApplied: [Double] = []

    init(_ directory: URL, _ scenario: String, _ token: String) throws {
        let smooth = ["trial60", "full60", "scroll60", "drag60", "echo60", "pointer60"].contains(scenario)
        guard (cadence == .smooth) == smooth else { throw LabError.invalid }
        path = directory
        nonce = token
        pictures = try Pictures(directory.deletingLastPathComponent(), scenario)
    }

    func start(paste: Bool) throws {
        testingPaste = paste
        let identity = try MacHostIdentity()
        pairedPaste = paste && ProcessInfo.processInfo.environment["LAB_PASTE_BOUND"] == "1"
        let book = pairedPaste ? try MacPairings(host: identity.fingerprint, data: nil) { _, _ in } : nil
        receiver = try MacReceiver(identity: identity, loopback: true, allowInput: true,
                                   clipboard: paste ? testClipboard : nil, cadence: cadence, pairings: book,
                                   onDisplayPause: { [weak self] paused in
            guard let self else { return }
            if paused {
                self.pauses += 1
                self.sampleAtPause = PacketProbe.starts.count
                if self.testingPaste {
                    let file = self.path.appendingPathComponent(self.nonce).appendingPathComponent("parked")
                    do { try Data().write(to: file, options: .atomic) }
                    catch { self.incorrect += 1 }
                }
            } else if let start = self.sampleAtPause {
                self.resumes += 1
                self.extraSamples += PacketProbe.starts.count - start
                self.sampleAtPause = nil
            }
        }, capture: { [unowned self] in
            #if HANDY_SMOOTH_LAB
            if let series = self.series { return series.capture(at: labClock()) }
            #endif
            return try self.pictures.capture()
        },
                                   input: { [weak self] in self?.apply($0) },
                                   event: { [weak self] in self?.receive($0) })
        receiver?.start()
    }

    func apply(_ event: PCInput?) {
        switch event {
        case nil:
            if pressed != nil { incorrect += 1 }
            pressed = nil
        case .key(let code, let down) where testingPaste:
            let chord: [PCInput] = [.key(91, true), .key(86, true), .key(86, false), .key(91, false)]
            guard keyEvents < 8, writes == keyEvents / 4 + 1,
                  chord[keyEvents % 4] == .key(code, down) else { incorrect += 1; return }
            keyEvents += 1
            if keyEvents == 4 || keyEvents == 8 {
                let file = path.appendingPathComponent(nonce).appendingPathComponent(keyEvents == 4 ? "first" : "pasted")
                // Both fixtures run on the same Mac and share its monotonic clock.
                let released = labClock()
                do { try Data(String(released).utf8).write(to: file, options: .atomic) }
                catch { incorrect += 1 }
            }
        case .text(let text):
            if text == "Handy 端侧合成校验" { texts += 1 } else { incorrect += 1 }
        case .move(let x, let y):
            guard pictures.movingPointer, x > pictures.pointerX, x < 1920, y == 540 else {
                incorrect += 1
                return
            }
            pictures.pointerX = x
            applied.append([Double(x), labClock()])
        case .click(let x, let y, let button, let down):
            guard x == 32, y == 32, button == (clicks % 2 == 0 ? 1 : 3),
                  down ? pressed == nil : pressed == button else { incorrect += 1; return }
            pressed = down ? button : nil
            if !down {
                clicks += 1
                clickApplied.append(labClock())
                if pictures.videoClick != nil { pictures.videoClick = clicks }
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
                        if self.pairedPaste && response == expected {
                            do { try self.receiver?.remember(id) } catch { self.incorrect += 1 }
                        } else { self.receiver?.decide(id, allow: response == expected) }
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
            if videoSkips == 0 && m.skippedVideoFrames > 0 { firstSkipAfter = m.videoFrames }
            videoSkips = max(videoSkips, m.skippedVideoFrames)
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
            "headers": PacketProbe.headers, "starts": PacketProbe.starts, "receipts": PacketProbe.receipts,
            "keyframes": PacketProbe.keyframes, "copies": PacketProbe.copies,
            "click_applied": clickApplied,
            "pauses": pauses, "resumes": resumes, "paused_samples": extraSamples,
            "source_hz": pictures.sourceHz, "fps_limit": cadence.rawValue,
            "times": PacketProbe.times, "sleeps": PacketProbe.sleeps, "refresh": PacketProbe.refresh,
            "pairs": pairs, "reviews": reviews, "streams": streams, "texts": texts, "clicks": clicks,
            "video_skips": videoSkips, "first_skip_after": firstSkipAfter,
            "incorrect": incorrect, "peak": peak, "skipped": skipped, "repairs": repairs, "fallback": fallback]
        #if HANDY_SMOOTH_LAB
        data["unchanged"] = PacketProbe.unchanged
        data["usage"] = PacketProbe.usage
        data["surfaces"] = PacketProbe.surfaces
        data["copy_video"] = LabVideo.copyVideo
        if let series { data["capture"] = series.receipt }
        #endif
        if testingPaste {
            data["writes"] = writes
            data["mirrored"] = mirrored
            data["keys"] = keyEvents
        }
        if let digest = pictures.preparedDigest { data["source_rgb_sha256"] = digest }
        if let hardware { data["hardware"] = hardware }
        if pictures.movingPointer { data["applied"] = applied }
        try output(data, to: path.appendingPathComponent("host.json"))
    }
}

@main
enum MobileLabHost {
    @MainActor static func main() async throws {
        let args = CommandLine.arguments
        let dropOne = args.count == 5 && args[2] == "full60" && args[4] == "--drop-one"
        let clickEcho = args.count == 5 && args[2] == "full60" && args[4] == "--click-echo"
        let paste = args.count == 5 && args[2] == "link" && args[4] == "--paste"
        #if HANDY_SMOOTH_LAB
        let copying = args.count == 5 && ["full60", "drag60", "scroll60"].contains(args[2]) && LabVideo.copyVideo
        let capture = args.count == 8 && args[4] == "--capture" && ["full60", "drag60", "scroll60"].contains(args[2])
        #else
        let copying = false, capture = false
        #endif
        let prepared = (5...6).contains(args.count) && args[4] == "--prepared-motion"
        guard args.count == 4 || dropOne || paste || copying || capture || clickEcho || prepared,
              UUID(uuidString: args[3]) != nil else { throw LabError.invalid }
        let dir = URL(fileURLWithPath: args[1], isDirectory: true)
        let host = try HostProbe(dir, args[2], args[3])
        #if HANDY_SMOOTH_LAB
        if capture {
            guard let w = Int(args[5]), let h = Int(args[6]), !["ordinary", "fresh"].contains(args[7]) || args[2] == "scroll60"
            else { throw LabError.invalid }
            host.series = try CaptureSeries(host.pictures, width: w, height: h, policy: args[7])
        }
        #endif
        if clickEcho { host.pictures.videoClick = 0 }
        if prepared {
            try host.pictures.prepareMotion(height: args.count == 6 ? Int(args[5]) ?? 0 : 1080)
        }
        try host.start(paste: paste)
        let until = labClock() + 140
        while labClock() < until && !FileManager.default.fileExists(atPath: dir.appendingPathComponent("end").path) {
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        try host.finish()
    }
}
#endif
