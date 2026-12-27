import SwiftUI

struct MCQCardView: View {
    let card: MCQCard
    @Binding var selected: Int?
    var feedback: AnswerResponse?
    var isLocked: Bool

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Text("Choose the right answer")
                    .duoFont(14, weight: .heavy)
                    .foregroundStyle(DuoTheme.wolf)
                    .textCase(.uppercase)
                    .tracking(0.5)

                Text(card.prompt)
                    .duoFont(26, weight: .heavy)
                    .foregroundStyle(DuoTheme.eel)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .accessibilityIdentifier("session.mcq.prompt")

                VStack(spacing: 12) {
                    ForEach(Array(card.options.enumerated()), id: \.offset) { index, option in
                        DuoOptionCard(
                            title: option,
                            state: tileState(for: index, option: option),
                            isEnabled: !isLocked,
                            accessibilityHintText: "Option \(index + 1)"
                        ) {
                            selected = index
                        }
                    }
                }
            }
            .padding(.horizontal, DuoTheme.margin)
            .padding(.top, 18)
            .padding(.bottom, 24)
        }
    }

    private func tileState(for index: Int, option: String) -> DuoOptionState {
        guard let feedback else {
            return selected == index ? .selected : .idle
        }
        let isCorrectOption = option.compare(
            feedback.correctAnswer,
            options: [.caseInsensitive, .diacriticInsensitive]
        ) == .orderedSame
        if selected == index {
            return feedback.isCorrect ? .correct : .wrong
        }
        if isCorrectOption && !feedback.isCorrect {
            return .revealedCorrect
        }
        return .faded
    }
}

#Preview("MCQ") {
    MCQCardView(
        card: MCQCard(
            id: "mcq-1",
            type: "mcq",
            prompt: "What does a loss function measure?",
            options: ["Model error", "Learning rate", "Batch size", "Epoch count"]
        ),
        selected: .constant(0),
        feedback: nil,
        isLocked: false
    )
    .background(DuoTheme.snow)
}
