#if os(macOS)
import ApplicationServices
import OfficeDisplayCore
import ScreenCaptureKit
import SwiftUI

@available(macOS 14, *)
@MainActor
private final class Sharing: ObservableObject {
    @Published var receiver: MacReceiver?
    @Published var review: (UUID, String, String)?
    @Published var control = false
    @Published var note = "接收已关闭"
    private var approved = false
    private var dimensions = CGSize.zero
    private var displayID: CGDirectDisplayID?
    private var keys = Set<CGKeyCode>()
    private var buttons = Set<Int>()

    func start() {
        guard receiver == nil, CGPreflightScreenCaptureAccess(), !control || AXIsProcessTrusted() else {
            note = "请先检查屏幕录制和辅助功能权限"
            return
        }
        do {
            let identity: MacHostIdentity
            if let saved = try Devices.read("host-tls") {
                identity = try JSONDecoder().decode(MacHostIdentity.self, from: saved)
            } else {
                identity = try MacHostIdentity()
                try Devices.add("host-tls", JSONEncoder().encode(identity))
            }
            let server = try MacReceiver(identity: identity, capture: { [weak self] in
                guard let self else { throw CancellationError() }
                return try await self.capture()
            }, input: { [weak self] value in
                self?.apply(value)
            }, event: { [weak self] event in
                guard let self else { return }
                switch event {
                case .listening: self.note = "正在等待电脑连接"
                case .review(let id, let name, let code): self.review = (id, name, code)
                case .authorized: self.approved = true; self.review = nil
                case .sharing: self.note = self.control ? "正在共享主屏幕和键鼠" : "正在共享主屏幕"
                case .disconnected:
                    self.review = nil
                    self.note = self.approved ? "等待已授权电脑重连" : "正在等待电脑连接"
                case .failed: self.stop(); self.note = "无法监听 TCP 47993"
                }
            })
            receiver = server
            server.start()
        } catch { note = "无法创建接收服务，请检查钥匙串和端口" }
    }

    func stop() {
        receiver?.stop()
        receiver = nil
        review = nil
        approved = false
        control = false
        note = "接收已关闭"
    }

    private func capture() async throws -> HostPicture {
        guard approved, CGPreflightScreenCaptureAccess() else { throw CancellationError() }
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        guard let display = content.displays.first(where: { $0.displayID == CGMainDisplayID() }),
              let mode = CGDisplayCopyDisplayMode(display.displayID) else { throw CancellationError() }
        let config = SCStreamConfiguration()
        config.width = mode.pixelWidth
        config.height = mode.pixelHeight
        guard max(config.width, config.height) <= 4096, config.width * config.height <= 8_847_360 else {
            throw PCDecoder.Failure.header
        }
        config.showsCursor = false
        let filter = SCContentFilter(display: display, excludingWindows: [])
        try Task.checkCancellation()
        let image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
        try Task.checkCancellation()
        displayID = display.displayID
        dimensions = CGSize(width: image.width, height: image.height)
        let bounds = CGDisplayBounds(display.displayID)
        let cursor = CGEvent(source: nil)?.location.mapToPixels(in: bounds, size: dimensions)
        return HostPicture(image: image, cursor: cursor)
    }

