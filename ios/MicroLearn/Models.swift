import Foundation

enum DeckStatus: String, Codable, Hashable {
    case processing
    case ready
    case failed
}

enum SourceType: String, Codable, Hashable {
    case pdf
    case txt
    case png
}

enum SelfRating: String, Codable, Hashable {
    case gotIt = "got_it"
    case reviewAgain = "review_again"
}

struct HealthResponse: Codable, Hashable {
    let status: String
}

struct Deck: Codable, Identifiable, Hashable {
    let id: String
    let title: String
    let sourceFilename: String
    let sourceType: SourceType
    let status: DeckStatus
    let cardCount: Int
    let dueCount: Int
    let createdAt: String
    let errorMessage: String?
    var isStarter: Bool = false

    enum CodingKeys: String, CodingKey {
        case id, title, sourceFilename, sourceType, status, cardCount, dueCount, createdAt, errorMessage, isStarter
    }

    init(
        id: String,
        title: String,
        sourceFilename: String,
        sourceType: SourceType,
        status: DeckStatus,
        cardCount: Int,
        dueCount: Int,
        createdAt: String,
        errorMessage: String?,
        isStarter: Bool = false
    ) {
        self.id = id
        self.title = title
        self.sourceFilename = sourceFilename
        self.sourceType = sourceType
        self.status = status
        self.cardCount = cardCount
        self.dueCount = dueCount
        self.createdAt = createdAt
        self.errorMessage = errorMessage
        self.isStarter = isStarter
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(String.self, forKey: .id)
        title = try container.decode(String.self, forKey: .title)
        sourceFilename = try container.decode(String.self, forKey: .sourceFilename)
        sourceType = try container.decode(SourceType.self, forKey: .sourceType)
        status = try container.decode(DeckStatus.self, forKey: .status)
        cardCount = try container.decode(Int.self, forKey: .cardCount)
        dueCount = try container.decode(Int.self, forKey: .dueCount)
        createdAt = try container.decode(String.self, forKey: .createdAt)
        errorMessage = try container.decodeIfPresent(String.self, forKey: .errorMessage)
        isStarter = try container.decodeIfPresent(Bool.self, forKey: .isStarter) ?? false
    }
}

struct DeckListResponse: Codable, Hashable {
    let decks: [Deck]
}

struct MCQCard: Codable, Identifiable, Hashable {
    let id: String
    let type: String
    let prompt: String
    let options: [String]
    var topic: String = "General"

    enum CodingKeys: String, CodingKey {
        case id, type, prompt, options, topic
    }

    init(id: String, type: String, prompt: String, options: [String], topic: String = "General") {
        self.id = id
        self.type = type
        self.prompt = prompt
        self.options = options
        self.topic = topic
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(String.self, forKey: .id)
        type = try container.decode(String.self, forKey: .type)
        prompt = try container.decode(String.self, forKey: .prompt)
        options = try container.decode([String].self, forKey: .options)
        topic = try container.decodeIfPresent(String.self, forKey: .topic) ?? "General"
    }
}

struct FillBlankCard: Codable, Identifiable, Hashable {
    let id: String
    let type: String
    let prompt: String
    let chips: [String]
    var topic: String = "General"

    enum CodingKeys: String, CodingKey {
        case id, type, prompt, chips, topic
    }

    init(id: String, type: String, prompt: String, chips: [String], topic: String = "General") {
        self.id = id
        self.type = type
        self.prompt = prompt
        self.chips = chips
        self.topic = topic
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(String.self, forKey: .id)
        type = try container.decode(String.self, forKey: .type)
        prompt = try container.decode(String.self, forKey: .prompt)
        chips = try container.decode([String].self, forKey: .chips)
        topic = try container.decodeIfPresent(String.self, forKey: .topic) ?? "General"
    }
}

