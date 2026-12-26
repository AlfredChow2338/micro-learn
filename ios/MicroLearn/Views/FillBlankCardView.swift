import SwiftUI

struct FillBlankCardView: View {
    let card: FillBlankCard
    var isSubmitting: Bool
    var onCheck: (String) async -> Void

    @State private var selectedChip: String?
    @State private var typed = ""
    @State private var typing = false
    @FocusState private var focused: Bool

    var body: some View {
        ThumbZoneLayout {
            VStack(alignment: .leading, spacing: Theme.space(2)) {
                highlightedPrompt
                Spacer(minLength: 0)
            }
            .padding(.horizontal, Theme.margin)
            .padding(.top, Theme.space(2))
        } bottom: {
            VStack(alignment: .leading, spacing: Theme.space(1)) {
                if typing {
                    TextField("Type the missing word", text: $typed)
                        .textFieldStyle(.roundedBorder)
                        .focused($focused)
                        .frame(minHeight: Theme.minTarget)
                } else {
                    chipRow
                }
                Button(typing ? "Use chips" : "Type instead") {
                    Haptics.tap()
                    typing.toggle()
                    focused = typing
                }
                .font(.subheadline.weight(.semibold))
                .frame(minHeight: Theme.minTarget)

                Button("Check Answer") {
                    Task { await onCheck(answerText) }
                }
                .buttonStyle(PrimaryButtonStyle())
                .disabled(answerText.isEmpty || isSubmitting)
            }
            .padding(.horizontal, Theme.margin)
            .padding(.bottom, Theme.space(2))
        }
    }

    private var answerText: String {
        typing ? typed.trimmingCharacters(in: .whitespacesAndNewlines) : (selectedChip ?? "")
    }

    private var highlightedPrompt: some View {
        let parts = card.prompt.components(separatedBy: "____")
        return Group {
            if parts.count == 2 {
                (Text(parts[0])
                    + Text(selectedChip ?? typed.ifEmpty(" ______ "))
                    .foregroundStyle(Color.accentColor)
                    .fontWeight(.semibold)
                    + Text(parts[1]))
                    .font(.title2)
            } else {
                Text(card.prompt)
                    .font(.title2)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var chipRow: some View {
        FlexibleChipRow(chips: card.chips, selected: selectedChip) { chip in
            Haptics.tap()
            selectedChip = chip
        }
    }
}

private struct FlexibleChipRow: View {
    let chips: [String]
    let selected: String?
    let onTap: (String) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.space(1)) {
            ForEach(rows, id: \.self) { row in
                HStack(spacing: Theme.space(1)) {
                    ForEach(row, id: \.self) { chip in
                        Button(chip) { onTap(chip) }
                            .font(.body.weight(.medium))
                            .padding(.horizontal, Theme.space(1.5))
                            .frame(minHeight: Theme.minTarget)
                            .background(selected == chip ? Color.accentColor : Color(.secondarySystemBackground))
                            .foregroundStyle(selected == chip ? Color.white : Color.primary)
                            .clipShape(Capsule())
                    }
                }
            }
        }
    }

    private var rows: [[String]] {
        var result: [[String]] = [[]]
        var currentWidth = 0
        for chip in chips {
            let estimate = chip.count + 4
            if currentWidth + estimate > 28, !result[result.count - 1].isEmpty {
                result.append([chip])
                currentWidth = estimate
            } else {
                result[result.count - 1].append(chip)
                currentWidth += estimate
            }
        }
        return result
    }
}

private extension String {
    func ifEmpty(_ fallback: String) -> String {
        isEmpty ? fallback : self
    }
}
