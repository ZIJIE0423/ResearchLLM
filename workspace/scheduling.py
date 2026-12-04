"""Timezone-aware deterministic schedule calculations (no browser dependency)."""
from __future__ import annotations

import calendar
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


def as_utc(value: datetime | None) -> datetime:
    value = value or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def next_run(schedule: dict, after: datetime | None = None) -> datetime:
    """Return the first matching instant strictly after ``after`` (UTC)."""
    after = as_utc(after)
    zone = ZoneInfo(schedule["timezone"])
    local_after = after.astimezone(zone)
    hour, minute = (int(part) for part in schedule["time"].split(":"))
    at = time(hour, minute)
    frequency = schedule["frequency"]
    if frequency == "daily":
        candidate_date = local_after.date()
        candidate = datetime.combine(candidate_date, at, zone)
        if candidate <= local_after:
            candidate = datetime.combine(candidate_date + timedelta(days=1), at, zone)
    elif frequency == "weekly":
        days = (int(schedule["weekday"]) - local_after.weekday()) % 7
        candidate_date = local_after.date() + timedelta(days=days)
        candidate = datetime.combine(candidate_date, at, zone)
        if candidate <= local_after:
            candidate = datetime.combine(candidate_date + timedelta(days=7), at, zone)
    elif frequency == "monthly":
        year, month = local_after.year, local_after.month
        requested_day = int(schedule["day_of_month"])
        while True:
            day = min(requested_day, calendar.monthrange(year, month)[1])
            candidate = datetime.combine(date(year, month, day), at, zone)
            if candidate > local_after:
                break
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    elif frequency == "custom":
        interval = int(schedule["interval_days"])
        anchor = date.fromisoformat(schedule["start_date"]) if schedule.get("start_date") else local_after.date()
        candidate = datetime.combine(anchor, at, zone)
        if candidate <= local_after:
            elapsed_days = (local_after.date() - anchor).days
            steps = max(0, elapsed_days // interval)
            candidate = datetime.combine(anchor + timedelta(days=steps * interval), at, zone)
            while candidate <= local_after:
                candidate += timedelta(days=interval)
    else:
        raise ValueError("Unknown schedule frequency")
    if schedule.get("start_date"):
        first = datetime.combine(date.fromisoformat(schedule["start_date"]), at, zone)
        while candidate < first:
            if frequency == "daily":
                candidate = first
            elif frequency == "weekly":
                candidate += timedelta(days=7)
            elif frequency == "monthly":
                year, month = (candidate.year + 1, 1) if candidate.month == 12 else (candidate.year, candidate.month + 1)
                day = min(int(schedule["day_of_month"]), calendar.monthrange(year, month)[1])
                candidate = datetime.combine(date(year, month, day), at, zone)
            else:
                break
    return candidate.astimezone(timezone.utc)


def public_schedule(row: dict) -> dict:
    import json
    return {
        "schedule_id": row["schedule_id"], "name": row["name"], "config": json.loads(row["config_json"]),
        "frequency": row["frequency"], "time": row["time"], "timezone": row["timezone"],
        "interval_days": row["interval_days"], "weekday": row["weekday"], "day_of_month": row["day_of_month"],
        "start_date": row["start_date"], "enabled": bool(row["enabled"]), "last_run": row["last_run"],
        "next_run": row["next_run"], "created_at": row["created_at"], "updated_at": row["updated_at"],
        "error": row.get("last_error"), "last_error_at": row.get("last_error_at"),
    }
