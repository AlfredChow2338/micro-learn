from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field


DeckStatus = Literal["processing", "ready", "failed"]
SourceType = Literal["pdf", "txt", "png"]
CardType = Literal["mcq", "fill_blank", "concept_card"]
SelfRating = Literal["got_it", "review_again"]


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class DeckOut(BaseModel):
    id: str
    title: str
    source_filename: str
    source_type: SourceType
    status: DeckStatus
    card_count: int
    due_count: int
    created_at: datetime
    error_message: str | None = None


class DeckListResponse(BaseModel):
    decks: list[DeckOut]


class MCQCard(BaseModel):
    id: str
    type: Literal["mcq"] = "mcq"
    prompt: str
    options: list[str] = Field(min_length=4, max_length=4)


class FillBlankCard(BaseModel):
    id: str
    type: Literal["fill_blank"] = "fill_blank"
    prompt: str
    chips: list[str] = Field(min_length=4, max_length=4)


class ConceptCard(BaseModel):
    id: str
    type: Literal["concept_card"] = "concept_card"
    title: str
    explanation: str
    rule_of_thumb: str


ExerciseCard = Annotated[
    MCQCard | FillBlankCard | ConceptCard,
    Field(discriminator="type"),
]


class CreateSessionRequest(BaseModel):
    deck_id: str | None = None
    retry_missed_from_session_id: str | None = None
    card_count: int = Field(default=5, ge=1, le=20)


class SessionOut(BaseModel):
    session_id: str
    deck_title: str
    cards: list[ExerciseCard]


class AnswerRequest(BaseModel):
    card_id: str
    selected_option_index: int | None = Field(default=None, ge=0, le=3)
    filled_text: str | None = None
    self_rating: SelfRating | None = None


class AnswerResponse(BaseModel):
    is_correct: bool
    explanation: str
    correct_answer: str


class MissedItem(BaseModel):
    card_id: str
    prompt: str
    explanation: str


class SessionCompleteResponse(BaseModel):
    session_id: str
    total_cards: int
    correct_count: int
    elapsed_seconds: float
    missed_items: list[MissedItem]


class GeneratedMCQ(BaseModel):
    type: Literal["mcq"] = "mcq"
    prompt: str
    options: list[str] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)
    explanation: str


class GeneratedFillBlank(BaseModel):
    type: Literal["fill_blank"] = "fill_blank"
    prompt: str
    chips: list[str] = Field(min_length=4, max_length=4)
    correct_answer: str
    explanation: str


class GeneratedConcept(BaseModel):
    type: Literal["concept_card"] = "concept_card"
    title: str
    explanation: str
    rule_of_thumb: str


GeneratedCard = Annotated[
    GeneratedMCQ | GeneratedFillBlank | GeneratedConcept,
    Field(discriminator="type"),
]


class GeneratedExerciseSet(BaseModel):
    cards: list[GeneratedCard]
