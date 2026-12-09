import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


BACKEND_ROOT = Path(__file__).resolve().parents[1]
HEAD_REVISION = ScriptDirectory.from_config(
    Config(str(BACKEND_ROOT / "alembic.ini"))
).get_current_head()
PRE_SECRET_PURGE_REVISION = "20260714_0004"
WECHAT_SECRET_COLUMNS = {"app_secret", "access_token", "token_expires_at"}
PLATFORM_SECRET_COLUMNS = {"cookies", "token", "session_data"}


def _environment(database_path: Path) -> dict[str, str]:
    environment = os.environ.copy()
    environment.update(
        {
            "DATABASE_URL": f"sqlite+aiosqlite:///{database_path.as_posix()}",
            "ADMIN_USERNAME": "migration-test-admin",
            "ADMIN_INITIAL_PASSWORD": "migration-test-password",
            "ADMIN_SESSION_SECRET": "migration-test-session-secret-with-sufficient-length",
            "DEBUG": "true",
            "ADMIN_SESSION_SECURE": "false",
        }
    )
    return environment


def _run_alembic(database_path: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", *arguments],
        cwd=BACKEND_ROOT,
        env=_environment(database_path),
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def _columns(connection: sqlite3.Connection, table_name: str) -> set[str]:
    return {row[1] for row in connection.execute(f'PRAGMA table_info("{table_name}")').fetchall()}


def _add_column_if_missing(
    connection: sqlite3.Connection,
    table_name: str,
    column_name: str,
    definition: str,
) -> None:
    if column_name not in _columns(connection, table_name):
        connection.execute(f'ALTER TABLE "{table_name}" ADD COLUMN "{column_name}" {definition}')


def test_alembic_upgrade_head_bootstraps_a_fresh_sqlite_database(tmp_path):
    database_path = tmp_path / "fresh-install.db"

    result = _run_alembic(database_path, "upgrade", "head")

    assert result.returncode == 0, result.stderr

    with sqlite3.connect(database_path) as connection:
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        wechat_columns = _columns(connection, "wechat_config")
        platform_columns = _columns(connection, "platform_configs")

    assert revision == HEAD_REVISION
    assert {
        "articles",
        "admin_accounts",
        "admin_sessions",
        "rss_sources",
        "sources",
        "content_candidates",
        "article_versions",
        "runtime_credentials",
    } <= tables
    assert WECHAT_SECRET_COLUMNS.isdisjoint(wechat_columns)
    assert PLATFORM_SECRET_COLUMNS.isdisjoint(platform_columns)


def test_secret_purge_migration_restores_only_empty_columns_on_downgrade(tmp_path):
    database_path = tmp_path / "legacy-secret-upgrade.db"
    upgrade_old = _run_alembic(database_path, "upgrade", PRE_SECRET_PURGE_REVISION)
    assert upgrade_old.returncode == 0, upgrade_old.stderr

    with sqlite3.connect(database_path) as connection:
        _add_column_if_missing(connection, "wechat_config", "app_secret", "VARCHAR(200)")
        _add_column_if_missing(connection, "wechat_config", "access_token", "VARCHAR(500)")
        _add_column_if_missing(connection, "wechat_config", "token_expires_at", "DATETIME")
        _add_column_if_missing(connection, "platform_configs", "cookies", "TEXT")
        _add_column_if_missing(connection, "platform_configs", "token", "VARCHAR(1000)")
        _add_column_if_missing(connection, "platform_configs", "session_data", "TEXT")

        connection.execute(
            """
            INSERT INTO wechat_config
                (name, app_id, is_active, app_secret, access_token, token_expires_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "legacy account",
                "wx-legacy-secret-purge",
                1,
                "wechat-app-secret-sentinel",
                "wechat-access-token-sentinel",
                "2026-07-19 00:00:00",
            ),
        )
        connection.execute(
            """
            INSERT INTO platform_configs
                (platform, is_enabled, is_configured, auto_publish, cookies, token, session_data)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "ZHIHU",
                0,
                0,
                0,
                "platform-cookie-sentinel",
                "platform-token-sentinel",
                "platform-session-sentinel",
            ),
        )
        connection.commit()

    upgrade_head = _run_alembic(database_path, "upgrade", "head")
    assert upgrade_head.returncode == 0, upgrade_head.stderr

    with sqlite3.connect(database_path) as connection:
        assert WECHAT_SECRET_COLUMNS.isdisjoint(_columns(connection, "wechat_config"))
        assert PLATFORM_SECRET_COLUMNS.isdisjoint(_columns(connection, "platform_configs"))
        assert connection.execute("SELECT COUNT(*) FROM wechat_config").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM platform_configs").fetchone()[0] == 1

    downgrade = _run_alembic(database_path, "downgrade", PRE_SECRET_PURGE_REVISION)
    assert downgrade.returncode == 0, downgrade.stderr

    with sqlite3.connect(database_path) as connection:
        assert WECHAT_SECRET_COLUMNS <= _columns(connection, "wechat_config")
        assert PLATFORM_SECRET_COLUMNS <= _columns(connection, "platform_configs")
        assert connection.execute(
            "SELECT app_secret, access_token, token_expires_at FROM wechat_config"
        ).fetchone() == (None, None, None)
        assert connection.execute(
            "SELECT cookies, token, session_data FROM platform_configs"
        ).fetchone() == (None, None, None)

    reupgrade = _run_alembic(database_path, "upgrade", "head")
    assert reupgrade.returncode == 0, reupgrade.stderr
