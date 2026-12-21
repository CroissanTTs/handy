#if os(macOS)
import AppKit
import OfficeDisplayCore
import ScreenCaptureKit

/// One system decision may outlive the requesting connection or its login
/// timeout. Serialize requests across both sources. Only the latest waiter
/// can proceed and it must obtain its own fresh content and filters.
@available(macOS 14, *)
@MainActor
final class MacScreenRequests {
    private let paused: @MainActor () -> Bool
    private let pause: @MainActor () -> Void
    private var busy = false
    private var waiter: (UUID, CheckedContinuation<Bool, Never>)?

    init(paused: @escaping @MainActor () -> Bool, pause: @escaping @MainActor () -> Void) {
        self.paused = paused
        self.pause = pause
    }

    func perform<Value>(_ request: @MainActor () async throws -> Value) async throws -> Value {
        try Task.checkCancellation()
        if busy {
            let id = UUID()
            let admitted = await withTaskCancellationHandler {
                await withCheckedContinuation { continuation in
                    waiter?.1.resume(returning: false)
                    waiter = (id, continuation)
                }
            } onCancel: {
                Task { @MainActor [weak self] in
                    guard let self, let (token, waiting) = self.waiter, token == id else { return }
                    self.waiter = nil
                    waiting.resume(returning: false)
                }
            }
            guard admitted else { throw CancellationError() }
        }
        busy = true
        defer {
            let next = waiter
            waiter = nil
            busy = next != nil
            next?.1.resume(returning: true)
        }
        try Task.checkCancellation()
        guard !paused() else { throw MacCaptureRestriction() }
        do {
            let result = try await request()
            try Task.checkCancellation()
            return result
        } catch {
            // A late refusal belongs to the Mac owner even if a viewer left.
            if MacCaptureRestriction.matches(error) { pause() }
            throw error
        }
    }
}

/// Host-local preference. A viewer can never request or elevate this scope.
enum MacLoginAccess: String, CaseIterable {
    case wake, view, control

    var label: String {
        switch self {
        case .wake: return "仅唤醒"
        case .view: return "查看系统锁屏"
        case .control: return "查看并操作系统锁屏"
        }
    }
}

/// Shown on the host after local return. No login image, process identifier,
/// window title, account name or input is persisted.
enum MacLoginResult: String {
    case noWindow = "系统未提供可共享的登录窗口"
    case interrupted = "系统锁屏采集中断"
    case blank = "系统返回空白画面"
    case timeout = "等待系统锁屏画面超时"
    case denied = "屏幕录制权限不可用"
    case restricted = "系统已停止或拒绝采集，等待本机处理"
    case captured = "已取得系统锁屏画面"
}

@available(macOS 14, *)
@MainActor
protocol MacLoginStream: AnyObject {
    var failure: MacLoginResult { get }
    /// A nil image ends this source. Callbacks from an old source are ignored.
    func start(_ receive: @escaping @MainActor (CGImage?) -> Void)
    func stop()
    func send(_ input: PCInput)
}

enum MacLoginSurface {
    /// Reject transparent, black and flat substitutes from WindowServer. This
    /// test operates only on an already allow-listed stream. It is never an
    /// authorization check or a way to identify a normal desktop.
    static func visible(_ image: CGImage) -> Bool {
        let width = 96, height = 54
        var pixels = [UInt8](repeating: 0, count: width * height)
        return pixels.withUnsafeMutableBytes { bytes in
            guard let context = CGContext(data: bytes.baseAddress, width: width, height: height,
                bitsPerComponent: 8, bytesPerRow: width, space: CGColorSpaceCreateDeviceGray(),
                bitmapInfo: CGImageAlphaInfo.none.rawValue) else { return false }
            context.interpolationQuality = .low
            context.draw(image, in: CGRect(x: 0, y: 0, width: width, height: height))
            var low = 255, high = 0, visible = 0
            for value in bytes {
                low = min(low, Int(value))
                high = max(high, Int(value))
                if value > 16 { visible += 1 }
            }
            return high - low >= 16 && visible >= 12
        }
    }
}

