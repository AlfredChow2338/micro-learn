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
                    .font(DuoTheme.rounded(14, weight: .heavy))
                    .foregroundStyle(DuoTheme.secondaryText)
                    .textCase(.uppercase)
                    .tracking(0.6)

                Text(card.prompt)
                    .font(DuoTheme.headingFont)
                    .foregroundStyle(DuoTheme.eelInk)
                    .frame(maxWidth: .infinity, alignment: .leading)

                VStack(spacing: 12) {
                    ForEach(Array(card.options.enumerated()), id: \.offset) { index, option in
                        DuoChoiceTile(
                            index: index + 1,
                            title: option,
                            state: tileState(for: index, option: option),
                            isEnabled: !isLocked
                        ) {
                            Haptics.tap()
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

    private func tileState(for index: Int, option: String) -> DuoChoiceState {
        guard let feedback else {
            return selected == index ? .selected : .idle
        }
        let isCorrectOption = option.compare(feedback.correctAnswer, options: [.caseInsensitive, .diacriticInsensitive]) == .orderedSame
        if selected == index {
            return feedback.isCorrect ? .correct : .wrong
        }
        if isCorrectOption {
            return .revealedCorrect
        }
        return .idle
    }
}
