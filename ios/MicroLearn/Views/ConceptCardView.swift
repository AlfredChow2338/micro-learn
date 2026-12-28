import SwiftUI

struct ConceptCardView: View {
    let card: ConceptCard
    var isSubmitting: Bool
    var showsActions: Bool = true
    var onRate: (SelfRating) async -> Void

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    Text("Key Concept")
                        .duoFont(14, weight: .heavy)
                        .tracking(0.5)
                        .textCase(.uppercase)
                        .foregroundStyle(DuoTheme.beetlePurple)

                    Text(card.title)
                        .duoFont(26, weight: .heavy)
                        .foregroundStyle(DuoTheme.eel)
                        .accessibilityIdentifier("session.concept.title")

                    DuoCardSurface(border: DuoTheme.swan, lip: DuoTheme.swan, radius: 16, lipHeight: 2) {
                        VStack(alignment: .leading, spacing: 16) {
                            Text(card.explanation)
                                .duoFont(17, weight: .medium)
                                .foregroundStyle(DuoTheme.eel)
                                .lineSpacing(4)
                                .fixedSize(horizontal: false, vertical: true)

                            VStack(alignment: .leading, spacing: 8) {
                                Text("Rule of thumb")
                                    .duoFont(13, weight: .heavy)
                                    .tracking(0.5)
                                    .textCase(.uppercase)
                                    .foregroundStyle(DuoTheme.macawBlue)
                                Text(card.ruleOfThumb)
                                    .duoFont(17, weight: .medium)
                                    .foregroundStyle(DuoTheme.eel)
                            }
                            .padding(14)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(DuoTheme.macawBlueFill)
                            .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                        }
                        .padding(18)
                    }
                }
                .padding(.horizontal, DuoTheme.margin)
                .padding(.top, 18)
                .padding(.bottom, 24)
            }

            if showsActions {
                HStack(spacing: 12) {
                    Button("Review again") {
                        Task { await onRate(.reviewAgain) }
                    }
                    .buttonStyle(DuoButtonStyle(kind: .outline))
                    .disabled(isSubmitting)
                    .accessibilityLabel("Review again")
                    .accessibilityIdentifier("session.concept.reviewAgain")

                    Button("Got it") {
                        Task { await onRate(.gotIt) }
                    }
                    .buttonStyle(DuoButtonStyle(kind: .primary))
                    .disabled(isSubmitting)
                    .accessibilityLabel("Got it")
                    .accessibilityIdentifier("session.concept.gotIt")
                }
                .padding(.horizontal, DuoTheme.margin)
                .padding(.bottom, 16)
                .padding(.top, 8)
                .background(DuoTheme.snow)
            }
        }
    }
}

#Preview("Concept card") {
    ConceptCardView(
        card: ConceptCard(
            id: "concept-1",
            type: "concept_card",
            title: "Gradient descent",
            explanation: "Gradient descent updates model weights in the direction that reduces loss.",
            ruleOfThumb: "Move opposite the gradient, scaled by the learning rate."
        ),
        isSubmitting: false
    ) { _ in }
    .background(DuoTheme.snow)
}
