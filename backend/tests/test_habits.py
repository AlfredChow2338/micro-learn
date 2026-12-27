from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.habits import compute_habit_stats, resolve_timezone


def test_resolve_timezone_prefers_valid_iana_name() -> None:
    tz = resolve_timezone("Asia/Shanghai", 0)
    instant = datetime(2026, 12, 26, 16, 30, tzinfo=UTC)
    assert instant.astimezone(tz).date().isoformat() == "2026-12-27"


def test_resolve_timezone_falls_back_to_offset_when_name_invalid() -> None:
    tz = resolve_timezone("Not/A_Zone", 480)
    instant = datetime(2026, 12, 26, 16, 30, tzinfo=UTC)
    assert instant.astimezone(tz).hour == 0
    assert instant.astimezone(tz).date().isoformat() == "2026-12-27"


def test_resolve_timezone_defaults_to_utc() -> None:
    tz = resolve_timezone(None, None)
    instant = datetime(2026, 12, 26, 16, 30, tzinfo=UTC)
    assert instant.astimezone(tz).tzinfo == UTC


def test_streak_counts_yesterday_before_today_session() -> None:
    now = datetime(2026, 3, 10, 1, 0, tzinfo=UTC)
    stats = compute_habit_stats(
        ["2026-03-08T12:00:00+00:00", "2026-03-09T12:00:00+00:00"],
        due_count=4,
        now=now,
        tz_name="UTC",
    )
    assert stats.current_streak == 2
    assert stats.completed_today == 0
    assert stats.daily_goal == 1
    assert stats.daily_goal_met is False
    assert stats.due_count == 4


def test_streak_resets_after_missed_day() -> None:
    now = datetime(2026, 3, 10, 12, 0, tzinfo=UTC)
    stats = compute_habit_stats(
        ["2026-03-07T12:00:00+00:00", "2026-03-08T12:00:00+00:00"],
        due_count=0,
        now=now,
        tz_name="UTC",
    )
    assert stats.current_streak == 0
    assert stats.completed_today == 0


def test_multi_day_streak_including_today() -> None:
    now = datetime(2026, 3, 10, 18, 0, tzinfo=UTC)
    stats = compute_habit_stats(
        [
            "2026-03-08T09:00:00+00:00",
            "2026-03-09T09:00:00+00:00",
            "2026-03-10T09:00:00+00:00",
            "2026-03-10T11:00:00+00:00",
        ],
        due_count=2,
        now=now,
        tz_name="UTC",
    )
    assert stats.current_streak == 3
    assert stats.completed_today == 2
    assert stats.daily_goal_met is True


def test_utc_plus_8_midnight_boundary() -> None:
    # 16:30 UTC on Dec 26 is 00:30 on Dec 27 in Asia/Shanghai.
    completed = ["2026-12-26T16:30:00+00:00"]
    just_after_midnight = datetime(2026, 12, 26, 16, 45, tzinfo=UTC)
    stats_today = compute_habit_stats(
        completed,
        due_count=1,
        now=just_after_midnight,
        tz_name="Asia/Shanghai",
    )
    assert stats_today.completed_today == 1
    assert stats_today.current_streak == 1
    assert stats_today.daily_goal_met is True

    before_midnight = datetime(2026, 12, 26, 15, 50, tzinfo=UTC)
    stats_previous = compute_habit_stats(
        ["2026-12-26T15:40:00+00:00"],
        due_count=1,
        now=before_midnight,
        tz_name="Asia/Shanghai",
    )
    assert stats_previous.completed_today == 1
    assert stats_previous.current_streak == 1

    next_local_morning = datetime(2026, 12, 27, 16, 30, tzinfo=UTC)
    stats_next_day = compute_habit_stats(
        completed,
        due_count=1,
        now=next_local_morning,
        tz_name="Asia/Shanghai",
    )
    # Local today is Dec 28 00:30; yesterday Dec 27 still keeps the streak alive.
    assert stats_next_day.completed_today == 0
    assert stats_next_day.current_streak == 1


def test_offset_fallback_matches_shanghai_midnight() -> None:
    now = datetime(2026, 12, 26, 16, 5, tzinfo=UTC)
    stats = compute_habit_stats(
        ["2026-12-26T16:01:00+00:00"],
        due_count=0,
        now=now,
        tz_name="bogus",
        tz_offset_minutes=480,
    )
    assert stats.completed_today == 1
    assert stats.current_streak == 1


def test_dst_spring_forward_uses_zoneinfo() -> None:
    # US DST started 2026-03-08. A session at 06:30 UTC is 01:30 EST on Mar 8,
    # and 07:30 UTC is 03:30 EDT the same local calendar day.
    now = datetime(2026, 3, 8, 16, 0, tzinfo=UTC)
    stats = compute_habit_stats(
        ["2026-03-08T06:30:00+00:00", "2026-03-08T07:30:00+00:00"],
        due_count=0,
        now=now,
        tz_name="America/New_York",
    )
    assert stats.completed_today == 2
    assert stats.current_streak == 1
    assert stats.daily_goal_met is True


def test_naive_completed_at_is_treated_as_utc() -> None:
    now = datetime(2026, 5, 1, 12, 0, tzinfo=UTC)
    stats = compute_habit_stats(
        ["2026-05-01T08:00:00"],
        due_count=0,
        now=now,
        tz_offset_minutes=0,
    )
    assert stats.completed_today == 1
    assert stats.current_streak == 1


def test_empty_history_has_zero_streak() -> None:
    stats = compute_habit_stats([], due_count=7, now=datetime(2026, 1, 2, tzinfo=UTC))
    assert stats.current_streak == 0
    assert stats.completed_today == 0
    assert stats.due_count == 7
    assert stats.daily_goal_met is False


def test_streak_does_not_use_wall_clock_when_now_injected() -> None:
    frozen = datetime(2026, 6, 1, 0, 30, tzinfo=UTC)
    stats = compute_habit_stats(
        ["2026-05-31T23:00:00+00:00"],
        due_count=0,
        now=frozen,
        tz_name="UTC",
    )
    later = frozen + timedelta(days=3)
    reset = compute_habit_stats(
        ["2026-05-31T23:00:00+00:00"],
        due_count=0,
        now=later,
        tz_name="UTC",
    )
    assert stats.current_streak == 1
    assert reset.current_streak == 0
