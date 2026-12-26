import SwiftUI

struct SessionView: View {
    @Environment(AppModel.self) private var model
    let session: SessionPayload

    @State private var index = 0
    @State private var feedback: AnswerResponse?
    @State private var isSubmitting = false
    @State private var errorMessage: String?

    var body: some View {
        VStack(spacing: 0) {
            header
            if let card = currentCard {
                cardBody(card)
            }
        }
        .background(Color(.systemBackground))
        .overlay(alignment: .bottom) {
            if let feedback {
                feedbackSheet(feedback)
            }
        }
    }

    private var currentCard: ExerciseCard? {
        guard session.cards.indices.contains(index) else { return nil }
        return session.cards[index]
    }

    private var header: some View {
        VStack(spacing: Theme.space(1)) {
            GeometryReader { proxy in
                ZStack(alignment: .leading) {
                    Capsule().fill(Color(.tertiarySystemFill))
                    Capsule()
                        .fill(Color.accentColor)
                        .frame(width: proxy.size.width * progress)
                }
            }
            .frame(height: Theme.progressHeight)
            .padding(.horizontal, Theme.margin)

            HStack {
                Button {
                    model.closeSession()
                } label: {
                    Image(systemName: "xmark")
                        .font(.body.weight(.semibold))
                        .frame(width: Theme.minTarget, height: Theme.minTarget)
                }
                .accessibilityLabel("Close session")
                Spacer()
                Text("\(min(index + 1, session.cards.count)) / \(session.cards.count)")
                    .font(.headline.monospacedDigit())
                Spacer()
                Color.clear.frame(width: Theme.minTarget, height: Theme.minTarget)
            }
            .padding(.horizontal, Theme.margin)
        }
        .padding(.top, Theme.space(1))
    }

    private var progress: CGFloat {
        guard !session.cards.isEmpty else { return 0 }
        return CGFloat(index) / CGFloat(session.cards.count)
    }

    @ViewBuilder
    private func cardBody(_ card: ExerciseCard) -> some View {
        switch card {
        case .mcq(let mcq):
            MCQCardView(card: mcq, isSubmitting: isSubmitting || feedback != nil) { optionIndex in
                await submit(AnswerRequest(cardId: mcq.id, selectedOptionIndex: optionIndex))
            }
            .id(mcq.id)
        case .fillBlank(let blank):
            FillBlankCardView(card: blank, isSubmitting: isSubmitting || feedback != nil) { text in
                await submit(AnswerRequest(cardId: blank.id, filledText: text))
            }
            .id(blank.id)
        case .conceptCard(let concept):
            ConceptCardView(card: concept, isSubmitting: isSubmitting || feedback != nil) { rating in
                await submit(AnswerRequest(cardId: concept.id, selfRating: rating))
            }
            .id(concept.id)
        }
        if let errorMessage {
            Text(errorMessage)
                .font(.footnote)
                .foregroundStyle(.red)
                .padding(.horizontal, Theme.margin)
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

    private func feedbackSheet(_ result: AnswerResponse) -> some View {
        VStack(alignment: .leading, spacing: Theme.space(1.5)) {
            Text(result.isCorrect ? "Correct" : "Missed")
                .font(.title3.weight(.semibold))
                .foregroundStyle(result.isCorrect ? Color.green : Color.orange)
            Text(result.explanation)
                .font(.body)
                .lineLimit(2)
            Button("Continue") {
                Task { await advance() }
            }
            .buttonStyle(PrimaryButtonStyle())
        }
        .padding(Theme.margin)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.ultraThinMaterial)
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
