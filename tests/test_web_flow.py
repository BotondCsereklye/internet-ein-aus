from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select

from app.enums import InternetState
from app.models import AuditLog, Classroom
from tests.helpers import extract_csrf_token, login_via_form


def test_admin_can_login_to_dashboard(client, settings):
    login_via_form(client, settings.bootstrap_admin_username, settings.bootstrap_admin_password)
    response = client.get("/")
    assert response.status_code == 200
    assert "Schulzimmer" in response.text


def test_teacher_can_toggle_assigned_classroom_and_audit_is_written(client, app, seed_basic_data):
    login_via_form(client, "teacher1", "TeacherPass123!")
    detail = client.get(f"/classrooms/{seed_basic_data['classroom_id']}")
    csrf_token = extract_csrf_token(detail.text)

    response = client.post(
        f"/classrooms/{seed_basic_data['classroom_id']}/toggle",
        data={"state": "INTERNET_OFF", "csrf_token": csrf_token},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert "INTERNET_OFF" in response.text

    with app.state.session_factory() as session:
        classroom = session.get(Classroom, seed_basic_data["classroom_id"])
        audit_entry = session.scalars(
            select(AuditLog)
            .where(AuditLog.classroom_id == classroom.id, AuditLog.action == "classroom.state_changed")
            .order_by(AuditLog.id.desc())
        ).first()
        assert classroom.internet_state == InternetState.INTERNET_OFF
        assert audit_entry is not None
        assert audit_entry.actor_username == "teacher1"


def test_template_and_whitelist_are_reflected_in_dry_run_snapshot(client, app, seed_basic_data, settings):
    login_via_form(client, "teacher1", "TeacherPass123!")
    detail = client.get(f"/classrooms/{seed_basic_data['classroom_id']}")
    csrf_token = extract_csrf_token(detail.text)

    client.post(
        f"/classrooms/{seed_basic_data['classroom_id']}/templates/attach",
        data={"template_id": seed_basic_data["template_id"], "csrf_token": csrf_token},
        follow_redirects=True,
    )

    detail = client.get(f"/classrooms/{seed_basic_data['classroom_id']}")
    csrf_token = extract_csrf_token(detail.text)
    client.post(
        f"/classrooms/{seed_basic_data['classroom_id']}/whitelist",
        data={"value": "http://localhost/school-portal", "comment": "portal", "csrf_token": csrf_token},
        follow_redirects=True,
    )

    snapshot = json.loads(Path(settings.firewall_dry_run_output).read_text(encoding="utf-8"))
    room = next(item for item in snapshot["classrooms"] if item["classroom_id"] == seed_basic_data["classroom_id"])
    assert "localhost" in room["allowed_hosts"]
    assert "127.0.0.1" in room["resolved_ipv4"]
