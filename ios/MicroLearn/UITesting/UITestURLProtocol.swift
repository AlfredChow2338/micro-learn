import Foundation

final class UITestURLProtocol: URLProtocol {
    override class func canInit(with request: URLRequest) -> Bool {
        UITestSupport.isEnabled
    }

    override class func canonicalRequest(for request: URLRequest) -> URLRequest {
        request
    }

    override func startLoading() {
        let result = UITestAPIStub.shared.handle(request)
        switch result {
        case .offline:
            client?.urlProtocol(self, didFailWithError: URLError(.notConnectedToInternet))
        case .http(let status, let body):
            let url = request.url ?? URL(string: "https://uitest.microlearn.local")!
            let response = HTTPURLResponse(
                url: url,
                statusCode: status,
                httpVersion: "HTTP/1.1",
                headerFields: ["Content-Type": "application/json"]
            )!
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: body)
            client?.urlProtocolDidFinishLoading(self)
        }
    }

    override func stopLoading() {}
}

enum UITestStubResult {
    case offline
    case http(Int, Data)
}

final class UITestAPIStub: @unchecked Sendable {
    static let shared = UITestAPIStub()

    private let lock = NSLock()
    private var scenario: UITestScenario = .firstLaunch
    private var decks: [[String: Any]] = []
    private var weaknesses: [[String: Any]] = []
    private var weakTopics: [[String: Any]] = []
    private var answered: [String: [String: Any]] = [:]
    private var completedToday = 0
    private var currentStreak = 0
    private var acceptedEvents: [[String: Any]] = []
    private let guestUser: [String: Any] = [
        "id": "uitest-guest",
        "provider": "guest",
        "email": NSNull(),
        "display_name": "Guest",
    ]

    func reset(scenario: UITestScenario) {
        lock.lock()
        defer { lock.unlock() }
        self.scenario = scenario
        answered = [:]
        decks = []
        weaknesses = []
        weakTopics = []
        completedToday = 0
        currentStreak = 0
        acceptedEvents = []
        if scenario == .quizRemote || scenario == .weaknesses || scenario == .history || scenario == .resume
            || scenario == .offlineRound {
            decks = [Self.remoteDeck]
        }
        if scenario == .weaknesses {
            weaknesses = [Self.sampleWeakness]
            weakTopics = [["topic": "Light Capture", "weak_card_count": 1, "total_misses": 2]]
        }
    }

    func handle(_ request: URLRequest) -> UITestStubResult {
        lock.lock()
        defer { lock.unlock() }

        if scenario == .offline {
            return .offline
        }

        let path = request.url?.path ?? ""
        let method = request.httpMethod ?? "GET"

        if scenario == .offlineRound {
            if path.contains("/answers") || path.hasSuffix("/complete") || path.contains("/guess") {
                return .offline
            }
        }

        if scenario == .backendError {
            if path == "/health" {
                return json(200, ["status": "ok"])
            }
            return json(503, ["detail": "Study server is waking up"])
        }

        switch (method, path) {
        case ("GET", "/health"):
            return json(200, ["status": "ok"])
        case ("POST", "/v1/auth/guest"):
            return json(200, [
                "access_token": "uitest-guest-token",
                "token_type": "bearer",
                "user": guestUser,
                "guest_linked": false,
                "linked_decks_count": 0,
            ])
        case ("GET", "/v1/auth/me"):
            return json(200, ["user": guestUser])
        case ("DELETE", "/v1/auth/me"):
            return .http(204, Data())
        case ("GET", "/v1/decks"):
            return json(200, ["decks": decks])
        case ("GET", "/v1/weaknesses"):
            return json(200, [
                "weaknesses": weaknesses,
                "total_count": weaknesses.count,
                "weak_topics": weakTopics,
            ])
        case ("GET", "/v1/revision/concepts"):
            return json(200, revisionPayload())
        case ("GET", "/v1/stats"):
            return json(200, statsPayload())
        case ("GET", "/v1/preferences"):
            return json(200, Self.preferencesPayload)
        case ("PUT", "/v1/preferences"):
            return json(200, requestBody(request).isEmpty ? Self.preferencesPayload : requestBody(request))
        case ("GET", "/v1/sessions"):
            return json(200, historyListPayload())
        case ("GET", "/v1/sessions/active"):
            return json(200, activeSessionPayload())
        case ("GET", _) where path.hasPrefix("/v1/sessions/") && !path.contains("/answers") && !path.hasSuffix("/complete") && !path.hasSuffix("/abandon"):
            return json(200, sessionDetailPayload())
        case ("POST", "/v1/sessions/starter/sync"):
            return json(200, [
                "session_id": "uitest-starter-synced",
                "client_session_id": requestBody(request)["client_session_id"] as? String ?? "uitest-client",
                "created": true,
                "deck_id": "uitest-starter-deck",
                "status": "completed",
            ])
        case ("POST", _) where path.hasSuffix("/abandon"):
            return json(200, ["session_id": "uitest-session", "status": "abandoned"])
        case ("POST", "/v1/events"):
            acceptedEvents.append(requestBody(request))
            return json(202, ["accepted": 1, "duplicates": 0])
        case ("POST", "/v1/materials"):
            let deck = Self.uploadedDeck
            decks = [deck]
            return json(200, deck)
        case ("POST", "/v1/sessions"):
            return json(200, Self.remoteSession)
        case ("POST", "/v1/sessions/weaknesses"):
            return json(200, Self.weaknessSession)
        case ("POST", _) where path.hasSuffix("/complete"):
            return json(200, completePayload(for: path))
        case ("PATCH", _) where path.contains("/guess"):
            return json(200, [
                "is_correct": true,
                "explanation": "Marked as a guess for UI testing.",
                "correct_answer": "Sunlight",
            ])
        case ("POST", _) where path.contains("/answers"):
            return grade(request)
        default:
            return json(404, ["detail": "Unhandled UI test route \(method) \(path)"])
        }
    }

