#if os(macOS)
import CoreGraphics

public enum MacCaptureLimit: String, CaseIterable, Sendable {
    case native = "原始像素优先"
    case fullHD = "最高 1080p"
    case balanced = "最高 900p"
    case hd = "最高 720p"
}

/// One mapping for an entire image, including the cursor and input. The
/// display ID and its original geometry stay on the Mac.
public struct MacCaptureGeometry: Equatable, Sendable {
    public let displayID: CGDirectDisplayID
    public let bounds: CGRect
    public let native: CGSize
    public let output: CGSize
    public var scaled: Bool { output != native }

    public init?(displayID: CGDirectDisplayID, bounds: CGRect, pixelWidth: Int, pixelHeight: Int,
                 limit: MacCaptureLimit) {
        guard pixelWidth > 0, pixelHeight > 0, !bounds.isInfinite, !bounds.isNull,
              bounds.size.width >= 1, bounds.size.height >= 1,
              bounds.minX.isFinite, bounds.minY.isFinite, bounds.maxX.isFinite, bounds.maxY.isFinite else { return nil }
        self.displayID = displayID
        self.bounds = bounds
        native = CGSize(width: pixelWidth, height: pixelHeight)
        let w = native.width, h = native.height
        let long: CGFloat, short: CGFloat
        switch limit {
        case .native where max(w, h) <= 4096 && w * h <= 8_847_360:
            output = native
            return
        case .native: (long, short) = (4096, 2160)
        case .fullHD: (long, short) = (1920, 1080)
        case .balanced: (long, short) = (1600, 900)
        case .hd: (long, short) = (1280, 720)
        }
        let scale = min(1, long / max(w, h), short / min(w, h))
        output = CGSize(width: max(1, (w * scale).rounded()), height: max(1, (h * scale).rounded()))
    }

    public func displayPoint(x: Int, y: Int) -> CGPoint {
        CGPoint(x: bounds.minX + CGFloat(x) * bounds.width / output.width,
                y: bounds.minY + CGFloat(y) * bounds.height / output.height)
    }

    /// Leave off-screen positions outside the image so the cursor is hidden.
    public func imagePoint(_ point: CGPoint) -> CGPoint {
        CGPoint(x: (point.x - bounds.minX) * output.width / bounds.width,
                y: (point.y - bounds.minY) * output.height / bounds.height)
    }
}
#endif
