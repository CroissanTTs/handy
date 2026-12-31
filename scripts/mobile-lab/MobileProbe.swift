#if targetEnvironment(simulator)
import Combine
import CryptoKit
import OfficeDisplayCore
import SwiftUI
import UIKit

private struct ProbeAnchor: UIViewRepresentable {
    let measure: (UIView) -> Void
    func makeUIView(context: Context) -> UIView {
        let view = UIView()
        view.isUserInteractionEnabled = false
        measure(view)
        return view
    }
    func updateUIView(_ view: UIView, context: Context) {}
}

private func matches(_ image: CGImage, channel: Int) -> Bool {
    guard let ctx = CGContext(data: nil, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
        space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue),
        let data = ctx.data?.assumingMemoryBound(to: UInt8.self) else { return false }
    ctx.draw(image, in: CGRect(x: 0, y: 0, width: 1, height: 1))
    return data[channel] > 155 && data[(channel+1)%3] < 95 && data[(channel+2)%3] < 95
}

// Hash a synthetic decoded frame in wire order. Never snapshot other windows,
// save screenshots or export pixels. See the editor-reference exclusions in RC4.
private func digest(_ image: CGImage, outsideWindow: Bool = false) throws -> String {
    guard image.width == 1920, image.height == 1080,
          let ctx = CGContext(data: nil, width: 1920, height: 1080, bitsPerComponent: 8, bytesPerRow: 7680,
                              space: CGColorSpace(name: CGColorSpace.sRGB)!,
                              bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue),
          let bytes = ctx.data?.assumingMemoryBound(to: UInt8.self) else { throw LabError.invalid }
    ctx.draw(image, in: CGRect(x: 0, y: 0, width: 1920, height: 1080))
    var rgb = Data(count: (outsideWindow ? 1843200 : 1820160)*3)
    rgb.withUnsafeMutableBytes { storage in
        let pixels = storage.baseAddress!.assumingMemoryBound(to: UInt8.self)
        var dest = 0
        for y in 0..<1080 {
            if !outsideWindow && (y < 68 || (544..<608).contains(y)) { continue }
            for x in 0..<1920 {
                if outsideWindow && (360..<720).contains(y) && (853..<1493).contains(x) { continue }
                let src = y*7680 + x*4
                pixels[dest] = bytes[src]
                pixels[dest+1] = bytes[src+1]
                pixels[dest+2] = bytes[src+2]
                dest += 3
            }
        }
    }
    return SHA256.hash(data: rgb).map { String(format: "%02x", $0) }.joined()
}

/// Test-only, passive observation. Match identity against this run's synthetic
/// frames. Never copy layer contents, force display or inspect another window.
@MainActor
private final class LayerSamples: NSObject {
    private final class Frame {
        weak var image: CGImage?
        let sequence: UInt32
        init(_ frame: PCFrame) { image = frame.image; sequence = frame.sequence }
    }
    private weak var anchor: UIView?
    private var frames: [Frame] = []
    private var link: CADisplayLink?
    private(set) var samples: [[Double]] = []
    private(set) var presentation: [[Double]] = []

    func start(_ view: UIView?) {
        anchor = view
        let clock = CADisplayLink(target: self, selector: #selector(tick))
        clock.preferredFramesPerSecond = 60
        link = clock
        clock.add(to: .main, forMode: .common)
    }

    func note(_ frame: PCFrame) {
        frames.removeAll { $0.image == nil }
        if frames.count == 12 { frames.removeFirst() }
        frames.append(Frame(frame))
    }

    func stop() {
        link?.invalidate()
        link = nil
    }

    private func match(_ layer: CALayer) -> UInt32? {
        guard !layer.isHidden, layer.opacity > 0, !layer.bounds.isEmpty,
              let content = layer.contents as AnyObject? else { return nil }
        return frames.last(where: { $0.image === content })?.sequence
    }

    private func find(_ layer: CALayer) -> (CALayer, UInt32)? {
        guard !layer.isHidden, layer.opacity > 0 else { return nil }
        if let result = match(layer) { return (layer, result) }
        for child in layer.sublayers ?? [] {
            if let result = find(child) { return result }
        }
        return nil
    }

    @objc private func tick() {
        let now = labClock()
        var observed: Double = -1, presented: Double = -1
        if let window = anchor?.window, window.isKeyWindow, !frames.isEmpty,
           let (model, seq) = find(window.layer) {
            observed = Double(seq)
            // Observe the same layer on the same callback. A missing copy or
            // an unrecognized image cannot be replaced with model contents.
            // Neither tree is a sensor on the physical panel.
            if let copy = model.presentation(), copy !== model, let id = match(copy) {
                presented = Double(id)
            }
        }
        samples.append([now, observed])
        presentation.append([now, presented])
    }
}

@MainActor
private final class Probe: ObservableObject {
    let remote: Remote
    let name: String
    let rasterHeight: Int
    let refreshLimit: PCRefreshLimit
    let token: String
    let directory: URL
    let expected: String
    let seconds: Double
    let device: String
    weak var anchor: UIView?
    private let layerSamples: LayerSamples?
    private let nameBook: PCDeviceNames?
    var started = false
    var errorStep = "setup"
    var delivered: [Double] = []
    var sequences: [UInt32] = []
    private let checkStop = ProcessInfo.processInfo.environment["LAB_MARK_STOP"] == "1"
    private var terminal: [UInt32] = []
    private let checkAppReturn = ProcessInfo.processInfo.environment["LAB_APP_RETURN"] == "1"
    private var leaving = false
    private var awayAt: Double?
    private var activeAt: Double?
    var clickSent: [Double] = []
    var arrivals: [Double] = []
    var verified: [Double] = []
    var watch: AnyCancellable?
    var color: Int?
    var sawAt: Double?
    var badFrame = false
    weak var lastLinkImage: CGImage?
    var live: (UInt32, CGImage)?
    var split = false
    var sizes: [[Int]] = []
    var rotationError: Int?

