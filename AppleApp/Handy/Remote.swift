import CryptoKit
import Combine
import SwiftUI
import OfficeDisplayCore
#if os(macOS)
import AppKit
#else
import UIKit
#endif

protocol ClientDeviceStore {
    static func read(_ account: String) throws -> Data?
    static func identity() throws -> Curve25519.Signing.PrivateKey
    static func pin(_ address: String) throws -> String?
    static func remember(_ address: String, fingerprint: String) throws
    static func forget(_ address: String) throws
    static func probeCredentials(_ address: String) throws -> (pin: String, key: Data)?
}

extension ClientDeviceStore {
    static func probeCredentials(_ address: String) throws -> (pin: String, key: Data)? {
        guard let pin = try pin(address), let key = try read("ed25519") else { return nil }
        return (pin, key)
    }
}

extension Devices: ClientDeviceStore {}

@MainActor
protocol DesktopInputLink: AnyObject {
    func input(_ value: PCInput)
    func requestDisplayRate(_ value: PCDisplayRate) -> Bool
    func requestDisplayStrategy(_ value: PCStrategy) -> Bool
    func requestDisplayResolution(_ value: PCDisplayResolution) -> Bool
    func releaseInputs()
    func resumeInput()
    func enterBackground()
    func enterForeground()
    func stop()
}

extension PCConnection: DesktopInputLink {}

enum RemoteActionPage { case recipes, voice, clipboard }

#if os(iOS)
/// The system IME owns a direct input interval. This is the local desktop
/// surface that remains when the IME is absent.
enum KeyboardDock {
    case hidden, bar, collapsed, computer, editing, appearance
    var localEditor: Bool { self == .editing || self == .appearance }
    var showsComputer: Bool { self == .computer || self == .appearance }
}

enum MobileInputPreferences {
    static let keyboardTouch = "handy.mobile.keyboardTouch"
}

enum MobilePointing: String, CaseIterable {
    case mouse, direct

    var title: String {
        switch self {
        case .mouse: return "使用鼠标"
        case .direct: return "使用触控"
        }
    }
}
#endif

/// Pure per-window state. The editor receives a short-lived capability for this
/// focus interval only. It never looks up a global "current" remote.
struct RemoteInputContext {
    private(set) var generation = UUID()
    private(set) var actionToken: UUID?
    private(set) var actionPage = RemoteActionPage.recipes
    private(set) var directMode: PCMode?
    private(set) var shortcutMode: PCMode?
    private(set) var fullPad = false

    mutating func beginShortcuts(mode: PCMode) {
        reset()
        shortcutMode = mode
    }

    mutating func beginFullPad() {
        reset()
        fullPad = true
    }

    mutating func reset(directMode: PCMode? = nil) {
        generation = UUID()
        actionToken = nil
        actionPage = .recipes
        self.directMode = directMode
        shortcutMode = nil
        fullPad = false
    }

    mutating func beginActions(at page: RemoteActionPage = .recipes) -> UUID {
        let token = UUID()
        reset()
        actionPage = page
        actionToken = token
        return token
    }

    func draftInput(_ text: String, generation: UUID, textOnly: Bool) throws -> PCInput? {
        guard self.generation == generation, actionToken == nil else { return nil }
        return try ActionRecipe.textInput(text, textOnly: textOnly)
    }

    func permits(_ events: [PCInput], token: UUID, textOnly: Bool) -> Bool {
        guard token == actionToken, (1...32).contains(events.count) else { return false }
        var held: [Int] = []
        for event in events {
            switch event {
            case let .key(code, down):
                guard !textOnly, let key = PCKeys.macKey(code) else { return false }
                if down {
                    guard !held.contains(where: { PCKeys.macKey($0) == key }) else { return false }
                    held.append(code)
                } else if held.popLast() != code { return false }
            case let .text(text):
                guard held.isEmpty, (try? ActionRecipe.textInput(text, textOnly: textOnly)) != nil else { return false }
            default: return false
            }
        }
        return held.isEmpty
    }
}

/// Only the desktop drawing subscribes to per-frame traffic. The connection
/// form, controls and input surface depend on image dimensions, not pixels.
@MainActor
final class RemoteDisplayFrames: ObservableObject {
    private let latest = CurrentValueSubject<PCFrame?, Never>(nil)
    @Published private var canvasRevision: UInt = 0

    var updates: AnyPublisher<PCFrame?, Never> { latest.eraseToAnyPublisher() }

    #if os(iOS)
    var refresh: (sequence: UInt32, microseconds: Int)?
    var layerReading: VideoLayerRate.Reading?
    private var mouse = PCMobileCursor()
    private let pointerChanged = PassthroughSubject<Void, Never>()
    var pointerUpdates: AnyPublisher<Void, Never> { pointerChanged.eraseToAnyPublisher() }

    func routeMouse(_ event: PCInput, hover: Bool) -> PCInput? {
        let before = mouse.position
        let packet = mouse.route(event, hover: hover, at: ProcessInfo.processInfo.systemUptime)
        if before != mouse.position { pointerChanged.send() }
        return packet
    }

    func releaseMouse(reset: Bool = false) {
        let before = mouse.position
        if reset { mouse.reset() } else { mouse.release() }
        if before != mouse.position { pointerChanged.send() }
    }
    #endif

    var pointer: (x: Int, y: Int)? {
        #if os(iOS)
        return mouse.position.map { ($0.x, $0.y) }
        #else
        guard let frame, frame.visible else { return nil }
        return (frame.x, frame.y)
        #endif
    }

    fileprivate(set) var frame: PCFrame? {
        get { latest.value }
        set {
            let old = latest.value
            let resized = old?.image.width != newValue?.image.width || old?.image.height != newValue?.image.height
            #if os(iOS)
            refresh = nil
            if newValue?.isVideoPicture != true { layerReading = nil }
            let before = mouse.position
            if let frame = newValue {
                mouse.observe(width: frame.image.width, height: frame.image.height,
                              cursor: frame.visible ? .init(frame.x, frame.y) : nil,
                              at: ProcessInfo.processInfo.systemUptime)
            } else { mouse = PCMobileCursor() }
            #endif
            // SwiftUI owns the geometry. Deliver pixels and pointer movement
            // to their layers without invalidating the whole desktop.
            if resized { canvasRevision &+= 1 }
            latest.send(newValue)
            #if os(iOS)
            if resized || before != mouse.position { pointerChanged.send() }
            #endif
        }
    }
}

@MainActor
final class Remote: ObservableObject {
    struct Trial: Identifiable {
        enum Action { case hello, pair, compare }
        let id = UUID()
        let action: Action
        let host: String
        let preference: PCPathPreference
        var retryDirect = false
        var endpoint: String {
            let display = host.contains(":") ? "[\(host)]" : host
            return "\(display):\(OfficeWire.port)"
        }
    }

    struct Milestone: Identifiable {
        let id = UUID()
        let step: PCStep
        let elapsedMS: Int
    }

    @Published var address = "" {
        didSet {
            if PCDestination.validated(oldValue) != PCDestination.validated(address) {
                preferDirect = false
                retirePresentation()
                retryPairing = nil
                clearOccupancy()
                invitation = nil
                comparedHost = nil
                certificateChange = nil
                comparison.removeAll()
                #if os(macOS)
                clearComparisonSummary()
                #endif
            }
        }
    }
    @Published private(set) var invitation: PCInvitation? {
        didSet { updatePrivatePresentation() }
    }

    /// Selecting an address only edits the form. Connecting and approving are separate user actions.
    func selectComputer(_ address: String) {
        guard !busy, fileTarget == nil, let host = PCDestination.validated(address) else { return }
        self.address = host
        #if os(iOS)
        tabletDetailVisible = true
        #endif
        status = invitation == nil ? Self.initialNotice : "已填入二维码地址，请核对后连接"
    }

    #if os(macOS)
    /// A menu captures its own row. Another window can remove that row before confirmation.
    func selectSavedForManagement(_ host: String) -> Bool {
        guard !busy, fileTarget == nil, invitation == nil, certificateChange == nil else { return false }
        refreshSavedHosts()
        guard devices.contains(host) else { return false }
        selectComputer(host)
        return selectedHost == host
    }
    #endif

    func useNearby(_ host: String) {
        guard !busy, fileTarget == nil,
              let host = PCNearby.destination(host, port: Int(OfficeWire.port)) else { return }
        address = host
        invitation = nil
        #if os(iOS)
        tabletDetailVisible = true
        #endif
        status = "已填入附近电脑地址，请核对后连接"
    }

    func useSharedAddress(_ host: String) {
        guard !busy, fileTarget == nil, let host = PCDestination.validated(host), !devices.contains(host) else { return }
        invitation = nil
        address = host
        #if os(iOS)
        tabletDetailVisible = true
        #endif
        status = "已填入共享发现的地址，请核对后单独配对"
    }

    func useInvitation(_ invite: PCInvitation) {
        guard !busy, fileTarget == nil else { return }
        address = invite.host
        certificateChange = nil
        invitation = invite
        #if os(iOS)
        tabletDetailVisible = true
        #endif
        status = "已填入二维码地址，请核对后连接"
    }

    func clearInvitation() {
        guard !busy, fileTarget == nil else { return }
        invitation = nil
        status = "已取消二维码，请核对目标地址"
    }

    @Published var preferDirect = false
    var supportsDirect: Bool { PCPathPreference.supportsDirect(address) }
    private var preference: PCPathPreference { preferDirect && supportsDirect ? .preferDirect : .system }
    private var activePreference = PCPathPreference.system
    @Published var mode = PCMode.desktop {
        didSet { if oldValue != mode { clearOccupancy() } }
    }
    private var modeToRestore: PCMode?
    @Published var strategy = PCStrategy.auto
    @Published var displayRate = PCDisplayRate.kbps4096
    var displayHint: String? {
        if displayRate.rawValue < 1024 {
            return "限速低于 1024 kbps 时使用\(PCStrategy.office.title)。播放视频建议选 4096 kbps。"
        }
        if strategy == .office {
            return "\(strategy.title)适合静态文字。滚动或播放视频时，建议改用\(PCStrategy.auto.title)或视频优先。"
        }
        return nil
    }
    #if os(iOS)
    // A portrait detail belongs to its connection page, not a transient
    // SwiftUI view that disappears during approval, transfer or recovery.
    @Published var tabletDetailVisible = false

    var tabletMessage: String? {
        guard invitation == nil, certificateChange == nil, occupancy == nil,
              ![Self.initialNotice, "已断开", ""].contains(status) else { return nil }
        return status
    }

    /// Persist only explicit changes in Settings. Live rates, test fixtures
    /// and a host's automatic fallback must not rewrite the next connection.
    func setDefaultRate(_ value: PCDisplayRate) {
        displayRate = value
        preferences.set(value.rawValue, forKey: "mobile.displayRate")
    }

    func setDefaultStrategy(_ value: PCStrategy) {
        strategy = value
        preferences.set(value.rawValue, forKey: "mobile.strategy")
    }

    func setAutoReconnect(_ value: Bool) {
        autoReconnect = value
        preferences.set(value, forKey: "mobile.autoReconnect")
    }

    private func restoreDisplayDefaults() {
        let name = preferences.string(forKey: "mobile.strategy")
        strategy = name.flatMap(PCStrategy.init(rawValue:)) ?? .auto
        displayRate = PCDisplayRate(rawValue: preferences.integer(forKey: "mobile.displayRate")) ?? .kbps4096
    }

    @Published private(set) var mobilePointing = MobilePointing.mouse
    @Published private(set) var keyboardTouchEnabled = false
    private var keyboardTouchGeneration = UUID()
    @Published private(set) var mouseHover = true
    @Published var floatingControls = true
    @Published var motionResponse: PCMotionPointer.Response = .standard {
        didSet { preferences.set(motionResponse.rawValue, forKey: "mobileMotionResponse") }
    }
    @Published private(set) var touchShowsMouse = true
    var showPointer: Bool { mode != .desktop || mobilePointing == .mouse || usingFullPad || touchShowsMouse }
    @Published var pointerSize: PCMobilePointerSize = .standard {
        didSet { preferences.set(pointerSize.rawValue, forKey: "mobilePointerSize") }
    }
    #else
    let pointerSize = PCMobilePointerSize.standard
    let showPointer = true
    #endif
    @Published var autoReconnect = true
    @Published var recovery: PCRecoveryReport?
    @Published var features: PCFeatures?
    @Published private(set) var sessionDevice: SessionDevice?
    @Published private var recentIllustrations: [String: PCDeviceLook] = [:]
    #if os(iOS)
    private let historyKey = "Handy.lastSession.v1"
    @Published private(set) var lastSessions: [String: Date] = [:]

    private func saveHistory(_ history: [String: Date]) {
        if history.isEmpty { preferences.removeObject(forKey: historyKey) }
        else { preferences.set(history, forKey: historyKey) }
    }

    private func updateLastSession(_ date: Date?, for host: String) {
        guard lastSessions[host] != date else { return }
        lastSessions[host] = date
        saveHistory(lastSessions)
    }
    #endif

    func lastIllustration(_ host: String?) -> PCDeviceLook? {
        guard let host, listedHosts.contains(host), certificateChange == nil else { return nil }
        return recentIllustrations[host]
    }

