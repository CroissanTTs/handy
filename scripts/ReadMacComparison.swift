import AppKit

/// Read only the two opt-in stage labels from a currently running local HandyMac instance.
@main
struct ReadMacComparison {
    static func main() {
        let apps = NSRunningApplication.runningApplications(withBundleIdentifier: "org.lanremote.handy.mac")
        var found = false
        for app in apps where !app.isTerminated && app.executableURL?.lastPathComponent == "HandyMac" {
            guard let summary = MacCheckSummary.read(pid: app.processIdentifier) else { continue }
            print("HandyCheck TCP=\(summary.plain.rawValue) TLS=\(summary.secure.rawValue)")
            found = true
        }
        if !found { print("没有当前用户可读取的有效对照摘要") }
    }
}
