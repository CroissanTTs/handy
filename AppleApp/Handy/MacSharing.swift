#if os(macOS)
import ApplicationServices
import OfficeDisplayCore
import ScreenCaptureKit
import Security
import ServiceManagement
import SwiftUI

enum MacScroll {
    static func event(vertical: Int, horizontal: Int, at location: CGPoint? = nil) -> CGEvent? {
        guard let v = Int16(exactly: vertical), let h = Int16(exactly: horizontal) else { return nil }
        // A positive PC horizontal delta moves the viewport right. Quartz uses the opposite sign.
        let event = CGEvent(scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 2,
                            wheel1: Int32(v), wheel2: -Int32(h), wheel3: 0)
        if let location { event?.location = location }
        return event
    }
}

@MainActor
protocol MacListener: AnyObject {
    var pointerEpoch: UInt64 { get }
    var certificateFingerprint: String { get }
    var pairings: MacPairings? { get }
    var primaryAllowsInput: Bool { get }
    var primaryIsPairedViewer: Bool { get }
    var primaryHasPairedControl: Bool { get }
    func remember(_ id: UUID) throws
    func applyCurrentScope(to peer: MacPairings.Peer) throws
    var temporaryAccess: MacTemporaryAccess? { get }
    func allowTemporarily(_ id: UUID, access: MacTemporaryAccess)
    func endTemporaryAccess()
    func forget(_ key: String) throws
    func start()
    func displayChanged()
    func surfaceAvailable()
    func refreshDesktop()
    func lockForStatus()
    func protectDesktop(capture: @escaping MacReceiver.Capture) -> Bool
    func restoreDesktop(pairings: MacPairings) throws
    func stop()
    func inviteController()
    func revokeController()
    func revokeClipboard()
    func decide(_ id: UUID, allow: Bool)
}

extension MacReceiver: MacListener {}

private enum HandyMicPackage {
    /// Trust only the fixed, sealed resource inside this signed app. Never open a download,
    /// a peer-supplied path or a replacement file reached through a symlink.
    static func verified() async -> URL? {
        let flags = SecCSFlags(rawValue: 0)
        var code: SecCode?, app: SecStaticCode?, requirement: SecRequirement?
        let rule = "anchor apple generic and identifier \"org.lanremote.handy.mac\""
        guard let resources = Bundle.main.resourceURL,
              let package = Bundle.main.url(forResource: "HandyMicrophone", withExtension: "pkg"),
              package.resolvingSymlinksInPath() == resources.resolvingSymlinksInPath()
                .appendingPathComponent("HandyMicrophone.pkg"),
              (try? package.resourceValues(forKeys: [.isRegularFileKey]))?.isRegularFile == true,
              SecCodeCopySelf(flags, &code) == errSecSuccess, let code,
              SecCodeCopyStaticCode(code, flags, &app) == errSecSuccess, let app,
              SecRequirementCreateWithString(rule as CFString, flags, &requirement) == errSecSuccess, let requirement,
              SecStaticCodeCheckValidity(app, SecCSFlags(rawValue: kSecCSStrictValidate), requirement) == errSecSuccess
        else { return nil }
        return package
    }
}

@available(macOS 14, *)
private struct HandyMicSettings: View {
    @ObservedObject var sharing: MacSharingSession
    @State private var confirm = false
    var body: some View {
        Section("Handy 麦克风") {
            Toggle("接收已配对控制端的声音", isOn: Binding(
                get: { sharing.microphone != nil }, set: sharing.enableMicrophone
            ))
            .disabled(sharing.checkingMicrophone || (!sharing.canRegisterMicrophone && sharing.microphone == nil))
            .accessibilityIdentifier("share.microphone")
            if sharing.receivingMicrophone {
                Label("正在接收，关闭上方开关可立即停止", systemImage: "mic.fill").foregroundStyle(.orange)
            } else if !sharing.canRegisterMicrophone && !sharing.checkingMicrophone && sharing.microphone == nil {
                Text("请在本机解锁且没有远控会话时启用。").font(.caption)
            }
            Text("在会议或录音软件里选择「Handy 麦克风」。每次连接都从静音开始，不会播放声音或更换本机默认设备。")
                .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            if sharing.checkingMicrophone { ProgressView().controlSize(.small) }
            if let hint = sharing.microphoneHint {
                Text(hint).font(.callout).fixedSize(horizontal: false, vertical: true)
                if sharing.microphone == nil {
                    HStack {
                        if sharing.needsMicrophoneRegistration {
                            Button("注册内置设备…") { confirm = true }.disabled(!sharing.canRegisterMicrophone)
                                .accessibilityIdentifier("share.registerMicrophone")
                        }
                        Button("重新检测") { sharing.enableMicrophone(true) }
                            .disabled(!sharing.canRegisterMicrophone)
                    }
                }
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            sharing.returnedFromInstaller()
        }
        .alert("注册 Handy 麦克风？", isPresented: $confirm) {
            Button("取消", role: .cancel) {}
            Button("打开系统安装器") { sharing.registerMicrophone() }
        } message: {
            Text("组件已内置，无需下载。安装器会请求管理员批准，将输入设备注册到这台 Mac。关闭接收会停止声音，设备仍会保留。")
        }
    }
}

/// The same session policy controls the picture and hit testing. Never
/// forward input into a window hidden from the current viewer.
struct MacInputBoundary {
    var primaryReview = false
    var companion: MacCompanionState = .closed
    var keyWindow = false
    var allowsHandy = false

    var blocksPointer: Bool {
        if case .review = companion { return true }
        return primaryReview
    }
    var blocksKeyboard: Bool { blocksTarget(isHandyWindow: keyWindow) }

    func blocksTarget(isHandyWindow: Bool) -> Bool {
        blocksPointer || (isHandyWindow && !allowsHandy)
    }
}

/// A local pairing sheet can belong to another Handy window. Track its
/// lifetime without retaining the window, a device identity or a code.
@MainActor
final class MacPrivatePresentation {
    static let shared = MacPrivatePresentation()
    private struct Owner { weak var value: AnyObject? }
    private var owners = [ObjectIdentifier: Owner]()
    private let now: () -> TimeInterval
    private var revision: UInt64 = 0
    private var showing = false
    private var hiddenUntil: TimeInterval = 0

    init(now: @escaping () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }) {
        self.now = now
    }

    func update(_ owner: AnyObject, sensitive: Bool) {
        owners[ObjectIdentifier(owner)] = sensitive ? Owner(value: owner) : nil
        refresh()
    }

    private func refresh() {
        if !owners.isEmpty { owners = owners.filter { $0.value.value != nil } }
        let active = !owners.isEmpty
        guard showing != active else { return }
        showing = active
        revision &+= 1
        // A dismissed sheet may still be animating in WindowServer.
        if !showing { hiddenUntil = now() + 1 }
    }

    var visibleRevision: UInt64? {
        refresh()
        return !showing && now() >= hiddenUntil ? revision : nil
    }
}

/// A feed cannot outlive a change of viewer, display, application or
/// authorization UI, even if a sheet opens and closes between two frames.
struct MacCaptureScope: Equatable {
    let session: UUID
    let geometry: MacCaptureGeometry
    let processes: Set<pid_t>
    var sharedProcess: pid_t?
    var privacyRevision: UInt64 = 0

    var exposesHandy: Bool {
        guard let sharedProcess else { return false }
        return processes == [sharedProcess]
    }

    func keepsPrivate(_ pid: pid_t) -> Bool {
        !exposesHandy || pid != sharedProcess
    }

    func canExclude(_ excluded: Set<pid_t>) -> Bool {
        if exposesHandy { return excluded.isEmpty }
        return !processes.isEmpty && processes.isSubset(of: excluded)
    }

    func canStream(excluding excluded: Set<pid_t>) -> Bool {
        processes.count == 1 && (exposesHandy ? excluded.isEmpty : processes == excluded)
    }
}

struct MacSharingPermissions: Equatable {
    var screen = false
    var input = false

    static func current() -> Self {
        Self(screen: CGPreflightScreenCaptureAccess(), input: AXIsProcessTrusted())
    }
}

enum MacSharingBlock: String {
    case nothing = "请先选择主屏幕、键鼠或文件传输。"
    case screen = "Handy 尚未获得录屏权限。请允许录屏，或取消共享主屏幕。"
    case input = "Handy 尚未获得辅助功能权限。只看画面时可关掉键鼠和文字输入。"
}

struct MacSharingAccess {
    let display, control: Bool
    let folder: URL?
    var deviceFiles = false
    var fileWrite = false
    var clipboard = false

    func blocker(screen: @autoclosure () -> Bool, input: @autoclosure () -> Bool) -> MacSharingBlock? {
        guard display || control || folder != nil || deviceFiles else { return .nothing }
        if display && !screen() { return .screen }
        if control && !input() { return .input }
        return nil
    }

    func canStart(screen: @autoclosure () -> Bool, input: @autoclosure () -> Bool) -> Bool {
        blocker(screen: screen(), input: input()) == nil
    }

    var permissions: String {
        var access = [String]()
        if display { access.append("查看主屏幕") }
        if control { access.append(display ? "使用键鼠和文字输入（可单独控制）" : "使用键鼠和文字输入（不共享画面）") }
        if display && control && clipboard { access.append("主设备可读写剪贴板") }
        let permission = fileWrite ? "浏览、下载并新增文件" : "浏览和下载文件（只读）"
        if deviceFiles { access.append("在本机可访问的卷中" + permission) }
        if let folder { access.append("在「\(folder.lastPathComponent)」及子目录中" + permission) }
        return access.joined(separator: "，")
    }

    // Map logical display bounds to a valid v3 coordinate space. Never change the display mode.
    static func inputSize(_ size: CGSize) -> (Int, Int)? {
        let w = size.width, h = size.height
        guard w >= 1, h >= 1, (w * h).isFinite else { return nil }
        let scale = min(1, 4096 / max(w, h), sqrt(8_847_360 / (w * h)))
        return (max(1, Int(w * scale)), max(1, Int(h * scale)))
    }
}

struct MacHostSetup {
    var automatic = false
    let sharedFolder: URL?
    var deviceFiles = false
    var fileWrite = false
    let allowDisplay: Bool
    let allowInput: Bool
    var clipboard: MacClipboardAccess?
    let controllerSize: MacReceiver.ControllerSize
    let readCursor: MacReceiver.ReadCursor
    var caretSource: MacCaretSource? = nil
    let cadence: MacStreamCadence
    let deviceKind: PCDeviceKind?
    let recognized: MacReceiver.Recognition
    var onDisplayPause: (Bool) -> Void = { _ in }
    var onDisplayWake: () -> Void = {}
    var onLoginInput: (UUID, PCInput) -> Void = { _, _ in }
    var onDesktopConflict: (PCDesktopConflict) -> Void = { _ in }
    let capture: MacReceiver.Capture
    let input: MacReceiver.Input
    let event: (MacHostEvent) -> Void

    @MainActor
    func open() throws -> any MacListener {
        let identity = try MacHostAccess.shared.identity(automatic: automatic)
        let book = deviceKind == nil ? nil : try Devices.receiverPairings(host: identity.fingerprint, quiet: automatic)
        return try MacReceiver(identity: identity, sharedFolder: sharedFolder,
                               deviceFiles: deviceFiles, fileWrite: fileWrite, allowDisplay: allowDisplay,
                               allowInput: allowInput, clipboard: clipboard, controllerSize: controllerSize,
                               readCursor: readCursor, caretSource: caretSource,
                               cadence: cadence, deviceKind: deviceKind, recognized: recognized,
                               deviceNames: deviceKind == nil ? nil : Devices.directory, pairings: book,
                               onDisplayPause: onDisplayPause, onDisplayWake: onDisplayWake,
                               onLoginInput: onLoginInput,
                               onDesktopConflict: onDesktopConflict,
                               capture: capture, input: input, event: event)
    }
}

struct MacConnectionRefusal {
    let reason: PCDesktopConflict
    let time = Date()

    var detail: String {
        switch reason {
        case .active: return "当时已有桌面正在使用。可以切回原窗口，或先断开原桌面。"
        case .paused: return "当时有桌面在后台保持连接。请在原设备切回或关闭标签。"
        case .controller: return "当时已有设备使用键鼠。请先结束原来的仅控制会话。"
        case .approval: return "当时正在核对另一个连接请求。处理后可以重试。"
        case .temporary: return "当时有临时授权。结束临时连接后可以重试。"
        case .transfer: return "当时另一台设备正在传输文件。传输完成后可以重试。"
        case .transition: return "当时原连接正在建立或释放。稍后可以重试，无需重新配对。"
        case .unspecified: return "当时桌面正在使用，稍后可以重试。"
        }
    }
}

@available(macOS 14, *)
@MainActor
final class MacSharingSession: ObservableObject {
    @Published private(set) var receiver: (any MacListener)?
    @Published private(set) var listening = false
    @Published private(set) var lastRefusal: MacConnectionRefusal?

    func dismissRefusal() { lastRefusal = nil }
    @Published private(set) var systemAccess = MacSharingPermissions()
    @Published var showInvitation = false {
        didSet { updatePrivatePresentation() }
    }
    let announcement = NearbyAnnouncement()
    @Published var review: (UUID, String, String)? {
        didSet {
            updatePrivatePresentation()
            if oldValue?.0 != review?.0 && excludesFiles { excludesFiles = false }
        }
    }
    @Published private(set) var excludesFiles = false
    @Published private(set) var companion: MacCompanionState = .closed {
        didSet { updatePrivatePresentation() }
    }

