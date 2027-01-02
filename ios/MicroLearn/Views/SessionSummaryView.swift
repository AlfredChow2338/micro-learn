import SwiftUI

struct SessionSummaryView: View {
    @Environment(AppModel.self) private var model
    @EnvironmentObject private var auth: AuthManager
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let summary: SessionCompleteResponse

    @State private var showAccuracy = false
    @State private var showTime = false

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(spacing: 22) {
                    trophy
                    Text("Lesson complete!")
                        .duoFont(26, weight: .heavy)
                        .foregroundStyle(DuoTheme.beeGold)
                        .accessibilityIdentifier("summary.title")

                    if summary.savedOffline {
                        Text("Saved offline — will sync automatically")
                            .duoFont(15, weight: .semibold)
                            .foregroundStyle(DuoTheme.macawBlue)
                            .multilineTextAlignment(.center)
                            .accessibilityIdentifier("summary.offlineSaved")
                    }

                    if model.shouldCelebrateStreak || model.shouldCelebrateDailyGoal {
                        celebrationBanner
                    }

                    HStack(spacing: 12) {
                        DuoStatCard(
                            title: summary.isPendingSync ? "SCORE" : "ACCURACY",
                            value: accuracyText,
                            kind: .primary,
                            valueSize: summary.isPendingSync ? 18 : 28
                        )
                        .scaleEffect(showAccuracy ? 1 : 0.72)
                        .opacity(showAccuracy ? 1 : 0)
                        .accessibilityIdentifier(summary.isPendingSync ? "summary.pendingSync" : "summary.accuracy")
                        DuoStatCard(title: "TIME", value: timeText, kind: .secondary)
                            .scaleEffect(showTime ? 1 : 0.72)
                            .opacity(showTime ? 1 : 0)
                    }

                    if !summary.topicBreakdown.isEmpty {
                        topicBreakdown
                    }

                    if !reviewCards.isEmpty {
                        mistakesToReview
                    }
                }
                .padding(.horizontal, DuoTheme.margin)
                .padding(.top, 28)
                .padding(.bottom, 20)
            }

            VStack(spacing: 12) {
                Button(model.isStartingSession ? "Starting" : "Next 60s round") {
                    model.analytics.track(
                        .summaryCtaTapped,
                        sessionId: summary.sessionId,
                        properties: ["cta": "next_round"]
                    )
                    Task { await model.startNextRound() }
                }
                .buttonStyle(DuoButtonStyle(kind: .primary))
                .disabled(model.isStartingSession)
                .accessibilityIdentifier("summary.nextRoundButton")
                .accessibilityLabel("Next 60s round")

                if missedCount > 0 {
                    Button("Practice mistakes") {
                        model.analytics.track(
                            .summaryCtaTapped,
                            sessionId: summary.sessionId,
                            properties: ["cta": "practice_mistakes"]
                        )
                        Task { await practiceMistakes() }
                    }
                    .buttonStyle(DuoButtonStyle(kind: .fox))
                    .disabled(model.isStartingSession)
                    .accessibilityIdentifier("summary.practiceMistakes")
                    .accessibilityLabel("Practice mistakes")
                }

                Button("Done") {
                    model.analytics.track(
                        .summaryCtaTapped,
                        sessionId: summary.sessionId,
                        properties: ["cta": "done"]
                    )
                    model.noteCompletedSession(isGuest: auth.isGuest)
                    model.sessionSummary = nil
                    Task { await model.refreshDecks() }
                }
                .duoFont(16, weight: .heavy)
                .foregroundStyle(DuoTheme.macawBlue)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 8)
                .accessibilityIdentifier("summary.doneButton")
                .accessibilityLabel("Done")
            }
            .padding(.horizontal, DuoTheme.margin)
            .padding(.bottom, 16)
            .padding(.top, 8)
            .background(DuoTheme.snow)
        }
        .background(DuoTheme.snow.ignoresSafeArea())
        .onAppear {
            animateStats()
            Task { await model.refreshStats() }
        }
    }

    private var missedCount: Int {
        reviewCards.count
    }

    private var celebrationBanner: some View {
        VStack(spacing: 6) {
            if model.shouldCelebrateStreak {
                Text("\(model.displayedStreak)-day streak!")
                    .duoFont(20, weight: .heavy)
                    .foregroundStyle(DuoTheme.foxOrange)
            }
            if model.shouldCelebrateDailyGoal {
                Text("Daily goal done!")
                    .duoFont(18, weight: .heavy)
                    .foregroundStyle(DuoTheme.featherGreenText)
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 12)
        .background(DuoTheme.beeGoldSoft)
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .accessibilityIdentifier("summary.celebration")
    }

    private var reviewCards: [MissedCardItem] {
        if !summary.missedCards.isEmpty {
            return summary.missedCards
        }
        return summary.missedItems.map { item in
            MissedCardItem(
                cardId: item.cardId,
                cardType: "mcq",
                prompt: item.prompt,
                yourAnswer: "",
                correctAnswer: "",
                explanation: item.explanation
            )
        }
    }

    private var trophy: some View {
        ZStack {
            Circle()
                .fill(DuoTheme.beeGoldSoft)
                .frame(width: 112, height: 112)
            Image(systemName: "trophy.fill")
                .font(.system(size: 52, weight: .bold, design: .rounded))
                .foregroundStyle(DuoTheme.beeGold)
                .shadow(color: DuoTheme.beeGoldLip.opacity(0.35), radius: 0, y: 3)
        }
        .padding(.top, 8)
        .accessibilityLabel("Trophy")
    }

    private var topicBreakdown: some View {
        DuoCardSurface {
            VStack(alignment: .leading, spacing: 14) {
                HStack {
                    Text("Topic breakdown")
                        .duoFont(16, weight: .heavy)
                        .foregroundStyle(DuoTheme.eel)
                        .textCase(.uppercase)
                    Spacer()
                    if summary.topicBreakdown.contains(where: \.isWeak) {
                        DuoPill(
                            text: "WEAKNESS",
                            fill: DuoTheme.foxOrangeSoft,
                            foreground: DuoTheme.cardinalRedText,
                            border: DuoTheme.foxOrange
                        )
                    }
                }

                ForEach(summary.topicBreakdown) { item in
                    VStack(alignment: .leading, spacing: 8) {
                        HStack {
                            Text(item.topic)
                                .duoFont(15, weight: .bold)
                                .foregroundStyle(item.isWeak ? DuoTheme.cardinalRedText : DuoTheme.eel)
                            Spacer()
                            Text("\(item.correct)/\(item.total)")
                                .duoFont(14, weight: .heavy)
                                .foregroundStyle(item.isWeak ? DuoTheme.foxOrange : DuoTheme.featherGreenText)
                        }
                        topicBar(item)
                    }
                    .accessibilityElement(children: .combine)
                    .accessibilityLabel("\(item.topic), \(item.correct) of \(item.total)\(item.isWeak ? ", weakness" : "")")
                }
            }
            .padding(16)
        }
    }

    private func topicBar(_ item: TopicBreakdownItem) -> some View {
        GeometryReader { proxy in
            let fraction = item.total > 0 ? CGFloat(item.correct) / CGFloat(item.total) : 0
            ZStack(alignment: .leading) {
                Capsule().fill(DuoTheme.swan)
                Capsule()
                    .fill(item.isWeak ? DuoTheme.foxOrange : DuoTheme.featherGreen)
                    .frame(width: max(proxy.size.width * fraction, fraction > 0 ? 10 : 0))
            }
        }
        .frame(height: 10)
    }

    private var mistakesToReview: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Mistakes to review")
                .duoFont(16, weight: .heavy)
                .foregroundStyle(DuoTheme.eel)
                .textCase(.uppercase)

            ForEach(reviewCards) { item in
                DuoCardSurface(border: DuoTheme.swan, lip: DuoTheme.swan, radius: 16, lipHeight: 2) {
                    VStack(alignment: .leading, spacing: 8) {
                        Text(item.topic)
                            .duoFont(12, weight: .heavy)
                            .tracking(0.6)
                            .textCase(.uppercase)
                            .foregroundStyle(DuoTheme.macawBlue)
                        Text(item.prompt)
                            .duoFont(16, weight: .bold)
                            .foregroundStyle(DuoTheme.eel)
                            .multilineTextAlignment(.leading)
                        if !item.yourAnswer.isEmpty {
                            Text("Your answer: \(item.yourAnswer)")
                                .duoFont(14, weight: .semibold)
                                .foregroundStyle(DuoTheme.cardinalRedText)
                        }
                        if !item.correctAnswer.isEmpty {
                            Text("Correct answer: \(item.correctAnswer)")
                                .duoFont(14, weight: .semibold)
                                .foregroundStyle(DuoTheme.featherGreenText)
                        }
                        Text(item.explanation)
                            .duoFont(14, weight: .medium)
                            .foregroundStyle(DuoTheme.wolf)
                            .multilineTextAlignment(.leading)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(14)
                }
            }
        }
    }

    private var accuracyText: String {
        if summary.isPendingSync {
            return "Pending sync"
        }
        guard summary.totalCards > 0 else { return "0%" }
        let percent = Int((Double(summary.correctCount) / Double(summary.totalCards) * 100).rounded())
        return "\(percent)%"
    }

    private var timeText: String {
        let seconds = Int(summary.elapsedSeconds.rounded())
        if seconds < 60 {
            return "\(seconds)s"
        }
        return "\(seconds / 60)m \(seconds % 60)s"
    }

    private func animateStats() {
        if reduceMotion {
            showAccuracy = true
            showTime = true
            return
        }
        withAnimation(.spring(response: 0.45, dampingFraction: 0.62)) {
            showAccuracy = true
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.12) {
            withAnimation(.spring(response: 0.45, dampingFraction: 0.62)) {
                showTime = true
            }
        }
    }

    private func practiceMistakes() async {
        if StarterDeck.isLocalSession(summary.sessionId) {
            model.startLocalStarterSession(cardIds: reviewCards.map(\.cardId))
            return
        }
        await model.startWeaknessSession()
    }
}

