import SwiftUI

struct SessionSummaryView: View {
    @Environment(AppModel.self) private var model
    let summary: SessionCompleteResponse

    @State private var expanded: Set<String> = []

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(spacing: 22) {
                    trophy
                    Text("Lesson complete!")
                        .font(DuoTheme.headingFont)
                        .foregroundStyle(DuoTheme.beeGoldLip)

                    HStack(spacing: 12) {
                        DuoStatCard(title: "ACCURACY", value: accuracyText, kind: .primary)
                        DuoStatCard(title: "TIME", value: timeText, kind: .secondary)
                    }

                    if !summary.missedItems.isEmpty {
                        missedReview
                    }
                }
                .padding(.horizontal, DuoTheme.margin)
                .padding(.top, 28)
                .padding(.bottom, 20)
            }

            VStack(spacing: 10) {
                Button("Done") {
                    model.sessionSummary = nil
                    Task { await model.refreshDecks() }
                }
                .buttonStyle(DuoButtonStyle(kind: .primary))

                Button("Practice again") {
                    Task { await practiceAgain() }
                }
                .buttonStyle(DuoButtonStyle(kind: .secondary))
                .disabled(model.isStartingSession)
            }
            .padding(.horizontal, DuoTheme.margin)
            .padding(.bottom, 16)
            .padding(.top, 8)
            .background(DuoTheme.background)
        }
        .background(DuoTheme.background.ignoresSafeArea())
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
    }

    private var missedReview: some View {
        DuoCardSurface {
            VStack(alignment: .leading, spacing: 12) {
                Text("Review misses")
                    .font(DuoTheme.rounded(16, weight: .heavy))
                    .foregroundStyle(DuoTheme.eelInk)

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
                                .font(DuoTheme.rounded(15, weight: .bold))
                                .foregroundStyle(DuoTheme.eelInk)
                                .multilineTextAlignment(.leading)
                            if expanded.contains(item.id) {
                                Text(item.explanation)
                                    .font(DuoTheme.rounded(14, weight: .medium))
                                    .foregroundStyle(DuoTheme.secondaryText)
                                    .multilineTextAlignment(.leading)
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(12)
                        .background(DuoTheme.cardSurface)
                        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                    }
                    .buttonStyle(.plain)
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

    private func practiceAgain() async {
        if summary.missedItems.isEmpty {
            await model.startSession()
        } else {
            await model.startSession(retryMissedFromSessionId: summary.sessionId)
        }
    }
}