    private func updatePrivatePresentation() {
        let approval = MacInputBoundary(primaryReview: review != nil, companion: companion)
        MacPrivatePresentation.shared.update(self, sensitive: showInvitation || approval.blocksPointer)
    }
    @Published private(set) var primaryDevice: SessionDevice?
    @Published private(set) var secondDevice: SessionDevice?
    private let preferences: UserDefaults
    private var listenerID: UUID?
    private(set) var appOwned = false
    @Published var requestsSharing = false
    @Published private(set) var paired: [MacPairings.Peer] = []
    @Published private(set) var temporaryAccess: MacTemporaryAccess?
    private var savedPairings: MacPairings?
    @Published var pairingNotice: String?
    @Published var automaticReception: Bool {
        didSet {
            if appOwned { preferences.set(automaticReception, forKey: Self.autoKey) }
            if !automaticReception {
                if startupRetry != nil { note = "接收已关闭" }
                cancelStartupRetry()
                waitingForAccess = false
                resumeAfterWake = false
                stopLockedListener()
            }
        }
    }
    @Published private(set) var protected = false
    @Published var powerPolicy: MacHostPower.Policy {
        didSet {
            guard appOwned else { return }
            preferences.set(powerPolicy.rawValue, forKey: Self.powerKey)
            updateAvailability()
        }
    }
    private static let powerKey = "Handy.receiver.availability.v1"
    private static let desktopPowerKey = "Handy.receiver.keepDesktopAwake.v1"
    @Published var keepDesktopAwake: Bool {
        didSet {
            guard appOwned else { return }
            preferences.set(keepDesktopAwake, forKey: Self.desktopPowerKey)
            updateAvailability()
        }
    }
    private let power: MacHostPower?
    @Published private(set) var preventingIdleSleep = false
    private var console = MacConsoleState()
    private var transition: MacReceptionTransition?
    @Published private(set) var lastTransition: MacReceptionTransition.Result?
    private let inspectConsole: (@MainActor () -> MacConsoleState.Snapshot)?
    private var recheckConsole: Task<Void, Never>?
    private static let keychainDelaysMS = [250, 750, 2_000]
    private var unlockRetry: Task<Void, Never>?
    private var startupRetry: Task<Void, Never>?
    private var sleepingPicture: HostPicture?
    private static let loginKey = "Handy.receiver.loginScreen.v1"
    var canEditLoginAccess: Bool { !protected && !(streaming && canReceiveInput) }
    @Published var loginAccess: MacLoginAccess {
        didSet {
            guard appOwned, oldValue != loginAccess else { return }
            preferences.set(loginAccess.rawValue, forKey: Self.loginKey)
            stopLogin()
            if protected {
                receiver?.refreshDesktop()
                updateLogin()
            }
        }
    }
    private let makeLoginStream: (@MainActor (MacScreenRequests) -> any MacLoginStream)?
    private lazy var screenRequests = MacScreenRequests(
        paused: { [weak self] in self?.captureNeedsAttention != false },
        pause: { [weak self] in self?.captureNeedsAttention = true })
    private var loginStream: (any MacLoginStream)?
    private var loginID: UUID?
    private var loginPicture: HostPicture?
    private var loginNotice: MacPrivacyFrame.Action = .preparing
    private(set) var lastCover: MacPrivacyFrame.Action?
    private(set) var lastLoginCheck: Date?
    @Published private(set) var lastLoginResult: MacLoginResult? {
        didSet { lastLoginCheck = lastLoginResult == nil ? nil : Date() }
    }
    // A system stop or refusal can coexist with a positive preflight. Do
    // not turn a wake, tab change or incoming reconnect into another ask.
    @Published private(set) var captureNeedsAttention = false {
        didSet {
            guard appOwned, !synthetic, oldValue != captureNeedsAttention else { return }
            // Remember only a pause. A local resume never grants macOS access.
            if captureNeedsAttention { preferences.set(true, forKey: Self.capturePauseKey) }
            else { preferences.removeObject(forKey: Self.capturePauseKey) }
        }
    }
    private static let capturePauseKey = "Handy.receiver.capturePaused.v1"
    private var loginDeadline: Task<Void, Never>?
    private var loginAttempts = 0
    private var loginAttemptTime: ContinuousClock.Instant?
    private var displayPaused = false
    @Published private(set) var displayAsleep = false
    private let reloadPairings: (String) throws -> MacPairings
    private var protectOnWake = false
    private static let autoKey = "Handy.receiver.auto.v1"
    private static let scopeKey = "Handy.receiver.scope.v1"
    enum Pause { case locked, sleep, switched }
    private var pauses = Set<Pause>()
    private var lockedListener: (any MacListener)?
    private var waitingForAccess = false
    private var resumeAfterWake = false
    private var opening = false
    private var cancelledStart = false
    weak var menuBar: MacMenuBar?
    private var streaming = false

    private var menuStatus: MacMenuBar.State {
        if protected { return .protected }
        if review != nil { return .review }
        if case .review = companion { return .review }
        if synthetic { return .synthetic }
        if streaming || transfers > 0 { return .sharing }
        return listening ? .waiting : .starting
    }
    @Published private(set) var resizing = false
    @Published var control = false
    @Published var clipboard = false
    private static let microphoneKey = "Handy.receiver.microphone.v1"
    @Published private(set) var microphone: MacMicDevice?
    @Published private(set) var receivingMicrophone = false
    @Published private(set) var checkingMicrophone = false
    @Published private(set) var microphoneHint: String?
    @Published private(set) var needsMicrophoneRegistration = false
    private var installerPending = false
    private var microphoneCheck: UUID?

    var canRegisterMicrophone: Bool {
        appOwned && !synthetic && !protected && !opening && !checkingMicrophone &&
            (receiver == nil || idleListener)
    }

    func enableMicrophone(_ value: Bool) {
        guard appOwned, !synthetic, !value || canRegisterMicrophone else { return }
        configureMicrophone(value, restoring: false)
    }

    private func configureMicrophone(_ value: Bool, restoring: Bool) {
        installerPending = false
        needsMicrophoneRegistration = false
        microphoneCheck = nil
        checkingMicrophone = false
        microphoneHint = nil
        if !value {
            microphone = nil
            preferences.removeObject(forKey: Self.microphoneKey)
            (receiver as? MacReceiver)?.setMicrophone(nil)
            receivingMicrophone = false
            return
        }
        guard display, control, !protected else { return }
        let token = UUID()
        microphoneCheck = token
        checkingMicrophone = true
        Task { [weak self] in
            let result = await MacMicDevice.discover()
            guard let self, self.microphoneCheck == token else { return }
            self.checkingMicrophone = false
            guard self.appOwned, !self.synthetic, self.display, self.control, !self.protected else { return }
            guard restoring || self.canRegisterMicrophone else { return }
            switch result {
            case .missing:
                self.needsMicrophoneRegistration = true
                self.microphoneHint = "首次使用请注册内置设备。完成后返回 Handy 检测。"
            case .invalidSignature:
                self.microphoneHint = "无法验证已安装设备的来源，接收已关闭。请检查 Handy 与组件的签名。"
            case .notLoaded:
                self.microphoneHint = "设备已注册，系统尚未加载。请稍后重新检测，或在方便时重新启动 Mac。"
            case .unavailable:
                self.microphoneHint = "设备已加载，但暂不能写入声音。请确认没有其他 Handy 正在使用，稍后重新检测。"
            case .ready(let device):
                self.microphone = device
                self.preferences.set(true, forKey: Self.microphoneKey)
                (self.receiver as? MacReceiver)?.setMicrophone(device)
                if self.streaming { self.microphoneHint = "已启用。控制端下次连接时可选择麦克风。" }
            }
        }
    }

    func returnedFromInstaller() {
        guard installerPending, canRegisterMicrophone else { return }
        installerPending = false
        enableMicrophone(true)
    }

    func registerMicrophone() {
        guard canRegisterMicrophone, needsMicrophoneRegistration else { return }
        checkingMicrophone = true
        Task { [weak self] in
            let package = await HandyMicPackage.verified()
            guard let self else { return }
            self.checkingMicrophone = false
            guard self.canRegisterMicrophone else { return }
            guard let package else {
                self.microphoneHint = "此构建未包含可验证的内置麦克风组件。"
                return
            }
            let installer = URL(fileURLWithPath: "/System/Library/CoreServices/Installer.app")
            NSWorkspace.shared.open([package], withApplicationAt: installer, configuration: .init()) {
                [weak self] _, error in
                Task { @MainActor in
                    self?.installerPending = error == nil
                    self?.microphoneHint = error == nil
                        ? "请在系统安装器中确认，完成后点「重新检测」。若仍未识别，可在方便时重新启动 Mac。"
                        : "未能打开系统安装器，麦克风保持关闭。"
                }
            }
        }
    }
    @Published var display = true
    @Published var folder: URL?
    @Published var deviceFiles = false
    @Published var fileWrite = false
    @Published var transfers = 0
    @Published private(set) var metrics: MacHostMetrics?
    @Published private(set) var synthetic = false
    private let pattern = SyntheticDesktop()
    @Published var note = "接收已关闭"
    private var approved = false
    private var dimensions = CGSize.zero
    @Published var captureLimit = MacCaptureLimit.fullHD
    @Published private(set) var captured: MacCaptureGeometry?
    @Published var cadence = MacStreamCadence.smooth
    private var activeFeed: (id: UUID, scope: MacCaptureScope, source: MacDisplayFeed)?
    private var captureSession: UUID? { didSet { stopFeed() } }
    private var shownHandyRevision: UInt64?
    private var displayID: CGDirectDisplayID?
    private var controllerOnly = false
    private var keys = MacKeyState()
    private var sharedText: MacClipboardSource? {
        #if HANDY_ENTRY_CHECK
        return nil
        #else
        guard !synthetic else { return nil }
        return DeviceClipboard.syncSource(board: .general) { [weak self] in
            guard let self else { return false }
            return self.clipboard && self.approved && self.streaming && self.canReceiveInput &&
                !self.synthetic && !self.protected && !self.console.protected && !self.displayPaused &&
                self.review == nil && self.temporaryAccess == nil && self.companion == .closed
        }
        #endif
    }
    private lazy var selectionCopy = MacClipboardCopy(canRead: {
        DeviceClipboard.allowsSelection(NSPasteboard.general.types ?? [])
    }) { [weak self] in
        guard let self, self.clipboard, self.approved, self.streaming, self.canReceiveInput,
              !self.synthetic, !self.protected, !self.displayAsleep, !self.displayPaused,
              self.review == nil, self.companion == .closed, self.temporaryAccess == nil,
              let app = NSWorkspace.shared.frontmostApplication, app.isActive,
              app.processIdentifier != getpid() else { return nil }
        return (NSPasteboard.general.changeCount, app.processIdentifier)
    }
    private var buttons = MacPointerButtons()
    private let open: @MainActor (MacHostSetup) throws -> any MacListener
    private let checkPermissions: @MainActor () -> MacSharingPermissions

    init(preferences: UserDefaults = .standard,
         power: MacHostPower? = nil,
         inspectConsole: (@MainActor () -> MacConsoleState.Snapshot)? = nil,
         reloadPairings: @escaping @MainActor (String) throws -> MacPairings = {
             try Devices.receiverPairings(host: $0, quiet: true)
         },
         checkPermissions: @escaping @MainActor () -> MacSharingPermissions = MacSharingPermissions.current,
         makeLoginStream: (@MainActor (MacScreenRequests) -> any MacLoginStream)? = nil,
         open: @escaping @MainActor (MacHostSetup) throws -> any MacListener) {
        self.preferences = preferences
        captureNeedsAttention = preferences.bool(forKey: Self.capturePauseKey)
        self.power = power
        self.inspectConsole = inspectConsole
        self.makeLoginStream = makeLoginStream
        loginAccess = preferences.string(forKey: Self.loginKey).flatMap(MacLoginAccess.init) ?? .wake
        self.reloadPairings = reloadPairings
        powerPolicy = preferences.string(forKey: Self.powerKey).flatMap(MacHostPower.Policy.init) ?? .receiving
        keepDesktopAwake = preferences.object(forKey: Self.desktopPowerKey) as? Bool ?? true
        automaticReception = preferences.object(forKey: Self.autoKey) as? Bool ?? true
        self.checkPermissions = checkPermissions
        self.open = open
        power?.onIdleProtectionChanged = { [weak self] active in
            self?.preventingIdleSleep = active
        }
    }

    // This listener belongs to the signed-in user. Locking the desktop retains
    // that session, but logout and reboot end it. No pre-login service exists.
    // Never read the keychain to draw this view.
    enum DesktopReception: String {
        case stopped = "接收未开启"
        case starting = "接收正在启动"
        case waitingForIdentity = "正在等待登录钥匙串"
        case identityRequired = "请在本机点「开始接收」并检查钥匙串"
        case protected = "桌面受保护"
        case screen = "需要录屏权限"
        case input = "需要辅助功能权限"
        case scope = "需共享主屏幕并允许键鼠控制"
        case capturePaused = "需在本机恢复屏幕共享"
        case noController = "尚无获准控制桌面的配对设备"
        case busy = "正在处理其他连接"
        case listening = "当前已开启接收，已授权设备可免确认接入"
    }

    var desktopReception: DesktopReception {
        guard appOwned, !synthetic else { return .stopped }
        if protected || !pauses.isEmpty { return .protected }
        if captureNeedsAttention { return .capturePaused }
        if startupRetry != nil { return .waitingForIdentity }
        guard systemAccess.screen else { return .screen }
        guard systemAccess.input else { return .input }
        if waitingForAccess && blockedBy == nil { return .identityRequired }
        guard display, control else { return .scope }
        guard listening else { return opening || receiver != nil ? .starting : .stopped }
        guard paired.contains(where: { $0.display && $0.input }) else { return .noController }
        return idleListener ? .listening : .busy
    }

    enum StartupStatus: String {
        case automatic = "自动启动并尝试接收"
        case manualReception = "自动启动，需手动开启接收"
        case manual = "需手动打开 Handy"
        case pending = "登录项待系统批准"
        case unavailable = "登录项不可用"
    }

    func startupStatus(_ item: MacLoginItem.Status) -> StartupStatus {
        switch item {
        case .enabled: return automaticReception ? .automatic : .manualReception
        case .requiresApproval: return .pending
        case .notRegistered: return .manual
        default: return .unavailable
        }
    }

    /// Only the application-owned host uses startup preferences. Extra
    /// windows, layout fixtures and synthetic listeners never enroll here.
    func launch(in menu: MacMenuBar) {
        guard !appOwned else { return }
        appOwned = true
        menuBar = menu
        if automaticReception { startWithKeychainRetry() }
        else { refreshPermissions(); loadScope() }
    }

    private func loadScope() {
        let scope = preferences.dictionary(forKey: Self.scopeKey)
        display = scope?["display"] as? Bool ?? true
        control = scope?["input"] as? Bool ?? systemAccess.input
        folder = nil
        // A complete old desktop preset predates the extra switches. Only
        // this known shape can use the fresh-install defaults. Partial, invalid
        // and intentionally restricted presets retain their narrower scope.
        let originalDesktop = scope?.count == 2 && scope?["display"] as? Bool == true &&
            scope?["input"] as? Bool == true
        let useDefaults = scope == nil || originalDesktop
        deviceFiles = scope?["deviceFiles"] as? Bool ?? useDefaults
        fileWrite = deviceFiles && (scope?["fileWrite"] as? Bool ?? useDefaults)
        clipboard = display && control && (scope?["clipboard"] as? Bool ?? useDefaults)
        if appOwned, !synthetic, microphone == nil, !checkingMicrophone, preferences.bool(forKey: Self.microphoneKey) {
            configureMicrophone(true, restoring: true)
        }
    }

    func allowAll() {
        guard receiver == nil, !opening, !synthetic else { return }
        display = true
        control = true
        deviceFiles = true
        fileWrite = true
        clipboard = true
    }

    private func saveScope() {
        guard appOwned, !synthetic, display || control else { return }
        preferences.set(["display": display, "input": control, "deviceFiles": deviceFiles,
                         "fileWrite": deviceFiles && fileWrite, "clipboard": display && control && clipboard],
                        forKey: Self.scopeKey)
    }

