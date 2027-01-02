import Foundation

enum StarterDeck {
    static let id = "starter-deck-active-recall"
    static let title = "Why 60-Second Active Recall Works"
    static let sessionPrefix = "local-starter-"

    static var deck: Deck {
        Deck(
            id: id,
            title: title,
            sourceFilename: "starter-deck.txt",
            sourceType: .txt,
            status: .ready,
            cardCount: cards.count,
            dueCount: cards.count,
            createdAt: "2026-01-01T00:00:00Z",
            errorMessage: nil,
            isStarter: true
        )
    }

    static func isStarterDeck(_ deckId: String?) -> Bool {
        deckId == id
    }

    static func isLocalSession(_ sessionId: String) -> Bool {
        sessionId.hasPrefix(sessionPrefix)
    }

    static func clientSessionId(from sessionId: String) -> String {
        if sessionId.hasPrefix(sessionPrefix) {
            return String(sessionId.dropFirst(sessionPrefix.count))
        }
        return sessionId
    }

    static func syncCards(from session: SessionPayload) -> [StarterSyncCard] {
        session.cards.compactMap { exercise in
            guard let card = cards.first(where: { $0.id == exercise.id }) else { return nil }
            switch card.kind {
            case .mcq(let prompt, let options, let correctIndex, let explanation):
                return StarterSyncCard(
                    id: card.id,
                    type: "mcq",
                    topic: card.topic,
                    prompt: prompt,
                    options: options,
                    explanation: explanation,
                    correctIndex: correctIndex
                )
            case .fillBlank(let prompt, let chips, let correctAnswer, let explanation):
                return StarterSyncCard(
                    id: card.id,
                    type: "fill_blank",
                    topic: card.topic,
                    prompt: prompt,
                    chips: chips,
                    explanation: explanation,
                    correctAnswer: correctAnswer
                )
            case .concept(let title, let explanation, let ruleOfThumb):
                return StarterSyncCard(
                    id: card.id,
                    type: "concept_card",
                    topic: card.topic,
                    title: title,
                    explanation: explanation,
                    ruleOfThumb: ruleOfThumb,
                    correctAnswer: "got_it"
                )
            }
        }
    }

    static func syncAnswers(from records: [String: LocalAnswerRecord]) -> [StarterSyncAnswer] {
        records.map { cardId, record in
            StarterSyncAnswer(
                cardId: cardId,
                selectedOptionIndex: record.request?.selectedOptionIndex,
                filledText: record.request?.filledText,
                selfRating: record.request?.selfRating,
                guessed: record.guessed,
                isCorrect: record.isCorrect,
                submittedAnswer: record.yourAnswer,
                answeredAt: record.answeredAt
            )
        }
    }

    static func makeSession(cardIds: [String]? = nil, shuffled: Bool = false) -> SessionPayload {
        let selected: [StarterCard]
        if let cardIds, !cardIds.isEmpty {
            selected = cards.filter { cardIds.contains($0.id) }
        } else {
            selected = cards
        }
        let ordered = shuffled ? selected.shuffled() : selected
        return SessionPayload(
            sessionId: "\(sessionPrefix)\(UUID().uuidString)",
            deckTitle: title,
            cards: ordered.map(\.exercise)
        )
    }

    static func grade(cardId: String, answer: AnswerRequest) -> AnswerResponse {
        guard let card = cards.first(where: { $0.id == cardId }) else {
            return AnswerResponse(
                isCorrect: false,
                explanation: "This starter card is missing.",
                correctAnswer: ""
            )
        }
        return card.grade(answer)
    }

    static func complete(
        session: SessionPayload,
        answers: [String: LocalAnswerRecord],
        startedAt: Date
    ) -> SessionCompleteResponse {
        var missedItems: [MissedItem] = []
        var missedCards: [MissedCardItem] = []
        var topicStats: [String: (correct: Int, total: Int)] = [:]
        var correctCount = 0

        for exercise in session.cards {
            let topic = exercise.topic
            var stats = topicStats[topic] ?? (0, 0)
            stats.total += 1
            let record = answers[exercise.id]
            if record?.isCorrect == true {
                correctCount += 1
                stats.correct += 1
                topicStats[topic] = stats
                continue
            }
            topicStats[topic] = stats
            let starter = cards.first(where: { $0.id == exercise.id })
            let prompt = starter?.promptText ?? exercise.topic
            let explanation = starter?.explanation ?? ""
            missedItems.append(MissedItem(cardId: exercise.id, prompt: prompt, explanation: explanation))
            missedCards.append(
                MissedCardItem(
                    cardId: exercise.id,
                    cardType: starter?.cardType ?? "mcq",
                    prompt: prompt,
                    yourAnswer: record?.yourAnswer ?? "",
                    correctAnswer: record?.correctAnswer ?? starter?.correctAnswer ?? "",
                    explanation: explanation,
                    ruleOfThumb: starter?.ruleOfThumb,
                    topic: topic
                )
            )
        }

        let topicBreakdown = topicStats
            .map { topic, stats in
                TopicBreakdownItem(
                    topic: topic,
                    correct: stats.correct,
                    total: stats.total,
                    accuracyPct: stats.total == 0 ? 0 : Int((Double(stats.correct) / Double(stats.total) * 100).rounded()),
                    isWeak: stats.correct < stats.total
                )
            }
            .sorted { lhs, rhs in
                if lhs.accuracyPct != rhs.accuracyPct { return lhs.accuracyPct < rhs.accuracyPct }
                if lhs.total != rhs.total { return lhs.total > rhs.total }
                return lhs.topic < rhs.topic
            }

        return SessionCompleteResponse(
            sessionId: session.sessionId,
            totalCards: session.cards.count,
            correctCount: correctCount,
            elapsedSeconds: max(0, Date().timeIntervalSince(startedAt).rounded(toPlaces: 2)),
            missedItems: missedItems,
            missedCards: missedCards,
            topicBreakdown: topicBreakdown
        )
    }