@MainActor
struct MacLoginEvents {
    private var keys = MacKeyState()
    private var buttons = MacPointerButtons()
    private var cursor: CGPoint?

    /// A separate, short-lived input state. Never consult the normal
    /// desktop cursor, selection, clipboard, application shortcuts or IME.
    mutating func apply(_ input: PCInput, geometry: MacCaptureGeometry, post: (CGEvent) -> Void) {
        let width = Int(geometry.output.width), height = Int(geometry.output.height)
        let position = cursor ?? CGPoint(x: width / 2, y: height / 2)
        func contains(_ x: Int, _ y: Int) -> Bool { (0..<width).contains(x) && (0..<height).contains(y) }
        let event: CGEvent?
        switch input {
        case .move(let x, let y):
            guard contains(x, y) else { return }
            cursor = CGPoint(x: x, y: y)
            event = buttons.move(to: geometry.displayPoint(x: x, y: y))
        case .relative(let dx, let dy):
            let x = min(width - 1, max(0, Int(position.x) + max(-width, min(width, dx))))
            let y = min(height - 1, max(0, Int(position.y) + max(-height, min(height, dy))))
            cursor = CGPoint(x: x, y: y)
            event = buttons.move(to: geometry.displayPoint(x: x, y: y))
        case .click(let x, let y, let button, let down):
            guard button == 1, contains(x, y) else { return }
            cursor = CGPoint(x: x, y: y)
            event = buttons.change(1, down, at: geometry.displayPoint(x: x, y: y))
        case .button(let button, let down):
            guard button == 1 else { return }
            event = buttons.change(1, down, at: geometry.displayPoint(x: Int(position.x), y: Int(position.y)))
        case .key(let code, let down):
            guard let key = PCKeys.macKey(code),
                  key <= 53 || [56, 57, 58, 60, 61, 117, 123, 124, 125, 126].contains(key)
                    || PCKeys.keypad.contains(key),
                  let change = keys.apply(code: code, down: down),
                  let keyEvent = MacKeyboardButton.remoteKeyEvent(change) else { return }
            post(keyEvent)
            return
        case .text(let value):
            // Mobile keyboards use the protocol's normal composed-text path.
            // Keep submission a separate physical action. No multiline paste.
            guard value.utf16.count <= 64, value.rangeOfCharacter(from: .controlCharacters) == nil,
                  value.rangeOfCharacter(from: .newlines) == nil else { return }
            for scalar in value.unicodeScalars {
                let units = Array(String(scalar).utf16)
                for down in [true, false] {
                    guard let edge = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: down) else { return }
                    edge.flags = []
                    edge.keyboardSetUnicodeString(stringLength: units.count, unicodeString: units)
                    post(edge)
                }
            }
            return
        case .scroll, .scrollAt: return
        }
        guard let event else { return }
        event.flags = []
        post(event)
    }
}

/// This is intentionally separate from desktop capture. Never broaden this
/// filter to a whole display, use a desktop screenshot, or fall back to the
/// previous image when the OS withholds its login windows.
@available(macOS 14, *)
@MainActor
final class MacSystemLoginStream: MacLoginStream {
    private let requests: MacScreenRequests

    init(requests: MacScreenRequests) { self.requests = requests }

    private(set) var failure: MacLoginResult = .interrupted
    private var receiver: (@MainActor (CGImage?) -> Void)?
    private var feed: MacDisplayFeed?
    private var reader: Task<Void, Never>?
    private var needsFrame = false
    private var process: NSRunningApplication?
    private var geometry: MacCaptureGeometry?
    private var events = MacLoginEvents()

    private static func ownerIsLocked() -> Bool {
        let state = MacConsoleState.Snapshot.current()
        return state.active && (state.lockReported || state.systemLoginActive) && !state.displayAsleep
    }

    private static func isLogin(_ app: NSRunningApplication) -> Bool {
        !app.isTerminated && app.bundleIdentifier == "com.apple.loginwindow" &&
            app.executableURL?.path == "/System/Library/CoreServices/loginwindow.app/Contents/MacOS/loginwindow"
    }

