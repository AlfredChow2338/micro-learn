from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import card_payload, wait_for_deck

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "agent_evals_20kb.txt"


def _answer_card(client: TestClient, session_id: str, card: dict[str, Any]) -> dict[str, Any]:
    payload = card_payload(client, card["id"])
    body: dict[str, Any] = {"card_id": card["id"]}
    if card["type"] == "mcq":
        body["selected_option_index"] = payload["correct_index"]
    elif card["type"] == "fill_blank":
        body["filled_text"] = payload["correct_answer"]
    else:
        body["self_rating"] = "got_it"
    response = client.post(f"/v1/sessions/{session_id}/answers", json=body)
    assert response.status_code == 200, response.text
    result = response.json()
    assert isinstance(result, dict)
    return result


def test_agent_evals_fixture_is_canonical_and_under_20kb() -> None:
    assert FIXTURE.exists()
    size = FIXTURE.stat().st_size
    assert 0 < size < 20 * 1024
    text = FIXTURE.read_text(encoding="utf-8")
    assert "Agent Evals, Step by Step" in text
    assert "Evaluating an agent means writing down" in text


def test_agent_evals_material_end_to_end_session(client: TestClient) -> None:
    with FIXTURE.open("rb") as handle:
        upload = client.post(
            "/v1/materials",
            files={"file": ("agent_evals_20kb.txt", handle, "text/plain")},
            data={"title": "Agent Evals, Step by Step"},
        )
    assert upload.status_code == 200, upload.text
    deck = wait_for_deck(client, upload.json()["id"])
    assert deck["status"] == "ready", deck
    assert deck["source_filename"] == "agent_evals_20kb.txt"
    assert deck["source_type"] == "txt"
    assert deck["card_count"] >= 5
    assert deck["title"]
    assert deck["title"] != "agent_evals_20kb.txt"
    assert ".txt" not in deck["title"].lower()
    assert ".pdf" not in deck["title"].lower()
    assert ".png" not in deck["title"].lower()

    session_response = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5})
    assert session_response.status_code == 200, session_response.text
    session = session_response.json()
    assert session["deck_title"] == deck["title"]
    assert ".txt" not in session["deck_title"].lower()
    assert len(session["cards"]) == 5

    seen_types = {card["type"] for card in session["cards"]}
    assert seen_types <= {"mcq", "fill_blank", "concept_card"}
    assert seen_types, "session returned no cards"

    answered_types: set[str] = set()
    for card in session["cards"]:
        result = _answer_card(client, session["session_id"], card)
        assert result["is_correct"] is True
        assert result["explanation"]
        assert result["correct_answer"]
        answered_types.add(card["type"])
    assert answered_types == seen_types

    complete = client.post(f"/v1/sessions/{session['session_id']}/complete")
    assert complete.status_code == 200, complete.text
    summary = complete.json()
    assert summary["session_id"] == session["session_id"]
    assert summary["total_cards"] == 5
    assert summary["correct_count"] == 5
    assert summary["elapsed_seconds"] >= 0
    assert summary["missed_items"] == []
    assert summary["missed_cards"] == []
    assert summary["topic_breakdown"]
    assert all(item["is_weak"] is False for item in summary["topic_breakdown"])
