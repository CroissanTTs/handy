import XCTest
@testable import OfficeDisplayCore

final class DesktopZoomTests: XCTestCase {
    private let box = CGRect(x: 20, y: 10, width: 320, height: 240)
    private func viewport(_ zoom: DesktopZoom = .init(), stretch: Bool = false) throws -> DesktopViewport {
        try XCTUnwrap(DesktopViewport(desktopWidth: 1280, desktopHeight: 720, in: box,
                                      stretch: stretch, zoom: zoom))
    }

    func testZoomAroundLocalPointKeepsPixelAndClipsHiddenTargets() throws {
        let fit = try viewport()
        XCTAssertEqual(fit.rect, CGRect(x: 20, y: 40, width: 320, height: 180))
        let focus = CGPoint(x: 240, y: 120)
        let at2 = try viewport(fit.zoomed(to: 2, from: focus, to: focus))
        XCTAssertEqual(at2.rect, CGRect(x: -200, y: -40, width: 640, height: 360))
        XCTAssertEqual(at2.visibleRect, box)
        XCTAssertEqual(at2.pixel(at: focus)?.x, fit.pixel(at: focus)?.x)
        XCTAssertEqual(at2.pixel(at: focus)?.y, fit.pixel(at: focus)?.y)
        XCTAssertNil(at2.pixel(at: CGPoint(x: 19, y: 100)))
        let moved = try viewport(at2.zoomed(to: 2, from: focus, to: CGPoint(x: 160, y: 95)))
        XCTAssertEqual(moved.rect.minX, -280, accuracy: 0.0001)
        XCTAssertEqual(moved.rect.minY, -65, accuracy: 0.0001)
        let reset = try viewport(moved.zoomed(to: 1, from: focus, to: .zero))
        XCTAssertEqual(reset.rect, fit.rect)
    }

    func testZoomClampsAtEachEdgeAndCentersShortAxis() throws {
        let corner = try viewport(DesktopZoom(scale: 12, center: CGPoint(x: -2, y: 4)))
        XCTAssertEqual(corner.rect.width, 1280)
        XCTAssertEqual(corner.rect.minX, box.minX)
        XCTAssertEqual(corner.rect.maxY, box.maxY)
        let edge = try XCTUnwrap(corner.position(x: 0, y: 719))
        XCTAssertEqual(corner.pixel(at: edge)?.x, 0)
        XCTAssertEqual(corner.pixel(at: edge)?.y, 719)
        let small = try viewport(DesktopZoom(scale: 1.25, center: .zero))
        XCTAssertEqual(small.rect.minX, box.minX)
        XCTAssertEqual(small.rect.midY, box.midY)
        XCTAssertNil(small.pixel(at: CGPoint(x: 30, y: 11)))
        let stretched = try viewport(DesktopZoom(scale: 1.25, center: .zero), stretch: true)
        XCTAssertEqual(stretched.rect, CGRect(x: 20, y: 10, width: 400, height: 300))
        XCTAssertEqual(try viewport(DesktopZoom(scale: .nan)).rect, try viewport().rect)
        XCTAssertEqual(try viewport(DesktopZoom(scale: 2, center: CGPoint(x: CGFloat.infinity, y: 0))).rect.midX,
                       box.midX)
    }

