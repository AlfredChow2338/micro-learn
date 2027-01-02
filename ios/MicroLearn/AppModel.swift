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
    var recentSessions: [SessionHistoryItem] = []
    var historySessions: [SessionHistoryItem] = []
    var historyTotal = 0
    var historyOffset = 0
    var isLoadingHistory = false
    var showHistory = false
    var selectedHistorySession: SessionHistoryItem?
    var resumeSnapshot: ActiveRoundSnapshot?
    var sessionResumeIndex = 0
    var sessionElapsedSeconds = 0
    var preferences = UserPreferences()
    var dailyGoalDraft = 1
    var pendingReviewLaunch: PendingReviewLaunch?

    let api: APIClient
    let analytics: AnalyticsTracker
    let offlineQueue = OfflineAnswerQueue.shared

    private static let firstSessionPromptKey = "activation.shownFirstSessionSavePrompt"
    private static let uploadPromptKey = "activation.shownUploadSavePrompt"
    private static let guestBannerKey = "activation.showGuestSyncBanner"

    init(api: APIClient = APIClient()) {
        self.api = api
        self.analytics = AnalyticsTracker(api: api)
        showGuestSyncBanner = UserDefaults.standard.bool(forKey: Self.guestBannerKey)
        resumeSnapshot = LocalRoundStore.load()
        offlineQueue.api = api
        offlineQueue.start()
        offlineQueue.onFlush = { [weak self] in
            await self?.refreshHistory()
            await self?.refreshStats()
        }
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
        max(stats?.dailyGoal ?? preferences.dailyGoalRounds, 1)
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
        await refreshHistory()
        await refreshActiveSession()
        await syncPreferences()
        await offlineQueue.flush(using: api)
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
        await prepareForNewRound()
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
            localSessionStartedAt = DateProvider.now
            sessionResumeIndex = 0
            sessionElapsedSeconds = 0
            persistActiveRound()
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
        await prepareForNewRound()
        snapshotHabitState()
        do {
            activeSession = try await api.createSession(deckId: deckId, cardCount: 6, topic: topic)
            lastSessionDeckId = deckId
            lastSessionWasStarter = false
            sessionSummary = nil
            localSessionAnswers = [:]
            localSessionStartedAt = DateProvider.now
            sessionResumeIndex = 0
            sessionElapsedSeconds = 0
            persistActiveRound()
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
        await prepareForNewRound()
        snapshotHabitState()
        do {
            activeSession = try await api.createSession(deckId: deckId)
            lastSessionDeckId = deckId
            lastSessionWasStarter = false
            sessionSummary = nil
            localSessionAnswers = [:]
            localSessionStartedAt = DateProvider.now
            sessionResumeIndex = 0
            sessionElapsedSeconds = 0
            persistActiveRound()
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
        await prepareForNewRound()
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
            localSessionStartedAt = DateProvider.now
            sessionResumeIndex = 0
            sessionElapsedSeconds = 0
            persistActiveRound()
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
        sessionResumeIndex = 0
        sessionElapsedSeconds = 0
        persistActiveRound()
        homeError = nil
        analytics.track(.sessionStarted, sessionId: activeSession?.sessionId, properties: ["deck": "starter"])
    }

    @MainActor
    func startNextRound() async {
        isStartingSession = true
        defer { isStartingSession = false }
        await prepareForNewRound()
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
                localSessionStartedAt = DateProvider.now
                sessionResumeIndex = 0
                sessionElapsedSeconds = 0
                persistActiveRound()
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
            localSessionAnswers = [:]
            localSessionStartedAt = DateProvider.now
            sessionResumeIndex = 0
            sessionElapsedSeconds = 0
            persistActiveRound()
            homeError = nil
            analytics.track(.sessionStarted, sessionId: activeSession?.sessionId)
            return
        } catch {
            // Mixed review can fail when no remote decks are ready.
        }
        do {
            activeSession = try await api.startWeaknessSession()
            sessionSummary = nil
            localSessionAnswers = [:]
            localSessionStartedAt = DateProvider.now
            sessionResumeIndex = 0
            sessionElapsedSeconds = 0
            persistActiveRound()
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
                localSessionAnswers = [:]
                localSessionStartedAt = DateProvider.now
                sessionResumeIndex = 0
                sessionElapsedSeconds = 0
                persistActiveRound()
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
            explanation: result.explanation,
            request: request,
            guessed: request.guessed,
            answeredAt: ISO8601DateFormatter().string(from: DateProvider.now)
        )
        persistActiveRound()
    }

    @MainActor
    func completeLocalSession() {
        guard let session = activeSession, StarterDeck.isLocalSession(session.sessionId) else { return }
        let started = localSessionStartedAt ?? Date()
        let answers = localSessionAnswers
        let summary = StarterDeck.complete(
            session: session,
            answers: answers,
            startedAt: started
        )
        finishSession(summary)
        Task { await syncCompletedStarterSession(session: session, answers: answers, summary: summary, startedAt: started) }
    }

    @MainActor
    func startWeaknessSession(deckId: String? = nil, topic: String? = nil) async {
        isStartingSession = true
        defer { isStartingSession = false }
        await prepareForNewRound()
        snapshotHabitState()
        do {
            activeSession = try await api.startWeaknessSession(deckId: deckId, topic: topic)
            lastSessionWasStarter = false
            sessionSummary = nil
            localSessionAnswers = [:]
            localSessionStartedAt = DateProvider.now
            sessionResumeIndex = 0
            sessionElapsedSeconds = 0
            persistActiveRound()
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
        LocalRoundStore.clear()
        resumeSnapshot = nil
        Task {
            await refreshStats()
            await refreshRevision()
            await refreshWeaknesses()
            await refreshHistory()
        }
    }

    @MainActor
    func closeSession() {
        pauseSession()
        sessionSummary = nil
    }

    @MainActor
    func pauseSession() {
        persistActiveRound()
        if activeSession != nil {
            resumeSnapshot = LocalRoundStore.load()
        }
        activeSession = nil
        sessionSummary = nil
    }

    @MainActor
    func applyAPIBaseURLOverride() {
        api.applyBaseURLOverride(apiBaseURLDraft)
        apiBaseURLDraft = api.baseURL.absoluteString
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
        recentSessions = []
        historySessions = []
        historyTotal = 0
        showHistory = false
        selectedHistorySession = nil
        resumeSnapshot = nil
        sessionResumeIndex = 0
        sessionElapsedSeconds = 0
        LocalHabitStore.reset()
        LocalRoundStore.clear()
        offlineQueue.reset()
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

    var resumeProgressLabel: String {
        guard let snapshot = resumeSnapshot else { return "Resume 60s round" }
        let done = snapshot.answeredCardIds.count
        let total = snapshot.session.cards.count
        return "Resume 60s round (\(done)/\(total) done)"
    }

    @MainActor
    func prepareForNewRound() async {
        await offlineQueue.flush(using: api)
        await abandonPriorActiveSessions()
    }

    @MainActor
    func abandonPriorActiveSessions() async {
        var sessionIds: Set<String> = []
        if let snapshotId = resumeSnapshot?.session.sessionId, !StarterDeck.isLocalSession(snapshotId) {
            sessionIds.insert(snapshotId)
        }
        if let activeId = activeSession?.sessionId, !StarterDeck.isLocalSession(activeId) {
            sessionIds.insert(activeId)
        }
        do {
            if let remoteId = try await api.fetchActiveSession().session?.sessionId {
                sessionIds.insert(remoteId)
            }
        } catch {
            // Local snapshot is enough to abandon while the active lookup is unreachable.
        }
        for sessionId in sessionIds {
            do {
                _ = try await api.abandonSession(sessionId: sessionId)
            } catch {
                if (error as? APIClientError)?.isOffline == true {
                    offlineQueue.enqueue(.abandon(sessionId: sessionId))
                }
            }
        }
        LocalRoundStore.clear()
        resumeSnapshot = nil
        localSessionAnswers = [:]
        localSessionStartedAt = nil
        sessionResumeIndex = 0
        sessionElapsedSeconds = 0
    }

    @MainActor
    func queueReviewLaunch(_ launch: PendingReviewLaunch) {
        pendingReviewLaunch = launch
        showHistory = false
        selectedHistorySession = nil
    }

    @MainActor
    func launchPendingReviewSessionIfNeeded() async {
        guard let launch = pendingReviewLaunch else { return }
        pendingReviewLaunch = nil
        switch launch {
        case .retryMissed(let sessionId):
            await startSession(retryMissedFromSessionId: sessionId)
        case .drillAgain(let deckId):
            if let deckId, !deckId.isEmpty {
                await startSession(deckId: deckId)
            } else {
                await startDailyMix()
            }
        }
    }

    @MainActor
    func persistActiveRound() {
        guard let session = activeSession else { return }
        let answered = session.cards.compactMap { card -> String? in
            if localSessionAnswers[card.id] != nil { return card.id }
            return nil
        }
        let started = localSessionStartedAt ?? DateProvider.now
        let elapsed = max(sessionElapsedSeconds, Int(DateProvider.now.timeIntervalSince(started)))
        sessionElapsedSeconds = elapsed
        let snapshot = ActiveRoundSnapshot(
            session: session,
            deckId: lastSessionDeckId,
            isStarter: lastSessionWasStarter || StarterDeck.isLocalSession(session.sessionId),
            answeredCardIds: answered,
            localAnswers: localSessionAnswers,
            elapsedSeconds: elapsed,
            startedAt: started,
            resumeIndex: min(sessionResumeIndex, max(session.cards.count - 1, 0))
        )
        LocalRoundStore.save(snapshot)
        resumeSnapshot = snapshot
    }

    @MainActor
    func noteAnsweredCard(_ cardId: String, record: LocalAnswerRecord? = nil) {
        if let record {
            localSessionAnswers[cardId] = record
        }
        persistActiveRound()
    }

    @MainActor
    func refreshHistory() async {
        do {
            let response = try await api.listSessions(limit: 20, offset: 0, status: .completed)
            recentSessions = Array(response.sessions.prefix(3))
            if historySessions.isEmpty || historyOffset == 0 {
                historySessions = response.sessions
                historyTotal = response.total
                historyOffset = response.sessions.count
            }
        } catch {
            // Keep local recent tests while offline.
        }
    }

    @MainActor
    func loadMoreHistory() async {
        guard !isLoadingHistory, historySessions.count < historyTotal else { return }
        isLoadingHistory = true
        defer { isLoadingHistory = false }
        do {
            let response = try await api.listSessions(limit: 20, offset: historyOffset, status: .completed)
            historySessions.append(contentsOf: response.sessions)
            historyTotal = response.total
            historyOffset = historySessions.count
        } catch {
            homeError = error.localizedDescription
        }
    }

    @MainActor
    func refreshActiveSession() async {
        if let local = LocalRoundStore.load() {
            resumeSnapshot = local
        }
        do {
            let response = try await api.fetchActiveSession()
            guard let remote = response.session else {
                if resumeSnapshot?.isStarter != true {
                    // Keep a local starter snapshot even if the server has no remote round.
                    if resumeSnapshot?.isStarter != true && LocalRoundStore.load() == nil {
                        resumeSnapshot = nil
                    }
                }
                return
            }
            if resumeSnapshot == nil || resumeSnapshot?.session.sessionId != remote.sessionId {
                var localAnswers: [String: LocalAnswerRecord] = [:]
                for answer in remote.answers {
                    localAnswers[answer.cardId] = LocalAnswerRecord(
                        isCorrect: answer.isCorrect,
                        yourAnswer: answer.submittedAnswer,
                        correctAnswer: answer.correctAnswer,
                        explanation: answer.explanation,
                        guessed: answer.guessed,
                        answeredAt: answer.answeredAt
                    )
                }
                let snapshot = ActiveRoundSnapshot(
                    session: remote.payload,
                    deckId: remote.deckId,
                    isStarter: false,
                    answeredCardIds: remote.answers.map(\.cardId),
                    localAnswers: localAnswers,
                    elapsedSeconds: remote.elapsedSeconds,
                    startedAt: DateProvider.now,
                    resumeIndex: remote.nextUnansweredIndex
                )
                LocalRoundStore.save(snapshot)
                resumeSnapshot = snapshot
            }
        } catch {
            resumeSnapshot = LocalRoundStore.load() ?? resumeSnapshot
        }
    }

    @MainActor
    func resumeActiveRound() async {
        await offlineQueue.flush(using: api)
        snapshotHabitState()
        if let snapshot = resumeSnapshot ?? LocalRoundStore.load() {
            activeSession = snapshot.session
            lastSessionDeckId = snapshot.deckId
            lastSessionWasStarter = snapshot.isStarter
            localSessionAnswers = snapshot.localAnswers
            localSessionStartedAt = snapshot.startedAt
            sessionElapsedSeconds = snapshot.elapsedSeconds
            sessionResumeIndex = snapshot.resumeIndex
            sessionSummary = nil
            resumeSnapshot = snapshot
            return
        }
        await refreshActiveSession()
        if let snapshot = resumeSnapshot {
            await resumeActiveRound()
            _ = snapshot
        }
    }

    @MainActor
    func dismissActiveRound() async {
        let sessionId = resumeSnapshot?.session.sessionId
        LocalRoundStore.clear()
        resumeSnapshot = nil
        localSessionAnswers = [:]
        localSessionStartedAt = nil
        sessionResumeIndex = 0
        sessionElapsedSeconds = 0
        guard let sessionId, !StarterDeck.isLocalSession(sessionId) else { return }
        do {
            _ = try await api.abandonSession(sessionId: sessionId)
        } catch {
            // Banner is already dismissed locally.
        }
        analytics.track(.sessionAbandoned, sessionId: sessionId)
    }

    @MainActor
    func syncPreferences() async {
        do {
            let remote = try await api.fetchPreferences()
            if remote.updatedAt == nil || remote.updatedAt?.isEmpty == true {
                await pushPreferences()
                return
            }
            preferences = remote
            dailyGoalDraft = remote.dailyGoalRounds
            await reminderManager.applyRemotePreferences(remote)
        } catch {
            dailyGoalDraft = preferences.dailyGoalRounds
        }
    }

    @MainActor
    func pushPreferences() async {
        preferences.dailyGoalRounds = max(1, dailyGoalDraft)
        preferences.reminderEnabled = reminderManager.isEnabled
        preferences.reminderHour = reminderManager.preset.hour
        preferences.reminderMinute = reminderManager.preset.minute
        preferences.timezone = DateProvider.timeZoneName
        do {
            preferences = try await api.updatePreferences(preferences)
            await refreshStats()
        } catch {
            // Local reminder settings still apply while offline.
        }
    }

    @MainActor
    func updateDailyGoal(_ value: Int) async {
        dailyGoalDraft = min(max(value, 1), 5)
        await pushPreferences()
    }

    @MainActor
    func syncCompletedStarterSession(
        session: SessionPayload,
        answers: [String: LocalAnswerRecord],
        summary: SessionCompleteResponse,
        startedAt: Date
    ) async {
        let formatter = ISO8601DateFormatter()
        let payload = StarterSessionSyncRequest(
            clientSessionId: StarterDeck.clientSessionId(from: session.sessionId),
            cards: StarterDeck.syncCards(from: session),
            answers: StarterDeck.syncAnswers(from: answers),
            elapsedSeconds: Int(summary.elapsedSeconds.rounded()),
            startedAt: formatter.string(from: startedAt),
            completedAt: formatter.string(from: DateProvider.now)
        )
        do {
            _ = try await api.syncStarterSession(payload)
            await refreshHistory()
            await refreshStats()
        } catch {
            if (error as? APIClientError)?.isOffline == true {
                offlineQueue.enqueue(.starterSync(payload))
            }
        }
    }

    @MainActor
    func submitRemoteAnswer(sessionId: String, answer: AnswerRequest) async throws -> AnswerResponse {
        var payload = answer
        payload.elapsedSeconds = sessionElapsedSeconds
        do {
            let result = try await api.submitAnswer(sessionId: sessionId, answer: payload)
            noteAnsweredCard(
                answer.cardId,
                record: LocalAnswerRecord(
                    isCorrect: result.isCorrect,
                    yourAnswer: "",
                    correctAnswer: result.correctAnswer,
                    explanation: result.explanation,
                    request: payload
                )
            )
            return result
        } catch {
            if (error as? APIClientError)?.isOffline == true {
                offlineQueue.enqueue(.answer(sessionId: sessionId, request: payload))
                noteAnsweredCard(
                    answer.cardId,
                    record: LocalAnswerRecord(
                        isCorrect: false,
                        yourAnswer: "",
                        correctAnswer: "",
                        explanation: "Saved — will sync",
                        request: payload,
                        pendingSync: true
                    )
                )
                return AnswerResponse(
                    isCorrect: false,
                    explanation: "Saved — will sync",
                    correctAnswer: "",
                    savedOffline: true
                )
            }
            throw error
        }
    }

    @MainActor
    func completeRemoteSession(sessionId: String) async throws -> SessionCompleteResponse {
        do {
            return try await api.completeSession(sessionId: sessionId, elapsedSeconds: sessionElapsedSeconds)
        } catch {
            if (error as? APIClientError)?.isOffline == true {
                offlineQueue.enqueue(.complete(sessionId: sessionId, elapsedSeconds: sessionElapsedSeconds))
                return localOfflineSummary(sessionId: sessionId)
            }
            throw error
        }
    }

    @MainActor
    private func localOfflineSummary(sessionId: String) -> SessionCompleteResponse {
        let totalCards = activeSession?.cards.count ?? localSessionAnswers.count
        let pendingSync = localSessionAnswers.values.contains { $0.pendingSync || $0.explanation == "Saved — will sync" }
        let correctCount = pendingSync ? 0 : localSessionAnswers.values.filter(\.isCorrect).count
        return SessionCompleteResponse(
            sessionId: sessionId,
            totalCards: totalCards,
            correctCount: correctCount,
            elapsedSeconds: Double(sessionElapsedSeconds),
            missedItems: [],
            savedOffline: true,
            isPendingSync: pendingSync
        )
    }
}

enum SaveProgressPrompt: Equatable {
    case firstSession
    case firstUpload
}

enum PendingReviewLaunch: Equatable {
    case retryMissed(String)
    case drillAgain(String?)
}

enum AppTab: Hashable {
    case home
    case revision
}
