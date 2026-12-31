#if os(iOS)
import OfficeDisplayCore
import SwiftUI

enum WindowsKeyboardSize: Int, CaseIterable, Identifiable {
    case compact72 = 72, tkl86 = 86, full104 = 104
    var id: Int { rawValue }
    var title: String {
        switch self {
        case .compact72: return "72 键 · 紧凑"
        case .tkl86: return "86 键 · 标准"
        case .full104: return "104 键 · 全尺寸"
        }
    }
    var explanation: String {
        switch self {
        case .compact72: return "主键盘保留方向键与导航键。功能键和数字区在扩展页。"
        case .tkl86: return "主键盘包含功能键、导航键和方向键。数字区和菜单键在扩展页。"
        case .full104: return "全键盘始终显示数字区。小屏幕可横向滚动，不再显示扩展入口。"
        }
    }
}

enum MacKeyboardRegion: String, CaseIterable, Identifiable {
    case mainland, hongKong, us, japan, uk
    var id: String { rawValue }
    var title: String {
        switch self {
        case .mainland: return "中国大陆 · 拼音"
        case .hongKong: return "中国香港 · 英文"
        case .us: return "美国 · ANSI"
        case .japan: return "日本 · JIS"
        case .uk: return "英国 · ISO"
        }
    }
    var doubleReturn: Bool { self == .japan || self == .uk }
}

/// Each physical position belongs to exactly one page. Width only affects
/// key size and scrolling, never which keys are included in a saved layout.
struct ComputerKeyboardLayout {
    struct Key: Identifiable {
        let id: UInt16
        let frame: CGRect
    }

    static let rowHeight: CGFloat = 44
    static let height = rowHeight * 6
    let keys: [Key]
    let width: CGFloat
    let contentHeight: CGFloat

    init(previewWidth: CGFloat) {
        let positions: [UInt16] = [56, 0, 8, 9, 36]
        let regular = min(84, max(44, previewWidth / 5))
        let wide = min(132, max(44, (previewWidth - 3 * regular) / 2))
        var x = max(0, (previewWidth - 2 * wide - 3 * regular) / 2)
        width = previewWidth
        contentHeight = 52
        keys = positions.map { code in
            let cap = code == 56 || code == 36 ? wide : regular
            defer { x += cap }
            return Key(id: code, frame: CGRect(x: x, y: 0, width: cap, height: 52))
        }
    }

