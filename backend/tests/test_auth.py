from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import jwt
from app.auth import APPLE_ISSUER, GOOGLE_ISSUERS, AuthRuntime, JWKSVerifier
from app.config import Settings
from app.main import create_app
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm

from tests.conftest import upload_txt

APPLE_AUD = "com.alfredchow.microlearn"
GOOGLE_AUD = "google-client-id.apps.googleusercontent.com"


def _rsa_pair() -> tuple[Any, dict[str, Any]]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = "test-key"
    public_jwk["use"] = "sig"
    public_jwk["alg"] = "RS256"
    return private_key, {"keys": [public_jwk]}


def _sign(private_key: Any, claims: dict[str, Any], kid: str = "test-key") -> str:
    return jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": kid})


def _base_claims(*, issuer: str, audience: str, subject: str, email: str, name: str) -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "iss": issuer,
        "aud": audience,
        "sub": subject,
        "email": email,
        "name": name,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=1)).timestamp()),
    }


def _runtime_for(
    settings: Settings,
    *,
    apple_jwks: dict[str, Any] | None = None,
    google_jwks: dict[str, Any] | None = None,
    post_form: Any = None,
) -> AuthRuntime:
    def fetch_apple(_url: str) -> dict[str, Any]:
        assert apple_jwks is not None
        return apple_jwks

    def fetch_google(_url: str) -> dict[str, Any]:
        assert google_jwks is not None
        return google_jwks

    return AuthRuntime(
        settings,
        apple_verifier=JWKSVerifier(
            jwks_url="https://apple.test/keys",
            issuers=(APPLE_ISSUER,),
            fetch_jwks=fetch_apple,
        ),
        google_verifier=JWKSVerifier(
            jwks_url="https://google.test/certs",
            issuers=GOOGLE_ISSUERS,
            fetch_jwks=fetch_google,
        ),
        post_form=post_form,
    )


