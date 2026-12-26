import SwiftUI

@main
struct MicroLearnApp: App {
    @State private var model = AppModel()

    var body: some Scene {
        WindowGroup {
            HomeView()
                .environment(model)
                .preferredColorScheme(.light)
                .tint(DuoTheme.featherGreen)
        }
    }
}
