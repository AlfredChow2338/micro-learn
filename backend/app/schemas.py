from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

DeckStatus = Literal["processing", "ready", "failed"]
SourceType = Literal["pdf", "txt", "png"]
CardType = Literal["mcq", "fill_blank", "concept_card"]
SelfRating = Literal["got_it", "review_again"]
AuthProvider = Literal["apple", "google", "guest"]
SessionMode = Literal["daily_mix"]
SessionStatus = Literal["in_progress", "completed", "abandoned"]
MasteryTier = Literal["shaky", "building", "strong"]


class AnalyticsEventName(StrEnum):
    SESSION_STARTED = "session_started"
    SESSION_COMPLETED = "session_completed"
    SESSION_ABANDONED = "session_abandoned"
    SUMMARY_CTA_TAPPED = "summary_cta_tapped"
    UPLOAD_SUCCEEDED = "upload_succeeded"
    UPLOAD_FAILED = "upload_failed"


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
    is_starter: bool = False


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
    topic: str | None = None
    mode: SessionMode | None = None


class SessionOut(BaseModel):
    session_id: str
    deck_title: str
    cards: list[ExerciseCard]


class AnswerRequest(BaseModel):
    card_id: str
    selected_option_index: int | None = Field(default=None, ge=0, le=3)
    filled_text: str | None = None
    self_rating: SelfRating | None = None
    guessed: bool = False
    elapsed_seconds: int | None = Field(default=None, ge=0)


class CompleteSessionRequest(BaseModel):
    elapsed_seconds: int | None = Field(default=None, ge=0)


class GuessAnswerRequest(BaseModel):
    guessed: bool = True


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


class StatsResponse(BaseModel):
    current_streak: int
    completed_today: int
    daily_goal: int
    daily_goal_met: bool
    due_count: int


class RevisionConceptOut(BaseModel):
    concept_id: str
    concept_name: str
    summary: str
    mastery_score: int = Field(ge=0, le=100)
    tier: MasteryTier
    is_new: bool
    due_now: bool
    miss_count: int
    attempts: int
    next_review_at: datetime | None = None
    card_ids: list[str]


class RevisionDeckOut(BaseModel):
    deck_id: str
    deck_title: str
    average_score: int = Field(ge=0, le=100)
    due_count: int
    concepts: list[RevisionConceptOut]


class RevisionConceptsResponse(BaseModel):
    total_due_count: int
    total_shaky_count: int
    decks: list[RevisionDeckOut]


