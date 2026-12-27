from __future__ import annotations

import random
from collections import defaultdict
from datetime import datetime
from typing import Any

from app.database import Database
from app.schemas import RevisionConceptOut, RevisionConceptsResponse, RevisionDeckOut
from app.spaced import (
    DAILY_MIX_LIMIT,
    compute_mastery_score,
    concept_slug,
    concept_summary,
    is_due,
    mastery_tier,
    normalize_topic,
    review_state_from_row,
)


def _answer_credit_counts(answers: list[dict[str, Any]]) -> tuple[int, int, bool]:
    full_correct = 0
    guessed_correct = 0
    recent_miss = False
    if answers:
        last = answers[-1]
        recent_miss = not bool(int(last.get("is_correct") or 0))
    for answer in answers:
        if not int(answer.get("is_correct") or 0):
            continue
        if int(answer.get("guessed") or 0):
            guessed_correct += 1
        else:
            full_correct += 1
    return full_correct, guessed_correct, recent_miss


def build_revision_concepts(
    db: Database,
    user_id: str,
    now: datetime,
) -> RevisionConceptsResponse:
    cards = db.list_ready_cards_with_decks(user_id)
    weaknesses = {
        str(item["card_id"]): item for item in db.list_unresolved_weaknesses(user_id=user_id)
    }
    answers_by_card: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for answer in db.list_answers_for_cards([str(card["id"]) for card in cards]):
        answers_by_card[str(answer["card_id"])].append(answer)

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    deck_titles: dict[str, str] = {}
    for card in cards:
        deck_id = str(card["deck_id"])
        topic = normalize_topic(str(card.get("topic") or "General"))
        grouped[(deck_id, topic)].append(card)
        deck_titles[deck_id] = str(card.get("deck_title") or "Deck")

    decks_out: list[RevisionDeckOut] = []
    total_due = 0
    total_shaky = 0
    used_ids: dict[str, int] = {}

    decks_in_order: list[str] = []
    for deck_id, _topic in grouped:
        if deck_id not in decks_in_order:
            decks_in_order.append(deck_id)

    for deck_id in decks_in_order:
        concepts: list[RevisionConceptOut] = []
        for (group_deck, topic), group_cards in grouped.items():
            if group_deck != deck_id:
                continue
            concept = _concept_from_cards(
                deck_id=deck_id,
                topic=topic,
                cards=group_cards,
                answers_by_card=answers_by_card,
                weaknesses=weaknesses,
                now=now,
                used_ids=used_ids,
            )
            concepts.append(concept)
            if concept.due_now:
                total_due += 1
            if concept.tier == "shaky":
                total_shaky += 1
        concepts.sort(
            key=lambda item: (
                item.mastery_score,
                0 if item.due_now else 1,
                -item.miss_count,
                item.concept_name,
            )
        )
        average = int(round(sum(item.mastery_score for item in concepts) / len(concepts))) if concepts else 0
        due_count = sum(1 for item in concepts if item.due_now)
        decks_out.append(
            RevisionDeckOut(
                deck_id=deck_id,
                deck_title=deck_titles.get(deck_id, "Deck"),
                average_score=average,
                due_count=due_count,
                concepts=concepts,
            )
        )

    return RevisionConceptsResponse(
        total_due_count=total_due,
        total_shaky_count=total_shaky,
        decks=decks_out,
    )


