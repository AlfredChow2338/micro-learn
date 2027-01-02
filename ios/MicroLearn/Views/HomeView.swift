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
                        habitHeader
                        if model.resumeSnapshot != nil {
                            resumeBanner
                        }
                        unitBanner
                        uploadNotesCTA
                        if !model.recentSessions.isEmpty {
                            recentTestsSection
                        }
                        if auth.isGuest && model.showGuestSyncBanner {
                            guestSyncBanner
                        }
                        if let status = auth.connectionStatus {
                            connectionBanner(status)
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

                Button(model.isStartingSession ? "Starting" : "Start 60s Daily Mix") {
                    Task {
                        if model.decks.contains(where: { $0.status == .ready && $0.cardCount > 0 }) {
                            await auth.establishGuestSession()
                        }
                        await model.startDailyMix()
                    }
                }
                .buttonStyle(DuoButtonStyle(kind: .primary))
                .disabled(!model.hasReadyDeck || model.isStartingSession)
                .padding(.horizontal, DuoTheme.margin)
                .padding(.top, 8)
                .padding(.bottom, 16)
                .accessibilityIdentifier("home.dailyMixButton")
                .accessibilityLabel("Start 60 second daily mix")
            }
            .background(DuoTheme.snow.ignoresSafeArea())
            .overlay(alignment: .top) {
                if let toast = model.guestLinkToast {
                    guestLinkToastBanner(toast)
                        .padding(.top, 64)
                        .transition(.move(edge: .top).combined(with: .opacity))
                }
            }
            .toolbar(.hidden, for: .navigationBar)
            .sheet(isPresented: $model.showAPIOverride) {
                APIOverrideSheet()
                    .environment(model)
                    .environmentObject(auth)
            }
            .sheet(isPresented: $model.showUpload, onDismiss: presentPendingSaveProgressIfNeeded) {
                UploadSheetView()
                    .environment(model)
                    .environmentObject(auth)
            }
            .sheet(isPresented: $model.showHistory, onDismiss: {
                Task { await model.launchPendingReviewSessionIfNeeded() }
            }) {
                TestHistoryView()
                    .environment(model)
            }
            .sheet(item: Binding(
                get: { model.selectedHistorySession },
                set: { model.selectedHistorySession = $0 }
            ), onDismiss: {
                Task { await model.launchPendingReviewSessionIfNeeded() }
            }) { session in
                NavigationStack {
                    SessionReviewView(sessionId: session.sessionId, preview: session)
                        .environment(model)
                }
            }
            .task {
                await auth.establishGuestSession()
                if auth.hasAccessToken {
                    await model.refreshDecks()
                }
                await pollWhileProcessing()
            }
            .refreshable {
                await auth.establishGuestSession()
                if auth.hasAccessToken {
                    await model.refreshDecks()
                }
            }
            .onChange(of: auth.state) { _, newState in
                if case .authenticated(let user) = newState, user.id != "pending-guest" {
                    Task { await model.refreshDecks() }
                }
                if case .authenticated(let user) = newState, user.provider != .guest {
                    model.presentGuestLinkToastIfNeeded(auth.lastGuestLink)
                }
            }
        }
    }

    private var topBar: some View {
        HStack(alignment: .center) {
            Text("MicroLearn")
                .duoFont(28, weight: .heavy)
                .foregroundStyle(DuoTheme.featherGreen)
                .accessibilityIdentifier("home.title")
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
            .accessibilityIdentifier("home.settings")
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

    private var habitHeader: some View {
        HStack(spacing: 10) {
            HStack(spacing: 8) {
                Image(systemName: "flame.fill")
                    .font(.system(size: 20, weight: .heavy, design: .rounded))
                    .foregroundStyle(model.displayedStreak > 0 ? DuoTheme.foxOrange : DuoTheme.hare)
                Text("\(model.displayedStreak)")
                    .duoFont(22, weight: .heavy)
                    .foregroundStyle(DuoTheme.eel)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 10)
            .background(DuoTheme.foxOrangeSoft)
            .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("home.streakBadge")
            .accessibilityLabel("\(model.displayedStreak) day streak")

            dailyGoalRing

            Spacer(minLength: 4)

            Text(dueCountLabel)
                .duoFont(13, weight: .heavy)
                .foregroundStyle(DuoTheme.macawBlue)
                .padding(.horizontal, 10)
                .padding(.vertical, 8)
                .background(DuoTheme.macawBlueFill)
                .clipShape(Capsule())
                .accessibilityIdentifier("home.dueCountBadge")
                .accessibilityLabel(dueCountLabel)
        }
        .padding(12)
        .background(DuoTheme.snow)
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .stroke(DuoTheme.swan, lineWidth: 2)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("home.habitHeader")
    }

    private var dailyGoalRing: some View {
        let goal = model.displayedDailyGoal
        let completed = min(model.displayedCompletedToday, goal)
        let progress = goal > 0 ? CGFloat(completed) / CGFloat(goal) : 0
        return HStack(spacing: 8) {
            ZStack {
                Circle()
                    .stroke(DuoTheme.swan, lineWidth: 5)
                Circle()
                    .trim(from: 0, to: progress)
                    .stroke(
                        model.displayedDailyGoalMet ? DuoTheme.featherGreen : DuoTheme.beeGold,
                        style: StrokeStyle(lineWidth: 5, lineCap: .round)
                    )
                    .rotationEffect(.degrees(-90))
                if model.displayedDailyGoalMet {
                    Image(systemName: "checkmark")
                        .font(.system(size: 12, weight: .heavy, design: .rounded))
                        .foregroundStyle(DuoTheme.featherGreenText)
                } else {
                    Text("\(completed)/\(goal)")
                        .duoFont(10, weight: .heavy)
                        .foregroundStyle(DuoTheme.eel)
                }
            }
            .frame(width: 36, height: 36)

            Text(model.displayedDailyGoalMet ? "Daily goal done!" : "\(model.displayedCompletedToday)/\(model.displayedDailyGoal) today")
                .duoFont(13, weight: .heavy)
                .foregroundStyle(model.displayedDailyGoalMet ? DuoTheme.featherGreenText : DuoTheme.eel)
                .lineLimit(2)
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("home.dailyGoalRing")
        .accessibilityLabel(
            model.displayedDailyGoalMet
                ? "Daily goal done"
                : "\(model.displayedCompletedToday) of \(model.displayedDailyGoal) today"
        )
    }

    private var dueCountLabel: String {
        let count = model.displayedDueCount
        let noun = count == 1 ? "card" : "cards"
        return "\(count) \(noun) due today"
    }

    private func guestLinkToastBanner(_ message: String) -> some View {
        Text(message)
            .duoFont(14, weight: .heavy)
            .foregroundStyle(DuoTheme.snow)
            .padding(.horizontal, 16)
            .padding(.vertical, 12)
            .background(DuoTheme.featherGreen)
            .clipShape(Capsule())
            .shadow(color: DuoTheme.featherGreenLip.opacity(0.25), radius: 8, y: 4)
            .accessibilityIdentifier("home.guestLinkToast")
            .accessibilityLabel(message)
            .onAppear {
                Task {
                    try? await Task.sleep(for: .seconds(2.4))
                    model.dismissGuestLinkToast()
                }
            }
    }

    private var resumeBanner: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(model.resumeProgressLabel)
                        .duoFont(16, weight: .heavy)
                        .foregroundStyle(DuoTheme.eel)
                    Text(model.resumeSnapshot?.session.deckTitle ?? "Pick up where you left off")
                        .duoFont(13, weight: .semibold)
                        .foregroundStyle(DuoTheme.wolf)
                }
                Spacer()
                Button {
                    Haptics.tap()
                    Task { await model.dismissActiveRound() }
                } label: {
                    Image(systemName: "xmark")
                        .font(.system(size: 14, weight: .heavy, design: .rounded))
                        .foregroundStyle(DuoTheme.hare)
                        .frame(width: 32, height: 32)
                }
                .accessibilityLabel("Dismiss unfinished round")
                .accessibilityIdentifier("home.resumeDismissButton")
            }
            Button("Resume") {
                Task { await model.resumeActiveRound() }
            }
            .buttonStyle(DuoButtonStyle(kind: .primary))
            .accessibilityIdentifier("home.resumeButton")
            .accessibilityLabel(model.resumeProgressLabel)
        }
        .padding(14)
        .background(DuoTheme.beeGoldSoft)
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .stroke(DuoTheme.beeGold, lineWidth: 2)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("home.resumeBanner")
    }

    private var recentTestsSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("Recent tests")
                    .duoFont(16, weight: .heavy)
                    .foregroundStyle(DuoTheme.eel)
                Spacer()
                Button("See all") {
                    Haptics.tap()
                    model.showHistory = true
                }
                .duoFont(13, weight: .heavy)
                .foregroundStyle(DuoTheme.macawBlue)
                .accessibilityIdentifier("home.viewAllHistoryButton")
                .accessibilityLabel("See all test history")
            }
            ForEach(model.recentSessions) { session in
                Button {
                    model.selectedHistorySession = session
                } label: {
                    HStack(spacing: 10) {
                        DuoPill(
                            text: "\(session.accuracyPct)%",
                            fill: session.accuracyPct >= 80 ? DuoTheme.featherGreenSoft : DuoTheme.foxOrangeSoft,
                            foreground: session.accuracyPct >= 80 ? DuoTheme.featherGreenText : DuoTheme.cardinalRedText,
                            border: session.accuracyPct >= 80 ? DuoTheme.featherGreen : DuoTheme.foxOrange
                        )
                        VStack(alignment: .leading, spacing: 2) {
                            Text(session.deckTitle)
                                .duoFont(14, weight: .heavy)
                                .foregroundStyle(DuoTheme.eel)
                                .lineLimit(1)
                            Text(RelativeTimestamp.label(for: session.completedAt ?? session.startedAt))
                                .duoFont(12, weight: .semibold)
                                .foregroundStyle(DuoTheme.wolf)
                        }
                        Spacer()
                    }
                }
                .buttonStyle(.plain)
            }
        }
        .padding(14)
        .background(DuoTheme.snow)
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .stroke(DuoTheme.swan, lineWidth: 2)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("home.recentTestsSection")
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
            .accessibilityIdentifier("home.addMaterial")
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

    private var uploadNotesCTA: some View {
        Button {
            Haptics.tap()
            model.showUpload = true
        } label: {
            HStack(spacing: 14) {
                DuoIconBadge(
                    systemName: "square.and.arrow.up.fill",
                    fill: DuoTheme.beeGold,
                    lip: DuoTheme.beeGoldLip,
                    size: 48
                )
                VStack(alignment: .leading, spacing: 4) {
                    Text("Upload notes")
                        .duoFont(20, weight: .heavy)
                        .foregroundStyle(DuoTheme.snow)
                    Text("Turn a .pdf, .txt, or .png into a 60-second quiz")
                        .duoFont(14, weight: .semibold)
                        .foregroundStyle(DuoTheme.macawBlueFill)
                        .multilineTextAlignment(.leading)
                }
                Spacer(minLength: 8)
                Image(systemName: "chevron.right")
                    .font(.system(size: 18, weight: .heavy, design: .rounded))
                    .foregroundStyle(DuoTheme.snow)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 16)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .buttonStyle(DuoUploadCTAStyle())
        .accessibilityLabel("Upload notes")
        .accessibilityHint("Turn PDF, TXT, or PNG notes into a 60-second quiz")
        .accessibilityIdentifier("home.uploadNotes")
    }

    private var guestSyncBanner: some View {
        Button {
            Haptics.tap()
            auth.presentSaveProgress()
        } label: {
            HStack(spacing: 10) {
                Image(systemName: "person.crop.circle")
                    .font(.system(size: 16, weight: .bold, design: .rounded))
                    .foregroundStyle(DuoTheme.macawBlue)
                Text("Guest mode · Sign in to sync")
                    .duoFont(14, weight: .heavy)
                    .foregroundStyle(DuoTheme.eel)
                Spacer()
                Image(systemName: "chevron.right")
                    .font(.system(size: 13, weight: .heavy, design: .rounded))
                    .foregroundStyle(DuoTheme.hare)
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 12)
            .background(DuoTheme.macawBlueFill)
            .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Guest mode, sign in to sync")
    }

    private func connectionBanner(_ status: AuthConnectionStatus) -> some View {
        Text(status.message)
            .duoFont(13, weight: .semibold)
            .foregroundStyle(DuoTheme.wolf)
            .padding(.horizontal, 14)
            .padding(.vertical, 10)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(DuoTheme.polar)
            .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
            .accessibilityLabel(status.message)
            .accessibilityIdentifier("home.connectionStatus")
    }

    private var bannerSummary: String {
        let deckCount = model.displayedDecks.count
        let cardCount = model.displayedDecks.reduce(0) { $0 + $1.cardCount }
        let deckWord = deckCount == 1 ? "deck" : "decks"
        let cardWord = cardCount == 1 ? "card" : "cards"
        return "\(deckCount) \(deckWord) · \(cardCount) \(cardWord)"
    }

    private var deckSection: some View {
        VStack(alignment: .leading, spacing: 12) {
            LazyVStack(spacing: 12) {
                ForEach(Array(model.displayedDecks.enumerated()), id: \.element.id) { index, deck in
                    deckRow(deck, accentIndex: index)
                }
            }
            if model.isLoadingDecks && model.decks.isEmpty && auth.hasAccessToken {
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
            }
        }
    }

    private func deckRow(_ deck: Deck, accentIndex: Int) -> some View {
        Button {
            guard deck.status == .ready, deck.cardCount > 0 else { return }
            Task {
                if !StarterDeck.isStarterDeck(deck.id) {
                    await auth.establishGuestSession()
                }
                await model.startSession(deckId: deck.id)
            }
        } label: {
            HStack(spacing: 12) {
                DuoIconBadge(
                    systemName: StarterDeck.isStarterDeck(deck.id) ? "bolt.fill" : iconName(for: deck.sourceType),
                    fill: accentFill(accentIndex),
                    lip: accentLip(accentIndex),
                    size: 40
                )
                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: 8) {
                        Text(deck.title)
                            .duoFont(17, weight: .heavy)
                            .foregroundStyle(DuoTheme.eel)
                            .multilineTextAlignment(.leading)
                        if StarterDeck.isStarterDeck(deck.id) {
                            DuoPill(
                                text: "STARTER DECK",
                                fill: DuoTheme.beeGoldSoft,
                                foreground: DuoTheme.eel,
                                border: DuoTheme.beeGold
                            )
                        }
                    }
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
        .accessibilityIdentifier("home.deck.\(deck.id)")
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
            .accessibilityIdentifier("home.error")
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

    private func presentPendingSaveProgressIfNeeded() {
        model.presentPostFlowPromptsIfNeeded(
            isGuest: auth.isGuest,
            saveProgressVisible: auth.showSaveProgress,
            presentSaveProgress: { auth.presentSaveProgress() }
        )
    }

    private func pollWhileProcessing() async {
        while !Task.isCancelled {
            if model.hasProcessingDeck, auth.hasAccessToken {
                await model.refreshDecks()
            }
            try? await Task.sleep(for: .seconds(1.2))
        }
    }
}

private struct DuoUploadCTAStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        let pressed = configuration.isPressed
        ZStack(alignment: .top) {
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .fill(DuoTheme.macawBlueLip)
            configuration.label
                .background {
                    RoundedRectangle(cornerRadius: 16, style: .continuous)
                        .fill(DuoTheme.macawBlue)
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

                    reminderSettings
                    dailyGoalSettings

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
                    .accessibilityIdentifier("settings.signOut")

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

    private var reminderSettings: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Daily reminder")
                .duoFont(20, weight: .heavy)
                .foregroundStyle(DuoTheme.eel)
            Toggle(isOn: Binding(
                get: { model.reminderManager.isEnabled },
                set: { enabled in
                    Task {
                        await model.reminderManager.setEnabled(enabled)
                        await model.pushPreferences()
                    }
                }
            )) {
                Text(model.reminderManager.isEnabled ? "Reminder on" : "Reminder off")
                    .duoFont(16, weight: .semibold)
                    .foregroundStyle(DuoTheme.eel)
            }
            .tint(DuoTheme.featherGreen)
            .accessibilityIdentifier("settings.reminderToggle")

            HStack(spacing: 8) {
                ForEach(ReminderPreset.allCases) { preset in
                    Button(preset.timeLabel) {
                        Task {
                            await model.reminderManager.updatePreset(preset)
                            await model.pushPreferences()
                        }
                    }
                    .duoFont(12, weight: .heavy)
                    .foregroundStyle(model.reminderManager.preset == preset ? DuoTheme.snow : DuoTheme.eel)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 8)
                    .background(model.reminderManager.preset == preset ? DuoTheme.featherGreen : DuoTheme.polar)
                    .clipShape(Capsule())
                    .accessibilityIdentifier("settings.\(preset.accessibilityIdentifier)")
                }
            }
        }
    }

    private var dailyGoalSettings: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Daily goal")
                .duoFont(20, weight: .heavy)
                .foregroundStyle(DuoTheme.eel)
            HStack(spacing: 8) {
                ForEach(1...5, id: \.self) { goal in
                    Button("\(goal)") {
                        Task { await model.updateDailyGoal(goal) }
                    }
                    .duoFont(13, weight: .heavy)
                    .foregroundStyle(model.dailyGoalDraft == goal ? DuoTheme.snow : DuoTheme.eel)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    .background(model.dailyGoalDraft == goal ? DuoTheme.featherGreen : DuoTheme.polar)
                    .clipShape(Capsule())
                    .accessibilityIdentifier("settings.dailyGoal.\(goal)")
                }
            }
        }
    }
}

#Preview("Home") {
    HomeView()
        .environment(AppModel())
        .environmentObject(AuthManager())
}

#Preview("Home guest banner") {
    HomeGuestBannerPreview()
}

private struct HomeGuestBannerPreview: View {
    @State private var model = AppModel()

    var body: some View {
        HomeView()
            .environment(model)
            .environmentObject(AuthManager())
            .onAppear {
                model.showGuestSyncBanner = true
            }
    }
}
