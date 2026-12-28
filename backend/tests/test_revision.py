from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.clock import MutableClock, get_clock
from app.config import Settings
from app.database import Database
from app.main import create_app
from fastapi.testclient import TestClient

from tests.conftest import card_payload, upload_txt


def _clock_client(settings: Settings, clock: MutableClock) -> TestClient:
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_clock] = lambda: clock
    client = TestClient(app)
    client.__enter__()
    guest = client.post("/v1/auth/guest")
    assert guest.status_code == 200, guest.text
    client.headers["Authorization"] = f"Bearer {guest.json()['access_token']}"
    return client


def _answer(
    client: TestClient,
    session_id: str,
    card: dict[str, Any],
    *,
    correct: bool,
    guessed: bool = False,
) -> dict[str, Any]:
    payload = card_payload(client, card["id"])
    body: dict[str, Any] = {"card_id": card["id"], "guessed": guessed}
    if card["type"] == "mcq":
        index = payload["correct_index"]
        body["selected_option_index"] = index if correct else (index + 1) % 4
    elif card["type"] == "fill_blank":
        body["filled_text"] = payload["correct_answer"] if correct else "wrong-chip"
    else:
        body["self_rating"] = "got_it" if correct else "review_again"
    response = client.post(f"/v1/sessions/{session_id}/answers", json=body)
    assert response.status_code == 200, response.text
    result = response.json()
    assert isinstance(result, dict)
    return result


def _complete(client: TestClient, session_id: str) -> None:
    response = client.post(f"/v1/sessions/{session_id}/complete")
    assert response.status_code == 200, response.text


def _concept_for_card(payload: dict[str, Any], card_id: str) -> dict[str, Any]:
    for deck in payload["decks"]:
        for concept in deck["concepts"]:
            if card_id in concept["card_ids"]:
                return dict(concept)
    raise AssertionError(f"No concept found for card {card_id}")


def _weakness_row(db: Database, card_id: str) -> dict[str, Any] | None:
    with db.cursor() as cur:
        cur.execute("SELECT * FROM weaknesses WHERE card_id = ?", (card_id,))
        row = cur.fetchone()
        return dict(row) if row is not None else None


def _mark_guessed(client: TestClient, session_id: str, card_id: str) -> None:
    response = client.patch(
        f"/v1/sessions/{session_id}/answers/{card_id}/guess",
        json={"guessed": True},
    )
    assert response.status_code == 200, response.text


def _clear_target_weakness(
    client: TestClient,
    clock: MutableClock,
    deck_id: str,
) -> tuple[dict[str, Any], str]:
    first = client.post("/v1/sessions", json={"deck_id": deck_id, "card_count": 5}).json()
    target = dict(first["cards"][0])
    for card in first["cards"]:
        _answer(client, first["session_id"], card, correct=card["id"] != target["id"])
    _complete(client, first["session_id"])
    assert client.get("/v1/weaknesses").json()["total_count"] == 1

    second = client.post(
        "/v1/sessions",
        json={"deck_id": deck_id, "topic": target["topic"], "card_count": 8},
    ).json()
    target_card = next(card for card in second["cards"] if card["id"] == target["id"])
    _answer(client, second["session_id"], target_card, correct=True)
    for card in second["cards"]:
        if card["id"] != target["id"]:
            _answer(client, second["session_id"], card, correct=True)
    _complete(client, second["session_id"])
    assert client.get("/v1/weaknesses").json()["total_count"] == 1

    clock.advance(days=1)
    third = client.post(
        "/v1/sessions",
        json={"deck_id": deck_id, "topic": target["topic"], "card_count": 8},
    ).json()
    assert any(card["id"] == target["id"] for card in third["cards"])
    for card in third["cards"]:
        _answer(client, third["session_id"], card, correct=True)
    _complete(client, third["session_id"])
    assert client.get("/v1/weaknesses").json()["total_count"] == 0
    return target, str(third["session_id"])


