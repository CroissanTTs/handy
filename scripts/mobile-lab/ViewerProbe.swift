// build.py appends the current Mac frame publisher, bitmap and LiveDesktop.
// Keep all timing and counting out of the app. Only draw synthetic pictures.
import AppKit
import Combine
import SwiftUI

@MainActor private var bodyCount = 0

// The macOS presentation path at 33e5be6, before hosting a desktop layer.
@MainActor private final class ReferenceFrames: ObservableObject {
    private let latest = CurrentValueSubject<PCFrame?, Never>(nil)
    @Published private var canvasRevision: UInt = 0
    var frame: PCFrame? {
        get { latest.value }
        set {
            canvasRevision &+= 1
            latest.send(newValue)
        }
    }
}

private struct ReferenceDesktop: View {
    @ObservedObject var frames: ReferenceFrames

    var body: some View {
        let _ = (bodyCount += 1)
        if let frame = frames.frame {
            OfficeDisplaySurface(width: frame.image.width, height: frame.image.height,
                                 cursor: frame.visible ? (frame.x, frame.y) : nil) {
                Image(decorative: frame.image, scale: 1).resizable()
            }
        }
    }
}

@main @MainActor struct ViewerStudy {
    private static func picture(_ phase: Int) -> CGImage {
        let space = CGColorSpace(name: CGColorSpace.sRGB)!
        let format = CGImageAlphaInfo.noneSkipFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue
        let context = CGContext(data: nil, width: 1920, height: 1080, bitsPerComponent: 8,
                                bytesPerRow: 1920 * 4, space: space, bitmapInfo: format)!
        context.setFillColor(gray: 0.19, alpha: 1)
        context.fill(CGRect(x: 0, y: 0, width: 1920, height: 1080))
        for y in stride(from: 0, to: 1080, by: 16) {
            context.setFillColor(red: CGFloat((y / 16 + phase) % 6) / 6, green: 0.6, blue: 0.8, alpha: 1)
            context.fill(CGRect(x: 0, y: y, width: 1920, height: 13))
        }
        return context.makeImage()!
    }

    private static func canvas(in view: NSView) -> DesktopBitmap.Canvas? {
        if let found = view as? DesktopBitmap.Canvas { return found }
        for child in view.subviews {
            if let found = canvas(in: child) { return found }
        }
        return nil
    }

    private static func measure<V: View>(_ view: V, images: [CGImage], id: String, mode: String,
                                         deliver: (PCFrame) -> Void) {
        let rect = CGRect(x: 0, y: 0, width: 960, height: 640)
        let window = NSWindow(contentRect: rect, styleMask: .borderless, backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        let host = NSHostingView(rootView: view)
        host.frame = rect
        window.contentView = host
        defer { window.contentView = nil; window.close() }

        let warmup = 15, frames = 240
        func post(_ index: Int) {
            deliver(PCFrame(sequence: UInt32(index + 1), image: images[index % images.count],
                            x: mode == "move" ? 47 + index : 47, y: 20, visible: true))
            host.layoutSubtreeIfNeeded()
        }
        for index in 0..<warmup {
            post(index)
            RunLoop.main.run(until: Date(timeIntervalSinceNow: 1 / 60))
        }
        bodyCount = 0
        var missed = 0
        let start = CACurrentMediaTime(), a = controllerUsage()
        for index in 0..<frames {
            if index % 30 == 0, ProcessInfo.processInfo.thermalState.rawValue >= 2 { exit(75) }
            autoreleasepool {
                post(index + warmup)
                let wait = Double(index + 1) / 60 - (CACurrentMediaTime() - start)
                if wait > 0 { RunLoop.main.run(until: Date(timeIntervalSinceNow: wait)) }
                else { missed += 1 }
            }
        }
        let b = controllerUsage(), elapsed = CACurrentMediaTime() - start, bodies = bodyCount
        precondition(!window.isVisible && b.cpu_us > a.cpu_us && b.instructions > a.instructions &&
                     b.cycles > a.cycles && b.energy_nj >= a.energy_nj)
        if id == "B" {
            let last = frames + warmup - 1
            let viewport = DesktopViewport(desktopWidth: 1920, desktopHeight: 1080, in: rect)!
            let tip = viewport.position(x: mode == "move" ? 47 + last : 47, y: 20)!
            guard let view = canvas(in: host),
                  (view.bitmap.contents as AnyObject?) === images[last % images.count],
                  !view.pointer.isHidden, view.pointer.position == CGPoint(x: tip.x, y: rect.height - tip.y)
            else { fatalError("Hosted bitmap or cursor missing") }
        } else {
            precondition(bodies > 0 && canvas(in: host) == nil)
        }
        let n = Double(frames)
        print(id, mode, frames, "bodies=\(bodies) missed=\(missed)",
              String(format: "cpu_ms=%.4f instructions_k=%.2f p_cycles=%.1f energy_mJ=%.4f elapsed=%.3f",
                     Double(b.cpu_us - a.cpu_us) / 1000 / n, Double(b.instructions - a.instructions) / 1000 / n,
                     100 * Double(b.pcycles - a.pcycles) / Double(b.cycles - a.cycles),
                     Double(b.energy_nj - a.energy_nj) / 1e6 / n, elapsed))
    }

    static func main() {
        let args = CommandLine.arguments
        guard args.count == 3, ["still", "move"].contains(args[1]), ["ABBA", "BAAB"].contains(args[2]) else {
            print("viewer still|move ABBA|BAAB")
            exit(64)
        }
        let app = NSApplication.shared
        app.setActivationPolicy(.prohibited)
        app.finishLaunching()
        let images = (0..<4).map(picture)
        for id in args[2] {
            if id == "A" {
                let source = ReferenceFrames()
                measure(ReferenceDesktop(frames: source), images: images, id: "A", mode: args[1]) { source.frame = $0 }
            } else {
                let source = RemoteDisplayFrames()
                let view = LiveDesktop(frames: source, stretch: false, zoom: DesktopZoom(),
                                       pointerSize: .standard, showPointer: true)
                measure(view, images: images, id: "B", mode: args[1]) { source.frame = $0 }
            }
        }
    }
}