class AnalyticsEventIn(BaseModel):
    event_id: str = Field(min_length=1, max_length=64)
    event_name: AnalyticsEventName
    session_id: str | None = Field(default=None, max_length=64)
    properties: dict[str, Any] = Field(default_factory=dict)
    client_ts: datetime | None = None

    @field_validator("event_id")
    @classmethod
    def validate_event_id(cls, value: str) -> str:
        trimmed = value.strip()
        try:
            return str(UUID(trimmed))
        except ValueError as exc:
            raise ValueError("event_id must be a UUID string") from exc

    @field_validator("properties")
    @classmethod
    def validate_properties(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(value) > 32:
            raise ValueError("properties may contain at most 32 keys")
        return value


class AnalyticsEventBatch(BaseModel):
    events: list[AnalyticsEventIn] = Field(min_length=1, max_length=50)


class AnalyticsEventsRequest(BaseModel):
    event_id: str | None = None
    event_name: AnalyticsEventName | None = None
    session_id: str | None = Field(default=None, max_length=64)
    properties: dict[str, Any] | None = None
    client_ts: datetime | None = None
    events: list[AnalyticsEventIn] | None = Field(default=None, max_length=50)

    @model_validator(mode="after")
    def validate_single_or_batch(self) -> AnalyticsEventsRequest:
        if self.events is not None:
            if not self.events:
                raise ValueError("events must not be empty")
            if self.event_id is not None or self.event_name is not None:
                raise ValueError("Send either a single event or an events batch, not both")
            return self
        if self.event_id is None or self.event_name is None:
            raise ValueError("event_id and event_name are required")
        AnalyticsEventIn(
            event_id=self.event_id,
            event_name=self.event_name,
            session_id=self.session_id,
            properties=self.properties or {},
            client_ts=self.client_ts,
        )
        return self

    def resolved_events(self) -> list[AnalyticsEventIn]:
        if self.events is not None:
            return self.events
        assert self.event_id is not None
        assert self.event_name is not None
        return [
            AnalyticsEventIn(
                event_id=self.event_id,
                event_name=self.event_name,
                session_id=self.session_id,
                properties=self.properties or {},
                client_ts=self.client_ts,
            )
        ]


class AnalyticsEventsResponse(BaseModel):
    accepted: int
    duplicates: int = 0


class HistoryTopicBreakdownItem(BaseModel):
    topic: str
    correct: int
    total: int


class SessionHistoryItem(BaseModel):
    session_id: str
    deck_id: str | None = None
    deck_title: str
    mode: str
    status: SessionStatus
    started_at: datetime
    completed_at: datetime | None = None
    correct_count: int
    answered_count: int
    total_cards: int
    accuracy_pct: int
    elapsed_seconds: int
    topic_breakdown: list[HistoryTopicBreakdownItem] = Field(default_factory=list)


class SessionHistoryResponse(BaseModel):
    sessions: list[SessionHistoryItem]
    total: int
    limit: int
    offset: int


class SessionReviewItem(BaseModel):
    card_id: str
    card_type: CardType
    topic: str
    prompt: str
    options: list[str] = Field(default_factory=list)
    submitted_answer: str | None = None
    correct_answer: str
    explanation: str
    is_correct: bool | None = None
    guessed: bool = False
    answered_at: datetime | None = None


class SessionDetailResponse(SessionHistoryItem):
    items: list[SessionReviewItem] = Field(default_factory=list)


class ActiveSessionAnswer(BaseModel):
    card_id: str
    is_correct: bool
    explanation: str
    correct_answer: str
    guessed: bool = False
    submitted_answer: str = ""
    answered_at: datetime | None = None


class ActiveSessionOut(BaseModel):
    session_id: str
    deck_id: str | None = None
    deck_title: str
    mode: str
    status: SessionStatus
    started_at: datetime
    cards: list[ExerciseCard]
    answers: list[ActiveSessionAnswer] = Field(default_factory=list)
    answered_count: int
    total_cards: int
    elapsed_seconds: int


class ActiveSessionResponse(BaseModel):
    session: ActiveSessionOut | None = None


class AbandonSessionResponse(BaseModel):
    session_id: str
    status: Literal["abandoned"] = "abandoned"


class PreferencesOut(BaseModel):
    daily_goal_rounds: int = Field(default=1, ge=1, le=20)
    reminder_enabled: bool = False
    reminder_hour: int = Field(default=8, ge=0, le=23)
    reminder_minute: int = Field(default=30, ge=0, le=59)
    timezone: str = "UTC"
    updated_at: datetime | None = None


class PreferencesUpdate(BaseModel):
    daily_goal_rounds: int = Field(default=1, ge=1, le=20)
    reminder_enabled: bool = False
    reminder_hour: int = Field(default=8, ge=0, le=23)
    reminder_minute: int = Field(default=30, ge=0, le=59)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)


class StarterSyncCard(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    type: CardType
    topic: str = "General"
    prompt: str | None = None
    options: list[str] | None = None
    chips: list[str] | None = None
    title: str | None = None
    explanation: str = ""
    rule_of_thumb: str | None = None
    correct_index: int | None = Field(default=None, ge=0, le=3)
    correct_answer: str | None = None


class StarterSyncAnswer(BaseModel):
    card_id: str
    selected_option_index: int | None = Field(default=None, ge=0, le=3)
    filled_text: str | None = None
    self_rating: SelfRating | None = None
    guessed: bool = False
    is_correct: bool
    submitted_answer: str = ""
    answered_at: datetime | None = None


class StarterSessionSyncRequest(BaseModel):
    client_session_id: UUID
    deck_title: str = "Why 60-Second Active Recall Works"
    cards: list[StarterSyncCard] = Field(min_length=1, max_length=20)
    answers: list[StarterSyncAnswer] = Field(default_factory=list)
    elapsed_seconds: int = Field(default=0, ge=0)
    started_at: datetime | None = None
    completed_at: datetime


class StarterSessionSyncResponse(BaseModel):
    session_id: str
    client_session_id: str
    created: bool
    deck_id: str
    status: Literal["completed"] = "completed"