    private static func mapping() -> MacCaptureGeometry? {
        let id = CGMainDisplayID()
        guard let mode = CGDisplayCopyDisplayMode(id) else { return nil }
        return MacCaptureGeometry(displayID: id, bounds: CGDisplayBounds(id),
                                  pixelWidth: mode.pixelWidth, pixelHeight: mode.pixelHeight, limit: .hd)
    }

    private var valid: Bool {
        guard receiver != nil, let process, let geometry, Self.isLogin(process),
              Self.ownerIsLocked(), Self.mapping() == geometry else { return false }
        return true
    }

    func start(_ receive: @escaping @MainActor (CGImage?) -> Void) {
        guard receiver == nil else { return }
        receiver = receive
        reader = Task { [weak self, requests] in
            do {
                guard Self.ownerIsLocked(), CGPreflightScreenCaptureAccess(), let mapping = Self.mapping() else {
                    self?.fail()
                    return
                }
                let content = try await requests.perform {
                    guard Self.ownerIsLocked(), Self.mapping() == mapping else { throw CancellationError() }
                    return try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
                }
                try Task.checkCancellation()
                guard let self, self.receiver != nil else { return }
                guard Self.ownerIsLocked(), Self.mapping() == mapping,
                      let screen = content.displays.first(where: { $0.displayID == mapping.displayID }) else {
                    return self.fail()
                }
                // Match the executable as well as the bundle identifier and the
                // owner of an actual visible window on the shared monitor.
                let candidates = content.applications.filter { app in
                    app.bundleIdentifier == "com.apple.loginwindow" && content.windows.contains { window in
                        window.isOnScreen && window.owningApplication?.processID == app.processID &&
                            window.frame.intersects(screen.frame) && window.frame.width >= 32 && window.frame.height >= 32
                    }
                }
                guard candidates.count == 1, let candidate = candidates.first,
                      let login = NSRunningApplication(processIdentifier: candidate.processID),
                      Self.isLogin(login) else {
                    self.failure = .noWindow
                    return self.fail()
                }
                let filter = SCContentFilter(display: screen, including: [candidate], exceptingWindows: [])
                if #available(macOS 14.2, *) { filter.includeMenuBar = false }
                let feed = try MacDisplayFeed(filter: filter, width: Int(mapping.output.width),
                                              height: Int(mapping.output.height), cadence: .standard,
                                              loginWindow: true) { [weak self] in self?.changed() }
                self.process = login
                self.geometry = mapping
                self.feed = feed
                try await requests.perform {
                    guard self.valid else { throw CancellationError() }
                    try await feed.start()
                }
                try Task.checkCancellation()
                self.reader = nil
                self.changed()
            } catch { self?.fail(error) }
        }
    }

    /// Keep one consumer. Changes arriving during start or conversion are
    /// coalesced into a read of the newest surface.
    private func changed() {
        guard receiver != nil, let feed else { return }
        needsFrame = true
        guard reader == nil else { return }
        reader = Task { [weak self] in
            defer { self?.reader = nil }
            do {
                while let self, self.needsFrame, self.valid {
                    self.needsFrame = false
                    let image = try await feed.image()
                    try Task.checkCancellation()
                    guard self.valid else { return self.fail() }
                    self.receiver?(image)
                }
                if self?.valid == false { self?.fail() }
            } catch { self?.fail(error) }
        }
    }

    private func fail(_ error: Error? = nil) {
        if let error, MacCaptureRestriction.matches(error) { failure = .restricted }
        let receive = receiver
        stop()
        receive?(nil)
    }

    func stop() {
        receiver = nil
        reader?.cancel()
        reader = nil
        feed?.stop()
        feed = nil
        process = nil
        geometry = nil
        events = MacLoginEvents()
        needsFrame = false
    }

    func send(_ input: PCInput) {
        guard valid, let process, let geometry, AXIsProcessTrusted() else { return }
        // Address only the verified owner of the displayed window. Never use
        // the global event tap or redirect an event to another foreground app.
        events.apply(input, geometry: geometry) { [weak self] event in
            guard self?.valid == true, self?.process === process else { return }
            event.postToPid(process.processIdentifier)
        }
    }
}
#endif
