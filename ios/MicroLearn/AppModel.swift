import Foundation
import Observation

@MainActor
@Observable
final class AppModel {
    var decks: [Deck] = []
    var weaknesses: [WeaknessItem] = []
    var weakTopics: [WeakTopicSummary] = []
    var revisionDecks: [RevisionDeck] = []
    var revisionDueCount = 0
    var revisionShakyCount = 0
    var revisionFilter: RevisionFilter = .all
    var selectedTab: AppTab = .home
    var revealedConceptIds: Set<String> = []
    var isLoadingDecks = false
    var homeError: String?
    var revisionError: String?
    var showUpload = false
    var showWeaknesses = false
    var activeSession: SessionPayload?
    var sessionSummary: SessionCompleteResponse?
    var isStartingSession = false
    var showAPIOverride = false
    var apiBaseURLDraft = APIConfig.resolvedBaseURL().absoluteString
    var localSessionAnswers: [String: LocalAnswerRecord] = [:]
    var localSessionStartedAt: Date?
    var showGuestSyncBanner = false
    var pendingSaveProgressPrompt: SaveProgressPrompt?
    var stats: HabitStats?
    var lastSessionDeckId: String?
    var lastSessionWasStarter = false
    var showReminderPrompt = false
    var guestLinkToast: String?
    var reminderManager = ReminderManager()
    var streakBeforeSession = 0
    var dailyGoalMetBeforeSession = false

    let api: APIClient
    let analytics: AnalyticsTracker

    private static let firstSessionPromptKey = "activation.shownFirstSessionSavePrompt"
    private static let uploadPromptKey = "activation.shownUploadSavePrompt"
    private static let guestBannerKey = "activation.showGuestSyncBanner"

    init(api: APIClient = APIClient()) {
        self.api = api
        self.analytics = AnalyticsTracker(api: api)
        showGuestSyncBanner = UserDefaults.standard.bool(forKey: Self.guestBannerKey)
    }

    var displayedDecks: [Deck] {
        [StarterDeck.deck] + decks.filter { $0.id != StarterDeck.id }
    }

    var dueCount: Int {
        displayedDecks.filter { $0.status == .ready }.reduce(0) { $0 + $1.dueCount }
    }

    var displayedStreak: Int {
        max(stats?.currentStreak ?? 0, LocalHabitStore.currentStreak())
    }

    var displayedCompletedToday: Int {
        max(stats?.completedToday ?? 0, LocalHabitStore.completedToday())
    }

    var displayedDailyGoal: Int {
        max(stats?.dailyGoal ?? 1, 1)
    }

    var displayedDailyGoalMet: Bool {
        displayedCompletedToday >= displayedDailyGoal
    }

    var displayedDueCount: Int {
        if let stats {
            let remoteReady = decks.contains { $0.status == .ready && $0.cardCount > 0 }
            if remoteReady {
                return stats.dueCount
            }
        }
        return dueCount
    }

    var hasReadyDeck: Bool {
        displayedDecks.contains { $0.status == .ready && $0.cardCount > 0 }
    }

    var hasProcessingDeck: Bool {
        decks.contains { $0.status == .processing }
    }

    var isLocalSessionActive: Bool {
        if let sessionId = activeSession?.sessionId {
            return StarterDeck.isLocalSession(sessionId)
        }
        if let sessionId = sessionSummary?.sessionId {
            return StarterDeck.isLocalSession(sessionId)
        }
        return false
    }

    @MainActor
    func refreshDecks() async {
        isLoadingDecks = decks.isEmpty
        do {
            decks = try await api.listDecks()
            homeError = nil
        } catch {
            if decks.isEmpty {
                homeError = nil
            } else {
                homeError = error.localizedDescription
            }
        }
        await refreshWeaknesses()
        await refreshRevision()
        await refreshStats()
        isLoadingDecks = false
    }

    @MainActor
    func refreshStats() async {
        do {
            stats = try await api.fetchStats(
                tzName: DateProvider.timeZoneName,
                tzOffsetMinutes: DateProvider.timeZoneOffsetMinutes
            )
        } catch {
            // Keep the last stats snapshot and local fallbacks while offline or waking up.
        }
    }

    var revisionBadgeCount: Int {
        max(revisionShakyCount, revisionDueCount)
    }

    var hasRemoteReadyDeck: Bool {
        decks.contains { $0.status == .ready && $0.cardCount > 0 }
    }

