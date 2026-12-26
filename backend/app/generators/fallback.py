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

STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "if", "then", "of", "to", "in", "on",
    "for", "with", "as", "by", "at", "from", "is", "are", "was", "were", "be",
    "been", "being", "that", "this", "these", "those", "it", "its", "into",
    "than", "so", "such", "can", "may", "will", "not", "no", "do", "does",
}

BLANK = "____"


class FallbackExerciseGenerator:
    """Deterministic local generator used when LLM_API_KEY is unset."""

    def generate(self, text: str, title: str) -> GeneratedExerciseSet:
        sentences = _sentences(text)
        terms = _key_terms(text)
        if not sentences:
            sentences = [text.strip() or title]
        if len(terms) < 4:
            terms = _pad_terms(terms, title)

        cards: list[GeneratedMCQ | GeneratedFillBlank | GeneratedConcept] = []
        seed = int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:8], 16)

        for index, sentence in enumerate(sentences[:8]):
            kind = index % 3
            if kind == 0:
                cards.append(_mcq(sentence, sentences, terms, title, seed + index))
            elif kind == 1:
                cards.append(_fill_blank(sentence, terms, seed + index))
            else:
                cards.append(_concept(sentence, title, index))

        while len(cards) < 8:
            sentence = sentences[len(cards) % len(sentences)]
            kind = len(cards) % 3
            if kind == 0:
                cards.append(_mcq(sentence, sentences, terms, title, seed + len(cards)))
            elif kind == 1:
                cards.append(_fill_blank(sentence, terms, seed + len(cards)))
            else:
                cards.append(_concept(sentence, title, len(cards)))

        return GeneratedExerciseSet(cards=cards[:8])


def _sentences(text: str) -> list[str]:
    chunks = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    cleaned = [re.sub(r"\s+", " ", c).strip() for c in chunks]
    return [c for c in cleaned if len(c.split()) >= 4]


def _key_terms(text: str) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z\-]{3,}", text)
    counts = Counter(w.lower() for w in words if w.lower() not in STOPWORDS)
    ranked = [word for word, _ in counts.most_common(16)]
    # Preserve original casing from first occurrence.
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


def _pick(items: list[str], seed: int, count: int, exclude: set[str] | None = None) -> list[str]:
    exclude = {e.lower() for e in (exclude or set())}
    ordered = sorted(items, key=lambda item: hashlib.md5(f"{seed}:{item}".encode()).hexdigest())
    picked: list[str] = []
    for item in ordered:
        if item.lower() in exclude:
            continue
        picked.append(item)
        if len(picked) == count:
            break
    fillers = ["memory", "signal", "pattern", "review", "focus", "detail"]
    for filler in fillers:
        if len(picked) == count:
            break
        if filler.lower() not in exclude and filler.lower() not in {p.lower() for p in picked}:
            picked.append(filler)
    return picked[:count]


def _shorten(text: str, max_words: int) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text.strip()
    return " ".join(words[:max_words]).rstrip(".,;:") + "."


def _mcq(
    sentence: str,
    sentences: list[str],
    terms: list[str],
    title: str,
    seed: int,
) -> GeneratedMCQ:
    focus = next((t for t in terms if t.lower() in sentence.lower()), terms[0])
    prompt = f"Which statement best matches {title}?"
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
        if item not in options:
            options.append(item)
        if len(options) == 4:
            break
    while len(options) < 4:
        options.append(f"None of the notes describe option {len(options)}.")
    options = sorted(options, key=lambda item: hashlib.md5(f"{seed}:{item}".encode()).hexdigest())
    correct_index = options.index(correct)
    return GeneratedMCQ(
        prompt=_shorten(prompt, 16),
        options=options,
        correct_index=correct_index,
        explanation=_shorten(sentence, 24),
    )


def _fill_blank(sentence: str, terms: list[str], seed: int) -> GeneratedFillBlank:
    words = sentence.split()
    target = None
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
    chips = sorted(chips[:4], key=lambda item: hashlib.md5(f"{seed}:{item}".encode()).hexdigest())
    return GeneratedFillBlank(
        prompt=prompt,
        chips=chips[:4],
        correct_answer=target,
        explanation=_shorten(sentence, 24),
    )


def _concept(sentence: str, title: str, index: int) -> GeneratedConcept:
    explanation = _shorten(sentence, 60)
    heading = title if index == 2 else _shorten(sentence, 6).rstrip(".")
    return GeneratedConcept(
        title=heading[:48],
        explanation=explanation,
        rule_of_thumb=_shorten(f"Remember: {sentence}", 18),
    )
