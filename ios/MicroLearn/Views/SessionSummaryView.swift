import SwiftUI

struct SessionSummaryView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let summary: SessionCompleteResponse

    @State private var expanded: Set<String> = []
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

                    HStack(spacing: 12) {
                        DuoStatCard(title: "ACCURACY", value: accuracyText, kind: .primary)
                            .scaleEffect(showAccuracy ? 1 : 0.72)
                            .opacity(showAccuracy ? 1 : 0)
                        DuoStatCard(title: "TIME", value: timeText, kind: .secondary)
                            .scaleEffect(showTime ? 1 : 0.72)
                            .opacity(showTime ? 1 : 0)
                    }

                    if !summary.missedItems.isEmpty {
                        missedReview
                    }
                }
                .padding(.horizontal, DuoTheme.margin)
                .padding(.top, 28)
                .padding(.bottom, 20)
            }

            VStack(spacing: 12) {
                Button("Done") {
                    model.sessionSummary = nil
                    Task { await model.refreshDecks() }
                }
                .buttonStyle(DuoButtonStyle(kind: .secondary))
                .accessibilityLabel("Done")

                Button("Practice again") {
                    Task { await practiceAgain() }
                }
                .buttonStyle(DuoButtonStyle(kind: .outline))
                .disabled(model.isStartingSession)
                .accessibilityLabel("Practice again")
            }
            .padding(.horizontal, DuoTheme.margin)
            .padding(.bottom, 16)
            .padding(.top, 8)
            .background(DuoTheme.snow)
        }
        .background(DuoTheme.snow.ignoresSafeArea())
        .onAppear(perform: animateStats)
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

    private var missedReview: some View {
        DuoCardSurface {
            VStack(alignment: .leading, spacing: 12) {
                Text("Review misses")
                    .duoFont(16, weight: .heavy)
                    .foregroundStyle(DuoTheme.eel)

                ForEach(summary.missedItems) { item in
                    Button {
                        if expanded.contains(item.id) {
                            expanded.remove(item.id)
                        } else {
                            expanded.insert(item.id)
                        }
                    } label: {
                        VStack(alignment: .leading, spacing: 6) {
                            Text(item.prompt)
                                .duoFont(15, weight: .bold)
                                .foregroundStyle(DuoTheme.eel)
                                .multilineTextAlignment(.leading)
                            if expanded.contains(item.id) {
                                Text(item.explanation)
                                    .duoFont(14, weight: .medium)
                                    .foregroundStyle(DuoTheme.wolf)
                                    .multilineTextAlignment(.leading)
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(12)
                        .background(DuoTheme.polar)
                        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(item.prompt)
                }
            }
            .padding(16)
        }
    }

    private var accuracyText: String {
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

    private func practiceAgain() async {
        if summary.missedItems.isEmpty {
            await model.startSession()
        } else {
            await model.startSession(retryMissedFromSessionId: summary.sessionId)
        }
    }
}

#Preview("Summary") {
    SessionSummaryView(
        summary: SessionCompleteResponse(
            sessionId: "preview-session",
            totalCards: 5,
            correctCount: 4,
            elapsedSeconds: 48,
            missedItems: [
                MissedItem(
                    cardId: "mcq-1",
                    prompt: "What does a loss function measure?",
                    explanation: "A loss function measures model error."
                )
            ]
        )
    )
    .environment(AppModel())
}
