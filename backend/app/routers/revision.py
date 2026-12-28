from fastapi import APIRouter, Depends, Request

from app.auth import User, get_current_user
from app.clock import Clock, get_clock
from app.revision import build_revision_concepts
from app.schemas import RevisionConceptsResponse

router = APIRouter(prefix="/v1", tags=["revision"])


@router.get("/revision/concepts", response_model=RevisionConceptsResponse)
def get_revision_concepts(
    request: Request,
    user: User = Depends(get_current_user),
    clock: Clock = Depends(get_clock),
) -> RevisionConceptsResponse:
    return build_revision_concepts(request.app.state.db, user.id, clock.now())
