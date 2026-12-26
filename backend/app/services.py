from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from app.config import Settings
from app.database import Database
from app.extraction import ExtractionError, extract_pasted_text, extract_text
from app.generators.factory import get_generator
from app.schemas import (
    AnswerRequest,
    AnswerResponse,
    ConceptCard,
    CreateSessionRequest,
    ExerciseCard,
    FillBlankCard,
    MCQCard,
    MissedItem,
    SessionCompleteResponse,
    SessionOut,
)

ALLOWED_EXTENSIONS = {".pdf": "pdf", ".txt": "txt", ".png": "png"}
CONTENT_TYPES = {
    "application/pdf": "pdf",
    "text/plain": "txt",
    "image/png": "png",
}


def public_card(payload: dict[str, Any]) -> ExerciseCard:
    card_type = payload["type"]
    if card_type == "mcq":
        return MCQCard(id=payload["id"], prompt=payload["prompt"], options=payload["options"])
    if card_type == "fill_blank":
        return FillBlankCard(id=payload["id"], prompt=payload["prompt"], chips=payload["chips"])
    return ConceptCard(
        id=payload["id"],
        title=payload["title"],
        explanation=payload["explanation"],
        rule_of_thumb=payload["rule_of_thumb"],
    )


def detect_source_type(filename: str, content_type: str | None) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix in ALLOWED_EXTENSIONS:
        return ALLOWED_EXTENSIONS[suffix]
    if content_type and content_type in CONTENT_TYPES:
        return CONTENT_TYPES[content_type]
    raise HTTPException(
        status_code=400,
        detail="Unsupported file type. Upload a .pdf, .txt, or .png file.",
    )


def process_deck(db: Database, settings: Settings, deck_id: str, pasted_text: str | None = None) -> None:
    deck = db.get_deck(deck_id)
    if deck is None:
        return
    try:
        if pasted_text is not None:
            text = extract_pasted_text(pasted_text)
        else:
            stored = deck.get("stored_path")
            if not stored:
                raise ExtractionError("Uploaded file is missing")
            text = extract_text(Path(stored), deck["source_type"], settings)
        generator = get_generator(settings)
        generated = generator.generate(text, deck["title"], source_type=str(deck["source_type"]))
        payloads = [card.model_dump() for card in generated.cards]
        if len(payloads) < 1:
            raise ExtractionError("No exercises could be generated")
        db.insert_cards(deck_id, payloads)
        db.mark_deck_ready(deck_id, text)
    except Exception as exc:
        db.mark_deck_failed(deck_id, str(exc))


def create_session(db: Database, settings: Settings, body: CreateSessionRequest) -> SessionOut:
    retry_id = body.retry_missed_from_session_id
    deck_id = body.deck_id
    card_count = body.card_count or settings.default_session_cards

    if retry_id:
        previous = db.get_session(retry_id)
        if previous is None:
            raise HTTPException(status_code=404, detail="Session not found")
        missed = db.missed_cards_for_session(retry_id)
        if not missed:
            raise HTTPException(status_code=400, detail="No missed items to retry")
        selected = missed[:card_count]
        deck_title = previous["deck_title"]
        deck_id = previous["deck_id"]
    else:
        if deck_id:
            deck = db.get_deck(deck_id)
            if deck is None:
                raise HTTPException(status_code=404, detail="Deck not found")
            if deck["status"] != "ready":
                raise HTTPException(status_code=409, detail="Deck is not ready")
            deck_title = deck["title"]
        else:
            ready = [d for d in db.list_decks() if d["status"] == "ready"]
            if not ready:
                raise HTTPException(status_code=400, detail="No ready decks available")
            deck_title = ready[0]["title"] if len(ready) == 1 else "Mixed review"
        selected = db.list_ready_cards(deck_id)[:card_count]
        if not selected:
            raise HTTPException(status_code=400, detail="No cards available for a session")

    session = db.create_session(
        deck_id=deck_id,
        deck_title=deck_title,
        card_ids=[card["id"] for card in selected],
        retry_of_session_id=retry_id,
    )
    return SessionOut(
        session_id=session["id"],
        deck_title=session["deck_title"],
        cards=[public_card(card["payload"]) for card in selected],
    )


def _normalize(text: str) -> str:
    return " ".join(text.strip().lower().split())


def grade_answer(db: Database, session_id: str, body: AnswerRequest) -> AnswerResponse:
    session = db.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.get("completed_at"):
        raise HTTPException(status_code=409, detail="Session already completed")
    if body.card_id not in session["card_ids"]:
        raise HTTPException(status_code=400, detail="Card is not part of this session")
    if db.get_answer(session_id, body.card_id):
        raise HTTPException(status_code=409, detail="Card already answered")

    card = db.get_card(body.card_id)
    if card is None:
        raise HTTPException(status_code=404, detail="Card not found")
    payload = card["payload"]
    card_type = payload["type"]

    if card_type == "mcq":
        if body.selected_option_index is None:
            raise HTTPException(status_code=400, detail="selected_option_index is required for mcq")
        is_correct = body.selected_option_index == payload["correct_index"]
        correct_answer = payload["options"][payload["correct_index"]]
        explanation = payload["explanation"]
    elif card_type == "fill_blank":
        if not body.filled_text:
            raise HTTPException(status_code=400, detail="filled_text is required for fill_blank")
        is_correct = _normalize(body.filled_text) == _normalize(payload["correct_answer"])
        correct_answer = payload["correct_answer"]
        explanation = payload["explanation"]
    elif card_type == "concept_card":
        if body.self_rating is None:
            raise HTTPException(status_code=400, detail="self_rating is required for concept_card")
        is_correct = body.self_rating == "got_it"
        correct_answer = "got_it"
        explanation = payload["explanation"]
    else:
        raise HTTPException(status_code=400, detail="Unknown card type")

    db.record_answer(
        session_id=session_id,
        card_id=body.card_id,
        is_correct=is_correct,
        answer=body.model_dump(),
        explanation=explanation,
        correct_answer=correct_answer,
    )
    return AnswerResponse(
        is_correct=is_correct,
        explanation=explanation,
        correct_answer=correct_answer,
    )


def complete_session(db: Database, session_id: str) -> SessionCompleteResponse:
    session = db.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    answers = {a["card_id"]: a for a in db.list_answers(session_id)}
    started = datetime.fromisoformat(session["started_at"])
    if started.tzinfo is None:
        started = started.replace(tzinfo=UTC)
    elapsed = session.get("elapsed_seconds")
    if elapsed is None:
        elapsed = max(0.0, (datetime.now(UTC) - started).total_seconds())
        db.complete_session(session_id, elapsed)

    missed_items: list[MissedItem] = []
    correct_count = 0
    for card_id in session["card_ids"]:
        card = db.get_card(card_id)
        payload = card["payload"] if card else {}
        prompt = payload.get("prompt") or payload.get("title") or ""
        explanation = payload.get("explanation") or ""
        answer = answers.get(card_id)
        if answer and answer["is_correct"]:
            correct_count += 1
        else:
            missed_items.append(
                MissedItem(card_id=card_id, prompt=prompt, explanation=explanation)
            )

    return SessionCompleteResponse(
        session_id=session_id,
        total_cards=len(session["card_ids"]),
        correct_count=correct_count,
        elapsed_seconds=round(float(elapsed), 2),
        missed_items=missed_items,
    )
