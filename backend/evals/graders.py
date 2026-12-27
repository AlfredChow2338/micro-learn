from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from app.schemas import GeneratedConcept, GeneratedExerciseSet, GeneratedFillBlank, GeneratedMCQ
from pydantic import ValidationError

BLANK_MARKERS = ("____", "___", "{{blank}}")
FILE_EXTENSIONS = (".pdf", ".txt", ".png")


@dataclass
class GradeIssue:
    card_index: int | None
    check: str
    message: str


@dataclass
class GradeReport:
    schema_valid: bool
    card_count: int
    issues: list[GradeIssue] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.schema_valid and not self.issues


def grade_exercise_set(payload: object) -> GradeReport:
    try:
        generated = GeneratedExerciseSet.model_validate(payload)
    except ValidationError as exc:
        return GradeReport(
            schema_valid=False,
            card_count=0,
            issues=[GradeIssue(None, "schema", str(exc))],
        )

    issues: list[GradeIssue] = []
    prompts: list[str] = []
    type_counts: Counter[str] = Counter()
    topics: list[str] = []

    issues.extend(_grade_title(generated.title))

    for index, card in enumerate(generated.cards):
        type_counts[card.type] += 1
        topics.append(card.topic.strip())
        issues.extend(_grade_topic(index, card.topic))
        if isinstance(card, GeneratedMCQ):
            prompts.append(card.prompt.strip())
            issues.extend(_grade_mcq(index, card))
        elif isinstance(card, GeneratedFillBlank):
            prompts.append(card.prompt.strip())
            issues.extend(_grade_fill_blank(index, card))
        else:
            prompts.append(card.title.strip())
            issues.extend(_grade_concept(index, card))

    issues.extend(_grade_mix(generated, type_counts))
    issues.extend(_grade_unique_prompts(prompts))
    issues.extend(_grade_topic_set(topics))
    return GradeReport(schema_valid=True, card_count=len(generated.cards), issues=issues)


def _grade_title(title: str) -> list[GradeIssue]:
    issues: list[GradeIssue] = []
    cleaned = title.strip()
    if not cleaned:
        issues.append(GradeIssue(None, "title", "Generated title must be non-empty"))
        return issues
    lowered = cleaned.lower()
    if any(ext in lowered for ext in FILE_EXTENSIONS):
        issues.append(GradeIssue(None, "title", "Generated title must not include a file extension"))
    words = cleaned.split()
    if len(words) > 8:
        issues.append(GradeIssue(None, "title", "Generated title must be concise"))
    if len(cleaned) > 72:
        issues.append(GradeIssue(None, "title", "Generated title must be concise"))
    return issues


def _grade_topic(index: int, topic: str) -> list[GradeIssue]:
    issues: list[GradeIssue] = []
    cleaned = topic.strip()
    if not cleaned:
        issues.append(GradeIssue(index, "topic", "Card topic must be non-empty"))
        return issues
    words = cleaned.split()
    if len(words) > 4:
        issues.append(GradeIssue(index, "topic", "Card topic must be 4 words or fewer"))
    lowered = cleaned.lower()
    if any(ext in lowered for ext in FILE_EXTENSIONS):
        issues.append(GradeIssue(index, "topic", "Card topic must not include a file extension"))
    return issues


def _grade_topic_set(topics: list[str]) -> list[GradeIssue]:
    distinct = {topic.lower() for topic in topics if topic}
    if topics and not (2 <= len(distinct) <= 4):
        return [GradeIssue(None, "topic", "Expected 2 to 4 distinct topic labels")]
    return []


def _grade_mcq(index: int, card: GeneratedMCQ) -> list[GradeIssue]:
    issues: list[GradeIssue] = []
    options = [option.strip() for option in card.options]
    if len(options) != 4:
        issues.append(GradeIssue(index, "mcq", "MCQ must have exactly 4 options"))
    if any(not option for option in options):
        issues.append(GradeIssue(index, "mcq", "MCQ options must be non-empty"))
    if len(set(options)) != len(options):
        issues.append(GradeIssue(index, "mcq", "MCQ options must be distinct"))
    if card.correct_index not in {0, 1, 2, 3}:
        issues.append(GradeIssue(index, "mcq", "correct_index must be in 0..3"))
    if len(card.prompt.strip()) == 0:
        issues.append(GradeIssue(index, "mcq", "MCQ stem must be non-empty"))
    if len(card.prompt) > 180:
        issues.append(GradeIssue(index, "mcq", "MCQ stem must be <= 180 characters"))
    if not card.explanation.strip():
        issues.append(GradeIssue(index, "mcq", "MCQ explanation must be non-empty"))
    return issues


def _grade_fill_blank(index: int, card: GeneratedFillBlank) -> list[GradeIssue]:
    issues: list[GradeIssue] = []
    if not any(marker in card.prompt for marker in BLANK_MARKERS):
        issues.append(GradeIssue(index, "fill_blank", "Fill-blank prompt must contain a blank placeholder"))
    chips = [chip.strip() for chip in card.chips]
    if len(chips) != 4:
        issues.append(GradeIssue(index, "fill_blank", "Fill-blank must have exactly 4 chips"))
    if any(not chip for chip in chips):
        issues.append(GradeIssue(index, "fill_blank", "Fill-blank chips must be non-empty"))
    if len({chip.lower() for chip in chips}) != len(chips):
        issues.append(GradeIssue(index, "fill_blank", "Fill-blank chips must be distinct"))
    if card.correct_answer.strip().lower() not in {chip.lower() for chip in chips}:
        issues.append(GradeIssue(index, "fill_blank", "Correct answer must be present in chips"))
    if not card.explanation.strip():
        issues.append(GradeIssue(index, "fill_blank", "Fill-blank explanation must be non-empty"))
    return issues


def _grade_concept(index: int, card: GeneratedConcept) -> list[GradeIssue]:
    issues: list[GradeIssue] = []
    if not card.title.strip():
        issues.append(GradeIssue(index, "concept_card", "Concept card title must be non-empty"))
    if not card.rule_of_thumb.strip():
        issues.append(GradeIssue(index, "concept_card", "Concept card takeaway must be non-empty"))
    words = card.explanation.split()
    if not words:
        issues.append(GradeIssue(index, "concept_card", "Concept explanation must be non-empty"))
    if len(words) > 60:
        issues.append(GradeIssue(index, "concept_card", "Concept explanation must be <= 60 words"))
    return issues


def _grade_mix(generated: GeneratedExerciseSet, type_counts: Counter[str]) -> list[GradeIssue]:
    issues: list[GradeIssue] = []
    if generated.cards and len(generated.cards) < 5:
        issues.append(GradeIssue(None, "mix", "Expected at least 5 cards"))
    for card_type in ("mcq", "fill_blank", "concept_card"):
        if type_counts[card_type] < 1:
            issues.append(GradeIssue(None, "mix", f"Missing card type: {card_type}"))
    if type_counts:
        spread = max(type_counts.values()) - min(type_counts[t] for t in ("mcq", "fill_blank", "concept_card"))
        if spread > 2:
            issues.append(GradeIssue(None, "mix", "Card types are not balanced"))
    return issues


def _grade_unique_prompts(prompts: list[str]) -> list[GradeIssue]:
    normalized = [prompt.lower() for prompt in prompts if prompt]
    if len(normalized) != len(set(normalized)):
        return [GradeIssue(None, "unique", "Generated prompts must be unique")]
    return []
