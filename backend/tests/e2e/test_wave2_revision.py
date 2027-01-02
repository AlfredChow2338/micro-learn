from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.clock import MutableClock, get_clock
from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient

from tests.conftest import upload_txt
from tests.e2e.helpers import answer_card, card_row, complete_session, guest_headers


def _clock_client(settings: Settings, clock: MutableClock) -> TestClient:
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_clock] = lambda: clock
    client = TestClient(app)
    client.__enter__()
    headers = guest_headers(client)
    client.headers.update(headers)
    return client


def _concept_for_card(payload: dict[str, Any], card_id: str) -> dict[str, Any]:
    for deck in payload["decks"]:
        for concept in deck["concepts"]:
            if card_id in concept["card_ids"]:
                return dict(concept)
    raise AssertionError(f"No concept found for card {card_id}")


def _answer_session(
    client: TestClient,
    session: dict[str, Any],
    *,
    target_id: str | None = None,
    target_correct: bool = True,
) -> None:
    for card in session["cards"]:
        correct = True if target_id is None or card["id"] != target_id else target_correct
        answer_card(client, session["session_id"], card, correct=correct)


def _mark_guessed(client: TestClient, session_id: str, card_id: str) -> Any:
    return client.patch(
        f"/v1/sessions/{session_id}/answers/{card_id}/guess",
        json={"guessed": True},
    )


def test_wrong_answer_resets_stability_and_drops_mastery(
    settings: Settings, sample_txt: Path
) -> None:
    clock = MutableClock(datetime(2026, 12, 27, 12, 0, tzinfo=UTC))
    client = _clock_client(settings, clock)
    try:
        deck = upload_txt(client, sample_txt)
        session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
        missed = session["cards"][0]
        _answer_session(client, session, target_id=missed["id"], target_correct=False)
        complete_session(client, session["session_id"])

        row = card_row(client, missed["id"])
        assert float(row["stability_days"]) == 1.0
        assert int(row["interval_days"]) == 0
        assert int(row["consecutive_correct"]) == 0
        concept = _concept_for_card(client.get("/v1/revision/concepts").json(), missed["id"])
        assert concept["mastery_score"] < 40
        assert concept["due_now"] is True
        assert concept["tier"] == "shaky"
    finally:
        client.__exit__(None, None, None)


def test_injectable_clock_ebbinghaus_decay_sets_due_now(
    settings: Settings, sample_txt: Path
) -> None:
    clock = MutableClock(datetime(2026, 12, 27, 8, 0, tzinfo=UTC))
    client = _clock_client(settings, clock)
    try:
        deck = upload_txt(client, sample_txt)
        session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
        target = session["cards"][0]
        _answer_session(client, session)
        complete_session(client, session["session_id"])

        fresh = _concept_for_card(client.get("/v1/revision/concepts").json(), target["id"])
        assert fresh["is_new"] is False
        assert fresh["mastery_score"] >= 50

        clock.advance(days=4)
        decayed = _concept_for_card(client.get("/v1/revision/concepts").json(), target["id"])
        assert decayed["mastery_score"] < fresh["mastery_score"]
        assert decayed["due_now"] is True
        stats = client.get("/v1/stats").json()
        assert stats["due_count"] >= 1
    finally:
        client.__exit__(None, None, None)


def test_two_corrects_in_one_session_do_not_graduate_weakness(
    settings: Settings, sample_txt: Path
) -> None:
    clock = MutableClock(datetime(2026, 12, 27, 9, 0, tzinfo=UTC))
    client = _clock_client(settings, clock)
    try:
        deck = upload_txt(client, sample_txt)
        first = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
        target = first["cards"][0]
        _answer_session(client, first, target_id=target["id"], target_correct=False)
        complete_session(client, first["session_id"])
        assert client.get("/v1/weaknesses").json()["total_count"] == 1

        second = client.post(
            "/v1/sessions",
            json={"deck_id": deck["id"], "topic": target["topic"], "card_count": 8},
        ).json()
        target_card = next(card for card in second["cards"] if card["id"] == target["id"])
        answer_card(client, second["session_id"], target_card, correct=True)
        replay_body: dict[str, Any] = {"card_id": target["id"]}
        if target_card["type"] == "mcq":
            replay_body["selected_option_index"] = 0
        elif target_card["type"] == "fill_blank":
            replay_body["filled_text"] = "replay"
        else:
            replay_body["self_rating"] = "got_it"
        replay = client.post(f"/v1/sessions/{second['session_id']}/answers", json=replay_body)
        assert replay.status_code == 200, replay.text
        assert replay.json()["is_correct"] is True
        for card in second["cards"]:
            if card["id"] != target["id"]:
                answer_card(client, second["session_id"], card, correct=True)
        complete_session(client, second["session_id"])
        still_open = client.get("/v1/weaknesses").json()
        assert still_open["total_count"] == 1
        assert still_open["weaknesses"][0]["card_id"] == target["id"]
        assert int(card_row(client, target["id"])["consecutive_correct"]) == 1

        clock.advance(days=1)
        third = client.post(
            "/v1/sessions",
            json={"deck_id": deck["id"], "topic": target["topic"], "card_count": 8},
        ).json()
        assert any(card["id"] == target["id"] for card in third["cards"])
        _answer_session(client, third)
        complete_session(client, third["session_id"])
        assert client.get("/v1/weaknesses").json()["total_count"] == 0
    finally:
        client.__exit__(None, None, None)


