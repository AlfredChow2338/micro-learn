from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.config import Settings
from app.database import Database
from fastapi.testclient import TestClient

from tests.e2e.helpers import STUDY_PASTE, answer_card, complete_session, guest_headers
from tests.e2e.postgres_support import connect, fetch_all, fetch_one
from tests.test_wave3a_history import _starter_payload


def _upload_ready_deck(client: TestClient, headers: dict[str, str]) -> str:
    uploaded = client.post(
        "/v1/materials",
        data={"title": "Wave 3A notes", "text": STUDY_PASTE},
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
    return str(deck_id)


def test_postgres_wave3a_history_resume_preferences_and_starter_sync(
    postgres_settings: Settings, postgres_url: str
) -> None:
    from app.main import create_app

    app = create_app(postgres_settings)
    with TestClient(app) as client:
        headers = guest_headers(client)
        deck_id = _upload_ready_deck(client, headers)
        started = client.post(
            "/v1/sessions",
            json={"deck_id": deck_id, "card_count": 5},
            headers=headers,
        )
        assert started.status_code == 200, started.text
        session = started.json()
        first = session["cards"][0]
        answer_card(client, session["session_id"], first, correct=True, headers=headers)
        replay = client.post(
            f"/v1/sessions/{session['session_id']}/answers",
            json={"card_id": first["id"], "selected_option_index": 0, "filled_text": "x", "self_rating": "got_it"},
            headers=headers,
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()["is_correct"] is True

        active = client.get("/v1/sessions/active", headers=headers)
        assert active.status_code == 200, active.text
        snapshot = active.json()["session"]
        assert snapshot is not None
        assert snapshot["answered_count"] == 1
        assert snapshot["total_cards"] == 5

        for card in session["cards"][1:]:
            answer_card(client, session["session_id"], card, correct=True, headers=headers)
        complete_session(client, session["session_id"], headers=headers)

        history = client.get("/v1/sessions", params={"status": "completed", "limit": 10}, headers=headers)
        assert history.status_code == 200, history.text
        assert history.json()["total"] >= 1
        detail = client.get(f"/v1/sessions/{session['session_id']}", headers=headers)
        assert detail.status_code == 200, detail.text
        assert len(detail.json()["items"]) == 5

        other = guest_headers(client)
        stolen = client.get(f"/v1/sessions/{session['session_id']}", headers=other)
        assert stolen.status_code == 404

        prefs = client.put(
            "/v1/preferences",
            json={
                "daily_goal_rounds": 4,
                "reminder_enabled": True,
                "reminder_hour": 7,
                "reminder_minute": 45,
                "timezone": "UTC",
            },
            headers=headers,
        )
        assert prefs.status_code == 200, prefs.text
        assert client.get("/v1/preferences", headers=headers).json()["daily_goal_rounds"] == 4
        assert client.get("/v1/preferences", headers=other).json()["daily_goal_rounds"] == 1
        assert client.get("/v1/stats", headers=headers).json()["daily_goal"] == 4

        client_session_id = str(uuid4())
        synced = client.post(
            "/v1/sessions/starter/sync",
            json=_starter_payload(client_session_id),
            headers=headers,
        )
        assert synced.status_code == 200, synced.text
        again = client.post(
            "/v1/sessions/starter/sync",
            json=_starter_payload(client_session_id),
            headers=headers,
        )
        assert again.json()["session_id"] == synced.json()["session_id"]
        listed = client.get("/v1/sessions", params={"status": "completed"}, headers=headers).json()
        assert any(item["session_id"] == synced.json()["session_id"] for item in listed["sessions"])
        assert client.get("/v1/stats", headers=headers).json()["completed_today"] >= 2

        abandoned_start = client.post(
            "/v1/sessions",
            json={"deck_id": deck_id, "card_count": 5},
            headers=headers,
        ).json()
        abandon = client.post(
            f"/v1/sessions/{abandoned_start['session_id']}/abandon",
            headers=headers,
        )
        assert abandon.status_code == 200, abandon.text
        assert client.get("/v1/sessions/active", headers=headers).json() == {"session": None}

    columns = {
        str(row["column_name"])
        for row in fetch_all(
            postgres_url,
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'sessions'
            """,
        )
    }
    assert {"status", "elapsed_seconds", "updated_at", "mode", "client_session_id"} <= columns
    tables = {
        str(row["table_name"])
        for row in fetch_all(
            postgres_url,
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
            """,
        )
    }
    assert "user_preferences" in tables


def test_postgres_session_history_migration_on_populated_rows(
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
            )
            """
        )
        conn.execute(
            """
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
            )
            """
        )
        conn.execute(
            """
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
            )
            """
        )
        conn.execute(
            """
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
            )
            """
        )
        conn.execute(
            """
            INSERT INTO users (id, provider, provider_sub, created_at, last_login_at)
            VALUES ('user-pg', 'guest', 'guest-pg', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')
            """
        )
        conn.execute(
            """
            INSERT INTO sessions (
                id, deck_id, deck_title, card_ids_json, started_at, completed_at, elapsed_seconds, user_id
            ) VALUES
                ('sess-done', 'deck-1', 'Legacy', '["card-1"]', '2026-01-01T00:00:00+00:00',
                 '2026-01-01T00:01:00+00:00', 55, 'user-pg'),
                ('sess-open', 'deck-1', 'Legacy', '["card-1"]', '2026-01-02T00:00:00+00:00',
                 NULL, NULL, 'user-pg')
            """
        )

    db = Database(postgres_settings)
    done = db.get_session("sess-done")
    opened = db.get_session("sess-open")
    assert done is not None and opened is not None
    assert done["status"] == "completed"
    assert opened["status"] == "in_progress"
    assert int(opened["elapsed_seconds"] or 0) == 0
    restarted = Database(postgres_settings)
    done_again = restarted.get_session("sess-done")
    assert done_again is not None
    assert done_again["status"] == "completed"
    stored = fetch_one(
        postgres_url,
        "SELECT status, elapsed_seconds, updated_at FROM sessions WHERE id = %s",
        ("sess-open",),
    )
    assert stored is not None
    assert stored["status"] == "in_progress"
    assert stored["updated_at"]
