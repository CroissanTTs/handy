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

    func updateUIView(_ view: UIView, context: Context) {}
}

@MainActor
private final class LayoutInput: DesktopInputLink {
    var edits: [PCInput]?
    func input(_ value: PCInput) {
        guard edits != nil else { return assertionFailure("No input expected in a layout test") }
        edits?.append(value)
    }
    func stop() {}
    var releases = 0
    func releaseInputs() { releases += 1 }
    var changes: [PCDisplayRate] = []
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
        // Let the run loop drain pending UIKit callbacks inside each fixture.
        // Running the whole suite on the main dispatch queue blocks its own callbacks.
        RunLoop.main.perform {
            do { try Self.check(); exit(0) }
            catch { print("Layout check failed", error); exit(1) }
        }
        return true
    }

    private struct Failure: Error { let detail: String }

    private static func check() throws {
        try checkInvitationAndRouting()
        try checkInterruptedInputMenu()
        try directKeyboard()
        for (width, height) in [(320, 568), (390, 763), (507, 730), (744, 320), (834, 1194), (1194, 834)] {
            print("Checking UIKit file controls at \(width) × \(height)")
            try fileControls(CGSize(width: width, height: height))
        }
        print("UIKit transfer, selection, read-only roots, withdrawal and recovery passed at 6 sizes")
        let cases: [(Int, Int, PCMode)] = [
            (320, 480, .desktop), (390, 763, .control), (568, 276, .desktop),
            (744, 320, .control), (507, 730, .desktop), (834, 1194, .desktop),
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
        for (w, h) in [(568, 276), (595, 300), (596, 300), (750, 382), (844, 188)] {
            try measure(CGSize(width: w, height: h), .desktop, production: true, shortWindow: true)
        }
        print("UIKit compact landscape toolbar passed at 5 sizes")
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
        print("UIKit synthetic Windows invitation and per-destination direct preference passed")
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
        func blocked(_ menu: UUID) throws {
            guard !remote.beginDirectTyping(generation: menu),
                  !remote.beginShortcuts(generation: menu),
                  !remote.sendShortcut([17, 67], generation: menu),
                  remote.prepareBatch(generation: menu) == nil,
                  remote.beginActions(at: .voice, generation: menu) == nil,
                  try !remote.sendDraft("stale", generation: menu),
                  sink.edits?.isEmpty == true else {
                throw Failure(detail: "An old input menu crossed the authorization boundary")
            }
        }
        remote.fixtureEvent(.features(granted))
        remote.fixtureEvent(.frame(frame))
        guard remote.canInput else { throw Failure(detail: "Missing initial input grant") }
        let firstMenu = remote.inputGeneration
        guard remote.beginShortcuts(generation: firstMenu) else { throw Failure(detail: "No shortcut panel") }
        let firstPanel = remote.inputGeneration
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
        guard remote.needsResume else { throw Failure(detail: "Recovered without confirmation") }
        try blocked(remote.inputGeneration)
        remote.resumeInput()
        try blocked(secondMenu)
        try blocked(secondPanel)
        guard let fresh = remote.prepareBatch(generation: remote.inputGeneration),
              try remote.sendDraft("fresh", generation: fresh), sink.edits == [.text("fresh")] else {
            throw Failure(detail: "Expected exactly one confirmed edit after resuming")
        }
        print("UIKit inactive menu blocked across input revocation, reconnect and resume")
    }

    private static func fileControls(_ size: CGSize) throws {
        let bounds = CGRect(origin: .zero, size: size)
        let container = UIWindow(frame: bounds)
        let peer = FileFixture()
        let target = FileTarget(address: "测试电脑 · 合成的长设备名称", client: peer)
        let overlay = FileBrowser(target: target)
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
            root.setNeedsLayout()
            root.layoutIfNeeded()
            RunLoop.current.run(until: Date().addingTimeInterval(0.13))
            root.layoutIfNeeded()
            var frames: [String: CGRect] = [:]
            func collect(_ view: UIView) {
                guard !view.isHidden, view.alpha > 0.1 else { return }
                if let name = view.accessibilityIdentifier, name.hasPrefix("fixture.file") {
                    frames[String(name.dropFirst("fixture.".count))] = view.convert(view.bounds, to: root)
                }
                view.subviews.forEach(collect)
            }
            collect(root)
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
        func settle() { RunLoop.current.run(until: Date().addingTimeInterval(0.02)) }
        func mark(_ text: String) {
            field.setMarkedText(text, selectedRange: NSRange(location: text.utf16.count, length: 0))
            field.sendActions(for: .editingChanged)
            settle()
        }
        mark("zhong")
        guard field.markedTextRange != nil, edits.isEmpty else { throw Failure(detail: "Pinyin escaped") }
        field.deleteBackward()
        settle()
        guard edits.isEmpty else { throw Failure(detail: "Composing backspace escaped") }
        mark("中文🙂")
        field.unmarkText()
        field.sendActions(for: .editingChanged)
        settle()
        guard edits == [.commit("中文🙂")], field.text == "" else {
            throw Failure(detail: "Candidate submission \(edits.count), marked \(field.markedTextRange != nil), units \(field.text?.utf16.count ?? -1)")
        }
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
        guard edits == [.commit("中文🙂"), .commit("a"), .commit("a"), .backward, .commit("b"), .enter]
        else { throw Failure(detail: "Repeated characters or return changed order") }
        field.insertText("discard")
        active = false
        settle()
        active = true
        field.insertText("new")
        settle()
        guard edits.last == .commit("new"), edits.count == 7 else { throw Failure(detail: "Lost focus retained text") }
        field.insertText("late")
        field.finish()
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
        _ = invalid.delegate?.textFieldShouldReturn?(invalid)
        guard rejected.count == 1, !rejected.contains(.enter) else {
            throw Failure(detail: "Editing key followed an oversized submission")
        }
        invalid.insertText("OK")
        settle()
        (invalid.rightView as? UIButton)?.sendActions(for: .touchUpInside)
        guard rejected.suffix(2) == [.commit("OK"), .backward] else { throw Failure(detail: "Delete button") }
        print("UIKit marked text, confirmed insertion, cancellation, deletion and focus passed")
    }

    private static func measure(_ size: CGSize, _ mode: PCMode, production: Bool = false,
                                shortWindow: Bool = false) throws {
        let bounds = CGRect(origin: .zero, size: size)
        let container = UIWindow(frame: bounds)
        let remote = Remote()
        let sink = LayoutInput()
        remote.attachFixture(sink)
        remote.mode = mode
        remote.features = try PCFeatures(platform: "windows", capabilities: ["input", "input-v1", "files-v1",
                                                                                    "clipboard-v1", "reconfigure"],
                                         splitMode: mode.displays ? mode : nil)
        if mode.displays {
            let image = UIGraphicsImageRenderer(size: CGSize(width: 128, height: 64)).image { context in
                UIColor.darkGray.setFill()
                context.fill(CGRect(x: 0, y: 0, width: 128, height: 64))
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
        metrics.transport.record(seconds: 0.035, input: false)
        if mode == .desktop {
            metrics.transport.record(seconds: 0.021, input: true)
            metrics.feedback.note(.button(3, false), at: 1)
            metrics.feedback.frame(1, began: 1.04, cursorOnly: false)
            _ = metrics.feedback.acknowledge(1, at: 1.09)
        }
        remote.metrics = metrics
        remote.ready = true
        let overlay = Desktop(remote: remote, checkMobileLayout: !production)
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
                if key.configuration?.title != "实体键" || key.accessibilityLabel != "转发实体键盘" {
                    frames["ambiguousKeyboard"] = .zero
                }
                if key.isFirstResponder || key.canBecomeFirstResponder {
                    frames["unexpectedFocus"] = .zero
                }
            }
            node.subviews.forEach(collect)
        }
        collect(root)
        if shortWindow {
            let failure = Failure(detail: "Short landscape \(size) \(frames)")
            let single = size.width >= 596
            let limit = bounds.insetBy(dx: -1, dy: -1)
            guard frames["ambiguousKeyboard"] == nil, let pane = frames["panel"],
                  pane.height <= (single ? 48 : 108), limit.contains(pane),
                  let input = frames["quickInput"], input.width >= 47, limit.contains(input),
                  !pane.intersects(input), frames["sender"] == nil, frames["directStart"] == nil else { throw failure }
            let ids = ["shortcuts", "keyboard", "fullPadStart", "zoom", "actions", "more"]
            for id in ids {
                guard let control = frames[id], control.width >= 43, control.height >= 43,
                      pane.insetBy(dx: -1, dy: -1).contains(control),
                      ids.filter({ $0 != id }).allSatisfy({ frames[$0]?.intersects(control.insetBy(dx: 1, dy: 1)) != true })
                else { throw failure }
            }
            return
        }
        if production {
            let expected = mode == .desktop || mode == .control ? 1 : 0
            guard container.isHidden, canvases.count == expected else {
                throw Failure(detail: "Expected \(expected) input surfaces for \(mode.rawValue), got \(canvases.count)")
            }
            let changed = remote.changeDisplayRate(.kbps512, generation: remote.inputGeneration)
            guard mode.displays == changed, sink.changes == (mode.displays ? [.kbps512] : []) else {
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
                guard editors.isEmpty, canvases.count == expected,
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
                let oldInput = remote.routedInput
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

                func verifyCanvases(_ count: Int, after action: String) throws {
                    RunLoop.current.run(until: Date().addingTimeInterval(0.08))
                    root.layoutIfNeeded()
                    canvases.removeAll()
                    collect(root)
                    guard canvases.count == count, canvases.first !== canvas else {
                        throw Failure(detail: "Unexpected desktop surface after " + action)
                    }
                }

                try verifyCanvases(1, after: "focus change")
                let image = remote.frame
                remote.frame = nil
                try verifyCanvases(0, after: "display invalidation")
                guard remote.desktopZoom == DesktopZoom() else { throw Failure(detail: "Prior crop survived invalidation") }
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
              (frames["rate"] != nil) == mode.displays,
              (frames["zoom"] != nil) == mode.displays,
              (frames["pad"] != nil) == wantsPad, (frames["keyboard"] != nil) == permitsKeys,
              frames["ambiguousKeyboard"] == nil, frames["unexpectedFocus"] == nil else { throw error }
        if let tag = frames["pointingMode"] {
            guard tolerance.contains(tag), bar.insetBy(dx: -1, dy: -1).contains(tag),
                  tag.width >= 24, tag.height >= 12,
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
            let moves: [PCInput] = mode == .desktop ? [.move(21, 31)] : []
            guard !remote.usingFullPad, remote.canInput,
                  sink.edits == [.relative(3, 7), .button(3, true), .button(3, false), .scroll(-120, 0)] + moves
            else { throw Failure(detail: "Full-screen trackpad routing") }
            sink.edits = nil
        }
        let priorMenu = remote.inputGeneration
        guard remote.beginShortcuts(generation: priorMenu) == permitsKeys else { throw error }
        if permitsKeys {
            let key = remote.inputGeneration
            sink.edits = []
            previous(.button(1, true))
            guard key != priorMenu, remote.showingShortcuts, !remote.canInput, !remote.canOpenFiles,
                  !remote.beginZoom(generation: key), remote.beginActions() == nil,
                  remote.prepareBatch(generation: key) == nil, !remote.beginFullPad(generation: key),
                  !remote.beginDirectTyping(generation: key),
                  !remote.sendShortcut([91, 67], generation: priorMenu),
                  !remote.sendShortcut([91, 91], generation: key),
                  !remote.sendShortcut([], generation: key), !remote.sendShortcut([300], generation: key),
                  remote.sendShortcut([91, 67], generation: key) else { throw error }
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
            remote.endShortcuts(generation: priorMenu)
            guard remote.showingShortcuts else { throw error }
            remote.endShortcuts(generation: key)
            guard !remote.showingShortcuts, remote.canInput,
                  !remote.sendShortcut([91, 67], generation: key),
                  !remote.sendShortcut([91, 67], generation: remote.inputGeneration),
                  sink.edits == PCKeys.chord([91, 67]) else { throw error }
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
                  field.height >= 43, field.width >= 124, finish.width >= 43, finish.height >= 43,
                  fields.count == 1, (fields.first?.rightView != nil) == (mode != .text),
                  panel.contains(field), panel.contains(finish), !field.intersects(finish),
                  frames["keyboard"] == nil, frames["pad"] == nil, frames["sender"] == nil, canvases.isEmpty
            else { throw Failure(detail: "Direct keyboard layout \(size) \(frames)") }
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
                  try remote.sendDirect(.enter, generation: key) else { throw Failure(detail: "Direct input grant") }
            if mode == .text {
                do {
                    _ = try remote.sendDirect(.backward, generation: key)
                    throw Failure(detail: "Text-only backspace")
                } catch ActionRecipe.Failure.textOnly {}
                guard sink.edits == [.text("中文🙂"), .text("\n")] else { throw Failure(detail: "Text-only packets") }
            } else {
                guard try remote.sendDirect(.backward, generation: key),
                      sink.edits == [.text("中文🙂"), .key(13, true), .key(13, false), .key(8, true), .key(8, false)]
                else { throw Failure(detail: "Direct typing packets") }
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
                  remote.beginDirectTyping(generation: remote.inputGeneration)
            else { throw Failure(detail: "Keyboard did not release input") }
            let second = remote.inputGeneration
            remote.sceneActivity(false)
            remote.sceneActivity(true)
            guard !remote.typingDirectly, try !remote.sendDirect(.commit("late"), generation: second) else {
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
