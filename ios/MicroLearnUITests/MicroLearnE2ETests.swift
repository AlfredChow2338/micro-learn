import XCTest

final class MicroLearnE2ETests: XCTestCase {
    override func setUpWithError() throws {
        continueAfterFailure = false
    }

    func testFirstLaunchShowsHomeStarterDeckAndAuthIsReachableAfterSignOut() {
        let app = UITestApp.launch(scenario: "firstLaunch")
        UITestApp.waitForHome(app)
        XCTAssertTrue(app.buttons["home.dailyMixButton"].waitForExistence(timeout: 4))
        XCTAssertTrue(app.buttons["home.deck.starter-deck-active-recall"].waitForExistence(timeout: 4))
        XCTAssertTrue(app.buttons["home.uploadNotes"].exists)
        XCTAssertTrue(app.otherElements["home.streakBadge"].waitForExistence(timeout: 4)
            || app.staticTexts["home.streakBadge"].exists)
        XCTAssertTrue(app.otherElements["home.dailyGoalRing"].exists || app.staticTexts["home.dailyGoalRing"].exists)
        XCTAssertTrue(app.staticTexts["home.dueCountBadge"].exists || app.otherElements["home.dueCountBadge"].exists)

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
        XCTAssertTrue(app.buttons["home.dailyMixButton"].exists)
    }

    func testUploadEntryAndPasteFlow() {
        let app = UITestApp.launch(scenario: "upload")
        UITestApp.waitForHome(app)
        app.buttons["home.uploadNotes"].tap()

        XCTAssertTrue(app.buttons["upload.pdf"].waitForExistence(timeout: 4))
        XCTAssertTrue(app.buttons["upload.txt"].exists)
        XCTAssertTrue(app.buttons["upload.png"].exists)
        XCTAssertTrue(app.textViews["upload.pasteEditor"].exists)

        let pasteEditor = app.textViews["upload.pasteEditor"]
        pasteEditor.tap()
        pasteEditor.typeText(
            "Photosynthesis converts light energy into chemical energy in plants."
        )
        XCTAssertTrue(
            ((pasteEditor.value as? String) ?? "").contains("Photosynthesis"),
            "Paste editor did not keep the typed notes."
        )
        if app.keyboards.element.exists {
            app.staticTexts["Add notes"].tap()
        }
        let submit = app.buttons["upload.submitButton"]
        XCTAssertTrue(submit.waitForExistence(timeout: 2))
        XCTAssertTrue(submit.isEnabled, "Upload stayed disabled after pasting notes.")
        submit.tap()

        let uploadedDeck = app.buttons["home.deck.uitest-uploaded"]
        if !uploadedDeck.waitForExistence(timeout: 12) {
            let errorText = app.staticTexts["upload.error"].exists
                ? (app.staticTexts["upload.error"].label)
                : "none"
            XCTFail("Uploaded deck did not appear. Upload error: \(errorText). UI: \(app.debugDescription)")
        }
    }

    func testStarterQuizLoopCoversMCQFillBlankAndConceptCards() {
        let app = UITestApp.launch(scenario: "firstLaunch")
        UITestApp.waitForHome(app)
        app.buttons["home.dailyMixButton"].tap()
        XCTAssertTrue(app.buttons["session.close"].waitForExistence(timeout: 4))
        app.buttons["session.close"].tap()
        UITestApp.waitForHome(app)

        app.buttons["home.deck.starter-deck-active-recall"].tap()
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
        XCTAssertTrue(app.buttons["summary.nextRoundButton"].exists)
        XCTAssertTrue(app.buttons["summary.doneButton"].exists)
        app.buttons["summary.doneButton"].tap()

        UITestApp.dismissPostSessionPrompts(app)
        UITestApp.waitForHome(app)
    }

    func testRemoteQuizLoopUsesMockedAPI() {
        let app = UITestApp.launch(scenario: "quizRemote")
        UITestApp.waitForHome(app)
        XCTAssertTrue(app.buttons["home.deck.uitest-deck"].waitForExistence(timeout: 6))
        app.buttons["home.deck.uitest-deck"].tap()

        XCTAssertTrue(app.staticTexts["session.mcq.prompt"].waitForExistence(timeout: 6))
        app.buttons["session.mcq.option.Sunlight"].tap()
        XCTAssertTrue(app.buttons["session.check"].waitForExistence(timeout: 2))
        app.buttons["session.check"].tap()
        XCTAssertTrue(app.buttons["session.guessedButton"].waitForExistence(timeout: 4))
        app.buttons["session.guessedButton"].tap()
        XCTAssertTrue(
            app.staticTexts["Marked as guess — we'll review sooner"].waitForExistence(timeout: 4)
        )
        XCTAssertTrue(app.buttons["session.feedbackAction"].waitForExistence(timeout: 4))
        app.buttons["session.feedbackAction"].tap()
        XCTAssertTrue(app.buttons["session.fill.chip.carbon"].waitForExistence(timeout: 4))
        UITestApp.answerCurrentCard(app)
        XCTAssertTrue(app.buttons["session.concept.gotIt"].waitForExistence(timeout: 4))
        UITestApp.answerCurrentCard(app)

        XCTAssertTrue(app.staticTexts["summary.title"].waitForExistence(timeout: 6))
        XCTAssertTrue(app.otherElements["summary.celebration"].waitForExistence(timeout: 4)
            || app.staticTexts["Daily goal done!"].waitForExistence(timeout: 2))
        XCTAssertTrue(app.buttons["summary.nextRoundButton"].exists)
        app.buttons["summary.doneButton"].tap()
        UITestApp.dismissPostSessionPrompts(app)
        UITestApp.waitForHome(app)
    }