    private func grade(_ request: URLRequest) -> UITestStubResult {
        let body = requestBody(request)
        let cardId = body["card_id"] as? String ?? ""
        let selected = body["selected_option_index"] as? Int
        let filled = (body["filled_text"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let rating = body["self_rating"] as? String

        let isCorrect: Bool
        let explanation: String
        let correctAnswer: String
        switch cardId {
        case "uitest-mcq", "starter-mcq-recall":
            isCorrect = selected == 2 || selected == 0
            explanation = "The keyed answer is the retrieval choice."
            correctAnswer = cardId == "uitest-mcq" ? "Sunlight" : "Close the notes and try to recall it"
            if cardId == "uitest-mcq" {
                let correct = selected == 0
                answered[cardId] = ["is_correct": correct]
                return json(200, [
                    "is_correct": correct,
                    "explanation": "Chlorophyll absorbs sunlight.",
                    "correct_answer": "Sunlight",
                ])
            }
        case "uitest-blank":
            isCorrect = filled == "carbon"
            explanation = "Carbon dioxide is fixed into glucose."
            correctAnswer = "carbon"
        case "uitest-concept":
            isCorrect = rating == "got_it"
            explanation = "Stomata are leaf pores that regulate gas exchange."
            correctAnswer = "got_it"
        default:
            isCorrect = selected != nil || !filled.isEmpty || rating == "got_it"
            explanation = "UI test graded this card."
            correctAnswer = "ok"
        }
        answered[cardId] = ["is_correct": isCorrect]
        return json(200, [
            "is_correct": isCorrect,
            "explanation": explanation,
            "correct_answer": correctAnswer,
        ])
    }

    private func completePayload(for path: String) -> [String: Any] {
        let sessionId = path.split(separator: "/").dropLast().last.map(String.init) ?? "uitest-session"
        let missed = answered.contains { $0.value["is_correct"] as? Bool == false }
        if missed {
            weaknesses = [Self.sampleWeakness]
            weakTopics = [["topic": "Light Capture", "weak_card_count": 1, "total_misses": 1]]
        }
        completedToday += 1
        currentStreak = max(currentStreak, 1)
        return [
            "session_id": sessionId,
            "total_cards": 3,
            "correct_count": missed ? 2 : 3,
            "elapsed_seconds": 12.0,
            "missed_items": missed ? [[
                "card_id": "uitest-mcq",
                "prompt": "What does chlorophyll absorb?",
                "explanation": "Chlorophyll absorbs sunlight.",
            ]] : [],
            "missed_cards": missed ? [[
                "card_id": "uitest-mcq",
                "card_type": "mcq",
                "prompt": "What does chlorophyll absorb?",
                "your_answer": "Soil",
                "correct_answer": "Sunlight",
                "explanation": "Chlorophyll absorbs sunlight.",
                "topic": "Light Capture",
            ]] : [],
            "topic_breakdown": [[
                "topic": "Light Capture",
                "correct": missed ? 0 : 1,
                "total": 1,
                "accuracy_pct": missed ? 0 : 100,
                "is_weak": missed,
            ]],
        ]
    }

    private func requestBody(_ request: URLRequest) -> [String: Any] {
        guard let data = request.httpBody ?? request.httpBodyStream.flatMap({ stream in
            stream.open()
            defer { stream.close() }
            var data = Data()
            let bufferSize = 1024
            let buffer = UnsafeMutablePointer<UInt8>.allocate(capacity: bufferSize)
            defer { buffer.deallocate() }
            while stream.hasBytesAvailable {
                let read = stream.read(buffer, maxLength: bufferSize)
                if read <= 0 { break }
                data.append(buffer, count: read)
            }
            return data
        }) else {
            return [:]
        }
        return (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
    }

    private func revisionPayload() -> [String: Any] {
        guard !decks.isEmpty else {
            return [
                "total_due_count": 0,
                "total_shaky_count": 0,
                "decks": [],
            ]
        }
        let deck = decks[0]
        let shaky = scenario == .weaknesses
        return [
            "total_due_count": shaky ? 1 : 0,
            "total_shaky_count": shaky ? 1 : 0,
            "decks": [[
                "deck_id": deck["id"] as? String ?? "uitest-deck",
                "deck_title": deck["title"] as? String ?? "Photosynthesis Basics",
                "average_score": shaky ? 28 : 72,
                "due_count": shaky ? 1 : 0,
                "concepts": [
                    [
                        "concept_id": "uitest-concept-light",
                        "concept_name": "Light Capture",
                        "summary": "Chlorophyll absorbs sunlight.",
                        "mastery_score": shaky ? 28 : 72,
                        "tier": shaky ? "shaky" : "building",
                        "is_new": false,
                        "due_now": shaky,
                        "miss_count": shaky ? 2 : 0,
                        "attempts": 3,
                        "next_review_at": "2026-12-27T12:00:00Z",
                        "card_ids": ["uitest-mcq"],
                    ],
                    [
                        "concept_id": "uitest-concept-calvin",
                        "concept_name": "Calvin Cycle",
                        "summary": "ATP and NADPH fix carbon dioxide into glucose.",
                        "mastery_score": 86,
                        "tier": "strong",
                        "is_new": false,
                        "due_now": false,
                        "miss_count": 0,
                        "attempts": 4,
                        "next_review_at": "2026-12-30T12:00:00Z",
                        "card_ids": ["uitest-blank"],
                    ],
                ],
            ]],
        ]
    }

    private func historyListPayload() -> [String: Any] {
        let sessions: [[String: Any]]
        if scenario == .history {
            sessions = [Self.completedHistoryItem]
        } else {
            sessions = []
        }
        return [
            "sessions": sessions,
            "total": sessions.count,
            "limit": 20,
            "offset": 0,
        ]
    }

    private func sessionDetailPayload() -> [String: Any] {
        var payload = Self.completedHistoryItem
        payload["items"] = Self.historyItems
        return payload
    }

    private func activeSessionPayload() -> [String: Any] {
        guard scenario == .resume else {
            return ["session": NSNull()]
        }
        return [
            "session": [
                "session_id": "uitest-session",
                "deck_id": "uitest-deck",
                "deck_title": "Photosynthesis Basics",
                "mode": "deck",
                "status": "in_progress",
                "started_at": "2026-12-30T12:00:00Z",
                "cards": Self.remoteSession["cards"] as Any,
                "answers": [[
                    "card_id": "uitest-mcq",
                    "is_correct": true,
                    "explanation": "Chlorophyll absorbs sunlight.",
                    "correct_answer": "Sunlight",
                    "guessed": false,
                    "submitted_answer": "Sunlight",
                    "answered_at": "2026-12-30T12:00:08Z",
                ]],
                "answered_count": 1,
                "total_cards": 3,
                "elapsed_seconds": 8,
            ],
        ]
    }

    private func statsPayload() -> [String: Any] {
        let dueCount = decks.reduce(0) { partial, deck in
            partial + ((deck["due_count"] as? Int) ?? 0)
        }
        return [
            "current_streak": currentStreak,
            "completed_today": completedToday,
            "daily_goal": 1,
            "daily_goal_met": completedToday >= 1,
            "due_count": dueCount,
        ]
    }

    private func json(_ status: Int, _ payload: Any) -> UITestStubResult {
        let data = (try? JSONSerialization.data(withJSONObject: payload, options: [])) ?? Data("{}".utf8)
        return .http(status, data)
    }

    private static let remoteDeck: [String: Any] = [
        "id": "uitest-deck",
        "title": "Photosynthesis Basics",
        "source_filename": "photosynthesis.txt",
        "source_type": "txt",
        "status": "ready",
        "card_count": 6,
        "due_count": 6,
        "created_at": "2026-12-01T00:00:00Z",
        "error_message": NSNull(),
    ]

    private static let uploadedDeck: [String: Any] = [
        "id": "uitest-uploaded",
        "title": "Pasted notes",
        "source_filename": "quick-paste.txt",
        "source_type": "txt",
        "status": "ready",
        "card_count": 6,
        "due_count": 6,
        "created_at": "2026-12-01T00:00:00Z",
        "error_message": NSNull(),
    ]

    private static let remoteSession: [String: Any] = [
        "session_id": "uitest-session",
        "deck_title": "Photosynthesis Basics",
        "cards": [
            [
                "id": "uitest-mcq",
                "type": "mcq",
                "prompt": "What does chlorophyll absorb?",
                "options": ["Sunlight", "Soil", "Wind", "Pollen"],
                "topic": "Light Capture",
            ],
            [
                "id": "uitest-blank",
                "type": "fill_blank",
                "prompt": "The Calvin cycle fixes ____ into glucose.",
                "chips": ["carbon", "oxygen", "nitrogen", "helium"],
                "topic": "Calvin Cycle",
            ],
            [
                "id": "uitest-concept",
                "type": "concept_card",
                "title": "Stomata",
                "explanation": "Stomata are leaf pores that regulate gas exchange.",
                "rule_of_thumb": "Open stomata trade water for CO2.",
                "topic": "Gas Exchange",
            ],
        ],
    ]

    private static let weaknessSession: [String: Any] = [
        "session_id": "uitest-weakness-session",
        "deck_title": "Photosynthesis Basics",
        "cards": [
            [
                "id": "uitest-mcq",
                "type": "mcq",
                "prompt": "What does chlorophyll absorb?",
                "options": ["Sunlight", "Soil", "Wind", "Pollen"],
                "topic": "Light Capture",
            ],
        ],
    ]

    private static let preferencesPayload: [String: Any] = [
        "daily_goal_rounds": 1,
        "reminder_enabled": false,
        "reminder_hour": 8,
        "reminder_minute": 30,
        "timezone": "UTC",
        "updated_at": NSNull(),
    ]

    private static let completedHistoryItem: [String: Any] = [
        "session_id": "uitest-history-session",
        "deck_id": "uitest-deck",
        "deck_title": "Photosynthesis Basics",
        "mode": "deck",
        "status": "completed",
        "started_at": "2026-12-30T12:00:00Z",
        "completed_at": "2026-12-30T12:00:41Z",
        "correct_count": 2,
        "answered_count": 3,
        "total_cards": 3,
        "accuracy_pct": 67,
        "elapsed_seconds": 41,
        "topic_breakdown": [[
            "topic": "Light Capture",
            "correct": 0,
            "total": 1,
        ]],
    ]

    private static let historyItems: [[String: Any]] = [
        [
            "card_id": "uitest-mcq",
            "card_type": "mcq",
            "topic": "Light Capture",
            "prompt": "What does chlorophyll absorb?",
            "options": ["Sunlight", "Soil", "Wind", "Pollen"],
            "submitted_answer": "Soil",
            "correct_answer": "Sunlight",
            "explanation": "Chlorophyll absorbs sunlight.",
            "is_correct": false,
            "guessed": false,
            "answered_at": "2026-12-30T12:00:08Z",
        ],
        [
            "card_id": "uitest-blank",
            "card_type": "fill_blank",
            "topic": "Calvin Cycle",
            "prompt": "The Calvin cycle fixes ____ into glucose.",
            "options": ["carbon", "oxygen", "nitrogen", "helium"],
            "submitted_answer": "carbon",
            "correct_answer": "carbon",
            "explanation": "Carbon dioxide is fixed into glucose.",
            "is_correct": true,
            "guessed": true,
            "answered_at": "2026-12-30T12:00:20Z",
        ],
    ]

    private static let sampleWeakness: [String: Any] = [
        "card_id": "uitest-mcq",
        "deck_id": "uitest-deck",
        "deck_title": "Photosynthesis Basics",
        "card_type": "mcq",
        "prompt": "What does chlorophyll absorb?",
        "your_last_answer": "Soil",
        "correct_answer": "Sunlight",
        "explanation": "Chlorophyll absorbs sunlight.",
        "rule_of_thumb": NSNull(),
        "miss_count": 2,
        "last_missed_at": "2026-12-26T12:00:00Z",
        "topic": "Light Capture",
    ]
}
