from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.enums import InternetState, ScheduleAction
from app.models import Classroom, User
from app.services.operations import create_schedule_rule
from app.services.scheduler import run_schedule_iteration


def test_api_login_and_classroom_listing(client, seed_basic_data):
    login_response = client.post("/api/auth/login", json={"username": "teacher1", "password": "TeacherPass123!"})
    assert login_response.status_code == 200

    classrooms_response = client.get("/api/classrooms")
    payload = classrooms_response.json()
    assert classrooms_response.status_code == 200
    assert payload[0]["id"] == seed_basic_data["classroom_id"]
    assert payload[0]["name"] == "Room 101"


def test_schedule_runner_respects_manual_override_and_then_applies_rule(app, settings, seed_basic_data):
    current_time = datetime.now(ZoneInfo(settings.timezone)).replace(tzinfo=None)
    start_time = (current_time - timedelta(minutes=5)).time().replace(second=0, microsecond=0)
    end_time = (current_time + timedelta(minutes=5)).time().replace(second=0, microsecond=0)

    with app.state.session_factory() as session:
        admin = session.scalar(select(User).where(User.username == "admin"))
        classroom = session.scalar(
            select(Classroom)
            .where(Classroom.id == seed_basic_data["classroom_id"])
            .options(selectinload(Classroom.schedule_rules))
        )
        create_schedule_rule(
            session,
            classroom=classroom,
            actor=admin,
            weekday=current_time.weekday(),
            start_time=start_time,
            end_time=end_time,
            action=ScheduleAction.INTERNET_OFF,
            description="Test rule",
        )
        classroom.internet_state = InternetState.INTERNET_ON
        classroom.manual_override_until = current_time + timedelta(minutes=2)
        session.commit()

    run_schedule_iteration(app.state.session_factory, app.state.firewall_backend, settings)

    with app.state.session_factory() as session:
        classroom = session.get(Classroom, seed_basic_data["classroom_id"])
        assert classroom.internet_state == InternetState.INTERNET_ON

    with app.state.session_factory() as session:
        classroom = session.get(Classroom, seed_basic_data["classroom_id"])
        classroom.manual_override_until = current_time - timedelta(minutes=1)
        session.commit()

    run_schedule_iteration(app.state.session_factory, app.state.firewall_backend, settings)

    with app.state.session_factory() as session:
        classroom = session.get(Classroom, seed_basic_data["classroom_id"])
        assert classroom.internet_state == InternetState.INTERNET_OFF
        assert classroom.manual_override_until is None
