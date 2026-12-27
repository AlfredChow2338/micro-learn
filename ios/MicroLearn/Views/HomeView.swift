import SwiftUI

struct HomeView: View {
    @Environment(AppModel.self) private var model
    @EnvironmentObject private var auth: AuthManager

    var body: some View {
        @Bindable var model = model
        NavigationStack {
            VStack(spacing: 0) {
                topBar
                ScrollView {
                    VStack(alignment: .leading, spacing: 16) {
                        unitBanner
                        if !model.weaknesses.isEmpty {
                            weaknessesBanner
                        }
                        if let error = model.homeError {
                            errorBanner(error)
                        }
                        deckSection
                    }
                    .padding(.horizontal, DuoTheme.margin)
                    .padding(.top, 16)
                    .padding(.bottom, 20)
                }

                Button(model.isStartingSession ? "Starting" : "Start 60s Session") {
                    Task { await model.startSession() }
                }
                .buttonStyle(DuoButtonStyle(kind: .primary))
                .disabled(!model.hasReadyDeck || model.isStartingSession)
                .padding(.horizontal, DuoTheme.margin)
                .padding(.top, 8)
                .padding(.bottom, 16)
                .accessibilityLabel("Start 60 second session")
            }
            .background(DuoTheme.snow.ignoresSafeArea())
            .toolbar(.hidden, for: .navigationBar)
            .sheet(isPresented: $model.showAPIOverride) {
                APIOverrideSheet()
                    .environment(model)
                    .environmentObject(auth)
            }
            .sheet(isPresented: $model.showUpload) {
                UploadSheetView()
                    .environment(model)
            }
            .navigationDestination(isPresented: $model.showWeaknesses) {
                WeaknessesView()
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
                .duoFont(28, weight: .heavy)
                .foregroundStyle(DuoTheme.featherGreen)
            Spacer()
            Button {
                Haptics.tap()
                model.apiBaseURLDraft = model.api.baseURL.absoluteString
                model.showAPIOverride = true
            } label: {
                Image(systemName: "gearshape.fill")
                    .font(.system(size: 18, weight: .bold, design: .rounded))
                    .foregroundStyle(DuoTheme.wolf)
                    .frame(width: 44, height: 44)
                    .background(DuoTheme.polar)
                    .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                    .overlay {
                        RoundedRectangle(cornerRadius: 12, style: .continuous)
                            .stroke(DuoTheme.swan, lineWidth: 2)
                    }
            }
            .accessibilityLabel("Override API base URL")
        }
        .padding(.horizontal, DuoTheme.margin)
        .padding(.top, 8)
        .padding(.bottom, 10)
        .background(DuoTheme.snow)
        .overlay(alignment: .bottom) {
            Rectangle()
                .fill(DuoTheme.swan)
                .frame(height: 2)
        }
    }

    private var unitBanner: some View {
        HStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 6) {
                Text("Your decks")
                    .duoFont(13, weight: .heavy)
                    .tracking(0.6)
                    .textCase(.uppercase)
                    .foregroundStyle(DuoTheme.featherGreenSoft)
                Text(bannerSummary)
                    .duoFont(20, weight: .heavy)
                    .foregroundStyle(DuoTheme.snow)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 16)
            .frame(maxWidth: .infinity, alignment: .leading)

            Rectangle()
                .fill(DuoTheme.featherGreenLip)
                .frame(width: 2)
                .padding(.vertical, 14)

            Button {
                Haptics.tap()
                model.showUpload = true
            } label: {
                Image(systemName: "plus")
                    .font(.system(size: 22, weight: .heavy, design: .rounded))
                    .foregroundStyle(DuoTheme.snow)
                    .frame(width: 64, height: 72)
            }
            .accessibilityLabel("Add material")
        }
        .background {
            ZStack(alignment: .bottom) {
                RoundedRectangle(cornerRadius: 16, style: .continuous)
                    .fill(DuoTheme.featherGreenLip)
                RoundedRectangle(cornerRadius: 16, style: .continuous)
                    .fill(DuoTheme.featherGreen)
                    .padding(.bottom, 4)
            }
        }
        .padding(.bottom, 4)
    }

    private var weaknessesBanner: some View {
        Button {
            Haptics.tap()
            model.showWeaknesses = true
        } label: {
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 6) {
                    Text("Weaknesses to review")
                        .duoFont(13, weight: .heavy)
                        .tracking(0.6)
                        .textCase(.uppercase)
                        .foregroundStyle(DuoTheme.snow)
                    Text(weaknessSummary)
                        .duoFont(18, weight: .heavy)
                        .foregroundStyle(DuoTheme.snow)
                }
                Spacer()
                Image(systemName: "chevron.right")
                    .font(.system(size: 18, weight: .heavy, design: .rounded))
                    .foregroundStyle(DuoTheme.snow)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 16)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .buttonStyle(DuoWeaknessBannerStyle())
        .accessibilityLabel(weaknessSummary)
    }

    private var weaknessSummary: String {
        let count = model.weaknesses.count
        let noun = count == 1 ? "weak concept" : "weak concepts"
        return "\(count) \(noun) to revise"
    }

    private var bannerSummary: String {
        let deckCount = model.decks.count
        let cardCount = model.decks.reduce(0) { $0 + $1.cardCount }
        let deckWord = deckCount == 1 ? "deck" : "decks"
        let cardWord = cardCount == 1 ? "card" : "cards"
        return "\(deckCount) \(deckWord) · \(cardCount) \(cardWord)"
    }

    private var deckSection: some View {
        VStack(alignment: .leading, spacing: 12) {
            if model.isLoadingDecks && model.decks.isEmpty {
                DuoCardSurface {
                    HStack(spacing: 12) {
                        ProgressView()
                            .tint(DuoTheme.featherGreen)
                        Text("Loading decks…")
                            .duoFont(17, weight: .medium)
                            .foregroundStyle(DuoTheme.wolf)
                        Spacer()
                    }
                    .padding(16)
                }
            } else if model.decks.isEmpty {
                emptyState
            } else {
                LazyVStack(spacing: 12) {
                    ForEach(Array(model.decks.enumerated()), id: \.element.id) { index, deck in
                        deckRow(deck, accentIndex: index)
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
                    .duoFont(20, weight: .heavy)
                    .foregroundStyle(DuoTheme.eel)
                Text("Tap + to upload notes and build your first 60-second session.")
                    .duoFont(17, weight: .medium)
                    .foregroundStyle(DuoTheme.wolf)
                    .multilineTextAlignment(.center)
            }
            .frame(maxWidth: .infinity)
            .padding(24)
        }
    }

    private func deckRow(_ deck: Deck, accentIndex: Int) -> some View {
        Button {
            guard deck.status == .ready, deck.cardCount > 0 else { return }
            Task { await model.startSession(deckId: deck.id) }
        } label: {
            HStack(spacing: 12) {
                DuoIconBadge(
                    systemName: iconName(for: deck.sourceType),
                    fill: accentFill(accentIndex),
                    lip: accentLip(accentIndex),
                    size: 40
                )
                VStack(alignment: .leading, spacing: 4) {
                    Text(deck.title)
                        .duoFont(17, weight: .heavy)
                        .foregroundStyle(DuoTheme.eel)
                        .multilineTextAlignment(.leading)
                    Text("\(deck.cardCount) cards")
                        .duoFont(13, weight: .semibold)
                        .foregroundStyle(DuoTheme.wolf)
                }
                Spacer(minLength: 8)
                Text(statusLabel(deck))
                    .duoFont(12, weight: .heavy)
                    .foregroundStyle(statusColor(deck))
            }
            .padding(.horizontal, 14)
            .frame(maxWidth: .infinity, minHeight: 62, alignment: .leading)
        }
        .buttonStyle(DuoDeckRowStyle())
        .disabled(deck.status != .ready || deck.cardCount == 0 || model.isStartingSession)
        .accessibilityLabel("\(deck.title), \(statusLabel(deck)), \(deck.cardCount) cards")
        .overlay(alignment: .bottomLeading) {
            if deck.status == .failed, let message = deck.errorMessage, !message.isEmpty {
                Text(message)
                    .duoFont(12, weight: .medium)
                    .foregroundStyle(DuoTheme.cardinalRedText)
                    .padding(.horizontal, 14)
                    .offset(y: 18)
            }
        }
        .padding(.bottom, deck.status == .failed ? 16 : 0)
    }

    private func errorBanner(_ message: String) -> some View {
        Text(message)
            .duoFont(14, weight: .semibold)
            .foregroundStyle(DuoTheme.cardinalRedText)
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(DuoTheme.cardinalRedSoft)
            .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
    }

    private func iconName(for source: SourceType) -> String {
        switch source {
        case .pdf: return "doc.richtext.fill"
        case .txt: return "doc.text.fill"
        case .png: return "photo.fill"
        }
    }

    private func accentFill(_ index: Int) -> Color {
        [DuoTheme.featherGreen, DuoTheme.macawBlue, DuoTheme.beeGold, DuoTheme.beetlePurple][index % 4]
    }

    private func accentLip(_ index: Int) -> Color {
        [DuoTheme.featherGreenLip, DuoTheme.macawBlueLip, DuoTheme.beeGoldLip, DuoTheme.beetlePurpleLip][index % 4]
    }

    private func statusLabel(_ deck: Deck) -> String {
        switch deck.status {
        case .ready: return "READY"
        case .processing: return "GENERATING…"
        case .failed: return "FAILED"
        }
    }

    private func statusColor(_ deck: Deck) -> Color {
        switch deck.status {
        case .ready: return DuoTheme.featherGreenText
        case .processing: return DuoTheme.macawBlue
        case .failed: return DuoTheme.cardinalRedText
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

private struct DuoWeaknessBannerStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        let pressed = configuration.isPressed
        ZStack(alignment: .top) {
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .fill(DuoTheme.foxOrangeLip)
            configuration.label
                .background {
                    RoundedRectangle(cornerRadius: 16, style: .continuous)
                        .fill(DuoTheme.foxOrange)
                }
                .offset(y: pressed ? 4 : 0)
        }
        .padding(.bottom, 4)
    }
}

private struct DuoDeckRowStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        let pressed = configuration.isPressed
        ZStack(alignment: .top) {
            RoundedRectangle(cornerRadius: 13, style: .continuous)
                .fill(DuoTheme.swan)
            configuration.label
                .background {
                    RoundedRectangle(cornerRadius: 13, style: .continuous)
                        .fill(DuoTheme.snow)
                        .overlay {
                            RoundedRectangle(cornerRadius: 13, style: .continuous)
                                .stroke(DuoTheme.swan, lineWidth: 2)
                        }
                }
                .offset(y: pressed ? 3 : 0)
        }
        .padding(.bottom, 3)
    }
}

