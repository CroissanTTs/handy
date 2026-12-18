/// PC Set 1 scan codes and VK codes occupy separate ranges on the wire.
public enum PCKeys {
    private static let letters: [UInt16] = [
        0,11,8,2,14,3,5,4,34,38,40,37,46,45,31,35,12,15,1,17,32,9,13,7,16,6
    ]
    private static let scans = [
        0x1e,0x30,0x2e,0x20,0x12,0x21,0x22,0x23,0x17,0x24,0x25,0x26,0x32,
        0x31,0x18,0x19,0x10,0x13,0x1f,0x14,0x16,0x2f,0x11,0x2d,0x15,0x2c
    ]
    private static let mapping: [Int: UInt16] = {
        var keys: [Int: UInt16] = [
            91:55, 92:54, 17:59, 18:58, 16:56, 13:36, 8:51, 9:48, 27:53, 32:49,
            37:123, 38:126, 39:124, 40:125, 46:117, 36:115, 35:119, 33:116, 34:121,
            0x11d:59, 0x19d:62, 0x138:58, 0x1b8:61, 0x12a:56, 0x136:60,
            0x11c:36, 0x19c:76, 0x10e:51, 0x10f:48, 0x101:53, 0x139:49,
            0x1cb:123, 0x1c8:126, 0x1cd:124, 0x1d0:125, 0x1d3:117,
            0x1c7:115, 0x1cf:119, 0x1c9:116, 0x1d1:121,
            0x10c:27, 0x10d:24, 0x11a:33, 0x11b:30, 0x127:41, 0x128:39,
            0x129:50, 0x12b:42, 0x133:43, 0x134:47, 0x135:44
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
    public static func scanCode(_ macKey: UInt16) -> Int? { scansByKey[macKey] }

    static func letter(_ macKey: UInt16) -> Int? {
        letters.firstIndex(of: macKey).map { 65 + $0 }
    }

    public static func chord(_ keys: [Int]) -> [PCInput] {
        keys.map { .key($0, true) } + keys.reversed().map { .key($0, false) }
    }
}
