import Foundation

/// Locations are fractions of the available travel, independent of orientation.
/// The right lane stays clear so expanding the rail cannot cover the tools.
public struct PCFloatingPlacement: Equatable {
    public private(set) var group: CGPoint = .zero
    /// Dragging moves only the collapsed handle. Its saved height survives expansion.
    public private(set) var railY: CGFloat = 0.5

    public init() {}

    private func fraction(_ value: CGFloat, fallback: CGFloat) -> CGFloat {
        value.isFinite ? min(1, max(0, value)) : fallback
    }

    public func groupRect(in size: CGSize, shortcutCollapsed: Bool = false) -> CGRect {
        let width = PCMobileStage.signal.width + PCMobileStage.sessions.width
        let height = PCMobileStage.signal.height
        var x = 12 + group.x * max(0, size.width - 12 - 94 - width)
        var y = 10 + group.y * max(0, size.height - 20 - height)
        // The bottom-left shortcut handle stays usable without changing the saved edge.
        if shortcutCollapsed && x < 58 && y + height > size.height - 58 {
            if group.x == 0 { y = size.height - 58 - height }
            else { x = 58 }
        }
        return CGRect(x: x.rounded(), y: y.rounded(), width: width, height: height)
    }

    public func movingGroup(by delta: CGSize, in size: CGSize) -> Self {
        var next = self
        let rect = groupRect(in: size)
        next.group.x = fraction(group.x + delta.width / max(1, size.width - 12 - 94 - rect.width), fallback: group.x)
        next.group.y = fraction(group.y + delta.height / max(1, size.height - 20 - rect.height), fallback: group.y)
        return next
    }

    /// While dragged the group follows the finger. At rest only the top,
    /// left and bottom are valid. Compare distances in points, not fractions.
    public func snapped(in size: CGSize) -> Self {
        let rect = groupRect(in: size)
        let left = rect.minX - 12
        let top = rect.minY - 10
        let bottom = size.height - 10 - rect.maxY
        var next = self
        if left <= min(top, bottom) { next.group.x = 0 }
        else { next.group.y = top < bottom ? 0 : 1 }
        return next
    }

    public func movingHandle(by delta: CGSize, in size: CGSize) -> Self {
        var next = self
        next.railY = fraction(railY + delta.height / max(1, size.height - 80), fallback: railY)
        return next
    }

    /// Keep the panel beside the centered tools and clear of the signal group.
    /// Content scrolls internally on shorter screens.
    public func flyout(in size: CGSize, rail: CGRect, height: CGFloat) -> CGRect {
        let width = min(316, max(0, rail.minX - 20))
        let x = rail.minX - 8 - width
        let group = groupRect(in: size)
        let nearPanel = group.maxX + 8 > x
        let top = nearPanel && group.midY < size.height / 2 ? group.maxY + 8 : 12
        let bottom = nearPanel && group.midY >= size.height / 2 ? group.minY - 8 : size.height - 12
        let h = min(max(0, height), max(0, bottom - top))
        let y = min(bottom - h, max(top, rail.midY - h / 2))
        return CGRect(x: x, y: y, width: width, height: h)
    }

    public func itemHeight(in size: CGSize, interactive: Bool, physical: Bool = false) -> CGFloat {
        let count = interactive ? (physical ? 5 : 4) : 2
        let usable = size.height - PCMobileStage.disconnect(in: size).maxY - 16 - 10 - 27
        return min(56, max(44, floor(usable / CGFloat(count))))
    }

    public func rail(in size: CGSize, expanded: Bool, interactive: Bool, physical: Bool = false) -> CGRect {
        // The separate upper-right Disconnect target is visible only when expanded.
        let count = interactive ? (physical ? 5 : 4) : 2
        let minimumTop = PCMobileStage.disconnect(in: size).maxY + 16
        let item = itemHeight(in: size, interactive: interactive, physical: physical)
        let h: CGFloat = expanded ? min(CGFloat(count) * item + 27, size.height - minimumTop - 10) : 60
        let centre = expanded ? size.height / 2 : 40 + railY * max(0, size.height - 80)
        let top = expanded ? minimumTop : 10
        let y = min(size.height - h - 10, max(top, centre - h / 2))
        return CGRect(x: size.width - (expanded ? 82 : 44), y: y,
                      width: expanded ? 70 : 44, height: h)
    }
}

