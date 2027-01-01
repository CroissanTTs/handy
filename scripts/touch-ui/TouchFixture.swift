@testable import OfficeDisplayCore
import SwiftUI

/// Simulator-only fixture. Exercise the app's actual touch view, with a counter in place of a session.
@main
struct TouchFixture: App {
    @Environment(\.scenePhase) private var appPhase

    private static let directory: UserDefaults = {
        let prefs = UserDefaults(suiteName: "HandyDirectoryFixture")!
        prefs.set(["home.invalid", "studio.invalid"], forKey: "devices")
        prefs.set("home.invalid", forKey: "preferredHost")
        if CommandLine.arguments.contains("--reset-appearance") {
            UserDefaults.standard.removeObject(forKey: "handy.mobile.appearance")
        }
        if CommandLine.arguments.contains("--hide-hardware") {
            UserDefaults.standard.removeObject(forKey: "handy.mobile.showHardware")
        }
        return prefs
    }()

    init() {
        if CommandLine.arguments.contains("--fresh-buttons") {
            UserDefaults.standard.removeObject(forKey: "handy.shortcutButtons.v1")
        }
        if CommandLine.arguments.contains("--empty-buttons") {
            UserDefaults.standard.set(Data("[]".utf8), forKey: "handy.shortcutButtons.v1")
        }
        if CommandLine.arguments.contains("--sample-shortcuts") {
            // Interleaved storage catches sorting the global array by platform-local indices.
            let items = [
                SavedShortcut(target: .windows, keys: [59, 8]),
                SavedShortcut(target: .mac, keys: [55, 9]),
                SavedShortcut(target: .windows, name: "我的搜索", keys: [59, 3]),
                SavedShortcut(target: .mac, keys: [54, 8]),
                SavedShortcut(target: .windows, keys: [59, 9])
            ]
            UserDefaults.standard.set(try! JSONEncoder().encode(items), forKey: "handy.shortcutButtons.v1")
        }
    }

    private static let samples = ["home.invalid", "studio.invalid"].enumerated().map { index, host in
        TabletComputer(row: ComputerRow(host: host, preferred: index == 0, saved: true, nearby: index == 1),
                       profile: PCDeviceProfile(name: index == 0 ? "Home" : "Studio Workstation",
                                                alias: nil, pending: false, denied: false, share: false, mutual: false),
                       look: PCDeviceLook(index == 0 ? .mini : .tower), lastSession: nil)
    }

    var body: some Scene {
        MobileWindowGroup(phase: appPhase) {
            if CommandLine.arguments.contains("--directory") {
                Home(preferences: Self.directory).environment(\.tabletSamples, Self.samples)
                    .overlay { IdleTimerProbe() }
            } else if CommandLine.arguments.contains("--session-picker") {
                SessionPickerFixture()
            } else if CommandLine.arguments.contains("--setup") {
                Home()
            } else if CommandLine.arguments.contains("--files") {
                LocalFilePage()
            } else if CommandLine.arguments.contains("--rates") {
                let mode: PCMode = CommandLine.arguments.contains("--controller") ? .control : .desktop
                let display = CommandLine.arguments.contains("--view") ? PCMode.view : mode
                RateFixture(mode: CommandLine.arguments.contains("--text") ? .text : display)
                    .modifier(DragObserver())
                    .overlay { IdleTimerProbe() }
            } else if CommandLine.arguments.contains("--rotation") {
                RotationFixture().modifier(DragObserver())
            } else {
                TouchCounters().modifier(DragObserver())
            }
        }
    }
}

/// Sample UIKit after each real scene transition, including states hidden from XCTest.
private struct IdleTimerProbe: View {
    @Environment(\.scenePhase) private var phase
    @State private var current = "pending"
    @State private var covered = "-"
    @State private var background = "-"

    var body: some View {
        if CommandLine.arguments.contains("--idle-timer") {
            Text(verbatim: "\(current)/\(covered)/\(background)")
                .accessibilityIdentifier("fixture.idleTimer")
                .allowsHitTesting(false)
                .onAppear { sample(phase) }
                .onChange(of: phase, perform: sample)
        }
    }

