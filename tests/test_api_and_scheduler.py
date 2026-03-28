from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.enums import InternetState, ScheduleAction
from app.infrastructure.firewall import render_nftables_ruleset
from app.infrastructure.webfilter import render_squid_config
from app.models import Classroom, User
from app.services.operations import add_classroom_whitelist_entry, create_schedule_rule
from app.services.policy import build_classroom_policies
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


def test_squid_config_contains_url_prefix_acl(app, settings, seed_basic_data):
    classroom_id = seed_basic_data["classroom_id"]
    with app.state.session_factory() as session:
        teacher = session.scalar(select(User).where(User.username == "teacher1"))
        classroom = session.scalar(select(Classroom).where(Classroom.id == classroom_id))
        classroom.internet_state = InternetState.INTERNET_OFF
        add_classroom_whitelist_entry(
            session,
            classroom=classroom,
            actor=teacher,
            value="https://example.org/courses/math",
            comment="Math path",
        )
        session.commit()
        policies, _internal_cidrs = build_classroom_policies(session, settings)

    config = render_squid_config(policies, settings)
    assert "allow https://example.org/courses/math" in config
    assert f"acl classroom_{classroom_id}_rule_1 url_regex -i ^https://example\\.org(:[0-9]+)?/courses/math.*$" in config
    assert f"http_access deny classroom_{classroom_id}" in config


def test_nftables_ruleset_is_rendered_without_flush_statement(app, settings, seed_basic_data):
    with app.state.session_factory() as session:
        classroom = session.scalar(select(Classroom).where(Classroom.id == seed_basic_data["classroom_id"]))
        classroom.internet_state = InternetState.INTERNET_OFF
        session.commit()
        policies, internal_cidrs = build_classroom_policies(session, settings)

    ruleset = render_nftables_ruleset(policies, internal_cidrs, settings)
    assert "flush table inet classroomctl" not in ruleset
    assert ruleset.startswith("# Managed by Classroom Internet Control\ntable inet classroomctl {\n")
