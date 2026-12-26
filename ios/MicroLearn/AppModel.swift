import Foundation
import Observation

@MainActor
@Observable
final class AppModel {
    var decks: [Deck] = []
    var isLoadingDecks = false
    var homeError: String?
    var showUpload = false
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
        isLoadingDecks = false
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
}
