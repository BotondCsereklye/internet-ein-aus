from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path


def test_fresh_database_migration_and_demo_setup(tmp_path, settings):
    root = Path(__file__).resolve().parents[1]
    database = tmp_path / "new" / "classroomctl.db"
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{database.as_posix()}",
        "SECRET_KEY": settings.secret_key,
        "BOOTSTRAP_ADMIN_PASSWORD": settings.bootstrap_admin_password,
        "HOST": "127.0.0.1",
        "BOOTSTRAP_ADMIN_USERNAME": "admin",
        "FIREWALL_STATE_FILE": settings.firewall_state_file,
        "FIREWALL_DRY_RUN_OUTPUT": settings.firewall_dry_run_output,
        "WEBFILTER_DRY_RUN_OUTPUT": settings.webfilter_dry_run_output,
        "SQUID_CONFIG_FILE": settings.squid_config_file,
    }
    assert not database.parent.exists()

    for args in (
        ("-m", "alembic", "-c", str(root / "alembic.ini"), "upgrade", "head"),
        (str(root / "scripts" / "init_db.py"), "--with-demo-data"),
    ):
        result = subprocess.run(
            [sys.executable, *args], cwd=root, env=env, capture_output=True, text=True, timeout=30, check=False
        )
        assert result.returncode == 0, result.stderr

    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("SELECT username FROM users ORDER BY username").fetchall() == [
            ("admin",),
            ("teacher.demo",),
        ]
        assert connection.execute("SELECT count(*) FROM classrooms").fetchone()[0] > 0