    private func sample(_ next: ScenePhase) {
        DispatchQueue.main.async {
            let value = UIApplication.shared.isIdleTimerDisabled ? "held" : "system"
            current = next == .active ? value : "away"
            if next == .inactive { covered = value }
            if next == .background { background = value }
        }
    }
}

/// Anchor the production popover at the corner, with local links only.
@MainActor
private struct SessionPickerFixture: View {
    @State private var open = false
    @StateObject private var workspace: ControllerWorkspace = {
        let defaults = UserDefaults(suiteName: "Handy.Touch.Picker")!
        let desk = ControllerWorkspace(initial: Remote(preferences: defaults))
        let count = CommandLine.arguments.contains("--six-tabs") ? 6 :
            (CommandLine.arguments.contains("--three-tabs") ? 3 : 2)
        for index in 0..<count {
            let remote = desk.current.remote
            remote.attachFixture(TouchInputRecorder(), host: "device\(index).invalid")
            remote.mode = .desktop
            remote.features = try? PCFeatures(platform: "windows", capabilities: ["input", "display-pause-v1"])
            remote.busy = true
            remote.ready = true
            desk.showDevices()
        }
        if let first = desk.tabs.first { desk.select(first.id) }
        return desk
    }()

    var body: some View {
        Button { open = true } label: {
            Label("切换电脑", systemImage: "rectangle.on.rectangle")
                .labelStyle(.iconOnly).frame(width: 56, height: 48)
        }
        .accessibilityIdentifier("desktop.sessions")
        .popover(isPresented: $open) {
            TabletSessionPicker(workspace: workspace) { open = false }
        }
        .padding(.leading, 60).padding(.top, 10)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }
}

/// Count requests at the haptic call site, after attachment and after removal.
/// Expose only synthetic state. No haptics or remote connection in this app.
private struct DragObserver: ViewModifier {
    @State private var starts = 0
    @State private var ends = 0

    func body(content: Content) -> some View {
        content.overlay(alignment: .bottom) {
            if starts > 0 {
                Text(verbatim: "\(starts)/\(ends)").accessibilityIdentifier("fixture.dragBadge")
                    .allowsHitTesting(false)
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: Notification.Name("HandyTestDragImpact"))) { note in
            guard let badge = note.object as? UILabel, let window = badge.window, badge.superview === window,
                  badge.text == "拖拽中", badge.center.y < window.bounds.midY,
                  abs(badge.center.x - window.bounds.midX) <= 1, !badge.isUserInteractionEnabled else { return }
            starts += 1
        }
        .onReceive(NotificationCenter.default.publisher(for: Notification.Name("HandyTestDragEnd"))) { note in
            guard let badge = note.object as? UILabel, badge.superview == nil else { return }
            ends += 1
        }
    }
}

private struct LocalFilePage: View {
    @State private var target = FileTarget(address: "合成测试电脑", client: FileFixture())

    var body: some View { FileBrowser(target: target) }
}

/// A synthetic frame change while a finger is down exercises the actual UIView adapter.
private struct RotationFixture: View {
    @State private var swapped = false
    @State private var downs = 0
    @State private var ups = 0
    @State private var cancelled = 0
    @State private var staleMoves = 0
    @State private var x = 0
    @State private var y = 0
    private let windowed = CommandLine.arguments.contains("--windowed")
    @State private var landscape = false

