from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.enums import InternetState, ScheduleAction
from app.infrastructure.firewall import render_nftables_ruleset
from app.infrastructure.webfilter import render_squid_config
from app.models import Classroom, User
from app.services.operations import add_classroom_whitelist_entry, create_schedule_rule
from app.services.policy import build_classroom_policies
from app.services.scheduler import run_schedule_iteration
from app.services.settings import normalize_internal_allowed_cidrs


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


def test_schedule_runner_clears_expired_override_without_state_change(app, settings, seed_basic_data):
    classroom_id = seed_basic_data["classroom_id"]
    now = datetime.now(ZoneInfo(settings.timezone)).replace(tzinfo=None)
    with app.state.session_factory() as session:
        classroom = session.get(Classroom, classroom_id)
        classroom.internet_state = InternetState.INTERNET_ON
        classroom.manual_override_until = now - timedelta(minutes=1)
        classroom.manual_override_by_user_id = seed_basic_data["teacher_id"]
        session.commit()

    run_schedule_iteration(app.state.session_factory, app.state.firewall_backend, settings)

    with app.state.session_factory() as session:
        classroom = session.get(Classroom, classroom_id)
        assert classroom.internet_state == InternetState.INTERNET_ON
        assert classroom.manual_override_until is None
        assert classroom.manual_override_by_user_id is None


@pytest.mark.parametrize("desired_state", [InternetState.INTERNET_ON, InternetState.INTERNET_OFF])
def test_schedule_runner_keeps_override_written_after_read(app, settings, seed_basic_data, monkeypatch, desired_state):
    classroom_id = seed_basic_data["classroom_id"]
    teacher_id = seed_basic_data["teacher_id"]
    now = datetime.now(ZoneInfo(settings.timezone)).replace(tzinfo=None)
    new_expiry = now + timedelta(hours=1)
    with app.state.session_factory() as session:
        classroom = session.get(Classroom, classroom_id)
        classroom.internet_state = InternetState.INTERNET_ON
        classroom.manual_override_until = now - timedelta(minutes=1)
        session.commit()

    def manual_update_after_scheduler_read(*_args):
        with app.state.session_factory() as session:
            classroom = session.get(Classroom, classroom_id)
            classroom.internet_state = InternetState.INTERNET_OFF
            classroom.state_source = "manual"
            classroom.state_updated_at = now
            classroom.manual_override_until = new_expiry
            classroom.manual_override_by_user_id = teacher_id
            session.commit()
        return desired_state

    monkeypatch.setattr("app.services.scheduler.desired_state_for_time", manual_update_after_scheduler_read)
    run_schedule_iteration(app.state.session_factory, app.state.firewall_backend, settings)

    with app.state.session_factory() as session:
        classroom = session.get(Classroom, classroom_id)
        assert classroom.internet_state == InternetState.INTERNET_OFF
        assert classroom.state_source == "manual"
        assert classroom.manual_override_until == new_expiry
        assert classroom.manual_override_by_user_id == teacher_id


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


def test_nftables_renderer_rejects_injected_internal_cidr(settings, seed_basic_data):
    policy = seed_basic_data["classroom_id"]
    policies = [
        type(
            "Policy",
            (),
            {
                "classroom_id": policy,
                "classroom_name": "Room 101",
                "subnet_cidr": "10.10.0.0/24",
                "internet_state": "INTERNET_OFF",
                "whitelist_rules": [],
                "allowed_hosts": [],
                "resolved_ipv4": [],
                "manual_override_until": None,
            },
        )()
    ]

    with pytest.raises(ValueError, match="Invalid internal CIDR"):
        render_nftables_ruleset(
            policies,
            ["10.0.0.0/8 } accept\nflush ruleset\n#"],
            settings,
        )


def test_renderers_escape_existing_control_characters_in_classroom_names(settings):
    policy = type(
        "Policy",
        (),
        {
            "classroom_id": 1,
            "classroom_name": "Room\nflush ruleset\n#",
            "subnet_cidr": "10.10.0.0/24",
            "internet_state": "INTERNET_OFF",
            "whitelist_rules": [],
            "allowed_hosts": [],
            "resolved_ipv4": [],
            "manual_override_until": None,
        },
    )()

    ruleset = render_nftables_ruleset([policy], ["10.0.0.0/8"], settings)
    squid_config = render_squid_config([policy], settings)

    assert "\nflush ruleset\n" not in ruleset
    assert "\nflush ruleset\n" not in squid_config
    assert "# Room flush ruleset #" in ruleset
    assert "# Room flush ruleset #" in squid_config


def test_internal_allowed_cidrs_are_canonicalized():
    assert normalize_internal_allowed_cidrs(" 10.0.0.1/8 , 192.168.1.8/24 ") == [
        "10.0.0.0/8",
        "192.168.1.0/24",
    ]
