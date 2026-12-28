import SwiftUI

struct RevisionView: View {
    @Environment(AppModel.self) private var model
    @EnvironmentObject private var auth: AuthManager

    var body: some View {
        @Bindable var model = model
        NavigationStack {
            VStack(spacing: 0) {
                topBar
                filterPills
                ScrollView {
                    VStack(alignment: .leading, spacing: 16) {
                        if let error = model.revisionError {
                            errorBanner(error)
                        }
                        if filteredDecks.isEmpty {
                            emptyState
                        } else {
                            ForEach(filteredDecks) { deck in
                                deckSection(deck)
                            }
                        }
                    }
                    .padding(.horizontal, DuoTheme.margin)
                    .padding(.top, 16)
                    .padding(.bottom, 24)
                }
            }
            .background(DuoTheme.snow.ignoresSafeArea())
            .toolbar(.hidden, for: .navigationBar)
            .task {
                await auth.establishGuestSession()
                if auth.hasAccessToken {
                    await model.refreshRevision()
                }
            }
            .refreshable {
                await auth.establishGuestSession()
                if auth.hasAccessToken {
                    await model.refreshRevision()
                }
            }
        }
    }

    private var topBar: some View {
        HStack {
            Text("Revision")
                .duoFont(28, weight: .heavy)
                .foregroundStyle(DuoTheme.featherGreen)
            Spacer()
            Text(badgeLabel)
                .duoFont(13, weight: .heavy)
                .foregroundStyle(DuoTheme.foxOrange)
                .padding(.horizontal, 10)
                .padding(.vertical, 8)
                .background(DuoTheme.foxOrangeSoft)
                .clipShape(Capsule())
        }
        .padding(.horizontal, DuoTheme.margin)
        .padding(.top, 8)
        .padding(.bottom, 10)
        .overlay(alignment: .bottom) {
            Rectangle()
                .fill(DuoTheme.swan)
                .frame(height: 2)
        }
    }

    private var badgeLabel: String {
        let count = model.revisionBadgeCount
        let noun = count == 1 ? "concept" : "concepts"
        return "\(count) \(noun) to review"
    }

