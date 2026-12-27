from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient

from tests.e2e.helpers import STUDY_PASTE, answer_card, complete_session, guest_headers
from tests.test_auth import APPLE_AUD, GOOGLE_AUD, _base_claims, _rsa_pair, _runtime_for, _sign


def _seed_guest_round(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    uploaded = client.post(
        "/v1/materials",
        data={"title": "Guest notes", "text": STUDY_PASTE},
        headers=headers,
    )
    assert uploaded.status_code == 200, uploaded.text
    deck_id = uploaded.json()["id"]
    listed = client.get("/v1/decks", headers=headers).json()["decks"]
    deck = next(item for item in listed if item["id"] == deck_id)
    for _ in range(20):
        if deck["status"] in {"ready", "failed"}:
            break
        listed = client.get("/v1/decks", headers=headers).json()["decks"]
        deck = next(item for item in listed if item["id"] == deck_id)
    assert deck["status"] == "ready", deck

    session = client.post(
        "/v1/sessions",
        json={"deck_id": deck_id, "card_count": 5},
        headers=headers,
    )
    assert session.status_code == 200, session.text
    body = session.json()
    missed = body["cards"][0]
    answer_card(client, body["session_id"], missed, correct=False, headers=headers)
    for card in body["cards"][1:]:
        answer_card(client, body["session_id"], card, correct=True, headers=headers)
    complete_session(client, body["session_id"], headers=headers)
    weaknesses = client.get("/v1/weaknesses", headers=headers).json()
    assert weaknesses["total_count"] >= 1
    return {"deck_id": deck_id, "session_id": body["session_id"], "card_id": missed["id"]}


def test_guest_session_can_study_then_read_profile(anon_client: TestClient) -> None:
    headers = guest_headers(anon_client)
    me = anon_client.get("/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["user"]["display_name"] == "Guest"
    progress = _seed_guest_round(anon_client, headers)
    decks = anon_client.get("/v1/decks", headers=headers).json()["decks"]
    assert any(deck["id"] == progress["deck_id"] for deck in decks)


def test_guest_progress_survives_apple_account_link(settings: Settings) -> None:
    private_key, jwks = _rsa_pair()
    configured = settings.model_copy(update={"apple_client_id": APPLE_AUD})
    runtime = _runtime_for(configured, apple_jwks=jwks, google_jwks={"keys": []})
    app = create_app(configured, auth_runtime=runtime)
    with TestClient(app) as client:
        headers = guest_headers(client)
        guest_id = client.get("/v1/auth/me", headers=headers).json()["user"]["id"]
        progress = _seed_guest_round(client, headers)
        token = _sign(
            private_key,
            _base_claims(
                issuer="https://appleid.apple.com",
                audience=APPLE_AUD,
                subject="e2e-apple-user",
                email="e2e-apple@example.com",
                name="E2E Apple",
            ),
        )
        linked = client.post(
            "/v1/auth/apple",
            json={"identity_token": token, "full_name": "E2E Apple", "email": "e2e-apple@example.com"},
            headers=headers,
        )
        assert linked.status_code == 200, linked.text
        assert linked.json()["user"]["provider"] == "apple"
        assert linked.json()["guest_linked"] is True
        assert linked.json()["linked_decks_count"] == 1
        apple_headers = {"Authorization": f"Bearer {linked.json()['access_token']}"}
        decks = client.get("/v1/decks", headers=apple_headers).json()["decks"]
        assert any(deck["id"] == progress["deck_id"] for deck in decks)
        weaknesses = client.get("/v1/weaknesses", headers=apple_headers).json()
        assert weaknesses["total_count"] >= 1
        assert client.get("/v1/auth/me", headers=headers).status_code == 401
        assert client.app.state.db.get_user(guest_id) is None  # type: ignore[attr-defined]


def test_guest_progress_survives_google_oauth_link(settings: Settings) -> None:
    private_key, jwks = _rsa_pair()
    id_token = _sign(
        private_key,
        _base_claims(
            issuer="https://accounts.google.com",
            audience=GOOGLE_AUD,
            subject="e2e-google-user",
            email="e2e-google@example.com",
            name="E2E Google",
        ),
    )

    def post_form(url: str, data: dict[str, str]) -> dict[str, Any]:
        assert url == "https://oauth2.googleapis.com/token"
        assert data["code"] == "e2e-google-code"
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
        headers = guest_headers(client)
        guest_id = client.get("/v1/auth/me", headers=headers).json()["user"]["id"]
        progress = _seed_guest_round(client, headers)
        guest_token = headers["Authorization"].split(" ", 1)[1]
        start = client.get(
            "/v1/auth/google/start",
            params={"guest_token": guest_token},
            follow_redirects=False,
        )
        assert start.status_code == 302, start.text
        state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
        callback = client.get(
            "/v1/auth/google/callback",
            params={"code": "e2e-google-code", "state": state},
            follow_redirects=False,
        )
        assert callback.status_code == 302, callback.text
        callback_query = parse_qs(urlparse(callback.headers["location"]).query)
        assert callback_query["guest_linked"] == ["true"]
        assert callback_query["linked_decks_count"] == ["1"]
        token = callback_query["token"][0]
        google_headers = {"Authorization": f"Bearer {token}"}
        me = client.get("/v1/auth/me", headers=google_headers)
        assert me.status_code == 200, me.text
        assert me.json()["user"]["provider"] == "google"
        decks = client.get("/v1/decks", headers=google_headers).json()["decks"]
        assert any(deck["id"] == progress["deck_id"] for deck in decks)
        assert client.app.state.db.get_user(guest_id) is None  # type: ignore[attr-defined]


def test_protected_study_routes_reject_missing_and_invalid_tokens(anon_client: TestClient) -> None:
    for path in ["/v1/decks", "/v1/weaknesses", "/v1/stats", "/v1/auth/me"]:
        missing = anon_client.get(path)
        assert missing.status_code == 401, path
        invalid = anon_client.get(path, headers={"Authorization": "Bearer not-a-token"})
        assert invalid.status_code == 401, path
    upload = anon_client.post("/v1/materials", data={"text": STUDY_PASTE})
    assert upload.status_code == 401
    session = anon_client.post("/v1/sessions", json={})
    assert session.status_code == 401
    events = anon_client.post(
        "/v1/events",
        json={"event_id": "11111111-1111-4111-8111-111111111111", "event_name": "session_started"},
    )
    assert events.status_code == 401


def test_account_deletion_ends_the_authenticated_journey(client: TestClient, sample_txt: Path) -> None:
    uploaded = client.post(
        "/v1/materials",
        files={"file": ("photosynthesis.txt", sample_txt.read_bytes(), "text/plain")},
        data={"title": "Delete me"},
    )
    assert uploaded.status_code == 200, uploaded.text
    deleted = client.delete("/v1/auth/me")
    assert deleted.status_code == 204
    assert client.get("/v1/auth/me").status_code == 401
    assert client.get("/v1/decks").status_code == 401