/// Video, touch mapping and the synthetic probe share one safe-area rectangle.
/// On a tablet the expanded header gets its own band. Collapsing it gives
/// those pixels back to the desktop without changing the host resolution.
public struct PCMobileStage: Equatable {
    public static let headerHeight: CGFloat = 48
    public let tablet: Bool
    public let floating: Bool
    private let floatingRail: CGRect?
    public let floatingGroup: CGRect?
    public let floatingDisconnect: CGRect?
    public let media: CGRect
    public let portrait: PCMobilePortrait?

    /// The UIKit touch surface starts below the tablet header. Other input
    /// regions use these local coordinates, including hardware pointer events.
    public var touchTop: CGFloat { tablet ? media.minY : 0 }
    public var touchMedia: CGRect? { portrait?.media.offsetBy(dx: 0, dy: -touchTop) }
    public var reservedTouches: CGRect? {
        if let floatingRail { return floatingRail }
        guard tablet else { return nil }
        if touchTop == 0 { return Self.handle(in: media.size) }
        guard let deck = portrait else { return nil }
        return CGRect(x: 0, y: deck.details.minY - touchTop, width: media.width,
                      height: deck.details.height + (deck.pad.height >= 184 ? 54 : 0))
    }

    public static func handle(in size: CGSize) -> CGRect {
        CGRect(x: size.width - 44, y: (size.height - 60) / 2, width: 44, height: 60)
    }

    public static func disconnect(in size: CGSize) -> CGRect {
        CGRect(x: size.width - 64, y: 10, width: 52, height: 48)
    }

    public static let signal = CGRect(x: 12, y: 10, width: 48, height: 48)
    public static let sessions = CGRect(x: signal.maxX, y: signal.minY, width: 56, height: signal.height)

    /// Compact phones and tablet split windows use the same in-session
    /// controls. Keep the non-floating fallback for tiny transient viewports.
    public static func supportsFloating(_ size: CGSize) -> Bool {
        size.width.isFinite && size.height.isFinite && size.width >= 280 && size.height >= 220
    }

    public static func isTablet(_ size: CGSize) -> Bool { size.width >= 736 && size.height >= 520 }

    public static func rail(in size: CGSize, expanded: Bool, interactive: Bool = true) -> CGRect {
        PCFloatingPlacement().rail(in: size, expanded: expanded, interactive: interactive)
    }

    public init(size: CGSize, width: Int, height: Int, expanded: Bool = true, allowPortrait: Bool = true,
                floating: Bool = false, interactive: Bool = true,
                placement: PCFloatingPlacement = PCFloatingPlacement(), physical: Bool = false,
                shortcutCollapsed: Bool = false) {
        tablet = Self.isTablet(size)
        self.floating = Self.supportsFloating(size) && floating
        floatingRail = self.floating ? placement.rail(in: size, expanded: expanded, interactive: interactive,
                                                        physical: physical) : nil
        floatingGroup = self.floating ? placement.groupRect(in: size, shortcutCollapsed: shortcutCollapsed) : nil
        floatingDisconnect = self.floating && expanded ? Self.disconnect(in: size) : nil
        let top: CGFloat = expanded && tablet && !self.floating ? Self.headerHeight : 0
        portrait = expanded && !self.floating && allowPortrait ?
            PCMobilePortrait(size: size, width: width, height: height, tablet: tablet) : nil
        media = portrait?.media ?? CGRect(x: 0, y: top, width: size.width, height: size.height - top)
    }
}

/// Android RC 2 portrait layout in safe-area points. Only the spare space
/// below the width-fitted desktop is available for shortcuts and gestures.
public struct PCMobilePortrait: Equatable {
    public let media, details, pad, keys, dock: CGRect
    public let rows: Int

    public init?(size: CGSize, width: Int, height: Int) {
        self.init(size: size, width: width, height: height, tablet: false)
    }

