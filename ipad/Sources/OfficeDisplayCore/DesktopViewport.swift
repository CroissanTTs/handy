#if canImport(CoreGraphics)
import CoreGraphics
#endif
import Foundation

/// Local crop of the full desktop. The focus is relative to the remote image,
/// so changing window sizes never persists a translation measured in points.
public struct DesktopZoom: Equatable, Sendable {
    public let scale: CGFloat
    public let center: CGPoint

    public init(scale: CGFloat = 1, center: CGPoint = CGPoint(x: 0.5, y: 0.5)) {
        func unit(_ n: CGFloat) -> CGFloat { n.isFinite ? max(0, min(1, n)) : 0.5 }
        self.scale = scale.isFinite ? max(1, min(4, scale)) : 1
        self.center = self.scale == 1 ? CGPoint(x: 0.5, y: 0.5) :
            CGPoint(x: unit(center.x), y: unit(center.y))
    }
}

/// Map remote pixels to the visible desktop in the local canvas.
public struct DesktopViewport {
    /// The full drawing rectangle can extend outside the local surface.
    public let rect: CGRect
    public let visibleRect: CGRect
    private let bounds: CGRect
    fileprivate let zoom: DesktopZoom
    private let width: Int
    private let height: Int

    public init?(desktopWidth: Int, desktopHeight: Int, in bounds: CGRect, stretch: Bool = false,
                 zoom: DesktopZoom = DesktopZoom()) {
        guard (1...4096).contains(desktopWidth), (1...4096).contains(desktopHeight),
              !bounds.isNull, !bounds.isInfinite, bounds.size.width > 0, bounds.size.height > 0,
              bounds.minX.isFinite, bounds.minY.isFinite, bounds.maxX.isFinite, bounds.maxY.isFinite
        else { return nil }
        width = desktopWidth
        height = desktopHeight
        self.bounds = bounds
        self.zoom = zoom
        let fit = min(bounds.width / CGFloat(width), bounds.height / CGFloat(height))
        let w = (stretch ? bounds.width : CGFloat(width) * fit) * zoom.scale
        let h = (stretch ? bounds.height : CGFloat(height) * fit) * zoom.scale
        guard w > 0, h > 0, w.isFinite, h.isFinite else { return nil }
        let x = Self.origin(bounds.minX, bounds.width, length: w, center: zoom.center.x)
        let y = Self.origin(bounds.minY, bounds.height, length: h, center: zoom.center.y)
        rect = CGRect(x: x, y: y, width: w, height: h)
        visibleRect = rect.intersection(bounds)
        guard !visibleRect.isEmpty else { return nil }
    }

    private static func origin(_ start: CGFloat, _ extent: CGFloat, length: CGFloat, center: CGFloat) -> CGFloat {
        if length <= extent { return start + (extent - length) / 2 }
        return start + min(0, max(extent - length, extent / 2 - center * length))
    }

    /// Both points refer to the same spot on the desktop, before and after a local
    /// pinch or drag. Anchor to the actual (possibly clamped) drawing rectangle.
    public func zoomed(to scale: CGFloat, from source: CGPoint, to target: CGPoint) -> DesktopZoom {
        guard scale.isFinite, source.x.isFinite, source.y.isFinite, target.x.isFinite, target.y.isFinite
        else { return zoom }
        let next = DesktopZoom(scale: scale).scale
        let ratio = next / zoom.scale
        let x = (source.x - rect.minX) / rect.width + (bounds.midX - target.x) / (rect.width * ratio)
        let y = (source.y - rect.minY) / rect.height + (bounds.midY - target.y) / (rect.height * ratio)
        return DesktopZoom(scale: next, center: CGPoint(x: x, y: y))
    }

    /// Pixel center coordinates keep edge targets inside the visible image.
    public func position(x: Int, y: Int) -> CGPoint? {
        guard x >= 0, x < width, y >= 0, y < height else { return nil }
        return CGPoint(x: rect.minX + (CGFloat(x) + 0.5) / CGFloat(width) * rect.width,
                       y: rect.minY + (CGFloat(y) + 0.5) / CGFloat(height) * rect.height)
    }

    public func pixel(at point: CGPoint) -> (x: Int, y: Int)? {
        guard point.x.isFinite, point.y.isFinite, visibleRect.contains(point) else { return nil }
        let x = (point.x - rect.minX) * CGFloat(width) / rect.width
        let y = (point.y - rect.minY) * CGFloat(height) / rect.height
        guard x.isFinite, y.isFinite, x >= 0, y >= 0 else { return nil }
        return (Int(min(CGFloat(width - 1), x)), Int(min(CGFloat(height - 1), y)))
    }
}

/// A local adjustment has no input sender. Recreate the anchor when a finger
/// arrives or lifts, so changing from pan to pinch never moves the desktop.
public struct DesktopZoomGesture {
    private let base: DesktopViewport
    private let source: CGPoint
    private let distance: CGFloat?

    public init?(viewport: DesktopViewport, points: [CGPoint]) {
        guard let (center, span) = Self.measure(points) else { return nil }
        base = viewport
        source = center
        distance = span
    }

    public func update(_ points: [CGPoint]) -> DesktopZoom? {
        guard let (point, span) = Self.measure(points), (span == nil) == (distance == nil) else { return nil }
        let ratio = (span ?? 1) / (distance ?? 1)
        return base.zoomed(to: base.zoom.scale * ratio, from: source, to: point)
    }

    private static func measure(_ points: [CGPoint]) -> (CGPoint, CGFloat?)? {
        guard (1...2).contains(points.count), points.allSatisfy({ $0.x.isFinite && $0.y.isFinite }) else { return nil }
        let a = points[0]
        if points.count == 1 { return (a, nil) }
        let b = points[1], distance = hypot(b.x - a.x, b.y - a.y)
        guard distance.isFinite, distance >= 4 else { return nil }
        return (CGPoint(x: (a.x + b.x) / 2, y: (a.y + b.y) / 2), distance)
    }
}
