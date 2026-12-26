import SwiftUI

struct ConceptCardView: View {
    let card: ConceptCard
    var isSubmitting: Bool
    var onRate: (SelfRating) async -> Void

    var body: some View {
        ThumbZoneLayout {
            VStack(alignment: .leading, spacing: Theme.space(2)) {
                Text(card.title)
                    .font(.title.weight(.semibold))
                Text(card.explanation)
                    .font(.body)
                VStack(alignment: .leading, spacing: Theme.space(1)) {
                    Text("Rule of thumb")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(.secondary)
                    Text(card.ruleOfThumb)
                        .font(.body.weight(.medium))
                }
                .padding(Theme.space(2))
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Color(.secondarySystemBackground))
                .clipShape(RoundedRectangle(cornerRadius: Theme.corner, style: .continuous))
                Spacer(minLength: 0)
            }
            .padding(.horizontal, Theme.margin)
            .padding(.top, Theme.space(2))
        } bottom: {
            HStack(spacing: Theme.space(1.5)) {
                Button("Review again") {
                    Haptics.tap()
                    Task { await onRate(.reviewAgain) }
                }
                .buttonStyle(PrimaryButtonStyle(filled: false))
                .disabled(isSubmitting)

                Button("Got it") {
                    Haptics.tap()
                    Task { await onRate(.gotIt) }
                }
                .buttonStyle(PrimaryButtonStyle())
                .disabled(isSubmitting)
            }
            .padding(.horizontal, Theme.margin)
            .padding(.bottom, Theme.space(2))
        }
    }
}
