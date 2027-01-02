import Foundation

enum APIClientError: LocalizedError {
    case invalidURL
    case unauthorized(String)
    case badStatus(Int, String)
    case decoding(Error)
    case transport(Error)

    var errorDescription: String? {
        switch self {
        case .invalidURL:
            return "The API URL is invalid."
        case .unauthorized(let message):
            return message
        case .badStatus(_, let message):
            return message
        case .decoding:
            return "The server returned an unexpected payload."
        case .transport(let error):
            return error.localizedDescription
        }
    }

    var isOffline: Bool {
        if case .transport = self { return true }
        return false
    }
}

enum APIConfig {
    static let overrideKey = "API_BASE_URL"
    static let debugDefault = "https://micro-learn-l9pa.onrender.com"
    static let releasePlaceholder = "https://micro-learn-l9pa.onrender.com"

    static func resolvedBaseURL() -> URL {
        if let override = UserDefaults.standard.string(forKey: overrideKey),
           let url = URL(string: override),
           !override.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return url
        }
        if let plist = Bundle.main.object(forInfoDictionaryKey: "API_BASE_URL") as? String,
           let url = URL(string: plist),
           !plist.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return url
        }
        #if DEBUG
        return URL(string: debugDefault)!
        #else
        return URL(string: releasePlaceholder)!
        #endif
    }

    static func setOverride(_ raw: String?) {
        let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        if trimmed.isEmpty {
            UserDefaults.standard.removeObject(forKey: overrideKey)
        } else {
            UserDefaults.standard.set(trimmed, forKey: overrideKey)
        }
    }
}

final class APIClient: @unchecked Sendable {
    var baseURL: URL
    var onUnauthorized: (@Sendable () -> Void)?
    private let session: URLSession
    private let decoder: JSONDecoder
    private let encoder: JSONEncoder
    private let tokenProvider: @Sendable () -> String?

    init(
        baseURL: URL = APIConfig.resolvedBaseURL(),
        session: URLSession = .shared,
        tokenProvider: @escaping @Sendable () -> String? = { KeychainStore.readAccessToken() }
    ) {
        self.baseURL = baseURL
        self.session = session
        self.tokenProvider = tokenProvider
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        self.decoder = decoder
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        self.encoder = encoder
    }

    func applyBaseURLOverride(_ raw: String?) {
        APIConfig.setOverride(raw)
        baseURL = APIConfig.resolvedBaseURL()
    }

    func health() async throws -> HealthResponse {
        try await get("/health", authenticated: false)
    }

    func signInWithApple(
        identityToken: String,
        fullName: String?,
        email: String?,
        guestToken: String?
    ) async throws -> AuthResponse {
        let body = AppleAuthRequest(
            identityToken: identityToken,
            fullName: fullName,
            email: email,
            guestToken: guestToken
        )
        return try await post(
            "/v1/auth/apple",
            body: body,
            authenticated: false,
            bearerToken: guestToken,
            timeout: 60
        )
    }

    func signInAsGuest() async throws -> AuthResponse {
        try await post("/v1/auth/guest", body: Optional<String>.none, authenticated: false, timeout: 60)
    }

    func fetchMe() async throws -> UserProfile {
        let response: MeResponse = try await get("/v1/auth/me", timeout: 60)
        return response.user
    }

    func deleteAccount() async throws {
        try await delete("/v1/auth/me")
    }

    func googleStartURL(
        appRedirect: String = "microlearn://auth/callback",
        guestToken: String? = nil
    ) -> URL {
        let start = URL(string: "/v1/auth/google/start", relativeTo: baseURL)?.absoluteURL
            ?? baseURL.appendingPathComponent("v1/auth/google/start")
        var components = URLComponents(url: start, resolvingAgainstBaseURL: false)
        var items = [URLQueryItem(name: "app_redirect", value: appRedirect)]
        if let guestToken, !guestToken.isEmpty {
            items.append(URLQueryItem(name: "guest_token", value: guestToken))
        }
        components?.queryItems = items
        return components?.url ?? start
    }

