#if os(macOS)
import AppKit
import Darwin
import Security

/// Only the application process participates. Extra controller windows and
/// tabs in that process never negotiate a switch. Entry checks use fake peers.
@MainActor
enum MacBuildSwitch {
    enum Result: Equatable { case launch, handled, unverified, busy }

    static func decide<Peer: Equatable>(
        running: () -> [Peer],
        verified: (Peer) -> Bool,
        currentBuild: (Peer) -> Bool,
        restore: (Peer) -> Void,
        confirm: (Int) -> Bool,
        requestExit: (Peer) -> Bool,
        waitForExit: ([Peer]) -> Bool
    ) -> Result {
        let before = running()
        guard !before.isEmpty else { return .launch }
        guard before.allSatisfy(verified) else { return .unverified }
        if before.count == 1, let existing = before.first, currentBuild(existing) {
            restore(existing)
            return .handled
        }
        guard confirm(before.count) else { return .handled }

        // A decision can sit open indefinitely. Never add a later arrival to
        // the approved set. Revalidate all remaining peers before the first quit.
        let remaining = running()
        guard remaining.allSatisfy({ before.contains($0) && verified($0) }) else { return .unverified }
        for other in remaining {
            guard requestExit(other) else { return .busy }
        }
        guard waitForExit(remaining), running().isEmpty else { return .busy }
        return .launch
    }

    #if HANDY_LAUNCH_CHECK
    // The disposable test application has its own signed bundle identifier.
    private static let identifier = MacLaunchCheck.identifier
    #else
    private static let identifier = "org.lanremote.handy.mac"
    #endif
    private static var launchObserver: NSObjectProtocol?

    private static func running() -> [NSRunningApplication] {
        let me = NSRunningApplication.current
        return NSRunningApplication.runningApplications(withBundleIdentifier: identifier)
            .filter { !$0.isEqual(me) && !$0.isTerminated }
    }

    private static func ownRequirement() -> SecRequirement? {
        let flags = SecCSFlags(rawValue: 0)
        var code: SecCode?
        var file: SecStaticCode?
        var requirement: SecRequirement?
        guard SecCodeCopySelf(flags, &code) == errSecSuccess, let code,
              SecCodeCopyStaticCode(code, flags, &file) == errSecSuccess, let file,
              SecCodeCopyDesignatedRequirement(file, flags, &requirement) == errSecSuccess else { return nil }
        return requirement
    }

    private static func verified(_ other: NSRunningApplication, against requirement: SecRequirement?) -> Bool {
        guard let requirement, !other.isTerminated, other.isFinishedLaunching,
              other.bundleIdentifier == identifier, other.executableURL?.lastPathComponent == "HandyMac",
              let url = other.bundleURL, url.isFileURL, url.pathExtension == "app" else { return false }
        let pid = other.processIdentifier
        guard pid > 0 else { return false }
        var info = kinfo_proc()
        var size = MemoryLayout<kinfo_proc>.stride
        var mib: [Int32] = [CTL_KERN, KERN_PROC, KERN_PROC_PID, pid]
        guard sysctl(&mib, 4, &info, &size, nil, 0) == 0, size == MemoryLayout<kinfo_proc>.stride,
              info.kp_eproc.e_ucred.cr_uid == geteuid() else { return false }
        var code: SecCode?
        let attributes = [kSecGuestAttributePid as String: NSNumber(value: pid)] as CFDictionary
        let flags = SecCSFlags(rawValue: 0)
        guard SecCodeCopyGuestWithAttributes(nil, attributes, flags, &code) == errSecSuccess, let code,
              SecCodeCheckValidity(code, flags, requirement) == errSecSuccess,
              let live = NSRunningApplication(processIdentifier: pid) else { return false }
        return live.isEqual(other) && !other.isTerminated
    }

    private static func reopen(_ other: NSRunningApplication, requirement: SecRequirement?) {
        // Activating a process alone cannot restore a window hidden by
        // orderOut. Target its exact running copy, never a bundle-ID lookup.
        guard verified(other, against: requirement) else { return }
        if other.isHidden { _ = other.unhide() }
        guard let url = other.bundleURL, let requirement else { return }
        var disk: SecStaticCode?
        let flags = SecCSFlags(rawValue: 0)
        guard SecStaticCodeCreateWithPath(url as CFURL, flags, &disk) == errSecSuccess,
              let disk, SecStaticCodeCheckValidity(disk, flags, requirement) == errSecSuccess,
              !other.isTerminated else { return }
        let configuration = NSWorkspace.OpenConfiguration()
        configuration.createsNewApplicationInstance = false
        configuration.allowsRunningApplicationSubstitution = false
        configuration.addsToRecentItems = false
        // This short-lived copy exits as soon as the handoff returns. Wait
        // for Launch Services to accept the request on its completion queue.
        let submitted = DispatchSemaphore(value: 0)
        #if HANDY_LAUNCH_CHECK
        let pid = other.processIdentifier
        #endif
        NSWorkspace.shared.openApplication(at: url, configuration: configuration) { application, _ in
            #if HANDY_LAUNCH_CHECK
            FileHandle.standardOutput.write(Data((application?.processIdentifier == pid ? "targeted\n" : "missed\n").utf8))
            #endif
            submitted.signal()
        }
        _ = submitted.wait(timeout: .now() + 2)
    }

