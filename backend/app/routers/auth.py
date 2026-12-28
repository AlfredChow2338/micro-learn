from urllib.parse import quote, urlencode, urlparse, urlunparse

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse

from app.auth import (
    DEFAULT_APP_REDIRECT,
    GOOGLE_AUTH_URL,
    GOOGLE_TOKEN_URL,
    AuthError,
    User,
    decode_oauth_state,
    get_auth_runtime,
    get_current_user,
    guest_user_id_from_oauth_state,
    mint_access_token,
    mint_oauth_state,
    resolve_linkable_guest_user_id,
    validate_app_redirect,
)
from app.rate_limit import enforce_guest_rate_limit
from app.schemas import (
    AppleAuthRequest,
    AuthProvider,
    AuthResponse,
    GoogleAuthRequest,
    MeResponse,
    UserOut,
)

router = APIRouter(prefix="/v1/auth", tags=["auth"])

PROVIDER_NOT_CONFIGURED = "Provider sign-in is not configured"


def _require_provider_client_id(raw: str | None) -> str:
    audience = (raw or "").strip()
    if not audience:
        raise HTTPException(status_code=503, detail=PROVIDER_NOT_CONFIGURED)
    return audience


def _provider(value: str) -> AuthProvider:
    if value == "apple":
        return "apple"
    if value == "google":
        return "google"
    return "guest"


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        provider=_provider(user.provider),
        email=user.email,
        display_name=user.display_name,
    )


def _auth_response(
    user: User,
    request: Request,
    *,
    guest_linked: bool = False,
    linked_decks_count: int = 0,
) -> AuthResponse:
    token = mint_access_token(user, request.app.state.settings)
    return AuthResponse(
        access_token=token,
        token_type="bearer",
        user=_user_out(user),
        guest_linked=guest_linked,
        linked_decks_count=linked_decks_count,
    )


def _redirect_with_query(app_redirect: str, params: dict[str, str]) -> str:
    parsed = urlparse(app_redirect)
    query = urlencode(params)
    return urlunparse(parsed._replace(query=query))


def _claim_email(claims: dict[str, object], fallback: str | None) -> str | None:
    raw = claims.get("email")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    if fallback and fallback.strip():
        return fallback.strip()
    return None


def _claim_name(claims: dict[str, object], fallback: str | None) -> str | None:
    if fallback and fallback.strip():
        return fallback.strip()
    raw = claims.get("name")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return None


@router.post("/apple", response_model=AuthResponse)
def sign_in_with_apple(body: AppleAuthRequest, request: Request) -> AuthResponse:
    runtime = get_auth_runtime(request)
    settings = request.app.state.settings
    audience = _require_provider_client_id(settings.apple_client_id)
    try:
        claims = runtime.apple_verifier.verify(body.identity_token, audience)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=exc.message) from exc
    result = request.app.state.db.complete_oauth_sign_in(
        provider="apple",
        provider_sub=str(claims["sub"]),
        email=_claim_email(claims, body.email),
        display_name=_claim_name(claims, body.full_name),
        guest_user_id=resolve_linkable_guest_user_id(request, body.guest_token),
    )
    return _auth_response(
        result.user,
        request,
        guest_linked=result.guest_linked,
        linked_decks_count=result.linked_decks_count,
    )


@router.post("/google", response_model=AuthResponse)
def sign_in_with_google(body: GoogleAuthRequest, request: Request) -> AuthResponse:
    runtime = get_auth_runtime(request)
    settings = request.app.state.settings
    audience = _require_provider_client_id(settings.google_client_id)
    try:
        claims = runtime.google_verifier.verify(body.id_token, audience)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=exc.message) from exc
    result = request.app.state.db.complete_oauth_sign_in(
        provider="google",
        provider_sub=str(claims["sub"]),
        email=_claim_email(claims, None),
        display_name=_claim_name(claims, None),
        guest_user_id=resolve_linkable_guest_user_id(request, body.guest_token),
    )
    return _auth_response(
        result.user,
        request,
        guest_linked=result.guest_linked,
        linked_decks_count=result.linked_decks_count,
    )


