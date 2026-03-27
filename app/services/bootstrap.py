from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import hash_password
from app.config import Settings
from app.database import Base
from app.enums import UserRole
from app.models import User
from app.services.audit import log_action
from app.services.settings import ensure_default_settings


logger = logging.getLogger(__name__)


def ensure_runtime_directories(app_settings: Settings) -> None:
    for relative_path in ("data", "var"):
        (app_settings.base_dir / relative_path).mkdir(parents=True, exist_ok=True)
    Path(app_settings.firewall_state_file).resolve().parent.mkdir(parents=True, exist_ok=True)
    Path(app_settings.firewall_dry_run_output).resolve().parent.mkdir(parents=True, exist_ok=True)
    Path(app_settings.webfilter_dry_run_output).resolve().parent.mkdir(parents=True, exist_ok=True)
    Path(app_settings.squid_config_file).resolve().parent.mkdir(parents=True, exist_ok=True)


def initialize_database(session: Session, app_settings: Settings) -> None:
    ensure_default_settings(session, app_settings)
    existing_admin = session.scalar(select(User).where(User.username == app_settings.bootstrap_admin_username.lower()))
    if existing_admin:
        return
    admin = User(
        username=app_settings.bootstrap_admin_username.lower(),
        full_name=app_settings.bootstrap_admin_full_name,
        password_hash=hash_password(app_settings.bootstrap_admin_password),
        role=UserRole.ADMIN,
        is_active=True,
        can_manage_schedules=True,
    )
    session.add(admin)
    session.flush()
    log_action(
        session,
        None,
        "bootstrap.admin_created",
        "user",
        entity_id=admin.id,
        details={"username": admin.username},
    )
    logger.info("Bootstrapped default admin user '%s'", admin.username)


def create_all_tables(engine) -> None:
    Base.metadata.create_all(bind=engine)