struct ConceptCard: Codable, Identifiable, Hashable {
    let id: String
    let type: String
    let title: String
    let explanation: String
    let ruleOfThumb: String
    var topic: String = "General"

    enum CodingKeys: String, CodingKey {
        case id, type, title, explanation, ruleOfThumb, topic
    }

    init(
        id: String,
        type: String,
        title: String,
        explanation: String,
        ruleOfThumb: String,
        topic: String = "General"
    ) {
        self.id = id
        self.type = type
        self.title = title
        self.explanation = explanation
        self.ruleOfThumb = ruleOfThumb
        self.topic = topic
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(String.self, forKey: .id)
        type = try container.decode(String.self, forKey: .type)
        title = try container.decode(String.self, forKey: .title)
        explanation = try container.decode(String.self, forKey: .explanation)
        ruleOfThumb = try container.decode(String.self, forKey: .ruleOfThumb)
        topic = try container.decodeIfPresent(String.self, forKey: .topic) ?? "General"
    }
}

enum ExerciseCard: Codable, Identifiable, Hashable {
    case mcq(MCQCard)
    case fillBlank(FillBlankCard)
    case conceptCard(ConceptCard)

    var id: String {
        switch self {
        case .mcq(let card): return card.id
        case .fillBlank(let card): return card.id
        case .conceptCard(let card): return card.id
        }
    }

    var topic: String {
        switch self {
        case .mcq(let card): return card.topic
        case .fillBlank(let card): return card.topic
        case .conceptCard(let card): return card.topic
        }
    }

    private enum DiscriminatorKeys: String, CodingKey {
        case type
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: DiscriminatorKeys.self)
        let type = try container.decode(String.self, forKey: .type)
        switch type {
        case "mcq":
            self = .mcq(try MCQCard(from: decoder))
        case "fill_blank":
            self = .fillBlank(try FillBlankCard(from: decoder))
        case "concept_card":
            self = .conceptCard(try ConceptCard(from: decoder))
        default:
            throw DecodingError.dataCorruptedError(
                forKey: .type,
                in: container,
                debugDescription: "Unknown card type \(type)"
            )
        }
    }

    func encode(to encoder: Encoder) throws {
        switch self {
        case .mcq(let card):
            try card.encode(to: encoder)
        case .fillBlank(let card):
            try card.encode(to: encoder)
        case .conceptCard(let card):
            try card.encode(to: encoder)
        }
    }
}

struct CreateSessionRequest: Codable, Hashable {
    var deckId: String? = nil
    var retryMissedFromSessionId: String? = nil
    var cardCount: Int = 5
    var topic: String? = nil
    var mode: String? = nil
}

struct SessionPayload: Codable, Hashable {
    let sessionId: String
    let deckTitle: String
    let cards: [ExerciseCard]
}

struct AnswerRequest: Codable, Hashable {
    let cardId: String
    var selectedOptionIndex: Int? = nil
    var filledText: String? = nil
    var selfRating: SelfRating? = nil
    var guessed: Bool = false
    var elapsedSeconds: Int? = nil
}

struct CompleteSessionRequest: Codable, Hashable {
    var elapsedSeconds: Int? = nil
}

struct GuessAnswerRequest: Codable, Hashable {
    var guessed: Bool = true
}

enum MasteryTier: String, Codable, Hashable {
    case shaky
    case building
    case strong
}

struct RevisionConcept: Codable, Identifiable, Hashable {
    let conceptId: String
    let conceptName: String
    let summary: String
    let masteryScore: Int
    let tier: MasteryTier
    let isNew: Bool
    let dueNow: Bool
    let missCount: Int
    let attempts: Int
    let nextReviewAt: String?
    let cardIds: [String]

    var id: String { conceptId }
}

struct RevisionDeck: Codable, Identifiable, Hashable {
    let deckId: String
    let deckTitle: String
    let averageScore: Int
    let dueCount: Int
    let concepts: [RevisionConcept]

    var id: String { deckId }
}

