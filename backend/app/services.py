from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from app.config import Settings
from app.database import Database
from app.extraction import ExtractionError, extract_pasted_text, extract_text
from app.generators.factory import get_generator
from app.revision import select_daily_mix_cards
from app.schemas import (
    AnswerRequest,
    AnswerResponse,
    CardType,
    ConceptCard,
    CreateSessionRequest,
    ExerciseCard,
    FillBlankCard,
    GuessAnswerRequest,
    MCQCard,
    MissedCardItem,
    MissedItem,
    SessionCompleteResponse,
    SessionOut,
    TopicBreakdownItem,
    WeaknessesResponse,
    WeaknessItem,
    WeaknessSessionRequest,
    WeakTopicSummary,
)
from app.spaced import DAILY_MIX_LIMIT, normalize_topic
from app.titles import sanitize_generated_title, sanitize_topic

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".pdf": "pdf", ".txt": "txt", ".png": "png"}
CONTENT_TYPES = {
    "application/pdf": "pdf",
    "text/plain": "txt",
    "image/png": "png",
}


def public_card(payload: dict[str, Any]) -> ExerciseCard:
    topic = sanitize_topic(str(payload.get("topic") or "General"))
    card_type = payload["type"]
    if card_type == "mcq":
        return MCQCard(
            id=payload["id"],
            prompt=payload["prompt"],
            options=payload["options"],
            topic=topic,
        )
    if card_type == "fill_blank":
        return FillBlankCard(
            id=payload["id"],
            prompt=payload["prompt"],
            chips=payload["chips"],
            topic=topic,
        )
    return ConceptCard(
        id=payload["id"],
        title=payload["title"],
        explanation=payload["explanation"],
        rule_of_thumb=payload["rule_of_thumb"],
        topic=topic,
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


def validate_upload_bytes(data: bytes, source_type: str) -> None:
    if source_type == "pdf":
        if not data.startswith(b"%PDF-"):
            raise HTTPException(status_code=415, detail="File content does not match a PDF.")
        return
    if source_type == "png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(status_code=415, detail="File content does not match a PNG.")
        return
    if source_type == "txt":
        if b"\x00" in data:
            raise HTTPException(status_code=400, detail="TXT files must be UTF-8 text without NUL bytes.")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="TXT files must be UTF-8 encoded.") from exc
        return
    raise HTTPException(
        status_code=400,
        detail="Unsupported file type. Upload a .pdf, .txt, or .png file.",
    )


def _safe_deck_error(exc: Exception) -> str:
    if isinstance(exc, ExtractionError):
        message = str(exc).strip()
        if message:
            return message
    return "Could not process this material. Please try another file."


def _cleanup_stored_upload(db: Database, deck_id: str) -> None:
    deck = db.get_deck(deck_id)
    stored = deck.get("stored_path") if deck is not None else None
    if stored:
        path = Path(str(stored))
        try:
            if path.exists() and path.is_file():
                path.unlink()
        except OSError:
            logger.exception("Failed to delete uploaded source file for deck %s", deck_id)
    db.clear_deck_stored_path(deck_id)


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
        title = sanitize_generated_title(generated.title, text, str(deck["title"]))
        db.insert_cards(deck_id, payloads)
        db.mark_deck_ready(deck_id, text, title=title)
    except Exception as exc:
        logger.exception("Deck %s processing failed", deck_id)
        db.mark_deck_failed(deck_id, _safe_deck_error(exc))
    finally:
        _cleanup_stored_upload(db, deck_id)


