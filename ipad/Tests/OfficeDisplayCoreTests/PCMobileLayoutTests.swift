import XCTest
import OfficeDisplayCore

final class PCMobileLayoutTests: XCTestCase {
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
