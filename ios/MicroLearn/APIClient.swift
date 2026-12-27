import Foundation

enum APIClientError: LocalizedError {
    case invalidURL
    case badStatus(Int, String)
    case decoding(Error)
    case transport(Error)

    var errorDescription: String? {
        switch self {
        case .invalidURL:
            return "The API URL is invalid."
        case .badStatus(_, let message):
            return message
        case .decoding:
            return "The server returned an unexpected payload."
        case .transport(let error):
            return error.localizedDescription
        }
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

final class APIClient {
    var baseURL: URL
    private let session: URLSession
    private let decoder: JSONDecoder
    private let encoder: JSONEncoder

    init(baseURL: URL = APIConfig.resolvedBaseURL(), session: URLSession = .shared) {
        self.baseURL = baseURL
        self.session = session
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
        try await get("/health")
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

    func createSession(deckId: String? = nil, retryMissedFromSessionId: String? = nil, cardCount: Int = 5) async throws -> SessionPayload {
        let body = CreateSessionRequest(
            deckId: deckId,
            retryMissedFromSessionId: retryMissedFromSessionId,
            cardCount: cardCount
        )
        return try await post("/v1/sessions", body: body)
    }

    func submitAnswer(sessionId: String, answer: AnswerRequest) async throws -> AnswerResponse {
        try await post("/v1/sessions/\(sessionId)/answers", body: answer)
    }

    func completeSession(sessionId: String) async throws -> SessionCompleteResponse {
        try await post("/v1/sessions/\(sessionId)/complete", body: Optional<String>.none)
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

    private func get<T: Decodable>(_ path: String) async throws -> T {
        let request = try makeRequest(path: path, method: "GET")
        return try await send(request)
    }

    private func post<T: Decodable, Body: Encodable>(_ path: String, body: Body?) async throws -> T {
        var request = try makeRequest(path: path, method: "POST")
        if let body {
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try encoder.encode(body)
        } else {
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = Data("{}".utf8)
        }
        return try await send(request)
    }

    private func uploadMultipart(
        fileData: Data?,
        filename: String?,
        mimeType: String?,
        title: String?,
        text: String?
    ) async throws -> Deck {
        let boundary = "Boundary-\(UUID().uuidString)"
        var request = try makeRequest(path: "/v1/materials", method: "POST")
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
        return try await send(request)
    }

    private func multipartField(name: String, value: String, boundary: String) -> Data {
        var data = Data()
        data.append("--\(boundary)\r\n".data(using: .utf8)!)
        data.append("Content-Disposition: form-data; name=\"\(name)\"\r\n\r\n".data(using: .utf8)!)
        data.append("\(value)\r\n".data(using: .utf8)!)
        return data
    }

    private func makeRequest(path: String, method: String) throws -> URLRequest {
        guard let url = URL(string: path, relativeTo: baseURL) else {
            throw APIClientError.invalidURL
        }
        var request = URLRequest(url: url)
        request.httpMethod = method
        request.timeoutInterval = 30
        return request
    }

    private func send<T: Decodable>(_ request: URLRequest) async throws -> T {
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
        guard (200..<300).contains(http.statusCode) else {
            let message = (try? decoder.decode(APIErrorBody.self, from: data))?.detail
                ?? String(data: data, encoding: .utf8)
                ?? "Request failed"
            throw APIClientError.badStatus(http.statusCode, message)
        }
        do {
            return try decoder.decode(T.self, from: data)
        } catch {
            throw APIClientError.decoding(error)
        }
    }

    private func mimeType(for filename: String) -> String {
        switch URL(fileURLWithPath: filename).pathExtension.lowercased() {
        case "pdf": return "application/pdf"
        case "png": return "image/png"
        default: return "text/plain"
        }
    }
}