    private var filterPills: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(RevisionFilter.allCases) { filter in
                    Button(filter.title) {
                        Haptics.tap()
                        model.revisionFilter = filter
                    }
                    .duoFont(13, weight: .heavy)
                    .foregroundStyle(model.revisionFilter == filter ? DuoTheme.snow : DuoTheme.eel)
                    .padding(.horizontal, 14)
                    .padding(.vertical, 8)
                    .background(model.revisionFilter == filter ? DuoTheme.featherGreen : DuoTheme.polar)
                    .clipShape(Capsule())
                    .overlay {
                        Capsule().stroke(
                            model.revisionFilter == filter ? DuoTheme.featherGreen : DuoTheme.swan,
                            lineWidth: 1.5
                        )
                    }
                    .accessibilityIdentifier(filter.accessibilityIdentifier)
                }
            }
            .padding(.horizontal, DuoTheme.margin)
            .padding(.vertical, 12)
        }
    }

    private var filteredDecks: [RevisionDeck] {
        model.revisionDecks.compactMap { deck in
            let concepts = deck.concepts.filter(matchesFilter)
            guard !concepts.isEmpty else { return nil }
            return RevisionDeck(
                deckId: deck.deckId,
                deckTitle: deck.deckTitle,
                averageScore: deck.averageScore,
                dueCount: deck.dueCount,
                concepts: concepts
            )
        }
    }

    private func matchesFilter(_ concept: RevisionConcept) -> Bool {
        switch model.revisionFilter {
        case .all: return true
        case .shaky: return concept.tier == .shaky
        case .due: return concept.dueNow
        case .strong: return concept.tier == .strong
        }
    }

    private var emptyState: some View {
        DuoCardSurface {
            VStack(spacing: 12) {
                DuoIconBadge(
                    systemName: "square.and.arrow.up.fill",
                    fill: DuoTheme.macawBlue,
                    lip: DuoTheme.macawBlueLip,
                    size: 56
                )
                Text(model.hasRemoteReadyDeck ? "Nothing in this filter" : "No decks yet")
                    .duoFont(22, weight: .heavy)
                    .foregroundStyle(DuoTheme.eel)
                Text(
                    model.hasRemoteReadyDeck
                        ? "Try another filter, or start a Daily Mix from Home."
                        : "Upload notes from Home to build a revision map with mastery scores."
                )
                .duoFont(16, weight: .medium)
                .foregroundStyle(DuoTheme.wolf)
                .multilineTextAlignment(.center)
            }
            .frame(maxWidth: .infinity)
            .padding(24)
        }
        .accessibilityLabel(model.hasRemoteReadyDeck ? "Nothing in this filter" : "No decks yet")
    }

    private func errorBanner(_ message: String) -> some View {
        Text(message)
            .duoFont(14, weight: .semibold)
            .foregroundStyle(DuoTheme.cardinalRedText)
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(DuoTheme.cardinalRedSoft)
            .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
            .accessibilityLabel(message)
    }

    private func deckSection(_ deck: RevisionDeck) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .center, spacing: 12) {
                VStack(alignment: .leading, spacing: 8) {
                    Text(deck.deckTitle)
                        .duoFont(18, weight: .heavy)
                        .foregroundStyle(DuoTheme.eel)
                    masteryBar(score: deck.averageScore, isNew: deck.concepts.allSatisfy(\.isNew))
                    Text("\(deck.averageScore)% mastery")
                        .duoFont(12, weight: .heavy)
                        .foregroundStyle(DuoTheme.wolf)
                }
                Spacer(minLength: 8)
                Button("Drill doc") {
                    Task {
                        await auth.establishGuestSession()
                        await model.startRevisionDeckDrill(deckId: deck.deckId)
                    }
                }
                .duoFont(12, weight: .heavy)
                .foregroundStyle(DuoTheme.snow)
                .padding(.horizontal, 12)
                .padding(.vertical, 10)
                .background(DuoTheme.featherGreen)
                .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                .disabled(model.isStartingSession)
                .accessibilityIdentifier("review.deck.\(deck.deckId).drillButton")
                .accessibilityLabel("Drill \(deck.deckTitle)")
            }

            ForEach(deck.concepts) { concept in
                conceptCard(concept, deckId: deck.deckId)
            }
        }
    }

    private func conceptCard(_ concept: RevisionConcept, deckId: String) -> some View {
        let revealed = model.revealedConceptIds.contains(concept.conceptId)
        return DuoCardSurface {
            VStack(alignment: .leading, spacing: 10) {
                HStack(alignment: .top, spacing: 8) {
                    Text(concept.conceptName)
                        .duoFont(17, weight: .heavy)
                        .foregroundStyle(DuoTheme.eel)
                    Spacer()
                    if concept.isNew {
                        DuoPill(
                            text: "NEW",
                            fill: DuoTheme.macawBlueFill,
                            foreground: DuoTheme.macawBlue,
                            border: DuoTheme.macawBlue
                        )
                    }
                    if concept.dueNow {
                        DuoPill(
                            text: "DUE",
                            fill: DuoTheme.foxOrangeSoft,
                            foreground: DuoTheme.foxOrange,
                            border: DuoTheme.foxOrange
                        )
                    }
                }

                masteryBar(score: concept.masteryScore, isNew: concept.isNew)

                Button {
                    Haptics.tap()
                    if revealed {
                        model.revealedConceptIds.remove(concept.conceptId)
                    } else {
                        model.revealedConceptIds.insert(concept.conceptId)
                    }
                } label: {
                    ZStack {
                        Text(concept.summary)
                            .duoFont(14, weight: .medium)
                            .foregroundStyle(DuoTheme.wolf)
                            .multilineTextAlignment(.leading)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .blur(radius: revealed ? 0 : 6)
                        if !revealed {
                            DuoPill(
                                text: "Tap to reveal",
                                fill: DuoTheme.snow,
                                foreground: DuoTheme.eel,
                                border: DuoTheme.swan
                            )
                        }
                    }
                    .padding(10)
                    .background(DuoTheme.polar)
                    .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("review.card.\(concept.conceptId).reveal")
                .accessibilityLabel(revealed ? concept.summary : "Reveal rule of thumb")

                Button(model.isStartingSession ? "Starting" : "60s Drill") {
                    Task {
                        await auth.establishGuestSession()
                        await model.startConceptDrill(deckId: deckId, topic: concept.conceptName)
                    }
                }
                .buttonStyle(DuoButtonStyle(kind: .fox))
                .disabled(model.isStartingSession)
                .accessibilityIdentifier("review.card.\(concept.conceptId).drillButton")
                .accessibilityLabel("Drill \(concept.conceptName)")
            }
            .padding(14)
        }
    }

    private func masteryBar(score: Int, isNew: Bool) -> some View {
        let clamped = min(max(score, 0), 100)
        let color = masteryColor(score: clamped, isNew: isNew)
        return HStack(spacing: 8) {
            GeometryReader { proxy in
                ZStack(alignment: .leading) {
                    Capsule().fill(DuoTheme.swan)
                    Capsule()
                        .fill(color)
                        .frame(width: max(proxy.size.width * CGFloat(clamped) / 100, clamped > 0 ? 8 : 0))
                }
            }
            .frame(height: 10)
            Text("\(clamped)%")
                .duoFont(12, weight: .heavy)
                .foregroundStyle(color)
                .frame(width: 40, alignment: .trailing)
        }
        .accessibilityLabel("\(clamped) percent mastery")
    }

    private func masteryColor(score: Int, isNew: Bool) -> Color {
        if isNew { return DuoTheme.macawBlue }
        if score < 50 { return DuoTheme.cardinalRed }
        if score < 80 { return DuoTheme.foxOrange }
        return DuoTheme.featherGreen
    }
}

#Preview("Revision") {
    RevisionView()
        .environment(AppModel())
        .environmentObject(AuthManager())
}
