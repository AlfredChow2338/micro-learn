from fastapi import APIRouter, Depends, Query, Request

from app.auth import User, get_current_user
from app.clock import Clock, get_clock
from app.history import (
    abandon_session,
    get_active_session,
    get_session_detail,
    list_session_history,
    sync_starter_session,
)
from app.schemas import (
    AbandonSessionResponse,
    ActiveSessionResponse,
    AnswerRequest,
    AnswerResponse,
    CompleteSessionRequest,
    CreateSessionRequest,
    GuessAnswerRequest,
    SessionCompleteResponse,
    SessionDetailResponse,
    SessionHistoryResponse,
    SessionOut,
    SessionStatus,
    StarterSessionSyncRequest,
    StarterSessionSyncResponse,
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


@router.get("/sessions", response_model=SessionHistoryResponse)
def list_sessions(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status: SessionStatus | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> SessionHistoryResponse:
    return list_session_history(
        request.app.state.db,
        user.id,
        limit=limit,
        offset=offset,
        status=status,
    )


@router.get("/sessions/active", response_model=ActiveSessionResponse)
def read_active_session(
    request: Request,
    user: User = Depends(get_current_user),
    clock: Clock = Depends(get_clock),
) -> ActiveSessionResponse:
    return get_active_session(request.app.state.db, user.id, now=clock.now())


@router.post("/sessions/starter/sync", response_model=StarterSessionSyncResponse)
def sync_starter(
    body: StarterSessionSyncRequest,
    request: Request,
    user: User = Depends(get_current_user),
) -> StarterSessionSyncResponse:
    return sync_starter_session(request.app.state.db, user.id, body)


@router.post("/sessions/weaknesses", response_model=SessionOut)
def start_weakness_session(
    request: Request,
    body: WeaknessSessionRequest | None = None,
    user: User = Depends(get_current_user),
) -> SessionOut:
    return create_weakness_session(request.app.state.db, body or WeaknessSessionRequest(), user.id)


@router.get("/sessions/{session_id}", response_model=SessionDetailResponse)
def read_session(
    session_id: str,
    request: Request,
    user: User = Depends(get_current_user),
) -> SessionDetailResponse:
    return get_session_detail(request.app.state.db, session_id, user.id)


@router.post("/sessions/{session_id}/abandon", response_model=AbandonSessionResponse)
def abandon(
    session_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    clock: Clock = Depends(get_clock),
) -> AbandonSessionResponse:
    payload = abandon_session(request.app.state.db, session_id, user.id, now=clock.now())
    return AbandonSessionResponse(session_id=payload["session_id"], status="abandoned")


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
    body: CompleteSessionRequest | None = None,
    user: User = Depends(get_current_user),
) -> SessionCompleteResponse:
    elapsed = body.elapsed_seconds if body is not None else None
    return complete_session(request.app.state.db, session_id, user.id, elapsed_seconds=elapsed)
