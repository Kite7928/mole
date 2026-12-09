"""start-simple.bat 预检：依赖哈希、数据库版本与管理员状态。

仅使用标准库，避免为一次启动检查导入应用依赖。
输出 key=value 行供批处理读取。
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import secrets
import sqlite3
import sys
from pathlib import Path

SQLITE_PREFIXES = ("sqlite+aiosqlite:///", "sqlite:///")
REVISION_PATTERN = re.compile(
    r"^revision\s*(?::[^=]+)?=\s*[\"']([^\"']+)[\"']", re.MULTILINE
)
DOWN_REVISION_PATTERN = re.compile(
    r"^down_revision\s*(?::[^=]+)?=\s*(.+)$", re.MULTILINE
)


def read_dotenv_value(path: Path, key: str) -> str | None:
    if not path.is_file():
        return None
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() != key:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            return value[1:-1]
        for separator in (" #", "\t#"):
            index = value.find(separator)
            if index != -1:
                value = value[:index].strip()
        return value
    return None


def resolve_database_url(root: Path, backend: Path) -> str | None:
    """按 pydantic-settings 的优先级解析：进程环境 > backend/.env > 根 .env。"""
    value = read_dotenv_value(root / ".env", "DATABASE_URL")
    backend_value = read_dotenv_value(backend / ".env", "DATABASE_URL")
    if backend_value is not None:
        value = backend_value
    env_value = os.environ.get("DATABASE_URL")
    if env_value:
        value = env_value
    return value


def sqlite_path_from_url(url: str | None, root: Path) -> Path | None:
    if not url:
        return None
    for prefix in SQLITE_PREFIXES:
        if url.startswith(prefix):
            raw_path = url[len(prefix):].split("?", 1)[0]
            break
    else:
        return None
    if not raw_path or raw_path == ":memory:":
        return None
    path = Path(raw_path)
    if not path.is_absolute():
        # 与 app.core.config.normalize_database_url 保持一致：相对路径按项目根解析。
        path = root / path
    return path


def find_alembic_head(versions_dir: Path) -> str | None:
    revisions: set[str] = set()
    down_revisions: set[str] = set()
    for path in versions_dir.glob("*.py"):
        if path.name == "__init__.py":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        revision_match = REVISION_PATTERN.search(text)
        if not revision_match:
            continue
        revisions.add(revision_match.group(1))
        down_match = DOWN_REVISION_PATTERN.search(text)
        if down_match:
            line = down_match.group(1).split("#", 1)[0]
            down_revisions.update(re.findall(r"[\"']([^\"']+)[\"']", line))
    heads = revisions - down_revisions
    return heads.pop() if len(heads) == 1 else None


def inspect_database(db_path: Path | None, head: str | None) -> tuple[int, int]:
    if db_path is None or not db_path.is_file():
        return 0, 0
    try:
        connection = sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True, timeout=1.0)
    except sqlite3.Error:
        return 0, 0
    try:
        try:
            row = connection.execute("SELECT version_num FROM alembic_version").fetchone()
            current = row[0] if row else None
        except sqlite3.Error:
            current = None
        try:
            row = connection.execute("SELECT COUNT(*) FROM admin_accounts").fetchone()
            admin_count = row[0] if row else 0
        except sqlite3.Error:
            admin_count = 0
    finally:
        connection.close()
    db_at_head = 1 if head is not None and current == head else 0
    admin_exists = 1 if admin_count else 0
    return db_at_head, admin_exists


def requirements_changed(requirements: Path, marker: Path) -> tuple[str, int]:
    python_version = f"{sys.version_info.major}.{sys.version_info.minor}".encode("ascii")
    digest = hashlib.sha256(python_version + b"\0" + requirements.read_bytes()).hexdigest()
    previous = marker.read_text(encoding="ascii", errors="replace").strip() if marker.is_file() else ""
    return digest, 0 if previous == digest else 1


def frontend_build_fresh(frontend: Path) -> int:
    build_id = frontend / ".next" / "BUILD_ID"
    if not build_id.is_file():
        return 0
    build_time = build_id.stat().st_mtime
    watched_roots = ("app", "components", "lib", "hooks")
    watched_files = (
        "next.config.js",
        "next.config.mjs",
        "package.json",
        "package-lock.json",
        "tsconfig.json",
        "tailwind.config.js",
        "postcss.config.js",
        ".env.local",
        "next-env.d.ts",
    )
    for root_name in watched_roots:
        root = frontend / root_name
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            try:
                if path.stat().st_mtime > build_time:
                    return 0
            except OSError:
                continue
    for file_name in watched_files:
        path = frontend / file_name
        if path.is_file():
            try:
                if path.stat().st_mtime > build_time:
                    return 0
            except OSError:
                continue
    return 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--backend", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--frontend", type=Path, default=Path(__file__).resolve().parents[2] / "frontend")
    parser.add_argument("--marker", type=Path)
    args = parser.parse_args()

    backend = args.backend.resolve()
    root = args.root.resolve()
    frontend = args.frontend.resolve()
    marker = args.marker or (backend.parent / ".venv" / ".requirements.sha256")

    requirements = backend / "requirements.txt"
    if requirements.is_file():
        digest, changed = requirements_changed(requirements, marker)
    else:
        digest, changed = "", 1

    head = find_alembic_head(backend / "alembic" / "versions")
    db_path = sqlite_path_from_url(resolve_database_url(root, backend), root)
    db_at_head, admin_exists = inspect_database(db_path, head)

    print(f"REQ_HASH={digest}")
    print(f"REQ_CHANGED={changed}")
    print(f"DB_AT_HEAD={db_at_head}")
    print(f"ADMIN_EXISTS={admin_exists}")
    print(f"FRONTEND_BUILD_FRESH={frontend_build_fresh(frontend)}")
    print(f"SESSION_SECRET={secrets.token_hex(32)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
