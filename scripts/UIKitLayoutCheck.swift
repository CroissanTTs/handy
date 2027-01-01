import Combine
import CryptoKit
import SwiftUI
import UIKit
@testable import OfficeDisplayCore

/// Test-only views inside the real SwiftUI hierarchy. Read actual UIKit
/// coordinates instead of the calculated PCMobileLayout rectangles.
struct MobileLayoutMarker: UIViewRepresentable {
    let name: String

    func makeUIView(context: Context) -> UIView {
        let mark = UIView()
        mark.backgroundColor = .clear
        mark.isUserInteractionEnabled = false
        mark.accessibilityIdentifier = "fixture." + name
        return mark
    }

    func updateUIView(_ view: UIView, context: Context) {
        if name.hasPrefix("appearance") {
            view.accessibilityValue = context.environment.colorScheme == .dark ? "dark" : "light"
        }
    }
}

private enum PictureStore: ClientDeviceStore {
    static var binding: String?
    static func read(_ account: String) -> Data? { nil }
    static func identity() throws -> Curve25519.Signing.PrivateKey { throw OfficeWire.Failure.invalidIdentity }
    static func pin(_ address: String) -> String? { binding }
    static func remember(_ address: String, fingerprint: String) { fatalError("No pairing in layout tests") }
    static func forget(_ address: String) { binding = nil }
}

private final class ReturnDefaults: UserDefaults {
    var reads = 0
    override func stringArray(forKey key: String) -> [String]? {
        if key == "devices" { reads += 1 }
        return super.stringArray(forKey: key)
    }
}

@MainActor
private final class LayoutInput: DesktopInputLink {
    var edits: [PCInput]?
    func input(_ value: PCInput) {
        guard edits != nil else { return assertionFailure("No input expected in a layout test") }
        edits?.append(value)
    }
    var backgroundTransitions: [Bool] = []
    var overlayTransitions: [Bool] = []
    func setSystemOverlay(_ covered: Bool) { overlayTransitions.append(covered) }
    var didPark: (() -> Void)?
    var stops = 0
    func enterBackground() { backgroundTransitions.append(true); didPark?() }
    func enterForeground() { backgroundTransitions.append(false) }
    func stop() { stops += 1 }
    var releases = 0
    func releaseInputs() { releases += 1 }
    var choices: [PCStrategy] = []
    func requestDisplayStrategy(_ value: PCStrategy) -> Bool {
        choices.append(value)
        return true
    }
    var changes: [PCDisplayRate] = []
    var resolutions: [PCDisplayResolution] = []
    func requestDisplayResolution(_ value: PCDisplayResolution) -> Bool {
        resolutions.append(value)
        return true
    }
    func requestDisplayRate(_ value: PCDisplayRate) -> Bool {
        changes.append(value)
        return true
    }
    func resumeInput() {}
}

@main
final class UIKitLayoutCheck: UIResponder, UIApplicationDelegate {
    var window: UIWindow?

    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        setbuf(stdout, nil)
        #if HANDY_LINK_CHECK
        Task { @MainActor in
            let link = HiddenLink()
            do { try await link.check(); exit(0) }
            catch { print("Hidden link failed at", link.step); exit(1) }
        }
        #else
        // Let the run loop drain pending UIKit callbacks inside each fixture.
        // Running the whole suite on the main dispatch queue blocks its own callbacks.
        RunLoop.main.perform {
            do { try Self.check(); exit(0) }
            catch { print("Layout check failed", error); exit(1) }
        }
        #endif
        return true
    }

    private struct Failure: Error { let detail: String }

    private static func appearance(_ phase: String, id: UUID) throws {
        let suite = "HandyAppearance." + id.uuidString, key = HandyMobileAppearance.key
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No test domain") }
        var keep = false
        defer { if !keep { defaults.removePersistentDomain(forName: suite) } }
        guard phase == "record" ? defaults.string(forKey: key) == nil : defaults.string(forKey: key) == "dark" else {
            throw Failure(detail: "Unexpected initial appearance in \(phase)")
        }
        let remote = Remote(preferences: defaults), sink = LayoutInput()
        let workspace = ControllerWorkspace(initial: remote), page = workspace.current.id
        let touchKey = MobileInputPreferences.keyboardTouch
        guard remote.keyboardTouchEnabled == (phase == "reopen") else {
            throw Failure(detail: "Keyboard touch preference not restored for this controller")
        }
        let area = CGSize(width: 320, height: 180)
        guard let image = UIGraphicsImageRenderer(size: area).image(actions: { context in
            UIColor(red: 0.13, green: 0.68, blue: 0.38, alpha: 1).setFill()
            context.fill(CGRect(origin: .zero, size: area))
        }).cgImage else { throw Failure(detail: "No synthetic frame") }
        remote.attachFixture(sink)
        remote.mode = .desktop
        remote.busy = true
        remote.features = try PCFeatures(platform: "windows", capabilities: ["input", "h264"])
        remote.frame = PCFrame(sequence: 1, image: image, x: 0, y: 0, visible: false)
        remote.ready = true

        func install<V: View>(_ view: V, size: CGSize) -> UIWindow {
            let rect = CGRect(origin: .zero, size: size)
            let window = UIWindow(frame: rect)
            window.overrideUserInterfaceStyle = .light
            let host = UIHostingController(rootView: view.defaultAppStorage(defaults)
                .environment(\.scenePhase, .active)
                .environment(\.horizontalSizeClass, size.width < 600 ? .compact : .regular)
                .environment(\.locale, Locale(identifier: "zh-Hans"))
                .frame(width: size.width, height: size.height).ignoresSafeArea())
            window.rootViewController = host
            if host.view.superview == nil { window.addSubview(host.view) }
            host.view.frame = rect
            host.beginAppearanceTransition(true, animated: false)
            host.endAppearanceTransition()
            return window
        }

        func scheme(_ root: UIView, name: String) -> String? {
            if root.accessibilityIdentifier == "fixture.appearance" + name { return root.accessibilityValue }
            for child in root.subviews {
                if let value = scheme(child, name: name) { return value }
            }
            return nil
        }

        // The phone's portrait layout reserves the lower part for its trackpad.
        // Read the composed screen at the bitmap's actual position in each layout.
        func bitmap(_ layer: CALayer) -> CALayer? {
            if (layer.contents as AnyObject?) === image { return layer }
            for child in layer.sublayers ?? [] {
                if let found = bitmap(child) { return found }
            }
            return nil
        }
        var reference: [UInt8]?
        for size in [CGSize(width: 390, height: 844), CGSize(width: 844, height: 390),
                     CGSize(width: 810, height: 1080), CGSize(width: 1080, height: 810)] {
            let home = install(Home(rendering: workspace), size: size)
            let panel = install(ComputerPanelContent(page: .settings, remote: workspace.settingsRemote, close: {}), size: size)
            defer { home.rootViewController = nil; panel.rootViewController = nil }
            func expect(_ value: String) throws {
                let deadline = Date().addingTimeInterval(1)
                repeat {
                    home.layoutIfNeeded()
                    panel.layoutIfNeeded()
                    RunLoop.current.run(until: Date().addingTimeInterval(0.04))
                    if scheme(home, name: "Home") == value && scheme(panel, name: "Settings") == value { break }
                } while Date() < deadline
                let a = scheme(home, name: "Home"), b = scheme(panel, name: "Settings")
                guard a == value, b == value else {
                    throw Failure(detail: "Expected \(value) at \(size), home=\(a ?? "nil"), settings=\(b ?? "nil")")
                }
                guard workspace.current.id == page, workspace.current.remote === remote, remote.frame?.image === image,
                      remote.ready, remote.busy, sink.stops == 0, sink.backgroundTransitions.isEmpty,
                      sink.choices.isEmpty, sink.changes.isEmpty, sink.resolutions.isEmpty else {
                    throw Failure(detail: "Appearance altered the synthetic session or picture")
                }
                guard home.isHidden, !home.isKeyWindow, let root = home.rootViewController?.view,
                      let pixel = CGContext(data: nil, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
                                            space: CGColorSpaceCreateDeviceRGB(),
                                            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue),
                      let rgb = pixel.data?.assumingMemoryBound(to: UInt8.self) else {
                    throw Failure(detail: "Cannot inspect isolated desktop")
                }
                guard let canvas = bitmap(root.layer), !canvas.bounds.isEmpty else {
                    throw Failure(detail: "Missing desktop bitmap at \(size)")
                }
                let point = canvas.convert(CGPoint(x: canvas.bounds.width * 0.45, y: canvas.bounds.midY), to: root.layer)
                pixel.translateBy(x: -point.x, y: -point.y)
                root.layer.render(in: pixel)
                let sample = [rgb[0], rgb[1], rgb[2]]
                guard sample[1] > 140, sample[0] < 70, sample[2] < 130,
                      reference == nil || sample == reference else {
                    throw Failure(detail: "Desktop color changed at \(size), \(value): \(sample)")
                }
                reference = sample
            }
            try expect(defaults.string(forKey: key) == "dark" ? "dark" : "light")
            // Settings writes AppStorage on the controller. An already mounted
            // desktop and a newly opened target must see the very same choice.
            for enabled in [false, true] {
                defaults.set(enabled, forKey: touchKey)
                let deadline = Date().addingTimeInterval(1)
                while remote.keyboardTouchEnabled != enabled, Date() < deadline {
                    home.layoutIfNeeded()
                    RunLoop.current.run(until: Date().addingTimeInterval(0.02))
                }
                guard remote.keyboardTouchEnabled == enabled, remote.newPage().keyboardTouchEnabled == enabled
                else { throw Failure(detail: "Keyboard touch preference did not reach existing and new pages") }
            }
            defaults.set("dark", forKey: key)
            try expect("dark")
            defaults.set("light", forKey: key)
            try expect("light")
            for window in [home, panel] { window.overrideUserInterfaceStyle = .dark }
            try expect("light")
            defaults.set("system", forKey: key)
            try expect("dark")
            for window in [home, panel] { window.overrideUserInterfaceStyle = .light }
            try expect("light")
        }
        if phase == "record" {
            defaults.set("dark", forKey: key)
            keep = true
        }
        print("UIKit appearance \(phase): home, settings, keyboard touch, system follow, same link, frame and RGB at four sizes passed")
    }

    private static func pairedNames(_ phase: String, id: UUID) throws {
        let suite = "HandyPairedNames." + id.uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No test domain") }
        var keep = false
        defer { if !keep { defaults.removePersistentDomain(forName: suite) } }
        let host = "192.0.2.25"
        let remote = Remote(preferences: defaults)
        if phase == "record" {
            let sink = LayoutInput()
            remote.attachPairedFixture(sink, host: host, pin: String(repeating: "b", count: 64))
            remote.fixtureEvent(.features(try PCFeatures(platform: "macos", capabilities: ["input"],
                                                         deviceKind: .pro, hints: true)))
            remote.fixtureEvent(.controlsReady)
            remote.disconnect()
        }
        guard remote.devices == [host], let row = ComputerRow.list(preferred: nil, saved: remote.devices,
                                                                   nearby: []).first else {
            throw Failure(detail: "Missing saved address at \(phase)")
        }
        let item = TabletComputer(row: row, profile: .empty, look: remote.lastIllustration(host),
                                  lastSession: remote.lastSessions[host])
        let title = TabletComputer.named([item])[0].title
        print("Tablet \(phase): \(title)")
        guard title == "MacBook Pro", remote.deviceLabel(host) == title, !remote.busy else {
            throw Failure(detail: "Paired tablet title expected MacBook Pro, got \(title) at \(phase)")
        }
        keep = phase == "record"
    }

    private static func check() throws {
        let args = CommandLine.arguments
        if args.count == 4, args[1] == "--appearance", let id = UUID(uuidString: args[3]) {
            try appearance(args[2], id: id)
            return
        }
        if args.count == 4, args[1] == "--paired-names", let id = UUID(uuidString: args[3]) {
            try pairedNames(args[2], id: id)
            return
        }
        if args.contains("--pointer-only") {
            try checkSlowPointer()
            try checkPointerDelivery()
            try checkPointingAndZoom()
            return
        }
        if args.contains("--keyboard-headers-only") {
            try checkKeyboardHeaders()
            return
        }
        if args.contains("--sessions-only") {
            try checkDirectoryNames()
            try checkDesktopRetention()
            try checkRoundTrip()
            try checkKeyboardOverlay()
            try checkOverlayWhileOpening()
            try checkStatusReturn()
            try checkSessionNavigation()
            return
        }
        if args.contains("--shortcuts-only") {
            for (width, height) in [(320, 216), (844, 188)] {
                try measure(CGSize(width: width, height: height), .desktop)
            }
            try checkShortcutEdits()
            try checkShortcutMovement()
            try checkPictureRecovery()
            try checkShortcutDraft()
            for (width, height) in [(320, 568), (390, 844), (580, 650)] {
                try shortcutButtons(CGSize(width: width, height: height))
            }
            return
        }
        if args.contains("--zoom-only") {
            // Force the real compatibility toolbar by using a larger Dynamic Type category.
            for (w, h, mode) in [(390, 844, PCMode.desktop), (844, 390, .view),
                                 (820, 1180, .view), (1180, 820, .desktop), (320, 568, .desktop)] {
                try measure(CGSize(width: w, height: h), mode, production: true,
                            category: .extraExtraLarge, floating: true, zoomSample: true)
            }
            try measure(CGSize(width: 390, height: 844), .desktop, production: true,
                        category: .extraExtraLarge, floating: true, zoomSample: true, statisticsSample: true)
            return
        }
        if args.contains("--motion-only") {
            try checkPageSwitching()
            try checkMobileHandoff(size: CGSize(width: 390, height: 844))
            try checkMobileHandoff()
            for (w, h) in [(320, 568), (568, 320), (820, 1180), (1180, 820)] {
                for reduced in [true, false] {
                    try measure(CGSize(width: w, height: h), .desktop, production: true,
                                collapsed: true, floating: true, motion: RailMotionFixture(reduced: reduced))
                }
            }
            print("UIKit motion: 4 sizes, both motion policies, reversals and protected contacts passed")
            return
        }
        if CommandLine.arguments.contains("--keys-only") {
            try checkKeyboardTouchPreference()
            try checkDesktopPaste()
            try checkShortcutDraft()
            try checkComputerLayouts()
            try checkComputerSurfaces()
            try liveKeyboard()
            return
        }
        // Exercise the same bundled resources as the app, not a system-symbol fallback.
        for (folder, asset) in [("DeviceArt", "unknown"), ("DeviceArt", "tower"),
                                ("Brand", "mark-graphite"), ("Brand", "mark-ivory")] {
            guard let path = Bundle.main.path(forResource: asset, ofType: "png", inDirectory: folder),
                  let image = UIImage(contentsOfFile: path), image.size.width >= (folder == "DeviceArt" ? 640 : 24)
            else { throw Failure(detail: "Missing or low resolution home illustration: " + asset) }
        }
        guard PCStrategy.ordered.map(\.title) == ["办公优先", "自动均衡", "视频优先"] else {
            throw Failure(detail: "Keep the Android PC picture choices and order")
        }
        if !CommandLine.arguments.contains("--home-only") {
            try checkSlowPointer()
            try checkPointerDelivery()
            try checkScrollModes()
            try checkKeyboardTouchPreference()
            try checkDesktopPaste()
            try checkWindowsResolution()
            try checkPictureRecovery()
            try checkTabletSessionModes()
        }
        if CommandLine.arguments.contains("--tablet-only") {
            for (w, h) in [(820, 1180), (1180, 820), (810, 1080), (1080, 810), (736, 922), (1024, 768), (1210, 777)] {
                try measure(CGSize(width: w, height: h), .desktop, production: true,
                            expectedToolbar: (164, true, true, false))
            }
            try checkWorkspaces()
            print("UIKit tablet sessions passed")
            return
        }
        try checkRefreshTiming()
        try checkInvitationAndRouting()
        try checkPointingAndZoom()
        try checkShortcutEdits()
        try checkShortcutMovement()
        try checkTabletRows()
        try checkTabletSelection()
        try checkPageSwitching()
        let homeSizes = [(320, 568), (390, 763), (507, 730), (744, 320), (694, 770), (735, 858), (736, 980), (810, 620), (944, 740),
                         (810, 1080), (744, 1092), (768, 1024), (820, 1180), (1024, 1366),
                         (1024, 768), (1080, 810), (1180, 820), (1366, 1024)]
        for (width, height) in homeSizes {
            try connectionControls(CGSize(width: CGFloat(width), height: CGFloat(height)))
        }
        try connectionControls(CGSize(width: 320, height: 568), saved: false)
        try connectionControls(CGSize(width: 320, height: 568), category: .extraSmall)
        try connectionControls(CGSize(width: 320, height: 568), category: .extraLarge)
        try connectionControls(CGSize(width: 390, height: 763), category: .accessibilityLarge)
        try connectionControls(CGSize(width: 810, height: 1080), category: .accessibilityLarge)
        try connectionControls(CGSize(width: 810, height: 1080), saved: false)
        try connectionControls(CGSize(width: 1080, height: 810), saved: false)
        try connectionControls(CGSize(width: 810, height: 1080), category: .extraLarge)
        try connectionControls(CGSize(width: 744, height: 1092), category: .extraLarge)
        try connectionControls(CGSize(width: 944, height: 740), category: .extraLarge)
        for (w, h) in [(820, 1180), (1180, 820)] {
            try connectionControls(CGSize(width: w, height: h), alternateColor: true)
        }
        try connectionControls(CGSize(width: 1180, height: 820), category: .extraExtraExtraLarge)
        print("UIKit connection and address controls passed at \(homeSizes.count) sizes, including first use and 5 text sizes")
        if CommandLine.arguments.contains("--home-only") { return }
        try checkInterruptedInputMenu()
        try physicalKeyboardEditor()
        try directKeyboard()
        try directPanel()
        for (width, height) in [(320, 568), (390, 763), (507, 730), (744, 320), (834, 1194), (1194, 834)] {
            print("Checking UIKit file controls at \(width) × \(height)")
            try fileControls(CGSize(width: width, height: height))
        }
        print("UIKit transfer, selection, read-only roots, withdrawal and recovery passed at 6 sizes")
        try checkWorkspaces()
        let cases: [(Int, Int, PCMode)] = [
            (320, 480, .desktop), (390, 763, .control), (390, 763, .desktop), (568, 276, .desktop),
            (744, 320, .control), (744, 320, .desktop), (507, 730, .desktop), (834, 1194, .desktop),
            (1194, 834, .view), (375, 224, .text), (320, 216, .desktop), (844, 188, .desktop)
        ]
        for (width, height, mode) in cases {
            let size = CGSize(width: width, height: height)
            try measure(size, mode)
            print("UIKit layout \(width) × \(height) \(mode.rawValue) passed")
        }
        for mode in [PCMode.desktop, .view, .control, .text] {
            try measure(CGSize(width: 844, height: 390), mode, production: true)
            print("UIKit desktop input surface \(mode.rawValue) passed")
        }
        // The compact meter cannot trade away the first touch on a fitted
        // desktop. Include the four safe-area sizes used by the mobile lab.
        let desktopCases: [(Int, Int, CGFloat, Bool, Bool, Bool)] = [
            (750, 382, 164, true, true, true),
            (402, 778, 76, true, true, false),
            (834, 1153, 164, true, true, false),
            (1210, 777, 164, true, true, false),
            (568, 276, 76, true, true, true),
            (595, 300, 76, true, true, true),
            (596, 300, 76, true, true, true),
            (715, 360, 164, true, true, true),
            (716, 360, 164, true, true, true),
            (744, 320, 164, true, true, true),
            (844, 188, 164, true, true, true),
            (844, 390, 164, true, true, true),
            (810, 1080, 164, true, true, false),
            (1080, 810, 164, true, true, false),
            (820, 1180, 164, true, true, false),
            (1180, 820, 164, true, true, false),
            (736, 922, 164, true, true, false),
            (1024, 768, 164, true, true, false),
            (320, 568, 44, true, false, false),
            (320, 216, 44, false, false, false),
            (507, 730, 76, true, true, true)
        ]
        for (w, h, status, keys, picture, clipboard) in desktopCases {
            try measure(CGSize(width: w, height: h), .desktop, production: true,
                        expectedToolbar: (status, keys, picture, clipboard))
        }
        print("UIKit single-row controls and visible, tappable desktop corner passed at \(desktopCases.count) sizes")
        for category in [ContentSizeCategory.extraLarge, .accessibilityLarge] {
            for width in [341, 342, 390, 475, 476, 834] {
                try measure(CGSize(width: width, height: 730), .desktop, production: true, category: category)
            }
        }
        print("UIKit traffic, expanded and icon-only status controls passed at 6 widths and 2 font sizes")
    }

    private static func checkRefreshTiming() throws {
        var pacing = VideoRefresh<Int>()
        let period = 1.0 / 60.0
        // A refresh with the same layer contents adds no frame. Three
        // assignments within one tick still count as a single change.
        var layer = VideoLayerRate()
        guard layer.observe(0, at: 0) == nil else {
            throw Failure(detail: "Counted the initial sample as a complete window")
        }
        for i in 1..<60 {
            guard layer.observe(UInt(i / 2 * 3), at: Double(i) * period) == nil else {
                throw Failure(detail: "Reported a partial layer interval")
            }
        }
        guard let reading = layer.observe(90, at: 1),
              abs(reading.framesPerSecond - 30) < 0.001, abs(reading.longestGapMS - 1000 / 30.0) < 0.001,
              layer.observe(91, at: 4) == nil, layer.observe(92, at: 3) == nil else {
            throw Failure(detail: "Duplicate paints, multiple submissions or background gaps skewed video rate")
        }
        // A late pair can need one extra tick. A steady 60 Hz stream
        // arriving a few ms before refresh must then shed that debt.
        var steady = VideoRefresh<Int>()
        guard steady.tick(at: 1, interval: period) == nil,
              steady.submit(1, at: 1 + 0.001) == 1,
              steady.submit(2, at: 1 + period - 0.003) == nil,
              steady.tick(at: 1 + period, interval: period) == 2,
              steady.submit(3, at: 1 + 2*period - 0.003) == 3,
              steady.tick(at: 1 + 2*period, interval: period) == nil else {
            throw Failure(detail: "Steady video remained one refresh behind after a late pair")
        }
        guard pacing.submit(1, at: 0) == 1, pacing.remainingUS(at: 0) == nil,
              pacing.tick(at: 1, interval: period) == nil, pacing.remainingUS(at: 1) == nil,
              pacing.tick(at: 1 + period, interval: period) == nil,
              let sample = pacing.remainingUS(at: 1 + 2*period - 0.003),
              (2999...3001).contains(sample),
              pacing.submit(2, at: 1 + period + 0.001) == 2,
              pacing.submit(3, at: 1 + 2*period - 0.003) == nil,
              pacing.submit(4, at: 1 + 2*period - 0.001) == nil,
              pacing.tick(at: 1 + 2*period, interval: period) == 4,
              pacing.submit(5, at: 1 + 2*period + 0.006) == 5,
              pacing.tick(at: 1 + 3*period, interval: period) == nil,
              pacing.submit(6, at: 1 + 4*period - 0.001) == 6,
              pacing.submit(7, at: 1 + 4*period - 0.0005) == nil,
              pacing.submit(8, at: 1 + 4*period - 0.0001, immediate: true) == 8,
              pacing.tick(at: 1 + 4*period, interval: period) == nil,
              pacing.submit(9, at: 2) == 9,
              pacing.remainingUS(at: 2) == nil,
              pacing.tick(at: 2, interval: 1/30) == nil,
              pacing.remainingUS(at: 2) == nil,
              pacing.submit(10, at: 2.032) == 10 else {
            throw Failure(detail: "Display cadence queued extra images or reported a stale refresh")
        }
        let first = pacing.takeWait()
        guard first.completed == 1, first.replaced == 2, abs(first.longestMS - 1) < 0.001,
              first.summary == "等刷新 1 帧 · 最长 1.0 ms · 替换 2 帧",
              pacing.takeWait().summary == nil, abs(steady.takeWait().longestMS - 3) < 0.001 else {
            throw Failure(detail: "Late video pairs lost a completed wait or counted a superseded image")
        }
        var stalled = VideoRefresh<Int>()
        _ = stalled.tick(at: 0, interval: period)
        _ = stalled.submit(1, at: 0.005)
        _ = stalled.submit(2, at: 0.014)
        guard stalled.tick(at: 1, interval: period) == 2, stalled.takeWait().summary == nil else {
            throw Failure(detail: "Counted a suspended interval as an active display wait")
        }
    }

    private static func checkInvitationAndRouting() throws {
        let suite = "HandyInvitationCheck." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No preferences") }
        defer { defaults.removePersistentDomain(forName: suite) }
        let remote = Remote(preferences: defaults)
        let hash = String(repeating: "ab", count: 32)
        let url = "lanremote://add?host=127.0.0.1&port=47989&fp=" + hash
        guard let invite = PCInvitation(uri: url), PCInvitation(uri: url + "&host=other.invalid") == nil else {
            throw Failure(detail: "Unexpected invitation format")
        }
        remote.useInvitation(invite)
        guard !remote.busy, !remote.ready, remote.supportsDirect, !remote.preferDirect,
              remote.invitation?.host == "127.0.0.1", try remote.invitation?.checkedFingerprint(saved: hash) == hash,
              remote.prepareTrial(.hello)?.preference == .system else {
            throw Failure(detail: "Reading a code must only fill the reviewed destination")
        }
        remote.preferDirect = true
        guard let choice = remote.prepareTrial(.hello), choice.preference == .preferDirect,
              choice.host == "127.0.0.1", !remote.busy else {
            throw Failure(detail: "Missing direct choice for this host")
        }
        remote.address = "other.invalid"
        guard !remote.busy, !remote.supportsDirect, !remote.preferDirect, remote.invitation == nil,
              choice.preference == .preferDirect, remote.prepareTrial(.hello)?.preference == .system else {
            throw Failure(detail: "An invitation or direct choice crossed into another target")
        }
        remote.address = ""
        remote.mode = .view
        guard remote.strategy == .auto, remote.displayRate == .kbps4096, remote.displayHint == nil else {
            throw Failure(detail: "View only started with the wrong display strategy")
        }
        remote.strategy = .office
        remote.connectMouse()
        guard !remote.busy, remote.mode == .view, remote.strategy == .office, remote.displayHint != nil else {
            throw Failure(detail: "Failed mouse shortcut changed permissions or picture settings")
        }
        print("UIKit synthetic Windows invitation and per-destination direct preference passed")
    }

    private static func checkScrollModes() throws {
        let suite = "HandyScrollPreference." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No scroll test domain") }
        defer { defaults.removePersistentDomain(forName: suite) }
        let size = CGSize(width: 390, height: 320)
        let window = UIWindow(frame: CGRect(origin: .zero, size: size))
        let host = UIHostingController(rootView: MobileTouchSurface(surface: .trackpad,
            macTarget: nil, send: { _ in }).defaultAppStorage(defaults))
        window.rootViewController = host
        if host.view.superview == nil { window.addSubview(host.view) }
        host.view.frame = window.bounds
        host.beginAppearanceTransition(true, animated: false)
        host.endAppearanceTransition()
        defer {
            host.beginAppearanceTransition(false, animated: false)
            host.endAppearanceTransition()
            window.rootViewController = nil
        }
        func canvas(_ view: UIView) -> TouchCanvas? {
            if let root = view as? TouchCanvas { return root }
            for child in view.subviews {
                if let found = canvas(child) { return found }
            }
            return nil
        }
        func expect(_ fine: Bool) throws {
            host.view.layoutIfNeeded()
            RunLoop.main.run(until: Date().addingTimeInterval(0.06))
            guard canvas(host.view)?.fineScrolling == fine else {
                throw Failure(detail: "Scroll mode did not reach the live touch view")
            }
        }
        try expect(false)
        for platform in ["macos", "windows"] {
            let features = try PCFeatures(platform: platform, capabilities: ["input"], splitMode: .desktop)
            host.rootView = MobileTouchSurface(surface: .trackpad, macTarget: features.macOS,
                                               send: { _ in }).defaultAppStorage(defaults)
            try expect(platform == "macos")
            for mode in [PCScrollMode.notched, .fine, .automatic] {
                defaults.set(mode.rawValue, forKey: PCScrollMode.preferenceKey)
                try expect(mode == .fine || (mode == .automatic && platform == "macos"))
            }
        }
        print("UIKit scroll preference and host switches reached the active touch surface")
    }

    private static func checkPointerDelivery() throws {
        let suite = "HandyPointerDelivery." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No pointer test domain") }
        defer { defaults.removePersistentDomain(forName: suite) }
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let size = CGSize(width: 320, height: 180)
        let drawing = UIGraphicsImageRenderer(size: size, format: format).image { context in
            UIColor.red.setFill()
            context.fill(CGRect(origin: .zero, size: size))
        }
        guard let image = drawing.cgImage, let second = image.copy(),
              let portrait = image.cropping(to: CGRect(x: 0, y: 0, width: 90, height: 180)) else {
            throw Failure(detail: "No test images")
        }

        let remote = Remote(preferences: defaults)
        let frames = remote.displayFrames
        var changes = 0, pictures = 0
        let layout = frames.objectWillChange.sink { changes += 1 }
        let media = frames.updates.sink { if $0 != nil { pictures += 1 } }
        defer { layout.cancel(); media.cancel() }
        for n: UInt32 in 1...240 {
            remote.frame = PCFrame(sequence: n, image: n.isMultiple(of: 2) ? image : second,
                                   x: Int(n), y: 52, visible: true)
        }
        for _ in 0..<40 { _ = frames.routeMouse(.relative(-1, 1), hover: false) }
        guard frames.pointer?.x == 200, frames.pointer?.y == 92 else { throw Failure(detail: "Lost local pointer") }
        frames.releaseMouse(reset: true)
        remote.frame = PCFrame(sequence: 241, image: portrait, x: 5, y: 6, visible: true)
        remote.frame = nil
        print("UIKit desktop updates for \(pictures) images and 40 local movements: \(changes)")
        guard changes == 3, pictures == 241 else { throw Failure(detail: "Pointer movement relaid the desktop") }

        func checkPointerCanvas(rect: CGRect, stretch: Bool, zoom: DesktopZoom) throws {
            let peer = Remote(preferences: defaults)
            func feed(_ x: Int, _ y: Int, visible: Bool = true) {
                remote.frame = PCFrame(sequence: 1, image: image, x: x, y: y, visible: visible)
            }
            feed(156, 87)
            func screen(_ target: Remote, _ size: PCMobilePointerSize, shows: Bool = true) -> LiveDesktop {
                LiveDesktop(frames: target.displayFrames, stretch: stretch, zoom: zoom,
                            pointerSize: size, showPointer: shows)
            }
            let window = UIWindow(frame: rect)
            let host = UIHostingController(rootView: screen(remote, .standard))
            window.rootViewController = host
            if host.view.superview == nil { window.addSubview(host.view) }
            host.view.frame = rect
            host.beginAppearanceTransition(true, animated: false)
            host.endAppearanceTransition()
            defer {
                host.beginAppearanceTransition(false, animated: false)
                host.endAppearanceTransition()
                host.view.removeFromSuperview()
                window.rootViewController = nil
            }
            func settle() {
                host.view.layoutIfNeeded()
                RunLoop.main.run(until: Date().addingTimeInterval(0.04))
                host.view.layoutIfNeeded()
            }
            func find(_ view: UIView) -> MobileDesktopPointer.Canvas? {
                if let canvas = view as? MobileDesktopPointer.Canvas { return canvas }
                for child in view.subviews {
                    if let result = find(child) { return result }
                }
                return nil
            }
            func bitmap(_ view: UIView) -> UIView? {
                if (view.layer.contents as AnyObject?) === image ||
                    (view.layer.contents as AnyObject?) === second { return view }
                for child in view.subviews {
                    if let found = bitmap(child) { return found }
                }
                return nil
            }
            func verify(_ x: Int, _ y: Int, _ size: PCMobilePointerSize = .standard) throws {
                guard window.isHidden, let canvas = find(host.view), let cursor = canvas.pointer,
                      canvas.window === window, canvas.clipsToBounds, canvas.accessibilityElementsHidden,
                      !canvas.isUserInteractionEnabled, canvas.hitTest(.zero, with: nil) == nil,
                      !cursor.isHidden, cursor.animationKeys()?.isEmpty != false,
                      let picture = bitmap(host.view),
                      let viewport = DesktopViewport(desktopWidth: image.width, desktopHeight: image.height,
                                                     in: canvas.bounds, stretch: stretch, zoom: zoom),
                      let tip = viewport.position(x: x, y: y) else {
                    throw Failure(detail: "Missing or interactive cursor at \(rect)")
                }
                // The hosting controller can reserve space for a title bar.
                // Compare against the actual bitmap and the overlay in the same coordinates.
                let actual = picture.convert(picture.bounds, to: canvas)
                let expected = viewport.rect
                guard abs(cursor.position.x - tip.x) < 0.01, abs(cursor.position.y - tip.y) < 0.01,
                      abs(actual.minX - expected.minX) <= 1, abs(actual.minY - expected.minY) <= 1,
                      abs(actual.width - expected.width) <= 1, abs(actual.height - expected.height) <= 1 else {
                    throw Failure(detail: "Mobile hot spot \(cursor.position) vs \(tip), \(actual) vs \(expected)")
                }
                // Rasterize only the synthetic pointer. Check its actual local
                // footprint, including the two independent fills and the tip.
                let side = 96
                guard let context = CGContext(data: nil, width: side, height: side, bitsPerComponent: 8,
                                              bytesPerRow: side * 4, space: CGColorSpaceCreateDeviceRGB(),
                                              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue |
                                                CGBitmapInfo.byteOrder32Big.rawValue),
                      let data = context.data?.assumingMemoryBound(to: UInt8.self) else {
                    throw Failure(detail: "No cursor context")
                }
                context.translateBy(x: 0, y: CGFloat(side))
                context.scaleBy(x: 3, y: -3)
                context.translateBy(x: 4 - tip.x, y: 4 - tip.y)
                canvas.layer.render(in: context)
                var white = 0, dark = 0, left = side, top = side, right = 0, bottom = 0
                for i in 0..<(side * side) where data[i * 4 + 3] > 100 {
                    let offset = i * 4, px = i % side, py = i / side
                    if data[offset] > 225 && data[offset + 1] > 225 && data[offset + 2] > 225 { white += 1 }
                    if data[offset] < 60 && data[offset + 1] < 60 && data[offset + 2] < 60 { dark += 1 }
                    left = min(px, left); top = min(py, top)
                    right = max(px, right); bottom = max(py, bottom)
                }
                let path = DesktopPointer.mobile(at: .zero, size: size).boundingRect
                guard white > 40, dark > 12, (11...14).contains(top), (11...14).contains(left),
                      abs(CGFloat(right - left + 1) / 3 - path.width) < 1,
                      abs(CGFloat(bottom - top + 1) / 3 - path.height) < 1 else {
                    throw Failure(detail: "Cursor raster \(left),\(top)–\(right),\(bottom) white \(white) dark \(dark) vs \(path)")
                }
            }

            for size in PCMobilePointerSize.allCases {
                host.rootView = screen(remote, size)
                settle()
                try verify(156, 87, size)
            }
            host.rootView = screen(remote, .standard)
            settle()
            feed(157, 89)
            try verify(157, 89)
            guard frames.routeMouse(.relative(4, 7), hover: false) == nil else {
                throw Failure(detail: "Local movement escaped hover-off mode")
            }
            try verify(161, 96)
            feed(156, 87)
            try verify(161, 96)
            frames.releaseMouse(reset: true)
            try verify(156, 87)
            feed(0, 0, visible: false)
            guard find(host.view)?.pointer?.isHidden == true else { throw Failure(detail: "Remote cursor stayed visible") }
            feed(154, 80)
            host.rootView = screen(remote, .standard, shows: false)
            settle()
            guard find(host.view) == nil else { throw Failure(detail: "Disabled cursor stayed attached") }
            peer.frame = PCFrame(sequence: 1, image: second, x: 170, y: 99, visible: true)
            host.rootView = screen(remote, .standard)
            settle()
            try verify(154, 80)
            host.rootView = screen(peer, .standard)
            settle()
            feed(152, 69)
            try verify(170, 99)
            peer.frame = PCFrame(sequence: 2, image: portrait, x: 30, y: 70, visible: true)
            guard find(host.view)?.pointer?.isHidden == true else { throw Failure(detail: "Stale pointer after resize") }
            peer.frame = nil
            settle()
            guard find(host.view) == nil else { throw Failure(detail: "Disconnected pointer") }
        }
        try checkPointerCanvas(rect: CGRect(x: 0, y: 0, width: 390, height: 844), stretch: false, zoom: DesktopZoom())
        try checkPointerCanvas(rect: CGRect(x: 0, y: 0, width: 1180, height: 820), stretch: true, zoom: DesktopZoom())
        try checkPointerCanvas(rect: CGRect(x: 0, y: 0, width: 820, height: 1180), stretch: false,
                               zoom: DesktopZoom(scale: 2, center: CGPoint(x: 0.53, y: 0.48)))
        print("UIKit pointer: three sizes, phone, tablet, fit, stretch, zoom, delayed position, switch and removal passed")
    }

    private static func checkSlowPointer() throws {
        let suite = "HandyPointerTrace." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No test domain") }
        defer { defaults.removePersistentDomain(forName: suite) }
        let image = UIGraphicsImageRenderer(size: CGSize(width: 160, height: 100)).image { context in
            context.fill(CGRect(x: 0, y: 0, width: 160, height: 100))
        }
        guard let cg = image.cgImage else { throw Failure(detail: "No pointer canvas") }
        for platform in ["macos", "windows"] {
            let remote = Remote(preferences: defaults), sink = LayoutInput()
            sink.edits = []
            remote.attachFixture(sink)
            remote.fixtureEvent(.features(try PCFeatures(platform: platform, capabilities: ["input", "input-v1"],
                                                         splitMode: .desktop)))
            remote.fixtureEvent(.frame(PCFrame(sequence: 1, image: cg, x: 32, y: 40, visible: true)))
            let send = remote.routedInput
            var pad = PCFullScreenPad(bounds: CGRect(x: 0, y: 0, width: 810, height: 1080))
            for i in 0...192 {
                let y = 200 + CGFloat(min(i, 192 - i)) / 8
                pad.sample([CGPoint(x: 240, y: y)], at: Double(i) / 60, ending: i == 192).forEach(send)
                // Older cursor-only frames can arrive while moving or after a reversal.
                let oldY = 40 + max(0, min(i - 32, 224 - i)) / 8
                remote.frame = PCFrame(sequence: UInt32(i + 2), image: cg, x: 32, y: oldY, visible: true)
            }
            let path = Array(41...52) + Array((40...51).reversed())
            guard sink.edits == path.map({ .move(32, $0) }) else {
                throw Failure(detail: "Slow tablet motion lost its endpoint on " + platform)
            }
            guard remote.displayFrames.pointer?.y == 40, remote.mouseHover, remote.showPointer,
                  MobilePointing.allCases == [.mouse, .direct] else {
                throw Failure(detail: "Delayed cursor rollback or extra mode")
            }
            sink.edits = []
            remote.setMouseHover(false, generation: remote.inputGeneration)
            send(.relative(10, 10)) // stale closure
            remote.routedInput(.relative(4, 7))
            guard sink.edits == [], remote.displayFrames.pointer?.x == 36,
                  remote.displayFrames.pointer?.y == 47 else { throw Failure(detail: "Local hover escaped") }
            remote.routedInput(.button(1, true))
            remote.routedInput(.relative(1, 1))
            remote.routedInput(.button(1, false))
            guard sink.edits == [.click(36, 47, 1, true), .move(37, 48), .click(37, 48, 1, false)],
                  remote.setPointing(.direct, generation: remote.inputGeneration) else {
                throw Failure(detail: "Click or drag diverged from local pointer")
            }
            remote.setTouchShowsMouse(false, generation: remote.inputGeneration)
            let next = Remote(preferences: defaults)
            guard !remote.showPointer, !next.showPointer, next.mobilePointing == .direct, !next.mouseHover,
                  remote.setPointing(.mouse, generation: remote.inputGeneration), remote.showPointer,
                  !remote.mouseHover else { throw Failure(detail: "Modes did not keep independent settings") }
            defaults.removePersistentDomain(forName: suite)
        }
        print("Tablet slow motion and delayed echoes passed for both host platforms")
    }

    private static func checkKeyboardTouchPreference() throws {
        let suite = "HandyTouchPreference." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No input preferences") }
        defer { defaults.removePersistentDomain(forName: suite) }
        let image = UIGraphicsImageRenderer(size: CGSize(width: 160, height: 90)).image { _ in }
        guard let cg = image.cgImage else { throw Failure(detail: "Missing input canvas") }
        for enabled in [false, true] {
            if enabled { defaults.set(true, forKey: MobileInputPreferences.keyboardTouch) }
            for os in ["windows", "macos"] {
                for pointing in MobilePointing.allCases {
                    defaults.set(pointing.rawValue, forKey: "mobilePointing")
                    let remote = Remote(preferences: defaults), sink = LayoutInput()
                    sink.edits = []
                    remote.attachFixture(sink)
                    remote.fixtureEvent(.features(try PCFeatures(platform: os, capabilities: ["input", "input-v1"],
                                                                 splitMode: .desktop)))
                    remote.fixtureEvent(.frame(PCFrame(sequence: 1, image: cg, x: 16, y: 16, visible: true)))
                    guard remote.desktopPointerEnabled, remote.beginDirectTyping(generation: remote.inputGeneration)
                    else { throw Failure(detail: "No keyboard input target") }
                    for system in [true, false] {
                        if !system {
                            guard remote.setKeyboardDock(.computer, generation: remote.inputGeneration) else {
                                throw Failure(detail: "Cannot switch to computer keyboard")
                            }
                        }
                        guard remote.desktopPointerEnabled == enabled else {
                            throw Failure(detail: "Desktop hit surface ignores the keyboard setting \(os) \(pointing), system \(system), enabled \(enabled)")
                        }
                        let generation = remote.inputGeneration
                        let pointer = remote.typingPointer
                        pointer(.click(16, 16, 1, true))
                        pointer(.move(17, 18))
                        pointer(.click(17, 18, 1, false))
                        pointer(.scrollAt(x: 17, y: 18, vertical: 120, horizontal: 0))
                        pointer(.text("ignored"))
                        pointer(.key(86, true))
                        remote.zoomFromTouch(DesktopZoom(scale: 1.5), generation: generation)
                        guard sink.edits?.count == (enabled ? 4 : 0), remote.desktopZoom.scale == (enabled ? 1.5 : 1),
                              remote.inputGeneration == generation,
                              system ? remote.typingDirectly : remote.keyboardDock == .computer else {
                            throw Failure(detail: "Keyboard touch, zoom or input ownership mismatch")
                        }
                        sink.edits = []
                        if enabled {
                            let releases = sink.releases
                            pointer(.click(16, 16, 1, true))
                            guard sink.edits?.count == 1 else { throw Failure(detail: "Missing drag press") }
                            defaults.set(false, forKey: MobileInputPreferences.keyboardTouch)
                            remote.keyboardTouchPreferenceChanged()
                            remote.keyboardTouchPreferenceChanged()
                            pointer(.move(20, 21))
                            remote.routedInput(.click(20, 21, 1, true))
                            remote.zoomFromTouch(DesktopZoom(scale: 2), generation: generation)
                            guard sink.releases == releases + 1, sink.edits?.count == 1,
                                  !remote.desktopPointerEnabled, remote.desktopZoom.scale == 1.5,
                                  remote.inputGeneration == generation else {
                                throw Failure(detail: "Closing keyboard touch did not end only the active drag")
                            }
                            defaults.set(true, forKey: MobileInputPreferences.keyboardTouch)
                            remote.keyboardTouchPreferenceChanged()
                            pointer(.click(20, 21, 1, false))
                            guard sink.edits?.count == 1, remote.desktopPointerEnabled else {
                                throw Failure(detail: "A retired touch was replayed after enabling keyboard touch")
                            }
                            remote.typingPointer(.scrollAt(x: 20, y: 21, vertical: 120, horizontal: 0))
                            guard sink.edits?.count == 2 else { throw Failure(detail: "New touch was blocked") }
                            sink.edits = []
                        }
                        let saved = SavedShortcut(target: os == "macos" ? .mac : .windows, keys: [0])
                        guard remote.sendKeyboardKey(saved, generation: generation), sink.edits?.count == 2 else {
                            throw Failure(detail: "Keyboard key blocked by desktop input setting")
                        }
                        sink.edits = []
                    }
                    let stale = remote.typingPointer
                    guard remote.setKeyboardDock(.bar, generation: remote.inputGeneration),
                          remote.desktopPointerEnabled else { throw Failure(detail: "Parked bar still blocks input") }
                    stale(.click(16, 16, 1, true))
                    guard sink.edits == [] else { throw Failure(detail: "Pointer escaped retired keyboard") }
                }
            }
        }
        print("Controller-wide keyboard touch setting passed for both hosts, keyboards and pointer modes")
    }

    /// Never consult the general pasteboard or a real host. A delayed
    /// receipt must not paste into a different foreground or input interval.
    private static func checkRegionalInput() throws {
        let suite = "HandyRegionalKeyCheck." + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: suite) else { throw Failure(detail: "No regional key domain") }
        defer { prefs.removePersistentDomain(forName: suite) }
        guard let image = UIGraphicsImageRenderer(size: CGSize(width: 140, height: 90)).image(actions: { _ in }).cgImage
        else { throw Failure(detail: "No regional key frame") }
        let basic = ["input", "input-v1", PCKeys.fullCapability]
        for (platform, available) in [("windows", true), ("macos", false), ("macos", true)] {
            let remote = Remote(preferences: prefs)
            let sink = LayoutInput()
            sink.edits = []
            remote.attachFixture(sink)
            remote.fixtureEvent(.features(try PCFeatures(platform: platform,
                capabilities: basic + (available ? [PCKeys.regionalCapability] : []), splitMode: .desktop)))
            remote.fixtureEvent(.frame(PCFrame(sequence: 1, image: image, x: 30, y: 25, visible: true)))
            let previous = remote.inputGeneration
            guard remote.beginDirectTyping(generation: previous),
                  remote.setKeyboardDock(.computer, generation: remote.inputGeneration) else {
                throw Failure(detail: "Could not open regional keyboard")
            }
            let token = remote.inputGeneration
            guard !remote.sendRegionalKey(10, modifiers: [], generation: previous),
                  !remote.sendRegionalKey(10, modifiers: [0], generation: token),
                  !remote.sendRegionalKey(10, modifiers: [60, 60], generation: token),
                  !remote.sendRegionalKey(0, modifiers: [], generation: token),
                  sink.edits == [] else { throw Failure(detail: "Unsafe regional input") }
            let supported = available && platform == "macos"
            for position: UInt16 in [10, 93, 94, 102, 104] {
                sink.edits = []
                guard let code = PCKeys.regionalCode(position), let shift = PCKeys.scanCode(60),
                      remote.sendRegionalKey(position, modifiers: [60], generation: token) == supported else {
                    throw Failure(detail: "Wrong regional capability")
                }
                let wanted: [PCInput] = supported ? [.key(shift, true), .key(code, true),
                                                       .key(code, false), .key(shift, false)] : []
                guard sink.edits == wanted else { throw Failure(detail: "Lost modifier identity or key-up") }
            }
            sink.edits = []
            _ = remote.setKeyboardDock(.bar, generation: token)
            guard !remote.sendRegionalKey(10, modifiers: [], generation: remote.inputGeneration),
                  sink.edits == [] else { throw Failure(detail: "Dismissed keyboard sent regional input") }
            remote.disconnect()
        }
        print("Mac ISO/JIS input negotiation, modifier ordering, stale events and closed keyboard passed")
    }

    private static func checkDesktopCopies(_ cg: CGImage, _ defaults: UserDefaults) throws {
        for platform in ["windows", "macos"] {
            let mac = platform == "macos"
            let remote = Remote(preferences: defaults), sink = LayoutInput()
            let features = try PCFeatures(platform: platform, capabilities: ["input", "input-v1", "clipboard-v1"],
                                          splitMode: .desktop)
            let paste = PCKeys.chord(RemoteEditingKey.paste.codes(mac: mac))
            var revision = 5, reads = 0, writes = 0
            var receipt: CheckedContinuation<Void, Never>?
            defer { receipt?.resume(); remote.disconnect() }
            remote.testClipboardRevision = { revision }
            remote.testClipboardRead = { reads += 1; return "mobile" }
            remote.testClipboardWrite = { _ in writes += 1; await withCheckedContinuation { receipt = $0 } }
            remote.attachFixture(sink)
            remote.fixtureEvent(.features(features))
            remote.fixtureEvent(.frame(PCFrame(sequence: 1, image: cg, x: 1, y: 2, visible: true)))
            guard !remote.needsWindowsClipboardWrite else { throw Failure(detail: "Imported pre-session content") }
            func checkNative(_ entry: String) throws {
                let before = reads
                sink.edits = []
                remote.routedPaste()
                remote.routedPaste()
                guard sink.edits == paste + paste, reads == before, remote.pasteNotice == nil,
                      !remote.needsWindowsClipboardWrite else {
                    throw Failure(detail: "Stale mobile board after " + entry + " on " + platform)
                }
            }
            sink.edits = []
            if !mac { try checkNative("pre-session tablet text or a Windows menu copy") }
            let modifiers: [UInt16] = mac ? [55, 54] : [59, 62]
            let target: SavedShortcut.Target = mac ? .mac : .windows
            for (side, usage) in zip(modifiers, mac ? [0xe3, 0xe7] : [0xe0, 0xe4]) {
                revision += 1
                guard remote.needsWindowsClipboardWrite == !mac else {
                    throw Failure(detail: "New mobile copy missed by physical Ctrl+V")
                }
                var keyboard = PCHardwareKeyboard(command: .system)
                let send = remote.routedInput
                keyboard.press(usage).forEach(send)
                keyboard.press(0x06, modifiers: mac ? .command : .control).forEach(send)
                keyboard.lift(0x06).forEach(send)
                keyboard.lift(usage).forEach(send)
                try checkNative("external keyboard copy")
                revision += 1
                guard remote.beginDirectTyping(generation: remote.inputGeneration),
                      try remote.sendDirect(.key(.copy), generation: remote.inputGeneration) else {
                    throw Failure(detail: "Direct copy unavailable")
                }
                try checkNative("direct copy")
                revision += 1
                guard remote.setKeyboardDock(.computer, generation: remote.inputGeneration),
                      remote.sendKeyboardKey(SavedShortcut(target: target, keys: [side, 7]),
                                             generation: remote.inputGeneration, keycap: true) else {
                    throw Failure(detail: "Computer keycap cut unavailable")
                }
                try checkNative("virtual cut")
                remote.releaseInputs()
            }
            // Losing the grant invalidates the copy and any pending routing.
            let retired = remote.routedPaste
            let denied = try PCFeatures(platform: platform, capabilities: ["input", "input-v1"], splitMode: .desktop)
            remote.fixtureEvent(.features(denied))
            sink.edits = []
            retired()
            guard reads == 0, sink.edits == [], !remote.needsWindowsClipboardWrite else {
                throw Failure(detail: "Clipboard shortcut outlived grant")
            }
            remote.fixtureEvent(.features(features))
            retired()
            guard reads == 0, sink.edits == [] else {
                throw Failure(detail: "Old Paste callback used a replacement grant on " + platform)
            }
            // A modified command and a held key from a retired route must not
            // claim a copy. The only valid write is still pending when Cut wins.
            revision += 1
            remote.chord([mac ? 91 : 17, 16, 67])
            remote.input(.key(mac ? 91 : 17, true))
            remote.releaseInputs()
            remote.chord([67])
            sink.edits = []
            remote.routedPaste()
            let deadline = ProcessInfo.processInfo.systemUptime + 2
            while receipt == nil, ProcessInfo.processInfo.systemUptime < deadline {
                RunLoop.current.run(until: Date().addingTimeInterval(0.01))
            }
            guard reads == 1, writes == 1, receipt != nil, sink.edits == [] else {
                throw Failure(detail: "Modified or stale copy took ownership on " + platform)
            }
            remote.chord(RemoteEditingKey.cut.codes(mac: mac))
            sink.edits = []
            receipt?.resume()
            receipt = nil
            RunLoop.current.run(until: Date().addingTimeInterval(0.03))
            guard sink.edits == [] else { throw Failure(detail: "Late receipt pasted over Cut") }
            try checkNative("cut during mobile write")
            guard remote.beginDirectTyping(generation: remote.inputGeneration),
                  remote.setKeyboardDock(.computer, generation: remote.inputGeneration) else {
                throw Failure(detail: "Missing explicit mobile keyboard")
            }
            // iOS 15's named Paste from this device button must still obey its label.
            let header = ComputerKeyHeader(remote: remote, generation: remote.inputGeneration,
                                           keys: .constant(ComputerKeys()))
            sink.edits = []
            remote.testClipboardWrite = { _ in writes += 1 }
            guard header.paste(), reads == 2, sink.edits == [] else {
                throw Failure(detail: "Explicit local button pasted desktop data on " + platform)
            }
            let limit = ProcessInfo.processInfo.systemUptime + 2
            while sink.edits == [], ProcessInfo.processInfo.systemUptime < limit {
                RunLoop.current.run(until: Date().addingTimeInterval(0.01))
            }
            guard writes == 2, sink.edits == paste else {
                throw Failure(detail: "Explicit mobile write lost its one paste")
            }
        }
        print("Desktop copy ownership, left/right physical keys, cut, pending receipt and explicit mobile button passed")
    }

    private static func checkDesktopPaste() throws {
        try checkRegionalInput()
        let suite = "HandyPasteFixture." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No paste domain") }
        defaults.set(true, forKey: MobileInputPreferences.keyboardTouch)
        defer { defaults.removePersistentDomain(forName: suite) }
        let image = UIGraphicsImageRenderer(size: CGSize(width: 180, height: 120)).image { _ in }
        guard let cg = image.cgImage else { throw Failure(detail: "Missing paste canvas") }
        try checkRetiredKeyboardActions(cg, defaults)
        try checkDesktopCopies(cg, defaults)
        let sample = "\n  第一行🙂  \r\n\r\n\tsecond  line \n\n\n" + String(repeating: "  缩进　e\u{301}  \t\n\n", count: 64)
        func waitFor(_ condition: () -> Bool) {
            let deadline = ProcessInfo.processInfo.systemUptime + 2
            while !condition(), ProcessInfo.processInfo.systemUptime < deadline {
                RunLoop.current.run(until: Date().addingTimeInterval(0.01))
            }
        }
        let board = UIPasteboard.withUniqueName()
        defer { UIPasteboard.remove(withName: board.name) }
        board.setItems([["public.utf8-plain-text": sample]], options: [.localOnly: true])
        guard let literal = DeviceClipboard.localText(from: board), literal.utf8.elementsEqual(sample.utf8) else {
            throw Failure(detail: "The private mobile pasteboard changed the text")
        }
        board.setItems([["public.utf8-plain-text": Data(sample.utf8),
                         "public.html": Data("<p>formatted</p>".utf8)]], options: [.localOnly: true])
        guard let plain = DeviceClipboard.localText(from: board), plain.utf8.elementsEqual(sample.utf8) else {
            throw Failure(detail: "Expected literal UTF-8 from a multiformat pasteboard")
        }
        var typed: [DirectEdit] = []
        let textOnly = DirectTextField(allowDeletion: false, onFocusLost: {}, active: { _ in true }) {
            typed.append($0)
            return true
        }
        textOnly.paste(itemProviders: [NSItemProvider(object: sample as NSString)])
        waitFor { !typed.isEmpty }
        guard typed.count == 1, case .commit(let pasted) = typed.first,
              pasted.utf8.elementsEqual(sample.utf8), textOnly.text?.isEmpty != false else {
            throw Failure(detail: "Text-only Paste expected \(sample.utf8.count) bytes once, got \(typed.count) edits and \(textOnly.text?.utf8.count ?? 0) pending bytes")
        }
        typed.removeAll()
        textOnly.insertText(sample)
        guard typed == [.commit(sample)] else { throw Failure(detail: "Multiline text-only input used the clipboard") }
        textOnly.finish()

        // iPad's system keyboard can supply a bulk UIKeyInput insertion
        // rather than invoking the dedicated app button or paste(_:).
        var aliases: [DirectEdit] = []
        let control = DirectTextField(allowDeletion: true, pasteSource: .local,
                                      onFocusLost: {}, active: { _ in true }) { aliases.append($0); return true }
        control.controlKeys = PCKeyLayout().controlEditingKeys(mac: true)
        guard control.controlKeys == ["v": .paste] else {
            throw Failure(detail: "Mac terminal commands were reinterpreted")
        }
        guard let command = control.keyCommands?.first(where: { $0.input == "v" && $0.modifierFlags == .control })
        else { throw Failure(detail: "Missing Ctrl+V while typing on Mac") }
        _ = control.perform(command.action, with: command)
        control.controlKeys = [:]
        _ = control.perform(command.action, with: command)
        guard aliases == [.key(.paste)] else { throw Failure(detail: "Stale or duplicate Control paste") }
        aliases = []
        control.controlKeys = PCKeyLayout().controlEditingKeys(mac: false)
        for letter in ["c", "v", "x", "v"] {
            guard let key = control.keyCommands?.first(where: { $0.input == letter && $0.modifierFlags == .control })
            else { throw Failure(detail: "Missing Windows Ctrl+" + letter + " while typing") }
            _ = control.perform(key.action, with: key)
        }
        guard aliases == [.key(.copy), .key(.paste), .key(.cut), .key(.paste)] else {
            throw Failure(detail: "Windows editing commands did not follow the current desktop")
        }
        var custom = PCKeyLayout()
        custom[8] = 0
        guard custom.controlEditingKeys(mac: false) == ["v": .paste, "x": .cut] else {
            throw Failure(detail: "Custom C mapping was shadowed")
        }
        custom[62] = 58
        guard custom.controlEditingKeys(mac: false).isEmpty else { throw Failure(detail: "Mapped Ctrl was shadowed") }
        control.finish()

        var bulk: [DirectEdit] = []
        let system = DirectTextField(allowDeletion: true, pasteSource: .local,
                                     onFocusLost: {}, active: { _ in true }) { bulk.append($0); return true }
        system.insertText(sample)
        waitFor { !bulk.isEmpty }
        RunLoop.current.run(until: Date().addingTimeInterval(0.02))
        let original = bulk.first.flatMap { edit -> String? in
            switch edit {
            case .commit(let value), .pasteText(let value): return value
            case .key: return nil
            }
        }
        guard bulk.count == 1, original?.utf8.elementsEqual(sample.utf8) == true else {
            func counts(_ text: String) -> [Int] {
                [10, 13, 9, 32].map { byte in text.utf8.filter { $0 == byte }.count }
            }
            throw Failure(detail: "System insertion LF/CR/tab/space \(counts(sample)) to \(counts(original ?? "")), \(bulk.count) edits")
        }
        guard bulk.first == .pasteText(sample) else {
            throw Failure(detail: "System multiline insertion would reach a chat field as individual key events")
        }
        for raw in ["\n\n", "\n\n\n\n\n\n\n\n", "   甲  乙  ", "\t缩进\n\n\n"] {
            bulk.removeAll()
            system.insertText(raw)
            guard bulk == [.pasteText(raw)], system.text?.isEmpty != false else {
                throw Failure(detail: "Lost a spacing-only or multiline insertion")
            }
        }
        bulk.removeAll()
        let start = system.beginningOfDocument
        guard let empty = system.textRange(from: start, to: start) else { throw Failure(detail: "Missing input range") }
        system.replace(empty, withText: sample)
        guard bulk == [.pasteText(sample)] else { throw Failure(detail: "System replacement changed text") }
        bulk.removeAll()
        system.insertText("ordinary candidate")
        waitFor { !bulk.isEmpty }
        guard bulk == [.commit("ordinary candidate")] else { throw Failure(detail: "Ordinary IME used clipboard") }
        system.finish()
        system.insertText(sample)
        guard bulk.count == 1 else { throw Failure(detail: "Insertion escaped a retired keyboard") }

        var fieldEdits: [DirectEdit] = []
        let field = DirectTextField(allowDeletion: true, pasteSource: .local,
                                    onFocusLost: {}, active: { _ in true }) { fieldEdits.append($0); return true }
        var deniedEvents: [DirectEdit] = []
        let denied = DirectTextField(allowDeletion: true, pasteSource: .unavailable,
                                     onFocusLost: {}, active: { _ in true }) { deniedEvents.append($0); return false }
        denied.paste(itemProviders: [NSItemProvider(object: sample as NSString)])
        denied.insertText(sample)
        field.paste(nil)
        field.paste(itemProviders: [NSItemProvider(object: sample as NSString)])
        waitFor { fieldEdits.count == 2 }
        guard deniedEvents == [.key(.paste), .key(.paste)], denied.text?.isEmpty != false,
              fieldEdits == [.key(.paste), .pasteText(sample)] else {
            throw Failure(detail: "Native paste and explicit item-provider text did not share the keyboard path")
        }
        fieldEdits = []
        var hides = 0
        let desktop = DirectTextField(allowDeletion: true, pasteSource: .local,
                                      onKeyboardHide: { hides += 1 }, onFocusLost: {}, active: { _ in true }) {
            fieldEdits.append($0)
            return true
        }
        guard desktop.inputAccessoryView == nil else { throw Failure(detail: "Unexpected desktop accessory") }
        desktop.paste(nil)
        desktop.paste(itemProviders: [NSItemProvider(object: sample as NSString)])
        waitFor { fieldEdits.count == 2 }
        guard fieldEdits == [.key(.paste), .pasteText(sample)] else {
            throw Failure(detail: "Removing preset keys broke explicit local paste")
        }
        desktop.setMarkedText("han", selectedRange: NSRange(location: 3, length: 0))
        guard !desktop.prepareShortcut() else { throw Failure(detail: "Shortcut sent during composition") }
        desktop.setMarkedText("汉", selectedRange: NSRange(location: 1, length: 0))
        desktop.unmarkText()
        guard desktop.prepareShortcut(), fieldEdits.last == .commit("汉") else {
            throw Failure(detail: "Shortcut overtook committed text")
        }
        let center = NotificationCenter.default
        center.post(name: UIResponder.keyboardDidHideNotification, object: nil)
        center.post(name: UIResponder.keyboardWillShowNotification, object: nil)
        center.post(name: UIResponder.keyboardDidHideNotification, object: nil)
        center.post(name: UIResponder.keyboardWillShowNotification, object: nil)
        RunLoop.current.run(until: Date().addingTimeInterval(0.19))
        guard hides == 0 else { throw Failure(detail: "Rotation dismissed keyboard") }
        center.post(name: UIResponder.keyboardDidHideNotification, object: nil)
        waitFor { hides == 1 }
        guard hides == 1, fieldEdits.count == 3 else { throw Failure(detail: "IME hide did not park the bar") }
        desktop.finish()
        // First action on a new desktop, before any successful mobile write.
        // The iPad can be empty or still contain an unrelated unsent copy.
        for initial in [nil, "old mobile text"] as [String?] {
            let remote = Remote(preferences: defaults), sink = LayoutInput()
            defer { remote.disconnect() }
            sink.edits = []
            var revision = 22, reads = 0, writes: [String] = []
            remote.testClipboardRevision = { revision }
            remote.testClipboardRead = { reads += 1; return revision == 23 ? initial : sample }
            remote.testClipboardWrite = { writes.append($0.text) }
            remote.attachFixture(sink)
            remote.fixtureEvent(.features(try PCFeatures(platform: "windows",
                capabilities: ["input", "input-v1", "clipboard-v1"], splitMode: .desktop)))
            remote.fixtureEvent(.frame(PCFrame(sequence: 1, image: cg, x: 1, y: 2, visible: true)))
            let copy = SavedShortcut(target: .windows, keys: [59, 8])
            let paste = SavedShortcut(target: .windows, keys: [59, 9])
            let chord = PCKeys.chord([17, 86])
            revision += 1 // A newer, still unsent tablet copy exists before Ctrl+C.
            guard remote.beginShortcuts(generation: remote.inputGeneration),
                  remote.sendSavedShortcut(copy, generation: remote.inputGeneration),
                  sink.edits == copy.events(mac: false) else { throw Failure(detail: "Windows copy was lost") }
            sink.edits = []
            guard remote.sendSavedShortcut(paste, generation: remote.inputGeneration),
                  sink.edits == chord, reads == 0, writes.isEmpty, remote.pasteNotice == nil else {
                throw Failure(detail: "First Windows Ctrl+C then Ctrl+V tried the iPad clipboard")
            }
            revision += 1
            sink.edits = []
            guard remote.sendSavedShortcut(paste, generation: remote.inputGeneration),
                  sink.edits == [] else { throw Failure(detail: "New iPad copy skipped its receipt") }
            waitFor { sink.edits?.isEmpty == false }
            guard sink.edits == chord, reads == 1, writes == [sample] else {
                throw Failure(detail: "New iPad copy did not take precedence after Windows Ctrl+C")
            }
        }
        for platform in ["macos", "windows"] {
            let remote = Remote(preferences: defaults), sink = LayoutInput()
            sink.edits = []
            remote.attachFixture(sink)
            let input = ["input", "input-v1"]
            let plain = try PCFeatures(platform: platform, capabilities: input, splitMode: .desktop)
            let clipboard = try PCFeatures(platform: platform, capabilities: input + ["clipboard-v1"], splitMode: .desktop)
            remote.fixtureEvent(.features(plain))
            remote.fixtureEvent(.frame(PCFrame(sequence: 1, image: cg, x: 32, y: 40, visible: true)))
            var reads = 0, writes: [String] = []
            func read() -> String? { reads += 1; return sample }
            remote.testClipboardWrite = { value in writes.append(value.text) }
            guard !remote.pasteLocal(generation: remote.inputGeneration, read: read), reads == 0,
                  remote.pasteNotice != nil else { throw Failure(detail: "Unapproved clipboard read") }
            // These buttons all represent the same user intent as system ⌘V.
            // Test the actual key paths, not just the paste helper.
            let mac = platform == "macos"
            let chord = PCKeys.chord([mac ? 91 : 17, 86])
            let paste = SavedShortcut(target: mac ? .mac : .windows, keys: [mac ? 55 : 59, 9])
            remote.testClipboardRead = read
            guard remote.beginDirectTyping(generation: remote.inputGeneration),
                  remote.setKeyboardDock(.computer, generation: remote.inputGeneration),
                  !remote.sendKeyboardKey(paste, generation: remote.inputGeneration),
                  sink.edits == [], reads == 0 else {
                throw Failure(detail: "Virtual paste sent remote keys without clipboard permission on " + platform)
            }
            remote.fixtureEvent(.features(clipboard))
            for side in [true, false] {
                var button = paste
                if !side { button.keys[0] = mac ? 54 : 62 }
                guard remote.sendKeyboardKey(button, generation: remote.inputGeneration),
                      sink.edits == [] else { throw Failure(detail: "Virtual paste raced the write on " + platform) }
                waitFor { sink.edits?.isEmpty == false }
                guard sink.edits == chord, writes.last?.utf8.elementsEqual(sample.utf8) == true else {
                    throw Failure(detail: "Virtual keyboard did not paste the local text on " + platform)
                }
                sink.edits = []
            }
            if mac {
                for side: UInt16 in [59, 62] {
                    let controlV = SavedShortcut(target: .mac, keys: [side, 9])
                    guard remote.sendKeyboardKey(controlV, generation: remote.inputGeneration, keycap: true),
                          sink.edits == [] else { throw Failure(detail: "Ctrl+V bypassed clipboard receipt") }
                    waitFor { sink.edits?.isEmpty == false }
                    guard sink.edits == chord else { throw Failure(detail: "Ctrl+V did not deliver Mac Paste") }
                    sink.edits = []
                }
            }
            guard remote.setKeyboardDock(.bar, generation: remote.inputGeneration),
                  remote.sendKeyboardKey(paste, generation: remote.inputGeneration), sink.edits == [] else {
                throw Failure(detail: "Shortcut bar used the remote clipboard on " + platform)
            }
            waitFor { sink.edits?.isEmpty == false }
            guard sink.edits == chord else { throw Failure(detail: "Shortcut bar missed the paste receipt") }
            sink.edits = []
            guard remote.beginShortcuts(generation: remote.inputGeneration),
                  remote.sendSavedShortcut(paste, generation: remote.inputGeneration), sink.edits == [] else {
                throw Failure(detail: "Saved paste bypassed the local clipboard on " + platform)
            }
            waitFor { sink.edits?.isEmpty == false }
            let expectedReads = mac ? 6 : 4
            guard sink.edits == chord, reads == expectedReads, writes == Array(repeating: sample, count: expectedReads) else {
                throw Failure(detail: "Saved paste missed a receipt or duplicated input on " + platform)
            }
            sink.edits = []
            if mac {
                let literal = SavedShortcut(target: .mac, keys: [59, 9])
                guard remote.sendSavedShortcut(literal, generation: remote.inputGeneration),
                      sink.edits == literal.events(mac: true), reads == expectedReads else {
                    throw Failure(detail: "A custom literal Mac Ctrl+V was reinterpreted")
                }
                sink.edits = []
            }
            var modified = paste
            modified.keys.insert(56, at: 1)
            guard remote.sendSavedShortcut(modified, generation: remote.inputGeneration),
                  sink.edits == modified.events(mac: mac), reads == expectedReads else {
                throw Failure(detail: "Modified V chord was intercepted on " + platform)
            }
            remote.endShortcuts(generation: remote.inputGeneration)
            remote.testClipboardRead = nil
            writes = []
            reads = 0
            sink.edits = []
            let initial = remote.inputGeneration
            guard !remote.pasteLocal(generation: initial, read: { nil }),
                  !remote.pasteLocal(generation: initial, read: { String(repeating: "a", count: 16_385) }),
                  remote.pasteLocal(generation: initial, read: read),
                  !remote.pasteLocal(generation: initial, read: read),
                  sink.edits == [], reads == 1, writes.isEmpty else { throw Failure(detail: "Bad paste gate") }
            waitFor { sink.edits?.isEmpty == false }
            guard sink.edits == chord, writes == [sample], remote.pasteNotice == nil else {
                throw Failure(detail: "Clipboard receipt did not trigger exactly one paste on " + platform)
            }
            sink.edits = []
            remote.testClipboardWrite = { _ in throw PCClipboardError.unconfirmed }
            guard remote.pasteLocal(generation: initial, read: read) else { throw Failure(detail: "Paste stuck") }
            waitFor { remote.pasteNotice != nil }
            guard sink.edits == [], remote.pasteNotice != nil else { throw Failure(detail: "Pasted stale remote text") }
            let zoom = DesktopZoom(scale: 2.3)
            remote.zoomFromTouch(zoom, generation: initial)
            guard remote.desktopZoom == zoom, remote.beginDirectTyping(generation: initial),
                  remote.desktopZoom == DesktopZoom(),
                  !remote.pasteLocal(generation: initial, read: read), reads == 2 else {
                throw Failure(detail: "Opening keyboard changed paste interval or lost fit")
            }
            let token = remote.inputGeneration, pointer = remote.typingPointer
            pointer(.relative(1, 2)); pointer(.key(86, true)); pointer(.text("ignored"))
            pointer(.button(1, true)); pointer(.button(1, false))
            guard sink.edits == [.move(33, 42), .click(33, 42, 1, true), .click(33, 42, 1, false)] else {
                throw Failure(detail: "Wrong pointer events while typing")
            }
            sink.edits = []
            remote.testClipboardWrite = { value in writes.append(value.text) }
            guard try remote.sendDirect(.pasteText(sample), generation: token) else { throw Failure(detail: "Key paste") }
            waitFor { sink.edits?.isEmpty == false }
            guard writes == [sample, sample], sink.edits == chord else { throw Failure(detail: "Virtual key paste") }
            sink.edits = []
            remote.endDirectTyping(generation: token)
            pointer(.relative(1, 1))
            guard remote.desktopZoom == zoom, sink.edits == [] else { throw Failure(detail: "Keyboard did not retire") }
            var pending: CheckedContinuation<Void, Never>?
            remote.testClipboardWrite = { _ in await withCheckedContinuation { pending = $0 } }
            for revoke in [true, false] {
                guard remote.pasteLocal(generation: remote.inputGeneration, read: read) else {
                    throw Failure(detail: "Delayed paste was refused")
                }
                waitFor { pending != nil }
                guard let response = pending, sink.edits == [] else { throw Failure(detail: "Early paste") }
                pending = nil
                if revoke { remote.fixtureEvent(.features(plain)) } else { remote.sceneActivity(false) }
                response.resume()
                RunLoop.current.run(until: Date().addingTimeInterval(0.04))
                guard sink.edits == [] else { throw Failure(detail: "Stale paste receipt escaped") }
                if revoke { remote.fixtureEvent(.features(clipboard)) }
            }
            guard !remote.pasteLocal(generation: remote.inputGeneration, read: read), reads == 4 else {
                throw Failure(detail: "Background clipboard read")
            }
        }
        // A system keyboard supplies the literal text, whereas a hardware
        // shortcut carries no text. Only join an identical in-flight mirror.
        let peer = Remote(preferences: defaults), output = LayoutInput()
        var revision = 1, writes = 0
        var receipt: CheckedContinuation<Void, Never>?
        output.edits = []
        peer.testClipboardRevision = { revision }
        peer.testClipboardRead = { sample }
        peer.testClipboardWrite = { text in
            guard text.text.utf8.elementsEqual(sample.utf8) else { throw Failure(detail: "Mirror changed text") }
            writes += 1
            await withCheckedContinuation { receipt = $0 }
        }
        peer.attachPairedFixture(output, host: "192.0.2.34", pin: String(repeating: "a", count: 64))
        defer { receipt?.resume(); peer.disconnect() }
        peer.fixtureEvent(.features(try PCFeatures(platform: "macos", capabilities: ["input", "input-v1", "clipboard-v1"],
                                                   splitMode: .desktop)))
        peer.fixtureEvent(.frame(PCFrame(sequence: 1, image: cg, x: 1, y: 2, visible: true)))
        guard peer.beginDirectTyping(generation: peer.inputGeneration) else { throw Failure(detail: "No desktop IME") }
        let generation = peer.inputGeneration
        peer.clipboardPreferenceChanged()
        revision += 1
        peer.clipboardChanged()
        waitFor { receipt != nil }
        guard peer.testSyncPending, receipt != nil, writes == 1 else { throw Failure(detail: "Missing mirror") }
        guard try !peer.sendDirect(.pasteText(sample.precomposedStringWithCanonicalMapping), generation: generation),
              try peer.sendDirect(.pasteText(sample), generation: generation),
              try !peer.sendDirect(.pasteText(sample), generation: generation),
              output.edits == [], writes == 1 else {
            throw Failure(detail: "System paste must join the identical clipboard write once and wait")
        }
        receipt?.resume()
        receipt = nil
        waitFor { !peer.testSyncPending }
        guard writes == 1, output.edits == PCKeys.chord(RemoteEditingKey.paste.codes(mac: true)) else {
            throw Failure(detail: "System paste during sync did not produce exactly one shortcut")
        }
        var replayReads = 0
        peer.testClipboardRead = { replayReads += 1; return sample }
        peer.testClipboardWrite = { _ in writes += 1 }
        output.edits = []
        guard peer.pasteShortcut(generation: generation), replayReads == 0, writes == 1,
              output.edits == PCKeys.chord(RemoteEditingKey.paste.codes(mac: true)) else {
            throw Failure(detail: "A confirmed mirror must not overwrite a newer Mac menu copy")
        }
        revision += 1
        peer.clipboardChanged()
        guard try peer.sendDirect(.key(.copy), generation: generation) else {
            throw Failure(detail: "Copy while foreground mirror was queued")
        }
        output.edits = []
        peer.clipboardChanged()
        RunLoop.current.run(until: Date().addingTimeInterval(0.15))
        guard try peer.sendDirect(.key(.paste), generation: generation), replayReads == 0, writes == 1,
              output.edits == PCKeys.chord(RemoteEditingKey.paste.codes(mac: true)) else {
            throw Failure(detail: "A debounced foreground mirror overtook Mac copy")
        }
        peer.disconnect()

        for platform in ["macos", "windows"] {
            let controller = Remote(preferences: defaults), sink = LayoutInput()
            sink.edits = []
            defer { controller.disconnect() }
            var counter = 101, reads = 0, writes = 0
            controller.testClipboardRevision = { counter }
            controller.testClipboardRead = { reads += 1; return sample }
            controller.testClipboardWrite = { _ in writes += 1 }
            controller.attachFixture(sink)
            controller.fixtureEvent(.features(try PCFeatures(platform: platform,
                capabilities: ["input", "input-v1", "clipboard-v1"], splitMode: .desktop)))
            controller.fixtureEvent(.frame(PCFrame(sequence: 1, image: cg, x: 1, y: 2, visible: true)))
            let shortcut = PCKeys.chord(RemoteEditingKey.paste.codes(mac: platform == "macos"))
            counter += 1 // The user copies a new mobile value on this live desktop.
            for i in 0..<4 {
                if i == 3 { counter += 1 }
                sink.edits = []
                guard controller.pasteShortcut(generation: controller.inputGeneration) else {
                    throw Failure(detail: "Missing explicit shortcut on " + platform)
                }
                waitFor { sink.edits?.isEmpty == false }
                let expected = i == 3 ? 2 : 1
                guard sink.edits == shortcut, reads == expected, writes == expected else {
                    throw Failure(detail: "Replayed a confirmed revision on " + platform)
                }
            }
            // A newer system copy during the read or receipt invalidates this shortcut.
            sink.edits = []
            counter += 1
            controller.testClipboardRead = { counter += 1; return sample }
            guard !controller.pasteShortcut(generation: controller.inputGeneration), writes == 2 else {
                throw Failure(detail: "Accepted changing clipboard data on " + platform)
            }
            controller.testClipboardRead = { sample }
            controller.testClipboardWrite = { _ in writes += 1; counter += 1 }
            guard controller.pasteShortcut(generation: controller.inputGeneration) else {
                throw Failure(detail: "Failed to start receipt check on " + platform)
            }
            waitFor { writes == 3 }
            guard writes == 3, sink.edits == [] else {
                throw Failure(detail: "A stale receipt injected a key on " + platform)
            }
        }
        print("Mobile shortcuts preserved newer Mac and Windows menu copies, stale receipts cancelled")
        print("Explicit local paste, concurrent sync, confirmation, keyboard pointer, revocation and delayed replies passed")
    }

    private static func checkWindowsResolution() throws {
        let suite = "HandyWindowsSize." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No resize domain") }
        defer { defaults.removePersistentDomain(forName: suite) }
        let remote = Remote(preferences: defaults), sink = LayoutInput()
        remote.attachFixture(sink)
        let caps = ["input", "input-v1", "reconfigure", "display-mode", "viewport"]
        let windows = try PCFeatures(platform: "windows", capabilities: caps, splitMode: .desktop)
        let image = UIGraphicsImageRenderer(size: CGSize(width: 144, height: 108)).image { _ in }
        guard let cg = image.cgImage else { throw Failure(detail: "No resize sample") }
        remote.fixtureEvent(.features(try PCFeatures(platform: "macos", capabilities: caps, splitMode: .desktop)))
        remote.fixtureEvent(.frame(PCFrame(sequence: 1, image: cg, x: 1, y: 2, visible: true)))
        let old = remote.inputGeneration
        guard !remote.changeDisplayResolution(.hd, generation: old) else { throw Failure(detail: "Mac resized") }
        remote.fixtureEvent(.features(windows))
        guard remote.changeDisplayResolution(.tablet, generation: old),
              !remote.changeDisplayResolution(.hd, generation: old),
              remote.beginDirectTyping(generation: remote.inputGeneration),
              !remote.changeDisplayResolution(.hd, generation: remote.inputGeneration) else {
            throw Failure(detail: "Resolution accepted a stale choice")
        }
        remote.endDirectTyping(generation: remote.inputGeneration)
        var metrics = PCMetrics()
        metrics.requestedResolution = .tablet
        metrics.reportedResolution = PCDisplayResult(width: 1280, height: 960, adapted: true, reason: "nearest_mode")
        remote.fixtureEvent(.metrics(metrics))
        guard !remote.changeDisplayResolution(.tablet, generation: remote.inputGeneration),
              remote.changeDisplayResolution(.original, generation: remote.inputGeneration) else {
            throw Failure(detail: "Could not restore the desktop")
        }
        metrics.reportedResolution = PCDisplayResult(width: 1920, height: 1080, adapted: false, reason: "user_changed")
        remote.fixtureEvent(.metrics(metrics))
        guard !remote.canChangeDisplayResolution, sink.resolutions == [.tablet, .original] else {
            throw Failure(detail: "Remote desktop overrode a local change")
        }
        print("Resolution menu, stale input, local changes and restore passed")
    }

    /// Use the same paired desktop for a transient overlay, suspension and a
    /// tab change. Count calls made by the UI, not transport-internal resets.
    private static func checkRoundTrip() throws {
        for platform in ["windows", "macos"] {
            let suite = "HandyReturnCheck." + UUID().uuidString
            guard let defaults = ReturnDefaults(suiteName: suite) else { throw Failure(detail: "No profile") }
            defer { defaults.removePersistentDomain(forName: suite); PictureStore.binding = nil }
            let pin = String(repeating: "48", count: 32), host = "192.0.2.9"
            PictureStore.binding = pin
            defaults.set([host], forKey: "devices")
            defaults.set(true, forKey: MobileInputPreferences.keyboardTouch)
            let peer = Remote(store: PictureStore.self, preferences: defaults)
            let desk = ControllerWorkspace(initial: peer), id = desk.current.id
            desk.sceneChanged(.active)
            let startupReads = defaults.reads
            let sink = LayoutInput()
            sink.edits = []
            peer.attachPairedFixture(sink, host: host, pin: pin)
            peer.fixtureEvent(.features(try PCFeatures(platform: platform,
                capabilities: ["input", "input-v1", "display-pause-v1"], splitMode: .desktop)))
            guard let image = UIGraphicsImageRenderer(size: CGSize(width: 160, height: 90))
                .image(actions: { _ in }).cgImage else { throw Failure(detail: "No frame") }
            let frame = PCFrame(sequence: 1, image: image, x: 32, y: 40, visible: true)
            peer.fixtureEvent(.frame(frame))
            desk.synchronize(id)
            var changes: [KeyboardDock] = []
            let observer = peer.$keyboardDock.dropFirst().sink { changes.append($0) }
            defer { observer.cancel() }
            guard peer.beginDirectTyping(generation: peer.inputGeneration),
                  peer.setKeyboardDock(.bar, generation: peer.inputGeneration),
                  peer.setKeyboardDock(.collapsed, generation: peer.inputGeneration) else {
                throw Failure(detail: "Keyboard could not be parked")
            }
            peer.releaseTouchesKeepingBar()
            guard peer.setKeyboardDock(.bar, generation: peer.inputGeneration),
                  peer.setKeyboardDock(.computer, generation: peer.inputGeneration) else {
                throw Failure(detail: "Keyboard could not be restored")
            }
            let dockChanges = changes
            let zoom = DesktopZoom(scale: 1.45, center: CGPoint(x: 0.4, y: 0.45))
            peer.zoomFromTouch(zoom, generation: peer.inputGeneration)
            guard peer.desktopZoom == zoom else { throw Failure(detail: "Keyboard pointer not enabled") }
            let old = peer.routedInput
            sink.releases = 0
            defaults.reads = 0
            desk.sceneChanged(.inactive)
            desk.sceneChanged(.inactive)
            guard changes == dockChanges, peer.keyboardDock == .computer, !peer.desktopPointerEnabled else {
                throw Failure(detail: "Temporary overlay removed the keyboard or left pointer input enabled")
            }
            let covered = peer.routedInput, coveredPointer = peer.typingPointer
            let inactiveKey = peer.inputGeneration
            peer.routedInput(.key(65, true))
            desk.sceneChanged(.active)
            desk.sceneChanged(.active)
            old(.button(1, true))
            covered(.text("covered"))
            coveredPointer(.click(10, 10, 1, true))
            guard sink.edits == [], peer.inputGeneration != inactiveKey else {
                throw Failure(detail: "Controls created under the system overlay survived focus return")
            }
            guard peer.frame?.image === image, peer.desktopZoom == zoom, peer.keyboardDock == .computer,
                  sink.backgroundTransitions.isEmpty, sink.edits?.isEmpty == true else {
                throw Failure(detail: "Transient overlay reset the desktop or accepted stale input")
            }
            let focus = (sink.releases, defaults.reads)
            for (editor, parent) in [(KeyboardDock.editing, KeyboardDock.bar), (.appearance, .computer)] {
                guard peer.setKeyboardDock(editor, generation: peer.inputGeneration) else {
                    throw Failure(detail: "Cannot present local keyboard settings")
                }
                let previous = peer.inputGeneration, before = sink.releases, sheet = peer.keyboardEditorID
                desk.sceneChanged(.inactive)
                desk.sceneChanged(.inactive)
                peer.routedInput(.button(1, true))
                guard !peer.dismissKeyboardEditor(sheet),
                      !peer.setKeyboardDock(parent, generation: peer.inputGeneration) else {
                    throw Failure(detail: "Inactive editor accepted controls")
                }
                desk.sceneChanged(.active)
                guard peer.keyboardDock == editor, !peer.desktopPointerEnabled, !peer.canInput,
                      peer.inputGeneration != previous, sink.releases == before + 1,
                      sink.edits?.isEmpty == true, sink.backgroundTransitions.isEmpty,
                      !peer.setKeyboardDock(parent, generation: previous),
                      peer.dismissKeyboardEditor(sheet), peer.keyboardDock == parent,
                      peer.setKeyboardDock(editor, generation: peer.inputGeneration),
                      !peer.dismissKeyboardEditor(sheet), peer.dismissKeyboardEditor(peer.keyboardEditorID) else {
                    throw Failure(detail: "Brief system overlay dismissed keyboard editor or reused input")
                }
                if parent != .computer {
                    guard peer.setKeyboardDock(.computer, generation: peer.inputGeneration) else {
                        throw Failure(detail: "Lost on-screen keyboard")
                    }
                }
            }
            guard peer.setKeyboardDock(.appearance, generation: peer.inputGeneration) else {
                throw Failure(detail: "Cannot present keyboard preferences before suspension")
            }
            sink.releases = 0
            defaults.reads = 0
            desk.sceneChanged(.inactive)
            desk.sceneChanged(.background)
            peer.fixtureEvent(.displayPending)
            desk.sceneChanged(.background)
            desk.sceneChanged(.inactive)
            desk.sceneChanged(.active)
            let expectedPreview = platform == "windows"
                ? peer.pausedPicture?.image === image && peer.pausedPicture?.zoom == zoom
                : peer.pausedPicture == nil
            guard expectedPreview, peer.frame == nil, !peer.canInput,
                  peer.keyboardDock == .hidden, peer.keyboardEditorID == nil else {
                throw Failure(detail: "Stale frame enabled control or left a sheet active")
            }
            peer.fixtureEvent(.waitingForInput(true))
            let noFrame = peer.routedInput
            peer.fixtureEvent(.frame(frame))
            guard !peer.canInput, peer.keyboardDock == .hidden else { throw Failure(detail: "Grant pending") }
            let noGrant = peer.routedInput
            peer.fixtureEvent(.waitingForInput(false))
            noFrame(.text("before frame"))
            noGrant(.text("before input grant"))
            guard sink.edits == [] else { throw Failure(detail: "Queued input crossed display or input readiness") }
            guard peer.canInput, peer.keyboardDock == .computer, peer.desktopZoom == zoom else {
                throw Failure(detail: "Resume lost keyboard or viewport")
            }
            let suspension = (sink.releases, defaults.reads)
            sink.releases = 0
            defaults.reads = 0
            desk.showDevices()
            peer.fixtureEvent(.displayPending)
            guard desk.current.id != id, desk.current.remote.devices == [host] else {
                throw Failure(detail: "Directory lost the selected device")
            }
            let directoryReads = defaults.reads
            let parked = peer.routedInput
            defaults.reads = 0
            desk.select(id)
            peer.fixtureEvent(.frame(frame))
            parked(.text("parked"))
            guard sink.edits == [] else { throw Failure(detail: "Controls captured on a parked page sent input") }
            let selection = (sink.releases, defaults.reads)
            guard sink.backgroundTransitions == [true, false, true, false], sink.stops == 0,
                  peer.canInput, peer.desktopZoom == zoom, peer.keyboardDock == .computer,
                  peer.pausedPicture == nil else { throw Failure(detail: "Tab return changed the connection") }
            print("Return \(platform) startup=\(startupReads) dock=\(dockChanges.count) focus=\(focus) " +
                  "suspend=\(suspension) directory=\(directoryReads) resume=\(selection) (release, reads)")
            guard startupReads == 1, dockChanges == [.bar, .collapsed, .bar, .computer],
                  focus == (1, 0), suspension == (1, 0), directoryReads == 1, selection == (1, 0) else {
                throw Failure(detail: "Redundant work while parking/restoring a desktop")
            }
            // Closing the control center does not uncover a still-covered tab.
            sink.releases = 0
            desk.setClientVisible(false)
            peer.fixtureEvent(.displayPending)
            desk.sceneChanged(.inactive)
            desk.sceneChanged(.background)
            desk.sceneChanged(.active)
            guard peer.isParked && !peer.canInput && sink.backgroundTransitions.last == true else {
                throw Failure(detail: "Inactive cover resumed a hidden desktop")
            }
            desk.setClientVisible(true)
            peer.fixtureEvent(.frame(frame))
            guard peer.canInput, peer.keyboardDock == .computer, peer.desktopZoom == zoom, sink.releases == 1 else {
                throw Failure(detail: "Covered desktop lost keyboard or viewport")
            }
            let prior = sink.backgroundTransitions.count
            let previousRoute = peer.routedInput
            sink.releases = 0
            sink.overlayTransitions = []
            desk.sceneChanged(.inactive)
            // Reading notifications can take longer than the old two-second timer.
            RunLoop.current.run(until: Date().addingTimeInterval(0.4))
            guard !peer.isParked else { throw Failure(detail: "Brief overlay paused the display") }
            desk.sceneChanged(.inactive)
            RunLoop.current.run(until: Date().addingTimeInterval(1.85))
            let coveredRoute = peer.routedInput
            coveredRoute(.text("under notifications"))
            guard !peer.isParked, peer.frame?.image === image, peer.keyboardDock == .computer,
                  !peer.desktopPointerEnabled, sink.backgroundTransitions.count == prior, sink.stops == 0 else {
                throw Failure(detail: "\(platform) notification overlay parked the desktop after 2s " +
                    "parked=\(peer.isParked) transitions=\(sink.backgroundTransitions.count - prior) stops=\(sink.stops)")
            }
            desk.sceneChanged(.active)
            previousRoute(.key(65, true))
            coveredRoute(.key(66, true))
            guard peer.canInput, peer.desktopPointerEnabled, peer.frame?.image === image,
                  peer.keyboardDock == .computer, peer.desktopZoom == zoom, peer.pausedPicture == nil,
                  sink.backgroundTransitions.count == prior, sink.releases == 1,
                  sink.overlayTransitions == [true, false], sink.stops == 0, sink.edits == [], peer.recovery == nil else {
                throw Failure(detail: "Notification return waited for a frame, lost the desktop or replayed input")
            }
            print("Notification overlay \(platform) kept the desktop and keyboard, no pause, redial or stale input")
            let added = "192.0.2.10"
            defaults.set([host, added], forKey: "devices")
            desk.showDevices()
            guard desk.current.remote.devices == [host, added],
                  desk.current.remote.listedHosts == Set([host, added]) else {
                throw Failure(detail: "Reused directory has stale devices")
            }
            desk.sceneChanged(.background)
            defaults.set([added], forKey: "devices")
            desk.sceneChanged(.active)
            guard desk.current.remote.devices == [added], desk.current.remote.listedHosts == [added],
                  peer.isParked else {
                throw Failure(detail: "Foreground missed a change or resumed a hidden desktop")
            }
        }
    }

    private static func checkOverlayWhileOpening() throws {
        let suite = "HandyOpeningOverlay." + UUID().uuidString
        guard let defaults = ReturnDefaults(suiteName: suite) else { throw Failure(detail: "No profile") }
        defer { defaults.removePersistentDomain(forName: suite); PictureStore.binding = nil }
        let sink = LayoutInput(), peer = Remote(store: PictureStore.self, preferences: defaults)
        let host = "192.0.2.24", pin = String(repeating: "51", count: 32)
        PictureStore.binding = pin
        sink.didPark = { [weak peer] in peer?.fixtureEvent(.displayPending) }
        sink.edits = []
        peer.attachPairedFixture(sink, host: host, pin: pin)
        guard let image = UIGraphicsImageRenderer(size: CGSize(width: 120, height: 80))
            .image(actions: { _ in }).cgImage else { throw Failure(detail: "No opening frame") }
        let frame = PCFrame(sequence: 1, image: image, x: 10, y: 12, visible: true)
        peer.sceneChanged(.inactive)
        RunLoop.current.run(until: Date().addingTimeInterval(1.2))
        peer.sceneChanged(.inactive)
        peer.fixtureEvent(.features(try PCFeatures(platform: "windows",
            capabilities: ["input", "input-v1", "display-pause-v1"], splitMode: .desktop)))
        guard !peer.isParked, !peer.ready else { throw Failure(detail: "Parked an unready link") }
        peer.fixtureEvent(.frame(frame))
        guard !peer.isParked else { throw Failure(detail: "An opening frame parked the desktop") }
        peer.routedInput(.key(65, true))
        RunLoop.current.run(until: Date().addingTimeInterval(1.1))
        let covered = peer.routedInput
        guard !peer.isParked, peer.frame?.image === image, peer.pausedPicture == nil,
              sink.backgroundTransitions.isEmpty, sink.edits == [] else {
            throw Failure(detail: "Opening under notifications paused or sent input")
        }
        peer.sceneChanged(.active)
        covered(.text("old input during opening"))
        guard peer.canInput, peer.frame?.image === image, sink.backgroundTransitions.isEmpty,
              sink.edits == [], sink.stops == 0 else {
            throw Failure(detail: "First frame under an overlay lost its session")
        }
        peer.disconnect()
        print("First picture under notifications was usable on return without another frame")
    }

    private static func checkDirectoryNames() throws {
        let base = ["工作电脑", "Office", "office", "OFFICE", "Café", "Cafe\u{301}", "i", "İ", "家庭 · Mac", "家用"]
        let computers = (0..<256).map { index in
            let host = "display-\(index).invalid"
            let row = ComputerRow(host: host, preferred: index == 0, saved: index % 3 != 0, nearby: index % 3 == 0)
            return TabletComputer(row: row, profile: .empty, look: nil, lastSession: nil,
                                  displayTitle: index % 5 == 0 ? "Device-\(index)" : base[index % base.count])
        }
        let hosts = computers.map(\.id)
        let labels = Dictionary(uniqueKeysWithValues: computers.map { ($0.id, $0.title) })
        let start = ProcessInfo.processInfo.systemUptime
        let actual = TabletComputer.named(computers)
        let elapsed = ProcessInfo.processInfo.systemUptime - start
        let reversed = TabletComputer.named(computers.reversed())
        guard actual.map(\.id) == hosts, actual.map(\.title) == reversed.reversed().map(\.title) else {
            throw Failure(detail: "Directory labels depended on display order")
        }
        for item in actual {
            let expected = DeviceLabel.distinguish(labels[item.id]!, host: item.id, candidates: hosts) {
                labels[$0] ?? ""
            }
            guard item.title == expected else { throw Failure(detail: "Device label changed") }
        }
        print("Directory names 256 hosts, stable across order and locale: \(Int(elapsed * 1_000_000)) us")
    }

    private static func checkDesktopRetention() throws {
        final class Witness {
            weak var image: CGImage?
            let bytes: Int
            init(_ image: CGImage) {
                self.image = image
                bytes = image.height * image.bytesPerRow
            }
        }
        let suite = "HandyRetention." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "Missing test suite") }
        defer { defaults.removePersistentDomain(forName: suite); PictureStore.binding = nil }
        let first = Remote(store: PictureStore.self, preferences: defaults)
        let desk = ControllerWorkspace(initial: first)
        desk.sceneChanged(.active)
        var images: [Witness] = []
        func offer(_ peer: Remote) throws {
            try autoreleasepool {
                let format = UIGraphicsImageRendererFormat()
                format.scale = 1
                format.opaque = true
                format.preferredRange = .standard
                let size = CGSize(width: 1920, height: 1080)
                let source = UIGraphicsImageRenderer(size: size, format: format).image { ctx in
                    UIColor(red: CGFloat(images.count % 20) / 20, green: 0.25, blue: 0.8, alpha: 1).setFill()
                    ctx.fill(CGRect(origin: .zero, size: size))
                }
                guard let image = source.cgImage else { throw Failure(detail: "No image for retention test") }
                images.append(Witness(image))
                peer.fixtureEvent(.frame(PCFrame(sequence: UInt32(images.count), image: image,
                                                  x: 25, y: 23, visible: true)))
                guard peer.canInput, peer.pausedPicture == nil else { throw Failure(detail: "No live frame") }
            }
        }
        for n in 0..<4 {
            let peer = desk.current.remote
            let sink = LayoutInput()
            sink.didPark = { [weak peer] in peer?.fixtureEvent(.displayPending) }
            let pin = String(repeating: "5\(n)", count: 32)
            PictureStore.binding = pin
            peer.attachPairedFixture(sink, host: "192.0.2.\(30 + n)", pin: pin)
            peer.fixtureEvent(.features(try PCFeatures(platform: n.isMultiple(of: 2) ? "windows" : "macos",
                capabilities: ["input", "input-v1", "display-pause-v1"], splitMode: .desktop)))
            desk.synchronize(desk.current.id)
            try offer(peer)
            if n < 3 { desk.showDevices() }
        }
        guard desk.tabs.count == 4 else { throw Failure(detail: "Missing mobile sessions") }
        for n in 0..<12 {
            desk.select(desk.tabs[n % 4].id)
            try offer(desk.current.remote)
            // Only the live surface and a previous ordinary Windows
            // desktop can keep image references. Odd tabs are Mac sources.
            let expected = n.isMultiple(of: 2) ? 1 : 2
            guard images.filter({ $0.image != nil }).count == expected else {
                throw Failure(detail: "Old desktop images accumulated or last picture missing")
            }
        }
        let active = desk.current.remote
        desk.sceneChanged(.background)
        let resident = images.filter { $0.image != nil }
        print("Four tabs, twelve switches, parked images \(resident.count), pixel storage \(resident.reduce(0) { $0 + $1.bytes })")
        guard resident.isEmpty, active.pausedPicture == nil,
              desk.tabs.allSatisfy({ $0.remote.busy && $0.remote.isParked && !$0.remote.canInput }) else {
            throw Failure(detail: "Backgrounded Mac kept a desktop or lost the session")
        }
        desk.sceneChanged(.active)
        try offer(active)
        desk.select(desk.tabs[0].id)
        try offer(desk.current.remote)
        desk.sceneChanged(.background)
        guard images.filter({ $0.image != nil }).count == 1,
              desk.current.remote.pausedPicture?.image === images.last?.image else {
            throw Failure(detail: "Ordinary Windows desktop lost its background preview")
        }
        desk.closeAll()
        guard images.allSatisfy({ $0.image == nil }) else { throw Failure(detail: "Closed tab retained pixels") }
    }

    private static func checkStatusReturn() throws {
        guard !DirectoryPresence.shouldProbe(.idle, age: 0.25, manual: false),
              !DirectoryPresence.shouldProbe(.controlled, age: 2, manual: false),
              DirectoryPresence.shouldProbe(.controlled, age: 2, manual: true),
              DirectoryPresence.shouldProbe(.busy, age: 20, manual: false),
              DirectoryPresence.shouldProbe(nil, age: 1, manual: false) else {
            throw Failure(detail: "Brief focus change repeated a fresh directory query")
        }
        let directory = DirectoryPresence(), host = "desktop.invalid"
        let row = directory.reading(host), detail = directory.reading(host)
        let other = directory.reading("other.invalid")
        guard row === detail, other !== row else { throw Failure(detail: "Status observation was not per device") }
        var observed: [PCDesktopPresence?] = []
        var unrelated = 0
        let badge = row.$value.sink { observed.append($0) }
        let unrelatedBadge = other.objectWillChange.sink { unrelated += 1 }
        defer { badge.cancel(); unrelatedBadge.cancel() }
        var listChanges = 0
        let listObserver = directory.objectWillChange.sink { listChanges += 1 }
        defer { listObserver.cancel() }
        var probes = 0
        func run(_ plan: DirectoryPresence.Plan, for seconds: TimeInterval) {
            let task = Task { @MainActor in
                await directory.refresh(plan) { name in
                    guard name == host else { return .unknown }
                    probes += 1
                    return probes == 1 ? .idle : .controlled
                }
            }
            RunLoop.current.run(until: Date().addingTimeInterval(seconds))
            task.cancel()
        }
        var plan = DirectoryPresence.Plan(page: ObjectIdentifier(directory), targets: [host], direct: nil, revision: 0)
        run(plan, for: 0.45)
        plan.inactive = true
        run(plan, for: 0.28)
        plan.inactive = false
        run(plan, for: 0.35)
        guard probes == 1, directory.values[host] == .idle else { throw Failure(detail: "Status churn") }
        guard listChanges == 0 else {
            throw Failure(detail: "One device status caused \(listChanges) whole-directory invalidations")
        }
        directory.requestRefresh()
        run(.init(page: plan.page, targets: [host], direct: nil, revision: directory.revision), for: 0.5)
        guard probes == 2, directory.values[host] == .controlled, !directory.refreshing, listChanges == 2 else {
            throw Failure(detail: "Manual refresh did not bypass debounce")
        }
        run(.init(page: plan.page, targets: [], direct: nil, revision: directory.revision), for: 0.1)
        guard directory.values.isEmpty, listChanges == 2, observed == [nil, .idle, .controlled, nil],
              unrelated == 0, detail.value == nil else { throw Failure(detail: "Incorrect row or detail status changes") }
        weak var released: DirectoryPresence.Reading?
        do {
            let temporary = directory.reading("removed.invalid")
            released = temporary
            guard released != nil else { throw Failure(detail: "Missing temporary status") }
        }
        guard released == nil else { throw Failure(detail: "Directory retained a closed badge") }
        print("Status return: cached one probe, row and detail updated, no other badge or list invalidations")
    }

    private static func checkPictureRecovery() throws {
        let suite = "HandyPictureCheck." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No isolated profile") }
        defer { defaults.removePersistentDomain(forName: suite); PictureStore.binding = nil }
        let pin = String(repeating: "47", count: 32), host = "192.0.2.9"
        let peer = Remote(store: PictureStore.self, preferences: defaults)
        let sink = LayoutInput()
        let profile = PCPicturePreference(strategy: .video, resolution: .tablet, refresh: .thirty)
        PictureStore.binding = pin
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        guard profile.save(pin, in: defaults),
              let cg = UIGraphicsImageRenderer(size: CGSize(width: 1920, height: 1080), format: format)
                .image(actions: { sampleSlate($0) }).cgImage else { throw Failure(detail: "Missing picture test inputs") }
        let frame = PCFrame(sequence: 1, image: cg, x: 32, y: 40, visible: true)
        let caps = ["input", "input-v1", "reconfigure", "display-mode", "viewport"]
        let windows = try PCFeatures(platform: "windows", capabilities: caps, splitMode: .desktop)
        // No private pixels. All events below come from the fixture. A Mac
        // source switch can publish the same size and no new platform hint.
        for platform in ["macos", "other", nil] as [String?] {
            let zoom = DesktopZoom(scale: 1.45, center: CGPoint(x: 0.4, y: 0.45))
            let viewer = Remote(store: PictureStore.self, preferences: defaults)
            let stub = LayoutInput()
            viewer.attachPairedFixture(stub, host: host, pin: pin)
            let announced = try PCFeatures(platform: platform, capabilities: ["input"])
            viewer.fixtureEvent(.features(announced))
            viewer.fixtureEvent(.frame(frame))
            guard viewer.ready, viewer.frame?.image === cg else { throw Failure(detail: "No desktop frame") }
            viewer.zoomFromTouch(zoom, generation: viewer.inputGeneration)
            viewer.sceneChanged(.background)
            viewer.fixtureEvent(.displayPending)
            viewer.sceneChanged(.active)
            let held = viewer.pausedPicture != nil
            guard !viewer.canInput, viewer.frame == nil else { throw Failure(detail: "Stale live surface") }
            viewer.fixtureEvent(.frame(PCFrame(sequence: 2, image: cg, x: 0, y: 0, visible: false)))
            guard viewer.ready, viewer.desktopZoom == zoom, viewer.pausedPicture == nil else {
                throw Failure(detail: "Same-size source lost viewport or retained previous still")
            }
            viewer.fixtureEvent(.reconnecting(attempt: 1, limit: 3, reason: "fixture"))
            let recovery = viewer.pausedPicture != nil
            guard !viewer.canInput, viewer.frame == nil else { throw Failure(detail: "Unexpected live input") }
            guard !held, !recovery else {
                throw Failure(detail: "Retained unclassified source during pause or recovery")
            }
            viewer.fixtureEvent(.features(announced))
            viewer.fixtureEvent(.frame(frame))
            viewer.fixtureEvent(.restored(.init(interruptions: 1, attempts: 1, elapsedMS: 125)))
            guard viewer.pausedPicture == nil, viewer.desktopZoom == zoom else {
                throw Failure(detail: "Lost same-size viewport on reconnect")
            }
            viewer.disconnect()
            guard viewer.pausedPicture == nil else { throw Failure(detail: "Stale after disconnect") }
        }
        let replaced = Remote(store: PictureStore.self, preferences: defaults)
        let mock = LayoutInput()
        replaced.attachPairedFixture(mock, host: host, pin: pin)
        replaced.fixtureEvent(.features(windows))
        replaced.fixtureEvent(.frame(frame))
        replaced.fixtureEvent(.reconnecting(attempt: 1, limit: 3, reason: "fixture"))
        guard replaced.pausedPicture != nil else { throw Failure(detail: "Ordinary Windows preview missing") }
        replaced.fixtureEvent(.features(try PCFeatures(platform: "macos", capabilities: ["input"])))
        guard replaced.pausedPicture == nil else { throw Failure(detail: "Previous platform preview survived") }
        print("Mac and unknown sources kept viewport without pause or retry stills")
        replaced.disconnect()
        peer.attachPairedFixture(sink, host: host, pin: pin)
        peer.fixtureEvent(.features(windows))
        peer.fixtureEvent(.waitingForInput(true))
        peer.fixtureEvent(.frame(frame))
        guard sink.resolutions.isEmpty, !peer.canInput, peer.refreshLimit == .thirty,
              peer.strategy == .video else { throw Failure(detail: "Resize ran before receiving input grant") }
        peer.fixtureEvent(.waitingForInput(false))
        peer.fixtureEvent(.frame(frame))
        guard sink.resolutions == [.tablet], let selection = peer.pictureSelection(for: host),
              selection.windows, selection.value == profile, peer.beginDirectTyping(generation: peer.inputGeneration),
              peer.setKeyboardDock(.bar, generation: peer.inputGeneration),
              peer.setKeyboardDock(.collapsed, generation: peer.inputGeneration) else {
            throw Failure(detail: "Saved size, grant or dock state was lost \(sink.resolutions)")
        }
        let zoom = DesktopZoom(scale: 1.45, center: CGPoint(x: 0.4, y: 0.45))
        peer.zoomFromTouch(zoom, generation: peer.inputGeneration)
        peer.sceneChanged(.inactive)
        peer.sceneChanged(.background)
        peer.fixtureEvent(.displayPending)
        peer.sceneChanged(.active)
        guard let frozen = peer.pausedPicture, frozen.image === cg, frozen.zoom == zoom,
              !peer.canInput, !peer.canChangeDisplayResolution, peer.frame == nil,
              !peer.beginDirectTyping(generation: peer.inputGeneration) else {
            throw Failure(detail: "Paused desktop was interactive or lost its last frame")
        }
        peer.fixtureEvent(.waitingForInput(true))
        peer.fixtureEvent(.frame(frame))
        guard peer.keyboardDock == .hidden && !peer.canInput else { throw Failure(detail: "Controls before grant") }
        peer.fixtureEvent(.waitingForInput(false))
        var stats = PCMetrics()
        stats.requestedRate = .kbps4096
        stats.reportedRate = .kbps4096
        stats.requestedStrategy = .video
        stats.reportedStrategy = .video
        stats.received = 612000
        stats.sent = 150
        stats.rates = PCSessionRates(interval: 1.25, receivedBytes: 612000, sentBytes: 150,
                                     mediaBytes: 580000, decodedFrames: 36, acceptedFrames: 35)
        stats.codec = "H.264"
        stats.frames = 36
        stats.rates?.video = .init(samples: 18, decodeMS: 4.62, conversionMS: 0.48)
        stats.rates?.avoidedVideoConversions = 15
        stats.transport.record(seconds: 0.021, input: false)
        peer.fixtureEvent(.metrics(stats))
        peer.displayFrames.layerReading = .init(framesPerSecond: 58, longestGapMS: 33.33,
                                                wait: .init(completed: 6, replaced: 1, longestMS: 2.3))
        try pictureSamples(defaults, peer, selection, frozen)
        guard peer.pausedPicture == nil, peer.canInput, peer.keyboardDock == .collapsed,
              peer.desktopZoom == zoom, sink.resolutions == [.tablet] else {
            throw Failure(detail: "Foreground replaced dock, viewport or host mode \(peer.keyboardDock)")
        }
        peer.fixtureEvent(.reconnecting(attempt: 1, limit: 3, reason: "测试中断"))
        guard peer.pausedPicture != nil, !peer.canInput, !peer.ready else { throw Failure(detail: "No retry still") }
        peer.fixtureEvent(.features(windows))
        peer.fixtureEvent(.frame(frame))
        peer.fixtureEvent(.restored(.init(interruptions: 1, attempts: 1, elapsedMS: 125)))
        guard sink.resolutions == [.tablet, .tablet], peer.pausedPicture == nil, peer.keyboardDock == .collapsed,
              peer.changeDisplayResolution(.laptop, generation: peer.inputGeneration),
              PCPicturePreference.load(pin, from: defaults) ==
                 PCPicturePreference(strategy: .video, resolution: .laptop, refresh: .thirty) else {
            throw Failure(detail: "Reconnect or changed remembered mode failed \(sink.resolutions)")
        }
        peer.sceneChanged(.background)
        peer.fixtureEvent(.displayPending)
        peer.disconnect()
        guard peer.pausedPicture == nil, peer.refreshLimit == .automatic, peer.strategy == .auto else {
            throw Failure(detail: "Explicit stop carried a picture or override to the next user")
        }
        // The client can see a restricted Windows ready on its next attempt
        // after a usable ordinary desktop. No login frame is ever delivered.
        let stopped = Remote(store: PictureStore.self, preferences: defaults)
        let halted = LayoutInput()
        stopped.attachPairedFixture(halted, host: host, pin: pin)
        stopped.fixtureEvent(.features(windows))
        stopped.fixtureEvent(.frame(frame))
        let old = stopped.inputGeneration
        stopped.fixtureEvent(.reconnecting(attempt: 1, limit: 3, reason: "fixture"))
        guard stopped.pausedPicture != nil else { throw Failure(detail: "Missing ordinary preview") }
        stopped.fixtureEvent(.closed("此版本暂不支持远程登录 Windows"))
        guard stopped.frame == nil, stopped.pausedPicture == nil, !stopped.busy, !stopped.canInput,
              !stopped.beginDirectTyping(generation: old), halted.stops == 1 else {
            throw Failure(detail: "A terminal login refusal kept an ordinary desktop or input route")
        }
        print("Login refusal dropped the ordinary preview and old input route")
        guard !peer.savePicture(.init(), for: selection), let current = peer.pictureSelection(for: host) else {
            throw Failure(detail: "Overwrote concurrent resolution edit")
        }
        PictureStore.binding = String(repeating: "5", count: 64)
        guard !peer.savePicture(.init(), for: current) else { throw Failure(detail: "Saved a stale picture sheet") }
        PictureStore.binding = pin
        peer.sceneChanged(.active)
        let other = LayoutInput()
        peer.attachPairedFixture(other, host: host, pin: pin)
        peer.fixtureEvent(.features(try PCFeatures(platform: "macos", capabilities: caps, splitMode: .desktop)))
        peer.fixtureEvent(.frame(frame))
        guard other.resolutions.isEmpty, !peer.canChangeDisplayResolution else {
            throw Failure(detail: "Saved preferences tried to resize a Mac")
        }
        peer.disconnect()
        peer.forget()
        guard PCPicturePreference.load(pin, from: defaults) == .init() else {
            throw Failure(detail: "Forgotten computer left its picture profile behind")
        }
        print("Remembered resolution, input grant, last frame, dock, zoom, reconnect and forgetting passed")
    }

    private static func pictureSamples(_ defaults: UserDefaults, _ peer: Remote,
                                       _ selection: Remote.PictureSelection, _ picture: Remote.PausedPicture) throws {
        let size = CGSize(width: 820, height: 650)
        let form = CGSize(width: 520, height: 610)
        let phone = CGSize(width: 320, height: 568)
        @discardableResult
        func sample<V: View>(_ name: String, _ size: CGSize, _ view: V,
                             scheme: ColorScheme = .light) throws -> [String: CGRect] {
            let bounds = CGRect(origin: .zero, size: size)
            let container = UIWindow(frame: bounds)
            // UIKit navigation titles use the window's traits under Catalyst.
            container.overrideUserInterfaceStyle = scheme == .dark ? .dark : .light
            let host = UIHostingController(rootView: view.defaultAppStorage(defaults)
                .environment(\.locale, Locale(identifier: "zh-Hans"))
                .environment(\.colorScheme, scheme).frame(width: size.width, height: size.height).ignoresSafeArea())
            container.rootViewController = host
            guard let root = host.view else { throw Failure(detail: "No sample root") }
            if root.superview == nil { container.addSubview(root) }
            root.frame = bounds
            host.beginAppearanceTransition(true, animated: false)
            host.endAppearanceTransition()
            defer { root.removeFromSuperview(); container.rootViewController = nil }
            let markers = controlFrames("", in: root)
            try saveSample(name, size: size, root: root, container: container)
            return markers
        }
        if CommandLine.arguments.contains("--home-samples") {
            // The form includes a local display name. Only export in an empty
            // fixture domain, with a fresh remote and no bound session.
            guard UserDefaults.standard.object(forKey: Devices.nameDirectoryKey) == nil,
                  DeviceNameBook.shared.profile(.local).title == nil else {
                throw Failure(detail: "Settings sample requires an empty fixture directory")
            }
            let blank = Remote(store: PictureStore.self, preferences: defaults)
            let prior = defaults.object(forKey: HandyMobileAppearance.key)
            defer { defaults.set(prior, forKey: HandyMobileAppearance.key) }
            defaults.set(HandyMobileAppearance.dark.rawValue, forKey: HandyMobileAppearance.key)
            try sample("preferences", CGSize(width: 620, height: 1000),
                       ComputerPanelContent(page: .settings, remote: blank, close: {}), scheme: .dark)
        }
        try sample("recovering", size, PausedDesktop(revealing: true, picture: picture, stretch: false, cancel: {}).background(Color.black))
        let profile = DevicePictureSettings(remote: peer, selection: selection, showMore: true)
        for area in [form, phone] {
            let settings = try sample("device", area, profile)
            let add = try sample("add", area, DeviceSetup(use: { _ in }, select: { _ in }, manualHost: { _ in }))
            guard settings["deviceResolution"] != nil, settings["deviceRefresh"] != nil,
                  add["addressContinue"]?.height ?? 0 >= 44 else { throw Failure(detail: "Missing picture or add controls") }
        }
        let newList = try ShortcutEdits(Data())
        defaults.removeObject(forKey: "handy.shortcutButtons.v1")
        let fresh = try sample("starter", form, ShortcutButtonEditor(target: .mac))
        let macRows = newList.items.filter { $0.target == .mac }.compactMap { fresh["chord.item." + $0.id.uuidString] }
        guard let region = fresh["chord.list"], macRows.count == 6,
              macRows.allSatisfy({ region.insetBy(dx: -1, dy: -1).contains($0) }) else {
            throw Failure(detail: "Default iPad shortcut list clipped \(macRows), \(fresh["chord.list"] as Any)")
        }
        if CommandLine.arguments.contains("--home-samples") {
            let blank = try ShortcutEdits(Data("[]".utf8))
            for (name, target, size) in [("pc", SavedShortcut.Target.windows, phone), ("mac", .mac, form)] {
                let scheme: ColorScheme = target == .mac ? .dark : .light
                let palette = HandyPalette(scheme: scheme)
                let choices = ShortcutPresetPicker(target: target, batch: blank, palette: palette, close: {}, insert: { _ in })
                try sample("presets-" + name, size, choices.background(palette.canvas), scheme: scheme)
            }
        }
        let copy = SavedShortcut(target: .windows, keys: [59, 8], icon: .copy)
        let items = [copy, SavedShortcut(target: .mac, keys: [55, 9]),
                     SavedShortcut(target: .windows, name: "新建窗口", keys: [59, 45]),
                     SavedShortcut(target: .windows, keys: [59, 56, 1])]
        defaults.set(try JSONEncoder().encode(items), forKey: "handy.shortcutButtons.v1")
        for area in [form, phone, CGSize(width: 568, height: 320), CGSize(width: 610, height: 520)] {
            let rows = try sample("editor", area, ShortcutButtonEditor(), scheme: area.width > area.height ? .dark : .light)
            guard let list = rows["chord.list"], let save = rows["chord.save"], let add = rows["chord.add"],
                  let presets = rows["chord.presets"], presets.maxX < add.minX, presets.height >= 44,
                  let row = rows["chord.item." + copy.id.uuidString],
                  rows.keys.allSatisfy({ !$0.hasPrefix("chord.move.") }),
                  save.maxY <= list.minY, list.maxY <= add.minY, add.maxY <= area.height,
                  list.height >= 2 * 70,
                  row.height >= 70, row.width >= list.width - 1,
                  row.minY >= list.minY - 1, row.maxY <= list.maxY + 1 else {
                throw Failure(detail: "Shortcut must offer full-row movement with no separate handle \(rows)")
            }
        }
        for (suffix, area) in [("", size), ("-narrow", phone), ("-wide", CGSize(width: 568, height: 320))] {
            for open in [false, true] {
                let signal = TabletSignalDetails(remote: peer, size: area, anchor: PCMobileStage.signal, close: {},
                                                 diagnostics: { Desktop(remote: peer).statistics }, revealing: open)
                let metrics = try sample((open ? "diagnostics" : "signal") + suffix, area,
                                         ZStack(alignment: .topLeading) {
                                             Image(decorative: picture.image, scale: 1).resizable().scaledToFit()
                                                 .frame(width: area.width, height: area.height).background(Color.black)
                                             signal
                                         })
                guard let title = metrics["signalHeader"], let toggle = metrics["signalToggle"],
                      title.insetBy(dx: -1, dy: -1).contains(toggle),
                      let panel = metrics["signalSummary"], panel.maxY <= area.height,
                      panel.minX >= 0, panel.maxX <= area.width,
                      (metrics["signalDiagnostics"] != nil) == open,
                      (metrics["videoStages"] != nil) == open, (metrics["videoLayerWait"] != nil) == open,
                      open ? panel.height > 230 : panel.height < 230 else {
                    throw Failure(detail: "Diagnosis toggle, video readings or height \(metrics)")
                }
                for key in ["videoStages", "videoLayerWait"] {
                    if let label = metrics[key], label.minX < panel.minX - 1 || label.maxX > panel.maxX + 1 {
                        throw Failure(detail: "Video timing label overflow at \(area)")
                    }
                }
            }
        }
        let idle = Remote(preferences: defaults)
        // Exercise the actual disclosure body without reading a key or
        // contacting a receiver. These are content widths after page insets.
        let visitSuite = "HandyVisitCheck." + UUID().uuidString
        guard let visitDefaults = UserDefaults(suiteName: visitSuite) else { throw Failure(detail: "No visit profile") }
        defer { visitDefaults.removePersistentDomain(forName: visitSuite) }
        let visit = Remote(store: PictureStore.self, preferences: visitDefaults)
        visit.address = "192.0.2.9"
        let hidden = try sample("invitation-new", phone, VisitInvitation(remote: visit, expanded: true))
        guard hidden["visitRole"] != nil, hidden["visitAction"] != nil,
              hidden["visitSelection"] == nil, hidden["visitHelp"] == nil else {
            throw Failure(detail: "Unpaired visit offered an existing identity")
        }
        visitDefaults.set([visit.address], forKey: "devices")
        visit.refreshSavedHosts()
        for width in [CGFloat(254), 320, 420, 680] {
            for selected in [false, true] {
                let area = CGSize(width: width, height: 640)
                let surface = VisitInvitation(remote: visit, expanded: true,
                                              selectedVisitHost: selected ? visit.address : nil)
                let frames = try sample("invitation-\(Int(width))-\(selected)", area, surface)
                let fields = ["visitRole", "visitSelection", "visitHelp", "visitAction"]
                let rows = fields.compactMap { frames[$0] }
                guard rows.count == fields.count, rows.allSatisfy({ $0.minX >= -1 && $0.maxX <= width + 1 &&
                        $0.minY >= -1 && $0.maxY <= area.height + 1 && $0.width > 0 }),
                      zip(rows, rows.dropFirst()).allSatisfy({ $0.maxY + 8 <= $1.minY }),
                      [rows[0], rows[1], rows[3]].allSatisfy({ $0.height >= 43.5 }), !visit.busy else {
                    throw Failure(detail: "Invitation controls overlap at \(width) \(rows)")
                }
            }
        }
        print("Invitation scope, selected identity and safe-code actions passed at 4 widths")
        let transition = try sample("opening", size, MobileConnectionTransition(remote: idle))
        guard transition["transitionCancel"] != nil else { throw Failure(detail: "No way out of the transition") }
        let home = ComputerHome(remote: idle, panel: .constant(nil),
                                add: {}, open: {}) { EmptyView() }
        let item = sampleComputers(Date())[0]
        guard let layout = TabletHomeLayout(size, largeType: false, bottomInset: 0) else {
            throw Failure(detail: "No tablet layout")
        }
        let options = TabletDestination(layout: layout, palette: HandyPalette(scheme: .light), remote: idle,
                                        item: item, desktopMode: nil, open: {}, control: {},
                                        more: { home.tabletOptions(item) }, status: { EmptyView() }, page: .options)
        let panels = try sample("options", size, options)
        guard panels["tabletOptionsGrid"] != nil, panels["connection.reauthorize"] != nil,
              panels["connection.remove"] != nil, panels["connection.renewFiles"] == nil else {
            throw Failure(detail: "Device management must be scoped to a computer")
        }
        let renew = TabletDestination(layout: layout, palette: HandyPalette(scheme: .light), remote: idle,
                                      item: item, desktopMode: nil, open: {}, control: {},
                                      more: { EmptyView() }, status: { EmptyView() }, page: .reauthorize)
        let choices = try sample("reauthorize", size, renew)
        guard let desktop = choices["connection.renewDesktop"], let files = choices["connection.renewFiles"],
              !desktop.intersects(files), choices["tabletBack"] != nil,
              choices["connection.remove"] == nil, !idle.busy else {
            throw Failure(detail: "Opening authorization options must not connect, forget or hide the way back")
        }
    }

    private static func checkPointingAndZoom() throws {
        let suite = "HandyPointingCheck." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No preferences") }
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set("removed-mode", forKey: "mobilePointing")
        let remote = Remote(preferences: defaults), sink = LayoutInput()
        sink.edits = []
        remote.attachFixture(sink)
        let features = try PCFeatures(platform: "macos", capabilities: ["input", "input-v1"], splitMode: .desktop)
        let image = UIGraphicsImageRenderer(size: CGSize(width: 96, height: 54)).image { context in
            context.fill(CGRect(x: 0, y: 0, width: 96, height: 54))
        }
        guard let cg = image.cgImage else { throw Failure(detail: "No test desktop") }
        remote.fixtureEvent(.features(features))
        let historyKey = "Handy.lastSession.v1"
        guard defaults.object(forKey: historyKey) == nil else {
            throw Failure(detail: "History must wait until a session is ready")
        }
        let started = Date()
        remote.fixtureEvent(.frame(PCFrame(sequence: 1, image: cg, x: 0, y: 0, visible: false)))
        guard let history = defaults.dictionary(forKey: historyKey) as? [String: Date],
              history.count == 1, let time = history["simulator.invalid"], time >= started else {
            throw Failure(detail: "Missing first usable connection time")
        }
        guard remote.canInput, remote.mobilePointing == .mouse else { throw Failure(detail: "Mouse default") }
        var layoutChanges = 0, positions: [PCMobileCursor.Pixel?] = []
        let observing = remote.displayFrames.objectWillChange.sink { layoutChanges += 1 }
        let pointer = remote.displayFrames.pointerUpdates.sink {
            positions.append(remote.displayFrames.pointer.map { .init($0.x, $0.y) })
        }
        defer { observing.cancel(); pointer.cancel() }
        for number in 2...61 {
            remote.frame = PCFrame(sequence: UInt32(number), image: cg, x: number, y: 2, visible: false)
        }
        guard layoutChanges == 0, positions.isEmpty else { throw Failure(detail: "Video invalidated the pointer layout") }
        remote.frame = PCFrame(sequence: 62, image: cg, x: 2, y: 2, visible: true)
        remote.frame = PCFrame(sequence: 63, image: cg, x: 3, y: 2, visible: true)
        remote.frame = PCFrame(sequence: 64, image: cg, x: 3, y: 2, visible: true)
        remote.frame = PCFrame(sequence: 65, image: cg, x: 3, y: 2, visible: false)
        guard layoutChanges == 0, positions == [.init(2, 2), .init(3, 2), nil] else {
            throw Failure(detail: "Expected one display, move and hide without changing the viewport")
        }
        let reopened = Remote(preferences: defaults)
        guard reopened.lastSessions == history, !reopened.busy else {
            throw Failure(detail: "Redraw changed last use or reopening made a connection")
        }
        defaults.removeObject(forKey: "devices")
        reopened.refreshSavedHosts()
        guard reopened.lastSessions.isEmpty, defaults.object(forKey: historyKey) == nil else {
            throw Failure(detail: "Last connection outlived its saved device")
        }
        defaults.set(["simulator.invalid"], forKey: "devices")
        reopened.refreshSavedHosts()
        guard reopened.lastSessions.isEmpty else {
            throw Failure(detail: "A new pairing inherited an earlier device's timestamp")
        }
        for choice in [MobilePointing.direct, .mouse] {
            let key = remote.inputGeneration, releases = sink.releases, old = remote.routedInput
            let zoom = DesktopZoom(scale: 2.5, center: CGPoint(x: 0.4, y: 0.45))
            remote.zoomFromTouch(zoom, generation: key)
            guard remote.desktopZoom == zoom, remote.setPointing(choice, generation: key),
                  remote.inputGeneration != key, sink.releases == releases + 1,
                  !remote.setPointing(.direct, generation: key), remote.mobilePointing == choice,
                  Remote(preferences: defaults).mobilePointing == choice else {
                throw Failure(detail: "Pointer preference or release was lost")
            }
            old(.button(1, true))
            remote.zoomFromTouch(DesktopZoom(), generation: key)
            guard remote.desktopZoom == zoom, sink.edits?.isEmpty == true else {
                throw Failure(detail: "Prior gesture escaped the mode change")
            }
            remote.zoomFromTouch(DesktopZoom(), generation: remote.inputGeneration)
        }
        remote.sceneActivity(false)
        let suspended = remote.inputGeneration
        remote.zoomFromTouch(DesktopZoom(scale: 2), generation: suspended)
        guard !remote.setPointing(.direct, generation: suspended), remote.desktopZoom == DesktopZoom() else {
            throw Failure(detail: "Background window accepted pointer input")
        }
        remote.sceneActivity(true)
        let existing = remote.routedInput, zoomBefore = remote.desktopZoom
        remote.sceneChanged(.inactive)
        guard sink.backgroundTransitions.isEmpty else { throw Failure(detail: "Transient focus loss parked the link") }
        remote.sceneChanged(.background)
        remote.sceneChanged(.background)
        existing(.key(65, true))
        remote.routedInput(.key(66, true))
        remote.sceneChanged(.inactive)
        remote.sceneChanged(.active)
        remote.sceneChanged(.active)
        guard sink.edits?.isEmpty == true, sink.stops == 0, sink.backgroundTransitions == [true, false],
              remote.desktopZoom == zoomBefore, remote.ready else {
            throw Failure(detail: "A scene switch changed the session, replayed input or lost the viewport")
        }
        remote.mode = .view
        guard !remote.setPointing(.direct, generation: remote.inputGeneration),
              remote.mobilePointing == .mouse else { throw Failure(detail: "View-only turned input on") }
        print("Mouse default, local zoom, mode release, preference, stale and view-only guards passed")
    }

    private static func checkInterruptedInputMenu() throws {
        let suite = "HandyMenuCheck." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No preferences") }
        defer { defaults.removePersistentDomain(forName: suite) }
        let remote = Remote(preferences: defaults)
        let sink = LayoutInput()
        sink.edits = []
        remote.attachFixture(sink)
        guard remote.pointerSize == .standard else { throw Failure(detail: "Unexpected pointer default") }
        for choice in PCMobilePointerSize.allCases {
            remote.pointerSize = choice
            guard Remote(preferences: defaults).pointerSize == choice else {
                throw Failure(detail: "Pointer choice did not survive a new window")
            }
        }
        defaults.set(99, forKey: "mobilePointerSize")
        guard Remote(preferences: defaults).pointerSize == .standard else {
            throw Failure(detail: "Unknown pointer size did not fall back to standard")
        }
        let granted = try PCFeatures(platform: "windows", capabilities: ["input", "input-v1"],
                                     splitMode: .desktop)
        let revoked = try PCFeatures(platform: "windows", capabilities: ["input"], splitMode: .desktop)
        let image = UIGraphicsImageRenderer(size: CGSize(width: 64, height: 64)).image { context in
            context.fill(CGRect(x: 0, y: 0, width: 64, height: 64))
        }
        guard let cg = image.cgImage else { throw Failure(detail: "No test desktop") }
        let frame = PCFrame(sequence: 1, image: cg, x: 0, y: 0, visible: false)
        let favorite = SavedShortcut(target: .windows, keys: [62, 54, 49])
        func blocked(_ menu: UUID) throws {
            guard !remote.beginDirectTyping(generation: menu),
                  !remote.beginShortcuts(generation: menu),
                  !remote.sendShortcut([17, 67], generation: menu),
                  !remote.sendSavedShortcut(favorite, generation: menu),
                  remote.prepareBatch(generation: menu) == nil,
                  remote.beginActions(at: .voice, generation: menu) == nil,
                  try !remote.sendDirect(.key(.paste), generation: menu),
                  try !remote.sendDraft("stale", generation: menu),
                  sink.edits?.isEmpty == true else {
                throw Failure(detail: "An old input menu crossed the authorization boundary")
            }
        }
        remote.fixtureEvent(.features(granted))
        remote.fixtureEvent(.frame(frame))
        guard remote.canInput else { throw Failure(detail: "Missing initial input grant") }
        let initial = remote.inputGeneration
        guard !remote.sendKeyboardKey(favorite, generation: initial),
              !remote.setKeyboardDock(.computer, generation: initial),
              remote.beginDirectTyping(generation: initial) else { throw Failure(detail: "Missing keyboard route") }
        let ime = remote.inputGeneration
        guard remote.sendKeyboardKey(favorite, generation: ime),
              sink.edits == PCKeys.chord([0x19d, 92, 0x139]),
              remote.setKeyboardDock(.bar, generation: ime), !remote.typingDirectly, remote.canInput,
              !remote.setKeyboardDock(.bar, generation: ime),
              try !remote.sendDirect(.commit("stale"), generation: ime) else {
            throw Failure(detail: "IME dismissal or shortcut crossed a keyboard interval")
        }
        sink.edits = []
        guard let voice = remote.beginActions(at: .voice, generation: remote.inputGeneration),
              remote.keyboardDock == .hidden else { throw Failure(detail: "Voice overlay owns the keyboard") }
        remote.endActions(token: voice)
        guard remote.keyboardDock == .bar else { throw Failure(detail: "Voice consumed the parked keyboard") }
        let bar = remote.inputGeneration
        guard remote.setKeyboardDock(.collapsed, generation: bar), remote.keyboardDock == .collapsed,
              !remote.sendKeyboardKey(favorite, generation: bar),
              !remote.sendKeyboardKey(favorite, generation: remote.inputGeneration),
              remote.setKeyboardDock(.bar, generation: remote.inputGeneration),
              remote.setKeyboardDock(.editing, generation: remote.inputGeneration),
              !remote.canInput, !remote.sendKeyboardKey(favorite, generation: remote.inputGeneration),
              remote.setKeyboardDock(.bar, generation: remote.inputGeneration),
              remote.setKeyboardDock(.computer, generation: remote.inputGeneration) else {
            throw Failure(detail: "Collapsed and editing states must not send keys")
        }
        let prior = remote.inputGeneration
        guard remote.setKeyboardDock(.appearance, generation: prior),
              !remote.canInput, !remote.desktopPointerEnabled,
              !remote.sendKeyboardKey(favorite, generation: prior),
              !remote.sendKeyboardKey(favorite, generation: remote.inputGeneration),
              !remote.setKeyboardDock(.computer, generation: prior),
              remote.setKeyboardDock(.computer, generation: remote.inputGeneration),
              remote.keyboardDock == .computer, sink.edits == [] else {
            throw Failure(detail: "Keyboard appearance allowed input or lost its previous dock")
        }
        let computer = remote.inputGeneration
        guard !remote.sendKeyboardKey(SavedShortcut(target: .mac, keys: [55, 8]), generation: computer),
              remote.sendKeyboardKey(favorite, generation: computer),
              sink.edits == PCKeys.chord([0x19d, 92, 0x139]) else {
            throw Failure(detail: "On-screen keyboard target or key releases differ")
        }
        sink.edits = []
        remote.fixtureEvent(.features(revoked))
        remote.fixtureEvent(.features(granted))
        guard remote.keyboardDock == .hidden, !remote.sendKeyboardKey(favorite, generation: computer),
              !remote.setKeyboardDock(.bar, generation: computer), sink.edits == [] else {
            throw Failure(detail: "Stale keyboard returned after input authorization changed")
        }
        guard remote.beginDirectTyping(generation: remote.inputGeneration) else {
            throw Failure(detail: "Missing direct keyboard grant")
        }
        let interruptedKeys = remote.inputGeneration
        remote.fixtureEvent(.features(revoked))
        try blocked(interruptedKeys)
        remote.fixtureEvent(.features(granted))
        try blocked(interruptedKeys)
        guard remote.beginDirectTyping(generation: remote.inputGeneration) else {
            throw Failure(detail: "Could not restart direct editor after authorization")
        }
        let replacedDisplay = remote.inputGeneration
        remote.fixtureEvent(.displayPending)
        try blocked(replacedDisplay)
        remote.fixtureEvent(.frame(frame))
        try blocked(replacedDisplay)
        let firstMenu = remote.inputGeneration
        guard remote.beginShortcuts(generation: firstMenu) else { throw Failure(detail: "No shortcut panel") }
        let firstPanel = remote.inputGeneration
        guard !remote.sendSavedShortcut(favorite, generation: firstMenu),
              !remote.sendSavedShortcut(SavedShortcut(target: .mac, keys: [55, 49]), generation: firstPanel),
              remote.sendSavedShortcut(favorite, generation: firstPanel),
              sink.edits == PCKeys.chord([0x19d, 92, 0x139]) else {
            throw Failure(detail: "A saved shortcut lost its target, modifier side or release order")
        }
        sink.edits = []
        remote.fixtureEvent(.features(revoked))
        try blocked(firstMenu)
        try blocked(firstPanel)
        remote.fixtureEvent(.features(granted))
        try blocked(firstMenu)
        try blocked(firstPanel)
        let secondMenu = remote.inputGeneration
        guard remote.beginShortcuts(generation: secondMenu) else { throw Failure(detail: "Panel remained blocked") }
        let secondPanel = remote.inputGeneration
        remote.fixtureEvent(.reconnecting(attempt: 1, limit: 3, reason: "synthetic interruption"))
        try blocked(secondMenu)
        try blocked(secondPanel)
        remote.fixtureEvent(.features(granted))
        remote.fixtureEvent(.frame(frame))
        remote.fixtureEvent(.restored(PCRecoveryReport(interruptions: 1, attempts: 1, elapsedMS: 1001)))
        guard !remote.needsResume, remote.canInput else { throw Failure(detail: "Verified reconnect still paused") }
        guard !remote.sendSavedShortcut(favorite, generation: remote.inputGeneration) else {
            throw Failure(detail: "Closed shortcut panel kept an active button")
        }
        try blocked(interruptedKeys)
        try blocked(secondMenu)
        try blocked(secondPanel)
        guard remote.beginDirectTyping(generation: remote.inputGeneration) else {
            throw Failure(detail: "No new editor after resume")
        }
        let beforeDrop = remote.inputGeneration
        remote.fixtureEvent(.reconnecting(attempt: 1, limit: 3, reason: "editor interrupted"))
        try blocked(beforeDrop)
        remote.fixtureEvent(.features(granted))
        remote.fixtureEvent(.frame(frame))
        remote.fixtureEvent(.restored(PCRecoveryReport(interruptions: 2, attempts: 2, elapsedMS: 2020)))
        guard remote.canInput else { throw Failure(detail: "Second recovery still paused") }
        try blocked(beforeDrop)
        guard let fresh = remote.prepareBatch(generation: remote.inputGeneration),
              try remote.sendDraft("fresh", generation: fresh), sink.edits == [.text("fresh")] else {
            throw Failure(detail: "Expected exactly one confirmed edit after resuming")
        }
        print("UIKit inactive menu blocked across input revocation, reconnect and resume")
    }

    private static func controlFrames(_ prefix: String, in root: UIView) -> [String: CGRect] {
        root.setNeedsLayout()
        root.layoutIfNeeded()
        RunLoop.current.run(until: Date().addingTimeInterval(0.13))
        root.layoutIfNeeded()
        var frames: [String: CGRect] = [:]
        func collect(_ view: UIView) {
            guard !view.isHidden, view.alpha > 0.1 else { return }
            if let name = view.accessibilityIdentifier, name.hasPrefix("fixture." + prefix) {
                frames[String(name.dropFirst("fixture.".count))] = view.convert(view.bounds, to: root)
            }
            view.subviews.forEach(collect)
        }
        collect(root)
        return frames
    }

    // Only the isolated UIKit fixture supplies synthetic device names and artwork.
    private static func sampleComputers(_ now: Date) -> [TabletComputer] {
        let names = ["工作室主机", "MacBook Pro", "随身笔记本", "iMac"]
        let kinds: [PCDeviceKind] = [.tower, .pro, .laptop, .imac]
        return ["studio.local", "pro.local", "mobile.invalid", "imac.invalid"].enumerated().map { index, host in
            let row = ComputerRow(host: host, preferred: false, saved: true, nearby: index < 3)
            let profile = PCDeviceProfile(name: names[index], alias: index == 2 ? "旅行" : nil,
                                          pending: false, denied: false, share: false, mutual: false)
            return TabletComputer(row: row, profile: profile, look: PCDeviceLook(kinds[index]),
                                  lastSession: now.addingTimeInterval(-[30, 4200, 86400, 432000][index]),
                                  presence: [.controlled, .idle, .offline, PCDesktopPresence.unsupported][index])
        }
    }

    /// Synthetic parked connections only. The actual strip, home and in-session
    /// picker use their normal SwiftUI hierarchy and agree on the same page IDs.
    private static func checkSessionNavigation() throws {
        let suite = "HandyTabs." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No tab domain") }
        defer { defaults.removePersistentDomain(forName: suite) }
        let names = ["studio.invalid", "laptop.invalid", "office.invalid",
                     "computer-with-a-long-name.invalid", "study.invalid", "mini.invalid"]
        defaults.set(names, forKey: "devices")
        defaults.set(names[0], forKey: "preferredHost")
        let desk = ControllerWorkspace(initial: Remote(preferences: defaults))
        let links = names.map { _ in LayoutInput() }
        func insert(_ index: Int, _ sink: LayoutInput) throws {
            let page = desk.current.remote
            page.attachFixture(sink, host: names[index])
            page.mode = index == 1 ? .view : .desktop
            let grants = index == 2 ? ["input"] : index == 5 ? ["display-pause-v1"] : ["input", "display-pause-v1"]
            page.features = try PCFeatures(platform: "windows", capabilities: grants)
            page.busy = true
            page.ready = true
            desk.showDevices()
        }
        for (index, link) in links.enumerated() {
            try insert(index, link)
            guard [2, 3, 6].contains(desk.tabs.count), let last = desk.tabs.last else { continue }
            desk.select(last.id)
            guard desk.current.id == last.id else { throw Failure(detail: "Could not switch to the last device") }
            let count = desk.tabs.count
            for height in [400, 240] {
                let size = CGSize(width: 318, height: height)
                try render(TabletSessionPicker(workspace: desk) {}, size: size, dark: false,
                           name: "picker-last-\(count)") { frames, _ in
                    guard let list = frames["pickerScroll"],
                          let selected = frames["pickerRow." + last.id.uuidString] else {
                        throw Failure(detail: "Missing last-device picker")
                    }
                    let all = desk.tabs.compactMap { frames["pickerRow." + $0.id.uuidString] }
                    let visible = all.filter { list.intersection($0).height > 1 }
                    guard all.count == count, !visible.isEmpty, visible.last == selected,
                          visible.allSatisfy({ list.insetBy(dx: -1, dy: -1).contains($0) }),
                          abs(selected.maxY - list.maxY) <= 1,
                          abs(visible[0].minY - list.minY) <= 1,
                          height < 400 || visible.count == min(5, count) else {
                        throw Failure(detail: "Last-device picker shifted: \(count) tabs, list \(list), rows \(all)")
                    }
                }
            }
            desk.showDevices()
        }
        let pages = desk.tabs
        guard pages.count == names.count, pages.map({ $0.remote.selectedHost }) == names,
              pages.allSatisfy({ $0.remote.isParked }),
              desk.usesLegacyDisplay(pages[2]), !desk.usesLegacyDisplay(pages[0]),
              pages[5].remote.mode == .desktop, pages[5].grantedMode == .view,
              desk.existing(names[1], mode: .view)?.id == pages[1].id,
              !desk.openExisting(names[1], mode: .desktop)
        else { throw Failure(detail: "Missing, reordered or upgraded parked tab") }

        func render<Body: View>(_ page: Body, size: CGSize, dark: Bool, name: String,
                                check: ([String: CGRect], CGRect) throws -> Void) throws {
            let bounds = CGRect(origin: .zero, size: size)
            let window = UIWindow(frame: bounds)
            let view = page.defaultAppStorage(defaults)
                .environment(\.scenePhase, .active)
                .environment(\.horizontalSizeClass, size.width < 600 ? .compact : .regular)
                .environment(\.verticalSizeClass, size.height < 430 ? .compact : .regular)
                .environment(\.locale, Locale(identifier: "zh-Hans"))
                .environment(\.colorScheme, dark ? .dark : .light)
                .frame(width: size.width, height: size.height).ignoresSafeArea()
            let host = UIHostingController(rootView: view)
            guard let root = host.view else { throw Failure(detail: "No session view") }
            root.frame = bounds
            window.rootViewController = host
            if root.superview == nil { window.addSubview(root) }
            host.beginAppearanceTransition(true, animated: false)
            host.endAppearanceTransition()
            defer {
                host.beginAppearanceTransition(false, animated: false)
                host.endAppearanceTransition()
                root.removeFromSuperview()
                window.rootViewController = nil
            }
            let frames = controlFrames("", in: root)
            try check(frames, bounds.insetBy(dx: -0.51, dy: -0.51))
            try saveSample(name + (dark ? "dark" : "light"), size: size, root: root, container: window)
        }

        for dark in [false, true] {
            for (w, h) in [(390, 844), (844, 390), (820, 1180), (1180, 820), (320, 568), (568, 320)] {
                let size = CGSize(width: w, height: h)
                let viewing = w == 820 || w == 320
                desk.current.remote.selectComputer(names[viewing ? 1 : 0])
                try render(Home(rendering: desk), size: size, dark: dark, name: "sessionhome") { frames, bounds in
                    guard let strip = frames["sessionsStrip"], let home = frames["sessionsHome"],
                          let more = frames["sessionsAdd"], let scroll = frames["sessionsScroll"],
                          [strip, home, more, scroll].allSatisfy({ bounds.contains($0) && $0.height >= 43 }),
                          home.maxX <= scroll.minX, more.minX >= scroll.maxX,
                          more.width >= 43, scroll.width >= 87 else {
                        throw Failure(detail: "Device tab bounds \(size) \(frames)")
                    }
                    if viewing && frames["sessionsViewOnly"] == nil {
                        throw Failure(detail: "Read-only tab is missing its resume action at \(size)")
                    }
                    var left = scroll.minX
                    for page in pages {
                        guard let resume = frames["sessionsResume." + page.id.uuidString],
                              let end = frames["sessionsClose." + page.id.uuidString],
                              [resume, end].allSatisfy({ min($0.height, $0.width) >= 43 }),
                              resume.minX >= left - 1, resume.maxX <= end.minX + 0.5,
                              abs(resume.midY - end.midY) <= 0.5 else {
                            throw Failure(detail: "Tab order or close target \(size) \(frames)")
                        }
                        left = end.maxX + 6
                    }
                    guard left > scroll.maxX || w >= 820 else { throw Failure(detail: "Need horizontal overflow") }
                }
            }
        }
        desk.current.remote.selectComputer(names[1])
        desk.resumeDisplay(pages[0].id, host: names[0])
        guard !desk.current.remote.busy, desk.savedDisplay(names[1])?.grantedMode == .view,
              desk.savedDisplay(names[0])?.grantedMode == .desktop else { throw Failure(detail: "Stale device selection") }
        desk.resumeDisplay(pages[1].id, host: names[1])
        guard desk.current.id == pages[1].id,
              desk.current.remote.mode == .view, !desk.current.remote.canInput,
              desk.tabs.map(\.id) == pages.map(\.id) else { throw Failure(detail: "View-only resume changed mode or order") }
        for dark in [false, true] {
            for (w, h) in [(318, 400), (318, 240), (280, 220)] {
                let size = CGSize(width: w, height: h)
                let picker = TabletSessionPicker(workspace: desk) {}
                try render(picker, size: size, dark: dark, name: "sessionpicker") { frames, bounds in
                    guard let done = frames["pickerDone"], let add = frames["pickerAdd"],
                          let list = frames["pickerScroll"], done.maxY <= list.minY, list.maxY <= add.minY,
                          [done, add, list].allSatisfy({ min($0.width, $0.height) >= 43 && bounds.contains($0) }),
                          let selected = frames["pickerRow." + desk.current.id.uuidString],
                          list.insetBy(dx: -1, dy: -1).contains(selected),
                          frames["sessionsStrip"] == nil, !frames.keys.contains(where: { $0.hasPrefix("sessionsClose.") }),
                          pages.allSatisfy({ (frames["pickerRow." + $0.id.uuidString]?.height ?? 0) >= 47 }) else {
                        throw Failure(detail: "Clipped session picker \(size) \(frames)")
                    }
                }
            }
        }
        desk.showDevices()
        let stale = pages[2].id
        desk.close(stale)
        let replacement = LayoutInput()
        try insert(2, replacement)
        desk.current.remote.selectComputer(names[2])
        desk.close(stale)
        desk.resumeDisplay(stale, host: names[2])
        desk.select(stale)
        guard desk.tabs.count == pages.count, desk.tabs.last?.id != stale, !desk.current.remote.busy,
              links[2].stops == 1, replacement.stops == 0, desk.interruption == nil,
              desk.tabs.dropLast().map(\.id) == pages.filter({ $0.id != stale }).map(\.id)
        else { throw Failure(detail: "Old actions reached a replacement session") }
        pages[0].remote.fixtureInterruption(.retryFailed)
        pages[0].remote.disconnect()
        desk.synchronize(pages[0].id)
        guard let notice = desk.interruption, !notice.canRetry, notice.reason == .retryFailed,
              desk.savedDisplay(names[0]) == nil else { throw Failure(detail: "Missing failed restore notice") }
        desk.current.remote.selectComputer(names[1])
        desk.resumeDisplay(pages[1].id, host: names[1])
        guard !desk.current.remote.busy else { throw Failure(detail: "Navigated behind a modal") }
        try render(Home(rendering: desk), size: CGSize(width: 390, height: 844), dark: true,
                   name: "sessionfailure") { frames, bounds in
            guard let panel = frames["occupancyCard"], bounds.contains(panel) else {
                throw Failure(detail: "Missing recovery failure card")
            }
        }
        desk.respondToInterruption(notice.id, retry: false)
        desk.closeAll()
        guard replacement.stops == 1, links.allSatisfy({ $0.stops == 1 }), desk.tabs.isEmpty else {
            throw Failure(detail: "Session cleanup failed")
        }
        print("Device tabs: 12 home sizes/themes, 12 picker variants including last selection, read-only resume, single close and stale IDs passed")
    }

    private static func checkPageSwitching() throws {
        let suite = "HandySessions." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No isolated preferences") }
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set(["studio.invalid", "laptop.invalid"], forKey: "devices")
        defaults.set("studio.invalid", forKey: "preferredHost")
        let a = Remote(preferences: defaults)
        let desk = ControllerWorkspace(initial: a)
        let first = desk.current.id
        let one = LayoutInput(), two = LayoutInput()
        a.attachFixture(one, host: "studio.invalid")
        a.busy = true
        desk.showDevices()
        let b = desk.current.remote
        let second = desk.current.id
        b.attachFixture(two, host: "laptop.invalid")
        b.busy = true
        b.ready = true
        desk.synchronize(second)
        desk.sceneChanged(.background)
        desk.select(first)
        guard a.isParked, b.isParked, one.backgroundTransitions == [true],
              two.backgroundTransitions == [true], desk.tabs.count == 2 else {
            throw Failure(detail: "Switching pages while iOS was backgrounded resumed the wrong link")
        }
        desk.sceneChanged(.active)
        guard !a.isParked, b.isParked, one.backgroundTransitions == [true, false],
              two.backgroundTransitions == [true] else { throw Failure(detail: "Only the selected link should resume") }
        desk.showDevices()
        let primary = desk.current.remote
        primary.selectComputer("studio.invalid")
        for (w, h) in [(320, 568), (810, 1080), (1080, 810)] {
            let size = CGSize(width: w, height: h)
            let bounds = CGRect(origin: .zero, size: size)
            let container = UIWindow(frame: bounds)
            let page = Home(rendering: desk)
                .environment(\.scenePhase, .active)
                .environment(\.horizontalSizeClass, w < 600 ? .compact : .regular)
                .environment(\.verticalSizeClass, .regular)
                .environment(\.locale, Locale(identifier: "zh-Hans"))
                .environment(\.colorScheme, w > h ? .dark : .light)
                .frame(width: size.width, height: size.height).ignoresSafeArea()
            let host = UIHostingController(rootView: page)
            guard let root = host.view else { throw Failure(detail: "No directory root") }
            root.frame = bounds
            container.rootViewController = host
            if root.superview == nil { container.addSubview(root) }
            host.beginAppearanceTransition(true, animated: false)
            host.endAppearanceTransition()
            defer {
                host.beginAppearanceTransition(false, animated: false)
                host.endAppearanceTransition()
                root.removeFromSuperview()
                container.rootViewController = nil
            }
            guard let tabs = controlFrames("sessions", in: root)["sessionsStrip"], tabs.height >= 44,
                  bounds.contains(tabs), desk.tabs.count == 2 else { throw Failure(detail: "Tab strip \(size)") }
            try saveSample("tabs", size: size, root: root, container: container)
            desk.showFiles()
            let controls = controlFrames("directory", in: root)
            guard let back = controls["directoryBack"], let search = controls["directorySearch"],
                  let name = controls["directoryName"], name.height < 32, name.width >= 42, let open = controls["directoryOpen"],
                  name.maxX < open.minX, search.minY >= back.maxY, open.minY >= search.maxY,
                  [back, search, open].allSatisfy({ bounds.contains($0) && $0.height >= 43.5 }),
                  desk.filePage.address.isEmpty, !desk.filePage.busy, desk.filePage.fileTarget == nil,
                  primary.selectedHost == "studio.invalid", one.stops + two.stops == 0 else {
                throw Failure(detail: "File directory \(size): \(controls)")
            }
            try saveSample("directory", size: size, root: root, container: container)
            desk.filePage.selectComputer("laptop.invalid")
            desk.showDevices()
            guard primary.selectedHost == "studio.invalid", !desk.showingFiles else {
                throw Failure(detail: "File selection changed the desktop target")
            }
        }
        desk.close(first)
        desk.close(second)
        guard one.stops == 1, two.stops == 1, desk.tabs.isEmpty else { throw Failure(detail: "Leaked hidden link") }
        print("UIKit session switching and independent Files directory passed at 3 sizes")
    }

    private static func checkTabletSelection() throws {
        let suite = "HandySelectionCheck." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No selection domain") }
        defer { defaults.removePersistentDomain(forName: suite) }
        let samples = sampleComputers(Date())
        defaults.set(samples.map(\.id), forKey: "devices")
        let remote = Remote(preferences: defaults)
        let workspace = ControllerWorkspace(initial: remote)
        let home = ComputerHome(remote: remote, panel: .constant(nil),
                                add: {}, open: {}) { EmptyView() }
            .defaultAppStorage(defaults)
            .environment(\.handySessions, workspace)
            .environment(\.tabletSamples, samples)
            .environment(\.locale, Locale(identifier: "zh-Hans"))
            .environment(\.colorScheme, .light)
            .ignoresSafeArea()
        let portrait = CGRect(x: 0, y: 0, width: 810, height: 1080)
        let landscape = CGRect(x: 0, y: 0, width: 1080, height: 810)
        let window = UIWindow(frame: portrait)
        let host = UIHostingController(rootView: home)
        window.rootViewController = host
        guard let root = host.view else { throw Failure(detail: "No tablet browser") }
        if root.superview == nil { window.addSubview(root) }
        host.beginAppearanceTransition(true, animated: false)
        host.endAppearanceTransition()
        defer { root.removeFromSuperview(); window.rootViewController = nil }
        func render(_ rect: CGRect) -> [String: CGRect] {
            window.frame = rect
            root.frame = rect
            // Check during the selection fade and after it settles. Split pages
            // share the viewport; a one-column page must occupy the whole area.
            let entering = controlFrames("", in: root)
            let single = TabletHomeLayout(directory: rect.size, largeType: false).portrait
            for name in ["tabletRail", "tabletDetail"] {
                if let frame = entering[name], single ? frame != rect : !rect.contains(frame) {
                    return ["outOfBoundsDuringAnimation": frame]
                }
            }
            return controlFrames("", in: root)
        }
        for (width, height) in [(320, 568), (390, 844), (568, 320), (507, 730)] {
            let phone = CGRect(x: 0, y: 0, width: width, height: height)
            let items = render(phone)
            guard items["tabletRail"] == phone, items["homeConnect"] == nil, items["homeSwitch"] == nil,
                  let gear = items["tabletSettings"], phone.contains(gear),
                  let search = items["tabletSearch"], phone.contains(search),
                  let add = items["homeAdd"], let list = items["tabletScroll"],
                  phone.contains(add) || reveal("homeAdd", in: root, panel: list, frame: add) else {
                throw Failure(detail: "Phone must open to a usable computer list \(phone) \(items)")
            }
            try saveSample("phones", size: phone.size, root: root, container: window)
            remote.selectComputer(samples[1].id)
            let chosen = render(phone)
            guard chosen["tabletRail"] == nil, chosen["tabletDetail"] == phone,
                  let back = chosen["tabletBack"], phone.contains(back), chosen["homeHost"] == nil,
                  chosen["tabletDirect"] == nil, let connect = chosen["homeConnect"],
                  let mouse = chosen["homeMouse"], let files = chosen["homeFiles"],
                  mouse.minY > connect.maxY && (width < 365 ? mouse.maxY < files.minY : mouse.maxX < files.minX),
                  [connect, mouse, files].allSatisfy({ $0.height >= 44 && $0.width >= 100 }),
                  phone.contains(files) || reveal("homeFiles", in: root, panel: phone, frame: files) else {
                throw Failure(detail: "Phone task routing or bounds \(phone) \(chosen)")
            }
            try saveSample("selected", size: phone.size, root: root, container: window)
            remote.tabletDetailVisible = false
            guard render(phone)["tabletRail"] == phone, remote.selectedHost == samples[1].id else {
                throw Failure(detail: "Back lost the selected computer")
            }
        }
        for (w, h) in [(667, 320), (812, 336), (744, 390)] {
            let phone = CGRect(x: 0, y: 0, width: w, height: h)
            remote.selectComputer(samples[1].id)
            let frames = render(phone)
            guard let rail = frames["tabletRail"], let detail = frames["tabletDetail"],
                  rail.maxX <= detail.minX, phone.contains(rail), phone.contains(detail),
                  let add = frames["homeAdd"], rail.contains(add),
                  ["homeConnect", "homeMouse", "homeFiles", "tabletPicture", "tabletTitle"].allSatisfy({
                    frames[$0].map(detail.contains) == true
                  }) else { throw Failure(detail: "Landscape phone tasks require scrolling \(frames)") }
            try saveSample("selected", size: phone.size, root: root, container: window)
        }
        remote.tabletDetailVisible = false
        let list = render(portrait)
        guard list["tabletRail"] == portrait, list["homeConnect"] == nil else {
            throw Failure(detail: "Portrait leaked a desktop chooser")
        }
        remote.selectComputer(samples[1].id)
        let details = render(portrait)
        guard details["tabletRail"] == nil, details["tabletBack"] != nil, details["tabletDetail"] == portrait,
              details["tabletDirect"] == nil, ["homeConnect", "homeFiles", "homeMouse", "homePin", "tabletOptions"].allSatisfy({
                  details[$0].map(portrait.contains) == true
              }) else { throw Failure(detail: "Portrait device view \(details)") }
        try saveSample("detail", size: portrait.size, root: root, container: window)
        let wide = render(landscape)
        guard wide["tabletRail"] != nil, wide["tabletDetail"] != nil else { throw Failure(detail: "No detail sidebar") }
        for sample in samples {
            remote.selectComputer(sample.id)
            let selected = render(landscape)
            for name in ["homeConnect", "homeFiles", "homeMouse", "tabletSearch", "homeAdd", "tabletPicture"] {
                guard let anchor = wide[name], let actual = selected[name], actual == anchor else {
                    throw Failure(detail: "Moving target on selection: \(name)")
                }
            }
            guard remote.selectedHost == sample.id, remote.supportsDirect == sample.id.hasSuffix(".local"),
                  !remote.busy, remote.fileTarget == nil else {
                throw Failure(detail: "Selection changed the target, path choices or session")
            }
        }
        guard render(portrait)["homeConnect"] != nil else { throw Failure(detail: "Lost selection after rotating") }
        remote.tabletDetailVisible = false
        guard render(portrait)["tabletRail"] == portrait else { throw Failure(detail: "Cannot return to list") }
        for width in [320, 507, 748] {
            let small = CGRect(x: 0, y: 0, width: width, height: 212)
            let frames = render(small)
            guard let search = frames["tabletSearch"], let list = frames["tabletScroll"],
                  let gear = frames["tabletSettings"], small.contains(search), small.contains(gear),
                  !gear.intersects(search), list.height >= 80, list.minY >= search.maxY, small.contains(list) else {
                throw Failure(detail: "Keyboard hid search results in abbreviated tablet window \(small) \(frames)")
            }
        }
        remote.selectComputer("Office-PC")
        guard remote.supportsDirect, !remote.preferDirect else { throw Failure(detail: "Windows local hostname") }
        remote.preferDirect = true
        remote.selectComputer("book.local")
        guard remote.supportsDirect, !remote.preferDirect else { throw Failure(detail: "Direct preference leaked") }
        remote.setDefaultRate(.kbps2048)
        remote.setDefaultStrategy(.video)
        remote.strategy = .office
        remote.displayRate = .kbps4096
        remote.setAutoReconnect(false)
        let page = remote.newPage()
        guard !page.autoReconnect, page.strategy == .video, page.displayRate == .kbps2048 else {
            throw Failure(detail: "A live desktop overwrote the defaults for new connections")
        }
        let next = Remote(preferences: defaults)
        guard !next.autoReconnect, next.strategy == .video, next.displayRate == .kbps2048,
              !next.tabletDetailVisible, !next.preferDirect else { throw Failure(detail: "Settings persistence") }
        print("Tablet list, detail, stable selection, direct preference and settings relaunch passed")
    }

    private static func checkTabletRows() throws {
        // The keyboard takes a large portion of a landscape iPad, but it must
        // not replace the active field with an entirely different form.
        for (width, height, keyboard, stacked) in [(1080, 810, 392, false), (1024, 1366, 445, true),
                                                   (810, 1080, 390, true), (1180, 820, 414, false)] {
            let visible = CGSize(width: width, height: height - keyboard)
            guard let layout = TabletHomeLayout(visible, largeType: false, bottomInset: CGFloat(keyboard)),
                  layout.portrait == stacked else {
                throw Failure(detail: "Keyboard replaced the tablet connection controls at \(visible)")
            }
        }
        let sample = sampleComputers(Date())
        let pinned = ComputerRow(host: "first.invalid", preferred: true, saved: false, nearby: false)
        let rows = sample.map(\.row) + [pinned]
        let directory = DirectoryPresence()
        let saved = ComputerRow.list(preferred: pinned.host, saved: ["one.invalid", "two.invalid", "one.invalid"],
                                     nearby: ["one.invalid", "nearby.invalid"])
        let targets = DirectoryPresence.targets(in: saved) { $0 == "two.invalid" }
        guard targets == ["one.invalid"], !directory.refreshing,
              !DirectoryPresence.shouldProbe(.unsupported, age: 20, manual: false),
              DirectoryPresence.shouldProbe(.unsupported, age: 20, manual: true),
              DirectoryPresence.shouldProbe(.unsupported, age: 120, manual: false),
              DirectoryPresence.shouldProbe(.unknown, age: 20, manual: false),
              sample.last?.badge(HandyPalette(scheme: .light), connection: nil).label == "不支持查询",
              sample.last?.badge(HandyPalette(scheme: .light), connection: .desktop).label == "已连接" else {
            throw Failure(detail: "Known devices, active sessions or query capability labels")
        }
        directory.requestRefresh()
        directory.requestRefresh()
        guard directory.refreshing, directory.revision == 1 else {
            throw Failure(detail: "An overlapping refresh started a second round")
        }
        guard TabletDeviceFilter.allCases.map({ filter in rows.filter(filter.includes).count }) == [5, 4, 1],
              sample.filter({ $0.matches("旅行") }).map(\.id) == ["mobile.invalid"],
              sample.filter({ $0.matches("STUDIO.") }).map(\.id) == ["studio.local"],
              sample.filter({ $0.matches("台式") }).map(\.id) == ["studio.local"],
              sample.filter({ $0.matches("随身") }).map(\.id) == ["mobile.invalid"],
              sample.filter({ $0.matches("") }).count == 4,
              !sample.contains(where: { $0.matches("unknown") }) else {
            throw Failure(detail: "Tablet address, alias, model, name or pairing filters")
        }
    }

    @MainActor private final class RefusalSample: ObservableObject {
        @Published var visible = false
    }

    private struct OccupiedSample: View {
        @ObservedObject var sample: RefusalSample
        var body: some View {
            if sample.visible {
                DesktopOccupancyPopup(computer: "工作室主机", reason: .active, mayRelease: true,
                                      owner: "书房平板", cancel: {}, release: {})
            }
        }
    }

    private static func connectionControls(_ size: CGSize, saved: Bool = true,
                                           category: ContentSizeCategory = .large, alternateColor: Bool = false) throws {
        let suite = "HandyConnectionCheck." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No preferences") }
        defer { defaults.removePersistentDomain(forName: suite) }
        let reference = size == CGSize(width: 820, height: 1180) || size == CGSize(width: 1180, height: 820)
        let devices = reference && saved ? sampleComputers(Date()) : []
        if !devices.isEmpty {
            defaults.set(devices.map(\.id), forKey: "devices")
        } else if saved {
            defaults.set("test-desktop-with-a-long-name.invalid", forKey: "preferredHost")
            defaults.set(["another.invalid"], forKey: "devices")
        }
        let bounds = CGRect(origin: .zero, size: size)
        let container = UIWindow(frame: bounds)
        let dark = (size.width > size.height) != alternateColor
        let sample = RefusalSample()
        let overlay = Home(preferences: defaults)
            .overlay { OccupiedSample(sample: sample) }
            .environment(\.scenePhase, .active)
            .environment(\.tabletSamples, devices)
            .environment(\.horizontalSizeClass, size.width < 600 ? .compact : .regular)
            .environment(\.verticalSizeClass, size.height < 400 ? .compact : .regular)
            .environment(\.sizeCategory, category)
            .environment(\.colorScheme, dark ? .dark : .light)
            .environment(\.locale, Locale(identifier: "zh-Hans"))
            .frame(width: size.width, height: size.height)
            .ignoresSafeArea()
        let host = UIHostingController(rootView: overlay)
        guard let root = host.view else { throw Failure(detail: "No connection form") }
        root.frame = bounds
        container.rootViewController = host
        if root.superview == nil { container.addSubview(root) }
        host.beginAppearanceTransition(true, animated: false)
        host.endAppearanceTransition()
        defer {
            host.beginAppearanceTransition(false, animated: false)
            host.endAppearanceTransition()
            root.removeFromSuperview()
            container.rootViewController = nil
        }
        let frames = controlFrames("home", in: root)
        let tablet = controlFrames("tablet", in: root)
        let compact = size.height < 344
        let single = size.width < (size.height < 440 ? 600 : 736) || size.width <= size.height ||
            [.accessibilityLarge, .extraExtraExtraLarge].contains(category)
        if !compact {
            let portrait = single
            let expected = saved && !portrait ? ["homeAdd", "homePin", "homeConnect", "homeMouse", "homeFiles"] : ["homeAdd"]
            guard container.isHidden, Set(frames.keys) == Set(expected), let add = frames["homeAdd"],
                  let rail = tablet["tabletRail"], let heading = tablet["tabletHeading"],
                  let filter = tablet["tabletFilter"], let refresh = tablet["tabletRefresh"],
                  let search = tablet["tabletSearch"], let scroll = tablet["tabletScroll"],
                  let settings = tablet["tabletSettings"], rail.minX < 1, rail.width >= 260,
                  rail.height >= size.height - 1, rail.contains(heading), heading.contains(settings),
                  search.width > 180, search.maxY <= refresh.minY, filter.maxX <= refresh.minX,
                  scroll.minY >= refresh.maxY, scroll.maxY <= add.minY, rail.contains(add),
                  abs(size.height - add.maxY - 16) <= 1,
                  [search, refresh, filter, settings, add].allSatisfy({ $0.height >= 43.5 && $0.width >= 43.5 }),
                  tablet["tabletKindHeading"] == nil else {
                throw Failure(detail: "Tablet device navigation \(size): \(tablet), \(frames)")
            }
            if portrait {
                guard rail.width == size.width, tablet["tabletDetail"] == nil, tablet["tabletHero"] == nil else {
                    throw Failure(detail: "Portrait starts with devices only")
                }
            } else if saved {
                guard rail.width <= 356, let detail = tablet["tabletDetail"], detail.minX >= rail.maxX,
                      let hero = tablet["tabletHero"], let picture = tablet["tabletPicture"],
                      let title = tablet["tabletTitle"], let submit = frames["homeConnect"],
                      let mouse = frames["homeMouse"], let files = frames["homeFiles"],
                      tablet["tabletDirect"] == nil, hero.contains(picture), hero.contains(title),
                      picture.maxY <= title.minY, abs(picture.midX - detail.midX) <= 1,
                      abs(submit.midX - detail.midX) <= 1, submit.minY >= hero.maxY,
                      mouse.minY > submit.maxY, files.minX > mouse.maxX,
                      [submit, mouse, files].allSatisfy({ detail.contains($0) && $0.height >= 44 && $0.width >= 100 })
                else { throw Failure(detail: "Tablet task overlap \(size): \(tablet), \(frames)") }
            } else if tablet["tabletEmpty"] == nil {
                throw Failure(detail: "First use needs an empty selection")
            }
            if reference && saved {
                guard let table = tablet["tabletTable"], table.height >= 4 * 72,
                      scroll.insetBy(dx: -1, dy: -1).contains(table) else {
                    throw Failure(detail: "All four known devices must fit at \(size): \(tablet)")
                }
            }
            if saved && category == .large && (reference || size.width == 390 || size.width == 507
                                                || size == CGSize(width: 810, height: 1080)
                                                || size == CGSize(width: 1080, height: 810)) {
                try saveSample(alternateColor ? "alt" : "home", size: size, root: root, container: container)
            }
            if reference && !alternateColor && saved && category == .large {
                sample.visible = true
                let cards = controlFrames("occupancy", in: root)
                guard let card = cards["occupancyCard"], card.width >= 320, card.height > 200,
                      abs(card.midX - bounds.midX) < 1, abs(card.midY - bounds.midY) < 1,
                      bounds.contains(card), frames == controlFrames("home", in: root),
                      tablet == controlFrames("tablet", in: root) else {
                    throw Failure(detail: "Occupancy popup shifted underlying content \(cards)")
                }
                try saveSample("occupied", size: size, root: root, container: container)
                sample.visible = false
                guard controlFrames("occupancy", in: root).isEmpty,
                      frames == controlFrames("home", in: root) else {
                    throw Failure(detail: "Dismissing occupancy moved the underlying home")
                }
            }
            return
        }
        guard let rail = tablet["tabletRail"], let scroll = tablet["tabletScroll"],
              let settings = tablet["tabletSettings"], let add = frames["homeAdd"],
              let search = tablet["tabletSearch"], rail.contains(settings), rail.contains(search),
              !search.intersects(settings), scroll.height >= 80, (frames["homeConnect"] == nil) == single,
              rail.contains(add) || reveal("homeAdd", in: root, panel: scroll, frame: add) else {
            throw Failure(detail: "Narrow directory controls \(size): \(tablet) \(frames)")
        }
    }

    private static func saveSample(_ name: String, size: CGSize, root: UIView, container: UIWindow,
                                   dragging: UILabel? = nil, systemPasteSlot: CGRect? = nil) throws {
        guard let flag = CommandLine.arguments.firstIndex(of: "--home-samples") else { return }
        guard container.isHidden, !container.isKeyWindow, root.window === container,
              dragging == nil || (dragging?.window === container && dragging?.text == "拖拽中") else {
            throw Failure(detail: "Expected only the hidden layout fixture")
        }
        let folder = URL(fileURLWithPath: CommandLine.arguments[flag + 1], isDirectory: true)
        let file = folder.appendingPathComponent("\(name)-\(Int(size.width))x\(Int(size.height)).png")
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let bytes = UIGraphicsImageRenderer(size: size, format: format).pngData { context in
            root.layer.render(in: context.cgContext)
            if let slot = systemPasteSlot {
                // Offscreen Catalyst windows don't render the secure PasteButton.
                // Annotate its measured slot in the *export* only. This isn't a
                // replacement view or a claim about the system button artwork.
                let amber = UIColor(red: 1, green: 0.69, blue: 0.34, alpha: 1)
                let outline = UIBezierPath(roundedRect: slot.insetBy(dx: 3, dy: 5), cornerRadius: 9)
                outline.setLineDash([3, 3], count: 2, phase: 0)
                amber.setStroke()
                outline.stroke()
                let symbol = UIImage.SymbolConfiguration(pointSize: 17, weight: .medium)
                if let glyph = UIImage(systemName: "doc.on.clipboard", withConfiguration: symbol) {
                    glyph.withTintColor(amber, renderingMode: .alwaysOriginal)
                        .draw(at: CGPoint(x: slot.midX - glyph.size.width / 2, y: slot.midY - glyph.size.height / 2))
                }
            }
            if let dragging {
                let rect = dragging.convert(dragging.bounds, to: root)
                context.cgContext.translateBy(x: rect.minX, y: rect.minY)
                dragging.layer.displayIfNeeded()
                dragging.layer.render(in: context.cgContext)
            }
        }
        try bytes.write(to: file, options: .withoutOverwriting)
    }

    private static func checkShortcutEdits() throws {
        let firstRun = try ShortcutEdits(Data())
        for target in SavedShortcut.Target.allCases {
            let presets = firstRun.items.filter { $0.target == target }
            let keys = presets.map(\.keys)
            let modifier: UInt16 = target == .mac ? 55 : 59
            let search: [UInt16] = target == .mac ? [55, 49] : [55, 1]
            guard keys == [search, [59, 32], [modifier, 8], [modifier, 9], [48], [36]],
                  presets.map(\.buttonIcon) == [.search, nil, .copy, .paste, .tab, .enter],
                  presets.filter(\.isPaste) == [presets[3]], presets.allSatisfy({ $0.events(mac: target == .mac) != nil }),
                  firstRun.missingPresets(for: target).isEmpty else {
                throw Failure(detail: "Missing first-run shortcut presets on \(target.rawValue): \(keys)")
            }
            // An older list with a renamed copy, a custom entry called Paste and a different target.
            let retained = [SavedShortcut(target: target, name: "剪贴", keys: [modifier, 8]),
                            SavedShortcut(target: target == .mac ? .windows : .mac, keys: [48]),
                            SavedShortcut(target: target, name: "粘贴", keys: [123])]
            let data = try JSONEncoder().encode(retained)
            var existing = try ShortcutEdits(data)
            let missing = existing.missingPresets(for: target)
            guard existing.items == retained, missing.map(\.keys) == [search, [59, 32], [48], [36]] else {
                throw Failure(detail: "Custom rows were replaced or offered duplicate presets")
            }
            try existing.addPresets(missing, for: target)
            var icon = retained[0]
            icon.icon = .right
            try existing.apply(icon, replacing: retained[0])
            let saved = try ShortcutEdits(existing.commit(over: data))
            guard saved.items == existing.items, saved.items[0].buttonIcon == .right,
                  saved.items[0].keys == retained[0].keys, saved.items[1] == retained[1],
                  saved.missingPresets(for: target).isEmpty,
                  (try? existing.addPresets(missing, for: target)) == nil else {
                throw Failure(detail: "Icons or preset restore changed bindings or created duplicates")
            }
        }
        let spaces = SavedShortcut(target: .mac, keys: [59, 123])
        let nextField = SavedShortcut(target: .windows, keys: [60, 48])
        guard ShortcutIcon.allCases.allSatisfy({ $0.image != nil }),
              SavedShortcut(target: .mac, keys: [36], icon: .text).buttonIcon == nil,
              spaces.title == "Ctrl+←", spaces.keycapPrefix == "Ctrl+", spaces.buttonIcon == .left,
              nextField.title == "右Shift+Tab", nextField.keycapPrefix == "右Shift+", nextField.buttonIcon == .tab else {
            throw Failure(detail: "Missing outline or a hidden modifier")
        }
        guard try ShortcutEdits(Data("[]".utf8)).items.isEmpty else {
            throw Failure(detail: "Deleted shortcuts came back")
        }
        let original = SavedShortcut(target: .mac, name: "旧名称", keys: [55, 8])
        let storage = try SavedShortcut.updating(Data(), original: nil, with: original)
        var batch = try ShortcutEdits(storage)
        var updated = original
        updated.name = "复制"
        updated.keys = [54, 8]
        let first = SavedShortcut(target: .windows, name: "复制", keys: [59, 8])
        let second = SavedShortcut(target: .windows, name: "新窗口", keys: [62, 45])
        try batch.apply(first, replacing: nil)
        try batch.apply(updated, replacing: original)
        try batch.apply(second, replacing: nil)
        var duplicate = second
        duplicate.name = first.name
        guard batch.hasChanges, batch.items == [updated, first, second],
              (try? batch.apply(duplicate, replacing: second)) == nil, batch.items.last == second,
              try SavedShortcut.decode(storage) == [original] else {
            throw Failure(detail: "Staging shortcuts changed storage, order or name checks")
        }
        try batch.apply(nil, replacing: first)
        let committed = try batch.commit(over: storage)
        guard try SavedShortcut.decode(committed) == [updated, second],
              (try? batch.commit(over: Data())) == nil,
              (try? batch.apply(nil, replacing: first)) == nil,
              (try? batch.apply(first, replacing: second)) == nil,
              (try? ShortcutEdits(Data([1]))) == nil else {
            throw Failure(detail: "A stale or corrupt shortcut list could be overwritten")
        }
        var cancelled = try ShortcutEdits(committed)
        try cancelled.apply(nil, replacing: updated)
        guard try ShortcutEdits(committed).items == [updated, second] else {
            throw Failure(detail: "Cancelled deletion persisted")
        }
        print("Batch shortcut add, rename, delete, platform isolation, cancel and stale window passed")
    }

    /// Exercise UIKit's actual interactive movement and its data source. Only
    /// the recognizer states are supplied by the fixture. No drag providers.
    private static func checkShortcutMovement() throws {
        let key = "handy.shortcutButtons.v1"
        let domain = "HandyMoves." + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: domain) else { throw Failure(detail: "No move domain") }
        defer { prefs.removePersistentDomain(forName: domain) }
        let values = [SavedShortcut(target: .windows, keys: [59, 8]), SavedShortcut(target: .mac, keys: [55, 8]),
                      SavedShortcut(target: .windows, name: "查找", keys: [59, 3]), SavedShortcut(target: .windows, keys: [59, 9])]
        let data = try JSONEncoder().encode(values)
        prefs.set(data, forKey: key)
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 590, height: 650))
        let editor = ShortcutButtonEditor().defaultAppStorage(prefs).environment(\.scenePhase, .active)
        let host = UIHostingController(rootView: editor)
        window.rootViewController = host
        guard let root = host.view else { throw Failure(detail: "No move editor") }
        if root.superview == nil { window.addSubview(root) }
        root.frame = window.bounds
        host.beginAppearanceTransition(true, animated: false)
        host.endAppearanceTransition()
        defer {
            host.beginAppearanceTransition(false, animated: false)
            host.endAppearanceTransition()
            root.removeFromSuperview()
            window.rootViewController = nil
        }
        func collection(_ v: UIView) -> UICollectionView? {
            if let list = v as? UICollectionView, list.delegate is MobileShortcutList.Coordinator { return list }
            for sub in v.subviews { if let list = collection(sub) { return list } }
            return nil
        }
        _ = controlFrames("chord.", in: root)
        guard let list = collection(root), let handler = list.delegate as? MobileShortcutList.Coordinator,
              !list.dragInteractionEnabled,
              list.gestureRecognizers?.contains(where: { ($0 as? UILongPressGestureRecognizer)?.minimumPressDuration == 0.35 }) == true
        else { throw Failure(detail: "Missing local shortcut press gesture") }
        func drag(_ from: Int, _ to: Int, _ x: CGFloat, _ end: UIGestureRecognizer.State, _ expected: [Int]) throws {
            let source = IndexPath(item: from, section: 0), target = IndexPath(item: to, section: 0)
            guard let first = list.cellForItem(at: source), let last = list.cellForItem(at: target) else {
                throw Failure(detail: "Missing shortcut rows")
            }
            let start = CGPoint(x: x, y: first.frame.midY), finish = CGPoint(x: x, y: last.frame.midY)
            handler.track(.began, at: start)
            handler.track(.changed, at: finish)
            RunLoop.current.run(until: Date().addingTimeInterval(0.26))
            handler.track(end, at: finish)
            RunLoop.current.run(until: Date().addingTimeInterval(0.32))
            let frames = controlFrames("chord.", in: root)
            let rows = expected.map { values[$0] }
            let ys = rows.compactMap { frames["chord.item." + $0.id.uuidString]?.midY }
            guard handler.items == rows, handler.owner.rows == rows, ys.count == rows.count, ys == ys.sorted(),
                  prefs.data(forKey: key) == data, frames["chord.done"] == nil else {
                throw Failure(detail: "Shortcut drag \(from) to \(to) gave \(handler.items.map(\.title)), positions \(ys)")
            }
        }
        try drag(0, 2, 22, .cancelled, [0, 2, 3])
        try drag(2, 0, 302, .ended, [3, 0, 2])
        try drag(1, 2, 25, .ended, [3, 2, 0])
        try drag(1, 1, 550, .ended, [3, 2, 0])
        guard handler.actions(at: IndexPath(item: 1, section: 0))?.actions.first?.style == .destructive,
              list.cellForItem(at: IndexPath(item: 0, section: 0))?.contentView.accessibilityCustomActions?.map(\.name) == ["下移", "删除"]
        else { throw Failure(detail: "Delete or accessible moves missing after drop") }
        print("UIKit shortcut list moved up/down from full row, cancelled, held still and retained draft, swipe and VoiceOver actions")
    }

    private static func checkWorkspaces() throws {
        guard FileReview.sizeLabel(0) == "0 B", FileReview.sizeLabel(7) == "7 B",
              FileReview.sizeLabel(999) == "999 B" else {
            throw Failure(detail: "Small files must not be rounded down to zero")
        }
        for (width, height) in [(820, 1180), (1180, 820), (507, 730)] {
            let size = CGSize(width: width, height: height)
            try recipeControls(size)
            if width > 700 { try fileControls(size) }
        }
        for (width, height) in [(320, 568), (390, 844), (580, 650)] {
            try shortcutButtons(CGSize(width: width, height: height))
        }
        print("Tablet shortcuts and file navigation passed")
    }

    // Run the actual editor and SwiftUI text field through the same layout
    // contraction/expansion as the tablet IME, entirely inside a private window.
    private static func checkShortcutDraft() throws {
        let domain = "HandyEditorCheck." + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: domain) else { throw Failure(detail: "No editor prefs") }
        defer { prefs.removePersistentDomain(forName: domain) }
        var closed = false
        func findName(_ parent: UIView) -> UITextField? {
            if let field = parent as? UITextField { return field }
            for child in parent.subviews {
                if let field = findName(child) { return field }
            }
            return nil
        }
        for target in SavedShortcut.Target.allCases {
            let size = CGSize(width: 540, height: 680)
            let window = UIWindow(frame: CGRect(origin: .zero, size: size))
            let draft = SavedShortcut(target: target)
            let view = ShortcutButtonEditor(composing: draft) { closed = true }
                .defaultAppStorage(prefs).environment(\.locale, Locale(identifier: "zh-Hans"))
            let host = UIHostingController(rootView: view)
            window.rootViewController = host
            guard let root = host.view else { throw Failure(detail: "Missing name editor") }
            if root.superview == nil { window.addSubview(root) }
            host.beginAppearanceTransition(true, animated: false)
            host.endAppearanceTransition()
            defer {
                host.beginAppearanceTransition(false, animated: false)
                host.endAppearanceTransition()
                root.removeFromSuperview()
                window.rootViewController = nil
            }
            func name(_ height: CGFloat) throws -> UITextField {
                window.frame.size.height = height
                root.frame = window.bounds
                root.setNeedsLayout()
                _ = controlFrames("", in: root)
                guard !closed, let field = findName(root) else {
                    throw Failure(detail: "Keyboard transition lost the shortcut editor at \(height)")
                }
                return field
            }
            let field = try name(size.height)
            _ = field.becomeFirstResponder()
            let compact = try name(358)
            let value = "测试 42"
            compact.text = value
            compact.sendActions(for: .editingChanged)
            _ = try name(358)
            _ = compact.resignFirstResponder()
            NotificationCenter.default.post(name: UIResponder.keyboardDidHideNotification, object: nil)
            let restored = try name(size.height)
            guard restored.text == value, !closed, prefs.data(forKey: "handy.shortcutButtons.v1") == nil else {
                throw Failure(detail: "Hiding the keyboard lost the name or committed a partial shortcut")
            }
            _ = restored.becomeFirstResponder()
            _ = try name(365)
            _ = restored.delegate?.textFieldShouldReturn?(restored)
            _ = root.endEditing(true)
            let returned = try name(size.height)
            guard returned.text == value, !closed else {
                throw Failure(detail: "Return dismissed shortcut settings or lost the draft")
            }
        }
        print("UIKit shortcut draft retained through field resignation, keyboard hide, Return and resize on both platforms")
    }

    private static func shortcutButtons(_ size: CGSize) throws {
        let suite = "HandyButtonsCheck." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No isolated storage") }
        defer { defaults.removePersistentDomain(forName: suite) }
        let bounds = CGRect(origin: .zero, size: size)
        let container = UIWindow(frame: bounds)
        let editor = ShortcutComposer(value: SavedShortcut(target: .windows), existing: false,
                                      back: {}, apply: { _ in }).defaultAppStorage(defaults)
            .environment(\.locale, Locale(identifier: "zh-Hans"))
            .environment(\.sizeCategory, size.width == 390 ? .accessibilityMedium : .large)
            .environment(\.colorScheme, size.width > 400 ? .dark : .light)
            .frame(width: size.width, height: size.height)
        let host = UIHostingController(rootView: editor)
        guard let root = host.view else { throw Failure(detail: "No shortcut buttons") }
        container.rootViewController = host
        if root.superview == nil { container.addSubview(root) }
        root.frame = bounds
        host.beginAppearanceTransition(true, animated: false)
        host.endAppearanceTransition()
        defer {
            host.beginAppearanceTransition(false, animated: false)
            host.endAppearanceTransition()
            root.removeFromSuperview()
            container.rootViewController = nil
        }
        let frames = controlFrames("chord.", in: root)
        guard let icons = frames["chord.icons"], icons.height >= 44,
              bounds.insetBy(dx: -1, dy: -1).contains(icons) else {
            throw Failure(detail: "Shortcut icon choices missing at \(size)")
        }
        for keys in [[59, 56, 58, 55], [123, 126, 125, 124]] {
            let row = keys.compactMap { frames["chord.\($0)"] }
            guard row.count == 4, row.allSatisfy({ bounds.insetBy(dx: -1, dy: -1).contains($0) &&
                    $0.width >= 43.5 && $0.height >= 43.5 }),
                  zip(row, row.dropFirst()).allSatisfy({ abs($0.minY - $1.minY) < 1 && $0.maxX < $1.minX }) else {
                throw Failure(detail: "Shortcut row clipped or wrapped at \(size): \(row)")
            }
        }
        try saveSample("buttons", size: size, root: root, container: container)
    }

    private static func recipeControls(_ size: CGSize) throws {
        let suite = "HandyRecipeCheck." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No isolated storage") }
        defer { defaults.removePersistentDomain(forName: suite) }
        let remote = Remote(preferences: defaults)
        let bounds = CGRect(origin: .zero, size: size)
        let container = UIWindow(frame: bounds)
        let overlay = ComputerPanelContent(page: .shortcuts, remote: remote, close: {})
            .defaultAppStorage(defaults)
            .environment(\.sizeCategory, .large)
            .environment(\.colorScheme, size.width > size.height ? .dark : .light)
            .environment(\.locale, Locale(identifier: "zh-Hans"))
            .frame(width: size.width, height: size.height)
            .ignoresSafeArea()
        let host = UIHostingController(rootView: overlay)
        guard let root = host.view else { throw Failure(detail: "No shortcut editor") }
        root.frame = bounds
        container.rootViewController = host
        if root.superview == nil { container.addSubview(root) }
        host.beginAppearanceTransition(true, animated: false)
        host.endAppearanceTransition()
        defer {
            host.beginAppearanceTransition(false, animated: false)
            host.endAppearanceTransition()
            root.removeFromSuperview()
            container.rootViewController = nil
        }
        let frames = controlFrames("recipe", in: root)
        guard let name = frames["recipeName"], let macro = frames["recipeEditor"],
              frames["recipeExecute"] == nil, !remote.busy, !remote.ready, name.maxY <= macro.minY,
              bounds.contains(name), bounds.contains(macro), macro.height >= 90 else {
            throw Failure(detail: "Expected an offline editor at \(size): \(frames)")
        }
        if size.width >= 736 {
            guard let rail = frames["recipeRail"], let add = frames["recipeAdd"],
                  add.height >= 43.5, rail.contains(add), rail.width >= 164,
                  rail.maxX <= name.minX, rail.maxX <= macro.minX else {
                throw Failure(detail: "Shortcut sidebar at \(size): \(frames)")
            }
            try saveSample("shortcuts", size: size, root: root, container: container)
        } else if frames["recipeRail"] != nil {
            throw Failure(detail: "Split view needs the compact editor")
        }
    }

    private static func fileControls(_ size: CGSize) throws {
        let bounds = CGRect(origin: .zero, size: size)
        let container = UIWindow(frame: bounds)
        let peer = FileFixture()
        let target = FileTarget(address: "测试电脑 · 合成的长设备名称", client: peer)
        let overlay = FileBrowser(target: target)
            .environment(\.colorScheme, size.width > size.height ? .dark : .light)
            .environment(\.horizontalSizeClass, size.width < 600 ? .compact : .regular)
            .environment(\.verticalSizeClass, size.height < 400 ? .compact : .regular)
            .environment(\.locale, Locale(identifier: "zh-Hans"))
            .frame(width: size.width, height: size.height)
            .ignoresSafeArea()
        let host = UIHostingController(rootView: overlay)
        guard let root = host.view else { throw Failure(detail: "No file browser") }
        root.frame = bounds
        container.rootViewController = host
        if root.superview == nil { container.addSubview(root) }
        host.beginAppearanceTransition(true, animated: false)
        host.endAppearanceTransition()
        defer {
            target.model.close()
            host.beginAppearanceTransition(false, animated: false)
            host.endAppearanceTransition()
            root.removeFromSuperview()
            container.rootViewController = nil
        }
        func check(_ required: [String]) throws {
            let frames = controlFrames("file", in: root)
            guard container.isHidden, Set(frames.keys) == Set(required) else {
                throw Failure(detail: "File controls \(size), got \(frames), expected \(required), \(target.model.status)")
            }
            for (name, frame) in frames {
                guard frame.minX >= -1, frame.maxX <= size.width + 1, frame.width >= 26, frame.height >= 18,
                      frame.minY >= -1, frame.maxY <= size.height + 1 else {
                    throw Failure(detail: "File control \(name) outside \(size): \(frame)")
                }
                for (other, rect) in frames where name != other {
                    if frame.insetBy(dx: 1, dy: 1).intersects(rect) {
                        throw Failure(detail: "Overlapping file controls \(name), \(other) at \(size)")
                    }
                }
            }
        }
        try check(["fileSelect", "fileUpload", "fileRefresh", "fileLocations"])
        let sidebar = controlFrames("tabletFile", in: root)
        if size.width >= 736 && size.height >= 520 {
            let items = controlFrames("file", in: root)
            guard let rail = sidebar["tabletFileRail"], rail.width >= 156,
                  let location = sidebar["tabletFileRoot"], location.height >= 43.5,
                  rail.contains(location), items.values.allSatisfy({ $0.minX >= rail.maxX - 1 && $0.height >= 43.5 }) else {
                throw Failure(detail: "File sidebar clipped controls at \(size): \(sidebar), \(items)")
            }
            if size.width == 820 || size.width == 1180 {
                try saveSample("files", size: size, root: root, container: container)
            }
        } else if sidebar["tabletFileRail"] != nil {
            throw Failure(detail: "File sidebar in compact window")
        }
        target.model.beginSelection()
        target.model.togglePage()
        guard target.model.selection.items.count == 2 else { throw Failure(detail: "File listing failed") }
        try check(["fileSelect", "fileSelectPage", "fileDownloadSelection"])
        guard peer.visits == 1 else { throw Failure(detail: "Selection opened another channel") }
        target.model.endSelection()
        target.model.refreshPermissions()
        try check(["fileLocations"])
        guard target.model.device, let root = target.model.entries.first, root.root?.root == "V"
        else { throw Failure(detail: "Missing read-only root") }
        target.model.open(root)
        try check(["fileSelect", "fileUpload", "fileRefresh", "fileLocations"])
        guard !target.model.canUpload, target.model.hasParent else { throw Failure(detail: "Read-only access changed") }
        target.model.load(0)
        try check(["fileLocations"])
        guard target.model.hasError, target.model.entries.isEmpty, !target.model.offerLegacy else {
            throw Failure(detail: "Withdrawn folder still actionable")
        }
        target.model.refreshPermissions()
        try check(["fileSelect", "fileUpload", "fileRefresh", "fileLocations"])
        guard !target.model.hasError, peer.visits == 5, target.model.location?.root == "transfer"
        else { throw Failure(detail: "Manual refresh did not recover the transfer directory") }
    }

    private static func liveKeyboard() throws {
        let suite = "HandyKeyboardCheck." + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: suite) else { throw Failure(detail: "No preferences") }
        defer { prefs.removePersistentDomain(forName: suite) }
        let remote = Remote(preferences: prefs)
        let sink = LayoutInput()
        remote.attachFixture(sink)
        remote.mode = .control
        remote.ready = true
        remote.busy = true
        let sizes = [(320, 568), (810, 1080), (1080, 810), (568, 320), (390, 844)]
        for (width, height) in sizes {
            let right = width > 320
            let large = width == 390
            let mac = width == 810 || width == 568
            remote.features = try PCFeatures(platform: mac ? "macos" : "windows", capabilities: ["input"])
            guard remote.beginShortcuts(generation: remote.inputGeneration)
            else { throw Failure(detail: "Live keyboard route") }
            defer { remote.endShortcuts(generation: remote.inputGeneration) }
            for page in ShortcutKeyPage.allCases {
                let bounds = CGRect(x: 0, y: 0, width: CGFloat(width), height: CGFloat(height))
                let window = UIWindow(frame: bounds)
                let panel = MobileShortcutPanel(measuring: page, remote: remote, right: right)
                    .environment(\.locale, Locale(identifier: "zh-Hans"))
                    .environment(\.sizeCategory, large ? .accessibilityMedium : .large)
                    .environment(\.colorScheme, width > height ? .dark : .light)
                    .frame(width: bounds.width, height: bounds.height)
                    .ignoresSafeArea()
                let host = UIHostingController(rootView: panel)
                window.rootViewController = host
                guard let root = host.view else { throw Failure(detail: "Missing live keyboard") }
                if root.superview == nil { window.addSubview(root) }
                root.frame = bounds
                host.beginAppearanceTransition(true, animated: false)
                host.endAppearanceTransition()
                defer {
                    host.beginAppearanceTransition(false, animated: false)
                    host.endAppearanceTransition()
                    root.removeFromSuperview()
                    window.rootViewController = nil
                }
                let frames = controlFrames("live", in: root)
                // Compact landscape and large text may scroll. Keep the first row usable.
                let visible = height < 400 || large ? 2 : page.panelKeys.count
                let keys = ShortcutKeyPage.modifiers(right: right) + page.panelKeys.prefix(visible)
                let required = ["liveGroup", "liveLeft", "liveRight"] + keys.map { "liveKey\($0)" }
                for name in required {
                    guard window.isHidden, let frame = frames[name], frame.width >= 43.5, frame.height >= 43.5,
                          bounds.insetBy(dx: -1, dy: -1).contains(frame),
                          frames.allSatisfy({ $0.key == name || !$0.value.intersects(frame.insetBy(dx: 1, dy: 1)) })
                    else { throw Failure(detail: "Live \(page) \(width)x\(height) \(name) \(String(describing: frames[name]))") }
                }
            }
        }
        print("UIKit live keyboard passed at \(sizes.count) sizes across \(ShortcutKeyPage.allCases.count) groups")
    }

    private static func physicalKeyboardEditor() throws {
        var example = PCKeyLayout()
        example[62] = 54
        example[60] = 53
        example[8] = 9
        var writes = 0
        for size in [CGSize(width: 320, height: 568), CGSize(width: 540, height: 770), CGSize(width: 390, height: 844)] {
            let bounds = CGRect(origin: .zero, size: size)
            let container = UIWindow(frame: bounds)
            let largeText = size.width == 390
            container.overrideUserInterfaceStyle = size.width > 400 ? .dark : .light
            let editor = PhysicalKeyEditor(destination: .windows, draft: example) { _ in writes += 1 }
                .environment(\.locale, Locale(identifier: "zh-Hans"))
                .environment(\.sizeCategory, largeText ? .accessibilityMedium : .large)
                .environment(\.colorScheme, size.width > 400 ? .dark : .light)
                .frame(width: size.width, height: size.height)
            let host = UIHostingController(rootView: editor)
            container.rootViewController = host
            guard let root = host.view else { throw Failure(detail: "No physical keyboard editor") }
            if root.superview == nil { container.addSubview(root) }
            root.frame = bounds
            host.beginAppearanceTransition(true, animated: false)
            host.endAppearanceTransition()
            defer {
                host.beginAppearanceTransition(false, animated: false)
                host.endAppearanceTransition()
                root.removeFromSuperview()
                container.rootViewController = nil
            }
            let controls = controlFrames("keyboard", in: root)
            let rows = controls.filter { $0.key.hasPrefix("keyboardMap") }
            guard let title = controls["keyboardTitle"], bounds.contains(title), title.width > 40 else {
                throw Failure(detail: "Missing keyboard layout title")
            }
            try saveSample("keyboard-map", size: size, root: root, container: container)
            let required = size.width > 400 ? PCKeyLayout.modifiers : Array(PCKeyLayout.modifiers.prefix(largeText ? 2 : 4))
            guard container.isHidden, writes == 0, required.allSatisfy({ key in
                guard let frame = rows["keyboardMap\(key)"] else { return false }
                return bounds.insetBy(dx: -1, dy: -1).contains(frame) && frame.height >= 43.5 &&
                    rows.allSatisfy { $0.key == "keyboardMap\(key)" || !$0.value.intersects(frame) }
            }) else { throw Failure(detail: "Physical keyboard editor at \(size): \(rows)") }
        }
        print("UIKit independent left and right mappings passed at phone and tablet sheet sizes")
    }

    private static func directKeyboard() throws {
        // Drive UIKit's own marked range, deletion and insertion APIs without
        // an actual keyboard, first responder, system clipboard or key window.
        var edits: [DirectEdit] = []
        var active = true
        let field = DirectTextField(allowDeletion: true, onFocusLost: {}, active: { _ in active }) {
            edits.append($0)
            return true
        }
        field.frame = CGRect(x: 0, y: 0, width: 240, height: 44)
        guard field.inputAccessoryView == nil, field.rightView == nil, field.placeholder == nil else {
            throw Failure(detail: "Desktop should expose only the user-configured shortcut bar")
        }
        let plain = DirectTextField(allowDeletion: false, onFocusLost: {}, active: { _ in true }) { _ in false }
        guard plain.inputAccessoryView == nil, plain.rightView == nil else {
            throw Failure(detail: "Editing keys exposed in text-only mode")
        }
        func settle() { RunLoop.current.run(until: Date().addingTimeInterval(0.02)) }
        func mark(_ text: String) {
            field.setMarkedText(text, selectedRange: NSRange(location: text.utf16.count, length: 0))
            field.sendActions(for: .editingChanged)
            settle()
        }
        mark("zhong")
        guard field.markedTextRange != nil, edits.isEmpty else { throw Failure(detail: "Pinyin escaped") }
        guard !field.prepareShortcut() else { throw Failure(detail: "Shortcut allowed during composition") }
        field.paste(nil)
        _ = field.delegate?.textFieldShouldReturn?(field)
        field.deleteBackward()
        settle()
        // UIKit may remove one character or the entire marked candidate.
        guard edits.isEmpty, (field.text?.count ?? 0) < 5,
              field.markedTextRange != nil || (field.text ?? "").isEmpty else {
            throw Failure(detail: "Backspace edits \(edits.count), remaining \(field.text?.count ?? -1), marked \(field.markedTextRange != nil)")
        }
        mark("中文🙂")
        field.unmarkText()
        field.sendActions(for: .editingChanged)
        settle()
        guard edits == [.commit("中文🙂")], field.text == "" else {
            throw Failure(detail: "Candidate submission \(edits.count), marked \(field.markedTextRange != nil), units \(field.text?.utf16.count ?? -1)")
        }
        guard field.prepareShortcut() else { throw Failure(detail: "Confirmed input still locked") }
        mark("quxiao")
        mark("")
        field.unmarkText()
        settle()
        guard edits.count == 1 else { throw Failure(detail: "Cancellation leaked") }
        for _ in 0..<2 { field.insertText("a"); settle() }
        field.deleteBackward()
        field.insertText("b")
        _ = field.delegate?.textFieldShouldReturn?(field)
        settle()
        guard edits == [.commit("中文🙂"), .commit("a"), .commit("a"), .key(.backward), .commit("b"), .key(.enter)]
        else { throw Failure(detail: "Repeated characters or return changed order") }
        field.insertText("discard")
        active = false
        field.paste(nil)
        settle()
        active = true
        field.insertText("new")
        settle()
        guard edits.last == .commit("new"), edits.count == 7 else { throw Failure(detail: "Lost focus retained text") }
        field.insertText("late")
        field.finish()
        _ = field.delegate?.textFieldShouldReturn?(field)
        field.unmarkText()
        field.deleteBackward()
        settle()
        guard edits.count == 7, field.text == "" else { throw Failure(detail: "Late keyboard callback") }
        var rejected = [DirectEdit]()
        let invalid = DirectTextField(allowDeletion: true, onFocusLost: {}, active: { _ in true }) { edit in
            rejected.append(edit)
            if case .commit(let text) = edit {
                return (try? ActionRecipe.textInput(text, textOnly: false)) != nil
            }
            return true
        }
        invalid.insertText(String(repeating: "x", count: 16_385))
        _ = invalid.delegate?.textFieldShouldReturn?(invalid)
        settle()
        invalid.deleteBackward()
        invalid.paste(nil)
        _ = invalid.delegate?.textFieldShouldReturn?(invalid)
        guard rejected.count == 1, !invalid.prepareShortcut() else {
            throw Failure(detail: "Editing key followed an oversized submission")
        }
        invalid.insertText("OK")
        settle()
        invalid.deleteBackward()
        guard rejected.suffix(2) == [.commit("OK"), .key(.backward)] else { throw Failure(detail: "Delete button") }
        rejected.removeAll()
        invalid.insertText("汉字")
        invalid.paste(nil)
        settle()
        guard rejected == [.commit("汉字"), .key(.paste)] else {
            throw Failure(detail: "Late candidate, missing or duplicate key")
        }
        print("UIKit marked text, confirmed insertion, cancellation, deletion and focus passed")
    }

    // The system keyboard, its candidate row and accessory can leave only
    // one line for the app. Rotate a single editor without re-creating it.
    private static func directPanel() throws {
        let remote = Remote()
        let sink = LayoutInput()
        sink.edits = []
        remote.attachFixture(sink)
        remote.mode = .control
        remote.features = try PCFeatures(platform: "macos", capabilities: ["input"])
        remote.ready = true
        guard remote.beginDirectTyping(generation: remote.inputGeneration) else {
            throw Failure(detail: "No controller keyboard")
        }
        let generation = remote.inputGeneration
        let host = UIHostingController(rootView: DirectTypingPanel(remote: remote, generation: generation)
            .environment(\.locale, Locale(identifier: "zh-Hans"))
            .environment(\.sizeCategory, HandyLayout.exerciseIOS15 ? .accessibilityLarge : .large)
            .ignoresSafeArea())
        let container = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: 410))
        container.rootViewController = host
        let root = host.view!
        if root.superview == nil { container.addSubview(root) }
        host.beginAppearanceTransition(true, animated: false)
        host.endAppearanceTransition()
        defer { root.removeFromSuperview(); container.rootViewController = nil }
        var original: DirectTextField?
        for (width, height) in [(390, 410), (844, 104), (568, 52), (320, 60), (744, 74), (834, 420), (390, 410)] {
            let bounds = CGRect(x: 0, y: 0, width: width, height: height)
            container.frame = bounds
            root.frame = bounds
            root.setNeedsLayout()
            root.layoutIfNeeded()
            RunLoop.current.run(until: Date().addingTimeInterval(0.04))
            root.layoutIfNeeded()
            var fields: [DirectTextField] = []
            var frames: [String: CGRect] = [:]
            func collect(_ view: UIView) {
                if let field = view as? DirectTextField { fields.append(field) }
                if let name = view.accessibilityIdentifier, name.hasPrefix("fixture.direct") {
                    frames[name] = view.convert(view.bounds, to: root)
                }
                view.subviews.forEach(collect)
            }
            collect(root)
            let limit = bounds.insetBy(dx: -1, dy: -1)
            guard fields.count == 1, let input = fields.first, original == nil || original === input,
                  let panel = frames["fixture.directPanel"], limit.contains(panel), panel.height <= 54,
                  input.placeholder == nil, input.inputAccessoryView == nil, input.bounds.width <= 2,
                  let field = frames["fixture.directField"], let finish = frames["fixture.directFinish"],
                  field.width >= 124, field.height >= 43, finish.height >= 43, finish.width >= 43,
                  limit.contains(field), limit.contains(finish), !field.intersects(finish),
                  remote.inputGeneration == generation, sink.edits?.isEmpty == true else {
                throw Failure(detail: "Keyboard inset \(bounds.size), controls \(frames)")
            }
            original = input
        }
        let copy = SavedShortcut(target: .mac, keys: [55, 8])
        guard remote.setKeyboardDock(.bar, generation: generation),
              remote.setKeyboardDock(.computer, generation: remote.inputGeneration),
              !remote.canExchangeClipboard,
              !remote.sendKeyboardKey(SavedShortcut(target: .windows, keys: [59, 8]), generation: remote.inputGeneration),
              remote.sendKeyboardKey(copy, generation: remote.inputGeneration),
              sink.edits == PCKeys.chord([91, 0x12e]) else {
            throw Failure(detail: "Controller-only Mac keyboard isolation")
        }
        let before = remote.inputGeneration
        remote.sceneActivity(false)
        remote.sceneActivity(true)
        guard remote.keyboardDock == .hidden, !remote.sendKeyboardKey(copy, generation: before) else {
            throw Failure(detail: "A virtual key crossed a scene transition")
        }
        print("UIKit one direct editor survived 7 keyboard inset and rotation layouts")
    }

    static func sampleCorner(in root: UIView, expanded: Bool = true, floating: Bool = false) -> (area: CGRect, rgb: [UInt8], x: Int, y: Int)? {
        let bounds = root.bounds
        let media = PCMobileStage(size: bounds.size, width: 1920, height: 1080, expanded: expanded, floating: floating).media
        guard root.window?.isHidden == true, root.window?.isKeyWindow == false,
              let viewport = DesktopViewport(desktopWidth: 1920, desktopHeight: 1080, in: media),
              let point = viewport.position(x: 32, y: 32),
              let coord = viewport.pixel(at: point), coord.x == 32, coord.y == 32,
              root.hitTest(point, with: nil) is TouchCanvas,
              let pixel = CGContext(data: nil, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
                                    space: CGColorSpaceCreateDeviceRGB(),
                                    bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue),
              let rgb = pixel.data?.assumingMemoryBound(to: UInt8.self)
        else { return nil }
        // Keep the same remote coordinate and threshold as MobileProbe.
        // Only render this hidden synthetic view into a one-pixel buffer.
        pixel.translateBy(x: -point.x, y: -point.y)
        root.layer.render(in: pixel)
        let corner = CGRect(origin: viewport.visibleRect.origin, size: CGSize(width: 44, height: 44))
        return (corner, [rgb[0], rgb[1], rgb[2]], coord.x, coord.y)
    }

    private static func checkCorner(in root: UIView, panel: CGRect) throws {
        guard let sample = sampleCorner(in: root) else { throw Failure(detail: "Corner missed the desktop") }
        let rgb = sample.rgb
        guard rgb[2] > 155, rgb[0] < 95, rgb[1] < 95, !sample.area.intersects(panel) else {
            throw Failure(detail: "Obscured desktop corner \(root.bounds.size), panel \(panel), RGB \(rgb)")
        }
    }

    private static func keyButtons(in root: UIView, prefix: String = "computer.key.") -> [UInt16: UIButton] {
        var result: [UInt16: UIButton] = [:]
        func visit(_ view: UIView) {
            if let button = view as? UIButton, let name = button.accessibilityIdentifier, name.hasPrefix(prefix),
               let code = UInt16(name.dropFirst(prefix.count)) {
                result[code] = button
            }
            view.subviews.forEach(visit)
        }
        visit(root)
        return result
    }

    private static func checkKeyboardSettings() throws {
        let suite = "HandyKeyboardSettings." + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: suite) else { throw Failure(detail: "No keyboard settings domain") }
        defer { prefs.removePersistentDomain(forName: suite) }
        for (w, h, mac) in [(320, 568, true), (390, 844, false), (540, 710, true), (860, 390, false)] {
            let size = CGSize(width: w, height: h)
            let bounds = CGRect(origin: .zero, size: size)
            let window = UIWindow(frame: bounds)
            if w > 320 {
                prefs.set(KeyboardFinish.blush.rawValue, forKey: KeyboardOptions.macFinishKey)
                prefs.set(KeyboardFinish.fogBlue.rawValue, forKey: KeyboardOptions.pcFinishKey)
                prefs.set(true, forKey: KeyboardOptions.travelKey)
            }
            let view = KeyboardSettings(mac: mac).defaultAppStorage(prefs)
                .environment(\.locale, Locale(identifier: "zh-Hans"))
                .environment(\.colorScheme, w == 320 || w == 860 ? .dark : .light)
                .frame(width: size.width, height: size.height)
            let host = UIHostingController(rootView: view)
            window.rootViewController = host
            guard let root = host.view else { throw Failure(detail: "Keyboard preferences not mounted") }
            if root.superview == nil { window.addSubview(root) }
            root.frame = bounds
            host.beginAppearanceTransition(true, animated: false)
            host.endAppearanceTransition()
            defer {
                host.beginAppearanceTransition(false, animated: false)
                host.endAppearanceTransition()
                root.removeFromSuperview()
                window.rootViewController = nil
            }
            let positions = controlFrames("virtual.", in: root)
            guard let picker = positions["virtual.platform"], let demo = positions["virtual.demo"],
                  let layout = positions["virtual.layout"], let travel = positions["virtual.travel"],
                  picker.maxY <= demo.minY, demo.maxY <= layout.minY, demo.height >= 44,
                  travel.height >= 44, positions.values.allSatisfy({ $0.minX >= -0.5 && $0.maxX < size.width + 0.5 })
            else { throw Failure(detail: "Virtual keyboard settings clipped or missing at \(w) \(positions)") }
            try saveSample("keyboard-settings-\(mac ? "mac" : "pc")", size: size, root: root, container: window)
            let samples = keyButtons(in: root, prefix: "keyboard.sample.")
            guard samples.count == 5, let shift = samples[56], let letter = samples[0],
                  samples.values.allSatisfy({ demo.contains($0.convert($0.bounds, to: root)) &&
                                               $0.bounds.width >= 44 && $0.bounds.height >= 44 }),
                  keyButtons(in: root).isEmpty else { throw Failure(detail: "Preview key bounds or isolation") }
            shift.sendActions(for: .primaryActionTriggered)
            RunLoop.current.run(until: Date().addingTimeInterval(0.03))
            guard shift.isSelected else { throw Failure(detail: "Preview did not select Shift") }
            letter.sendActions(for: .primaryActionTriggered)
            RunLoop.current.run(until: Date().addingTimeInterval(0.03))
            guard !shift.isSelected else { throw Failure(detail: "Preview did not clear Shift") }
        }
        print("Virtual keyboard settings preview, layout and press switch passed at four sizes")
    }

    private static func checkRetiredKeyboardActions(_ image: CGImage, _ prefs: UserDefaults) throws {
        for platform in ["windows", "macos"] {
            let remote = Remote(preferences: prefs), sink = LayoutInput()
            sink.edits = []
            remote.attachFixture(sink)
            let input = ["input", "input-v1"]
            let allowed = try PCFeatures(platform: platform, capabilities: input + ["clipboard-v1"], splitMode: .desktop)
            let denied = try PCFeatures(platform: platform, capabilities: input, splitMode: .desktop)
            var reads = 0, writes: [String] = []
            let sample = "  abc\n\n\n  合成文字 \t🙂  "
            remote.testClipboardRead = { reads += 1; return sample }
            remote.testClipboardWrite = { writes.append($0.text) }
            remote.fixtureEvent(.features(allowed))
            remote.fixtureEvent(.frame(PCFrame(sequence: 1, image: image, x: 32, y: 40, visible: true)))
            guard remote.beginDirectTyping(generation: remote.inputGeneration),
                  remote.setKeyboardDock(.computer, generation: remote.inputGeneration)
            else { throw Failure(detail: "Missing host keyboard") }

            var keys = ComputerKeys()
            func header() -> ComputerKeyHeader {
                ComputerKeyHeader(remote: remote, generation: remote.inputGeneration,
                                  keys: Binding(get: { keys }, set: { keys = $0 }))
            }
            func expired(_ old: ComputerKeyHeader, _ label: String) throws {
                guard !old.paste(), !old.paste(read: { reads += 1; return nil }), reads == 0,
                      !old.showClipboard(), remote.actionToken == nil, sink.edits == [] else {
                    throw Failure(detail: "Stale keyboard action after " + label + " on " + platform)
                }
            }
            let old = header()
            _ = keys.tap(59)
            try expired(old, "modifier selection")
            let modifier = header()
            _ = keys.tap(60)
            modifier.cancel()
            guard modifier.takeModifiers() == nil, keys.modifiers == [59, 60] else {
                throw Failure(detail: "Stale modifier action affected a newer chord")
            }
            header().cancel()
            try expired(old, "modifier cancellation")
            _ = keys.tap(61)
            guard header().takeModifiers() == [61], keys.modifiers.isEmpty else {
                throw Failure(detail: "Current modifier action lost")
            }
            let grant = header()
            remote.fixtureEvent(.features(denied))
            try expired(grant, "revocation")
            remote.fixtureEvent(.features(allowed))
            try expired(grant, "restoring a clipboard grant")
            let dock = header()
            guard remote.setKeyboardDock(.bar, generation: remote.inputGeneration),
                  remote.setKeyboardDock(.computer, generation: remote.inputGeneration)
            else { throw Failure(detail: "Cannot park and reopen the host keyboard") }
            try expired(dock, "reopening the keyboard")
            let fresh = header()
            remote.fixtureEvent(.features(allowed))
            let expected = PCKeys.chord([platform == "macos" ? 91 : 17, 86])
            let sent = HandyLayout.exerciseIOS15 ? fresh.paste() : fresh.paste(read: { sample })
            guard sent, reads == (HandyLayout.exerciseIOS15 ? 1 : 0), sink.edits == [] else {
                throw Failure(detail: "Current paste raced the write or reread the system clipboard")
            }
            let deadline = Date().addingTimeInterval(1)
            while sink.edits == [] && Date() < deadline {
                RunLoop.current.run(until: Date().addingTimeInterval(0.005))
            }
            guard writes.count == 1, writes[0].utf8.elementsEqual(sample.utf8), sink.edits == expected,
                  fresh.showClipboard(), remote.actionToken != nil else {
                throw Failure(detail: "Current header lost whitespace, duplicate command or clipboard panel")
            }
            remote.releaseInputs()
        }
        print("Keyboard headers: stale actions rejected, one exact paste and current panel on both hosts")
    }

    private static func checkKeyboardOverlay() throws {
        for (platform, width) in [("windows", 390), ("macos", 540)] {
            let suite = "HandyKeyboardOverlay." + UUID().uuidString
            guard let prefs = UserDefaults(suiteName: suite),
                  let image = UIGraphicsImageRenderer(size: CGSize(width: 160, height: 90)).image(actions: { _ in }).cgImage
            else { throw Failure(detail: "No keyboard overlay fixture") }
            defer { prefs.removePersistentDomain(forName: suite); PictureStore.binding = nil }
            let pin = String(repeating: "31", count: 32)
            PictureStore.binding = pin
            let peer = Remote(store: PictureStore.self, preferences: prefs)
            let sink = LayoutInput()
            sink.edits = []
            let workspace = ControllerWorkspace(initial: peer)
            workspace.sceneChanged(.active)
            peer.attachPairedFixture(sink, host: "192.0.2.8", pin: pin)
            let features = ["input", "input-v1", "display-pause-v1", PCKeys.fullCapability]
            peer.fixtureEvent(.features(try PCFeatures(platform: platform, capabilities: features, splitMode: .desktop)))
            peer.fixtureEvent(.frame(PCFrame(sequence: 1, image: image, x: 20, y: 20, visible: true)))
            workspace.synchronize(workspace.current.id)
            // UIKit can retire its keyboard either before or after the
            // SwiftUI scene becomes inactive. Both orders must park the bar.
            for fieldFirst in [true, false] {
                guard peer.beginDirectTyping(generation: peer.inputGeneration) else {
                    throw Failure(detail: "Cannot open IME before an overlay")
                }
                let route = peer.inputGeneration
                if fieldFirst { peer.directKeyboardLostFocus(generation: route) }
                workspace.sceneChanged(.inactive)
                if !fieldFirst { peer.directKeyboardLostFocus(generation: route) }
                workspace.sceneChanged(.active)
                peer.directKeyboardLostFocus(generation: route)
                guard !peer.typingDirectly, peer.keyboardDock == .bar, peer.inputGeneration != route,
                      sink.backgroundTransitions.isEmpty, sink.edits == [] else {
                    throw Failure(detail: "IME focus order changed the parked bar or leaked input")
                }
            }
            guard peer.beginDirectTyping(generation: peer.inputGeneration),
                  peer.setKeyboardDock(.computer, generation: peer.inputGeneration) else {
                throw Failure(detail: "Could not activate keyboard under overlay")
            }
            let bounds = CGRect(x: 0, y: 0, width: width, height: 844)
            let host = UIHostingController(rootView: Desktop(remote: peer)
                .environment(\.handySessions, workspace).defaultAppStorage(prefs).ignoresSafeArea())
            let window = UIWindow(frame: bounds)
            window.rootViewController = host
            guard let root = host.view else { throw Failure(detail: "No keyboard desktop") }
            if root.superview == nil { window.addSubview(root) }
            root.frame = bounds
            host.beginAppearanceTransition(true, animated: false)
            host.endAppearanceTransition()
            defer { root.removeFromSuperview(); window.rootViewController = nil }
            func flush() {
                root.layoutIfNeeded()
                RunLoop.current.run(until: Date().addingTimeInterval(0.065))
                root.layoutIfNeeded()
            }
            flush()
            let keys = keyButtons(in: root)
            guard let shift = keys[56], let letter = keys[0], let scroll = letter.superview as? UIScrollView else {
                throw Failure(detail: "Keyboard not mounted")
            }
            let before = peer.inputGeneration
            shift.sendActions(for: .primaryActionTriggered)
            flush()
            guard shift.isSelected, sink.edits == [] else { throw Failure(detail: "Cannot preselect Shift") }
            scroll.setContentOffset(CGPoint(x: 84, y: 0), animated: false)
            let visible = letter.convert(letter.bounds, to: root)
            let count = sink.releases
            letter.isHighlighted = true
            workspace.sceneChanged(.inactive)
            flush()
            guard keyButtons(in: root)[0] === letter, !shift.isSelected, !letter.isHighlighted,
                  letter.convert(letter.bounds, to: root) == visible, !scroll.isUserInteractionEnabled else {
                throw Failure(detail: "Keyboard moved, was recreated, or kept a held key during inactive")
            }
            letter.sendActions(for: .primaryActionTriggered)
            shift.sendActions(for: .primaryActionTriggered)
            workspace.sceneChanged(.active)
            flush()
            guard keyButtons(in: root)[0] === letter, scroll.isUserInteractionEnabled, !shift.isSelected,
                  letter.convert(letter.bounds, to: root) == visible, sink.edits == [],
                  sink.releases == count + 1, sink.backgroundTransitions == [], peer.inputGeneration != before else {
                throw Failure(detail: "Keyboard did not resume the original position with a clean input route")
            }
            let tap = SavedShortcut(target: platform == "macos" ? .mac : .windows, keys: [0])
            guard !peer.sendKeyboardKey(tap, generation: before) else { throw Failure(detail: "Expired key route") }
            letter.sendActions(for: .primaryActionTriggered)
            guard let expected = tap.events(mac: platform == "macos"), sink.edits == expected else {
                throw Failure(detail: "First fresh key was lost or retained Shift")
            }
            workspace.sceneChanged(.inactive)
            workspace.sceneChanged(.background)
            flush()
            letter.sendActions(for: .primaryActionTriggered)
            guard keyButtons(in: root).isEmpty, peer.keyboardDock == .hidden,
                  sink.edits == expected, sink.backgroundTransitions == [true] else {
                throw Failure(detail: "Parked keyboard leaked controls or input")
            }
        }
        print("Keyboard survived a brief overlay at the same offset, retired old input, and unmounted in background")
    }

    private static func checkKeyboardHeaders() throws {
        let suite = "HandyKeyboardHeaders." + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: suite) else { throw Failure(detail: "Missing header preferences") }
        defer { prefs.removePersistentDomain(forName: suite) }
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let image = UIGraphicsImageRenderer(size: CGSize(width: 1920, height: 1080), format: format)
            .image { sampleSlate($0) }
        guard let source = image.cgImage else { throw Failure(detail: "Missing keyboard desktop") }
        try checkRetiredKeyboardActions(source, prefs)
        let version = HandyLayout.exerciseIOS15 ? "15" : "16"
        func show(_ w: Int, _ h: Int, allowed: Bool = true, touch: Bool = true,
                  mac: Bool = false, dark: Bool = true) throws {
            let bounds = CGRect(x: 0, y: 0, width: w, height: h)
            prefs.set(touch, forKey: MobileInputPreferences.keyboardTouch)
            let remote = Remote(preferences: prefs), sink = LayoutInput()
            sink.edits = []
            remote.attachFixture(sink)
            var features = ["input", "input-v1", PCKeys.fullCapability, PCKeys.regionalCapability]
            if allowed { features.append("clipboard-v1") }
            remote.fixtureEvent(.features(try PCFeatures(platform: mac ? "macos" : "windows",
                                                          capabilities: features, splitMode: .desktop)))
            remote.fixtureEvent(.frame(PCFrame(sequence: 1, image: source, x: 34, y: 88, visible: true)))
            guard remote.canExchangeClipboard == allowed,
                  remote.beginDirectTyping(generation: remote.inputGeneration),
                  remote.setKeyboardDock(.computer, generation: remote.inputGeneration) else {
                throw Failure(detail: "Missing keyboard dock or incorrect clipboard grant")
            }
            let workspace = ControllerWorkspace(initial: remote)
            remote.busy = true
            workspace.synchronize(workspace.current.id)
            let host = UIHostingController(rootView: Desktop(remote: remote)
                .environment(\.handySessions, workspace)
                .defaultAppStorage(prefs)
                .environment(\.locale, Locale(identifier: "zh-Hans"))
                .environment(\.colorScheme, dark ? .dark : .light)
                .ignoresSafeArea())
            let window = UIWindow(frame: bounds)
            window.overrideUserInterfaceStyle = dark ? .dark : .light
            window.rootViewController = host
            guard let root = host.view else { throw Failure(detail: "Missing keyboard header view") }
            if root.superview == nil { window.addSubview(root) }
            root.frame = bounds
            host.beginAppearanceTransition(true, animated: false)
            host.endAppearanceTransition()
            defer { root.removeFromSuperview(); window.rootViewController = nil }
            let seen = controlFrames("", in: root)
            var ids = ["computer.page", "computer.appearance"]
            if allowed { ids += ["computer.paste", "computer.clipboard"] }
            let frames = ids.compactMap { seen[$0] }
            let label = "dock" + version + (mac ? "-mac" : "") + (allowed ? "" : "-restricted") + (touch ? "" : "-locked")
            guard remote.desktopPointerEnabled == touch, sink.edits == [],
                  let keys = seen["computerKeys"], let bar = seen["restingBar"],
                  abs(bar.maxY - keys.minY) < 1, abs(keys.maxY - bounds.maxY) < 1,
                  (seen["computer.paste"] != nil) == allowed,
                  (seen["computer.clipboard"] != nil) == allowed,
                  frames.count == ids.count,
                  frames.allSatisfy({ $0.width >= 43.5 && $0.height >= 43.5 && abs($0.minY - keys.minY) < 1 &&
                      $0.minX >= 0 && $0.maxX <= bounds.width + 0.5 }),
                  zip(frames, frames.dropFirst()).allSatisfy({ $0.maxX <= $1.minX + 0.5 }) else {
                throw Failure(detail: "Keyboard header \(label) \(w)x\(h) controls \(frames) bar \(String(describing: seen["restingBar"])) board \(String(describing: seen["computerKeys"]))")
            }
            // Never activate a paste control or query the local pasteboard.
            print("Header \(label) \(w)x\(h) \(frames)")
            try saveSample(label, size: bounds.size, root: root, container: window,
                           systemPasteSlot: HandyLayout.exerciseIOS15 ? nil : seen["computer.paste"])
        }
        try show(1180, 820)
        try show(1180, 820, touch: false)
        try show(820, 1180)
        try show(320, 568)
        try show(390, 844, dark: false)
        try show(667, 320)
        try show(320, 568, allowed: false)
        try show(320, 568, mac: true)
        try show(1180, 820, mac: true)
    }

    private static func checkComputerSurfaces() throws {
        try checkKeyboardSettings()
        let suite = "HandyComputerKeys." + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: suite) else { throw Failure(detail: "No keyboard domain") }
        defer { prefs.removePersistentDomain(forName: suite) }
        let remote = Remote(preferences: prefs), sink = LayoutInput()
        sink.edits = []
        remote.attachFixture(sink)
        let image = UIGraphicsImageRenderer(size: CGSize(width: 160, height: 90)).image { _ in }
        guard let cg = image.cgImage else { throw Failure(detail: "Missing keyboard canvas") }
        for mac in [true, false] {
            let os = mac ? "macos" : "windows"
            let caps = ["input", "input-v1", "clipboard-v1", PCKeys.fullCapability, PCKeys.regionalCapability]
            remote.fixtureEvent(.features(try PCFeatures(platform: os, capabilities: caps, splitMode: .desktop)))
            remote.fixtureEvent(.frame(PCFrame(sequence: mac ? 1 : 2, image: cg, x: 16, y: 16, visible: true)))
            guard remote.canExchangeClipboard, remote.features?.legacyMacKeyboard == false else {
                throw Failure(detail: "Missing full keyboard or paste grant")
            }
            typealias Sample = (Int, Bool, Bool, WindowsKeyboardSize, MacKeyboardRegion, KeyboardFinish)
            var samples: [Sample] = [(1080, false, false, .tkl86, .mainland, mac ? .graphite : .classic),
                                     (810, false, true, .tkl86, .mainland, mac ? .starlight : .cream),
                                     (320, false, false, .tkl86, .mainland, mac ? .indigo : .fogBlue),
                                     (390, false, false, .tkl86, .mainland, mac ? .indigo : .fogBlue),
                                     (390, true, true, .tkl86, .mainland, mac ? .sky : .classic)]
            if mac {
                samples += [(1080, false, true, .tkl86, .uk, .blush),
                            (1080, false, false, .tkl86, .japan, .citrus),
                            (1080, true, false, .tkl86, .japan, .citrus),
                            (1080, false, false, .tkl86, .hongKong, .indigo),
                            (1080, false, false, .tkl86, .us, .midnight)]
            } else {
                samples += [(1080, false, false, .full104, .mainland, .carbon),
                            (390, false, true, .full104, .mainland, .pine),
                            (810, false, false, .compact72, .mainland, .fogBlue),
                            (390, true, false, .compact72, .mainland, .lavender)]
            }
            for (width, extended, dark, windows, region, finish) in samples {
                prefs.set(windows.rawValue, forKey: KeyboardOptions.windowsKey)
                prefs.set(region.rawValue, forKey: KeyboardOptions.regionKey)
                prefs.set(finish.rawValue, forKey: mac ? KeyboardOptions.macFinishKey : KeyboardOptions.pcFinishKey)
                prefs.set(finish != .graphite && finish != .classic, forKey: KeyboardOptions.travelKey)
                let compact = !mac && windows == .compact72
                let bounds = CGRect(x: 0, y: 0, width: CGFloat(width), height: compact ? 272 : 316)
                let window = UIWindow(frame: bounds)
                guard remote.beginDirectTyping(generation: remote.inputGeneration),
                      remote.setKeyboardDock(.computer, generation: remote.inputGeneration) else {
                    throw Failure(detail: "Cannot activate fixture keyboard")
                }
                let board = DesktopComputerKeyboard(remote: remote, generation: remote.inputGeneration, extended: extended)
                    .defaultAppStorage(prefs)
                    .environment(\.colorScheme, dark ? .dark : .light)
                    .environment(\.locale, Locale(identifier: "zh-Hans"))
                    .ignoresSafeArea()
                let host = UIHostingController(rootView: board)
                window.rootViewController = host
                guard let root = host.view else { throw Failure(detail: "Keyboard surface") }
                if root.superview == nil { window.addSubview(root) }
                root.frame = bounds
                host.beginAppearanceTransition(true, animated: false)
                host.endAppearanceTransition()
                root.layoutIfNeeded()
                RunLoop.current.run(until: Date().addingTimeInterval(0.08))
                root.layoutIfNeeded()
                let buttons = keyButtons(in: root)
                let frames = buttons.mapValues { $0.convert($0.bounds, to: root) }
                let layout = ComputerKeyboardLayout(mac: mac, extended: extended, available: bounds.width,
                                                    windows: windows, region: region)
                let pages = controlFrames("computer.", in: root)
                guard let styles = pages["computer.appearance"], styles.width >= 44, styles.height >= 44,
                      bounds.contains(styles), pages.values.allSatisfy({ bounds.insetBy(dx: -0.5, dy: 0).contains($0) }),
                      pages["computer.page"]?.intersects(styles) != true,
                      pages["computer.clipboard"]?.intersects(styles) != true,
                      pages["computer.paste"]?.intersects(styles) != true else {
                    throw Failure(detail: "Keyboard appearance clipped or overlapped at width \(width)")
                }
                guard (pages["computer.page"] != nil) == (mac || windows != .full104) else {
                    throw Failure(detail: "Missing extension or redundant 104-key switch")
                }
                guard window.isHidden, frames.count == layout.keys.count else {
                    throw Failure(detail: "Keyboard count \(os) \(width) expected \(layout.keys.count), saw \(frames.count)")
                }
                for slot in layout.keys {
                    let box = slot.frame.offsetBy(dx: 0, dy: 44)
                    guard let button = buttons[slot.id], button.isEnabled,
                          let scroll = button.superview as? UIScrollView else {
                        throw Failure(detail: "No enabled keyboard control for \(os) \(slot.id)")
                    }
                    guard button.isAccessibilityElement, button.accessibilityLabel?.isEmpty == false,
                          button.accessibilityTraits.contains(.button) else {
                        throw Failure(detail: "Keyboard accessibility \(os) \(slot.id) element \(button.isAccessibilityElement) label \(button.accessibilityLabel?.isEmpty == false) button \(button.accessibilityTraits.contains(.button))")
                    }
                    guard scroll.canCancelContentTouches, scroll.touchesShouldCancel(in: button),
                          abs(scroll.contentSize.width - layout.width) < 0.5 else {
                        throw Failure(detail: "Keyboard scroll \(os) \(slot.id) width \(scroll.contentSize.width), expected \(layout.width)")
                    }
                    if bounds.contains(box) {
                        let point = CGPoint(x: box.midX, y: box.midY)
                        guard root.hitTest(point, with: nil) === button else {
                            throw Failure(detail: "Key \(slot.id) has an obstructed hit target")
                        }
                    }
                    guard let frame = frames[slot.id], frame.width >= 43.5, frame.height >= 43.5,
                          abs(frame.midX - box.midX) < 1, abs(frame.midY - box.midY) < 1,
                          abs(frame.width - box.width) < 1, abs(frame.height - box.height) < 1 else {
                        throw Failure(detail: "Keyboard bounds \(os) \(width), key \(slot.id), expected \(box), got \(String(describing: frames[slot.id]))")
                    }
                }
                let alternate = mac ? region != .mainland : windows != .tkl86
                let suffix = alternate ? "-" + (mac ? region.rawValue : String(windows.rawValue)) : ""
                try saveSample("keys-\(os)-\(extended ? "pad" : "main")\(suffix)",
                               size: bounds.size, root: root, container: window)
                guard sink.edits == [] else { throw Failure(detail: "Displaying a keyboard sent an event") }
                if !extended {
                    try checkKeyActions(buttons, mac: mac, root: root, sink: sink)
                    if width == 390 { try checkKeyRotation(in: window, root: root, buttons: buttons) }
                }
                remote.releaseInputs()
                buttons[0]?.sendActions(for: .primaryActionTriggered)
                guard sink.edits == [] else { throw Failure(detail: "Stale key sent input after dismissal") }
            }
        }
        print("Mac and PC keyboards, native targets, rotation, scrolling, accessibility, modifiers and stale actions passed in 19 hidden views")
    }

    private static func checkKeyRotation(in window: UIWindow, root: UIView, buttons: [UInt16: UIButton]) throws {
        guard let letter = buttons[0], let scroller = letter.superview as? UIScrollView,
              let farKey = buttons.values.max(by: { $0.frame.maxX < $1.frame.maxX }) else {
            throw Failure(detail: "No scrollable keyboard")
        }
        let original = root.bounds
        func resize(_ rect: CGRect) {
            window.frame = rect
            root.frame = rect
            root.layoutIfNeeded()
            RunLoop.current.run(until: Date().addingTimeInterval(0.055))
            root.layoutIfNeeded()
        }
        func hittable(_ button: UIButton) -> Bool {
            let box = button.convert(button.bounds, to: root)
            return root.bounds.contains(box) && root.hitTest(CGPoint(x: box.midX, y: box.midY), with: nil) === button
        }
        guard !hittable(farKey), hittable(letter) else { throw Failure(detail: "Unexpected compact keyboard") }
        scroller.setContentOffset(CGPoint(x: scroller.contentSize.width - scroller.bounds.width, y: 0), animated: false)
        guard hittable(farKey), !hittable(letter) else { throw Failure(detail: "Cannot scroll to last key") }
        // The A row ends at 220 pt. Leave it visible while the bottom row
        // still requires vertical scrolling on a short landscape display.
        resize(CGRect(x: 0, y: 0, width: 1080, height: 230))
        guard keyButtons(in: root)[0] === letter, hittable(letter), abs(scroller.contentOffset.x) < 0.5,
              scroller.contentSize.height > scroller.bounds.height else {
            throw Failure(detail: "Keyboard widening at \(root.bounds) scroller \(scroller.bounds) content \(scroller.contentSize) same key \(keyButtons(in: root)[0] === letter) hittable \(hittable(letter))")
        }
        scroller.setContentOffset(CGPoint(x: 0, y: scroller.contentSize.height - scroller.bounds.height), animated: false)
        guard let space = buttons[49], hittable(space) else { throw Failure(detail: "Cannot scroll to bottom row") }
        resize(original)
        guard hittable(letter), abs(scroller.contentOffset.y) < 0.5 else {
            throw Failure(detail: "Keyboard offset survived restoration of full height")
        }
    }

    private static func checkKeyActions(_ buttons: [UInt16: UIButton], mac: Bool,
                                        root: UIView, sink: LayoutInput) throws {
        func flush() {
            RunLoop.current.run(until: Date().addingTimeInterval(0.025))
            root.layoutIfNeeded()
        }
        let modifiers: [UInt16] = [56, 59, 58, 55]
        guard let key = buttons[0], let fifth = buttons[60] else { throw Failure(detail: "Missing keyboard action") }
        let frame = key.frame
        guard let face = key.subviews.first(where: { $0.subviews.contains { $0 is UILabel } }) else {
            throw Failure(detail: "Missing letter key face")
        }
        let original = face.subviews.count
        key.isHighlighted = true
        guard face.subviews.count == original + 1, let press = face.subviews.last,
              press.frame == face.bounds, press.alpha == 1, !press.isUserInteractionEnabled else {
            throw Failure(detail: "A press should create one highlight on first use")
        }
        key.isHighlighted = false
        key.isHighlighted = true
        guard face.subviews.count == original + 1, face.subviews.last === press, press.alpha == 1 else {
            throw Failure(detail: "A second press rebuilt the key highlight")
        }
        key.isHighlighted = false
        guard press.alpha == 0, key.frame == frame else { throw Failure(detail: "Stuck key highlight") }
        for code in modifiers { buttons[code]?.sendActions(for: .primaryActionTriggered) }
        flush()
        guard key.frame == frame, key.isEnabled, !fifth.isEnabled, sink.edits == [],
              fifth.accessibilityTraits.contains(.notEnabled),
              modifiers.allSatisfy({ buttons[$0]?.isSelected == true && buttons[$0]?.isEnabled == true &&
                                    buttons[$0]?.accessibilityTraits.contains(.selected) == true }) else {
            throw Failure(detail: "Modifier selection or fixed key geometry failed")
        }
        fifth.sendActions(for: .primaryActionTriggered)
        key.sendActions(for: .primaryActionTriggered)
        flush()
        let wanted = SavedShortcut(target: mac ? .mac : .windows, keys: modifiers + [0])
        guard let events = wanted.events(mac: mac), !events.isEmpty, sink.edits == events, fifth.isEnabled,
              !fifth.accessibilityTraits.contains(.notEnabled),
              modifiers.allSatisfy({ buttons[$0]?.isSelected == false &&
                                    buttons[$0]?.accessibilityTraits.contains(.selected) == false }) else {
            throw Failure(detail: "Native press lost or repeated a modifier, key or release")
        }
        sink.edits = []
    }

    private static func checkKeyAppearance() throws {
        let mainland = KeyboardLegends(region: .mainland)
        let hk = KeyboardLegends(region: .hongKong, hongKong: .cangjie)
        let american = KeyboardLegends(region: .us)
        let british = KeyboardLegends(region: .uk)
        let japanese = KeyboardLegends(region: .japan)
        guard mainland.key(56).main == "⇧", mainland.key(57).main == "中/英",
              hk.key(0).guide == "日", american.key(56).main == "shift",
              british.key(10).main == "§", british.key(20).upper == "£",
              japanese.key(102).main == "英数", japanese.key(104).main == "かな",
              japanese.key(0).guide == "ち", japanese.key(93).main == "¥",
              mainland.key(36).symbol == "return", japanese.key(36).symbol == "return",
              UIImage(systemName: "return") != nil, american.key(36).main == "return",
              KeyboardLegends(region: .mainland, labels: [36: "确认"]).key(36).symbol == nil,
              KeyboardLegends.windows(36).main == "Enter",
              KeyboardLegends(region: .us, shift: .symbol).key(60).main == "⇧",
              KeyboardLegends(region: .mainland, shift: .word).key(56).main == "shift" else {
            throw Failure(detail: "Regional labels or Shift override were lost")
        }
        let custom = KeycapLabels.setting(56, "  上档  ", region: .mainland, in: Data())
        guard let data = custom, KeycapLabels.region(.mainland, in: data)[56] == "上档",
              KeycapLabels.region(.us, in: data).isEmpty,
              KeyboardLegends(region: .mainland, labels: KeycapLabels.region(.mainland, in: data)).key(56).main == "上档",
              KeycapLabels.setting(56, "one\ntwo", region: .us, in: data) == nil,
              KeycapLabels.setting(777, "bad", region: .us, in: data) == nil,
              KeycapLabels.setting(56, "valid", region: .us, in: Data([0, 1, 2])) == nil,
              let without = KeycapLabels.setting(56, "", region: .mainland, in: data),
              KeycapLabels.region(.mainland, in: without).isEmpty,
              KeyboardFinish.neo.count == 4, KeyboardFinish.air.count == 4, KeyboardFinish.pc.count >= 4,
              KeyboardFinish.pc.allSatisfy({ !$0.mac }), KeyboardFinish.macPresets.allSatisfy(\.mac),
              KeyTravel.depth(mac: false, enabled: false, reduceMotion: false) == 0,
              KeyTravel.depth(mac: true, enabled: true, reduceMotion: true) == 0,
              KeyTravel.depth(mac: false, enabled: true, reduceMotion: false) >
                KeyTravel.depth(mac: true, enabled: true, reduceMotion: false) else {
            throw Failure(detail: "Unsafe labels, missing finishes or inconsistent key travel")
        }
        print("Regional legends, isolated custom labels, material presets, flat default and reduced motion passed")
    }

    private static func checkComputerLayouts() throws {
        try checkKeyAppearance()
        let standard = Set(PhysicalKeyEditor.groups.flatMap { $0.1 })
        guard standard.count == 104 else { throw Failure(detail: "Physical key inventory changed") }
        let differing: Set<UInt16> = [54, 55, 58, 61, 71, 105, 107, 113, 114]
        let difference = standard.filter {
            PhysicalKeyEditor.name($0, windows: true) != PhysicalKeyEditor.name($0, windows: false)
        }
        guard difference == differing else { throw Failure(detail: "Inconsistent destination key labels") }
        for windows in [false, true] {
            let names = standard.map { PhysicalKeyEditor.name($0, windows: windows) }
            guard Set(names).count == 104, names.allSatisfy({ !$0.hasPrefix("键 ") }),
                  PhysicalKeyEditor.name(.max, windows: windows) == "键 65535",
                  PhysicalKeyEditor.name(55, windows: windows) == (windows ? "左 Win" : "左 ⌘ Command"),
                  PhysicalKeyEditor.name(54, windows: windows) == (windows ? "右 Win" : "右 ⌘ Command")
            else { throw Failure(detail: "Physical key labels lost a position or side") }
        }
        let variants = WindowsKeyboardSize.allCases.map { (false, $0, MacKeyboardRegion.mainland) } +
            MacKeyboardRegion.allCases.map { (true, WindowsKeyboardSize.tkl86, $0) }
        for (mac, windows, region) in variants {
            let extras: Set<UInt16> = !mac ? [] : region == .uk ? [10] : region == .japan ? [93, 94, 102, 104] : []
            let expected = standard.union(extras)
            for width: CGFloat in [320, 390, 667, 768, 810, 834, 995, 996, 1024, 1180, 1366] {
                func layout(_ extended: Bool) -> ComputerKeyboardLayout {
                    ComputerKeyboardLayout(mac: mac, extended: extended, available: width, windows: windows, region: region)
                }
                let main = layout(false), extra = layout(true)
                let label = "\(mac ? region.rawValue : String(windows.rawValue)), width \(width)"
                for board in [main, extra] {
                    for (i, key) in board.keys.enumerated() {
                        let frame = key.frame
                        guard expected.contains(key.id), frame.width >= 44, frame.height >= 44,
                              frame.minX >= 0, frame.maxX <= board.width + 0.01,
                              frame.minY >= 0, frame.maxY <= board.contentHeight,
                              !board.keys.prefix(i).contains(where: {
                                  $0.frame.intersects(frame.insetBy(dx: 0.01, dy: 0.01))
                              }) else { throw Failure(detail: "Overlapping or clipped key \(key.id) at \(label)") }
                    }
                }
                let codes = (main.keys + extra.keys).map(\.id)
                let fitting: CGFloat = mac ? 688 : windows == .full104 ? 996 : windows == .tkl86 ? 810 : 754
                guard Set(codes) == expected, codes.count == expected.count,
                      abs(extra.width - width) < 0.01, width < fitting || abs(main.width - width) < 0.01,
                      mac || main.keys.count == windows.rawValue,
                      mac || (extra.keys.isEmpty == (windows == .full104)) else {
                    throw Failure(detail: "Missing or duplicate positions at \(label), got \(codes.count)")
                }
                if !mac && windows == .tkl86 && Set(extra.keys.map(\.id)) != Set(PCKeys.keypad + [110]) {
                    throw Failure(detail: "86-key layout repeated a key on its extension")
                }
                let caps = Dictionary(uniqueKeysWithValues: main.keys.map { ($0.id, $0.frame) })
                func box(_ id: UInt16) -> CGRect { caps[id] ?? .zero }
                let jis = mac && region == .japan
                let left = box(jis ? 102 : mac ? 55 : 58), right = box(jis ? 104 : mac ? 54 : 61)
                let space = box(49)
                guard abs(left.maxX - space.minX) < 0.01, abs(right.minX - space.maxX) < 0.01,
                      left.midY == space.midY, right.midY == space.midY,
                      space.width >= 4.75 * box(0).width, box(51).width >= 1.9 * box(0).width,
                      box(12).minX < box(0).minX, box(0).minX < box(6).minX,
                      abs(box(126).midX - box(125).midX) < 0.01, box(126).maxY == box(125).minY,
                      box(123).midX < box(125).midX, box(124).midX > box(125).midX,
                      mac ? box(59).minX < box(58).minX && box(58).minX < box(55).minX
                          : box(59).minX < box(55).minX && box(55).minX < box(58).minX &&
                              box(123).minX + 0.01 >= box(62).maxX
                else { throw Failure(detail: "Wrong main keyboard arrangement at \(label)") }
                if mac && (jis || region == .uk) {
                    guard box(36).height == 88, box(42).midY == box(0).midY,
                          jis ? box(59).midY == box(0).midY && box(94).minX > box(44).minX :
                            box(10).midY == box(18).midY && box(50).midY == box(6).midY else {
                        throw Failure(detail: "Lost JIS or ISO shape at \(label)")
                    }
                }
            }
        }
        print("Windows 72/86/104 and five Mac layouts passed at 11 widths with disjoint extensions and 44 pt targets")
    }

    private static func checkTabletKeyboardViewport() throws {
        try checkShortcutDraft()
        try checkComputerLayouts()
        let suite = "HandyKeyboardViewport." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No viewport domain") }
        defaults.set(true, forKey: MobileInputPreferences.keyboardTouch)
        defer { defaults.removePersistentDomain(forName: suite) }
        let remote = Remote(preferences: defaults), sink = LayoutInput()
        sink.edits = []
        remote.attachFixture(sink)
        remote.fixtureEvent(.features(try PCFeatures(platform: "windows",
            capabilities: ["input", "input-v1", "clipboard-v1"], splitMode: .desktop)))
        let sample = CommandLine.arguments.contains("--home-samples")
        let size = sample ? CGSize(width: 1920, height: 1080) : CGSize(width: 320, height: 180)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let image = UIGraphicsImageRenderer(size: size, format: format).image { context in
            if sample { sampleSlate(context) }
        }
        guard let cg = image.cgImage else { throw Failure(detail: "Missing desktop bitmap") }
        remote.fixtureEvent(.frame(PCFrame(sequence: 1, image: cg, x: 34, y: 88, visible: true)))
        let prior = DesktopZoom(scale: 2)
        remote.zoomFromTouch(prior, generation: remote.inputGeneration)
        guard remote.beginDirectTyping(generation: remote.inputGeneration) else { throw Failure(detail: "No input") }
        let key = remote.inputGeneration
        let workspace = ControllerWorkspace(initial: remote)
        remote.busy = true
        workspace.synchronize(workspace.current.id)
        let host = UIHostingController(rootView: Desktop(remote: remote)
            .environment(\.handySessions, workspace)
            .defaultAppStorage(defaults)
            .ignoresSafeArea())
        let container = UIWindow(frame: CGRect(x: 0, y: 0, width: 810, height: 700))
        container.rootViewController = host
        guard let root = host.view else { throw Failure(detail: "No root") }
        if root.superview == nil { container.addSubview(root) }
        host.beginAppearanceTransition(true, animated: false)
        host.endAppearanceTransition()
        defer { root.removeFromSuperview(); container.rootViewController = nil }
        var original: DirectTextField?
        for (width, height) in [(810, 700), (1080, 390), (1080, 750), (507, 306), (810, 700)] {
            let bounds = CGRect(x: 0, y: 0, width: width, height: height)
            container.frame = bounds
            root.frame = bounds
            root.setNeedsLayout()
            root.layoutIfNeeded()
            RunLoop.current.run(until: Date().addingTimeInterval(0.06))
            root.layoutIfNeeded()
            var bitmap: CGRect?, panel: CGRect?, touch: TouchCanvas?, field: DirectTextField?
            func collect(_ view: UIView) {
                if view.layer.contents as AnyObject? === cg { bitmap = view.convert(view.bounds, to: root) }
                if view.accessibilityIdentifier == "fixture.directPanel" { panel = view.convert(view.bounds, to: root) }
                if let target = view as? TouchCanvas { touch = target }
                if let target = view as? DirectTextField { field = target }
                view.subviews.forEach(collect)
            }
            collect(root)
            guard let panel, let touch, let bitmap, let field, original == nil || original === field,
                  remote.inputGeneration == key, touch.relativeTouches, touch.media == nil,
                  let expected = DesktopViewport(desktopWidth: cg.width, desktopHeight: cg.height,
                                                 in: CGRect(x: 0, y: 0, width: bounds.width, height: panel.minY)),
                  abs(bitmap.minY - expected.visibleRect.minY) <= 1,
                  abs(bitmap.maxY - expected.visibleRect.maxY) <= 1,
                  abs(bitmap.width - expected.visibleRect.width) <= 1, bitmap.maxY <= panel.minY + 0.5,
                  root.hitTest(CGPoint(x: bitmap.midX, y: bitmap.maxY - 2), with: nil) === touch,
                  !(root.hitTest(CGPoint(x: panel.midX, y: panel.midY), with: nil) is TouchCanvas) else {
                throw Failure(detail: "Keyboard, visible desktop and mouse differ at \(bounds.size)")
            }
            if width == 1080 && height == 390 {
                try saveSample("typing", size: bounds.size, root: root, container: container)
            }
            original = field
        }
        remote.zoomFromTouch(DesktopZoom(scale: 1.8), generation: key)
        guard remote.desktopZoom.scale == 1.8 else { throw Failure(detail: "Pinch while typing") }
        remote.endDirectTyping(generation: key)
        guard remote.desktopZoom.scale == 1.8, sink.edits == [] else { throw Failure(detail: "Manual zoom lost") }
        print("Tablet keyboard, mouse hit testing and bitmap fit passed across 5 resizes")
        let all = Set(PhysicalKeyEditor.groups.flatMap { $0.1 })
        for target in SavedShortcut.Target.allCases {
            for position in all {
                let shortcut = SavedShortcut(target: target, keys: [position])
                guard shortcut.events(mac: target == .mac)?.count == 2,
                      shortcut.events(mac: target != .mac) == nil else { throw Failure(detail: "Key \(position)") }
            }
        }
        var keyboard = ComputerKeys()
        guard keyboard.tap(62) == nil, keyboard.tap(60) == nil, keyboard.tap(8) == [62, 60, 8],
              keyboard.modifiers.isEmpty, keyboard.tap(55) == nil, keyboard.takeModifiers() == [55],
              keyboard.tap(54) == nil, keyboard.tap(54) == nil, keyboard.tap(0) == [0] else {
            throw Failure(detail: "Modifiers leaked or lost left/right identity")
        }
        remote.zoomFromTouch(DesktopZoom(), generation: remote.inputGeneration)
        guard remote.beginDirectTyping(generation: remote.inputGeneration) else { throw Failure(detail: "Restart IME") }
        let ime = remote.inputGeneration
        func dockFrames(_ size: CGSize, _ sample: String) throws -> [String: CGRect] {
            let bounds = CGRect(origin: .zero, size: size)
            container.frame = bounds
            root.frame = bounds
            root.setNeedsLayout()
            root.layoutIfNeeded()
            // Export the settled 140 ms disclosure, not a dimmed frame during the transition.
            let wait = CommandLine.arguments.contains("--home-samples") ? 0.26 : 0.09
            RunLoop.current.run(until: Date().addingTimeInterval(wait))
            root.layoutIfNeeded()
            var frames: [String: CGRect] = [:]
            func visit(_ view: UIView) {
                if let id = view.accessibilityIdentifier, id.hasPrefix("fixture.") {
                    frames[String(id.dropFirst(8))] = view.convert(view.bounds, to: root)
                }
                if view is DirectTextField { frames["native"] = view.convert(view.bounds, to: root) }
                if view is TouchCanvas { frames["touch"] = view.convert(view.bounds, to: root) }
                if view.layer.contents as AnyObject? === cg { frames["bitmap"] = view.convert(view.bounds, to: root) }
                view.subviews.forEach(visit)
            }
            visit(root)
            try saveSample(sample, size: size, root: root, container: container)
            return frames
        }
        var activeMetrics = PCMetrics()
        activeMetrics.transport.record(seconds: 0.035, input: false)
        remote.metrics = activeMetrics
        let tablet = CGSize(width: 1180, height: 820)
        // Both keyboards must remain usable while desktop hit testing is off.
        func assertKeyboardIsolation(_ name: String, field: String) throws {
            let key = remote.inputGeneration
            defaults.set(false, forKey: MobileInputPreferences.keyboardTouch)
            remote.keyboardTouchPreferenceChanged()
            let blocked = try dockFrames(tablet, name)
            guard blocked["touch"] == nil, blocked[field] != nil, blocked["bitmap"] != nil,
                  blocked["directFinish"] != nil, remote.inputGeneration == key else {
                throw Failure(detail: "Blocking desktop touches damaged the keyboard or left a canvas \(name)")
            }
            defaults.set(true, forKey: MobileInputPreferences.keyboardTouch)
            remote.keyboardTouchPreferenceChanged()
        }
        try assertKeyboardIsolation("system-locked", field: "native")
        let typing = try dockFrames(tablet, "system")
        guard typing["native"] != nil, typing["touch"] != nil, typing["foldKeys"] == nil,
              remote.setKeyboardDock(.bar, generation: ime), !remote.typingDirectly else {
            throw Failure(detail: "Hiding system keyboard")
        }
        let resting = try dockFrames(tablet, "toolbar")
        guard let bar = resting["restingBar"], bar.height == 44, bar.maxY == tablet.height,
              resting["native"] == nil, resting["foldKeys"]?.minX == 0,
              resting["touch"]?.maxY == tablet.height, let video = resting["bitmap"], video.maxY <= bar.minY,
              !(root.hitTest(CGPoint(x: bar.midX, y: bar.midY), with: nil) is TouchCanvas),
              remote.setKeyboardDock(.collapsed, generation: remote.inputGeneration) else {
            throw Failure(detail: "Parked toolbar \(resting)")
        }
        let folded = try dockFrames(tablet, "folded")
        remote.releaseTouchesKeepingBar()
        guard remote.keyboardDock == .collapsed, let handle = folded["unfoldKeys"], handle.width == 44,
              folded["restingBar"] == nil, folded["foldKeys"] == nil,
              handle == resting["foldKeys"],
              folded["touch"] == resting["touch"], folded["bitmap"] == resting["bitmap"],
              !(root.hitTest(CGPoint(x: handle.midX, y: handle.midY), with: nil) is TouchCanvas),
              remote.setKeyboardDock(.bar, generation: remote.inputGeneration) else {
            throw Failure(detail: "Folding moved the desktop or changed the handle baseline \(folded)")
        }
        for size in [CGSize(width: 1024, height: 620), CGSize(width: 810, height: 1080),
                     CGSize(width: 736, height: 535),
                     CGSize(width: 390, height: 844), CGSize(width: 667, height: 320)] {
            let opened = try dockFrames(size, "toolbar-open")
            guard remote.setKeyboardDock(.collapsed, generation: remote.inputGeneration) else {
                throw Failure(detail: "Cannot fold keyboard bar")
            }
            let closed = try dockFrames(size, "toolbar-closed")
            guard let arrow = closed["unfoldKeys"], arrow == opened["foldKeys"],
                  arrow.height == 44, arrow.minX == 0, arrow.maxY == size.height,
                  closed["touch"] != nil, closed["bitmap"] != nil,
                  closed["touch"] == opened["touch"], closed["bitmap"] == opened["bitmap"],
                  !(root.hitTest(CGPoint(x: arrow.midX, y: arrow.midY), with: nil) is TouchCanvas),
                  remote.setKeyboardDock(.bar, generation: remote.inputGeneration) else {
                throw Failure(detail: "Toolbar changed bitmap, hit surface or baseline at \(size)")
            }
        }
        guard remote.setKeyboardDock(.computer, generation: remote.inputGeneration) else {
            throw Failure(detail: "Computer keyboard no longer reachable from parked toolbar")
        }
        try assertKeyboardIsolation("computer-locked", field: "computerKeys")
        for size in [tablet, CGSize(width: 820, height: 1180), CGSize(width: 667, height: 320)] {
            let frames = try dockFrames(size, "computer")
            let actions = ["directShortcuts", "virtualKeyboard", "directVoice", "directFinish"]
            guard let bar = frames["restingBar"], let pc = frames["computerKeys"],
                  let picture = frames["bitmap"], let canvas = frames["touch"],
                  abs(pc.minY - bar.maxY) < 1, abs(pc.maxY - size.height) < 1,
                  abs(canvas.maxY - bar.minY) < 1, picture.maxY <= canvas.maxY + 1,
                  frames["native"] == nil, frames["foldKeys"] == nil,
                  !(root.hitTest(CGPoint(x: pc.midX, y: pc.midY), with: nil) is TouchCanvas),
                  actions.enumerated().allSatisfy({ i, id in
                      frames[id] == CGRect(x: size.width - CGFloat(4 - i) * 44, y: bar.minY, width: 44, height: 44)
                  }) else { throw Failure(detail: "Computer keyboard geometry \(frames)") }
        }
        guard sink.edits == [], remote.setKeyboardDock(.bar, generation: remote.inputGeneration),
              remote.beginDirectTyping(generation: remote.inputGeneration),
              !remote.setKeyboardDock(.bar, generation: ime), remote.typingDirectly else {
            throw Failure(detail: "Keyboard transitions sent keys or stale hide dismissed a new IME")
        }
        remote.endDirectTyping(generation: remote.inputGeneration)
        print("Virtual keyboard 104 positions for Windows and Mac, collapse, restore, stale hide and hit tests passed")
    }

    private static func checkDragBadge(_ canvas: TouchCanvas, container: UIWindow, root: UIView, size: CGSize) throws {
        func badges() -> [UIView] { container.subviews.filter { $0.accessibilityIdentifier == "desktop.dragging" } }
        guard badges().isEmpty else { throw Failure(detail: "Drag badge before drag") }
        canvas.testDragFeedback(true)
        canvas.testDragFeedback(true)
        let safe = container.safeAreaLayoutGuide.layoutFrame
        guard let badge = badges().first as? UILabel, badges().count == 1, badge.text == "拖拽中",
              !badge.isUserInteractionEnabled, abs(badge.center.x - size.width / 2) < 1,
              safe.contains(badge.frame), badge.frame.minY >= safe.minY + min(52, floor(safe.height * 0.4) - 44),
              badge.frame.maxY < safe.minY + safe.height * 0.4,
              root.hitTest(badge.center, with: nil) is TouchCanvas else {
            let box = badges().first?.frame ?? .zero
            let hit = root.hitTest(CGPoint(x: box.midX, y: box.midY), with: nil)
            throw Failure(detail: "Drag badge in \(size), \(badges().count) hits at \(box), safe \(container.safeAreaLayoutGuide.layoutFrame), desktop \(hit is TouchCanvas)")
        }
        if let media = canvas.media, size == CGSize(width: 402, height: 778) {
            let picture = canvas.convert(media, to: container)
            guard badge.frame.maxY < picture.midY, badge.frame.minY >= picture.minY else {
                throw Failure(detail: "Phone drag badge covered centre of picture")
            }
        }
        try saveSample("drag", size: size, root: root, container: container, dragging: badge)
        canvas.testDragFeedback(false)
        guard badges().isEmpty else { throw Failure(detail: "Release left a drag indicator") }
        canvas.testDragFeedback(true)
        NotificationCenter.default.post(name: UIWindow.didResignKeyNotification, object: container)
        guard badges().isEmpty else { throw Failure(detail: "Deactivation left a drag indicator") }
    }

    /// Drive the real root across split video/input activation, an initial
    /// resize and the first interactive frame. No saved credentials or links.
    private static func checkMobileHandoff(size: CGSize = CGSize(width: 1080, height: 810)) throws {
        let suite = "HandyHandoff." + UUID().uuidString
        guard let defaults = UserDefaults(suiteName: suite) else { throw Failure(detail: "No transition domain") }
        defer { defaults.removePersistentDomain(forName: suite) }
        let image = UIGraphicsImageRenderer(size: CGSize(width: 160, height: 90)).image { _ in }
        guard let cg = image.cgImage else { throw Failure(detail: "No transition image") }
        for os in ["windows", "macos"] {
            let remote = Remote(preferences: defaults), sink = LayoutInput()
            sink.edits = []
            remote.attachFixture(sink)
            remote.busy = true
            let workspace = ControllerWorkspace(initial: remote)
            let host = UIHostingController(rootView: Home(rendering: workspace)
                .environment(\.scenePhase, .active).defaultAppStorage(defaults)
                .environment(\.horizontalSizeClass, .regular)
                .frame(width: size.width, height: size.height).ignoresSafeArea())
            let window = UIWindow(frame: CGRect(origin: .zero, size: size))
            window.rootViewController = host
            guard let root = host.view else { throw Failure(detail: "No transition root") }
            if root.superview == nil { window.addSubview(root) }
            root.frame = window.bounds
            host.beginAppearanceTransition(true, animated: false)
            host.endAppearanceTransition()
            defer { window.rootViewController = nil }
            let features = try PCFeatures(platform: os, capabilities: ["input","input-v1"], splitMode: .desktop)
            remote.fixtureEvent(.features(features))
            let frame = PCFrame(sequence: 1, image: cg, x: 2, y: 3, visible: false)
            func check(_ step: String, loading: Bool, enabled: Bool) throws {
                let controls = controlFrames("", in: root)
                guard (controls["transitionCancel"] != nil) == loading, controls["toolbar"] == nil,
                      (controls["collapse"] != nil) != loading, remote.desktopPointerEnabled == enabled,
                      sink.edits == [] else {
                    throw Failure(detail: "Legacy or missing UI during \(os) \(step): \(controls.keys.sorted())")
                }
            }
            try check("approval", loading: true, enabled: false)
            remote.fixtureEvent(.waitingForInput(true))
            remote.fixtureEvent(.frame(frame))
            try check("video before input", loading: false, enabled: false)
            remote.fixtureEvent(.waitingForInput(false))
            try check("ready", loading: false, enabled: true)
            remote.fixtureEvent(.displayPending)
            try check("initial display resize", loading: true, enabled: false)
            remote.fixtureEvent(.frame(frame))
            try check("replacement", loading: false, enabled: true)
            remote.fixtureEvent(.features(try PCFeatures(platform: os, capabilities: [], splitMode: .desktop)))
            try check("view-only grant", loading: false, enabled: false)
        }
        print("Connection and tablet tools remain consistent across split input, first frames and resize")
    }

    private static func checkTabletSessionModes() throws {
        try checkMobileHandoff()
        try checkMobileHandoff(size: CGSize(width: 390, height: 844))
        try checkMobileHandoff(size: CGSize(width: 667, height: 320))
        try checkTabletKeyboardViewport()
        // The phone link fixture rotates through this exact viewport.
        // Check the default obstruction and the normal bottom-left snap.
        let phone = CGSize(width: 750, height: 382)
        let movedGroup = PCFloatingPlacement().movingGroup(by: CGSize(width: 0, height: phone.height),
                                                          in: phone).snapped(in: phone)
        for location in [PCFloatingPlacement(), movedGroup] {
            try measure(phone, .desktop, production: true, expectedToolbar: (164, true, true, false),
                        collapsed: true, floating: true, placement: location)
        }
        print("Phone landscape marker protected by the top signal and reachable after moving it")
        for (w, h) in [(320, 568), (390, 844), (667, 320), (844, 390), (640, 820), (736, 476)] {
            let size = CGSize(width: w, height: h)
            for collapsed in [true, false] {
                try measure(size, .desktop, production: true, expectedToolbar: (164, true, true, false),
                            collapsed: collapsed, floating: true)
            }
            if w == 320 || w == 667 {
                for page in TabletRailPage.allCases {
                    try measure(size, .desktop, production: true, expectedToolbar: (164, true, true, false),
                                floating: true, options: page)
                }
            }
        }
        for mac in [true, false] {
            let keys = RemoteShortcut.tablet(mac: mac)
            guard keys[1].title == "粘贴本机", keys[1].hint == "⌘V",
                  RemoteShortcut.common(mac: mac)[1].title == "远端粘贴" else {
                throw Failure(detail: "Local paste and the remote chord must have different labels")
            }
            let prefix = mac ? 91 : 17
            guard keys.map(\.id) == ["copy", "paste", "undo", "selectAll", "save", "switch"],
                  keys.map(\.keys) == [[prefix, 67], [prefix, 86], [prefix, 90], [prefix, 65],
                                       [prefix, 83], [mac ? 91 : 18, 9]] else {
                throw Failure(detail: "Wrong tablet shortcuts or modifier")
            }
        }
        for (w, h) in [(820, 1180), (1180, 820), (736, 520)] {
            for page in TabletRailPage.allCases {
                try measure(CGSize(width: w, height: h), .desktop, production: true,
                            expectedToolbar: (164, true, true, false), floating: true, options: page)
            }
            for collapsed in [true, false] {
                try measure(CGSize(width: w, height: h), .desktop, production: true,
                            expectedToolbar: (164, true, true, false), collapsed: collapsed, floating: true)
            }
            try measure(CGSize(width: w, height: h), .view, production: true, floating: true)
            let size = CGSize(width: w, height: h)
            let offset = CGSize(width: 820, height: 1180)
            let moved = PCFloatingPlacement().movingGroup(by: offset, in: size).movingHandle(by: offset, in: size)
            try measure(size, .desktop, production: true, collapsed: true, floating: true, placement: moved)
            try measure(CGSize(width: w, height: h), .desktop, production: true,
                        expectedToolbar: (164, true, true, false), collapsed: true)
        }
    }

    private static func verifyTabletBar(_ size: CGSize, root: UIView, frames: [String: CGRect],
                                        plan: PCMobilePortrait?) throws {
        let bounds = CGRect(origin: .zero, size: size)
        let order = ["disconnect", "statusButton", "picture", "pointingMode", "shortcuts"] +
            (plan == nil ? ["quickInput"] : []) + ["tabletFiles", "more", "collapse"]
        guard let pane = frames["panel"], pane.minY == 0, abs(pane.width - size.width) < 1,
              pane.height == 48, frames["keyboard"] == nil, frames["sender"] == nil,
              frames["clipboard"] == nil, frames["tabletName"] != nil else {
            throw Failure(detail: "Expected a full-width tablet session header at \(size): \(frames)")
        }
        var end: CGFloat = 0
        for name in order {
            guard let item = frames[name], item.minX >= end - 1,
                  item.width >= 43.5, item.height >= 43.5, pane.insetBy(dx: -1, dy: -1).contains(item),
                  !(root.hitTest(CGPoint(x: item.midX, y: item.midY), with: nil) is TouchCanvas) else {
                throw Failure(detail: "Tablet tool \(name) missed in \(size): \(frames)")
            }
            end = item.maxX
        }
        if let plan {
            for name in ["tabletGestures", "tabletAll"] {
                if let item = frames[name] {
                    guard item.height >= 43.5, item.width >= 43.5,
                          !(root.hitTest(CGPoint(x: item.midX, y: item.midY), with: nil) is TouchCanvas) else {
                        throw Failure(detail: "Tablet tool passes through to the desktop: \(name)")
                    }
                }
            }
            guard frames["portrait.selectAll"] != nil, frames["portrait.switch"] != nil else {
                throw Failure(detail: "Tablet quick keys must include Select All and Switch Window")
            }
            end = 0
            for name in ["quickInput", "tabletBatch", "tabletVoice"] {
                guard let item = frames[name], item.minX >= end - 1,
                      item.width >= 84, item.height >= 43.5, plan.dock.insetBy(dx: -1, dy: -1).contains(item),
                      !(root.hitTest(CGPoint(x: item.midX, y: item.midY), with: nil) is TouchCanvas) else {
                    throw Failure(detail: "Tablet dock button \(name) overlaps the gesture area at \(size)")
                }
                end = item.maxX
            }
        } else if frames["tabletBatch"] != nil || frames["tabletVoice"] != nil {
            throw Failure(detail: "Portrait dock covered video")
        }
        guard bounds.contains(pane) else { throw Failure(detail: "Tablet header outside window") }
    }

    // A synthetic slate makes overscan and black bars visible. It is only
    // drawn for the optional local preview, never during a connection.
    private static func sampleSlate(_ context: UIGraphicsImageRendererContext, signalSample: Bool = true) {
        let bounds = CGRect(x: 0, y: 0, width: 1920, height: 1080)
        UIColor(red: 0.09, green: 0.14, blue: 0.19, alpha: 1).setFill()
        context.fill(bounds)
        let grid = UIBezierPath()
        for x in stride(from: CGFloat(0), through: 1920, by: 120) {
            grid.move(to: CGPoint(x: x, y: 0))
            grid.addLine(to: CGPoint(x: x, y: 1080))
        }
        for y in stride(from: CGFloat(0), through: 1080, by: 120) {
            grid.move(to: CGPoint(x: 0, y: y))
            grid.addLine(to: CGPoint(x: 1920, y: y))
        }
        UIColor.white.withAlphaComponent(0.1).setStroke()
        grid.lineWidth = 2
        grid.stroke()
        UIColor(red: 1, green: 0.7, blue: 0.38, alpha: 1).setStroke()
        if signalSample {
            // Synthetic high-contrast words underneath the movable signal pill.
            UIColor.white.setFill()
            context.fill(CGRect(x: 8, y: 8, width: 506, height: 132))
            for y in [16, 55, 94] {
                ("示例文字  Aa  123  测试文档" as NSString).draw(at: CGPoint(x: 22, y: y),
                    withAttributes: [.font: UIFont.systemFont(ofSize: 30, weight: .medium),
                                     .foregroundColor: UIColor.black])
            }
        }
        let edge = UIBezierPath(rect: bounds.insetBy(dx: 4, dy: 4))
        edge.lineWidth = 6
        edge.stroke()
        let style = NSMutableParagraphStyle()
        style.alignment = .center
        for (title, y, height) in [("合成桌面   1920 × 1080", 466, 58), ("仅检查布局，读数为示例", 558, 36)] {
            (title as NSString).draw(in: CGRect(x: 80, y: y, width: 1760, height: 90), withAttributes: [
                .font: UIFont.systemFont(ofSize: CGFloat(height), weight: .medium),
                .foregroundColor: UIColor.white, .paragraphStyle: style
            ])
        }
    }

    /// The compact landscape menu deliberately scrolls. Verify its last item
    /// can actually be brought into the visible panel, including the last row.
    private static func reveal(_ id: String, in root: UIView, panel: CGRect, frame: CGRect) -> Bool {
        let visible = panel.insetBy(dx: -0.5, dy: -0.5)
        if visible.contains(frame) { return true }
        guard panel.height < 434 || id == "homeFiles" || id == "homeAdd" else { return false }
        func find(_ view: UIView) -> UIView? {
            if view.accessibilityIdentifier == "fixture." + id { return view }
            for subview in view.subviews {
                if let hit = find(subview) { return hit }
            }
            return nil
        }
        guard let marker = find(root) else { return false }
        var parent = marker.superview
        while let view = parent {
            if let scroller = view as? UIScrollView, scroller.isScrollEnabled,
               scroller.contentSize.height > scroller.bounds.height {
                scroller.scrollRectToVisible(marker.convert(marker.bounds, to: scroller), animated: false)
                scroller.layoutIfNeeded()
                RunLoop.current.run(until: Date().addingTimeInterval(0.08))
                let final = marker.convert(marker.bounds, to: root)
                return visible.contains(final) &&
                    scroller.convert(scroller.bounds, to: root).insetBy(dx: -1, dy: -1).contains(final)
            }
            parent = view.superview
        }
        return false
    }

    private static func measure(_ size: CGSize, _ mode: PCMode, production: Bool = false,
                                expectedToolbar: (status: CGFloat, keys: Bool, picture: Bool, clipboard: Bool)? = nil,
                                category: ContentSizeCategory = .large, collapsed: Bool = false,
                                floating: Bool = false, placement: PCFloatingPlacement = PCFloatingPlacement(),
                                options: TabletRailPage? = nil, motion: RailMotionFixture? = nil,
                                zoomSample: Bool = false, statisticsSample: Bool = false) throws {
        let bounds = CGRect(origin: .zero, size: size)
        let container = UIWindow(frame: bounds)
        let suite = "HandyLayoutCheck." + UUID().uuidString
        guard let prefs = UserDefaults(suiteName: suite) else { throw Failure(detail: "No preferences") }
        defer { prefs.removePersistentDomain(forName: suite) }
        let remote = Remote(preferences: prefs)
        guard remote.floatingControls, remote.showPointer else { throw Failure(detail: "Mobile defaults") }
        remote.floatingControls = floating
        let sink = LayoutInput()
        remote.attachFixture(sink)
        remote.mode = mode
        let caps = ["input", "input-v1", "files-v1", "clipboard-v1", "reconfigure", "h264"] +
            (options == nil ? [] : ["display-mode", "viewport"])
        remote.features = try PCFeatures(platform: "windows", capabilities: caps,
                                         splitMode: mode.displays ? mode : nil)
        if mode.displays {
            let format = UIGraphicsImageRendererFormat()
            if zoomSample || expectedToolbar != nil { format.scale = 1 }
            let frameSize = !zoomSample && expectedToolbar == nil ? CGSize(width: 128, height: 64) : CGSize(width: 1920, height: 1080)
            let image = UIGraphicsImageRenderer(size: frameSize, format: format).image { context in
                UIColor.darkGray.setFill()
                context.fill(CGRect(origin: .zero, size: frameSize))
                if zoomSample || expectedToolbar != nil {
                    if CommandLine.arguments.contains("--home-samples"), floating || (size.width >= 736 && size.height >= 520) || size == CGSize(width: 750, height: 382) || size == CGSize(width: 402, height: 778) {
                        sampleSlate(context, signalSample: !zoomSample)
                    }
                    UIColor.blue.setFill()
                    context.fill(CGRect(x: 0, y: 0, width: 64, height: 64))
                }
            }
            guard let cg = image.cgImage else { throw Failure(detail: "Synthetic image unavailable") }
            remote.frame = PCFrame(sequence: 1, image: cg, x: cg.width - 1, y: 0, visible: mode == .desktop)
        }
        var metrics = PCMetrics()
        if mode.displays {
            metrics.requestedRate = .kbps2048
            metrics.reportedRate = .kbps2048
            remote.displayRate = .kbps2048
        }
        metrics.rates = PCSessionRates(interval: 1.25, receivedBytes: category == .large ? 1550000 : 1249800, sentBytes: 150,
                                       mediaBytes: 64000, decodedFrames: 30, acceptedFrames: 25)
        metrics.transport.record(seconds: 0.035, input: false)
        if mode == .desktop {
            metrics.transport.record(seconds: 0.021, input: true)
            metrics.feedback.note(.button(3, false), at: 1)
            metrics.feedback.frame(1, began: 1.04, cursorOnly: false)
            _ = metrics.feedback.acknowledge(1, at: 1.09)
        }
        remote.metrics = metrics
        remote.ready = true
        let workspace = ControllerWorkspace(initial: remote)
        remote.busy = true
        workspace.synchronize(workspace.current.id)
        if motion != nil {
            sink.edits = []
            let zoom = DesktopZoom(scale: 1.6, center: CGPoint(x: 0.35, y: 0.6))
            remote.zoomFromTouch(zoom, generation: remote.inputGeneration)
            guard remote.desktopZoom == zoom else { throw Failure(detail: "No zoom in motion fixture") }
        }
        // Exercise the hardware-key opt-in on the non-production toolbar matrix.
        if !production { prefs.set(true, forKey: "handy.mobile.showHardware") }
        var desktop = Desktop(remote: remote, floatingExpanded: !collapsed,
                              expanded: !collapsed, floatingPlacement: placement, checkMobileLayout: !production)
        if statisticsSample { desktop.showLayoutStatistics() }
        let overlay = desktop
            .environment(\.railSample, options)
            .environment(\.tabletWindow, zoomSample && min(size.width, size.height) >= 736)
            .environment(\.motionFixture, motion)
            .defaultAppStorage(prefs)
            .environment(\.handySessions, workspace)
            .environment(\.colorScheme, size.width > size.height ? .dark : .light)
            .environment(\.sizeCategory, category)
            .environment(\.horizontalSizeClass, size.width < 600 ? .compact : .regular)
            .environment(\.verticalSizeClass, size.height < 400 ? .compact : .regular)
            .environment(\.locale, Locale(identifier: "zh-Hans"))
            .frame(width: size.width, height: size.height)
            .ignoresSafeArea()
        let host = UIHostingController(rootView: overlay)
        guard let root = host.view else { throw Failure(detail: "No UIKit root") }
        root.frame = bounds
        container.rootViewController = host
        if root.superview == nil { container.addSubview(root) }
        host.beginAppearanceTransition(true, animated: false)
        host.endAppearanceTransition()
        defer {
            host.beginAppearanceTransition(false, animated: false)
            host.endAppearanceTransition()
            root.removeFromSuperview()
            container.rootViewController = nil
        }
        root.setNeedsLayout()
        root.layoutIfNeeded()
        RunLoop.current.run(until: Date().addingTimeInterval(0.09))
        root.layoutIfNeeded()
        var frames: [String: CGRect] = [:]
        var canvases: [TouchCanvas] = []
        var fields: [DirectTextField] = []
        var editors: [LocalZoomCanvas] = []
        func collect(_ node: UIView) {
            if let canvas = node as? TouchCanvas { canvases.append(canvas) }
            if let field = node as? DirectTextField { fields.append(field) }
            if let editor = node as? LocalZoomCanvas { editors.append(editor) }
            if let name = node.accessibilityIdentifier, name.hasPrefix("fixture.") {
                frames[String(name.dropFirst("fixture.".count))] = node.convert(node.bounds, to: root)
            }
            if let key = node as? HardwareKeyboardButton.KeyTarget {
                frames["keyboard"] = key.convert(key.bounds, to: root)
                if key.configuration?.title != "外接键" || key.accessibilityLabel != "转发实体键盘" {
                    frames["ambiguousKeyboard"] = .zero
                }
                if key.isFirstResponder || key.canBecomeFirstResponder {
                    frames["unexpectedFocus"] = .zero
                }
            }
            node.subviews.forEach(collect)
        }
        collect(root)
        // The desktop mounts its controls asynchronously after the first
        // frame. A cold Catalyst launch can exceed the initial layout tick.
        if production && mode.displays && frames.isEmpty {
            let deadline = ProcessInfo.processInfo.systemUptime + 1
            while frames.isEmpty && ProcessInfo.processInfo.systemUptime < deadline {
                RunLoop.current.run(until: Date().addingTimeInterval(0.02))
                root.layoutIfNeeded()
                canvases.removeAll()
                fields.removeAll()
                editors.removeAll()
                collect(root)
            }
        }
        if zoomSample {
            guard let status = frames["statusButton"], bounds.contains(status),
                  status.height >= 43, let disconnect = frames["disconnect"], bounds.contains(disconnect),
                  let collapse = frames["collapse"], bounds.contains(collapse), !disconnect.intersects(collapse),
                  frames["portraitPad"] == nil, frames["floatingRail"] == nil else {
                throw Failure(detail: "Compatibility tool bounds \(size) \(frames)")
            }
            if statisticsSample {
                guard let info = frames["compatibilityStatistics"], info.minY > status.maxY,
                      info.maxX <= bounds.maxX, info.minX >= 0, info.height >= 44 else {
                    throw Failure(detail: "Missing compatibility statistics: \(frames)")
                }
                try saveSample("compatstats", size: size, root: root, container: container)
                print("Compatibility statistics \(info)")
                return
            }
            try saveSample("compat", size: size, root: root, container: container)
            print("Compatibility \(size) \(mode) statistics \(status)")
            guard let button = frames["zoom"], button.width >= 43, button.height >= 43,
                  bounds.insetBy(dx: -1, dy: -1).contains(button),
                  !(root.hitTest(CGPoint(x: button.midX, y: button.midY), with: nil) is TouchCanvas),
                  !(root.hitTest(CGPoint(x: button.midX, y: button.midY), with: nil) is LocalZoomCanvas),
                  remote.beginZoom(generation: remote.inputGeneration) else {
                throw Failure(detail: "Missing compatibility magnifier \(size) \(frames)")
            }
            let editing = remote.inputGeneration
            RunLoop.current.run(until: Date().addingTimeInterval(0.1))
            root.layoutIfNeeded()
            frames.removeAll()
            editors.removeAll()
            canvases.removeAll()
            collect(root)
            guard let panel = frames["zoomPanel"], bounds.contains(panel),
                  abs(panel.maxX - (bounds.maxX - 6)) < 1, abs(panel.minY - 6) < 1,
                  remote.desktopZoom == DesktopZoom(scale: 2), !remote.canInput,
                  !remote.canChangeDisplayRate, editors.count == 1, canvases.isEmpty,
                  (frames["zoomCursor"] != nil) == (mode == .desktop),
                  root.hitTest(CGPoint(x: panel.maxX - 28, y: panel.maxY - 25), with: nil) !== editors.first,
                  root.hitTest(CGPoint(x: 24, y: size.height - 24), with: nil) === editors.first else {
                throw Failure(detail: "Unsafe compatibility zoom \(size) \(frames)")
            }
            if let cursor = frames["zoomCursor"] {
                guard panel.contains(cursor), cursor.width >= 43, cursor.height >= 43,
                      root.hitTest(CGPoint(x: cursor.midX, y: cursor.midY), with: nil) !== editors.first
                else {
                    let point = CGPoint(x: cursor.midX, y: cursor.midY)
                    throw Failure(detail: "Cursor locator \(cursor), panel \(panel), local capture \(root.hitTest(point, with: nil) === editors.first)")
                }
            }
            try saveSample("localzoom", size: size, root: root, container: container)
            print("Local zoom \(size) \(mode) panel \(panel) cursor \(String(describing: frames["zoomCursor"]))")
            if let image = remote.frame?.image, mode == .desktop {
                let released = CGPoint(x: panel.midX, y: panel.maxY - 10)
                let editor = editors[0]
                guard root.hitTest(released, with: nil) !== editor else {
                    throw Failure(detail: "Unexpected pan target behind the lower row")
                }
                for visible in [false, true] {
                    remote.frame = PCFrame(sequence: visible ? 3 : 2, image: image,
                                           x: image.width - 1, y: 0, visible: visible)
                    RunLoop.current.run(until: Date().addingTimeInterval(0.08))
                    root.layoutIfNeeded()
                    frames.removeAll()
                    editors.removeAll()
                    collect(root)
                    guard let current = frames["zoomPanel"], editor === editors.first,
                          current.contains(released) == visible,
                          (frames["zoomCursor"] != nil) == visible,
                          (root.hitTest(released, with: nil) === editor) != visible else {
                        throw Failure(detail: "Zoom panel did not return or reclaim the space it used")
                    }
                }
            }
            let prior = DesktopZoom(scale: 1.5, center: CGPoint(x: 0.72, y: 0.4))
            remote.updateZoom(prior, generation: editing)
            remote.endZoom(reset: false, generation: editing)
            guard remote.desktopZoom == prior, !remote.adjustingZoom,
                  remote.beginZoom(generation: remote.inputGeneration), remote.desktopZoom == prior else {
                throw Failure(detail: "Done or reopen changed local framing")
            }
            remote.locateCursor(generation: remote.inputGeneration)
            guard mode == .desktop ? (remote.desktopZoom.scale == 2 && remote.desktopZoom.center.x > 0.99)
                                   : remote.desktopZoom == prior else { throw Failure(detail: "Unexpected zoom locator") }
            remote.endZoom(reset: true, generation: remote.inputGeneration)
            guard remote.desktopZoom == DesktopZoom(), !remote.adjustingZoom, remote.canInput == (mode == .desktop),
                  sink.changes.isEmpty else { throw Failure(detail: "Reset changed host settings or input grant") }
            RunLoop.current.run(until: Date().addingTimeInterval(0.08))
            root.layoutIfNeeded()
            frames.removeAll()
            editors.removeAll()
            canvases.removeAll()
            collect(root)
            let freePoint = CGPoint(x: bounds.midX, y: bounds.maxY - 32)
            let hit = root.hitTest(freePoint, with: nil)
            guard frames["zoomPanel"] == nil, frames["zoom"] != nil,
                  mode == .desktop ? (hit is TouchCanvas) : (hit is LocalZoomCanvas) else {
                throw Failure(detail: "Wrong touch surface after closing zoom")
            }
            return
        }
        if let motion {
            let stale = remote.routedInput
            try motion.exercise(root: root, remote: remote, placement: placement)
            stale(.text("old control"))
            let current = remote.routedInput
            current(.text("current"))
            guard sink.edits == [.text("current")], sink.releases > 0, sink.stops == 0,
                  sink.backgroundTransitions.isEmpty, sink.choices.isEmpty, sink.changes.isEmpty,
                  sink.resolutions.isEmpty else { throw Failure(detail: "Local animation changed remote state") }

            // Page switching must also invalidate callbacks from the now parked canvas.
            let first = workspace.current.id
            workspace.showDevices()
            let next = workspace.current.remote
            guard remote.isParked, next !== remote else { throw Failure(detail: "First page not parked") }
            let other = LayoutInput()
            other.edits = []
            next.attachFixture(other, host: "second.invalid")
            next.features = try PCFeatures(platform: "macos", capabilities: ["input", "input-v1"], splitMode: .desktop)
            let secondImage = UIGraphicsImageRenderer(size: CGSize(width: 192, height: 108)).image { _ in }
            guard let bitmap = secondImage.cgImage else { throw Failure(detail: "Missing second picture") }
            next.frame = PCFrame(sequence: 1, image: bitmap, x: 0, y: 0, visible: true)
            next.ready = true
            next.busy = true
            workspace.synchronize(workspace.current.id)
            current(.text("parked"))
            let second = next.routedInput
            second(.text("second"))
            workspace.select(first)
            second(.text("old page"))
            current(.text("stale after resume"))
            guard next.isParked, !remote.isParked, sink.edits == [.text("current")],
                  other.edits == [.text("second")], sink.stops == 0, other.stops == 0
            else { throw Failure(detail: "Input crossed a page switch") }
            return
        }
        if floating {
            let group = placement.groupRect(in: size)
            let signal = CGRect(origin: group.origin, size: PCMobileStage.signal.size)
            let sessions = CGRect(x: signal.maxX, y: signal.minY, width: 56, height: signal.height)
            let rail = placement.rail(in: size, expanded: !collapsed, interactive: mode == .desktop)
            let exit = PCMobileStage.disconnect(in: size)
            let tools = ["picture"] + (mode == .desktop ? ["pointingMode", "quickInput"] : []) +
                ["collapse"]
            let expected = collapsed ? ["collapse"] : tools
            let hits = expected.compactMap { frames[$0] }
            guard frames["toolbar"] == nil, frames["tabletName"] == nil,
                  frames["portraitPad"] == nil, frames["statusButton"] == signal,
                  frames["sessionSwitcher"] == sessions, frames["motion"] == nil,
                  frames["connectionGroup"] == group, frames["moveGroup"] == nil, frames["rotate"] == nil,
                  group == signal.union(sessions),
                  frames["more"] == nil, frames["physicalInput"] == nil,
                  frames["disconnect"] == (collapsed ? nil : exit),
                  collapsed || (bounds.contains(exit) && rail.minY - exit.maxY >= 16 && !exit.intersects(group)),
                  frames["floatingRail"] == rail, hits.count == expected.count,
                  hits.allSatisfy({ rail.contains($0) && $0.height >= 44 && $0.width >= 44 }),
                  zip(hits, hits.dropFirst()).allSatisfy({ $0.maxY <= $1.minY + 0.5 }),
                  (frames["quickInput"] != nil) == (!collapsed && mode == .desktop),
                  collapsed || (hits.last!.minY - hits[hits.count - 2].maxY >= 14) else {
                throw Failure(detail: "Floating tools \(size) \(mode) \(frames)")
            }
            if mode == .desktop {
                guard let canvas = canvases.first, canvas.convert(canvas.bounds, to: root) == bounds,
                      canvas.media == nil,
                      canvas.point(inside: CGPoint(x: size.width / 2, y: size.height / 2), with: nil) == (options == nil),
                      !canvas.point(inside: CGPoint(x: rail.midX, y: rail.midY), with: nil),
                      !canvas.point(inside: CGPoint(x: signal.midX, y: signal.midY), with: nil),
                      !canvas.point(inside: CGPoint(x: sessions.midX, y: sessions.midY), with: nil),
                      canvas.point(inside: CGPoint(x: exit.midX, y: exit.midY), with: nil) == collapsed,
                      (root.hitTest(CGPoint(x: exit.midX, y: exit.midY), with: nil) is TouchCanvas) == collapsed,
                      !(root.hitTest(CGPoint(x: signal.midX, y: signal.midY), with: nil) is TouchCanvas)
                else { throw Failure(detail: "Floating controls leaked a desktop contact") }
                if let options {
                    let last = options == .mouse ? "pointerSizes" : (options == .picture ? "railResolution" : "railResult")
                    guard let panel = frames["railOptions"], panel.maxX == rail.minX - 8, bounds.contains(panel),
                          let item = frames[last], reveal(last, in: root, panel: panel, frame: item),
                          !(root.hitTest(CGPoint(x: panel.midX, y: panel.midY), with: nil) is TouchCanvas),
                          !(root.hitTest(CGPoint(x: 120, y: bounds.midY), with: nil) is TouchCanvas) else {
                        throw Failure(detail: "Anchored options \(options.rawValue) \(size) \(frames)")
                    }
                    if size.width != 736 {
                        try saveSample(options.rawValue, size: size, root: root, container: container)
                    }
                } else if size == CGSize(width: 750, height: 382) {
                    guard let viewport = DesktopViewport(desktopWidth: 1920, desktopHeight: 1080, in: bounds),
                          let target = viewport.position(x: 32, y: 32),
                          let hit = root.hitTest(target, with: nil) else {
                        throw Failure(detail: "Missing landscape marker target")
                    }
                    let covered = placement == PCFloatingPlacement()
                    guard signal.contains(target) == covered, (hit === canvas) == !covered else {
                        throw Failure(detail: "Landscape signal forwarded a touch or left a blocked marker")
                    }
                    if !covered {
                        guard let sample = sampleCorner(in: root, floating: true),
                              sample.rgb[2] > 155, sample.rgb[0] < 95, sample.rgb[1] < 95 else {
                            throw Failure(detail: "Moved landscape signal still covers the blue marker")
                        }
                    }
                } else if placement != PCFloatingPlacement() {
                    for rect in [PCMobileStage.signal, PCMobileStage.handle(in: size)] {
                        guard root.hitTest(CGPoint(x: rect.midX, y: rect.midY), with: nil) === canvas else {
                            throw Failure(detail: "Moving floating controls left a dead area")
                        }
                    }
                } else if size.width != 736 {
                    try saveSample(collapsed ? "immersive" : "floating", size: size, root: root, container: container)
                    if !collapsed {
                        try checkDragBadge(canvas, container: container, root: root, size: size)
                    }
                }
            } else if !canvases.isEmpty || frames["motion"] != nil || frames["pointingMode"] != nil {
                throw Failure(detail: "View-only tablet revealed remote input")
            }
            return
        }
        if collapsed {
            guard let handle = frames["collapse"], PCMobileStage.handle(in: size) == handle,
                  frames["toolbar"] == nil, frames["quickInput"] == nil, frames["portraitPad"] == nil,
                  let canvas = canvases.first, canvas.convert(canvas.bounds, to: root) == bounds,
                  !(root.hitTest(CGPoint(x: handle.midX, y: handle.midY), with: nil) is TouchCanvas),
                  let sample = sampleCorner(in: root, expanded: false), sample.rgb[2] > 155,
                  sample.rgb[0] < 95, sample.rgb[1] < 95 else {
                throw Failure(detail: "Full screen must restore video and reserve the handle at \(size): \(frames)")
            }
            return
        }
        if expectedToolbar != nil {
            guard let panel = frames["panel"], canvases.count == 1 else { throw Failure(detail: "No desktop") }
            let stage = PCMobileStage(size: size, width: 1920, height: 1080)
            if stage.tablet {
                guard let canvas = canvases.first, canvas.convert(canvas.bounds, to: root).minY == 48,
                      (canvas.media ?? canvas.bounds).offsetBy(dx: 0, dy: 48) == stage.media else {
                    throw Failure(detail: "Tablet input and video use different coordinates at \(size)")
                }
                if size == CGSize(width: 820, height: 1180) || size == CGSize(width: 1180, height: 820) {
                    try saveSample("session", size: size, root: root, container: container)
                }
                try verifyTabletBar(size, root: root, frames: frames, plan: stage.portrait)
            }
            if let plan = stage.portrait {
                guard let pad = frames["portraitPad"], plan.pad.insetBy(dx: -1, dy: -1).contains(pad),
                      pad.height >= 82, let tile = frames["portrait.copy"],
                      plan.keys.insetBy(dx: -1, dy: -1).contains(tile),
                      root.hitTest(CGPoint(x: pad.midX, y: pad.midY), with: nil) === canvases.first,
                      !(root.hitTest(CGPoint(x: tile.midX, y: tile.midY), with: nil) is TouchCanvas)
                else { throw Failure(detail: "Portrait pad missing or intercepting shortcuts at \(size)") }
                let shortcuts = frames.filter { $0.key.hasPrefix("portrait.") }
                guard shortcuts.count == 3 * plan.rows, shortcuts.allSatisfy({ name, tile in
                    tile.width >= 43.5 && tile.height >= 43.5 &&
                    plan.keys.insetBy(dx: -1, dy: -1).contains(tile) &&
                    shortcuts.allSatisfy { $0.key == name || !$0.value.intersects(tile.insetBy(dx: 1, dy: 1)) }
                }) else { throw Failure(detail: "Portrait shortcut overlap at \(size): \(shortcuts)") }
            } else if frames["portraitPad"] != nil {
                throw Failure(detail: "Portrait pad must not cover a landscape desktop")
            }
            try checkCorner(in: root, panel: panel)
            if size == CGSize(width: 1210, height: 777) {
                guard let firstFrame = remote.frame else { throw Failure(detail: "No first image") }
                let original = firstFrame.image
                defer { remote.frame = firstFrame }
                func contents(_ image: CGImage, under layer: CALayer) -> CALayer? {
                    if let value = layer.contents as AnyObject?, value === image { return layer }
                    for child in layer.sublayers ?? [] {
                        if let found = contents(image, under: child) { return found }
                    }
                    return nil
                }
                guard let display = contents(original, under: root.layer) else {
                    throw Failure(detail: "The desktop layer did not retain its decoded image")
                }
                let format = UIGraphicsImageRendererFormat()
                format.scale = 1
                let next = UIGraphicsImageRenderer(size: CGSize(width: 1920, height: 1080), format: format)
                    .image { context in
                        UIColor.red.setFill()
                        context.fill(CGRect(x: 0, y: 0, width: 1920, height: 1080))
                    }
                guard let replacement = next.cgImage else { throw Failure(detail: "No second image") }
                remote.frame = PCFrame(sequence: 2, image: replacement, x: 1919, y: 0, visible: true)
                guard display.contents as AnyObject? === replacement else {
                    throw Failure(detail: "A decoded picture waited for a SwiftUI layout pass")
                }
                RunLoop.current.run(until: Date().addingTimeInterval(0.055))
                root.layoutIfNeeded()
                guard contents(replacement, under: root.layer) === display,
                      contents(original, under: root.layer) == nil,
                      let rgb = sampleCorner(in: root)?.rgb, rgb[0] > 155, rgb[1] < 95, rgb[2] < 95 else {
                    throw Failure(detail: "Desktop image or corner remained stale after a same-size frame")
                }
                remote.frame = nil
                RunLoop.current.run(until: Date().addingTimeInterval(0.055))
                root.layoutIfNeeded()
                guard contents(replacement, under: root.layer) == nil, display.contents == nil else {
                    throw Failure(detail: "Desktop pixels survived teardown")
                }
                print("UIKit one display layer, current frame, visible corner and teardown passed")
            }
        }
        let sidePad = frames["pad"] != nil && size.height < 526 && size.width >= 542
        let compact = production && mode == .desktop && category <= .extraLarge
        let reference = DesktopViewport(desktopWidth: 128, desktopHeight: 64, in: bounds)
        let expectedStatus = expectedToolbar?.status ?? (compact ?
            PCMobileToolbar(size: size, desktop: reference?.visibleRect, clipboard: true)?.status.rawValue : nil)
        let roomForRates = expectedStatus.map { $0 == 164 } ??
            (mode.displays && category <= .extraLarge && size.width >= (sidePad ? 804 : 476))
        let stacked = expectedStatus.map { $0 == 76 } ??
            (mode.displays && category <= .extraLarge && !roomForRates && size.width >= (sidePad ? 598 : 342))
        guard let meter = frames["statusButton"], let statusBar = frames["toolbar"],
              statusBar.insetBy(dx: -1, dy: -1).contains(meter), meter.height >= 43,
              let exit = frames["disconnect"], let collapse = frames["collapse"],
              exit.width >= 43, collapse.width >= 43,
              compact ? exit.maxX <= meter.minX + 0.5 : meter.maxX <= exit.minX + 0.5,
              exit.maxX <= collapse.minX + 0.5, bounds.insetBy(dx: -1, dy: -1).contains(collapse),
              abs(meter.width - (roomForRates ? 164 : (stacked ? 76 : 44))) < 1,
              (frames["statusSample"] != nil) == roomForRates,
              (frames["statusTraffic"] != nil) == stacked,
              ["statusSample", "statusTraffic"].allSatisfy({ name in
                  guard let sample = frames[name] else { return true }
                  return sample.height >= 20 && sample.width >= 40 && meter.insetBy(dx: -1, dy: -1).contains(sample)
              }),
              ["more", "actions", "keyboard", "pad", "quickInput", "pointingMode", "collapse", "disconnect"]
                .allSatisfy({ frames[$0]?.intersects(meter.insetBy(dx: 1, dy: 1)) != true }) else {
            throw Failure(detail: "Status button collided with another control at \(size) \(frames)")
        }
        if category != .large { return }
        if let expectedToolbar {
            if size.width >= 736 && size.height >= 520 {
                guard expectedToolbar.keys, expectedToolbar.picture, !expectedToolbar.clipboard,
                      canvases.first?.relativeTouches == true else {
                    throw Failure(detail: "Missing tablet relative input")
                }
                return
            }
            if let canvas = canvases.first, size == CGSize(width: 750, height: 382) || size == CGSize(width: 402, height: 778) {
                try checkDragBadge(canvas, container: container, root: root, size: size)
            }
            let failure = Failure(detail: "Desktop controls \(size) \(frames)")
            let limit = bounds.insetBy(dx: -1, dy: -1)
            guard let pane = frames["panel"], pane.height <= 48, limit.contains(pane),
                  let input = frames["quickInput"], input.width >= 47, input.height >= 47, limit.contains(input),
                  !pane.intersects(input), frames["sender"] == nil, frames["keyboard"] == nil,
                  (frames["picture"] != nil) == expectedToolbar.picture,
                  (frames["shortcuts"] != nil) == expectedToolbar.keys,
                  (frames["clipboard"] != nil) == expectedToolbar.clipboard,
                  canvases.first?.relativeTouches == true else { throw failure }
            var ids = ["disconnect", "pointingMode"]
            if expectedToolbar.clipboard { ids.append("clipboard") }
            if expectedToolbar.picture { ids.append("picture") }
            ids.append("more")
            if expectedToolbar.keys { ids.append("shortcuts") }
            ids += ["statusButton", "collapse"]
            var edge = pane.minX
            for id in ids {
                guard let control = frames[id], control.width >= 43, control.height >= 43,
                      control.minX >= edge - 1, pane.insetBy(dx: -1, dy: -1).contains(control) else { throw failure }
                edge = control.maxX
            }
            return
        }
        if production {
            let expected = mode == .desktop || mode == .control ? 1 : 0
            guard container.isHidden, canvases.count == expected else {
                throw Failure(detail: "Expected \(expected) input surfaces for \(mode.rawValue), got \(canvases.count)")
            }
            if mode == .view {
                let point = CGPoint(x: 24, y: size.height / 2)
                guard editors.count == 1, let local = editors.first,
                      local.convert(local.bounds, to: root) == bounds, root.hitTest(point, with: nil) === local,
                      !remote.canInput else { throw Failure(detail: "View-only cannot pinch without enabling input") }
                sink.edits = []
                defer { sink.edits = nil }
                remote.zoomFromTouch(DesktopZoom(scale: 2.5), generation: remote.inputGeneration)
                guard remote.desktopZoom.scale == 2.5, sink.edits?.isEmpty == true else {
                    throw Failure(detail: "Local zoom requires no transmission")
                }
                remote.zoomFromTouch(DesktopZoom(), generation: remote.inputGeneration)
            }
            let key = remote.inputGeneration
            guard remote.strategy == .auto, remote.changeDisplayStrategy(.video, generation: key) == mode.displays,
                  !remote.changeDisplayStrategy(.office, generation: UUID()),
                  sink.choices == (mode.displays ? [.video] : []) else {
                throw Failure(detail: "A stale or non-display menu changed the strategy")
            }
            let changed = remote.changeDisplayRate(.kbps512, generation: remote.inputGeneration)
            guard mode.displays == changed, sink.changes == (mode.displays ? [.kbps512] : []),
                  !remote.changeDisplayStrategy(.auto, generation: key) else {
                throw Failure(detail: "Incorrect rate request for this mode")
            }
            let outgoing = remote.routedInput
            let before = remote.inputGeneration
            guard remote.beginZoom(generation: before) == mode.displays else {
                throw Failure(detail: "Local zoom offered in the wrong mode")
            }
            if mode.displays {
                RunLoop.current.run(until: Date().addingTimeInterval(0.1))
                root.layoutIfNeeded()
                canvases.removeAll()
                editors.removeAll()
                frames.removeAll()
                collect(root)
                let editor = remote.inputGeneration
                guard let view = editors.first, editors.count == 1, canvases.isEmpty, editor != before,
                      sink.releases == 1, frames["zoomPanel"].map(bounds.contains) == true,
                      !remote.canInput, !remote.canOpenFiles, !remote.canChangeDisplayRate,
                      remote.beginActions() == nil, remote.desktopZoom.scale == 2, remote.adjustingZoom,
                      frames["keyboard"] == nil, view.convert(view.bounds, to: root) == bounds,
                      root.hitTest(CGPoint(x: 22, y: size.height - 33), with: nil) === view else {
                    throw Failure(detail: "Expected an isolated, window-sized zoom editor")
                }
                outgoing(.click(10, 10, 1, true))
                remote.routedInput(.text("blocked"))
                remote.locateCursor(generation: editor)
                if mode == .desktop {
                    guard remote.desktopZoom.center.x > 0.99, remote.desktopZoom.center.y < 0.01,
                          frames["zoomCursor"] != nil else { throw Failure(detail: "Lost cursor") }
                } else {
                    guard remote.desktopZoom.center == CGPoint(x: 0.5, y: 0.5), frames["zoomCursor"] == nil
                    else { throw Failure(detail: "Exposed an invisible cursor") }
                }
                let changed = DesktopZoom(scale: 3, center: CGPoint(x: 0.75, y: 0.25))
                remote.updateZoom(changed, generation: editor)
                guard remote.desktopZoom == changed else { throw Failure(detail: "Zoom did not move") }
                remote.sceneActivity(false)
                remote.updateZoom(DesktopZoom(), generation: remote.inputGeneration)
                remote.sceneActivity(true)
                remote.endZoom(reset: true, generation: editor)
                guard remote.adjustingZoom && remote.desktopZoom == changed else {
                    throw Failure(detail: "Stale zoom action after focus change")
                }
                remote.endZoom(reset: false, generation: remote.inputGeneration)
                remote.updateZoom(DesktopZoom(), generation: editor)
                guard !remote.adjustingZoom && remote.desktopZoom == changed && remote.canInput == (mode == .desktop)
                else { throw Failure(detail: "Incorrect zoom exit or grant") }
                RunLoop.current.run(until: Date().addingTimeInterval(0.1))
                root.layoutIfNeeded()
                canvases.removeAll()
                editors.removeAll()
                collect(root)
                guard editors.count == (mode == .view ? 1 : 0), canvases.count == expected,
                      canvases.allSatisfy({ $0.zoom == changed }) else { throw Failure(detail: "Stale input map") }
                if mode == .view {
                    _ = remote.beginZoom(generation: remote.inputGeneration)
                    remote.endZoom(reset: true, generation: remote.inputGeneration)
                    guard remote.desktopZoom == DesktopZoom(), !remote.canInput else {
                        throw Failure(detail: "Reset changed the view-only grant")
                    }
                }
            }
            guard let canvas = canvases.first else { return }
            let recognizers = canvas.gestureRecognizers ?? []
            let hover = recognizers.compactMap { $0 as? UIHoverGestureRecognizer }
            let scroll = recognizers.compactMap { $0 as? UIPanGestureRecognizer }
            if mode == .desktop {
                let point = CGPoint(x: 12, y: size.height / 2)
                guard canvas.convert(canvas.bounds, to: root) == bounds, root.hitTest(point, with: nil) === canvas,
                      hover.count == 1, hover[0].allowedTouchTypes == [NSNumber(value: UITouch.TouchType.indirectPointer.rawValue)],
                      scroll.count == 2, scroll.contains(where: { $0.allowedScrollTypesMask == .discrete }),
                      scroll.contains(where: { $0.allowedScrollTypesMask == .continuous }),
                      scroll.allSatisfy({ $0.allowedTouchTypes.isEmpty && !$0.cancelsTouchesInView })
                else { throw Failure(detail: "Desktop pointer routing \(canvas.frame), \(hover.count) hover, \(scroll.count) wheels") }
                let oldInput = canvas.testInputRoute
                let oldRecognizers = recognizers.map(ObjectIdentifier.init)
                func hasBadge() -> Bool {
                    container.subviews.contains { $0.accessibilityIdentifier == "desktop.dragging" }
                }
                canvas.testDragFeedback(true)
                guard hasBadge() else { throw Failure(detail: "Missing drag before losing focus") }
                let prior = remote.inputGeneration
                remote.sceneActivity(false)
                guard !remote.changeDisplayRate(.kbps256, generation: remote.inputGeneration) else {
                    throw Failure(detail: "Background rate change")
                }
                oldInput(.move(2, 3))
                remote.sceneActivity(true)
                oldInput(.click(4, 5, 1, true))
                guard !remote.changeDisplayRate(.kbps256, generation: prior) else {
                    throw Failure(detail: "Stale rate action")
                }

                func verifyCanvases(_ count: Int, after action: String, reusing: Bool = false) throws {
                    RunLoop.current.run(until: Date().addingTimeInterval(0.08))
                    root.layoutIfNeeded()
                    canvases.removeAll()
                    collect(root)
                    guard canvases.count == count, (canvases.first === canvas) == reusing else {
                        throw Failure(detail: "Unexpected desktop surface after " + action)
                    }
                }

                try verifyCanvases(1, after: "focus change", reusing: true)
                guard !hasBadge(), remote.inputGeneration != prior,
                      canvas.gestureRecognizers?.map(ObjectIdentifier.init) == oldRecognizers else {
                    throw Failure(detail: "Focus return kept a drag or recreated pointer recognizers")
                }
                sink.edits = []
                oldInput(.click(3, 4, 1, true))
                canvas.testInputRoute(.click(20, 18, 1, true))
                guard sink.edits == [.click(20, 18, 1, true)] else {
                    throw Failure(detail: "Reused canvas leaked old input or did not bind the fresh route")
                }
                sink.edits = nil
                let image = remote.frame
                remote.frame = nil
                try verifyCanvases(0, after: "display invalidation")
                guard remote.desktopZoom == DesktopZoom(), remote.activeRateLabels == nil else {
                    throw Failure(detail: "Prior crop or rates survived invalidation")
                }
                remote.frame = image
                try verifyCanvases(1, after: "new frame")
                remote.features = try PCFeatures(platform: "windows", capabilities: [])
                try verifyCanvases(0, after: "input revocation")
                guard !remote.canChangeDisplayRate, sink.changes == [.kbps512] else {
                    throw Failure(detail: "Revoked rate control remained accessible")
                }
            } else if !hover.isEmpty || !scroll.isEmpty {
                throw Failure(detail: "Relative trackpad acquired desktop pointer gestures")
            }
            return
        }
        let tolerance = bounds.insetBy(dx: -1, dy: -1)
        let permitsKeys = mode == .desktop || mode == .control
        let wantsPad = permitsKeys && size.height > 340 || permitsKeys && size.width > 540
        let error = Failure(detail: "\(size) \(mode.rawValue) \(frames)")
        guard container.isHidden, root.bounds.size == size,
              let bar = frames["toolbar"], bar.height >= 44, bar.width > 0,
              let panel = frames["panel"], tolerance.contains(panel), panel.insetBy(dx: -1, dy: -1).contains(bar),
              (frames["sender"] != nil) == (mode != .view),
              (frames["quickInput"] != nil) == (mode != .view),
              (frames["more"] != nil) == mode.displays,
              (frames["pointingMode"] != nil) == (mode == .desktop),
              (frames["directStart"] != nil) == (mode != .view),
              frames["rate"] == nil,
              (frames["zoom"] != nil) == mode.displays,
              (frames["pad"] != nil) == wantsPad, (frames["keyboard"] != nil) == permitsKeys,
              frames["ambiguousKeyboard"] == nil, frames["unexpectedFocus"] == nil else { throw error }
        if let tag = frames["pointingMode"] {
            guard tolerance.contains(tag), bar.insetBy(dx: -1, dy: -1).contains(tag),
                  tag.width >= 43, tag.height >= 43,
                  let actions = frames["actions"], actions.width >= 43, actions.height >= 43,
                  !tag.insetBy(dx: 1, dy: 1).intersects(actions) else { throw error }
        }
        if let pad = frames["pad"] {
            guard tolerance.contains(pad), pad.width >= 248, !panel.intersects(pad) else { throw error }
        }
        if let quick = frames["quickInput"] {
            guard tolerance.contains(quick), quick.width >= 43, quick.height >= 43,
                  ["toolbar", "sender", "pad", "keyboard", "fullPadStart", "shortcuts"].allSatisfy({
                      frames[$0]?.intersects(quick.insetBy(dx: 1, dy: 1)) != true
                  }) else { throw error }
        }
        if let sender = frames["sender"] {
            guard tolerance.contains(sender), !bar.intersects(sender), sender.height >= 24,
                  let direct = frames["directStart"], direct.width >= 43, direct.height >= 43,
                  sender.insetBy(dx: -1, dy: -1).contains(direct) else { throw error }
        }
        if let keyboard = frames["keyboard"] {
            guard tolerance.contains(keyboard), keyboard.width >= 43, !bar.intersects(keyboard),
                  !(frames["sender"]?.intersects(keyboard) ?? true) else { throw error }
        }
        let old = remote.inputGeneration
        let previous = remote.routedInput
        guard (frames["fullPadStart"] != nil) == permitsKeys,
              remote.beginFullPad(generation: old) == permitsKeys else { throw error }
        if permitsKeys {
            guard let start = frames["fullPadStart"], tolerance.contains(start), start.height >= 43, start.width >= 43,
                  ["zoom", "keyboard", "sender", "toolbar"].allSatisfy({ frames[$0]?.intersects(start) != true })
            else { throw error }
            let key = remote.inputGeneration
            let send = remote.routedPadInput
            RunLoop.current.run(until: Date().addingTimeInterval(0.08))
            root.layoutIfNeeded()
            canvases.removeAll()
            frames.removeAll()
            collect(root)
            guard key != old, remote.usingFullPad, !remote.canInput, !remote.canOpenFiles,
                  remote.beginActions() == nil, !remote.beginDirectTyping(generation: key),
                  !remote.beginZoom(generation: key), !remote.beginFullPad(generation: key),
                  !remote.canChangeDisplayRate, !remote.canExchangeClipboard,
                  let exit = frames["fullPadEnd"], tolerance.contains(exit), exit.width >= 43, exit.height >= 43,
                  let canvas = canvases.first, canvases.count == 1, canvas.relativeTouches,
                  canvas.convert(canvas.bounds, to: root) == bounds,
                  (canvas.gestureRecognizers?.count ?? 0) == (mode == .desktop ? 3 : 0),
                  root.hitTest(CGPoint(x: 24, y: size.height - 26), with: nil) === canvas,
                  frames["pad"] == nil, frames["keyboard"] == nil, frames["sender"] == nil
            else { throw Failure(detail: "Full-screen trackpad layout \(size) \(frames)") }
            sink.edits = []
            previous(.button(1, true))
            remote.routedInput(.button(3, true))
            send(.key(65, true))
            send(.text("blocked"))
            send(.relative(3, 7))
            send(.button(3, true))
            send(.button(3, false))
            send(.scroll(-120, 0))
            send(.move(21, 31))
            remote.endFullPad(generation: old)
            guard remote.usingFullPad else { throw Failure(detail: "Stale pad exit") }
            remote.endFullPad(generation: key)
            send(.button(1, true))
            guard !remote.usingFullPad, !remote.beginFullPad(generation: old),
                  remote.beginFullPad(generation: remote.inputGeneration) else { throw error }
            let active = remote.routedPadInput
            remote.sceneActivity(false)
            remote.sceneActivity(true)
            active(.relative(2, 4))
            let x = (remote.frame?.image.width ?? 1) - 1
            let expected: [PCInput] = mode == .desktop ?
                [.move(x, 7), .click(x, 7, 3, true), .click(x, 7, 3, false),
                 .scrollAt(x: x, y: 7, vertical: -120, horizontal: 0), .move(21, 31)] :
                [.relative(3, 7), .button(3, true), .button(3, false), .scroll(-120, 0)]
            guard !remote.usingFullPad, remote.canInput, sink.edits == expected
            else { throw Failure(detail: "Full-screen trackpad routing") }
            sink.edits = nil
        }
        let priorMenu = remote.inputGeneration
        guard remote.beginShortcuts(generation: priorMenu) == permitsKeys else { throw error }
        if permitsKeys {
            let key = remote.inputGeneration
            let numPlus = SavedShortcut(target: .windows, keys: [62, 69])
            sink.edits = []
            previous(.button(1, true))
            guard key != priorMenu, remote.showingShortcuts, !remote.canInput, !remote.canOpenFiles,
                  !remote.beginZoom(generation: key), remote.beginActions() == nil,
                  remote.prepareBatch(generation: key) == nil, !remote.beginFullPad(generation: key),
                  !remote.beginDirectTyping(generation: key),
                  !remote.sendShortcut([91, 67], generation: priorMenu),
                  !remote.sendShortcut([91, 91], generation: key),
                  !remote.sendShortcut([], generation: key), !remote.sendShortcut([300], generation: key),
                  remote.sendShortcut([91, 67], generation: key),
                  !remote.sendSavedShortcut(numPlus, generation: priorMenu),
                  !remote.sendSavedShortcut(SavedShortcut(target: .mac, keys: [62, 69]), generation: key),
                  remote.sendSavedShortcut(numPlus, generation: key) else { throw error }
            RunLoop.current.run(until: Date().addingTimeInterval(0.08))
            root.layoutIfNeeded()
            frames.removeAll()
            canvases.removeAll()
            collect(root)
            guard let close = frames["shortcutClose"], tolerance.contains(close), close.height >= 43,
                  let copy = frames["shortcut.copy"], tolerance.contains(copy), copy.height >= 43,
                  !copy.intersects(close), ["quickInput", "keyboard", "sender", "pad", "toolbar"].allSatisfy({
                      frames[$0] == nil
                  }), canvases.isEmpty else { throw Failure(detail: "Shortcut panel \(size) \(frames)") }
            if let shelf = frames["shortcut.shelf"] {
                guard tolerance.contains(shelf), shelf.height >= 43, shelf.maxY <= copy.minY,
                      let paste = frames["shortcut.paste"], tolerance.contains(paste), paste.height >= 43 else {
                    throw Failure(detail: "Compact shortcut shelf obscured remote actions at \(size)")
                }
            }
            remote.endShortcuts(generation: priorMenu)
            guard remote.showingShortcuts else { throw error }
            remote.endShortcuts(generation: key)
            guard !remote.showingShortcuts, remote.canInput,
                  !remote.sendShortcut([91, 67], generation: key),
                  !remote.sendShortcut([91, 67], generation: remote.inputGeneration),
                  !remote.sendSavedShortcut(numPlus, generation: key),
                  !remote.sendSavedShortcut(numPlus, generation: remote.inputGeneration),
                  sink.edits == PCKeys.chord([91, 67]) + PCKeys.chord([0x19d, 0x14e]) else { throw error }
            sink.edits = nil
        }
        let inputMenu = remote.inputGeneration
        guard (remote.prepareBatch(generation: inputMenu) != nil) == (mode != .view),
              remote.beginActions(at: .voice, generation: inputMenu) == nil else {
            throw Failure(detail: "Inactive or outdated input shortcut was accepted")
        }
        if mode == .desktop {
            guard let token = remote.beginActions(at: .clipboard, generation: remote.inputGeneration),
                  remote.actionPage == .clipboard, remote.prepareBatch(generation: remote.inputGeneration) == nil
            else { throw Failure(detail: "Clipboard shortcut did not isolate the editor") }
            remote.endActions(token: token)
        } else if remote.beginActions(at: .clipboard) != nil {
            throw Failure(detail: "Clipboard shortcut opened outside a desktop session")
        }
        if mode != .view {
            guard let token = remote.beginActions(at: .voice, generation: remote.inputGeneration),
                  remote.actionPage == .voice, remote.beginDirectTyping(generation: remote.inputGeneration) == false
            else { throw Failure(detail: "Voice shortcut was not isolated") }
            remote.endActions(token: token)
        }
        guard remote.actionPage == .recipes else { throw Failure(detail: "Stale editor page") }
        let initial = remote.inputGeneration
        let touch = remote.routedInput
        guard remote.beginDirectTyping(generation: initial) == (mode != .view) else {
            throw Failure(detail: "Direct keyboard offered in wrong mode")
        }
        if mode != .view {
            let key = remote.inputGeneration
            RunLoop.current.run(until: Date().addingTimeInterval(0.07))
            root.layoutIfNeeded()
            frames.removeAll()
            canvases.removeAll()
            collect(root)
            guard let panel = frames["directPanel"], tolerance.contains(panel),
                  let field = frames["directField"], let finish = frames["directFinish"],
                  field.height >= 43, field.width >= (mode == .desktop ? 44 : 124),
                  finish.width >= 43, finish.height >= 43,
                  fields.count == 1, fields.first?.rightView == nil, fields.first?.inputAccessoryView == nil,
                  mode == .text || (frames["virtualKeyboard"]?.width == 44 && frames["directShortcuts"]?.width == 44),
                  panel.height == DirectTypingPanel.height,
                  panel.contains(field), panel.contains(finish), !field.intersects(finish),
                  frames["keyboard"] == nil, frames["pad"] == nil, frames["sender"] == nil,
                  canvases.count == (mode == .desktop && production ? 1 : 0)
            else { throw Failure(detail: "Direct keyboard layout \(size) \(frames)") }
            if let canvas = canvases.first {
                let box = canvas.convert(canvas.bounds, to: root)
                guard canvas.relativeTouches, abs(box.maxY - panel.minY) <= 1,
                      root.hitTest(CGPoint(x: box.midX, y: box.midY), with: nil) === canvas else {
                    throw Failure(detail: "Pointer or picture occluded by direct keyboard")
                }
            }
            guard key != initial, remote.typingDirectly, !remote.canInput, !remote.canOpenFiles,
                  !remote.canChangeDisplayRate, !remote.canExchangeClipboard, remote.beginActions() == nil,
                  !remote.beginZoom(generation: key), !remote.beginDirectTyping(generation: key),
                  try !remote.sendDraft("draft", generation: key),
                  try !remote.sendDirect(.commit("stale"), generation: initial) else {
                throw Failure(detail: "Input isolation")
            }
            touch(.click(9, 9, 1, true))
            remote.routedInput(.button(1, true))
            sink.edits = []
            guard try remote.sendDirect(.commit("中文🙂"), generation: key),
                  try remote.sendDirect(.key(.enter), generation: key) else { throw Failure(detail: "Direct input grant") }
            if mode == .text {
                for action in RemoteEditingKey.allCases where action != .enter {
                    do {
                        _ = try remote.sendDirect(.key(action), generation: key)
                        throw Failure(detail: "Editing key accepted in text-only mode")
                    } catch ActionRecipe.Failure.textOnly {}
                }
                guard sink.edits == [.text("中文🙂"), .text("\n")] else { throw Failure(detail: "Text-only packets") }
            } else {
                guard try remote.sendDirect(.key(.backward), generation: key),
                      sink.edits == [.text("中文🙂"), .key(13, true), .key(13, false), .key(8, true), .key(8, false)]
                else { throw Failure(detail: "Direct typing packets") }
                for target in ["windows", "macos"] {
                    remote.features = try PCFeatures(platform: target, capabilities: ["input", "input-v1"],
                                                     splitMode: mode.displays ? mode : nil)
                    let m = target == "macos" ? 91 : 17
                    let codes = [[m, 67], [m, 86], [27], [9], [m, 90], [37], [39], [38], [40],
                                 [m, 65], [m, 88], [m, 83], [8], [46], [13],
                                 [m == 91 ? 91 : 18, 9], [91, m == 91 ? 32 : 68]]
                    sink.edits = []
                    for action in RemoteEditingKey.allCases where mode != .desktop || action != .paste {
                        guard try remote.sendDirect(.key(action), generation: key) else {
                            throw Failure(detail: "Direct editing key rejected")
                        }
                    }
                    let direct = mode == .desktop ? codes.filter { $0 != [m, 86] } : codes
                    guard sink.edits == direct.flatMap(PCKeys.chord) else {
                        throw Failure(detail: "Incorrect editing sequence for " + target)
                    }
                }
            }
            sink.edits = nil
            do {
                _ = try remote.sendDirect(.commit(String(repeating: "中", count: 5462)), generation: key)
                throw Failure(detail: "Oversize edit accepted")
            } catch ActionRecipe.Failure.textTooLong {}
            remote.endDirectTyping(generation: initial)
            guard remote.typingDirectly else { throw Failure(detail: "Stale exit") }
            remote.endDirectTyping(generation: key)
            guard !remote.typingDirectly, remote.canInput,
                  try !remote.sendDirect(.commit("late"), generation: key),
                  try !remote.sendDirect(.key(.paste), generation: key),
                  remote.beginDirectTyping(generation: remote.inputGeneration)
            else { throw Failure(detail: "Keyboard did not release input") }
            let second = remote.inputGeneration
            remote.sceneActivity(false)
            remote.sceneActivity(true)
            guard !remote.typingDirectly, try !remote.sendDirect(.commit("late"), generation: second),
                  try !remote.sendDirect(.key(.save), generation: second) else {
                throw Failure(detail: "Delayed keyboard after scene change")
            }
            RunLoop.current.run(until: Date().addingTimeInterval(0.07))
            root.layoutIfNeeded()
            frames.removeAll()
            collect(root)
        }
        if mode.displays {
            guard let tool = frames["zoom"], tolerance.contains(tool), tool.width >= 43, tool.height >= 43,
                  !bar.intersects(tool), frames["keyboard"]?.intersects(tool) != true,
                  frames["sender"]?.intersects(tool) != true, remote.beginZoom(generation: remote.inputGeneration)
            else { throw error }
            RunLoop.current.run(until: Date().addingTimeInterval(0.08))
            root.layoutIfNeeded()
            frames.removeAll()
            canvases.removeAll()
            collect(root)
            guard let editor = frames["zoomPanel"], tolerance.contains(editor), editor.height >= 50,
                  (frames["zoomCursor"] != nil) == (mode == .desktop),
                  frames["keyboard"] == nil, frames["pad"] == nil, canvases.isEmpty else {
                throw Failure(detail: "Zoom tools outside the current window: " + String(describing: frames))
            }
        }
    }
}