    func revokeClipboard() {
        receiver?.revokeClipboard()
        clipboard = false
        saveScope()
    }

    private func startAutomatically() {
        guard receiver == nil, !opening, pauses.isEmpty else { return }
        refreshPermissions()
        loadScope()
        waitingForAccess = blockedBy != nil
        if let blockedBy {
            note = blockedBy.rawValue
            return
        }
        start(synthetic: false, automatic: true)
    }

    // At login or on wake the console can become active before the login
    // keychain is ready. A menu bar app may never be activated again.
    // Retry only a quiet keychain failure, never a permission or identity change.
    private func startWithKeychainRetry(attempt: Int = 0) {
        startAutomatically()
        guard receiver == nil, automaticReception, waitingForAccess, blockedBy == nil,
              !cancelledStart, attempt < Self.keychainDelaysMS.count else { return }
        let delay = Self.keychainDelaysMS[attempt]
        note = "正在恢复接收，等待钥匙串就绪"
        startupRetry = Task { @MainActor [weak self] in
            do { try await Task.sleep(for: .milliseconds(delay)) } catch { return }
            guard let self, !Task.isCancelled else { return }
            self.startupRetry = nil
            if let inspect = self.inspectConsole { self.consoleChanged(.check, snapshot: inspect()) }
            guard self.pauses.isEmpty, self.waitingForAccess, self.automaticReception, self.receiver == nil else { return }
            self.startWithKeychainRetry(attempt: attempt + 1)
        }
    }

    private func cancelStartupRetry() {
        startupRetry?.cancel()
        startupRetry = nil
    }

    func checkAfterActivation() {
        guard appOwned, !synthetic, !opening, pauses.isEmpty else { return }
        refreshPermissions()
        if receiver != nil, let reason = blockedBy {
            stop()
            note = reason.rawValue
            waitingForAccess = automaticReception
        } else if waitingForAccess, automaticReception, blockedBy == nil, startupRetry == nil {
            startAutomatically()
        }
    }

    func windowClosed() {
        if !appOwned || synthetic { stop() }
    }

    /// The system lock and display power are independent. Never promote a
    /// wake, transport ping or remote action into an authenticated unlock.
    func consoleChanged(_ event: MacConsoleState.Signal, snapshot: MacConsoleState.Snapshot? = nil) {
        guard appOwned else { return }
        let state = snapshot ?? inspectConsole?() ?? .current()
        if event == .foregroundChanged {
            selectionCopy.cancel()
            // A lock can arrive as a foreground transition before or
            // instead of the distributed screen-lock notification.
            if !console.protected && state.active && state.dataAvailable &&
                !state.lockReported && !state.systemLoginActive { return }
        }
        let wasAsleep = displayAsleep, wasProtected = protected
        let restricted = console.update(event, state)
        if wasAsleep != console.displayAsleep {
            buttons.cancelClicks()
            displayAsleep = console.displayAsleep
            sleepingPicture = nil
        }
        trackTransition()
        if restricted { suspend(.locked) } else { resume(.locked) }
        if protected {
            // A power change must cancel an in-flight sample even before the
            // first protected cover is rendered. A real login image is retired
            // by updateLogin below, so the transition needs only one fence.
            if wasProtected && wasAsleep != displayAsleep && loginPicture == nil {
                lastCover = nil
                receiver?.refreshDesktop()
            }
            updateLogin()
        }
        finishTransition()
        if !restricted && !displayAsleep {
            cancelConsoleCheck()
        } else if event == .unlocked || event == .dataAvailable || event == .activated ||
                    (event == .foregroundChanged && console.confirmingReturn) {
            scheduleConsoleCheck(restart: true)
        } else if waitingViewer || console.confirmingReturn {
            scheduleConsoleCheck()
        }
        guard !restricted, !wasProtected, !protected, !synthetic, streaming else { return }
        if wasAsleep != displayAsleep {
            releaseHeldInputs()
            if !controllerOnly {
                // Mark the old sampling task cancelled before closing SCStream.
                // Late blank/stopped frames must not close the TCP connection.
                receiver?.refreshDesktop()
                captureSession = UUID()
                captured = nil
                dimensions = .zero
                displayID = CGMainDisplayID()
            }
        } else if event == .displayOn || event == .wake { receiver?.displayChanged() }
    }

    private func trackTransition() {
        guard !synthetic, listening, displayAsleep || console.locked else { return }
        if transition == nil { transition = MacReceptionTransition(streaming: streaming && !controllerOnly) }
        if console.locked { transition?.locked = true }
    }

    private func finishTransition() {
        guard let transition, listening, pauses.isEmpty, !protected, !displayAsleep else { return }
        lastTransition = transition.result(streaming: streaming && !controllerOnly)
        self.transition = nil
    }

    private var waitingViewer: Bool {
        appOwned && !synthetic && streaming && !controllerOnly && !displayPaused &&
            (console.protected || displayAsleep) && receiver?.primaryIsPairedViewer == true
    }

    private func cancelConsoleCheck() {
        recheckConsole?.cancel()
        recheckConsole = nil
    }

    /// The WindowServer can lag a notification by several seconds. Only an
    /// existing paired foreground viewer warrants continued low-rate checks.
    /// No input, capture, power assertion or keychain read is used to probe.
    private func scheduleConsoleCheck(restart: Bool = false) {
        guard let inspectConsole, !synthetic, !pauses.contains(.sleep), !pauses.contains(.switched) else { return }
        if restart { cancelConsoleCheck() }
        guard recheckConsole == nil else { return }
        recheckConsole = Task { @MainActor [weak self] in
            var delay = 200
            var attempts = 0
            while !Task.isCancelled {
                do { try await Task.sleep(for: .milliseconds(delay)) } catch { return }
                guard let self, !Task.isCancelled else { return }
                self.consoleChanged(.check, snapshot: inspectConsole())
                guard !Task.isCancelled else { return }
                attempts += 1
                guard self.waitingViewer || (attempts < 3 && self.console.unlockPending) ||
                        self.console.confirmingReturn else {
                    self.recheckConsole = nil
                    return
                }
                delay = self.console.confirmingReturn ? 200 : (attempts == 1 ? 800 : 2_000)
            }
        }
    }

    private var pairedControlDesktop: Bool {
        appOwned && !synthetic && listening && streaming && approved && display && control &&
            !controllerOnly && temporaryAccess == nil && receiver?.primaryHasPairedControl == true
    }

    /// Only a remembered full desktop may see or interact with this app.
    /// A companion shares the input channel, so keep Handy private while
    /// a second controller is approved or attached.
    var handyWindowRevision: UInt64? {
        guard pairedControlDesktop, canReceiveInput, !protected, !console.protected,
              !displayAsleep, !displayPaused, !resizing, pauses.isEmpty, !captureNeedsAttention,
              !showInvitation, review == nil, companion == .closed || companion == .waiting
        else { return nil }
        return MacPrivatePresentation.shared.visibleRevision
    }

    private func requestDisplay(tapped: Bool = false) {
        // Waking a sleeping display never lifts the OS lock or grants access.
        let retry = tapped && loginPicture == nil && loginNotice == .retry && mayShowLogin
        guard !captureNeedsAttention, pairedControlDesktop, !displayPaused, displayAsleep || retry, console.ownerActive,
              pauses.isEmpty || pauses == [.locked] else { return }
        power?.requestDisplay(loginRetry: retry)
        scheduleConsoleCheck()
    }

    private func foregroundDesktop() {
        guard !synthetic else { return }
        if let inspectConsole { consoleChanged(.check, snapshot: inspectConsole()) }
        requestDisplay()
    }

    private func updateAvailability() {
        // Switching Windows tabs stops frames, not the paired desktop. Idle
        // protection ends on disconnect, lock, switch of owner or revocation.
        let desktop = keepDesktopAwake && pairedControlDesktop && pauses.isEmpty &&
            !protected && !console.protected && canReceiveInput
        power?.update(powerPolicy, listening: appOwned && !synthetic && listening,
                      connected: streaming || transfers != 0, desktop: desktop)
    }

    // A nil restriction allows only the existing isolated login-window path.
    // A dark display, an access decision and missing WindowServer pixels are
    // independent. Only an eligible viewer learns the host's lock policy.
    private var loginRestriction: MacPrivacyFrame.Action? {
        guard protected, console.ownerActive, pairedControlDesktop, !displayPaused,
              review == nil else { return .restricted }
        guard !captureNeedsAttention else { return .permission }
        guard pauses == [.locked] else { return .restoring }
        if displayAsleep { return .wake }
        guard !console.unlockPending, let state = inspectConsole?(), state.active,
              !state.displayAsleep, state.lockReported || state.systemLoginActive else { return .restoring }
        guard loginAccess != .wake else { return .wakeOnly }
        guard makeLoginStream != nil else { return .restricted }
        return nil
    }

    private var mayShowLogin: Bool { loginRestriction == nil }

    /// Static covers are sampled once. A change of meaning needs a new frame
    /// even if a login image never arrived. Do not refresh on every timer tick.
    private func refreshLoginCover(replacingPicture: Bool = false) {
        guard protected, streaming, !displayPaused, loginPicture == nil else { return }
        guard replacingPicture || (lastCover != nil && lastCover != (loginRestriction ?? loginNotice)) else { return }
        lastCover = nil
        receiver?.refreshDesktop()
    }

    private func failLogin(_ reason: MacLoginResult) {
        let replace = loginPicture != nil
        lastLoginResult = reason
        if reason == .restricted { captureNeedsAttention = true }
        // A permission change is a new eligibility decision. Once granted
        // again, do not leave a spent retry counter on a loading cover.
        stopLogin(resetAttempts: reason == .denied)
        loginNotice = reason == .denied || reason == .restricted ? .permission : .retry
        refreshLoginCover(replacingPicture: replace)
    }

    private func stopLogin(resetAttempts: Bool = true) {
        loginID = nil
        loginDeadline?.cancel()
        loginDeadline = nil
        loginPicture = nil
        loginStream?.stop()
        loginStream = nil
        if resetAttempts {
            loginNotice = .preparing
            loginAttemptTime = nil
            loginAttempts = 0
        }
    }

    /// Only the signed, foreground control session can instantiate this
    /// capture. Reuse the console timer for bounded wake/WindowServer retries.
    private func updateLogin(tapped: Bool = false) {
        guard mayShowLogin, let makeLoginStream else {
            let replace = loginPicture != nil
            stopLogin()
            refreshLoginCover(replacingPicture: replace)
            return
        }
        guard checkPermissions().screen else {
            failLogin(.denied)
            return
        }
        if loginNotice == .permission { loginNotice = .preparing }
        refreshLoginCover()
        guard loginStream == nil else { return }
        if let last = loginAttemptTime {
            let delay = tapped ? 0.75 : (loginAttempts == 1 ? 1.0 : 4.0)
            guard ContinuousClock.now - last >= .seconds(delay), tapped || loginAttempts < 3 else { return }
        }
        let stream = makeLoginStream(screenRequests), id = UUID()
        loginID = id
        loginStream = stream
        loginAttemptTime = .now
        loginAttempts += 1
        loginDeadline = Task { @MainActor [weak self] in
            do { try await Task.sleep(for: .seconds(4)) } catch { return }
            guard let self, self.loginID == id, self.loginPicture == nil else { return }
            self.failLogin(.timeout)
        }
        stream.start { [weak self] image in
            guard let self, self.loginID == id else { return }
            if image == nil, self.loginStream?.failure == .restricted {
                self.failLogin(.restricted)
                return
            }
            guard self.mayShowLogin else {
                let replace = self.loginPicture != nil
                self.stopLogin()
                self.refreshLoginCover(replacingPicture: replace)
                return
            }
            guard let image, MacLoginSurface.visible(image) else {
                self.failLogin(image == nil ? (self.loginStream?.failure ?? .interrupted) : .blank)
                return
            }
            self.loginDeadline?.cancel()
            self.loginDeadline = nil
            self.loginAttempts = 0
            let first = self.loginPicture == nil
            if first {
                self.lastLoginResult = .captured
                self.lastCover = nil
            }
            self.loginPicture = HostPicture(loginWindow: image, session: id)
            // A new canvas requires a full ACK and input fence. Subsequent
            // changes use standard deltas and the existing network budget.
            if first { self.receiver?.refreshDesktop() }
            else { self.receiver?.displayChanged() }
        }
    }

    private func protect(_ receiver: any MacListener) -> Bool {
        guard display, receiver.protectDesktop(capture: { [weak self] in
            guard let self, self.protected else { throw CancellationError() }
            let restriction = self.loginRestriction
            if restriction == nil, let picture = self.loginPicture { return picture }
            let action = restriction ?? self.loginNotice
            self.lastCover = action
            return try MacPrivacyFrame.make(action)
        }) else { return false }
        unlockRetry?.cancel()
        unlockRetry = nil
        lastLoginResult = nil
        lastCover = nil
        protected = true
        updateAvailability()
        announcement.stop()
        sleepingPicture = nil
        power?.releaseDisplay()
        releaseHeldInputs()
        captureSession = nil
        captured = nil
        displayID = nil
        controllerOnly = false
        dimensions = .zero
        showInvitation = false
        review = nil
        paired = []
        savedPairings = nil
        temporaryAccess = nil
        lastRefusal = nil
        note = protectedNote
        if let listenerID { menuBar?.update(menuStatus, for: listenerID) }
        return true
    }

    private var protectedNote: String {
        streaming ? "设备已连接 · 桌面受保护" : "接收已开启 · 桌面受保护"
    }

    private func restore(_ receiver: any MacListener, attempt: Int = 0) {
        let replace = loginPicture != nil
        stopLogin()
        if replace { receiver.refreshDesktop() }
        unlockRetry = nil
        refreshPermissions()
        do {
            guard blockedBy == nil else { throw MacPairings.Failure.changed }
            let book = try reloadPairings(receiver.certificateFingerprint)
            try receiver.restoreDesktop(pairings: book)
            savedPairings = book
            paired = book.peers
            protected = false
            lastCover = nil
            updateAvailability()
            if streaming {
                captureSession = UUID()
                displayID = CGMainDisplayID()
            }
            finishTransition()
            note = streaming ? desktopNote : "接收已开启"
            if let listenerID { menuBar?.update(menuStatus, for: listenerID) }
        } catch Devices.Failure.keychain where attempt < Self.keychainDelaysMS.count {
            // The user's login keychain can lag the unlock notification.
            // Keep the protected source, never fall back to stale grants.
            let generation = listenerID
            unlockRetry = Task { @MainActor [weak self] in
                let delay = Self.keychainDelaysMS[attempt]
                do { try await Task.sleep(for: .milliseconds(delay)) } catch { return }
                guard let self, !Task.isCancelled, self.listenerID == generation else { return }
                if let inspect = self.inspectConsole { self.consoleChanged(.check, snapshot: inspect()) }
                guard !Task.isCancelled, self.listenerID == generation, self.pauses.isEmpty,
                      self.protected, let current = self.receiver else { return }
                self.restore(current, attempt: attempt + 1)
            }
            note = protectedNote
        } catch {
            // Never continue using the pre-lock permissions on a failed read.
            resetSharing()
            if automaticReception { startAutomatically() }
            else { note = "解锁后请检查权限并重新开启接收" }
        }
    }

