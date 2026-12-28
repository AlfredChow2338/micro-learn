from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from app.auth import DEV_JWT_SECRET, AuthError, JWKSVerifier, jwt_secret
from app.config import Settings
from app.database import Database
from app.main import create_app
from app.rate_limit import reset_rate_limiter
from fastapi.testclient import TestClient

from tests.conftest import wait_for_deck
from tests.test_auth import APPLE_AUD, GOOGLE_AUD, _base_claims, _rsa_pair, _runtime_for, _sign


def test_jwt_secret_fails_closed_in_production_when_unset(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    unset = settings.model_copy(update={"auth_jwt_secret": None})
    with pytest.raises(RuntimeError, match="AUTH_JWT_SECRET"):
        jwt_secret(unset)


def test_jwt_secret_fails_closed_in_production_when_short(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RENDER", "true")
    short = settings.model_copy(update={"auth_jwt_secret": "too-short"})
    with pytest.raises(RuntimeError, match="32 bytes"):
        jwt_secret(short)


def test_jwt_secret_fails_closed_in_production_when_dev_fallback(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    fallback = settings.model_copy(update={"auth_jwt_secret": DEV_JWT_SECRET})
    with pytest.raises(RuntimeError, match="development fallback"):
        jwt_secret(fallback)


def test_production_startup_fails_closed_without_jwt_secret(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    unset = settings.model_copy(update={"auth_jwt_secret": ""})
    app = create_app(unset)
    with pytest.raises(RuntimeError, match="AUTH_JWT_SECRET"), TestClient(app):
        pass


def test_dev_jwt_fallback_still_works_outside_production(settings: Settings) -> None:
    unset = settings.model_copy(update={"auth_jwt_secret": None})
    assert jwt_secret(unset) == DEV_JWT_SECRET


def test_oauth_endpoints_fail_closed_when_client_id_unset(anon_client: TestClient) -> None:
    apple = anon_client.post("/v1/auth/apple", json={"identity_token": "unused"})
    google = anon_client.post("/v1/auth/google", json={"id_token": "unused"})
    assert apple.status_code == 503
    assert apple.json()["detail"] == "Provider sign-in is not configured"
    assert google.status_code == 503
    assert google.json()["detail"] == "Provider sign-in is not configured"


def test_verify_aud_is_always_enforced(settings: Settings) -> None:
    private_key, jwks = _rsa_pair()
    verifier = JWKSVerifier(
        jwks_url="https://apple.test/keys",
        issuers=("https://appleid.apple.com",),
        fetch_jwks=lambda _url: jwks,
    )
    token = _sign(
        private_key,
        _base_claims(
            issuer="https://appleid.apple.com",
            audience=APPLE_AUD,
            subject="apple-user-aud",
            email="ada@example.com",
            name="Ada",
        ),
    )
    with pytest.raises(AuthError, match="audience"):
        verifier.verify(token, None)
    with pytest.raises(AuthError, match="audience"):
        verifier.verify(token, "   ")

    configured = settings.model_copy(update={"apple_client_id": APPLE_AUD})
    runtime = _runtime_for(configured, apple_jwks=jwks, google_jwks={"keys": []})
    app = create_app(configured, auth_runtime=runtime)
    with TestClient(app) as client:
        wrong_aud = _sign(
            private_key,
            _base_claims(
                issuer="https://appleid.apple.com",
                audience="com.other.app",
                subject="apple-user-wrong-aud",
                email="aud@example.com",
                name="Aud",
            ),
        )
        denied = client.post("/v1/auth/apple", json={"identity_token": wrong_aud})
        assert denied.status_code == 401


def test_oauth_requires_exp_iat_and_sub(settings: Settings) -> None:
    private_key, jwks = _rsa_pair()
    configured = settings.model_copy(update={"google_client_id": GOOGLE_AUD})
    runtime = _runtime_for(configured, apple_jwks={"keys": []}, google_jwks=jwks)
    app = create_app(configured, auth_runtime=runtime)
    claims = _base_claims(
        issuer="https://accounts.google.com",
        audience=GOOGLE_AUD,
        subject="google-user-missing-exp",
        email="grace@example.com",
        name="Grace Hopper",
    )
    del claims["exp"]
    token = _sign(private_key, claims)
    with TestClient(app) as client:
        response = client.post("/v1/auth/google", json={"id_token": token})
        assert response.status_code == 401


def test_rate_limiter_returns_429_with_retry_after(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, sample_txt: Path
) -> None:
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("RATE_LIMIT_GUEST_PER_HOUR", "2")
    monkeypatch.setenv("RATE_LIMIT_UPLOADS_PER_DAY", "1")
    monkeypatch.setenv("RATE_LIMIT_EVENTS_PER_MINUTE", "1")
    reset_rate_limiter()
    app = create_app(settings)
    with TestClient(app) as client:
        first = client.post("/v1/auth/guest")
        second = client.post("/v1/auth/guest")
        third = client.post("/v1/auth/guest")
        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        assert third.status_code == 429
        assert third.headers.get("Retry-After")
        assert "detail" in third.json()

        token = first.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        with sample_txt.open("rb") as handle:
            upload_ok = client.post(
                "/v1/materials",
                files={"file": ("photosynthesis.txt", handle, "text/plain")},
                headers=headers,
            )
        assert upload_ok.status_code == 200, upload_ok.text
        with sample_txt.open("rb") as handle:
            upload_limited = client.post(
                "/v1/materials",
                files={"file": ("photosynthesis.txt", handle, "text/plain")},
                headers=headers,
            )
        assert upload_limited.status_code == 429
        assert upload_limited.headers.get("Retry-After")

        event_ok = client.post(
            "/v1/events",
            json={"event_id": str(uuid4()), "event_name": "session_started"},
            headers=headers,
        )
        event_limited = client.post(
            "/v1/events",
            json={"event_id": str(uuid4()), "event_name": "session_started"},
            headers=headers,
        )
        assert event_ok.status_code == 202, event_ok.text
        assert event_limited.status_code == 429
        assert event_limited.headers.get("Retry-After")


def test_streaming_upload_rejects_oversize_and_magic_mismatch(
    client: TestClient, tmp_path: Path
) -> None:
    huge = tmp_path / "huge.txt"
    huge.write_bytes(b"a" * (10 * 1024 * 1024 + 1))
    with huge.open("rb") as handle:
        oversize = client.post(
            "/v1/materials",
            files={"file": ("huge.txt", handle, "text/plain")},
        )
    assert oversize.status_code == 413

    fake_pdf = tmp_path / "notes.pdf"
    fake_pdf.write_bytes(b"this is not a pdf")
    with fake_pdf.open("rb") as handle:
        mismatch = client.post(
            "/v1/materials",
            files={"file": ("notes.pdf", handle, "application/pdf")},
        )
    assert mismatch.status_code in {400, 415}
    assert "PDF" in mismatch.json()["detail"]


def test_source_file_is_deleted_after_extraction(client: TestClient, sample_txt: Path) -> None:
    with sample_txt.open("rb") as handle:
        uploaded = client.post(
            "/v1/materials",
            files={"file": ("photosynthesis.txt", handle, "text/plain")},
            data={"title": "Photosynthesis"},
        )
    assert uploaded.status_code == 200, uploaded.text
    deck_id = uploaded.json()["id"]
    deck = wait_for_deck(client, deck_id)
    assert deck["status"] == "ready", deck
    db = client.app.state.db  # type: ignore[attr-defined]
    stored = db.get_deck(deck_id)
    assert stored is not None
    assert stored["stored_path"] is None
    leftovers = list(client.app.state.settings.uploads_dir.glob(f"{deck_id}.*"))  # type: ignore[attr-defined]
    assert leftovers == []


def test_security_headers_and_auth_cache_control(anon_client: TestClient) -> None:
    health = anon_client.get("/health")
    assert health.headers["X-Content-Type-Options"] == "nosniff"
    assert health.headers["Referrer-Policy"] == "no-referrer"
    guest = anon_client.post("/v1/auth/guest")
    assert guest.status_code == 200, guest.text
    assert guest.headers["Cache-Control"] == "no-store"
    assert guest.headers["X-Content-Type-Options"] == "nosniff"


def test_failed_deck_error_message_is_sanitized(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, sample_txt: Path
) -> None:
    def boom(*_args: object, **_kwargs: object) -> str:
        raise RuntimeError("secret stack /tmp/internal-path")

    monkeypatch.setattr("app.services.extract_text", boom)
    with sample_txt.open("rb") as handle:
        uploaded = client.post(
            "/v1/materials",
            files={"file": ("photosynthesis.txt", handle, "text/plain")},
        )
    assert uploaded.status_code == 200, uploaded.text
    deck = wait_for_deck(client, uploaded.json()["id"])
    assert deck["status"] == "failed"
    assert deck["error_message"] == "Could not process this material. Please try another file."
    assert "secret stack" not in (deck["error_message"] or "")
    assert "/tmp/internal-path" not in (deck["error_message"] or "")


def test_event_deduplication_is_scoped_per_user(anon_client: TestClient) -> None:
    first = anon_client.post("/v1/auth/guest")
    second = anon_client.post("/v1/auth/guest")
    headers_a = {"Authorization": f"Bearer {first.json()['access_token']}"}
    headers_b = {"Authorization": f"Bearer {second.json()['access_token']}"}
    event_id = str(uuid4())
    payload = {"event_id": event_id, "event_name": "upload_succeeded"}
    accepted_a = anon_client.post("/v1/events", json=payload, headers=headers_a)
    accepted_b = anon_client.post("/v1/events", json=payload, headers=headers_b)
    duplicate_a = anon_client.post("/v1/events", json=payload, headers=headers_a)
    assert accepted_a.status_code == 202
    assert accepted_b.status_code == 202
    assert accepted_a.json()["accepted"] == 1
    assert accepted_b.json()["accepted"] == 1
    assert duplicate_a.json()["accepted"] == 0
    assert duplicate_a.json()["duplicates"] == 1


def test_sqlite_migrates_global_event_id_uniqueness(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    db_path = data_dir / "microlearn.db"
    import sqlite3

    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE events (
            id TEXT PRIMARY KEY,
            event_id TEXT NOT NULL UNIQUE,
            user_id TEXT NOT NULL,
            event_name TEXT NOT NULL,
            session_id TEXT,
            properties_json TEXT NOT NULL,
            client_ts TEXT,
            created_at TEXT NOT NULL
        );
        INSERT INTO events (
            id, event_id, user_id, event_name, properties_json, created_at
        ) VALUES (
            'evt-1', 'shared-event', 'user-a', 'session_started', '{}', '2026-01-01T00:00:00+00:00'
        );
        """
    )
    conn.commit()
    conn.close()

    settings = Settings(
        microlearn_data_dir=data_dir,
        llm_api_key=None,
        trace_log_path=tmp_path / "traces.jsonl",
        auth_jwt_secret="test-auth-jwt-secret-32bytes-min",
        database_url=None,
    )
    db = Database(settings)
    accepted_b, duplicates_b = db.insert_events(
        "user-b",
        [{"event_id": "shared-event", "event_name": "session_started", "properties": {}}],
    )
    accepted_a, duplicates_a = db.insert_events(
        "user-a",
        [{"event_id": "shared-event", "event_name": "session_started", "properties": {}}],
    )
    assert accepted_b == 1
    assert duplicates_b == 0
    assert accepted_a == 0
    assert duplicates_a == 1
    assert len(db.list_events("user-a")) == 1
    assert len(db.list_events("user-b")) == 1


def test_production_disables_openapi_docs(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    production_settings = settings.model_copy(
        update={"auth_jwt_secret": "production-jwt-secret-value-32bytes"}
    )
    app = create_app(production_settings)
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404
        assert client.get("/openapi.json").status_code == 404
        health = client.get("/health")
        assert health.status_code == 200
