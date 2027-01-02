import Foundation
import Network

enum OfflineQueueItem: Codable, Hashable, Identifiable {
    case answer(sessionId: String, request: AnswerRequest)
    case guess(sessionId: String, cardId: String)
    case complete(sessionId: String, elapsedSeconds: Int?)
    case starterSync(StarterSessionSyncRequest)

    var id: String {
        switch self {
        case .answer(let sessionId, let request):
            return "answer:\(sessionId):\(request.cardId)"
        case .guess(let sessionId, let cardId):
            return "guess:\(sessionId):\(cardId)"
        case .complete(let sessionId, _):
            return "complete:\(sessionId)"
        case .starterSync(let payload):
            return "starter:\(payload.clientSessionId)"
        }
    }
}

final class OfflineAnswerQueue: @unchecked Sendable {
    static let shared = OfflineAnswerQueue()

    private let monitor = NWPathMonitor()
    private let monitorQueue = DispatchQueue(label: "microlearn.offline-monitor")
    private let lock = NSLock()
    private var items: [OfflineQueueItem] = []
    private var isFlushing = false
    private var started = false
    var onFlush: (() async -> Void)?
    var api: APIClient?

    private init() {
        items = Self.loadFromDisk()
    }

    func start() {
        guard !started else { return }
        started = true
        monitor.pathUpdateHandler = { [weak self] path in
            guard path.status == .satisfied else { return }
            Task {
                await self?.flush(using: self?.api)
            }
        }
        monitor.start(queue: monitorQueue)
    }

    func enqueue(_ item: OfflineQueueItem) {
        lock.lock()
        items.removeAll { $0.id == item.id }
        items.append(item)
        let snapshot = items
        lock.unlock()
        persist(snapshot)
    }

    func flush(using api: APIClient? = nil) async {
        lock.lock()
        if isFlushing {
            lock.unlock()
            return
        }
        isFlushing = true
        let pending = items
        lock.unlock()
        defer {
            lock.lock()
            isFlushing = false
            lock.unlock()
        }
        var remaining: [OfflineQueueItem] = []
        for item in pending {
            do {
                try await submit(item, api: api)
            } catch {
                remaining.append(item)
            }
        }
        lock.lock()
        items = remaining
        let snapshot = items
        lock.unlock()
        persist(snapshot)
        if remaining.isEmpty && !pending.isEmpty {
            await onFlush?()
        }
    }

    func reset() {
        lock.lock()
        items = []
        lock.unlock()
        persist([])
    }

    private func submit(_ item: OfflineQueueItem, api: APIClient?) async throws {
        guard let api else { throw APIClientError.invalidURL }
        switch item {
        case .answer(let sessionId, let request):
            _ = try await api.submitAnswer(sessionId: sessionId, answer: request)
        case .guess(let sessionId, let cardId):
            _ = try await api.markAnswerGuessed(sessionId: sessionId, cardId: cardId)
        case .complete(let sessionId, let elapsedSeconds):
            _ = try await api.completeSession(sessionId: sessionId, elapsedSeconds: elapsedSeconds)
        case .starterSync(let payload):
            _ = try await api.syncStarterSession(payload)
        }
    }

    private func persist(_ snapshot: [OfflineQueueItem]) {
        guard let url = Self.fileURL() else { return }
        do {
            let data = try JSONEncoder().encode(snapshot)
            try data.write(to: url, options: [.atomic])
        } catch {
            // Keep the in-memory queue if disk write fails.
        }
    }

    private static func loadFromDisk() -> [OfflineQueueItem] {
        guard let url = fileURL(), let data = try? Data(contentsOf: url) else { return [] }
        return (try? JSONDecoder().decode([OfflineQueueItem].self, from: data)) ?? []
    }

    private static func fileURL() -> URL? {
        guard let folder = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first else {
            return nil
        }
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        return folder.appendingPathComponent("offline-answer-queue.json")
    }
}