def test_wrong_answer_penalizes_mastery_and_is_due_immediately(
    settings: Settings, sample_txt: Path
) -> None:
    clock = MutableClock(datetime(2026, 12, 27, 12, 0, tzinfo=UTC))
    client = _clock_client(settings, clock)
    try:
        deck = upload_txt(client, sample_txt)
        session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
        missed = session["cards"][0]
        for card in session["cards"]:
            _answer(client, session["session_id"], card, correct=card["id"] != missed["id"])
        _complete(client, session["session_id"])

        concepts = client.get("/v1/revision/concepts")
        assert concepts.status_code == 200, concepts.text
        concept = _concept_for_card(concepts.json(), missed["id"])
        assert concept["mastery_score"] < 40
        assert concept["tier"] == "shaky"
        assert concept["due_now"] is True
        assert concept["miss_count"] >= 1

        db = client.app.state.db  # type: ignore[attr-defined]
        card = db.get_card(missed["id"])
        assert card is not None
        assert float(card["stability_days"]) == 1.0
        assert int(card["interval_days"]) == 0
        assert int(card["consecutive_correct"]) == 0
        next_review = datetime.fromisoformat(str(card["next_review_at"]))
        assert next_review <= clock.now()
        stats = client.get("/v1/stats").json()
        assert stats["due_count"] >= 1
    finally:
        client.__exit__(None, None, None)


def test_weakness_clears_only_after_two_correct_answers_in_separate_sessions(
    settings: Settings, sample_txt: Path
) -> None:
    clock = MutableClock(datetime(2026, 12, 27, 9, 0, tzinfo=UTC))
    client = _clock_client(settings, clock)
    try:
        deck = upload_txt(client, sample_txt)
        first = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
        target = first["cards"][0]
        for card in first["cards"]:
            _answer(client, first["session_id"], card, correct=card["id"] != target["id"])
        _complete(client, first["session_id"])
        assert client.get("/v1/weaknesses").json()["total_count"] == 1

        second = client.post(
            "/v1/sessions",
            json={"deck_id": deck["id"], "topic": target["topic"], "card_count": 8},
        ).json()
        target_card = next(card for card in second["cards"] if card["id"] == target["id"])
        _answer(client, second["session_id"], target_card, correct=True)
        for card in second["cards"]:
            if card["id"] != target["id"]:
                _answer(client, second["session_id"], card, correct=True)
        _complete(client, second["session_id"])
        still_open = client.get("/v1/weaknesses").json()
        assert still_open["total_count"] == 1
        assert still_open["weaknesses"][0]["card_id"] == target["id"]

        clock.advance(days=1)
        third = client.post(
            "/v1/sessions",
            json={"deck_id": deck["id"], "topic": target["topic"], "card_count": 8},
        ).json()
        assert any(card["id"] == target["id"] for card in third["cards"])
        for card in third["cards"]:
            _answer(client, third["session_id"], card, correct=True)
        _complete(client, third["session_id"])
        cleared = client.get("/v1/weaknesses").json()
        assert cleared["total_count"] == 0
    finally:
        client.__exit__(None, None, None)


def test_ebbinghaus_decay_lowers_mastery_over_time(settings: Settings, sample_txt: Path) -> None:
    clock = MutableClock(datetime(2026, 12, 27, 8, 0, tzinfo=UTC))
    client = _clock_client(settings, clock)
    try:
        deck = upload_txt(client, sample_txt)
        session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
        target = session["cards"][0]
        for card in session["cards"]:
            _answer(client, session["session_id"], card, correct=True)
        _complete(client, session["session_id"])

        fresh = _concept_for_card(client.get("/v1/revision/concepts").json(), target["id"])
        assert fresh["is_new"] is False
        assert fresh["mastery_score"] >= 50

        clock.advance(days=4)
        decayed = _concept_for_card(client.get("/v1/revision/concepts").json(), target["id"])
        assert decayed["mastery_score"] < fresh["mastery_score"]
        assert decayed["due_now"] is True
    finally:
        client.__exit__(None, None, None)


