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
    @Published var display = true
    @Published var folder: URL?
    @Published var transfers = 0
    @Published var synthetic = false
    private let pattern = SyntheticDesktop()
    @Published var note = "接收已关闭"
    private var approved = false
    private var dimensions = CGSize.zero
    private var displayID: CGDirectDisplayID?
    private var keys = Set<CGKeyCode>()
    private var buttons = Set<Int>()

    var permissions: String {
        if synthetic { return "操作合成色块（不共享真实桌面、键鼠或文件）" }
        var access = [String]()
        if display { access.append(control ? "查看和控制主屏幕" : "查看主屏幕") }
        if let folder { access.append("列出、下载和新增「\(folder.lastPathComponent)」中的文件") }
        return access.joined(separator: "，")
    }

    func chooseFolder() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.prompt = "选择传输文件夹"
        panel.message = "已批准的电脑可以列出和下载此目录的普通文件，也可以上传。建议新建空文件夹。"
        panel.begin { [weak self] result in
            guard result == .OK, self?.receiver == nil else { return }
            self?.folder = panel.url
        }
    }

    func start() {
        guard receiver == nil, synthetic || display || folder != nil,
              synthetic || !display || CGPreflightScreenCaptureAccess(),
              !control || (display && AXIsProcessTrusted()) else {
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
            let server = try MacReceiver(identity: identity, sharedFolder: synthetic ? nil : folder,
                                         allowDisplay: synthetic || display,
                                         allowInput: synthetic || control, capture: { [weak self] in
                guard let self else { throw CancellationError() }
                if self.synthetic { return try self.pattern.capture() }
                return try await self.capture()
            }, input: { [weak self] value in
                guard let self else { return }
                if self.synthetic { self.pattern.apply(value) }
                else { self.apply(value) }
            }, event: { [weak self] event in
                guard let self else { return }
                switch event {
                case .listening: self.note = "正在等待电脑连接"
                case .review(let id, let name, let code): self.review = (id, name, code)
                case .authorized: self.approved = true; self.review = nil
                case .sharing:
                    self.note = self.synthetic ? "正在合成联调" : (self.control ? "正在共享主屏幕和键鼠" : "正在共享主屏幕")
                case .fileSessions(let active): self.transfers = active
                case .disconnected:
                    self.review = nil
                    self.note = self.approved ? "等待已授权电脑重连" : "正在等待电脑连接"
                case .failed: self.stop(); self.note = "无法监听 TCP 47993"
                }
            })
            receiver = server
            server.start()
        } catch is TransferError { note = "无法打开传输文件夹，请重新选择" }
        catch { note = "无法创建接收服务，请检查钥匙串和端口" }
    }

    func stop() {
        receiver?.stop()
        receiver = nil
        review = nil
        approved = false
        control = false
        folder = nil
        transfers = 0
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
        case .relative(let dx, let dy):
            guard let current = CGEvent(source: nil)?.location.mapToPixels(in: bounds, size: dimensions) else { return }
            apply(.move(max(0, min(Int(dimensions.width) - 1, Int(current.x) + dx)),
                        max(0, min(Int(dimensions.height) - 1, Int(current.y) + dy))))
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
                Toggle("合成联调", isOn: $sharing.synthetic)
                    .onChange(of: sharing.synthetic) { _ in
                        sharing.folder = nil
                        sharing.control = false
                    }
                if sharing.synthetic {
                    Text("仅发送合成色块，输入只改变测试图。不会共享真实桌面、键鼠或文件。").font(.caption)
                } else {
                    Toggle("共享主屏幕", isOn: $sharing.display)
                        .onChange(of: sharing.display) { enabled in if !enabled { sharing.control = false } }
                    if sharing.display {
                        Button(screen ? "屏幕录制已授权" : "请求屏幕录制权限") {
                            screen = CGRequestScreenCaptureAccess()
                        }.disabled(screen)
                        if !input {
                            Button("打开辅助功能设置") {
                                NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")!)
                            }
                        }
                        Toggle("允许已批准的电脑使用键鼠", isOn: $sharing.control).disabled(!input)
                    }
                    Button(sharing.folder == nil ? "选择传输文件夹…" : "更换传输文件夹…") { sharing.chooseFolder() }
                    if sharing.folder != nil {
                        Button("关闭文件共享") { sharing.folder = nil }
                    }
                }
                Button("开始接收") { sharing.start() }
                    .disabled(!sharing.synthetic && (sharing.display ? !screen : sharing.folder == nil))
            } else {
                if let (id, name, code) = sharing.review {
                    Text("\(name) 请求\(sharing.permissions)，请核对 \(code)")
                        .font(.headline.monospacedDigit())
                    HStack {
                        Button("拒绝", role: .cancel) { sharing.receiver?.decide(id, allow: false) }
                        Button("安全码一致，允许本次共享") { sharing.receiver?.decide(id, allow: true) }
                    }
                }
                Button("停止接收并撤销授权", role: .destructive) { sharing.stop() }
            }
            if let folder = sharing.folder {
                Text("传输目录  \(folder.path)").lineLimit(2).truncationMode(.middle)
                Text("对方可以列出、下载和新增普通文件。不会共享隐藏文件和子目录。").font(.caption)
                if sharing.transfers > 0 {
                    Label("正在进行 \(sharing.transfers) 个文件操作", systemImage: "arrow.up.arrow.down")
                }
            }
            Text("仅在可信网络开启。授权持续到停止接收，期间该电脑可重新连接。").font(.caption)
        }
        .onChange(of: phase) { _ in
            screen = CGPreflightScreenCaptureAccess()
            input = AXIsProcessTrusted()
            if sharing.receiver != nil && !sharing.synthetic && sharing.display && (!screen || (!input && sharing.control)) {
                sharing.stop()
            }
        }
        .onDisappear { sharing.stop() }
    }
}
#endif
