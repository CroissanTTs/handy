#if os(macOS) && COLUMN_STUDY
import os

// Only linked into surface-rust. One decision per complete scan on either
// path, never per row. Count the calls actually reached inside the encoder.
enum LabColumns {
    private static let counts = OSAllocatedUnfairLock(initialState: (swift: 0, rust: 0))

    static func chooseRust() -> Bool {
        let rust = LabVideo.baseline == nil
        counts.withLock {
            if rust { $0.rust += 1 } else { $0.swift += 1 }
        }
        return rust
    }

    static func takeCounts() -> (swift: Int, rust: Int) {
        counts.withLock {
            let result = $0
            $0 = (0, 0)
            return result
        }
    }

    // The mapped BGRA buffers may have different row strides. The caller
    // keeps both owners alive until the synchronous C call has returned.
    static func scan(_ current: UnsafeRawPointer, _ previous: UnsafeRawPointer,
                     _ w: Int, _ h: Int, _ pitch: Int, _ oldPitch: Int, _ rows: Range<Int>?) -> Range<Int> {
        precondition((1...4096).contains(w) && (1...4096).contains(h))
        precondition((w * 4...16384).contains(pitch) && (w * 4...16384).contains(oldPitch))
        let range = rows ?? (0..<h)
        precondition(range.lowerBound >= 0 && range.upperBound <= h)
        let result = rust_single_rows(current, previous, w, pitch, oldPitch, range.lowerBound, range.upperBound)
        let start = Int(result >> 32)
        let end = Int(result & 0xffff_ffff)
        precondition(start <= end && end <= w)
        return start..<end
    }
}
#endif
