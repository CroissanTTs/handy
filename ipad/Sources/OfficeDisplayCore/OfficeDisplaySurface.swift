#if canImport(SwiftUI)
import SwiftUI

/// Android uses this same rounded nose as the hot spot. Only the hot spot
/// follows the video transform. Pointer size remains in local display points.
enum DesktopPointer {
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
    private let cursor: (x: Int, y: Int)?
    private let desktop: Desktop

    public init(width: Int, height: Int, cursor: (x: Int, y: Int)? = nil,
                stretch: Bool = false, zoom: DesktopZoom = DesktopZoom(), @ViewBuilder desktop: () -> Desktop) {
        self.width = width
        self.height = height
        self.cursor = cursor
        self.stretch = stretch
        self.zoom = zoom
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
                        let pointer = DesktopPointer.path(at: point)
                        ZStack(alignment: .topLeading) {
                            pointer.stroke(Color(red: 12 / 255, green: 25 / 255, blue: 36 / 255, opacity: 0.95),
                                           style: StrokeStyle(lineWidth: 3.2, lineCap: .round, lineJoin: .round))
                            pointer.fill(.white)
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