    private func refreshIllustrations(hosts snapshot: [String]? = nil, updating change: (String, PCDeviceLook?)? = nil) {
        let hosts = snapshot ?? preferences.stringArray(forKey: "devices") ?? []
        let looks = PCDeviceArtwork(defaults: preferences).pairedLooks(
            for: hosts, legacyNames: preferences.data(forKey: Devices.nameDirectoryKey), updating: change)
        if looks != recentIllustrations { recentIllustrations = looks }
    }
    // Only a successful desktop in this window can opt its next controller
    // handshake into v3 hints. Never infer support from an address or an icon.
    private var knownHintHost: String?
    @Published private var inputPaused = false
    @Published private var waitingForInput = false
    @Published private var routing = RemoteInputContext()
    var inputGeneration: UUID { routing.generation }
    var actionToken: UUID? { routing.actionToken }
    var actionPage: RemoteActionPage { routing.actionPage }
    /// Page selection, application activity and file overlays are independent
    /// reasons to suspend. Clearing just one must never reactivate a hidden tab.
    private var selectedPage = true
    private var obscured = false
    private var inactiveWindow = false
    @Published private var backgrounded = false
    var isParked: Bool { backgrounded }
    var canKeepTab: Bool { busy && session != nil && !fileIntent && check == nil }

    func selectPage(_ selected: Bool) {
        #if os(iOS)
        if !selected { rememberDock(); stopMirroring() }
        #endif
        selectedPage = selected
        updateDisplayActivity()
    }

    func setObscured(_ value: Bool) {
        guard obscured != value else { return }
        #if os(iOS)
        if value { rememberDock(); stopMirroring() }
        #endif
        obscured = value
        updateDisplayActivity()
    }

    private func updateDisplayActivity() {
        let park = !selectedPage || inactiveWindow || obscured || (busy && fileTarget != nil)
        guard backgrounded != park else { return }
        backgrounded = park
        #if os(iOS)
        if !park && foreground { resumeInputRoute() }
        if park { cancelDelayedPause() }
        #endif
        if park {
            if releaseTask != nil { disconnect("已停止接管，请重新检查桌面状态") }
            clearOccupancy()
            releaseForSuspension()
            session?.enterBackground()
        } else if pending != nil {
            finishApproval()
        } else {
            #if os(macOS)
            // Settings may have changed while a different desktop was selected.
            updateDesktopClipboard()
            #endif
            session?.enterForeground()
            resumeVerifiedSession()
            #if os(iOS)
            restorePresentation()
            #endif
        }
    }

    #if os(macOS)
    weak var controllerWindow: NSWindow?
    private var foreground: Bool {
        guard !backgrounded, let window = controllerWindow else { return false }
        return window.isKeyWindow && window.attachedSheet == nil
    }

    func windowActivity(_ active: Bool) {
        inactiveWindow = !active
        updateDisplayActivity()
    }

    private var desktopTextEnabled: Bool {
        preferences.object(forKey: DeviceClipboard.syncPreference) as? Bool ?? true
    }

    func updateDesktopClipboard() {
        #if !HANDY_ENTRY_CHECK
        guard let connection = session as? PCConnection else { return }
        guard savesBinding, !fileIntent, mode == .desktop, activePin != nil, desktopTextEnabled else {
            connection.clipboardSource = nil
            return
        }
        guard connection.clipboardSource == nil else { return }
        let id = connectionID
        connection.clipboardSource = DeviceClipboard.syncSource(board: .general) { [weak self] in
            guard let self else { return false }
            return self.connectionID == id && self.savesBinding && self.desktopTextEnabled &&
                !self.backgrounded && self.target == self.address && self.fileTarget == nil &&
                self.mode == .desktop && self.features?.clipboard == true
        }
        #endif
    }

    func prepareDesktopPaste(generation: UUID, completion: @escaping (Bool) -> Void) -> Bool {
        guard canFocusDesktop(generation: generation), let link = session as? PCConnection else {
            completion(false)
            return true
        }
        guard desktopTextEnabled else { completion(true); return true }
        return link.prepareClipboardPaste { [weak self, weak link] success in
            guard let self, let link, self.session === link, self.canFocusDesktop(generation: generation) else {
                return completion(false)
            }
            completion(success)
        }
    }
    #endif

    /// One reference to the last decoded picture of this paired
    /// desktop. It is never a live frame, an input target, or saved to disk.
    struct PausedPicture {
        let image: CGImage
        let zoom: DesktopZoom
    }
    @Published private(set) var pausedPicture: PausedPicture?

    private func retainPicture() {
        guard features?.allowsDesktopPreview == true,
              pausedPicture == nil, let frame, ready, busy,
              savesBinding, activePin != nil, mode.displays, target == address,
              fileTarget == nil, certificateChange == nil else { return }
        pausedPicture = PausedPicture(image: frame.image, zoom: desktopZoom)
    }

    func discardPicture() {
        if pausedPicture != nil { pausedPicture = nil }
    }

    private func retirePresentation() {
        discardPicture()
        #if os(iOS)
        pendingDock = nil
        cancelDelayedPause()
        stopMirroring()
        #endif
    }

    #if os(iOS)
    private var foreground = false
    private var pendingDock: KeyboardDock?
    private var retiredGeneration: UUID?
    private var directoryNeedsRefresh = false
    private var delayedPause: Task<Void, Never>?
    private var pauseDeadline: TimeInterval?

    private func cancelDelayedPause() {
        pauseDeadline = nil
        delayedPause?.cancel()
        delayedPause = nil
    }

    // A brief system overlay should cost no display round trip. A longer
    // interruption can use the existing negotiated pause on the same link.
    private var canParkInactiveDisplay: Bool {
        !foreground && !backgrounded && busy && ready && mode.displays && frame != nil &&
        selectedPage && savesBinding && activePin != nil && target == address &&
        !fileIntent && check == nil && pending == nil && session != nil &&
        features?.canPauseDisplay == true
    }

    private func pauseIfStillInactive() {
        guard let deadline = pauseDeadline, canParkInactiveDisplay, delayedPause == nil else { return }
        let id = connectionID
        delayedPause = Task { @MainActor [weak self] in
            let remaining = max(0, deadline - ProcessInfo.processInfo.systemUptime)
            do { try await Task.sleep(nanoseconds: UInt64(remaining * 1_000_000_000)) }
            catch { return }
            guard !Task.isCancelled, let self, self.connectionID == id else { return }
            self.delayedPause = nil
            guard self.canParkInactiveDisplay else { return }
            self.inactiveWindow = true
            self.updateDisplayActivity()
        }
    }

    private func rememberDock() {
        guard foreground, selectedPage, savesBinding, mode == .desktop, ready else { return }
        switch keyboardDock {
        case .computer, .bar, .collapsed: pendingDock = keyboardDock
        case .editing: pendingDock = .bar
        case .appearance: pendingDock = .computer
        case .hidden: if typingDirectly { pendingDock = .bar }
        }
    }

    private func restorePresentation() {
        guard foreground, currentTarget, ready, !waitingForDisplay else { return }
        if keyboardDock.localEditor { pendingDock = nil }
        if let dock = pendingDock, canInput {
            pendingDock = nil
            if keyboardDock == .hidden, mode == .desktop, savesBinding { keyboardDock = dock }
        }
        reconcileClipboard()
    }

    func sceneChanged(_ phase: ScenePhase, directoryVisible: Bool = true) {
        let losingFocus = foreground && phase == .inactive
        sceneActivity(phase == .active, directoryVisible: directoryVisible, systemOverlay: phase == .inactive)
        switch phase {
        case .background:
            cancelDelayedPause()
            inactiveWindow = true
            if check != nil || fileIntent {
                disconnect("已暂停，请回到前台后重新开始此操作")
            }
            updateDisplayActivity()
            fileTarget = nil
        case .active:
            inactiveWindow = false
            updateDisplayActivity()
        case .inactive:
            // The first picture can arrive while Control Center is already
            // covering the app. Count the grace period from focus loss once.
            if losingFocus && busy && selectedPage && !backgrounded && mode.displays {
                pauseDeadline = ProcessInfo.processInfo.systemUptime + 2
                pauseIfStillInactive()
            }
        default: break
        }
    }

    func sceneActivity(_ active: Bool, directoryVisible: Bool = true, systemOverlay: Bool = false) {
        guard foreground != active else { return }
        let keepDock = systemOverlay && currentTarget && interactive && keyboardDock != .hidden &&
            (keyboardDock.localEditor || (mode == .desktop && savesBinding && activePin != nil))
        if !active { rememberDock() }
        foreground = active
        if active {
            cancelDelayedPause()
            keyboardTouchPreferenceChanged()
            if directoryVisible && !busy && directoryNeedsRefresh { refreshSavedHosts() }
            if !backgrounded {
                resumeInputRoute()
                finishApproval()
                resumeVerifiedSession()
                restorePresentation()
            }
        } else {
            directoryNeedsRefresh = true
            releaseForSuspension(keepingKeyboard: keepDock)
        }
    }

    /// Losing focus invalidates old controls. Also invalidate any callbacks
    /// created by layout while covered, without a second transport release.
    private func resumeInputRoute() {
        guard retiredGeneration != nil else { return }
        retiredGeneration = nil
        if session != nil { routing.reset() }
    }
    #endif

    // Losing focus, parking a tab and dropping its paused image can all
    // arrive together. Retire the same input route once. Transport pause,
    // permission changes and reconnects still have their own safeguards.
    private func releaseForSuspension(keepingKeyboard: Bool = false) {
        #if os(iOS)
        if !foreground || backgrounded {
            // Retire a retained keyboard even when input was already released
            // by the preceding inactive notification.
            if !keepingKeyboard && keyboardDock != .hidden { keyboardDock = .hidden }
            guard retiredGeneration != inputGeneration else { return }
            releaseInputs(keepingKeyboard: keepingKeyboard)
            retiredGeneration = inputGeneration
            return
        }
        #endif
        releaseInputs()
    }
    var waitingForDisplay: Bool { ready && mode.displays && frame == nil }
    private var supportsInput: Bool {
        ready && !waitingForDisplay && !waitingForInput && mode != .view && features?.input == true
    }
    var typingDirectly: Bool { routing.directMode != nil }
    private var interactive: Bool { !backgrounded && supportsInput && !inputPaused && !adjustingZoom }
    var usingFullPad: Bool { routing.fullPad }
    var showingShortcuts: Bool { routing.shortcutMode != nil }
    private var normalControls: Bool {
        #if os(iOS)
        guard !keyboardDock.localEditor else { return false }
        #endif
        return !typingDirectly && !usingFullPad && !showingShortcuts
    }
    var canInput: Bool { interactive && normalControls }
    var desktopPointerEnabled: Bool {
        #if os(iOS)
        return keyboardOnDesktop ? typingWithPointer : canInput
        #else
        return canInput
        #endif
    }
    private var currentTarget: Bool { !backgrounded && foreground && fileTarget == nil && target == address && session != nil }
    private var acceptsInput: Bool { canInput && currentTarget }
    #if os(iOS)
    private var keyboardOnDesktop: Bool {
        mode == .desktop && (typingDirectly || keyboardDock == .computer)
    }

    var typingWithPointer: Bool {
        keyboardOnDesktop && keyboardTouchEnabled && interactive && currentTarget &&
            actionToken == nil && !isTemporary
    }

    /// Shared by this controller's windows. Changing it retires the old touch
    /// surface without dismissing the keyboard or losing an IME composition.
    func keyboardTouchPreferenceChanged() {
        let enabled = preferences.bool(forKey: MobileInputPreferences.keyboardTouch)
        guard enabled != keyboardTouchEnabled else { return }
        keyboardTouchGeneration = UUID()
        keyboardTouchEnabled = enabled
        if !enabled && keyboardOnDesktop {
            displayFrames.releaseMouse()
            clipboardModifiers.removeAll()
            session?.releaseInputs()
        }
    }

    /// The on-screen keyboard owns text and key events. The visible desktop
    /// keeps only pointer input for this same foreground generation.
    var typingPointer: (PCInput) -> Void {
        guard typingWithPointer else { return { _ in } }
        let token = inputGeneration, touch = keyboardTouchGeneration
        return { [weak self] event in
            guard let self, self.inputGeneration == token, self.keyboardTouchGeneration == touch,
                  self.typingWithPointer else { return }
            switch event {
            case .key, .text: return
            case .move, .relative, .click, .button, .scroll, .scrollAt: self.sendInput(event)
            }
        }
    }
    #endif
    #if os(macOS)
    func canFocusDesktop(generation: UUID, mode expected: PCMode = .desktop) -> Bool {
        generation == inputGeneration && acceptsInput && mode == expected && (mode == .desktop || mode == .control)
            && actionToken == nil && !isTemporary
    }
    #endif
    var needsResume: Bool { supportsInput && inputPaused }
    /// A missing input lane is distinct from local view mode and paused input.
    var hostInputNotice: (title: String, help: String)? {
        guard ready, mode == .desktop, frame != nil, !isTemporary,
              let features, !features.input else { return nil }
        if isGuest {
            return ("临时共享仅允许查看", "请机主核对本次临时共享的键鼠权限，再重新连接。")
        }
        if features.macOS {
            return ("Mac 未开放键鼠", "请机主在「共享本机」核对键鼠权限和这台设备的配对范围，再重新连接。")
        }
        if features.hostKind != nil {
            return ("Windows 未开放键鼠", "在 Windows 的 Handy 中打开「设备与权限」，选中这台设备，点「修改权限」。勾选「允许键鼠、文字输入与显示适配」，保存后重新连接。")
        }
        return ("键鼠通道未开启", "请在远端核对这台设备的键鼠权限，然后重新连接。")
    }
    var canOpenFiles: Bool { ready && !isTemporary && features?.files == true && !adjustingZoom && normalControls }
    @Published private(set) var isTemporary = false
    @Published private(set) var visit: PCVisit = .regular
    var isGuest: Bool { visit != .regular }
    var canSelectVisit: Bool { !busy && fileTarget == nil && isListed }
    // Missing credentials must end a visit. Never fall back to the ordinary
    // identity when a guest opens a secondary input, file or clipboard link.
    private var guestIdentity: Curve25519.Signing.PrivateKey?
    var savesBinding: Bool { !isTemporary && !isGuest }
    @Published private(set) var diagnostics: [Milestone] = []
    @Published private(set) var comparison: [PCCheckAttempt] = []
    private var comparedHost: String?
    var canRetryDirect: Bool {
        !busy && fileTarget == nil && PCCheckAttempt.canRetryDirect(
            comparison, address: address, comparedHost: comparedHost, preference: preference)
    }

