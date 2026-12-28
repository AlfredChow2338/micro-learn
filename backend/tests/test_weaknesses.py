from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import card_payload, upload_txt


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
    result = response.json()
    assert isinstance(result, dict)
    return result


def _complete(client: TestClient, session_id: str) -> dict[str, Any]:
    response = client.post(f"/v1/sessions/{session_id}/complete")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert isinstance(payload, dict)
    return payload


def test_wrong_answers_and_review_again_are_recorded(client: TestClient, sample_txt: Path) -> None:
    deck = upload_txt(client, sample_txt)
    session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 8}).json()
    missed: list[dict[str, Any]] = []
    saw_concept_miss = False
    saw_quiz_miss = False
    for card in session["cards"]:
        should_miss = card["type"] in {"mcq", "concept_card"} and (
            (card["type"] == "mcq" and not saw_quiz_miss) or (card["type"] == "concept_card" and not saw_concept_miss)
        )
        _answer_card(client, session["session_id"], card, correct=not should_miss)
        if should_miss:
            missed.append(card)
            if card["type"] == "mcq":
                saw_quiz_miss = True
            else:
                saw_concept_miss = True

    assert saw_quiz_miss and saw_concept_miss
    summary = _complete(client, session["session_id"])
    assert {item["card_id"] for item in summary["missed_cards"]} == {card["id"] for card in missed}
    for item in summary["missed_cards"]:
        assert item["your_answer"]
        assert item["correct_answer"]
        assert item["topic"]
        if item["card_type"] == "concept_card":
            assert item["your_answer"] == "Review Again"
            assert item["rule_of_thumb"]

    weaknesses = client.get("/v1/weaknesses")
    assert weaknesses.status_code == 200, weaknesses.text
    body = weaknesses.json()
    assert body["total_count"] == len(missed)
    assert {item["card_id"] for item in body["weaknesses"]} == {card["id"] for card in missed}
    for item in body["weaknesses"]:
        assert item["deck_id"] == deck["id"]
        assert item["deck_title"] == deck["title"]
        assert item["prompt"]
        assert item["your_last_answer"]
        assert item["correct_answer"]
        assert item["explanation"]
        assert item["miss_count"] == 1
        assert item["last_missed_at"]
        assert item["topic"]
        assert item["card_type"] in {"mcq", "fill_blank", "concept_card"}
    assert body["weak_topics"]
    assert all(topic["weak_card_count"] >= 1 and topic["total_misses"] >= 1 for topic in body["weak_topics"])
    misses = [topic["total_misses"] for topic in body["weak_topics"]]
    assert misses == sorted(misses, reverse=True)


def test_weaknesses_are_sorted_by_miss_count_then_recency(client: TestClient, sample_txt: Path) -> None:
    deck = upload_txt(client, sample_txt)
    first = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
    target = first["cards"][0]
    other = first["cards"][1]
    for card in first["cards"]:
        _answer_card(client, first["session_id"], card, correct=card["id"] not in {target["id"], other["id"]})
    _complete(client, first["session_id"])

    second = client.post(
        "/v1/sessions/weaknesses",
        json={"deck_id": deck["id"], "max_cards": 8},
    ).json()
    target_card = next(card for card in second["cards"] if card["id"] == target["id"])
    _answer_card(client, second["session_id"], target_card, correct=False)
    _complete(client, second["session_id"])

    body = client.get("/v1/weaknesses", params={"deck_id": deck["id"]}).json()
    assert body["weaknesses"][0]["card_id"] == target["id"]
    assert body["weaknesses"][0]["miss_count"] == 2
    assert body["weaknesses"][1]["card_id"] == other["id"]
    assert body["weaknesses"][1]["miss_count"] == 1


