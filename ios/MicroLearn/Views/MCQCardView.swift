import SwiftUI

struct MCQCardView: View {
    let card: MCQCard
    var isSubmitting: Bool
    var onCheck: (Int) async -> Void

    @State private var selected: Int?

    var body: some View {
        ThumbZoneLayout {
            VStack(alignment: .leading, spacing: Theme.space(2)) {
                Text(card.prompt)
                    .font(.title2.weight(.semibold))
                    .frame(maxWidth: .infinity, alignment: .leading)
                Spacer(minLength: 0)
            }
            .padding(.horizontal, Theme.margin)
            .padding(.top, Theme.space(2))
        } bottom: {
            VStack(spacing: Theme.space(1)) {
                ScrollView {
                    VStack(spacing: Theme.space(1)) {
                        ForEach(Array(card.options.enumerated()), id: \.offset) { index, option in
                            Button {
                                Haptics.tap()
                                selected = index
                            } label: {
                                Text(option)
                                    .font(.body.weight(.medium))
                                    .multilineTextAlignment(.leading)
                                    .frame(maxWidth: .infinity, minHeight: Theme.minTarget, alignment: .leading)
                                    .padding(.horizontal, Theme.space(1.5))
                            }
                            .buttonStyle(PrimaryButtonStyle(filled: selected == index))
                            .disabled(isSubmitting)
                        }
                    }
                }
                Button("Check Answer") {
                    guard let selected else { return }
                    Task { await onCheck(selected) }
                }
                .buttonStyle(PrimaryButtonStyle())
                .disabled(selected == nil || isSubmitting)
            }
            .padding(.horizontal, Theme.margin)
            .padding(.bottom, Theme.space(2))
        }
    }
}