    func prepareDirectRetry() -> Trial? {
        guard canRetryDirect, let host = comparedHost else { return nil }
        return Trial(action: .compare, host: host, preference: .preferDirect, retryDirect: true)
    }
    #if os(macOS)
    @Published private(set) var comparisonPublished = false
    private var publication: MacCheckSummary.Publication?
    private var publicationExpiry: Task<Void, Never>?
    #endif
    @Published private(set) var certificateChange: PCFingerprintChange? {
        didSet { updatePrivatePresentation() }
    }
    @Published private(set) var endMS: Int?
    // Membership for display labels and artwork only. Connections still
    // read the current saved binding and identity from the device store.
    private(set) var listedHosts = Set<String>()
    @Published private(set) var devices: [String] {
        didSet { listedHosts = Set(devices) }
    }
    @Published private(set) var preferredHost: String?
    var selectedHost: String? { PCDestination.validated(address) }
    var isPreferred: Bool { preferredHost != nil && preferredHost == selectedHost }
    var isListed: Bool { selectedHost.map(devices.contains) ?? false }
    private static let initialNotice = "首次连接需要对方核对并允许"
    @Published var status = Remote.initialNotice
    var connectionNotice: String {
        guard status == Self.initialNotice, !busy, isListed, invitation == nil else { return status }
        return "已保存这台电脑。连接时会再次核验身份。"
    }
    @Published var code: String? {
        didSet { updatePrivatePresentation() }
    }

    private func updatePrivatePresentation() {
        #if os(macOS)
        MacPrivatePresentation.shared.update(self, sensitive: code != nil || invitation != nil || certificateChange != nil)
        #endif
    }
    @Published private(set) var pending: String?
    private var pendingAsGuest = false
    @Published var busy = false
    @Published var ready = false
    @Published private(set) var desktopZoom = DesktopZoom()
    @Published private(set) var adjustingZoom = false
    let displayFrames = RemoteDisplayFrames()
    var frame: PCFrame? {
        get { displayFrames.frame }
        set {
            let old = displayFrames.frame
            let resized = old?.image.width != newValue?.image.width || old?.image.height != newValue?.image.height
            if resized || (adjustingZoom && old?.visible != newValue?.visible) {
                objectWillChange.send()
            }
            displayFrames.frame = newValue
            if resized && (adjustingZoom || desktopZoom.scale > 1 || !normalControls) {
                adjustingZoom = false
                #if os(iOS)
                zoomBeforeTyping = nil
                #endif
                desktopZoom = DesktopZoom()
                releaseForSuspension()
            }
        }
    }
    // Format on a metrics event, not on every new screen image or pointer.
    @Published var metrics: PCMetrics? {
        didSet { rateLabels = metrics.map(DesktopRateLabels.init) }
    }
    private(set) var rateLabels: DesktopRateLabels?
    var activeRateLabels: DesktopRateLabels? {
        guard ready, mode.displays, frame != nil, !needsResume, !isTemporary else { return nil }
        return rateLabels
    }
    @Published var fileTarget: FileTarget? {
        willSet {
            // End file access immediately, before the sheet's dismissal animation.
            if fileTarget?.id != newValue?.id { fileTarget?.model.close() }
        }
        didSet { updateDisplayActivity() }
    }
    private(set) var fileIntent = false
    @Published private var retryPairing: (host: String, pin: String, key: Data)?
    struct Interruption: Identifiable {
        let id = UUID()
        let host: String
        let name: String
        let reason: PCInterruptionReason
        let mode: PCMode
        fileprivate let pin: String?
        fileprivate let publicKey: Data?
        fileprivate let path: PCPathPreference

        var canRetry: Bool { reason.canRetry && pin != nil && publicKey != nil }

        var explanation: String {
            let target = "「\(name)」"
            switch reason {
            case .transport: return "与\(target)的连接已丢失。请检查网络和对方的 Handy 接收状态。"
            case .retryFailed: return "与\(target)的连接已丢失，自动重连未成功。请检查两端网络。"
            case .hostEnded: return "\(target)已结束本次连接。"
            case .replaced: return "另一台设备已接管\(target)。配对仍然保留。"
            case .accessChanged: return "\(target)不再允许本次访问。请核对配对和共享权限。"
            case .binding: return "无法确认\(target)的原配对或身份。请先核对设备。"
            case .busy: return "\(target)当前无法恢复这个桌面。请稍后查看设备状态。"
            case .unsupportedLogin: return "此版本暂不支持远程登录 Windows。请先在\(target)上登录，再连接桌面。"
            case .unknown: return "与\(target)的会话意外结束，未能确认具体原因。"
            }
        }

        func invalidated() -> Self {
            Self(host: host, name: name, reason: .binding, mode: mode, pin: nil, publicKey: nil, path: .system)
        }
    }

    var onInterruption: ((Interruption) -> Void)?

    /// An explicit retry must use the original binding. It must never enter
    /// connect()'s first-use path if a second window has removed the pairing.
    func retryInterrupted(_ item: Interruption) -> Bool {
        guard !busy, !backgrounded, fileTarget == nil, invitation == nil, occupancy == nil,
              item.canRetry, let pin = item.pin, let oldKey = item.publicKey,
              PCDestination.validated(item.host) == item.host else { return false }
        do {
            guard try store.pin(item.host) == pin, let bytes = try store.read("ed25519") else { return false }
            let key = try Curve25519.Signing.PrivateKey(rawRepresentation: bytes)
            guard key.publicKey.rawRepresentation == oldKey else { return false }
            address = item.host
            beginTimeline()
            if mode != item.mode { modeToRestore = mode; mode = item.mode }
            preferDirect = item.path == .preferDirect && supportsDirect
            activePreference = preference
            start(host: item.host, pin: pin, identity: key, pair: false)
            return true
        } catch { return false }
    }

    private func probeAllowed(_ host: String) -> Bool {
        !busy && !backgrounded && occupancy == nil && invitation == nil && fileTarget == nil &&
        certificateChange == nil && devices.contains(host) && PCDestination.validated(host) == host
    }

    /// Only persisted destinations may be checked. The quiet Keychain path is
    /// read off the UI thread and a change of target or route cancels the probe.
    func checkDesktopPresence(_ host: String) async -> PCDesktopPresence {
        guard probeAllowed(host), !Task.isCancelled else { return .unknown }
        let path: PCPathPreference = selectedHost == host ? preference : .system
        do {
            let credentials = try await Task.detached(priority: .utility) { [store] in
                try store.probeCredentials(host)
            }.value
            guard !Task.isCancelled, probeAllowed(host),
                  (selectedHost == host ? preference : .system) == path else { return .unknown }
            guard let credentials else { return .unpaired }
            let identity = try Curve25519.Signing.PrivateKey(rawRepresentation: credentials.key)
            return await PCDesktopPresence.check(host: host, port: port, pin: credentials.pin, identity: identity,
                                                 preference: path) { [weak self] in
                guard let self, self.probeAllowed(host) else { return false }
                return (self.selectedHost == host ? self.preference : .system) == path
            }
        } catch { return .unknown }
    }

    struct Occupancy: Identifiable {
        let id = UUID()
        let host: String
        let notice: PCDesktopNotice
        var owner: String?
        var checkingOwner = false
        fileprivate let pin: String
        fileprivate let key: Data
        fileprivate let expires = ProcessInfo.processInfo.systemUptime + 55
        var label: String {
            switch notice.reason {
            case .active: return "桌面使用中"
            case .paused: return "桌面在后台使用中"
            case .controller: return "键鼠连接使用中"
            case .approval: return "正在审批"
            case .temporary: return "临时访问中"
            case .transfer: return "文件传输中"
            case .transition: return "桌面正在切换"
            case .unspecified: return "设备使用中"
            }
        }
    }
    @Published private(set) var occupancy: Occupancy?
    private var pendingOccupancy: Occupancy?
    private var occupancyExpiry: Task<Void, Never>?
    private var ownerLookup: Task<Void, Never>?
    private var releaseTask: Task<Void, Never>?

    private func clearOccupancy() {
        pendingOccupancy = nil
        ownerLookup?.cancel()
        ownerLookup = nil
        occupancyExpiry?.cancel()
        occupancyExpiry = nil
        if occupancy != nil {
            occupancy = nil
            status = Self.initialNotice
        }
    }

    func dismissOccupancy(_ id: UUID) {
        guard !busy, occupancy?.id == id else { return }
        clearOccupancy()
    }

    private func displayOccupancy(_ result: Occupancy) {
        guard !busy, !backgrounded, result.host == selectedHost, mode.displays else { return }
        var state = result
        state.checkingOwner = result.notice.mayRelease
        occupancy = state
        let id = result.id
        if result.notice.mayRelease {
            status = result.label
            ownerLookup = Task { [weak self, store, port, preference] in
                defer {
                    if self?.occupancy?.id == id { self?.occupancy?.checkingOwner = false }
                }
                do {
                    let credentials = try await Task.detached(priority: .utility) {
                        try store.probeCredentials(result.host)
                    }.value
                    guard !Task.isCancelled, self?.occupancy?.id == id,
                          let credentials, credentials.pin == result.pin else { return }
                    let key = try Curve25519.Signing.PrivateKey(rawRepresentation: credentials.key)
                    guard key.publicKey.rawRepresentation == result.key else { return }
                    let name = try await result.notice.ownerName(host: result.host, port: port, pin: result.pin,
                                                               identity: key, preference: preference) { [weak self] in
                        self?.occupancy?.id == id && self?.backgrounded == false
                    }
                    if self?.occupancy?.id == id { self?.occupancy?.owner = name }
                } catch PCDesktopNotice.Failure.stale {
                    guard self?.occupancy?.id == id else { return }
                    self?.clearOccupancy()
                    self?.status = "桌面状态已变化，请重新连接"
                } catch let change as PCFingerprintChange {
                    guard self?.occupancy?.id == id else { return }
                    self?.clearOccupancy()
                    self?.certificateChange = change
                    self?.status = "电脑身份已变化，请先核对"
                } catch {
                    // The name is optional. The signed release independently
                    // verifies the exact current owner and local identity.
                }
            }
        }
        occupancyExpiry = Task { [weak self] in
            do { try await Task.sleep(nanoseconds: 55_000_000_000) } catch { return }
            guard let self, self.occupancy?.id == id else { return }
            self.clearOccupancy()
            self.status = "桌面状态可能已变化，请重新连接"
        }
    }

    private func releaseIdentity(_ result: Occupancy) throws -> Curve25519.Signing.PrivateKey {
        guard !backgrounded, mode == .desktop, fileTarget == nil, invitation == nil,
              selectedHost == result.host, result.expires > ProcessInfo.processInfo.systemUptime,
              result.notice.mayRelease, savesBinding, try store.pin(result.host) == result.pin,
              let data = try store.read("ed25519") else { throw PCDesktopNotice.Failure.stale }
        let key = try Curve25519.Signing.PrivateKey(rawRepresentation: data)
        guard key.publicKey.rawRepresentation == result.key else { throw PCDesktopNotice.Failure.stale }
        return key
    }

    /// The confirmation belongs to a single refusal, never the current row
    /// at callback time. A release cannot pair or fall back to a new identity.
    func releaseDesktop(_ id: UUID, reconnect: Bool) {
        guard !busy, let result = occupancy, result.id == id else { return }
        let identity: Curve25519.Signing.PrivateKey
        do { identity = try releaseIdentity(result) }
        catch {
            clearOccupancy()
            status = "配对或桌面状态已变化，请重新连接"
            return
        }
        let operation = UUID()
        connectionID = operation
        beginTimeline()
        activePreference = preference
        status = "正在断开原桌面…"
        busy = true
        releaseTask = Task { [weak self, port, activePreference] in
            do {
                try await result.notice.release(host: result.host, port: port, pin: result.pin,
                                                identity: identity, preference: activePreference) { [weak self] in
                    guard let self, self.connectionID == operation, self.busy else { return false }
                    return (try? self.releaseIdentity(result)) != nil
                }
                guard let self, self.connectionID == operation, !Task.isCancelled else { return }
                self.releaseTask = nil
                guard reconnect else { return self.disconnect("已断开原桌面") }
                let verified = try self.releaseIdentity(result)
                self.start(host: result.host, pin: result.pin, identity: verified, pair: false)
            } catch {
                guard let self, self.connectionID == operation, !Task.isCancelled else { return }
                self.releaseTask = nil
                self.disconnect((error as? PCDesktopNotice.Failure) == .stale
                    ? "配对、权限或桌面状态已变化，请重新连接" : "未能确认断开结果，请重新检查桌面状态")
                if let change = error as? PCFingerprintChange {
                    self.certificateChange = change
                    self.refreshIllustrations(updating: (result.host, nil))
                }
            }
        }
    }
    var canRequestPairing: Bool {
        guard let retryPairing else { return false }
        return !busy && fileTarget == nil && invitation == nil && certificateChange == nil &&
            selectedHost == retryPairing.host
    }