def test_retroactive_guess_downgrades_schedule_and_mastery(
    settings: Settings, sample_txt: Path
) -> None:
    clock = MutableClock(datetime(2026, 12, 27, 10, 0, tzinfo=UTC))
    client = _clock_client(settings, clock)
    try:
        deck = upload_txt(client, sample_txt)
        session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
        target = session["cards"][0]
        _answer(client, session["session_id"], target, correct=True)
        db = client.app.state.db  # type: ignore[attr-defined]
        before = db.get_card(target["id"])
        assert before is not None
        assert int(before["consecutive_correct"]) == 1

        guessed = client.patch(
            f"/v1/sessions/{session['session_id']}/answers/{target['id']}/guess",
            json={"guessed": True},
        )
        assert guessed.status_code == 200, guessed.text
        after = db.get_card(target["id"])
        assert after is not None
        assert float(after["stability_days"]) == 1.0
        assert int(after["interval_days"]) == 1
        assert int(after["consecutive_correct"]) == 0
        stored = db.get_answer(session["session_id"], target["id"])
        assert stored is not None
        assert int(stored["guessed"]) == 1

        for card in session["cards"][1:]:
            _answer(client, session["session_id"], card, correct=True)
        _complete(client, session["session_id"])
        concept = _concept_for_card(client.get("/v1/revision/concepts").json(), target["id"])
        honest = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
        # Guessed credit should keep a single lucky hit from looking fully mastered.
        assert concept["mastery_score"] < 80
        assert honest["session_id"]
    finally:
        client.__exit__(None, None, None)


def test_guess_on_later_session_does_not_reopen_mastered_weakness(
    settings: Settings, sample_txt: Path
) -> None:
    clock = MutableClock(datetime(2026, 12, 27, 10, 0, tzinfo=UTC))
    client = _clock_client(settings, clock)
    try:
        deck = upload_txt(client, sample_txt)
        target, clearing_session_id = _clear_target_weakness(client, clock, deck["id"])
        clock.advance(days=1)
        later = client.post(
            "/v1/sessions",
            json={"deck_id": deck["id"], "topic": target["topic"], "card_count": 8},
        ).json()
        later_card = next(card for card in later["cards"] if card["id"] == target["id"])
        _answer(client, later["session_id"], later_card, correct=True)
        for card in later["cards"]:
            if card["id"] != target["id"]:
                _answer(client, later["session_id"], card, correct=True)
        _complete(client, later["session_id"])

        db = client.app.state.db  # type: ignore[attr-defined]
        before = db.get_card(target["id"])
        assert before is not None
        assert int(before["consecutive_correct"]) >= 2
        weakness_before = _weakness_row(db, target["id"])
        assert weakness_before is not None
        assert int(weakness_before["resolved"]) == 1
        assert str(weakness_before["last_correct_session_id"]) == clearing_session_id

        _mark_guessed(client, later["session_id"], target["id"])
        after = db.get_card(target["id"])
        weakness_after = _weakness_row(db, target["id"])
        assert after is not None
        assert weakness_after is not None
        assert int(weakness_after["resolved"]) == 1
        assert client.get("/v1/weaknesses").json()["total_count"] == 0
        concept = _concept_for_card(client.get("/v1/revision/concepts").json(), target["id"])
        assert concept["mastery_score"] >= 40
    finally:
        client.__exit__(None, None, None)