    static let cards: [StarterCard] = [
        StarterCard(
            id: "starter-mcq-recall",
            topic: "Active Recall",
            kind: .mcq(
                prompt: "What's the fastest way to lock in a fact before a quiz?",
                options: [
                    "Re-read the notes three times",
                    "Highlight every sentence",
                    "Close the notes and try to recall it",
                    "Copy the notes into a prettier notebook",
                ],
                correctIndex: 2,
                explanation: "Pulling the answer from memory is active recall. Re-reading feels fluent, but it barely trains retrieval."
            )
        ),
        StarterCard(
            id: "starter-mcq-tiny",
            topic: "Tiny Sessions",
            kind: .mcq(
                prompt: "Why does a 60-second round beat a two-hour cram?",
                options: [
                    "Your brain likes tiny wins and comes back sooner",
                    "Longer sessions always store more",
                    "Timers make facts permanent",
                    "You can skip sleep if you study longer",
                ],
                correctIndex: 0,
                explanation: "Short rounds are easy to start, easy to finish, and easy to repeat tomorrow. That's how memories actually stick."
            )
        ),
        StarterCard(
            id: "starter-blank-recall",
            topic: "Active Recall",
            kind: .fillBlank(
                prompt: "Trying to remember an answer before peeking is called active ______.",
                chips: ["recall", "highlighting", "rereading", "outlining"],
                correctAnswer: "recall",
                explanation: "Active recall means retrieving the idea yourself. The struggle is the workout."
            )
        ),
        StarterCard(
            id: "starter-blank-before",
            topic: "Tiny Sessions",
            kind: .fillBlank(
                prompt: "A 60-second session works because it is short enough to start ______ you feel ready.",
                chips: ["before", "after", "unless", "until"],
                correctAnswer: "before",
                explanation: "If you wait until you feel ready, the round never starts. Tiny sessions beat perfect plans."
            )
        ),
        StarterCard(
            id: "starter-concept-testing",
            topic: "Testing Effect",
            kind: .concept(
                title: "Quizzes beat re-reading",
                explanation: "The testing effect is simple: pulling an answer from memory strengthens it more than seeing it again. That's why a 60-second quiz outperforms another pass through the notes.",
                ruleOfThumb: "If it feels slightly hard to recall, that's the workout."
            )
        ),
        StarterCard(
            id: "starter-concept-spacing",
            topic: "Spacing",
            kind: .concept(
                title: "Come back tomorrow",
                explanation: "Spacing works because memories fade a little, then get rebuilt stronger. One heroic night of cramming loses to short rounds repeated across days.",
                ruleOfThumb: "Short rounds, repeated, beat one giant study block."
            )
        ),
    ]
}

struct LocalAnswerRecord: Hashable, Codable {
    let isCorrect: Bool
    let yourAnswer: String
    let correctAnswer: String
    let explanation: String
    var request: AnswerRequest? = nil
    var guessed: Bool = false
    var answeredAt: String? = nil
    var pendingSync: Bool = false

    enum CodingKeys: String, CodingKey {
        case isCorrect, yourAnswer, correctAnswer, explanation, request, guessed, answeredAt, pendingSync
    }

