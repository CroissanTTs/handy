import Foundation

/// Occupied areas in SwiftUI's safe area (including any software keyboard).
/// A nil launcher in an expanded, short window allows an inline keyboard button.
public struct PCMobileLayout {
    public let panel: CGRect
    public let pad: CGRect?
    public let inputButton: CGRect?
    public let foldDraft: Bool
    public let singleRow: Bool

    public init(size: CGSize, expanded: Bool, pad requested: Bool,
                reserveExpandedInput: Bool = false, compactDesktop: Bool = false) {
        let margin: CGFloat = 8
        let gap: CGFloat = 8
        let w = max(0, size.width - 2 * margin)
        let h = max(0, size.height - 2 * margin)
        let shortLandscape = size.width > size.height && size.height <= 440
        // Nine 44 pt controls, a 56 pt hardware key, a 64 pt shortcut and
        // a 64 pt mode label. Never fold away the only input route.
        let compact = compactDesktop && expanded && reserveExpandedInput && !requested &&
            shortLandscape && w >= 496 && h >= 164
        let strip = compact && w >= 580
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
        panel = CGRect(x: margin + w - panelWidth, y: margin, width: panelWidth, height: panelHeight)
        inputButton = reserve ? button : nil
    }
}
