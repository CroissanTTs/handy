#if os(iOS)
import OfficeDisplayCore
import SwiftUI

/// Physical positions use the same codes as SavedShortcut. Frames include the
/// gutters so even a narrow phone retains a 44 pt hit area in both directions.
struct ComputerKeyboardLayout {
    struct Key: Identifiable {
        let id: UInt16
        let frame: CGRect
    }

    static let rowHeight: CGFloat = 44
    static let height = rowHeight * 6
    let keys: [Key]
    let width: CGFloat

    init(mac: Bool, extended: Bool, available: CGFloat) {
        // A full PC is 15 units, a 3-key navigation block and a 4-key pad.
        // On smaller screens keep the number pad on the second page.
        let fullPC = !mac && !extended && available >= 22.5 * 44 + 6
        let padStart = min(3.25, max(3, (available - 6) / 44 - 4))
        let columns: CGFloat = extended ? padStart + 4 : mac ? 15.5 : fullPC ? 22.5 : 18.25
        let unit = min(72, max(44, (available - 6) / columns))
        let content = max(available, unit * columns + 6)
        let origin = (content - unit * columns) / 2
        width = content
        var result: [Key] = []

        func put(_ code: UInt16, _ x: CGFloat, _ y: Int, span: CGFloat = 1, rows: Int = 1) {
            let box = CGRect(x: origin + x * unit, y: CGFloat(y) * Self.rowHeight,
                             width: unit * span, height: CGFloat(rows) * Self.rowHeight)
            result.append(Key(id: code, frame: box))
        }
        func row(_ y: Int, _ keys: [UInt16], start: CGFloat = 0, wide: [UInt16: CGFloat] = [:]) {
            var x = start
            for code in keys {
                let span = wide[code] ?? 1
                put(code, x, y, span: span)
                x += span
            }
        }
        func navigation(_ x: CGFloat) {
            row(0, [105, 107, 113], start: x)
            row(1, [114, 115, 116], start: x)
            row(2, [117, 119, 121], start: x)
            put(126, x + 1, 4)
            row(5, [123, 125, 124], start: x)
        }
        func numberPad(_ x: CGFloat) {
            row(1, [71, 75, 67, 78], start: x)
            row(2, [89, 91, 92], start: x)
            put(69, x + 3, 2, rows: 2)
            row(3, [86, 87, 88], start: x)
            row(4, [83, 84, 85], start: x)
            put(76, x + 3, 4, rows: 2)
            row(5, [82, 65], start: x, wide: [82: 2])
        }

        if extended {
            navigation(0)
            // Include the second Control and Menu on a Mac without adding
            // fictitious Fn, power or Touch ID events to the wire.
            row(0, mac ? [59, 62, 110, 51] : [59, 55, 58, 51], start: padStart)
            numberPad(padStart)
        } else {
            let functions = (112...123).compactMap(PCKeys.macKey)
            if mac {
                row(0, [53] + functions + [117], wide: [53: 1.75, 117: 1.75])
            } else {
                put(53, 0, 0)
                for group in 0..<3 {
                    row(0, Array(functions.dropFirst(4 * group).prefix(4)), start: 2 + 4.5 * CGFloat(group))
                }
            }
            row(1, [50, 18, 19, 20, 21, 23, 22, 26, 28, 25, 29, 27, 24, 51],
                wide: [51: mac ? 2.5 : 2])
            row(2, [48, 12, 13, 14, 15, 17, 16, 32, 34, 31, 35, 33, 30, 42],
                wide: [48: 1.5, 42: mac ? 2 : 1.5])
            row(3, [57, 0, 1, 2, 3, 5, 4, 38, 40, 37, 41, 39, 36],
                wide: [57: 1.75, 36: mac ? 2.75 : 2.25])
            row(4, [56, 6, 7, 8, 9, 11, 45, 46, 43, 47, 44, 60],
                wide: [56: 2.25, 60: mac ? 1.25 : 2.75])
            if mac {
                // Use two full-height arrow rows instead of splitting a 44 pt
                // touch target into the laptop's two half-height keys.
                put(126, 13.5, 4)
                row(5, [59, 58, 55, 49, 54, 61, 123, 125, 124],
                    wide: [59: 1.25, 58: 1.25, 55: 1.5, 49: 5.75, 54: 1.5, 61: 1.25])
            } else {
                row(5, [59, 55, 58, 49, 61, 54, 110, 62],
                    wide: [59: 1.25, 55: 1.25, 58: 1.25, 49: 6.25, 61: 1.25, 54: 1.25, 110: 1.25, 62: 1.25])
                navigation(15.25)
                if fullPC { numberPad(18.5) }
            }
        }
        keys = result
    }
}
#endif
