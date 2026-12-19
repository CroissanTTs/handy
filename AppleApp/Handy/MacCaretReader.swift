#if os(macOS)
import AppKit
import ApplicationServices
import Carbon.HIToolbox
import OfficeDisplayCore

/// Optional geometry for the controlling PC's own IME. No AX prompts, value,
/// title, selected string, marked text, window enumeration or clipboard reads.
enum MacCaretReader {
    static func allows(role: String?, subrole: String?, secure: Bool) -> Bool {
        guard !secure, role == kAXTextFieldRole || role == kAXTextAreaRole else { return false }
        // Includes neither secure fields nor unfamiliar custom subroles.
        return subrole == nil || subrole == kAXSearchFieldSubrole
    }

    static func visible(_ rect: CGRect, in field: CGRect, selection: CFRange) -> Bool {
        selection.location >= 0 && selection.length == 0 &&
            !field.isInfinite && !field.isNull && field.width > 0 && field.height > 0 &&
            !rect.isNull && !rect.isInfinite && (0...4).contains(rect.size.width) && rect.size.height > 0 &&
            rect.minX >= field.minX && rect.maxX <= field.maxX && rect.minY >= field.minY && rect.maxY <= field.maxY
    }

    @MainActor
    static func source(permitted: @escaping @MainActor (MacCaptureGeometry) -> Bool) -> MacCaretSource? {
        #if HANDY_ENTRY_CHECK
        return nil
        #else
        return MacCaretSource(available: { geometry in
            permitted(geometry) && AXIsProcessTrusted() && !IsSecureEventInputEnabled()
        }, read: { _ in
            guard let app = NSWorkspace.shared.frontmostApplication, app.isActive, !app.isTerminated,
                  app.activationPolicy == .regular, app.processIdentifier > 0, app.processIdentifier != getpid(),
                  let identifier = app.bundleIdentifier, identifier != Bundle.main.bundleIdentifier,
                  identifier != "com.apple.loginwindow" else { return nil }
            let result = await worker.read(app.processIdentifier)
            guard !Task.isCancelled, app.isActive, !app.isTerminated,
                  NSWorkspace.shared.frontmostApplication?.isEqual(app) == true else { return nil }
            return result
        })
        #endif
    }

    private static let worker = Reader()

    /// AX calls are synchronous. Serialize them away from AppKit, capture and
    /// the socket queues. Each object has a short, local messaging timeout.
    private actor Reader {
        func read(_ pid: pid_t) -> CGRect? {
            let deadline = ContinuousClock.now + .milliseconds(85)
            func valid() -> Bool { !Task.isCancelled && ContinuousClock.now < deadline && !IsSecureEventInputEnabled() }
            guard valid(), AXIsProcessTrusted() else { return nil }
            let app = AXUIElementCreateApplication(pid)
            guard AXUIElementSetMessagingTimeout(app, 0.025) == .success else { return nil }
            func attribute(_ element: AXUIElement, _ key: String) -> CFTypeRef? {
                guard valid() else { return nil }
                var value: CFTypeRef?
                guard AXUIElementCopyAttributeValue(element, key as CFString, &value) == .success else { return nil }
                return value
            }
            func extract<T>(_ object: CFTypeRef?, _ type: AXValueType, _ initial: T) -> T? {
                guard let object, CFGetTypeID(object) == AXValueGetTypeID() else { return nil }
                let ax = object as! AXValue
                var result = initial
                guard AXValueGetType(ax) == type,
                      withUnsafeMutablePointer(to: &result, { AXValueGetValue(ax, type, $0) }) else { return nil }
                return result
            }
            guard let focus = attribute(app, kAXFocusedUIElementAttribute),
                  CFGetTypeID(focus) == AXUIElementGetTypeID() else { return nil }
            let field = focus as! AXUIElement
            var owner: pid_t = 0
            guard AXUIElementGetPid(field, &owner) == .success, owner == pid,
                  AXUIElementSetMessagingTimeout(field, 0.025) == .success, valid() else { return nil }
            var subrole: CFTypeRef?
            let status = AXUIElementCopyAttributeValue(field, kAXSubroleAttribute as CFString, &subrole)
            guard status == .attributeUnsupported || status == .noValue || (status == .success && subrole is String),
                  allows(role: attribute(field, kAXRoleAttribute) as? String,
                         subrole: subrole as? String, secure: !valid()),
                  attribute(field, kAXFocusedAttribute) as? Bool == true,
                  attribute(field, kAXEnabledAttribute) as? Bool == true,
                  let raw = attribute(field, kAXSelectedTextRangeAttribute),
                  let range = extract(raw, .cfRange, CFRange()), range.location >= 0, range.length == 0,
                  let point = extract(attribute(field, kAXPositionAttribute), .cgPoint, CGPoint.zero),
                  let size = extract(attribute(field, kAXSizeAttribute), .cgSize, CGSize.zero), valid() else { return nil }
            var answer: CFTypeRef?
            guard AXUIElementCopyParameterizedAttributeValue(field, kAXBoundsForRangeParameterizedAttribute as CFString,
                                                            raw, &answer) == .success,
                  let rect = extract(answer, .cgRect, CGRect.zero),
                  visible(rect, in: CGRect(origin: point, size: size), selection: range),
                  let current = attribute(app, kAXFocusedUIElementAttribute), CFEqual(focus, current),
                  let final = extract(attribute(field, kAXSelectedTextRangeAttribute), .cfRange, CFRange()),
                  final.location == range.location, final.length == 0,
                  valid() else { return nil }
            return rect
        }
    }
}
#endif