    func suspend(_ reason: Pause) {
        guard appOwned, pauses.insert(reason).inserted else { return }
        if reason == .sleep || reason == .switched {
            cancelConsoleCheck()
            console.invalidateReturn()
        }
        guard pauses.count == 1 else {
            // Locking can precede a real sleep or a change of console user.
            if protected {
                resetSharing()
                resumeAfterWake = automaticReception
                protectOnWake = automaticReception
            }
            stopLockedListener()
            return
        }
        let resume = automaticReception && !synthetic && (receiver != nil || opening || waitingForAccess)
        if reason == .locked, !synthetic, let receiver, protect(receiver) { return }
        if reason == .locked, resume, listening, let receiver {
            receiver.lockForStatus()
            lockedListener = receiver
            self.receiver = nil
        }
        let protectAfterSleep = reason == .sleep && resume && display && receiver is MacReceiver
        resetSharing()
        paired.removeAll()
        savedPairings = nil
        resumeAfterWake = resume
        protectOnWake = protectAfterSleep
        if lockedListener != nil { note = "桌面受保护" }
    }

    func resume(_ reason: Pause) {
        guard pauses.remove(reason) != nil else { return }
        if pauses == [.locked], protectOnWake, resumeAfterWake, automaticReception {
            // A fresh listener can serve the protected screen after a sleep.
            // This all runs on the main actor before the first accept callback.
            pauses.remove(.locked)
            protectOnWake = false
            resumeAfterWake = false
            startAutomatically()
            suspend(.locked)
            return
        }
        guard pauses.isEmpty else { return }
        if protected, let receiver {
            restore(receiver)
            return
        }
        stopLockedListener()
        guard resumeAfterWake else { return }
        resumeAfterWake = false
        protectOnWake = false
        if automaticReception { startWithKeychainRetry() }
    }

    private func stopLockedListener() {
        lockedListener?.stop()
        lockedListener = nil
    }

    var canReceiveInput: Bool {
        synthetic || (control && (controllerOnly || !captureNeedsAttention) && receiver?.primaryAllowsInput == true)
    }

    var canRemember: Bool {
        receiver?.pairings != nil && !synthetic && (display || control) && !PCProof.isVisitor(review?.1)
    }

    var temporaryChoices: [MacTemporaryAccess] {
        guard !synthetic else { return [] }
        return MacTemporaryAccess.allCases.filter { choice in
            switch choice {
            case .view: return display
            case .control: return display && control
            case .keyboard: return control
            case .files: return !excludesFiles && (deviceFiles || folder != nil)
            }
        }
    }

    func allowTemporarily(_ request: UUID, access: MacTemporaryAccess) {
        guard review?.0 == request, temporaryChoices.contains(access) else { return }
        receiver?.allowTemporarily(request, access: access)
    }

    private var idleListener: Bool {
        listening && !streaming && transfers == 0 && review == nil &&
            temporaryAccess == nil && companion == .closed
    }

    var canEditPeer: Bool { canRemember && idleListener }

    func applyScope(to peer: MacPairings.Peer) {
        guard canEditPeer, let receiver, paired.contains(peer) else { return }
        do {
            try receiver.applyCurrentScope(to: peer)
            paired = receiver.pairings?.peers ?? []
            pairingNotice = "已更新这台设备的权限，下次连接生效。"
        } catch {
            pairingNotice = "权限未更改。请先断开使用中的连接，再核对设备后重试。"
        }
    }

    func setExcludesFiles(_ exclude: Bool, for request: UUID) {
        guard review?.0 == request, canRemember else { return }
        excludesFiles = exclude
    }

    var temporaryDesktop: MacTemporaryAccess {
        display ? (control ? .control : .view) : .keyboard
    }

    func approvePrimary(_ request: UUID) {
        guard review?.0 == request, let receiver, canRemember else { return }
        if excludesFiles {
            // Use the same expiring grant as an explicit guest. Never save
            // an extra identity or mutate the owner's permanent file rights.
            allowTemporarily(request, access: temporaryDesktop)
            return
        }
        do {
            try receiver.remember(request)
            paired = receiver.pairings?.peers ?? []
            pairingNotice = nil
        } catch MacPairings.Failure.full {
            pairingNotice = "已达到配对数量上限，请先移除不用的设备。"
        } catch {
            pairingNotice = "未保存配对，也未允许连接。请检查登录钥匙串后重试。"
        }
    }

    func loadPairedDevices() {
        guard receiver == nil && appOwned else { return }
        do {
            let identity = try MacHostAccess.shared.identity()
            let book = try Devices.receiverPairings(host: identity.fingerprint, quiet: false)
            savedPairings = book
            paired = book.peers
            pairingNotice = paired.isEmpty ? "尚无已配对设备。" : nil
        } catch {
            pairingNotice = "无法读取已配对设备。请核对登录钥匙串与本机接收身份。"
        }
    }

    func forget(_ key: String) {
        guard let book = savedPairings, book.peers.contains(where: { $0.id == key }) else { return }
        do {
            if let receiver {
                guard receiver.pairings === book else { throw MacPairings.Failure.changed }
                try receiver.forget(key)
            } else {
                try book.remove(key)
            }
            paired = book.peers
            pairingNotice = nil
        } catch {
            // A failed persistent revocation must not leave the peer online.
            stop()
            automaticReception = false
            pairingNotice = "未能删除配对。已停止并关闭自动接收，请解锁钥匙串后再移除这台设备。"
        }
    }

    var blockedBy: MacSharingBlock? {
        access.blocker(screen: systemAccess.screen, input: systemAccess.input)
    }

    func refreshPermissions() {
        let latest = checkPermissions()
        if latest != systemAccess { systemAccess = latest }
    }

    var canShowInvitation: Bool {
        guard receiver != nil, listening, !protected, review == nil, !resizing, temporaryAccess == nil else { return false }
        if case .review = companion { return false }
        return !synthetic || !approved || companion == .waiting
    }

    var durablePermissions: String {
        MacSharingAccess(display: display, control: control, folder: nil, deviceFiles: deviceFiles,
                         fileWrite: fileWrite, clipboard: clipboard).permissions
    }

    var access: MacSharingAccess {
        MacSharingAccess(display: display, control: control, folder: folder,
                         deviceFiles: deviceFiles, fileWrite: fileWrite, clipboard: clipboard)
    }

    private var desktopNote: String {
        if protected { return protectedNote }
        if !synthetic && !controllerOnly && captureNeedsAttention { return "屏幕共享已暂停，请在本机恢复" }
        if displayPaused { return "设备已连接 · 后台" }
        if synthetic { return "正在发送测试图" }
        return canReceiveInput ? "正在共享主屏幕和键鼠" : "正在共享主屏幕"
    }

    var indicator: String {
        if protected { return protectedNote }
        if displayAsleep && streaming && !controllerOnly && !synthetic && !displayPaused { return "设备已连接" }
        if resizing { return "正在等待主设备确认新画面" }
        switch companion {
        case .review: return "请核对第二台设备的安全码"
        case .connected: return "第二台控制设备已连接"
        case .approved: return "第二台控制设备已获授权"
        default: return review == nil ? note : "请核对安全码"
        }
    }

    var permissions: String {
        synthetic ? "操作合成色块（不共享真实桌面、键鼠或文件）" : access.permissions
    }

    func rotatePattern() {
        guard synthetic, metrics?.firstAckMS != nil, !resizing else { return }
        pattern.requestRotation()
    }

    func playPattern() {
        guard synthetic, metrics?.firstAckMS != nil, !resizing else { return }
        pattern.requestMotion()
    }

    private func controllerSize() -> (Int, Int)? {
        guard approved else { return nil }
        if synthetic { return pattern.inputSize }
        guard control, AXIsProcessTrusted() else { return nil }
        let current = CGMainDisplayID()
        guard displayID == nil || displayID == current else { return nil }
        return MacSharingAccess.inputSize(CGDisplayBounds(current).size)
    }

