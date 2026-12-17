#if os(macOS)
import AppKit
import OfficeDisplayCore

/// Cache the local TLS identity only within this unlocked session.
/// Remote grants are loaded independently when each listener is opened.
@MainActor
final class MacHostAccess {
    static let shared = MacHostAccess(
        read: { try Devices.receiverIdentity(quiet: false) },
        save: { try Devices.add("host-tls", $0) },
        automaticRead: { try Devices.receiverIdentity(quiet: true) },
        automaticSave: { try Devices.add("host-tls", $0, quiet: true) }
    )
    static let screenLocked = Notification.Name("com.apple.screenIsLocked")

    private let read: () throws -> Data?
    private let save: (Data) throws -> Void
    private let automaticRead: () throws -> Data?
    private let automaticSave: (Data) throws -> Void
    private var cached: MacHostIdentity?
    private var generation = UUID()
    private var observers: [(NotificationCenter, NSObjectProtocol)] = []

    init(read: @escaping () throws -> Data?, save: @escaping (Data) throws -> Void,
         automaticRead: (() throws -> Data?)? = nil, automaticSave: ((Data) throws -> Void)? = nil,
         workspace: NotificationCenter = NSWorkspace.shared.notificationCenter,
         locks: NotificationCenter = DistributedNotificationCenter.default(),
         application: NotificationCenter = .default) {
        self.read = read
        self.save = save
        self.automaticRead = automaticRead ?? read
        self.automaticSave = automaticSave ?? save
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

    func identity(automatic: Bool = false) throws -> MacHostIdentity {
        if let cached { return cached }
        // A system dialog can run a nested event loop. Never reinstate a
        // credential if a lock or user switch interrupted that request.
        let request = generation
        let identity: MacHostIdentity
        if let bytes = try (automatic ? automaticRead : read)() {
            identity = try JSONDecoder().decode(MacHostIdentity.self, from: bytes)
        } else {
            guard request == generation else { throw Devices.Failure.keychain }
            identity = try MacHostIdentity()
            try (automatic ? automaticSave : save)(JSONEncoder().encode(identity))
        }
        guard request == generation else { throw Devices.Failure.keychain }
        cached = identity
        return identity
    }
}
#endif
