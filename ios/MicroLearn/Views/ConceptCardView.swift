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
                        .font(DuoTheme.captionFont)
                        .tracking(0.8)
                        .foregroundStyle(.white)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 6)
                        .background(DuoTheme.conceptPurple)
                        .clipShape(Capsule())
                        .overlay {
                            Capsule().stroke(DuoTheme.conceptPurpleLip, lineWidth: 2)
                        }

                    Text(card.title)
                        .font(DuoTheme.headingFont)
                        .foregroundStyle(DuoTheme.eelInk)

                    DuoCardSurface(border: DuoTheme.conceptPurple.opacity(0.45), lip: DuoTheme.conceptPurpleLip) {
                        VStack(alignment: .leading, spacing: 16) {
                            Text(card.explanation)
                                .font(DuoTheme.bodyFont)
                                .foregroundStyle(DuoTheme.eelInk)
                                .fixedSize(horizontal: false, vertical: true)

                            VStack(alignment: .leading, spacing: 8) {
                                Text("Key takeaway")
                                    .font(DuoTheme.captionFont)
                                    .tracking(0.6)
                                    .foregroundStyle(DuoTheme.conceptPurpleLip)
                                    .textCase(.uppercase)
                                Text(card.ruleOfThumb)
                                    .font(DuoTheme.rounded(17, weight: .bold))
                                    .foregroundStyle(DuoTheme.eelInk)
                            }
                            .padding(14)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(DuoTheme.conceptPurpleSoft)
                            .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
                        }
                        .padding(18)
                    }
                }
                .padding(.horizontal, DuoTheme.margin)
                .padding(.top, 18)
                .padding(.bottom, 24)
            }

            if showsActions {
                VStack(spacing: 10) {
                    Button("Got it") {
                        Task { await onRate(.gotIt) }
                    }
                    .buttonStyle(DuoButtonStyle(kind: .primary))
                    .disabled(isSubmitting)

                    Button("Review again") {
                        Task { await onRate(.reviewAgain) }
                    }
                    .buttonStyle(DuoButtonStyle(kind: .secondary))
                    .disabled(isSubmitting)
                }
                .padding(.horizontal, DuoTheme.margin)
                .padding(.bottom, 16)
                .padding(.top, 8)
                .background(DuoTheme.background)
            }
        }
    }
}