struct RevisionConceptsResponse: Codable, Hashable {
    let totalDueCount: Int
    let totalShakyCount: Int
    let decks: [RevisionDeck]
}

enum RevisionFilter: String, CaseIterable, Identifiable {
    case all
    case shaky
    case due
    case strong

    var id: String { rawValue }

    var title: String {
        switch self {
        case .all: return "All"
        case .shaky: return "Shaky"
        case .due: return "Due"
        case .strong: return "Strong"
        }
    }

    var accessibilityIdentifier: String {
        switch self {
        case .all: return "review.filter.all"
        case .shaky: return "review.filter.shaky"
        case .due: return "review.filter.due"
        case .strong: return "review.filter.mastered"
        }
    }
}

struct AnswerResponse: Codable, Hashable {
    let isCorrect: Bool
    let explanation: String
    let correctAnswer: String
    var savedOffline: Bool = false

    enum CodingKeys: String, CodingKey {
        case isCorrect, explanation, correctAnswer
    }

    init(isCorrect: Bool, explanation: String, correctAnswer: String, savedOffline: Bool = false) {
        self.isCorrect = isCorrect
        self.explanation = explanation
        self.correctAnswer = correctAnswer
        self.savedOffline = savedOffline
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        isCorrect = try container.decode(Bool.self, forKey: .isCorrect)
        explanation = try container.decode(String.self, forKey: .explanation)
        correctAnswer = try container.decode(String.self, forKey: .correctAnswer)
        savedOffline = false
    }
}

struct MissedItem: Codable, Identifiable, Hashable {
    let cardId: String
    let prompt: String
    let explanation: String

    var id: String { cardId }
}

struct MissedCardItem: Codable, Identifiable, Hashable {
    let cardId: String
    let cardType: String
    let prompt: String
    let yourAnswer: String
    let correctAnswer: String
    let explanation: String
    let ruleOfThumb: String?
    var topic: String = "General"

    var id: String { cardId }

    enum CodingKeys: String, CodingKey {
        case cardId, cardType, prompt, yourAnswer, correctAnswer, explanation, ruleOfThumb, topic
    }

    init(
        cardId: String,
        cardType: String,
        prompt: String,
        yourAnswer: String,
        correctAnswer: String,
        explanation: String,
        ruleOfThumb: String? = nil,
        topic: String = "General"
    ) {
        self.cardId = cardId
        self.cardType = cardType
        self.prompt = prompt
        self.yourAnswer = yourAnswer
        self.correctAnswer = correctAnswer
        self.explanation = explanation
        self.ruleOfThumb = ruleOfThumb
        self.topic = topic
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        cardId = try container.decode(String.self, forKey: .cardId)
        cardType = try container.decode(String.self, forKey: .cardType)
        prompt = try container.decode(String.self, forKey: .prompt)
        yourAnswer = try container.decode(String.self, forKey: .yourAnswer)
        correctAnswer = try container.decode(String.self, forKey: .correctAnswer)
        explanation = try container.decode(String.self, forKey: .explanation)
        ruleOfThumb = try container.decodeIfPresent(String.self, forKey: .ruleOfThumb)
        topic = try container.decodeIfPresent(String.self, forKey: .topic) ?? "General"
    }
}

struct TopicBreakdownItem: Codable, Identifiable, Hashable {
    let topic: String
    let correct: Int
    let total: Int
    let accuracyPct: Int
    let isWeak: Bool

    var id: String { topic }
}

struct SessionCompleteResponse: Codable, Hashable {
    let sessionId: String
    let totalCards: Int
    let correctCount: Int
    let elapsedSeconds: Double
    let missedItems: [MissedItem]
    var missedCards: [MissedCardItem] = []
    var topicBreakdown: [TopicBreakdownItem] = []
    var savedOffline: Bool = false
    var isPendingSync: Bool = false

