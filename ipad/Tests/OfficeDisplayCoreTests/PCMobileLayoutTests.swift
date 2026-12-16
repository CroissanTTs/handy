import XCTest
import OfficeDisplayCore

final class PCMobileLayoutTests: XCTestCase {
    func testPortraitUsesExistingLetterboxWithoutShrinkingOrCroppingTheDesktop() throws {
        for (w, h, columns, rows, count) in [(320,568,1920,1080,1), (390,763,1920,1080,2),
            (402,778,1728,1080,2), (507,730,1920,1080,2), (810,1080,1728,1080,2),
            (834,1153,1919,1079,2), (810,1080,1080,1080,0), (780,400,1920,1080,0),
            (279,800,1920,1080,0), (320,490,1920,1080,0), (390,763,0,1080,0)] {
            let size = CGSize(width: w, height: h), bounds = CGRect(origin: .zero, size: size)
            let result = PCMobilePortrait(size: size, width: columns, height: rows)
            if count == 0 { XCTAssertNil(result); continue }
            let p = try XCTUnwrap(result, "\(size)")
            XCTAssertEqual(p.rows, count, "\(size)")
            XCTAssertEqual(p.media.minY, 64)
            XCTAssertEqual(p.media.width, size.width)
            let fit = try XCTUnwrap(DesktopViewport(desktopWidth: columns, desktopHeight: rows, in: bounds))
            let shown = try XCTUnwrap(DesktopViewport(desktopWidth: columns, desktopHeight: rows, in: p.media))
            XCTAssertEqual(fit.rect.size, shown.rect.size)
            XCTAssertTrue(p.media.insetBy(dx: -0.001, dy: -0.001).contains(shown.rect))
            for (x, y) in [(0, 0), (columns-1, 0), (0, rows-1), (columns-1, rows-1)] {
                let position = try XCTUnwrap(shown.position(x: x, y: y))
                let pixel = try XCTUnwrap(shown.pixel(at: position))
                XCTAssertEqual(pixel.x, x)
                XCTAssertEqual(pixel.y, y)
            }
            let bar = try XCTUnwrap(PCMobileToolbar(size: size, desktop: shown.visibleRect, clipboard: true))
            XCTAssertTrue(p.dock.contains(bar.keyboard))
            XCTAssertLessThan(bar.bar.maxY, p.media.minY)
            XCTAssertNil(shown.pixel(at: CGPoint(x: p.pad.midX, y: p.pad.midY)))
            XCTAssertGreaterThanOrEqual(p.pad.height, 84)
            let blocks = [p.media, p.details, p.pad, p.keys, p.dock]
            XCTAssertTrue(blocks.allSatisfy(bounds.contains))
            for (a, b) in zip(blocks, blocks.dropFirst()) { XCTAssertEqual(a.maxY, b.minY) }
        }
    }

    func testDesktopToolbarFitsPortraitLandscapeAndSmallSplitWindows() throws {
        for (width, height) in [(320, 216), (320, 568), (390, 763), (507, 730), (568, 276),
                                (750, 382), (744, 320), (844, 188), (810, 1080), (1080, 810)] {
            let bounds = CGRect(x: 0, y: 0, width: width, height: height)
            for visible in [bounds, try XCTUnwrap(DesktopViewport(desktopWidth: 1920, desktopHeight: 1080,
                                                                 in: bounds)).visibleRect] {
                for clipboard in [true, false] {
                    let layout = try XCTUnwrap(PCMobileToolbar(size: bounds.size, desktop: visible, clipboard: clipboard))
                    XCTAssertTrue(bounds.contains(layout.bar))
                    XCTAssertTrue(bounds.contains(layout.keyboard))
                    XCTAssertLessThanOrEqual(layout.bar.height, 48)
                    XCTAssertFalse(layout.bar.intersects(layout.keyboard))
                    XCTAssertFalse(layout.bar.intersects(CGRect(origin: visible.origin, size: CGSize(width: 44, height: 44))))
                    XCTAssertEqual(layout.keyboard.size, CGSize(width: 48, height: 48))
                    XCTAssertTrue(layout.mouseWidth >= 64)
                    XCTAssertTrue(layout.width >= 44)
                    var total = 3 * layout.width + layout.mouseWidth + layout.status.rawValue
                    if layout.hasPicture { total += layout.width }
                    if layout.hasShortcuts { total += layout.shortcutWidth }
                    if layout.hasClipboard { total += layout.clipboardWidth }
                    XCTAssertEqual(total, layout.bar.width, "Every visible label must fit its own hit area")
                    XCTAssertTrue(clipboard || !layout.hasClipboard)
                    if width >= 560 {
                        XCTAssertTrue(layout.hasShortcuts && layout.hasPicture)
                        XCTAssertEqual(layout.hasClipboard, clipboard)
                        XCTAssertNotEqual(layout.status, .icon)
                    }
                    if width >= 810, visible == bounds {
                        XCTAssertTrue(layout.icons)
                        XCTAssertEqual(layout.status, .summary)
                    }
                }
            }
        }
    }

