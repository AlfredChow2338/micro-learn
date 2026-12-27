from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from app.clock import FrozenClock, get_clock
from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient

from tests.conftest import upload_txt


def _complete_one_session(client: TestClient, sample_txt: Path) -> str:
    deck = upload_txt(client, sample_txt)
    session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
    for card in session["cards"]:
        payload = client.app.state.db.get_card(card["id"])  # type: ignore[attr-defined]
        assert payload is not None
        stored = payload["payload"]
        body: dict[str, object] = {"card_id": card["id"]}
        if card["type"] == "mcq":
            body["selected_option_index"] = stored["correct_index"]
        elif card["type"] == "fill_blank":
            body["filled_text"] = stored["correct_answer"]
        else:
            body["self_rating"] = "got_it"
        answered = client.post(f"/v1/sessions/{session['session_id']}/answers", json=body)
        assert answered.status_code == 200, answered.text
    complete = client.post(f"/v1/sessions/{session['session_id']}/complete")
    assert complete.status_code == 200, complete.text
    return str(session["session_id"])


def test_stats_requires_auth(anon_client: TestClient) -> None:
    response = anon_client.get("/v1/stats")
    assert response.status_code == 401


def test_stats_defaults_for_new_user(client: TestClient) -> None:
    response = client.get("/v1/stats")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["current_streak"] == 0
    assert body["completed_today"] == 0
    assert body["daily_goal"] == 1
    assert body["daily_goal_met"] is False
    assert body["due_count"] == 0


def test_stats_after_completed_session(client: TestClient, sample_txt: Path) -> None:
    _complete_one_session(client, sample_txt)
    response = client.get("/v1/stats", params={"tz_name": "UTC"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["completed_today"] >= 1
    assert body["current_streak"] >= 1
    assert body["daily_goal_met"] is True
    listed = client.get("/v1/decks").json()["decks"][0]
    assert body["due_count"] == listed["due_count"]


def test_stats_uses_injected_clock_and_timezone(settings: Settings, sample_txt: Path) -> None:
    frozen = FrozenClock(datetime(2026, 12, 26, 16, 45, tzinfo=UTC))
    app = create_app(settings, clock=frozen)
    app.dependency_overrides[get_clock] = lambda: frozen
    with TestClient(app) as client:
        guest = client.post("/v1/auth/guest")
        client.headers["Authorization"] = f"Bearer {guest.json()['access_token']}"
        session_id = _complete_one_session(client, sample_txt)
        db = client.app.state.db  # type: ignore[attr-defined]
        db.complete_session(session_id, 12.0)
        with db.cursor() as cur:
            cur.execute(
                "UPDATE sessions SET completed_at = ? WHERE id = ?",
                ("2026-12-26T16:30:00+00:00", session_id),
            )

        shanghai = client.get("/v1/stats", params={"tz_name": "Asia/Shanghai"})
        assert shanghai.status_code == 200, shanghai.text
        assert shanghai.json()["completed_today"] == 1
        assert shanghai.json()["current_streak"] == 1

        utc = client.get("/v1/stats", params={"tz_name": "UTC"})
        assert utc.json()["completed_today"] == 1

        offset = client.get("/v1/stats", params={"tz_name": "not-a-zone", "tz_offset_minutes": 480})
        assert offset.json()["completed_today"] == 1
        assert offset.json()["current_streak"] == 1


def test_stats_yesterday_streak_with_frozen_clock(settings: Settings) -> None:
    frozen = FrozenClock(datetime(2026, 3, 10, 8, 0, tzinfo=UTC))
    app = create_app(settings, clock=frozen)
    app.dependency_overrides[get_clock] = lambda: frozen
    with TestClient(app) as client:
        guest = client.post("/v1/auth/guest")
        user_id = guest.json()["user"]["id"]
        client.headers["Authorization"] = f"Bearer {guest.json()['access_token']}"
        db = client.app.state.db  # type: ignore[attr-defined]
        db.create_session(
            deck_id=None,
            deck_title="Yesterday",
            card_ids=["card-a"],
            user_id=user_id,
        )
        sessions = []
        with db.cursor() as cur:
            cur.execute("SELECT id FROM sessions WHERE user_id = ?", (user_id,))
            sessions = [row["id"] for row in cur.fetchall()]
            cur.execute(
                "UPDATE sessions SET completed_at = ? WHERE id = ?",
                ("2026-03-09T15:00:00+00:00", sessions[0]),
            )
        body = client.get("/v1/stats", params={"tz_name": "UTC"}).json()
        assert body["completed_today"] == 0
        assert body["current_streak"] == 1
        assert body["daily_goal_met"] is False


def test_events_requires_auth(anon_client: TestClient) -> None:
    response = anon_client.post(
        "/v1/events",
        json={"event_id": str(uuid4()), "event_name": "session_started"},
    )
    assert response.status_code == 401


def test_events_accepts_single_and_batch(client: TestClient) -> None:
    first_id = str(uuid4())
    single = client.post(
        "/v1/events",
        json={
            "event_id": first_id,
            "event_name": "session_started",
            "session_id": "sess-1",
            "properties": {"deck": "starter"},
            "client_ts": "2026-12-27T01:00:00+00:00",
        },
    )
    assert single.status_code == 202, single.text
    assert single.json()["accepted"] == 1

    batch = client.post(
        "/v1/events",
        json={
            "events": [
                {"event_id": str(uuid4()), "event_name": "session_completed", "session_id": "sess-1"},
                {
                    "event_id": str(uuid4()),
                    "event_name": "summary_cta_tapped",
                    "properties": {"cta": "next_round"},
                },
            ]
        },
    )
    assert batch.status_code == 202, batch.text
    assert batch.json()["accepted"] == 2
    stored = client.app.state.db.list_events(  # type: ignore[attr-defined]
        client.get("/v1/auth/me").json()["user"]["id"]
    )
    names = {row["event_name"] for row in stored}
    assert names == {"session_started", "session_completed", "summary_cta_tapped"}


def test_events_are_idempotent_on_event_id(client: TestClient) -> None:
    event_id = str(uuid4())
    payload = {"event_id": event_id, "event_name": "upload_succeeded"}
    first = client.post("/v1/events", json=payload)
    second = client.post("/v1/events", json=payload)
    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()["accepted"] == 1
    assert second.json()["accepted"] == 0
    assert second.json()["duplicates"] == 1
    stored = client.app.state.db.list_events(  # type: ignore[attr-defined]
        client.get("/v1/auth/me").json()["user"]["id"]
    )
    assert len(stored) == 1


def test_events_reject_unknown_name_and_invalid_uuid(client: TestClient) -> None:
    unknown = client.post(
        "/v1/events",
        json={"event_id": str(uuid4()), "event_name": "lesson_liked"},
    )
    assert unknown.status_code == 422
    bad_id = client.post(
        "/v1/events",
        json={"event_id": "not-a-uuid", "event_name": "upload_failed"},
    )
    assert bad_id.status_code == 422
