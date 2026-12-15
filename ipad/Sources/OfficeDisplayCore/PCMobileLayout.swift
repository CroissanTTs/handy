import Foundation

/// Occupied areas in SwiftUI's safe area (including any software keyboard).
/// Only these two regions intercept input above the desktop.
public struct PCMobileLayout {
    public let panel: CGRect
    public let pad: CGRect?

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
    }
}