    fileprivate init?(size: CGSize, width: Int, height: Int, tablet: Bool) {
        let top: CGFloat = tablet ? PCMobileStage.headerHeight : 64
        let meter: CGFloat = tablet ? 42 : 44, footer: CGFloat = tablet ? 60 : 70
        guard size.width.isFinite, size.height.isFinite, size.width >= 280,
              size.width < size.height - top, (1...4096).contains(width), (1...4096).contains(height)
        else { return nil }
        let h = ceil(size.width * CGFloat(height) / CGFloat(width))
        let available = size.height - top - h - meter - footer
        guard available >= 58 + 84 else { return nil }
        rows = available >= 130 + 118 ? 2 : 1
        let strip: CGFloat = rows == 1 ? 58 : tablet ? min(208, max(130, available - 226)) : 130
        func band(_ y: CGFloat, _ length: CGFloat) -> CGRect {
            CGRect(x: 0, y: y, width: size.width, height: length)
        }
        media = band(top, h)
        details = band(media.maxY, meter)
        pad = band(details.maxY, available - strip)
        keys = band(pad.maxY, strip)
        dock = band(keys.maxY, footer)
    }
}

/// One row of complete controls above the live desktop. Move low-priority
/// actions into More as whole items, leaving the first desktop target clear.
public struct PCMobileToolbar {
    public let bar, keyboard: CGRect
    public let status: PCMobileLayout.Status
    public let icons, hasShortcuts, hasPicture, hasClipboard: Bool
    public let width, mouseWidth, shortcutWidth, clipboardWidth: CGFloat

    public init?(size: CGSize, desktop: CGRect?, clipboard: Bool) {
        guard size.height >= 116, size.width >= 264 else { return nil }
        var left = CGFloat(8)
        if let desktop, desktop.minY < 56 {
            left = max(left, desktop.minX + 48)
        }
        let available = floor(size.width - 8 - left)
        // Back, mouse, More, statistics and full screen are always present.
        let fixed: CGFloat = 3 * 44 + 64
        guard available >= fixed + 44 else { return nil }
        var extra = available - fixed
        hasShortcuts = extra >= 56 + 44
        if hasShortcuts { extra -= 56 }
        hasPicture = extra >= 44 + 76
        if hasPicture { extra -= 44 }
        hasClipboard = clipboard && hasPicture && extra >= 56 + 76
        if hasClipboard { extra -= 56 }
        status = extra >= 164 ? .summary : (extra >= 76 ? .traffic : .icon)
        let plain = available - extra + status.rawValue
        // The mouse label grows by one icon too.
        let count = CGFloat(4 + (hasPicture ? 1 : 0) + (hasShortcuts ? 1 : 0) + (hasClipboard ? 1 : 0))
        icons = available >= plain + count * 26
        let allowance: CGFloat = icons ? 26 : 0
        width = 44 + allowance
        mouseWidth = 64 + allowance
        shortcutWidth = 56 + allowance
        clipboardWidth = 56 + allowance
        let total = plain + count * allowance
        bar = CGRect(x: size.width - 8 - total, y: 8, width: total, height: 48)
        keyboard = CGRect(x: size.width - 56, y: size.height - 56, width: 48, height: 48)
    }
}

/// Occupied areas in SwiftUI's safe area (including any software keyboard).
/// A nil launcher in an expanded, short window allows an inline keyboard button.
public struct PCMobileLayout {
    public let panel: CGRect
    public let pad: CGRect?
    public let inputButton: CGRect?
    /// Replaces the same statistics button. The right edge and button height
    /// stay fixed so the disconnect and collapse targets do not move.
    public enum Status: CGFloat {
        case icon = 44, traffic = 76, summary = 164
    }
    public let status: Status
    public var statusWidth: CGFloat { status.rawValue }
    public let foldDraft: Bool
    public let singleRow: Bool