    init(mac: Bool, extended: Bool, available: CGFloat,
         windows: WindowsKeyboardSize = .tkl86, region: MacKeyboardRegion = .mainland) {
        let full = !mac && windows == .full104
        let compact = !mac && windows == .compact72
        contentHeight = compact ? 5 * Self.rowHeight : Self.height
        if extended && full {
            keys = []
            width = available
            return
        }
        let inner = available - 6
        let padStart = min(3.25, max(3, inner / 44 - 4))
        let columns: CGFloat
        if extended { columns = mac || compact ? padStart + 4 : 4 }
        else if mac { columns = 15.5 }
        else { columns = full ? 22.5 : compact ? 17 : 18.25 }
        let unit = min(72, max(44, inner / columns))
        let content = max(available, unit * columns + 6)
        let origin = (content - unit * columns) / 2
        width = content
        var result: [Key] = []
        let functions = (112...123).compactMap(PCKeys.macKey)
        let numbers: [UInt16] = [18, 19, 20, 21, 23, 22, 26, 28, 25, 29, 27, 24]
        let qwerty: [UInt16] = [12, 13, 14, 15, 17, 16, 32, 34, 31, 35, 33, 30]
        let home: [UInt16] = [0, 1, 2, 3, 5, 4, 38, 40, 37, 41, 39]
        let lower: [UInt16] = [6, 7, 8, 9, 11, 45, 46, 43, 47, 44]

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
        func numberPad(_ x: CGFloat, start y: Int = 1) {
            row(y, [71, 75, 67, 78], start: x)
            row(y + 1, [89, 91, 92], start: x)
            put(69, x + 3, y + 1, rows: 2)
            row(y + 2, [86, 87, 88], start: x)
            row(y + 3, [83, 84, 85], start: x)
            put(76, x + 3, y + 3, rows: 2)
            row(y + 4, [82, 65], start: x, wide: [82: 2])
        }

        if extended {
            if mac {
                row(0, [105, 107, 113])
                row(1, [114, 115, 116])
                row(2, [110, 119, 121])
                if region == .japan { row(3, [62, 61, 50]) }
                else { put(62, 0, 3, span: 1.5) }
                numberPad(padStart)
            } else if compact {
                for group in 0..<4 {
                    row(group, Array(functions.dropFirst(3 * group).prefix(3)))
                }
                row(4, [105, 107, 113])
                numberPad(padStart, start: 0)
            } else {
                put(110, 0, 0, span: 1.5)
                numberPad(0)
            }
        } else if mac {
            let jis = region == .japan
            // No power, Fn or Touch ID event is synthesized. Preserve the
            // top right editing key and full-height, individually hittable arrows.
            row(0, [53] + functions + [117], wide: [53: 1.75, 117: 1.75])
            let digitRow = jis ? numbers + [93, 51] : [region == .uk ? 10 : 50] + numbers + [51]
            row(1, digitRow, wide: [51: 2.5])
            if region.doubleReturn {
                row(2, [48] + qwerty, wide: [48: jis ? 1.25 : 1.5, 30: jis ? 1.5 : 1.25])
                let first: UInt16 = jis ? 59 : 57
                row(3, [first] + home + [42], wide: [first: jis ? 1.375 : 1.75, 42: jis ? 1.375 : 1])
                put(36, 13.75, 2, span: 1.75, rows: 2)
                let letters = jis ? lower + [94] : [50] + lower
                row(4, [56] + letters + [60], wide: [56: jis ? 1.5 : 1.25, 60: jis ? 1 : 1.25])
            } else {
                row(2, [48] + qwerty + [42], wide: [48: 1.5, 42: 2])
                row(3, [57] + home + [36], wide: [57: 1.75, 36: 2.75])
                row(4, [56] + lower + [60], wide: [56: 2.25, 60: 1.25])
            }
            put(126, 13.5, 4)
            if jis {
                row(5, [57, 58, 55, 102, 49, 104, 54, 123, 125, 124],
                    wide: [57: 1.25, 58: 1.25, 55: 1.5, 49: 5, 54: 1.5])
            } else {
                row(5, [59, 58, 55, 49, 54, 61, 123, 125, 124],
                    wide: [59: 1.25, 58: 1.25, 55: 1.5, 49: 5.75, 54: 1.5, 61: 1.25])
            }
        } else {
            if compact {
                row(0, [53, 50] + numbers + [51, 114], wide: [51: 2])
                row(1, [115, 116], start: 15)
                row(2, [119, 121], start: 15)
                row(3, [126, 117], start: 15)
                row(4, [123, 125, 124], start: 14)
            } else {
                put(53, 0, 0)
                for group in 0..<3 {
                    row(0, Array(functions.dropFirst(4 * group).prefix(4)), start: 2 + 4.5 * CGFloat(group))
                }
                row(1, [50] + numbers + [51], wide: [51: 2])
                row(0, [105, 107, 113], start: 15.25)
                row(1, [114, 115, 116], start: 15.25)
                row(2, [117, 119, 121], start: 15.25)
                put(126, 16.25, 4)
                row(5, [123, 125, 124], start: 15.25)
                if full { numberPad(18.5) }
            }
            let y = compact ? 1 : 2
            row(y, [48] + qwerty + [42], wide: [48: 1.5, 42: 1.5])
            row(y + 1, [57] + home + [36], wide: [57: 1.75, 36: 2.25])
            row(y + 2, [56] + lower + [60], wide: [56: 2.25, 60: 2.75])
            let withMenu = compact || full
            let tail: [UInt16] = withMenu ? [110, 62] : [62]
            row(y + 3, [59, 55, 58, 49, 61, 54] + tail,
                wide: [59: 1.25, 55: 1.25, 58: 1.25, 49: compact ? 5.25 : 6.25,
                       61: 1.25, 54: withMenu ? 1.25 : 1.75, 110: 1.25, 62: withMenu ? 1.25 : 2])
        }
        keys = result
    }
}
#endif