def create_session(
    db: Database,
    settings: Settings,
    body: CreateSessionRequest,
    user_id: str,
    now: datetime | None = None,
) -> SessionOut:
    retry_id = body.retry_missed_from_session_id
    deck_id = body.deck_id
    card_count = body.card_count or settings.default_session_cards
    instant = now or datetime.now(UTC)
    topic = normalize_topic(body.topic) if body.topic and body.topic.strip() else None

    if retry_id:
        previous = db.get_session(retry_id, user_id=user_id)
        if previous is None:
            raise HTTPException(status_code=404, detail="Session not found")
        missed = db.missed_cards_for_session(retry_id)
        if not missed:
            raise HTTPException(status_code=400, detail="No missed items to retry")
        selected = missed[:card_count]
        deck_title = previous["deck_title"]
        deck_id = previous["deck_id"]
    elif body.mode == "daily_mix":
        if deck_id:
            deck = db.get_deck(deck_id, user_id=user_id, now=instant)
            if deck is None:
                raise HTTPException(status_code=404, detail="Deck not found")
            if deck["status"] != "ready":
                raise HTTPException(status_code=409, detail="Deck is not ready")
        selected = select_daily_mix_cards(db, user_id, instant, limit=DAILY_MIX_LIMIT)
        if deck_id:
            deck_cards = [card for card in selected if str(card["deck_id"]) == deck_id]
            if not deck_cards:
                deck_cards = db.list_ready_cards(deck_id, user_id=user_id)[:DAILY_MIX_LIMIT]
            selected = deck_cards
        if topic:
            selected = [card for card in selected if normalize_topic(str(card.get("topic"))) == topic]
        if not selected:
            raise HTTPException(status_code=400, detail="No cards available for a session")
        deck_ids = {str(card["deck_id"]) for card in selected}
        if len(deck_ids) == 1:
            only = db.get_deck(next(iter(deck_ids)), user_id=user_id, now=instant)
            deck_title = str(only["title"]) if only is not None else "Daily mix"
            deck_id = next(iter(deck_ids))
        else:
            deck_title = "Daily mix"
            deck_id = None
    else:
        if deck_id:
            deck = db.get_deck(deck_id, user_id=user_id, now=instant)
            if deck is None:
                raise HTTPException(status_code=404, detail="Deck not found")
            if deck["status"] != "ready":
                raise HTTPException(status_code=409, detail="Deck is not ready")
            deck_title = deck["title"]
        else:
            ready = [d for d in db.list_decks(user_id, now=instant) if d["status"] == "ready"]
            if not ready:
                raise HTTPException(status_code=400, detail="No ready decks available")
            deck_title = ready[0]["title"] if len(ready) == 1 else "Mixed review"
        selected = db.list_ready_cards(deck_id, user_id=user_id)
        if topic:
            selected = [card for card in selected if normalize_topic(str(card.get("topic"))) == topic]
            if deck_id is None and selected:
                deck_ids = {str(card["deck_id"]) for card in selected}
                if len(deck_ids) == 1:
                    only = db.get_deck(next(iter(deck_ids)), user_id=user_id, now=instant)
                    if only is not None:
                        deck_id = str(only["id"])
                        deck_title = str(only["title"])
            if selected:
                deck_title = f"{deck_title}: {topic}"
        selected = selected[:card_count]
        if not selected:
            raise HTTPException(status_code=400, detail="No cards available for a session")

    session = db.create_session(
        deck_id=deck_id,
        deck_title=deck_title,
        card_ids=[card["id"] for card in selected],
        retry_of_session_id=retry_id,
        user_id=user_id,
    )
    return SessionOut(
        session_id=session["id"],
        deck_title=session["deck_title"],
        cards=[public_card(card["payload"]) for card in selected],
    )


def create_weakness_session(db: Database, body: WeaknessSessionRequest, user_id: str) -> SessionOut:
    deck_id = body.deck_id
    topic = sanitize_topic(body.topic) if body.topic and body.topic.strip() else None
    if deck_id:
        deck = db.get_deck(deck_id, user_id=user_id)
        if deck is None:
            raise HTTPException(status_code=404, detail="Deck not found")
        deck_title = str(deck["title"])
    else:
        deck_title = "Weakness review"

    weaknesses = db.list_unresolved_weaknesses(deck_id=deck_id, topic=topic, user_id=user_id)
    if not weaknesses:
        raise HTTPException(status_code=400, detail="No unresolved weaknesses to revise")

    selected_meta = weaknesses[: body.max_cards]
    selected: list[dict[str, Any]] = []
    for item in selected_meta:
        card = db.get_card(str(item["card_id"]))
        if card is not None:
            selected.append(card)
    if not selected:
        raise HTTPException(status_code=400, detail="No unresolved weaknesses to revise")

    if deck_id is None and len({card["deck_id"] for card in selected}) == 1:
        only_deck = db.get_deck(str(selected[0]["deck_id"]), user_id=user_id)
        if only_deck is not None:
            deck_title = str(only_deck["title"])
            deck_id = str(only_deck["id"])
    if topic:
        deck_title = f"{deck_title}: {topic}" if deck_id else topic

    session = db.create_session(
        deck_id=deck_id,
        deck_title=deck_title,
        card_ids=[card["id"] for card in selected],
        user_id=user_id,
    )
    return SessionOut(
        session_id=session["id"],
        deck_title=session["deck_title"],
        cards=[public_card(card["payload"]) for card in selected],
    )