    enum CodingKeys: String, CodingKey {
        case sessionId, totalCards, correctCount, elapsedSeconds, missedItems, missedCards, topicBreakdown
    }

    init(
        sessionId: String,
        totalCards: Int,
        correctCount: Int,
        elapsedSeconds: Double,
        missedItems: [MissedItem],
        missedCards: [MissedCardItem] = [],
        topicBreakdown: [TopicBreakdownItem] = [],
        savedOffline: Bool = false,
        isPendingSync: Bool = false
    ) {
        self.sessionId = sessionId
        self.totalCards = totalCards
        self.correctCount = correctCount
        self.elapsedSeconds = elapsedSeconds
        self.missedItems = missedItems
        self.missedCards = missedCards
        self.topicBreakdown = topicBreakdown
        self.savedOffline = savedOffline
        self.isPendingSync = isPendingSync
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        sessionId = try container.decode(String.self, forKey: .sessionId)
        totalCards = try container.decode(Int.self, forKey: .totalCards)
        correctCount = try container.decode(Int.self, forKey: .correctCount)
        elapsedSeconds = try container.decode(Double.self, forKey: .elapsedSeconds)
        missedItems = try container.decode([MissedItem].self, forKey: .missedItems)
        missedCards = try container.decodeIfPresent([MissedCardItem].self, forKey: .missedCards) ?? []
        topicBreakdown = try container.decodeIfPresent([TopicBreakdownItem].self, forKey: .topicBreakdown) ?? []
        savedOffline = false
        isPendingSync = false
    }
}

struct WeaknessItem: Codable, Identifiable, Hashable {
    let cardId: String
    let deckId: String
    let deckTitle: String
    let cardType: String
    let prompt: String
    let yourLastAnswer: String
    let correctAnswer: String
    let explanation: String
    let ruleOfThumb: String?
    let missCount: Int
    let lastMissedAt: String
    var topic: String = "General"

    var id: String { cardId }

    enum CodingKeys: String, CodingKey {
        case cardId, deckId, deckTitle, cardType, prompt, yourLastAnswer, correctAnswer
        case explanation, ruleOfThumb, missCount, lastMissedAt, topic
    }

    init(
        cardId: String,
        deckId: String,
        deckTitle: String,
        cardType: String,
        prompt: String,
        yourLastAnswer: String,
        correctAnswer: String,
        explanation: String,
        ruleOfThumb: String? = nil,
        missCount: Int,
        lastMissedAt: String,
        topic: String = "General"
    ) {
        self.cardId = cardId
        self.deckId = deckId
        self.deckTitle = deckTitle
        self.cardType = cardType
        self.prompt = prompt
        self.yourLastAnswer = yourLastAnswer
        self.correctAnswer = correctAnswer
        self.explanation = explanation
        self.ruleOfThumb = ruleOfThumb
        self.missCount = missCount
        self.lastMissedAt = lastMissedAt
        self.topic = topic
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        cardId = try container.decode(String.self, forKey: .cardId)
        deckId = try container.decode(String.self, forKey: .deckId)
        deckTitle = try container.decode(String.self, forKey: .deckTitle)
        cardType = try container.decode(String.self, forKey: .cardType)
        prompt = try container.decode(String.self, forKey: .prompt)
        yourLastAnswer = try container.decode(String.self, forKey: .yourLastAnswer)
        correctAnswer = try container.decode(String.self, forKey: .correctAnswer)
        explanation = try container.decode(String.self, forKey: .explanation)
        ruleOfThumb = try container.decodeIfPresent(String.self, forKey: .ruleOfThumb)
        missCount = try container.decode(Int.self, forKey: .missCount)
        lastMissedAt = try container.decode(String.self, forKey: .lastMissedAt)
        topic = try container.decodeIfPresent(String.self, forKey: .topic) ?? "General"
    }
}

struct WeakTopicSummary: Codable, Identifiable, Hashable {
    let topic: String
    let weakCardCount: Int
    let totalMisses: Int

