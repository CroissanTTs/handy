import AppKit
import CryptoKit

/// A hidden, in-process window for the same focus checks as the production client.
private final class ProbeWindow: NSWindow {
    override var isKeyWindow: Bool { true }
}
import Foundation
import OfficeDisplayCore

/// In-memory stand-in for the user's normal Keychain. The temporary route must never consult it.
private enum MemoryStore: ClientDeviceStore {
    static var reads = 0, pinReads = 0, writes = 0
    static var lastHost: String?
    static var saved: String? = String(repeating: "0", count: 64)
    static var hasKey = true
    static var key = Curve25519.Signing.PrivateKey()
    static func read(_ account: String) -> Data? { reads += 1; return hasKey ? key.rawRepresentation : nil }
    static func identity() -> Curve25519.Signing.PrivateKey { reads += 1; return key }
    static func pin(_ address: String) -> String? {
        lastHost = address
        reads += 1
        pinReads += 1
        return saved
    }
    static func remember(_ address: String, fingerprint: String) throws {
        if let saved, saved != fingerprint { throw Devices.Failure.changed }
        lastHost = address
        saved = fingerprint
        writes += 1
    }
    static func forget(_ address: String) { saved = nil; writes += 1 }
}

@MainActor
@main
struct MacConnectionCheck {
    struct Failure: Error { let reason: String }

    static func require(_ condition: Bool, _ reason: String) throws {
        if !condition { throw Failure(reason: reason) }
    }

    // This process runs in a temporary directory with a synthetic, paired receiver.
    static func exerciseLocalFiles(_ model: FileBrowserModel, batch: Bool = false) async throws {
        func idle() async throws { try await waitFor { !model.busy } }
        func open(root: String? = nil, name: String = "") async throws {
            guard let row = model.entries.first(where: { root != nil ? $0.root?.root == root : $0.name == name }) else {
                throw Failure(reason: "Missing synthetic file row")
            }
            model.open(row)
            try await idle()
            try require(!model.hasError && model.device, "Cannot open approved location")
        }
        try require(!model.hasError && !model.legacy && model.device && !model.canUpload &&
                    model.entries.contains { $0.root?.writable == true } == batch, "Initial saved file permission")
        try await open(root: "V")
        try await open(name: "项目")
        let upload = URL(fileURLWithPath: "upload.bin")
        guard let sample = model.entries.first(where: { $0.name == "样本.bin" }) else {
            throw Failure(reason: "Missing synthetic download")
        }
        let output = URL(fileURLWithPath: "received", isDirectory: true)
        if batch {
            model.beginSelection()
            model.toggleFile(sample)
            model.goUp()
            try await idle()
            guard let other = model.entries.first(where: { $0.name == sample.name }),
                  let changed = model.entries.first(where: { $0.name == "changed.bin" }) else {
                throw Failure(reason: "Missing second folder")
            }
            model.toggleFile(other)
            try require(model.selection.items.count == 2, "Cross-folder selection lost")
            model.downloadSelected(model.selection.items, to: output)
            try await idle()
            try require(!model.hasError && model.report?.completed == 2 &&
                        model.report?.rows.last?.outcome == .saved("样本 (1).bin"), "Collision replaced a download")
            model.transfer(selected: output, download: changed)
            try await idle()
            try require(model.hasError && model.status.contains("文件已改变") && !model.busy,
                        "Changed file size went unnoticed")

            try await open(name: "项目")
            try require(model.canUpload, "Write permission lost")
            model.upload([upload, URL(fileURLWithPath: "other/upload.bin")])
            try await idle()
            try require(model.report?.completed == 2 && model.report?.rows.last?.outcome == .saved("upload (1).bin"),
                        "Lost the Windows batch receipts")
        } else {
            model.transfer(selected: upload, download: nil)
            try require(!model.busy && !model.canUpload, "Read-only upload attempted")
            model.transfer(selected: output, download: sample)
            try await idle()
            let bytes = try Data(contentsOf: output.appendingPathComponent(sample.name))
            try require(!model.hasError && bytes == Data("read-me".utf8), "Download failed")

            model.refreshPermissions()
            try await idle()
            try require(!model.hasError && model.device && model.location == nil && !model.canUpload,
                        "Host-side change did not return to the root chooser")
            try await open(root: "R")
            try require(!model.canUpload, "Read-only volume offered upload")
            model.goUp()
            try await idle()
            try await open(root: "V")
            try await open(name: "项目")
            try require(model.canUpload, "Missing local write permission")
            model.transfer(selected: upload, download: nil)
            try await idle()
        }
        try require(model.hasError && model.status.contains("已校验并保存") && model.entries.isEmpty &&
                    !model.canUpload && !model.offerLegacy, "Withdrawal lost the receipt or retained access")
        model.refreshPermissions()
        try await idle()
        try require(!model.hasError && !model.device && model.entries.map(\.name) == ["example.txt"],
                    "Explicit refresh did not recover transfer access")
    }

    static func exerciseWithdrawal(_ model: FileBrowserModel) async throws {
        guard model.device, let root = model.entries.first(where: { $0.root?.root == "transfer" }) else {
            throw Failure(reason: "No transfer root under the initial device grant")
        }
        model.open(root)
        try await waitFor { !model.busy }
        try require(model.canUpload && model.device, "No initial write access")
        model.upload(["upload.bin", "second.bin", "third.bin"].map { URL(fileURLWithPath: $0) })
        try await waitFor { !model.busy }
        try require(model.hasError && !model.canUpload && !model.offerLegacy && model.entries.isEmpty &&
                    model.location == nil && model.report?.rows.map(\.outcome) ==
                        [.saved("upload.bin"), .failed, .notStarted], "Narrower grant did not stop the batch")
        model.refreshPermissions()
        try await waitFor { !model.busy }
        try require(!model.hasError && !model.device && model.report?.completed == 1 &&
                    model.entries.map(\.name).sorted() == ["example.txt", "upload.bin"],
                    "Manual refresh retried a file or lost the receipt")
    }

    static func waitFor(seconds: TimeInterval = 15, _ condition: () -> Bool) async throws {
        let deadline = ProcessInfo.processInfo.systemUptime + seconds
        while !condition() {
            try require(ProcessInfo.processInfo.systemUptime < deadline, "Stage did not complete")
            try await Task.sleep(nanoseconds: 10_000_000)
        }
    }

    // Only stage names and error types are safe to print, never arbitrary error descriptions.
    private static var stage = "setup"

    static func main() async {
        do { try await check() }
        catch {
            print("Connection check failed", (error as? Failure)?.reason ?? "\(stage) (\(type(of: error)))")
            exit(1)
        }
    }

