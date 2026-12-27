from fastapi import APIRouter, Depends, Query, Request

from app.auth import User, get_current_user
from app.schemas import WeaknessesResponse
from app.services import list_weaknesses

router = APIRouter(prefix="/v1", tags=["weaknesses"])


@router.get("/weaknesses", response_model=WeaknessesResponse)
def get_weaknesses(
    request: Request,
    deck_id: str | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> WeaknessesResponse:
    return list_weaknesses(request.app.state.db, user.id, deck_id=deck_id)
