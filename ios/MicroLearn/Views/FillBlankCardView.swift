import SwiftUI

struct FillBlankCardView: View {
    let card: FillBlankCard
    @Binding var answer: String
    var isLocked: Bool

    @State private var selectedChip: String?
    @State private var typed = ""
    @State private var typing = false
    @FocusState private var focused: Bool

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Text("Fill in the blank")
                    .font(DuoTheme.rounded(14, weight: .heavy))
                    .foregroundStyle(DuoTheme.secondaryText)
                    .textCase(.uppercase)
                    .tracking(0.6)

                highlightedPrompt

                if typing {
                    DuoTextField(placeholder: "Type the missing word", text: $typed)
                        .focused($focused)
                        .disabled(isLocked)
                        .onChange(of: typed) { _, newValue in
                            answer = newValue.trimmingCharacters(in: .whitespacesAndNewlines)
                        }
                } else {
                    chipBank
                }

                Button(typing ? "Use word bank" : "Type instead") {
                    Haptics.tap()
                    typing.toggle()
                    focused = typing
                    syncAnswer()
                }
                .font(DuoTheme.rounded(15, weight: .bold))
                .foregroundStyle(DuoTheme.macawBlue)
                .disabled(isLocked)
            }
            .padding(.horizontal, DuoTheme.margin)
            .padding(.top, 18)
            .padding(.bottom, 24)
        }
        .onAppear {
            syncAnswer()
        }
    }

    private var highlightedPrompt: some View {
        let blankToken = card.prompt.contains("____") ? "____" : "______"
        let parts = card.prompt.components(separatedBy: blankToken)
        let filled = currentFill

        return Group {
            if parts.count >= 2 {
                VStack(alignment: .leading, spacing: 10) {
                    promptLine(prefix: parts[0], fill: filled, suffix: parts.dropFirst().joined(separator: blankToken))
                }
            } else {
                Text(card.prompt)
                    .font(DuoTheme.headingFont)
                    .foregroundStyle(DuoTheme.eelInk)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func promptLine(prefix: String, fill: String, suffix: String) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            if !prefix.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                Text(prefix.trimmingCharacters(in: .whitespacesAndNewlines))
                    .font(DuoTheme.headingFont)
                    .foregroundStyle(DuoTheme.eelInk)
            }

            Text(fill.isEmpty ? "_____" : fill)
                .font(DuoTheme.rounded(20, weight: .heavy))
                .foregroundStyle(fill.isEmpty ? DuoTheme.disabledText : DuoTheme.macawBlueLip)
                .padding(.horizontal, 14)
                .padding(.vertical, 10)
                .background(fill.isEmpty ? DuoTheme.cardSurface : DuoTheme.macawBlueFill)
                .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                .overlay {
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .stroke(fill.isEmpty ? DuoTheme.borderGray : DuoTheme.macawBlueBorder, lineWidth: 2)
                }

            if !suffix.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                Text(suffix.trimmingCharacters(in: .whitespacesAndNewlines))
                    .font(DuoTheme.headingFont)
                    .foregroundStyle(DuoTheme.eelInk)
            }
        }
    }

    private var currentFill: String {
        typing ? typed.trimmingCharacters(in: .whitespacesAndNewlines) : (selectedChip ?? "")
    }

    private var chipBank: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Word bank")
                .font(DuoTheme.rounded(14, weight: .heavy))
                .foregroundStyle(DuoTheme.secondaryText)
                .textCase(.uppercase)
            FlexibleChipRow(chips: card.chips, selected: selectedChip, isLocked: isLocked) { chip in
                Haptics.tap()
                selectedChip = chip
                answer = chip
            }
        }
    }

    private func syncAnswer() {
        answer = currentFill
    }
}

private struct FlexibleChipRow: View {
    let chips: [String]
    let selected: String?
    var isLocked: Bool
    let onTap: (String) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                HStack(spacing: 10) {
                    ForEach(row, id: \.self) { chip in
                        Button(chip) { onTap(chip) }
                            .font(DuoTheme.rounded(16, weight: .bold))
                            .padding(.horizontal, 14)
                            .frame(minHeight: 48)
                            .foregroundStyle(selected == chip ? DuoTheme.macawBlueLip : DuoTheme.eelInk)
                            .background {
                                ZStack(alignment: .bottom) {
                                    RoundedRectangle(cornerRadius: 14, style: .continuous)
                                        .fill(selected == chip ? DuoTheme.macawBlueLip : DuoTheme.borderGray)
                                    RoundedRectangle(cornerRadius: 14, style: .continuous)
                                        .fill(selected == chip ? DuoTheme.macawBlueFill : DuoTheme.background)
                                        .padding(.bottom, 3)
                                }
                            }
                            .overlay {
                                RoundedRectangle(cornerRadius: 14, style: .continuous)
                                    .stroke(selected == chip ? DuoTheme.macawBlueBorder : DuoTheme.borderGray, lineWidth: 2)
                                    .padding(.bottom, 3)
                            }
                            .disabled(isLocked)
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
