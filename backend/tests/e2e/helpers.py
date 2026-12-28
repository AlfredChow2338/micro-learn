from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import card_payload, wait_for_deck

STUDY_PASTE = (
    "Photosynthesis converts light energy into chemical energy in plants. "
    "Chlorophyll absorbs sunlight mainly in the blue and red wavelengths. "
    "The Calvin cycle uses ATP and NADPH to fix carbon dioxide into glucose. "
    "Stomata are pores that regulate gas exchange on the leaf surface. "
    "Roots absorb water and minerals that travel through xylem tissue."
)


def guest_headers(client: TestClient) -> dict[str, str]:
    response = client.post("/v1/auth/guest")
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def answer_card(
    client: TestClient,
    session_id: str,
    card: dict[str, Any],
    *,
    correct: bool,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    payload = card_payload(client, card["id"])
    body: dict[str, Any] = {"card_id": card["id"]}
    if card["type"] == "mcq":
        index = int(payload["correct_index"])
        body["selected_option_index"] = index if correct else (index + 1) % 4
    elif card["type"] == "fill_blank":
        body["filled_text"] = payload["correct_answer"] if correct else "wrong-chip"
    else:
        body["self_rating"] = "got_it" if correct else "review_again"
    response = client.post(
        f"/v1/sessions/{session_id}/answers",
        json=body,
        headers=headers,
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert isinstance(result, dict)
    return result


def complete_session(
    client: TestClient,
    session_id: str,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    response = client.post(f"/v1/sessions/{session_id}/complete", headers=headers)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert isinstance(payload, dict)
    return payload


def upload_file(
    client: TestClient,
    path: Path,
    *,
    filename: str,
    content_type: str,
    title: str,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    with path.open("rb") as handle:
        response = client.post(
            "/v1/materials",
            files={"file": (filename, handle, content_type)},
            data={"title": title},
            headers=headers,
        )
    assert response.status_code == 200, response.text
    deck = wait_for_deck(client, response.json()["id"])
    return deck


def card_row(client: TestClient, card_id: str) -> dict[str, Any]:
    db = client.app.state.db  # type: ignore[attr-defined]
    card = db.get_card(card_id)
    assert card is not None
    assert isinstance(card, dict)
    return card