    private static func checkShortcuts(_ preferences: UserDefaults) throws {
        func launch() -> Remote { Remote(store: MemoryStore.self, preferences: preferences) }
        try require(launch().address.isEmpty, "New install picked an unknown destination")
        preferences.set(["bad:invalid", "DESK.invalid:47993", "desk.invalid", "other.invalid"], forKey: "devices")
        preferences.set("bad:invalid", forKey: "preferredHost")
        let model = launch()
        try require(model.devices == ["desk.invalid", "other.invalid"] && model.address == "desk.invalid",
                    "Existing list did not migrate")
        model.address = "invalid:42"
        model.togglePreferredHost()
        try require(model.preferredHost == nil, "Invalid port became a shortcut")
        model.address = " [::1]:47993 "
        model.togglePreferredHost()
        let next = launch()
        try require(next.address == "::1" && next.isPreferred && !next.isListed && !next.preferDirect,
                    "Pinned address changed trust or routing")
        next.togglePreferredHost()
        try require(launch().address == "desk.invalid", "Removing shortcut lost paired device")
        next.address = "other.invalid"
        next.togglePreferredHost()
        let pinned = launch()
        try require(pinned.address == "other.invalid" && pinned.isPreferred && pinned.isListed &&
                    !pinned.busy && pinned.diagnostics.isEmpty && MemoryStore.reads == 0 && MemoryStore.writes == 0,
                    "Opening app or editing shortcuts accessed credentials")
        pinned.forget()
        // Removing the picture preference checks the old pin and any remaining aliases.
        let removalReads = MemoryStore.reads
        try require(removalReads == 2 && MemoryStore.pinReads == removalReads && MemoryStore.writes == 1,
                    "Removal must check both bindings without reading or creating the signing key")
        let remaining = launch()
        try require(remaining.address == "desk.invalid" && remaining.preferredHost == nil &&
                    remaining.devices == ["desk.invalid"], "Forgotten destination returned")
        remaining.connect()
        try require(!remaining.busy && remaining.status.contains("重新请求授权") &&
                    MemoryStore.reads == removalReads + 1 && MemoryStore.pinReads == removalReads + 1 &&
                    MemoryStore.writes == 1,
                    "Missing pin triggered pairing or key creation")
        MemoryStore.saved = String(repeating: "0", count: 64)
        MemoryStore.hasKey = false
        remaining.connect()
        try require(!remaining.busy && remaining.status.contains("本机身份") &&
                    MemoryStore.reads == removalReads + 3 && MemoryStore.pinReads == removalReads + 2 &&
                    MemoryStore.writes == 1,
                    "Missing identity was replaced on connect")
        remaining.forget()
        try require(launch().address.isEmpty, "Last forgotten device returned")
        let saved = String(repeating: "7", count: 64)
        MemoryStore.saved = saved
        let reads = MemoryStore.reads, writes = MemoryStore.writes
        guard let invite = PCInvitation(host: "demo.invalid", fingerprint: String(repeating: "8", count: 64))
        else { throw Failure(reason: "Missing synthetic invitation") }
        remaining.useInvitation(invite)
        try require(remaining.address == "demo.invalid" && !remaining.busy && remaining.invitation != nil &&
                    MemoryStore.reads == reads && launch().address.isEmpty,
                    "Previewing an invite read credentials or persisted an unpaired destination")
        remaining.connect(renew: true)
        remaining.connect(files: true)
        try require(!remaining.busy && remaining.fileTarget == nil && remaining.status.contains("二维码") &&
                    MemoryStore.saved == saved && MemoryStore.writes == writes && MemoryStore.reads == reads + 2,
                    "A different QR certificate was allowed to override a binding")
        remaining.address = "new.invalid"
        try require(remaining.invitation == nil, "Changed host retained QR constraint")
        remaining.useNearby("not-a-numeric-peer.invalid")
        try require(remaining.address == "new.invalid", "Unresolved discovery result was accepted")
        remaining.useNearby("fd00:1234::a")
        try require(remaining.address == "fd00:1234::a" && !remaining.busy && launch().address.isEmpty &&
                    MemoryStore.reads == reads + 2, "Selecting discovery result read identity or started a connection")
        remaining.useInvitation(invite)
        remaining.connectGuest(.view)
        try require(!remaining.busy && !remaining.isGuest && remaining.status.contains("二维码") &&
                    remaining.invitation?.host == invite.host && MemoryStore.writes == writes,
                    "A temporary invitation bypassed a QR binding")
        remaining.disconnect()
        MemoryStore.saved = nil
        MemoryStore.hasKey = true
        try require(remaining.invitation == nil, "Cancelled invite stayed active")
        print("Verified shortcuts, invitations, migration, removal and missing credentials")
    }

    private static func checkSelectedVisit(_ scenario: String, _ invited: Remote) async throws {
        try require(invited.canSelectVisit && !invited.busy, "Stored target not eligible for selection")
        let originalMode = invited.mode
        let fileCase = ["files", "expired", "revoked", "stopped", "changed_files", "legacy_files"].contains(scenario)
        let controls = scenario.hasPrefix("control") || scenario.hasPrefix("live_")
        let role: Remote.GuestScope = fileCase ? .files : (controls ? .control : .view)
        let reject = ["changed", "changed_files", "legacy", "legacy_files", "ordinary", "wrong_pin"].contains(scenario)
        let pin = MemoryStore.saved
        let key = MemoryStore.key
        defer {
            MemoryStore.key = key
            MemoryStore.saved = pin
            MemoryStore.hasKey = true
        }
        if scenario == "missing" { MemoryStore.hasKey = false }
        if scenario == "wrong_pin" { MemoryStore.saved = String(repeating: "0", count: 64) }
        if scenario.hasPrefix("changed") { MemoryStore.key = Curve25519.Signing.PrivateKey() }
        invited.connectGuest(role, selected: true)
        if scenario == "missing" {
            try require(!invited.busy && invited.fileTarget == nil && invited.code == nil &&
                        invited.status.contains("原配对"), "Missing key became an invitation")
        } else if fileCase {
            guard let model = invited.fileTarget?.model else { throw Failure(reason: "Missing selected file page") }
            try require(!invited.busy && !invited.canSelectVisit && invited.code == nil, "File-only opened a desktop")
            model.load(0)
            try await waitFor { !model.busy }
            if !reject {
                try require(!model.hasError && !model.writable && !model.canUpload &&
                            model.entries.map(\.name) == ["visit.txt"], "Selected file scope changed")
                model.beginSelection()
                model.togglePage()
                let token = model.pickerToken
                try Data().write(to: URL(fileURLWithPath: "switch-regular"))
                try await waitFor { FileManager.default.fileExists(atPath: "session-closed") }
                model.load(0)
                try await waitFor { !model.busy }
                try require(model.pickerToken != token, "Old picker survived a rejected visit")
                if scenario == "stopped" {
                    try require(model.status.contains("中断"), "Transport loss was mistaken for revocation")
                }
            }
            try require(model.hasError && model.visitEnded && !model.selecting && model.entries.isEmpty &&
                        model.location == nil && !model.canUpload && !model.offerLegacy,
                        "Selected visit retained a file grant after rejection")
            model.load(0)
            try require(!model.busy, "Expired invitation attempted a further operation")
            invited.fileTarget = nil
        } else {
            try await waitFor { invited.ready || !invited.busy || invited.code != nil }
            if reject {
                try require(!invited.busy && !invited.ready && invited.frame == nil &&
                            invited.code == nil && invited.pending == nil, "Rejected selection opened a second path")
            } else {
                try require(invited.ready && invited.frame != nil && invited.visit == .selected &&
                            !invited.savesBinding && !invited.canSelectVisit && invited.sessionDevice == nil &&
                            invited.features?.splitDesktop == true && invited.canInput == (role == .control) &&
                            invited.canOpenFiles == ["control_files", "control_extra"].contains(scenario) &&
                            !invited.canExchangeClipboard && !invited.canReadClipboardText,
                            "Unexpected selected desktop grant")
                if scenario == "control_files" {
                    invited.openFiles()
                    guard let model = invited.fileTarget?.model else { throw Failure(reason: "Missing selected files") }
                    model.load(0)
                    try await waitFor { !model.busy }
                    try require(!model.hasError && !model.writable && model.entries.map(\.name) == ["visit.txt"],
                                "Selected control lost its own file scope")
                    invited.fileTarget = nil
                    // Closing the file page resumes a paused display. A fresh
                    // frame, not the sheet dismissal, enables remote input.
                    try await waitFor { invited.canInput && invited.frame != nil }
                }
                invited.input(.text("SYNTHETIC-VISIT"))
                try Data().write(to: URL(fileURLWithPath: "input-attempt"))
                try await waitFor { FileManager.default.fileExists(atPath: "session-closed") }
                if scenario.hasPrefix("live_") {
                    try await waitFor { !invited.busy }
                    try require(!invited.canInput && !invited.ready && invited.frame == nil &&
                                !invited.canOpenFiles && invited.code == nil && invited.recovery == nil,
                                "Closed visit left controls or started a reconnect")
                }
                if scenario == "view" {
                    let steps = invited.diagnostics.map(\.step)
                    try require(steps.contains(.identity) && !steps.contains(.temporaryIdentity),
                                "Selected access reported creating a one-time key")
                }
            }
        }
        invited.disconnect()
        try require(invited.mode == originalMode && !invited.busy && !invited.isGuest && !invited.canInput &&
                    invited.fileTarget == nil && invited.code == nil, "Selected visit leaked into the next target")
    }