    func ensureGoogleOAuthConfigured(guestToken: String? = nil) async throws {
        let url = googleStartURL(guestToken: guestToken)
        var request = URLRequest(url: url)
        request.httpMethod = "GET"
        request.timeoutInterval = 60
        let (_, response) = try await session.data(for: request, delegate: RedirectBlockingDelegate.shared)
        guard let http = response as? HTTPURLResponse else {
            throw APIClientError.badStatus(-1, "No HTTP response")
        }
        if http.statusCode == 503 {
            throw APIClientError.badStatus(503, "Google sign-in is not configured on the server yet.")
        }
        if !(200..<400).contains(http.statusCode) {
            throw APIClientError.badStatus(http.statusCode, "Google sign-in is unavailable right now.")
        }
    }

    func listDecks() async throws -> [Deck] {
        let response: DeckListResponse = try await get("/v1/decks")
        return response.decks
    }

    func uploadFile(fileURL: URL, title: String?) async throws -> Deck {
        let accessed = fileURL.startAccessingSecurityScopedResource()
        defer {
            if accessed { fileURL.stopAccessingSecurityScopedResource() }
        }
        let data = try Data(contentsOf: fileURL)
        let filename = fileURL.lastPathComponent
        let mime = mimeType(for: filename)
        return try await uploadMultipart(
            fileData: data,
            filename: filename,
            mimeType: mime,
            title: title,
            text: nil
        )
    }

    func uploadPNG(data: Data, filename: String = "photo.png", title: String?) async throws -> Deck {
        try await uploadMultipart(
            fileData: data,
            filename: filename,
            mimeType: "image/png",
            title: title,
            text: nil
        )
    }

    func uploadPaste(text: String, title: String?) async throws -> Deck {
        try await uploadMultipart(
            fileData: nil,
            filename: nil,
            mimeType: nil,
            title: title,
            text: text
        )
    }

    func createSession(
        deckId: String? = nil,
        retryMissedFromSessionId: String? = nil,
        cardCount: Int = 5,
        topic: String? = nil,
        mode: String? = nil
    ) async throws -> SessionPayload {
        let body = CreateSessionRequest(
            deckId: deckId,
            retryMissedFromSessionId: retryMissedFromSessionId,
            cardCount: cardCount,
            topic: topic,
            mode: mode
        )
        return try await post("/v1/sessions", body: body)
    }

    func submitAnswer(sessionId: String, answer: AnswerRequest) async throws -> AnswerResponse {
        try await post("/v1/sessions/\(sessionId)/answers", body: answer)
    }

    func listSessions(
        limit: Int = 20,
        offset: Int = 0,
        status: SessionStatus? = nil
    ) async throws -> SessionHistoryResponse {
        var items = [
            URLQueryItem(name: "limit", value: String(limit)),
            URLQueryItem(name: "offset", value: String(offset)),
        ]
        if let status {
            items.append(URLQueryItem(name: "status", value: status.rawValue))
        }
        var components = URLComponents()
        components.queryItems = items
        let query = components.percentEncodedQuery ?? ""
        return try await get("/v1/sessions?\(query)")
    }

    func fetchSession(sessionId: String) async throws -> SessionDetailResponse {
        try await get("/v1/sessions/\(sessionId)")
    }

    func fetchActiveSession() async throws -> ActiveSessionResponse {
        try await get("/v1/sessions/active")
    }

    func abandonSession(sessionId: String) async throws -> AbandonSessionResponse {
        try await post("/v1/sessions/\(sessionId)/abandon", body: Optional<String>.none)
    }

    func fetchPreferences() async throws -> UserPreferences {
        try await get("/v1/preferences")
    }

    func updatePreferences(_ preferences: UserPreferences) async throws -> UserPreferences {
        try await put("/v1/preferences", body: preferences)
    }

    func syncStarterSession(_ body: StarterSessionSyncRequest) async throws -> StarterSessionSyncResponse {
        try await post("/v1/sessions/starter/sync", body: body)
    }

    func markAnswerGuessed(sessionId: String, cardId: String) async throws -> AnswerResponse {
        try await patch(
            "/v1/sessions/\(sessionId)/answers/\(cardId)/guess",
            body: GuessAnswerRequest(guessed: true)
        )
    }

    func fetchRevisionConcepts() async throws -> RevisionConceptsResponse {
        try await get("/v1/revision/concepts")
    }