    private static func show(_ message: String, _ detail: String, choose: Bool = false) -> Bool {
        _ = NSApplication.shared
        let alert = NSAlert()
        alert.messageText = message
        alert.informativeText = detail
        alert.addButton(withTitle: choose ? "关闭旧版并打开新版" : "知道了").keyEquivalent = "\r"
        if choose { alert.addButton(withTitle: "保留旧版").keyEquivalent = "\u{1b}" }
        #if HANDY_LAUNCH_CHECK
        return MacLaunchCheck.respond(to: alert)
        #else
        if #available(macOS 14, *) { NSApp.activate() }
        else { NSApp.activate(ignoringOtherApps: true) }
        return alert.runModal() == .alertFirstButtonReturn
        #endif
    }

    static func prepare() -> Bool {
        // O_EXLOCK is held only during negotiation and startup. The empty
        // file has no PID or settings. A crash releases the lock automatically.
        #if HANDY_LAUNCH_CHECK
        let directory = MacLaunchCheck.root
        #else
        let directory = FileManager.default.temporaryDirectory
        #endif
        let path = directory.appendingPathComponent(identifier + ".launch.lock").path
        let fd = Darwin.open(path, O_RDWR | O_CREAT | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK | O_EXLOCK, 0o600)
        guard fd >= 0 else {
            if errno != EWOULDBLOCK {
                _ = show("暂时无法启动 Handy", "无法检查版本切换状态，请稍后重试。")
            }
            return false
        }
        var starting = false
        defer { if !starting { _ = Darwin.close(fd) } }
        var file = stat()
        guard fstat(fd, &file) == 0, file.st_uid == geteuid(),
              file.st_mode & mode_t(S_IFMT) == mode_t(S_IFREG),
              Bundle.main.bundleIdentifier == identifier else {
            _ = show("暂时无法启动 Handy", "无法核对应用身份，请从原构建目录重新打开。")
            return false
        }
        let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? ""
        let requirement = ownRequirement()
        let result = decide(
            running: running,
            verified: { verified($0, against: requirement) },
            currentBuild: { other in
                // Launch Services may start another copy of this same release.
                guard let url = other.bundleURL, !version.isEmpty else { return false }
                return (Bundle(url: url)?.object(forInfoDictionaryKey: "CFBundleVersion") as? String) == version
            },
            restore: { other in reopen(other, requirement: requirement) },
            confirm: { count in
                show("切换 Handy 版本",
                     "当前有 \(count) 个 Handy 在运行。切换到 Mac 构建 \(version) 会中断现有连接和文件传输。请先保存工作。", choose: true)
            },
            requestExit: { other in
                other.isTerminated || (verified(other, against: requirement) && other.terminate())
            },
            waitForExit: { others in
                // A successful terminate() only means the request was sent.
                let deadline = ProcessInfo.processInfo.systemUptime + 15
                while others.contains(where: { !$0.isTerminated }) {
                    guard ProcessInfo.processInfo.systemUptime < deadline else { return false }
                    RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.05))
                }
                return true
            })
        switch result {
        case .handled: return false
        case .unverified:
            _ = show("无法核对运行中的 Handy", "请检查原来的 Handy 窗口。未关闭其他应用，本次不再启动。")
            return false
        case .busy:
            _ = show("旧版 Handy 尚未退出", "请在原窗口完成退出，再打开新版。")
            return false
        case .launch:
            starting = true
            // A queued main-thread block can run before Launch Services sees
            // a fully launched application. Keep late starters out until then.
            launchObserver = NotificationCenter.default.addObserver(
                forName: NSApplication.didFinishLaunchingNotification, object: nil, queue: .main
            ) { _ in
                MainActor.assumeIsolated {
                    if let observer = launchObserver {
                        launchObserver = nil
                        NotificationCenter.default.removeObserver(observer)
                        _ = Darwin.close(fd)
                    }
                }
            }
            return true
        }
    }
}
#endif
