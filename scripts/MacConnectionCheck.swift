import CryptoKit
import Foundation
import OfficeDisplayCore

/// In-memory stand-in for the user's normal Keychain. The temporary route must never consult it.
private enum MemoryStore: ClientDeviceStore {
    static var reads = 0, writes = 0
    static var lastHost: String?
    static var saved: String? = String(repeating: "0", count: 64)
    static let key = Curve25519.Signing.PrivateKey()
    static func read(_ account: String) -> Data? { reads += 1; return key.rawRepresentation }
    static func identity() -> Curve25519.Signing.PrivateKey { reads += 1; return key }
    static func pin(_ address: String) -> String? { lastHost = address; reads += 1; return saved }
    static func remember(_ address: String, fingerprint: String) { lastHost = address; saved = fingerprint; writes += 1 }
    static func forget(_ address: String) { saved = nil; writes += 1 }
}

@MainActor
@main
struct MacConnectionCheck {
    struct Failure: Error { let reason: String }

    static func require(_ condition: Bool, _ reason: String) throws {
        if !condition { throw Failure(reason: reason) }
    }

    static func waitFor(_ condition: () -> Bool) async throws {
        let deadline = ProcessInfo.processInfo.systemUptime + 15
        while !condition() {
            try require(ProcessInfo.processInfo.systemUptime < deadline, "Stage did not complete")
            try await Task.sleep(nanoseconds: 10_000_000)
        }
    }

    static func main() async {
        do { try await check() }
        catch {
            print("Connection check failed", (error as? Failure)?.reason ?? "Test setup failed")
            exit(1)
        }
    }

    private static func check() async throws {
        let arguments = CommandLine.arguments
        guard arguments.count == 3, let port = UInt16(arguments[2]), port != 0 else {
            throw Failure(reason: "Missing test parameters")
        }
        let test = arguments[1]
        let pattern = test == "pattern" || test == "pattern_auto"
        let suite = "handy.fixture." + UUID().uuidString
        guard let preferences = UserDefaults(suiteName: suite) else { throw Failure(reason: "Missing fixture") }
        defer { preferences.removePersistentDomain(forName: suite) }
        let prior = ["example.invalid", "127.0.0.1"]
        preferences.register(defaults: ["devices": prior])
        let remote = Remote(store: MemoryStore.self, preferences: preferences, port: port,
                            limits: .init(approvalSeconds: test == "approval" ? 1 : 10,
                                          firstFrameSeconds: test == "first_frame" ? 1 : 10))
        defer { remote.disconnect() }
        let temporary = !["pin", "pin_port", "permanent", "wrong_port"].contains(test)
        if test == "permanent" { MemoryStore.saved = nil }
        let oldBinding = MemoryStore.saved
        switch test {
        case "address": remote.address = "host:wrong"
        case "wrong_port": remote.address = "127.0.0.1:1234"
        case "default_port", "pin_port": remote.address = " 127.0.0.1:47993 "
        default: remote.address = "127.0.0.1"
        }
        if test == "invalid_mode" { remote.mode = .control }
        if test == "pattern_auto" { remote.strategy = .auto }
        remote.connect(temporary: temporary)
        try await waitFor { !remote.busy || remote.code != nil }
        if let code = remote.code {
            let marker = URL(fileURLWithPath: "synthetic-check")
            try code.write(to: marker, atomically: true, encoding: .utf8)
            try await waitFor { !remote.busy || remote.pending != nil }
            if remote.pending != nil {
                try require(!remote.ready && remote.frame == nil && !remote.canInput, "Control before confirmation")
                if test == "address_change" { remote.address = "other.invalid" }
                remote.confirm()
                try await waitFor { !remote.busy || remote.ready }
            }
        }
        let steps = remote.diagnostics.map(\.step)
        let times = remote.diagnostics.map(\.elapsedMS)
        try require(times == times.sorted() && steps.first == .address, "Invalid timeline")
        try require(!remote.status.contains(remote.address) && !remote.status.contains("NWError"), "Unsanitized status")
        if ["default_port", "pin_port"].contains(test) {
            try require(remote.address == "127.0.0.1", "Host changed by default port")
        }
        if pattern || ["success", "default_port", "permanent", "drop"].contains(test) {
            let expected: [PCStep] = [.address, temporary ? .temporaryIdentity : .identity, .tcp, .tls, .hello, .approval, .confirmation,
                                     .tcp, .tls, .hello, .authorization, .firstFrame, .ready]
            try require(steps == expected, "Unexpected progression")
            try require(remote.ready && remote.isTemporary == temporary, "No usable session")
            try require(remote.frame?.image.width == (pattern ? 1920 : 80) &&
                        remote.frame?.image.height == (pattern ? 1080 : 80), "Incorrect frame")
            if temporary {
                remote.openFiles()
                try require(!remote.canOpenFiles && remote.fileTarget == nil, "Unexpected file access")
                try require(remote.needsResume && !remote.canInput, "Input allowed before pattern check")
                remote.input(.text("BEFORE CONFIRMATION"))
                remote.input(.scroll(120, 0))
                remote.resumeInput()
            }
            try require(remote.canInput, "Input unavailable after confirmation")
            remote.input(.click(73, 75, 1, true))
            remote.input(.click(73, 75, 1, false))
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
            }
        } else {
            let failures: [String: (PCStep, String)] = [
                "address": (.address, "有效的 IP"), "invalid_mode": (.address, "仅支持显示"),
                "wrong_port": (.address, "仅使用 TCP 47993"), "tls": (.tls, "TLS 握手失败"),
                "pin_port": (.tls, "证书指纹已变更"),
                "refused": (.tcp, "连接被拒绝"), "silent": (.tcp, "尚未收到主机证书"), "pin": (.tls, "证书"),
                "hello": (.hello, "主机身份"), "approval": (.approval, "批准配对超时"),
                "denied": (.approval, "拒绝"), "first_frame": (.firstFrame, "首帧超时"),
                "address_change": (.confirmation, "地址已更改"), "rotated": (.tls, "证书"),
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
        } else if test == "permanent" {
            try require(MemoryStore.writes == 1 && MemoryStore.saved != nil, "Normal pin not saved")
        } else {
            try require(MemoryStore.writes == 0 && MemoryStore.saved == oldBinding, "Mismatched pin overwritten")
            if test == "wrong_port" {
                try require(MemoryStore.reads == 0 && steps == [.address], "Unsupported port reached identity")
            } else {
                try require(MemoryStore.lastHost == "127.0.0.1", "Wrong Keychain lookup")
            }
        }
        print("Verified", test, "stages", steps.count)
    }
}
