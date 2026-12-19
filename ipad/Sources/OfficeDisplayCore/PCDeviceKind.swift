import Foundation
#if os(macOS)
import Darwin
#endif

/// An untrusted artwork code, never a device identity or a permission.
/// The Windows 0.15 catalog is pinned in docs/protocol/apple-pc-v3-interop.md.
public enum PCDeviceKind: String, CaseIterable, Sendable {
    case pc, tower, laptop, aio, convertible, winpad, winmini, server
    case mac, macstudio, macpro, mini, imac, imacpro, book, air, pro, neo
    case iphone, ipad, android, droidpad, fold, harmony, matepad

    public var title: String {
        switch self {
        case .pc: return "Windows 电脑"
        case .tower: return "Windows 台式机"
        case .laptop: return "Windows 笔记本"
        case .aio: return "Windows 一体机"
        case .convertible: return "Windows 二合一"
        case .winpad: return "Windows 平板"
        case .winmini: return "Windows 迷你主机"
        case .server: return "机架式服务器"
        case .mac: return "Mac"
        case .macstudio: return "Mac Studio"
        case .macpro: return "Mac Pro"
        case .mini: return "Mac mini"
        case .imac: return "iMac"
        case .imacpro: return "iMac Pro"
        case .book: return "MacBook"
        case .air: return "MacBook Air"
        case .pro: return "MacBook Pro"
        case .neo: return "MacBook Neo"
        case .iphone: return "iPhone"
        case .fold: return "折叠屏手机"
        case .android: return "Android 手机"
        case .harmony: return "鸿蒙手机"
        case .ipad: return "iPad"
        case .droidpad: return "Android 平板"
        case .matepad: return "鸿蒙平板"
        }
    }

    public var isWindowsComputer: Bool { platform == "windows" }

    var platform: String? {
        switch self {
        case .pc, .tower, .laptop, .aio, .convertible, .winpad, .winmini, .server: return "windows"
        case .mac, .macstudio, .macpro, .mini, .imac, .imacpro, .book, .air, .pro, .neo: return "macos"
        case .iphone, .ipad, .android, .droidpad, .fold, .harmony, .matepad: return nil
        }
    }

    static func host(platform: String?, hint: Self?) -> Self? {
        guard let platform, platform == "macos" || platform == "windows" else { return nil }
        return hint?.platform == platform ? hint : (platform == "macos" ? .mac : .pc)
    }

    /// Only an exact catalog entry identifies a modern Mac. A model number
    /// never leaves the local machine or becomes a fallback display string.
    static func mac(model: String) -> Self {
        switch model {
        case "Mac17,14", "Mac17,15", "Mac16,9", "Mac15,14", "Mac14,13", "Mac14,14",
             "Mac13,1", "Mac13,2": return .macstudio
        case "Mac14,8": return .macpro
        case "Mac18,5", "Mac17,16", "Mac16,10", "Mac16,11", "Mac14,3", "Mac14,12": return .mini
        case "Mac18,4", "Mac18,3", "Mac16,3", "Mac16,2", "Mac15,5", "Mac15,4": return .imac
        case "Mac17,4", "Mac17,3", "Mac16,13", "Mac16,12", "Mac15,13", "Mac15,12",
             "Mac14,15", "Mac14,2": return .air
        case "Mac17,7", "Mac17,9", "Mac17,6", "Mac17,8", "Mac17,2", "Mac16,1",
             "Mac16,6", "Mac16,8", "Mac16,7", "Mac16,5", "Mac15,3", "Mac15,6",
             "Mac15,8", "Mac15,10", "Mac15,7", "Mac15,9", "Mac15,11", "Mac14,5",
             "Mac14,9", "Mac14,6", "Mac14,10", "Mac14,7": return .pro
        case "Mac17,5": return .neo
        default: break
        }
        let family = model.prefix { $0.isASCII && $0.isLetter }
        let numbers = model.dropFirst(family.count).split(separator: ",", omittingEmptySubsequences: false)
        guard numbers.count == 2, numbers.allSatisfy({ number in
            (1...2).contains(number.utf8.count) && number.first != "0" &&
                number.utf8.allSatisfy { (48...57).contains($0) }
        }) else { return .mac }
        switch family {
        case "MacBookPro": return .pro
        case "MacBookAir": return .air
        case "MacBook": return .book
        case "Macmini": return .mini
        case "MacPro": return .macpro
        case "iMacPro": return .imacpro
        case "iMac": return .imac
        default: return .mac
        }
    }

