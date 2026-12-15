import Foundation

/// Occupied areas in SwiftUI's safe area (including any software keyboard).
/// The compact input launcher must not intercept touches in the toolbar or pad.
public struct PCMobileLayout {
    public let panel: CGRect
    public let pad: CGRect?
    public let inputButton: CGRect?

    public init(size: CGSize, expanded: Bool, pad requested: Bool) {
        let margin: CGFloat = 8
        let gap: CGFloat = 8
        let w = max(0, size.width - 2 * margin)
        let h = max(0, size.height - 2 * margin)
        let minPanelWidth: CGFloat = expanded ? 270 : 48
        let minPanelHeight: CGFloat = expanded ? 164 : 48
        var panelWidth = min(w, expanded ? 340 : 48)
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
        self.panel = CGRect(x: margin + w - panelWidth, y: margin, width: panelWidth, height: panelHeight)
        // Use a compact icon when only a narrow strip beside the pad is free.
        // A portrait pad across the bottom moves the shortcut just above it.
        guard !expanded, w >= 48 else { inputButton = nil; return }
        var button = CGRect(x: margin + w - min(92, w), y: margin + h - 48, width: min(92, w), height: 48)
        if let pad, button.minX < pad.maxX + gap {
            if pad.maxX + gap + 48 <= margin + w {
                button.origin.x = margin + w - 48
                button.size.width = 48
            } else {
                button.origin.y = pad.minY - gap - 48
            }
        }
        inputButton = button.minY >= panel.maxY + gap ? button : nil
    }
}