    func testLandscapeControlsLeaveOneTouchAtTheVisibleDesktopOrigin() throws {
        // Same local bounds, different remote aspect ratios and local crops.
        for (width, height, pixels, stretch, scale, strip, meter) in [
            (750, 382, 1920, false, 1, true, 76),
            (596, 300, 1920, false, 1, false, 164),
            (744, 320, 1920, false, 1, true, 76),
            (844, 390, 1920, false, 1, true, 164),
            (844, 390, 1440, false, 1, true, 76),
            (844, 390, 1440, true, 1, true, 164),
            (844, 390, 1440, false, 2, true, 164),
            (844, 188, 1920, false, 1, false, 164),
            (716, 360, 1920, false, 1, true, 76),
            (716, 360, 3200, false, 1, true, 164),
            (476, 900, 1920, false, 1, false, 164)
        ] {
            let bounds = CGRect(x: 0, y: 0, width: width, height: height)
            let viewport = try XCTUnwrap(DesktopViewport(desktopWidth: pixels, desktopHeight: 1080, in: bounds,
                                                        stretch: stretch, zoom: DesktopZoom(scale: CGFloat(scale))))
            let corner = CGRect(origin: viewport.visibleRect.origin, size: CGSize(width: 44, height: 44))
            for rates in [true, false] {
                let layout = PCMobileLayout(size: bounds.size, expanded: true, pad: false,
                                            reserveExpandedInput: true, compactDesktop: true, showRates: rates,
                                            visibleDesktop: viewport.visibleRect)
                let input = try XCTUnwrap(layout.inputButton)
                XCTAssertEqual(layout.singleRow, strip, "\(bounds) \(viewport.visibleRect)")
                XCTAssertEqual(layout.statusWidth, rates ? CGFloat(meter) : 44, "\(bounds) \(viewport.visibleRect)")
                let occupied = CGRect(origin: layout.panel.origin,
                                      size: CGSize(width: layout.panel.width, height: strip ? 48 : 108))
                XCTAssertFalse(occupied.intersects(corner), "\(bounds) \(viewport.visibleRect)")
                XCTAssertFalse(layout.panel.intersects(input))
                XCTAssertEqual(layout.panel.maxX, bounds.maxX - 8)
                XCTAssertEqual(input.maxX, bounds.maxX - 8)
                XCTAssertEqual(input.height, 48)
            }
        }
    }

