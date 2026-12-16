#if os(macOS)
import XCTest
@testable import OfficeDisplayCore

final class MacCaptureGeometryTests: XCTestCase {
    func testRejectsMissingOrInvalidDisplayBounds() {
        for bounds in [CGRect.zero, .null, .infinite,
                       CGRect(x: 0, y: 0, width: -512, height: 256),
                       CGRect(x: CGFloat.nan, y: 0, width: 512, height: 256)] {
            XCTAssertNil(MacCaptureGeometry(displayID: 1, bounds: bounds,
                                             pixelWidth: 1024, pixelHeight: 512, limit: .native))
        }
        XCTAssertNil(MacCaptureGeometry(displayID: 1, bounds: CGRect(x: 0, y: 0, width: 1, height: 1),
                                         pixelWidth: 1024, pixelHeight: 0, limit: .native))
    }

    func testNoUpsamplingOrOverflowForPortraitWideSquareAndOddDisplays() throws {
        let sizes = [1, 73, 720, 1111, 1440, 1920, 2160, 2304, 2777, 3060, 3840, 4096, 4511, 5120, 7680]
        for limit in MacCaptureLimit.allCases {
            for w in sizes {
                for h in sizes {
                    let map = try XCTUnwrap(MacCaptureGeometry(displayID: 1,
                        bounds: CGRect(x: 0, y: 0, width: w, height: h), pixelWidth: w, pixelHeight: h, limit: limit))
                    let x = Int(map.output.width), y = Int(map.output.height)
                    XCTAssertTrue((1...min(w, 4096)).contains(x))
                    XCTAssertTrue((1...min(h, 4096)).contains(y))
                    XCTAssertLessThanOrEqual(x * y, 8_847_360)
                    XCTAssertLessThanOrEqual(abs(x * h - y * w), max(w, h))
                    if limit == .native, max(w, h) <= 4096, w * h <= 8_847_360 { XCTAssertFalse(map.scaled) }
                }
            }
        }
    }

    func testReducedMacDesktopFitsWideAndTallMobileScreensWithoutCropping() throws {
        let limit = try XCTUnwrap(MacCaptureLimit(rawValue: "最高 900p"))
        let cases = [(2880, 1800, 1440, 900), (3840, 2160, 1600, 900),
                     (1800, 2880, 900, 1440), (2560, 1080, 1600, 675), (867, 630, 867, 630)]
        for (width, height, w, h) in cases {
            let bounds = CGRect(x: 11, y: -50, width: width / 2, height: height / 2)
            let map = try XCTUnwrap(MacCaptureGeometry(displayID: 1, bounds: bounds,
                                                        pixelWidth: width, pixelHeight: height, limit: limit))
            XCTAssertEqual(map.output, CGSize(width: w, height: h))
            for viewport in [CGSize(width: 355, height: 735), CGSize(width: 756, height: 329),
                             CGSize(width: 810, height: 1052), CGSize(width: 1080, height: 776)] {
                let safe = CGRect(origin: CGPoint(x: 17, y: 24), size: viewport)
                let layout = try XCTUnwrap(DesktopViewport(desktopWidth: w, desktopHeight: h, in: safe))
                for x in [0, w-1] {
                    for y in [0, h-1] {
                        let point = try XCTUnwrap(layout.position(x: x, y: y))
                        XCTAssertTrue(safe.contains(point))
                        let picked = try XCTUnwrap(layout.pixel(at: point))
                        XCTAssertEqual(picked.x, x)
                        XCTAssertEqual(picked.y, y)
                        let mac = map.displayPoint(x: x, y: y)
                        XCTAssertTrue(bounds.contains(mac))
                        let pixel = map.imagePoint(mac)
                        XCTAssertEqual(pixel.x, CGFloat(x), accuracy: 0.00001)
                        XCTAssertEqual(pixel.y, CGFloat(y), accuracy: 0.00001)
                    }
                }
            }
        }
    }

    func testPreservesNativePixelsOrFitsTheEntireDisplayInsideTheSelectedLimit() throws {
        let cases: [(Int, Int, MacCaptureLimit, Int, Int)] = [
            (3456, 2234, .native, 3456, 2234),
            (4096, 2160, .native, 4096, 2160),
            (3840, 2160, .native, 3840, 2160),
            (5120, 2880, .native, 3840, 2160),
            (2880, 5120, .native, 2160, 3840),
            (5120, 1440, .native, 4096, 1152),
            (6016, 3384, .fullHD, 1920, 1080),
            (2880, 1800, .fullHD, 1728, 1080),
            (1800, 2880, .hd, 720, 1152),
            (3840, 2160, .hd, 1280, 720),
            (937, 641, .hd, 937, 641)
        ]
        for (w, h, limit, ew, eh) in cases {
            let bounds = CGRect(x: -1840, y: 56, width: w / 2, height: h / 2)
            let geometry = try XCTUnwrap(MacCaptureGeometry(displayID: 1, bounds: bounds,
                                                            pixelWidth: w, pixelHeight: h, limit: limit))
            XCTAssertEqual(geometry.output, CGSize(width: ew, height: eh))
            XCTAssertEqual(geometry.scaled, w != ew || h != eh)
            for x in [0, ew / 2, ew - 1] {
                for y in [0, eh / 2, eh - 1] {
                    let point = geometry.displayPoint(x: x, y: y)
                    XCTAssertTrue(bounds.contains(point))
                    let pixel = geometry.imagePoint(point)
                    XCTAssertEqual(pixel.x, CGFloat(x), accuracy: 0.00001)
                    XCTAssertEqual(pixel.y, CGFloat(y), accuracy: 0.00001)
                }
            }
            XCTAssertFalse(CGRect(origin: .zero, size: geometry.output).contains(
                geometry.imagePoint(CGPoint(x: bounds.maxX + 1, y: bounds.midY))))
        }
    }
}
#endif
