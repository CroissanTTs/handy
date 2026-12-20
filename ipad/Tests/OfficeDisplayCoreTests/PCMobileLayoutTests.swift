import XCTest
import OfficeDisplayCore

final class PCMobileLayoutTests: XCTestCase {
    func testSignalGroupSnapsToNearestAllowedEdgeInPointsAndAvoidsKeyboard() throws {
        let size = CGSize(width: 1080, height: 810)
        let base = PCFloatingPlacement()
        for (x, y, left, bottom) in [(20, 330, true, false), (540, 50, false, false),
                                    (900, 680, false, true), (900, 375, false, true),
                                    (900, 340, false, false), (260, 300, true, false)] {
            let drag = base.movingGroup(by: CGSize(width: x, height: y), in: size)
            let snap = drag.snapped(in: size)
            XCTAssertEqual(snap, snap.snapped(in: size))
            XCTAssertEqual(snap.group.x, left ? 0 : drag.group.x)
            XCTAssertEqual(snap.group.y, left ? drag.group.y : bottom ? 1 : 0)
            for window in [size, CGSize(width: 810, height: 1080), CGSize(width: 736, height: 520)] {
                let box = snap.groupRect(in: window)
                XCTAssertTrue(box.minX == 12 || box.minY == 10 || box.maxY == window.height - 10)
                XCTAssertEqual(box.size, CGSize(width: 104, height: 48))
                XCTAssertFalse(box.intersects(PCMobileStage.disconnect(in: window)))
                for direction in [-1, 1] {
                    let p = snap.movingHandle(by: CGSize(width: 0, height: direction * 2000), in: window)
                    let rail = p.rail(in: window, expanded: true, interactive: true)
                    XCTAssertFalse(box.intersects(rail))
                    XCTAssertFalse(box.intersects(p.flyout(in: window, rail: rail, height: 548)))
                }
            }
        }
        let corner = base.movingGroup(by: CGSize(width: 0, height: 1000), in: size).snapped(in: size)
        let stage = PCMobileStage(size: size, width: 1600, height: 900, floating: true,
                                  placement: corner, shortcutCollapsed: true)
        let box = try XCTUnwrap(stage.floatingGroup)
        XCTAssertFalse(box.intersects(CGRect(x: 6, y: size.height - 50, width: 44, height: 44)))
        XCTAssertEqual(box, corner.groupRect(in: size, shortcutCollapsed: true))
    }

    func testOnlyCollapsedHandleMovesAndExpandedRailAlwaysCenters() throws {
        for size in [CGSize(width: 736, height: 520), CGSize(width: 810, height: 1080),
                     CGSize(width: 1080, height: 810), CGSize(width: 1180, height: 820)] {
            for offset: CGFloat in [-2000, -115, 0, 98, 2000] {
                let place = PCFloatingPlacement().movingHandle(by: CGSize(width: 85, height: offset), in: size)
                let handle = place.rail(in: size, expanded: false, interactive: true)
                XCTAssertEqual(handle.midY, min(size.height - 40, max(40, size.height / 2 + offset)), accuracy: 0.01)
                XCTAssertEqual(handle.maxX, size.width)
                for (send, physical) in [(true, true), (true, false), (false, false)] {
                    let rail = place.rail(in: size, expanded: true, interactive: send, physical: physical)
                    XCTAssertEqual(rail.midY, size.height / 2)
                    XCTAssertEqual(rail, PCFloatingPlacement().rail(in: size, expanded: true,
                                                                  interactive: send, physical: physical))
                    XCTAssertFalse(rail.intersects(PCMobileStage.disconnect(in: size)))
                    XCTAssertEqual(place.flyout(in: size, rail: rail, height: 200).midY, size.height / 2)
                }
                XCTAssertEqual(place.rail(in: size, expanded: false, interactive: true), handle)
            }
        }
    }

    func testFloatingFlyoutsFitBesideTheRailAfterDraggingOrRotation() throws {
        for size in [CGSize(width: 736, height: 520), CGSize(width: 810, height: 1080),
                     CGSize(width: 1080, height: 810), CGSize(width: 1366, height: 1024)] {
            let bounds = CGRect(origin: .zero, size: size)
            for amount in [-size.height, 0, size.height] {
                let place = PCFloatingPlacement().movingHandle(by: CGSize(width: 0, height: amount), in: size)
                XCTAssertEqual(place.groupRect(in: size).width, PCMobileStage.signal.width + PCMobileStage.sessions.width)
                for enabled in [false, true] {
                    let rail = place.rail(in: size, expanded: true, interactive: true, physical: enabled)
                    for height in [180.0, 336, 548] {
                        let panel = place.flyout(in: size, rail: rail, height: height)
                        XCTAssertEqual(panel.maxX, rail.minX - 8)
                        XCTAssertTrue(bounds.insetBy(dx: 8, dy: 8).contains(panel))
                        XCTAssertFalse(panel.intersects(rail))
                        XCTAssertGreaterThanOrEqual(panel.width, 280)
                        XCTAssertEqual(panel.height, min(height, size.height - 24))
                    }
                }
            }
        }
    }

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

