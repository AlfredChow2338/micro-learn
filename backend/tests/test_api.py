from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import card_payload, upload_txt, wait_for_deck


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_openapi_includes_v1_endpoints(client: TestClient) -> None:
    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    paths = schema.json()["paths"]
    for path in [
        "/health",
        "/v1/decks",
        "/v1/materials",
        "/v1/sessions",
        "/v1/sessions/active",
        "/v1/sessions/starter/sync",
        "/v1/sessions/{session_id}",
        "/v1/sessions/{session_id}/abandon",
        "/v1/sessions/{session_id}/answers",
        "/v1/sessions/{session_id}/answers/{card_id}/guess",
        "/v1/sessions/{session_id}/complete",
        "/v1/sessions/weaknesses",
        "/v1/weaknesses",
        "/v1/revision/concepts",
        "/v1/stats",
        "/v1/preferences",
        "/v1/events",
        "/v1/auth/apple",
        "/v1/auth/google",
        "/v1/auth/google/start",
        "/v1/auth/google/callback",
        "/v1/auth/guest",
        "/v1/auth/me",
    ]:
        assert path in paths
    components = schema.json()["components"]["schemas"]
    for name in [
        "DeckOut",
        "SessionOut",
        "AnswerResponse",
        "SessionCompleteResponse",
        "WeaknessesResponse",
        "MissedCardItem",
        "TopicBreakdownItem",
        "StatsResponse",
        "AnalyticsEventsResponse",
        "RevisionConceptsResponse",
        "RevisionConceptOut",
    ]:
        assert name in components


def test_upload_txt_and_list_decks(client: TestClient, sample_txt: Path) -> None:
    deck = upload_txt(client, sample_txt)
    listed = client.get("/v1/decks").json()["decks"]
    assert len(listed) == 1
    assert listed[0]["id"] == deck["id"]
    assert listed[0]["title"]
    assert listed[0]["title"] != "photosynthesis.txt"
    assert ".txt" not in listed[0]["title"].lower()
    assert ".pdf" not in listed[0]["title"].lower()
    assert listed[0]["source_filename"] == "photosynthesis.txt"
    assert listed[0]["source_type"] == "txt"
    assert listed[0]["status"] == "ready"
    assert listed[0]["card_count"] >= 5
    assert listed[0]["due_count"] == listed[0]["card_count"]
    assert listed[0]["created_at"]


def test_upload_pdf(client: TestClient, sample_pdf: Path) -> None:
    with sample_pdf.open("rb") as handle:
        response = client.post(
            "/v1/materials",
            files={"file": ("photosynthesis.pdf", handle, "application/pdf")},
            data={"title": "PDF Notes"},
        )
    assert response.status_code == 200, response.text
    deck = wait_for_deck(client, response.json()["id"])
    assert deck["status"] == "ready", deck
    assert deck["source_type"] == "pdf"
    assert deck["card_count"] >= 5


def test_upload_png(client: TestClient, sample_png: Path) -> None:
    with sample_png.open("rb") as handle:
        response = client.post(
            "/v1/materials",
            files={"file": ("photosynthesis.png", handle, "image/png")},
            data={"title": "PNG Notes"},
        )
    assert response.status_code == 200, response.text
    deck = wait_for_deck(client, response.json()["id"])
    assert deck["status"] == "ready", deck
    assert deck["source_type"] == "png"
    assert deck["card_count"] >= 5


def test_quick_paste_text(client: TestClient) -> None:
    response = client.post(
        "/v1/materials",
        data={
            "title": "Pasted notes",
            "text": (
                "Mitochondria produce ATP through cellular respiration. "
                "The electron transport chain pumps protons across the inner membrane. "
                "Oxygen is the final electron acceptor in aerobic respiration."
            ),
        },
    )
    assert response.status_code == 200, response.text
    deck = wait_for_deck(client, response.json()["id"])
    assert deck["status"] == "ready", deck
    assert deck["source_type"] == "txt"
    assert deck["card_count"] >= 5


