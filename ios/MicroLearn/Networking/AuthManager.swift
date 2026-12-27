import AuthenticationServices
import Combine
import Foundation
import UIKit

enum AuthState: Equatable {
    case loading
    case unauthenticated
    case authenticated(UserProfile)
}

enum AuthConnectionStatus: Equatable {
    case wakingUp
    case offline

    var message: String {
        switch self {
        case .wakingUp:
            return "Waking up the study server…"
        case .offline:
            return "You're offline. Saved progress stays on this device."
        }
    }
}

@MainActor
final class AuthManager: NSObject, ObservableObject {
    @Published private(set) var state: AuthState = .loading
    @Published var errorMessage: String?
    @Published var isBusy = false
    @Published private(set) var connectionStatus: AuthConnectionStatus?
    @Published var showSaveProgress = false

    let api: APIClient

    private var appleCoordinator: AppleSignInCoordinator?
    private var googleSession: ASWebAuthenticationSession?
    private let presentationProvider = AuthPresentationProvider()
    private var guestBootstrapTask: Task<Void, Never>?
    private var restoreValidationTask: Task<Void, Never>?

    private static let signedOutKey = "auth.explicitlySignedOut"
    private static let pendingGuest = UserProfile(
        id: "pending-guest",
        provider: .guest,
        email: nil,
        displayName: "Guest"
    )

    init(api: APIClient = APIClient()) {
        self.api = api
        super.init()
        api.onUnauthorized = { [weak self] in
            Task { @MainActor in
                self?.handleUnauthorized()
            }
        }
    }

    var currentUser: UserProfile? {
        if case .authenticated(let user) = state {
            return user
        }
        return nil
    }

    var isGuest: Bool {
        currentUser?.provider == .guest
    }

    var hasAccessToken: Bool {
        KeychainStore.readAccessToken() != nil
    }

    var showsHome: Bool {
        switch state {
        case .authenticated:
            return true
        case .loading:
            return KeychainStore.readAccessToken() != nil || !Self.didExplicitlySignOut
        case .unauthenticated:
            return false
        }
    }

    func restoreSession() async {
        errorMessage = nil
        restoreValidationTask?.cancel()

        if let token = KeychainStore.readAccessToken(), !token.isEmpty {
            if let cached = KeychainStore.readCachedUser() {
                state = .authenticated(cached)
            } else {
                state = .loading
            }
            await validateRestoredSession()
            return
        }

        if Self.didExplicitlySignOut {
            state = .unauthenticated
            return
        }

        state = .authenticated(Self.pendingGuest)
        await establishGuestSession()
    }

    func establishGuestSession() async {
        if hasAccessToken, currentUser?.id != Self.pendingGuest.id {
            return
        }
        if let guestBootstrapTask {
            await guestBootstrapTask.value
            return
        }
        let task = Task { @MainActor in
            await self.runGuestBootstrap()
        }
        guestBootstrapTask = task
        await task.value
        guestBootstrapTask = nil
    }

    func signInWithApple() async {
        await runAuth {
            let credential = try await self.performAppleSignIn()
            guard let tokenData = credential.identityToken,
                  let identityToken = String(data: tokenData, encoding: .utf8),
                  !identityToken.isEmpty else {
                throw APIClientError.badStatus(-1, "Apple did not return an identity token.")
            }
            let fullName = Self.formattedName(credential.fullName)
            let response = try await self.api.signInWithApple(
                identityToken: identityToken,
                fullName: fullName,
                email: credential.email,
                guestToken: self.guestLinkingToken
            )
            try self.persist(response)
            self.showSaveProgress = false
        }
    }

    func signInWithGoogle() async {
        await runAuth {
            let guestToken = self.guestLinkingToken
            try await self.api.ensureGoogleOAuthConfigured(guestToken: guestToken)
            let callback = try await self.performGoogleSignIn(guestToken: guestToken)
            if let error = Self.queryValue("error", in: callback), !error.isEmpty {
                throw APIClientError.badStatus(400, error)
            }
            guard let token = Self.queryValue("token", in: callback), !token.isEmpty else {
                throw APIClientError.badStatus(-1, "Google sign-in did not return a session token.")
            }
            KeychainStore.saveAccessToken(token)
            let user = try await self.api.fetchMe()
            KeychainStore.saveCachedUser(user)
            Self.clearSignedOutFlag()
            self.connectionStatus = nil
            self.state = .authenticated(user)
            self.showSaveProgress = false
        }
    }

