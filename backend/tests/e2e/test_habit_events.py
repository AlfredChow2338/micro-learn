from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from tests.conftest import upload_txt
from tests.e2e.helpers import answer_card, complete_session


def test_habit_stats_and_events_follow_a_completed_round(client: TestClient, sample_txt: Path) -> None:
    deck = upload_txt(client, sample_txt)
    started = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5})
    assert started.status_code == 200, started.text
    session = started.json()

    started_event = client.post(
        "/v1/events",
        json={
            "event_id": str(uuid4()),
            "event_name": "session_started",
            "session_id": session["session_id"],
        },
    )
    assert started_event.status_code == 202, started_event.text
    assert started_event.json()["accepted"] == 1

    for card in session["cards"]:
        answer_card(client, session["session_id"], card, correct=True)
    complete_session(client, session["session_id"])

    completed_event = client.post(
        "/v1/events",
        json={
            "event_id": str(uuid4()),
            "event_name": "session_completed",
            "session_id": session["session_id"],
        },
    )
    assert completed_event.status_code == 202, completed_event.text

    stats = client.get("/v1/stats", params={"tz_name": "UTC"})
    assert stats.status_code == 200, stats.text
    body = stats.json()
    listed = client.get("/v1/decks").json()["decks"][0]
    assert body["completed_today"] >= 1
    assert body["current_streak"] >= 1
    assert body["daily_goal_met"] is True
    assert body["due_count"] == listed["due_count"]

    stored = client.app.state.db.list_events(  # type: ignore[attr-defined]
        client.get("/v1/auth/me").json()["user"]["id"]
    )
    names = {row["event_name"] for row in stored}
    assert names == {"session_started", "session_completed"}