    func testSummaryUsesOnlySpareWidthAndKeepsEveryInputTarget() throws {
        for (w, h, pad, expected) in [
            (320, 568, false, 44), (341, 748, false, 44), (342, 748, false, 76),
            (375, 224, false, 76), (390, 763, true, 76), (475, 900, false, 76),
            (476, 900, false, 164), (507, 730, true, 164), (568, 276, false, 164),
            (596, 300, false, 76), (715, 360, false, 76), (716, 360, false, 164),
            (750, 382, false, 164), (744, 320, true, 76), (834, 330, true, 164),
            (844, 188, false, 164), (1194, 834, true, 164)
        ] {
            let size = CGSize(width: w, height: h)
            for expanded in [true, false] {
                let normal = PCMobileLayout(size: size, expanded: expanded, pad: pad,
                                            reserveExpandedInput: true, compactDesktop: true)
                let status = PCMobileLayout(size: size, expanded: expanded, pad: pad,
                                            reserveExpandedInput: true, compactDesktop: true, showRates: true)
                let extend = expected == 164 && expanded
                XCTAssertEqual(status.statusWidth, expanded ? CGFloat(expected) : 44, "size \(size)")
                if expanded {
                    let tools: CGFloat = 5 * 44 + (status.singleRow ? 252 : 0)
                    XCTAssertGreaterThanOrEqual(status.panel.width - tools - status.statusWidth, 30)
                }
                XCTAssertEqual(status.panel.width, normal.panel.width + (extend ? 120 : 0))
                XCTAssertEqual(status.panel.maxX, normal.panel.maxX)
                XCTAssertEqual(status.panel.minY, normal.panel.minY)
                XCTAssertEqual(status.panel.height, normal.panel.height)
                XCTAssertEqual(status.pad, normal.pad)
                XCTAssertEqual(status.inputButton, normal.inputButton)
                XCTAssertEqual(status.foldDraft, normal.foldDraft)
                XCTAssertEqual(status.singleRow, normal.singleRow)
                XCTAssertFalse(status.pad?.intersects(status.panel.insetBy(dx: -7, dy: -7)) ?? false)
                XCTAssertFalse(status.inputButton?.intersects(status.panel) ?? false)
                XCTAssertTrue(CGRect(origin: .zero, size: size).contains(status.panel))
            }
        }
    }

    func testShortDesktopFoldsTheDraftWithoutLosingToolsOrInput() throws {
        for (w, h, rows) in [(320, 216, 0), (568, 276, 2), (595, 300, 2), (596, 300, 1),
                             (750, 382, 1), (844, 188, 1), (834, 1194, 0), (1194, 834, 0)] {
            let size = CGSize(width: w, height: h)
            for withPad in [true, false] {
                let layout = PCMobileLayout(size: size, expanded: true, pad: withPad,
                                            reserveExpandedInput: true, compactDesktop: true)
                let slim = !withPad && rows > 0
                XCTAssertEqual(layout.foldDraft, slim)
                XCTAssertEqual(layout.singleRow, slim && rows == 1)
                if slim {
                    let input = try XCTUnwrap(layout.inputButton)
                    XCTAssertFalse(layout.panel.intersects(input))
                    XCTAssertTrue(CGRect(origin: .zero, size: size).contains(layout.panel))
                    XCTAssertEqual(layout.panel.width, rows == 1 ? 580 : 340)
                }
            }
        }
    }

    func testShortLandscapeKeepsOnlyAKeyboardIconAtTheSameHitSize() throws {
        for pad in [false, true] {
            for expanded in [false, true] {
                for size in [CGSize(width: 568, height: 276), CGSize(width: 750, height: 382),
                             CGSize(width: 812, height: 413)] {
                    let layout = PCMobileLayout(size: size, expanded: expanded, pad: pad, reserveExpandedInput: true)
                    let input = try XCTUnwrap(layout.inputButton)
                    XCTAssertEqual(input.size, CGSize(width: 48, height: 48))
                    XCTAssertEqual(input.maxX, size.width - 8)
                    XCTAssertFalse(layout.pad?.intersects(input) ?? false)
                    XCTAssertFalse(layout.panel.intersects(input))
                }
                for size in [CGSize(width: 402, height: 778), CGSize(width: 1210, height: 777)] {
                    let layout = PCMobileLayout(size: size, expanded: expanded, pad: pad, reserveExpandedInput: true)
                    XCTAssertEqual(layout.inputButton?.width, 92)
                }
            }
        }
    }

