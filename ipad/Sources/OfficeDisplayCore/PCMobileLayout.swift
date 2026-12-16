import Foundation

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
