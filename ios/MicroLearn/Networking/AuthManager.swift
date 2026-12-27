import AuthenticationServices
import Combine
import Foundation
import UIKit

enum AuthState: Equatable {
    case loading
    case unauthenticated
    case authenticated(UserProfile)
}

@MainActor
final class AuthManager: NSObject, ObservableObject {
    @Published private(set) var state: AuthState = .loading
    @Published var errorMessage: String?
    @Published var isBusy = false

    let api: APIClient

    private var appleCoordinator: AppleSignInCoordinator?
    private var googleSession: ASWebAuthenticationSession?
    private let presentationProvider = AuthPresentationProvider()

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

    func restoreSession() async {
        state = .loading
        errorMessage = nil
        guard KeychainStore.readAccessToken() != nil else {
            state = .unauthenticated
            return
        }
        do {
            let user = try await api.fetchMe()
            state = .authenticated(user)
        } catch {
            KeychainStore.deleteAccessToken()
            state = .unauthenticated
        }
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
                email: credential.email
            )
            try self.persist(response)
        }
    }

    func signInWithGoogle() async {
        await runAuth {
            try await self.api.ensureGoogleOAuthConfigured()
            let callback = try await self.performGoogleSignIn()
            if let error = Self.queryValue("error", in: callback), !error.isEmpty {
                throw APIClientError.badStatus(400, error)
            }
            guard let token = Self.queryValue("token", in: callback), !token.isEmpty else {
                throw APIClientError.badStatus(-1, "Google sign-in did not return a session token.")
            }
            KeychainStore.saveAccessToken(token)
            let user = try await self.api.fetchMe()
            self.state = .authenticated(user)
        }
    }

    func signInAsGuest() async {
        await runAuth {
            let response = try await self.api.signInAsGuest()
            try self.persist(response)
        }
    }

    func signOut() {
        KeychainStore.deleteAccessToken()
        errorMessage = nil
        state = .unauthenticated
    }

    func deleteAccount() async {
        isBusy = true
        defer { isBusy = false }
        do {
            try await api.deleteAccount()
            KeychainStore.deleteAccessToken()
            errorMessage = nil
            state = .unauthenticated
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func handleUnauthorized() {
        KeychainStore.deleteAccessToken()
        if case .authenticated = state {
            state = .unauthenticated
        } else if case .loading = state {
            state = .unauthenticated
        }
    }

    private func persist(_ response: AuthResponse) throws {
        KeychainStore.saveAccessToken(response.accessToken)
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

    private func performGoogleSignIn() async throws -> URL {
        try await withCheckedThrowingContinuation { continuation in
            let guestToken = currentUser?.provider == .guest ? KeychainStore.readAccessToken() : nil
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