def test_weakness_session_and_correct_answer_resolves(client: TestClient, sample_txt: Path) -> None:
    deck = upload_txt(client, sample_txt)
    session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
    missed_ids: list[str] = []
    for index, card in enumerate(session["cards"]):
        correct = index >= 2
        _answer_card(client, session["session_id"], card, correct=correct)
        if not correct:
            missed_ids.append(card["id"])
    summary = _complete(client, session["session_id"])
    assert summary["topic_breakdown"]
    weak = [item for item in summary["topic_breakdown"] if item["is_weak"]]
    strong = [item for item in summary["topic_breakdown"] if not item["is_weak"]]
    assert weak
    ordered = summary["topic_breakdown"]
    assert ordered == sorted(ordered, key=lambda item: (item["accuracy_pct"], -item["total"], item["topic"]))
    if strong:
        assert ordered[0]["is_weak"] is True

    empty = client.post("/v1/sessions/weaknesses", json={"deck_id": "missing-deck"})
    assert empty.status_code == 404

    drill = client.post("/v1/sessions/weaknesses", json={"deck_id": deck["id"], "max_cards": 8})
    assert drill.status_code == 200, drill.text
    drill_body = drill.json()
    assert drill_body["session_id"]
    assert drill_body["cards"]
    assert {card["id"] for card in drill_body["cards"]} == set(missed_ids)
    for card in drill_body["cards"]:
        _answer_card(client, drill_body["session_id"], card, correct=True)
    _complete(client, drill_body["session_id"])

    still_open = client.get("/v1/weaknesses").json()
    assert still_open["total_count"] == len(missed_ids)

    second = client.post("/v1/sessions/weaknesses", json={"deck_id": deck["id"], "max_cards": 8})
    assert second.status_code == 200, second.text
    second_body = second.json()
    for card in second_body["cards"]:
        _answer_card(client, second_body["session_id"], card, correct=True)
    _complete(client, second_body["session_id"])

    cleared = client.get("/v1/weaknesses").json()
    assert cleared["total_count"] == 0
    assert cleared["weaknesses"] == []
    assert cleared["weak_topics"] == []

    none_left = client.post("/v1/sessions/weaknesses", json={})
    assert none_left.status_code == 400
    assert "No unresolved weaknesses" in none_left.json()["detail"]


def test_weakness_session_filters_by_topic(client: TestClient, sample_txt: Path) -> None:
    deck = upload_txt(client, sample_txt)
    session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 8}).json()
    missed_topics: dict[str, list[str]] = {}
    for card in session["cards"]:
        _answer_card(client, session["session_id"], card, correct=False)
        missed_topics.setdefault(card["topic"], []).append(card["id"])
    _complete(client, session["session_id"])

    listed = client.get("/v1/weaknesses").json()
    assert listed["total_count"] == 8
    topic = listed["weak_topics"][0]["topic"]
    filtered = client.post("/v1/sessions/weaknesses", json={"topic": topic, "max_cards": 8})
    assert filtered.status_code == 200, filtered.text
    cards = filtered.json()["cards"]
    assert cards
    assert all(card["topic"] == topic for card in cards)
    assert {card["id"] for card in cards} == set(missed_topics[topic])

    missing_topic = client.post("/v1/sessions/weaknesses", json={"topic": "Not A Real Topic"})
    assert missing_topic.status_code == 400


def test_topic_breakdown_flags_weak_and_strong_topics(client: TestClient, sample_txt: Path) -> None:
    deck = upload_txt(client, sample_txt)
    session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 8}).json()
    by_topic: dict[str, list[dict[str, Any]]] = {}
    for card in session["cards"]:
        by_topic.setdefault(card["topic"], []).append(card)
    assert len(by_topic) >= 2
    weak_topic = next(iter(by_topic))
    for topic, cards in by_topic.items():
        for card in cards:
            _answer_card(client, session["session_id"], card, correct=topic != weak_topic)
    summary = _complete(client, session["session_id"])
    breakdown = {item["topic"]: item for item in summary["topic_breakdown"]}
    assert breakdown[weak_topic]["is_weak"] is True
    assert breakdown[weak_topic]["correct"] == 0
    assert breakdown[weak_topic]["accuracy_pct"] == 0
    for topic, item in breakdown.items():
        if topic == weak_topic:
            continue
        assert item["is_weak"] is False
        assert item["correct"] == item["total"]
        assert item["accuracy_pct"] == 100
    assert summary["topic_breakdown"][0]["topic"] == weak_topic
    for item in summary["missed_cards"]:
        assert item["topic"] == weak_topic
