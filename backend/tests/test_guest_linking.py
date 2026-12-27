from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import jwt
from app.auth import decode_oauth_state
from app.config import Settings
from app.database import Database
from app.main import create_app
from fastapi.testclient import TestClient

from tests.test_auth import APPLE_AUD, GOOGLE_AUD, _base_claims, _rsa_pair, _runtime_for, _sign


def _guest_session(client: TestClient) -> tuple[dict[str, str], str]:
    response = client.post("/v1/auth/guest")
    assert response.status_code == 200, response.text
    body = response.json()
    token = str(body["access_token"])
    return {"Authorization": f"Bearer {token}"}, str(body["user"]["id"])


def _seed_guest_progress(client: TestClient, headers: dict[str, str], sample_txt: Path) -> dict[str, Any]:
    with sample_txt.open("rb") as handle:
        uploaded = client.post(
            "/v1/materials",
            files={"file": ("photosynthesis.txt", handle, "text/plain")},
            data={"title": "Photosynthesis"},
            headers=headers,
        )
    assert uploaded.status_code == 200, uploaded.text
    deck_id = uploaded.json()["id"]
    match: dict[str, Any] | None = None
    for _ in range(20):
        listed = client.get("/v1/decks", headers=headers).json()["decks"]
        match = next(deck for deck in listed if deck["id"] == deck_id)
        if match["status"] in {"ready", "failed"}:
            break
    assert match is not None
    assert match["status"] == "ready", match

    session = client.post("/v1/sessions", json={"deck_id": deck_id, "card_count": 5}, headers=headers)
    assert session.status_code == 200, session.text
    card = session.json()["cards"][0]
    payload = client.app.state.db.get_card(card["id"])  # type: ignore[attr-defined]
    assert payload is not None
    stored = payload["payload"]
    answer: dict[str, Any] = {"card_id": card["id"]}
    if card["type"] == "mcq":
        answer["selected_option_index"] = (stored["correct_index"] + 1) % 4
    elif card["type"] == "fill_blank":
        answer["filled_text"] = "wrong-chip"
    else:
        answer["self_rating"] = "review_again"
    answered = client.post(
        f"/v1/sessions/{session.json()['session_id']}/answers",
        json=answer,
        headers=headers,
    )
    assert answered.status_code == 200, answered.text
    weaknesses = client.get("/v1/weaknesses", headers=headers).json()
    assert weaknesses["total_count"] >= 1
    return {
        "deck_id": deck_id,
        "session_id": session.json()["session_id"],
        "card_id": card["id"],
        "weakness_count": weaknesses["total_count"],
    }


def _assert_progress_owned_by(
    client: TestClient,
    headers: dict[str, str],
    progress: dict[str, Any],
    *,
    guest_headers: dict[str, str],
    guest_user_id: str,
) -> None:
    decks = client.get("/v1/decks", headers=headers).json()["decks"]
    assert any(deck["id"] == progress["deck_id"] for deck in decks)
    session = client.app.state.db.get_session(progress["session_id"])  # type: ignore[attr-defined]
    assert session is not None
    me = client.get("/v1/auth/me", headers=headers)
    assert me.status_code == 200, me.text
    assert session["user_id"] == me.json()["user"]["id"]
    weaknesses = client.get("/v1/weaknesses", headers=headers).json()
    assert weaknesses["total_count"] >= progress["weakness_count"]
    stale = client.get("/v1/auth/me", headers=guest_headers)
    assert stale.status_code == 401
    assert client.app.state.db.get_user(guest_user_id) is None  # type: ignore[attr-defined]


def _apple_app(settings: Settings) -> tuple[Any, Any, TestClient]:
    private_key, jwks = _rsa_pair()
    configured = settings.model_copy(update={"apple_client_id": APPLE_AUD})
    runtime = _runtime_for(configured, apple_jwks=jwks, google_jwks={"keys": []})
    app = create_app(configured, auth_runtime=runtime)
    return private_key, configured, TestClient(app)


def _apple_token(private_key: Any, subject: str, email: str, name: str) -> str:
    return _sign(
        private_key,
        _base_claims(
            issuer="https://appleid.apple.com",
            audience=APPLE_AUD,
            subject=subject,
            email=email,
            name=name,
        ),
    )