    init() {
        let env = ProcessInfo.processInfo.environment
        guard let name = env["LAB_SCENE"], let nonce = env["LAB_NONCE"], UUID(uuidString: nonce) != nil,
              let expected = env["LAB_LEAF"], let port = UInt16(env["LAB_PORT"] ?? ""), port > 1024,
              let seconds = Double(env["LAB_DURATION"] ?? ""), (1...75).contains(seconds),
              let prefs = UserDefaults(suiteName: "HandyMobileLab."+nonce) else {
            fatalError("The private simulator runner is required.")
        }
        guard let height = Int(env["LAB_HEIGHT"] ?? "1080"),
              height == 1080 || (name == "full60" && (height == 720 || height == 900)) else {
            fatalError("Unsupported lab video dimensions.")
        }
        guard let raw = Int(env["LAB_REFRESH_LIMIT"] ?? "0"), let limit = PCRefreshLimit(rawValue: raw),
              limit == .automatic || ["full60", "scroll60", "drag60"].contains(name),
              PCPicturePreference(refresh: limit).save(expected, in: prefs) else {
            fatalError("Invalid synthetic controller preference.")
        }
        refreshLimit = limit
        rasterHeight = height
        self.name = name
        layerSamples = env["LAB_LAYERS"] == "1" ? LayerSamples() : nil
        self.expected = expected
        self.token = nonce
        self.seconds = seconds
        self.device = UIDevice.current.userInterfaceIdiom == .pad ? "pad" : "phone"
        directory = FileManager.default.temporaryDirectory.appendingPathComponent(nonce)
        remote = Remote(store: MemoryStore.self, preferences: prefs, port: port)
        if env["LAB_PC_NAMES"] == "1" {
            guard name == "windows-full60", env["LAB_WINDOWS"] == "1" else {
                fatalError("Only use the reviewed Windows loopback for directory checks.")
            }
            let signing = Curve25519.Signing.PrivateKey()
            nameBook = PCDeviceNames(kind: UIDevice.current.userInterfaceIdiom == .pad ? .ipad : .iphone,
                                     load: { nil }, save: { _ in }, signingKey: { signing },
                                     pin: { $0 == "127.0.0.1" ? MemoryStore.saved : nil },
                                     identity: { MemoryStore.key.rawRepresentation })
        } else {
            nameBook = nil
        }
        remote.address = "127.0.0.1"
        remote.testNameBook = nameBook
        // Exercise the application's real startup defaults, including view only.
        if name == "windows-full60" {
            if env["LAB_VIEW"] == "1" { remote.mode = .view }
            if let choice = env["LAB_STRATEGY"], choice != "auto", let selected = PCStrategy(rawValue: choice) {
                remote.strategy = selected
            }
        }
        remote.preferDirect = true
        if name == "weak" { remote.displayRate = .kbps1024 }
    }

    func wait(_ step: String, limit: Double, ms: UInt64 = 15, until: () -> Bool) async throws {
        errorStep = step
        let end = labClock()+limit
        while !until() {
            guard labClock() < end, !badFrame else { throw LabError.invalid }
            try await Task.sleep(nanoseconds: ms*1_000_000)
        }
    }

