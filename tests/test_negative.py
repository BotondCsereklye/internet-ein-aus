from __future__ import annotations

import pytest
from sqlalchemy import select

from app.config import Settings
from app.models import Classroom, User
from app.services.rate_limit import RateLimiter, api_sync_limiter
from tests.helpers import extract_csrf_token, login_via_form

# ---------------------------------------------------------------------------
# Authentication & access control
# ---------------------------------------------------------------------------

def test_unauthenticated_dashboard_redirects_to_login(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_invalid_login_shows_error(client, seed_basic_data):
    page = client.get("/login")
    csrf = extract_csrf_token(page.text)
    response = client.post(
        "/login",
        data={"username": "teacher1", "password": "WrongPassword!", "csrf_token": csrf},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "fehlgeschlagen" in response.text


def test_api_invalid_login_returns_401(client, seed_basic_data):
    response = client.post("/api/auth/login", json={"username": "teacher1", "password": "wrong"})
    assert response.status_code == 401


def test_production_rejects_placeholder_security_settings():
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(
            environment="production",
            secret_key="replace-with-a-long-random-local-secret",
            bootstrap_admin_password="replace-this-admin-password-123",
        )


def test_network_exposed_run_rejects_placeholder_security_settings():
    with pytest.raises(ValueError, match="network-exposed"):
        Settings(
            host="0.0.0.0",
            secret_key="replace-with-a-long-random-local-secret",
            bootstrap_admin_password="replace-this-admin-password-123",
        )


def test_production_accepts_hardened_security_settings(tmp_path):
    settings = Settings(
        environment="production",
        secret_key="prod-secret-key-with-enough-entropy-123",
        bootstrap_admin_password="AdminPass12345!Changed",
        session_https_only=True,
        database_url=f"sqlite:///{tmp_path / 'prod.db'}",
    )

    assert settings.environment == "production"


def test_teacher_cannot_access_unassigned_classroom(client, app, seed_basic_data):
    with app.state.session_factory() as session:
        from app.services.operations import create_or_update_classroom
        admin = session.scalar(select(User).where(User.username == "admin"))
        create_or_update_classroom(
            session,
            actor=admin,
            name="Restricted Room",
            description="Not assigned to teacher1",
            subnet_cidr="10.99.0.0/24",
            vlan_id=None,
            teacher_ids=[],
        )
        session.commit()
        restricted_id = session.scalar(select(Classroom).where(Classroom.name == "Restricted Room")).id

    login_via_form(client, "teacher1", "TeacherPass123!")
    response = client.get(f"/classrooms/{restricted_id}")
    assert response.status_code == 403


def test_teacher_cannot_toggle_unassigned_classroom(client, app, seed_basic_data):
    with app.state.session_factory() as session:
        from app.services.operations import create_or_update_classroom
        admin = session.scalar(select(User).where(User.username == "admin"))
        create_or_update_classroom(
            session,
            actor=admin,
            name="Locked Room",
            description="",
            subnet_cidr="10.98.0.0/24",
            vlan_id=None,
            teacher_ids=[],
        )
        session.commit()
        locked_id = session.scalar(select(Classroom).where(Classroom.name == "Locked Room")).id

    login_via_form(client, "teacher1", "TeacherPass123!")
    # Get a CSRF token from an accessible page
    detail = client.get(f"/classrooms/{seed_basic_data['classroom_id']}")
    csrf = extract_csrf_token(detail.text)
    response = client.post(
        f"/classrooms/{locked_id}/toggle",
        data={"state": "INTERNET_OFF", "csrf_token": csrf},
        follow_redirects=False,
    )
    assert response.status_code == 403


def test_teacher_cannot_access_admin_pages(client, seed_basic_data):
    login_via_form(client, "teacher1", "TeacherPass123!")
    for url in ["/admin/users", "/admin/classrooms", "/admin/templates", "/admin/settings"]:
        response = client.get(url)
        assert response.status_code == 403, f"Expected 403 for {url}"


# ---------------------------------------------------------------------------
# CSRF protection
# ---------------------------------------------------------------------------

def test_post_without_csrf_is_rejected(client, seed_basic_data):
    login_via_form(client, "teacher1", "TeacherPass123!")
    response = client.post(
        f"/classrooms/{seed_basic_data['classroom_id']}/toggle",
        data={"state": "INTERNET_OFF"},
        follow_redirects=False,
    )
    assert response.status_code == 400


def test_post_with_wrong_csrf_is_rejected(client, seed_basic_data):
    login_via_form(client, "teacher1", "TeacherPass123!")
    response = client.post(
        f"/classrooms/{seed_basic_data['classroom_id']}/toggle",
        data={"state": "INTERNET_OFF", "csrf_token": "totally-invalid-token"},
        follow_redirects=False,
    )
    assert response.status_code == 400


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------

def test_invalid_subnet_cidr_is_rejected(client, seed_basic_data):
    login_via_form(client, "admin", "AdminPass12345!")
    page = client.get("/admin/classrooms")
    csrf = extract_csrf_token(page.text)
    response = client.post(
        "/admin/classrooms",
        data={
            "name": "Bad Room",
            "subnet_cidr": "not-a-cidr",
            "csrf_token": csrf,
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Invalid subnet CIDR" in response.text


def test_classroom_name_with_control_character_is_rejected(client, seed_basic_data):
    login_via_form(client, "admin", "AdminPass12345!")
    page = client.get("/admin/classrooms")
    csrf = extract_csrf_token(page.text)
    response = client.post(
        "/admin/classrooms",
        data={
            "name": "Bad Room\nflush ruleset\n#",
            "subnet_cidr": "10.97.0.0/24",
            "csrf_token": csrf,
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert "control characters" in response.text


def test_admin_settings_reject_injected_internal_cidr(client, seed_basic_data):
    login_via_form(client, "admin", "AdminPass12345!")
    page = client.get("/admin/settings")
    csrf = extract_csrf_token(page.text)
    response = client.post(
        "/admin/settings",
        data={
            "internal_allowed_cidrs": "10.0.0.0/8 } accept\nflush ruleset\n#",
            "schedule_default_state": "INTERNET_OFF",
            "dns_refresh_interval_minutes": "15",
            "csrf_token": csrf,
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert "Invalid internal CIDR" in response.text


def test_duplicate_whitelist_entry_is_rejected(client, seed_basic_data):
    login_via_form(client, "teacher1", "TeacherPass123!")
    detail = client.get(f"/classrooms/{seed_basic_data['classroom_id']}")
    csrf = extract_csrf_token(detail.text)

    # Add entry first time
    client.post(
        f"/classrooms/{seed_basic_data['classroom_id']}/whitelist",
        data={"value": "example.com", "comment": "", "csrf_token": csrf},
        follow_redirects=True,
    )

    # Re-fetch CSRF (session may have changed)
    detail = client.get(f"/classrooms/{seed_basic_data['classroom_id']}")
    csrf = extract_csrf_token(detail.text)

    # Add same entry again
    response = client.post(
        f"/classrooms/{seed_basic_data['classroom_id']}/whitelist",
        data={"value": "example.com", "comment": "", "csrf_token": csrf},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "already exists" in response.text


def test_path_rule_without_full_url_is_rejected(client, seed_basic_data):
    login_via_form(client, "teacher1", "TeacherPass123!")
    detail = client.get(f"/classrooms/{seed_basic_data['classroom_id']}")
    csrf = extract_csrf_token(detail.text)
    response = client.post(
        f"/classrooms/{seed_basic_data['classroom_id']}/whitelist",
        data={"value": "example.org/lesson-1", "comment": "", "csrf_token": csrf},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "full URL" in response.text


def test_api_accepts_url_prefix_rule(client, seed_basic_data):
    client.post("/api/auth/login", json={"username": "teacher1", "password": "TeacherPass123!"})
    response = client.post(
        f"/api/classrooms/{seed_basic_data['classroom_id']}/whitelist",
        json={"value": "https://example.org/courses/math", "comment": "course"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["rule_type"] == "URL_PREFIX"
    assert payload["normalized_target"] == "https://example.org/courses/math"


def test_overlapping_schedule_is_rejected(client, seed_basic_data):
    login_via_form(client, "teacher1", "TeacherPass123!")
    detail = client.get(f"/classrooms/{seed_basic_data['classroom_id']}")
    csrf = extract_csrf_token(detail.text)

    # First rule
    client.post(
        f"/classrooms/{seed_basic_data['classroom_id']}/schedules",
        data={
            "weekday": "0",
            "start_time": "08:00",
            "end_time": "09:00",
            "action": "INTERNET_OFF",
            "csrf_token": csrf,
        },
        follow_redirects=True,
    )

    detail = client.get(f"/classrooms/{seed_basic_data['classroom_id']}")
    csrf = extract_csrf_token(detail.text)

    # Overlapping rule
    response = client.post(
        f"/classrooms/{seed_basic_data['classroom_id']}/schedules",
        data={
            "weekday": "0",
            "start_time": "08:30",
            "end_time": "09:30",
            "action": "INTERNET_OFF",
            "csrf_token": csrf,
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "overlaps" in response.text.lower()


def test_overlapping_schedule_returns_conflict_via_api(client, seed_basic_data):
    login = client.post("/api/auth/login", json={"username": "teacher1", "password": "TeacherPass123!"})
    assert login.status_code == 200
    url = f"/api/classrooms/{seed_basic_data['classroom_id']}/schedules"
    rule = {"weekday": 0, "start_time": "08:00", "end_time": "09:00", "action": "INTERNET_OFF"}
    assert client.post(url, json=rule).status_code == 200

    response = client.post(url, json={**rule, "start_time": "08:30", "end_time": "09:30"})

    assert response.status_code == 409
    assert response.json() == {"detail": "Schedule overlaps an existing rule"}
    assert client.post(url, json={**rule, "start_time": "09:00", "end_time": "10:00"}).status_code == 200


def test_schedule_end_before_start_is_rejected_via_api(client, seed_basic_data):
    client.post("/api/auth/login", json={"username": "teacher1", "password": "TeacherPass123!"})
    response = client.post(
        f"/api/classrooms/{seed_basic_data['classroom_id']}/schedules",
        json={
            "weekday": 1,
            "start_time": "10:00:00",
            "end_time": "09:00:00",
            "action": "INTERNET_OFF",
        },
    )
    assert response.status_code == 422


def test_classroom_not_found_returns_404(client, seed_basic_data):
    login_via_form(client, "admin", "AdminPass12345!")
    response = client.get("/classrooms/99999")
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------

def test_rate_limiter_blocks_after_max_attempts():
    limiter = RateLimiter(max_attempts=3, window_seconds=60)
    for _ in range(3):
        assert limiter.is_allowed("test-ip")
        limiter.record_attempt("test-ip")
    assert not limiter.is_allowed("test-ip")


def test_rate_limiter_resets_on_success():
    limiter = RateLimiter(max_attempts=3, window_seconds=60)
    for _ in range(2):
        limiter.record_attempt("test-ip")
    limiter.reset("test-ip")
    assert limiter.is_allowed("test-ip")


def test_api_rate_limit_on_brute_force(client, seed_basic_data):
    for _ in range(5):
        client.post("/api/auth/login", json={"username": "teacher1", "password": "wrong"})
    response = client.post("/api/auth/login", json={"username": "teacher1", "password": "TeacherPass123!"})
    assert response.status_code == 429


def test_api_policy_changes_are_rate_limited(client, seed_basic_data):
    api_sync_limiter.max_attempts = 2
    try:
        client.post("/api/auth/login", json={"username": "teacher1", "password": "TeacherPass123!"})
        for _ in range(2):
            response = client.post(
                f"/api/classrooms/{seed_basic_data['classroom_id']}/toggle",
                json={"state": "INTERNET_OFF"},
            )
            assert response.status_code == 200

        response = client.post(
            f"/api/classrooms/{seed_basic_data['classroom_id']}/toggle",
            json={"state": "INTERNET_ON"},
        )
        assert response.status_code == 429
    finally:
        api_sync_limiter.max_attempts = 30


# ---------------------------------------------------------------------------
# DNS cache
# ---------------------------------------------------------------------------

def test_dns_cache_returns_cached_result(monkeypatch):
    from app.services import policy
    from app.services.policy import _dns_cache, resolve_hostname_to_ipv4

    monkeypatch.setattr(
        policy.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(None, None, None, None, ("93.184.216.34", 0))],
    )

    # Prime the cache
    result1 = resolve_hostname_to_ipv4("example.test")
    assert result1 == ["93.184.216.34"]
    assert "example.test" in _dns_cache

    # Should come from cache (same result, not expired)
    cached_time = _dns_cache["example.test"][1]
    result2 = resolve_hostname_to_ipv4("example.test")
    assert result1 == result2
    assert _dns_cache["example.test"][1] == cached_time  # timestamp unchanged = cache hit
