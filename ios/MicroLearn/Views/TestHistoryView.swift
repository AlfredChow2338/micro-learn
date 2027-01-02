import SwiftUI

struct TestHistoryView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                LazyVStack(spacing: 12) {
                    if model.historySessions.isEmpty {
                        DuoCardSurface {
                            Text("Completed rounds will show up here.")
                                .duoFont(16, weight: .semibold)
                                .foregroundStyle(DuoTheme.wolf)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .padding(16)
                        }
                    } else {
                        ForEach(model.historySessions) { session in
                            NavigationLink {
                                SessionReviewView(sessionId: session.sessionId, preview: session)
                                    .environment(model)
                            } label: {
                                historyRow(session)
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("history.row.\(session.id)")
                            .onAppear {
                                if session.id == model.historySessions.last?.id {
                                    Task { await model.loadMoreHistory() }
                                }
                            }
                        }
                    }
                }
                .padding(DuoTheme.margin)
            }
            .background(DuoTheme.snow.ignoresSafeArea())
            .navigationTitle("Test history")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close") { dismiss() }
                        .duoFont(16, weight: .bold)
                        .foregroundStyle(DuoTheme.macawBlue)
                }
            }
            .accessibilityIdentifier("history.list")
            .background(DuoTheme.snow)
            .task {
                model.historyOffset = 0
                model.historySessions = []
                await model.refreshHistory()
            }
        }
    }

    private func historyRow(_ session: SessionHistoryItem) -> some View {
        HStack(spacing: 12) {
            DuoPill(
                text: "\(session.accuracyPct)%",
                fill: session.accuracyPct >= 80 ? DuoTheme.featherGreenSoft : DuoTheme.foxOrangeSoft,
                foreground: session.accuracyPct >= 80 ? DuoTheme.featherGreenText : DuoTheme.cardinalRedText,
                border: session.accuracyPct >= 80 ? DuoTheme.featherGreen : DuoTheme.foxOrange
            )
            VStack(alignment: .leading, spacing: 4) {
                Text(session.deckTitle)
                    .duoFont(16, weight: .heavy)
                    .foregroundStyle(DuoTheme.eel)
                    .multilineTextAlignment(.leading)
                Text("\(session.correctCount)/\(session.totalCards) correct · \(RelativeTimestamp.label(for: session.completedAt ?? session.startedAt))")
                    .duoFont(13, weight: .semibold)
                    .foregroundStyle(DuoTheme.wolf)
            }
            Spacer()
            Image(systemName: "chevron.right")
                .font(.system(size: 14, weight: .heavy, design: .rounded))
                .foregroundStyle(DuoTheme.hare)
        }
        .padding(14)
        .background(DuoTheme.snow)
        .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .stroke(DuoTheme.swan, lineWidth: 2)
        }
    }
}