    func testFloatingTabletRailsLeaveTheDesktopAndTouchTransformAtFullSize() {
        for size in [CGSize(width: 736, height: 520), CGSize(width: 768, height: 1024),
                     CGSize(width: 810, height: 1080), CGSize(width: 1194, height: 834)] {
            for expanded in [false, true] {
                let stage = PCMobileStage(size: size, width: 1920, height: 1080,
                                          expanded: expanded, floating: true)
                XCTAssertTrue(stage.floating)
                XCTAssertEqual(stage.media, CGRect(origin: .zero, size: size))
                XCTAssertNil(stage.portrait)
                XCTAssertEqual(stage.touchTop, 0)
                XCTAssertNil(stage.touchMedia)
                let rail = PCMobileStage.rail(in: size, expanded: expanded)
                XCTAssertEqual(stage.reservedTouches, rail)
                XCTAssertTrue(stage.media.contains(rail))
                XCTAssertTrue(stage.media.contains(PCMobileStage.signal))
                XCTAssertFalse(rail.intersects(PCMobileStage.signal))
                XCTAssertEqual(rail.midY, size.height / 2)
                XCTAssertGreaterThanOrEqual(rail.width, 44)
                XCTAssertGreaterThanOrEqual(rail.minX, size.width - 90)
                XCTAssertGreaterThanOrEqual(PCMobileStage.signal.height, 44)
                XCTAssertEqual(rail.height, expanded ? 4 * 56 + 27 : 60)
                XCTAssertEqual(stage.floatingDisconnect, expanded ? PCMobileStage.disconnect(in: size) : nil)
            }
        }
        let narrow = PCMobileStage(size: CGSize(width: 248, height: 180), width: 1920, height: 1080,
                                   expanded: true, floating: true)
        XCTAssertFalse(narrow.floating)
    }

    func testPhoneAndSplitWindowsKeepTheSameToolsAndTouchExclusions() throws {
        for (w, h) in [(280, 220), (320, 568), (390, 844), (568, 276), (667, 320),
                       (812, 354), (640, 820), (736, 476), (820, 430)] {
            let size = CGSize(width: w, height: h)
            let bounds = CGRect(origin: .zero, size: size)
            for physical in [true, false] {
                for expanded in [false, true] {
                    let stage = PCMobileStage(size: size, width: 1920, height: 1080,
                                              expanded: expanded, floating: true, physical: physical)
                    XCTAssertTrue(stage.floating)
                    XCTAssertEqual(stage.media, bounds)
                    XCTAssertNil(stage.portrait)
                    let group = try XCTUnwrap(stage.floatingGroup)
                    let rail = try XCTUnwrap(stage.reservedTouches)
                    XCTAssertTrue(bounds.contains(rail) && bounds.contains(group))
                    XCTAssertFalse(group.intersects(rail))
                    if expanded {
                        let exit = try XCTUnwrap(stage.floatingDisconnect)
                        XCTAssertGreaterThanOrEqual(rail.minY - exit.maxY, 16)
                        XCTAssertGreaterThanOrEqual(rail.height, 2 * 44 + 16)
                        let panel = PCFloatingPlacement().flyout(in: size, rail: rail, height: 434)
                        XCTAssertFalse(panel.intersects(group) || panel.intersects(exit))
                        XCTAssertTrue(bounds.contains(panel))
                    } else { XCTAssertNil(stage.floatingDisconnect) }
                }
            }
        }
    }

