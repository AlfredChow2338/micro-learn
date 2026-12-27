from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

DeckStatus = Literal["processing", "ready", "failed"]
SourceType = Literal["pdf", "txt", "png"]
CardType = Literal["mcq", "fill_blank", "concept_card"]
SelfRating = Literal["got_it", "review_again"]
AuthProvider = Literal["apple", "google", "guest"]


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class UserOut(BaseModel):
    id: str
    provider: AuthProvider
    email: str | None = None
    display_name: str | None = None


class AuthResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserOut
    guest_linked: bool = False
    linked_decks_count: int = 0


class MeResponse(BaseModel):
    user: UserOut


class AppleAuthRequest(BaseModel):
    identity_token: str = Field(min_length=1)
    full_name: str | None = None
    email: str | None = None
    guest_token: str | None = None


class GoogleAuthRequest(BaseModel):
    id_token: str = Field(min_length=1)
    guest_token: str | None = None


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
    topic: str = "General"


class FillBlankCard(BaseModel):
    id: str
    type: Literal["fill_blank"] = "fill_blank"
    prompt: str
    chips: list[str] = Field(min_length=4, max_length=4)
    topic: str = "General"


class ConceptCard(BaseModel):
    id: str
    type: Literal["concept_card"] = "concept_card"
    title: str
    explanation: str
    rule_of_thumb: str
    topic: str = "General"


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


class MissedCardItem(BaseModel):
    card_id: str
    card_type: CardType
    prompt: str
    your_answer: str
    correct_answer: str
    explanation: str
    rule_of_thumb: str | None = None
    topic: str = "General"


class TopicBreakdownItem(BaseModel):
    topic: str
    correct: int
    total: int
    accuracy_pct: int
    is_weak: bool


class SessionCompleteResponse(BaseModel):
    session_id: str
    total_cards: int
    correct_count: int
    elapsed_seconds: float
    missed_items: list[MissedItem]
    missed_cards: list[MissedCardItem] = Field(default_factory=list)
    topic_breakdown: list[TopicBreakdownItem] = Field(default_factory=list)


class WeaknessItem(BaseModel):
    card_id: str
    deck_id: str
    deck_title: str
    card_type: CardType
    prompt: str
    your_last_answer: str
    correct_answer: str
    explanation: str
    rule_of_thumb: str | None = None
    miss_count: int
    last_missed_at: datetime
    topic: str = "General"


class WeakTopicSummary(BaseModel):
    topic: str
    weak_card_count: int
    total_misses: int


class WeaknessesResponse(BaseModel):
    weaknesses: list[WeaknessItem]
    total_count: int
    weak_topics: list[WeakTopicSummary] = Field(default_factory=list)


class WeaknessSessionRequest(BaseModel):
    deck_id: str | None = None
    max_cards: int = Field(default=8, ge=1, le=20)
    topic: str | None = None


class GeneratedMCQ(BaseModel):
    type: Literal["mcq"] = "mcq"
    prompt: str
    options: list[str] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)
    explanation: str
    topic: str = Field(min_length=1)


class GeneratedFillBlank(BaseModel):
    type: Literal["fill_blank"] = "fill_blank"
    prompt: str
    chips: list[str] = Field(min_length=4, max_length=4)
    correct_answer: str
    explanation: str
    topic: str = Field(min_length=1)


class GeneratedConcept(BaseModel):
    type: Literal["concept_card"] = "concept_card"
    title: str
    explanation: str
    rule_of_thumb: str
    topic: str = Field(min_length=1)


GeneratedCard = Annotated[
    GeneratedMCQ | GeneratedFillBlank | GeneratedConcept,
    Field(discriminator="type"),
]


class GeneratedExerciseSet(BaseModel):
    title: str = Field(min_length=1)
    cards: list[GeneratedCard]