    #if os(macOS)
    public static let localMac: Self = {
        var data = [CChar](repeating: 0, count: 64)
        var count = data.count
        guard sysctlbyname("hw.model", &data, &count, nil, 0) == 0, (2...64).contains(count),
              data[count-1] == 0, !data.prefix(count-1).contains(0) else { return .mac }
        return mac(model: String(cString: data))
    }()
    #endif
}

/// Bounded cosmetic history. No keychain access, addresses or raw model
/// identifiers. The caller supplies a verified certificate digest or a
/// verified controller's Ed25519 public key. The namespaces never intersect.
public struct PCDeviceArtwork {
    public enum Identity: Equatable {
        case host(String), controller(String)

        var key: String? {
            let prefix, raw: String
            switch self {
            case .host(let pin): (prefix, raw) = ("host:", pin)
            case .controller(let key): (prefix, raw) = ("pc:", key)
            }
            guard raw.utf8.count == 64,
                  raw.utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }) else { return nil }
            return prefix + raw
        }
    }

    static let key = "Handy.device-hints.v1"
    private let defaults: UserDefaults

    public init(defaults: UserDefaults) { self.defaults = defaults }

    private func entries(manual: Bool = false) -> [String: String] {
        guard let data = defaults.data(forKey: manual ? Self.manualKey : Self.key), data.count <= 32_768,
              let values = try? JSONDecoder().decode([String: String].self, from: data), values.count <= 256
        else { return [:] }
        return values.filter { key, value in
            guard let kind = manual ? PCDeviceLook(asset: value)?.kind : PCDeviceKind(rawValue: value)
            else { return false }
            if key.hasPrefix("host:") {
                return kind.platform != nil && Identity.host(String(key.dropFirst(5))).key != nil
            }
            return key.hasPrefix("pc:") && Identity.controller(String(key.dropFirst(3))).key != nil
        }
    }

    public func kind(for identity: Identity) -> PCDeviceKind? {
        guard let key = identity.key, let value = entries()[key] else { return nil }
        return PCDeviceKind(rawValue: value)
    }

    @discardableResult
    public func update(_ identity: Identity, kind: PCDeviceKind) -> PCDeviceKind? {
        guard let key = identity.key else { return nil }
        if case .host = identity, kind.platform == nil { return nil }
        var values = entries()
        if let value = values[key], let previous = PCDeviceKind(rawValue: value) {
            if previous == kind || ((kind == .mac || kind == .pc) && previous.platform == kind.platform) {
                return previous
            }
        } else if values.count == 256, let victim = values.keys.min() {
            values.removeValue(forKey: victim)
        }
        values[key] = kind.rawValue
        if let data = try? JSONEncoder().encode(values), data.count <= 32_768 {
            defaults.set(data, forKey: Self.key)
        }
        return kind
    }

    /// Handpicked artwork stays local, including the color. Never consult it
    /// when encoding the local kind, deriving permissions or selecting keymaps.
    static let manualKey = "Handy.device-looks.v1"

    public func choice(for identity: Identity) -> PCDeviceLook? {
        guard let key = identity.key, let value = entries(manual: true)[key] else { return nil }
        return PCDeviceLook(asset: value)
    }

    public func choose(_ look: PCDeviceLook?, for identity: Identity) {
        guard let key = identity.key else { return }
        if case .host = identity, let look, look.kind.platform == nil { return }
        var values = entries(manual: true)
        if look != nil, values.count == 256, values[key] == nil, let victim = values.keys.min() {
            values.removeValue(forKey: victim)
        }
        values[key] = look?.asset
        if values.isEmpty {
            defaults.removeObject(forKey: Self.manualKey)
        } else if let data = try? JSONEncoder().encode(values), data.count <= 32_768 {
            defaults.set(data, forKey: Self.manualKey)
        }
    }

    // A saved row needs a title even when the peer never exchanged a name.
    // Keep only its catalog asset. This presentation cache cannot recover a
    // pin, bypass a Keychain read or affect which protocol is negotiated.
    static let pairedKey = "Handy.paired-looks.v1"

    public func pairedLooks(for hosts: [String], legacyNames: @autoclosure () -> Data?,
                            updating change: (host: String, look: PCDeviceLook?)? = nil) -> [String: PCDeviceLook] {
        let allowed = Set(hosts.prefix(256).filter { PCDestination.validated($0) == $0 })
        let stored = defaults.object(forKey: Self.pairedKey)
        let assets = stored as? [String: String]
        var result = [String: PCDeviceLook]()
        if let assets, assets.count <= 256 {
            for host in allowed {
                guard let asset = assets[host], asset.utf8.count <= 32, let look = PCDeviceLook(asset: asset),
                      look.kind.platform != nil else { continue }
                result[host] = look
            }
        } else if stored == nil, !allowed.isEmpty, let data = legacyNames(), data.count <= 1_048_576,
                  let ledger = try? PropertyListDecoder().decode(DeviceNameLedger.self, from: data) {
            // Migrate only a previously linked address, never guess by order,
            // number of devices, discovery name or a matching network prefix.
            let automatic = entries(), custom = entries(manual: true)
            for host in allowed {
                guard let id = ledger.addresses[host], id.hasPrefix("host:"),
                      let raw = automatic[id], let kind = PCDeviceKind(rawValue: raw) else { continue }
                let choice = custom[id].flatMap(PCDeviceLook.init(asset:))
                result[host] = choice?.kind.platform == kind.platform ? choice : PCDeviceLook(kind)
            }
        }
        if let change, allowed.contains(change.host) {
            result[change.host] = change.look?.kind.platform == nil ? nil : change.look
        }
        let next = result.mapValues(\.asset)
        // An empty map is a tombstone. Forgetting and then pairing at the
        // same address must not resurrect the old device during migration.
        if assets != next && (stored != nil || !allowed.isEmpty || change != nil) {
            defaults.set(next, forKey: Self.pairedKey)
        }
        return result
    }

    public func clear() {
        defaults.removeObject(forKey: Self.key)
        defaults.set([String: String](), forKey: Self.pairedKey)
    }
}

