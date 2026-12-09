"""remove runtime credentials from persisted configuration

Revision ID: 20260714_0003
Revises: 20260714_0002
Create Date: 2026-07-14 00:03:00

"""
from __future__ import annotations

import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "20260714_0003"
down_revision: Union[str, None] = "20260714_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table_columns(table_name: str) -> set[str]:
    bind = op.get_bind()
    inspector = inspect(bind)
    if table_name not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(table_name)}


def _strip_secret_keys(value: object) -> object:
    if isinstance(value, dict):
        return {
            key: _strip_secret_keys(item)
            for key, item in value.items()
            if not any(marker in key.lower() for marker in ("key", "secret", "token", "password"))
        }
    if isinstance(value, list):
        return [_strip_secret_keys(item) for item in value]
    return value


def _remove_image_config_secrets() -> None:
    bind = op.get_bind()
    columns = _table_columns("image_provider_configs")
    if "api_config" not in columns:
        return
    rows = bind.execute(sa.text("SELECT id, api_config FROM image_provider_configs")).mappings()
    for row in rows:
        if not row["api_config"]:
            continue
        try:
            sanitized = _strip_secret_keys(json.loads(row["api_config"]))
        except (TypeError, ValueError, json.JSONDecodeError):
            sanitized = {}
        bind.execute(
            sa.text("UPDATE image_provider_configs SET api_config = :api_config WHERE id = :id"),
            {"api_config": json.dumps(sanitized, ensure_ascii=False), "id": row["id"]},
        )
    op.get_context().impl.static_output("Removed secret-shaped keys from image_provider_configs.api_config.")


def upgrade() -> None:
    _remove_image_config_secrets()
    for table_name, columns_to_remove in {
        "app_config": ("api_key", "wechat_app_id", "wechat_app_secret"),
        "ai_provider_configs": ("api_key",),
    }.items():
        existing = _table_columns(table_name)
        removable = [column for column in columns_to_remove if column in existing]
        if removable:
            op.get_context().impl.static_output(
                f"Removing runtime credential columns from {table_name}: {', '.join(removable)}."
            )
            with op.batch_alter_table(table_name) as batch_op:
                for column in removable:
                    batch_op.drop_column(column)


def downgrade() -> None:
    app_columns = _table_columns("app_config")
    with op.batch_alter_table("app_config") as batch_op:
        if "api_key" not in app_columns:
            batch_op.add_column(sa.Column("api_key", sa.String(length=500), nullable=True))
        if "wechat_app_id" not in app_columns:
            batch_op.add_column(sa.Column("wechat_app_id", sa.String(length=200), nullable=True))
        if "wechat_app_secret" not in app_columns:
            batch_op.add_column(sa.Column("wechat_app_secret", sa.String(length=500), nullable=True))

    provider_columns = _table_columns("ai_provider_configs")
    if provider_columns and "api_key" not in provider_columns:
        with op.batch_alter_table("ai_provider_configs") as batch_op:
            batch_op.add_column(sa.Column("api_key", sa.String(length=500), nullable=True))