    func completeSession(sessionId: String, elapsedSeconds: Int? = nil) async throws -> SessionCompleteResponse {
        try await post(
            "/v1/sessions/\(sessionId)/complete",
            body: CompleteSessionRequest(elapsedSeconds: elapsedSeconds)
        )
    }

    func fetchWeaknesses(deckId: String? = nil) async throws -> WeaknessesResponse {
        var path = "/v1/weaknesses"
        if let deckId, !deckId.isEmpty {
            let encoded = deckId.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? deckId
            path += "?deck_id=\(encoded)"
        }
        return try await get(path)
    }

    func startWeaknessSession(deckId: String? = nil, topic: String? = nil, maxCards: Int = 8) async throws -> SessionPayload {
        let body = WeaknessSessionRequest(deckId: deckId, maxCards: maxCards, topic: topic)
        return try await post("/v1/sessions/weaknesses", body: body)
    }

    func fetchStats(tzName: String, tzOffsetMinutes: Int) async throws -> HabitStats {
        var components = URLComponents()
        components.queryItems = [
            URLQueryItem(name: "tz_name", value: tzName),
            URLQueryItem(name: "tz_offset_minutes", value: String(tzOffsetMinutes)),
        ]
        let query = components.percentEncodedQuery ?? ""
        let path = query.isEmpty ? "/v1/stats" : "/v1/stats?\(query)"
        return try await get(path)
    }

    func postEvent(_ event: AnalyticsEventPayload) async throws {
        let _: AnalyticsEventsResponse = try await post("/v1/events", body: event, timeout: 12)
    }

    private func get<T: Decodable>(
        _ path: String,
        authenticated: Bool = true,
        timeout: TimeInterval = 60
    ) async throws -> T {
        let request = try makeRequest(path: path, method: "GET", authenticated: authenticated, timeout: timeout)
        return try await send(
            request,
            clearsSessionOnUnauthorized: Self.shouldClearSessionOnUnauthorized(
                path: path,
                authenticated: authenticated,
                bearerToken: nil
            )
        )
    }

    private func post<T: Decodable, Body: Encodable>(
        _ path: String,
        body: Body?,
        authenticated: Bool = true,
        bearerToken: String? = nil,
        timeout: TimeInterval = 60
    ) async throws -> T {
        var request = try makeRequest(
            path: path,
            method: "POST",
            authenticated: authenticated,
            bearerToken: bearerToken,
            timeout: timeout
        )
        if let body {
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try encoder.encode(body)
        } else {
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = Data("{}".utf8)
        }
        return try await send(
            request,
            clearsSessionOnUnauthorized: Self.shouldClearSessionOnUnauthorized(
                path: path,
                authenticated: authenticated,
                bearerToken: bearerToken
            )
        )
    }

    private func put<T: Decodable, Body: Encodable>(
        _ path: String,
        body: Body,
        timeout: TimeInterval = 60
    ) async throws -> T {
        var request = try makeRequest(path: path, method: "PUT", authenticated: true, timeout: timeout)
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try encoder.encode(body)
        return try await send(request, clearsSessionOnUnauthorized: true)
    }

    private func patch<T: Decodable, Body: Encodable>(
        _ path: String,
        body: Body,
        timeout: TimeInterval = 60
    ) async throws -> T {
        var request = try makeRequest(path: path, method: "PATCH", authenticated: true, timeout: timeout)
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try encoder.encode(body)
        return try await send(request, clearsSessionOnUnauthorized: true)
    }

    private func delete(_ path: String) async throws {
        let request = try makeRequest(path: path, method: "DELETE", authenticated: true)
        let _: EmptyResponse = try await send(
            request,
            allowEmpty: true,
            clearsSessionOnUnauthorized: Self.shouldClearSessionOnUnauthorized(
                path: path,
                authenticated: true,
                bearerToken: nil
            )
        )
    }

