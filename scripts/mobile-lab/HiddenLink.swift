// Hidden Catalyst runs only. No simulator, real display or system input.
#if targetEnvironment(macCatalyst) && HANDY_ENTRY_CHECK && HANDY_LINK_CHECK
import UIKit
import SwiftUI
import Combine
import OfficeDisplayCore

private struct SyntheticDesktop: View {
    @ObservedObject var remote: Remote
    let size: CGSize

    var body: some View {
        Desktop(remote: remote, floatingPlacement: .markerPlacement)
            .environment(\.sizeCategory, .large)
            .environment(\.horizontalSizeClass, size.width < 600 ? .compact : .regular)
            .environment(\.verticalSizeClass, size.height < 400 ? .compact : .regular)
            .environment(\.locale, Locale(identifier: "zh-Hans"))
            .frame(width: size.width, height: size.height)
            .ignoresSafeArea()
    }
}

@MainActor
final class HiddenLink {
    private var window: UIWindow?
    private var colors: [Int] = []
    private var sizes: [[Int]] = []
    private var returnUS: [String: [Int]] = [:]
    private(set) var step = "configuration"

    private func wait(_ label: String, _ seconds: Double = 4, _ predicate: () -> Bool) async throws {
        step = label
        let until = labClock() + seconds
        while !predicate() {
            guard labClock() < until else { throw LabError.invalid }
            try await Task.sleep(nanoseconds: 30_000_000)
        }
    }

    /// Observe actual frame delivery and the current grant on the main queue.
    /// The slower watchdog poll is not the measurement clock. These are
    /// application timings, not the display's physical presentation time.
    private func measureReturn(_ key: String, to remote: Remote, resume: () -> Void) async throws {
        var start: Double = 0
        var frame: Double?, interactive: Double?
        func observe() {
            if frame != nil, interactive == nil, remote.ready, remote.frame != nil, remote.canInput {
                interactive = labClock()
            }
        }
        let frames = remote.displayFrames.updates.dropFirst().sink { picture in
            if frame == nil && picture != nil { frame = labClock() }
        }
        let changes = remote.objectWillChange.receive(on: DispatchQueue.main).sink { _ in observe() }
        defer { frames.cancel(); changes.cancel() }
        start = labClock()
        // Legacy peers can leave a usable frame on screen during tab changes.
        if remote.frame != nil { frame = start }
        resume()
        let sync = labClock()
        observe()
        if key == "overlay", frame != start || interactive == nil { throw LabError.invalid }
        try await wait(key, 20) { interactive != nil }
        guard let frame, let interactive else { throw LabError.invalid }
        returnUS[key] = [sync, frame, interactive].map { Int(($0 - start) * 1_000_000) }
    }

    private func show(_ remote: Remote, size: CGSize) throws -> UIView {
        let bounds = CGRect(origin: .zero, size: size)
        let view = SyntheticDesktop(remote: remote, size: size)
        let host: UIHostingController<SyntheticDesktop>
        if let window {
            // Retain the existing controller across the size change.
            guard let current = window.rootViewController as? UIHostingController<SyntheticDesktop>,
                  current.rootView.remote === remote else { throw LabError.invalid }
            window.frame = bounds
            current.rootView = view
            host = current
        } else {
            host = UIHostingController(rootView: view)
            let hidden = UIWindow(frame: bounds)
            hidden.rootViewController = host
            guard let root = host.view else { throw LabError.invalid }
            if root.superview == nil { hidden.addSubview(root) }
            window = hidden
            host.beginAppearanceTransition(true, animated: false)
            host.endAppearanceTransition()
        }
        guard let root = host.view else { throw LabError.invalid }
        root.frame = bounds
        root.setNeedsLayout()
        root.layoutIfNeeded()
        guard window?.isHidden == true, window?.isKeyWindow == false, root.bounds == bounds else { throw LabError.invalid }
        let shape = [Int(root.bounds.width), Int(root.bounds.height)]
        if sizes.last != shape { sizes.append(shape) }
        return root
    }

    private func clear() {
        if let host = window?.rootViewController {
            host.beginAppearanceTransition(false, animated: false)
            host.endAppearanceTransition()
            host.view.removeFromSuperview()
            window?.rootViewController = nil
        }
        window = nil
    }

