from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, cast
from urllib.parse import urlparse

import httpx
import jwt
from fastapi import HTTPException, Request
from jwt import PyJWKSet

from app.config import Settings, is_production

logger = logging.getLogger(__name__)

DEV_JWT_SECRET = "microlearn-dev-only-jwt-secret-do-not-use-in-production-32b"
MIN_JWT_SECRET_BYTES = 32
ACCESS_TOKEN_TTL = timedelta(days=30)
OAUTH_STATE_TTL = timedelta(minutes=10)
APPLE_ISSUER = "https://appleid.apple.com"
APPLE_JWKS_URL = "https://appleid.apple.com/auth/keys"
GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")
GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
DEFAULT_APP_REDIRECT = "microlearn://auth/callback"

Provider = Literal["apple", "google", "guest"]
FetchJWKS = Callable[[str], dict[str, Any]]
PostForm = Callable[[str, dict[str, str]], dict[str, Any]]

_warned_missing_secret = False


class AuthError(Exception):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class User:
    id: str
    provider: str
    provider_sub: str
    email: str | None
    display_name: str | None
    created_at: str
    last_login_at: str

    def public_dict(self) -> dict[str, str | None]:
        return {
            "id": self.id,
            "provider": self.provider,
            "email": self.email,
            "display_name": self.display_name,
        }


@dataclass(frozen=True)
class OAuthSignInResult:
    user: User
    guest_linked: bool = False
    linked_decks_count: int = 0


def _production_jwt_secret_error(secret: str) -> str | None:
    if not secret:
        return "AUTH_JWT_SECRET must be set in production"
    if secret == DEV_JWT_SECRET:
        return "AUTH_JWT_SECRET must not use the development fallback secret in production"
    if len(secret.encode("utf-8")) < MIN_JWT_SECRET_BYTES:
        return "AUTH_JWT_SECRET must be at least 32 bytes in production"
    return None


def jwt_secret(settings: Settings) -> str:
    global _warned_missing_secret
    secret = (settings.auth_jwt_secret or "").strip()
    if is_production():
        error = _production_jwt_secret_error(secret)
        if error:
            raise RuntimeError(error)
        return secret
    if secret:
        return secret
    if not _warned_missing_secret:
        logger.warning("AUTH_JWT_SECRET is unset; using a development-only fallback secret")
        _warned_missing_secret = True
    return DEV_JWT_SECRET


def ensure_auth_secrets(settings: Settings) -> None:
    """Fail closed during process startup when production secrets are missing."""
    jwt_secret(settings)


def mint_access_token(user: User, settings: Settings) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": user.id,
        "provider": user.provider,
        "iat": int(now.timestamp()),
        "exp": int((now + ACCESS_TOKEN_TTL).timestamp()),
    }
    return jwt.encode(payload, jwt_secret(settings), algorithm="HS256")


def decode_hs256_token(token: str, settings: Settings) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, jwt_secret(settings), algorithms=["HS256"])
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("Token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthError("Invalid token") from exc
    if not isinstance(payload, dict):
        raise AuthError("Invalid token")
    return payload


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    payload = decode_hs256_token(token, settings)
    if not payload.get("sub"):
        raise AuthError("Invalid token")
    return payload


def mint_oauth_state(settings: Settings, app_redirect: str, guest_user_id: str | None = None) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "typ": "oauth_state",
        "app_redirect": app_redirect,
        "iat": int(now.timestamp()),
        "exp": int((now + OAUTH_STATE_TTL).timestamp()),
    }
    if guest_user_id:
        payload["guest_user_id"] = guest_user_id
    return jwt.encode(payload, jwt_secret(settings), algorithm="HS256")


def decode_oauth_state(token: str, settings: Settings) -> dict[str, Any]:
    payload = decode_hs256_token(token, settings)
    if payload.get("typ") != "oauth_state":
        raise AuthError("Invalid OAuth state")
    redirect = payload.get("app_redirect")
    if not isinstance(redirect, str) or not redirect:
        raise AuthError("Invalid OAuth state")
    return payload


def validate_app_redirect(raw: str | None) -> str:
    value = (raw or DEFAULT_APP_REDIRECT).strip() or DEFAULT_APP_REDIRECT
    parsed = urlparse(value)
    if parsed.scheme != "microlearn" or not parsed.netloc:
        raise HTTPException(
            status_code=400,
            detail="app_redirect must use the microlearn:// scheme",
        )
    return value


def default_fetch_jwks(url: str) -> dict[str, Any]:
    with httpx.Client(timeout=10.0) as client:
        response = client.get(url)
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict):
        raise AuthError("JWKS response was not an object")
    return payload


def default_post_form(url: str, data: dict[str, str]) -> dict[str, Any]:
    with httpx.Client(timeout=10.0) as client:
        response = client.post(url, data=data)
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict):
        raise AuthError("Token response was not an object")
    return payload


