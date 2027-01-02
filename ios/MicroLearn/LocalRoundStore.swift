import Foundation

struct ActiveRoundSnapshot: Codable, Hashable {
    var session: SessionPayload
    var deckId: String?
    var isStarter: Bool
    var answeredCardIds: [String]
    var localAnswers: [String: LocalAnswerRecord]
    var elapsedSeconds: Int
    var startedAt: Date
    var resumeIndex: Int
}

enum LocalRoundStore {
    private static let fileName = "active-round.json"

    static func load() -> ActiveRoundSnapshot? {
        guard let url = fileURL(), let data = try? Data(contentsOf: url) else { return nil }
        return try? decoder.decode(ActiveRoundSnapshot.self, from: data)
    }

    static func save(_ snapshot: ActiveRoundSnapshot) {
        guard let url = fileURL() else { return }
        do {
            let data = try encoder.encode(snapshot)
            try data.write(to: url, options: [.atomic])
        } catch {
            // Persistence is best-effort; the in-memory round still continues.
        }
    }

    static func clear() {
        guard let url = fileURL() else { return }
        try? FileManager.default.removeItem(at: url)
    }

    private static func fileURL() -> URL? {
        guard let folder = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first else {
            return nil
        }
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        return folder.appendingPathComponent(fileName)
    }

    private static let encoder: JSONEncoder = {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        return encoder
    }()

    private static let decoder: JSONDecoder = {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        return decoder
    }()
}