    // Sample only the hidden fixture. Never treat this as a display timestamp.
    private func marker(_ channel: Int, in root: UIView) async throws {
        try await wait("corner \(channel) at \(Int(root.bounds.width)), sample \(colors.count + 1)") {
            root.layoutIfNeeded()
            guard root.window === self.window,
                  let sample = UIKitLayoutCheck.sampleCorner(in: root, floating: true) else { return false }
            let rgb = sample.rgb
            return rgb[channel] > 155 && rgb[(channel+1)%3] < 95 && rgb[(channel+2)%3] < 95
        }
        colors.append(channel)
    }

    private func paste(_ remote: Remote, folder: URL, copyOutside: () -> Void) async throws {
        step = "clipboard grant"
        guard remote.canExchangeClipboard, remote.testClipboardWrite == nil else { throw LabError.invalid }
        let mirrors = remote.testClipboardIsTablet && remote.features?.macOS == true
        let alreadyMirrored = mirrors && LabPaste.short
        var reads = 0
        remote.testClipboardRead = {
            reads += 1
            return reads == 1 && !alreadyMirrored ? (LabPaste.short ? LabPaste.sentence : LabPaste.button) : "not committed"
        }
        let explicitRead = remote.testClipboardRead
        if remote.features?.macOS == false {
            // Exercise the actual shortcut buttons before the first mobile
            // write. A stale tablet copy must neither be read nor sent.
            step = "Windows Ctrl+C then Ctrl+V"
            guard remote.beginShortcuts(generation: remote.inputGeneration) else { throw LabError.invalid }
            let generation = remote.inputGeneration
            let copy = SavedShortcut(target: .windows, keys: [59, 8])
            let paste = SavedShortcut(target: .windows, keys: [59, 9])
            guard remote.sendSavedShortcut(copy, generation: generation),
                  remote.sendSavedShortcut(paste, generation: generation),
                  reads == 0, remote.pasteNotice == nil else { throw LabError.invalid }
            try await wait("native Windows paste") {
                FileManager.default.fileExists(atPath: folder.appendingPathComponent("native").path)
            }
            remote.endShortcuts(generation: generation)
        }
        var mirrored = 0
        remote.testClipboardRead = { mirrored += 1; return LabPaste.mirroredText }
        // Simulate copying in another app. Wait for the host to park the
        // existing desktop rather than assuming it paused after a fixed delay.
        step = "switch away to copy"
        let oldPaste = remote.routedPaste
        let before = remote.frame?.sequence
        guard before != nil, remote.features?.canPauseDisplay == true else { throw LabError.invalid }
        remote.sceneChanged(.inactive)
        remote.routedPaste()
        remote.sceneChanged(.background)
        try await wait("clipboard desktop parked") {
            FileManager.default.fileExists(atPath: folder.appendingPathComponent("parked").path)
        }
        copyOutside()
        remote.clipboardChanged()
        remote.routedPaste()
        guard remote.isParked, remote.ready, reads == 0, mirrored == 0,
              remote.frame == nil, (remote.pausedPicture != nil) == (remote.features?.macOS == false),
              !remote.canExchangeClipboard else { throw LabError.invalid }
        remote.sceneChanged(.active)
        try await wait("clipboard desktop resumed", 12) {
            remote.canExchangeClipboard && remote.frame != nil && remote.frame?.sequence != before
        }
        oldPaste()
        guard reads == 0, remote.pasteNotice == nil, remote.pausedPicture == nil else { throw LabError.invalid }
        if mirrors {
            if LabPaste.join {
                try await wait("shortcut overlaps foreground sync") { mirrored == 1 && remote.testSyncPending }
            } else {
                try await wait("automatic text without key injection") {
                    mirrored == 1 && !remote.testSyncPending &&
                        FileManager.default.fileExists(atPath: folder.appendingPathComponent("mirrored").path)
                }
            }
            guard remote.pasteNotice == nil else { throw LabError.invalid }
        }
        remote.testClipboardRead = explicitRead
        // Use the production shortcut closure, field and peer. Only the text
        // sources and the host's output sinks are synthetic.
        let first = folder.appendingPathComponent("first")
        let second = folder.appendingPathComponent("pasted")
        // The large-text case uses a different copy after the initial mirror.
        // The short case reuses that exact revision, before or after its receipt.
        if !LabPaste.short { copyOutside() }
        let start = labClock()
        remote.routedPaste()
        try await wait("first clipboard receipt") { FileManager.default.fileExists(atPath: first.path) }
        if LabPaste.short {
            // Use the receiving process's timestamp, not when the poll woke up.
            guard let released = Double(try String(contentsOf: first, encoding: .utf8)),
                  released >= start, released <= labClock() else { throw LabError.invalid }
            try output(["command_to_release_ms": (released - start) * 1000],
                       to: folder.appendingPathComponent("paste-time.json"))
        }
        let explicitReads = alreadyMirrored ? 0 : 1
        guard reads == explicitReads, remote.pasteNotice == nil,
              remote.beginDirectTyping(generation: remote.inputGeneration) else { throw LabError.invalid }
        let keyboard = remote.inputGeneration
        let field = DirectTextField(allowDeletion: true, pasteSource: .local,
                                    onFocusLost: {}, active: { _ in true }) { edit in
            (try? remote.sendDirect(edit, generation: keyboard)) == true
        }
        defer { field.finish() }
        // Exercise the system keyboard's single UIKeyInput insertion path.
        // A per-scalar fallback would type into the chat instead of pasting.
        field.insertText(LabPaste.provider)
        try await wait("second clipboard receipt") { FileManager.default.fileExists(atPath: second.path) }
        guard reads == explicitReads, remote.pasteNotice == nil else { throw LabError.invalid }
        copyOutside()
        field.paste(nil)
        try await wait("clipboard error") { remote.pasteNotice != nil }
        step = "keyboard and permission after rejection"
        guard reads == explicitReads + 1, remote.ready, remote.typingDirectly else { throw LabError.invalid }
        remote.endDirectTyping(generation: keyboard)
        guard remote.canExchangeClipboard else { throw LabError.invalid }
        try output(["confirmed": 2, "rejected": 1, "resumed": true], to: folder.appendingPathComponent("mobile.json"))
    }

