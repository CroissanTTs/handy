import Network
import Security
import XCTest
@testable import OfficeDisplayCore

final class PCRecoveryTests: XCTestCase {
    func testDesktopEndOnlyAfterExactCapabilityAndOneAuthenticatedMainAcknowledgement() throws {
        for mode in PCMode.allCases {
            XCTAssertNil(try PCDesktopEnd.acknowledgement(mode: mode, capabilities: nil))
            XCTAssertNil(try PCDesktopEnd.acknowledgement(mode: mode, capabilities: ["input", "desktop-end-v2"]))
            let notice = try PCDesktopEnd.acknowledgement(mode: mode, capabilities: ["desktop-end-v1"])
            XCTAssertEqual(notice != nil, mode.displays)
            guard let notice else { continue }
            XCTAssertEqual(try OfficeWire.header(notice.prefix(5)).kind, .json)
            let body = Data(notice.dropFirst(5))
            var state = MacSplitState()
            for invalid in [#"{"type":"desktop_end_support","extra":null}"#,
                            #"{"type":"desktop_end_support","type":"desktop_end_support"}"#,
                            #"{"type":"desktop_end_support","capability":"desktop-end-v1"}"#,
                            #"{"type":"wrong"}"#] {
                XCTAssertFalse(state.confirmDesktopEnd(Data(invalid.utf8), fromInput: false, ready: true))
            }
            XCTAssertFalse(state.confirmDesktopEnd(body, fromInput: true, ready: true))
            XCTAssertFalse(state.confirmDesktopEnd(body, fromInput: false, ready: false))
            XCTAssertFalse(state.reportsDesktopEnd)
            XCTAssertTrue(state.confirmDesktopEnd(body, fromInput: false, ready: true))
            XCTAssertFalse(state.confirmDesktopEnd(body, fromInput: false, ready: true))
            XCTAssertTrue(state.reportsDesktopEnd)
            XCTAssertEqual(state.phase, .legacy)
            XCTAssertFalse(state.control)
        }
    }

    func testTerminalInterruptionUsesOnlyVerifiedCodesAndNeverReplaysTakeover() {
        XCTAssertEqual(PCInterruptionReason.remote("desktop_replaced"), .replaced)
        XCTAssertEqual(PCInterruptionReason.remote("access_revoked"), .accessChanged)
        for legacy in [nil, "private fragment", "desktop_active"] {
            XCTAssertEqual(PCInterruptionReason.remote(legacy), .hostEnded)
        }
        XCTAssertEqual(PCEndCause.network.interruption(afterRetry: true), .retryFailed)
        XCTAssertEqual(PCEndCause.network.interruption(afterRetry: false), .transport)
        for reason in [PCInterruptionReason.replaced, .accessChanged, .binding, .busy, .unsupportedLogin] {
            XCTAssertFalse(reason.canRetry)
            var plan = PCRecoveryPlan()
            _ = plan.becameReady(at: 1)
            XCTAssertEqual(PCEndCause.interruption(reason).interruption(afterRetry: true), reason)
            XCTAssertNil(plan.retry(.interruption(reason), at: 2))
        }
    }

    func testNetworkLossNeverIncludesTrustRefusalOrRevocation() {
        for code in [-1, -2, -4, -6, -7, -8, -9, 0] {
            XCTAssertEqual(PCEndCause.peer(code), .terminal)
        }
        XCTAssertEqual(PCEndCause.peer(nil), .terminal)
        XCTAssertEqual(PCEndCause.peer(-3), .busy)
        XCTAssertEqual(PCEndCause.peer(-5), .network)
        XCTAssertEqual(PCEndCause.peer(-7, streaming: true), .network)
        XCTAssertEqual(PCEndCause.peer(-4, streaming: true), .terminal)
        XCTAssertEqual(PCEndCause.transport(.tls(errSSLBadCert)), .terminal)
        XCTAssertEqual(PCEndCause.transport(.tls(errSSLClosedGraceful)), .terminal)
        XCTAssertEqual(PCEndCause.transport(.posix(.EACCES)), .terminal)
        XCTAssertEqual(PCEndCause.transport(.posix(.ECONNRESET)), .network)
        XCTAssertEqual(PCEndCause.transport(.tls(errSSLClosedAbort)), .network)
    }

