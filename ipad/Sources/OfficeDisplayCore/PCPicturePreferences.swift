import Foundation

/// A ceiling on this controller's image deliveries, never a monitor mode.
public enum PCRefreshLimit: Int, CaseIterable, Codable, Sendable {
    case automatic = 0, thirty = 30, sixty = 60
}

/// The UI must never derive a permission from a saved picture preference.
/// Only a verified pairing can select a record. No address or name is used.
public struct PCPicturePreference: Codable, Equatable, Sendable {
    public var strategy: PCStrategy?
    public var resolution: PCDisplayResolution
    public var refresh: PCRefreshLimit

    public init(strategy: PCStrategy? = nil, resolution: PCDisplayResolution = .original,
                refresh: PCRefreshLimit = .automatic) {
        self.strategy = strategy
        self.resolution = resolution
        self.refresh = refresh
    }

    private static func key(_ pin: String) -> String? {
        PCDeviceArtwork.Identity.host(pin).key.map { "Handy.picture.v1." + $0 }
    }

    public static func load(_ pin: String, from defaults: UserDefaults) -> Self {
        guard let name = key(pin), let data = defaults.data(forKey: name), data.count <= 512,
              let value = try? JSONDecoder().decode(Self.self, from: data) else { return Self() }
        return value
    }

    @discardableResult
    public func save(_ pin: String, in defaults: UserDefaults) -> Bool {
        guard let name = Self.key(pin) else { return false }
        if self == Self() {
            defaults.removeObject(forKey: name)
        } else {
            guard let data = try? JSONEncoder().encode(self) else { return false }
            defaults.set(data, forKey: name)
        }
        return true
    }
}

/// Coalesce complete pictures until the next presentation slot. The deadline
/// tracks the nominal clock rather than accumulating the timer's small errors.
/// After a gap there is no catch-up burst or delay before the first image.
struct PCPictureClock {
    let limit: PCRefreshLimit
    private var deadline: TimeInterval?

    init(_ limit: PCRefreshLimit) { self.limit = limit }

    func wait(at now: TimeInterval) -> TimeInterval {
        guard let deadline, now.isFinite else { return 0 }
        return max(0, deadline - now)
    }

    mutating func delivered(at now: TimeInterval) {
        guard limit != .automatic, now.isFinite else { return }
        let period = 1 / Double(limit.rawValue)
        let base = deadline.flatMap { abs(now - $0) < 0.002 ? $0 : nil } ?? now
        deadline = base + period
    }

    mutating func reset() { deadline = nil }
}
