import CoreGraphics
import XCTest
@testable import OfficeDisplayCore

final class PCPicturePreferenceTests: XCTestCase {
    func testPictureMemoryBelongsToOneBindingOnOneController() throws {
        let first = UUID().uuidString, second = UUID().uuidString
        let local = try XCTUnwrap(UserDefaults(suiteName: first))
        let other = try XCTUnwrap(UserDefaults(suiteName: second))
        defer {
            local.removePersistentDomain(forName: first)
            other.removePersistentDomain(forName: second)
        }
        let a = String(repeating: "a7", count: 32)
        let b = String(repeating: "7b", count: 32)
        let setting = PCPicturePreference(strategy: .video, resolution: .tablet, refresh: .thirty)
        XCTAssertFalse(setting.save("desktop.local", in: local))
        XCTAssertFalse(setting.save("", in: local))
        XCTAssertTrue(setting.save(a, in: local))
        XCTAssertEqual(PCPicturePreference.load(a, from: local), setting)
        XCTAssertEqual(PCPicturePreference.load(a, from: other), .init())
        XCTAssertEqual(PCPicturePreference.load(b, from: local), .init())
        let secondSetting = PCPicturePreference(strategy: .auto, resolution: .hd, refresh: .sixty)
        XCTAssertTrue(secondSetting.save(b, in: local))
        XCTAssertTrue(PCPicturePreference().save(a, in: local))
        XCTAssertEqual(PCPicturePreference.load(a, from: local), .init())
        XCTAssertEqual(PCPicturePreference.load(b, from: local), secondSetting)
        let key = try XCTUnwrap(local.persistentDomain(forName: first)?.keys.first)
        local.set(Data(#"{"strategy":"office","refresh":120,"resolution":"hd"}"#.utf8), forKey: key)
        XCTAssertEqual(PCPicturePreference.load(b, from: local), .init())
        local.set(Data(count: 513), forKey: key)
        XCTAssertEqual(PCPicturePreference.load(b, from: local), .init())
    }

    func testFirstPictureIsImmediateAndTimersDoNotAccumulateDrift() {
        for limit in PCRefreshLimit.allCases {
            var clock = PCPictureClock(limit)
            XCTAssertEqual(clock.wait(at: 0), 0)
            clock.delivered(at: 0)
            if limit == .automatic {
                XCTAssertEqual(clock.wait(at: 0), 0)
                continue
            }
            let interval = 1.0 / Double(limit.rawValue)
            var t = 0.0
            for i in 1...120 {
                t += clock.wait(at: t)
                // Only the initial 4 ms phase allowance is available. A
                // saturated producer still needs one period per later frame.
                XCTAssertEqual(t, Double(i) * interval - 0.004, accuracy: 0.00001)
                t += 0.0008
                clock.delivered(at: t)
            }
            XCTAssertEqual(clock.wait(at: 10), 0)
            clock.delivered(at: 10)
            XCTAssertEqual(clock.wait(at: 10), interval - 0.004, accuracy: 0.00001)
            clock.reset()
            XCTAssertEqual(clock.wait(at: 10), 0)
        }
    }

    func testPacketJitterDoesNotShiftEveryFollowingDeadline() {
        for limit in [PCRefreshLimit.thirty, .sixty] {
            let period = 1 / Double(limit.rawValue)
            var clock = PCPictureClock(limit)
            clock.delivered(at: 0)
            // An early frame pays against its nominal slot. A late one must
            // not push the next deadline forward by another three milliseconds.
            let early = period - 0.003
            XCTAssertEqual(clock.wait(at: early), 0)
            clock.delivered(at: early)
            XCTAssertEqual(clock.wait(at: early), period + 0.003 - 0.004, accuracy: 1e-7)
            let late = 2 * period + 0.003
            clock.delivered(at: late)
            XCTAssertEqual(clock.wait(at: late), max(period - 0.007, period * 2 / 3), accuracy: 1e-7)
            XCTAssertEqual(clock.wait(at: 3 * period), 0)
            clock.delivered(at: 10)
            XCTAssertEqual(clock.wait(at: 10), period - 0.004, accuracy: 1e-7)
        }
    }

    func testFastProducerCannotBorrowAnUnboundedNumberOfSlotsOrCatchUpAfterAStall() {
        for limit in [PCRefreshLimit.thirty, .sixty] {
            let period = 1 / Double(limit.rawValue)
            var clock = PCPictureClock(limit)
            var previous = -1.0, count = 0
            for tick in 0...4800 {
                let now = Double(tick) / 480
                guard clock.wait(at: now) == 0 else { continue }
                XCTAssertGreaterThanOrEqual(now - previous, period * 2 / 3 - 1e-7)
                XCTAssertGreaterThanOrEqual(now, Double(count) * period - 0.004 - 1e-7)
                previous = now
                count += 1
                clock.delivered(at: now)
            }
            XCTAssertEqual(count, 10 * limit.rawValue + 1)
            XCTAssertEqual(clock.wait(at: 14), 0)
            clock.delivered(at: 14)
            XCTAssertGreaterThan(clock.wait(at: 14 + period / 2), 0)
        }
    }

    func testOnlyThirtySharesTheExistingSlotWithTheColorConverter() throws {
        for limit in PCRefreshLimit.allCases {
            var clock = PCPictureClock(limit)
            XCTAssertNil(clock.videoConversionDeadline)
            clock.delivered(at: 12)
            if limit == .thirty {
                let due = try XCTUnwrap(clock.videoConversionDeadline)
                XCTAssertEqual(due, 12 + clock.wait(at: 12), accuracy: 1e-8)
                XCTAssertEqual(clock.wait(at: due), 0)
            } else {
                XCTAssertNil(clock.videoConversionDeadline)
            }
            clock.reset()
            XCTAssertNil(clock.videoConversionDeadline)
        }
    }

    func testSystemOverlayCoalescesUntilUncoveredWithoutChangingRefreshPreference() {
        for limit in PCRefreshLimit.allCases {
            var clock = PCPictureClock(limit)
            clock.delivered(at: 0)
            clock.systemOverlay = true
            clock.delivered(at: 0.01)
            XCTAssertEqual(clock.wait(at: 0.01), 0.125, accuracy: 1e-8)
            XCTAssertNil(clock.videoConversionDeadline)
            // A duplicate notification or a replacement image must not
            // accidentally restore the full foreground cadence.
            clock.systemOverlay = true
            XCTAssertEqual(clock.wait(at: 0.03), 0.105, accuracy: 1e-8)
            clock.reset()
            XCTAssertEqual(clock.wait(at: 0.04), 0)
            clock.delivered(at: 0.04)
            XCTAssertEqual(clock.wait(at: 0.04), 0.125, accuracy: 1e-8)
            clock.systemOverlay = false
            XCTAssertEqual(clock.wait(at: 0.05), 0)
            clock.delivered(at: 0.05)
            let expected = limit == .automatic ? 0 : 1 / Double(limit.rawValue) - 0.004
            XCTAssertEqual(clock.wait(at: 0.05), expected, accuracy: 1e-8)
            XCTAssertEqual(clock.videoConversionDeadline != nil, limit == .thirty)
        }
    }

    func testDelayedPictureIsLatestAndResetCanWakeIt() throws {
        let b = PCDisplayBuffer()
        let image = try XCTUnwrap(CGContext(data: nil, width: 8, height: 8, bitsPerComponent: 8,
            bytesPerRow: 32, space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)?.makeImage())
        func frame(_ n: UInt32) -> PCEvent {
            .frame(PCFrame(sequence: n, image: image, x: 0, y: 0, visible: true))
        }
        XCTAssertFalse(b.deferPicture())
        XCTAssertTrue(b.offer(.metrics(PCMetrics())))
        XCTAssertFalse(b.deferPicture())
        XCTAssertFalse(b.offer(frame(1)))
        XCTAssertTrue(b.deferPicture())
        XCTAssertFalse(b.offer(frame(2)))
        XCTAssertEqual(b.take()?.frame?.sequence, 2)
        XCTAssertTrue(b.offer(frame(3)))
        XCTAssertTrue(b.deferPicture())
        XCTAssertTrue(b.offer(.displayPending))
        XCTAssertFalse(b.offer(.displayPending))
        XCTAssertFalse(b.offer(frame(4)))
        XCTAssertFalse(b.deferPicture())
        let fresh = try XCTUnwrap(b.take())
        XCTAssertTrue(fresh.invalidated)
        XCTAssertEqual(fresh.frame?.sequence, 4)
        XCTAssertTrue(b.offer(frame(5)))
        XCTAssertTrue(b.deferPicture())
        b.suspend(true)
        XCTAssertNil(b.take())
        XCTAssertFalse(b.deferPicture())
        b.suspend(false)
        XCTAssertTrue(b.offer(frame(6)))
        XCTAssertFalse(b.offer(.displayPending))
    }
}
