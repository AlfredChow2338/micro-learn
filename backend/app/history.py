from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException

from app.database import Database, iso
from app.schemas import (
    ActiveSessionAnswer,
    ActiveSessionOut,
    ActiveSessionResponse,
    HistoryTopicBreakdownItem,
    SessionDetailResponse,
    SessionHistoryItem,
    SessionHistoryResponse,
    SessionReviewItem,
    SessionStatus,
    StarterSessionSyncRequest,
    StarterSessionSyncResponse,
    StarterSyncCard,
)
from app.services import _as_card_type, _card_correct_answer, _card_prompt, format_user_answer, public_card
from app.titles import sanitize_topic

STARTER_SOURCE_FILENAME = "starter-deck.txt"
STARTER_DECK_TITLE = "Why 60-Second Active Recall Works"


def _parse_dt(value: object) -> datetime | None:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed


def _require_dt(value: object) -> datetime:
    parsed = _parse_dt(value)
    if parsed is None:
        return datetime.now(UTC)
    return parsed


def _status(value: object) -> SessionStatus:
    raw = str(value or "in_progress")
    if raw == "completed":
        return "completed"
    if raw == "abandoned":
        return "abandoned"
    return "in_progress"


def _elapsed_int(value: object) -> int:
    if value is None:
        return 0
    try:
        return max(0, int(round(float(str(value)))))
    except (TypeError, ValueError):
        return 0


def _card_options(payload: dict[str, Any]) -> list[str]:
    card_type = payload.get("type")
    if card_type == "mcq":
        options = payload.get("options") or []
        return [str(item) for item in options] if isinstance(options, list) else []
    if card_type == "fill_blank":
        chips = payload.get("chips") or []
        return [str(item) for item in chips] if isinstance(chips, list) else []
    return ["Got It", "Review Again"]


def _session_metrics(db: Database, session: dict[str, Any]) -> dict[str, Any]:
    answers = {str(row["card_id"]): row for row in db.list_answers(str(session["id"]))}
    topic_stats: dict[str, dict[str, int]] = {}
    correct_count = 0
    answered_count = 0
    for card_id in session["card_ids"]:
        card = db.get_card(str(card_id))
        payload = card["payload"] if card else {}
        topic = sanitize_topic(str((card or {}).get("topic") or payload.get("topic") or "General"))
        stats = topic_stats.setdefault(topic, {"correct": 0, "total": 0})
        stats["total"] += 1
        answer = answers.get(str(card_id))
        if answer is None:
            continue
        answered_count += 1
        if int(answer.get("is_correct") or 0):
            correct_count += 1
            stats["correct"] += 1
    total_cards = len(session["card_ids"])
    denom = total_cards if total_cards else 0
    accuracy = int(round((correct_count / denom) * 100)) if denom else 0
    breakdown = [
        HistoryTopicBreakdownItem(topic=topic, correct=values["correct"], total=values["total"])
        for topic, values in topic_stats.items()
    ]
    breakdown.sort(key=lambda item: item.topic)
    return {
        "correct_count": correct_count,
        "answered_count": answered_count,
        "total_cards": total_cards,
        "accuracy_pct": accuracy,
        "topic_breakdown": breakdown,
        "answers": answers,
    }


def history_item_from_session(db: Database, session: dict[str, Any]) -> SessionHistoryItem:
    metrics = _session_metrics(db, session)
    return SessionHistoryItem(
        session_id=str(session["id"]),
        deck_id=str(session["deck_id"]) if session.get("deck_id") else None,
        deck_title=str(session.get("deck_title") or ""),
        mode=str(session.get("mode") or "deck"),
        status=_status(session.get("status")),
        started_at=_require_dt(session.get("started_at")),
        completed_at=_parse_dt(session.get("completed_at")),
        correct_count=int(metrics["correct_count"]),
        answered_count=int(metrics["answered_count"]),
        total_cards=int(metrics["total_cards"]),
        accuracy_pct=int(metrics["accuracy_pct"]),
        elapsed_seconds=_elapsed_int(session.get("elapsed_seconds")),
        topic_breakdown=metrics["topic_breakdown"],
    )