    var body: some View {
        VStack {
            if windowed {
                Button("Resize test viewport") { landscape.toggle() }.accessibilityIdentifier("resizeViewport")
            } else if #available(iOS 16, *), UIDevice.current.userInterfaceIdiom == .pad {
                Button("Rotate test window") {
                    let scene = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
                        .first { $0.activationState == .foregroundActive }
                    let bounds = scene?.coordinateSpace.bounds ?? .zero
                    scene?.requestGeometryUpdate(.iOS(interfaceOrientations:
                        bounds.width > bounds.height ? .portrait : .landscapeRight))
                }.accessibilityIdentifier("rotateWindow")
            }
            Text("D\(downs) U\(ups) C\(cancelled) M\(staleMoves)")
                .accessibilityIdentifier("contacts")
            Text("\(x) \(y)").accessibilityIdentifier("pixel")
            let width = swapped ? 400 : 800, height = swapped ? 800 : 400
            GeometryReader { area in
                let w = area.size.width, h = area.size.height
                let aspect: CGFloat = landscape ? 1.6 : 0.7
                ZStack {
                    OfficeDisplaySurface(width: width, height: height) {
                        Color.teal.accessibilityElement(children: .ignore)
                            .accessibilityLabel("Picture")
                            .accessibilityIdentifier("rotationPicture")
                    }
                    MobileTouchSurface(surface: .desktop(width: width, height: height)) { event in
                        // A release can occur inside updateUIView. Publish counters after the layout pass.
                        DispatchQueue.main.async { record(event) }
                    }
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel("Rotation surface")
                    .accessibilityIdentifier("rotationSurface")
                }
                .frame(width: windowed ? min(w, h * aspect) : w, height: windowed ? min(h, w / aspect) : h)
                .position(x: w / 2, y: h / 2)
            }
        }
    }

    private func record(_ event: PCInput) {
        switch event {
        case .click(let px, let py, _, true):
            downs += 1
            x = px
            y = py
        case .move:
            if cancelled > 0 { staleMoves += 1 }
            swapped = true
        case .click(_, _, _, false): ups += 1
        case .button(_, false): cancelled += 1
        default: break
        }
    }
}

@MainActor
private final class TouchInputRecorder: DesktopInputLink, ObservableObject {
    @Published var accepted = false
    @Published var direct = false
    @Published var pointerEvents = 0
    @Published private(set) var copied = false
    @Published private(set) var pasted = false
    var writes = 0
    private var shortcut: [PCInput] = []
    func input(_ value: PCInput) {
        if CommandLine.arguments.contains("--portrait-keys") || CommandLine.arguments.contains("--tablet-keys"),
           case .key = value {
            let modifier = CommandLine.arguments.contains("--mac-peer") ? 91 : 17
            shortcut.append(value)
            let scan = modifier == 91 ? 91 : 0x11d
            copied = shortcut == PCKeys.chord([modifier, 67]) || shortcut == PCKeys.chord([scan, 0x12e])
            pasted = writes == 1 && shortcut == [.key(modifier, true), .key(86, true), .key(86, false), .key(modifier, false)]
        } else if case .text(let draft) = value {
            copied = false // The receipt describes the latest action, including a key followed by text.
            accepted = draft == "Handy"
            direct = draft == "x"
        } else { pointerEvents += 1 }
    }
    func releaseInputs() {}
    @Published var strategy: PCStrategy?
    func requestDisplayStrategy(_ value: PCStrategy) -> Bool {
        strategy = value
        return true
    }
    @Published var requested: PCDisplayRate?
    @Published var resolution: PCDisplayResolution?
    func requestDisplayResolution(_ value: PCDisplayResolution) -> Bool {
        resolution = value
        return true
    }
    func requestDisplayRate(_ value: PCDisplayRate) -> Bool {
        requested = value
        return true
    }
    func resumeInput() {}
    private var parked = false
    @Published var returns = 0
    private var coveredAt: TimeInterval?
    @Published private(set) var coveredSeconds: TimeInterval = 0
    @Published private(set) var overlayCount = 0
    func setSystemOverlay(_ covered: Bool) {
        guard CommandLine.arguments.contains("--notification-center") else { return }
        if covered {
            coveredAt = ProcessInfo.processInfo.systemUptime
        } else if let start = coveredAt {
            coveredSeconds = ProcessInfo.processInfo.systemUptime - start
            overlayCount += 1
            coveredAt = nil
        }
    }
    func enterBackground() { parked = true }
    func enterForeground() {
        if parked { returns += 1 }
        parked = false
    }
    func stop() { parked = false; returns = -1 }
}