    func chooseFolder() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.prompt = "选择传输文件夹"
        panel.message = "本轮批准的主设备可浏览此目录及子目录，下载普通文件。上传需另行开启。"
        panel.begin { [weak self] result in
            guard result == .OK, self?.receiver == nil else { return }
            self?.folder = panel.url
            self?.deviceFiles = false
            self?.fileWrite = false
        }
    }

    func start(synthetic: Bool, showCode: Bool = false, automatic: Bool = false) {
        guard receiver == nil, !opening, pauses.isEmpty else { return }
        cancelStartupRetry()
        opening = true
        cancelledStart = false
        waitingForAccess = false
        pairingNotice = nil
        defer { opening = false }
        // A selection is only intent. Never start or silently narrow its scope
        // using a cached permission from before the owner opened System Settings.
        if !synthetic {
            if display || control { refreshPermissions() }
            guard blockedBy == nil else { return }
        }
        if synthetic || !display || !control { clipboard = false }
        if synthetic {
            control = false
            folder = nil
            deviceFiles = false
            fileWrite = false
        }
        self.synthetic = synthetic
        let generation = UUID()
        do {
            let setup = MacHostSetup(automatic: automatic, sharedFolder: synthetic ? nil : folder,
                                     deviceFiles: !synthetic && deviceFiles, fileWrite: !synthetic && fileWrite,
                                     allowDisplay: synthetic || display,
                                     allowInput: synthetic || control,
                                     clipboard: clipboard ? MacClipboardAccess(read: DeviceClipboard.read,
                                                                              write: DeviceClipboard.receive,
                                                                              copy: selectionCopy, sync: sharedText) : nil,
                                     controllerSize: { [weak self] in self?.controllerSize() },
                                     readCursor: { [weak self] in self?.readCursor() },
                                     caretSource: synthetic ? nil : MacCaretReader.source { [weak self] mapping in
                                         self?.canShareCaret(mapping, listener: generation) == true
                                     },
                                     cadence: synthetic ? .standard : cadence,
                                     deviceKind: synthetic ? nil : .localMac,
                                     recognized: { [weak self] key, kind, secondary in
                guard let self, self.listenerID == generation, !synthetic, self.approved,
                      self.receiver != nil else { return }
                if secondary, self.companion != .approved && self.companion != .connected { return }
                let device = SessionDevice(identity: .controller(key), hint: kind, defaults: self.preferences)
                if secondary { self.secondDevice = device }
                else { self.primaryDevice = device }
            }, onDisplayPause: { [weak self] paused in
                guard let self, self.listenerID == generation, self.streaming else { return }
                self.buttons.cancelClicks()
                self.displayPaused = paused
                if paused {
                    self.lastCover = nil
                    self.cancelConsoleCheck()
                    self.stopLogin()
                    self.stopFeed()
                    self.power?.releaseDisplay(resetThrottle: false)
                } else { self.foregroundDesktop() }
                self.note = self.desktopNote
            }, onDisplayWake: { [weak self] in
                guard let self, self.listenerID == generation, self.protected, !self.displayPaused else { return }
                if let inspect = self.inspectConsole { self.consoleChanged(.check, snapshot: inspect()) }
                if self.protected {
                    self.requestDisplay(tapped: true)
                    self.updateLogin(tapped: true)
                }
            }, onLoginInput: { [weak self] id, value in
                guard let self, self.listenerID == generation, self.loginID == id, self.loginPicture != nil,
                      self.loginAccess == .control, !self.resizing, self.mayShowLogin,
                      self.checkPermissions().input else { return }
                self.loginStream?.send(value)
            }, onDesktopConflict: { [weak self] reason in
                guard let self, !synthetic, self.listenerID == generation, self.receiver != nil else { return }
                self.lastRefusal = MacConnectionRefusal(reason: reason)
            }, capture: { [weak self] in
                guard let self else { throw CancellationError() }
                if synthetic { return try self.pattern.capture() }
                return try await self.captureWithConsent { try await self.capture() }
            }, input: { [weak self] value in
                guard let self else { return }
                if synthetic { self.pattern.apply(value) }
                else { self.apply(value) }
            }, event: { [weak self] event in
                guard let self, self.listenerID == generation else { return }
                defer {
                    if self.protected {
                        self.note = self.protectedNote
                        self.paired = []
                    }
                    self.menuBar?.update(self.menuStatus, for: generation)
                }
                switch event {
                case .listening:
                    guard !self.listening, self.receiver != nil else { return }
                    self.listening = true
                    // The display can already be off before NWListener becomes ready.
                    self.trackTransition()
                    self.updateAvailability()
                    if !synthetic && !automatic { self.saveScope() }
                    self.note = synthetic ? "正在等待设备连接" : "接收已开启"
                    self.showInvitation = showCode && self.canShowInvitation
                case .review(let id, let name, let code):
                    self.showInvitation = false
                    self.releaseHeldInputs()
                    self.pairingNotice = nil
                    self.review = (id, name, code)
                case .companion(let state):
                    if case .review = state {
                        self.showInvitation = false
                        self.releaseHeldInputs()
                    }
                    self.companion = state
                    if state == .closed || state == .approved { self.secondDevice = nil }
                    if !self.canShowInvitation { self.showInvitation = false }
                case .resizing(let pending):
                    self.resizing = pending
                    if pending { self.showInvitation = false }
                case .authorized:
                    self.temporaryAccess = self.receiver?.temporaryAccess
                    self.approved = true
                    self.review = nil
                    self.pairingNotice = nil
                    self.paired = self.receiver?.pairings?.peers ?? []
                case .sharing:
                    self.lastRefusal = nil
                    self.streaming = true
                    self.controllerOnly = false
                    self.displayPaused = false
                    if !synthetic && !self.protected {
                        self.captureSession = UUID()
                        self.displayID = CGMainDisplayID()
                    }
                    self.foregroundDesktop()
                    self.updateAvailability()
                    if self.streaming {
                        self.transition?.connected()
                        self.note = self.desktopNote
                    }
                case .controlling(let width, let height):
                    self.lastRefusal = nil
                    self.streaming = true
                    if !synthetic {
                        self.captureSession = nil
                        self.captured = nil
                        self.controllerOnly = true
                        self.displayID = CGMainDisplayID()
                        self.dimensions = CGSize(width: width, height: height)
                    }
                    self.updateAvailability()
                    self.note = synthetic ? "正在接收模拟输入，未发送测试图" : "正在接收键鼠和文字输入，未共享画面"
                case .metrics(let metrics): self.metrics = metrics
                case .fileSessions(let active):
                    self.transfers = active
                    self.updateAvailability()
                case .disconnected:
                    if self.temporaryAccess != nil, self.receiver?.temporaryAccess == nil {
                        self.temporaryAccess = nil
                        self.approved = false
                    }
                    if self.streaming && !self.controllerOnly { self.transition?.disconnected() }
                    self.streaming = false
                    self.lastCover = nil
                    self.stopLogin()
                    self.controllerOnly = false
                    self.cancelConsoleCheck()
                    self.displayPaused = false
                    self.sleepingPicture = nil
                    self.power?.releaseDisplay()
                    self.updateAvailability()
                    self.captureSession = nil
                    self.captured = nil
                    self.companion = .closed
                    self.primaryDevice = nil
                    self.secondDevice = nil
                    self.resizing = false
                    self.metrics = nil
                    self.review = nil
                    self.note = self.approved ? "等待已授权设备重连" : "正在等待设备连接"
                case .failed:
                    self.stop()
                    self.note = "无法监听 TCP 47993，请检查其他版本是否已在接收"
                }
            })
            let server = try open(setup)
            guard !cancelledStart, pauses.isEmpty else { server.stop(); return }
            receiver = server
            if !synthetic, let host = server as? MacReceiver {
                host.setMicrophone(microphone)
                host.onMicrophoneActivity = { [weak self, weak host] live in
                    guard let self, let host, self.receiver === host else { return }
                    self.receivingMicrophone = live
                }
            }
            if let book = server.pairings {
                savedPairings = book
                paired = book.peers
            }
            listenerID = generation
            menuBar?.start(generation) { [weak self] in
                guard self?.listenerID == generation else { return }
                self?.stop()
            }
            note = "正在启动接收…"
            server.start()
        } catch is TransferError { note = "无法打开传输文件夹，请重新选择" }
        catch Devices.Failure.keychain {
            waitingForAccess = automatic && automaticReception
            note = automatic ? "等待钥匙串授权，请在「共享本机」点「开始接收」。" : "未能使用这台 Mac 的接收身份。请解锁登录钥匙串后重试。若系统询问，请核对是 Handy 发起的请求。"
        } catch Devices.Failure.changed {
            note = "接收身份与配对记录不一致。原记录已保留，未开启接收。"
        } catch is MacPairings.Failure {
            note = "无法验证本机配对记录，未开启接收。请核对接收身份。"
        } catch is DecodingError {
            note = "无法读取已保存的接收身份。原记录已保留，未开启接收。"
        } catch is MacHostIdentity.Failure {
            note = "无法验证这台 Mac 的接收证书。未更改已有身份，也未开启接收。"
        } catch { note = "无法创建接收服务，请检查钥匙串和端口" }
    }

    func stop() {
        stopLockedListener()
        resetSharing()
        if appOwned && pauses.isEmpty { loadScope() }
    }

    private func resetSharing() {
        receivingMicrophone = false
        stopLogin()
        cancelledStart = true
        cancelStartupRetry()
        transition = nil
        lastTransition = nil
        lastLoginResult = nil
        lastCover = nil
        cancelConsoleCheck()
        unlockRetry?.cancel()
        unlockRetry = nil
        sleepingPicture = nil
        displayPaused = false
        protected = false
        protectOnWake = false
        waitingForAccess = false
        resumeAfterWake = false
        if let listenerID { menuBar?.finish(listenerID) }
        streaming = false
        captureSession = nil
        captured = nil
        showInvitation = false
        announcement.stop()
        listening = false
        updateAvailability()
        lastRefusal = nil
        receiver?.stop()
        receiver = nil
        listenerID = nil
        primaryDevice = nil
        secondDevice = nil
        review = nil
        companion = .closed
        resizing = false
        approved = false
        temporaryAccess = nil
        synthetic = false
        control = false
        clipboard = false
        folder = nil
        deviceFiles = false
        fileWrite = false
        transfers = 0
        metrics = nil
        note = "接收已关闭"
    }

    private func canShareCaret(_ mapping: MacCaptureGeometry, listener: UUID) -> Bool {
        guard listenerID == listener, pairedControlDesktop, canReceiveInput, !displayPaused, !resizing,
              pauses.isEmpty, !protected, !console.protected, !displayAsleep, review == nil,
              let session = captureSession, captured == mapping, currentGeometry(session) == mapping else { return false }
        if case .review = companion { return false }
        let state = MacConsoleState.Snapshot.current()
        return state.active && state.dataAvailable && !state.lockReported && !state.systemLoginActive && !state.displayAsleep
    }

    private func readCursor() -> HostCursor? {
        guard approved, !controllerOnly, !resizing, metrics?.firstAckMS != nil else { return nil }
        if synthetic { return pattern.cursorSample }
        guard !protected, !displayAsleep, let captured, let session = captureSession, currentGeometry(session) == captured,
              let location = CGEvent(source: nil)?.location else { return nil }
        return HostCursor(width: Int(captured.output.width), height: Int(captured.output.height),
                          position: captured.imagePoint(location))
    }

    private func currentGeometry(_ session: UUID) -> MacCaptureGeometry? {
        guard captureSession == session, approved, display, !synthetic, !controllerOnly, !captureNeedsAttention,
              let id = displayID, id == CGMainDisplayID(), CGPreflightScreenCaptureAccess(),
              let mode = CGDisplayCopyDisplayMode(id) else { return nil }
        return MacCaptureGeometry(displayID: id, bounds: CGDisplayBounds(id), pixelWidth: mode.pixelWidth,
                                  pixelHeight: mode.pixelHeight, limit: captureLimit)
    }

    private func captureScope(_ session: UUID) -> MacCaptureScope? {
        guard let geometry = currentGeometry(session),
              let bundle = Bundle.main.bundleIdentifier, !bundle.isEmpty else { return nil }
        var processes = Set(NSRunningApplication.runningApplications(withBundleIdentifier: bundle)
            .map(\.processIdentifier))
        processes.insert(ProcessInfo.processInfo.processIdentifier)
        let revision = handyWindowRevision
        return MacCaptureScope(session: session, geometry: geometry, processes: processes,
                               sharedProcess: revision == nil ? nil : ProcessInfo.processInfo.processIdentifier,
                               privacyRevision: revision ?? 0)
    }

    private func stopFeed() {
        shownHandyRevision = nil
        let old = activeFeed
        activeFeed = nil
        old?.source.stop()
    }

    /// A static cover keeps the approved link alive. Only the local owner
    /// can resume direct capture after ScreenCaptureKit explicitly stops it.
    func captureWithConsent(_ source: @MainActor () async throws -> HostPicture) async throws -> HostPicture {
        guard !captureNeedsAttention else { return try MacPrivacyFrame.make(.permission) }
        let session = captureSession
        do {
            return try await source()
        } catch where MacCaptureRestriction.matches(error) {
            try Task.checkCancellation()
            guard let session, session == captureSession, !protected else { throw CancellationError() }
            captureNeedsAttention = true
            stopFeed()
            captured = nil
            dimensions = .zero
            releaseHeldInputs()
            updateAvailability()
            note = desktopNote
            return try MacPrivacyFrame.make(.permission)
        }
    }

    @discardableResult
    func resumeCaptureLocally() -> Bool {
        guard captureNeedsAttention, appOwned, !synthetic, !protected, pauses.isEmpty,
              let state = inspectConsole?(), state.active, state.dataAvailable, !state.lockReported,
              !state.systemLoginActive, !state.displayAsleep else { return false }
        refreshPermissions()
        guard systemAccess.screen else { return false }
        captureNeedsAttention = false
        if streaming, !controllerOnly {
            captureSession = UUID()
            displayID = CGMainDisplayID()
            note = desktopNote
            if !displayPaused { receiver?.refreshDesktop() }
        }
        updateAvailability()
        return true
    }

    private func capture() async throws -> HostPicture {
        guard !protected, let session = captureSession else { throw CancellationError() }
        if displayAsleep {
            if let sleepingPicture { return sleepingPicture }
            let picture = try MacPrivacyFrame.make(pairedControlDesktop ? .wake : .restricted)
            sleepingPicture = picture
            return picture
        }
        do {
            return try await captureDesktop(session)
        } catch {
            // A suspended display can invalidate the surface before AppKit
            // delivers the power event. Do not retry access denial or dismissal.
            try Task.checkCancellation()
            if let inspectConsole, captureSession == session {
                var state = inspectConsole()
                if error is CancellationError && state.active && state.dataAvailable &&
                    !state.lockReported && !state.systemLoginActive && !state.displayAsleep {
                    try await Task.sleep(for: .milliseconds(160))
                    state = inspectConsole()
                }
                try Task.checkCancellation()
                if captureSession == session && (state.displayAsleep || state.lockReported || state.systemLoginActive ||
                    !state.active || !state.dataAvailable) {
                    consoleChanged(.check, snapshot: state)
                }
            }
            throw error
        }
    }

    private func captureDesktop(_ session: UUID) async throws -> HostPicture {
        for _ in 0..<2 {
            try Task.checkCancellation()
            guard let scope = captureScope(session) else { throw CancellationError() }
            let geometry = scope.geometry
            let width = Int(geometry.output.width), height = Int(geometry.output.height)
            let raster: MacDisplayRaster
            if let activeFeed, activeFeed.scope == scope {
                raster = try await activeFeed.source.raster()
            } else {
                stopFeed()
                let content = try await screenRequests.perform {
                    guard self.captureScope(session) == scope else { throw CancellationError() }
                    return try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: false)
                }
                try Task.checkCancellation()
                guard let before = captureScope(session) else { throw CancellationError() }
                if before != scope { continue }
                guard let screen = content.displays.first(where: { $0.displayID == geometry.displayID }) else {
                    throw CancellationError()
                }
                let handy = content.applications.filter {
                    scope.keepsPrivate($0.processID) && (scope.processes.contains($0.processID) ||
                        ($0.bundleIdentifier == Bundle.main.bundleIdentifier && !$0.bundleIdentifier.isEmpty))
                }
                let excluded = Set(handy.map(\.processID))
                guard scope.canExclude(excluded) else { continue }
                let filter = scope.exposesHandy
                    ? SCContentFilter(display: screen, excludingWindows: [])
                    : SCContentFilter(display: screen, excludingApplications: handy, exceptingWindows: [])
                if scope.canStream(excluding: excluded) {
                    let id = UUID()
                    let source = try MacDisplayFeed(filter: filter, width: width, height: height,
                                                    cadence: cadence) { [weak self] in
                        guard let self, self.activeFeed?.id == id, self.captureSession == session else { return }
                        self.receiver?.surfaceAvailable()
                    }
                    activeFeed = (id, scope, source)
                    do {
                        try await screenRequests.perform {
                            guard self.activeFeed?.id == id, self.captureScope(session) == scope
                            else { throw CancellationError() }
                            try await source.start()
                        }
                        raster = try await source.raster()
                    } catch {
                        if activeFeed?.id == id { stopFeed() }
                        throw error
                    }
                } else {
                    // With multiple Handy processes, rescan and exclude every instance per sample.
                    let config = SCStreamConfiguration()
                    config.width = width
                    config.height = height
                    config.showsCursor = false
                    config.capturesAudio = false
                    config.preservesAspectRatio = true
                    let screenshot = try await screenRequests.perform {
                        guard self.captureScope(session) == scope else { throw CancellationError() }
                        return try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
                    }
                    raster = MacDisplayRaster(image: screenshot)
                }
            }
            try Task.checkCancellation()
            guard let after = captureScope(session) else { throw CancellationError() }
            // A changed display or new local process invalidates the image,
            // even when the transmitted dimensions are unchanged.
            if after != scope {
                stopFeed()
                continue
            }
            guard raster.image.width == width, raster.image.height == height else { throw PCDecoder.Failure.header }
            shownHandyRevision = scope.exposesHandy ? scope.privacyRevision : nil
            if captured != geometry { captured = geometry }
            dimensions = geometry.output
            let cursor = CGEvent(source: nil).map { geometry.imagePoint($0.location) }
            return HostPicture(raster: raster, cursor: cursor, captureGeometry: geometry)
        }
        throw CancellationError()
    }

    private func releaseHeldInputs() {
        buttons.cancelClicks()
        selectionCopy.cancel()
        for transition in keys.release() { keyboard(transition) }
        for button in buttons.pressed { mouse(button, false, CGEvent(source: nil)?.location ?? .zero) }
    }

    private func apply(_ input: PCInput?) {
        guard let input else {
            releaseHeldInputs()
            dimensions = .zero
            captureSession = nil
            captured = nil
            displayID = nil
            controllerOnly = false
            return
        }
        guard approved, !protected, control, canReceiveInput else { return }
        if displayAsleep {
            // Consume the first wake click locally. No queued key, text,
            // button-up or pointer event is replayed on the restored desktop.
            switch input {
            case .click(_, _, _, true), .button(_, true): requestDisplay()
            default: break
            }
            return
        }
        guard AXIsProcessTrusted() else { return }
        let boundary = MacInputBoundary(primaryReview: review != nil, companion: companion,
                                        keyWindow: NSApp.isActive && NSApp.keyWindow != nil,
                                        allowsHandy: shownHandyRevision != nil && shownHandyRevision == handyWindowRevision)
        guard !boundary.blocksPointer else { return releaseHeldInputs() }
        let current = CGMainDisplayID()
        guard displayID == current, dimensions.width > 0, dimensions.height > 0 else { return releaseHeldInputs() }
        let bounds = CGDisplayBounds(current)
        if !controllerOnly {
            guard let session = captureSession, let captured, currentGeometry(session) == captured
            else { return releaseHeldInputs() }
        }
        func point(_ x: Int, _ y: Int) -> CGPoint {
            if let captured { return captured.displayPoint(x: x, y: y) }
            return CGPoint(x: bounds.minX + CGFloat(x) * bounds.width / dimensions.width,
                           y: bounds.minY + CGFloat(y) * bounds.height / dimensions.height)
        }
        func windowAt(_ location: CGPoint) -> Int {
            let position = CGPoint(x: location.x, y: CGDisplayBounds(CGMainDisplayID()).height - location.y)
            return NSWindow.windowNumber(at: position, belowWindowWithWindowNumber: 0)
        }
        var target: Int?
        var buttonPoint: CGPoint?
        // Release events must always be able to reach the system.
        switch input {
        case .text, .key(_, true):
            if boundary.blocksKeyboard { return releaseHeldInputs() }
        case .click(let x, let y, _, true), .scrollAt(let x, let y, _, _):
            target = windowAt(point(x, y))
        case .button(_, true), .scroll:
            guard let cursor = CGEvent(source: nil)?.location else { return releaseHeldInputs() }
            target = windowAt(cursor)
            buttonPoint = cursor
        default: break
        }
        if let top = target, top > 0, boundary.blocksTarget(isHandyWindow: NSApp.window(withWindowNumber: top) != nil) {
            return releaseHeldInputs()
        }
        switch input {
        case .key, .text, .scroll, .scrollAt: buttons.cancelClicks()
        default: break
        }
        switch input {
        case .move(let x, let y):
            pointer(buttons.move(to: point(x, y)))
        case .click(let x, let y, let b, let down): mouse(b, down, point(x, y), target: target)
        case .button(let b, let down): mouse(b, down, buttonPoint ?? CGEvent(source: nil)?.location ?? .zero, target: target)
        case .scroll(let v, let h):
            pointer(MacScroll.event(vertical: v, horizontal: h))
        case .scrollAt(let x, let y, let v, let h):
            apply(.move(x, y))
            pointer(MacScroll.event(vertical: v, horizontal: h, at: point(x, y)))
        case .key(let code, let down):
            if let transition = keys.apply(code: code, down: down) { keyboard(transition) }
        case .text(let text):
            for scalar in text.unicodeScalars {
                let units = Array(String(scalar).utf16)
                for down in [true, false] {
                    let event = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: down)
                    event?.keyboardSetUnicodeString(stringLength: units.count, unicodeString: units)
                    event?.post(tap: .cghidEventTap)
                }
            }
        case .relative(let dx, let dy):
            guard let cursor = CGEvent(source: nil)?.location else { return }
            let current = captured?.imagePoint(cursor) ?? cursor.mapToPixels(in: bounds, size: dimensions)
            apply(.move(max(0, min(Int(dimensions.width) - 1, Int(current.x) + dx)),
                        max(0, min(Int(dimensions.height) - 1, Int(current.y) + dy))))
        }
    }

    private func keyboard(_ transition: MacKeyState.Transition) {
        guard let event = MacKeyboardButton.remoteKeyEvent(transition) else { return }
        if clipboard { selectionCopy.willPost(transition) }
        event.post(tap: .cghidEventTap)
    }

    private func pointer(_ event: CGEvent?) {
        event?.flags = MacKeyboardButton.remoteFlags(keys.modifiers)
        event?.post(tap: .cghidEventTap)
    }

    private func mouse(_ button: Int, _ down: Bool, _ point: CGPoint, target: Int? = nil) {
        let context = target.map { window in
            MacPointerButtons.Context(time: ProcessInfo.processInfo.systemUptime,
                                      interval: NSEvent.doubleClickInterval, window: window,
                                      epoch: receiver?.pointerEpoch ?? 0)
        }
        pointer(buttons.change(button, down, at: point, context: context))
    }
}