def _normalize(text: str) -> str:
    return " ".join(text.strip().lower().split())


def _as_card_type(value: str) -> CardType:
    if value == "fill_blank":
        return "fill_blank"
    if value == "concept_card":
        return "concept_card"
    return "mcq"


def _card_prompt(payload: dict[str, Any]) -> str:
    return str(payload.get("prompt") or payload.get("title") or "")


def _card_correct_answer(payload: dict[str, Any]) -> str:
    card_type = payload.get("type")
    if card_type == "mcq":
        options = payload.get("options") or []
        index = int(payload.get("correct_index") or 0)
        if isinstance(options, list) and 0 <= index < len(options):
            return str(options[index])
        return ""
    if card_type == "fill_blank":
        return str(payload.get("correct_answer") or "")
    return "got_it"


def format_user_answer(payload: dict[str, Any], answer: dict[str, Any] | None) -> str:
    if not answer:
        return ""
    raw = answer.get("answer_json")
    parsed: dict[str, Any]
    if isinstance(raw, str):
        loaded = json.loads(raw)
        parsed = loaded if isinstance(loaded, dict) else {}
    elif isinstance(raw, dict):
        parsed = raw
    else:
        parsed = answer
    card_type = payload.get("type")
    if card_type == "mcq":
        index = parsed.get("selected_option_index")
        options = payload.get("options") or []
        if isinstance(index, int) and isinstance(options, list) and 0 <= index < len(options):
            return str(options[index])
        return ""
    if card_type == "fill_blank":
        return str(parsed.get("filled_text") or "")
    rating = parsed.get("self_rating")
    if rating == "review_again":
        return "Review Again"
    if rating == "got_it":
        return "Got It"
    return str(rating or "")


def grade_answer(
    db: Database,
    session_id: str,
    body: AnswerRequest,
    user_id: str,
    now: datetime | None = None,
) -> AnswerResponse:
    session = db.get_session(session_id, user_id=user_id)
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

    your_answer = format_user_answer(payload, body.model_dump())
    db.record_answer(
        session_id=session_id,
        card_id=body.card_id,
        is_correct=is_correct,
        answer=body.model_dump(),
        explanation=explanation,
        correct_answer=correct_answer,
        deck_id=str(card["deck_id"]),
        your_answer=your_answer,
        user_id=user_id,
        guessed=bool(body.guessed) and is_correct,
        now=now,
    )
    return AnswerResponse(
        is_correct=is_correct,
        explanation=explanation,
        correct_answer=correct_answer,
    )