    // Both visit types start with the same ordinary pairing. Opening the
    // file page after a receiver restart must never use an ordinary grant.
    private static func checkSavedHostVisit(_ remote: Remote, preferences: UserDefaults,
                                            selected: String? = nil) async throws {
        let address = "127.0.0.1"
        MemoryStore.saved = nil
        remote.address = address
        remote.mode = .view
        remote.connect()
        try await waitFor { remote.code != nil || !remote.busy }
        guard let code = remote.code else { throw Failure(reason: "Missing initial review") }
        try code.write(to: URL(fileURLWithPath: "synthetic-check"), atomically: true, encoding: .utf8)
        try await waitFor { remote.ready && remote.frame != nil }
        guard let pin = MemoryStore.saved, MemoryStore.writes == 1 else {
            throw Failure(reason: "No saved binding")
        }
        remote.disconnect()
        let prior = preferences.stringArray(forKey: "devices")
        let file = URL(fileURLWithPath: "selected-port")
        try "ready".write(to: URL(fileURLWithPath: "select"), atomically: true, encoding: .utf8)
        try await waitFor { FileManager.default.fileExists(atPath: file.path) }
        guard let port = UInt16(try String(contentsOf: file, encoding: .utf8)), port != 0 else {
            throw Failure(reason: "Invalid loopback port")
        }
        let invited = Remote(store: MemoryStore.self, preferences: preferences, port: port)
        defer { invited.disconnect() }
        invited.controllerWindow = remote.controllerWindow
        invited.address = address
        if let selected {
            try await checkSelectedVisit(selected, invited)
            try require(MemoryStore.writes == 1 && MemoryStore.saved == pin &&
                        prior == preferences.stringArray(forKey: "devices"), "Selection changed saved trust or recents")
            return
        }
        let keyReads = MemoryStore.reads - MemoryStore.pinReads
        let pinReads = MemoryStore.pinReads
        invited.connectGuest(.files)
        try await waitFor { invited.code != nil || !invited.busy }
        guard let review = invited.code, invited.isGuest, !invited.savesBinding, invited.fileTarget == nil else {
            throw Failure(reason: "A visit to a saved host used an ordinary file grant")
        }
        try review.write(to: URL(fileURLWithPath: "guest-check"), atomically: true, encoding: .utf8)
        try await waitFor { !invited.busy }
        guard let model = invited.fileTarget?.model else { throw Failure(reason: "Missing guest file page") }
        model.load(0)
        try await waitFor { !model.busy }
        try require(!model.hasError && !model.writable && !model.canUpload &&
                    model.entries.map(\.name) == ["visit.txt"], "No isolated read-only file listing")
        model.beginSelection()
        model.togglePage()
        try Data().write(to: URL(fileURLWithPath: "switch-regular"))
        try await waitFor { FileManager.default.fileExists(atPath: "session-closed") }
        model.load(0)
        try await waitFor { !model.busy }
        try require(model.hasError && model.entries.isEmpty && model.location == nil && !model.selecting &&
                    !model.offerLegacy && !model.canUpload && model.status.contains("临时"),
                    "Expired visit retained its folder or offered an ordinary retry")
        model.load(0)
        try require(!model.busy && model.visitEnded, "Expired page requested a new grant")
        try require(MemoryStore.pinReads > pinReads && MemoryStore.reads - MemoryStore.pinReads == keyReads,
                    "A temporary file operation used the ordinary identity or skipped the saved certificate")
        invited.fileTarget = nil
        invited.disconnect()
        try require(MemoryStore.writes == 1 && MemoryStore.saved == pin && prior == preferences.stringArray(forKey: "devices"),
                    "Invitation changed a saved device")
    }

    private static func checkRead(_ channel: PCClipboard, remote: Remote, permanent: Bool) async throws {
        let allowed = ProcessInfo.processInfo.environment["HANDY_PC_RC26_FIXTURE"] == "1"
        try require(remote.canReadClipboardText == allowed, "Incorrect editor read availability")
        guard allowed else {
            do {
                _ = try await channel.fetchText()
                throw Failure(reason: "Legacy Windows must not receive a clipboard read")
            } catch PCClipboardError.unsupported {}
            return
        }
        // RC 26 advertises get_text but its temporary receiver refuses it.
        // Verify the refusal, no get fallback, and a still-usable desktop.
        if !permanent && ProcessInfo.processInfo.environment["HANDY_PC_RC27_FIXTURE"] != "1" {
            do {
                _ = try await channel.fetchText()
                throw Failure(reason: "Recheck the pinned RC 26 guest limitation")
            } catch PCClipboardError.disconnected {}
            try require(remote.ready && remote.canInput, "Refused editor read closed the desktop")
            try await channel.send(PCClipboardValue(text: "GUEST-WRITE"))
            return
        }
        let received = try await channel.fetchText()
        try require(received == "LOOPBACK", "Did not read the in-memory Windows clipboard")
        do {
            _ = try await channel.fetchText()
            throw Failure(reason: "Accepted text mixed with a file selection")
        } catch PCClipboardError.content {}
        do {
            _ = try await channel.fetchText()
            throw Failure(reason: "Read survived authorization withdrawal")
        } catch PCClipboardError.denied {}
        if !permanent {
            try require(remote.ready && remote.canInput, "Editor read closed the temporary desktop")
            try await channel.send(PCClipboardValue(text: "GUEST-WRITE"))
        }
    }

    private static func checkReadAfterSwitch(_ channel: PCClipboard, remote: Remote) async throws {
        let delayed = Task { @MainActor in try await channel.fetchText() }
        defer { delayed.cancel() }
        try await waitFor(seconds: 4) { FileManager.default.fileExists(atPath: "clipboard-reply-ready") }
        remote.selectPage(false)
        try require(remote.isParked && !remote.canExchangeClipboard && !remote.canReadClipboardText &&
                    remote.actionToken == nil, "Inactive tab retained a clipboard grant")
        try Data().write(to: URL(fileURLWithPath: "clipboard-other-tab"))
        do {
            _ = try await delayed.value
            throw Failure(reason: "Late text crossed the active tab boundary")
        } catch PCClipboardError.denied {}
        remote.selectPage(true)
        try await waitFor { remote.canInput && remote.frame != nil }
        try require(remote.canReadClipboardText && remote.actionToken == nil,
                    "Returning to a desktop revived an old editor")
    }

    private static func checkGuest(_ test: String, remote: Remote, preferences: UserDefaults,
                                   prior: [String]) async throws {
        let role: Remote.GuestScope
        switch test {
        case "guest_view": role = .view
        case "guest_control", "guest_clipboard": role = .control
        case "guest_saved_host": return try await checkSavedHostVisit(remote, preferences: preferences)
        case "guest_files": role = .files
        default: throw Failure(reason: "Unknown guest case")
        }
        let before = remote.mode
        MemoryStore.saved = nil
        remote.address = "127.0.0.1"
        remote.autoReconnect = true
        remote.connectGuest(role)
        try await waitFor { !remote.busy || remote.code != nil }
        guard let code = remote.code, remote.isGuest, !remote.isTemporary,
              !remote.ready, remote.fileTarget == nil, !remote.canInput else {
            throw Failure(reason: "Missing one-time guest review")
        }
        try code.write(to: URL(fileURLWithPath: "synthetic-check"), atomically: true, encoding: .utf8)
        try await waitFor { !remote.busy || remote.ready }
        try require(remote.pending == nil && remote.code == nil, "Guest required another local approval")
        if role == .files {
            guard let model = remote.fileTarget?.model else { throw Failure(reason: "Missing guest files") }
            try require(!remote.busy && !remote.ready && remote.frame == nil, "Files opened the desktop")
            for _ in 0..<2 {
                model.load(0)
                try await waitFor { !model.busy }
                try require(!model.hasError && !model.canUpload && !model.writable, "Read-only guest scope changed")
            }
            remote.fileTarget = nil
        } else {
            try require(remote.ready && remote.isGuest && remote.frame != nil && remote.features?.splitDesktop == true,
                        "Guest desktop failed to start")
            let includesClipboard = test == "guest_clipboard"
            try require(remote.canInput == (role == .control) && remote.canOpenFiles == includesClipboard &&
                        remote.canExchangeClipboard == includesClipboard &&
                        remote.canReadClipboardText == (includesClipboard &&
                            ProcessInfo.processInfo.environment["HANDY_PC_RC26_FIXTURE"] == "1") &&
                        remote.sessionDevice == nil,
                        "Guest inherited a different grant")
            if includesClipboard {
                guard let token = remote.beginActions() else { throw Failure(reason: "Missing guest clipboard") }
                let board = try remote.clipboard(token: token)
                try await checkRead(board, remote: remote, permanent: false)
                remote.endActions(token: token)
            }
            try await Task.sleep(nanoseconds: 120_000_000)
        }
        remote.disconnect()
        try require(remote.mode == before && !remote.busy && !remote.isGuest && !remote.isTemporary &&
                    remote.fileTarget == nil && !remote.ready && !remote.canInput && remote.frame == nil &&
                    !remote.canReadClipboardText && !remote.canExchangeClipboard,
                    "Guest leaked into the next connection")
        try require(MemoryStore.writes == 0 && MemoryStore.saved == nil &&
                    preferences.stringArray(forKey: "devices") == prior && remote.devices == prior,
                    "Guest modified saved trust or recents")
    }