    func testDesktopRefusalOffersDoNotChangeRecoveryOrUnlockPolicy() {
        let token = String(repeating: "a", count: 43)
        for split in [false, true] {
            for raw in [nil, "legacy_busy", "desktop_transition", "desktop_active", "desktop_paused",
                        "approval_pending", "controller_active", "transfer_active", "temporary_access"] {
                for mode in [PCMode.desktop, .view, .control] {
                    let (_, cause) = PCEndCause.refusal(raw, offer: token, mode: mode, split: split)
                    guard case let .occupied(notice, _) = cause else { return XCTFail("Missing refusal") }
                    let legacy = raw == nil || raw == "legacy_busy"
                    let retry = raw == "desktop_transition" || (legacy && !split)
                    XCTAssertEqual(cause.recoveryCause, retry ? .busy : .terminal)
                    XCTAssertEqual(notice.reason == .unspecified, legacy)
                    XCTAssertEqual(notice.mayRelease,
                                   mode == .desktop && (raw == "desktop_active" || raw == "desktop_paused"))
                }
            }
            let (_, locked) = PCEndCause.refusal("host_locked", offer: token, mode: .desktop, split: split)
            XCTAssertEqual(locked, .busy)
        }
    }

    func testOnlyUnexpectedLossOfALiveSessionStartsRecovery() throws {
        var plan = PCRecoveryPlan()
        XCTAssertNil(plan.retry(.network, at: 1))
        XCTAssertNil(plan.retry(.busy, at: 1))
        XCTAssertNil(plan.becameReady(at: 2))
        XCTAssertNil(plan.retry(.busy, at: 3))
        XCTAssertNil(plan.retry(.terminal, at: 3))
        let retry = try XCTUnwrap(plan.retry(.network, at: 5))
        XCTAssertEqual(retry.attempt, 1)
        XCTAssertEqual(retry.delay, 1)
        XCTAssertEqual(plan.expires, 25)
        XCTAssertNil(plan.retry(.terminal, at: 5.5))
        XCTAssertEqual(plan.retry(.busy, at: 6)?.delay, 2)
        let report = try XCTUnwrap(plan.becameReady(at: 8.25))
        XCTAssertEqual(report.interruptions, 1)
        XCTAssertEqual(report.attempts, 2)
        XCTAssertEqual(report.elapsedMS, 3250)
        XCTAssertNil(plan.expires)
        XCTAssertNil(plan.becameReady(at: 8.75))
    }

    func testBriefConnectionsDoNotGrantInfiniteRetries() throws {
        var plan = PCRecoveryPlan()
        _ = plan.becameReady(at: 0)
        XCTAssertEqual(plan.retry(.network, at: 1)?.delay, 1)
        XCTAssertEqual(plan.becameReady(at: 2)?.interruptions, 1)
        XCTAssertEqual(plan.retry(.network, at: 3)?.delay, 2)
        XCTAssertEqual(plan.retry(.network, at: 5)?.delay, 4)
        let recovered = try XCTUnwrap(plan.becameReady(at: 9))
        XCTAssertEqual(recovered.attempts, 2)
        XCTAssertEqual(recovered.interruptions, 2)
        XCTAssertNil(plan.retry(.network, at: 9.5))
    }

    func testStableSessionRefillsBudgetAndDeadlineBoundsAttempts() {
        var plan = PCRecoveryPlan()
        _ = plan.becameReady(at: 1)
        _ = plan.retry(.network, at: 2)
        _ = plan.becameReady(at: 3)
        XCTAssertEqual(plan.retry(.network, at: 34)?.delay, 1)
        XCTAssertEqual(plan.expires, 54)
        XCTAssertNil(plan.retry(.network, at: 52))
        XCTAssertNil(plan.retry(.busy, at: 54))
    }

    func testBackoffCountsElapsedTimeEvenWhenTheForegroundBudgetIsPaused() throws {
        var plan = PCRecoveryPlan()
        _ = plan.becameReady(at: 0)
        let first = try XCTUnwrap(plan.retry(.network, at: 2))
        plan.pause(for: 0.25)
        XCTAssertEqual(first.remaining(at: 2.5), 0.5, accuracy: 0.001)
        plan.pause(for: 100)
        XCTAssertEqual(first.remaining(at: 103), 0)
        XCTAssertEqual(plan.expires, 122.25)
        let second = try XCTUnwrap(plan.retry(.network, at: 104, failedAt: 103.5))
        XCTAssertEqual(second.remaining(at: 104), 1.5, accuracy: 0.001)
        XCTAssertEqual(second.attempt, 2)
        let third = try XCTUnwrap(plan.retry(.busy, at: 116, failedAt: 106))
        XCTAssertEqual(third.remaining(at: 116), 0)
        XCTAssertEqual(third.attempt, 3)
        XCTAssertNil(plan.retry(.network, at: 117))

        var expired = PCRecoveryPlan()
        _ = expired.retry(.network, at: 1, interruptedOpening: true)
        XCTAssertNil(expired.retry(.network, at: 21, failedAt: 5))
        XCTAssertNil(expired.retry(.terminal, at: 20, failedAt: 5))
    }

