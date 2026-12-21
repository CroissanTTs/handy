#if os(macOS)
import CoreGraphics
import CryptoKit
import Foundation

/// One isolated, synthetic loopback only. No display, capture or input injection.
/// The session queue records the decode time immediately before each frame event.
/// Wait for that queue's close callback before reading the buffers.
enum WindowSink {
    static var decoded = [[Double]]()
    static let eager = ProcessInfo.processInfo.environment["LAB_EAGER_RGB"] == "1"
    static let inPlace = ProcessInfo.processInfo.environment["LAB_IN_PLACE"] == "1"
    private static var withSpare = 0
    private static let measureController = ProcessInfo.processInfo.environment["LAB_REFRESH_LIMIT"] != nil
    private static let lock = NSLock()
    private static var controllerTrace = [[Double]]()
    private static var videoTrace = [[Double]]()

    static func record(_ sequence: UInt32, milliseconds: Double, video: PCVideoFrameTiming?,
                       pending: TimeInterval?, scrollBytes: Int) {
        if measureController {
            let time = labClock()
            lock.withLock {
                controllerTrace.append([Double(sequence), time, milliseconds])
                if scrollBytes > 0 { withSpare += 1 }
                if let video {
                    videoTrace.append([Double(sequence), video.decode * 1000, video.conversion * 1000])
                } else if let pending {
                    videoTrace.append([Double(sequence), pending * 1000, 0, 0])
                }
            }
        } else {
            decoded.append([Double(sequence), milliseconds])
        }
    }

    // The session queue can convert only its newest pending native surface.
    static func converted(_ sequence: UInt32, timing: PCVideoFrameTiming) {
        guard measureController else { return }
        let finished = labClock()
        lock.withLock {
            precondition(videoTrace.last?.first == Double(sequence) && videoTrace.last?.last == 0)
            videoTrace[videoTrace.count - 1] = [Double(sequence), timing.decode * 1000,
                                               timing.conversion * 1000, finished]
        }
    }

    // PCConnection delivers to the main actor while PCSession can still decode.
    static func controllerSamples() -> (all: [[Double]], video: [[Double]], retained: Int) {
        lock.withLock { (controllerTrace, videoTrace, withSpare) }
    }

    static func run(_ dir: URL, _ key: Curve25519.Signing.PrivateKey, _ port: UInt16, _ pin: String,
                    scene: String, view: Bool) throws {
        guard scene == "window" || scene == "weak" else { throw LabError.invalid }
        let first = DispatchSemaphore(value: 0), closed = DispatchSemaphore(value: 0)
        weak var sink: PCSession?
        var split = false, text = false, stopped = false
        var times = [Double]()
        var before: PCFrame?, live: PCFrame?, last: PCFrame?
        let client = PCSession(identity: key, mode: view ? .view : .desktop, pair: false, strategy: .auto,
                               rate: scene == "weak" ? .kbps1024 : .kbps4096) { event in
            switch event {
            case .features(let f):
                split = f.macOS && f.splitDesktop && f.dictionaryTiles && f.splitInput == !view && f.input == !view
            case .frame(let frame):
                let now = labClock()
                guard frame.image.width == 1920, frame.image.height == 1080, frame.includesPixels,
                      frame.sequence == UInt32(times.count + 1) else {
                    closed.signal()
                    return
                }
                times.append(now)
                sink?.presented(frame.sequence)
                let elapsed = now - times[0]
                if elapsed < 7 { before = frame }
                if live == nil, (10.5..<14).contains(elapsed) { live = frame }
                last = frame
                if times.count == 1 { first.signal() }
                // Attempt the same input in view-only mode. The host must see zero.
                if !text, elapsed >= 0.25 {
                    text = true
                    sink?.input(.text("Handy 端侧合成校验"))
                }
            case .closed(let reason):
                stopped = reason == "已断开"
                closed.signal()
            default: break
            }
        }
        sink = client
        client.start(host: "127.0.0.1", pin: pin, port: port)
        guard first.wait(timeout: .now() + 14) == .success,
              closed.wait(timeout: .now() + (scene == "weak" ? 29.5 : 23.7)) == .timedOut else {
            throw LabError.invalid
        }
        client.stop()
        guard closed.wait(timeout: .now() + 5) == .success, stopped, text, split,
              let before, let live, let last, decoded.count == times.count else { throw LabError.invalid }
        let reference = try Data(contentsOf: dir.deletingLastPathComponent().appendingPathComponent("still"))
        try output(["times": times, "decode": decoded, "split": split, "view": view,
                    "before": try compare(before, to: reference),
                    "live": try compare(live, to: reference),
                    "last": try compare(last, to: reference)], to: dir.appendingPathComponent("sink.json"))
    }

    // Retain three immutable CGImages. Compare after disconnect to keep the
    // RGB scan out of the ACK path. Ignore the X byte in the synthetic BGRX.
    private static func compare(_ frame: PCFrame, to reference: Data) throws -> [String: Int] {
        let flags = CGImageAlphaInfo.noneSkipFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue
        guard reference.count == 1920 * 1080 * 4, let space = CGColorSpace(name: CGColorSpace.sRGB),
              let context = CGContext(data: nil, width: 1920, height: 1080, bitsPerComponent: 8,
                                      bytesPerRow: 1920 * 4, space: space, bitmapInfo: flags),
              let bytes = context.data?.assumingMemoryBound(to: UInt8.self) else { throw LabError.invalid }
        context.draw(frame.image, in: CGRect(x: 0, y: 0, width: 1920, height: 1080))
        var inside = 0, margin = 0, outside = 0
        withExtendedLifetime(context) {
            reference.withUnsafeBytes { (raw: UnsafeRawBufferPointer) in
                let expected = raw.bindMemory(to: UInt8.self)
                for y in 0..<1080 {
                    for x in 0..<1920 {
                        let i = (y * 1920 + x) * 4
                        if bytes[i] == expected[i], bytes[i+1] == expected[i+1], bytes[i+2] == expected[i+2] { continue }
                        if (853..<1493).contains(x), (360..<720).contains(y) { inside += 1 }
                        else if (832..<1536).contains(x), (320..<768).contains(y) { margin += 1 }
                        else { outside += 1 }
                    }
                }
            }
        }
        return ["sequence": Int(frame.sequence), "inside": inside, "margin": margin, "outside": outside]
    }
}
#endif
