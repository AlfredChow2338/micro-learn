from fastapi import APIRouter, Depends, Request

from app.auth import User, get_current_user
from app.clock import Clock, get_clock
from app.history import preferences_out
from app.schemas import PreferencesOut, PreferencesUpdate

router = APIRouter(prefix="/v1", tags=["preferences"])


@router.get("/preferences", response_model=PreferencesOut)
def get_preferences(
    request: Request,
    user: User = Depends(get_current_user),
) -> PreferencesOut:
    row = request.app.state.db.get_preferences(user.id)
    return PreferencesOut.model_validate(preferences_out(row))


@router.put("/preferences", response_model=PreferencesOut)
def put_preferences(
    body: PreferencesUpdate,
    request: Request,
    user: User = Depends(get_current_user),
    clock: Clock = Depends(get_clock),
) -> PreferencesOut:
    stored = request.app.state.db.upsert_preferences(
        user.id,
        daily_goal_rounds=body.daily_goal_rounds,
        reminder_enabled=body.reminder_enabled,
        reminder_hour=body.reminder_hour,
        reminder_minute=body.reminder_minute,
        timezone=body.timezone.strip() or "UTC",
        now=clock.now(),
    )
    return PreferencesOut.model_validate(preferences_out(stored))
