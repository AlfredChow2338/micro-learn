import Foundation

enum UITestScenario: String {
    case firstLaunch
    case authGate
    case upload
    case quizRemote
    case weaknesses
    case offline
    case backendError
    case history
    case resume
    case offlineRound
}

enum UITestSupport {
    static let enabledArgument = "-UITesting"
    static let scenarioArgument = "-UITestScenario"

    static var isEnabled: Bool {
        ProcessInfo.processInfo.arguments.contains(enabledArgument)
    }

    static var scenario: UITestScenario {
        let args = ProcessInfo.processInfo.arguments
        if let index = args.firstIndex(of: scenarioArgument), args.indices.contains(index + 1) {
            return UITestScenario(rawValue: args[index + 1]) ?? .firstLaunch
        }
        return .firstLaunch
    }

    static var startsSignedOut: Bool {
        scenario == .authGate
    }

    static var guestBootstrapAttempts: Int {
        isEnabled ? 2 : 6
    }

    static var guestBootstrapDelay: Double {
        isEnabled ? 0.05 : 1
    }

    static func prepareIfNeeded() {
        guard isEnabled else { return }
        URLProtocol.registerClass(UITestURLProtocol.self)
        resetPersistentState()
        UITestAPIStub.shared.reset(scenario: scenario)
        if startsSignedOut {
            UserDefaults.standard.set(true, forKey: "auth.explicitlySignedOut")
        }
    }

    static func resetPersistentState() {
        KeychainStore.deleteAccessToken()
        let defaults = UserDefaults.standard
        for key in [
            "auth.explicitlySignedOut",
            "activation.shownFirstSessionSavePrompt",
            "activation.shownUploadSavePrompt",
            "activation.showGuestSyncBanner",
            "habit.localCompletionDays",
            "habit.localCompletedToday",
            "habit.localCompletedTodayStamp",
            "reminder.enabled",
            "reminder.preset",
            "reminder.dismissed",
            "reminder.optedIn",
            "reminder.promptShown",
            "reminder.completedSessionCount",
            "reminder.realDeckSessionCount",
            APIConfig.overrideKey,
        ] {
            defaults.removeObject(forKey: key)
        }
        LocalHabitStore.reset()
        LocalRoundStore.clear()
        OfflineAnswerQueue.shared.reset()
    }
}