private struct APIOverrideSheet: View {
    @Environment(AppModel.self) private var model
    @EnvironmentObject private var auth: AuthManager
    @Environment(\.dismiss) private var dismiss
    @State private var confirmDelete = false

    var body: some View {
        @Bindable var model = model
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    Text("Account")
                        .duoFont(26, weight: .heavy)
                        .foregroundStyle(DuoTheme.eel)

                    if let user = auth.currentUser {
                        DuoCardSurface {
                            VStack(alignment: .leading, spacing: 8) {
                                Text(user.title)
                                    .duoFont(20, weight: .heavy)
                                    .foregroundStyle(DuoTheme.eel)
                                if let email = user.email, !email.isEmpty, email != user.title {
                                    Text(email)
                                        .duoFont(15, weight: .medium)
                                        .foregroundStyle(DuoTheme.wolf)
                                }
                                DuoPill(
                                    text: user.provider.pillLabel,
                                    fill: DuoTheme.macawBlueFill,
                                    foreground: DuoTheme.macawBlue,
                                    border: DuoTheme.macawBlue
                                )
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(16)
                        }
                    }

                    Text("API base URL")
                        .duoFont(20, weight: .heavy)
                        .foregroundStyle(DuoTheme.eel)
                    Text("Used for TestFlight. Leave blank to fall back to Info.plist.")
                        .duoFont(17, weight: .medium)
                        .foregroundStyle(DuoTheme.wolf)

                    DuoTextField(
                        placeholder: "https://micro-learn-l9pa.onrender.com",
                        text: $model.apiBaseURLDraft,
                        keyboard: .URL
                    )
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()

                    if auth.currentUser?.provider == .guest {
                        Text("Keep your decks")
                            .duoFont(20, weight: .heavy)
                            .foregroundStyle(DuoTheme.eel)
                        Text("Sign in with Apple or Google to save this guest progress to your account.")
                            .duoFont(17, weight: .medium)
                            .foregroundStyle(DuoTheme.wolf)
                        Button("Continue with Apple") {
                            Task {
                                await auth.signInWithApple()
                                await model.refreshDecks()
                                if auth.currentUser?.provider != .guest {
                                    dismiss()
                                }
                            }
                        }
                        .buttonStyle(DuoButtonStyle(kind: .primary))
                        .disabled(auth.isBusy)
                        Button("Continue with Google") {
                            Task {
                                await auth.signInWithGoogle()
                                await model.refreshDecks()
                                if auth.currentUser?.provider != .guest {
                                    dismiss()
                                }
                            }
                        }
                        .buttonStyle(DuoButtonStyle(kind: .outline))
                        .disabled(auth.isBusy)
                    }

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
                    .buttonStyle(DuoButtonStyle(kind: .outline))

                    Button("Sign out") {
                        auth.signOut()
                        dismiss()
                    }
                    .buttonStyle(DuoButtonStyle(kind: .danger))
                    .accessibilityLabel("Sign out")

                    Button("Delete account") {
                        confirmDelete = true
                    }
                    .duoFont(16, weight: .heavy)
                    .foregroundStyle(DuoTheme.cardinalRedText)
                    .frame(maxWidth: .infinity)
                    .padding(.top, 4)
                    .accessibilityLabel("Delete account")
                }
                .padding(DuoTheme.margin)
            }
            .background(DuoTheme.snow.ignoresSafeArea())
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close") { dismiss() }
                        .duoFont(16, weight: .bold)
                        .foregroundStyle(DuoTheme.macawBlue)
                }
            }
            .alert("Delete account?", isPresented: $confirmDelete) {
                Button("Delete", role: .destructive) {
                    Task {
                        await auth.deleteAccount()
                        dismiss()
                    }
                }
                Button("Cancel", role: .cancel) {}
            } message: {
                Text("This permanently deletes your decks, sessions, and weaknesses.")
            }
        }
        .presentationDetents([.medium, .large])
        .presentationDragIndicator(.visible)
    }
}

#Preview("Home") {
    HomeView()
        .environment(AppModel())
        .environmentObject(AuthManager())
}
