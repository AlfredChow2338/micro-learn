from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import upload_txt
from tests.e2e.helpers import answer_card, complete_session


def test_sixty_second_quiz_loop_grades_every_card_type(client: TestClient, sample_txt: Path) -> None:
    deck = upload_txt(client, sample_txt)
    started = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 8})
    assert started.status_code == 200, started.text
    session = started.json()
    by_type: dict[str, list[dict[str, Any]]] = {"mcq": [], "fill_blank": [], "concept_card": []}
    for card in session["cards"]:
        by_type[card["type"]].append(card)
        if card["type"] == "mcq":
            assert "correct_index" not in card
            assert len(card["options"]) == 4
        elif card["type"] == "fill_blank":
            assert "correct_answer" not in card
            assert len(card["chips"]) == 4
        else:
            assert card["title"]
            assert card["rule_of_thumb"]
    for card_type, cards in by_type.items():
        assert cards, card_type

    missed_ids: list[str] = []
    for _card_type, cards in by_type.items():
        correct = answer_card(client, session["session_id"], cards[0], correct=True)
        assert correct["is_correct"] is True
        assert correct["explanation"]
        assert correct["correct_answer"]
        if len(cards) > 1:
            incorrect = answer_card(client, session["session_id"], cards[1], correct=False)
            assert incorrect["is_correct"] is False
            missed_ids.append(cards[1]["id"])
            remaining = cards[2:]
        else:
            remaining = []
        for card in remaining:
            answer_card(client, session["session_id"], card, correct=True)

    summary = complete_session(client, session["session_id"])
    assert summary["session_id"] == session["session_id"]
    assert summary["total_cards"] == 8
    assert summary["correct_count"] == 8 - len(missed_ids)
    assert summary["elapsed_seconds"] >= 0
    assert {item["card_id"] for item in summary["missed_cards"]} == set(missed_ids)
    assert summary["topic_breakdown"]
    assert all("accuracy_pct" in item and "is_weak" in item for item in summary["topic_breakdown"])

    stats = client.get("/v1/stats", params={"tz_name": "UTC"})
    assert stats.status_code == 200, stats.text
    body = stats.json()
    assert body["completed_today"] >= 1
    assert body["current_streak"] >= 1
    assert body["daily_goal"] == 1
    assert body["daily_goal_met"] is True


def test_retry_missed_cards_starts_a_follow_up_session(client: TestClient, sample_txt: Path) -> None:
    deck = upload_txt(client, sample_txt)
    session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
    missed_ids: list[str] = []
    for index, card in enumerate(session["cards"]):
        correct = index >= 2
        answer_card(client, session["session_id"], card, correct=correct)
        if not correct:
            missed_ids.append(card["id"])
    complete_session(client, session["session_id"])

    retry = client.post("/v1/sessions", json={"retry_missed_from_session_id": session["session_id"]})
    assert retry.status_code == 200, retry.text
    retry_body = retry.json()
    assert retry_body["session_id"] != session["session_id"]
    assert [card["id"] for card in retry_body["cards"]] == missed_ids
