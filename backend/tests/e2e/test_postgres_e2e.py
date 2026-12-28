from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4

from app.config import Settings
from app.database import Database
from app.main import create_app
from fastapi.testclient import TestClient

from tests.e2e.helpers import STUDY_PASTE, answer_card, complete_session, guest_headers
from tests.e2e.postgres_support import connect, fetch_all, fetch_one
from tests.test_auth import APPLE_AUD, GOOGLE_AUD, _base_claims, _rsa_pair, _runtime_for, _sign

REQUIRED_TABLES = ("users", "decks", "cards", "sessions", "session_answers", "weaknesses", "events")
REQUIRED_INDEXES = (
    "idx_cards_deck",
    "idx_cards_due",
    "idx_answers_session",
    "idx_cards_topic",
    "idx_weaknesses_open",
    "idx_weaknesses_deck",
    "idx_decks_user",
    "idx_sessions_user",
    "idx_weaknesses_user",
    "idx_users_provider",
    "idx_events_user",
    "idx_sessions_user_completed",
)


def _table_names(url: str) -> set[str]:
    rows = fetch_all(
        url,
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
        """,
    )
    return {str(row["table_name"]) for row in rows}


def _column_names(url: str, table: str) -> set[str]:
    rows = fetch_all(
        url,
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = %s
        """,
        (table,),
    )
    return {str(row["column_name"]) for row in rows}


def _index_names(url: str) -> set[str]:
    rows = fetch_all(
        url,
        """
        SELECT indexname
        FROM pg_indexes
        WHERE schemaname = 'public'
        """,
    )
    return {str(row["indexname"]) for row in rows}


