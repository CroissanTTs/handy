#if canImport(SwiftUI)
import SwiftUI

public enum PCMobilePointerSize: Int, CaseIterable, Sendable {
    case fine, standard, prominent

    var scale: CGFloat {
        switch self {
        case .fine: return 0.8
        case .standard: return 1
        case .prominent: return 1.33
        }
    }
}

/// Only the hot spot follows the video transform. All offsets are local points.
public enum DesktopPointer {
    /// Mobile 0.14 RC 2 uses two filled paths so a rounded stroke cannot
    /// extend the pointer past the exact pixel that receives the click.
    static func mobile(at tip: CGPoint, size: PCMobilePointerSize, inset: Bool = false) -> Path {
        let scale = size.scale
        func at(_ x: CGFloat, _ y: CGFloat) -> CGPoint {
            CGPoint(x: tip.x + x * scale, y: tip.y + y * scale)
        }
        var path = Path()
        if inset {
            path.move(to: at(1.25, 2.19))
            path.addLine(to: at(10.64, 9.24))
            path.addQuadCurve(to: at(10.51, 9.61), control: at(11.02, 9.55))
            path.addLine(to: at(7.30, 10.26))
            path.addQuadCurve(to: at(5.70, 11.10), control: at(6.37, 10.44))
            path.addLine(to: at(3.10, 13.71))
            path.addQuadCurve(to: at(2.70, 13.56), control: at(2.75, 14.04))
        } else {
            path.move(to: tip)
            path.addLine(to: at(11.45, 8.65))
            path.addQuadCurve(to: at(11.10, 10.48), control: at(13.10, 10.00))
            path.addLine(to: at(7.48, 11.20))
            path.addQuadCurve(to: at(6.38, 11.80), control: at(6.83, 11.33))
            path.addLine(to: at(3.52, 14.62))
            path.addQuadCurve(to: at(1.77, 13.89), control: at(1.98, 15.98))
        }
        path.closeSubpath()
        return path
    }

    static let mobileOutline = Color(red: 8 / 255, green: 21 / 255, blue: 30 / 255)
    static let outline = Color(red: 12 / 255, green: 25 / 255, blue: 36 / 255, opacity: 0.95)
    static let outlineWidth: CGFloat = 3.2

    #if os(macOS) || os(iOS)
    // Both paths use the click position as their local origin. Align that
    // origin with the layer anchor so moving the pointer never scales it.
    @MainActor private static func anchoredLayer(edge: CGPath, inside: CGPath) -> CAShapeLayer {
        let box = edge.boundingBoxOfPath.insetBy(dx: -outlineWidth, dy: -outlineWidth).integral
        let layer = CAShapeLayer()
        layer.bounds = box
        layer.anchorPoint = CGPoint(x: -box.minX / box.width, y: -box.minY / box.height)
        layer.path = edge
        let fill = CAShapeLayer()
        fill.bounds = box
        fill.position = CGPoint(x: box.midX, y: box.midY)
        fill.path = inside
        fill.fillColor = CGColor(gray: 1, alpha: 1)
        layer.addSublayer(fill)
        layer.isHidden = true
        return layer
    }

    #if os(iOS)
    @MainActor public static func makeMobileLayer(size: PCMobilePointerSize) -> CALayer {
        let layer = anchoredLayer(edge: mobile(at: .zero, size: size).cgPath,
                                  inside: mobile(at: .zero, size: size, inset: true).cgPath)
        layer.fillColor = UIColor(mobileOutline).cgColor
        return layer
    }
    #else
    /// The layer's parent uses AppKit's lower-left origin.
    @MainActor public static func makeMacLayer() -> CALayer {
        let shape = path(at: .zero).cgPath
        let layer = anchoredLayer(edge: shape, inside: shape)
        layer.setAffineTransform(CGAffineTransform(scaleX: 1, y: -1))
        layer.lineCap = .round
        layer.lineJoin = .round
        layer.lineWidth = outlineWidth
        layer.fillColor = nil
        layer.strokeColor = NSColor(outline).cgColor
        return layer
    }
    #endif
    #endif

    static func path(at tip: CGPoint) -> Path {
        func at(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: tip.x + x, y: tip.y + y) }
        var path = Path()
        path.move(to: tip)
        path.addQuadCurve(to: at(3.2, 0.6), control: at(1.2, -1))
        path.addLine(to: at(15.2, 10.4))
        path.addQuadCurve(to: at(14.3, 14.3), control: at(18.8, 13.5))
        path.addLine(to: at(10.3, 15))
        path.addQuadCurve(to: at(8, 16.2), control: at(8.9, 15.2))
        path.addLine(to: at(5, 19.2))
        path.addQuadCurve(to: at(0.6, 17.9), control: at(1.1, 23))
        path.addLine(to: at(-0.8, 2.9))
        path.addQuadCurve(to: tip, control: at(-1, 0.8))
        path.closeSubpath()
        return path
    }
}

/// Displays a complete Windows frame and an optional cursor in the same fitted coordinate space.
public struct OfficeDisplaySurface<Desktop: View>: View {
    private let width: Int
    private let height: Int
    private let stretch: Bool
    private let zoom: DesktopZoom
    private let pointerSize: PCMobilePointerSize
    private let cursor: (x: Int, y: Int)?
    private let desktop: Desktop

    public init(width: Int, height: Int, cursor: (x: Int, y: Int)? = nil,
                stretch: Bool = false, zoom: DesktopZoom = DesktopZoom(),
                pointerSize: PCMobilePointerSize = .standard, @ViewBuilder desktop: () -> Desktop) {
        self.width = width
        self.height = height
        self.cursor = cursor
        self.stretch = stretch
        self.zoom = zoom
        self.pointerSize = pointerSize
        self.desktop = desktop()
    }

    public var body: some View {
        GeometryReader { space in
            ZStack {
                Color.black
                if let viewport = DesktopViewport(desktopWidth: width, desktopHeight: height,
                                                  in: CGRect(origin: .zero, size: space.size),
                                                  stretch: stretch, zoom: zoom) {
                    desktop
                        .frame(width: viewport.rect.width, height: viewport.rect.height)
                        .clipped()
                        .position(x: viewport.rect.midX, y: viewport.rect.midY)
                    if let cursor, let point = viewport.position(x: cursor.x, y: cursor.y) {
                        ZStack(alignment: .topLeading) {
                            #if os(iOS)
                            DesktopPointer.mobile(at: point, size: pointerSize)
                                .fill(DesktopPointer.mobileOutline)
                            DesktopPointer.mobile(at: point, size: pointerSize, inset: true).fill(.white)
                            #else
                            let pointer = DesktopPointer.path(at: point)
                            pointer.stroke(DesktopPointer.outline,
                                           style: StrokeStyle(lineWidth: DesktopPointer.outlineWidth,
                                                              lineCap: .round, lineJoin: .round))
                            pointer.fill(.white)
                            #endif
                        }
                        .frame(width: space.size.width, height: space.size.height, alignment: .topLeading)
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                    }
                }
            }
            .frame(width: space.size.width, height: space.size.height)
            .clipped()
        }
    }
}
#endif