    private func click(_ button: Int, _ remote: Remote, in root: UIView) async throws {
        step = "click"
        guard let sample = UIKitLayoutCheck.sampleCorner(in: root, floating: true), remote.canInput,
              try remote.sendDraft("Handy 端侧合成校验", generation: remote.inputGeneration)
        else { throw LabError.invalid }
        let send = remote.routedInput
        send(.click(sample.x, sample.y, button, true))
        send(.click(sample.x, sample.y, button, false))
        try await marker(button == 1 ? 0 : 1, in: root)
    }

    #if HANDY_HIDDEN_VIDEO
    // Only this disposable process. These samples include UIKit caches and
    // cannot be interpreted as the memory profile of a physical device.
    private func footprint() throws -> UInt64 {
        var info = task_vm_info_data_t()
        var size = mach_msg_type_number_t(MemoryLayout.size(ofValue: info) / MemoryLayout<integer_t>.stride)
        let capacity = Int(size)
        let result = withUnsafeMutablePointer(to: &info) {
            $0.withMemoryRebound(to: integer_t.self, capacity: capacity) {
                task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &size)
            }
        }
        guard result == KERN_SUCCESS, info.phys_footprint > 0 else { throw LabError.invalid }
        return info.phys_footprint
    }

    private func cycle(_ remote: Remote, target: KeyboardDock) throws {
        if target == .hidden {
            remote.releaseInputs()
        } else {
            if target == .computer, !remote.beginDirectTyping(generation: remote.inputGeneration) {
                throw LabError.invalid
            }
            guard remote.setKeyboardDock(target, generation: remote.inputGeneration) else { throw LabError.invalid }
        }
        guard remote.keyboardDock == target, remote.desktopPointerEnabled else { throw LabError.invalid }
    }

    private func keyboardMounted(in view: UIView) -> Bool {
        if let board = view as? KeyboardSurface.Scroller {
            return board.isUserInteractionEnabled && board.bounds.height > 0 && board.subviews.contains {
                $0.accessibilityIdentifier == "computer.key.36" && $0.bounds.width >= 44
            }
        }
        return view.subviews.contains { keyboardMounted(in: $0) }
    }

    // Observe the application's real publisher, including coalescing on the
    // main actor. A hidden app has no refresh clock or presentation samples.
    private func video(_ remote: Remote, folder: URL, leaf: String, size: CGSize,
                       layout: String, clickEcho: Bool) async throws {
        var times = [Double](), ids = [UInt32](), terminal = [UInt32]()
        let clicks = try clickEcho ? LabVideoClicks() : nil
        let cycleKeyboard = ProcessInfo.processInfo.environment["LAB_CYCLE_KEYBOARD"] == "1"
        var footprints = [UInt64](), transitions = [Double](), layouts = [Double]()
        var invalid = false
        let subscription = remote.displayFrames.updates.compactMap { $0 }.sink { frame in
            guard frame.includesPixels else { return }
            let now = labClock()
            if frame.image.width != 1920 || frame.image.height != 1080 { invalid = true }
            times.append(now)
            ids.append(frame.sequence)
            if let clicks {
                if !clicks.record(frame.image) { invalid = true }
            } else if now - times[0] >= 17, labStopMarker(frame.image) { terminal.append(frame.sequence) }
        }
        defer { subscription.cancel() }
        remote.sceneChanged(.active)
        try await wait("video base", 12) { remote.canInput && !times.isEmpty }
        guard MemoryStore.saved == leaf, remote.features?.macOS == (clicks != nil),
              remote.features?.splitDesktop == true, remote.features?.splitInput == true,
              remote.features?.dictionaryTiles == true else { throw LabError.invalid }
        let root = try show(remote, size: size)
        let start = times[0]
        try await wait("first input") { labClock() - start >= 0.25 }
        remote.input(.text("Handy 端侧合成校验"))
        if clicks != nil || cycleKeyboard {
            step = "video refresh preference"
            guard remote.refreshLimit == .automatic else { throw LabError.invalid }
            try await wait("video touch target", 1) {
                root.layoutIfNeeded()
                return UIKitLayoutCheck.sampleCorner(in: root, floating: true) != nil
            }
            let docks: [KeyboardDock] = [.computer, .bar, .collapsed, .bar, .hidden]
            try await wait("video warmup") { labClock() - start >= 1.7 }
            footprints.append(try footprint())
            for event in 0..<40 {
                step = "video marker at change \(event)"
                guard !invalid else { throw LabError.invalid }
                step = "video input grant"
                let index = event % docks.count
                if cycleKeyboard {
                    step = "keyboard change \(transitions.count)"
                    let changed = labClock()
                    transitions.append(changed)
                    try cycle(remote, target: docks[index])
                    // Hidden windows don't run a display pass. Give SwiftUI
                    // a run-loop turn, then include layout in the 200 ms window.
                    step = "keyboard layout \(event)"
                    repeat {
                        try await Task.sleep(nanoseconds: 4_000_000)
                        root.layoutIfNeeded()
                        guard labClock() - changed < 0.2 else { throw LabError.invalid }
                    } while index == 0 && !keyboardMounted(in: root)
                    layouts.append((labClock() - changed) * 1000)
                }
                guard remote.desktopPointerEnabled else { throw LabError.invalid }
                step = "video scheduling"
                if let clicks {
                    let route = remote.typingWithPointer ? remote.typingPointer : remote.routedInput
                    try await clicks.next(from: start, input: route)
                } else {
                    // The reviewed Windows fixture has no click markers.
                    try await LabVideoClicks.waitForSlot(event, from: start)
                }
                guard !cycleKeyboard || remote.keyboardDock == docks[index] else { throw LabError.invalid }
                if cycleKeyboard, index == 0 || index == docks.count - 1 {
                    step = "keyboard mounted state \(event)"
                    guard keyboardMounted(in: root) == (index == 0) else { throw LabError.invalid }
                }
                if index == docks.count - 1 { footprints.append(try footprint()) }
            }
        }
        try await wait("playback", 22) { labClock() - start >= (clicks == nil ? 19.5 : 18.5) }
        guard !invalid, remote.ready, remote.canInput, remote.recovery == nil,
              root.window === window, window?.isHidden == true, window?.isKeyWindow == false,
              let metrics = remote.metrics
        else { throw LabError.invalid }
        let snapshot = DecodeProbe.shared.snapshot()
        if let clicks {
            try output(["hidden_mobile": layout, "viewport_pt": [Int(size.width), Int(size.height)],
                        "times": times, "sequences": ids, "split": true, "refresh_limit": remote.refreshLimit.rawValue,
                        "controller_decode": snapshot.decoded.map { [$0[1], $0[0], $0[2]] },
                        "click_sent": clicks.sent, "click_markers": clicks.markers,
                        "keyboard_transitions": transitions.count, "keyboard_at": transitions,
                        "footprint_bytes": footprints, "keyboard_layout_ms": layouts,
                        "fallback": metrics.videoFallback], to: folder.appendingPathComponent("mobile.json"))
            return
        }
        guard let status = metrics.hostVideo?.labStatus else { throw LabError.invalid }
        var report: [String: Any] = [
            "device": layout, "hidden_pad": layout == "pad", "hidden_phone": layout == "phone",
            "dictionary": true, "split": true,
            "accepted": times, "sequences": ids, "terminal": terminal, "decode": snapshot.decoded,
            "received": snapshot.received, "viewport_pt": [Int(size.width), Int(size.height)],
            "coalesced": metrics.presentation.coalesced, "fallback": metrics.videoFallback,
            "host_status": status
        ]
        if cycleKeyboard {
            report["keyboard_at"] = transitions
            report["keyboard_transitions"] = transitions.count
            report["keyboard_layout_ms"] = layouts
            report["footprint_bytes"] = footprints
        }
        try output(report, to: folder.appendingPathComponent("mobile.json"))
    }
    #endif

    func check() async throws {
        let env = ProcessInfo.processInfo.environment
        guard let name = env["LAB_CASE"], name == "phone" || name == "pad",
              let nonce = env["LAB_NONCE"], UUID(uuidString: nonce) != nil,
              let leaf = env["LAB_LEAF"], let port = UInt16(env["LAB_PORT"] ?? ""), port > 1024,
              let base = env["LAB_RUN"], let prefs = UserDefaults(suiteName: "HandyHidden."+nonce)
        else { throw LabError.invalid }
        let parent = URL(fileURLWithPath: base, isDirectory: true)
        guard parent.lastPathComponent.hasPrefix("case-"),
              parent.deletingLastPathComponent().lastPathComponent.hasPrefix("mobile-lab-"),
              parent.path == parent.resolvingSymlinksInPath().path else { throw LabError.invalid }
        let folder = parent.appendingPathComponent(nonce)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { prefs.removePersistentDomain(forName: "HandyHidden."+nonce) }

        let portrait = name == "phone" ? CGSize(width: 402, height: 778) : CGSize(width: 834, height: 1153)
        let landscape = name == "phone" ? CGSize(width: 750, height: 382) : CGSize(width: 1210, height: 777)
        func model() -> Remote {
            let client = Remote(store: MemoryStore.self, preferences: prefs, port: port)
            client.strategy = .auto
            client.preferDirect = true
            client.displayRate = .kbps4096
            client.sceneActivity(true)
            return client
        }
        if env["LAB_CYCLE_KEYBOARD"] == "1" {
            guard (env["LAB_CLICK_ECHO"] == "1" && env["LAB_WINDOWS"] == "0") ||
                  (env["LAB_MARK_STOP"] == "1" && env["LAB_WINDOWS"] == "1") else { throw LabError.invalid }
            prefs.set(true, forKey: MobileInputPreferences.keyboardTouch)
        }
        let remote = model()
        var revision = 10
        if env["LAB_PASTE"] == "1" {
            remote.testClipboardIsTablet = name == "pad"
            remote.testClipboardRevision = { revision }
        }
        defer { clear(); remote.disconnect() }
        step = "preparation"
        guard !remote.ready, !remote.canInput, remote.address.isEmpty, MemoryStore.saved == nil else { throw LabError.invalid }
        remote.address = "127.0.0.1"
        remote.togglePreferredHost()
        guard remote.preferredHost == "127.0.0.1" else { throw LabError.invalid }
        remote.connect()
        try await wait("pairing", 12) { remote.code != nil }
        guard !remote.canInput, !remote.ready, let code = remote.code else { throw LabError.invalid }
        remote.input(.text("blocked before approval"))
        // Approval can arrive after leaving the foreground. Keep its binding
        // pending until it is safe to read Keychain, then continue exactly once.
        remote.sceneChanged(.inactive)
        remote.sceneChanged(.background)
        try proof(code, nonce: nonce).write(to: folder.appendingPathComponent("proof"), options: .atomic)
        try await wait("approval", 10) { remote.pending != nil }
        try await Task.sleep(nanoseconds: 100_000_000)
        guard remote.busy, !remote.ready, remote.pending == leaf, remote.code == code,
              MemoryStore.saved == nil else { throw LabError.invalid }
        #if HANDY_HIDDEN_VIDEO
        if env["LAB_WINDOWS"] == "0", env["LAB_CLICK_ECHO"] == "1", env["LAB_MARK_STOP"] == nil {
            return try await video(remote, folder: folder, leaf: leaf, size: landscape, layout: name, clickEcho: true)
        }
        guard env["LAB_WINDOWS"] == "1", env["LAB_MARK_STOP"] == "1" else {
            throw LabError.invalid
        }
        return try await video(remote, folder: folder, leaf: leaf, size: landscape, layout: name, clickEcho: false)
        #else
        if env["LAB_WINDOWS"] == "1", env["LAB_DEFAULT_SCOPE"] == "1" {
            remote.sceneChanged(.active)
            try await wait("Windows default desktop", 20) { remote.ready && remote.frame != nil }
            guard remote.mode == .desktop, remote.features?.input == false, !remote.canInput,
                  !remote.beginShortcuts(generation: remote.inputGeneration) else { throw LabError.invalid }
            remote.input(.relative(14, -7))
            remote.chord([17, 67])
            let root = try show(remote, size: portrait)
            func hasReason(_ view: UIView) -> Bool {
                view.accessibilityIdentifier == "fixture.hostInputNotice" || view.subviews.contains(where: hasReason)
            }
            try await wait("Windows keyboard and mouse permission notice") {
                root.layoutIfNeeded()
                return hasReason(root)
            }
            try output(["readOnly": true], to: folder.appendingPathComponent("mobile.json"))
            return
        }
        try await measureReturn("approval", to: remote) { remote.sceneChanged(.active) }
        let windows = env["LAB_WINDOWS"] == "1"
        guard remote.features?.macOS == !windows, remote.features?.splitDesktop == true, remote.features?.splitInput == true,
              remote.features?.dictionaryTiles == true, MemoryStore.saved == leaf else { throw LabError.invalid }
        let root = try show(remote, size: portrait)
        try await marker(2, in: root)
        if env["LAB_PASTE"] == "1" {
            try await paste(remote, folder: folder) { revision += 1 }
            return
        }
        if windows {
            step = "Windows shortcut and desktop mouse"
            guard remote.beginShortcuts(generation: remote.inputGeneration) else { throw LabError.invalid }
            let panel = remote.inputGeneration
            guard remote.sendShortcut(RemoteEditingKey.copy.codes(mac: false), generation: panel)
            else { throw LabError.invalid }
            remote.endShortcuts(generation: panel)
            guard remote.beginDirectTyping(generation: remote.inputGeneration) else { throw LabError.invalid }
            let keyboard = remote.inputGeneration
            guard try remote.sendDirect(.key(.switchApp), generation: keyboard) else { throw LabError.invalid }
            remote.endDirectTyping(generation: keyboard)
            // Send only synthetic USB usages. The Windows fixture checks the
            // precise position and lifetime of every key on the input lane.
            step = "Windows physical key layout"
            let send = remote.routedInput
            var defaults = PCHardwareKeyboard(command: .system)
            for usage in 0xe0...0xe7 {
                defaults.press(usage).forEach(send)
                defaults.lift(usage).forEach(send)
            }
            var layout = PCKeyLayout()
            layout[62] = 54
            layout[60] = 53
            layout[8] = 9
            var hardware = PCHardwareKeyboard(command: .system, layout: layout)
            hardware.press(0xe0).forEach(send)
            hardware.press(0xe4).forEach(send)
            hardware.lift(0xe0).forEach(send)
            hardware.press(0x06, modifiers: .control).forEach(send)
            hardware.lift(0x06).forEach(send)
            // Right Command takes over the same mapped position. Keep it
            // pressed through the Esc marker until its own HID release.
            hardware.press(0xe7).forEach(send)
            hardware.lift(0xe4).forEach(send)
            hardware.press(0xe5).forEach(send)
            hardware.lift(0xe5).forEach(send)
            hardware.lift(0xe7).forEach(send)
            hardware.press(0xe1).forEach(send)
            hardware.press(0xe5).forEach(send)
            hardware.release().forEach(send)
            step = "Windows swipe to desktop pixel"
            guard remote.mobilePointing == .mouse, remote.mouseHover,
                  remote.frame?.image.width == 1920, remote.frame?.image.height == 1080,
                  remote.displayFrames.pointer == nil else { throw LabError.invalid }
            var pad = PCFullScreenPad(bounds: root.bounds)
            pad.sample([CGPoint(x: 110, y: 200)], at: 1).forEach(send)
            pad.sample([CGPoint(x: 124, y: 193)], at: 1.06).forEach(send)
            pad.cancel().forEach(send)
        }
        let previous = remote.routedInput
        try await click(1, remote, in: root)
        let wide = try show(remote, size: landscape)
        guard root === wide else { throw LabError.invalid }
        try await marker(0, in: wide)

        step = "open shortcuts"
        let savedView = DesktopZoom(scale: 2, center: CGPoint(x: 0.43, y: 0.56))
        remote.zoomFromTouch(savedView, generation: remote.inputGeneration)
        guard remote.desktopZoom == savedView, remote.beginShortcuts(generation: remote.inputGeneration), remote.showingShortcuts else { throw LabError.invalid }
        let menu = remote.inputGeneration
        try Data().write(to: folder.appendingPathComponent("interrupt"), options: .atomic)
        try await wait("recovery", 20) { remote.ready && remote.recovery != nil && remote.frame != nil }
        guard !remote.needsResume, remote.canInput, remote.inputGeneration != menu,
              remote.desktopZoom == savedView, !remote.showingShortcuts,
              remote.recovery?.interruptions == 1 else { throw LabError.invalid }
        previous(.text("old gesture after recovery"))
        remote.zoomFromTouch(DesktopZoom(), generation: remote.inputGeneration)
        guard !remote.sendShortcut([9], generation: menu), !remote.beginDirectTyping(generation: menu),
              try !remote.sendDraft("stale draft", generation: menu) else { throw LabError.invalid }
        previous(.text("stale canvas"))
        try await marker(0, in: wide)
        try await click(3, remote, in: wide)
        clear()
        remote.disconnect()
        try await Task.sleep(nanoseconds: 320_000_000)

        // Recreate the model using only private preferences and a memory identity.
        let reopened = model()
        defer { reopened.disconnect() }
        step = "pinned address"
        guard !reopened.busy, !reopened.ready, !reopened.canInput, reopened.address == "127.0.0.1",
              reopened.preferredHost == reopened.address, reopened.devices.first == reopened.address else { throw LabError.invalid }
        reopened.connect()
        reopened.sceneChanged(.background)
        try await Task.sleep(nanoseconds: 300_000_000)
        guard reopened.busy, !reopened.ready, reopened.frame == nil,
              reopened.code == nil, reopened.pending == nil else { throw LabError.invalid }
        try await measureReturn("opening", to: reopened) { reopened.sceneChanged(.active) }
        guard reopened.code == nil, reopened.pending == nil, MemoryStore.saved == leaf,
              reopened.features?.macOS == !windows, reopened.features?.splitInput == true,
              reopened.features?.dictionaryTiles == true else { throw LabError.invalid }
        reopened.zoomFromTouch(savedView, generation: reopened.inputGeneration)
        guard reopened.desktopZoom == savedView else { throw LabError.invalid }
        let workspace = ControllerWorkspace(initial: reopened)
        let savedTab = workspace.current.id
        let another = try show(reopened, size: landscape)
        let focusRoute = reopened.routedInput
        workspace.sceneChanged(.inactive)
        workspace.sceneChanged(.inactive)
        reopened.input(.text("blocked during transient interruption"))
        let focusStart = labClock()
        workspace.sceneChanged(.active)
        let focusUS = Int((labClock() - focusStart) * 1_000_000)
        focusRoute(.text("transient stale input"))
        guard reopened.canInput, reopened.frame != nil, reopened.desktopZoom == savedView,
              !reopened.isParked, reopened.recovery == nil else { throw LabError.invalid }
        let pauses = reopened.features?.canPauseDisplay == true
        guard windows || pauses else { throw LabError.invalid }
        var parkedCorrectly: Bool {
            reopened.frame == nil && (windows ? reopened.pausedPicture?.zoom == savedView : reopened.pausedPicture == nil)
        }
        let longRoute = reopened.routedInput
        step = "reading notifications"
        workspace.sceneChanged(.inactive)
        try await Task.sleep(nanoseconds: 3_000_000_000)
        let coveredRoute = reopened.routedInput
        reopened.input(.text("blocked under notifications"))
        guard !reopened.isParked, reopened.ready, reopened.frame != nil, reopened.pausedPicture == nil,
              !reopened.beginDirectTyping(generation: reopened.inputGeneration) else { throw LabError.invalid }
        try await measureReturn("overlay", to: reopened) { workspace.sceneChanged(.active) }
        longRoute(.text("stale after long interruption"))
        coveredRoute(.text("stale notification gesture"))
        guard reopened.pausedPicture == nil, reopened.desktopZoom == savedView,
              reopened.recovery == nil, reopened.canInput else { throw LabError.invalid }
        let parkedRoute = reopened.routedInput
        let last = reopened.frame?.sequence
        workspace.sceneChanged(.inactive)
        workspace.sceneChanged(.background)
        try await Task.sleep(nanoseconds: 320_000_000)
        guard reopened.isParked, !reopened.canInput, reopened.busy,
              !pauses || parkedCorrectly else {
            throw LabError.invalid
        }
        workspace.sceneChanged(.inactive)
        try await measureReturn("foreground", to: reopened) { workspace.sceneChanged(.active) }
        parkedRoute(.text("stale after foreground"))
        guard !reopened.isParked, reopened.pausedPicture == nil, reopened.desktopZoom == savedView,
              reopened.recovery == nil, !pauses || reopened.frame?.sequence != last else { throw LabError.invalid }
        let previousRoute = reopened.routedInput
        let grant = reopened.inputGeneration
        let previousFrame = reopened.frame?.sequence
        workspace.showDevices()
        guard workspace.current.id != savedTab, workspace.tabs.count == 1,
              workspace.current.remote !== reopened, reopened.isParked else { throw LabError.invalid }
        workspace.sceneChanged(.inactive)
        workspace.sceneChanged(.background)
        previousRoute(.text("stale before background"))
        reopened.input(.text("while in background"))
        try await Task.sleep(nanoseconds: 200_000_000)
        guard reopened.busy, reopened.ready, (reopened.frame == nil) == pauses, grant != reopened.inputGeneration,
              !reopened.beginDirectTyping(generation: reopened.inputGeneration) else { throw LabError.invalid }
        workspace.sceneChanged(.active)
        guard reopened.isParked, !reopened.canInput else { throw LabError.invalid }
        try await measureReturn("tab", to: reopened) { workspace.select(savedTab) }
        previousRoute(.text("stale after return"))
        guard !reopened.isParked, reopened.recovery == nil, reopened.code == nil,
              reopened.desktopZoom == savedView,
              !pauses || reopened.frame?.sequence != previousFrame else { throw LabError.invalid }
        if !windows && env["LAB_PARK_TEST"] == "1" {
            let stale = reopened.routedInput, before = reopened.inputGeneration
            workspace.sceneChanged(.inactive)
            workspace.sceneChanged(.background)
            try await Task.sleep(nanoseconds: 450_000_000)
            guard pauses, reopened.isParked, !reopened.canInput, parkedCorrectly else { throw LabError.invalid }
            try Data().write(to: folder.appendingPathComponent("leave"), options: .atomic)
            try await wait("suspended", 48) {
                FileManager.default.fileExists(atPath: folder.appendingPathComponent("continued").path)
            }
            workspace.sceneChanged(.inactive)
            try await measureReturn("suspended", to: reopened) { workspace.sceneChanged(.active) }
            guard reopened.inputGeneration != before, !reopened.isParked, reopened.code == nil,
                  reopened.pausedPicture == nil, reopened.desktopZoom == savedView else { throw LabError.invalid }
            stale(.text("stale after suspension"))
        }
        reopened.zoomFromTouch(DesktopZoom(), generation: reopened.inputGeneration)
        try await marker(1, in: another)
        try await click(1, reopened, in: another)
        try await Task.sleep(nanoseconds: 170_000_000)
        clear()
        reopened.disconnect()
        try output(["case": name, "runtime": "hidden-catalyst", "split": true,
                    "platform": windows ? "windows" : "macos", "pinned": true, "resumed": true,
                    "background": true, "displayPause": pauses, "sizes": sizes, "colors": colors,
                    "returnUS": returnUS, "focusUS": focusUS],
                   to: folder.appendingPathComponent("mobile.json"))
        #endif
    }
}
#endif
