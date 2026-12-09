from datetime import time, timezone

import pytest

from app.services.schedule_logic import validate_schedule_window


@pytest.mark.parametrize("weekday", [-8, -1, 7, 14])
def test_weekly_rule_rejects_invalid_weekday(weekday):
    with pytest.raises(ValueError, match="Weekday"):
        validate_schedule_window([], weekday, time(8, 0), time(9, 0))


@pytest.mark.parametrize("weekday", range(7))
def test_every_day_of_the_week_is_selectable(weekday):
    validate_schedule_window([], weekday, time(8, 0), time(9, 0))

@pytest.mark.parametrize("start,end", [
    (time(8, 0, tzinfo=timezone.utc), time(9, 0)),
    (time(8, 0), time(9, 0, tzinfo=timezone.utc)),
    (time(8, 0, tzinfo=timezone.utc), time(9, 0, tzinfo=timezone.utc)),
])
def test_schedule_rejects_embedded_offsets_even_when_both_times_have_them(start, end):
    with pytest.raises(ValueError, match="timezone offset"):
        validate_schedule_window([], 0, start, end)


def test_midnight_can_be_used_as_the_start_of_a_day():
    validate_schedule_window([], 6, time.min, time(1, 0))
