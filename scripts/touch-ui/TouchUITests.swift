import XCTest

final class TouchUITests: XCTestCase {
    @MainActor
    private func openStatistics(controller: Bool) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = controller ? ["--rates", "--controller"] : ["--rates"]
        app.launch()
        let button = app.buttons["统计"].firstMatch
        XCTAssertTrue(button.waitForExistence(timeout: 8))
        button.tap()
        let throughput = app.staticTexts["desktop.throughput"].firstMatch
        XCTAssertTrue(throughput.waitForExistence(timeout: 3))
        XCTAssertEqual(throughput.label, "下行 200.0 KB/s · 上行 120 B/s")
        XCTAssertTrue(app.buttons["断开"].firstMatch.isHittable)
        return app
    }

    @MainActor
    func testControllerShowsOnlyChannelRates() {
        let app = openStatistics(controller: true)
        for id in ["desktop.frameRates", "desktop.presentation", "desktop.requestedRate"] {
            XCTAssertFalse(app.staticTexts[id].firstMatch.exists)
        }
        for title in ["左键", "右键", "上滚", "下滚", "快捷键"] {
            XCTAssertTrue(app.buttons[title].firstMatch.isHittable)
        }
        XCTAssertFalse(app.buttons["文件传输"].firstMatch.exists)
        XCTAssertTrue(app.buttons["发送"].firstMatch.exists)
    }

    @MainActor
    func testTextModeOnlyOffersTextInput() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--text"]
        app.launch()
        let send = app.buttons["发送"].firstMatch
        XCTAssertTrue(send.waitForExistence(timeout: 8))
        XCTAssertFalse(send.isEnabled)
        for title in ["触控板", "左键", "右键", "上滚", "下滚", "快捷键", "文件传输"] {
            XCTAssertFalse(app.buttons[title].firstMatch.exists)
        }
        let input = app.textViews.firstMatch.exists ? app.textViews.firstMatch : app.textFields.firstMatch
        XCTAssertTrue(input.isHittable)
        input.tap()
        input.typeText("Handy")
        XCTAssertTrue(send.isEnabled)
        send.tap()
        XCTAssertFalse(send.isEnabled)
        XCTAssertTrue(app.buttons["断开"].firstMatch.isHittable)
    }

    @MainActor
    func testDesktopRatesAndToolbarRemainReachable() {
        let phone = UIDevice.current.userInterfaceIdiom == .phone
        if phone { XCUIDevice.shared.orientation = .portrait }
        defer { if phone { XCUIDevice.shared.orientation = .portrait } }
        let app = openStatistics(controller: false)
        let rates = app.staticTexts["desktop.frameRates"].firstMatch
        XCTAssertTrue(rates.label.contains("其中画面 192.0 KB/s"))
        XCTAssertTrue(rates.label.contains("解码 4.0 帧/秒 · 界面接收 1.6 帧/秒"))
        let presentation = app.staticTexts["desktop.presentation"].firstMatch
        XCTAssertTrue(presentation.label.contains("合并 3 帧"))
        XCTAssertTrue(presentation.label.contains("界面接收 2 帧"))
        if phone {
            XCUIDevice.shared.orientation = .landscapeLeft
            let landscape = NSPredicate { _, _ in
                app.frame.width > app.frame.height && app.frame.contains(app.buttons["发送"].firstMatch.frame)
            }
            let rotated = XCTNSPredicateExpectation(predicate: landscape, object: nil)
            XCTAssertEqual(XCTWaiter.wait(for: [rotated], timeout: 7), .completed)
        }
        XCTAssertTrue(app.buttons["触控板"].firstMatch.isHittable)
        XCTAssertTrue(app.buttons["快捷键"].firstMatch.isHittable)
        XCTAssertTrue(app.buttons["断开"].firstMatch.isHittable)
        XCTAssertTrue(app.frame.contains(app.buttons["发送"].firstMatch.frame))
        if !presentation.isHittable && app.scrollViews.firstMatch.exists { app.scrollViews.firstMatch.swipeUp() }
        XCTAssertTrue(presentation.isHittable)
        app.buttons["统计"].firstMatch.tap()
        XCTAssertFalse(rates.exists)
    }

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