    init(
        isCorrect: Bool,
        yourAnswer: String,
        correctAnswer: String,
        explanation: String,
        request: AnswerRequest? = nil,
        guessed: Bool = false,
        answeredAt: String? = nil,
        pendingSync: Bool = false
    ) {
        self.isCorrect = isCorrect
        self.yourAnswer = yourAnswer
        self.correctAnswer = correctAnswer
        self.explanation = explanation
        self.request = request
        self.guessed = guessed
        self.answeredAt = answeredAt
        self.pendingSync = pendingSync
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        isCorrect = try container.decode(Bool.self, forKey: .isCorrect)
        yourAnswer = try container.decode(String.self, forKey: .yourAnswer)
        correctAnswer = try container.decode(String.self, forKey: .correctAnswer)
        explanation = try container.decode(String.self, forKey: .explanation)
        request = try container.decodeIfPresent(AnswerRequest.self, forKey: .request)
        guessed = try container.decodeIfPresent(Bool.self, forKey: .guessed) ?? false
        answeredAt = try container.decodeIfPresent(String.self, forKey: .answeredAt)
        pendingSync = try container.decodeIfPresent(Bool.self, forKey: .pendingSync) ?? (explanation == "Saved — will sync")
    }
}

struct StarterCard: Hashable, Identifiable {
    enum Kind: Hashable {
        case mcq(prompt: String, options: [String], correctIndex: Int, explanation: String)
        case fillBlank(prompt: String, chips: [String], correctAnswer: String, explanation: String)
        case concept(title: String, explanation: String, ruleOfThumb: String)
    }

    let id: String
    let topic: String
    let kind: Kind

    var exercise: ExerciseCard {
        switch kind {
        case .mcq(let prompt, let options, _, _):
            return .mcq(MCQCard(id: id, type: "mcq", prompt: prompt, options: options, topic: topic))
        case .fillBlank(let prompt, let chips, _, _):
            return .fillBlank(FillBlankCard(id: id, type: "fill_blank", prompt: prompt, chips: chips, topic: topic))
        case .concept(let title, let explanation, let ruleOfThumb):
            return .conceptCard(
                ConceptCard(
                    id: id,
                    type: "concept_card",
                    title: title,
                    explanation: explanation,
                    ruleOfThumb: ruleOfThumb,
                    topic: topic
                )
            )
        }
    }

    var cardType: String {
        switch kind {
        case .mcq: return "mcq"
        case .fillBlank: return "fill_blank"
        case .concept: return "concept_card"
        }
    }

    var promptText: String {
        switch kind {
        case .mcq(let prompt, _, _, _): return prompt
        case .fillBlank(let prompt, _, _, _): return prompt
        case .concept(let title, _, _): return title
        }
    }

    var explanation: String {
        switch kind {
        case .mcq(_, _, _, let explanation): return explanation
        case .fillBlank(_, _, _, let explanation): return explanation
        case .concept(_, let explanation, _): return explanation
        }
    }

    var ruleOfThumb: String? {
        if case .concept(_, _, let rule) = kind { return rule }
        return nil
    }

    var correctAnswer: String {
        switch kind {
        case .mcq(_, let options, let correctIndex, _):
            return options.indices.contains(correctIndex) ? options[correctIndex] : ""
        case .fillBlank(_, _, let correctAnswer, _):
            return correctAnswer
        case .concept:
            return "got_it"
        }
    }

    func grade(_ answer: AnswerRequest) -> AnswerResponse {
        switch kind {
        case .mcq(_, let options, let correctIndex, let explanation):
            let selected = answer.selectedOptionIndex
            let isCorrect = selected == correctIndex
            return AnswerResponse(
                isCorrect: isCorrect,
                explanation: explanation,
                correctAnswer: options.indices.contains(correctIndex) ? options[correctIndex] : ""
            )
        case .fillBlank(_, _, let correctAnswer, let explanation):
            let filled = answer.filledText ?? ""
            let isCorrect = Self.normalize(filled) == Self.normalize(correctAnswer)
            return AnswerResponse(isCorrect: isCorrect, explanation: explanation, correctAnswer: correctAnswer)
        case .concept(_, let explanation, _):
            let isCorrect = answer.selfRating == .gotIt
            return AnswerResponse(isCorrect: isCorrect, explanation: explanation, correctAnswer: "got_it")
        }
    }

    func yourAnswer(for request: AnswerRequest) -> String {
        switch kind {
        case .mcq(_, let options, _, _):
            if let index = request.selectedOptionIndex, options.indices.contains(index) {
                return options[index]
            }
            return ""
        case .fillBlank:
            return request.filledText ?? ""
        case .concept:
            switch request.selfRating {
            case .gotIt: return "Got It"
            case .reviewAgain: return "Review Again"
            case .none: return ""
            }
        }
    }

    private static func normalize(_ value: String) -> String {
        value.trimmingCharacters(in: .whitespacesAndNewlines)
            .lowercased()
            .split(whereSeparator: \.isWhitespace)
            .joined(separator: " ")
    }
}

private extension Double {
    func rounded(toPlaces places: Int) -> Double {
        let divisor = pow(10.0, Double(places))
        return (self * divisor).rounded() / divisor
    }
}