    @MainActor
    func refreshRevision() async {
        do {
            let response = try await api.fetchRevisionConcepts()
            revisionDecks = response.decks
            revisionDueCount = response.totalDueCount
            revisionShakyCount = response.totalShakyCount
            revisionError = nil
        } catch {
            revisionError = error.localizedDescription
        }
    }

    @MainActor
    func refreshWeaknesses() async {
        do {
            let response = try await api.fetchWeaknesses()
            weaknesses = response.weaknesses
            weakTopics = response.weakTopics
        } catch {
            if decks.isEmpty {
                return
            }
            if homeError == nil {
                homeError = error.localizedDescription
            }
        }
    }

    @MainActor
    func startDailyMix() async {
        isStartingSession = true
        defer { isStartingSession = false }
        snapshotHabitState()
        if !hasRemoteReadyDeck {
            startLocalStarterSession(shuffled: true)
            return
        }
        do {
            activeSession = try await api.createSession(cardCount: 6, mode: "daily_mix")
            lastSessionDeckId = nil
            lastSessionWasStarter = false
            sessionSummary = nil
            localSessionAnswers = [:]
            localSessionStartedAt = nil
            homeError = nil
            analytics.track(.sessionStarted, sessionId: activeSession?.sessionId, properties: ["mode": "daily_mix"])
        } catch {
            startLocalStarterSession(shuffled: true)
        }
    }

    @MainActor
    func startConceptDrill(deckId: String, topic: String) async {
        isStartingSession = true
        defer { isStartingSession = false }
        snapshotHabitState()
        do {
            activeSession = try await api.createSession(deckId: deckId, cardCount: 6, topic: topic)
            lastSessionDeckId = deckId
            lastSessionWasStarter = false
            sessionSummary = nil
            localSessionAnswers = [:]
            localSessionStartedAt = nil
            homeError = nil
            revisionError = nil
            analytics.track(
                .sessionStarted,
                sessionId: activeSession?.sessionId,
                properties: ["mode": "concept_drill", "topic": topic]
            )
        } catch {
            revisionError = error.localizedDescription
        }
    }

    @MainActor
    func startRevisionDeckDrill(deckId: String) async {
        isStartingSession = true
        defer { isStartingSession = false }
        snapshotHabitState()
        do {
            activeSession = try await api.createSession(deckId: deckId)
            lastSessionDeckId = deckId
            lastSessionWasStarter = false
            sessionSummary = nil
            localSessionAnswers = [:]
            localSessionStartedAt = nil
            revisionError = nil
            analytics.track(.sessionStarted, sessionId: activeSession?.sessionId, properties: ["mode": "deck_drill"])
        } catch {
            revisionError = error.localizedDescription
        }
    }

    @MainActor
    func startSession(deckId: String? = nil, retryMissedFromSessionId: String? = nil) async {
        isStartingSession = true
        defer { isStartingSession = false }
        snapshotHabitState()
        if StarterDeck.isStarterDeck(deckId) || (deckId == nil && decks.filter({ $0.status == .ready }).isEmpty) {
            startLocalStarterSession()
            return
        }
        if let retryMissedFromSessionId, StarterDeck.isLocalSession(retryMissedFromSessionId) {
            let missed = sessionSummary?.missedCards.map(\.cardId) ?? []
            startLocalStarterSession(cardIds: missed)
            return
        }
        do {
            activeSession = try await api.createSession(
                deckId: deckId,
                retryMissedFromSessionId: retryMissedFromSessionId
            )
            lastSessionDeckId = deckId
            lastSessionWasStarter = false
            sessionSummary = nil
            localSessionAnswers = [:]
            localSessionStartedAt = nil
            homeError = nil
            analytics.track(.sessionStarted, sessionId: activeSession?.sessionId)
        } catch {
            homeError = error.localizedDescription
        }
    }

    @MainActor
    func startLocalStarterSession(cardIds: [String]? = nil, shuffled: Bool = false) {
        snapshotHabitState()
        activeSession = StarterDeck.makeSession(cardIds: cardIds, shuffled: shuffled)
        lastSessionDeckId = StarterDeck.id
        lastSessionWasStarter = true
        sessionSummary = nil
        localSessionAnswers = [:]
        localSessionStartedAt = DateProvider.now
        homeError = nil
        analytics.track(.sessionStarted, sessionId: activeSession?.sessionId, properties: ["deck": "starter"])
    }