    func testRevisionTabFiltersRevealAndDrillFlow() {
        let app = UITestApp.launch(scenario: "weaknesses")
        UITestApp.waitForHome(app)
        UITestApp.openReviewTab(app)

        XCTAssertTrue(app.staticTexts["Revision"].waitForExistence(timeout: 6))
        XCTAssertTrue(app.buttons["review.filter.all"].waitForExistence(timeout: 4))
        XCTAssertTrue(app.buttons["review.filter.shaky"].exists)
        XCTAssertTrue(app.buttons["review.filter.due"].exists)
        XCTAssertTrue(app.buttons["review.filter.mastered"].exists)
        app.buttons["review.filter.shaky"].tap()
        app.buttons["review.filter.due"].tap()
        app.buttons["review.filter.mastered"].tap()
        app.buttons["review.filter.all"].tap()

        XCTAssertTrue(app.buttons["review.deck.uitest-deck.drillButton"].waitForExistence(timeout: 6))
        let reveal = app.buttons["review.card.uitest-concept-light.reveal"]
        XCTAssertTrue(reveal.waitForExistence(timeout: 4))
        reveal.tap()
        XCTAssertTrue(reveal.waitForExistence(timeout: 4))
        XCTAssertTrue(
            reveal.label.contains("Chlorophyll")
                || app.staticTexts["Chlorophyll absorbs sunlight."].waitForExistence(timeout: 2),
            "Reveal did not expose the concept summary. Label: \(reveal.label)"
        )

        let drill = app.buttons["review.card.uitest-concept-light.drillButton"]
        XCTAssertTrue(drill.waitForExistence(timeout: 4))
        drill.tap()
        XCTAssertTrue(app.staticTexts["session.mcq.prompt"].waitForExistence(timeout: 6))
        UITestApp.finishVisibleSession(app, cardCount: 3)
        XCTAssertTrue(app.staticTexts["summary.title"].waitForExistence(timeout: 6))
        XCTAssertTrue(app.buttons["summary.nextRoundButton"].exists)
        XCTAssertTrue(app.buttons["summary.doneButton"].exists)
        app.buttons["summary.doneButton"].tap()
        UITestApp.dismissPostSessionPrompts(app)
        UITestApp.openHomeTab(app)
        UITestApp.waitForHome(app)
    }

    func testDailyMixCTAStartsARemoteRound() {
        let app = UITestApp.launch(scenario: "quizRemote")
        UITestApp.waitForHome(app)
        XCTAssertTrue(app.buttons["home.dailyMixButton"].waitForExistence(timeout: 4))
        app.buttons["home.dailyMixButton"].tap()
        XCTAssertTrue(app.buttons["session.close"].waitForExistence(timeout: 6))
        XCTAssertTrue(app.staticTexts["session.mcq.prompt"].waitForExistence(timeout: 6))
        app.buttons["session.close"].tap()
        UITestApp.waitForHome(app)
    }

    func testOfflineStateKeepsStarterDeckUsable() {
        let app = UITestApp.launch(scenario: "offline")
        UITestApp.waitForHome(app)
        XCTAssertTrue(app.staticTexts["home.connectionStatus"].waitForExistence(timeout: 8))
        XCTAssertTrue(app.buttons["home.deck.starter-deck-active-recall"].exists)
        app.buttons["home.dailyMixButton"].tap()
        XCTAssertTrue(app.buttons["session.close"].waitForExistence(timeout: 4))
        app.buttons["session.close"].tap()
        UITestApp.waitForHome(app)
    }

