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
            return "The study server is waking up. Retry in a moment."
        case .offline:
            return "You're offline. Reconnecting — retry in a moment."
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
    @Published private(set) var lastGuestLink: GuestLinkResult = .none

    let api: APIClient

    private var appleCoordinator: AppleSignInCoordinator?
    private var googleSession: ASWebAuthenticationSession?
    private let presentationProvider = AuthPresentationProvider()
    private var guestBootstrapTask: Task<Void, Never>?
    private var restoreValidationTask: Task<Void, Never>?
    private var sessionEpoch = 0
    private var accountSignInInFlight = false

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
        if isSignedInNonGuest || accountSignInInFlight {
            return
        }
        if hasAccessToken, currentUser?.id != Self.pendingGuest.id {
            return
        }
        if hasNonGuestCachedSession {
            return
        }
        if let guestBootstrapTask {
            await guestBootstrapTask.value
            return
        }
        let epoch = sessionEpoch
        let task = Task { @MainActor in
            await self.runGuestBootstrap(epoch: epoch)
        }
        guestBootstrapTask = task
        await task.value
        if guestBootstrapTask == task {
            guestBootstrapTask = nil
        }
    }

    func signInWithApple() async {
        let linkingGuestToken = guestLinkingToken
        beginAccountSignIn()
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
                guestToken: linkingGuestToken
            )
            try self.persist(response)
            self.lastGuestLink = GuestLinkResult(response: response)
            self.showSaveProgress = false
        }
        await recoverGuestSessionIfNeeded()
    }

    func signInWithGoogle() async {
        let linkingGuestToken = guestLinkingToken
        beginAccountSignIn()
        await runAuth {
            try await self.api.ensureGoogleOAuthConfigured(guestToken: linkingGuestToken)
            let callback = try await self.performGoogleSignIn(linkingGuestToken: linkingGuestToken)
            if let error = Self.queryValue("error", in: callback), !error.isEmpty {
                throw APIClientError.badStatus(400, error)
            }
            guard let token = Self.queryValue("token", in: callback), !token.isEmpty else {
                throw APIClientError.badStatus(-1, "Google sign-in did not return a session token.")
            }
            KeychainStore.saveAccessToken(token)
            self.sessionEpoch += 1
            do {
                let user = try await self.api.fetchMe()
                KeychainStore.saveCachedUser(user)
                Self.clearSignedOutFlag()
                self.connectionStatus = nil
                self.state = .authenticated(user)
                self.lastGuestLink = Self.guestLinkResult(from: callback)
                self.showSaveProgress = false
            } catch {
                if Self.isTransientAuthFailure(error) {
                    Self.clearSignedOutFlag()
                    self.lastGuestLink = Self.guestLinkResult(from: callback)
                    self.showSaveProgress = false
                    self.keepGoogleSessionAfterTransientFailure(error)
                    return
                }
                throw error
            }
        }
        await recoverGuestSessionIfNeeded()
    }

    func signInAsGuest() async {
        await runAuth {
            let response = try await self.api.signInAsGuest()
            try self.persist(response)
        }
    }

    func signOut() {
        sessionEpoch += 1
        guestBootstrapTask?.cancel()
        guestBootstrapTask = nil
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
        sessionEpoch += 1
        guestBootstrapTask?.cancel()
        guestBootstrapTask = nil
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

    private func keepGoogleSessionAfterTransientFailure(_ error: Error) {
        if let apiError = error as? APIClientError, case .transport = apiError {
            connectionStatus = .offline
        } else {
            connectionStatus = .wakingUp
        }
        if let cached = KeychainStore.readCachedUser(), cached.provider != .guest {
            state = .authenticated(cached)
            return
        }
        state = .authenticated(
            UserProfile(id: "google-session", provider: .google, email: nil, displayName: "Google user")
        )
        restoreValidationTask = Task { @MainActor in
            try? await Task.sleep(for: .seconds(4))
            guard !Task.isCancelled else { return }
            await self.validateRestoredSession()
        }
    }

    private static func isTransientAuthFailure(_ error: Error) -> Bool {
        guard let apiError = error as? APIClientError else { return true }
        switch apiError {
        case .transport:
            return true
        case .badStatus(let code, _):
            return code >= 500 || code == 408 || code == 429
        case .decoding:
            return true
        case .unauthorized, .invalidURL:
            return false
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

    private func runGuestBootstrap(epoch: Int) async {
        var delay: Double = UITestSupport.guestBootstrapDelay
        let attempts = UITestSupport.guestBootstrapAttempts
        for attempt in 0..<attempts {
            guard !Task.isCancelled, epoch == sessionEpoch, !isSignedInNonGuest, !accountSignInInFlight else { return }
            do {
                let response = try await api.signInAsGuest()
                try persistGuestBootstrap(response, epoch: epoch)
                return
            } catch is CancellationError {
                return
            } catch let error as APIClientError {
                if Task.isCancelled || epoch != sessionEpoch || isSignedInNonGuest || accountSignInInFlight {
                    return
                }
                switch error {
                case .transport:
                    connectionStatus = .offline
                case .badStatus(let code, _) where code >= 500:
                    connectionStatus = .wakingUp
                default:
                    connectionStatus = .wakingUp
                }
                if attempt == attempts - 1 {
                    errorMessage = nil
                    return
                }
            } catch {
                if Task.isCancelled || epoch != sessionEpoch || isSignedInNonGuest || accountSignInInFlight {
                    return
                }
                connectionStatus = .offline
                if attempt == attempts - 1 { return }
            }
            try? await Task.sleep(for: .seconds(delay))
            delay = min(delay * 2, UITestSupport.isEnabled ? 0.1 : 16)
        }
    }

    private func persistGuestBootstrap(_ response: AuthResponse, epoch: Int) throws {
        guard !Task.isCancelled, epoch == sessionEpoch, !isSignedInNonGuest, !accountSignInInFlight else { return }
        if hasNonGuestCachedSession {
            return
        }
        try persist(response)
    }

    private func persist(_ response: AuthResponse) throws {
        if response.user.provider != .guest {
            sessionEpoch += 1
        }
        KeychainStore.saveAccessToken(response.accessToken)
        KeychainStore.saveCachedUser(response.user)
        Self.clearSignedOutFlag()
        connectionStatus = nil
        state = .authenticated(response.user)
    }

    private var isSignedInNonGuest: Bool {
        if let user = currentUser, user.provider != .guest {
            return true
        }
        if let cached = KeychainStore.readCachedUser(), cached.provider != .guest {
            return true
        }
        return false
    }

    private var hasNonGuestCachedSession: Bool {
        KeychainStore.readCachedUser()?.provider != .guest && KeychainStore.readCachedUser() != nil
    }

    private func beginAccountSignIn() {
        sessionEpoch += 1
        accountSignInInFlight = true
        guestBootstrapTask?.cancel()
        guestBootstrapTask = nil
    }

    private func recoverGuestSessionIfNeeded() async {
        accountSignInInFlight = false
        if isSignedInNonGuest || Self.didExplicitlySignOut {
            return
        }
        if isGuest || currentUser?.id == Self.pendingGuest.id || !hasAccessToken {
            await establishGuestSession()
        }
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

    private func performGoogleSignIn(linkingGuestToken: String?) async throws -> URL {
        try await withCheckedThrowingContinuation { continuation in
            let session = ASWebAuthenticationSession(
                url: api.googleStartURL(guestToken: linkingGuestToken),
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

    private static func guestLinkResult(from callback: URL) -> GuestLinkResult {
        let linkedRaw = queryValue("guest_linked", in: callback)?.lowercased()
        let guestLinked = linkedRaw == "true" || linkedRaw == "1"
        let count = Int(queryValue("linked_decks_count", in: callback) ?? "") ?? 0
        return GuestLinkResult(guestLinked: guestLinked, linkedDecksCount: max(count, 0))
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
