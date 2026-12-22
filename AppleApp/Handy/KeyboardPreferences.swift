#if os(iOS)
import OfficeDisplayCore
import SwiftUI

/// Local preferences on this controller. The remote computer chooses the
/// platform, never the saved keycap names, surface or key travel.
struct KeyboardOptions: DynamicProperty {
    static let windowsKey = "handy.keyboard.windows.size"
    static let regionKey = "handy.keyboard.mac.region"
    static let macFinishKey = "handy.keyboard.mac.finish"
    static let pcFinishKey = "handy.keyboard.windows.finish"
    static let travelKey = "handy.keyboard.press"
    @AppStorage(windowsKey) var windows = WindowsKeyboardSize.tkl86
    @AppStorage(regionKey) var region = MacKeyboardRegion.mainland
    @AppStorage(macFinishKey) var macFinish = KeyboardFinish.graphite
    @AppStorage(pcFinishKey) var pcFinish = KeyboardFinish.classic
    @AppStorage(travelKey) var travel = false
    @AppStorage("handy.keyboard.mac.shift") var shift = ShiftLegend.automatic
    @AppStorage("handy.keyboard.mac.hk") var hongKong = HongKongLegend.english
    @AppStorage("handy.keyboard.mac.labels.v1") var labels = Data()

    var legends: KeyboardLegends {
        KeyboardLegends(region: region, shift: shift, hongKong: hongKong,
                        labels: KeycapLabels.region(region, in: labels))
    }

    func finish(mac: Bool) -> KeyboardFinish {
        if mac { return macFinish.mac ? macFinish : .graphite }
        return pcFinish.mac ? .classic : pcFinish
    }

    func choose(_ finish: KeyboardFinish) {
        if finish.mac { macFinish = finish } else { pcFinish = finish }
    }
}

enum KeyTravel {
    static func depth(mac: Bool, enabled: Bool, reduceMotion: Bool) -> CGFloat {
        guard enabled, !reduceMotion else { return 0 }
        return mac ? 1.5 : 3.5
    }
}

enum ShiftLegend: String, CaseIterable {
    case automatic = "按地区", symbol = "⇧", word = "shift"
}

enum HongKongLegend: String, CaseIterable {
    case english = "英文", pinyin = "拼音", cangjie = "倉頡"
}

/// The original slot, never the displayed text, is used for input.
enum KeycapLabels {
    private typealias Saved = [String: [UInt16: String]]

    private static func decode(_ data: Data) -> Saved? {
        if data.isEmpty { return [:] }
        guard data.count <= 65_536, let saved = try? JSONDecoder().decode(Saved.self, from: data),
              saved.allSatisfy({ name, pairs in
                  guard let region = MacKeyboardRegion(rawValue: name) else { return false }
                  return pairs.allSatisfy { valid($0.key, $0.value, region) && !$0.value.isEmpty }
              }) else { return nil }
        return saved
    }

    private static func valid(_ id: UInt16, _ text: String, _ region: MacKeyboardRegion) -> Bool {
        let supported = PCKeyLayout.supports(id) || (region == .uk && id == 10) ||
            (region == .japan && [93, 94, 102, 104].contains(id))
        return supported && text.count <= 8 && text.utf8.count <= 64 &&
            text.rangeOfCharacter(from: .controlCharacters) == nil &&
            text.rangeOfCharacter(from: .newlines) == nil
    }

    static func region(_ region: MacKeyboardRegion, in data: Data) -> [UInt16: String] {
        decode(data)?[region.rawValue] ?? [:]
    }

    static func setting(_ position: UInt16, _ text: String, region: MacKeyboardRegion, in data: Data) -> Data? {
        let label = text.trimmingCharacters(in: .whitespaces)
        guard valid(position, label, region), var saved = decode(data) else { return nil }
        saved[region.rawValue, default: [:]][position] = label.isEmpty ? nil : label
        return try? JSONEncoder().encode(saved)
    }
}

struct KeyLegend: Equatable {
    let main: String
    var upper: String?
    var guide: String?
    var symbol: String?
}

struct KeyboardLegends: Equatable {
    let region: MacKeyboardRegion
    var shift = ShiftLegend.automatic
    var hongKong = HongKongLegend.english
    var labels: [UInt16: String] = [:]