    public init(size: CGSize, expanded: Bool, pad requested: Bool,
                reserveExpandedInput: Bool = false, compactDesktop: Bool = false,
                showRates: Bool = false, visibleDesktop: CGRect? = nil) {
        let margin: CGFloat = 8
        let gap: CGFloat = 8
        let w = max(0, size.width - 2 * margin)
        let h = max(0, size.height - 2 * margin)
        let shortLandscape = size.width > size.height && size.height <= 440
        // Nine 44 pt controls, a 56 pt hardware key, a 64 pt shortcut and
        // a 64 pt mode label. Never fold away the only input route.
        let compact = compactDesktop && expanded && reserveExpandedInput && !requested &&
            shortLandscape && w >= 496 && h >= 164
        // Letterboxing can move the first usable desktop point well inside
        // the window. Leave a touch target there when choosing wider rows.
        let corner = visibleDesktop.map {
            CGRect(origin: $0.origin, size: CGSize(width: 44, height: 44)).intersection($0)
        } ?? .null
        func coversCorner(width: CGFloat, height: CGFloat) -> Bool {
            CGRect(x: margin + w - width, y: margin, width: width, height: height).intersects(corner)
        }
        let strip = compact && w >= 580 && !coversCorner(width: 580, height: 48)
        foldDraft = compact
        singleRow = strip
        let minPanelWidth: CGFloat = expanded ? 270 : 48
        let minPanelHeight: CGFloat = !expanded || strip ? 48 : (compact ? 108 : 164)
        var panelWidth = min(w, strip ? 580 : (expanded ? 340 : 48))
        var panelHeight = min(h, expanded ? h : 48)
        var pad: CGRect?
        if requested, w >= 248, h >= 170 {
            let sideBySide = w >= minPanelWidth + 248 + gap && h < 510
            if sideBySide {
                panelWidth = min(panelWidth, w - 248 - gap)
                let width = min(320, w - panelWidth - gap)
                let height = min(210, h)
                pad = CGRect(x: margin, y: margin + h - height, width: width, height: height)
            } else if h >= minPanelHeight + 170 + gap {
                let height = min(210, h - minPanelHeight - gap)
                let width = min(320, w)
                panelHeight = min(panelHeight, h - height - gap)
                pad = CGRect(x: margin + w - width, y: margin + h - height, width: width, height: height)
            }
        }
        self.pad = pad
        // Use a compact icon when only a narrow strip beside the pad is free.
        // A portrait pad across the bottom moves the shortcut just above it.
        let buttonWidth = min(shortLandscape ? 48 : 92, w)
        var button = CGRect(x: margin + w - buttonWidth, y: margin + h - 48, width: buttonWidth, height: 48)
        if let pad, button.minX < pad.maxX + gap {
            if pad.maxX + gap + 48 <= margin + w {
                button.origin.x = margin + w - 48
                button.size.width = 48
            } else {
                button.origin.y = pad.minY - gap - 48
            }
        }
        let available = button.minY - gap - margin
        let reserve = w >= 48 && (!expanded || reserveExpandedInput) && available >= minPanelHeight
        if reserve { panelHeight = min(panelHeight, available) }
        // Choose the input button and trackpad before offering spare horizontal
        // space to the meter. Toggling rates must not rearrange the rows.
        let normal = CGRect(x: margin + w - panelWidth, y: margin, width: panelWidth, height: panelHeight)
        let extra = Status.summary.rawValue - Status.icon.rawValue
        let wide = CGRect(x: normal.minX - extra, y: margin, width: panelWidth + extra, height: panelHeight)
        // Leave five 44 pt buttons and at least 30 pt for the two-line mode
        // label. The single row already includes 252 pt of secondary tools.
        let controls: CGFloat = 5 * 44 + 30 + (strip ? 252 : 0)
        let fitsTraffic = expanded && showRates && h >= 164 && panelWidth >= controls + Status.traffic.rawValue
        let fitsSummary = fitsTraffic && panelWidth >= 340 &&
            wide.minX >= margin && !coversCorner(width: wide.width, height: minPanelHeight) &&
            pad?.intersects(wide.insetBy(dx: -gap, dy: -gap)) != true
        panel = fitsSummary ? wide : normal
        status = fitsSummary ? .summary : (fitsTraffic ? .traffic : .icon)
        inputButton = reserve ? button : nil
    }
}
