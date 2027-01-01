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
    var systemOverlay = false {
        didSet { if systemOverlay != oldValue { reset() } }
    }
    private var deadline: TimeInterval?
    private var earliest: TimeInterval?

    init(_ limit: PCRefreshLimit) { self.limit = limit }

    /// Only the explicit 30 fps limit can defer conversion. Reuse the same
    /// absolute boundary as display delivery, regardless of callback cost.
    var videoConversionDeadline: TimeInterval? { !systemOverlay && limit == .thirty ? earliest : nil }

    func wait(at now: TimeInterval) -> TimeInterval {
        guard let earliest, now.isFinite else { return 0 }
        return max(0, earliest - now)
    }

    mutating func delivered(at now: TimeInterval) {
        guard now.isFinite else { return }
        // Keep one latest complete picture at up to 8 Hz while covered. Do
        // not defer colour conversion to this slower clock: uncovering must
        // be able to drain the buffer immediately, even on a static desktop.
        if systemOverlay {
            earliest = now + 1.0 / 8
            return
        }
        guard limit != .automatic else { return }
        let interval = 1 / Double(limit.rawValue)
        // Charge each callback to its nominal slot. Recover a small late wake
        // across several slots without trying to catch up after a full stall.
        let next: TimeInterval
        if let prior = deadline, abs(now - prior) < interval {
            next = max(prior, now - interval / 2) + interval
        } else {
            next = now + interval
        }
        deadline = next
        // A packet may use up to 4 ms of the next slot. The timer and a new
        // packet use the same boundary. Early arrivals never advance the clock.
        earliest = max(next - 0.004, now + interval * 2 / 3)
    }

    mutating func reset() { deadline = nil; earliest = nil }
}