private extension CGPoint {
    func mapToPixels(in bounds: CGRect, size: CGSize) -> CGPoint {
        CGPoint(x: (x - bounds.minX) * size.width / bounds.width, y: (y - bounds.minY) * size.height / bounds.height)
    }
}

// The secondary control window and the pre-macOS 14 client have no sidebar.
enum ComputerNavigation: EnvironmentKey {
    case compact, sidebar, detail
    static let defaultValue = ComputerNavigation.compact
}

extension EnvironmentValues {
    var computerNavigation: ComputerNavigation {
        get { self[ComputerNavigation.self] }
        set { self[ComputerNavigation.self] = newValue }
    }
}

@available(macOS 14, *)
@MainActor
struct MacHome<Client: View>: View {
    @Environment(\.handySessions) private var workspace
    @Environment(\.handyMenuBar) private var menuBar
    @Environment(\.colorScheme) private var scheme
    let connected: Bool
    private let tools: ComputerTools?
    private let client: () -> Client
    @StateObject private var sharing: MacSharingSession
    @Environment(\.scenePhase) private var phase
    @State private var page = Page.client
    private let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String

    private enum Page { case client, share, synthetic }

    init(connected: Bool, session: MacSharingSession? = nil, tools: ComputerTools? = nil,
         open: @escaping @MainActor (MacHostSetup) throws -> any MacListener = { try $0.open() },
         @ViewBuilder client: @escaping () -> Client) {
        self.connected = connected
        self.tools = tools
        self.client = client
        _sharing = StateObject(wrappedValue: session ?? MacSharingSession(open: open))
    }

    private var colors: HandyPalette { HandyPalette(scheme: scheme) }

    @ViewBuilder private var pageContent: some View {
        if page == .client || (connected && sharing.receiver == nil) {
            client()
        } else if sharing.receiver != nil {
            ActiveSharing(sharing: sharing, requestedSynthetic: page == .synthetic)
                .modifier(HandyReveal())
        } else if page == .synthetic {
            SyntheticEntry { sharing.start(synthetic: true) }.modifier(HandyReveal())
        } else {
            HostPermissions(sharing: sharing).modifier(HandyReveal())
        }
    }

    private var branding: some View {
        HStack(spacing: 8) {
            HandyMark(side: 30)
            VStack(alignment: .leading, spacing: 1) {
                Text("Handy").font(.title3.weight(.semibold))
                if let build { Text("构建 \(build)").font(.caption).foregroundStyle(colors.muted) }
            }
        }
    }

    @ViewBuilder private var pages: some View {
        MacAction(title: connected ? "返回桌面" : "我的电脑", symbol: "display", id: "home.client",
                  selected: page == .client && tools?.browsingFiles != true) {
            page = .client
            if tools?.browsingFiles == true { tools?.devices() }
        }
        MacAction(title: "共享本机", symbol: "rectangle.on.rectangle", id: "home.share",
                  selected: page == .share) { page = .share }
            .help("共享此 Mac，管理屏幕、键鼠和文件访问")
    }

    private var diagnostics: some View {
        MacAction(title: "合成联调", symbol: "rectangle.split.3x1.fill", id: "home.synthetic",
                  selected: page == .synthetic) { page = .synthetic }
            .help("手动使用测试图，不共享真实桌面")
    }

    private var state: some View {
        HStack(spacing: 6) {
            Circle().fill(sharing.receiver == nil ? colors.muted : colors.online).frame(width: 7, height: 7)
            Text(sharing.indicator).font(.caption).foregroundStyle(colors.muted).lineLimit(2)
        }
        .help(sharing.indicator)
    }

    @ViewBuilder private var stop: some View {
        if sharing.receiver != nil {
            MacAction(title: "停止接收", symbol: "stop.circle", id: "home.stop") { sharing.stop() }
                .help("立即断开接收，保留已配对的设备")
        }
    }

    private var sidebar: some View {
        VStack(alignment: .leading, spacing: 14) {
            branding.padding(.bottom, 12)
            pages
            if let tools {
                MacAction(title: "文件传输", symbol: "folder", id: "home.files",
                          selected: page == .client && tools.browsingFiles) {
                    page = .client
                    tools.files?()
                }
                .disabled(tools.files == nil)
                .help("先选择要传输文件的设备")
            }
            Spacer(minLength: 8)
            if let tools {
                MacAction(title: "连接设置", symbol: "gearshape", id: "home.settings", action: tools.settings)
            }
            diagnostics
            Divider()
            state
            stop
        }
        .environment(\.computerNavigation, .sidebar)
        .padding(.horizontal, 16).padding(.vertical, 22)
        .frame(width: 176, alignment: .leading).frame(maxHeight: .infinity)
        .background(colors.rail)
        .overlay(alignment: .trailing) { Rectangle().fill(colors.border).frame(width: 1) }
    }

    private var header: some View {
        HStack(spacing: 8) {
            if sharing.receiver == nil { branding } else { state }
            Spacer(minLength: 0)
            pages
            diagnostics
            stop
        }
        .padding(.horizontal, 14).frame(height: 64)
        .background(colors.rail)
        .overlay(alignment: .bottom) { Rectangle().fill(colors.border).frame(height: 1) }
    }

    var body: some View {
        GeometryReader { proxy in
            let visible = !connected || sharing.receiver != nil
            let wide = visible && !connected && proxy.size.width >= 820
            // Keep the client's structural identity across window resizing.
            pageContent
                .environment(\.computerNavigation, wide && tools != nil ? .detail : .compact)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .padding(.leading, wide ? 176 : 0)
                .padding(.top, visible && !wide ? 64 : 0)
                .background(colors.canvas)
                .overlay(alignment: .topLeading) {
                    if wide { sidebar } else if visible { header }
                }
        }
        .onAppear {
            sharing.menuBar = menuBar
            workspace?.setClientVisible(page == .client || (connected && sharing.receiver == nil))
            if sharing.review != nil || sharing.requestsSharing || sharing.menuBar?.state == .review {
                page = sharing.synthetic ? .synthetic : .share
                sharing.requestsSharing = false
            }
        }
        .onChange(of: workspace?.revealClient) { _ in
            if sharing.review == nil { page = .client }
        }
        .onChange(of: sharing.requestsSharing) { requested in
            if requested { page = .share; sharing.requestsSharing = false }
        }
        .onChange(of: page) { value in
            sharing.showInvitation = false
            workspace?.setClientVisible(value == .client || (connected && sharing.receiver == nil))
        }
        .onChange(of: sharing.receiver != nil) { receiving in
            workspace?.setClientVisible(page == .client || (connected && !receiving))
        }
        .onChange(of: connected) { active in if active { page = .client } }
        .onChange(of: sharing.review?.0) { id in
            if id != nil { page = sharing.synthetic ? .synthetic : .share }
        }
        .onChange(of: sharing.companion) { state in
            if case .review = state { page = sharing.synthetic ? .synthetic : .share }
        }
        .onChange(of: phase) { _ in
            if sharing.appOwned { sharing.checkAfterActivation() }
            else if sharing.receiver != nil && !sharing.synthetic &&
                !sharing.access.canStart(screen: CGPreflightScreenCaptureAccess(), input: AXIsProcessTrusted()) {
                sharing.stop()
            }
        }
        // Switching pages must never stop an existing listener or change its permissions.
        .onDisappear { sharing.windowClosed() }
    }
}

struct MacAction: NSViewRepresentable {
    let title: String
    var symbol: String?
    let id: String
    var prominent = false
    var selected: Bool?
    let action: () -> Void

    final class Coordinator: NSObject {
        var action: () -> Void
        init(_ action: @escaping () -> Void) { self.action = action }
        @objc func press() { action() }
    }

    func makeCoordinator() -> Coordinator { Coordinator(action) }

    func makeNSView(context: Context) -> NSButton {
        let button = NSButton(title: title, target: context.coordinator, action: #selector(Coordinator.press))
        button.setAccessibilityIdentifier(id)
        button.bezelStyle = .rounded
        button.controlSize = .large
        if let symbol {
            button.image = NSImage(systemSymbolName: symbol, accessibilityDescription: nil)
            button.imagePosition = .imageLeading
            button.imageHugsTitle = true
        }
        button.setContentHuggingPriority(.required, for: .horizontal)
        button.setContentCompressionResistancePriority(.required, for: .horizontal)
        return button
    }

    func sizeThatFits(_ proposal: ProposedViewSize, nsView button: NSButton, context: Context) -> CGSize? {
        if context.environment.computerNavigation == .sidebar { return CGSize(width: 144, height: 36) }
        guard prominent || selected != nil else { return nil }
        let intrinsic = button.intrinsicContentSize
        return CGSize(width: ceil(intrinsic.width) + 24, height: max(32, ceil(intrinsic.height) + 8))
    }

    func updateNSView(_ button: NSButton, context: Context) {
        context.coordinator.action = action
        button.title = title
        let colors = HandyPalette(scheme: context.environment.colorScheme)
        let sidebar = context.environment.computerNavigation == .sidebar
        let active = selected == true
        let tinted = prominent || sidebar || selected != nil
        button.isEnabled = context.environment.isEnabled
        button.isBordered = !tinted
        button.bezelColor = prominent ? NSColor(colors.accent) : active ? NSColor(colors.tint) : nil
        if tinted {
            // A system bezel dims in an inactive window. Keep selection visible
            // when comparing two desktops, without changing NSButton semantics.
            let ink = prominent ? colors.onAccent : active ? colors.accent : colors.ink
            let style = NSMutableParagraphStyle()
            style.alignment = .center
            let font = NSFont.systemFont(ofSize: 13, weight: prominent || active ? .semibold : .regular)
            button.font = font
            button.attributedTitle = NSAttributedString(string: title, attributes: [
                .foregroundColor: NSColor(ink), .font: font, .paragraphStyle: style
            ])
            button.contentTintColor = NSColor(ink)
            button.wantsLayer = true
            button.layer?.cornerRadius = 9
            button.layer?.backgroundColor = (button.bezelColor ?? .clear).cgColor
            button.alphaValue = button.isEnabled ? 1 : 0.5
        }
        if let selected { button.setAccessibilitySelected(selected) }
    }
}

@available(macOS 14, *)
private struct SyntheticEntry: View {
    let start: () -> Void
    @State private var preview: CGImage?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                HStack(spacing: 20) {
                    if let preview {
                        Image(decorative: preview, scale: 1).resizable()
                            .aspectRatio(contentMode: .fit).frame(width: 144)
                            .clipShape(RoundedRectangle(cornerRadius: 8))
                    }
                    VStack(alignment: .leading, spacing: 6) {
                        Text("合成联调").font(.title.bold())
                        Text("显示时只发送 960 × 540 测试图。远端键鼠只改变图中标记，不会控制这台 Mac。")
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                Label("不共享真实桌面和文件，无需屏幕录制或辅助功能权限。", systemImage: "lock.shield")
                    .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                Divider()
                Text("1. 在可信网络中点击下方「开始接收」。")
                Text("2. iPhone 或 iPad 可扫码添加此 Mac。Windows 可输入地址并选择远程桌面。")
                Text("3. 核对两端安全码和设备名称，确认一致后再允许。")
                HStack {
                    MacAction(title: "开始接收", id: "synthetic.start", prominent: true, action: start)
                    Text("TCP 47993").foregroundStyle(.secondary).font(.callout.monospacedDigit())
                }
            }
            .frame(maxWidth: 620, alignment: .leading)
            .padding(26).frame(maxWidth: .infinity)
        }
        .onAppear {
            if preview == nil { preview = try? SyntheticDesktop().capture().image }
        }
    }
}

private struct DiscoveryToggle: View {
    @ObservedObject var announcement: NearbyAnnouncement

    var body: some View {
        Toggle("允许局域网内的 Handy 查找此 Mac", isOn: Binding(
            get: { announcement.active },
            set: { if $0 { announcement.start() } else { announcement.stop() } }
        ))
        .accessibilityIdentifier("share.discoverable")
        if !announcement.message.isEmpty {
            Text(announcement.message).font(.caption).foregroundStyle(.secondary)
        }
    }
}

@available(macOS 14, *)
struct MacReceptionSummary: View {
    @ObservedObject var sharing: MacSharingSession
    @ObservedObject private var login = MacLoginItem.shared

