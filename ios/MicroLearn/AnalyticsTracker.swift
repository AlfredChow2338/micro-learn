import Foundation

enum AnalyticsEventName: String, Codable {
    case sessionStarted = "session_started"
    case sessionCompleted = "session_completed"
    case sessionAbandoned = "session_abandoned"
    case summaryCtaTapped = "summary_cta_tapped"
    case uploadSucceeded = "upload_succeeded"
    case uploadFailed = "upload_failed"
}

struct AnalyticsEventPayload: Codable, Hashable {
    let eventId: String
    let eventName: String
    var sessionId: String? = nil
    var properties: [String: String] = [:]
    var clientTs: String? = nil
}

struct AnalyticsEventsResponse: Codable, Hashable {
    let accepted: Int
    var duplicates: Int = 0
}

final class AnalyticsTracker: @unchecked Sendable {
    private let api: APIClient

    init(api: APIClient) {
        self.api = api
    }

    func track(
        _ name: AnalyticsEventName,
        sessionId: String? = nil,
        properties: [String: String] = [:]
    ) {
        let payload = AnalyticsEventPayload(
            eventId: UUID().uuidString.lowercased(),
            eventName: name.rawValue,
            sessionId: sessionId,
            properties: properties,
            clientTs: ISO8601DateFormatter().string(from: DateProvider.now)
        )
        let api = self.api
        Task.detached(priority: .utility) {
            try? await api.postEvent(payload)
        }
    }
}