/// Only the illustrations supplied in the Handy design package can be selected.
/// The filename is derived locally. It never appears in an authentication packet.
public struct PCDeviceLook: Equatable, Sendable {
    public enum Finish: String, Sendable {
        case iron
        case silver
        case steel
        case graphite
        case cream
        case sky
        case midnight
        case mint
        case blush
        case blue
        case orange
        case butter
        case violet
        case rose
        case citron
        case pink
        case indigo
    }

    public let kind: PCDeviceKind
    public let finish: Finish
    public var asset: String {
        let suffix = finish == kind.finishes.first ? "" : "--" + finish.rawValue
        return kind.rawValue + suffix
    }

    public init(_ kind: PCDeviceKind, finish: Finish? = nil) {
        self.kind = kind
        if let finish, kind.finishes.contains(finish) { self.finish = finish }
        else { self.finish = kind.finishes[0] }
    }

    init?(asset: String) {
        let parts = asset.components(separatedBy: "--")
        guard let kind = PCDeviceKind(rawValue: parts[0]) else { return nil }
        if parts.count == 1 { self.init(kind) }
        else if parts.count == 2, let color = kind.finishes.dropFirst().first(where: { $0.rawValue == parts[1] }) {
            self.init(kind, finish: color)
        } else { return nil }
    }
}

extension PCDeviceLook.Finish {
    public var title: String {
        switch self {
        case .iron: return "曜石黑"
        case .silver: return "银色"
        case .steel: return "雾蓝灰"
        case .graphite: return "深空黑色"
        case .cream: return "星光色"
        case .sky: return "天蓝色"
        case .midnight: return "午夜色"
        case .mint: return "绿色"
        case .blush: return "粉色"
        case .blue: return "蓝色"
        case .orange: return "橙色"
        case .butter: return "黄色"
        case .violet: return "紫色"
        case .rose: return "玫瑰金色"
        case .citron: return "柑橘黄色"
        case .pink: return "桃粉色"
        case .indigo: return "靛蓝色"
        }
    }
}

extension PCDeviceKind {
    public var finishes: [PCDeviceLook.Finish] {
        switch self {
        case .pc, .tower, .winpad: return [.iron, .silver]
        case .laptop: return [.steel, .silver, .iron]
        case .aio: return [.silver, .steel]
        case .convertible: return [.steel, .iron]
        case .winmini: return [.iron, .steel]
        case .server, .pro, .iphone: return [.graphite, .silver]
        case .mac, .macstudio, .macpro, .mini: return [.silver]
        case .imac: return [.mint, .blue, .blush, .orange, .butter, .violet, .silver]
        case .imacpro: return [.graphite]
        case .book: return [.rose, .silver, .graphite]
        case .air: return [.sky, .cream, .midnight, .silver]
        case .neo: return [.citron, .pink, .indigo, .silver]
        case .fold: return [.midnight, .cream, .silver]
        case .android, .droidpad: return [.steel, .silver]
        case .harmony: return [.cream, .iron]
        case .ipad: return [.silver, .midnight]
        case .matepad: return [.cream, .graphite]
        }
    }
}

/// A malformed optional illustration code must never block a valid session.
struct PCDeviceHint: Decodable {
    let kind: PCDeviceKind?
    init(from decoder: Decoder) throws {
        let value = try? decoder.singleValueContainer().decode(String.self)
        kind = value.flatMap(PCDeviceKind.init(rawValue:))
    }
}
