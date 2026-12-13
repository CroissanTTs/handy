#if os(macOS)
import CoreGraphics
import Foundation

/// Test pattern for the real PC transport. No display, clipboard, keyboard or mouse APIs.
/// Input only moves the synthetic marker and changes the activity bar. Text is never retained.
@MainActor
public final class SyntheticDesktop {
    private var width, height: Int
    private var rotateNextCapture = false
    private var x = 17, y = 6
    private var buttons = Set<Int>()
    private var activity = 0
    private var tick = 0
    private var motionStep: Int?
    private static let motionLength = 64

    public var inputSize: (Int, Int) { (width, height) }

    /// Reading the pointer must not advance animation, consume a rotation or draw a bitmap.
    public var cursorSample: HostCursor? {
        guard !rotateNextCapture else { return nil }
        return HostCursor(width: width, height: height, position: CGPoint(x: x, y: y))
    }

    public init(compact: Bool = false) {
        width = compact ? 128 : 960
        height = compact ? 64 : 540
    }

    /// Change only the test bitmap, at the start of the next sample. Keep the old
    /// coordinate space intact until any outstanding media has made room.
    public func requestRotation() { rotateNextCapture = true }

    /// Move the bars one screen width, then hold the final image for lossless repair.
    /// Advance on demand so a slow connection cannot accumulate animation frames.
    public func requestMotion() { motionStep = 0 }

    public func apply(_ event: PCInput?) {
        func position(_ px: Int, _ py: Int) {
            x = max(0, min(width - 1, px))
            y = max(0, min(height - 1, py))
        }
        func button(_ b: Int, _ down: Bool) {
            if down { buttons.insert(b) } else { buttons.remove(b) }
        }
        guard let event else {
            rotateNextCapture = false
            if width < height { swap(&width, &height) }
            x = 17; y = 6
            buttons.removeAll()
            activity = 0
            tick = 0
            motionStep = nil
            return
        }
        switch event {
        case let .move(px, py), let .scrollAt(px, py, _, _): position(px, py)
        case let .relative(dx, dy): position(x + dx, y + dy)
        case let .click(px, py, b, down): position(px, py); button(b, down)
        case let .button(b, down): button(b, down)
        case .key, .scroll, .text: break
        }
        activity = (activity + 1) % 16
    }

    public func capture() throws -> HostPicture {
        if rotateNextCapture {
            rotateNextCapture = false
            (x, y) = width > height ? (height - 1 - y, x) : (y, width - 1 - x)
            swap(&width, &height)
        }
        guard let bitmap = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
            bytesPerRow: width * 4, space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { throw PCDecoder.Failure.image }
        let colors: [(CGFloat, CGFloat, CGFloat)] = [
            (0.10, 0.25, 0.36), (0.12, 0.65, 0.62), (0.97, 0.68, 0.31), (0.77, 0.29, 0.34)
        ]
        if let step = motionStep { motionStep = min(Self.motionLength, step + 1) }
        let progress = CGFloat(motionStep ?? 0) / CGFloat(Self.motionLength)
        let shift = Int(progress * CGFloat(width))
        let light = 1 - min(progress, 1 - progress) * 0.6
        for (index, color) in colors.enumerated() {
            bitmap.setFillColor(red: color.0 * light, green: color.1 * light, blue: color.2 * light, alpha: 1)
            let left = (index * width / 4 + shift) % width
            bitmap.fill(CGRect(x: left, y: 0, width: width / 4, height: height))
            if left + width / 4 > width {
                bitmap.fill(CGRect(x: left - width, y: 0, width: width / 4, height: height))
            }
        }
        let bar = max(3, height / 32)
        bitmap.setFillColor(gray: 1, alpha: 1)
        bitmap.fill(CGRect(x: 0, y: 0, width: width * (activity + 1) / 16, height: bar))
        bitmap.fill(CGRect(x: tick * width / 16, y: height - bar, width: width / 16, height: bar))
        if motionStep != Self.motionLength { tick = (tick + 1) % 16 }
        let radius = buttons.isEmpty ? bar : bar * 2
        bitmap.setStrokeColor(gray: buttons.isEmpty ? 1 : 0, alpha: 1)
        bitmap.setLineWidth(CGFloat(max(2, bar / 4)))
        bitmap.strokeEllipse(in: CGRect(x: x - radius, y: height - y - 1 - radius,
                                        width: radius * 2, height: radius * 2))
        guard let image = bitmap.makeImage() else { throw PCDecoder.Failure.image }
        return HostPicture(image: image, cursor: CGPoint(x: x, y: y))
    }
}
#endif