@router.get("/google/start")
def start_google_oauth(
    request: Request,
    app_redirect: str | None = Query(default=None),
    guest_token: str | None = Query(default=None),
) -> RedirectResponse:
    settings = request.app.state.settings
    if not settings.google_oauth_configured:
        raise HTTPException(
            status_code=503,
            detail="Google OAuth is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET.",
        )
    redirect = validate_app_redirect(app_redirect)
    guest_user_id = resolve_linkable_guest_user_id(request, guest_token)
    state = mint_oauth_state(settings, redirect, guest_user_id=guest_user_id)
    callback = (settings.google_redirect_uri or "").strip() or str(
        request.base_url.replace(path="/v1/auth/google/callback")
    )
    # Starlette URL.replace(path=...) keeps scheme/host; fall back if needed.
    if not callback.endswith("/v1/auth/google/callback"):
        callback = str(request.base_url).rstrip("/") + "/v1/auth/google/callback"
    params = {
        "client_id": settings.google_client_id or "",
        "redirect_uri": callback,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    return RedirectResponse(f"{GOOGLE_AUTH_URL}?{urlencode(params)}", status_code=302)


@router.get("/google/callback")
def google_oauth_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
) -> RedirectResponse:
    settings = request.app.state.settings
    app_redirect = DEFAULT_APP_REDIRECT
    try:
        if error:
            raise AuthError(error)
        if not code or not state:
            raise AuthError("Missing Google OAuth code or state")
        state_payload = decode_oauth_state(state, settings)
        app_redirect = validate_app_redirect(str(state_payload["app_redirect"]))
        if not settings.google_oauth_configured:
            raise AuthError("Google OAuth is not configured")
        runtime = get_auth_runtime(request)
        callback = (settings.google_redirect_uri or "").strip() or (
            str(request.base_url).rstrip("/") + "/v1/auth/google/callback"
        )
        token_payload = runtime.post_form(
            GOOGLE_TOKEN_URL,
            {
                "code": code,
                "client_id": settings.google_client_id or "",
                "client_secret": settings.google_client_secret or "",
                "redirect_uri": callback,
                "grant_type": "authorization_code",
            },
        )
        id_token = token_payload.get("id_token")
        if not isinstance(id_token, str) or not id_token:
            raise AuthError("Google token response did not include an id_token")
        audience = (settings.google_client_id or "").strip()
        if not audience:
            raise AuthError("Google OAuth is not configured")
        claims = runtime.google_verifier.verify(id_token, audience)
        result = request.app.state.db.complete_oauth_sign_in(
            provider="google",
            provider_sub=str(claims["sub"]),
            email=_claim_email(claims, None),
            display_name=_claim_name(claims, None),
            guest_user_id=guest_user_id_from_oauth_state(state_payload, request),
        )
        access_token = mint_access_token(result.user, settings)
        return RedirectResponse(
            _redirect_with_query(
                app_redirect,
                {
                    "token": access_token,
                    "guest_linked": "true" if result.guest_linked else "false",
                    "linked_decks_count": str(result.linked_decks_count),
                },
            ),
            status_code=302,
        )
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, str) else "Google sign-in failed"
        return RedirectResponse(
            f"{app_redirect}?error={quote(detail, safe='')}",
            status_code=302,
        )
    except AuthError as exc:
        return RedirectResponse(
            f"{app_redirect}?error={quote(exc.message, safe='')}",
            status_code=302,
        )
    except Exception:
        return RedirectResponse(
            f"{app_redirect}?error={quote('Google sign-in failed', safe='')}",
            status_code=302,
        )


@router.post("/guest", response_model=AuthResponse)
def sign_in_as_guest(request: Request) -> AuthResponse:
    enforce_guest_rate_limit(request)
    user = request.app.state.db.create_guest_user()
    return _auth_response(user, request)


@router.get("/me", response_model=MeResponse)
def read_me(user: User = Depends(get_current_user)) -> MeResponse:
    return MeResponse(user=_user_out(user))


@router.delete("/me", status_code=204)
def delete_me(request: Request, user: User = Depends(get_current_user)) -> Response:
    request.app.state.db.delete_user(user.id)
    return Response(status_code=204)
