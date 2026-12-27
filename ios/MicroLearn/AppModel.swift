import Foundation
import Observation

@MainActor
@Observable
final class AppModel {
    var decks: [Deck] = []
    var weaknesses: [WeaknessItem] = []
    var weakTopics: [WeakTopicSummary] = []
    var isLoadingDecks = false
    var homeError: String?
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

    let api: APIClient

    private static let firstSessionPromptKey = "activation.shownFirstSessionSavePrompt"
    private static let uploadPromptKey = "activation.shownUploadSavePrompt"
    private static let guestBannerKey = "activation.showGuestSyncBanner"

    init(api: APIClient = APIClient()) {
        self.api = api
        showGuestSyncBanner = UserDefaults.standard.bool(forKey: Self.guestBannerKey)
    }

    var displayedDecks: [Deck] {
        [StarterDeck.deck] + decks.filter { $0.id != StarterDeck.id }
    }

    var dueCount: Int {
        displayedDecks.filter { $0.status == .ready }.reduce(0) { $0 + $1.dueCount }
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
        isLoadingDecks = false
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
    func startSession(deckId: String? = nil, retryMissedFromSessionId: String? = nil) async {
        isStartingSession = true
        defer { isStartingSession = false }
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
            sessionSummary = nil
            localSessionAnswers = [:]
            localSessionStartedAt = nil
            homeError = nil
        } catch {
            homeError = error.localizedDescription
        }
    }

    @MainActor
    func startLocalStarterSession(cardIds: [String]? = nil) {
        activeSession = StarterDeck.makeSession(cardIds: cardIds)
        sessionSummary = nil
        localSessionAnswers = [:]
        localSessionStartedAt = Date()
        homeError = nil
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
        do {
            activeSession = try await api.startWeaknessSession(deckId: deckId, topic: topic)
            sessionSummary = nil
            homeError = nil
        } catch {
            homeError = error.localizedDescription
        }
    }

    @MainActor
    func finishSession(_ summary: SessionCompleteResponse) {
        sessionSummary = summary
        activeSession = nil
    }

    @MainActor
    func closeSession() {
        activeSession = nil
        sessionSummary = nil
        localSessionAnswers = [:]
        localSessionStartedAt = nil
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
        homeError = nil
        showUpload = false
        showWeaknesses = false
        activeSession = nil
        sessionSummary = nil
        showAPIOverride = false
        localSessionAnswers = [:]
        localSessionStartedAt = nil
        pendingSaveProgressPrompt = nil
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