class JWKSVerifier:
    def __init__(
        self,
        *,
        jwks_url: str,
        issuers: tuple[str, ...],
        fetch_jwks: FetchJWKS | None = None,
        cache_ttl_seconds: int = 3600,
    ) -> None:
        self.jwks_url = jwks_url
        self.issuers = issuers
        self.fetch_jwks = fetch_jwks or default_fetch_jwks
        self.cache_ttl_seconds = cache_ttl_seconds
        self._jwks: dict[str, Any] | None = None
        self._jwks_loaded_at = 0.0

    def verify(self, token: str, audience: str | None) -> dict[str, Any]:
        expected_audience = (audience or "").strip()
        if not expected_audience:
            raise AuthError("Identity token audience is not configured")
        try:
            header = jwt.get_unverified_header(token)
        except jwt.InvalidTokenError as exc:
            raise AuthError("Invalid identity token") from exc
        key = self._resolve_key(header.get("kid") if isinstance(header.get("kid"), str) else None)
        options: dict[str, Any] = {
            "verify_aud": True,
            "require": ["exp", "iat", "sub"],
        }
        decode_kwargs: dict[str, Any] = {
            "algorithms": ["RS256"],
            "options": options,
            "audience": expected_audience,
        }
        if len(self.issuers) == 1:
            decode_kwargs["issuer"] = self.issuers[0]
        else:
            decode_kwargs["issuer"] = list(self.issuers)
        try:
            payload = jwt.decode(token, key, **decode_kwargs)
        except jwt.ExpiredSignatureError as exc:
            raise AuthError("Identity token has expired") from exc
        except jwt.InvalidAudienceError as exc:
            raise AuthError("Identity token audience is invalid") from exc
        except jwt.InvalidIssuerError as exc:
            raise AuthError("Identity token issuer is invalid") from exc
        except jwt.MissingRequiredClaimError as exc:
            raise AuthError("Identity token is missing a required claim") from exc
        except jwt.InvalidTokenError as exc:
            raise AuthError("Identity token signature is invalid") from exc
        if not isinstance(payload, dict) or not payload.get("sub"):
            raise AuthError("Identity token is missing a subject")
        return payload

    def _resolve_key(self, kid: str | None) -> Any:
        jwks = self._load_jwks()
        try:
            key_set = PyJWKSet.from_dict(jwks)
        except Exception as exc:
            raise AuthError("Unable to parse identity provider keys") from exc
        if kid:
            for jwk in key_set.keys:
                if jwk.key_id == kid:
                    return jwk.key
            self._jwks = None
            jwks = self._load_jwks()
            key_set = PyJWKSet.from_dict(jwks)
            for jwk in key_set.keys:
                if jwk.key_id == kid:
                    return jwk.key
            raise AuthError("Identity token signing key was not found")
        if not key_set.keys:
            raise AuthError("Identity provider returned no signing keys")
        return key_set.keys[0].key

    def _load_jwks(self) -> dict[str, Any]:
        now = datetime.now(UTC).timestamp()
        if self._jwks is not None and now - self._jwks_loaded_at < self.cache_ttl_seconds:
            return self._jwks
        try:
            payload = self.fetch_jwks(self.jwks_url)
        except AuthError:
            raise
        except Exception as exc:
            raise AuthError("Unable to fetch identity provider keys") from exc
        if "keys" not in payload:
            raise AuthError("Identity provider keys were malformed")
        self._jwks = payload
        self._jwks_loaded_at = now
        return payload


class AuthRuntime:
    def __init__(
        self,
        settings: Settings,
        *,
        apple_verifier: JWKSVerifier | None = None,
        google_verifier: JWKSVerifier | None = None,
        post_form: PostForm | None = None,
        fetch_jwks: FetchJWKS | None = None,
    ) -> None:
        self.settings = settings
        self.apple_verifier = apple_verifier or JWKSVerifier(
            jwks_url=APPLE_JWKS_URL,
            issuers=(APPLE_ISSUER,),
            fetch_jwks=fetch_jwks,
        )
        self.google_verifier = google_verifier or JWKSVerifier(
            jwks_url=GOOGLE_JWKS_URL,
            issuers=GOOGLE_ISSUERS,
            fetch_jwks=fetch_jwks,
        )
        self.post_form = post_form or default_post_form


def get_auth_runtime(request: Request) -> AuthRuntime:
    runtime = getattr(request.app.state, "auth", None)
    if isinstance(runtime, AuthRuntime):
        return runtime
    settings: Settings = request.app.state.settings
    runtime = AuthRuntime(settings)
    request.app.state.auth = runtime
    return runtime


def get_current_user(request: Request) -> User:
    header = request.headers.get("Authorization") or request.headers.get("authorization")
    if not header or not header.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = header.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    settings: Settings = request.app.state.settings
    try:
        payload = decode_access_token(token, settings)
    except AuthError as exc:
        raise HTTPException(
            status_code=401,
            detail=exc.message,
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    user = cast(User | None, request.app.state.db.get_user(str(payload["sub"])))
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("Authorization") or request.headers.get("authorization")
    if not header or not header.lower().startswith("bearer "):
        return None
    token = header.split(" ", 1)[1].strip()
    return token or None


def resolve_linkable_guest_user_id(request: Request, extra_token: str | None = None) -> str | None:
    """Return a guest user id from an optional token, or None if it cannot be linked.

    Missing, invalid, expired, or non-guest tokens are ignored so Apple/Google
    sign-in still succeeds.
    """
    candidates: list[str] = []
    header_token = _bearer_token(request)
    if header_token:
        candidates.append(header_token)
    extra = (extra_token or "").strip()
    if extra and extra not in candidates:
        candidates.append(extra)
    if not candidates:
        return None
    settings: Settings = request.app.state.settings
    db = request.app.state.db
    for token in candidates:
        try:
            payload = decode_access_token(token, settings)
        except AuthError:
            continue
        user = cast(User | None, db.get_user(str(payload["sub"])))
        if user is not None and user.provider == "guest":
            return user.id
    return None


def guest_user_id_from_oauth_state(payload: dict[str, Any], request: Request) -> str | None:
    raw = payload.get("guest_user_id")
    if not isinstance(raw, str) or not raw.strip():
        return None
    user = cast(User | None, request.app.state.db.get_user(raw.strip()))
    if user is None or user.provider != "guest":
        return None
    return user.id