    @MainActor
    func startNextRound() async {
        isStartingSession = true
        defer { isStartingSession = false }
        snapshotHabitState()
        if lastSessionWasStarter || StarterDeck.isStarterDeck(lastSessionDeckId)
            || decks.filter({ $0.status == .ready }).isEmpty {
            startLocalStarterSession(shuffled: true)
            return
        }
        if let deckId = lastSessionDeckId, !StarterDeck.isStarterDeck(deckId) {
            do {
                activeSession = try await api.createSession(deckId: deckId)
                sessionSummary = nil
                localSessionAnswers = [:]
                localSessionStartedAt = nil
                homeError = nil
                analytics.track(.sessionStarted, sessionId: activeSession?.sessionId)
                return
            } catch {
                // Fall through to mixed due cards, then weaknesses, then starter.
            }
        }
        do {
            activeSession = try await api.createSession()
            lastSessionDeckId = nil
            lastSessionWasStarter = false
            sessionSummary = nil
            homeError = nil
            analytics.track(.sessionStarted, sessionId: activeSession?.sessionId)
            return
        } catch {
            // Mixed review can fail when no remote decks are ready.
        }
        do {
            activeSession = try await api.startWeaknessSession()
            sessionSummary = nil
            homeError = nil
            analytics.track(.sessionStarted, sessionId: activeSession?.sessionId)
            return
        } catch {
            // Weakness review can fail when nothing is unresolved.
        }
        if let deckId = lastSessionDeckId, !StarterDeck.isStarterDeck(deckId) {
            do {
                activeSession = try await api.createSession(deckId: deckId)
                sessionSummary = nil
                homeError = nil
                analytics.track(.sessionStarted, sessionId: activeSession?.sessionId)
                return
            } catch {
                homeError = nil
            }
        }
        startLocalStarterSession(shuffled: true)
    }

    @MainActor
    func recordLocalAnswer(card: StarterCard, request: AnswerRequest, result: AnswerResponse) {
        localSessionAnswers[card.id] = LocalAnswerRecord(
            isCorrect: result.isCorrect,
            yourAnswer: card.yourAnswer(for: request),
            correctAnswer: result.correctAnswer,
            explanation: result.explanation
        )
    }

    @MainActor
    func completeLocalSession() {
        guard let session = activeSession, StarterDeck.isLocalSession(session.sessionId) else { return }
        let started = localSessionStartedAt ?? Date()
        let summary = StarterDeck.complete(
            session: session,
            answers: localSessionAnswers,
            startedAt: started
        )
        finishSession(summary)
    }

    @MainActor
    func startWeaknessSession(deckId: String? = nil, topic: String? = nil) async {
        isStartingSession = true
        defer { isStartingSession = false }
        snapshotHabitState()
        do {
            activeSession = try await api.startWeaknessSession(deckId: deckId, topic: topic)
            lastSessionWasStarter = false
            sessionSummary = nil
            homeError = nil
            analytics.track(.sessionStarted, sessionId: activeSession?.sessionId, properties: ["mode": "weaknesses"])
        } catch {
            homeError = error.localizedDescription
        }
    }

    @MainActor
    func finishSession(_ summary: SessionCompleteResponse) {
        sessionSummary = summary
        activeSession = nil
        LocalHabitStore.recordCompletion(at: DateProvider.now)
        reminderManager.noteCompletedSession(isStarter: StarterDeck.isLocalSession(summary.sessionId))
        analytics.track(.sessionCompleted, sessionId: summary.sessionId)
        Task {
            await refreshStats()
            await refreshRevision()
            await refreshWeaknesses()
        }
    }

    @MainActor
    func closeSession() {
        if let sessionId = activeSession?.sessionId {
            analytics.track(.sessionAbandoned, sessionId: sessionId)
        }
        activeSession = nil
        sessionSummary = nil
        localSessionAnswers = [:]
        localSessionStartedAt = nil
    }

    @MainActor
    func applyAPIBaseURLOverride() {
        #if DEBUG
        api.applyBaseURLOverride(apiBaseURLDraft)
        apiBaseURLDraft = api.baseURL.absoluteString
        #else
        api.applyBaseURLOverride(nil)
        apiBaseURLDraft = api.baseURL.absoluteString
        #endif
        showAPIOverride = false
    }