    func testExpandedInputReservesSpaceBesideOrAbovePadAndFallsBackToInline() throws {
        for (w,h) in [(320,480), (390,763), (744,320), (568,276), (507,730), (1194,834),
                      (834,1194), (375,224), (320,216), (844,188)] {
            let bounds = CGRect(x: 0, y: 0, width: w, height: h)
            for pad in [true, false] {
                let plain = PCMobileLayout(size: bounds.size, expanded: true, pad: pad)
                let active = PCMobileLayout(size: bounds.size, expanded: true, pad: pad,
                                            reserveExpandedInput: true)
                XCTAssertEqual(active.pad, plain.pad)
                XCTAssertGreaterThanOrEqual(active.panel.height, 164)
                XCTAssertEqual(active.panel.width, plain.panel.width)
                if h <= 224 {
                    XCTAssertNil(active.inputButton)
                    XCTAssertEqual(active.panel, plain.panel)
                    continue
                }
                let input = try XCTUnwrap(active.inputButton)
                XCTAssertTrue(bounds.contains(input))
                XCTAssertFalse(active.panel.intersects(input))
                XCTAssertFalse(active.pad?.intersects(input) ?? false)
                XCTAssertEqual(input.maxX, bounds.maxX - 8)
                XCTAssertEqual(input.height, 48)
                XCTAssertGreaterThanOrEqual(input.width, 48)
            }
        }
    }

    func testPortraitLandscapeAndNarrowPadNeverOverlapOrClipTools() throws {
        for (width, height) in [(320, 480), (390, 763), (744, 320), (568, 276), (507, 730), (834, 1194), (1194, 834)] {
            let bounds = CGRect(x: 0, y: 0, width: width, height: height)
            let layout = PCMobileLayout(size: bounds.size, expanded: true, pad: true)
            let pad = try XCTUnwrap(layout.pad)
            XCTAssertFalse(layout.panel.intersects(pad))
            XCTAssertTrue(bounds.contains(layout.panel))
            XCTAssertTrue(bounds.contains(pad))
            XCTAssertGreaterThanOrEqual(layout.panel.width, 270)
            XCTAssertGreaterThanOrEqual(layout.panel.height, 156)
            XCTAssertGreaterThanOrEqual(pad.width, 248)
            XCTAssertGreaterThanOrEqual(pad.height, 170)
        }
    }

    func testCompactInputLauncherFitsBesideOrAboveTheTrackpad() throws {
        for (width, height) in [(320, 480), (390, 763), (507, 730), (568, 276), (744, 320),
                                (834, 1194), (1194, 834), (375, 224), (320, 216), (844, 188)] {
            let bounds = CGRect(x: 0, y: 0, width: width, height: height)
            for pad in [false, true] {
                let compact = PCMobileLayout(size: bounds.size, expanded: false, pad: pad)
                let input = try XCTUnwrap(compact.inputButton)
                XCTAssertTrue(bounds.contains(input))
                XCTAssertGreaterThanOrEqual(min(input.width, input.height), 44)
                XCTAssertEqual(input.maxX, bounds.maxX - 8)
                XCTAssertFalse(compact.panel.intersects(input))
                XCTAssertFalse(compact.pad?.intersects(input) ?? false)
                if !pad { XCTAssertEqual(input.maxY, bounds.maxY - 8) }
                XCTAssertNil(PCMobileLayout(size: bounds.size, expanded: true, pad: pad).inputButton)
            }
        }
        XCTAssertNil(PCMobileLayout(size: CGSize(width: 80, height: 91), expanded: false, pad: false).inputButton)
    }

    func testKeyboardAndCollapseYieldSpaceForEssentialActions() {
        let keyboard = CGSize(width: 375, height: 224)
        let expanded = PCMobileLayout(size: keyboard, expanded: true, pad: true)
        XCTAssertNil(expanded.pad)
        XCTAssertGreaterThanOrEqual(expanded.panel.height, 170)
        let collapsed = PCMobileLayout(size: keyboard, expanded: false, pad: true)
        XCTAssertNotNil(collapsed.pad)
        XCTAssertLessThanOrEqual(collapsed.panel.width, 50)
        XCTAssertFalse(collapsed.panel.intersects(collapsed.pad ?? .zero))
        XCTAssertNil(PCMobileLayout(size: keyboard, expanded: false, pad: false).pad)
    }
}
