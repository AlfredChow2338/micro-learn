from fastapi import APIRouter, Depends, Request

from app.auth import User, get_current_user
from app.clock import Clock, get_clock
from app.schemas import (
    AnswerRequest,
    AnswerResponse,
    CreateSessionRequest,
    GuessAnswerRequest,
    SessionCompleteResponse,
    SessionOut,
    WeaknessSessionRequest,
)
from app.services import (
    complete_session,
    create_session,
    create_weakness_session,
    grade_answer,
    mark_answer_guessed,
)

router = APIRouter(prefix="/v1", tags=["sessions"])


@router.post("/sessions", response_model=SessionOut)
def start_session(
    body: CreateSessionRequest,
    request: Request,
    user: User = Depends(get_current_user),
    clock: Clock = Depends(get_clock),
) -> SessionOut:
    return create_session(
        request.app.state.db,
        request.app.state.settings,
        body,
        user.id,
        now=clock.now(),
    )


@router.post("/sessions/weaknesses", response_model=SessionOut)
def start_weakness_session(
    request: Request,
    body: WeaknessSessionRequest | None = None,
    user: User = Depends(get_current_user),
) -> SessionOut:
    return create_weakness_session(request.app.state.db, body or WeaknessSessionRequest(), user.id)


@router.post("/sessions/{session_id}/answers", response_model=AnswerResponse)
def submit_answer(
    session_id: str,
    body: AnswerRequest,
    request: Request,
    user: User = Depends(get_current_user),
    clock: Clock = Depends(get_clock),
) -> AnswerResponse:
    return grade_answer(request.app.state.db, session_id, body, user.id, now=clock.now())


@router.patch("/sessions/{session_id}/answers/{card_id}/guess", response_model=AnswerResponse)
def mark_guessed_answer(
    session_id: str,
    card_id: str,
    request: Request,
    body: GuessAnswerRequest | None = None,
    user: User = Depends(get_current_user),
    clock: Clock = Depends(get_clock),
) -> AnswerResponse:
    return mark_answer_guessed(
        request.app.state.db,
        session_id,
        card_id,
        user.id,
        body=body or GuessAnswerRequest(),
        now=clock.now(),
    )


@router.post("/sessions/{session_id}/complete", response_model=SessionCompleteResponse)
def finish_session(
    session_id: str,
    request: Request,
    user: User = Depends(get_current_user),
) -> SessionCompleteResponse:
    return complete_session(request.app.state.db, session_id, user.id)
