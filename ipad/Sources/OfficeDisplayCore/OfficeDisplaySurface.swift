#if canImport(SwiftUI)
import SwiftUI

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
                        Circle()
                            .strokeBorder(.white, lineWidth: 2)
                            .background(Circle().fill(.black.opacity(0.85)))
                            .frame(width: 14, height: 14)
                            .position(point)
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
