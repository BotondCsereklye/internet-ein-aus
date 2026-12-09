from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.enums import InternetState
from app.models import ScheduleRule

WEEKDAY_LABELS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
SCHEDULE_DESCRIPTION_MAX_LENGTH = 255


def normalize_schedule_description(description: str) -> str:
    cleaned = description.strip()
    if len(cleaned) > SCHEDULE_DESCRIPTION_MAX_LENGTH:
        raise ValueError(
            f"Die Beschreibung darf höchstens {SCHEDULE_DESCRIPTION_MAX_LENGTH} Zeichen enthalten."
        )
    return cleaned


def active_rule_for_time(rules: list[ScheduleRule], when: datetime) -> ScheduleRule | None:
    current_weekday = when.weekday()
    current_time = when.time().replace(tzinfo=None)
    for rule in rules:
        if not rule.enabled:
            continue
        if rule.weekday == current_weekday and rule.start_time <= current_time < rule.end_time:
            return rule
    return None


def desired_state_for_time(
    rules: list[ScheduleRule],
    when: datetime,
    default_state: InternetState,
) -> InternetState:
    rule = active_rule_for_time(rules, when)
    if rule:
        return InternetState(rule.action.value)
    return default_state


def next_schedule_boundary(rules: list[ScheduleRule], now: datetime, tz_name: str) -> datetime | None:
    if not rules:
        return None
    tz = ZoneInfo(tz_name)
    local_now = now.astimezone(tz).replace(tzinfo=None) if now.tzinfo else now
    candidates: list[datetime] = []
    for offset in range(0, 8):
        candidate_date = local_now.date() + timedelta(days=offset)
        candidate_weekday = candidate_date.weekday()
        for rule in rules:
            if not rule.enabled or rule.weekday != candidate_weekday:
                continue
            start_dt = datetime.combine(candidate_date, rule.start_time)
            end_dt = datetime.combine(candidate_date, rule.end_time)
            if start_dt > local_now:
                candidates.append(start_dt)
            if end_dt > local_now:
                candidates.append(end_dt)
    return min(candidates) if candidates else None


class ScheduleOverlapError(ValueError):
    pass


def validate_schedule_window(
    rules: list[ScheduleRule],
    weekday: int,
    start_time: time,
    end_time: time,
    exclude_rule_id: int | None = None,
) -> None:
    if not 0 <= weekday < len(WEEKDAY_LABELS):
        raise ValueError("Weekday must be between 0 and 6")
    if start_time.tzinfo is not None or end_time.tzinfo is not None:
        raise ValueError("Schedule times must not include a timezone offset")
    if end_time <= start_time:
        raise ValueError("End time must be after start time")
    for rule in rules:
        if exclude_rule_id and rule.id == exclude_rule_id:
            continue
        if not rule.enabled or rule.weekday != weekday:
            continue
        overlaps = start_time < rule.end_time and end_time > rule.start_time
        if overlaps:
            raise ScheduleOverlapError("Schedule overlaps an existing rule")