    func requestPairingAgain() {
        guard canRequestPairing, let retryPairing else { return }
        do {
            guard try store.pin(retryPairing.host) == retryPairing.pin,
                  let key = try store.read("ed25519"),
                  try Curve25519.Signing.PrivateKey(rawRepresentation: key).publicKey.rawRepresentation == retryPairing.key
            else {
                self.retryPairing = nil
                status = "原配对已更改，请核对目标后重新连接"
                return
            }
        } catch {
            status = "无法核实原配对，请检查钥匙串访问权限"
            return
        }
        connect(renew: true)
    }
    private var session: (any DesktopInputLink)?
    #if HANDY_ENTRY_CHECK
    func attachFixture(_ sink: any DesktopInputLink, host: String = "simulator.invalid") {
        precondition(host.hasSuffix(".invalid"))
        address = host
        target = address
        session = sink
        #if os(iOS)
        sceneActivity(true)
        #endif
    }

    /// Use only a synthetic numeric address and an isolated preference domain.
    /// Never look up an identity or open a connection in a fixture.
    func attachPairedFixture(_ sink: any DesktopInputLink, host: String, pin: String) {
        precondition(preferences !== UserDefaults.standard && host.hasPrefix("192.0.2."))
        address = host
        target = address
        session = sink
        activePin = pin
        busy = true
        beginTimeline()
        preparePicture(pin: pin)
        #if os(iOS)
        sceneActivity(true)
        #endif
    }

    /// Only for the isolated home fixture. No credentials or retry path.
    func fixtureInterruption(_ reason: PCInterruptionReason) {
        precondition(preferences !== UserDefaults.standard && address.hasSuffix(".invalid") && session != nil)
        onInterruption?(Interruption(host: address, name: deviceLabel(address), reason: reason,
                                    mode: mode, pin: nil, publicKey: nil, path: .system))
    }

    func fixtureEvent(_ event: PCEvent) {
        precondition((target == "simulator.invalid" || (preferences !== UserDefaults.standard &&
            address.hasPrefix("192.0.2."))) && address == target && session != nil)
        accept(event)
    }
    #endif
    private var check: PCHelloCheck?
    private var pairingKey: Curve25519.Signing.PrivateKey?
    private var target: String?
    private var activePin: String?
    private var baseStrategy: PCStrategy?
    private var pendingResolution: PCDisplayResolution?
    private var hostAdjustedResolution = false
    @Published private(set) var savedResolution = PCDisplayResolution.original
    private(set) var refreshLimit = PCRefreshLimit.automatic
    private var activePublicKey: Data?
    private var connectionID = UUID()
    private var began: TimeInterval = 0
    private var retryNumber: String?
    // Restore the local crop only for the same target and source geometry.
    // The optional still is isolated from the live frame and input path.
    private var recoveryViewport: (width: Int, height: Int, zoom: DesktopZoom)?
    // Memory pressure may release the still independently of the crop.
    private var parkedViewport: (width: Int, height: Int, zoom: DesktopZoom)?
    private let store: ClientDeviceStore.Type
    #if HANDY_ENTRY_CHECK && targetEnvironment(simulator)
    var testNameBook: PCDeviceNames?
    #endif
    private var deviceNames: PCDeviceNames? {
        #if HANDY_ENTRY_CHECK && targetEnvironment(simulator)
        if store != Devices.self, savesBinding { return testNameBook }
        #endif
        guard store == Devices.self, preferences === UserDefaults.standard, savesBinding else { return nil }
        return Devices.directory
    }
    private let preferences: UserDefaults
    private let port: UInt16
    private let limits: PCStartLimits

    init(store: ClientDeviceStore.Type = Devices.self, preferences: UserDefaults = .standard,
         port: UInt16 = OfficeWire.port, limits: PCStartLimits = PCStartLimits(), loadDirectory: Bool = true) {
        self.store = store
        self.preferences = preferences
        self.port = port
        self.limits = limits
        #if os(iOS)
        if let value = preferences.object(forKey: "mobile.autoReconnect") as? Bool {
            _autoReconnect = Published(initialValue: value)
        }
        if let value = preferences.string(forKey: "mobilePointing"), let saved = MobilePointing(rawValue: value) {
            _mobilePointing = Published(initialValue: saved)
        }
        if let response = PCMotionPointer.Response(rawValue: preferences.integer(forKey: "mobileMotionResponse")) {
            _motionResponse = Published(initialValue: response)
        }
        _keyboardTouchEnabled = Published(initialValue: preferences.bool(forKey: MobileInputPreferences.keyboardTouch))
        _mouseHover = Published(initialValue: preferences.object(forKey: "mobileMouseHover") as? Bool ?? true)
        _touchShowsMouse = Published(initialValue: preferences.object(forKey: "mobileShowPointer") as? Bool ?? true)
        if let raw = preferences.object(forKey: "mobilePointerSize") as? Int,
           let choice = PCMobilePointerSize(rawValue: raw) { _pointerSize = Published(initialValue: choice) }
        #endif
        // An address is only a form default. Never load credentials or dial on launch.
        devices = []
        preferredHost = nil
        #if os(iOS)
        restoreDisplayDefaults()
        #endif
        if loadDirectory {
            refreshSavedHosts()
            address = preferredHost ?? devices.first ?? ""
        }
    }

    /// Create independent form state without reading credentials or carrying
    /// a QR constraint, guest key, pending approval or live transfer across.
    func newPage(loadDirectory: Bool = true) -> Remote {
        let page = Remote(store: store, preferences: preferences, port: port, limits: limits, loadDirectory: loadDirectory)
        page.mode = mode
        #if os(macOS)
        page.strategy = baseStrategy ?? strategy
        page.displayRate = displayRate
        page.autoReconnect = autoReconnect
        #endif
        return page
    }

    /// Windows share only saved addresses. Never overwrite another window's
    /// recent entries, or change the destination being edited in this one.
    func refreshSavedHosts() {
        var seen = Set<String>()
        let hosts = preferences.stringArray(forKey: "devices") ?? []
        let known = hosts.compactMap(PCDestination.validated).filter { seen.insert($0).inserted }
        let preferred = preferences.string(forKey: "preferredHost").flatMap(PCDestination.validated)
        if devices != known { devices = known }
        refreshIllustrations(hosts: hosts)
        #if os(iOS)
        directoryNeedsRefresh = false
        let saved = preferences.dictionary(forKey: historyKey) as? [String: Date] ?? [:]
        let history = saved.filter { seen.contains($0.key) }
        // Do not resurrect an earlier pairing's date when an address is reused.
        if history.count != saved.count { saveHistory(history) }
        if lastSessions != history { lastSessions = history }
        #endif
        if preferredHost != preferred { preferredHost = preferred }
    }

    func togglePreferredHost() {
        guard !busy, fileTarget == nil, let host = selectedHost else { return }
        refreshSavedHosts()
        address = host
        preferredHost = preferredHost == host ? nil : host
        preferences.set(preferredHost, forKey: "preferredHost")
    }

    private func rememberPairedHost(_ host: String) {
        refreshSavedHosts()
        guard devices.first != host else { return }
        devices = [host] + devices.filter { $0 != host }
        preferences.set(devices, forKey: "devices")
    }

    private func becameReady() {
        guard !ready else { return }
        record(.ready)
        ready = true
        #if os(iOS)
        // An earlier "browse" preference meant that a finger should never
        // click the host. Start in the local picture tool until the user exits.
        if mode == .desktop, savesBinding, preferences.string(forKey: "mobilePointing") == "browse" {
            adjustingZoom = true
        }
        #endif
        if savesBinding, let target {
            rememberPairedHost(target)
            #if os(iOS)
            // Record only the first usable desktop or controller state. Never a
            // selection, discovery, pairing prompt, failed attempt or visitor.
            updateLastSession(Date(), for: target)
            #endif
            if let activePin, let features {
                if features.negotiatedDeviceHints { knownHintHost = activePin }
                else if mode.displays, knownHintHost == activePin { knownHintHost = nil }
                if let kind = features.hostKind {
                    let device = SessionDevice(identity: .host(activePin), hint: kind, defaults: preferences)
                    device.onChange = { [weak self, weak device] look in
                        guard let self, let device, self.sessionDevice === device, self.savesBinding,
                              self.target == target, self.activePin == activePin else { return }
                        self.refreshIllustrations(updating: (target, look))
                    }
                    sessionDevice = device
                    refreshIllustrations(updating: (target, device.look))
                }
            }
        }
    }

    private func record(_ step: PCStep) {
        guard diagnostics.last?.step != step else { return }
        let elapsed = Int((ProcessInfo.processInfo.systemUptime - began) * 1000)
        if diagnostics.count == 32 { diagnostics.removeFirst() }
        diagnostics.append(Milestone(step: step, elapsedMS: elapsed))
        let prefix = diagnostics.last { $0.step == .comparePlain || $0.step == .compareSecure }?.step
        if let prefix, prefix != step {
            status = (prefix == .comparePlain ? "1/2 · " : "2/2 · ") + step.rawValue
        } else {
            status = (retryNumber ?? "") + step.rawValue
        }
    }

    private func beginTimeline() {
        clearOccupancy()
        retryPairing = nil
        #if os(macOS)
        clearComparisonSummary()
        #endif
        began = ProcessInfo.processInfo.systemUptime
        diagnostics.removeAll()
        certificateChange = nil
        comparedHost = nil
        comparison.removeAll()
        endMS = nil
        record(.address)
    }

    /// Freeze the destination for the local confirmation sheet. Opening it performs no I/O.
    func prepareTrial(_ action: Trial.Action) -> Trial? {
        guard !busy, fileTarget == nil else { return nil }
        switch PCDestination.parse(address) {
        case .success(let name): return Trial(action: action, host: name, preference: preference)
        case .failure(let error):
            beginTimeline()
            status = error.rawValue
            return nil
        }
    }

    func startTrial(_ trial: Trial, publishLocally: Bool = false) {
        guard !busy, fileTarget == nil else { return }
        guard PCDestination.validated(address) == trial.host else {
            beginTimeline()
            status = "地址已更改，请重新核对目标"
            return
        }
        if trial.retryDirect {
            guard trial.action == .compare, trial.preference == .preferDirect, canRetryDirect else {
                status = "对照结果或连接方式已变化，请重新核对"
                return
            }
            preferDirect = true
        }
        guard preference == trial.preference else {
            beginTimeline()
            status = "连接方式已更改，请重新核对目标"
            return
        }
        if trial.action == .pair {
            connect(temporary: true)
            return
        }
        beginTimeline()
        busy = true
        let id = UUID()
        connectionID = id
        if trial.action == .compare { comparedHost = trial.host }
        let check = PCHelloCheck(progress: { [weak self] step in
            guard let self, self.connectionID == id else { return }
            self.record(step)
        }, attemptEnded: { [weak self] attempt in
            guard let self, self.connectionID == id else { return }
            guard self.comparedHost == trial.host, self.selectedHost == trial.host else { return }
            self.comparison.append(attempt)
        }, completed: { [weak self] reason in
            guard let self, self.connectionID == id else { return }
            self.disconnect(self.comparison.count == 2 ? "两次对照已结束，未发起配对" : reason)
            #if os(macOS)
            if publishLocally { self.publishComparisonSummary() }
            #endif
        })
        self.check = check
        check.start(host: trial.host, port: port, compare: trial.action == .compare, preference: trial.preference)
    }

    #if os(macOS)
    func clearComparisonSummary() {
        publicationExpiry?.cancel()
        publicationExpiry = nil
        publication = nil
        comparisonPublished = false
    }

    private func publishComparisonSummary() {
        func stage(_ item: PCCheckAttempt) -> MacCheckSummary.Stage {
            if item.refused { return .refused }
            switch item.lastStep {
            case .plainConnected: return .tcpReady
            case .beforeCertificate: return .beforeCertificate
            case .certificateRejected: return .certificateRejected
            case .tls: return .certificateSeen
            case .hello: return .hello
            case .checkedHello: return .helloOK
            case .dns: return .dns
            case .waiting: return .waiting
            case .unreachable: return .unreachable
            case .permission, .localNetworkDenied, .wifiDenied, .cellularDenied, .vpnInactive: return .restricted
            default: return .opening
            }
        }
        guard let first = comparison.first, first.kind == .plain else { return }
        let second = comparison.first { $0.kind == .secure }
        let summary = MacCheckSummary(plain: stage(first), secure: second.map(stage) ?? .notStarted)
        guard let result = MacCheckSummary.Publication(summary) else {
            status += "。本机摘要不可用"
            return
        }
        publication = result
        comparisonPublished = true
        publicationExpiry = Task { [weak self] in
            do { try await Task.sleep(nanoseconds: UInt64(MacCheckSummary.lifetime * 1_000_000_000)) }
            catch { return }
            self?.clearComparisonSummary()
        }
    }
    #endif