    func testDelayedNetworkCloseAfterSuspendedDisplayOnlyAdvancesFirstRetry() throws {
        func returning(_ duration: Double) -> PCRecoveryPlan {
            var plan = PCRecoveryPlan()
            _ = plan.becameReady(at: 0)
            plan.pause(for: duration, resumingDisplayAt: 1 + duration)
            return plan
        }
        var short = returning(14)
        XCTAssertEqual(short.retry(.network, at: 15)?.remaining(at: 15), 1)
        var partial = returning(15.5)
        let half = try XCTUnwrap(partial.retry(.network, at: 16.5, failedAt: 16.49))
        XCTAssertEqual(half.remaining(at: 16.5), 0.5, accuracy: 0.001)
        var suspended = returning(17)
        let retry = try XCTUnwrap(suspended.retry(.network, at: 18.05))
        XCTAssertEqual(retry.remaining(at: 18.05), 0)
        XCTAssertEqual(retry.attempt, 1)
        XCTAssertEqual(suspended.expires, 38.05)
        XCTAssertEqual(suspended.retry(.network, at: 19)?.remaining(at: 19), 2)
        XCTAssertEqual(suspended.retry(.network, at: 22)?.remaining(at: 22), 4)
        XCTAssertNil(suspended.retry(.network, at: 27))
    }

    func testReturnCreditExpiresOnFreshPictureLaterFailureAndRepeatedFlaps() throws {
        var parked = PCRecoveryPlan()
        _ = parked.becameReady(at: 0)
        var other = parked
        other.pause(for: 20)
        XCTAssertEqual(other.retry(.network, at: 21)?.remaining(at: 21), 1)
        parked.pause(for: 20, resumingDisplayAt: 21)
        var fresh = parked
        XCTAssertNil(fresh.becameReady(at: 21.2))
        XCTAssertEqual(fresh.retry(.network, at: 21.5)?.remaining(at: 21.5), 1)
        var late = parked
        XCTAssertEqual(late.retry(.network, at: 22.5)?.remaining(at: 22.5), 1)
        for cause: PCEndCause in [.busy, .terminal, .pairingRequired] {
            var blocked = parked
            XCTAssertNil(blocked.retry(cause, at: 21.1))
        }
        _ = parked.retry(.network, at: 21.1)
        _ = parked.becameReady(at: 21.3)
        parked.pause(for: 100, resumingDisplayAt: 122)
        XCTAssertEqual(parked.retry(.network, at: 122)?.remaining(at: 122), 2)
    }

    func testTimeInBackgroundDoesNotSpendOrRefillTheRetryBudget() throws {
        var plan = PCRecoveryPlan()
        XCTAssertNil(plan.retry(.terminal, at: 1, interruptedOpening: true))
        XCTAssertNil(plan.retry(.busy, at: 1, interruptedOpening: true))
        XCTAssertNil(plan.retry(.network, at: 1))
        XCTAssertEqual(plan.retry(.network, at: 2, interruptedOpening: true)?.attempt, 1)
        plan.pause(for: 100)
        XCTAssertEqual(plan.expires, 122)
        XCTAssertEqual(plan.becameReady(at: 105)?.elapsedMS, 3000)
        plan.pause(for: 200)
        XCTAssertEqual(plan.retry(.network, at: 306)?.attempt, 2)
        XCTAssertNil(plan.retry(.terminal, at: 308, interruptedOpening: true))
        XCTAssertEqual(plan.retry(.network, at: 309)?.attempt, 3)
        plan.pause(for: 3600)
        XCTAssertNil(plan.retry(.network, at: 3910))
    }

    func testReleaseOnlyHeldKeysAndButtonsInReverseOrder() throws {
        var held = PCHeldInputs()
        held.record(.key(17, true))
        held.record(.key(65, true))
        held.record(.key(65, true))
        held.record(.button(2, true))
        held.record(.button(2, false))
        held.record(.click(20, 10, 1, true))
        held.record(.scroll(120, 0))
        held.record(.text("合成"))
        let releases = try held.release().map { try $0.packet(.desktop) }
        XCTAssertEqual(releases.count, 3)
        let decoded = try releases.map { try JSONSerialization.jsonObject(with: $0.dropFirst(5)) as? NSDictionary }
        XCTAssertEqual(decoded[0], ["type": "button", "button": 1, "down": false] as NSDictionary)
        XCTAssertEqual(decoded[1], ["type": "key", "code": 65, "down": false] as NSDictionary)
        XCTAssertEqual(decoded[2], ["type": "key", "code": 17, "down": false] as NSDictionary)
        XCTAssertTrue(held.release().isEmpty)
        XCTAssertFalse(held.record(.key(17, false)))
        XCTAssertFalse(held.record(.click(2, 2, 1, false)))
        XCTAssertTrue(held.record(.click(2, 2, 1, true)))
        XCTAssertTrue(held.record(.button(1, false)))
        XCTAssertFalse(held.record(.button(1, false)))
    }
}