    var id: String { topic }
}

struct WeaknessesResponse: Codable, Hashable {
    let weaknesses: [WeaknessItem]
    let totalCount: Int
    var weakTopics: [WeakTopicSummary] = []

    enum CodingKeys: String, CodingKey {
        case weaknesses, totalCount, weakTopics
    }

    init(weaknesses: [WeaknessItem], totalCount: Int, weakTopics: [WeakTopicSummary] = []) {
        self.weaknesses = weaknesses
        self.totalCount = totalCount
        self.weakTopics = weakTopics
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        weaknesses = try container.decode([WeaknessItem].self, forKey: .weaknesses)
        totalCount = try container.decode(Int.self, forKey: .totalCount)
        weakTopics = try container.decodeIfPresent([WeakTopicSummary].self, forKey: .weakTopics) ?? []
    }
}

struct WeaknessSessionRequest: Codable, Hashable {
    var deckId: String? = nil
    var maxCards: Int = 8
    var topic: String? = nil
}

enum AuthProvider: String, Codable, Hashable {
    case apple
    case google
    case guest

    var pillLabel: String {
        switch self {
        case .apple: return "Apple"
        case .google: return "Google"
        case .guest: return "Guest"
        }
    }
}

struct UserProfile: Codable, Hashable, Identifiable {
    let id: String
    let provider: AuthProvider
    let email: String?
    let displayName: String?

    var title: String {
        if let displayName, !displayName.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return displayName
        }
        if let email, !email.isEmpty {
            return email
        }
        return provider == .guest ? "Guest" : "MicroLearn user"
    }
}

struct AuthResponse: Codable, Hashable {
    let accessToken: String
    let tokenType: String
    let user: UserProfile
    var guestLinked: Bool = false
    var linkedDecksCount: Int = 0

    enum CodingKeys: String, CodingKey {
        case accessToken, tokenType, user, guestLinked, linkedDecksCount
    }

    init(
        accessToken: String,
        tokenType: String,
        user: UserProfile,
        guestLinked: Bool = false,
        linkedDecksCount: Int = 0
    ) {
        self.accessToken = accessToken
        self.tokenType = tokenType
        self.user = user
        self.guestLinked = guestLinked
        self.linkedDecksCount = linkedDecksCount
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        accessToken = try container.decode(String.self, forKey: .accessToken)
        tokenType = try container.decode(String.self, forKey: .tokenType)
        user = try container.decode(UserProfile.self, forKey: .user)
        guestLinked = try container.decodeIfPresent(Bool.self, forKey: .guestLinked) ?? false
        linkedDecksCount = try container.decodeIfPresent(Int.self, forKey: .linkedDecksCount) ?? 0
    }
}

struct GuestLinkResult: Hashable {
    let guestLinked: Bool
    let linkedDecksCount: Int

    static let none = GuestLinkResult(guestLinked: false, linkedDecksCount: 0)

    init(guestLinked: Bool, linkedDecksCount: Int) {
        self.guestLinked = guestLinked
        self.linkedDecksCount = linkedDecksCount
    }

    init(response: AuthResponse) {
        self.guestLinked = response.guestLinked
        self.linkedDecksCount = response.linkedDecksCount
    }
}

struct MeResponse: Codable, Hashable {
    let user: UserProfile
}

struct AppleAuthRequest: Codable, Hashable {
    let identityToken: String
    let fullName: String?
    let email: String?
    let guestToken: String?
}

struct APIErrorBody: Codable {
    let detail: String?
}

struct HabitStats: Codable, Hashable {
    let currentStreak: Int
    let completedToday: Int
    let dailyGoal: Int
    let dailyGoalMet: Bool
    let dueCount: Int
}

enum SessionStatus: String, Codable, Hashable {
    case inProgress = "in_progress"
    case completed
    case abandoned
}

