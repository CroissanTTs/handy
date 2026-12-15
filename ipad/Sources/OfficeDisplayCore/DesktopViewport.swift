import Foundation

/// Maps Windows physical pixels into the part of the iPad view occupied by the desktop.
public struct DesktopViewport {
    public let rect: CGRect
    private let width: Int
    private let height: Int

    public init?(desktopWidth: Int, desktopHeight: Int, in bounds: CGRect, stretch: Bool = false) {
        guard (1...4096).contains(desktopWidth), (1...4096).contains(desktopHeight),
              bounds.width.isFinite, bounds.height.isFinite,
              bounds.minX.isFinite, bounds.minY.isFinite, bounds.width > 0, bounds.height > 0 else { return nil }
        width = desktopWidth
        height = desktopHeight
        if stretch {
            rect = bounds
            return
        }
        let scale = min(bounds.width / CGFloat(width), bounds.height / CGFloat(height))
        let size = CGSize(width: CGFloat(width) * scale, height: CGFloat(height) * scale)
        rect = CGRect(x: bounds.midX - size.width / 2, y: bounds.midY - size.height / 2,
                      width: size.width, height: size.height)
    }

    /// Pixel center coordinates keep edge targets inside the visible image.
    public func position(x: Int, y: Int) -> CGPoint? {
        guard x >= 0, x < width, y >= 0, y < height else { return nil }
        return CGPoint(x: rect.minX + (CGFloat(x) + 0.5) / CGFloat(width) * rect.width,
                       y: rect.minY + (CGFloat(y) + 0.5) / CGFloat(height) * rect.height)
    }

    public func pixel(at point: CGPoint) -> (x: Int, y: Int)? {
        guard rect.contains(point) else { return nil }
        return (min(width - 1, Int((point.x - rect.minX) * CGFloat(width) / rect.width)),
                min(height - 1, Int((point.y - rect.minY) * CGFloat(height) / rect.height)))
    }
}
