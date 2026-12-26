import SwiftUI

struct HomeView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        @Bindable var model = model
        NavigationStack {
            ThumbZoneLayout {
                VStack(alignment: .leading, spacing: Theme.space(2)) {
                    dueSummary
                    deckList
                }
                .padding(.horizontal, Theme.margin)
                .padding(.top, Theme.space(2))
            } bottom: {
                HStack(spacing: Theme.space(1.5)) {
                    Button {
                        Haptics.tap()
                        Task { await model.startSession() }
                    } label: {
                        Text(model.isStartingSession ? "Starting…" : "Start 60s Session")
                    }
                    .buttonStyle(PrimaryButtonStyle())
                    .disabled(!model.hasReadyDeck || model.isStartingSession)

                    Button {
                        Haptics.tap()
                        model.showUpload = true
                    } label: {
                        Image(systemName: "plus")
                            .font(.title2.weight(.semibold))
                            .frame(width: Theme.minTarget, height: Theme.minTarget)
                    }
                    .buttonStyle(PrimaryButtonStyle(filled: false))
                    .accessibilityLabel("Upload material")
                }
                .padding(.horizontal, Theme.margin)
                .padding(.bottom, Theme.space(2))
            }
            .background(Color(.systemBackground))
            .navigationTitle("Micro-learn")
            .navigationBarTitleDisplayMode(.large)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("API") {
                        model.apiBaseURLDraft = model.api.baseURL.absoluteString
                        model.showAPIOverride = true
                    }
                    .accessibilityLabel("Override API base URL")
                }
            }
            .alert("API base URL", isPresented: $model.showAPIOverride) {
                TextField("https://micro-learn-l9pa.onrender.com", text: $model.apiBaseURLDraft)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                Button("Save") {
                    model.applyAPIBaseURLOverride()
                    Task { await model.refreshDecks() }
                }
                Button("Reset") {
                    model.apiBaseURLDraft = ""
                    model.applyAPIBaseURLOverride()
                    Task { await model.refreshDecks() }
                }
                Button("Cancel", role: .cancel) {}
            } message: {
                Text("Used for TestFlight. Leave blank to fall back to Info.plist.")
            }
            .sheet(isPresented: $model.showUpload) {
                UploadSheetView()
                    .environment(model)
            }
            .fullScreenCover(isPresented: Binding(
                get: { model.activeSession != nil || model.sessionSummary != nil },
                set: { if !$0 { model.closeSession() } }
            )) {
                if let session = model.activeSession {
                    SessionView(session: session)
                        .environment(model)
                        .id(session.sessionId)
                } else if let summary = model.sessionSummary {
                    SessionSummaryView(summary: summary)
                        .environment(model)
                }
            }
            .task {
                await model.refreshDecks()
                await pollWhileProcessing()
            }
            .refreshable {
                await model.refreshDecks()
            }
        }
    }

    private var dueSummary: some View {
        VStack(alignment: .leading, spacing: Theme.space(1)) {
            Text("Due now")
                .font(.subheadline)
                .foregroundStyle(.secondary)
            Text("\(model.dueCount) cards")
                .font(.largeTitle.weight(.semibold))
            Text("Short revision for spare moments.")
                .font(.body)
                .foregroundStyle(.secondary)
            if let error = model.homeError {
                Text(error)
                    .font(.footnote)
                    .foregroundStyle(.red)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(Theme.space(2))
        .background(Color(.secondarySystemBackground))
        .clipShape(RoundedRectangle(cornerRadius: Theme.corner, style: .continuous))
    }

    private var deckList: some View {
        VStack(alignment: .leading, spacing: Theme.space(1)) {
            Text("Decks")
                .font(.headline)
            if model.decks.isEmpty && !model.isLoadingDecks {
                Text("Upload notes to build your first deck.")
                    .font(.body)
                    .foregroundStyle(.secondary)
                    .padding(.vertical, Theme.space(1))
            } else {
                ScrollView {
                    LazyVStack(spacing: Theme.space(1)) {
                        ForEach(model.decks) { deck in
                            deckRow(deck)
                        }
                    }
                }
            }
        }
    }

    private func deckRow(_ deck: Deck) -> some View {
        HStack {
            VStack(alignment: .leading, spacing: 4) {
                Text(deck.title)
                    .font(.body.weight(.semibold))
                Text("\(deck.cardCount) cards")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
            }
            Spacer()
            Text(statusLabel(deck))
                .font(.subheadline.weight(.medium))
                .foregroundStyle(deck.status == .failed ? Color.red : Color.secondary)
        }
        .padding(Theme.space(1.5))
        .background(Color(.secondarySystemBackground))
        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
        .contentShape(Rectangle())
        .onTapGesture {
            guard deck.status == .ready else { return }
            Task { await model.startSession(deckId: deck.id) }
        }
    }

    private func statusLabel(_ deck: Deck) -> String {
        switch deck.status {
        case .ready: return "Ready"
        case .processing: return "Generating..."
        case .failed: return "Failed"
        }
    }

    private func pollWhileProcessing() async {
        while !Task.isCancelled {
            if model.hasProcessingDeck {
                await model.refreshDecks()
            }
            try? await Task.sleep(for: .seconds(1.2))
        }
    }
}
