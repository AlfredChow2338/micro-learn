from __future__ import annotations

import hashlib
import re
from collections import Counter

from app.schemas import (
    GeneratedConcept,
    GeneratedExerciseSet,
    GeneratedFillBlank,
    GeneratedMCQ,
)
from app.titles import sanitize_topic, summarize_title_from_text

STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "if", "then", "of", "to", "in", "on",
    "for", "with", "as", "by", "at", "from", "is", "are", "was", "were", "be",
    "been", "being", "that", "this", "these", "those", "it", "its", "into",
    "than", "so", "such", "can", "may", "will", "not", "no", "do", "does",
}

BLANK = "____"
PROMPT_VERSION = "fallback-v2"
GeneratedCard = GeneratedMCQ | GeneratedFillBlank | GeneratedConcept


class FallbackExerciseGenerator:
    """Deterministic local generator used when LLM_API_KEY is unset."""

    provider = "fallback"
    model = "local-fallback"
    prompt_version = PROMPT_VERSION

    def generate(self, text: str, title: str, *, source_type: str = "txt") -> GeneratedExerciseSet:
        del source_type
        sentences = _sentences(text)
        terms = _key_terms(text)
        deck_title = summarize_title_from_text(text, title)
        if not sentences:
            sentences = [text.strip() or deck_title]
        if len(terms) < 4:
            terms = _pad_terms(terms, deck_title)
        topics = _topic_labels(terms, text)

        cards: list[GeneratedCard] = []
        used_prompts: set[str] = set()
        seed = int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:8], 16)

        for index in range(8):
            sentence = sentences[index % len(sentences)]
            topic = _topic_for_sentence(sentence, terms, topics)
            kind = index % 3
            if kind == 0:
                card: GeneratedCard = _mcq(sentence, sentences, terms, deck_title, seed + index, index, topic)
            elif kind == 1:
                card = _fill_blank(sentence, terms, seed + index, index, topic)
            else:
                card = _concept(sentence, deck_title, index, topic)
            cards.append(_ensure_unique(card, used_prompts, index))

        cards = _ensure_topic_spread(cards, topics)
        return GeneratedExerciseSet(title=deck_title, cards=cards)


def _sentences(text: str) -> list[str]:
    chunks = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    cleaned = [re.sub(r"\s+", " ", c).strip() for c in chunks]
    return [c for c in cleaned if len(c.split()) >= 4]


def _key_terms(text: str) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z\-]{3,}", text)
    counts = Counter(w.lower() for w in words if w.lower() not in STOPWORDS)
    ranked = [word for word, _ in counts.most_common(16)]
    original: dict[str, str] = {}
    for word in words:
        original.setdefault(word.lower(), word)
    return [original[w] for w in ranked]


def _pad_terms(terms: list[str], title: str) -> list[str]:
    extras = [w for w in re.findall(r"[A-Za-z]{3,}", title) if w.lower() not in STOPWORDS]
    pool = terms + extras + ["concept", "process", "system", "method", "result", "factor"]
    unique: list[str] = []
    for item in pool:
        if item.lower() not in {u.lower() for u in unique}:
            unique.append(item)
        if len(unique) >= 8:
            break
    return unique


def _topic_labels(terms: list[str], text: str) -> list[str]:
    labels: list[str] = []
    for term in terms:
        cleaned = term.replace("-", " ").strip()
        words = cleaned.split()
        if len(words) == 1:
            partner = _nearby_partner(cleaned, text)
            label = f"{cleaned.title()} {partner}".strip()
        else:
            label = " ".join(word.title() for word in words[:4])
        label = sanitize_topic(label)
        if label.lower() not in {item.lower() for item in labels}:
            labels.append(label)
        if len(labels) == 4:
            break
    while len(labels) < 2:
        filler = "Core Concepts" if not labels else "Key Ideas"
        if filler.lower() not in {item.lower() for item in labels}:
            labels.append(filler)
        else:
            break
    return labels[:4]


def _nearby_partner(term: str, text: str) -> str:
    pattern = re.compile(rf"\b{re.escape(term)}\b\s+([A-Za-z][A-Za-z\-]{{3,}})", re.IGNORECASE)
    match = pattern.search(text)
    if match and match.group(1).lower() not in STOPWORDS:
        return match.group(1).title()
    return "Concepts"


def _ensure_topic_spread(cards: list[GeneratedCard], topics: list[str]) -> list[GeneratedCard]:
    if len(topics) < 2 or not cards:
        return cards
    distinct = {card.topic for card in cards}
    if len(distinct) >= 2:
        return cards
    updated: list[GeneratedCard] = []
    for index, card in enumerate(cards):
        topic = topics[index % min(len(topics), 4)]
        updated.append(card.model_copy(update={"topic": topic}))
    return updated


def _topic_for_sentence(sentence: str, terms: list[str], topics: list[str]) -> str:
    lowered = sentence.lower()
    for term, topic in zip(terms, topics, strict=False):
        if term.lower() in lowered:
            return topic
    return topics[0] if topics else "General"


