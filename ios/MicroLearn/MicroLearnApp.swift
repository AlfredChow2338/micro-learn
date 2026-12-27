import SwiftUI

@main
struct MicroLearnApp: App {
    @StateObject private var auth: AuthManager
    @State private var model: AppModel

    init() {
        let api = APIClient()
        let manager = AuthManager(api: api)
        _auth = StateObject(wrappedValue: manager)
        _model = State(initialValue: AppModel(api: api))
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(model)
                .environmentObject(auth)
                .preferredColorScheme(.light)
                .tint(DuoTheme.featherGreen)
                .task {
                    await auth.restoreSession()
                }
        }
    }
}

private struct RootView: View {
    @EnvironmentObject private var auth: AuthManager
    @Environment(AppModel.self) private var model

    var body: some View {
        Group {
            switch auth.state {
            case .loading:
                loadingScreen
            case .unauthenticated:
                AuthView()
            case .authenticated:
                HomeView()
            }
        }
        .onChange(of: auth.state) { _, newState in
            if case .unauthenticated = newState {
                model.resetAfterSignOut()
            }
        }
    }

    private var loadingScreen: some View {
        VStack(spacing: 16) {
            DuoIconBadge(
                systemName: "bolt.fill",
                fill: DuoTheme.featherGreen,
                lip: DuoTheme.featherGreenLip,
                size: 64
            )
            ProgressView()
                .tint(DuoTheme.featherGreen)
            Text("Loading your decks…")
                .duoFont(17, weight: .medium)
                .foregroundStyle(DuoTheme.wolf)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(DuoTheme.snow.ignoresSafeArea())
    }
}