    func testMovingTabletControlsKeepsBothTouchExclusionsInBoundsAfterRotation() throws {
        let portrait = CGSize(width: 810, height: 1080)
        let start = PCFloatingPlacement()
        let delta = CGSize(width: 1_000, height: 1_100)
        let moved = start.movingGroup(by: delta, in: portrait).movingHandle(by: delta, in: portrait)
        XCTAssertEqual(moved.group, CGPoint(x: 1, y: 1))
        XCTAssertEqual(moved.railY, 1)
        let malformed = CGSize(width: CGFloat.nan, height: CGFloat.infinity)
        XCTAssertEqual(moved.movingHandle(by: malformed, in: portrait).movingGroup(by: malformed, in: portrait), moved)
        for size in [portrait, CGSize(width: 1080, height: 810), CGSize(width: 736, height: 520)] {
            let bounds = CGRect(origin: .zero, size: size)
            for expanded in [true, false] {
                for physical in [true, false] {
                    let stage = PCMobileStage(size: size, width: 1920, height: 1080, expanded: expanded,
                                              floating: true, placement: moved, physical: physical)
                    let group = try XCTUnwrap(stage.floatingGroup)
                    let rail = try XCTUnwrap(stage.reservedTouches)
                    XCTAssertEqual(stage.media, bounds)
                    XCTAssertEqual(group.maxY, size.height - 10)
                    if expanded { XCTAssertEqual(rail.midY, size.height / 2) }
                    else { XCTAssertEqual(rail.maxY, size.height - 10) }
                    XCTAssertTrue(bounds.contains(rail) && bounds.contains(group))
                    XCTAssertFalse(rail.intersects(group))
                    if expanded {
                        let close = try XCTUnwrap(stage.floatingDisconnect)
                        XCTAssertTrue(bounds.contains(close))
                        XCTAssertFalse(group.intersects(close))
                        XCTAssertGreaterThanOrEqual(rail.minY - close.maxY, 16)
                    } else { XCTAssertNil(stage.floatingDisconnect) }
                    XCTAssertFalse(group.intersects(PCMobileStage.signal))
                    if !expanded { XCTAssertFalse(rail.intersects(PCMobileStage.handle(in: size))) }
                }
            }
        }
    }

    func testTabletStageSeparatesTheBarAndRestoresEveryPixelInFullScreen() throws {
        for (w, h) in [(810, 1080), (820, 1180), (1180, 820), (1080, 810), (1024, 768),
                       (744, 1092), (744, 520), (1366, 1024), (1024, 1366)] {
            let size = CGSize(width: w, height: h)
            let bounds = CGRect(origin: .zero, size: size)
            for (columns, rows) in [(1920, 1080), (1728, 1117), (1280, 960), (1080, 1920)] {
                let p = PCMobileStage(size: size, width: columns, height: rows)
                XCTAssertTrue(p.tablet)
                XCTAssertEqual(p.media.minY, 48)
                XCTAssertTrue(bounds.contains(p.media))
                if w < h, rows < columns {
                    let deck = try XCTUnwrap(p.portrait)
                    XCTAssertEqual(deck.media, p.media)
                    XCTAssertEqual(deck.rows, 2)
                    XCTAssertGreaterThanOrEqual(deck.keys.height, 112)
                    XCTAssertGreaterThanOrEqual(deck.pad.height, 118)
                    XCTAssertEqual(deck.dock.maxY, size.height)
                } else {
                    XCTAssertNil(p.portrait)
                    XCTAssertEqual(p.media.maxY, size.height)
                }
                let expanded = PCMobileStage(size: size, width: columns, height: rows, expanded: false)
                XCTAssertEqual(expanded.media, bounds)
                XCTAssertNil(expanded.portrait)
                let browse = PCMobileStage(size: size, width: columns, height: rows, allowPortrait: false)
                XCTAssertNil(browse.portrait)
                XCTAssertEqual(browse.media.maxY, size.height)
                for region in [p.media, expanded.media, browse.media] {
                    let view = try XCTUnwrap(DesktopViewport(desktopWidth: columns, desktopHeight: rows, in: region))
                    for (x, y) in [(0, 0), (columns - 1, 0), (0, rows - 1), (columns - 1, rows - 1)] {
                        let pos = try XCTUnwrap(view.position(x: x, y: y))
                        XCTAssertTrue(region.contains(pos))
                        let hit = try XCTUnwrap(view.pixel(at: pos))
                        XCTAssertEqual(hit.x, x)
                        XCTAssertEqual(hit.y, y)
                    }
                }
            }
        }
        for (w, h) in [(320, 568), (507, 730), (744, 320), (932, 430), (735, 900)] {
            let size = CGSize(width: w, height: h)
            let p = PCMobileStage(size: size, width: 1920, height: 1080)
            XCTAssertFalse(p.tablet)
            XCTAssertEqual(p.portrait, PCMobilePortrait(size: size, width: 1920, height: 1080))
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