    @MainActor
    func resetAfterSignOut() {
        decks = []
        weaknesses = []
        weakTopics = []
        revisionDecks = []
        revisionDueCount = 0
        revisionShakyCount = 0
        revisionFilter = .all
        selectedTab = .home
        revealedConceptIds = []
        homeError = nil
        revisionError = nil
        showUpload = false
        showWeaknesses = false
        activeSession = nil
        sessionSummary = nil
        showAPIOverride = false
        localSessionAnswers = [:]
        localSessionStartedAt = nil
        pendingSaveProgressPrompt = nil
        stats = nil
        lastSessionDeckId = nil
        lastSessionWasStarter = false
        showReminderPrompt = false
        guestLinkToast = nil
        LocalHabitStore.reset()
    }

    @MainActor
    func snapshotHabitState() {
        streakBeforeSession = displayedStreak
        dailyGoalMetBeforeSession = displayedDailyGoalMet
    }

    var shouldCelebrateDailyGoal: Bool {
        displayedDailyGoalMet && !dailyGoalMetBeforeSession
    }

    var shouldCelebrateStreak: Bool {
        displayedStreak > streakBeforeSession
    }

    @MainActor
    func presentPostFlowPromptsIfNeeded(isGuest: Bool, saveProgressVisible: Bool, presentSaveProgress: () -> Void) {
        if pendingSaveProgressPrompt != nil {
            guard isGuest else {
                clearPendingSaveProgressPrompt()
                presentReminderPromptIfNeeded(saveProgressVisible: saveProgressVisible)
                return
            }
            guard !showUpload, activeSession == nil, sessionSummary == nil else { return }
            presentSaveProgress()
            return
        }
        presentReminderPromptIfNeeded(saveProgressVisible: saveProgressVisible)
    }

    @MainActor
    func presentReminderPromptIfNeeded(saveProgressVisible: Bool) {
        guard !saveProgressVisible else { return }
        guard pendingSaveProgressPrompt == nil else { return }
        guard !showUpload, activeSession == nil, sessionSummary == nil else { return }
        if reminderManager.shouldPrompt(
            saveProgressVisible: saveProgressVisible,
            saveProgressPending: pendingSaveProgressPrompt != nil
        ) {
            showReminderPrompt = true
        }
    }

    @MainActor
    func presentGuestLinkToastIfNeeded(_ result: GuestLinkResult) {
        guard result.guestLinked else { return }
        if result.linkedDecksCount <= 0 {
            guestLinkToast = "Account linked!"
        } else if result.linkedDecksCount == 1 {
            guestLinkToast = "Synced 1 deck to your account"
        } else {
            guestLinkToast = "Synced \(result.linkedDecksCount) decks to your account"
        }
    }

    @MainActor
    func dismissGuestLinkToast() {
        guestLinkToast = nil
    }

    @MainActor
    func noteCompletedSession(isGuest: Bool) {
        guard isGuest else { return }
        if !UserDefaults.standard.bool(forKey: Self.firstSessionPromptKey) {
            pendingSaveProgressPrompt = .firstSession
        }
    }

    @MainActor
    func noteSaveProgressDismissed() {
        showGuestSyncBanner = true
        UserDefaults.standard.set(true, forKey: Self.guestBannerKey)
    }

    @MainActor
    func noteLinkedAccount() {
        showGuestSyncBanner = false
        pendingSaveProgressPrompt = nil
        UserDefaults.standard.set(false, forKey: Self.guestBannerKey)
    }

    @MainActor
    func noteUploadedRealDeck(isGuest: Bool) {
        guard isGuest else { return }
        let sawFirstPrompt = UserDefaults.standard.bool(forKey: Self.firstSessionPromptKey)
        let sawUploadPrompt = UserDefaults.standard.bool(forKey: Self.uploadPromptKey)
        guard sawFirstPrompt, !sawUploadPrompt else { return }
        pendingSaveProgressPrompt = .firstUpload
    }

    @MainActor
    func markSaveProgressPromptPresented() {
        switch pendingSaveProgressPrompt {
        case .firstSession:
            UserDefaults.standard.set(true, forKey: Self.firstSessionPromptKey)
        case .firstUpload:
            UserDefaults.standard.set(true, forKey: Self.uploadPromptKey)
        case .none:
            break
        }
        pendingSaveProgressPrompt = nil
    }

    @MainActor
    func clearPendingSaveProgressPrompt() {
        pendingSaveProgressPrompt = nil
    }
}

enum SaveProgressPrompt: Equatable {
    case firstSession
    case firstUpload
}

enum AppTab: Hashable {
    case home
    case revision
}