def test_reject_invalid_file_type(client: TestClient, tmp_path: Path) -> None:
    bogus = tmp_path / "notes.docx"
    bogus.write_bytes(b"not a supported document")
    with bogus.open("rb") as handle:
        response = client.post(
            "/v1/materials",
            files={
                "file": (
                    "notes.docx",
                    handle,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
    assert response.status_code == 400
    assert "Unsupported file type" in response.json()["detail"]


def test_reject_oversize_file(client: TestClient, tmp_path: Path) -> None:
    huge = tmp_path / "huge.txt"
    huge.write_bytes(b"a" * (10 * 1024 * 1024 + 1))
    with huge.open("rb") as handle:
        response = client.post(
            "/v1/materials",
            files={"file": ("huge.txt", handle, "text/plain")},
        )
    assert response.status_code == 400
    assert "10 MB" in response.json()["detail"]


def test_create_five_card_session(client: TestClient, sample_txt: Path) -> None:
    deck = upload_txt(client, sample_txt)
    response = client.post("/v1/sessions", json={"deck_id": deck["id"]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["session_id"]
    assert body["deck_title"]
    assert ".txt" not in body["deck_title"].lower()
    for card in body["cards"]:
        assert card["topic"]
        assert len(card["topic"].split()) <= 4
    assert len(body["cards"]) == 5
    types = {card["type"] for card in body["cards"]}
    assert types <= {"mcq", "fill_blank", "concept_card"}
    for card in body["cards"]:
        if card["type"] == "mcq":
            assert len(card["options"]) == 4
            assert "correct_index" not in card
        elif card["type"] == "fill_blank":
            assert len(card["chips"]) == 4
            assert "correct_answer" not in card
        else:
            assert card["title"]
            assert card["explanation"]
            assert len(card["explanation"].split()) <= 60


def _answer_card(
    client: TestClient, session_id: str, card: dict[str, Any], *, correct: bool
) -> dict[str, Any]:
    payload = card_payload(client, card["id"])
    body: dict[str, Any] = {"card_id": card["id"]}
    if card["type"] == "mcq":
        index = payload["correct_index"]
        body["selected_option_index"] = index if correct else (index + 1) % 4
    elif card["type"] == "fill_blank":
        body["filled_text"] = payload["correct_answer"] if correct else "wrong-chip"
    else:
        body["self_rating"] = "got_it" if correct else "review_again"
    response = client.post(f"/v1/sessions/{session_id}/answers", json=body)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert isinstance(payload, dict)
    return payload


def test_grade_all_card_types_and_complete(client: TestClient, sample_txt: Path) -> None:
    deck = upload_txt(client, sample_txt)
    session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 8}).json()
    by_type: dict[str, list[dict[str, Any]]] = {"mcq": [], "fill_blank": [], "concept_card": []}
    for card in session["cards"]:
        by_type[card["type"]].append(card)
    for card_type in by_type:
        assert len(by_type[card_type]) >= 2, by_type

    seen_incorrect = False
    for _card_type, cards in by_type.items():
        correct_result = _answer_card(client, session["session_id"], cards[0], correct=True)
        assert correct_result["is_correct"] is True
        assert correct_result["explanation"]
        assert correct_result["correct_answer"]

        incorrect_result = _answer_card(client, session["session_id"], cards[1], correct=False)
        assert incorrect_result["is_correct"] is False
        assert incorrect_result["explanation"]
        assert incorrect_result["correct_answer"]
        seen_incorrect = True

    assert seen_incorrect
    # Answer remaining cards so complete has a full set.
    answered_ids = {cards[0]["id"] for cards in by_type.values()} | {
        cards[1]["id"] for cards in by_type.values()
    }
    for card in session["cards"]:
        if card["id"] not in answered_ids:
            _answer_card(client, session["session_id"], card, correct=True)

    complete = client.post(f"/v1/sessions/{session['session_id']}/complete")
    assert complete.status_code == 200, complete.text
    summary = complete.json()
    assert summary["session_id"] == session["session_id"]
    assert summary["total_cards"] == 8
    assert summary["correct_count"] == 5
    assert summary["elapsed_seconds"] >= 0
    assert len(summary["missed_items"]) == 3
    for item in summary["missed_items"]:
        assert item["card_id"]
        assert item["prompt"]
        assert item["explanation"]
    assert len(summary["missed_cards"]) == 3
    for item in summary["missed_cards"]:
        assert item["card_id"]
        assert item["card_type"] in {"mcq", "fill_blank", "concept_card"}
        assert item["prompt"]
        assert item["your_answer"]
        assert item["correct_answer"]
        assert item["explanation"]
        assert item["topic"]
    assert summary["topic_breakdown"]
    assert all("topic" in item and "accuracy_pct" in item for item in summary["topic_breakdown"])


def test_retry_missed_items(client: TestClient, sample_txt: Path) -> None:
    deck = upload_txt(client, sample_txt)
    session = client.post("/v1/sessions", json={"deck_id": deck["id"]}).json()
    missed_ids: list[str] = []
    for index, card in enumerate(session["cards"]):
        correct = index >= 2
        _answer_card(client, session["session_id"], card, correct=correct)
        if not correct:
            missed_ids.append(card["id"])
    complete = client.post(f"/v1/sessions/{session['session_id']}/complete").json()
    assert {item["card_id"] for item in complete["missed_items"]} == set(missed_ids)

    retry = client.post(
        "/v1/sessions",
        json={"retry_missed_from_session_id": session["session_id"]},
    )
    assert retry.status_code == 200, retry.text
    retry_body = retry.json()
    assert retry_body["session_id"] != session["session_id"]
    assert [card["id"] for card in retry_body["cards"]] == missed_ids

    listed = client.get("/v1/decks").json()["decks"][0]
    assert listed["due_count"] >= len(missed_ids)
