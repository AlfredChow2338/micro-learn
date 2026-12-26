from __future__ import annotations

import re
from pathlib import Path

FILE_EXTENSION_RE = re.compile(r"\.(pdf|txt|png|docx?|md)$", re.IGNORECASE)
EMBEDDED_EXTENSION_RE = re.compile(r"\.(pdf|txt|png)\b", re.IGNORECASE)
WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9&\-]*")
SMALL_WORDS = {"a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "vs", "by"}


def looks_like_filename(value: str) -> bool:
    cleaned = value.strip()
    if not cleaned:
        return False
    if FILE_EXTENSION_RE.search(cleaned) or EMBEDDED_EXTENSION_RE.search(cleaned):
        return True
    return "/" in cleaned or "\\" in cleaned


def strip_file_artifacts(value: str) -> str:
    cleaned = Path(value.strip()).name
    cleaned = FILE_EXTENSION_RE.sub("", cleaned)
    cleaned = EMBEDDED_EXTENSION_RE.sub("", cleaned)
    cleaned = cleaned.replace("_", " ").replace("-", " ")
    return re.sub(r"\s+", " ", cleaned).strip(" .")


def humanize_title(value: str) -> str:
    words = [word for word in re.split(r"\s+", value.strip()) if word]
    if not words:
        return "Study Notes"
    rendered: list[str] = []
    for index, word in enumerate(words):
        lower = word.lower()
        if index > 0 and lower in SMALL_WORDS:
            rendered.append(lower)
        elif word.isupper() and len(word) <= 4:
            rendered.append(word)
        else:
            rendered.append(word[:1].upper() + word[1:])
    return " ".join(rendered)


def _clip_words(value: str, max_words: int = 6) -> str:
    words = value.split()
    if len(words) > max_words:
        words = words[:max_words]
    return " ".join(words).strip(" ,;:")


def _pad_to_three_words(heading: str, text: str) -> str:
    words = heading.split()
    if len(words) >= 3:
        return heading
    seen = {word.lower() for word in words}
    for token in WORD_RE.findall(text):
        if token.lower() in seen or len(token) < 3:
            continue
        words.append(token)
        seen.add(token.lower())
        if len(words) >= 3:
            break
    return " ".join(words)


def summarize_title_from_text(text: str, hint: str = "") -> str:
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    heading = ""
    if lines:
        first = lines[0].rstrip(".:")
        first_words = first.split()
        if 2 <= len(first_words) <= 8 and not lines[0].endswith("."):
            heading = first
        elif first_words:
            heading = " ".join(WORD_RE.findall(lines[0])[:5])
    if not heading:
        heading = strip_file_artifacts(hint) if hint else ""
    if looks_like_filename(heading) or not heading.strip():
        heading = strip_file_artifacts(hint) if hint and not looks_like_filename(hint) else heading
        if looks_like_filename(heading) or not heading.strip():
            heading = "Study Notes"
    heading = EMBEDDED_EXTENSION_RE.sub("", heading)
    heading = re.sub(r"\s+", " ", heading).strip(" -_.")
    heading = _pad_to_three_words(heading, text)
    heading = _clip_words(heading, max_words=6)
    result = humanize_title(heading) or "Study Notes"
    if looks_like_filename(result):
        result = humanize_title(strip_file_artifacts(result)) or "Study Notes"
    return result


def sanitize_generated_title(title: str, text: str, hint: str = "") -> str:
    cleaned = re.sub(r"\s+", " ", title.strip())
    if not cleaned or looks_like_filename(cleaned):
        return summarize_title_from_text(text, hint)
    cleaned = EMBEDDED_EXTENSION_RE.sub("", cleaned).strip(" -_.")
    cleaned = _clip_words(cleaned, max_words=6)
    if not cleaned:
        return summarize_title_from_text(text, hint)
    return cleaned


def sanitize_topic(topic: str) -> str:
    cleaned = EMBEDDED_EXTENSION_RE.sub("", topic.strip())
    cleaned = cleaned.replace("_", " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -_.")
    words = cleaned.split()[:4]
    label = " ".join(words).strip()
    return label or "General"
