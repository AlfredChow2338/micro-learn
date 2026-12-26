from fastapi import APIRouter, Request

from app.schemas import (
    AnswerRequest,
    AnswerResponse,
    CreateSessionRequest,
    SessionCompleteResponse,
    SessionOut,
    WeaknessSessionRequest,
)
from app.services import complete_session, create_session, create_weakness_session, grade_answer

router = APIRouter(prefix="/v1", tags=["sessions"])


@router.post("/sessions", response_model=SessionOut)
def start_session(body: CreateSessionRequest, request: Request) -> SessionOut:
    return create_session(request.app.state.db, request.app.state.settings, body)


@router.post("/sessions/weaknesses", response_model=SessionOut)
def start_weakness_session(
    request: Request,
    body: WeaknessSessionRequest | None = None,
) -> SessionOut:
    return create_weakness_session(request.app.state.db, body or WeaknessSessionRequest())


@router.post("/sessions/{session_id}/answers", response_model=AnswerResponse)
def submit_answer(session_id: str, body: AnswerRequest, request: Request) -> AnswerResponse:
    return grade_answer(request.app.state.db, session_id, body)


@router.post("/sessions/{session_id}/complete", response_model=SessionCompleteResponse)
def finish_session(session_id: str, request: Request) -> SessionCompleteResponse:
    return complete_session(request.app.state.db, session_id)
