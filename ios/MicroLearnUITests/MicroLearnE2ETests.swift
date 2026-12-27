import XCTest

final class MicroLearnE2ETests: XCTestCase {
    override func setUpWithError() throws {
        continueAfterFailure = false
    }

    func testFirstLaunchShowsHomeStarterDeckAndAuthIsReachableAfterSignOut() {
        let app = UITestApp.launch(scenario: "firstLaunch")
        UITestApp.waitForHome(app)
        XCTAssertTrue(app.buttons["home.startSession"].waitForExistence(timeout: 4))
        XCTAssertTrue(app.buttons["home.deck.starter-deck-active-recall"].waitForExistence(timeout: 4))
        XCTAssertTrue(app.buttons["home.uploadNotes"].exists)

        app.buttons["home.settings"].tap()
        let signOut = app.buttons["settings.signOut"]
        UITestApp.reveal(signOut, in: app)
        signOut.tap()

        XCTAssertTrue(app.staticTexts["auth.title"].waitForExistence(timeout: 6))
        XCTAssertTrue(app.buttons["auth.apple"].exists)
        XCTAssertTrue(app.buttons["auth.google"].exists)
        XCTAssertTrue(app.buttons["auth.guest"].exists)
        app.buttons["auth.guest"].tap()
        UITestApp.waitForHome(app)
    }

    func testAuthGateGuestSignInOpensHome() {
        let app = UITestApp.launch(scenario: "authGate")
        XCTAssertTrue(app.staticTexts["auth.title"].waitForExistence(timeout: 8))
        XCTAssertTrue(app.buttons["auth.apple"].exists)
        XCTAssertTrue(app.buttons["auth.google"].exists)
        app.buttons["auth.guest"].tap()
        UITestApp.waitForHome(app)
        XCTAssertTrue(app.buttons["home.startSession"].exists)
    }

    func testUploadEntryAndPasteFlow() {
        let app = UITestApp.launch(scenario: "upload")
        UITestApp.waitForHome(app)
        app.buttons["home.uploadNotes"].tap()

        XCTAssertTrue(app.buttons["upload.pdf"].waitForExistence(timeout: 4))
        XCTAssertTrue(app.buttons["upload.txt"].exists)
        XCTAssertTrue(app.buttons["upload.png"].exists)
        XCTAssertTrue(app.textViews["upload.pasteEditor"].exists)

        app.textViews["upload.pasteEditor"].tap()
        app.textViews["upload.pasteEditor"].typeText(
            "Photosynthesis converts light energy into chemical energy in plants."
        )
        XCTAssertTrue(app.buttons["upload.pasteSubmit"].waitForExistence(timeout: 2))
        app.buttons["upload.pasteSubmit"].tap()

        XCTAssertTrue(app.buttons["home.deck.uitest-uploaded"].waitForExistence(timeout: 8))
    }

    func testStarterQuizLoopCoversMCQFillBlankAndConceptCards() {
        let app = UITestApp.launch(scenario: "firstLaunch")
        UITestApp.waitForHome(app)
        app.buttons["home.startSession"].tap()
        XCTAssertTrue(app.buttons["session.close"].waitForExistence(timeout: 4))

        XCTAssertTrue(app.staticTexts["session.mcq.prompt"].waitForExistence(timeout: 4))
        UITestApp.answerCurrentCard(app)
        UITestApp.answerCurrentCard(app)

        XCTAssertTrue(app.buttons["session.fill.chip.recall"].waitForExistence(timeout: 4))
        UITestApp.answerCurrentCard(app)
        UITestApp.answerCurrentCard(app)

        XCTAssertTrue(app.staticTexts["session.concept.title"].waitForExistence(timeout: 4))
        UITestApp.answerCurrentCard(app)
        UITestApp.answerCurrentCard(app)

        XCTAssertTrue(app.staticTexts["summary.title"].waitForExistence(timeout: 6))
        XCTAssertTrue(app.buttons["summary.done"].exists)
        app.buttons["summary.done"].tap()

        if app.staticTexts["auth.saveProgressTitle"].waitForExistence(timeout: 4) {
            XCTAssertTrue(app.buttons["auth.apple"].exists)
            XCTAssertTrue(app.buttons["auth.google"].exists)
            app.buttons["auth.notNow"].tap()
        }
        UITestApp.waitForHome(app)
    }

    func testRemoteQuizLoopUsesMockedAPI() {
        let app = UITestApp.launch(scenario: "quizRemote")
        UITestApp.waitForHome(app)
        XCTAssertTrue(app.buttons["home.deck.uitest-deck"].waitForExistence(timeout: 6))
        app.buttons["home.deck.uitest-deck"].tap()

        XCTAssertTrue(app.staticTexts["session.mcq.prompt"].waitForExistence(timeout: 6))
        UITestApp.answerCurrentCard(app)
        XCTAssertTrue(app.buttons["session.fill.chip.carbon"].waitForExistence(timeout: 4))
        UITestApp.answerCurrentCard(app)
        XCTAssertTrue(app.buttons["session.concept.gotIt"].waitForExistence(timeout: 4))
        UITestApp.answerCurrentCard(app)

        XCTAssertTrue(app.staticTexts["summary.title"].waitForExistence(timeout: 6))
        app.buttons["summary.done"].tap()
        UITestApp.waitForHome(app)
    }

    func testWeaknessReviewAndDrillFlow() {
        let app = UITestApp.launch(scenario: "weaknesses")
        UITestApp.waitForHome(app)
        XCTAssertTrue(app.buttons["home.weaknesses"].waitForExistence(timeout: 6))
        app.buttons["home.weaknesses"].tap()

        XCTAssertTrue(app.staticTexts["weaknesses.title"].waitForExistence(timeout: 4))
        XCTAssertTrue(app.staticTexts["What does chlorophyll absorb?"].waitForExistence(timeout: 4))
        XCTAssertTrue(app.buttons["weaknesses.reviseAll"].exists)
        app.buttons["weaknesses.reviseAll"].tap()

        XCTAssertTrue(app.staticTexts["session.mcq.prompt"].waitForExistence(timeout: 6))
        UITestApp.answerCurrentCard(app)
        XCTAssertTrue(app.staticTexts["summary.title"].waitForExistence(timeout: 6))
    }

    func testOfflineStateKeepsStarterDeckUsable() {
        let app = UITestApp.launch(scenario: "offline")
        UITestApp.waitForHome(app)
        XCTAssertTrue(app.staticTexts["home.connectionStatus"].waitForExistence(timeout: 8))
        XCTAssertTrue(app.buttons["home.deck.starter-deck-active-recall"].exists)
        app.buttons["home.startSession"].tap()
        XCTAssertTrue(app.buttons["session.close"].waitForExistence(timeout: 4))
        app.buttons["session.close"].tap()
        UITestApp.waitForHome(app)
    }

    func testBackendErrorShowsWakeupBannerAndKeepsHomeAvailable() {
        let app = UITestApp.launch(scenario: "backendError")
        UITestApp.waitForHome(app)
        XCTAssertTrue(app.staticTexts["home.connectionStatus"].waitForExistence(timeout: 8))
        XCTAssertTrue(app.buttons["home.startSession"].exists)
        XCTAssertTrue(app.buttons["home.deck.starter-deck-active-recall"].exists)
    }
}