def mark_answer_guessed(
    db: Database,
    session_id: str,
    card_id: str,
    user_id: str,
    body: GuessAnswerRequest | None = None,
    now: datetime | None = None,
) -> AnswerResponse:
    session = db.get_session(session_id, user_id=user_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if card_id not in session["card_ids"]:
        raise HTTPException(status_code=400, detail="Card is not part of this session")
    answer = db.get_answer(session_id, card_id)
    if answer is None:
        raise HTTPException(status_code=404, detail="Answer not found")
    if not int(answer.get("is_correct") or 0):
        raise HTTPException(status_code=400, detail="Only correct answers can be marked as guesses")
    guessed = True if body is None else bool(body.guessed)
    if guessed:
        db.mark_answer_guessed(session_id=session_id, card_id=card_id, now=now)
    return AnswerResponse(
        is_correct=True,
        explanation=str(answer.get("explanation") or ""),
        correct_answer=str(answer.get("correct_answer") or ""),
    )


def complete_session(db: Database, session_id: str, user_id: str) -> SessionCompleteResponse:
    session = db.get_session(session_id, user_id=user_id)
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
    missed_cards: list[MissedCardItem] = []
    topic_stats: dict[str, dict[str, int]] = {}
    correct_count = 0
    for card_id in session["card_ids"]:
        card = db.get_card(card_id)
        payload = card["payload"] if card else {}
        prompt = _card_prompt(payload)
        explanation = str(payload.get("explanation") or "")
        topic = sanitize_topic(str((card or {}).get("topic") or payload.get("topic") or "General"))
        stats = topic_stats.setdefault(topic, {"correct": 0, "total": 0})
        stats["total"] += 1
        answer = answers.get(card_id)
        if answer and answer["is_correct"]:
            correct_count += 1
            stats["correct"] += 1
            continue
        missed_items.append(MissedItem(card_id=card_id, prompt=prompt, explanation=explanation))
        card_type = _as_card_type(str(payload.get("type") or "mcq"))
        rule = payload.get("rule_of_thumb")
        missed_cards.append(
            MissedCardItem(
                card_id=card_id,
                card_type=card_type,
                prompt=prompt,
                your_answer=format_user_answer(payload, answer),
                correct_answer=str(answer["correct_answer"]) if answer else _card_correct_answer(payload),
                explanation=explanation,
                rule_of_thumb=str(rule) if rule else None,
                topic=topic,
            )
        )

    topic_breakdown = [
        TopicBreakdownItem(
            topic=topic,
            correct=values["correct"],
            total=values["total"],
            accuracy_pct=int(round((values["correct"] / values["total"]) * 100)) if values["total"] else 0,
            is_weak=values["correct"] < values["total"],
        )
        for topic, values in topic_stats.items()
    ]
    topic_breakdown.sort(key=lambda item: (item.accuracy_pct, -item.total, item.topic))

    return SessionCompleteResponse(
        session_id=session_id,
        total_cards=len(session["card_ids"]),
        correct_count=correct_count,
        elapsed_seconds=round(float(elapsed), 2),
        missed_items=missed_items,
        missed_cards=missed_cards,
        topic_breakdown=topic_breakdown,
    )


def list_weaknesses(db: Database, user_id: str, deck_id: str | None = None) -> WeaknessesResponse:
    if deck_id:
        deck = db.get_deck(deck_id, user_id=user_id)
        if deck is None:
            raise HTTPException(status_code=404, detail="Deck not found")
    rows = db.list_unresolved_weaknesses(deck_id=deck_id, user_id=user_id)
    items: list[WeaknessItem] = []
    topic_stats: dict[str, dict[str, int]] = {}
    for row in rows:
        payload = row["payload"]
        topic = sanitize_topic(str(row.get("topic") or payload.get("topic") or "General"))
        card_type = _as_card_type(str(row.get("card_type") or payload.get("type") or "mcq"))
        rule = payload.get("rule_of_thumb")
        last_missed = datetime.fromisoformat(str(row["last_missed_at"]))
        items.append(
            WeaknessItem(
                card_id=str(row["card_id"]),
                deck_id=str(row["deck_id"]),
                deck_title=str(row["deck_title"]),
                card_type=card_type,
                prompt=_card_prompt(payload),
                your_last_answer=str(row.get("your_last_answer") or ""),
                correct_answer=_card_correct_answer(payload),
                explanation=str(payload.get("explanation") or ""),
                rule_of_thumb=str(rule) if rule else None,
                miss_count=int(row["miss_count"]),
                last_missed_at=last_missed,
                topic=topic,
            )
        )
        stats = topic_stats.setdefault(topic, {"weak_card_count": 0, "total_misses": 0})
        stats["weak_card_count"] += 1
        stats["total_misses"] += int(row["miss_count"])

    weak_topics = [
        WeakTopicSummary(
            topic=topic,
            weak_card_count=values["weak_card_count"],
            total_misses=values["total_misses"],
        )
        for topic, values in topic_stats.items()
    ]
    weak_topics.sort(key=lambda item: (-item.total_misses, -item.weak_card_count, item.topic))
    return WeaknessesResponse(weaknesses=items, total_count=len(items), weak_topics=weak_topics)