def test_guest_sign_in_and_me(anon_client: TestClient) -> None:
    response = anon_client.post("/v1/auth/guest")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["user"]["provider"] == "guest"
    assert body["user"]["display_name"] == "Guest"
    assert body["guest_linked"] is False
    assert body["linked_decks_count"] == 0
    me = anon_client.get("/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200, me.text
    assert me.json()["user"]["id"] == body["user"]["id"]


def test_unauthenticated_user_endpoints_return_401(anon_client: TestClient) -> None:
    for method, path in [
        ("GET", "/v1/decks"),
        ("POST", "/v1/materials"),
        ("POST", "/v1/sessions"),
        ("GET", "/v1/weaknesses"),
        ("GET", "/v1/auth/me"),
        ("DELETE", "/v1/auth/me"),
    ]:
        response = anon_client.request(method, path)
        assert response.status_code == 401, (path, response.text)
    health = anon_client.get("/health")
    assert health.status_code == 200


def test_apple_token_verification_valid_bad_signature_and_audience(settings: Settings) -> None:
    private_key, jwks = _rsa_pair()
    other_key, _other_jwks = _rsa_pair()
    configured = settings.model_copy(update={"apple_client_id": APPLE_AUD})
    runtime = _runtime_for(configured, apple_jwks=jwks, google_jwks={"keys": []})
    app = create_app(configured, auth_runtime=runtime)
    with TestClient(app) as client:
        valid = _sign(
            private_key,
            _base_claims(
                issuer=APPLE_ISSUER,
                audience=APPLE_AUD,
                subject="apple-user-1",
                email="ada@example.com",
                name="Ada",
            ),
        )
        ok = client.post(
            "/v1/auth/apple",
            json={"identity_token": valid, "full_name": "Ada Lovelace", "email": "ada@example.com"},
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["user"]["provider"] == "apple"
        assert ok.json()["user"]["email"] == "ada@example.com"
        assert ok.json()["user"]["display_name"] == "Ada Lovelace"
        assert ok.json()["guest_linked"] is False
        assert ok.json()["linked_decks_count"] == 0

        bad_sig = _sign(
            other_key,
            _base_claims(
                issuer=APPLE_ISSUER,
                audience=APPLE_AUD,
                subject="apple-user-2",
                email="bad@example.com",
                name="Bad",
            ),
        )
        denied = client.post("/v1/auth/apple", json={"identity_token": bad_sig})
        assert denied.status_code == 401

        wrong_aud = _sign(
            private_key,
            _base_claims(
                issuer=APPLE_ISSUER,
                audience="com.other.app",
                subject="apple-user-3",
                email="aud@example.com",
                name="Aud",
            ),
        )
        audience = client.post("/v1/auth/apple", json={"identity_token": wrong_aud})
        assert audience.status_code == 401


def test_google_id_token_verification(settings: Settings) -> None:
    private_key, jwks = _rsa_pair()
    configured = settings.model_copy(update={"google_client_id": GOOGLE_AUD})
    runtime = _runtime_for(configured, apple_jwks={"keys": []}, google_jwks=jwks)
    app = create_app(configured, auth_runtime=runtime)
    with TestClient(app) as client:
        token = _sign(
            private_key,
            _base_claims(
                issuer="https://accounts.google.com",
                audience=GOOGLE_AUD,
                subject="google-user-1",
                email="grace@example.com",
                name="Grace Hopper",
            ),
        )
        ok = client.post("/v1/auth/google", json={"id_token": token})
        assert ok.status_code == 200, ok.text
        assert ok.json()["user"]["provider"] == "google"
        assert ok.json()["user"]["email"] == "grace@example.com"
        assert ok.json()["user"]["display_name"] == "Grace Hopper"

        bare_issuer = _sign(
            private_key,
            _base_claims(
                issuer="accounts.google.com",
                audience=GOOGLE_AUD,
                subject="google-user-2",
                email="alan@example.com",
                name="Alan Turing",
            ),
        )
        second = client.post("/v1/auth/google", json={"id_token": bare_issuer})
        assert second.status_code == 200, second.text


def test_google_oauth_start_and_callback_redirect(settings: Settings) -> None:
    private_key, jwks = _rsa_pair()
    id_token = _sign(
        private_key,
        _base_claims(
            issuer="https://accounts.google.com",
            audience=GOOGLE_AUD,
            subject="google-oauth-user",
            email="oauth@example.com",
            name="OAuth User",
        ),
    )

    def post_form(url: str, data: dict[str, str]) -> dict[str, Any]:
        assert url == "https://oauth2.googleapis.com/token"
        assert data["code"] == "auth-code-1"
        assert data["grant_type"] == "authorization_code"
        return {"id_token": id_token, "access_token": "google-access"}

    configured = settings.model_copy(
        update={
            "google_client_id": GOOGLE_AUD,
            "google_client_secret": "google-secret",
            "google_redirect_uri": "https://api.example.com/v1/auth/google/callback",
        }
    )
    runtime = _runtime_for(configured, apple_jwks={"keys": []}, google_jwks=jwks, post_form=post_form)
    app = create_app(configured, auth_runtime=runtime)
    with TestClient(app) as client:
        missing = client.get("/v1/auth/google/start", follow_redirects=False)
        # configured, so this should redirect
        assert missing.status_code == 302, missing.text
        location = missing.headers["location"]
        parsed = urlparse(location)
        assert parsed.netloc == "accounts.google.com"
        query = parse_qs(parsed.query)
        assert query["scope"] == ["openid email profile"]
        assert query["response_type"] == ["code"]
        assert query["redirect_uri"] == ["https://api.example.com/v1/auth/google/callback"]
        state = query["state"][0]

        blocked = client.get(
            "/v1/auth/google/start",
            params={"app_redirect": "https://evil.example/callback"},
            follow_redirects=False,
        )
        assert blocked.status_code == 400

        callback = client.get(
            "/v1/auth/google/callback",
            params={"code": "auth-code-1", "state": state},
            follow_redirects=False,
        )
        assert callback.status_code == 302, callback.text
        redirected = urlparse(callback.headers["location"])
        assert redirected.scheme == "microlearn"
        assert redirected.netloc == "auth"
        token = parse_qs(redirected.query)["token"][0]
        assert parse_qs(redirected.query)["guest_linked"] == ["false"]
        assert parse_qs(redirected.query)["linked_decks_count"] == ["0"]
        me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200, me.text
        assert me.json()["user"]["provider"] == "google"
        assert me.json()["user"]["email"] == "oauth@example.com"


def test_google_start_returns_503_when_unconfigured(anon_client: TestClient) -> None:
    response = anon_client.get("/v1/auth/google/start", follow_redirects=False)
    assert response.status_code == 503
    assert "GOOGLE_CLIENT_ID" in response.json()["detail"]


def test_delete_account_cascades_user_data(client: TestClient, sample_txt: Path) -> None:
    deck = upload_txt(client, sample_txt)
    session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
    card = session["cards"][0]
    payload = client.app.state.db.get_card(card["id"])  # type: ignore[attr-defined]
    assert payload is not None
    body: dict[str, Any] = {"card_id": card["id"]}
    stored = payload["payload"]
    if card["type"] == "mcq":
        body["selected_option_index"] = (stored["correct_index"] + 1) % 4
    elif card["type"] == "fill_blank":
        body["filled_text"] = "wrong-chip"
    else:
        body["self_rating"] = "review_again"
    answered = client.post(f"/v1/sessions/{session['session_id']}/answers", json=body)
    assert answered.status_code == 200, answered.text
    weaknesses = client.get("/v1/weaknesses")
    assert weaknesses.json()["total_count"] >= 1

    deleted = client.delete("/v1/auth/me")
    assert deleted.status_code == 204, deleted.text
    me = client.get("/v1/auth/me")
    assert me.status_code == 401
    decks = client.get("/v1/decks")
    assert decks.status_code == 401
    db = client.app.state.db  # type: ignore[attr-defined]
    assert db.get_deck(deck["id"]) is None
    assert db.get_session(session["session_id"]) is None
    assert db.get_card(card["id"]) is None
    assert db.list_unresolved_weaknesses() == []


def _guest_headers(client: TestClient) -> dict[str, str]:
    response = client.post("/v1/auth/guest")
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_cross_user_isolation(anon_client: TestClient, sample_txt: Path) -> None:
    headers_a = _guest_headers(anon_client)
    headers_b = _guest_headers(anon_client)

    with sample_txt.open("rb") as handle:
        uploaded = anon_client.post(
            "/v1/materials",
            files={"file": ("photosynthesis.txt", handle, "text/plain")},
            data={"title": "Photosynthesis"},
            headers=headers_a,
        )
    assert uploaded.status_code == 200, uploaded.text
    deck_id = uploaded.json()["id"]
    for _ in range(20):
        listed = anon_client.get("/v1/decks", headers=headers_a).json()["decks"]
        match = next(deck for deck in listed if deck["id"] == deck_id)
        if match["status"] in {"ready", "failed"}:
            break
    else:
        raise AssertionError("Deck did not finish processing")
    assert match["status"] == "ready"

    decks_b = anon_client.get("/v1/decks", headers=headers_b).json()["decks"]
    assert decks_b == []

    stolen_session = anon_client.post("/v1/sessions", json={"deck_id": deck_id}, headers=headers_b)
    assert stolen_session.status_code == 404

    session = anon_client.post("/v1/sessions", json={"deck_id": deck_id}, headers=headers_a)
    assert session.status_code == 200, session.text
    session_id = session.json()["session_id"]
    card = session.json()["cards"][0]
    payload = anon_client.app.state.db.get_card(card["id"])  # type: ignore[attr-defined]
    assert payload is not None
    stored = payload["payload"]
    answer: dict[str, Any] = {"card_id": card["id"]}
    if card["type"] == "mcq":
        answer["selected_option_index"] = (stored["correct_index"] + 1) % 4
    elif card["type"] == "fill_blank":
        answer["filled_text"] = "wrong-chip"
    else:
        answer["self_rating"] = "review_again"

    stolen_answer = anon_client.post(
        f"/v1/sessions/{session_id}/answers",
        json=answer,
        headers=headers_b,
    )
    assert stolen_answer.status_code == 404
    stolen_complete = anon_client.post(f"/v1/sessions/{session_id}/complete", headers=headers_b)
    assert stolen_complete.status_code == 404

    answered = anon_client.post(
        f"/v1/sessions/{session_id}/answers",
        json=answer,
        headers=headers_a,
    )
    assert answered.status_code == 200, answered.text
    weaknesses_a = anon_client.get("/v1/weaknesses", headers=headers_a).json()
    assert weaknesses_a["total_count"] >= 1
    weaknesses_b = anon_client.get("/v1/weaknesses", headers=headers_b).json()
    assert weaknesses_b["total_count"] == 0
    drill_b = anon_client.post("/v1/sessions/weaknesses", json={}, headers=headers_b)
    assert drill_b.status_code == 400
