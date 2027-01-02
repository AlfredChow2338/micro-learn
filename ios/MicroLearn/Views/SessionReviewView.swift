import SwiftUI

struct SessionReviewView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    let sessionId: String
    var preview: SessionHistoryItem?

    @State private var detail: SessionDetailResponse?
    @State private var errorMessage: String?
    @State private var isLoading = true

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    header
                    if let errorMessage {
                        Text(errorMessage)
                            .duoFont(14, weight: .semibold)
                            .foregroundStyle(DuoTheme.cardinalRedText)
                    }
                    if let detail {
                        ForEach(detail.items) { item in
                            reviewCard(item)
                        }
                    } else if isLoading {
                        ProgressView()
                            .tint(DuoTheme.featherGreen)
                            .frame(maxWidth: .infinity)
                            .padding(.top, 24)
                    }
                }
                .padding(DuoTheme.margin)
            }

            VStack(spacing: 12) {
                if missedCount > 0 {
                    Button("Retry missed cards") {
                        Task { await retryMissed() }
                    }
                    .buttonStyle(DuoButtonStyle(kind: .fox))
                    .disabled(model.isStartingSession)
                    .accessibilityIdentifier("review.retryMissedButton")
                    .accessibilityLabel("Retry missed cards")
                }
                Button("Drill again") {
                    Task { await drillAgain() }
                }
                .buttonStyle(DuoButtonStyle(kind: .primary))
                .disabled(model.isStartingSession)
                .accessibilityIdentifier("review.drillAgainButton")
                .accessibilityLabel("Drill again")
            }
            .padding(.horizontal, DuoTheme.margin)
            .padding(.bottom, 16)
            .padding(.top, 8)
            .background(DuoTheme.snow)
        }
        .background(DuoTheme.snow.ignoresSafeArea())
        .navigationTitle("Review")
        .navigationBarTitleDisplayMode(.inline)
        .task { await load() }
    }

    private var missedCount: Int {
        if let detail {
            return detail.items.filter { $0.isCorrect == false }.count
        }
        guard let preview else { return 0 }
        return max(preview.totalCards - preview.correctCount, 0)
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(detail?.deckTitle ?? preview?.deckTitle ?? "Round review")
                .duoFont(24, weight: .heavy)
                .foregroundStyle(DuoTheme.eel)
            HStack(spacing: 8) {
                DuoPill(
                    text: "\(detail?.accuracyPct ?? preview?.accuracyPct ?? 0)%",
                    fill: DuoTheme.beeGoldSoft,
                    foreground: DuoTheme.eel,
                    border: DuoTheme.beeGold
                )
                Text("\(detail?.correctCount ?? preview?.correctCount ?? 0)/\(detail?.totalCards ?? preview?.totalCards ?? 0) correct")
                    .duoFont(14, weight: .semibold)
                    .foregroundStyle(DuoTheme.wolf)
            }
        }
    }

    private func reviewCard(_ item: SessionReviewItem) -> some View {
        DuoCardSurface {
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Text(item.topic)
                        .duoFont(12, weight: .heavy)
                        .tracking(0.6)
                        .textCase(.uppercase)
                        .foregroundStyle(DuoTheme.macawBlue)
                    Spacer()
                    if item.guessed {
                        DuoPill(
                            text: "GUESSED",
                            fill: DuoTheme.beeGoldSoft,
                            foreground: DuoTheme.eel,
                            border: DuoTheme.beeGold
                        )
                    }
                }
                Text(item.prompt)
                    .duoFont(16, weight: .bold)
                    .foregroundStyle(DuoTheme.eel)
                if let submitted = item.submittedAnswer, !submitted.isEmpty {
                    Text("Your answer: \(submitted)")
                        .duoFont(14, weight: .semibold)
                        .foregroundStyle(item.isCorrect == true ? DuoTheme.featherGreenText : DuoTheme.cardinalRedText)
                }
                Text("Correct answer: \(item.correctAnswer)")
                    .duoFont(14, weight: .semibold)
                    .foregroundStyle(DuoTheme.featherGreenText)
                Text(item.explanation)
                    .duoFont(14, weight: .medium)
                    .foregroundStyle(DuoTheme.wolf)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(14)
        }
    }

    private func load() async {
        isLoading = true
        defer { isLoading = false }
        do {
            detail = try await model.api.fetchSession(sessionId: sessionId)
            errorMessage = nil
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func retryMissed() async {
        model.showHistory = false
        dismiss()
        await model.startSession(retryMissedFromSessionId: sessionId)
    }

    private func drillAgain() async {
        model.showHistory = false
        dismiss()
        if let deckId = detail?.deckId ?? preview?.deckId, !deckId.isEmpty {
            await model.startSession(deckId: deckId)
            return
        }
        await model.startDailyMix()
    }
}