    /// A one-shot controller shortcut must not replace a view-only choice
    /// when the session ends or the saved identity cannot be opened.
    func connectMouse() {
        guard !busy, fileTarget == nil else { return }
        let previous = mode
        mode = .control
        connect()
        if busy { modeToRestore = previous } else { mode = previous }
    }

    enum GuestScope: String, CaseIterable {
        case view = "仅显示", control = "显示与控制", files = "仅文件"
    }

    /// The default invitation always uses a fresh identity. An explicit
    /// selection can use the saved key only with the visit-specific label.
    func connectGuest(_ scope: GuestScope, selected: Bool = false) {
        guard !busy, fileTarget == nil else { return }
        beginTimeline()
        let host: String
        switch PCDestination.parse(address) {
        case .success(let value): host = value
        case .failure(let error): status = error.rawValue; return
        }
        address = host
        let expected: String?
        let qrOnly: Bool
        let identity: Curve25519.Signing.PrivateKey
        do {
            let saved = try store.pin(host)
            qrOnly = saved == nil && invitation != nil
            if let invitation {
                guard invitation.host == host, let pin = try? invitation.checkedFingerprint(saved: saved) else {
                    status = "二维码与已保存的设备不一致，已停止。请向机主核对"
                    return
                }
                expected = pin
            } else { expected = saved }
            guard saved != nil || !devices.contains(host) else {
                status = "已保存设备缺少证书指纹，请先核实目标和配对记录"
                return
            }
            if selected {
                guard canSelectVisit, selectedHost == host, saved != nil,
                      let bytes = try store.read("ed25519"), let stored = try? Curve25519.Signing.PrivateKey(rawRepresentation: bytes)
                else {
                    status = "缺少原配对，无法使用指定身份。请机主改用本次安全码"
                    return
                }
                identity = stored
            } else {
                identity = .init()
            }
        } catch {
            status = "无法核对本地配对，请检查钥匙串访问权限"
            return
        }
        record(selected ? .identity : .temporaryIdentity)
        if selected, scope == .files {
            guard let expected else { return }
            openPairedFiles(host: host, pin: expected, identity: identity, preference: preference, visit: .selected)
            return
        }
        activePreference = preference
        modeToRestore = mode
        mode = scope == .control ? .desktop : .view
        fileIntent = scope == .files
        visit = selected ? .selected : .guest
        guestIdentity = identity
        start(host: host, pin: expected, identity: identity, pair: !selected, qrOnly: qrOnly)
    }

    func connect(renew: Bool = false, files: Bool = false, temporary: Bool = false) {
        guard !busy, fileTarget == nil else { return }
        beginTimeline()
        let host: String
        switch PCDestination.parse(address) {
        case .success(let name): host = name
        case .failure(let error):
            status = error.rawValue
            return
        }
        address = host
        activePreference = preference
        if temporary {
            guard mode.displays, !files, !renew else {
                status = "临时测试仅支持显示模式，不提供文件传输"
                return
            }
            // Never read or modify the permanent key or binding, even for a known host.
            isTemporary = true
            inputPaused = true
            record(.temporaryIdentity)
            start(host: host, pin: nil, identity: Curve25519.Signing.PrivateKey(), pair: true)
            return
        }
        refreshSavedHosts()
        record(.identity)
        do {
            let pin = try store.pin(host)
            let expected: String?
            if let invitation {
                guard invitation.host == host, let verified = try? invitation.checkedFingerprint(saved: pin) else {
                    status = "二维码与已保存的设备不一致，已停止。请向机主核对"
                    return
                }
                expected = verified
            } else { expected = pin }
            if !renew, pin == nil, devices.contains(host) {
                status = "找不到已保存的配对，请核实目标后选择「重新请求授权」"
                return
            }
            let identity: Curve25519.Signing.PrivateKey
            if !renew, pin != nil {
                guard let data = try store.read("ed25519") else {
                    status = "找不到本机身份，请核实目标后重新请求授权"
                    return
                }
                identity = try Curve25519.Signing.PrivateKey(rawRepresentation: data)
            } else {
                identity = try store.identity()
            }
            if files, let pin, !renew {
                openPairedFiles(host: host, pin: pin, identity: identity, preference: activePreference)
                return
            }
            fileIntent = files
            start(host: host, pin: expected, identity: identity, pair: pin == nil || renew,
                  qrOnly: pin == nil && invitation != nil)
        } catch { status = "无法读取本机钥匙串，请检查 Handy 的钥匙串访问权限" }
    }

    private func openPairedFiles(host: String, pin: String, identity: Curve25519.Signing.PrivateKey,
                                 preference: PCPathPreference, visit: PCVisit = .regular) {
        let guest = visit != .regular
        let client = PCFiles(host: host, pin: pin, identity: identity, port: port, preference: preference,
                             reportCertificateChanges: !guest, deviceNames: guest ? nil : deviceNames,
                             visit: visit)
        fileTarget = FileTarget(address: host, client: client, temporary: guest)
        status = guest ? "临时邀请 · 仅文件，关闭后不保存新配对" : "文件传输独立连接，无需开启桌面"
    }

    private func start(host: String, pin: String?, identity: Curve25519.Signing.PrivateKey, pair: Bool,
                       qrOnly: Bool = false) {
        let id = UUID()
        connectionID = id
        routing.reset()
        target = host
        activePin = pin
        activePublicKey = identity.publicKey.rawRepresentation
        busy = true
        pairingKey = pair ? identity : nil
        var validate: (() -> Bool)?
        if savesBinding, !pair, !fileIntent, let pin {
            preparePicture(pin: pin)
            validate = { [weak self, store] in
                guard let self, self.connectionID == id, self.selectedHost == host,
                      self.target == host, self.savesBinding, self.activePin == pin else { return false }
                do {
                    guard try store.pin(host) == pin,
                          let stored = try store.read("ed25519") else { return false }
                    return stored == identity.rawRepresentation
                } catch { return false }
            }
        }
        let link = PCConnection(host: host, port: port, pin: pin, identity: identity, mode: mode, pair: pair,
                                visit: visit,
                                strategy: strategy, rate: displayRate, preference: activePreference,
                                split: !isTemporary, refresh: refreshLimit, deviceKind: pair || !savesBinding ? nil : LocalArtwork.kind,
                                knownV3Hints: pin != nil && pin == knownHintHost,
                                deviceNames: pair || !savesBinding ? nil : deviceNames, validateBinding: validate,
                                autoReconnect: savesBinding && autoReconnect, limits: limits, progress: { [weak self] step in
            guard let self, self.connectionID == id else { return }
            if step != .ready { self.record(step) }
        }, certificateChanged: { [weak self] change in
            guard let self, self.connectionID == id, self.savesBinding, self.selectedHost == host,
                  self.activePin == change.saved else { return }
            // A QR constraint is not a saved binding. Never present it as a prior device identity.
            if !qrOnly {
                self.discardPicture()
                self.refreshIllustrations(updating: (host, nil))
                self.certificateChange = change
            }
        }) { [weak self] event in
            guard let self, self.connectionID == id else { return }
            self.accept(event)
        }
        link.onInterruption = { [weak self] reason in
            guard let self, self.connectionID == id, !self.fileIntent, self.target == host else { return }
            let trusted = self.savesBinding && self.invitation == nil
            let item = Interruption(host: host, name: self.deviceLabel(host),
                                    reason: self.certificateChange == nil ? reason : .binding,
                                    mode: self.mode, pin: trusted ? self.activePin : nil,
                                    publicKey: trusted ? self.activePublicKey : nil, path: self.activePreference)
            self.onInterruption?(item)
        }
        if !pair, savesBinding, !fileIntent, invitation == nil, let pin {
            link.onDesktopConflict = { [weak self] notice in
                guard let self, self.connectionID == id, self.selectedHost == host, self.mode.displays,
                      self.activePin == pin, let key = self.activePublicKey, !self.backgrounded else { return }
                self.pendingOccupancy = Occupancy(host: host, notice: notice, pin: pin, key: key)
            }
            link.onPairingRequired = { [weak self] in
                guard let self, self.connectionID == id, self.selectedHost == host,
                      self.activePin == pin, let key = self.activePublicKey else { return }
                self.retryPairing = (host, pin, key)
            }
        }
        #if os(iOS)
        link.timeToRefreshUS = { [weak displayFrames] sequence in
            guard let sample = displayFrames?.refresh, sample.sequence == sequence else { return nil }
            return sample.microseconds
        }
        #endif
        session = link
        #if os(macOS)
        if !pair { updateDesktopClipboard() }
        #endif
        link.start()
        if backgrounded { link.enterBackground() }
    }

    private func accept(_ event: PCEvent) {
        switch event {
        case .check(let check):
            code = check
            status = "请在被控电脑核对安全码，允许后自动连接"
        case .paired(let pin), .temporaryPair(let pin):
            if case .temporaryPair = event { pendingAsGuest = true }
            guard pairingKey != nil, code != nil, pending == nil, activePin == nil || activePin == pin else {
                return disconnect("本次配对已变化，请重新连接")
            }
            pending = pin
            status = "被控电脑已批准，正在核对本机身份"
            finishApproval()
        case .controlsReady: becameReady()
        case .waitingForInput(let waiting):
            waitingForInput = waiting
            if !waiting {
                applySavedResolution()
                #if os(iOS)
                restorePresentation()
                #endif
            }
        case .features(let value):
            // A new grant can arrive while an ordinary Windows still is visible.
            if !value.allowsDesktopPreview { discardPicture() }
            #if os(iOS)
            if features?.clipboard != value.clipboard || features?.macOS != value.macOS ||
                features?.input != value.input {
                keyboardGrantRevision &+= 1
                clipboardModifiers.removeAll()
                desktopPaste = nil
                // Windows Ctrl+V starts with the desktop. Never import text
                // copied before this grant through a plain shortcut.
                if value.input, value.clipboard, !value.macOS, mode == .desktop, savesBinding,
                   let revision = localRevision {
                    desktopPaste = (connectionID, keyboardGrantRevision, revision)
                }
            }
            if !value.clipboard || !value.macOS { stopMirroring() }
            if !value.clipboard { cancelPaste() }
            if !value.input { pendingDock = nil }
            #endif
            if !value.input {
                releaseInputs()
                #if os(iOS)
                displayFrames.releaseMouse(reset: true)
                #endif
            }
            features = value
            if value.macOS { pendingResolution = nil }
            applySavedResolution()
            #if os(iOS)
            if ready { restorePresentation() }
            #endif
        case .metrics(let value):
            metrics = value
            if value.reportedResolution?.reason == .local {
                hostAdjustedResolution = true
                pendingResolution = nil
            }
        case .displayPending:
            if backgrounded { retainPicture() }
            if backgrounded, let frame, desktopZoom.scale > 1, !adjustingZoom {
                parkedViewport = (frame.image.width, frame.image.height, desktopZoom)
            }
            recoveryViewport = nil
            releaseForSuspension()
            frame = nil
        case .frame(let picture):
            #if os(iOS)
            let first = frame == nil || !ready
            #endif
            discardPicture()
            frame = picture
            if let view = parkedViewport {
                parkedViewport = nil
                if picture.image.width == view.width && picture.image.height == view.height {
                    desktopZoom = view.zoom
                }
            }
            becameReady()
            if pendingResolution != nil { applySavedResolution() }
            #if os(iOS)
            if first && retryNumber == nil { restorePresentation() }
            if first { pauseIfStillInactive() }
            #endif
        case .reconnecting(let attempt, let limit, let reason):
            #if os(iOS)
            rememberDock()
            #endif
            retainPicture()
            if !hostAdjustedResolution, savedResolution != .original { pendingResolution = savedResolution }
            if let frame, desktopZoom.scale > 1, mode.displays, !adjustingZoom {
                recoveryViewport = (frame.image.width, frame.image.height, desktopZoom)
            }
            releaseInputs()
            ready = false
            frame = nil
            waitingForInput = false
            features = nil
            sessionDevice = nil
            metrics = nil
            retryNumber = "重连 \(attempt)/\(limit) · "
            status = "\(reason)，正在重连（\(attempt)/\(limit)）"
        case .restored(let report):
            if let view = recoveryViewport, let frame, frame.image.width == view.width,
               frame.image.height == view.height {
                desktopZoom = view.zoom
            }
            recoveryViewport = nil
            releaseInputs()
            inputPaused = true
            retryNumber = nil
            recovery = report
            status = "连接已恢复"
            resumeVerifiedSession()
            #if os(iOS)
            restorePresentation()
            #endif
        case .closed(let reason):
            if pending == nil {
                let change = certificateChange
                let constraint = invitation
                let conflict = pendingOccupancy
                disconnect(reason)
                if constraint?.host == selectedHost { invitation = constraint }
                certificateChange = change
                if let conflict { displayOccupancy(conflict) }
            }
        }
    }

