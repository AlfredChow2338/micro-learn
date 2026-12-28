from datetime import UTC, datetime
from pathlib import Path

from app.clock import MutableClock, get_clock
from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient

from tests.conftest import upload_txt
from tests.e2e.helpers import answer_card, card_row, complete_session, guest_headers


def test_misses_become_weaknesses_and_two_session_corrects_clear_them(
    settings: Settings, sample_txt: Path
) -> None:
    clock = MutableClock(datetime(2026, 12, 27, 9, 0, tzinfo=UTC))
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_clock] = lambda: clock
    with TestClient(app) as client:
        client.headers.update(guest_headers(client))
        deck = upload_txt(client, sample_txt)
        session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
        missed_ids: list[str] = []
        for index, card in enumerate(session["cards"]):
            correct = index >= 2
            answer_card(client, session["session_id"], card, correct=correct)
            row = card_row(client, card["id"])
            if correct:
                assert int(row["due"]) == 0
                assert int(row["times_correct"]) == 1
            else:
                missed_ids.append(card["id"])
                assert int(row["due"]) == 1
                assert int(row["priority"]) > 50
            assert int(row["times_seen"]) == 1
        complete_session(client, session["session_id"])

        listed = client.get("/v1/weaknesses", params={"deck_id": deck["id"]})
        assert listed.status_code == 200, listed.text
        body = listed.json()
        assert body["total_count"] == len(missed_ids)
        assert {item["card_id"] for item in body["weaknesses"]} == set(missed_ids)
        assert body["weak_topics"]

        drill = client.post("/v1/sessions/weaknesses", json={"deck_id": deck["id"], "max_cards": 8})
        assert drill.status_code == 200, drill.text
        drill_body = drill.json()
        assert {card["id"] for card in drill_body["cards"]} == set(missed_ids)
        for card in drill_body["cards"]:
            result = answer_card(client, drill_body["session_id"], card, correct=True)
            assert result["is_correct"] is True
            row = card_row(client, card["id"])
            assert int(row["due"]) == 0
        complete_session(client, drill_body["session_id"])

        still_open = client.get("/v1/weaknesses").json()
        assert still_open["total_count"] == len(missed_ids)

        clock.advance(days=1)
        second = client.post("/v1/sessions/weaknesses", json={"deck_id": deck["id"], "max_cards": 8})
        assert second.status_code == 200, second.text
        second_body = second.json()
        for card in second_body["cards"]:
            answer_card(client, second_body["session_id"], card, correct=True)
        complete_session(client, second_body["session_id"])

        cleared = client.get("/v1/weaknesses").json()
        assert cleared["total_count"] == 0
        none_left = client.post("/v1/sessions/weaknesses", json={})
        assert none_left.status_code == 400


def test_due_cards_are_preferred_when_starting_the_next_round(
    client: TestClient, sample_txt: Path
) -> None:
    deck = upload_txt(client, sample_txt)
    first = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
    answered_ids = [card["id"] for card in first["cards"]]
    for card in first["cards"]:
        answer_card(client, first["session_id"], card, correct=True)
    complete_session(client, first["session_id"])

    listed = client.get("/v1/decks").json()["decks"][0]
    assert listed["due_count"] == listed["card_count"] - 5

    remaining_due = listed["due_count"]
    assert remaining_due >= 1
    second = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
    second_ids = [card["id"] for card in second["cards"]]
    leading_due = second_ids[:remaining_due]
    assert set(leading_due).isdisjoint(set(answered_ids))
    for card_id in leading_due:
        assert int(card_row(client, card_id)["due"]) == 1
