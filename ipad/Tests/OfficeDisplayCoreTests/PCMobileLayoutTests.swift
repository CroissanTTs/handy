import XCTest
import OfficeDisplayCore

final class PCMobileLayoutTests: XCTestCase {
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