    func testRecentTestsHistoryAndSessionReview() {
        let app = UITestApp.launch(scenario: "history")
        UITestApp.waitForHome(app)
        XCTAssertTrue(app.otherElements["home.recentTestsSection"].waitForExistence(timeout: 6)
            || app.staticTexts["Recent tests"].waitForExistence(timeout: 2))
        XCTAssertTrue(app.buttons["home.viewAllHistoryButton"].waitForExistence(timeout: 4))
        app.buttons["home.viewAllHistoryButton"].tap()
        XCTAssertTrue(app.otherElements["history.list"].waitForExistence(timeout: 6)
            || app.navigationBars["Test history"].waitForExistence(timeout: 2))
        let row = app.descendants(matching: .any)["history.row.uitest-history-session"]
        XCTAssertTrue(row.waitForExistence(timeout: 6))
        row.tap()
        XCTAssertTrue(app.staticTexts["What does chlorophyll absorb?"].waitForExistence(timeout: 6))
        XCTAssertTrue(app.staticTexts["Your answer: Soil"].waitForExistence(timeout: 4)
            || app.staticTexts["Correct answer: Sunlight"].waitForExistence(timeout: 2))
        XCTAssertTrue(app.buttons["review.retryMissedButton"].waitForExistence(timeout: 4))
        XCTAssertTrue(app.buttons["review.drillAgainButton"].exists)
    }

    func testMidRoundResumeBannerRestoresUnfinishedRound() {
        let app = UITestApp.launch(scenario: "resume")
        UITestApp.waitForHome(app)
        XCTAssertTrue(app.otherElements["home.resumeBanner"].waitForExistence(timeout: 6)
            || app.buttons["home.resumeButton"].waitForExistence(timeout: 2))
        XCTAssertTrue(app.buttons["home.resumeButton"].exists)
        XCTAssertTrue(app.buttons["home.resumeDismissButton"].exists)
        app.buttons["home.resumeButton"].tap()
        XCTAssertTrue(app.buttons["session.close"].waitForExistence(timeout: 6))
        XCTAssertTrue(app.buttons["session.fill.chip.carbon"].waitForExistence(timeout: 6))
        app.buttons["session.close"].tap()
        UITestApp.waitForHome(app)
        XCTAssertTrue(app.buttons["home.resumeButton"].waitForExistence(timeout: 4))
        app.buttons["home.resumeDismissButton"].tap()
        XCTAssertFalse(app.buttons["home.resumeButton"].waitForExistence(timeout: 2))
    }

    func testOfflineRoundContinuesAndFinishesWhenTransportFails() {
        let app = UITestApp.launch(scenario: "offlineRound")
        UITestApp.waitForHome(app)
        XCTAssertTrue(app.buttons["home.deck.uitest-deck"].waitForExistence(timeout: 6))
        app.buttons["home.deck.uitest-deck"].tap()

        XCTAssertTrue(app.staticTexts["session.mcq.prompt"].waitForExistence(timeout: 6))
        app.buttons["session.mcq.option.Sunlight"].tap()
        XCTAssertTrue(app.buttons["session.check"].waitForExistence(timeout: 2))
        app.buttons["session.check"].tap()
        XCTAssertTrue(app.staticTexts["Saved — will sync"].waitForExistence(timeout: 4))
        XCTAssertTrue(app.buttons["session.feedbackAction"].waitForExistence(timeout: 4))
        app.buttons["session.feedbackAction"].tap()

        XCTAssertTrue(app.buttons["session.fill.chip.carbon"].waitForExistence(timeout: 4))
        UITestApp.answerCurrentCard(app)
        XCTAssertTrue(app.buttons["session.concept.gotIt"].waitForExistence(timeout: 4))
        UITestApp.answerCurrentCard(app)

        XCTAssertTrue(app.staticTexts["summary.title"].waitForExistence(timeout: 6))
        XCTAssertTrue(
            app.staticTexts["Saved offline — will sync automatically"].waitForExistence(timeout: 4)
                || app.staticTexts["summary.offlineSaved"].waitForExistence(timeout: 2)
        )
        XCTAssertTrue(
            app.staticTexts["Pending sync"].waitForExistence(timeout: 4)
                || app.otherElements["summary.pendingSync"].waitForExistence(timeout: 2)
        )
        XCTAssertFalse(app.staticTexts["0%"].exists)
        XCTAssertTrue(app.buttons["summary.doneButton"].exists)
        app.buttons["summary.doneButton"].tap()
        UITestApp.dismissPostSessionPrompts(app)
        UITestApp.waitForHome(app)
    }

    func testBackendErrorShowsWakeupBannerAndKeepsHomeAvailable() {
        let app = UITestApp.launch(scenario: "backendError")
        UITestApp.waitForHome(app)
        XCTAssertTrue(app.staticTexts["home.connectionStatus"].waitForExistence(timeout: 8))
        XCTAssertTrue(app.buttons["home.dailyMixButton"].exists)
        XCTAssertTrue(app.buttons["home.deck.starter-deck-active-recall"].exists)
    }
}