    // A matching paired response belongs to the current request only. On
    // iOS wait for the active scene before using Keychain or starting a link.
    private func finishApproval() {
        guard !backgrounded else { return }
        #if os(iOS)
        guard foreground else { return }
        #endif
        guard busy, let pending, let pairingKey, let host = target, code != nil else { return }
        guard pairingKey.publicKey.rawRepresentation == activePublicKey else {
            return disconnect("本次身份已变化，请重新连接")
        }
        guard address == host else { return disconnect("地址已更改，请重新连接") }
        guard activePreference == preference else { return disconnect("连接方式已更改，请重新连接") }
        if pendingAsGuest && savesBinding {
            // The host narrowed a regular request to a one-time grant.
            // Revalidate the initiating key but never replace its saved pin.
            guard (try? store.read("ed25519")) == pairingKey.rawRepresentation else {
                return disconnect("本地设备身份已更改，请重新连接")
            }
            guestIdentity = pairingKey
            visit = .guest
        }
        if isGuest {
            guard guestIdentity?.publicKey.rawRepresentation == pairingKey.publicKey.rawRepresentation else {
                return disconnect("本次身份已变化，请重新连接")
            }
            do {
                if let saved = try store.pin(host), saved != pending {
                    return disconnect("本地配对已变化，请核对设备后重新连接")
                }
            } catch { return disconnect("无法核对本地配对，请解锁后重新连接") }
        }
        if savesBinding {
            do {
                guard try store.read("ed25519") == pairingKey.rawRepresentation else {
                    return disconnect("本地设备身份已更改，请重新配对")
                }
                // remember performs the final binding comparison. Avoid a duplicate Keychain request.
                try store.remember(host, fingerprint: pending)
                refreshIllustrations(updating: (host, nil))
                invitation = nil
                rememberPairedHost(host)
                #if os(iOS)
                // rememberPairedHost merged entries saved by other windows.
                updateLastSession(nil, for: host)
                #endif
            } catch { return disconnect("未保存配对，请核实设备和钥匙串权限") }
        }
        connectionID = UUID()
        session?.stop()
        session = nil
        self.pending = nil
        pendingAsGuest = false
        self.pairingKey = nil
        code = nil
        if fileIntent {
            // A permanent approval has just checked both bindings on this
            // actor. Hand them to this file page once, without a second read.
            // Future pages and reconnects still go through fresh validation.
            let route = activePreference
            let currentVisit = visit
            guard !isTemporary else { return disconnect() }
            disconnect()
            openPairedFiles(host: host, pin: pending, identity: pairingKey, preference: route, visit: currentVisit)
        } else {
            start(host: host, pin: pending, identity: pairingKey, pair: false)
        }
    }

    func forget() {
        guard !busy, fileTarget == nil, let host = selectedHost else { return }
        clearOccupancy()
        certificateChange = nil
        refreshSavedHosts()
        do {
            invitation = nil
            let previous = picturePin(host)
            try store.forget(host)
            if let previous, !devices.contains(where: { $0 != host && picturePin($0) == previous }) {
                PCPicturePreference().save(previous, in: preferences)
            }
            retryPairing = nil
            if let deviceNames { Task { try? await deviceNames.forgot(host) } }
            refreshIllustrations(updating: (host, nil))
            #if os(iOS)
            updateLastSession(nil, for: host)
            tabletDetailVisible = false
            #endif
            knownHintHost = nil
            devices.removeAll { $0 == host }
            preferences.set(devices, forKey: "devices")
            if preferredHost == host {
                preferredHost = nil
                preferences.removeObject(forKey: "preferredHost")
            }
            address = preferredHost ?? devices.first ?? ""
            status = "已移除本地记录。请在对方电脑单独撤销授权。"
        } catch { status = "无法移除钥匙串记录" }
    }

    func disconnect(_ reason: String = "已断开") {
        clearOccupancy()
        retirePresentation()
        if let baseStrategy { strategy = baseStrategy }
        baseStrategy = nil
        refreshLimit = .automatic
        savedResolution = .original
        pendingResolution = nil
        hostAdjustedResolution = false
        #if os(iOS)
        cancelPaste()
        if busy { restoreDisplayDefaults() }
        #endif
        releaseTask?.cancel()
        releaseTask = nil
        if busy { endMS = Int((ProcessInfo.processInfo.systemUptime - began) * 1000) }
        // Cancellation synchronously records the unfinished diagnostic. Invalidate
        // callbacks immediately afterwards, before stopping the desktop transport.
        check?.cancel()
        check = nil
        connectionID = UUID()
        invitation = nil
        certificateChange = nil
        routing.reset()
        session?.stop()
        session = nil
        code = nil
        pending = nil
        pendingAsGuest = false
        pairingKey = nil
        isTemporary = false
        visit = .regular
        guestIdentity = nil
        target = nil
        activePin = nil
        activePublicKey = nil
        activePreference = .system
        retryNumber = nil
        busy = false
        ready = false
        fileIntent = false
        fileTarget = nil
        frame = nil
        metrics = nil
        recovery = nil
        recoveryViewport = nil
        parkedViewport = nil
        inputPaused = false
        waitingForInput = false
        features = nil
        sessionDevice = nil
        if let previous = modeToRestore {
            modeToRestore = nil
            mode = previous
        }
        status = reason
        #if os(iOS)
        if directoryNeedsRefresh && foreground && !backgrounded { refreshSavedHosts() }
        #endif
    }

    /// Local framing never requests a display change or a new input grant.
    /// Replace both gesture generations so a late finger-up cannot hit the host.
    @discardableResult
    func beginZoom(generation: UUID) -> Bool {
        guard generation == inputGeneration, ready, foreground, session != nil, target == address,
              mode.displays, frame != nil, !adjustingZoom, !needsResume, normalControls,
              actionToken == nil, fileTarget == nil else { return false }
        releaseInputs()
        adjustingZoom = true
        if desktopZoom.scale == 1 { desktopZoom = DesktopZoom(scale: 2) }
        return true
    }

    func updateZoom(_ value: DesktopZoom, generation: UUID) {
        guard adjustingZoom, foreground, inputGeneration == generation else { return }
        desktopZoom = value
    }

    func locateCursor(generation: UUID) {
        guard let frame, let point = displayFrames.pointer,
              (0..<frame.image.width).contains(point.x), (0..<frame.image.height).contains(point.y) else { return }
        let pixel = CGPoint(x: (CGFloat(point.x) + 0.5) / CGFloat(frame.image.width),
                            y: (CGFloat(point.y) + 0.5) / CGFloat(frame.image.height))
        updateZoom(DesktopZoom(scale: max(2, desktopZoom.scale), center: pixel), generation: generation)
    }

    func endZoom(reset: Bool, generation: UUID) {
        guard adjustingZoom, foreground, inputGeneration == generation else { return }
        if reset { desktopZoom = DesktopZoom() }
        #if os(iOS)
        if mode == .desktop, savesBinding, preferences.string(forKey: "mobilePointing") == "browse" {
            preferences.set(mobilePointing.rawValue, forKey: "mobilePointing")
        }
        #endif
        releaseInputs()
        adjustingZoom = false
    }

    var canChangeDisplayRate: Bool {
        ready && !adjustingZoom && normalControls && !isTemporary && mode.displays && frame != nil && (mode == .view || !inputPaused)
            && features?.canReconfigure == true && actionToken == nil && fileTarget == nil
    }

    @discardableResult
    func changeDisplayRate(_ value: PCDisplayRate, generation: UUID) -> Bool {
        guard generation == inputGeneration, canChangeDisplayRate, foreground, target == address,
              session?.requestDisplayRate(value) == true else { return false }
        displayRate = value
        return true
    }

    var canChangeDisplayStrategy: Bool {
        canChangeDisplayRate && features?.canChangeStrategy == true && metrics?.videoFallback != true
    }

    struct PictureSelection: Identifiable {
        let host: String
        fileprivate let pin: String
        let windows: Bool
        let value: PCPicturePreference
        var id: String { host }
    }

    // Consult Keychain on explicit open/save only. A name or reused IP
    // cannot select another computer's saved preferences.
    private func picturePin(_ host: String) -> String? {
        guard devices.contains(host), certificateChange == nil else { return nil }
        if store == Devices.self {
            guard preferences === UserDefaults.standard else { return nil }
            return try? Devices.quietPin(host)
        }
        return try? store.pin(host)
    }

    func pictureSelection(for host: String) -> PictureSelection? {
        guard let pin = picturePin(host) else { return nil }
        return PictureSelection(host: host, pin: pin,
                                windows: lastIllustration(host)?.kind.isWindowsComputer == true,
                                value: PCPicturePreference.load(pin, from: preferences))
    }

    func savePicture(_ value: PCPicturePreference, for selection: PictureSelection) -> Bool {
        guard picturePin(selection.host) == selection.pin,
              PCPicturePreference.load(selection.pin, from: preferences) == selection.value,
              value.resolution == selection.value.resolution || value.resolution == .original || selection.windows else { return false }
        return value.save(selection.pin, in: preferences)
    }

    private func preparePicture(pin: String) {
        guard savesBinding, mode.displays else { return }
        let picture = PCPicturePreference.load(pin, from: preferences)
        refreshLimit = picture.refresh
        if let override = picture.strategy {
            baseStrategy = strategy
            strategy = override
        }
        guard mode == .desktop else { return }
        savedResolution = picture.resolution
        pendingResolution = picture.resolution == .original ? nil : picture.resolution
    }

    private func applySavedResolution() {
        guard let value = pendingResolution, activePin != nil, retryNumber == nil,
              !hostAdjustedResolution, canChangeDisplayResolution else { return }
        // At most once per authenticated desktop, never on each foreground
        // transition. An unsupported choice or a local override wins.
        pendingResolution = nil
        if metrics?.requestedResolution != value { _ = session?.requestDisplayResolution(value) }
    }

    var canChangeDisplayResolution: Bool {
        canChangeDisplayRate && savesBinding && mode == .desktop && acceptsInput &&
            features?.canChangeResolution == true && !hostAdjustedResolution && metrics?.reportedResolution?.reason != .local
    }

    @discardableResult
    func changeDisplayResolution(_ value: PCDisplayResolution, generation: UUID) -> Bool {
        guard generation == inputGeneration, canChangeDisplayResolution,
              (metrics?.requestedResolution ?? .original) != value else { return false }
        releaseInputs()
        guard session?.requestDisplayResolution(value) == true else { return false }
        pendingResolution = nil
        if savedResolution != .original { rememberResolution(value) }
        return true
    }

    private func rememberResolution(_ value: PCDisplayResolution) {
        guard savesBinding, let pin = activePin, target == address else { return }
        var picture = PCPicturePreference.load(pin, from: preferences)
        picture.resolution = value
        if picture.save(pin, in: preferences) { savedResolution = value }
    }

    @discardableResult
    func changeDisplayStrategy(_ value: PCStrategy, generation: UUID) -> Bool {
        guard generation == inputGeneration, currentTarget, canChangeDisplayStrategy,
              value != strategy, value == .office || displayRate.rawValue >= 1024,
              session?.requestDisplayStrategy(value) == true else { return false }
        strategy = value
        return true
    }

    var canExchangeClipboard: Bool {
        canInput && mode == .desktop && !isTemporary && visit != .selected && fileTarget == nil && features?.clipboard == true
    }

    var canReadClipboardText: Bool {
        canExchangeClipboard && features?.canReadClipboardText == true
    }

    private func validatedCredentials() throws -> (String, Curve25519.Signing.PrivateKey)? {
        guard let pin = activePin else { return nil }
        if isGuest {
            guard let identity = guestIdentity, identity.publicKey.rawRepresentation == activePublicKey else { return nil }
            return (pin, identity)
        }
        guard try store.pin(address) == pin, let bytes = try store.read("ed25519"),
              let identity = try? Curve25519.Signing.PrivateKey(rawRepresentation: bytes),
              identity.publicKey.rawRepresentation == activePublicKey else { return nil }
        return (pin, identity)
    }

    func clipboard(token: UUID) throws -> PCClipboard {
        guard acceptsInput, canExchangeClipboard, actionToken == token else { throw PCClipboardError.denied }
        guard let (pin, identity) = try validatedCredentials() else { throw PCClipboardError.identity }
        let sessionID = connectionID
        let readable = canReadClipboardText
        return PCClipboard(host: address, pin: pin, identity: identity, port: port, preference: activePreference,
                           allowStyled: features?.styledClipboard == true, readingFrom: features,
                           visitor: isGuest) { [weak self] in
            guard let self else { return false }
            return self.connectionID == sessionID && self.actionToken == token && self.acceptsInput &&
                self.canExchangeClipboard && self.activePin == pin && self.canReadClipboardText == readable
        }
    }

    #if os(iOS)
    @Published private(set) var pasteNotice: String?
    private var pasteTask: Task<Void, Never>?
    private var pasteDismissal: Task<Void, Never>?
    private var pasteID = UUID()
    private static weak var mirroringDesktop: Remote?
    private var clipboardRevision: Int?
    // After a desktop copy/cut or a confirmed mobile write, leave the
    // desktop clipboard alone until this device actually copies again.
    // Store only a local change counter for this connection and grant.
    private var desktopPaste: (connection: UUID, grant: UInt, revision: Int)?
    private var clipboardModifiers = Set<UInt16>()
    private var queuedChange: Task<Void, Never>?
    // Reuse the redacted value already owned by the in-flight write. Clear
    // it on every completion, cancellation and foreground change.
    private var writingMirror: (revision: Int, value: PCClipboardValue)?
    private var pasteAfterSync = false
    #if HANDY_ENTRY_CHECK
    var testSyncPending: Bool { writingMirror != nil }
    var testClipboardIsTablet = true
    var testClipboardRevision: (() -> Int)?
    var testClipboardRead: (() -> String?)?
    var testClipboardWrite: ((PCClipboardValue) async throws -> Void)?
    #endif

