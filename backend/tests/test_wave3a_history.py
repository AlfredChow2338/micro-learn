from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.clock import FrozenClock, get_clock
from app.config import Settings
from app.database import Database
from fastapi.testclient import TestClient

from tests.conftest import card_payload, upload_txt, wait_for_deck
from tests.e2e.helpers import answer_card, complete_session, guest_headers


def _start_session(client: TestClient, sample_txt: Path, card_count: int = 5) -> dict[str, Any]:
    deck = upload_txt(client, sample_txt)
    response = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": card_count})
    assert response.status_code == 200, response.text
    body = response.json()
    assert isinstance(body, dict)
    return body


def test_session_history_pagination_and_status_filter(client: TestClient, sample_txt: Path) -> None:
    first = _start_session(client, sample_txt, card_count=5)
    for card in first["cards"]:
        answer_card(client, first["session_id"], card, correct=True)
    complete_session(client, first["session_id"])

    decks = client.get("/v1/decks").json()["decks"]
    deck_id = decks[0]["id"]
    in_progress = client.post("/v1/sessions", json={"deck_id": deck_id, "card_count": 5}).json()
    answer_card(client, in_progress["session_id"], in_progress["cards"][0], correct=False)

    listed = client.get("/v1/sessions", params={"limit": 1, "offset": 0})
    assert listed.status_code == 200, listed.text
    payload = listed.json()
    assert payload["total"] == 2
    assert payload["limit"] == 1
    assert payload["offset"] == 0
    assert len(payload["sessions"]) == 1
    newest = payload["sessions"][0]
    assert newest["session_id"] == in_progress["session_id"]
    assert newest["status"] == "in_progress"
    assert newest["answered_count"] == 1
    assert newest["total_cards"] == 5
    assert newest["deck_title"]
    assert "topic_breakdown" in newest

    completed = client.get("/v1/sessions", params={"status": "completed"})
    assert completed.status_code == 200, completed.text
    completed_body = completed.json()
    assert completed_body["total"] == 1
    item = completed_body["sessions"][0]
    assert item["session_id"] == first["session_id"]
    assert item["status"] == "completed"
    assert item["correct_count"] == 5
    assert item["accuracy_pct"] == 100
    assert item["completed_at"]
    assert item["elapsed_seconds"] >= 0
    assert item["topic_breakdown"]
    assert {"topic", "correct", "total"} <= set(item["topic_breakdown"][0])

    page_two = client.get("/v1/sessions", params={"limit": 1, "offset": 1}).json()
    assert page_two["sessions"][0]["session_id"] == first["session_id"]


