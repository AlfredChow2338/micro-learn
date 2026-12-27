from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from app.titles import sanitize_topic

INTERVAL_LADDER: tuple[int, ...] = (1, 3, 7, 14, 30)
WEAKNESS_CLEAR_STREAK = 2
MASTERY_CAP_AFTER_MISS = 39
GUESSED_CREDIT = 0.5
DAILY_MIX_LIMIT = 6

MasteryTier = Literal["shaky", "building", "strong"]


@dataclass(frozen=True)
class ReviewState:
    stability_days: float
    interval_days: int
    next_review_at: datetime | None
    last_reviewed_at: datetime | None
    consecutive_correct: int
    last_correct_session_id: str | None
    attempts: int
    correct_count: int
    miss_count: int


@dataclass(frozen=True)
class ReviewUpdate:
    stability_days: float
    interval_days: int
    next_review_at: datetime
    last_reviewed_at: datetime
    consecutive_correct: int
    last_correct_session_id: str | None
    attempts: int
    correct_count: int
    miss_count: int
    due: bool
    clears_weakness: bool


def parse_utc(value: str | datetime | None) -> datetime | None:
    if value is None or value == "":
        return None
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def isoformat_utc(instant: datetime) -> str:
    aware = instant if instant.tzinfo is not None else instant.replace(tzinfo=UTC)
    return aware.astimezone(UTC).isoformat()


def interval_for_streak(consecutive_correct: int) -> int:
    if consecutive_correct <= 0:
        return 0
    index = min(consecutive_correct, len(INTERVAL_LADDER)) - 1
    return INTERVAL_LADDER[index]


def default_review_state() -> ReviewState:
    return ReviewState(
        stability_days=1.0,
        interval_days=0,
        next_review_at=None,
        last_reviewed_at=None,
        consecutive_correct=0,
        last_correct_session_id=None,
        attempts=0,
        correct_count=0,
        miss_count=0,
    )


def review_state_from_row(row: dict[str, Any]) -> ReviewState:
    return ReviewState(
        stability_days=float(row["stability_days"]) if row.get("stability_days") is not None else 1.0,
        interval_days=int(row.get("interval_days") or 0),
        next_review_at=parse_utc(row.get("next_review_at")),
        last_reviewed_at=parse_utc(row.get("last_reviewed_at") or row.get("last_seen_at")),
        consecutive_correct=int(row.get("consecutive_correct") or 0),
        last_correct_session_id=(
            str(row["last_correct_session_id"]) if row.get("last_correct_session_id") else None
        ),
        attempts=int(row.get("attempts") or row.get("times_seen") or 0),
        correct_count=int(row.get("correct_count") or row.get("times_correct") or 0),
        miss_count=int(row.get("miss_count") or 0),
    )


def apply_review(
    state: ReviewState,
    *,
    is_correct: bool,
    guessed: bool,
    session_id: str,
    now: datetime,
    has_open_weakness: bool,
) -> ReviewUpdate:
    instant = now if now.tzinfo is not None else now.replace(tzinfo=UTC)
    instant = instant.astimezone(UTC)
    attempts = state.attempts + 1

    if not is_correct:
        return ReviewUpdate(
            stability_days=1.0,
            interval_days=0,
            next_review_at=instant,
            last_reviewed_at=instant,
            consecutive_correct=0,
            last_correct_session_id=state.last_correct_session_id,
            attempts=attempts,
            correct_count=state.correct_count,
            miss_count=state.miss_count + 1,
            due=True,
            clears_weakness=False,
        )

    correct_count = state.correct_count + 1
    if guessed:
        return ReviewUpdate(
            stability_days=1.0,
            interval_days=1,
            next_review_at=instant + timedelta(days=1),
            last_reviewed_at=instant,
            consecutive_correct=state.consecutive_correct,
            last_correct_session_id=state.last_correct_session_id,
            attempts=attempts,
            correct_count=correct_count,
            miss_count=state.miss_count,
            due=False,
            clears_weakness=False,
        )

    consecutive = state.consecutive_correct
    last_correct_session_id = state.last_correct_session_id
    interval_days = state.interval_days
    stability_days = state.stability_days
    next_review_at = state.next_review_at or instant

    if session_id != state.last_correct_session_id:
        consecutive = state.consecutive_correct + 1
        interval_days = interval_for_streak(consecutive)
        stability_days = float(interval_days)
        next_review_at = instant + timedelta(days=interval_days)
        last_correct_session_id = session_id

    clears = has_open_weakness and consecutive >= WEAKNESS_CLEAR_STREAK
    return ReviewUpdate(
        stability_days=stability_days,
        interval_days=interval_days,
        next_review_at=next_review_at,
        last_reviewed_at=instant,
        consecutive_correct=consecutive,
        last_correct_session_id=last_correct_session_id,
        attempts=attempts,
        correct_count=correct_count,
        miss_count=state.miss_count,
        due=False,
        clears_weakness=clears,
    )


