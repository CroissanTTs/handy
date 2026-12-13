import SwiftUI
import OfficeDisplayCore

struct PointerSurface: View {
    let remote: Remote
    let width, height: Int
    @State private var held = false

    var body: some View {
        GeometryReader { proxy in
            if let viewport = DesktopViewport(desktopWidth: width, desktopHeight: height,
                                               in: CGRect(origin: .zero, size: proxy.size)) {
                Color.clear.contentShape(Rectangle())
                    .gesture(DragGesture(minimumDistance: 0).onChanged { value in
                        guard let p = viewport.pixel(at: value.location) else { return }
                        if held { remote.input(.move(p.x, p.y)) }
                        else if viewport.pixel(at: value.startLocation) != nil {
                            remote.input(.click(p.x, p.y, 1, true))
                            held = true
                        }
                    }.onEnded { value in
                        guard held else { return }
                        if let p = viewport.pixel(at: value.location) { remote.input(.click(p.x, p.y, 1, false)) }
                        else { remote.input(.button(1, false)) }
                        held = false
                    })
                    #if os(macOS)
                    .onContinuousHover { phase in
                        if case .active(let point) = phase, !held, let p = viewport.pixel(at: point) {
                            remote.input(.move(p.x, p.y))
                        }
                    }
                    .onReceive(NotificationCenter.default.publisher(for: NSWindow.didResignKeyNotification)) { _ in
                        if held { remote.input(.button(1, false)); held = false }
                    }
                    #endif
                    .onDisappear { if held { remote.input(.button(1, false)); held = false } }
            }
        }
    }
}