def test_session_detail_review_and_ownership_isolation(
    client: TestClient, anon_client: TestClient, sample_txt: Path
) -> None:
    session = _start_session(client, sample_txt, card_count=5)
    first_card = session["cards"][0]
    answer_card(client, session["session_id"], first_card, correct=False)
    for card in session["cards"][1:]:
        answer_card(client, session["session_id"], card, correct=True)
    complete_session(client, session["session_id"])

    detail = client.get(f"/v1/sessions/{session['session_id']}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["session_id"] == session["session_id"]
    assert len(body["items"]) == 5
    missed = body["items"][0]
    assert missed["card_id"] == first_card["id"]
    assert missed["prompt"]
    assert missed["submitted_answer"]
    assert missed["correct_answer"]
    assert missed["explanation"]
    assert missed["is_correct"] is False
    assert missed["guessed"] is False
    assert missed["answered_at"]
    assert missed["card_type"] in {"mcq", "fill_blank", "concept_card"}
    assert isinstance(missed["options"], list)

    other = guest_headers(anon_client)
    stolen = anon_client.get(f"/v1/sessions/{session['session_id']}", headers=other)
    assert stolen.status_code == 404
    listed = anon_client.get("/v1/sessions", headers=other)
    assert listed.status_code == 200
    assert listed.json()["total"] == 0


def test_active_session_resume_abandon_and_idempotent_answers(
    client: TestClient, sample_txt: Path
) -> None:
    empty = client.get("/v1/sessions/active")
    assert empty.status_code == 200, empty.text
    assert empty.json() == {"session": None}

    session = _start_session(client, sample_txt, card_count=5)
    first = session["cards"][0]
    payload = card_payload(client, first["id"])
    body: dict[str, Any] = {"card_id": first["id"], "elapsed_seconds": 12}
    if first["type"] == "mcq":
        body["selected_option_index"] = int(payload["correct_index"])
    elif first["type"] == "fill_blank":
        body["filled_text"] = payload["correct_answer"]
    else:
        body["self_rating"] = "got_it"

    graded = client.post(f"/v1/sessions/{session['session_id']}/answers", json=body)
    assert graded.status_code == 200, graded.text
    db = client.app.state.db  # type: ignore[attr-defined]
    before = db.get_card(first["id"])
    assert before is not None
    attempts_before = int(before["attempts"])
    streak_before = int(before["consecutive_correct"])

    replay = client.post(f"/v1/sessions/{session['session_id']}/answers", json=body)
    assert replay.status_code == 200, replay.text
    assert replay.json() == graded.json()
    after = db.get_card(first["id"])
    assert after is not None
    assert int(after["attempts"]) == attempts_before
    assert int(after["consecutive_correct"]) == streak_before

    active = client.get("/v1/sessions/active")
    assert active.status_code == 200, active.text
    snapshot = active.json()["session"]
    assert snapshot is not None
    assert snapshot["session_id"] == session["session_id"]
    assert snapshot["answered_count"] == 1
    assert snapshot["total_cards"] == 5
    assert snapshot["elapsed_seconds"] == 12
    assert len(snapshot["cards"]) == 5
    assert snapshot["answers"][0]["card_id"] == first["id"]
    assert snapshot["cards"][1]["id"] == session["cards"][1]["id"]

    abandoned = client.post(f"/v1/sessions/{session['session_id']}/abandon")
    assert abandoned.status_code == 200, abandoned.text
    assert abandoned.json()["status"] == "abandoned"
    again = client.post(f"/v1/sessions/{session['session_id']}/abandon")
    assert again.status_code == 200
    cleared = client.get("/v1/sessions/active").json()
    assert cleared == {"session": None}

    blocked = client.post(
        f"/v1/sessions/{session['session_id']}/answers",
        json={
            "card_id": session["cards"][1]["id"],
            "selected_option_index": 0,
            "filled_text": "x",
            "self_rating": "got_it",
        },
    )
    assert blocked.status_code == 409


def test_complete_accepts_elapsed_seconds(client: TestClient, sample_txt: Path) -> None:
    session = _start_session(client, sample_txt, card_count=5)
    for card in session["cards"]:
        answer_card(client, session["session_id"], card, correct=True)
    summary = client.post(
        f"/v1/sessions/{session['session_id']}/complete",
        json={"elapsed_seconds": 41},
    )
    assert summary.status_code == 200, summary.text
    assert summary.json()["elapsed_seconds"] == 41
    replay = client.post(f"/v1/sessions/{session['session_id']}/complete", json={"elapsed_seconds": 99})
    assert replay.status_code == 200, replay.text
    assert replay.json()["elapsed_seconds"] == 41


def test_preferences_persist_and_isolate_users(client: TestClient, anon_client: TestClient) -> None:
    defaults = client.get("/v1/preferences")
    assert defaults.status_code == 200, defaults.text
    assert defaults.json()["daily_goal_rounds"] == 1
    assert defaults.json()["reminder_enabled"] is False
    assert defaults.json()["reminder_hour"] == 8
    assert defaults.json()["reminder_minute"] == 30
    assert defaults.json()["timezone"] == "UTC"

    saved = client.put(
        "/v1/preferences",
        json={
            "daily_goal_rounds": 3,
            "reminder_enabled": True,
            "reminder_hour": 20,
            "reminder_minute": 30,
            "timezone": "America/Los_Angeles",
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["daily_goal_rounds"] == 3
    assert saved.json()["reminder_enabled"] is True
    assert saved.json()["timezone"] == "America/Los_Angeles"
    loaded = client.get("/v1/preferences").json()
    assert loaded["daily_goal_rounds"] == 3
    stats = client.get("/v1/stats").json()
    assert stats["daily_goal"] == 3

    other = guest_headers(anon_client)
    isolated = anon_client.get("/v1/preferences", headers=other).json()
    assert isolated["daily_goal_rounds"] == 1
    anon_client.put(
        "/v1/preferences",
        json={"daily_goal_rounds": 2, "reminder_enabled": False, "timezone": "UTC"},
        headers=other,
    )
    assert client.get("/v1/preferences").json()["daily_goal_rounds"] == 3


def _starter_payload(client_session_id: str) -> dict[str, Any]:
    completed = datetime.now(UTC)
    started = completed - timedelta(seconds=33)
    return {
        "client_session_id": client_session_id,
        "deck_title": "Why 60-Second Active Recall Works",
        "elapsed_seconds": 33,
        "started_at": started.isoformat(),
        "completed_at": completed.isoformat(),
        "cards": [
            {
                "id": "starter-mcq-recall",
                "type": "mcq",
                "topic": "Active Recall",
                "prompt": "What's the fastest way to lock in a fact before a quiz?",
                "options": [
                    "Re-read the notes three times",
                    "Highlight every sentence",
                    "Close the notes and try to recall it",
                    "Copy the notes into a prettier notebook",
                ],
                "correct_index": 2,
                "explanation": "Pulling the answer from memory is active recall.",
            },
            {
                "id": "starter-blank-recall",
                "type": "fill_blank",
                "topic": "Active Recall",
                "prompt": "Trying to remember an answer before peeking is called active ______.",
                "chips": ["recall", "highlighting", "rereading", "outlining"],
                "correct_answer": "recall",
                "explanation": "Active recall means retrieving the idea yourself.",
            },
        ],
        "answers": [
            {
                "card_id": "starter-mcq-recall",
                "selected_option_index": 0,
                "is_correct": False,
                "submitted_answer": "Re-read the notes three times",
            },
            {
                "card_id": "starter-blank-recall",
                "filled_text": "recall",
                "is_correct": True,
                "submitted_answer": "recall",
            },
        ],
    }


def test_starter_sync_is_idempotent_and_counts_toward_history_and_stats(client: TestClient) -> None:
    client_session_id = str(uuid4())
    first = client.post("/v1/sessions/starter/sync", json=_starter_payload(client_session_id))
    assert first.status_code == 200, first.text
    assert first.json()["created"] is True
    session_id = first.json()["session_id"]

    replay = client.post("/v1/sessions/starter/sync", json=_starter_payload(client_session_id))
    assert replay.status_code == 200, replay.text
    assert replay.json()["created"] is False
    assert replay.json()["session_id"] == session_id

    history = client.get("/v1/sessions", params={"status": "completed"}).json()
    assert history["total"] == 1
    assert history["sessions"][0]["session_id"] == session_id
    assert history["sessions"][0]["mode"] == "starter"
    assert history["sessions"][0]["correct_count"] == 1
    assert history["sessions"][0]["total_cards"] == 2

    detail = client.get(f"/v1/sessions/{session_id}").json()
    assert len(detail["items"]) == 2
    assert detail["items"][0]["is_correct"] is False
    assert detail["items"][1]["submitted_answer"] == "recall"

    stats = client.get("/v1/stats").json()
    assert stats["completed_today"] >= 1
    assert stats["current_streak"] >= 1

    decks = client.get("/v1/decks").json()["decks"]
    assert decks == []


def test_session_history_migration_backfills_populated_sqlite_rows(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    db_path = data_dir / "microlearn.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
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
        INSERT INTO users (
            id, provider, provider_sub, created_at, last_login_at
        ) VALUES (
            'user-1', 'guest', 'guest-1',
            '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'
        );
        INSERT INTO sessions (
            id, deck_id, deck_title, card_ids_json, started_at, completed_at, elapsed_seconds, user_id
        ) VALUES
            ('sess-done', 'deck-1', 'Legacy', '["card-1"]', '2026-01-01T00:00:00+00:00',
             '2026-01-01T00:01:00+00:00', 60, 'user-1'),
            ('sess-open', 'deck-1', 'Legacy', '["card-1"]', '2026-01-02T00:00:00+00:00',
             NULL, NULL, 'user-1');
        """
    )
    conn.commit()
    conn.close()

    settings = Settings(
        microlearn_data_dir=data_dir,
        llm_api_key=None,
        trace_log_path=tmp_path / "traces.jsonl",
        database_url=None,
    )
    db = Database(settings)
    done = db.get_session("sess-done")
    opened = db.get_session("sess-open")
    assert done is not None
    assert opened is not None
    assert done["status"] == "completed"
    assert opened["status"] == "abandoned"
    assert int(opened["elapsed_seconds"] or 0) == 0
    assert done["updated_at"]
    assert opened["updated_at"]
    prefs = db.get_preferences("user-1")
    assert prefs is None
    db.upsert_preferences(
        "user-1",
        daily_goal_rounds=2,
        reminder_enabled=True,
        reminder_hour=7,
        reminder_minute=15,
        timezone="UTC",
    )
    again = Database(settings)
    stored = again.get_preferences("user-1")
    assert stored is not None
    assert int(stored["daily_goal_rounds"]) == 2
    done_again = again.get_session("sess-done")
    assert done_again is not None
    assert done_again["status"] == "completed"
    opened_again = again.get_session("sess-open")
    assert opened_again is not None
    assert opened_again["status"] == "abandoned"


def test_active_session_ignores_rounds_older_than_24_hours(
    client: TestClient, sample_txt: Path
) -> None:
    session = _start_session(client, sample_txt, card_count=5)
    db = client.app.state.db  # type: ignore[attr-defined]
    stored = db.get_session(session["session_id"])
    assert stored is not None
    started = datetime.fromisoformat(str(stored["started_at"]))
    if started.tzinfo is None:
        started = started.replace(tzinfo=UTC)
    frozen_now = started + timedelta(hours=25)
    client.app.dependency_overrides[get_clock] = lambda: FrozenClock(frozen_now)  # type: ignore[attr-defined]
    try:
        active = client.get("/v1/sessions/active")
        assert active.status_code == 200, active.text
        assert active.json() == {"session": None}
    finally:
        client.app.dependency_overrides.pop(get_clock, None)  # type: ignore[attr-defined]


def test_user_upload_named_starter_deck_is_listed(client: TestClient, sample_txt: Path) -> None:
    with sample_txt.open("rb") as handle:
        uploaded = client.post(
            "/v1/materials",
            files={"file": ("starter-deck.txt", handle, "text/plain")},
            data={"title": "My starter notes"},
        )
    assert uploaded.status_code == 200, uploaded.text
    deck = wait_for_deck(client, uploaded.json()["id"])
    assert deck["status"] == "ready", deck
    assert deck["source_filename"] == "starter-deck.txt"
    assert deck.get("is_starter") is False
    listed = client.get("/v1/decks").json()["decks"]
    assert any(item["id"] == deck["id"] for item in listed)
    stored = client.app.state.db.get_deck(deck["id"])  # type: ignore[attr-defined]
    assert stored is not None
    assert stored["is_starter"] is False



