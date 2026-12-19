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
                XCTAssertEqual(t, Double(i) * interval, accuracy: 0.00001)
                t += 0.0008
                clock.delivered(at: t)
            }
            XCTAssertEqual(clock.wait(at: 10), 0)
            clock.delivered(at: 10)
            XCTAssertEqual(clock.wait(at: 10), interval, accuracy: 0.00001)
            clock.reset()
            XCTAssertEqual(clock.wait(at: 10), 0)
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