    private static let shifted: [UInt16: String] = [
        50: "~", 18: "!", 19: "@", 20: "#", 21: "$", 23: "%", 22: "^", 26: "&",
        28: "*", 25: "(", 29: ")", 27: "_", 24: "+", 33: "{", 30: "}", 42: "|",
        41: ":", 39: "\"", 43: "<", 47: ">", 44: "?"
    ]
    private static let jis: [UInt16: String] = [
        18: "ぬ", 19: "ふ", 20: "あ", 21: "う", 23: "え", 22: "お", 26: "や", 28: "ゆ",
        25: "よ", 29: "わ", 27: "ほ", 24: "へ", 93: "ー", 12: "た", 13: "て", 14: "い",
        15: "す", 17: "か", 16: "ん", 32: "な", 34: "に", 31: "ら", 35: "せ", 33: "゛",
        30: "゜", 0: "ち", 1: "と", 2: "し", 3: "は", 5: "き", 4: "く", 38: "ま",
        40: "の", 37: "り", 41: "れ", 39: "け", 42: "む", 6: "つ", 7: "さ", 8: "そ",
        9: "ひ", 11: "こ", 45: "み", 46: "も", 43: "ね", 47: "る", 44: "め", 94: "ろ"
    ]
    private static let cangjie: [UInt16: String] = [
        12: "手", 13: "田", 14: "水", 15: "口", 17: "廿", 16: "卜", 32: "山", 34: "戈", 31: "人",
        35: "心", 0: "日", 1: "尸", 2: "木", 3: "火", 5: "土", 4: "竹", 38: "十", 40: "大",
        37: "中", 6: "重", 7: "難", 8: "金", 9: "女", 11: "月", 45: "弓", 46: "一"
    ]
    private static let chinese: [UInt16: String] = [
        50: "·", 18: "！", 21: "￥", 22: "…", 25: "（", 29: "）", 27: "—",
        33: "【", 30: "】", 42: "、", 41: "；", 39: "“", 43: "，", 47: "。", 44: "？"
    ]

    static func windows(_ id: UInt16) -> KeyLegend {
        KeyLegend(main: ComputerKeys.label(id, mac: false), upper: shifted[id])
    }

    func key(_ id: UInt16) -> KeyLegend {
        if let custom = labels[id] { return KeyLegend(main: custom) }
        let pinyin = region == .mainland || (region == .hongKong && hongKong == .pinyin)
        let english = region == .us || (region == .hongKong && !pinyin)
        switch id {
        case 56, 60:
            return KeyLegend(main: shift == .word || (shift == .automatic && english) ? "shift" : "⇧")
        case 57: return KeyLegend(main: pinyin ? "中/英" : english ? "caps lock" : "⇪")
        case 48: return KeyLegend(main: english ? "tab" : "⇥")
        case 51: return KeyLegend(main: english ? "delete" : "⌫")
        case 36: return KeyLegend(main: "return", symbol: english ? nil : "return")
        case 55, 54: return KeyLegend(main: "command", upper: "⌘")
        case 58, 61: return KeyLegend(main: "option", upper: "⌥")
        case 59, 62: return KeyLegend(main: "control", upper: "⌃")
        case 49: return KeyLegend(main: "")
        case 10: return KeyLegend(main: "§", upper: "±")
        case 93: return KeyLegend(main: "¥", upper: "|", guide: "ー")
        case 94: return KeyLegend(main: "_", guide: "ろ")
        case 102: return KeyLegend(main: "英数")
        case 104: return KeyLegend(main: "かな")
        default: break
        }
        var result = KeyLegend(main: ComputerKeys.label(id, mac: true), upper: Self.shifted[id])
        if region == .japan {
            result.guide = Self.jis[id]
            switch id {
            case 19: result.upper = "\""
            case 22: result.upper = "&"
            case 26: result.upper = "'"
            case 28: result.upper = "("
            case 25: result.upper = ")"
            case 29: result.upper = nil
            case 27: result.upper = "="
            case 24: result = KeyLegend(main: "^", upper: "~", guide: "へ")
            case 33: result = KeyLegend(main: "@", upper: "`", guide: "゛")
            case 30: result = KeyLegend(main: "[", upper: "{", guide: "゜")
            case 41: result.upper = "+"
            case 39: result = KeyLegend(main: ":", upper: "*", guide: "け")
            case 42: result = KeyLegend(main: "]", upper: "}", guide: "む")
            default: break
            }
        } else if region == .uk {
            if id == 20 {
                result.upper = "£"
                result.guide = "#"
            }
            if id == 19 { result.guide = "€" }
        } else if region == .hongKong && hongKong == .cangjie {
            result.guide = Self.cangjie[id]
        } else if pinyin {
            result.guide = Self.chinese[id]
        }
        return result
    }
}