    func activity(_ phase: ScenePhase) {
        let started = labClock()
        if leaving, phase == .active, awayAt != nil, activeAt == nil { activeAt = started }
        remote.sceneChanged(phase)
        if leaving, phase == .background, awayAt == nil {
            guard remote.isParked, !remote.canInput, remote.frame == nil,
                  let still = remote.pausedPicture, still.image === lastLinkImage,
                  (try? Data().write(to: directory.appendingPathComponent("away"), options: .atomic)) != nil
            else { badFrame = true; return }
            awayAt = started
        }
    }

    // Use actual simulator scene callbacks. The later transport interruption
    // remains separate, so a quiet reconnect cannot pass as a live return.
    private func checkReturn(zoom: DesktopZoom) async throws -> [Double] {
        guard let layerSamples, remote.features?.canPauseDisplay == true,
              let previous = remote.frame?.image else { throw LabError.invalid }
        let old = remote.routedInput, generation = remote.inputGeneration
        leaving = true
        defer { leaving = false }
        try Data().write(to: directory.appendingPathComponent("leave"), options: .atomic)
        try await wait("return to app", limit: 42, ms: 5) {
            self.activeAt != nil && self.remote.canInput && self.remote.frame?.image !== previous
        }
        let input = labClock()
        guard let awayAt, let activeAt, remote.inputGeneration != generation,
              remote.pausedPicture == nil, remote.desktopZoom == zoom,
              remote.frame != nil, !remote.needsResume, remote.recovery == nil,
              let index = delivered.firstIndex(where: { $0 >= activeAt }) else { throw LabError.invalid }
        old(.text("stale app gesture"))
        try await wait("return layer", limit: 4) {
            layerSamples.samples.contains { $0[0] >= self.delivered[index] && $0[1] == Double(self.sequences[index]) }
        }
        return [awayAt, activeAt, input]
    }

    func receive(_ frame: PCFrame) {
        let t = labClock()
        guard frame.image.width == rasterHeight * 16 / 9, frame.image.height == rasterHeight else {
            badFrame = true
            return
        }
        if frame.includesPixels {
            delivered.append(t)
            if name == "link" { lastLinkImage = frame.image }
            sequences.append(frame.sequence)
            layerSamples?.note(frame)
            if checkStop, let first = delivered.first, t-first >= 17, labStopMarker(frame.image) {
                terminal.append(frame.sequence)
            }
            // Retain just one decoded snapshot. Hash it after the timed playback.
            if live == nil, name == "window" || name == "weak", let first = delivered.first, t - first >= 12 {
                live = (frame.sequence, frame.image)
            }
        }
        if let color, sawAt == nil,
           let tile = frame.image.cropping(to: CGRect(x: 32, y: 32, width: 1, height: 1)),
           matches(tile, channel: color) { sawAt = t }
    }

    // Sample one point in the visible, synthetic app window. No forced layout
    // or afterScreenUpdates wait. This is an upper bound on app paint latency.
    func visible(_ channel: Int) -> Bool {
        guard let anchor, let window = anchor.window, window.isKeyWindow,
              let viewport = DesktopViewport(desktopWidth: 1920, desktopHeight: 1080,
                    in: PCMobileStage(size: anchor.bounds.size, width: 1920, height: 1080,
                                      floating: remote.floatingControls).media),
              let spot = viewport.position(x: 32, y: 32) else { return false }
        let point = anchor.convert(spot, to: window)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        var ok = false
        let sample = UIGraphicsImageRenderer(size: CGSize(width: 1, height: 1), format: format).image { ctx in
            ctx.cgContext.translateBy(x: -point.x, y: -point.y)
            ok = window.drawHierarchy(in: window.bounds, afterScreenUpdates: false)
        }
        return ok && sample.cgImage.map { matches($0, channel: channel) } == true
    }

    func orientation(_ target: UIInterfaceOrientationMask) async throws {
        guard let scene = anchor?.window?.windowScene else { throw LabError.invalid }
        let portrait = target == .portrait
        rotationError = nil
        scene.requestGeometryUpdate(.iOS(interfaceOrientations: target)) { [weak self] error in
            self?.rotationError = (error as NSError).code
        }
        try await wait("orientation", limit: 4, ms: 50) {
            guard let size = anchor?.bounds.size, size.width > 0 else { return false }
            return (size.height > size.width) == portrait
        }
        try await Task.sleep(nanoseconds: 420_000_000)
        guard let size = anchor?.bounds.size else { throw LabError.invalid }
        sizes.append([Int(size.width), Int(size.height)])
    }

    func text() throws {
        errorStep = "text"
        guard remote.features?.macOS == (name != "windows-full60"), remote.features?.splitInput == true,
              remote.features?.splitDesktop == true, remote.canInput,
              try remote.sendDraft("Handy 端侧合成校验", generation: remote.inputGeneration) else {
            throw LabError.invalid
        }
        split = true
    }

