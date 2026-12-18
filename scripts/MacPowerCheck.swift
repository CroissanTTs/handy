import Foundation
import IOKit.pwr_mgt

// Explicit, isolated smoke test for the production ProcessInfo assertion.
// Only inspect the current PID. Never start a listener, call requestDisplay(),
// change system settings, lock the console or capture desktop contents.
@main
@MainActor
struct CheckReceiverPower {
    struct Failure: Error { let message: String }

    static func own() throws -> (Int, Int) {
        var ref: Unmanaged<CFDictionary>?
        guard IOPMCopyAssertionsByProcess(&ref) == kIOReturnSuccess, let ref else {
            throw Failure(message: "No assertion snapshot")
        }
        let ownPID = NSNumber(value: getpid())
        let all = ref.takeRetainedValue() as NSDictionary
        let current = all[ownPID] as? [[String: Any]] ?? []
        func count(_ type: String) -> Int {
            current.filter { $0["AssertType"] as? String == type }.count
        }
        return (count("PreventUserIdleSystemSleep"), count("PreventUserIdleDisplaySleep") + count("UserIsActive"))
    }

    static func expect(_ system: Int, _ label: String) throws {
        let deadline = ContinuousClock.now + .milliseconds(850)
        var observed = try own()
        while observed.0 != system && observed.1 == 0 && ContinuousClock.now < deadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.05))
            observed = try own()
        }
        print(label, "own system / display", observed.0, observed.1)
        if observed != (system, 0) { throw Failure(message: "Unexpected assertion count") }
    }

    static func main() {
        do {
            let p = MacHostPower()
            defer { p.update(.system, listening: false, connected: false) }
            try expect(0, "before")
            p.update(.receiving, listening: true, connected: false)
            try expect(1, "listening")
            p.update(.receiving, listening: true, connected: true)
            p.update(.receiving, listening: true, connected: false)
            try expect(1, "after client leaves")
            p.update(.connected, listening: true, connected: false)
            try expect(0, "connected only, waiting")
            p.update(.connected, listening: true, connected: true)
            try expect(1, "connected only, connected")
            p.update(.receiving, listening: false, connected: false)
            try expect(0, "after stop")
            var disposable: MacHostPower? = MacHostPower()
            disposable?.update(.receiving, listening: true, connected: false)
            try expect(1, "disposable listener")
            disposable = nil
            try expect(0, "after deinit")
            print("OK native MacHostPower assertion scoped to listening, zero display assertions")
        } catch {
            print("Failure", error)
            exit(1)
        }
    }
}