def test_guest_links_to_new_apple_account(settings: Settings, sample_txt: Path) -> None:
    private_key, _configured, client = _apple_app(settings)
    with client:
        guest_headers, guest_user_id = _guest_session(client)
        progress = _seed_guest_progress(client, guest_headers, sample_txt)
        token = _apple_token(private_key, "apple-new-guest", "new@example.com", "New Apple")
        linked = client.post(
            "/v1/auth/apple",
            json={"identity_token": token, "full_name": "New Apple", "email": "new@example.com"},
            headers=guest_headers,
        )
        assert linked.status_code == 200, linked.text
        assert linked.json()["user"]["provider"] == "apple"
        assert linked.json()["user"]["id"] != guest_user_id
        assert linked.json()["guest_linked"] is True
        assert linked.json()["linked_decks_count"] == 1
        apple_headers = {"Authorization": f"Bearer {linked.json()['access_token']}"}
        _assert_progress_owned_by(
            client,
            apple_headers,
            progress,
            guest_headers=guest_headers,
            guest_user_id=guest_user_id,
        )


def test_guest_links_to_existing_apple_account(settings: Settings, sample_txt: Path) -> None:
    private_key, _configured, client = _apple_app(settings)
    with client:
        token = _apple_token(private_key, "apple-existing", "existing@example.com", "Existing")
        first = client.post("/v1/auth/apple", json={"identity_token": token, "full_name": "Existing"})
        assert first.status_code == 200, first.text
        apple_user_id = first.json()["user"]["id"]
        apple_headers = {"Authorization": f"Bearer {first.json()['access_token']}"}
        existing_progress = _seed_guest_progress(client, apple_headers, sample_txt)

        guest_headers, guest_user_id = _guest_session(client)
        guest_progress = _seed_guest_progress(client, guest_headers, sample_txt)
        linked = client.post(
            "/v1/auth/apple",
            json={"identity_token": token, "guest_token": guest_headers["Authorization"].split(" ", 1)[1]},
        )
        assert linked.status_code == 200, linked.text
        assert linked.json()["user"]["id"] == apple_user_id
        assert linked.json()["guest_linked"] is True
        assert linked.json()["linked_decks_count"] == 1
        merged_headers = {"Authorization": f"Bearer {linked.json()['access_token']}"}
        decks = client.get("/v1/decks", headers=merged_headers).json()["decks"]
        deck_ids = {deck["id"] for deck in decks}
        assert existing_progress["deck_id"] in deck_ids
        assert guest_progress["deck_id"] in deck_ids
        weaknesses = client.get("/v1/weaknesses", headers=merged_headers).json()
        assert weaknesses["total_count"] >= existing_progress["weakness_count"] + guest_progress["weakness_count"]
        assert client.get("/v1/auth/me", headers=guest_headers).status_code == 401
        assert client.app.state.db.get_user(guest_user_id) is None  # type: ignore[attr-defined]