/// No connection or device lookup. Supply the production desktop with synthetic counters.
private struct RateFixture: View {
    let mode: PCMode
    @StateObject private var remote: Remote = {
        let defaults = UserDefaults(suiteName: "Handy.Touch.Fixture")!
        defaults.removeObject(forKey: "mobilePointing")
        if CommandLine.arguments.contains("--keyboard-touch") {
            defaults.set(true, forKey: MobileInputPreferences.keyboardTouch)
        } else {
            defaults.removeObject(forKey: MobileInputPreferences.keyboardTouch)
        }
        return Remote(preferences: defaults)
    }()
    @StateObject private var sink = TouchInputRecorder()
    @State private var workspace: ControllerWorkspace?
    @State private var holds = 0
    private let resize = CommandLine.arguments.contains("--input-sizes")
    private let shortWindow = CommandLine.arguments.contains("--short-toolbar")
    private let portrait = CommandLine.arguments.contains("--portrait-keys")
    // Keep a split-view-sized desktop while the enclosing iPad rotates.
    private let compact = CommandLine.arguments.contains("--compact")
    @State private var narrow = true

    private var desktop: some View {
        Desktop(remote: remote)
            .environment(\.handySessions, workspace)
            .frame(width: portrait ? 320 : nil, height: portrait ? 568 : nil)
            .frame(maxWidth: shortWindow ? 650 : (compact ? 690 : nil), maxHeight: shortWindow ? 320 : nil)
            .frame(width: resize && narrow ? 320 : nil, height: resize && narrow ? 216 : nil)
            .frame(maxWidth: resize ? .infinity : nil, maxHeight: resize ? .infinity : nil)
            .overlay(alignment: .top) {
                if resize {
                    // Keep the test switch outside the moving viewport and clear of iPad window controls.
                    Button { narrow.toggle() } label: {
                        Text("Resize").frame(minWidth: 90, minHeight: 44).contentShape(Rectangle())
                    }
                    .accessibilityIdentifier("fixture.resize")
                    .accessibilityValue(narrow ? "narrow" : "wide")
                    .padding(.top, 12)
                }
            }
    }

