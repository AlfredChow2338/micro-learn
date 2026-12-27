import XCTest

enum UITestApp {
    static func launch(scenario: String) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["-UITesting", "-UITestScenario", scenario]
        app.launch()
        return app
    }

    static func waitForHome(_ app: XCUIApplication, timeout: TimeInterval = 8) {
        XCTAssertTrue(app.staticTexts["home.title"].waitForExistence(timeout: timeout))
        XCTAssertTrue(app.otherElements["home.habitHeader"].waitForExistence(timeout: timeout)
            || app.staticTexts["home.dueCountBadge"].waitForExistence(timeout: 2)
            || app.otherElements["home.dueCountBadge"].waitForExistence(timeout: 1))
    }

    static func dismissPostSessionPrompts(_ app: XCUIApplication) {
        if app.staticTexts["auth.saveProgressTitle"].waitForExistence(timeout: 3) {
            XCTAssertTrue(app.buttons["auth.apple"].exists)
            XCTAssertTrue(app.buttons["auth.google"].exists)
            app.buttons["auth.notNow"].tap()
        }
        if app.buttons["reminder.skipButton"].waitForExistence(timeout: 3) {
            app.buttons["reminder.skipButton"].tap()
        }
    }

    static func reveal(_ element: XCUIElement, in app: XCUIApplication, timeout: TimeInterval = 4) {
        if !element.waitForExistence(timeout: min(timeout, 2)) {
            app.swipeUp()
        }
        XCTAssertTrue(element.waitForExistence(timeout: timeout))
        if !element.isHittable {
            app.swipeUp()
        }
    }

    static func answerCurrentCard(_ app: XCUIApplication) {
        if app.buttons["session.concept.gotIt"].waitForExistence(timeout: 2) {
            app.buttons["session.concept.gotIt"].tap()
        } else if app.staticTexts["session.mcq.prompt"].waitForExistence(timeout: 2) {
            let preferred = [
                "session.mcq.option.Close the notes and try to recall it",
                "session.mcq.option.Your brain likes tiny wins and comes back sooner",
                "session.mcq.option.Sunlight",
            ]
            if let match = preferred.first(where: { app.buttons[$0].exists }) {
                app.buttons[match].tap()
            } else {
                let option = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "session.mcq.option.")).firstMatch
                XCTAssertTrue(option.waitForExistence(timeout: 2))
                option.tap()
            }
            XCTAssertTrue(app.buttons["session.check"].waitForExistence(timeout: 2))
            app.buttons["session.check"].tap()
        } else {
            let preferredChips = [
                "session.fill.chip.recall",
                "session.fill.chip.before",
                "session.fill.chip.carbon",
            ]
            if let match = preferredChips.first(where: { app.buttons[$0].exists }) {
                app.buttons[match].tap()
            } else {
                let chip = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "session.fill.chip.")).firstMatch
                XCTAssertTrue(chip.waitForExistence(timeout: 2))
                chip.tap()
            }
            XCTAssertTrue(app.buttons["session.check"].waitForExistence(timeout: 2))
            app.buttons["session.check"].tap()
        }

        XCTAssertTrue(app.buttons["session.feedbackAction"].waitForExistence(timeout: 4))
        app.buttons["session.feedbackAction"].tap()
    }

    static func finishVisibleSession(_ app: XCUIApplication, cardCount: Int) {
        for _ in 0..<cardCount {
            if app.staticTexts["summary.title"].exists {
                break
            }
            answerCurrentCard(app)
        }
        XCTAssertTrue(app.staticTexts["summary.title"].waitForExistence(timeout: 6))
    }
}
