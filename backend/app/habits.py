from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_DAILY_GOAL = 1
MIN_TZ_OFFSET_MINUTES = -14 * 60
MAX_TZ_OFFSET_MINUTES = 14 * 60


@dataclass(frozen=True)
class HabitStats:
    current_streak: int
    completed_today: int
    daily_goal: int
    daily_goal_met: bool
    due_count: int


def resolve_timezone(tz_name: str | None, tz_offset_minutes: int | None) -> tzinfo:
    name = (tz_name or "").strip()
    if name:
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            pass
    if tz_offset_minutes is not None:
        clamped = max(MIN_TZ_OFFSET_MINUTES, min(MAX_TZ_OFFSET_MINUTES, int(tz_offset_minutes)))
        return timezone(timedelta(minutes=clamped))
    return UTC


def parse_utc_datetime(value: str | datetime) -> datetime:
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def local_date(instant: datetime, tz: tzinfo) -> date:
    aware = instant if instant.tzinfo is not None else instant.replace(tzinfo=UTC)
    return aware.astimezone(tz).date()


def compute_current_streak(active_days: set[date], today: date) -> int:
    if today in active_days:
        cursor = today
    elif (today - timedelta(days=1)) in active_days:
        cursor = today - timedelta(days=1)
    else:
        return 0
    streak = 0
    while cursor in active_days:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def compute_habit_stats(
    completed_at: Sequence[str | datetime],
    *,
    due_count: int,
    now: datetime | None = None,
    tz_name: str | None = None,
    tz_offset_minutes: int | None = None,
    daily_goal: int = DEFAULT_DAILY_GOAL,
) -> HabitStats:
    instant = now if now is not None else datetime.now(UTC)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=UTC)
    tz = resolve_timezone(tz_name, tz_offset_minutes)
    today = local_date(instant, tz)
    completed_local_dates = [local_date(parse_utc_datetime(value), tz) for value in completed_at]
    active_days = set(completed_local_dates)
    completed_today = sum(1 for day in completed_local_dates if day == today)
    goal = daily_goal if daily_goal > 0 else DEFAULT_DAILY_GOAL
    return HabitStats(
        current_streak=compute_current_streak(active_days, today),
        completed_today=completed_today,
        daily_goal=goal,
        daily_goal_met=completed_today >= goal,
        due_count=max(0, due_count),
    )
