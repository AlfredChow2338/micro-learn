from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request

from app.auth import User, get_current_user
from app.clock import Clock, get_clock
from app.habits import compute_habit_stats
from app.history import daily_goal_for_user
from app.schemas import StatsResponse

router = APIRouter(prefix="/v1", tags=["stats"])


@router.get("/stats", response_model=StatsResponse)
def get_stats(
    request: Request,
    tz_name: str | None = Query(default=None),
    tz_offset_minutes: int | None = Query(default=None),
    user: User = Depends(get_current_user),
    clock: Clock = Depends(get_clock),
) -> StatsResponse:
    db = request.app.state.db
    now: datetime = clock.now()
    stats = compute_habit_stats(
        db.list_completed_session_timestamps(user.id),
        due_count=db.count_due_cards(user.id, now=now),
        now=now,
        tz_name=tz_name,
        tz_offset_minutes=tz_offset_minutes,
        daily_goal=daily_goal_for_user(db, user.id),
    )
    return StatsResponse(
        current_streak=stats.current_streak,
        completed_today=stats.completed_today,
        daily_goal=stats.daily_goal,
        daily_goal_met=stats.daily_goal_met,
        due_count=stats.due_count,
    )