    private func uploadMultipart(
        fileData: Data?,
        filename: String?,
        mimeType: String?,
        title: String?,
        text: String?
    ) async throws -> Deck {
        let boundary = "Boundary-\(UUID().uuidString)"
        var request = try makeRequest(path: "/v1/materials", method: "POST", authenticated: true)
        request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")

        var body = Data()
        if let title, !title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            body.append(multipartField(name: "title", value: title, boundary: boundary))
        }
        if let text {
            body.append(multipartField(name: "text", value: text, boundary: boundary))
        }
        if let fileData, let filename, let mimeType {
            body.append("--\(boundary)\r\n".data(using: .utf8)!)
            body.append("Content-Disposition: form-data; name=\"file\"; filename=\"\(filename)\"\r\n".data(using: .utf8)!)
            body.append("Content-Type: \(mimeType)\r\n\r\n".data(using: .utf8)!)
            body.append(fileData)
            body.append("\r\n".data(using: .utf8)!)
        }
        body.append("--\(boundary)--\r\n".data(using: .utf8)!)
        request.httpBody = body
        return try await send(request, clearsSessionOnUnauthorized: true)
    }

    private func multipartField(name: String, value: String, boundary: String) -> Data {
        var data = Data()
        data.append("--\(boundary)\r\n".data(using: .utf8)!)
        data.append("Content-Disposition: form-data; name=\"\(name)\"\r\n\r\n".data(using: .utf8)!)
        data.append("\(value)\r\n".data(using: .utf8)!)
        return data
    }

    private func makeRequest(
        path: String,
        method: String,
        authenticated: Bool,
        bearerToken: String? = nil,
        timeout: TimeInterval = 60
    ) throws -> URLRequest {
        guard let url = URL(string: path, relativeTo: baseURL) else {
            throw APIClientError.invalidURL
        }
        var request = URLRequest(url: url)
        request.httpMethod = method
        request.timeoutInterval = timeout
        if let bearerToken, !bearerToken.isEmpty {
            request.setValue("Bearer \(bearerToken)", forHTTPHeaderField: "Authorization")
        } else if authenticated, let token = tokenProvider(), !token.isEmpty {
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        return request
    }

    private func send<T: Decodable>(
        _ request: URLRequest,
        allowEmpty: Bool = false,
        clearsSessionOnUnauthorized: Bool
    ) async throws -> T {
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: request)
        } catch {
            throw APIClientError.transport(error)
        }
        guard let http = response as? HTTPURLResponse else {
            throw APIClientError.badStatus(-1, "No HTTP response")
        }
        if http.statusCode == 401 {
            if clearsSessionOnUnauthorized {
                onUnauthorized?()
            }
            let message = (try? decoder.decode(APIErrorBody.self, from: data))?.detail
                ?? "Please sign in again."
            throw APIClientError.unauthorized(message)
        }
        guard (200..<300).contains(http.statusCode) else {
            let message = (try? decoder.decode(APIErrorBody.self, from: data))?.detail
                ?? String(data: data, encoding: .utf8)
                ?? "Request failed"
            throw APIClientError.badStatus(http.statusCode, message)
        }
        if allowEmpty && (data.isEmpty || http.statusCode == 204) {
            if T.self == EmptyResponse.self, let empty = EmptyResponse() as? T {
                return empty
            }
        }
        do {
            return try decoder.decode(T.self, from: data)
        } catch {
            throw APIClientError.decoding(error)
        }
    }

    private static func shouldClearSessionOnUnauthorized(
        path: String,
        authenticated: Bool,
        bearerToken: String?
    ) -> Bool {
        let normalized = path.split(separator: "?", maxSplits: 1, omittingEmptySubsequences: false)
            .first
            .map(String.init) ?? path
        let loginOrLinkingPaths: Set<String> = [
            "/v1/auth/apple",
            "/v1/auth/google",
            "/v1/auth/guest",
        ]
        if loginOrLinkingPaths.contains(normalized) {
            return false
        }
        if !authenticated {
            return false
        }
        if let bearerToken, !bearerToken.isEmpty {
            return false
        }
        return true
    }

    private func mimeType(for filename: String) -> String {
        switch URL(fileURLWithPath: filename).pathExtension.lowercased() {
        case "pdf": return "application/pdf"
        case "png": return "image/png"
        default: return "text/plain"
        }
    }
}

private struct EmptyResponse: Decodable {}

private final class RedirectBlockingDelegate: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    static let shared = RedirectBlockingDelegate()

    func urlSession(
        _ session: URLSession,
        task: URLSessionTask,
        willPerformHTTPRedirection response: HTTPURLResponse,
        newRequest request: URLRequest,
        completionHandler: @escaping (URLRequest?) -> Void
    ) {
        completionHandler(nil)
    }
}
