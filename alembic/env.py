from __future__ import annotations

from logging.config import fileConfig
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from sqlalchemy import engine_from_config, pool
from sqlalchemy.engine import make_url
from sqlalchemy.util import asbool

from alembic import context
from app.config import get_settings
from app.database import Base
from app.models import (  # noqa: F401 - ensure all models are registered on Base.metadata
    AuditLog,
    Classroom,
    ClassroomWhitelistEntry,
    GlobalSetting,
    ScheduleRule,
    User,
    WhitelistTemplate,
    WhitelistTemplateEntry,
)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Override sqlalchemy.url from application settings so the DB URL is
# configured in exactly one place (.env / environment variables).
app_settings = get_settings()
config.set_main_option("sqlalchemy.url", app_settings.database_url.replace("%", "%%"))


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def ensure_sqlite_parent() -> None:
    url = make_url(app_settings.database_url)
    database = url.database
    if url.get_backend_name() != "sqlite" or not database or database == ":memory:":
        return

    if asbool(url.query.get("uri", False)) and database.startswith("file:"):
        file_uri = urlsplit(database)
        if (
            file_uri.netloc not in ("", "localhost")
            or not file_uri.path
            or url.query.get("mode") in ("memory", "ro")
        ):
            return
        database = url2pathname(file_uri.path)

    if database != ":memory:":
        Path(database).parent.mkdir(parents=True, exist_ok=True)


def run_migrations_online() -> None:
    ensure_sqlite_parent()
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
