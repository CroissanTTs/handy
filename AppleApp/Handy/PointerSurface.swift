import SwiftUI
import OfficeDisplayCore

extension PCScrollMode {
    static let preferenceKey = "handy.input.scrollMode"
}

#if os(iOS)
import CoreMotion

/// Tie sensing to a physical hold in this scene, even on a multi-window iPad.
struct MotionHold: UIViewRepresentable {
    let send: (PCInput) -> Void
    var compact = false
    var response = PCMotionPointer.Response.standard

    func makeUIView(context: Context) -> MotionButton {
        MotionButton(send: send, compact: compact, response: response)
    }
    func updateUIView(_ view: MotionButton, context: Context) { view.send = send }
    static func dismantleUIView(_ view: MotionButton, coordinator: ()) { view.stop() }
}

final class MotionButton: UIButton {
    private static let sensor = CMMotionManager()
    private static weak var owner: MotionButton?
    private var pointer: PCMotionPointer
    private let compact: Bool
    private var hold: UUID?
    var send: (PCInput) -> Void

    init(send: @escaping (PCInput) -> Void, compact: Bool = false,
         response: PCMotionPointer.Response = .standard) {
        self.send = send
        self.compact = compact
        pointer = PCMotionPointer(response: response)
        super.init(frame: .zero)
        configuration = compact ? .plain() : .tinted()
        configuration?.cornerStyle = .capsule
        configuration?.image = UIImage(systemName: "gyroscope")
        configuration?.imagePadding = 5
        configuration?.buttonSize = .small
        accessibilityIdentifier = "trackpad.motion"
        accessibilityHint = "按住并转动设备移动鼠标，松手即停"
        isEnabled = Self.sensor.isDeviceMotionAvailable
        if compact {
            configuration?.imagePlacement = .top
            configuration?.imagePadding = 2
            configuration?.contentInsets = .zero
            configuration?.titleTextAttributesTransformer = UIConfigurationTextAttributesTransformer { attributes in
                var result = attributes
                result.font = .systemFont(ofSize: 11, weight: .medium)
                return result
            }
        }
        accessibilityLabel = isEnabled ? "按住体感移动" : "体感不可用"
        configuration?.title = compact ? (isEnabled ? "体感" : "无体感") : accessibilityLabel
        addTarget(self, action: #selector(start), for: .touchDown)
        addTarget(self, action: #selector(stop), for: [.touchUpInside, .touchUpOutside, .touchCancel, .touchDragExit])
        NotificationCenter.default.addObserver(self, selector: #selector(deactivate(_:)),
                                               name: UIScene.willDeactivateNotification, object: nil)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    override func willMove(toWindow next: UIWindow?) {
        if next !== window { stop() }
        super.willMove(toWindow: next)
    }

    @objc private func deactivate(_ note: Notification) {
        if let scene = note.object as? UIScene, scene === window?.windowScene { stop() }
    }

    @objc private func start() {
        guard isEnabled, window?.windowScene?.activationState == .foregroundActive else { return }
        Self.owner?.stop()
        Self.owner = self
        let token = UUID()
        hold = token
        pointer.begin()
        configuration?.title = compact ? "松开停" : "松开停止"
        Self.sensor.deviceMotionUpdateInterval = 1.0 / 40.0
        Self.sensor.startDeviceMotionUpdates(to: .main) { [weak self] motion, error in
            guard let self, self.hold == token else { return }
            guard let motion, error == nil, let scene = self.window?.windowScene,
                  scene.activationState == .foregroundActive else {
                self.stop()
                self.configuration?.title = self.compact ? "不可用" : "体感不可用"
                return
            }
            let orientation: PCMotionPointer.Orientation
            switch scene.interfaceOrientation {
            case .portrait: orientation = .portrait
            case .portraitUpsideDown: orientation = .upsideDown
            case .landscapeLeft: orientation = .landscapeLeft
            case .landscapeRight: orientation = .landscapeRight
            default: return self.stop()
            }
            let rate = motion.rotationRate, gravity = motion.gravity
            if let move = self.pointer.sample(time: motion.timestamp, rate: (rate.x, rate.y, rate.z),
                                              gravity: (gravity.x, gravity.y, gravity.z), orientation: orientation) {
                self.send(move)
            }
        }
    }

    @objc func stop() {
        guard hold != nil else { return }
        hold = nil
        pointer.stop()
        configuration?.title = compact ? "体感" : "按住体感移动"
        if Self.owner === self {
            Self.sensor.stopDeviceMotionUpdates()
            Self.owner = nil
        }
    }
}

/// No remote event callback is attached to this surface. The regular desktop
/// canvas is removed before a user starts adjusting the local view.
struct LocalZoomSurface: UIViewRepresentable {
    let width, height: Int
    let stretch: Bool
    let zoom: DesktopZoom
    var reservedTouches: CGRect? = nil
    var signal: CGRect? = nil
    var disconnect: CGRect? = nil
    let change: (DesktopZoom) -> Void

    func makeUIView(context: Context) -> LocalZoomCanvas { LocalZoomCanvas(self) }
    func updateUIView(_ view: LocalZoomCanvas, context: Context) { view.configure(self) }
    static func dismantleUIView(_ view: LocalZoomCanvas, coordinator: ()) { view.cancel() }
}

final class LocalZoomCanvas: UIView {
    private var model: LocalZoomSurface
    private var contacts = Set<UITouch>()
    private var gesture: DesktopZoomGesture?
    private var initialBounds = CGRect.zero
    private var zoom: DesktopZoom

    init(_ model: LocalZoomSurface) {
        self.model = model
        zoom = model.zoom
        super.init(frame: .zero)
        isMultipleTouchEnabled = true
        isOpaque = false
        backgroundColor = .clear
        accessibilityIdentifier = "desktop.zoomCanvas"
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    override func point(inside point: CGPoint, with event: UIEvent?) -> Bool {
        model.reservedTouches?.contains(point) != true && model.signal?.contains(point) != true &&
            model.disconnect?.contains(point) != true &&
            super.point(inside: point, with: event)
    }

    func configure(_ next: LocalZoomSurface) {
        if model.width != next.width || model.height != next.height ||
            model.stretch != next.stretch || zoom != next.zoom || model.reservedTouches != next.reservedTouches {
            cancel()
            zoom = next.zoom
        }
        model = next
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        if initialBounds != bounds { cancel() }
    }

    func cancel() {
        gesture = nil
        contacts.removeAll()
    }

    private func anchor() {
        initialBounds = bounds
        guard let v = DesktopViewport(desktopWidth: model.width, desktopHeight: model.height,
                                      in: bounds, stretch: model.stretch, zoom: zoom) else { return cancel() }
        gesture = DesktopZoomGesture(viewport: v, points: contacts.map { $0.location(in: self) })
    }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        contacts.formUnion(touches)
        anchor()
    }

    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard initialBounds == bounds, !contacts.isDisjoint(with: touches) else { return }
        guard let gesture else { return anchor() }
        if let next = gesture.update(contacts.map({ $0.location(in: self) })), next != zoom {
            zoom = next
            model.change(next)
        }
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        contacts.subtract(touches)
        if contacts.isEmpty { cancel() } else { anchor() }
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) { cancel() }
}

/// Both the full desktop and the floating trackpad use the same contact sequence rules.
struct MobileTouchSurface: UIViewRepresentable {
    let surface: PCTouchGesture.Surface
    var macTarget: Bool?
    @AppStorage(PCScrollMode.preferenceKey) private var scrollMode = PCScrollMode.automatic
    var zoom = DesktopZoom()
    var relativeTouches = false
    var media: CGRect?
    var reservedTouches: CGRect? = nil
    var signal: CGRect? = nil
    var disconnect: CGRect? = nil
    var shortcutHandle: CGRect? = nil
    var inputGeneration: UUID?
    var zoomChanged: ((DesktopZoom) -> Void)?
    let send: (PCInput) -> Void

    func makeUIView(context: Context) -> TouchCanvas {
        let canvas = TouchCanvas(surface: surface, zoom: zoom, relativeTouches: relativeTouches, send: send)
        canvas.bindInput(inputGeneration)
        canvas.fineScrolling = scrollMode.usesFineDeltas(macOS: macTarget)
        canvas.media = media
        canvas.reservedTouches = reservedTouches
        canvas.signal = signal
        canvas.disconnect = disconnect
        canvas.shortcutHandle = shortcutHandle
        canvas.zoomChanged = zoomChanged
        return canvas
    }

    func updateUIView(_ view: TouchCanvas, context: Context) {
        view.bindInput(inputGeneration)
        view.fineScrolling = scrollMode.usesFineDeltas(macOS: macTarget)
        view.media = media
        view.reservedTouches = reservedTouches
        view.signal = signal
        view.disconnect = disconnect
        view.shortcutHandle = shortcutHandle
        view.zoomChanged = zoomChanged
        view.configure(surface, zoom: zoom, relativeTouches: relativeTouches, send: send)
    }

    static func dismantleUIView(_ view: TouchCanvas, coordinator: ()) { view.cancel() }
}

final class TouchCanvas: UIView {
    private var inputGeneration: UUID?
    private var surface: PCTouchGesture.Surface
    private(set) var zoom: DesktopZoom
    private var send: (PCInput) -> Void
    private var gesture: PCTouchGesture?
    private(set) var relativeTouches: Bool
    // A gesture retains the mode with which it began, even if another
    // window changes the local preference while it is in progress.
    var fineScrolling = false
    // Portrait has a separate gesture area below the image. Hardware mouse
    // coordinates and pinch anchors still use the image's actual rectangle.
    var media: CGRect? { didSet { if media != oldValue { resetMapping() } } }
    var reservedTouches: CGRect? { didSet { if reservedTouches != oldValue { cancel() } } }
    var signal: CGRect? { didSet { if signal != oldValue { cancel() } } }
    var disconnect: CGRect? { didSet { if disconnect != oldValue { cancel() } } }
    var shortcutHandle: CGRect? { didSet { if shortcutHandle != oldValue { cancel() } } }

    override func point(inside point: CGPoint, with event: UIEvent?) -> Bool {
        reservedTouches?.contains(point) != true && signal?.contains(point) != true &&
            disconnect?.contains(point) != true && shortcutHandle?.contains(point) != true &&
            super.point(inside: point, with: event)
    }

    var zoomChanged: ((DesktopZoom) -> Void)?
    private var pad: PCFullScreenPad?
    private var holdTimer: Task<Void, Never>?
    private var holdCue: CALayer?
    private var dragBadge: UILabel?

    /// Attach to this scene's window. The control surface may be only a
    /// small trackpad, but the feedback belongs above the full desktop.
    private func showDrag(_ dragging: Bool) {
        guard dragging else {
            guard let badge = dragBadge else { return }
            badge.removeFromSuperview()
            dragBadge = nil
            #if HANDY_ENTRY_CHECK
            NotificationCenter.default.post(name: Notification.Name("HandyTestDragEnd"), object: badge)
            #endif
            return
        }
        guard dragBadge == nil, let window else { return }
        let badge = UILabel()
        badge.text = "拖拽中"
        badge.accessibilityIdentifier = "desktop.dragging"
        badge.font = .systemFont(ofSize: 16, weight: .semibold)
        badge.textColor = .white
        badge.backgroundColor = UIColor(white: 0.08, alpha: 0.9)
        badge.textAlignment = .center
        badge.isUserInteractionEnabled = false
        badge.isAccessibilityElement = false
        badge.layer.cornerRadius = 21
        badge.layer.masksToBounds = true
        badge.layer.borderWidth = 1
        badge.layer.borderColor = UIColor.white.withAlphaComponent(0.25).cgColor
        let area = window.safeAreaLayoutGuide.layoutFrame
        // Fit the whole badge in the upper part of the safe desktop even
        // on a short landscape phone. The centre is the current drop target.
        let upperLimit = max(8, area.height * 0.4 - 44)
        var top = area.minY + min(max(62, area.height * 0.18), upperLimit)
        if let media {
            // On a portrait phone the desktop sits above a large touch pad.
            // Keep the centre of that smaller image free for the drop target.
            let picture = convert(media, to: window).intersection(area)
            if !picture.isNull, picture.height > 100, picture.height < area.height * 0.6 {
                let preferred = picture.minY + min(28, 0.1 * picture.height)
                // The image can begin just below a nonzero safe-area origin.
                // Leave the header clear, but never cover the drop target.
                let header = area.minY + min(52, upperLimit)
                top = min(picture.midY - 44, max(header, preferred))
            }
        }
        top = min(max(area.minY, top), max(area.minY, area.maxY - 44))
        badge.frame = CGRect(x: area.midX - 54, y: top, width: 108, height: 42).integral
        window.addSubview(badge)
        dragBadge = badge
        #if HANDY_ENTRY_CHECK
        NotificationCenter.default.post(name: Notification.Name("HandyTestDragImpact"), object: badge)
        #elseif !targetEnvironment(macCatalyst)
        UIImpactFeedbackGenerator(style: .medium).impactOccurred()
        #endif
    }

    #if HANDY_ENTRY_CHECK
    func testDragFeedback(_ dragging: Bool) { showDrag(dragging) }
    var testInputRoute: (PCInput) -> Void { send }
    #endif
    private var initialBounds = CGRect.zero
    private var contacts = Set<UITouch>()
    private var mouse: PCHardwarePointer?
    private weak var indirect: UITouch?
    private var pointerRecognizers: [UIGestureRecognizer] = []
    private weak var scrolling: UIPanGestureRecognizer?

    init(surface: PCTouchGesture.Surface, zoom: DesktopZoom, relativeTouches: Bool, send: @escaping (PCInput) -> Void) {
        self.relativeTouches = relativeTouches
        self.zoom = zoom
        self.surface = surface
        self.send = send
        super.init(frame: .zero)
        isMultipleTouchEnabled = true
        backgroundColor = .clear
        isOpaque = false
        configureRecognizers()
        NotificationCenter.default.addObserver(self, selector: #selector(deactivate(_:)),
                                               name: UIWindow.didResignKeyNotification, object: nil)
        NotificationCenter.default.addObserver(self, selector: #selector(deactivate(_:)),
                                               name: UIScene.willDeactivateNotification, object: nil)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    // End contacts against the old route before publishing the next callbacks.
    // Replacing the entire UIView here also tore down all pointer recognizers.
    fileprivate func bindInput(_ generation: UUID?) {
        guard inputGeneration != generation else { return }
        cancel()
        contacts.removeAll()
        for recognizer in pointerRecognizers where recognizer.state == .began || recognizer.state == .changed {
            recognizer.isEnabled = false
            recognizer.isEnabled = true
        }
        inputGeneration = generation
    }

    func configure(_ next: PCTouchGesture.Surface, zoom: DesktopZoom, relativeTouches: Bool,
                   send: @escaping (PCInput) -> Void) {
        if next != surface || zoom != self.zoom || relativeTouches != self.relativeTouches {
            let changedKind = (surface == .trackpad) != (next == .trackpad)
            self.relativeTouches = relativeTouches
            self.zoom = zoom
            surface = next
            resetMapping()
            if changedKind { configureRecognizers() }
        }
        self.send = send
    }

    private var pointerActive: Bool {
        window?.isKeyWindow == true && window?.windowScene?.activationState == .foregroundActive
    }

    private func configureRecognizers() {
        pointerRecognizers.forEach(removeGestureRecognizer)
        pointerRecognizers.removeAll()
        guard case .desktop = surface else { return }
        let hover = UIHoverGestureRecognizer(target: self, action: #selector(hover(_:)))
        hover.allowedTouchTypes = [NSNumber(value: UITouch.TouchType.indirectPointer.rawValue)]
        pointerRecognizers.append(hover)
        for kind in [UIScrollTypeMask.continuous, .discrete] {
            let wheel = UIPanGestureRecognizer(target: self, action: #selector(wheel(_:)))
            // Wheel events have no touches. Finger and mouse drags use touchesMoved.
            wheel.allowedTouchTypes = []
            wheel.allowedScrollTypesMask = kind
            pointerRecognizers.append(wheel)
        }
        for recognizer in pointerRecognizers {
            recognizer.cancelsTouchesInView = false
            recognizer.delaysTouchesEnded = false
            addGestureRecognizer(recognizer)
        }
    }

    @objc private func hover(_ recognizer: UIHoverGestureRecognizer) {
        guard contacts.isEmpty, pointerActive, initialBounds == bounds,
              recognizer.state == .began || recognizer.state == .changed else {
            mouse?.leave()
            return
        }
        let events = mouse?.hover(at: recognizer.location(in: self)) ?? []
        events.forEach(send)
    }

    @objc private func wheel(_ recognizer: UIPanGestureRecognizer) {
        guard contacts.isEmpty, pointerActive, initialBounds == bounds else {
            scrolling = nil
            mouse?.endScroll()
            return
        }
        if recognizer.state == .began {
            scrolling = recognizer
            mouse?.beginScroll(at: recognizer.location(in: self),
                               continuous: recognizer.allowedScrollTypesMask == .continuous,
                               fineScrolling: fineScrolling)
        }
        guard scrolling === recognizer else { return }
        if [.began, .changed, .ended].contains(recognizer.state) {
            let delta = recognizer.translation(in: self)
            recognizer.setTranslation(.zero, in: self)
            let events = mouse?.scroll(dx: delta.x, dy: delta.y, at: ProcessInfo.processInfo.systemUptime,
                                       ending: recognizer.state == .ended) ?? []
            events.forEach(send)
        }
        if [.ended, .cancelled, .failed].contains(recognizer.state) {
            scrolling = nil
            mouse?.endScroll()
        }
    }

    @objc private func deactivate(_ note: Notification) {
        let lost = note.object as? UIWindow
        let scene = note.object as? UIScene
        if (lost != nil && lost === window) || (scene != nil && scene === window?.windowScene) {
            cancel()
            contacts.removeAll()
        }
    }

    override func willMove(toWindow newWindow: UIWindow?) {
        if newWindow !== window {
            cancel()
            contacts.removeAll()
        }
        super.willMove(toWindow: newWindow)
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        if initialBounds != bounds { resetMapping() }
    }

    private func resetMapping() {
        cancel()
        initialBounds = bounds
        mouse = PCHardwarePointer(surface: surface, bounds: media ?? bounds, zoom: zoom)
    }

    private func clearHold() {
        holdTimer?.cancel()
        holdTimer = nil
        holdCue?.removeFromSuperlayer()
        holdCue = nil
    }

    /// UITouch timestamps share the system uptime clock. Schedule one callback
    /// for a stationary finger and also check on movement if UIKit wakes first.
    private func updateHold(at time: TimeInterval) {
        guard pointerActive, initialBounds == bounds, contacts.count == 1,
              let finger = contacts.first, finger.type == .direct else { return clearHold() }
        let trigger = pad?.takeHoldFeedback(at: time) == true
        if let deadline = pad?.feedbackDeadline {
            guard holdTimer == nil else { return }
            let delay = max(0, min(0.5, deadline - ProcessInfo.processInfo.systemUptime))
            holdTimer = Task { @MainActor [weak self] in
                try? await Task.sleep(nanoseconds: UInt64(delay * 1_000_000_000))
                guard !Task.isCancelled, let self else { return }
                self.holdTimer = nil
                self.updateHold(at: ProcessInfo.processInfo.systemUptime)
            }
            return
        }
        guard pad?.showingHold == true else { return clearHold() }
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        if trigger {
            holdTimer?.cancel()
            holdTimer = nil
            let cue = CALayer()
            cue.name = "holdFeedback"
            let radius: CGFloat = surface == .trackpad ? 24 : 15
            cue.bounds = CGRect(x: 0, y: 0, width: radius * 2, height: radius * 2)
            let accent = UIColor(red: 99 / 255, green: 223 / 255, blue: 193 / 255, alpha: 1)
            for inset: CGFloat in [0, 4] {
                let ring = CAShapeLayer()
                ring.path = UIBezierPath(ovalIn: cue.bounds.insetBy(dx: inset, dy: inset)).cgPath
                ring.lineWidth = inset == 0 ? 2 : 1.5
                ring.strokeColor = (inset == 0 ? accent : .white).cgColor
                ring.fillColor = (inset == 0 ? accent.withAlphaComponent(0.12) : .clear).cgColor
                cue.addSublayer(ring)
            }
            layer.addSublayer(cue)
            holdCue = cue
        }
        holdCue?.position = finger.location(in: self)
        CATransaction.commit()
        if trigger {
            #if HANDY_ENTRY_CHECK
            NotificationCenter.default.post(name: Notification.Name("HandyTestHold"), object: self)
            #endif
        }
    }

    func cancel() {
        showDrag(false)
        clearHold()
        let events = (gesture?.cancel() ?? []) + (mouse?.cancel() ?? []) + (pad?.cancel() ?? [])
        pad = nil
        gesture = nil
        indirect = nil
        scrolling = nil
        events.forEach(send)
    }

    private func sample(ending: Bool = false) {
        guard gesture != nil || pad != nil else { return }
        guard initialBounds == bounds, let time = contacts.map(\.timestamp).max() else { return cancel() }
        let points = contacts.map { $0.location(in: self) }
        let events: [PCInput]
        if relativeTouches {
            guard pointerActive else { return cancel() }
            events = pad?.sample(points, at: time, ending: ending) ?? []
            if ending { clearHold() } else { updateHold(at: time) }
        } else {
            events = gesture?.sample(points, at: time, ending: ending) ?? []
        }
        if let change = zoomChanged, let updated = pad?.pinchZoom ?? gesture?.pinchZoom, updated != zoom {
            // Keep these contacts on the same local pinch across SwiftUI updates.
            zoom = updated
            mouse = PCHardwarePointer(surface: surface, bounds: media ?? bounds, zoom: zoom)
            change(updated)
        }
        if ending { gesture = nil; pad = nil }
        showDrag(pad?.isDragging == true || gesture?.isDragging == true)
        events.forEach(send)
    }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        if initialBounds != bounds { resetMapping() }
        let first = contacts.isEmpty
        contacts.formUnion(touches)
        if case .desktop = surface, let touch = contacts.first(where: { $0.type == .indirectPointer }) {
            // Never reinterpret a rejected pointer press or mixed contacts as a finger tap.
            guard first, contacts.count == 1, let event, pointerActive else { return cancel() }
            indirect = touch
            scrolling = nil
            let events = mouse?.press(mask: event.buttonMask.rawValue, at: touch.location(in: self)) ?? []
            events.forEach(send)
            return
        }
        if relativeTouches && contacts.contains(where: { $0.type == .indirectPointer }) { return cancel() }
        if first {
            cancel()
            if relativeTouches {
                var viewport: DesktopViewport?
                if zoomChanged != nil, case .desktop(let width, let height, let stretch) = surface {
                    viewport = DesktopViewport(desktopWidth: width, desktopHeight: height, in: media ?? bounds,
                                               stretch: stretch, zoom: zoom)
                }
                pad = PCFullScreenPad(bounds: bounds, role: surface == .trackpad ? .control : .desktop,
                                      viewport: viewport, media: media, fineScrolling: fineScrolling)
            } else {
                gesture = PCTouchGesture(surface: surface, bounds: bounds, zoom: zoom,
                                         allowsPinch: zoomChanged != nil, fineScrolling: fineScrolling)
            }
        }
        sample()
    }

    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard !contacts.isDisjoint(with: touches) else { return }
        if let indirect {
            guard pointerActive, initialBounds == bounds else { return cancel() }
            let events = mouse?.drag(to: indirect.location(in: self)) ?? []
            showDrag(mouse?.isDragging == true)
            events.forEach(send)
        } else { sample() }
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard !contacts.isDisjoint(with: touches) else { return }
        defer { contacts.subtract(touches) }
        if let indirect {
            guard pointerActive, initialBounds == bounds else { return cancel() }
            self.indirect = nil
            showDrag(false)
            let events = mouse?.release(at: indirect.location(in: self)) ?? []
            events.forEach(send)
            return
        }
        // Keep the ending positions for this sample. Remaining fingers cannot begin a new drag.
        sample(ending: true)
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard !contacts.isDisjoint(with: touches) else { return }
        cancel()
        contacts.subtract(touches)
    }
}
#else
struct PointerSurface: NSViewRepresentable {
    let width, height: Int
    let macTarget: Bool?
    @AppStorage(PCScrollMode.preferenceKey) private var scrollMode = PCScrollMode.automatic
    let command: PCKeyboard.Command
    let layout: PCKeyLayout
    let keyboardRequest: UInt
    let canFocus: () -> Bool
    let physical, keyboardEnabled, quickRight: Bool
    let oneKeyRequest: UInt
    let inputHint, rightTiming: (String) -> Void
    let focus: (Bool) -> Void
    let desktopPaste: (@escaping (Bool) -> Void) -> Bool
    let send: (PCInput) -> Void

    func makeNSView(context: Context) -> MacPointerCanvas {
        let view = MacPointerCanvas(width: width, height: height, send: send)
        updateNSView(view, context: context)
        return view
    }

    func updateNSView(_ view: MacPointerCanvas, context: Context) {
        view.configure(width: width, height: height, send: send)
        view.inputHint = inputHint
        view.desktopPaste = desktopPaste
        view.desktopIsMac = macTarget
        view.quickRight = quickRight
        view.fineScrolling = scrollMode.usesFineDeltas(macOS: macTarget)
        view.rightTiming = rightTiming
        view.configureKeyboard(command: command, layout: layout, physical: physical, enabled: keyboardEnabled, focus: focus)
        view.requestKeyboardFocus(keyboardRequest, eligible: canFocus)
        view.configureOneKey(oneKeyRequest)
    }

    static func dismantleNSView(_ view: MacPointerCanvas, coordinator: ()) {
        view.desktopPaste = nil
        view.cancel()
        view.configureKeyboard(command: .control, physical: false, enabled: false, focus: { _ in })
    }
}

/// Receive events only inside the remote canvas. No global monitors or system permissions.
final class MacPointerCanvas: MacCanvasInput {
    private var width, height: Int
    private var buttons = PCCanvasButtons()
    private var rightStart: (Int, TimeInterval, TimeInterval, Bool)?
    var rightTiming: (String) -> Void = { _ in }
    var quickRight = false
    var fineScrolling = false
    private var motion = PCScrollMotion()
    private var lastWheel: TimeInterval?
    override var isFlipped: Bool { true }

    init(width: Int, height: Int, send: @escaping (PCInput) -> Void) {
        self.width = width
        self.height = height
        super.init(frame: .zero)
        self.send = send
        setAccessibilityIdentifier("desktop.canvas")
        addTrackingArea(NSTrackingArea(rect: .zero, options: [.mouseMoved, .activeInKeyWindow, .inVisibleRect],
                                       owner: self, userInfo: nil))
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    func configure(width: Int, height: Int, send: @escaping (PCInput) -> Void) {
        if self.width != width || self.height != height { cancelPointer(); releaseTyping() }
        self.width = width
        self.height = height
        self.send = send
    }

    override func viewWillMove(toWindow next: NSWindow?) {
        cancel()
        let name = NSWindow.didResignKeyNotification
        let becameKey = NSWindow.didBecomeKeyNotification
        NotificationCenter.default.removeObserver(self, name: name, object: window)
        NotificationCenter.default.removeObserver(self, name: becameKey, object: window)
        if let next {
            NotificationCenter.default.addObserver(self, selector: #selector(cancel), name: name, object: next)
            NotificationCenter.default.addObserver(self, selector: #selector(scheduleKeyboardFocus), name: becameKey, object: next)
        }
        super.viewWillMove(toWindow: next)
    }

    override func setFrameSize(_ newSize: NSSize) {
        if newSize != frame.size {
            cancelPointer()
            releaseTyping()
        }
        super.setFrameSize(newSize)
        scheduleKeyboardFocus()
    }

    private func cancelPointer() {
        rightStart = nil
        lastWheel = nil
        buttons.cancel().forEach(send)
    }

    @objc func cancel() {
        cancelPointer()
        endTyping()
    }

    private func pixel(_ event: NSEvent) -> (x: Int, y: Int)? {
        let local = convert(event.locationInWindow, from: nil)
        return DesktopViewport(desktopWidth: width, desktopHeight: height, in: bounds)?.pixel(at: local)
    }

    private func down(_ event: NSEvent, _ button: Int) {
        guard belongsHere(event), let p = pixel(event) else { return }
        let controlClick = quickRight && usesLocalText && (button == 1 || button == 3)
            && event.modifierFlags.intersection([.command, .control, .option, .shift]) == .control
        let actions = buttons.begin(button, x: p.x, y: p.y, quickRight: quickRight, controlClick: controlClick)
        guard !actions.isEmpty else { return }
        if button == 3 || controlClick {
            rightStart = (button, event.timestamp, max(0, ProcessInfo.processInfo.systemUptime - event.timestamp), quickRight)
        }
        beginTyping(at: convert(event.locationInWindow, from: nil), flags: controlClick ? [] : event.modifierFlags)
        actions.forEach(send)
    }

    private func up(_ event: NSEvent, _ button: Int) {
        guard belongsHere(event) else { return }
        buttons.end(button, at: pixel(event)).forEach(send)
        if let (contact, stamp, dispatch, quick) = rightStart, button == contact {
            rightStart = nil
            func ms(_ value: Double) -> Int { Int((min(3600, max(0, value)) * 1000).rounded()) }
            let hold = ms(event.timestamp - stamp)
            let label = quick ? "快速右键" : "右键"
            rightTiming("\(label) · Mac 分发 \(ms(dispatch)) ms · 按住 \(hold) ms")
        }
    }

    private func move(_ event: NSEvent, dragging button: Int? = nil) {
        guard belongsHere(event), button.map(buttons.drags) ?? buttons.isEmpty,
              let p = pixel(event) else { return }
        send(.move(p.x, p.y))
    }

    override func mouseMoved(with event: NSEvent) { move(event) }
    override func mouseDown(with event: NSEvent) { down(event, 1) }
    override func mouseDragged(with event: NSEvent) { move(event, dragging: 1) }
    override func mouseUp(with event: NSEvent) { up(event, 1) }
    override func rightMouseDown(with event: NSEvent) { down(event, 3) }
    override func rightMouseDragged(with event: NSEvent) { move(event, dragging: 3) }
    override func rightMouseUp(with event: NSEvent) { up(event, 3) }
    override func otherMouseDown(with event: NSEvent) { if event.buttonNumber == 2 { down(event, 2) } }
    override func otherMouseDragged(with event: NSEvent) { if event.buttonNumber == 2 { move(event, dragging: 2) } }
    override func otherMouseUp(with event: NSEvent) { if event.buttonNumber == 2 { up(event, 2) } }

    override func scrollWheel(with event: NSEvent) {
        guard belongsHere(event), let p = pixel(event), event.momentumPhase.isEmpty,
              !event.phase.contains(.cancelled) else { lastWheel = nil; return }
        let continuing = lastWheel.map { (0...0.25).contains(event.timestamp - $0) } ?? false
        if !event.hasPreciseScrollingDeltas || event.phase.contains(.began) || !continuing {
            motion = PCScrollMotion(fine: fineScrolling && event.hasPreciseScrollingDeltas)
        }
        lastWheel = event.phase.contains(.ended) || !event.hasPreciseScrollingDeltas ? nil : event.timestamp
        if let (v, h) = motion.advance(dx: event.scrollingDeltaX, dy: event.scrollingDeltaY,
                                       precise: event.hasPreciseScrollingDeltas, at: event.timestamp,
                                       ending: event.phase.contains(.ended)) {
            send(.scrollAt(x: p.x, y: p.y, vertical: v, horizontal: h))
        }
    }
}
#endif
