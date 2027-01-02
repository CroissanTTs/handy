import AppKit
import CoreImage
import IOKit.hidsystem
@testable import OfficeDisplayCore
import Combine
import SwiftUI

// Only renders the current process's hidden content view. No screen capture, global
// events, accessibility permissions, real devices, listeners or pairing approvals.
@MainActor
@main
struct MacEntryCheck {
    private struct Failure: Error, CustomStringConvertible {
        let description: String
        init(_ text: String) { description = text }
    }

    @MainActor
    private final class TestListener: MacListener {
        var pointerEpoch: UInt64 = 0
        let certificateFingerprint = String(repeating: "a", count: 64)
        var starts = 0, stops = 0, decisions = 0
        var locks = 0
        func lockForStatus() { locks += 1 }
        var protects = false
        var screen: MacReceiver.Capture?
        func protectDesktop(capture: @escaping MacReceiver.Capture) -> Bool {
            guard protects else { return false }
            screen = capture
            return true
        }
        func restoreDesktop(pairings: MacPairings) throws { screen = nil; self.pairings = pairings }
        var pairings: MacPairings?
        var primaryAllowsInput = true
        var primaryIsPairedViewer = false
        var primaryHasPairedControl: Bool { primaryIsPairedViewer && primaryAllowsInput }
        var refreshes = 0
        func refreshDesktop() { refreshes += 1 }
        func remember(_ id: UUID) throws { decisions += 1 }
        func applyCurrentScope(to peer: MacPairings.Peer) throws { decisions += 1 }
        var temporaryAccess: MacTemporaryAccess?
        func allowTemporarily(_ id: UUID, access: MacTemporaryAccess) { temporaryAccess = access; decisions += 1 }
        func endTemporaryAccess() { temporaryAccess = nil }
        func forget(_ key: String) throws { try pairings?.remove(key) }
        var invites = 0, revocations = 0
        var reportListeningImmediately = true
        var setup: MacHostSetup?
        func start() {
            starts += 1
            if reportListeningImmediately { setup?.event(.listening(OfficeWire.port)) }
        }
        func displayChanged() {}
        func surfaceAvailable() {}
        func stop() { stops += 1 }
        func inviteController() { invites += 1; setup?.event(.companion(.waiting)) }
        func revokeClipboard() {}
        func revokeController() { revocations += 1; setup?.event(.companion(.closed)) }
        func decide(_ id: UUID, allow: Bool) { decisions += 1 }
    }

    // This policy check has no NSRunningApplication, actual quit request,
    // application launch, settings access or visible alert.
    private static func checkBuildSwitch() {
        typealias Result = MacBuildSwitch.Result
        func scenario(_ initial: [Int], same: Int? = nil, accept: Bool = true,
                      invalid: Int? = nil, changed: [Int]? = nil, denyExit: Bool = false,
                      timeout: Bool = false, lateArrival: Bool = false) -> (Result, [String]) {
            var peers = initial
            var events: [String] = []
            let answer = MacBuildSwitch.decide(
                running: { peers }, verified: { $0 != invalid }, currentBuild: { $0 == same },
                restore: { events.append("show\($0)") },
                confirm: { count in
                    events.append("confirm\(count)")
                    if let changed { peers = changed }
                    return accept
                },
                requestExit: { peer in
                    events.append("quit\(peer)")
                    return !denyExit
                },
                waitForExit: { old in
                    precondition(peers == old)
                    events.append("wait")
                    peers = lateArrival ? [9] : []
                    return !timeout
                })
            return (answer, events)
        }
        precondition(scenario([]) == (.launch, []))
        precondition(scenario([1], same: 1) == (.handled, ["show1"]))
        precondition(scenario([1], accept: false) == (.handled, ["confirm1"]))
        precondition(scenario([1, 2], invalid: 2) == (.unverified, []))
        precondition(scenario([1], changed: [2]) == (.unverified, ["confirm1"]))
        precondition(scenario([1], denyExit: true) == (.busy, ["confirm1", "quit1"]))
        precondition(scenario([1], timeout: true) == (.busy, ["confirm1", "quit1", "wait"]))
        precondition(scenario([1], lateArrival: true).0 == .busy)
        precondition(scenario([1, 2], changed: [2]) == (.launch, ["confirm2", "quit2", "wait"]))
        precondition(scenario([1, 2]) == (.launch, ["confirm2", "quit1", "quit2", "wait"]))
    }

    static func main() {
        checkBuildSwitch()
        if CommandLine.arguments.dropFirst() == ["--read-parent-fixture"] {
            let expected = MacCheckSummary(plain: .tcpReady, secure: .helloOK)
            exit(MacCheckSummary.read(pid: getppid()) == expected ? 0 : 1)
        }
        if CommandLine.arguments.dropFirst() == ["--receiver"] {
            guard #available(macOS 14, *) else { exit(1) }
            do { try checkAppReceiver() }
            catch { print("Mac receiver check failed: \(error)"); exit(1) }
            return
        }
        do { try run() }
        catch { print("Mac entry check failed: \(error)"); exit(1) }
    }

    private static func sampleDirectory() throws -> URL? {
        guard let folder = ProcessInfo.processInfo.environment["HANDY_ENTRY_SAMPLES"] else { return nil }
        let root = URL(fileURLWithPath: FileManager.default.currentDirectoryPath).appendingPathComponent(".tmp")
        let dir = URL(fileURLWithPath: folder, isDirectory: true).standardizedFileURL
        guard dir.deletingLastPathComponent().path == root.path,
              dir.path == dir.resolvingSymlinksInPath().path,
              dir.lastPathComponent.hasPrefix("handy-entry-samples-") else {
            throw Failure("Only save isolated fixtures in .tmp")
        }
        return dir
    }

    private static func checkLoginItem() throws {
        var status = MacLoginItem.Status.notRegistered
        var mutations = [Bool]()
        var opens = 0
        var shouldFail = false
        let item = MacLoginItem(read: { status }, change: { value in
            mutations.append(value)
            if shouldFail { throw Failure("simulated denial") }
            status = value ? .requiresApproval : .notRegistered
        }, settings: { opens += 1 })
        item.refresh()
        item.setEnabled(false)
        guard mutations.isEmpty && opens == 0 else { throw Failure("Login item changed on its own") }
        item.setEnabled(true)
        guard mutations == [true], item.status == .requiresApproval else { throw Failure("Approval not shown") }
        item.setEnabled(true)
        guard opens == 1, mutations == [true] else { throw Failure("Repeated login registration") }
        item.setEnabled(false)
        guard item.status == .notRegistered else { throw Failure("Could not withdraw login item") }
        status = .enabled
        item.refresh()
        item.setEnabled(true)
        guard item.status == .enabled, mutations == [true, false] else { throw Failure("Ignored system status") }
        shouldFail = true
        item.setEnabled(false)
        guard item.failed && item.status == .enabled else { throw Failure("False login success") }
        shouldFail = false
        item.setEnabled(false)
        guard !item.failed && item.status == .notRegistered else { throw Failure("Could not clear item") }
        status = .notFound
        item.setEnabled(true)
        guard item.status == .notFound, mutations == [true, false, false, false] else {
            throw Failure("Unrecognized application registered")
        }
        print("Login item state, approval, cancellation, denial and external changes passed (isolated)")
    }

    private static func run() throws {
        guard #available(macOS 14, *) else { throw Failure("Requires macOS 14 or later") }
        let app = NSApplication.shared
        app.setActivationPolicy(.prohibited)
        app.finishLaunching()
        if CommandLine.arguments.dropFirst() == ["--clipboard"] {
            try checkClipboardItem()
            try checkCanvasKeyboard()
            return
        }
        if CommandLine.arguments.dropFirst() == ["--frames"] {
            try checkFrameIsolation()
            try checkFrameNotifications()
            try checkDesktopLayer()
            return
        }
        try checkHandyWindowAccess()
        if CommandLine.arguments.dropFirst() == ["--tray"] {
            try checkTrayAndHostIdentity()
            try checkCaptureFilters()
            try checkRemoteArrowEvents()
            return
        }
        try checkLoginItem()
        try checkPausedDesktop()
        try checkMobileControls()
        try checkClipboardItem()
        try checkInvitationCode()
        try checkLocalSummary()
        try checkKeyboard()
        try checkScroll()
        try checkMouseButtons()
        try checkPointer()
        try checkPaintedPointer()
        try checkCanvasKeyboard()
        try checkKeyboardEditor()
        try checkWindowIsolation()
        try checkWorkspace()
        try checkActionOwnership()
        try checkSavedShortcuts()
        try checkFileResults()
        try checkFileBatches()
        try checkRateLabels()
        try checkControllerAccess()
        try checkFrameIsolation()
        try checkFrameNotifications()
        try checkDesktopLayer()
        try checkComputerList()
        try checkArtworkOwnership()
        try checkCaptureFilters()
        try checkTrayAndHostIdentity()
        for size in [CGSize(width: 960, height: 640), CGSize(width: 600, height: 490)] {
            try check(size)
        }
    }

    private static func checkDesktopLayer() throws {
        func buffer(_ width: Int, _ height: Int) throws -> CGContext {
            guard let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                                          bytesPerRow: width * 4, space: CGColorSpaceCreateDeviceRGB(),
                                          bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue |
                                              CGBitmapInfo.byteOrder32Big.rawValue) else {
                throw Failure("Missing desktop test context")
            }
            return context
        }
        func picture(_ width: Int, _ height: Int, _ alternate: Bool) throws -> CGImage {
            let c = try buffer(width, height)
            c.setFillColor(red: 1, green: alternate ? 1 : 0, blue: 0, alpha: 1)
            c.fill(CGRect(x: 0, y: 0, width: width, height: height))
            c.setFillColor(red: 0, green: alternate ? 0 : 1, blue: 1, alpha: 1)
            c.fill(CGRect(x: 0, y: height / 2, width: width / 2, height: height / 2))
            guard let image = c.makeImage() else { throw Failure("Missing asymmetric test pattern") }
            return image
        }
        func send(_ remote: Remote, _ image: CGImage, _ serial: UInt32) {
            remote.frame = PCFrame(sequence: serial, image: image, x: 23, y: 28, visible: true)
        }
        func identify(_ view: NSView) -> DesktopBitmap.Canvas? {
            if let found = view as? DesktopBitmap.Canvas { return found }
            for child in view.subviews {
                if let found = identify(child) { return found }
            }
            return nil
        }
        func settle(_ view: NSView) {
            view.layoutSubtreeIfNeeded()
            RunLoop.main.run(until: Date().addingTimeInterval(0.045))
            view.layoutSubtreeIfNeeded()
        }
        func inspect(_ canvas: DesktopBitmap.Canvas, expected image: CGImage) throws {
            let layer = canvas.bitmap
            guard (layer.contents as AnyObject?) === image,
                  canvas.layer?.masksToBounds == true,
                  layer.contentsGravity == .resize, layer.animation(forKey: "contents") == nil,
                  canvas.hitTest(.zero) == nil, !canvas.acceptsFirstResponder,
                  !canvas.isHiddenOrHasHiddenAncestor, layer.bounds.width > 0, layer.bounds.height > 0 else {
                throw Failure("Desktop \(canvas.bounds) \(layer.bounds) mask \(canvas.layer?.masksToBounds == true), visible \(!canvas.isHiddenOrHasHiddenAncestor), window \(canvas.window != nil), expected \((layer.contents as AnyObject?) === image), animated \(layer.animation(forKey: "contents") != nil)")
            }
            let w = Int(layer.bounds.width), h = Int(layer.bounds.height)
            let actual = try buffer(w, h), expected = try buffer(w, h)
            layer.render(in: actual)
            expected.draw(image, in: CGRect(x: 0, y: 0, width: w, height: h))
            guard let a = actual.data?.assumingMemoryBound(to: UInt8.self),
                  let b = expected.data?.assumingMemoryBound(to: UInt8.self) else { throw Failure("Bitmap pixels") }
            for y in [h/4, 3*h/4] {
                for x in [w/4, 3*w/4] {
                    let start = (y*w + x)*4
                    guard (start..<(start + 4)).allSatisfy({ abs(Int(a[$0]) - Int(b[$0])) <= 2 }) else {
                        throw Failure("Rotated or stale quadrant \(x),\(y): \(Array(UnsafeBufferPointer(start: a+start, count: 4))) vs \(Array(UnsafeBufferPointer(start: b+start, count: 4)))")
                    }
                }
            }
        }

        func inspectPointer(_ canvas: DesktopBitmap.Canvas, remote: Remote, stretch: Bool = false,
                            zoom: DesktopZoom = DesktopZoom()) throws {
            guard let frame = remote.frame, let layer = canvas.layer, !canvas.isFlipped, !layer.isGeometryFlipped,
                  let viewport = DesktopViewport(desktopWidth: frame.image.width, desktopHeight: frame.image.height,
                                                 in: canvas.bounds, stretch: stretch, zoom: zoom),
                  frame.visible, let tip = viewport.position(x: frame.x, y: frame.y) else {
                throw Failure("Invalid desktop or pointer transform")
            }
            let cursor = canvas.pointer
            guard !cursor.isHidden, cursor.animationKeys()?.isEmpty != false,
                  abs(cursor.position.x - tip.x) < 0.01,
                  abs(canvas.bounds.height - cursor.position.y - tip.y) < 0.01,
                  cursor.contentsScale == canvas.window?.backingScaleFactor else {
                throw Failure("Cursor at \(cursor.position) instead of \(tip), canvas \(canvas.bounds)")
            }
            // Check the whole composited layer. A correct model-layer position
            // alone doesn't verify the anchor point, Y direction or outline.
            let w = Int(canvas.bounds.width), h = Int(canvas.bounds.height)
            let x = Int(tip.x), y = Int(tip.y)
            guard x > 4, y > 4, x + 21 < w, y + 24 < h else { return }
            let rendered = try buffer(w, h)
            layer.render(in: rendered)
            guard let pixels = rendered.data?.assumingMemoryBound(to: UInt8.self) else {
                throw Failure("No cursor pixels")
            }
            func rgb(_ dx: Int, _ dy: Int) -> [UInt8] {
                let offset = ((y + dy) * w + x + dx) * 4
                return [pixels[offset], pixels[offset + 1], pixels[offset + 2]]
            }
            guard rgb(4, 8).allSatisfy({ $0 > 225 }), rgb(6, 12).allSatisfy({ $0 > 225 }),
                  (-3...0).contains(where: { rgb($0, 6).allSatisfy({ $0 < 85 }) }),
                  rgb(-4, -4).contains(where: { $0 < 200 }), rgb(20, 23).contains(where: { $0 < 200 }) else {
                throw Failure("Cursor shape or outline at \(tip), observed \(rgb(4, 8)) \(rgb(6, 12))")
            }
        }

        let a = Remote(), b = Remote()
        let first = try picture(320, 180, false), second = try picture(320, 180, true)
        let portrait = try picture(180, 320, true)
        let box = CGRect(x: 0, y: 0, width: 640, height: 480)
        let window = NSWindow(contentRect: box, styleMask: .borderless, backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        defer { window.contentView = nil; window.close() }
        func root(_ remote: Remote, stretch: Bool = false, zoom: DesktopZoom = DesktopZoom()) -> LiveDesktop {
            LiveDesktop(frames: remote.displayFrames, stretch: stretch, zoom: zoom,
                        pointerSize: .standard, showPointer: true)
        }
        send(a, first, 1)
        let host = NSHostingView(rootView: root(a))
        host.frame = box
        window.contentView = host
        func canvas(_ remote: Remote, stretch: Bool = false,
                    zoom: DesktopZoom = DesktopZoom()) throws -> DesktopBitmap.Canvas {
            settle(host)
            guard !window.isVisible, let image = remote.frame?.image,
                  let view = identify(host), let viewport = DesktopViewport(desktopWidth: image.width,
                      desktopHeight: image.height, in: box, stretch: stretch, zoom: zoom)
            else { throw Failure("Missing hidden desktop view") }
            let rect = view.convert(view.bitmap.frame, to: host)
            guard abs(rect.minX - viewport.rect.minX) <= 1, abs(rect.minY - viewport.rect.minY) <= 1,
                  abs(rect.width - viewport.rect.width) <= 1, abs(rect.height - viewport.rect.height) <= 1 else {
                throw Failure("Mac desktop image/input mismatch \(rect) vs \(viewport.rect)")
            }
            try inspect(view, expected: image)
            try inspectPointer(view, remote: remote, stretch: stretch, zoom: zoom)
            return view
        }
        let view = try canvas(a)
        for n: UInt32 in 2...241 {
            let image = n.isMultiple(of: 2) ? second : first
            send(a, image, n)
            guard (view.bitmap.contents as AnyObject?) === image else { throw Failure("Missed image \(n)") }
        }
        send(a, second, 242)
        try inspect(view, expected: second)
        send(a, portrait, 243)
        guard view.bitmap.contents == nil, view.pointer.isHidden else { throw Failure("New geometry in stale canvas") }
        _ = try canvas(a)
        host.rootView = root(a, stretch: true)
        _ = try canvas(a, stretch: true)
        let zoom = DesktopZoom(scale: 2, center: CGPoint(x: 0.55, y: 0.6))
        host.rootView = root(a, zoom: zoom)
        _ = try canvas(a, zoom: zoom)
        send(b, first, 1)
        host.rootView = root(b)
        let other = try canvas(b)
        send(a, second, 244)
        try inspect(other, expected: first)
        b.frame = nil
        guard other.bitmap.contents == nil, other.pointer.isHidden else { throw Failure("Disconnected desktop pixels retained") }
        settle(host)
        guard identify(host) == nil else { throw Failure("Disconnected desktop view retained") }
        // Same-size switch and temporary window detachment do not change
        // dimensions. Subscription identity still has to follow the new peer.
        let holder = NSView(frame: box), reusable = DesktopBitmap.Canvas(frame: box)
        window.contentView = holder
        reusable.bind(a.displayFrames, width: 320, height: 180)
        guard reusable.bitmap.contents == nil, reusable.pointer.isHidden else { throw Failure("Painted a detached desktop") }
        holder.addSubview(reusable)
        try inspect(reusable, expected: second)
        send(b, first, 2)
        reusable.bind(b.displayFrames, width: 320, height: 180)
        send(a, second, 245)
        try inspect(reusable, expected: first)
        reusable.removeFromSuperview()
        send(b, second, 3)
        guard reusable.bitmap.contents == nil, reusable.pointer.isHidden else { throw Failure("Off-window pixels retained") }
        holder.addSubview(reusable)
        try inspect(reusable, expected: second)
        func move(_ x: Int, _ y: Int, visible: Bool = true) {
            b.frame = PCFrame(sequence: 4, image: second, x: x, y: y, visible: visible)
        }
        move(98, 81)
        try inspectPointer(reusable, remote: b)
        move(111, 112, visible: false)
        guard reusable.pointer.isHidden else { throw Failure("Hidden pointer appeared") }
        move(320, 112)
        guard reusable.pointer.isHidden else { throw Failure("Out-of-range pointer appeared") }
        move(139, 105)
        reusable.bind(b.displayFrames, width: 320, height: 180, showPointer: false)
        guard reusable.pointer.isHidden else { throw Failure("Pointer setting did not hide cursor") }
        reusable.bind(b.displayFrames, width: 320, height: 180, zoom: zoom)
        try inspectPointer(reusable, remote: b, zoom: zoom)
        reusable.setFrameSize(CGSize(width: 291, height: 433))
        settle(holder)
        try inspectPointer(reusable, remote: b, zoom: zoom)
        move(311, 11)
        try inspectPointer(reusable, remote: b, zoom: zoom)
        reusable.bind(b.displayFrames, width: 320, height: 180, stretch: true)
        move(163, 97)
        try inspectPointer(reusable, remote: b, stretch: true)
        reusable.detach()
        send(b, first, 5)
        guard reusable.bitmap.contents == nil, reusable.pointer.isHidden else { throw Failure("Late frame after dismantle") }
        print("Mac layer: 240 pixel swaps, rendered pointer, input, fit, stretch, zoom, resize, switches, reattach and clear passed")
    }

    private static func checkFrameNotifications() throws {
        let remote = Remote()
        let first = try SyntheticDesktop(compact: true).capture().image
        guard let other = first.copy(), let small = first.cropping(to: CGRect(x: 0, y: 0, width: 80, height: 50))
        else { throw Failure("Missing synthetic bitmaps") }
        var geometry = 0, pictures = 0
        let view = remote.displayFrames.objectWillChange.sink { geometry += 1 }
        let media = remote.displayFrames.updates.sink { if $0 != nil { pictures += 1 } }
        defer { view.cancel(); media.cancel() }
        for n: UInt32 in 1...240 {
            remote.frame = PCFrame(sequence: n, image: n.isMultiple(of: 2) ? first : other,
                                   x: Int(n), y: 7, visible: false)
        }
        print("Mac desktop updates for \(pictures) fixed-size images: \(geometry)")
        guard geometry == 1, pictures == 240 else { throw Failure("Pixel-only frames invalidated the Mac viewport") }
        remote.frame = PCFrame(sequence: 241, image: first, x: 22, y: 19, visible: true)
        remote.frame = PCFrame(sequence: 242, image: first, x: 22, y: 19, visible: true)
        remote.frame = PCFrame(sequence: 243, image: first, x: 23, y: 19, visible: true)
        remote.frame = PCFrame(sequence: 244, image: first, x: 23, y: 20, visible: true)
        remote.frame = PCFrame(sequence: 245, image: first, x: 23, y: 20, visible: false)
        remote.frame = PCFrame(sequence: 246, image: small, x: 0, y: 0, visible: false)
        remote.frame = nil
        remote.frame = nil
        guard geometry == 3, pictures == 246 else {
            throw Failure("Pointer delivery invalidated geometry or lost a frame (\(geometry), \(pictures))")
        }
    }

    private static func checkFrameIsolation() throws {
        let remote = Remote()
        let image = try SyntheticDesktop(compact: true).capture().image
        var uiUpdates = 0, frames: [UInt32] = []
        let ui = remote.objectWillChange.sink { uiUpdates += 1 }
        let media = remote.displayFrames.updates.compactMap { $0?.sequence }.sink { frames.append($0) }
        defer { ui.cancel(); media.cancel() }
        for n: UInt32 in 1...120 {
            remote.frame = PCFrame(sequence: n, image: image, x: Int(n), y: 12, visible: true)
        }
        guard uiUpdates == 1, frames == Array(UInt32(1)...120), remote.frame?.x == 120 else {
            throw Failure("A normal frame or cursor update rebuilt the whole session")
        }
        remote.frame = nil
        guard uiUpdates == 2, remote.displayFrames.frame == nil else {
            throw Failure("Cleared frame must immediately remove the old desktop and input surface")
        }
    }

    @available(macOS 14, *)
    private static func checkArtworkOwnership() throws {
        let suite = "HandyAppearance-" + UUID().uuidString
        let prefs = UserDefaults(suiteName: suite)!
        defer { prefs.removePersistentDomain(forName: suite) }
        let key = String(repeating: "7", count: 64), other = String(repeating: "8", count: 64)
        let host = SessionDevice(identity: .host(key), hint: .air, defaults: prefs)
        host.select(PCDeviceLook(.laptop))
        guard host.custom == nil, host.detected == .air else { throw Failure("Host platform changed by artwork") }
        host.select(PCDeviceLook(.air, finish: .cream))
        let stored = SessionDevice(identity: .host(key), hint: .mac, defaults: prefs)
        guard stored.look.asset == "air--cream", !stored.permits(.ipad),
              SessionDevice(identity: .host(other), hint: .mac, defaults: prefs).look.asset == "mac"
        else { throw Failure("Manual appearance escaped its verified identity") }
        stored.select(nil)
        guard stored.look.asset == "air" else { throw Failure("Failed to restore automatic appearance") }
        let peer = TestListener()
        let receiver = MacSharingSession(preferences: prefs,
            checkPermissions: { MacSharingPermissions(screen: true, input: true) }) { setup in
            peer.setup = setup
            return peer
        }
        receiver.start(synthetic: false)
        guard let setup = peer.setup, setup.deviceKind == .localMac else { throw Failure("No Mac kind") }
        setup.recognized(key, .ipad, false)
        guard receiver.primaryDevice == nil else { throw Failure("Unapproved appearance") }
        setup.event(.authorized)
        setup.recognized(key, .ipad, false)
        setup.recognized(other, .iphone, true)
        guard receiver.primaryDevice?.detected == .ipad, receiver.secondDevice == nil else {
            throw Failure("Unapproved secondary appearance or namespace collision")
        }
        setup.event(.companion(.approved))
        setup.recognized(other, .iphone, true)
        setup.event(.companion(.connected))
        guard receiver.secondDevice?.detected == .iphone else { throw Failure("Missing second device") }
        setup.event(.companion(.closed))
        guard receiver.secondDevice == nil, receiver.primaryDevice != nil else { throw Failure("Stale second device") }
        setup.event(.disconnected)
        guard receiver.primaryDevice == nil else { throw Failure("Disconnected device still visible") }
        receiver.stop()
        receiver.start(synthetic: true)
        peer.setup?.event(.authorized)
        setup.recognized(other, .ipad, false)
        guard receiver.primaryDevice == nil else { throw Failure("Old receiver updated a synthetic session") }
        receiver.stop()
    }

    private static func checkComputerList() throws {
        let rows = ComputerRow.list(preferred: "fixed.invalid", saved: ["saved.invalid", "fixed.invalid"],
                                       nearby: ["new.invalid", "saved.invalid", "new.invalid"])
        guard rows.map(\.host) == ["fixed.invalid", "saved.invalid", "new.invalid"],
              rows.map(\.saved) == [true, true, false], rows.map(\.nearby) == [false, true, true],
              rows.map(\.preferred) == [true, false, false],
              ComputerRow.list(preferred: "target.invalid", saved: [], nearby: []).first?.saved == false,
              ComputerRow.list(preferred: nil, saved: [], nearby: []).isEmpty else {
            throw Failure("The saved, pinned and discovered states must stay independent")
        }
        let suite = "HandyEntry-" + UUID().uuidString
        let prefs = UserDefaults(suiteName: suite)!
        defer { prefs.removePersistentDomain(forName: suite) }
        prefs.set(["saved.invalid"], forKey: "devices")
        prefs.set("pinned.invalid", forKey: "preferredHost")
        let candidate = Remote(preferences: prefs)
        guard candidate.selectedHost == "pinned.invalid", !candidate.busy, !candidate.isListed,
              candidate.connectionNotice.contains("首次连接"),
              candidate.strategy == .auto, candidate.displayRate == .kbps4096,
              candidate.mode == .desktop else { throw Failure("Unexpected Mac connection defaults") }
        guard !candidate.selectSavedForManagement("pinned.invalid"),
              candidate.selectedHost == "pinned.invalid",
              candidate.selectSavedForManagement("saved.invalid"),
              candidate.selectedHost == "saved.invalid",
              !candidate.busy, candidate.isListed, !candidate.isPreferred,
              candidate.connectionNotice.contains("已保存"),
              prefs.string(forKey: "preferredHost") == "pinned.invalid" else {
            throw Failure("Selecting a computer should only change the target")
        }
        candidate.status = "连接尝试失败"
        guard candidate.connectionNotice == candidate.status else { throw Failure("Pairing hint hid an error") }
        let invite = PCInvitation(host: "saved.invalid", fingerprint: String(repeating: "a", count: 64))!
        candidate.useInvitation(invite)
        candidate.selectComputer("saved.invalid")
        guard candidate.invitation != nil, !candidate.selectSavedForManagement("saved.invalid") else {
            throw Failure("A management action could replace the current invitation")
        }
        candidate.selectComputer("bogus host")
        guard candidate.invitation != nil, candidate.isListed else { throw Failure("Invalid selection accepted") }
        candidate.selectComputer("other.invalid")
        guard candidate.invitation == nil, !candidate.isListed, !candidate.busy else {
            throw Failure("Selection reused trust or started a connection")
        }
        candidate.busy = true
        guard !candidate.selectSavedForManagement("saved.invalid"),
              candidate.selectedHost == "other.invalid" else { throw Failure("Retargeted a busy session") }
        candidate.busy = false
        prefs.set([String](), forKey: "devices")
        guard !candidate.selectSavedForManagement("saved.invalid"),
              candidate.selectedHost == "other.invalid" else { throw Failure("Stale menu used a removed pairing") }
    }