    func signInAsGuest() async {
        await runAuth {
            let response = try await self.api.signInAsGuest()
            try self.persist(response)
        }
    }

    func signOut() {
        guestBootstrapTask?.cancel()
        restoreValidationTask?.cancel()
        KeychainStore.deleteAccessToken()
        errorMessage = nil
        connectionStatus = nil
        showSaveProgress = false
        Self.markSignedOut()
        state = .unauthenticated
    }

    func deleteAccount() async {
        isBusy = true
        defer { isBusy = false }
        do {
            try await api.deleteAccount()
            KeychainStore.deleteAccessToken()
            errorMessage = nil
            connectionStatus = nil
            showSaveProgress = false
            Self.markSignedOut()
            state = .unauthenticated
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func handleUnauthorized() {
        if isGuest || currentUser?.id == Self.pendingGuest.id {
            KeychainStore.deleteAccessToken()
            state = .authenticated(Self.pendingGuest)
            Task { await establishGuestSession() }
            return
        }
        KeychainStore.deleteAccessToken()
        connectionStatus = nil
        if case .authenticated = state {
            Self.markSignedOut()
            state = .unauthenticated
        } else if case .loading = state {
            Self.markSignedOut()
            state = .unauthenticated
        }
    }

    func presentSaveProgress() {
        guard isGuest else { return }
        errorMessage = nil
        showSaveProgress = true
    }

    func dismissSaveProgress() {
        showSaveProgress = false
        errorMessage = nil
    }

    private var guestLinkingToken: String? {
        guard isGuest else { return nil }
        return KeychainStore.readAccessToken()
    }

    private func validateRestoredSession() async {
        do {
            let user = try await api.fetchMe()
            KeychainStore.saveCachedUser(user)
            connectionStatus = nil
            state = .authenticated(user)
        } catch let error as APIClientError {
            switch error {
            case .unauthorized:
                let cachedGuest = KeychainStore.readCachedUser()?.provider == .guest
                    || currentUser?.provider == .guest
                    || currentUser?.id == Self.pendingGuest.id
                KeychainStore.deleteAccessToken()
                connectionStatus = nil
                if cachedGuest && !Self.didExplicitlySignOut {
                    state = .authenticated(Self.pendingGuest)
                    await establishGuestSession()
                    return
                }
                Self.markSignedOut()
                state = .unauthenticated
            case .transport:
                keepRestoredSession(status: .offline)
            case .badStatus(let code, _) where code >= 500:
                keepRestoredSession(status: .wakingUp)
            default:
                keepRestoredSession(status: .wakingUp)
            }
        } catch {
            keepRestoredSession(status: .offline)
        }
    }

    private func keepRestoredSession(status: AuthConnectionStatus) {
        connectionStatus = status
        if case .authenticated = state {
            return
        }
        if let cached = KeychainStore.readCachedUser() {
            state = .authenticated(cached)
            return
        }
        state = .authenticated(
            UserProfile(id: "restored-session", provider: .guest, email: nil, displayName: "Guest")
        )
        restoreValidationTask = Task { @MainActor in
            try? await Task.sleep(for: .seconds(4))
            guard !Task.isCancelled else { return }
            await self.validateRestoredSession()
        }
    }

    private func runGuestBootstrap() async {
        var delay: Double = 1
        for attempt in 0..<6 {
            do {
                let response = try await api.signInAsGuest()
                try persist(response)
                connectionStatus = nil
                return
            } catch let error as APIClientError {
                switch error {
                case .transport:
                    connectionStatus = .offline
                case .badStatus(let code, _) where code >= 500:
                    connectionStatus = .wakingUp
                default:
                    connectionStatus = .wakingUp
                }
                if attempt == 5 {
                    errorMessage = nil
                    return
                }
            } catch {
                connectionStatus = .offline
                if attempt == 5 { return }
            }
            try? await Task.sleep(for: .seconds(delay))
            delay = min(delay * 2, 16)
        }
    }

    private func persist(_ response: AuthResponse) throws {
        KeychainStore.saveAccessToken(response.accessToken)
        KeychainStore.saveCachedUser(response.user)
        Self.clearSignedOutFlag()
        connectionStatus = nil
        state = .authenticated(response.user)
    }

    private func runAuth(_ work: @escaping () async throws -> Void) async {
        isBusy = true
        errorMessage = nil
        defer { isBusy = false }
        do {
            try await work()
        } catch {
            if Self.isCancellation(error) {
                return
            }
            errorMessage = error.localizedDescription
            if case .authenticated = state {
                return
            }
            KeychainStore.deleteAccessToken()
            state = .unauthenticated
        }
    }

    private func performAppleSignIn() async throws -> ASAuthorizationAppleIDCredential {
        try await withCheckedThrowingContinuation { continuation in
            let coordinator = AppleSignInCoordinator(continuation: continuation)
            self.appleCoordinator = coordinator
            let provider = ASAuthorizationAppleIDProvider()
            let request = provider.createRequest()
            request.requestedScopes = [.fullName, .email]
            let controller = ASAuthorizationController(authorizationRequests: [request])
            controller.delegate = coordinator
            controller.presentationContextProvider = coordinator
            coordinator.controller = controller
            controller.performRequests()
        }
    }

    private func performGoogleSignIn(guestToken: String?) async throws -> URL {
        try await withCheckedThrowingContinuation { continuation in
            let session = ASWebAuthenticationSession(
                url: api.googleStartURL(guestToken: guestToken),
                callbackURLScheme: "microlearn"
            ) { callbackURL, error in
                if let error {
                    continuation.resume(throwing: error)
                    return
                }
                guard let callbackURL else {
                    continuation.resume(throwing: APIClientError.badStatus(-1, "Google sign-in was cancelled."))
                    return
                }
                continuation.resume(returning: callbackURL)
            }
            session.presentationContextProvider = presentationProvider
            session.prefersEphemeralWebBrowserSession = false
            self.googleSession = session
            if !session.start() {
                continuation.resume(throwing: APIClientError.badStatus(-1, "Unable to start Google sign-in."))
            }
        }
    }

    private static var didExplicitlySignOut: Bool {
        UserDefaults.standard.bool(forKey: signedOutKey)
    }

    private static func markSignedOut() {
        UserDefaults.standard.set(true, forKey: signedOutKey)
    }

    private static func clearSignedOutFlag() {
        UserDefaults.standard.set(false, forKey: signedOutKey)
    }

    private static func formattedName(_ components: PersonNameComponents?) -> String? {
        guard let components else { return nil }
        let formatter = PersonNameComponentsFormatter()
        let value = formatter.string(from: components).trimmingCharacters(in: .whitespacesAndNewlines)
        return value.isEmpty ? nil : value
    }

    private static func queryValue(_ name: String, in url: URL) -> String? {
        URLComponents(url: url, resolvingAgainstBaseURL: false)?
            .queryItems?
            .first(where: { $0.name == name })?
            .value
    }

    private static func isCancellation(_ error: Error) -> Bool {
        let nsError = error as NSError
        if nsError.domain == ASAuthorizationError.errorDomain,
           nsError.code == ASAuthorizationError.canceled.rawValue {
            return true
        }
        if nsError.domain == ASWebAuthenticationSessionErrorDomain,
           nsError.code == ASWebAuthenticationSessionError.canceledLogin.rawValue {
            return true
        }
        return false
    }
}

private final class AuthPresentationProvider: NSObject, ASWebAuthenticationPresentationContextProviding {
    func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
        Self.keyWindow()
    }

    static func keyWindow() -> ASPresentationAnchor {
        let scenes = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
        if let window = scenes.flatMap(\.windows).first(where: \.isKeyWindow) {
            return window
        }
        return scenes.flatMap(\.windows).first ?? ASPresentationAnchor()
    }
}

private final class AppleSignInCoordinator: NSObject, ASAuthorizationControllerDelegate, ASAuthorizationControllerPresentationContextProviding {
    var controller: ASAuthorizationController?
    private var continuation: CheckedContinuation<ASAuthorizationAppleIDCredential, Error>?

    init(continuation: CheckedContinuation<ASAuthorizationAppleIDCredential, Error>) {
        self.continuation = continuation
    }

    func presentationAnchor(for controller: ASAuthorizationController) -> ASPresentationAnchor {
        AuthPresentationProvider.keyWindow()
    }

    func authorizationController(
        controller: ASAuthorizationController,
        didCompleteWithAuthorization authorization: ASAuthorization
    ) {
        guard let credential = authorization.credential as? ASAuthorizationAppleIDCredential else {
            continuation?.resume(throwing: APIClientError.badStatus(-1, "Apple sign-in returned an unexpected credential."))
            continuation = nil
            return
        }
        continuation?.resume(returning: credential)
        continuation = nil
    }

    func authorizationController(controller: ASAuthorizationController, didCompleteWithError error: Error) {
        continuation?.resume(throwing: error)
        continuation = nil
    }
}
