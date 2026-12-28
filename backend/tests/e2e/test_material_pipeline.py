from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import wait_for_deck
from tests.e2e.helpers import STUDY_PASTE, upload_file


def test_txt_pdf_and_png_uploads_generate_ready_decks(
    client: TestClient,
    sample_txt: Path,
    sample_pdf: Path,
    sample_png: Path,
) -> None:
    txt = upload_file(
        client,
        sample_txt,
        filename="photosynthesis.txt",
        content_type="text/plain",
        title="TXT notes",
    )
    pdf = upload_file(
        client,
        sample_pdf,
        filename="photosynthesis.pdf",
        content_type="application/pdf",
        title="PDF notes",
    )
    png = upload_file(
        client,
        sample_png,
        filename="photosynthesis.png",
        content_type="image/png",
        title="PNG notes",
    )
    for deck, source in ((txt, "txt"), (pdf, "pdf"), (png, "png")):
        assert deck["status"] == "ready", deck
        assert deck["source_type"] == source
        assert deck["card_count"] >= 5
        assert deck["due_count"] == deck["card_count"]
        assert deck["title"]
        assert ".txt" not in deck["title"].lower()
        assert ".pdf" not in deck["title"].lower()
        assert ".png" not in deck["title"].lower()

    listed = client.get("/v1/decks").json()["decks"]
    assert {deck["id"] for deck in listed} == {txt["id"], pdf["id"], png["id"]}


def test_paste_upload_runs_the_generation_pipeline(client: TestClient) -> None:
    response = client.post("/v1/materials", data={"title": "Pasted notes", "text": STUDY_PASTE})
    assert response.status_code == 200, response.text
    created = response.json()
    assert created["status"] in {"processing", "ready"}
    deck = wait_for_deck(client, created["id"])
    assert deck["status"] == "ready", deck
    assert deck["source_filename"] == "quick-paste.txt"
    assert deck["card_count"] >= 5

    session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 6})
    assert session.status_code == 200, session.text
    cards = session.json()["cards"]
    assert len(cards) == 6
    assert {card["type"] for card in cards} <= {"mcq", "fill_blank", "concept_card"}
    assert all(card["topic"] for card in cards)
