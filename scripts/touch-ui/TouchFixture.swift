import OfficeDisplayCore
import SwiftUI

/// Simulator-only fixture. Exercise the app's actual touch view, with a counter in place of a session.
@main
struct TouchFixture: App {
    @State private var downs = 0
    @State private var ups = 0
    @State private var wheels = 0
    @State private var dragged = false
    @State private var moved = false

    var body: some Scene {
        WindowGroup {
            VStack(spacing: 12) {
                Text("D\(downs) U\(ups) W\(wheels) drag\(dragged ? 1 : 0) move\(moved ? 1 : 0)")
                    .accessibilityIdentifier("summary")
                MobileTouchSurface(surface: .desktop(width: 800, height: 400), send: record)
                    .frame(width: 300, height: 240)
                    .background { Color.teal.frame(height: 150) }
                    .background(.black)
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel("Desktop")
                    .accessibilityIdentifier("desktop")
                Text("Trackpad")
                    .frame(width: 300, height: 150)
                    .background(.thinMaterial)
                    .overlay { MobileTouchSurface(surface: .trackpad, send: record) }
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel("Trackpad")
                    .accessibilityIdentifier("pad")
            }
        }
    }

    private func record(_ value: PCInput) {
        switch value {
        case .click(_, _, _, true), .button(_, true): downs += 1
        case .click(_, _, _, false), .button(_, false): ups += 1
        case .scrollAt, .scroll: wheels += 1
        case .move: dragged = true
        case .relative: moved = true
        default: break
        }
    }
}