def test_invalid_guest_token_does_not_block_apple_sign_in(settings: Settings) -> None:
    private_key, configured, client = _apple_app(settings)
    with client:
        token = _apple_token(private_key, "apple-ignore-guest", "ignore@example.com", "Ignore")
        apple_user = client.post("/v1/auth/apple", json={"identity_token": token})
        assert apple_user.status_code == 200, apple_user.text
        non_guest = apple_user.json()["access_token"]

        ignored_invalid = client.post(
            "/v1/auth/apple",
            json={"identity_token": token},
            headers={"Authorization": "Bearer not-a-real-token"},
        )
        assert ignored_invalid.status_code == 200, ignored_invalid.text
        assert ignored_invalid.json()["user"]["id"] == apple_user.json()["user"]["id"]
        assert ignored_invalid.json()["guest_linked"] is False
        assert ignored_invalid.json()["linked_decks_count"] == 0

        ignored_non_guest = client.post(
            "/v1/auth/apple",
            json={"identity_token": token, "guest_token": non_guest},
        )
        assert ignored_non_guest.status_code == 200, ignored_non_guest.text
        assert ignored_non_guest.json()["guest_linked"] is False
        assert ignored_non_guest.json()["linked_decks_count"] == 0

        db = Database(configured)
        guest = db.create_guest_user()
        payload = {
            "sub": guest.id,
            "provider": "guest",
            "iat": int((datetime.now(UTC) - timedelta(days=40)).timestamp()),
            "exp": int((datetime.now(UTC) - timedelta(days=10)).timestamp()),
        }
        expired_token = jwt.encode(payload, configured.auth_jwt_secret, algorithm="HS256")
        ignored_expired = client.post(
            "/v1/auth/apple",
            json={"identity_token": token},
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        assert ignored_expired.status_code == 200, ignored_expired.text
        assert ignored_expired.json()["guest_linked"] is False
        assert ignored_expired.json()["linked_decks_count"] == 0
        assert db.get_user(guest.id) is not None


def test_guest_links_to_new_and_existing_google_accounts(settings: Settings, sample_txt: Path) -> None:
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
                subject="google-link-user",
                email="google@example.com",
                name="Google User",
            ),
        )
        guest_headers, guest_user_id = _guest_session(client)
        progress = _seed_guest_progress(client, guest_headers, sample_txt)
        linked = client.post("/v1/auth/google", json={"id_token": token}, headers=guest_headers)
        assert linked.status_code == 200, linked.text
        assert linked.json()["guest_linked"] is True
        assert linked.json()["linked_decks_count"] == 1
        google_headers = {"Authorization": f"Bearer {linked.json()['access_token']}"}
        _assert_progress_owned_by(
            client,
            google_headers,
            progress,
            guest_headers=guest_headers,
            guest_user_id=guest_user_id,
        )

        guest_headers_2, guest_user_id_2 = _guest_session(client)
        progress_2 = _seed_guest_progress(client, guest_headers_2, sample_txt)
        linked_existing = client.post(
            "/v1/auth/google",
            json={"id_token": token},
            headers=guest_headers_2,
        )
        assert linked_existing.status_code == 200, linked_existing.text
        assert linked_existing.json()["user"]["id"] == linked.json()["user"]["id"]
        assert linked_existing.json()["guest_linked"] is True
        assert linked_existing.json()["linked_decks_count"] == 1
        merged = {"Authorization": f"Bearer {linked_existing.json()['access_token']}"}
        decks = {deck["id"] for deck in client.get("/v1/decks", headers=merged).json()["decks"]}
        assert progress["deck_id"] in decks
        assert progress_2["deck_id"] in decks
        assert client.app.state.db.get_user(guest_user_id_2) is None  # type: ignore[attr-defined]


def test_google_oauth_carries_guest_user_in_state(settings: Settings, sample_txt: Path) -> None:
    private_key, jwks = _rsa_pair()
    id_token = _sign(
        private_key,
        _base_claims(
            issuer="https://accounts.google.com",
            audience=GOOGLE_AUD,
            subject="google-oauth-guest",
            email="oauth-guest@example.com",
            name="OAuth Guest",
        ),
    )

    def post_form(url: str, data: dict[str, str]) -> dict[str, Any]:
        assert url == "https://oauth2.googleapis.com/token"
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
        guest_headers, guest_user_id = _guest_session(client)
        progress = _seed_guest_progress(client, guest_headers, sample_txt)
        guest_token = guest_headers["Authorization"].split(" ", 1)[1]
        start = client.get(
            "/v1/auth/google/start",
            params={"guest_token": guest_token},
            follow_redirects=False,
        )
        assert start.status_code == 302, start.text
        state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
        payload = decode_oauth_state(state, configured)
        assert payload["guest_user_id"] == guest_user_id

        callback = client.get(
            "/v1/auth/google/callback",
            params={"code": "auth-code-guest", "state": state},
            follow_redirects=False,
        )
        assert callback.status_code == 302, callback.text
        callback_query = parse_qs(urlparse(callback.headers["location"]).query)
        assert callback_query["guest_linked"] == ["true"]
        assert callback_query["linked_decks_count"] == ["1"]
        token = callback_query["token"][0]
        google_headers = {"Authorization": f"Bearer {token}"}
        _assert_progress_owned_by(
            client,
            google_headers,
            progress,
            guest_headers=guest_headers,
            guest_user_id=guest_user_id,
        )

        ignored = client.get(
            "/v1/auth/google/start",
            params={"guest_token": "invalid-guest-token"},
            follow_redirects=False,
        )
        assert ignored.status_code == 302, ignored.text
        ignored_state = parse_qs(urlparse(ignored.headers["location"]).query)["state"][0]
        ignored_payload = decode_oauth_state(ignored_state, configured)
        assert "guest_user_id" not in ignored_payload
