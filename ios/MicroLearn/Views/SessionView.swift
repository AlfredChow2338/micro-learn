import SwiftUI

struct SessionView: View {
    @Environment(AppModel.self) private var model
    let session: SessionPayload

    @State private var index = 0
    @State private var feedback: AnswerResponse?
    @State private var isSubmitting = false
    @State private var errorMessage: String?
    @State private var selectedOption: Int?
    @State private var fillAnswer = ""

    var body: some View {
        VStack(spacing: 0) {
            header
            if let card = currentCard {
                cardBody(card)
                    .id(card.id)
                    .transition(.asymmetric(
                        insertion: .move(edge: .trailing).combined(with: .opacity),
                        removal: .move(edge: .leading).combined(with: .opacity)
                    ))
            }
            if let errorMessage {
                Text(errorMessage)
                    .font(DuoTheme.rounded(14, weight: .semibold))
                    .foregroundStyle(DuoTheme.cardinalRedLip)
                    .padding(.horizontal, DuoTheme.margin)
                    .padding(.bottom, 8)
            }
            bottomBar
        }
        .background(DuoTheme.background.ignoresSafeArea())
        .animation(.spring(response: 0.38, dampingFraction: 0.86), value: index)
        .animation(.spring(response: 0.42, dampingFraction: 0.84), value: feedback != nil)
        .onChange(of: index) { _, _ in
            selectedOption = nil
            fillAnswer = ""
            errorMessage = nil
        }
    }

    private var currentCard: ExerciseCard? {
        guard session.cards.indices.contains(index) else { return nil }
        return session.cards[index]
    }

    private var header: some View {
        HStack(spacing: 12) {
            Button {
                Haptics.tap()
                model.closeSession()
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 16, weight: .heavy, design: .rounded))
                    .foregroundStyle(DuoTheme.disabledText)
                    .frame(width: 36, height: 36)
            }
            .accessibilityLabel("Close session")

            DuoProgressBar(progress: progress)

            Text("\(min(index + 1, session.cards.count))/\(session.cards.count)")
                .font(DuoTheme.rounded(15, weight: .heavy))
                .foregroundStyle(DuoTheme.secondaryText)
                .monospacedDigit()
                .frame(minWidth: 36, alignment: .trailing)
        }
        .padding(.horizontal, DuoTheme.margin)
        .padding(.top, 10)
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
                isCorrect: feedback.isCorrect,
                title: bannerTitle(for: feedback),
                detail: feedback.explanation,
                correctAnswer: showsCorrectAnswer ? feedback.correctAnswer : nil,
                actionTitle: feedback.isCorrect ? "Continue" : "Got it"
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
            .background(DuoTheme.background)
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

    private func bannerTitle(for result: AnswerResponse) -> String {
        if case .conceptCard = currentCard {
            return result.isCorrect ? "Nicely done!" : "We'll review this"
        }
        return result.isCorrect ? "Nicely done!" : "Not quite"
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
        do {
            let result = try await model.api.submitAnswer(sessionId: session.sessionId, answer: answer)
            if result.isCorrect {
                Haptics.success()
            } else {
                Haptics.error()
            }
            feedback = result
            errorMessage = nil
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func advance() async {
        feedback = nil
        if index + 1 < session.cards.count {
            index += 1
            return
        }
        do {
            let summary = try await model.api.completeSession(sessionId: session.sessionId)
            model.finishSession(summary)
        } catch {
            errorMessage = error.localizedDescription
        }
    }
}