    /// Start with a viewer that retained its original certificate and a Mac
    /// with no durable viewer record, as happens when upgrading from build 54.
    private static func checkSavedReceiver() async throws {
        let suite = "handy.fixture." + UUID().uuidString
        guard let preferences = UserDefaults(suiteName: suite) else { throw Failure(reason: "Missing fixture") }
        defer { preferences.removePersistentDomain(forName: suite) }
        let host = "127.0.0.1"
        preferences.set([host], forKey: "devices")
        let identity = try MacHostIdentity()
        let desktop = SyntheticDesktop(compact: true)
        MemoryStore.saved = identity.fingerprint
        var saved: Data?
        var port: UInt16?, pending: (UUID, String)?
        var reviews = 0, captures = 0, commands = 0
        var dropNextSample = false
        func listen() async throws -> MacReceiver {
            port = nil
            let book = try MacPairings(host: identity.fingerprint, data: saved) { prior, bytes in
                try require(prior == saved, "Old listener overwrote trust")
                saved = bytes
            }
            let server = try MacReceiver(identity: identity, loopback: true, allowInput: true,
                controllerSize: { (128, 64) }, pairings: book, capture: {
                    captures += 1
                    if dropNextSample {
                        dropNextSample = false
                        throw Failure(reason: "Deliberate one-time fixture interruption")
                    }
                    return try desktop.capture()
                }, input: { if $0 != nil { commands += 1 } }, event: { event in
                    switch event {
                    case .listening(let value): port = value
                    case .review(let id, _, let code): pending = (id, code); reviews += 1
                    default: break
                    }
                })
            server.start()
            try await waitFor(seconds: 3) { port != nil }
            return server
        }
        func viewer() throws -> Remote {
            guard let port else { throw Failure(reason: "Missing loopback port") }
            let client = Remote(store: MemoryStore.self, preferences: preferences, port: port)
            try require(client.address == host, "Lost address on reopen")
            return client
        }
        var server = try await listen()
        defer { server.stop() }
        let client = try viewer()
        defer { client.disconnect() }
        client.connect()
        try await waitFor(seconds: 3) { !client.busy }
        try require(client.canRequestPairing && client.certificateChange == nil &&
                    pending == nil && saved == nil && captures == 0 && MemoryStore.writes == 0,
                    "An unknown key must only offer local, explicit renewal")
        MemoryStore.hasKey = false
        client.requestPairingAgain()
        try require(!client.busy && pending == nil && !client.canRequestPairing,
                    "Changed identity was silently accepted")
        MemoryStore.hasKey = true
        client.connect()
        try await waitFor(seconds: 3) { !client.busy }
        client.requestPairingAgain()
        try await waitFor(seconds: 3) { pending != nil && client.code != nil }
        guard let (request, expected) = pending, client.code == expected, !client.ready else {
            throw Failure(reason: "Missing manual check")
        }
        try require(captures == 0 && commands == 0 && !client.canInput, "Control before host approval")
        try server.remember(request)
        pending = nil
        try await waitFor(seconds: 4) { client.ready && client.frame != nil }
        try require(!client.canRequestPairing && client.canInput && MemoryStore.writes == 1, "Renewal failed")
        client.disconnect()
        server.stop()
        server = try await listen()
        let next = try viewer()
        defer { next.disconnect() }
        next.connect()
        try await waitFor(seconds: 4) { next.ready && next.frame != nil }
        try require(next.canInput && next.code == nil && pending == nil && reviews == 1 && commands == 0 &&
                    MemoryStore.writes == 1, "Reopened host prompted an already verified viewer")
        guard let peer = server.pairings?.peers.first else { throw Failure(reason: "Lost device") }
        try server.forget(peer.id)
        try await waitFor(seconds: 6) { !next.busy }
        try require(!next.ready && pending == nil && reviews == 1 && server.pairings?.peers.isEmpty == true &&
                    MemoryStore.writes == 1 && MemoryStore.saved == identity.fingerprint,
                    "Revocation replayed approval or rewrote the pinned host")
        // An ordinary request may be narrowed by the host. The controller
        // must use the verified identity once, without writing a new pairing.
        MemoryStore.saved = nil
        preferences.removeObject(forKey: "devices")
        guard let guestPort = port else { throw Failure(reason: "Missing guest port") }
        for requestGuest in [false, true] {
            let guest = Remote(store: MemoryStore.self, preferences: preferences, port: guestPort)
            guest.address = host
            if requestGuest { guest.connectGuest(.view) } else { guest.connect() }
            try await waitFor(seconds: 3) { pending != nil && guest.code != nil }
            guard let (ticket, check) = pending, check == guest.code else { throw Failure(reason: "Guest review") }
            if requestGuest {
                do {
                    try server.remember(ticket)
                    throw Failure(reason: "Guest persisted")
                } catch MacPairings.Failure.changed {}
            }
            pending = nil
            server.allowTemporarily(ticket, access: .view)
            try await waitFor(seconds: 4) { guest.ready && guest.frame != nil }
            try require(guest.isGuest && !guest.canInput && !guest.savesBinding && guest.pending == nil &&
                        MemoryStore.saved == nil && MemoryStore.writes == 1 && !guest.isListed &&
                        server.pairings?.peers.isEmpty == true, "Temporary scope became permanent")
            guest.disconnect()
            try await waitFor(seconds: 3) { server.temporaryAccess == nil }
        }
        print("Verified host-only approval, reconnect, revocation and temporary requests in both roles")

        let other = Curve25519.Signing.PrivateKey()
        let first = Remote(store: MemoryStore.self, preferences: preferences, port: guestPort)
        first.address = host
        let workspace = ControllerWorkspace(initial: first)
        defer { first.disconnect() }
        first.connect()
        try await waitFor(seconds: 3) { pending != nil && first.code != nil }
        guard let (newID, newCode) = pending, newCode == first.code else { throw Failure(reason: "Pair check") }
        pending = nil
        try server.remember(newID)
        try await waitFor(seconds: 4) { first.ready }
        first.disconnect()
        guard let currentPort = port else { throw Failure(reason: "No loopback listener") }
        var code: String?, otherPin: String?
        let pairing = PCConnection(host: host, port: currentPort, pin: nil, identity: other, mode: .desktop, pair: true) {
            if case .check(let digits) = $0 { code = digits }
            if case .paired(let pin) = $0 { otherPin = pin }
        }
        defer { pairing.stop() }
        try await Task.sleep(nanoseconds: 100_000_000)
        pairing.start()
        try await waitFor(seconds: 3) { pending != nil && code != nil }
        guard let (ownerID, ownerCode) = pending, ownerCode == code else { throw Failure(reason: "Second check") }
        pending = nil
        try server.remember(ownerID)
        try await waitFor(seconds: 3) { otherPin == identity.fingerprint }
        let count = reviews
        let readsBefore = MemoryStore.reads
        let unknown = await first.checkDesktopPresence("other.invalid")
        try require(unknown == .unknown && readsBefore == MemoryStore.reads, "Unbound row touched credentials")
        let idle = await first.checkDesktopPresence(host)
        try require(idle == .idle && reviews == count && !first.busy, "Read-only check changed admission")
        for reconnect in [false, true] {
            var ready = false, ended = false
            let owner = PCConnection(host: host, port: currentPort, pin: otherPin, identity: other,
                                     mode: .desktop, pair: false, validateBinding: { true }) {
                if case .frame = $0 { ready = true }
                if case .closed = $0 { ended = true }
            }
            defer { owner.stop() }
            owner.start()
            try await waitFor(seconds: 3) { ready }
            let active = await first.checkDesktopPresence(host)
            try require(active == .controlled && first.occupancy == nil && !ended, "Probe changed active desktop")
            first.connect()
            try await waitFor(seconds: 3) { !first.busy }
            guard let conflict = first.occupancy, conflict.notice.mayRelease else {
                throw Failure(reason: "No desktop release offered")
            }
            try await waitFor(seconds: 3) { first.occupancy?.checkingOwner == false }
            try require(first.occupancy?.owner == nil && !ended, "Generic name must use anonymous fallback")
            first.address = "other.invalid"
            first.releaseDesktop(conflict.id, reconnect: reconnect)
            try require(!ended && !first.busy && first.occupancy == nil, "Stale offer survived target change")
            first.address = host
            first.connect()
            try await waitFor(seconds: 3) { !first.busy }
            guard let current = first.occupancy else { throw Failure(reason: "No new desktop status") }
            first.releaseDesktop(current.id, reconnect: reconnect)
            try await waitFor(seconds: 4) { ended && (reconnect ? first.ready : !first.busy) }
            try require(first.ready == reconnect && first.occupancy == nil && reviews == count &&
                        server.pairings?.peers.count == 2, "Release renewed or lost a pairing")
            first.disconnect()
        }
        try require(workspace.interruption == nil, "A local disconnect or rejected admission became an interruption")
        first.autoReconnect = false
        first.connect()
        try await waitFor(seconds: 4) { first.ready && first.frame != nil }
        let priorWrites = MemoryStore.writes
        dropNextSample = true
        server.refreshDesktop()
        try await waitFor(seconds: 4) { workspace.interruption != nil && !first.busy }
        guard let foreground = workspace.interruption, foreground.canRetry, foreground.host == host,
              !dropNextSample else { throw Failure(reason: "Missing recoverable foreground alert") }
        workspace.respondToInterruption(foreground.id, retry: true)
        workspace.respondToInterruption(foreground.id, retry: true)
        try await waitFor(seconds: 4) { first.ready && first.frame != nil }
        try require(workspace.interruption == nil && workspace.current.remote === first &&
                    first.canInput && first.code == nil && pending == nil &&
                    MemoryStore.writes == priorWrites && reviews == count, "Retry changed the original pairing")
        workspace.showDevices()
        try require(workspace.current.remote !== first && first.busy, "Could not park the synthetic desktop")
        server.stop()
        try await waitFor(seconds: 4) { workspace.interruption != nil && !first.busy }
        guard let lost = workspace.interruption, lost.canRetry, lost.host == host,
              lost.reason == .transport || lost.reason == .unknown else {
            throw Failure(reason: "Lost the interrupted background desktop")
        }
        let savedPeerPin = MemoryStore.saved
        MemoryStore.saved = nil
        workspace.respondToInterruption(lost.id, retry: true)
        guard let stale = workspace.interruption, stale.reason == .binding, !stale.canRetry,
              !workspace.current.remote.busy, reviews == count else {
            throw Failure(reason: "Retry silently paired a changed or missing binding")
        }
        MemoryStore.saved = savedPeerPin
        workspace.respondToInterruption(lost.id, retry: false)
        try require(workspace.interruption?.id == stale.id, "Old alert dismissed a new alert")
        workspace.respondToInterruption(stale.id, retry: false)
        try require(workspace.interruption == nil, "Dismiss did not consume the alert")
        print("Verified signed release, one-tap retry, interrupted background tab and stale retry protection")
    }

