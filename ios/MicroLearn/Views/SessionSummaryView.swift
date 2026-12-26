import SwiftUI

struct SessionSummaryView: View {
    @Environment(AppModel.self) private var model
    let summary: SessionCompleteResponse

    @State private var expanded: Set<String> = []

    var body: some View {
        ThumbZoneLayout {
            VStack(alignment: .leading, spacing: Theme.space(2)) {
                Text("\(summary.correctCount) / \(summary.totalCards) solid · \(Int(summary.elapsedSeconds.rounded()))s")
                    .font(.largeTitle.weight(.semibold))
                Text("Missed items")
                    .font(.headline)
                    .padding(.top, Theme.space(1))
                if summary.missedItems.isEmpty {
                    Text("Nothing to revisit from this session.")
                        .foregroundStyle(.secondary)
                } else {
                    ScrollView {
                        VStack(spacing: Theme.space(1)) {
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
                                            .font(.body.weight(.semibold))
                                            .foregroundStyle(.primary)
                                            .multilineTextAlignment(.leading)
                                        if expanded.contains(item.id) {
                                            Text(item.explanation)
                                                .font(.subheadline)
                                                .foregroundStyle(.secondary)
                                                .multilineTextAlignment(.leading)
                                        }
                                    }
                                    .frame(maxWidth: .infinity, alignment: .leading)
                                    .padding(Theme.space(1.5))
                                    .background(Color(.secondarySystemBackground))
                                    .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                                }
                            }
                        }
                    }
                }
            }
            .padding(.horizontal, Theme.margin)
            .padding(.top, Theme.space(3))
        } bottom: {
            VStack(spacing: Theme.space(1)) {
                Button("Review Missed") {
                    Task {
                        model.sessionSummary = nil
                        await model.startSession(retryMissedFromSessionId: summary.sessionId)
                    }
                }
                .buttonStyle(PrimaryButtonStyle())
                .disabled(summary.missedItems.isEmpty)

                Button("Done") {
                    model.sessionSummary = nil
                    Task { await model.refreshDecks() }
                }
                .buttonStyle(PrimaryButtonStyle(filled: false))
            }
            .padding(.horizontal, Theme.margin)
            .padding(.bottom, Theme.space(2))
        }
        .background(Color(.systemBackground))
    }
}