def test_guess_on_clearing_session_reopens_weakness_with_zero_streak(
    settings: Settings, sample_txt: Path
) -> None:
    clock = MutableClock(datetime(2026, 12, 27, 10, 0, tzinfo=UTC))
    client = _clock_client(settings, clock)
    try:
        deck = upload_txt(client, sample_txt)
        target, clearing_session_id = _clear_target_weakness(client, clock, deck["id"])
        db = client.app.state.db  # type: ignore[attr-defined]
        _mark_guessed(client, clearing_session_id, target["id"])

        reopened = _weakness_row(db, target["id"])
        card = db.get_card(target["id"])
        assert reopened is not None
        assert card is not None
        assert int(reopened["resolved"]) == 0
        assert int(reopened["consecutive_correct"]) == 0
        assert int(card["consecutive_correct"]) == 0
        assert client.get("/v1/weaknesses").json()["total_count"] == 1

        clock.advance(days=1)
        fourth = client.post(
            "/v1/sessions",
            json={"deck_id": deck["id"], "topic": target["topic"], "card_count": 8},
        ).json()
        fourth_card = next(card for card in fourth["cards"] if card["id"] == target["id"])
        _answer(client, fourth["session_id"], fourth_card, correct=True)
        for card_item in fourth["cards"]:
            if card_item["id"] != target["id"]:
                _answer(client, fourth["session_id"], card_item, correct=True)
        _complete(client, fourth["session_id"])
        still_open = client.get("/v1/weaknesses").json()
        assert still_open["total_count"] == 1

        clock.advance(days=1)
        fifth = client.post(
            "/v1/sessions",
            json={"deck_id": deck["id"], "topic": target["topic"], "card_count": 8},
        ).json()
        assert any(card_item["id"] == target["id"] for card_item in fifth["cards"])
        for card_item in fifth["cards"]:
            _answer(client, fifth["session_id"], card_item, correct=True)
        _complete(client, fifth["session_id"])
        assert client.get("/v1/weaknesses").json()["total_count"] == 0
    finally:
        client.__exit__(None, None, None)


def test_guess_on_older_session_does_not_rewind_newer_schedule(
    settings: Settings, sample_txt: Path
) -> None:
    clock = MutableClock(datetime(2026, 12, 27, 10, 0, tzinfo=UTC))
    client = _clock_client(settings, clock)
    try:
        deck = upload_txt(client, sample_txt)
        first = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
        target = first["cards"][0]
        for card in first["cards"]:
            _answer(client, first["session_id"], card, correct=True)
        _complete(client, first["session_id"])

        clock.advance(days=1)
        second = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
        second_card = next(card for card in second["cards"] if card["id"] == target["id"])
        _answer(client, second["session_id"], second_card, correct=True)
        for card in second["cards"]:
            if card["id"] != target["id"]:
                _answer(client, second["session_id"], card, correct=True)
        _complete(client, second["session_id"])

        db = client.app.state.db  # type: ignore[attr-defined]
        before = db.get_card(target["id"])
        assert before is not None
        snapshot = {
            "consecutive_correct": int(before["consecutive_correct"]),
            "interval_days": int(before["interval_days"]),
            "stability_days": float(before["stability_days"]),
            "next_review_at": str(before["next_review_at"]),
            "last_correct_session_id": str(before["last_correct_session_id"]),
        }
        assert snapshot["consecutive_correct"] == 2
        assert snapshot["last_correct_session_id"] == second["session_id"]

        _mark_guessed(client, first["session_id"], target["id"])
        after = db.get_card(target["id"])
        stored = db.get_answer(first["session_id"], target["id"])
        assert after is not None
        assert stored is not None
        assert int(stored["guessed"]) == 1
        assert int(after["consecutive_correct"]) == snapshot["consecutive_correct"]
        assert int(after["interval_days"]) == snapshot["interval_days"]
        assert float(after["stability_days"]) == snapshot["stability_days"]
        assert str(after["next_review_at"]) == snapshot["next_review_at"]
        assert str(after["last_correct_session_id"]) == snapshot["last_correct_session_id"]
    finally:
        client.__exit__(None, None, None)


def test_wrong_answer_conflict_qualifies_weakness_miss_count() -> None:
    source = Path(__file__).resolve().parents[1] / "app" / "database.py"
    text = source.read_text(encoding="utf-8")
    assert "ON CONFLICT(card_id) DO UPDATE SET" in text
    assert "miss_count = weaknesses.miss_count + 1" in text
    assert "miss_count = miss_count + 1" not in text