    private static func check() async throws {
        let arguments = CommandLine.arguments
        if arguments.dropFirst() == ["receiver_pairing"] { return try await checkSavedReceiver() }
        guard arguments.count == 3, let port = UInt16(arguments[2]), port != 0 else {
            throw Failure(reason: "Missing test parameters")
        }
        let test = arguments[1]
        let split = test == "permanent" && ProcessInfo.processInfo.environment["HANDY_PC_SPLIT_FIXTURE"] == "1"
        let pattern = ["pattern", "pattern_auto", "pattern_preferred"].contains(test)
        let direct = test.hasSuffix("_preferred") || test == "compare_preference_changed"
        let comparing = test.hasPrefix("compare_")
        let checking = test.hasPrefix("probe_") || comparing
        let suite = "handy.fixture." + UUID().uuidString
        guard let preferences = UserDefaults(suiteName: suite) else { throw Failure(reason: "Missing fixture") }
        defer { preferences.removePersistentDomain(forName: suite) }
        if test == "shortcuts" { try checkShortcuts(preferences); return }
        let filesOnly = ["file_pair", "file_identity_changed", "file_batch", "file_withdrawn"].contains(test)
        let prior = test == "permanent" || filesOnly || test.hasPrefix("guest_") ? ["example.invalid"] : ["example.invalid", "127.0.0.1"]
        preferences.register(defaults: ["devices": prior])
        let remote = Remote(store: MemoryStore.self, preferences: preferences, port: port,
                            limits: .init(approvalSeconds: test == "approval" ? 1 : 10,
                                          firstFrameSeconds: test == "first_frame" ? 1 : 10))
        let application = NSApplication.shared
        application.setActivationPolicy(.prohibited)
        application.finishLaunching()
        let window = ProbeWindow(contentRect: NSRect(x: 0, y: 0, width: 80, height: 80),
                                 styleMask: [.titled], backing: .buffered, defer: false)
        remote.controllerWindow = window
        defer { remote.disconnect(); withExtendedLifetime(window) {} }
        if test.hasPrefix("guest_selected_") {
            try await checkSavedHostVisit(remote, preferences: preferences,
                                          selected: String(test.dropFirst("guest_selected_".count)))
            return
        }
        if test.hasPrefix("guest_") {
            try await checkGuest(test, remote: remote, preferences: preferences, prior: prior)
            return
        }
        let temporary = !filesOnly && !["pin", "pin_port", "pin_preferred", "permanent", "wrong_port"].contains(test)
        if test == "permanent" || filesOnly { MemoryStore.saved = nil }
        let oldBinding = MemoryStore.saved
        switch test {
        case "address": remote.address = "host:wrong"
        case "wrong_port": remote.address = "127.0.0.1:1234"
        case "default_port", "pin_port": remote.address = " 127.0.0.1:47993 "
        default: remote.address = "127.0.0.1"
        }
        if test == "invalid_mode" { remote.mode = .control }
        try require(remote.displayRate == .kbps4096 && remote.strategy == .auto, "Unexpected initial display settings")
        switch test {
        case "success": remote.displayRate = .kbps256
        case "default_port": remote.displayRate = .kbps512
        case "permanent": remote.displayRate = .kbps1024
        case "drop", "pattern_auto": remote.displayRate = .kbps2048
        default: break
        }
        // Preserve the explicit lossless control group alongside the shipping default.
        if pattern && test != "pattern_auto" { remote.strategy = .office }
        try require(!remote.preferDirect, "Path preference persisted")
        remote.preferDirect = direct
        if checking {
            remote.address = "[::1]:47993"
            try require(!remote.preferDirect, "New address inherited a route preference")
            try require(remote.prepareTrial(.hello)?.endpoint == "[::1]:47993", "Ambiguous IPv6 target")
            remote.address = " 127.0.0.1:47993 "
            remote.preferDirect = direct
            guard let trial = remote.prepareTrial(comparing ? .compare : .hello) else {
                throw Failure(reason: "Missing confirmation")
            }
            try require(trial.endpoint == "127.0.0.1:47993" && remote.diagnostics.isEmpty && !remote.busy,
                        "Confirmation changed connection state")
            try require(trial.preference == (direct ? .preferDirect : .system), "Wrong confirmation route")
            if test == "compare_preference_changed" { remote.preferDirect = false }
            else if test.hasSuffix("_changed") { remote.address = "other.invalid" }
            let share = ["compare_hello", "compare_preferred", "compare_tls", "compare_refused", "compare_cancel",
                         "compare_cancel_tls", "compare_after_cert", "compare_before_hello", "probe_hello"].contains(test)
            remote.startTrial(trial, publishLocally: share)
            if comparing { remote.startTrial(trial) } // Duplicate UI action must not open a third connection.
            if test == "compare_cancel" || test == "compare_cancel_tls" || test == "probe_cancel" {
                let stage: PCStep = test == "probe_cancel" ? .connectedTCP : (test == "compare_cancel" ? .checkingTCP : .tcp)
                try await waitFor { remote.diagnostics.last?.step == stage }
                if test == "compare_cancel_tls" {
                    try await waitFor { FileManager.default.fileExists(atPath: "handshake-seen") }
                }
                remote.disconnect("诊断已取消")
                try await Task.sleep(nanoseconds: 100_000_000)
            }
        } else if temporary {
            if let trial = remote.prepareTrial(.pair) {
                try require(trial.endpoint == "127.0.0.1:47993" && !remote.busy, "Unexpected pairing target")
                try require(trial.preference == (direct ? .preferDirect : .system), "Wrong pairing route")
                remote.startTrial(trial)
            }
        } else {
            remote.connect(files: filesOnly)
        }
        try await waitFor(seconds: comparing ? 34 : 15) { !remote.busy || remote.code != nil }
        if checking { try require(remote.code == nil, "Check attempted to pair") }
        if let code = remote.code {
            let marker = URL(fileURLWithPath: "synthetic-check")
            try require(!remote.ready && remote.frame == nil && !remote.canInput, "Control before host approval")
            if test == "address_change" { remote.address = "other.invalid" }
            if test == "file_identity_changed" { MemoryStore.hasKey = false }
            try code.write(to: marker, atomically: true, encoding: .utf8)
            try await waitFor { !remote.busy || remote.ready }
            try require(remote.pending == nil, "Unexpected local confirmation")
        }
        let steps = remote.diagnostics.map(\.step)
        let times = remote.diagnostics.map(\.elapsedMS)
        let stages: [String: MacCheckSummary.Stage] = [
            "compare_hello": .helloOK, "compare_preferred": .helloOK, "compare_tls": .beforeCertificate,
            "compare_after_cert": .certificateSeen, "compare_before_hello": .hello, "compare_refused": .refused
        ]
        if let stage = stages[test] {
            let expected = MacCheckSummary(plain: test == "compare_refused" ? .refused : .tcpReady, secure: stage)
            try require(remote.comparisonPublished && MacCheckSummary.read(pid: getpid()) == expected,
                        "Expected a private stage summary")
            try require(MacCheckSummary.read(pid: getpid(), now: Date().addingTimeInterval(MacCheckSummary.lifetime + 1)) == nil,
                        "Read expired comparison")
            remote.clearComparisonSummary()
        }
        try require(!remote.comparisonPublished && MacCheckSummary.read(pid: getpid()) == nil,
                    "Unexpected comparison publication")
        try require(times == times.sorted() && steps.first == .address, "Invalid timeline")
        try require(!remote.status.contains(remote.address) && !remote.status.contains("NWError"), "Unsanitized status")
        if ["default_port", "pin_port"].contains(test) {
            try require(remote.address == "127.0.0.1", "Host changed by default port")
        }
        if comparing {
            try checkComparison(test, remote, steps: steps)
        } else if checking {
            try require(remote.comparison.isEmpty, "Single check created a comparison")
            let expected: [String: (PCStep, String)] = [
                "probe_changed": (.address, "地址已更改"),
                "probe_unanswered": (.checkingTCP, "未确认 TCP 建立"),
                "probe_refused": (.checkingTCP, "连接被拒绝"),
                "probe_silent": (.connectedTCP, "未收到 TLS 主机证书"),
                "probe_cancel": (.connectedTCP, "诊断已取消"),
                "probe_tls": (.beforeCertificate, "TLS 握手失败"),
                "probe_host": (.hello, "不符"),
                "probe_nonce": (.hello, "格式无效"),
                "probe_header": (.hello, "首包"),
                "probe_partial": (.hello, "不完整"),
                "probe_wait": (.hello, "超时"),
                "probe_hello": (.checkedHello, "未发起配对")
            ]
            guard let (phase, hint) = expected[test] else { throw Failure(reason: "Unknown diagnostic") }
            let path: [PCStep] = test == "probe_tls" ? [.address, .checkingTCP, .connectedTCP, .beforeCertificate]
                : [.address, .checkingTCP, .connectedTCP, .tls, .hello, .checkedHello]
            if test == "probe_unanswered" {
                // The system may report a waiting event before the application's deadline.
                try require(steps.starts(with: [.address, .checkingTCP]) &&
                            steps.dropFirst(2).allSatisfy({ $0 == .waiting || $0 == .checkingTCP }),
                            "Unanswered TCP attempt progressed past the transport")
            } else {
                try require(steps.last == phase && path.starts(with: steps),
                            "Incorrect diagnostic steps " + steps.map(\.rawValue).joined(separator: " / "))
            }
            try require(remote.status.contains(hint), "Unexpected diagnostic hint")
            try require(!remote.status.contains("127.0.0.1") && !remote.status.contains("other.invalid"),
                        "Diagnostic leaked target")
            if ["probe_unanswered", "probe_silent", "probe_wait"].contains(test) {
                guard let total = remote.endMS else { throw Failure(reason: "Missing timeout") }
                try require((9_500...13_000).contains(total), "Unexpected check timeout")
            }
        } else if filesOnly {
            try require(!remote.ready && remote.frame == nil && !remote.canInput, "Files opened a desktop")
            if test == "file_identity_changed" {
                try require(remote.fileTarget == nil && MemoryStore.writes == 0 && MemoryStore.reads == 3 &&
                            remote.status.contains("身份已更改"), "File approval ignored an identity change")
            } else {
                guard let model = remote.fileTarget?.model else { throw Failure(reason: "No independent file page") }
                try require(MemoryStore.reads == 3 && MemoryStore.writes == 1 && remote.isListed,
                            "First file approval repeated identity or pin lookup")
                model.load(0)
                try await waitFor { !model.busy }
                if test == "file_withdrawn" {
                    try await exerciseWithdrawal(model)
                    try require(MemoryStore.reads == 3, "Revocation triggered an identity lookup")
                } else if test == "file_batch" {
                    try await exerciseLocalFiles(model, batch: true)
                    try require(MemoryStore.reads == 3, "Batch re-read the identity")
                } else {
                    try require(!model.hasError && model.entries.map(\.name) == ["example.txt"] &&
                                MemoryStore.reads == 3, "Opening the approved folder re-read the key")
                    remote.fileTarget = nil
                    remote.connect(files: true)
                    guard let second = remote.fileTarget?.model else { throw Failure(reason: "Missing saved file page") }
                    try require(MemoryStore.reads == 5 && MemoryStore.writes == 1 && remote.code == nil,
                                "A new file session must recheck both bindings exactly once")
                    second.load(0)
                    try await waitFor { !second.busy }
                    try require(!second.hasError && second.entries.map(\.name) == ["example.txt"], "File reopen failed")
                }
                remote.fileTarget = nil
            }
        } else if pattern || ["success", "default_port", "permanent", "drop"].contains(test) {
            let expected: [PCStep] = [.address, temporary ? .temporaryIdentity : .identity, .tcp, .tls, .hello, .approval, .confirmation,
                                     .tcp, .tls, .hello, .authorization, .firstFrame, .ready]
            try require(steps == expected, "Unexpected progression")
            try require(remote.ready && remote.isTemporary == temporary, "No usable session")
            if split {
                try require(remote.features?.splitDesktop == true && remote.features?.splitInput == true,
                            "Expected both v4 desktop and bound input on first login")
            }
            try await waitFor { remote.metrics?.requestedRate == remote.displayRate }
            try require(remote.frame?.image.width == (pattern ? 1920 : 80) &&
                        remote.frame?.image.height == (pattern ? 1080 : 80), "Incorrect frame")
            if temporary {
                try require(!remote.canChangeDisplayRate, "Temporary test offered live changes")
                try require(!remote.canReadClipboardText && !remote.canExchangeClipboard,
                            "Temporary diagnostic inherited clipboard permissions")
                remote.openFiles()
                try require(!remote.canOpenFiles && remote.fileTarget == nil, "Unexpected file access")
                try require(remote.needsResume && !remote.canInput, "Input allowed before pattern check")
                remote.input(.text("BEFORE CONFIRMATION"))
                remote.input(.scroll(120, 0))
                remote.resumeInput()
            }
            try require(remote.canInput, "Input unavailable after confirmation")
            if split {
                let initialGeneration = remote.inputGeneration
                let reads = MemoryStore.reads
                try require(remote.canChangeDisplayRate &&
                            remote.changeDisplayRate(.kbps512, generation: initialGeneration), "Live change unavailable")
                try require(!remote.changeDisplayRate(.kbps512, generation: initialGeneration), "Duplicate config")
                try await waitFor { remote.metrics?.reportedRate == .kbps512 && remote.metrics?.requestedRate == .kbps512 }
                try require(remote.ready && remote.canInput && remote.inputGeneration == initialGeneration &&
                            remote.displayRate == .kbps512 && MemoryStore.reads == reads, "Reopened a working connection")
                let styled = ProcessInfo.processInfo.environment["HANDY_PC_STYLED_FIXTURE"] == "1"
                try require(remote.canExchangeClipboard && remote.features?.styledClipboard == styled,
                            "Wrong Windows clipboard negotiation")
                guard let token = remote.beginActions() else { throw Failure(reason: "Unable to open actions") }
                stage = "clipboard read"
                let clipboard = try remote.clipboard(token: token)
                try await checkRead(clipboard, remote: remote, permanent: true)
                stage = "clipboard write"
                try await clipboard.send(PCClipboardValue(text: "SYNTHETIC-CLIP"))
                stage = "styled clipboard"
                let sample = try PCClipboardValue(text: "A中🙂<&>\n\n  混排Z", runs: [
                    .init(start: 1, length: 3, style: 1), .init(start: 4, length: 3, style: 6),
                    .init(start: 11, length: 2, style: 7)
                ])
                if styled {
                    try await clipboard.send(sample)
                    stage = "styled clipboard refusal"
                    do {
                        try await clipboard.send(sample)
                        throw Failure(reason: "Ignored styled publication denial")
                    } catch PCClipboardError.denied {}
                } else {
                    do {
                        try await clipboard.send(sample)
                        throw Failure(reason: "Sent styled text without support")
                    } catch PCClipboardError.unsupported {}
                }
                if remote.canReadClipboardText {
                    stage = "clipboard during tab switch"
                    try await checkReadAfterSwitch(clipboard, remote: remote)
                }
                remote.endActions(token: token)
                try require(!remote.changeDisplayRate(.kbps256, generation: initialGeneration), "Stale menu action")
                stage = "clipboard after menu close"
                do {
                    _ = try await clipboard.fetchText()
                    throw Failure(reason: "Expired clipboard action retained access")
                } catch PCClipboardError.denied {}
                stage = "paired files"
                remote.openFiles()
                guard let model = remote.fileTarget?.model else { throw Failure(reason: "Missing file browser") }
                model.load(0)
                try await waitFor { !model.busy }
                if ProcessInfo.processInfo.environment["HANDY_PC_LOCAL_FILES_FIXTURE"] == "1" {
                    try await exerciseLocalFiles(model)
                } else {
                    try require(!model.hasError && !model.legacy && !model.device &&
                                model.entries.contains(where: { $0.name == "example.txt" }),
                                "Windows v2 transfer directory unavailable")
                }
                remote.fileTarget = nil
                if remote.features?.canPauseDisplay == true {
                    try await waitFor { remote.canInput && remote.frame != nil }
                }
            }
            stage = "desktop input"
            remote.input(.click(73, 75, 1, true))
            remote.input(.click(73, 75, 1, false))
            if split {
                exerciseFullPad(remote.routedInput)
                remote.chord(RemoteEditingKey.copy.codes(mac: remote.features?.macOS == true))
                remote.chord(RemoteEditingKey.switchApp.codes(mac: remote.features?.macOS == true))
                // Exercise AppKit's responder and the live input-v1 link
                // together, without posting any events to the user's desktop.
                let canvas = MacPointerCanvas(width: 128, height: 64, send: remote.routedInput)
                canvas.configureKeyboard(command: .system, physical: true, enabled: true, focus: { _ in })
                let generation = remote.inputGeneration
                canvas.requestKeyboardFocus(0) { remote.canFocusDesktop(generation: generation) }
                window.contentView = canvas
                try await waitFor { window.firstResponder === canvas }
                try require(!window.isVisible, "Keyboard probe must be hidden")
                func key(_ key: UInt16, _ flags: NSEvent.ModifierFlags = [],
                         _ type: NSEvent.EventType = .keyDown) throws -> NSEvent {
                    guard let event = NSEvent.keyEvent(with: type, location: .zero, modifierFlags: flags,
                        timestamp: 1, windowNumber: window.windowNumber, context: nil,
                        characters: "", charactersIgnoringModifiers: "", isARepeat: false, keyCode: key)
                    else { throw Failure(reason: "Keyboard fixture") }
                    return event
                }
                func chord(_ modifier: UInt16, _ flags: NSEvent.ModifierFlags, _ letter: UInt16) throws {
                    canvas.flagsChanged(with: try key(modifier, flags, .flagsChanged))
                    canvas.keyDown(with: try key(letter, flags))
                    canvas.keyUp(with: try key(letter, flags, .keyUp))
                    canvas.flagsChanged(with: try key(modifier, [], .flagsChanged))
                }
                canvas.keyDown(with: try key(0))
                canvas.keyUp(with: try key(0, [], .keyUp))
                try chord(55, .command, 15)
                try chord(62, .control, 8)
                try chord(61, .option, 123)
                try chord(60, .shift, 0)
                // Exercise both halves of every family with the default map.
                let sides: [(UInt16, NSEvent.ModifierFlags)] = [
                    (59, .control), (56, .shift), (58, .option), (55, .command),
                    (62, .control), (60, .shift), (61, .option), (54, .command)
                ]
                for (position, flags) in sides {
                    canvas.flagsChanged(with: try key(position, flags, .flagsChanged))
                    canvas.flagsChanged(with: try key(position, [], .flagsChanged))
                }
                var layout = PCKeyLayout()
                layout[62] = 54
                layout[60] = 53
                layout[8] = 9
                canvas.configureKeyboard(command: .system, layout: layout, physical: true, enabled: true, focus: { _ in })
                try chord(62, .control, 8)
                // Marker Esc must arrive while right Win is still held by
                // the physical Command, even after the remapped Ctrl lifts.
                canvas.flagsChanged(with: try key(62, .control, .flagsChanged))
                canvas.flagsChanged(with: try key(54, [.command, .control], .flagsChanged))
                canvas.flagsChanged(with: try key(62, .command, .flagsChanged))
                canvas.flagsChanged(with: try key(60, [.command, .shift], .flagsChanged))
                canvas.flagsChanged(with: try key(60, .command, .flagsChanged))
                canvas.flagsChanged(with: try key(54, [], .flagsChanged))
                canvas.keyDown(with: try key(0))
                _ = window.makeFirstResponder(nil)
                canvas.keyUp(with: try key(0, [], .keyUp))
                window.contentView = nil
            }
            if pattern {
                remote.input(.scrollAt(x: 73, y: 75, vertical: -120, horizontal: 0))
                remote.input(.scroll(0, 120))
            }
            remote.input(.text("SYNTHETIC"))
            if test == "drop" {
                try await waitFor { !remote.busy }
                try require(remote.recovery == nil && remote.diagnostics.map(\.step) == expected, "Temporary retry")
            } else {
                try await waitFor { FileManager.default.fileExists(atPath: "input-seen") }
                if pattern {
                    try await waitFor { remote.frame?.x == 73 && remote.frame?.y == 75 }
                }
                if test == "pattern_auto" {
                    // The synthetic host moves its full-screen test pattern between seconds 6 and 10.
                    try await waitFor { remote.metrics?.codec == "H.264" }
                    try await waitFor { remote.metrics?.codec == "图块" }
                    try require(remote.metrics?.videoFallback == false && remote.canInput, "Video fallback or stale input")
                }
                remote.disconnect()
                if pattern {
                    // stop() drains asynchronously. Keep this short-lived probe alive until the
                    // synthetic receiver has finished processing the session, including stop.
                    try await waitFor(seconds: 4) { FileManager.default.fileExists(atPath: "session-closed") }
                }
            }
        } else {
            let failures: [String: (PCStep, String)] = [
                "address": (.address, "有效的 IP"), "invalid_mode": (.address, "仅支持显示"),
                "wrong_port": (.address, "仅使用 TCP 47993"), "tls": (.beforeCertificate, "TLS 握手失败"),
                "pin_port": (.certificateRejected, "证书指纹已变更"),
                "pin_preferred": (.certificateRejected, "证书指纹已变更"),
                "refused": (.tcp, "连接被拒绝"), "silent": (.tcp, "尚未收到主机证书"),
                "pin": (.certificateRejected, "证书指纹已变更"),
                "hello": (.hello, "主机身份"), "approval": (.approval, "批准配对超时"),
                "denied": (.approval, "拒绝"), "first_frame": (.firstFrame, "首帧超时"),
                "address_change": (.confirmation, "地址已更改"), "rotated": (.certificateRejected, "证书"),
                "unauthorized": (.authorization, "未授权")
            ]
            guard let (phase, message) = failures[test] else { throw Failure(reason: "Unknown case") }
            try require(steps.last == phase, "Incorrect failure phase")
            try require(remote.status.contains(message), "Incorrect failure message")
            if test == "approval" || test == "first_frame" {
                guard let end = remote.endMS, let start = times.last else { throw Failure(reason: "Missing timing") }
                try require((750...4_000).contains(end - start), "Incorrect phase timeout")
            }
        }
        try require(!remote.ready && !remote.busy && !remote.isTemporary && remote.frame == nil &&
                     remote.code == nil && remote.pending == nil && !remote.canInput, "Session state retained")
        if temporary {
            try require(MemoryStore.reads == 0 && MemoryStore.writes == 0 && MemoryStore.saved == oldBinding,
                        "Production credentials touched")
            try require(remote.devices == prior && preferences.persistentDomain(forName: suite)?["devices"] == nil,
                        "Device preferences changed")
        } else if filesOnly && test != "file_identity_changed" {
            try require(MemoryStore.writes == 1 && MemoryStore.saved != nil, "File pairing was not persisted")
        } else if test == "permanent" {
            stage = "paired reconnect"
            try require(MemoryStore.writes == 1 && MemoryStore.saved != nil, "Normal pin not saved")
            try await waitFor(seconds: 4) { FileManager.default.fileExists(atPath: "session-closed") }
            let reads = MemoryStore.reads
            let reopened = Remote(store: MemoryStore.self, preferences: preferences, port: port)
            defer { reopened.disconnect() }
            try require(reopened.address == "127.0.0.1" && reopened.isListed && !reopened.busy &&
                        reopened.diagnostics.isEmpty && MemoryStore.reads == reads, "Failed to restore address safely")
            reopened.connect()
            reopened.connect()
            try await waitFor { !reopened.busy || reopened.code != nil || reopened.ready }
            if split {
                try require(reopened.features?.splitDesktop == true && reopened.features?.splitInput == true,
                            "Reopening did not bind a fresh v4 input stream")
            }
            try require(reopened.ready && reopened.canInput && reopened.code == nil && reopened.pending == nil &&
                        !reopened.diagnostics.contains { $0.step == .approval } && MemoryStore.writes == 1 &&
                        MemoryStore.reads == reads + 2, "Reopening required a second pair or duplicate lookup")
        } else {
            try require(MemoryStore.writes == 0 && MemoryStore.saved == oldBinding, "Mismatched pin overwritten")
            if test == "pin" {
                try require(remote.certificateChange?.saved == oldBinding &&
                            remote.certificateChange?.received.count == 64, "Missing local comparison")
                remote.address = "changed.invalid"
                try require(remote.certificateChange == nil, "Stale certificate comparison")
            }
            if test == "wrong_port" {
                try require(MemoryStore.reads == 0 && steps == [.address], "Unsupported port reached identity")
            } else {
                try require(MemoryStore.lastHost == "127.0.0.1", "Wrong Keychain lookup")
            }
        }
        print("Verified", test, "stages", steps.count)
    }

