import XCTest

final class TouchUITests: XCTestCase {
    @MainActor
    func testContactsReachTheDesktopAndTrackpad() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launch()
        let desktop = app.otherElements["desktop"]
        let pad = app.otherElements["pad"]
        let summary = app.staticTexts["summary"]
        XCTAssertTrue(desktop.waitForExistence(timeout: 8))
        XCTAssertTrue(pad.isHittable)
        desktop.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.05)).tap()
        desktop.twoFingerTap()
        pad.twoFingerTap()
        XCTAssertEqual(summary.label, "D0 U0 W0 drag0 move0")

        desktop.tap()
        XCTAssertEqual(summary.label, "D1 U1 W0 drag0 move0")
        desktop.twoFingerTap()
        XCTAssertEqual(summary.label, "D1 U1 W0 drag0 move0")
        for surface in [desktop, pad] {
            let left = surface.coordinate(withNormalizedOffset: CGVector(dx: 0.24, dy: 0.5))
            let right = surface.coordinate(withNormalizedOffset: CGVector(dx: 0.76, dy: 0.5))
            left.press(forDuration: 0.12, thenDragTo: right)
        }
        XCTAssertEqual(summary.label, "D2 U2 W0 drag1 move1")
    }
}
