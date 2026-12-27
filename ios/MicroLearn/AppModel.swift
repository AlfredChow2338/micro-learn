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

    let api: APIClient

    init(api: APIClient = APIClient()) {
        self.api = api
    }

    var dueCount: Int {
        decks.filter { $0.status == .ready }.reduce(0) { $0 + $1.dueCount }
    }

    var hasReadyDeck: Bool {
        decks.contains { $0.status == .ready && $0.cardCount > 0 }
    }

    var hasProcessingDeck: Bool {
        decks.contains { $0.status == .processing }
    }

    @MainActor
    func refreshDecks() async {
        isLoadingDecks = decks.isEmpty
        do {
            decks = try await api.listDecks()
            homeError = nil
        } catch {
            homeError = error.localizedDescription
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
            if homeError == nil {
                homeError = error.localizedDescription
            }
        }
    }

    @MainActor
    func startSession(deckId: String? = nil, retryMissedFromSessionId: String? = nil) async {
        isStartingSession = true
        defer { isStartingSession = false }
        do {
            activeSession = try await api.createSession(
                deckId: deckId,
                retryMissedFromSessionId: retryMissedFromSessionId
            )
            sessionSummary = nil
            homeError = nil
        } catch {
            homeError = error.localizedDescription
        }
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
    }
}
