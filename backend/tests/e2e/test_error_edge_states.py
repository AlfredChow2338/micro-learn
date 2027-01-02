from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import upload_txt, wait_for_deck
from tests.e2e.helpers import answer_card


def test_rejects_unsupported_empty_and_oversized_uploads(client: TestClient, tmp_path: Path) -> None:
    bogus = tmp_path / "notes.docx"
    bogus.write_bytes(b"not a supported document")
    with bogus.open("rb") as handle:
        unsupported = client.post(
            "/v1/materials",
            files={
                "file": (
                    "notes.docx",
                    handle,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
    assert unsupported.status_code == 400
    assert "Unsupported file type" in unsupported.json()["detail"]

    empty = tmp_path / "empty.txt"
    empty.write_bytes(b"")
    with empty.open("rb") as handle:
        empty_response = client.post(
            "/v1/materials",
            files={"file": ("empty.txt", handle, "text/plain")},
        )
    assert empty_response.status_code == 400
    assert "empty" in empty_response.json()["detail"].lower()

    huge = tmp_path / "huge.txt"
    huge.write_bytes(b"a" * (10 * 1024 * 1024 + 1))
    with huge.open("rb") as handle:
        oversize = client.post(
            "/v1/materials",
            files={"file": ("huge.txt", handle, "text/plain")},
        )
    assert oversize.status_code == 400
    assert "10 MB" in oversize.json()["detail"]

    missing = client.post("/v1/materials", data={"title": "Nothing"})
    assert missing.status_code == 400


def test_corrupted_and_blank_files_fail_generation(client: TestClient, tmp_path: Path) -> None:
    corrupt_pdf = tmp_path / "corrupt.pdf"
    corrupt_pdf.write_bytes(b"%PDF-1.4\nthis is not a real pdf")
    with corrupt_pdf.open("rb") as handle:
        uploaded = client.post(
            "/v1/materials",
            files={"file": ("corrupt.pdf", handle, "application/pdf")},
        )
    assert uploaded.status_code == 200, uploaded.text
    failed_pdf = wait_for_deck(client, uploaded.json()["id"])
    assert failed_pdf["status"] == "failed"
    assert failed_pdf["error_message"]

    blank_txt = tmp_path / "blank.txt"
    blank_txt.write_text("   \n\n", encoding="utf-8")
    with blank_txt.open("rb") as handle:
        blank_upload = client.post(
            "/v1/materials",
            files={"file": ("blank.txt", handle, "text/plain")},
        )
    assert blank_upload.status_code == 200, blank_upload.text
    failed_txt = wait_for_deck(client, blank_upload.json()["id"])
    assert failed_txt["status"] == "failed"

    latin1 = tmp_path / "latin1.txt"
    latin1.write_bytes(b"\xff\xfe not utf-8")
    with latin1.open("rb") as handle:
        encoding_upload = client.post(
            "/v1/materials",
            files={"file": ("latin1.txt", handle, "text/plain")},
        )
    assert encoding_upload.status_code == 200, encoding_upload.text
    failed_encoding = wait_for_deck(client, encoding_upload.json()["id"])
    assert failed_encoding["status"] == "failed"


def test_session_and_resource_errors(client: TestClient, sample_txt: Path) -> None:
    missing_deck = client.post("/v1/sessions", json={"deck_id": "missing-deck"})
    assert missing_deck.status_code == 404

    no_ready = client.post("/v1/sessions", json={})
    assert no_ready.status_code == 400

    deck = upload_txt(client, sample_txt)
    session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 5}).json()
    card = session["cards"][0]

    missing_session = client.post("/v1/sessions/does-not-exist/answers", json={"card_id": card["id"]})
    assert missing_session.status_code == 404

    foreign = client.post(
        f"/v1/sessions/{session['session_id']}/answers",
        json={"card_id": "not-in-session", "selected_option_index": 0},
    )
    assert foreign.status_code == 400

    if card["type"] == "mcq":
        incomplete = client.post(
            f"/v1/sessions/{session['session_id']}/answers",
            json={"card_id": card["id"]},
        )
        assert incomplete.status_code == 400

    first = answer_card(client, session["session_id"], card, correct=True)
    duplicate = client.post(
        f"/v1/sessions/{session['session_id']}/answers",
        json={"card_id": card["id"], "selected_option_index": 0, "filled_text": "x", "self_rating": "got_it"},
    )
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["is_correct"] is True
    assert duplicate.json()["correct_answer"] == first["correct_answer"]

    missing_complete = client.post("/v1/sessions/does-not-exist/complete")
    assert missing_complete.status_code == 404

    missing_weaknesses = client.get("/v1/weaknesses", params={"deck_id": "missing-deck"})
    assert missing_weaknesses.status_code == 404

    retry_perfect = client.post("/v1/sessions", json={"retry_missed_from_session_id": "missing-session"})
    assert retry_perfect.status_code == 404
