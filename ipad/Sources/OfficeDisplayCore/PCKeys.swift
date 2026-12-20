/// PC Set 1 scan codes and VK codes occupy separate ranges on the wire.
public enum PCKeys {
    private static let letters: [UInt16] = [
        0,11,8,2,14,3,5,4,34,38,40,37,46,45,31,35,12,15,1,17,32,9,13,7,16,6
    ]
    private static let scans = [
        0x1e,0x30,0x2e,0x20,0x12,0x21,0x22,0x23,0x17,0x24,0x25,0x26,0x32,
        0x31,0x18,0x19,0x10,0x13,0x1f,0x14,0x16,0x2f,0x11,0x2d,0x15,0x2c
    ]
    public static let fullCapability = "keyboard-104-v1"
    public static let regionalCapability = "mac-regional-keys-v1"

    // Extra ISO and JIS positions use existing Set 1 packets. Keep them out
    // of the 104-key Windows table and user-defined hardware mappings.
    private static let regional: [UInt16: Int] = [
        10: 0x156, 93: 0x17d, 94: 0x173, 102: 0x17b, 104: 0x179
    ]
    private static let regionalByCode = Dictionary(uniqueKeysWithValues: regional.map { ($1, $0) })

    public static func regionalCode(_ macKey: UInt16) -> Int? { regional[macKey] }

    static func receivedMacKey(_ wireCode: Int) -> UInt16? {
        macKey(wireCode) ?? regionalByCode[wireCode]
    }

    /// Older Mac receivers can enter keypad characters but cannot represent
    /// these seven independent positions. Never substitute another action.
    public static func legacyMacSupports(_ code: Int) -> Bool {
        guard let key = macKey(code) else { return false }
        return ![57, 71, 105, 107, 110, 113, 114].contains(key)
    }

    static let legacyPad: [UInt16: (text: String, main: Int, shift: Bool)] = [
        82: ("0", 0x10b, false), 83: ("1", 0x102, false), 84: ("2", 0x103, false),
        85: ("3", 0x104, false), 86: ("4", 0x105, false), 87: ("5", 0x106, false),
        88: ("6", 0x107, false), 89: ("7", 0x108, false), 91: ("8", 0x109, false),
        92: ("9", 0x10a, false), 65: (".", 0x134, false), 69: ("+", 0x10d, true),
        78: ("-", 0x10c, false), 67: ("*", 0x109, true), 75: ("/", 0x135, false)
    ]

    // Includes Clear, decimal, four operators and the separate keypad Enter.
    public static let keypad: [UInt16] = [71, 75, 67, 78, 89, 91, 92, 69, 86, 87, 88, 83, 84, 85, 76, 82, 65]
    private static let mapping: [Int: UInt16] = {
        var keys: [Int: UInt16] = [
            91:55, 92:54, 17:59, 18:58, 16:56, 13:36, 8:51, 9:48, 27:53, 32:49,
            37:123, 38:126, 39:124, 40:125, 46:117, 36:115, 35:119, 33:116, 34:121,
            0x11d:59, 0x19d:62, 0x138:58, 0x1b8:61, 0x12a:56, 0x136:60,
            0x11c:36, 0x19c:76, 0x10e:51, 0x10f:48, 0x101:53, 0x139:49,
            0x1cb:123, 0x1c8:126, 0x1cd:124, 0x1d0:125, 0x1d3:117,
            0x1c7:115, 0x1cf:119, 0x1c9:116, 0x1d1:121,
            0x10c:27, 0x10d:24, 0x11a:33, 0x11b:30, 0x127:41, 0x128:39,
            0x129:50, 0x12b:42, 0x133:43, 0x134:47, 0x135:44,
            // 104-key PC positions. Do not collapse these into the top row.
            0x152:82, 0x14f:83, 0x150:84, 0x151:85, 0x14b:86, 0x14c:87,
            0x14d:88, 0x147:89, 0x148:91, 0x149:92, 0x153:65, 0x137:67,
            0x14e:69, 0x1c5:71, 0x1b5:75, 0x14a:78,
            0x13a:57, 0x1d2:114, 0x1dd:110, 0x2c:105, 0x146:107, 0x13:113,
            // Virtual-key aliases for older controllers without make codes.
            12:71, 20:57, 45:114, 93:110, 96:82, 97:83, 98:84, 99:85, 100:86,
            101:87, 102:88, 103:89, 104:91, 105:92, 106:67, 107:69, 109:78,
            110:65, 111:75, 144:71, 145:107,
            186:41, 187:24, 188:43, 189:27, 190:47, 191:44, 192:50,
            219:33, 220:42, 221:30, 222:39
        ]
        for (i, key) in letters.enumerated() {
            keys[65 + i] = key
            keys[0x100 | scans[i]] = key
        }
        for (i, key) in [UInt16(29),18,19,20,21,23,22,26,28,25].enumerated() {
            keys[48 + i] = key
            keys[i == 0 ? 0x10b : 0x101 + i] = key
        }
        for (i, key) in [UInt16(122),120,99,118,96,97,98,100,101,109,103,111].enumerated() {
            keys[112 + i] = key
            keys[i < 10 ? 0x13b + i : 0x157 + i - 10] = key
        }
        return keys
    }()

    private static let scansByKey = Dictionary(uniqueKeysWithValues: mapping.compactMap { code, key in
        (0x101...0x1fe).contains(code) ? (key, code) : nil
    })

    public static func macKey(_ wireCode: Int) -> UInt16? {
        // Windows has both side-specific virtual keys and extended Set 1
        // events. Keep one canonical code in the reverse (outgoing) table.
        switch wireCode {
        case 0x1db: return 55
        case 0x1dc: return 54
        case 160: return 56
        case 161: return 60
        case 162: return 59
        case 163: return 62
        case 164: return 58
        case 165: return 61
        default: return mapping[wireCode]
        }
    }
    public static func scanCode(_ macKey: UInt16) -> Int? {
        // Print Screen and Pause have multi-byte make sequences on Windows.
        // As with the two Command keys, use the stable VK on the wire.
        if macKey == 105 { return 44 }
        if macKey == 113 { return 19 }
        return scansByKey[macKey]
    }

    static func letter(_ macKey: UInt16) -> Int? {
        letters.firstIndex(of: macKey).map { 65 + $0 }
    }

    public static func chord(_ keys: [Int]) -> [PCInput] {
        keys.map { .key($0, true) } + keys.reversed().map { .key($0, false) }
    }
}
