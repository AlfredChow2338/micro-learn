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
}

struct DeckListResponse: Codable, Hashable {
    let decks: [Deck]
}

struct MCQCard: Codable, Identifiable, Hashable {
    let id: String
    let type: String
    let prompt: String
    let options: [String]
}

struct FillBlankCard: Codable, Identifiable, Hashable {
    let id: String
    let type: String
    let prompt: String
    let chips: [String]
}

struct ConceptCard: Codable, Identifiable, Hashable {
    let id: String
    let type: String
    let title: String
    let explanation: String
    let ruleOfThumb: String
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
}

struct AnswerResponse: Codable, Hashable {
    let isCorrect: Bool
    let explanation: String
    let correctAnswer: String
}

struct MissedItem: Codable, Identifiable, Hashable {
    let cardId: String
    let prompt: String
    let explanation: String

    var id: String { cardId }
}

struct SessionCompleteResponse: Codable, Hashable {
    let sessionId: String
    let totalCards: Int
    let correctCount: Int
    let elapsedSeconds: Double
    let missedItems: [MissedItem]
}

struct APIErrorBody: Codable {
    let detail: String?
}