def test_guess_patch_uses_latest_answer_guard(settings: Settings, sample_txt: Path) -> None:
    clock = MutableClock(datetime(2026, 12, 27, 10, 0, tzinfo=UTC))
    client = _clock_client(settings, clock)
    try:
        deck = upload_txt(client, sample_txt)
        first = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
        target = first["cards"][0]
        _answer_session(client, first)
        complete_session(client, first["session_id"])

        clock.advance(days=1)
        second = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
        assert any(card["id"] == target["id"] for card in second["cards"])
        _answer_session(client, second)
        complete_session(client, second["session_id"])

        before = card_row(client, target["id"])
        snapshot = {
            "consecutive_correct": int(before["consecutive_correct"]),
            "interval_days": int(before["interval_days"]),
            "stability_days": float(before["stability_days"]),
            "next_review_at": str(before["next_review_at"]),
            "last_correct_session_id": str(before["last_correct_session_id"]),
        }
        assert snapshot["consecutive_correct"] == 2
        assert snapshot["last_correct_session_id"] == second["session_id"]

        guessed = _mark_guessed(client, first["session_id"], target["id"])
        assert guessed.status_code == 200, guessed.text
        stored = client.app.state.db.get_answer(first["session_id"], target["id"])  # type: ignore[attr-defined]
        assert stored is not None
        assert int(stored["guessed"]) == 1
        after = card_row(client, target["id"])
        assert int(after["consecutive_correct"]) == snapshot["consecutive_correct"]
        assert int(after["interval_days"]) == snapshot["interval_days"]
        assert float(after["stability_days"]) == snapshot["stability_days"]
        assert str(after["next_review_at"]) == snapshot["next_review_at"]
        assert str(after["last_correct_session_id"]) == snapshot["last_correct_session_id"]
    finally:
        client.__exit__(None, None, None)


def test_old_session_guess_does_not_reopen_mastered_weakness(
    settings: Settings, sample_txt: Path
) -> None:
    clock = MutableClock(datetime(2026, 12, 27, 10, 0, tzinfo=UTC))
    client = _clock_client(settings, clock)
    try:
        deck = upload_txt(client, sample_txt)
        first = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
        target = first["cards"][0]
        _answer_session(client, first, target_id=target["id"], target_correct=False)
        complete_session(client, first["session_id"])

        second = client.post(
            "/v1/sessions",
            json={"deck_id": deck["id"], "topic": target["topic"], "card_count": 8},
        ).json()
        _answer_session(client, second)
        complete_session(client, second["session_id"])
        assert client.get("/v1/weaknesses").json()["total_count"] == 1

        clock.advance(days=1)
        third = client.post(
            "/v1/sessions",
            json={"deck_id": deck["id"], "topic": target["topic"], "card_count": 8},
        ).json()
        _answer_session(client, third)
        complete_session(client, third["session_id"])
        assert client.get("/v1/weaknesses").json()["total_count"] == 0

        clock.advance(days=1)
        later = client.post(
            "/v1/sessions",
            json={"deck_id": deck["id"], "topic": target["topic"], "card_count": 8},
        ).json()
        _answer_session(client, later)
        complete_session(client, later["session_id"])

        guessed = _mark_guessed(client, third["session_id"], target["id"])
        assert guessed.status_code == 200, guessed.text
        db = client.app.state.db  # type: ignore[attr-defined]
        with db.cursor() as cur:
            cur.execute("SELECT * FROM weaknesses WHERE card_id = ?", (target["id"],))
            row = cur.fetchone()
        weakness = dict(row) if row is not None else None
        assert weakness is not None
        assert int(weakness["resolved"]) == 1
        assert client.get("/v1/weaknesses").json()["total_count"] == 0
        concept = _concept_for_card(client.get("/v1/revision/concepts").json(), target["id"])
        assert concept["mastery_score"] >= 40
    finally:
        client.__exit__(None, None, None)


def test_cross_user_guess_returns_404(settings: Settings, sample_txt: Path) -> None:
    app = create_app(settings)
    with TestClient(app) as client:
        owner = guest_headers(client)
        client.headers.update(owner)
        deck = upload_txt(client, sample_txt)
        session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
        target = session["cards"][0]
        answer_card(client, session["session_id"], target, correct=True)
        other = guest_headers(client)
        denied = client.patch(
            f"/v1/sessions/{session['session_id']}/answers/{target['id']}/guess",
            json={"guessed": True},
            headers=other,
        )
        assert denied.status_code == 404
        stored = client.app.state.db.get_answer(session["session_id"], target["id"])  # type: ignore[attr-defined]
        assert stored is not None
        assert int(stored.get("guessed") or 0) == 0