#Preview("Summary") {
    SessionSummaryView(
        summary: SessionCompleteResponse(
            sessionId: "preview-session",
            totalCards: 5,
            correctCount: 3,
            elapsedSeconds: 48,
            missedItems: [
                MissedItem(
                    cardId: "mcq-1",
                    prompt: "What does a loss function measure?",
                    explanation: "A loss function measures model error."
                )
            ],
            missedCards: [
                MissedCardItem(
                    cardId: "mcq-1",
                    cardType: "mcq",
                    prompt: "What does a loss function measure?",
                    yourAnswer: "Learning rate",
                    correctAnswer: "Model error",
                    explanation: "A loss function measures model error.",
                    topic: "Training Loops"
                )
            ],
            topicBreakdown: [
                TopicBreakdownItem(topic: "Training Loops", correct: 0, total: 2, accuracyPct: 0, isWeak: true),
                TopicBreakdownItem(topic: "Loss Functions", correct: 2, total: 2, accuracyPct: 100, isWeak: false)
            ]
        )
    )
    .environment(AppModel())
    .environmentObject(AuthManager())
}

#Preview("Perfect summary") {
    SessionSummaryView(
        summary: SessionCompleteResponse(
            sessionId: "preview-perfect",
            totalCards: 5,
            correctCount: 5,
            elapsedSeconds: 41,
            missedItems: [],
            missedCards: [],
            topicBreakdown: [
                TopicBreakdownItem(topic: "Grading Loops", correct: 3, total: 3, accuracyPct: 100, isWeak: false)
            ]
        )
    )
    .environment(AppModel())
    .environmentObject(AuthManager())
}
