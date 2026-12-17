#if os(macOS)
import AppKit
import OfficeDisplayCore

/// The listener still creates a fresh approval state on each start. Only
/// its local TLS identity is reusable within the current unlocked session.
@MainActor
final class MacHostAccess {
    static let shared = MacHostAccess(
        read: { try Devices.read("host-tls") },
        save: { try Devices.add("host-tls", $0) }
    )
    static let screenLocked = Notification.Name("com.apple.screenIsLocked")

    private let read: () throws -> Data?
    private let save: (Data) throws -> Void
    private var cached: MacHostIdentity?
    private var generation = UUID()
    private var observers: [(NotificationCenter, NSObjectProtocol)] = []

    init(read: @escaping () throws -> Data?, save: @escaping (Data) throws -> Void,
         workspace: NotificationCenter = NSWorkspace.shared.notificationCenter,
         locks: NotificationCenter = DistributedNotificationCenter.default(),
         application: NotificationCenter = .default) {
        self.read = read
        self.save = save
        for (center, name) in [(workspace, NSWorkspace.willSleepNotification),
                               (workspace, NSWorkspace.screensDidSleepNotification),
                               (workspace, NSWorkspace.sessionDidResignActiveNotification),
                               (locks, Self.screenLocked),
                               (application, NSApplication.willTerminateNotification)] {
            let token = center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated { self?.clear() }
            }
            observers.append((center, token))
        }
    }

    deinit {
        for (center, token) in observers { center.removeObserver(token) }
    }

    func clear() {
        generation = UUID()
        cached = nil
    }

    func identity() throws -> MacHostIdentity {
        if let cached { return cached }
        // A system dialog can run a nested event loop. Never reinstate a
        // credential if a lock or user switch interrupted that request.
        let request = generation
        let identity: MacHostIdentity
        if let bytes = try read() {
            identity = try JSONDecoder().decode(MacHostIdentity.self, from: bytes)
        } else {
            guard request == generation else { throw Devices.Failure.keychain }
            identity = try MacHostIdentity()
            try save(JSONEncoder().encode(identity))
        }
        guard request == generation else { throw Devices.Failure.keychain }
        cached = identity
        return identity
    }
}
#endif