def _concept_from_cards(
    *,
    deck_id: str,
    topic: str,
    cards: list[dict[str, Any]],
    answers_by_card: dict[str, list[dict[str, Any]]],
    weaknesses: dict[str, dict[str, Any]],
    now: datetime,
    used_ids: dict[str, int],
) -> RevisionConceptOut:
    attempts = 0
    miss_count = 0
    scores: list[int] = []
    due_now = False
    next_review: datetime | None = None
    is_new = True
    for card in cards:
        state = review_state_from_row(card)
        card_answers = answers_by_card.get(str(card["id"]), [])
        full_correct, guessed_correct, recent_miss = _answer_credit_counts(card_answers)
        unresolved = str(card["id"]) in weaknesses
        score = compute_mastery_score(
            attempts=state.attempts,
            full_correct=full_correct,
            guessed_correct=guessed_correct,
            stability_days=state.stability_days,
            last_reviewed_at=state.last_reviewed_at,
            now=now,
            unresolved_weakness=unresolved,
            recent_miss=recent_miss or unresolved,
        )
        scores.append(score)
        attempts += state.attempts
        miss_count += state.miss_count
        if state.attempts > 0:
            is_new = False
        if is_due(
            next_review_at=state.next_review_at,
            now=now,
            unresolved_weakness=unresolved,
            attempts=state.attempts,
        ):
            due_now = True
        candidate = state.next_review_at
        if candidate is not None and (next_review is None or candidate < next_review):
            next_review = candidate

    mastery = int(round(sum(scores) / len(scores))) if scores else 0
    if any(str(card["id"]) in weaknesses for card in cards) or (not is_new and mastery < 40 and miss_count > 0):
        mastery = min(mastery, 39)
    if is_new:
        mastery = 0
    slug = concept_slug(deck_id, topic)
    if slug in used_ids:
        used_ids[slug] += 1
        slug = f"{slug}-{used_ids[slug]}"
    else:
        used_ids[slug] = 1
    return RevisionConceptOut(
        concept_id=slug,
        concept_name=topic,
        summary=concept_summary(cards),
        mastery_score=mastery,
        tier=mastery_tier(mastery, is_new=is_new),
        is_new=is_new,
        due_now=due_now,
        miss_count=miss_count,
        attempts=attempts,
        next_review_at=next_review,
        card_ids=[str(card["id"]) for card in cards],
    )


def select_daily_mix_cards(
    db: Database,
    user_id: str,
    now: datetime,
    *,
    limit: int = DAILY_MIX_LIMIT,
    rng: random.Random | None = None,
) -> list[dict[str, Any]]:
    picker = rng or random.Random()
    cards = db.list_ready_cards(user_id=user_id)
    if not cards:
        return []
    weaknesses = {str(item["card_id"]) for item in db.list_unresolved_weaknesses(user_id=user_id)}
    answers_by_card: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for answer in db.list_answers_for_cards([str(card["id"]) for card in cards]):
        answers_by_card[str(answer["card_id"])].append(answer)

    scored: list[tuple[int, int, dict[str, Any]]] = []
    for card in cards:
        state = review_state_from_row(card)
        full_correct, guessed_correct, recent_miss = _answer_credit_counts(
            answers_by_card.get(str(card["id"]), [])
        )
        unresolved = str(card["id"]) in weaknesses
        due = is_due(
            next_review_at=state.next_review_at,
            now=now,
            unresolved_weakness=unresolved,
            attempts=state.attempts,
        )
        score = compute_mastery_score(
            attempts=state.attempts,
            full_correct=full_correct,
            guessed_correct=guessed_correct,
            stability_days=state.stability_days,
            last_reviewed_at=state.last_reviewed_at,
            now=now,
            unresolved_weakness=unresolved,
            recent_miss=recent_miss or unresolved,
        )
        if state.attempts <= 0:
            score = 0
        tier = 0 if due else 1
        scored.append((tier, score, card))

    due_cards = [item for item in scored if item[0] == 0]
    rest = [item for item in scored if item[0] == 1]
    due_cards.sort(key=lambda item: item[1])
    rest.sort(key=lambda item: item[1])

    def _shuffle_bands(items: list[tuple[int, int, dict[str, Any]]]) -> list[dict[str, Any]]:
        bands: dict[int, list[dict[str, Any]]] = defaultdict(list)
        order: list[int] = []
        for _tier, score, card in items:
            band = score // 10
            if band not in bands:
                order.append(band)
            bands[band].append(card)
        shuffled: list[dict[str, Any]] = []
        for band in order:
            group = list(bands[band])
            picker.shuffle(group)
            shuffled.extend(group)
        return shuffled

    ordered = _shuffle_bands(due_cards) + _shuffle_bands(rest)
    return ordered[: max(1, min(limit, len(ordered)))]
