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
