import XCTest

final class TouchUITests: XCTestCase {
    /// Only the isolated, synthetic directory in the simulator supplies these samples.
    @MainActor
    private func recordDirectory(_ app: XCUIApplication, _ name: String) {
        #if targetEnvironment(simulator)
        guard ProcessInfo.processInfo.environment["HANDY_TEST_DIRECTORY_SAMPLES"] == "1",
              app.launchArguments.contains("--directory"), app.state == .runningForeground else { return }
        let bounds = app.frame
        // In landscape the element screenshot can crop the rotated iPad window
        // to the portrait screen bounds. Only use the isolated full-screen fixture.
        let landscape = bounds.width > bounds.height
        if landscape && ProcessInfo.processInfo.environment["HANDY_TEST_FULLSCREEN"] != "1" { return }
        let shot = landscape ? XCUIScreen.main.screenshot() : app.screenshot()
        let size = shot.image.size
        XCTAssertEqual(size.width / size.height, bounds.width / bounds.height, accuracy: 0.01)
        let sample = XCTAttachment(screenshot: shot)
        sample.name = name
        sample.lifetime = .keepAlways
        add(sample)
        #endif
    }

    #if targetEnvironment(simulator)
    // Sample only the isolated fixture, never a connected device or the simulator's whole screen.
    @MainActor
    private func centerColor(_ app: XCUIApplication) throws -> [Int] {
        XCTAssertEqual(app.state, .runningForeground)
        let image = try XCTUnwrap(app.screenshot().image.cgImage)
        let sample = try XCTUnwrap(image.cropping(to: CGRect(x: image.width / 3, y: image.height / 3,
                                                           width: image.width / 3, height: image.height / 3)))
        let context = try XCTUnwrap(CGContext(data: nil, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
                                             space: CGColorSpaceCreateDeviceRGB(),
                                             bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
        context.interpolationQuality = .high
        context.draw(sample, in: CGRect(x: 0, y: 0, width: 1, height: 1))
        let bytes = try XCTUnwrap(context.data).assumingMemoryBound(to: UInt8.self)
        return (0..<3).map { Int(bytes[$0]) }
    }

    @MainActor
    private func expectAppearance(_ app: XCUIApplication, dark: Bool) throws {
        let deadline = Date().addingTimeInterval(3)
        var brightness = 0
        repeat {
            brightness = try centerColor(app).reduce(0, +) / 3
            if dark ? brightness < 110 : brightness > 150 { return }
            RunLoop.current.run(until: Date().addingTimeInterval(0.15))
        } while Date() < deadline
        XCTFail("Unexpected appearance, dark=\(dark), brightness=\(brightness)")
    }

    @MainActor
    private func chooseAppearance(_ app: XCUIApplication, _ title: String, dark: Bool) throws {
        let menu = app.buttons["settings.appearance"].firstMatch
        XCTAssertTrue(menu.waitForExistence(timeout: 4))
        if !menu.isHittable { app.swipeDown() }
        menu.tap()
        let option = app.buttons[title].firstMatch
        XCTAssertTrue(option.waitForExistence(timeout: 3))
        option.tap()
        try expectAppearance(app, dark: dark)
        app.buttons["connection.done"].firstMatch.tap()
    }

    @MainActor
    func testMobileAppearanceFollowsSystemAndPersists() throws {
        continueAfterFailure = false
        let device = XCUIDevice.shared, origin = device.appearance, orientation = device.orientation
        defer { device.appearance = origin; device.orientation = orientation }
        device.orientation = .portrait
        device.appearance = .light
        let app = XCUIApplication()
        app.launchArguments = ["--directory", "--reset-appearance"]
        app.launch()
        let settings = app.buttons["home.settings"].firstMatch
        XCTAssertTrue(settings.waitForExistence(timeout: 8))
        try expectAppearance(app, dark: false)
        settings.tap()
        try chooseAppearance(app, "深色", dark: true)
        try expectAppearance(app, dark: true)
        app.terminate()
        app.launchArguments = ["--directory"]
        app.launch()
        XCTAssertTrue(settings.waitForExistence(timeout: 8))
        try expectAppearance(app, dark: true)
        device.orientation = .landscapeLeft
        device.appearance = .dark
        settings.tap()
        try chooseAppearance(app, "浅色", dark: false)
        try expectAppearance(app, dark: false)
        settings.tap()
        try chooseAppearance(app, "跟随系统", dark: true)
        try expectAppearance(app, dark: true)
        device.appearance = .light
        try expectAppearance(app, dark: false)
        device.appearance = .dark
        try expectAppearance(app, dark: true)
    }

    #endif

    /// The legacy statistics view remains the accessibility and compact fallback.
    @MainActor
    private func openStatistics(controller: Bool) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = controller ? ["--rates", "--controller"] : ["--rates", "--top-tools"]
        app.launch()
        let button = app.buttons["统计"].firstMatch
        XCTAssertTrue(button.waitForExistence(timeout: 8))
        if controller {
            XCTAssertFalse((button.value as? String ?? "").contains("帧/秒"))
        } else {
            let expected = "下行 200.0 KB/s · 上行 120 B/s，界面接收 1.6 帧/秒"
            let sample = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == %@", expected), object: button)
            XCTAssertEqual(XCTWaiter.wait(for: [sample], timeout: 4), .completed)
            XCTAssertTrue([44, 76, 164].contains { abs(CGFloat($0) - button.frame.width) <= 1 })
            if app.frame.width >= 810 { XCTAssertGreaterThanOrEqual(button.frame.width, 163) }
            XCTAssertFalse(button.frame.intersects(app.buttons["断开"].firstMatch.frame.insetBy(dx: 1, dy: 1)))
        }
        button.tap()
        let throughput = app.staticTexts["desktop.throughput"].firstMatch
        XCTAssertTrue(throughput.waitForExistence(timeout: 3))
        XCTAssertEqual(throughput.label, "下行 200.0 KB/s · 上行 120 B/s")
        if app.buttons["完成"].firstMatch.exists && !controller {
            XCTAssertTrue(app.buttons["完成"].firstMatch.isHittable)
        } else {
            XCTAssertTrue(app.buttons["断开"].firstMatch.isHittable)
        }
        return app
    }

    @MainActor
    func testFileLocationsRefreshWithoutRequestsOrStaleUploads() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--files"]
        app.launch()
        func action(_ name: String) -> XCUIElement {
            let button = app.buttons["files." + name].firstMatch
            XCTAssertTrue(button.waitForExistence(timeout: 5), name)
            XCTAssertTrue(button.isHittable, name)
            return button
        }
        let status = app.staticTexts["files.status"].firstMatch
        func message(_ part: String) {
            let check = NSPredicate(format: "label CONTAINS %@", part)
            let match = XCTNSPredicateExpectation(predicate: check, object: status)
            XCTAssertEqual(XCTWaiter.wait(for: [match], timeout: 5), .completed, part)
        }
        message("仅传输目录")
        XCTAssertFalse(app.buttons["files.askAccess"].exists)
        XCTAssertTrue(action("upload").isEnabled)
        action("select").tap()
        action("selectPage").tap()
        let selected = action("downloadSelection")
        XCTAssertTrue(selected.isEnabled)
        XCTAssertTrue(selected.label.contains("2"))
        action("select").tap()
        action("locations").tap()
        message("当前只读")
        XCTAssertFalse(app.buttons["files.upload"].exists)
        let disk = app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "只读合成磁盘")).firstMatch
        XCTAssertTrue(disk.waitForExistence(timeout: 4))
        disk.tap()
        XCTAssertFalse(action("upload").isEnabled)
        action("refresh").tap()
        message("未获文件授权")
        XCTAssertFalse(app.buttons["files.upload"].exists)
        XCTAssertFalse(app.buttons["files.legacy"].exists)
        action("locations").tap()
        message("仅传输目录")
        XCTAssertTrue(action("upload").isEnabled)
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
        XCTAssertFalse(app.buttons["desktop.changeRate"].firstMatch.exists)
        XCTAssertFalse(app.buttons["desktop.zoom"].firstMatch.exists)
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
        for title in ["触控板", "desktop.fullPad", "左键", "右键", "上滚", "下滚", "快捷键", "文件传输"] {
            XCTAssertFalse(app.buttons[title].firstMatch.exists)
        }
        let input = app.textViews.firstMatch.exists ? app.textViews.firstMatch : app.textFields.firstMatch
        XCTAssertTrue(input.isHittable)
        input.tap()
        input.typeText("Handy")
        XCTAssertTrue(send.isEnabled)
        send.tap()
        XCTAssertTrue(app.staticTexts["fixture.textAccepted"].firstMatch.waitForExistence(timeout: 3))
        XCTAssertFalse(send.isEnabled)
        XCTAssertTrue(app.buttons["断开"].firstMatch.isHittable)
    }

    @MainActor
    func testComputerHomeSelectsWithoutCallingAndCanEditOffline() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--directory"]
        app.launch()
        let field = app.buttons["connection.host"].firstMatch
        let ready = app.textFields["connection.filter"].firstMatch
        XCTAssertTrue(ready.waitForExistence(timeout: 8))
        let second = app.buttons.matching(NSPredicate(format: "label CONTAINS %@",
            "Studio Workstation")).firstMatch
        XCTAssertTrue(second.waitForExistence(timeout: 3))
        if !second.isHittable { app.scrollViews.firstMatch.swipeUp() }
        second.tap()
        XCTAssertFalse(app.textFields["connection.host"].firstMatch.exists)
        let connect = app.buttons["connection.connect"].firstMatch
        let mouse = app.buttons["connection.mouse"].firstMatch
        let files = app.buttons["connection.files"].firstMatch
        XCTAssertTrue(connect.waitForExistence(timeout: 4))
        XCTAssertTrue(connect.isHittable && mouse.isHittable && files.isHittable)
        XCTAssertLessThan(connect.frame.maxY, mouse.frame.minY)
        XCTAssertFalse(app.buttons["connection.chooseMode"].exists || app.buttons["home.files"].exists)
        XCTAssertTrue(mouse.frame.maxX < files.frame.minX || mouse.frame.maxY < files.frame.minY)
        let back = app.buttons["connection.back"].firstMatch
        if back.exists { back.tap() }
        let settings = app.buttons["home.settings"].firstMatch
        XCTAssertTrue(settings.waitForExistence(timeout: 3))
        XCTAssertFalse(app.buttons["home.shortcuts"].firstMatch.exists)
        XCTAssertFalse(app.buttons["快捷操作"].firstMatch.exists)
        settings.tap()
        let done = app.buttons["connection.done"].firstMatch
        XCTAssertTrue(done.waitForExistence(timeout: 4))
        app.buttons["settings.picture"].firstMatch.tap()
        let strategy = app.buttons["connection.strategy"].firstMatch
        XCTAssertTrue(strategy.waitForExistence(timeout: 3))
        strategy.tap()
        XCTAssertTrue(app.buttons["视频优先"].firstMatch.waitForExistence(timeout: 3))
        app.buttons["视频优先"].firstMatch.tap()
        XCTAssertTrue(app.buttons["connection.displayRate"].firstMatch.waitForExistence(timeout: 4))
        app.navigationBars.buttons.firstMatch.tap()
        let shortcuts = app.buttons["settings.shortcuts"].firstMatch
        XCTAssertTrue(shortcuts.isHittable)
        shortcuts.tap()
        XCTAssertTrue(app.buttons["保存"].firstMatch.waitForExistence(timeout: 4))
        XCTAssertFalse(app.buttons["执行"].firstMatch.exists)
        XCTAssertFalse(app.buttons["开始录音"].firstMatch.exists)
        app.navigationBars.buttons.firstMatch.tap()
        XCTAssertTrue(done.waitForExistence(timeout: 4))
        done.tap()
        if !connect.waitForExistence(timeout: 1) { second.tap() }
        app.buttons["names.more"].firstMatch.tap()
        let network = app.buttons["connection.network"].firstMatch
        XCTAssertTrue(network.waitForExistence(timeout: 3))
        let profile = app.buttons["connection.picture"].firstMatch
        XCTAssertTrue(profile.isHittable)
        XCTAssertLessThan(profile.frame.maxY, network.frame.minY)
        XCTAssertFalse(field.exists)
        network.tap()
        let address = app.staticTexts["connection.host"].firstMatch
        XCTAssertTrue(address.waitForExistence(timeout: 4))
        XCTAssertEqual(address.label, "studio.invalid")
        XCTAssertTrue(app.switches["connection.preferDirect"].firstMatch.exists)
        XCTAssertFalse(app.alerts.firstMatch.exists)
    }

    @MainActor
    func testReopenPickerAfterLastSelectionKeepsWholeRows() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad)
        continueAfterFailure = false
        let app = XCUIApplication()
        for count in [2, 3] {
            app.launchArguments = ["--session-picker"] + (count == 3 ? ["--three-tabs"] : [])
            app.launch()
            let selector = app.buttons["desktop.sessions"].firstMatch
            let rows = app.buttons.matching(identifier: "sessions.switch")
            let add = app.buttons["sessions.add"].firstMatch
            func show() -> [CGRect] {
                XCTAssertTrue(selector.waitForExistence(timeout: 4))
                selector.tap()
                XCTAssertTrue(add.waitForExistence(timeout: 4))
                XCTAssertEqual(rows.count, count)
                let buttons = rows.allElementsBoundByIndex
                XCTAssertTrue(buttons.allSatisfy { $0.isHittable && $0.frame.height >= 47.5 })
                let frames = buttons.map(\.frame)
                for (a, b) in zip(frames, frames.dropFirst()) {
                    XCTAssertEqual(b.minY - a.maxY, 6, accuracy: 1)
                }
                XCTAssertEqual(add.frame.minY - frames[count - 1].maxY, 8, accuracy: 1)
                return frames
            }
            let before = show()
            XCTAssertTrue(rows.firstMatch.isSelected)
            rows.element(boundBy: count - 1).tap()
            let dismissed = XCTNSPredicateExpectation(predicate: NSPredicate(format: "exists == false"), object: add)
            XCTAssertEqual(XCTWaiter.wait(for: [dismissed], timeout: 4), .completed)
            let after = show()
            XCTAssertTrue(rows.element(boundBy: count - 1).isSelected)
            for (a, b) in zip(before, after) {
                XCTAssertEqual(a.minY, b.minY, accuracy: 1)
                XCTAssertEqual(a.height, b.height, accuracy: 1)
            }
            app.terminate()
        }
    }

    @MainActor
    func testReopenScrollingPickerKeepsLastRowAboveAddButton() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad)
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--session-picker", "--six-tabs"]
        app.launch()
        let selector = app.buttons["desktop.sessions"].firstMatch
        let rows = app.buttons.matching(identifier: "sessions.switch")
        let add = app.buttons["sessions.add"].firstMatch
        XCTAssertTrue(selector.waitForExistence(timeout: 6))
        selector.tap()
        XCTAssertTrue(add.waitForExistence(timeout: 4))
        XCTAssertEqual(rows.count, 6)
        let initial = (0..<5).map { rows.element(boundBy: $0).frame }
        XCTAssertTrue(rows.firstMatch.isSelected)
        let last = rows.element(boundBy: 5)
        XCTAssertFalse(last.isHittable)
        rows.element(boundBy: 3).swipeUp()
        XCTAssertTrue(last.isHittable)
        last.tap()
        let closed = XCTNSPredicateExpectation(predicate: NSPredicate(format: "exists == false"), object: add)
        XCTAssertEqual(XCTWaiter.wait(for: [closed], timeout: 4), .completed)
        selector.tap()
        XCTAssertTrue(add.waitForExistence(timeout: 4))
        XCTAssertTrue(last.isSelected && last.isHittable)
        XCTAssertFalse(rows.firstMatch.isHittable)
        for (index, original) in initial.enumerated() {
            let visible = rows.element(boundBy: index + 1)
            XCTAssertTrue(visible.isHittable)
            XCTAssertEqual(visible.frame.minY, original.minY, accuracy: 1)
            XCTAssertEqual(visible.frame.height, original.height, accuracy: 1)
        }
        XCTAssertEqual(add.frame.minY - last.frame.maxY, 8, accuracy: 1)
    }

    @MainActor
    func testShortcutNamesAndDragOrderSurviveSaving() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--directory", "--sample-shortcuts"]
        app.launch()
        func tap(_ id: String) {
            let button = app.buttons[id].firstMatch
            XCTAssertTrue(button.waitForExistence(timeout: 6), "Missing \(id)")
            if !button.isHittable { app.swipeUp() }
            button.tap()
        }
        func check(_ expected: [String]) {
            let query = app.buttons.matching(identifier: "chord.item")
            let matches = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
                let labels = query.allElementsBoundByIndex.map(\.label)
                return labels.count == expected.count && zip(labels, expected).allSatisfy {
                    $0.hasPrefix($1) && !$0.contains("组合键")
                }
            }, object: nil)
            XCTAssertEqual(XCTWaiter.wait(for: [matches], timeout: 4), .completed,
                           "Unexpected titles or order: \(query.allElementsBoundByIndex.map(\.label))")
        }
        func drag(_ from: Int, onto to: Int) {
            let rows = app.buttons.matching(identifier: "chord.item")
            let start = rows.element(boundBy: from), end = rows.element(boundBy: to)
            XCTAssertTrue(start.isHittable && end.isHittable)
            let x: CGFloat = from < to ? 0.08 : 0.55
            let center = CGVector(dx: x, dy: 0.5)
            let target = CGVector(dx: x, dy: 0.5)
            start.coordinate(withNormalizedOffset: center).press(
                forDuration: 0.55, thenDragTo: end.coordinate(withNormalizedOffset: target),
                withVelocity: .slow, thenHoldForDuration: 0.2)
            XCTAssertFalse(app.textFields["chord.name"].exists)
        }
        tap("home.settings")
        tap("settings.shortcutList")
        check(["Ctrl+C", "我的搜索", "Ctrl+V"])
        XCTAssertFalse(app.descendants(matching: .any)["chord.move"].exists)
        drag(2, onto: 0)
        check(["Ctrl+V", "Ctrl+C", "我的搜索"])
        drag(1, onto: 2)
        check(["Ctrl+V", "我的搜索", "Ctrl+C"])
        tap("Mac")
        check(["⌘+V", "右⌘+C"])
        drag(0, onto: 1)
        check(["右⌘+C", "⌘+V"])
        drag(1, onto: 0)
        check(["⌘+V", "右⌘+C"])
        tap("chord.save")
        tap("settings.shortcutList")
        check(["Ctrl+V", "我的搜索", "Ctrl+C"])
        // Reordering must not consume a tap on the row or prevent a swipe.
        tap("chord.item")
        tap("常用")
        tap("chord.key.124")
        tap("chord.done")
        check(["Ctrl+→", "我的搜索", "Ctrl+C"])
        let row = app.buttons.matching(identifier: "chord.item").element(boundBy: 1)
        row.swipeLeft(velocity: .slow)
        let remove = app.buttons["删除"].firstMatch
        if remove.waitForExistence(timeout: 1) { remove.tap() }
        check(["Ctrl+→", "Ctrl+C"])
        tap("chord.cancel")
        tap("放弃修改")
        tap("settings.shortcutList")
        check(["Ctrl+V", "我的搜索", "Ctrl+C"])
        app.terminate()
        app.launchArguments = ["--rates", "--tablet-keys", "--keep-buttons"]
        app.launch()
        tap("工具栏")
        tap("desktop.quickInput")
        let buttons = app.buttons.matching(identifier: "desktop.savedKey")
        XCTAssertTrue(buttons.firstMatch.waitForExistence(timeout: 5))
        XCTAssertEqual(buttons.allElementsBoundByIndex.map(\.label), ["Ctrl+V", "我的搜索", "Ctrl+C"])
    }

    @MainActor
    func testShortcutPresetsAndOutlineIconsOnIPad() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad)
        continueAfterFailure = false
        let app = XCUIApplication()
        func tap(_ id: String) {
            let button = app.buttons[id].firstMatch
            XCTAssertTrue(button.waitForExistence(timeout: 5), "Missing \(id)")
            if !button.isHittable { app.swipeUp() }
            button.tap()
        }
        func open(_ flag: String) {
            app.launchArguments = ["--directory", flag]
            app.launch()
            tap("home.settings")
            tap("settings.shortcutList")
        }
        let rows = app.buttons.matching(identifier: "chord.item")
        func titles() -> [String] {
            XCTAssertTrue(rows.firstMatch.waitForExistence(timeout: 4))
            return rows.allElementsBoundByIndex.map { String($0.label.prefix(while: { $0 != "，" })) }
        }
        open("--fresh-buttons")
        XCTAssertEqual(titles(), ["系统搜索", "Ctrl+U", "复制", "粘贴", "Tab", "Enter"])
        tap("Mac")
        XCTAssertEqual(titles(), ["Spotlight", "Ctrl+U", "复制", "粘贴", "Tab", "Enter"])
        rows.element(boundBy: 4).tap()
        tap("chord.icon.enter")
        tap("chord.done")
        tap("chord.save")
        tap("settings.shortcutList")
        tap("Mac")
        rows.element(boundBy: 4).tap()
        let chosen = app.buttons["chord.icon.enter"].firstMatch
        XCTAssertTrue(chosen.waitForExistence(timeout: 4) && chosen.isSelected)
        XCTAssertTrue(app.buttons["chord.key.48"].firstMatch.isSelected)
        app.terminate()
        open("--empty-buttons")
        XCTAssertFalse(rows.firstMatch.exists)
        tap("chord.presets")
        tap("chord.preset.48")
        XCTAssertFalse(app.buttons["chord.preset.48"].isEnabled)
        tap("chord.presets.all")
        XCTAssertFalse(app.buttons["chord.presets.all"].isEnabled)
        tap("chord.presets.back")
        XCTAssertEqual(titles(), ["Tab", "系统搜索", "Ctrl+U", "复制", "粘贴", "Enter"])
        tap("chord.cancel")
        tap("放弃修改")
        tap("settings.shortcutList")
        XCTAssertFalse(rows.firstMatch.exists)
    }

    @MainActor
    func testShortcutNameSurvivesKeyboardDismissalInSettings() throws {
        try checkShortcutKeyboard(fromDesktop: false)
    }

    @MainActor
    func testShortcutNameSurvivesKeyboardDismissalOnDesktop() throws {
        try checkShortcutKeyboard(fromDesktop: true)
    }

    @MainActor
    private func checkShortcutKeyboard(fromDesktop: Bool) throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad)
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = fromDesktop ? ["--rates", "--tablet-keys", "--fresh-buttons"] :
            ["--directory", "--fresh-buttons"]
        app.launch()
        func tap(_ id: String) {
            let button = app.buttons[id].firstMatch
            XCTAssertTrue(button.waitForExistence(timeout: 6), "Missing \(id)")
            if !button.isHittable { app.swipeUp() }
            button.tap()
        }
        if fromDesktop {
            tap("工具栏")
            tap("desktop.quickInput")
            tap("desktop.directShortcuts")
        } else {
            tap("home.settings")
            tap("settings.shortcutList")
        }
        tap("chord.add")
        let editor = app.textFields["chord.name"].firstMatch
        XCTAssertTrue(editor.waitForExistence(timeout: 4))
        editor.tap()
        editor.typeText("Alpha")
        let board = app.keyboards.firstMatch
        XCTAssertTrue(board.waitForExistence(timeout: 4), "This test needs the iPad software keyboard")
        XCTAssertFalse(board.frame.intersection(app.frame).isEmpty)
        XCTAssertTrue(app.buttons["chord.hideKeyboard"].exists)
        let collapse = board.buttons.matching(NSPredicate(
            format: "label MATCHES[c] %@", ".*(hide keyboard|dismiss keyboard|隐藏键盘|收起键盘).*")).firstMatch
        if collapse.exists { collapse.tap() }
        else { board.coordinate(withNormalizedOffset: CGVector(dx: 0.965, dy: 0.91)).tap() }
        // UIKit may retain a zero-height keyboard node and local hardware-key
        // focus after the software keyboard hides. Check actual screen coverage.
        let hidden = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            app.keyboards.allElementsBoundByIndex.allSatisfy {
                !$0.exists || $0.frame.intersection(app.frame).isEmpty
            }
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [hidden], timeout: 4), .completed)
        XCTAssertTrue(editor.exists, "Hiding the keyboard also dismissed the editor")
        XCTAssertEqual(editor.value as? String, "Alpha")
        XCTAssertFalse(app.buttons["chord.done"].isEnabled)
        tap("chord.key.59")
        XCTAssertFalse(app.buttons["chord.hideKeyboard"].exists)
        editor.tap()
        editor.typeText("B\n")
        XCTAssertTrue(editor.exists)
        XCTAssertTrue(app.buttons["chord.key.59"].firstMatch.isSelected)
        XCTAssertEqual(editor.value as? String, "AlphaB")
        tap("chord.key.124")
        tap("chord.done")
        XCTAssertTrue(app.buttons["chord.item"].firstMatch.waitForExistence(timeout: 4))
        tap("chord.save")
        XCTAssertTrue(app.buttons[fromDesktop ? "desktop.directShortcuts" : "settings.shortcutList"]
            .firstMatch.waitForExistence(timeout: 4))
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
    }

    @MainActor
    func testShortcutButtonsAreLocalAndEditable() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--directory", "--empty-buttons"]
        app.launch()
        let settings = app.buttons["home.settings"].firstMatch
        XCTAssertTrue(settings.waitForExistence(timeout: 8))
        settings.tap()
        let shortcuts = app.buttons["settings.shortcuts"].firstMatch
        XCTAssertTrue(shortcuts.waitForExistence(timeout: 4))
        recordDirectory(app, "Handy-settings")
        shortcuts.tap()
        let edit = app.buttons["settings.keyButtons"].firstMatch
        XCTAssertTrue(edit.waitForExistence(timeout: 4))
        recordDirectory(app, "Handy-operations")
        edit.tap()
        let mac = app.buttons["Mac"].firstMatch
        XCTAssertTrue(mac.waitForExistence(timeout: 4))
        mac.tap()
        let add = app.buttons["chord.add"].firstMatch
        let commit = app.buttons["chord.save"].firstMatch
        XCTAssertTrue(add.isHittable && commit.isHittable)
        XCTAssertFalse(app.buttons["chord.side"].exists)
        add.tap()
        let side = app.buttons["chord.side"].firstMatch
        side.tap()
        let ctrl = app.buttons["chord.key.62"].firstMatch
        XCTAssertTrue(ctrl.isHittable)
        ctrl.tap()
        let summary = app.staticTexts["chord.keys"].firstMatch
        XCTAssertEqual(summary.label, "右 Ctrl")
        let save = app.buttons["chord.done"].firstMatch
        ctrl.tap()
        XCTAssertFalse(save.isEnabled)
        ctrl.tap()
        let arrows = [123, 126, 125, 124].map { app.buttons["chord.key.\($0)"].firstMatch }
        for (left, right) in zip(arrows, arrows.dropFirst()) {
            XCTAssertTrue(left.isHittable && right.isHittable)
            XCTAssertEqual(left.frame.minY, right.frame.minY, accuracy: 1)
            XCTAssertLessThan(left.frame.maxX, right.frame.minX)
        }
        app.buttons["chord.key.124"].firstMatch.tap()
        app.buttons["chord.key.123"].firstMatch.tap()
        XCTAssertEqual(summary.label, "右 Ctrl + ←")
        XCTAssertFalse(app.buttons["执行"].firstMatch.exists)
        recordDirectory(app, "Handy-buttons")
        save.tap()
        let stored = app.buttons["chord.item"].firstMatch
        XCTAssertTrue(stored.waitForExistence(timeout: 3))
        XCTAssertTrue(stored.label.contains("右 Ctrl + ←"))
        XCTAssertTrue(add.isHittable && commit.isHittable)
        add.tap()
        app.buttons["chord.key.124"].firstMatch.tap()
        save.tap()
        XCTAssertEqual(app.buttons.matching(identifier: "chord.item").count, 2)
        let right = app.buttons.matching(identifier: "chord.item").element(boundBy: 1)
        right.swipeLeft(velocity: .slow)
        let remove = app.buttons["删除"].firstMatch
        if remove.waitForExistence(timeout: 1) { remove.tap() }
        let removed = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            app.buttons.matching(identifier: "chord.item").count == 1
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [removed], timeout: 3), .completed,
                       "Rows after swiping: \(app.buttons.allElementsBoundByIndex.map { $0.label }.joined(separator: " / "))")
        XCTAssertTrue(stored.label.contains("右 Ctrl + ←"))
        commit.tap()
        XCTAssertTrue(edit.waitForExistence(timeout: 4))
        edit.tap()
        XCTAssertTrue(mac.waitForExistence(timeout: 4))
        XCTAssertFalse(stored.exists)
        mac.tap()
        XCTAssertTrue(stored.waitForExistence(timeout: 3))
        stored.tap()
        XCTAssertEqual(summary.label, "右 Ctrl + ←")
        XCTAssertTrue(ctrl.isSelected)
        app.buttons["chord.key.124"].firstMatch.tap()
        XCTAssertEqual(summary.label, "右 Ctrl + →")
        save.tap()
        XCTAssertTrue(stored.waitForExistence(timeout: 3))
        XCTAssertTrue(stored.label.contains("右 Ctrl + →"))
        commit.tap()
        XCTAssertTrue(edit.waitForExistence(timeout: 4))
        XCTAssertTrue(app.buttons["保存"].firstMatch.exists)
        XCTAssertFalse(app.buttons["执行"].firstMatch.exists)
    }

    @MainActor
    func testTabletSelectionKeepsHomeAligned() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad &&
            ProcessInfo.processInfo.environment["HANDY_TEST_FULLSCREEN"] == "1", "Full-screen iPad fixture")
        continueAfterFailure = false
        let device = XCUIDevice.shared
        device.orientation = .portrait
        defer { device.orientation = .portrait }
        let app = XCUIApplication()
        app.launchArguments = ["--directory"]
        app.launch()
        let add = app.buttons["connection.add"].firstMatch
        let connect = app.buttons["connection.connect"].firstMatch
        let search = app.textFields["connection.filter"].firstMatch
        let name = app.staticTexts["connection.tabletTitle"].firstMatch
        let back = app.buttons["connection.back"].firstMatch
        XCTAssertTrue(search.waitForExistence(timeout: 8))
        XCTAssertFalse(connect.exists || back.exists)
        let names = ["Studio Workstation", "Home", "Studio Workstation"]
        for orientation in [UIDeviceOrientation.portrait, .landscapeLeft] {
            device.orientation = orientation
            let ready = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
                (app.frame.width > app.frame.height) == orientation.isLandscape && search.isHittable
            }, object: nil)
            XCTAssertEqual(XCTWaiter.wait(for: [ready], timeout: 7), .completed)
            let anchors = orientation.isLandscape ? [add, search, connect] : [add, search]
            let baseline = anchors.map(\.frame)
            for title in names {
                let row = app.buttons.matching(NSPredicate(format: "label CONTAINS %@", title)).firstMatch
                XCTAssertTrue(row.isHittable)
                row.tap()
                XCTAssertTrue(name.waitForExistence(timeout: 4))
                XCTAssertEqual(name.label, title)
                XCTAssertTrue(connect.isHittable)
                if title == names.first {
                    recordDirectory(app, orientation.isLandscape ? "Handy-selected-wide" : "Handy-selected")
                }
                if !orientation.isLandscape {
                    XCTAssertFalse(add.exists || search.exists)
                    back.tap()
                    XCTAssertTrue(search.waitForExistence(timeout: 4))
                }
                for (element, frame) in zip(anchors, baseline) {
                    let current = element.frame
                    XCTAssertTrue(app.frame.insetBy(dx: -1, dy: -1).contains(current))
                    XCTAssertTrue(element.isHittable)
                    XCTAssertEqual(current.minY, frame.minY, accuracy: 1, "Switching devices shifted the page")
                    XCTAssertEqual(current.minX, frame.minX, accuracy: 1)
                }
            }
        }
    }

    @MainActor
    func testTabletFilterAndSelectionSurviveRotation() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad &&
            ProcessInfo.processInfo.environment["HANDY_TEST_FULLSCREEN"] == "1", "Full-screen iPad fixture")
        continueAfterFailure = false
        let device = XCUIDevice.shared
        device.orientation = .portrait
        defer { device.orientation = .portrait }
        let app = XCUIApplication()
        app.launchArguments = ["--directory"]
        app.launch()
        let filter = app.textFields["connection.filter"].firstMatch
        let field = app.staticTexts["connection.tabletTitle"].firstMatch
        XCTAssertTrue(filter.waitForExistence(timeout: 8))
        XCTAssertFalse(field.exists)
        filter.tap()
        filter.typeText("stu")
        let second = app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "Studio Workstation")).firstMatch
        XCTAssertTrue(second.waitForExistence(timeout: 3))
        device.orientation = .landscapeLeft
        let landscape = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            app.frame.width > app.frame.height && filter.exists
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [landscape], timeout: 7), .completed)
        XCTAssertEqual(filter.value as? String, "stu")
        XCTAssertTrue(second.isHittable, "Search result must be accessible above the landscape keyboard")
        second.tap()
        XCTAssertEqual(field.label, "Studio Workstation")
        let clear = app.buttons["清除搜索"].firstMatch
        XCTAssertTrue(clear.isHittable)
        clear.tap()
        XCTAssertFalse(clear.exists)
        let menu = app.buttons["connection.tablet.scope"].firstMatch
        menu.tap()
        app.buttons["已固定"].firstMatch.tap()
        XCTAssertFalse(second.exists)
        XCTAssertEqual(field.label, "Studio Workstation")
        menu.tap()
        app.buttons["全部设备"].firstMatch.tap()
        XCTAssertTrue(second.waitForExistence(timeout: 3))
        XCTAssertFalse(app.buttons["取消"].firstMatch.exists)
    }

    @MainActor
    func testTabletManualAddressDoesNotConnect() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad)
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--directory"]
        app.launch()
        let add = app.buttons["connection.add"].firstMatch
        XCTAssertTrue(add.waitForExistence(timeout: 8))
        add.tap()
        let address = app.textFields["setup.address"].firstMatch
        XCTAssertTrue(address.waitForExistence(timeout: 4))
        address.tap()
        address.typeText("office-pc")
        app.buttons["setup.continue"].firstMatch.tap()
        let host = app.staticTexts["connection.host"].firstMatch
        XCTAssertTrue(host.waitForExistence(timeout: 4))
        XCTAssertEqual(host.label, "office-pc")
        XCTAssertFalse(app.switches["connection.preferDirect"].exists)
        XCTAssertTrue(app.buttons["connection.connect"].firstMatch.isHittable)
        app.buttons["names.more"].firstMatch.tap()
        app.buttons["connection.network"].firstMatch.tap()
        XCTAssertTrue(app.switches["connection.preferDirect"].firstMatch.waitForExistence(timeout: 4))
        XCTAssertFalse(app.buttons["取消"].exists)
    }

    #if targetEnvironment(simulator)
    @MainActor
    private func checkIdleTimer(_ app: XCUIApplication, covered: Bool = false, resumed: Bool = false,
                                file: StaticString = #filePath, line: UInt = #line) {
        let expected = UIDevice.current.userInterfaceIdiom == .pad ? "held" : "system"
        let probe = app.staticTexts["fixture.idleTimer"].firstMatch
        XCTAssertTrue(probe.waitForExistence(timeout: 5), file: file, line: line)
        let samples = probe.label.components(separatedBy: "/")
        XCTAssertEqual(samples.count, 3, file: file, line: line)
        guard samples.count == 3 else { return }
        XCTAssertEqual(samples[0], expected, "Foreground: \(samples)", file: file, line: line)
        if covered { XCTAssertEqual(samples[1], expected, "Covered: \(samples)", file: file, line: line) }
        XCTAssertEqual(samples[2], resumed ? "system" : "-", "Background: \(samples)", file: file, line: line)
    }

    @MainActor
    func testIdleTimerFollowsForegroundOnDirectory() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--directory", "--idle-timer"]
        app.launch()
        XCTAssertTrue(app.buttons["home.settings"].firstMatch.waitForExistence(timeout: 8))
        checkIdleTimer(app)
        XCUIDevice.shared.press(.home)
        XCTAssertTrue(app.wait(for: .runningBackground, timeout: 5) || app.state == .runningBackgroundSuspended)
        app.activate()
        checkIdleTimer(app, resumed: true)
    }

    @MainActor
    func testNotificationCenterReturnsWithoutParkingPairedDesktop() async throws {
        try await checkNotificationCenter(seconds: 3, typing: false)
    }

    @MainActor
    func testLongNotificationCenterWhileTypingPreservesBar() async throws {
        try await checkNotificationCenter(seconds: 15, typing: true)
    }

    @MainActor
    private func checkNotificationCenter(seconds: Int, typing: Bool) async throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--notification-center", "--mac-peer", "--idle-timer"]
        app.launch()
        let bar = app.buttons["工具栏"].firstMatch
        XCTAssertTrue(bar.waitForExistence(timeout: 8))
        checkIdleTimer(app)
        let finish = app.buttons["desktop.directFinish"].firstMatch
        if typing {
            bar.tap()
            let quick = app.buttons["desktop.quickInput"].firstMatch
            XCTAssertTrue(quick.waitForExistence(timeout: 4))
            quick.tap()
            XCTAssertTrue(finish.waitForExistence(timeout: 4))
            XCTAssertEqual(finish.label, "收起键盘")
        }
        // Launch may include an initial inactive -> active transition.
        let transitions = app.staticTexts["fixture.overlayCount"].firstMatch
        XCTAssertTrue(transitions.waitForExistence(timeout: 4))
        let initial = try XCTUnwrap(Int(transitions.label))
        print("Notification test before overlay count \(initial)")
        // Optional unattended interval before the probe samples UIKit again at loss of focus.
        if !typing, UIDevice.current.userInterfaceIdiom == .pad,
           ProcessInfo.processInfo.environment["HANDY_TEST_LONG_IDLE"] == "1" {
            let start = ProcessInfo.processInfo.systemUptime
            try await Task.sleep(nanoseconds: 125_000_000_000)
            XCTAssertEqual(app.state, .runningForeground)
            XCTAssertEqual(Int(transitions.label), initial)
            XCTAssertFalse(app.staticTexts["fixture.events"].exists)
            print("Untouched foreground desktop: \(ProcessInfo.processInfo.systemUptime - start) s")
        }
        // Exercise real scene notifications. The desktop, input and pairing
        // are local test doubles. Never open or inspect a notification.
        let shell = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        let top = shell.coordinate(withNormalizedOffset: CGVector(dx: 0.32, dy: 0.001))
        // With iPadOS 26 windowing the first pull reveals the app menu.
        if #available(iOS 26, *), UIDevice.current.userInterfaceIdiom == .pad {
            top.press(forDuration: 0.01,
                      thenDragTo: shell.coordinate(withNormalizedOffset: CGVector(dx: 0.32, dy: 0.13)),
                      withVelocity: .fast, thenHoldForDuration: 0)
        }
        top.press(forDuration: 0.01,
                  thenDragTo: shell.coordinate(withNormalizedOffset: CGVector(dx: 0.32, dy: 0.75)),
                  withVelocity: .fast, thenHoldForDuration: 0)
        try await Task.sleep(nanoseconds: UInt64(seconds) * 1_000_000_000)
        let bottom = shell.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 1)).withOffset(CGVector(dx: 0, dy: -3))
        bottom.press(forDuration: 0.01,
                     thenDragTo: shell.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.48)),
                     withVelocity: .fast, thenHoldForDuration: 0)
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 6))
        XCTAssertFalse(app.staticTexts["fixture.returns"].exists)
        let duration = app.staticTexts["fixture.overlayMS"].firstMatch
        XCTAssertTrue(duration.waitForExistence(timeout: 4))
        print("Notification test after overlay count \(transitions.label) duration \(duration.label) ms")
        XCTAssertGreaterThan(try XCTUnwrap(Int(transitions.label)), initial)
        XCTAssertGreaterThanOrEqual(try XCTUnwrap(Int(duration.label)), seconds * 1_000)
        checkIdleTimer(app, covered: true)
        if typing {
            XCTAssertTrue(finish.waitForExistence(timeout: 4))
            XCTAssertEqual(finish.label, "弹出键盘")
            XCTAssertTrue(app.buttons["desktop.foldKeys"].firstMatch.isHittable)
            XCTAssertFalse(app.keyboards.firstMatch.exists)
            finish.tap()
            XCTAssertEqual(finish.label, "收起键盘")
            XCTAssertFalse(app.staticTexts["fixture.directAccepted"].exists)
        } else {
            XCTAssertTrue(bar.isHittable)
            bar.tap()
            XCTAssertTrue(app.buttons["desktop.quickInput"].firstMatch.waitForExistence(timeout: 4))
        }
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
    }
    #endif

    @MainActor
    func testHomeAndReopenPreservesTheDesktopAndEndsTyping() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--idle-timer"]
        app.launch()
        let bar = app.buttons["工具栏"].firstMatch
        let quick = app.buttons["desktop.quickInput"].firstMatch
        let finish = app.buttons["desktop.directFinish"].firstMatch
        XCTAssertTrue(bar.waitForExistence(timeout: 8))
        bar.tap()
        XCTAssertTrue(quick.waitForExistence(timeout: 8))
        quick.tap()
        XCTAssertTrue(finish.waitForExistence(timeout: 4))
        XCUIDevice.shared.press(.home)
        XCTAssertTrue(app.wait(for: .runningBackground, timeout: 5) || app.state == .runningBackgroundSuspended)
        app.activate()
        let returns = app.staticTexts["fixture.returns"].firstMatch
        XCTAssertTrue(returns.waitForExistence(timeout: 6))
        XCTAssertEqual(returns.label, "1")
        #if targetEnvironment(simulator)
        checkIdleTimer(app, resumed: true)
        #endif
        XCTAssertTrue(quick.waitForExistence(timeout: 4))
        XCTAssertTrue(finish.waitForExistence(timeout: 3))
        XCTAssertEqual(finish.label, "弹出键盘")
        XCTAssertTrue(app.buttons["desktop.foldKeys"].firstMatch.isHittable)
        XCTAssertFalse(app.keyboards.firstMatch.exists)
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
        XCTAssertFalse(app.staticTexts["fixture.directAccepted"].exists)
    }

    @MainActor
    func testPhoneKnowsTheSameToolsAndKeepsTheFunctionBarBaseline() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .phone)
        checkToolTargetsAndBarBaseline()
    }

    @MainActor
    func testTabletKnowsTheSameToolsAndKeepsTheFunctionBarBaseline() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad)
        checkToolTargetsAndBarBaseline()
    }

    @MainActor
    private func checkToolTargetsAndBarBaseline() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--ios15-layout", "--fresh-buttons"]
        app.launch()
        let handle = app.buttons["工具栏"].firstMatch
        XCTAssertTrue(handle.waitForExistence(timeout: 8))
        XCTAssertFalse(app.buttons["desktop.disconnect"].exists)
        handle.tap()
        let exit = app.buttons["desktop.disconnect"].firstMatch
        let input = app.buttons["desktop.quickInput"].firstMatch
        XCTAssertTrue(input.waitForExistence(timeout: 4))
        func checkTargets(_ ids: [String], vertical: Bool) {
            var previous: CGRect?
            for id in ids {
                let button = app.buttons["desktop." + id].firstMatch
                XCTAssertTrue(button.isHittable, id)
                XCTAssertFalse(button.label.isEmpty, id)
                let rect = button.frame
                XCTAssertGreaterThanOrEqual(rect.width, 44, id)
                XCTAssertGreaterThanOrEqual(rect.height, 44, id)
                if let previous {
                    XCTAssertEqual(vertical ? previous.midX : previous.midY,
                                   vertical ? rect.midX : rect.midY, accuracy: 1, id)
                    XCTAssertLessThanOrEqual(vertical ? previous.maxY : previous.maxX,
                                             vertical ? rect.minY : rect.minX, id)
                }
                previous = rect
            }
        }
        checkTargets(["picture", "pointingMode", "quickInput"], vertical: true)
        XCTAssertTrue(exit.isHittable && !exit.frame.intersects(handle.frame))
        input.tap()
        let finish = app.buttons["desktop.directFinish"].firstMatch
        XCTAssertTrue(finish.waitForExistence(timeout: 5))
        let tools = ["directShortcuts", "virtualKeyboard", "directVoice", "directFinish"]
        checkTargets(tools, vertical: false)
        XCTAssertEqual(finish.label, "收起键盘")
        // A clean profile must not move the remote cursor while typing.
        let desktop = app.coordinate(withNormalizedOffset: CGVector(dx: 0.42, dy: 0.15))
        desktop.press(forDuration: 0.05, thenDragTo: desktop.withOffset(CGVector(dx: 30, dy: 20)))
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
        finish.tap()
        let collapse = app.buttons["desktop.foldKeys"].firstMatch
        XCTAssertTrue(collapse.waitForExistence(timeout: 4))
        XCTAssertEqual(finish.label, "弹出键盘")
        checkTargets(tools, vertical: false)
        let before = collapse.frame
        collapse.tap()
        let unfold = app.buttons["desktop.unfoldKeys"].firstMatch
        XCTAssertTrue(unfold.waitForExistence(timeout: 4))
        XCTAssertEqual(unfold.frame.midY, before.midY, accuracy: 1)
        XCTAssertEqual(unfold.frame.midX, before.midX, accuracy: 1)
        unfold.tap()
        XCTAssertTrue(collapse.waitForExistence(timeout: 4))
        XCTAssertEqual(collapse.frame.midY, before.midY, accuracy: 1)
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
    }

    @MainActor
    func testTabletCommandVPastesLocalTextIntoTheCurrentComputer() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad &&
            ProcessInfo.processInfo.environment["HANDY_TEST_FULLSCREEN"] == "1", "Full-screen iPad fixture")
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--tablet-keys", "--local-paste"]
        app.launch()
        XCTAssertTrue(app.buttons["工具栏"].firstMatch.waitForExistence(timeout: 8))
        app.typeKey("v", modifierFlags: .command)
        XCTAssertTrue(app.staticTexts["fixture.pasteShortcut"].firstMatch.waitForExistence(timeout: 5))
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
    }

    @MainActor
    func testTabletIOS15PasteAndMouseWorkWhileTheKeyboardIsOpen() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad)
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--tablet-keys", "--local-paste", "--ios15-layout",
                               "--mac-peer", "--keyboard-touch"]
        app.launch()
        let bar = app.buttons["工具栏"].firstMatch
        XCTAssertTrue(bar.waitForExistence(timeout: 8))
        bar.tap()
        app.buttons["desktop.quickInput"].firstMatch.tap()
        let virtual = app.buttons["desktop.virtualKeyboard"].firstMatch
        XCTAssertTrue(virtual.waitForExistence(timeout: 4))
        virtual.tap()
        let paste = app.buttons["computer.paste"].firstMatch
        XCTAssertTrue(paste.waitForExistence(timeout: 5))
        paste.tap()
        XCTAssertTrue(app.staticTexts["fixture.pasteShortcut"].firstMatch.waitForExistence(timeout: 5))
        let finish = app.buttons["desktop.directFinish"].firstMatch
        XCTAssertTrue(finish.isHittable)
        let above = app.coordinate(withNormalizedOffset: CGVector(dx: 0.45, dy: 0.0))
            .withOffset(CGVector(dx: 0, dy: finish.frame.minY * 0.5))
        above.press(forDuration: 0.05, thenDragTo: above.withOffset(CGVector(dx: 50, dy: 35)))
        XCTAssertTrue(app.staticTexts["fixture.events"].firstMatch.waitForExistence(timeout: 4))
        XCTAssertTrue(finish.isHittable)
    }

    @MainActor
    func testTabletDesktopDragCueOncePerGesture() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad)
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--ios15-layout", "--tablet-keys"]
        app.launch()
        XCTAssertTrue(app.buttons["工具栏"].firstMatch.waitForExistence(timeout: 8))
        let badge = app.staticTexts["fixture.dragBadge"].firstMatch
        let finger = app.coordinate(withNormalizedOffset: CGVector(dx: 0.28, dy: 0.5))
        finger.press(forDuration: 0.50)
        XCTAssertFalse(badge.exists)
        let destination = finger.withOffset(CGVector(dx: 148, dy: 36))
        finger.press(forDuration: 0.45, thenDragTo: destination)
        XCTAssertTrue(badge.waitForExistence(timeout: 2))
        XCTAssertEqual(badge.label, "1/1")
        destination.press(forDuration: 0.45, thenDragTo: finger)
        XCTAssertEqual(badge.label, "2/2")
        finger.tap()
        XCTAssertEqual(badge.label, "2/2")
    }

    @MainActor
    func testTabletWindowsResolutionRequests() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad)
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--tablet-keys"]
        app.launch()
        let bar = app.buttons["工具栏"].firstMatch
        XCTAssertTrue(bar.waitForExistence(timeout: 8))
        bar.tap()
        app.buttons["desktop.picture"].firstMatch.tap()
        let options = app.buttons["desktop.resolution"].firstMatch
        XCTAssertTrue(options.waitForExistence(timeout: 4))
        XCTAssertFalse(app.buttons["铺满画面"].exists || app.buttons["放大画面"].exists ||
                       app.buttons["码率上限"].exists)
        options.tap()
        app.buttons["desktop.resolution.1440"].firstMatch.tap()
        let requested = app.staticTexts["fixture.resolution"].firstMatch
        XCTAssertTrue(requested.waitForExistence(timeout: 4))
        XCTAssertEqual(requested.label, "1440x1080")
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
    }

    @MainActor
    func testTabletWindowsKeyboardAndMouseChoicesStayLocal() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad &&
            ProcessInfo.processInfo.environment["HANDY_TEST_FULLSCREEN"] == "1", "Full-screen iPad fixture")
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--tablet-keys"]
        app.launch()
        let bar = app.buttons["工具栏"].firstMatch
        XCTAssertTrue(bar.waitForExistence(timeout: 8))
        bar.tap()
        let mouse = app.buttons["desktop.pointingMode"].firstMatch
        XCTAssertTrue(mouse.waitForExistence(timeout: 4))
        mouse.tap()
        let panel = app.descendants(matching: .any)["desktop.panel.mouse"].firstMatch
        XCTAssertTrue(panel.waitForExistence(timeout: 4))
        XCTAssertLessThan(panel.frame.maxX, mouse.frame.minX)
        XCTAssertLessThan(mouse.frame.minX - panel.frame.maxX, 24)
        let hover = app.buttons["desktop.mouseHover"].firstMatch
        let visibility = app.buttons["desktop.showPointer"].firstMatch
        XCTAssertTrue(hover.isHittable)
        XCTAssertFalse(visibility.exists)
        hover.tap()
        app.buttons["desktop.mode.direct"].firstMatch.tap()
        XCTAssertTrue(visibility.waitForExistence(timeout: 4))
        XCTAssertFalse(hover.exists)
        visibility.tap()
        for index in [0, 2, 1] {
            let choice = app.buttons["desktop.pointerSize.\(index)"].firstMatch
            XCTAssertTrue(choice.isHittable)
            choice.tap()
            XCTAssertTrue(choice.isSelected)
        }
        app.buttons["desktop.mode.mouse"].firstMatch.tap()
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.25, dy: 0.6)).tap()
        XCTAssertFalse(panel.exists)
        let quick = app.buttons["desktop.quickInput"].firstMatch
        XCTAssertTrue(quick.waitForExistence(timeout: 4))
        quick.tap()
        let editor = app.buttons["desktop.directShortcuts"].firstMatch
        let v = app.buttons["desktop.virtualKeyboard"].firstMatch
        let voice = app.buttons["desktop.directVoice"].firstMatch
        let hide = app.buttons["desktop.directFinish"].firstMatch
        XCTAssertTrue(hide.waitForExistence(timeout: 4))
        XCTAssertFalse(app.scrollViews["desktop.directKeys"].exists || app.buttons["desktop.savedKey"].exists)
        XCTAssertTrue(editor.isHittable && v.isHittable && voice.isHittable)
        XCTAssertTrue(editor.frame.maxX <= v.frame.minX && v.frame.maxX <= voice.frame.minX &&
                      voice.frame.maxX <= hide.frame.minX)
        app.typeText("x")
        XCTAssertTrue(app.staticTexts["fixture.directAccepted"].firstMatch.waitForExistence(timeout: 4))
        editor.tap()
        XCTAssertTrue(app.buttons["chord.save"].firstMatch.waitForExistence(timeout: 4))
        XCTAssertTrue(app.buttons["Windows"].firstMatch.isSelected)
        app.buttons["chord.add"].firstMatch.tap()
        app.buttons["chord.key.59"].firstMatch.tap()
        app.buttons["字母"].firstMatch.tap()
        app.buttons["chord.key.8"].firstMatch.tap()
        app.buttons["chord.done"].firstMatch.tap()
        XCTAssertTrue(app.buttons["chord.item"].firstMatch.waitForExistence(timeout: 4))
        app.buttons["chord.save"].firstMatch.tap()
        let copy = app.buttons["desktop.savedKey"].firstMatch
        XCTAssertTrue(copy.waitForExistence(timeout: 4))
        copy.tap()
        XCTAssertTrue(app.staticTexts["fixture.copyShortcut"].firstMatch.waitForExistence(timeout: 4))
        XCTAssertTrue(quick.waitForExistence(timeout: 4))
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
    }

    @MainActor
    func testFloatingTabletToolsKeepDesktopTouchesLocal() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad &&
            ProcessInfo.processInfo.environment["HANDY_TEST_FULLSCREEN"] == "1", "Full-screen iPad fixture")
        continueAfterFailure = false
        let device = XCUIDevice.shared
        device.orientation = .portrait
        defer { device.orientation = .portrait }
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--ios15-layout", "--mac-peer", "--tablet-keys"]
        app.launch()
        let bar = app.buttons["工具栏"].firstMatch
        let signal = app.buttons["desktop.signal"].firstMatch
        let quick = app.buttons["desktop.quickInput"].firstMatch
        let pointer = app.staticTexts["fixture.events"].firstMatch
        XCTAssertTrue(bar.waitForExistence(timeout: 8))
        XCTAssertTrue(signal.isHittable)
        XCTAssertFalse(quick.exists || pointer.exists)
        XCTAssertLessThan(signal.frame.maxX, app.frame.width / 4)
        XCTAssertGreaterThan(bar.frame.minX, app.frame.width * 0.8)
        XCTAssertFalse(app.staticTexts["simulator.invalid"].exists)
        let grip = app.descendants(matching: .any)["desktop.moveGroup"].firstMatch
        XCTAssertFalse(grip.exists)
        XCTAssertFalse(app.buttons["desktop.disconnect"].exists)
        let start = signal.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
        start.press(forDuration: 0.15, thenDragTo: start.withOffset(CGVector(dx: 120, dy: 155)))
        // The nearest edge is the left edge. A vertical displacement remains.
        XCTAssertLessThan(signal.frame.minX, 34)
        XCTAssertGreaterThan(signal.frame.minY, 90)
        let sessions = app.buttons["desktop.sessions"].firstMatch
        XCTAssertTrue(sessions.isHittable)
        let second = sessions.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
        second.press(forDuration: 0.15, thenDragTo: second.withOffset(CGVector(dx: 226, dy: -86)))
        XCTAssertGreaterThan(signal.frame.minX, 180)
        XCTAssertLessThan(signal.frame.minY, 55)
        XCTAssertEqual(sessions.frame.minX, signal.frame.maxX, accuracy: 1)
        let top = signal.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
        top.press(forDuration: 0.16, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.62, dy: 0.90)))
        XCTAssertGreaterThan(signal.frame.minY, app.frame.height - 125)
        XCTAssertLessThan(sessions.frame.maxX, bar.frame.minX)
        XCTAssertFalse(app.staticTexts["fixture.dragBadge"].exists)
        XCTAssertFalse(app.buttons["sessions.add"].exists || app.staticTexts["TCP 往返"].exists)
        let center = bar.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
        center.press(forDuration: 0.15, thenDragTo: center.withOffset(CGVector(dx: 0, dy: -168)))
        XCTAssertLessThan(bar.frame.midY, app.frame.midY - 80)
        XCTAssertFalse(pointer.exists || quick.exists)
        signal.tap()
        let done = app.buttons["关闭连接状态"].firstMatch
        XCTAssertTrue(done.waitForExistence(timeout: 4))
        XCTAssertTrue(app.staticTexts["TCP 往返"].exists)
        XCTAssertTrue(app.staticTexts["下载"].exists)
        XCTAssertTrue(app.staticTexts["接收帧率"].exists)
        XCTAssertFalse(app.buttons["desktop.signalPicture"].exists)
        let diagnostics = app.buttons["desktop.toggleDiagnostics"].firstMatch
        XCTAssertTrue(diagnostics.isHittable)
        diagnostics.tap()
        XCTAssertTrue(diagnostics.label.contains("收起诊断"))
        XCTAssertFalse(app.buttons["调整画面上限"].exists)
        XCTAssertFalse(app.staticTexts["simulator.invalid"].exists)
        done.tap()
        bar.tap()
        let mouse = app.buttons["desktop.pointingMode"].firstMatch
        let picture = app.buttons["desktop.picture"].firstMatch
        XCTAssertTrue(quick.waitForExistence(timeout: 4))
        XCTAssertTrue(quick.isHittable && mouse.isHittable && picture.isHittable)
        XCTAssertLessThanOrEqual(picture.frame.maxY, mouse.frame.minY + 1)
        XCTAssertLessThanOrEqual(mouse.frame.maxY, quick.frame.minY + 1)
        XCTAssertFalse(app.buttons["desktop.rotate"].exists)
        XCTAssertLessThanOrEqual(quick.frame.maxY, bar.frame.minY + 1)
        let exit = app.buttons["desktop.disconnect"].firstMatch
        XCTAssertTrue(exit.isHittable)
        XCTAssertGreaterThanOrEqual(picture.frame.minY - exit.frame.maxY, 16)
        XCTAssertGreaterThan(exit.frame.midX, app.frame.width * 0.85)
        XCTAssertFalse(app.buttons["desktop.more"].exists || app.buttons["desktop.files"].exists)
        XCTAssertFalse(pointer.exists)
        quick.tap()
        let v = app.buttons["desktop.virtualKeyboard"].firstMatch
        let finish = app.buttons["desktop.directFinish"].firstMatch
        XCTAssertTrue(v.waitForExistence(timeout: 4))
        XCTAssertTrue(finish.isHittable)
        XCTAssertFalse(app.staticTexts["选字后立即发送"].exists)
        XCTAssertFalse(app.staticTexts["simulator.invalid"].exists)
        v.tap()
        let cmd = app.buttons["computer.key.55"].firstMatch
        XCTAssertTrue(cmd.waitForExistence(timeout: 4))
        XCTAssertEqual(cmd.label, "左 ⌘ Command")
        cmd.tap()
        XCTAssertTrue(cmd.isSelected)
        app.buttons["computer.key.8"].firstMatch.tap()
        XCTAssertTrue(app.staticTexts["fixture.copyShortcut"].firstMatch.waitForExistence(timeout: 4))
        XCTAssertFalse(cmd.isSelected)
        device.orientation = .landscapeLeft
        let horizontal = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            app.frame.width > app.frame.height && cmd.isHittable && finish.isHittable
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [horizontal], timeout: 7), .completed)
        app.buttons["computer.page"].firstMatch.tap()
        XCTAssertTrue(app.buttons["computer.key.76"].firstMatch.waitForExistence(timeout: 4))
        finish.tap()
        let fold = app.buttons["desktop.foldKeys"].firstMatch
        XCTAssertTrue(fold.waitForExistence(timeout: 4))
        XCTAssertEqual(finish.label, "弹出键盘")
        fold.tap()
        XCTAssertFalse(v.exists)
        let unfold = app.buttons["desktop.unfoldKeys"].firstMatch
        XCTAssertTrue(unfold.isHittable)
        unfold.tap()
        XCTAssertTrue(finish.waitForExistence(timeout: 4))
        finish.tap()
        XCTAssertFalse(fold.exists)
        XCTAssertEqual(finish.label, "收起键盘")
        finish.tap()
        XCTAssertTrue(quick.waitForExistence(timeout: 4))
        bar.tap()
        XCTAssertFalse(quick.exists || exit.exists || pointer.exists)
        XCTAssertTrue(signal.isHittable && bar.isHittable)
    }

    @MainActor
    func testTabletDesktopDockAndFullScreenStayLocal() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad &&
            ProcessInfo.processInfo.environment["HANDY_TEST_FULLSCREEN"] == "1", "Full-screen iPad fixture")
        continueAfterFailure = false
        let device = XCUIDevice.shared
        device.orientation = .portrait
        defer { device.orientation = .portrait }
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--tablet-keys", "--top-tools"]
        app.launch()
        let copy = app.buttons["desktop.portrait.copy"].firstMatch
        let quick = app.buttons["desktop.quickInput"].firstMatch
        let batch = app.buttons["desktop.batch"].firstMatch
        let voice = app.buttons["desktop.voice"].firstMatch
        let pointer = app.staticTexts["fixture.events"].firstMatch
        let bar = app.buttons["工具栏"].firstMatch
        XCTAssertTrue(copy.waitForExistence(timeout: 8))
        XCTAssertTrue(app.buttons["desktop.portrait.selectAll"].firstMatch.isHittable)
        XCTAssertTrue(quick.isHittable && batch.isHittable && voice.isHittable)
        XCTAssertTrue(quick.frame.maxX <= batch.frame.minX + 1 && batch.frame.maxX <= voice.frame.minX + 1)
        copy.tap()
        XCTAssertTrue(app.staticTexts["fixture.copyShortcut"].firstMatch.waitForExistence(timeout: 3))
        app.buttons["手势"].firstMatch.tap()
        XCTAssertTrue(app.buttons["完成"].firstMatch.waitForExistence(timeout: 3))
        app.buttons["完成"].firstMatch.tap()
        bar.tap()
        XCTAssertFalse(quick.exists || copy.exists)
        XCTAssertGreaterThan(bar.frame.midY, app.frame.midY - 80)
        bar.tap()
        XCTAssertTrue(batch.waitForExistence(timeout: 3))
        XCTAssertFalse(pointer.exists)
        device.orientation = .landscapeLeft
        let files = app.buttons["desktop.files"].firstMatch
        let picture = app.buttons["desktop.picture"].firstMatch
        let landscape = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            app.frame.width > app.frame.height && !batch.exists && quick.exists && files.exists
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [landscape], timeout: 7), .completed)
        XCTAssertTrue(picture.isHittable && quick.isHittable && files.isHittable)
        XCTAssertLessThan(picture.frame.maxX, quick.frame.minX)
        XCTAssertLessThanOrEqual(quick.frame.maxX, files.frame.minX + 1)
        XCTAssertFalse(voice.exists || copy.exists)
        quick.tap()
        XCTAssertTrue(app.buttons["desktop.directFinish"].firstMatch.waitForExistence(timeout: 3))
        XCTAssertFalse(app.buttons["批量输出"].exists)
        XCTAssertFalse(pointer.exists)
    }

    @MainActor
    func testTabletVoiceAndBatchOnlySendConfirmedText() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad &&
            ProcessInfo.processInfo.environment["HANDY_TEST_FULLSCREEN"] == "1", "Full-screen iPad fixture")
        continueAfterFailure = false
        let device = XCUIDevice.shared
        device.orientation = .portrait
        defer { device.orientation = .portrait }
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--ios15-layout", "--top-tools"]
        app.launch()
        let voice = app.buttons["desktop.voice"].firstMatch
        let batch = app.buttons["desktop.batch"].firstMatch
        let accepted = app.staticTexts["fixture.textAccepted"].firstMatch
        XCTAssertTrue(voice.waitForExistence(timeout: 8))
        voice.tap()
        let confirm = app.buttons["确认发送"].firstMatch
        XCTAssertTrue(confirm.waitForExistence(timeout: 4))
        XCTAssertFalse(confirm.isEnabled || app.alerts.firstMatch.exists)
        app.buttons["关闭"].firstMatch.tap()
        XCTAssertTrue(batch.waitForExistence(timeout: 4))
        batch.tap()
        let draft = app.textViews["desktop.legacyDraft"].firstMatch
        let send = app.buttons["发送"].firstMatch
        XCTAssertTrue(draft.waitForExistence(timeout: 4))
        draft.typeText("Handy")
        device.orientation = .landscapeLeft
        let rotated = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            app.frame.width > app.frame.height && draft.isHittable && send.isHittable
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [rotated], timeout: 7), .completed)
        XCTAssertEqual(draft.value as? String, "Handy")
        XCTAssertFalse(accepted.exists || app.staticTexts["fixture.events"].exists)
        if app.keyboards.firstMatch.exists { XCTAssertFalse(app.keyboards.firstMatch.frame.intersects(send.frame)) }
        send.tap()
        XCTAssertTrue(accepted.waitForExistence(timeout: 3))
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
    }

    @MainActor
    func testIOS15WindowsInvitationRequiresReviewAndOnlyPinsTheAddress() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--setup", "--ios15-layout"]
        app.launch()
        let add = app.buttons["connection.add"].firstMatch
        XCTAssertTrue(add.waitForExistence(timeout: 8))
        func checkTarget(_ item: XCUIElement) {
            XCTAssertTrue(item.waitForExistence(timeout: 4))
            XCTAssertGreaterThanOrEqual(item.frame.height, 43.5, item.identifier)
            XCTAssertGreaterThanOrEqual(item.frame.width, 43.5, item.identifier)
            XCTAssertTrue(item.isHittable, item.identifier)
        }
        checkTarget(add)
        add.tap()
        let invitation = app.buttons["setup.invitation"].firstMatch
        checkTarget(invitation)
        invitation.tap()
        let link = app.secureTextFields["setup.link"].firstMatch
        XCTAssertTrue(link.waitForExistence(timeout: 4))
        XCTAssertTrue(app.buttons["setup.scan"].firstMatch.exists)
        XCTAssertTrue(app.buttons["setup.nearby"].firstMatch.exists)
        // Synthetic QR text only. Never tap Scan, Discover or Connect.
        link.tap()
        link.typeText("lanremote://add?host=127.0.0.1&port=47989&fp=" + String(repeating: "ab", count: 32))
        let review = app.buttons["核对链接"].firstMatch
        if !review.isHittable { app.scrollViews.firstMatch.swipeUp() }
        review.tap()
        let use = app.buttons["setup.use"].firstMatch
        XCTAssertTrue(use.waitForExistence(timeout: 4))
        XCTAssertTrue(app.staticTexts["127.0.0.1"].firstMatch.exists)
        use.tap()
        let host = app.staticTexts["connection.host"].firstMatch
        XCTAssertTrue(host.waitForExistence(timeout: 5))
        XCTAssertEqual(host.label, "127.0.0.1")
        XCTAssertTrue(app.buttons["取消二维码"].firstMatch.exists)
        let route = app.switches["connection.preferDirect"].firstMatch
        let pin = app.buttons["connection.pinHost"].firstMatch
        func openOptions() {
            app.buttons["names.more"].firstMatch.tap()
            app.buttons["connection.network"].firstMatch.tap()
            XCTAssertTrue(route.waitForExistence(timeout: 3))
        }
        func closeOptions() {
            let back = app.buttons["connection.back"].firstMatch
            back.tap()
            back.tap()
        }
        openOptions()
        XCTAssertEqual(route.value as? String, "0")
        route.coordinate(withNormalizedOffset: CGVector(dx: 0.95, dy: 0.5)).tap()
        XCTAssertEqual(route.value as? String, "1")
        closeOptions()
        checkTarget(pin)
        if add.exists { XCTAssertFalse(pin.frame.insetBy(dx: 1, dy: 1).intersects(add.frame)) }
        if pin.label != "取消固定" { pin.tap() }
        XCTAssertEqual(pin.label, "取消固定")
        checkTarget(app.buttons["connection.connect"].firstMatch)
        checkTarget(app.buttons["connection.files"].firstMatch)
        let mouse = app.buttons["connection.mouse"].firstMatch
        checkTarget(mouse)
        XCTAssertTrue(mouse.isEnabled)
        XCTAssertEqual(mouse.label, "鼠标与键盘")
        XCTAssertFalse(app.buttons["connection.switch"].exists)
        XCTAssertTrue(app.buttons["connection.connect"].firstMatch.isEnabled)
        app.terminate()
        app.launchArguments = ["--setup"]
        app.launch()
        let row = app.buttons["connection.tabletComputer"].firstMatch
        XCTAssertTrue(row.waitForExistence(timeout: 8))
        row.tap()
        XCTAssertTrue(host.waitForExistence(timeout: 8))
        XCTAssertEqual(host.label, "127.0.0.1")
        openOptions()
        XCTAssertEqual(route.value as? String, "0")
        closeOptions()
        XCTAssertFalse(app.buttons["取消二维码"].firstMatch.exists)
        XCTAssertEqual(pin.label, "取消固定")
        pin.tap()
        XCTAssertEqual(pin.label, "固定这台电脑")
    }

    @MainActor
    func testCompactInputIsUnavailableWhenViewing() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--view"]
        app.launch()
        let toolbar = app.buttons["工具栏"].firstMatch
        XCTAssertTrue(toolbar.waitForExistence(timeout: 8))
        XCTAssertFalse(app.buttons["desktop.pointingMode"].exists)
        XCTAssertFalse(app.buttons["desktop.fullPad"].exists)
        XCTAssertFalse(app.buttons["快捷键"].exists)
        XCTAssertFalse(app.buttons["desktop.quickInput"].exists)
        XCTAssertFalse(app.buttons["desktop.more"].exists)
        toolbar.tap()
        XCTAssertTrue(app.buttons["desktop.picture"].firstMatch.isHittable)
        XCTAssertTrue(app.buttons["desktop.disconnect"].firstMatch.isHittable)
        XCTAssertEqual(toolbar.label, "收起工具栏")
        XCTAssertGreaterThanOrEqual(toolbar.frame.width, 44)
        XCTAssertGreaterThanOrEqual(toolbar.frame.height, 44)
        XCTAssertFalse(app.buttons["desktop.quickInput"].exists)
        XCTAssertFalse(app.buttons["desktop.directStart"].exists)
        XCTAssertFalse(app.buttons["desktop.actions"].exists)
    }

    @MainActor
    func testCompactInputAvoidsThePadWhileResizing() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--controller", "--input-sizes"]
        app.launch()
        let toolbar = app.buttons["工具栏"].firstMatch
        let quick = app.buttons["desktop.quickInput"].firstMatch
        let resize = app.buttons["fixture.resize"].firstMatch
        XCTAssertTrue(toolbar.waitForExistence(timeout: 8))
        toolbar.tap()
        XCTAssertTrue(quick.waitForExistence(timeout: 3))
        let left = app.buttons["左键"].firstMatch
        let right = app.buttons["右键"].firstMatch
        for (step, narrow) in [true, false, true].enumerated() {
            if step > 0 {
                XCTAssertTrue(resize.isHittable)
                resize.tap()
            }
            let size = NSPredicate(format: "value == %@", narrow ? "narrow" : "wide")
            let changed = XCTNSPredicateExpectation(predicate: size, object: resize)
            XCTAssertEqual(XCTWaiter.wait(for: [changed], timeout: 3), .completed, "Resize step \(step)")
            XCTAssertTrue(quick.isHittable)
            XCTAssertTrue(left.isHittable && right.isHittable)
            XCTAssertEqual(quick.frame.width, narrow ? 48 : 92, accuracy: 1)
            for item in [toolbar, left, right] { XCTAssertFalse(item.frame.intersects(quick.frame)) }
        }
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
    }

    /// Exercise the alternate top toolbar separately from the default floating rail.
    @MainActor
    func testCompactInputDraftAcrossOrientationChanges() throws {
        try checkDraftRotation(legacy: false)
    }

    @MainActor
    func testIOS15MenuKeepsOrderAndDraftDuringRotation() throws {
        try checkDraftRotation(legacy: true)
    }

    @MainActor
    private func checkDraftRotation(legacy: Bool) throws {
        continueAfterFailure = false
        let rotates = UIDevice.current.userInterfaceIdiom == .phone ||
            ProcessInfo.processInfo.environment["HANDY_TEST_FULLSCREEN"] == "1"
        try XCTSkipUnless(rotates, "Use the full-screen fixture to exercise physical iPad rotation")
        let device = XCUIDevice.shared
        let initial = device.orientation
        defer { device.orientation = initial == .unknown ? .portrait : initial }
        device.orientation = .portrait
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--top-tools", "--compact"] + (legacy ? ["--ios15-layout"] : [])
        app.launch()
        let toolbar = app.buttons["工具栏"].firstMatch
        XCTAssertTrue(toolbar.waitForExistence(timeout: 8))
        toolbar.tap()
        let quick = app.buttons["desktop.quickInput"].firstMatch
        XCTAssertTrue(quick.waitForExistence(timeout: 4))
        quick.tap()
        let keyboard = app.buttons["虚拟键盘"].firstMatch
        let batch = app.buttons["批量输出"].firstMatch
        let voice = app.buttons["语音输入"].firstMatch
        XCTAssertTrue(batch.waitForExistence(timeout: 4))
        XCTAssertLessThanOrEqual(keyboard.frame.maxY, batch.frame.minY + 1)
        XCTAssertLessThanOrEqual(batch.frame.maxY, voice.frame.minY + 1)
        batch.tap()
        let send = app.buttons["发送"].firstMatch
        // The confirmation dialog may still be dismissing when the tap returns.
        // Wait for the sender before resolving the SwiftUI editor type.
        XCTAssertTrue(send.waitForExistence(timeout: 4))
        let draft = legacy ? app.textViews["desktop.legacyDraft"].firstMatch :
            (app.textViews.firstMatch.exists ? app.textViews.firstMatch : app.textFields.firstMatch)
        XCTAssertTrue(draft.waitForExistence(timeout: 4))
        draft.typeText("Handy")
        for landscape in [true, false] {
            device.orientation = landscape ? .landscapeLeft : .portrait
            let ready = NSPredicate { _, _ in
                (app.frame.width > app.frame.height) == landscape && toolbar.isHittable &&
                    send.isHittable && app.frame.contains(send.frame) && draft.isHittable
            }
            let settled = XCTNSPredicateExpectation(predicate: ready, object: nil)
            XCTAssertEqual(XCTWaiter.wait(for: [settled], timeout: 7), .completed)
            XCTAssertEqual(draft.value as? String, "Handy")
            XCTAssertFalse(app.staticTexts["fixture.textAccepted"].exists)
            if app.keyboards.firstMatch.exists {
                XCTAssertFalse(app.keyboards.firstMatch.frame.intersects(send.frame))
            }
        }
        send.tap()
        XCTAssertTrue(app.staticTexts["fixture.textAccepted"].firstMatch.waitForExistence(timeout: 3))
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
    }

    @MainActor
    func testShortcutsHideInputUseTargetKeysAndClearModifiers() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--top-tools"]
        app.launch()
        let launch = app.buttons["快捷键"].firstMatch
        let quick = app.buttons["desktop.quickInput"].firstMatch
        let events = app.staticTexts["fixture.events"].firstMatch
        XCTAssertTrue(launch.waitForExistence(timeout: 8))
        XCTAssertTrue(quick.isHittable)
        launch.tap()
        let copy = app.buttons["shortcut.copy"].firstMatch
        XCTAssertTrue(copy.waitForExistence(timeout: 3))
        XCTAssertTrue(copy.label.contains("Ctrl+C"))
        XCTAssertFalse(quick.exists)
        XCTAssertFalse(app.buttons["发送"].exists)
        XCTAssertFalse(events.exists)
        let save = app.buttons["shortcut.save"].firstMatch
        let explorer = app.buttons["shortcut.explorer"].firstMatch
        XCTAssertTrue(explorer.label.contains("Win+E"))
        XCTAssertGreaterThan(explorer.frame.width, copy.frame.width * 2)
        XCTAssertGreaterThanOrEqual(copy.frame.height, 44)
        XCTAssertGreaterThan(save.frame.minY, copy.frame.minY)
        copy.tap()
        XCTAssertTrue(events.waitForExistence(timeout: 3))
        XCTAssertEqual(events.label, "4")
        app.buttons["按键"].firstMatch.tap()
        let shift = app.buttons["shortcut.modifier.16"].firstMatch
        XCTAssertTrue(shift.waitForExistence(timeout: 3))
        shift.tap()
        XCTAssertEqual(events.label, "4")
        app.buttons["常用"].firstMatch.tap()
        app.buttons["按键"].firstMatch.tap()
        let tab = app.buttons["shortcut.key.9"].firstMatch
        XCTAssertTrue(tab.waitForExistence(timeout: 3))
        tab.tap()
        XCTAssertEqual(events.label, "6")
        shift.tap()
        tab.tap()
        XCTAssertEqual(events.label, "10")
        tab.tap()
        XCTAssertEqual(events.label, "12")
        app.buttons["收起快捷键"].firstMatch.tap()
        XCTAssertTrue(quick.waitForExistence(timeout: 3))
        XCTAssertTrue(launch.isHittable)
        XCTAssertEqual(events.label, "12")
    }

    @MainActor
    func testLandscapeToolsRestoreBatchDraftOnDemand() {
        continueAfterFailure = false
        let device = XCUIDevice.shared
        let initial = device.orientation
        defer { device.orientation = initial == .unknown ? .portrait : initial }
        device.orientation = .landscapeLeft
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--top-tools", "--short-toolbar"]
        app.launch()
        let quick = app.buttons["desktop.quickInput"].firstMatch
        let toolbar = app.buttons["工具栏"].firstMatch
        let keys = app.buttons["快捷键"].firstMatch
        let send = app.buttons["发送"].firstMatch
        XCTAssertTrue(quick.waitForExistence(timeout: 8))
        XCTAssertEqual(quick.frame.width, 48, accuracy: 1)
        XCTAssertFalse(send.exists)
        XCTAssertTrue(keys.isHittable)
        XCTAssertEqual(keys.frame.midY, toolbar.frame.midY, accuracy: 2)
        func batch() {
            quick.tap()
            let open = app.buttons["批量输出"].firstMatch
            XCTAssertTrue(open.waitForExistence(timeout: 4))
            open.tap()
            XCTAssertTrue(send.waitForExistence(timeout: 4))
        }
        batch()
        let field = app.textFields.firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: 3))
        field.typeText("Handy")
        toolbar.tap()
        XCTAssertFalse(send.exists)
        toolbar.tap()
        XCTAssertTrue(quick.waitForExistence(timeout: 3))
        batch()
        XCTAssertTrue(send.isEnabled)
        XCTAssertFalse(app.staticTexts["fixture.textAccepted"].exists)
        send.tap()
        XCTAssertTrue(app.staticTexts["fixture.textAccepted"].firstMatch.waitForExistence(timeout: 3))
    }

    @MainActor
    func testMacShortcutsAndCompactHeight() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--controller", "--input-sizes", "--ios15-layout"]
        app.launch()
        let quick = app.buttons["desktop.quickInput"].firstMatch
        XCTAssertTrue(quick.waitForExistence(timeout: 8))
        XCTAssertTrue(quick.isHittable)
        XCTAssertFalse(quick.frame.intersects(app.buttons["发送"].firstMatch.frame))
        app.buttons["快捷键"].firstMatch.tap()
        let copy = app.buttons["shortcut.copy"].firstMatch
        XCTAssertTrue(copy.waitForExistence(timeout: 3))
        XCTAssertTrue(copy.label.contains("⌘C"))
        XCTAssertTrue(copy.isHittable)
        XCTAssertFalse(quick.exists)
        XCTAssertFalse(app.buttons["shortcut.explorer"].exists)
        let close = app.buttons["收起快捷键"].firstMatch
        XCTAssertTrue(close.isHittable)
        XCTAssertFalse(close.frame.intersects(copy.frame))
        close.tap()
        XCTAssertTrue(quick.waitForExistence(timeout: 3))
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
    }

    @MainActor
    func testLocalPointerSizeAndFileMenu() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--top-tools"]
        app.launch()
        let more = app.buttons["desktop.more"].firstMatch
        XCTAssertTrue(more.waitForExistence(timeout: 8))
        let mode = app.buttons["desktop.pointingMode"].firstMatch
        more.tap()
        XCTAssertFalse(app.buttons["文件传输"].exists || app.buttons["desktop.toggleHardware"].exists)
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.18, dy: 0.84)).tap()
        for name in ["精细（小）", "醒目（大）", "标准"] {
            mode.tap()
            let sizes = app.buttons["光标大小"].firstMatch
            XCTAssertTrue(sizes.waitForExistence(timeout: 3))
            sizes.tap()
            let choice = app.buttons[name].firstMatch
            XCTAssertTrue(choice.waitForExistence(timeout: 3))
            choice.tap()
            let update = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == %@", name), object: mode)
            XCTAssertEqual(XCTWaiter.wait(for: [update], timeout: 3), .completed)
            XCTAssertFalse(app.staticTexts["fixture.events"].exists)
        }
    }

    @MainActor
    func testCompactInputShortcutsPreserveDraftAndDoNotStartRecording() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--top-tools", "--compact"]
        app.launch()
        let toolbar = app.buttons["工具栏"].firstMatch
        let quick = app.buttons["desktop.quickInput"].firstMatch
        XCTAssertTrue(toolbar.waitForExistence(timeout: 8))
        XCTAssertTrue(quick.isHittable)
        func select(_ title: String) {
            XCTAssertTrue(quick.waitForExistence(timeout: 4))
            XCTAssertTrue(quick.isHittable)
            XCTAssertGreaterThanOrEqual(quick.frame.height, 44)
            XCTAssertGreaterThanOrEqual(quick.frame.width, 44)
            XCTAssertFalse(quick.frame.intersects(toolbar.frame))
            quick.tap()
            let action = app.buttons[title].firstMatch
            XCTAssertTrue(action.waitForExistence(timeout: 3))
            action.tap()
        }
        let pad = UIDevice.current.userInterfaceIdiom == .pad
        if pad {
            // The compact iPad bar goes straight into typing. The older
            // phone toolbar still exposes its own input menu.
            XCTAssertFalse(quick.frame.intersects(toolbar.frame))
            quick.tap()
        } else {
            select("虚拟键盘")
        }
        let finish = app.buttons["desktop.directFinish"].firstMatch
        XCTAssertTrue(finish.waitForExistence(timeout: 4))
        finish.tap()
        // Both platforms keep the function bar after dismissing the IME.
        // Don't cover its voice button with a menu bearing the same label.
        let voice = app.buttons["desktop.directVoice"].firstMatch
        XCTAssertTrue(voice.waitForExistence(timeout: 4))
        XCTAssertTrue(voice.isHittable)
        XCTAssertEqual(voice.label, "语音输入")
        voice.tap()
        XCTAssertTrue(app.buttons["确认发送"].firstMatch.waitForExistence(timeout: 3))
        XCTAssertFalse(app.buttons["确认发送"].firstMatch.isEnabled)
        XCTAssertFalse(app.alerts.firstMatch.exists)
        app.buttons["关闭"].firstMatch.tap()
        if pad {
            XCTAssertFalse(app.staticTexts["fixture.events"].exists)
            XCTAssertFalse(app.staticTexts["fixture.textAccepted"].exists)
            // Batch input is separate from the direct keyboard on iPad.
            directTyping(ios15: false)
            return
        }
        select("批量输出")
        let send = app.buttons["发送"].firstMatch
        XCTAssertTrue(send.waitForExistence(timeout: 4))
        let draft = app.textViews.firstMatch.exists ? app.textViews.firstMatch : app.textFields.firstMatch
        draft.typeText("Handy")
        toolbar.tap()
        select("批量输出")
        XCTAssertTrue(send.waitForExistence(timeout: 4))
        XCTAssertTrue(send.isEnabled)
        XCTAssertFalse(app.staticTexts["fixture.textAccepted"].exists)
        send.tap()
        XCTAssertTrue(app.staticTexts["fixture.textAccepted"].firstMatch.waitForExistence(timeout: 3))
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
    }

    @MainActor
    func testDirectKeysStayAttachedAcrossRotation() throws {
        continueAfterFailure = false
        let device = XCUIDevice.shared
        let original = device.orientation
        device.orientation = .portrait
        defer { device.orientation = original.isValidInterfaceOrientation ? original : .portrait }
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--top-tools"]
        app.launch()
        let quick = app.buttons["desktop.quickInput"].firstMatch
        if UIDevice.current.userInterfaceIdiom == .pad {
            let bar = app.buttons["工具栏"].firstMatch
            XCTAssertTrue(bar.waitForExistence(timeout: 8))
            bar.tap()
        }
        XCTAssertTrue(quick.waitForExistence(timeout: 8))
        let hasDock = app.buttons["desktop.batch"].firstMatch.exists
        quick.tap()
        if !hasDock && UIDevice.current.userInterfaceIdiom != .pad { app.buttons["虚拟键盘"].firstMatch.tap() }
        let live = app.textFields["desktop.directField"].firstMatch
        let finish = app.buttons["desktop.directFinish"].firstMatch
        XCTAssertTrue(finish.waitForExistence(timeout: 4))
        XCTAssertFalse(app.staticTexts["选字后立即发送"].exists)
        XCTAssertFalse(live.exists && live.isHittable)
        #if targetEnvironment(simulator)
        // A freshly created simulator can cover the input accessory with
        // the system's one-time QuickPath tutorial. Match that screen only.
        let tutorial = app.staticTexts.matching(NSPredicate(
            format: "label BEGINSWITH %@", "Speed up your typing by sliding your finger"
        )).firstMatch
        if tutorial.waitForExistence(timeout: 1) {
            let next = app.buttons["Continue"].firstMatch
            XCTAssertTrue(next.isHittable)
            next.tap()
        }
        #endif
        let v = app.buttons["desktop.virtualKeyboard"].firstMatch
        XCTAssertTrue(v.isHittable)
        v.tap()
        let tab = app.buttons["computer.key.48"].firstMatch
        let events = app.staticTexts["fixture.events"].firstMatch
        XCTAssertTrue(tab.waitForExistence(timeout: 4))
        let available = XCTNSPredicateExpectation(predicate: NSPredicate(format: "hittable == true"), object: tab)
        XCTAssertEqual(XCTWaiter.wait(for: [available], timeout: 4), .completed)
        XCTAssertTrue(tab.isHittable)
        XCTAssertFalse(events.exists)
        XCTAssertFalse(quick.exists)
        for (landscape, count) in [(true, "2"), (false, "4")] {
            device.orientation = landscape ? .landscapeLeft : .portrait
            let ready = NSPredicate { _, _ in
                (app.frame.width > app.frame.height) == landscape && tab.isHittable &&
                    finish.isHittable && app.frame.contains(finish.frame)
            }
            let settled = XCTNSPredicateExpectation(predicate: ready, object: nil)
            XCTAssertEqual(XCTWaiter.wait(for: [settled], timeout: 7), .completed)
            XCTAssertFalse(tab.frame.intersects(finish.frame))
            XCTAssertGreaterThanOrEqual(tab.frame.height, 44)
            tab.tap()
            XCTAssertTrue(events.waitForExistence(timeout: 3))
            XCTAssertEqual(events.label, count)
        }
        let escape = app.buttons["computer.key.53"].firstMatch
        XCTAssertTrue(escape.isHittable)
        escape.tap()
        XCTAssertEqual(events.label, "6")
        finish.tap()
        XCTAssertTrue(app.buttons["desktop.foldKeys"].firstMatch.waitForExistence(timeout: 4))
        XCTAssertTrue(quick.waitForExistence(timeout: 4))
        XCTAssertFalse(live.exists)
        XCTAssertFalse(tab.exists)
        XCTAssertEqual(events.label, "6")
    }

    @MainActor
    func testDirectTypingKeepsSeparateDraft() {
        directTyping(ios15: false)
    }

    @MainActor
    func testIOS15DraftSurvivesDirectTyping() {
        directTyping(ios15: true)
    }

    @MainActor
    private func directTyping(ios15: Bool) {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--text"] + (ios15 ? ["--ios15-layout"] : [])
        app.launch()
        let start = app.buttons["desktop.directStart"].firstMatch
        XCTAssertTrue(start.waitForExistence(timeout: 8))
        if ios15 { XCTAssertTrue(app.textViews["desktop.legacyDraft"].firstMatch.exists) }
        let draft = app.textViews.firstMatch.exists ? app.textViews.firstMatch : app.textFields.firstMatch
        draft.tap()
        draft.typeText("Handy")
        XCTAssertFalse(app.staticTexts["fixture.textAccepted"].exists)
        start.tap()
        let live = app.textFields["desktop.directField"].firstMatch
        XCTAssertTrue(live.waitForExistence(timeout: 3))
        XCTAssertFalse(app.buttons["desktop.directBackward"].exists)
        XCTAssertFalse(app.buttons["directKey.tab"].exists)
        XCTAssertFalse(app.scrollViews["desktop.directKeys"].exists)
        live.tap()
        live.typeText("x")
        XCTAssertTrue(app.staticTexts["fixture.directAccepted"].firstMatch.waitForExistence(timeout: 3))
        app.buttons["desktop.directFinish"].firstMatch.tap()
        let send = app.buttons["发送"].firstMatch
        XCTAssertTrue(send.waitForExistence(timeout: 3))
        XCTAssertTrue(send.isEnabled)
        send.tap()
        XCTAssertTrue(app.staticTexts["fixture.textAccepted"].firstMatch.waitForExistence(timeout: 3))
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
    }

    @MainActor
    func testPortraitKeysMapThePeerAndStayOutOfMouseInput() {
        continueAfterFailure = false
        let app = XCUIApplication()
        if UIDevice.current.userInterfaceIdiom == .phone { XCUIDevice.shared.orientation = .portrait }
        for mac in [false, true] {
            app.launchArguments = ["--rates", "--top-tools", "--portrait-keys"] + (mac ? ["--mac-peer"] : [])
            app.launch()
            let copy = app.buttons["desktop.portrait.copy"].firstMatch
            XCTAssertTrue(copy.waitForExistence(timeout: 8))
            XCTAssertTrue(copy.label.contains(mac ? "⌘C" : "Ctrl+C"))
            XCTAssertFalse(app.buttons["desktop.portrait.save"].firstMatch.exists)
            copy.tap()
            XCTAssertTrue(app.staticTexts["fixture.copyShortcut"].firstMatch.waitForExistence(timeout: 3))
            XCTAssertFalse(app.staticTexts["fixture.events"].firstMatch.exists)
            let mouse = app.buttons["desktop.pointingMode"].firstMatch
            mouse.tap()
            app.buttons["使用触控"].firstMatch.tap()
            XCTAssertFalse(copy.exists)
            mouse.tap()
            app.buttons["使用鼠标"].firstMatch.tap()
            XCTAssertTrue(copy.waitForExistence(timeout: 3))
            let right = app.buttons["右键"].firstMatch
            XCTAssertTrue(right.isHittable)
            right.tap()
            let pointer = app.staticTexts["fixture.events"].firstMatch
            XCTAssertTrue(pointer.waitForExistence(timeout: 3))
            XCTAssertEqual(pointer.label, "2")
            app.terminate()
        }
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
        // Mobile diagnostics show the requested rate. Only macOS still
        // exposes a change-rate menu here. Mobile's picker lives in Settings.
        let request = app.staticTexts["desktop.requestedRate"].firstMatch
        XCTAssertTrue(request.waitForExistence(timeout: 3))
        XCTAssertEqual(request.label, "请求画面上限 2048 kbps")
        XCTAssertFalse(app.buttons["desktop.changeRate"].exists)
        XCTAssertFalse(app.staticTexts["fixture.rate"].exists)
        let done = app.buttons["完成"].firstMatch
        if done.exists && !phone {
            XCTAssertTrue(presentation.exists)
            done.tap()
            XCTAssertTrue(app.buttons["desktop.files"].firstMatch.waitForExistence(timeout: 3))
            XCTAssertTrue(app.buttons["desktop.pointingMode"].firstMatch.isHittable)
            XCTAssertTrue(app.buttons["快捷键"].firstMatch.isHittable)
            XCTAssertTrue(app.buttons["断开"].firstMatch.isHittable)
            XCTAssertTrue(app.buttons["统计"].firstMatch.isHittable)
            XCTAssertFalse(rates.exists || app.staticTexts["fixture.events"].exists)
            return
        }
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
        let summary = app.buttons["统计"].firstMatch
        XCTAssertTrue(summary.isHittable)
        XCTAssertEqual(summary.value as? String, "下行 200.0 KB/s · 上行 120 B/s，界面接收 1.6 帧/秒")
        XCTAssertFalse(summary.frame.intersects(app.buttons["断开"].firstMatch.frame.insetBy(dx: 1, dy: 1)))
        summary.tap()
        XCTAssertFalse(rates.exists)
    }

    @MainActor
    func testPictureLimitChangesFromSettings() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--directory"]
        app.launch()
        let settings = app.buttons["home.settings"].firstMatch
        XCTAssertTrue(settings.waitForExistence(timeout: 8))
        settings.tap()
        let picture = app.buttons["settings.picture"].firstMatch
        XCTAssertTrue(picture.waitForExistence(timeout: 4))
        picture.tap()
        let limit = app.buttons["connection.displayRate"].firstMatch
        XCTAssertTrue(limit.waitForExistence(timeout: 4))
        for rate in ["512 kbps", "2048 kbps"] {
            limit.tap()
            let choice = app.buttons[rate].firstMatch
            XCTAssertTrue(choice.waitForExistence(timeout: 4))
            choice.tap()
            let updated = XCTNSPredicateExpectation(
                predicate: NSPredicate(format: "value CONTAINS %@ OR label CONTAINS %@", rate, rate), object: limit
            )
            XCTAssertEqual(XCTWaiter.wait(for: [updated], timeout: 4), .completed,
                           "Picker label=\(limit.label), value=\(String(describing: limit.value))")
        }
    }

    @MainActor
    func testHardwareIsOptInFromHome() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad)
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--directory", "--hide-hardware"]
        app.launch()
        let settings = app.buttons["home.settings"].firstMatch
        XCTAssertTrue(settings.waitForExistence(timeout: 8))
        settings.tap()
        app.buttons["settings.keyboard"].firstMatch.tap()
        let show = app.switches["settings.showHardware"].firstMatch
        XCTAssertTrue(show.waitForExistence(timeout: 4))
        XCTAssertEqual(show.value as? String, "0")
        // Form exposes the whole row as a switch. Hit the trailing switch itself.
        show.coordinate(withNormalizedOffset: CGVector(dx: 1, dy: 0.5)).withOffset(CGVector(dx: -26, dy: 0)).tap()
        let changed = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            show.value as? String == "1"
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [changed], timeout: 3), .completed)
        app.terminate()
        app.launchArguments = ["--rates", "--tablet-keys"]
        app.launch()
        let bar = app.buttons["工具栏"].firstMatch
        XCTAssertTrue(bar.waitForExistence(timeout: 8))
        bar.tap()
        let key = app.buttons["desktop.hardwareKeyboard"].firstMatch
        XCTAssertTrue(key.waitForExistence(timeout: 4))
        XCTAssertEqual(key.value as? String, "已关闭")
        XCTAssertFalse(key.frame.intersects(app.buttons["desktop.quickInput"].firstMatch.frame))
        app.terminate()
        app.launchArguments = ["--directory", "--hide-hardware"]
        app.launch()
        XCTAssertTrue(settings.waitForExistence(timeout: 8))
    }

    @MainActor
    func testMouseDefaultLocalBrowseAndPhysicalKeyboardAccess() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--top-tools"]
        app.launch()
        let mode = app.buttons["desktop.pointingMode"].firstMatch
        XCTAssertTrue(mode.waitForExistence(timeout: 8))
        XCTAssertEqual(mode.label, "使用鼠标")
        let area = app.coordinate(withNormalizedOffset: CGVector(dx: 0.24, dy: 0.53))
        let events = app.staticTexts["fixture.events"].firstMatch
        mode.tap()
        app.buttons["使用触控"].firstMatch.tap()
        XCTAssertEqual(mode.label, "使用触控")
        mode.tap()
        app.buttons["使用鼠标"].firstMatch.tap()
        let picture = app.buttons["desktop.picture"].firstMatch
        if !picture.exists { app.buttons["desktop.more"].firstMatch.tap() }
        picture.tap()
        app.buttons["desktop.zoom"].firstMatch.tap()
        area.tap()
        area.press(forDuration: 0.30, thenDragTo: area.withOffset(CGVector(dx: 69, dy: 24)))
        let badge = app.staticTexts["fixture.dragBadge"].firstMatch
        XCTAssertFalse(badge.exists)
        XCTAssertFalse(events.exists)
        app.buttons["desktop.zoomReset"].firstMatch.tap()
        XCTAssertTrue(mode.waitForExistence(timeout: 3))
        XCTAssertEqual(mode.label, "使用鼠标")
        XCTAssertFalse(app.buttons["desktop.hardwareKeyboard"].exists)
        XCTAssertFalse(app.buttons["desktop.toggleHardware"].exists)
        area.tap()
        XCTAssertTrue(events.waitForExistence(timeout: 3))
        XCTAssertEqual(events.label, "2")
        area.press(forDuration: 0.30, thenDragTo: area.withOffset(CGVector(dx: 68, dy: 27)))
        XCTAssertGreaterThanOrEqual(Int(events.label) ?? 0, 5)
        XCTAssertTrue(badge.waitForExistence(timeout: 3))
        XCTAssertEqual(badge.label, "1/1")
    }

    @MainActor
    func testFullPadClicksWithoutShowingTheEditorOrFloatingPad() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--top-tools"]
        app.launch()
        let mode = app.buttons["desktop.pointingMode"].firstMatch
        XCTAssertTrue(mode.waitForExistence(timeout: 8))
        XCTAssertTrue(mode.isHittable)
        XCTAssertEqual(mode.label, "使用鼠标")
        let more = app.buttons["desktop.more"].firstMatch
        more.tap()
        app.buttons["触控板与体感"].firstMatch.tap()
        app.buttons["desktop.floatingPad"].firstMatch.tap()
        let pad = app.buttons["触控板"].firstMatch
        XCTAssertTrue(pad.waitForExistence(timeout: 3))
        XCTAssertTrue(app.buttons["左键"].firstMatch.isHittable)
        pad.tap()
        XCTAssertTrue(mode.waitForExistence(timeout: 3))
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
        more.tap()
        app.buttons["触控板与体感"].firstMatch.tap()
        app.buttons["desktop.fullPad"].firstMatch.tap()
        let exit = app.buttons["desktop.fullPadDone"].firstMatch
        XCTAssertTrue(exit.waitForExistence(timeout: 3))
        XCTAssertFalse(mode.exists)
        XCTAssertFalse(app.buttons["发送"].firstMatch.exists)
        XCTAssertFalse(app.buttons["左键"].firstMatch.exists)
        let finger = app.coordinate(withNormalizedOffset: CGVector(dx: 0.18, dy: 0.65))
        finger.tap()
        let events = app.staticTexts["fixture.events"].firstMatch
        XCTAssertTrue(events.waitForExistence(timeout: 3))
        XCTAssertEqual(events.label, "2")
        let cues = app.staticTexts["fixture.holds"].firstMatch
        XCTAssertFalse(cues.exists)
        finger.press(forDuration: 0.45)
        XCTAssertTrue(cues.waitForExistence(timeout: 2))
        XCTAssertEqual(cues.label, "1")
        XCTAssertEqual(events.label, "2")
        let badge = app.staticTexts["fixture.dragBadge"].firstMatch
        XCTAssertFalse(badge.exists)
        finger.press(forDuration: 0.32, thenDragTo: finger.withOffset(CGVector(dx: 90, dy: 0)))
        XCTAssertEqual(cues.label, "2")
        XCTAssertTrue(badge.waitForExistence(timeout: 3))
        XCTAssertEqual(badge.label, "1/1")
        XCTAssertGreaterThanOrEqual(Int(events.label) ?? 0, 5)
        exit.tap()
        XCTAssertTrue(mode.waitForExistence(timeout: 3))
        XCTAssertEqual(mode.label, "使用鼠标")
    }

    @MainActor
    func testControllerHoldDelayDoesNotSendAStationaryPress() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--controller"]
        app.launch()
        let start = app.buttons["desktop.fullPad"].firstMatch
        XCTAssertTrue(start.waitForExistence(timeout: 8))
        start.tap()
        let close = app.buttons["desktop.fullPadDone"].firstMatch
        XCTAssertTrue(close.waitForExistence(timeout: 4))
        let finger = app.coordinate(withNormalizedOffset: CGVector(dx: 0.18, dy: 0.65))
        let cues = app.staticTexts["fixture.holds"].firstMatch
        finger.press(forDuration: 0.34)
        XCTAssertFalse(cues.exists)
        finger.press(forDuration: 0.70)
        XCTAssertTrue(cues.waitForExistence(timeout: 2))
        XCTAssertEqual(cues.label, "1")
        XCTAssertFalse(app.staticTexts["fixture.events"].exists)
        let badge = app.staticTexts["fixture.dragBadge"].firstMatch
        XCTAssertFalse(badge.exists)
        finger.press(forDuration: 0.70, thenDragTo: finger.withOffset(CGVector(dx: 90, dy: 0)))
        XCTAssertTrue(badge.waitForExistence(timeout: 2))
        XCTAssertEqual(badge.label, "1/1")
        close.tap()
        XCTAssertTrue(start.waitForExistence(timeout: 3))
    }

    @MainActor
    func testLocalZoomSuspendsInputUntilDone() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["--rates", "--top-tools"]
        app.launch()
        let zoom = app.buttons["desktop.zoom"].firstMatch
        let more = app.buttons["desktop.more"].firstMatch
        func openPicture() {
            XCTAssertTrue(more.waitForExistence(timeout: 8))
            let picture = app.buttons["desktop.picture"].firstMatch
            if !picture.exists { more.tap() }
            XCTAssertTrue(picture.waitForExistence(timeout: 3))
            picture.tap()
            XCTAssertTrue(zoom.waitForExistence(timeout: 3))
        }
        openPicture()
        zoom.tap()
        let value = app.staticTexts["desktop.zoomValue"].firstMatch
        XCTAssertTrue(value.waitForExistence(timeout: 3))
        XCTAssertEqual(value.label, "200%")
        XCTAssertFalse(app.buttons["发送"].firstMatch.exists)
        app.buttons["放大"].firstMatch.tap()
        XCTAssertEqual(value.label, "250%")
        let point = app.coordinate(withNormalizedOffset: CGVector(dx: 0.25, dy: 0.54))
        point.press(forDuration: 0.18, thenDragTo: point.withOffset(CGVector(dx: 80, dy: 28)))
        let events = app.staticTexts["fixture.events"].firstMatch
        XCTAssertFalse(events.exists)
        app.buttons["desktop.zoomDone"].firstMatch.tap()
        XCTAssertTrue(more.waitForExistence(timeout: 3))
        app.buttons["工具栏"].firstMatch.tap()
        point.tap()
        XCTAssertTrue(events.waitForExistence(timeout: 3))
        XCTAssertEqual(events.label, "2")
        app.buttons["工具栏"].firstMatch.tap()
        openPicture()
        zoom.tap()
        XCTAssertTrue(value.waitForExistence(timeout: 3))
        XCTAssertEqual(value.label, "250%")
        app.buttons["desktop.zoomReset"].firstMatch.tap()
        openPicture()
        XCTAssertEqual(zoom.label, "浏览与缩放")
    }

    @MainActor
    func testRotatedViewportAndRemoteResizeDuringDrag() throws {
        continueAfterFailure = false
        let device = XCUIDevice.shared
        // Windowed iPad apps may keep the same bounds through a physical rotation.
        let windowed = UIDevice.current.userInterfaceIdiom == .pad &&
            ProcessInfo.processInfo.environment["HANDY_TEST_FULLSCREEN"] != "1"
        let initial = device.orientation
        defer { if !windowed { device.orientation = initial == .unknown ? .portrait : initial } }
        if !windowed { device.orientation = .portrait }
        let app = XCUIApplication()
        app.launchArguments = windowed ? ["--rotation", "--windowed"] : ["--rotation"]
        app.launch()
        let surface = app.otherElements["rotationSurface"]
        let picture = app.otherElements["rotationPicture"]
        let contacts = app.staticTexts["contacts"]
        let pixel = app.staticTexts["pixel"]
        XCTAssertTrue(surface.waitForExistence(timeout: 8))
        XCTAssertTrue(picture.waitForExistence(timeout: 3))
        func waitFor(_ check: @escaping () -> Bool) {
            let result = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in check() }, object: nil)
            XCTAssertEqual(XCTWaiter.wait(for: [result], timeout: 7), .completed)
        }
        func point(_ x: CGFloat, _ y: CGFloat, portrait: Bool = false) -> XCUICoordinate {
            let rect = picture.frame
            XCTAssertEqual(rect.width / rect.height, portrait ? 0.5 : 2, accuracy: 0.02)
            return app.coordinate(withNormalizedOffset: .zero).withOffset(
                CGVector(dx: rect.minX + x * rect.width, dy: rect.minY + y * rect.height))
        }
        func checkPixel(_ x: Int, _ y: Int) throws {
            let values = pixel.label.split(separator: " ").compactMap { Int($0) }
            XCTAssertEqual(values.count, 2)
            XCTAssertEqual(try XCTUnwrap(values.first), x, accuracy: 4)
            XCTAssertEqual(try XCTUnwrap(values.last), y, accuracy: 4)
        }
        let fullPad = !windowed && UIDevice.current.userInterfaceIdiom == .pad
        if #available(iOS 16, *), fullPad, app.frame.width > app.frame.height { app.buttons["rotateWindow"].tap() }
        waitFor { surface.frame.height > surface.frame.width && surface.isHittable }
        if !windowed { XCTAssertGreaterThan(app.frame.height, app.frame.width) }
        surface.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.05)).tap()
        XCTAssertEqual(contacts.label, "D0 U0 C0 M0")
        point(0.25, 0.75).tap()
        waitFor { contacts.label == "D1 U1 C0 M0" }
        try checkPixel(200, 300)
        if windowed { app.buttons["resizeViewport"].tap() }
        else { device.orientation = .landscapeLeft }
        if #available(iOS 16, *), fullPad, app.frame.width < app.frame.height { app.buttons["rotateWindow"].tap() }
        waitFor { surface.frame.width > surface.frame.height && surface.isHittable }
        if !windowed { XCTAssertGreaterThan(app.frame.width, app.frame.height) }
        point(0.75, 0.25).tap()
        waitFor { contacts.label == "D2 U2 C0 M0" }
        try checkPixel(600, 100)
        point(0.2, 0.5).press(forDuration: 0.12, thenDragTo: point(0.8, 0.5),
                              withVelocity: .slow, thenHoldForDuration: 0.1)
        waitFor { contacts.label == "D3 U2 C1 M0" }
        let badge = app.staticTexts["fixture.dragBadge"].firstMatch
        XCTAssertTrue(badge.waitForExistence(timeout: 3))
        XCTAssertEqual(badge.label, "1/1")
        surface.coordinate(withNormalizedOffset: CGVector(dx: 0.06, dy: 0.5)).tap()
        XCTAssertEqual(contacts.label, "D3 U2 C1 M0")
        point(0.5, 0.5, portrait: true).tap()
        waitFor { contacts.label == "D4 U3 C1 M0" }
        try checkPixel(200, 400)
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
        let badge = app.staticTexts["fixture.dragBadge"].firstMatch
        XCTAssertFalse(badge.exists)
        for surface in [desktop, pad] {
            let left = surface.coordinate(withNormalizedOffset: CGVector(dx: 0.24, dy: 0.5))
            let right = surface.coordinate(withNormalizedOffset: CGVector(dx: 0.76, dy: 0.5))
            left.press(forDuration: 0.12, thenDragTo: right)
        }
        XCTAssertEqual(summary.label, "D2 U2 W0 drag1 move1")
        XCTAssertTrue(badge.waitForExistence(timeout: 2))
        XCTAssertEqual(badge.label, "1/1")
    }
}