    var body: some View {
        let reception = sharing.desktopReception
        VStack(alignment: .leading, spacing: 8) {
            Label {
                Text(reception.rawValue).font(.headline)
            } icon: {
                Image(systemName: reception == .listening ? "antenna.radiowaves.left.and.right" : "info.circle")
                    .foregroundStyle(reception == .listening ? Color.accentColor : Color.secondary)
            }
            .accessibilityIdentifier("share.reception.current")
            Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 6) {
                GridRow {
                    Text("注销或重启后").foregroundStyle(.secondary)
                    Text("首次登录前无法连接")
                        .accessibilityIdentifier("share.reception.beforeLogin")
                }
                GridRow {
                    Text("下次登录后").foregroundStyle(.secondary)
                    Text(sharing.startupStatus(login.status).rawValue)
                        .accessibilityIdentifier("share.reception.startup")
                }
                GridRow {
                    Text("防止闲置睡眠").foregroundStyle(.secondary)
                    Text(sharing.preventingIdleSleep ? "已请求" : "当前未请求")
                        .accessibilityIdentifier("share.reception.power")
                }
                GridRow {
                    Text("锁屏访问").foregroundStyle(.secondary)
                    Text(sharing.loginAccess.label)
                }
                if !sharing.protected && !sharing.displayAsleep {
                    GridRow {
                        Text("最近锁屏画面").foregroundStyle(.secondary)
                        Group {
                            if let result = sharing.lastLoginResult, let time = sharing.lastLoginCheck {
                                Text("\(result.rawValue) · \(time, style: .time)")
                            } else {
                                Text(sharing.loginAccess == .wake ? "仅唤醒时不采集" : "本次接收尚未验证")
                            }
                        }
                        .accessibilityIdentifier("share.lastLoginResult")
                    }
                }
            }
            Text("可以关窗或熄屏。退出 Handy 或整机睡眠会中断接收。")
                .font(.caption).foregroundStyle(.secondary)
        }
        .fixedSize(horizontal: false, vertical: true)
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityIdentifier("share.reception")
    }
}

@available(macOS 14, *)
private struct MacTrustedDevices: View {
    @ObservedObject var sharing: MacSharingSession
    @State private var removing: MacPairings.Peer?
    @State private var changing: MacPairings.Peer?

    private func scope(_ peer: MacPairings.Peer) -> String {
        var items = [peer.display ? (peer.input ? "屏幕与键鼠" : "仅查看屏幕") : "仅键鼠"]
        if peer.followsHostScope {
            items.append("文件与剪贴板跟随本机")
        } else {
            if peer.deviceFiles { items.append(peer.fileWrite ? "文件读写" : "文件只读") }
            if peer.clipboard { items.append("剪贴板") }
        }
        return items.joined(separator: " · ") + " · " + peer.id.suffix(8).uppercased()
    }

    private func differs(_ peer: MacPairings.Peer) -> Bool {
        peer.display != sharing.display || peer.input != sharing.control ||
            peer.deviceFiles != sharing.deviceFiles || peer.fileWrite != (sharing.fileWrite && sharing.deviceFiles) ||
            peer.clipboard != sharing.clipboard
    }

    var body: some View {
        if sharing.appOwned, !sharing.synthetic {
            Section("登录后接收") {
                MacReceptionSummary(sharing: sharing)
            }
            Section("自动接收与配对") {
                if sharing.captureNeedsAttention {
                    Label("屏幕共享已暂停", systemImage: "pause.circle")
                    Text("系统已停止或拒绝采集。重新打开 Handy 仍会暂停。请检查「隐私与安全性 → 录屏与系统录音」，再从这里恢复。")
                        .font(.caption).foregroundStyle(.secondary)
                    Button("恢复屏幕共享") { sharing.resumeCaptureLocally() }
                        .disabled(sharing.protected)
                        .accessibilityIdentifier("share.resumeCapture")
                }
                MacLoginToggle()
                Toggle("打开 Handy 时自动接收", isOn: $sharing.automaticReception)
                    .accessibilityIdentifier("share.onLaunch")
                Text("已配对设备可以直接连接。新设备必须先核对安全码。关闭窗口或切换页面不影响接收。")
                    .font(.caption).foregroundStyle(.secondary)
                Picker("防止 Mac 闲置睡眠", selection: $sharing.powerPolicy) {
                    ForEach(MacHostPower.Policy.allCases, id: \.self) { policy in
                        Text(policy.label).tag(policy)
                    }
                }
                .accessibilityIdentifier("share.availability")
                Toggle("远程控制期间防止闲置熄屏", isOn: $sharing.keepDesktopAwake)
                    .disabled(sharing.powerPolicy == .system)
                    .accessibilityIdentifier("share.keepDesktopAwake")
                Text(sharing.powerPolicy == .system
                     ? "跟随系统时不保持亮屏。仅在连接或返回远程桌面、点按休眠画面时请求唤醒。"
                     : "仅限已配对且获准控制的桌面。切到后台仍生效，断开即释放。保持当前亮度，使用电池时会增加耗电。")
                    .font(.caption).foregroundStyle(.secondary)
                Picker("Mac 锁屏时", selection: Binding(
                    get: { sharing.loginAccess },
                    set: { if sharing.canEditLoginAccess { sharing.loginAccess = $0 } }
                )) {
                    ForEach(MacLoginAccess.allCases, id: \.self) { access in
                        Text(access.label).tag(access)
                    }
                }
                .accessibilityIdentifier("share.loginScreen")
                .disabled(!sharing.canEditLoginAccess)
                if !sharing.canEditLoginAccess && !sharing.protected {
                    Text("更改锁屏访问权限前，请先断开远程控制。")
                        .font(.caption).foregroundStyle(.secondary)
                }
                Text("仅限已配对且获准控制的设备。系统锁屏可能显示账户和通知。macOS 决定能否显示和操作，解锁仍需系统验证。合盖睡眠或切换用户时暂停接收。")
                    .font(.caption).foregroundStyle(.secondary)
                if let notice = sharing.pairingNotice, sharing.review == nil {
                    Text(notice).fixedSize(horizontal: false, vertical: true)
                }
                if sharing.receiver == nil && sharing.paired.isEmpty {
                    Button("查看已配对的设备") { sharing.loadPairedDevices() }
                }
                ForEach(sharing.paired) { peer in
                    HStack {
                        VStack(alignment: .leading, spacing: 4) {
                            Text(peer.name).lineLimit(1)
                            Text(scope(peer)).font(.caption).foregroundStyle(.secondary)
                        }
                        Spacer()
                        if sharing.canEditPeer, differs(peer) {
                            Button("应用当前权限") { changing = peer }
                                .accessibilityIdentifier("share.updateScope")
                        }
                        Button("取消配对", role: .destructive) { removing = peer }
                            .accessibilityIdentifier("share.forget")
                    }
                }
            }
            .confirmationDialog("将当前权限应用到这台设备？", isPresented: Binding(
                get: { changing != nil }, set: { if !$0 { changing = nil } }
            ), titleVisibility: .visible, presenting: changing) { peer in
                Button("更新权限") { sharing.applyScope(to: peer) }
                Button("取消", role: .cancel) {}
            } message: { peer in
                Text("\(peer.name) · \(peer.id.suffix(8).uppercased()) 下次连接可\(sharing.durablePermissions)。")
            }
            .confirmationDialog("取消配对？", isPresented: Binding(
                get: { removing != nil }, set: { if !$0 { removing = nil } }
            ), titleVisibility: .visible, presenting: removing) { peer in
                Button("取消配对", role: .destructive) { sharing.forget(peer.id) }
                Button("保留", role: .cancel) {}
            } message: { peer in
                Text("\(peer.name) · \(peer.id.suffix(8).uppercased()) 将断开连接，下次需要重新配对。")
            }
        }
    }
}

@available(macOS 14, *)
private struct ActiveSharing: View {
    @ObservedObject var sharing: MacSharingSession
    let requestedSynthetic: Bool

    var body: some View {
        Form {
            if let (id, name, code) = sharing.review {
                Section("核对两端安全码") {
                    Text(name).lineLimit(2)
                    Text(code).font(.title.monospacedDigit()).privacySensitive()
                    if sharing.canRemember {
                        Toggle("本次连接不授权文件系统", isOn: Binding(
                            get: { sharing.excludesFiles },
                            set: { sharing.setExcludesFiles($0, for: id) }
                        ))
                        .toggleStyle(.checkbox)
                        .accessibilityIdentifier("share.noFilesThisTime")
                        if sharing.excludesFiles {
                            Text("临时访问 · " + sharing.temporaryDesktop.rawValue)
                            Text("不保存配对，不开放文件和剪贴板。最多 15 分钟，断开即结束。")
                                .font(.caption).foregroundStyle(.secondary)
                        } else {
                            Text(sharing.permissions).fixedSize(horizontal: false, vertical: true)
                            Text("记住这台设备，以后按已批准的权限直接连接。手选文件夹仅限本轮接收。")
                                .font(.caption).foregroundStyle(.secondary)
                        }
                        if let issue = sharing.pairingNotice { Text(issue).foregroundStyle(.orange) }
                        Button(sharing.excludesFiles ? "安全码一致，仅允许本次" : "安全码一致，允许并记住") {
                            sharing.approvePrimary(id)
                        }
                        .accessibilityIdentifier("share.remember")
                        .buttonStyle(.borderedProminent)
                    } else if sharing.synthetic {
                        Text(sharing.permissions).fixedSize(horizontal: false, vertical: true)
                    } else {
                        Text("仅限本次访问，请选择临时权限。").foregroundStyle(.secondary)
                    }
                    HStack {
                        Button("拒绝", role: .cancel) { sharing.receiver?.decide(id, allow: false) }
                        if sharing.synthetic {
                            Button("安全码一致，允许本次测试") { sharing.receiver?.decide(id, allow: true) }
                        }
                    }
                }
                .id(id)
                if !sharing.synthetic && !sharing.excludesFiles {
                    Section("临时连接") {
                        Text("不记住设备。最多 15 分钟，桌面断开即结束。仅文件模式可在限时内多次传输。")
                            .font(.caption).foregroundStyle(.secondary)
                        Menu("核对一致，选择临时权限") {
                            ForEach(sharing.temporaryChoices, id: \.self) { access in
                                Button(access.rawValue) { sharing.allowTemporarily(id, access: access) }
                            }
                        }.accessibilityIdentifier("share.temporary")
                    }
                }
            }
            if let item = sharing.lastRefusal {
                Section {
                    HStack {
                        Label("上次未能接入", systemImage: "info.circle")
                        Text(item.time, style: .time).foregroundStyle(.secondary)
                        Spacer()
                        Button("知道了", action: sharing.dismissRefusal)
                            .accessibilityIdentifier("share.clearRefusal")
                    }
                    Text(item.detail).fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("share.refusalReason")
                }
            }
            if let scope = sharing.temporaryAccess {
                Section("临时连接 · " + scope.rawValue) {
                    Text("最多 15 分钟，不添加配对。").font(.caption)
                    Button("结束临时连接") { sharing.receiver?.endTemporaryAccess() }
                        .accessibilityIdentifier("share.endTemporary")
                }
            }
            Section(sharing.synthetic ? "合成联调 · 仅测试图" : "共享此 Mac") {
                if requestedSynthetic != sharing.synthetic {
                    Text(sharing.synthetic ? "测试图接收已开启，未切换到真实共享。" : "已有共享正在接收，未切换到合成联调。")
                        .foregroundStyle(.orange)
                }
                Text(sharing.temporaryAccess?.rawValue ?? sharing.permissions).font(.headline)
                if !sharing.synthetic {
                    DeviceNameButton(target: .local, title: "本机名称")
                    VisitorNameRows()
                }
                if let device = sharing.primaryDevice {
                    LabeledContent("已连接设备") { DeviceAppearanceMenu(device: device) }
                }
                if sharing.display && !sharing.synthetic {
                    if let geometry = sharing.captured {
                        let original = "\(Int(geometry.native.width)) × \(Int(geometry.native.height))"
                        let output = "\(Int(geometry.output.width)) × \(Int(geometry.output.height))"
                        LabeledContent("发送画面", value: geometry.scaled ? "\(original) → \(output)" : "原始 \(output)")
                            .monospacedDigit()
                    } else {
                        LabeledContent("画面上限", value: "\(sharing.captureLimit.rawValue) · \(sharing.cadence.rawValue) 帧/秒")
                    }
                }
                Text(sharing.indicator + " · TCP 47993")
                if let latest = sharing.lastTransition, !sharing.protected, !sharing.displayAsleep {
                    HStack {
                        Text(latest.label).fixedSize(horizontal: false, vertical: true)
                        Spacer()
                        Text(latest.time, style: .time)
                    }
                    .font(.caption).foregroundStyle(.secondary)
                    .accessibilityIdentifier("share.lastTransition")
                }
                if sharing.canShowInvitation {
                    MacAction(title: "扫码配对", symbol: "qrcode", id: "share.qrcode") {
                        if sharing.canShowInvitation { sharing.showInvitation = true }
                    }
                }
                if let folder = sharing.folder, !sharing.synthetic {
                    Label("传输目录  \(folder.path)", systemImage: "folder")
                        .lineLimit(2).truncationMode(.middle).textSelection(.enabled)
                }
                if sharing.synthetic {
                    if sharing.metrics?.firstAckMS != nil {
                        MacAction(title: "播放动态测试图", symbol: "play.rectangle", id: "share.motion") {
                            sharing.playPattern()
                        }
                        .disabled(sharing.resizing)
                        MacAction(title: "切换测试图横竖方向", symbol: "rotate.right", id: "share.rotate") {
                            sharing.rotatePattern()
                        }
                        .disabled(sharing.resizing)
                    } else {
                        Text("已配对的设备可直接连接。新设备请在查看端选择这台 Mac，再核对安全码。")
                    }
                } else if sharing.canReceiveInput {
                    Text("对方选择「纯文字输入」时也拥有键鼠权限，请只批准可信设备。").font(.caption)
                }
                if sharing.transfers > 0 {
                    HStack {
                        ProgressView().controlSize(.small)
                        Text("文件传输 · 正在处理 \(sharing.transfers) 个请求").monospacedDigit()
                    }
                }
            }
            if sharing.temporaryAccess == nil, sharing.canReceiveInput, sharing.metrics?.firstAckMS != nil,
               !sharing.resizing || sharing.companion != .closed {
                CompanionControls(sharing: sharing)
            }
            if !sharing.synthetic && sharing.display && sharing.control && sharing.temporaryAccess == nil {
                HandyMicSettings(sharing: sharing)
            }
            Section {
                if sharing.clipboard && sharing.temporaryAccess == nil {
                    Button("立即撤销剪贴板权限") { sharing.revokeClipboard() }
                    .accessibilityIdentifier("share.revokeClipboard")
                }
                Button(sharing.synthetic ? "停止测试" : "停止接收，保留配对") { sharing.stop() }
                Text(sharing.synthetic ? "测试授权随接收结束。" : "要修改共享范围请先停止接收。要阻止设备再次连接，请取消配对。").font(.caption)
                if let receiver = sharing.receiver {
                    FingerprintReview(current: receiver.certificateFingerprint)
                    if !sharing.synthetic && !sharing.protected && sharing.listening {
                        DiscoveryToggle(announcement: sharing.announcement)
                    }
                }
            }
            MacTrustedDevices(sharing: sharing)
            if let metrics = sharing.metrics {
                Section {
                    DisclosureGroup("本次画面发送统计") {
                        SenderMetrics(value: metrics)
                    }
                }
            }
        }
        .formStyle(.grouped)
        .sheet(isPresented: $sharing.showInvitation) {
            if sharing.canShowInvitation, let receiver = sharing.receiver {
                MacInvitationSheet(fingerprint: receiver.certificateFingerprint, synthetic: sharing.synthetic)
            }
        }
        .onDisappear { sharing.showInvitation = false }
    }
}

