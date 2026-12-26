import SwiftUI

struct HomeView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        @Bindable var model = model
        NavigationStack {
            VStack(spacing: 0) {
                topBar
                ScrollView {
                    VStack(alignment: .leading, spacing: 20) {
                        addMaterialButton
                        if let error = model.homeError {
                            errorBanner(error)
                        }
                        deckSection
                    }
                    .padding(.horizontal, DuoTheme.margin)
                    .padding(.top, 12)
                    .padding(.bottom, 28)
                }
            }
            .background(DuoTheme.background.ignoresSafeArea())
            .toolbar(.hidden, for: .navigationBar)
            .sheet(isPresented: $model.showAPIOverride) {
                APIOverrideSheet()
                    .environment(model)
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

    private var topBar: some View {
        HStack(alignment: .center) {
            Text("MicroLearn")
                .font(DuoTheme.rounded(28, weight: .heavy))
                .foregroundStyle(DuoTheme.featherGreen)
            Spacer()
            Button {
                Haptics.tap()
                model.apiBaseURLDraft = model.api.baseURL.absoluteString
                model.showAPIOverride = true
            } label: {
                Image(systemName: "gearshape.fill")
                    .font(.system(size: 18, weight: .bold, design: .rounded))
                    .foregroundStyle(DuoTheme.secondaryText)
                    .frame(width: 44, height: 44)
                    .background(DuoTheme.cardSurface)
                    .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                    .overlay {
                        RoundedRectangle(cornerRadius: 12, style: .continuous)
                            .stroke(DuoTheme.borderGray, lineWidth: 2)
                    }
            }
            .accessibilityLabel("Override API base URL")
        }
        .padding(.horizontal, DuoTheme.margin)
        .padding(.top, 8)
        .padding(.bottom, 10)
        .background(DuoTheme.background)
        .overlay(alignment: .bottom) {
            Rectangle()
                .fill(DuoTheme.borderGray)
                .frame(height: 2)
        }
    }

    private var addMaterialButton: some View {
        Button("Add Material") {
            model.showUpload = true
        }
        .buttonStyle(DuoButtonStyle(kind: .primary))
        .accessibilityLabel("Add Material")
    }

    private var deckSection: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("Your decks")
                    .font(DuoTheme.titleFont)
                    .foregroundStyle(DuoTheme.eelInk)
                Spacer()
                if model.dueCount > 0 {
                    DuoPill(
                        text: "\(model.dueCount) due",
                        fill: DuoTheme.featherGreenSoft,
                        foreground: DuoTheme.featherGreenLip,
                        border: DuoTheme.featherGreen
                    )
                }
            }

            if model.isLoadingDecks && model.decks.isEmpty {
                DuoCardSurface {
                    HStack(spacing: 12) {
                        ProgressView()
                            .tint(DuoTheme.featherGreen)
                        Text("Loading decks…")
                            .font(DuoTheme.bodyFont)
                            .foregroundStyle(DuoTheme.secondaryText)
                        Spacer()
                    }
                    .padding(16)
                }
            } else if model.decks.isEmpty {
                emptyState
            } else {
                LazyVStack(spacing: 14) {
                    ForEach(model.decks) { deck in
                        deckCard(deck)
                    }
                }
            }
        }
    }

    private var emptyState: some View {
        DuoCardSurface {
            VStack(spacing: 12) {
                DuoIconBadge(systemName: "books.vertical.fill", fill: DuoTheme.beeGold, lip: DuoTheme.beeGoldLip)
                Text("No decks yet")
                    .font(DuoTheme.titleFont)
                    .foregroundStyle(DuoTheme.eelInk)
                Text("Upload notes and MicroLearn will turn them into a short revision session.")
                    .font(DuoTheme.bodyFont)
                    .foregroundStyle(DuoTheme.secondaryText)
                    .multilineTextAlignment(.center)
            }
            .frame(maxWidth: .infinity)
            .padding(24)
        }
    }

    private func deckCard(_ deck: Deck) -> some View {
        DuoCardSurface {
            VStack(alignment: .leading, spacing: 14) {
                HStack(alignment: .top, spacing: 12) {
                    DuoIconBadge(
                        systemName: iconName(for: deck.sourceType),
                        fill: iconFill(for: deck),
                        lip: iconLip(for: deck)
                    )
                    VStack(alignment: .leading, spacing: 8) {
                        Text(deck.title)
                            .font(DuoTheme.rounded(18, weight: .heavy))
                            .foregroundStyle(DuoTheme.eelInk)
                            .multilineTextAlignment(.leading)
                        HStack(spacing: 8) {
                            DuoPill(text: "\(deck.cardCount) cards")
                            statusPill(deck)
                        }
                    }
                    Spacer(minLength: 0)
                }

                if deck.status == .failed, let message = deck.errorMessage, !message.isEmpty {
                    Text(message)
                        .font(DuoTheme.rounded(14, weight: .medium))
                        .foregroundStyle(DuoTheme.cardinalRedLip)
                }

                if deck.status == .processing {
                    DuoProgressBar(progress: 0.45)
                    Text("Building cards from your notes…")
                        .font(DuoTheme.rounded(14, weight: .semibold))
                        .foregroundStyle(DuoTheme.secondaryText)
                }

                Button(deck.status == .ready ? "Start 60s" : statusLabel(deck)) {
                    Task { await model.startSession(deckId: deck.id) }
                }
                .buttonStyle(DuoButtonStyle(kind: .primary))
                .disabled(deck.status != .ready || deck.cardCount == 0 || model.isStartingSession)
            }
            .padding(16)
        }
    }

    private func statusPill(_ deck: Deck) -> some View {
        switch deck.status {
        case .ready:
            return DuoPill(
                text: "Ready",
                fill: DuoTheme.featherGreenSoft,
                foreground: DuoTheme.featherGreenLip,
                border: DuoTheme.featherGreen
            )
        case .processing:
            return DuoPill(
                text: "Generating",
                fill: DuoTheme.macawBlueFill,
                foreground: DuoTheme.macawBlueLip,
                border: DuoTheme.macawBlueBorder
            )
        case .failed:
            return DuoPill(
                text: "Failed",
                fill: DuoTheme.cardinalRedSoft,
                foreground: DuoTheme.cardinalRedLip,
                border: DuoTheme.cardinalRed
            )
        }
    }

    private func errorBanner(_ message: String) -> some View {
        Text(message)
            .font(DuoTheme.rounded(14, weight: .semibold))
            .foregroundStyle(DuoTheme.cardinalRedLip)
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(DuoTheme.cardinalRedSoft)
            .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
    }

    private func iconName(for source: SourceType) -> String {
        switch source {
        case .pdf: return "doc.richtext.fill"
        case .txt: return "doc.text.fill"
        case .png: return "photo.fill"
        }
    }

    private func iconFill(for deck: Deck) -> Color {
        switch deck.status {
        case .ready: return DuoTheme.featherGreen
        case .processing: return DuoTheme.macawBlue
        case .failed: return DuoTheme.cardinalRed
        }
    }

    private func iconLip(for deck: Deck) -> Color {
        switch deck.status {
        case .ready: return DuoTheme.featherGreenLip
        case .processing: return DuoTheme.macawBlueLip
        case .failed: return DuoTheme.cardinalRedLip
        }
    }

    private func statusLabel(_ deck: Deck) -> String {
        switch deck.status {
        case .ready: return "Start 60s"
        case .processing: return "Generating"
        case .failed: return "Unavailable"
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

private struct APIOverrideSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        @Bindable var model = model
        NavigationStack {
            VStack(alignment: .leading, spacing: 16) {
                Text("API base URL")
                    .font(DuoTheme.headingFont)
                    .foregroundStyle(DuoTheme.eelInk)
                Text("Used for TestFlight. Leave blank to fall back to Info.plist.")
                    .font(DuoTheme.bodyFont)
                    .foregroundStyle(DuoTheme.secondaryText)

                DuoTextField(
                    placeholder: "https://micro-learn-l9pa.onrender.com",
                    text: $model.apiBaseURLDraft,
                    keyboard: .URL
                )
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()

                Button("Save") {
                    model.applyAPIBaseURLOverride()
                    Task { await model.refreshDecks() }
                    dismiss()
                }
                .buttonStyle(DuoButtonStyle(kind: .primary))

                Button("Reset") {
                    model.apiBaseURLDraft = ""
                    model.applyAPIBaseURLOverride()
                    Task { await model.refreshDecks() }
                    dismiss()
                }
                .buttonStyle(DuoButtonStyle(kind: .secondary))

                Spacer()
            }
            .padding(DuoTheme.margin)
            .background(DuoTheme.background.ignoresSafeArea())
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close") { dismiss() }
                        .font(DuoTheme.rounded(16, weight: .bold))
                        .foregroundStyle(DuoTheme.macawBlue)
                }
            }
        }
        .presentationDetents([.medium, .large])
        .presentationDragIndicator(.visible)
    }
}