    func click(_ index: Int) async throws -> Double {
        let channel = index % 2
        let button = channel == 0 ? 1 : 3
        errorStep = "pointer"
        guard remote.canInput else { throw LabError.invalid }
        color = channel
        sawAt = nil
        let sent = labClock()
        clickSent.append(sent)
        remote.input(.click(32, 32, button, true))
        remote.input(.click(32, 32, button, false))
        try await wait("marker decode", limit: 3, ms: 2) { sawAt != nil }
        arrivals.append(1000*(sawAt!-sent))
        color = nil
        try await wait("marker paint", limit: 2, ms: 6) { visible(channel) }
        verified.append(1000*(labClock()-sent))
        return sent
    }

    func run() async {
        guard !started else { return }
        started = true
        defer { layerSamples?.stop() }
        do {
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false)
            try await wait("window", limit: 12) { anchor?.window?.isKeyWindow == true }
            try await orientation(name == "link" ? .portrait : .landscapeRight)
            layerSamples?.start(anchor)
            watch = remote.displayFrames.updates.compactMap { $0 }.sink { [weak self] in self?.receive($0) }
            if let nameBook {
                try await nameBook.update(.local, name: "苹果样例")
                let before = try await nameBook.snapshot()
                guard before.hosts.isEmpty, before.discovered.isEmpty, MemoryStore.saved == nil else {
                    throw LabError.invalid
                }
            }
            // The app continues immediately after the synthetic host approves.
            // Observe that transition synchronously, then verify the saved
            // binding. Polling pending can miss it within a single actor turn.
            var approvalTime: Double?
            let approval = remote.$pending.compactMap { $0 }.first().sink { pin in
                if pin == self.expected { approvalTime = labClock() }
            }
            defer { approval.cancel() }
            let began = labClock()
            remote.connect()
            try await wait("pairing", limit: 12) { remote.code != nil }
            try proof(remote.code!, nonce: token).write(to: directory.appendingPathComponent("proof"), options: .atomic)
            try await wait("approval", limit: 10) { MemoryStore.saved != nil }
            guard let confirmed = approvalTime, MemoryStore.saved == expected else { throw LabError.invalid }
            if let nameBook {
                errorStep = "offline alias"
                guard MemoryStore.saved == expected else { throw LabError.invalid }
                try await nameBook.update(.host("127.0.0.1"), alias: "不应向外发出", share: true)
            }
            try await wait("desktop", limit: 25) { remote.ready && remote.frame != nil }
            guard let first = delivered.first, remote.refreshLimit == refreshLimit else { throw LabError.invalid }
            // Wait for presentation ACK and first paint before enabling probe input.
            try await Task.sleep(nanoseconds: 250_000_000)
            let readOnly = remote.mode == .view
            if readOnly {
                errorStep = "read-only permissions"
                guard name == "windows-full60", let features = remote.features,
                      !features.macOS, features.splitDesktop, !features.splitInput,
                      !features.input, !features.clipboard, !remote.canInput else { throw LabError.invalid }
                remote.input(.text("must not be delivered"))
                split = true
            } else {
                try text()
            }
            var payload: [String: Any] = ["device": device, "first_ms": 1000*(first-confirmed),
                                          "pair_to_first_ms": 1000*(first-began)]
            if name == "echo" || name == "echo60" || name == "link" {
                try await wait("initial blue", limit: 4, ms: 50) { visible(2) }
            }
            if name == "link" {
                _ = try await click(0)
                try await orientation(.landscapeRight)
                try await wait("retained", limit: 3, ms: 50) { visible(0) }
                let zoom = DesktopZoom(scale: 2, center: CGPoint(x: 0.43, y: 0.56))
                remote.zoomFromTouch(zoom, generation: remote.inputGeneration)
                guard remote.desktopZoom == zoom else { throw LabError.invalid }
                if checkAppReturn { payload["app_return"] = try await checkReturn(zoom: zoom) }
                let old = remote.inputGeneration
                let previous = remote.routedInput
                try Data().write(to: directory.appendingPathComponent("interrupt"), options: .atomic)
                try await wait("retained picture", limit: 10) { remote.pausedPicture != nil && !remote.ready }
                guard let still = remote.pausedPicture, still.image === lastLinkImage, still.zoom == zoom,
                      remote.frame == nil, !remote.canInput else { throw LabError.invalid }
                remote.input(.text("must not be delivered"))
                try await wait("recover", limit: 20) { remote.recovery != nil && remote.ready && remote.frame != nil }
                guard !remote.needsResume, remote.canInput, remote.inputGeneration != old,
                      remote.pausedPicture == nil, remote.frame?.image !== still.image, remote.desktopZoom == zoom,
                      remote.recovery?.interruptions == 1, try !remote.sendDraft("stale input", generation: old)
                else { throw LabError.invalid }
                previous(.text("stale gesture"))
                remote.zoomFromTouch(DesktopZoom(), generation: remote.inputGeneration)
                payload["verified_resume"] = true
                try await Task.sleep(nanoseconds: 150_000_000)
                try text()
                _ = try await click(1)
                payload["recover_ms"] = remote.recovery!.elapsedMS
                payload["attempts"] = remote.recovery!.attempts
            } else if name == "echo" || name == "echo60" {
                var next = first + 2
                for i in 0..<81 {
                    try await wait("pace", limit: 3, ms: 5) { labClock() >= next }
                    let sent = try await click(i)
                    next = sent + Double(334 + (i * 37) % 177)/1000
                }
            }
            if name != "link" {
                try await wait("duration", limit: seconds + 3, ms: 50) { labClock() >= first + seconds }
            }
            errorStep = "final frame"
            guard !badFrame, let image = remote.frame?.image, remote.ready, remote.canInput == !readOnly else {
                throw LabError.invalid
            }
            payload["finished"] = labClock()
            if name == "full60" { payload["raster"] = [image.width, image.height] }
            if let nameBook {
                errorStep = "approved names"
                let after = try await nameBook.snapshot()
                guard let profile = after.hosts["127.0.0.1"], profile.name == "接收端样例",
                      profile.alias == "不应向外发出", profile.share, profile.mutual,
                      after.hosts.count == 1, after.discovered.isEmpty,
                      after.local.name == "苹果样例", MemoryStore.saved == expected else { throw LabError.invalid }
                payload["directory_verified"] = true
            }
            payload["refresh_limit"] = remote.refreshLimit.rawValue
            payload["resumed"] = remote.recovery != nil
            payload["split"] = split
            payload["dictionary"] = remote.features?.dictionaryTiles == true
            payload["accepted"] = delivered
            payload["sequences"] = sequences
            if checkStop { payload["terminal"] = terminal }
            if let layerSamples {
                payload["layers"] = layerSamples.samples
                payload["presentation_layers"] = layerSamples.presentation
            }
            let trace = DecodeProbe.shared.snapshot()
            payload["decode"] = trace.decoded
            if ["windows-full60", "full60", "scroll60", "drag60"].contains(name) {
                payload["received"] = trace.received
            }
            payload["viewport_pt"] = sizes
            payload["click_sent"] = clickSent
            payload["arrive_ms"] = arrivals
            payload["echo_ms"] = verified
            if let m = remote.metrics {
                payload["coalesced"] = m.presentation.coalesced
                payload["peak_waiting"] = m.presentation.peak
                payload["fallback"] = m.videoFallback
                if let status = m.hostVideo?.labStatus { payload["host_status"] = status }
            }
            if ["window", "weak", "coding"].contains(name) {
                payload["static"] = try digest(image)
            }
            if let (seq, sample) = live {
                payload["liveSeq"] = seq
                payload["liveImage"] = try digest(sample, outsideWindow: true)
            }
            remote.disconnect()
            try output(payload, to: directory.appendingPathComponent("mobile.json"))
        } catch {
            remote.disconnect()
            if errorStep == "orientation", let size = anchor?.bounds.size {
                errorStep += " " + String(Int(size.width)) + "x" + String(Int(size.height))
                if let rotationError { errorStep += " geometry " + String(rotationError) }
            }
            try? output(["error": errorStep, "received": delivered.count, "echo_count": verified.count],
                        to: directory.appendingPathComponent("mobile.json"))
        }
    }
}

@main
private struct MobileProbe: App {
    @StateObject private var probe = Probe()
    @Environment(\.scenePhase) private var phase
    var body: some Scene {
        WindowGroup {
            ProbeView(probe: probe, remote: probe.remote)
                .onChange(of: phase) { active in probe.activity(active) }
                .task {
                    probe.activity(phase)
                    await probe.run()
                }
        }
    }
}

private struct ProbeView: View {
    let probe: Probe
    @ObservedObject var remote: Remote
    var body: some View {
        ZStack {
            if remote.ready || remote.pausedPicture != nil {
                Desktop(remote: remote, floatingPlacement: probe.name == "link" ? .markerPlacement : .init())
            } else { Color.black }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(ProbeAnchor { probe.anchor = $0 })
    }
}
#endif