def _pick(items: list[str], seed: int, count: int, exclude: set[str] | None = None) -> list[str]:
    blocked = {e.lower() for e in (exclude or set())}
    ordered = sorted(
        items,
        key=lambda item: hashlib.md5(f"{seed}:{item}".encode(), usedforsecurity=False).hexdigest(),
    )
    picked: list[str] = []
    for item in ordered:
        if item.lower() in blocked:
            continue
        picked.append(item)
        if len(picked) == count:
            break
    fillers = ["memory", "signal", "pattern", "review", "focus", "detail", "vector", "layer"]
    for filler in fillers:
        if len(picked) == count:
            break
        if filler.lower() not in blocked and filler.lower() not in {p.lower() for p in picked}:
            picked.append(filler)
    return picked[:count]


def _shorten(text: str, max_words: int) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text.strip()
    return " ".join(words[:max_words]).rstrip(".,;:") + "."


def _clip(text: str, max_chars: int) -> str:
    cleaned = text.strip()
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 1].rstrip() + "."


def _card_prompt(card: GeneratedCard) -> str:
    if isinstance(card, GeneratedConcept):
        return card.title
    return card.prompt


def _ensure_unique(card: GeneratedCard, used: set[str], index: int) -> GeneratedCard:
    prompt = _card_prompt(card)
    if prompt not in used:
        used.add(prompt)
        return card
    suffix = f" ({index + 1})"
    updated: GeneratedCard
    if isinstance(card, GeneratedMCQ):
        updated = card.model_copy(update={"prompt": _clip(card.prompt + suffix, 180)})
    elif isinstance(card, GeneratedFillBlank):
        updated = card.model_copy(update={"prompt": card.prompt + suffix})
    else:
        updated = card.model_copy(update={"title": (card.title + suffix)[:48]})
    used.add(_card_prompt(updated))
    return updated


def _mcq(
    sentence: str,
    sentences: list[str],
    terms: list[str],
    title: str,
    seed: int,
    index: int,
    topic: str,
) -> GeneratedMCQ:
    focus = next((t for t in terms if t.lower() in sentence.lower()), terms[0])
    prompt = _clip(f"Which statement about {focus} is correct?", 180)
    correct = _shorten(sentence, 18)
    distractors: list[str] = []
    for other in sentences:
        candidate = _shorten(other, 18)
        if candidate != correct and candidate not in distractors:
            distractors.append(candidate)
        if len(distractors) == 3:
            break
    while len(distractors) < 3:
        fake_term = _pick(terms, seed + len(distractors), 1, exclude={focus})[0]
        distractors.append(f"{fake_term.capitalize()} is unrelated to {title}.")
    options = [correct]
    for item in distractors:
        if item and item not in options:
            options.append(item)
        if len(options) == 4:
            break
    filler_n = 1
    while len(options) < 4:
        candidate = f"None of the notes describe option {index + filler_n}."
        if candidate not in options:
            options.append(candidate)
        filler_n += 1
    options = sorted(
        options,
        key=lambda item: hashlib.md5(f"{seed}:{item}".encode(), usedforsecurity=False).hexdigest(),
    )
    correct_index = options.index(correct)
    explanation = _shorten(sentence, 24) or sentence
    return GeneratedMCQ(
        prompt=prompt,
        options=options,
        correct_index=correct_index,
        explanation=explanation,
        topic=topic,
    )


def _fill_blank(sentence: str, terms: list[str], seed: int, index: int, topic: str) -> GeneratedFillBlank:
    words = sentence.split()
    target: str | None = None
    for term in terms:
        for word in words:
            stripped = re.sub(r"[^A-Za-z\-]", "", word)
            if stripped.lower() == term.lower():
                target = stripped
                break
        if target:
            break
    if target is None:
        candidates = [re.sub(r"[^A-Za-z\-]", "", w) for w in words]
        candidates = [c for c in candidates if len(c) >= 4 and c.lower() not in STOPWORDS]
        target = candidates[0] if candidates else (terms[0] if terms else "concept")

    prompt = re.sub(rf"\b{re.escape(target)}\b", BLANK, sentence, count=1, flags=re.IGNORECASE)
    if BLANK not in prompt:
        prompt = f"{BLANK} — {sentence}"
    distractors = _pick(terms, seed, 3, exclude={target})
    chips = [target]
    for item in distractors:
        if item.lower() not in {c.lower() for c in chips}:
            chips.append(item)
    extra = 1
    while len(chips) < 4:
        filler = f"choice{index}{extra}"
        if filler.lower() not in {c.lower() for c in chips}:
            chips.append(filler)
        extra += 1
    chips = sorted(
        chips[:4],
        key=lambda item: hashlib.md5(f"{seed}:{item}".encode(), usedforsecurity=False).hexdigest(),
    )
    return GeneratedFillBlank(
        prompt=prompt,
        chips=chips[:4],
        correct_answer=target,
        explanation=_shorten(sentence, 24) or sentence,
        topic=topic,
    )


def _concept(sentence: str, title: str, index: int, topic: str) -> GeneratedConcept:
    explanation = _shorten(sentence, 60) or sentence
    heading = title if index == 2 else _shorten(sentence, 6).rstrip(".")
    return GeneratedConcept(
        title=heading[:48] or title[:48] or "Concept",
        explanation=explanation,
        rule_of_thumb=_shorten(f"Remember: {sentence}", 18) or "Review this rule.",
        topic=topic,
    )