@available(macOS 14, *)
private struct CompanionControls: View {
    @ObservedObject var sharing: MacSharingSession

    var body: some View {
        Section("第二台控制设备") {
            Text(sharing.synthetic ? "只能操作测试图，不能接收画面或文件。" :
                    "仅允许键鼠和文字输入，不提供画面或文件。两台设备共用键盘，拖拽时独占指针。")
                .font(.caption)
            if let device = sharing.secondDevice { DeviceAppearanceMenu(device: device) }
            switch sharing.companion {
            case .closed:
                MacAction(title: "邀请一台控制设备", id: "share.invite") { sharing.receiver?.inviteController() }
            case .waiting:
                Text("90 秒内选择「仅控制」或「纯文字输入」并配对。已有记录时选「重新请求授权」。")
                MacAction(title: "取消邀请", id: "share.cancelInvite") { sharing.receiver?.revokeController() }
            case .review(let id, let name, let code):
                Text(name).lineLimit(2)
                Text(code).font(.title.monospacedDigit()).privacySensitive()
                HStack {
                    MacAction(title: "拒绝邀请", id: "share.reject") { sharing.receiver?.decide(id, allow: false) }
                    Button("安全码一致，允许第二台设备输入") { sharing.receiver?.decide(id, allow: true) }
                }
            case .approved, .connected:
                Text(sharing.resizing ? "输入已暂停，画面更新后请重新连接第二台设备" :
                        (sharing.companion == .connected ? "第二台设备已连接" : "已授权，等待第二台设备连接"))
                Text("主桌面断开前可重连，断开后授权失效。").font(.caption)
                MacAction(title: "撤销第二台设备", id: "share.revoke") { sharing.receiver?.revokeController() }
            }
        }
    }
}

@available(macOS 14, *)
private struct SenderMetrics: View {
    let value: MacHostMetrics

    private func number(_ n: Double?) -> String {
        n.map { String(format: "%.1f", $0) } ?? "—"
    }

    var body: some View {
        Group {
            LabeledContent("桌面更新", value: "\(number(value.pictureUpdatesPerSecond)) 帧/秒")
            LabeledContent("媒体发送", value: "\(number(value.framesPerSecond)) 包/秒 · \(number(value.bytesPerSecond.map { $0 / 1000 })) KB/s")
            LabeledContent("当前画面上限", value: "\(value.displayRate.rawValue) kbps")
            LabeledContent("累计媒体", value: ByteCountFormatter.string(fromByteCount: Int64(value.mediaBytes), countStyle: .file))
            LabeledContent("最近采集 / 编码", value: "\(number(value.captureMS)) / \(number(value.encodeMS)) ms")
            LabeledContent("首帧确认 / 最近确认", value: "\(number(value.firstAckMS)) / \(number(value.ackMS)) ms")
            LabeledContent("待确认 / 峰值", value: "\(value.pendingFrames) / \(value.peakPendingFrames) 帧 · 当前 \(number(Double(value.pendingBytes) / 1024)) KiB")
            LabeledContent("整帧 / 增量 / 光标", value: "\(value.fullFrames) / \(value.tileFrames) / \(value.cursorFrames)")
            if value.feedback.count > 0 {
                let feedback = value.feedback
                LabeledContent("左键 / 右键松开至画面确认",
                               value: "\(number(feedback[.left])) / \(number(feedback[.right])) ms")
                LabeledContent("键盘输入 / 滚动至画面确认",
                               value: "\(number(feedback[.typing])) / \(number(feedback[.scroll])) ms")
                Text("从 Mac 收到操作到对端确认下一幅新采集的画面。排除光标和静止修复，其他内容变化也可能触发。")
                    .font(.caption).foregroundStyle(.secondary)
            }
            if value.earlyCursorFrames > 0 {
                LabeledContent("其中提前更新光标", value: "\(value.earlyCursorFrames) 帧")
            }
            if value.earlyEditFrames > 0 {
                LabeledContent("其中提前更新局部画面", value: "\(value.earlyEditFrames) 帧 · \(number(Double(value.earlyEditBytes) / 1024)) KiB")
            }
            if let charge = value.lastJPEGCharge {
                LabeledContent("最近 JPEG 发送预算", value: "\(number(Double(value.lastJPEGBytes) / 1024)) KiB · \(number(charge * 1000)) ms")
                if value.softenedPreviews > 0 {
                    LabeledContent("已降低预览细节", value: "\(value.softenedPreviews) 帧")
                }
            }
            if value.videoFrames > 0 {
                let encoder = value.hardwareVideo.map { $0 ? "硬件" : "软件" } ?? "未识别"
                LabeledContent("其中 H.264", value: "\(value.videoFrames) 帧 · \(number(Double(value.videoBytes) / 1024)) KiB · \(encoder)编码")
                LabeledContent("直接使用采集帧", value: "\(value.directVideoFrames) / \(value.videoFrames)")
                    .help("本次直接交给硬件编码器的采集帧数。尺寸或颜色信息不合适时为 0 也正常。")
                LabeledContent("直接写入编码缓冲", value: "\(value.pooledVideoFrames) / \(value.videoFrames)")
                    .help("将画面一次写入编码器的独立缓冲区。两行分别统计，每帧最多计入一行，分母是 H.264 总帧数。")
            }
            if value.skippedVideoFrames > 0 {
                LabeledContent("编码器单次跳帧", value: "\(value.skippedVideoFrames) 次")
            }
            if value.videoFallback {
                Text("本次连接已停用视频编码，继续发送 JPEG 和无损图块。").font(.caption)
            }
            LabeledContent("其中滚动复用", value: "\(value.scrollFrames) 帧 · \(number(Double(value.scrollBytes) / 1024)) KiB")
            LabeledContent("其中静止修复", value: "\(value.repairFrames) 帧 · \(number(Double(value.repairBytes) / 1024)) KiB")
            LabeledContent("缓存命中 / 图块", value: "\(value.references) / \(value.patches)")
            LabeledContent("静止跳过", value: "\(value.skipped) 次")
            Text("桌面更新不含纯光标和单独补清。媒体发送含两者，不含网络开销。首帧从收到配置开始计时，最近确认包含对端处理时间。JPEG 预算按包大小和所选码率换算，实际传输时间受网络影响。")
                .font(.caption).foregroundStyle(.secondary)
        }
        .monospacedDigit()
    }
}

@available(macOS 14, *)
struct HostPermissions: View {
    @ObservedObject var sharing: MacSharingSession
    @Environment(\.colorScheme) private var scheme
    @State private var startFailed = false
    @State private var checkedAt: Date?
    private var screen: Bool { sharing.systemAccess.screen }
    private var input: Bool { sharing.systemAccess.input }

    var body: some View {
        VStack(spacing: 0) {
            options
                .frame(minHeight: 0, maxHeight: .infinity)
            Divider()
            VStack(alignment: .leading, spacing: 8) {
                if let reason = sharing.blockedBy {
                    Label(reason.rawValue, systemImage: "exclamationmark.circle")
                        .foregroundStyle(HandyPalette(scheme: scheme).warning).fixedSize(horizontal: false, vertical: true)
                } else {
                    Text(sharing.permissions).fixedSize(horizontal: false, vertical: true)
                }
                HStack(spacing: 8) {
                    MacAction(title: "重新检查权限", symbol: "arrow.clockwise", id: "share.refresh") {
                        sharing.refreshPermissions()
                        checkedAt = Date()
                    }
                    Spacer(minLength: 0)
                    MacAction(title: "接收并显示二维码", symbol: "qrcode", id: "share.startWithCode") {
                        start(showCode: true)
                    }
                    MacAction(title: "开始接收", id: "share.start", prominent: true) {
                        start(showCode: false)
                    }
                }
                Text("新设备需核对安全码。停止接收会结束本次共享，已配对设备仍会保留。")
                    .font(.caption).foregroundStyle(.secondary)
            }
            .padding(.horizontal, 18).padding(.vertical, 12)
        }
        .onAppear { sharing.refreshPermissions() }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            sharing.refreshPermissions()
        }
        .alert("未开始接收", isPresented: $startFailed) {
            Button("知道了", role: .cancel) {}
        } message: {
            Text(sharing.blockedBy?.rawValue ?? sharing.note)
        }
    }

    private func start(showCode: Bool) {
        sharing.start(synthetic: false, showCode: showCode)
        startFailed = sharing.receiver == nil
    }

    private func openSettings(_ page: String) {
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?" + page) {
            NSWorkspace.shared.open(url)
        }
    }

    private var options: some View {
        Form {
            Section("共享此 Mac") {
                if sharing.appOwned, sharing.blockedBy == nil, sharing.note != "接收已关闭" {
                    Text(sharing.note).fixedSize(horizontal: false, vertical: true)
                }
                DeviceNameButton(target: .local, title: "本机名称")
                HStack {
                    Label(screen ? "已允许录屏" : "录屏未生效", systemImage: screen ? "checkmark.circle" : "circle")
                    Label(input ? "已允许辅助功能" : "辅助功能未生效", systemImage: input ? "checkmark.circle" : "circle")
                    Spacer()
                    if let checkedAt {
                        Text("已检查 \(checkedAt.formatted(date: .omitted, time: .standard))")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                }
                Button("全部允许") { sharing.allowAll() }
                    .accessibilityIdentifier("share.allowAll")
                Text("新设备需由你核对并允许。以下设置限定接收范围，不会自动扩大已配对设备的权限。")
                    .font(.caption).foregroundStyle(.secondary)
                Toggle("共享主屏幕", isOn: $sharing.display)
                    .onChange(of: sharing.display) { if !$0 { sharing.clipboard = false } }
                Toggle("允许已批准的设备使用键鼠和文字输入", isOn: $sharing.control)
                    .accessibilityIdentifier("share.control")
                    .onChange(of: sharing.control) { if !$0 { sharing.clipboard = false } }
                if sharing.display && !screen {
                    HStack {
                        Button("请求屏幕录制权限") {
                            _ = CGRequestScreenCaptureAccess()
                            sharing.refreshPermissions()
                        }
                        Button("打开录屏设置") { openSettings("Privacy_ScreenCapture") }
                    }
                    .buttonStyle(.bordered)
                }
                if !input {
                    HStack {
                        Button("请求辅助功能权限") {
                            let prompt = kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String
                            _ = AXIsProcessTrustedWithOptions([prompt: true] as CFDictionary)
                            sharing.refreshPermissions()
                        }
                        Button("打开辅助功能设置") { openSettings("Privacy_Accessibility") }
                    }
                    .buttonStyle(.bordered)
                }
                if (sharing.display && !screen) || (sharing.control && !input) {
                    Text("在「隐私与安全」允许当前 Handy，返回后点「重新检查权限」。若系统要求重新打开，请先退出再打开此版本。")
                        .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
                if sharing.display {
                    Picker("发送画面", selection: $sharing.captureLimit) {
                        ForEach(MacCaptureLimit.allCases, id: \.self) { limit in
                            Text(limit.rawValue).tag(limit)
                        }
                    }
                    .accessibilityIdentifier("share.captureLimit")
                    Picker("帧率上限", selection: $sharing.cadence) {
                        Text("60 帧/秒").tag(MacStreamCadence.smooth)
                        Text("30 帧/秒").tag(MacStreamCadence.standard)
                    }
                    .accessibilityIdentifier("share.cadence")
                    Text("只缩小发送画面，保持宽高比。日常滚动和视频建议 1080p、60 帧。静止时自动降帧。")
                        .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
                if sharing.display && sharing.control {
                    Toggle("允许主设备共享剪贴板文字", isOn: $sharing.clipboard)
                        .accessibilityIdentifier("share.clipboard")
                    if sharing.clipboard {
                        Text("已配对的主设备可同步新复制的文字，也可手动读取或替换剪贴板文字。请避免复制敏感内容。")
                            .font(.caption).fixedSize(horizontal: false, vertical: true)
                    }
                }
                if !sharing.display {
                    Text("只需控制时请勾选键鼠和文字输入。对方能操作此 Mac，收不到屏幕画面。").font(.caption)
                }
            }
            if !sharing.synthetic && sharing.display && sharing.control {
                HandyMicSettings(sharing: sharing)
            }
            Section("文件传输") {
                Text("本地卷权限可记住。手选传输文件夹仅限本轮接收，停止后需重新选择。")
                    .font(.caption).foregroundStyle(.secondary)
                Button(sharing.folder == nil ? "选择传输文件夹…" : "更换传输文件夹…") { sharing.chooseFolder() }
                if let folder = sharing.folder {
                    Button("移除传输文件夹") { sharing.folder = nil; sharing.fileWrite = false }
                    Label("传输目录  \(folder.path)", systemImage: "folder")
                        .lineLimit(2).truncationMode(.middle).textSelection(.enabled)
                    Text("允许浏览所选目录及子目录。旧版仅能访问该目录第一层的普通文件。").font(.caption)
                }
                Toggle("允许浏览此 Mac 的本地卷", isOn: Binding(
                    get: { sharing.deviceFiles },
                    set: { sharing.deviceFiles = $0; sharing.fileWrite = false }
                ))
                if sharing.deviceFiles {
                    Label("主设备可浏览和下载当前用户能访问的个人文件。隐藏项、链接和网络卷不开放。",
                          systemImage: "exclamationmark.triangle")
                        .font(.caption).fixedSize(horizontal: false, vertical: true)
                }
                if sharing.deviceFiles || sharing.folder != nil {
                    Toggle("允许上传新文件", isOn: $sharing.fileWrite)
                    Label(sharing.fileWrite ? "允许在可写目录新增文件。同名文件自动编号，保留原件。" :
                          "当前只读，可浏览和下载文件。", systemImage: sharing.fileWrite ? "arrow.up.doc" : "lock")
                        .font(.caption)
                } else { Text("文件传输已关闭。").font(.caption).foregroundStyle(.secondary) }
            }
            MacTrustedDevices(sharing: sharing)
        }
        .formStyle(.grouped)
    }
}
#endif
