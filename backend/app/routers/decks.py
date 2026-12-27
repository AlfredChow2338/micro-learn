from typing import Any

from fastapi import APIRouter, Depends, Request

from app.auth import User, get_current_user
from app.schemas import DeckListResponse, DeckOut

router = APIRouter(prefix="/v1", tags=["decks"])


def public_deck(deck: dict[str, Any]) -> DeckOut:
    return DeckOut(
        id=deck["id"],
        title=deck["title"],
        source_filename=deck["source_filename"],
        source_type=deck["source_type"],
        status=deck["status"],
        card_count=deck["card_count"],
        due_count=deck["due_count"],
        created_at=deck["created_at"],
        error_message=deck.get("error_message"),
    )


@router.get("/decks", response_model=DeckListResponse)
def list_decks(request: Request, user: User = Depends(get_current_user)) -> DeckListResponse:
    decks = [public_deck(deck) for deck in request.app.state.db.list_decks(user.id)]
    return DeckListResponse(decks=decks)