struct HistoryTopicBreakdownItem: Codable, Hashable, Identifiable {
    let topic: String
    let correct: Int
    let total: Int

    var id: String { topic }
}

struct SessionHistoryItem: Codable, Hashable, Identifiable {
    let sessionId: String
    let deckId: String?
    let deckTitle: String
    let mode: String
    let status: SessionStatus
    let startedAt: String
    let completedAt: String?
    let correctCount: Int
    let answeredCount: Int
    let totalCards: Int
    let accuracyPct: Int
    let elapsedSeconds: Int
    var topicBreakdown: [HistoryTopicBreakdownItem] = []

    var id: String { sessionId }

    enum CodingKeys: String, CodingKey {
        case sessionId, deckId, deckTitle, mode, status, startedAt, completedAt
        case correctCount, answeredCount, totalCards, accuracyPct, elapsedSeconds, topicBreakdown
    }

    init(
        sessionId: String,
        deckId: String?,
        deckTitle: String,
        mode: String,
        status: SessionStatus,
        startedAt: String,
        completedAt: String?,
        correctCount: Int,
        answeredCount: Int,
        totalCards: Int,
        accuracyPct: Int,
        elapsedSeconds: Int,
        topicBreakdown: [HistoryTopicBreakdownItem] = []
    ) {
        self.sessionId = sessionId
        self.deckId = deckId
        self.deckTitle = deckTitle
        self.mode = mode
        self.status = status
        self.startedAt = startedAt
        self.completedAt = completedAt
        self.correctCount = correctCount
        self.answeredCount = answeredCount
        self.totalCards = totalCards
        self.accuracyPct = accuracyPct
        self.elapsedSeconds = elapsedSeconds
        self.topicBreakdown = topicBreakdown
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        sessionId = try container.decode(String.self, forKey: .sessionId)
        deckId = try container.decodeIfPresent(String.self, forKey: .deckId)
        deckTitle = try container.decode(String.self, forKey: .deckTitle)
        mode = try container.decodeIfPresent(String.self, forKey: .mode) ?? "deck"
        status = try container.decodeIfPresent(SessionStatus.self, forKey: .status) ?? .completed
        startedAt = try container.decode(String.self, forKey: .startedAt)
        completedAt = try container.decodeIfPresent(String.self, forKey: .completedAt)
        correctCount = try container.decode(Int.self, forKey: .correctCount)
        answeredCount = try container.decode(Int.self, forKey: .answeredCount)
        totalCards = try container.decode(Int.self, forKey: .totalCards)
        accuracyPct = try container.decode(Int.self, forKey: .accuracyPct)
        elapsedSeconds = try container.decodeIfPresent(Int.self, forKey: .elapsedSeconds) ?? 0
        topicBreakdown = try container.decodeIfPresent([HistoryTopicBreakdownItem].self, forKey: .topicBreakdown) ?? []
    }
}

struct SessionHistoryResponse: Codable, Hashable {
    let sessions: [SessionHistoryItem]
    let total: Int
    let limit: Int
    let offset: Int
}

struct SessionReviewItem: Codable, Hashable, Identifiable {
    let cardId: String
    let cardType: String
    let topic: String
    let prompt: String
    var options: [String] = []
    let submittedAnswer: String?
    let correctAnswer: String
    let explanation: String
    let isCorrect: Bool?
    var guessed: Bool = false
    let answeredAt: String?

    var id: String { cardId }

