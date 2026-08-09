from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

os.environ.setdefault("SECRET_KEY", "test-secret-key-1234567890")
os.environ.setdefault("BOOTSTRAP_ADMIN_PASSWORD", "AdminPass12345!")
os.environ.setdefault("HOST", "127.0.0.1")

from app.config import Settings
from app.enums import UserRole
from app.main import create_app
from app.models import User
from app.services.bootstrap import create_all_tables, ensure_runtime_directories, initialize_database
from app.services.operations import (
    add_template_entry,
    create_or_update_classroom,
    create_or_update_template,
    create_or_update_user,
)
from app.services.rate_limit import api_sync_limiter, login_limiter


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    login_limiter._attempts.clear()
    api_sync_limiter._attempts.clear()


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        debug=True,
        secret_key="test-secret-key-1234567890",
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        firewall_backend="dry-run",
        firewall_dry_run_output=str(tmp_path / "firewall-state.json"),
        firewall_state_file=str(tmp_path / "classroomctl.nft"),
        webfilter_backend="dry-run",
        webfilter_dry_run_output=str(tmp_path / "webfilter-state.json"),
        squid_config_file=str(tmp_path / "classroomctl-squid.conf"),
        bootstrap_admin_username="admin",
        bootstrap_admin_password="AdminPass12345!",
        scheduler_enabled=False,
        scheduler_interval_seconds=1,
        dns_refresh_interval_minutes=1,
        internal_allowed_cidrs="10.0.0.0/8,192.168.0.0/16",
    )


@pytest.fixture()
def app(settings: Settings):
    app = create_app(settings)
    ensure_runtime_directories(settings)
    create_all_tables(app.state.engine)
    with app.state.session_factory() as session:
        initialize_database(session, settings)
        session.commit()
    return app


@pytest.fixture()
def client(app):
    with TestClient(app) as client:
        yield client


@pytest.fixture()
def seed_basic_data(app):
    with app.state.session_factory() as session:
        admin = session.scalar(select(User).where(User.username == "admin"))
        classroom = create_or_update_classroom(
            session,
            actor=admin,
            name="Room 101",
            description="Test classroom",
            subnet_cidr="192.168.50.0/24",
            vlan_id=150,
            teacher_ids=[],
        )
        teacher = create_or_update_user(
            session,
            actor=admin,
            username="teacher1",
            full_name="Teacher One",
            password="TeacherPass123!",
            role=UserRole.TEACHER,
            can_manage_schedules=True,
            classroom_ids=[classroom.id],
            is_active=True,
        )
        template = create_or_update_template(
            session,
            actor=admin,
            name="Math Sites",
            description="Basic allow list for tests",
        )
        add_template_entry(session, template=template, actor=admin, value="example.test", comment="public demo host")
        session.commit()

        return {
            "admin_id": admin.id,
            "teacher_id": teacher.id,
            "classroom_id": classroom.id,
            "template_id": template.id,
        }