    var body: some View {
        desktop.overlay(alignment: .bottomTrailing) {
            if holds > 0 {
                Text(verbatim: "\(holds)").accessibilityIdentifier("fixture.holds").allowsHitTesting(false)
            }
        }.onReceive(NotificationCenter.default.publisher(for: Notification.Name("HandyTestHold"))) { note in
            // Only count requests that reached a visible two-ring overlay.
            guard let canvas = note.object as? TouchCanvas, canvas.window != nil,
                  let cue = canvas.layer.sublayers?.first(where: { $0.name == "holdFeedback" }),
                  cue.sublayers?.count == 2, !cue.isHidden else { return }
            holds += 1
        }.overlay(alignment: .bottomLeading) {
            if sink.pointerEvents > 0 {
                Text(verbatim: "\(sink.pointerEvents)").accessibilityIdentifier("fixture.events").allowsHitTesting(false)
            } else if sink.pasted {
                Text("OK").accessibilityIdentifier("fixture.pasteShortcut").allowsHitTesting(false)
            } else if let resolution = sink.resolution, let target = resolution.pixels {
                Text(verbatim: "\(target.width)x\(target.height)").accessibilityIdentifier("fixture.resolution")
                    .allowsHitTesting(false)
            } else if sink.copied {
                Text("OK").accessibilityIdentifier("fixture.copyShortcut").allowsHitTesting(false)
            } else if let requested = sink.requested {
                Text(verbatim: "\(requested.rawValue)").accessibilityIdentifier("fixture.rate").allowsHitTesting(false)
            } else if let strategy = sink.strategy {
                Text(verbatim: strategy.rawValue).accessibilityIdentifier("fixture.strategy").allowsHitTesting(false)
            } else if sink.direct {
                Text("OK").accessibilityIdentifier("fixture.directAccepted").allowsHitTesting(false)
            } else if sink.accepted {
                Text("OK").accessibilityIdentifier("fixture.textAccepted").allowsHitTesting(false)
            }
        }.onAppear {
            let notifications = CommandLine.arguments.contains("--notification-center")
            if notifications {
                remote.attachPairedFixture(sink, host: "192.0.2.26", pin: String(repeating: "26", count: 32))
            } else {
                remote.attachFixture(sink)
            }
            remote.floatingControls = !CommandLine.arguments.contains("--top-tools")
            if CommandLine.arguments.contains("--tablet-keys") {
                workspace = ControllerWorkspace(initial: remote)
                if !CommandLine.arguments.contains("--keep-buttons") && !CommandLine.arguments.contains("--fresh-buttons") {
                    UserDefaults.standard.set(Data("[]".utf8), forKey: "handy.shortcutButtons.v1")
                }
            }
            let controller = !mode.displays
            remote.mode = mode
            let mac = controller || CommandLine.arguments.contains("--mac-peer")
            var capabilities = controller ? ["input"] : ["input", "files-v1", "reconfigure", "h264"]
            if notifications { capabilities.append("display-pause-v1") }
            if !mac && !controller { capabilities += ["display-mode", "viewport"] }
            if CommandLine.arguments.contains("--local-paste") {
                capabilities.append("clipboard-v1")
                remote.testClipboardRead = { "Handy🙂" }
                remote.testClipboardWrite = { [weak sink] value in
                    guard value.text == "Handy🙂" else { throw PCClipboardError.content }
                    sink?.writes += 1
                }
            }
            remote.features = try? PCFeatures(platform: mac ? "macos" : "windows", capabilities: capabilities)
            var m = PCMetrics()
            m.received = 260000
            m.sent = 400
            m.rates = PCSessionRates(interval: 1.25, receivedBytes: 250000, sentBytes: 150,
                                     mediaBytes: controller ? 0 : 240000, decodedFrames: controller ? 0 : 5,
                                     acceptedFrames: controller ? 0 : 2)
            if !controller {
                m.requestedRate = .kbps2048
                remote.displayRate = .kbps2048
                m.codec = "JPEG"
                m.frames = 5
                var p = PCPresentation()
                for n in 1...5 { try? p.decoded(UInt32(n), at: Double(n)) }
                _ = p.accept(1, at: 1.125)
                _ = p.accept(5, at: 5.125)
                m.presentation = p.stats
                let image = UIGraphicsImageRenderer(size: CGSize(width: 128, height: 64)).image { context in
                    UIColor.darkGray.setFill()
                    context.fill(CGRect(x: 0, y: 0, width: 128, height: 64))
                }
                if let cgImage = image.cgImage {
                    remote.frame = PCFrame(sequence: 5, image: cgImage, x: 0, y: 0, visible: true)
                }
            }
            remote.metrics = m
            remote.ready = true
        }
        .modifier(MobileSessionLifecycle(remote: remote))
        .overlay(alignment: .bottomTrailing) {
            if sink.returns != 0 {
                Text(verbatim: "\(sink.returns)").accessibilityIdentifier("fixture.returns").allowsHitTesting(false)
            } else if CommandLine.arguments.contains("--notification-center") {
                HStack {
                    Text(verbatim: "\(sink.overlayCount)").accessibilityIdentifier("fixture.overlayCount")
                    Text(verbatim: "\(Int(sink.coveredSeconds * 1000))").accessibilityIdentifier("fixture.overlayMS")
                }.allowsHitTesting(false)
            }
        }
    }
}

private struct TouchCounters: View {
    @State private var downs = 0
    @State private var ups = 0
    @State private var wheels = 0
    @State private var dragged = false
    @State private var moved = false

    var body: some View {
        VStack(spacing: 12) {
            Text("D\(downs) U\(ups) W\(wheels) drag\(dragged ? 1 : 0) move\(moved ? 1 : 0)")
                .accessibilityIdentifier("summary")
            MobileTouchSurface(surface: .desktop(width: 800, height: 400), send: record)
                .frame(width: 300, height: 240)
                .background { Color.teal.frame(height: 150) }
                .background(.black)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("Desktop")
                .accessibilityIdentifier("desktop")
            Text("Trackpad")
                .frame(width: 300, height: 150)
                .background(.thinMaterial)
                .overlay { MobileTouchSurface(surface: .trackpad, send: record) }
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("Trackpad")
                .accessibilityIdentifier("pad")
        }
    }

    private func record(_ value: PCInput) {
        switch value {
        case .click(_, _, _, true), .button(_, true): downs += 1
        case .click(_, _, _, false), .button(_, false): ups += 1
        case .scrollAt, .scroll: wheels += 1
        case .move: dragged = true
        case .relative: moved = true
        default: break
        }
    }
}