def test_revision_concepts_backfill_grouping_and_sorting(
    settings: Settings, sample_txt: Path
) -> None:
    clock = MutableClock(datetime(2026, 12, 27, 11, 0, tzinfo=UTC))
    client = _clock_client(settings, clock)
    try:
        deck = upload_txt(client, sample_txt)
        listed = client.get("/v1/revision/concepts")
        assert listed.status_code == 200, listed.text
        body = listed.json()
        assert body["decks"]
        group = body["decks"][0]
        assert group["deck_id"] == deck["id"]
        assert group["deck_title"] == deck["title"]
        assert group["concepts"]
        assert all(concept["is_new"] is True for concept in group["concepts"])
        assert all(concept["mastery_score"] == 0 for concept in group["concepts"])
        assert all(concept["tier"] == "shaky" for concept in group["concepts"])
        assert all(concept["summary"] for concept in group["concepts"])
        assert all(concept["concept_id"] for concept in group["concepts"])
        scores = [concept["mastery_score"] for concept in group["concepts"]]
        assert scores == sorted(scores)

        session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 8}).json()
        weak_topic = session["cards"][0]["topic"]
        for card in session["cards"]:
            _answer(client, session["session_id"], card, correct=card["topic"] != weak_topic)
        _complete(client, session["session_id"])

        refreshed = client.get("/v1/revision/concepts").json()["decks"][0]["concepts"]
        assert refreshed[0]["mastery_score"] <= refreshed[-1]["mastery_score"]
        weak = next(concept for concept in refreshed if concept["concept_name"] == weak_topic)
        assert weak["mastery_score"] < 40
        assert weak["due_now"] is True
        names = [concept["concept_name"] for concept in refreshed]
        assert weak_topic in names
        assert body["total_due_count"] >= 1
        assert refreshed == sorted(
            refreshed,
            key=lambda item: (item["mastery_score"], 0 if item["due_now"] else 1, -item["miss_count"]),
        )
    finally:
        client.__exit__(None, None, None)


def test_sessions_support_topic_and_daily_mix(settings: Settings, sample_txt: Path) -> None:
    clock = MutableClock(datetime(2026, 12, 27, 13, 0, tzinfo=UTC))
    client = _clock_client(settings, clock)
    try:
        deck = upload_txt(client, sample_txt)
        concepts = client.get("/v1/revision/concepts").json()["decks"][0]["concepts"]
        topic = concepts[0]["concept_name"]
        drilled = client.post(
            "/v1/sessions",
            json={"deck_id": deck["id"], "topic": topic, "card_count": 8},
        )
        assert drilled.status_code == 200, drilled.text
        cards = drilled.json()["cards"]
        assert cards
        assert all(card["topic"] == topic for card in cards)

        mix = client.post("/v1/sessions", json={"mode": "daily_mix"})
        assert mix.status_code == 200, mix.text
        mix_cards = mix.json()["cards"]
        assert 1 <= len(mix_cards) <= 6
        db = client.app.state.db  # type: ignore[attr-defined]
        ready_ids = {card["id"] for card in db.list_ready_cards(user_id=_user_id(client))}
        assert {card["id"] for card in mix_cards} <= ready_ids
    finally:
        client.__exit__(None, None, None)


def _user_id(client: TestClient) -> str:
    me = client.get("/v1/auth/me")
    assert me.status_code == 200, me.text
    return str(me.json()["user"]["id"])


def test_idempotent_migration_backfills_populated_rows(tmp_path: Path) -> None:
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
    conn.commit()
    conn.close()

    settings = Settings(
        microlearn_data_dir=data_dir,
        llm_api_key=None,
        trace_log_path=tmp_path / "traces.jsonl",
        database_url=None,
    )
    db = Database(settings)
    missed = db.get_card("card-miss")
    hit = db.get_card("card-hit")
    assert missed is not None and hit is not None
    assert int(missed["attempts"]) == 1
    assert int(missed["miss_count"]) >= 1
    assert int(hit["attempts"]) == 1
    assert int(hit["correct_count"]) == 1
    answer = db.get_answer("sess-1", "card-hit")
    assert answer is not None
    assert int(answer.get("guessed") or 0) == 0

    db_again = Database(settings)
    missed_again = db_again.get_card("card-miss")
    hit_again = db_again.get_card("card-hit")
    assert missed_again is not None and hit_again is not None
    assert int(missed_again["attempts"]) == int(missed["attempts"])
    assert int(hit_again["correct_count"]) == int(hit["correct_count"])
    assert missed_again["next_review_at"] == missed["next_review_at"]