    func testPinchAndPanStayLocalAndRebaseOnContactChange() throws {
        let origin = try viewport()
        let left = CGPoint(x: 150, y: 120), right = CGPoint(x: 190, y: 120)
        let pinch = try XCTUnwrap(DesktopZoomGesture(viewport: origin, points: [left, right]))
        XCTAssertNil(pinch.update([left]))
        XCTAssertNil(pinch.update([left, right, .zero]))
        XCTAssertNil(pinch.update([left, CGPoint(x: CGFloat.nan, y: 20)]))
        XCTAssertNil(DesktopZoomGesture(viewport: origin, points: [left, left]))
        let zoom = try XCTUnwrap(pinch.update([CGPoint(x: 210, y: 140), CGPoint(x: 130, y: 140)]))
        XCTAssertEqual(zoom.scale, 2, accuracy: 0.001)
        let after = try viewport(zoom)
        let center = CGPoint(x: 170, y: 140)
        XCTAssertEqual(after.pixel(at: center)?.x, origin.pixel(at: CGPoint(x: 170, y: 120))?.x)
        XCTAssertEqual(after.pixel(at: center)?.y, origin.pixel(at: CGPoint(x: 170, y: 120))?.y)
        let pan = try XCTUnwrap(DesktopZoomGesture(viewport: after, points: [center]))
        let translated = try XCTUnwrap(pan.update([CGPoint(x: 150, y: 135)]))
        XCTAssertEqual(translated.scale, 2)
        let final = try viewport(translated)
        XCTAssertEqual(final.rect.minX, after.rect.minX - 20, accuracy: 0.001)
        XCTAssertEqual(final.rect.minY, after.rect.minY - 5, accuracy: 0.001)
    }

    func testEachCornerOnRotatedAndSplitWindows() throws {
        for (w, h) in [(320, 568), (568, 320), (390, 844), (844, 390), (320, 1024), (744, 1133),
                       (1024, 768), (1194, 834), (507, 390), (1366, 1024)] {
            let window = CGRect(x: 0, y: 0, width: w, height: h)
            for fill in [false, true] {
                for scale: CGFloat in [1, 1.5, 2, 4] {
                    for (x, y) in [(0, 0), (3839, 0), (0, 2159), (3839, 2159)] {
                        let zoom = DesktopZoom(scale: scale,
                                               center: CGPoint(x: x == 0 ? 0 : 1, y: y == 0 ? 0 : 1))
                        let v = try XCTUnwrap(DesktopViewport(desktopWidth: 3840, desktopHeight: 2160,
                                                              in: window, stretch: fill, zoom: zoom))
                        let point = try XCTUnwrap(v.position(x: x, y: y))
                        XCTAssertTrue(window.contains(point))
                        XCTAssertEqual(v.pixel(at: point)?.x, x)
                        XCTAssertEqual(v.pixel(at: point)?.y, y)
                        XCTAssertTrue(window.contains(v.visibleRect))
                    }
                }
            }
        }
    }

    func testTouchMouseAndWheelShareZoomedDesktopAndReleaseOutsideWindow() throws {
        let zoom = DesktopZoom(scale: 2, center: CGPoint(x: 1, y: 1))
        let surface = PCTouchGesture.Surface.desktop(width: 1280, height: 720)
        let area = try viewport(zoom)
        let p = try XCTUnwrap(area.position(x: 1279, y: 719))
        let q = try XCTUnwrap(area.position(x: 1215, y: 671))
        let outside = CGPoint(x: box.minX - 1, y: box.midY)
        var finger = PCTouchGesture(surface: surface, bounds: box, zoom: zoom)
        XCTAssertEqual(finger.sample([p], ending: true),
                       [.click(1279, 719, 1, true), .click(1279, 719, 1, false)])
        var drag = PCTouchGesture(surface: surface, bounds: box, zoom: zoom)
        XCTAssertEqual(drag.sample([p]), [])
        XCTAssertEqual(drag.sample([q]), [.click(1279, 719, 1, true), .move(1215, 671)])
        XCTAssertEqual(drag.sample([outside]), [.button(1, false)])
        var mouse = try XCTUnwrap(PCHardwarePointer(surface: surface, bounds: box, zoom: zoom))
        XCTAssertEqual(mouse.press(mask: 2, at: p), [.click(1279, 719, 3, true)])
        XCTAssertEqual(mouse.release(at: p), [.click(1279, 719, 3, false)])
        XCTAssertEqual(mouse.hover(at: outside), [])
        mouse.beginScroll(at: q, continuous: true)
        XCTAssertEqual(mouse.scroll(dx: 0, dy: -24),
                       [.scrollAt(x: 1215, y: 671, vertical: -120, horizontal: 0)])
    }
}
