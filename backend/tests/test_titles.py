from pathlib import Path

from app.generators.fallback import FallbackExerciseGenerator
from app.titles import looks_like_filename, summarize_title_from_text
from fastapi.testclient import TestClient

from tests.conftest import wait_for_deck

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "agent_evals_20kb.txt"


def _assert_clean_title(title: str) -> None:
    assert title.strip()
    lowered = title.lower()
    assert ".pdf" not in lowered
    assert ".txt" not in lowered
    assert ".png" not in lowered
    assert not looks_like_filename(title)
    assert 1 <= len(title.split()) <= 8


def test_fallback_title_summarizes_heading_without_filename() -> None:
    text = FIXTURE.read_text(encoding="utf-8")
    generated = FallbackExerciseGenerator().generate(text, "agent_evals_20kb.txt", source_type="txt")
    _assert_clean_title(generated.title)
    assert generated.title != "agent_evals_20kb"
    assert generated.title != "agent_evals_20kb.txt"
    topics = {card.topic for card in generated.cards}
    assert 2 <= len(topics) <= 4
    for card in generated.cards:
        assert card.topic.strip()
        assert len(card.topic.split()) <= 4


def test_summarize_title_strips_extensions_and_uses_heading() -> None:
    title = summarize_title_from_text(
        "Agent Evals, Step by Step\n\nEvaluating an agent means writing down the rubric first.",
        "agent_evals_20kb.txt",
    )
    _assert_clean_title(title)
    assert "Agent" in title
    filename_title = summarize_title_from_text("Short notes.", "9f3c2a1e-uuid.pdf")
    _assert_clean_title(filename_title)


def test_upload_without_title_uses_content_summary(client: TestClient) -> None:
    with FIXTURE.open("rb") as handle:
        upload = client.post(
            "/v1/materials",
            files={"file": ("agent_evals_20kb.txt", handle, "text/plain")},
        )
    assert upload.status_code == 200, upload.text
    processing_title = upload.json()["title"]
    assert processing_title == "agent_evals_20kb"
    deck = wait_for_deck(client, upload.json()["id"])
    assert deck["status"] == "ready", deck
    _assert_clean_title(deck["title"])
    assert deck["title"] != "agent_evals_20kb"
    assert deck["source_filename"] == "agent_evals_20kb.txt"


def test_pdf_uuid_filename_does_not_remain_deck_title(client: TestClient, sample_pdf: Path) -> None:
    with sample_pdf.open("rb") as handle:
        upload = client.post(
            "/v1/materials",
            files={"file": ("a1b2c3d4-e5f6-7890-abcd-ef1234567890.pdf", handle, "application/pdf")},
        )
    assert upload.status_code == 200, upload.text
    deck = wait_for_deck(client, upload.json()["id"])
    assert deck["status"] == "ready", deck
    _assert_clean_title(deck["title"])
    assert "a1b2c3d4" not in deck["title"]
