from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select

from app.enums import InternetState
from app.models import AuditLog, Classroom, User
from tests.helpers import extract_csrf_token, login_via_form, logout_via_form


def test_admin_can_login_to_dashboard(client, settings):
    login_via_form(client, settings.bootstrap_admin_username, settings.bootstrap_admin_password)
    response = client.get("/")
    assert response.status_code == 200
    assert "Schulzimmer" in response.text
    assert "Administrator" in response.text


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
    assert "Internet gesperrt" in response.text
    assert "Quelle: <strong>Manuelle Schaltung</strong>" in response.text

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
        data={"value": "http://example.test/school-portal", "comment": "portal", "csrf_token": csrf_token},
        follow_redirects=True,
    )

    snapshot = json.loads(Path(settings.firewall_dry_run_output).read_text(encoding="utf-8"))
    room = next(item for item in snapshot["classrooms"] if item["classroom_id"] == seed_basic_data["classroom_id"])
    webfilter_snapshot = json.loads(Path(settings.webfilter_dry_run_output).read_text(encoding="utf-8"))
    webfilter_room = next(item for item in webfilter_snapshot["classrooms"] if item["classroom_id"] == seed_basic_data["classroom_id"])
    assert "example.test" in room["allowed_hosts"]
    assert all(not ip.startswith("127.") for ip in room["resolved_ipv4"])
    assert any(rule["normalized_target"] == "http://example.test/school-portal" for rule in room["whitelist_rules"])
    assert any(rule["rule_type"] == "URL_PREFIX" for rule in webfilter_room["whitelist_rules"])


def test_user_can_change_own_password_and_reauthenticate(client, app, seed_basic_data):
    login_via_form(client, "teacher1", "TeacherPass123!")
    account = client.get("/account")
    csrf_token = extract_csrf_token(account.text)

    response = client.post(
        "/account/password",
        data={
            "current_password": "TeacherPass123!",
            "new_password": "TeacherPass456!",
            "confirm_password": "TeacherPass456!",
            "csrf_token": csrf_token,
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert "Dein Passwort wurde aktualisiert." in response.text

    logout_via_form(client)

    login_page = client.get("/login")
    csrf_token = extract_csrf_token(login_page.text)
    failed = client.post(
        "/login",
        data={"username": "teacher1", "password": "TeacherPass123!", "csrf_token": csrf_token},
        follow_redirects=True,
    )
    assert "Login fehlgeschlagen." in failed.text

    login_via_form(client, "teacher1", "TeacherPass456!")

    with app.state.session_factory() as session:
        user = session.scalar(select(User).where(User.username == "teacher1"))
        audit_entry = session.scalars(
            select(AuditLog)
            .where(AuditLog.actor_user_id == user.id, AuditLog.action == "user.password_changed")
            .order_by(AuditLog.id.desc())
        ).first()
        assert audit_entry is not None


def test_login_page_uses_clean_copy(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert "MVP" not in response.text
    assert "Webadressen" not in response.text


def test_security_headers_are_present_on_login_page(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert response.headers["content-security-policy"].startswith("default-src 'self'")
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers["permissions-policy"] == "camera=(), microphone=(), geolocation=()"


def test_admin_overview_pages_render_cleanly(client, settings):
    login_via_form(client, settings.bootstrap_admin_username, settings.bootstrap_admin_password)

    users_page = client.get("/admin/users")
    classrooms_page = client.get("/admin/classrooms")
    templates_page = client.get("/admin/templates")
    audit_page = client.get("/audit")

    assert users_page.status_code == 200
    assert "Neuen Benutzer anlegen" in users_page.text

    assert classrooms_page.status_code == 200
    assert "Neues Schulzimmer anlegen" in classrooms_page.text

    assert templates_page.status_code == 200
    assert "Bestehende Templates" in templates_page.text

    assert audit_page.status_code == 200
    assert "Letzte Änderungen" in audit_page.text

def test_navigation_exposes_skip_target_and_current_page(client, settings):
    login_via_form(client, settings.bootstrap_admin_username, settings.bootstrap_admin_password)

    response = client.get("/audit")
    assert response.status_code == 200
    assert 'href="#main-content"' in response.text
    assert 'id="main-content" class="content" tabindex="-1"' in response.text
    assert 'aria-label="Hauptnavigation"' in response.text
    assert 'href="/audit" class="is-active" aria-current="page"' in response.text
    assert response.text.count('aria-current="page"') == 1