    enum CodingKeys: String, CodingKey {
        case cardId, cardType, topic, prompt, options, submittedAnswer
        case correctAnswer, explanation, isCorrect, guessed, answeredAt
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        cardId = try container.decode(String.self, forKey: .cardId)
        cardType = try container.decode(String.self, forKey: .cardType)
        topic = try container.decodeIfPresent(String.self, forKey: .topic) ?? "General"
        prompt = try container.decode(String.self, forKey: .prompt)
        options = try container.decodeIfPresent([String].self, forKey: .options) ?? []
        submittedAnswer = try container.decodeIfPresent(String.self, forKey: .submittedAnswer)
        correctAnswer = try container.decode(String.self, forKey: .correctAnswer)
        explanation = try container.decode(String.self, forKey: .explanation)
        isCorrect = try container.decodeIfPresent(Bool.self, forKey: .isCorrect)
        guessed = try container.decodeIfPresent(Bool.self, forKey: .guessed) ?? false
        answeredAt = try container.decodeIfPresent(String.self, forKey: .answeredAt)
    }
}

struct SessionDetailResponse: Codable, Hashable {
    let sessionId: String
    let deckId: String?
    let deckTitle: String
    let mode: String
    let status: SessionStatus
    let startedAt: String
    let completedAt: String?
    let correctCount: Int
    let answeredCount: Int
    let totalCards: Int
    let accuracyPct: Int
    let elapsedSeconds: Int
    var topicBreakdown: [HistoryTopicBreakdownItem] = []
    var items: [SessionReviewItem] = []

    var missedCardIds: [String] {
        items.compactMap { item in
            if item.isCorrect == false { return item.cardId }
            return nil
        }
    }
}

struct ActiveSessionAnswer: Codable, Hashable {
    let cardId: String
    let isCorrect: Bool
    let explanation: String
    let correctAnswer: String
    var guessed: Bool = false
    var submittedAnswer: String = ""
    let answeredAt: String?
}

struct ActiveSessionOut: Codable, Hashable {
    let sessionId: String
    let deckId: String?
    let deckTitle: String
    let mode: String
    let status: SessionStatus
    let startedAt: String
    let cards: [ExerciseCard]
    var answers: [ActiveSessionAnswer] = []
    let answeredCount: Int
    let totalCards: Int
    var elapsedSeconds: Int = 0

    var payload: SessionPayload {
        SessionPayload(sessionId: sessionId, deckTitle: deckTitle, cards: cards)
    }

    var nextUnansweredIndex: Int {
        let answered = Set(answers.map(\.cardId))
        return cards.firstIndex(where: { !answered.contains($0.id) }) ?? max(cards.count - 1, 0)
    }
}

struct ActiveSessionResponse: Codable, Hashable {
    let session: ActiveSessionOut?
}

struct AbandonSessionResponse: Codable, Hashable {
    let sessionId: String
    let status: String
}

struct UserPreferences: Codable, Hashable {
    var dailyGoalRounds: Int = 1
    var reminderEnabled: Bool = false
    var reminderHour: Int = 8
    var reminderMinute: Int = 30
    var timezone: String = "UTC"
    var updatedAt: String? = nil
}

struct StarterSyncCard: Codable, Hashable {
    let id: String
    let type: String
    let topic: String
    var prompt: String? = nil
    var options: [String]? = nil
    var chips: [String]? = nil
    var title: String? = nil
    var explanation: String = ""
    var ruleOfThumb: String? = nil
    var correctIndex: Int? = nil
    var correctAnswer: String? = nil
}

struct StarterSyncAnswer: Codable, Hashable {
    let cardId: String
    var selectedOptionIndex: Int? = nil
    var filledText: String? = nil
    var selfRating: SelfRating? = nil
    var guessed: Bool = false
    let isCorrect: Bool
    var submittedAnswer: String = ""
    var answeredAt: String? = nil
}

struct StarterSessionSyncRequest: Codable, Hashable {
    let clientSessionId: String
    var deckTitle: String = StarterDeck.title
    let cards: [StarterSyncCard]
    let answers: [StarterSyncAnswer]
    var elapsedSeconds: Int = 0
    var startedAt: String? = nil
    let completedAt: String
}

struct StarterSessionSyncResponse: Codable, Hashable {
    let sessionId: String
    let clientSessionId: String
    let created: Bool
    let deckId: String
    let status: String
}