def _seed_guest_progress(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    uploaded = client.post(
        "/v1/materials",
        data={"title": "Postgres notes", "text": STUDY_PASTE},
        headers=headers,
    )
    assert uploaded.status_code == 200, uploaded.text
    deck_id = uploaded.json()["id"]
    deck: dict[str, Any] | None = None
    for _ in range(20):
        listed = client.get("/v1/decks", headers=headers).json()["decks"]
        deck = next(item for item in listed if item["id"] == deck_id)
        if deck["status"] in {"ready", "failed"}:
            break
    assert deck is not None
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
    event_id = str(uuid4())
    posted = client.post(
        "/v1/events",
        json={
            "event_id": event_id,
            "event_name": "session_completed",
            "session_id": body["session_id"],
            "properties": {"source": "postgres-e2e"},
        },
        headers=headers,
    )
    assert posted.status_code == 202, posted.text
    return {
        "deck_id": deck_id,
        "session_id": body["session_id"],
        "card_id": missed["id"],
        "card_count": deck["card_count"],
        "weakness_count": weaknesses["total_count"],
        "event_id": event_id,
    }


def _assert_owned_progress(
    url: str,
    *,
    user_id: str,
    progress: dict[str, Any],
    guest_user_id: str,
) -> None:
    decks = fetch_all(url, "SELECT id, user_id FROM decks WHERE id = %s", (progress["deck_id"],))
    assert len(decks) == 1
    assert decks[0]["user_id"] == user_id

    sessions = fetch_all(url, "SELECT id, user_id FROM sessions WHERE id = %s", (progress["session_id"],))
    assert len(sessions) == 1
    assert sessions[0]["user_id"] == user_id

    weaknesses = fetch_all(
        url,
        "SELECT card_id, user_id, deck_id FROM weaknesses WHERE card_id = %s",
        (progress["card_id"],),
    )
    assert len(weaknesses) == 1
    assert weaknesses[0]["user_id"] == user_id
    assert weaknesses[0]["deck_id"] == progress["deck_id"]

    leftover_guest_decks = fetch_all(url, "SELECT id FROM decks WHERE user_id = %s", (guest_user_id,))
    leftover_guest_sessions = fetch_all(url, "SELECT id FROM sessions WHERE user_id = %s", (guest_user_id,))
    leftover_guest_weaknesses = fetch_all(url, "SELECT card_id FROM weaknesses WHERE user_id = %s", (guest_user_id,))
    leftover_guest_events = fetch_all(url, "SELECT event_id FROM events WHERE user_id = %s", (guest_user_id,))
    assert leftover_guest_decks == []
    assert leftover_guest_sessions == []
    assert leftover_guest_weaknesses == []
    assert leftover_guest_events == []
    assert fetch_one(url, "SELECT id FROM users WHERE id = %s", (guest_user_id,)) is None

    if progress.get("event_id"):
        events = fetch_all(
            url,
            "SELECT event_id, user_id FROM events WHERE event_id = %s",
            (progress["event_id"],),
        )
        assert len(events) == 1
        assert events[0]["user_id"] == user_id

    duplicate_decks = fetch_all(
        url,
        "SELECT id, COUNT(*) AS n FROM decks GROUP BY id HAVING COUNT(*) > 1",
    )
    duplicate_sessions = fetch_all(
        url,
        "SELECT id, COUNT(*) AS n FROM sessions GROUP BY id HAVING COUNT(*) > 1",
    )
    duplicate_weaknesses = fetch_all(
        url,
        "SELECT card_id, COUNT(*) AS n FROM weaknesses GROUP BY card_id HAVING COUNT(*) > 1",
    )
    assert duplicate_decks == []
    assert duplicate_sessions == []
    assert duplicate_weaknesses == []


def test_fresh_postgres_schema_initialization(postgres_settings: Settings, postgres_url: str) -> None:
    db = Database(postgres_settings)
    assert db.dialect == "postgres"
    tables = _table_names(postgres_url)
    for table in REQUIRED_TABLES:
        assert table in tables
    for table, columns in {
        "users": {"id", "provider", "provider_sub", "email", "display_name"},
        "decks": {"id", "title", "status", "user_id"},
        "cards": {
            "id",
            "deck_id",
            "topic",
            "due",
            "priority",
            "stability_days",
            "interval_days",
            "next_review_at",
            "consecutive_correct",
            "last_correct_session_id",
            "attempts",
            "correct_count",
            "miss_count",
        },
        "sessions": {"id", "card_ids_json", "user_id"},
        "session_answers": {"id", "session_id", "card_id", "is_correct", "guessed"},
        "weaknesses": {
            "card_id",
            "deck_id",
            "miss_count",
            "resolved",
            "user_id",
            "stability_days",
            "interval_days",
            "next_review_at",
            "consecutive_correct",
            "last_correct_session_id",
        },
        "events": {"id", "event_id", "user_id", "event_name", "session_id", "properties_json"},
    }.items():
        assert columns <= _column_names(postgres_url, table)
    indexes = _index_names(postgres_url)
    for name in REQUIRED_INDEXES:
        assert name in indexes

    guest = db.create_guest_user()
    assert guest.provider == "guest"
    stored = fetch_one(postgres_url, "SELECT provider FROM users WHERE id = %s", (guest.id,))
    assert stored is not None
    assert stored["provider"] == "guest"


def test_postgres_schema_init_is_idempotent_across_restart(
    postgres_settings: Settings, postgres_url: str
) -> None:
    first = Database(postgres_settings)
    guest = first.create_guest_user()
    deck = first.create_deck(
        title="Restart deck",
        source_filename="restart.txt",
        source_type="txt",
        stored_path=None,
        user_id=guest.id,
    )

    second = Database(postgres_settings)
    assert second.dialect == "postgres"
    restored_user = second.get_user(guest.id)
    restored_deck = second.get_deck(deck["id"], user_id=guest.id)
    assert restored_user is not None
    assert restored_user.id == guest.id
    assert restored_deck is not None
    assert restored_deck["title"] == "Restart deck"

    tables_before = _table_names(postgres_url)
    third = Database(postgres_settings)
    third.init_schema()
    assert _table_names(postgres_url) == tables_before
    user_count = fetch_one(postgres_url, "SELECT COUNT(*) AS n FROM users")
    deck_count = fetch_one(postgres_url, "SELECT COUNT(*) AS n FROM decks")
    assert user_count is not None and int(user_count["n"]) == 1
    assert deck_count is not None and int(deck_count["n"]) == 1


def _apple_client(settings: Settings) -> tuple[Any, TestClient]:
    private_key, jwks = _rsa_pair()
    configured = settings.model_copy(update={"apple_client_id": APPLE_AUD})
    runtime = _runtime_for(configured, apple_jwks=jwks, google_jwks={"keys": []})
    return private_key, TestClient(create_app(configured, auth_runtime=runtime))


def _google_client(settings: Settings) -> tuple[Any, TestClient]:
    private_key, jwks = _rsa_pair()
    configured = settings.model_copy(update={"google_client_id": GOOGLE_AUD})
    runtime = _runtime_for(configured, apple_jwks={"keys": []}, google_jwks=jwks)
    return private_key, TestClient(create_app(configured, auth_runtime=runtime))


def test_postgres_guest_links_to_new_apple_account_atomically(
    postgres_settings: Settings, postgres_url: str
) -> None:
    private_key, client = _apple_client(postgres_settings)
    with client:
        headers = guest_headers(client)
        guest_id = client.get("/v1/auth/me", headers=headers).json()["user"]["id"]
        progress = _seed_guest_progress(client, headers)
        token = _sign(
            private_key,
            _base_claims(
                issuer="https://appleid.apple.com",
                audience=APPLE_AUD,
                subject="pg-apple-new",
                email="pg-apple-new@example.com",
                name="PG Apple New",
            ),
        )
        linked = client.post(
            "/v1/auth/apple",
            json={"identity_token": token, "full_name": "PG Apple New"},
            headers=headers,
        )
        assert linked.status_code == 200, linked.text
        assert linked.json()["guest_linked"] is True
        assert linked.json()["linked_decks_count"] == 1
        apple_id = linked.json()["user"]["id"]
        apple_headers = {"Authorization": f"Bearer {linked.json()['access_token']}"}
        decks = client.get("/v1/decks", headers=apple_headers).json()["decks"]
        assert any(deck["id"] == progress["deck_id"] for deck in decks)
        weaknesses = client.get("/v1/weaknesses", headers=apple_headers).json()
        assert weaknesses["total_count"] == progress["weakness_count"]
        _assert_owned_progress(
            postgres_url,
            user_id=apple_id,
            progress=progress,
            guest_user_id=guest_id,
        )


def test_postgres_guest_links_to_existing_apple_account_without_duplicates(
    postgres_settings: Settings, postgres_url: str
) -> None:
    private_key, client = _apple_client(postgres_settings)
    with client:
        token = _sign(
            private_key,
            _base_claims(
                issuer="https://appleid.apple.com",
                audience=APPLE_AUD,
                subject="pg-apple-existing",
                email="pg-apple-existing@example.com",
                name="PG Apple Existing",
            ),
        )
        first = client.post("/v1/auth/apple", json={"identity_token": token, "full_name": "Existing"})
        assert first.status_code == 200, first.text
        apple_id = first.json()["user"]["id"]
        apple_headers = {"Authorization": f"Bearer {first.json()['access_token']}"}
        existing = _seed_guest_progress(client, apple_headers)

        guest = guest_headers(client)
        guest_id = client.get("/v1/auth/me", headers=guest).json()["user"]["id"]
        guest_progress = _seed_guest_progress(client, guest)
        linked = client.post("/v1/auth/apple", json={"identity_token": token}, headers=guest)
        assert linked.status_code == 200, linked.text
        assert linked.json()["user"]["id"] == apple_id
        assert linked.json()["guest_linked"] is True
        assert linked.json()["linked_decks_count"] == 1
        merged = {"Authorization": f"Bearer {linked.json()['access_token']}"}
        deck_ids = {deck["id"] for deck in client.get("/v1/decks", headers=merged).json()["decks"]}
        assert existing["deck_id"] in deck_ids
        assert guest_progress["deck_id"] in deck_ids
        weaknesses = client.get("/v1/weaknesses", headers=merged).json()
        assert weaknesses["total_count"] == existing["weakness_count"] + guest_progress["weakness_count"]
        _assert_owned_progress(
            postgres_url,
            user_id=apple_id,
            progress=guest_progress,
            guest_user_id=guest_id,
        )
        owned_decks = fetch_all(postgres_url, "SELECT id FROM decks WHERE user_id = %s", (apple_id,))
        assert {row["id"] for row in owned_decks} == {existing["deck_id"], guest_progress["deck_id"]}
        owned_sessions = fetch_all(postgres_url, "SELECT id FROM sessions WHERE user_id = %s", (apple_id,))
        assert {row["id"] for row in owned_sessions} == {existing["session_id"], guest_progress["session_id"]}
        owned_weaknesses = fetch_all(
            postgres_url, "SELECT card_id FROM weaknesses WHERE user_id = %s", (apple_id,)
        )
        assert {row["card_id"] for row in owned_weaknesses} == {
            existing["card_id"],
            guest_progress["card_id"],
        }


def test_postgres_guest_links_to_new_and_existing_google_accounts(
    postgres_settings: Settings, postgres_url: str
) -> None:
    private_key, client = _google_client(postgres_settings)
    with client:
        token = _sign(
            private_key,
            _base_claims(
                issuer="https://accounts.google.com",
                audience=GOOGLE_AUD,
                subject="pg-google-user",
                email="pg-google@example.com",
                name="PG Google",
            ),
        )
        headers = guest_headers(client)
        guest_id = client.get("/v1/auth/me", headers=headers).json()["user"]["id"]
        progress = _seed_guest_progress(client, headers)
        linked = client.post("/v1/auth/google", json={"id_token": token}, headers=headers)
        assert linked.status_code == 200, linked.text
        assert linked.json()["guest_linked"] is True
        assert linked.json()["linked_decks_count"] == 1
        google_id = linked.json()["user"]["id"]
        _assert_owned_progress(
            postgres_url,
            user_id=google_id,
            progress=progress,
            guest_user_id=guest_id,
        )

        guest_two = guest_headers(client)
        guest_two_id = client.get("/v1/auth/me", headers=guest_two).json()["user"]["id"]
        progress_two = _seed_guest_progress(client, guest_two)
        merged = client.post("/v1/auth/google", json={"id_token": token}, headers=guest_two)
        assert merged.status_code == 200, merged.text
        assert merged.json()["user"]["id"] == google_id
        assert merged.json()["guest_linked"] is True
        assert merged.json()["linked_decks_count"] == 1
        merged_headers = {"Authorization": f"Bearer {merged.json()['access_token']}"}
        deck_ids = {deck["id"] for deck in client.get("/v1/decks", headers=merged_headers).json()["decks"]}
        assert progress["deck_id"] in deck_ids
        assert progress_two["deck_id"] in deck_ids
        _assert_owned_progress(
            postgres_url,
            user_id=google_id,
            progress=progress_two,
            guest_user_id=guest_two_id,
        )
        owned = fetch_all(postgres_url, "SELECT id FROM decks WHERE user_id = %s", (google_id,))
        assert {row["id"] for row in owned} == {progress["deck_id"], progress_two["deck_id"]}
        owned_sessions = fetch_all(postgres_url, "SELECT id FROM sessions WHERE user_id = %s", (google_id,))
        assert {row["id"] for row in owned_sessions} == {progress["session_id"], progress_two["session_id"]}
        weaknesses = client.get("/v1/weaknesses", headers=merged_headers).json()
        assert weaknesses["total_count"] == progress["weakness_count"] + progress_two["weakness_count"]
        google_users = fetch_all(
            postgres_url,
            "SELECT id FROM users WHERE provider = 'google' AND provider_sub = %s",
            ("pg-google-user",),
        )
        assert len(google_users) == 1


def test_postgres_repeated_miss_increments_weakness_count(
    postgres_settings: Settings, postgres_url: str
) -> None:
    app = create_app(postgres_settings)
    with TestClient(app) as client:
        headers = guest_headers(client)
        progress = _seed_guest_progress(client, headers)
        drill = client.post(
            "/v1/sessions/weaknesses",
            json={"deck_id": progress["deck_id"], "max_cards": 8},
            headers=headers,
        )
        assert drill.status_code == 200, drill.text
        body = drill.json()
        missed = next(card for card in body["cards"] if card["id"] == progress["card_id"])
        answer_card(client, body["session_id"], missed, correct=False, headers=headers)
        complete_session(client, body["session_id"], headers=headers)
        row = fetch_one(
            postgres_url,
            "SELECT miss_count, resolved FROM weaknesses WHERE card_id = %s",
            (progress["card_id"],),
        )
        assert row is not None
        assert int(row["miss_count"]) == 2
        assert int(row["resolved"]) == 0
        source = Path(__file__).resolve().parents[2] / "app" / "database.py"
        text = source.read_text(encoding="utf-8")
        assert "miss_count = weaknesses.miss_count + 1" in text
        assert "miss_count = miss_count + 1" not in text


def test_failed_oauth_does_not_wipe_or_reassign_guest_progress(
    postgres_settings: Settings, postgres_url: str
) -> None:
    private_key, jwks = _rsa_pair()
    other_key, _other = _rsa_pair()
    configured = postgres_settings.model_copy(update={"apple_client_id": APPLE_AUD})
    runtime = _runtime_for(configured, apple_jwks=jwks, google_jwks={"keys": []})
    app = create_app(configured, auth_runtime=runtime)
    with TestClient(app) as client:
        headers = guest_headers(client)
        guest_id = client.get("/v1/auth/me", headers=headers).json()["user"]["id"]
        progress = _seed_guest_progress(client, headers)
        bad = _sign(
            other_key,
            _base_claims(
                issuer="https://appleid.apple.com",
                audience=APPLE_AUD,
                subject="pg-apple-bad",
                email="bad@example.com",
                name="Bad",
            ),
        )
        denied = client.post("/v1/auth/apple", json={"identity_token": bad}, headers=headers)
        assert denied.status_code == 401

        me = client.get("/v1/auth/me", headers=headers)
        assert me.status_code == 200, me.text
        assert me.json()["user"]["id"] == guest_id
        decks = client.get("/v1/decks", headers=headers).json()["decks"]
        assert any(deck["id"] == progress["deck_id"] for deck in decks)
        weaknesses = client.get("/v1/weaknesses", headers=headers).json()
        assert weaknesses["total_count"] == progress["weakness_count"]

        stored_deck = fetch_one(postgres_url, "SELECT user_id FROM decks WHERE id = %s", (progress["deck_id"],))
        stored_session = fetch_one(
            postgres_url, "SELECT user_id FROM sessions WHERE id = %s", (progress["session_id"],)
        )
        stored_weakness = fetch_one(
            postgres_url, "SELECT user_id FROM weaknesses WHERE card_id = %s", (progress["card_id"],)
        )
        assert stored_deck is not None and stored_deck["user_id"] == guest_id
        assert stored_session is not None and stored_session["user_id"] == guest_id
        assert stored_weakness is not None and stored_weakness["user_id"] == guest_id
        stored_event = fetch_one(
            postgres_url, "SELECT user_id FROM events WHERE event_id = %s", (progress["event_id"],)
        )
        assert stored_event is not None and stored_event["user_id"] == guest_id
        assert fetch_one(postgres_url, "SELECT id FROM users WHERE id = %s", (guest_id,)) is not None
        apple_users = fetch_all(postgres_url, "SELECT id FROM users WHERE provider = 'apple'")
        assert apple_users == []
        del private_key


def test_failed_google_auth_does_not_wipe_or_reassign_guest_progress(
    postgres_settings: Settings, postgres_url: str
) -> None:
    private_key, jwks = _rsa_pair()
    other_key, _other = _rsa_pair()
    configured = postgres_settings.model_copy(update={"google_client_id": GOOGLE_AUD})
    runtime = _runtime_for(configured, apple_jwks={"keys": []}, google_jwks=jwks)
    app = create_app(configured, auth_runtime=runtime)
    with TestClient(app) as client:
        headers = guest_headers(client)
        guest_id = client.get("/v1/auth/me", headers=headers).json()["user"]["id"]
        progress = _seed_guest_progress(client, headers)
        bad = _sign(
            other_key,
            _base_claims(
                issuer="https://accounts.google.com",
                audience=GOOGLE_AUD,
                subject="pg-google-bad",
                email="bad-google@example.com",
                name="Bad Google",
            ),
        )
        denied = client.post("/v1/auth/google", json={"id_token": bad}, headers=headers)
        assert denied.status_code == 401

        me = client.get("/v1/auth/me", headers=headers)
        assert me.status_code == 200, me.text
        assert me.json()["user"]["id"] == guest_id
        decks = client.get("/v1/decks", headers=headers).json()["decks"]
        assert any(deck["id"] == progress["deck_id"] for deck in decks)
        weaknesses = client.get("/v1/weaknesses", headers=headers).json()
        assert weaknesses["total_count"] == progress["weakness_count"]

        stored_deck = fetch_one(postgres_url, "SELECT user_id FROM decks WHERE id = %s", (progress["deck_id"],))
        stored_session = fetch_one(
            postgres_url, "SELECT user_id FROM sessions WHERE id = %s", (progress["session_id"],)
        )
        stored_weakness = fetch_one(
            postgres_url, "SELECT user_id FROM weaknesses WHERE card_id = %s", (progress["card_id"],)
        )
        assert stored_deck is not None and stored_deck["user_id"] == guest_id
        assert stored_session is not None and stored_session["user_id"] == guest_id
        assert stored_weakness is not None and stored_weakness["user_id"] == guest_id
        stored_event = fetch_one(
            postgres_url, "SELECT user_id FROM events WHERE event_id = %s", (progress["event_id"],)
        )
        assert stored_event is not None and stored_event["user_id"] == guest_id
        assert fetch_one(postgres_url, "SELECT id FROM users WHERE id = %s", (guest_id,)) is not None
        google_users = fetch_all(postgres_url, "SELECT id FROM users WHERE provider = 'google'")
        assert google_users == []
        del private_key


SR_CARD_FIELDS = (
    "stability_days",
    "interval_days",
    "next_review_at",
    "last_reviewed_at",
    "consecutive_correct",
    "last_correct_session_id",
    "attempts",
    "correct_count",
    "miss_count",
)


def _card_sr_snapshot(url: str, card_id: str) -> dict[str, Any]:
    row = fetch_one(
        url,
        """
        SELECT stability_days, interval_days, next_review_at, last_reviewed_at,
               consecutive_correct, last_correct_session_id, attempts, correct_count, miss_count
        FROM cards
        WHERE id = %s
        """,
        (card_id,),
    )
    assert row is not None
    return {field: row[field] for field in SR_CARD_FIELDS}


def test_postgres_migrates_populated_pre_wave2_database(
    postgres_settings: Settings, postgres_url: str
) -> None:
    with connect(postgres_url) as conn:
        conn.execute(
            """
            CREATE TABLE users (
                id TEXT PRIMARY KEY,
                provider TEXT NOT NULL,
                provider_sub TEXT NOT NULL,
                email TEXT,
                display_name TEXT,
                created_at TEXT NOT NULL,
                last_login_at TEXT NOT NULL,
                UNIQUE (provider, provider_sub)
            );
            CREATE TABLE decks (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                source_filename TEXT NOT NULL,
                source_type TEXT NOT NULL,
                status TEXT NOT NULL,
                error_message TEXT,
                stored_path TEXT,
                extracted_text TEXT,
                created_at TEXT NOT NULL,
                user_id TEXT
            );
            CREATE TABLE cards (
                id TEXT PRIMARY KEY,
                deck_id TEXT NOT NULL,
                card_type TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                topic TEXT NOT NULL DEFAULT 'General',
                priority INTEGER NOT NULL DEFAULT 50,
                due INTEGER NOT NULL DEFAULT 1,
                times_seen INTEGER NOT NULL DEFAULT 0,
                times_correct INTEGER NOT NULL DEFAULT 0,
                last_seen_at TEXT
            );
            CREATE TABLE sessions (
                id TEXT PRIMARY KEY,
                deck_id TEXT,
                deck_title TEXT NOT NULL,
                card_ids_json TEXT NOT NULL,
                started_at TEXT NOT NULL,
                completed_at TEXT,
                elapsed_seconds REAL,
                retry_of_session_id TEXT,
                user_id TEXT
            );
            CREATE TABLE session_answers (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                card_id TEXT NOT NULL,
                is_correct INTEGER NOT NULL,
                answer_json TEXT NOT NULL,
                explanation TEXT NOT NULL,
                correct_answer TEXT NOT NULL,
                answered_at TEXT NOT NULL,
                UNIQUE (session_id, card_id)
            );
            CREATE TABLE weaknesses (
                card_id TEXT PRIMARY KEY,
                deck_id TEXT NOT NULL,
                miss_count INTEGER NOT NULL DEFAULT 0,
                last_wrong_answer TEXT,
                last_missed_at TEXT,
                resolved INTEGER NOT NULL DEFAULT 0,
                resolved_at TEXT,
                user_id TEXT
            );
            INSERT INTO users (
                id, provider, provider_sub, email, display_name, created_at, last_login_at
            ) VALUES (
                'user-1', 'guest', 'guest-1', NULL, 'Guest',
                '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'
            );
            INSERT INTO decks (
                id, title, source_filename, source_type, status, created_at, user_id
            ) VALUES (
                'deck-1', 'Legacy deck', 'notes.txt', 'txt', 'ready',
                '2026-01-01T00:00:00+00:00', 'user-1'
            );
            INSERT INTO cards (
                id, deck_id, card_type, payload_json, topic, times_seen, times_correct, last_seen_at, due
            ) VALUES
            (
                'card-miss', 'deck-1', 'mcq',
                '{"id":"card-miss","type":"mcq","explanation":"Missed rule.","topic":"Alpha"}',
                'Alpha', 1, 0, '2026-01-02T00:00:00+00:00', 1
            ),
            (
                'card-hit', 'deck-1', 'mcq',
                '{"id":"card-hit","type":"mcq","explanation":"Known rule.","topic":"Beta"}',
                'Beta', 1, 1, '2026-01-03T00:00:00+00:00', 0
            );
            INSERT INTO sessions (
                id, deck_id, deck_title, card_ids_json, started_at, completed_at, user_id
            ) VALUES (
                'sess-1', 'deck-1', 'Legacy deck', '["card-miss","card-hit"]',
                '2026-01-02T00:00:00+00:00', '2026-01-02T00:10:00+00:00', 'user-1'
            );
            INSERT INTO session_answers (
                id, session_id, card_id, is_correct, answer_json, explanation, correct_answer, answered_at
            ) VALUES
            ('ans-1', 'sess-1', 'card-miss', 0, '{}', 'Missed rule.', 'A', '2026-01-02T00:00:00+00:00'),
            ('ans-2', 'sess-1', 'card-hit', 1, '{}', 'Known rule.', 'A', '2026-01-03T00:00:00+00:00');
            INSERT INTO weaknesses (
                card_id, deck_id, miss_count, last_wrong_answer, last_missed_at, resolved, user_id
            ) VALUES (
                'card-miss', 'deck-1', 1, 'B', '2026-01-02T00:00:00+00:00', 0, 'user-1'
            );
            """
        )

    db = Database(postgres_settings)
    missed = db.get_card("card-miss")
    hit = db.get_card("card-hit")
    assert missed is not None and hit is not None
    assert int(missed["attempts"]) == 1
    assert int(missed["miss_count"]) >= 1
    assert float(missed["stability_days"]) == 1.0
    assert int(hit["attempts"]) == 1
    assert int(hit["correct_count"]) == 1
    answer = db.get_answer("sess-1", "card-hit")
    assert answer is not None
    assert int(answer.get("guessed") or 0) == 0
    assert "guessed" in _column_names(postgres_url, "session_answers")
    assert {"stability_days", "next_review_at", "consecutive_correct"} <= _column_names(
        postgres_url, "cards"
    )

    db_again = Database(postgres_settings)
    missed_again = db_again.get_card("card-miss")
    hit_again = db_again.get_card("card-hit")
    assert missed_again is not None and hit_again is not None
    assert int(missed_again["attempts"]) == int(missed["attempts"])
    assert int(hit_again["correct_count"]) == int(hit["correct_count"])
    assert missed_again["next_review_at"] == missed["next_review_at"]


def test_postgres_guest_linking_preserves_spaced_repetition_fields(
    postgres_settings: Settings, postgres_url: str
) -> None:
    private_key, jwks = _rsa_pair()
    configured = postgres_settings.model_copy(
        update={"apple_client_id": APPLE_AUD, "google_client_id": GOOGLE_AUD}
    )
    runtime = _runtime_for(configured, apple_jwks=jwks, google_jwks=jwks)
    app = create_app(configured, auth_runtime=runtime)
    with TestClient(app) as client:
        apple_headers = guest_headers(client)
        apple_progress = _seed_guest_progress(client, apple_headers)
        apple_before = _card_sr_snapshot(postgres_url, apple_progress["card_id"])
        assert float(apple_before["stability_days"]) == 1.0
        assert int(apple_before["miss_count"]) >= 1
        apple_token = _sign(
            private_key,
            _base_claims(
                issuer="https://appleid.apple.com",
                audience=APPLE_AUD,
                subject="pg-apple-sr",
                email="pg-apple-sr@example.com",
                name="PG Apple SR",
            ),
        )
        apple_linked = client.post(
            "/v1/auth/apple",
            json={"identity_token": apple_token, "full_name": "PG Apple SR"},
            headers=apple_headers,
        )
        assert apple_linked.status_code == 200, apple_linked.text
        assert apple_linked.json()["guest_linked"] is True
        assert _card_sr_snapshot(postgres_url, apple_progress["card_id"]) == apple_before

        google_headers = guest_headers(client)
        google_progress = _seed_guest_progress(client, google_headers)
        google_before = _card_sr_snapshot(postgres_url, google_progress["card_id"])
        google_token = _sign(
            private_key,
            _base_claims(
                issuer="https://accounts.google.com",
                audience=GOOGLE_AUD,
                subject="pg-google-sr",
                email="pg-google-sr@example.com",
                name="PG Google SR",
            ),
        )
        google_linked = client.post(
            "/v1/auth/google",
            json={"id_token": google_token},
            headers=google_headers,
        )
        assert google_linked.status_code == 200, google_linked.text
        assert google_linked.json()["guest_linked"] is True
        assert _card_sr_snapshot(postgres_url, google_progress["card_id"]) == google_before
        owned = fetch_one(
            postgres_url,
            "SELECT user_id FROM decks WHERE id = %s",
            (google_progress["deck_id"],),
        )
        assert owned is not None
        assert owned["user_id"] == google_linked.json()["user"]["id"]