def list_session_history(
    db: Database,
    user_id: str,
    *,
    limit: int = 20,
    offset: int = 0,
    status: SessionStatus | None = None,
) -> SessionHistoryResponse:
    rows, total = db.list_sessions(user_id, limit=limit, offset=offset, status=status)
    return SessionHistoryResponse(
        sessions=[history_item_from_session(db, row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_session_detail(db: Database, session_id: str, user_id: str) -> SessionDetailResponse:
    session = db.get_session(session_id, user_id=user_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    metrics = _session_metrics(db, session)
    answers: dict[str, dict[str, Any]] = metrics["answers"]
    items: list[SessionReviewItem] = []
    for card_id in session["card_ids"]:
        card = db.get_card(str(card_id))
        payload = card["payload"] if card else {}
        answer = answers.get(str(card_id))
        items.append(
            SessionReviewItem(
                card_id=str(card_id),
                card_type=_as_card_type(str(payload.get("type") or (card or {}).get("card_type") or "mcq")),
                topic=sanitize_topic(str((card or {}).get("topic") or payload.get("topic") or "General")),
                prompt=_card_prompt(payload),
                options=_card_options(payload),
                submitted_answer=format_user_answer(payload, answer) if answer else None,
                correct_answer=str(answer["correct_answer"]) if answer else _card_correct_answer(payload),
                explanation=str((answer or {}).get("explanation") or payload.get("explanation") or ""),
                is_correct=bool(int(answer.get("is_correct") or 0)) if answer else None,
                guessed=bool(int((answer or {}).get("guessed") or 0)),
                answered_at=_parse_dt((answer or {}).get("answered_at")),
            )
        )
    summary = history_item_from_session(db, session)
    return SessionDetailResponse(**summary.model_dump(), items=items)


def get_active_session(
    db: Database, user_id: str, now: datetime | None = None
) -> ActiveSessionResponse:
    session = db.get_active_session(user_id, now=now)
    if session is None:
        return ActiveSessionResponse(session=None)
    cards = []
    for card_id in session["card_ids"]:
        card = db.get_card(str(card_id))
        if card is not None:
            cards.append(public_card(card["payload"]))
    answers: list[ActiveSessionAnswer] = []
    stored = {str(row["card_id"]): row for row in db.list_answers(str(session["id"]))}
    for card_id in session["card_ids"]:
        answer = stored.get(str(card_id))
        if answer is None:
            continue
        card = db.get_card(str(card_id))
        payload = card["payload"] if card else {}
        answers.append(
            ActiveSessionAnswer(
                card_id=str(card_id),
                is_correct=bool(int(answer.get("is_correct") or 0)),
                explanation=str(answer.get("explanation") or ""),
                correct_answer=str(answer.get("correct_answer") or ""),
                guessed=bool(int(answer.get("guessed") or 0)),
                submitted_answer=format_user_answer(payload, answer),
                answered_at=_parse_dt(answer.get("answered_at")),
            )
        )
    return ActiveSessionResponse(
        session=ActiveSessionOut(
            session_id=str(session["id"]),
            deck_id=str(session["deck_id"]) if session.get("deck_id") else None,
            deck_title=str(session.get("deck_title") or ""),
            mode=str(session.get("mode") or "deck"),
            status=_status(session.get("status")),
            started_at=_require_dt(session.get("started_at")),
            cards=cards,
            answers=answers,
            answered_count=len(answers),
            total_cards=len(session["card_ids"]),
            elapsed_seconds=_elapsed_int(session.get("elapsed_seconds")),
        )
    )


def abandon_session(db: Database, session_id: str, user_id: str, now: datetime | None = None) -> dict[str, str]:
    session = db.get_session(session_id, user_id=user_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.get("completed_at") or session.get("status") == "completed":
        raise HTTPException(status_code=409, detail="Session already completed")
    if session.get("status") != "abandoned":
        db.abandon_session(session_id, now=now)
    return {"session_id": session_id, "status": "abandoned"}


def _starter_card_id(deck_id: str, client_card_id: str) -> str:
    return f"{deck_id}:{client_card_id}"


def _starter_payload(card: StarterSyncCard, stored_id: str) -> dict[str, Any]:
    topic = sanitize_topic(card.topic)
    if card.type == "mcq":
        options = list(card.options or [])
        if len(options) != 4:
            raise HTTPException(status_code=400, detail="Starter MCQ cards need 4 options")
        correct_index = int(card.correct_index or 0)
        return {
            "id": stored_id,
            "type": "mcq",
            "prompt": card.prompt or "",
            "options": options,
            "correct_index": correct_index,
            "explanation": card.explanation,
            "topic": topic,
        }
    if card.type == "fill_blank":
        chips = list(card.chips or [])
        if len(chips) != 4:
            raise HTTPException(status_code=400, detail="Starter fill-blank cards need 4 chips")
        return {
            "id": stored_id,
            "type": "fill_blank",
            "prompt": card.prompt or "",
            "chips": chips,
            "correct_answer": card.correct_answer or "",
            "explanation": card.explanation,
            "topic": topic,
        }
    return {
        "id": stored_id,
        "type": "concept_card",
        "title": card.title or card.prompt or "",
        "explanation": card.explanation,
        "rule_of_thumb": card.rule_of_thumb or "",
        "topic": topic,
    }


def _ensure_starter_deck(db: Database, user_id: str) -> dict[str, Any]:
    existing = db.get_starter_deck(user_id)
    if existing is not None:
        if existing.get("status") != "ready":
            db.mark_deck_ready(str(existing["id"]), "Starter deck", title=STARTER_DECK_TITLE)
            refreshed = db.get_deck(str(existing["id"]), user_id=user_id)
            assert refreshed is not None
            return refreshed
        return existing
    deck = db.create_deck(
        title=STARTER_DECK_TITLE,
        source_filename=STARTER_SOURCE_FILENAME,
        source_type="txt",
        stored_path=None,
        user_id=user_id,
        is_starter=True,
    )
    db.mark_deck_ready(str(deck["id"]), "Starter deck", title=STARTER_DECK_TITLE)
    ready = db.get_deck(str(deck["id"]), user_id=user_id)
    assert ready is not None
    return ready


def _ensure_starter_cards(db: Database, deck_id: str, cards: list[StarterSyncCard]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    missing: list[dict[str, Any]] = []
    for card in cards:
        stored_id = _starter_card_id(deck_id, card.id)
        mapping[card.id] = stored_id
        if db.get_card(stored_id) is None:
            missing.append(_starter_payload(card, stored_id))
    if missing:
        db.insert_cards(deck_id, missing)
    return mapping


def sync_starter_session(
    db: Database,
    user_id: str,
    body: StarterSessionSyncRequest,
) -> StarterSessionSyncResponse:
    client_session_id = str(body.client_session_id)
    existing = db.get_session_by_client_id(user_id, client_session_id)
    deck = _ensure_starter_deck(db, user_id)
    if existing is not None:
        return StarterSessionSyncResponse(
            session_id=str(existing["id"]),
            client_session_id=client_session_id,
            created=False,
            deck_id=str(deck["id"]),
        )

    mapping = _ensure_starter_cards(db, str(deck["id"]), body.cards)
    stored_ids = [mapping[card.id] for card in body.cards]
    started = iso(body.started_at) if body.started_at is not None else iso(body.completed_at)
    completed = iso(body.completed_at)
    session = db.create_session(
        deck_id=str(deck["id"]),
        deck_title=body.deck_title or STARTER_DECK_TITLE,
        card_ids=stored_ids,
        user_id=user_id,
        mode="starter",
        client_session_id=client_session_id,
        started_at=started,
        completed_at=completed,
        elapsed_seconds=body.elapsed_seconds,
        status="completed",
    )
    answers_by_card = {answer.card_id: answer for answer in body.answers}
    for card in body.cards:
        stored_id = mapping[card.id]
        answer = answers_by_card.get(card.id)
        if answer is None:
            continue
        payload = db.get_card(stored_id)
        card_payload = payload["payload"] if payload else _starter_payload(card, stored_id)
        submitted = answer.submitted_answer or format_user_answer(
            card_payload,
            {
                "selected_option_index": answer.selected_option_index,
                "filled_text": answer.filled_text,
                "self_rating": answer.self_rating,
            },
        )
        db.insert_answer_row(
            session_id=str(session["id"]),
            card_id=stored_id,
            is_correct=answer.is_correct,
            answer={
                "card_id": stored_id,
                "selected_option_index": answer.selected_option_index,
                "filled_text": answer.filled_text,
                "self_rating": answer.self_rating,
                "guessed": answer.guessed,
                "submitted_answer": submitted,
            },
            explanation=card.explanation,
            correct_answer=_card_correct_answer(card_payload),
            guessed=answer.guessed and answer.is_correct,
            answered_at=iso(answer.answered_at) if answer.answered_at is not None else completed,
        )
    return StarterSessionSyncResponse(
        session_id=str(session["id"]),
        client_session_id=client_session_id,
        created=True,
        deck_id=str(deck["id"]),
    )


def preferences_out(row: dict[str, Any] | None) -> dict[str, Any]:
    if row is None:
        return {
            "daily_goal_rounds": 1,
            "reminder_enabled": False,
            "reminder_hour": 8,
            "reminder_minute": 30,
            "timezone": "UTC",
            "updated_at": None,
        }
    updated = _parse_dt(row.get("updated_at"))
    return {
        "daily_goal_rounds": int(row.get("daily_goal_rounds") or 1),
        "reminder_enabled": bool(int(row.get("reminder_enabled") or 0)),
        "reminder_hour": int(row.get("reminder_hour") or 8),
        "reminder_minute": int(row["reminder_minute"]) if row.get("reminder_minute") is not None else 30,
        "timezone": str(row.get("timezone") or "UTC"),
        "updated_at": updated,
    }


def daily_goal_for_user(db: Database, user_id: str) -> int:
    row = db.get_preferences(user_id)
    if row is None:
        return 1
    goal = int(row.get("daily_goal_rounds") or 1)
    return goal if goal > 0 else 1