    private var clipboardEnabled: Bool {
        preferences.object(forKey: "mobile.macClipboard") as? Bool ?? true
    }

    private var localRevision: Int? {
        #if HANDY_ENTRY_CHECK
        // A test must supply its own board. Never consult the developer's.
        return testClipboardRevision?()
        #else
        return UIPasteboard.general.changeCount
        #endif
    }

    private var mayMirror: Bool {
        #if HANDY_ENTRY_CHECK
        guard testClipboardIsTablet else { return false }
        #else
        guard UIDevice.current.userInterfaceIdiom == .pad else { return false }
        #endif
        return busy && savesBinding && activePin != nil && features?.macOS == true &&
            features?.clipboard == true && clipboardEnabled && pasteAllowed(inputGeneration)
    }

    private func stopMirroring() {
        if Self.mirroringDesktop === self { Self.mirroringDesktop = nil }
        clipboardRevision = nil
        queuedChange?.cancel()
        queuedChange = nil
        if writingMirror != nil { cancelPaste() }
    }

    /// Track only changes after the first usable frame. Switching computers
    /// establishes a new baseline. Inactive scenes keep the counter, never text.
    private func reconcileClipboard() {
        guard mayMirror else { return }
        if Self.mirroringDesktop !== self {
            Self.mirroringDesktop?.stopMirroring()
            Self.mirroringDesktop = self
            clipboardRevision = localRevision
        } else {
            clipboardChanged()
        }
    }

    func clipboardPreferenceChanged() {
        stopMirroring()
        if clipboardEnabled { reconcileClipboard() }
    }

    func clipboardChanged() {
        guard Self.mirroringDesktop === self, mayMirror, let revision = localRevision,
              let prior = clipboardRevision, revision != prior, pasteTask == nil else { return }
        queuedChange?.cancel()
        queuedChange = Task { [weak self] in
            // UIPasteboard may batch changes at the end of the current run loop.
            do { try await Task.sleep(nanoseconds: 90_000_000) } catch { return }
            guard let self, Self.mirroringDesktop === self, self.mayMirror,
                  self.pasteTask == nil, self.clipboardRevision == prior,
                  self.localRevision == revision else { return }
            self.clipboardRevision = revision
            #if HANDY_ENTRY_CHECK
            let text = self.testClipboardRead?()
            #else
            let text = DeviceClipboard.newText(at: revision)
            #endif
            guard let text, !text.isEmpty, let value = try? PCClipboardValue(text: text),
                  self.mayMirror, self.localRevision == revision else { return }
            self.submitPaste(value, generation: self.inputGeneration, revision: revision, mirror: true)
        }
    }

    private func pasteStatus(_ message: String?) {
        pasteDismissal?.cancel()
        pasteNotice = message
        guard message != nil else { return }
        pasteDismissal = Task { [weak self] in
            do { try await Task.sleep(nanoseconds: 3_000_000_000) } catch { return }
            self?.pasteNotice = nil
        }
    }

    private func cancelPaste() {
        queuedChange?.cancel()
        queuedChange = nil
        writingMirror = nil
        pasteAfterSync = false
        pasteID = UUID()
        pasteTask?.cancel()
        pasteTask = nil
        if pasteNotice != nil { pasteStatus(nil) }
    }

    private func pasteAllowed(_ token: UUID) -> Bool {
        inputGeneration == token && currentTarget && interactive && mode == .desktop &&
            actionToken == nil && (normalControls || typingDirectly || showingShortcuts)
    }

    /// Observe only keys already accepted for delivery, after user mappings.
    /// Physical keys can span callbacks. Buttons and recipes send whole chords.
    private func observeDesktopKey(_ code: Int, down: Bool) {
        guard mode == .desktop, let key = PCKeys.macKey(code) else { return }
        if PCKeyLayout.modifiers.contains(key) {
            if down { clipboardModifiers.insert(key) } else { clipboardModifiers.remove(key) }
            return
        }
        guard down, key == 8 || key == 7, // C or X
              !clipboardModifiers.isEmpty, let features,
              clipboardModifiers.isSubset(of: features.macOS ? [55, 54] : [59, 62]),
              savesBinding, features.clipboard, let revision = localRevision else { return }
        // A queued mirror or a late receipt from before Copy must not
        // replace the desktop selection or trigger another Paste.
        cancelPaste()
        if Self.mirroringDesktop === self { clipboardRevision = revision }
        desktopPaste = (connectionID, keyboardGrantRevision, revision)
    }

    /// Forward raw Windows Ctrl+V as before unless there was a new mobile
    /// copy during this grant. In particular, do not import pre-session data.
    var needsWindowsClipboardWrite: Bool {
        guard features?.macOS == false, features?.clipboard == true, savesBinding,
              pasteAllowed(inputGeneration), let desktopPaste, desktopPaste.connection == connectionID,
              desktopPaste.grant == keyboardGrantRevision,
              let revision = localRevision else { return false }
        return revision != desktopPaste.revision
    }

    /// A keyboard shortcut follows the latest copy on this desktop. An
    /// explicitly named local button or a UIKit payload always selects this device.
    @discardableResult
    func pasteShortcut(generation: UUID) -> Bool {
        guard pasteAllowed(generation) else { return false }
        if pasteTask == nil, savesBinding, features?.clipboard == true,
           let desktopPaste, desktopPaste.connection == connectionID,
           desktopPaste.grant == keyboardGrantRevision, desktopPaste.revision == localRevision,
           let session {
            pasteStatus(nil)
            PCKeys.chord(RemoteEditingKey.paste.codes(mac: features?.macOS == true)).forEach(session.input)
            return true
        }
        return pasteLocal(generation: generation)
    }

    /// Explicit paste can join a pending write of the same clipboard revision.
    /// An automatic foreground sync never generates a keystroke by itself.
    @discardableResult
    func pasteLocal(generation: UUID, read: (() -> String?)? = nil) -> Bool {
        guard pasteAllowed(generation) else { return false }
        guard pasteTask == nil else {
            // UIKit can deliver the exact text instead of a Paste selector.
            // Swift String equality folds equivalent Unicode spellings, so
            // compare bytes before borrowing a write for that insertion.
            if let mirror = writingMirror, mirror.revision == localRevision, mayMirror, !pasteAfterSync,
               read.map({ $0()?.utf8.elementsEqual(mirror.value.text.utf8) == true }) ?? true {
                pasteAfterSync = true
                return true
            }
            pasteStatus("上一条粘贴还在等待确认")
            return false
        }
        guard savesBinding else {
            pasteStatus("请在已配对的桌面粘贴本机文字")
            return false
        }
        guard features?.clipboard == true else {
            pasteStatus("未获准共享剪贴板，请在被控电脑开启")
            return false
        }
        // The button refers to the live clipboard. UIKit may instead supply
        // literal text, which is an explicit insertion with no revision proof.
        let revision = read == nil ? localRevision : nil
        #if HANDY_ENTRY_CHECK
        let text = (read ?? testClipboardRead)?()
        #else
        let text = (read ?? { DeviceClipboard.localText(from: .general) })()
        #endif
        guard let text, !text.isEmpty else {
            pasteStatus("未读取到本机文字，请检查复制内容和粘贴权限")
            return false
        }
        guard pasteAllowed(generation), savesBinding, features?.clipboard == true else { return false }
        if let revision, localRevision != revision { return false }
        let value: PCClipboardValue
        do { value = try PCClipboardValue(text: text) }
        catch { pasteStatus(PCClipboardError.content.localizedDescription); return false }
        if Self.mirroringDesktop === self, let revision { clipboardRevision = revision }
        submitPaste(value, generation: generation, revision: revision, mirror: false)
        return true
    }

    private func submitPaste(_ value: PCClipboardValue, generation: UUID, revision: Int?, mirror: Bool) {
        let operation = UUID(), connection = connectionID, grant = keyboardGrantRevision
        writingMirror = mirror ? revision.map { ($0, value) } : nil
        pasteAfterSync = !mirror
        let mac = features?.macOS == true
        pasteID = operation
        let current: @MainActor () -> Bool = { [weak self] in
            guard let self else { return false }
            if mirror && (Self.mirroringDesktop !== self || !self.mayMirror) { return false }
            if let revision, self.localRevision != revision { return false }
            return self.connectionID == connection && self.pasteID == operation &&
                self.keyboardGrantRevision == grant && self.pasteAllowed(generation) && self.savesBinding &&
                self.features?.clipboard == true && self.features?.macOS == mac
        }
        pasteStatus(nil)
        pasteTask = Task { [weak self] in
            guard let self else { return }
            defer {
                if self.pasteID == operation {
                    self.pasteTask = nil
                    self.writingMirror = nil
                    self.pasteAfterSync = false
                    self.clipboardChanged()
                }
            }
            guard !Task.isCancelled, current() else { return }
            do {
                #if HANDY_ENTRY_CHECK
                if let test = self.testClipboardWrite { try await test(value) }
                else { try await self.writePaste(value, current: current) }
                #else
                try await self.writePaste(value, current: current)
                #endif
                guard !Task.isCancelled, current(), let session = self.session else { return }
                if let revision { self.desktopPaste = (connection, grant, revision) }
                self.pasteStatus(nil)
                if self.pasteAfterSync {
                    PCKeys.chord(RemoteEditingKey.paste.codes(mac: mac)).forEach(session.input)
                }
            } catch {
                guard !Task.isCancelled, current() else { return }
                self.pasteStatus((error as? PCClipboardError)?.localizedDescription ?? "未确认剪贴板写入，已停止粘贴")
            }
        }
    }

    private func writePaste(_ value: PCClipboardValue, current: @escaping @MainActor () -> Bool) async throws {
        guard current() else { throw PCClipboardError.denied }
        if let connection = session as? PCConnection, try await connection.writeShortClipboard(value) { return }
        guard current(), let (pin, key) = try validatedCredentials(), current() else { throw PCClipboardError.identity }
        let channel = PCClipboard(host: address, pin: pin, identity: key, port: port, preference: activePreference,
                                  current: current)
        try await channel.send(value)
    }

    var routedPaste: () -> Void {
        let generation = inputGeneration, grant = keyboardGrantRevision
        return { [weak self] in
            guard let self, self.keyboardGrantRevision == grant else { return }
            self.pasteShortcut(generation: generation)
        }
    }
    #endif

    func openFiles() {
        guard canOpenFiles, address == target, fileTarget == nil, actionToken == nil else { return }
        do {
            guard let (pin, identity) = try validatedCredentials() else {
                return disconnect("本地配对已更改，请核对设备后重新连接")
            }
            releaseInputs()
            fileTarget = FileTarget(address: address,
                                    client: PCFiles(host: address, pin: pin, identity: identity,
                                                    port: port, preference: activePreference,
                                                    browser: features?.fileBrowser ?? false,
                                                    reportCertificateChanges: !isGuest,
                                                    deviceNames: isGuest ? nil : deviceNames,
                                                    visit: visit), temporary: isGuest)
        } catch { status = "无法访问钥匙串，请检查设备权限" }
    }

    /// Only the frontmost authorized desktop can play the exact chord the
    /// user picked. Keep physical positions out of the generic macro parser.
    @discardableResult
    func sendSavedShortcut(_ button: SavedShortcut, generation: UUID) -> Bool {
        #if os(iOS)
        guard routing.shortcutMode == mode else { return false }
        #else
        guard normalControls else { return false }
        #endif
        return playShortcut(button, generation: generation)
    }

    private func playShortcut(_ button: SavedShortcut, generation: UUID, keycap: Bool = false) -> Bool {
        guard generation == inputGeneration, interactive, currentTarget, !isTemporary,
              actionToken == nil, mode == .desktop || mode == .control,
              let session, let features, button.available(legacyMac: features.legacyMacKeyboard),
              let events = button.events(mac: features.macOS) else { return false }
        #if os(iOS)
        // Preserve custom recipes that deliberately send a literal Ctrl+V.
        let controlV = keycap && features.macOS && (button.keys == [59, 9] || button.keys == [62, 9])
        if mode == .desktop && (button.isPaste || controlV) {
            return pasteShortcut(generation: generation)
        }
        #endif
        events.forEach { forwardInput($0, to: session) }
        return true
    }

    #if os(iOS)
    @discardableResult
    func setPointing(_ value: MobilePointing, generation: UUID) -> Bool {
        guard generation == inputGeneration, acceptsInput, actionToken == nil,
              mode == .desktop, value != mobilePointing else { return false }
        releaseTouchesKeepingBar()
        displayFrames.releaseMouse(reset: true)
        mobilePointing = value
        if !isTemporary { preferences.set(value.rawValue, forKey: "mobilePointing") }
        return true
    }

    func setMouseHover(_ value: Bool, generation: UUID) {
        guard generation == inputGeneration, acceptsInput, actionToken == nil, mode == .desktop,
              mobilePointing == .mouse, value != mouseHover else { return }
        releaseTouchesKeepingBar()
        mouseHover = value
        if !isTemporary { preferences.set(value, forKey: "mobileMouseHover") }
    }