def downgrade_correct_to_guess(
    state: ReviewState,
    *,
    session_id: str,
    now: datetime,
    previous_consecutive: int,
    previous_last_correct_session_id: str | None,
    reopen_weakness: bool = False,
) -> ReviewUpdate:
    """Recompute SR after a correct answer is marked as a lucky guess."""
    instant = now if now.tzinfo is not None else now.replace(tzinfo=UTC)
    instant = instant.astimezone(UTC)
    consecutive = state.consecutive_correct
    last_correct_session_id = state.last_correct_session_id
    if state.last_correct_session_id == session_id:
        consecutive = previous_consecutive
        last_correct_session_id = previous_last_correct_session_id
    if reopen_weakness:
        consecutive = 0

    return ReviewUpdate(
        stability_days=1.0,
        interval_days=1,
        next_review_at=instant + timedelta(days=1),
        last_reviewed_at=instant,
        consecutive_correct=consecutive,
        last_correct_session_id=last_correct_session_id,
        attempts=state.attempts,
        correct_count=state.correct_count,
        miss_count=state.miss_count,
        due=False,
        clears_weakness=False,
    )


def days_since(reviewed_at: datetime | None, now: datetime) -> float:
    if reviewed_at is None:
        return 0.0
    instant = now if now.tzinfo is not None else now.replace(tzinfo=UTC)
    delta = instant.astimezone(UTC) - reviewed_at.astimezone(UTC)
    return max(0.0, delta.total_seconds() / 86400.0)


def retrievability(days_since_review: float, stability_days: float) -> float:
    stability = max(float(stability_days), 1.0)
    return math.exp(-days_since_review / stability)


def weighted_accuracy(*, attempts: int, full_correct: int, guessed_correct: int) -> float:
    if attempts <= 0:
        return 0.0
    credit = float(full_correct) + GUESSED_CREDIT * float(guessed_correct)
    return max(0.0, min(1.0, credit / float(attempts)))


def mastery_tier(score: int, *, is_new: bool) -> MasteryTier:
    if is_new or score < 50:
        return "shaky"
    if score < 80:
        return "building"
    return "strong"


def compute_mastery_score(
    *,
    attempts: int,
    full_correct: int,
    guessed_correct: int,
    stability_days: float,
    last_reviewed_at: datetime | None,
    now: datetime,
    unresolved_weakness: bool,
    recent_miss: bool,
) -> int:
    if attempts <= 0:
        return 0
    accuracy = weighted_accuracy(
        attempts=attempts,
        full_correct=full_correct,
        guessed_correct=guessed_correct,
    )
    decay = retrievability(days_since(last_reviewed_at, now), stability_days)
    score = accuracy * decay * 100.0
    if unresolved_weakness or recent_miss:
        score = min(score, float(MASTERY_CAP_AFTER_MISS))
    return int(max(0, min(100, round(score))))


def is_due(
    *,
    next_review_at: datetime | None,
    now: datetime,
    unresolved_weakness: bool,
    attempts: int,
) -> bool:
    if unresolved_weakness:
        return True
    if attempts <= 0 or next_review_at is None:
        return True
    instant = now if now.tzinfo is not None else now.replace(tzinfo=UTC)
    return next_review_at <= instant.astimezone(UTC)


def normalize_topic(topic: str | None) -> str:
    return sanitize_topic(str(topic or "General")).strip() or "General"


def concept_slug(deck_id: str, topic: str) -> str:
    normalized = normalize_topic(topic).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-") or "general"
    deck_part = re.sub(r"[^a-zA-Z0-9_-]+", "-", deck_id).strip("-") or "deck"
    return f"{deck_part}-{slug}"


def concept_summary(cards: Sequence[dict[str, Any]]) -> str:
    for card in cards:
        payload = card.get("payload") or {}
        rule = str(payload.get("rule_of_thumb") or "").strip()
        if rule:
            return _clip_sentence(rule)
    for card in cards:
        payload = card.get("payload") or {}
        explanation = str(payload.get("explanation") or "").strip()
        if explanation:
            return _clip_sentence(explanation)
        topic = str(card.get("topic") or payload.get("topic") or "").strip()
        if topic:
            return f"Review the core rule for {normalize_topic(topic)}."
    return "Review this concept until recall feels automatic."


def _clip_sentence(text: str, max_chars: int = 140) -> str:
    cleaned = " ".join(text.split())
    if not cleaned:
        return "Review this concept until recall feels automatic."
    for separator in (". ", "! ", "? "):
        if separator in cleaned:
            cleaned = cleaned.split(separator, 1)[0] + separator.strip()
            break
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 1].rstrip() + "…"
    return cleaned
