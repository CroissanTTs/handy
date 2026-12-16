import CoreGraphics

/// Top-left desktop pixels. Tile alignment is independent of the decoded AVC raster.
struct PCRegion: Equatable, Sendable {
    let x, y, width, height: Int
    var rect: CGRect { CGRect(x: x, y: y, width: width, height: height) }

    init?(x: Int, y: Int, width: Int, height: Int, desktopWidth w: Int, desktopHeight h: Int) {
        guard (1...4096).contains(w), (1...4096).contains(h), w * h <= 8_847_360,
              x >= 0, y >= 0, x < w, y < h, width > 0, height > 0,
              width <= w - x, height <= h - y, width * height <= w * h / 2,
              x % 64 == 0, y % 64 == 0, (width % 64 == 0 || x + width == w),
              (height % 64 == 0 || y + height == h) else { return nil }
        self.x = x
        self.y = y
        self.width = width
        self.height = height
    }
}

/// Local to one stream. One bit per tile, including shortened edge tiles.
/// Receiving a full JPEG or exhausting the sender's repair budget proves
/// nothing about which pixels are lossless.
struct PCRegionBasis {
    private var width = 0, height = 0
    private var dirty: [UInt64] = []
    private(set) var established = false

    // Arguments here and below have already been checked against the canvas.
    private func mask(_ left: Int, _ right: Int) -> UInt64 {
        (UInt64.max << (left / 64)) & (UInt64.max >> (63 - (right - 1) / 64))
    }

    mutating func reset(width: Int, height: Int) {
        self.width = width
        self.height = height
        established = false
        dirty = Array(repeating: mask(0, width), count: (height + 63) / 64)
    }

    /// An incomplete patch cannot certify the rest of a tile.
    mutating func repaired(x: Int, y: Int, width w: Int, height h: Int) {
        if x % 64 == 0, y % 64 == 0, w == min(64, width - x), h == min(64, height - y) {
            dirty[y / 64] &= ~(UInt64(1) << (x / 64))
        }
    }

    mutating func completedTiles() {
        if !established && !dirty.isEmpty && dirty.allSatisfy({ $0 == 0 }) { established = true }
    }

    /// COPY may duplicate lossy pixels. Inspect the source *before* moving any
    /// tile, since the source and destination of a scroll generally overlap.
    mutating func copied(sx: Int, sy: Int, dx: Int, dy: Int, width w: Int, height h: Int) {
        let before = dirty
        for row in (dy / 64)...((dy + h - 1) / 64) {
            let top = max(row * 64, dy), bottom = min(row * 64 + 64, dy + h)
            let first = (sy + top - dy) / 64, last = (sy + bottom - dy - 1) / 64
            for col in (dx / 64)...((dx + w - 1) / 64) {
                let left = max(col * 64, dx), right = min(col * 64 + 64, dx + w)
                let source = mask(sx + left - dx, sx + right - dx)
                let bit = UInt64(1) << col
                if (before[first] | before[last]) & source != 0 {
                    dirty[row] |= bit
                } else if left == col * 64 && right == min(width, left + 64) &&
                          top == row * 64 && bottom == min(height, top + 64) {
                    dirty[row] &= ~bit
                }
            }
        }
    }

    func permits(_ region: PCRegion, width w: Int, height h: Int) -> Bool {
        guard established, width == w, height == h else { return false }
        let columns = mask(region.x, region.x + region.width)
        let rows = (region.y / 64)...((region.y + region.height - 1) / 64)
        return dirty.indices.allSatisfy { dirty[$0] & ~(rows.contains($0) ? columns : 0) == 0 }
    }

    /// The sender must include both the *new* changes and anything the
    /// receiver has not yet restored since the last full lossless base.
    func enclosing(left: Int, top: Int, right: Int, bottom: Int) -> PCRegion? {
        guard established, left >= 0, top >= 0, left < right, top < bottom,
              right <= width, bottom <= height else { return nil }
        var x = left / 64, y = top / 64
        var r = (right + 63) / 64, b = (bottom + 63) / 64
        for (index, row) in dirty.enumerated() where row != 0 {
            x = min(x, row.trailingZeroBitCount)
            r = max(r, 64 - row.leadingZeroBitCount)
            y = min(y, index)
            b = max(b, index + 1)
        }
        return PCRegion(x: x * 64, y: y * 64, width: min(width, r * 64) - x * 64,
                        height: min(height, b * 64) - y * 64, desktopWidth: width, desktopHeight: height)
    }

    mutating func damaged(_ region: PCRegion) {
        let columns = mask(region.x, region.x + region.width)
        for row in (region.y / 64)...((region.y + region.height - 1) / 64) {
            dirty[row] |= columns
        }
    }
}
