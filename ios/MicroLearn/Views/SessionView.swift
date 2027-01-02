import SwiftUI

struct SessionView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let session: SessionPayload

    @State private var index = 0
    @State private var feedback: AnswerResponse?
    @State private var isSubmitting = false
    @State private var errorMessage: String?
    @State private var selectedOption: Int?
    @State private var fillAnswer = ""
    @State private var combo = 0
    @State private var guessedMarked = false
    @State private var guessConfirmation: String?
    @State private var didRestoreProgress = false

    var body: some View {
        VStack(spacing: 0) {
            header
            if let card = currentCard {
                VStack(alignment: .leading, spacing: 0) {
                    Text(card.topic)
                        .duoFont(12, weight: .heavy)
                        .tracking(0.7)
                        .textCase(.uppercase)
                        .foregroundStyle(DuoTheme.macawBlue)
                        .padding(.horizontal, DuoTheme.margin)
                        .padding(.bottom, 2)
                        .accessibilityLabel("Topic \(card.topic)")
                    cardBody(card)
                }
                .id(card.id)
                .transition(cardTransition)
            }
            if let errorMessage {
                Text(errorMessage)
                    .duoFont(14, weight: .semibold)
                    .foregroundStyle(DuoTheme.cardinalRedText)
                    .padding(.horizontal, DuoTheme.margin)
                    .padding(.bottom, 8)
            }
            bottomBar
        }
        .background(DuoTheme.snow.ignoresSafeArea())
        .animation(reduceMotion ? .easeInOut(duration: 0.2) : .spring(response: 0.38, dampingFraction: 0.86), value: index)
        .animation(
            reduceMotion ? .easeInOut(duration: 0.2) : .spring(response: 0.35, dampingFraction: 0.75),
            value: feedback != nil
        )
        .onChange(of: index) { _, _ in
            selectedOption = nil
            fillAnswer = ""
            errorMessage = nil
            guessedMarked = false
            guessConfirmation = nil
            model.sessionResumeIndex = index
            model.persistActiveRound()
        }
        .onAppear {
            restoreProgressIfNeeded()
        }
    }

    private func restoreProgressIfNeeded() {
        guard !didRestoreProgress else { return }
        didRestoreProgress = true
        let answered = Set(model.localSessionAnswers.keys)
        if let next = session.cards.firstIndex(where: { !answered.contains($0.id) }) {
            index = next
        } else if model.sessionResumeIndex > 0 {
            index = min(model.sessionResumeIndex, max(session.cards.count - 1, 0))
        }
        model.sessionResumeIndex = index
        model.persistActiveRound()
    }

    private var currentCard: ExerciseCard? {
        guard session.cards.indices.contains(index) else { return nil }
        return session.cards[index]
    }

    private var cardTransition: AnyTransition {
        reduceMotion
            ? .opacity
            : .asymmetric(
                insertion: .move(edge: .trailing).combined(with: .opacity),
                removal: .move(edge: .leading).combined(with: .opacity)
            )
    }

    private var header: some View {
        HStack(spacing: 12) {
            Button {
                Haptics.tap()
                model.persistActiveRound()
                model.pauseSession()
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 18, weight: .heavy, design: .rounded))
                    .foregroundStyle(DuoTheme.hare)
                    .frame(width: 44, height: 44)
            }
            .accessibilityLabel("Close session")
            .accessibilityIdentifier("session.close")

            DuoProgressBar(progress: progress, isCombo: combo >= 3)
        }
        .padding(.horizontal, DuoTheme.margin)
        .padding(.top, 8)
        .padding(.bottom, 12)
    }

    private var progress: CGFloat {
        guard !session.cards.isEmpty else { return 0 }
        let completed = CGFloat(index) + (feedback == nil ? 0 : 1)
        return completed / CGFloat(session.cards.count)
    }

    @ViewBuilder
    private func cardBody(_ card: ExerciseCard) -> some View {
        switch card {
        case .mcq(let mcq):
            MCQCardView(
                card: mcq,
                selected: $selectedOption,
                feedback: feedback,
                isLocked: isSubmitting || feedback != nil
            )
        case .fillBlank(let blank):
            FillBlankCardView(
                card: blank,
                answer: $fillAnswer,
                isLocked: isSubmitting || feedback != nil
            )
        case .conceptCard(let concept):
            ConceptCardView(
                card: concept,
                isSubmitting: isSubmitting || feedback != nil,
                showsActions: feedback == nil
            ) { rating in
                await submit(AnswerRequest(cardId: concept.id, selfRating: rating))
            }
        }
    }

    @ViewBuilder
    private var bottomBar: some View {
        if let feedback {
            DuoFeedbackBanner(
                isCorrect: feedback.savedOffline ? true : feedback.isCorrect,
                title: bannerTitle(for: feedback),
                detail: feedback.savedOffline ? "" : feedback.explanation,
                correctAnswer: feedback.savedOffline ? nil : (showsCorrectAnswer ? feedback.correctAnswer : nil),
                actionTitle: feedback.savedOffline || feedback.isCorrect ? "Continue" : "Got it",
                accessory: feedback.savedOffline ? nil : guessedAccessory(for: feedback)
            ) {
                Task { await advance() }
            }
        } else if showsCheckButton {
            Button(isSubmitting ? "Checking" : "Check") {
                Task { await checkCurrentCard() }
            }
            .buttonStyle(DuoButtonStyle(kind: .primary))
            .disabled(!canCheck || isSubmitting)
            .padding(.horizontal, DuoTheme.margin)
            .padding(.top, 8)
            .padding(.bottom, 16)
            .background(DuoTheme.snow)
            .accessibilityLabel("Check answer")
            .accessibilityIdentifier("session.check")
        }
    }

    private var showsCheckButton: Bool {
        switch currentCard {
        case .mcq, .fillBlank: return true
        case .conceptCard, .none: return false
        }
    }

    private var canCheck: Bool {
        switch currentCard {
        case .mcq:
            return selectedOption != nil
        case .fillBlank:
            return !fillAnswer.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        case .conceptCard, .none:
            return false
        }
    }

    private var showsCorrectAnswer: Bool {
        switch currentCard {
        case .conceptCard: return false
        default: return true
        }
    }

    private func guessedAccessory(for result: AnswerResponse) -> AnyView? {
        guard result.isCorrect, showsGuessedPill else { return nil }
        return AnyView(
            VStack(alignment: .leading, spacing: 8) {
                if let guessConfirmation {
                    Text(guessConfirmation)
                        .duoFont(14, weight: .semibold)
                        .foregroundStyle(DuoTheme.featherGreenText)
                } else {
                    Button("I guessed") {
                        Task { await markGuessed() }
                    }
                    .duoFont(13, weight: .heavy)
                    .foregroundStyle(DuoTheme.eel)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    .background(DuoTheme.snow)
                    .clipShape(Capsule())
                    .overlay {
                        Capsule().stroke(DuoTheme.featherGreen, lineWidth: 1.5)
                    }
                    .disabled(guessedMarked)
                    .accessibilityIdentifier("session.guessedButton")
                    .accessibilityLabel("I guessed")
                }
            }
        )
    }

    private var showsGuessedPill: Bool {
        guard !StarterDeck.isLocalSession(session.sessionId) else { return false }
        switch currentCard {
        case .mcq, .fillBlank: return true
        case .conceptCard, .none: return false
        }
    }

    private func markGuessed() async {
        guard let card = currentCard, !guessedMarked else { return }
        guessedMarked = true
        do {
            _ = try await model.api.markAnswerGuessed(sessionId: session.sessionId, cardId: card.id)
            guessConfirmation = "Marked as guess — we'll review sooner"
            Haptics.tap()
        } catch {
            if (error as? APIClientError)?.isOffline == true {
                model.offlineQueue.enqueue(.guess(sessionId: session.sessionId, cardId: card.id))
                guessConfirmation = "Marked as guess — we'll review sooner"
                Haptics.tap()
                return
            }
            guessedMarked = false
            errorMessage = error.localizedDescription
        }
    }

    private func bannerTitle(for result: AnswerResponse) -> String {
        if result.savedOffline {
            return "Saved — will sync"
        }
        if result.isCorrect {
            return combo >= 3 ? "Great!" : "Nice!"
        }
        return "Incorrect"
    }

    private func checkCurrentCard() async {
        guard let card = currentCard else { return }
        switch card {
        case .mcq(let mcq):
            guard let selectedOption else { return }
            await submit(AnswerRequest(cardId: mcq.id, selectedOptionIndex: selectedOption))
        case .fillBlank(let blank):
            let text = fillAnswer.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !text.isEmpty else { return }
            await submit(AnswerRequest(cardId: blank.id, filledText: text))
        case .conceptCard:
            break
        }
    }

    private func submit(_ answer: AnswerRequest) async {
        isSubmitting = true
        defer { isSubmitting = false }
        if StarterDeck.isLocalSession(session.sessionId) {
            let result = StarterDeck.grade(cardId: answer.cardId, answer: answer)
            if let card = StarterDeck.cards.first(where: { $0.id == answer.cardId }) {
                model.recordLocalAnswer(card: card, request: answer, result: result)
            }
            applyFeedback(result)
            return
        }
        do {
            let result = try await model.submitRemoteAnswer(sessionId: session.sessionId, answer: answer)
            applyFeedback(result)
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func applyFeedback(_ result: AnswerResponse) {
        if result.savedOffline {
            Haptics.tap()
        } else if result.isCorrect {
            combo += 1
            Haptics.success()
        } else {
            combo = 0
            Haptics.error()
        }
        feedback = result
        errorMessage = nil
    }

    private func advance() async {
        feedback = nil
        if index + 1 < session.cards.count {
            index += 1
            return
        }
        if StarterDeck.isLocalSession(session.sessionId) {
            model.completeLocalSession()
            return
        }
        do {
            model.persistActiveRound()
            let summary = try await model.completeRemoteSession(sessionId: session.sessionId)
            model.finishSession(summary)
        } catch {
            errorMessage = error.localizedDescription
        }
    }
}

#Preview("Session") {
    SessionView(
        session: SessionPayload(
            sessionId: "preview-session",
            deckTitle: "Neural nets",
            cards: [
                .mcq(
                    MCQCard(
                        id: "mcq-1",
                        type: "mcq",
                        prompt: "What does a loss function measure?",
                        options: ["Model error", "Learning rate", "Batch size", "Epoch count"]
                    )
                )
            ]
        )
    )
    .environment(AppModel())
}

#Preview("Starter session") {
    SessionView(session: StarterDeck.makeSession())
        .environment(AppModel())
}
