import SwiftUI

struct MainTabView: View {
    @Environment(AppModel.self) private var model
    @EnvironmentObject private var auth: AuthManager

    var body: some View {
        @Bindable var model = model
        TabView(selection: $model.selectedTab) {
            HomeView()
                .tabItem {
                    Label("Home", systemImage: "house.fill")
                        .accessibilityIdentifier("tab.home")
                }
                .tag(AppTab.home)
                .accessibilityIdentifier("tab.home")

            RevisionView()
                .tabItem {
                    Label("Revision", systemImage: "arrow.triangle.2.circlepath")
                        .accessibilityIdentifier("tab.review")
                }
                .badge(model.revisionBadgeCount > 0 ? model.revisionBadgeCount : 0)
                .tag(AppTab.revision)
                .accessibilityIdentifier("tab.review")
        }
        .tint(DuoTheme.featherGreen)
        .sheet(isPresented: Binding(
            get: { auth.showSaveProgress },
            set: { newValue in
                if !newValue {
                    auth.dismissSaveProgress()
                }
            }
        ), onDismiss: {
            model.presentGuestLinkToastIfNeeded(auth.lastGuestLink)
        }) {
            AuthView(mode: .saveProgress)
                .environmentObject(auth)
                .presentationDetents([.large])
                .presentationDragIndicator(.visible)
                .onAppear {
                    model.markSaveProgressPromptPresented()
                }
        }
        .sheet(isPresented: $model.showReminderPrompt) {
            ReminderOptInView()
                .environment(model)
                .presentationDetents([.medium, .large])
                .presentationDragIndicator(.visible)
        }
        .fullScreenCover(
            isPresented: Binding(
                get: { model.activeSession != nil || model.sessionSummary != nil },
                set: { if !$0 { model.pauseSession() } }
            ),
            onDismiss: presentPendingSaveProgressIfNeeded
        ) {
            if let session = model.activeSession {
                SessionView(session: session)
                    .environment(model)
                    .id(session.sessionId)
            } else if let summary = model.sessionSummary {
                SessionSummaryView(summary: summary)
                    .environment(model)
                    .environmentObject(auth)
            }
        }
    }

    private func presentPendingSaveProgressIfNeeded() {
        model.presentPostFlowPromptsIfNeeded(
            isGuest: auth.isGuest,
            saveProgressVisible: auth.showSaveProgress,
            presentSaveProgress: { auth.presentSaveProgress() }
        )
    }
}
