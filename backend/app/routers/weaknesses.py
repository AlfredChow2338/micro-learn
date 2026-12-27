from fastapi import APIRouter, Query, Request

from app.schemas import WeaknessesResponse
from app.services import list_weaknesses

router = APIRouter(prefix="/v1", tags=["weaknesses"])


@router.get("/weaknesses", response_model=WeaknessesResponse)
def get_weaknesses(
    request: Request,
    deck_id: str | None = Query(default=None),
) -> WeaknessesResponse:
    return list_weaknesses(request.app.state.db, deck_id=deck_id)