/// Hand-tuned sRGB approximations for the virtual surface. The case and
/// keycap colours are intentionally separate, including the silver variants.
enum KeyboardFinish: String, CaseIterable, Identifiable {
    case graphite
    case neoSilver, blush, citrus, indigo
    case sky, airSilver, starlight, midnight
    case classic, cream, fogBlue, pine, lavender, carbon
    var id: String { rawValue }
    static let neo: [Self] = [.neoSilver, .blush, .citrus, .indigo]
    static let air: [Self] = [.sky, .airSilver, .starlight, .midnight]
    static let pc: [Self] = [.classic, .cream, .fogBlue, .pine, .lavender, .carbon]
    static let macPresets = [Self.graphite] + neo + air
    var mac: Bool { !Self.pc.contains(self) }
    var title: String {
        switch self {
        case .graphite: return "深空黑"
        case .neoSilver, .airSilver: return "银色"
        case .blush: return "桃粉色"
        case .citrus: return "柑橘黄色"
        case .indigo: return "靛蓝色"
        case .sky: return "天蓝色"
        case .starlight: return "星光色"
        case .midnight: return "午夜色"
        case .classic: return "黑白"
        case .cream: return "复古米白"
        case .fogBlue: return "雾蓝"
        case .pine: return "松绿"
        case .lavender: return "灰紫"
        case .carbon: return "炭灰橙"
        }
    }
    var line: String {
        if Self.neo.contains(self) { return "MacBook Neo" }
        if Self.air.contains(self) { return "MacBook Air" }
        return mac ? "MacBook Pro" : "机械键盘"
    }

    func colors(_ scheme: ColorScheme) -> KeyColors {
        switch self {
        case .graphite: return KeyColors(0x202126)
        case .neoSilver: return KeyColors(0xc5c6c8, 0xe5e5e6, 0x343539)
        case .blush: return KeyColors(0xe8c9cc, 0xf4dfe1, 0x593c45)
        case .citrus: return KeyColors(0xdedb96, 0xeeecc2, 0x494721)
        case .indigo: return KeyColors(0x505771, 0x626b8b, 0xffffff)
        case .sky: return KeyColors(0xbacbdc)
        case .airSilver: return KeyColors(0xc8c9cc)
        case .starlight: return KeyColors(0xded2bf)
        case .midnight: return KeyColors(0x404954)
        case .classic:
            return scheme == .dark ? KeyColors(0x202327, 0x36393e, 0xf8f8f9, 0x494e55) :
                KeyColors(0xd0d4da, 0xfcfcfd, 0x282d36, 0xe4e7eb)
        case .cream: return KeyColors(0xbeb8af, 0xf5f0e4, 0x403b35, 0xd5ccbe, 0xa24435)
        case .fogBlue: return KeyColors(0x8798aa, 0xe9eff5, 0x25374f, 0xb7c9df, 0x355b87)
        case .pine: return KeyColors(0x768d84, 0xe9efeb, 0x203e36, 0xb8d1c7, 0x31634c)
        case .lavender: return KeyColors(0x9692a6, 0xf0eef7, 0x453b58, 0xd1c9e4, 0x665188)
        case .carbon: return KeyColors(0x202124, 0x363638, 0xf6f5f3, 0x4e4e53, 0xaf4718)
        }
    }
}

struct KeyColors {
    let plate, cap, ink, alternate, onPlate: Color
    let special: Color?

    init(_ plate: UInt32, _ cap: UInt32 = 0x26262a, _ ink: UInt32 = 0xf5f5f7,
         _ alternate: UInt32? = nil, _ special: UInt32? = nil) {
        func rgb(_ value: UInt32) -> Color {
            Color(.sRGB, red: Double(value >> 16) / 255, green: Double(value >> 8 & 255) / 255,
                  blue: Double(value & 255) / 255)
        }
        let luminance = (plate >> 16) * 299 + (plate >> 8 & 255) * 587 + (plate & 255) * 114
        self.onPlate = luminance > 118_000 ? rgb(0x222526) : .white
        self.plate = rgb(plate)
        self.cap = rgb(cap)
        self.ink = rgb(ink)
        self.alternate = rgb(alternate ?? cap)
        self.special = special.map(rgb)
    }

    var surface: LinearGradient {
        LinearGradient(colors: [plate, plate.opacity(0.9), plate],
                       startPoint: .topLeading, endPoint: .bottomTrailing)
    }

    func paint(_ key: UInt16, modifiers: Bool) -> (Color, Color) {
        if let special, key == 53 || key == 36 { return (special, .white) }
        return (modifiers ? alternate : cap, ink)
    }
}
#endif
