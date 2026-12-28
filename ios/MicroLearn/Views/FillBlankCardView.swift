import SwiftUI

struct FillBlankCardView: View {
    let card: FillBlankCard
    @Binding var answer: String
    var isLocked: Bool

    @State private var selectedChipIndex: Int?
    @State private var typed = ""
    @State private var typing = false
    @FocusState private var focused: Bool

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Text("Fill in the blank")
                    .duoFont(14, weight: .heavy)
                    .foregroundStyle(DuoTheme.wolf)
                    .textCase(.uppercase)
                    .tracking(0.5)

                highlightedPrompt

                if typing || card.chips.isEmpty {
                    DuoTextField(
                        placeholder: "Type the missing word",
                        text: $typed,
                        isFocused: focused
                    )
                    .focused($focused)
                    .disabled(isLocked)
                    .onChange(of: typed) { _, newValue in
                        answer = newValue.trimmingCharacters(in: .whitespacesAndNewlines)
                    }
                } else {
                    chipBank
                }

                if !card.chips.isEmpty {
                    Button(typing ? "Use chips" : "Type instead") {
                        Haptics.tap()
                        typing.toggle()
                        focused = typing
                        if typing {
                            selectedChipIndex = nil
                        }
                        syncAnswer()
                    }
                    .duoFont(16, weight: .bold)
                    .foregroundStyle(DuoTheme.macawBlue)
                    .disabled(isLocked)
                    .accessibilityLabel(typing ? "Use chips" : "Type instead")
                }
            }
            .padding(.horizontal, DuoTheme.margin)
            .padding(.top, 18)
            .padding(.bottom, 24)
        }
        .onAppear {
            if card.chips.isEmpty {
                typing = true
            }
            syncAnswer()
        }
    }

    private var highlightedPrompt: some View {
        let blankToken = card.prompt.contains("____") ? "____" : "______"
        let parts = card.prompt.components(separatedBy: blankToken)
        let prefixWords = parts.first?.split(separator: " ").map(String.init) ?? []
        let suffixWords = parts.dropFirst().joined(separator: blankToken).split(separator: " ").map(String.init)

        return Group {
            if parts.count >= 2 {
                DuoFlowLayout(spacing: 8) {
                    ForEach(Array(prefixWords.enumerated()), id: \.offset) { _, word in
                        Text(word)
                            .duoFont(22, weight: .heavy)
                            .foregroundStyle(DuoTheme.eel)
                    }
                    blankSlot
                    ForEach(Array(suffixWords.enumerated()), id: \.offset) { _, word in
                        Text(word)
                            .duoFont(22, weight: .heavy)
                            .foregroundStyle(DuoTheme.eel)
                    }
                }
            } else {
                Text(card.prompt)
                    .duoFont(22, weight: .heavy)
                    .foregroundStyle(DuoTheme.eel)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var blankSlot: some View {
        Button {
            guard !isLocked, selectedChipIndex != nil else { return }
            Haptics.select()
            selectedChipIndex = nil
            answer = ""
        } label: {
            Text(currentFill.isEmpty ? " " : currentFill)
                .duoFont(17, weight: .heavy)
                .foregroundStyle(currentFill.isEmpty ? DuoTheme.hare : DuoTheme.macawBlue)
                .frame(minWidth: 80)
                .frame(height: 36)
                .padding(.horizontal, 10)
                .background(currentFill.isEmpty ? DuoTheme.polar : DuoTheme.macawBlueFill)
                .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                .overlay(alignment: .bottom) {
                    Rectangle()
                        .fill(currentFill.isEmpty ? DuoTheme.hare : DuoTheme.macawBlue)
                        .frame(height: 2)
                        .padding(.horizontal, 8)
                        .padding(.bottom, 4)
                }
        }
        .buttonStyle(.plain)
        .disabled(isLocked || currentFill.isEmpty)
        .accessibilityLabel(currentFill.isEmpty ? "Empty blank" : "Filled blank \(currentFill)")
        .accessibilityHint("Returns the selected chip to the word bank")
    }

    private var currentFill: String {
        if typing {
            return typed.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        if let selectedChipIndex, card.chips.indices.contains(selectedChipIndex) {
            return card.chips[selectedChipIndex]
        }
        return ""
    }

    private var chipBank: some View {
        DuoFlowLayout(spacing: 10) {
            ForEach(Array(card.chips.enumerated()), id: \.offset) { index, chip in
                chipView(chip: chip, index: index)
            }
        }
    }

    private func chipView(chip: String, index: Int) -> some View {
        let isUsed = selectedChipIndex == index
        return Button {
            guard !isLocked, !isUsed else { return }
            Haptics.select()
            selectedChipIndex = index
            answer = chip
        } label: {
            Text(chip)
                .duoFont(16, weight: .bold)
                .foregroundStyle(isUsed ? Color.clear : DuoTheme.eel)
                .padding(.horizontal, 14)
                .frame(height: 44)
                .background {
                    if isUsed {
                        RoundedRectangle(cornerRadius: 12, style: .continuous)
                            .fill(DuoTheme.swan)
                    } else {
                        ZStack(alignment: .top) {
                            RoundedRectangle(cornerRadius: 12, style: .continuous)
                                .fill(DuoTheme.swan)
                                .offset(y: 2)
                            RoundedRectangle(cornerRadius: 12, style: .continuous)
                                .fill(DuoTheme.snow)
                                .overlay {
                                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                                        .stroke(DuoTheme.swan, lineWidth: 2)
                                }
                        }
                    }
                }
        }
        .buttonStyle(.plain)
        .disabled(isLocked || isUsed)
        .accessibilityLabel(isUsed ? "Empty chip slot" : "Word chip \(chip)")
        .accessibilityIdentifier("session.fill.chip.\(chip)")
        .accessibilityHidden(isUsed)
    }

    private func syncAnswer() {
        answer = currentFill
    }
}

#Preview("Fill blank") {
    FillBlankCardView(
        card: FillBlankCard(
            id: "blank-1",
            type: "fill_blank",
            prompt: "The ____ controls how large each weight update is.",
            chips: ["learning rate", "epoch", "dropout", "batch"]
        ),
        answer: .constant(""),
        isLocked: false
    )
    .background(DuoTheme.snow)
}