    private func apply(_ input: PCInput?) {
        guard let input else {
            for key in keys.sorted() { keyboard(key, false) }
            for button in buttons.sorted() { mouse(button, false, CGEvent(source: nil)?.location ?? .zero) }
            dimensions = .zero
            displayID = nil
            return
        }
        guard approved, control, AXIsProcessTrusted(), CGPreflightScreenCaptureAccess(),
              displayID == CGMainDisplayID(), dimensions.width > 0 else { return }
        let bounds = CGDisplayBounds(CGMainDisplayID())
        func point(_ x: Int, _ y: Int) -> CGPoint {
            CGPoint(x: bounds.minX + CGFloat(x) * bounds.width / dimensions.width,
                    y: bounds.minY + CGFloat(y) * bounds.height / dimensions.height)
        }
        switch input {
        case .move(let x, let y):
            let button = buttons.sorted().first
            let kind: CGEventType = button == 1 ? .leftMouseDragged :
                (button == 3 ? .rightMouseDragged : (button == 2 ? .otherMouseDragged : .mouseMoved))
            CGEvent(mouseEventSource: nil, mouseType: kind, mouseCursorPosition: point(x, y),
                    mouseButton: button == 3 ? .right : (button == 2 ? .center : .left))?.post(tap: .cghidEventTap)
        case .click(let x, let y, let b, let down): mouse(b, down, point(x, y))
        case .button(let b, let down): mouse(b, down, CGEvent(source: nil)?.location ?? .zero)
        case .scroll(let v, let h):
            CGEvent(scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 2,
                    wheel1: Int32(clamping: v), wheel2: Int32(clamping: h), wheel3: 0)?.post(tap: .cghidEventTap)
        case .key(let code, let down):
            if let key = PCKeys.macKey(code) { keyboard(key, down) }
        case .text(let text):
            for scalar in text.unicodeScalars {
                let units = Array(String(scalar).utf16)
                for down in [true, false] {
                    let event = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: down)
                    event?.keyboardSetUnicodeString(stringLength: units.count, unicodeString: units)
                    event?.post(tap: .cghidEventTap)
                }
            }
        case .relative: break
        }
    }

    private func keyboard(_ key: CGKeyCode, _ down: Bool) {
        guard keys.contains(key) != down else { return }
        if down { keys.insert(key) } else { keys.remove(key) }
        let event = CGEvent(keyboardEventSource: nil, virtualKey: key, keyDown: down)
        var flags = CGEventFlags()
        if !keys.isDisjoint(with: [54, 55]) { flags.insert(.maskCommand) }
        if !keys.isDisjoint(with: [56, 60]) { flags.insert(.maskShift) }
        if !keys.isDisjoint(with: [58, 61]) { flags.insert(.maskAlternate) }
        if !keys.isDisjoint(with: [59, 62]) { flags.insert(.maskControl) }
        event?.flags = flags
        event?.post(tap: .cghidEventTap)
    }

    private func mouse(_ button: Int, _ down: Bool, _ point: CGPoint) {
        guard buttons.contains(button) != down else { return }
        if down { buttons.insert(button) } else { buttons.remove(button) }
        let kind: CGEventType
        switch button {
        case 1: kind = down ? .leftMouseDown : .leftMouseUp
        case 3: kind = down ? .rightMouseDown : .rightMouseUp
        default: kind = down ? .otherMouseDown : .otherMouseUp
        }
        CGEvent(mouseEventSource: nil, mouseType: kind, mouseCursorPosition: point,
                mouseButton: button == 1 ? .left : (button == 3 ? .right : .center))?.post(tap: .cghidEventTap)
    }
}

private extension CGPoint {
    func mapToPixels(in bounds: CGRect, size: CGSize) -> CGPoint {
        CGPoint(x: (x - bounds.minX) * size.width / bounds.width, y: (y - bounds.minY) * size.height / bounds.height)
    }
}

@available(macOS 14, *)
struct HostPermissions: View {
    @StateObject private var sharing = Sharing()
    @State private var screen = CGPreflightScreenCaptureAccess()
    @State private var input = AXIsProcessTrusted()
    @Environment(\.scenePhase) private var phase

    var body: some View {
        Section("共享此 Mac · \(sharing.note)") {
            if sharing.receiver == nil {
                Button(screen ? "屏幕录制已授权" : "请求屏幕录制权限") {
                    screen = CGRequestScreenCaptureAccess()
                }.disabled(screen)
                if !input {
                    Button("打开辅助功能设置") {
                        NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")!)
                    }
                }
                Toggle("允许已批准的电脑使用键鼠", isOn: $sharing.control).disabled(!input)
                Button("开始接收") { sharing.start() }.disabled(!screen)
            } else {
                if let (id, name, code) = sharing.review {
                    Text("\(name) 请求\(sharing.control ? "查看和控制" : "查看")主屏幕，请核对 \(code)")
                        .font(.headline.monospacedDigit())
                    HStack {
                        Button("拒绝", role: .cancel) { sharing.receiver?.decide(id, allow: false) }
                        Button("安全码一致，允许本次共享") { sharing.receiver?.decide(id, allow: true) }
                    }
                }
                Button("停止接收并撤销授权", role: .destructive) { sharing.stop() }
            }
            Text("仅在可信网络开启。授权持续到停止接收，期间该电脑可重新连接。").font(.caption)
        }
        .onChange(of: phase) { _ in
            screen = CGPreflightScreenCaptureAccess()
            input = AXIsProcessTrusted()
            if !screen || (!input && sharing.control) { sharing.stop() }
        }
        .onDisappear { sharing.stop() }
    }
}
#endif
