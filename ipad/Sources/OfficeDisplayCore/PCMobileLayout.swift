import Foundation

/// Android RC 2 portrait layout in safe-area points. Only the spare space
/// below the width-fitted desktop is available for shortcuts and gestures.
public struct PCMobilePortrait: Equatable {
    public let media, details, pad, keys, dock: CGRect
    public let rows: Int

    public init?(size: CGSize, width: Int, height: Int) {
        let top: CGFloat = 64, meter: CGFloat = 44, footer: CGFloat = 70
        guard size.width.isFinite, size.height.isFinite, size.width >= 280,
              size.width < size.height - top, (1...4096).contains(width), (1...4096).contains(height)
        else { return nil }
        let h = ceil(size.width * CGFloat(height) / CGFloat(width))
        let available = size.height - top - h - meter - footer
        guard available >= 58 + 84 else { return nil }
        rows = available >= 130 + 118 ? 2 : 1
        let strip: CGFloat = rows == 2 ? 130 : 58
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