    /// Exercise the same finger interpreter used by the iPhone and iPad UI.
    /// The Python receiver checks the complete event sequence after authentication.
    private static func exerciseFullPad(_ send: (PCInput) -> Void) {
        let bounds = CGRect(x: 0, y: 0, width: 390, height: 510)
        let a = CGPoint(x: 110, y: 200), b = CGPoint(x: 140, y: 200)
        var tap = PCFullScreenPad(bounds: bounds)
        tap.sample([a, b], at: 1).forEach(send)
        tap.sample([b, a], at: 1.1, ending: true).forEach(send)
        var drag = PCFullScreenPad(bounds: bounds)
        drag.sample([a], at: 2).forEach(send)
        drag.sample([CGPoint(x: 124, y: 193)], at: 2.5).forEach(send)
        drag.cancel().forEach(send)
        var scroll = PCFullScreenPad(bounds: bounds)
        scroll.sample([a, b], at: 3).forEach(send)
        scroll.sample([CGPoint(x: 110, y: 176), CGPoint(x: 140, y: 176)], at: 3.1, ending: true).forEach(send)
    }

    private static func checkComparison(_ test: String, _ remote: Remote, steps: [PCStep]) throws {
        let attempts = remote.comparison
        if test == "compare_preference_changed" {
            try require(steps == [.address] && attempts.isEmpty && remote.status.contains("连接方式已更改"),
                        "Changed path preference reached the network")
            return
        }
        if test == "compare_changed" {
            try require(steps == [.address] && attempts.isEmpty && remote.status.contains("地址已更改"),
                        "Changed destination reached the network")
            return
        }
        let firstOnly = test == "compare_cancel"
        if test.hasPrefix("compare_cancel") {
            try require(!remote.canRetryDirect && remote.prepareDirectRetry() == nil, "Cancelled comparison offered a retry")
        }
        try require(attempts.map(\.kind) == (firstOnly ? [.plain] : [.plain, .secure]), "Wrong attempt order")
        if !test.hasPrefix("compare_cancel") {
            try require(remote.status.contains("两次对照已结束"), "Missing final count")
        }
        try require(steps.filter { $0 == .comparePlain }.count == 1 &&
                    steps.filter { $0 == .compareSecure }.count == (firstOnly ? 0 : 1), "Wrong attempt count")
        try require(!steps.contains(.connectedTCP), "Production TLS stack used the single-check marker")
        for item in attempts {
            try require(item.preference == (test == "compare_preferred" ? .preferDirect : .system),
                        "Plain and TLS route preferences diverged")
            let summary = String(describing: item)
            try require(!summary.contains("127.0.0.1") && !summary.contains("other.invalid") &&
                        !summary.contains("NWEndpoint") && !summary.contains("lo0"), "Endpoint in summary")
            try require(item.elapsedMS >= 0, "Invalid time")
        }
        guard let first = attempts.first, let last = attempts.last else { throw Failure(reason: "No result") }
        if test == "compare_refused" || test == "compare_unanswered" {
            for item in attempts {
                try require(item.proxy == .unknown && item.previousAttempts == nil, "Invented establishment report")
                if test == "compare_unanswered" {
                    try require((9_500...13_000).contains(item.elapsedMS), "Timeout not scoped to one attempt")
                } else {
                    try require(item.result.contains("被拒绝"), "Refusal missing")
                }
            }
        } else if firstOnly {
            try require(first.result == "已取消" && first.proxy == .unknown, "Cancellation started TLS")
        } else {
            try require(first.result.contains("本机普通 TCP 已建立") && first.result.contains("未验证"),
                        "Plain TCP must not imply an authenticated receiver")
            let successful = test == "compare_hello" || test == "compare_preferred"
            for item in successful ? attempts : [first] {
                try require(item.pathTarget == .same && item.pathType.contains("回环"), "Wrong loopback path")
                try require(item.previousAttempts != nil && item.proxy != .unknown, "Missing loopback report")
            }
            if successful {
                try require(!first.receivedCertificate && last.receivedCertificate, "Certificate milestone missing")
                try require(steps.suffix(4) == [.tcp, .tls, .hello, .checkedHello] &&
                            last.result.contains("未发起配对"), "TLS hello was not checked")
            } else if test == "compare_cancel_tls" {
                try require(last.result == "已取消" && last.proxy == .unknown, "Unfinished TLS reported as ready")
            } else if test == "compare_silent" {
                try require(last.proxy == .unknown && last.result.contains("尚未收到主机证书"), "Silent TLS result")
            } else if test == "compare_host" {
                try require(last.result.contains("不符") && steps.last == .hello, "Mismatched host accepted")
            } else if test == "compare_tls" {
                try require(last.result.contains("TLS 握手失败") && last.proxy == .unknown, "TLS failure result")
                try require(!last.receivedCertificate && last.lastStep == .beforeCertificate &&
                            PCCheckAttempt.explanation(attempts)?.contains("未确认收到") == true,
                            "Incorrect certificate evidence")
            } else if test == "compare_after_cert" {
                try require(last.lastStep == .tls && last.receivedCertificate && !steps.contains(.hello) &&
                            last.result.contains("已收到主机证书") && last.proxy == .unknown,
                            "TLS rejection after certificate verification misclassified")
            } else if test == "compare_before_hello" {
                try require(last.receivedCertificate && last.lastStep == .hello && !steps.contains(.checkedHello) &&
                            last.result.contains("TLS 已建立") && last.result.contains("hello"),
                            "Lost the TLS-ready milestone")
            } else if test == "compare_filtered" || test == "compare_early_close" {
                try require(first.lastStep == .plainConnected && !last.receivedCertificate &&
                            !steps.contains(.hello) && !steps.contains(.checkedHello) &&
                            PCCheckAttempt.explanation(attempts)?.contains("未确认收到") == true,
                            "Filtered peer incorrectly treated as Handy")
            } else { throw Failure(reason: "Unexpected comparison") }
        }
    }
}