    func setTouchShowsMouse(_ value: Bool, generation: UUID) {
        guard generation == inputGeneration, acceptsInput, actionToken == nil, mode == .desktop,
              mobilePointing == .direct, value != touchShowsMouse else { return }
        touchShowsMouse = value
        if !isTemporary { preferences.set(value, forKey: "mobileShowPointer") }
    }

    func zoomFromTouch(_ zoom: DesktopZoom, generation: UUID) {
        guard generation == inputGeneration, currentTarget, ready, mode.displays, frame != nil,
              !adjustingZoom, !needsResume, actionToken == nil,
              (keyboardOnDesktop ? typingWithPointer : (normalControls || usingFullPad)) else { return }
        desktopZoom = zoom
    }

    /// The shortcut tray owns a separate interval, like direct typing. Opening
    /// and folding it invalidate the canvas and keyboard callbacks behind it.
    @discardableResult
    func beginShortcuts(generation: UUID) -> Bool {
        guard generation == inputGeneration, acceptsInput, !isTemporary, actionToken == nil,
              mode == .desktop || mode == .control else { return false }
        releaseHeldInputs()
        routing.beginShortcuts(mode: mode)
        return true
    }

    func endShortcuts(generation: UUID) {
        guard showingShortcuts, generation == inputGeneration else { return }
        releaseInputs()
    }

    @discardableResult
    func sendShortcut(_ keys: [Int], generation: UUID) -> Bool {
        guard generation == inputGeneration, routing.shortcutMode == mode, interactive,
              currentTarget, !isTemporary, actionToken == nil, let session,
              (1...5).contains(keys.count), keys.allSatisfy({ (1...254).contains($0) }),
              Set(keys.compactMap(PCKeys.macKey)).count == keys.count,
              features?.legacyMacKeyboard != true || keys.allSatisfy(PCKeys.legacyMacSupports) else { return false }
        PCKeys.chord(keys).forEach { forwardInput($0, to: session) }
        return true
    }

    @discardableResult
    func beginFullPad(generation: UUID) -> Bool {
        guard generation == inputGeneration, acceptsInput, actionToken == nil,
              mode == .desktop || mode == .control else { return false }
        releaseHeldInputs()
        routing.beginFullPad()
        return true
    }

    func endFullPad(generation: UUID) {
        guard usingFullPad, generation == inputGeneration else { return }
        releaseInputs()
    }

    /// Only this canvas can route pointer events during a full-screen gesture.
    /// A hardware mouse still targets the visible desktop at absolute coordinates.
    var routedPadInput: (PCInput) -> Void {
        let generation = inputGeneration
        return { [weak self] event in
            guard let self, self.usingFullPad, generation == self.inputGeneration,
                  self.interactive, self.currentTarget, self.mode == .desktop || self.mode == .control else { return }
            switch event {
            case .key, .text: return
            case .move, .click, .scrollAt: guard self.mode == .desktop else { return }
            case .button, .relative, .scroll: break
            }
            self.sendInput(event)
        }
    }

    /// Invalidate touches from behind the compact menu before focusing the draft.
    /// Opening this editor never sends its contents.
    func prepareBatch(generation: UUID) -> UUID? {
        guard generation == inputGeneration, acceptsInput, !isTemporary, actionToken == nil else { return nil }
        releaseInputs()
        return inputGeneration
    }

    /// A short-lived keyboard target. Old touches, draft callbacks and IME
    /// operations must not cross either edge of a direct typing interval.
    private var zoomBeforeTyping: DesktopZoom?
    // Clipboard grants can be withdrawn and restored without ending input.
    // Mirror writes do not change the grant or retire visible buttons.
    private(set) var keyboardGrantRevision: UInt = 0
    // A sheet may retain its original dismissal callback across a system
    // overlay. Bind that callback to this presentation, never to input rights.
    private(set) var keyboardEditorID: UUID?
    // The scroll position lives only for this presentation. Authorization
    // and each individual press always use the current input generation.
    private(set) var keyboardSurfaceID: UUID?
    var computerKeyRoute: UUID? {
        keyboardDock == .computer && acceptsInput && !isTemporary && actionToken == nil ? inputGeneration : nil
    }
    @Published private(set) var keyboardDock = KeyboardDock.hidden {
        didSet {
            keyboardEditorID = keyboardDock.localEditor ? inputGeneration : nil
            keyboardSurfaceID = keyboardDock == .computer ? inputGeneration : nil
        }
    }

    @discardableResult
    func dismissKeyboardEditor(_ id: UUID?) -> Bool {
        guard let id, id == keyboardEditorID, keyboardDock.localEditor else { return false }
        return setKeyboardDock(keyboardDock == .editing ? .bar : .computer, generation: inputGeneration)
    }
    private var restoreKeyboardBar = false

    /// Opening a local tool terminates any drag but does not dismiss the
    /// parked shortcut bar. A background, link or grant change still clears it.
    func releaseTouchesKeepingBar() {
        releaseInputs(keepingKeyboard: keyboardDock == .bar || keyboardDock == .collapsed)
    }

    /// Dismissing the system keyboard is a focus transition, not a disconnect.
    /// Reject late hide callbacks, including ones delivered after switching PCs.
    @discardableResult
    func setKeyboardDock(_ dock: KeyboardDock, generation: UUID) -> Bool {
        guard inputGeneration == generation, mode == .desktop || mode == .control, interactive, currentTarget,
              !isTemporary, actionToken == nil, !showingShortcuts, !usingFullPad,
              dock != .hidden, dock != keyboardDock,
              dock != .appearance || keyboardDock == .computer else { return false }
        switch keyboardDock {
        case .hidden: guard typingDirectly && dock != .collapsed else { return false }
        case .collapsed, .editing: guard dock == .bar else { return false }
        case .computer: guard dock == .bar || dock.localEditor else { return false }
        case .appearance: guard dock == .computer else { return false }
        case .bar: break
        }
        releaseInputs(keepingKeyboard: true)
        keyboardDock = dock
        return true
    }

    /// The extra ISO and JIS positions are a Mac-to-controller negotiation.
    /// Never translate them to a similar printable character on older hosts.
    @discardableResult
    func sendRegionalKey(_ position: UInt16, modifiers: [UInt16], generation: UUID) -> Bool {
        guard generation == inputGeneration, mode == .desktop, keyboardDock == .computer,
              acceptsInput, !isTemporary, actionToken == nil, let session,
              features?.regionalMacKeyboard == true, let code = PCKeys.regionalCode(position),
              modifiers.count <= 4, Set(modifiers).count == modifiers.count,
              modifiers.allSatisfy(PCKeyLayout.modifiers.contains) else { return false }
        var keyboard = PCKeyboard()
        var events = modifiers.flatMap { keyboard.change($0, down: true) }
        guard events.count == modifiers.count else { return false }
        events.append(.key(code, true))
        events.append(.key(code, false))
        events += keyboard.release()
        events.forEach(session.input)
        return true
    }

    @discardableResult
    func sendKeyboardKey(_ button: SavedShortcut, generation: UUID, keycap: Bool = false) -> Bool {
        guard mode == .desktop || mode == .control, routing.directMode == mode ||
                (normalControls && (keyboardDock == .computer || keyboardDock == .bar)) else { return false }
        return playShortcut(button, generation: generation, keycap: keycap)
    }

    @discardableResult
    func beginDirectTyping(generation: UUID) -> Bool {
        guard generation == inputGeneration, acceptsInput, !isTemporary, actionToken == nil else { return false }
        releaseHeldInputs()
        if mode == .desktop {
            zoomBeforeTyping = desktopZoom
            desktopZoom = DesktopZoom()
        }
        routing.reset(directMode: mode)
        return true
    }

    func endDirectTyping(generation: UUID) {
        guard typingDirectly, generation == inputGeneration else { return }
        releaseInputs()
    }

    func sendDirect(_ edit: DirectEdit, generation: UUID) throws -> Bool {
        guard routing.directMode == mode, generation == inputGeneration, interactive, currentTarget,
              !isTemporary, actionToken == nil, let session else { return false }
        switch edit {
        case let .commit(text):
            session.input(try ActionRecipe.textInput(text, textOnly: mode == .text))
        case .key(.enter) where mode == .text:
            session.input(.text("\n"))
        case .key(.paste) where mode == .desktop:
            return pasteShortcut(generation: generation)
        case .pasteText(let text):
            return pasteLocal(generation: generation, read: { text })
        case let .key(key):
            guard mode != .text else { throw ActionRecipe.Failure.textOnly }
            PCKeys.chord(key.codes(mac: features?.macOS == true)).forEach { forwardInput($0, to: session) }
        }
        return true
    }
    #endif

    /// Keep the draft in its owning window until this session can accept the encoded event.
    func sendDraft(_ text: String, generation: UUID) throws -> Bool {
        guard acceptsInput, !isTemporary, let session,
              let event = try routing.draftInput(text, generation: generation, textOnly: mode == .text)
        else { return false }
        session.input(event)
        return true
    }

    func input(_ event: PCInput) {
        guard acceptsInput, actionToken == nil else { return }
        sendInput(event)
    }

    private func forwardInput(_ event: PCInput, to link: any DesktopInputLink) {
        #if os(iOS)
        if case let .key(code, down) = event { observeDesktopKey(code, down: down) }
        #endif
        link.input(event)
    }

    private func sendInput(_ event: PCInput) {
        guard let session else { return }
        #if os(iOS)
        if keyboardOnDesktop && !typingWithPointer {
            switch event {
            case .key, .text: break
            default: return
            }
        }
        if mode == .desktop, mobilePointing == .mouse || usingFullPad {
            if let value = displayFrames.routeMouse(event, hover: mouseHover) { forwardInput(value, to: session) }
            return
        }
        #endif
        forwardInput(event, to: session)
    }

    /// Keep callbacks from an old canvas or touch sequence out of a new link.
    var routedInput: (PCInput) -> Void {
        #if os(iOS)
        // A view can be laid out between the first picture and the input
        // channel's readiness marker. Such a callback must never arm later.
        guard currentTarget, supportsInput else { return { _ in } }
        #endif
        let generation = inputGeneration
        return { [weak self] event in
            guard let self, self.routing.generation == generation else { return }
            self.input(event)
        }
    }

    func releaseInputs() {
        releaseInputs(keepingKeyboard: false)
    }

    private func releaseInputs(keepingKeyboard: Bool) {
        #if os(iOS)
        if typingDirectly, let zoomBeforeTyping, desktopZoom == DesktopZoom(), frame != nil {
            desktopZoom = zoomBeforeTyping
        }
        zoomBeforeTyping = nil
        #endif
        routing.reset()
        releaseHeldInputs(keepingKeyboard: keepingKeyboard)
    }

    private func releaseHeldInputs(keepingKeyboard: Bool = false) {
        #if os(iOS)
        restoreKeyboardBar = false
        if !keepingKeyboard && keyboardDock != .hidden { keyboardDock = .hidden }
        clipboardModifiers.removeAll()
        cancelPaste()
        displayFrames.releaseMouse()
        #endif
        session?.releaseInputs()
    }

    @discardableResult
    func beginActions(at page: RemoteActionPage = .recipes, generation: UUID? = nil) -> UUID? {
        let expected = generation ?? inputGeneration
        guard expected == inputGeneration, acceptsInput, actionToken == nil, !isTemporary,
              page != .clipboard || canExchangeClipboard else { return nil }
        #if os(macOS)
        guard controllerWindow?.makeFirstResponder(nil) == true, acceptsInput,
              expected == inputGeneration, actionToken == nil,
              page != .clipboard || canExchangeClipboard else { return nil }
        #else
        let fromKeyboard = keyboardDock == .bar || keyboardDock == .computer
        #endif
        releaseHeldInputs()
        #if os(iOS)
        restoreKeyboardBar = fromKeyboard
        #endif
        return routing.beginActions(at: page)
    }

    func sendActions(_ events: [PCInput], token: UUID) -> Bool {
        guard acceptsInput, !isTemporary, let session,
              routing.permits(events, token: token, textOnly: mode == .text) else { return false }
        if features?.legacyMacKeyboard == true {
            for case let .key(code, _) in events where !PCKeys.legacyMacSupports(code) { return false }
        }
        events.forEach { forwardInput($0, to: session) }
        return true
    }

    func endActions(token: UUID) {
        guard actionToken == token else { return }
        #if os(iOS)
        let restore = restoreKeyboardBar && (mode == .desktop || mode == .control) && currentTarget && interactive
        #endif
        releaseInputs()
        #if os(iOS)
        if restore { keyboardDock = .bar }
        #endif
    }

    // PCConnection emits restored only after validating the saved binding
    // and receiving fresh controls or a new frame. Old callbacks were retired
    // by releaseInputs(). Never resume a guest, a lab trial or a stale route.
    private func resumeVerifiedSession() {
        defer { applySavedResolution() }
        guard !backgrounded, savesBinding, inputPaused, ready, target == address,
              activePreference == preference, session != nil else { return }
        #if os(iOS)
        guard !backgrounded, foreground else { return }
        #endif
        session?.resumeInput()
        inputPaused = false
    }

    func resumeInput() {
        guard needsResume, foreground, fileTarget == nil else { return }
        session?.resumeInput()
        inputPaused = false
        applySavedResolution()
    }

    func chord(_ keys: [Int]) {
        PCKeys.chord(keys).forEach(input)
    }
}