    @available(macOS 14, *)
    private static func checkHandyWindowAccess() throws {
        let suite = "HandyWindowAccess." + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: suite) else { throw Failure("No window preferences") }
        defer { prefs.removePersistentDomain(forName: suite) }
        let listener = TestListener()
        let host = MacSharingSession(preferences: prefs, checkPermissions: {
            MacSharingPermissions(screen: true, input: true)
        }) { setup in listener.setup = setup; return listener }
        let menu = MacMenuBar()
        host.launch(in: menu)
        defer { host.stop() }
        host.consoleChanged(.initial, snapshot: .init(active: true, displayAsleep: false, lockReported: false))
        guard let setup = listener.setup, host.handyWindowRevision == nil, host.canEditLoginAccess else {
            throw Failure("Unconnected desktop unexpectedly shared Handy")
        }
        setup.event(.authorized)
        setup.event(.sharing)
        guard host.handyWindowRevision == nil else { throw Failure("Unsaved approval shared Handy") }
        listener.primaryIsPairedViewer = true
        listener.primaryAllowsInput = false
        guard host.handyWindowRevision == nil else { throw Failure("View-only desktop shared Handy") }
        listener.primaryAllowsInput = true
        guard let visible = host.handyWindowRevision, !host.canEditLoginAccess else {
            throw Failure("A paired controller needs the ordinary window without changing lock permissions")
        }
        setup.onDisplayPause(true)
        guard host.handyWindowRevision == nil else { throw Failure("Suspended desktop shared Handy") }
        setup.onDisplayPause(false)
        setup.event(.companion(.waiting))
        guard host.handyWindowRevision == visible else { throw Failure("A waiting slot excluded the main viewer") }
        for state in [MacCompanionState.approved, .connected] {
            setup.event(.companion(state))
            guard host.handyWindowRevision == nil else { throw Failure("Additional input source gained Handy") }
        }
        setup.event(.companion(.closed))
        setup.event(.disconnected)
        setup.event(.controlling(width: 640, height: 480))
        guard host.handyWindowRevision == nil else { throw Failure("An input-only connection exposed Handy") }
        setup.event(.disconnected)
        listener.temporaryAccess = .control
        setup.event(.authorized)
        setup.event(.sharing)
        guard host.handyWindowRevision == nil else { throw Failure("A temporary desktop shared Handy") }
        listener.temporaryAccess = nil
        setup.event(.disconnected)
        setup.event(.authorized)
        setup.event(.sharing)
        guard host.handyWindowRevision == visible else { throw Failure("Reconnected desktop lost Handy") }
        let outbound = Remote(preferences: prefs)
        outbound.code = "fixture"
        guard host.handyWindowRevision == nil else { throw Failure("A different window exposed its pairing code") }
        outbound.code = nil
        guard host.handyWindowRevision == nil else { throw Failure("A dismissing authentication view leaked") }
        print("Paired full desktop, temporary, input-only, view-only, pause, secondary and cross-window privacy passed")
    }

    @available(macOS 14, *)
    private static func checkCaptureFilters() throws {
        let session = UUID()
        func key(_ session: UUID, _ processes: Set<pid_t>, id: CGDirectDisplayID = 1) throws -> MacCaptureScope {
            guard let geometry = MacCaptureGeometry(displayID: id, bounds: CGRect(x: 0, y: 0, width: 2560, height: 1440),
                                                    pixelWidth: 5120, pixelHeight: 2880, limit: .native)
            else { throw Failure("Missing synthetic geometry") }
            return MacCaptureScope(session: session, geometry: geometry, processes: processes)
        }
        let one = try key(session, [7])
        let more = try key(session, [7, 9])
        guard one.canStream(excluding: [7]), !one.canStream(excluding: [9]),
              !one.canStream(excluding: [7, 9]), !more.canStream(excluding: [7, 9]),
              !more.canExclude([7]), more.canExclude([7, 9]), more.canExclude([7, 9, 11]),
              try !key(session, []).canExclude([]) else {
            throw Failure("A continuous stream must exclude the exact current Handy process")
        }
        for changed in [try key(UUID(), [7]), try key(session, [7], id: 2), try key(session, [8]), more] {
            guard one != changed else { throw Failure("Feed survived a session, display or process change") }
        }
        var visible = one
        visible.sharedProcess = 7
        var competing = more
        competing.sharedProcess = 7
        var wrongOwner = one
        wrongOwner.sharedProcess = 8
        guard visible != one, visible.exposesHandy, !visible.keepsPrivate(7), visible.keepsPrivate(8),
              visible.canStream(excluding: []), visible.canExclude([]),
              !visible.canExclude([7]), !visible.canStream(excluding: [9]),
              !one.exposesHandy, one.keepsPrivate(7), !one.canExclude([]),
              !wrongOwner.exposesHandy, !competing.exposesHandy, competing.keepsPrivate(7),
              competing.canExclude([7, 9]), !competing.canStream(excluding: []) else {
            throw Failure("Only the intended Handy instance may be in an approved desktop")
        }
        var time: TimeInterval = 100
        let privacy = MacPrivatePresentation(now: { time })
        let home = NSObject()
        var other: NSObject? = NSObject()
        guard let original = privacy.visibleRevision else { throw Failure("Unexpected private UI") }
        privacy.update(home, sensitive: true)
        privacy.update(other!, sensitive: true)
        privacy.update(home, sensitive: false)
        time += 5
        guard privacy.visibleRevision == nil else { throw Failure("Other local approval was no longer protected") }
        other = nil
        guard privacy.visibleRevision == nil else { throw Failure("The dismissing sheet must stay private") }
        time += 2
        guard let restored = privacy.visibleRevision, restored != original else {
            throw Failure("A dismissed approval reused the capture generation")
        }
        privacy.update(home, sensitive: true)
        privacy.update(home, sensitive: false)
        time += 2
        guard let current = privacy.visibleRevision, current != restored else {
            throw Failure("Approval shown and dismissed during capture did not invalidate its frame")
        }
        var renewed = visible
        renewed.privacyRevision = current
        guard renewed != visible else { throw Failure("Capture filter crossed a privacy transition") }
        print("Synthetic capture stream ownership, display changes, Handy access and local sheets passed")
    }

    private static func checkControllerAccess() throws {
        var checks = 0
        func screen() -> Bool { checks += 1; return false }
        let controller = MacSharingAccess(display: false, control: true, folder: nil)
        guard controller.canStart(screen: screen(), input: true),
              !controller.canStart(screen: screen(), input: false), checks == 0,
              controller.permissions.contains("不共享画面"),
              !MacSharingAccess(display: false, control: false, folder: nil).canStart(screen: true, input: true),
              MacSharingAccess(display: false, control: false, folder: URL(fileURLWithPath: "/"))
                .canStart(screen: false, input: false),
              !MacSharingAccess(display: false, control: true, folder: URL(fileURLWithPath: "/"))
                .canStart(screen: false, input: false),
              !MacSharingAccess(display: true, control: true, folder: nil).canStart(screen: screen(), input: true),
              checks == 1,
              MacSharingAccess(display: true, control: false, folder: nil).canStart(screen: true, input: false)
        else { throw Failure("Unexpected control, screen or file access") }
        guard let normal = MacSharingAccess.inputSize(CGSize(width: 1920, height: 1080)),
              normal == (1920, 1080),
              let large = MacSharingAccess.inputSize(CGSize(width: 5120, height: 2880)),
              large.0 <= 4096, large.1 <= 4096, large.0 * large.1 <= 8_847_360,
              abs(large.0 * 9 - large.1 * 16) < 16,
              MacSharingAccess.inputSize(.zero) == nil else { throw Failure("Controller coordinate space") }
        print("Independent controller permission and input coordinate checks passed")
        if #available(macOS 14, *) {
            try checkLocalFileScope()
            try checkPermissionRefresh()
            try checkAppReceiver()
        }
    }

    @available(macOS 14, *)
    private static func checkProtectedReception() throws {
        let suite = "HandyConsoleCheck-" + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: suite) else { throw Failure("Console preferences") }
        defer { prefs.removePersistentDomain(forName: suite) }
        let listener = TestListener()
        listener.protects = true
        var external = true, begins = 0, ends = 0, checks = 0, wakes = 0, deniedReads = 0
        let power = MacHostPower(pluggedIn: { external }, observeChanges: false, onDisplayRequest: { wakes += 1 }, begin: {
            begins += 1
            return { ends += 1 }
        })
        let host = MacSharingSession(preferences: prefs, power: power, reloadPairings: { fingerprint in
            checks += 1
            if deniedReads > 0 { deniedReads -= 1; throw Devices.Failure.keychain }
            return try MacPairings(host: fingerprint, data: nil) { _, _ in throw Failure("Wrote test credentials") }
        }, checkPermissions: { MacSharingPermissions(screen: true, input: true) }) { setup in
            listener.setup = setup
            return listener
        }
        let tray = MacMenuBar()
        let on = MacConsoleState.Snapshot(active: true, displayAsleep: false, lockReported: false)
        let off = MacConsoleState.Snapshot(active: true, displayAsleep: true, lockReported: false)
        let locked = MacConsoleState.Snapshot(active: true, displayAsleep: false, lockReported: true)
        host.launch(in: tray)
        host.consoleChanged(.initial, snapshot: on)
        guard host.listening, host.powerPolicy == .receiving, begins == 1 else { throw Failure("Availability") }
        host.consoleChanged(.displayOff, snapshot: off)
        guard host.listening, !host.protected, listener.stops == 0, listener.locks == 0 else {
            throw Failure("Display turning off locked the Mac")
        }
        external = false
        power.refresh()
        power.refresh()
        guard ends == 0, begins == 1, wakes == 0 else { throw Failure("Battery lost default reception") }
        host.powerPolicy = .pluggedIn
        guard ends == 1, begins == 1 else { throw Failure("AC only held an idle assertion on battery") }
        host.powerPolicy = .connected
        listener.setup?.event(.authorized)
        listener.setup?.event(.sharing)
        guard begins == 2, wakes == 0 else { throw Failure("Unexpected assertion or guest wake") }
        listener.primaryIsPairedViewer = true
        listener.setup?.onDisplayPause(true)
        listener.setup?.input(.button(1, true))
        guard wakes == 0 else { throw Failure("Paused desktop woke the display") }
        listener.setup?.onDisplayPause(false)
        guard wakes == 1, host.displayAsleep else { throw Failure("No paired display request") }
        host.consoleChanged(.displayOn, snapshot: on)
        host.consoleChanged(.displayOn, snapshot: on)
        guard host.lastTransition?.locked == false, host.lastTransition?.outcome == .joined else {
            throw Failure("New desktop during display sleep was not distinguished from a retained session")
        }
        host.consoleChanged(.displayOff, snapshot: off)
        power.releaseDisplay()
        listener.setup?.input(.key(65, true))
        listener.setup?.input(.button(1, false))
        guard wakes == 1, listener.refreshes == 2, host.displayAsleep, !host.protected else {
            throw Failure("Power event duplicated or non-click woke the display")
        }
        listener.setup?.input(.click(0, 0, 1, true))
        listener.setup?.input(.button(1, true))
        guard wakes == 2, listener.refreshes == 2, listener.stops == 0 else { throw Failure("Wake click not bounded") }
        host.consoleChanged(.locked, snapshot: locked)
        host.consoleChanged(.locked, snapshot: locked)
        host.consoleChanged(.displayOn, snapshot: on)
        guard host.listening, host.protected, listener.screen != nil, tray.state == .protected,
              listener.stops == 0, checks == 0, !host.canShowInvitation else {
            throw Failure("A display wake bypassed system lock or tore down a trusted listener")
        }
        host.consoleChanged(.displayOff, snapshot: off)
        guard listener.refreshes == 3 else { throw Failure("Protected display kept the awake surface") }
        listener.setup?.input(.button(1, true))
        guard wakes == 2, listener.refreshes == 3 else { throw Failure("Protected screen leaked input") }
        host.consoleChanged(.unlocked, snapshot: locked)
        guard host.protected, checks == 0 else { throw Failure("Early unlock won against current state") }
        host.consoleChanged(.displayOn, snapshot: on)
        guard !host.protected, listener.screen == nil, checks == 1, listener.starts == 1,
              host.lastTransition?.locked == true, host.lastTransition?.outcome == .retained else {
            throw Failure("Did not revalidate on the existing listener")
        }
        host.consoleChanged(.locked, snapshot: locked)
        host.consoleChanged(.activated, snapshot: on)
        guard !host.protected, checks == 2 else { throw Failure("Stale lock after owner activation") }
        deniedReads = 1
        host.consoleChanged(.locked, snapshot: locked)
        host.consoleChanged(.unlocked, snapshot: on)
        guard host.protected, checks == 3, listener.screen != nil else { throw Failure("Keychain race exposed desktop") }
        let deadline = Date().addingTimeInterval(2)
        while host.protected && Date() < deadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.02))
        }
        guard !host.protected, checks == 4, listener.screen == nil, listener.starts == 1,
              listener.stops == 0 else { throw Failure("Keychain retry lost protected session") }
        deniedReads = 1
        host.consoleChanged(.locked, snapshot: locked)
        host.consoleChanged(.unlocked, snapshot: on)
        host.consoleChanged(.locked, snapshot: locked)
        RunLoop.main.run(until: Date().addingTimeInterval(0.35))
        guard host.protected, checks == 5, listener.screen != nil else { throw Failure("Retry bypassed relock") }
        host.consoleChanged(.unlocked, snapshot: on)
        guard !host.protected, checks == 6 else { throw Failure("Latest unlock did not revalidate") }
        listener.setup?.event(.disconnected)
        guard ends == 2 else { throw Failure("Active-only assertion retained") }
        host.powerPolicy = .receiving
        host.consoleChanged(.locked, snapshot: locked)
        host.suspend(.sleep)
        guard listener.stops == 1, ends == 3, !host.listening else { throw Failure("System sleep ignored") }
        host.resume(.sleep)
        guard host.listening, host.protected, begins == 4 else { throw Failure("No protected reception on wake") }
        host.suspend(.switched)
        guard !host.listening, listener.stops == 2, ends == 4 else { throw Failure("User switch left service active") }
        host.resume(.switched)
        guard host.listening, host.protected else { throw Failure("User switch restored unprotected service") }
        host.stop()
        host.consoleChanged(.unlocked, snapshot: on)
        guard !host.listening, begins == ends, listener.decisions == 0, host.lastTransition == nil else {
            throw Failure("Stop lost or leaked activity")
        }
        var cycle = MacReceptionTransition(streaming: true)
        cycle.disconnected()
        guard cycle.result(streaming: false).outcome == .ended else { throw Failure("Lost disconnect") }
        cycle.connected()
        guard cycle.result(streaming: true).outcome == .joined else { throw Failure("Redial counted as retained") }
        var console = MacConsoleState()
        let inactive = MacConsoleState.Snapshot(active: false, displayAsleep: true, lockReported: false)
        guard console.update(.initial, inactive), !console.update(.wake, on),
              console.update(.locked, locked), console.update(.displayOn, on),
              console.update(.unlocked, locked), !console.update(.check, on) else {
            throw Failure("Inactive console, stale lock and display wake conflated")
        }
        var owner = on
        owner.foregroundActive = true
        var privateDesktop = locked
        privateDesktop.dataAvailable = false
        var changing = owner
        changing.dataAvailable = false
        let t = ContinuousClock.now
        guard console.update(.locked, locked, now: t),
              console.update(.foregroundChanged, owner, now: t),
              console.update(.check, owner, now: t + .seconds(3)),
              !console.confirmingReturn,
              console.update(.dataUnavailable, privateDesktop, now: t + .seconds(4)),
              console.update(.activated, changing, now: t + .seconds(5)),
              console.update(.dataAvailable, locked, now: t + .seconds(6)),
              console.update(.displayOn, on, now: t + .seconds(7)),
              console.update(.check, off, now: t + .seconds(8)),
              console.update(.foregroundChanged, owner, now: t + .seconds(9)),
              console.confirmingReturn,
              console.update(.check, owner, now: t + .seconds(9) + .milliseconds(90)),
              console.update(.check, inactive, now: t + .seconds(10)),
              !console.confirmingReturn, console.update(.check, owner, now: t + .seconds(11)),
              console.update(.locked, locked, now: t + .seconds(12)),
              console.update(.check, owner, now: t + .seconds(13)),
              console.update(.check, owner, now: t + .seconds(14)) else {
            throw Failure("Clock, keybag, activation, inactive console or relock bypassed protection")
        }
        guard console.update(.unlocked, locked), console.unlockPending else { throw Failure("Early unlock lost") }
        console.invalidateReturn()
        guard console.update(.check, owner), !console.unlockPending, !console.confirmingReturn else {
            throw Failure("Pending unlock crossed a user switch")
        }
        var login = locked
        login.systemLoginActive = true
        var prompt = on
        prompt.systemLoginActive = true
        guard console.update(.locked, login, now: t),
              console.update(.displayOn, prompt, now: t + .seconds(1)),
              console.update(.activated, prompt, now: t + .seconds(2)),
              console.update(.check, on, now: t + .seconds(3)),
              console.update(.check, owner, now: t + .seconds(4)),
              !console.update(.check, owner, now: t + .seconds(5)) else {
            throw Failure("The GUI lock cycle can complete without a keybag transition")
        }
        guard console.update(.locked, login), console.update(.unlocked, prompt),
              !console.update(.check, owner) else {
            throw Failure("Unlock notification released the desktop while loginwindow was still active")
        }
        guard console.update(.locked, login), console.update(.check, owner, now: t),
              console.update(.locked, locked, now: t + .seconds(1)),
              console.update(.check, owner, now: t + .seconds(2)),
              console.update(.check, owner, now: t + .seconds(3)) else {
            throw Failure("Login window evidence crossed a fresh lock")
        }
        var titles = Set<String>()
        for action in MacPrivacyFrame.Action.allCases {
            let picture = try MacPrivacyFrame.make(action)
            guard titles.insert(action.copy.title).inserted, !action.copy.hint.isEmpty,
                  picture.isWaitingScreen, picture.loginSession == nil, picture.cursor == nil, picture.captureGeometry == nil,
                  picture.image.width == 960, picture.image.height == 540 else { throw Failure("Waiting screen") }
            // A self-contained, opaque fallback with a visible central affordance.
            // No pixels from the prior desktop, system prompt or account data.
            let w = picture.image.width, h = picture.image.height
            var pixels = [UInt32](repeating: .max, count: w * h)
            let visible = pixels.withUnsafeMutableBytes { data -> Bool in
                guard let surface = CGContext(data: data.baseAddress, width: w, height: h,
                    bitsPerComponent: 8, bytesPerRow: 4 * w, space: CGColorSpaceCreateDeviceRGB(),
                    bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)
                else { return false }
                surface.setBlendMode(.copy)
                surface.draw(picture.image, in: CGRect(x: 0, y: 0, width: w, height: h))
                let rgb = data.bindMemory(to: UInt32.self)
                guard rgb.allSatisfy({ $0 >> 24 == 255 }), rgb[0] != 0xff000000 else { return false }
                let center = rgb[(w * h / 4)..<(w * h * 3 / 4)]
                return center.lazy.filter { ($0 & 0x00ffffff) > 0x00aaaaaa }.prefix(200).count == 200
            }
            guard visible else { throw Failure("Sleeping or unavailable lock surface is featureless black") }
            if let dir = try sampleDirectory() {
                let image = NSBitmapImageRep(cgImage: picture.image)
                if action == .wake {
                    guard let data = image.representation(using: .png, properties: [:]) else { throw Failure("PNG") }
                    try data.write(to: dir.appendingPathComponent("mac-privacy.png"), options: .withoutOverwriting)
                }
                // Synthetic local artwork only. No real login image may enter this fixture.
                guard let sample = image.representation(using: .jpeg, properties: [.compressionFactor: 0.93]) else {
                    throw Failure("Cover sample")
                }
                try sample.write(to: dir.appendingPathComponent("cover-\(action.rawValue).jpg"), options: .withoutOverwriting)
            }
        }
        print("Display sleep, protected TCP, revalidation, power changes and user switch passed")
    }

    /// A login item must recover without a window becoming active.
    @available(macOS 14, *)
    private static func checkLoginItemStartup() throws {
        let name = "HandyLoginItemCheck-" + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: name) else { throw Failure("Startup preferences") }
        defer { prefs.removePersistentDomain(forName: name) }
        prefs.set(["display": true, "input": false, "deviceFiles": false, "fileWrite": false,
                   "clipboard": false], forKey: "Handy.receiver.scope.v1")
        let awake = MacConsoleState.Snapshot(active: true, displayAsleep: false, lockReported: false)
        let tray = MacMenuBar(), listener = TestListener()
        var attempts = 0
        let host = MacSharingSession(preferences: prefs, inspectConsole: { awake },
            checkPermissions: { MacSharingPermissions(screen: true, input: true) }) { setup in
            attempts += 1
            guard setup.automatic, setup.allowDisplay, !setup.allowInput, !setup.deviceFiles,
                  !setup.fileWrite, setup.clipboard == nil else { throw Failure("Startup widened access") }
            if attempts == 1 { throw Devices.Failure.keychain }
            listener.setup = setup
            return listener
        }
        defer { host.stop() }
        host.launch(in: tray)
        host.consoleChanged(.initial, snapshot: awake)
        host.windowClosed()
        guard attempts == 1, !host.listening, host.desktopReception == .waitingForIdentity else {
            throw Failure("Unexpected initial listener")
        }
        // Login items need not receive a foreground notification. Do not call
        // checkAfterActivation or simulate opening any window here.
        let deadline = Date().addingTimeInterval(1.5)
        while !host.listening && Date() < deadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.02))
        }
        guard host.listening, attempts == 2, listener.starts == 1, listener.decisions == 0,
              host.desktopReception == .scope else {
            throw Failure("Login item did not recover from a temporarily unavailable keychain without activation")
        }
    }

    @available(macOS 14, *)
    private static func checkDesktopReceptionStatus() throws {
        let name = "HandyReadinessCheck-" + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: name) else { throw Failure("Readiness preferences") }
        defer { prefs.removePersistentDomain(forName: name) }
        let listener = TestListener(), tray = MacMenuBar()
        listener.reportListeningImmediately = false
        listener.protects = true
        var powered = true
        let power = MacHostPower(pluggedIn: { powered }, observeChanges: false, begin: { {} })
        var permission = MacSharingPermissions(screen: true, input: true)
        func makeHost() -> MacSharingSession {
            MacSharingSession(preferences: prefs, power: power, checkPermissions: { permission }) { setup in
                listener.setup = setup
                return listener
            }
        }
        func pair(input: Bool) throws {
            let key = String(repeating: "b", count: 64), host = listener.certificateFingerprint
            let json = """
            {"version":1,"host":"\(host)","peers":[{"id":"\(key)","name":"Test","display":true,"input":\(input)}]}
            """
            listener.pairings = try MacPairings(host: host, data: Data(json.utf8)) { _, _ in
                throw Failure("Status inspection changed a pairing")
            }
        }
        let host = makeHost()
        defer { host.stop() }
        try pair(input: false)
        host.launch(in: tray)
        guard host.desktopReception == .starting, !host.preventingIdleSleep else {
            throw Failure("Starting listener reported as established")
        }
        listener.setup?.event(.listening(OfficeWire.port))
        guard host.desktopReception == .noController, host.preventingIdleSleep else {
            throw Failure("Read-only pairing qualified as desktop control")
        }
        host.stop()
        try pair(input: true)
        host.start(synthetic: false, automatic: true)
        listener.setup?.event(.listening(OfficeWire.port))
        guard host.desktopReception == .listening, host.lastLoginResult == nil,
              host.startupStatus(.notRegistered) == .manual, host.startupStatus(.requiresApproval) == .pending,
              host.startupStatus(.notFound) == .unavailable, host.startupStatus(.enabled) == .automatic else {
            throw Failure("Startup, paired reception and actual lock evidence were conflated")
        }
        if let folder = try sampleDirectory() {
            // Only the in-memory host above and the fixture login item enter these images.
            NSApplication.shared.setActivationPolicy(.prohibited)
            let original = host.loginAccess
            defer { host.loginAccess = original }
            for width in [320, 520] {
                host.loginAccess = width == 320 ? .control : .wake
                let view = MacReceptionSummary(sharing: host)
                    .frame(width: CGFloat(width)).padding()
                    .background(Color(nsColor: .windowBackgroundColor))
                    .environment(\.colorScheme, width == 320 ? .light : .dark)
                let renderer = ImageRenderer(content: view)
                renderer.scale = 2
                guard let image = renderer.cgImage,
                      let png = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]) else {
                    throw Failure("Could not render desktop reception summary")
                }
                try png.write(to: folder.appendingPathComponent("mac-reception-\(width).png"),
                              options: .withoutOverwriting)
            }
        }
        host.automaticReception = false
        guard host.startupStatus(.enabled) == .manualReception, host.desktopReception == .listening else {
            throw Failure("Changing next startup changed current readiness")
        }
        host.automaticReception = true
        host.powerPolicy = .pluggedIn
        powered = false
        power.refresh()
        guard !host.preventingIdleSleep else { throw Failure("Stale idle protection on battery") }
        powered = true
        power.refresh()
        listener.setup?.event(.sharing)
        guard host.desktopReception == .busy, host.preventingIdleSleep else {
            throw Failure("Busy desktop reported as free")
        }
        listener.setup?.event(.disconnected)
        permission.input = false
        host.checkAfterActivation()
        guard host.desktopReception == .input, !host.preventingIdleSleep else {
            throw Failure("Revoked accessibility left a ready desktop")
        }
        permission = MacSharingPermissions(screen: false, input: true)
        host.checkAfterActivation()
        guard host.desktopReception == .screen else { throw Failure("Missing recording permission") }
        permission = MacSharingPermissions(screen: true, input: true)
        host.checkAfterActivation()
        listener.setup?.event(.listening(OfficeWire.port))
        host.suspend(.locked)
        guard host.desktopReception == .protected else { throw Failure("Lock mistook hidden pairings for removal") }
        host.stop()
        prefs.set(true, forKey: "Handy.receiver.capturePaused.v1")
        let paused = makeHost()
        defer { paused.stop() }
        paused.launch(in: tray)
        listener.setup?.event(.listening(OfficeWire.port))
        guard paused.desktopReception == .capturePaused, listener.decisions == 0 else {
            throw Failure("Capture pause was ignored or a real approval was requested")
        }
        paused.stop()
        guard !paused.preventingIdleSleep else { throw Failure("Stopped listener retained idle protection") }
        print("Desktop reception, login item, durable grant, power and lock boundaries passed")
    }

    /// NWListener reports readiness asynchronously. At startup or after a
    /// wake, the console signal can come first and the keychain can lag.
    @available(macOS 14, *)
    private static func checkWakeStartup() throws {
        let name = "HandyWakeCheck-" + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: name) else { throw Failure("Wake preferences") }
        defer { prefs.removePersistentDomain(forName: name) }
        let awake = MacConsoleState.Snapshot(active: true, displayAsleep: false, lockReported: false)
        let off = MacConsoleState.Snapshot(active: true, displayAsleep: true, lockReported: false)
        let locked = MacConsoleState.Snapshot(active: true, displayAsleep: true, lockReported: true)
        var console = awake
        let tray = MacMenuBar(), listener = TestListener()
        listener.protects = true
        listener.reportListeningImmediately = false
        var reads = 0, denials = 0
        var changed = false, permission = true
        let host = MacSharingSession(preferences: prefs, inspectConsole: { console }, reloadPairings: {
            try MacPairings(host: $0, data: nil) { _, _ in throw Failure("Unexpected write") }
        }, checkPermissions: { MacSharingPermissions(screen: permission, input: true) }) { setup in
            reads += 1
            guard setup.automatic else { throw Failure("Interactive wake") }
            if changed { throw Devices.Failure.changed }
            if denials > 0 { denials -= 1; throw Devices.Failure.keychain }
            listener.setup = setup
            return listener
        }
        defer { host.stop() }
        var issues = [String]()
        for state in [off, locked] {
            console = state
            if host.appOwned { host.resume(.sleep) } else { host.launch(in: tray) }
            host.consoleChanged(.initial, snapshot: state)
            guard !host.listening, let setup = listener.setup else { throw Failure("No delayed listener") }
            setup.event(.listening(OfficeWire.port))
            setup.event(.authorized)
            setup.event(.sharing)
            console = awake
            host.consoleChanged(state.lockReported ? .unlocked : .displayOn, snapshot: awake)
            guard host.listening, !host.protected, tray.state == .sharing else { throw Failure("No desktop on wake") }
            if host.lastTransition?.outcome != .joined || host.lastTransition?.locked != state.lockReported {
                issues.append(state.lockReported ? "Lock before listen miscounted" : "Display off before listen miscounted")
            }
            host.suspend(.sleep)
        }
        listener.reportListeningImmediately = true
        let before = reads
        denials = 1
        host.resume(.sleep)
        guard !host.listening else { throw Failure("Denied keychain read ignored") }
        let deadline = Date().addingTimeInterval(1.5)
        while !host.listening && Date() < deadline { RunLoop.main.run(until: Date().addingTimeInterval(0.02)) }
        if !host.listening || reads != before + 2 { issues.append("No quiet retry after wake") }
        guard issues.isEmpty else { throw Failure(issues.joined(separator: ", ")) }

        func settle() { RunLoop.main.run(until: Date().addingTimeInterval(0.4)) }
        func blockWake() -> Int {
            host.suspend(.sleep)
            denials = 1
            host.resume(.sleep)
            return reads
        }
        let waiting = blockWake()
        console = locked
        settle()
        guard reads == waiting, !host.listening else { throw Failure("Retried through lock") }
        console = awake
        host.consoleChanged(.unlocked, snapshot: awake)
        guard host.listening, reads == waiting + 1 else { throw Failure("Unlock did not reopen receiver") }

        let restricted = blockWake()
        permission = false
        settle()
        guard reads == restricted, host.blockedBy == .screen, !host.listening else { throw Failure("Retried without permission") }
        permission = true
        host.checkAfterActivation()
        guard host.listening else { throw Failure("Permission recovery failed") }
        let disabled = blockWake()
        host.automaticReception = false
        host.automaticReception = true
        settle()
        guard reads == disabled, !host.listening else { throw Failure("Re-enabling resurrected a retry") }
        host.start(synthetic: false, automatic: true)
        let stopped = blockWake()
        host.stop()
        settle()
        guard reads == stopped, !host.listening else { throw Failure("Stop did not cancel wake") }

        host.start(synthetic: false, automatic: true)
        host.suspend(.sleep)
        changed = true
        let mismatch = reads
        host.resume(.sleep)
        settle()
        guard reads == mismatch + 1, !host.listening else { throw Failure("Retried an identity mismatch") }
        changed = false
        host.start(synthetic: false, automatic: true)
        host.suspend(.sleep)
        let limited = reads
        denials = 8
        host.resume(.sleep)
        let limit = Date().addingTimeInterval(5)
        while reads < limited + 4 && Date() < limit { RunLoop.main.run(until: Date().addingTimeInterval(0.04)) }
        settle()
        guard reads == limited + 4, !host.listening, host.note.contains("钥匙串授权"),
              host.desktopReception == .identityRequired else {
            throw Failure("Wake retry budget exhausted incorrectly")
        }
        print("Delayed listener, bounded wake recovery, relock, permission, stop and identity checks passed")
    }

    @available(macOS 14, *)
    private static func checkDelayedConsoleRecovery() throws {
        let suite = "HandyDelayedUnlock-" + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: suite) else { throw Failure("Console preferences") }
        defer { prefs.removePersistentDomain(forName: suite) }
        let listener = TestListener()
        listener.protects = true
        listener.primaryIsPairedViewer = true
        let on = MacConsoleState.Snapshot(active: true, displayAsleep: false, lockReported: false)
        let locked = MacConsoleState.Snapshot(active: true, displayAsleep: false, lockReported: true)
        var state = on, validations = 0, samples = 0
        let host = MacSharingSession(preferences: prefs, inspectConsole: {
            samples += 1
            return state
        }, reloadPairings: { fingerprint in
            validations += 1
            return try MacPairings(host: fingerprint, data: nil) { _, _ in throw Failure("Unexpected write") }
        }, checkPermissions: { MacSharingPermissions(screen: true, input: true) }) { setup in
            listener.setup = setup
            return listener
        }
        let tray = MacMenuBar()
        host.launch(in: tray)
        defer { host.stop() }
        listener.setup?.event(.authorized)
        listener.setup?.event(.sharing)
        func waitForDesktop() -> Bool {
            let deadline = Date().addingTimeInterval(4)
            while host.protected && Date() < deadline {
                RunLoop.main.run(until: Date().addingTimeInterval(0.02))
            }
            return !host.protected && listener.screen == nil && listener.starts == 1 && listener.stops == 0
        }
        state = locked
        host.consoleChanged(.locked, snapshot: state)
        host.consoleChanged(.unlocked, snapshot: state)
        RunLoop.main.run(until: Date().addingTimeInterval(3.45))
        guard host.protected, validations == 0, listener.screen != nil else {
            throw Failure("Elapsed time overrode an explicit lock")
        }
        state = on // WindowServer settles after the initial retries, Handy stays in the menu bar.
        guard waitForDesktop(), validations == 1, host.lastTransition?.outcome == .retained else {
            throw Failure("Late local unlock stranded a paired desktop on the waiting screen")
        }
        state = .init(active: false, displayAsleep: false, lockReported: false)
        host.consoleChanged(.check, snapshot: state)
        guard host.protected else { throw Failure("Missing console was trusted") }
        state = on
        guard waitForDesktop(), validations == 2 else { throw Failure("Temporary console absence persisted") }
        let settled = samples
        RunLoop.main.run(until: Date().addingTimeInterval(0.4))
        guard samples == settled else { throw Failure("Polling a healthy desktop") }
        state = locked
        host.consoleChanged(.locked, snapshot: state)
        listener.setup?.onDisplayPause(true)
        let paused = samples
        RunLoop.main.run(until: Date().addingTimeInterval(0.42))
        guard samples == paused, host.protected else { throw Failure("Polling a background tab") }
        listener.setup?.onDisplayPause(false)
        guard samples > paused else { throw Failure("Resuming missed the current console") }
        listener.setup?.event(.disconnected)
        let stopped = samples
        RunLoop.main.run(until: Date().addingTimeInterval(0.42))
        guard samples == stopped, host.protected else { throw Failure("Polling a departed viewer") }
        print("Late unlock and temporary console recovery passed without activating Handy")
    }

    @available(macOS 14, *)
    private static func checkPairedDesktopPower() throws {
        let suite = "HandyDesktopPower-" + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: suite) else { throw Failure("Power preferences") }
        defer { prefs.removePersistentDomain(forName: suite) }
        let listener = TestListener()
        listener.protects = true
        var external = true, started = 0, ended = 0, wakes = 0
        let power = MacHostPower(pluggedIn: { external }, observeChanges: false,
                                 onDisplayRequest: { wakes += 1 }, beginDesktop: {
            started += 1
            return { ended += 1 }
        }, begin: { {} })
        let awake = MacConsoleState.Snapshot(active: true, displayAsleep: false, lockReported: false)
        let locked = MacConsoleState.Snapshot(active: true, displayAsleep: true, lockReported: true)
        let host = MacSharingSession(preferences: prefs, power: power, reloadPairings: { fingerprint in
            try MacPairings(host: fingerprint, data: nil) { _, _ in throw Failure("Unexpected write") }
        }, checkPermissions: { MacSharingPermissions(screen: true, input: true) }) { setup in
            listener.setup = setup
            return listener
        }
        let tray = MacMenuBar()
        host.launch(in: tray)
        defer { host.stop() }
        host.consoleChanged(.initial, snapshot: awake)
        guard host.keepDesktopAwake, let setup = listener.setup else { throw Failure("Power defaults") }
        setup.event(.authorized)
        setup.event(.fileSessions(1))
        setup.event(.controlling(width: 640, height: 480))
        setup.event(.disconnected)
        setup.event(.sharing)
        setup.event(.disconnected)
        listener.primaryIsPairedViewer = true
        listener.primaryAllowsInput = false
        setup.event(.sharing)
        setup.event(.disconnected)
        guard started == 0, ended == 0, wakes == 0 else { throw Failure("Non-control session held display") }
        listener.primaryAllowsInput = true
        setup.event(.sharing)
        setup.onDisplayPause(true)
        setup.event(.fileSessions(0))
        setup.event(.fileSessions(1))
        guard started == 1, ended == 0, wakes == 0 else { throw Failure("Background lost desktop assertion") }
        host.powerPolicy = .pluggedIn
        external = false
        power.refresh()
        guard started == 1, ended == 1 else { throw Failure("AC-only desktop on battery") }
        external = true
        power.refresh()
        setup.onDisplayPause(false)
        host.keepDesktopAwake = false
        guard started == 2, ended == 2, prefs.object(forKey: "Handy.receiver.keepDesktopAwake.v1") as? Bool == false
        else { throw Failure("Opt-out did not release desktop") }
        host.keepDesktopAwake = true
        host.consoleChanged(.locked, snapshot: locked)
        guard host.protected, started == 3, ended == 3, wakes == 0 else { throw Failure("Lock held or woke display") }
        setup.onDisplayPause(true)
        setup.onDisplayWake()
        guard wakes == 0 else { throw Failure("Background woke protected display") }
        setup.onDisplayPause(false)
        setup.onDisplayWake()
        guard wakes == 1, host.protected, started == 3, ended == 3 else { throw Failure("Wake granted input or repeated") }
        host.consoleChanged(.unlocked, snapshot: awake)
        guard !host.protected, started == 4, ended == 3 else { throw Failure("No assertion after revalidation") }
        setup.onDisplayPause(true)
        setup.event(.disconnected)
        setup.onDisplayWake()
        guard started == ended, wakes == 1 else { throw Failure("File connection kept display after desktop left") }
        setup.event(.authorized)
        setup.event(.sharing)
        host.stop()
        setup.onDisplayWake()
        guard started == 5, ended == started, wakes == 1 else { throw Failure("Stop leaked desktop power") }
        print("Paired desktop power, background, opt-out, AC, wake-only and release passed")
    }

    @available(macOS 14, *)
    private static func checkLoginEvents() throws {
        guard let mapping = MacCaptureGeometry(displayID: 1, bounds: CGRect(x: 0, y: 0, width: 1600, height: 900),
                                                pixelWidth: 3200, pixelHeight: 1800, limit: .hd)
        else { throw Failure("Test login geometry") }
        var events = MacLoginEvents()
        var sent: [CGEvent] = []
        func test(_ input: PCInput) { events.apply(input, geometry: mapping) { sent.append($0) } }
        test(.click(640, 360, 1, true))
        test(.click(640, 360, 1, false))
        test(.click(-1, 0, 1, true))
        test(.button(1, false))
        test(.click(0, 0, 3, true))
        test(.key(9, true))
        test(.key(9, false))
        test(.key(91, true))
        test(.key(91, false))
        test(.text("two\nlines"))
        test(.text("示"))
        guard sent.map(\.type) == [.leftMouseDown, .leftMouseUp, .keyDown, .keyUp, .keyDown, .keyUp],
              sent[0].location == CGPoint(x: 800, y: 450),
              sent[2].getIntegerValueField(.keyboardEventKeycode) == 48 else {
            throw Failure("Login-only pointer and keyboard routing")
        }
        print("Isolated login events, coordinate mapping, shortcut and multiline rejection passed")
    }

    @available(macOS 14, *)
    private static func checkAppReceiver() throws {
        try checkLoginItemStartup()
        try checkDesktopReceptionStatus()
        try checkLoginEvents()
        // Exercise the privacy filter without asking any application for AX data.
        let field = CGRect(x: -20, y: 5, width: 240, height: 120)
        let bar = CGRect(x: 0, y: 19, width: 0, height: 13)
        precondition(MacCaretReader.allows(role: "AXTextArea", subrole: nil, secure: false))
        precondition(MacCaretReader.allows(role: "AXTextField", subrole: "AXSearchField", secure: false))
        precondition(!MacCaretReader.allows(role: "AXTextField", subrole: "AXSecureTextField", secure: false))
        precondition(!MacCaretReader.allows(role: "AXTextField", subrole: nil, secure: true))
        precondition(!MacCaretReader.allows(role: "AXStaticText", subrole: nil, secure: false))
        precondition(!MacCaretReader.allows(role: "AXTextField", subrole: "unknown", secure: false))
        precondition(MacCaretReader.visible(bar, in: field, selection: CFRange(location: 0, length: 0)))
        precondition(!MacCaretReader.visible(bar, in: field, selection: CFRange(location: 0, length: 1)))
        precondition(!MacCaretReader.visible(bar, in: field, selection: CFRange(location: -1, length: 0)))
        precondition(!MacCaretReader.visible(bar.offsetBy(dx: 0, dy: -20), in: field,
                                             selection: CFRange(location: 1, length: 0)))
        print("Caret field, secure input, range and clipping filters passed")
        try checkPairedDesktopPower()
        try checkDelayedConsoleRecovery()
        try checkProtectedReception()
        try checkWakeStartup()
        let suite = "HandyAppReceiverCheck-" + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: suite) else { throw Failure("Receiver preferences") }
        defer { prefs.removePersistentDomain(forName: suite) }
        var permission = MacSharingPermissions(screen: true, input: true)
        let listener = TestListener()
        let make: () -> MacSharingSession = {
            MacSharingSession(preferences: prefs, checkPermissions: { permission }) { setup in
                listener.setup = setup
                return listener
            }
        }
        let legacy = "Handy.receiver.scope.v1"
        // Probe a pre-file, full desktop preference without sharing the fresh
        // setup's persisted domain or creating an actual host.
        let old = TestListener()
        prefs.set(["display": true, "input": true], forKey: legacy)
        let previous = MacSharingSession(preferences: prefs, checkPermissions: { permission }) { setup in
            old.setup = setup
            return old
        }
        let previousTray = MacMenuBar()
        previous.launch(in: previousTray)
        guard let setup = old.setup, setup.deviceFiles, setup.fileWrite, setup.clipboard != nil,
              old.decisions == 0 else { throw Failure("Old desktop settings lost approved device defaults") }
        previous.stop()
        prefs.removeObject(forKey: legacy)
        let tray = MacMenuBar()
        var host = make()
        host.launch(in: tray)
        host.launch(in: tray)
        guard host.microphone == nil, !host.receivingMicrophone, !host.checkingMicrophone,
              host.microphoneHint == nil, !PCConnection.isSharingMicrophone else {
            throw Failure("A new receiver must not register, probe or use any microphone")
        }
        guard host.automaticReception, host.appOwned, tray.state == .waiting, listener.starts == 1,
              let first = listener.setup, first.automatic, first.allowDisplay, first.allowInput,
              first.sharedFolder == nil, first.deviceFiles, first.fileWrite, first.clipboard != nil,
              listener.decisions == 0, host.temporaryChoices == [.view, .control, .keyboard, .files] else {
            throw Failure("Fresh regular setup should offer full access and await host approval")
        }
        listener.pairings = try MacPairings(host: listener.certificateFingerprint, data: nil) { _, _ in
            throw Failure("Review must not persist test data")
        }
        for name in [PCProof.appleGuestName, "Handy Windows Guest", "Handy Android Guest"] {
            let ticket = UUID()
            first.event(.review(ticket, name, "TEST CODE"))
            guard !host.canRegisterMicrophone else {
                throw Failure("A pairing review must block device registration")
            }
            host.enableMicrophone(true)
            guard !host.checkingMicrophone, host.microphone == nil else {
                throw Failure("A pending review must not enable a remote input")
            }
            host.approvePrimary(ticket)
            guard !host.canRemember, listener.decisions == 0, host.temporaryChoices.contains(.view) else {
                throw Failure("Visitor was offered a permanent grant")
            }
            first.event(.disconnected)
        }
        let restricted = UUID()
        first.event(.review(restricted, "Handy Windows - Desktop", "TEST CODE"))
        guard host.canRemember, !host.excludesFiles, listener.decisions == 0 else {
            throw Failure("Missing default full approval choice")
        }
        host.setExcludesFiles(true, for: restricted)
        host.allowTemporarily(restricted, access: .files)
        guard !host.temporaryChoices.contains(.files), host.excludesFiles, listener.decisions == 0 else {
            throw Failure("File-only menu bypassed the temporary limit")
        }
        host.approvePrimary(restricted)
        guard listener.decisions == 1, listener.temporaryAccess == .control else {
            throw Failure("No-files request saved a device or dropped desktop control")
        }
        first.event(.authorized)
        first.event(.disconnected)
        listener.temporaryAccess = nil
        let regular = UUID()
        first.event(.review(regular, "Handy Apple", "TEST CODE"))
        host.setExcludesFiles(true, for: restricted)
        host.approvePrimary(restricted)
        guard !host.excludesFiles, host.temporaryChoices.contains(.files),
              listener.decisions == 1 else { throw Failure("Previous approval leaked into a new request") }
        host.approvePrimary(regular)
        guard listener.decisions == 2, listener.temporaryAccess == nil else {
            throw Failure("Default approval was not persistent")
        }
        first.event(.disconnected)
        listener.pairings = nil
        listener.primaryAllowsInput = false
        first.event(.authorized)
        first.event(.sharing)
        guard !host.canReceiveInput, host.note == "正在共享主屏幕" else {
            throw Failure("A remembered viewer was shown as a controller")
        }
        first.event(.disconnected)
        listener.primaryAllowsInput = true
        host.windowClosed()
        guard listener.stops == 0, host.listening else { throw Failure("Window close stopped the app receiver") }
        host.suspend(.sleep)
        host.suspend(.locked)
        host.resume(.sleep)
        guard !host.listening, listener.stops == 1 else { throw Failure("Sleeping Mac started behind lock") }
        host.resume(.locked)
        guard host.listening, listener.starts == 2 else { throw Failure("Did not resume paired reception") }
        host.stop()
        host.suspend(.sleep)
        host.resume(.sleep)
        host.launch(in: tray)
        guard !host.listening, listener.starts == 2 else { throw Failure("Manual pause lost on refocus") }
        host.suspend(.locked)
        host.resume(.locked)
        guard listener.locks == 0, !host.listening else { throw Failure("Manual stop reopened TCP") }
        host.start(synthetic: false)
        let beforeLock = listener.stops
        host.suspend(.locked)
        host.suspend(.locked)
        guard listener.stops == beforeLock, listener.locks == 1, !host.listening,
              host.receiver == nil, host.review == nil else {
            throw Failure("Screen lock closed TCP or left desktop access active")
        }
        host.resume(.locked)
        guard host.listening, listener.stops == beforeLock + 1 else {
            throw Failure("Unlock did not replace the status listener with a fresh receiver")
        }
        host.suspend(.locked)
        host.suspend(.switched)
        host.resume(.switched)
        guard !host.listening, listener.stops == beforeLock + 2 else {
            throw Failure("User switch left the locked listener open")
        }
        host.resume(.locked)
        guard host.listening else { throw Failure("Did not resume after both pauses ended") }
        host.stop()
        host.display = true
        host.control = false
        host.deviceFiles = false
        host.folder = FileManager.default.temporaryDirectory
        host.fileWrite = true
        host.start(synthetic: false)
        host.stop()
        host = make()
        host.launch(in: tray)
        guard let resumed = listener.setup, resumed.automatic, resumed.allowDisplay, !resumed.allowInput,
              resumed.sharedFolder == nil, !resumed.deviceFiles, !resumed.fileWrite, resumed.clipboard == nil else {
            throw Failure("Automatic launch expanded access or retained file permissions")
        }
        host.automaticReception = false
        host.stop()
        host = make()
        host.launch(in: tray)
        guard !host.listening, !host.automaticReception, !host.control, !host.deviceFiles, !host.fileWrite else {
            throw Failure("Disabled launch changed the chosen scope")
        }
        host.allowAll()
        guard host.control, host.display, host.clipboard, host.deviceFiles, host.fileWrite, !host.listening else {
            throw Failure("Full preset changed the listener or omitted a permission")
        }
        host.automaticReception = true
        permission.screen = false
        host = make()
        host.launch(in: tray)
        guard !host.listening, host.blockedBy == .screen else { throw Failure("Missing permission ignored") }
        permission.screen = true
        host.checkAfterActivation()
        guard host.listening, host.control == false else { throw Failure("Grant did not unblock automatic reception") }
        host.stop()
        host.start(synthetic: true)
        host.windowClosed()
        guard !host.listening else { throw Failure("Synthetic session silently persisted") }
        print("App-owned reception, login keychain recovery, manual pause, wake, scope and permission recovery passed")
    }

    @available(macOS 14, *)
    private static func checkPermissionRefresh() throws {
        // No system prompts or real listener. Model the return from Settings,
        // a subsequent permission change, and an explicit retry in this window.
        let listener = TestListener()
        listener.reportListeningImmediately = false
        var current = MacSharingPermissions(screen: false, input: false)
        let host = MacSharingSession(checkPermissions: { current }) { setup in
            listener.setup = setup
            return listener
        }
        host.control = true
        host.start(synthetic: false, showCode: true)
        guard host.control, host.blockedBy == .screen, listener.starts == 0, !host.showInvitation else {
            throw Failure("A missing screen permission must explain the block without ignoring input intent")
        }
        current.screen = true
        host.refreshPermissions()
        guard host.control, host.blockedBy == .input, listener.starts == 0 else {
            throw Failure("The form did not refresh after granting only screen access")
        }
        host.start(synthetic: false)
        guard listener.starts == 0, host.blockedBy == .input else {
            throw Failure("Do not silently turn a control request into a view-only share")
        }
        current.input = true
        host.start(synthetic: false, showCode: true)
        guard host.blockedBy == nil, listener.starts == 1, let first = listener.setup,
              first.allowDisplay, first.allowInput, first.cadence == .smooth, host.captureLimit == .fullHD,
              first.clipboard == nil, !host.showInvitation else {
            throw Failure("Start must recheck both permissions and wait for listening")
        }
        first.event(.listening(OfficeWire.port))
        guard host.showInvitation, listener.decisions == 0 else { throw Failure("Missing requested QR") }
        first.event(.review(UUID(), "Synthetic", "TEST CODE"))
        guard !host.showInvitation, !host.canShowInvitation, listener.decisions == 0 else {
            throw Failure("An invitation must yield to the owner's safety review")
        }
        first.event(.disconnected)
        guard !host.showInvitation, host.canShowInvitation else { throw Failure("QR reopened without a click") }
        host.stop()
        current.input = false
        host.cadence = .standard
        host.start(synthetic: false)
        guard listener.starts == 2, let next = listener.setup, next.allowDisplay, !next.allowInput,
              next.cadence == .standard else {
            throw Failure("View-only sharing should need screen access alone")
        }
        next.event(.listening(OfficeWire.port))
        guard !host.showInvitation, host.canShowInvitation else { throw Failure("Unexpected QR on ordinary start") }
        next.event(.failed)
        guard !host.showInvitation, !host.canShowInvitation, listener.stops == 2 else {
            throw Failure("Invitation survived receiver failure")
        }
        host.display = false
        host.start(synthetic: false)
        guard listener.starts == 2, host.blockedBy == .nothing else { throw Failure("Started with no scope") }
        host.control = true
        current = MacSharingPermissions(screen: false, input: true)
        host.start(synthetic: false)
        guard listener.starts == 3, let last = listener.setup, !last.allowDisplay, last.allowInput else {
            throw Failure("Input-only sharing should need accessibility alone")
        }
        host.stop()
        host.display = true
        current.screen = true
        host.refreshPermissions()
        current.screen = false
        host.start(synthetic: false)
        guard listener.starts == 3, host.blockedBy == .screen, listener.decisions == 0 else {
            throw Failure("Start accepted a stale positive permission")
        }
        print("Manual retry, independent permissions, QR readiness, review and revocation passed")
    }

    @available(macOS 14, *)
    private static func checkLocalFileScope() throws {
        // No real listener, volume enumeration, file handles, security prompts or decisions.
        let listener = TestListener()
        let host = MacSharingSession { setup in
            listener.setup = setup
            return listener
        }
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        host.display = false
        host.folder = folder
        host.deviceFiles = true
        host.fileWrite = true
        host.start(synthetic: false)
        guard listener.starts == 1, let first = listener.setup, first.sharedFolder == folder,
              first.deviceFiles, first.fileWrite, !first.allowInput, !first.allowDisplay, first.clipboard == nil
        else { throw Failure("Mac file-only scope did not match local setup") }
        first.event(.disconnected)
        guard host.folder == folder, host.deviceFiles, host.fileWrite, listener.stops == 0
        else { throw Failure("A reconnect changed the same active share") }
        host.stop()
        guard host.folder == nil, !host.deviceFiles, !host.fileWrite, listener.stops == 1
        else { throw Failure("File access survived stop") }
        host.start(synthetic: false)
        guard listener.starts == 1 else { throw Failure("Restart without explicit access") }
        host.folder = folder
        host.start(synthetic: false)
        guard listener.starts == 2, let second = listener.setup, second.sharedFolder == folder,
              !second.deviceFiles, !second.fileWrite, listener.decisions == 0
        else { throw Failure("The next share inherited volumes or write access") }
        second.event(.failed)
        guard host.folder == nil, !host.fileWrite, !host.deviceFiles, listener.stops == 2
        else { throw Failure("File scope survived a failed listener") }
        print("Local Mac file scope survives reconnect only and resets on stop or failure")
    }

    /// Exercise the shared SwiftUI layout at phone, split-view and tablet dimensions.
    /// Uses AppKit text and button metrics, so this supplements the UIKit suite.
    private static func checkMobileControls() throws {
        for (w, h, mode) in [(320, 480, PCMode.desktop), (390, 763, .control), (568, 276, .desktop),
                             (744, 320, .control), (507, 730, .desktop), (834, 1194, .desktop),
                             (1194, 834, .view), (375, 224, .text)] {
            let size = CGSize(width: w, height: h)
            let window = NSWindow(contentRect: CGRect(origin: .zero, size: size), styleMask: .borderless,
                                  backing: .buffered, defer: false)
            defer { window.contentView = nil }
            let remote = Remote()
            remote.address = "mobile.invalid"
            remote.mode = mode
            remote.features = try PCFeatures(platform: "windows", capabilities: ["input", "files-v1"])
            if mode.displays {
                let image = try SyntheticDesktop(compact: true).capture().image
                remote.frame = PCFrame(sequence: 1, image: image, x: 0, y: 0, visible: false)
            }
            var metrics = PCMetrics()
            if mode.displays { metrics.requestedRate = .kbps2048 }
            remote.metrics = metrics
            remote.ready = true
            var frames = [String: CGRect]()
            let overlay = Desktop(remote: remote, checkMobileLayout: true)
                .onPreferenceChange(MobileWidgetFrames.self) { frames = $0 }
            let view = NSHostingView(rootView: overlay)
            window.contentView = view
            window.setContentSize(size)
            view.layoutSubtreeIfNeeded()
            RunLoop.main.run(until: Date().addingTimeInterval(0.09))
            view.layoutSubtreeIfNeeded()
            let bounds = CGRect(origin: .zero, size: size).insetBy(dx: -1, dy: -1)
            guard !window.isVisible, view.bounds.size == size,
                  let bar = frames["toolbar"], bar.height >= 44, bar.width > 0, bounds.contains(bar),
                  let panel = frames["panel"], bounds.contains(panel), panel.contains(bar),
                  (frames["sender"] != nil) == (mode != .view),
                  (frames["pad"] != nil) == (mode == .desktop || mode == .control) else {
                throw Failure("Mobile toolbar or mode at \(w)x\(h) \(frames)")
            }
            if let pad = frames["pad"] {
                guard bounds.contains(pad), !panel.intersects(pad) else {
                    throw Failure("Mobile pad overlap at \(w)x\(h)")
                }
            }
            if let sender = frames["sender"] {
                guard bounds.contains(sender), !bar.intersects(sender), sender.height >= 18 else {
                    throw Failure("Mobile text entry at \(w)x\(h) \(frames)")
                }
            }
            print("SwiftUI layout \(w) × \(h) \(mode.rawValue) passed")
        }
    }

    private static func checkPaintedPointer() throws {
        for (w, h, scale) in [(320, 216, 1), (250, 320, 1), (600, 320, 2), (320, 216, 4)] {
            let zoom = DesktopZoom(scale: CGFloat(scale))
            let size = CGSize(width: w, height: h)
            let rect = CGRect(origin: .zero, size: size)
            guard let viewport = DesktopViewport(desktopWidth: 800, desktopHeight: 480, in: rect, zoom: zoom),
                  let tip = viewport.position(x: 378, y: 211) else { throw Failure("Pointer viewport") }
            let screen = OfficeDisplaySurface(width: 800, height: 480, cursor: (378, 211), zoom: zoom) {
                Color(white: 0.45)
            }.frame(width: size.width, height: size.height)
            let render = ImageRenderer(content: screen)
            render.scale = 1
            guard let image = render.cgImage, image.width == w, image.height == h,
                  let pixels = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                                         space: CGColorSpaceCreateDeviceRGB(),
                                         bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue |
                                            CGBitmapInfo.byteOrder32Big.rawValue),
                  let data = pixels.data?.assumingMemoryBound(to: UInt8.self) else {
                throw Failure("Missing rendered pointer")
            }
            pixels.draw(image, in: rect)
            let x = Int(tip.x), y = Int(tip.y)
            func red(_ dx: Int, _ dy: Int) -> UInt8 { data[((y + dy) * w + x + dx) * 4] }
            guard x > 4, y > 4, x + 21 < w, y + 24 < h,
                  red(4, 8) > 235, red(6, 12) > 235,
                  (-3...0).contains(where: { red($0, 6) < 70 }),
                  red(-4, -4) < 180, red(20, 23) < 180 else {
                throw Failure("Shifted pointer or missing outline at \(w) × \(h) @ \(scale)")
            }
        }
        print("Pointer fill, outline and hot spot rendered at four zoomed or letterboxed viewports")
    }

    private static func checkClipboardItem() throws {
        let text = String(repeating: "\n  甲　🙂  \r\n\r\n\t双  空格 e\u{301}  \n\n\n", count: 320)
        let plain = try DeviceClipboard.item(PCClipboardValue(text: text))
        guard let output = plain.string(forType: .string), output.utf8.elementsEqual(text.utf8) else {
            throw Failure("Standalone Mac pasteboard item changed whitespace or normalized text")
        }
        // A private, randomly named board lets AppKit consume the actual
        // string flavor. Never read or replace the user's general board.
        let board = NSPasteboard.withUniqueName()
        defer { board.releaseGlobally() }
        let editor = NSTextView(frame: NSRect(x: 0, y: 0, width: 360, height: 120))
        editor.isRichText = false
        guard board.writeObjects([plain]), editor.readSelection(from: board, type: .string),
              editor.string.utf8.elementsEqual(text.utf8) else {
            throw Failure("Private AppKit multiline paste changed the text")
        }
        print("AppKit plain-text paste preserved all UTF-8 bytes on an isolated board")
        let source = DeviceClipboard.syncSource(board: board)
        let initial = source.revision()
        guard source.read()?.utf8.elementsEqual(text.utf8) == true else { throw Failure("Initial isolated read") }
        let fresh = try source.write(PCClipboardValue(text: "received"), initial)
        guard fresh != initial, board.string(forType: .string) == "received", source.read() == nil else {
            throw Failure("Imported text can echo to another connection")
        }
        board.clearContents()
        guard board.setString("copied by menu", forType: .string), source.read() == "copied by menu" else {
            throw Failure("AppKit menu copy after remote import")
        }
        do {
            _ = try source.write(PCClipboardValue(text: "late"), fresh)
            throw Failure("A newer local change was overwritten")
        } catch PCClipboardError.denied {}
        guard board.string(forType: .string) == "copied by menu" else { throw Failure("Lost local text") }
        for marker in ["org.nspasteboard.ConcealedType", "org.nspasteboard.TransientType",
                       "org.nspasteboard.AutoGeneratedType", "public.png", "public.file-url",
                       "com.agilebits.onepassword"] {
            let item = try DeviceClipboard.item(PCClipboardValue(text: "skip"))
            board.clearContents()
            guard item.setData(Data([0]), forType: .init(marker)), board.writeObjects([item]),
                  source.read() == nil else { throw Failure("Unexpected shareable type") }
        }
        print("AppKit private board rejects late imports, echoes and excluded types")
        let value = try PCClipboardValue(text: "文🙂字 abc", runs: [
            .init(start: 0, length: 4, style: 4), .init(start: 5, length: 3, style: 3)
        ])
        // A standalone item is never attached to the general system pasteboard.
        let item = try DeviceClipboard.item(value)
        guard item.string(forType: .string) == value.text,
              let bytes = item.data(forType: .rtf),
              let rich = NSAttributedString(rtf: bytes, documentAttributes: nil),
              rich.string == value.text, rich.attribute(.underlineStyle, at: 1, effectiveRange: nil) != nil,
              let font = rich.attribute(.font, at: 5, effectiveRange: nil) as? NSFont,
              NSFontManager.shared.traits(of: font).contains([.boldFontMask, .italicFontMask]),
              !MacSharingAccess(display: true, control: true, folder: nil).permissions.contains("剪贴板"),
              MacSharingAccess(display: true, control: true, folder: nil, clipboard: true).permissions.contains("剪贴板")
        else { throw Failure("In-memory styled pasteboard conversion or access default") }
        let excluded: [NSPasteboard.PasteboardType] = [.fileURL, .init("NSFilenamesPboardType"),
            .init("org.nspasteboard.TransientType"), .init("org.nspasteboard.ConcealedType"),
            .init("org.nspasteboard.AutoGeneratedType")]
        guard DeviceClipboard.allowsSelection(item.types), !DeviceClipboard.allowsSelection([.png]),
              excluded.allSatisfy({ !DeviceClipboard.allowsSelection([.string, $0]) }) else {
            throw Failure("Automatic text copy must reject files and private pasteboard items")
        }
        print("Synthetic styled pasteboard item passed without system clipboard access")
        try checkClipboardExchange()
    }

    /// Exercise actual AppKit change counts, including a fresh copy of identical
    /// text. Both boards are private and all wire packets remain in this process.
    private static func checkClipboardExchange() throws {
        let local = NSPasteboard.withUniqueName(), target = NSPasteboard.withUniqueName()
        defer { local.releaseGlobally(); target.releaseGlobally() }
        func copy(_ text: String, to board: NSPasteboard) throws {
            board.clearContents()
            guard board.setString(text, forType: .string) else { throw Failure("Private copy failed") }
        }
        func deliver(_ updates: [PCClipboardUpdate], to recipient: MacClipboardSync) throws -> [PCClipboardUpdate] {
            try updates.flatMap { try recipient.receive(PCClipboardUpdate.decode($0.packet().dropFirst(5))) }
        }
        let first = "甲  \r\n\r\n\t ", second = "乙\n\n\n  e\u{301}"
        try copy(first, to: local)
        try copy(second, to: target)
        let viewer = MacClipboardSync(controller: DeviceClipboard.syncSource(board: local))
        let host = MacClipboardSync(host: DeviceClipboard.syncSource(board: target))
        defer { viewer.close(); host.close() }
        guard try deliver([host.greeting()], to: viewer).isEmpty,
              !viewer.hasLocalChange, !host.hasLocalChange else { throw Failure("Initial copy leaked") }
        let editor = NSTextView(frame: NSRect(x: 0, y: 0, width: 360, height: 120))
        editor.isRichText = false
        func paste(_ expected: String, from board: NSPasteboard) throws {
            let before = (local.changeCount, target.changeCount)
            editor.string = ""
            guard editor.readSelection(from: board, type: .string), editor.string.utf8.elementsEqual(expected.utf8),
                  !viewer.hasLocalChange, !host.hasLocalChange,
                  before == (local.changeCount, target.changeCount) else { throw Failure("Wrong text or echo") }
        }
        try copy(first, to: local)
        let put = try viewer.poll()
        guard put.count == 1, try deliver(deliver(put, to: host), to: viewer).isEmpty,
              viewer.canPasteNatively else { throw Failure("First revision was not confirmed") }
        try paste(first, from: target)
        try copy(second, to: target)
        let update = try host.poll()
        guard update.count == 1, try deliver(update, to: viewer).isEmpty else { throw Failure("Reverse copy failed") }
        try paste(second, from: local)
        for _ in 0..<2 {
            var confirmed = false
            guard try viewer.paste({ confirmed = $0 }).isEmpty, confirmed else { throw Failure("Repeated write") }
            try paste(second, from: target)
        }
        try copy(first, to: local)
        var confirmed = false
        let next = try viewer.paste { confirmed = $0 }
        guard next.count == 1, !confirmed, try deliver(deliver(next, to: host), to: viewer).isEmpty,
              confirmed else { throw Failure("Fresh copy ignored") }
        try paste(first, from: target)
        print("AppKit two private boards: native paste A/B/B/A, reverse B, no initial upload or echo")
    }

    private static func checkInvitationCode() throws {
        let access = MacInputBoundary()
        guard !access.blocksKeyboard, !access.blocksPointer,
              MacInputBoundary(primaryReview: true).blocksPointer,
              MacInputBoundary(companion: .review(UUID(), "Controller", "Code")).blocksKeyboard,
              !MacInputBoundary(companion: .connected).blocksKeyboard,
              MacInputBoundary(keyWindow: true).blocksKeyboard,
              !MacInputBoundary(keyWindow: true).blocksPointer else {
            throw Failure("Remote input must not operate a local authorization window")
        }
        let digest = String(repeating: "b4", count: 32)
        guard let invitation = PCInvitation(host: "desk.invalid", fingerprint: digest),
              let image = MacInvitationCode.image(for: invitation),
              let reader = CIDetector(ofType: CIDetectorTypeQRCode, context: nil, options: [
                CIDetectorAccuracy: CIDetectorAccuracyHigh
              ]),
              let qr = reader.features(in: CIImage(cgImage: image)).first as? CIQRCodeFeature,
              let contents = qr.messageString, let decoded = PCInvitation(uri: contents),
              decoded.host == invitation.host, try decoded.checkedFingerprint(saved: digest) == digest
        else { throw Failure("Synthetic invitation barcode round trip") }
        print("Synthetic invitation decoded with matching certificate and host")
    }

    private static func checkRateLabels() throws {
        var metrics = PCMetrics()
        let waiting = DesktopRateLabels(metrics)
        guard waiting.throughput == "速率采样中…", waiting.spoken == waiting.throughput, waiting.frames == nil,
              waiting.compactTraffic == nil, waiting.stackedTraffic == nil, waiting.accepted == nil,
              waiting.pictureRate == nil else {
            throw Failure("Waiting for a sample should not show zero FPS")
        }
        metrics.rates = PCSessionRates(interval: 1.25, receivedBytes: 1550000, sentBytes: 150,
                                       mediaBytes: 64000, decodedFrames: 30, acceptedFrames: 25)
        let control = DesktopRateLabels(metrics)
        guard control.throughput == "下行 1.2 MB/s · 上行 120 B/s", control.spoken == control.throughput,
              control.frames == nil,
              control.compactTraffic == "↓ 1.2 MB/s   ↑ 120 B/s", control.accepted == nil,
              control.pictureRate == nil else {
            throw Failure("Unexpected controller rates")
        }
        metrics.hostVideo = PCHostVideoStatus(codec: "jpeg", reason: "video_encode_failed", fps: 1)
        guard DesktopRateLabels(metrics).hostVideo == nil else { throw Failure("Control has no media rate") }
        metrics.requestedRate = .kbps4096
        let failed = DesktopRateLabels(metrics)
        guard failed.hostVideo == "主机上次报告 JPEG · 1 帧/秒\n视频编码失败 · 已回办公",
              failed.hostWarning == "主机编码失败，重连后可再试",
              failed.accepted == "界面接收 20.0 帧/秒", failed.pictureRate == "20.0 帧/秒" else {
            throw Failure("Reported video failure is separate from received media")
        }
        metrics.hostVideo = PCHostVideoStatus(codec: "h264", reason: "video_decode_failed", fps: nil)
        guard DesktopRateLabels(metrics).hostWarning == "主机报告解码失败，重连后可再试" else {
            throw Failure("Decode failure must be distinct from encode failure")
        }
        metrics.hostVideo = PCHostVideoStatus(codec: "other", reason: "budget_limited", fps: 0)
        let limited = DesktopRateLabels(metrics)
        guard limited.hostVideo == "主机上次报告 0 帧/秒\n正在按媒体限速发送", limited.hostWarning == nil else {
            throw Failure("Only known fields are shown, including a reported zero")
        }
        metrics.hostVideo = PCHostVideoStatus(codec: nil, reason: "office", fps: nil)
        guard DesktopRateLabels(metrics).hostVideo == "主机上次报告 使用办公图块" else {
            throw Failure("An office response must not be treated as a failure")
        }
        metrics.hostVideo = nil
        guard DesktopRateLabels(metrics).hostVideo == nil else { throw Failure("Legacy status") }
        metrics.requestedRate = .kbps512
        guard DesktopRateLabels(metrics).policy == nil else { throw Failure("No policy was negotiated") }
        metrics.requestedStrategy = .auto
        guard DesktopRateLabels(metrics).policy == "请求自动平衡 · 主机未报告策略" else {
            throw Failure("An unanswered request is not the host's policy")
        }
        metrics.reportedStrategy = .office
        guard DesktopRateLabels(metrics).policy == "请求自动平衡 · 主机报告办公清晰" else {
            throw Failure("A host fallback should be visible")
        }
        let display = DesktopRateLabels(metrics)
        guard display.frames == "其中画面 51.2 KB/s\n解码 24.0 帧/秒 · 界面接收 20.0 帧/秒",
              display.spoken == "下行 1.2 MB/s · 上行 120 B/s，界面接收 20.0 帧/秒",
              display.stackedTraffic == "↓ 1.2 MB/s\n↑ 120 B/s",
              display.accepted == "界面接收 20.0 帧/秒", display.compactTraffic == control.compactTraffic else {
            throw Failure("Missing media or presentation rate")
        }
        metrics.rates?.cursorOnlyFrames = 5
        let pointer = DesktopRateLabels(metrics)
        guard pointer.accepted == "界面接收 16.0 帧/秒",
              pointer.frames?.contains("仅光标 4.0 次/秒") == true else {
            throw Failure("The cursor inflated the picture counter")
        }
        metrics.rates = PCSessionRates(interval: 1, receivedBytes: 0, sentBytes: 0,
                                       mediaBytes: 0, decodedFrames: 0, acceptedFrames: 0)
        let idle = DesktopRateLabels(metrics)
        guard idle.throughput == "下行 0 B/s · 上行 0 B/s", idle.compactTraffic == "↓ 0 B/s   ↑ 0 B/s",
              idle.stackedTraffic == "↓ 0 B/s\n↑ 0 B/s", idle.accepted == "界面接收 0.0 帧/秒",
              idle.frames == "其中画面 0 B/s\n解码 0.0 帧/秒 · 界面接收 0.0 帧/秒" else {
            throw Failure("Idle desktop still displaying activity")
        }
        let missing = DesktopTimingLabels(metrics, splitInput: false)
        guard missing.network == "TCP 往返 —", missing.actions == nil, missing.processing == "编码 — · 解码 0 ms" else {
            throw Failure("A missing RTT or host report must not appear as zero")
        }
        guard DesktopRateLabels(metrics).transport == nil else {
            throw Failure("Unmeasured network rates must not default to message rates")
        }
        let sample = metrics.transport.begin(split: true)
        metrics.transport.add(PCNetworkReport(rtt: 0, duration: 1, received: 698_000, sent: 400),
                              input: false, interval: sample)
        guard DesktopRateLabels(metrics).transport == nil else { throw Failure("Missing input lane") }
        metrics.transport.add(PCNetworkReport(rtt: 0, duration: 1, received: 2_000, sent: 200),
                              input: true, interval: sample)
        guard DesktopRateLabels(metrics).transport == "上次传输层采样 ↓ 700.0 KB/s ↑ 600 B/s" else {
            throw Failure("Desktop and input rates need the same reporting interval and decimal units")
        }
        metrics.transport.record(seconds: 0.032, input: false)
        metrics.transport.record(seconds: 0.0002, input: true)
        metrics.feedback.note(.button(3, false), at: 1.00)
        metrics.feedback.frame(1, began: 1.02, cursorOnly: false)
        _ = metrics.feedback.acknowledge(1, at: 1.075)
        metrics.reportedEncodeMS = 0
        let timing = DesktopTimingLabels(metrics, splitInput: true)
        guard timing.network == "TCP 往返 · 画面 32 ms · 输入 <1 ms",
              timing.pictureRTT == "画面 TCP 往返 32 ms", missing.pictureRTT == nil,
              timing.actions?.contains("左键 — · 右键 75 ms") == true,
              timing.actions?.contains("键盘 — · 滚动 —") == true,
              timing.processing == "编码 0 ms · 解码 0 ms" else { throw Failure("Mixed timing labels") }
        guard timing.video == nil else { throw Failure("Unmeasured video costs must stay hidden") }
        metrics.rates?.video = .init(samples: 42, decodeMS: 3.502, conversionMS: 0.48)
        let video = DesktopTimingLabels(metrics, splitInput: true)
        guard video.video == "H.264 42 帧均值 · 解码 3.5 ms · 转色 0.5 ms" else {
            throw Failure("Video processing and transport timings were mixed")
        }
        metrics.rates?.avoidedVideoConversions = 18
        let reduced = DesktopTimingLabels(metrics, splitInput: true)
        guard reduced.video == "H.264 42 帧均值 · 解码 3.5 ms · 转色 0.5 ms\n合并画面，省去 18 次转色" else {
            throw Failure("Avoided RGB work must not dilute processing samples")
        }
        metrics.requestedRate = nil
        let withoutScreen = DesktopTimingLabels(metrics, splitInput: false)
        guard withoutScreen.video == nil else { throw Failure("Video timing leaked to control-only mode") }
        guard withoutScreen.actions == nil, withoutScreen.network == "TCP 往返 32 ms" else {
            throw Failure("Control-only connection showed display feedback")
        }
        print("Desktop rates, media, input feedback and separate transport labels passed")
    }

    private enum FileProbe: FileBrowserClient {
        case interrupted, lostReceipt, saved

        func upload(_ url: URL, progress: @escaping FileProgress) async throws -> String {
            if self == .saved { return "测试 (1).bin" }
            progress(self == .interrupted ? 65536 : 65537, 65537)
            do { try await Task.sleep(nanoseconds: 5_000_000_000) }
            catch where self == .lostReceipt { throw TransferError.uploadUnconfirmed }
            throw Failure("The transfer should have been cancelled")
        }

        func list(offset: Int) async throws -> PCFilePage {
            if self == .saved { try await Task.sleep(nanoseconds: 5_000_000_000) }
            return PCFilePage(entries: [try PCFileEntry("测试.bin", size: 65537)], more: false)
        }

        func download(_ item: PCDownload, to folder: URL, progress: @escaping FileProgress) async throws -> String {
            progress(65536, 65537)
            try await Task.sleep(nanoseconds: 5_000_000_000)
            throw Failure("The download should have been cancelled")
        }
    }

    private static func checkFileResults() throws {
        final class BrowserProbe: DeviceFileBrowserClient {
            let browser = true
            var legacyRequests = 0
            var writes = [PCFileLocation]()
            var lostReceipt = false
            var revoked = false
            var listingFailure: TransferError?
            var device = true
            var allowWrite = true
            var probes = [Bool]()
            func browse(_ location: PCFileLocation?, offset: Int, requiringDevice: Bool) async throws -> PCFileListing {
                probes.append(requiringDevice)
                if let listingFailure { throw listingFailure }
                guard !revoked, !requiringDevice || device else { throw TransferError.permission }
                if !device {
                    return PCFileListing(location: try PCFileLocation(root: "transfer", label: "示例", writable: true),
                                         page: PCFilePage(entries: [try PCFileEntry("样本.bin", size: 17)], more: false),
                                         device: false, deviceWritable: false, writable: true)
                }
                guard offset == 0 else { throw TransferError.protocolViolation }
                let entries: [PCFileEntry]
                if let location {
                    entries = location.path.isEmpty ? [try PCFileEntry("目录", size: 0, directory: true)] : []
                } else {
                    entries = try ["X", "Y"].map {
                        PCFileEntry(root: try PCFileLocation(root: $0, label: $0, writable: $0 == "Y" && allowWrite))
                    }
                }
                return PCFileListing(location: location, page: PCFilePage(entries: entries, more: false),
                                     device: true, deviceWritable: allowWrite, writable: allowWrite && location?.writable == true)
            }
            func upload(_ url: URL, in location: PCFileLocation, progress: @escaping FileProgress) async throws -> String {
                writes.append(location)
                if lostReceipt { throw TransferError.uploadUnconfirmed }
                return "测试.bin"
            }
            func list(offset: Int) async throws -> PCFilePage { legacyRequests += 1; throw TransferError.permission }
            func upload(_ url: URL, progress: @escaping FileProgress) async throws -> String {
                legacyRequests += 1; throw TransferError.permission
            }
            func download(_ item: PCDownload, to folder: URL, progress: @escaping FileProgress) async throws -> String {
                legacyRequests += 1; throw TransferError.permission
            }
        }
        func waitUntil(_ ready: () -> Bool) throws {
            let limit = ProcessInfo.processInfo.systemUptime + 2
            while !ready(), ProcessInfo.processInfo.systemUptime < limit {
                RunLoop.main.run(until: Date().addingTimeInterval(0.01))
            }
            guard ready() else { throw Failure("File state did not settle") }
        }
        // Exercise the same controls inside a real, hidden Mac file page.
        for size in [CGSize(width: 500, height: 420), CGSize(width: 820, height: 600)] {
            let peer = BrowserProbe()
            peer.device = false
            let page = FileTarget(address: "本机合成接收端 · 长设备名称", client: peer)
            let window = NSWindow(contentRect: CGRect(origin: .zero, size: size), styleMask: .borderless,
                                  backing: .buffered, defer: false)
            defer { page.model.close(); window.contentView = nil }
            var frames = [String: CGRect]()
            let content = FileBrowser(target: page).coordinateSpace(name: "mobileRoot")
                .onPreferenceChange(MobileWidgetFrames.self) { frames = $0 }
            let view = NSHostingView(rootView: content)
            window.contentView = view
            window.setContentSize(size)
            func checkFrames(_ required: [String]) throws {
                view.layoutSubtreeIfNeeded()
                RunLoop.main.run(until: Date().addingTimeInterval(0.16))
                view.layoutSubtreeIfNeeded()
                let bounds = CGRect(origin: .zero, size: size).insetBy(dx: -1, dy: -1)
                guard !window.isVisible, Set(frames.keys) == Set(required),
                      frames.values.allSatisfy({ $0.width >= 20 && $0.height >= 14 && bounds.contains($0) })
                else { throw Failure("Mac file actions at \(size) \(frames)") }
                for (name, frame) in frames {
                    for (other, rect) in frames where name != other && frame.insetBy(dx: 1, dy: 1).intersects(rect) {
                        throw Failure("File buttons overlapped: \(name), \(other)")
                    }
                }
            }
            try checkFrames(["fileLocations", "fileSelect", "fileRefresh", "fileUpload"])
            page.model.beginSelection()
            page.model.togglePage()
            try checkFrames(["fileSelect", "fileSelectPage", "fileDownloadSelection"])
            guard page.model.selection.items.count == 1, peer.probes == [false],
                  peer.writes.isEmpty else { throw Failure("File selection performed a network operation") }
        }
        print("Hidden Mac file controls passed at minimum and regular window sizes")

        let selection = FileManager.default.temporaryDirectory.appendingPathComponent("测试.bin")
        let local = BrowserProbe()
        local.device = false
        let saved = FileBrowserModel(local)
        saved.load(0)
        try waitUntil { !saved.busy }
        guard !saved.device, saved.status.contains("文件访问") else { throw Failure("Missing local grant hint") }
        saved.beginSelection()
        saved.togglePage()
        guard saved.selection.items.count == 1 else { throw Failure("Selection missing before grant change") }
        local.device = true
        local.allowWrite = false
        saved.refreshPermissions()
        try waitUntil { !saved.busy }
        guard saved.device, saved.selection.items.isEmpty, !saved.selecting, !saved.canUpload, saved.entries.count == 2,
              saved.status.contains("只读"), !saved.entries.contains(where: { $0.root?.writable == true })
        else { throw Failure("Local read grant widened") }
        saved.open(saved.entries[1])
        try waitUntil { !saved.busy }
        saved.transfer(selected: selection, download: nil)
        guard !saved.canUpload, local.writes.isEmpty else { throw Failure("Read-only upload") }
        local.allowWrite = true
        saved.refreshPermissions()
        try waitUntil { !saved.busy }
        guard saved.location == nil, saved.entries.count == 2 else { throw Failure("No refreshed root chooser") }
        saved.open(saved.entries[1])
        try waitUntil { !saved.busy }
        guard saved.canUpload else { throw Failure("Local write grant not discovered") }
        local.device = false
        saved.load(0)
        try waitUntil { !saved.busy }
        guard saved.hasError, !saved.canUpload, saved.location == nil, saved.entries.isEmpty,
              !saved.offerLegacy, local.legacyRequests == 0, local.writes.isEmpty, local.probes.last == true
        else { throw Failure("Revoked directory not discarded") }
        saved.refreshPermissions()
        try waitUntil { !saved.busy }
        guard !saved.device, !saved.hasError, saved.location?.root == "transfer" else {
            throw Failure("Explicit refresh did not recover the transfer location")
        }

        // A transport error cannot prove revocation. Only temporary pages
        // end their visit. Ordinary users can still refresh after a dropout.
        for failure in [TransferError.timeout, .transport] {
            for temporary in [false, true] {
                let peer = BrowserProbe()
                peer.device = false
                let page = FileBrowserModel(peer, temporary: temporary)
                page.load(0)
                try waitUntil { !page.busy }
                guard page.entries.count == 1 else { throw Failure("Missing initial listing") }
                page.beginSelection()
                page.togglePage()
                peer.listingFailure = failure
                page.load(0)
                try waitUntil { !page.busy }
                guard page.hasError, page.visitEnded == temporary else { throw Failure("Wrong visit lifetime") }
                if temporary {
                    guard page.status.contains("连接中断"), page.entries.isEmpty, page.location == nil,
                          !page.selecting, page.selection.items.isEmpty, !page.canUpload, !page.offerLegacy
                    else { throw Failure("An interrupted visitor retained file actions") }
                }
                let count = peer.probes.count
                peer.listingFailure = nil
                page.refreshPermissions()
                try waitUntil { !page.busy }
                guard peer.probes.count == count + (temporary ? 0 : 1), page.hasError == temporary
                else { throw Failure("Retry used a different visit lifetime") }
            }
        }

        // A visitor never turns an authorization failure into a new grant,
        // including the first listing, and cannot reuse an old picker token.
        for hadListing in [false, true] {
            let peer = BrowserProbe()
            peer.device = false
            let visit = FileBrowserModel(peer, temporary: true)
            if hadListing {
                visit.load(0)
                try waitUntil { !visit.busy }
                visit.beginSelection()
                visit.togglePage()
                guard visit.selection.items.count == 1 else { throw Failure("Guest listing setup") }
            }
            let token = visit.pickerToken
            peer.revoked = true
            visit.load(0)
            try waitUntil { !visit.busy }
            guard visit.hasError, visit.visitEnded, visit.entries.isEmpty, visit.location == nil,
                  !visit.offerLegacy, !visit.canUpload, visit.selection.items.isEmpty, !visit.selecting,
                  visit.pickerToken != token else { throw Failure("Visitor left a reusable file location") }
            let probes = peer.probes
            peer.revoked = false
            visit.refreshPermissions()
            visit.openLegacyFolder()
            visit.transfer(selected: selection, download: nil)
            guard !visit.busy, peer.probes == probes, peer.writes.isEmpty, peer.legacyRequests == 0 else {
                throw Failure("An expired invitation can still access files")
            }
        }

        let probe = BrowserProbe()
        let browser = FileBrowserModel(probe)
        browser.load(0)
        try waitUntil { !browser.busy }
        guard browser.entries.count == 2, !browser.canUpload else { throw Failure("File root chooser") }
        browser.open(browser.entries[0])
        try waitUntil { !browser.busy }
        browser.transfer(selected: selection, download: nil)
        guard !browser.busy, !browser.canUpload, probe.writes.isEmpty, browser.status.contains("只读") else {
            throw Failure("Read-only permission was not clear")
        }
        browser.goUp()
        try waitUntil { !browser.busy }
        guard browser.entries.count == 2 else { throw Failure("Return to volumes") }
        browser.open(browser.entries[1])
        try waitUntil { !browser.busy }
        guard let child = browser.entries.first else { throw Failure("Missing folder") }
        browser.open(child)
        try waitUntil { !browser.busy }
        browser.transfer(selected: selection, download: nil)
        try waitUntil { !browser.busy }
        guard probe.writes.count == 1, probe.writes[0].root == "Y", probe.writes[0].path == ["目录"],
              browser.location == probe.writes[0], probe.legacyRequests == 0 else {
            throw Failure("File operation changed target")
        }
        probe.lostReceipt = true
        browser.upload([selection, selection])
        try waitUntil { !browser.busy }
        let pending = browser.location
        browser.refreshPermissions()
        try waitUntil { !browser.busy }
        guard browser.location == pending, !browser.canUpload, probe.writes.count == 2,
              browser.unconfirmedName == "测试.bin" else { throw Failure("Refresh replaced a pending target") }
        browser.goUp()
        try waitUntil { !browser.busy }
        guard browser.unconfirmedName == "测试.bin", !browser.canUpload, probe.writes.count == 2,
              browser.status.contains("不会重新上传") else {
            throw Failure("Navigation cleared an unconfirmed save")
        }
        browser.finishReview()
        probe.lostReceipt = false
        probe.revoked = true
        browser.transfer(selected: selection, download: nil)
        try waitUntil { !browser.busy }
        guard probe.writes.count == 3, !browser.canUpload, browser.hasError,
              browser.status.contains("已校验并保存"), browser.status.contains("列表尚未刷新") else {
            throw Failure("Refresh failure hid the receipt or kept a stale write grant")
        }
        for (outcome, cancelTitle) in [(FileProbe.interrupted, "取消"), (.lostReceipt, "停止等待"), (.saved, "停止刷新")] {
            let model = FileBrowserModel(outcome)
            model.transfer(selected: selection, download: nil)
            if outcome == .saved {
                try waitUntil { model.status.contains("已校验并保存") }
            } else {
                try waitUntil { model.progress != nil }
            }
            guard model.cancelTitle == cancelTitle else { throw Failure("Wrong cancellation action") }
            model.cancel()
            try waitUntil { !model.busy }
            guard model.progress == nil else { throw Failure("Stale file progress") }
            switch outcome {
            case .interrupted:
                guard model.status.contains("已取消上传"), !model.hasError else {
                    throw Failure("Early cancellation was ambiguous")
                }
            case .lostReceipt:
                guard model.status.contains("可能已保存"), model.hasError else {
                    throw Failure("Late cancellation hid a possible save")
                }
                model.load(0)
                try waitUntil { !model.busy }
                guard model.entries.count == 1, model.unconfirmedName == "测试.bin", !model.hasError,
                      model.status.contains("不会重新上传") else {
                    throw Failure("Lost the filename during manual refresh")
                }
                model.finishReview()
                guard model.unconfirmedName == nil else { throw Failure("Review notice remained visible") }
                model.transfer(selected: selection.deletingLastPathComponent(), download: model.entries[0])
                try waitUntil { model.progress != nil }
                model.cancel()
                try waitUntil { !model.busy }
                guard model.status.contains("已取消下载"), model.progress == nil else {
                    throw Failure("Cancelled download looked successful")
                }
            case .saved:
                guard model.status.contains("已校验并保存 测试 (1).bin") else {
                    throw Failure("Cancelling refresh hid confirmed upload")
                }
            }
        }
        let session = Remote()
        let target = FileTarget(address: "合成文件", client: FileProbe.interrupted)
        session.fileTarget = target
        target.model.transfer(selected: selection, download: nil)
        try waitUntil { target.model.progress != nil }
        session.disconnect()
        try waitUntil { !target.model.busy }
        target.model.transfer(selected: selection, download: nil)
        target.model.load(0)
        guard !target.model.busy, session.fileTarget == nil else {
            throw Failure("A late picker callback reopened a dismissed transfer")
        }
        print("File cancellation, missing receipt, interrupted refresh and dismissal passed")
    }

    private static func checkFileBatches() throws {
        final class BatchProbe: FileBrowserClient {
            var calls = [String]()
            var listings = 0
            var current = 0, peak = 0
            var failure: TransferError?
            var delaySecond = false
            func list(offset: Int) async throws -> PCFilePage {
                listings += 1
                let directory = try PCFileEntry("目录", size: 0, directory: true)
                let items = try (0..<3).map { try PCFileEntry("\($0).bin", size: 11) }
                return PCFilePage(entries: [directory] + items, more: false)
            }
            func upload(_ url: URL, progress: @escaping FileProgress) async throws -> String {
                try await process(url.lastPathComponent, progress)
            }
            func download(_ item: PCDownload, to folder: URL, progress: @escaping FileProgress) async throws -> String {
                guard item.location == nil else { throw Failure("Legacy selection acquired a device path") }
                return try await process(item.entry.name, progress)
            }
            func process(_ name: String, _ progress: @escaping FileProgress) async throws -> String {
                current += 1
                peak = max(peak, current)
                defer { current -= 1 }
                calls.append(name)
                if calls.count == 2 {
                    progress(3, 11)
                    if delaySecond { try await Task.sleep(nanoseconds: 4_000_000_000) }
                    if let failure { throw failure }
                }
                progress(11, 11)
                try await Task.sleep(nanoseconds: 8_000_000)
                return name + ".saved"
            }
        }
        func until(_ ready: () -> Bool) throws {
            let limit = ProcessInfo.processInfo.systemUptime + 2
            while !ready(), ProcessInfo.processInfo.systemUptime < limit {
                RunLoop.main.run(until: Date().addingTimeInterval(0.01))
            }
            guard ready() else { throw Failure("Batch did not settle") }
        }
        let folder = FileManager.default.temporaryDirectory
        let files = (0..<3).map { folder.appendingPathComponent("\($0).bin") }
        do {
            let peer = BatchProbe()
            let model = FileBrowserModel(peer)
            model.upload([])
            guard !model.busy else { throw Failure("Empty upload started") }
            model.upload(files)
            model.upload(files)
            try until { !model.busy }
            guard !model.hasError, peer.peak == 1, peer.listings == 1, peer.calls == files.map(\.lastPathComponent),
                  model.report?.completed == 3, model.report?.rows.last?.outcome == .saved("2.bin.saved"),
                  model.status.contains("3") else { throw Failure("Serial upload receipts or final refresh") }
        }
        for error in [TransferError.permission, .uploadUnconfirmed, .transport] {
            let peer = BatchProbe()
            peer.failure = error
            let model = FileBrowserModel(peer)
            model.upload(files)
            try until { !model.busy }
            guard model.hasError, peer.peak == 1, peer.calls == ["0.bin", "1.bin"], peer.listings == 0,
                  model.report?.completed == 1, model.report?.rows[0].outcome == .saved("0.bin.saved"),
                  model.report?.rows[2].outcome == .notStarted, model.status.contains("1/3") else {
                throw Failure("Upload failure was hidden or subsequent files started")
            }
            if error == .uploadUnconfirmed {
                guard !model.canUpload, model.unconfirmedName == "1.bin", model.report?.rows[1].outcome == .unconfirmed
                else { throw Failure("Missing upload receipt lost") }
                model.upload(files)
                model.load(0)
                try until { !model.busy }
                guard peer.calls.count == 2, !model.canUpload else { throw Failure("Retried unconfirmed batch") }
                model.finishReview()
                guard model.canUpload else { throw Failure("Upload locked after explicit review") }
            } else if error == .permission {
                guard !model.canUpload else { throw Failure("Revoked upload remained enabled") }
            }
        }
        for cancel in [false, true] {
            let peer = BatchProbe()
            peer.delaySecond = cancel
            let model = FileBrowserModel(peer)
            model.load(0)
            try until { !model.busy }
            model.beginSelection()
            model.toggleFile(model.entries[0])
            model.toggleFile(model.entries[3])
            model.togglePage()
            guard model.selecting, model.selection.items.count == 3, !model.canUpload else {
                throw Failure("Wrong batch selection")
            }
            model.upload(files)
            let approved = model.selection.items
            model.removeSelected(id: approved.last!.id)
            model.downloadSelected(approved, to: folder)
            guard !model.busy, peer.calls.isEmpty else { throw Failure("Stale picker used a changed selection") }
            model.togglePage()
            model.downloadSelected(model.selection.items, to: folder)
            if cancel {
                try until { model.progress?.completed == 3 }
                guard !model.awaitingReceipt, model.status.contains("2/3") else { throw Failure("Stale file progress") }
                model.cancel()
            }
            try until { !model.busy }
            guard peer.peak == 1, peer.listings == 1, !model.hasError, model.selection.items.isEmpty, !model.selecting,
                  peer.calls == (cancel ? ["2.bin", "0.bin"] : ["2.bin", "0.bin", "1.bin"]) else {
                throw Failure("Download order, exclusivity or cancellation")
            }
            if cancel {
                guard model.report?.rows[1].outcome == .cancelled, model.report?.rows.last?.outcome == .notStarted,
                      model.status.contains("1/3"), !model.status.contains("未保存新文件") else {
                    throw Failure("Cancellation hid earlier downloads")
                }
            } else {
                guard model.report?.completed == 3 else { throw Failure("Lost saved downloads") }
            }
        }
        print("File selection, serial batches, receipts, permission loss and partial cancellation passed")
    }

    private static func checkLocalSummary() throws {
        let summary = MacCheckSummary(plain: .tcpReady, secure: .helloOK)
        guard MacCheckSummary.read(pid: getpid()) == nil else { throw Failure("Unrequested report") }
        var report = MacCheckSummary.Publication(summary)
        guard report != nil, MacCheckSummary.Publication(summary) == nil else {
            throw Failure("Publication unavailable or overwritten")
        }
        let reader = Process()
        reader.executableURL = URL(fileURLWithPath: CommandLine.arguments[0])
        reader.arguments = ["--read-parent-fixture"]
        try reader.run()
        reader.waitUntilExit()
        guard reader.terminationStatus == 0,
              MacCheckSummary.read(pid: getpid(), now: Date().addingTimeInterval(1801)) == nil else {
            throw Failure("Reader or expiry")
        }
        report = nil
        guard MacCheckSummary.read(pid: getpid()) == nil else { throw Failure("Summary not cleared") }
        print("Local summary passed private cross-process read, collision, expiry and cleanup")
    }

    @available(macOS 14, *)
    private static func checkTrayAndHostIdentity() throws {
        let workspace = NotificationCenter(), locks = NotificationCenter(), app = NotificationCenter()
        var reads = 0, writes = 0, deny = true
        var item: Data?
        let identities = MacHostAccess(read: {
            reads += 1
            if deny { throw Devices.Failure.keychain }
            return item
        }, save: { writes += 1; item = $0 }, workspace: workspace, locks: locks, application: app)
        guard reads == 0 else { throw Failure("Menu launch must not touch the keychain") }
        do {
            _ = try identities.identity()
            throw Failure("A denied read must stop the listener")
        } catch Devices.Failure.keychain {}
        guard writes == 0 else { throw Failure("Access denial changed the host identity") }
        deny = false
        let original = try identities.identity()
        let same = try identities.identity()
        guard reads == 2, writes == 1,
              try same.identity() === original.identity() else { throw Failure("Repeated keychain access on restart") }
        for (center, event) in [(workspace, NSWorkspace.willSleepNotification),
                                (workspace, NSWorkspace.screensDidSleepNotification),
                                (workspace, NSWorkspace.sessionDidResignActiveNotification),
                                (locks, MacHostAccess.screenLocked),
                                (app, NSApplication.willTerminateNotification)] {
            let previous = reads
            center.post(name: event, object: nil)
            let fresh = try identities.identity()
            guard reads == previous + 1, writes == 1, fresh.fingerprint == original.fingerprint,
                  try fresh.identity() !== original.identity() else { throw Failure("Unlock boundary retained or rotated host key") }
        }
        identities.clear()
        item = Data([0])
        do {
            _ = try identities.identity()
            throw Failure("Bad saved identity reused")
        } catch is DecodingError {}
        guard writes == 1 else { throw Failure("Bad identity was silently replaced") }

        let tray = MacMenuBar(), listener = TestListener()
        let session = MacSharingSession(checkPermissions: { MacSharingPermissions(screen: true, input: true) }) {
            setup in listener.setup = setup; return listener
        }
        session.menuBar = tray
        guard tray.state == .off, tray.stop == nil else { throw Failure("Unexpected listener on launch") }
        let window = TrayWindow(contentRect: NSRect(x: 0, y: 0, width: 640, height: 520),
                                styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        let suite = "HandyTray." + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: suite) else { throw Failure("No isolated tray preferences") }
        defer { prefs.removePersistentDomain(forName: suite) }
        guard !tray.tuck() else { throw Failure("Unattached tray reported success") }
        let content = NSHostingView(rootView: MacMainWindow(menu: tray, preferences: prefs))
        window.contentView = content
        content.layoutSubtreeIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.15))
        guard tray.window === window, !window.isVisible else { throw Failure("Main window did not anchor tray") }
        session.start(synthetic: false)
        guard let first = listener.setup, let stop = tray.stop, tray.state == .waiting else {
            throw Failure("Active receiver missing from the status menu")
        }
        guard tray.tuck(), window.hides == 1, tray.tucked, listener.stops == 0 else { throw Failure("Hiding stopped the listener") }
        first.event(.review(UUID(), "Fixture", "123456"))
        guard !tray.tuck(), tray.state == .review, window.shows == 1, window.hides == 1, !tray.tucked,
              listener.decisions == 0 else { throw Failure("Review was hidden or approved from the menu") }
        first.event(.authorized)
        first.onDesktopConflict(.transfer)
        guard session.lastRefusal?.reason == .transfer, tray.state == .waiting else {
            throw Failure("A transfer refusal changed reception or lost its reason")
        }
        first.event(.sharing)
        guard session.lastRefusal == nil else { throw Failure("New desktop showed an old refusal") }
        first.onDesktopConflict(.paused)
        guard session.lastRefusal?.detail.contains("后台") == true else { throw Failure("Missing paused desktop explanation") }
        session.dismissRefusal()
        guard session.lastRefusal == nil else { throw Failure("Could not dismiss refusal") }
        guard tray.state == .sharing else { throw Failure("Status did not reflect active sharing") }
        let reopen = MacReopenDelegate()
        reopen.menu = tray
        guard tray.tuck(), !reopen.applicationShouldHandleReopen(NSApp, hasVisibleWindows: false),
              !tray.tucked, window.shows == 2, listener.stops == 0, tray.state == .sharing,
              reopen.applicationShouldHandleReopen(NSApp, hasVisibleWindows: true), window.shows == 2 else {
            throw Failure("Reopening a tucked same-version window disrupted its receiver")
        }
        // A status window may be counted by AppKit while the actual main
        // window was ordered out without going through the tuck command.
        window.orderOut(nil)
        guard !tray.tucked, !window.isVisible,
              !reopen.applicationShouldHandleReopen(NSApp, hasVisibleWindows: true),
              window.shows == 3, window.isVisible, listener.stops == 0,
              tray.state == .sharing else {
            throw Failure("A visible auxiliary window masked the hidden desktop")
        }
        guard reopen.applicationShouldHandleReopen(NSApp, hasVisibleWindows: true),
              window.shows == 3 else { throw Failure("Stole focus from an existing visible window") }
        first.event(.disconnected)
        guard tray.state == .waiting else { throw Failure("Menu did not return to waiting") }
        stop()
        guard tray.stop == nil, tray.state == .off, listener.stops == 1 else { throw Failure("Stop from menu") }
        session.start(synthetic: true)
        stop()
        first.event(.failed)
        first.onDesktopConflict(.active)
        guard session.lastRefusal == nil else { throw Failure("Stale listener published a refusal") }
        guard tray.state == .synthetic, listener.stops == 1 else { throw Failure("Stale menu stopped the next listener") }
        tray.stop?()
        guard tray.state == .off, listener.stops == 2 else { throw Failure("Synthetic stop") }
        window.orderOut(nil)
        window.contentView = nil
        guard tray.window == nil, !window.isVisible,
              reopen.applicationShouldHandleReopen(NSApp, hasVisibleWindows: false) else {
            throw Failure("Menu retained a closed window or suppressed scene recreation")
        }
        print("Local status menu, approval guard, stale stop, host identity reuse and lock boundaries passed")
    }

    private final class TrayWindow: NSWindow {
        var hides = 0, shows = 0
        private var presented = false
        override var isVisible: Bool { presented }
        override func orderOut(_ sender: Any?) { hides += 1; presented = false }
        override func makeKeyAndOrderFront(_ sender: Any?) { shows += 1; presented = true }
    }

    private final class Document: NSView {
        override var isFlipped: Bool { true }
    }

    private final class TestWindow: NSWindow {
        var focused = true
        override var isKeyWindow: Bool { focused }
        var fullScreenActions = 0
        override func toggleFullScreen(_ sender: Any?) { fullScreenActions += 1 }
    }

    private static func checkActionOwnership() throws {
        var first = RemoteInputContext()
        var second = RemoteInputContext()
        let draftGeneration = first.generation
        let sample = "中英 😀\n\t\""
        for textOnly in [true, false] {
            guard try first.draftInput(sample, generation: draftGeneration, textOnly: textOnly) == .text(sample),
                  try second.draftInput(sample, generation: draftGeneration, textOnly: textOnly) == nil else {
                throw Failure("Draft escaped its own window")
            }
            do {
                _ = try first.draftInput(String(repeating: "\"", count: 16384),
                                         generation: draftGeneration, textOnly: textOnly)
                throw Failure("Escaped draft exceeds the JSON packet limit")
            } catch ActionRecipe.Failure.largePacket(_) { }
        }
        first.reset()
        guard try first.draftInput(sample, generation: draftGeneration, textOnly: true) == nil else {
            throw Failure("A delayed button press sent a stale draft")
        }
        let grant = first.beginActions(at: .voice)
        guard first.actionPage == .voice, second.actionPage == .recipes else {
            throw Failure("Voice entry changed another window's initial editor")
        }
        guard try first.draftInput(sample, generation: first.generation, textOnly: true) == nil else {
            throw Failure("Draft submitted while a different editor held the input grant")
        }
        let other = second.beginActions()
        let chord = PCKeys.chord([17, 67])
        let keypad = PCKeys.chord([0x19d, 0x14e])
        guard first.permits(chord, token: grant, textOnly: false),
              first.permits(keypad, token: grant, textOnly: false),
              !first.permits(keypad, token: grant, textOnly: true),
              !second.permits(keypad, token: grant, textOnly: false),
              !first.permits(chord, token: grant, textOnly: true),
              !second.permits(chord, token: grant, textOnly: false),
              second.permits([.text("合成输入")], token: other, textOnly: true)
        else { throw Failure("Action grant crossed windows or control modes") }
        let invalid: [[PCInput]] = [
            [], [.move(1, 2)], [.key(17, true)], [.key(17, false)], [.text("")], [.text("\u{0}")],
            [.key(17, true), .text("held"), .key(17, false)], PCKeys.chord([17, 17]),
            PCKeys.chord([0x1ff]), PCKeys.chord([0xffff]), PCKeys.chord([17, 0x11d]),
            Array(repeating: .text("long"), count: 33)
        ]
        for step in invalid where first.permits(step, token: grant, textOnly: false) {
            throw Failure("Unbalanced or unsafe action step")
        }
        let previous = first.generation
        first.reset()
        guard previous != first.generation, !first.permits(chord, token: grant, textOnly: false),
              second.permits(chord, token: other, textOnly: false) else {
            throw Failure("Focus loss interrupted another window or replayed old actions")
        }
        guard first.actionPage == .recipes else { throw Failure("Stale voice page after release") }
        let current = first.beginActions(at: .clipboard)
        guard first.actionPage == .clipboard else { throw Failure("Clipboard shortcut selected the wrong editor") }
        guard current != grant, !first.permits(chord, token: grant, textOnly: false) else {
            throw Failure("Old local editor could submit to a new session")
        }
        print("Action batches stayed bound to their owning window and focus generation")
    }

    @MainActor
    private final class WorkspaceLink: DesktopInputLink {
        var changes: [Bool] = []
        var inputs: [PCInput]?
        var releases = 0
        var stops = 0
        func releaseInputs() { releases += 1 }
        func enterBackground() { changes.append(true) }
        func enterForeground() { changes.append(false) }
        func requestDisplayRate(_ value: PCDisplayRate) -> Bool { false }
        func requestDisplayStrategy(_ value: PCStrategy) -> Bool { false }
        var sizes: [PCDisplayResolution] = []
        func requestDisplayResolution(_ value: PCDisplayResolution) -> Bool {
            sizes.append(value)
            return true
        }
        func resumeInput() {}
        func stop() { stops += 1 }
        func input(_ value: PCInput) {
            precondition(inputs != nil, "Unexpected remote input")
            inputs?.append(value)
        }
    }

    private static func checkPausedDesktop() throws {
        let suite = "HandyMacRecovery." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite),
              let image = CGContext(data: nil, width: 120, height: 90, bitsPerComponent: 8, bytesPerRow: 480,
                                    space: CGColorSpaceCreateDeviceRGB(),
                                    bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)?.makeImage()
        else { throw Failure("Mac recovery fixture") }
        defer { defaults.removePersistentDomain(forName: suite) }
        let frame = PCFrame(sequence: 1, image: image, x: 4, y: 8, visible: true)
        let caps = ["input", "input-v1", "reconfigure", "display-mode", "viewport"]
        let features = try PCFeatures(platform: "windows", capabilities: caps, splitMode: .desktop)
        let window = TestWindow(contentRect: .zero, styleMask: [.titled], backing: .buffered, defer: false)
        let peer = Remote(preferences: defaults), link = WorkspaceLink()
        peer.controllerWindow = window
        let pin = String(repeating: "d", count: 64)
        PCPicturePreference(strategy: .video, resolution: .hd, refresh: .sixty).save(pin, in: defaults)
        peer.strategy = .office
        peer.attachPairedFixture(link, host: "192.0.2.42", pin: pin)
        peer.fixtureEvent(.features(features))
        guard link.sizes.isEmpty, peer.strategy == .video, peer.newPage().strategy == .office else {
            throw Failure("Mac profile crossed page or initial display")
        }
        peer.fixtureEvent(.frame(frame))
        guard link.sizes == [.hd], peer.canChangeDisplayResolution else { throw Failure("No Mac resize") }
        peer.windowActivity(false)
        peer.fixtureEvent(.displayPending)
        peer.windowActivity(true)
        guard peer.pausedPicture?.image === image, peer.waitingForDisplay, peer.frame == nil, !peer.canInput,
              !peer.changeDisplayResolution(.tablet, generation: peer.inputGeneration) else {
            throw Failure("Mac still allowed input or disappeared")
        }
        peer.fixtureEvent(.frame(frame))
        guard peer.pausedPicture == nil, peer.canInput, link.sizes == [.hd] else {
            throw Failure("Mac foreground requested resolution again")
        }
        var local = PCMetrics()
        local.reportedResolution = PCDisplayResult(width: 1580, height: 840, adapted: false, reason: "user_changed")
        peer.fixtureEvent(.metrics(local))
        peer.fixtureEvent(.reconnecting(attempt: 1, limit: 3, reason: "测试中断"))
        guard !peer.ready, !peer.canInput, peer.pausedPicture != nil else { throw Failure("No Mac retry still") }
        peer.fixtureEvent(.features(features))
        peer.fixtureEvent(.frame(frame))
        peer.fixtureEvent(.restored(.init(interruptions: 1, attempts: 1, elapsedMS: 120)))
        guard peer.pausedPicture == nil, peer.canInput, link.sizes == [.hd] else {
            throw Failure("Mac changed locally selected size on reconnect")
        }
        peer.windowActivity(false)
        peer.fixtureEvent(.displayPending)
        peer.disconnect()
        guard peer.pausedPicture == nil, peer.strategy == .office, peer.refreshLimit == .automatic else {
            throw Failure("Mac retained picture or profile after disconnect")
        }
        print("Mac controller: last frame, resume, resize and local priority passed")
        for platform: String? in ["macos", "unknown", nil] {
            let desktop = Remote(preferences: defaults), connection = WorkspaceLink()
            desktop.controllerWindow = window
            desktop.attachPairedFixture(connection, host: "192.0.2.42", pin: pin)
            desktop.fixtureEvent(.features(try PCFeatures(platform: platform, capabilities: ["input"])))
            desktop.fixtureEvent(.frame(frame))
            guard desktop.ready, desktop.frame?.image === image else { throw Failure("No live surface") }
            desktop.windowActivity(false)
            desktop.fixtureEvent(.displayPending)
            desktop.windowActivity(true)
            guard desktop.pausedPicture == nil, desktop.frame == nil, !desktop.canInput else {
                throw Failure("Mac retained a still of an unclassified source")
            }
            desktop.fixtureEvent(.frame(frame))
            desktop.fixtureEvent(.reconnecting(attempt: 1, limit: 3, reason: "fixture"))
            guard desktop.pausedPicture == nil, desktop.frame == nil, !desktop.canInput else {
                throw Failure("Reconnection restored a still of an unclassified source")
            }
            desktop.disconnect()
        }
        print("Mac and unknown sources kept no pause or retry stills")
    }

    private static func checkSavedShortcuts() throws {
        try checkShortcutOrdering()
        let suite = "HandyButtons." + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: suite) else { throw Failure("Shortcut preferences") }
        defer { prefs.removePersistentDomain(forName: suite) }
        let remote = Remote(preferences: prefs)
        let sink = WorkspaceLink()
        sink.inputs = []
        let window = TestWindow(contentRect: .zero, styleMask: [.titled], backing: .buffered, defer: false)
        remote.controllerWindow = window
        remote.attachFixture(sink)
        remote.mode = .control
        remote.features = try PCFeatures(platform: "macos", capabilities: ["input"])
        let generation = remote.inputGeneration
        var button = SavedShortcut(target: .mac, name: "上一桌面")
        for key: UInt16 in [124, 62, 60, 60, 123] { button.toggle(key) }
        let arrow = PCKeys.chord([0x19d, 0x1cb])
        guard button.keys == [62, 123], button.events(mac: true) == arrow, button.events(mac: false) == nil,
              !remote.sendSavedShortcut(button, generation: generation) else { throw Failure("Shortcut selection") }
        let stored = try SavedShortcut.updating(Data(), original: nil, with: button)
        let decoded = try SavedShortcut.decode(stored)
        var command = SavedShortcut(target: .mac)
        command.toggle(49)
        command.toggle(55)
        let search = PCKeys.chord([91, 0x139])
        guard decoded == [button], command.events(mac: true) == search, command.title == "⌘+空格",
              (try? SavedShortcut.updating(stored, original: nil, with: button)) == nil,
              (try? SavedShortcut.updating(stored, original: command, with: nil)) == nil,
              (try? SavedShortcut.updating(Data([1]), original: nil, with: command)) == nil,
              try SavedShortcut.decode(SavedShortcut.updating(stored, original: button, with: nil)).isEmpty,
              sink.inputs == [] else { throw Failure("Editing a shortcut changed a session or lost another edit") }
        for invalid: [UInt16] in [[], [123, 124], [49, 55], [55, 55], [65535], [59, 56, 58, 55, 54, 49]] {
            guard SavedShortcut(target: .mac, keys: invalid).events(mac: true) == nil else {
                throw Failure("Invalid saved chord")
            }
        }
        remote.ready = true
        let help = SavedShortcut(target: .mac, keys: [62, 114])
        let pad = SavedShortcut(target: .mac, keys: [62, 69])
        guard !remote.sendSavedShortcut(help, generation: generation), sink.inputs == [],
              pad.available(legacyMac: true) else { throw Failure("Partial shortcut on old Mac") }
        remote.features = try PCFeatures(platform: "macos", capabilities: ["input", PCKeys.fullCapability])
        guard remote.sendSavedShortcut(help, generation: generation),
              remote.sendSavedShortcut(pad, generation: generation),
              sink.inputs == PCKeys.chord([0x19d, 0x1d2]) + PCKeys.chord([0x19d, 0x14e])
        else { throw Failure("Extended saved button lost its original target") }
        sink.inputs = []
        guard remote.sendSavedShortcut(button, generation: generation),
              remote.sendSavedShortcut(command, generation: generation),
              sink.inputs == arrow + search else { throw Failure("Shortcut release order") }
        window.focused = false
        guard !remote.sendSavedShortcut(command, generation: generation) else { throw Failure("Unfocused button") }
        window.focused = true
        remote.mode = .view
        guard !remote.sendSavedShortcut(button, generation: remote.inputGeneration) else { throw Failure("View-only button") }
        remote.mode = .control
        remote.address = "other.invalid"
        guard !remote.sendSavedShortcut(button, generation: remote.inputGeneration) else { throw Failure("Changed target") }
        remote.address = "simulator.invalid"
        remote.releaseInputs()
        guard !remote.sendSavedShortcut(button, generation: generation), sink.inputs == arrow + search,
              !window.isVisible else { throw Failure("Stale shortcut callback") }
        print("Offline chord choices, saved buttons, key-up order, target changes and focus checks passed")
    }

    private static func checkShortcutOrdering() throws {
        let copy = SavedShortcut(target: .windows, keys: [59, 8])
        let named = SavedShortcut(target: .windows, name: "搜索", keys: [59, 3])
        let paste = SavedShortcut(target: .windows, keys: [59, 9])
        let mac = SavedShortcut(target: .mac, keys: [55, 9])
        let right = SavedShortcut(target: .mac, keys: [54, 8])
        let original = [copy, mac, named, right, paste]
        let data = try JSONEncoder().encode(original)
        guard original.map(\.title) == ["Ctrl+C", "⌘+V", "搜索", "右⌘+C", "Ctrl+V"],
              SavedShortcut(target: .windows, keys: [59, 56, 1]).title == "Ctrl+Shift+S",
              SavedShortcut(target: .mac, keys: [58, 55, 53]).title == "⌥+⌘+Esc",
              SavedShortcut(target: .windows, keys: [36]).title == "Enter",
              SavedShortcut(target: .windows, keys: [62, 9]).title != paste.title,
              SavedShortcut(target: .windows, keys: [83]).title != SavedShortcut(target: .windows, keys: [18]).title
        else { throw Failure("Automatic shortcut titles") }
        // Match the physical key order in the Android and Windows examples.
        // A literal Control remains distinct from Command on a Mac.
        let cases: [(SavedShortcut.Target, [UInt16], String)] = [
            (.windows, [62, 60, 61, 54, 1], "右Ctrl+右Shift+右Alt+右Win+S"),
            (.windows, [59, 62, 40], "Ctrl+右Ctrl+K"),
            (.windows, [56, 59, 1], "Shift+Ctrl+S"),
            (.windows, [58, 123], "Alt+←"),
            (.windows, [76], "数字键盘 Enter"),
            (.mac, [55, 49], "⌘+空格"),
            (.mac, [55, 1], "⌘+S"),
            (.mac, [59, 1], "Ctrl+S"),
            (.mac, [60, 59, 61, 54, 9], "右Shift+Ctrl+右⌥+右⌘+V")
        ]
        for (target, keys, title) in cases {
            var item = SavedShortcut(target: target, keys: keys)
            let events = item.events(mac: target == .mac)
            guard item.title == title, item.menuTitle == title, let events else {
                throw Failure("Incorrect target shortcut name or invalid keys")
            }
            item.name = "自定义"
            guard item.title == item.name, item.events(mac: target == .mac) == events else {
                throw Failure("A name changed the keys sent to the host")
            }
        }
        let win = [copy, named, paste]
        var batch = try ShortcutEdits(data)
        try batch.move(fromOffsets: IndexSet(integer: 0), toOffset: 3, visible: win)
        guard batch.items == [named, mac, paste, right, copy], batch.hasChanges,
              try SavedShortcut.decode(data) == original,
              (try? batch.move(fromOffsets: IndexSet(integer: 2), toOffset: 0, visible: win)) == nil,
              (try? batch.commit(over: Data())) == nil else { throw Failure("Stale or cross-platform shortcut move") }
        try batch.move(fromOffsets: IndexSet(integer: 2), toOffset: 0, visible: [named, paste, copy])
        guard !batch.hasChanges, try batch.commit(over: data) == data,
              (try? batch.move(fromOffsets: IndexSet(integer: 3), toOffset: 0, visible: win)) == nil,
              (try? batch.move(fromOffsets: IndexSet(integer: 1), toOffset: 4, visible: win)) == nil,
              batch.items == original else { throw Failure("Shortcut move bounds or undo") }
        try batch.move(fromOffsets: IndexSet([0, 1]), toOffset: 3, visible: win)
        try batch.move(fromOffsets: IndexSet(integer: 1), toOffset: 0, visible: [mac, right])
        var cleared = named
        cleared.name = "  \n "
        try batch.apply(cleared, replacing: named)
        let saved = try batch.commit(over: data)
        let restored = try ShortcutEdits(saved)
        guard restored.items.map(\.title) == ["Ctrl+V", "右⌘+C", "Ctrl+C", "⌘+V", "Ctrl+F"],
              restored.items.last?.name == "", restored.items.last?.id == named.id,
              restored.items.first?.events(mac: false) == paste.events(mac: false)
        else { throw Failure("Saved shortcut order, identity or automatic title") }
        print("Automatic shortcut titles, platform-local ordering, stale moves, undo and storage passed")
    }

    private final class DirectoryDefaults: UserDefaults {
        var reads = 0
        override func stringArray(forKey key: String) -> [String]? {
            if key == "devices" { reads += 1 }
            return super.stringArray(forKey: key)
        }
    }

    private static func checkWorkspace() throws {
        let suite = "HandyTabs." + UUID().uuidString
        let defaults = DirectoryDefaults(suiteName: suite)!
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set(["one.invalid", "two.invalid"], forKey: "devices")
        defaults.set("one.invalid", forKey: "preferredHost")
        let a = Remote(preferences: defaults)
        let desk = ControllerWorkspace(initial: a)
        let first = desk.current.id
        let one = WorkspaceLink(), two = WorkspaceLink()
        let w = TestWindow(contentRect: NSRect(x: 0, y: 0, width: 720, height: 560),
                           styleMask: [.titled], backing: .buffered, defer: false)
        let link = RemoteWindowLink(remote: a, workspace: desk)
        w.contentView = link
        defer { w.contentView = nil }
        guard desk.window === w, !w.isVisible else { throw Failure("No controller window binding") }
        guard NSImage(systemSymbolName: "menubar.arrow.up.rectangle", accessibilityDescription: nil) != nil else {
            throw Failure("Missing toolbar image")
        }
        desk.showFiles()
        guard desk.showingFiles, desk.filePage !== a, desk.filePage.address.isEmpty, !desk.filePage.busy,
              desk.filePage.fileTarget == nil else { throw Failure("Files followed a desktop selection") }
        desk.filePage.selectComputer("two.invalid")
        desk.showDevices()
        guard a.selectedHost == "one.invalid", !desk.showingFiles, !a.busy,
              desk.filePage.selectedHost == "two.invalid", desk.filePage.fileTarget == nil else {
            throw Failure("File target leaked back to desktop")
        }
        let title = DeviceLabel.name(host: "192.0.2.3", profile: .empty, kind: nil, saved: true)
        let peers = ["192.0.2.5", "192.0.2.3", "192.0.2.3"]
        guard !title.contains("192"), DeviceLabel.distinguish(title, host: peers[0], candidates: peers,
                                                             name: { _ in title }) == title + " · 2" else {
            throw Failure("Missing stable duplicate names")
        }
        a.attachFixture(one, host: "one.invalid")
        a.busy = true
        a.ready = true
        desk.synchronize(first)
        let generation = a.inputGeneration
        defaults.reads = 0
        desk.newTab()
        let openingReads = defaults.reads
        let b = desk.current.remote
        let second = desk.current.id
        guard first != second, desk.tabs.count == 1, a.isParked, a.inputGeneration != generation,
              one.changes == [true], one.stops == 0, b !== a, b.controllerWindow === w else {
            throw Failure("New page destroyed or leaked the first link")
        }
        desk.newTab()
        guard desk.adding, !desk.canSwitch else { throw Failure("Adding a computer did not isolate the form") }
        desk.adding = false
        b.attachFixture(two, host: "two.invalid")
        b.busy = true // A tab can be parked before the handshake finishes.
        desk.synchronize(second)
        guard !desk.openExisting("one.invalid", mode: .view),
              desk.openExisting("one.invalid", mode: .desktop), desk.current.remote === a,
              desk.tabs.count == 2, one.changes == [true, false], two.changes == [true],
              b.controllerWindow == nil, a.controllerWindow === w else { throw Failure("Saved tab selection") }
        desk.showSettings()
        guard desk.panel == .settings, a.isParked, desk.settingsRemote !== a, desk.settingsRemote !== b else {
            throw Failure("Settings stole or mutated the live session")
        }
        desk.windowActivity(false)
        desk.panel = nil
        guard a.isParked, one.changes == [true, false, true] else { throw Failure("Restored a covered page") }
        defaults.set(["one.invalid", "two.invalid", "other.invalid"], forKey: "devices")
        defaults.reads = 0
        desk.windowActivity(true)
        desk.windowActivity(true)
        print("Directory reads on new tab \(openingReads), scene and key return \(defaults.reads)")
        guard openingReads == 1, defaults.reads == 1, a.devices.last == "other.invalid",
              a.listedHosts.contains("other.invalid"), a.selectedHost == "one.invalid" else {
            throw Failure("New tab or duplicate scene and key notifications lost or repeated directory reads")
        }
        defaults.set(["one.invalid", "two.invalid"], forKey: "devices")
        desk.toggleFullScreen()
        guard w.fullScreenActions == 1, !a.isParked, one.changes.last == false else {
            throw Failure("Full screen did not reach the key window")
        }
        desk.setClientVisible(false)
        desk.cycle(1)
        guard desk.current.remote === b, a.isParked, b.isParked, two.changes == [true] else {
            throw Failure("A hidden host page resumed a tab")
        }
        desk.setClientVisible(true)
        guard two.changes == [true, false], a.isParked, !b.isParked else { throw Failure("Wrong foreground tab") }
        desk.close(first)
        desk.synchronize(first)
        guard one.stops == 1, two.stops == 0, desk.current.id == second,
              desk.tabs.map(\.id) == [second] else { throw Failure("Tab close leaked to another link") }
        desk.showFiles()
        guard desk.showingFiles, desk.filePage.address.isEmpty, two.changes.last == true, two.stops == 0 else {
            throw Failure("Opening Files started media or reused a file target")
        }
        desk.showDevices()
        desk.cycle(-1)
        guard desk.current.id == second, two.changes.last == false else { throw Failure("Returning from Files") }
        desk.closeAll()
        guard !b.busy, desk.tabs.isEmpty, one.stops == 1, two.stops == 1 else { throw Failure("Close all") }
        print("Named tabs, idle file picker, hidden window, settings and full screen passed")
    }

    private static func checkWindowIsolation() throws {
        let suite = "HandyWindowCheck." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure("Missing isolated preferences") }
        defer { defaults.removePersistentDomain(forName: suite) }
        let left = Remote(preferences: defaults), right = Remote(preferences: defaults)
        left.address = "left.invalid"
        right.address = "right.invalid"
        let bounds = NSRect(x: 0, y: 0, width: 400, height: 300)
        func makeWindow(_ remote: Remote) -> TestWindow {
            let window = TestWindow(contentRect: bounds, styleMask: [.titled], backing: .buffered, defer: false)
            let content = NSView(frame: bounds)
            window.contentView = content
            content.addSubview(RemoteWindowLink(remote: remote))
            return window
        }
        let a = makeWindow(left), b = makeWindow(right)
        defer { a.contentView = nil; b.contentView = nil }
        guard !a.isVisible, !b.isVisible, left.controllerWindow === a, right.controllerWindow === b else {
            throw Failure("Remote window association")
        }
        let leftBeforeResize = left.inputGeneration
        let rightBeforeResize = right.inputGeneration
        NotificationCenter.default.post(name: NSWindow.willEnterFullScreenNotification, object: a)
        guard left.inputGeneration != leftBeforeResize, right.inputGeneration == rightBeforeResize else {
            throw Failure("A full-screen transition must release only this window's inputs")
        }
        let afterEnter = left.inputGeneration
        NotificationCenter.default.post(name: NSWindow.willExitFullScreenNotification, object: a)
        guard left.inputGeneration != afterEnter, right.inputGeneration == rightBeforeResize else {
            throw Failure("Leaving full screen must not release another controller's inputs")
        }
        defaults.set(["left.invalid", "right.invalid"], forKey: "devices")
        NotificationCenter.default.post(name: NSWindow.didBecomeKeyNotification, object: b)
        guard right.devices.count == 2, right.address == "right.invalid", left.address == "left.invalid" else {
            throw Failure("Updating saved hosts changed the selected target")
        }
        var events = [PCInput]()
        let surface = MacPointerCanvas(width: 800, height: 400) { events.append($0) }
        surface.frame = bounds
        surface.configureKeyboard(command: .control, physical: false, enabled: true, focus: { _ in })
        surface.pasteSource = { nil }
        a.contentView?.addSubview(surface)
        func click(_ owner: TestWindow) throws -> NSEvent {
            guard let event = NSEvent.mouseEvent(with: .leftMouseDown, location: NSPoint(x: 100, y: 200),
                modifierFlags: [], timestamp: 1, windowNumber: owner.windowNumber, context: nil,
                eventNumber: 1, clickCount: 1, pressure: 1) else { throw Failure("Missing local click") }
            return event
        }
        surface.mouseDown(with: try click(b))
        guard events.isEmpty else { throw Failure("Accepted a click belonging to another window") }
        surface.mouseDown(with: try click(a))
        guard events == [.click(200, 100, 1, true)] else { throw Failure("Missing local drag") }
        left.ready = true
        right.ready = true
        let generation = right.inputGeneration
        a.focused = false
        NotificationCenter.default.post(name: NSWindow.didResignKeyNotification, object: a)
        guard !surface.acceptsFirstResponder, events.last == .button(1, false),
              left.ready, right.ready, generation == right.inputGeneration else {
            throw Failure("Focus release affected the wrong desktop")
        }
        NotificationCenter.default.post(name: NSWindow.willCloseNotification, object: a)
        guard !left.ready, right.ready, right.controllerWindow === b, generation == right.inputGeneration else {
            throw Failure("Closing one desktop affected another")
        }
        print("Two hidden controller windows kept independent targets, input, and close lifecycles")
    }

    /// Synthetic NSEvents are passed directly to the hidden button. Never enqueue system input.
    private static func checkKeyboard() throws {
        let bounds = NSRect(x: 0, y: 0, width: 320, height: 90)
        let window = TestWindow(contentRect: bounds, styleMask: [.titled], backing: .buffered, defer: false)
        let parent = NSView(frame: bounds)
        window.contentView = parent
        var inputs = [PCInput]()
        let button = MacKeyboardButton(command: .control, macHost: false) { inputs.append($0) }
        button.frame = NSRect(x: 5, y: 5, width: 184, height: 28)
        parent.addSubview(button)
        let field = NSTextField(frame: NSRect(x: 5, y: 44, width: 240, height: 24))
        parent.addSubview(field)
        window.layoutIfNeeded()
        func key(_ code: UInt16, _ type: NSEvent.EventType = .keyDown,
                 _ flags: NSEvent.ModifierFlags = []) throws -> NSEvent {
            guard let event = NSEvent.keyEvent(with: type, location: .zero, modifierFlags: flags, timestamp: 1,
                windowNumber: window.windowNumber, context: nil, characters: "", charactersIgnoringModifiers: "",
                isARepeat: false, keyCode: code) else { throw Failure("Missing synthetic key") }
            return event
        }
        let copy = try key(8, .keyDown, .command)
        guard !window.isVisible, !button.forwarding, !button.performKeyEquivalent(with: copy),
              inputs.isEmpty else { throw Failure("Unrequested forwarding") }
        button.performClick(nil)
        guard button.forwarding, window.firstResponder === button else { throw Failure("Missing local focus") }
        button.flagsChanged(with: try key(55, .flagsChanged, .command))
        guard button.performKeyEquivalent(with: copy),
              !button.performKeyEquivalent(with: try key(12, .keyDown, .command)) else {
            throw Failure("Local or remote shortcut routed incorrectly")
        }
        button.keyUp(with: try key(8, .keyUp, .command))
        button.flagsChanged(with: try key(55, .flagsChanged))
        guard inputs == PCKeys.chord([17, 67]) else { throw Failure("Command shortcut was not balanced") }
        inputs.removeAll()
        let left = NSEvent.ModifierFlags(rawValue: UInt(NX_DEVICELSHIFTKEYMASK)).union(.shift)
        let both = left.union(NSEvent.ModifierFlags(rawValue: UInt(NX_DEVICERSHIFTKEYMASK)))
        button.flagsChanged(with: try key(56, .flagsChanged, left))
        button.flagsChanged(with: try key(60, .flagsChanged, both))
        button.flagsChanged(with: try key(60, .flagsChanged, left))
        button.keyDown(with: try key(0, .keyDown, left))
        guard window.makeFirstResponder(field), !button.forwarding,
              !button.performKeyEquivalent(with: copy),
              inputs == [.key(298, true), .key(310, true), .key(310, false), .key(286, true),
                         .key(286, false), .key(298, false)] else { throw Failure("Text field or modifier ownership") }
        inputs.removeAll()
        button.performClick(nil)
        // Exercise the actual focused AppKit control. Never post these events
        // to the system or invoke a local Command-Option-Escape equivalent.
        for option: UInt16 in [58, 61] {
            guard let alt = PCKeys.scanCode(option), let escape = PCKeys.scanCode(53) else {
                throw Failure("Option or Escape missing from key map")
            }
            button.flagsChanged(with: try key(option, .flagsChanged, .option))
            button.keyDown(with: try key(53, .keyDown, .option))
            button.keyUp(with: try key(53, .keyUp, .option))
            button.flagsChanged(with: try key(option, .flagsChanged))
            guard button.forwarding, inputs == PCKeys.chord([alt, escape]) else {
                throw Failure("Modified Escape ended forwarding or lost an event")
            }
            inputs.removeAll()
        }
        button.flagsChanged(with: try key(55, .flagsChanged, .command))
        let reserved = try key(53, .keyDown, [.command, .option])
        guard !button.performKeyEquivalent(with: reserved) else { throw Failure("Reserved Escape forwarded") }
        button.flagsChanged(with: try key(55, .flagsChanged))
        guard inputs.isEmpty, button.forwarding else { throw Failure("Local Escape leaked a tap") }
        button.keyDown(with: try key(76))
        button.keyDown(with: try key(53))
        guard !button.forwarding, inputs == [.key(412, true), .key(412, false)] else {
            throw Failure("Escape did not release the keypad")
        }
        inputs.removeAll()
        button.performClick(nil)
        button.flagsChanged(with: try key(62, .flagsChanged, .control))
        window.focused = false
        NotificationCenter.default.post(name: NSWindow.didResignKeyNotification, object: window)
        button.performClick(nil)
        guard !button.forwarding, inputs == [.key(413, true), .key(413, false)] else {
            throw Failure("Unfocused button retained or resumed input")
        }
        window.focused = true
        button.performClick(nil)
        inputs.removeAll()
        button.flagsChanged(with: try key(55, .flagsChanged, .command))
        guard button.performKeyEquivalent(with: copy) else { throw Failure("Shortcut before remapping") }
        button.configure(command: .system, macHost: false) { inputs.append($0) }
        guard !button.forwarding, inputs == PCKeys.chord([17, 67]) else {
            throw Failure("Changed mapping while key held")
        }
        _ = window.makeFirstResponder(nil)
        let automatic = MacKeyboardButton(command: .system, layout: .commandToControl, macHost: false) {
            inputs.append($0)
        }
        automatic.focusOnEntry = { true }
        automatic.frame = button.frame
        button.removeFromSuperview()
        parent.addSubview(automatic)
        RunLoop.main.run(until: Date().addingTimeInterval(0.06))
        guard automatic.forwarding, window.firstResponder === automatic else {
            throw Failure("Keyboard-only link did not acquire its window")
        }
        inputs.removeAll()
        automatic.flagsChanged(with: try key(54, .flagsChanged, .command))
        guard automatic.performKeyEquivalent(with: copy) else { throw Failure("Control-only custom mapping") }
        automatic.flagsChanged(with: try key(54, .flagsChanged, []))
        guard inputs == PCKeys.chord([0x19d, 0x12e]) else { throw Failure("Custom right Cmd lost its side") }
        inputs.removeAll()
        for (code, flags): (UInt16, NSEvent.ModifierFlags) in [
            (43, .command), (17, .command), (3, [.control, .command]),
            (33, [.shift, .command]), (30, [.shift, .command])
        ] {
            automatic.flagsChanged(with: try key(55, .flagsChanged, .command))
            guard !automatic.performKeyEquivalent(with: try key(code, .keyDown, flags)) else {
                throw Failure("Handy shortcut was forwarded to the remote keyboard")
            }
            automatic.flagsChanged(with: try key(55, .flagsChanged, []))
            guard inputs.isEmpty else { throw Failure("Local shortcut leaked a lone modifier") }
        }
        automatic.flagsChanged(with: try key(55, .flagsChanged, .command))
        automatic.flagsChanged(with: try key(55, .flagsChanged, []))
        guard inputs == PCKeys.chord([0x11d]) else { throw Failure("Lone mapped Cmd did not survive") }
        automatic.stopForwarding()
        print("Focused keyboard passed deliberate start, shortcut, both shifts, text field, both Option-Escape chords, reserved and bare Escape, and focus loss")
    }

    private static func checkPointer() throws {
        let frame = NSRect(x: 0, y: 0, width: 400, height: 300)
        let window = TestWindow(contentRect: frame, styleMask: [.titled], backing: .buffered, defer: false)
        var inputs = [PCInput]()
        let canvas = MacPointerCanvas(width: 800, height: 400) { inputs.append($0) }
        window.contentView = canvas
        window.layoutIfNeeded()
        guard !window.isVisible, canvas.bounds == frame else { throw Failure("Invalid hidden pointer fixture") }
        func mouse(_ type: NSEvent.EventType, y: CGFloat = 200) throws -> NSEvent {
            guard let e = NSEvent.mouseEvent(with: type, location: CGPoint(x: 100, y: y), modifierFlags: [],
                timestamp: 1, windowNumber: window.windowNumber, context: nil, eventNumber: 1, clickCount: 1,
                pressure: 1) else { throw Failure("Missing mouse event") }
            return e
        }
        func local(_ event: CGEvent?) throws -> NSEvent {
            guard let event else { throw Failure("Missing synthetic event") }
            event.location = .zero
            guard let zero = NSEvent(cgEvent: event) else { throw Failure("Missing event origin") }
            event.location = CGPoint(x: 100, y: zero.locationInWindow.y - 200)
            guard let result = NSEvent(cgEvent: event) else { throw Failure("Missing local event") }
            return result
        }
        canvas.mouseDown(with: try mouse(.leftMouseDown, y: 20))
        canvas.mouseDragged(with: try mouse(.leftMouseDragged))
        canvas.mouseUp(with: try mouse(.leftMouseUp))
        canvas.mouseMoved(with: try mouse(.mouseMoved))
        canvas.mouseDown(with: try mouse(.leftMouseDown))
        canvas.mouseDragged(with: try mouse(.leftMouseDragged, y: 180))
        canvas.mouseUp(with: try mouse(.leftMouseUp, y: 20))
        canvas.rightMouseDown(with: try mouse(.rightMouseDown))
        canvas.rightMouseUp(with: try mouse(.rightMouseUp))
        canvas.otherMouseDown(with: try local(CGEvent(mouseEventSource: nil, mouseType: .otherMouseDown,
                                                     mouseCursorPosition: .zero, mouseButton: .center)))
        canvas.otherMouseUp(with: try local(CGEvent(mouseEventSource: nil, mouseType: .otherMouseUp,
                                                   mouseCursorPosition: .zero, mouseButton: .center)))
        guard inputs == [.move(200, 100), .click(200, 100, 1, true), .move(200, 140), .button(1, false),
                         .click(200, 100, 3, true), .click(200, 100, 3, false),
                         .click(200, 100, 2, true), .click(200, 100, 2, false)] else {
            throw Failure("Unexpected pointer events: \(inputs)")
        }
        inputs.removeAll()
        canvas.quickRight = true
        canvas.rightMouseDown(with: try mouse(.rightMouseDown))
        guard inputs == [.click(200, 100, 3, true), .click(200, 100, 3, false)] else {
            throw Failure("Quick right needs both transitions on down")
        }
        inputs.removeAll()
        canvas.quickRight = false
        canvas.rightMouseDragged(with: try mouse(.rightMouseDragged, y: 180))
        canvas.rightMouseUp(with: try mouse(.rightMouseUp))
        guard inputs.isEmpty else { throw Failure("Quick mode emitted a late up or drag") }
        canvas.rightMouseDown(with: try mouse(.rightMouseDown))
        canvas.quickRight = true
        canvas.rightMouseDragged(with: try mouse(.rightMouseDragged, y: 180))
        canvas.rightMouseUp(with: try mouse(.rightMouseUp, y: 180))
        guard inputs == [.click(200, 100, 3, true), .move(200, 140), .click(200, 140, 3, false)] else {
            throw Failure("Normal right drag changed mid-contact")
        }
        inputs.removeAll()
        for _ in 0..<2 {
            canvas.scrollWheel(with: try local(CGEvent(scrollWheelEvent2Source: nil, units: .pixel,
                                                       wheelCount: 2, wheel1: -12, wheel2: 0, wheel3: 0)))
        }
        let line = try local(CGEvent(scrollWheelEvent2Source: nil, units: .line, wheelCount: 2,
                                     wheel1: 0, wheel2: -1, wheel3: 0))
        canvas.scrollWheel(with: line)
        canvas.mouseDown(with: try mouse(.leftMouseDown))
        window.focused = false
        NotificationCenter.default.post(name: NSWindow.didResignKeyNotification, object: window)
        canvas.mouseUp(with: try mouse(.leftMouseUp))
        canvas.rightMouseDown(with: try mouse(.rightMouseDown))
        canvas.scrollWheel(with: line)
        canvas.cancel()
        guard inputs == [.scrollAt(x: 200, y: 100, vertical: -120, horizontal: 0),
                         .scrollAt(x: 200, y: 100, vertical: 0, horizontal: 120),
                         .click(200, 100, 1, true), .button(1, false)] else {
            throw Failure("Unexpected wheel or focus events: \(inputs)")
        }
        print("Local mouse buttons, hover, drag, focus and both wheel sources passed")
    }

    /// A hidden synthetic remote desktop. Events stay in this process and end at an array.
    private static func checkKeyboardEditor() throws {
        var state = MacKeyState()
        for (wire, family, side) in [(91, CGEventFlags.maskCommand, NX_DEVICELCMDKEYMASK),
                                     (92, .maskCommand, NX_DEVICERCMDKEYMASK),
                                     (0x19d, .maskControl, NX_DEVICERCTLKEYMASK),
                                     (0x136, .maskShift, NX_DEVICERSHIFTKEYMASK),
                                     (0x1b8, .maskAlternate, NX_DEVICERALTKEYMASK)] {
            _ = state.apply(code: wire, down: true)
            let flags = MacKeyboardButton.remoteFlags(state.modifiers)
            guard flags == CGEventFlags(rawValue: family.rawValue | UInt64(side)) else {
                throw Failure("Quartz lost the side of a Windows modifier")
            }
            _ = state.apply(code: wire, down: false)
            guard MacKeyboardButton.remoteFlags(state.modifiers).isEmpty else { throw Failure("Sticky modifier") }
        }
        try checkRemoteArrowEvents()
        try checkShortcutEvents()
        try checkPhysicalKeyEditor()
    }

    private static func checkRemoteArrowEvents() throws {
        var state = MacKeyState()
        // Physical Set 1 arrows and the on-screen keyboard's VK fallback must
        // have identical flags, including key-up. Never post these test events.
        let arrowFlags: CGEventFlags = [.maskNumericPad, .maskSecondaryFn]
        let directions: [(Int, Int, UInt16)] = [(0x1cb, 37, 123), (0x1cd, 39, 124),
                                                (0x1d0, 40, 125), (0x1c8, 38, 126)]
        for (ctrl, side) in [(0x11d, NX_DEVICELCTLKEYMASK), (17, NX_DEVICELCTLKEYMASK),
                             (0x19d, NX_DEVICERCTLKEYMASK)] {
            let held = CGEventFlags(rawValue: CGEventFlags.maskControl.rawValue | UInt64(side))
            guard let press = state.apply(code: ctrl, down: true),
                  MacKeyboardButton.remoteKeyEvent(press)?.flags == held
            else { throw Failure("Control state changed before desktop navigation") }
            for (scan, vk, key) in directions {
                for code in [scan, vk] {
                    for down in [true, false] {
                        guard let change = state.apply(code: code, down: down), change.key == key,
                              let event = MacKeyboardButton.remoteKeyEvent(change)
                        else { throw Failure("Missing remote arrow transition") }
                        guard event.type == (down ? .keyDown : .keyUp), event.flags == held.union(arrowFlags),
                              event.getIntegerValueField(.keyboardEventKeycode) == Int64(key),
                              MacKeyboardButton.remoteFlags(state.modifiers) == held else {
                            throw Failure("Desktop navigation lost arrow flags or changed pointer flags")
                        }
                    }
                }
            }
            guard let lift = state.apply(code: ctrl, down: false),
                  MacKeyboardButton.remoteKeyEvent(lift)?.flags.isEmpty == true,
                  state.release().isEmpty else { throw Failure("Control remained held after desktop navigation") }
            _ = state.apply(code: ctrl, down: true)
            _ = state.apply(code: 37, down: true)
            let ups = state.release().compactMap { MacKeyboardButton.remoteKeyEvent($0) }
            // Quartz represents a modifier release as flagsChanged with the
            // corresponding family and side cleared, unlike a normal arrow.
            guard ups.count == 2, ups[0].type == .keyUp,
                  ups[0].getIntegerValueField(.keyboardEventKeycode) == 123,
                  ups[0].flags == held.union(arrowFlags), ups[1].type == .flagsChanged,
                  ups[1].getIntegerValueField(.keyboardEventKeycode) == Int64(press.key),
                  ups[1].flags.isEmpty, state.modifiers.isEmpty else {
                throw Failure("Focus loss left a held arrow or modifier")
            }
        }
        let ordinary = MacInputBoundary(keyWindow: true, allowsHandy: true)
        let hidden = MacInputBoundary(keyWindow: true)
        guard !ordinary.blocksKeyboard, !ordinary.blocksPointer,
              !ordinary.blocksTarget(isHandyWindow: true),
              hidden.blocksKeyboard, hidden.blocksTarget(isHandyWindow: true),
              !hidden.blocksTarget(isHandyWindow: false),
              !MacInputBoundary().blocksKeyboard else {
            throw Failure("Handy keyboard, mouse and scroll access must follow the shared window")
        }
        for prompt in [MacInputBoundary(primaryReview: true, allowsHandy: true),
                       MacInputBoundary(companion: .review(UUID(), "Local", "Test"), allowsHandy: true)] {
            guard prompt.blocksKeyboard, prompt.blocksTarget(isHandyWindow: true),
                  prompt.blocksTarget(isHandyWindow: false) else {
                throw Failure("Pairing review cannot be operated through a shared desktop")
            }
        }
        print("Control + four arrows, full Handy input and local-only approval passed")
    }

    private static func checkShortcutEvents() throws {
        var state = MacKeyState()
        // Windows RC 13 sends physical Win+Space and Win+Tab. Inspect disposable
        // Quartz events only. This check must never send a shortcut to the OS.
        for (win, command, side) in [(91, UInt16(55), NX_DEVICELCMDKEYMASK), (92, 54, NX_DEVICERCMDKEYMASK)] {
            let held = CGEventFlags(rawValue: CGEventFlags.maskCommand.rawValue | UInt64(side))
            for (wire, key) in [(0x139, UInt16(49)), (0x10f, 48), (32, 49), (9, 48)] {
                for (code, down, virtualKey, flags) in [(win, true, command, held), (wire, true, key, held),
                                                        (wire, false, key, held), (win, false, command, [])] {
                    guard let change = state.apply(code: code, down: down),
                          let event = MacKeyboardButton.remoteKeyEvent(change)
                    else { throw Failure("Missing Windows shortcut transition") }
                    guard change.down == down, event.flags == flags,
                          event.getIntegerValueField(.keyboardEventKeycode) == Int64(virtualKey) else {
                        throw Failure("Windows shortcut position or side changed")
                    }
                }
                guard state.release().isEmpty else { throw Failure("Windows shortcut retained a key") }
            }
        }
        print("Windows RC 13 left/right Win with physical Space and Tab passed, no Quartz posting")
    }

    private static func checkPhysicalKeyEditor() throws {
        // Construct private Quartz events only. Nothing is posted to the system.
        var receiver = MacKeyState()
        for key in PCKeys.keypad {
            guard let wire = PCKeys.scanCode(key),
                  let transition = receiver.apply(code: wire, down: true),
                  let event = MacKeyboardButton.remoteKeyEvent(transition),
                  event.flags.contains(.maskNumericPad), !event.flags.contains(.maskSecondaryFn),
                  event.getIntegerValueField(.keyboardEventKeycode) == Int64(key),
                  let released = receiver.apply(code: wire, down: false),
                  MacKeyboardButton.remoteKeyEvent(released)?.flags.contains(.maskNumericPad) == true
            else { throw Failure("Keypad Quartz event flags") }
        }
        guard !MacKeyboardButton.remoteFlags([], key: 18).contains(.maskNumericPad),
              MacKeyboardButton.remoteFlags([], key: 123).contains(.maskSecondaryFn),
              let lock = receiver.apply(code: 0x13a, down: true),
              MacKeyboardButton.remoteKeyEvent(lock) == nil,
              let letter = receiver.apply(code: 0x11e, down: true),
              MacKeyboardButton.remoteKeyEvent(letter)?.flags.contains(.maskAlphaShift) == true
        else { throw Failure("Keypad flags leaked to ordinary key or local Caps Lock") }
        _ = receiver.release()
        let keys = PhysicalKeyEditor.groups.flatMap { $0.1 }
        let supported = (UInt16(0)...127).filter(PCKeyLayout.supports)
        let live = ShortcutKeyPage.modifiers(right: false) + ShortcutKeyPage.modifiers(right: true)
            + ShortcutKeyPage.allCases.flatMap(\.panelKeys)
        guard supported.count == 104, live.sorted() == supported,
              (PCKeyLayout.modifiers + ShortcutKeyPage.allCases.flatMap(\.keys)).sorted() == supported,
              Set(live.map(ShortcutKeyPage.identifier)).count == 104,
              ShortcutKeyPage.navigation.panelKeys.prefix(5).map(ShortcutKeyPage.identifier) == [27, 9, 13, 8, 46],
              ShortcutKeyPage.identifier(56) == 16 else { throw Failure("Live keyboard positions") }
        for target in SavedShortcut.Target.allCases {
            var unavailable = Set<UInt16>()
            for position in live {
                let item = SavedShortcut(target: target, keys: [position])
                guard item.available(legacyMac: false), !item.summary.hasPrefix("键 "),
                      let events = item.events(mac: target == .mac), events.count == 2,
                      case let .key(code, true) = events[0], PCKeys.macKey(code) == position,
                      events[1] == .key(code, false) else { throw Failure("Live key did not round trip") }
                if target == .mac && !item.available(legacyMac: true) { unavailable.insert(position) }
            }
            if target == .mac && unavailable != [57, 71, 105, 107, 110, 113, 114] {
                throw Failure("Incorrect legacy keyboard availability")
            }
        }
        guard Set(keys) == Set(supported), Set(keys).count == keys.count,
              PhysicalKeyEditor.name(54, windows: true) == "右 Win", PhysicalKeyEditor.name(59, windows: true) == "左 Ctrl",
              PhysicalKeyEditor.name(60, windows: false) == "右 Shift" else { throw Failure("Key picker coverage") }
        let suite = "HandyKeyMapCheck-" + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: suite) else { throw Failure("Keymap preferences") }
        defer { prefs.removePersistentDomain(forName: suite) }
        let setting = AppStorage(wrappedValue: PCKeyLayout(), "windows", store: prefs)
        var layout = PCKeyLayout()
        layout[62] = 54
        layout[60] = 53
        layout[8] = 9
        setting.wrappedValue = layout
        let reopened = AppStorage(wrappedValue: PCKeyLayout(), "windows", store: prefs)
        let other = AppStorage(wrappedValue: PCKeyLayout(), "mac", store: prefs)
        guard reopened.wrappedValue == layout, other.wrappedValue.changed.isEmpty else {
            throw Failure("Per-platform keyboard preferences")
        }
        for target in [PhysicalKeyEditor.Destination.windows, .mac] {
            var writes = 0
            let editor = PhysicalKeyEditor(destination: target, draft: layout) { _ in writes += 1 }
            let screen = NSHostingView(rootView: editor)
            let window = TestWindow(contentRect: NSRect(x: 0, y: 0, width: 510, height: 520),
                                    styleMask: [.titled], backing: .buffered, defer: false)
            window.contentView = screen
            window.layoutIfNeeded()
            RunLoop.main.run(until: Date().addingTimeInterval(0.08))
            guard !window.isVisible, writes == 0, screen.fittingSize.width <= 510,
                  screen.fittingSize.height <= 520 else { throw Failure("Key picker sheet") }
            window.contentView = nil
        }
        setting.wrappedValue = PCKeyLayout()
        guard AppStorage(wrappedValue: PCKeyLayout(), "windows", store: prefs).wrappedValue.changed.isEmpty
        else { throw Failure("Restoring keyboard defaults") }
        print("Physical key menus, platform isolation, persistence and restore passed")
    }

    private static func checkCanvasKeyboard() throws {
        let bounds = NSRect(x: 0, y: 0, width: 420, height: 320)
        let window = TestWindow(contentRect: bounds, styleMask: [.titled], backing: .buffered, defer: false)
        let root = NSView(frame: bounds)
        window.contentView = root
        defer { window.contentView = nil }
        var inputs = [PCInput]()
        let canvas = MacPointerCanvas(width: 800, height: 400) { inputs.append($0) }
        canvas.frame = NSRect(x: 0, y: 0, width: 400, height: 300)
        root.addSubview(canvas)
        let field = NSTextField(frame: NSRect(x: 0, y: 301, width: 220, height: 18))
        root.addSubview(field)
        window.layoutIfNeeded()
        let none = NSRange(location: NSNotFound, length: 0)
        func keyboard(_ physical: Bool = false, enabled: Bool = true) {
            canvas.configureKeyboard(command: .control, physical: physical, enabled: enabled, focus: { _ in })
        }
        func click(_ count: Int = 1, y: CGFloat = 200) throws {
            for type in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
                guard let event = NSEvent.mouseEvent(with: type, location: NSPoint(x: 100, y: y),
                    modifierFlags: [], timestamp: 1, windowNumber: window.windowNumber, context: nil,
                    eventNumber: count, clickCount: count, pressure: 1) else { throw Failure("Missing click") }
                if type == .leftMouseDown { canvas.mouseDown(with: event) }
                else { canvas.mouseUp(with: event) }
            }
        }
        func key(_ code: UInt16, _ flags: NSEvent.ModifierFlags = [],
                 _ type: NSEvent.EventType = .keyDown) throws -> NSEvent {
            guard let e = NSEvent.keyEvent(with: type, location: .zero, modifierFlags: flags,
                timestamp: 1, windowNumber: window.windowNumber, context: nil, characters: "",
                charactersIgnoringModifiers: "", isARepeat: false, keyCode: code) else { throw Failure("Key") }
            return e
        }
        func expect(_ values: [PCInput], _ label: String) throws {
            guard inputs == values else { throw Failure("Canvas " + label) }
            inputs.removeAll()
        }
        var pasteReads = 0
        let localText = "  Mac 复制的文本🙂\r\n\tCafe\u{301}"
        canvas.pasteSource = { pasteReads += 1; return localText }
        keyboard()
        guard !canvas.performKeyEquivalent(with: try key(9, .command)), pasteReads == 0 else {
            throw Failure("Paste before focus")
        }
        canvas.insertText("ignored", replacementRange: none)
        try click(y: 20)
        guard !canvas.acceptsFirstResponder, !window.isVisible else { throw Failure("Automatic focus") }
        try expect([], "inactive")
        try click()
        try click(2)
        let pair: [PCInput] = [.click(200, 100, 1, true), .click(200, 100, 1, false)]
        try expect(pair + pair, "first and double clicks")
        guard window.firstResponder === canvas else { throw Failure("No keyboard focus") }
        canvas.insertText("a", replacementRange: none)
        canvas.setMarkedText("zhong", selectedRange: NSRange(location: 5, length: 0), replacementRange: none)
        guard canvas.hasMarkedText(), canvas.markedRange().length == 5, canvas.selectedRange().location == 5,
              !canvas.firstRect(forCharacterRange: none, actualRange: nil).isEmpty else {
            throw Failure("IME candidate anchor")
        }
        canvas.flagsChanged(with: try key(57, .capsLock, .flagsChanged))
        canvas.flagsChanged(with: try key(57, [], .flagsChanged))
        try expect([.text("a")], "no provisional text or Caps Lock during local composition")
        canvas.insertText(NSAttributedString(string: "中🙂"), replacementRange: none)
        canvas.unmarkText()
        guard !canvas.hasMarkedText() else { throw Failure("Composition was retained") }
        try expect([.text("中🙂")], "single IME commit")
        canvas.quickRight = true
        guard let secondary = NSEvent.mouseEvent(with: .leftMouseDown, location: CGPoint(x: 100, y: 200),
            modifierFlags: [.control], timestamp: 1, windowNumber: window.windowNumber, context: nil,
            eventNumber: 1, clickCount: 1, pressure: 1),
            let release = NSEvent.mouseEvent(with: .leftMouseUp, location: CGPoint(x: 100, y: 200),
            modifierFlags: [], timestamp: 1.2, windowNumber: window.windowNumber, context: nil,
            eventNumber: 2, clickCount: 1, pressure: 1) else { throw Failure("Missing control click") }
        canvas.flagsChanged(with: try key(59, .control, .flagsChanged))
        canvas.mouseDown(with: secondary)
        canvas.flagsChanged(with: try key(59, [], .flagsChanged))
        canvas.mouseUp(with: release)
        try expect([.click(200, 100, 3, true), .click(200, 100, 3, false)], "quick control click")
        canvas.quickRight = false
        for (local, remote) in [(36, 0x11c), (51, 0x10e), (123, 0x1cb), (53, 0x101)] {
            canvas.keyDown(with: try key(UInt16(local)))
            canvas.keyUp(with: try key(UInt16(local), [], .keyUp))
            try expect([.key(remote, true), .key(remote, false)], "editing key")
        }
        canvas.flagsChanged(with: try key(55, .command, .flagsChanged))
        guard canvas.performKeyEquivalent(with: try key(8, .command)),
              !canvas.performKeyEquivalent(with: try key(12, .command)) else { throw Failure("Shortcut routing") }
        canvas.flagsChanged(with: try key(55, [], .flagsChanged))
        try expect(PCKeys.chord([17, 67]), "balanced copy")
        canvas.flagsChanged(with: try key(55, .command, .flagsChanged))
        guard canvas.performKeyEquivalent(with: try key(9, .command)) else { throw Failure("Paste routing") }
        canvas.flagsChanged(with: try key(55, [], .flagsChanged))
        try expect([.text(localText)], "local paste")
        var reply: ((Bool) -> Void)?
        canvas.desktopPaste = { reply = $0; return true }
        canvas.desktopIsMac = false
        for (code, native) in [(8, 67), (7, 88)] {
            guard canvas.performKeyEquivalent(with: try key(UInt16(code), .command)) else {
                throw Failure("Windows editing shortcut")
            }
            try expect(PCKeys.chord([17, native]), "Windows editing uses Control")
        }
        canvas.keyDown(with: try key(9, .control))
        try expect([], "Control V waits for the current copy")
        reply?(true)
        try expect(PCKeys.chord([17, 86]), "Control V after acknowledgment")
        reply = nil
        guard canvas.performKeyEquivalent(with: try key(9, .command)) else { throw Failure("Windows paste") }
        try expect([], "waiting for clipboard receipt")
        reply?(true)
        try expect(PCKeys.chord([17, 86]), "native Windows paste after acknowledgment")
        reply?(true)
        try expect([], "duplicate receipt")
        canvas.desktopIsMac = true
        guard canvas.performKeyEquivalent(with: try key(9, .command)) else { throw Failure("Mac paste") }
        reply?(true)
        try expect(PCKeys.chord([91, 86]), "native Mac paste")
        guard canvas.performKeyEquivalent(with: try key(9, .command)) else { throw Failure("Pending paste") }
        reply?(false)
        try expect([], "failed sync cannot paste")
        guard canvas.performKeyEquivalent(with: try key(9, .command)) else { throw Failure("Late paste") }
        canvas.releaseTyping()
        reply?(true)
        try expect([], "no stale paste after input release")
        canvas.desktopPaste = nil
        canvas.desktopIsMac = nil
        canvas.keyDown(with: try key(9, .control))
        canvas.keyUp(with: try key(9, .control, .keyUp))
        canvas.flagsChanged(with: try key(59, [], .flagsChanged))
        try expect(PCKeys.chord([0x11d, 0x12f]), "host paste")
        guard pasteReads == 1 else { throw Failure("Unexpected clipboard access") }
        canvas.pasteSource = { pasteReads += 1; return nil }
        canvas.keyDown(with: try key(9, .command))
        try expect([], "empty clipboard must not use remote data")
        canvas.pasteSource = { pasteReads += 1; return String(repeating: "a", count: 65537) }
        canvas.keyDown(with: try key(9, .command))
        try expect([], "oversize clipboard")
        canvas.keyDown(with: try key(40, [.command, .option]))
        canvas.keyDown(with: try key(0))
        canvas.keyUp(with: try key(0, [], .keyUp))
        canvas.insertText("a", replacementRange: none)
        try expect([.key(0x11e, true), .key(0x11e, false), .text("a")], "one physical key")
        canvas.keyDown(with: try key(40, [.command, .option]))
        canvas.keyDown(with: try key(40, [.command, .option]))
        canvas.setMarkedText("ni", selectedRange: NSRange(location: 2, length: 0), replacementRange: none)
        guard window.makeFirstResponder(field) else { throw Failure("Cannot focus another view") }
        canvas.insertText("ignored", replacementRange: none)
        guard !canvas.hasMarkedText() else { throw Failure("Preedit retained on blur") }
        guard !canvas.performKeyEquivalent(with: try key(9, .command)), pasteReads == 3 else {
            throw Failure("Paste after blur")
        }
        try expect([], "no commit after blur")
        keyboard(true)
        try click()
        canvas.keyDown(with: try key(9, .command))
        canvas.flagsChanged(with: try key(55, [], .flagsChanged))
        guard pasteReads == 3 else { throw Failure("Raw mode accessed clipboard") }
        try expect(pair + PCKeys.chord([17, 86]), "raw paste")
        for flags: NSEvent.ModifierFlags in [.capsLock, .capsLock, [], []] {
            canvas.flagsChanged(with: try key(57, flags, .flagsChanged))
        }
        try expect(PCKeys.chord([0x13a]) + PCKeys.chord([0x13a]), "same Caps Lock state twice")
        for code: UInt16 in [18, 83, 36, 76] { canvas.keyDown(with: try key(code)) }
        for code: UInt16 in [76, 36, 83, 18] { canvas.keyUp(with: try key(code, [], .keyUp)) }
        try expect(PCKeys.chord([0x102, 0x14f, 0x11c, 0x19c]), "independent main and keypad positions")
        try click()
        canvas.keyDown(with: try key(0))
        keyboard(true, enabled: false)
        try expect(pair + [.key(0x11e, true), .key(0x11e, false)], "release on input revocation")
        canvas.insertText("ignored", replacementRange: none)
        keyboard()
        try click()
        guard canvas.performKeyEquivalent(with: try key(47, .command)) else { throw Failure("Local exit") }
        canvas.insertText("ignored", replacementRange: none)
        try expect(pair, "local exit")
        canvas.configureKeyboard(command: .system, physical: true, enabled: true, focus: { _ in })
        guard window.makeFirstResponder(field) else { throw Failure("Missing local field") }
        canvas.focusKeyboard()
        guard window.firstResponder !== canvas else { throw Failure("Keyboard stole local text focus") }
        _ = window.makeFirstResponder(nil)
        canvas.focusKeyboard()
        guard window.firstResponder === canvas, canvas.acceptsFirstResponder else {
            throw Failure("No keyboard after connecting to Windows")
        }
        canvas.keyDown(with: try key(0))
        canvas.keyUp(with: try key(0, [], .keyUp))
        try expect(PCKeys.chord([0x11e]), "Windows physical A without a click")
        canvas.flagsChanged(with: try key(55, .command, .flagsChanged))
        guard canvas.performKeyEquivalent(with: try key(15, .command)) else { throw Failure("No Win+R") }
        canvas.flagsChanged(with: try key(55, [], .flagsChanged))
        try expect(PCKeys.chord([91, 0x113]), "Win+R")
        canvas.flagsChanged(with: try key(54, .command, .flagsChanged))
        canvas.flagsChanged(with: try key(54, [], .flagsChanged))
        try expect(PCKeys.chord([92]), "standalone right Win")
        canvas.flagsChanged(with: try key(55, .command, .flagsChanged))
        guard !canvas.performKeyEquivalent(with: try key(12, .command)) else { throw Failure("Local quit") }
        canvas.flagsChanged(with: try key(55, [], .flagsChanged))
        try expect([], "do not open Start on local shortcuts")
        for (code, flags): (UInt16, NSEvent.ModifierFlags) in [
            (3, [.control, .command]), (43, .command), (17, .command),
            (33, [.shift, .command]), (30, [.shift, .command])
        ] {
            canvas.flagsChanged(with: try key(55, .command, .flagsChanged))
            guard !canvas.performKeyEquivalent(with: try key(code, flags)) else {
                throw Failure("Handy shortcut was intercepted by canvas")
            }
            canvas.flagsChanged(with: try key(55, [], .flagsChanged))
            try expect([], "Handy menu shortcuts do not open Start")
        }
        canvas.flagsChanged(with: try key(62, .control, .flagsChanged))
        canvas.keyDown(with: try key(8, .control))
        canvas.keyUp(with: try key(8, .control, .keyUp))
        canvas.flagsChanged(with: try key(62, [], .flagsChanged))
        try expect(PCKeys.chord([0x19d, 0x12e]), "right Control+C")
        canvas.flagsChanged(with: try key(61, .option, .flagsChanged))
        canvas.keyDown(with: try key(123, .option))
        canvas.keyUp(with: try key(123, .option, .keyUp))
        canvas.flagsChanged(with: try key(61, [], .flagsChanged))
        try expect(PCKeys.chord([0x1b8, 0x1cb]), "right Alt+Left")
        var overlap = PCKeyLayout()
        overlap[62] = 54
        canvas.configureKeyboard(command: .system, layout: overlap, physical: true, enabled: true, focus: { _ in })
        for ctrlFirst in [true, false] {
            for liftCtrlFirst in [true, false] {
                canvas.flagsChanged(with: try key(ctrlFirst ? 62 : 54, ctrlFirst ? .control : .command, .flagsChanged))
                canvas.flagsChanged(with: try key(ctrlFirst ? 54 : 62, [.command, .control], .flagsChanged))
                try expect([.key(92, true)], "right Ctrl and Cmd share one Win down")
                canvas.flagsChanged(with: try key(liftCtrlFirst ? 62 : 54, liftCtrlFirst ? .command : .control, .flagsChanged))
                try expect([], "first of two sources must not release right Win")
                canvas.flagsChanged(with: try key(liftCtrlFirst ? 54 : 62, [], .flagsChanged))
                try expect([.key(92, false)], "last source releases right Win")
            }
        }
        canvas.flagsChanged(with: try key(54, .command, .flagsChanged))
        canvas.flagsChanged(with: try key(62, [.command, .control], .flagsChanged))
        canvas.flagsChanged(with: try key(62, .command, .flagsChanged))
        try expect([.key(92, true)], "mapped right Cmd still held before changing layouts")
        canvas.configureKeyboard(command: .system, physical: true, enabled: true, focus: { _ in })
        canvas.flagsChanged(with: try key(54, [], .flagsChanged))
        try expect([.key(92, false)], "layout change releases a shared key exactly once")
        canvas.keyDown(with: try key(0))
        canvas.setFrameSize(NSSize(width: 401, height: 299))
        try expect(PCKeys.chord([0x11e]), "resize releases held keys")
        canvas.keyDown(with: try key(0))
        keyboard(false)
        canvas.insertText("中文", replacementRange: none)
        try expect(PCKeys.chord([0x11e]) + [.text("中文")], "preserve focus across resize and keyboard changes")
        canvas.cancel()
        canvas.insertText("ignored", replacementRange: none)
        try expect([], "no input after focus loss")
        print("Canvas keyboard, Windows modifiers, IME, resize, focus and release passed")
    }

    private static func checkMouseButtons() throws {
        // Inspect the actual events used by the receiver without posting them.
        var mouse = MacPointerButtons()
        let point = CGPoint(x: 50, y: 32)
        var numbers = Set<Int64>()
        for (button, quartz, press, release, drag) in [
            (3, CGMouseButton.right, CGEventType.rightMouseDown, CGEventType.rightMouseUp, CGEventType.rightMouseDragged),
            (2, .center, .otherMouseDown, .otherMouseUp, .otherMouseDragged),
            (1, .left, .leftMouseDown, .leftMouseUp, .leftMouseDragged)
        ] {
            guard let down = mouse.change(button, true, at: point),
                  mouse.change(button, true, at: point) == nil,
                  let move = mouse.move(to: CGPoint(x: 98, y: 50)),
                  let up = mouse.change(button, false, at: point),
                  mouse.change(button, false, at: point) == nil,
                  down.type == press, up.type == release, move.type == drag,
                  mouse.pressed.isEmpty else { throw Failure("Incorrect button or duplicate edge") }
            let number = down.getIntegerValueField(.mouseEventNumber)
            guard number > 0, numbers.insert(number).inserted else { throw Failure("Reused click number") }
            for edge in [down, up] {
                guard edge.getIntegerValueField(.mouseEventButtonNumber) == Int64(quartz.rawValue),
                      edge.getIntegerValueField(.mouseEventNumber) == number,
                      edge.location == point, let event = NSEvent(cgEvent: edge),
                      event.buttonNumber == Int(quartz.rawValue), event.clickCount == 1
                else { throw Failure("Inconsistent Quartz and AppKit button pair") }
            }
            guard move.getIntegerValueField(.mouseEventButtonNumber) == Int64(quartz.rawValue),
                  move.getIntegerValueField(.mouseEventNumber) == number else { throw Failure("Wrong drag owner") }
        }
        guard mouse.change(4, true, at: point) == nil, mouse.move(to: point)?.type == .mouseMoved,
              mouse.change(3, true, at: point) != nil, mouse.change(1, true, at: point) != nil,
              mouse.pressed == [1, 3] else { throw Failure("Unexpected pointer owner") }
        for button in mouse.pressed {
            guard mouse.change(button, false, at: point) != nil else { throw Failure("Missing disconnect release") }
        }
        guard mouse.pressed.isEmpty else { throw Failure("Pointer left down") }
        // Use a deterministic local clock. These events are inspected, never posted.
        func tap(_ t: TimeInterval, _ expected: Int, dx: CGFloat = 0, window: Int = 7,
                 epoch: UInt64 = 1, interval: TimeInterval = 0.5, drag: Bool = false) throws {
            let location = CGPoint(x: point.x + dx, y: point.y)
            let context = MacPointerButtons.Context(time: t, interval: interval, window: window, epoch: epoch)
            guard let down = mouse.change(1, true, at: location, context: context) else { throw Failure("Missing click down") }
            if drag {
                _ = mouse.move(to: CGPoint(x: 99, y: 32))
                _ = mouse.move(to: location)
            }
            guard let up = mouse.change(1, false, at: location) else { throw Failure("Missing click up") }
            let number = down.getIntegerValueField(.mouseEventNumber)
            guard numbers.insert(number).inserted, mouse.pressed.isEmpty else { throw Failure("Click identity reused") }
            for edge in [down, up] {
                guard edge.getIntegerValueField(.mouseEventNumber) == number,
                      edge.getIntegerValueField(.mouseEventClickState) == Int64(expected),
                      NSEvent(cgEvent: edge)?.clickCount == expected else { throw Failure("Wrong desktop click count") }
            }
        }
        try tap(1, 1)
        _ = mouse.move(to: CGPoint(x: 51, y: 32))
        try tap(1.2, 2, dx: 1)
        try tap(1.4, 3)
        try tap(2, 1)
        try tap(2.1, 1, dx: 5)
        try tap(2.2, 1)
        try tap(2.3, 1, window: 8)
        try tap(2.4, 1, window: 8, epoch: 2)
        try tap(2.6, 1, window: 8, epoch: 2, interval: 0.1)
        try tap(3.5, 1, drag: true)
        try tap(3.6, 1)
        mouse.cancelClicks()
        try tap(3.7, 1)
        _ = mouse.change(3, true, at: point)
        _ = mouse.change(3, false, at: point)
        try tap(3.8, 1)
        _ = mouse.move(to: .zero)
        _ = mouse.move(to: point)
        try tap(3.9, 1)
        try tap(5, 1)
        try tap(5.1, 2, dx: 4)
        try tap(5.2, 1, dx: 6) // The first anchor does not walk with jitter.
        try tap(5.3, 1, dx: 6, interval: 0)
        try tap(5.4, 1, dx: 6)
        try tap(5.1, 1, dx: 6) // Clock rollback starts a new sequence.
        try tap(6, 1)
        try tap(6.25, 2, interval: 0.25)
        try tap(6.5, 3, interval: 0.25)
        try tap(6.7, 1)
        // Login input has no desktop context, even when the positions match.
        for _ in 0..<2 {
            for down in [true, false] {
                guard let event = mouse.change(1, down, at: point),
                      event.getIntegerValueField(.mouseEventClickState) == 1 else { throw Failure("Login click changed") }
            }
        }
        print("Private Quartz and AppKit single, double, triple, drag and reset checks passed")
    }

    private static func checkScroll() throws {
        let frame = NSRect(x: 0, y: 0, width: 400, height: 280)
        let window = NSWindow(contentRect: frame, styleMask: [.titled], backing: .buffered, defer: false)
        let scroll = NSScrollView(frame: frame)
        scroll.hasHorizontalScroller = true
        scroll.hasVerticalScroller = true
        scroll.documentView = Document(frame: NSRect(x: 0, y: 0, width: 2000, height: 2000))
        window.contentView = scroll
        window.layoutIfNeeded()
        let anchor = CGPoint(x: 90, y: 80)
        for (v, h) in [(0, 120), (0, -120), (120, 0), (-120, 0), (0, 5), (0, -5), (1, 0), (-1, 0)] {
            scroll.contentView.scroll(to: CGPoint(x: 500, y: 500))
            scroll.reflectScrolledClipView(scroll.contentView)
            RunLoop.main.run(until: Date().addingTimeInterval(0.08))
            let before = scroll.documentVisibleRect.origin
            guard !window.isVisible, let wheel = MacScroll.event(vertical: v, horizontal: h, at: anchor),
                  wheel.location == anchor, let event = NSEvent(cgEvent: wheel) else {
                throw Failure("Invalid wheel event")
            }
            // Direct invocation only. Never post the test event to the system.
            scroll.scrollWheel(with: event)
            RunLoop.main.run(until: Date().addingTimeInterval(0.12))
            let after = scroll.documentVisibleRect.origin
            guard after.x - before.x == CGFloat(h), after.y - before.y == CGFloat(-v) else {
                throw Failure("Unexpected viewport movement")
            }
        }
        print("Hidden scroll view passed both axes and directions")
    }

    @available(macOS 14, *)
    private static func check(_ size: CGSize) throws {
        let window = TestWindow(contentRect: NSRect(origin: .zero, size: size),
                              styleMask: [.titled, .resizable], backing: .buffered, defer: false)
        defer { window.contentView = nil }
        window.appearance = NSAppearance(named: size.width > 600 ? .darkAqua : .aqua)

        func show<Content: View>(_ content: Content) -> NSView {
            let view = NSHostingView(rootView: content.background(Color(nsColor: .windowBackgroundColor)))
            window.contentView = view
            window.setContentSize(size)
            window.center()
            return view
        }
        func settle(_ view: NSView) {
            view.layoutSubtreeIfNeeded()
            RunLoop.main.run(until: Date().addingTimeInterval(0.25))
            view.layoutSubtreeIfNeeded()
        }
        func find(_ view: NSView, _ id: String) -> NSButton? {
            if let button = view as? NSButton, button.accessibilityIdentifier() == id { return button }
            for child in view.subviews {
                if let button = find(child, id) { return button }
            }
            return nil
        }
        func visible(_ view: NSView, _ id: String, _ title: String) throws -> NSButton {
            guard let button = find(view, id) else { throw Failure("Missing " + id) }
            guard button.title == title, button.isEnabled, !button.isHiddenOrHasHiddenAncestor,
                  button.window === window, view.bounds.size == size, !window.isVisible else {
                throw Failure("\(id) enabled=\(button.isEnabled), hidden=\(button.isHiddenOrHasHiddenAncestor), " +
                              "attached=\(button.window === window), size=\(view.bounds.size), expected=\(size)")
            }
            let frame = button.convert(button.bounds, to: view)
            print("\(Int(size.width)) × \(Int(size.height)) \(title) \(frame)")
            guard frame.width > 50, frame.height >= 20, view.bounds.contains(frame),
                  button.visibleRect.contains(button.bounds.insetBy(dx: 1, dy: 1)) else {
                throw Failure("Clipped " + id)
            }
            return button
        }
        let suite = "HandyHome-" + UUID().uuidString
        let preferences = UserDefaults(suiteName: suite)!
        defer { preferences.removePersistentDomain(forName: suite) }
        preferences.set(["studio.invalid", "laptop.invalid"], forKey: "devices")
        preferences.set("studio.invalid", forKey: "preferredHost")
        let tabsModel = ControllerWorkspace(initial: Remote(preferences: preferences))
        if size.width == 600 {
            var dismissed = false
            let panel = show(ComputerPanelContent(page: .settings, remote: tabsModel.settingsRemote,
                                                   close: { dismissed = true }).frame(maxWidth: .infinity,
                                                                                    maxHeight: .infinity))
            settle(panel)
            try visible(panel, "settings.shortcuts", "快捷操作").performClick(nil)
            settle(panel)
            try visible(panel, "settings.back", "返回设置").performClick(nil)
            settle(panel)
            _ = try visible(panel, "settings.shortcuts", "快捷操作")
            guard !dismissed, !tabsModel.settingsRemote.busy else {
                throw Failure("Editing shortcuts left settings or made a connection")
            }
        }
        let home = show(Home(rendering: tabsModel).frame(minWidth: 600, minHeight: 490))
        func saveSample(_ name: String, fixture: NSView? = nil) throws {
            guard let dir = try sampleDirectory() else { return }
            let reference = fixture ?? home
            guard !window.isVisible, reference.window === window,
                  let bitmap = reference.bitmapImageRepForCachingDisplay(in: reference.bounds) else {
                throw Failure("Only save the isolated home fixture in .tmp")
            }
            reference.cacheDisplay(in: reference.bounds, to: bitmap)
            // Keep the design references in the same sRGB space as HandyPalette.
            guard let rgb = bitmap.converting(to: .sRGB, renderingIntent: .default),
                  let png = rgb.representation(using: .png, properties: [:]) else {
                throw Failure("Failed to render the offscreen fixture")
            }
            try png.write(to: dir.appendingPathComponent("\(name)-\(Int(size.width)).png"), options: .withoutOverwriting)
        }
        settle(home)
        try saveSample("mac-home")
        let primary = try visible(home, "connection.connect", "连接桌面")
        let files = try visible(home, "connection.files", "这台电脑的文件")
        let search = try visible(home, "connection.search", "搜索局域网")
        let a = primary.convert(primary.bounds, to: home), b = files.convert(files.bounds, to: home)
        guard a.maxX < b.minX, abs(a.midY - b.midY) < 2,
              search.convert(search.bounds, to: home).minY > a.maxY else {
            throw Failure("Windows action order or device list placement changed")
        }
        let selected = try visible(home, "home.client", "我的电脑")
        let entry = try visible(home, "home.synthetic", "合成联调")
        guard selected.bezelColor != nil, entry.bezelColor == nil,
              !primary.isBordered, primary.layer?.backgroundColor != nil,
              !selected.isBordered, selected.layer?.backgroundColor != entry.layer?.backgroundColor else {
            throw Failure("Diagnostics should not look like the selected tab")
        }
        let startFrame = entry.convert(entry.bounds, to: home)
        let navFrame = selected.convert(selected.bounds, to: home)
        if size.width >= 820 {
            guard find(home, "home.shortcuts") == nil else { throw Failure("Shortcut editor duplicated outside settings") }
            _ = try visible(home, "home.settings", "连接设置")
            _ = try visible(home, "home.files", "文件传输")
            guard navFrame.maxX < a.minX, startFrame.maxX < a.minX, navFrame.maxY < startFrame.minY else {
                throw Failure("Navigation must stay in the leading sidebar in wide windows")
            }
        } else {
            _ = try visible(home, "home.settings", "连接设置")
            if startFrame.maxY >= 84 { throw Failure("Compact navigation covered the connection form") }
        }
        guard find(home, "synthetic.start") == nil, find(home, "home.stop") == nil else {
            throw Failure("Unexpected initial page or stop action")
        }
        try visible(home, "home.files", "文件传输").performClick(nil)
        settle(home)
        guard tabsModel.showingFiles, tabsModel.filePage.address.isEmpty, !tabsModel.filePage.busy,
              tabsModel.filePage.fileTarget == nil, tabsModel.current.remote.selectedHost == "studio.invalid",
              find(home, "connection.connect") == nil else { throw Failure("Sidebar did not open a device list") }
        try saveSample("files")
        try visible(home, "home.client", "我的电脑").performClick(nil)
        settle(home)
        guard !tabsModel.showingFiles, tabsModel.current.remote.selectedHost == "studio.invalid" else {
            throw Failure("Returning from Files changed the desktop selection")
        }
        for name in ["studio.invalid", "laptop.invalid"] {
            let form = tabsModel.current.remote
            form.attachFixture(WorkspaceLink(), host: name)
            form.busy = true
            form.ready = true
            tabsModel.showDevices()
        }
        settle(home)
        guard tabsModel.tabs.count == 2, tabsModel.tabs.allSatisfy({ $0.remote.isParked }),
              tabsModel.current.remote.selectedHost == "studio.invalid" else { throw Failure("Mac tab rendering") }
        let returnButton = try visible(home, "connection.connect", "切回桌面")
        guard returnButton.title == "切回桌面" else { throw Failure("Open tab still offers a duplicate connection") }
        try saveSample("tabs")
        tabsModel.closeAll()
        settle(home)
        entry.performClick(nil)
        settle(home)
        guard entry.bezelColor != nil, selected.bezelColor == nil else {
            throw Failure("The header must follow the selected page")
        }
        _ = try visible(home, "synthetic.start", "开始接收")
        _ = try visible(home, "home.share", "共享本机")
        // Test the actual form, including its bottom bar, without probing or
        // requesting system permissions. Leave room for the main window header.
        let receiver = TestListener()
        var reported = MacSharingPermissions()
        let owner = MacSharingSession(preferences: preferences, checkPermissions: { reported }) { setup in
            receiver.setup = setup
            return receiver
        }
        let settings = show(VStack(spacing: 0) {
            Color.clear.frame(height: 76)
            HostPermissions(sharing: owner)
        }.frame(width: size.width, height: size.height))
        settle(settings)
        let refresh = try visible(settings, "share.refresh", "重新检查权限")
        _ = try visible(settings, "share.start", "开始接收")
        _ = try visible(settings, "share.startWithCode", "接收并显示二维码")
        guard owner.blockedBy == .screen, find(settings, "share.qrcode") == nil else {
            throw Failure("No explanation for missing screen access or QR before listening")
        }
        owner.control = true
        reported.screen = true
        refresh.performClick(nil)
        settle(settings)
        guard owner.control, owner.blockedBy == .input, receiver.starts == 0 else {
            throw Failure("Recheck should keep keyboard selection and leave service off")
        }
        reported.input = true
        try visible(settings, "share.start", "开始接收").performClick(nil)
        settle(settings)
        guard receiver.starts == 1, receiver.setup?.allowInput == true, receiver.setup?.allowDisplay == true,
              !owner.showInvitation, receiver.decisions == 0 else { throw Failure("Fresh start lost the selected scope") }
        owner.stop()
        // Match the application startup path with both synthetic permissions available.
        let reviewTray = MacMenuBar()
        owner.launch(in: reviewTray)
        guard owner.appOwned, receiver.starts == 2, receiver.setup?.deviceFiles == true,
              receiver.setup?.fileWrite == true, receiver.setup?.clipboard != nil else {
            throw Failure("Review preview does not match new-install defaults")
        }
        // Render only the isolated listener. No real guest, security code,
        // folder, QR image or approval action may enter the reference screens.
        receiver.pairings = try MacPairings(host: receiver.certificateFingerprint, data: nil) { _, _ in
            throw Failure("Review fixture must never persist a pairing")
        }
        let ticket = UUID()
        receiver.setup?.event(.review(ticket, "Handy Windows - Desktop", "示例"))
        let review = show(MacHome(connected: false, session: owner) { Color.clear }
            .frame(width: size.width, height: size.height))
        settle(review)
        guard owner.canRemember, !owner.excludesFiles, owner.review?.0 == ticket, owner.folder == nil,
              !owner.showInvitation, receiver.decisions == 0 else { throw Failure("Unexpected review scope") }
        try saveSample("mac-review", fixture: review)
        owner.setExcludesFiles(true, for: ticket)
        settle(review)
        guard owner.excludesFiles, !owner.temporaryChoices.contains(.files), receiver.decisions == 0 else {
            throw Failure("Previewing temporary scope should not start an approval or allow files")
        }
        try saveSample("mac-guest", fixture: review)
        owner.stop()
        let secondary = show(Home(controllerOnly: true, preferences: preferences).frame(minWidth: 600, minHeight: 490))
        settle(secondary)
        _ = try visible(secondary, "connection.connect", "连接桌面")
        guard find(secondary, "home.synthetic") == nil, find(secondary, "home.share") == nil else {
            throw Failure("A secondary controller created another listener UI")
        }
        preferences.removePersistentDomain(forName: suite)
        let empty = show(Home(controllerOnly: true, preferences: preferences).frame(minWidth: 600, minHeight: 490))
        settle(empty)
        guard find(empty, "connection.connect")?.isEnabled == false,
              find(empty, "connection.files")?.isEnabled == false else {
            throw Failure("Do not connect to an empty address")
        }
        _ = try visible(empty, "connection.add", "添加电脑")
        // The toolbar uses an unconnected model. The input trigger must also disappear
        // when state or capabilities change without recreating the desktop.
        let model = Remote()
        model.address = "example.invalid"
        model.features = try PCFeatures(platform: "windows", capabilities: ["input", "clipboard-v1", "files-v1", "reconfigure"])
        model.ready = true
        model.mode = .control
        model.controllerWindow = window
        var controls = [String: CGRect]()
        var toolbar: CGRect? { controls["macSessionBar"] }
        let desktop = show(Desktop(remote: model)
            .coordinateSpace(name: "mobileRoot")
            .onPreferenceChange(MobileWidgetFrames.self) { controls = $0 })
        func checkRow(_ expected: [String]) throws {
            guard let bar = toolbar, desktop.bounds.insetBy(dx: -1, dy: -1).contains(bar) else {
                throw Failure("Session row outside \(desktop.bounds): \(String(describing: toolbar))")
            }
            let names = controls.keys.filter { $0.hasPrefix("session.") }
                .sorted { controls[$0]!.minX < controls[$1]!.minX }
                .map { String($0.dropFirst("session.".count)) }
            guard expected == names else {
                throw Failure("Session row at \(desktop.bounds.width) pt: \(names), expected \(expected)")
            }
            guard let header = controls["macSessionHeader"], header.maxY <= bar.minY,
                  desktop.bounds.insetBy(dx: -1, dy: -1).contains(header),
                  let target = controls["header.target"], let status = controls["header.status"],
                  status.width >= 54, status.maxX < target.minX, target.width >= 40 else {
                throw Failure("Missing session status or target above the tools")
            }
            if let pad = controls["header.pad"] {
                guard model.mode == .desktop, model.canInput, pad.width >= 45, pad.maxX < status.minX else {
                    throw Failure("Unexpected or clipped local trackpad")
                }
            } else if model.mode == .desktop && model.canInput {
                throw Failure("Missing local trackpad")
            }
            var last = bar.minX
            // A compressed SwiftUI button can fit the row but render just an ellipsis.
            let namedWidths: [String: CGFloat] = ["clipboard": 52, "files": 65, "computers": 46]
            for item in names {
                let titleWidth = desktop.bounds.width >= 800 ? namedWidths[item] ?? 20 : 20
                let minimum: CGFloat = item == "disconnect" ? 42 : titleWidth
                guard let rect = controls["session." + item],
                      rect.minX >= last - 0.5, rect.width >= minimum, rect.height >= 18,
                      bar.insetBy(dx: -1, dy: -1).contains(rect) else {
                    throw Failure("Session row clipped \(item) at \(desktop.bounds.width) pt: \(String(describing: controls["session." + item]))")
                }
                last = rect.maxX
            }
        }
        let common = ["files", "computers"]
        let end = ["disconnect", "collapse"]
        let desktopRow = ["picture", "keys", "clipboard", "actions"] + common + ["fullScreen"] + end
        settle(desktop)
        let button = try visible(desktop, "desktop.keyboard", "转发键盘 · ⌘ 对应 Win")
        try checkRow(["keys", "actions"] + common + end)
        guard button.intrinsicContentSize.width <= button.frame.width + 1 else {
            throw Failure("Clipped keyboard button")
        }
        for mode in [PCMode.view, .text] {
            model.mode = mode
            settle(desktop)
            guard find(desktop, "desktop.keyboard") == nil else { throw Failure("Restricted keyboard mode") }
            try checkRow(mode == .view ? ["picture"] + common + ["fullScreen"] + end : ["actions"] + common + end)
        }
        model.mode = .desktop
        settle(desktop)
        guard model.waitingForDisplay, !model.canInput, find(desktop, "desktop.keyboard") == nil else {
            throw Failure("Controls available without a current canvas")
        }
        try checkRow(["picture"] + common + ["fullScreen"] + end)
        let canvas = try SyntheticDesktop(compact: true).capture().image
        var stream = PCMetrics()
        stream.requestedRate = .kbps2048
        stream.codec = "H.264"
        stream.rates = PCSessionRates(interval: 1.25, receivedBytes: 1550000, sentBytes: 150,
                                      mediaBytes: 64000, decodedFrames: 30, acceptedFrames: 25)
        model.metrics = stream
        guard model.activeRateLabels == nil else { throw Failure("Old rates without a current image") }
        model.frame = PCFrame(sequence: 1, image: canvas, x: 7, y: 5, visible: true)
        settle(desktop)
        guard model.activeRateLabels?.accepted == "界面接收 20.0 帧/秒",
              let summary = controls["header.status"], summary.width >= 100 else {
            throw Failure("Missing measured Mac reception rate")
        }
        let actions = try visible(desktop, "desktop.actions", size.width >= 800 ? "组合与语音" : "操作")
        try checkRow(desktopRow)
        let full = try visible(desktop, "desktop.fullScreen", "全屏")
        let actionsFrame = actions.convert(actions.bounds, to: desktop)
        let fullFrame = full.convert(full.bounds, to: desktop)
        guard actionsFrame.maxX <= fullFrame.minX else { throw Failure("Full screen overlaps actions") }
        full.performClick(nil)
        guard window.fullScreenActions == 1, model.ready, !window.isVisible else {
            throw Failure("Full screen must address only the current session window")
        }
        if size.width == 960 {
            NotificationCenter.default.post(name: NSWindow.didEnterFullScreenNotification, object: window)
            for width in [900, 899, 800, 799, 600, 960] {
                window.setContentSize(CGSize(width: width, height: 490))
                settle(desktop)
                try checkRow(desktopRow)
                guard let bar = toolbar, bar.width > 0, desktop.bounds.insetBy(dx: -1, dy: -1).contains(bar),
                      let meter = controls["header.status"], meter.width >= (width >= 800 ? 175 : 100),
                      let menu = find(desktop, "desktop.actions"), menu.title == (width >= 800 ? "组合与语音" : "操作"),
                      let exit = find(desktop, "desktop.fullScreen"), exit.title == "退出全屏",
                      menu.convert(menu.bounds, to: desktop).maxX < exit.convert(exit.bounds, to: desktop).minX,
                      desktop.bounds.width == CGFloat(width), !window.isVisible else {
                    let state = [find(desktop, "desktop.actions")?.title, find(desktop, "desktop.fullScreen")?.title]
                    throw Failure("Session toolbar at \(width) pt: \(String(describing: toolbar)) \(state)")
                }
            }
            NotificationCenter.default.post(name: NSWindow.didExitFullScreenNotification, object: window)
            window.setContentSize(size)
            settle(desktop)
            _ = try visible(desktop, "desktop.fullScreen", "全屏")
            print("Hidden Mac session resized across 900 / 899 / 800 / 799 / 600 / 960 pt in full-screen state")
        }
        model.mode = .view
        settle(desktop)
        guard find(desktop, "desktop.actions") == nil else { throw Failure("Actions visible in view only") }
        try checkRow(["picture"] + common + ["fullScreen"] + end)
        _ = try visible(desktop, "desktop.fullScreen", "全屏")
        model.mode = .desktop
        settle(desktop)
        func canvasView(_ view: NSView) -> MacPointerCanvas? {
            if let canvas = view as? MacPointerCanvas { return canvas }
            for child in view.subviews {
                if let result = canvasView(child) { return result }
            }
            return nil
        }
        guard model.canInput, !model.waitingForDisplay, find(desktop, "desktop.keyboard") == nil,
              let surface = canvasView(desktop), !surface.acceptsFirstResponder,
              surface.bounds.width > 100, surface.bounds.height > 100 else {
            throw Failure("Fresh canvas did not enable the approved controls")
        }
        let center = NSPoint(x: surface.bounds.midX, y: surface.bounds.midY)
        let point = surface.convert(center, to: desktop.superview)
        guard desktop.hitTest(point) === surface else { throw Failure("Overlay intercepts the canvas") }
        model.frame = nil
        settle(desktop)
        guard model.waitingForDisplay, !model.canInput, canvasView(desktop) == nil,
              find(desktop, "desktop.keyboard") == nil else {
            throw Failure("Input survived canvas invalidation")
        }
        model.frame = PCFrame(sequence: 2, image: canvas, x: 8, y: 6, visible: true)
        model.features = try PCFeatures(platform: "macos", capabilities: [])
        settle(desktop)
        guard find(desktop, "desktop.keyboard") == nil, canvasView(desktop) == nil else {
            throw Failure("Missing input capability")
        }
        try checkRow(["picture", "computers", "fullScreen"] + end)
        // The second pass uses the same MacHome and an in-memory listener instead
        // of a network service. Only this instance ever receives a Start click.
        let fake = TestListener()
        fake.reportListeningImmediately = false
        let status = MacMenuBar()
        let sample = show(MacHome(connected: false, open: { setup in
            guard setup.sharedFolder == nil, !setup.deviceFiles, !setup.fileWrite, setup.clipboard == nil,
                  setup.allowDisplay, setup.allowInput, fake.setup == nil else {
                throw Failure("Unexpected configuration")
            }
            fake.setup = setup
            return fake
        }) { Color.clear }.environment(\.handyMenuBar, status))
        settle(sample)
        try visible(sample, "home.synthetic", "合成联调").performClick(nil)
        settle(sample)
        let start = try visible(sample, "synthetic.start", "开始接收")
        guard fake.setup == nil, fake.starts == 0, find(sample, "share.qrcode") == nil else {
            throw Failure("Unexpected automatic start or code before receiving")
        }
        start.performClick(nil)
        settle(sample)
        guard fake.starts == 1, status.state == .starting, status.stop != nil,
              find(sample, "synthetic.start") == nil, find(sample, "share.qrcode") == nil else {
            throw Failure("Manual action repeated or offered a code before the listener was ready")
        }
        fake.setup?.event(.listening(OfficeWire.port))
        settle(sample)
        // Check the entry only. Opening a live sheet would enumerate the Mac's local interfaces.
        _ = try visible(sample, "share.qrcode", "扫码配对")
        try visible(sample, "home.share", "共享本机").performClick(nil)
        settle(sample)
        guard fake.stops == 0 else { throw Failure("Changing pages stopped the listener") }
        try visible(sample, "home.client", "我的电脑").performClick(nil)
        settle(sample)
        _ = try visible(sample, "home.stop", "停止接收")
        fake.setup?.event(.review(UUID(), "Synthetic", "TEST CODE"))
        settle(sample)
        guard status.state == .review, fake.decisions == 0,
              fake.starts == 1, fake.stops == 0, find(sample, "share.qrcode") == nil,
              fake.setup?.controllerSize() == nil, fake.setup?.readCursor() == nil else {
            throw Failure("A request must wait for the user")
        }
        fake.setup?.event(.disconnected)
        settle(sample)
        _ = try visible(sample, "share.qrcode", "扫码配对")
        fake.setup?.event(.review(UUID(), "Synthetic", "TEST CODE"))
        // An event from the in-memory fixture only. No decision or system input is sent.
        fake.setup?.event(.authorized)
        guard let size = fake.setup?.controllerSize(), size == (960, 540) else {
            throw Failure("Missing synthetic controller coordinates")
        }
        fake.setup?.event(.controlling(width: size.0, height: size.1))
        fake.setup?.input(.relative(8, -5))
        fake.setup?.input(nil)
        fake.setup?.event(.disconnected)
        settle(sample)
        fake.setup?.event(.sharing)
        var stats = MacHostMetrics(start: 0)
        fake.setup?.event(.metrics(stats))
        settle(sample)
        guard fake.setup?.readCursor() == nil, find(sample, "share.qrcode") == nil,
              find(sample, "share.invite") == nil, find(sample, "share.rotate") == nil,
              find(sample, "share.motion") == nil else {
            throw Failure("Invitation or rotation before first ACK")
        }
        _ = stats.acknowledge(sent: 0, at: 0.1)
        fake.setup?.event(.metrics(stats))
        settle(sample)
        fake.setup?.input(.move(42, 18))
        guard let pointer = fake.setup?.readCursor(), pointer.width == 960, pointer.height == 540,
              pointer.position == CGPoint(x: 42, y: 18) else { throw Failure("Missing acknowledged synthetic cursor") }
        try visible(sample, "share.motion", "播放动态测试图").performClick(nil)
        try visible(sample, "share.rotate", "切换测试图横竖方向").performClick(nil)
        guard fake.setup?.readCursor() == nil else { throw Failure("Cursor used pending rotation") }
        fake.setup?.event(.resizing(true))
        settle(sample)
        guard find(sample, "share.invite") == nil, find(sample, "share.rotate")?.isEnabled == false,
              find(sample, "share.motion")?.isEnabled == false else {
            throw Failure("Invitation or rotation during resize")
        }
        fake.setup?.event(.resizing(false))
        settle(sample)
        try visible(sample, "share.invite", "邀请一台控制设备").performClick(nil)
        settle(sample)
        _ = try visible(sample, "share.cancelInvite", "取消邀请")
        try visible(sample, "home.client", "我的电脑").performClick(nil)
        settle(sample)
        fake.setup?.event(.companion(.review(UUID(), "Controller", "TEST CODE")))
        settle(sample)
        _ = try visible(sample, "share.reject", "拒绝邀请")
        guard fake.invites == 1, fake.decisions == 0, find(sample, "share.qrcode") == nil else {
            throw Failure("Separate review must return to the host page and wait for a decision")
        }
        fake.setup?.event(.companion(.connected))
        settle(sample)
        fake.setup?.event(.resizing(true))
        fake.setup?.event(.companion(.approved))
        settle(sample)
        try visible(sample, "share.revoke", "撤销第二台设备").performClick(nil)
        settle(sample)
        guard find(sample, "share.invite") == nil else { throw Failure("Revocation reopened input early") }
        fake.setup?.event(.resizing(false))
        settle(sample)
        guard fake.revocations == 1, fake.stops == 0, find(sample, "share.invite") != nil else {
            throw Failure("Companion revocation disturbed the display")
        }
        print("Manual invite, independent review, resize pause and revoke passed")
        fake.setup?.event(.failed)
        settle(sample)
        guard fake.stops == 1, fake.decisions == 0, fake.setup?.controllerSize() == nil, fake.setup?.readCursor() == nil,
              find(sample, "synthetic.start") != nil, find(sample, "share.qrcode") == nil else {
            throw Failure("Failed listener did not return to manual setup")
        }
        print("Manual synthetic start, page changes, pending review and failure passed")
        fake.setup = nil
        try visible(sample, "synthetic.start", "开始接收").performClick(nil)
        settle(sample)
        try visible(sample, "home.stop", "停止接收").performClick(nil)
        settle(sample)
        guard status.state == .off, status.stop == nil, fake.starts == 2, fake.stops == 2,
              fake.decisions == 0, find(sample, "home.stop") == nil else {
            throw Failure("Failed to stop just the current listener from navigation")
        }
    }
}
