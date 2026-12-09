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

@pytest.mark.parametrize("entered", ["9:30", "09:30:00", "09:30+01:00", "25:00", "09:60"])
def test_schedule_form_explains_invalid_time_in_german(entered):
    from app.routers.ui import parse_schedule_form_time

    with pytest.raises(ValueError, match="Bitte eine"):
        parse_schedule_form_time(entered)

def test_schedule_description_validates_trimmed_character_count():
    from app.services.schedule_logic import normalize_schedule_description

    assert normalize_schedule_description("  " + "ä" * 255 + "  ") == "ä" * 255
    with pytest.raises(ValueError, match="255 Zeichen"):
        normalize_schedule_description("ä" * 256)

def test_schedule_form_shows_local_days_and_the_configured_timezone(client, settings, seed_basic_data):
    from tests.helpers import login_via_form

    login_via_form(client, settings.bootstrap_admin_username, settings.bootstrap_admin_password)
    response = client.get(f"/classrooms/{seed_basic_data['classroom_id']}")
    assert response.status_code == 200
    assert '<option value="0">Montag</option>' in response.text
    assert '<option value="6">Sonntag</option>' in response.text
    assert settings.timezone in response.text
    assert response.text.count('aria-describedby="schedule-timezone"') == 2
