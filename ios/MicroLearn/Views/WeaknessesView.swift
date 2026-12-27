import SwiftUI

struct WeaknessesView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(spacing: 0) {
            topBar
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    if model.weaknesses.isEmpty {
                        emptyState
                    } else {
                        if !model.weakTopics.isEmpty {
                            weakTopicsSection
                        }
                        ForEach(model.weaknesses) { item in
                            weaknessCard(item)
                        }
                    }
                }
                .padding(.horizontal, DuoTheme.margin)
                .padding(.top, 16)
                .padding(.bottom, 20)
            }

            if !model.weaknesses.isEmpty {
                Button(model.isStartingSession ? "Starting" : "Revise all weaknesses") {
                    Task { await model.startWeaknessSession() }
                }
                .buttonStyle(DuoButtonStyle(kind: .primary))
                .disabled(model.isStartingSession)
                .padding(.horizontal, DuoTheme.margin)
                .padding(.top, 8)
                .padding(.bottom, 16)
                .accessibilityLabel("Revise all weaknesses")
                .accessibilityIdentifier("weaknesses.reviseAll")
            }
        }
        .background(DuoTheme.snow.ignoresSafeArea())
        .toolbar(.hidden, for: .navigationBar)
        .task {
            await model.refreshWeaknesses()
        }
    }

    private var topBar: some View {
        HStack {
            Button {
                dismiss()
            } label: {
                Image(systemName: "chevron.left")
                    .font(.system(size: 18, weight: .heavy, design: .rounded))
                    .foregroundStyle(DuoTheme.hare)
                    .frame(width: 44, height: 44)
            }
            .accessibilityLabel("Back")
            Spacer()
            Text("Weaknesses")
                .duoFont(20, weight: .heavy)
                .foregroundStyle(DuoTheme.eel)
                .accessibilityIdentifier("weaknesses.title")
            Spacer()
            Color.clear.frame(width: 44, height: 44)
        }
        .padding(.horizontal, DuoTheme.margin)
        .padding(.top, 8)
        .padding(.bottom, 10)
        .overlay(alignment: .bottom) {
            Rectangle()
                .fill(DuoTheme.swan)
                .frame(height: 2)
        }
    }

    private var emptyState: some View {
        DuoCardSurface {
            VStack(spacing: 12) {
                DuoIconBadge(systemName: "checkmark.seal.fill", fill: DuoTheme.featherGreen, lip: DuoTheme.featherGreenLip)
                Text("No weaknesses left!")
                    .duoFont(22, weight: .heavy)
                    .foregroundStyle(DuoTheme.eel)
                    .accessibilityIdentifier("weaknesses.empty")
                Text("Nice work. Missed cards will show up here until you master them.")
                    .duoFont(16, weight: .medium)
                    .foregroundStyle(DuoTheme.wolf)
                    .multilineTextAlignment(.center)
            }
            .frame(maxWidth: .infinity)
            .padding(24)
        }
    }

    private var weakTopicsSection: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Weak topics")
                .duoFont(14, weight: .heavy)
                .tracking(0.6)
                .textCase(.uppercase)
                .foregroundStyle(DuoTheme.wolf)

            ForEach(model.weakTopics) { topic in
                Button {
                    Task { await model.startWeaknessSession(topic: topic.topic) }
                } label: {
                    HStack(spacing: 12) {
                        VStack(alignment: .leading, spacing: 4) {
                            Text(topic.topic)
                                .duoFont(16, weight: .heavy)
                                .foregroundStyle(DuoTheme.eel)
                            Text("\(topic.weakCardCount) cards · \(topic.totalMisses) misses")
                                .duoFont(13, weight: .semibold)
                                .foregroundStyle(DuoTheme.wolf)
                        }
                        Spacer()
                        DuoPill(
                            text: "DRILL",
                            fill: DuoTheme.foxOrangeSoft,
                            foreground: DuoTheme.foxOrange,
                            border: DuoTheme.foxOrange
                        )
                    }
                    .padding(.horizontal, 14)
                    .frame(maxWidth: .infinity, minHeight: 62, alignment: .leading)
                }
                .buttonStyle(DuoWeaknessRowStyle())
                .disabled(model.isStartingSession)
                .accessibilityLabel("Drill \(topic.topic)")
            }
        }
    }

    private func weaknessCard(_ item: WeaknessItem) -> some View {
        DuoCardSurface {
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Text(item.deckTitle)
                        .duoFont(12, weight: .heavy)
                        .tracking(0.5)
                        .textCase(.uppercase)
                        .foregroundStyle(DuoTheme.wolf)
                    Spacer()
                    DuoPill(
                        text: "Missed \(item.missCount)×",
                        fill: DuoTheme.foxOrangeSoft,
                        foreground: DuoTheme.foxOrange,
                        border: DuoTheme.foxOrange
                    )
                }
                Text(item.topic)
                    .duoFont(12, weight: .heavy)
                    .tracking(0.6)
                    .textCase(.uppercase)
                    .foregroundStyle(DuoTheme.macawBlue)
                Text(item.prompt)
                    .duoFont(16, weight: .bold)
                    .foregroundStyle(DuoTheme.eel)
                    .multilineTextAlignment(.leading)
                if !item.yourLastAnswer.isEmpty {
                    Text("You answered: \(item.yourLastAnswer)")
                        .duoFont(14, weight: .semibold)
                        .foregroundStyle(DuoTheme.cardinalRedText)
                }
                Text("Correct: \(item.correctAnswer)")
                    .duoFont(14, weight: .semibold)
                    .foregroundStyle(DuoTheme.featherGreenText)
                Text(item.explanation)
                    .duoFont(14, weight: .medium)
                    .foregroundStyle(DuoTheme.wolf)
                if let rule = item.ruleOfThumb, !rule.isEmpty {
                    Text(rule)
                        .duoFont(14, weight: .semibold)
                        .foregroundStyle(DuoTheme.eel)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(14)
        }
    }
}

private struct DuoWeaknessRowStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        let pressed = configuration.isPressed
        ZStack(alignment: .top) {
            RoundedRectangle(cornerRadius: 13, style: .continuous)
                .fill(DuoTheme.foxOrangeLip)
            configuration.label
                .background {
                    RoundedRectangle(cornerRadius: 13, style: .continuous)
                        .fill(DuoTheme.snow)
                        .overlay {
                            RoundedRectangle(cornerRadius: 13, style: .continuous)
                                .stroke(DuoTheme.foxOrange, lineWidth: 2)
                        }
                }
                .offset(y: pressed ? 3 : 0)
        }
        .padding(.bottom, 3)
    }
}

#Preview("Weaknesses") {
    WeaknessesView()
        .environment(previewModel(withWeaknesses: true))
}

#Preview("No weaknesses") {
    WeaknessesView()
        .environment(previewModel(withWeaknesses: false))
}

@MainActor
private func previewModel(withWeaknesses: Bool) -> AppModel {
    let model = AppModel()
    if withWeaknesses {
        model.weaknesses = [
            WeaknessItem(
                cardId: "card-1",
                deckId: "deck-1",
                deckTitle: "Agent Evals",
                cardType: "mcq",
                prompt: "What should you write before scoring an agent?",
                yourLastAnswer: "A demo script",
                correctAnswer: "A rubric",
                explanation: "Write the success criteria before you look at answers.",
                missCount: 2,
                lastMissedAt: "2026-12-26T12:00:00Z",
                topic: "Grading Loops"
            )
        ]
        model.weakTopics = [
            WeakTopicSummary(topic: "Grading Loops", weakCardCount: 1, totalMisses: 2)
        ]
    }
    return model
}
