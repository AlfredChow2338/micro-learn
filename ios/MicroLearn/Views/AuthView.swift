import SwiftUI

struct AuthView: View {
    @EnvironmentObject private var auth: AuthManager

    var body: some View {
        VStack(spacing: 0) {
            Spacer(minLength: 24)

            VStack(spacing: 16) {
                DuoIconBadge(
                    systemName: "bolt.fill",
                    fill: DuoTheme.featherGreen,
                    lip: DuoTheme.featherGreenLip,
                    size: 72
                )
                Text("MicroLearn")
                    .duoFont(34, weight: .heavy)
                    .foregroundStyle(DuoTheme.eel)
                Text("60-second revision bursts from your notes")
                    .duoFont(17, weight: .medium)
                    .foregroundStyle(DuoTheme.wolf)
                    .multilineTextAlignment(.center)
            }
            .padding(.horizontal, DuoTheme.margin)

            Spacer()

            VStack(spacing: 12) {
                if let error = auth.errorMessage, !error.isEmpty {
                    Text(error)
                        .duoFont(14, weight: .semibold)
                        .foregroundStyle(DuoTheme.cardinalRedText)
                        .padding(14)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(DuoTheme.cardinalRedSoft)
                        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                }

                Button {
                    Task { await auth.signInWithApple() }
                } label: {
                    HStack(spacing: 10) {
                        Image(systemName: "apple.logo")
                            .font(.system(size: 18, weight: .bold))
                        Text("Continue with Apple")
                    }
                }
                .buttonStyle(DuoAppleButtonStyle())
                .disabled(auth.isBusy)
                .accessibilityLabel("Continue with Apple")

                Button {
                    Task { await auth.signInWithGoogle() }
                } label: {
                    HStack(spacing: 10) {
                        GoogleGMark()
                        Text("Continue with Google")
                    }
                }
                .buttonStyle(DuoGoogleButtonStyle())
                .disabled(auth.isBusy)
                .accessibilityLabel("Continue with Google")

                Button("Continue as guest") {
                    Task { await auth.signInAsGuest() }
                }
                .duoFont(16, weight: .heavy)
                .foregroundStyle(DuoTheme.macawBlue)
                .padding(.top, 6)
                .disabled(auth.isBusy)
                .accessibilityLabel("Continue as guest")
            }
            .padding(.horizontal, DuoTheme.margin)
            .padding(.bottom, 28)
        }
        .background(DuoTheme.snow.ignoresSafeArea())
        .overlay {
            if auth.isBusy {
                ProgressView()
                    .tint(DuoTheme.featherGreen)
                    .padding(18)
                    .background(DuoTheme.snow.opacity(0.92))
                    .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
            }
        }
    }
}

private struct DuoAppleButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        let pressed = configuration.isPressed && isEnabled
        ZStack(alignment: .top) {
            RoundedRectangle(cornerRadius: DuoTheme.buttonRadius, style: .continuous)
                .fill(Color(hex: 0x141414))
                .frame(maxWidth: .infinity)
                .frame(height: DuoTheme.buttonFaceHeight + DuoTheme.buttonLip)
            configuration.label
                .duoFont(16, weight: .heavy)
                .textCase(.uppercase)
                .tracking(0.8)
                .foregroundStyle(DuoTheme.snow)
                .frame(maxWidth: .infinity)
                .frame(height: DuoTheme.buttonFaceHeight)
                .background {
                    RoundedRectangle(cornerRadius: DuoTheme.buttonRadius, style: .continuous)
                        .fill(Color(hex: 0x2B2B2B))
                }
                .offset(y: pressed ? 4 : 0)
        }
        .frame(maxWidth: .infinity)
        .frame(height: DuoTheme.buttonFaceHeight + DuoTheme.buttonLip, alignment: .top)
        .opacity(isEnabled ? 1 : 0.55)
        .onChange(of: configuration.isPressed) { _, isPressed in
            if isPressed && isEnabled {
                Haptics.tap()
            }
        }
    }
}

private struct DuoGoogleButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        let pressed = configuration.isPressed && isEnabled
        ZStack(alignment: .top) {
            RoundedRectangle(cornerRadius: DuoTheme.buttonRadius, style: .continuous)
                .fill(DuoTheme.swan)
                .frame(maxWidth: .infinity)
                .frame(height: DuoTheme.buttonFaceHeight + DuoTheme.buttonLip)
            configuration.label
                .duoFont(16, weight: .heavy)
                .textCase(.uppercase)
                .tracking(0.8)
                .foregroundStyle(DuoTheme.eel)
                .frame(maxWidth: .infinity)
                .frame(height: DuoTheme.buttonFaceHeight)
                .background {
                    RoundedRectangle(cornerRadius: DuoTheme.buttonRadius, style: .continuous)
                        .fill(DuoTheme.snow)
                        .overlay {
                            RoundedRectangle(cornerRadius: DuoTheme.buttonRadius, style: .continuous)
                                .stroke(DuoTheme.swan, lineWidth: 2)
                        }
                }
                .offset(y: pressed ? 4 : 0)
        }
        .frame(maxWidth: .infinity)
        .frame(height: DuoTheme.buttonFaceHeight + DuoTheme.buttonLip, alignment: .top)
        .opacity(isEnabled ? 1 : 0.55)
        .onChange(of: configuration.isPressed) { _, isPressed in
            if isPressed && isEnabled {
                Haptics.tap()
            }
        }
    }
}

private struct GoogleGMark: View {
    var body: some View {
        Text("G")
            .font(.system(size: 18, weight: .heavy, design: .rounded))
            .foregroundStyle(Color(hex: 0x4285F4))
            .frame(width: 22, height: 22)
            .accessibilityHidden(true)
    }
}

#Preview("Auth") {
    AuthView()
        .environmentObject(AuthManager())
}
